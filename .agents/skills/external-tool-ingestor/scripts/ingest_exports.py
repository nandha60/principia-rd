#!/usr/bin/env python3
"""Normalize and merge Tier A/B literature exports with strict T4 methodology blocking."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)

TIER_A_TOOLS = {"openalex", "unpaywall", "pubmed", "europe_pmc", "europepmc"}
TIER_B_TOOLS = {"scopus", "wos", "leapspace", "elsevier_leapspace", "consensus", "elicit"}

FULLTEXT_METHODOLOGY_FIELDS = (
    "methodology",
    "fulltext_methods",
    "experimental_protocol",
    "sample_size",
    "control_group",
    "statistical_method",
    "dosage_regimen",
)


def normalize_doi(raw: str) -> str:
    cleaned = DOI_PREFIX_RE.sub("", raw.strip())
    return cleaned.strip().lower()


def assign_provenance(tool: str, read_depth: str, has_local_fulltext: bool) -> str:
    depth = read_depth.strip().lower()
    t = tool.strip().lower()
    if has_local_fulltext or depth == "fulltext_local":
        return "T2_FULLTEXT_LOCAL"
    if t in TIER_B_TOOLS and depth in {
        "licensed_fulltext_extract",
        "fulltext_extract",
        "targeted_extract",
        "compare_table",
        "trust_card",
    }:
        return "T3_LICENSED_FULLTEXT_EXTRACT"
    return "T4_DOI_ABSTRACT_PUBLIC"


def load_input_records(input_path: Path) -> list[dict[str, Any]]:
    suffix = input_path.suffix.lower()
    text = input_path.read_text(encoding="utf-8")
    if suffix == ".csv":
        return [dict(row) for row in csv.DictReader(text.splitlines())]
    if suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    data = json.loads(text)
    if isinstance(data, dict) and isinstance(data.get("records"), list):
        return data["records"]
    if isinstance(data, list):
        return data
    raise ValueError(f"Unsupported JSON root structure in {input_path}")


def normalize_records(
    raw_records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    merged: dict[str, dict[str, Any]] = {}
    block_events: list[str] = []

    for idx, rec in enumerate(raw_records, start=1):
        doi_raw = str(rec.get("doi", "")).strip()
        doi = normalize_doi(doi_raw) if doi_raw else f"no-doi-{idx}"
        tool = str(rec.get("extraction_tool") or rec.get("source_tool") or "unknown").strip().lower()
        read_depth = str(rec.get("read_depth") or "abstract_only").strip().lower()
        has_local = bool(rec.get("local_fulltext_verified", False))

        tier = assign_provenance(tool, read_depth, has_local)

        normalized: dict[str, Any] = {
            "doi": doi,
            "title": str(rec.get("title", "")).strip(),
            "extraction_tool": tool,
            "read_depth": read_depth,
            "provenance_tier": tier,
            "abstract": rec.get("abstract"),
            "blocked_fields": [],
        }

        for field in FULLTEXT_METHODOLOGY_FIELDS:
            if field in rec and rec[field] not in (None, "", [], {}):
                if tier == "T4_DOI_ABSTRACT_PUBLIC":
                    normalized["blocked_fields"].append(field)
                    block_events.append(
                        f"BLOCKED record {idx} ({doi}, {tier}): stripped unstated full-text field '{field}'"
                    )
                else:
                    normalized[field] = rec[field]

        merged[doi] = normalized

    return list(merged.values()), block_events


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ingest_exports.py",
        description="Normalize Tier A/B literature exports and enforce T4 methodology field blocking.",
    )
    parser.add_argument("--input", required=True, type=Path, help="Input JSON, JSONL, or CSV export.")
    parser.add_argument(
        "--output",
        default=None,
        type=Path,
        help="Optional output JSON file for normalized records.",
    )
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"ERROR: Input file not found: {args.input}", file=sys.stderr)
        return 1

    raw_records = load_input_records(args.input)
    normalized, block_events = normalize_records(raw_records)

    for event in block_events:
        print(event, file=sys.stderr)

    result = {
        "schema_version": "0.1.0",
        "record_count": len(normalized),
        "blocked_count": len(block_events),
        "records": normalized,
    }

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
