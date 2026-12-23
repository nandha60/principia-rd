#!/usr/bin/env python3
"""Bounded open-metadata resolver supporting offline fixtures and polite-pool live APIs."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)
DEPRECATED_UNPAYWALL_SEARCH_RE = re.compile(r"/v2/search(?:\b|/|\?|$)", re.IGNORECASE)


def normalize_doi(raw: str) -> str:
    return DOI_PREFIX_RE.sub("", raw.strip()).strip().lower()


def assert_unpaywall_url_allowed(url: str) -> None:
    if DEPRECATED_UNPAYWALL_SEARCH_RE.search(url):
        raise ValueError(
            f"Blocked deprecated Unpaywall endpoint '{url}': /v2/search is disallowed; use DOI lookup /v2/<doi>."
        )


def _extract_observed_orcids(rec: dict[str, Any]) -> int:
    explicit = rec.get("observed_orcids")
    if isinstance(explicit, int) and not isinstance(explicit, bool):
        return max(0, explicit)
    if isinstance(explicit, list):
        return len({str(x).strip().lower() for x in explicit if str(x).strip()})

    orcids: set[str] = set()
    for author in rec.get("authors") or rec.get("authorships") or []:
        if not isinstance(author, dict):
            continue
        val = author.get("orcid")
        if isinstance(val, str) and val.strip():
            orcids.add(val.strip().lower())
        nested = author.get("author")
        if isinstance(nested, dict) and isinstance(nested.get("orcid"), str):
            orcids.add(nested["author"]["orcid"].strip().lower())
    return len(orcids)


def _fetch_json(url: str, mailto: str, timeout: int = 15) -> dict[str, Any]:
    headers = {"User-Agent": f"principia-rd/1.5.0 (mailto:{mailto})"}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


def _live_fetch_records(
    query: str,
    mailto: str,
    max_candidates: int,
    unpaywall_base: str,
) -> list[dict[str, Any]]:
    assert_unpaywall_url_allowed(unpaywall_base)
    records: list[dict[str, Any]] = []

    # 1. OpenAlex polite-pool query (bounded per-page, no cursor corpus-all dump)
    oa_url = (
        "https://api.openalex.org/works?"
        + urllib.parse.urlencode(
            {"search": query, "per-page": max_candidates, "mailto": mailto}
        )
    )
    oa_data = _fetch_json(oa_url, mailto)
    for work in (oa_data.get("results") or [])[:max_candidates]:
        raw_doi = work.get("doi") or ""
        if not raw_doi:
            continue
        records.append(
            {
                "doi": raw_doi,
                "title": work.get("title") or "",
                "source_api": "openalex",
                "authorships": work.get("authorships") or [],
                "is_oa": bool((work.get("open_access") or {}).get("is_oa")),
                "pmcid": (work.get("ids") or {}).get("pmcid"),
            }
        )

    # 2. Deduplicate DOIs BEFORE Unpaywall DOI lookup
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rec in records:
        doi = normalize_doi(rec["doi"])
        if not doi or doi in seen:
            continue
        seen.add(doi)
        deduped.append(rec)

    # 3. Enrich with Unpaywall /v2/<doi> and Crossref/Europe PMC XML hints
    for rec in deduped:
        doi = normalize_doi(rec["doi"])
        up_url = (
            f"{unpaywall_base.rstrip('/')}/{urllib.parse.quote(doi, safe='')}"
            f"?email={urllib.parse.quote(mailto)}"
        )
        assert_unpaywall_url_allowed(up_url)
        try:
            up = _fetch_json(up_url, mailto)
            rec["is_oa"] = bool(up.get("is_oa", rec.get("is_oa")))
            best = up.get("best_oa_location") or {}
            if best.get("url_for_pdf"):
                rec["pdf_url"] = best["url_for_pdf"]
        except (urllib.error.URLError, TimeoutError, ValueError):
            pass

        if rec.get("pmcid"):
            rec["xml_url"] = (
                f"https://www.ebi.ac.uk/europepmc/webservices/rest/{rec['pmcid']}/fullTextXML"
            )
        else:
            epmc_url = (
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search?"
                + urllib.parse.urlencode(
                    {"query": f"DOI:{doi}", "format": "json", "pageSize": 1}
                )
            )
            try:
                epmc = _fetch_json(epmc_url, mailto)
                hit_list = (epmc.get("resultList") or {}).get("result") or []
                if hit_list and hit_list[0].get("pmcid"):
                    pmcid = hit_list[0]["pmcid"]
                    rec["pmcid"] = pmcid
                    rec["xml_url"] = (
                        f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
                    )
            except (urllib.error.URLError, TimeoutError, ValueError):
                pass

    return deduped


def load_fixture_records(input_path: Path) -> list[dict[str, Any]]:
    if not input_path.is_file():
        raise FileNotFoundError(f"Input records file not found: {input_path}")
    text = input_path.read_text(encoding="utf-8")
    if input_path.suffix.lower() == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    data = json.loads(text)
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("records"), list):
        return data["records"]
    raise ValueError("Input JSON must be a list or an object containing a 'records' list.")


def process_metadata(
    raw_records: list[dict[str, Any]],
    max_candidates: int,
    xml_first: bool = True,
) -> dict[str, Any]:
    if max_candidates < 1:
        raise ValueError("max_candidates must be >= 1.")

    deduped_by_doi: dict[str, dict[str, Any]] = {}
    duplicates_dropped: list[str] = []
    truncated_count = 0

    # Deduplicate DOIs BEFORE lookup/routing
    for rec in raw_records:
        if not isinstance(rec, dict):
            continue
        raw_doi = str(rec.get("doi") or "").strip()
        if not raw_doi:
            continue
        doi = normalize_doi(raw_doi)
        if doi in deduped_by_doi:
            duplicates_dropped.append(doi)
            continue
        if len(deduped_by_doi) >= max_candidates:
            truncated_count += 1
            continue
        deduped_by_doi[doi] = rec

    xml_candidates: list[dict[str, Any]] = []
    pdf_candidates: list[dict[str, Any]] = []
    quarantined_t4: list[dict[str, Any]] = []
    paywall_queue: list[dict[str, str]] = []
    author_overmerge_flags: list[dict[str, Any]] = []

    for doi, rec in deduped_by_doi.items():
        title = str(rec.get("title") or "").strip()
        observed_orcids = _extract_observed_orcids(rec)
        overmerged = observed_orcids > 1
        if overmerged:
            author_overmerge_flags.append(
                {
                    "doi": doi,
                    "observed_orcids": observed_orcids,
                    "flag": "OPENALEX_AUTHOR_OVERMERGE",
                }
            )

        xml_url = str(rec.get("xml_url") or "").strip()
        pdf_url = str(rec.get("pdf_url") or "").strip()
        is_oa = bool(rec.get("is_oa", False)) or bool(xml_url) or bool(pdf_url)
        has_fulltext = bool(xml_url) or bool(pdf_url) or bool(rec.get("local_fulltext"))

        entry: dict[str, Any] = {
            "doi": doi,
            "title": title,
            "source_api": str(rec.get("source_api") or "fixture"),
            "observed_orcids": observed_orcids,
            "author_overmerge_warning": overmerged,
        }

        if xml_first and xml_url:
            entry["preferred_format"] = "xml"
            entry["fulltext_url"] = xml_url
            entry["provenance_candidate"] = "T2_XML_CANDIDATE"
            xml_candidates.append(entry)
        elif has_fulltext and pdf_url:
            entry["preferred_format"] = "pdf"
            entry["fulltext_url"] = pdf_url
            entry["provenance_candidate"] = "T2_PDF_CANDIDATE"
            pdf_candidates.append(entry)
        elif not xml_first and xml_url:
            entry["preferred_format"] = "xml"
            entry["fulltext_url"] = xml_url
            entry["provenance_candidate"] = "T2_XML_CANDIDATE"
            xml_candidates.append(entry)
        else:
            entry["preferred_format"] = "none"
            entry["provenance_candidate"] = "T4_ABSTRACT_ONLY"
            entry["quarantined"] = True
            quarantined_t4.append(entry)
            paywall_queue.append(
                {
                    "normalized_doi": doi,
                    "title": title,
                    "access": "paywalled" if not is_oa else "abstract_only",
                    "provenance_candidate": "T4_ABSTRACT_ONLY",
                }
            )

    return {
        "schema_version": "0.1.0",
        "max_candidates": max_candidates,
        "xml_first": xml_first,
        "counts": {
            "input_records": len(raw_records),
            "unique_candidates": len(deduped_by_doi),
            "duplicates_dropped": len(duplicates_dropped),
            "truncated_by_cap": truncated_count,
            "xml_candidates": len(xml_candidates),
            "pdf_candidates": len(pdf_candidates),
            "quarantined_t4_abstract_only": len(quarantined_t4),
            "author_overmerge_flags": len(author_overmerge_flags),
        },
        "duplicates_dropped": duplicates_dropped,
        "author_overmerge_flags": author_overmerge_flags,
        "xml_candidates": xml_candidates,
        "pdf_candidates": pdf_candidates,
        "quarantined_t4_abstract_only": quarantined_t4,
        "paywall_queue": paywall_queue,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fetch_open_metadata.py",
        description=(
            "Bounded open-metadata resolver (offline JSON fixture mode or polite-pool "
            "OpenAlex/Crossref/Europe PMC/Unpaywall live mode) with DOI dedupe, XML-first "
            "priority, OpenAlex author-overmerge flagging, and T4_ABSTRACT_ONLY quarantine."
        ),
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--input-records",
        type=Path,
        help="Offline JSON/JSONL fixture containing candidate metadata records.",
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help="Enable polite-pool live API resolution (OpenAlex/Europe PMC/Unpaywall).",
    )
    parser.add_argument("--query", default="", help="Search query string (required with --live).")
    parser.add_argument(
        "--mailto",
        default="",
        help="Polite-pool contact email (required with --live).",
    )
    parser.add_argument(
        "--max-candidates",
        type=int,
        default=25,
        help="Hard cap on unique candidate DOIs to process (default: 25).",
    )
    parser.add_argument(
        "--unpaywall-url",
        default="https://api.unpaywall.org/v2",
        help="Unpaywall base URL (deprecated /v2/search is strictly blocked).",
    )
    parser.add_argument(
        "--no-xml-first",
        action="store_true",
        help="Disable XML-first full-text prioritization.",
    )
    parser.add_argument(
        "--queue-csv",
        type=Path,
        default=Path("requests/author_pdf_queue.csv"),
        help="Output CSV path for paywalled/abstract-only items.",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Optional output JSON path for the normalized report.",
    )
    args = parser.parse_args(argv)

    try:
        assert_unpaywall_url_allowed(args.unpaywall_url)
        if args.max_candidates < 1:
            raise ValueError("--max-candidates must be >= 1.")

        if args.live:
            if not args.query.strip():
                raise ValueError("--query is required when using --live.")
            if not args.mailto.strip():
                raise ValueError("--mailto is required when using --live.")
            raw_records = _live_fetch_records(
                query=args.query.strip(),
                mailto=args.mailto.strip(),
                max_candidates=args.max_candidates,
                unpaywall_base=args.unpaywall_url,
            )
        else:
            raw_records = load_fixture_records(args.input_records)

        report = process_metadata(
            raw_records=raw_records,
            max_candidates=args.max_candidates,
            xml_first=not args.no_xml_first,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    args.queue_csv.parent.mkdir(parents=True, exist_ok=True)
    with args.queue_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["normalized_doi", "title", "access", "provenance_candidate"],
        )
        writer.writeheader()
        writer.writerows(report["paywall_queue"])

    output_text = json.dumps(report, indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(output_text + "\n", encoding="utf-8")

    for flag in report["author_overmerge_flags"]:
        print(
            f"WARNING: OpenAlex author overmerge suspected for {flag['doi']} "
            f"(observed_orcids={flag['observed_orcids']}).",
            file=sys.stderr,
        )

    print(output_text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
