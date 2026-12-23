#!/usr/bin/env python3
"""Verify reported confidence intervals, sample counts, subgroup totals, and T1-T3 pooling parity."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

POOLABLE_PREFIXES = ("T1", "T2", "T3")


def _tier_prefix(raw: str | None) -> str | None:
    if not raw:
        return None
    t = str(raw).strip().upper()
    for prefix in ("T1", "T2", "T3", "T4", "T5"):
        if t == prefix or t.startswith(f"{prefix}_"):
            return prefix
    return None


def _check_ci_bounds(label: str, block: dict[str, Any], errors: list[str]) -> None:
    try:
        eff = float(block["effect"])
        lo = float(block["ci_low"])
        hi = float(block["ci_high"])
    except (KeyError, TypeError, ValueError) as exc:
        errors.append(f"{label}: missing or non-numeric effect/ci_low/ci_high ({exc}).")
        return

    if not (lo <= eff <= hi):
        errors.append(
            f"{label}: invalid interval ordering ci_low={lo} <= effect={eff} <= ci_high={hi} violated."
        )


def verify_effect_parity(payload: dict[str, Any], tol: float = 1e-4) -> tuple[dict[str, Any], bool]:
    errors: list[str] = []
    canonical = payload.get("canonical")
    reported = payload.get("reported")

    if not isinstance(canonical, dict) or not isinstance(reported, dict):
        return {"verdict": "FAIL", "errors": ["Payload must contain 'canonical' and 'reported' objects."]}, False

    # 1. Total sample count check
    can_total = canonical.get("total_n")
    rep_total = reported.get("total_n")
    if can_total != rep_total:
        errors.append(f"total_n mismatch: canonical={can_total!r}, reported={rep_total!r}.")

    # 2. Subgroup totals and per-subgroup parity
    can_subs = canonical.get("subgroups") or {}
    rep_subs = reported.get("subgroups") or {}

    if set(can_subs.keys()) != set(rep_subs.keys()):
        errors.append(
            f"Subgroup key mismatch: canonical={sorted(can_subs.keys())}, reported={sorted(rep_subs.keys())}."
        )

    can_sub_sum = 0
    rep_sub_sum = 0
    for name in sorted(set(can_subs.keys()) & set(rep_subs.keys())):
        c = can_subs[name]
        r = rep_subs[name]

        tier = _tier_prefix(c.get("provenance_tier") or c.get("tier"))
        if tier is not None and tier not in POOLABLE_PREFIXES:
            errors.append(
                f"Subgroup '{name}' has non-poolable tier '{tier}' (T4/T5 excluded from pooling)."
            )

        c_n = c.get("n")
        r_n = r.get("n")
        if c_n != r_n:
            errors.append(f"Subgroup '{name}' sample count mismatch: canonical={c_n!r}, reported={r_n!r}.")
        if isinstance(c_n, int) and not isinstance(c_n, bool):
            can_sub_sum += c_n
        if isinstance(r_n, int) and not isinstance(r_n, bool):
            rep_sub_sum += r_n

        _check_ci_bounds(f"canonical.subgroups.{name}", c, errors)
        _check_ci_bounds(f"reported.subgroups.{name}", r, errors)

        for field in ("effect", "ci_low", "ci_high"):
            if field in c and field in r:
                try:
                    diff = abs(float(c[field]) - float(r[field]))
                except (TypeError, ValueError):
                    errors.append(f"Subgroup '{name}' non-numeric '{field}'.")
                    continue
                if diff > tol:
                    errors.append(
                        f"Subgroup '{name}' {field} mismatch: canonical={c[field]}, reported={r[field]}."
                    )

    if can_subs and can_sub_sum != can_total:
        errors.append(
            f"Canonical subgroup n sum ({can_sub_sum}) != canonical total_n ({can_total})."
        )
    if rep_subs and rep_sub_sum != rep_total:
        errors.append(
            f"Reported subgroup n sum ({rep_sub_sum}) != reported total_n ({rep_total})."
        )

    # 3. Pooled summary parity
    can_pool = canonical.get("pooled")
    rep_pool = reported.get("pooled")
    if isinstance(can_pool, dict) and isinstance(rep_pool, dict):
        if can_pool.get("n") != rep_pool.get("n"):
            errors.append(
                f"Pooled n mismatch: canonical={can_pool.get('n')!r}, reported={rep_pool.get('n')!r}."
            )
        _check_ci_bounds("canonical.pooled", can_pool, errors)
        _check_ci_bounds("reported.pooled", rep_pool, errors)
        for field in ("effect", "ci_low", "ci_high"):
            if field in can_pool and field in rep_pool:
                try:
                    diff = abs(float(can_pool[field]) - float(rep_pool[field]))
                except (TypeError, ValueError):
                    errors.append(f"Pooled non-numeric '{field}'.")
                    continue
                if diff > tol:
                    errors.append(
                        f"Pooled {field} mismatch: canonical={can_pool[field]}, reported={rep_pool[field]}."
                    )

    passed = len(errors) == 0
    return {
        "verdict": "PASS" if passed else "FAIL",
        "subgroup_count": len(can_subs),
        "total_n": can_total,
        "errors": errors,
    }, passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check_effect_parity.py",
        description="Verify reported CIs, sample counts, subgroup totals, and T1-T3 pooling against canonical JSON.",
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to stats parity JSON.")
    parser.add_argument(
        "--tol",
        type=float,
        default=1e-4,
        help="Numeric tolerance for effect-size and CI comparison (default: 1e-4).",
    )
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"ERROR: Input file not found: {args.input}", file=sys.stderr)
        return 1

    payload = json.loads(args.input.read_text(encoding="utf-8"))
    report, passed = verify_effect_parity(payload, tol=args.tol)

    for err in report["errors"]:
        print(f"ERROR: {err}", file=sys.stderr)

    print(json.dumps(report, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
