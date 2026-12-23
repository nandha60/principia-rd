#!/usr/bin/env python3
"""Audit evidence claims for contradiction clusters, T4/T5 exclusion, and table-vs-prose numeric parity."""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

READ_DEPTH_MAP = {
    "full_text": "FULL_TEXT",
    "fulltext_local": "FULL_TEXT",
    "licensed_fulltext_extract": "FULL_TEXT",
    "fulltext_extract": "FULL_TEXT",
    "targeted_passages": "TARGETED_PASSAGES",
    "targeted_extract": "TARGETED_PASSAGES",
    "compare_table": "TARGETED_PASSAGES",
    "trust_card": "TARGETED_PASSAGES",
    "abstract_only": "ABSTRACT_ONLY",
    "metadata_only": "ABSTRACT_ONLY",
}

POOLABLE_TIERS = {"T1", "T2", "T3", "T2_FULLTEXT_LOCAL", "T3_LICENSED_FULLTEXT_EXTRACT"}


def normalize_read_depth(raw: str, record_id: str, warnings: list[str]) -> str:
    canonical_set = {"FULL_TEXT", "TARGETED_PASSAGES", "ABSTRACT_ONLY"}
    if raw in canonical_set:
        return raw
    mapped = READ_DEPTH_MAP.get(raw.strip().lower())
    if mapped:
        warnings.append(
            f"WARNING: record '{record_id}' read_depth {raw!r} normalized to '{mapped}'."
        )
        return mapped
    warnings.append(
        f"WARNING: record '{record_id}' unknown read_depth {raw!r}; defaulting to 'ABSTRACT_ONLY'."
    )
    return "ABSTRACT_ONLY"


def _tier_prefix(tier: str) -> str:
    t = tier.strip().upper()
    for prefix in ("T1", "T2", "T3", "T4", "T5"):
        if t == prefix or t.startswith(f"{prefix}_"):
            return prefix
    return "T4"


def audit_bundle(
    payload: dict[str, Any],
    tables_and_prose_override: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str], list[str]]:
    warnings: list[str] = []
    mismatches: list[str] = []

    records = payload.get("records") or []
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    excluded_t4_t5: list[dict[str, Any]] = []

    for idx, rec in enumerate(records, start=1):
        rec_id = str(rec.get("id") or f"rec-{idx}")
        raw_depth = str(rec.get("read_depth") or "ABSTRACT_ONLY")
        norm_depth = normalize_read_depth(raw_depth, rec_id, warnings)
        tier_raw = str(rec.get("provenance_tier") or rec.get("tier") or "T4")
        tier = _tier_prefix(tier_raw)

        normalized_rec = {
            "id": rec_id,
            "doi": rec.get("doi"),
            "tier": tier,
            "read_depth": norm_depth,
            "outcome": str(rec.get("outcome") or "unspecified"),
            "moderator": str(rec.get("moderator") or "none"),
            "direction": str(rec.get("direction") or "unspecified").strip().lower(),
        }

        if tier in {"T1", "T2", "T3"}:
            groups[(normalized_rec["outcome"], normalized_rec["moderator"])].append(
                normalized_rec
            )
        else:
            excluded_t4_t5.append(normalized_rec)

    contradiction_clusters: list[dict[str, Any]] = []
    for (outcome, moderator), items in sorted(groups.items()):
        directions = sorted({it["direction"] for it in items if it["direction"] != "unspecified"})
        if len(directions) > 1:
            contradiction_clusters.append(
                {
                    "outcome": outcome,
                    "moderator": moderator,
                    "directions": directions,
                    "records": items,
                }
            )

    tp = tables_and_prose_override or payload.get("tables_and_prose") or {}
    table_vals = tp.get("table_values") or {}
    prose_vals = tp.get("prose_values") or {}
    canonical_vals = tp.get("canonical_values") or {}

    all_keys = sorted(set(table_vals.keys()) | set(prose_vals.keys()) | set(canonical_vals.keys()))
    for key in all_keys:
        present = {}
        if key in table_vals:
            present["table"] = table_vals[key]
        if key in prose_vals:
            present["prose"] = prose_vals[key]
        if key in canonical_vals:
            present["canonical"] = canonical_vals[key]

        distinct = {json.dumps(v, sort_keys=True) for v in present.values()}
        if len(distinct) > 1:
            mismatches.append(
                f"Numeric/value mismatch for '{key}': "
                + ", ".join(f"{src}={val!r}" for src, val in present.items())
            )

    report = {
        "schema_version": "0.1.0",
        "poolable_record_count": sum(len(v) for v in groups.values()),
        "excluded_t4_t5_count": len(excluded_t4_t5),
        "excluded_t4_t5": excluded_t4_t5,
        "contradiction_clusters": contradiction_clusters,
        "numeric_mismatches": mismatches,
        "warnings": warnings,
    }
    return report, warnings, mismatches


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="audit_ledger_and_tables.py",
        description=(
            "Normalize read_depth casing, cluster discordant T1-T3 claims by outcome/moderator, "
            "exclude T4/T5 from pooling, and verify numeric parity between tables and prose."
        ),
    )
    parser.add_argument("--input", required=True, type=Path, help="Input JSON bundle.")
    parser.add_argument(
        "--tables-and-prose",
        default=None,
        type=Path,
        help="Optional separate tables_and_prose.json path.",
    )
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"ERROR: Input file not found: {args.input}", file=sys.stderr)
        return 1

    payload = json.loads(args.input.read_text(encoding="utf-8"))
    tp_override = None
    if args.tables_and_prose is not None:
        if not args.tables_and_prose.is_file():
            print(f"ERROR: tables_and_prose file not found: {args.tables_and_prose}", file=sys.stderr)
            return 1
        tp_override = json.loads(args.tables_and_prose.read_text(encoding="utf-8"))

    report, warnings, mismatches = audit_bundle(payload, tp_override)
    for w in warnings:
        print(w, file=sys.stderr)

    print(json.dumps(report, indent=2))

    if mismatches:
        for m in mismatches:
            print(f"MISMATCH: {m}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
