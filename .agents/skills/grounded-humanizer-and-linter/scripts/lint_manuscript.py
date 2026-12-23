#!/usr/bin/env python3
"""Deterministic manuscript linter: acronym expansion, cross-references, and AI-slop detection."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

CITEKEY_RE = re.compile(r"\[@[^\]]+\]")
ACRONYM_RE = re.compile(r"\b([A-Z]{2,}[0-9]*)\b")
CROSSREF_RE = re.compile(r"\b(Fig\.|Figure|Table|Section)\s*([0-9]+(?:\.[0-9]+)*)\b")

SI_AND_STANDARD_EXEMPT = {
    "SI", "KG", "MG", "UG", "NG", "PG", "MM", "CM", "KM", "UM", "NM", "PM",
    "ML", "UL", "DL", "HZ", "KHZ", "MHZ", "GHZ", "PA", "KPA", "MPA", "GPA",
    "EV", "KEV", "MEV", "GEV", "MV", "KV", "MA", "UA", "MW", "KW", "GW",
    "DNA", "RNA", "ATP", "ADP", "NADH", "NADPH", "UV", "IR", "PH", "OR", "CI",
    "SD", "SE", "IQR", "ANOVA", "RCT", "PRISMA", "CONSORT", "STROBE", "ARRIVE",
    "DOI", "PDF", "XML", "CSV", "JSON", "YAML", "HTTP", "HTTPS", "API", "URL",
    "US", "UK", "EU", "UN", "WHO", "FDA", "EMA", "NIH", "NSF", "ISO", "IEC",
    "NIST", "IEEE", "ACS", "PLOS", "MDPI", "T1", "T2", "T3", "T4", "T5",
    "H0", "H1", "H2", "H3", "H4", "II", "III", "IV", "VI", "VII", "VIII",
}

AI_SLOP_PHRASES = (
    "delve into",
    "tapestry",
    "underscores the importance",
    "paves the way",
    "testament to",
    "in the realm of",
    "pivotal role",
    "landscape of",
    "beacon of",
    "myriad of",
)


def _normalize_target(raw: str) -> str:
    cleaned = raw.strip().replace("Figure", "Fig.").replace(" ", "")
    # Normalize Fig.1 -> fig.1, Table.1 / Table1 -> table.1, Section.1 -> section.1
    m = re.match(r"^(Fig\.?|Table|Section)\.?([0-9]+(?:\.[0-9]+)*)$", cleaned, re.IGNORECASE)
    if m:
        prefix = m.group(1).rstrip(".").lower()
        if prefix == "figure":
            prefix = "fig"
        return f"{prefix}.{m.group(2)}"
    return cleaned.lower()


def _is_acronym_defined_before_or_at(text: str, acronym: str, pos: int) -> bool:
    window = text[: min(len(text), pos + len(acronym) + 80)].replace("`", "")
    # Pattern 1: "Some Expansion (ACRONYM)"
    if re.search(rf"[A-Za-z][A-Za-z0-9\-\s]{{2,}}\(\s*{re.escape(acronym)}\s*\)", window):
        return True
    # Pattern 2: "ACRONYM (Some Expansion)"
    if re.search(rf"\b{re.escape(acronym)}\s*\([A-Za-z][A-Za-z0-9\-\s]{{2,}}\)", window):
        return True
    return False


def lint_manuscript(text: str, declared_targets: set[str]) -> dict[str, object]:
    errors: list[str] = []
    warnings: list[str] = []

    # Strip Pandoc citekeys before scanning acronyms
    text_no_cites = CITEKEY_RE.sub(" ", text)

    # 1. Check first-use expansion of uppercase acronyms
    seen_acronyms: set[str] = set()
    for match in ACRONYM_RE.finditer(text_no_cites):
        acr = match.group(1)
        if acr in SI_AND_STANDARD_EXEMPT or acr in seen_acronyms:
            continue
        seen_acronyms.add(acr)
        if not _is_acronym_defined_before_or_at(text_no_cites, acr, match.start()):
            warnings.append(f"Undefined acronym on first use: '{acr}'")

    # 2. Check AI-slop filler phrases
    lower_text = text.lower()
    for phrase in AI_SLOP_PHRASES:
        if phrase in lower_text:
            warnings.append(f"AI-slop filler phrase detected: '{phrase}'")

    # 3. Check Fig./Table/Section cross-references against declared targets
    norm_targets = {_normalize_target(t) for t in declared_targets if t.strip()}
    for match in CROSSREF_RE.finditer(text):
        raw_ref = f"{match.group(1)} {match.group(2)}"
        norm_ref = _normalize_target(raw_ref)
        if norm_ref not in norm_targets:
            errors.append(f"Orphan cross-reference '{raw_ref}' (not in declared targets)")

    return {
        "errors": errors,
        "warnings": warnings,
        "declared_targets": sorted(norm_targets),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lint_manuscript.py",
        description="Lint markdown manuscripts for undefined acronyms, AI-slop phrases, and orphan cross-references.",
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to markdown manuscript.")
    parser.add_argument(
        "--targets",
        default="",
        help="Comma-separated declared targets (e.g. Fig.1,Table.1,Section.2).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 on warnings (undefined acronyms or AI-slop phrases) as well as errors.",
    )
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"ERROR: Manuscript file not found: {args.input}", file=sys.stderr)
        return 1

    text = args.input.read_text(encoding="utf-8")
    targets = {t.strip() for t in args.targets.split(",") if t.strip()}
    result = lint_manuscript(text, targets)

    for w in result["warnings"]:
        print(f"WARNING: {w}", file=sys.stderr)
    for e in result["errors"]:
        print(f"ERROR: {e}", file=sys.stderr)

    print(json.dumps(result, indent=2))
    if result["errors"] or (args.strict and result["warnings"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
