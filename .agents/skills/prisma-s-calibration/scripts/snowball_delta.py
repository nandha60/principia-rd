#!/usr/bin/env python3
"""Forward/backward citation snowballing delta checker against a locked local ledger."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def normalize_doi(raw_doi: str) -> str:
    cleaned = DOI_PREFIX_RE.sub("", raw_doi.strip())
    return cleaned.strip().lower()


def parse_iso_date(raw: str, label: str) -> date:
    s = raw.strip()
    if not ISO_DATE_RE.match(s):
        raise ValueError(f"{label}: invalid ISO date {raw!r} (expected YYYY-MM-DD).")
    return date.fromisoformat(s)


def load_ledger_dois(ledger_path: Path) -> set[str]:
    if not ledger_path.is_file():
        raise FileNotFoundError(f"Ledger file not found: {ledger_path}")

    raw_text = ledger_path.read_text(encoding="utf-8")
    records: list[Any]
    if ledger_path.suffix.lower() == ".jsonl":
        records = []
        for idx, line in enumerate(raw_text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                records.append(json.loads(stripped))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Ledger line {idx}: invalid JSON: {exc}") from exc
    else:
        data = json.loads(raw_text)
        if isinstance(data, list):
            records = data
        elif isinstance(data, dict):
            entries = data.get("entries")
            recs = data.get("records")
            if isinstance(entries, list):
                records = entries
            elif isinstance(recs, list):
                records = recs
            else:
                raise ValueError(
                    "Ledger JSON object must contain an 'entries' or 'records' list."
                )
        else:
            raise ValueError("Ledger JSON must be a list or object.")

    locked_ids: set[str] = set()
    for idx, rec in enumerate(records, start=1):
        if not isinstance(rec, dict):
            raise ValueError(f"Ledger record {idx}: expected JSON object.")
        for key in ("normalized_doi", "doi"):
            val = rec.get(key)
            if isinstance(val, str) and val.strip():
                locked_ids.add(normalize_doi(val))
        src = rec.get("source")
        if isinstance(src, dict):
            ref = src.get("ref")
            kind = str(src.get("kind", "")).strip().lower()
            if isinstance(ref, str) and ref.strip() and (kind == "doi" or ref.strip().startswith("10.")):
                locked_ids.add(normalize_doi(ref))
        rec_id = rec.get("id")
        if isinstance(rec_id, str) and rec_id.strip():
            locked_ids.add(rec_id.strip().lower())
    return locked_ids


def load_graph_refs(graph_path: Path) -> list[dict[str, Any]]:
    if not graph_path.is_file():
        raise FileNotFoundError(f"Graph file not found: {graph_path}")

    data = json.loads(graph_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Citation graph JSON root must be an object.")

    buckets = ("forward", "backward", "candidates")
    if not any(isinstance(data.get(b), list) for b in buckets):
        raise ValueError(
            "Citation graph JSON must contain at least one list field: 'forward', 'backward', or 'candidates'."
        )

    refs: list[dict[str, Any]] = []
    for direction in buckets:
        items = data.get(direction)
        if items is None:
            continue
        if not isinstance(items, list):
            raise ValueError(f"Graph field '{direction}' must be a list.")
        for idx, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                raise ValueError(f"Graph {direction}[{idx}] must be an object.")
            raw_doi = item.get("doi")
            if not isinstance(raw_doi, str) or not raw_doi.strip():
                raise ValueError(f"Graph {direction}[{idx}] missing required non-empty 'doi'.")
            raw_date = item.get("publication_date")
            if not isinstance(raw_date, str) or not raw_date.strip():
                raise ValueError(
                    f"Graph {direction}[{idx}] missing required non-empty 'publication_date'."
                )
            pub_date = parse_iso_date(raw_date, f"Graph {direction}[{idx}].publication_date")
            norm_doi = normalize_doi(raw_doi)
            if not norm_doi:
                raise ValueError(f"Graph {direction}[{idx}] normalized DOI is empty.")
            refs.append(
                {
                    "doi": norm_doi,
                    "publication_date": pub_date.isoformat(),
                    "direction": direction,
                    "title": str(item.get("title", "")).strip(),
                    "seed_doi": normalize_doi(str(item.get("seed_doi", "")))
                    if item.get("seed_doi")
                    else None,
                    "_date_obj": pub_date,
                }
            )
    return refs


def compute_snowball_delta(
    refs: list[dict[str, Any]],
    locked_ids: set[str],
    since_cutoff: date | None,
) -> dict[str, Any]:
    seen_graph_dois: set[str] = set()
    duplicate_in_graph: list[str] = []
    already_screened: list[dict[str, Any]] = []
    pre_cutoff: list[dict[str, Any]] = []
    novel_candidates: list[dict[str, Any]] = []

    for entry in refs:
        doi = entry["doi"]
        pub_date: date = entry["_date_obj"]
        clean = {k: v for k, v in entry.items() if k != "_date_obj"}

        if doi in seen_graph_dois:
            duplicate_in_graph.append(doi)
            continue
        seen_graph_dois.add(doi)

        if doi in locked_ids:
            already_screened.append(clean)
        elif since_cutoff is not None and pub_date < since_cutoff:
            pre_cutoff.append(clean)
        else:
            novel_candidates.append(clean)

    return {
        "schema_version": "0.1.0",
        "since_cutoff": since_cutoff.isoformat() if since_cutoff else None,
        "ledger_locked_count": len(locked_ids),
        "graph_total_refs": len(refs),
        "counts": {
            "novel_candidates": len(novel_candidates),
            "already_screened": len(already_screened),
            "pre_cutoff": len(pre_cutoff),
            "duplicate_in_graph": len(duplicate_in_graph),
        },
        "novel_candidates": novel_candidates,
        "already_screened": already_screened,
        "pre_cutoff": pre_cutoff,
        "duplicate_in_graph": duplicate_in_graph,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="snowball_delta.py",
        description=(
            "Deduplicate forward/backward citation graph candidates against an existing "
            "local ledger JSON/JSONL with optional --since YYYY-MM-DD living-review cutoff."
        ),
    )
    parser.add_argument(
        "--graph",
        required=True,
        type=Path,
        help="Path to seed/candidate citation graph JSON.",
    )
    parser.add_argument(
        "--ledger",
        required=True,
        type=Path,
        help="Path to existing local evidence ledger JSON/JSONL.",
    )
    parser.add_argument(
        "--since",
        default=None,
        type=str,
        help="Optional living-review publication date cutoff (YYYY-MM-DD).",
    )
    args = parser.parse_args(argv)

    try:
        since_date = parse_iso_date(args.since, "--since") if args.since else None
        locked_ids = load_ledger_dois(args.ledger)
        refs = load_graph_refs(args.graph)
        summary = compute_snowball_delta(refs, locked_ids, since_date)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
