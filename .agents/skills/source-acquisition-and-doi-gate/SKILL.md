---
name: source-acquisition-and-doi-gate
description: Normalizes DOIs, blocks duplicate entries, verifies %PDF-/<?xml magic bytes to catch HTTP 200 HTML paywall traps, queues missing paywalled PDFs to requests/author_pdf_queue.csv, and stamps T2_FULLTEXT_LOCAL vs T4_DOI_ABSTRACT_PUBLIC candidates. Do NOT use this skill for initial workspace setup, hypothesis probability weighting, or final Mendeley/Zotero formatting.
---

# `source-acquisition-and-doi-gate` — Deterministic Source & DOI Gate

## Purpose
Prevent silent literature corruption before synthesis by enforcing deterministic DOI deduplication, file magic-byte verification, and honest provenance tiering (`T2_FULLTEXT_LOCAL` vs `T4_DOI_ABSTRACT_PUBLIC`).

## 1. Verification Workflow (`scripts/verify_sources.py`)
Run the bundled `Nano` verifier on any candidate source manifest (`.jsonl`):

```bash
python3 .agents/skills/source-acquisition-and-doi-gate/scripts/verify_sources.py \
  --input tests/fixtures/sample_sources.jsonl \
  --output-csv requests/author_pdf_queue.csv
```

### Enforced Gates
1. **DOI Normalization & Deduplication**:
   - Strips whitespace, removes `https://doi.org/` / `http://dx.doi.org/` / `doi:` prefixes, and lowercases every DOI.
   - Flags duplicate normalized DOIs and exits non-zero.
2. **Magic-Byte Fulltext Verification**:
   - Any record claiming a local full-text file (`local_path`) must exist and start with `%PDF-` or `<?xml` (ignoring optional UTF-8 BOM/leading whitespace for XML).
   - Files disguised as PDF/XML (such as HTTP 200 HTML login/paywall pages) are rejected as corrupt with a non-zero exit code.
3. **Paywall Queue & Provenance Stamping**:
   - Verified local PDF/XML records are stamped `T2_FULLTEXT_LOCAL`.
   - Paywalled or abstract-only records without a verified local file are stamped `T4_DOI_ABSTRACT_PUBLIC` and written to `requests/author_pdf_queue.csv` for author/institutional PDF acquisition.
   - Never promote `T4_DOI_ABSTRACT_PUBLIC` to `T2` until full text is acquired and verified.
4. **Retraction & Editorial-Notice Gate**:
   - Checks `retracted`, `withdrawn`, and `expression_of_concern` metadata flags (boolean or `editorial_status` / `retraction_status` / `editorial_notice` / `status`).
   - Blocks `retracted` / `withdrawn` DOIs from active `T1`–`T3` synthesis (`RETRACTED_BLOCKED` / `WITHDRAWN_BLOCKED`, exit `1`) and excludes them from `requests/author_pdf_queue.csv`.
   - Emits a stderr warning for `expression_of_concern` notices for human review.

## 2. Bounded Open-Metadata Resolution (`scripts/fetch_open_metadata.py`)
Supports offline fixture mode (`--input-records`) and polite-pool OpenAlex/Europe PMC/Unpaywall resolution (`--live --query ... --mailto ...`):
- Enforces `--max-candidates` cap and deduplicates DOIs before Unpaywall lookup.
- Strictly blocks deprecated Unpaywall `/v2/search` endpoints (exit `1`).
- Flags OpenAlex author overmerging when `observed_orcids > 1`.
- Prioritizes XML-first full text (`T2_XML_CANDIDATE`), routes paywalled items to `requests/author_pdf_queue.csv`, and quarantines `T4_ABSTRACT_ONLY` records.

```bash
python3 .agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py \
  --input-records tests/fixtures/open_metadata_records.json \
  --max-candidates 10 \
  --queue-csv requests/author_pdf_queue.csv
```
