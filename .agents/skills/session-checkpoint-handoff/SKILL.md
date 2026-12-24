---
name: session-checkpoint-handoff
description: Performs a Zero-Residence check and generates a compact ACTIVE_RESUME.md (<1,500 tokens) checkpoint for switching Google accounts on quota limits, exiting ChatGPT Business trials, or migrating across Gemini, Codex, and Claude. Do NOT use this skill for routine mid-task Sub/Nano ticket routing or initial project intake.
---

# `session-checkpoint-handoff` — Zero-Residence & Cross-Platform Resume

## Purpose
Enable lossless, vendor-neutral session handoffs across accounts and agent runtimes (Antigravity/Gemini, Codex/ChatGPT Business, Claude Code/Cowork) without leaving untracked state or leaking credentials.

## 1. Zero-Residence Check
Before generating a handoff checkpoint, run these deterministic checks:
1. **Kernel integrity**: Run `python3 scripts/validate_kernel.py` and confirm exit code `0`.
2. **Immutability verification**: Confirm `data/raw/` and `metadata-lock.yaml` (or `memory/semantic/metadata-lock.yaml`) are untouched (`git status`).
3. **Zero secret residence**: Scan working files to ensure no API keys, OAuth tokens, `.env` secrets, or personal account identifiers are written into tracked files or `ACTIVE_RESUME.md`.
4. **Ledger & queue flush**: Confirm all completed `Sub`/`Nano` results are appended to `synthesis/evidence_ledger.jsonl` and `state/handoff_queue.jsonl`.

## 2. `ACTIVE_RESUME.md` Generator (<1,500 Tokens)
Write `memory/working/ACTIVE_RESUME.md` (or repo root `ACTIVE_RESUME.md` for cross-runtime handoffs; strictly **under 1,500 tokens** / ~1,000 words) with exactly these sections:

```markdown
# ACTIVE_RESUME

- **Timestamp (UTC)**: <ISO-8601>
- **Handoff Reason**: <quota-limit | trial-exit | runtime-switch>
- **Target Runtime**: <gemini-antigravity | codex | claude-code>
- **Git Branch / HEAD**: <branch> @ <short-sha>
- **Kernel Validator**: PASS (`python3 scripts/validate_kernel.py`)

## Active Objective
<1-3 sentences stating the exact scientific/R&D goal.>

## Completed & Locked State
- Evidence ledger entries: <count and latest ev-ID>
- Handoff queue latest ticket: <tkt-ID and status>
- Immutable paths verified: `data/raw/`, `metadata-lock.yaml`

## Open Hypotheses & Blockers
- <Concise bullet list with provenance tiers T1-T4>

## Immediate Next Step (First Command / Action)
1. Run `python3 scripts/validate_kernel.py`
2. <Exact next bounded Main -> Sub -> Nano action>
```

## 3. Cross-Platform Rehydration Protocol
When resuming in a new Google account, Codex session, or Claude Code/Cowork workspace:
1. Read `AGENTS.md` and `ACTIVE_RESUME.md` first.
2. Run `python3 scripts/validate_kernel.py`.
3. Resume directly from the `Immediate Next Step` without re-running intake (`setup-principia`).
