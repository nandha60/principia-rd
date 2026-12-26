#!/usr/bin/env python3
"""Verify cross-platform parity and build legacy shards + native Gemini, Claude/Cowork, and ChatGPT/Codex SKILL.md ZIP bundles."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any

CANONICAL_PLUGIN_NAME = "episteme-rd-kernel"
ORCHESTRATOR_SKILL = "episteme-rd-orchestrator"
BUNDLE_VERSION = "2.5.1"
MAX_BUNDLE_FILES = 39

INCLUDE_PATHS = (
    "AGENTS.md",
    "plugin.json",
    "hooks.json",
    "mcp_config.json",
    ".agents/plugins/marketplace.json",
    ".claude-plugin/plugin.json",
    ".claude-plugin/marketplace.json",
    "schemas",
    ".agents/skills",
    "adapters",
    "scripts",
)

MODULAR_SKILLS = (
    "setup-episteme",
    "epistemic-perspective-engine",
    "prisma-s-calibration",
    "contradiction-and-reconciler",
    "grounded-humanizer-and-linter",
)

ALLOWED_TEXT_EXTENSIONS = frozenset({".md", ".yaml", ".yml", ".json", ".csv", ".txt", ".pdf"})

ORCHESTRATOR_REFERENCES: tuple[tuple[str, str], ...] = (
    ("AGENTS.md", "AGENTS.md"),
    ("docs/WORKFLOW_V2_LEAN.md", "WORKFLOW_V2_LEAN.md"),
    ("docs/ARCHITECTURE.md", "ARCHITECTURE.md"),
    ("schemas/workflow-strategies.yaml", "workflow-strategies.yaml"),
    ("schemas/platform-routing.yaml", "platform-routing.yaml"),
    ("schemas/evidence-boundary.schema.json", "evidence-boundary.schema.json"),
    ("schemas/outline.schema.json", "outline.schema.json"),
    (".agents/skills/discipline-lens-adapter/references/article-type-protocols.yaml", "article-type-protocols.yaml"),
    (".agents/skills/discipline-lens-adapter/references/discipline-profiles.yaml", "discipline-profiles.yaml"),
)

SUPPORTED_STRATEGIES = (
    "question-matrix-curated",
    "figures-first-empirical",
    "atomic-notes-zettelkasten",
    "manuscript-rescue-revision",
)

SUPPORTED_PLATFORMS = (
    "gemini-web-antigravity",
    "chatgpt-project-plugins",
    "claude-cowork-code",
    "open-local-stack",
    "hybrid-relay",
)

MCP_TOOLS = (
    "episteme_route",
    "episteme_init",
    "episteme_probe",
    "episteme_harvest",
    "episteme_ideate",
    "episteme_questions",
    "episteme_screen",
    "episteme_curate",
    "episteme_packet",
    "episteme_ingest_strategy",
    "episteme_verify_refs",
    "episteme_verify_compute",
    "episteme_reverse_outline",
    "episteme_preflight",
    "episteme_disclosure",
    "episteme_validate",
    "episteme_status",
    "episteme_next",
)


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_cross_platform_parity(root: Path) -> list[str]:
    errors: list[str] = []

    agy = _load_json(root / "plugin.json")
    claude = _load_json(root / ".claude-plugin/plugin.json")
    codex_mkt = _load_json(root / ".agents/plugins/marketplace.json")
    claude_mkt = _load_json(root / ".claude-plugin/marketplace.json")

    if agy.get("name") != CANONICAL_PLUGIN_NAME:
        errors.append(f"plugin.json name mismatch: {agy.get('name')!r}")
    if claude.get("name") != CANONICAL_PLUGIN_NAME:
        errors.append(f".claude-plugin/plugin.json name mismatch: {claude.get('name')!r}")

    codex_entry = next(
        (p for p in codex_mkt.get("plugins", []) if p.get("name") == CANONICAL_PLUGIN_NAME),
        None,
    )
    claude_entry = next(
        (p for p in claude_mkt.get("plugins", []) if p.get("name") == CANONICAL_PLUGIN_NAME),
        None,
    )
    if codex_entry is None:
        errors.append(".agents/plugins/marketplace.json missing episteme-rd-kernel")
    if claude_entry is None:
        errors.append(".claude-plugin/marketplace.json missing episteme-rd-kernel")

    agy_skills = sorted(Path(s).name for s in agy.get("skills", []))
    claude_skills = sorted(Path(s).name for s in claude.get("skills", []))
    codex_skills = sorted(codex_entry.get("skills", [])) if codex_entry else []
    disk_skills = sorted(
        p.name
        for p in (root / ".agents/skills").iterdir()
        if p.is_dir() and not p.name.startswith(".")
    )

    if not (agy_skills == claude_skills == codex_skills == disk_skills):
        errors.append(
            "Cross-platform skill list mismatch: "
            f"disk={disk_skills}, agy={agy_skills}, codex={codex_skills}, claude={claude_skills}"
        )

    return errors


def _render_references_index() -> str:
    lines = [
        "## Bundled Reference Files",
        "Consult these read-only reference files inside `references/` as needed:",
    ]
    for _, dest_name in ORCHESTRATOR_REFERENCES:
        lines.append(f"- `references/{dest_name}`")
    lines.append("- `references/artifact-contracts.md`")
    return "\n".join(lines)


def _render_artifact_contracts_md() -> str:
    return (
        "# Episteme R&D Blind-App Artifact Contracts\n\n"
        "Use these minimal valid schemas when generating artifacts inside Gemini Skills, Claude/Cowork, ChatGPT/Codex, or NotebookLM.\n\n"
        "## 1. `discovery/evidence_boundary.json` (Locked at HCP 2)\n"
        "Must set `\"status\": \"locked\"` and use crisp multi-word phrases (no template placeholders like `TODO` / `Replace with`):\n"
        "```json\n"
        "{\n"
        "  \"schema_version\": \"1.0.0\",\n"
        "  \"status\": \"locked\",\n"
        "  \"study_id\": \"my-study-slug\",\n"
        "  \"strict_confirmed_criteria\": [\"biopolymer nanoemulsion foliar assay\"],\n"
        "  \"adjacent_context_criteria\": [\"stored-product essential oil carrier\"],\n"
        "  \"opposite_question_exclusions\": [\"perovskite solar cell baseline\"],\n"
        "  \"writability_verdict\": \"critical_narrative_ready\",\n"
        "  \"control_equivalence_checks\": [\"blank-vehicle control reported\"]\n"
        "}\n"
        "```\n\n"
        "## 2. `discovery/outline.json` (See `references/outline.schema.json`)\n"
        "```json\n"
        "{\n"
        "  \"schema_version\": \"1.0.0\",\n"
        "  \"sections\": [\n"
        "    {\"id\": \"1\", \"title\": \"Scope and Mechanisms\", \"focus\": \"Compare core mechanisms and controls\"},\n"
        "    {\"id\": \"2\", \"title\": \"Field Translation Gaps\", \"focus\": \"Audit canopy stability and dose limits\"}\n"
        "  ]\n"
        "}\n"
        "```\n\n"
        "## 3. `discovery/gold_seeds.json` (`episteme.py screen --gold-seeds`)\n"
        "Must contain at least 3 **real** seed DOIs present in `discovery/02_corpus_unified.jsonl`:\n"
        "```json\n"
        "{\n"
        "  \"gold_seeds\": [\n"
        "    \"10.1000/real-doi-1\",\n"
        "    \"10.1000/real-doi-2\",\n"
        "    \"10.1000/real-doi-3\"\n"
        "  ]\n"
        "}\n"
        "```\n\n"
        "## 4. `data/raw/raw_compute_outputs.json` (`episteme.py verify-compute`)\n"
        "```json\n"
        "{\n"
        "  \"run_id\": \"bench-001\",\n"
        "  \"metrics\": {\n"
        "    \"bm25_ndcg10\": {\"value\": 0.842, \"unit\": \"\"},\n"
        "    \"compressive_strength\": {\"value\": 35.8, \"unit\": \"MPa\"}\n"
        "  },\n"
        "  \"versions\": {\"python\": \"3.12\"},\n"
        "  \"seeds\": {\"random_seed\": 42},\n"
        "  \"entities\": [\"ModelA\", \"MixB\"]\n"
        "}\n"
        "```\n\n"
        "## 5. NotebookLM & Web-Chat Upload Rules\n"
        "- **NotebookLM**: Upload ONLY `.md`, `.txt`, or `.pdf` sources (never upload raw `.json`, `.jsonl`, `.yaml`, or `.csv`).\n"
        "- **Gemini / Claude / ChatGPT Web**: Prefer Markdown handoffs (`handoffs/02_problem-options_*.md`, `handoffs/01_figures-outline.md`, `discovery/packets/packet_<id>.md`) and keep uploads under `200 KB` / `1,500` lines.\n"
        "- **Local Verification**: Always run `python3 scripts/episteme.py next --workspace <slug> --target-app <app>` after editing workspace artifacts.\n\n"
        "## 6. Track-Specific Preflight Checklists & Flat-Corpus Curation\n"
        "- **Flat-Corpus Comparator Curation (`figures-first-empirical`)**: `python3 scripts/episteme.py curate --mode flat-corpus --input-jsonl discovery/02_corpus_unified.jsonl --discipline <disc> --out-master synthesis/master_reference_pool.json`.\n"
        "- **`systematic-review`**: Title, Abstract, PRISMA screening counts (`screened`, `excluded`, `included`), dedicated **Risk of Bias** subsection, >=1 Markdown figure/diagram (`![Figure 1](...)`), **Funding**, **AI Disclosure**.\n"
        "- **`original-research-computational`**: Methods/Results/Discussion/Abstract, exact metrics + `random_seed` + software versions matching `data/raw/raw_compute_outputs.json`, explicit **Validation Boundary (`in silico`)** statement, >=1 Markdown figure embed, Markdown table or `Table 1:` caption, **Funding**, **AI Disclosure**.\n"
        "- **`original-research-empirical`**: Methods/Results/Discussion/Abstract, exact stats/units matching `data/raw/`, >=1 figure + >=1 table, **Funding**, **AI Disclosure**.\n"
    )


def _render_orchestrator_skill_md(target: str) -> str:
    refs_block = _render_references_index()
    if target == "gemini":
        desc = (
            "Coordinates the Episteme R&D 6-stage scientific research and manuscript workflow inside Gemini Skills "
            "using Google Drive, Docs, Sheets, plain-chat Deep Research, four author strategies, a 3-way evidence "
            "boundary, and local scripts/episteme.py verification handoffs. Do NOT use for fabricating citations, "
            "bypassing HCP 1-6 approval pauses, or executing scripts inside this script-free skill bundle."
        )
        surface_section = (
            "## Platform Execution: Gemini Web & Antigravity\n"
            "- **Native Connectors**: Google Drive, Google Docs, Google Sheets, and plain-chat Deep Research.\n"
            "- **Context Isolation**: Start a fresh chat for each isolated section packet (`discovery/packets/packet_<sec>.md`).\n"
            "- **Local Verification Handoff**: This bundle is strictly script-free. After reasoning or structuring outputs in Docs/Sheets, instruct the author to run deterministic verification locally via `python3 scripts/episteme.py <subcommand>`.\n"
            "- **Cross-App Relay**: Update `state/ACTIVE_RESUME.md` when handing a stage to ChatGPT, Claude, or a local model.\n"
        )
    elif target == "claude":
        desc = (
            "Coordinates the Episteme R&D 6-stage scientific research and manuscript workflow across desktop "
            "Cowork plugins and local coding sessions using stateless section packets, local stdio MCP tools "
            "(Zotero, PubMed, filesystem), four author strategies, a 3-way evidence boundary, and deterministic "
            "scripts/episteme.py checks. Do NOT use for inventing citations, skipping HCP 1-6 human sign-offs, "
            "or overwriting locked data/raw/ files."
        )
        surface_section = (
            "## Platform Execution: Cowork & Local Coding Sessions\n"
            "- **Native Connectors**: Local `stdio` MCP servers (`zotero_mcp`, `pubmed_mcp`, `filesystem`) when enabled, plus direct local CLI access.\n"
            "- **Context Isolation**: Run one stateless sub-task per section packet (`discovery/packets/packet_<sec>.md`).\n"
            "- **Verification**: Execute deterministic gates directly via `python3 scripts/episteme.py <subcommand>` or local MCP wrappers; keep `data/raw/` and `metadata-lock.yaml` strictly immutable.\n"
            "- **Reference Binding**: Keep inline `(Author et al., Year)` tags until verified, then emit `mendeley_binding_checklist.csv` or the project workspace's `library.bib` for manual Mendeley/Zotero binding.\n"
        )
    elif target == "chatgpt":
        desc = (
            "Coordinates the Episteme R&D 6-stage scientific research and manuscript workflow in ChatGPT Projects "
            "and Codex using native connectors (Consensus, Elicit, SciSpace, Undermind, Google Drive, GitHub, Deep "
            "Research), ADA quick chunking, four author strategies, a 3-way evidence boundary, and scripts/episteme.py "
            "verification handoffs. Do NOT use for fabricating DOIs or skipping HCP 1-6 author approval pauses."
        )
        surface_section = (
            "## Platform Execution: ChatGPT Projects & Codex\n"
            "- **Discovery Surface**: Invoke via `@`-mention in ChatGPT Projects (`Plugins -> Skills`) or `$` / `/skills` auto-discovery in Codex.\n"
            "- **Native Connectors**: Consensus, Elicit, SciSpace, Undermind, Google Drive, GitHub, and Deep Research.\n"
            "- **Chunking & Verification**: Use Python/ADA for quick CSV chunk inspection, and run authoritative deterministic gates locally (or via Codex/MCP) with `python3 scripts/episteme.py <subcommand>`.\n"
            "- **Context Isolation**: Open a project-scoped chat per section packet (`discovery/packets/packet_<sec>.md`).\n"
        )
    else:
        raise ValueError(f"Unknown orchestrator target: {target!r}")

    return (
        f"---\n"
        f"name: {ORCHESTRATOR_SKILL}\n"
        f"description: {desc}\n"
        f"---\n\n"
        f"# Episteme R&D Orchestrator (`{ORCHESTRATOR_SKILL}`)\n\n"
        "Operates with senior professor and principal R&D engineer rigor. Never fabricate data, DOIs, "
        "quotes, or quantitative claims. Distinguish observed facts, reproduced computations, external literature, "
        "and hypotheses across provenance tiers `T1`–`T5`.\n\n"
        f"{surface_section}\n"
        "## Four Author Workflow Strategies (`references/workflow-strategies.yaml`)\n"
        "- `question-matrix-curated` — Default review/SR lane (70–100 landscape → 3-way boundary → <=500-char unique question matrix or 100–200 row Scopus chunks → isolated section packets → manual Mendeley/Zotero binding).\n"
        "- `figures-first-empirical` — Whitesides / Results-first lane for wet-lab, field, clinical, and computational empirical papers.\n"
        "- `atomic-notes-zettelkasten` — Bottom-up Obsidian/Zotero page-pinned atomic `.md` notes clustered into section packets.\n"
        "- `manuscript-rescue-revision` — Non-destructive reverse-outline audit, redundancy/unit cleanup, and citation harmonization for existing drafts.\n\n"
        "## Six-Stage Linear Workflow & Mandatory Human Approval Checkpoints (HCP 1–6)\n"
        "Pause explicitly at every HCP gate and wait for human author approval before advancing:\n"
        "1. **Stage 1 — Theme & 70–100 Landscape** (`ideate`) → **HCP 1**: Author picks `selected_idea_id` and target scope.\n"
        "2. **Stage 2 — Writability Gate & 3-Way Evidence Boundary** (`validate`) → **HCP 2**: Author locks `evidence_boundary.json` (`\"status\": \"locked\"`) and `outline.json` (plus `gold_seeds.json` for SR); see `references/artifact-contracts.md` and `references/outline.schema.json`.\n"
        "3. **Stage 3 — Screen / Question Matrix / Chunked Scopus + DOI Audit** (`screen`, `questions`, `harvest`, `curate --mode scopus-chunks`) → **HCP 3**: Author approves <=500-char deduplicated questions and retraction/PDF queues.\n"
        "4. **Stage 4 — Isolated Section Curation & Figure Blueprints** (`curate --mode section-batches`, `packet`) → **HCP 4**: Author resolves `Q3_Q4_flagged` / control-gap rows and approves manual conceptual figures (no AI image generation).\n"
        "5. **Stage 5 — Isolated Section Drafting & Live Output Check** (`verify-refs`, `verify-compute`) → **HCP 5**: Author verifies thesis voice, live numeric parity, and zero unmatched/retracted citations.\n"
        "6. **Stage 6 — Two-Tier Audit & Manual Mendeley/Zotero Handoff** (`preflight`, `reverse-outline`, optional `disclosure`) → **HCP 6**: Author signs off on Review Board scorecard and binds final citations manually.\n\n"
        "## Three-Way Evidence Boundary (`references/evidence-boundary.schema.json`)\n"
        "- `strict_confirmed`: Matches required architecture/method criteria; eligible for strict headline tallies.\n"
        "- `adjacent_context`: Related baseline/context retained for framing only; excluded from strict tallies.\n"
        "- `opposite_question_exclude`: Keyword-collision category errors or inverse-question papers; blocked from positive citation.\n\n"
        "## Mandatory 4-Part Relay Card (End Every Stage / HCP Pause)\n"
        "Every stage summary and HCP 1–6 pause MUST end with this exact 4-part footer (or run `python3 scripts/episteme.py next --workspace <slug> --target-app <app>`):\n"
        "```markdown\n"
        "## Next Move (Relay Card — Stage X -> Stage Y | HCP Z)\n"
        "- **Completed & Verified:** <exact artifact paths + gate exit status>\n"
        "- **Your Scientific Decision (HCP Z):** <decision required, or 'None'>\n"
        "- **Where to Go Next:** `SAME CHAT` | `OPEN FRESH CHAT` in **<Target App>** (+ exact attachment KB/lines or local CLI command)\n"
        "- **Copy-Paste Prompt for Next Chat:**\n"
        "  > <ready-to-paste prompt for the next stage/section>\n"
        "```\n\n"
        "## Local Verification CLI Handoffs (`scripts/episteme.py` — 20 Subcommands)\n"
        "- `python3 scripts/episteme.py init --slug <slug> --strategy <strategy> --platform <profile>`\n"
        "- `python3 scripts/episteme.py status --workspace <slug>` / `next --workspace <slug> --target-app <auto|gemini|claude|chatgpt|notebooklm|local> --write`\n"
        "- `python3 scripts/episteme.py route --workspace <slug> --stage <1..6>`\n"
        "- `python3 scripts/episteme.py probe` / `harvest` / `ideate` / `questions` / `screen` / `curate` / `packet`\n"
        "- `python3 scripts/episteme.py ingest-strategy` / `verify-refs` / `verify-compute` / `reverse-outline` / `preflight` / `disclosure`\n"
        "- `python3 scripts/episteme.py validate` / `check` / `mcp`\n\n"
        f"{refs_block}\n"
    )


def _write_orchestrator_zip(root: Path, zip_path: Path, target: str) -> int:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    skill_md = _render_orchestrator_skill_md(target)
    contracts_md = _render_artifact_contracts_md()
    count = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{ORCHESTRATOR_SKILL}/SKILL.md", skill_md.encode("utf-8"))
        count += 1
        for src_rel, dest_name in ORCHESTRATOR_REFERENCES:
            src_path = root / src_rel
            if not src_path.is_file():
                raise FileNotFoundError(f"Missing orchestrator reference file: {src_rel}")
            if src_path.suffix.lower() not in ALLOWED_TEXT_EXTENSIONS:
                raise ValueError(f"Disallowed extension in orchestrator reference: {src_rel}")
            zf.write(src_path, arcname=f"{ORCHESTRATOR_SKILL}/references/{dest_name}")
            count += 1
        zf.writestr(f"{ORCHESTRATOR_SKILL}/references/artifact-contracts.md", contracts_md.encode("utf-8"))
        count += 1
    return count


def _write_modular_skill_zip(root: Path, skill_name: str, zip_path: Path) -> int:
    skill_dir = root / ".agents" / "skills" / skill_name
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        raise FileNotFoundError(f"Missing modular SKILL.md: {skill_md}")

    zip_path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(skill_md, arcname=f"{skill_name}/SKILL.md")
        count += 1
        refs_dir = skill_dir / "references"
        if refs_dir.is_dir():
            for item in sorted(refs_dir.rglob("*")):
                if not item.is_file():
                    continue
                if any(part.startswith(".") for part in item.relative_to(refs_dir).parts):
                    continue
                if item.suffix.lower() not in ALLOWED_TEXT_EXTENSIONS:
                    continue
                rel_ref = item.relative_to(skill_dir).as_posix()
                zf.write(item, arcname=f"{skill_name}/{rel_ref}")
                count += 1
    return count


def _write_chatgpt_plugin_manifest(manifest_path: Path) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "0.1.0",
        "bundle_version": BUNDLE_VERSION,
        "canonical_skills_dir": ".agents/skills",
        "orchestrator_skill": ORCHESTRATOR_SKILL,
        "modular_skills": list(MODULAR_SKILLS),
        "cli_entrypoint": "scripts/episteme.py",
        "mcp_server": "scripts/episteme_mcp.py",
        "mcp_transport": "stdio",
        "supported_strategies": list(SUPPORTED_STRATEGIES),
        "supported_platforms": list(SUPPORTED_PLATFORMS),
        "mcp_tools": list(MCP_TOOLS),
    }
    manifest_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def collect_bundle_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for rel in INCLUDE_PATHS:
        target = root / rel
        if target.is_file():
            files.append(target)
        elif target.is_dir():
            for item in sorted(target.rglob("*")):
                if (
                    item.is_file()
                    and "__pycache__" not in item.parts
                    and not item.name.endswith(".pyc")
                ):
                    files.append(item)
    return sorted(set(files))


def build_bundles(root: Path, output_dir: Path) -> list[tuple[Path, int]]:
    files = collect_bundle_files(root)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Shard cleanly into <40-file ZIP bundles if total files exceed MAX_BUNDLE_FILES
    chunks = [
        files[i : i + MAX_BUNDLE_FILES]
        for i in range(0, len(files), MAX_BUNDLE_FILES)
    ]

    generated: list[tuple[Path, int]] = []
    for idx, chunk in enumerate(chunks, start=1):
        suffix = "" if len(chunks) == 1 else f"-part{idx}"
        zip_path = output_dir / f"{CANONICAL_PLUGIN_NAME}-gemini{suffix}.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in chunk:
                zf.write(file_path, arcname=file_path.relative_to(root).as_posix())
        generated.append((zip_path, len(chunk)))

    return generated


def build_native_skill_bundles(root: Path, dist_root: Path) -> list[tuple[Path, int]]:
    generated: list[tuple[Path, int]] = []

    # A. Native Gemini Skills (strictly script-free)
    gemini_dir = dist_root / "gemini-skills"
    z_g = gemini_dir / f"{ORCHESTRATOR_SKILL}.zip"
    generated.append((z_g, _write_orchestrator_zip(root, z_g, "gemini")))
    for skill in MODULAR_SKILLS:
        zp = gemini_dir / "modular" / f"{skill}.zip"
        generated.append((zp, _write_modular_skill_zip(root, skill, zp)))

    # B. Native Claude / Cowork Skills
    claude_dir = dist_root / "claude-skills"
    z_c = claude_dir / f"{ORCHESTRATOR_SKILL}.zip"
    generated.append((z_c, _write_orchestrator_zip(root, z_c, "claude")))
    for skill in MODULAR_SKILLS:
        zp = claude_dir / "modular" / f"{skill}.zip"
        generated.append((zp, _write_modular_skill_zip(root, skill, zp)))

    # C. Native ChatGPT / Codex Skill & plugin-manifest.json
    codex_dir = dist_root / "chatgpt-codex-skills"
    z_o = codex_dir / f"{ORCHESTRATOR_SKILL}.zip"
    generated.append((z_o, _write_orchestrator_zip(root, z_o, "chatgpt")))
    _write_chatgpt_plugin_manifest(codex_dir / "plugin-manifest.json")

    return generated


def build_release_bundles(dist_root: Path) -> list[Path]:
    release_dir = dist_root / "release-bundles"
    release_dir.mkdir(parents=True, exist_ok=True)
    copies = (
        (dist_root / "gemini-skills" / f"{ORCHESTRATOR_SKILL}.zip", release_dir / f"{ORCHESTRATOR_SKILL}-gemini.zip"),
        (dist_root / "claude-skills" / f"{ORCHESTRATOR_SKILL}.zip", release_dir / f"{ORCHESTRATOR_SKILL}-claude.zip"),
        (dist_root / "chatgpt-codex-skills" / f"{ORCHESTRATOR_SKILL}.zip", release_dir / f"{ORCHESTRATOR_SKILL}-chatgpt-codex.zip"),
        (dist_root / "chatgpt-codex-skills" / "plugin-manifest.json", release_dir / "plugin-manifest.json"),
    )
    out: list[Path] = []
    for src, dst in copies:
        shutil.copy2(src, dst)
        out.append(dst)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="build_platform_bundles.py",
        description="Verify cross-platform parity and build legacy shards + native Gemini, Claude/Cowork, and ChatGPT/Codex SKILL.md bundles.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("dist/gemini-app-bundles"),
        help="Destination directory for legacy <40-file ZIP shards (default: dist/gemini-app-bundles).",
    )
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parent.parent
    errors = verify_cross_platform_parity(root)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    out_dir = args.output_dir if args.output_dir.is_absolute() else (root / args.output_dir)
    dist_root = out_dir.parent

    bundles = build_bundles(root, out_dir)
    for zip_path, count in bundles:
        if count >= 40:
            print(f"ERROR: Bundle {zip_path} has {count} files (>=40 limit).", file=sys.stderr)
            return 1
        print(f"BUNDLE: {zip_path.relative_to(root).as_posix()} ({count} files)")

    native_bundles = build_native_skill_bundles(root, dist_root)
    for zip_path, count in native_bundles:
        print(f"SKILL_BUNDLE: {zip_path.relative_to(root).as_posix()} ({count} files)")
    print(f"MANIFEST: {(dist_root / 'chatgpt-codex-skills' / 'plugin-manifest.json').relative_to(root).as_posix()}")

    release_files = build_release_bundles(dist_root)
    for rf in release_files:
        print(f"RELEASE_BUNDLE: {rf.relative_to(root).as_posix()}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
