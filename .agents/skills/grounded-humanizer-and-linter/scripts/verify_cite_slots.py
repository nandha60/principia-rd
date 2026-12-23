#!/usr/bin/env python3
"""Cross-check Pandoc/Quarto citation slots ([@key1; @key2]) against a local ledger JSON/JSONL."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`]*`")
CITE_BRACKET_RE = re.compile(r"\[([^\[\]]*@[^\[\]]+)\]")
CITEKEY_RE = re.compile(r"(?:^|[\s;\-(])@([A-Za-z0-9_][A-Za-z0-9_:.#$%&\-+?<>~/]*)")
TRAIL_PUNCT_RE = re.compile(r"[,.;:]+$")

BLOCKED_EDITORIAL = {"retracted", "withdrawn"}


def _tier_prefix(raw: Any) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    upper = raw.strip().upper()
    for prefix in ("T1", "T2", "T3", "T4", "T5"):
        if upper == prefix or upper.startswith(f"{prefix}_"):
            return prefix
    return None


def _is_retracted_or_withdrawn(rec: dict[str, Any]) -> str | None:
    for bool_key in ("retracted", "withdrawn"):
        if rec.get(bool_key) is True:
            return bool_key

    for str_key in ("status", "editorial_status", "retraction_status", "editorial_notice"):
        raw = rec.get(str_key)
        if isinstance(raw, str):
            norm = raw.strip().lower().replace("-", "_").replace(" ", "_")
            if norm in BLOCKED_EDITORIAL:
                return norm

    cand = str(rec.get("provenance_candidate") or "").strip().upper()
    if cand.startswith("RETRACTED"):
        return "retracted"
    if cand.startswith("WITHDRAWN"):
        return "withdrawn"
    return None


def extract_citekeys(markdown_text: str) -> list[str]:
    stripped = FENCED_CODE_RE.sub("", markdown_text)
    stripped = INLINE_CODE_RE.sub("", stripped)
    seen: list[str] = []
    seen_set: set[str] = set()

    for bracket in CITE_BRACKET_RE.finditer(stripped):
        inner = bracket.group(1)
        for match in CITEKEY_RE.finditer(inner):
            key = TRAIL_PUNCT_RE.sub("", match.group(1).strip())
            if not key:
                continue
            norm = key.lower()
            if norm not in seen_set:
                seen_set.add(norm)
                seen.append(key)
    return seen


def load_ledger_index(ledger_path: Path) -> dict[str, dict[str, Any]]:
    if not ledger_path.is_file():
        raise FileNotFoundError(f"Ledger file not found: {ledger_path}")

    raw_text = ledger_path.read_text(encoding="utf-8")
    if ledger_path.suffix.lower() == ".jsonl":
        records: list[Any] = []
        for idx, line in enumerate(raw_text.splitlines(), start=1):
            s = line.strip()
            if not s:
                continue
            try:
                records.append(json.loads(s))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Ledger line {idx}: invalid JSON: {exc}") from exc
    else:
        data = json.loads(raw_text)
        if isinstance(data, list):
            records = data
        elif isinstance(data, dict):
            if isinstance(data.get("entries"), list):
                records = data["entries"]
            elif isinstance(data.get("records"), list):
                records = data["records"]
            else:
                raise ValueError("Ledger JSON object must contain 'entries' or 'records' list.")
        else:
            raise ValueError("Ledger JSON must be a list or object.")

    index: dict[str, dict[str, Any]] = {}
    for idx, rec in enumerate(records, start=1):
        if not isinstance(rec, dict):
            raise ValueError(f"Ledger record {idx} must be an object.")
        keys: list[str] = []
        for field in ("citekey", "id", "key", "doi", "normalized_doi"):
            val = rec.get(field)
            if isinstance(val, str) and val.strip():
                keys.append(val.strip().lower())
        src = rec.get("source")
        if isinstance(src, dict):
            ref = src.get("ref")
            if isinstance(ref, str) and ref.strip():
                keys.append(ref.strip().lstrip("@").lower())
        for k in keys:
            index[k] = rec
    return index


def verify_cite_slots(
    markdown_text: str,
    ledger_index: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], bool]:
    cited_keys = extract_citekeys(markdown_text)
    verified: list[dict[str, str]] = []
    violations: list[str] = []

    for key in cited_keys:
        rec = ledger_index.get(key.lower())
        if rec is None:
            violations.append(f"Missing citekey '@{key}': not found in local ledger.")
            continue

        editorial = _is_retracted_or_withdrawn(rec)
        if editorial is not None:
            violations.append(
                f"Blocked citekey '@{key}': maps to {editorial} record in ledger."
            )
            continue

        raw_tier = rec.get("provenance_tier") or rec.get("tier")
        tier = _tier_prefix(raw_tier)
        read_depth = str(rec.get("read_depth") or "").strip().upper()
        if tier in {"T4", "T5"}:
            violations.append(
                f"Blocked citekey '@{key}': maps to {tier} ({raw_tier!r}) abstract-only/unverified record."
            )
            continue
        if tier is None:
            violations.append(
                f"Blocked citekey '@{key}': ledger record missing valid provenance tier ({raw_tier!r})."
            )
            continue
        if read_depth == "ABSTRACT_ONLY" or rec.get("unverified") is True:
            violations.append(
                f"Blocked citekey '@{key}': record is abstract-only or marked unverified."
            )
            continue

        verified.append({"citekey": key, "tier": tier})

    passed = len(violations) == 0
    return {
        "verdict": "PASS" if passed else "FAIL",
        "cited_count": len(cited_keys),
        "verified_count": len(verified),
        "cited_keys": cited_keys,
        "verified": verified,
        "violations": violations,
    }, passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verify_cite_slots.py",
        description=(
            "Scan Markdown for Pandoc/Quarto citation slots ([@key] / [@k1; @k2]) "
            "and cross-check each citekey against a local ledger JSON/JSONL."
        ),
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to draft/outline Markdown.")
    parser.add_argument("--ledger", required=True, type=Path, help="Path to local ledger JSON/JSONL.")
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"ERROR: Markdown file not found: {args.input}", file=sys.stderr)
        return 1

    try:
        ledger_index = load_ledger_index(args.ledger)
        md_text = args.input.read_text(encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    report, passed = verify_cite_slots(md_text, ledger_index)
    for v in report["violations"]:
        print(f"ERROR: {v}", file=sys.stderr)

    print(json.dumps(report, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
