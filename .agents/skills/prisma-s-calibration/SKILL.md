---
name: prisma-s-calibration
description: Guides PRISMA-S Boolean and semantic search handoffs, author-first single/paired/composite problem-option brainstorming via stage-named .md briefs, 10-paper calibration before full screening, and deterministic quote grounding via scripts/verify_quotes.py. Do NOT use this skill for raw PDF magic-byte checks, table-vs-prose numeric audits, or final manuscript compilation.
---

# `prisma-s-calibration` — PRISMA-S Search, Calibration & Quote Grounding

## Purpose
Standardize literature search handoffs (`PRISMA-S`), preserve author control over problem framing before screening, calibrate inclusion/exclusion criteria on 10 pilot papers, and deterministically verify that every quoted passage exists verbatim (or normalized) in the local corpus.

## 1. Boolean + Semantic Search Handoffs
- Record exact Boolean query strings, database/platform (`OpenAlex`, `PubMed`, `Europe PMC`, `Scopus`, `Consensus`), date bounds, and deduplication counts in `evidence-brief-<slug>.md` (`docs/MD_HANDOFF_PROTOCOL.md`).
- Separate semantic search hits (`T3`/`T4` candidates) from exact Boolean hits until screened and verified.

## 2. Author-First Problem-Option Brainstorming
Before locking screening eligibility:
1. Write `evidence-brief-<slug>.md` summarizing initial corpus gaps and discordant themes.
2. Write `problem-options-<slug>.md` presenting candidate bottlenecks as:
   - **Single** problem options
   - **Paired** problem combinations
   - **Composite** multi-factor bottlenecks
3. Wait for the human author to lock `author_selected_scope` in YAML frontmatter before running full-corpus screening.

## 3. 10-Paper Pilot Calibration
Before full screening:
1. Sample **10 representative papers** spanning clear includes, borderline cases, and clear excludes.
2. Have `Sub` screeners apply the eligibility rubric independently and log disagreements in `citation-audit-<slug>.md`.
3. Refine boundary rules with the author until agreement is established, then unlock full screening.

## 4. Quote Grounding Gate (`scripts/verify_quotes.py`)
Verify every candidate quote against local corpus passages before inclusion in `evidence-brief-*.md` or `synthesis/evidence_ledger.jsonl`:

```bash
python3 .agents/skills/prisma-s-calibration/scripts/verify_quotes.py \
  --corpus tests/fixtures/quote_corpus.json \
  --claims tests/fixtures/quote_claims_invalid.json
```
Exits `1` if any quote is ungrounded.

## 5. Living-Review Snowball Delta (`scripts/snowball_delta.py`)
Deduplicate forward/backward citation graph candidates against locked local ledger DOIs/IDs with optional `--since YYYY-MM-DD` cutoff:

```bash
python3 .agents/skills/prisma-s-calibration/scripts/snowball_delta.py \
  --graph tests/fixtures/snowball_graph_valid.json \
  --ledger tests/fixtures/snowball_ledger.jsonl \
  --since 2025-01-01
```
Exits `0` with compact JSON buckets (`novel_candidates`, `already_screened`, `pre_cutoff`), or `1` on malformed input/missing fields.

## 6. Screening Funnel (`scripts/screen_corpus_funnel.py`) & Extraction Matrix Gate (`scripts/audit_extraction_matrix.py`)
Run context-adaptive TF-IDF+BM25 triage (`exhaustive_prisma` / `broad_mapping_prisma` / `purposive_snowball` / `targeted_comparator` / `targeted_benchmark`) emitting `discovery/04_screening_triage.json` and exact PRISMA conservation counts:

```bash
python3 .agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py \
  --input discovery/02_corpus_unified.jsonl --article-type systematic-review \
  --out-funnel discovery/04_screening_triage.json --out-prisma discovery/prisma_counts.json
```

Audit screening records and Compare Table / Study Snapshot JSON (`synthesis/extraction_matrix.json`), enforcing coded exclusions, `T1`–`T3` quote-bound cells, zero `T4`/`T5` rows, and optional `--identified-count` / `--duplicates-removed` PRISMA conservation (`exit 1` on any violation):

```bash
python3 .agents/skills/prisma-s-calibration/scripts/audit_extraction_matrix.py \
  --input tests/fixtures/extraction_matrix_valid.json
```

## 7. Scoping-vs-Retrieval Boundary (`schemas/protocol-spec.schema.json`)
Lock `article_type`, `reporting_guideline`, `access_mode`, `max_candidates`, `since_date`, and `require_fulltext_for_synthesis` before bulk retrieval. Emit `scoping-map-<slug>.md` (and `critical-audit-<slug>.md` for critical reviews) before calling `fetch_open_metadata.py`.
