---
name: grounded-humanizer-and-linter
description: Enforces plain, evidence-grounded scientific English, anti-slop prose hygiene, first-use acronym expansion, and figure/table/section cross-reference verification via lint_manuscript.py. Do NOT use this skill for literature export ingestion, contradiction clustering, or final publisher layout compilation.
---

# `grounded-humanizer-and-linter` — Prose Hygiene & Cross-Reference Linter

## Purpose
Keep scientific manuscripts crisp, verifiable, and free of AI-slop filler, undefined acronyms, and broken cross-references.

## 1. Grounded Scientific Style Rules
- **Plain, evidence-grounded English**: State observed values, sample sizes, units, and uncertainty directly; replace vague superlatives with measurements.
- **Anti-slop gate**: Remove filler phrases (`delve into`, `tapestry`, `underscores the importance`, `paves the way`, `testament to`, `in the realm of`, `pivotal`).
- **First-use acronym hygiene**: Expand every non-standard uppercase acronym on first use (`Full Name (ACRONYM)` or `ACRONYM (Full Name)`). Standard SI units and Pandoc citekeys (`[@authorYYYYkeyword]`) are exempt.
- **Cross-reference integrity**: Every `Fig. X`, `Table Y`, or `Section Z` reference must resolve to a declared target.

## 2. Deterministic Linter (`scripts/lint_manuscript.py`)
```bash
python3 .agents/skills/grounded-humanizer-and-linter/scripts/lint_manuscript.py \
  --input tests/fixtures/sample_manuscript.md \
  --targets Fig.1,Table.1
```
Exits with code `1` if any orphan `Fig.`/`Table`/`Section` cross-reference is found.

## 3. Citation-Slot Lock (`scripts/verify_cite_slots.py`)
Cross-check every Pandoc/Quarto citation slot (`[@citekey]` or `[@key1; @key2]`) in a draft/outline against the local ledger JSON/JSONL:

```bash
python3 .agents/skills/grounded-humanizer-and-linter/scripts/verify_cite_slots.py \
  --input tests/fixtures/cite_slots_valid.md \
  --ledger tests/fixtures/cite_slots_ledger.jsonl
```
Exits `1` if any citekey is missing, maps to a `T4`/`T5` abstract-only/unverified record, or maps to a `retracted`/`withdrawn` record.

## 4. Non-Overwriting Writing Coach (`references/coaching-rubric.md`)
Follow `references/coaching-rubric.md` when reviewing author drafts: propose structured `Before`/`After` diffs, option matrices, and missing-evidence questions without silently rewriting the author's thesis or voice.
