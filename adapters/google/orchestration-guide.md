# Antigravity / Google Orchestration Guide (`principia-rd-kernel`)

This adapter maps the Principia R&D `Main -> Sub -> Nano` architecture (`AGENTS.md`) to Antigravity's native orchestration primitives.

## 1. Native Subagent Delegation (`Main -> Sub -> Nano`)
- **Main (Orchestrator)**: Runs in the primary conversation, owns `state/handoff_queue.jsonl`, `evidence/ledger.json`, and `synthesis/perspective_matrix.json`.
- **Sub (Domain Specialists)**: Defined via `define_subagent` / `invoke_subagent` using blueprints in `adapters/google/subagent-blueprints.json` (`literature-ingestor`, `epistemic-synthesizer`, `review-board-auditor`). Always use `workspace: "inherit"` in remote environments.
- **Nano (Atomic Verifiers)**: Run deterministic CLI checks (`scripts/validate_kernel.py`, `verify_sources.py`, `ingest_exports.py`, `corpus_search.py`) via `run_command`.

## 2. Asynchronous Background Tasks
- Long-running computations or indexing jobs (`scripts/corpus_search.py --index ...`) run asynchronously via `run_command`.
- Antigravity wakes the `Main` orchestrator reactively upon task completion; do not poll in a loop.

## 3. Scheduled DOI & Retraction Checks (`create_trigger`)
- Use `create_trigger` (`schedule_type: "cron"`, e.g. weekly `0 9 * * 1`) to run `verify_sources.py` and check `requests/author_pdf_queue.csv` or Crossref/Retraction Watch updates for active `T2`/`T4` DOIs.
- Append any retraction or status change to `evidence/ledger.json` with `"operation": "retract"` or `"status": "falsified"`.

## 4. NotebookLM Deep-Read Checkpoints
- Export verified `T2_FULLTEXT_LOCAL` sources and `synthesis/perspective_matrix.json` to a NotebookLM checkpoint bundle before major phase transitions.
- Record NotebookLM synthesis outputs as `T3` internal technical notes until every cited claim is traced back to a `T1`/`T2` anchor in `evidence/ledger.json`.
