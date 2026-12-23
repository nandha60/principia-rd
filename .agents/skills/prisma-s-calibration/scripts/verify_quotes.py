#!/usr/bin/env python3
"""Deterministic quote-grounding verifier against a local passage JSON/JSONL corpus."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

QUOTE_TRANS = str.maketrans(
    {
        "\u201c": '"',
        "\u201d": '"',
        "\u2018": "'",
        "\u2019": "'",
        "\u2013": "-",
        "\u2014": "-",
    }
)


def normalize_text(text: str) -> str:
    cleaned = text.translate(QUOTE_TRANS)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()
    return cleaned


def load_records(path: Path, wrapper_key: str) -> list[dict[str, Any]]:
    raw = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".jsonl":
        return [json.loads(line) for line in raw.splitlines() if line.strip()]
    data = json.loads(raw)
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get(wrapper_key), list):
        return data[wrapper_key]
    raise ValueError(f"Unsupported JSON structure in {path}")


def verify_quotes(
    passages: list[dict[str, Any]],
    claims: list[dict[str, Any]],
) -> tuple[dict[str, Any], bool]:
    indexed: list[tuple[str, str, str]] = []
    for p in passages:
        doc_id = str(p.get("doc_id") or p.get("doi") or p.get("id") or "").strip().lower()
        text = str(p.get("text") or p.get("passage") or p.get("content") or "")
        indexed.append((doc_id, text, normalize_text(text)))

    verified: list[dict[str, str]] = []
    ungrounded: list[dict[str, str]] = []

    for idx, claim in enumerate(claims, start=1):
        claim_id = str(claim.get("claim_id") or claim.get("id") or f"claim-{idx}")
        target_doc = str(claim.get("doc_id") or claim.get("doi") or "").strip().lower()
        quote = str(claim.get("quote") or "").strip()

        if not quote:
            ungrounded.append(
                {
                    "claim_id": claim_id,
                    "doc_id": target_doc,
                    "reason": "Empty quote text.",
                    "quote": quote,
                }
            )
            continue

        norm_quote = normalize_text(quote)
        candidates = (
            [entry for entry in indexed if entry[0] == target_doc]
            if target_doc
            else indexed
        )

        matched_mode: str | None = None
        for _, raw_passage, norm_passage in candidates:
            if quote in raw_passage:
                matched_mode = "exact"
                break
            if norm_quote and norm_quote in norm_passage:
                matched_mode = "normalized"
                break

        if matched_mode:
            verified.append(
                {
                    "claim_id": claim_id,
                    "doc_id": target_doc,
                    "match_mode": matched_mode,
                }
            )
        else:
            reason = (
                f"No matching doc_id '{target_doc}' in corpus."
                if target_doc and not candidates
                else "Quote not found in corpus passages (exact or normalized)."
            )
            ungrounded.append(
                {
                    "claim_id": claim_id,
                    "doc_id": target_doc,
                    "reason": reason,
                    "quote": quote,
                }
            )

    passed = len(ungrounded) == 0 and len(claims) > 0
    return {
        "verified_count": len(verified),
        "ungrounded_count": len(ungrounded),
        "verified": verified,
        "ungrounded": ungrounded,
    }, passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verify_quotes.py",
        description="Verify candidate quotes against a local passage JSON/JSONL corpus.",
    )
    parser.add_argument("--corpus", required=True, type=Path, help="Path to local passage corpus JSON/JSONL.")
    parser.add_argument("--claims", required=True, type=Path, help="Path to candidate quote claims JSON/JSONL.")
    args = parser.parse_args(argv)

    if not args.corpus.is_file():
        print(f"ERROR: Corpus file not found: {args.corpus}", file=sys.stderr)
        return 1
    if not args.claims.is_file():
        print(f"ERROR: Claims file not found: {args.claims}", file=sys.stderr)
        return 1

    passages = load_records(args.corpus, "passages")
    claims = load_records(args.claims, "claims")
    report, passed = verify_quotes(passages, claims)

    for item in report["ungrounded"]:
        print(
            f"UNGROUNDED {item['claim_id']} ({item['doc_id'] or 'any'}): {item['reason']}",
            file=sys.stderr,
        )

    print(json.dumps(report, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
