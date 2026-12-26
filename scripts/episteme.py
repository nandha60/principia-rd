#!/usr/bin/env python3
"""Unified single-entrypoint CLI facade for Episteme R&D (episteme-rd)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# Canonical subcommand -> (script_relative_path, default_prefix_args, description)
SUBCOMMANDS: dict[str, tuple[str, tuple[str, ...], str]] = {
    "init": (
        "scripts/init_workspace.py",
        (),
        "Provision an isolated workspace/<slug>/ with optional --strategy",
    ),
    "probe": (
        ".agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py",
        ("--probe",),
        "Run fast pre-harvest yield diagnostics without full-text downloads",
    ),
    "harvest": (
        ".agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py",
        (),
        "Harvest/normalize open metadata, query matrices, or question batches",
    ),
    "ideate": (
        ".agents/skills/epistemic-perspective-engine/scripts/litmap_gap_analyzer.py",
        (),
        "Run 5-signal gap analysis, saturation audit, and kill-switch blueprints",
    ),
    "questions": (
        ".agents/skills/epistemic-perspective-engine/scripts/question_matrix_builder.py",
        (),
        "Generate or validate <=500-char deduplicated subsection questions",
    ),
    "screen": (
        ".agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py",
        (),
        "Run adaptive TF-IDF+BM25 screening, gold-seed check, and 3-bucket triage",
    ),
    "curate": (
        ".agents/skills/prisma-s-calibration/scripts/chunked_curator.py",
        (),
        "Stream Scopus chunks (100-200) or curate section batches",
    ),
    "packet": (
        ".agents/skills/prisma-s-calibration/scripts/chunked_curator.py",
        ("--mode", "section-packet"),
        "Build stateless anti-context-rot isolated section drafting packets",
    ),
    "ingest-strategy": (
        ".agents/skills/external-tool-ingestor/scripts/ingest_strategy_inputs.py",
        (),
        "Ingest atomic Zettelkasten notes or Whitesides figures-first assets",
    ),
    "verify-refs": (
        ".agents/skills/grounded-humanizer-and-linter/scripts/verify_author_year_refs.py",
        (),
        "Verify inline author-year / [@citekey] citations and emit Mendeley CSV",
    ),
    "verify-compute": (
        ".agents/skills/stats-meta-reconciler/scripts/verify_compute_outputs.py",
        (),
        "Verify numeric metrics, signs, units, versions, and entity identifiers",
    ),
    "reverse-outline": (
        ".agents/skills/grounded-humanizer-and-linter/scripts/reverse_outline_audit.py",
        (),
        "Non-destructive reverse-outline, redundancy, uncited-number, and unit audit",
    ),
    "preflight": (
        ".agents/skills/publisher-compiler/scripts/preflight_check.py",
        (),
        "Run publisher & article-type preflight checks on a draft manuscript",
    ),
    "disclosure": (
        ".agents/skills/public-research-compliance-guard/scripts/optional_disclosure_note.py",
        (),
        "Optional non-blocking publisher-adapted assistance disclosure helper",
    ),
    "validate": (
        "scripts/validate_kernel.py",
        (),
        "Validate kernel manifests, schemas, routing, and script portability",
    ),
    "check": (
        "scripts/run_all_checks.py",
        (),
        "Run the complete deterministic regression check suite",
    ),
    "route": (
        "scripts/route_platform.py",
        (),
        "Resolve multi-platform routing slots and stage fallback chains",
    ),
    "status": (
        "scripts/workspace_status.py",
        (),
        "Inspect workspace profile, stage/HCP progress, and exact next command",
    ),
    "next": (
        "scripts/relay_conductor.py",
        (),
        "Emit deterministic 4-Part Relay Card for next verified stage and HCP gate",
    ),
    "mcp": (
        "scripts/episteme_mcp.py",
        (),
        "Run zero-dependency local stdio MCP JSON-RPC 2.0 server",
    ),
}


def print_help() -> None:
    print("usage: episteme.py <subcommand> [args...]")
    print()
    print("Unified single-entrypoint CLI facade for episteme-rd.")
    print()
    print("subcommands:")
    width = max(len(k) for k in SUBCOMMANDS) + 2
    for name, (_, _, desc) in SUBCOMMANDS.items():
        print(f"  {name:<{width}} {desc}")
    print()
    print("Run `python3 scripts/episteme.py <subcommand> --help` for subcommand flags.")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        print_help()
        return 0

    subcmd = args[0]
    rest = args[1:]
    if subcmd not in SUBCOMMANDS:
        print(f"ERROR: Unknown subcommand '{subcmd}'.", file=sys.stderr)
        print(f"Valid subcommands: {', '.join(SUBCOMMANDS.keys())}", file=sys.stderr)
        return 2

    root = Path(__file__).resolve().parent.parent
    rel_script, default_prefix, _ = SUBCOMMANDS[subcmd]
    target_script = root / rel_script
    if not target_script.is_file():
        print(f"ERROR: Target script missing on disk: {rel_script}", file=sys.stderr)
        return 1

    # Skip prepending default flags when requesting bare --help, and print a crisp pre-injected note
    if rest and rest[0] in {"-h", "--help"}:
        if default_prefix:
            print(
                f"[episteme.py {subcmd}] pre-injects: {' '.join(default_prefix)} "
                f"(you do not need to pass these flags explicitly).\n"
            )
        prefix = ()
    else:
        prefix = default_prefix
    cmd = [sys.executable, str(target_script), *prefix, *rest]
    proc = subprocess.run(cmd, check=False)
    return int(proc.returncode)


if __name__ == "__main__":
    sys.exit(main())
