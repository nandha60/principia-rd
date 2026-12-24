---
name: external-tool-ingestor
description: Normalizes and merges literature exports from Tier A open sources (OpenAlex, Unpaywall, PubMed, Europe PMC) and Tier B institutional tools (Scopus/WoS, Elsevier LeapSpace, Consensus MCP, Elicit), assigning strict provenance tiers and blocking unstated full-text methodology fields on T4 abstract-only records. Do NOT use this skill for raw local PDF magic-byte checks or hypothesis probability weighting.
---

# `external-tool-ingestor` — Tier A/B Literature Export Normalizer

## Purpose
Merge heterogeneous exports from open and institutional literature tools into a single provenance-tagged schema without allowing abstract-only records (`T4_DOI_ABSTRACT_PUBLIC`) to smuggle unverified full-text methodology claims.

## 1. Supported Sources
- **Tier A (Open Sources)**: `OpenAlex`, `Unpaywall`, `PubMed`, `Europe PMC`
- **Tier B (Institutional / Licensed Tools)**: `Scopus` / `WoS` (CSV/RIS), `Elsevier LeapSpace` (Compare Tables / Trust Cards), `Consensus` (MCP JSON), `Elicit` (CSV)

## 2. Provenance Tier Assignment
Every normalized record MUST include `extraction_tool`, `read_depth`, and `provenance_tier`:
- **`T2_FULLTEXT_LOCAL`**: Local full-text file verified in-repo.
- **`T3_LICENSED_FULLTEXT_EXTRACT`**: Licensed/institutional full-text or targeted extract (e.g., LeapSpace Compare Tables/Trust Cards, Consensus MCP targeted extract, Elicit full-text extract).
- **`T4_DOI_ABSTRACT_PUBLIC`**: Public DOI/abstract/metadata-only record without verified full-text access.

## 3. Hard Schema Block for `T4_DOI_ABSTRACT_PUBLIC`
Records stamped `T4_DOI_ABSTRACT_PUBLIC` are **strictly prohibited** from populating full-text methodology fields:
- `methodology`
- `fulltext_methods`
- `experimental_protocol`
- `sample_size`
- `control_group`
- `statistical_method`
- `dosage_regimen`

`scripts/ingest_exports.py` automatically strips any populated methodology fields from `T4_DOI_ABSTRACT_PUBLIC` records and logs the blocked fields.

## 4. Usage
```bash
python3 .agents/skills/external-tool-ingestor/scripts/ingest_exports.py \
  --input tests/fixtures/mixed_exports.json \
  --output discovery/02_corpus_unified.jsonl
```
