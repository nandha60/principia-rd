#!/usr/bin/env python3
"""Build or validate 70-100 LeapSpace-ready subsection questions with length and redundancy gates."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

EVIDENCE_ANGLES: tuple[str, ...] = (
    "mechanism",
    "comparison",
    "contradiction_null",
    "field_translation",
    "control_biosafety",
)

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "into", "their", "using", "based", "via",
    "what", "which", "how", "does", "when", "where", "who", "why", "under", "over",
    "across", "between", "within", "about", "against", "than", "more", "most",
    "studies", "study", "evidence", "primary", "reported", "compare", "compared",
}

TOKEN_RE = re.compile(r"[a-z0-9]{2,}")

ANGLE_TEMPLATES: dict[str, str] = {
    "mechanism": "For {title} ({sec}), what primary mechanistic pathways govern {kw} under {strict}?",
    "comparison": "In {title} ({sec}), how do competing designs for {kw} compare quantitatively on performance and reproducibility?",
    "contradiction_null": "Within {title} ({sec}), where do primary studies report null, inconsistent, or conflicting outcomes for {kw}?",
    "field_translation": "For {title} ({sec}), how well do lab/bench outcomes on {kw} translate to field, pilot, or real-world conditions?",
    "control_biosafety": "In {title} ({sec}), do primary studies on {kw} include {ctrl} and report biosafety, residue, or adverse-effect bounds?",
    "benchmark_reproducibility": "For {title} ({sec}), do evaluations of {kw} report deterministic seeds, dataset splits/hashes, and leakage audits?",
    "ablation_generalization": "In {title} ({sec}), do primary studies on {kw} include {ctrl} with ablations and out-of-domain generalization tests?",
    "clinical_translation": "For {title} ({sec}), how well do surrogate or trial outcomes on {kw} translate across diverse clinical populations?",
    "bias_safety_controls": "In {title} ({sec}), do trials on {kw} include {ctrl} and report blinding, ITT handling, and adverse-event safety bounds?",
    "scaleup_durability": "For {title} ({sec}), how well do bench formulations of {kw} maintain durability and performance under scale-up conditions?",
    "characterization_controls": "In {title} ({sec}), do primary studies on {kw} include {ctrl} with multi-modal characterization and batch purity provenance?",
}

DISCIPLINE_ANGLE_SETS: dict[str, tuple[str, ...]] = {
    "computational-ai": ("mechanism", "comparison", "contradiction_null", "benchmark_reproducibility", "ablation_generalization"),
    "computer-science": ("mechanism", "comparison", "contradiction_null", "benchmark_reproducibility", "ablation_generalization"),
    "life-medical": ("mechanism", "comparison", "contradiction_null", "clinical_translation", "bias_safety_controls"),
    "materials-chemical": ("mechanism", "comparison", "contradiction_null", "scaleup_durability", "characterization_controls"),
    "physical-engineering": ("mechanism", "comparison", "contradiction_null", "scaleup_durability", "characterization_controls"),
    "agricultural-nanobiotechnology": ("mechanism", "comparison", "contradiction_null", "field_translation", "control_biosafety"),
}
DEFAULT_ANGLES: tuple[str, ...] = ("mechanism", "comparison", "contradiction_null", "field_translation", "control_biosafety")


def _tokenize(text: str) -> set[str]:
    return {t for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS}


def jaccard_similarity(text_a: str, text_b: str) -> float:
    ta = _tokenize(text_a)
    tb = _tokenize(text_b)
    if not ta and not tb:
        return 1.0
    if not ta or not tb:
        return 0.0
    return round(len(ta & tb) / len(ta | tb), 4)


def _parse_simple_yaml_outline(text: str) -> dict[str, Any]:
    """Minimal stdlib YAML parser for outline files (sections list)."""
    sections: list[dict[str, Any]] = []
    cur_sec: dict[str, Any] | None = None
    in_questions = False
    in_keywords = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m_sec = re.match(r'^\s*-\s*section_id:\s*"?([^"]+)"?\s*$', raw)
        if m_sec:
            cur_sec = {"section_id": m_sec.group(1).strip(), "title": "", "keywords": [], "questions": []}
            sections.append(cur_sec)
            in_questions = False
            in_keywords = False
            continue
        if cur_sec is None:
            continue
        m_title = re.match(r'^\s*title:\s*"?([^"]+)"?\s*$', raw)
        if m_title:
            cur_sec["title"] = m_title.group(1).strip()
            in_questions = False
            in_keywords = False
            continue
        if re.match(r"^\s*keywords:\s*$", raw):
            in_keywords = True
            in_questions = False
            continue
        if re.match(r"^\s*questions:\s*$", raw):
            in_questions = True
            in_keywords = False
            continue
        m_kw_inline = re.match(r"^\s*keywords:\s*\[(.*)\]\s*$", raw)
        if m_kw_inline:
            cur_sec["keywords"] = [
                it.strip().strip('"').strip("'") for it in m_kw_inline.group(1).split(",") if it.strip()
            ]
            continue
        m_item = re.match(r'^\s*-\s*"?(.*?)"?\s*$', raw)
        if m_item:
            val = m_item.group(1).strip()
            if in_questions and val:
                cur_sec["questions"].append(val)
            elif in_keywords and val:
                cur_sec["keywords"].append(val)
    return {"sections": sections}


def load_outline(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Outline file not found: {path}")
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError(f"Outline file is empty: {path}")
    if path.suffix.lower() in {".yaml", ".yml"}:
        data = _parse_simple_yaml_outline(text)
    else:
        data = json.loads(text)
    if isinstance(data, list):
        data = {"sections": data}
    if not isinstance(data, dict) or not isinstance(data.get("sections"), list) or not data["sections"]:
        raise ValueError("Outline must define a non-empty 'sections' list.")
    return data


def load_evidence_boundary(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    if not path.is_file():
        raise FileNotFoundError(f"Evidence boundary file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Evidence boundary JSON must be an object.")
    return data


def _shorten_to_limit(text: str, max_chars: int) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    if max_chars <= 4:
        return cleaned[:max_chars]
    cut = cleaned[: max_chars - 1].rsplit(" ", 1)[0].rstrip(",;:-")
    # Balance any unclosed parenthesis introduced by trimming
    if cut.count("(") > cut.count(")"):
        cut = cut.rsplit("(", 1)[0].rstrip(",;:- ")
    return (cut if cut else cleaned[: max_chars - 1]) + "?"


def _distill_criterion_phrase(raw: str, max_len: int = 64) -> str:
    """Extract a clean short clause from a prose boundary criterion without mid-word cuts."""
    # Drop parenthetical examples first to keep generated questions crisp
    text = re.sub(r"\([^)]*\)", "", str(raw)).strip()
    text = re.sub(r"\s+", " ", text).rstrip(".")
    # Take first clause before semicolon, colon, em-dash, or comma
    clause = re.split(r"[;:\u2014]|,\s+", text, maxsplit=1)[0].strip()
    if not clause:
        clause = text
    if len(clause) <= max_len:
        return clause
    cut = clause[:max_len].rsplit(" ", 1)[0].rstrip(",;:-")
    if cut.count("(") > cut.count(")"):
        cut = cut.rsplit("(", 1)[0].rstrip(",;:- ")
    return cut or clause[:max_len]


def _validate_boundary_phrase(boundary: dict[str, Any] | None) -> tuple[str, str]:
    if not boundary:
        return "verified primary criteria", "matched vehicle/comparator controls"
    strict_list = [str(x).strip() for x in (boundary.get("strict_confirmed_criteria") or []) if str(x).strip()]
    ctrl_list = [str(x).strip() for x in (boundary.get("control_equivalence_checks") or []) if str(x).strip()]
    strict_phrase = _distill_criterion_phrase(strict_list[0]) if strict_list else "verified primary criteria"
    ctrl_phrase = _distill_criterion_phrase(ctrl_list[0]) if ctrl_list else "matched vehicle/comparator controls"
    return strict_phrase, ctrl_phrase


def build_question_matrix(
    outline: dict[str, Any],
    boundary: dict[str, Any] | None = None,
    target_count: int = 70,
    max_chars: int = 500,
    max_similarity: float = 0.60,
    batch_size: int = 8,
    prune_duplicates: bool = False,
    discipline: str = "",
) -> tuple[dict[str, Any], list[str]]:
    if max_chars < 20:
        raise ValueError("max_chars must be >= 20.")
    if not (0.0 < max_similarity <= 1.0):
        raise ValueError("max_similarity must be in (0.0, 1.0].")
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1.")

    active_angles = DISCIPLINE_ANGLE_SETS.get(discipline.strip().lower(), DEFAULT_ANGLES)
    valid_angles = set(active_angles) | set(ANGLE_TEMPLATES.keys())

    sections = outline["sections"]
    strict_phrase, ctrl_phrase = _validate_boundary_phrase(boundary)

    raw_questions: list[dict[str, Any]] = []
    explicit_mode = any(bool(sec.get("questions")) for sec in sections if isinstance(sec, dict))

    if explicit_mode:
        for sec in sections:
            if not isinstance(sec, dict):
                continue
            sid = str(sec.get("section_id") or sec.get("id") or "0").strip()
            for idx, q_item in enumerate(sec.get("questions") or []):
                if isinstance(q_item, str):
                    q_text = re.sub(r"\s+", " ", q_item).strip()
                    angle = active_angles[idx % len(active_angles)]
                elif isinstance(q_item, dict):
                    q_text = re.sub(r"\s+", " ", str(q_item.get("question") or q_item.get("text") or "")).strip()
                    angle = str(q_item.get("evidence_angle") or active_angles[idx % len(active_angles)]).strip()
                else:
                    continue
                if not q_text:
                    continue
                if angle not in valid_angles:
                    angle = active_angles[idx % len(active_angles)]
                raw_questions.append({"section_id": sid, "question": q_text, "evidence_angle": angle})
    else:
        n_sec = len(sections)
        base_per_sec = max(1, target_count // n_sec)
        remainder = max(0, target_count - base_per_sec * n_sec)
        qualifiers = (
            "across formulation classes",
            "under UV or thermal stress",
            "for dose-response durability",
            "by particle size or release rate",
            "across target host or substrate types",
            "over multi-cycle aging",
            "relative to conventional benchmarks",
            "across environmental pH and humidity",
            "with standardized extraction protocols",
            "across independent study cohorts",
        )
        for s_idx, sec in enumerate(sections):
            sid = str(sec.get("section_id") or sec.get("id") or f"{s_idx+1}").strip()
            title = str(sec.get("title") or f"Section {sid}").strip()
            kws = [str(k).strip() for k in (sec.get("keywords") or []) if str(k).strip()]
            if not kws:
                kws = [title]
            quota = base_per_sec + (1 if s_idx < remainder else 0)
            for q_idx in range(quota):
                angle = active_angles[q_idx % len(active_angles)]
                kw = kws[q_idx % len(kws)]
                qual = qualifiers[(q_idx // len(active_angles)) % len(qualifiers)]
                template = ANGLE_TEMPLATES[angle]
                q_raw = template.format(
                    title=title,
                    sec=sid,
                    kw=f"{kw} {qual}",
                    strict=strict_phrase,
                    ctrl=ctrl_phrase,
                )
                q_text = _shorten_to_limit(q_raw, max_chars)
                raw_questions.append({"section_id": sid, "question": q_text, "evidence_angle": angle})

    errors: list[str] = []
    over_limit: list[dict[str, Any]] = []
    for idx, q in enumerate(raw_questions, start=1):
        char_len = len(q["question"])
        q["char_count"] = char_len
        if char_len > max_chars:
            over_limit.append({"index": idx, "section_id": q["section_id"], "char_count": char_len, "max_chars": max_chars})
            errors.append(
                f"MAX_CHARS_EXCEEDED: section '{q['section_id']}' question #{idx} has {char_len} chars (> {max_chars})."
            )

    # Pairwise redundancy / Jaccard similarity check
    kept: list[dict[str, Any]] = []
    pruned: list[dict[str, Any]] = []
    flagged_pairs: list[dict[str, Any]] = []

    for cand_idx, cand in enumerate(raw_questions, start=1):
        dup_of: tuple[int, float] | None = None
        for kept_idx, prev in enumerate(kept, start=1):
            sim = jaccard_similarity(cand["question"], prev["question"])
            if sim >= max_similarity:
                dup_of = (kept_idx, sim)
                flagged_pairs.append(
                    {
                        "kept_index": kept_idx,
                        "kept_section": prev["section_id"],
                        "candidate_index": cand_idx,
                        "candidate_section": cand["section_id"],
                        "similarity": sim,
                        "pruned": prune_duplicates,
                    }
                )
                break
        if dup_of is not None:
            if prune_duplicates:
                pruned.append(
                    {
                        "section_id": cand["section_id"],
                        "question": cand["question"],
                        "similarity": dup_of[1],
                        "duplicate_of_index": dup_of[0],
                    }
                )
                continue
            errors.append(
                f"REDUNDANT_QUESTION: section '{cand['section_id']}' question #{cand_idx} "
                f"has similarity {dup_of[1]} >= {max_similarity} with kept question #{dup_of[0]}."
            )
        kept.append(cand)

    final_questions: list[dict[str, Any]] = []
    batches: dict[str, list[str]] = {}
    angle_counts: dict[str, int] = {a: 0 for a in EVIDENCE_ANGLES}
    for i, item in enumerate(kept, start=1):
        qid = f"Q{i:03d}"
        bid = f"B{((i - 1) // batch_size) + 1:02d}"
        angle_counts[item["evidence_angle"]] = angle_counts.get(item["evidence_angle"], 0) + 1
        rec = {
            "question_id": qid,
            "batch_id": bid,
            "section_id": item["section_id"],
            "evidence_angle": item["evidence_angle"],
            "char_count": len(item["question"]),
            "question": item["question"],
        }
        final_questions.append(rec)
        batches.setdefault(bid, []).append(qid)

    matrix = {
        "schema_version": "0.1.0",
        "mode": "validate_explicit" if explicit_mode else "generate_from_outline",
        "max_chars": max_chars,
        "max_similarity": max_similarity,
        "batch_size": batch_size,
        "target_count": target_count,
        "evidence_boundary_loaded": boundary is not None,
        "counts": {
            "raw_questions": len(raw_questions),
            "kept_questions": len(final_questions),
            "pruned_duplicates": len(pruned),
            "flagged_pairs": len(flagged_pairs),
            "over_max_chars": len(over_limit),
            "batches": len(batches),
            "angle_breakdown": angle_counts,
        },
        "over_limit": over_limit,
        "flagged_duplicate_pairs": flagged_pairs,
        "pruned_duplicates": pruned,
        "batches": [{"batch_id": bid, "question_ids": qids} for bid, qids in batches.items()],
        "questions": final_questions,
        "verdict": "PASS" if not errors else "FAIL",
        "errors": errors,
    }
    return matrix, errors


def write_batch_csv(out_csv: Path, questions: list[dict[str, Any]]) -> None:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["batch_id", "question_id", "section_id", "evidence_angle", "char_count", "question"],
        )
        writer.writeheader()
        writer.writerows(questions)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="question_matrix_builder.py",
        description=(
            "Generate or validate 70-100 subsection research questions enforcing LeapSpace "
            "<=500-character limits, Jaccard redundancy checks, 5-10 question batches, and evidence-angle tags."
        ),
    )
    parser.add_argument("--outline", required=True, type=Path, help="Input outline JSON or YAML with numbered sections.")
    parser.add_argument("--evidence-boundary", type=Path, default=None, help="Optional evidence-boundary JSON.")
    parser.add_argument("--target-count", type=int, default=70, help="Target question count in generation mode (default: 70).")
    parser.add_argument("--max-chars", type=int, default=500, help="Maximum question length in characters (default: 500).")
    parser.add_argument("--max-similarity", type=float, default=0.60, help="Jaccard token-overlap ceiling (default: 0.60).")
    parser.add_argument("--batch-size", type=int, default=8, help="Questions per anti-bloat batch (default: 8).")
    parser.add_argument("--discipline", default="", help="Optional discipline profile slug adapting question angles (e.g., computational-ai, life-medical, materials-chemical).")
    parser.add_argument("--prune-duplicates", action="store_true", help="Drop redundant questions >= max-similarity instead of failing.")
    parser.add_argument("--out-json", type=Path, default=None, help="Output JSON path (e.g., discovery/01_question_matrix.json).")
    parser.add_argument("--out-csv", type=Path, default=None, help="Output LeapSpace-ready CSV batch path.")
    parser.add_argument("--stdout-json", action="store_true", help="Emit full JSON to stdout even when --out-json is written.")
    args = parser.parse_args(argv)

    try:
        outline = load_outline(args.outline)
        boundary = load_evidence_boundary(args.evidence_boundary)
        matrix, errors = build_question_matrix(
            outline=outline,
            boundary=boundary,
            target_count=args.target_count,
            max_chars=args.max_chars,
            max_similarity=args.max_similarity,
            batch_size=args.batch_size,
            prune_duplicates=args.prune_duplicates,
            discipline=args.discipline,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    text_out = json.dumps(matrix, indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(text_out + "\n", encoding="utf-8")
    if args.out_csv is not None:
        write_batch_csv(args.out_csv, matrix["questions"])

    for err in errors:
        print(f"ERROR: {err}", file=sys.stderr)
    if args.out_json is not None and not args.stdout_json:
        summary = {
            "schema_version": matrix["schema_version"],
            "mode": matrix["mode"],
            "counts": matrix["counts"],
            "verdict": matrix["verdict"],
            "out_json": args.out_json.as_posix(),
            "errors_count": len(errors),
        }
        if args.out_csv is not None:
            summary["out_csv"] = args.out_csv.as_posix()
        print(json.dumps(summary, indent=2))
    else:
        print(text_out)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
