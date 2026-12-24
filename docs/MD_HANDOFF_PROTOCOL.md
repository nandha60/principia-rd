# Markdown Handoff Protocol (`principia-rd`)

## Purpose
Keep human-facing reasoning legible and author-controlled using stage-named `.md` handoff documents, while converting cleanly into deterministic JSON/CSV envelopes for `Nano` verification gates.

## 1. Stage-Prefixed `.md` Naming & YAML Frontmatter
Every stage handoff brief MUST use one of the ten canonical stage tokens, optionally preceded by a numeric ordering prefix (`(?:\d+[_-])?`) and followed by a `-` or `_` delimiter and slug (e.g., `evidence-brief-0001.md` or `01_scoping-map_init.md`):
- `scoping-map[-_]<slug>.md`: High-level concept landscape, gap candidates, and bounded retrieval scope before bulk acquisition.
- `evidence-brief[-_]<slug>.md`: Synthesized `T1`–`T4` findings, exact quotes, and explicit evidence gaps.
- `problem-options[-_]<slug>.md`: Candidate research problem combinations (single, paired, or composite bottlenecks) prepared for author selection.
- `citation-audit[-_]<slug>.md`: Dedicated citation/DOI/quote verification notes produced by a narrow citation sub-agent.
- `critical-audit[-_]<slug>.md`: Structured critical/narrative appraisal matrix capturing strengths, limitations, and counter-evidence.
- `interpretation-memo[-_]<slug>.md`: Bounded analytical interpretation notes produced by a narrow interpretation sub-agent without rewriting author prose.
- `trust-cards[-_]<slug>.md`: Deterministic Trust Cards and Claim Radar tallies generated from `T1`–`T3` evidence (`build_trust_cards.py`).
- `critique-diff[-_]<slug>.md`: Read-only dual-model (`Model A` vs. `Model B`) adversarial critique diff matrix (`cross-pillar-critique.md`).
- `preflight-report[-_]<slug>.md`: Publisher preflight gate summary covering limits, headings, image alt-text, and retracted-key checks (`preflight_check.py`).
- `rebuttal-delta[-_]<slug>.md`: Targeted revision-delta responses tied to Adversarial Review Board blockers.

### Required YAML Frontmatter
```yaml
---
run_id: "run-20261223-0001"
stage: "scoping-map | evidence-brief | problem-options | citation-audit | critical-audit | interpretation-memo | trust-cards | critique-diff | preflight-report | rebuttal-delta"
provenance_floor: "T4"
author_selected_scope: "pending | <locked-scope-id>"
---
```

## 2. Author-First Brainstorming Rule
Before locking any study scope, research question, or manuscript outline:
1. **Surface evidence gaps & options first**: `Sub` specialists generate `evidence-brief-<slug>.md` and `problem-options-<slug>.md` enumerating candidate problem formulations across **single**, **paired**, and **composite** combinations of observed bottlenecks.
2. **Author selects scope**: The human author sets `author_selected_scope` before downstream drafting begins; agents never silently choose a framing on the author's behalf.
3. **Narrow sub-agent separation**: Assign separate, narrow `Sub` agents to **citation verification** (`citation-audit-*.md`) vs. **interpretation** (`interpretation-memo-*.md`) so reference checking and scientific interpretation never bleed together or erase the author's voice.

## 3. Converting To / From JSON & CSV for `Nano` Gates
- **Markdown -> JSON/CSV (before `Nano` gates)**: Extract structured candidate records (DOIs, quotes, numeric tables, handoff envelopes) into JSON/CSV (`schemas/nano-handoff.schema.json`, `verify_sources.py`, `verify_quotes.py`, `audit_ledger_and_tables.py`). Never ask a `Nano` verifier to parse free-form prose for pass/fail gates.
- **Direct local script-to-script piping (lean mode)**: Local deterministic scripts pass unified JSON directly (for example, `fetch_open_metadata.py --out-json harvested.json` directly into `litmap_gap_analyzer.py --input harvested.json` or `screen_corpus_funnel.py --input harvested.json` via the top-level `"records"` array) without requiring manual `nano-handoff` JSON wrapper ceremony between adjacent local scripts. Reserve explicit `nano-handoff.schema.json` envelopes for cross-agent, cross-platform, or human-gated stage checkpoints.
- **JSON/CSV -> Markdown (after `Nano` gates)**: Summarize verified `PASS`/`FAIL` verdicts, blocker lists, and grounded quotes back into the next stage-prefixed `.md` memo for human review.

