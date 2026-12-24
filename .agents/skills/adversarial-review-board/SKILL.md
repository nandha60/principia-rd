---
name: adversarial-review-board
description: Executes a strictly read-only cross-model Review Board evaluation across 8 scientific/R&D axes, enforcing an >=8.0/10 overall and >=7.0/10 per-axis release gate plus structured rebuttal matrix and revision-delta verification. Do NOT use this skill for editing manuscripts, ingesting literature exports, or running initial workspace setup.
---

# `adversarial-review-board` — Read-Only Release Gate & Rebuttal Protocol

## Purpose
Provide an independent, strictly read-only adversarial audit before any manuscript or R&D deliverable is promoted to production.

## 1. Strictly Read-Only Constraint
- The Review Board agent MUST run with a read-only tool profile (zero write/edit/shell-mutation tools; see `adapters/claude/cowork-and-hooks-guide.md` and `adapters/google/subagent-blueprints.json`).
- All edits and fixes are executed by `Main`/`Sub` after reviewing the Board's scorecard.

## 2. Eight Evaluation Axes (0.0–10.0 Scale)
1. **Novelty**: Originality of framing, mechanism, or empirical contribution beyond prior `T2` baseline.
2. **Problem/Bottleneck Urgency**: Clear practical or scientific need with explicit scope boundaries.
3. **Methodological Rigor**: Reproducibility, controls, ablations, uncertainty quantification, and immutability compliance.
4. **Evidence-Tier Integrity**: Strict `T1`–`T4` provenance tagging (`T5` absent), no `T4` methodology smuggling.
5. **Quantitative/Statistical Parity**: Exact numeric agreement across `synthesis/evidence_ledger.jsonl`, tables, and prose.
6. **Visual/Schematic Compliance**: Deterministic data-backed plots only; AI schematics explicitly labeled.
7. **Grounded Prose/Voice**: Plain, evidence-grounded English free of AI-slop filler and undefined acronyms.
8. **Reporting & AI-Disclosure Readiness**: Complete discipline checklist (`discipline-lens-adapter`), Pandoc citekeys, and dual AI disclosure.

## 3. Hard Release Gate (`scripts/score_review_gate.py`)
Production release is **blocked** unless ALL of the following hold:
- Weighted overall score `>= 8.0 / 10.0`
- Every one of the 8 axes scores `>= 7.0 / 10.0`
- `open_blockers == 0`
- `human_signoff_complete == true`

```bash
python3 .agents/skills/adversarial-review-board/scripts/score_review_gate.py \
  --input tests/fixtures/sample_scorecard_pass.json
```

## 4. Rebuttal Matrix & Revision-Delta Verification
For every blocker or axis `< 7.0`:
- Record a structured rebuttal row (`blocker_id`, `axis`, `reviewer_critique`, `author_response`, `evidence_delta_ref`, `verification_status: resolved | open`).
- On re-review, verify only the targeted revision delta and re-run `score_review_gate.py` until verdict is `PASS`.

## 5. Dual-Model Critique & Journal-Fit Rubric (`references/cross-pillar-critique.md`)
Follow `references/cross-pillar-critique.md` for strictly read-only `Model A` vs. `Model B` diff triage (separating consensus defects from single-model flags) and non-ghostwriting journal-fit scope matching against target venue profiles.
