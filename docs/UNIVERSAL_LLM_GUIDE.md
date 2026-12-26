# Universal Cross-LLM & Reference-Manager Portability Guide (`docs/UNIVERSAL_LLM_GUIDE.md`)

`episteme-rd` requires **zero vendor SDKs** and **zero pip dependencies** (Python 3.10+ stdlib only). Every LLM runtime, coding agent, and local model operates over the exact same three portable primitives:

1. **`AGENTS.md`** — Constitutional rules (`T1`–`T5` provenance, immutable `data/raw/` & `metadata-lock.yaml`, fail-closed verification, anti-ghostwriting).
2. **`.agents/skills/*/SKILL.md`** — 15 compact skills (`<=100` lines each, YAML frontmatter `description <= 1024` chars, explicit `Do NOT use` clauses).
3. **`python3 scripts/episteme.py <subcommand>`** — One stable CLI surface routing to every deterministic gate.

### Multi-Platform Stage Relay (`schemas/platform-routing.yaml`)
Resolve the 4-slot routing plan (`skill_surface`, `native_connectors`, `verifier_runtime`, `context_isolation`) and capability-first fallback chain for any stage (`1`–`6`) across `gemini-web-antigravity`, `chatgpt-project-plugins`, `claude-cowork-code`, `open-local-stack`, and `hybrid-relay`:
```bash
python3 scripts/episteme.py route --list
python3 scripts/episteme.py route --workspace workspace/<slug> --stage 3 --json
python3 scripts/episteme.py status --workspace workspace/<slug>
python3 scripts/episteme.py next --workspace workspace/<slug> --target-app auto --write
python3 scripts/episteme.py curate --mode flat-corpus --input-jsonl workspace/<slug>/discovery/02_corpus_unified.jsonl --out-master workspace/<slug>/synthesis/master_reference_pool.json
python3 scripts/episteme.py init --slug my-study --platform claude-cowork-code
```
Every provisioned workspace records `primary_platform` and `allow_cross_app_relay: true` in `manifest.yaml`, a `## Platform Relay State` block in `state/ACTIVE_RESUME.md` pointing to `discovery/packets/`, and a copy-paste 4-Part Relay Card written to `handoffs/next_prompt.md` by `episteme.py next --write`.

### Native `SKILL.md` Bundle Outputs (`python3 scripts/build_platform_bundles.py`)
Running `python3 scripts/build_platform_bundles.py` builds 3 native upload folders, platform-suffixed release artifacts under `dist/release-bundles/` (`episteme-rd-orchestrator-gemini.zip`, `episteme-rd-orchestrator-claude.zip`, `episteme-rd-orchestrator-chatgpt-codex.zip`, and `plugin-manifest.json`), and legacy `<40`-file `dist/gemini-app-bundles/` shards:
- **Gemini Skills (`dist/gemini-skills/` & `dist/release-bundles/episteme-rd-orchestrator-gemini.zip`)** — strictly script-free (`.md`/`.yaml`/`.json`/`.csv`/`.txt`/`.pdf` only). On `gemini.google.com` or `chrome://skills`, open **Customize → Skills → Upload** and upload `episteme-rd-orchestrator-gemini.zip` (or individual ZIPs under `modular/`). Gems were replaced by Skills in Dec 2026.
- **Claude / Cowork (`dist/claude-skills/` & `dist/release-bundles/episteme-rd-orchestrator-claude.zip`)** — upload `episteme-rd-orchestrator-claude.zip` (or individual ZIPs under `modular/`) via `claude.ai/plugins` or Cowork, keeping local verification via `scripts/episteme.py` or `stdio` MCP.
- **ChatGPT / Codex (`dist/chatgpt-codex-skills/` & `dist/release-bundles/episteme-rd-orchestrator-chatgpt-codex.zip`)** — upload `episteme-rd-orchestrator-chatgpt-codex.zip` via **Plugins → Skills** (`@`-mentionable) or discover native `.agents/skills/` directly in Codex (`$` / `/skills`). Companion metadata lives in `plugin-manifest.json`.

### Zero-Dependency Local `stdio` MCP Server (`scripts/episteme_mcp.py`)
Any MCP-capable client (Claude Desktop/Cowork, Claude Code, Cursor, Codex CLI) can invoke all 18 deterministic gates (including `episteme_next`) over newline-delimited JSON-RPC 2.0 `stdio` with strict `additionalProperties: false` validation and built-in immutable-path enforcement:
```bash
python3 scripts/episteme.py mcp --list-tools   # inspect all 18 MCP tool schemas
python3 scripts/episteme.py mcp                # launch stdio MCP server
```
Ready-to-paste client snippets live in [adapters/mcp/mcp-config-examples.json](../adapters/mcp/mcp-config-examples.json).

---

## 1. Runtime & Model Matrix

| Runtime / LLM | How to Load `episteme-rd` | Execution Surface |
| --- | --- | --- |
| **Claude Code / Claude** | Install via `.claude-plugin/plugin.json` & `.claude-plugin/marketplace.json`; hooks auto-wire via `hooks.json` | Run `python3 scripts/episteme.py ...` directly; read-only Review Board profile in [adapters/claude/cowork-and-hooks-guide.md](../adapters/claude/cowork-and-hooks-guide.md) |
| **OpenAI Codex / ChatGPT** | Register via `.agents/plugins/marketplace.json`; upload `AGENTS.md` + active `SKILL.md` for ChatGPT Projects | Run `python3 scripts/episteme.py ...` in Codex CLI/Cloud; see [adapters/openai/codex-cloud-and-projects.md](../adapters/openai/codex-cloud-and-projects.md) |
| **Gemini CLI / Gemini Web** | Load `plugin.json` (`episteme-rd-kernel`) in Antigravity/Gemini CLI, or upload `<40`-file shards from `dist/gemini-app-bundles/` | Run `python3 scripts/episteme.py ...` locally; see [adapters/google/orchestration-guide.md](../adapters/google/orchestration-guide.md) |
| **DeepSeek** | Pass `AGENTS.md` + target `SKILL.md` as system instructions in DeepSeek Harness/API or OpenCode | Invoke `python3 scripts/episteme.py ...` via shell tool; zero proprietary hooks required |
| **Local Ollama** | Bind `AGENTS.md` + task-specific `SKILL.md` in a Modelfile (`SYSTEM`) or local OpenWebUI / Continue / OpenClaw wrapper | Run `python3 scripts/episteme.py ...` locally for 100% air-gapped sovereignty |
| **Cursor** | Keep `AGENTS.md` at repo root (or mirror into `.cursor/rules/`) and invoke `SKILL.md` files on demand via `@` | Terminal executes `python3 scripts/episteme.py <subcommand>` identically |
| **Aider** | Start with `aider --read AGENTS.md` and pass the relevant `SKILL.md` + section packet (`discovery/packets/packet_<id>.md`) | `/run python3 scripts/episteme.py <subcommand>` |
| **OpenClaw** | Point the skill loader at `.agents/skills/` (all descriptions strictly `<=1024` chars) and `AGENTS.md` | Execute `python3 scripts/episteme.py <subcommand>` as a standard shell tool |

---

## 2. Four Author Workflow Strategies (`schemas/workflow-strategies.yaml`)

Pick the lane that matches your project — all four converge on the same **Scientific Truth Core**:

| Strategy (`--strategy`) | Best For | First Command |
| --- | --- | --- |
| `question-matrix-curated` | Systematic, scoping, critical & narrative reviews | `python3 scripts/episteme.py init --slug <id> --strategy question-matrix-curated` |
| `figures-first-empirical` | Wet-lab, field, clinical & computational empirical papers (Whitesides Results-first) | `python3 scripts/episteme.py ingest-strategy --mode figures-first --figures-dir ...` |
| `atomic-notes-zettelkasten` | Obsidian / Zotero page-pinned atomic `.md` vaults | `python3 scripts/episteme.py ingest-strategy --mode atomic-notes --input-dir ...` |
| `manuscript-rescue-revision` | Existing or co-authored drafts needing structural/unit/citation rescue | `python3 scripts/episteme.py reverse-outline --input draft.md` |

---

## 3. Reference Managers & Authoring Formats

| Tool / Format | Supported Handoff |
| --- | --- |
| **Mendeley** | Run `python3 scripts/episteme.py verify-refs --input section.md --master-pool master_reference_pool.json --out-mendeley-csv mendeley_binding_checklist.csv`; insert verified DOIs in appearance order manually inside Word. |
| **Zotero** | Export Zotero collections as BibTeX/RIS/CSV into `data/raw/` (read-only) or atomic Markdown notes into `ingest-strategy --mode atomic-notes`; bind final `.docx` citations via Zotero plugin from verified `references/library.bib`. |
| **Microsoft Word (`.docx`)** | Keep drafts citation-clean with inline `(Author et al., Year)` tags until Stage 6 verification passes, then compile to clean `.docx` and insert Mendeley/Zotero field codes manually. |
| **LaTeX / Quarto (`.qmd` / `.tex`)** | Use Pandoc citekeys (`[@citekey]`) synced 1:1 with auto-generated `references/library.bib`; validate with `python3 scripts/episteme.py preflight` and profile specs under `.agents/skills/publisher-compiler/profiles/`. |

---

## 4. Optional, Non-Blocking Assistance Disclosure
Need a concise 2-sentence publisher disclosure? Run (always exits `0`, never blocks preflight):
```bash
python3 scripts/episteme.py disclosure --publisher elsevier --tools "episteme-rd verification scripts and an LLM assistant"
```
