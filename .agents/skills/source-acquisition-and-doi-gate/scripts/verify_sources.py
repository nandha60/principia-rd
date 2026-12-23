#!/usr/bin/env python3
"""Deterministic DOI deduplication, magic-byte fulltext gate, and paywall queue generator."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)


def normalize_doi(raw_doi: str) -> str:
    cleaned = raw_doi.strip()
    cleaned = DOI_PREFIX_RE.sub("", cleaned)
    return cleaned.strip().lower()


def check_magic_bytes(file_path: Path) -> tuple[bool, str]:
    if not file_path.is_file():
        return False, f"missing file: {file_path}"
    try:
        header = file_path.read_bytes()[:64]
    except OSError as exc:
        return False, f"unreadable file {file_path}: {exc}"

    if header.startswith(b"%PDF-"):
        return True, "pdf"

    stripped = header.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped.startswith(b"<?xml"):
        return True, "xml"

    preview = header[:32].decode("utf-8", errors="replace").replace("\n", " ")
    return False, f"invalid magic bytes (expected %PDF- or <?xml, got {preview!r})"


BLOCKING_EDITORIAL_FLAGS = {"retracted", "withdrawn"}
WARNING_EDITORIAL_FLAGS = {"expression_of_concern"}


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
            "Normalize DOIs, detect duplicates, verify %PDF-/<?xml magic bytes, "
            "block retracted/withdrawn T1-T3 DOIs, queue missing paywalled PDFs, "
            "and stamp provenance candidates."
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
    args = parser.parse_args(argv)

    stamped, errors = verify_sources(args.input, args.output_csv, args.base_dir)

    for rec in stamped:
        print(
            f"{rec.get('normalized_doi')} -> {rec.get('provenance_candidate')}"
        )

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    print(
        f"OK: verified {len(stamped)} source(s); "
        f"paywall queue written to {args.output_csv.as_posix()}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
