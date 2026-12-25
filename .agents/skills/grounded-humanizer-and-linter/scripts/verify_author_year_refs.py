#!/usr/bin/env python3
"""Verify academic author-year inline citations and [@citekey] slots against a master reference pool."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)
DOI_FORMAT_RE = re.compile(r"^10\.\d{4,9}/[-._;()/:A-Z0-9]+$", re.IGNORECASE)

# Matches [@key1; @key2] (requires leading letter so NDCG@10 / Recall@10 / emails never match)
PANDOC_BLOCK_RE = re.compile(r"\[(@[A-Za-z][A-Za-z0-9_.:-]*(?:\s*;\s*@[A-Za-z][A-Za-z0-9_.:-]*)*)\]")
PANDOC_KEY_RE = re.compile(r"(?<![A-Za-z0-9_])@([A-Za-z][A-Za-z0-9_.:-]*)")

# Unicode Latin letters covering ASCII, Latin-1, Extended-A/B (e.g., Güneşdoğdu, Abacı), and Extended Additional
LATIN_UPPER = r"A-ZÀ-ÖØ-ÞĀ-İŒ-ŜŠ-ŬŮ-ŶŸ-ŹŻŽ"
LATIN_WORD = r"A-Za-zÀ-ÖØ-öø-ÿĀ-ɏḀ-ỿ"
PARTICLE_PAT = r"(?:(?:de\s+la|van\s+der|van\s+den|de|da|del|della|der|des|di|du|la|le|dos|das|van|von|bin|ibn|al|el)\s+)"
SURNAME_TOKEN_PAT = rf"[{LATIN_UPPER}][{LATIN_WORD}'-]+(?:\s+(?:{PARTICLE_PAT}[{LATIN_UPPER}][{LATIN_WORD}'-]+|[{LATIN_UPPER}][{LATIN_WORD}'-]+))*"
SURNAME_PAT = SURNAME_TOKEN_PAT
# Allow optional lowercase-leading nobiliary surname like "da Silva Gündel" or "van der Waals"
FULL_SURNAME_PAT = rf"(?:{PARTICLE_PAT})?{SURNAME_TOKEN_PAT}"
YEAR_PAT = r"(?:19|20)\d{2}[a-z]?"
SINGLE_AY_PAT = (
    rf"(?P<surname>{FULL_SURNAME_PAT})"
    rf"(?:\s+(?:et\s+al\.|(?:&|and)\s+{FULL_SURNAME_PAT}))?"
    rf",?\s+(?P<year>{YEAR_PAT})"
)
SINGLE_AY_RE = re.compile(rf"^{SINGLE_AY_PAT}$")
PAREN_GROUP_RE = re.compile(r"\(([^()\n]{5,320})\)")
NARRATIVE_AY_RE = re.compile(
    rf"(?<!\w)(?P<surname>{FULL_SURNAME_PAT})"
    rf"(?:\s+(?:et\s+al\.|(?:&|and)\s+{FULL_SURNAME_PAT}))?"
    rf"\s+\((?P<year>{YEAR_PAT})\)"
)
SUSPECT_AY_RE = re.compile(rf"^[{LATIN_WORD}][{LATIN_WORD}\s&.,'-]+,\s*(?:19|20)\d{{2}}[a-z]?$")
EXCLUSION_CONTEXT_RE = re.compile(
    r"\b(exclud\w*|unrelated|opposite[\s_-]question|keyword[\s_-]collision|not included|outside scope|out of scope|distinct from)\b",
    re.IGNORECASE,
)
NON_AUTHOR_WORDS = {
    "fig", "figure", "table", "section", "sec", "equation", "eq", "appendix",
    "march", "april", "june", "july", "august", "september", "october", "november", "december",
    "january", "february", "may", "since", "after", "before", "from", "circa", "model", "version",
    "europe", "pmc", "openalex", "pubmed", "scopus", "prisma", "consort", "data", "records", "trial",
    "trials", "mean", "median", "range", "total", "note", "source", "see", "e.g", "i.e", "cf",
    "peer-reviewed", "unique", "non-retracted", "preprints", "missing", "draft",
}
RETRACT_STATUS_TOKENS = {"retracted", "withdrawn", "disbanded", "excluded_retracted", "predatory_or_retracted_blocked"}
PREPRINT_DOI_PREFIXES = (
    "10.21203/rs.",
    "10.20944/preprints",
    "10.1101/",
    "10.26434/",
    "10.31219/",
    "10.48550/arxiv",
    "10.2139/ssrn",
)


def normalize_doi(raw: str) -> str:
    return DOI_PREFIX_RE.sub("", raw.strip()).strip().lower()


def _norm_surname(raw: str) -> str:
    import unicodedata
    folded = raw.strip().replace("ı", "i").replace("İ", "I")
    folded = "".join(ch for ch in unicodedata.normalize("NFKD", folded) if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", folded.lower())


def _norm_full_tag(raw: str) -> str:
    """Normalize a full author-year tag (e.g., '(Güneşdoğdu & Abacı, 2026)' or 'Güneşdoğdu & Abacı (2026)')."""
    import unicodedata
    s = raw.strip()
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1].strip()
    # Narrative form: "Author (2026a)" -> "Author, 2026a"
    s = re.sub(r"\s*\(\s*((?:19|20)\d{2}[a-z]?)\s*\)$", r", \1", s)
    s = s.replace("ı", "i").replace("İ", "I")
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"\band\b", "&", s)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s*,\s*", ", ", s)
    return s.strip()


def _extract_first_surname(rec: dict[str, Any]) -> str:
    tag = str(rec.get("author_year_tag") or "").strip().strip("()")
    if tag:
        head = tag.split(",", 1)[0].strip()
        head = re.sub(r"\s+(?:et\s+al\.|(?:&|and)\s+.+)$", "", head, flags=re.IGNORECASE).strip()
        if head:
            return head
    for k in ("first_author_surname", "first_author", "author"):
        val = str(rec.get(k) or "").strip()
        if val:
            if k == "first_author_surname":
                return val
            seg = re.split(r";|\band\b", val, maxsplit=1)[0].strip()
            if "," in seg:
                return seg.split(",", 1)[0].strip()
            return seg.split()[-1].strip()
    authors = rec.get("authors_list") or rec.get("authors") or []
    if isinstance(authors, list) and authors:
        first = str(authors[0].get("display_name") if isinstance(authors[0], dict) else authors[0]).strip()
        if "," in first:
            return first.split(",", 1)[0].strip()
        if first:
            return first.split()[-1].strip()
    return ""


def _norm_year(raw: Any, keep_suffix: bool = False) -> str:
    pat = r"((?:19|20)\d{2}[a-z]?)" if keep_suffix else r"((?:19|20)\d{2})"
    m = re.search(pat, str(raw or ""))
    return m.group(1) if m else ""


def load_master_pool(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Master reference pool not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            return [{str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k is not None} for row in csv.DictReader(fh)]
    text = path.read_text(encoding="utf-8")
    if suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    data = json.loads(text)
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("records"), list):
        return data["records"]
    raise ValueError("Master reference pool must be a CSV, JSONL, list JSON, or object with 'records'.")


def _is_blocked_source(rec: dict[str, Any]) -> tuple[bool, str]:
    if rec.get("is_retracted") is True or str(rec.get("is_retracted") or "").lower() in {"true", "1", "yes"}:
        return True, "retracted"
    if rec.get("retracted") is True or rec.get("withdrawn") is True or rec.get("disbanded") is True:
        return True, "retracted_or_disbanded"
    for k in ("status", "editorial_status", "retraction_status", "quality_tier", "stratum"):
        val = str(rec.get(k) or "").strip().lower().replace("-", "_").replace(" ", "_")
        if val in RETRACT_STATUS_TOKENS:
            return True, val
    return False, ""


def _is_preprint_source(rec: dict[str, Any], doi: str) -> bool:
    if rec.get("is_preprint") is True or str(rec.get("is_preprint") or "").lower() in {"true", "1", "yes"}:
        return True
    if doi and any(doi.startswith(p) for p in PREPRINT_DOI_PREFIXES):
        return True
    role = str(rec.get("evidence_role") or rec.get("study_type") or "").lower()
    return "preprint" in role


def extract_citations(text: str, suspects_out: list[str] | None = None) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    seen_spans: list[tuple[int, int]] = []

    def _overlaps(s: int, e: int) -> bool:
        return any(not (e <= a or s >= b) for a, b in seen_spans)

    def _context(start: int, end: int) -> str:
        left = max(0, start - 90)
        right = min(len(text), end + 90)
        return text[left:right]

    # 1. Pandoc [@citekey] slots
    for m in PANDOC_BLOCK_RE.finditer(text):
        seen_spans.append((m.start(), m.end()))
        ctx = _context(m.start(), m.end())
        for km in PANDOC_KEY_RE.finditer(m.group(1)):
            found.append(
                {
                    "kind": "citekey",
                    "raw": f"[@{km.group(1)}]",
                    "citekey": km.group(1),
                    "surname": "",
                    "year": "",
                    "year_full": "",
                    "pos": m.start(),
                    "context": ctx,
                }
            )

    # 2. Narrative citations: Smith et al. (2016), Lemus de la Cruz et al. (2022), Güneşdoğdu (2026)
    for m in NARRATIVE_AY_RE.finditer(text):
        if _overlaps(m.start(), m.end()):
            continue
        surname = m.group("surname").strip()
        if surname.split()[0].lower() in NON_AUTHOR_WORDS:
            continue
        seen_spans.append((m.start(), m.end()))
        found.append(
            {
                "kind": "author_year",
                "raw": m.group(0),
                "citekey": "",
                "surname": surname,
                "year": _norm_year(m.group("year"), keep_suffix=False),
                "year_full": _norm_year(m.group("year"), keep_suffix=True),
                "pos": m.start(),
                "context": _context(m.start(), m.end()),
            }
        )

    # 3. Parenthetical citations: (Yoon et al., 2020; Lemus de la Cruz et al., 2022; Güneşdoğdu & Abacı, 2026)
    for m in PAREN_GROUP_RE.finditer(text):
        if _overlaps(m.start(), m.end()):
            continue
        inner = m.group(1).strip()
        if not re.search(r"(?:19|20)\d{2}", inner):
            continue
        parts = [p.strip() for p in inner.split(";") if p.strip()]
        ctx = _context(m.start(), m.end())
        for part in parts:
            cleaned = re.sub(r"^(?:e\.g\.|see|cf\.|i\.e\.)\s*,?\s*", "", part, flags=re.IGNORECASE).strip()
            sm = SINGLE_AY_RE.match(cleaned)
            if not sm:
                # Guard against silently dropping citation-shaped parentheticals
                if suspects_out is not None and SUSPECT_AY_RE.match(cleaned):
                    first_tok = cleaned.split()[0].rstrip(",.").lower()
                    if first_tok not in NON_AUTHOR_WORDS and not cleaned.startswith("`"):
                        suspects_out.append(f"({cleaned})")
                continue
            surname = sm.group("surname").strip()
            if surname.split()[0].lower() in NON_AUTHOR_WORDS:
                continue
            found.append(
                {
                    "kind": "author_year",
                    "raw": f"({cleaned})",
                    "citekey": "",
                    "surname": surname,
                    "year": _norm_year(sm.group("year"), keep_suffix=False),
                    "year_full": _norm_year(sm.group("year"), keep_suffix=True),
                    "pos": m.start(),
                    "context": ctx,
                }
            )

    found.sort(key=lambda item: item["pos"])
    return found


def verify_citations(
    text: str,
    pool_records: list[dict[str, Any]],
    allow_no_doi: bool = False,
    discipline: str = "",
    allow_preprints: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    by_key: dict[str, dict[str, Any]] = {}
    by_tag_norm: dict[str, dict[str, Any]] = {}
    by_sy_full: dict[tuple[str, str], dict[str, Any]] = {}
    by_sy: dict[tuple[str, str], dict[str, Any]] = {}
    for rec in pool_records:
        ck = str(rec.get("citekey") or rec.get("record_id") or "").strip().lower()
        if ck:
            by_key[ck] = rec
        raw_tag = str(rec.get("author_year_tag") or "").strip()
        if raw_tag:
            by_tag_norm.setdefault(_norm_full_tag(raw_tag), rec)
        sy_name = _norm_surname(_extract_first_surname(rec))
        sy_year = _norm_year(rec.get("year"), keep_suffix=False)
        tag_year_full = _norm_year(raw_tag or rec.get("year"), keep_suffix=True)
        if sy_name and tag_year_full:
            by_sy_full.setdefault((sy_name, tag_year_full), rec)
        if sy_name and sy_year:
            by_sy.setdefault((sy_name, sy_year), rec)

    suspects: list[str] = []
    citations = extract_citations(text, suspects_out=suspects)
    errors: list[str] = []
    for sp in suspects:
        errors.append(f"UNPARSED_CITATION_SUSPECT: '{sp}' looks like an author-year citation but could not be parsed.")

    matched_checklist: list[dict[str, Any]] = []
    seen_checklist_keys: set[str] = set()
    unmatched: list[str] = []
    blocked_hits: list[str] = []
    preprint_hits: list[str] = []
    preprint_advisory: list[str] = []
    opposite_hits: list[str] = []
    no_doi_hits: list[str] = []

    for cit in citations:
        rec: dict[str, Any] | None = None
        if cit["kind"] == "citekey":
            rec = by_key.get(cit["citekey"].lower())
        else:
            ns = _norm_surname(cit["surname"])
            nt = _norm_full_tag(cit["raw"])
            rec = (
                by_tag_norm.get(nt)
                or by_sy_full.get((ns, cit["year_full"]))
                or by_sy.get((ns, cit["year"]))
            )

        if rec is None:
            unmatched.append(cit["raw"])
            errors.append(f"UNMATCHED_CITATION: {cit['raw']} not found in master reference pool.")
            continue

        doi = normalize_doi(str(rec.get("doi") or ""))
        if not doi or not DOI_FORMAT_RE.match(doi):
            if not allow_no_doi:
                no_doi_hits.append(cit["raw"])
                errors.append(f"MISSING_OR_INVALID_DOI: {cit['raw']} has invalid/missing DOI '{doi}'.")

        is_blocked, bad_reason = _is_blocked_source(rec)
        if is_blocked:
            blocked_hits.append(cit["raw"])
            errors.append(f"BLOCKED_SOURCE: {cit['raw']} maps to {bad_reason} record (doi='{doi}').")

        if _is_preprint_source(rec, doi) and not EXCLUSION_CONTEXT_RE.search(cit["context"]):
            is_cs_arxiv = doi.startswith("10.48550/arxiv") and (
                allow_preprints or discipline.strip().lower() in {"computational-ai", "computer-science"}
            )
            if is_cs_arxiv or (allow_preprints and not discipline.strip()):
                preprint_advisory.append(cit["raw"])
            elif allow_preprints:
                preprint_advisory.append(cit["raw"])
            else:
                preprint_hits.append(cit["raw"])
                errors.append(
                    f"PREPRINT_CITED_POSITIVE: {cit['raw']} maps to preprint record (doi='{doi}') and cannot be cited as primary efficacy evidence."
                )

        eb = str(rec.get("evidence_boundary") or "").strip().lower()
        if eb == "opposite_question_exclude":
            if not EXCLUSION_CONTEXT_RE.search(cit["context"]):
                opposite_hits.append(cit["raw"])
                errors.append(
                    f"OPPOSITE_QUESTION_CITED_POSITIVE: {cit['raw']} is tagged 'opposite_question_exclude' "
                    "and cannot be cited as positive evidence."
                )

        dedupe_id = doi or str(rec.get("citekey") or cit["raw"]).lower()
        if dedupe_id not in seen_checklist_keys:
            seen_checklist_keys.add(dedupe_id)
            tag = str(rec.get("author_year_tag") or cit["raw"]).strip()
            corr = rec.get("correction_flag") or rec.get("correction_flags") or ""
            if isinstance(corr, list):
                corr = ";".join(str(x) for x in corr)
            matched_checklist.append(
                {
                    "appearance_order": len(matched_checklist) + 1,
                    "author_year_tag": tag,
                    "doi": doi,
                    "doi_url": f"https://doi.org/{doi}" if doi else "",
                    "title": str(rec.get("title") or "").strip(),
                    "journal": str(rec.get("journal") or rec.get("venue") or "").strip(),
                    "year": _norm_year(rec.get("year")),
                    "evidence_boundary": eb or "unspecified",
                    "correction_flag": str(corr).strip(),
                }
            )

    report = {
        "schema_version": "0.1.0",
        "citations_extracted": len(citations),
        "unparsed_suspect_count": len(suspects),
        "unique_matched_records": len(matched_checklist),
        "unmatched_count": len(unmatched),
        "missing_doi_count": len(no_doi_hits),
        "blocked_source_count": len(blocked_hits),
        "preprint_violations": len(preprint_hits),
        "preprints_cited_advisory": len(preprint_advisory),
        "opposite_question_violations": len(opposite_hits),
        "discipline": discipline,
        "allow_no_doi": allow_no_doi,
        "allow_preprints": allow_preprints,
        "verdict": "PASS" if not errors else "FAIL",
        "errors": errors,
    }
    return report, matched_checklist, errors


def _detect_discipline_from_manifest(*paths: Path) -> str:
    for start in paths:
        cur = start.resolve().parent if start.is_file() or not start.is_dir() else start.resolve()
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


def write_mendeley_csv(out_csv: Path, rows: list[dict[str, Any]]) -> None:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "appearance_order",
        "author_year_tag",
        "doi",
        "doi_url",
        "title",
        "journal",
        "year",
        "evidence_boundary",
        "correction_flag",
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verify_author_year_refs.py",
        description=(
            "Audit inline author-year citations and [@citekey] slots against the verified "
            "master reference pool and emit mendeley_binding_checklist.csv in appearance order."
        ),
    )
    parser.add_argument("--input", required=True, type=Path, help="Drafted Markdown/QMD file.")
    parser.add_argument("--master-pool", required=True, type=Path, help="Master reference pool CSV/JSON/JSONL.")
    parser.add_argument("--discipline", default="", help="Optional discipline profile slug (auto-detected from nearby manifest.yaml when omitted).")
    parser.add_argument("--allow-preprints", action="store_true", help="Allow citing preprints as advisory evidence (default: CS/AI arXiv only).")
    parser.add_argument("--allow-no-doi", action="store_true", help="Allow matched pool records without a valid DOI.")
    parser.add_argument("--out-mendeley-csv", type=Path, default=None, help="Output path for mendeley_binding_checklist.csv.")
    parser.add_argument("--out-json", type=Path, default=None, help="Optional JSON report path.")
    args = parser.parse_args(argv)

    try:
        if not args.input.is_file():
            raise FileNotFoundError(f"Manuscript file not found: {args.input}")
        text = args.input.read_text(encoding="utf-8")
        pool = load_master_pool(args.master_pool)
        eff_disc = args.discipline.strip().lower() or _detect_discipline_from_manifest(args.input, args.master_pool)
        report, checklist, errors = verify_citations(
            text,
            pool,
            allow_no_doi=args.allow_no_doi,
            discipline=eff_disc,
            allow_preprints=args.allow_preprints,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.out_mendeley_csv is not None:
        write_mendeley_csv(args.out_mendeley_csv, checklist)

    out_text = json.dumps(report, indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(out_text + "\n", encoding="utf-8")

    for err in errors:
        print(f"ERROR: {err}", file=sys.stderr)
    print(out_text)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
