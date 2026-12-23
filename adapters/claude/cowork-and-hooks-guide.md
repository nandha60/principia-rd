# Claude Code & Claude Cowork Adapter (`principia-rd-kernel`)

This adapter documents how to run `principia-rd-kernel` in **Claude Code** and **Claude Cowork** (GUI-first workflows).

## 1. Plugin & Hook Integration
- Claude Code / Cowork loads `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` (`name: "principia-rd-kernel"`).
- `hooks.json` enforces:
  - `SessionStart`: `python3 ./scripts/validate_kernel.py --quiet-check`
  - `PreToolUse`: `python3 ./scripts/validate_kernel.py --guard-immutable` (blocks writes to `data/raw/` and `metadata-lock.yaml` / `memory/semantic/metadata-lock.yaml`).

## 2. Read-Only Review Board (`allowed-tools` Profiles)
When running an independent Review Board pass in Claude Code or Cowork, restrict the reviewer agent to a read-only `allowed-tools` profile:

```yaml
review_board_profile:
  allowed-tools:
    - Read
    - Grep
    - Glob
  disallowed-tools:
    - Write
    - Edit
    - MultiEdit
    - Bash
```

This guarantees the Review Board can inspect `evidence/ledger.json`, `synthesis/perspective_matrix.json`, and manuscript drafts without mutating workspace state.

## 3. GUI-First Claude Cowork Workflows
1. Open the repository folder in Claude Cowork and verify `SessionStart` passes.
2. Start new projects with `setup-principia` (5-question plain-language intake).
3. Track multi-step tasks via `coordinator-state-bus` (`state/handoff_queue.jsonl`) and generate `ACTIVE_RESUME.md` via `session-checkpoint-handoff` before switching accounts or tools.
