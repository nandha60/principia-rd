---
name: epistemic-perspective-engine
description: Evaluates competing hypotheses (H1-H4 and H0 baseline) using evidence-tier (T1-T4) and study-design-weighted probability bands, Value-of-Information (VoI) ranking, and writes synthesis/perspective_matrix.json. Do NOT use this skill for initial workspace setup, routine ticket routing, or final manuscript formatting.
---

# `epistemic-perspective-engine` — Competing Perspectives & VoI Synthesis

## Purpose
Prevent premature consensus and single-hypothesis tunnel vision by maintaining an explicit, evidence-weighted competing-hypothesis matrix (`synthesis/perspective_matrix.json`).

## 1. Competing Hypothesis Frame (`H0` + `H1`–`H4`)
For any non-trivial scientific or R&D question, `Main` (or a `Sub` synthesis worker) must maintain:
- **`H0` (Null / Baseline / Artifact)**: The observed effect is measurement noise, confounding, pipeline bug, or baseline expectation.
- **`H1`–`H4` (Competing Explanatory / Mechanistic Hypotheses)**: Up to four mutually distinguishable mechanistic or architectural hypotheses.

## 2. Evidence-Tier & Design-Weighted Probability Bands
Assign each hypothesis an explicit **probability band** (`[p_low, p_high]`, `0.0 <= p_low <= p_high <= 1.0`) rather than a false point estimate. Weight supporting and falsifying evidence by both provenance tier (`T1`–`T4`; `T5` prohibited) and study design quality:
- **High weight**: `T1` reproduced in-repo experiments/ablation/simulations; `T2` randomized controlled trials, ISO/NIST standards, or replicated primary benchmarks.
- **Medium weight**: `T2` observational/mechanistic studies; `T3` preprints or internal engineering notes with reproducible code.
- **Low weight (provisional)**: `T4` unreviewed external reports (never sufficient alone to push `p_low > 0.50`).

When `T1` or `T2` evidence falsifies a hypothesis, update its `status` to `falsified` via ACE delta semantics in `evidence/ledger.json` and narrow its band accordingly.

## 3. Value-of-Information (VoI) Ranking
Rank candidate next experiments, literature queries, or `Nano` checks by expected **Value of Information (VoI)**:
- Favor tests that **discriminate** sharply between the leading `H1`–`H4` candidates and `H0` (high diagnostic likelihood ratio) at low cost/time.
- Record `voi_rank` (`1` = highest priority), `discriminates_between`, and `estimated_cost` for each proposed next action.

## 4. Output Contract: `synthesis/perspective_matrix.json`
Write and update `synthesis/perspective_matrix.json` with:
```json
{
  "schema_version": "0.1.0",
  "question": "Concise research question",
  "updated_at": "2026-01-01T00:00:00Z",
  "hypotheses": [
    {
      "id": "H0",
      "statement": "Baseline / null / artifact explanation",
      "probability_band": [0.15, 0.35],
      "supporting_evidence": ["ev-0001"],
      "falsifying_evidence": [],
      "status": "active"
    }
  ],
  "voi_queue": [
    {
      "voi_rank": 1,
      "action": "Bounded discriminating test or query",
      "discriminates_between": ["H0", "H1"],
      "target_tier": "T1",
      "estimated_cost": "low"
    }
  ]
}
```

## 5. Litmaps-Style Gap Analyzer & Idea Simulator (`scripts/litmap_gap_analyzer.py`)
Bridges Stage 1 scoping (`01_scoping-map_*.md`) and `fetch_open_metadata.py` outputs into Author-Choice Idea Selection before locking `protocol_spec.json` (`selected_idea_id`, `author_approved: true`):
- Excludes retracted records from active gap scoring and audits OA vs. paywalled shortages.
- Computes seed/hub papers, concept co-occurrence structural holes, temporal momentum, and 3–5 ranked research ideas with recommended/alternative article types.

```bash
python3 .agents/skills/epistemic-perspective-engine/scripts/litmap_gap_analyzer.py \
  --input tests/fixtures/litmap_corpus_valid.json \
  --seed-idea "botanical nanoemulsion stability" \
  --out-json synthesis/gap_map.json \
  --out-md handoffs/02_problem-options_sim.md
```
Exits `1` on empty/malformed input or zero non-retracted records.
