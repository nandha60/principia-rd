# Cross-Pillar Dual-Model Critique Protocol & Journal-Fit Rubric

## Purpose
Run two independent, strictly read-only model reviews (`Model A` vs. `Model B`) from different model pillars (e.g., Gemini, Codex/OpenAI, Claude) before promoting a deliverable to final compilation.

## 1. Strictly Read-Only Constraint
- Both `Model A` and `Model B` operate with **zero write, edit, or mutating shell tools**.
- Reviewers inspect identical snapshots of `manuscript/manuscript.qmd`, `synthesis/evidence_ledger.jsonl`, `synthesis/claims_trust_cards.json`, and `reviews/`.
- Neither model edits the manuscript; all fixes flow through `Main`/`Sub` after triage.

## 2. Dual-Model Diff Protocol (8 Axes)
Evaluate each of the 8 axes (`0.0–10.0` scale) independently, then merge into a diff matrix:

| Axis | Model A | Model B | Delta (`\|A-B\|`) | Classification |
| --- | ---: | ---: | ---: | --- |
| Novelty | — | — | — | `consensus` / `single-model` |
| Problem/Bottleneck Urgency | — | — | — | `consensus` / `single-model` |
| Methodological Rigor | — | — | — | `consensus` / `single-model` |
| Evidence-Tier Integrity | — | — | — | `consensus` / `single-model` |
| Quantitative/Statistical Parity | — | — | — | `consensus` / `single-model` |
| Visual/Schematic Compliance | — | — | — | `consensus` / `single-model` |
| Grounded Prose/Voice | — | — | — | `consensus` / `single-model` |
| Reporting & AI-Disclosure Readiness | — | — | — | `consensus` / `single-model` |

### Triage Rules
- **Consensus Defect**: Flagged by **both** `Model A` and `Model B` -> mandatory `open_blocker` requiring an evidence-backed revision delta before `score_review_gate.py` can pass.
- **Single-Model Flag**: Flagged by **one** model only -> log for human/`Main` verification; accept only if anchored to a verifiable ledger, quote, or rule violation.
- **Score Divergence (`|A - B| >= 1.5`)**: Audit the underlying `T1`–`T3` evidence directly before averaging scores.

## 3. Journal-Fit Scope Matcher Rubric (No Ghostwriting)
Assess target venue fit strictly diagnostically — **never rewrite or ghostwrite author text**:

| Fit Criterion | `high` | `partial` | `mismatch` |
| --- | --- | --- | --- |
| Scope & Audience | Matches venue aims directly | Adjacent; needs explicit framing note | Outside venue mandate |
| Contribution Type | Matches article type (e.g., SR, brief, full paper) | Requires format trim or expansion | Wrong genre |
| Length & Asset Limits | Passes `preflight_check.py` caps | Minor overrun (`<=10%`) | Major overrun (`>10%`) |
| Reporting & Disclosure | Full discipline checklist + AI disclosure present | Minor section missing | Missing mandatory compliance |

Output only structured fit ratings, axis deltas, and gap pointers — leave thesis and wording decisions to the human author.
