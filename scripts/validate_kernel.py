#!/usr/bin/env python3
"""Deterministic validator and immutable-path guard for the episteme-rd kernel."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

CANONICAL_PLUGIN_NAME = "episteme-rd-kernel"
IMMUTABLE_PATH_PATTERNS = (
    re.compile(r"(^|/|\\)data(/|\\)raw(/|\\|$)"),
    re.compile(r"(^|/|\\)metadata-lock\.yaml$"),
    re.compile(r"(^|/|\\)memory(/|\\)semantic(/|\\)metadata-lock\.yaml$"),
)
MUTATING_SHELL_PATTERNS = (
    re.compile(r"(^|\s)(rm|mv|cp|tee|touch|truncate|chmod|chown|ln|dd|install)\b"),
    re.compile(r"(>>?|1>|2>|&>)\s*"),
    re.compile(r"\bsed\s+-i\b"),
    re.compile(r"\bpython3?\b.*\b(open|write|unlink|rmdir|rename|replace)\b"),
)

REQUIRED_FILES = (
    "AGENTS.md",
    "plugin.json",
    ".agents/plugins/marketplace.json",
    ".claude-plugin/marketplace.json",
    ".claude-plugin/plugin.json",
    "hooks.json",
    "mcp_config.json",
    "schemas/manifest.template.yaml",
    "schemas/connectors.template.yaml",
    "schemas/evidence-ledger.schema.json",
    "schemas/outline.schema.json",
    "schemas/skill-routing.yaml",
    "schemas/platform-routing.yaml",
    "scripts/validate_kernel.py",
    "scripts/workspace_status.py",
    "scripts/relay_conductor.py",
)


def find_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def load_json(path: Path, errors: list[str]) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"Invalid JSON in {path.as_posix()}: {exc}")
        return None


def validate_kernel(root: Path) -> list[str]:
    errors: list[str] = []

    for rel in REQUIRED_FILES:
        p = root / rel
        if not p.is_file():
            errors.append(f"Missing required kernel file: {rel}")
        elif p.stat().st_size == 0:
            errors.append(f"Required kernel file is empty: {rel}")

    if errors:
        return errors

    # 1. Validate AGENTS.md constitutional invariants
    agents_text = (root / "AGENTS.md").read_text(encoding="utf-8")
    for token in (
        "Main",
        "Sub",
        "Nano",
        "T1",
        "T2",
        "T3",
        "T4",
        "T5",
        "ACE",
        "data/raw/",
        "metadata-lock.yaml",
        "memory/semantic/metadata-lock.yaml",
        "Pandoc",
        "Mendeley",
        "Zotero",
    ):
        if token not in agents_text:
            errors.append(f"AGENTS.md missing required constitutional term: {token}")

    # 2. Validate cross-platform manifests & canonical plugin name
    agy_manifest = load_json(root / "plugin.json", errors)
    if isinstance(agy_manifest, dict):
        if agy_manifest.get("name") != CANONICAL_PLUGIN_NAME:
            errors.append(
                f"plugin.json name must be '{CANONICAL_PLUGIN_NAME}', got {agy_manifest.get('name')!r}"
            )

    claude_manifest = load_json(root / ".claude-plugin/plugin.json", errors)
    if isinstance(claude_manifest, dict):
        if claude_manifest.get("name") != CANONICAL_PLUGIN_NAME:
            errors.append(
                f".claude-plugin/plugin.json name must be '{CANONICAL_PLUGIN_NAME}', got {claude_manifest.get('name')!r}"
            )

    for mkt_rel in (
        ".agents/plugins/marketplace.json",
        ".claude-plugin/marketplace.json",
    ):
        mkt = load_json(root / mkt_rel, errors)
        if isinstance(mkt, dict):
            plugins = mkt.get("plugins")
            if not isinstance(plugins, list) or not any(
                isinstance(item, dict) and item.get("name") == CANONICAL_PLUGIN_NAME
                for item in plugins
            ):
                errors.append(
                    f"{mkt_rel} must list a plugin with name '{CANONICAL_PLUGIN_NAME}'"
                )

    # 3. Validate hooks.json
    hooks = load_json(root / "hooks.json", errors)
    if isinstance(hooks, dict):
        has_session_start = False
        has_pre_tool = False
        for _, spec in hooks.items():
            if not isinstance(spec, dict):
                continue
            if isinstance(spec.get("SessionStart"), list) and spec["SessionStart"]:
                has_session_start = True
            if isinstance(spec.get("PreToolUse"), list) and spec["PreToolUse"]:
                has_pre_tool = True
        if not has_session_start:
            errors.append("hooks.json must define at least one SessionStart hook")
        if not has_pre_tool:
            errors.append("hooks.json must define at least one PreToolUse hook")

    # 4. Validate mcp_config.json (opt-in consensus and google-drive disabled by default)
    mcp = load_json(root / "mcp_config.json", errors)
    if isinstance(mcp, dict):
        servers = mcp.get("mcpServers")
        if not isinstance(servers, dict):
            errors.append("mcp_config.json must contain an 'mcpServers' object")
        else:
            for srv in ("consensus", "google-drive"):
                entry = servers.get(srv)
                if not isinstance(entry, dict):
                    errors.append(f"mcp_config.json missing server '{srv}'")
                elif entry.get("disabled") is not True:
                    errors.append(
                        f"mcp_config.json server '{srv}' must have 'disabled': true by default"
                    )

    # 5. Validate schemas/evidence-ledger.schema.json
    ledger_schema = load_json(root / "schemas/evidence-ledger.schema.json", errors)
    if isinstance(ledger_schema, dict):
        delta = ledger_schema.get("$defs", {}).get("deltaEntry", {})
        tier_enum = delta.get("properties", {}).get("tier", {}).get("enum")
        if tier_enum != ["T1", "T2", "T3", "T4"]:
            errors.append(
                "schemas/evidence-ledger.schema.json tier.enum must be ['T1', 'T2', 'T3', 'T4']"
            )

    # 6. Validate YAML templates (stdlib structural check)
    manifest_yaml = (root / "schemas/manifest.template.yaml").read_text(encoding="utf-8")
    for required_line in (
        "schema_version:",
        "kernel_name:",
        "data/raw/",
        "metadata-lock.yaml",
        "memory/semantic/metadata-lock.yaml",
    ):
        if required_line not in manifest_yaml:
            errors.append(f"schemas/manifest.template.yaml missing '{required_line}'")

    connectors_yaml = (root / "schemas/connectors.template.yaml").read_text(encoding="utf-8")
    for required_line in ("schema_version:", "connectors:", "consensus:", "google-drive:", "enabled: false"):
        if required_line not in connectors_yaml:
            errors.append(f"schemas/connectors.template.yaml missing '{required_line}'")

    # 7. Validate every directory inside .agents/skills/ and cross-check manifests
    _validate_skills_directory(root, agy_manifest, claude_manifest, errors)

    # 8. Validate schemas/skill-routing.yaml against disk skills & stage/tier/disjoint invariants
    _validate_skill_routing(root, errors)

    # 9. Validate schemas/platform-routing.yaml (no tabs, 5 required platforms, 6 stage fallbacks)
    _validate_platform_routing(root, errors)

    return errors


def _parse_skill_frontmatter(text: str) -> dict[str, str] | None:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return None
    fm: dict[str, str] = {}
    for line in lines[1:end_idx]:
        if ":" in line:
            key, val = line.split(":", 1)
            fm[key.strip()] = val.strip().strip('"').strip("'")
    return fm


def _validate_skills_directory(
    root: Path,
    agy_manifest: Any,
    claude_manifest: Any,
    errors: list[str],
) -> None:
    skills_root = root / ".agents" / "skills"
    if not skills_root.is_dir():
        errors.append("Missing .agents/skills directory")
        return

    skill_dirs = sorted(p for p in skills_root.iterdir() if p.is_dir() and not p.name.startswith("."))
    if not skill_dirs:
        errors.append(".agents/skills contains no skill directories")
        return

    agy_skills = {
        Path(s).name for s in (agy_manifest.get("skills") or []) if isinstance(s, str)
    } if isinstance(agy_manifest, dict) else set()
    claude_skills = {
        Path(s).name for s in (claude_manifest.get("skills") or []) if isinstance(s, str)
    } if isinstance(claude_manifest, dict) else set()

    codex_mkt = load_json(root / ".agents/plugins/marketplace.json", errors)
    codex_skills: set[str] = set()
    if isinstance(codex_mkt, dict):
        for item in codex_mkt.get("plugins") or []:
            if isinstance(item, dict) and item.get("name") == CANONICAL_PLUGIN_NAME:
                codex_skills = {s for s in (item.get("skills") or []) if isinstance(s, str)}

    for skill_dir in skill_dirs:
        skill_name = skill_dir.name
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.is_file():
            errors.append(f".agents/skills/{skill_name} missing SKILL.md")
            continue

        content = skill_md.read_text(encoding="utf-8")
        line_count = len(content.splitlines())
        if line_count == 0:
            errors.append(f".agents/skills/{skill_name}/SKILL.md is empty")
            continue
        if line_count >= 500:
            errors.append(
                f".agents/skills/{skill_name}/SKILL.md exceeds 500-line limit ({line_count} lines)"
            )

        fm = _parse_skill_frontmatter(content)
        if fm is None:
            errors.append(f".agents/skills/{skill_name}/SKILL.md missing valid YAML frontmatter")
            continue

        if fm.get("name") != skill_name:
            errors.append(
                f".agents/skills/{skill_name}/SKILL.md frontmatter name {fm.get('name')!r} != directory '{skill_name}'"
            )

        desc = fm.get("description", "")
        if not desc:
            errors.append(f".agents/skills/{skill_name}/SKILL.md missing frontmatter description")
        elif len(desc) >= 1024:
            errors.append(
                f".agents/skills/{skill_name}/SKILL.md description exceeds 1024 chars ({len(desc)})"
            )
        if "Do NOT use" not in desc or not desc.split("Do NOT use", 1)[1].strip(" .:;"):
            errors.append(
                f".agents/skills/{skill_name}/SKILL.md description missing non-empty 'Do NOT use...' negative trigger"
            )

        if skill_name not in agy_skills:
            errors.append(f"Skill '{skill_name}' is not registered in plugin.json")
        if skill_name not in codex_skills:
            errors.append(
                f"Skill '{skill_name}' is not registered in .agents/plugins/marketplace.json"
            )
        if skill_name not in claude_skills:
            errors.append(f"Skill '{skill_name}' is not registered in .claude-plugin/plugin.json")


VALID_ROUTING_STAGES = {
    "global",
    "framing_discovery",
    "acquisition_screening",
    "synthesis_verification",
    "authoring_review",
    "preflight_publishing",
}
VALID_ROUTING_TIERS = {"main", "sub", "guard"}


def _parse_skill_routing_yaml(text: str) -> dict[str, dict[str, Any]]:
    """Parse the skills: mapping from schemas/skill-routing.yaml using stdlib only."""
    skills: dict[str, dict[str, Any]] = {}
    in_skills = False
    current_skill: str | None = None
    current_list_key: str | None = None

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        if raw_line.startswith("skills:"):
            in_skills = True
            current_skill = None
            current_list_key = None
            continue

        if not in_skills:
            continue

        # Top-level key ending skills: block
        if not raw_line.startswith(" "):
            break

        # 2-space indented skill ID
        m_skill = re.match(r"^  ([a-z0-9-]+):\s*$", raw_line)
        if m_skill:
            current_skill = m_skill.group(1)
            skills[current_skill] = {}
            current_list_key = None
            continue

        if current_skill is None:
            continue

        # 4-space indented field
        m_field = re.match(r"^    ([a-z_]+):(.*)$", raw_line)
        if m_field:
            key = m_field.group(1)
            val = m_field.group(2).strip()
            if val == "[]":
                skills[current_skill][key] = []
                current_list_key = None
            elif val == "":
                skills[current_skill][key] = []
                current_list_key = key
            elif val.startswith("[") and val.endswith("]"):
                inner = val[1:-1].strip()
                items = [
                    it.strip().strip('"').strip("'")
                    for it in inner.split(",")
                    if it.strip()
                ]
                skills[current_skill][key] = items
                current_list_key = None
            else:
                skills[current_skill][key] = val.strip('"').strip("'")
                current_list_key = None
            continue

        # 6-space indented list item
        m_item = re.match(r"^      -\s+(.+)$", raw_line)
        if m_item and current_list_key is not None:
            item_val = m_item.group(1).strip().strip('"').strip("'")
            skills[current_skill].setdefault(current_list_key, []).append(item_val)

    return skills


def _validate_skill_routing(root: Path, errors: list[str]) -> None:
    routing_path = root / "schemas" / "skill-routing.yaml"
    if not routing_path.is_file():
        return

    skills_root = root / ".agents" / "skills"
    disk_skills = {
        p.name for p in skills_root.iterdir() if p.is_dir() and not p.name.startswith(".")
    } if skills_root.is_dir() else set()

    routing = _parse_skill_routing_yaml(routing_path.read_text(encoding="utf-8"))
    routing_skills = set(routing.keys())

    missing_in_routing = sorted(disk_skills - routing_skills)
    if missing_in_routing:
        errors.append(
            f"schemas/skill-routing.yaml missing disk skill(s): {missing_in_routing}"
        )

    extra_in_routing = sorted(routing_skills - disk_skills)
    if extra_in_routing:
        errors.append(
            f"schemas/skill-routing.yaml lists unknown skill(s) not on disk: {extra_in_routing}"
        )

    for skill_id in sorted(routing_skills):
        spec = routing[skill_id]
        stage = spec.get("stage")
        if stage not in VALID_ROUTING_STAGES:
            errors.append(
                f"schemas/skill-routing.yaml '{skill_id}' invalid stage {stage!r}"
            )
        tier = spec.get("tier")
        if tier not in VALID_ROUTING_TIERS:
            errors.append(
                f"schemas/skill-routing.yaml '{skill_id}' invalid tier {tier!r}"
            )
        if not isinstance(spec.get("required_inputs"), list):
            errors.append(
                f"schemas/skill-routing.yaml '{skill_id}' missing required_inputs list"
            )
        produces = spec.get("produces")
        if not isinstance(produces, str) or not produces.strip():
            errors.append(
                f"schemas/skill-routing.yaml '{skill_id}' missing non-empty produces"
            )
        disjoint = spec.get("disjoint_from")
        if not isinstance(disjoint, list):
            errors.append(
                f"schemas/skill-routing.yaml '{skill_id}' missing disjoint_from list"
            )
        else:
            if skill_id in disjoint:
                errors.append(
                    f"schemas/skill-routing.yaml '{skill_id}' lists itself in disjoint_from"
                )
            for target in disjoint:
                if target not in disk_skills:
                    errors.append(
                        f"schemas/skill-routing.yaml '{skill_id}' disjoint_from unknown target '{target}'"
                    )

        declared_scripts = spec.get("scripts")
        if declared_scripts is not None:
            if not isinstance(declared_scripts, list):
                errors.append(
                    f"schemas/skill-routing.yaml '{skill_id}' scripts field must be a list"
                )
            else:
                for script_rel in declared_scripts:
                    script_path = root / str(script_rel)
                    if not script_path.is_file():
                        errors.append(
                            f"schemas/skill-routing.yaml '{skill_id}' references missing script '{script_rel}'"
                        )

    arch_path = root / "docs" / "ARCHITECTURE.md"
    if arch_path.is_file():
        arch_text = arch_path.read_text(encoding="utf-8")
        referenced = sorted(
            set(re.findall(r"`((?:\.agents/skills|scripts)/[A-Za-z0-9._/-]+\.py)`", arch_text))
        )
        for script_rel in referenced:
            if not (root / script_rel).is_file():
                errors.append(
                    f"docs/ARCHITECTURE.md references missing script '{script_rel}'"
                )

    facade_path = root / "scripts" / "episteme.py"
    if facade_path.is_file():
        facade_text = facade_path.read_text(encoding="utf-8")
        facade_scripts = sorted(
            set(re.findall(r'"((?:\.agents/skills|scripts)/[A-Za-z0-9._/-]+\.py)"', facade_text))
        )
        for script_rel in facade_scripts:
            if not (root / script_rel).is_file():
                errors.append(
                    f"scripts/episteme.py references missing script '{script_rel}'"
                )

    mcp_server = root / "scripts" / "episteme_mcp.py"
    if not mcp_server.is_file():
        errors.append("Missing required local MCP server script: scripts/episteme_mcp.py")

    mcp_examples = root / "adapters" / "mcp" / "mcp-config-examples.json"
    if not mcp_examples.is_file():
        errors.append("Missing MCP config examples: adapters/mcp/mcp-config-examples.json")
    else:
        parsed = load_json(mcp_examples, errors)
        if isinstance(parsed, dict) and not isinstance(parsed.get("clients"), dict):
            errors.append("adapters/mcp/mcp-config-examples.json must contain a 'clients' object")


REQUIRED_PLATFORMS = (
    "gemini-web-antigravity",
    "chatgpt-project-plugins",
    "claude-cowork-code",
    "open-local-stack",
    "hybrid-relay",
)
REQUIRED_STAGE_FALLBACKS = (
    "stage_1_landscape",
    "stage_2_boundary",
    "stage_3_collection",
    "stage_4_curation",
    "stage_5_drafting",
    "stage_6_audit",
)


def _validate_platform_routing(root: Path, errors: list[str]) -> None:
    plat_path = root / "schemas" / "platform-routing.yaml"
    if not plat_path.is_file():
        return
    text = plat_path.read_text(encoding="utf-8")
    if "\t" in text:
        errors.append("schemas/platform-routing.yaml must not contain tab characters")

    section: str | None = None
    found_platforms: set[str] = set()
    found_stages: set[str] = set()
    for idx, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not raw_line.startswith(" "):
            if raw_line.startswith("platforms:"):
                section = "platforms"
            elif raw_line.startswith("stage_fallbacks:"):
                section = "stage_fallbacks"
            else:
                section = None
            continue
        if raw_line.startswith(" ") and not raw_line.startswith("      ") and stripped.count('"') % 2 == 1:
            errors.append(f"schemas/platform-routing.yaml line {idx}: unmatched double quote")
        m_entry = re.match(r"^  ([a-z0-9_-]+):\s*$", raw_line)
        if m_entry:
            if section == "platforms":
                found_platforms.add(m_entry.group(1))
            elif section == "stage_fallbacks":
                found_stages.add(m_entry.group(1))

    for prof in REQUIRED_PLATFORMS:
        if prof not in found_platforms:
            errors.append(f"schemas/platform-routing.yaml missing required platform profile '{prof}'")
    for skey in REQUIRED_STAGE_FALLBACKS:
        if skey not in found_stages:
            errors.append(f"schemas/platform-routing.yaml missing required stage fallback '{skey}'")


def _references_immutable_path(text: str) -> bool:
    normalized = text.replace("\\", "/")
    return any(pat.search(normalized) for pat in IMMUTABLE_PATH_PATTERNS)


def guard_immutable() -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        print(json.dumps({"decision": "deny", "reason": "Empty hook payload on stdin."}))
        return 1

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(json.dumps({"decision": "deny", "reason": f"Invalid hook JSON: {exc}"}))
        return 1

    tool_call = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
    tool_name = tool_call.get("name") or payload.get("tool_name") or ""
    args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else payload.get("tool_input", {})
    if not isinstance(args, dict):
        args = {}

    # Check explicit path arguments (Antigravity, Claude Code, and generic tool_input payloads)
    for key in ("TargetFile", "file_path", "path", "Path", "target_file", "AbsolutePath"):
        val = args.get(key)
        if isinstance(val, str) and _references_immutable_path(val):
            print(
                json.dumps(
                    {
                        "decision": "deny",
                        "reason": (
                            f"Blocked by Episteme R&D immutable-path guard: "
                            f"'{val}' is under locked data/raw/ or metadata-lock.yaml."
                        ),
                    }
                )
            )
            return 2

    # Check shell command arguments for mutating operations on immutable paths
    cmd = args.get("CommandLine") or args.get("command") or ""
    if isinstance(cmd, str) and cmd and _references_immutable_path(cmd):
        if any(pat.search(cmd) for pat in MUTATING_SHELL_PATTERNS) or tool_name in ("run_command", "Bash"):
            if any(pat.search(cmd) for pat in MUTATING_SHELL_PATTERNS):
                print(
                    json.dumps(
                        {
                            "decision": "deny",
                            "reason": (
                                "Blocked by Episteme R&D immutable-path guard: "
                                "shell command attempts to mutate data/raw/ or metadata-lock.yaml."
                            ),
                        }
                    )
                )
                return 2

    print(json.dumps({"decision": "allow"}))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="validate_kernel.py",
        description="Deterministic validator and immutable-path guard for episteme-rd-kernel.",
    )
    parser.add_argument(
        "--quiet-check",
        action="store_true",
        help="Validate kernel quietly (for SessionStart hooks); prints only on error.",
    )
    parser.add_argument(
        "--guard-immutable",
        action="store_true",
        help="Run PreToolUse immutable-path guard reading hook JSON from stdin.",
    )
    args = parser.parse_args(argv)

    if args.guard_immutable:
        return guard_immutable()

    root = find_repo_root()
    errors = validate_kernel(root)

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    if args.quiet_check:
        if not sys.stdin.isatty():
            stdin_data = sys.stdin.read().strip()
            if stdin_data:
                print("{}")
        return 0

    print(f"OK: {CANONICAL_PLUGIN_NAME} kernel validated ({len(REQUIRED_FILES)} files verified).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
