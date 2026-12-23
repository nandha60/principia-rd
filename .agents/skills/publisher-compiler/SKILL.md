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
2. **Pre-compile gate**: Run `lint_manuscript.py` and `audit_ledger_and_tables.py` before compiling.
3. **Clean `.docx` export**: Compile a clean `.docx` (or LaTeX) deliverable using the profile's CSL style without injecting proprietary binary field codes during automated editing.
4. **Late binding**: Perform final Mendeley Cite / Zotero field-code binding only in the final human-reviewed `.docx` assembly step.
