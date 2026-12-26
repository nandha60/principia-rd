# Episteme R&D v2.5.0 Lean 6-Stage Linear Workflow (`docs/WORKFLOW_V2_LEAN.md`)

A low-ceremony, high-rigor 6-stage linear workflow that preserves **15 canonical skills**, enforces a **3-way evidence boundary**, keeps **question batches <=500 characters** for LeapSpace, eliminates ghostwriting, and defers **Mendeley Word late binding** until verified prose is locked.

> Related docs: [ARCHITECTURE.md](ARCHITECTURE.md) · [UNIVERSAL_LLM_GUIDE.md](UNIVERSAL_LLM_GUIDE.md) · [DATA_SOVEREIGNTY.md](DATA_SOVEREIGNTY.md) · [MD_HANDOFF_PROTOCOL.md](MD_HANDOFF_PROTOCOL.md) · [AGENTS.md](../AGENTS.md)

> **Entrypoint & Alternative Strategies (`v2.5.0`)**: Invoke any step via `python3 scripts/episteme.py <subcommand>` (`init`, `status`, `next`, `route`, `probe`, `harvest`, `ideate`, `questions`, `screen`, `curate`, `packet`, `ingest-strategy`, `verify-refs`, `verify-compute`, `reverse-outline`, `preflight`, `disclosure`, `validate`, `check`, `mcp`). This 6-stage document covers the default `question-matrix-curated` lane; researchers may also select `figures-first-empirical`, `atomic-notes-zettelkasten`, or `manuscript-rescue-revision` (`schemas/workflow-strategies.yaml`) using `ingest_strategy_inputs.py`, `reverse_outline_audit.py`, and the optional non-blocking `optional_disclosure_note.py`.

## Stage Flow Overview

```mermaid
flowchart LR
    S1["Stage 1: Theme & 70-100 Landscape"] --> C1{{"HCP 1"}}
    C1 --> S2["Stage 2: Writability Gate & 3-Way Boundary"] --> C2{{"HCP 2"}}
    C2 --> S3["Stage 3: Question Matrix / Chunked Scopus + DOI Audit"] --> C3{{"HCP 3"}}
    C3 --> S4["Stage 4: Isolated Section Curation & Figure Blueprints"] --> C4{{"HCP 4"}}
    C4 --> S5["Stage 5: Isolated Section Drafting + Live Output Check"] --> C5{{"HCP 5"}}
    C5 --> S6["Stage 6: Two-Tier Audit & Manual Mendeley Handoff"] --> C6{{"HCP 6"}}
```

---

## Stage 1 — Theme & 70–100 Paper Landscape
- **Goal**: Establish topic scope, seed anchors, review saturation, OA feasibility, and macro landscape from an initial 70–100 paper pool (or adaptive article-type seed floor).
- **Tools**: `fetch_open_metadata.py` (`--query-matrix`, `--probe`, `--out-jsonl`), `litmap_gap_analyzer.py` (`--discipline`, `--article-type`).
- **Artifacts**: `discovery/02_corpus_unified.jsonl`, `discovery/03_landscape_ideation.json`, `handoffs/02_problem-options_<slug>.md`.
- **Human Approval Checkpoint 1 (HCP 1)**: Author inspects landscape density, paywall shortages, and 5 ranked blueprint options, then selects the target theme and `selected_idea_id`.

## Stage 2 — Writability Gate & 3-Way Evidence Boundary
- **Goal**: Lock the study-specific epistemic boundary contract conforming to `schemas/evidence-boundary.schema.json` before bulk screening or question generation.
- **Contract fields**:
  - `strict_confirmed_criteria`: Required architecture/method criteria for strict headline tallies.
  - `adjacent_context_criteria`: Related studies retained for context but excluded from strict tallies.
  - `opposite_question_exclusions`: Keyword-collision category errors and inverse-question studies to exclude.
  - `writability_verdict`: `systematic_review_ready` | `critical_narrative_ready` | `perspective_pivot_required` | `empirical_or_computational_ready`.
  - `control_equivalence_checks`: Mandatory comparator audits (e.g., blank-vehicle control, naked-cargo control, bulk-equivalent dose).
- **Artifacts**: `evidence_boundary.json`, `protocol_spec.json` (`author_approved: true`).
- **Human Approval Checkpoint 2 (HCP 2)**: Author approves `writability_verdict`, 3-way boundary definitions, and control-equivalence criteria.

## Stage 3 — Unique Question Matrix / Chunked Scopus + Pre-Draft DOI Audit
- **Goal**: Build 70–100 self-contained subsection research questions (`<=500` chars, Jaccard similarity `<0.60`, 5–10 question batches tagged by `evidence_angle`) **or** stream Scopus/OpenAlex exports in fixed 100–200 row chunks with exact PRISMA conservation (`total == useful + archived + duplicates`), and verify DOIs/retractions before drafting.
- **Tools**:
  - `.agents/skills/epistemic-perspective-engine/scripts/question_matrix_builder.py`
  - `.agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py --from-question-matrix` (Open-API parity with LeapSpace)
  - `.agents/skills/prisma-s-calibration/scripts/chunked_curator.py --mode scopus-chunks`
  - `.agents/skills/source-acquisition-and-doi-gate/scripts/verify_sources.py`
- **Artifacts**: `discovery/01_question_matrix.json`, LeapSpace-ready batch CSV, Open-API `section_batches.json`, chunked `scopus_useful.csv` / `scopus_archived.csv`, `requests/author_pdf_queue.csv`.
- **Human Approval Checkpoint 3 (HCP 3)**: Author approves the deduplicated question matrix (no `>500`-char strings, no unpruned duplicates), confirms retraction/corrigendum dispositions, and completes any institutional PDF fetches from `author_pdf_queue.csv`.

## Stage 4 — Isolated Section Curation & Figure Blueprints
- **Goal**: Ingest question-batch outputs section-by-section, deduplicate DOIs, retain `primary_section` + `cross_section_tags[]`, classify every record by `evidence_role`, `evidence_boundary` (`strict_confirmed` | `adjacent_context` | `opposite_question_exclude`), `quality_tier` (`Q1_Q2_verified` | `Q3_Q4_flagged` | `predatory_or_retracted_blocked`), `internal_contradiction_flag`, and `control_equivalence_gap`, and generate stateless mechanism-clustered drafting packets (`discovery/packets/`).
- **Tools**:
  - `.agents/skills/prisma-s-calibration/scripts/chunked_curator.py --mode section-batches`
  - `.agents/skills/prisma-s-calibration/scripts/chunked_curator.py --mode section-packet` (capped `<=10`-line continuity + allow-list)
- **Artifacts**: Per-section CSV & Markdown curation tables (`discovery/sections/section_<id>.csv/.md`), unified `master_reference_pool.csv/.json`, `discovery/packets/packet_<id>.md`, and `figure_blueprints_template.md` (manual author figure creation only — **no AI image generation**).
- **Human Approval Checkpoint 4 (HCP 4)**: Author reviews per-section curation tables, resolves any `Q3_Q4_flagged` or contradiction/control-gap rows, and approves manual conceptual figure blueprints.

## Stage 5 — Isolated Section Drafting with Author-Year Tags & Live Output Check
- **Goal**: Draft one section at a time using strictly verified claims from that section's isolated packet (`discovery/packets/`) and `master_reference_pool`, citing inline author-year tags (e.g., `(Smith et al., 2016)`, `Smith et al. (2016)`) or `[@citekey]` slots. Verify every quantitative table/statistic, software version, seed, and identifier against live computational output.
- **Tools**:
  - `.agents/skills/grounded-humanizer-and-linter/scripts/verify_author_year_refs.py`
  - `.agents/skills/grounded-humanizer-and-linter/scripts/lint_manuscript.py --strict`
  - `.agents/skills/stats-meta-reconciler/scripts/check_effect_parity.py`
  - `.agents/skills/stats-meta-reconciler/scripts/verify_compute_outputs.py`
- **Artifacts**: Drafted section Markdown/QMD files, parity reports, compute-output verification reports, and live citation verification reports.
- **Human Approval Checkpoint 5 (HCP 5)**: Author verifies prose voice, thesis ownership (anti-ghostwriting check), numeric/identifier parity against live outputs, and zero unmatched/retracted/opposite-question citations.

## Stage 6 — Two-Tier Audit & Manual Mendeley Handoff
- **Goal**: Run final two-tier verification (Tier 1: deterministic `verify_author_year_refs.py` + `preflight_check.py --article-type`; Tier 2: read-only `adversarial-review-board` scoring `>=8.0/10` overall and `>=7.0/10` per axis) and emit `mendeley_binding_checklist.csv` in appearance order for manual Mendeley insertion in Word.
- **Tools**:
  - `.agents/skills/grounded-humanizer-and-linter/scripts/verify_author_year_refs.py --out-mendeley-csv`
  - `.agents/skills/publisher-compiler/scripts/preflight_check.py`
  - `.agents/skills/adversarial-review-board/scripts/score_review_gate.py`
- **Artifacts**: `mendeley_binding_checklist.csv` (`appearance_order,author_year_tag,doi,doi_url,title,journal,year,evidence_boundary,correction_flag`), `reviews/scorecard.json`, preflight report, and clean `.docx` draft ready for manual Mendeley field binding.
- **Human Approval Checkpoint 6 (HCP 6)**: Author signs off on the Review Board scorecard, inserts verified Mendeley citations in Word using `mendeley_binding_checklist.csv`, checks AI-use disclosure, and authorizes submission.
