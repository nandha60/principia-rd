#!/usr/bin/env python3
"""Lean two-mode curator: Scopus/OpenAlex chunk streaming and section-batch 3-way evidence curation."""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)
HTML_TAG_RE = re.compile(r"<[^>]+>")
TRAILING_INITIALS_RE = re.compile(r"^[A-Z]{1,4}\.?$")
NOBILIARY_PARTICLES = {"de", "da", "del", "della", "der", "des", "di", "du", "la", "le", "dos", "das", "van", "von", "bin", "ibn", "al", "el"}
PREPRINT_DOI_PREFIXES = (
    "10.21203/rs.",
    "10.20944/preprints",
    "10.1101/",
    "10.26434/",
    "10.31219/",
    "10.48550/arxiv",
    "10.2139/ssrn",
)
BOUNDARY_STOPWORDS = {
    "with", "from", "that", "this", "must", "only", "using", "under", "into",
    "when", "where", "which", "while", "such", "also", "both", "than", "then",
    "have", "been", "were", "will", "over", "each", "more", "most", "less",
    "least", "other", "their", "there", "these", "those", "about", "after",
    "before", "between", "without", "within", "across", "against", "among",
    "through", "during", "including", "excluding", "excluded", "studies", "study",
    "primary", "strict", "adjacent", "context", "explicit", "explicitly", "tested",
    "evaluated", "reported", "retained", "claims", "claim", "evidence", "data",
    "peer", "reviewed", "published", "records", "record", "trials", "trial",
    "assay", "assays", "analysis", "analyses", "control", "controls", "lacking",
    "unless", "specifically", "included", "evaluating", "superiority", "minimum",
    "criteria", "criterion", "matching", "matched", "related", "general",
    "domain", "domains", "non", "pure", "purely", "experimental",
}
REVIEW_TYPE_TOKENS = {
    "review", "systematic-review", "systematic_review", "scoping-review",
    "scoping_review", "narrative-review", "narrative_review", "critical-review",
    "critical_review", "meta-analysis", "meta_analysis", "bibliometric", "overview",
}
REVIEW_TITLE_RE = re.compile(
    r"\b(systematic review|scoping review|narrative review|critical review|"
    r"meta[\s-]analysis|bibliometric|comprehensive review|review of|overview of)\b",
    re.IGNORECASE,
)
CONTRADICTION_RE = re.compile(
    r"\b(contradict\w*|conflict\w*|inconsistent|mixed results?|opposite effect|"
    r"however|no significant|failed to replicate|divergent|corrigendum|erratum)\b",
    re.IGNORECASE,
)
CONTROL_PRESENT_RE = re.compile(
    r"\b(blank[\s_-]?vehicle|vehicle control|naked[\s_-]?cargo|unencapsulated|"
    r"bulk[\s_-]?equivalent|negative control|positive control|matched control|sham|placebo|baseline control|ablation)\b",
    re.IGNORECASE,
)
PREDATORY_RE = re.compile(r"\b(predatory|hijacked|disbanded|delisted|beall)\b", re.IGNORECASE)
RETRACT_STATUS_TOKENS = {"retracted", "withdrawn", "disbanded", "excluded_retracted", "predatory_or_retracted_blocked"}


def clean_html_text(raw: Any) -> str:
    if raw is None:
        return ""
    out = str(raw)
    for _ in range(3):
        unescaped = html.unescape(out)
        if unescaped == out:
            break
        out = unescaped
    out = HTML_TAG_RE.sub("", out)
    out = out.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", out).strip()


def _discipline_control_gap_note(discipline: str) -> str:
    d = discipline.strip().lower()
    if d == "life-medical":
        return "missing explicit placebo/comparator, blinding, or ITT control"
    if d == "computational-ai":
        return "missing explicit baseline/ablation or deterministic seed control"
    if d == "materials-chemical":
        return "missing explicit reference-standard or characterization control"
    return "missing explicit vehicle/bulk/comparator control"


def _excerpt_text(raw: Any, limit: int = 500) -> str:
    """Collapse whitespace/tabs and truncate cleanly on a sentence or word boundary preserving '<'."""
    text = clean_html_text(raw)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    sent_end = max(cut.rfind(". "), cut.rfind("; "))
    if sent_end >= int(limit * 0.55):
        return cut[: sent_end + 1].strip()
    sp = cut.rfind(" ")
    return (cut[:sp] if sp > 0 else cut).rstrip(" ,;:-") + "…"


def normalize_doi(raw: str) -> str:
    return DOI_PREFIX_RE.sub("", raw.strip()).strip().lower()


def normalize_title(raw: str) -> str:
    cleaned = clean_html_text(raw)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", cleaned.strip().lower())).strip()


def _safe_int(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        return int(str(val).strip())
    except (TypeError, ValueError):
        return default


def _is_preprint(rec: dict[str, Any], doi: str | None = None) -> bool:
    if rec.get("is_preprint") is True or str(rec.get("is_preprint") or "").lower() in {"true", "1", "yes"}:
        return True
    norm_doi = doi if doi is not None else normalize_doi(str(rec.get("doi") or ""))
    if norm_doi and any(norm_doi.startswith(p) for p in PREPRINT_DOI_PREFIXES):
        return True
    st = str(rec.get("study_type") or rec.get("type") or rec.get("evidence_role") or "").lower()
    if "preprint" in st:
        return True
    return False


def _parse_surname_from_string(author_str: str) -> str:
    cleaned = clean_html_text(author_str)
    if not cleaned:
        return "Unknown"
    if "," in cleaned:
        return cleaned.split(",", 1)[0].strip() or "Unknown"
    tokens = [t.strip(".,;") for t in cleaned.split() if t.strip(".,;")]
    if not tokens:
        return "Unknown"
    if len(tokens) == 1:
        return tokens[0]
    if TRAILING_INITIALS_RE.match(tokens[-1]):
        end = len(tokens)
        while end > 1 and TRAILING_INITIALS_RE.match(tokens[end - 1]):
            end -= 1
        prefix = tokens[:end]
        if prefix and any(any(ch.islower() for ch in tok) for tok in prefix):
            return " ".join(prefix)
    idx = len(tokens) - 1
    while idx > 1 and tokens[idx - 1].lower() in NOBILIARY_PARTICLES:
        idx -= 1
    return " ".join(tokens[idx:])


def _extract_authors_raw_list(rec: dict[str, Any]) -> list[str]:
    authors = rec.get("authors_list") or rec.get("authors") or []
    if isinstance(authors, list) and authors:
        out: list[str] = []
        for item in authors:
            if isinstance(item, dict):
                if isinstance(item.get("lastName"), str) and item["lastName"].strip():
                    ln = clean_html_text(item["lastName"])
                    ini = clean_html_text(item.get("initials") or item.get("firstName") or "")
                    out.append(f"{ln}, {ini}" if ini else ln)
                else:
                    raw = item.get("fullName") or item.get("display_name") or item.get("name") or ""
                    if clean_html_text(raw):
                        out.append(clean_html_text(raw))
            elif clean_html_text(item):
                out.append(clean_html_text(item))
        if out:
            return out
    elif isinstance(authors, str) and authors.strip():
        return [clean_html_text(a) for a in re.split(r";|\band\b", authors) if clean_html_text(a)]
    fa = str(rec.get("first_author") or rec.get("author") or "").strip()
    if fa:
        return [clean_html_text(a) for a in re.split(r";|\band\b", fa) if clean_html_text(a)]
    return []


def _extract_first_surname(rec: dict[str, Any]) -> str:
    authors = _extract_authors_raw_list(rec)
    if authors:
        return _parse_surname_from_string(authors[0])
    return "Unknown"


def _make_author_year_tag(rec: dict[str, Any]) -> str:
    explicit = str(rec.get("author_year_tag") or "").strip()
    if explicit:
        return explicit if explicit.startswith("(") else f"({explicit})"
    authors = _extract_authors_raw_list(rec)
    year = _safe_int(rec.get("year"), 0)
    yr_str = str(year) if year > 0 else "n.d."
    if not authors:
        return f"(Unknown, {yr_str})"
    s1 = _parse_surname_from_string(authors[0])
    if len(authors) == 1:
        return f"({s1}, {yr_str})"
    if len(authors) == 2:
        s2 = _parse_surname_from_string(authors[1])
        return f"({s1} & {s2}, {yr_str})"
    return f"({s1} et al., {yr_str})"


def _disambiguate_author_year_tags(records: list[dict[str, Any]]) -> None:
    """Append deterministic a/b/c suffixes when distinct records share an identical (author_year_tag)."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        tag = str(rec.get("author_year_tag") or "").strip()
        if tag:
            groups[tag].append(rec)
    for tag, items in groups.items():
        if len(items) < 2:
            continue
        m = re.match(r"^\((.+?,\s*(?:19|20)\d{2})\)$", tag)
        if not m:
            continue
        base = m.group(1)
        items.sort(key=lambda r: (str(r.get("doi") or ""), str(r.get("citekey") or "")))
        for idx, rec in enumerate(items):
            suffix = chr(ord("a") + idx) if idx < 26 else f"_{idx + 1}"
            rec["author_year_tag"] = f"({base}{suffix})"


def _surname_slug(raw: str) -> str:
    folded = raw.replace("ı", "i").replace("İ", "I")
    folded = "".join(ch for ch in unicodedata.normalize("NFKD", folded) if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", folded.lower()) or "anon"


def _make_citekey(rec: dict[str, Any], used: set[str]) -> str:
    explicit = str(rec.get("citekey") or rec.get("record_id") or "").strip()
    if explicit and explicit.lower() not in used:
        used.add(explicit.lower())
        return explicit
    surname_slug = _surname_slug(_extract_first_surname(rec))
    year = _safe_int(rec.get("year"), 0)
    yr_str = str(year) if year > 0 else "nd"
    words = [w for w in re.findall(r"[a-z0-9]+", clean_html_text(rec.get("title") or "").lower()) if w not in {"the", "a", "an", "of", "in", "on", "for", "and", "to", "with"}]
    kw = words[0][:12] if words else "study"
    base = f"{surname_slug}{yr_str}{kw}"
    key = base
    n = 1
    while key.lower() in used:
        n += 1
        key = f"{base}_{n}"
    used.add(key.lower())
    return key


def _infer_mechanism_group(text_low: str) -> str:
    if any(k in text_low for k in ("chitosan", "alginate", "cellulose nanocrystal", "biopolymer", "pectin", "gelatin", "cyclodextrin", "beads", "hydrogel")):
        return "Biopolymer / encapsulated carrier"
    if any(k in text_low for k in ("spodoptera", "aphid", "aphis", "bemisia", "tuta absoluta", "dysdercus", "schizaphis", "liriomyza", "plutella", "tetranychus")):
        return "Foliar / crop arthropod bioefficacy"
    if any(k in text_low for k in ("aedes", "culex", "anopheles", "mosquito")):
        return "Mosquito / vector larvicidal context"
    if any(k in text_low for k in ("tribolium", "sitophilus", "stored grain", "stored-product", "weevil")):
        return "Stored-product pest context"
    if any(k in text_low for k in ("phytotox", "honeybee", "apis mellifera", "pollinator", "trichogramma", "non-target", "ecotox", "varroa")):
        return "Non-target / phytotoxicity & biosafety"
    if any(k in text_low for k in ("ultrasoni", "high-shear", "phase inversion", "zeta potential", "polydispersity", "ostwald", "droplet size")):
        return "Nanoemulsion formulation & stability"
    return ""


def _is_retracted_or_predatory(rec: dict[str, Any]) -> tuple[bool, str]:
    if rec.get("is_retracted") is True or str(rec.get("is_retracted") or "").lower() in {"true", "1", "yes"}:
        return True, "retracted"
    if rec.get("retracted") is True or rec.get("withdrawn") is True:
        return True, "retracted"
    for k in ("status", "editorial_status", "retraction_status", "quality_tier", "stratum"):
        val = str(rec.get(k) or "").strip().lower().replace("-", "_").replace(" ", "_")
        if val in RETRACT_STATUS_TOKENS:
            return True, val
    journal_blob = " ".join(str(rec.get(k) or "") for k in ("journal", "venue", "quality_note", "editorial_status"))
    if PREDATORY_RE.search(journal_blob):
        return True, "predatory_or_disbanded"
    return False, ""


def _correction_flag(rec: dict[str, Any]) -> str:
    flags = rec.get("correction_flags")
    if isinstance(flags, list) and flags:
        return ";".join(str(f) for f in flags if str(f).strip())
    parts: list[str] = []
    for k in ("correction_flag", "corrigendum", "erratum", "expression_of_concern"):
        v = rec.get(k)
        if v is True:
            parts.append(k)
        elif isinstance(v, str) and v.strip():
            parts.append(v.strip())
    return ";".join(parts)


def _record_text(rec: dict[str, Any]) -> str:
    parts = [
        str(rec.get("title") or ""),
        str(rec.get("abstract") or ""),
        str(rec.get("notes") or ""),
        str(rec.get("claim_summary") or ""),
    ]
    for k in ("keywords", "concepts", "author keywords", "index keywords"):
        val = rec.get(k)
        if isinstance(val, list):
            parts.extend(str(x.get("display_name") if isinstance(x, dict) else x) for x in val)
        elif isinstance(val, str):
            parts.append(val)
    return " ".join(parts)


def _load_records_from_file(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        out: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                norm = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k is not None}
                mapped = dict(norm)
                if "article title" in norm and "title" not in norm:
                    mapped["title"] = norm["article title"]
                if "source title" in norm and "journal" not in norm:
                    mapped["journal"] = norm["source title"]
                if "publication year" in norm and "year" not in norm:
                    mapped["year"] = norm["publication year"]
                if "document type" in norm and "study_type" not in norm:
                    mapped["study_type"] = norm["document type"]
                if "quartile" not in mapped and "sjr_quartile" in norm:
                    mapped["quartile"] = norm["sjr_quartile"]
                out.append(mapped)
        return out
    text = path.read_text(encoding="utf-8")
    if suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    data = json.loads(text)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("records", "entries", "items", "results"):
            if isinstance(data.get(key), list):
                return data[key]
    raise ValueError(f"Unsupported JSON shape in {path}")


def load_input_records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"Input path not found: {path}")
    if path.is_file():
        return _load_records_from_file(path)
    records: list[dict[str, Any]] = []
    for child in sorted(path.iterdir()):
        if child.is_file() and child.suffix.lower() in {".json", ".jsonl", ".csv"}:
            recs = _load_records_from_file(child)
            fallback_sec = re.sub(r"^section_", "", child.stem)
            for r in recs:
                r.setdefault("section_id", fallback_sec)
            records.extend(recs)
    return records


def load_boundary(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    if not path.is_file():
        raise FileNotFoundError(f"Evidence boundary file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Evidence boundary JSON must be an object.")
    return data


def _content_tokens(text: str) -> set[str]:
    return {
        t
        for t in re.findall(r"[a-z0-9]{4,}", clean_html_text(text).lower())
        if t not in BOUNDARY_STOPWORDS
    }


def _criteria_match(text_low: str, criteria: list[str]) -> bool:
    for crit in criteria:
        c = clean_html_text(crit).lower()
        if not c:
            continue
        if len(c.split()) <= 6 and c in text_low:
            return True
        tokens = sorted(_content_tokens(c))
        if len(tokens) >= 2 and sum(1 for t in tokens if t in text_low) >= min(2, len(tokens)):
            return True
    return False


def _exclusion_match(text_low: str, exclusions: list[str], positive_tokens: set[str]) -> bool:
    """Match opposite-question exclusions using ONLY short phrases or tokens disjoint from positive criteria."""
    for crit in exclusions:
        c = clean_html_text(crit).lower()
        if not c:
            continue
        words = c.split()
        # Short explicit exclusion label (e.g., "perovskite solar cell", "tumor chemotherapy nanocarrier")
        if len(words) <= 6 and c in text_low:
            return True
        # Check hyphenated compound phrases inside long prose sentences (e.g., "food-packaging", "shelf-life")
        for comp in re.findall(r"[a-z]{3,}-[a-z]{3,}", c):
            parts = set(comp.split("-"))
            if parts.isdisjoint(positive_tokens) and (comp in text_low or comp.replace("-", " ") in text_low):
                return True
        # Disjoint exclusion-only tokens (exclude every domain noun shared with strict/adjacent criteria)
        disjoint = {t for t in _content_tokens(c) if t not in positive_tokens}
        if len(disjoint) >= 2:
            hits = sum(1 for t in disjoint if re.search(rf"\b{re.escape(t)}\b", text_low))
            if hits >= 2:
                return True
    return False


def _detect_discipline_from_manifest(*paths: Path | None) -> str:
    for start in paths:
        if start is None:
            continue
        cur = start.resolve().parent if (start.is_file() or not start.is_dir()) else start.resolve()
        for _ in range(4):
            mf = cur / "manifest.yaml"
            if mf.is_file():
                txt = mf.read_text(encoding="utf-8", errors="replace")
                m = re.search(r'^\s*discipline_profile:\s*["\']?([A-Za-z0-9_-]+)["\']?', txt, re.MULTILINE)
                if m:
                    return m.group(1).strip().lower()
            if cur.parent == cur:
                break
            cur = cur.parent
    return ""


def _is_cs_arxiv_allowed(doi: str, discipline: str, allow_preprints: bool) -> bool:
    if allow_preprints:
        return True
    return doi.startswith("10.48550/arxiv") and discipline.strip().lower() in {"computational-ai", "computer-science"}


def _classify_evidence_role(rec: dict[str, Any], discipline: str = "", allow_preprints: bool = False) -> str:
    doi = normalize_doi(str(rec.get("doi") or ""))
    if _is_preprint(rec, doi):
        if _is_cs_arxiv_allowed(doi, discipline, allow_preprints):
            return "preprint_primary_eligible"
        return "preprint_monitoring_only"
    explicit = str(rec.get("evidence_role") or "").strip().lower()
    if explicit in {"primary_evidence", "narrative_review", "preprint_monitoring_only", "preprint_primary_eligible"}:
        return explicit
    st = str(rec.get("study_type") or rec.get("type") or "").strip().lower().replace(" ", "-")
    if st in REVIEW_TYPE_TOKENS or "review" in st or "meta-analysis" in st:
        return "narrative_review"
    if REVIEW_TITLE_RE.search(clean_html_text(rec.get("title") or "")):
        return "narrative_review"
    return "primary_evidence"


def _classify_quality_tier(rec: dict[str, Any], discipline: str = "", allow_preprints: bool = False) -> str:
    is_bad, _ = _is_retracted_or_predatory(rec)
    if is_bad:
        return "predatory_or_retracted_blocked"
    doi = normalize_doi(str(rec.get("doi") or ""))
    if _is_preprint(rec, doi):
        if _is_cs_arxiv_allowed(doi, discipline, allow_preprints):
            return "preprint_eligible_cs"
        return "Q3_Q4_flagged"
    explicit = str(rec.get("quality_tier") or "").strip()
    if explicit in {"Q1_Q2_verified", "Q3_Q4_flagged", "predatory_or_retracted_blocked", "preprint_eligible_cs"}:
        return explicit
    q = str(rec.get("quartile") or rec.get("sjr_quartile") or rec.get("journal_quartile") or "").strip().upper()
    if q in {"Q1", "Q2"}:
        return "Q1_Q2_verified"
    if q in {"Q3", "Q4"}:
        return "Q3_Q4_flagged"
    return "Q1_Q2_verified" if rec.get("doi") else "Q3_Q4_flagged"


def _classify_boundary(rec: dict[str, Any], text_low: str, boundary: dict[str, Any]) -> str:
    explicit = str(rec.get("evidence_boundary") or "").strip().lower()
    if explicit in {"strict_confirmed", "adjacent_context", "opposite_question_exclude"}:
        return explicit
    opp = [str(x) for x in (boundary.get("opposite_question_exclusions") or [])]
    strict = [str(x) for x in (boundary.get("strict_confirmed_criteria") or [])]
    adj = [str(x) for x in (boundary.get("adjacent_context_criteria") or [])]
    positive_tokens: set[str] = set()
    for crit in strict + adj:
        positive_tokens.update(_content_tokens(crit))
    if opp and _exclusion_match(text_low, opp, positive_tokens):
        return "opposite_question_exclude"
    if strict and _criteria_match(text_low, strict):
        return "strict_confirmed"
    if adj and _criteria_match(text_low, adj):
        return "adjacent_context"
    return "strict_confirmed" if not strict else "adjacent_context"


def _split_terms(raw: str) -> list[str]:
    return [t.strip().lower() for t in raw.split(",") if t.strip()]


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            flat = {}
            for k in fieldnames:
                v = row.get(k, "")
                if isinstance(v, list):
                    flat[k] = ";".join(str(x) for x in v)
                else:
                    flat[k] = v
            writer.writerow(flat)


MASTER_FIELDS = [
    "citekey",
    "author_year_tag",
    "doi",
    "title",
    "journal",
    "year",
    "is_preprint",
    "evidence_role",
    "evidence_boundary",
    "quality_tier",
    "internal_contradiction_flag",
    "internal_contradiction_note",
    "control_equivalence_gap",
    "control_equivalence_note",
    "correction_flag",
    "is_retracted",
    "primary_section",
    "cross_section_tags",
    "principle_of_action",
    "mechanism_group",
    "exclusion_code",
]


def _write_master_outputs(out_master: Path, records: list[dict[str, Any]], summary: dict[str, Any]) -> tuple[Path, Path]:
    if out_master.suffix.lower() in {".json", ".csv"} or (
        out_master.name == "master_reference_pool" and not out_master.is_dir()
    ):
        json_path = out_master.with_suffix(".json")
        csv_path = out_master.with_suffix(".csv")
    else:
        out_master.mkdir(parents=True, exist_ok=True)
        json_path = out_master / "master_reference_pool.json"
        csv_path = out_master / "master_reference_pool.csv"

    json_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "0.1.0",
        "summary": summary,
        "records": records,
    }
    json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    _write_csv(csv_path, records, MASTER_FIELDS)
    return json_path, csv_path


def _write_figure_blueprints(out_dir: Path, sections_map: dict[str, list[dict[str, Any]]]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "figure_blueprints_template.md"
    lines = [
        "# Conceptual Figure Blueprints Template (Manual Author Creation Only)",
        "",
        "> Policy: No AI image generation is permitted for scientific evidence figures.",
        "> Authors should draft figures manually in BioRender, Inkscape, Illustrator, or R/Python from verified data.",
        "",
        "| Figure Slot | Target Section | Recommended Format | Verified Records Available | Key Visual Comparison / Axis |",
        "| --- | --- | --- | ---: | --- |",
    ]
    for idx, (sec, rows) in enumerate(sorted(sections_map.items()), start=1):
        strict_n = sum(1 for r in rows if r.get("evidence_boundary") == "strict_confirmed")
        adj_n = sum(1 for r in rows if r.get("evidence_boundary") == "adjacent_context")
        lines.append(
            f"| Fig. {idx} | `{sec}` | Mechanism schematic / evidence matrix | {strict_n} strict, {adj_n} adjacent | Compare confirmed mechanisms, control gaps, and contradictions |"
        )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run_scopus_chunks(
    records: list[dict[str, Any]],
    chunk_size: int,
    boundary: dict[str, Any],
    include_terms: list[str],
    exclude_terms: list[str],
    out_sections_dir: Path | None,
    out_master: Path | None,
    allow_empty: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    if not (100 <= chunk_size <= 200):
        raise ValueError(f"chunk_size must be between 100 and 200 (got {chunk_size}).")

    total = len(records)
    seen_dois: set[str] = set()
    seen_titles: set[str] = set()
    used_keys: set[str] = set()
    useful: list[dict[str, Any]] = []
    archived: list[dict[str, Any]] = []
    duplicates = 0
    chunk_logs: list[dict[str, Any]] = []
    archive_breakdown: Counter[str] = Counter()

    for c_idx, start in enumerate(range(0, total, chunk_size), start=1):
        chunk = records[start : start + chunk_size]
        c_useful = 0
        c_arch = 0
        c_dup = 0
        for rec in chunk:
            doi = normalize_doi(str(rec.get("doi") or ""))
            clean_title = clean_html_text(rec.get("title") or "")
            tnorm = normalize_title(clean_title)
            yr = _safe_int(rec.get("year"), 0)
            ty_key = f"{tnorm}:{yr}" if tnorm else ""

            if (doi and doi in seen_dois) or (not doi and ty_key and ty_key in seen_titles):
                duplicates += 1
                c_dup += 1
                continue
            if doi:
                seen_dois.add(doi)
            if ty_key:
                seen_titles.add(ty_key)

            text = clean_html_text(_record_text(rec))
            text_low = text.lower()
            is_bad, bad_reason = _is_retracted_or_predatory(rec)
            is_prep = _is_preprint(rec, doi)
            qual = _classify_quality_tier(rec)
            role = _classify_evidence_role(rec)
            eb = _classify_boundary(rec, text_low, boundary)

            excl_code = ""
            if is_bad:
                excl_code = f"EXCL_{bad_reason.upper()}"
            elif is_prep:
                excl_code = "EXCL_PREPRINT"
            elif eb == "opposite_question_exclude":
                excl_code = "EXCL_OPPOSITE_QUESTION"
            elif exclude_terms and any(et in text_low for et in exclude_terms):
                excl_code = "EXCL_TERM_FILTER"
            elif include_terms and not any(it in text_low for it in include_terms):
                excl_code = "EXCL_NON_MATCH"

            has_contra = bool(CONTRADICTION_RE.search(text) or _correction_flag(rec))
            ctrl_gap = (role == "primary_evidence") and not bool(CONTROL_PRESENT_RE.search(text))
            poa = str(rec.get("principle_of_action") or rec.get("mechanism_group") or "").strip() or _infer_mechanism_group(text_low)
            entry = {
                "citekey": _make_citekey(rec, used_keys),
                "author_year_tag": _make_author_year_tag(rec),
                "doi": doi,
                "title": clean_title,
                "journal": clean_html_text(rec.get("journal") or rec.get("venue") or ""),
                "year": yr,
                "is_preprint": is_prep,
                "evidence_role": role,
                "evidence_boundary": eb,
                "quality_tier": qual,
                "internal_contradiction_flag": has_contra,
                "internal_contradiction_note": "contradiction/correction marker in Ti/Ab" if has_contra else "",
                "control_equivalence_gap": ctrl_gap,
                "control_equivalence_note": "no explicit vehicle/bulk/sham control term in Ti/Ab" if ctrl_gap else "",
                "correction_flag": _correction_flag(rec),
                "is_retracted": is_bad,
                "primary_section": str(rec.get("section_id") or f"chunk_{c_idx:02d}"),
                "cross_section_tags": [],
                "principle_of_action": poa,
                "mechanism_group": poa,
                "exclusion_code": excl_code,
            }
            if excl_code:
                archived.append(entry)
                archive_breakdown[excl_code] += 1
                c_arch += 1
            else:
                useful.append(entry)
                c_useful += 1

        chunk_logs.append(
            {
                "chunk_id": f"C{c_idx:02d}",
                "input": len(chunk),
                "useful": c_useful,
                "archived": c_arch,
                "duplicates": c_dup,
            }
        )

    _disambiguate_author_year_tags(useful + archived)
    errors: list[str] = []
    if total != len(useful) + len(archived) + duplicates:
        errors.append(
            f"PRISMA_CONSERVATION_DRIFT: total={total} != useful({len(useful)}) + archived({len(archived)}) + duplicates({duplicates})."
        )
    if total > 0 and len(useful) == 0 and not allow_empty:
        errors.append(
            f"FAIL_ZERO_YIELD: 0 of {total} records remained useful after boundary/exclusion filtering. "
            "Review opposite_question_exclusions or pass --allow-empty explicitly."
        )

    verdict = "PASS" if not errors else ("FAIL_ZERO_YIELD" if any("FAIL_ZERO_YIELD" in e for e in errors) else "FAIL")
    summary = {
        "mode": "scopus-chunks",
        "chunk_size": chunk_size,
        "chunks_processed": len(chunk_logs),
        "total": total,
        "useful": len(useful),
        "archived": len(archived),
        "duplicates": duplicates,
        "conservation_check": f"{total} == ({len(useful)} + {len(archived)} + {duplicates})",
        "archive_breakdown": dict(sorted(archive_breakdown.items())),
        "chunk_logs": chunk_logs,
        "verdict": verdict,
        "errors": errors,
    }

    if out_sections_dir is not None:
        out_sections_dir.mkdir(parents=True, exist_ok=True)
        _write_csv(out_sections_dir / "scopus_useful.csv", useful, MASTER_FIELDS)
        _write_csv(out_sections_dir / "scopus_archived.csv", archived, MASTER_FIELDS)
        _write_csv(out_sections_dir / "scopus_chunk_logs.csv", chunk_logs, ["chunk_id", "input", "useful", "archived", "duplicates"])
        _write_figure_blueprints(out_sections_dir, {"scopus_pool": useful})
    if out_master is not None:
        _write_master_outputs(out_master, useful + archived, summary)

    return summary, errors


def run_section_batches(
    records: list[dict[str, Any]],
    batch_size: int,
    boundary: dict[str, Any],
    out_sections_dir: Path | None,
    out_master: Path | None,
    allow_empty: bool = False,
    discipline: str = "",
    allow_preprints: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1.")

    used_keys: set[str] = set()
    by_dedupe: dict[str, dict[str, Any]] = {}
    best_score_by_key: dict[str, float] = {}
    duplicates = 0

    for rec in records:
        doi = normalize_doi(str(rec.get("doi") or ""))
        clean_title = clean_html_text(rec.get("title") or "")
        tnorm = normalize_title(clean_title)
        yr = _safe_int(rec.get("year"), 0)
        dedupe_key = f"doi:{doi}" if doi else f"ty:{tnorm}:{yr}"
        sec = str(rec.get("primary_section") or rec.get("section_id") or "general").strip()
        row_sec = str(rec.get("section_id") or sec).strip()
        try:
            row_score = float(rec.get("match_score") if rec.get("match_score") is not None else 0.0)
        except (TypeError, ValueError):
            row_score = 0.0

        raw_cross = rec.get("cross_section_tags") or []
        if isinstance(raw_cross, str):
            cross_list = [x.strip() for x in re.split(r"[;,|]", raw_cross) if x.strip()]
        else:
            cross_list = [str(x).strip() for x in raw_cross if str(x).strip()]
        raw_matched = rec.get("matched_sections") or []
        if isinstance(raw_matched, list):
            cross_list.extend(str(x).strip() for x in raw_matched if str(x).strip())

        if dedupe_key in by_dedupe:
            duplicates += 1
            existing = by_dedupe[dedupe_key]
            prev_score = best_score_by_key.get(dedupe_key, 0.0)
            if row_score > prev_score and row_sec:
                old_primary = existing["primary_section"]
                existing["primary_section"] = row_sec
                best_score_by_key[dedupe_key] = row_score
                if old_primary and old_primary != row_sec and old_primary not in existing["cross_section_tags"]:
                    existing["cross_section_tags"].append(old_primary)
                existing["cross_section_tags"] = [t for t in existing["cross_section_tags"] if t != row_sec]
            for tag in [sec, row_sec, *cross_list]:
                if tag and tag != existing["primary_section"] and tag not in existing["cross_section_tags"]:
                    existing["cross_section_tags"].append(tag)
            continue

        text = clean_html_text(_record_text(rec))
        text_low = text.lower()
        is_bad, bad_reason = _is_retracted_or_predatory(rec)
        is_prep = _is_preprint(rec, doi)
        cs_prep_ok = is_prep and _is_cs_arxiv_allowed(doi, discipline, allow_preprints)
        role = _classify_evidence_role(rec, discipline=discipline, allow_preprints=allow_preprints)
        eb = _classify_boundary(rec, text_low, boundary)
        qual = _classify_quality_tier(rec, discipline=discipline, allow_preprints=allow_preprints)

        contra_raw = rec.get("internal_contradiction_flag")
        contra_flag = (
            contra_raw if isinstance(contra_raw, bool)
            else str(contra_raw or "").lower() in {"true", "1", "yes"} or bool(CONTRADICTION_RE.search(text)) or bool(_correction_flag(rec))
        )
        contra_note = str(rec.get("internal_contradiction_note") or ("contradiction/correction signal detected" if contra_flag else "")).strip()

        ctrl_raw = rec.get("control_equivalence_gap")
        if isinstance(ctrl_raw, bool):
            ctrl_gap = ctrl_raw
        elif str(ctrl_raw or "").lower() in {"true", "false", "1", "0", "yes", "no"}:
            ctrl_gap = str(ctrl_raw).lower() in {"true", "1", "yes"}
        else:
            ctrl_gap = (role == "primary_evidence") and not bool(CONTROL_PRESENT_RE.search(text))
        ctrl_note = str(rec.get("control_equivalence_note") or (_discipline_control_gap_note(discipline) if ctrl_gap else "")).strip()

        if is_bad:
            excl_code = f"EXCL_{bad_reason.upper()}"
        elif is_prep and not cs_prep_ok:
            excl_code = "EXCL_PREPRINT"
        elif eb == "opposite_question_exclude":
            excl_code = "EXCL_OPPOSITE_QUESTION"
        else:
            excl_code = ""

        poa = clean_html_text(rec.get("principle_of_action") or rec.get("mechanism_group") or "") or _infer_mechanism_group(text_low)
        cross_dedup = [t for t in dict.fromkeys([row_sec, *cross_list]) if t and t != sec]
        best_score_by_key[dedupe_key] = row_score
        by_dedupe[dedupe_key] = {
            "citekey": _make_citekey(rec, used_keys),
            "author_year_tag": _make_author_year_tag(rec),
            "doi": doi,
            "title": clean_title,
            "abstract": _excerpt_text(rec.get("abstract") or "", limit=600),
            "journal": clean_html_text(rec.get("journal") or rec.get("venue") or ""),
            "year": yr,
            "study_type": str(rec.get("study_type") or rec.get("type") or "").strip(),
            "is_preprint": is_prep,
            "evidence_role": role,
            "evidence_boundary": eb,
            "quality_tier": qual,
            "internal_contradiction_flag": contra_flag,
            "internal_contradiction_note": contra_note,
            "control_equivalence_gap": ctrl_gap,
            "control_equivalence_note": ctrl_note,
            "correction_flag": _correction_flag(rec),
            "is_retracted": is_bad,
            "primary_section": sec,
            "cross_section_tags": cross_dedup,
            "principle_of_action": poa,
            "mechanism_group": poa,
            "exclusion_code": excl_code,
        }

    master_records = list(by_dedupe.values())
    _disambiguate_author_year_tags(master_records)

    # Emit every section present in EITHER primary_section OR cross_section_tags[]
    sections_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in master_records:
        all_secs = list(dict.fromkeys([r["primary_section"], *r["cross_section_tags"]]))
        for sec in all_secs:
            if sec:
                sections_map[sec].append(r)

    boundary_counts = Counter(r["evidence_boundary"] for r in master_records)
    quality_counts = Counter(r["quality_tier"] for r in master_records)
    role_counts = Counter(r["evidence_role"] for r in master_records)
    eligible_n = boundary_counts.get("strict_confirmed", 0) + boundary_counts.get("adjacent_context", 0)
    errors: list[str] = []
    if len(records) > 0 and eligible_n == 0 and not allow_empty:
        errors.append(
            f"FAIL_ZERO_YIELD: 0 of {len(master_records)} unique records classified as strict_confirmed or adjacent_context. "
            "Review opposite_question_exclusions in evidence_boundary.json or pass --allow-empty explicitly."
        )

    if out_sections_dir is not None:
        out_sections_dir.mkdir(parents=True, exist_ok=True)
        for sec, rows in sorted(sections_map.items()):
            slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", sec)
            _write_csv(out_sections_dir / f"section_{slug}.csv", rows, MASTER_FIELDS)
            md_lines = [
                f"# Section `{sec}` Curation Table",
                "",
                "| Author-Year | DOI | Role | Boundary | Quality Tier | Contradiction | Control Gap | Cross-Sections |",
                "| --- | --- | --- | --- | --- | :---: | :---: | --- |",
            ]
            for r in rows:
                md_lines.append(
                    f"| {r['author_year_tag']} | `{r['doi']}` | `{r['evidence_role']}` | "
                    f"`{r['evidence_boundary']}` | `{r['quality_tier']}` | "
                    f"{'Yes' if r['internal_contradiction_flag'] else 'No'} | "
                    f"{'Yes' if r['control_equivalence_gap'] else 'No'} | "
                    f"{', '.join(r['cross_section_tags']) or '—'} |"
                )
            md_lines.append("")
            (out_sections_dir / f"section_{slug}.md").write_text("\n".join(md_lines), encoding="utf-8")
        _write_figure_blueprints(out_sections_dir, sections_map)

    verdict = "PASS" if not errors else ("FAIL_ZERO_YIELD" if any("FAIL_ZERO_YIELD" in e for e in errors) else "FAIL")
    summary = {
        "mode": "section-batches",
        "batch_size": batch_size,
        "input_records": len(records),
        "unique_records": len(master_records),
        "duplicates_merged": duplicates,
        "sections": sorted(sections_map.keys()),
        "evidence_boundary_counts": dict(sorted(boundary_counts.items())),
        "quality_tier_counts": dict(sorted(quality_counts.items())),
        "evidence_role_counts": dict(sorted(role_counts.items())),
        "preprints_flagged": sum(1 for r in master_records if r.get("is_preprint")),
        "contradictions_flagged": sum(1 for r in master_records if r["internal_contradiction_flag"]),
        "control_gaps_flagged": sum(1 for r in master_records if r["control_equivalence_gap"]),
        "verdict": verdict,
        "errors": errors,
    }

    if out_master is not None:
        _write_master_outputs(out_master, master_records, summary)

    return summary, errors


def build_section_packet(
    section_id: str,
    master_pool_path: Path,
    out_packet: Path,
    prior_continuity: Path | None = None,
    max_continuity_lines: int = 10,
    allow_empty: bool = False,
    discipline: str = "",
    allow_preprints: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """Build an anti-context-rot stateless drafting packet for one isolated section."""
    sec_target = section_id.strip()
    if not sec_target:
        raise ValueError("--section-id must be non-empty.")
    pool_records = _load_records_from_file(master_pool_path)

    active: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    excluded_count = 0
    for rec in pool_records:
        primary = str(rec.get("primary_section") or rec.get("section_id") or "").strip()
        raw_cross = rec.get("cross_section_tags") or []
        if isinstance(raw_cross, str):
            cross_tags = [x.strip() for x in re.split(r"[;,|]", raw_cross) if x.strip()]
        else:
            cross_tags = [str(x).strip() for x in raw_cross if str(x).strip()]
        if primary != sec_target and sec_target not in cross_tags:
            continue
        eb = str(rec.get("evidence_boundary") or "").strip().lower()
        qt = str(rec.get("quality_tier") or "").strip()
        doi = normalize_doi(str(rec.get("doi") or ""))
        is_bad, _ = _is_retracted_or_predatory(rec)
        if eb == "opposite_question_exclude" or qt == "predatory_or_retracted_blocked" or is_bad:
            excluded_count += 1
            continue
        is_prep = _is_preprint(rec, doi)
        if is_prep and (
            _is_cs_arxiv_allowed(doi, discipline, allow_preprints)
            or str(rec.get("evidence_role") or "") == "preprint_primary_eligible"
            or qt == "preprint_eligible_cs"
        ):
            active.append(rec)
            continue
        if is_prep or not doi:
            quarantined.append(rec)
            continue
        active.append(rec)

    errors: list[str] = []
    if len(pool_records) > 0 and len(active) == 0 and not allow_empty:
        errors.append(
            f"FAIL_ZERO_YIELD: section '{sec_target}' has 0 eligible DOI-verified non-preprint records "
            f"(excluded={excluded_count}, quarantined={len(quarantined)}). Pass --allow-empty to override."
        )

    # Group by principle_of_action / mechanism_group (falling back to evidence_role)
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in active:
        grp = (
            str(rec.get("principle_of_action") or "").strip()
            or str(rec.get("mechanism_group") or "").strip()
            or _infer_mechanism_group(str(rec.get("title") or "").lower())
            or str(rec.get("evidence_role") or "primary_evidence").strip()
        )
        grouped[grp].append(rec)

    continuity_lines: list[str] = []
    continuity_truncated = False
    continuity_total = 0
    if prior_continuity is not None:
        if not prior_continuity.is_file():
            raise FileNotFoundError(f"Prior continuity file not found: {prior_continuity}")
        raw_lines = [ln.rstrip() for ln in prior_continuity.read_text(encoding="utf-8").splitlines() if ln.strip()]
        continuity_total = len(raw_lines)
        if continuity_total > max_continuity_lines:
            continuity_lines = raw_lines[:max_continuity_lines]
            continuity_truncated = True
        else:
            continuity_lines = raw_lines

    allow_list = list(dict.fromkeys(str(r.get("author_year_tag") or _make_author_year_tag(r)) for r in active))
    warnings: list[str] = []
    for r in active:
        tag = str(r.get("author_year_tag") or _make_author_year_tag(r))
        if r.get("internal_contradiction_flag") is True or str(r.get("internal_contradiction_flag") or "").lower() == "true":
            note = str(r.get("internal_contradiction_note") or "internal contradiction/correction signal").strip()
            warnings.append(f"- **Contradiction Warning** `{tag}`: {note}")
        if r.get("control_equivalence_gap") is True or str(r.get("control_equivalence_gap") or "").lower() == "true":
            raw_note = str(r.get("control_equivalence_note") or "").strip()
            if not raw_note or raw_note == "missing explicit vehicle/bulk/comparator control":
                raw_note = _discipline_control_gap_note(discipline)
            warnings.append(f"- **Control-Equivalence Gap** `{tag}`: {raw_note}")

    lines = [
        f"# Isolated Section Drafting Packet — Section `{sec_target}`",
        "",
        f"- **Active Eligible Records**: `{len(active)}` (quarantined preprint/missing-DOI: `{len(quarantined)}`; excluded `opposite_question_exclude`/retracted/predatory: `{excluded_count}`)",
        f"- **Mechanism Groups**: `{len(grouped)}`",
        "",
        "## Prior Continuity Summary (<=10 Lines Cap)",
    ]
    if continuity_lines:
        if continuity_truncated:
            lines.append(
                f"> WARNING: `--prior-continuity` had {continuity_total} non-empty lines and was truncated to {max_continuity_lines} lines to prevent context rot."
            )
        lines.extend(continuity_lines)
    else:
        lines.append("- None supplied (first section or standalone draft).")

    lines.extend(["", "## Allowed Inline Citations (`Author-Year` Allow-List)"])
    if allow_list:
        for r in active:
            tag = str(r.get("author_year_tag") or _make_author_year_tag(r))
            doi = normalize_doi(str(r.get("doi") or ""))
            marker = " [arXiv preprint]" if doi.startswith("10.48550/arxiv") else ""
            lines.append(f"- `{tag}`{marker}")
    else:
        lines.append("- None (zero eligible verified records assigned to this section).")

    lines.extend(["", "## Mechanism / Principle-of-Action Clusters"])
    for grp, rows in sorted(grouped.items()):
        lines.append(f"\n### `{grp}` ({len(rows)} record(s))")
        lines.append("| Author-Year | DOI | Role | Boundary | Quality |")
        lines.append("| --- | --- | --- | --- | --- |")
        for r in rows:
            tag = str(r.get("author_year_tag") or _make_author_year_tag(r))
            doi = normalize_doi(str(r.get("doi") or ""))
            marker = " [arXiv preprint]" if doi.startswith("10.48550/arxiv") else ""
            lines.append(
                f"| {tag}{marker} | `{r.get('doi', '')}` | `{r.get('evidence_role', '')}` | "
                f"`{r.get('evidence_boundary', '')}` | `{r.get('quality_tier', '')}` |"
            )

    lines.extend(["", "## Grounded Evidence Snippets (Title + Abstract Excerpt)"])
    if active:
        for r in active:
            tag = str(r.get("author_year_tag") or _make_author_year_tag(r))
            doi = normalize_doi(str(r.get("doi") or ""))
            yr = str(r.get("year") or "").strip()
            venue = clean_html_text(r.get("journal") or r.get("venue") or "").strip() or "n/a"
            stype = str(r.get("study_type") or r.get("type") or "").strip() or "unspecified"
            role = str(r.get("evidence_role") or "").strip()
            title = clean_html_text(r.get("title") or "").strip()
            excerpt = _excerpt_text(r.get("abstract") or "", limit=480)
            lines.append(
                f"- **{tag}** | `{doi}` | {yr} | {venue} | `{stype}` | `{role}`\n"
                f"  - **Title:** {title}\n"
                f"  - **Excerpt:** {excerpt if excerpt else 'Abstract unavailable in local metadata.'}"
            )
    else:
        lines.append("- None.")

    if quarantined:
        lines.extend(["", "## Quarantined (Preprint / Missing-DOI — Do Not Cite as Primary Evidence)"])
        lines.append("| Author-Year | DOI | Reason | Title |")
        lines.append("| --- | --- | --- | --- |")
        for r in quarantined:
            tag = str(r.get("author_year_tag") or _make_author_year_tag(r))
            doi = normalize_doi(str(r.get("doi") or ""))
            reason = "preprint" if _is_preprint(r, doi) else "missing_doi"
            lines.append(f"| {tag} | `{doi}` | `{reason}` | {clean_html_text(r.get('title') or '')[:90]} |")

    lines.extend(["", "## Contradiction & Control-Equivalence Warnings"])
    if warnings:
        lines.extend(warnings)
    else:
        lines.append("- No contradiction or control-equivalence warnings flagged for this section.")
    lines.append("")

    out_packet.parent.mkdir(parents=True, exist_ok=True)
    out_packet.write_text("\n".join(lines), encoding="utf-8")

    summary = {
        "mode": "section-packet",
        "section_id": sec_target,
        "active_records": len(active),
        "quarantined_preprint_or_no_doi": len(quarantined),
        "excluded_blocked_or_opposite": excluded_count,
        "mechanism_groups": sorted(grouped.keys()),
        "allow_list_count": len(allow_list),
        "continuity_total_lines": continuity_total,
        "continuity_truncated": continuity_truncated,
        "warnings_count": len(warnings),
        "discipline": discipline,
        "out_packet": out_packet.as_posix(),
        "verdict": "PASS" if not errors else "FAIL_ZERO_YIELD",
        "errors": errors,
    }
    return summary, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chunked_curator.py",
        description=(
            "Stream Scopus/OpenAlex exports in 100-200 row chunks with exact PRISMA conservation, "
            "curate question-batch or flat-corpus outputs into 3-way evidence boundary tables and master reference pool, "
            "or emit stateless anti-context-rot isolated section drafting packets."
        ),
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=["scopus-chunks", "section-batches", "section-packet", "flat-corpus"],
        help="Curation mode.",
    )
    parser.add_argument("--input", type=Path, default=None, help="Input CSV/JSONL/JSON file (or directory for section-batches).")
    parser.add_argument("--input-jsonl", type=Path, default=None, help="Input JSONL corpus path for flat-corpus mode.")
    parser.add_argument("--chunk-size", type=int, default=150, help="Chunk size for scopus-chunks mode (default: 150, allowed: 100-200).")
    parser.add_argument("--batch-size", type=int, default=8, help="Reference batch size metadata for section-batches mode (default: 8).")
    parser.add_argument("--evidence-boundary", type=Path, default=None, help="Optional evidence-boundary JSON.")
    parser.add_argument("--include-terms", default="", help="Optional comma-separated include terms (scopus-chunks mode).")
    parser.add_argument("--exclude-terms", default="", help="Optional comma-separated exclude terms (scopus-chunks mode).")
    parser.add_argument("--out-sections-dir", type=Path, default=None, help="Output directory for per-section CSV/MD curation tables and figure_blueprints_template.md.")
    parser.add_argument("--out-master", type=Path, default=None, help="Output directory or file stem for master_reference_pool.json/.csv.")
    parser.add_argument("--section-id", default="", help="Target section ID for section-packet mode.")
    parser.add_argument("--master-pool", type=Path, default=None, help="Master reference pool JSON/CSV for section-packet mode.")
    parser.add_argument("--prior-continuity", type=Path, default=None, help="Optional prior section continuity Markdown (capped at 10 lines).")
    parser.add_argument("--continuity-file", type=Path, default=None, help="Alias for --prior-continuity.")
    parser.add_argument("--out-packet", type=Path, default=None, help="Output Markdown path for section-packet mode.")
    parser.add_argument("--discipline", default="", help="Optional discipline profile slug (auto-detected from nearby manifest.yaml when omitted).")
    parser.add_argument("--allow-preprints", action="store_true", help="Allow preprints into active curation/packet allow-list.")
    parser.add_argument("--allow-empty", action="store_true", help="Allow zero active/useful records without failing closed (FAIL_ZERO_YIELD).")
    args = parser.parse_args(argv)

    try:
        in_path = args.input_jsonl if (args.mode == "flat-corpus" and args.input_jsonl is not None) else args.input
        eff_disc = args.discipline.strip().lower() or _detect_discipline_from_manifest(
            in_path, args.master_pool, args.out_master, args.out_packet
        )
        if args.mode == "section-packet":
            if not args.section_id.strip():
                raise ValueError("--section-id is required for --mode section-packet.")
            if args.master_pool is None:
                raise ValueError("--master-pool is required for --mode section-packet.")
            if args.out_packet is None:
                raise ValueError("--out-packet is required for --mode section-packet.")
            cont_path = args.prior_continuity or args.continuity_file
            summary, errors = build_section_packet(
                section_id=args.section_id,
                master_pool_path=args.master_pool,
                out_packet=args.out_packet,
                prior_continuity=cont_path,
                allow_empty=args.allow_empty,
                discipline=eff_disc,
                allow_preprints=args.allow_preprints,
            )
        else:
            if in_path is None:
                raise ValueError(f"--input (or --input-jsonl for flat-corpus) is required for --mode {args.mode}.")
            records = load_input_records(in_path)
            if args.mode == "flat-corpus":
                default_sec = args.section_id.strip() or "1"
                for rec in records:
                    if not str(rec.get("section_id") or rec.get("primary_section") or "").strip():
                        rec["section_id"] = default_sec
            boundary = load_boundary(args.evidence_boundary)
            if args.mode == "scopus-chunks":
                summary, errors = run_scopus_chunks(
                    records=records,
                    chunk_size=args.chunk_size,
                    boundary=boundary,
                    include_terms=_split_terms(args.include_terms),
                    exclude_terms=_split_terms(args.exclude_terms),
                    out_sections_dir=args.out_sections_dir,
                    out_master=args.out_master,
                    allow_empty=args.allow_empty,
                )
            else:
                summary, errors = run_section_batches(
                    records=records,
                    batch_size=args.batch_size,
                    boundary=boundary,
                    out_sections_dir=args.out_sections_dir,
                    out_master=args.out_master,
                    allow_empty=args.allow_empty,
                    discipline=eff_disc,
                    allow_preprints=args.allow_preprints,
                )
                if args.mode == "flat-corpus":
                    summary["mode"] = "flat-corpus"
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    for err in errors:
        print(f"ERROR: {err}", file=sys.stderr)
    print(json.dumps(summary, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
