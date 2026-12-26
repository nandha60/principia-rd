#!/usr/bin/env python3
"""Workspace-aware onboarding & stage status navigator for Episteme R&D (episteme-rd)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

PLACEHOLDER_MARKERS = ("todo", "<replace", "tbd", "replace with ")
STUB_MANUSCRIPT_MARKERS = (
    "draft pending stage 2 author scope lock",
    "draft pending stage 2",
)
MIN_REAL_DRAFT_WORDS = 80
FRONTMATTER_RE = re.compile(r"(?s)\A---\n.*?\n---\n?")


def _resolve_workspace(raw: str) -> Path:
    p = Path(raw)
    if p.is_dir():
        return p
    alt = Path("workspace") / raw
    if alt.is_dir():
        return alt
    raise FileNotFoundError(f"Workspace not found at '{raw}' or '{alt}'.")


def _parse_manifest_fields(manifest_path: Path) -> dict[str, str]:
    out = {
        "slug": manifest_path.parent.name,
        "article_type": "",
        "discipline": "",
        "workflow_strategy": "question-matrix-curated",
        "primary_platform": "hybrid-relay",
    }
    if not manifest_path.is_file():
        return out
    text = manifest_path.read_text(encoding="utf-8", errors="replace")
    patterns = {
        "slug": r'^\s*id:\s*["\']?([^"\'\n]+)["\']?',
        "article_type": r'^\s*article_type:\s*["\']?([^"\'\n]+)["\']?',
        "discipline": r'^\s*discipline_profile:\s*["\']?([^"\'\n]+)["\']?',
        "workflow_strategy": r'^\s*workflow_strategy:\s*["\']?([^"\'\n]+)["\']?',
        "primary_platform": r'^\s*primary_platform:\s*["\']?([^"\'\n]+)["\']?',
    }
    for key, pat in patterns.items():
        m = re.search(pat, text, re.MULTILINE)
        if m:
            out[key] = m.group(1).strip()
    return out


def _has_files(directory: Path, pattern: str = "*") -> bool:
    if not directory.is_dir():
        return False
    return any(p.is_file() and not p.name.startswith(".") for p in directory.glob(pattern))


def _list_files(directory: Path, pattern: str = "*") -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.glob(pattern) if p.is_file() and not p.name.startswith("."))


def _is_locked_evidence_boundary(path: Path) -> bool:
    """Return True only for a real, non-template locked evidence_boundary.json."""
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    status = str(data.get("status") or "").strip().lower()
    if status == "draft_template":
        return False
    notes = str(data.get("notes") or "").strip().lower()
    if "status: draft_template" in notes or "draft_template" in notes:
        return False
    strict = data.get("strict_confirmed_criteria")
    if not isinstance(strict, list) or not strict:
        return False
    for item in strict:
        s = str(item).strip().lower()
        if not s:
            return False
        if any(marker in s for marker in PLACEHOLDER_MARKERS):
            return False
    return True


def _is_valid_outline(path: Path) -> bool:
    """Return True only when outline.json has a non-empty sections list of {id, title} objects."""
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    sections = data.get("sections")
    if not isinstance(sections, list) or not sections:
        return False
    for sec in sections:
        if not isinstance(sec, dict):
            return False
        sid = str(sec.get("id") or "").strip()
        title = str(sec.get("title") or "").strip()
        if not sid or not title:
            return False
    return True


def _outline_section_ids(path: Path) -> list[str]:
    if not _is_valid_outline(path):
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return [str(sec["id"]).strip() for sec in data["sections"]]


def _is_valid_gold_seeds(path: Path) -> bool:
    """Return True if gold_seeds.json contains >= 3 non-empty DOI strings."""
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if isinstance(data, list):
        vals = data
    elif isinstance(data, dict):
        vals = data.get("gold_seeds") or data.get("seed_dois") or data.get("dois") or []
    else:
        return False
    if not isinstance(vals, list):
        return False
    cleaned = [str(v).strip() for v in vals if str(v).strip()]
    return len(cleaned) >= 3


def _strip_frontmatter(text: str) -> str:
    return FRONTMATTER_RE.sub("", text, count=1)


def _body_word_count(text: str) -> int:
    body = _strip_frontmatter(text)
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9._/-]*", body)
    return len(tokens)


def _is_real_draft(path: Path | None, min_words: int = MIN_REAL_DRAFT_WORDS) -> bool:
    """Return False for init_workspace.py stubs or ultra-short placeholder drafts."""
    if path is None or not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    low = text.lower()
    if any(marker in low for marker in STUB_MANUSCRIPT_MARKERS):
        return False
    return _body_word_count(text) >= min_words


def _first_draft(ws: Path) -> Path | None:
    """Return the first real assembled manuscript draft, ignoring init stubs and section_*.md."""
    mdir = ws / "manuscript"
    if not mdir.is_dir():
        return None
    preferred = (
        mdir / "draft_assembled.md",
        mdir / "draft_assembled.qmd",
    )
    for p in preferred:
        if _is_real_draft(p):
            return p
    for ext in ("*.md", "*.qmd"):
        matches = sorted(
            p for p in mdir.glob(ext)
            if p.is_file()
            and p.name != "manuscript.qmd"
            and not p.name.startswith("section_")
        )
        for p in matches:
            if _is_real_draft(p):
                return p
    fallback = mdir / "manuscript.qmd"
    return fallback if _is_real_draft(fallback) else None


def _first_any_draft_for_rescue(ws: Path) -> Path | None:
    """For manuscript-rescue-revision, accept any real non-stub manuscript file (including section_*)."""
    assembled = _first_draft(ws)
    if assembled is not None:
        return assembled
    mdir = ws / "manuscript"
    if not mdir.is_dir():
        return None
    for ext in ("*.md", "*.qmd"):
        for p in sorted(mdir.glob(ext)):
            if _is_real_draft(p):
                return p
    return None


def _discover_packets(ws: Path) -> list[tuple[str, Path]]:
    pdir = ws / "discovery" / "packets"
    if not pdir.is_dir():
        return []
    found: list[tuple[str, Path]] = []
    for p in sorted(pdir.glob("packet_*.md")):
        sec_id = p.stem.replace("packet_", "", 1).strip()
        if sec_id:
            found.append((sec_id, p))
    return found


def _section_draft_path(ws: Path, sec_id: str) -> Path | None:
    mdir = ws / "manuscript"
    for ext in (".md", ".qmd"):
        p = mdir / f"section_{sec_id}{ext}"
        if _is_real_draft(p):
            return p
    return None


def _discover_harvest_path(ws: Path) -> Path | None:
    disc_dir = ws / "discovery"
    if not disc_dir.is_dir():
        return None
    h_jsonl = disc_dir / "02_corpus_unified.jsonl"
    if h_jsonl.is_file():
        return h_jsonl
    h_json = disc_dir / "02_harvest_report.json"
    if h_json.is_file():
        return h_json
    alts = sorted(p for p in disc_dir.glob("02_*.json") if p.is_file())
    return alts[0] if alts else None


def _discover_figures_outline(ws: Path) -> Path | None:
    for name in ("outline_figures_first.json", "figures_outline.json"):
        p = ws / "discovery" / name
        if p.is_file():
            return p
    return None


def inspect_workspace(ws: Path) -> dict[str, Any]:
    ws_disp = ws.as_posix().rstrip("/")
    profile = _parse_manifest_fields(ws / "manifest.yaml")
    slug = profile["slug"]
    strategy = profile["workflow_strategy"] or "question-matrix-curated"
    art = profile["article_type"] or "critical-review"
    disc = profile["discipline"] or "interdisciplinary-bridging"
    plat = profile["primary_platform"] or "hybrid-relay"

    raw_dir = ws / "data" / "raw"
    raw_files = sorted(p for p in raw_dir.rglob("*") if p.is_file() and not p.name.startswith(".")) if raw_dir.is_dir() else []
    raw_present = bool(raw_files)

    harvest_path = _discover_harvest_path(ws)
    harvest_present = harvest_path is not None
    ideate_path = ws / "discovery" / "03_landscape_ideation.json"
    ideate_present = ideate_path.is_file()

    eb_path = ws / "discovery" / "evidence_boundary.json"
    eb_locked = _is_locked_evidence_boundary(eb_path)
    eb_status = "locked" if eb_locked else ("draft_template" if eb_path.is_file() else "missing")

    outline_path = ws / "discovery" / "outline.json"
    outline_valid = _is_valid_outline(outline_path)
    outline_ids = _outline_section_ids(outline_path)

    gold_seeds_path = ws / "discovery" / "gold_seeds.json"
    gold_seeds_valid = _is_valid_gold_seeds(gold_seeds_path)

    screen_path = ws / "discovery" / "04_screening_triage.json"
    screen_present = screen_path.is_file()

    qm_path = ws / "discovery" / "01_question_matrix.json"
    qm_present = qm_path.is_file()

    sb_path = ws / "discovery" / "section_batches.json"
    sb_present = sb_path.is_file()

    pool_path = ws / "synthesis" / "master_reference_pool.json"
    pool_present = pool_path.is_file()

    packets = _discover_packets(ws)
    packets_present = bool(packets)
    packet_map = {sid: p for sid, p in packets}

    fig_files = _list_files(ws / "manuscript" / "figures")
    tbl_files = _list_files(ws / "manuscript" / "tables")
    fig_present = bool(fig_files)
    fig_outline_path = _discover_figures_outline(ws)
    fig_outline_present = fig_outline_path is not None

    note_files = _list_files(ws / "notes", "*.md")
    notes_present = bool(note_files)

    draft_path = _first_any_draft_for_rescue(ws) if strategy == "manuscript-rescue-revision" else _first_draft(ws)
    draft_present = draft_path is not None

    # Track individual drafted section files
    expected_secs = outline_ids if outline_ids else [sid for sid, _ in packets]
    drafted_sections = [sid for sid in expected_secs if _section_draft_path(ws, sid) is not None]
    undrafted_sections = [sid for sid in expected_secs if _section_draft_path(ws, sid) is None]
    unpacked_sections = [sid for sid in outline_ids if sid not in packet_map]

    mendeley_path = ws / "references" / "mendeley_binding_checklist.csv"
    mendeley_present = mendeley_path.is_file()
    resume_present = (ws / "state" / "ACTIVE_RESUME.md").is_file()

    # Unified deterministic state machine across ALL 4 strategies
    stage_from = 0
    stage_to = 1
    chat_mode = "SAME CHAT"
    state_key = "init"

    if strategy == "figures-first-empirical":
        checks = [
            ("raw_data_locked", raw_present, "data/raw/*"),
            ("display_assets", fig_present, "manuscript/figures/*"),
            ("figures_outline", fig_outline_present, "discovery/outline_figures_first.json"),
            ("comparator_harvest", harvest_present, "discovery/02_corpus_unified.jsonl"),
            ("comparator_pool", pool_present, "synthesis/master_reference_pool.json"),
            ("manuscript_draft", draft_present, "manuscript/draft_assembled.md|.qmd"),
            ("mendeley_checklist", mendeley_present, "references/mendeley_binding_checklist.csv"),
        ]
        if not raw_present:
            state_key = "ff_lock_raw"
            stage_from, stage_to = 0, 1
            stage, hcp = "Stage 0 -> 1 — Lock Raw Data & Display Assets", "HCP 1"
            nxt = f"python3 scripts/episteme.py status --workspace {ws_disp}"
        elif not fig_outline_present:
            state_key = "ff_ingest_figures"
            stage_from, stage_to = 1, 2
            stage, hcp = "Stage 1 -> 2 — Ingest Display Assets & Build Whitesides Outline", "HCP 2"
            nxt = (
                f"python3 scripts/episteme.py ingest-strategy --mode figures-first "
                f"--figures-dir {ws_disp}/manuscript/figures --raw-data-dir {ws_disp}/data/raw "
                f"--out-outline {ws_disp}/discovery/outline_figures_first.json "
                f"--out-md {ws_disp}/handoffs/01_figures-outline.md"
            )
        elif not pool_present and not harvest_present:
            state_key = "ff_comparator_harvest"
            stage_from, stage_to = 2, 3
            stage, hcp = "Stage 2 -> 3 — Harvest Comparator Literature", "HCP 3"
            nxt = (
                f"python3 scripts/episteme.py harvest --live --source auto --discipline {disc} "
                f"--mailto you@example.org --year-min 2018 --year-max 2026 --query \"<comparator topic>\" "
                f"--out-json {ws_disp}/discovery/02_comparator_harvest.json "
                f"--out-jsonl {ws_disp}/discovery/02_corpus_unified.jsonl "
                f"--queue-csv {ws_disp}/requests/author_pdf_queue.csv"
            )
        elif not pool_present and harvest_present:
            state_key = "ff_comparator_curate"
            stage_from, stage_to = 2, 3
            stage, hcp = "Stage 2 -> 3 — Curate Comparator Pool", "HCP 3"
            nxt = (
                f"python3 scripts/episteme.py curate --mode flat-corpus "
                f"--input-jsonl {harvest_path.as_posix()} --discipline {disc} "
                f"--out-master {ws_disp}/synthesis/master_reference_pool.json"
            )
        elif not draft_present:
            state_key = "ff_draft"
            stage_from, stage_to = 3, 5
            chat_mode = "OPEN FRESH CHAT"
            stage, hcp = "Stage 3 -> 5 — Draft Methods -> Results -> Discussion", "HCP 5"
            raw_compute = ws / "data" / "raw" / "raw_compute_outputs.json"
            if raw_compute.is_file():
                nxt = (
                    f"python3 scripts/episteme.py verify-compute "
                    f"--raw-outputs {raw_compute.as_posix()} "
                    f"--input {ws_disp}/manuscript/draft_assembled.md"
                )
            else:
                nxt = (
                    f"python3 scripts/episteme.py verify-refs "
                    f"--input {ws_disp}/manuscript/draft_assembled.md "
                    f"--master-pool {ws_disp}/synthesis/master_reference_pool.json "
                    f"--discipline {disc} "
                    f"--out-mendeley-csv {ws_disp}/references/mendeley_binding_checklist.csv"
                )
        else:
            state_key = "ff_verify_preflight"
            stage_from, stage_to = 5, 6
            chat_mode = "OPEN FRESH CHAT"
            stage, hcp = "Stage 5 -> 6 — Unified Verification & Preflight Gates", "HCP 6"
            dstr = draft_path.as_posix()
            raw_compute = ws / "data" / "raw" / "raw_compute_outputs.json"
            cmds = []
            if raw_compute.is_file():
                cmds.append(
                    f"python3 scripts/episteme.py verify-compute --raw-outputs {raw_compute.as_posix()} --input {dstr}"
                )
            if pool_present:
                cmds.append(
                    f"python3 scripts/episteme.py verify-refs --input {dstr} "
                    f"--master-pool {ws_disp}/synthesis/master_reference_pool.json --discipline {disc} "
                    f"--out-mendeley-csv {ws_disp}/references/mendeley_binding_checklist.csv"
                )
            cmds.append(
                f"python3 scripts/episteme.py reverse-outline --input {dstr} --strict --allow-empirical-uncited"
            )
            cmds.append(
                f"python3 scripts/episteme.py preflight --input {dstr} --profile elsevier --article-type {art}"
            )
            nxt = " && ".join(cmds)
    elif strategy == "manuscript-rescue-revision":
        checks = [
            ("manuscript_draft", draft_present, "manuscript/*.md|.qmd"),
            ("master_reference_pool", pool_present, "synthesis/master_reference_pool.json"),
            ("mendeley_checklist", mendeley_present, "references/mendeley_binding_checklist.csv"),
        ]
        if not draft_present:
            state_key = "mr_await_draft"
            stage_from, stage_to = 0, 1
            stage, hcp = "Stage 0 -> 1 — Place Existing Draft in manuscript/", "HCP 1"
            nxt = f"python3 scripts/episteme.py status --workspace {ws_disp}"
        elif not mendeley_present:
            state_key = "mr_reverse_outline"
            stage_from, stage_to = 1, 5
            stage, hcp = "Stage 1 -> 5 — Non-Destructive Reverse-Outline & Unit Audit", "HCP 5"
            nxt = f"python3 scripts/episteme.py reverse-outline --input {draft_path.as_posix()} --strict"
        else:
            state_key = "mr_preflight"
            stage_from, stage_to = 5, 6
            chat_mode = "OPEN FRESH CHAT"
            stage, hcp = "Stage 5 -> 6 — Preflight & Senior-Professor Audit", "HCP 6"
            nxt = f"python3 scripts/episteme.py preflight --input {draft_path.as_posix()} --profile elsevier --article-type {art}"
    elif strategy == "atomic-notes-zettelkasten":
        checks = [
            ("atomic_notes", notes_present, "notes/*.md"),
            ("master_reference_pool", pool_present, "synthesis/master_reference_pool.json"),
            ("section_packets", packets_present, "discovery/packets/*.md"),
            ("manuscript_draft", draft_present, "manuscript/draft_assembled.md|.qmd"),
            ("mendeley_checklist", mendeley_present, "references/mendeley_binding_checklist.csv"),
        ]
        if not pool_present:
            state_key = "an_ingest_notes"
            stage_from, stage_to = 1, 3
            stage, hcp = "Stage 1 -> 3 — Ingest Page-Pinned Atomic Notes", "HCP 3"
            nxt = (
                f"python3 scripts/episteme.py ingest-strategy --mode atomic-notes "
                f"--input-dir {ws_disp}/notes --out-master {ws_disp}/synthesis "
                f"--out-sections-dir {ws_disp}/discovery/sections"
            )
        elif not packets_present:
            state_key = "an_build_packet"
            stage_from, stage_to = 3, 4
            sec_id = outline_ids[0] if outline_ids else "1"
            stage, hcp = "Stage 3 -> 4 — Build Isolated Section Packet", "HCP 4"
            nxt = (
                f"python3 scripts/episteme.py packet --section-id {sec_id} "
                f"--master-pool {ws_disp}/synthesis/master_reference_pool.json "
                f"--discipline {disc} --out-packet {ws_disp}/discovery/packets/packet_{sec_id}.md"
            )
        elif not draft_present:
            state_key = "an_draft"
            stage_from, stage_to = 4, 5
            chat_mode = "OPEN FRESH CHAT"
            sec_id = undrafted_sections[0] if undrafted_sections else packets[0][0]
            stage, hcp = f"Stage 4 -> 5 — Isolated Drafting (Section {sec_id})", "HCP 5"
            nxt = (
                f"python3 scripts/episteme.py verify-refs --input {ws_disp}/manuscript/section_{sec_id}.md "
                f"--master-pool {ws_disp}/synthesis/master_reference_pool.json "
                f"--discipline {disc} --out-mendeley-csv {ws_disp}/references/mendeley_binding_checklist.csv"
            )
        else:
            state_key = "an_verify_preflight"
            stage_from, stage_to = 5, 6
            chat_mode = "OPEN FRESH CHAT"
            stage, hcp = "Stage 5 -> 6 — Verify Refs, Reverse-Outline & Preflight", "HCP 6"
            nxt = (
                f"python3 scripts/episteme.py verify-refs --input {draft_path.as_posix()} "
                f"--master-pool {ws_disp}/synthesis/master_reference_pool.json --discipline {disc} "
                f"--out-mendeley-csv {ws_disp}/references/mendeley_binding_checklist.csv && "
                f"python3 scripts/episteme.py preflight --input {draft_path.as_posix()} --profile elsevier --article-type {art}"
            )
    else:
        # Default linear review/SR lane (`question-matrix-curated`)
        is_sr = (art == "systematic-review")
        checks = [
            ("harvest_corpus", harvest_present, "discovery/02_corpus_unified.jsonl"),
            ("landscape_ideation", ideate_present, "discovery/03_landscape_ideation.json"),
            ("evidence_boundary_locked", eb_locked, "discovery/evidence_boundary.json (status=locked)"),
            ("outline_valid", outline_valid, "discovery/outline.json"),
        ]
        if is_sr:
            checks.append(("gold_seeds", gold_seeds_valid, "discovery/gold_seeds.json (>=3 DOIs)"))
            checks.append(("screening_triage", screen_present, "discovery/04_screening_triage.json"))
        checks.extend([
            ("question_matrix", qm_present, "discovery/01_question_matrix.json"),
            ("section_batches", sb_present, "discovery/section_batches.json"),
            ("master_reference_pool", pool_present, "synthesis/master_reference_pool.json"),
            ("section_packets", packets_present and not unpacked_sections, "discovery/packets/packet_<id>.md"),
            ("manuscript_draft", draft_present, "manuscript/draft_assembled.md|.qmd"),
            ("mendeley_checklist", mendeley_present, "references/mendeley_binding_checklist.csv"),
        ])

        if not harvest_present:
            state_key = "qm_harvest"
            stage_from, stage_to = 0, 1
            stage, hcp = "Stage 0 -> 1 — Landscape Harvest", "HCP 1"
            nxt = (
                f"python3 scripts/episteme.py harvest --live --source auto --discipline {disc} "
                f"--mailto you@example.org --year-min 2018 --year-max 2026 --query \"<topic>\" "
                f"--out-json {ws_disp}/discovery/02_harvest_report.json "
                f"--out-jsonl {ws_disp}/discovery/02_corpus_unified.jsonl "
                f"--queue-csv {ws_disp}/requests/author_pdf_queue.csv"
            )
        elif not ideate_present:
            state_key = "qm_ideate"
            stage_from, stage_to = 1, 2
            stage, hcp = "Stage 1 -> 2 — 5-Signal Landscape Ideation", "HCP 1"
            nxt = (
                f"python3 scripts/episteme.py ideate --input {harvest_path.as_posix()} "
                f"--article-type {art} --discipline {disc} "
                f"--out-json {ws_disp}/discovery/03_landscape_ideation.json "
                f"--out-md {ws_disp}/handoffs/02_problem-options_{slug}.md"
            )
        elif not eb_locked or not outline_valid:
            state_key = "qm_lock_boundary_outline"
            stage_from, stage_to = 1, 2
            stage, hcp = "Stage 1 -> 2 — Lock Evidence Boundary & Outline", "HCP 2"
            nxt = f"python3 scripts/episteme.py validate"
        elif is_sr and not screen_present:
            state_key = "qm_sr_screen"
            stage_from, stage_to = 2, 3
            stage, hcp = "Stage 2 -> 3 — SR Dual-Screening & PRISMA Triage", "HCP 3"
            try:
                corpus_n = sum(1 for ln in harvest_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()) if harvest_path.suffix.lower() == ".jsonl" else 40
            except OSError:
                corpus_n = 40
            dyn_fit_max = max(40, corpus_n)
            gs_arg = gold_seeds_path.as_posix() if gold_seeds_valid else f"{ws_disp}/discovery/gold_seeds.json"
            nxt = (
                f"python3 scripts/episteme.py screen --input {harvest_path.as_posix()} "
                f"--evidence-boundary {eb_path.as_posix()} "
                f"--gold-seeds {gs_arg} --article-type {art} --target-fit-max {dyn_fit_max} "
                f"--out-funnel {ws_disp}/discovery/04_screening_triage.json "
                f"--out-prisma {ws_disp}/discovery/04_prisma_counts.json"
            )
        elif not qm_present:
            state_key = "qm_questions"
            stage_from, stage_to = 2, 3
            stage, hcp = "Stage 2 -> 3 — Build <=500-char Question Matrix", "HCP 3"
            nxt = (
                f"python3 scripts/episteme.py questions --outline {outline_path.as_posix()} "
                f"--evidence-boundary {eb_path.as_posix()} --discipline {disc} "
                f"--prune-duplicates --out-json {qm_path.as_posix()} "
                f"--out-csv {ws_disp}/discovery/01_leapspace_batches.csv"
            )
        elif not sb_present:
            state_key = "qm_section_batches"
            stage_from, stage_to = 3, 3
            stage, hcp = "Stage 3 -> 3B — Map Section Batches", "HCP 3"
            nxt = (
                f"python3 scripts/episteme.py harvest --input-records {harvest_path.as_posix()} "
                f"--from-question-matrix {qm_path.as_posix()} --discipline {disc} "
                f"--out-section-batches {sb_path.as_posix()} "
                f"--queue-csv {ws_disp}/requests/author_pdf_queue.csv"
            )
        elif not pool_present:
            state_key = "qm_curate"
            stage_from, stage_to = 3, 4
            stage, hcp = "Stage 3 -> 4 — Curate Master Reference Pool", "HCP 4"
            nxt = (
                f"python3 scripts/episteme.py curate --mode section-batches "
                f"--input {sb_path.as_posix()} "
                f"--evidence-boundary {eb_path.as_posix()} --discipline {disc} "
                f"--out-sections-dir {ws_disp}/discovery/sections "
                f"--out-master {ws_disp}/synthesis/master_reference_pool.json"
            )
        elif not draft_present and undrafted_sections:
            # Interleaved packet -> draft -> continuity chaining per section in outline order
            target_sec = undrafted_sections[0]
            if target_sec not in packet_map:
                state_key = "qm_packet"
                stage_from, stage_to = 4, 5
                stage, hcp = f"Stage 4 -> 5 — Compile Drafting Packet (Section {target_sec})", "HCP 4"
                cont_arg = ""
                if target_sec in expected_secs:
                    idx = expected_secs.index(target_sec)
                    if idx > 0:
                        prev_sec = expected_secs[idx - 1]
                        prev_cont = ws / "handoffs" / f"continuity_{prev_sec}.md"
                        if prev_cont.is_file():
                            cont_arg = f" --continuity-file {prev_cont.as_posix()}"
                nxt = (
                    f"python3 scripts/episteme.py packet --section-id {target_sec} "
                    f"--master-pool {pool_path.as_posix()} --discipline {disc}{cont_arg} "
                    f"--out-packet {ws_disp}/discovery/packets/packet_{target_sec}.md"
                )
            else:
                state_key = "qm_draft_section"
                stage_from, stage_to = 4, 5
                chat_mode = "OPEN FRESH CHAT"
                stage, hcp = f"Stage 4 -> 5 — Isolated Section Drafting (Section {target_sec})", "HCP 5"
                nxt = (
                    f"python3 scripts/episteme.py verify-refs --input {ws_disp}/manuscript/section_{target_sec}.md "
                    f"--master-pool {pool_path.as_posix()} --discipline {disc} "
                    f"--out-mendeley-csv {ws_disp}/references/mendeley_binding_checklist.csv"
                )
        elif not draft_present and not packets_present:
            state_key = "qm_packet"
            stage_from, stage_to = 4, 5
            sec_id = outline_ids[0] if outline_ids else "1"
            stage, hcp = f"Stage 4 -> 5 — Compile Drafting Packet (Section {sec_id})", "HCP 4"
            nxt = (
                f"python3 scripts/episteme.py packet --section-id {sec_id} "
                f"--master-pool {pool_path.as_posix()} --discipline {disc} "
                f"--out-packet {ws_disp}/discovery/packets/packet_{sec_id}.md"
            )
        elif not draft_present:
            state_key = "qm_assemble_draft"
            stage_from, stage_to = 5, 5
            stage, hcp = "Stage 5 — Assemble Full Draft (manuscript/draft_assembled.md)", "HCP 5"
            nxt = (
                f"python3 scripts/episteme.py verify-refs --input {ws_disp}/manuscript/draft_assembled.md "
                f"--master-pool {pool_path.as_posix()} --discipline {disc} "
                f"--out-mendeley-csv {ws_disp}/references/mendeley_binding_checklist.csv"
            )
        else:
            state_key = "qm_verify_preflight"
            stage_from, stage_to = 5, 6
            chat_mode = "OPEN FRESH CHAT"
            stage, hcp = "Stage 5 -> 6 — Verify Refs, Reverse-Outline & Preflight", "HCP 6"
            dstr = draft_path.as_posix()
            nxt = (
                f"python3 scripts/episteme.py verify-refs --input {dstr} "
                f"--master-pool {pool_path.as_posix()} --discipline {disc} "
                f"--out-mendeley-csv {ws_disp}/references/mendeley_binding_checklist.csv && "
                f"python3 scripts/episteme.py reverse-outline --input {dstr} --strict && "
                f"python3 scripts/episteme.py preflight --input {dstr} --profile elsevier --article-type {art}"
            )

    return {
        "schema_version": "0.2.0",
        "workspace": ws_disp,
        "profile": {
            "slug": slug,
            "article_type": art,
            "discipline": disc,
            "workflow_strategy": strategy,
            "primary_platform": plat,
        },
        "state_key": state_key,
        "stage_from": stage_from,
        "stage_to": stage_to,
        "chat_mode": chat_mode,
        "evidence_boundary_status": eb_status,
        "outline_valid": outline_valid,
        "outline_sections": outline_ids,
        "gold_seeds_valid": gold_seeds_valid,
        "screening_present": screen_present,
        "drafted_sections": drafted_sections,
        "undrafted_sections": undrafted_sections,
        "unpacked_sections": unpacked_sections,
        "assembled_draft": draft_path.as_posix() if draft_path else None,
        "active_resume_present": resume_present,
        "artifacts": [
            {"id": cid, "present": ok, "expected_path": path_pat}
            for cid, ok, path_pat in checks
        ],
        "completed_count": sum(1 for _, ok, _ in checks if ok),
        "total_checks": len(checks),
        "current_stage": stage,
        "active_hcp_gate": hcp,
        "next_command": nxt,
    }


def render_text(status: dict[str, Any]) -> str:
    p = status["profile"]
    lines = [
        f"# Workspace Status — `{p['slug']}`",
        f"- **Path**: `{status['workspace']}`",
        f"- **Article Type**: `{p['article_type']}` | **Discipline**: `{p['discipline']}`",
        f"- **Strategy**: `{p['workflow_strategy']}` | **Platform**: `{p['primary_platform']}`",
        f"- **Evidence Boundary**: `{status['evidence_boundary_status']}` | **Outline Valid**: `{status['outline_valid']}`",
        f"- **Active Resume**: `{'present' if status['active_resume_present'] else 'missing'}`",
        f"- **Progress**: `{status['completed_count']}/{status['total_checks']}` stage artifacts present",
        f"- **Current Stage**: **{status['current_stage']}** (`{status['active_hcp_gate']}`)",
        "",
        "## Artifacts",
    ]
    for item in status["artifacts"]:
        mark = "[x]" if item["present"] else "[ ]"
        lines.append(f"- {mark} `{item['id']}` (`{item['expected_path']}`)")
    lines.extend(["", "## Exact Next Command", f"```bash\n{status['next_command']}\n```", ""])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="workspace_status.py",
        description="Inspect an Episteme R&D workspace, report stage/HCP status, and emit the exact next command.",
    )
    parser.add_argument("--workspace", required=True, help="Workspace path or slug under workspace/.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON status.")
    args = parser.parse_args(argv)

    try:
        ws = _resolve_workspace(args.workspace.strip())
        status = inspect_workspace(ws)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(status, indent=2))
    else:
        print(render_text(status), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
