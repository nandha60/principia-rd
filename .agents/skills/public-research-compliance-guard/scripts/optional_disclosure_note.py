#!/usr/bin/env python3
"""Optional, non-blocking publisher-adapted AI-assistance disclosure note helper."""

from __future__ import annotations

import argparse
import sys

TEMPLATES: dict[str, str] = {
    "generic": (
        "During preparation of this manuscript, the authors used {tools} to assist with workflow organization, "
        "deterministic verification checks, and language editing. The authors independently verified all raw data, "
        "citations, statistical interpretations, and final text, and take full responsibility for the published work."
    ),
    "elsevier": (
        "During the preparation of this work the authors used {tools} solely to support structured evidence checks, "
        "formatting verification, and readability editing. After using these tools, the authors reviewed and verified "
        "all underlying data, references, interpretations, and final text as needed and take full responsibility for the content of the publication."
    ),
    "springer-nature": (
        "The authors used {tools} for auxiliary tasks including citation/consistency auditing, structural outline checks, "
        "and minor language refinement during manuscript preparation. All empirical data, literature citations, scientific "
        "interpretations, and final conclusions were independently verified and approved by the human authors."
    ),
    "wiley": (
        "The authors disclose the assistive use of {tools} for deterministic data/citation verification and copy-editing support "
        "during preparation of this manuscript. The authors independently verified every cited source, numerical result, "
        "interpretation, and sentence, assuming full scholarly accountability for the final manuscript."
    ),
    "frontiers": (
        "The authors acknowledge the use of {tools} solely for supportive organization, automated consistency checks, "
        "and language polishing during manuscript preparation. Human authors independently verified all data, citations, "
        "analyses, interpretations, and final text and remain solely responsible for the scientific accuracy of the article."
    ),
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="optional_disclosure_note.py",
        description=(
            "Optional, strictly non-blocking helper that emits a concise 2-sentence human-accountable "
            "assistance disclosure statement (always exits 0 on valid args)."
        ),
    )
    parser.add_argument(
        "--publisher",
        choices=sorted(TEMPLATES.keys()),
        default="generic",
        help="Publisher template style (default: generic).",
    )
    parser.add_argument(
        "--tools",
        default="local deterministic verification scripts and an LLM writing assistant",
        help="Comma-separated tool names to disclose.",
    )
    args = parser.parse_args(argv)
    tools_clean = args.tools.strip() or "local deterministic verification scripts and an LLM writing assistant"
    print(TEMPLATES[args.publisher].format(tools=tools_clean))
    return 0


if __name__ == "__main__":
    sys.exit(main())
