#!/usr/bin/env python3
"""Non-destructive reverse-outline structural auditor for existing or co-authored Markdown/QMD drafts."""

from __future__ import annotations

import argparse
import json
import re
import sys
from itertools import combinations
from pathlib import Path
from typing import Any

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "into", "their", "using", "based", "via",
    "also", "been", "such", "these", "those", "both", "each", "more", "most",
    "than", "can", "may", "will", "all", "our", "its", "they", "which", "when",
}
TOKEN_RE = re.compile(r"[a-z0-9]{2,}")
_LATIN_UPPER = r"A-ZÀ-ÖØ-ÞĀ-İŒ-ŜŠ-ŬŮ-ŶŸ-ŹŻŽ"
_LATIN_WORD = r"A-Za-zÀ-ÖØ-öø-ÿĀ-ɏḀ-ỿ"
_PARTICLE = r"(?:(?:de\s+la|van\s+der|van\s+den|de|da|del|della|der|des|di|du|la|le|dos|das|van|von|bin|ibn|al|el)\s+)"
_SURNAME = rf"(?:{_PARTICLE})?[{_LATIN_UPPER}][{_LATIN_WORD}'-]+(?:\s+(?:{_PARTICLE}[{_LATIN_UPPER}][{_LATIN_WORD}'-]+|[{_LATIN_UPPER}][{_LATIN_WORD}'-]+))*"
CITATION_RE = re.compile(
    r"\[@[A-Za-z][A-Za-z0-9_.:-]*(?:;\s*@[A-Za-z][A-Za-z0-9_.:-]*)*\]"
    rf"|\({_SURNAME}(?:\s+(?:et\s+al\.|(?:&|and)\s+{_SURNAME}))?,?\s+(?:19|20)\d{{2}}[a-z]?(?:;\s*[^()]+)?\)"
    rf"|(?<!\w){_SURNAME}(?:\s+(?:et\s+al\.|(?:&|and)\s+{_SURNAME}))?\s+\((?:19|20)\d{{2}}[a-z]?\)"
)
QUANT_CLAIM_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*%|\bp\s*[<=>]\s*0?\.\d+|\b\d+(?:\.\d+)?\s*(?:nm|mg|μg|ug|kg|mL|L|MPa|GPa|kPa)\b|\bDT50\b|±)",
    re.IGNORECASE,
)
EXEMPT_HEADING_RE = re.compile(r"\b(abstract|methods?|materials?\s+and\s+methods?|methodology|experimental\s+section)\b", re.IGNORECASE)

# Unit convention pairs where mixing within the same manuscript signals co-author drift
UNIT_CONFLICT_GROUPS: dict[str, tuple[tuple[str, re.Pattern[str]], ...]] = {
    "microgram_per_ml": (
        ("ug/mL", re.compile(r"\bug/mL\b")),
        ("μg/mL", re.compile(r"\bμg/mL\b")),
        ("μg mL^-1", re.compile(r"μg\s*mL\s*\^?-1")),
        ("ug mL^-1", re.compile(r"\bug\s*mL\s*\^?-1")),
    ),
    "milligram_per_l": (
        ("mg/L", re.compile(r"\bmg/L\b")),
        ("mg L^-1", re.compile(r"\bmg\s*L\s*\^?-1")),
    ),
    "celsius": (
        ("°C", re.compile(r"\d\s*°\s*C\b")),
        ("bare C", re.compile(r"\d\s+C\b(?!\w)")),
        ("degC", re.compile(r"\bdegC\b", re.IGNORECASE)),
    ),
    "stress_mpa": (
        ("MPa", re.compile(r"\bMPa\b")),
        ("N/mm2", re.compile(r"\bN/mm2\b")),
        ("N/mm²", re.compile(r"\bN/mm²")),
        ("N mm^-2", re.compile(r"\bN\s*mm\s*\^?-2")),
    ),
    "density": (
        ("kg/m3", re.compile(r"\bkg/m3\b")),
        ("kg/m³", re.compile(r"\bkg/m³")),
        ("kg m^-3", re.compile(r"\bkg\s*m\s*\^?-3")),
    ),
}


def _strip_frontmatter(text: str) -> str:
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                return "\n".join(lines[idx + 1 :])
    return text


def _tokenize(text: str) -> set[str]:
    return {t for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS}


def _jaccard(a: str, b: str) -> float:
    ta = _tokenize(a)
    tb = _tokenize(b)
    if not ta or not tb:
        return 0.0
    return round(len(ta & tb) / len(ta | tb), 4)


def _first_sentence(paragraph: str) -> str:
    cleaned = re.sub(r"\s+", " ", paragraph).strip()
    m = re.split(r"(?<=[.!?])\s+", cleaned, maxsplit=1)
    return m[0][:220] if m else cleaned[:220]


def audit_draft(
    text: str,
    redundancy_threshold: float = 0.55,
    allow_empirical_uncited: bool = False,
) -> dict[str, Any]:
    body = _strip_frontmatter(text)
    paragraphs: list[dict[str, Any]] = []
    current_heading = "Preamble"
    buf: list[str] = []

    def _flush() -> None:
        if not buf:
            return
        para_text = " ".join(buf).strip()
        buf.clear()
        if not para_text or para_text.startswith("|") or para_text.startswith("!["):
            return
        paragraphs.append(
            {
                "index": len(paragraphs) + 1,
                "heading": current_heading,
                "claim_summary": _first_sentence(para_text),
                "has_citation": bool(CITATION_RE.search(para_text)),
                "has_quant_claim": bool(QUANT_CLAIM_RE.search(para_text)),
                "_text": para_text,
            }
        )

    in_code = False
    for line in body.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        hm = HEADING_RE.match(line)
        if hm:
            _flush()
            current_heading = hm.group(2).strip()
            continue
        if not line.strip():
            _flush()
            continue
        buf.append(line.strip())
    _flush()

    # (b) Redundant paragraph pairs
    redundant_pairs: list[dict[str, Any]] = []
    for p1, p2 in combinations(paragraphs, 2):
        sim = _jaccard(p1["_text"], p2["_text"])
        if sim >= redundancy_threshold:
            redundant_pairs.append(
                {
                    "para_a": p1["index"],
                    "heading_a": p1["heading"],
                    "para_b": p2["index"],
                    "heading_b": p2["heading"],
                    "similarity": sim,
                }
            )

    # (c) Uncited quantitative claims outside Abstract/Methods
    uncited_numeric: list[dict[str, Any]] = []
    if not allow_empirical_uncited:
        for p in paragraphs:
            if EXEMPT_HEADING_RE.search(p["heading"]):
                continue
            if p["has_quant_claim"] and not p["has_citation"]:
                uncited_numeric.append(
                    {
                        "paragraph_index": p["index"],
                        "heading": p["heading"],
                        "claim_summary": p["claim_summary"],
                    }
                )

    # (d) Mixed unit conventions
    unit_conflicts: list[dict[str, Any]] = []
    for group_name, variants in UNIT_CONFLICT_GROUPS.items():
        observed = [label for label, pat in variants if pat.search(body)]
        if len(observed) > 1:
            unit_conflicts.append({"group": group_name, "variants_observed": observed})

    reverse_outline = [
        {
            "index": p["index"],
            "heading": p["heading"],
            "claim_summary": p["claim_summary"],
            "has_citation": p["has_citation"],
            "has_quant_claim": p["has_quant_claim"],
        }
        for p in paragraphs
    ]

    issue_count = len(redundant_pairs) + len(uncited_numeric) + len(unit_conflicts)
    return {
        "schema_version": "0.1.0",
        "redundancy_threshold": redundancy_threshold,
        "allow_empirical_uncited": allow_empirical_uncited,
        "counts": {
            "paragraphs_audited": len(paragraphs),
            "redundant_pairs": len(redundant_pairs),
            "uncited_quantitative_paragraphs": len(uncited_numeric),
            "unit_convention_conflicts": len(unit_conflicts),
            "total_issues": issue_count,
        },
        "reverse_outline": reverse_outline,
        "redundant_pairs": redundant_pairs,
        "uncited_quantitative_claims": uncited_numeric,
        "unit_conflicts": unit_conflicts,
        "verdict": "PASS" if issue_count == 0 else "ADVISORY_ISSUES",
    }


def render_audit_md(report: dict[str, Any]) -> str:
    c = report["counts"]
    lines = [
        "# Reverse-Outline Structural Audit (Non-Destructive)",
        "",
        f"- **Paragraphs Audited**: `{c['paragraphs_audited']}`",
        f"- **Redundant Pairs (>= {report['redundancy_threshold']})**: `{c['redundant_pairs']}`",
        f"- **Uncited Quantitative Claims**: `{c['uncited_quantitative_paragraphs']}`",
        f"- **Mixed Unit Conflicts**: `{c['unit_convention_conflicts']}`",
        f"- **Verdict**: `{report['verdict']}`",
        "",
        "## Numbered Reverse Outline",
        "| # | Heading | Cited | Quant | 1-Sentence Claim Summary |",
        "| ---: | --- | :---: | :---: | --- |",
    ]
    for item in report["reverse_outline"]:
        summ = item["claim_summary"].replace("|", "/")
        lines.append(
            f"| {item['index']} | `{item['heading']}` | {'Yes' if item['has_citation'] else 'No'} | "
            f"{'Yes' if item['has_quant_claim'] else 'No'} | {summ} |"
        )
    if report["redundant_pairs"]:
        lines.extend(["", "## Redundant Paragraph Pairs"])
        for rp in report["redundant_pairs"]:
            lines.append(
                f"- P{rp['para_a']} (`{rp['heading_a']}`) <-> P{rp['para_b']} (`{rp['heading_b']}`): Jaccard=`{rp['similarity']}`"
            )
    if report["uncited_quantitative_claims"]:
        lines.extend(["", "## Uncited Quantitative Claims (Outside Abstract/Methods)"])
        for uc in report["uncited_quantitative_claims"]:
            lines.append(f"- P{uc['paragraph_index']} (`{uc['heading']}`): {uc['claim_summary']}")
    if report["unit_conflicts"]:
        lines.extend(["", "## Mixed Unit Conventions"])
        for u in report["unit_conflicts"]:
            lines.append(f"- `{u['group']}`: {u['variants_observed']}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="reverse_outline_audit.py",
        description="Non-destructive reverse-outline, redundancy, uncited-number, and mixed-unit auditor for existing drafts.",
    )
    parser.add_argument("--input", required=True, type=Path, help="Draft Markdown/QMD file to audit (never modified).")
    parser.add_argument("--redundancy-threshold", type=float, default=0.55, help="Jaccard overlap threshold (default: 0.55).")
    parser.add_argument("--allow-empirical-uncited", action="store_true", help="Suppress uncited-number flags for internal empirical data.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any advisory issues are found.")
    parser.add_argument("--out-json", type=Path, default=None, help="Optional JSON audit output path.")
    parser.add_argument("--out-md", type=Path, default=None, help="Optional Markdown audit output path.")
    args = parser.parse_args(argv)

    try:
        if not args.input.is_file():
            raise FileNotFoundError(f"Draft file not found: {args.input}")
        if not (0.0 < args.redundancy_threshold <= 1.0):
            raise ValueError("--redundancy-threshold must be in (0.0, 1.0].")
        report = audit_draft(
            args.input.read_text(encoding="utf-8"),
            redundancy_threshold=args.redundancy_threshold,
            allow_empirical_uncited=args.allow_empirical_uncited,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    out_text = json.dumps(report, indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(out_text + "\n", encoding="utf-8")
    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(render_audit_md(report), encoding="utf-8")

    print(out_text)
    if args.strict and report["counts"]["total_issues"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
