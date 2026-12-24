---
name: coordinator-state-bus
description: Orchestrates Main -> Sub -> Nano task routing, append-only state/handoff_queue.jsonl tickets, batched human questions, and mid-pipeline upstream re-entry triggers in Principia R&D projects. Do NOT use this skill for initial workspace onboarding/intake or for executing single-domain laboratory, statistical, or literature tasks directly.
---

# `coordinator-state-bus` — Multi-Tier Routing & Handoff Bus

## Purpose
Coordinate non-trivial R&D workflows across `Main -> Sub -> Nano` tiers with deterministic, auditable state transitions.

## 1. `Main -> Sub -> Nano` Routing Rules
- **Main (Orchestrator)**:
  - Owns problem framing, hypothesis tree, phase transitions, cross-check synthesis, and final sign-off.
  - Never performs bulk file linting, raw hash checks, or repetitive formatting directly; delegates those to `Nano`.
- **Sub (Domain Specialist)**:
  - Executes bounded analytical, experimental, modeling, or literature synthesis tasks against explicit input/output contracts.
  - Must tag every output claim with a provenance tier (`T1`–`T4`; `T5` prohibited in deliverables) and Pandoc citekeys (`[@authorYYYYkeyword]`).
- **Nano (Atomic Worker / Verifier)**:
  - Executes single-purpose deterministic checks: JSON/YAML schema validation, unit consistency, SHA-256 verification, citekey checks, and immutable-path guards.
  - Returns pass/fail with exact diagnostic locations.

## 2. Append-Only `state/handoff_queue.jsonl` Tickets
All delegations, completions, and re-entries MUST be appended as single-line JSON objects to `state/handoff_queue.jsonl`. Never edit or delete existing lines (ACE delta-only semantics).

Required ticket fields:
```json
{
  "ticket_id": "tkt-0001",
  "timestamp": "2026-01-01T00:00:00Z",
  "from_tier": "Main",
  "to_tier": "Sub",
  "task": "Bounded task description",
  "inputs": ["data/raw/sample.csv"],
  "expected_outputs": ["synthesis/evidence_ledger.jsonl"],
  "status": "queued",
  "provenance_tier": "T1",
  "supersedes": null
}
```
Allowed `status` values: `queued | in_progress | completed | blocked | superseded | reentry`.

## 3. Batched Human Questions
- Accumulate non-blocking clarifications, parameter choices, and review items during a phase and present them to the user as **one batched prompt** at the phase boundary.
- Interrupt immediately only for:
  1. Blocking kernel or immutability violations (`data/raw/` or `metadata-lock.yaml` conflicts).
  2. Irreversible external actions or missing required credentials.
  3. Falsified core hypotheses requiring scope re-framing.

## 4. Mid-Pipeline Upstream Re-Entry Triggers
A downstream `Sub` or `Nano` worker MUST trigger upstream re-entry to `Main` (appending a ticket with `"status": "reentry"`) whenever any of the following occur:
- **Empirical falsification**: A `T1` reproduced computation contradicts an active `Main` hypothesis or parameter assumption.
- **Authoritative conflict**: Newly retrieved `T2` peer-reviewed/standard evidence invalidates a prior design constraint.
- **Provenance or schema drift**: Required `T1`–`T4` provenance is missing, `T5` speculation appears in a deliverable, or `python3 scripts/validate_kernel.py` fails.
- **Immutability breach attempt**: Any step attempts to mutate `data/raw/` or `memory/semantic/metadata-lock.yaml`.

On re-entry, `Main` must record the falsified/superseded claim in `synthesis/evidence_ledger.jsonl` via an ACE delta entry before re-planning.
