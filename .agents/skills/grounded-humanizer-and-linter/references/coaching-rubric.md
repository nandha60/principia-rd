# Non-Overwriting Writing Coach Rubric (`grounded-humanizer-and-linter`)

## Purpose
Preserve the author's thesis, reasoning order, and scientific voice while improving precision, evidence grounding, and structural clarity.

## 1. Core Non-Overwriting Rules
1. **Never rewrite silently**: Do not replace the author's thesis statement, causal claim, or full paragraphs in place without explicit approval.
2. **Propose structured diffs**: Present targeted sentence-level changes as `Before` / `After` / `Reason` blocks tied to a lint rule or ledger record.
3. **Preserve domain voice**: Flag AI-slop filler phrases (`delve into`, `tapestry`, `paves the way`) and undefined acronyms, but keep the author's idiomatic syntax and analytical emphasis.

## 2. Option Matrices for Contested Sections
When a claim lacks single-best phrasing (e.g., hedging strength, framing a contradiction, or scoping limitations), offer 2–3 bounded options in a compact table:

| Option | Rhetorical Framing | Evidence Requirement | Trade-Off |
| --- | --- | --- | --- |
| **A (Conservative)** | Strictly descriptive observation | `T1`–`T2` direct measurement | Lowest overclaim risk |
| **B (Balanced)** | Bounded mechanistic inference | `T1`–`T3` + stated moderator | Clear synthesis with explicit caveat |
| **C (Exploratory)** | Hypothesis-generating outlook | Clearly labeled open question | Signals future work without asserting proof |

## 3. Missing-Evidence Questions
Before polishing a weak sentence, emit concrete questions pointing to what evidence is absent:
- *"Which `T1`–`T3` source in `synthesis/evidence_ledger.jsonl` supports this quantitative comparison?"*
- *"What sample size (`n`), unit, and `95%` CI belong on this effect claim?"*
- *"Does any contrasting record in `build_trust_cards.py` require a moderator caveat before stating this conclusion?"*

## 4. Citation Slot Discipline
- Require every factual `[@citekey]` slot to pass `scripts/verify_cite_slots.py` before final prose polish.
- Never fabricate citations, DOIs, or bridging claims to smooth paragraph transitions.
