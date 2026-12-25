#!/usr/bin/env python3
"""Emit capability-first multi-platform routing and stage-fallback plans from schemas/platform-routing.yaml."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

STAGE_KEY_BY_NUM: dict[int, str] = {
    1: "stage_1_landscape",
    2: "stage_2_boundary",
    3: "stage_3_collection",
    4: "stage_4_curation",
    5: "stage_5_drafting",
    6: "stage_6_audit",
}


def find_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _parse_scalar(raw: str) -> Any:
    val = raw.strip()
    if val.lower() == "true":
        return True
    if val.lower() == "false":
        return False
    if re.match(r"^-?\d+$", val):
        return int(val)
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [it.strip().strip('"').strip("'") for it in inner.split(",") if it.strip()]
    return val.strip('"').strip("'")


def parse_platform_routing_yaml(text: str) -> dict[str, Any]:
    """Parse schemas/platform-routing.yaml using pure Python stdlib only."""
    data: dict[str, Any] = {"schema_version": "", "platforms": {}, "stage_fallbacks": {}}
    section: str | None = None
    cur_entry: str | None = None
    cur_list_key: str | None = None

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        if not raw_line.startswith(" "):
            if raw_line.startswith("schema_version:"):
                data["schema_version"] = str(_parse_scalar(raw_line.split(":", 1)[1]))
                section = None
            elif raw_line.startswith("platforms:"):
                section = "platforms"
            elif raw_line.startswith("stage_fallbacks:"):
                section = "stage_fallbacks"
            else:
                section = None
            cur_entry = None
            cur_list_key = None
            continue

        if section is None:
            continue

        m_entry = re.match(r"^  ([a-z0-9_-]+):\s*$", raw_line)
        if m_entry:
            cur_entry = m_entry.group(1)
            data[section][cur_entry] = {}
            cur_list_key = None
            continue

        if cur_entry is None:
            continue

        m_field = re.match(r"^    ([a-z0-9_]+):(.*)$", raw_line)
        if m_field:
            key = m_field.group(1)
            val = m_field.group(2).strip()
            if val == "":
                data[section][cur_entry][key] = []
                cur_list_key = key
            else:
                data[section][cur_entry][key] = _parse_scalar(val)
                cur_list_key = None
            continue

        m_item = re.match(r"^      -\s+(.+)$", raw_line)
        if m_item and cur_list_key is not None:
            data[section][cur_entry][cur_list_key].append(str(_parse_scalar(m_item.group(1))))

    return data


def load_routing(root: Path | None = None) -> dict[str, Any]:
    base = root if root is not None else find_repo_root()
    routing_path = base / "schemas" / "platform-routing.yaml"
    if not routing_path.is_file():
        raise FileNotFoundError(f"Routing schema not found: {routing_path}")
    return parse_platform_routing_yaml(routing_path.read_text(encoding="utf-8"))


STRATEGY_OVERRIDES: dict[str, dict[int, dict[str, str]]] = {
    "figures-first-empirical": {
        1: {
            "label": "Lock Raw Experimental / Computational Outputs",
            "primary_route": "Archive raw CSV/JSON/logs immutably under workspace/<slug>/data/raw/ with checksums",
            "secondary_fallback": "Run scripts/episteme.py status --workspace workspace/<slug> to verify locked artifacts",
            "open_fallback": "Run targeted comparator harvest via scripts/episteme.py harvest --live --source auto --discipline <profile>",
            "invariant_cli": "python3 scripts/episteme.py status --workspace workspace/<slug>",
        },
        2: {
            "label": "Lock Figures, Tables & Skeletal Outline (Whitesides Order)",
            "primary_route": "Generate publication figures/tables under manuscript/figures/ and manuscript/tables/",
            "secondary_fallback": "Run scripts/episteme.py ingest-strategy --mode figures-first (auto-scans sibling ../tables/)",
            "open_fallback": "Same local stdlib ingest-strategy pipeline (no 70-question LeapSpace matrix required)",
            "invariant_cli": "python3 scripts/episteme.py ingest-strategy --mode figures-first --figures-dir workspace/<slug>/manuscript/figures --raw-data-dir workspace/<slug>/data/raw --out-outline workspace/<slug>/discovery/figures_outline.json --out-md workspace/<slug>/handoffs/01_figures-outline.md",
        },
        3: {
            "label": "Targeted Comparator Retrieval & Compute Lock",
            "primary_route": "Fetch 5-15 real peer-reviewed comparator papers via scripts/episteme.py harvest --live --source auto --discipline <profile>",
            "secondary_fallback": "Import Zotero/Scopus CSV comparator exports via scripts/episteme.py curate --mode section-batches",
            "open_fallback": "Use Crossref/arXiv/Europe PMC discipline-aware fallback without a LeapSpace question matrix",
            "invariant_cli": "python3 scripts/episteme.py verify-compute --raw-outputs workspace/<slug>/data/raw/raw_compute_outputs.json --input workspace/<slug>/manuscript/draft.md",
        },
        4: {
            "label": "Draft Methods -> Results -> Discussion (Display-Anchored)",
            "primary_route": "Draft Methods/Results/Discussion anchored directly to locked figures, tables, and data/raw/ outputs",
            "secondary_fallback": "Run scripts/episteme.py verify-compute and reverse-outline --allow-empirical-uncited after each section",
            "open_fallback": "Draft Introduction & Abstract last using only verified headline values",
            "invariant_cli": "python3 scripts/episteme.py verify-compute --raw-outputs workspace/<slug>/data/raw/raw_compute_outputs.json --input workspace/<slug>/manuscript/draft.md",
        },
        5: {
            "label": "Verify Comparator Citations, Compute Parity & Unit Hygiene",
            "primary_route": "Run verify-refs, verify-compute, and reverse-outline --strict --allow-empirical-uncited",
            "secondary_fallback": "Emit mendeley_binding_checklist.csv for manual Word/Mendeley or Zotero late binding",
            "open_fallback": "Identical local deterministic stdlib checks",
            "invariant_cli": "python3 scripts/episteme.py reverse-outline --input workspace/<slug>/manuscript/draft.md --strict --allow-empirical-uncited",
        },
        6: {
            "label": "Track-Specific Preflight & Final Sign-off",
            "primary_route": "Run preflight with the workspace's exact --article-type (original-research-empirical or original-research-computational)",
            "secondary_fallback": "Run optional non-blocking disclosure helper via scripts/episteme.py disclosure",
            "open_fallback": "Run full local deterministic suite via scripts/episteme.py check",
            "invariant_cli": "python3 scripts/episteme.py preflight --input workspace/<slug>/manuscript/draft.md --profile elsevier --article-type <article_type>",
        },
    },
    "atomic-notes-zettelkasten": {
        3: {
            "label": "Ingest Page-Pinned Atomic Markdown Notes",
            "primary_route": "Ingest Obsidian/Zotero atomic notes via scripts/episteme.py ingest-strategy --mode atomic-notes",
            "secondary_fallback": "Normalize HTML and disambiguate author-year tags into synthesis/master_reference_pool.json",
            "open_fallback": "Identical local stdlib pipeline",
            "invariant_cli": "python3 scripts/episteme.py ingest-strategy --mode atomic-notes --input-dir workspace/<slug>/notes --out-master workspace/<slug>/synthesis --out-sections-dir workspace/<slug>/discovery/sections",
        },
    },
    "manuscript-rescue-revision": {
        1: {
            "label": "Non-Destructive Reverse-Outline Structural Audit",
            "primary_route": "Run scripts/episteme.py reverse-outline --strict against the existing co-authored draft",
            "secondary_fallback": "Audit redundancy pairs, uncited quantitative paragraphs, and SI unit-convention conflicts",
            "open_fallback": "Identical local stdlib pipeline",
            "invariant_cli": "python3 scripts/episteme.py reverse-outline --input workspace/<slug>/manuscript/draft.md --strict",
        },
    },
}


def _load_workspace_manifest(raw_ws: str) -> dict[str, str]:
    p = Path(raw_ws)
    if not p.is_dir():
        alt = Path("workspace") / raw_ws
        p = alt if alt.is_dir() else p
    mf = p / "manifest.yaml"
    out: dict[str, str] = {"workspace": p.as_posix().rstrip("/")}
    if not mf.is_file():
        raise FileNotFoundError(f"manifest.yaml not found in workspace '{raw_ws}' (checked {mf}).")
    txt = mf.read_text(encoding="utf-8", errors="replace")
    for key, pat in (
        ("slug", r'^\s*id:\s*["\']?([^"\'\n]+)["\']?'),
        ("platform", r'^\s*primary_platform:\s*["\']?([^"\'\n]+)["\']?'),
        ("strategy", r'^\s*workflow_strategy:\s*["\']?([^"\'\n]+)["\']?'),
        ("article_type", r'^\s*article_type:\s*["\']?([^"\'\n]+)["\']?'),
        ("discipline", r'^\s*discipline_profile:\s*["\']?([^"\'\n]+)["\']?'),
    ):
        m = re.search(pat, txt, re.MULTILINE)
        if m:
            out[key] = m.group(1).strip()
    return out


def build_route_plan(
    routing: dict[str, Any],
    platform: str,
    stage: int | None,
    strategy: str = "question-matrix-curated",
    article_type: str = "",
    discipline: str = "",
    workspace_slug: str = "",
) -> dict[str, Any]:
    platforms = routing["platforms"]
    fallbacks = routing["stage_fallbacks"]
    if platform not in platforms:
        valid = ", ".join(sorted(platforms.keys()))
        raise ValueError(f"Unknown platform '{platform}'. Valid profiles: {valid}")

    profile = platforms[platform]
    eff_strategy = strategy.strip() or "question-matrix-curated"
    eff_art = article_type.strip() or "critical-review"
    eff_disc = discipline.strip() or "<profile>"
    eff_slug = workspace_slug.strip() or "<slug>"

    stage_payload: dict[str, Any] | None = None
    if stage is not None:
        if stage not in STAGE_KEY_BY_NUM:
            raise ValueError(f"Invalid stage {stage!r}. Must be an integer from 1 to 6.")
        skey = STAGE_KEY_BY_NUM[stage]
        stage_info = dict(fallbacks.get(skey) or {})
        override = (STRATEGY_OVERRIDES.get(eff_strategy) or {}).get(stage)
        if override:
            stage_info.update(override)
        elif not stage_info:
            raise ValueError(f"Missing stage fallback entry '{skey}' in schemas/platform-routing.yaml.")
        cli_cmd = (
            str(stage_info.get("invariant_cli", ""))
            .replace("<slug>", eff_slug)
            .replace("<profile>", eff_disc)
            .replace("<article_type>", eff_art)
            .replace("critical-review", eff_art)
        )
        stage_payload = {
            "stage": stage,
            "stage_key": skey,
            "label": stage_info.get("label", ""),
            "primary_route": str(stage_info.get("primary_route", "")).replace("<slug>", eff_slug).replace("<profile>", eff_disc),
            "secondary_fallback": str(stage_info.get("secondary_fallback", "")).replace("<slug>", eff_slug),
            "open_fallback": str(stage_info.get("open_fallback", "")).replace("<slug>", eff_slug),
            "invariant_cli": cli_cmd,
        }

    return {
        "schema_version": routing.get("schema_version", ""),
        "platform": platform,
        "workflow_strategy": eff_strategy,
        "article_type": eff_art,
        "discipline": discipline.strip() or None,
        "routing_slots": {
            "skill_surface": profile.get("skill_surface", ""),
            "native_connectors": profile.get("native_connectors", []),
            "verifier_runtime": profile.get("verifier_runtime", ""),
            "context_isolation": profile.get("context_isolation", ""),
        },
        "script_sandbox_network": bool(profile.get("script_sandbox_network", False)),
        "notes": profile.get("notes", ""),
        "stage_fallback": stage_payload,
        "relay_state_file": "state/ACTIVE_RESUME.md",
        "canonical_packet_dir": "discovery/packets/",
    }


def render_markdown(plan: dict[str, Any]) -> str:
    slots = plan["routing_slots"]
    connectors = ", ".join(f"`{c}`" for c in slots["native_connectors"])
    lines = [
        f"# Platform Route Plan — `{plan['platform']}`",
        "",
        "## 4-Slot Routing Plan",
        f"- **Skill Surface**: `{slots['skill_surface']}`",
        f"- **Workflow Strategy**: `{plan.get('workflow_strategy', 'question-matrix-curated')}` | **Article Type**: `{plan.get('article_type', 'critical-review')}`",
        f"- **Native Connectors**: {connectors}",
        f"- **Verifier Runtime**: `{slots['verifier_runtime']}`",
        f"- **Context Isolation**: `{slots['context_isolation']}`",
        f"- **Script Sandbox Network**: `{plan['script_sandbox_network']}`",
        f"- **Relay State / Packet Dir**: `{plan['relay_state_file']}` · `{plan['canonical_packet_dir']}`",
    ]
    if plan.get("notes"):
        lines.append(f"- **Notes**: {plan['notes']}")

    sf = plan.get("stage_fallback")
    if isinstance(sf, dict):
        lines.extend(
            [
                "",
                f"## Stage {sf['stage']} Fallback Chain — {sf['label']}",
                f"1. **Primary**: {sf['primary_route']}",
                f"2. **Secondary Export Fallback**: {sf['secondary_fallback']}",
                f"3. **Free Open-Access Fallback**: {sf['open_fallback']}",
                f"- **Invariant CLI**: `{sf['invariant_cli']}`",
            ]
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="route_platform.py",
        description="Resolve strategy-aware multi-platform routing slots and stage fallback chains from schemas/platform-routing.yaml.",
    )
    parser.add_argument("--platform", default="", help="Target platform profile ID.")
    parser.add_argument("--workspace", default="", help="Optional workspace path or slug (auto-reads manifest.yaml for platform, strategy, article_type, and discipline).")
    parser.add_argument("--strategy", default="", help="Optional workflow strategy (question-matrix-curated, figures-first-empirical, atomic-notes-zettelkasten, manuscript-rescue-revision).")
    parser.add_argument("--article-type", default="", help="Optional article type (e.g., systematic-review, original-research-computational).")
    parser.add_argument("--discipline", default="", help="Optional discipline profile slug.")
    parser.add_argument("--stage", type=int, default=None, help="Optional workflow stage (1..6).")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    parser.add_argument("--list", action="store_true", help="List all valid platform profiles.")
    args = parser.parse_args(argv)

    try:
        routing = load_routing()
        platforms = routing["platforms"]
        if args.list:
            if args.json:
                print(json.dumps({"platforms": sorted(platforms.keys()), "stages": list(STAGE_KEY_BY_NUM.keys()), "strategies": sorted({"question-matrix-curated", *STRATEGY_OVERRIDES.keys()})}, indent=2))
            else:
                for name in sorted(platforms.keys()):
                    print(f"- {name} ({platforms[name].get('skill_surface', '')})")
            return 0

        ws_meta: dict[str, str] = {}
        if args.workspace.strip():
            ws_meta = _load_workspace_manifest(args.workspace.strip())

        eff_platform = args.platform.strip() or ws_meta.get("platform", "")
        if not eff_platform:
            valid = ", ".join(sorted(platforms.keys()))
            print(f"ERROR: --platform or --workspace is required (or pass --list). Valid profiles: {valid}", file=sys.stderr)
            return 1

        eff_strategy = args.strategy.strip() or ws_meta.get("strategy", "question-matrix-curated")
        eff_art = args.article_type.strip() or ws_meta.get("article_type", "")
        eff_disc = args.discipline.strip() or ws_meta.get("discipline", "")
        eff_slug = ws_meta.get("slug", "")

        plan = build_route_plan(
            routing,
            eff_platform,
            args.stage,
            strategy=eff_strategy,
            article_type=eff_art,
            discipline=eff_disc,
            workspace_slug=eff_slug,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        print(render_markdown(plan), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
