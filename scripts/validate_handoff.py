#!/usr/bin/env python3
"""Deterministic validator for Principia R&D Nano-Agent handoff envelopes."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")

REQUIRED_KEYS = (
    "contract_version",
    "run_id",
    "agent_role",
    "skill_id",
    "inputs",
    "provenance_floor",
    "exit_code",
    "status",
    "artifacts",
    "errors",
)

AGENT_ROLES = {"main", "sub", "nano"}
PROVENANCE_TIERS = {"T1", "T2", "T3", "T4", "T5"}
STATUS_VALUES = {"PASS", "FAIL", "BLOCKED"}
READ_DEPTH_VALUES = {"FULL_TEXT", "TARGETED_PASSAGES", "ABSTRACT_ONLY"}


def _tier_prefix(raw: str) -> str | None:
    t = raw.strip().upper()
    for prefix in ("T1", "T2", "T3", "T4", "T5"):
        if t == prefix or t.startswith(f"{prefix}_"):
            return prefix
    return None


def _tier_rank(tier: str) -> int:
    return int(tier[1])


def _check_records_provenance(
    records: list[Any],
    floor_tier: str,
    context: str,
    violations: list[str],
) -> None:
    floor_rank = _tier_rank(floor_tier)
    for idx, item in enumerate(records, start=1):
        if not isinstance(item, dict):
            violations.append(f"{context}[{idx}] must be an object.")
            continue

        if context == "artifacts" and (
            not isinstance(item.get("path"), str) or not item["path"].strip()
        ):
            violations.append(f"artifacts[{idx}] missing non-empty 'path'.")

        raw_tier = item.get("provenance_tier") or item.get("tier")
        raw_depth = item.get("read_depth")
        raw_status = item.get("status")

        tier_prefix: str | None = None
        if raw_tier is not None:
            if not isinstance(raw_tier, str):
                violations.append(f"{context}[{idx}] provenance_tier must be a string.")
            else:
                tier_prefix = _tier_prefix(raw_tier)
                if tier_prefix is None:
                    violations.append(
                        f"{context}[{idx}] invalid provenance_tier {raw_tier!r}."
                    )
                else:
                    if tier_prefix == "T5" and context == "artifacts":
                        violations.append(
                            f"{context}[{idx}] carries prohibited T5 speculation."
                        )
                    if _tier_rank(tier_prefix) > floor_rank:
                        violations.append(
                            f"{context}[{idx}] tier '{raw_tier}' violates provenance_floor '{floor_tier}'."
                        )

        if raw_depth is not None:
            if not isinstance(raw_depth, str) or raw_depth not in READ_DEPTH_VALUES:
                violations.append(
                    f"{context}[{idx}] invalid read_depth {raw_depth!r}; expected one of {sorted(READ_DEPTH_VALUES)}."
                )
            elif tier_prefix == "T4" and raw_depth == "FULL_TEXT":
                violations.append(
                    f"{context}[{idx}] provenance violation: T4 record cannot claim read_depth 'FULL_TEXT'."
                )

        if (
            tier_prefix == "T4"
            and isinstance(raw_status, str)
            and raw_status.strip().upper() == "FULL_TEXT"
        ):
            violations.append(
                f"{context}[{idx}] provenance violation: T4 record cannot claim status 'FULL_TEXT'."
            )

        sha = item.get("sha256")
        if sha is not None and (not isinstance(sha, str) or not SHA256_RE.match(sha)):
            violations.append(f"{context}[{idx}] invalid sha256 digest {sha!r}.")


def validate_handoff(payload: Any) -> tuple[dict[str, Any], bool]:
    violations: list[str] = []

    if not isinstance(payload, dict):
        return {"valid": False, "violations": ["Root JSON value must be an object."]}, False

    missing = [k for k in REQUIRED_KEYS if k not in payload]
    if missing:
        violations.append(f"Missing required keys: {missing}")

    extra = [k for k in payload.keys() if k not in REQUIRED_KEYS]
    if extra:
        violations.append(f"Unexpected keys (additionalProperties=false): {extra}")

    cv = payload.get("contract_version")
    if not isinstance(cv, str) or not SEMVER_RE.match(cv):
        violations.append(f"Invalid contract_version {cv!r}; expected semver X.Y.Z.")

    for key in ("run_id", "skill_id"):
        val = payload.get(key)
        if not isinstance(val, str) or not val.strip():
            violations.append(f"'{key}' must be a non-empty string.")

    role = payload.get("agent_role")
    if role not in AGENT_ROLES:
        violations.append(f"Invalid agent_role {role!r}; expected one of {sorted(AGENT_ROLES)}.")

    floor = payload.get("provenance_floor")
    if floor not in PROVENANCE_TIERS:
        violations.append(
            f"Invalid provenance_floor {floor!r}; expected one of {sorted(PROVENANCE_TIERS)}."
        )

    status = payload.get("status")
    if status not in STATUS_VALUES:
        violations.append(f"Invalid status {status!r}; expected one of {sorted(STATUS_VALUES)}.")

    exit_code = payload.get("exit_code")
    if isinstance(exit_code, bool) or not isinstance(exit_code, int) or exit_code < 0:
        violations.append(f"Invalid exit_code {exit_code!r}; expected integer >= 0.")

    inputs = payload.get("inputs")
    if not isinstance(inputs, dict):
        violations.append("'inputs' must be an object.")
    else:
        paths = inputs.get("paths")
        if paths is not None and (
            not isinstance(paths, list)
            or not all(isinstance(p, str) and p.strip() for p in paths)
        ):
            violations.append("'inputs.paths' must be a list of non-empty strings.")
        md_handoffs = inputs.get("markdown_handoffs")
        if md_handoffs is not None:
            md_stage_re = re.compile(
                r"^(?:.+/)?(?:\d+[_-])?(?:evidence-brief|problem-options|citation-audit|interpretation-memo|rebuttal-delta|trust-cards|critique-diff|preflight-report|scoping-map|critical-audit)[-_][a-zA-Z0-9._-]+\.md$"
            )
            if not isinstance(md_handoffs, list) or not all(
                isinstance(p, str) and md_stage_re.match(p) for p in md_handoffs
            ):
                violations.append(
                    "'inputs.markdown_handoffs' entries must match stage-prefixed [<NN>_]<stage>[-_]<slug>.md naming."
                )
        payloads = inputs.get("payloads")
        if payloads is not None:
            if not isinstance(payloads, list):
                violations.append("'inputs.payloads' must be a list of objects.")
            elif floor in PROVENANCE_TIERS:
                _check_records_provenance(payloads, floor, "inputs.payloads", violations)

    artifacts = payload.get("artifacts")
    if not isinstance(artifacts, list):
        violations.append("'artifacts' must be a list.")
    elif floor in PROVENANCE_TIERS:
        _check_records_provenance(artifacts, floor, "artifacts", violations)

    errors = payload.get("errors")
    if not isinstance(errors, list) or not all(isinstance(e, str) for e in errors):
        violations.append("'errors' must be a list of strings.")

    if status == "PASS":
        if exit_code != 0:
            violations.append(f"Status 'PASS' requires exit_code 0, got {exit_code!r}.")
        if isinstance(errors, list) and len(errors) > 0:
            violations.append("Status 'PASS' cannot have non-empty 'errors'.")
    elif status in ("FAIL", "BLOCKED"):
        if exit_code == 0:
            violations.append(f"Status '{status}' requires non-zero exit_code.")
        violations.append(f"Handoff status is '{status}' (non-zero gate exit).")

    passed = len(violations) == 0
    return {
        "valid": passed,
        "status": status,
        "agent_role": role,
        "skill_id": payload.get("skill_id"),
        "provenance_floor": floor,
        "violations": violations,
    }, passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="validate_handoff.py",
        description="Validate a Nano-Agent handoff JSON file against schemas/nano-handoff.schema.json and provenance rules.",
    )
    parser.add_argument("--input", required=True, type=Path, help="Path to handoff JSON file.")
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"ERROR: Handoff file not found: {args.input}", file=sys.stderr)
        return 1

    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"ERROR: Invalid JSON in {args.input}: {exc}", file=sys.stderr)
        return 1

    report, passed = validate_handoff(payload)
    for v in report["violations"]:
        print(f"ERROR: {v}", file=sys.stderr)

    print(json.dumps(report, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
