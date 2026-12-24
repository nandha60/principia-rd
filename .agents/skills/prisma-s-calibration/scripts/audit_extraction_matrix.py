#!/usr/bin/env python3
"""Deterministic auditor for screening decisions and Compare Table / Study Snapshot extraction matrices."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ALLOWED_EXTRACTION_TIERS = {"T1", "T2", "T3"}


def _tier_prefix(raw: Any) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    t = raw.strip().upper()
    for prefix in ("T1", "T2", "T3", "T4", "T5"):
        if t == prefix or t.startswith(f"{prefix}_"):
            return prefix
    return None


def _is_excluded(decision: str) -> bool:
    return decision in {"excluded", "exclude", "rejected", "reject"}


def _is_included(decision: str) -> bool:
    return decision in {"included", "include", "accepted", "accept"}


def audit_matrix(
    payload: Any,
    identified_count: int | None = None,
    duplicates_removed: int | None = None,
) -> tuple[dict[str, Any], bool]:
    violations: list[str] = []

    if not isinstance(payload, dict):
        return {
            "verdict": "FAIL",
            "screening_count": 0,
            "included_count": 0,
            "excluded_count": 0,
            "extracted_row_count": 0,
            "extracted_cell_count": 0,
            "violations": ["Root JSON value must be an object."],
        }, False

    screening = payload.get("screening_records")
    extracted = payload.get("extracted_rows")
    if extracted is None:
        extracted = payload.get("compare_table")

    if not isinstance(screening, list) and not isinstance(extracted, list):
        return {
            "verdict": "FAIL",
            "screening_count": 0,
            "included_count": 0,
            "excluded_count": 0,
            "extracted_row_count": 0,
            "extracted_cell_count": 0,
            "violations": [
                "JSON must contain at least one list: 'screening_records' or 'extracted_rows'/'compare_table'."
            ],
        }, False

    screening_list = screening if isinstance(screening, list) else []
    extracted_list = extracted if isinstance(extracted, list) else []

    if screening is not None and not isinstance(screening, list):
        violations.append("'screening_records' must be a list.")
    if payload.get("extracted_rows") is not None and not isinstance(payload.get("extracted_rows"), list):
        violations.append("'extracted_rows' must be a list.")
    if payload.get("compare_table") is not None and not isinstance(payload.get("compare_table"), list):
        violations.append("'compare_table' must be a list.")

    included_count = 0
    excluded_count = 0
    # (a) Every excluded record must carry an explicit exclusion_reason_code.
    for idx, rec in enumerate(screening_list, start=1):
        if not isinstance(rec, dict):
            violations.append(f"screening_records[{idx}] must be an object.")
            continue
        rec_id = str(rec.get("source_id") or rec.get("id") or f"rec-{idx}")
        decision = str(rec.get("decision") or rec.get("status") or "").strip().lower()
        if not decision:
            violations.append(f"screening_records[{idx}] ({rec_id}) missing 'decision'.")
            continue
        if _is_excluded(decision):
            excluded_count += 1
            reason_code = rec.get("exclusion_reason_code")
            if not isinstance(reason_code, str) or not reason_code.strip():
                violations.append(
                    f"screening_records[{idx}] ({rec_id}): excluded record missing explicit 'exclusion_reason_code'."
                )
        elif _is_included(decision):
            included_count += 1
            tier_raw = rec.get("tier") or rec.get("provenance_tier")
            tier = _tier_prefix(tier_raw)
            if tier in {"T4", "T5"}:
                violations.append(
                    f"screening_records[{idx}] ({rec_id}): non-poolable tier '{tier_raw}' cannot be marked included for extraction."
                )

    cell_count = 0
    # (b) Every included extracted cell binds to source_id with tier in T1..T3 and non-empty quote_ref.
    # (c) Zero T4/T5 records appear as included extracted rows.
    for r_idx, row in enumerate(extracted_list, start=1):
        if not isinstance(row, dict):
            violations.append(f"extracted_rows[{r_idx}] must be an object.")
            continue

        row_id = str(row.get("source_id") or row.get("row_id") or row.get("id") or f"row-{r_idx}")
        row_decision = str(row.get("decision") or row.get("status") or "included").strip().lower()
        if _is_excluded(row_decision):
            reason_code = row.get("exclusion_reason_code")
            if not isinstance(reason_code, str) or not reason_code.strip():
                violations.append(
                    f"extracted_rows[{r_idx}] ({row_id}): excluded row missing 'exclusion_reason_code'."
                )
            continue

        row_tier_raw = row.get("tier") or row.get("provenance_tier")
        row_tier = _tier_prefix(row_tier_raw)
        if row_tier in {"T4", "T5"}:
            violations.append(
                f"extracted_rows[{r_idx}] ({row_id}): prohibited {row_tier} record ({row_tier_raw!r}) in included extracted rows."
            )

        raw_cells = row.get("cells")
        if raw_cells is None:
            cells_iter: list[tuple[str, Any]] = [("row", row)]
        elif isinstance(raw_cells, list):
            cells_iter = [(f"cell[{i}]", c) for i, c in enumerate(raw_cells, start=1)]
        elif isinstance(raw_cells, dict):
            cells_iter = [(f"cells.{k}", v) for k, v in raw_cells.items()]
        else:
            violations.append(f"extracted_rows[{r_idx}] ({row_id}): 'cells' must be a list or object.")
            continue

        for cell_label, cell in cells_iter:
            cell_count += 1
            if not isinstance(cell, dict):
                violations.append(
                    f"extracted_rows[{r_idx}] ({row_id}).{cell_label}: must be an object."
                )
                continue

            source_id = cell.get("source_id")
            if not isinstance(source_id, str) or not source_id.strip():
                violations.append(
                    f"extracted_rows[{r_idx}] ({row_id}).{cell_label}: missing non-empty 'source_id'."
                )

            tier_raw = cell.get("tier") if "tier" in cell else cell.get("provenance_tier")
            tier = _tier_prefix(tier_raw)
            if tier is None:
                violations.append(
                    f"extracted_rows[{r_idx}] ({row_id}).{cell_label}: missing or invalid 'tier' ({tier_raw!r}); expected T1-T3."
                )
            elif tier not in ALLOWED_EXTRACTION_TIERS:
                violations.append(
                    f"extracted_rows[{r_idx}] ({row_id}).{cell_label}: prohibited tier '{tier}' ({tier_raw!r}); only T1-T3 allowed."
                )

            quote_ref = cell.get("quote_ref")
            if not isinstance(quote_ref, str) or not quote_ref.strip():
                violations.append(
                    f"extracted_rows[{r_idx}] ({row_id}).{cell_label}: missing non-empty verbatim 'quote_ref'."
                )

    # (d) Optional PRISMA arithmetic conservation check
    prisma_conservation: dict[str, Any] | None = None
    if identified_count is not None or duplicates_removed is not None:
        if identified_count is None or duplicates_removed is None:
            violations.append(
                "Both --identified-count and --duplicates-removed must be supplied together."
            )
        elif identified_count < 0 or duplicates_removed < 0:
            violations.append(
                f"PRISMA counts must be non-negative (identified={identified_count}, duplicates_removed={duplicates_removed})."
            )
        else:
            effective_included = included_count if screening_list else len(extracted_list)
            lhs = identified_count - duplicates_removed
            rhs = effective_included + excluded_count
            prisma_conservation = {
                "identified_count": identified_count,
                "duplicates_removed": duplicates_removed,
                "screened_expected": lhs,
                "accounted_total": rhs,
                "included_count": effective_included,
                "excluded_count": excluded_count,
                "conserved": lhs == rhs,
            }
            if lhs != rhs:
                violations.append(
                    f"PRISMA conservation failure: (identified {identified_count} - duplicates {duplicates_removed}) = {lhs} "
                    f"!= (included {effective_included} + excluded {excluded_count}) = {rhs}."
                )

    passed = len(violations) == 0
    report: dict[str, Any] = {
        "verdict": "PASS" if passed else "FAIL",
        "screening_count": len(screening_list),
        "included_count": included_count,
        "excluded_count": excluded_count,
        "extracted_row_count": len(extracted_list),
        "extracted_cell_count": cell_count,
        "violations": violations,
    }
    if prisma_conservation is not None:
        report["prisma_conservation"] = prisma_conservation
    return report, passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="audit_extraction_matrix.py",
        description=(
            "Validate screening exclusion_reason_code, extracted cell source_id/T1-T3/quote_ref "
            "bindings, zero T4/T5 rows in Compare Table / Study Snapshot JSON, and optional "
            "PRISMA arithmetic conservation."
        ),
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to extraction matrix JSON.")
    parser.add_argument(
        "--identified-count",
        type=int,
        default=None,
        help="Optional PRISMA identified count for arithmetic conservation check.",
    )
    parser.add_argument(
        "--duplicates-removed",
        type=int,
        default=None,
        help="Optional PRISMA duplicates removed count for arithmetic conservation check.",
    )
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"ERROR: Input file not found: {args.input}", file=sys.stderr)
        return 1

    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"ERROR: Invalid JSON in {args.input}: {exc}", file=sys.stderr)
        return 1

    report, passed = audit_matrix(
        payload,
        identified_count=args.identified_count,
        duplicates_removed=args.duplicates_removed,
    )
    for v in report["violations"]:
        print(f"ERROR: {v}", file=sys.stderr)

    print(json.dumps(report, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
