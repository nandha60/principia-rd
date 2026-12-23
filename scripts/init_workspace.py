#!/usr/bin/env python3
"""On-demand isolated workspace provisioner for principia-rd."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")

SCAFFOLD_DIRS = (
    "data/raw",
    "data/extracted",
    "data/analyzed",
    "memory/semantic",
    "memory/working",
    "state",
    "requests",
    "manuscript/sections",
    "figures",
    "reviews",
    "dist",
)


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def render_manifest(
    template_text: str,
    slug: str,
    article_type: str,
    discipline: str,
    created_at: str,
) -> str:
    text = template_text
    text = re.sub(
        r'^(\s*id:\s*).*$',
        rf'\1"{slug}"',
        text,
        count=1,
        flags=re.MULTILINE,
    )
    text = re.sub(
        r'^(\s*title:\s*).*$',
        rf'\1"{slug}"',
        text,
        count=1,
        flags=re.MULTILINE,
    )
    text = re.sub(
        r'^(\s*domain:\s*).*$',
        rf'\1"{discipline}"',
        text,
        count=1,
        flags=re.MULTILINE,
    )
    text = re.sub(
        r'^(\s*created_at:\s*).*$',
        rf'\1"{created_at}"',
        text,
        count=1,
        flags=re.MULTILINE,
    )

    extra_fields = (
        f'  project_id: "{slug}"\n'
        f'  article_type: "{article_type}"\n'
        f'  discipline: "{discipline}"\n'
    )
    text = re.sub(
        r'(^\s*domain:\s*".*"\n)',
        rf"\1{extra_fields}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    return text


def provision_workspace(
    root: Path,
    slug: str,
    base_dir: Path,
    article_type: str,
    discipline: str,
    git_branch: str | None,
    force: bool,
) -> Path:
    if not SLUG_RE.match(slug):
        raise ValueError(
            f"Invalid project slug {slug!r}; use lowercase alphanumeric, '.', '_', or '-'."
        )

    manifest_tpl = root / "schemas/manifest.template.yaml"
    connectors_tpl = root / "schemas/connectors.template.yaml"
    if not manifest_tpl.is_file() or not connectors_tpl.is_file():
        raise FileNotFoundError("Kernel schema templates not found under schemas/.")

    resolved_base = base_dir if base_dir.is_absolute() else (root / base_dir)
    target_dir = resolved_base / slug

    if target_dir.exists() and not force:
        raise FileExistsError(
            f"Workspace already exists at '{target_dir}'. Pass --force to overwrite."
        )

    for rel_dir in SCAFFOLD_DIRS:
        (target_dir / rel_dir).mkdir(parents=True, exist_ok=True)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest_content = render_manifest(
        manifest_tpl.read_text(encoding="utf-8"),
        slug=slug,
        article_type=article_type,
        discipline=discipline,
        created_at=now_iso,
    )
    (target_dir / "manifest.yaml").write_text(manifest_content, encoding="utf-8")
    (target_dir / "connectors.yaml").write_text(
        connectors_tpl.read_text(encoding="utf-8"), encoding="utf-8"
    )

    (target_dir / "data/raw/.gitkeep").write_text("", encoding="utf-8")
    (target_dir / "memory/semantic/evidence-ledger.jsonl").write_text("", encoding="utf-8")
    (target_dir / "state/handoff_queue.jsonl").write_text("", encoding="utf-8")
    (target_dir / "requests/author_pdf_queue.csv").write_text(
        "normalized_doi,title,access,provenance_candidate,source_line\n",
        encoding="utf-8",
    )
    (target_dir / "memory/working/ACTIVE_RESUME.md").write_text(
        f"# ACTIVE_RESUME — {slug}\n\n"
        f"- **Project ID**: `{slug}`\n"
        f"- **Article Type**: `{article_type}`\n"
        f"- **Discipline**: `{discipline}`\n"
        f"- **Initialized (UTC)**: `{now_iso}`\n",
        encoding="utf-8",
    )

    if git_branch is not None:
        branch_name = git_branch if git_branch else f"sprint/{slug}"
        subprocess.run(
            ["git", "init", "-b", branch_name],
            cwd=target_dir,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    return target_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="init_workspace.py",
        description="Provision an isolated Principia R&D project workspace from kernel templates.",
    )
    parser.add_argument(
        "--slug",
        required=True,
        help="Project slug (e.g., climate-catalyst-sr).",
    )
    parser.add_argument(
        "--base-dir",
        type=Path,
        default=Path("workspace"),
        help="Parent directory for workspaces (default: workspace).",
    )
    parser.add_argument(
        "--article-type",
        default="research-article",
        help="Article or deliverable type (default: research-article).",
    )
    parser.add_argument(
        "--discipline",
        default="general-rd",
        help="Discipline profile (default: general-rd).",
    )
    parser.add_argument(
        "--git-branch",
        nargs="?",
        const="",
        default=None,
        help="Optional isolated git branch to initialize inside the workspace (defaults to sprint/<slug>).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow provisioning into an existing project directory.",
    )
    args = parser.parse_args(argv)

    try:
        target = provision_workspace(
            root=repo_root(),
            slug=args.slug,
            base_dir=args.base_dir,
            article_type=args.article_type,
            discipline=args.discipline,
            git_branch=args.git_branch,
            force=args.force,
        )
    except FileExistsError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"OK: provisioned workspace at {target.as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
