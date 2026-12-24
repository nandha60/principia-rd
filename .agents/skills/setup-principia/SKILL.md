---
name: setup-principia
description: First-time 5-question project intake, initial manifest.yaml creation, and active pack/skill budget enforcement (<=2 packs, <=10 skills) for Principia R&D. Do NOT use to provision additional isolated workspace/<slug>/ folders once initialized, or for running scientific analyses, drafting manuscripts, or routing ongoing tasks.
---

# `setup-principia` — Project Intake & Workspace Provisioning

## Purpose
Initialize a Principia R&D project workspace cleanly in one pass without exposing internal kernel jargon during user intake.

## 1. Plain-Language 5-Question Intake
Ask the user these five questions in plain English (batch them into a single turn):

1. **Article type & discipline**: What kind of work are you producing (e.g., empirical lab study, computational benchmark, systematic review, engineering R&D report) and in which field?
2. **Practical bottleneck**: Where do you lose the most time or confidence right now (e.g., literature triage, data cleaning/reproducibility, statistical modeling, or manuscript assembly)?
3. **Target journal or deliverable profile**: Where will this be submitted or shared (e.g., peer-reviewed journal, preprint server, internal engineering review), and are there strict formatting or reporting guidelines?
4. **Open-Access vs. Institutional tools**: Do you want to stick strictly to open-source/open-access tools (Python, R, Pandoc, public APIs), or enable opt-in institutional/external connectors (e.g., Consensus, Google Drive)?
5. **Storage & Mendeley/Zotero handoff**: Where do your raw files live, and will you export final citations to Mendeley or Zotero at manuscript assembly (after drafting with Pandoc citekeys)?

## 2. Workspace Provisioning
Once intake answers are confirmed:
1. Copy `schemas/manifest.template.yaml` to `manifest.yaml` and populate project metadata (`id`, `title`, `principal_investigator`, `domain`, `created_at`).
2. Copy `schemas/connectors.template.yaml` to `connectors.yaml`. Keep all opt-in connectors (`consensus`, `google-drive`, `zotero`, `mendeley`) disabled (`enabled: false`) unless explicitly requested.
3. Create the canonical directory layout via `scripts/init_workspace.py` (see `docs/ARCHITECTURE.md`):
   - `data/raw/` (strictly immutable once raw inputs are placed), `data/cache/`, `data/fulltext/`
   - `discovery/` and `synthesis/evidence_ledger.jsonl` conforming to `schemas/evidence-ledger.schema.json`
   - `state/` (housing append-only `state/handoff_queue.jsonl`)
   - `references/library.bib` (housing Pandoc `.bib` exports for late binding)
   - `manuscript/manuscript.qmd` and `memory/working/ACTIVE_RESUME.md`
4. **Immutability rule**: Never modify, overwrite, or delete files under `data/raw/` or `memory/semantic/metadata-lock.yaml` (or `metadata-lock.yaml`).

## 3. Active Pack & Skill Budget Cap
To prevent context bloat and routing ambiguity:
- **Maximum active domain packs**: `<= 2`
- **Maximum total active skills**: `<= 10` (including kernel skills)
- Record the selected packs and active skills in `manifest.yaml`. If a request would exceed either cap, prompt the user to swap or deactivate an unused pack/skill before enabling a new one.

## 4. Verification
Run `python3 scripts/validate_kernel.py` after provisioning and confirm exit code `0` before handing off to `coordinator-state-bus`.
