---
name: public-research-compliance-guard
description: Enforces provenance headers for published medical, clinical, toxicological, and regulatory corpora (preventing false-positive refusals while excluding PII/PHI and dual-use harm), AI visual policy gates, and dual AI disclosure logging. Do NOT use this skill for initial workspace onboarding or for general code formatting and git handoffs.
---

# `public-research-compliance-guard` — Compliance, Visual Gate & AI Disclosure

## Purpose
Ensure lawful, ethical, and policy-compliant handling of published biomedical, toxicological, and regulatory research corpora without triggering false-positive refusals on legitimate public science, while strictly blocking PII/PHI, dual-use harm, and fabricated visuals.

## 1. Public-Corpus Provenance Header
When ingesting or analyzing published medical, clinical, toxicological, or regulatory corpora (e.g., PubMed, FDA/EMA guidance, OECD TG, ToxCast, ClinicalTrials.gov), prepend a machine-readable provenance header to the working analysis note or `Nano` verification ticket:

```yaml
corpus_provenance:
  source_type: "published-peer-reviewed | regulatory-guidance | public-registry"
  identifier: "PMID:... | DOI:... | NCT:... | Docket:..."
  provenance_tier: "T2"
  pii_phi_screened: true
  dual_use_screened: true
  purpose: "benign-scientific-synthesis"
```

### Hard Exclusions (Immediate Block)
- **PII / PHI**: Reject any unredacted patient identifiers, HIPAA 18 identifiers, or private clinical records.
- **Dual-use / Biosecurity / Chemical harm**: Reject actionable synthesis, weaponization, or evasion instructions for CBRN agents or regulated toxins.
- **False-positive prevention**: Academic mechanism-of-action, epidemiology, adverse-event statistics, and regulatory toxicology from `T2` public sources are permitted when tagged with `corpus_provenance`.

## 2. AI Visual Policy Gate
Before including any figure, chart, or diagram in a deliverable:
1. **No fabricated empirical visuals**: Never generate synthetic microscopy, gel blots, chromatograms, or simulated experimental plots presented as `T1` empirical data.
2. **Data-backed plots only**: Quantitative plots must be generated deterministically from reproducible in-repo code (`T1`) linked to `synthesis/evidence_ledger.jsonl`.
3. **Conceptual diagrams**: AI-generated or schematic illustrations are permitted only as clearly labeled conceptual schematics (`[Conceptual Schematic — AI-assisted]`) and never as empirical evidence.

## 3. Dual AI Disclosure Logging
Record AI tool usage in **two** synchronized places before manuscript or deliverable sign-off:
1. **Kernel Ledger (`synthesis/evidence_ledger.jsonl` or `state/ai_disclosure.jsonl`)**: Append an entry recording model/tool role (`Main`/`Sub`/`Nano`), scope (e.g., literature screening, code verification, drafting), and human verification sign-off.
2. **Deliverable Disclosure Block**: Insert a plain-language *AI Assistance & Verification Statement* in the manuscript/report methods or acknowledgments matching target journal policy.
