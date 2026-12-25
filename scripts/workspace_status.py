#!/usr/bin/env python3
"""Workspace-aware onboarding & stage status navigator for Episteme R&D (episteme-rd)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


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


def _first_draft(ws: Path) -> Path | None:
    mdir = ws / "manuscript"
    if not mdir.is_dir():
        return None
    for ext in ("*.md", "*.qmd"):
        matches = sorted(p for p in mdir.glob(ext) if p.is_file() and p.name != "manuscript.qmd")
        if matches:
            return matches[0]
    fallback = mdir / "manuscript.qmd"
    return fallback if fallback.is_file() else None


def inspect_workspace(ws: Path) -> dict[str, Any]:
    ws_disp = ws.as_posix().rstrip("/")
    profile = _parse_manifest_fields(ws / "manifest.yaml")
    strategy = profile["workflow_strategy"] or "question-matrix-curated"
    art = profile["article_type"] or "critical-review"
    disc = profile["discipline"] or "interdisciplinary-bridging"
    plat = profile["primary_platform"] or "hybrid-relay"

    raw_present = _has_files(ws / "data/raw")
    harvest_present = (ws / "discovery/02_harvest_report.json").is_file() or (ws / "discovery/02_corpus_unified.jsonl").is_file() or any((ws / "discovery").glob("02_*.json"))
    ideate_present = (ws / "discovery/03_landscape_ideation.json").is_file()
    eb_present = (ws / "discovery/evidence_boundary.json").is_file()
    qm_present = (ws / "discovery/01_question_matrix.json").is_file()
    screen_present = (ws / "discovery/04_screening_triage.json").is_file()
    pool_present = (ws / "synthesis/master_reference_pool.json").is_file()
    packets_present = _has_files(ws / "discovery/packets", "*.md")
    fig_present = _has_files(ws / "manuscript/figures")
    fig_outline_present = (ws / "discovery/figures_outline.json").is_file() or (ws / "discovery/outline_figures_first.json").is_file()
    draft_path = _first_draft(ws)
    draft_present = draft_path is not None
    mendeley_present = (ws / "references/mendeley_binding_checklist.csv").is_file()
    resume_present = (ws / "state/ACTIVE_RESUME.md").is_file()

    if strategy == "figures-first-empirical":
        checks = [
            ("raw_data_locked", raw_present, "data/raw/*"),
            ("display_assets", fig_present, "manuscript/figures/*"),
            ("figures_outline", fig_outline_present, "discovery/figures_outline.json"),
            ("comparator_pool", pool_present, "synthesis/master_reference_pool.json"),
            ("manuscript_draft", draft_present, "manuscript/*.md|.qmd"),
            ("mendeley_checklist", mendeley_present, "references/mendeley_binding_checklist.csv"),
        ]
        if not raw_present:
            stage, hcp = "Stage 1 — Lock Raw Data / Outputs", "HCP 1"
            nxt = f"python3 scripts/episteme.py status --workspace {ws_disp}"
        elif not fig_present:
            stage, hcp = "Stage 2 — Lock Figures & Tables", "HCP 2"
            nxt = f"python3 scripts/episteme.py route --workspace {ws_disp} --stage 2"
        elif not fig_outline_present:
            stage, hcp = "Stage 2 — Ingest Display Assets", "HCP 2"
            nxt = (
                f"python3 scripts/episteme.py ingest-strategy --mode figures-first "
                f"--figures-dir {ws_disp}/manuscript/figures --raw-data-dir {ws_disp}/data/raw "
                f"--out-outline {ws_disp}/discovery/figures_outline.json "
                f"--out-md {ws_disp}/handoffs/01_figures-outline.md"
            )
        elif not draft_present:
            stage, hcp = "Stage 4 — Draft Methods -> Results -> Discussion", "HCP 4"
            nxt = f"python3 scripts/episteme.py route --workspace {ws_disp} --stage 4"
        elif not mendeley_present and pool_present:
            stage, hcp = "Stage 5 — Verify Citations & Compute Parity", "HCP 5"
            nxt = (
                f"python3 scripts/episteme.py verify-refs --input {draft_path.as_posix()} "
                f"--master-pool {ws_disp}/synthesis/master_reference_pool.json "
                f"--out-mendeley-csv {ws_disp}/references/mendeley_binding_checklist.csv"
            )
        else:
            stage, hcp = "Stage 6 — Preflight & Final Sign-off", "HCP 6"
            dstr = draft_path.as_posix() if draft_path else f"{ws_disp}/manuscript/manuscript.qmd"
            nxt = f"python3 scripts/episteme.py preflight --input {dstr} --profile elsevier --article-type {art}"
    else:
        checks = [
            ("harvest_corpus", harvest_present, "discovery/02_corpus_unified.jsonl"),
            ("landscape_ideation", ideate_present, "discovery/03_landscape_ideation.json"),
            ("evidence_boundary", eb_present, "discovery/evidence_boundary.json"),
            ("question_matrix", qm_present, "discovery/01_question_matrix.json"),
            ("screening_triage", screen_present, "discovery/04_screening_triage.json"),
            ("master_reference_pool", pool_present, "synthesis/master_reference_pool.json"),
            ("section_packets", packets_present, "discovery/packets/*.md"),
            ("manuscript_draft", draft_present, "manuscript/*.md|.qmd"),
            ("mendeley_checklist", mendeley_present, "references/mendeley_binding_checklist.csv"),
        ]
        if not harvest_present:
            stage, hcp = "Stage 1 — Landscape Harvest", "HCP 1"
            nxt = (
                f"python3 scripts/episteme.py harvest --live --source auto --discipline {disc} "
                f"--mailto you@example.org --query \"<topic>\" "
                f"--out-json {ws_disp}/discovery/02_harvest_report.json "
                f"--out-jsonl {ws_disp}/discovery/02_corpus_unified.jsonl "
                f"--queue-csv {ws_disp}/requests/author_pdf_queue.csv"
            )
        elif not ideate_present:
            stage, hcp = "Stage 1 — 5-Signal Ideation", "HCP 1"
            nxt = (
                f"python3 scripts/episteme.py ideate --input {ws_disp}/discovery/02_corpus_unified.jsonl "
                f"--article-type {art} --discipline {disc} "
                f"--out-json {ws_disp}/discovery/03_landscape_ideation.json "
                f"--out-md {ws_disp}/handoffs/02_problem-options_{profile['slug']}.md"
            )
        elif not eb_present:
            stage, hcp = "Stage 2 — Evidence Boundary Lock", "HCP 2"
            nxt = f"python3 scripts/episteme.py route --workspace {ws_disp} --stage 2"
        elif not qm_present:
            stage, hcp = "Stage 3 — Question Matrix", "HCP 3"
            nxt = (
                f"python3 scripts/episteme.py questions --outline {ws_disp}/discovery/outline.json "
                f"--evidence-boundary {ws_disp}/discovery/evidence_boundary.json --discipline {disc} "
                f"--prune-duplicates --out-json {ws_disp}/discovery/01_question_matrix.json "
                f"--out-csv {ws_disp}/discovery/01_leapspace_batches.csv"
            )
        elif not pool_present:
            stage, hcp = "Stage 4 — Curate Master Reference Pool", "HCP 4"
            nxt = (
                f"python3 scripts/episteme.py curate --mode section-batches "
                f"--input {ws_disp}/discovery/section_batches.json "
                f"--evidence-boundary {ws_disp}/discovery/evidence_boundary.json "
                f"--discipline {disc} "
                f"--out-sections-dir {ws_disp}/discovery/sections "
                f"--out-master {ws_disp}/synthesis/master_reference_pool"
            )
        elif not packets_present:
            stage, hcp = "Stage 4 — Build Isolated Drafting Packets", "HCP 4"
            nxt = (
                f"python3 scripts/episteme.py packet --section-id 1 "
                f"--master-pool {ws_disp}/synthesis/master_reference_pool.json "
                f"--discipline {disc} --out-packet {ws_disp}/discovery/packets/packet_1.md"
            )
        elif not draft_present:
            stage, hcp = "Stage 5 — Isolated Section Drafting", "HCP 5"
            nxt = f"python3 scripts/episteme.py route --workspace {ws_disp} --stage 5"
        elif not mendeley_present:
            stage, hcp = "Stage 5 — Verify Citations", "HCP 5"
            nxt = (
                f"python3 scripts/episteme.py verify-refs --input {draft_path.as_posix()} "
                f"--master-pool {ws_disp}/synthesis/master_reference_pool.json "
                f"--discipline {disc} "
                f"--out-mendeley-csv {ws_disp}/references/mendeley_binding_checklist.csv"
            )
        else:
            stage, hcp = "Stage 6 — Preflight & Review Board", "HCP 6"
            dstr = draft_path.as_posix() if draft_path else f"{ws_disp}/manuscript/manuscript.qmd"
            nxt = f"python3 scripts/episteme.py preflight --input {dstr} --profile elsevier --article-type {art}"

    return {
        "schema_version": "0.1.0",
        "workspace": ws_disp,
        "profile": {
            "slug": profile["slug"],
            "article_type": art,
            "discipline": disc,
            "workflow_strategy": strategy,
            "primary_platform": plat,
        },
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
