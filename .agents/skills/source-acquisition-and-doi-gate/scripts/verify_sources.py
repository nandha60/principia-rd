#!/usr/bin/env python3
"""Deterministic DOI deduplication, magic-byte/JATS-XML fulltext gate, correction flagging, and paywall queue generator."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)
XML_ACCEPTED_PREFIXES = (
    b"<?xml",
    b"<!DOCTYPE article",
    b"<article",
    b"<pmc-articleset",
)
BLOCKING_EDITORIAL_FLAGS = {"retracted", "withdrawn"}
WARNING_EDITORIAL_FLAGS = {"expression_of_concern"}
CORRECTION_FLAG_KEYS = ("corrigendum", "erratum", "expression_of_concern")


def normalize_doi(raw_doi: str) -> str:
    cleaned = raw_doi.strip()
    cleaned = DOI_PREFIX_RE.sub("", cleaned)
    return cleaned.strip().lower()


def _has_accepted_xml_prefix(header: bytes) -> bool:
    stripped = header.lstrip(b"\xef\xbb\xbf \t\r\n")
    lower = stripped.lower()
    for prefix in XML_ACCEPTED_PREFIXES:
        if lower.startswith(prefix.lower()):
            return True
    return False


def check_magic_bytes(file_path: Path) -> tuple[bool, str]:
    if not file_path.is_file():
        return False, f"missing file: {file_path}"
    try:
        raw_bytes = file_path.read_bytes()
    except OSError as exc:
        return False, f"unreadable file {file_path}: {exc}"

    header = raw_bytes[:128]
    if header.startswith(b"%PDF-"):
        return True, "pdf"

    if _has_accepted_xml_prefix(header):
        try:
            ET.fromstring(raw_bytes)
        except ET.ParseError as exc:
            return False, f"invalid JATS/XML structure: {exc}"
        return True, "xml"

    preview = header[:32].decode("utf-8", errors="replace").replace("\n", " ")
    return (
        False,
        f"invalid magic bytes (expected %PDF-, <?xml, <!DOCTYPE article, <article, or <pmc-articleset; got {preview!r})",
    )


def detect_editorial_notice(record: dict[str, Any]) -> str | None:
    """Return canonical editorial notice flag if present on a source record."""
    for bool_key in ("retracted", "withdrawn", "expression_of_concern"):
        if record.get(bool_key) is True:
            return bool_key

    for str_key in ("editorial_status", "retraction_status", "editorial_notice"):
        raw = record.get(str_key)
        if not isinstance(raw, str):
            continue
        norm = raw.strip().lower().replace("-", "_").replace(" ", "_")
        if norm in BLOCKING_EDITORIAL_FLAGS or norm in WARNING_EDITORIAL_FLAGS:
            return norm

    status_raw = record.get("status")
    if isinstance(status_raw, str):
        norm = status_raw.strip().lower().replace("-", "_").replace(" ", "_")
        if norm in BLOCKING_EDITORIAL_FLAGS or norm in WARNING_EDITORIAL_FLAGS:
            return norm

    return None


def detect_correction_flags(record: dict[str, Any]) -> list[dict[str, str]]:
    """Detect corrigendum, erratum, correction_doi, and expression_of_concern notices."""
    flags: list[dict[str, str]] = []
    for key in CORRECTION_FLAG_KEYS:
        val = record.get(key)
        if val is True:
            flags.append({"type": key, "detail": "boolean_flag"})
        elif isinstance(val, str) and val.strip():
            flags.append({"type": key, "detail": val.strip()})

    corr_doi = record.get("correction_doi")
    if isinstance(corr_doi, str) and corr_doi.strip():
        flags.append({"type": "correction_doi", "detail": normalize_doi(corr_doi)})

    for str_key in ("editorial_status", "retraction_status", "editorial_notice", "status"):
        raw = record.get(str_key)
        if not isinstance(raw, str):
            continue
        norm = raw.strip().lower().replace("-", "_").replace(" ", "_")
        if norm in CORRECTION_FLAG_KEYS and not any(f["type"] == norm for f in flags):
            flags.append({"type": norm, "detail": f"{str_key}={raw.strip()}"})

    return flags


def _claims_active_t1_t3(record: dict[str, Any], candidate_stamp: str) -> bool:
    for stamp in (
        candidate_stamp,
        str(record.get("provenance_tier") or ""),
        str(record.get("tier") or ""),
    ):
        upper = stamp.strip().upper()
        if any(upper == p or upper.startswith(f"{p}_") for p in ("T1", "T2", "T3")):
            return True
    return False


def verify_sources(
    input_path: Path,
    output_csv: Path,
    base_dir: Path,
) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    seen_dois: dict[str, int] = {}
    paywall_rows: list[dict[str, str]] = []
    stamped_records: list[dict[str, Any]] = []

    if not input_path.is_file():
        return [], [f"Input file not found: {input_path}"]

    lines = input_path.read_text(encoding="utf-8").splitlines()
    for line_no, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"Line {line_no}: invalid JSON: {exc}")
            continue

        raw_doi = str(record.get("doi", "")).strip()
        if not raw_doi:
            errors.append(f"Line {line_no}: missing 'doi'")
            continue

        norm_doi = normalize_doi(raw_doi)
        if norm_doi in seen_dois:
            errors.append(
                f"Line {line_no}: duplicate normalized DOI '{norm_doi}' "
                f"(first seen at line {seen_dois[norm_doi]})"
            )
        else:
            seen_dois[norm_doi] = line_no

        local_path_raw = record.get("local_path")
        access = str(record.get("access", "")).strip().lower()
        title = str(record.get("title", "")).strip()
        editorial_flag = detect_editorial_notice(record)
        correction_flags = detect_correction_flags(record)

        candidate_stamp = "T4_DOI_ABSTRACT_PUBLIC"
        corrupt_detail: str | None = None

        if local_path_raw:
            candidate_path = Path(str(local_path_raw))
            if not candidate_path.is_absolute():
                candidate_path = base_dir / candidate_path
            ok, detail = check_magic_bytes(candidate_path)
            if ok:
                candidate_stamp = "T2_FULLTEXT_LOCAL"
            else:
                candidate_stamp = "CORRUPT_REJECTED"
                corrupt_detail = detail

        record["normalized_doi"] = norm_doi
        record["correction_flags"] = correction_flags
        if correction_flags:
            warnings.append(
                "correction_flags="
                + json.dumps(
                    {"doi": norm_doi, "line": line_no, "flags": correction_flags},
                    sort_keys=True,
                )
            )

        if editorial_flag in BLOCKING_EDITORIAL_FLAGS:
            record["editorial_notice"] = editorial_flag
            blocked_stamp = f"{editorial_flag.upper()}_BLOCKED"
            is_active_t1_t3 = _claims_active_t1_t3(record, candidate_stamp)
            record["provenance_candidate"] = blocked_stamp
            stamped_records.append(record)
            if is_active_t1_t3:
                errors.append(
                    f"Line {line_no} ({norm_doi}): active T1-T3 record flagged '{editorial_flag}' "
                    "— blocked from synthesis."
                )
            else:
                warnings.append(
                    f"Line {line_no} ({norm_doi}): '{editorial_flag}' notice detected — excluded from paywall queue."
                )
            continue

        if editorial_flag in WARNING_EDITORIAL_FLAGS:
            record["editorial_notice"] = editorial_flag
            warnings.append(
                f"Line {line_no} ({norm_doi}): editorial notice '{editorial_flag}' flagged for human review."
            )

        if corrupt_detail is not None:
            errors.append(
                f"Line {line_no} ({norm_doi}): corrupt/disguised fulltext ({corrupt_detail})"
            )
            record["provenance_candidate"] = "CORRUPT_REJECTED"
            stamped_records.append(record)
        elif local_path_raw:
            record["provenance_candidate"] = candidate_stamp
            stamped_records.append(record)
        else:
            record["provenance_candidate"] = "T4_DOI_ABSTRACT_PUBLIC"
            stamped_records.append(record)
            if access in ("paywalled", "abstract_only", "closed", ""):
                paywall_rows.append(
                    {
                        "normalized_doi": norm_doi,
                        "title": title,
                        "access": access or "paywalled",
                        "provenance_candidate": "T4_DOI_ABSTRACT_PUBLIC",
                        "source_line": str(line_no),
                    }
                )

    for warn in warnings:
        print(f"WARNING: {warn}", file=sys.stderr)

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "normalized_doi",
                "title",
                "access",
                "provenance_candidate",
                "source_line",
            ],
        )
        writer.writeheader()
        writer.writerows(paywall_rows)

    return stamped_records, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verify_sources.py",
        description=(
            "Normalize DOIs, detect duplicates, verify %PDF- and JATS/XML "
            "(<?xml, <!DOCTYPE article, <article, <pmc-articleset) via ElementTree, "
            "flag corrigendum/erratum/correction_doi/expression_of_concern notices, "
            "block retracted/withdrawn T1-T3 DOIs, and queue missing paywalled PDFs."
        ),
    )
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Path to input JSONL source manifest.",
    )
    parser.add_argument(
        "--output-csv",
        default=Path("requests/author_pdf_queue.csv"),
        type=Path,
        help="Path to output CSV for missing paywalled PDFs (default: requests/author_pdf_queue.csv).",
    )
    parser.add_argument(
        "--base-dir",
        default=Path("."),
        type=Path,
        help="Base directory for resolving relative local_path entries (default: current directory).",
    )
    parser.add_argument(
        "--out-json",
        default=None,
        type=Path,
        help="Optional output JSON path containing stamped records and correction_flags.",
    )
    args = parser.parse_args(argv)

    stamped, errors = verify_sources(args.input, args.output_csv, args.base_dir)

    all_correction_flags = [
        {"doi": r.get("normalized_doi"), "flags": r.get("correction_flags")}
        for r in stamped
        if r.get("correction_flags")
    ]
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(
            json.dumps(
                {
                    "records": stamped,
                    "correction_flags": all_correction_flags,
                    "errors": errors,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    for rec in stamped:
        suffix = ""
        if rec.get("correction_flags"):
            suffix = " [correction_flags=" + ",".join(f["type"] for f in rec["correction_flags"]) + "]"
        print(f"{rec.get('normalized_doi')} -> {rec.get('provenance_candidate')}{suffix}")

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    print(
        f"OK: verified {len(stamped)} source(s); "
        f"correction_flags={len(all_correction_flags)}; "
        f"paywall queue written to {args.output_csv.as_posix()}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
