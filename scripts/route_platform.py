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


def build_route_plan(routing: dict[str, Any], platform: str, stage: int | None) -> dict[str, Any]:
    platforms = routing["platforms"]
    fallbacks = routing["stage_fallbacks"]
    if platform not in platforms:
        valid = ", ".join(sorted(platforms.keys()))
        raise ValueError(f"Unknown platform '{platform}'. Valid profiles: {valid}")

    profile = platforms[platform]
    stage_payload: dict[str, Any] | None = None
    if stage is not None:
        if stage not in STAGE_KEY_BY_NUM:
            raise ValueError(f"Invalid stage {stage!r}. Must be an integer from 1 to 6.")
        skey = STAGE_KEY_BY_NUM[stage]
        stage_info = fallbacks.get(skey)
        if not isinstance(stage_info, dict):
            raise ValueError(f"Missing stage fallback entry '{skey}' in schemas/platform-routing.yaml.")
        stage_payload = {
            "stage": stage,
            "stage_key": skey,
            "label": stage_info.get("label", ""),
            "primary_route": stage_info.get("primary_route", ""),
            "secondary_fallback": stage_info.get("secondary_fallback", ""),
            "open_fallback": stage_info.get("open_fallback", ""),
            "invariant_cli": stage_info.get("invariant_cli", ""),
        }

    return {
        "schema_version": routing.get("schema_version", ""),
        "platform": platform,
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
        description="Resolve multi-platform routing slots and stage fallback chains from schemas/platform-routing.yaml.",
    )
    parser.add_argument("--platform", default="", help="Target platform profile ID.")
    parser.add_argument("--stage", type=int, default=None, help="Optional workflow stage (1..6).")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    parser.add_argument("--list", action="store_true", help="List all valid platform profiles.")
    args = parser.parse_args(argv)

    try:
        routing = load_routing()
        platforms = routing["platforms"]
        if args.list:
            if args.json:
                print(json.dumps({"platforms": sorted(platforms.keys()), "stages": list(STAGE_KEY_BY_NUM.keys())}, indent=2))
            else:
                for name in sorted(platforms.keys()):
                    print(f"- {name} ({platforms[name].get('skill_surface', '')})")
            return 0

        if not args.platform.strip():
            valid = ", ".join(sorted(platforms.keys()))
            print(f"ERROR: --platform is required (or pass --list). Valid profiles: {valid}", file=sys.stderr)
            return 1

        plan = build_route_plan(routing, args.platform.strip(), args.stage)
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
