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


def _recommend_article_type(
    evidence_density: int,
    anchor_oa_ratio: float,
    momentum: float,
    has_hole: bool,
    primary_anchor_count: int,
    corpus_primary_count: int,
    review_saturation_ratio: float,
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


def analyze_gaps(
    raw_records: list[dict[str, Any]],
    seed_idea: str = "",
    min_seeds: int | None = None,
    allow_small_seed: bool = False,
    article_type: str | None = None,
) -> dict[str, Any]:
    if not raw_records:
        raise ValueError("Corpus contains zero records.")

    resolved_type, effective_min_seeds, retrieval_mode = _resolve_track_and_floor(
        article_type, min_seeds
    )

    retracted_dois: list[str] = []
    active: list[dict[str, Any]] = []
    for rec in raw_records:
        doi = normalize_doi(str(rec.get("doi") or ""))
        if _is_retracted(rec):
            if doi:
                retracted_dois.append(doi)
            continue
        active.append(
            {
                "doi": doi or f"no-doi-{len(active)+1}",
                "title": str(rec.get("title") or "").strip(),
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

    # (b) Concept frequencies, saturation, co-occurrence matrix, and structural holes
    concept_freq: Counter[str] = Counter()
    concept_oa: Counter[str] = Counter()
    concept_reviews: Counter[str] = Counter()
    concept_primary: Counter[str] = Counter()
    concept_years: dict[str, list[int]] = defaultdict(list)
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
            else:
                concept_primary[c] += 1
            if r["year"] > 0:
                concept_years[c].append(r["year"])
            concept_dois[c].append(r["doi"])
        for c1, c2 in combinations(cs, 2):
            cooc[(c1, c2)] += 1

    cooccurrence_matrix = [
        {"concept_a": pair[0], "concept_b": pair[1], "count": cnt}
        for pair, cnt in sorted(cooc.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    top_concepts = [c for c, _ in concept_freq.most_common(12)]
    structural_holes: list[dict[str, Any]] = []
    for c1, c2 in combinations(sorted(top_concepts), 2):
        pair_count = cooc.get((c1, c2), 0)
        freq_sum = concept_freq[c1] + concept_freq[c2]
        if pair_count <= 1 and freq_sum >= 2:
            pair_dois = sorted(set(concept_dois[c1]) | set(concept_dois[c2]))
            pair_recs = [doi_map[d] for d in pair_dois if d in doi_map]
            pair_oa = sum(1 for r in pair_recs if r["is_oa"])
            pair_oa_ratio = round(pair_oa / max(1, len(pair_recs)), 3)
            pair_primary = sum(1 for r in pair_recs if not r["is_review"])
            pair_reviews = sum(1 for r in pair_recs if r["is_review"])
            pair_sat = round(pair_reviews / max(1, len(pair_recs)), 3)
            structural_holes.append(
                {
                    "concept_a": c1,
                    "concept_b": c2,
                    "freq_a": concept_freq[c1],
                    "freq_b": concept_freq[c2],
                    "cooccurrence_count": pair_count,
                    "hole_score": round(freq_sum / (1 + pair_count), 3),
                    "oa_ratio": pair_oa_ratio,
                    "primary_count": pair_primary,
                    "review_count": pair_reviews,
                    "review_saturation_ratio": pair_sat,
                    "anchor_dois": pair_dois[:6],
                }
            )
    structural_holes.sort(key=lambda h: (-h["hole_score"], h["cooccurrence_count"], h["concept_a"]))

    # (c) Temporal momentum & saturation per concept
    all_years = [r["year"] for r in active if r["year"] > 0]
    max_year = max(all_years) if all_years else 0
    recent_cutoff = max_year - 1 if max_year > 0 else 0
    temporal_momentum: dict[str, dict[str, Any]] = {}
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

    # (d) Generate 5 ranked paper blueprints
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
            "projected_corpus_targets": _projected_targets(density, anchor_oa_ratio, track=resolved_type or "systematic-review"),
            "blueprint_track_mode": retrieval_mode,
            "critical_shortages": shortages or ["No critical shortage detected."],
            "anchor_dois": unique_anchors[:6],
        }

    def _frame_title(base_hole: str, ca: str, cb: str) -> tuple[str, str]:
        if resolved_type in {"critical-review", "narrative-review"}:
            return (
                f"Debate & mechanistic tension: {ca} vs. {cb}{seed_prefix}",
                f"Competing claims and boundary conditions between '{ca}' (n={hole['freq_a']}) and '{cb}' (n={hole['freq_b']}); co-occurrence={hole['cooccurrence_count']}.",
            )
        if resolved_type == "original-research-computational":
            return (
                f"Benchmark & validation gap: {ca} and {cb}{seed_prefix}",
                f"Computational benchmark/ablation gap linking '{ca}' (n={hole['freq_a']}) with '{cb}' (n={hole['freq_b']}); co-occurrence={hole['cooccurrence_count']}.",
            )
        if resolved_type in {"original-research-empirical", "original-research"}:
            return (
                f"Empirical comparator & control gap: {ca} with {cb}{seed_prefix}",
                f"Experimental comparator gap testing '{ca}' (n={hole['freq_a']}) alongside '{cb}' (n={hole['freq_b']}); co-occurrence={hole['cooccurrence_count']}.",
            )
        if resolved_type == "scoping-review":
            return (
                f"Evidence-map scope: {ca} and {cb}{seed_prefix}",
                f"Broad mapping gap across '{ca}' (n={hole['freq_a']}) and '{cb}' (n={hole['freq_b']}); co-occurrence={hole['cooccurrence_count']}.",
            )
        return (
            base_hole,
            f"Structural hole between '{ca}' (n={hole['freq_a']}) and '{cb}' (n={hole['freq_b']}); co-occurrence={hole['cooccurrence_count']}.",
        )

    for hole in structural_holes[:4]:
        ca, cb = hole["concept_a"], hole["concept_b"]
        mom = round(
            (temporal_momentum[ca]["momentum_share"] + temporal_momentum[cb]["momentum_share"]) / 2.0,
            3,
        )
        t_angle, m_gap = _frame_title(f"Bridging {ca} and {cb}{seed_prefix}", ca, cb)
        extra = ["Zero direct co-occurrence studies — cross-bridge assumptions must be labeled."] if hole["cooccurrence_count"] == 0 else []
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
            )
        )

    remaining_concepts = [c for c, _ in concept_freq.most_common()]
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

    # Guarantee 5 blueprints even on tiny test corpora when hubs/concepts exist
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
        if m["oa_ratio"] < 0.5
    ]

    return {
        "schema_version": "0.3.0",
        "article_type": resolved_type,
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
            "simulated_ideas": len(simulated_ideas),
        },
        "retracted_excluded_dois": retracted_dois,
        "seed_hub_papers": seed_hub_papers,
        "concept_cooccurrence": cooccurrence_matrix,
        "structural_holes": structural_holes,
        "temporal_momentum": temporal_momentum,
        "critical_shortage_audit": {
            "oa_ratio": oa_ratio,
            "paywalled_count": paywalled_count,
            "primary_study_count": primary_study_count,
            "review_count": review_count,
            "review_saturation_ratio": review_saturation_ratio,
            "low_oa_concepts": low_oa_concepts,
            "retracted_excluded_count": len(retracted_dois),
        },
        "simulated_ideas": simulated_ideas,
    }


def render_author_brief_md(gap_map: dict[str, Any]) -> str:
    counts = gap_map["counts"]
    audit = gap_map["critical_shortage_audit"]
    lines = [
        "---",
        'run_id: "gap-sim-001"',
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
    lines.append("| Rank | Idea ID | Title Angle | Recommended Type | Primary Anchors | Anchor OA % | Stratum A/B Targets |")
    lines.append("| ---: | --- | --- | --- | ---: | ---: | --- |")
    for idea in gap_map["simulated_ideas"]:
        t = idea["projected_corpus_targets"]
        lines.append(
            f"| {idea['rank']} | `{idea['idea_id']}` | {idea['title_angle']} | "
            f"`{idea['recommended_article_type']}` | {idea['primary_anchor_count']} | "
            f"{idea['oa_feasibility_score']} | {t['stratum_a_target']}/{t['stratum_b_target']} |"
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
        lines.append("- **Low-OA Concepts (<50% open)**:")
        for item in audit["low_oa_concepts"]:
            lines.append(
                f"  - `{item['concept']}`: `{round(item['oa_ratio']*100, 1)}%` OA (`n={item['frequency']}`)"
            )
    else:
        lines.append("- **Low-OA Concepts (<50% open)**: None detected.")
    lines.extend(
        [
            "",
            "## Author Lock Instruction",
            "Set `selected_idea_id` and `author_approved: true` in `protocol_spec.json` before advancing to Stage 4+.",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="litmap_gap_analyzer.py",
        description=(
            "Context-adaptive concept gap, review-saturation, OA shortage, and "
            "5-blueprint author-choice idea simulator."
        ),
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to corpus JSON/JSONL (direct fetch_open_metadata.py output supported).")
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
    parser.add_argument("--seed-idea", default="", help="Optional initial user seed idea.")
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
    parser.add_argument("--out-json", type=Path, default=None, help="Optional output path for gap_map.json.")
    parser.add_argument(
        "--out-md",
        type=Path,
        default=None,
        help="Optional output path for author-selection Markdown brief.",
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

    print(out_json_text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
