# `episteme-rd` (`episteme-rd-kernel`)

> Formerly `principia-rd`.

An open-source, cross-platform scientific and R&D agent kernel enforcing epistemic rigor, immutable raw data guards, provenance-tracked evidence ledgers, and deterministic verification across **Antigravity / Gemini**, **OpenAI Codex / ChatGPT Business**, and **Claude Code / Cowork**.

---

## Core Architecture (`Main -> Sub -> Nano` · 4 Layers · 4 Strategies · `v2.5.1`)
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the complete 4-layer file tree, 15-skill ownership map, canonical `workspace/<slug>/` path contract, and 5 context-adaptive article-type tracks, and [docs/UNIVERSAL_LLM_GUIDE.md](docs/UNIVERSAL_LLM_GUIDE.md) for drop-in usage across Claude Code, Codex/ChatGPT, Gemini, DeepSeek, Ollama, Cursor, Aider, and OpenClaw.

**Unified CLI Facade & Local `stdio` MCP Server**: Every workflow command runs through `python3 scripts/episteme.py <subcommand>` (`20` subcommands: `init`, `status`, `next`, `route`, `probe`, `harvest`, `ideate`, `questions`, `screen`, `curate`, `packet`, `ingest-strategy`, `verify-refs`, `verify-compute`, `reverse-outline`, `preflight`, `disclosure`, `validate`, `check`, `mcp`). Live `--source auto` retrieval falls back by `--discipline` (arXiv + Crossref for `computational-ai`, Crossref + Europe PMC for `materials-chemical`, Europe PMC for `life-medical`/default). MCP-capable clients (Claude Desktop/Cowork, Claude Code, Cursor, Codex CLI) can launch `scripts/episteme_mcp.py` (`18` tools including `episteme_next`, strict schema validation) using [adapters/mcp/mcp-config-examples.json](adapters/mcp/mcp-config-examples.json).

**Four Author Workflow Strategies** (`schemas/workflow-strategies.yaml`, all converging on the same Scientific Truth Core):
- `question-matrix-curated` — default review/SR lane ([docs/WORKFLOW_V2_LEAN.md](docs/WORKFLOW_V2_LEAN.md)): 70–100 landscape → 3-way boundary → `<=500`-char question matrix / Scopus chunks → isolated section packets → manual Mendeley binding.
- `figures-first-empirical` — Whitesides / Results-first lane for empirical & computational papers: locked figures/tables + raw stats → skeletal outline → Methods/Results/Discussion → Intro/Abstract last.
- `atomic-notes-zettelkasten` — Obsidian/Zotero vault lane: page-pinned atomic `.md` notes → bottom-up clustering → master pool → isolated drafting packets.
- `manuscript-rescue-revision` — existing/co-authored draft rescue: non-destructive reverse-outline audit → redundancy, uncited-number, and unit harmonization → targeted revision.

Defined in [AGENTS.md](AGENTS.md):
- **Main (Orchestrator)**: Owns problem framing, hypothesis tree (`H0` + `H1`–`H4`), `state/handoff_queue.jsonl` transitions, cross-check synthesis, and final sign-off.
- **Sub (Domain Specialist)**: Executes bounded analytical, experimental, modeling, or literature synthesis tasks against explicit input/output contracts.
- **Nano (Atomic Worker / Verifier)**: Executes single-purpose deterministic stdlib checks (schema validation, DOI/JATS-XML/corrigendum gating, PRISMA conservation, numeric parity, prose linting, and `PreToolUse` immutable-path guards).

## Five-Tier Provenance (`T1`–`T5`)
Every claim in `synthesis/evidence_ledger.jsonl` (`schemas/evidence-ledger.schema.json`) carries an explicit provenance tier:
- **`T1` (Primary Empirical / Reproduced In-Repo)**: Raw instrument logs or deterministically reproduced code verified in-repo.
- **`T2` (Peer-Reviewed / Authoritative Standard)**: Peer-reviewed primary literature, ISO/IEC/NIST standards, or verified local full-text sources (`T2_FULLTEXT_LOCAL`).
- **`T3` (Preprint / Curated Secondary / Licensed Extract)**: Preprints, vetted internal notes, or institutional targeted extracts (`T3_LICENSED_FULLTEXT_EXTRACT`).
- **`T4` (Provisional / Abstract-Only External)**: Public DOI/abstract records (`T4_DOI_ABSTRACT_PUBLIC`) or unreviewed external sources; blocked from populating unstated full-text methodology fields and excluded from `T1`–`T3` pooling.
- **`T5` (Speculation)**: Prohibited in deliverables and evidence ledgers.

## Free Open-Access vs. Institutional Tiers
- **Tier A (Free / Open-Access)**: Local Python 3.10+ stdlib toolchain, SQLite FTS5/BM25 (`scripts/corpus_search.py`), Pandoc citekeys (`[@authorYYYYkeyword]`), OpenAlex, Unpaywall, PubMed, and Europe PMC.
- **Tier B (Opt-In Institutional / Licensed)**: `mcp_config.json` and `schemas/connectors.template.yaml` ship with `consensus`, `google-drive`, `zotero`, and `mendeley` disabled by default (`disabled: true` / `enabled: false`). Scopus/WoS, Elsevier LeapSpace, Consensus, and Elicit exports merge cleanly via `external-tool-ingestor` with strict `T3`/`T4` separation.

## Choose Your Pillar
All three AI platforms execute the same canonical `SKILL.md` bundles under `.agents/skills/` and the same `AGENTS.md` kernel constitution:

| Pillar | Runtime & Surface | Manifest / Entrypoint | Adapter Guide | Shared Skill Bundles |
| --- | --- | --- | --- | --- |
| **Google** | Antigravity + Gemini / NotebookLM | `plugin.json` + `dist/gemini-app-bundles/` | [adapters/google/orchestration-guide.md](adapters/google/orchestration-guide.md) | `.agents/skills/*/SKILL.md` |
| **OpenAI** | Codex + ChatGPT Business | `.agents/plugins/marketplace.json` | [adapters/openai/codex-cloud-and-projects.md](adapters/openai/codex-cloud-and-projects.md) | `.agents/skills/*/SKILL.md` |
| **Anthropic** | Claude Code + Cowork / apps | `.claude-plugin/plugin.json` & `marketplace.json` | [adapters/claude/cowork-and-hooks-guide.md](adapters/claude/cowork-and-hooks-guide.md) | `.agents/skills/*/SKILL.md` |

## Cross-Platform Install Paths
- **Google Antigravity / Gemini**: Load root `plugin.json` (`episteme-rd-kernel`) and `adapters/google/orchestration-guide.md`, upload `dist/release-bundles/episteme-rd-orchestrator-gemini.zip` (also built at `dist/gemini-skills/episteme-rd-orchestrator.zip`, strictly script-free) via **Customize → Skills → Upload**, or use legacy `<40`-file shards in `dist/gemini-app-bundles/`.
- **OpenAI Codex / ChatGPT Business**: Register via `.agents/plugins/marketplace.json`, upload `dist/release-bundles/episteme-rd-orchestrator-chatgpt-codex.zip` (paired with `dist/release-bundles/plugin-manifest.json`) in **Plugins → Skills**, and follow `adapters/openai/codex-cloud-and-projects.md`.
- **Claude Code / Cowork**: Install via `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`, or upload `dist/release-bundles/episteme-rd-orchestrator-claude.zip` (and `dist/claude-skills/modular/` ZIPs) to `claude.ai/plugins` / Cowork; see `adapters/claude/cowork-and-hooks-guide.md`.

## Data Sovereignty & Private Workspaces
- Workspaces are provisioned on demand under gitignored `workspace/<project_slug>/` via `python3 scripts/init_workspace.py`.
- See [docs/DATA_SOVEREIGNTY.md](docs/DATA_SOVEREIGNTY.md) for local-first defaults, zero third-party retention, licensing boundaries, and secret hygiene.

## Beginner Onboarding Quickstart (3 Commands)
```bash
# 1. Provision an isolated private workspace
python3 scripts/episteme.py init --slug my-study-slug --article-type critical-review --discipline agricultural-nanobiotechnology

# 2. Generate your deterministic 4-Part Relay Card & next-chat prompt
python3 scripts/episteme.py next --workspace my-study-slug --target-app auto --write

# 3. Open workspace/my-study-slug/handoffs/next_prompt.md and paste it into your LLM chat
```

## Developer & Verification Commands
```bash
python3 scripts/episteme.py validate          # Validate kernel and all 15 skill registrations
python3 scripts/episteme.py check             # Run the full deterministic regression suite
python3 scripts/build_platform_bundles.py     # Build Gemini, Claude/Cowork, ChatGPT/Codex, release-bundles & legacy shards
```

## Contributing Adapters & Lenses
- Propose a new runtime adapter using [.github/ISSUE_TEMPLATE/new-platform-adapter.yml](.github/ISSUE_TEMPLATE/new-platform-adapter.yml).
- Propose a new discipline reporting profile using [.github/ISSUE_TEMPLATE/new-discipline-profile.yml](.github/ISSUE_TEMPLATE/new-discipline-profile.yml).
- All proposals must adhere to [docs/DATA_SOVEREIGNTY.md](docs/DATA_SOVEREIGNTY.md), zero-dependency Python 3.10+ stdlib checks, and cross-platform manifest parity (`plugin.json`, `.agents/plugins/marketplace.json`, `.claude-plugin/plugin.json`).

See [.github/CONTRIBUTING.md](.github/CONTRIBUTING.md) before opening pull requests.
