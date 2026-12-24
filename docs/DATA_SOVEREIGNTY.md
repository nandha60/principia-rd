# Data Sovereignty, Licensing Boundaries & Secret Hygiene (`principia-rd`)

## 1. Local-First Default
`principia-rd` operates **local-first** by default:
- All raw datasets (`data/raw/`), discovery/synthesis artifacts, canonical evidence ledgers (`synthesis/evidence_ledger.jsonl`), working checkpoints (`memory/working/ACTIVE_RESUME.md`), and manuscript drafts (`manuscript/manuscript.qmd`) live inside isolated, gitignored project workspaces under `workspace/<project_slug>/` (provisioned via `scripts/init_workspace.py`).
- All kernel verification scripts (`validate_kernel.py`, `verify_sources.py`, `ingest_exports.py`, `corpus_search.py`, `audit_ledger_and_tables.py`, `lint_manuscript.py`, `score_review_gate.py`, `build_platform_bundles.py`, `run_all_checks.py`) run offline using Python 3.10+ stdlib with zero telemetry or external network calls.
- Immutable raw paths (`data/raw/` and `metadata-lock.yaml`) are guarded locally via `PreToolUse` (`scripts/validate_kernel.py --guard-immutable`).

## 2. Optional User-Owned Cloud Vaults
Cloud storage and hosted workspaces are **strictly opt-in** and must remain under user-owned or organization-controlled accounts:
- **Private Git Remotes**: Users may mirror an isolated `workspace/<project_slug>/` directory to their own private Git repository; the public `principia-rd` repository remains kernel-only (`workspace/` is gitignored).
- **User-Owned Drive / Object Storage**: `google-drive` in `mcp_config.json` and `schemas/connectors.template.yaml` ships disabled (`"disabled": true` / `enabled: false`) and read-only by default. Enable only for approved working manuscripts or non-raw syncs.
- **Enterprise / Business Workspaces**: When running inside Google Workspace, ChatGPT Business / Codex Cloud, or Claude Cowork, store raw or pre-publication corpora inside user-controlled projects/vaults configured with enterprise data-protection terms.

## 3. Zero Third-Party Data Retention
- **Default-off connectors**: All external MCP servers (`consensus`, `google-drive`) and reference integrations (`zotero`, `mendeley`) ship disabled by default.
- **Zero-Residence Handoffs**: `session-checkpoint-handoff` requires a Zero-Residence check before cross-account or cross-runtime migration, ensuring no raw data dumps, credentials, or vendor lock-in artifacts persist in shared/public repositories.
- **Minimal Payload Disclosure**: When invoking external synthesis or search APIs, transmit only public metadata (DOIs, queries, or abstract-level identifiers) rather than unpublished `data/raw/` datasets unless the endpoint operates under an approved zero-retention / non-training policy.

## 4. Open-Access & Licensing Boundaries
- **Tier A (Open-Access / Public)**: OpenAlex, Unpaywall, PubMed, Europe PMC, and verified local full-text PDFs/JATS-XMLs (`T2_FULLTEXT_LOCAL` via `%PDF-` / ElementTree XML verification).
- **Tier B (Licensed / Institutional)**: Scopus/WoS, Elsevier LeapSpace, Consensus, and Elicit extracts (`T3_LICENSED_FULLTEXT_EXTRACT`). Respect publisher and institutional license terms:
  - Do not redistribute copyrighted full-text PDFs into public repositories.
  - Queue inaccessible paywalled papers in `requests/author_pdf_queue.csv` rather than scraping behind login walls.
  - `T4_DOI_ABSTRACT_PUBLIC` records are strictly blocked from populating unstated full-text methodology fields (`ingest_exports.py`).

## 5. Secret Hygiene
- **Never commit secrets**: `.env` files, OAuth tokens, API keys (`CONSENSUS_API_KEY`, `GH_TOKEN`), and private SSH keys must never be committed to Git, embedded in `manifest.yaml`, or written into `ACTIVE_RESUME.md`.
- **Environment-variable injection**: Configure optional connector credentials solely through runtime secret stores or scoped environment variables, never hardcoded in `mcp_config.json` or `connectors.yaml`.
- **Pre-handoff audit**: Verify `git status` and diff tracked files before every commit or `session-checkpoint-handoff` checkpoint.
