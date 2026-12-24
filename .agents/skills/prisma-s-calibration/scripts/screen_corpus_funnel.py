#!/usr/bin/env python3
"""Scalable TF-IDF+BM25 seed-anchored screening funnel with SAFE telemetry and exact PRISMA conservation."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)
TOKEN_RE = re.compile(r"[a-z0-9]{2,}")
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "into", "their", "using", "based", "via",
    "study", "studies", "effect", "effects", "analysis", "results", "data", "between",
    "across", "under", "over", "than", "more", "most", "can", "may", "will", "all",
    "also", "been", "such", "these", "those", "both", "each", "high", "low", "new",
    "one", "two", "three", "per", "among", "during", "after", "before", "within",
}
NON_RESEARCH_TYPES = {
    "editorial", "erratum", "corrigendum", "letter", "news", "commentary",
    "correction", "note", "book-review", "retraction",
}
OA_OPEN_VALUES = {"open", "gold", "green", "hybrid", "bronze", "oa", "true"}


def normalize_doi(raw: str) -> str:
    return DOI_PREFIX_RE.sub("", raw.strip()).strip().lower()


def normalize_title(raw: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", raw.strip().lower())).strip()


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS]


def _is_retracted(rec: dict[str, Any]) -> bool:
    if rec.get("is_retracted") is True or rec.get("retracted") is True or rec.get("withdrawn") is True:
        return True
    for k in ("status", "editorial_status", "retraction_status", "stratum"):
        val = str(rec.get(k) or "").strip().lower().replace("-", "_").replace(" ", "_")
        if val in {"retracted", "withdrawn", "excluded_retracted", "retracted_excluded"}:
            return True
    return False


def _is_stratum_a(rec: dict[str, Any]) -> bool:
    if str(rec.get("stratum") or "").strip().lower() == "stratum_a_fulltext":
        return True
    if rec.get("xml_url") or rec.get("pdf_url") or rec.get("local_fulltext"):
        return True
    c_urls = rec.get("content_urls")
    if isinstance(c_urls, list) and any(str(u).strip() for u in c_urls):
        return True
    oa_raw = str(rec.get("oa_status") or "").strip().lower()
    if oa_raw in OA_OPEN_VALUES and rec.get("is_oa") is True and rec.get("pmcid"):
        return True
    return False


def _record_text(rec: dict[str, Any]) -> str:
    parts = [str(rec.get("title") or ""), str(rec.get("abstract") or "")]
    for field in ("concepts", "keywords"):
        val = rec.get(field)
        if isinstance(val, list):
            for elem in val:
                if isinstance(elem, dict):
                    parts.append(str(elem.get("display_name") or elem.get("name") or ""))
                else:
                    parts.append(str(elem))
        elif isinstance(val, str):
            parts.append(val)
    return " ".join(parts)


def load_records(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Input corpus not found: {path}")
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError(f"Input corpus is empty: {path}")
    if path.suffix.lower() == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    data = json.loads(text)
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("records"), list):
        return data["records"]
    if isinstance(data, dict) and isinstance(data.get("entries"), list):
        return data["entries"]
    raise ValueError("Input JSON must be a list or contain a 'records' or 'entries' list.")


def load_seeds(
    seeds_path: Path | None,
    seed_dois_arg: str,
    seed_concepts_arg: str,
) -> tuple[set[str], list[str]]:
    seed_dois: set[str] = set()
    seed_terms: list[str] = []

    if seed_dois_arg.strip():
        for d in seed_dois_arg.split(","):
            nd = normalize_doi(d)
            if nd:
                seed_dois.add(nd)
    if seed_concepts_arg.strip():
        for c in seed_concepts_arg.split(","):
            sc = c.strip().lower()
            if sc:
                seed_terms.append(sc)

    if seeds_path is not None:
        if not seeds_path.is_file():
            raise FileNotFoundError(f"Seeds file not found: {seeds_path}")
        payload = json.loads(seeds_path.read_text(encoding="utf-8"))
        if isinstance(payload, list):
            for item in payload:
                if isinstance(item, str):
                    if "10." in item:
                        seed_dois.add(normalize_doi(item))
                    else:
                        seed_terms.append(item.strip().lower())
                elif isinstance(item, dict) and item.get("doi"):
                    seed_dois.add(normalize_doi(str(item["doi"])))
        elif isinstance(payload, dict):
            for d in payload.get("seed_dois") or []:
                nd = normalize_doi(str(d))
                if nd:
                    seed_dois.add(nd)
            for c in payload.get("seed_concepts") or payload.get("concepts") or []:
                sc = str(c).strip().lower()
                if sc:
                    seed_terms.append(sc)
    return seed_dois, seed_terms


def verify_prisma_counts(counts: dict[str, Any]) -> tuple[bool, list[str]]:
    required_int = (
        "identified",
        "duplicates_removed",
        "included_stratum_a",
        "included_stratum_b",
        "excluded_coded",
    )
    errors: list[str] = []
    for key in required_int:
        val = counts.get(key)
        if not isinstance(val, int) or isinstance(val, bool) or val < 0:
            errors.append(f"PRISMA field '{key}' must be a non-negative integer (got {val!r}).")
    if errors:
        return False, errors

    uncoded = counts.get("uncoded_dropped", 0)
    if not isinstance(uncoded, int) or isinstance(uncoded, bool) or uncoded != 0:
        errors.append(f"PRISMA conservation violation: uncoded_dropped={uncoded!r} (must be 0).")

    lhs = counts["identified"] - counts["duplicates_removed"]
    rhs = counts["included_stratum_a"] + counts["included_stratum_b"] + counts["excluded_coded"]
    if lhs != rhs:
        errors.append(
            f"PRISMA conservation drift: (identified - duplicates_removed) = {lhs} != "
            f"(included_stratum_a + included_stratum_b + excluded_coded) = {rhs}."
        )
    return len(errors) == 0, errors


def _score_documents(
    docs: list[dict[str, Any]],
    query_tokens: list[str],
    seed_dois: set[str],
) -> list[float]:
    n_docs = len(docs)
    if n_docs == 0:
        return []

    doc_tokens = [tokenize(d["_text"]) for d in docs]
    doc_tfs = [Counter(toks) for toks in doc_tokens]
    doc_lens = [len(toks) for toks in doc_tokens]
    avgdl = sum(doc_lens) / max(1, n_docs)

    # Fallback query tokens from seed docs if none explicitly supplied.
    effective_query = list(query_tokens)
    if not effective_query and seed_dois:
        seed_bag: Counter[str] = Counter()
        for d, toks in zip(docs, doc_tokens):
            if d["_doi"] in seed_dois:
                seed_bag.update(toks)
        effective_query = [tok for tok, _ in seed_bag.most_common(25)]

    if not effective_query:
        return [1.0 if d["_doi"] in seed_dois else 0.5 for d in docs]

    df: Counter[str] = Counter()
    for tf in doc_tfs:
        for term in tf:
            df[term] += 1

    idf = {term: math.log((n_docs + 1.0) / (df[term] + 1.0)) + 1.0 for term in df}
    q_tf = Counter(effective_query)
    q_vec = {t: q_tf[t] * idf.get(t, 1.0) for t in q_tf}
    q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

    k1, b = 1.5, 0.75
    raw_bm25: list[float] = []
    cos_scores: list[float] = []

    for tf, dl in zip(doc_tfs, doc_lens):
        bm25 = 0.0
        dot = 0.0
        d_norm_sq = 0.0
        for term, cnt in tf.items():
            w = cnt * idf.get(term, 1.0)
            d_norm_sq += w * w
            if term in q_vec:
                dot += w * q_vec[term]
        for term in q_tf:
            freq = tf.get(term, 0)
            if freq == 0:
                continue
            bm_idf = math.log((n_docs - df[term] + 0.5) / (df[term] + 0.5) + 1.0)
            denom = freq + k1 * (1.0 - b + b * (dl / max(1.0, avgdl)))
            bm25 += bm_idf * (freq * (k1 + 1.0)) / denom
        raw_bm25.append(bm25)
        cos_scores.append(dot / ((math.sqrt(d_norm_sq) or 1.0) * q_norm))

    max_bm25 = max(raw_bm25) if raw_bm25 else 1.0
    norm_bm25 = [s / max_bm25 if max_bm25 > 0 else 0.0 for s in raw_bm25]

    scores: list[float] = []
    for d, bm, cs in zip(docs, norm_bm25, cos_scores):
        combined = 0.55 * bm + 0.45 * cs
        if d["_doi"] in seed_dois:
            combined = max(combined, 1.0)
        scores.append(round(combined, 4))
    return scores


CONTRAST_MARKERS_RE = re.compile(
    r"\b(however|contradict\w*|conflict\w*|mixed|no significant|limitation\w*|debate\w*|versus|vs\.?|contrary|challenge\w*|inconsistent)\b",
    re.IGNORECASE,
)


def _resolve_funnel_mode(
    article_type: str | None,
    target_fit_min: int | None,
    target_fit_max: int | None,
    candidate_count: int,
) -> tuple[str, int, int]:
    if article_type in {"critical-review", "narrative-review"}:
        f_min = target_fit_min if target_fit_min is not None else min(15, candidate_count)
        f_max = target_fit_max if target_fit_max is not None else min(40, max(15, candidate_count))
        return "purposive_snowball", f_min, f_max
    if article_type == "original-research-computational":
        f_min = target_fit_min if target_fit_min is not None else min(10, candidate_count)
        f_max = target_fit_max if target_fit_max is not None else min(25, max(10, candidate_count))
        return "targeted_benchmark", f_min, f_max
    if article_type == "original-research-empirical":
        f_min = target_fit_min if target_fit_min is not None else min(10, candidate_count)
        f_max = target_fit_max if target_fit_max is not None else min(25, max(10, candidate_count))
        return "targeted_comparator", f_min, f_max
    if article_type == "scoping-review":
        f_min = target_fit_min if target_fit_min is not None else min(150, max(10, round(candidate_count * 0.05)))
        f_max = target_fit_max if target_fit_max is not None else min(400, max(25, round(candidate_count * 0.25)))
        return "broad_mapping_prisma", f_min, f_max
    if article_type == "systematic-review":
        f_min = target_fit_min if target_fit_min is not None else min(150, max(10, round(candidate_count * 0.05)))
        f_max = target_fit_max if target_fit_max is not None else min(400, max(25, round(candidate_count * 0.20)))
        return "exhaustive_prisma", f_min, f_max
    return (
        "exhaustive_prisma",
        target_fit_min if target_fit_min is not None else 150,
        target_fit_max if target_fit_max is not None else 400,
    )


def run_funnel(
    raw_records: list[dict[str, Any]],
    seed_dois: set[str],
    seed_terms: list[str],
    negative_terms: list[str],
    target_fit_min: int | None = None,
    target_fit_max: int | None = None,
    min_score: float = 0.0,
    safe_patience: int = 25,
    article_type: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any], bool]:
    identified = len(raw_records)
    duplicates_removed = 0
    seen_dois: set[str] = set()
    seen_titles: set[str] = set()

    unique_records: list[dict[str, Any]] = []
    for idx, rec in enumerate(raw_records, start=1):
        if not isinstance(rec, dict):
            continue
        doi = normalize_doi(str(rec.get("doi") or ""))
        norm_title = normalize_title(str(rec.get("title") or ""))
        if doi and doi in seen_dois:
            duplicates_removed += 1
            continue
        if not doi and norm_title and norm_title in seen_titles:
            duplicates_removed += 1
            continue
        if doi:
            seen_dois.add(doi)
        if norm_title:
            seen_titles.add(norm_title)
        copy = dict(rec)
        copy["_doi"] = doi or f"no-doi-{idx}"
        copy["_text"] = _record_text(rec)
        unique_records.append(copy)

    # Hard exclusions (retraction, non-research type, negative terms)
    candidates: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    exclusion_breakdown: Counter[str] = Counter()

    neg_norm = [t.strip().lower() for t in negative_terms if t.strip()]

    for rec in unique_records:
        if _is_retracted(rec):
            reason = "EX_RETRACTED"
        elif str(rec.get("study_type") or "").strip().lower() in NON_RESEARCH_TYPES:
            reason = "EX_NON_RESEARCH_TYPE"
        elif any(nt in rec["_text"].lower() for nt in neg_norm) and rec["_doi"] not in seed_dois:
            reason = "EX_NEGATIVE_RULE"
        else:
            candidates.append(rec)
            continue

        exclusion_breakdown[reason] += 1
        excluded.append(
            {
                "doi": rec["_doi"],
                "title": str(rec.get("title") or "").strip(),
                "exclusion_reason_code": reason,
            }
        )

    funnel_mode, eff_min, eff_max = _resolve_funnel_mode(
        article_type, target_fit_min, target_fit_max, len(candidates)
    )

    # Build query tokens from seed concepts + seed records
    query_tokens: list[str] = []
    for term in seed_terms:
        query_tokens.extend(tokenize(term))
    for rec in candidates:
        if rec["_doi"] in seed_dois:
            query_tokens.extend(tokenize(rec["_text"]))

    scores = _score_documents(candidates, query_tokens, seed_dois)
    for rec, sc in zip(candidates, scores):
        rec["_score"] = sc
        rec["_has_contrast"] = bool(CONTRAST_MARKERS_RE.search(rec["_text"]))

    # Track-specific ranking & selection
    present_seeds = {r["_doi"] for r in candidates if r["_doi"] in seed_dois}
    seeds_recalled = 0
    included_stratum_a: list[dict[str, Any]] = []
    included_stratum_b: list[dict[str, Any]] = []
    consecutive_irrelevant = 0
    max_consecutive_irrelevant = 0
    safe_stop_index: int | None = None

    if funnel_mode == "purposive_snowball":
        # Select top hub anchors + highest-novelty recent studies + contrasting/counter-evidence
        by_hub = sorted(
            candidates,
            key=lambda r: (
                0 if r["_doi"] in seed_dois else 1,
                -(int(r.get("cited_by_count") or 0) + r["_score"] * 50.0),
                r["_doi"],
            ),
        )
        by_novelty = sorted(
            candidates,
            key=lambda r: (-int(r.get("year") or 0), -r["_score"], r["_doi"]),
        )
        by_contrast = [
            r for r in sorted(candidates, key=lambda r: (-r["_score"], -int(r.get("cited_by_count") or 0), r["_doi"]))
            if r["_has_contrast"]
        ]
        selected_order: list[tuple[dict[str, Any], str]] = []
        picked: set[str] = set()
        hub_quota = max(1, round(eff_max * 0.45))
        nov_quota = max(1, round(eff_max * 0.30))
        con_quota = max(1, eff_max - hub_quota - nov_quota)

        for r in by_hub:
            if len([x for x in selected_order if x[1] == "hub_anchor"]) >= hub_quota:
                break
            if r["_doi"] not in picked:
                picked.add(r["_doi"])
                selected_order.append((r, "hub_anchor"))
        for r in by_contrast:
            if len([x for x in selected_order if x[1] == "contrasting_evidence"]) >= con_quota:
                break
            if r["_doi"] not in picked:
                picked.add(r["_doi"])
                selected_order.append((r, "contrasting_evidence"))
        for r in by_novelty:
            if len(selected_order) >= eff_max:
                break
            if r["_doi"] not in picked:
                picked.add(r["_doi"])
                selected_order.append((r, "recent_novelty"))
        for r in by_hub:
            if len(selected_order) >= eff_max:
                break
            if r["_doi"] not in picked:
                picked.add(r["_doi"])
                selected_order.append((r, "hub_anchor"))

        for rank_idx, (rec, role) in enumerate(selected_order, start=1):
            is_seed = rec["_doi"] in seed_dois
            if is_seed:
                seeds_recalled += 1
            clean_rec = {k: v for k, v in rec.items() if not k.startswith("_")}
            clean_rec["doi"] = rec["_doi"]
            clean_rec["relevance_score"] = rec["_score"]
            clean_rec["rank"] = rank_idx
            clean_rec["is_seed"] = is_seed
            clean_rec["selection_role"] = role
            if _is_stratum_a(rec):
                clean_rec["stratum"] = "stratum_a_fulltext"
                included_stratum_a.append(clean_rec)
            else:
                clean_rec["stratum"] = "stratum_b_mapping_only"
                included_stratum_b.append(clean_rec)

        for rec in candidates:
            if rec["_doi"] not in picked:
                reason = "EX_PURPOSIVE_NON_SELECTED"
                exclusion_breakdown[reason] += 1
                excluded.append(
                    {
                        "doi": rec["_doi"],
                        "title": str(rec.get("title") or "").strip(),
                        "relevance_score": rec["_score"],
                        "exclusion_reason_code": reason,
                    }
                )
    else:
        # Exhaustive PRISMA, broad mapping PRISMA, or targeted comparator/benchmark
        ranked = sorted(
            candidates,
            key=lambda r: (
                -r["_score"],
                -int(r.get("cited_by_count") or 0),
                r["_doi"],
            ),
        )
        for rank_idx, rec in enumerate(ranked, start=1):
            is_seed = rec["_doi"] in seed_dois
            relevant = is_seed or rec["_score"] > min_score
            if relevant:
                consecutive_irrelevant = 0
            else:
                consecutive_irrelevant += 1
                if consecutive_irrelevant > max_consecutive_irrelevant:
                    max_consecutive_irrelevant = consecutive_irrelevant

            total_included = len(included_stratum_a) + len(included_stratum_b)
            if not is_seed and total_included >= eff_max:
                reason = (
                    "EX_OUTSIDE_COMPARATOR_CAP"
                    if funnel_mode in {"targeted_comparator", "targeted_benchmark"}
                    else "EX_BELOW_TARGET_CUTOFF"
                )
                exclusion_breakdown[reason] += 1
                excluded.append(
                    {
                        "doi": rec["_doi"],
                        "title": str(rec.get("title") or "").strip(),
                        "relevance_score": rec["_score"],
                        "exclusion_reason_code": reason,
                    }
                )
                continue

            if not relevant and total_included >= eff_min:
                reason = "EX_LOW_RELEVANCE_SCORE"
                exclusion_breakdown[reason] += 1
                excluded.append(
                    {
                        "doi": rec["_doi"],
                        "title": str(rec.get("title") or "").strip(),
                        "relevance_score": rec["_score"],
                        "exclusion_reason_code": reason,
                    }
                )
                if safe_stop_index is None and consecutive_irrelevant >= safe_patience:
                    safe_stop_index = rank_idx
                continue

            if is_seed:
                seeds_recalled += 1

            clean_rec = {k: v for k, v in rec.items() if not k.startswith("_")}
            clean_rec["doi"] = rec["_doi"]
            clean_rec["relevance_score"] = rec["_score"]
            clean_rec["rank"] = rank_idx
            clean_rec["is_seed"] = is_seed
            if funnel_mode in {"targeted_comparator", "targeted_benchmark"}:
                clean_rec["selection_role"] = "benchmark_comparator" if funnel_mode == "targeted_benchmark" else "baseline_comparator"
            if _is_stratum_a(rec):
                clean_rec["stratum"] = "stratum_a_fulltext"
                included_stratum_a.append(clean_rec)
            else:
                clean_rec["stratum"] = "stratum_b_mapping_only"
                included_stratum_b.append(clean_rec)

    seed_recall = round(seeds_recalled / len(present_seeds), 3) if present_seeds else 1.0
    safe_stop_reached = (
        safe_stop_index is not None
        or (len(included_stratum_a) + len(included_stratum_b)) >= eff_min
        and max_consecutive_irrelevant >= safe_patience
    )

    prisma_counts = {
        "schema_version": "0.2.0",
        "article_type": article_type,
        "retrieval_mode": funnel_mode,
        "identified": identified,
        "duplicates_removed": duplicates_removed,
        "records_screened": identified - duplicates_removed,
        "included_stratum_a": len(included_stratum_a),
        "included_stratum_b": len(included_stratum_b),
        "included_total": len(included_stratum_a) + len(included_stratum_b),
        "excluded_coded": len(excluded),
        "uncoded_dropped": 0,
        "exclusion_breakdown": dict(sorted(exclusion_breakdown.items())),
        "conservation_check": (
            f"({identified} - {duplicates_removed}) == "
            f"({len(included_stratum_a)} + {len(included_stratum_b)} + {len(excluded)})"
        ),
    }

    ok, prisma_errors = verify_prisma_counts(prisma_counts)
    prisma_counts["verdict"] = "PASS" if ok else "FAIL"
    prisma_counts["errors"] = prisma_errors

    funnel = {
        "schema_version": "0.2.0",
        "article_type": article_type,
        "retrieval_mode": funnel_mode,
        "verdict": "PASS" if ok else "FAIL",
        "safe_telemetry": {
            "target_fit_min": eff_min,
            "target_fit_max": eff_max,
            "safe_patience": safe_patience,
            "consecutive_irrelevant_end": consecutive_irrelevant,
            "max_consecutive_irrelevant": max_consecutive_irrelevant,
            "safe_stop_index": safe_stop_index,
            "safe_stop_reached": safe_stop_reached,
            "present_seed_anchors": len(present_seeds),
            "seed_anchor_recall": seed_recall,
        },
        "prisma_counts": prisma_counts,
        "included_stratum_a": included_stratum_a,
        "included_stratum_b": included_stratum_b,
        "excluded_coded": excluded,
    }
    return funnel, prisma_counts, ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="screen_corpus_funnel.py",
        description=(
            "Context-adaptive TF-IDF+BM25 screening funnel supporting exhaustive/broad PRISMA "
            "conservation, purposive_snowball (critical/narrative reviews), and targeted_comparator "
            "/ targeted_benchmark modes (original research)."
        ),
    )
    parser.add_argument("--input", type=Path, default=None, help="Input corpus JSON/JSONL (e.g., fetch_open_metadata.py output).")
    parser.add_argument("--verify-prisma", type=Path, default=None, help="Verify an existing prisma_counts.json for exact conservation.")
    parser.add_argument(
        "--article-type",
        choices=[
            "systematic-review",
            "scoping-review",
            "critical-review",
            "narrative-review",
            "original-research-empirical",
            "original-research-computational",
        ],
        default=None,
        help="Optional article-type selector switching between PRISMA, purposive_snowball, and targeted_comparator modes.",
    )
    parser.add_argument("--seeds", type=Path, default=None, help="Optional JSON file with seed_dois / seed_concepts.")
    parser.add_argument("--seed-dois", default="", help="Comma-separated positive seed DOIs.")
    parser.add_argument("--seed-concepts", default="", help="Comma-separated positive seed concepts.")
    parser.add_argument("--negative-terms", default="", help="Comma-separated negative exclusion terms.")
    parser.add_argument("--target-fit-min", type=int, default=None, help="Optional SAFE minimum target included pool (adaptive by --article-type when omitted).")
    parser.add_argument("--target-fit-max", type=int, default=None, help="Optional SAFE maximum target included pool (adaptive by --article-type when omitted).")
    parser.add_argument("--min-score", type=float, default=0.0, help="Minimum TF-IDF+BM25 relevance score threshold (default: 0.0).")
    parser.add_argument("--safe-patience", type=int, default=25, help="Consecutive irrelevant threshold for SAFE stop flag (default: 25).")
    parser.add_argument("--out-funnel", type=Path, default=Path("screening_funnel.json"), help="Output path for screening_funnel.json.")
    parser.add_argument("--out-prisma", type=Path, default=Path("prisma_counts.json"), help="Output path for prisma_counts.json.")
    args = parser.parse_args(argv)

    if args.verify_prisma is not None:
        if not args.verify_prisma.is_file():
            print(f"ERROR: PRISMA file not found: {args.verify_prisma}", file=sys.stderr)
            return 1
        try:
            payload = json.loads(args.verify_prisma.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            print(f"ERROR: Invalid JSON in {args.verify_prisma}: {exc}", file=sys.stderr)
            return 1
        ok, errs = verify_prisma_counts(payload)
        for e in errs:
            print(f"ERROR: {e}", file=sys.stderr)
        print(json.dumps({"verdict": "PASS" if ok else "FAIL", "errors": errs}, indent=2))
        return 0 if ok else 1

    if args.input is None:
        print("ERROR: Either --input or --verify-prisma is required.", file=sys.stderr)
        return 1

    try:
        raw_records = load_records(args.input)
        seed_dois, seed_terms = load_seeds(args.seeds, args.seed_dois, args.seed_concepts)
        neg_terms = [t.strip() for t in args.negative_terms.split(",") if t.strip()]
        funnel, prisma_counts, ok = run_funnel(
            raw_records=raw_records,
            seed_dois=seed_dois,
            seed_terms=seed_terms,
            negative_terms=neg_terms,
            target_fit_min=args.target_fit_min,
            target_fit_max=args.target_fit_max,
            min_score=args.min_score,
            safe_patience=args.safe_patience,
            article_type=args.article_type,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    args.out_funnel.parent.mkdir(parents=True, exist_ok=True)
    args.out_funnel.write_text(json.dumps(funnel, indent=2) + "\n", encoding="utf-8")
    args.out_prisma.parent.mkdir(parents=True, exist_ok=True)
    args.out_prisma.write_text(json.dumps(prisma_counts, indent=2) + "\n", encoding="utf-8")

    for e in prisma_counts.get("errors", []):
        print(f"ERROR: {e}", file=sys.stderr)

    print(
        json.dumps(
            {
                "verdict": funnel["verdict"],
                "article_type": funnel["article_type"],
                "retrieval_mode": funnel["retrieval_mode"],
                "prisma_counts": prisma_counts,
                "safe_telemetry": funnel["safe_telemetry"],
            },
            indent=2,
        )
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
