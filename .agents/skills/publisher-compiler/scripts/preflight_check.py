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


_PF_LATIN_UPPER = r"A-ZÀ-ÖØ-ÞĀ-İŒ-ŜŠ-ŬŮ-ŶŸ-ŹŻŽ"
_PF_LATIN_WORD = r"A-Za-zÀ-ÖØ-öø-ÿĀ-ɏḀ-ỿ"
_PF_PARTICLE = r"(?:(?:de\s+la|van\s+der|van\s+den|de|da|del|della|der|des|di|du|la|le|dos|das|van|von|bin|ibn|al|el)\s+)"
_PF_SURNAME = rf"(?:{_PF_PARTICLE})?[{_PF_LATIN_UPPER}][{_PF_LATIN_WORD}'-]+(?:\s+(?:{_PF_PARTICLE}[{_PF_LATIN_UPPER}][{_PF_LATIN_WORD}'-]+|[{_PF_LATIN_UPPER}][{_PF_LATIN_WORD}'-]+))*"
_PF_SINGLE_AY_RE = re.compile(
    rf"^(?P<surname>{_PF_SURNAME})(?:\s+(?:et\s+al\.|(?:&|and)\s+{_PF_SURNAME}))?,?\s+(?P<year>(?:19|20)\d{{2}}[a-z]?)$"
)
_PF_PAREN_RE = re.compile(r"\(([^()\n]{5,320})\)")
_PF_NARRATIVE_AY_RE = re.compile(
    rf"(?<!\w)(?P<surname>{_PF_SURNAME})(?:\s+(?:et\s+al\.|(?:&|and)\s+{_PF_SURNAME}))?\s+\((?P<year>(?:19|20)\d{{2}}[a-z]?)\)"
)
_PF_NON_AUTHORS = {
    "fig", "figure", "table", "section", "sec", "equation", "eq", "appendix",
    "march", "april", "june", "july", "august", "september", "october", "november", "december",
    "january", "february", "may", "since", "after", "before", "from", "circa", "model", "version",
}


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


def _norm_ay_tag_key(raw: str) -> str:
    import unicodedata
    s = raw.strip()
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1].strip()
    s = re.sub(r"\s*\(\s*((?:19|20)\d{2}[a-z]?)\s*\)$", r", \1", s)
    s = s.replace("ı", "i").replace("İ", "I")
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"\band\b", "&", s)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s*,\s*", ", ", s)
    return s.strip()


def _extract_inline_author_year_tags(body_no_code: str) -> list[str]:
    seen: list[str] = []
    seen_set: set[str] = set()
    for m in _PF_NARRATIVE_AY_RE.finditer(body_no_code):
        sn = m.group("surname").strip()
        if sn.split()[0].lower() in _PF_NON_AUTHORS:
            continue
        key = _norm_ay_tag_key(m.group(0))
        if key not in seen_set:
            seen_set.add(key)
            seen.append(m.group(0))
    for m in _PF_PAREN_RE.finditer(body_no_code):
        inner = m.group(1).strip()
        if not re.search(r"(?:19|20)\d{2}", inner):
            continue
        for part in inner.split(";"):
            cleaned = re.sub(r"^(?:e\.g\.|see|cf\.|i\.e\.)\s*,?\s*", "", part.strip(), flags=re.IGNORECASE).strip()
            sm = _PF_SINGLE_AY_RE.match(cleaned)
            if not sm:
                continue
            sn = sm.group("surname").strip()
            if sn.split()[0].lower() in _PF_NON_AUTHORS:
                continue
            key = _norm_ay_tag_key(cleaned)
            if key not in seen_set:
                seen_set.add(key)
                seen.append(f"({cleaned})")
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


BIB_ENTRY_RE = re.compile(r"@\s*[A-Za-z]+\s*\{\s*([^,\s]+)\s*,")
TITLE_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "by", "for", "from", "in", "into", "is",
    "its", "of", "on", "or", "over", "per", "the", "their", "to", "under", "via",
    "with", "across", "among", "between", "through", "toward", "towards",
    "review", "systematic", "scoping", "narrative", "critical", "meta", "analysis",
    "study", "studies", "effect", "effects", "based", "using", "novel", "new",
    "enhanced", "improved", "functional", "sustainable", "green", "eco", "friendly",
    "assessment", "evaluation", "synthesis", "evidence", "overview", "update",
    "recent", "advances", "impact", "role", "potential", "current", "future",
    "challenges", "perspectives", "strategies", "strategy", "approach", "approaches",
    "comparative", "comparison", "state", "art", "applications", "application",
    "properties", "mechanisms", "mechanism", "stability", "efficacy", "activity",
    "performance", "control", "controls", "randomized", "controlled", "trial",
    "trials", "prisma", "consort", "system", "systems", "platform", "platforms",
    "formulation", "formulations", "delivery", "loaded", "coated", "uncoated",
    "encapsulated", "design", "optimization", "characterization", "kinetics",
    "kinetic", "release", "dissipation", "storage", "protocol", "report",
    "benchmark", "framework", "model", "models", "method", "methods", "global",
    "local", "high", "low", "multi", "scale", "long", "short", "term", "gap",
    "gaps", "quantitative", "qualitative", "integrated", "comprehensive", "focused",
    "targeted", "field", "greenhouse", "vitro", "vivo", "pilot", "matrix", "matrices",
    "carrier", "carriers", "material", "materials", "agent", "agents", "solution",
    "solutions", "management", "protection", "science", "sciences", "research",
    "development", "engineering", "technology", "technologies", "crop", "crops",
    "plant", "plants", "pest", "pests", "disease", "diseases", "soil", "water",
    "leaf", "foliar", "risk", "bias", "quality", "appraisal", "2020", "2025",
}


def _load_bib_keys(bib_path: Path) -> set[str]:
    if not bib_path.is_file():
        raise FileNotFoundError(f"BibTeX file not found: {bib_path}")
    text = bib_path.read_text(encoding="utf-8")
    return {m.group(1).strip().lower() for m in BIB_ENTRY_RE.finditer(text)}


def _load_corpus_rows(corpus_path: Path) -> list[dict[str, Any]]:
    if not corpus_path.is_file():
        raise FileNotFoundError(f"Corpus file not found: {corpus_path}")
    raw = corpus_path.read_text(encoding="utf-8")
    if corpus_path.suffix.lower() == ".jsonl":
        items = [json.loads(line) for line in raw.splitlines() if line.strip()]
    else:
        data = json.loads(raw)
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            for key in ("extracted_rows", "compare_table", "included_stratum_a", "records", "entries", "screening_records"):
                if isinstance(data.get(key), list):
                    items = data[key]
                    break
            else:
                raise ValueError(
                    "Corpus JSON must be a list or contain 'extracted_rows', 'compare_table', "
                    "'included_stratum_a', 'records', 'entries', or 'screening_records'."
                )
        else:
            raise ValueError("Corpus JSON must be a list or object.")

    included: list[dict[str, Any]] = []
    for rec in items:
        if not isinstance(rec, dict):
            continue
        decision = str(rec.get("decision") or rec.get("status") or "included").strip().lower()
        stratum = str(rec.get("stratum") or "").strip().lower()
        if decision in {"excluded", "exclude", "rejected", "reject"}:
            continue
        if stratum in {"stratum_b_mapping_only", "excluded_retracted"}:
            continue
        included.append(rec)
    return included


def _extract_manuscript_title(frontmatter: str, body_no_code: str) -> str:
    for m in HEADING_RE.finditer(body_no_code):
        if len(m.group(1)) == 1:
            return m.group(2).strip()
    m_fm = re.search(r"^title:\s*[\"']?(.*?)[\"']?\s*$", frontmatter, re.MULTILINE)
    if m_fm:
        return m_fm.group(1).strip()
    return ""


def _simple_stem(word: str) -> str:
    if len(word) > 5 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("es") and word[-3] in {"s", "x", "z"}:
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _extract_title_entities(title: str) -> list[str]:
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9]{2,}", title)
    entities: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        low = tok.lower()
        if low in TITLE_STOPWORDS or low.isdigit():
            continue
        stem = _simple_stem(low)
        if stem in TITLE_STOPWORDS or stem in seen:
            continue
        seen.add(stem)
        entities.append(low)
    return entities


def _row_text(rec: dict[str, Any]) -> str:
    parts: list[str] = []
    for k, v in rec.items():
        if k in {"decision", "status", "stratum", "tier", "provenance_tier"}:
            continue
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, list):
            parts.append(json.dumps(v))
        elif isinstance(v, dict):
            parts.append(json.dumps(v))
    return " ".join(parts).lower()


def _check_title_corpus_fidelity(
    frontmatter: str,
    body_no_code: str,
    corpus_rows: list[dict[str, Any]],
    violations: list[str],
) -> dict[str, Any]:
    title = _extract_manuscript_title(frontmatter, body_no_code)
    entities = _extract_title_entities(title)
    row_texts = [_row_text(r) for r in corpus_rows]
    entity_counts: dict[str, int] = {}
    missing_entities: list[str] = []

    for ent in entities:
        stem = _simple_stem(ent)
        pattern = re.compile(rf"\b(?:{re.escape(ent)}|{re.escape(stem)}s?)\b", re.IGNORECASE)
        hits = sum(1 for txt in row_texts if pattern.search(txt))
        entity_counts[ent] = hits
        if hits == 0:
            missing_entities.append(ent)
            violations.append(
                f"Title-to-Corpus fidelity failure: promised entity '{ent}' from title {title!r} "
                f"has 0 supporting rows in included Stratum A corpus (n={len(corpus_rows)})."
            )

    return {
        "title": title,
        "corpus_rows_checked": len(corpus_rows),
        "entity_counts": entity_counts,
        "missing_entities": missing_entities,
    }


def _check_article_type_gates(
    body_no_code: str,
    article_type: str,
    table_count: int,
    figure_count: int,
    allow_draft: bool,
    violations: list[str],
    research_subtype: str | None = None,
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
                f"article_type '{article_type}': requires at least one Markdown synthesis/debate table."
            )
        has_contrast = bool(
            re.search(
                r"\b(contrasting|contradict\w*|conflicting|counter[\s\-]evidence|debate\w*|limitation\w*|however|whereas|in contrast|mixed evidence)\b",
                lower,
            )
        )
        if not has_contrast:
            violations.append(
                f"article_type '{article_type}': missing explicit discussion of contrasting/conflicting evidence or limitations."
            )
    elif article_type == "scoping-review":
        for marker in ("identified", "screened", "included"):
            if not re.search(rf"\b{marker}\b", lower):
                violations.append(
                    f"article_type 'scoping-review': missing PRISMA-ScR flow count marker '{marker}'."
                )
        if not re.search(r"\b(excluded|exclusion)\b", lower):
            violations.append(
                "article_type 'scoping-review': missing exclusion reporting marker ('excluded' / 'exclusion')."
            )
        if table_count < 1:
            violations.append(
                "article_type 'scoping-review': requires at least one Markdown evidence-map/synthesis table."
            )
        # Risk-of-Bias is explicitly optional for scoping reviews.
    elif article_type == "systematic-review":
        for marker in ("identified", "screened", "included"):
            if not re.search(rf"\b{marker}\b", lower):
                violations.append(
                    f"article_type 'systematic-review': missing PRISMA flow count marker '{marker}'."
                )
        if not re.search(r"\b(excluded|exclusion)\b", lower):
            violations.append(
                "article_type 'systematic-review': missing exclusion reporting marker ('excluded' / 'exclusion')."
            )
        if not allow_draft:
            has_rob = bool(
                re.search(
                    r"\b(risk[\s\-]+of[\s\-]+bias|quality appraisal|methodological quality|"
                    r"rob[\s\-]*2|robins[\s\-]*i|newcastle[\s\-]+ottawa|jbi)\b",
                    lower,
                )
            )
            if not has_rob:
                violations.append(
                    "article_type 'systematic-review': missing Risk-of-Bias / quality-appraisal section marker (pass --allow-draft for drafts)."
                )
            if figure_count < 1:
                violations.append(
                    "article_type 'systematic-review': requires >=1 figure/diagram (e.g., PRISMA flow diagram; pass --allow-draft for drafts)."
                )
    elif (
        article_type == "original-research-computational"
        or (
            article_type == "original-research"
            and research_subtype in {"computational_in_silico", "methods_benchmark"}
        )
    ):
        has_software_ver = bool(
            re.search(
                r"\b(software|version|python|pytorch|tensorflow|scikit[\s\-]learn|lammps|gromacs|matlab|r\s+\d+\.\d+|package|parameter\w*|hyperparameter\w*)\b",
                lower,
            )
            and re.search(r"(v?\d+\.\d+(?:\.\d+)?|\bversion\b|\bparameters?\b|\bhyperparameters?\b)", lower)
        )
        if not has_software_ver:
            violations.append(
                f"article_type '{article_type}': missing software/version/parameter reproducibility lock."
            )
        has_seed_conv = bool(
            re.search(
                r"(?:^|[^a-z0-9])seed\w*|random[_\s\-]*seed|seed[_\s\-]*value|random[_\s\-]*state|convergence|tolerance|stopping criterion|deterministic",
                lower,
            )
        )
        if not has_seed_conv:
            violations.append(
                f"article_type '{article_type}': missing reproducibility seed or convergence-criterion statement."
            )
        has_baseline = bool(
            re.search(r"\b(baseline\w*|ablation\w*|benchmark\w*|comparator\w*|compared against|state[\s\-]of[\s\-]the[\s\-]art)\b", lower)
        )
        if not has_baseline:
            violations.append(
                f"article_type '{article_type}': missing baseline/ablation/benchmark comparison marker."
            )
        has_boundary = bool(
            re.search(
                r"\b(in[\s\-]silico|computational limitation\w*|computational validation|simulation boundar\w*|validation[\s\-]boundar\w*|limitations?\s*(?:&|and)\s*validation|experimental validation|not experimentally validated|requires wet[\s\-]lab|model limitation\w*|external validation)\b",
                lower,
            )
        )
        if not has_boundary:
            violations.append(
                f"article_type '{article_type}': missing explicit in silico / computational validation boundary statement."
            )
    elif article_type in {"original-research-empirical", "original-research"}:
        is_rct_context = (
            research_subtype == "clinical_rct"
            or bool(re.search(r"\b(consort|randomized|randomised|rct)\b", lower))
        )
        if is_rct_context and re.search(r"\bconsort[\s\-]*2010\b", lower):
            violations.append(
                f"article_type '{article_type}': legacy 'CONSORT 2010' cited; use CONSORT 2025 (30-item checklist)."
            )
        if not re.search(r"\b(control\w*|blank[\s\-]vehicle|naked[\s\-]cargo|negative control|positive control)\b", lower):
            violations.append(
                f"article_type '{article_type}': missing explicit experimental control marker."
            )
        if not re.search(r"\b(replicate\w*|triplicate|sample size|independent batches|independent runs|arms|n\s*=\s*\d+)\b", lower):
            violations.append(
                f"article_type '{article_type}': missing explicit replicates / sample-size marker."
            )
        checks: list[tuple[str, str]] = [
            (r"\b(data sharing|data availability|code availability|available at)\b", "data sharing/availability"),
            (r"\b(funding|funded by|grant|supported by)\b", "funding"),
            (r"\b(ai\s+(?:\w+\s+)?disclosure|ai-use|ai use|ai assistance|ai-assisted|generative ai|artificial intelligence(?:\s+\w+)?\s+disclosure)\b", "AI disclosure"),
        ]
        if is_rct_context:
            checks.insert(0, (r"\b(registration|registered|registry|clinicaltrials|osf|nct\d+)\b", "registration/registry"))
        for pattern, label in checks:
            if not re.search(pattern, lower):
                violations.append(
                    f"article_type '{article_type}': missing transparency/reporting marker ({label})."
                )


def run_preflight(
    md_text: str,
    profile_name: str,
    limits: dict[str, int],
    ledger_index: dict[str, dict[str, Any]] | None = None,
    article_type: str | None = None,
    bib_keys: set[str] | None = None,
    corpus_rows: list[dict[str, Any]] | None = None,
    allow_draft: bool = False,
    research_subtype: str | None = None,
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
    inline_ay_tags = _extract_inline_author_year_tags(body_no_code)
    explicit_refs = _count_explicit_references(body_no_code)
    total_cited_count = len(cited_keys) + len(inline_ay_tags)
    ref_count = max(total_cited_count, explicit_refs)
    if ref_count > limits["max_references"]:
        violations.append(
            f"Reference count {ref_count} exceeds max_references={limits['max_references']} ({profile_name})."
        )

    # 4. Figure and table count caps
    images = list(IMAGE_RE.finditer(body_no_code))
    figure_count = len(images) + quarto_fig_count
    pipe_tables = len(TABLE_SEP_RE.findall(body_no_code)) + quarto_tbl_count
    csv_or_caption_tables = len(
        set(
            re.findall(
                r"(?:\*{0,2}\btable\s+(\d+)\s*[:.]|tables/table(\d+)|table(\d+)[_-][A-Za-z0-9_-]*\.csv)",
                body_no_code,
                re.IGNORECASE,
            )
        )
    )
    table_count = pipe_tables if pipe_tables > 0 else csv_or_caption_tables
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

    # 5b. Optional BibTeX key parity check (--bib)
    missing_bib_keys: list[str] = []
    if bib_keys is not None:
        for key in cited_keys:
            if key.lower() not in bib_keys:
                missing_bib_keys.append(key)
                violations.append(
                    f"Cited key '@{key}' is missing from the provided .bib library."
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
        _check_article_type_gates(
            body_no_code,
            article_type,
            table_count,
            figure_count,
            allow_draft,
            violations,
            research_subtype=research_subtype,
        )

    # 9. Optional Title-to-Corpus Entity Fidelity Check (--corpus)
    entity_fidelity: dict[str, Any] | None = None
    if corpus_rows is not None:
        entity_fidelity = _check_title_corpus_fidelity(
            frontmatter, body_no_code, corpus_rows, violations
        )

    passed = len(violations) == 0
    report: dict[str, Any] = {
        "verdict": "PASS" if passed else "FAIL",
        "profile": profile_name,
        "article_type": article_type,
        "research_subtype": research_subtype,
        "allow_draft": allow_draft,
        "limits": limits,
        "metrics": {
            "total_words": total_words,
            "abstract_words": abstract_words,
            "references": ref_count,
            "figures": figure_count,
            "tables": table_count,
            "cited_keys": total_cited_count,
            "pandoc_citekeys": len(cited_keys),
            "inline_author_year_citations": len(inline_ay_tags),
        },
        "violations": violations,
    }
    if bib_keys is not None:
        report["missing_bib_keys"] = missing_bib_keys
    if entity_fidelity is not None:
        report["entity_fidelity"] = entity_fidelity
    return report, passed


def main(argv: list[str] | None = None) -> int:
    default_profiles = (
        Path(__file__).resolve().parent.parent / "profiles" / "quarto_profiles.yaml"
    )
    parser = argparse.ArgumentParser(
        prog="preflight_check.py",
        description=(
            "Validate a .md/.qmd manuscript against publisher profile limits, "
            "heading hierarchy, image alt-text, retracted/withdrawn ledger keys, "
            "BibTeX keys (--bib), Title-to-Corpus entity fidelity (--corpus), "
            "and context-adaptive article-type reporting gates."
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
            "original-research-empirical",
            "original-research-computational",
        ],
        default=None,
        help="Optional article-type reporting gate (backward compatible when omitted).",
    )
    parser.add_argument(
        "--research-subtype",
        choices=[
            "none",
            "wet_lab_field",
            "clinical_rct",
            "computational_in_silico",
            "methods_benchmark",
        ],
        default=None,
        help="Optional research subtype refining empirical vs. computational/RCT reporting gates.",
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
    parser.add_argument(
        "--bib",
        type=Path,
        default=None,
        help="Optional BibTeX library (.bib) verifying every [@citekey] exists.",
    )
    parser.add_argument(
        "--corpus",
        type=Path,
        default=None,
        help="Optional extraction_matrix.json / corpus JSON for Title-to-Corpus entity fidelity check.",
    )
    parser.add_argument(
        "--allow-draft",
        action="store_true",
        help="Allow incomplete drafts (skips systematic-review Risk-of-Bias and figure requirement).",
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
        bib_keys = _load_bib_keys(args.bib) if args.bib else None
        corpus_rows = _load_corpus_rows(args.corpus) if args.corpus else None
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
        bib_keys=bib_keys,
        corpus_rows=corpus_rows,
        allow_draft=args.allow_draft,
        research_subtype=args.research_subtype,
    )
    for v in report["violations"]:
        print(f"ERROR: {v}", file=sys.stderr)

    print(json.dumps(report, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
