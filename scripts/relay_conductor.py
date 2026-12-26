#!/usr/bin/env python3
"""Deterministic Relay Conductor generating 4-Part Relay Cards for Episteme R&D workspaces."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

# Reuse canonical state-detection engine so `status` and `next` stay 100% consistent
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from workspace_status import (  # noqa: E402
    _discover_figures_outline,
    _discover_harvest_path,
    _discover_packets,
    _is_locked_evidence_boundary,
    _is_real_draft,
    _is_valid_gold_seeds,
    _is_valid_outline,
    inspect_workspace,
)

TARGET_APPS = ("auto", "gemini", "claude", "chatgpt", "notebooklm", "local")
WEB_CHAT_APPS = frozenset({"gemini", "claude", "chatgpt", "notebooklm"})
NON_NOTEBOOKLM_EXTS = frozenset({".json", ".jsonl", ".csv", ".yaml", ".yml"})
UPLOAD_MAX_KB = 200.0
UPLOAD_MAX_LINES = 1500

APP_LABELS: dict[str, str] = {
    "gemini": "Gemini Skills",
    "claude": "Claude / Cowork",
    "chatgpt": "ChatGPT / Codex",
    "notebooklm": "NotebookLM",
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
    if "notebooklm" in plat:
        return "notebooklm"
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
                for key in ("records", "entries", "items", "questions", "display_assets", "simulated_ideas", "sections"):
                    if isinstance(data.get(key), list):
                        return len(data[key])
    except (OSError, json.JSONDecodeError):
        return None
    return None


def _tailor_prompt(app: str, body: str) -> str:
    if app == "gemini":
        return f"/episteme-rd-orchestrator\n{body}"
    if app == "notebooklm":
        return (
            "[NotebookLM — upload ONLY .md/.txt/.pdf sources (do not upload raw .json/.jsonl/.csv); "
            "ground every answer strictly in uploaded sources with passage citations]\n" + body
        )
    if app == "claude":
        return (
            "[Claude / Cowork — use local stdio MCP tools (`episteme_status`, `episteme_next`, "
            "`episteme_verify_refs`, `episteme_verify_compute`) when available]\n" + body
        )
    if app == "chatgpt":
        return (
            "[ChatGPT / Codex — invoke via `episteme-rd-orchestrator` plugin/skill or Codex `.agents/skills/`]\n"
            + body
        )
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
    state_key = status["state_key"]
    app = _map_platform_to_app(prof["primary_platform"]) if target_app == "auto" else target_app
    app_label = APP_LABELS[app]

    # Artifact paths for accurate telemetry & .md-preferred attachment resolution
    raw_dir = ws / "data" / "raw"
    raw_files = sorted(p for p in raw_dir.rglob("*") if p.is_file() and not p.name.startswith(".")) if raw_dir.is_dir() else []
    harvest_path = _discover_harvest_path(ws)
    ideate_json = ws / "discovery" / "03_landscape_ideation.json"
    ideate_md = ws / "handoffs" / f"02_problem-options_{slug}.md"
    if not ideate_md.is_file():
        alts = sorted((ws / "handoffs").glob("02_problem-options*.md")) if (ws / "handoffs").is_dir() else []
        if alts:
            ideate_md = alts[0]
    eb_path = ws / "discovery" / "evidence_boundary.json"
    outline_path = ws / "discovery" / "outline.json"
    gold_seeds_path = ws / "discovery" / "gold_seeds.json"
    screen_path = ws / "discovery" / "04_screening_triage.json"
    qm_path = ws / "discovery" / "01_question_matrix.json"
    sb_path = ws / "discovery" / "section_batches.json"
    pool_path = ws / "synthesis" / "master_reference_pool.json"
    fig_dir = ws / "manuscript" / "figures"
    tbl_dir = ws / "manuscript" / "tables"
    fig_files = sorted(p for p in fig_dir.glob("*") if p.is_file() and not p.name.startswith(".")) if fig_dir.is_dir() else []
    tbl_files = sorted(p for p in tbl_dir.glob("*") if p.is_file() and not p.name.startswith(".")) if tbl_dir.is_dir() else []
    fig_outline_json = _discover_figures_outline(ws)
    fig_outline_md = ws / "handoffs" / "01_figures-outline.md"
    notes_dir = ws / "notes"
    note_files = sorted(p for p in notes_dir.glob("*.md") if p.is_file() and not p.name.startswith(".")) if notes_dir.is_dir() else []
    packets = _discover_packets(ws)
    packet_map = {sid: p for sid, p in packets}
    draft_path = Path(status["assembled_draft"]) if status["assembled_draft"] else None
    mendeley_path = ws / "references" / "mendeley_binding_checklist.csv"

    # Build verified-artifacts list (explicitly flagging template stubs as NOT verified)
    verified: list[str] = [f"`manifest.yaml` (`{art}`, `{disc}`, `{strategy}`)"]
    if raw_files:
        verified.append(f"`data/raw/` ({len(raw_files)} immutable file(s))")
    if harvest_path is not None:
        cnt = _json_record_count(harvest_path)
        lbl = f" ({cnt} records)" if cnt is not None else ""
        verified.append(f"`{harvest_path.relative_to(ws).as_posix()}`{lbl}")
    if ideate_json.is_file():
        cnt = _json_record_count(ideate_json)
        verified.append("`discovery/03_landscape_ideation.json`" + (f" ({cnt} ideas)" if cnt is not None else ""))
    if _is_locked_evidence_boundary(eb_path):
        verified.append("`discovery/evidence_boundary.json` (locked)")
    if _is_valid_outline(outline_path):
        cnt = _json_record_count(outline_path)
        verified.append("`discovery/outline.json`" + (f" ({cnt} sections)" if cnt is not None else ""))
    if _is_valid_gold_seeds(gold_seeds_path):
        verified.append("`discovery/gold_seeds.json`")
    if screen_path.is_file():
        verified.append("`discovery/04_screening_triage.json`")
    if qm_path.is_file():
        cnt = _json_record_count(qm_path)
        verified.append("`discovery/01_question_matrix.json`" + (f" ({cnt} questions)" if cnt is not None else ""))
    if sb_path.is_file():
        verified.append("`discovery/section_batches.json`")
    if pool_path.is_file():
        cnt = _json_record_count(pool_path)
        verified.append("`synthesis/master_reference_pool.json`" + (f" ({cnt} records)" if cnt is not None else ""))
    if packets:
        verified.append(f"`discovery/packets/` ({len(packets)} packet(s): {', '.join(s for s, _ in packets)})")
    if status["drafted_sections"]:
        verified.append(f"`manuscript/section_*.md` ({len(status['drafted_sections'])} drafted: {', '.join(status['drafted_sections'])})")
    if fig_files:
        verified.append(f"`manuscript/figures/` ({len(fig_files)} file(s))")
    if tbl_files:
        verified.append(f"`manuscript/tables/` ({len(tbl_files)} file(s))")
    if fig_outline_json is not None:
        verified.append(f"`{fig_outline_json.relative_to(ws).as_posix()}`")
    if draft_path is not None and _is_real_draft(draft_path):
        verified.append(f"`{draft_path.relative_to(ws).as_posix()}`")
    if mendeley_path.is_file():
        verified.append("`references/mendeley_binding_checklist.csv`")

    # Determine decision, attachments (.md-preferred), missing prereq, and prompt body per state_key
    missing_prereq: str | None = None
    attachments: list[Path] = []
    decision = ""
    prompt_body = ""
    local_cmd = status["next_command"]

    if state_key == "ff_lock_raw":
        missing_prereq = "data/raw/* (immutable outputs) and manuscript/figures/* (display assets)"
        decision = (
            "Archive locked raw data or computation outputs (`data/raw/raw_compute_outputs.json` or raw CSVs) "
            "AND create display assets (`manuscript/figures/*.svg|png`, `manuscript/tables/*.csv`) before advancing to `ff_ingest_figures`."
        )
        prompt_body = (
            f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) is initialized at Stage 0.\n"
            "Do NOT fabricate measurements or outputs. Define the locked `data/raw/` archive checklist, "
            "reproducible script contract (see `references/artifact-contracts.md` for `raw_compute_outputs.json`), "
            "and planned display assets (`manuscript/figures/`, `manuscript/tables/`), then pause at HCP 1."
        )
    elif state_key == "ff_ingest_figures":
        missing_prereq = "discovery/outline_figures_first.json (Whitesides skeletal outline)"
        decision = "Place locked figures/tables under `manuscript/figures/`, run `ingest-strategy --mode figures-first`, and approve the Methods -> Results -> Discussion -> Intro -> Abstract outline."
        attachments = [p for p in [*fig_files[:3], *tbl_files[:2]] if p.is_file()]
        prompt_body = (
            f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) has locked raw files in `data/raw/`.\n"
            "Confirm the Whitesides drafting order (Methods -> Results -> Discussion -> Introduction -> Abstract) "
            "and list comparator papers needed before drafting. Pause at HCP 2."
        )
    elif state_key == "ff_comparator_harvest":
        missing_prereq = "discovery/02_corpus_unified.jsonl (comparator literature harvest)"
        decision = "Approve comparator search query and run `episteme.py harvest --live` to fetch real peer-reviewed/arXiv comparator records."
        attachments = [fig_outline_md] if fig_outline_md.is_file() else ([fig_outline_json] if fig_outline_json else [])
        prompt_body = (
            f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) has its locked figures-first outline.\n"
            "Propose the targeted comparator query (no fabricated DOIs) for `episteme.py harvest --live`, then pause at HCP 3."
        )
    elif state_key == "ff_comparator_curate":
        missing_prereq = "synthesis/master_reference_pool.json (curated comparator pool)"
        decision = "Run `episteme.py curate --mode flat-corpus` to convert `discovery/02_corpus_unified.jsonl` into `synthesis/master_reference_pool.json`."
        attachments = [harvest_path] if harvest_path is not None else []
        prompt_body = (
            f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) has harvested comparator records.\n"
            "Curate them into `synthesis/master_reference_pool.json` using `episteme.py curate --mode flat-corpus`, then pause at HCP 3."
        )
    elif state_key == "ff_draft":
        missing_prereq = "manuscript/draft_assembled.md (real draft >=80 body words)"
        decision = "Approve drafting Methods, Results, and Discussion strictly from locked display assets, raw compute outputs, and verified comparator pool."
        pref_outline = fig_outline_md if fig_outline_md.is_file() else fig_outline_json
        raw_comp = ws / "data" / "raw" / "raw_compute_outputs.json"
        attachments = [p for p in [pref_outline, raw_comp if raw_comp.is_file() else None, pool_path if pool_path.is_file() else None] if p is not None and p.is_file()]
        if art == "original-research-computational":
            or_checklist = (
                "Required preflight checklist: Methods/Results/Discussion/Abstract, exact metrics + `random_seed` + software versions matching `data/raw/raw_compute_outputs.json`, "
                "explicit **Validation Boundary (`in silico`)** statement, >=1 Markdown figure embed (`![Figure 1](...)`), Markdown summary table (or `Table 1:` caption), **Funding**, and **AI Disclosure**."
            )
        else:
            or_checklist = (
                "Required preflight checklist: Methods/Results/Discussion/Abstract, exact stats/units matching `data/raw/`, "
                ">=1 figure + >=1 table, **Funding**, and **AI Disclosure**."
            )
        prompt_body = (
            f"HCP 2/3 approved for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
            "Draft Methods, Results, and Discussion strictly from the attached locked outline and verified raw metrics "
            "(exact numeric parity required for `verify-compute`; no invented numbers or DOIs). "
            f"{or_checklist} Save as `manuscript/draft_assembled.md` and pause at HCP 5."
        )
    elif state_key == "ff_verify_preflight":
        decision = "Approve final compute/numeric parity, comparator citation verification, SI unit check, and track-specific preflight."
        attachments = [p for p in [draft_path, mendeley_path if mendeley_path.is_file() else None] if p is not None and p.is_file()]
        prompt_body = (
            f"Perform a read-only Stage 6 adversarial review and preflight sign-off on `{draft_path.name if draft_path else 'draft_assembled.md'}` "
            f"for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`). Never rewrite the author's thesis; pause at HCP 6."
        )
    elif state_key == "mr_await_draft":
        missing_prereq = "manuscript/*.md|.qmd (existing draft >=80 body words)"
        decision = "Place the existing manuscript draft under `manuscript/` before running reverse-outline audit."
        prompt_body = (
            f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) is awaiting the existing draft inside `manuscript/`. "
            "Do NOT generate a replacement manuscript. Pause at HCP 1."
        )
    elif state_key == "mr_reverse_outline":
        decision = "Review non-destructive reverse-outline redundancy, uncited-number, and SI unit-drift findings before revising."
        attachments = [draft_path] if draft_path else []
        prompt_body = (
            f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) is in manuscript-rescue mode.\n"
            "Audit the attached draft non-destructively for structure, redundancy, uncited numbers, and SI unit drift, "
            "then propose minimal diffs without ghostwriting. Pause at HCP 5."
        )
    elif state_key == "mr_preflight":
        decision = "Sign off on final preflight gates and read-only Senior-Professor audit."
        attachments = [p for p in [draft_path, mendeley_path if mendeley_path.is_file() else None] if p is not None and p.is_file()]
        prompt_body = (
            f"Perform a strictly read-only Stage 6 adversarial review of `{draft_path.name if draft_path else 'draft_assembled.md'}` "
            f"for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`). Pause at HCP 6."
        )
    elif state_key == "an_ingest_notes":
        missing_prereq = "notes/*.md (page-pinned atomic notes)" if not note_files else "synthesis/master_reference_pool.json"
        decision = "Confirm page-pinned atomic note frontmatter (`title`, `year`, `doi`, `authors`, `section_id`) and ingest into master pool."
        attachments = note_files[:3]
        prompt_body = (
            f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) uses atomic Zettelkasten notes.\n"
            "Validate note frontmatter and propose section clusters before running `ingest-strategy --mode atomic-notes`. Pause at HCP 3."
        )
    elif state_key == "an_build_packet":
        missing_prereq = "discovery/packets/packet_<id>.md"
        sec_id = (section or (status["outline_sections"][0] if status["outline_sections"] else "1")).strip()
        decision = f"Compile isolated drafting packet for Section `{sec_id}` from verified Zettelkasten pool."
        attachments = [pool_path] if pool_path.is_file() else []
        prompt_body = (
            f"Compile `discovery/packets/packet_{sec_id}.md` locally for workspace `{slug}`, confirm zero misclassified notes, and pause at HCP 4."
        )
    elif state_key == "an_draft":
        sec_id = (section or (status["undrafted_sections"][0] if status["undrafted_sections"] else packets[0][0])).strip()
        pkt = packet_map.get(sec_id, packets[0][1])
        decision = f"Draft Section `{sec_id}` strictly from allow-listed citations in `{pkt.name}`."
        attachments = [pkt]
        prompt_body = (
            f"HCP 4 approved for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
            f"Draft ONLY Section {sec_id} from `{pkt.name}` into `manuscript/section_{sec_id}.md` with a <=10-line continuity brief. Pause at HCP 5."
        )
    elif state_key == "an_verify_preflight":
        decision = "Sign off on verified citations, reverse-outline audit, and final preflight."
        attachments = [p for p in [draft_path, mendeley_path if mendeley_path.is_file() else None] if p is not None and p.is_file()]
        prompt_body = (
            f"Perform a read-only Stage 6 adversarial review of `{draft_path.name if draft_path else 'draft_assembled.md'}` "
            f"for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`). Pause at HCP 6."
        )
    elif state_key == "qm_harvest":
        missing_prereq = "discovery/02_corpus_unified.jsonl"
        decision = "Confirm topic search query, year range, and open-access vs. institutional source policy before harvesting."
        prompt_body = (
            f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) is initialized at Stage 0.\n"
            "Propose the exact Boolean/semantic query string and year window for live harvesting (no fabricated citations), then pause at HCP 1."
        )
    elif state_key == "qm_ideate":
        missing_prereq = "discovery/03_landscape_ideation.json"
        decision = "Run 5-signal ideation on the harvested corpus and select your target research angle (`selected_idea_id`)."
        if ideate_md.is_file():
            attachments = [ideate_md]
        elif harvest_path is not None:
            attachments = [harvest_path]
        prompt_body = (
            f"Run Stage 1 ideation review for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
            "Review the harvested corpus landscape, flag review saturation or OA shortages, and pause at HCP 1 for author idea selection."
        )
    elif state_key == "qm_lock_boundary_outline":
        missing_parts = []
        if not _is_locked_evidence_boundary(eb_path):
            missing_parts.append("locked discovery/evidence_boundary.json (status='locked')")
        if not _is_valid_outline(outline_path):
            missing_parts.append("valid discovery/outline.json")
        if art == "systematic-review" and not _is_valid_gold_seeds(gold_seeds_path):
            missing_parts.append("optional/recommended discovery/gold_seeds.json (>=3 real DOIs)")
        missing_prereq = ", ".join(missing_parts)
        decision = (
            "Approve and lock the 3-way evidence boundary (`status: \"locked\"`, crisp multi-word exclusion phrases) "
            "AND create valid `discovery/outline.json` (`sections: [{id, title, focus}]`)"
            + (" plus `discovery/gold_seeds.json` (>=3 real seed DOIs from `02_corpus_unified.jsonl`)." if art == "systematic-review" else ".")
        )
        attachments = [ideate_md] if ideate_md.is_file() else ([ideate_json] if ideate_json.is_file() else [])
        extra_sr = (
            " Also select >=3 real seed DOIs present in `02_corpus_unified.jsonl` for `discovery/gold_seeds.json`."
            if art == "systematic-review" else ""
        )
        prompt_body = (
            f"HCP 1 approved for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
            "Using `references/artifact-contracts.md` and `references/outline.schema.json`, draft:\n"
            "1) `discovery/evidence_boundary.json` with `\"status\": \"locked\"` and crisp multi-word exclusion phrases (no template placeholders).\n"
            "2) `discovery/outline.json` with numbered `sections` (`id`, `title`, `focus`)."
            f"{extra_sr}\nPause at HCP 2 for author lock before Stage 3."
        )
    elif state_key == "qm_sr_screen":
        missing_prereq = "discovery/04_screening_triage.json" + ("" if _is_valid_gold_seeds(gold_seeds_path) else " (requires discovery/gold_seeds.json with >=3 real DOIs)")
        decision = (
            "Confirm >=3 real gold-seed DOIs from `02_corpus_unified.jsonl` in `discovery/gold_seeds.json` and run dual-screening PRISMA triage."
            if not _is_valid_gold_seeds(gold_seeds_path)
            else "Run SR dual-screening triage (`04_screening_triage.json` + `04_prisma_counts.json`) and verify 100% gold-seed recall."
        )
        attachments = [ideate_md] if ideate_md.is_file() else ([harvest_path] if harvest_path else [])
        prompt_body = (
            f"HCP 2 approved for systematic review workspace `{slug}` (`{art}`, `{disc}`).\n"
            + (
                "Select at least 3 real seed DOIs directly from `02_corpus_unified.jsonl` for `discovery/gold_seeds.json` "
                "(no fabricated DOIs), then run `episteme.py screen` for PRISMA triage. Pause at HCP 3."
                if not _is_valid_gold_seeds(gold_seeds_path)
                else "Review the SR screening triage command and gold-seed recall check before generating the Question Matrix. Pause at HCP 3."
            )
        )
    elif state_key == "qm_questions":
        missing_prereq = "discovery/01_question_matrix.json"
        decision = "Approve the deduplicated <=500-char subsection question matrix before Stage 3 batch retrieval."
        attachments = [p for p in [outline_path, eb_path] if p.is_file()]
        prompt_body = (
            f"HCP 2 approved for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
            "Validate the <=500-char subsection question matrix and discipline-adapted angles before Stage 3 retrieval. Pause at HCP 3."
        )
    elif state_key == "qm_section_batches":
        missing_prereq = "discovery/section_batches.json"
        decision = "Map the harvested corpus to the locked question matrix to emit `discovery/section_batches.json`."
        attachments = [qm_path] if qm_path.is_file() else []
        prompt_body = (
            f"Run Stage 3B section-batch mapping for workspace `{slug}` (`{art}`, `{disc}`), inspect batch coverage per subsection, and pause at HCP 3."
        )
    elif state_key == "qm_curate":
        missing_prereq = "synthesis/master_reference_pool.json"
        decision = "Approve batch curation, resolve `Q3_Q4_flagged` / contradiction rows, and verify Section 1..N boundaries."
        attachments = [qm_path, eb_path]
        prompt_body = (
            f"HCP 3 approved for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
            "Review section-batch mapping and boundary classification into `synthesis/master_reference_pool.json`. Pause at HCP 4."
        )
    elif state_key == "qm_packet":
        sec_id = (
            section
            or (status["undrafted_sections"][0] if status["undrafted_sections"] else (status["outline_sections"][0] if status["outline_sections"] else "1"))
        ).strip()
        missing_prereq = f"discovery/packets/packet_{sec_id}.md"
        decision = f"Build isolated drafting packet for Section `{sec_id}` (chaining prior continuity if available) and approve conceptual figure blueprints (no AI image generation)."
        attachments = [pool_path] if pool_path.is_file() else []
        prompt_body = (
            f"Workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`) has `master_reference_pool.json` verified.\n"
            f"Build `discovery/packets/packet_{sec_id}.md` locally first, then confirm there are no misclassified papers before drafting. Pause at HCP 4."
        )
    elif state_key == "qm_draft_section":
        if section and section.strip() in packet_map:
            sec_id = section.strip()
        elif section:
            raise FileNotFoundError(
                f"Requested packet for section '{section.strip()}' not found under {ws / 'discovery' / 'packets'}. "
                f"Available sections: {', '.join(s for s, _ in packets)}."
            )
        else:
            sec_id = status["undrafted_sections"][0] if status["undrafted_sections"] else packets[0][0]
        pkt_path = packet_map[sec_id]
        decision = f"Confirm no misclassified papers in Section `{sec_id}` packet and draft strictly from allow-listed citations."
        attachments = [pkt_path]
        cont_note = f"`handoffs/continuity_{sec_id}.md` (`<=10` lines)"
        prompt_body = (
            f"HCP 4 approved for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`).\n"
            f"Draft ONLY Section {sec_id} from the attached `{pkt_path.name}` into `manuscript/section_{sec_id}.md` "
            f"using plain scientific English and allow-listed `(Author et al., Year)` tags. Include 1 manual Figure callout "
            f"if applicable, emit {cont_note} for the next section, and end with the Stage 5 Relay Card pausing at HCP 5."
        )
    elif state_key == "qm_assemble_draft":
        missing_prereq = "manuscript/draft_assembled.md"
        decision = "Assemble all drafted `manuscript/section_*.md` files into `manuscript/draft_assembled.md` with required track preflight sections and run citation verification."
        attachments = [ws / "manuscript" / f"section_{s}.md" for s in status["drafted_sections"][:4] if (ws / "manuscript" / f"section_{s}.md").is_file()]
        sr_checklist = (
            " Required `systematic-review` preflight checklist: Title, Abstract, PRISMA screening counts (`screened`, `excluded`, `included`), "
            "dedicated **Risk of Bias** subsection, >=1 Markdown figure/diagram reference (`![Figure 1](...)`), **Funding**, and **AI Disclosure**."
            if art == "systematic-review"
            else " Include Title, Abstract, **Funding**, and **AI Disclosure**."
        )
        prompt_body = (
            f"All outline sections are drafted for workspace `{slug}`. Assemble them into `manuscript/draft_assembled.md` "
            f"without altering thesis voice or inventing citations.{sr_checklist} Then run Stage 5 verification and pause at HCP 5."
        )
    else:
        decision = "Sign off on Review Board scorecard, `verify-refs`, `reverse-outline --strict`, `preflight`, and manual Mendeley/Zotero binding."
        attachments = [p for p in [draft_path, mendeley_path if mendeley_path.is_file() else None] if p is not None and p.is_file()]
        prompt_body = (
            f"Perform a strictly read-only Stage 6 adversarial review of `{draft_path.name if draft_path else 'draft_assembled.md'}` "
            f"for workspace `{slug}` (`{art}`, `{disc}`, strategy `{strategy}`). Score all 8 axes, list blockers without ghostwriting, and pause at HCP 6."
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

    format_notes: list[str] = []
    if app in WEB_CHAT_APPS:
        for a in attachment_info:
            ext = Path(a["relative_path"]).suffix.lower()
            if ext in NON_NOTEBOOKLM_EXTS:
                if app == "notebooklm":
                    format_notes.append(
                        f"[FORMAT_NOTE] NotebookLM accepts `.md`/`.txt`/`.pdf` (not raw `{ext}`). "
                        f"Convert or summarize `{a['relative_path']}` into a compact `.md` digest before uploading."
                    )
                else:
                    format_notes.append(
                        f"[FORMAT_NOTE] `{a['relative_path']}` is `{ext}`; prefer a companion `.md` brief "
                        "(e.g., `handoffs/*.md` or `discovery/packets/*.md`) when uploading to web chat."
                    )

    full_prompt = _tailor_prompt(app, prompt_body)
    return {
        "schema_version": "0.2.0",
        "workspace": ws_disp,
        "profile": prof,
        "state_key": state_key,
        "target_app": app,
        "target_app_label": app_label,
        "stage_from": status["stage_from"],
        "stage_to": status["stage_to"],
        "hcp_gate": status["active_hcp_gate"],
        "chat_mode": status["chat_mode"],
        "verified_artifacts": verified,
        "missing_prerequisite": missing_prereq,
        "scientific_decision": decision,
        "local_verification_command": local_cmd,
        "attachments": attachment_info,
        "upload_warnings": upload_warnings,
        "format_notes": format_notes,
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
    for note in card.get("format_notes", []):
        lines.append(f"   - {note}")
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
