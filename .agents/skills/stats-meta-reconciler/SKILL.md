---
name: stats-meta-reconciler
description: Reconciles statistical effect sizes, 95% confidence intervals, sample counts, and subgroup totals against canonical JSON computations, guides heterogeneity/sensitivity handoff briefs, and enforces T4/T5 quantitative pooling exclusions via check_effect_parity.py. Do NOT use this skill for raw DOI/PDF acquisition, quote substring checks, or prose slop linting.
---

# `stats-meta-reconciler` — Effect-Size Parity & Meta-Synthesis Gate

## Purpose
Prevent silent statistical drift between canonical computations (`T1`/`T2`), subgroup totals, heterogeneity summaries, and reported manuscript tables/prose.

## 1. `T1`–`T5` Quantitative Pooling Exclusions
- **Poolable tiers**: Only `T1` (reproduced in-repo), `T2` (verified peer-reviewed full text / `T2_FULLTEXT_LOCAL`), and `T3` (licensed/curated full-text extracts / `T3_LICENSED_FULLTEXT_EXTRACT`) may enter pooled effect-size or subgroup totals.
- **Excluded tiers**: `T4` (`T4_DOI_ABSTRACT_PUBLIC`) and `T5` (speculation) are **strictly excluded** from quantitative pooling; record them separately in `evidence-brief-<slug>.md` as qualitative gaps only.

## 2. Effect-Size, Heterogeneity & Sensitivity Handoff Briefs
Before locking statistical claims in `interpretation-memo-<slug>.md`:
1. Report point estimates with exact scale/units (`OR`, `RR`, `SMD`, `MD`), 95% confidence intervals (`ci_low <= effect <= ci_high`), and exact sample counts (`n`).
2. Record heterogeneity metrics (`I^2`, `tau^2`, Cochran's `Q`) and sensitivity checks (leave-one-out, risk-of-bias stratification, or `T2`-only subset) in the stage-named `.md` handoff brief.
3. Never adjust reported subgroup totals or CIs in prose without re-running the canonical script.

## 3. Deterministic Parity Gate (`scripts/check_effect_parity.py`)
```bash
python3 .agents/skills/stats-meta-reconciler/scripts/check_effect_parity.py \
  --input tests/fixtures/stats_parity_valid.json
```
Exits `1` on any sample-count, subgroup-sum, confidence-interval, effect-size mismatch, or `T4`/`T5` pooling violation.
