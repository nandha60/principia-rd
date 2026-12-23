# OpenAI Codex Cloud & ChatGPT Projects Adapter (`principia-rd-kernel`)

This adapter documents how to run `principia-rd-kernel` in **Codex Cloud**, **Codex CLI**, and **ChatGPT Business / Projects**.

## 1. Plugin & Constitution Discovery
- Codex / ChatGPT Business discovers the kernel via `.agents/plugins/marketplace.json` (`name: "principia-rd-kernel"`).
- `AGENTS.md` at the repository root is loaded as the governing R&D constitution.
- All skills live under `.agents/skills/<skill-name>/SKILL.md`.

## 2. Local FTS5 / BM25 Passage Search (`scripts/corpus_search.py`)
When working in Codex or ChatGPT Projects with local `T2_FULLTEXT_LOCAL` PDFs or text extracts, build a deterministic SQLite FTS5 index and query passages with exact file paths and page numbers:

```bash
# Index a directory of local PDFs / text files
python3 scripts/corpus_search.py --index data/papers --db state/corpus.sqlite

# Search with BM25 ranking
python3 scripts/corpus_search.py --query "bayesian optimization" --db state/corpus.sqlite --limit 5
```

Every returned passage includes `file_path`, `page_number`, `bm25_score`, and `snippet` for direct citation in `evidence/ledger.json`.

## 3. Trial Exit & Cross-Runtime Handoff
Before exiting a ChatGPT Business trial or switching runtimes, invoke `session-checkpoint-handoff` to run the Zero-Residence check and generate `ACTIVE_RESUME.md` (`<1,500` tokens).
