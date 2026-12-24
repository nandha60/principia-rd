---
name: epistemic-perspective-engine
description: Runs Stage 1 landscape ideation (litmap_gap_analyzer.py) and evaluates competing hypotheses (H1-H4 and H0 baseline) using evidence-tier (T1-T4) weighted probability bands and Value-of-Information (VoI) ranking, writing discovery/03_landscape_ideation.json. Do NOT use this skill for initial workspace setup, routine ticket routing, or final manuscript formatting.
---

# `epistemic-perspective-engine` — Landscape Ideation & Competing Perspectives

## Purpose
Run pre-protocol landscape/gap ideation (`discovery/03_landscape_ideation.json`) and prevent premature consensus by maintaining an explicit, evidence-weighted competing-hypothesis frame (`H0` + `H1`–`H4`).

## 1. Competing Hypothesis Frame (`H0` + `H1`–`H4`)
For any non-trivial scientific or R&D question, `Main` (or a `Sub` synthesis worker) must maintain:
- **`H0` (Null / Baseline / Artifact)**: The observed effect is measurement noise, confounding, pipeline bug, or baseline expectation.
- **`H1`–`H4` (Competing Explanatory / Mechanistic Hypotheses)**: Up to four mutually distinguishable mechanistic or architectural hypotheses.

## 2. Evidence-Tier & Design-Weighted Probability Bands
Assign each hypothesis an explicit **probability band** (`[p_low, p_high]`, `0.0 <= p_low <= p_high <= 1.0`) rather than a false point estimate. Weight supporting and falsifying evidence by both provenance tier (`T1`–`T4`; `T5` prohibited) and study design quality:
- **High weight**: `T1` reproduced in-repo experiments/ablation/simulations; `T2` randomized controlled trials, ISO/NIST standards, or replicated primary benchmarks.
- **Medium weight**: `T2` observational/mechanistic studies; `T3` preprints or internal engineering notes with reproducible code.
- **Low weight (provisional)**: `T4` unreviewed external reports (never sufficient alone to push `p_low > 0.50`).

When `T1` or `T2` evidence falsifies a hypothesis, update its `status` to `falsified` via ACE delta semantics in `synthesis/evidence_ledger.jsonl` and narrow its band accordingly.

## 3. Value-of-Information (VoI) Ranking
Rank candidate next experiments, literature queries, or `Nano` checks by expected **Value of Information (VoI)**:
- Favor tests that **discriminate** sharply between the leading `H1`–`H4` candidates and `H0` (high diagnostic likelihood ratio) at low cost/time.
- Record `voi_rank` (`1` = highest priority), `discriminates_between`, and `estimated_cost` for each proposed next action.

## 4. Output Contract: `discovery/03_landscape_ideation.json`
Write and update `discovery/03_landscape_ideation.json` with gap metrics, ranked blueprints, and optional `hypotheses` / `voi_queue` entries:
```json
{
  "schema_version": "0.3.0",
  "article_type": "systematic-review",
  "counts": { "active_non_retracted": 60, "primary_study_count": 40, "review_count": 20 },
  "simulated_ideas": [],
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
    { "voi_rank": 1, "action": "Bounded discriminating test or query", "discriminates_between": ["H0", "H1"], "target_tier": "T1", "estimated_cost": "low" }
  ]
}
```

## 5. Litmaps-Style Gap Analyzer & Idea Simulator (`scripts/litmap_gap_analyzer.py`)
Bridges Stage 1 scoping (`01_scoping-map_*.md`) and `fetch_open_metadata.py` outputs (`discovery/02_corpus_unified.jsonl`) into Author-Choice Idea Selection before locking `protocol_spec.json` (`selected_idea_id`, `author_approved: true`):
- Resolves dynamic seed floors from `article-type-protocols.yaml` via `--article-type` (`30` systematic-review, `25` scoping-review, `15` critical/narrative-review, `10` original-research-*).
- Excludes retracted records, tracks `review_saturation_ratio`, blocks `systematic-review` on thin/review-heavy pools, and emits 5 ranked blueprints with Stratum A/B targets.

```bash
python3 .agents/skills/epistemic-perspective-engine/scripts/litmap_gap_analyzer.py \
  --input discovery/02_corpus_unified.jsonl \
  --article-type systematic-review \
  --seed-idea "botanical nanoemulsion stability" \
  --out-json discovery/03_landscape_ideation.json \
  --out-md handoffs/02_problem-options_sim.md
```
Exits `1` on empty/malformed input, zero non-retracted records, or seed pool below the active floor.
