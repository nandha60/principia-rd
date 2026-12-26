#!/usr/bin/env python3
"""Deterministic Relay Conductor generating 4-Part Relay Cards for Episteme R&D workspaces."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

# Reuse canonical state-detection helpers so `status` and `next` stay 100% consistent
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from workspace_status import inspect_workspace, _first_draft  # noqa: E402

TARGET_APPS = ("auto", "gemini", "claude", "chatgpt", "local")
UPLOAD_MAX_KB = 200.0
UPLOAD_MAX_LINES = 1500

APP_LABELS: dict[str, str] = {
    "gemini": "Gemini Skills",
    "claude": "Claude / Cowork",
    "chatgpt": "ChatGPT / Codex",
    "local": "Local CLI / Antigravity",
}


def _resolve_workspace_strict(raw: str) -> Path:
    p = Path(raw)
    if p.is_dir():
        ws = p
    else:
        alt = Path("workspace") / raw
        if alt.is_dir():
            ws = alt
        else:
            raise FileNotFoundError(f"Workspace not found at '{raw}' or '{alt}'.")
    if not (ws / "manifest.yaml").is_file():
        raise FileNotFoundError(f"Workspace '{ws}' is missing required manifest.yaml.")
    return ws


def _map_platform_to_app(primary_platform: str) -> str:
    plat = primary_platform.strip().lower()
    if "gemini" in plat:
        return "gemini"
    if "claude" in plat or "cowork" in plat:
        return "claude"
    if "chatgpt" in plat or "codex" in plat or "openai" in plat:
        return "chatgpt"
    return "local"


def _file_telemetry(path: Path, ws: Path) -> dict[str, Any]:
    size_bytes = path.stat().st_size
    size_kb = round(size_bytes / 1024.0, 2)
    try:
        line_count = sum(1 for _ in path.open("r", encoding="utf-8", errors="replace"))
    except OSError:
        line_count = 0
    oversize = size_kb > UPLOAD_MAX_KB or line_count > UPLOAD_MAX_LINES
    try:
        rel = path.relative_to(ws).as_posix()
    except ValueError:
        rel = path.as_posix()
    return {
        "path": path.as_posix(),
        "relative_path": rel,
        "size_bytes": size_bytes,
        "size_kb": size_kb,
        "lines": line_count,
        "oversize_warning": oversize,
    }


def _json_record_count(path: Path) -> int | None:
    if not path.is_file():
        return None
    try:
        if path.suffix.lower() == ".jsonl":
            return sum(1 for ln in path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip())
        if path.suffix.lower() == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return len(data)
            if isinstance(data, dict):
                for key in ("records", "entries", "items", "questions", "display_assets", "simulated_ideas"):
                    if isinstance(data.get(key), list):
                        return len(data[key])
    except (OSError, json.JSONDecodeError):
        return None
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


def _next_undrafted_packet(ws: Path, explicit_section: str | None = None) -> tuple[str, Path] | None:
    packets = _discover_packets(ws)
    if not packets:
        return None
    if explicit_section:
        target = explicit_section.strip()
        for sid, p in packets:
            if sid == target:
                return (sid, p)
        raise FileNotFoundError(
            f"Requested packet for section '{target}' not found under {ws / 'discovery' / 'packets'}. "
            f"Available sections: {', '.join(s for s, _ in packets)}."
        )
    mdir = ws / "manuscript"
    for sid, p in packets:
        drafted = (mdir / f"section_{sid}.md").is_file() or (mdir / f"section_{sid}.qmd").is_file()
        if not drafted:
            return (sid, p)
    return packets[0]


def _tailor_prompt(app: str, body: str) -> str:
    if app == "gemini":
        return f"/episteme-rd-orchestrator\n{body}"
    if app == "claude":
        return f"[Claude / Cowork — use local stdio MCP tools (`episteme_status`, `episteme_next`, `episteme_verify_refs`, `episteme_verify_compute`) when available]\n{body}"
    if app == "chatgpt":
        return f"[ChatGPT / Codex — invoke via `episteme-rd-orchestrator` plugin/skill or Codex `.agents/skills/`]\n{body}"
    return f"[Local CLI / Antigravity — execute via `AGENTS.md` + `scripts/episteme.py`]\n{body}"


def build_relay_card(
    ws: Path,
    target_app: str = "auto",
    section: str | None = None,
) -> dict[str, Any]:
    status = inspect_workspace(ws)
    ws_disp = status["workspace"]
    prof = status["profile"]
    slug = prof["slug"]
    art = prof["article_type"]
    disc = prof["discipline"]
    strategy = prof["workflow_strategy"]
    app = _map_platform_to_app(prof["primary_platform"]) if target_app == "auto" else target_app
    app_label = APP_LABELS[app]

    # Inspect verified artifacts & counts on disk
    raw_dir = ws / "data" / "raw"
    raw_files = sorted(p for p in raw_dir.rglob("*") if p.is_file() and not p.name.startswith(".")) if raw_dir.is_dir() else []
    harvest_json = ws / "discovery" / "02_harvest_report.json"
    harvest_jsonl = ws / "discovery" / "02_corpus_unified.jsonl"
    harvest_alt = sorted((ws / "discovery").glob("02_*.json")) if (ws / "discovery").is_dir() else []
    harvest_path = harvest_json if harvest_json.is_file() else (harvest_jsonl if harvest_jsonl.is_file() else (harvest_alt[0] if harvest_alt else None))
    ideate_path = ws / "discovery" / "03_landscape_ideation.json"
    eb_path = ws / "discovery" / "evidence_boundary.json"
    outline_path = ws / "discovery" / "outline.json"
    qm_path = ws / "discovery" / "01_question_matrix.json"
    sb_path = ws / "discovery" / "section_batches.json"
    screen_path = ws / "discovery" / "04_screening_triage.json"
    pool_path = ws / "synthesis" / "master_reference_pool.json"
    fig_dir = ws / "manuscript" / "figures"
    tbl_dir = ws / "manuscript" / "tables"
    fig_files = sorted(p for p in fig_dir.glob("*") if p.is_file() and not p.name.startswith(".")) if fig_dir.is_dir() else []
    tbl_files = sorted(p for p in tbl_dir.glob("*") if p.is_file() and not p.name.startswith(".")) if tbl_dir.is_dir() else []
    fig_outline_path = ws / "discovery" / "figures_outline.json"
    if not fig_outline_path.is_file():
        alt_fo = ws / "discovery" / "outline_figures_first.json"
        fig_outline_path = alt_fo if alt_fo.is_file() else fig_outline_path
    notes_dir = ws / "notes"
    note_files = sorted(p for p in notes_dir.glob("*.md") if p.is_file() and not p.name.startswith(".")) if notes_dir.is_dir() else []
    draft_path = _first_draft(ws)
    mendeley_path = ws / "references" / "mendeley_binding_checklist.csv"
    packets = _discover_packets(ws)

    verified: list[str] = [f"`manifest.yaml` (`{art}`, `{disc}`, `{strategy}`)"]
    if raw_files:
        verified.append(f"`data/raw/` ({len(raw_files)} immutable file(s))")
    if harvest_path is not None:
        cnt = _json_record_count(harvest_path)
        lbl = f" ({cnt} records)" if cnt is not None else ""
        verified.append(f"`{harvest_path.relative_to(ws).as_posix()}`{lbl}")
    if ideate_path.is_file():
        cnt = _json_record_count(ideate_path)
        verified.append(f"`discovery/03_landscape_ideation.json`" + (f" ({cnt} items)" if cnt is not None else ""))
    if eb_path.is_file():
        verified.append("`discovery/evidence_boundary.json`")
    if qm_path.is_file():
        cnt = _json_record_count(qm_path)
        verified.append("`discovery/01_question_matrix.json`" + (f" ({cnt} questions)" if cnt is not None else ""))
    if screen_path.is_file():
        verified.append("`discovery/04_screening_triage.json`")
    if pool_path.is_file():
        cnt = _json_record_count(pool_path)
        verified.append("`synthesis/master_reference_pool.json`" + (f" ({cnt} records)" if cnt is not None else ""))
    if packets:
        verified.append(f"`discovery/packets/` ({len(packets)} packet(s): {', '.join(s for s, _ in packets)})")
    if fig_files:
        verified.append(f"`manuscript/figures/` ({len(fig_files)} file(s))")
    if tbl_files:
        verified.append(f"`manuscript/tables/` ({len(tbl_files)} file(s))")
    if fig_outline_path.is_file():
        verified.append(f"`{fig_outline_path.relative_to(ws).as_posix()}`")
    if draft_path is not None:
        verified.append(f"`{draft_path.relative_to(ws).as_posix()}`")
    if mendeley_path.is_file():
        verified.append("`references/mendeley_binding_checklist.csv`")

    # Deterministic stage transition selection (NEVER emit a prompt for nonexistent files)
    missing_prereq: str | None = None
    attachments: list[Path] = []
    chat_mode = "SAME CHAT"
    stage_from = 0
    stage_to = 1
    hcp = "HCP 1"
    decision = ""
    local_cmd = ""
    prompt_body = ""

    if strategy == "figures-first-empirical":
        if not raw_files:
            stage_from, stage_to, hcp = 0, 1, "HCP 1"
            chat_mode = "SAME CHAT"
            missing_prereq = "data/raw/* (immutable experimental or computational outputs)"
            decision = "Archive locked raw data/computation outputs into `data/raw/` before generating figures or drafting."
            local_cmd = f"python3 scripts/episteme.py status --workspace {ws_disp}"
            prompt_body = (
                f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) is initialized at Stage 0.\n"
                "Do NOT fabricate measurements or outputs. Help define the locked `data/raw/` archive checklist and "
                "reproducible analysis script contract, then pause at HCP 1."
            )
        elif not fig_files:
            stage_from, stage_to, hcp = 1, 2, "HCP 2"
            chat_mode = "SAME CHAT"
            missing_prereq = "manuscript/figures/* (locked display assets)"
            decision = "Approve the planned figure/table display list anchored to `data/raw/` before drafting prose."
            local_cmd = (
                f"python3 scripts/episteme.py route --workspace {ws_disp} --stage 2 "
                f"--strategy {strategy} --article-type {art} --discipline {disc}"
            )
            prompt_body = (
                f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) has locked raw files in `data/raw/`.\n"
                "Propose the exact locked figures and summary tables required from `data/raw/` (no AI-generated data images), "
                "and pause at HCP 2."
            )
        elif not fig_outline_path.is_file():
            stage_from, stage_to, hcp = 2, 3, "HCP 2"
            chat_mode = "SAME CHAT"
            missing_prereq = "discovery/figures_outline.json (Whitesides skeletal outline)"
            decision = "Run `ingest-strategy --mode figures-first` and approve the Methods -> Results -> Discussion -> Intro -> Abstract outline."
            local_cmd = (
                f"python3 scripts/episteme.py ingest-strategy --mode figures-first "
                f"--figures-dir {ws_disp}/manuscript/figures --raw-data-dir {ws_disp}/data/raw "
                f"--out-outline {ws_disp}/discovery/figures_outline.json "
                f"--out-md {ws_disp}/handoffs/01_figures-outline.md"
            )
            attachments = [p for p in [*fig_files[:3], *tbl_files[:2]] if p.is_file()]
            prompt_body = (
                f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) has locked figures/tables on disk.\n"
                "Confirm the Whitesides drafting order (Methods -> Results -> Discussion -> Introduction -> Abstract) "
                "and list comparator papers needed before drafting. Pause at HCP 2."
            )
        elif draft_path is None:
            stage_from, stage_to, hcp = 3, 4, "HCP 4"
            chat_mode = "OPEN FRESH CHAT"
            decision = "Verify comparator pool (if external citations are needed) and approve drafting Methods -> Results -> Discussion from locked display assets."
            local_cmd = (
                f"python3 scripts/episteme.py harvest --live --source auto --discipline {disc} "
                f"--mailto you@example.org --query \"<comparator topic>\" "
                f"--out-json {ws_disp}/discovery/02_comparator_harvest.json "
                f"--queue-csv {ws_disp}/requests/author_pdf_queue.csv"
            )
            attachments = [fig_outline_path] + ([pool_path] if pool_path.is_file() else [])
            prompt_body = (
                f"HCP 2/3 approved for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
                "Draft Methods, Results, and Discussion strictly from the attached locked outline and verified raw metrics "
                "(no invented numbers or DOIs). End with the Stage 4 -> Stage 5 Relay Card pausing at HCP 5."
            )
        elif not mendeley_path.is_file() and pool_path.is_file():
            stage_from, stage_to, hcp = 4, 5, "HCP 5"
            chat_mode = "SAME CHAT"
            decision = "Verify exact compute/numeric parity, comparator citations, and empirical voice ownership."
            local_cmd = (
                f"python3 scripts/episteme.py verify-refs --input {draft_path.as_posix()} "
                f"--master-pool {ws_disp}/synthesis/master_reference_pool.json "
                f"--discipline {disc} --out-mendeley-csv {ws_disp}/references/mendeley_binding_checklist.csv"
            )
            attachments = [draft_path, pool_path]
            prompt_body = (
                f"Verify workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) draft `{draft_path.name}` against "
                "the attached comparator pool and locked raw outputs. Flag any numeric, unit, or citation mismatches and pause at HCP 5."
            )
        else:
            stage_from, stage_to, hcp = 5, 6, "HCP 6"
            chat_mode = "OPEN FRESH CHAT"
            dstr = draft_path.as_posix() if draft_path else f"{ws_disp}/manuscript/manuscript.qmd"
            decision = "Approve final track-specific preflight, reverse-outline unit check, AI-use disclosure, and manual reference binding."
            local_cmd = (
                f"python3 scripts/episteme.py preflight --input {dstr} "
                f"--profile elsevier --article-type {art}"
            )
            attachments = [p for p in [draft_path, mendeley_path if mendeley_path.is_file() else None] if p is not None]
            prompt_body = (
                f"Perform a read-only Stage 6 adversarial review and preflight sign-off check on `{draft_path.name if draft_path else 'manuscript.qmd'}` "
                f"for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`). Never rewrite the author's thesis; pause at HCP 6."
            )
    elif strategy == "manuscript-rescue-revision" and draft_path is not None and not mendeley_path.is_file():
        stage_from, stage_to, hcp = 1, 5, "HCP 5"
        chat_mode = "SAME CHAT"
        decision = "Review non-destructive reverse-outline redundancy, uncited-number, and SI unit-drift findings before revising."
        local_cmd = (
            f"python3 scripts/episteme.py reverse-outline --input {draft_path.as_posix()} --strict"
        )
        attachments = [draft_path]
        prompt_body = (
            f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) is in manuscript-rescue mode.\n"
            "Audit the attached draft non-destructively for structure, redundancy, uncited numbers, and SI unit drift, "
            "then propose minimal diffs without ghostwriting. Pause at HCP 5."
        )
    elif strategy == "atomic-notes-zettelkasten" and not pool_path.is_file():
        stage_from, stage_to, hcp = 2, 4, "HCP 3"
        chat_mode = "SAME CHAT"
        missing_prereq = "notes/*.md (page-pinned atomic notes)" if not note_files else "synthesis/master_reference_pool.json"
        decision = "Confirm page-pinned atomic note frontmatter (`title`, `year`, `doi`, `authors`, `section_id`) and ingest into master pool."
        local_cmd = (
            f"python3 scripts/episteme.py ingest-strategy --mode atomic-notes "
            f"--input-dir {ws_disp}/notes --out-master {ws_disp}/synthesis "
            f"--out-sections-dir {ws_disp}/discovery/sections"
        )
        attachments = note_files[:3]
        prompt_body = (
            f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) uses atomic Zettelkasten notes.\n"
            "Validate note frontmatter and propose section clusters before running `ingest-strategy --mode atomic-notes`. Pause at HCP 3."
        )
    else:
        # Default review/SR linear lane (`question-matrix-curated` or downstream shared stages)
        if harvest_path is None:
            stage_from, stage_to, hcp = 0, 1, "HCP 1"
            chat_mode = "SAME CHAT"
            missing_prereq = "discovery/02_harvest_report.json or discovery/02_corpus_unified.jsonl"
            decision = "Confirm topic search query, year range, and open-access vs. institutional source policy before harvesting."
            local_cmd = (
                f"python3 scripts/episteme.py harvest --live --source auto --discipline {disc} "
                f"--mailto you@example.org --year-min 2018 --year-max 2026 --query \"<topic>\" "
                f"--out-json {ws_disp}/discovery/02_harvest_report.json "
                f"--out-jsonl {ws_disp}/discovery/02_corpus_unified.jsonl "
                f"--queue-csv {ws_disp}/requests/author_pdf_queue.csv"
            )
            prompt_body = (
                f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) is initialized at Stage 0.\n"
                "Propose the exact Boolean/semantic query string and year window for live harvesting (no fabricated citations), then pause at HCP 1."
            )
        elif not ideate_path.is_file():
            stage_from, stage_to, hcp = 1, 1, "HCP 1"
            chat_mode = "SAME CHAT"
            missing_prereq = "discovery/03_landscape_ideation.json"
            decision = "Run 5-signal ideation on the harvested corpus and select your target research angle (`selected_idea_id`)."
            local_cmd = (
                f"python3 scripts/episteme.py ideate --input {harvest_path.as_posix()} "
                f"--article-type {art} --discipline {disc} "
                f"--out-json {ws_disp}/discovery/03_landscape_ideation.json "
                f"--out-md {ws_disp}/handoffs/02_problem-options_{slug}.md"
            )
            attachments = [harvest_path]
            prompt_body = (
                f"Run Stage 1 ideation review for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
                "Review the harvested corpus landscape, flag review saturation or OA shortages, and pause at HCP 1 for author idea selection."
            )
        elif not eb_path.is_file():
            stage_from, stage_to, hcp = 1, 2, "HCP 2"
            chat_mode = "SAME CHAT"
            missing_prereq = "discovery/evidence_boundary.json"
            decision = "Approve the 3-way evidence boundary (`strict_confirmed` / `adjacent_context` / `opposite_question_exclude`) and `writability_verdict`."
            local_cmd = f"python3 scripts/episteme.py validate"
            attachments = [ideate_path]
            prompt_body = (
                f"HCP 1 approved for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
                "Draft crisp phrase-level `discovery/evidence_boundary.json` criteria and a numbered `discovery/outline.json` from the attached ideation map. Pause at HCP 2."
            )
        elif not qm_path.is_file():
            stage_from, stage_to, hcp = 2, 3, "HCP 3"
            chat_mode = "SAME CHAT"
            missing_prereq = "discovery/01_question_matrix.json"
            decision = "Approve the deduplicated <=500-char subsection question matrix (and outline) before batch retrieval."
            local_cmd = (
                f"python3 scripts/episteme.py questions --outline {ws_disp}/discovery/outline.json "
                f"--evidence-boundary {ws_disp}/discovery/evidence_boundary.json --discipline {disc} "
                f"--prune-duplicates --out-json {ws_disp}/discovery/01_question_matrix.json "
                f"--out-csv {ws_disp}/discovery/01_leapspace_batches.csv"
            )
            attachments = [p for p in [eb_path, outline_path] if p.is_file()]
            prompt_body = (
                f"HCP 2 approved for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
                "Validate the <=500-char subsection question matrix and discipline-adapted angles before Stage 3 retrieval. Pause at HCP 3."
            )
        elif not pool_path.is_file():
            stage_from, stage_to, hcp = 3, 4, "HCP 4"
            chat_mode = "SAME CHAT"
            missing_prereq = "synthesis/master_reference_pool.json"
            decision = "Approve batch curation, resolve `Q3_Q4_flagged` / contradiction rows, and verify Section 1..N boundaries."
            if sb_path.is_file():
                local_cmd = (
                    f"python3 scripts/episteme.py curate --mode section-batches --input {sb_path.as_posix()} "
                    f"--evidence-boundary {ws_disp}/discovery/evidence_boundary.json --discipline {disc} "
                    f"--out-sections-dir {ws_disp}/discovery/sections "
                    f"--out-master {ws_disp}/synthesis/master_reference_pool"
                )
                attachments = [qm_path, eb_path]
            else:
                local_cmd = (
                    f"python3 scripts/episteme.py harvest --input-records {harvest_path.as_posix()} "
                    f"--from-question-matrix {qm_path.as_posix()} --discipline {disc} "
                    f"--out-section-batches {ws_disp}/discovery/section_batches.json "
                    f"--queue-csv {ws_disp}/requests/author_pdf_queue.csv"
                )
                attachments = [qm_path, eb_path]
            prompt_body = (
                f"HCP 3 approved for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
                "Review section-batch mapping and boundary classification into `synthesis/master_reference_pool.json`. Pause at HCP 4."
            )
        elif not packets:
            stage_from, stage_to, hcp = 4, 4, "HCP 4"
            chat_mode = "SAME CHAT"
            missing_prereq = "discovery/packets/packet_<id>.md"
            sec_id = (section or "1").strip()
            decision = "Build isolated section drafting packet(s) and approve conceptual figure blueprints (no AI image generation)."
            local_cmd = (
                f"python3 scripts/episteme.py packet --section-id {sec_id} "
                f"--master-pool {pool_path.as_posix()} --discipline {disc} "
                f"--out-packet {ws_disp}/discovery/packets/packet_{sec_id}.md"
            )
            attachments = [pool_path]
            prompt_body = (
                f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) has `master_reference_pool.json` verified.\n"
                f"Build `discovery/packets/packet_{sec_id}.md` locally first, then confirm there are no misclassified papers before drafting. Pause at HCP 4."
            )
        elif draft_path is None:
            sel = _next_undrafted_packet(ws, section)
            assert sel is not None
            sec_id, pkt_path = sel
            stage_from, stage_to, hcp = 4, 5, "HCP 5"
            chat_mode = "OPEN FRESH CHAT"
            decision = f"Confirm no misclassified papers in Section `{sec_id}` packet and approve drafting strictly from allow-listed citations."
            local_cmd = (
                f"python3 scripts/episteme.py verify-refs --input {ws_disp}/manuscript/section_{sec_id}.md "
                f"--master-pool {pool_path.as_posix()} --discipline {disc} "
                f"--out-mendeley-csv {ws_disp}/references/mendeley_binding_checklist.csv"
            )
            attachments = [pkt_path]
            prompt_body = (
                f"HCP 4 approved for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
                f"Draft ONLY Section {sec_id} from the attached `{pkt_path.name}` using plain scientific English and "
                "allow-listed `(Author et al., Year)` tags. Include 1 manual Figure callout if applicable, emit a continuity brief "
                "of at most 10 lines for the next section, and end with the Stage 5 Relay Card pausing at HCP 5."
            )
        elif not mendeley_path.is_file():
            stage_from, stage_to, hcp = 5, 5, "HCP 5"
            chat_mode = "SAME CHAT"
            decision = "Verify thesis voice, zero unmatched/retracted citations, and emit appearance-order Mendeley binding CSV."
            local_cmd = (
                f"python3 scripts/episteme.py verify-refs --input {draft_path.as_posix()} "
                f"--master-pool {pool_path.as_posix()} --discipline {disc} "
                f"--out-mendeley-csv {ws_disp}/references/mendeley_binding_checklist.csv"
            )
            attachments = [draft_path, pool_path]
            prompt_body = (
                f"Audit `{draft_path.name}` for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) against "
                "the attached master reference pool. Flag any ungrounded claim, opposite-question leak, or unit drift. Pause at HCP 5."
            )
        else:
            stage_from, stage_to, hcp = 5, 6, "HCP 6"
            chat_mode = "OPEN FRESH CHAT"
            decision = "Sign off on Review Board scorecard, preflight gates, AI-use disclosure, and manual Mendeley/Zotero Word binding."
            local_cmd = (
                f"python3 scripts/episteme.py preflight --input {draft_path.as_posix()} "
                f"--profile elsevier --article-type {art}"
            )
            attachments = [draft_path, mendeley_path]
            prompt_body = (
                f"Perform a strictly read-only Stage 6 adversarial review of `{draft_path.name}` for workspace `{slug}` "
                f"(`{art}`, `{disc}`, strategy `{strategy}`). Score all 8 axes, list blockers without ghostwriting, and pause at HCP 6."
            )

    attachment_info = [_file_telemetry(p, ws) for p in attachments if p.is_file()]
    upload_warnings = [
        (
            f"[UPLOAD_SIZE_WARNING] `{a['relative_path']}` is {a['size_kb']} KB / {a['lines']} lines "
            f"(exceeds {UPLOAD_MAX_KB:.0f} KB or {UPLOAD_MAX_LINES} lines). "
            "Chunk the file or run local CLI/MCP verification instead of pasting into a web chat."
        )
        for a in attachment_info
        if a["oversize_warning"]
    ]

    full_prompt = _tailor_prompt(app, prompt_body)
    return {
        "schema_version": "0.1.0",
        "workspace": ws_disp,
        "profile": prof,
        "target_app": app,
        "target_app_label": app_label,
        "stage_from": stage_from,
        "stage_to": stage_to,
        "hcp_gate": hcp,
        "chat_mode": chat_mode,
        "verified_artifacts": verified,
        "missing_prerequisite": missing_prereq,
        "scientific_decision": decision,
        "local_verification_command": local_cmd,
        "attachments": attachment_info,
        "upload_warnings": upload_warnings,
        "copy_paste_prompt": full_prompt,
    }


def render_relay_card(card: dict[str, Any]) -> str:
    header = f"## Next Move (Relay Card — Stage {card['stage_from']} -> Stage {card['stage_to']} | {card['hcp_gate']})"
    verified_str = " · ".join(card["verified_artifacts"])
    if card.get("missing_prerequisite"):
        verified_str += f" | **Missing prerequisite:** `{card['missing_prerequisite']}`"

    att_lines = []
    if card["attachments"]:
        for a in card["attachments"]:
            att_lines.append(f"`{a['relative_path']}` ({a['size_kb']} KB, {a['lines']} lines)")
        attach_str = ", ".join(att_lines)
    else:
        attach_str = "None yet (run local verification command first)"

    lines = [
        header,
        f"1. **Completed & Verified:** {verified_str}",
        f"2. **Your Scientific Decision ({card['hcp_gate']}):** {card['scientific_decision']}",
        f"3. **Local Verification Command:** `{card['local_verification_command']}`",
        f"4. **Where to Go Next & Copy-Paste Prompt:** **{card['chat_mode']}** in **{card['target_app_label']}** — Attach: {attach_str}",
    ]
    for warn in card["upload_warnings"]:
        lines.append(f"   - {warn}")
    lines.append("   - Copy-Paste Prompt:")
    for pline in card["copy_paste_prompt"].splitlines():
        lines.append(f"     > {pline}")
    lines.append("")
    return "\n".join(lines)


def _update_active_resume_pointer(ws: Path, card: dict[str, Any], next_prompt_rel: str) -> None:
    resume_path = ws / "state" / "ACTIVE_RESUME.md"
    resume_path.parent.mkdir(parents=True, exist_ok=True)
    pointer_block = "\n".join(
        [
            "## Next Move Pointer",
            f"- **Stage Transition**: Stage {card['stage_from']} -> Stage {card['stage_to']} (`{card['hcp_gate']}`)",
            f"- **Target Surface**: {card['chat_mode']} in {card['target_app_label']}",
            f"- **Saved Relay Card**: `{next_prompt_rel}`",
            f"- **Local Command**: `{card['local_verification_command']}`",
            "",
        ]
    )
    if resume_path.is_file():
        existing = resume_path.read_text(encoding="utf-8")
        pattern = re.compile(r"(?ms)^## Next Move Pointer\n.*?(?=^## |\Z)")
        if pattern.search(existing):
            updated = pattern.sub(pointer_block, existing)
        else:
            sep = "\n\n" if existing.strip() and not existing.endswith("\n\n") else ""
            updated = existing + sep + pointer_block
    else:
        updated = f"# ACTIVE_RESUME — `{card['profile']['slug']}`\n\n" + pointer_block
    resume_path.write_text(updated, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="relay_conductor.py",
        description="Emit a deterministic 4-Part Relay Card for the next verified stage and HCP gate in a workspace.",
    )
    parser.add_argument("--workspace", required=True, help="Workspace path or slug under workspace/.")
    parser.add_argument("--target-app", choices=TARGET_APPS, default="auto", help="Target LLM surface (default: auto from manifest.yaml).")
    parser.add_argument("--section", default=None, help="Optional section ID for Stage 5 packet selection.")
    parser.add_argument("--write", action="store_true", help="Write handoffs/next_prompt.md and update state/ACTIVE_RESUME.md pointer.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON payload instead of Markdown.")
    args = parser.parse_args(argv)

    try:
        ws = _resolve_workspace_strict(args.workspace.strip())
        card = build_relay_card(ws, target_app=args.target_app, section=args.section)
        rendered = render_relay_card(card)
        if args.write:
            out_path = ws / "handoffs" / "next_prompt.md"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(rendered, encoding="utf-8")
            _update_active_resume_pointer(ws, card, "handoffs/next_prompt.md")
            card["written_next_prompt"] = out_path.as_posix()
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(card, indent=2))
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
