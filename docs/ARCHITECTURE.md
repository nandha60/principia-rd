# Principia R&D Architecture (`principia-rd`)

Single source of truth for the **4-Layer Research Pipeline**, **5 Context-Adaptive Article-Type Tracks**, and canonical **`workspace/<slug>/`** layout.

> Related docs: [DATA_SOVEREIGNTY.md](DATA_SOVEREIGNTY.md) (local-first storage, OA/licensing boundaries, secret hygiene) · [MD_HANDOFF_PROTOCOL.md](MD_HANDOFF_PROTOCOL.md) (human-facing briefs vs. direct JSON piping between local scripts) · [AGENTS.md](../AGENTS.md) (`T1`–`T5` provenance, ACE delta-only memory, fail-closed & Repo-SHA sync rules).

## 1. Repository Layout (`principia-rd/`)

```text
principia-rd/
├── AGENTS.md                           # Kernel constitution, provenance T1-T5, fail-closed rules
├── docs/
│   ├── ARCHITECTURE.md                 # This document (4-layer pipeline & 5 adaptive tracks)
│   ├── DATA_SOVEREIGNTY.md             # Local-first storage & API hygiene policy
│   └── MD_HANDOFF_PROTOCOL.md          # Human-facing briefs only (direct JSON piping for scripts)
├── schemas/
│   ├── skill-routing.yaml              # 4-layer / 5-stage DAG mapping all 15 canonical skills
│   ├── manifest.template.yaml          # Workspace metadata + acquisition_policy
│   ├── protocol-spec.schema.json       # Author-approved idea, article_type, subtype, scale bounds
│   ├── evidence-ledger.schema.json     # Canonical record schema
│   └── nano-handoff.schema.json        # Optional cross-agent / CI handoff envelope
├── scripts/
│   ├── init_workspace.py               # Provisions canonical workspace/<slug>/ tree (single layout)
│   ├── validate_kernel.py              # Immutability + schema + disjoint-trigger guard
│   ├── corpus_search.py                # Local SQLite FTS5/BM25 passage search
│   ├── validate_handoff.py             # Nano-handoff envelope verifier
│   ├── build_platform_bundles.py       # Gemini (<40/shard), Codex, Claude packager
│   └── run_all_checks.py               # Master regression harness
└── .agents/skills/                     # 15 canonical skills across 4 functional layers
```

## 2. Four Functional Layers & 15 Canonical Skills

| Layer | Skill ID | Routing Stage | Tier | Canonical Role |
| --- | --- | --- | --- | --- |
| **Layer 0: Kernel & Governance** | `setup-principia` | `framing_discovery` | `main` | First-time 5-question intake, track classification, `manifest.yaml` lock |
| **Layer 0: Kernel & Governance** | `workspace-provisioner` | `framing_discovery` | `sub` | Isolated `workspace/<slug>/` scaffolding via `scripts/init_workspace.py` |
| **Layer 0: Kernel & Governance** | `coordinator-state-bus` | `global` | `main` | Stage state machine, `state/handoff_queue.jsonl`, approval gates |
| **Layer 0: Kernel & Governance** | `session-checkpoint-handoff` | `global` | `guard` | Cross-session resume (`memory/working/ACTIVE_RESUME.md`) |
| **Layer 0: Kernel & Governance** | `public-research-compliance-guard` | `global` | `guard` | PII/PHI, dual-use, AI visual policy, dual AI-disclosure log |
| **Layer 1: Front-End Discovery Core** | `discipline-lens-adapter` | `framing_discovery` | `sub` | Domain standards (`discipline-profiles.yaml`) + 5-track `adaptive_profiles` |
| **Layer 1: Front-End Discovery Core** | `source-acquisition-and-doi-gate` | `acquisition_screening` | `guard` | Multi-vector collection, OA JATS/PDF checks, retraction & corrigendum gating |
| **Layer 1: Front-End Discovery Core** | `external-tool-ingestor` | `acquisition_screening` | `sub` | Scopus/WoS/RIS/PubMed/OpenAlex/LeapSpace/Consensus/Elicit normalizer |
| **Layer 1: Front-End Discovery Core** | `epistemic-perspective-engine` | `synthesis_verification` | `main` | Concept-gap, review-saturation, OA shortage, and 5-blueprint ideation engine |
| **Layer 1: Front-End Discovery Core** | `prisma-s-calibration` | `acquisition_screening` | `sub` | PRISMA-S queries, calibration, screening funnel, extraction audit, quote check |
| **Layer 2: Evidence Appraisal & Verification** | `contradiction-and-reconciler` | `synthesis_verification` | `guard` | Contradiction clustering, table-vs-prose parity, Trust Cards & Claim Radar |
| **Layer 2: Evidence Appraisal & Verification** | `stats-meta-reconciler` | `synthesis_verification` | `guard` | Effect-size, 95% CI, sample-count parity, and T1–T3 pooling enforcement |
| **Layer 3: Authoring, Critique & Publishing** | `grounded-humanizer-and-linter` | `authoring_review` | `guard` | Anti-slop linting, acronym/cross-ref checks, cite-slot lock, coaching rubric |
| **Layer 3: Authoring, Critique & Publishing** | `adversarial-review-board` | `authoring_review` | `guard` | Read-only 8-axis dual-model critique diff & desk-reject gate (`>=8.0`, axis `>=7.0`) |
| **Layer 3: Authoring, Critique & Publishing** | `publisher-compiler` | `preflight_publishing` | `sub` | 5-track preflight gates + Quarto/publisher profiles & clean `.docx` late binding |

## 3. Five Context-Adaptive Article-Type Tracks

Defined canonically in [article-type-protocols.yaml](../.agents/skills/discipline-lens-adapter/references/article-type-protocols.yaml) (`adaptive_profiles` block):

| Track | Primary Evidence Anchor | Retrieval Mode | PRISMA Funnel | Seed Floor | Key Mandatory Gates |
| --- | --- | --- | :---: | ---: | --- |
| `systematic-review` | `external_primary_corpus` | `exhaustive_multi_db` | Yes | 30 | `prisma_conservation`, `risk_of_bias`, `flow_figure`, `bib_parity`, `title_corpus_fidelity` |
| `scoping-review` | `external_landscape_corpus` | `broad_mapping` | Yes | 25 | `prisma_scr_counts`, `evidence_map_table`, `pcc_framing` (`risk_of_bias` optional) |
| `critical-review` (`narrative-review`) | `conceptual_and_mechanistic_synthesis` | `purposive_snowball` | No | 15 | `non_exhaustive_scope_disclosure`, `synthesis_or_debate_table`, `contrasting_evidence_balance` |
| `original-research-empirical` | `internal_T1_raw_experimental_data` | `targeted_comparator` | No | 10 | `raw_data_provenance`, `controls_and_replicates`, `reporting_guideline_lock`, `data_availability_and_ai_disclosure` |
| `original-research-computational` | `internal_T1_code_simulation_benchmarks` | `targeted_benchmark` | No | 10 | `software_and_parameter_lock`, `reproducibility_seeds_or_convergence`, `baseline_or_ablation_comparison`, `in_silico_validation_boundary` |

## 4. Canonical `workspace/<slug>/` Layout

Provisioned by `python3 scripts/init_workspace.py --slug <slug> --article-type <track> --discipline <profile>`:

```text
workspace/<slug>/
├── manifest.yaml                       # Project config + kernel_sha + discipline profile
├── connectors.yaml                     # Local connector configuration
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
│   └── 05_adjudication_queue.csv       # Gray-zone items for Reviewer A/B + author spot-check
├── synthesis/                          # Layer 2 canonical artifact slots
│   ├── evidence_ledger.jsonl           # Canonical verified ledger (T1-T5 + corrigendum flags)
│   ├── extraction_matrix.json          # Quote-bound primary extraction (Stratum A only)
│   └── claims_trust_cards.json         # Claim vs. counter-claim consensus
├── requests/
│   └── author_pdf_queue.csv            # Paywalled Stratum B items for institutional fetch
├── handoffs/                           # Human-readable Markdown decision briefs (01..05)
├── references/
│   └── library.bib                     # BibTeX bibliography synced with evidence_ledger.jsonl
├── manuscript/
│   ├── manuscript.qmd                  # Cite-locked manuscript draft
│   ├── figures/                        # Generated figures / PRISMA diagrams
│   └── tables/                         # Compiled summary tables
├── state/                              # Coordinator ticket queue & AI disclosure log
├── memory/working/                     # ACTIVE_RESUME.md checkpoint
├── reviews/                            # Read-only review scorecards & rebuttal deltas
└── dist/                               # Compiled deliverables (.docx / .pdf / .tex)
```

> **Note on artifact path transition**: `scripts/init_workspace.py` provisions the canonical `discovery/`, `synthesis/`, `data/cache/`, `data/fulltext/`, `references/library.bib`, and `manuscript/manuscript.qmd` paths above. Existing skill CLI scripts continue to accept explicit `--input` / `--out-*` flags so both ad-hoc piping and canonical workspace paths work seamlessly without breaking prior fixtures.

## 5. Immutability & Fail-Closed Invariants
- `data/raw/`, `metadata-lock.yaml`, and `memory/semantic/metadata-lock.yaml` are strictly immutable and guarded by `scripts/validate_kernel.py --guard-immutable`.
- Local deterministic scripts pipe JSON directly (`fetch_open_metadata.py` → `litmap_gap_analyzer.py` / `screen_corpus_funnel.py`) without manual `nano-handoff` wrapper JSON between adjacent scripts.
- Every run records `git rev-parse --short HEAD` (`kernel_sha`) in `manifest.yaml`.
