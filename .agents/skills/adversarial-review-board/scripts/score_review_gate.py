#!/usr/bin/env python3
"""Deterministic release-gate scorer for the 8-axis Adversarial Review Board."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REQUIRED_AXES = (
    "Novelty",
    "Problem/Bottleneck Urgency",
    "Methodological Rigor",
    "Evidence-Tier Integrity",
    "Quantitative/Statistical Parity",
    "Visual/Schematic Compliance",
    "Grounded Prose/Voice",
    "Reporting & AI-Disclosure Readiness",
)

MIN_AXIS_SCORE = 7.0
MIN_OVERALL_SCORE = 8.0


def evaluate_scorecard(payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    axis_scores = payload.get("axis_scores")
    axis_weights = payload.get("axis_weights") or {}
    human_signoff = payload.get("human_signoff_complete")
    open_blockers = payload.get("open_blockers")

    blockers: list[str] = []

    if not isinstance(axis_scores, dict):
        return {
            "verdict": "FAIL",
            "overall_score": 0.0,
            "blockers": ["Missing or invalid 'axis_scores' mapping."],
        }, False

    weighted_sum = 0.0
    total_weight = 0.0

    for axis in REQUIRED_AXES:
        if axis not in axis_scores:
            blockers.append(f"Missing required axis score: '{axis}'")
            continue
        try:
            score = float(axis_scores[axis])
        except (TypeError, ValueError):
            blockers.append(f"Non-numeric score for axis '{axis}': {axis_scores[axis]!r}")
            continue

        if not (0.0 <= score <= 10.0):
            blockers.append(f"Score out of [0, 10] range for '{axis}': {score}")
        elif score < MIN_AXIS_SCORE:
            blockers.append(
                f"Axis '{axis}' scored {score:.2f} (< {MIN_AXIS_SCORE:.1f} minimum)"
            )

        weight = float(axis_weights.get(axis, 1.0))
        if weight <= 0:
            blockers.append(f"Invalid non-positive weight for '{axis}': {weight}")
            continue
        weighted_sum += score * weight
        total_weight += weight

    overall = round(weighted_sum / total_weight, 4) if total_weight > 0 else 0.0
    if overall < MIN_OVERALL_SCORE:
        blockers.append(
            f"Weighted overall score {overall:.2f} (< {MIN_OVERALL_SCORE:.1f} minimum)"
        )

    if human_signoff is not True:
        blockers.append("human_signoff_complete is not true")

    if not isinstance(open_blockers, int) or isinstance(open_blockers, bool) or open_blockers < 0:
        blockers.append(f"Invalid open_blockers count: {open_blockers!r}")
    elif open_blockers > 0:
        blockers.append(f"open_blockers is {open_blockers} (must be 0)")

    passed = len(blockers) == 0
    return {
        "verdict": "PASS" if passed else "FAIL",
        "overall_score": overall,
        "min_axis_threshold": MIN_AXIS_SCORE,
        "min_overall_threshold": MIN_OVERALL_SCORE,
        "human_signoff_complete": human_signoff,
        "open_blockers": open_blockers,
        "blockers": blockers,
    }, passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="score_review_gate.py",
        description="Evaluate 8-axis Review Board scorecard against >=8.0 overall and >=7.0 per-axis gate.",
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to scorecard JSON.")
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"ERROR: Scorecard file not found: {args.input}", file=sys.stderr)
        return 1

    payload = json.loads(args.input.read_text(encoding="utf-8"))
    result, passed = evaluate_scorecard(payload)
    print(json.dumps(result, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
