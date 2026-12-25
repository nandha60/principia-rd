#!/usr/bin/env python3
"""Ingest alternative author workflow strategy inputs: Zettelkasten atomic notes or Whitesides figures-first assets."""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)
HTML_TAG_RE = re.compile(r"</?[A-Za-z][A-Za-z0-9:-]*(?:\s+[^<>]*)?/?>")
TRAILING_INITIALS_RE = re.compile(r"^[A-Z]{1,4}\.?$")
NOBILIARY_PARTICLES = {"de", "da", "del", "della", "der", "des", "di", "du", "la", "le", "dos", "das", "van", "von", "bin", "ibn", "al", "el"}
DISPLAY_EXTS = {".png", ".svg", ".pdf", ".csv", ".tsv", ".md"}


def clean_html_text(raw: Any) -> str:
    if raw is None:
        return ""
    out = str(raw)
    for _ in range(3):
        unescaped = html.unescape(out)
        if unescaped == out:
            break
        out = unescaped
    out = HTML_TAG_RE.sub(" ", out).replace("\u00a0", " ")
    return re.sub(r"\s+", " ", out).strip()


MASTER_FIELDS = [
    "citekey",
    "author_year_tag",
    "doi",
    "title",
    "journal",
    "year",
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
    "page",
    "quote_snippet",
    "exclusion_code",
]


def normalize_doi(raw: str) -> str:
    return DOI_PREFIX_RE.sub("", raw.strip()).strip().lower()


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Parse minimal YAML frontmatter from a Markdown atomic note using stdlib only."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, text

    meta: dict[str, Any] = {}
    cur_list_key: str | None = None
    for raw in lines[1:end_idx]:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m_item = re.match(r"^\s*-\s+(.+)$", raw)
        if m_item and cur_list_key is not None:
            meta.setdefault(cur_list_key, []).append(m_item.group(1).strip().strip('"').strip("'"))
            continue
        m_kv = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", raw)
        if not m_kv:
            continue
        key = m_kv.group(1).strip().lower()
        val = m_kv.group(2).strip()
        if val == "":
            meta[key] = []
            cur_list_key = key
        elif val.startswith("[") and val.endswith("]"):
            inner = val[1:-1].strip()
            meta[key] = [it.strip().strip('"').strip("'") for it in inner.split(",") if it.strip()] if inner else []
            cur_list_key = None
        else:
            meta[key] = val.strip('"').strip("'")
            cur_list_key = None

    body = "\n".join(lines[end_idx + 1 :]).strip()
    return meta, body


def _parse_surname_from_string(raw: str) -> str:
    cleaned = clean_html_text(raw)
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


def _authors_list(authors_val: Any) -> list[str]:
    if isinstance(authors_val, list):
        return [clean_html_text(a) for a in authors_val if clean_html_text(a)]
    if isinstance(authors_val, str) and authors_val.strip():
        return [clean_html_text(a) for a in re.split(r";|\band\b", authors_val.strip()) if clean_html_text(a)]
    return []


def _first_surname(authors_val: Any) -> str:
    al = _authors_list(authors_val)
    return _parse_surname_from_string(al[0]) if al else "Unknown"


def _author_count(authors_val: Any) -> int:
    return max(1, len(_authors_list(authors_val)))


def _make_author_year_tag(authors_val: Any, year: str) -> str:
    al = _authors_list(authors_val)
    if not al:
        return f"(Unknown, {year})"
    s1 = _parse_surname_from_string(al[0])
    if len(al) == 1:
        return f"({s1}, {year})"
    if len(al) == 2:
        s2 = _parse_surname_from_string(al[1])
        return f"({s1} & {s2}, {year})"
    return f"({s1} et al., {year})"


def _disambiguate_author_year_tags(records: list[dict[str, Any]]) -> None:
    counts = Counter(str(r.get("author_year_tag") or "") for r in records)
    seen: dict[str, int] = defaultdict(int)
    for r in records:
        tag = str(r.get("author_year_tag") or "")
        if counts.get(tag, 0) > 1 and tag.endswith(")"):
            idx = seen[tag]
            seen[tag] += 1
            suffix = chr(ord("a") + (idx % 26))
            r["author_year_tag"] = f"{tag[:-1]}{suffix})"


def _make_citekey(authors_val: Any, year: str, title: str, used: set[str]) -> str:
    import unicodedata
    folded = _first_surname(authors_val).replace("ı", "i").replace("İ", "I")
    folded = "".join(ch for ch in unicodedata.normalize("NFKD", folded) if not unicodedata.combining(ch))
    surname_slug = re.sub(r"[^a-z0-9]", "", folded.lower()) or "anon"
    words = [w for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in {"the", "a", "an", "of", "in", "on", "for", "and", "to", "with"}]
    kw = words[0][:12] if words else "note"
    base = f"{surname_slug}{year}{kw}"
    key = base
    idx = 1
    while key.lower() in used:
        idx += 1
        key = f"{base}_{idx}"
    used.add(key.lower())
    return key


def _extract_quote_snippet(body: str) -> str:
    bq_lines = [ln.lstrip("> ").strip() for ln in body.splitlines() if ln.strip().startswith(">")]
    if bq_lines:
        return " ".join(bq_lines)[:400]
    cleaned = re.sub(r"\s+", " ", body).strip()
    return cleaned[:400]


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            flat = {}
            for k in fieldnames:
                v = row.get(k, "")
                flat[k] = ";".join(str(x) for x in v) if isinstance(v, list) else v
            writer.writerow(flat)


def run_atomic_notes(
    input_dir: Path,
    out_master: Path,
    out_sections_dir: Path | None = None,
) -> tuple[dict[str, Any], list[str]]:
    if not input_dir.is_dir():
        raise FileNotFoundError(f"Atomic notes directory not found: {input_dir}")
    note_files = sorted(p for p in input_dir.rglob("*.md") if p.is_file())
    if not note_files:
        raise ValueError(f"Atomic notes directory is empty (zero .md files): {input_dir}")

    errors: list[str] = []
    used_keys: set[str] = set()
    records: list[dict[str, Any]] = []
    sections_map: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for nf in note_files:
        meta, body = _parse_frontmatter(nf.read_text(encoding="utf-8"))
        title = clean_html_text(meta.get("title") or "")
        year_raw = str(meta.get("year") or "").strip()
        if not title or not re.match(r"^(?:19|20)\d{2}$", year_raw):
            errors.append(
                f"INVALID_ATOMIC_NOTE: '{nf.name}' missing required frontmatter 'title' or 4-digit 'year'."
            )
            continue

        authors_val = meta.get("authors") or meta.get("author") or []
        doi = normalize_doi(str(meta.get("doi") or ""))
        sec = str(meta.get("section_id") or meta.get("primary_section") or "general").strip()
        raw_cross = meta.get("cross_section_tags") or []
        if isinstance(raw_cross, str):
            cross_tags = [t.strip() for t in re.split(r"[;,|]", raw_cross) if t.strip() and t.strip() != sec]
        else:
            cross_tags = [str(t).strip() for t in raw_cross if str(t).strip() and str(t).strip() != sec]

        eb = str(meta.get("evidence_boundary") or "strict_confirmed").strip()
        if eb not in {"strict_confirmed", "adjacent_context", "opposite_question_exclude"}:
            eb = "adjacent_context"

        poa = clean_html_text(meta.get("principle_of_action") or "")
        page = str(meta.get("page") or "").strip()
        quote = clean_html_text(_extract_quote_snippet(body))
        ck = str(meta.get("citekey") or "").strip() or _make_citekey(authors_val, year_raw, title, used_keys)
        if ck.lower() not in used_keys:
            used_keys.add(ck.lower())
        ay_tag = _make_author_year_tag(authors_val, year_raw)

        rec = {
            "citekey": ck,
            "author_year_tag": ay_tag,
            "doi": doi,
            "title": title,
            "journal": clean_html_text(meta.get("journal") or meta.get("venue") or ""),
            "year": int(year_raw),
            "evidence_role": str(meta.get("evidence_role") or "primary_evidence").strip(),
            "evidence_boundary": eb,
            "quality_tier": str(meta.get("quality_tier") or "Q1_Q2_verified").strip(),
            "internal_contradiction_flag": str(meta.get("internal_contradiction_flag") or "").lower() in {"true", "1", "yes"},
            "internal_contradiction_note": str(meta.get("internal_contradiction_note") or "").strip(),
            "control_equivalence_gap": str(meta.get("control_equivalence_gap") or "").lower() in {"true", "1", "yes"},
            "control_equivalence_note": str(meta.get("control_equivalence_note") or "").strip(),
            "correction_flag": str(meta.get("correction_flag") or "").strip(),
            "is_retracted": str(meta.get("is_retracted") or "").lower() in {"true", "1", "yes"},
            "primary_section": sec,
            "cross_section_tags": cross_tags,
            "principle_of_action": poa,
            "mechanism_group": poa,
            "page": page,
            "quote_snippet": quote,
            "exclusion_code": "EXCL_OPPOSITE_QUESTION" if eb == "opposite_question_exclude" else "",
        }
        records.append(rec)
        sections_map[sec].append(rec)

    if errors:
        return {"mode": "atomic-notes", "verdict": "FAIL", "notes_scanned": len(note_files), "errors": errors}, errors

    _disambiguate_author_year_tags(records)
    out_master.mkdir(parents=True, exist_ok=True)
    summary = {
        "mode": "atomic-notes",
        "notes_scanned": len(note_files),
        "unique_records": len(records),
        "sections": sorted(sections_map.keys()),
        "verdict": "PASS",
        "errors": [],
    }
    (out_master / "master_reference_pool.json").write_text(
        json.dumps({"schema_version": "0.1.0", "summary": summary, "records": records}, indent=2) + "\n",
        encoding="utf-8",
    )
    _write_csv(out_master / "master_reference_pool.csv", records, MASTER_FIELDS)

    if out_sections_dir is not None:
        out_sections_dir.mkdir(parents=True, exist_ok=True)
        for sec, rows in sorted(sections_map.items()):
            slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", sec)
            _write_csv(out_sections_dir / f"section_{slug}.csv", rows, MASTER_FIELDS)
            md_lines = [
                f"# Atomic Notes Cluster — Section `{sec}`",
                "",
                "| Author-Year | Page | Boundary | Principle of Action | Quote Snippet |",
                "| --- | --- | --- | --- | --- |",
            ]
            for r in rows:
                snip = r["quote_snippet"].replace("|", "/")[:100]
                md_lines.append(
                    f"| {r['author_year_tag']} | `{r['page'] or '—'}` | `{r['evidence_boundary']}` | "
                    f"`{r['principle_of_action'] or '—'}` | {snip} |"
                )
            md_lines.append("")
            (out_sections_dir / f"section_{slug}.md").write_text("\n".join(md_lines), encoding="utf-8")

    return summary, []


def run_figures_first(
    figures_dir: Path,
    out_outline: Path,
    out_md: Path,
    raw_data_dir: Path | None = None,
    tables_dir: Path | None = None,
) -> tuple[dict[str, Any], list[str]]:
    if not figures_dir.is_dir():
        raise FileNotFoundError(f"Figures directory not found: {figures_dir}")

    scan_dirs: list[Path] = [figures_dir]
    if tables_dir is not None:
        if not tables_dir.is_dir():
            raise FileNotFoundError(f"Tables directory not found: {tables_dir}")
        scan_dirs.append(tables_dir)
    elif figures_dir.name == "figures" and (figures_dir.parent / "tables").is_dir():
        scan_dirs.append(figures_dir.parent / "tables")

    seen_paths: set[Path] = set()
    assets: list[dict[str, Any]] = []
    for d in scan_dirs:
        for p in sorted(d.rglob("*")):
            rp = p.resolve()
            if p.is_file() and p.suffix.lower() in DISPLAY_EXTS and rp not in seen_paths:
                seen_paths.add(rp)
                is_table = p.suffix.lower() in {".csv", ".tsv", ".md"} or d.name == "tables"
                assets.append(
                    {
                        "asset_id": f"DISP-{len(assets)+1:02d}",
                        "kind": "table" if is_table else "figure",
                        "filename": p.name,
                        "path": p.as_posix(),
                        "ext": p.suffix.lower(),
                    }
                )
    if not assets:
        raise ValueError(f"No display assets ({sorted(DISPLAY_EXTS)}) found in {figures_dir}.")

    raw_files: list[str] = []
    if raw_data_dir is not None and raw_data_dir.is_dir():
        raw_files = sorted(
            p.as_posix() for p in raw_data_dir.rglob("*") if p.is_file() and not p.name.startswith(".")
        )

    sections = [
        {"section_id": "2", "title": "Methods (Experimental / Computational Protocol)", "slots": [f"Protocol supporting {a['asset_id']} ({a['filename']})" for a in assets]},
        {"section_id": "3", "title": "Results (Display-Anchored Core Findings)", "slots": [f"Present quantitative findings from {a['asset_id']} ({a['filename']})" for a in assets]},
        {"section_id": "4", "title": "Discussion (Mechanisms, Comparators & Limits)", "slots": [f"Interpret mechanism, controls, and limits for {a['asset_id']} ({a['filename']})" for a in assets]},
        {"section_id": "1", "title": "Introduction (Draft Last — Problem Gap & Rationale)", "slots": ["Frame specific bottleneck motivated by locked Results display items"]},
        {"section_id": "0", "title": "Abstract (Draft Last — Verified Headline Numbers)", "slots": ["Summarize verified key metrics only after Sections 2-4 pass parity checks"]},
    ]

    outline = {
        "schema_version": "0.1.0",
        "strategy": "figures-first-empirical",
        "drafting_order": ["2", "3", "4", "1", "0"],
        "requires_70_question_matrix": False,
        "display_assets_count": len(assets),
        "raw_data_files_count": len(raw_files),
        "display_assets": assets,
        "raw_data_files": raw_files,
        "sections": sections,
        "verdict": "PASS",
    }

    out_outline.parent.mkdir(parents=True, exist_ok=True)
    out_outline.write_text(json.dumps(outline, indent=2) + "\n", encoding="utf-8")

    md_lines = [
        "# Whitesides Figures-First Skeletal Outline",
        "",
        "> Strategy: `figures-first-empirical` — draft **Methods -> Results -> Discussion -> Introduction -> Abstract**.",
        "> No 70-question literature matrix is required for locked empirical/computational display items.",
        "",
        "## Locked Display Assets",
        "| Asset ID | Kind | File | Methods Slot | Results Slot | Discussion Slot |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for a in assets:
        md_lines.append(
            f"| `{a['asset_id']}` | `{a['kind']}` | `{a['filename']}` | Protocol for `{a['asset_id']}` | Findings from `{a['asset_id']}` | Mechanism & limits for `{a['asset_id']}` |"
        )
    if raw_files:
        md_lines.extend(["", "## Raw Data Files Linked (Read-Only)", *[f"- `{rf}`" for rf in raw_files]])
    md_lines.extend(
        [
            "",
            "## Drafting Checklist",
            "- [ ] Section 2 (Methods): parameters, controls, replicates, software/seeds",
            "- [ ] Section 3 (Results): exact values matching locked raw data",
            "- [ ] Section 4 (Discussion): comparator context, contradictions, failure modes",
            "- [ ] Section 1 (Introduction): draft last, aligned strictly to locked Results",
            "- [ ] Abstract: draft last, 100% numeric parity verified",
            "",
        ]
    )
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(md_lines), encoding="utf-8")

    return {
        "mode": "figures-first",
        "display_assets_count": len(assets),
        "raw_data_files_count": len(raw_files),
        "out_outline": out_outline.as_posix(),
        "out_md": out_md.as_posix(),
        "verdict": "PASS",
        "errors": [],
    }, []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ingest_strategy_inputs.py",
        description="Ingest atomic Zettelkasten Markdown notes or Whitesides figures-first assets into canonical Episteme R&D formats.",
    )
    parser.add_argument("--mode", required=True, choices=["atomic-notes", "figures-first"], help="Strategy ingest mode.")
    parser.add_argument("--input-dir", type=Path, default=None, help="Directory of atomic Markdown notes (--mode atomic-notes).")
    parser.add_argument("--out-master", type=Path, default=None, help="Output directory for master_reference_pool.json/.csv (--mode atomic-notes).")
    parser.add_argument("--out-sections-dir", type=Path, default=None, help="Optional output directory for section CSV/MD clusters (--mode atomic-notes).")
    parser.add_argument("--figures-dir", type=Path, default=None, help="Directory of display assets (.png/.svg/.pdf/.csv/.tsv/.md) (--mode figures-first).")
    parser.add_argument("--tables-dir", type=Path, default=None, help="Optional tables directory (auto-scans sibling ../tables/ when --figures-dir ends with 'figures').")
    parser.add_argument("--raw-data-dir", type=Path, default=None, help="Optional read-only raw data directory to link (--mode figures-first).")
    parser.add_argument("--out-outline", type=Path, default=None, help="Output JSON skeletal outline (--mode figures-first).")
    parser.add_argument("--out-md", type=Path, default=None, help="Output Markdown checklist (--mode figures-first).")
    args = parser.parse_args(argv)

    try:
        if args.mode == "atomic-notes":
            if args.input_dir is None or args.out_master is None:
                raise ValueError("--input-dir and --out-master are required for --mode atomic-notes.")
            summary, errors = run_atomic_notes(args.input_dir, args.out_master, args.out_sections_dir)
        else:
            if args.figures_dir is None or args.out_outline is None or args.out_md is None:
                raise ValueError("--figures-dir, --out-outline, and --out-md are required for --mode figures-first.")
            summary, errors = run_figures_first(args.figures_dir, args.out_outline, args.out_md, args.raw_data_dir, args.tables_dir)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    for err in errors:
        print(f"ERROR: {err}", file=sys.stderr)
    print(json.dumps(summary, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
