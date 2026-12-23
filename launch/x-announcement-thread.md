# X Announcement Thread — `principia-rd`

1/ Introducing **principia-rd** (`principia-rd-kernel`): an open-source, cross-platform R&D kernel for scientific agents across Antigravity/Gemini, Codex/ChatGPT Business, and Claude Code/Cowork.

GitHub: https://github.com/nandha60/principia-rd

2/ Most AI coding setups break down on real R&D: they silently overwrite raw data, hallucinate citations, or collapse competing hypotheses into premature consensus.

`principia-rd` enforces a deterministic kernel from day one.

3/ What's inside the kernel:
- `AGENTS.md`: Main -> Sub -> Nano micro-architecture & plain, evidence-grounded rigor
- 5-tier provenance (`T1`–`T5`) with `T5` speculation banned from deliverables
- ACE delta-only evidence ledgers (`schemas/evidence-ledger.schema.json`)

4/ Hard safety & reproducibility guards:
- `PreToolUse` immutable-path guard locking `data/raw/` and `metadata-lock.yaml`
- `SessionStart` deterministic validation (`scripts/validate_kernel.py`)
- Pandoc citekeys (`[@authorYYYYkeyword]`) first, Mendeley/Zotero late binding at export

5/ Built-in atomic skills (cross-platform):
- `setup-principia`: 5-question plain-language intake + <=2 packs / <=10 skills cap
- `coordinator-state-bus`: append-only `handoff_queue.jsonl` & upstream re-entry
- `epistemic-perspective-engine`: H0/H1-H4 probability bands + VoI ranking

6/ Plus:
- `discipline-lens-adapter`: life/medical, physical/eng, materials/chem, social/behavioral, computational/AI, and interdisciplinary bridging
- `public-research-compliance-guard` & `session-checkpoint-handoff` (`ACTIVE_RESUME.md` <1,500 tokens)

7/ Zero external Python dependencies for the kernel validator (stdlib Python 3.10+).

Clone, inspect, and contribute:
https://github.com/nandha60/principia-rd
