#!/usr/bin/env python3
"""Verify drafted numeric metrics, units, signs, software versions, and identifiers against locked raw outputs."""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

NUM_UNIT_RE = re.compile(r"([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*([A-Za-z%µ°·/\^-]+)?")


def _safe_float(raw: Any) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    try:
        return float(str(raw).strip())
    except ValueError:
        return None


def load_raw_outputs(path: Path) -> tuple[dict[str, dict[str, Any]], dict[str, str], list[str]]:
    """Return (metrics_map, version_map, entity_tokens) from locked raw JSON or CSV."""
    if not path.is_file():
        raise FileNotFoundError(f"Raw outputs file not found: {path}")

    metrics: dict[str, dict[str, Any]] = {}
    versions: dict[str, str] = {}
    entities: list[str] = []

    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                norm = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k is not None}
                name = norm.get("metric") or norm.get("key") or norm.get("name") or ""
                if not name:
                    continue
                kind = (norm.get("kind") or norm.get("type") or "").lower()
                val_raw = norm.get("value") or ""
                unit = norm.get("unit") or ""
                if kind in {"entity", "identifier", "gene", "residue"}:
                    entities.append(val_raw or name)
                elif kind in {"software", "version"}:
                    versions[name] = val_raw
                else:
                    num = _safe_float(val_raw)
                    if num is not None:
                        metrics[name] = {"value": num, "unit": unit}
                    else:
                        versions[name] = val_raw
        return metrics, versions, entities

    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Raw outputs JSON must be an object.")

    raw_metrics = data.get("metrics") or {}
    if isinstance(raw_metrics, dict):
        for k, v in raw_metrics.items():
            if isinstance(v, dict):
                num = _safe_float(v.get("value"))
                if num is not None:
                    metrics[str(k)] = {"value": num, "unit": str(v.get("unit") or "").strip()}
            else:
                num = _safe_float(v)
                if num is not None:
                    metrics[str(k)] = {"value": num, "unit": ""}
    elif isinstance(raw_metrics, list):
        for item in raw_metrics:
            if isinstance(item, dict) and item.get("name"):
                num = _safe_float(item.get("value"))
                if num is not None:
                    metrics[str(item["name"])] = {"value": num, "unit": str(item.get("unit") or "").strip()}

    for dict_key in ("software", "versions", "parameters"):
        blk = data.get(dict_key)
        if isinstance(blk, dict):
            for k, v in blk.items():
                versions[str(k)] = str(v).strip()

    seeds = data.get("seeds")
    if isinstance(seeds, dict):
        for k, v in seeds.items():
            num = _safe_float(v)
            if num is not None:
                metrics[str(k)] = {"value": num, "unit": ""}
            else:
                versions[str(k)] = str(v).strip()

    for list_key in ("entities", "identifiers", "genes", "residues"):
        vals = data.get(list_key)
        if isinstance(vals, list):
            for item in vals:
                s = str(item).strip()
                if s and s not in entities:
                    entities.append(s)

    # Support flat top-level numeric/version keys
    reserved = {"metrics", "software", "versions", "parameters", "seeds", "entities", "identifiers", "genes", "residues", "schema_version", "run_id", "repo_commit_sha"}
    for k, v in data.items():
        if k in reserved:
            continue
        num = _safe_float(v)
        if num is not None and k not in metrics:
            metrics[str(k)] = {"value": num, "unit": ""}
        elif isinstance(v, str) and v.strip() and k not in versions:
            versions[str(k)] = v.strip()

    return metrics, versions, entities


def _extract_observed_metrics(text: str, metric_name: str) -> list[tuple[float, str, str]]:
    """Find inline (`RMSD 0.34 nm`, `RMSD = 0.34 nm`, `RMSD: 0.34 nm`) or table (`| RMSD | 0.34 nm |`) occurrences."""
    esc = re.escape(metric_name)
    hits: list[tuple[float, str, str]] = []

    # Markdown table row: | name | value [unit] |
    table_re = re.compile(
        rf"\|\s*`?{esc}`?\s*\|\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*([A-Za-z%µ°·/\^-]+)?\s*\|",
        re.IGNORECASE,
    )
    for m in table_re.finditer(text):
        num = _safe_float(m.group(1))
        if num is not None:
            hits.append((num, (m.group(2) or "").strip(), m.group(0)))

    # Inline key value: key [=|:|of|was|is] [space] value [unit]
    inline_re = re.compile(
        rf"(?<![A-Za-z0-9_]){esc}(?![A-Za-z0-9_])\s*(?:[:=]|of|was|is)?\s*`?([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*([A-Za-z%µ°·/\^-]+)?`?",
        re.IGNORECASE,
    )
    for m in inline_re.finditer(text):
        num = _safe_float(m.group(1))
        if num is not None:
            raw_unit = (m.group(2) or "").strip().rstrip(".,;:")
            hits.append((num, raw_unit, m.group(0)))

    # Deduplicate identical raw matches
    deduped: list[tuple[float, str, str]] = []
    seen: set[str] = set()
    for val, unit, raw in hits:
        sig = f"{val}|{unit}|{raw.strip()}"
        if sig not in seen:
            seen.add(sig)
            deduped.append((val, unit, raw.strip()))
    return deduped


def _entity_prefix(token: str) -> str:
    m = re.match(r"^([A-Za-z]{2,}\d*)", token)
    return m.group(1) if m else token[:3]


def _check_entities(text: str, entities: list[str]) -> tuple[list[str], int]:
    errors: list[str] = []
    matched = 0
    for ent in entities:
        # Exact presence check
        exact_re = re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(ent)}(?![A-Za-z0-9_-])")
        has_exact = bool(exact_re.search(text))
        if has_exact:
            matched += 1

        # Detect near-miss typo tokens sharing the same alphabetic stem (e.g., CYP9E2 -> CYP9A306)
        stem_match = re.match(r"^([A-Za-z]{3,})", ent)
        if stem_match:
            stem = stem_match.group(1)
            family_re = re.compile(rf"\b({re.escape(stem)}[A-Za-z0-9_-]+)\b")
            for fm in family_re.finditer(text):
                obs = fm.group(1)
                if obs != ent and obs not in entities:
                    # Only flag if same-length/digit-bearing identifier variant or case mismatch
                    if any(ch.isdigit() for ch in ent) and any(ch.isdigit() for ch in obs):
                        errors.append(
                            f"IDENTIFIER_MISMATCH: expected '{ent}', observed near-miss '{obs}'."
                        )
                    elif obs.lower() == ent.lower() and obs != ent:
                        errors.append(
                            f"IDENTIFIER_CASE_MISMATCH: expected '{ent}', observed '{obs}'."
                        )
        if not has_exact and not any(ent in e for e in errors):
            errors.append(f"MISSING_ENTITY: expected exact identifier '{ent}' not found in draft.")
    return errors, matched


def _check_versions(text: str, versions: dict[str, str]) -> tuple[list[str], int]:
    errors: list[str] = []
    checked = 0
    for name, expected_ver in versions.items():
        if not expected_ver:
            continue
        pat = re.compile(
            rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])\s*(?:[:=]|v|version)?\s*`?([A-Za-z0-9._-]+)`?",
            re.IGNORECASE,
        )
        hits = pat.findall(text)
        if not hits:
            continue
        for obs in hits:
            obs_clean = obs.strip().rstrip(".,;:")
            # Only compare tokens resembling a version/value (digit or matching prefix)
            if any(ch.isdigit() for ch in expected_ver) and not any(ch.isdigit() for ch in obs_clean):
                continue
            checked += 1
            if obs_clean != expected_ver:
                errors.append(
                    f"VERSION_MISMATCH: '{name}' expected '{expected_ver}', observed '{obs_clean}'."
                )
    return errors, checked


def verify_compute_outputs(
    draft_text: str,
    raw_outputs_path: Path,
    tolerance: float = 1e-4,
) -> tuple[dict[str, Any], list[str]]:
    metrics, versions, entities = load_raw_outputs(raw_outputs_path)
    errors: list[str] = []
    metric_checked = 0

    for name, spec in metrics.items():
        expected_val = spec["value"]
        expected_unit = spec["unit"]
        hits = _extract_observed_metrics(draft_text, name)
        for obs_val, obs_unit, raw_match in hits:
            metric_checked += 1
            if expected_unit and obs_unit and obs_unit.lower() != expected_unit.lower():
                # Avoid flagging plain trailing prose words unless short unit-like token
                if len(obs_unit) <= 8:
                    errors.append(
                        f"UNIT_MISMATCH: '{name}' expected unit '{expected_unit}', observed '{obs_unit}' in '{raw_match}'."
                    )
            if expected_val != 0 and obs_val != 0 and (expected_val > 0) != (obs_val > 0):
                errors.append(
                    f"SIGN_MISMATCH: '{name}' expected {expected_val} {expected_unit}, observed {obs_val} {obs_unit}."
                )
            elif not math.isclose(obs_val, expected_val, rel_tol=0.0, abs_tol=tolerance):
                errors.append(
                    f"VALUE_MISMATCH: '{name}' expected {expected_val}{(' ' + expected_unit) if expected_unit else ''}, "
                    f"observed {obs_val}{(' ' + obs_unit) if obs_unit else ''} (tol={tolerance})."
                )

    ver_errors, ver_checked = _check_versions(draft_text, versions)
    ent_errors, ent_matched = _check_entities(draft_text, entities)
    errors.extend(ver_errors)
    errors.extend(ent_errors)

    report = {
        "schema_version": "0.1.0",
        "raw_outputs": raw_outputs_path.as_posix(),
        "tolerance": tolerance,
        "metrics_in_raw": len(metrics),
        "metrics_checked": metric_checked,
        "versions_checked": ver_checked,
        "entities_expected": len(entities),
        "entities_matched": ent_matched,
        "verdict": "PASS" if not errors else "FAIL",
        "errors": errors,
    }
    return report, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verify_compute_outputs.py",
        description=(
            "Verify numeric metrics, signs, units, software versions, seeds, and exact "
            "entity/gene/residue identifiers in a drafted Markdown/QMD file against locked raw outputs."
        ),
    )
    parser.add_argument("--raw-outputs", required=True, type=Path, help="Locked raw computational/ML outputs JSON or CSV.")
    parser.add_argument("--input", required=True, type=Path, help="Drafted Markdown/QMD section to verify.")
    parser.add_argument("--tolerance", type=float, default=1e-4, help="Absolute floating-point tolerance (default: 1e-4).")
    parser.add_argument("--out-json", type=Path, default=None, help="Optional JSON report output path.")
    args = parser.parse_args(argv)

    try:
        if not args.input.is_file():
            raise FileNotFoundError(f"Draft file not found: {args.input}")
        if args.tolerance < 0:
            raise ValueError("--tolerance must be >= 0.")
        draft_text = args.input.read_text(encoding="utf-8")
        report, errors = verify_compute_outputs(draft_text, args.raw_outputs, tolerance=args.tolerance)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    out_text = json.dumps(report, indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(out_text + "\n", encoding="utf-8")

    for err in errors:
        print(f"ERROR: {err}", file=sys.stderr)
    print(out_text)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
