#!/usr/bin/env python3
"""Stdlib SQLite FTS5/BM25 local PDF & text passage indexer for Codex/ChatGPT workflows."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import zlib
from pathlib import Path

STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)
PDF_TEXT_RE = re.compile(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)")


def _decode_pdf_strings(chunk: bytes) -> str:
    text = chunk.decode("latin-1", errors="replace")
    parts = PDF_TEXT_RE.findall(text)
    if parts:
        cleaned = [
            p.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\")
            for p in parts
        ]
        return " ".join(s.strip() for s in cleaned if s.strip())
    # Fallback for plain-text PDF fixtures or uncompressed streams
    ascii_runs = re.findall(r"[A-Za-z0-9][A-Za-z0-9 ,.;:()\-_/]{4,}", text)
    return " ".join(ascii_runs)


def extract_pdf_pages(pdf_path: Path) -> list[tuple[int, str]]:
    raw = pdf_path.read_bytes()
    pages: list[str] = []

    streams = STREAM_RE.findall(raw)
    if streams:
        for stream in streams:
            candidate = stream
            try:
                candidate = zlib.decompress(stream)
            except zlib.error:
                pass
            extracted = _decode_pdf_strings(candidate)
            if extracted:
                pages.append(extracted)

    if not pages:
        fallback = _decode_pdf_strings(raw)
        if fallback:
            pages.append(fallback)

    return [(idx + 1, content) for idx, content in enumerate(pages)]


def extract_text_pages(text_path: Path) -> list[tuple[int, str]]:
    raw = text_path.read_text(encoding="utf-8", errors="replace")
    chunks = raw.split("\f")
    return [
        (idx + 1, chunk.strip())
        for idx, chunk in enumerate(chunks)
        if chunk.strip()
    ]


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(
            file_path UNINDEXED,
            page_number UNINDEXED,
            content,
            tokenize='porter unicode61'
        )
        """
    )
    conn.commit()


def index_directory(corpus_dir: Path, db_path: Path) -> int:
    if not corpus_dir.is_dir():
        raise FileNotFoundError(f"Corpus directory not found: {corpus_dir}")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    try:
        init_db(conn)
        conn.execute("DELETE FROM passages")
        indexed_pages = 0
        for path in sorted(corpus_dir.rglob("*")):
            if not path.is_file():
                continue
            suffix = path.suffix.lower()
            if suffix == ".pdf":
                pages = extract_pdf_pages(path)
            elif suffix in {".txt", ".md"}:
                pages = extract_text_pages(path)
            else:
                continue

            rel_path = path.as_posix()
            for page_num, content in pages:
                conn.execute(
                    "INSERT INTO passages (file_path, page_number, content) VALUES (?, ?, ?)",
                    (rel_path, page_num, content),
                )
                indexed_pages += 1
        conn.commit()
        return indexed_pages
    finally:
        conn.close()


def search_corpus(db_path: Path, query: str, limit: int) -> list[dict[str, object]]:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite FTS5 database not found: {db_path}")

    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            """
            SELECT
                file_path,
                page_number,
                bm25(passages) AS bm25_score,
                snippet(passages, 2, '[', ']', '...', 24) AS snippet
            FROM passages
            WHERE passages MATCH ?
            ORDER BY bm25_score ASC
            LIMIT ?
            """,
            (query, limit),
        ).fetchall()
        return [
            {
                "file_path": row[0],
                "page_number": int(row[1]),
                "bm25_score": round(float(row[2]), 6),
                "snippet": row[3],
            }
            for row in rows
        ]
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="corpus_search.py",
        description="SQLite FTS5/BM25 local PDF and text passage indexer returning page numbers and file paths.",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=Path("state/corpus.sqlite"),
        help="Path to SQLite FTS5 index database (default: state/corpus.sqlite).",
    )
    parser.add_argument(
        "--index",
        type=Path,
        default=None,
        help="Directory of local PDF/txt/md files to index.",
    )
    parser.add_argument(
        "--query",
        type=str,
        default=None,
        help="FTS5 search query string.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Maximum number of ranked passages to return (default: 10).",
    )
    args = parser.parse_args(argv)

    if args.index is None and args.query is None:
        parser.error("Provide at least --index <dir> or --query <terms>.")

    try:
        if args.index is not None:
            count = index_directory(args.index, args.db)
            print(json.dumps({"indexed_pages": count, "db": args.db.as_posix()}))

        if args.query is not None:
            hits = search_corpus(args.db, args.query, args.limit)
            print(json.dumps({"query": args.query, "hits": hits}, indent=2))
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
