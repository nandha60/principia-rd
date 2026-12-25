# Principia R&D Architecture (`principia-rd`)

Single source of truth for the **4-Layer Pipeline**, **5-Stage Routing DAG**, **15 Canonical Skills**, **5 Context-Adaptive Article-Type Tracks**, and canonical **`workspace/<slug>/`** path contract.

> Related docs: [WORKFLOW_V2_LEAN.md](WORKFLOW_V2_LEAN.md) (6-stage linear workflow & 6 Human Approval Checkpoints) · [UNIVERSAL_LLM_GUIDE.md](UNIVERSAL_LLM_GUIDE.md) (cross-LLM & Mendeley/Zotero/Word/LaTeX portability) · [DATA_SOVEREIGNTY.md](DATA_SOVEREIGNTY.md) (local-first storage, OA/licensing boundaries, secret hygiene) · [MD_HANDOFF_PROTOCOL.md](MD_HANDOFF_PROTOCOL.md) (human-facing briefs vs. direct JSON piping) · [AGENTS.md](../AGENTS.md) (`T1`–`T5` provenance, ACE delta-only memory, fail-closed & Repo-SHA sync rules).

## 1. Repository Layout (`principia-rd/`)

```text
principia-rd/
├── AGENTS.md                           # Kernel constitution, provenance T1-T5, fail-closed rules
├── docs/
│   ├── ARCHITECTURE.md                 # This document (4-layer pipeline & 5 adaptive tracks)
│   ├── WORKFLOW_V2_LEAN.md             # 6-stage linear workflow & 6 Human Approval Checkpoints
│   ├── UNIVERSAL_LLM_GUIDE.md          # Cross-LLM & Mendeley/Zotero/Word/LaTeX portability
│   ├── DATA_SOVEREIGNTY.md             # Local-first storage & API hygiene policy
│   └── MD_HANDOFF_PROTOCOL.md          # Human-facing briefs only (direct JSON piping for scripts)
├── schemas/
│   ├── skill-routing.yaml              # 4-layer / 5-stage DAG mapping all 15 canonical skills + scripts
│   ├── workflow-strategies.yaml        # 4 author strategies converging into the Scientific Truth Core
│   ├── platform-routing.yaml           # 5 multi-platform relay profiles + 6 stage fallback chains
│   ├── manifest.template.yaml          # Workspace metadata + acquisition_policy
│   ├── protocol-spec.schema.json       # Author-approved idea, article_type, subtype, scale bounds
│   ├── evidence-boundary.schema.json   # 3-way epistemic boundary, writability verdict & control checks
│   ├── evidence-ledger.schema.json     # Canonical record schema
│   └── nano-handoff.schema.json        # Optional cross-agent / CI handoff envelope
├── scripts/
│   ├── principia.py                    # Unified single-entrypoint CLI facade (18 subcommands)
│   ├── principia_mcp.py                # Zero-dependency local stdio MCP JSON-RPC 2.0 server (`mcp`)
│   ├── route_platform.py               # Multi-platform routing & stage fallback resolver (`route`)
│   ├── init_workspace.py               # Provisions canonical workspace/<slug>/ tree + strategy/platform + SHA
│   ├── validate_kernel.py              # Immutability + schema + script-existence + portability guard
│   ├── corpus_search.py                # Local SQLite FTS5/BM25 passage search
│   ├── validate_handoff.py             # Nano-handoff envelope verifier
│   ├── build_platform_bundles.py       # Legacy shards + native Gemini/Claude/ChatGPT SKILL.md packager
│   └── run_all_checks.py               # Master regression harness
├── adapters/mcp/mcp-config-examples.json # Ready-to-paste MCP configs (Claude/Cursor/Codex)
└── .agents/skills/                     # 15 canonical skills mapped across 4 functional layers
```

## 2. Four Functional Layers, Five Stages & 15-Skill Ownership Map

All script paths below are verified to exist on disk by `scripts/validate_kernel.py`.

| Layer | Stage | Skill ID | Tier | Owned Scripts | Canonical Output |
| --- | --- | --- | --- | --- | --- |
| **Layer 0: Kernel & Governance** | `global` | `coordinator-state-bus` | `main` | — | `state/handoff_queue.jsonl` |
| **Layer 0: Kernel & Governance** | `global` | `session-checkpoint-handoff` | `guard` | — | `memory/working/ACTIVE_RESUME.md` |
| **Layer 0: Kernel & Governance** | `global` | `public-research-compliance-guard` | `guard` | `.agents/skills/public-research-compliance-guard/scripts/optional_disclosure_note.py` | `state/ai_disclosure.jsonl` |
| **Layer 0: Kernel & Governance** | `framing_discovery` | `setup-principia` | `main` | — | `manifest.yaml` |
| **Layer 0: Kernel & Governance** | `framing_discovery` | `workspace-provisioner` | `sub` | `scripts/init_workspace.py` | `workspace/<project_slug>/` |
| **Layer 1: Front-End Discovery** | `framing_discovery` | `discipline-lens-adapter` | `sub` | — | `protocol_spec.json` |
| **Layer 1: Front-End Discovery** | `framing_discovery` | `epistemic-perspective-engine` | `main` | `.agents/skills/epistemic-perspective-engine/scripts/litmap_gap_analyzer.py`, `.agents/skills/epistemic-perspective-engine/scripts/question_matrix_builder.py` | `discovery/03_landscape_ideation.json` |
| **Layer 1: Front-End Discovery** | `acquisition_screening` | `external-tool-ingestor` | `sub` | `.agents/skills/external-tool-ingestor/scripts/ingest_exports.py`, `.agents/skills/external-tool-ingestor/scripts/ingest_strategy_inputs.py` | `discovery/02_corpus_unified.jsonl` |
| **Layer 1: Front-End Discovery** | `acquisition_screening` | `source-acquisition-and-doi-gate` | `guard` | `.agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py`, `.agents/skills/source-acquisition-and-doi-gate/scripts/verify_sources.py` | `requests/author_pdf_queue.csv` |
| **Layer 1: Front-End Discovery** | `acquisition_screening` | `prisma-s-calibration` | `sub` | `.agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py`, `.agents/skills/prisma-s-calibration/scripts/snowball_delta.py`, `.agents/skills/prisma-s-calibration/scripts/audit_extraction_matrix.py`, `.agents/skills/prisma-s-calibration/scripts/verify_quotes.py`, `.agents/skills/prisma-s-calibration/scripts/chunked_curator.py` | `discovery/04_screening_triage.json` |
| **Layer 2: Appraisal & Parity** | `synthesis_verification` | `contradiction-and-reconciler` | `guard` | `.agents/skills/contradiction-and-reconciler/scripts/audit_ledger_and_tables.py`, `.agents/skills/contradiction-and-reconciler/scripts/build_trust_cards.py` | `synthesis/claims_trust_cards.json` |
| **Layer 2: Appraisal & Parity** | `synthesis_verification` | `stats-meta-reconciler` | `guard` | `.agents/skills/stats-meta-reconciler/scripts/check_effect_parity.py`, `.agents/skills/stats-meta-reconciler/scripts/verify_compute_outputs.py` | `synthesis/effect_parity_report.json` |
| **Layer 3: Authoring & Release** | `authoring_review` | `grounded-humanizer-and-linter` | `guard` | `.agents/skills/grounded-humanizer-and-linter/scripts/lint_manuscript.py`, `.agents/skills/grounded-humanizer-and-linter/scripts/verify_cite_slots.py`, `.agents/skills/grounded-humanizer-and-linter/scripts/verify_author_year_refs.py`, `.agents/skills/grounded-humanizer-and-linter/scripts/reverse_outline_audit.py` | `manuscript/lint_report.json` |
| **Layer 3: Authoring & Release** | `authoring_review` | `adversarial-review-board` | `guard` | `.agents/skills/adversarial-review-board/scripts/score_review_gate.py` | `reviews/scorecard.json` |
| **Layer 3: Authoring & Release** | `preflight_publishing` | `publisher-compiler` | `sub` | `.agents/skills/publisher-compiler/scripts/preflight_check.py` | `dist/manuscript.docx` |

## 3. Five Context-Adaptive Article-Type Tracks

Defined canonically in `.agents/skills/discipline-lens-adapter/references/article-type-protocols.yaml` (`adaptive_profiles`):

| Track | Primary Evidence Anchor | Retrieval Mode | PRISMA Funnel | Seed Floor | Mandatory Gates |
| --- | --- | --- | :---: | ---: | --- |
| `systematic-review` | `external_primary_corpus` | `exhaustive_multi_db` | Yes | 30 | `prisma_conservation`, `risk_of_bias`, `flow_figure`, `bib_parity`, `title_corpus_fidelity` |
| `scoping-review` | `external_landscape_corpus` | `broad_mapping` | Yes | 25 | `prisma_scr_counts`, `evidence_map_table`, `pcc_framing` (`risk_of_bias` optional) |
| `critical-review` (`narrative-review`) | `conceptual_and_mechanistic_synthesis` | `purposive_snowball` | No | 15 | `non_exhaustive_scope_disclosure`, `synthesis_or_debate_table`, `contrasting_evidence_balance` |
| `original-research-empirical` | `internal_T1_raw_experimental_data` | `targeted_comparator` | No | 10 | `raw_data_provenance`, `controls_and_replicates`, `reporting_guideline_lock`, `data_availability_and_ai_disclosure` |
| `original-research-computational` | `internal_T1_code_simulation_benchmarks` | `targeted_benchmark` | No | 10 | `software_and_parameter_lock`, `reproducibility_seeds_or_convergence`, `baseline_or_ablation_comparison`, `in_silico_validation_boundary` |

## 4. Canonical `workspace/<slug>/` Path Contract

Provisioned by `python3 scripts/init_workspace.py --slug <slug> --article-type <track> --discipline <profile>`:

```text
workspace/<slug>/
├── manifest.yaml                       # Project config + repo_commit_sha + discipline profile
├── connectors.yaml                     # Local connector configuration (opt-in disabled)
├── protocol_spec.json                  # Locked after Author Selection (author_approved: true)
├── data/
│   ├── raw/                            # STRICTLY IMMUTABLE (exports, lab CSVs, raw PDFs/XMLs)
│   ├── cache/                          # Resumable API cursor checkpoints + SQLite FTS5/BM25 index
│   └── fulltext/                       # Verified T1-T2 XML/PDF full texts (never mutated)
├── discovery/                          # Layer 1 canonical artifact slots
│   ├── 01_query_matrix.json            # Faceted Boolean/semantic query blocks + diagnostics
│   ├── 02_corpus_unified.jsonl         # Canonical deduplicated corpus
│   ├── 03_landscape_ideation.json      # Gap, saturation & ranked blueprint output
│   ├── 04_screening_triage.json        # Screening triage & PRISMA conservation counts
│   ├── 05_adjudication_queue.csv       # Gray-zone items for Reviewer A/B + author spot-check
│   ├── sections/                       # Per-section curation CSV/MD tables & figure blueprints
│   └── packets/                        # Stateless anti-context-rot section drafting packets
├── synthesis/                          # Layer 2 canonical artifact slots
│   ├── evidence_ledger.jsonl           # Single canonical verified ledger (T1-T5 + corrigendum flags)
│   ├── extraction_matrix.json          # Quote-bound primary extraction (Stratum A only)
│   └── claims_trust_cards.json         # Claim vs. counter-claim consensus
├── requests/
│   └── author_pdf_queue.csv            # Paywalled Stratum B items for institutional fetch
├── handoffs/                           # Human-readable Markdown decision briefs (01..05)
├── references/
│   └── library.bib                     # BibTeX bibliography synced 1:1 with evidence_ledger.jsonl
├── manuscript/
│   ├── manuscript.qmd                  # Cite-locked manuscript draft
│   ├── figures/                        # Generated figures / PRISMA diagrams
│   └── tables/                         # Compiled summary tables
├── state/                              # Coordinator ticket queue & AI disclosure log
├── memory/working/                     # ACTIVE_RESUME.md checkpoint
├── reviews/                            # Read-only review scorecards & rebuttal deltas
└── dist/                               # Compiled deliverables (.docx / .pdf / .tex)
```

## 5. Immutability & Lean Piping Invariants
- `data/raw/`, `metadata-lock.yaml`, and `memory/semantic/metadata-lock.yaml` are strictly immutable and guarded by `scripts/validate_kernel.py --guard-immutable`.
- Local deterministic scripts accept explicit `--input` / `--out-*` flags for direct JSON piping (`fetch_open_metadata.py` → `litmap_gap_analyzer.py` / `screen_corpus_funnel.py`) without manual `nano-handoff` wrapper JSON between adjacent scripts.
- Every newly provisioned `manifest.yaml` records `repo_commit_sha` via `git rev-parse --short HEAD`.
