---
name: publisher-compiler
description: Compiles grounded Pandoc manuscripts into publisher-specific formats (Elsevier, Springer Nature, Wiley, IEEE, ACS, PLOS, MDPI, PhD Thesis) using profiles/publisher_profiles.yaml and profiles/quarto_profiles.yaml while enforcing clean .docx Mendeley/Zotero late binding. Do NOT use this skill for raw source verification, contradiction auditing, or prose slop linting.
---

# `publisher-compiler` — Target Profile Compilation & Late Binding

## Purpose
Assemble publication-ready manuscripts from Pandoc-citekey drafts (`[@authorYYYYkeyword]`) according to `profiles/publisher_profiles.yaml` while preserving clean Mendeley/Zotero late binding.

## 1. Supported Publisher Profiles
Load formatting rules from `profiles/publisher_profiles.yaml`:
- `elsevier`
- `springer-nature`
- `wiley`
- `ieee`
- `acs`
- `plos`
- `mdpi`
- `phd-thesis`

## 2. Clean `.docx` Mendeley / Zotero Late-Binding Rule
1. **Drafting & verification**: Keep all citations as semantic Pandoc citekeys (`[@authorYYYYkeyword]`) backed by `references/library.bib`.
2. **Pre-compile gate**: Run `lint_manuscript.py`, `audit_ledger_and_tables.py`, and `scripts/preflight_check.py` before compiling.
3. **Clean `.docx` export**: Compile a clean `.docx` (or LaTeX) deliverable using the profile's CSL style without injecting proprietary binary field codes during automated editing.
4. **Late binding**: Perform final Mendeley Cite / Zotero field-code binding only in the final human-reviewed `.docx` assembly step.

## 3. Publisher Preflight Gate (`scripts/preflight_check.py`)
Validate `.md`/`.qmd` manuscripts against `profiles/quarto_profiles.yaml` (or `profiles/publisher_profiles.yaml`) caps (`max_words`, `max_abstract_words`, `max_references`, `max_figures`, `max_tables`), heading hierarchy, image alt-text, and retracted/withdrawn ledger keys:

```bash
python3 .agents/skills/publisher-compiler/scripts/preflight_check.py \
  --input tests/fixtures/preflight_valid.qmd \
  --profile ieee \
  --ledger tests/fixtures/cite_slots_ledger.jsonl
```
Exits `1` on any violation.
