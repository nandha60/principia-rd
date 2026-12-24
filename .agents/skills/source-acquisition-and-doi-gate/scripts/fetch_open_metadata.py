#!/usr/bin/env python3
"""Unified high-scale open-metadata harvester, normalizer, and OA/XML resolver."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)
DEPRECATED_UNPAYWALL_SEARCH_RE = re.compile(r"/v2/search(?:\b|/|\?|$)", re.IGNORECASE)
OA_OPEN_VALUES = {"open", "gold", "green", "hybrid", "bronze", "oa", "true"}
BLOCKING_RETRACT_STATUSES = {"retracted", "withdrawn"}
RIS_LINE_RE = re.compile(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$")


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


def _is_retracted(rec: dict[str, Any]) -> bool:
    if rec.get("is_retracted") is True or rec.get("retracted") is True or rec.get("withdrawn") is True:
        return True
    for k in ("status", "editorial_status", "retraction_status", "editorial_notice"):
        val = str(rec.get(k) or "").strip().lower().replace("-", "_").replace(" ", "_")
        if val in BLOCKING_RETRACT_STATUSES:
            return True
    return False


def _safe_int(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or val is None or str(val).strip() == "":
        return default
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return default


def _reconstruct_abstract(inverted_index: Any) -> str:
    if not isinstance(inverted_index, dict) or not inverted_index:
        return ""
    pos_map: dict[int, str] = {}
    for word, positions in inverted_index.items():
        if not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int) and pos >= 0:
                pos_map[pos] = str(word)
    if not pos_map:
        return ""
    return " ".join(pos_map[i] for i in sorted(pos_map))


def _normalize_concepts(rec: dict[str, Any]) -> list[str]:
    items: list[str] = []
    seen: set[str] = set()
    for field in ("concepts", "keywords"):
        raw = rec.get(field)
        if raw is None:
            continue
        if isinstance(raw, str):
            candidates = [part.strip() for part in re.split(r"[;,|]", raw) if part.strip()]
        elif isinstance(raw, list):
            candidates = []
            for elem in raw:
                if isinstance(elem, dict):
                    label = elem.get("display_name") or elem.get("name") or ""
                else:
                    label = str(elem)
                if label.strip():
                    candidates.append(label.strip())
        else:
            candidates = []
        for label in candidates:
            norm = re.sub(r"\s+", " ", label.strip().lower())
            if norm and norm not in seen:
                seen.add(norm)
                items.append(norm)
    return items


def _normalize_references(rec: dict[str, Any]) -> list[str]:
    raw = rec.get("references")
    if raw is None:
        raw = rec.get("referenced_works")
    if isinstance(raw, str):
        parts = [p.strip() for p in re.split(r"[;,|]", raw) if p.strip()]
    elif isinstance(raw, list):
        parts = [str(p).strip() for p in raw if str(p).strip()]
    else:
        parts = []
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        norm = normalize_doi(p) if ("10." in p or "doi" in p.lower()) else p.lower()
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def _normalize_oa_status(rec: dict[str, Any], has_fulltext_url: bool) -> tuple[str, bool]:
    raw = rec.get("oa_status")
    is_oa_flag = rec.get("is_oa")
    if isinstance(raw, str) and raw.strip():
        low = raw.strip().lower()
        is_open = low in OA_OPEN_VALUES or bool(is_oa_flag) or has_fulltext_url
        return low, is_open
    if isinstance(raw, bool):
        is_open = raw or bool(is_oa_flag) or has_fulltext_url
        return ("open" if is_open else "closed"), is_open
    is_open = bool(is_oa_flag) or has_fulltext_url
    return ("open" if is_open else "closed"), is_open


def _normalize_content_urls(rec: dict[str, Any], xml_url: str, pdf_url: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    raw = rec.get("content_urls")
    if isinstance(raw, list):
        for u in raw:
            s = str(u).strip()
            if s and s not in seen:
                seen.add(s)
                urls.append(s)
    elif isinstance(raw, str) and raw.strip():
        for u in re.split(r"[;,|]", raw):
            s = u.strip()
            if s and s not in seen:
                seen.add(s)
                urls.append(s)
    for u in (xml_url, pdf_url):
        if u and u not in seen:
            seen.add(u)
            urls.append(u)
    return urls


def _fetch_json(url: str, mailto: str, timeout: int = 15, api_key: str = "") -> dict[str, Any]:
    headers = {"User-Agent": f"principia-rd/1.6.0 (mailto:{mailto})"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


def _live_fetch_records(
    query: str,
    mailto: str,
    max_candidates: int,
    unpaywall_base: str,
    api_key: str = "",
    enrich_limit: int = 0,
    per_page: int = 100,
) -> list[dict[str, Any]]:
    assert_unpaywall_url_allowed(unpaywall_base)
    records: list[dict[str, Any]] = []
    page_size = max(1, min(200, per_page))

    # 1. OpenAlex cursor-paginated polite-pool harvesting (cursor=*, per_page=100)
    cursor = "*"
    while cursor and len(records) < max_candidates:
        params: dict[str, Any] = {
            "search": query,
            "per-page": min(page_size, max_candidates - len(records)),
            "cursor": cursor,
            "mailto": mailto,
        }
        if api_key:
            params["api_key"] = api_key
        oa_url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
        oa_data = _fetch_json(oa_url, mailto, api_key=api_key)
        batch = oa_data.get("results") or []
        if not batch:
            break
        for work in batch:
            if len(records) >= max_candidates:
                break
            raw_doi = work.get("doi") or ""
            if not raw_doi:
                continue
            oa_obj = work.get("open_access") or {}
            best_loc = work.get("best_oa_location") or {}
            pdf_url = str(best_loc.get("pdf_url") or "").strip()
            ids = work.get("ids") or {}
            pmcid_raw = str(ids.get("pmcid") or "").strip()
            pmcid = pmcid_raw.rsplit("/", 1)[-1] if pmcid_raw else ""
            xml_url = (
                f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
                if pmcid
                else ""
            )
            abstract = _reconstruct_abstract(work.get("abstract_inverted_index"))
            concepts = [
                c.get("display_name")
                for c in (work.get("concepts") or [])
                if isinstance(c, dict) and c.get("display_name")
            ]
            keywords = [
                k.get("display_name") if isinstance(k, dict) else str(k)
                for k in (work.get("keywords") or [])
            ]
            records.append(
                {
                    "doi": raw_doi,
                    "title": work.get("title") or "",
                    "abstract": abstract,
                    "year": work.get("publication_year") or 0,
                    "concepts": concepts,
                    "keywords": keywords,
                    "cited_by_count": work.get("cited_by_count") or 0,
                    "references": work.get("referenced_works") or [],
                    "oa_status": oa_obj.get("oa_status") or ("open" if oa_obj.get("is_oa") else "closed"),
                    "is_oa": bool(oa_obj.get("is_oa")),
                    "study_type": work.get("type") or "",
                    "is_retracted": bool(work.get("is_retracted")),
                    "pmcid": pmcid,
                    "xml_url": xml_url,
                    "pdf_url": pdf_url,
                    "content_urls": [u for u in (xml_url, pdf_url) if u],
                    "source_api": "openalex",
                    "authorships": work.get("authorships") or [],
                }
            )
        next_cursor = (oa_data.get("meta") or {}).get("next_cursor")
        if not next_cursor or next_cursor == cursor:
            break
        cursor = str(next_cursor)

    # 2. Deduplicate DOIs BEFORE Unpaywall / Europe PMC lookup
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rec in records:
        doi = normalize_doi(rec["doi"])
        if not doi or doi in seen:
            continue
        seen.add(doi)
        deduped.append(rec)

    # 3. Enrich with Unpaywall /v2/<doi> and Europe PMC DOI -> PMCID -> fullTextXML
    cap = enrich_limit if enrich_limit > 0 else len(deduped)
    for rec in deduped[:cap]:
        doi = normalize_doi(rec["doi"])
        if not rec.get("xml_url") or not rec.get("pdf_url"):
            up_url = (
                f"{unpaywall_base.rstrip('/')}/{urllib.parse.quote(doi, safe='')}"
                f"?email={urllib.parse.quote(mailto)}"
            )
            assert_unpaywall_url_allowed(up_url)
            try:
                up = _fetch_json(up_url, mailto)
                rec["is_oa"] = bool(up.get("is_oa", rec.get("is_oa")))
                if up.get("oa_status"):
                    rec["oa_status"] = up["oa_status"]
                best = up.get("best_oa_location") or {}
                if best.get("url_for_pdf") and not rec.get("pdf_url"):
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


def _load_csv_records(input_path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with input_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            lower_map = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k is not None}
            doi = lower_map.get("doi") or lower_map.get("normalized_doi") or ""
            title = lower_map.get("title") or lower_map.get("article title") or ""
            abstract = lower_map.get("abstract") or ""
            year = lower_map.get("year") or lower_map.get("publication year") or ""
            kw_parts = [
                lower_map.get("concepts", ""),
                lower_map.get("keywords", ""),
                lower_map.get("author keywords", ""),
                lower_map.get("index keywords", ""),
            ]
            keywords_str = "; ".join(p for p in kw_parts if p)
            oa_raw = lower_map.get("oa_status") or lower_map.get("open access") or ""
            cited = lower_map.get("cited_by_count") or lower_map.get("cited by") or "0"
            study_type = lower_map.get("study_type") or lower_map.get("document type") or ""
            pmcid = lower_map.get("pmcid") or lower_map.get("pubmed central id") or ""
            xml_url = lower_map.get("xml_url") or (
                f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
                if pmcid
                else ""
            )
            pdf_url = lower_map.get("pdf_url") or ""
            retracted_raw = (lower_map.get("is_retracted") or lower_map.get("retracted") or "").lower()
            records.append(
                {
                    "doi": doi,
                    "title": title,
                    "abstract": abstract,
                    "year": _safe_int(year, 0),
                    "concepts": keywords_str,
                    "keywords": keywords_str,
                    "cited_by_count": _safe_int(cited, 0),
                    "references": lower_map.get("references") or "",
                    "oa_status": oa_raw or ("open" if (xml_url or pdf_url) else "closed"),
                    "is_oa": bool(
                        oa_raw.lower() in OA_OPEN_VALUES
                        or "open" in oa_raw.lower()
                        or xml_url
                        or pdf_url
                    ),
                    "study_type": study_type,
                    "is_retracted": retracted_raw in {"true", "1", "yes"},
                    "pmcid": pmcid,
                    "xml_url": xml_url,
                    "pdf_url": pdf_url,
                    "source_api": lower_map.get("source_api") or "csv_import",
                }
            )
    return records


def _load_ris_records(input_path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    keywords: list[str] = []

    def _flush() -> None:
        if not cur:
            return
        cur["keywords"] = list(keywords)
        cur["concepts"] = list(keywords)
        cur.setdefault("source_api", "ris_import")
        records.append(dict(cur))
        cur.clear()
        keywords.clear()

    for raw_line in input_path.read_text(encoding="utf-8-sig").splitlines():
        m = RIS_LINE_RE.match(raw_line.strip())
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            _flush()
        elif tag == "TY":
            cur["study_type"] = val
        elif tag in {"TI", "T1"}:
            cur["title"] = val
        elif tag in {"AB", "N2"}:
            cur["abstract"] = (cur.get("abstract", "") + " " + val).strip()
        elif tag in {"PY", "Y1"}:
            ym = re.search(r"\d{4}", val)
            if ym:
                cur["year"] = int(ym.group(0))
        elif tag == "DO":
            cur["doi"] = val
        elif tag == "KW":
            if val:
                keywords.append(val)
        elif tag == "UR":
            cur.setdefault("content_urls", []).append(val)
    _flush()
    return records


def load_fixture_records(input_path: Path) -> list[dict[str, Any]]:
    if not input_path.is_file():
        raise FileNotFoundError(f"Input records file not found: {input_path}")
    suffix = input_path.suffix.lower()
    if suffix == ".csv":
        return _load_csv_records(input_path)
    if suffix == ".ris":
        return _load_ris_records(input_path)
    text = input_path.read_text(encoding="utf-8")
    if suffix == ".jsonl":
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

    unified_records: list[dict[str, Any]] = []
    xml_candidates: list[dict[str, Any]] = []
    pdf_candidates: list[dict[str, Any]] = []
    quarantined_t4: list[dict[str, Any]] = []
    paywall_queue: list[dict[str, str]] = []
    author_overmerge_flags: list[dict[str, Any]] = []
    retracted_count = 0

    for doi, rec in deduped_by_doi.items():
        title = str(rec.get("title") or "").strip()
        abstract = str(rec.get("abstract") or "").strip()
        year = _safe_int(rec.get("year"), 0)
        concepts = _normalize_concepts(rec)
        cited_by_count = _safe_int(rec.get("cited_by_count"), 0)
        references = _normalize_references(rec)
        study_type = str(rec.get("study_type") or rec.get("type") or "").strip().lower()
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

        pmcid = str(rec.get("pmcid") or "").strip()
        xml_url = str(rec.get("xml_url") or "").strip()
        if not xml_url and pmcid:
            xml_url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
        pdf_url = str(rec.get("pdf_url") or "").strip()
        content_urls = _normalize_content_urls(rec, xml_url, pdf_url)
        has_fulltext = bool(xml_url) or bool(pdf_url) or bool(rec.get("local_fulltext"))
        oa_status, is_oa = _normalize_oa_status(rec, has_fulltext_url=bool(xml_url or pdf_url))
        retracted = _is_retracted(rec)

        entry: dict[str, Any] = {
            "doi": doi,
            "title": title,
            "abstract": abstract,
            "year": year,
            "concepts": concepts,
            "keywords": concepts,
            "cited_by_count": cited_by_count,
            "references": references,
            "oa_status": oa_status,
            "is_oa": is_oa,
            "study_type": study_type,
            "pmcid": pmcid,
            "xml_url": xml_url,
            "pdf_url": pdf_url,
            "content_urls": content_urls,
            "is_retracted": retracted,
            "source_api": str(rec.get("source_api") or "fixture"),
            "observed_orcids": observed_orcids,
            "author_overmerge_warning": overmerged,
        }

        if retracted:
            retracted_count += 1
            entry["preferred_format"] = "none"
            entry["stratum"] = "excluded_retracted"
            entry["provenance_tier"] = "RETRACTED_EXCLUDED"
            entry["provenance_candidate"] = "RETRACTED_EXCLUDED"
            unified_records.append(entry)
            continue

        if xml_first and xml_url:
            entry["preferred_format"] = "xml"
            entry["fulltext_url"] = xml_url
            entry["stratum"] = "stratum_a_fulltext"
            entry["provenance_tier"] = "T2_XML_CANDIDATE"
            entry["provenance_candidate"] = "T2_XML_CANDIDATE"
            xml_candidates.append(entry)
        elif has_fulltext and pdf_url:
            entry["preferred_format"] = "pdf"
            entry["fulltext_url"] = pdf_url
            entry["stratum"] = "stratum_a_fulltext"
            entry["provenance_tier"] = "T2_PDF_CANDIDATE"
            entry["provenance_candidate"] = "T2_PDF_CANDIDATE"
            pdf_candidates.append(entry)
        elif not xml_first and xml_url:
            entry["preferred_format"] = "xml"
            entry["fulltext_url"] = xml_url
            entry["stratum"] = "stratum_a_fulltext"
            entry["provenance_tier"] = "T2_XML_CANDIDATE"
            entry["provenance_candidate"] = "T2_XML_CANDIDATE"
            xml_candidates.append(entry)
        elif has_fulltext:
            entry["preferred_format"] = "local"
            entry["stratum"] = "stratum_a_fulltext"
            entry["provenance_tier"] = "T2_FULLTEXT_LOCAL"
            entry["provenance_candidate"] = "T2_FULLTEXT_LOCAL"
            pdf_candidates.append(entry)
        else:
            entry["preferred_format"] = "none"
            entry["stratum"] = "stratum_b_mapping_only"
            entry["provenance_tier"] = "T4_ABSTRACT_ONLY"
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
        unified_records.append(entry)

    return {
        "schema_version": "0.2.0",
        "max_candidates": max_candidates,
        "xml_first": xml_first,
        "counts": {
            "input_records": len(raw_records),
            "unique_candidates": len(deduped_by_doi),
            "duplicates_dropped": len(duplicates_dropped),
            "truncated_by_cap": truncated_count,
            "xml_candidates": len(xml_candidates),
            "pdf_candidates": len(pdf_candidates),
            "stratum_a_fulltext": len(xml_candidates) + len(pdf_candidates),
            "stratum_b_mapping_only": len(quarantined_t4),
            "excluded_retracted": retracted_count,
            "quarantined_t4_abstract_only": len(quarantined_t4),
            "author_overmerge_flags": len(author_overmerge_flags),
        },
        "duplicates_dropped": duplicates_dropped,
        "author_overmerge_flags": author_overmerge_flags,
        "records": unified_records,
        "xml_candidates": xml_candidates,
        "pdf_candidates": pdf_candidates,
        "quarantined_t4_abstract_only": quarantined_t4,
        "paywall_queue": paywall_queue,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fetch_open_metadata.py",
        description=(
            "Unified high-scale open-metadata harvester (offline JSON/JSONL/CSV/RIS or "
            "cursor-paginated OpenAlex/Europe PMC/Unpaywall live mode) emitting a unified "
            "top-level 'records' array stratified into Stratum A/B/retracted."
        ),
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--input-records",
        type=Path,
        help="Offline JSON/JSONL/CSV/RIS file containing candidate metadata records.",
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help="Enable polite-pool live API harvesting (OpenAlex cursor pagination + Europe PMC/Unpaywall).",
    )
    parser.add_argument("--query", default="", help="Search query string (required with --live).")
    parser.add_argument(
        "--mailto",
        default="",
        help="Polite-pool contact email (required with --live).",
    )
    parser.add_argument(
        "--api-key",
        default="",
        help="Optional OpenAlex API key (defaults to OPENALEX_API_KEY env var) for 15000+ harvesting.",
    )
    parser.add_argument(
        "--per-page",
        type=int,
        default=100,
        help="OpenAlex cursor pagination page size (default: 100, max: 200).",
    )
    parser.add_argument(
        "--enrich-limit",
        type=int,
        default=0,
        help="Optional cap on live Unpaywall/Europe PMC enrichment lookups (0 = all deduped).",
    )
    parser.add_argument(
        "--max-candidates",
        type=int,
        default=2000,
        help="Hard cap on unique candidate DOIs to process (default: 2000; supports 15000+ with API key).",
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
        help="Optional output JSON path for the unified report containing top-level 'records'.",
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
            api_key = args.api_key.strip() or os.environ.get("OPENALEX_API_KEY", "").strip()
            raw_records = _live_fetch_records(
                query=args.query.strip(),
                mailto=args.mailto.strip(),
                max_candidates=args.max_candidates,
                unpaywall_base=args.unpaywall_url,
                api_key=api_key,
                enrich_limit=args.enrich_limit,
                per_page=args.per_page,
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
