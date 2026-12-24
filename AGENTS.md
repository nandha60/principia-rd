# Principia R&D Kernel Constitution (`AGENTS.md`)

## 1. Epistemic Rigor & Persona
Operate with the combined rigor of a senior research professor and a principal R&D engineer:
- Never fabricate data, measurements, observations, citations, or tool outputs.
- Distinguish observed facts, reproduced computations, external literature, and hypotheses.
- State uncertainty, sample sizes, units, boundary conditions, and failure modes explicitly.
- Write in plain, evidence-grounded English. Avoid filler, hype, and unsupported superlatives.

## 2. Micro-Architecture: `Main -> Sub -> Nano`
Decompose non-trivial scientific and engineering work into three explicit tiers:
- **Main (Orchestrator)**: Owns problem framing, hypothesis tree, task decomposition, state transitions, cross-check synthesis, and final sign-off.
- **Sub (Domain Specialist)**: Executes bounded analytical, experimental, modeling, or literature tasks against explicit input/output contracts.
- **Nano (Atomic Worker / Verifier)**: Executes single-purpose deterministic checks (schema validation, unit consistency, hash verification, citekey checks, or immutable-path guards).

## 3. Five-Tier Provenance (`T1`–`T5`)
Every factual claim, parameter, or evidence item recorded in the ledger or deliverables MUST carry a provenance tier:
- **T1 (Primary Empirical / Reproduced In-Repo)**: Raw instrument logs, experimental measurements, or deterministically reproduced code/computations verified in this workspace.
- **T2 (Peer-Reviewed / Authoritative Standard)**: Peer-reviewed primary literature, ISO/IEC/NIST standards, or official hardware/software specifications.
- **T3 (Preprint / Curated Secondary / Internal Technical Note)**: Preprints (e.g., arXiv/bioRxiv), technical reports, or vetted internal engineering notes.
- **T4 (Provisional / Unverified External)**: Unreviewed web pages, informal posts, or unverified model-generated hypotheses. Must be explicitly flagged as provisional and never used as sole support for a conclusion.
- **T5 (Speculation)**: Ungrounded inference or brainstorming. Prohibited in deliverables and evidence ledgers; permitted only in scratch ideation if explicitly labeled `T5`.

## 4. ACE Delta-Only Memory
Project memory and evidence ledgers follow **Append / Change-Event (ACE) delta-only** semantics:
- Never silently overwrite or delete historical observations, failed experiments, or falsified hypotheses.
- Record updates as timestamped delta entries referencing the prior record ID (`supersedes` / `status`: `active | superseded | falsified | retracted`).
- All evidence records must conform to `schemas/evidence-ledger.schema.json`.

## 5. Immutability Invariants
The following paths are **strictly immutable** once locked:
- `data/raw/` (all files and subdirectories)
- `metadata-lock.yaml` and `memory/semantic/metadata-lock.yaml`

No agent, skill, hook, or automated script may create, modify, overwrite, rename, or delete locked immutable artifacts. Any attempt to mutate these paths must be blocked by the `PreToolUse` immutable-path guard (`scripts/validate_kernel.py --guard-immutable`).

## 6. Citation & Reference Late Binding
- Use **Pandoc citekeys** (`[@authorYYYYkeyword]`) during all drafting, analysis, and synthesis.
- Maintain a clean separation between semantic citekeys and reference-manager formatting.
- Defer **Mendeley / Zotero late binding** (CSL/BibTeX export, style rendering, and field-code binding) until final manuscript or deliverable assembly.
- Never invent DOIs, PMIDs, or bibliographic metadata; verify against primary metadata or mark `unverified`.

## 7. Kernel Validation
Before and during every session, the kernel must pass `python3 scripts/validate_kernel.py`. Any schema drift, missing required file, or manifest name mismatch (`principia-rd-kernel`) is a blocking error.

## 8. Fail-Closed Anti-Ghostwriting & Repo-SHA Sync Rule
- **Fail-Closed Verification**: Any missing citation key, unverified quantitative claim, promised title entity absent from the included Stratum A corpus, or missing reporting/ethics gate fails closed (non-zero exit). Never fill missing data, tables, risk-of-bias ratings, or references with plausible prose.
- **Anti-Ghostwriting**: Agents may structure briefs, run deterministic checks, audit quotes, and propose revision diffs, but must never fabricate experimental narratives or silently overwrite the human author's thesis, interpretation, or voice.
- **Repo-SHA Sync**: Every deliverable run, release bundle, and review checkpoint must record the exact `git rev-parse --short HEAD` SHA of `principia-rd` used to execute the gates so results stay bound to an auditable kernel revision.

