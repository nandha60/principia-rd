#!/usr/bin/env python3
"""Litmaps-style concept gap, structural-hole, and author-choice idea simulator."""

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
    for k in ("status", "editorial_status", "retraction_status"):
        val = str(rec.get(k) or "").strip().lower().replace("-", "_").replace(" ", "_")
        if val in {"retracted", "withdrawn"}:
            return True
    return False


def _is_oa(rec: dict[str, Any]) -> bool:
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


def _extract_concepts(rec: dict[str, Any]) -> list[str]:
    raw = rec.get("concepts") if rec.get("concepts") is not None else rec.get("keywords")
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
    oa_ratio: float,
    momentum: float,
    has_hole: bool,
) -> tuple[str, list[str]]:
    if evidence_density >= 6 and oa_ratio >= 0.6:
        return "systematic-review", ["scoping-review", "critical-review"]
    if has_hole and evidence_density <= 3 and oa_ratio < 0.5:
        return "critical-review", ["narrative-review", "scoping-review"]
    if momentum >= 0.6 and has_hole:
        return "original-research", ["scoping-review", "critical-review"]
    if evidence_density >= 4:
        return "scoping-review", ["systematic-review", "narrative-review"]
    return "narrative-review", ["critical-review", "scoping-review"]


def analyze_gaps(
    raw_records: list[dict[str, Any]],
    seed_idea: str = "",
) -> dict[str, Any]:
    if not raw_records:
        raise ValueError("Corpus contains zero records.")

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
            }
        )

    if not active:
        raise ValueError("Zero non-retracted records available for active gap scoring.")

    # OA vs paywalled shortage stats
    oa_count = sum(1 for r in active if r["is_oa"])
    paywalled_count = len(active) - oa_count
    oa_ratio = round(oa_count / len(active), 3)

    # (a) Seed / hub papers (citations + in-corpus reference degree)
    in_degree: Counter[str] = Counter()
    active_dois = {r["doi"] for r in active}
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
        }
        for r in hubs_sorted[: min(5, len(hubs_sorted))]
    ]

    # (b) Concept frequencies, co-occurrence matrix, and structural holes
    concept_freq: Counter[str] = Counter()
    concept_oa: Counter[str] = Counter()
    concept_years: dict[str, list[int]] = defaultdict(list)
    concept_dois: dict[str, list[str]] = defaultdict(list)
    cooc: Counter[tuple[str, str]] = Counter()

    for r in active:
        cs = sorted(r["concepts"])
        for c in cs:
            concept_freq[c] += 1
            if r["is_oa"]:
                concept_oa[c] += 1
            if r["year"] > 0:
                concept_years[c].append(r["year"])
            concept_dois[c].append(r["doi"])
        for c1, c2 in combinations(cs, 2):
            cooc[(c1, c2)] += 1

    cooccurrence_matrix = [
        {"concept_a": pair[0], "concept_b": pair[1], "count": cnt}
        for pair, cnt in sorted(cooc.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    # Structural holes: high-frequency concept pairs with zero or low co-occurrence
    top_concepts = [c for c, _ in concept_freq.most_common(12)]
    structural_holes: list[dict[str, Any]] = []
    for c1, c2 in combinations(sorted(top_concepts), 2):
        pair_count = cooc.get((c1, c2), 0)
        freq_sum = concept_freq[c1] + concept_freq[c2]
        if pair_count <= 1 and freq_sum >= 2:
            pair_dois = sorted(set(concept_dois[c1]) | set(concept_dois[c2]))
            pair_oa = sum(1 for r in active if r["doi"] in pair_dois and r["is_oa"])
            pair_oa_ratio = round(pair_oa / max(1, len(pair_dois)), 3)
            structural_holes.append(
                {
                    "concept_a": c1,
                    "concept_b": c2,
                    "freq_a": concept_freq[c1],
                    "freq_b": concept_freq[c2],
                    "cooccurrence_count": pair_count,
                    "hole_score": round(freq_sum / (1 + pair_count), 3),
                    "oa_ratio": pair_oa_ratio,
                    "anchor_dois": pair_dois[:4],
                }
            )
    structural_holes.sort(key=lambda h: (-h["hole_score"], h["cooccurrence_count"], h["concept_a"]))

    # (c) Temporal momentum (recent-year share per concept)
    all_years = [r["year"] for r in active if r["year"] > 0]
    max_year = max(all_years) if all_years else 0
    recent_cutoff = max_year - 1 if max_year > 0 else 0
    temporal_momentum: dict[str, dict[str, Any]] = {}
    for c, freq in concept_freq.most_common():
        yrs = concept_years[c]
        recent_n = sum(1 for y in yrs if y >= recent_cutoff) if yrs else 0
        momentum_score = round(recent_n / len(yrs), 3) if yrs else 0.0
        c_oa_ratio = round(concept_oa[c] / max(1, freq), 3)
        temporal_momentum[c] = {
            "frequency": freq,
            "recent_count": recent_n,
            "recent_cutoff_year": recent_cutoff,
            "momentum_share": momentum_score,
            "oa_ratio": c_oa_ratio,
        }

    # (d) Simulate 3 to 5 ranked research ideas
    simulated_ideas: list[dict[str, Any]] = []
    seed_prefix = f" (seed: {seed_idea.strip()})" if seed_idea.strip() else ""

    for idx, hole in enumerate(structural_holes[:4], start=1):
        ca, cb = hole["concept_a"], hole["concept_b"]
        mom = round(
            (temporal_momentum[ca]["momentum_share"] + temporal_momentum[cb]["momentum_share"]) / 2.0,
            3,
        )
        density = hole["freq_a"] + hole["freq_b"]
        rec_type, alt_types = _recommend_article_type(density, hole["oa_ratio"], mom, has_hole=True)
        shortages: list[str] = []
        if hole["oa_ratio"] < 0.6:
            shortages.append(f"OA coverage gap ({round(hole['oa_ratio']*100)}% open) — queue paywalled PDFs.")
        if density < 4:
            shortages.append(f"Low evidence density (n={density} records) — avoid quantitative meta-pooling.")
        if hole["cooccurrence_count"] == 0:
            shortages.append("Zero direct co-occurrence studies — cross-bridge assumptions must be labeled.")

        simulated_ideas.append(
            {
                "idea_id": f"idea-{idx:02d}",
                "title_angle": f"Bridging {ca} and {cb}{seed_prefix}",
                "missing_gap": f"Structural hole between '{ca}' (n={hole['freq_a']}) and '{cb}' (n={hole['freq_b']}); co-occurrence={hole['cooccurrence_count']}.",
                "recommended_article_type": rec_type,
                "alternative_article_types": alt_types,
                "oa_feasibility_score": round(hole["oa_ratio"] * 100, 1),
                "evidence_density": density,
                "momentum_share": mom,
                "critical_shortages": shortages or ["No critical shortage detected."],
                "anchor_dois": hole["anchor_dois"],
            }
        )

    # Ensure 3 to 5 ranked ideas even for compact corpora
    remaining_concepts = [c for c, _ in concept_freq.most_common()]
    while len(simulated_ideas) < 3 and remaining_concepts:
        idx = len(simulated_ideas) + 1
        c = remaining_concepts[(idx - 1) % len(remaining_concepts)]
        mom = temporal_momentum[c]["momentum_share"]
        oa_r = temporal_momentum[c]["oa_ratio"]
        density = temporal_momentum[c]["frequency"]
        rec_type, alt_types = _recommend_article_type(density, oa_r, mom, has_hole=False)
        shortages = []
        if oa_r < 0.6:
            shortages.append(f"Paywalled concentration ({round((1 - oa_r)*100)}% closed).")
        if density < 4:
            shortages.append(f"Limited corpus depth (n={density}) — prefer scoping/narrative synthesis.")
        simulated_ideas.append(
            {
                "idea_id": f"idea-{idx:02d}",
                "title_angle": f"State-of-evidence audit on {c}{seed_prefix}",
                "missing_gap": f"Consolidate fragmented evidence around '{c}' (momentum={mom}).",
                "recommended_article_type": rec_type,
                "alternative_article_types": alt_types,
                "oa_feasibility_score": round(oa_r * 100, 1),
                "evidence_density": density,
                "momentum_share": mom,
                "critical_shortages": shortages or ["No critical shortage detected."],
                "anchor_dois": concept_dois[c][:4],
            }
        )

    # Add one hub-synthesis idea as option #5 if room remains
    if len(simulated_ideas) < 5 and seed_hub_papers:
        hub = seed_hub_papers[0]
        rec_type, alt_types = _recommend_article_type(len(active), oa_ratio, 0.5, has_hole=False)
        shortages = []
        if oa_ratio < 0.6:
            shortages.append(f"Corpus OA ratio is {round(oa_ratio*100)}% — author PDF queue required.")
        if retracted_dois:
            shortages.append(f"{len(retracted_dois)} retracted record(s) excluded from scoring.")
        simulated_ideas.append(
            {
                "idea_id": f"idea-{len(simulated_ideas)+1:02d}",
                "title_angle": f"Hub-anchored update building on {hub['doi']}{seed_prefix}",
                "missing_gap": "Evaluate whether downstream studies replicate or contradict the highest-cited hub.",
                "recommended_article_type": rec_type,
                "alternative_article_types": alt_types,
                "oa_feasibility_score": round(oa_ratio * 100, 1),
                "evidence_density": len(active),
                "momentum_share": 0.5,
                "critical_shortages": shortages or ["No critical shortage detected."],
                "anchor_dois": [h["doi"] for h in seed_hub_papers[:3]],
            }
        )

    # Rank simulated ideas deterministically by OA feasibility + density + momentum
    simulated_ideas.sort(
        key=lambda i: (
            -(i["oa_feasibility_score"] * 0.4 + i["evidence_density"] * 10.0 + i["momentum_share"] * 20.0),
            i["idea_id"],
        )
    )
    for rank, idea in enumerate(simulated_ideas, start=1):
        idea["rank"] = rank

    # Critical shortage summary
    low_oa_concepts = [
        {"concept": c, "oa_ratio": m["oa_ratio"], "frequency": m["frequency"]}
        for c, m in temporal_momentum.items()
        if m["oa_ratio"] < 0.5
    ]

    return {
        "schema_version": "0.1.0",
        "seed_idea": seed_idea.strip() or None,
        "counts": {
            "total_input_records": len(raw_records),
            "active_non_retracted": len(active),
            "retracted_excluded": len(retracted_dois),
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
    if gap_map.get("seed_idea"):
        lines.append(f"- **Seed Idea**: {gap_map['seed_idea']}")
    lines.append(
        f"- **Active Corpus**: `{counts['active_non_retracted']}` non-retracted records "
        f"(`{counts['retracted_excluded']}` retracted excluded)"
    )
    lines.append("")
    lines.append("| Rank | Idea ID | Title Angle | Recommended Type | Alternatives | OA % | Density | Anchor DOIs |")
    lines.append("| ---: | --- | --- | --- | --- | ---: | ---: | --- |")
    for idea in gap_map["simulated_ideas"]:
        alts = ", ".join(idea["alternative_article_types"])
        anchors = ", ".join(f"`{d}`" for d in idea["anchor_dois"][:2])
        lines.append(
            f"| {idea['rank']} | `{idea['idea_id']}` | {idea['title_angle']} | "
            f"`{idea['recommended_article_type']}` | {alts} | {idea['oa_feasibility_score']} | "
            f"{idea['evidence_density']} | {anchors} |"
        )
    lines.extend(
        [
            "",
            "## Critical Shortage & Access Audit",
            f"- **Open-Access Ratio**: `{round(audit['oa_ratio'] * 100, 1)}%` "
            f"(`{counts['oa_records']}` OA / `{counts['paywalled_records']}` paywalled)",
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
            "Analyze open-metadata/ledger corpus for seed hubs, concept structural holes, "
            "temporal momentum, OA shortages, and 3-5 ranked research ideas."
        ),
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to corpus JSON/JSONL.")
    parser.add_argument("--seed-idea", default="", help="Optional initial user seed idea.")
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
        gap_map = analyze_gaps(records, seed_idea=args.seed_idea)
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
