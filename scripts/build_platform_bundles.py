#!/usr/bin/env python3
"""Verify cross-platform plugin parity and build <40-file Gemini web upload ZIP bundles."""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

CANONICAL_PLUGIN_NAME = "principia-rd-kernel"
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
        errors.append(".agents/plugins/marketplace.json missing principia-rd-kernel")
    if claude_entry is None:
        errors.append(".claude-plugin/marketplace.json missing principia-rd-kernel")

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="build_platform_bundles.py",
        description="Verify cross-platform parity and build <40-file Gemini upload ZIP bundles.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("dist/gemini-app-bundles"),
        help="Destination directory for ZIP bundles (default: dist/gemini-app-bundles).",
    )
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parent.parent
    errors = verify_cross_platform_parity(root)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    out_dir = args.output_dir if args.output_dir.is_absolute() else (root / args.output_dir)
    bundles = build_bundles(root, out_dir)
    for zip_path, count in bundles:
        if count >= 40:
            print(f"ERROR: Bundle {zip_path} has {count} files (>=40 limit).", file=sys.stderr)
            return 1
        print(f"BUNDLE: {zip_path.relative_to(root).as_posix()} ({count} files)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
