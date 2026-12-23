---
name: discipline-lens-adapter
description: Adapts Principia R&D methodological standards, reporting checklists, and unit/statistical conventions across life/medical, physical/engineering, materials/chemical, social/behavioral, computational/AI, and interdisciplinary bridging profiles using references/discipline-profiles.yaml. Do NOT use this skill for workspace initialization, session checkpointing, or compliance PII/PHI screening.
---

# `discipline-lens-adapter` — Domain Methodology & Bridging Adapter

## Purpose
Align `Sub` and `Nano` verification criteria, reporting standards, and statistical/unit conventions with the active project's scientific discipline without altering kernel invariants (`AGENTS.md`).

## 1. Profile Selection
Read `references/discipline-profiles.yaml` and select the primary profile matching `manifest.yaml` (`project.domain`):
- `life-medical`
- `physical-engineering`
- `materials-chemical`
- `social-behavioral`
- `computational-ai`
- `interdisciplinary-bridging`

## 2. Applying the Discipline Lens
When executing `Sub` analyses or `Nano` checks under the selected profile:
1. **Reporting checklist**: Enforce the profile's standard reporting framework (e.g., CONSORT/STROBE/ARRIVE for `life-medical`, SI/uncertainty budgets for `physical-engineering`, IUPAC/characterization completeness for `materials-chemical`, pre-registration/power/effect sizes for `social-behavioral`, seed/hardware/ablation/leakage checks for `computational-ai`).
2. **Evidence weighting**: Map study designs to `epistemic-perspective-engine` weights without relaxing `T1`–`T4` provenance rules.
3. **Unit & terminology normalization**: Enforce explicit units and standard nomenclature in `evidence/ledger.json` claims.

## 3. Interdisciplinary Bridging
When a project spans two or more domains, activate `interdisciplinary-bridging`:
- Maintain an explicit **cross-domain translation table** mapping terms, units, and causal assumptions between source and target disciplines.
- Flag incompatible scale assumptions (e.g., *in vitro* concentration vs. *in vivo* pharmacokinetics, or simulation wall-clock vs. asymptotic complexity) as `Nano` verification checks before synthesis.

## 4. Article-Type Protocols (`references/article-type-protocols.yaml`)
Match `schemas/protocol-spec.schema.json` (`article_type` and `reporting_guideline`) to `references/article-type-protocols.yaml`:
- **Critical / Narrative Reviews**: `NARRATIVE-SANRA` checklists, taxonomy/gap visuals, and `scoping-map` / `critical-audit` handoffs.
- **Systematic Reviews**: `PRISMA-2020` flow, risk-of-bias, and `T1`–`T3` pooling boundaries.
- **Original Research / RCTs**: 30-item `CONSORT-2025` (Open Science items 2–5b, PPI item 8, harms-by-group, absolute + relative binary effects, and AI-use disclosure); explicitly reject legacy `CONSORT-2010` numbering.
