#!/usr/bin/env python3
"""Unified high-scale open-metadata harvester, normalizer, and OA/XML resolver."""

from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

USER_AGENT = "episteme-rd/2.5.1"
DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)
DEPRECATED_UNPAYWALL_SEARCH_RE = re.compile(r"/v2/search(?:\b|/|\?|$)", re.IGNORECASE)
OA_OPEN_VALUES = {"open", "gold", "green", "hybrid", "bronze", "oa", "true"}
BLOCKING_RETRACT_STATUSES = {"retracted", "withdrawn"}
PREPRINT_DOI_PREFIXES = (
    "10.21203/rs.",
    "10.20944/preprints",
    "10.1101/",
    "10.26434/",
    "10.31219/",
    "10.48550/arxiv",
    "10.2139/ssrn",
)
RIS_LINE_RE = re.compile(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$")
HTML_TAG_RE = re.compile(r"</?[A-Za-z][A-Za-z0-9:-]*(?:\s+[^<>]*)?/?>")
TRAILING_INITIALS_RE = re.compile(r"^[A-Z]{1,4}\.?$")
NOBILIARY_PARTICLES = {"de", "da", "del", "della", "der", "des", "di", "du", "la", "le", "dos", "das", "van", "von", "bin", "ibn", "al", "el"}
VALID_SOURCE_PROVENANCE = {"db_search", "backward_snowball", "forward_snowball", "author_seed"}
VALID_LIVE_SOURCES = ("auto", "openalex", "europepmc", "arxiv", "crossref")
REVIEW_TYPE_TOKENS = {
    "review", "systematic-review", "systematic_review", "scoping-review",
    "scoping_review", "narrative-review", "narrative_review", "critical-review",
    "critical_review", "meta-analysis", "meta_analysis", "bibliometric", "overview",
}
REVIEW_TITLE_RE = re.compile(
    r"\b(systematic review|scoping review|narrative review|critical review|"
    r"meta[\s-]analysis|bibliometric|review of|overview of)\b",
    re.IGNORECASE,
)


def clean_html_text(raw: Any) -> str:
    """Iteratively unescape HTML entities (handles double-escaped &lt;i&gt;) and strip markup tags."""
    if raw is None:
        return ""
    out = str(raw)
    for _ in range(3):
        unescaped = html.unescape(out)
        if unescaped == out:
            break
        out = unescaped
    out = HTML_TAG_RE.sub(" ", out)
    out = out.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", out).strip()


def normalize_doi(raw: str) -> str:
    return DOI_PREFIX_RE.sub("", raw.strip()).strip().lower()


def normalize_title(raw: str) -> str:
    cleaned = clean_html_text(raw)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", cleaned.lower())).strip()


def _is_preprint_rec(rec: dict[str, Any], doi: str) -> bool:
    if rec.get("is_preprint") is True or str(rec.get("is_preprint") or "").lower() in {"true", "1", "yes"}:
        return True
    if doi and any(doi.startswith(p) for p in PREPRINT_DOI_PREFIXES):
        return True
    st = str(rec.get("study_type") or rec.get("type") or "").lower()
    if "preprint" in st:
        return True
    pub_types = (rec.get("pubTypeList") or {}).get("pubType") or []
    if isinstance(pub_types, list) and any("preprint" in str(pt).lower() for pt in pub_types):
        return True
    return False


def _author_display_from_dict(item: dict[str, Any]) -> str:
    if isinstance(item.get("lastName"), str) and item["lastName"].strip():
        ln = clean_html_text(item["lastName"])
        initials = clean_html_text(item.get("initials") or item.get("firstName") or "")
        return f"{ln}, {initials}" if initials else ln
    nested = item.get("author")
    if isinstance(nested, dict) and isinstance(nested.get("display_name"), str):
        return clean_html_text(nested["display_name"])
    for k in ("fullName", "display_name", "name", "family"):
        if isinstance(item.get(k), str) and item[k].strip():
            return clean_html_text(item[k])
    return ""


def _extract_first_author(rec: dict[str, Any]) -> str:
    for key in ("first_author", "author"):
        val = rec.get(key)
        if isinstance(val, str) and val.strip():
            first = re.split(r";|\band\b", clean_html_text(val), maxsplit=1)[0].strip()
            return first
    authors = rec.get("authors") or rec.get("authors_list") or rec.get("authorships") or []
    if isinstance(authors, list) and authors:
        item = authors[0]
        if isinstance(item, str) and item.strip():
            return clean_html_text(item)
        if isinstance(item, dict):
            return _author_display_from_dict(item)
    return ""


def extract_surname_display(author_str: str) -> str:
    """Extract readable surname from 'Surname, First', 'Kumari S', 'Hashem AS', or 'First de la Last'."""
    cleaned = clean_html_text(author_str)
    if not cleaned:
        return ""
    if "," in cleaned:
        return cleaned.split(",", 1)[0].strip()
    tokens = [t.strip(".,;") for t in cleaned.split() if t.strip(".,;")]
    if not tokens:
        return ""
    if len(tokens) == 1:
        return tokens[0]
    # Europe PMC surname-first style: "Kumari S", "Hashem AS", "Lemus de la Cruz M"
    if TRAILING_INITIALS_RE.match(tokens[-1]):
        # Walk backwards skipping trailing 1-4 uppercase initial tokens
        end = len(tokens)
        while end > 1 and TRAILING_INITIALS_RE.match(tokens[end - 1]):
            end -= 1
        prefix = tokens[:end]
        if prefix and any(any(ch.islower() for ch in tok) for tok in prefix):
            return " ".join(prefix)
    # Western style: "First [de/da/van/von/...] Last"
    idx = len(tokens) - 1
    while idx > 1 and tokens[idx - 1].lower() in NOBILIARY_PARTICLES:
        idx -= 1
    return " ".join(tokens[idx:])


def _extract_surname(author_str: str) -> str:
    import unicodedata
    surname = extract_surname_display(author_str)
    if not surname:
        return "anon"
    folded = surname.replace("ı", "i").replace("İ", "I")
    folded = "".join(
        ch for ch in unicodedata.normalize("NFKD", folded) if not unicodedata.combining(ch)
    )
    slug = re.sub(r"[^a-z0-9]", "", folded.lower())
    return slug or "anon"


def _extract_pmid(rec: dict[str, Any]) -> str:
    raw = str(rec.get("pmid") or (rec.get("ids") or {}).get("pmid") or "").strip()
    if not raw:
        return ""
    return re.sub(r"^https?://pubmed\.ncbi\.nlm\.nih\.gov/", "", raw, flags=re.IGNORECASE).strip("/").lower()


def _extract_authors_list(rec: dict[str, Any]) -> list[str]:
    out: list[str] = []
    authors = rec.get("authors_list") or rec.get("authors") or rec.get("authorships") or []
    if isinstance(authors, str) and authors.strip():
        return [clean_html_text(a) for a in re.split(r";|\band\b", authors) if clean_html_text(a)]
    if isinstance(authors, list):
        for item in authors:
            if isinstance(item, str) and item.strip():
                out.append(clean_html_text(item))
            elif isinstance(item, dict):
                disp = _author_display_from_dict(item)
                if disp:
                    out.append(disp)
    if not out:
        fa = _extract_first_author(rec)
        if fa:
            out.append(fa)
    return out


def _make_citekey(first_author: str, year: int, title: str, used: set[str]) -> str:
    surname = _extract_surname(first_author)
    yr = str(year) if year > 0 else "nd"
    words = [w for w in re.findall(r"[a-z0-9]+", clean_html_text(title).lower()) if w not in {"the", "a", "an", "of", "in", "on", "for", "and", "to", "with"}]
    kw = words[0][:14] if words else "study"
    base = f"{surname}{yr}{kw}"
    key = base
    idx = 1
    while key.lower() in used:
        idx += 1
        key = f"{base}_{idx}"
    used.add(key.lower())
    return key


def compile_query_matrix(matrix_path: Path) -> dict[str, Any]:
    """Parse structured facet blocks from 01_query_matrix.json and compile PRISMA-S Boolean queries."""
    if not matrix_path.is_file():
        raise FileNotFoundError(f"Query matrix file not found: {matrix_path}")
    data = json.loads(matrix_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Query matrix JSON must be an object.")
    facets = data.get("facets") if isinstance(data.get("facets"), dict) else data
    required_keys = ("population_target", "intervention_platform", "outcome_context")
    groups: list[str] = []
    normalized_facets: dict[str, list[str]] = {}
    for key in (*required_keys, "exclusion_terms"):
        raw = facets.get(key)
        if raw is None:
            terms: list[str] = []
        elif isinstance(raw, list):
            terms = [str(t).strip() for t in raw if str(t).strip()]
        elif isinstance(raw, str):
            terms = [t.strip() for t in re.split(r"[;,|]", raw) if t.strip()]
        else:
            raise ValueError(f"Facet '{key}' must be a list or string.")
        normalized_facets[key] = terms
        if key in required_keys and terms:
            quoted = [f'"{t}"' if " " in t else t for t in terms]
            groups.append("(" + " OR ".join(quoted) + ")")
    if not groups:
        raise ValueError("Query matrix must populate at least one facet block (population_target, intervention_platform, or outcome_context).")
    boolean_query = " AND ".join(groups)
    excl = normalized_facets.get("exclusion_terms") or []
    if excl:
        ex_q = [f'"{t}"' if " " in t else t for t in excl]
        boolean_query += " NOT (" + " OR ".join(ex_q) + ")"
    search_terms = " ".join(
        t
        for key in required_keys
        for t in normalized_facets.get(key, [])[:3]
    )
    return {
        "matrix_path": matrix_path.as_posix(),
        "facets": normalized_facets,
        "compiled_boolean": boolean_query,
        "compiled_search_string": search_terms,
    }


def _is_review_record(rec: dict[str, Any]) -> bool:
    st = str(rec.get("study_type") or rec.get("type") or "").strip().lower().replace(" ", "-")
    if st in REVIEW_TYPE_TOKENS or "review" in st or "meta-analysis" in st:
        return True
    return bool(REVIEW_TITLE_RE.search(str(rec.get("title") or "")))


def _escape_bib(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("{", "").replace("}", "").strip())


def render_bibtex(records: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for rec in records:
        if rec.get("is_retracted") or rec.get("stratum") == "excluded_retracted":
            continue
        citekey = rec.get("citekey") or rec.get("record_id")
        if not citekey:
            continue
        authors = rec.get("authors_list") or ([rec["first_author"]] if rec.get("first_author") else [])
        author_field = " and ".join(_escape_bib(a) for a in authors) if authors else "Unknown"
        title_field = _escape_bib(str(rec.get("title") or "Untitled"))
        year_field = str(rec.get("year") or "")
        doi_field = str(rec.get("doi") or "")
        venue_field = _escape_bib(str(rec.get("journal") or rec.get("venue") or ""))
        lines.append(f"@article{{{citekey},")
        lines.append(f"  author = {{{author_field}}},")
        lines.append(f"  title = {{{title_field}}},")
        if venue_field:
            lines.append(f"  journal = {{{venue_field}}},")
        if year_field and year_field != "0":
            lines.append(f"  year = {{{year_field}}},")
        if doi_field:
            lines.append(f"  doi = {{{doi_field}}},")
        lines.append("}")
        lines.append("")
    return "\n".join(lines).rstrip() + ("\n" if lines else "")


def _load_checkpoint(checkpoint_path: Path | None) -> dict[str, Any]:
    if checkpoint_path is None or not checkpoint_path.is_file():
        return {"cursor": "*", "pages_fetched": 0, "records_fetched": 0}
    try:
        data = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "cursor": str(data.get("cursor") or "*"),
                "pages_fetched": _safe_int(data.get("pages_fetched"), 0),
                "records_fetched": _safe_int(data.get("records_fetched"), 0),
            }
    except (json.JSONDecodeError, OSError):
        pass
    return {"cursor": "*", "pages_fetched": 0, "records_fetched": 0}


def _save_checkpoint(checkpoint_path: Path | None, state: dict[str, Any]) -> None:
    if checkpoint_path is None:
        return
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(state)
    payload["last_updated_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    checkpoint_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def assert_unpaywall_url_allowed(url: str) -> None:
    if DEPRECATED_UNPAYWALL_SEARCH_RE.search(url):
        raise ValueError(
            f"Blocked deprecated Unpaywall endpoint '{url}': /v2/search is disallowed; use DOI lookup /v2/<doi>."
        )


def _extract_observed_orcids(rec: dict[str, Any]) -> int:
    explicit = rec.get("observed_orcids")
    if isinstance(explicit, int) and not isinstance(explicit, bool):
        return max(0, explicit)
    if isinstance(explicit, list):
        return len({str(x).strip().lower() for x in explicit if str(x).strip()})

    orcids: set[str] = set()
    for author in rec.get("authors") or rec.get("authorships") or []:
        if not isinstance(author, dict):
            continue
        val = author.get("orcid")
        if isinstance(val, str) and val.strip():
            orcids.add(val.strip().lower())
        nested = author.get("author")
        if isinstance(nested, dict) and isinstance(nested.get("orcid"), str):
            orcids.add(nested["author"]["orcid"].strip().lower())
    return len(orcids)


def _is_retracted(rec: dict[str, Any]) -> bool:
    if rec.get("is_retracted") is True or rec.get("retracted") is True or rec.get("withdrawn") is True:
        return True
    for k in ("status", "editorial_status", "retraction_status", "editorial_notice"):
        val = str(rec.get(k) or "").strip().lower().replace("-", "_").replace(" ", "_")
        if val in BLOCKING_RETRACT_STATUSES:
            return True
    return False


def _safe_int(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or val is None or str(val).strip() == "":
        return default
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return default


def _reconstruct_abstract(inverted_index: Any) -> str:
    if not isinstance(inverted_index, dict) or not inverted_index:
        return ""
    pos_map: dict[int, str] = {}
    for word, positions in inverted_index.items():
        if not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int) and pos >= 0:
                pos_map[pos] = str(word)
    if not pos_map:
        return ""
    return " ".join(pos_map[i] for i in sorted(pos_map))


def _normalize_concepts(rec: dict[str, Any]) -> list[str]:
    items: list[str] = []
    seen: set[str] = set()
    for field in ("concepts", "keywords"):
        raw = rec.get(field)
        if raw is None:
            continue
        if isinstance(raw, str):
            candidates = [part.strip() for part in re.split(r"[;,|]", raw) if part.strip()]
        elif isinstance(raw, list):
            candidates = []
            for elem in raw:
                if isinstance(elem, dict):
                    label = elem.get("display_name") or elem.get("name") or ""
                else:
                    label = str(elem)
                if label.strip():
                    candidates.append(label.strip())
        else:
            candidates = []
        for label in candidates:
            norm = re.sub(r"\s+", " ", label.strip().lower())
            if norm and norm not in seen:
                seen.add(norm)
                items.append(norm)
    return items


def _normalize_references(rec: dict[str, Any]) -> list[str]:
    raw = rec.get("references")
    if raw is None:
        raw = rec.get("referenced_works")
    if isinstance(raw, str):
        parts = [p.strip() for p in re.split(r"[;,|]", raw) if p.strip()]
    elif isinstance(raw, list):
        parts = [str(p).strip() for p in raw if str(p).strip()]
    else:
        parts = []
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        norm = normalize_doi(p) if ("10." in p or "doi" in p.lower()) else p.lower()
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def _normalize_oa_status(rec: dict[str, Any], has_fulltext_url: bool) -> tuple[str, bool]:
    raw = rec.get("oa_status")
    is_oa_flag = rec.get("is_oa")
    if isinstance(raw, str) and raw.strip():
        low = raw.strip().lower()
        is_open = low in OA_OPEN_VALUES or bool(is_oa_flag) or has_fulltext_url
        return low, is_open
    if isinstance(raw, bool):
        is_open = raw or bool(is_oa_flag) or has_fulltext_url
        return ("open" if is_open else "closed"), is_open
    is_open = bool(is_oa_flag) or has_fulltext_url
    return ("open" if is_open else "closed"), is_open


def _normalize_content_urls(rec: dict[str, Any], xml_url: str, pdf_url: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    raw = rec.get("content_urls")
    if isinstance(raw, list):
        for u in raw:
            s = str(u).strip()
            if s and s not in seen:
                seen.add(s)
                urls.append(s)
    elif isinstance(raw, str) and raw.strip():
        for u in re.split(r"[;,|]", raw):
            s = u.strip()
            if s and s not in seen:
                seen.add(s)
                urls.append(s)
    for u in (xml_url, pdf_url):
        if u and u not in seen:
            seen.add(u)
            urls.append(u)
    return urls


def _fetch_json(url: str, mailto: str, timeout: int = 15, api_key: str = "") -> dict[str, Any]:
    headers = {"User-Agent": f"{USER_AGENT} (mailto:{mailto})"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace").strip()
        except Exception:  # noqa: BLE001
            body = ""
        normalized_body = re.sub(r"\s+", " ", body)
        if exc.code == 429:
            snippet = normalized_body[:1200]
        else:
            snippet = normalized_body[:400]
        hint = ""
        if exc.code == 429 and "openalex.org" in url:
            hint = (
                " | Hint: set OPENALEX_API_KEY (or pass --api-key) for an independent free budget, "
                "or pass --source arxiv / --source crossref / --source europepmc / --source auto with --discipline."
            )
        detail = f" | body: {snippet}" if snippet else ""
        raise RuntimeError(f"HTTP Error {exc.code}: {exc.reason} ({url}){detail}{hint}") from exc


def _parse_arxiv_atom_xml(xml_text: str) -> list[dict[str, Any]]:
    """Parse arXiv Atom XML feed (<feed>...</feed>) into normalized record dicts."""
    ns = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
    root = ET.fromstring(xml_text)
    entries = root.findall("a:entry", ns)
    if not entries and root.tag.endswith("entry"):
        entries = [root]
    out: list[dict[str, Any]] = []
    for entry in entries:
        raw_id = (entry.findtext("a:id", "", ns) or "").strip()
        if not raw_id and not (entry.findtext("a:title", "", ns) or "").strip():
            continue
        short_id = raw_id.rsplit("/abs/", 1)[-1].rsplit("/", 1)[-1]
        short_id = re.sub(r"v\d+$", "", short_id.strip())
        journal_doi = (entry.findtext("arxiv:doi", "", ns) or "").strip()
        journal_ref = clean_html_text(entry.findtext("arxiv:journal_ref", "", ns) or "")
        doi = journal_doi if journal_doi else (f"10.48550/arXiv.{short_id}" if short_id else "")
        title = clean_html_text(entry.findtext("a:title", "", ns) or "")
        abstract = clean_html_text(entry.findtext("a:summary", "", ns) or "")
        pub_date = (entry.findtext("a:published", "", ns) or entry.findtext("a:updated", "", ns) or "").strip()
        year = _safe_int(pub_date[:4], 0)
        authors = [
            clean_html_text(a.findtext("a:name", "", ns) or "")
            for a in entry.findall("a:author", ns)
            if clean_html_text(a.findtext("a:name", "", ns) or "")
        ]
        cats = [
            c.attrib.get("term", "").strip()
            for c in entry.findall("a:category", ns)
            if c.attrib.get("term", "").strip()
        ]
        prim_cat_el = entry.find("arxiv:primary_category", ns)
        prim_cat = prim_cat_el.attrib.get("term", "").strip() if prim_cat_el is not None else (cats[0] if cats else "")
        pdf_url = ""
        for lk in entry.findall("a:link", ns):
            if lk.attrib.get("title") == "pdf" or lk.attrib.get("type") == "application/pdf":
                pdf_url = lk.attrib.get("href", "").strip()
                if pdf_url:
                    break
        if not pdf_url and short_id:
            pdf_url = f"https://arxiv.org/pdf/{short_id}.pdf"
        out.append(
            {
                "doi": doi,
                "arxiv_id": short_id,
                "title": title,
                "abstract": abstract,
                "year": year,
                "authors": authors,
                "authors_list": authors,
                "first_author": authors[0] if authors else "",
                "journal": journal_ref or (f"arXiv ({prim_cat})" if prim_cat else "arXiv"),
                "concepts": cats,
                "keywords": cats,
                "cited_by_count": 0,
                "oa_status": "green",
                "is_oa": True,
                "study_type": "preprint",
                "is_preprint": not bool(journal_doi),
                "is_retracted": False,
                "xml_url": "",
                "pdf_url": pdf_url,
                "content_urls": [pdf_url] if pdf_url else [],
                "source_api": "arxiv",
                "source_provenance": "db_search",
            }
        )
    return out


def _live_fetch_arxiv(
    query: str,
    mailto: str,
    max_candidates: int,
    year_min: int | None = None,
    year_max: int | None = None,
    per_page: int = 100,
    checkpoint_path: Path | None = None,
    probe: bool = False,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    page_size = max(1, min(100, per_page))
    # Build arXiv API search expression cleanly
    clean_q = re.sub(r"\s+", " ", query.strip())
    search_expr = f"all:{clean_q}" if ":" not in clean_q else clean_q
    start = 0
    pages_fetched = 0
    while len(records) < max_candidates:
        fetch_n = min(page_size, max_candidates - len(records))
        params = {
            "search_query": search_expr,
            "start": start,
            "max_results": fetch_n,
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": f"{USER_AGENT} (mailto:{mailto})"})
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:  # noqa: S310
                xml_text = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace").strip()[:400]
            raise RuntimeError(f"HTTP Error {exc.code}: {exc.reason} ({url}) | body: {body}") from exc
        batch = _parse_arxiv_atom_xml(xml_text)
        pages_fetched += 1
        if not batch:
            break
        for rec in batch:
            yr = _safe_int(rec.get("year"), 0)
            if year_min is not None and yr and yr < year_min:
                continue
            if year_max is not None and yr and yr > year_max:
                continue
            records.append(rec)
            if len(records) >= max_candidates:
                break
        start += len(batch)
        _save_checkpoint(
            checkpoint_path,
            {"source": "arxiv", "start": start, "pages_fetched": pages_fetched, "records_fetched": len(records)},
        )
        if len(batch) < fetch_n or (probe and pages_fetched >= 1):
            break
    return records


def _normalize_crossref_item(item: dict[str, Any]) -> dict[str, Any]:
    doi = str(item.get("DOI") or "").strip()
    titles = item.get("title") or []
    title = clean_html_text(titles[0] if isinstance(titles, list) and titles else str(titles))
    abstract = clean_html_text(item.get("abstract") or "")
    year = 0
    for dk in ("published-print", "published-online", "issued", "created"):
        parts = ((item.get(dk) or {}).get("date-parts") or [])
        if parts and isinstance(parts[0], list) and parts[0]:
            year = _safe_int(parts[0][0], 0)
            if year:
                break
    authors: list[str] = []
    for a in item.get("author") or []:
        if isinstance(a, dict):
            fam = clean_html_text(a.get("family") or "")
            giv = clean_html_text(a.get("given") or "")
            name = f"{giv} {fam}".strip() if (giv or fam) else clean_html_text(a.get("name") or "")
            if name:
                authors.append(name)
    containers = item.get("container-title") or []
    journal = clean_html_text(containers[0] if isinstance(containers, list) and containers else str(containers))
    subjects = [clean_html_text(s) for s in (item.get("subject") or []) if clean_html_text(s)]
    item_type = str(item.get("type") or "").strip()
    cited = _safe_int(item.get("is-referenced-by-count"), 0)
    pdf_url = ""
    for lk in item.get("link") or []:
        if isinstance(lk, dict) and "pdf" in str(lk.get("content-type") or "").lower():
            pdf_url = str(lk.get("URL") or "").strip()
            break
    is_oa = bool(pdf_url)
    rel = item.get("relation") or {}
    is_retracted = bool(item.get("update-to") and any("retract" in str(u.get("type") or "").lower() for u in item.get("update-to") or [] if isinstance(u, dict))) or "retract" in str(rel).lower()
    is_preprint = _is_preprint_rec({"study_type": item_type}, normalize_doi(doi))
    return {
        "doi": doi,
        "title": title,
        "abstract": abstract,
        "year": year,
        "authors": authors,
        "authors_list": authors,
        "first_author": authors[0] if authors else "",
        "journal": journal,
        "concepts": subjects,
        "keywords": subjects,
        "cited_by_count": cited,
        "oa_status": "open" if is_oa else "closed",
        "is_oa": is_oa,
        "study_type": item_type,
        "is_preprint": is_preprint,
        "is_retracted": is_retracted,
        "xml_url": "",
        "pdf_url": pdf_url,
        "content_urls": [pdf_url] if pdf_url else [],
        "source_api": "crossref",
        "source_provenance": "db_search",
    }


def _live_fetch_crossref(
    query: str,
    mailto: str,
    max_candidates: int,
    year_min: int | None = None,
    year_max: int | None = None,
    per_page: int = 100,
    checkpoint_path: Path | None = None,
    probe: bool = False,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    rows = max(1, min(100, per_page))
    filters: list[str] = []
    if year_min is not None:
        filters.append(f"from-pub-date:{year_min}")
    if year_max is not None:
        filters.append(f"until-pub-date:{year_max}")
    params: dict[str, Any] = {
        "query": query.strip(),
        "rows": min(rows, max_candidates),
        "mailto": mailto,
    }
    if filters:
        params["filter"] = ",".join(filters)
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
    data = _fetch_json(url, mailto, timeout=25)
    items = ((data.get("message") or {}).get("items") or [])
    for item in items:
        if len(records) >= max_candidates:
            break
        if isinstance(item, dict):
            records.append(_normalize_crossref_item(item))
    _save_checkpoint(
        checkpoint_path,
        {"source": "crossref", "cursor": "DONE", "pages_fetched": 1, "records_fetched": len(records)},
    )
    return records


def _normalize_europepmc_item(r: dict[str, Any]) -> dict[str, Any]:
    doi = str(r.get("doi") or "").strip()
    pmcid = str(r.get("pmcid") or "").strip()
    pmid = str(r.get("pmid") or "").strip()
    title = clean_html_text(r.get("title") or "")
    abstract = clean_html_text(r.get("abstractText") or r.get("abstract") or "")
    year = _safe_int(r.get("pubYear") or r.get("year"), 0)
    cited = _safe_int(r.get("citedByCount") or r.get("cited_by_count"), 0)
    is_oa = str(r.get("isOpenAccess") or "").upper() == "Y" or bool(r.get("is_oa"))
    journal = clean_html_text(
        ((r.get("journalInfo") or {}).get("journal") or {}).get("title")
        or r.get("journalTitle")
        or r.get("journal")
        or ""
    )
    author_list = ((r.get("authorList") or {}).get("author") or [])
    authors: list[str] = []
    for a in author_list:
        if isinstance(a, dict):
            disp = _author_display_from_dict(a)
            if disp:
                authors.append(disp)
        elif isinstance(a, str) and a.strip():
            authors.append(clean_html_text(a))
    if not authors and isinstance(r.get("authorString"), str) and r["authorString"].strip():
        authors = [clean_html_text(x) for x in r["authorString"].rstrip(".").split(",") if clean_html_text(x)]
    kw_list = ((r.get("keywordList") or {}).get("keyword") or [])
    keywords = [clean_html_text(k) for k in kw_list if clean_html_text(k)]
    mesh_list = ((r.get("meshHeadingList") or {}).get("meshHeading") or [])
    concepts = [
        clean_html_text(m.get("descriptorName"))
        for m in mesh_list
        if isinstance(m, dict) and clean_html_text(m.get("descriptorName"))
    ]
    pub_types = ((r.get("pubTypeList") or {}).get("pubType") or [])
    if not isinstance(pub_types, list):
        pub_types = []
    study_type = str(pub_types[0]).strip() if pub_types else str(r.get("study_type") or "")
    xml_url = (
        f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
        if pmcid
        else str(r.get("xml_url") or "")
    )
    is_retracted = (
        bool(r.get("is_retracted"))
        or any("retract" in str(pt).lower() for pt in pub_types)
        or title.lower().startswith("retracted:")
    )
    is_preprint = _is_preprint_rec({**r, "study_type": study_type}, normalize_doi(doi))
    return {
        "doi": doi,
        "pmid": pmid,
        "pmcid": pmcid,
        "title": title,
        "abstract": abstract,
        "year": year,
        "authors": authors,
        "authors_list": authors,
        "first_author": authors[0] if authors else "",
        "journal": journal,
        "concepts": concepts,
        "keywords": keywords,
        "cited_by_count": cited,
        "oa_status": "open" if is_oa else "closed",
        "is_oa": is_oa,
        "study_type": study_type,
        "is_preprint": is_preprint,
        "is_retracted": is_retracted,
        "xml_url": xml_url,
        "pdf_url": str(r.get("pdf_url") or ""),
        "content_urls": [xml_url] if xml_url else [],
        "source_api": "europepmc",
        "source_provenance": str(r.get("source_provenance") or "db_search"),
    }


def _live_fetch_europepmc(
    query: str,
    mailto: str,
    max_candidates: int,
    year_min: int | None = None,
    year_max: int | None = None,
    per_page: int = 100,
    checkpoint_path: Path | None = None,
    probe: bool = False,
    primary_only: bool = False,
    discipline: str = "",
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    page_size = max(1, min(100, per_page))
    base_query = query.strip()
    q_parts = [base_query]
    if year_min is not None or year_max is not None:
        lo = year_min if year_min is not None else 1900
        hi = year_max if year_max is not None else 2100
        q_parts.append(f"(PUB_YEAR:[{lo} TO {hi}])")
    is_rct_q = bool(re.search(r"\b(randomized controlled trial|randomised controlled trial|rct)\b", base_query, re.IGNORECASE))
    apply_primary_filter = (
        "pub_type:" not in base_query.lower()
        and (primary_only or (discipline.strip().lower() == "life-medical" and is_rct_q))
    )
    if apply_primary_filter:
        q_parts.append('NOT PUB_TYPE:"Review"')
    epmc_query = " AND ".join(q_parts)
    cursor = "*"
    pages_fetched = 0
    while cursor and len(records) < max_candidates:
        params = {
            "query": epmc_query,
            "format": "json",
            "resultType": "core",
            "pageSize": min(page_size, max_candidates - len(records)),
            "cursorMark": cursor,
        }
        url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + urllib.parse.urlencode(params)
        data = _fetch_json(url, mailto, timeout=25)
        batch = ((data.get("resultList") or {}).get("result") or [])
        if not batch and pages_fetched == 0 and apply_primary_filter:
            # Automatic fallback to unfiltered query if NOT PUB_TYPE:"Review" returned zero hits
            unfiltered_parts = [base_query]
            if year_min is not None or year_max is not None:
                lo = year_min if year_min is not None else 1900
                hi = year_max if year_max is not None else 2100
                unfiltered_parts.append(f"(PUB_YEAR:[{lo} TO {hi}])")
            epmc_query = " AND ".join(unfiltered_parts)
            params["query"] = epmc_query
            url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + urllib.parse.urlencode(params)
            data = _fetch_json(url, mailto, timeout=25)
            batch = ((data.get("resultList") or {}).get("result") or [])
            apply_primary_filter = False
        pages_fetched += 1
        if not batch:
            break
        for raw_item in batch:
            if len(records) >= max_candidates:
                break
            if isinstance(raw_item, dict):
                records.append(_normalize_europepmc_item(raw_item))
        next_cursor = data.get("nextCursorMark")
        cursor = str(next_cursor) if (next_cursor and next_cursor != cursor) else ""
        _save_checkpoint(
            checkpoint_path,
            {"source": "europepmc", "cursor": cursor or "DONE", "pages_fetched": pages_fetched, "records_fetched": len(records)},
        )
        if probe and pages_fetched >= 1:
            break
    return records


def _live_fetch_records(
    query: str,
    mailto: str,
    max_candidates: int,
    unpaywall_base: str,
    api_key: str = "",
    enrich_limit: int = 0,
    per_page: int = 100,
    checkpoint_path: Path | None = None,
    probe: bool = False,
    source: str = "auto",
    year_min: int | None = None,
    year_max: int | None = None,
    discipline: str = "",
    primary_only: bool = False,
) -> list[dict[str, Any]]:
    assert_unpaywall_url_allowed(unpaywall_base)
    if source == "europepmc":
        return _live_fetch_europepmc(
            query=query,
            mailto=mailto,
            max_candidates=max_candidates,
            year_min=year_min,
            year_max=year_max,
            per_page=per_page,
            checkpoint_path=checkpoint_path,
            probe=probe,
            primary_only=primary_only,
            discipline=discipline,
        )
    if source == "arxiv":
        return _live_fetch_arxiv(
            query=query,
            mailto=mailto,
            max_candidates=max_candidates,
            year_min=year_min,
            year_max=year_max,
            per_page=per_page,
            checkpoint_path=checkpoint_path,
            probe=probe,
        )
    if source == "crossref":
        return _live_fetch_crossref(
            query=query,
            mailto=mailto,
            max_candidates=max_candidates,
            year_min=year_min,
            year_max=year_max,
            per_page=per_page,
            checkpoint_path=checkpoint_path,
            probe=probe,
        )

    records: list[dict[str, Any]] = []
    page_size = max(1, min(200, per_page))

    cp_state = _load_checkpoint(checkpoint_path)
    cursor = str(cp_state.get("cursor") or "*")
    if cursor == "DONE":
        cursor = "*"
    pages_fetched = int(cp_state.get("pages_fetched") or 0)

    filters: list[str] = []
    if year_min is not None:
        filters.append(f"from_publication_date:{year_min}-01-01")
    if year_max is not None:
        filters.append(f"to_publication_date:{year_max}-12-31")

    try:
        while cursor and len(records) < max_candidates:
            params: dict[str, Any] = {
                "search": query,
                "per-page": min(page_size, max_candidates - len(records)),
                "cursor": cursor,
                "mailto": mailto,
            }
            if filters:
                params["filter"] = ",".join(filters)
            if api_key:
                params["api_key"] = api_key
            oa_url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
            oa_data = _fetch_json(oa_url, mailto, api_key=api_key)
            batch = oa_data.get("results") or []
            pages_fetched += 1
            if not batch:
                cursor = ""
                break
            for work in batch:
                if len(records) >= max_candidates:
                    break
                raw_doi = work.get("doi") or ""
                if not raw_doi:
                    continue
                oa_obj = work.get("open_access") or {}
                best_loc = work.get("best_oa_location") or {}
                prim_loc = work.get("primary_location") or {}
                prim_src = prim_loc.get("source") or {}
                host_venue = work.get("host_venue") or {}
                journal_name = clean_html_text(
                    prim_src.get("display_name") or host_venue.get("display_name") or ""
                )
                pdf_url = str(best_loc.get("pdf_url") or "").strip()
                ids = work.get("ids") or {}
                pmcid_raw = str(ids.get("pmcid") or "").strip()
                pmcid = pmcid_raw.rsplit("/", 1)[-1] if pmcid_raw else ""
                pmid_raw = str(ids.get("pmid") or "").strip()
                xml_url = (
                    f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
                    if pmcid
                    else ""
                )
                abstract = clean_html_text(_reconstruct_abstract(work.get("abstract_inverted_index")))
                concepts = [
                    clean_html_text(c.get("display_name"))
                    for c in (work.get("concepts") or [])
                    if isinstance(c, dict) and clean_html_text(c.get("display_name"))
                ]
                keywords = [
                    clean_html_text(k.get("display_name") if isinstance(k, dict) else str(k))
                    for k in (work.get("keywords") or [])
                ]
                records.append(
                    {
                        "doi": raw_doi,
                        "pmid": pmid_raw,
                        "title": clean_html_text(work.get("title") or ""),
                        "journal": journal_name,
                        "abstract": abstract,
                        "year": work.get("publication_year") or 0,
                        "concepts": concepts,
                        "keywords": keywords,
                        "cited_by_count": work.get("cited_by_count") or 0,
                        "references": work.get("referenced_works") or [],
                        "oa_status": oa_obj.get("oa_status") or ("open" if oa_obj.get("is_oa") else "closed"),
                        "is_oa": bool(oa_obj.get("is_oa")),
                        "study_type": work.get("type") or "",
                        "is_retracted": bool(work.get("is_retracted")),
                        "pmcid": pmcid,
                        "xml_url": xml_url,
                        "pdf_url": pdf_url,
                        "content_urls": [u for u in (xml_url, pdf_url) if u],
                        "source_api": "openalex",
                        "source_provenance": "db_search",
                        "authorships": work.get("authorships") or [],
                    }
                )
            next_cursor = (oa_data.get("meta") or {}).get("next_cursor")
            cursor = str(next_cursor) if (next_cursor and next_cursor != cursor) else ""
            _save_checkpoint(
                checkpoint_path,
                {"source": "openalex", "cursor": cursor or "DONE", "pages_fetched": pages_fetched, "records_fetched": len(records)},
            )
            if probe and pages_fetched >= 1:
                break
    except (RuntimeError, urllib.error.URLError, TimeoutError) as exc:
        if source != "auto":
            raise
        disc = discipline.strip().lower()
        if disc in {"computational-ai", "physics-math", "computer-science"}:
            print(
                f"WARNING: OpenAlex live harvest failed ({exc}). Falling back automatically to arXiv + Crossref for discipline '{disc}'.",
                file=sys.stderr,
            )
            half = max(1, (max_candidates + 1) // 2)
            out: list[dict[str, Any]] = []
            errors: list[str] = []
            for label, fn in (
                ("arXiv", _live_fetch_arxiv),
                ("Crossref", _live_fetch_crossref),
            ):
                try:
                    out.extend(
                        fn(
                            query=query,
                            mailto=mailto,
                            max_candidates=half if label == "arXiv" else max(1, max_candidates - len(out)),
                            year_min=year_min,
                            year_max=year_max,
                            per_page=per_page,
                            checkpoint_path=checkpoint_path,
                            probe=probe,
                        )
                    )
                except Exception as sub_exc:  # noqa: BLE001
                    errors.append(f"{label}: {sub_exc}")
                    print(f"WARNING: Fallback source {label} failed ({sub_exc}).", file=sys.stderr)
            if not out and errors:
                raise RuntimeError(f"OpenAlex and fallbacks failed: {'; '.join(errors)}") from exc
            return out
        if disc in {"materials-chemical", "engineering", "physical-engineering"}:
            print(
                f"WARNING: OpenAlex live harvest failed ({exc}). Falling back automatically to Crossref + Europe PMC for discipline '{disc}'.",
                file=sys.stderr,
            )
            half = max(1, (max_candidates + 1) // 2)
            out = []
            errors = []
            for label, fn in (
                ("Crossref", _live_fetch_crossref),
                ("Europe PMC", _live_fetch_europepmc),
            ):
                try:
                    out.extend(
                        fn(
                            query=query,
                            mailto=mailto,
                            max_candidates=half if label == "Crossref" else max(1, max_candidates - len(out)),
                            year_min=year_min,
                            year_max=year_max,
                            per_page=per_page,
                            checkpoint_path=checkpoint_path,
                            probe=probe,
                        )
                    )
                except Exception as sub_exc:  # noqa: BLE001
                    errors.append(f"{label}: {sub_exc}")
                    print(f"WARNING: Fallback source {label} failed ({sub_exc}).", file=sys.stderr)
            if not out and errors:
                raise RuntimeError(f"OpenAlex and fallbacks failed: {'; '.join(errors)}") from exc
            return out
        print(
            f"WARNING: OpenAlex live harvest failed ({exc}). Falling back automatically to Europe PMC REST search.",
            file=sys.stderr,
        )
        return _live_fetch_europepmc(
            query=query,
            mailto=mailto,
            max_candidates=max_candidates,
            year_min=year_min,
            year_max=year_max,
            per_page=per_page,
            checkpoint_path=checkpoint_path,
            probe=probe,
            primary_only=primary_only,
            discipline=discipline,
        )

    if probe:
        return records

    # Deduplicate DOIs BEFORE Unpaywall / Europe PMC lookup
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rec in records:
        doi = normalize_doi(rec["doi"])
        if not doi or doi in seen:
            continue
        seen.add(doi)
        deduped.append(rec)

    cap = enrich_limit if enrich_limit > 0 else len(deduped)
    for rec in deduped[:cap]:
        doi = normalize_doi(rec["doi"])
        if not rec.get("xml_url") or not rec.get("pdf_url"):
            up_url = (
                f"{unpaywall_base.rstrip('/')}/{urllib.parse.quote(doi, safe='')}"
                f"?email={urllib.parse.quote(mailto)}"
            )
            assert_unpaywall_url_allowed(up_url)
            try:
                up = _fetch_json(up_url, mailto)
                rec["is_oa"] = bool(up.get("is_oa", rec.get("is_oa")))
                if up.get("oa_status"):
                    rec["oa_status"] = up["oa_status"]
                if not rec.get("journal") and up.get("journal_name"):
                    rec["journal"] = clean_html_text(up["journal_name"])
                best = up.get("best_oa_location") or {}
                if best.get("url_for_pdf") and not rec.get("pdf_url"):
                    rec["pdf_url"] = best["url_for_pdf"]
            except (RuntimeError, urllib.error.URLError, TimeoutError, ValueError):
                pass

        if rec.get("pmcid"):
            rec["xml_url"] = (
                f"https://www.ebi.ac.uk/europepmc/webservices/rest/{rec['pmcid']}/fullTextXML"
            )
        else:
            epmc_url = (
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search?"
                + urllib.parse.urlencode(
                    {"query": f"DOI:{doi}", "format": "json", "pageSize": 1}
                )
            )
            try:
                epmc = _fetch_json(epmc_url, mailto)
                hit_list = (epmc.get("resultList") or {}).get("result") or []
                if hit_list and hit_list[0].get("pmcid"):
                    pmcid = hit_list[0]["pmcid"]
                    rec["pmcid"] = pmcid
                    rec["xml_url"] = (
                        f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
                    )
            except (RuntimeError, urllib.error.URLError, TimeoutError, ValueError):
                pass

    return deduped


def _load_csv_records(input_path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with input_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            lower_map = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k is not None}
            doi = lower_map.get("doi") or lower_map.get("normalized_doi") or ""
            title = clean_html_text(lower_map.get("title") or lower_map.get("article title") or "")
            abstract = clean_html_text(lower_map.get("abstract") or "")
            year = lower_map.get("year") or lower_map.get("publication year") or ""
            authors = clean_html_text(lower_map.get("authors") or lower_map.get("first_author") or "")
            kw_parts = [
                lower_map.get("concepts", ""),
                lower_map.get("keywords", ""),
                lower_map.get("author keywords", ""),
                lower_map.get("index keywords", ""),
            ]
            keywords_str = "; ".join(p for p in kw_parts if p)
            oa_raw = lower_map.get("oa_status") or lower_map.get("open access") or ""
            cited = lower_map.get("cited_by_count") or lower_map.get("cited by") or "0"
            study_type = lower_map.get("study_type") or lower_map.get("document type") or ""
            pmcid = lower_map.get("pmcid") or lower_map.get("pubmed central id") or ""
            pmid = lower_map.get("pmid") or lower_map.get("pubmed id") or ""
            xml_url = lower_map.get("xml_url") or (
                f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
                if pmcid
                else ""
            )
            pdf_url = lower_map.get("pdf_url") or ""
            retracted_raw = (lower_map.get("is_retracted") or lower_map.get("retracted") or "").lower()
            records.append(
                {
                    "doi": doi,
                    "pmid": pmid,
                    "authors": authors,
                    "title": title,
                    "abstract": abstract,
                    "year": _safe_int(year, 0),
                    "concepts": keywords_str,
                    "keywords": keywords_str,
                    "cited_by_count": _safe_int(cited, 0),
                    "references": lower_map.get("references") or "",
                    "oa_status": oa_raw or ("open" if (xml_url or pdf_url) else "closed"),
                    "is_oa": bool(
                        oa_raw.lower() in OA_OPEN_VALUES
                        or "open" in oa_raw.lower()
                        or xml_url
                        or pdf_url
                    ),
                    "study_type": study_type,
                    "is_retracted": retracted_raw in {"true", "1", "yes"},
                    "pmcid": pmcid,
                    "xml_url": xml_url,
                    "pdf_url": pdf_url,
                    "journal": clean_html_text(lower_map.get("source title") or lower_map.get("journal") or ""),
                    "source_api": lower_map.get("source_api") or "csv_import",
                }
            )
    return records


def _load_ris_records(input_path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    keywords: list[str] = []
    authors: list[str] = []

    def _flush() -> None:
        if not cur:
            return
        cur["keywords"] = list(keywords)
        cur["concepts"] = list(keywords)
        if authors:
            cur["authors"] = list(authors)
            cur["first_author"] = authors[0]
        cur.setdefault("source_api", "ris_import")
        records.append(dict(cur))
        cur.clear()
        keywords.clear()
        authors.clear()

    for raw_line in input_path.read_text(encoding="utf-8-sig").splitlines():
        m = RIS_LINE_RE.match(raw_line.strip())
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            _flush()
        elif tag == "TY":
            cur["study_type"] = val
        elif tag in {"TI", "T1"}:
            cur["title"] = clean_html_text(val)
        elif tag in {"AB", "N2"}:
            cur["abstract"] = clean_html_text((cur.get("abstract", "") + " " + val).strip())
        elif tag in {"PY", "Y1"}:
            ym = re.search(r"\d{4}", val)
            if ym:
                cur["year"] = int(ym.group(0))
        elif tag == "DO":
            cur["doi"] = val
        elif tag in {"AU", "A1"}:
            if val:
                authors.append(clean_html_text(val))
        elif tag in {"JO", "JF", "T2"}:
            cur["journal"] = clean_html_text(val)
        elif tag == "KW":
            if val:
                keywords.append(clean_html_text(val))
        elif tag == "UR":
            cur.setdefault("content_urls", []).append(val)
    _flush()
    return records


def load_fixture_records(input_path: Path) -> list[dict[str, Any]]:
    if not input_path.is_file():
        raise FileNotFoundError(f"Input records file not found: {input_path}")
    suffix = input_path.suffix.lower()
    if suffix == ".csv":
        return _load_csv_records(input_path)
    if suffix == ".ris":
        return _load_ris_records(input_path)
    text = input_path.read_text(encoding="utf-8")
    stripped = text.lstrip()
    if suffix == ".xml" or stripped.startswith("<?xml") or stripped.startswith("<feed"):
        return _parse_arxiv_atom_xml(text)
    if suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    data = json.loads(text)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        if isinstance(data.get("records"), list):
            return data["records"]
        res_list = data.get("resultList")
        if isinstance(res_list, dict) and isinstance(res_list.get("result"), list):
            return [_normalize_europepmc_item(item) for item in res_list["result"] if isinstance(item, dict)]
    raise ValueError("Input JSON must be a list, an object with 'records', Europe PMC 'resultList.result', or arXiv Atom XML.")


def process_metadata(
    raw_records: list[dict[str, Any]],
    max_candidates: int,
    xml_first: bool = True,
    default_source_provenance: str = "db_search",
    query_matrix_meta: dict[str, Any] | None = None,
    probe: bool = False,
    year_min: int | None = None,
    year_max: int | None = None,
) -> dict[str, Any]:
    if max_candidates < 1:
        raise ValueError("max_candidates must be >= 1.")

    # 3-tier deduplication: normalized_doi -> pmid/pmcid -> normalized_title + year + first_author
    seen_dois: set[str] = set()
    seen_pmids: set[str] = set()
    seen_pmcids: set[str] = set()
    seen_tya: set[tuple[str, int, str]] = set()
    deduped_items: list[dict[str, Any]] = []
    duplicates_dropped: list[str] = []
    dedupe_breakdown = {"by_doi": 0, "by_pmid_pmcid": 0, "by_title_year_author": 0}
    truncated_count = 0
    filtered_out_by_year = 0

    for rec in raw_records:
        if not isinstance(rec, dict):
            continue
        doi = normalize_doi(str(rec.get("doi") or ""))
        pmid = _extract_pmid(rec)
        pmcid = str(rec.get("pmcid") or (rec.get("ids") or {}).get("pmcid") or "").strip().lower()
        title_norm = normalize_title(str(rec.get("title") or ""))
        year = _safe_int(rec.get("year"), 0)
        if year_min is not None and year > 0 and year < year_min:
            filtered_out_by_year += 1
            continue
        if year_max is not None and year > 0 and year > year_max:
            filtered_out_by_year += 1
            continue
        first_author_surname = _extract_surname(_extract_first_author(rec))

        # Preserve backward-compatible skip if record has no DOI, no PMID/PMCID, and no title
        if not doi and not pmid and not pmcid and not title_norm:
            continue

        if doi and doi in seen_dois:
            duplicates_dropped.append(doi)
            dedupe_breakdown["by_doi"] += 1
            continue
        if (pmid and pmid in seen_pmids) or (pmcid and pmcid in seen_pmcids):
            duplicates_dropped.append(doi or pmid or pmcid)
            dedupe_breakdown["by_pmid_pmcid"] += 1
            continue
        tya_key = (title_norm, year, first_author_surname) if (title_norm and year > 0 and first_author_surname != "anon") else None
        if tya_key is not None and tya_key in seen_tya:
            duplicates_dropped.append(doi or f"{title_norm}:{year}:{first_author_surname}")
            dedupe_breakdown["by_title_year_author"] += 1
            continue

        if len(deduped_items) >= max_candidates:
            truncated_count += 1
            continue

        if doi:
            seen_dois.add(doi)
        if pmid:
            seen_pmids.add(pmid)
        if pmcid:
            seen_pmcids.add(pmcid)
        if tya_key is not None:
            seen_tya.add(tya_key)
        deduped_items.append(rec)

    unified_records: list[dict[str, Any]] = []
    xml_candidates: list[dict[str, Any]] = []
    pdf_candidates: list[dict[str, Any]] = []
    quarantined_t4: list[dict[str, Any]] = []
    paywall_queue: list[dict[str, str]] = []
    author_overmerge_flags: list[dict[str, Any]] = []
    used_citekeys: set[str] = set()
    retracted_count = 0
    preprint_count = 0
    review_count = 0
    missing_abstract_count = 0

    for rec in deduped_items:
        doi = normalize_doi(str(rec.get("doi") or ""))
        pmid = _extract_pmid(rec)
        title = clean_html_text(rec.get("title") or "")
        abstract = clean_html_text(rec.get("abstract") or "")
        year = _safe_int(rec.get("year"), 0)
        first_author = _extract_first_author(rec)
        authors_list = _extract_authors_list(rec)
        citekey = str(rec.get("citekey") or "").strip() or _make_citekey(first_author, year, title, used_citekeys)
        if citekey.lower() in used_citekeys and rec.get("citekey"):
            citekey = _make_citekey(first_author, year, title, used_citekeys)
        else:
            used_citekeys.add(citekey.lower())

        concepts = _normalize_concepts(rec)
        cited_by_count = _safe_int(rec.get("cited_by_count"), 0)
        references = _normalize_references(rec)
        study_type = str(rec.get("study_type") or rec.get("type") or "").strip().lower()
        observed_orcids = _extract_observed_orcids(rec)
        overmerged = observed_orcids > 1
        if overmerged:
            author_overmerge_flags.append(
                {
                    "doi": doi or citekey,
                    "observed_orcids": observed_orcids,
                    "flag": "OPENALEX_AUTHOR_OVERMERGE",
                }
            )

        pmcid = str(rec.get("pmcid") or "").strip()
        xml_url = str(rec.get("xml_url") or "").strip()
        if not xml_url and pmcid:
            xml_url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
        pdf_url = str(rec.get("pdf_url") or "").strip()
        content_urls = _normalize_content_urls(rec, xml_url, pdf_url)
        has_fulltext = bool(xml_url) or bool(pdf_url) or bool(rec.get("local_fulltext"))
        oa_status, is_oa = _normalize_oa_status(rec, has_fulltext_url=bool(xml_url or pdf_url))
        retracted = _is_retracted(rec)
        is_preprint = _is_preprint_rec(rec, doi)
        if is_preprint:
            preprint_count += 1

        raw_prov = str(rec.get("source_provenance") or "").strip().lower()
        source_provenance = raw_prov if raw_prov in VALID_SOURCE_PROVENANCE else default_source_provenance

        if not abstract:
            missing_abstract_count += 1
        if _is_review_record(rec):
            review_count += 1

        entry: dict[str, Any] = {
            "record_id": citekey,
            "citekey": citekey,
            "doi": doi,
            "pmid": pmid,
            "title": title,
            "first_author": first_author,
            "authors_list": authors_list,
            "journal": clean_html_text(rec.get("journal") or rec.get("venue") or ""),
            "abstract": abstract,
            "year": year,
            "concepts": concepts,
            "keywords": concepts,
            "cited_by_count": cited_by_count,
            "references": references,
            "oa_status": oa_status,
            "is_oa": is_oa,
            "study_type": study_type,
            "is_preprint": is_preprint,
            "pmcid": pmcid,
            "xml_url": xml_url,
            "pdf_url": pdf_url,
            "content_urls": content_urls,
            "is_retracted": retracted,
            "source_api": str(rec.get("source_api") or "fixture"),
            "source_provenance": source_provenance,
            "observed_orcids": observed_orcids,
            "author_overmerge_warning": overmerged,
        }

        if retracted:
            retracted_count += 1
            entry["preferred_format"] = "none"
            entry["stratum"] = "excluded_retracted"
            entry["provenance_tier"] = "RETRACTED_EXCLUDED"
            entry["provenance_candidate"] = "RETRACTED_EXCLUDED"
            unified_records.append(entry)
            continue

        if xml_first and xml_url:
            entry["preferred_format"] = "xml"
            entry["fulltext_url"] = xml_url
            entry["stratum"] = "stratum_a_fulltext"
            entry["provenance_tier"] = "T2_XML_CANDIDATE"
            entry["provenance_candidate"] = "T2_XML_CANDIDATE"
            xml_candidates.append(entry)
        elif has_fulltext and pdf_url:
            entry["preferred_format"] = "pdf"
            entry["fulltext_url"] = pdf_url
            entry["stratum"] = "stratum_a_fulltext"
            entry["provenance_tier"] = "T2_PDF_CANDIDATE"
            entry["provenance_candidate"] = "T2_PDF_CANDIDATE"
            pdf_candidates.append(entry)
        elif not xml_first and xml_url:
            entry["preferred_format"] = "xml"
            entry["fulltext_url"] = xml_url
            entry["stratum"] = "stratum_a_fulltext"
            entry["provenance_tier"] = "T2_XML_CANDIDATE"
            entry["provenance_candidate"] = "T2_XML_CANDIDATE"
            xml_candidates.append(entry)
        elif has_fulltext:
            entry["preferred_format"] = "local"
            entry["stratum"] = "stratum_a_fulltext"
            entry["provenance_tier"] = "T2_FULLTEXT_LOCAL"
            entry["provenance_candidate"] = "T2_FULLTEXT_LOCAL"
            pdf_candidates.append(entry)
        else:
            entry["preferred_format"] = "none"
            entry["stratum"] = "stratum_b_mapping_only"
            entry["provenance_tier"] = "T4_ABSTRACT_ONLY"
            entry["provenance_candidate"] = "T4_ABSTRACT_ONLY"
            entry["quarantined"] = True
            quarantined_t4.append(entry)
            paywall_queue.append(
                {
                    "normalized_doi": doi,
                    "title": title,
                    "access": "paywalled" if not is_oa else "abstract_only",
                    "provenance_candidate": "T4_ABSTRACT_ONLY",
                }
            )
        unified_records.append(entry)

    unique_n = len(unified_records)
    stratum_a_n = len(xml_candidates) + len(pdf_candidates)
    primary_count = max(0, unique_n - review_count)
    probe_diagnostics = {
        "estimated_volume": len(raw_records),
        "unique_after_dedupe": unique_n,
        "oa_fulltext_ratio": round(stratum_a_n / max(1, unique_n), 3),
        "review_count": review_count,
        "primary_count": primary_count,
        "review_vs_primary_ratio": round(review_count / max(1, primary_count), 3),
        "missing_abstract_count": missing_abstract_count,
        "missing_abstract_rate": round(missing_abstract_count / max(1, unique_n), 3),
        "retracted_count": retracted_count,
    }

    report: dict[str, Any] = {
        "schema_version": "0.3.0",
        "probe_mode": probe,
        "max_candidates": max_candidates,
        "xml_first": xml_first,
        "query_matrix": query_matrix_meta,
        "counts": {
            "input_records": len(raw_records),
            "filtered_out_by_year": filtered_out_by_year,
            "unique_candidates": unique_n,
            "duplicates_dropped": len(duplicates_dropped),
            "dedupe_breakdown": dedupe_breakdown,
            "truncated_by_cap": truncated_count,
            "xml_candidates": len(xml_candidates),
            "pdf_candidates": len(pdf_candidates),
            "stratum_a_fulltext": stratum_a_n,
            "stratum_b_mapping_only": len(quarantined_t4),
            "excluded_retracted": retracted_count,
            "preprints_flagged": preprint_count,
            "quarantined_t4_abstract_only": len(quarantined_t4),
            "author_overmerge_flags": len(author_overmerge_flags),
        },
        "probe_diagnostics": probe_diagnostics,
        "duplicates_dropped": duplicates_dropped,
        "author_overmerge_flags": author_overmerge_flags,
        "records": unified_records,
        "xml_candidates": xml_candidates,
        "pdf_candidates": pdf_candidates,
        "quarantined_t4_abstract_only": quarantined_t4,
        "paywall_queue": paywall_queue,
    }
    return report


_QM_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "into", "their", "using", "based", "via",
    "what", "which", "how", "does", "when", "where", "who", "why", "under", "over",
    "across", "between", "within", "about", "against", "than", "more", "most",
    "primary", "studies", "study", "compare", "competing", "reported", "section",
    "outcomes", "outcome", "include", "report", "designs", "classes", "formulation",
    "conditions", "performance", "reproducibility", "mechanistic", "pathways",
    "govern", "inconsistent", "conflicting", "null", "quantitatively", "translate",
    "real", "world", "bench", "lab", "field", "pilot",
}


def _qm_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{3,}", text.lower()) if t not in _QM_STOPWORDS}


def load_question_matrix(qm_path: Path, batch_id: str = "") -> list[dict[str, Any]]:
    if not qm_path.is_file():
        raise FileNotFoundError(f"Question matrix file not found: {qm_path}")
    data = json.loads(qm_path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("questions"), list):
        questions = data["questions"]
    elif isinstance(data, list):
        questions = data
    else:
        raise ValueError("Question matrix JSON must contain a 'questions' list.")
    selected: list[dict[str, Any]] = []
    target_batch = batch_id.strip()
    for q in questions:
        if not isinstance(q, dict):
            continue
        bid = str(q.get("batch_id") or "B01").strip()
        if target_batch and bid != target_batch:
            continue
        q_text = str(q.get("question") or "").strip()
        if not q_text:
            continue
        selected.append(
            {
                "question_id": str(q.get("question_id") or "").strip(),
                "batch_id": bid,
                "section_id": str(q.get("section_id") or "general").strip(),
                "evidence_angle": str(q.get("evidence_angle") or "").strip(),
                "question": q_text,
            }
        )
    if not selected:
        detail = f" matching batch_id='{target_batch}'" if target_batch else ""
        raise ValueError(f"No questions found in {qm_path}{detail}.")
    return selected


def run_question_batch_mapping(
    questions: list[dict[str, Any]],
    unified_records: list[dict[str, Any]],
    live: bool = False,
    mailto: str = "",
    max_candidates: int = 200,
    unpaywall_base: str = "https://api.unpaywall.org/v2",
    api_key: str = "",
    per_page: int = 25,
    xml_first: bool = True,
    source: str = "auto",
    year_min: int | None = None,
    year_max: int | None = None,
    discipline: str = "",
) -> dict[str, Any]:
    """Map offline records (or live API queries) to question-matrix batches while preserving multi-section tags."""
    mapped_records: list[dict[str, Any]] = []
    batch_stats: dict[str, dict[str, Any]] = {}
    # Track best section & all matched sections per record key globally
    rec_section_scores: dict[str, dict[str, tuple[float, int]]] = {}
    rec_rows_by_key: dict[str, list[dict[str, Any]]] = {}

    if live:
        per_q_cap = max(5, max_candidates // max(1, len(questions)))
        for q in questions:
            bid = q["batch_id"]
            sid = str(q["section_id"])
            seen_batch = batch_stats.setdefault(bid, {"batch_id": bid, "questions": 0, "matched_records": 0, "seen_keys": set()})
            seen_batch["questions"] += 1
            q_terms = " ".join(sorted(_qm_tokens(q["question"]))[:8])
            if not q_terms:
                continue
            live_recs = _live_fetch_records(
                query=q_terms,
                mailto=mailto,
                max_candidates=per_q_cap,
                unpaywall_base=unpaywall_base,
                api_key=api_key,
                enrich_limit=per_q_cap,
                per_page=min(per_page, per_q_cap),
                probe=False,
                source=source,
                year_min=year_min,
                year_max=year_max,
                discipline=discipline,
            )
            sub_report = process_metadata(
                live_recs,
                max_candidates=per_q_cap,
                xml_first=xml_first,
                year_min=year_min,
                year_max=year_max,
            )
            for rec in sub_report["records"]:
                dk = normalize_doi(str(rec.get("doi") or "")) or str(rec.get("title") or "").strip().lower()
                if not dk:
                    continue
                sec_map = rec_section_scores.setdefault(dk, {})
                prev = sec_map.get(sid)
                if prev is None or (1.0, 1) > prev:
                    sec_map[sid] = (1.0, 1)
                if (dk, sid) in seen_batch["seen_keys"]:
                    continue
                seen_batch["seen_keys"].add((dk, sid))
                row = dict(rec)
                row["question_id"] = q["question_id"]
                row["batch_id"] = bid
                row["section_id"] = sid
                row["primary_section"] = sid
                row["evidence_angle"] = q["evidence_angle"]
                row["match_score"] = 1.0
                mapped_records.append(row)
                rec_rows_by_key.setdefault(dk, []).append(row)
                seen_batch["matched_records"] += 1
    else:
        rec_tokens = [
            _qm_tokens(
                " ".join(
                    [
                        str(r.get("title") or ""),
                        str(r.get("abstract") or ""),
                        " ".join(str(c) for c in (r.get("concepts") or r.get("keywords") or [])),
                    ]
                )
            )
            for r in unified_records
        ]
        # Exclude corpus-wide generic tokens appearing in >75% of records (large corpora >= 10)
        generic_tokens: set[str] = set()
        n_corpus = len(unified_records)
        if n_corpus >= 10:
            doc_freq: dict[str, int] = {}
            for rtoks in rec_tokens:
                for tok in rtoks:
                    doc_freq[tok] = doc_freq.get(tok, 0) + 1
            threshold = 0.75 * n_corpus
            generic_tokens = {tok for tok, cnt in doc_freq.items() if cnt > threshold}
        min_overlap = 2 if n_corpus >= 10 else 1

        for q in questions:
            bid = q["batch_id"]
            sid = str(q["section_id"])
            seen_batch = batch_stats.setdefault(bid, {"batch_id": bid, "questions": 0, "matched_records": 0, "seen_keys": set()})
            seen_batch["questions"] += 1
            qtoks = _qm_tokens(q["question"]) - generic_tokens
            if not qtoks:
                continue
            scored: list[tuple[int, float, dict[str, Any]]] = []
            for r, rtoks in zip(unified_records, rec_tokens):
                distinctive = rtoks - generic_tokens
                overlap = len(qtoks & distinctive)
                score = round(overlap / max(1, len(qtoks)), 4)
                if overlap >= min_overlap or (n_corpus >= 10 and score >= 0.15):
                    scored.append((overlap, score, r))
            scored.sort(key=lambda t: (-t[0], -t[1], str(t[2].get("doi") or "")))
            for overlap, score, rec in scored:
                dk = normalize_doi(str(rec.get("doi") or "")) or str(rec.get("title") or "").strip().lower()
                if not dk:
                    continue
                sec_map = rec_section_scores.setdefault(dk, {})
                prev = sec_map.get(sid)
                if prev is None or (score, overlap) > prev:
                    sec_map[sid] = (score, overlap)
                # Dedupe per (batch_id, section_id, record) so Section 2+ is never starved
                if (dk, sid) in seen_batch["seen_keys"]:
                    continue
                seen_batch["seen_keys"].add((dk, sid))
                row = dict(rec)
                row["question_id"] = q["question_id"]
                row["batch_id"] = bid
                row["section_id"] = sid
                row["primary_section"] = sid
                row["evidence_angle"] = q["evidence_angle"]
                row["match_overlap"] = overlap
                row["match_score"] = score
                mapped_records.append(row)
                rec_rows_by_key.setdefault(dk, []).append(row)
                seen_batch["matched_records"] += 1

    # Annotate every emitted row with all matched_sections, highest-scoring primary_section, and cross_section_tags
    for dk, rows in rec_rows_by_key.items():
        sec_map = rec_section_scores.get(dk, {})
        if not sec_map:
            continue
        ranked_secs = [
            s for s, _ in sorted(sec_map.items(), key=lambda kv: (-kv[1][0], -kv[1][1], kv[0]))
        ]
        primary = ranked_secs[0]
        cross = ranked_secs[1:]
        for row in rows:
            row["matched_sections"] = list(ranked_secs)
            row["primary_section"] = primary
            row["cross_section_tags"] = list(cross)

    batches_summary = [
        {
            "batch_id": s["batch_id"],
            "questions": s["questions"],
            "matched_records": s["matched_records"],
        }
        for s in sorted(batch_stats.values(), key=lambda x: x["batch_id"])
    ]
    return {
        "schema_version": "0.2.0",
        "mode": "live_question_batches" if live else "offline_question_batches",
        "questions_processed": len(questions),
        "batches": batches_summary,
        "total_mapped_records": len(mapped_records),
        "records": mapped_records,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fetch_open_metadata.py",
        description=(
            "Unified high-scale open-metadata harvester with PRISMA-S query-matrix compilation, "
            "question-matrix batch execution, live OpenAlex->Europe PMC auto-fallback, year filters, "
            "3-tier deduplication, resumable checkpoints, JSONL export, and BibTeX generation."
        ),
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--input-records",
        type=Path,
        help="Offline JSON/JSONL/CSV/RIS/XML (incl. raw Europe PMC JSON and arXiv Atom XML) file.",
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help="Enable polite-pool live API harvesting (OpenAlex with discipline-aware fallback).",
    )
    parser.add_argument("--source", choices=VALID_LIVE_SOURCES, default="auto", help="Live search API source (default: auto = OpenAlex with discipline-aware fallback).")
    parser.add_argument("--discipline", default="", help="Optional discipline profile slug guiding auto fallback (e.g., computational-ai, materials-chemical, life-medical).")
    parser.add_argument("--year-min", type=int, default=None, help="Optional inclusive minimum publication year filter.")
    parser.add_argument("--year-max", type=int, default=None, help="Optional inclusive maximum publication year filter.")
    parser.add_argument("--query", default="", help="Search query string (optional when --query-matrix or --from-question-matrix is given).")
    parser.add_argument(
        "--query-matrix",
        type=Path,
        default=None,
        help="Optional 01_query_matrix.json with facet blocks (population_target, intervention_platform, outcome_context, exclusion_terms).",
    )
    parser.add_argument(
        "--from-question-matrix",
        type=Path,
        default=None,
        help="Optional discovery/01_question_matrix.json to execute per-question/batch retrieval mapped to section_id/question_id/batch_id.",
    )
    parser.add_argument(
        "--batch-id",
        default="",
        help="Optional single batch_id filter when using --from-question-matrix (e.g., B01).",
    )
    parser.add_argument(
        "--out-section-batches",
        type=Path,
        default=None,
        help="Output JSON path directly consumable by chunked_curator.py --mode section-batches.",
    )
    parser.add_argument(
        "--probe",
        action="store_true",
        help="Run fast pre-harvest yield diagnostics without downloading full texts.",
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=None,
        help="Optional resumable cursor/page checkpoint JSON path (e.g., data/cache/harvest_checkpoint.json).",
    )
    parser.add_argument(
        "--source-provenance",
        choices=sorted(VALID_SOURCE_PROVENANCE),
        default="db_search",
        help="Default source_provenance tag when absent on input records (default: db_search).",
    )
    parser.add_argument(
        "--mailto",
        default="",
        help="Polite-pool contact email (required with --live).",
    )
    parser.add_argument(
        "--api-key",
        default="",
        help="Optional OpenAlex API key (defaults to OPENALEX_API_KEY env var) for 15000+ harvesting.",
    )
    parser.add_argument(
        "--per-page",
        type=int,
        default=100,
        help="Cursor pagination page size (default: 100, max: 200 OpenAlex / 100 Europe PMC).",
    )
    parser.add_argument(
        "--enrich-limit",
        type=int,
        default=0,
        help="Optional cap on live Unpaywall/Europe PMC enrichment lookups (0 = all deduped).",
    )
    parser.add_argument(
        "--max-candidates",
        type=int,
        default=2000,
        help="Hard cap on unique candidate records to process (default: 2000; supports 15000+ with API key).",
    )
    parser.add_argument(
        "--unpaywall-url",
        default="https://api.unpaywall.org/v2",
        help="Unpaywall base URL (deprecated /v2/search is strictly blocked).",
    )
    parser.add_argument(
        "--no-xml-first",
        action="store_true",
        help="Disable XML-first full-text prioritization.",
    )
    parser.add_argument(
        "--primary-only",
        action="store_true",
        help="Exclude review articles (PUB_TYPE:'Review') in Europe PMC live queries when available.",
    )
    parser.add_argument(
        "--queue-csv",
        type=Path,
        default=Path("requests/author_pdf_queue.csv"),
        help="Output CSV path for paywalled/abstract-only items.",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Optional output JSON path for the unified report containing top-level 'records'.",
    )
    parser.add_argument(
        "--out-jsonl",
        type=Path,
        default=None,
        help="Optional output JSONL path (e.g., discovery/02_corpus_unified.jsonl).",
    )
    parser.add_argument(
        "--out-bib",
        type=Path,
        default=None,
        help="Optional output BibTeX path (e.g., references/library.bib) keyed to citekey/record_id.",
    )
    parser.add_argument(
        "--stdout-json",
        action="store_true",
        help="Emit full JSON report to stdout even when --out-json or --out-section-batches is written.",
    )
    args = parser.parse_args(argv)

    try:
        assert_unpaywall_url_allowed(args.unpaywall_url)
        if args.max_candidates < 1:
            raise ValueError("--max-candidates must be >= 1.")
        if args.year_min is not None and args.year_max is not None and args.year_min > args.year_max:
            raise ValueError("--year-min must be <= --year-max.")

        query_matrix_meta = compile_query_matrix(args.query_matrix) if args.query_matrix else None
        qm_questions = (
            load_question_matrix(args.from_question_matrix, batch_id=args.batch_id)
            if args.from_question_matrix is not None
            else None
        )

        if args.live:
            if not args.mailto.strip():
                raise ValueError("--mailto is required when using --live.")
            api_key = args.api_key.strip() or os.environ.get("OPENALEX_API_KEY", "").strip()
            if qm_questions is not None:
                section_batches = run_question_batch_mapping(
                    questions=qm_questions,
                    unified_records=[],
                    live=True,
                    mailto=args.mailto.strip(),
                    max_candidates=args.max_candidates,
                    unpaywall_base=args.unpaywall_url,
                    api_key=api_key,
                    per_page=args.per_page,
                    xml_first=not args.no_xml_first,
                    source=args.source,
                    year_min=args.year_min,
                    year_max=args.year_max,
                    discipline=args.discipline,
                )
                report = process_metadata(
                    raw_records=section_batches["records"],
                    max_candidates=args.max_candidates,
                    xml_first=not args.no_xml_first,
                    default_source_provenance=args.source_provenance,
                    query_matrix_meta=query_matrix_meta,
                    probe=args.probe,
                    year_min=args.year_min,
                    year_max=args.year_max,
                )
                report["question_batches"] = {
                    "questions_processed": section_batches["questions_processed"],
                    "batches": section_batches["batches"],
                    "total_mapped_records": section_batches["total_mapped_records"],
                }
                if args.out_section_batches is not None:
                    args.out_section_batches.parent.mkdir(parents=True, exist_ok=True)
                    args.out_section_batches.write_text(json.dumps(section_batches, indent=2) + "\n", encoding="utf-8")
            else:
                effective_query = args.query.strip() or (
                    query_matrix_meta["compiled_search_string"] if query_matrix_meta else ""
                )
                if not effective_query:
                    raise ValueError("--query, --query-matrix, or --from-question-matrix is required when using --live.")
                raw_records = _live_fetch_records(
                    query=effective_query,
                    mailto=args.mailto.strip(),
                    max_candidates=args.max_candidates,
                    unpaywall_base=args.unpaywall_url,
                    api_key=api_key,
                    enrich_limit=args.enrich_limit,
                    per_page=args.per_page,
                    checkpoint_path=args.checkpoint,
                    probe=args.probe,
                    source=args.source,
                    year_min=args.year_min,
                    year_max=args.year_max,
                    discipline=args.discipline,
                    primary_only=args.primary_only,
                )
                report = process_metadata(
                    raw_records=raw_records,
                    max_candidates=args.max_candidates,
                    xml_first=not args.no_xml_first,
                    default_source_provenance=args.source_provenance,
                    query_matrix_meta=query_matrix_meta,
                    probe=args.probe,
                    year_min=args.year_min,
                    year_max=args.year_max,
                )
        else:
            raw_records = load_fixture_records(args.input_records)
            report = process_metadata(
                raw_records=raw_records,
                max_candidates=args.max_candidates,
                xml_first=not args.no_xml_first,
                default_source_provenance=args.source_provenance,
                query_matrix_meta=query_matrix_meta,
                probe=args.probe,
                year_min=args.year_min,
                year_max=args.year_max,
            )
            if qm_questions is not None:
                section_batches = run_question_batch_mapping(
                    questions=qm_questions,
                    unified_records=report["records"],
                    live=False,
                )
                report["question_batches"] = {
                    "questions_processed": section_batches["questions_processed"],
                    "batches": section_batches["batches"],
                    "total_mapped_records": section_batches["total_mapped_records"],
                }
                if args.out_section_batches is not None:
                    args.out_section_batches.parent.mkdir(parents=True, exist_ok=True)
                    args.out_section_batches.write_text(json.dumps(section_batches, indent=2) + "\n", encoding="utf-8")

        if args.checkpoint is not None and not args.live:
            _save_checkpoint(
                args.checkpoint,
                {
                    "cursor": "OFFLINE_DONE",
                    "pages_fetched": 1,
                    "records_fetched": len(report["records"]),
                },
            )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if not args.probe:
        args.queue_csv.parent.mkdir(parents=True, exist_ok=True)
        with args.queue_csv.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(
                fh,
                fieldnames=["normalized_doi", "title", "access", "provenance_candidate"],
                lineterminator="\n",
            )
            writer.writeheader()
            writer.writerows(report["paywall_queue"])

        if args.out_jsonl is not None:
            args.out_jsonl.parent.mkdir(parents=True, exist_ok=True)
            args.out_jsonl.write_text(
                "\n".join(json.dumps(r) for r in report["records"]) + ("\n" if report["records"] else ""),
                encoding="utf-8",
            )

        if args.out_bib is not None:
            args.out_bib.parent.mkdir(parents=True, exist_ok=True)
            args.out_bib.write_text(render_bibtex(report["records"]), encoding="utf-8")

    output_text = json.dumps(report, indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(output_text + "\n", encoding="utf-8")

    for flag in report["author_overmerge_flags"]:
        print(
            f"WARNING: OpenAlex author overmerge suspected for {flag['doi']} "
            f"(observed_orcids={flag['observed_orcids']}).",
            file=sys.stderr,
        )

    if (args.out_json is not None or args.out_section_batches is not None) and not args.stdout_json:
        summary: dict[str, Any] = {
            "schema_version": report["schema_version"],
            "probe_mode": report["probe_mode"],
            "counts": report["counts"],
            "probe_diagnostics": report["probe_diagnostics"],
        }
        if "question_batches" in report:
            summary["question_batches"] = report["question_batches"]
        if args.out_json is not None:
            summary["out_json"] = args.out_json.as_posix()
        if args.out_jsonl is not None:
            summary["out_jsonl"] = args.out_jsonl.as_posix()
        if args.out_section_batches is not None:
            summary["out_section_batches"] = args.out_section_batches.as_posix()
        print(json.dumps(summary, indent=2))
    else:
        print(output_text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
