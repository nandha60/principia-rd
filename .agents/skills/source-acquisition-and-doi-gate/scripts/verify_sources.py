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


def verify_sources(
    input_path: Path,
    output_csv: Path,
    base_dir: Path,
) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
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

        if local_path_raw:
            candidate_path = Path(str(local_path_raw))
            if not candidate_path.is_absolute():
                candidate_path = base_dir / candidate_path
            ok, detail = check_magic_bytes(candidate_path)
            if ok:
                record["normalized_doi"] = norm_doi
                record["provenance_candidate"] = "T2_FULLTEXT_LOCAL"
                stamped_records.append(record)
            else:
                errors.append(
                    f"Line {line_no} ({norm_doi}): corrupt/disguised fulltext ({detail})"
                )
                record["normalized_doi"] = norm_doi
                record["provenance_candidate"] = "CORRUPT_REJECTED"
                stamped_records.append(record)
        else:
            record["normalized_doi"] = norm_doi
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
            "queue missing paywalled PDFs, and stamp provenance candidates."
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
