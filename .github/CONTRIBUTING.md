# Contributing to `principia-rd`

Thank you for contributing to **Principia R&D (`principia-rd-kernel`)** — an open-source, cross-platform scientific and R&D agent kernel.

## Core Kernel Invariants
Every contribution must preserve the constitution in [AGENTS.md](../AGENTS.md):
1. **Epistemic Rigor**: Never fabricate data, citations, or tool outputs. Use Pandoc citekeys (`[@authorYYYYkeyword]`) during drafting and defer Mendeley/Zotero late binding.
2. **Five-Tier Provenance (`T1`–`T5`)**: Evidence ledgers (`schemas/evidence-ledger.schema.json`) allow `T1`–`T4` only; `T5` speculation is prohibited in deliverables.
3. **ACE Delta-Only Memory**: Never silently rewrite historical observations or falsified hypotheses.
4. **Immutability**: `data/raw/` and `metadata-lock.yaml` must remain strictly immutable once locked.
5. **Cross-Platform Parity**: The canonical plugin name `principia-rd-kernel` and skill registrations must stay synchronized across:
   - `plugin.json` (Antigravity)
   - `.agents/plugins/marketplace.json` (Codex / ChatGPT Business)
   - `.claude-plugin/plugin.json` & `.claude-plugin/marketplace.json` (Claude Code / Cowork)

## Adding or Updating a Skill
1. Place skills under `.agents/skills/<skill-name>/SKILL.md` (keep each `SKILL.md` under 500 lines).
2. Include YAML frontmatter with `name` (matching the directory name) and `description` (`< 1024` chars) containing an explicit `Do NOT use...` negative trigger.
3. Register the skill in `plugin.json`, `.agents/plugins/marketplace.json`, and `.claude-plugin/plugin.json`.
4. Run the deterministic kernel validator before opening a pull request:
   ```bash
   python3 scripts/validate_kernel.py
   ```
   All checks must exit with code `0`.

## Pull Request Checklist
- [ ] `python3 scripts/validate_kernel.py` passes with exit code `0`.
- [ ] No secrets, PII/PHI, or locked `data/raw/` files included.
- [ ] All new schemas/templates are documented in plain, evidence-grounded English.
