#!/usr/bin/env python3
"""Zero-dependency local stdio MCP JSON-RPC 2.0 server wrapping scripts/episteme.py."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SERVER_NAME = "episteme-rd"
SERVER_VERSION = "2.5.1"
DEFAULT_PROTOCOL_VERSION = "2025-03-26"
SUBPROCESS_TIMEOUT_SEC = 120

IMMUTABLE_PATH_RE = re.compile(
    r"(?:^|/)(?:data/raw(?:/|$)|(?:memory/semantic/)?metadata-lock\.yaml$)"
)

OUTPUT_FLAGS = frozenset(
    {
        "--out",
        "--out-json",
        "--out-csv",
        "--out-md",
        "--out-master",
        "--out-sections-dir",
        "--out-section-batches",
        "--out-packet",
        "--out-outline",
        "--out-mendeley-csv",
        "--queue-csv",
        "--output",
        "--output-csv",
        "--out-funnel",
        "--out-prisma",
        "--out-adjudication-csv",
        "--checkpoint",
    }
)


def _base_schema(extra_props: dict[str, Any] | None = None) -> dict[str, Any]:
    props: dict[str, Any] = {
        "args": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Additional CLI arguments forwarded directly to scripts/episteme.py <subcommand>.",
        }
    }
    if extra_props:
        props.update(extra_props)
    return {
        "type": "object",
        "properties": props,
        "additionalProperties": False,
    }


# Exact ordered tool catalog (matches plugin-manifest.json mcp_tools 1:1)
TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "episteme_route",
        "subcommand": "route",
        "description": "Resolve 4-slot multi-platform routing and stage fallback chains from schemas/platform-routing.yaml.",
        "inputSchema": _base_schema(
            {
                "platform": {"type": "string", "description": "Platform profile ID."},
                "stage": {"type": "integer", "minimum": 1, "maximum": 6, "description": "Workflow stage (1..6)."},
                "json": {"type": "boolean", "description": "Emit structured JSON output."},
                "list": {"type": "boolean", "description": "List valid platform profiles."},
            }
        ),
        "flag_map": {"platform": "--platform", "stage": "--stage", "json": "--json", "list": "--list"},
    },
    {
        "name": "episteme_init",
        "subcommand": "init",
        "description": "Provision an isolated workspace/<slug>/ with strategy, platform relay metadata, and repo_commit_sha.",
        "inputSchema": _base_schema(
            {
                "slug": {"type": "string"},
                "base_dir": {"type": "string"},
                "article_type": {"type": "string"},
                "discipline": {"type": "string"},
                "strategy": {"type": "string"},
                "platform": {"type": "string"},
                "force": {"type": "boolean"},
            }
        ),
        "flag_map": {
            "slug": "--slug",
            "base_dir": "--base-dir",
            "article_type": "--article-type",
            "discipline": "--discipline",
            "strategy": "--strategy",
            "platform": "--platform",
            "force": "--force",
        },
    },
    {
        "name": "episteme_probe",
        "subcommand": "probe",
        "description": "Run fast pre-harvest yield diagnostics without downloading full texts.",
        "inputSchema": _base_schema({"input_records": {"type": "string"}, "query_matrix": {"type": "string"}}),
        "flag_map": {"input_records": "--input-records", "query_matrix": "--query-matrix"},
    },
    {
        "name": "episteme_harvest",
        "subcommand": "harvest",
        "description": "Harvest/normalize open metadata, query matrices, or question-matrix batches.",
        "inputSchema": _base_schema(
            {
                "input_records": {"type": "string"},
                "query_matrix": {"type": "string"},
                "from_question_matrix": {"type": "string"},
                "out_jsonl": {"type": "string"},
                "out_bib": {"type": "string"},
            }
        ),
        "flag_map": {
            "input_records": "--input-records",
            "query_matrix": "--query-matrix",
            "from_question_matrix": "--from-question-matrix",
            "out_jsonl": "--out-jsonl",
            "out_bib": "--out-bib",
        },
    },
    {
        "name": "episteme_ideate",
        "subcommand": "ideate",
        "description": "Run 5-signal scientific gap analysis, review saturation audit, and kill-switch blueprints.",
        "inputSchema": _base_schema(
            {
                "input": {"type": "string"},
                "article_type": {"type": "string"},
                "discipline": {"type": "string"},
                "out_json": {"type": "string"},
                "out_md": {"type": "string"},
            }
        ),
        "flag_map": {
            "input": "--input",
            "article_type": "--article-type",
            "discipline": "--discipline",
            "out_json": "--out-json",
            "out_md": "--out-md",
        },
    },
    {
        "name": "episteme_questions",
        "subcommand": "questions",
        "description": "Generate or validate <=500-char deduplicated subsection research questions.",
        "inputSchema": _base_schema(
            {
                "outline": {"type": "string"},
                "evidence_boundary": {"type": "string"},
                "max_chars": {"type": "integer"},
                "out_json": {"type": "string"},
                "out_csv": {"type": "string"},
            }
        ),
        "flag_map": {
            "outline": "--outline",
            "evidence_boundary": "--evidence-boundary",
            "max_chars": "--max-chars",
            "out_json": "--out-json",
            "out_csv": "--out-csv",
        },
    },
    {
        "name": "episteme_screen",
        "subcommand": "screen",
        "description": "Run adaptive TF-IDF+BM25 screening, gold-seed recall check, and 3-bucket triage.",
        "inputSchema": _base_schema(
            {
                "input": {"type": "string"},
                "article_type": {"type": "string"},
                "out_funnel": {"type": "string"},
                "out_prisma": {"type": "string"},
            }
        ),
        "flag_map": {
            "input": "--input",
            "article_type": "--article-type",
            "out_funnel": "--out-funnel",
            "out_prisma": "--out-prisma",
        },
    },
    {
        "name": "episteme_curate",
        "subcommand": "curate",
        "description": "Stream Scopus chunks (100-200) or curate section batches into master reference pool.",
        "inputSchema": _base_schema(
            {
                "mode": {"type": "string"},
                "input": {"type": "string"},
                "evidence_boundary": {"type": "string"},
                "out_sections_dir": {"type": "string"},
                "out_master": {"type": "string"},
            }
        ),
        "flag_map": {
            "mode": "--mode",
            "input": "--input",
            "evidence_boundary": "--evidence-boundary",
            "out_sections_dir": "--out-sections-dir",
            "out_master": "--out-master",
        },
    },
    {
        "name": "episteme_packet",
        "subcommand": "packet",
        "description": "Build stateless anti-context-rot isolated section drafting packet.",
        "inputSchema": _base_schema(
            {
                "section_id": {"type": "string"},
                "master_pool": {"type": "string"},
                "prior_continuity": {"type": "string"},
                "out_packet": {"type": "string"},
            }
        ),
        "flag_map": {
            "section_id": "--section-id",
            "master_pool": "--master-pool",
            "prior_continuity": "--prior-continuity",
            "out_packet": "--out-packet",
        },
    },
    {
        "name": "episteme_ingest_strategy",
        "subcommand": "ingest-strategy",
        "description": "Ingest atomic Zettelkasten Markdown notes or Whitesides figures-first assets.",
        "inputSchema": _base_schema(
            {
                "mode": {"type": "string"},
                "input_dir": {"type": "string"},
                "figures_dir": {"type": "string"},
                "out_master": {"type": "string"},
                "out_outline": {"type": "string"},
                "out_md": {"type": "string"},
            }
        ),
        "flag_map": {
            "mode": "--mode",
            "input_dir": "--input-dir",
            "figures_dir": "--figures-dir",
            "out_master": "--out-master",
            "out_outline": "--out-outline",
            "out_md": "--out-md",
        },
    },
    {
        "name": "episteme_verify_refs",
        "subcommand": "verify-refs",
        "description": "Verify inline author-year / [@citekey] citations against master pool and emit Mendeley CSV.",
        "inputSchema": _base_schema(
            {
                "input": {"type": "string", "description": "Draft Markdown/QMD path."},
                "master_pool": {"type": "string", "description": "Master reference pool JSON/CSV/JSONL path."},
                "out_mendeley_csv": {"type": "string", "description": "Output mendeley_binding_checklist.csv path."},
            }
        ),
        "flag_map": {
            "input": "--input",
            "master_pool": "--master-pool",
            "out_mendeley_csv": "--out-mendeley-csv",
        },
    },
    {
        "name": "episteme_verify_compute",
        "subcommand": "verify-compute",
        "description": "Verify numeric metrics, signs, units, versions, and entity identifiers against locked raw outputs.",
        "inputSchema": _base_schema(
            {
                "raw_outputs": {"type": "string", "description": "Locked raw JSON/CSV path."},
                "input": {"type": "string", "description": "Draft Markdown/QMD path."},
                "tolerance": {"type": "number", "description": "Absolute floating-point tolerance."},
                "out_json": {"type": "string", "description": "Optional JSON report output path."},
            }
        ),
        "flag_map": {
            "raw_outputs": "--raw-outputs",
            "input": "--input",
            "tolerance": "--tolerance",
            "out_json": "--out-json",
        },
    },
    {
        "name": "episteme_reverse_outline",
        "subcommand": "reverse-outline",
        "description": "Non-destructive reverse-outline, redundancy, uncited-number, and mixed-unit auditor.",
        "inputSchema": _base_schema(
            {
                "input": {"type": "string", "description": "Draft Markdown/QMD path."},
                "strict": {"type": "boolean", "description": "Exit non-zero if any advisory issues exist."},
                "out_json": {"type": "string"},
                "out_md": {"type": "string"},
            }
        ),
        "flag_map": {
            "input": "--input",
            "strict": "--strict",
            "out_json": "--out-json",
            "out_md": "--out-md",
        },
    },
    {
        "name": "episteme_preflight",
        "subcommand": "preflight",
        "description": "Run publisher and article-type preflight checks on a candidate manuscript.",
        "inputSchema": _base_schema(
            {
                "input": {"type": "string"},
                "profile": {"type": "string"},
                "article_type": {"type": "string"},
                "bib": {"type": "string"},
                "corpus": {"type": "string"},
            }
        ),
        "flag_map": {
            "input": "--input",
            "profile": "--profile",
            "article_type": "--article-type",
            "bib": "--bib",
            "corpus": "--corpus",
        },
    },
    {
        "name": "episteme_disclosure",
        "subcommand": "disclosure",
        "description": "Optional non-blocking publisher-adapted assistance disclosure note helper.",
        "inputSchema": _base_schema(
            {
                "publisher": {"type": "string", "description": "generic | elsevier | springer-nature | wiley | frontiers"},
                "tools": {"type": "string", "description": "Tool names to disclose."},
            }
        ),
        "flag_map": {"publisher": "--publisher", "tools": "--tools"},
    },
    {
        "name": "episteme_validate",
        "subcommand": "validate",
        "description": "Validate kernel manifests, schemas, routing, skills, and script portability.",
        "inputSchema": _base_schema(),
        "flag_map": {},
    },
    {
        "name": "episteme_status",
        "subcommand": "status",
        "description": "Inspect workspace profile, completed vs. missing stage artifacts, active HCP gate, and exact next command.",
        "inputSchema": _base_schema(
            {
                "workspace": {"type": "string", "description": "Workspace path or slug under workspace/."},
                "json": {"type": "boolean", "description": "Emit structured JSON output."},
            }
        ),
        "flag_map": {"workspace": "--workspace", "json": "--json"},
    },
    {
        "name": "episteme_next",
        "subcommand": "next",
        "description": "Emit a deterministic 4-Part Relay Card for the next verified stage, HCP gate, attachment telemetry, and target app.",
        "inputSchema": _base_schema(
            {
                "workspace": {"type": "string", "description": "Workspace path or slug under workspace/."},
                "target_app": {
                    "type": "string",
                    "enum": ["auto", "gemini", "claude", "chatgpt", "notebooklm", "local"],
                    "description": "Target LLM surface (default: auto from manifest.yaml).",
                },
                "section": {"type": "string", "description": "Optional section ID for Stage 5 packet selection."},
                "write": {"type": "boolean", "description": "Write handoffs/next_prompt.md and update state/ACTIVE_RESUME.md pointer."},
                "json": {"type": "boolean", "description": "Emit structured JSON payload instead of Markdown."},
            }
        ),
        "flag_map": {
            "workspace": "--workspace",
            "target_app": "--target-app",
            "section": "--section",
            "write": "--write",
            "json": "--json",
        },
    },
]

TOOL_BY_NAME: dict[str, dict[str, Any]] = {spec["name"]: spec for spec in TOOL_SPECS}


def find_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _is_immutable_target(raw_path: str, root: Path) -> bool:
    norm = raw_path.strip().replace("\\", "/")
    if not norm:
        return False
    if IMMUTABLE_PATH_RE.search(norm):
        return True
    try:
        resolved = (Path(raw_path) if Path(raw_path).is_absolute() else (root / raw_path)).resolve().as_posix()
        if IMMUTABLE_PATH_RE.search(resolved):
            return True
    except OSError:
        pass
    return False


def check_immutable_args(argv: list[str], root: Path) -> str | None:
    """Return blocked path string if any output flag targets immutable data/raw/ or metadata-lock.yaml."""
    i = 0
    while i < len(argv):
        tok = argv[i]
        if "=" in tok:
            flag, val = tok.split("=", 1)
            if flag in OUTPUT_FLAGS and _is_immutable_target(val, root):
                return f"{flag}={val}"
        elif tok in OUTPUT_FLAGS and i + 1 < len(argv):
            val = argv[i + 1]
            if _is_immutable_target(val, root):
                return f"{tok} {val}"
            i += 1
        elif tok.startswith("-") is False and _is_immutable_target(tok, root):
            # Defensive: also block raw positional targeting metadata-lock.yaml directly
            if tok.replace("\\", "/").endswith("metadata-lock.yaml"):
                return tok
        i += 1
    return None


def build_subcommand_argv(spec: dict[str, Any], arguments: dict[str, Any]) -> list[str]:
    flag_map: dict[str, str] = spec.get("flag_map") or {}
    allowed_keys = set(flag_map.keys()) | {"args"}
    unknown = sorted(k for k in arguments if k not in allowed_keys)
    if unknown:
        raise ValueError(
            f"Unknown argument key(s) for '{spec['name']}': {', '.join(unknown)}. "
            f"Allowed keys: {', '.join(sorted(allowed_keys))}."
        )
    argv: list[str] = []
    for key, flag in flag_map.items():
        if key not in arguments or arguments[key] is None:
            continue
        val = arguments[key]
        if isinstance(val, bool):
            if val:
                argv.append(flag)
        else:
            argv.extend([flag, str(val)])
    extra = arguments.get("args")
    if extra is not None:
        if not isinstance(extra, list) or not all(isinstance(x, str) for x in extra):
            raise ValueError("'args' must be an array of strings.")
        argv.extend(extra)
    return argv


def public_tools_list() -> list[dict[str, Any]]:
    return [
        {
            "name": spec["name"],
            "description": spec["description"],
            "inputSchema": spec["inputSchema"],
        }
        for spec in TOOL_SPECS
    ]


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _write_message(msg: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle_request(msg: dict[str, Any], root: Path) -> dict[str, Any] | None:
    method = msg.get("method")
    # Notifications have no "id" member — silently ignore with zero stdout output
    if "id" not in msg:
        return None
    req_id = msg["id"]
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

    if method == "initialize":
        client_ver = params.get("protocolVersion")
        proto = client_ver if isinstance(client_ver, str) and client_ver.strip() else DEFAULT_PROTOCOL_VERSION
        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": proto,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        )

    if method == "ping":
        return _jsonrpc_result(req_id, {})

    if method == "tools/list":
        return _jsonrpc_result(req_id, {"tools": public_tools_list()})

    if method == "tools/call":
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or tool_name not in TOOL_BY_NAME:
            return _jsonrpc_error(
                req_id,
                -32602,
                f"Unknown tool '{tool_name}'. Valid tools: {', '.join(TOOL_BY_NAME.keys())}",
            )
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return _jsonrpc_error(req_id, -32602, "'arguments' must be a JSON object.")

        spec = TOOL_BY_NAME[tool_name]
        try:
            argv = build_subcommand_argv(spec, arguments)
        except ValueError as exc:
            return _jsonrpc_error(req_id, -32602, str(exc))

        blocked = check_immutable_args(argv, root)
        if blocked is not None:
            return _jsonrpc_result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                f"IMMUTABLE_PATH_BLOCKED: Refused execution of '{tool_name}' "
                                f"targeting immutable path '{blocked}'."
                            ),
                        }
                    ],
                    "isError": True,
                },
            )

        episteme_cli = root / "scripts" / "episteme.py"
        cmd = [sys.executable, str(episteme_cli), spec["subcommand"], *argv]
        try:
            proc = subprocess.run(
                cmd,
                cwd=root,
                shell=False,
                capture_output=True,
                text=True,
                timeout=SUBPROCESS_TIMEOUT_SEC,
                check=False,
            )
            payload = {
                "tool": tool_name,
                "subcommand": spec["subcommand"],
                "exit_code": int(proc.returncode),
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            }
            return _jsonrpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                    "isError": proc.returncode != 0,
                },
            )
        except subprocess.TimeoutExpired:
            return _jsonrpc_result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                {
                                    "tool": tool_name,
                                    "subcommand": spec["subcommand"],
                                    "exit_code": -1,
                                    "stdout": "",
                                    "stderr": f"Subprocess timed out after {SUBPROCESS_TIMEOUT_SEC}s.",
                                },
                                ensure_ascii=False,
                            ),
                        }
                    ],
                    "isError": True,
                },
            )

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method!r}")


def serve_stdio(root: Path) -> int:
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            _write_message(_jsonrpc_error(None, -32700, f"Parse error: {exc}"))
            continue
        if not isinstance(msg, dict):
            _write_message(_jsonrpc_error(None, -32600, "Invalid Request: expected JSON object."))
            continue
        resp = handle_request(msg, root)
        if resp is not None:
            _write_message(resp)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="episteme_mcp.py",
        description="Zero-dependency local stdio MCP JSON-RPC 2.0 server wrapping scripts/episteme.py.",
    )
    parser.add_argument(
        "--list-tools",
        action="store_true",
        help="Print JSON array of exposed MCP tools/schemas and exit 0.",
    )
    args = parser.parse_args(argv)

    if args.list_tools:
        print(json.dumps(public_tools_list(), indent=2, ensure_ascii=False))
        return 0

    return serve_stdio(find_repo_root())


if __name__ == "__main__":
    sys.exit(main())
