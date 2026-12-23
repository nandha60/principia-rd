---
name: contradiction-and-reconciler
description: Clusters discordant claims by outcome and moderator into contradiction_clusters, separates T1-T3 evidence from T4/T5 records, normalizes read_depth casing, and verifies numeric parity between tables and prose. Do NOT use this skill for initial DOI acquisition, raw PDF magic-byte checks, or workspace onboarding.
---

# `contradiction-and-reconciler` — Contradiction Clustering & Numeric Parity Audit

## Purpose
Detect discordant findings across `T1`–`T3` evidence, isolate `T4`/`T5` records from quantitative pooling, and enforce exact numeric parity between tables and prose before manuscript sign-off.

## 1. Audit Workflow (`scripts/audit_ledger_and_tables.py`)
Run the deterministic `Nano` auditor on an evidence/table bundle:

```bash
python3 .agents/skills/contradiction-and-reconciler/scripts/audit_ledger_and_tables.py \
  --input tests/fixtures/audit_input.json
```

### Enforced Checks
1. **`read_depth` Normalization**:
   - Normalizes legacy or `ingest_exports.py` `read_depth` values (`licensed_fulltext_extract`, `targeted_extract`, `abstract_only`, etc.) into canonical `FULL_TEXT`, `TARGETED_PASSAGES`, and `ABSTRACT_ONLY` with a warning on `stderr`.
2. **Contradiction Clustering (`contradiction_clusters`)**:
   - Groups `T1`–`T3` claims by `(outcome, moderator)`.
   - Excludes `T4`/`T5` records from pooling and records them separately in `excluded_t4_t5`.
   - Flags any `(outcome, moderator)` group containing discordant effect directions (e.g., `positive` vs `negative`, `increase` vs `decrease`, `significant` vs `null`).
3. **Table-vs-Prose Numeric Parity**:
   - Compares `tables_and_prose.table_values` against `tables_and_prose.prose_values` (and optional `canonical_values`), exiting with code `1` on any mismatch.
