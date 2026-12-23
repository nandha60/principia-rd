#!/usr/bin/env python3
"""Build deterministic Trust Cards and Claim Radar tallies from T1-T3 linked evidence."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

VALID_POLARITIES = ("supporting", "contrasting", "mentioning")
VALID_DIRECTIONS = {"supported", "contested", "mixed", "insufficient"}
ACTIVE_TIERS = {"T1", "T2", "T3"}


def _tier_prefix(raw: Any) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    upper = raw.strip().upper()
    for prefix in ("T1", "T2", "T3", "T4", "T5"):
        if upper == prefix or upper.startswith(f"{prefix}_"):
            return prefix
    return None


def _compute_direction(supporting: int, contrasting: int) -> str:
    if supporting == 0 and contrasting == 0:
        return "insufficient"
    if supporting > 0 and contrasting == 0:
        return "supported"
    if contrasting > 0 and supporting == 0:
        return "contested"
    return "mixed"


def build_trust_cards(payload: Any) -> tuple[dict[str, Any], bool]:
    violations: list[str] = []

    if isinstance(payload, dict) and isinstance(payload.get("claims"), list):
        claims = payload["claims"]
    elif isinstance(payload, list):
        claims = payload
    else:
        return {
            "verdict": "FAIL",
            "claim_count": 0,
            "trust_cards": [],
            "violations": ["Input JSON must be a list or an object containing a 'claims' list."],
        }, False

    cards: list[dict[str, Any]] = []
    for idx, claim in enumerate(claims, start=1):
        if not isinstance(claim, dict):
            violations.append(f"claims[{idx}] must be an object.")
            continue

        claim_id = str(claim.get("claim_id") or "").strip()
        claim_text = str(claim.get("claim_text") or "").strip()
        linked = claim.get("linked_evidence")

        if not claim_id:
            violations.append(f"claims[{idx}] missing non-empty 'claim_id'.")
            claim_id = f"claim-{idx}"
        if not claim_text:
            violations.append(f"claims[{idx}] ({claim_id}) missing non-empty 'claim_text'.")
        if not isinstance(linked, list):
            violations.append(f"claims[{idx}] ({claim_id}) missing 'linked_evidence' list.")
            linked = []

        tallies = {"supporting": 0, "contrasting": 0, "mentioning": 0}
        excluded_t4_t5: list[str] = []
        evidence_refs: list[dict[str, Any]] = []

        for e_idx, ev in enumerate(linked, start=1):
            if not isinstance(ev, dict):
                violations.append(f"{claim_id}.linked_evidence[{e_idx}] must be an object.")
                continue

            source_id = str(ev.get("source_id") or "").strip()
            if not source_id:
                violations.append(
                    f"{claim_id}.linked_evidence[{e_idx}] missing non-empty 'source_id'."
                )

            raw_tier = ev.get("provenance_tier") if "provenance_tier" in ev else ev.get("tier")
            tier = _tier_prefix(raw_tier)
            if tier is None:
                violations.append(
                    f"{claim_id}.linked_evidence[{e_idx}] ({source_id or 'unknown'}): invalid provenance_tier {raw_tier!r}."
                )
                continue

            polarity = str(ev.get("polarity") or "").strip().lower()
            if polarity not in VALID_POLARITIES:
                violations.append(
                    f"{claim_id}.linked_evidence[{e_idx}] ({source_id or 'unknown'}): invalid polarity {polarity!r}; expected {list(VALID_POLARITIES)}."
                )
                continue

            passage_quote = ev.get("passage_quote")
            has_quote = isinstance(passage_quote, str) and bool(passage_quote.strip())

            if tier in {"T4", "T5"}:
                counts_active = ev.get("count_toward_consensus") is True
                explicitly_excluded = ev.get("excluded_from_consensus") is True
                if counts_active or (polarity in {"supporting", "contrasting"} and not explicitly_excluded):
                    violations.append(
                        f"{claim_id}.linked_evidence[{e_idx}] ({source_id}): {tier} record cannot count toward active consensus."
                    )
                else:
                    excluded_t4_t5.append(source_id or f"ev-{e_idx}")
                continue

            # T1-T3 active evidence
            if polarity in {"supporting", "contrasting"} and not has_quote:
                violations.append(
                    f"{claim_id}.linked_evidence[{e_idx}] ({source_id}): {polarity} entry missing non-empty 'passage_quote'."
                )

            tallies[polarity] += 1
            evidence_refs.append(
                {
                    "source_id": source_id,
                    "tier": tier,
                    "polarity": polarity,
                    "passage_quote": passage_quote.strip() if has_quote else "",
                }
            )

        computed_direction = _compute_direction(tallies["supporting"], tallies["contrasting"])
        claimed_raw = claim.get("consensus_direction")
        if claimed_raw is None:
            claimed_raw = claim.get("claimed_consensus_direction")

        if claimed_raw is not None:
            claimed = str(claimed_raw).strip().lower()
            if claimed not in VALID_DIRECTIONS:
                violations.append(
                    f"{claim_id}: invalid consensus_direction {claimed_raw!r}; expected {sorted(VALID_DIRECTIONS)}."
                )
            elif claimed == "supported" and tallies["contrasting"] > 0:
                violations.append(
                    f"{claim_id}: claims consensus_direction='supported' while contrasting={tallies['contrasting']} > 0."
                )

        cards.append(
            {
                "claim_id": claim_id,
                "claim_text": claim_text,
                "radar": tallies,
                "consensus_direction": computed_direction,
                "claimed_consensus_direction": str(claimed_raw).strip().lower() if claimed_raw is not None else None,
                "excluded_t4_t5": excluded_t4_t5,
                "evidence_count_t1_t3": len(evidence_refs),
                "evidence": evidence_refs,
            }
        )

    passed = len(violations) == 0
    return {
        "verdict": "PASS" if passed else "FAIL",
        "claim_count": len(cards),
        "trust_cards": cards,
        "violations": violations,
    }, passed


def render_markdown(report: dict[str, Any]) -> str:
    lines = ["# Trust Cards & Claim Radar", ""]
    for card in report.get("trust_cards", []):
        radar = card["radar"]
        lines.append(f"## `{card['claim_id']}` — `{card['consensus_direction']}`")
        lines.append(f"> {card['claim_text']}")
        lines.append("")
        lines.append(
            f"- **Claim Radar (`T1`–`T3` only)**: "
            f"supporting=`{radar['supporting']}` | "
            f"contrasting=`{radar['contrasting']}` | "
            f"mentioning=`{radar['mentioning']}`"
        )
        if card["excluded_t4_t5"]:
            lines.append(f"- **Excluded `T4`/`T5`**: {', '.join(card['excluded_t4_t5'])}")
        for ev in card["evidence"]:
            if ev["passage_quote"]:
                lines.append(
                    f"  - [{ev['polarity']}] `{ev['source_id']}` (`{ev['tier']}`): \"{ev['passage_quote']}\""
                )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="build_trust_cards.py",
        description=(
            "Build deterministic Trust Cards and Claim Radar tallies using T1-T3 evidence only. "
            "Blocks T4/T5 consensus leakage, missing passage quotes, and false 'supported' claims."
        ),
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to claims JSON file.")
    parser.add_argument(
        "--out-md",
        default=None,
        type=Path,
        help="Optional output Markdown path for Trust Card micro-artifacts.",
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

    report, passed = build_trust_cards(payload)

    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(render_markdown(report), encoding="utf-8")

    for v in report["violations"]:
        print(f"ERROR: {v}", file=sys.stderr)

    print(json.dumps(report, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
