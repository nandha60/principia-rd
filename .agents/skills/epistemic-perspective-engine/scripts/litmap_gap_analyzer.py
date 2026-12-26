#!/usr/bin/env python3
"""Macro-landscape Litmaps-style gap, saturation, and author-choice idea simulator."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)
OA_OPEN_VALUES = {"open", "gold", "green", "hybrid", "bronze", "oa", "true"}
REVIEW_TYPE_TOKENS = {
    "review", "systematic-review", "systematic_review", "scoping-review",
    "scoping_review", "narrative-review", "narrative_review", "critical-review",
    "critical_review", "meta-analysis", "meta_analysis", "bibliometric", "overview",
}
REVIEW_TITLE_RE = re.compile(
    r"\b(systematic review|scoping review|narrative review|critical review|"
    r"meta[\s-]analysis|bibliometric|state of the art|comprehensive review|"
    r"recent advances.*review|review of|overview of)\b",
    re.IGNORECASE,
)
ARTICLE_TYPES = (
    "critical-review",
    "narrative-review",
    "systematic-review",
    "scoping-review",
    "original-research",
)


def normalize_doi(raw: str) -> str:
    return DOI_PREFIX_RE.sub("", raw.strip()).strip().lower()


def _is_retracted(rec: dict[str, Any]) -> bool:
    if rec.get("is_retracted") is True or rec.get("retracted") is True or rec.get("withdrawn") is True:
        return True
    for k in ("status", "editorial_status", "retraction_status", "stratum"):
        val = str(rec.get(k) or "").strip().lower().replace("-", "_").replace(" ", "_")
        if val in {"retracted", "withdrawn", "excluded_retracted", "retracted_excluded"}:
            return True
    return False


def _is_oa(rec: dict[str, Any]) -> bool:
    if str(rec.get("stratum") or "").strip().lower() == "stratum_a_fulltext":
        return True
    oa_raw = rec.get("oa_status")
    if isinstance(oa_raw, bool):
        return oa_raw
    if isinstance(oa_raw, str) and oa_raw.strip().lower() in OA_OPEN_VALUES:
        return True
    if rec.get("is_oa") is True:
        return True
    if rec.get("xml_url") or rec.get("pdf_url"):
        return True
    return False


def _is_review(rec: dict[str, Any]) -> bool:
    st = str(rec.get("study_type") or rec.get("type") or "").strip().lower()
    if st:
        norm = st.replace(" ", "-")
        if norm in REVIEW_TYPE_TOKENS or "review" in norm or "meta-analysis" in norm:
            return True
        if norm in {"journal-article", "article", "research-article", "primary", "rct", "clinical-trial", "experiment"}:
            return bool(REVIEW_TITLE_RE.search(str(rec.get("title") or "")))
    return bool(REVIEW_TITLE_RE.search(str(rec.get("title") or "")))


def _extract_concepts(rec: dict[str, Any]) -> list[str]:
    raw = rec.get("concepts") if rec.get("concepts") is not None else rec.get("keywords")
    if isinstance(raw, str):
        raw = [p.strip() for p in re.split(r"[;,|]", raw) if p.strip()]
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        label = item.get("display_name") if isinstance(item, dict) else str(item)
        norm = re.sub(r"\s+", " ", str(label).strip().lower())
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def _safe_int(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def load_corpus(input_path: Path) -> list[dict[str, Any]]:
    if not input_path.is_file():
        raise FileNotFoundError(f"Corpus file not found: {input_path}")
    text = input_path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError(f"Corpus file is empty: {input_path}")

    if input_path.suffix.lower() == ".jsonl":
        records: list[Any] = []
        for idx, line in enumerate(text.splitlines(), start=1):
            s = line.strip()
            if not s:
                continue
            try:
                records.append(json.loads(s))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Line {idx}: invalid JSON: {exc}") from exc
    else:
        data = json.loads(text)
        if isinstance(data, list):
            records = data
        elif isinstance(data, dict):
            if isinstance(data.get("records"), list):
                records = data["records"]
            elif isinstance(data.get("entries"), list):
                records = data["entries"]
            else:
                raise ValueError("JSON corpus object must contain a 'records' or 'entries' list.")
        else:
            raise ValueError("JSON corpus must be a list or object.")

    validated: list[dict[str, Any]] = []
    for idx, rec in enumerate(records, start=1):
        if not isinstance(rec, dict):
            raise ValueError(f"Record {idx} must be a JSON object.")
        validated.append(rec)
    return validated


ARXIV_CATEGORY_RE = re.compile(r"^[a-z]{2,6}\.[a-z]{2,4}(?:-[a-z]{2})?$", re.IGNORECASE)
ARXIV_HYPHEN_CODES = frozenset({
    "quant-ph", "hep-th", "hep-ph", "hep-ex", "hep-lat",
    "cond-mat", "astro-ph", "gr-qc", "math-ph", "nlin",
    "nucl-th", "nucl-ex", "q-bio", "q-fin",
})
GENERIC_CONCEPT_NOISE = {
    "emulsion", "emulsions", "nanoemulsion", "nanoemulsions", "nanotechnology",
    "nanoparticle", "nanoparticles", "nanostructures", "nanomaterial", "nanosystems",
    "plant extract", "plant extracts", "essential oil", "essential oils",
    "male", "female", "human", "humans", "animal", "animals", "mice", "mouse",
    "middle aged", "aged", "adult", "adults", "young adult", "aged, 80 and over",
    "adolescent", "child", "child, preschool", "infant", "infant, newborn", "pregnancy",
    "rat", "rats", "rats, wistar", "cattle", "chemistry", "drug delivery systems",
    "dosage forms", "biology", "science", "medicine", "oil", "oils", "water",
    "plant", "plants", "product", "natural products", "insect", "insects", "insecta",
    "non-human", "controlled study", "article", "priority journal", "procedures",
    "review", "evaluation", "activity", "effect", "effects",
}


def _is_noise_concept(concept: str) -> bool:
    c = concept.strip().lower()
    if not c or c in GENERIC_CONCEPT_NOISE or c in ARXIV_HYPHEN_CODES:
        return True
    if ARXIV_CATEGORY_RE.match(c):
        return True
    return False


def _are_synonym_or_hypernym(ca: str, cb: str) -> bool:
    a, b = ca.strip().lower(), cb.strip().lower()
    if a == b or a in b or b in a:
        return True
    stem_a = a.rstrip("s")
    stem_b = b.rstrip("s")
    if stem_a == stem_b or stem_a in stem_b or stem_b in stem_a:
        return True
    # Common root overlap (e.g., "nanoemulsion" vs "nanotechnology")
    if len(stem_a) >= 5 and len(stem_b) >= 5 and stem_a[:5] == stem_b[:5] == "nanot":
        return True
    if ("nano" in a and "nano" in b) and (
        ("emuls" in a and "technol" in b) or ("technol" in a and "emuls" in b)
    ):
        return True
    return False


def _recommend_article_type(
    evidence_density: int,
    anchor_oa_ratio: float,
    momentum: float,
    has_hole: bool,
    primary_anchor_count: int,
    corpus_primary_count: int,
    review_saturation_ratio: float,
    requested_article_type: str | None = None,
) -> tuple[str, list[str], str | None]:
    sr_blocked_reason: str | None = None
    if corpus_primary_count < 3 or primary_anchor_count < 3:
        sr_blocked_reason = (
            f"systematic-review blocked: insufficient primary studies "
            f"(idea_primary_anchors={primary_anchor_count}, corpus_primary={corpus_primary_count}; minimum 3)."
        )
    elif review_saturation_ratio > 0.5 and primary_anchor_count < 5:
        sr_blocked_reason = (
            f"systematic-review blocked: review saturation dominates "
            f"(review_saturation_ratio={review_saturation_ratio}, primary_anchor_count={primary_anchor_count})."
        )

    sr_allowed = sr_blocked_reason is None
    if requested_article_type in {"critical-review", "narrative-review"}:
        alts = ["scoping-review", "narrative-review" if requested_article_type == "critical-review" else "critical-review"]
        if sr_allowed:
            alts.append("systematic-review")
        return requested_article_type, alts, sr_blocked_reason
    if requested_article_type in {"original-research-empirical", "original-research-computational", "original-research"}:
        return requested_article_type, ["critical-review", "scoping-review"], sr_blocked_reason
    if sr_allowed and evidence_density >= 6 and anchor_oa_ratio >= 0.6:
        return "systematic-review", ["scoping-review", "critical-review"], None
    if has_hole and evidence_density <= 3 and anchor_oa_ratio < 0.5:
        return "critical-review", ["narrative-review", "scoping-review"], sr_blocked_reason
    if momentum >= 0.6 and has_hole:
        return "original-research", ["scoping-review", "critical-review"], sr_blocked_reason
    if review_saturation_ratio > 0.5:
        return "critical-review", ["original-research", "scoping-review"], sr_blocked_reason
    if evidence_density >= 4:
        alts = ["critical-review", "narrative-review"] if not sr_allowed else ["systematic-review", "narrative-review"]
        return "scoping-review", alts, sr_blocked_reason
    return "narrative-review", ["critical-review", "scoping-review"], sr_blocked_reason


def _projected_targets(density: int, anchor_oa_ratio: float, track: str = "systematic-review") -> dict[str, int]:
    if track in {"original-research-empirical", "original-research-computational", "original-research"}:
        base_total = max(10, min(35, density * 3))
        stratum_a = max(5, round(base_total * max(0.4, min(0.85, anchor_oa_ratio))))
        return {"stratum_a_target": stratum_a, "stratum_b_target": max(2, base_total - stratum_a)}
    if track in {"critical-review", "narrative-review"}:
        base_total = max(15, min(60, density * 4))
        stratum_a = max(8, round(base_total * max(0.4, min(0.85, anchor_oa_ratio))))
        return {"stratum_a_target": stratum_a, "stratum_b_target": max(3, base_total - stratum_a)}
    base_total = max(20, min(400, density * 10))
    stratum_a = max(10, round(base_total * max(0.35, min(0.85, anchor_oa_ratio))))
    stratum_b = max(5, base_total - stratum_a)
    return {"stratum_a_target": stratum_a, "stratum_b_target": stratum_b}


DEFAULT_PROTOCOLS_YAML = (
    Path(__file__).resolve().parent.parent.parent
    / "discipline-lens-adapter"
    / "references"
    / "article-type-protocols.yaml"
)
DEFAULT_DISCIPLINE_YAML = (
    Path(__file__).resolve().parent.parent.parent
    / "discipline-lens-adapter"
    / "references"
    / "discipline-profiles.yaml"
)

LAB_SCALE_RE = re.compile(
    r"\b(in[\s_-]?vitro|in[\s_-]?silico|lab(?:oratory)?|bench(?:-scale)?|petri|"
    r"greenhouse|pot\s+trial|growth\s+chamber|cell\s+line|simulation|simulated)\b",
    re.IGNORECASE,
)
TRANSLATIONAL_SCALE_RE = re.compile(
    r"\b(field\s+trial|open[\s_-]?field|field\s+study|field\s+bioefficacy|clinical|"
    r"randomized\s+controlled|rct|pilot[\s_-]?scale|farm(?:er)?|in[\s_-]?vivo\s+patient|"
    r"real[\s_-]?world|commercial\s+scale|deployment)\b",
    re.IGNORECASE,
)
CONTRADICTION_NULL_RE = re.compile(
    r"\b(null|no\s+significant|non[\s_-]?significant|contradict\w*|conflict\w*|"
    r"fail(?:ed|ure)?|antagonis\w*|toxic(?:ity)?|phytotoxic\w*|ecotoxic\w*|"
    r"corrigendum|erratum|expression[\s_-]of[\s_-]concern|inconsistent|mixed\s+results?|"
    r"adverse\s+effect\w*|negative\s+result\w*)\b",
    re.IGNORECASE,
)

# Curated keyword probes matching mandatory_checks in discipline-profiles.yaml
DISCIPLINE_KEYWORD_MAP: dict[str, list[tuple[str, re.Pattern[str]]]] = {
    "agricultural-nanobiotechnology": [
        ("dls_hydrodynamic_size", re.compile(r"\b(dls|dynamic\s+light|hydrodynamic|droplet\s+size|particle\s+size)\b", re.I)),
        ("pdi_polydispersity", re.compile(r"\b(pdi|polydispersity)\b", re.I)),
        ("zeta_potential", re.compile(r"\b(zeta(?:\s+potential)?|mv)\b", re.I)),
        ("encapsulation_loading", re.compile(r"\b(encapsulation|loading\s+ratio|ee\s*%|drug\s+loading)\b", re.I)),
        ("blank_vehicle_naked_control", re.compile(r"\b(blank[\s_-]?vehicle|naked[\s_-]?cargo|unencapsulated|vehicle\s+control|negative\s+control|positive\s+control)\b", re.I)),
        ("scale_separation", re.compile(r"\b(greenhouse|open[\s_-]?field|field\s+trial|laboratory|lab[\s_-]?scale)\b", re.I)),
        ("dissipation_ecotoxicity", re.compile(r"\b(dt50|dt90|dissipation|residue\s+fate|ecotox\w*|non[\s_-]?target|degradation)\b", re.I)),
    ],
    "computational-ai": [
        ("deterministic_seeds", re.compile(r"\b(seed\w*|reproducib\w*|determinis\w*)\b", re.I)),
        ("leakage_check", re.compile(r"\b(leakage|train/val/test|data\s+split|cross[\s_-]?validation)\b", re.I)),
        ("baseline_ablation", re.compile(r"\b(baseline\w*|ablation)\b", re.I)),
        ("version_hash", re.compile(r"\b(sha[\s_-]?256|version\w*|commit|hardware|gpu)\b", re.I)),
    ],
    "life-medical": [
        ("sample_size_blinding", re.compile(r"\b(sample\s+size|randomiz\w*|blind\w*|inclusion\s+criteria)\b", re.I)),
        ("effect_size_ci", re.compile(r"\b(confidence\s+interval|95%\s*ci|odds\s+ratio|hazard\s+ratio|effect\s+size)\b", re.I)),
        ("placebo_comparator", re.compile(r"\b(placebo|active\s+comparator|standard\s+of\s+care|sham)\b", re.I)),
        ("itt_per_protocol", re.compile(r"\b(intention[\s_-]to[\s_-]treat|\bitt\b|per[\s_-]protocol|modified\s+itt)\b", re.I)),
        ("ethics_pii", re.compile(r"\b(irb|ethics|consent|de[\s_-]?identif\w*|phi|pii)\b", re.I)),
    ],
    "materials-chemical": [
        ("stoichiometry_purity", re.compile(r"\b(stoichiometr\w*|purity|batch|solvent|temperature)\b", re.I)),
        ("multimodal_char", re.compile(r"\b(xrd|nmr|sem|tem|dsc|ftir|tga)\b", re.I)),
    ],
    "physical-engineering": [
        ("uncertainty_bc", re.compile(r"\b(uncertainty|boundary\s+condition\w*|propagat\w*)\b", re.I)),
        ("calibration_residual", re.compile(r"\b(calibrat\w*|residual\w*|conservation)\b", re.I)),
    ],
    "social-behavioral": [
        ("preregistration", re.compile(r"\b(pre[\s_-]?regist\w*|osf|exploratory)\b", re.I)),
        ("power_validity", re.compile(r"\b(statistical\s+power|multiple[\s_-]?comparison|construct\s+validity)\b", re.I)),
    ],
}


def load_discipline_checks(
    discipline: str | None,
    discipline_yaml: Path = DEFAULT_DISCIPLINE_YAML,
) -> tuple[str | None, list[tuple[str, re.Pattern[str]]], list[str]]:
    """Parse mandatory_checks for a discipline from discipline-profiles.yaml (stdlib only)."""
    if not discipline:
        return None, [], []
    norm_disc = discipline.strip().lower()
    raw_checks: list[str] = []
    if discipline_yaml.is_file():
        in_profiles = False
        in_target = False
        in_checks = False
        for raw in discipline_yaml.read_text(encoding="utf-8").splitlines():
            stripped = raw.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if raw.startswith("profiles:"):
                in_profiles = True
                continue
            if not in_profiles:
                continue
            m_prof = re.match(r"^  ([a-z0-9-]+):\s*$", raw)
            if m_prof:
                in_target = m_prof.group(1) == norm_disc
                in_checks = False
                continue
            if not in_target:
                continue
            if re.match(r"^    mandatory_checks:\s*$", raw):
                in_checks = True
                continue
            if in_checks:
                m_item = re.match(r'^      -\s*"?([^"]+)"?\s*$', raw)
                if m_item:
                    raw_checks.append(m_item.group(1).strip())
                    continue
                if not raw.startswith("      "):
                    in_checks = False

    if norm_disc in DISCIPLINE_KEYWORD_MAP:
        return norm_disc, DISCIPLINE_KEYWORD_MAP[norm_disc], raw_checks

    # Generic keyword fallback extracted from mandatory_checks text
    probes: list[tuple[str, re.Pattern[str]]] = []
    for idx, line in enumerate(raw_checks, start=1):
        words = [w for w in re.findall(r"[a-z]{4,}", line.lower()) if w not in {"with", "from", "that", "this", "explicit", "checks", "status", "across", "verified"}]
        if words:
            pat = re.compile(r"\b(" + "|".join(re.escape(w) for w in words[:5]) + r")\b", re.I)
            probes.append((f"check_{idx}_{words[0]}", pat))
    return norm_disc, probes, raw_checks


def load_adaptive_profiles(protocols_yaml: Path = DEFAULT_PROTOCOLS_YAML) -> dict[str, dict[str, Any]]:
    """Parse adaptive_profiles block from article-type-protocols.yaml using stdlib only."""
    fallback: dict[str, dict[str, Any]] = {
        "systematic-review": {"recommended_seed_floor": 30, "retrieval_mode": "exhaustive_multi_db"},
        "scoping-review": {"recommended_seed_floor": 25, "retrieval_mode": "broad_mapping"},
        "critical-review": {"recommended_seed_floor": 15, "retrieval_mode": "purposive_snowball", "aliases": ["narrative-review"]},
        "original-research-empirical": {"recommended_seed_floor": 10, "retrieval_mode": "targeted_comparator"},
        "original-research-computational": {"recommended_seed_floor": 10, "retrieval_mode": "targeted_benchmark"},
    }
    if not protocols_yaml.is_file():
        return fallback

    profiles: dict[str, dict[str, Any]] = {}
    in_block = False
    cur: str | None = None
    in_aliases = False
    for raw in protocols_yaml.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if raw.startswith("adaptive_profiles:"):
            in_block = True
            continue
        if not in_block:
            continue
        if not raw.startswith(" "):
            break
        m_name = re.match(r"^  ([a-z0-9-]+):\s*$", raw)
        if m_name:
            cur = m_name.group(1)
            profiles[cur] = {"aliases": []}
            in_aliases = False
            continue
        if cur is None:
            continue
        if re.match(r"^    aliases:\s*$", raw):
            in_aliases = True
            continue
        if in_aliases:
            m_alias = re.match(r'^      -\s*"?([a-z0-9-]+)"?\s*$', raw)
            if m_alias:
                profiles[cur]["aliases"].append(m_alias.group(1))
                continue
            in_aliases = False
        m_int = re.match(r"^    recommended_seed_floor:\s*(\d+)\s*$", raw)
        if m_int:
            profiles[cur]["recommended_seed_floor"] = int(m_int.group(1))
            continue
        m_str = re.match(r'^    retrieval_mode:\s*"?([^"]+)"?\s*$', raw)
        if m_str:
            profiles[cur]["retrieval_mode"] = m_str.group(1).strip()

    # Expand aliases (e.g., narrative-review -> critical-review)
    for key, meta in list(profiles.items()):
        for alias in meta.get("aliases", []):
            profiles[alias] = dict(meta, canonical_track=key)
    if "original-research-empirical" in profiles and "original-research" not in profiles:
        profiles["original-research"] = dict(profiles["original-research-empirical"], canonical_track="original-research-empirical")
    return profiles or fallback


def _resolve_track_and_floor(
    article_type: str | None,
    min_seeds_override: int | None,
) -> tuple[str | None, int, str]:
    profiles = load_adaptive_profiles()
    if article_type:
        meta = profiles.get(article_type, {})
        floor = min_seeds_override if min_seeds_override is not None else int(meta.get("recommended_seed_floor", 30))
        mode = str(meta.get("retrieval_mode", "exhaustive_multi_db"))
        return article_type, floor, mode
    floor = min_seeds_override if min_seeds_override is not None else 50
    return None, floor, "exhaustive_multi_db"


def _record_combined_text(rec: dict[str, Any]) -> str:
    parts = [
        str(rec.get("title") or ""),
        str(rec.get("abstract") or ""),
        " ".join(_extract_concepts(rec)),
    ]
    c_flags = rec.get("correction_flags")
    if isinstance(c_flags, list):
        parts.extend(str(f) for f in c_flags)
    for k in ("corrigendum", "erratum", "expression_of_concern", "editorial_status"):
        val = rec.get(k)
        if val:
            parts.append(str(val) if not isinstance(val, bool) else k)
    return " ".join(parts)


def analyze_gaps(
    raw_records: list[dict[str, Any]],
    seed_idea: str = "",
    min_seeds: int | None = None,
    allow_small_seed: bool = False,
    article_type: str | None = None,
    discipline: str | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    if not raw_records:
        raise ValueError("Corpus contains zero records.")

    from datetime import datetime, timezone
    run_id = run_id or f"gap-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"

    resolved_type, effective_min_seeds, retrieval_mode = _resolve_track_and_floor(
        article_type, min_seeds
    )
    resolved_discipline, discipline_probes, discipline_raw_checks = load_discipline_checks(discipline)

    retracted_dois: list[str] = []
    active: list[dict[str, Any]] = []
    for rec in raw_records:
        doi = normalize_doi(str(rec.get("doi") or ""))
        if _is_retracted(rec):
            if doi:
                retracted_dois.append(doi)
            continue
        text_blob = _record_combined_text(rec)
        c_flags = rec.get("correction_flags") if isinstance(rec.get("correction_flags"), list) else []
        has_correction = bool(
            c_flags
            or rec.get("corrigendum")
            or rec.get("erratum")
            or rec.get("expression_of_concern")
        )
        active.append(
            {
                "doi": doi or f"no-doi-{len(active)+1}",
                "title": str(rec.get("title") or "").strip(),
                "abstract": str(rec.get("abstract") or "").strip(),
                "year": _safe_int(rec.get("year"), 0),
                "concepts": _extract_concepts(rec),
                "cited_by_count": _safe_int(rec.get("cited_by_count"), 0),
                "references": [
                    normalize_doi(str(r))
                    for r in (rec.get("references") or [])
                    if isinstance(r, str) and r.strip()
                ],
                "is_oa": _is_oa(rec),
                "is_review": _is_review(rec),
                "has_correction": has_correction,
                "correction_flags": c_flags,
                "is_lab_scale": bool(LAB_SCALE_RE.search(text_blob)),
                "is_translational_scale": bool(TRANSLATIONAL_SCALE_RE.search(text_blob)),
                "has_contradiction_null": has_correction or bool(CONTRADICTION_NULL_RE.search(text_blob)),
                "text": text_blob,
            }
        )

    if not active:
        raise ValueError("Zero non-retracted records available for active gap scoring.")

    small_seed_warning: str | None = None
    if len(active) < effective_min_seeds:
        track_label = f" for article_type='{resolved_type}'" if resolved_type else ""
        msg = (
            f"Seed pool too thin{track_label} "
            f"(active={len(active)} < min_seeds={effective_min_seeds})."
        )
        if not allow_small_seed:
            raise ValueError(msg + " Pass --allow-small-seed only for unit tests.")
        small_seed_warning = msg
        print(f"WARNING: {msg}", file=sys.stderr)

    doi_map = {r["doi"]: r for r in active}

    # Corpus-wide OA & primary/review saturation stats
    oa_count = sum(1 for r in active if r["is_oa"])
    paywalled_count = len(active) - oa_count
    oa_ratio = round(oa_count / len(active), 3)
    review_count = sum(1 for r in active if r["is_review"])
    primary_study_count = len(active) - review_count
    review_saturation_ratio = round(review_count / len(active), 3)

    # (a) Seed / hub papers (citations + in-corpus reference degree)
    in_degree: Counter[str] = Counter()
    active_dois = set(doi_map.keys())
    for r in active:
        for ref in r["references"]:
            if ref in active_dois:
                in_degree[ref] += 1

    hubs_sorted = sorted(
        active,
        key=lambda r: (r["cited_by_count"] + in_degree[r["doi"]] * 10, r["cited_by_count"], r["year"]),
        reverse=True,
    )
    seed_hub_papers = [
        {
            "doi": r["doi"],
            "title": r["title"],
            "year": r["year"],
            "cited_by_count": r["cited_by_count"],
            "in_corpus_degree": in_degree[r["doi"]],
            "oa_status": "open" if r["is_oa"] else "paywalled",
            "study_class": "review" if r["is_review"] else "primary",
        }
        for r in hubs_sorted[: min(5, len(hubs_sorted))]
    ]

    # (b) Concept frequencies, saturation, co-occurrence matrix, and cross-silo bridging
    concept_freq: Counter[str] = Counter()
    concept_oa: Counter[str] = Counter()
    concept_reviews: Counter[str] = Counter()
    concept_primary: Counter[str] = Counter()
    concept_years: dict[str, list[int]] = defaultdict(list)
    concept_review_years: dict[str, list[int]] = defaultdict(list)
    concept_primary_years: dict[str, list[int]] = defaultdict(list)
    concept_dois: dict[str, list[str]] = defaultdict(list)
    cooc: Counter[tuple[str, str]] = Counter()

    for r in active:
        cs = sorted(r["concepts"])
        for c in cs:
            concept_freq[c] += 1
            if r["is_oa"]:
                concept_oa[c] += 1
            if r["is_review"]:
                concept_reviews[c] += 1
                if r["year"] > 0:
                    concept_review_years[c].append(r["year"])
            else:
                concept_primary[c] += 1
                if r["year"] > 0:
                    concept_primary_years[c].append(r["year"])
            if r["year"] > 0:
                concept_years[c].append(r["year"])
            concept_dois[c].append(r["doi"])
        for c1, c2 in combinations(cs, 2):
            cooc[(c1, c2)] += 1

    cooccurrence_matrix = [
        {"concept_a": pair[0], "concept_b": pair[1], "count": cnt}
        for pair, cnt in sorted(cooc.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    # Cross-silo transferability bridge checker (shared record OR cross-cluster citation link)
    def _bridge_anchors(ca: str, cb: str) -> list[str]:
        set_a = set(concept_dois[ca])
        set_b = set(concept_dois[cb])
        shared = set_a & set_b
        ref_bridges: set[str] = set()
        for da in set_a:
            rec_a = doi_map.get(da)
            if not rec_a:
                continue
            if any(ref in set_b for ref in rec_a["references"]):
                ref_bridges.add(da)
        for db in set_b:
            rec_b = doi_map.get(db)
            if not rec_b:
                continue
            if any(ref in set_a for ref in rec_b["references"]):
                ref_bridges.add(db)
        return sorted(shared | ref_bridges)

    filtered_pool = [c for c, _ in concept_freq.most_common() if not _is_noise_concept(c)]
    top_concepts = filtered_pool[:16] if len(filtered_pool) >= 4 else filtered_pool[:12]
    structural_holes: list[dict[str, Any]] = []
    blocked_non_sequitur_pairs: list[dict[str, Any]] = []
    for c1, c2 in combinations(sorted(top_concepts), 2):
        if _are_synonym_or_hypernym(c1, c2):
            continue
        pair_count = cooc.get((c1, c2), 0)
        freq_sum = concept_freq[c1] + concept_freq[c2]
        if pair_count <= 1 and freq_sum >= 2:
            bridges = _bridge_anchors(c1, c2)
            pair_dois = sorted(set(concept_dois[c1]) | set(concept_dois[c2]))
            pair_recs = [doi_map[d] for d in pair_dois if d in doi_map]
            pair_oa = sum(1 for r in pair_recs if r["is_oa"])
            pair_oa_ratio = round(pair_oa / max(1, len(pair_recs)), 3)
            pair_primary = sum(1 for r in pair_recs if not r["is_review"])
            pair_reviews = sum(1 for r in pair_recs if r["is_review"])
            pair_sat = round(pair_reviews / max(1, len(pair_recs)), 3)
            entry = {
                "concept_a": c1,
                "concept_b": c2,
                "freq_a": concept_freq[c1],
                "freq_b": concept_freq[c2],
                "cooccurrence_count": pair_count,
                "bridge_anchor_count": len(bridges),
                "bridge_anchor_dois": bridges[:6],
                "hole_score": round(freq_sum / (1 + pair_count), 3),
                "oa_ratio": pair_oa_ratio,
                "primary_count": pair_primary,
                "review_count": pair_reviews,
                "review_saturation_ratio": pair_sat,
                "anchor_dois": (bridges + [d for d in pair_dois if d not in bridges])[:6],
            }
            if len(bridges) == 0:
                entry["blocked_reason"] = "non_sequitur_zero_bridge_anchors"
                blocked_non_sequitur_pairs.append(entry)
            else:
                structural_holes.append(entry)
    structural_holes.sort(key=lambda h: (-h["hole_score"], -h["bridge_anchor_count"], h["cooccurrence_count"], h["concept_a"]))
    blocked_non_sequitur_pairs.sort(key=lambda h: (-h["hole_score"], h["concept_a"]))

    # (c) Temporal momentum, saturation & 5-Signal Gap Engine
    all_years = [r["year"] for r in active if r["year"] > 0]
    max_year = max(all_years) if all_years else 0
    recent_cutoff = max_year - 1 if max_year > 0 else 0  # recent 24-month window

    def _eval_control_deficit(recs: list[dict[str, Any]]) -> dict[str, Any]:
        if not discipline_probes:
            return {
                "discipline": resolved_discipline,
                "evaluated": False,
                "checks_total": 0,
                "checks_present": 0,
                "check_coverage": {},
                "check_coverage_pct": {},
                "missing_checks": [],
                "missing_or_deficient_checks": [],
                "deficit_ratio": 0.0,
            }
        cov: dict[str, int] = {}
        cov_pct: dict[str, float] = {}
        missing: list[str] = []
        missing_or_deficient: list[str] = []
        denom = max(1, len(recs))
        for check_name, pat in discipline_probes:
            hit_count = sum(1 for r in recs if pat.search(r["text"]))
            pct = round(hit_count / denom, 3)
            cov[check_name] = hit_count
            cov_pct[check_name] = round(pct * 100.0, 1)
            if hit_count == 0:
                missing.append(check_name)
            if pct < 0.25:
                missing_or_deficient.append(check_name)
        total = len(discipline_probes)
        present = total - len(missing_or_deficient)
        return {
            "discipline": resolved_discipline,
            "evaluated": True,
            "threshold_pct": 25.0,
            "checks_total": total,
            "checks_present": present,
            "check_coverage": cov,
            "check_coverage_pct": cov_pct,
            "missing_checks": missing,
            "missing_or_deficient_checks": missing_or_deficient,
            "deficit_ratio": round(len(missing_or_deficient) / max(1, total), 3),
        }

    def _eval_cluster_signals(recs: list[dict[str, Any]], rev_years: list[int], pri_years: list[int]) -> dict[str, Any]:
        lab_n = sum(1 for r in recs if r["is_lab_scale"])
        trans_n = sum(1 for r in recs if r["is_translational_scale"])
        cliff_ratio = round(lab_n / max(1, trans_n), 3) if lab_n > 0 else 0.0
        cliff_detected = lab_n >= 1 and (trans_n == 0 or (lab_n / max(1, trans_n)) >= 2.0)

        contra_n = sum(1 for r in recs if r["has_contradiction_null"])
        contra_ratio = round(contra_n / max(1, len(recs)), 3)

        newest_rev_yr = max(rev_years) if rev_years else None
        recent_24m_pri = sum(1 for y in pri_years if y >= recent_cutoff) if pri_years else 0
        pri_after_rev = (
            sum(1 for y in pri_years if y > newest_rev_yr)
            if (newest_rev_yr is not None and pri_years)
            else recent_24m_pri
        )
        is_stale = (
            (newest_rev_yr is None and recent_24m_pri >= 1)
            or (newest_rev_yr is not None and (max_year - newest_rev_yr >= 2) and recent_24m_pri >= 1)
            or (newest_rev_yr is not None and pri_after_rev >= 2)
        )
        ctrl = _eval_control_deficit(recs)
        return {
            "scale_translation_cliff": {
                "lab_count": lab_n,
                "translational_count": trans_n,
                "cliff_ratio": cliff_ratio,
                "cliff_detected": cliff_detected,
            },
            "contradiction_null_density": {
                "signal_count": contra_n,
                "total_records": len(recs),
                "density_ratio": contra_ratio,
            },
            "review_staleness_velocity": {
                "newest_review_year": newest_rev_yr,
                "recent_cutoff_year": recent_cutoff,
                "recent_24m_primary_count": recent_24m_pri,
                "primary_after_newest_review": pri_after_rev,
                "is_stale": is_stale,
            },
            "control_characterization_deficit": ctrl,
        }

    temporal_momentum: dict[str, dict[str, Any]] = {}
    per_concept_signals: dict[str, dict[str, Any]] = {}
    for c, freq in concept_freq.most_common():
        yrs = concept_years[c]
        recent_n = sum(1 for y in yrs if y >= recent_cutoff) if yrs else 0
        momentum_score = round(recent_n / len(yrs), 3) if yrs else 0.0
        c_oa_ratio = round(concept_oa[c] / max(1, freq), 3)
        c_sat = round(concept_reviews[c] / max(1, freq), 3)
        temporal_momentum[c] = {
            "frequency": freq,
            "primary_study_count": concept_primary[c],
            "review_count": concept_reviews[c],
            "review_saturation_ratio": c_sat,
            "recent_count": recent_n,
            "recent_cutoff_year": recent_cutoff,
            "momentum_share": momentum_score,
            "oa_ratio": c_oa_ratio,
        }
        c_recs = [doi_map[d] for d in concept_dois[c] if d in doi_map]
        per_concept_signals[c] = _eval_cluster_signals(
            c_recs, concept_review_years[c], concept_primary_years[c]
        )

    all_rev_years = [r["year"] for r in active if r["is_review"] and r["year"] > 0]
    all_pri_years = [r["year"] for r in active if not r["is_review"] and r["year"] > 0]
    corpus_signals = _eval_cluster_signals(active, all_rev_years, all_pri_years)
    corpus_signals["cross_silo_transferability"] = {
        "bridged_holes": len(structural_holes),
        "blocked_non_sequitur_pairs": len(blocked_non_sequitur_pairs),
        "min_bridge_anchors_required": 1,
    }
    five_signal_gaps = {
        "scale_translation_cliff": corpus_signals["scale_translation_cliff"],
        "contradiction_null_density": corpus_signals["contradiction_null_density"],
        "review_staleness_velocity": corpus_signals["review_staleness_velocity"],
        "control_characterization_deficit": corpus_signals["control_characterization_deficit"],
        "cross_silo_transferability": corpus_signals["cross_silo_transferability"],
        "discipline_mandatory_checks": discipline_raw_checks,
        "per_concept_cluster": per_concept_signals,
        "blocked_non_sequitur_pairs": blocked_non_sequitur_pairs,
    }

    def _compute_kill_switch(
        anchor_recs: list[dict[str, Any]],
        anchor_oa_ratio: float,
        primary_anchor_count: int,
        local_sat: float,
        sr_blocked_reason: str | None,
        bridge_count: int | None = None,
    ) -> dict[str, Any]:
        vectors: list[str] = []
        if sr_blocked_reason:
            vectors.append("thin_primary_or_review_saturation")
        if anchor_oa_ratio < 0.5:
            vectors.append(f"paywall_concentration ({round(anchor_oa_ratio*100,1)}% OA)")
        if local_sat > 0.5:
            vectors.append(f"high_review_saturation ({local_sat})")
        if primary_anchor_count < 3:
            vectors.append(f"thin_primary_base (n={primary_anchor_count})")
        if bridge_count is not None and bridge_count == 0:
            vectors.append("zero_bridge_non_sequitur")
        ctrl = _eval_control_deficit(anchor_recs)
        if ctrl["evaluated"] and ctrl["deficit_ratio"] >= 0.5:
            vectors.append(f"missing_discipline_controls ({len(ctrl['missing_or_deficient_checks'])}/{ctrl['checks_total']})")
        if len(vectors) >= 2:
            level = "high"
        elif len(vectors) == 1:
            level = "medium"
        else:
            level = "low"
        return {
            "risk_level": level,
            "primary_vector": vectors[0] if vectors else "none_detected",
            "vectors": vectors,
        }

    # (d) Generate 5 ranked paper blueprints (excluding 0-bridge non-sequiturs)
    simulated_ideas: list[dict[str, Any]] = []
    seed_prefix = f" (seed: {seed_idea.strip()})" if seed_idea.strip() else ""

    def _build_idea(
        idx: int,
        title_angle: str,
        missing_gap: str,
        anchor_dois: list[str],
        density: int,
        mom: float,
        has_hole: bool,
        local_sat: float,
        extra_shortages: list[str] | None = None,
        bridge_count: int | None = None,
    ) -> dict[str, Any]:
        unique_anchors = list(dict.fromkeys(anchor_dois))
        anchor_recs = [doi_map[d] for d in unique_anchors if d in doi_map]
        primary_anchor_count = sum(1 for r in anchor_recs if not r["is_review"])
        anchor_oa_count = sum(1 for r in anchor_recs if r["is_oa"])
        anchor_oa_ratio = round(anchor_oa_count / max(1, len(anchor_recs)), 3)

        rec_type, alt_types, sr_blocked_reason = _recommend_article_type(
            evidence_density=density,
            anchor_oa_ratio=anchor_oa_ratio,
            momentum=mom,
            has_hole=has_hole,
            primary_anchor_count=primary_anchor_count,
            corpus_primary_count=primary_study_count,
            review_saturation_ratio=max(local_sat, review_saturation_ratio if primary_anchor_count < 5 else local_sat),
            requested_article_type=resolved_type,
        )
        shortages = list(extra_shortages or [])
        if sr_blocked_reason:
            shortages.append(sr_blocked_reason)
        if anchor_oa_ratio < 0.5:
            shortages.append(
                f"Paywall-trapped anchor set ({round(anchor_oa_ratio*100, 1)}% OA) — ranking penalized; queue PDFs."
            )
        elif anchor_oa_ratio < 0.6:
            shortages.append(f"Moderate OA coverage ({round(anchor_oa_ratio*100, 1)}% open).")
        if density < 4:
            shortages.append(f"Low evidence density (n={density} records) — avoid quantitative meta-pooling.")

        kill_switch = _compute_kill_switch(
            anchor_recs=anchor_recs,
            anchor_oa_ratio=anchor_oa_ratio,
            primary_anchor_count=primary_anchor_count,
            local_sat=local_sat,
            sr_blocked_reason=sr_blocked_reason,
            bridge_count=bridge_count,
        )

        paywall_penalty = 35.0 if anchor_oa_ratio < 0.5 else 0.0
        rank_score = round(
            anchor_oa_ratio * 40.0 + density * 6.0 + mom * 15.0 + primary_anchor_count * 4.0 - paywall_penalty,
            2,
        )
        return {
            "idea_id": f"idea-{idx:02d}",
            "title_angle": title_angle,
            "missing_gap": missing_gap,
            "recommended_article_type": rec_type,
            "alternative_article_types": alt_types,
            "primary_anchor_count": primary_anchor_count,
            "anchor_oa_ratio": anchor_oa_ratio,
            "review_saturation_ratio": local_sat,
            "oa_feasibility_score": round(anchor_oa_ratio * 100, 1),
            "evidence_density": density,
            "momentum_share": mom,
            "paywall_penalty_applied": paywall_penalty > 0,
            "rank_score": rank_score,
            "sr_blocked_reason": sr_blocked_reason,
            "kill_switch_risk": kill_switch,
            "projected_corpus_targets": _projected_targets(density, anchor_oa_ratio, track=resolved_type or "systematic-review"),
            "blueprint_track_mode": retrieval_mode,
            "critical_shortages": shortages or ["No critical shortage detected."],
            "anchor_dois": unique_anchors[:6],
        }

    def _frame_title(base_hole: str, ca: str, cb: str, hole_obj: dict[str, Any]) -> tuple[str, str]:
        if resolved_type in {"critical-review", "narrative-review"}:
            return (
                f"Debate & mechanistic tension: {ca} vs. {cb}{seed_prefix}",
                f"Competing claims and boundary conditions between '{ca}' (n={hole_obj['freq_a']}) and '{cb}' (n={hole_obj['freq_b']}); bridges={hole_obj['bridge_anchor_count']}.",
            )
        if resolved_type == "original-research-computational":
            return (
                f"Benchmark & validation gap: {ca} and {cb}{seed_prefix}",
                f"Computational benchmark/ablation gap linking '{ca}' (n={hole_obj['freq_a']}) with '{cb}' (n={hole_obj['freq_b']}); bridges={hole_obj['bridge_anchor_count']}.",
            )
        if resolved_type in {"original-research-empirical", "original-research"}:
            return (
                f"Empirical comparator & control gap: {ca} with {cb}{seed_prefix}",
                f"Experimental comparator gap testing '{ca}' (n={hole_obj['freq_a']}) alongside '{cb}' (n={hole_obj['freq_b']}); bridges={hole_obj['bridge_anchor_count']}.",
            )
        if resolved_type == "scoping-review":
            return (
                f"Evidence-map scope: {ca} and {cb}{seed_prefix}",
                f"Broad mapping gap across '{ca}' (n={hole_obj['freq_a']}) and '{cb}' (n={hole_obj['freq_b']}); bridges={hole_obj['bridge_anchor_count']}.",
            )
        return (
            base_hole,
            f"Bridged structural hole between '{ca}' (n={hole_obj['freq_a']}) and '{cb}' (n={hole_obj['freq_b']}); bridges={hole_obj['bridge_anchor_count']}.",
        )

    for hole in structural_holes[:4]:
        ca, cb = hole["concept_a"], hole["concept_b"]
        mom = round(
            (temporal_momentum[ca]["momentum_share"] + temporal_momentum[cb]["momentum_share"]) / 2.0,
            3,
        )
        t_angle, m_gap = _frame_title(f"Bridging {ca} and {cb}{seed_prefix}", ca, cb, hole)
        extra = [f"Indirect citation-bridge link only (bridges={hole['bridge_anchor_count']}, co-occurrence=0) — label cross-bridge assumptions."] if hole["cooccurrence_count"] == 0 else []
        simulated_ideas.append(
            _build_idea(
                idx=len(simulated_ideas) + 1,
                title_angle=t_angle,
                missing_gap=m_gap,
                anchor_dois=hole["anchor_dois"],
                density=hole["freq_a"] + hole["freq_b"],
                mom=mom,
                has_hole=True,
                local_sat=hole["review_saturation_ratio"],
                extra_shortages=extra,
                bridge_count=hole["bridge_anchor_count"],
            )
        )

    remaining_concepts = [c for c, _ in concept_freq.most_common() if not _is_noise_concept(c)]
    while len(simulated_ideas) < 4 and remaining_concepts:
        c = remaining_concepts[len(simulated_ideas) % len(remaining_concepts)]
        meta = temporal_momentum[c]
        simulated_ideas.append(
            _build_idea(
                idx=len(simulated_ideas) + 1,
                title_angle=f"State-of-evidence audit on {c}{seed_prefix}",
                missing_gap=f"Consolidate fragmented evidence around '{c}' (momentum={meta['momentum_share']}).",
                anchor_dois=concept_dois[c][:6],
                density=meta["frequency"],
                mom=meta["momentum_share"],
                has_hole=False,
                local_sat=meta["review_saturation_ratio"],
            )
        )

    if len(simulated_ideas) < 5 and seed_hub_papers:
        hub = seed_hub_papers[0]
        extra = [f"{len(retracted_dois)} retracted record(s) excluded from scoring."] if retracted_dois else []
        simulated_ideas.append(
            _build_idea(
                idx=len(simulated_ideas) + 1,
                title_angle=f"Hub-anchored update building on {hub['doi']}{seed_prefix}",
                missing_gap="Evaluate whether downstream primary studies replicate or contradict the highest-cited hub.",
                anchor_dois=[h["doi"] for h in seed_hub_papers[:5]],
                density=len(active),
                mom=0.5,
                has_hole=False,
                local_sat=review_saturation_ratio,
                extra_shortages=extra,
            )
        )

    while len(simulated_ideas) < 5:
        fallback_dois = [r["doi"] for r in hubs_sorted[:5]]
        simulated_ideas.append(
            _build_idea(
                idx=len(simulated_ideas) + 1,
                title_angle=f"Primary-evidence gap synthesis blueprint #{len(simulated_ideas)+1}{seed_prefix}",
                missing_gap="Address under-reported primary experiments and cross-study methodological gaps.",
                anchor_dois=fallback_dois,
                density=len(active),
                mom=0.4,
                has_hole=False,
                local_sat=review_saturation_ratio,
            )
        )

    simulated_ideas.sort(key=lambda i: (-i["rank_score"], i["idea_id"]))
    for rank, idea in enumerate(simulated_ideas, start=1):
        idea["rank"] = rank

    low_oa_concepts = [
        {"concept": c, "oa_ratio": m["oa_ratio"], "frequency": m["frequency"]}
        for c, m in temporal_momentum.items()
        if m["oa_ratio"] < 0.5 and m["frequency"] >= 3 and not _is_noise_concept(c)
    ][:20]

    return {
        "schema_version": "0.4.0",
        "run_id": run_id,
        "article_type": resolved_type,
        "discipline": resolved_discipline,
        "retrieval_mode": retrieval_mode,
        "seed_idea": seed_idea.strip() or None,
        "min_seeds": effective_min_seeds,
        "small_seed_warning": small_seed_warning,
        "counts": {
            "total_input_records": len(raw_records),
            "active_non_retracted": len(active),
            "retracted_excluded": len(retracted_dois),
            "primary_study_count": primary_study_count,
            "review_count": review_count,
            "review_saturation_ratio": review_saturation_ratio,
            "oa_records": oa_count,
            "paywalled_records": paywalled_count,
            "oa_ratio": oa_ratio,
            "structural_holes": len(structural_holes),
            "blocked_non_sequitur_pairs": len(blocked_non_sequitur_pairs),
            "simulated_ideas": len(simulated_ideas),
        },
        "retracted_excluded_dois": retracted_dois,
        "seed_hub_papers": seed_hub_papers,
        "concept_cooccurrence": cooccurrence_matrix,
        "structural_holes": structural_holes,
        "blocked_non_sequitur_pairs": blocked_non_sequitur_pairs,
        "temporal_momentum": temporal_momentum,
        "five_signal_gaps": five_signal_gaps,
        "critical_shortage_audit": {
            "oa_ratio": oa_ratio,
            "paywalled_count": paywalled_count,
            "primary_study_count": primary_study_count,
            "review_count": review_count,
            "review_saturation_ratio": review_saturation_ratio,
            "low_oa_concepts": low_oa_concepts,
            "retracted_excluded_count": len(retracted_dois),
        },
        "candidate_gold_seeds": [
            {
                "doi": normalize_doi(str(r.get("doi") or "")),
                "citation_tag": (
                    f"({str((r.get('authors') or ['Unknown'])[0]).split(',')[0].split()[-1]} et al., {r.get('year') or ''})"
                    if isinstance(r.get("authors"), list) and r.get("authors")
                    else f"(Ref, {r.get('year') or ''})"
                ),
                "year": r.get("year") or "",
                "study_type": str(r.get("study_type") or r.get("type") or "").strip(),
                "title": str(r.get("title") or "").strip(),
            }
            for r in sorted(
                (x for x in active if normalize_doi(str(x.get("doi") or ""))),
                key=lambda x: (1 if _is_review(x) else 0, -_safe_int(x.get("cited_by_count"), 0)),
            )[:15]
        ],
        "simulated_ideas": simulated_ideas,
    }


def render_author_brief_md(gap_map: dict[str, Any]) -> str:
    counts = gap_map["counts"]
    audit = gap_map["critical_shortage_audit"]
    fg = gap_map.get("five_signal_gaps") or {}
    run_id = str(gap_map.get("run_id") or "gap-run")
    lines = [
        "---",
        f'run_id: "{run_id}"',
        'stage: "problem-options"',
        'provenance_floor: "T4"',
        'author_selected_scope: "pending"',
        "---",
        "",
        "# Simulated Ideas & Author Selection Lock",
        "",
    ]
    if gap_map.get("article_type"):
        lines.append(
            f"- **Article-Type Track**: `{gap_map['article_type']}` "
            f"(mode=`{gap_map['retrieval_mode']}`, seed_floor=`{gap_map['min_seeds']}`)"
        )
    if gap_map.get("discipline"):
        lines.append(f"- **Discipline Profile**: `{gap_map['discipline']}`")
    if gap_map.get("seed_idea"):
        lines.append(f"- **Seed Idea**: {gap_map['seed_idea']}")
    lines.append(
        f"- **Active Corpus**: `{counts['active_non_retracted']}` non-retracted records "
        f"(`{counts['primary_study_count']}` primary / `{counts['review_count']}` reviews, "
        f"saturation=`{counts['review_saturation_ratio']}`, `{counts['retracted_excluded']}` retracted excluded)"
    )
    if gap_map.get("small_seed_warning"):
        lines.append(f"- **Seed Floor Warning**: {gap_map['small_seed_warning']}")
    lines.append("")
    lines.append("| Rank | Idea ID | Title Angle | Recommended Type | Primary Anchors | Anchor OA % | Stratum A/B Targets | Kill-Switch Risk |")
    lines.append("| ---: | --- | --- | --- | ---: | ---: | --- | --- |")
    for idea in gap_map["simulated_ideas"]:
        t = idea["projected_corpus_targets"]
        ks = idea.get("kill_switch_risk") or {}
        ks_label = f"{ks.get('risk_level', 'low')} ({ks.get('primary_vector', 'none_detected')})"
        lines.append(
            f"| {idea['rank']} | `{idea['idea_id']}` | {idea['title_angle']} | "
            f"`{idea['recommended_article_type']}` | {idea['primary_anchor_count']} | "
            f"{idea['oa_feasibility_score']} | {t['stratum_a_target']}/{t['stratum_b_target']} | {ks_label} |"
        )
    if fg:
        stc = fg.get("scale_translation_cliff") or {}
        cnd = fg.get("contradiction_null_density") or {}
        rsv = fg.get("review_staleness_velocity") or {}
        ccd = fg.get("control_characterization_deficit") or {}
        cst = fg.get("cross_silo_transferability") or {}
        lines.extend(
            [
                "",
                "## 5-Signal Scientific Gap Summary",
                f"- **Scale Translation Cliff**: lab=`{stc.get('lab_count', 0)}`, translational=`{stc.get('translational_count', 0)}`, cliff_detected=`{stc.get('cliff_detected', False)}`",
                f"- **Contradiction / Null Density**: `{cnd.get('signal_count', 0)}/{cnd.get('total_records', 0)}` (`{cnd.get('density_ratio', 0.0)}`)",
                f"- **Review Staleness Velocity**: newest_review=`{rsv.get('newest_review_year')}`, recent_24m_primary=`{rsv.get('recent_24m_primary_count', 0)}`, is_stale=`{rsv.get('is_stale', False)}`",
                f"- **Control & Characterization Deficit (<25% coverage)**: evaluated=`{ccd.get('evaluated', False)}`, deficient=`{ccd.get('missing_or_deficient_checks', [])}`, deficit_ratio=`{ccd.get('deficit_ratio', 0.0)}`",
                f"- **Cross-Silo Transferability**: bridged_holes=`{cst.get('bridged_holes', 0)}`, blocked_non_sequitur_pairs=`{cst.get('blocked_non_sequitur_pairs', 0)}`",
            ]
        )
    lines.extend(
        [
            "",
            "## Critical Shortage & Access Audit",
            f"- **Open-Access Ratio**: `{round(audit['oa_ratio'] * 100, 1)}%` "
            f"(`{counts['oa_records']}` OA / `{counts['paywalled_records']}` paywalled)",
            f"- **Review Saturation Ratio**: `{audit['review_saturation_ratio']}` "
            f"(`{audit['primary_study_count']}` primary / `{audit['review_count']}` reviews)",
            f"- **Retracted Excluded**: `{audit['retracted_excluded_count']}` DOI(s) removed from gap scoring",
        ]
    )
    if audit["low_oa_concepts"]:
        lines.append("- **Low-OA Concepts (<50% open, freq>=3, top 20)**:")
        for item in audit["low_oa_concepts"]:
            lines.append(
                f"  - `{item['concept']}`: `{round(item['oa_ratio']*100, 1)}%` OA (`n={item['frequency']}`)"
            )
    else:
        lines.append("- **Low-OA Concepts (<50% open, freq>=3)**: None detected.")
    cand_seeds = gap_map.get("candidate_gold_seeds") or []
    if cand_seeds:
        lines.extend(
            [
                "",
                "## Candidate Gold-Seed DOIs (Real Corpus Records)",
                "| DOI | Citation Tag | Year | Study Type | Title |",
                "| --- | --- | ---: | --- | --- |",
            ]
        )
        for cs in cand_seeds[:15]:
            t_clean = str(cs.get("title") or "").replace("|", "/").strip()[:110]
            lines.append(
                f"| `{cs['doi']}` | {cs.get('citation_tag', '')} | {cs.get('year', '')} | `{cs.get('study_type', '')}` | {t_clean} |"
            )
    lines.extend(
        [
            "",
            "## Author Lock Instruction",
            "Set `selected_idea_id` and `author_approved: true` in `discovery/protocol_spec.json` before advancing to Stage 4+.",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="litmap_gap_analyzer.py",
        description=(
            "5-signal scientific gap engine, review-saturation, OA shortage, "
            "desk-reject kill-switch, and 5-blueprint author-choice idea simulator."
        ),
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to corpus JSON/JSONL (direct fetch_open_metadata.py output or 02_corpus_unified.jsonl).")
    parser.add_argument(
        "--article-type",
        choices=[
            "systematic-review",
            "scoping-review",
            "critical-review",
            "narrative-review",
            "original-research-empirical",
            "original-research-computational",
            "original-research",
        ],
        default=None,
        help="Optional article-type track resolving dynamic seed floor from article-type-protocols.yaml.",
    )
    parser.add_argument(
        "--discipline",
        default=None,
        help="Optional discipline profile slug from discipline-profiles.yaml for mandatory control/characterization deficit checks.",
    )
    parser.add_argument("--seed-idea", default="", help="Optional initial user seed idea.")
    parser.add_argument("--run-id", default="", help="Optional explicit run_id for the generated Markdown handoff frontmatter.")
    parser.add_argument(
        "--min-seeds",
        type=int,
        default=None,
        help="Optional explicit override for active seed pool floor (defaults to article-type profile floor, or 50 if neither flag is set).",
    )
    parser.add_argument(
        "--allow-small-seed",
        action="store_true",
        help="Override --min-seeds floor (intended only for unit tests; emits stderr warning).",
    )
    parser.add_argument("--out-json", type=Path, default=None, help="Optional output path for discovery/03_landscape_ideation.json.")
    parser.add_argument(
        "--out-md",
        type=Path,
        default=None,
        help="Optional output path for author-selection Markdown brief.",
    )
    parser.add_argument(
        "--stdout-json",
        action="store_true",
        help="Emit full gap_map JSON to stdout even when --out-json is written.",
    )
    args = parser.parse_args(argv)

    try:
        records = load_corpus(args.input)
        gap_map = analyze_gaps(
            records,
            seed_idea=args.seed_idea,
            min_seeds=args.min_seeds,
            allow_small_seed=args.allow_small_seed,
            article_type=args.article_type,
            discipline=args.discipline,
            run_id=args.run_id.strip() or None,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    out_json_text = json.dumps(gap_map, indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(out_json_text + "\n", encoding="utf-8")

    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(render_author_brief_md(gap_map), encoding="utf-8")

    if args.out_json is not None and not args.stdout_json:
        ccd = gap_map["five_signal_gaps"]["control_characterization_deficit"]
        summary = {
            "schema_version": gap_map["schema_version"],
            "run_id": gap_map["run_id"],
            "article_type": gap_map["article_type"],
            "discipline": gap_map["discipline"],
            "min_seeds": gap_map["min_seeds"],
            "counts": gap_map["counts"],
            "top_idea_types": [i["recommended_article_type"] for i in gap_map["simulated_ideas"]],
            "control_deficit_ratio": ccd["deficit_ratio"],
            "deficient_checks": ccd.get("missing_or_deficient_checks", []),
            "out_json": args.out_json.as_posix(),
        }
        if args.out_md is not None:
            summary["out_md"] = args.out_md.as_posix()
        print(json.dumps(summary, indent=2))
    else:
        print(out_json_text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
