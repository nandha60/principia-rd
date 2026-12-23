#!/usr/bin/env python3
"""Publisher preflight checker for .md/.qmd manuscripts against profile limits and safety gates."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
YAML_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
CITE_BRACKET_RE = re.compile(r"\[([^\[\]]*@[^\[\]]+)\]")
CITEKEY_RE = re.compile(r"(?:^|[\s;\-(])@([A-Za-z0-9_][A-Za-z0-9_:.#$%&\-+?<>~/]*)")
TRAIL_PUNCT_RE = re.compile(r"[,.;:]+$")
TABLE_SEP_RE = re.compile(
    r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+(?:\s*:?-{3,}:?\s*)?\|?\s*$",
    re.MULTILINE,
)
QUARTO_FIG_RE = re.compile(r"^\s*#\|\s*label:\s*fig-[a-zA-Z0-9_-]+", re.MULTILINE)
QUARTO_TBL_RE = re.compile(r"^\s*#\|\s*tbl-cap:", re.MULTILINE)

DEFAULT_LIMITS = {
    "max_words": 8000,
    "max_abstract_words": 250,
    "max_references": 80,
    "max_figures": 8,
    "max_tables": 6,
}

BLOCKED_EDITORIAL = {"retracted", "withdrawn"}


def load_profile_limits(profiles_yaml: Path, profile_name: str) -> dict[str, int]:
    """Parse profile existence and optional preflight_limits using stdlib only."""
    if not profiles_yaml.is_file():
        raise FileNotFoundError(f"Profiles YAML not found: {profiles_yaml}")

    lines = profiles_yaml.read_text(encoding="utf-8").splitlines()
    found_profiles: dict[str, dict[str, int]] = {}
    in_section = False
    current_profile: str | None = None
    in_limits = False

    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if re.match(r"^(templates|profiles):\s*$", raw_line):
            in_section = True
            current_profile = None
            in_limits = False
            continue
        if not in_section:
            continue
        if not raw_line.startswith(" "):
            break

        m_prof = re.match(r"^  ([a-z0-9-]+):\s*$", raw_line)
        if m_prof:
            current_profile = m_prof.group(1)
            found_profiles[current_profile] = {}
            in_limits = False
            continue

        if current_profile is None:
            continue

        if re.match(r"^    preflight_limits:\s*$", raw_line):
            in_limits = True
            continue

        if re.match(r"^    [a-z_]+:", raw_line):
            in_limits = False
            continue

        if in_limits:
            m_kv = re.match(r"^      ([a-z_]+):\s*(\d+)\s*$", raw_line)
            if m_kv:
                found_profiles[current_profile][m_kv.group(1)] = int(m_kv.group(2))

    if profile_name not in found_profiles:
        raise ValueError(
            f"Unknown publisher profile {profile_name!r}; available: {sorted(found_profiles.keys())}"
        )

    limits = dict(DEFAULT_LIMITS)
    limits.update(found_profiles[profile_name])
    return limits


def _load_ledger_index(ledger_path: Path) -> dict[str, dict[str, Any]]:
    if not ledger_path.is_file():
        raise FileNotFoundError(f"Ledger file not found: {ledger_path}")

    raw_text = ledger_path.read_text(encoding="utf-8")
    if ledger_path.suffix.lower() == ".jsonl":
        records = [json.loads(line) for line in raw_text.splitlines() if line.strip()]
    else:
        data = json.loads(raw_text)
        if isinstance(data, list):
            records = data
        elif isinstance(data, dict) and isinstance(data.get("entries"), list):
            records = data["entries"]
        elif isinstance(data, dict) and isinstance(data.get("records"), list):
            records = data["records"]
        else:
            raise ValueError("Ledger JSON must be a list or contain 'entries'/'records'.")

    index: dict[str, dict[str, Any]] = {}
    for rec in records:
        if not isinstance(rec, dict):
            continue
        for field in ("citekey", "id", "key", "doi", "normalized_doi"):
            val = rec.get(field)
            if isinstance(val, str) and val.strip():
                index[val.strip().lower()] = rec
        src = rec.get("source")
        if isinstance(src, dict):
            ref = src.get("ref")
            if isinstance(ref, str) and ref.strip():
                index[ref.strip().lstrip("@").lower()] = rec
    return index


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


def _count_words(text: str) -> int:
    return len(re.findall(r"\b[\w'-]+\b", text))


def _extract_frontmatter_and_body(md_text: str) -> tuple[str, str]:
    m = YAML_FRONTMATTER_RE.match(md_text)
    if m:
        return m.group(1), md_text[m.end():]
    return "", md_text


def _extract_abstract_words(frontmatter: str, body_no_code: str) -> int:
    # Check heading-based Abstract section first.
    headings = list(HEADING_RE.finditer(body_no_code))
    for i, h in enumerate(headings):
        if h.group(2).strip().lower() == "abstract":
            level = len(h.group(1))
            start = h.end()
            end = len(body_no_code)
            for nxt in headings[i + 1 :]:
                if len(nxt.group(1)) <= level:
                    end = nxt.start()
                    break
            return _count_words(body_no_code[start:end])

    # Fallback: single-line abstract in YAML frontmatter.
    m_abs = re.search(r"^abstract:\s*[\"']?(.*?)[\"']?\s*$", frontmatter, re.MULTILINE)
    if m_abs:
        return _count_words(m_abs.group(1))
    return 0


def _extract_citekeys(body_no_code: str) -> list[str]:
    seen: list[str] = []
    seen_set: set[str] = set()
    for bracket in CITE_BRACKET_RE.finditer(body_no_code):
        for match in CITEKEY_RE.finditer(bracket.group(1)):
            key = TRAIL_PUNCT_RE.sub("", match.group(1).strip())
            if key and key.lower() not in seen_set:
                seen_set.add(key.lower())
                seen.append(key)
    return seen


def _count_explicit_references(body_no_code: str) -> int:
    headings = list(HEADING_RE.finditer(body_no_code))
    for i, h in enumerate(headings):
        if h.group(2).strip().lower() in {"references", "bibliography"}:
            level = len(h.group(1))
            start = h.end()
            end = len(body_no_code)
            for nxt in headings[i + 1 :]:
                if len(nxt.group(1)) <= level:
                    end = nxt.start()
                    break
            section = body_no_code[start:end]
            entries = re.findall(r"^\s*(?:[-*]|\d+\.)\s+\S+", section, re.MULTILINE)
            return len(entries)
    return 0


def _check_article_type_gates(
    body_no_code: str,
    article_type: str,
    table_count: int,
    violations: list[str],
) -> None:
    lower = body_no_code.lower()
    if article_type in {"critical-review", "narrative-review"}:
        has_scope_disclosure = bool(
            re.search(
                r"\b(non-exhaustive|search scope|search strategy|narrative scope|purposive search|scoping limit)\b",
                lower,
            )
        )
        if not has_scope_disclosure:
            violations.append(
                f"article_type '{article_type}': missing explicit search-scope / non-exhaustive disclosure."
            )
        if table_count < 1:
            violations.append(
                f"article_type '{article_type}': requires at least one Markdown synthesis/comparison table."
            )
    elif article_type in {"systematic-review", "scoping-review"}:
        for marker in ("identified", "screened", "included"):
            if not re.search(rf"\b{marker}\b", lower):
                violations.append(
                    f"article_type '{article_type}': missing PRISMA flow count marker '{marker}'."
                )
        if not re.search(r"\b(excluded|exclusion)\b", lower):
            violations.append(
                f"article_type '{article_type}': missing exclusion reporting marker ('excluded' / 'exclusion')."
            )
    elif article_type == "original-research":
        if re.search(r"\bconsort[\s\-]*2010\b", lower):
            violations.append(
                "article_type 'original-research': legacy 'CONSORT 2010' cited; use CONSORT 2025 (30-item checklist)."
            )
        checks = (
            (r"\b(registration|registered|registry|clinicaltrials|osf|nct\d+)\b", "registration/registry"),
            (r"\b(data sharing|data availability|code availability|available at)\b", "data sharing/availability"),
            (r"\b(funding|funded by|grant|supported by)\b", "funding"),
            (r"\b(ai disclosure|ai-use|ai use|ai-assisted|artificial intelligence disclosure)\b", "AI disclosure"),
        )
        for pattern, label in checks:
            if not re.search(pattern, lower):
                violations.append(
                    f"article_type 'original-research': missing CONSORT 2025 transparency marker ({label})."
                )


def run_preflight(
    md_text: str,
    profile_name: str,
    limits: dict[str, int],
    ledger_index: dict[str, dict[str, Any]] | None = None,
    article_type: str | None = None,
) -> tuple[dict[str, Any], bool]:
    violations: list[str] = []
    frontmatter, body = _extract_frontmatter_and_body(md_text)
    quarto_fig_count = len(QUARTO_FIG_RE.findall(body))
    quarto_tbl_count = len(QUARTO_TBL_RE.findall(body))
    body_no_code = FENCED_CODE_RE.sub("", body)

    # 1. Word count cap
    total_words = _count_words(body_no_code)
    if total_words > limits["max_words"]:
        violations.append(
            f"Total word count {total_words} exceeds max_words={limits['max_words']} ({profile_name})."
        )

    # 2. Abstract word count cap
    abstract_words = _extract_abstract_words(frontmatter, body_no_code)
    if abstract_words > limits["max_abstract_words"]:
        violations.append(
            f"Abstract word count {abstract_words} exceeds max_abstract_words={limits['max_abstract_words']} ({profile_name})."
        )

    # 3. Reference count cap
    cited_keys = _extract_citekeys(body_no_code)
    explicit_refs = _count_explicit_references(body_no_code)
    ref_count = max(len(cited_keys), explicit_refs)
    if ref_count > limits["max_references"]:
        violations.append(
            f"Reference count {ref_count} exceeds max_references={limits['max_references']} ({profile_name})."
        )

    # 4. Figure and table count caps
    images = list(IMAGE_RE.finditer(body_no_code))
    figure_count = len(images) + quarto_fig_count
    table_count = len(TABLE_SEP_RE.findall(body_no_code)) + quarto_tbl_count
    if figure_count > limits["max_figures"]:
        violations.append(
            f"Figure count {figure_count} exceeds max_figures={limits['max_figures']} ({profile_name})."
        )
    if table_count > limits["max_tables"]:
        violations.append(
            f"Table count {table_count} exceeds max_tables={limits['max_tables']} ({profile_name})."
        )

    # 5. Zero retracted/withdrawn DOIs among cited keys
    if ledger_index is not None:
        for key in cited_keys:
            rec = ledger_index.get(key.lower())
            if rec is None:
                continue
            flag = _is_retracted_or_withdrawn(rec)
            if flag is not None:
                violations.append(
                    f"Cited key '@{key}' maps to a {flag} record in ledger — blocked from submission."
                )

    # 6. Valid heading hierarchy (no skipped levels like H1 -> H3)
    prev_level: int | None = None
    for match in HEADING_RE.finditer(body_no_code):
        level = len(match.group(1))
        title = match.group(2).strip()
        if prev_level is not None and level > prev_level + 1:
            violations.append(
                f"Skipped heading level H{prev_level} -> H{level} at '{title}'."
            )
        prev_level = level

    # 7. Non-empty alt-text on all Markdown image embeds
    for match in images:
        alt_text = match.group(1).strip()
        target = match.group(2).strip()
        if not alt_text:
            violations.append(f"Image embed '{target}' is missing alt-text.")

    # 8. Optional article-type reporting gates (backward compatible when omitted)
    if article_type:
        _check_article_type_gates(body_no_code, article_type, table_count, violations)

    passed = len(violations) == 0
    return {
        "verdict": "PASS" if passed else "FAIL",
        "profile": profile_name,
        "article_type": article_type,
        "limits": limits,
        "metrics": {
            "total_words": total_words,
            "abstract_words": abstract_words,
            "references": ref_count,
            "figures": figure_count,
            "tables": table_count,
            "cited_keys": len(cited_keys),
        },
        "violations": violations,
    }, passed


def main(argv: list[str] | None = None) -> int:
    default_profiles = (
        Path(__file__).resolve().parent.parent / "profiles" / "quarto_profiles.yaml"
    )
    parser = argparse.ArgumentParser(
        prog="preflight_check.py",
        description=(
            "Validate a .md/.qmd manuscript against publisher profile limits, "
            "heading hierarchy, image alt-text, retracted/withdrawn ledger keys, "
            "and optional article-type reporting gates."
        ),
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to .md/.qmd manuscript.")
    parser.add_argument("--profile", required=True, help="Publisher profile slug (e.g., ieee, elsevier).")
    parser.add_argument(
        "--article-type",
        choices=[
            "critical-review",
            "narrative-review",
            "systematic-review",
            "scoping-review",
            "original-research",
        ],
        default=None,
        help="Optional article-type reporting gate (backward compatible when omitted).",
    )
    parser.add_argument(
        "--profiles-yaml",
        type=Path,
        default=default_profiles,
        help="Path to quarto_profiles.yaml or publisher_profiles.yaml.",
    )
    parser.add_argument(
        "--ledger",
        type=Path,
        default=None,
        help="Optional local ledger JSON/JSONL to check for retracted/withdrawn cited keys.",
    )
    parser.add_argument("--max-words", type=int, default=None, help="Optional override for max total words.")
    parser.add_argument("--max-abstract-words", type=int, default=None, help="Optional override for max abstract words.")
    parser.add_argument("--max-references", type=int, default=None, help="Optional override for max references.")
    parser.add_argument("--max-figures", type=int, default=None, help="Optional override for max figures.")
    parser.add_argument("--max-tables", type=int, default=None, help="Optional override for max tables.")
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"ERROR: Manuscript file not found: {args.input}", file=sys.stderr)
        return 1

    try:
        limits = load_profile_limits(args.profiles_yaml, args.profile)
        for key, val in (
            ("max_words", args.max_words),
            ("max_abstract_words", args.max_abstract_words),
            ("max_references", args.max_references),
            ("max_figures", args.max_figures),
            ("max_tables", args.max_tables),
        ):
            if val is not None:
                limits[key] = val
        ledger_index = _load_ledger_index(args.ledger) if args.ledger else None
        md_text = args.input.read_text(encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    report, passed = run_preflight(
        md_text,
        args.profile,
        limits,
        ledger_index,
        article_type=args.article_type,
    )
    for v in report["violations"]:
        print(f"ERROR: {v}", file=sys.stderr)

    print(json.dumps(report, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
