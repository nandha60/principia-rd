---
name: workspace-provisioner
description: Dynamically provisions isolated, gitignored single-paper or multi-collaborator sprint workspaces under workspace/<project_slug>/ using scripts/init_workspace.py without polluting the public principia-rd repository. Do NOT use this skill for running literature analyses, linting manuscripts, or modifying locked data/raw/ files.
---

# `workspace-provisioner` — On-Demand Isolated Workspace Provisioning

## Purpose
Keep the public `principia-rd` kernel repository completely free of user-specific projects, raw datasets, and active manuscripts by provisioning every study or sprint into an isolated, gitignored workspace (`workspace/<project_slug>/`).

## 1. When to Invoke
Run `scripts/init_workspace.py` whenever starting:
- A **single-paper workspace** (after completing the 5-question intake in `setup-principia`).
- A **multi-collaborator sprint workspace** (optionally with `--git-branch` for isolated branch tracking inside the workspace).

Never create `projects/` or commit study data inside `main` of `principia-rd`.

## 2. Provisioning Command (`scripts/init_workspace.py`)
```bash
python3 scripts/init_workspace.py \
  --slug climate-catalyst-sr \
  --base-dir workspace \
  --article-type systematic-review \
  --discipline materials-chemical
```

Optional flags:
- `--git-branch [branch_name]`: Initialize an isolated git repository inside `<base-dir>/<project_slug>/` on `branch_name` (defaults to `sprint/<slug>` when omitted).
- `--force`: Allow overwriting an existing workspace directory (default behavior exits `1` on collision).

## 3. Provisioned Layout
`scripts/init_workspace.py` clones `schemas/manifest.template.yaml` and `schemas/connectors.template.yaml` with `project_id`, `article_type`, and `discipline` populated, and scaffolds:
- `data/raw/.gitkeep` (immutable once raw data is placed)
- `data/extracted/`
- `data/analyzed/`
- `memory/semantic/evidence-ledger.jsonl`
- `memory/working/ACTIVE_RESUME.md`
- `state/handoff_queue.jsonl`
- `requests/author_pdf_queue.csv`
- `manuscript/sections/`
- `figures/`
- `reviews/`
- `dist/`
