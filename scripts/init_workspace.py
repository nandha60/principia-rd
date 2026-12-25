#!/usr/bin/env python3
"""On-demand isolated workspace provisioner for episteme-rd."""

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
    "data/cache",
    "data/fulltext",
    "discovery",
    "discovery/sections",
    "discovery/packets",
    "synthesis",
    "requests",
    "handoffs",
    "references",
    "manuscript/figures",
    "manuscript/tables",
    "state",
    "reviews",
    "dist",
)

DISCIPLINE_ALIASES = {
    "nanobiotechnology": "agricultural-nanobiotechnology",
    "agritech": "agricultural-nanobiotechnology",
    "biomedical": "life-medical",
    "clinical": "life-medical",
    "chemistry": "materials-chemical",
    "materials": "materials-chemical",
    "engineering": "physical-engineering",
    "physics": "physical-engineering",
    "ai": "computational-ai",
    "ml": "computational-ai",
    "social": "social-behavioral",
    "general-rd": "interdisciplinary-bridging",
}


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def get_kernel_sha(root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except OSError:
        pass
    return "unknown"


def load_known_discipline_profiles(root: Path) -> set[str]:
    profiles_path = (
        root / ".agents/skills/discipline-lens-adapter/references/discipline-profiles.yaml"
    )
    if not profiles_path.is_file():
        return set()
    known: set[str] = set()
    in_profiles = False
    for line in profiles_path.read_text(encoding="utf-8").splitlines():
        if line.strip() == "profiles:":
            in_profiles = True
            continue
        if in_profiles:
            m = re.match(r"^  ([a-z0-9-]+):\s*$", line)
            if m:
                known.add(m.group(1))
    return known


def load_known_strategies(root: Path) -> set[str]:
    strat_path = root / "schemas/workflow-strategies.yaml"
    if not strat_path.is_file():
        return {"question-matrix-curated"}
    known: set[str] = set()
    in_strategies = False
    for line in strat_path.read_text(encoding="utf-8").splitlines():
        if line.strip() == "strategies:":
            in_strategies = True
            continue
        if in_strategies:
            if line and not line.startswith(" "):
                break
            m = re.match(r"^  ([a-z0-9-]+):\s*$", line)
            if m:
                known.add(m.group(1))
    return known or {"question-matrix-curated"}


def load_known_platforms(root: Path) -> set[str]:
    plat_path = root / "schemas/platform-routing.yaml"
    if not plat_path.is_file():
        return {"hybrid-relay"}
    known: set[str] = set()
    in_platforms = False
    for line in plat_path.read_text(encoding="utf-8").splitlines():
        if line.strip() == "platforms:":
            in_platforms = True
            continue
        if in_platforms:
            if line and not line.startswith(" "):
                break
            m = re.match(r"^  ([a-z0-9-]+):\s*$", line)
            if m:
                known.add(m.group(1))
    return known or {"hybrid-relay"}


def resolve_discipline_profile(root: Path, raw_discipline: str) -> tuple[str, bool]:
    slug = raw_discipline.strip().lower()
    known = load_known_discipline_profiles(root)
    if slug in known:
        return slug, False
    mapped = DISCIPLINE_ALIASES.get(slug, "interdisciplinary-bridging")
    if known and mapped not in known:
        mapped = sorted(known)[0]
    return mapped, True


def render_manifest(
    template_text: str,
    slug: str,
    article_type: str,
    discipline: str,
    discipline_profile: str,
    created_at: str,
    kernel_sha: str,
    workflow_strategy: str = "question-matrix-curated",
    primary_platform: str = "hybrid-relay",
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
        rf'\1"{discipline_profile}"',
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
        f'  repo_commit_sha: "{kernel_sha}"\n'
        f'  workflow_strategy: "{workflow_strategy}"\n'
        f'  primary_platform: "{primary_platform}"\n'
        f'  allow_cross_app_relay: true\n'
        f'  article_type: "{article_type}"\n'
        f'  discipline_profile: "{discipline_profile}"\n'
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
    workflow_strategy: str = "question-matrix-curated",
    primary_platform: str = "hybrid-relay",
) -> Path:
    if not SLUG_RE.match(slug):
        raise ValueError(
            f"Invalid project slug {slug!r}; use lowercase alphanumeric, '.', '_', or '-'."
        )

    known_strategies = load_known_strategies(root)
    norm_strategy = workflow_strategy.strip().lower()
    if norm_strategy not in known_strategies:
        raise ValueError(
            f"Unknown workflow strategy {workflow_strategy!r}. Valid options: {sorted(known_strategies)}."
        )

    known_platforms = load_known_platforms(root)
    norm_platform = primary_platform.strip().lower()
    if norm_platform not in known_platforms:
        raise ValueError(
            f"Unknown platform profile {primary_platform!r}. Valid options: {sorted(known_platforms)}."
        )

    manifest_tpl = root / "schemas/manifest.template.yaml"
    connectors_tpl = root / "schemas/connectors.template.yaml"
    if not manifest_tpl.is_file() or not connectors_tpl.is_file():
        raise FileNotFoundError("Kernel schema templates not found under schemas/.")

    discipline_profile, aliased = resolve_discipline_profile(root, discipline)
    if aliased:
        print(
            f"NOTE: Custom discipline '{discipline}' mapped to profile '{discipline_profile}'.",
            file=sys.stderr,
        )

    resolved_base = base_dir if base_dir.is_absolute() else (root / base_dir)
    target_dir = resolved_base / slug

    if target_dir.exists() and not force:
        raise FileExistsError(
            f"Workspace already exists at '{target_dir}'. Pass --force to overwrite."
        )

    for rel_dir in SCAFFOLD_DIRS:
        (target_dir / rel_dir).mkdir(parents=True, exist_ok=True)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    repo_commit_sha = get_kernel_sha(root)
    manifest_content = render_manifest(
        manifest_tpl.read_text(encoding="utf-8"),
        slug=slug,
        article_type=article_type,
        discipline=discipline,
        discipline_profile=discipline_profile,
        created_at=now_iso,
        kernel_sha=repo_commit_sha,
        workflow_strategy=norm_strategy,
        primary_platform=norm_platform,
    )
    (target_dir / "manifest.yaml").write_text(manifest_content, encoding="utf-8")
    (target_dir / "connectors.yaml").write_text(
        connectors_tpl.read_text(encoding="utf-8"), encoding="utf-8"
    )

    (target_dir / "data/raw/.gitkeep").write_text("", encoding="utf-8")
    (target_dir / "discovery/05_adjudication_queue.csv").write_text(
        "doi,title,triage_bucket,reason_code,reviewer_a,reviewer_b,final_decision\n",
        encoding="utf-8",
    )
    (target_dir / "discovery/protocol_spec.json").write_text(
        '{\n'
        '  "schema_version": "0.1.0",\n'
        '  "status": "draft_template",\n'
        f'  "article_type": "{article_type}",\n'
        '  "selected_idea_id": "",\n'
        '  "author_approved": false,\n'
        '  "access_mode": "open_access_only",\n'
        '  "max_candidates": 100,\n'
        '  "require_fulltext_for_synthesis": true\n'
        '}\n',
        encoding="utf-8",
    )
    (target_dir / "discovery/evidence_boundary.json").write_text(
        '{\n'
        '  "schema_version": "1.0.0",\n'
        f'  "study_id": "{slug}",\n'
        '  "strict_confirmed_criteria": ["Replace with required architecture/method inclusion criteria"],\n'
        '  "adjacent_context_criteria": ["Replace with adjacent contextual comparator criteria"],\n'
        '  "opposite_question_exclusions": ["Replace with keyword-collision exclusions"],\n'
        '  "writability_verdict": "critical_narrative_ready",\n'
        '  "control_equivalence_checks": ["Replace with mandatory comparator/control checks"],\n'
        '  "notes": "status: draft_template — customize and approve at HCP 2 before Stage 3."\n'
        '}\n',
        encoding="utf-8",
    )
    (target_dir / "synthesis/evidence_ledger.jsonl").write_text("", encoding="utf-8")
    (target_dir / "synthesis/extraction_matrix.json").write_text(
        '{\n  "screening_records": [],\n  "extracted_rows": []\n}\n',
        encoding="utf-8",
    )
    (target_dir / "synthesis/claims_trust_cards.json").write_text(
        '{\n  "claims": []\n}\n',
        encoding="utf-8",
    )
    (target_dir / "requests/author_pdf_queue.csv").write_text(
        "normalized_doi,title,access,provenance_candidate,source_line\n",
        encoding="utf-8",
    )
    (target_dir / "references/library.bib").write_text(
        f"% Auto-synced bibliography for {slug} (repo_commit_sha={repo_commit_sha})\n",
        encoding="utf-8",
    )
    (target_dir / "manuscript/manuscript.qmd").write_text(
        "---\n"
        f'title: "{slug}"\n'
        'bibliography: "../references/library.bib"\n'
        "---\n\n"
        f"# {slug}\n\n"
        "## Abstract\n"
        "Draft pending Stage 2 author scope lock (`discovery/protocol_spec.json`).\n",
        encoding="utf-8",
    )
    (target_dir / "state/handoff_queue.jsonl").write_text("", encoding="utf-8")
    active_resume_text = (
        f"# ACTIVE_RESUME — {slug}\n\n"
        f"- **Project ID**: `{slug}`\n"
        f"- **Repo Commit SHA**: `{repo_commit_sha}`\n"
        f"- **Workflow Strategy**: `{norm_strategy}`\n"
        f"- **Article Type**: `{article_type}`\n"
        f"- **Discipline**: `{discipline}` (profile: `{discipline_profile}`)\n"
        f"- **Initialized (UTC)**: `{now_iso}`\n\n"
        "## Platform Relay State\n"
        f"- `primary_platform`: `{norm_platform}`\n"
        "- `allow_cross_app_relay`: `true`\n"
        "- `canonical_packet_path`: `discovery/packets/`\n"
    )
    (target_dir / "state/ACTIVE_RESUME.md").write_text(active_resume_text, encoding="utf-8")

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


VALID_ARTICLE_TYPES = (
    "critical-review",
    "narrative-review",
    "systematic-review",
    "scoping-review",
    "original-research-empirical",
    "original-research-computational",
    "original-research",
)


def main(argv: list[str] | None = None) -> int:
    root = repo_root()
    strat_choices = sorted(load_known_strategies(root))
    plat_choices = sorted(load_known_platforms(root))
    parser = argparse.ArgumentParser(
        prog="init_workspace.py",
        description="Provision an isolated Episteme R&D project workspace from kernel templates.",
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
        choices=VALID_ARTICLE_TYPES,
        default="original-research-empirical",
        help="Article or deliverable track (default: original-research-empirical).",
    )
    parser.add_argument(
        "--discipline",
        default="interdisciplinary-bridging",
        help="Discipline profile slug or alias from discipline-profiles.yaml (default: interdisciplinary-bridging).",
    )
    parser.add_argument(
        "--strategy",
        choices=strat_choices,
        default="question-matrix-curated",
        help="Author workflow strategy from schemas/workflow-strategies.yaml (default: question-matrix-curated).",
    )
    parser.add_argument(
        "--platform",
        choices=plat_choices,
        default="hybrid-relay",
        help="Primary platform profile from schemas/platform-routing.yaml (default: hybrid-relay).",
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
            root=root,
            slug=args.slug,
            base_dir=args.base_dir,
            article_type=args.article_type,
            discipline=args.discipline,
            git_branch=args.git_branch,
            force=args.force,
            workflow_strategy=args.strategy,
            primary_platform=args.platform,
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
