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
    gray_pending = counts.get("gray_zone_pending", 0)
    if not isinstance(gray_pending, int) or isinstance(gray_pending, bool) or gray_pending < 0:
        errors.append(f"PRISMA field 'gray_zone_pending' must be a non-negative integer (got {gray_pending!r}).")
    if errors:
        return False, errors

    uncoded = counts.get("uncoded_dropped", 0)
    if not isinstance(uncoded, int) or isinstance(uncoded, bool) or uncoded != 0:
        errors.append(f"PRISMA conservation violation: uncoded_dropped={uncoded!r} (must be 0).")

    lhs = counts["identified"] - counts["duplicates_removed"]
    rhs = (
        counts["included_stratum_a"]
        + counts["included_stratum_b"]
        + gray_pending
        + counts["excluded_coded"]
    )
    if lhs != rhs:
        errors.append(
            f"PRISMA conservation drift: (identified - duplicates_removed) = {lhs} != "
            f"(included_stratum_a + included_stratum_b + gray_zone_pending + excluded_coded) = {rhs}."
        )
    return len(errors) == 0, errors


def load_gold_seeds(raw_arg: str) -> set[str]:
    """Load gold-seed DOIs from a comma-separated string or a JSON/TXT file."""
    cleaned = raw_arg.strip()
    if not cleaned:
        return set()
    p = Path(cleaned)
    if p.is_file():
        text = p.read_text(encoding="utf-8").strip()
        if p.suffix.lower() == ".json":
            data = json.loads(text)
            if isinstance(data, list):
                return {normalize_doi(str(x)) for x in data if str(x).strip()}
            if isinstance(data, dict):
                vals = data.get("gold_seeds") or data.get("seed_dois") or data.get("dois") or []
                return {normalize_doi(str(x)) for x in vals if str(x).strip()}
            raise ValueError("Gold-seeds JSON must be a list or object with 'gold_seeds'/'seed_dois'.")
        return {
            normalize_doi(line)
            for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
    return {normalize_doi(part) for part in cleaned.split(",") if part.strip()}


def _norm_binary_decision(raw: str) -> str | None:
    s = raw.strip().lower()
    if s in {"include", "included", "inc", "yes", "accept", "accepted", "keep"}:
        return "include"
    if s in {"exclude", "excluded", "exc", "no", "reject", "rejected", "drop"}:
        return "exclude"
    return None


def compute_cohens_kappa(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """Compute Cohen's kappa between Reviewer A and Reviewer B binary decisions."""
    valid = [(a, b) for a, b in pairs if a in {"include", "exclude"} and b in {"include", "exclude"}]
    n = len(valid)
    if n == 0:
        return {"n_paired": 0, "observed_agreement": None, "expected_agreement": None, "kappa": None}
    agree = sum(1 for a, b in valid if a == b)
    p_o = agree / n
    a_inc = sum(1 for a, _ in valid if a == "include") / n
    b_inc = sum(1 for _, b in valid if b == "include") / n
    p_e = (a_inc * b_inc) + ((1.0 - a_inc) * (1.0 - b_inc))
    if abs(1.0 - p_e) < 1e-12:
        kappa = 1.0 if agree == n else 0.0
    else:
        kappa = (p_o - p_e) / (1.0 - p_e)
    return {
        "n_paired": n,
        "agreements": agree,
        "disagreements": n - agree,
        "observed_agreement": round(p_o, 4),
        "expected_agreement": round(p_e, 4),
        "kappa": round(kappa, 4),
    }


def reconcile_adjudication(
    adjudicated_csv: Path,
    funnel_path: Path | None,
) -> tuple[dict[str, Any], dict[str, Any], bool]:
    """Merge completed Reviewer A / B / Author CSV decisions into 04_screening_triage.json."""
    import csv

    if not adjudicated_csv.is_file():
        raise FileNotFoundError(f"Adjudication CSV not found: {adjudicated_csv}")
    if funnel_path is not None and not funnel_path.is_file():
        raise FileNotFoundError(f"Base screening funnel JSON not found: {funnel_path}")

    with adjudicated_csv.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        fieldnames = [str(c).strip() for c in (reader.fieldnames or [])]
        rows = list(reader)

    required_cols = {"reviewer_a_decision", "reviewer_b_decision", "author_final_decision"}
    if rows and not (required_cols & set(fieldnames)):
        raise ValueError(
            f"Adjudication CSV {adjudicated_csv} is missing required decision columns "
            f"{sorted(required_cols)}; observed headers={fieldnames}."
        )

    if funnel_path is not None:
        funnel = json.loads(funnel_path.read_text(encoding="utf-8"))
    else:
        funnel = {
            "schema_version": "0.3.0",
            "article_type": None,
            "retrieval_mode": "adjudication_only",
            "included_stratum_a": [],
            "included_stratum_b": [],
            "gray_zone_adjudicate": [],
            "excluded_coded": [],
            "prisma_counts": {
                "identified": len(rows),
                "duplicates_removed": 0,
                "included_stratum_a": 0,
                "included_stratum_b": 0,
                "gray_zone_pending": len(rows),
                "excluded_coded": 0,
                "uncoded_dropped": 0,
                "exclusion_breakdown": {},
            },
        }

    gray_by_doi: dict[str, dict[str, Any]] = {}
    gray_by_id: dict[str, dict[str, Any]] = {}
    for rec in funnel.get("gray_zone_adjudicate") or []:
        nd = normalize_doi(str(rec.get("doi") or ""))
        rid = str(rec.get("record_id") or "").strip().lower()
        if nd:
            gray_by_doi[nd] = rec
        if rid:
            gray_by_id[rid] = rec

    reviewer_pairs: list[tuple[str, str]] = []
    remaining_gray: list[dict[str, Any]] = list(funnel.get("gray_zone_adjudicate") or [])
    matched_keys: set[int] = set()
    added_a = 0
    added_b = 0
    added_ex = 0
    adjudicated_resolved = 0

    excl_breakdown = dict((funnel.get("prisma_counts") or {}).get("exclusion_breakdown") or {})

    for row in rows:
        dec_a = _norm_binary_decision(str(row.get("reviewer_a_decision") or ""))
        dec_b = _norm_binary_decision(str(row.get("reviewer_b_decision") or ""))
        dec_auth = _norm_binary_decision(str(row.get("author_final_decision") or ""))
        if dec_a and dec_b:
            reviewer_pairs.append((dec_a, dec_b))

        final_dec = dec_auth or (dec_a if dec_a and dec_a == dec_b else None)
        nd = normalize_doi(str(row.get("doi") or ""))
        rid = str(row.get("record_id") or "").strip().lower()
        orig = gray_by_doi.get(nd) or gray_by_id.get(rid) or {
            "record_id": row.get("record_id") or nd,
            "doi": nd,
            "title": str(row.get("title") or "").strip(),
            "year": int(row["year"]) if str(row.get("year") or "").isdigit() else 0,
            "relevance_score": float(row["score"]) if str(row.get("score") or "").replace(".", "", 1).isdigit() else 0.0,
        }

        if final_dec is None:
            continue

        adjudicated_resolved += 1
        if id(orig) in matched_keys:
            continue
        matched_keys.add(id(orig))

        if final_dec == "include":
            rec_copy = dict(orig)
            rec_copy["triage_bucket"] = "include_adjudicated"
            rec_copy["adjudication_source"] = "author" if dec_auth else "reviewer_consensus"
            if _is_stratum_a(rec_copy):
                rec_copy["stratum"] = "stratum_a_fulltext"
                funnel.setdefault("included_stratum_a", []).append(rec_copy)
                added_a += 1
            else:
                rec_copy["stratum"] = "stratum_b_mapping_only"
                funnel.setdefault("included_stratum_b", []).append(rec_copy)
                added_b += 1
        else:
            reason = str(row.get("reason_code") or "").strip() or "EX_ADJUDICATED_EXCLUDE"
            excl_breakdown[reason] = int(excl_breakdown.get(reason, 0)) + 1
            funnel.setdefault("excluded_coded", []).append(
                {
                    "doi": orig.get("doi") or nd,
                    "title": orig.get("title") or str(row.get("title") or "").strip(),
                    "relevance_score": orig.get("relevance_score", 0.0),
                    "exclusion_reason_code": reason,
                    "adjudication_source": "author" if dec_auth else "reviewer_consensus",
                }
            )
            added_ex += 1

    # Remove resolved records from gray_zone_adjudicate
    new_gray = [rec for rec in remaining_gray if id(rec) not in matched_keys]
    funnel["gray_zone_adjudicate"] = new_gray
    kappa_stats = compute_cohens_kappa(reviewer_pairs)

    base_pc = funnel.get("prisma_counts") or {}
    identified = int(base_pc.get("identified", 0))
    duplicates_removed = int(base_pc.get("duplicates_removed", 0))
    inc_a = len(funnel.get("included_stratum_a") or [])
    inc_b = len(funnel.get("included_stratum_b") or [])
    gray_pending = len(new_gray)
    ex_n = len(funnel.get("excluded_coded") or [])

    prisma_counts = {
        "schema_version": "0.3.0",
        "article_type": funnel.get("article_type"),
        "retrieval_mode": funnel.get("retrieval_mode"),
        "identified": identified,
        "duplicates_removed": duplicates_removed,
        "records_screened": identified - duplicates_removed,
        "included_stratum_a": inc_a,
        "included_stratum_b": inc_b,
        "included_total": inc_a + inc_b,
        "gray_zone_pending": gray_pending,
        "excluded_coded": ex_n,
        "uncoded_dropped": int(base_pc.get("uncoded_dropped", 0)),
        "exclusion_breakdown": dict(sorted(excl_breakdown.items())),
        "conservation_check": (
            f"({identified} - {duplicates_removed}) == "
            f"({inc_a} + {inc_b} + {gray_pending} + {ex_n})"
        ),
    }
    ok, errs = verify_prisma_counts(prisma_counts)
    prisma_counts["verdict"] = "PASS" if ok else "FAIL"
    prisma_counts["errors"] = errs

    funnel["schema_version"] = "0.3.0"
    funnel["verdict"] = "PASS" if ok else "FAIL"
    funnel["prisma_counts"] = prisma_counts
    funnel["adjudication_reconciliation"] = {
        "csv_path": adjudicated_csv.as_posix(),
        "csv_rows": len(rows),
        "resolved": adjudicated_resolved,
        "added_stratum_a": added_a,
        "added_stratum_b": added_b,
        "added_excluded": added_ex,
        "remaining_gray_zone": gray_pending,
        "inter_rater": kappa_stats,
    }
    return funnel, prisma_counts, ok


CONTRAST_MARKERS_RE = re.compile(
    r"\b(however|contradict\w*|conflict\w*|mixed|no significant|limitation\w*|debate\w*|versus|vs\.?|contrary|challenge\w*|inconsistent)\b",
    re.IGNORECASE,
)


def _score_documents(
    docs: list[dict[str, Any]],
    query_tokens: list[str],
    seed_dois: set[str],
) -> list[float]:
    n_docs = len(docs)
    if n_docs == 0:
        return []
    if not query_tokens:
        return [1.0 if d["_doi"] in seed_dois else 0.5 for d in docs]

    q_counts = Counter(query_tokens)
    q_terms = list(q_counts.keys())
    tokenized_docs = [tokenize(d["_text"]) for d in docs]
    doc_lens = [len(toks) for toks in tokenized_docs]
    avgdl = sum(doc_lens) / max(1, n_docs)

    doc_freqs: Counter[str] = Counter()
    doc_counters: list[Counter[str]] = []
    for toks in tokenized_docs:
        c = Counter(toks)
        doc_counters.append(c)
        for term in q_terms:
            if term in c:
                doc_freqs[term] += 1

    idf_tfidf = {t: math.log((n_docs + 1) / (doc_freqs[t] + 1)) + 1.0 for t in q_terms}
    idf_bm25 = {t: math.log(1.0 + (n_docs - doc_freqs[t] + 0.5) / (doc_freqs[t] + 0.5)) for t in q_terms}
    q_norm = math.sqrt(sum((q_counts[t] * idf_tfidf[t]) ** 2 for t in q_terms)) or 1.0

    k1 = 1.5
    b = 0.75
    bm25_scores: list[float] = []
    tfidf_scores: list[float] = []
    for c, dl in zip(doc_counters, doc_lens):
        if dl == 0:
            bm25_scores.append(0.0)
            tfidf_scores.append(0.0)
            continue
        dot = 0.0
        d_sq = 0.0
        bm25 = 0.0
        for t in q_terms:
            tf = c.get(t, 0)
            if tf == 0:
                continue
            wt = tf * idf_tfidf[t]
            dot += wt * (q_counts[t] * idf_tfidf[t])
            d_sq += wt * wt
            denom = tf + k1 * (1.0 - b + b * (dl / max(1e-9, avgdl)))
            bm25 += idf_bm25[t] * ((tf * (k1 + 1.0)) / denom)
        tfidf_scores.append(dot / (math.sqrt(d_sq) * q_norm) if d_sq > 0 else 0.0)
        bm25_scores.append(bm25)

    max_bm25 = max(bm25_scores) or 1.0
    combined: list[float] = []
    for d, t_sc, b_sc in zip(docs, tfidf_scores, bm25_scores):
        score = 0.45 * t_sc + 0.55 * (b_sc / max_bm25)
        if d["_doi"] in seed_dois:
            score = max(score, 1.0)
        combined.append(round(score, 4))
    return combined


def _resolve_funnel_mode(
    article_type: str | None,
    target_fit_min: int | None,
    target_fit_max: int | None,
    candidate_count: int,
) -> tuple[str, int, int]:
    if article_type in {"critical-review", "narrative-review"}:
        return (
            "purposive_snowball",
            target_fit_min if target_fit_min is not None else min(15, candidate_count),
            target_fit_max if target_fit_max is not None else min(40, max(15, candidate_count)),
        )
    if article_type == "original-research-computational":
        return (
            "targeted_benchmark",
            target_fit_min if target_fit_min is not None else min(10, candidate_count),
            target_fit_max if target_fit_max is not None else min(25, max(10, candidate_count)),
        )
    if article_type == "original-research-empirical":
        return (
            "targeted_comparator",
            target_fit_min if target_fit_min is not None else min(10, candidate_count),
            target_fit_max if target_fit_max is not None else min(25, max(10, candidate_count)),
        )
    if article_type == "scoping-review":
        dyn_min = min(candidate_count, max(1, min(150, round(candidate_count * 0.05))))
        dyn_max = max(dyn_min, min(400, max(25, round(candidate_count * 0.25))))
        return (
            "broad_mapping_prisma",
            target_fit_min if target_fit_min is not None else dyn_min,
            target_fit_max if target_fit_max is not None else dyn_max,
        )
    if article_type == "systematic-review":
        dyn_min = min(candidate_count, max(1, min(150, round(candidate_count * 0.05))))
        dyn_max = max(dyn_min, min(400, max(25, round(candidate_count * 0.20))))
        return (
            "exhaustive_prisma",
            target_fit_min if target_fit_min is not None else dyn_min,
            target_fit_max if target_fit_max is not None else dyn_max,
        )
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
    gold_seeds: set[str] | None = None,
    gray_low: float | None = None,
    gray_high: float | None = None,
    enable_gray_zone: bool = False,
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
    killed_gold: list[dict[str, Any]] = []
    gold_set = set(gold_seeds or set())
    present_gold = {r["_doi"] for r in unique_records if r["_doi"] in gold_set}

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
        if rec["_doi"] in gold_set:
            killed_gold.append({"doi": rec["_doi"], "stage": "hard_exclusion", "reason": reason})

    funnel_mode, eff_min, eff_max = _resolve_funnel_mode(
        article_type, target_fit_min, target_fit_max, len(candidates)
    )
    if target_fit_max is None and gold_set:
        present_gold = sum(1 for rec in candidates if rec["_doi"] in gold_set)
        if present_gold > 0:
            eff_max = max(eff_max, len(candidates))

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

    use_gray = enable_gray_zone or (gray_low is not None) or (gray_high is not None)
    eff_gray_low = gray_low if gray_low is not None else 0.15
    eff_gray_high = gray_high if gray_high is not None else 0.45

    def _gray_reason(rec: dict[str, Any]) -> str | None:
        if not use_gray or rec["_doi"] in seed_dois:
            return None
        sc = rec["_score"]
        if not str(rec.get("abstract") or "").strip():
            return "missing_abstract"
        st = str(rec.get("study_type") or "").strip().lower()
        if st in {"", "unknown", "other", "preprint"} and sc >= eff_gray_low:
            return "ambiguous_study_type"
        if eff_gray_low <= sc < eff_gray_high:
            return "borderline_relevance_score"
        return None

    present_seeds = {r["_doi"] for r in candidates if r["_doi"] in seed_dois}
    seeds_recalled = 0
    included_stratum_a: list[dict[str, Any]] = []
    included_stratum_b: list[dict[str, Any]] = []
    gray_zone_adjudicate: list[dict[str, Any]] = []
    consecutive_irrelevant = 0
    max_consecutive_irrelevant = 0
    safe_stop_index: int | None = None

    def _make_clean_rec(rec: dict[str, Any], rank_idx: int, role: str | None = None) -> dict[str, Any]:
        clean_rec = {k: v for k, v in rec.items() if not k.startswith("_")}
        clean_rec["doi"] = rec["_doi"]
        clean_rec["record_id"] = str(rec.get("record_id") or rec.get("citekey") or rec["_doi"])
        clean_rec["relevance_score"] = rec["_score"]
        clean_rec["rank"] = rank_idx
        clean_rec["is_seed"] = rec["_doi"] in seed_dois
        if role:
            clean_rec["selection_role"] = role
        return clean_rec

    if funnel_mode == "purposive_snowball":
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
            if rec["_doi"] in seed_dois:
                seeds_recalled += 1
            clean_rec = _make_clean_rec(rec, rank_idx, role=role)
            g_reason = _gray_reason(rec)
            if g_reason is not None:
                clean_rec["triage_bucket"] = "gray_zone_adjudicate"
                clean_rec["triage_reason"] = g_reason
                gray_zone_adjudicate.append(clean_rec)
            elif _is_stratum_a(rec):
                clean_rec["triage_bucket"] = "include_high_confidence"
                clean_rec["stratum"] = "stratum_a_fulltext"
                included_stratum_a.append(clean_rec)
            else:
                clean_rec["triage_bucket"] = "include_high_confidence"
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
                if rec["_doi"] in gold_set:
                    killed_gold.append(
                        {"doi": rec["_doi"], "stage": "purposive_selection", "reason": f"{reason} (score={rec['_score']})"}
                    )
    else:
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

            total_kept = len(included_stratum_a) + len(included_stratum_b) + len(gray_zone_adjudicate)
            if not is_seed and total_kept >= eff_max:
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
                if rec["_doi"] in gold_set:
                    killed_gold.append(
                        {"doi": rec["_doi"], "stage": "rank_cutoff", "reason": f"{reason} (rank={rank_idx}, score={rec['_score']}, cap={eff_max})"}
                    )
                continue

            if not relevant and total_kept >= eff_min:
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
                if rec["_doi"] in gold_set:
                    killed_gold.append(
                        {"doi": rec["_doi"], "stage": "score_cutoff", "reason": f"{reason} (score={rec['_score']} <= min_score={min_score})"}
                    )
                if safe_stop_index is None and consecutive_irrelevant >= safe_patience:
                    safe_stop_index = rank_idx
                continue

            if is_seed:
                seeds_recalled += 1

            role = (
                "benchmark_comparator"
                if funnel_mode == "targeted_benchmark"
                else ("baseline_comparator" if funnel_mode == "targeted_comparator" else None)
            )
            clean_rec = _make_clean_rec(rec, rank_idx, role=role)
            g_reason = _gray_reason(rec)
            if g_reason is not None:
                clean_rec["triage_bucket"] = "gray_zone_adjudicate"
                clean_rec["triage_reason"] = g_reason
                gray_zone_adjudicate.append(clean_rec)
            elif _is_stratum_a(rec):
                clean_rec["triage_bucket"] = "include_high_confidence"
                clean_rec["stratum"] = "stratum_a_fulltext"
                included_stratum_a.append(clean_rec)
            else:
                clean_rec["triage_bucket"] = "include_high_confidence"
                clean_rec["stratum"] = "stratum_b_mapping_only"
                included_stratum_b.append(clean_rec)

    survived_gold = present_gold - {k["doi"] for k in killed_gold}
    gold_recall = round(len(survived_gold) / len(present_gold), 4) if present_gold else 1.0
    gold_errors: list[str] = []
    if killed_gold:
        for k in killed_gold:
            gold_errors.append(
                f"GOLD_SEED_DROPPED: '{k['doi']}' killed at {k['stage']} by {k['reason']}."
            )

    seed_recall = round(seeds_recalled / len(present_seeds), 3) if present_seeds else 1.0
    safe_stop_reached = (
        safe_stop_index is not None
        or (len(included_stratum_a) + len(included_stratum_b) + len(gray_zone_adjudicate)) >= eff_min
        and max_consecutive_irrelevant >= safe_patience
    )

    prisma_counts = {
        "schema_version": "0.3.0",
        "article_type": article_type,
        "retrieval_mode": funnel_mode,
        "identified": identified,
        "duplicates_removed": duplicates_removed,
        "records_screened": identified - duplicates_removed,
        "included_stratum_a": len(included_stratum_a),
        "included_stratum_b": len(included_stratum_b),
        "included_total": len(included_stratum_a) + len(included_stratum_b),
        "gray_zone_pending": len(gray_zone_adjudicate),
        "excluded_coded": len(excluded),
        "uncoded_dropped": 0,
        "exclusion_breakdown": dict(sorted(exclusion_breakdown.items())),
        "conservation_check": (
            f"({identified} - {duplicates_removed}) == "
            f"({len(included_stratum_a)} + {len(included_stratum_b)} + {len(gray_zone_adjudicate)} + {len(excluded)})"
        ),
    }

    ok_prisma, prisma_errors = verify_prisma_counts(prisma_counts)
    all_errors = prisma_errors + gold_errors
    ok = ok_prisma and not gold_errors
    prisma_counts["verdict"] = "PASS" if ok_prisma else "FAIL"
    prisma_counts["errors"] = prisma_errors

    funnel = {
        "schema_version": "0.3.0",
        "article_type": article_type,
        "retrieval_mode": funnel_mode,
        "verdict": "PASS" if ok else "FAIL",
        "gold_seed_calibration": {
            "configured": len(gold_set),
            "present_in_corpus": len(present_gold),
            "survived": len(survived_gold),
            "dropped": killed_gold,
            "recall": gold_recall,
            "verdict": "PASS" if not gold_errors else "FAIL",
        },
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
            "gray_zone_enabled": use_gray,
            "gray_low": eff_gray_low if use_gray else None,
            "gray_high": eff_gray_high if use_gray else None,
        },
        "prisma_counts": prisma_counts,
        "included_stratum_a": included_stratum_a,
        "included_stratum_b": included_stratum_b,
        "gray_zone_adjudicate": gray_zone_adjudicate,
        "excluded_coded": excluded,
        "errors": all_errors,
    }
    return funnel, prisma_counts, ok


def write_adjudication_csv(out_csv: Path, gray_records: list[dict[str, Any]]) -> None:
    import csv

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "record_id",
        "doi",
        "title",
        "year",
        "score",
        "triage_reason",
        "reviewer_a_decision",
        "reviewer_b_decision",
        "author_final_decision",
        "reason_code",
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for rec in gray_records:
            writer.writerow(
                {
                    "record_id": rec.get("record_id") or rec.get("doi") or "",
                    "doi": rec.get("doi") or "",
                    "title": rec.get("title") or "",
                    "year": rec.get("year") or "",
                    "score": rec.get("relevance_score", 0.0),
                    "triage_reason": rec.get("triage_reason") or "",
                    "reviewer_a_decision": "",
                    "reviewer_b_decision": "",
                    "author_final_decision": "",
                    "reason_code": "",
                }
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="screen_corpus_funnel.py",
        description=(
            "Context-adaptive TF-IDF+BM25 screening funnel with Gold-Seed Recall Calibration, "
            "3-bucket triage (include / gray-zone / exclude), Cohen's kappa adjudication "
            "reconciliation, and exact PRISMA conservation."
        ),
    )
    parser.add_argument("--input", type=Path, default=None, help="Input corpus JSON/JSONL.")
    parser.add_argument("--verify-prisma", type=Path, default=None, help="Verify an existing prisma_counts.json for exact conservation.")
    parser.add_argument(
        "--reconcile-adjudication",
        type=Path,
        default=None,
        help="Reconcile completed Reviewer A / B / Author CSV decisions into 04_screening_triage.json.",
    )
    parser.add_argument(
        "--funnel-in",
        type=Path,
        default=None,
        help="Base screening funnel JSON to merge with --reconcile-adjudication.",
    )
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
    parser.add_argument("--gold-seeds", default="", help="Comma-separated DOIs or JSON/TXT path for 100%% recall calibration.")
    parser.add_argument("--query", default="", help="Optional query text whose terms boost lexical relevance scoring.")
    parser.add_argument("--evidence-boundary", type=Path, default=None, help="Optional evidence_boundary.json supplying inclusion/exclusion terms.")
    parser.add_argument("--negative-terms", default="", help="Comma-separated negative exclusion terms.")
    parser.add_argument("--target-fit-min", type=int, default=None, help="Optional SAFE minimum target included pool.")
    parser.add_argument("--target-fit-max", type=int, default=None, help="Optional SAFE maximum target included pool.")
    parser.add_argument("--min-score", type=float, default=0.0, help="Minimum TF-IDF+BM25 relevance score threshold (default: 0.0).")
    parser.add_argument("--gray-low", type=float, default=None, help="Lower relevance score bound for gray-zone triage.")
    parser.add_argument("--gray-high", type=float, default=None, help="Upper relevance score bound for gray-zone triage.")
    parser.add_argument("--out-adjudication-csv", type=Path, default=None, help="Optional output CSV for gray-zone adjudication queue (e.g., discovery/05_adjudication_queue.csv).")
    parser.add_argument("--safe-patience", type=int, default=25, help="Consecutive irrelevant threshold for SAFE stop flag (default: 25).")
    parser.add_argument("--out-funnel", type=Path, default=Path("screening_funnel.json"), help="Output path for screening/triage JSON.")
    parser.add_argument("--out-prisma", type=Path, default=None, help="Output path for prisma_counts.json (defaults next to --out-funnel, never repo root unless --out-funnel is there).")
    args = parser.parse_args(argv)
    if args.out_prisma is None:
        args.out_prisma = args.out_funnel.parent / "prisma_counts.json"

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

    if args.reconcile_adjudication is not None:
        try:
            funnel, prisma_counts, ok = reconcile_adjudication(args.reconcile_adjudication, args.funnel_in)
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
                    "prisma_counts": prisma_counts,
                    "adjudication_reconciliation": funnel["adjudication_reconciliation"],
                },
                indent=2,
            )
        )
        return 0 if ok else 1

    if args.input is None:
        print("ERROR: --input, --verify-prisma, or --reconcile-adjudication is required.", file=sys.stderr)
        return 1

    try:
        raw_records = load_records(args.input)
        seed_dois, seed_terms = load_seeds(args.seeds, args.seed_dois, args.seed_concepts)
        if args.query.strip():
            seed_terms = list(seed_terms) + [args.query.strip()]
        neg_terms = [t.strip() for t in args.negative_terms.split(",") if t.strip()]
        if args.evidence_boundary is not None and args.evidence_boundary.is_file():
            eb = json.loads(args.evidence_boundary.read_text(encoding="utf-8"))
            if isinstance(eb, dict):
                for inc in eb.get("strict_confirmed_criteria") or []:
                    if str(inc).strip():
                        seed_terms.append(str(inc).strip())
                for exc_t in eb.get("opposite_question_exclusions") or []:
                    if str(exc_t).strip():
                        neg_terms.append(str(exc_t).strip())
        gold_seed_set = load_gold_seeds(args.gold_seeds)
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
            gold_seeds=gold_seed_set,
            gray_low=args.gray_low,
            gray_high=args.gray_high,
            enable_gray_zone=args.out_adjudication_csv is not None,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.out_adjudication_csv is not None:
        write_adjudication_csv(args.out_adjudication_csv, funnel["gray_zone_adjudicate"])

    args.out_funnel.parent.mkdir(parents=True, exist_ok=True)
    args.out_funnel.write_text(json.dumps(funnel, indent=2) + "\n", encoding="utf-8")
    args.out_prisma.parent.mkdir(parents=True, exist_ok=True)
    args.out_prisma.write_text(json.dumps(prisma_counts, indent=2) + "\n", encoding="utf-8")

    for e in funnel.get("errors", []):
        print(f"ERROR: {e}", file=sys.stderr)

    print(
        json.dumps(
            {
                "verdict": funnel["verdict"],
                "article_type": funnel["article_type"],
                "retrieval_mode": funnel["retrieval_mode"],
                "gold_seed_calibration": funnel["gold_seed_calibration"],
                "prisma_counts": prisma_counts,
                "safe_telemetry": funnel["safe_telemetry"],
            },
            indent=2,
        )
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
