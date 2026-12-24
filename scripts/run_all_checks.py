#!/usr/bin/env python3
"""Unified deterministic test runner for the principia-rd-kernel repository."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CheckSpec:
    name: str
    cmd: tuple[str, ...]
    expected_exit: int


def build_checks(tmp_dir: Path) -> list[CheckSpec]:
    return [
        CheckSpec(
            name="validate_kernel",
            cmd=(sys.executable, "scripts/validate_kernel.py"),
            expected_exit=0,
        ),
        CheckSpec(
            name="verify_sources (fixture)",
            cmd=(
                sys.executable,
                ".agents/skills/source-acquisition-and-doi-gate/scripts/verify_sources.py",
                "--input",
                "tests/fixtures/sample_sources.jsonl",
                "--output-csv",
                str(tmp_dir / "author_pdf_queue.csv"),
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="ingest_exports (fixture)",
            cmd=(
                sys.executable,
                ".agents/skills/external-tool-ingestor/scripts/ingest_exports.py",
                "--input",
                "tests/fixtures/mixed_exports.json",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="audit_ledger_and_tables (fixture)",
            cmd=(
                sys.executable,
                ".agents/skills/contradiction-and-reconciler/scripts/audit_ledger_and_tables.py",
                "--input",
                "tests/fixtures/audit_input.json",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="lint_manuscript (fixture)",
            cmd=(
                sys.executable,
                ".agents/skills/grounded-humanizer-and-linter/scripts/lint_manuscript.py",
                "--input",
                "tests/fixtures/sample_manuscript.md",
                "--targets",
                "Fig.1,Table.1",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="score_review_gate (fail fixture)",
            cmd=(
                sys.executable,
                ".agents/skills/adversarial-review-board/scripts/score_review_gate.py",
                "--input",
                "tests/fixtures/sample_scorecard_fail.json",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="score_review_gate (pass fixture)",
            cmd=(
                sys.executable,
                ".agents/skills/adversarial-review-board/scripts/score_review_gate.py",
                "--input",
                "tests/fixtures/sample_scorecard_pass.json",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="validate_handoff (valid fixture)",
            cmd=(
                sys.executable,
                "scripts/validate_handoff.py",
                "--input",
                "tests/fixtures/handoff_valid.json",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="validate_handoff (invalid fixture)",
            cmd=(
                sys.executable,
                "scripts/validate_handoff.py",
                "--input",
                "tests/fixtures/handoff_invalid.json",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="validate_handoff (trust-cards)",
            cmd=(
                sys.executable,
                "scripts/validate_handoff.py",
                "--input",
                "tests/fixtures/handoff_trust_cards_valid.json",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="verify_quotes (invalid fixture)",
            cmd=(
                sys.executable,
                ".agents/skills/prisma-s-calibration/scripts/verify_quotes.py",
                "--corpus",
                "tests/fixtures/quote_corpus.json",
                "--claims",
                "tests/fixtures/quote_claims_invalid.json",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="check_effect_parity (valid)",
            cmd=(
                sys.executable,
                ".agents/skills/stats-meta-reconciler/scripts/check_effect_parity.py",
                "--input",
                "tests/fixtures/stats_parity_valid.json",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="check_effect_parity (invalid)",
            cmd=(
                sys.executable,
                ".agents/skills/stats-meta-reconciler/scripts/check_effect_parity.py",
                "--input",
                "tests/fixtures/stats_parity_invalid.json",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="verify_sources (clean valid)",
            cmd=(
                sys.executable,
                ".agents/skills/source-acquisition-and-doi-gate/scripts/verify_sources.py",
                "--input",
                "tests/fixtures/clean_sources_valid.jsonl",
                "--output-csv",
                str(tmp_dir / "clean_queue.csv"),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="verify_sources (retracted invalid)",
            cmd=(
                sys.executable,
                ".agents/skills/source-acquisition-and-doi-gate/scripts/verify_sources.py",
                "--input",
                "tests/fixtures/retracted_sources_invalid.jsonl",
                "--output-csv",
                str(tmp_dir / "retracted_queue.csv"),
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="snowball_delta (valid)",
            cmd=(
                sys.executable,
                ".agents/skills/prisma-s-calibration/scripts/snowball_delta.py",
                "--graph",
                "tests/fixtures/snowball_graph_valid.json",
                "--ledger",
                "tests/fixtures/snowball_ledger.jsonl",
                "--since",
                "2025-01-01",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="snowball_delta (invalid)",
            cmd=(
                sys.executable,
                ".agents/skills/prisma-s-calibration/scripts/snowball_delta.py",
                "--graph",
                "tests/fixtures/snowball_graph_invalid.json",
                "--ledger",
                "tests/fixtures/snowball_ledger.jsonl",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="audit_extraction_matrix (valid)",
            cmd=(
                sys.executable,
                ".agents/skills/prisma-s-calibration/scripts/audit_extraction_matrix.py",
                "--input",
                "tests/fixtures/extraction_matrix_valid.json",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="audit_extraction_matrix (invalid)",
            cmd=(
                sys.executable,
                ".agents/skills/prisma-s-calibration/scripts/audit_extraction_matrix.py",
                "--input",
                "tests/fixtures/extraction_matrix_invalid.json",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="build_trust_cards (valid)",
            cmd=(
                sys.executable,
                ".agents/skills/contradiction-and-reconciler/scripts/build_trust_cards.py",
                "--input",
                "tests/fixtures/trust_cards_valid.json",
                "--out-md",
                str(tmp_dir / "trust_cards.md"),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="build_trust_cards (invalid)",
            cmd=(
                sys.executable,
                ".agents/skills/contradiction-and-reconciler/scripts/build_trust_cards.py",
                "--input",
                "tests/fixtures/trust_cards_invalid.json",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="verify_cite_slots (valid)",
            cmd=(
                sys.executable,
                ".agents/skills/grounded-humanizer-and-linter/scripts/verify_cite_slots.py",
                "--input",
                "tests/fixtures/cite_slots_valid.md",
                "--ledger",
                "tests/fixtures/cite_slots_ledger.jsonl",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="verify_cite_slots (invalid)",
            cmd=(
                sys.executable,
                ".agents/skills/grounded-humanizer-and-linter/scripts/verify_cite_slots.py",
                "--input",
                "tests/fixtures/cite_slots_invalid.md",
                "--ledger",
                "tests/fixtures/cite_slots_ledger.jsonl",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="preflight_check (valid)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_valid.qmd",
                "--profile",
                "ieee",
                "--ledger",
                "tests/fixtures/cite_slots_ledger.jsonl",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="preflight_check (invalid)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_invalid.md",
                "--profile",
                "ieee",
                "--ledger",
                "tests/fixtures/cite_slots_ledger.jsonl",
                "--max-tables",
                "1",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="protocol_spec (valid)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, re, sys; from pathlib import Path; "
                    "s=json.loads(Path('schemas/protocol-spec.schema.json').read_text()); "
                    "d=json.loads(Path('tests/fixtures/protocol_spec_valid.json').read_text()); "
                    "p=s['properties']; errs=[]; "
                    "[errs.append(k) for k in s['required'] if k not in d]; "
                    "errs += ['article_type'] if d.get('article_type') not in p['article_type']['enum'] else []; "
                    "errs += ['reporting_guideline'] if d.get('reporting_guideline') not in p['reporting_guideline']['enum'] else []; "
                    "errs += ['access_mode'] if d.get('access_mode') not in p['access_mode']['enum'] else []; "
                    "errs += ['max_candidates'] if not (isinstance(d.get('max_candidates'), int) and not isinstance(d.get('max_candidates'), bool) and d['max_candidates']>=1) else []; "
                    "errs += ['since_date'] if not re.match(r'^\\d{4}-\\d{2}-\\d{2}$', str(d.get('since_date',''))) else []; "
                    "errs += ['require_fulltext_for_synthesis'] if not isinstance(d.get('require_fulltext_for_synthesis'), bool) else []; "
                    "sys.exit(1 if errs else 0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="protocol_spec (invalid)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, re, sys; from pathlib import Path; "
                    "s=json.loads(Path('schemas/protocol-spec.schema.json').read_text()); "
                    "d=json.loads(Path('tests/fixtures/protocol_spec_invalid.json').read_text()); "
                    "p=s['properties']; errs=[]; "
                    "[errs.append(k) for k in s['required'] if k not in d]; "
                    "errs += ['article_type'] if d.get('article_type') not in p['article_type']['enum'] else []; "
                    "errs += ['reporting_guideline'] if d.get('reporting_guideline') not in p['reporting_guideline']['enum'] else []; "
                    "errs += ['access_mode'] if d.get('access_mode') not in p['access_mode']['enum'] else []; "
                    "errs += ['max_candidates'] if not (isinstance(d.get('max_candidates'), int) and not isinstance(d.get('max_candidates'), bool) and d['max_candidates']>=1) else []; "
                    "errs += ['since_date'] if not re.match(r'^\\d{4}-\\d{2}-\\d{2}$', str(d.get('since_date',''))) else []; "
                    "errs += ['require_fulltext_for_synthesis'] if not isinstance(d.get('require_fulltext_for_synthesis'), bool) else []; "
                    "sys.exit(1 if errs else 0)"
                ),
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="validate_handoff (scoping-map)",
            cmd=(
                sys.executable,
                "scripts/validate_handoff.py",
                "--input",
                "tests/fixtures/handoff_scoping_map_valid.json",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="fetch_open_metadata (offline)",
            cmd=(
                sys.executable,
                ".agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py",
                "--input-records",
                "tests/fixtures/open_metadata_records.json",
                "--max-candidates",
                "10",
                "--queue-csv",
                str(tmp_dir / "open_meta_queue.csv"),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="fetch_open_metadata (block v2/search)",
            cmd=(
                sys.executable,
                ".agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py",
                "--input-records",
                "tests/fixtures/open_metadata_records.json",
                "--unpaywall-url",
                "https://api.unpaywall.org/v2/search",
                "--queue-csv",
                str(tmp_dir / "blocked_queue.csv"),
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="litmap_gap_analyzer (valid)",
            cmd=(
                sys.executable,
                ".agents/skills/epistemic-perspective-engine/scripts/litmap_gap_analyzer.py",
                "--input",
                "tests/fixtures/litmap_corpus_valid.json",
                "--seed-idea",
                "botanical nanoemulsion stability",
                "--allow-small-seed",
                "--out-json",
                str(tmp_dir / "gap_map.json"),
                "--out-md",
                str(tmp_dir / "02_problem-options_sim.md"),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="litmap_gap_analyzer (thin seed)",
            cmd=(
                sys.executable,
                ".agents/skills/epistemic-perspective-engine/scripts/litmap_gap_analyzer.py",
                "--input",
                "tests/fixtures/litmap_corpus_valid.json",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="fetch->litmap pipe (50+ review)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; from pathlib import Path; "
                    f"h=Path({str(tmp_dir / 'harvest50.json')!r}); "
                    f"q=Path({str(tmp_dir / 'q50.csv')!r}); "
                    f"g=Path({str(tmp_dir / 'gap50.json')!r}); "
                    f"m=Path({str(tmp_dir / 'gap50.md')!r}); "
                    "r1=subprocess.run([sys.executable,'.agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py',"
                    "'--input-records','tests/fixtures/open_metadata_50plus_review_heavy.json','--out-json',str(h),'--queue-csv',str(q)],capture_output=True,text=True); "
                    "assert r1.returncode==0, r1.stderr; "
                    "hd=json.loads(h.read_text()); "
                    "assert isinstance(hd.get('records'),list) and len(hd['records'])>=50; "
                    "r2=subprocess.run([sys.executable,'.agents/skills/epistemic-perspective-engine/scripts/litmap_gap_analyzer.py',"
                    "'--input',str(h),'--seed-idea','botanical nanoemulsion','--out-json',str(g),'--out-md',str(m)],capture_output=True,text=True); "
                    "assert r2.returncode==0, r2.stderr; "
                    "gd=json.loads(g.read_text()); "
                    "assert gd['counts']['active_non_retracted']>=50; "
                    "assert gd['counts']['primary_study_count']==2; "
                    "assert gd['counts']['review_saturation_ratio']>0.9; "
                    "assert len(gd['simulated_ideas'])==5; "
                    "assert all(i['recommended_article_type']!='systematic-review' for i in gd['simulated_ideas']); "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="litmap_gap_analyzer (all retracted)",
            cmd=(
                sys.executable,
                ".agents/skills/epistemic-perspective-engine/scripts/litmap_gap_analyzer.py",
                "--input",
                "tests/fixtures/litmap_corpus_invalid_retracted.json",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="screen_corpus_funnel (valid)",
            cmd=(
                sys.executable,
                ".agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py",
                "--input",
                "tests/fixtures/funnel_corpus.json",
                "--seed-dois",
                "10.1000/seed.001",
                "--seed-concepts",
                "neem,nanoemulsion",
                "--negative-terms",
                "perovskite",
                "--target-fit-min",
                "1",
                "--target-fit-max",
                "10",
                "--out-funnel",
                str(tmp_dir / "screening_funnel.json"),
                "--out-prisma",
                str(tmp_dir / "prisma_counts.json"),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="screen_corpus_funnel (PRISMA drift)",
            cmd=(
                sys.executable,
                ".agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py",
                "--verify-prisma",
                "tests/fixtures/prisma_counts_invalid.json",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="verify_sources (JATS+corrigendum)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; from pathlib import Path; "
                    f"q=Path({str(tmp_dir / 'jats_q.csv')!r}); "
                    f"o=Path({str(tmp_dir / 'jats_out.json')!r}); "
                    "r=subprocess.run([sys.executable,'.agents/skills/source-acquisition-and-doi-gate/scripts/verify_sources.py',"
                    "'--input','tests/fixtures/jats_corrigendum_sources.jsonl','--output-csv',str(q),'--out-json',str(o)],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(o.read_text()); "
                    "assert len(d['correction_flags'])==2; "
                    "assert all(x['provenance_candidate']=='T2_FULLTEXT_LOCAL' for x in d['records']); "
                    "assert 'correction_flags=' in r.stderr; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="audit_extraction (PRISMA pass)",
            cmd=(
                sys.executable,
                ".agents/skills/prisma-s-calibration/scripts/audit_extraction_matrix.py",
                "--input",
                "tests/fixtures/extraction_matrix_valid.json",
                "--identified-count",
                "5",
                "--duplicates-removed",
                "2",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="audit_extraction (PRISMA drift)",
            cmd=(
                sys.executable,
                ".agents/skills/prisma-s-calibration/scripts/audit_extraction_matrix.py",
                "--input",
                "tests/fixtures/extraction_matrix_valid.json",
                "--identified-count",
                "10",
                "--duplicates-removed",
                "2",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="preflight_rct (CONSORT-2025 valid)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_rct_valid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "original-research",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="preflight_rct (CONSORT-2010 invalid)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_rct_invalid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "original-research",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="preflight_sr (PRISMA valid)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_sr_valid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "systematic-review",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="preflight_sr (PRISMA invalid)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_sr_invalid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "systematic-review",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="preflight_fidelity (bib+corpus ok)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_fidelity_valid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "systematic-review",
                "--bib",
                "tests/fixtures/sample_library.bib",
                "--corpus",
                "tests/fixtures/fidelity_corpus.json",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="preflight_fidelity (clay zero fail)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_clay_invalid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "systematic-review",
                "--bib",
                "tests/fixtures/sample_library.bib",
                "--corpus",
                "tests/fixtures/fidelity_corpus.json",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="preflight_bib (missing key fail)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_bib_invalid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "systematic-review",
                "--bib",
                "tests/fixtures/sample_library.bib",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="preflight_scoping (no RoB ok)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_scoping_valid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "scoping-review",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="preflight_critical (valid)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_critical_valid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "critical-review",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="preflight_critical (invalid)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_critical_invalid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "critical-review",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="preflight_empirical (non-RCT ok)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_empirical_valid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "original-research-empirical",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="preflight_comp (valid)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_computational_valid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "original-research-computational",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="preflight_comp (invalid)",
            cmd=(
                sys.executable,
                ".agents/skills/publisher-compiler/scripts/preflight_check.py",
                "--input",
                "tests/fixtures/preflight_computational_invalid.md",
                "--profile",
                "elsevier",
                "--article-type",
                "original-research-computational",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="funnel (critical purposive mode)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; from pathlib import Path; "
                    f"f=Path({str(tmp_dir / 'crit_fn.json')!r}); p=Path({str(tmp_dir / 'crit_pr.json')!r}); "
                    "r=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py',"
                    "'--input','tests/fixtures/funnel_corpus.json','--article-type','critical-review',"
                    "'--out-funnel',str(f),'--out-prisma',str(p)],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(f.read_text()); "
                    "assert d['retrieval_mode']=='purposive_snowball'; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="funnel (SR exhaustive PRISMA mode)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; from pathlib import Path; "
                    f"f=Path({str(tmp_dir / 'sr_fn.json')!r}); p=Path({str(tmp_dir / 'sr_pr.json')!r}); "
                    "r=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py',"
                    "'--input','tests/fixtures/funnel_corpus.json','--article-type','systematic-review',"
                    "'--out-funnel',str(f),'--out-prisma',str(p)],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(f.read_text()); "
                    "assert d['retrieval_mode']=='exhaustive_prisma'; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="litmap (adaptive floors 15 vs 30)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; from pathlib import Path; "
                    f"s20=Path({str(tmp_dir / 's20.json')!r}); "
                    "raw=json.loads(Path('tests/fixtures/open_metadata_50plus_review_heavy.json').read_text())['records'][:20]; "
                    "s20.write_text(json.dumps({'records':raw})); "
                    "r_ok=subprocess.run([sys.executable,'.agents/skills/epistemic-perspective-engine/scripts/litmap_gap_analyzer.py',"
                    "'--input',str(s20),'--article-type','critical-review'],capture_output=True,text=True); "
                    "assert r_ok.returncode==0, r_ok.stderr; "
                    "assert json.loads(r_ok.stdout)['min_seeds']==15; "
                    "r_fail=subprocess.run([sys.executable,'.agents/skills/epistemic-perspective-engine/scripts/litmap_gap_analyzer.py',"
                    "'--input',str(s20),'--article-type','systematic-review'],capture_output=True,text=True); "
                    "assert r_fail.returncode==1; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="build_platform_bundles",
            cmd=(sys.executable, "scripts/build_platform_bundles.py"),
            expected_exit=0,
        ),
    ]


def run_checks(root: Path) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        checks = build_checks(Path(tmp))
        results: list[tuple[str, int, int, bool]] = []

        for spec in checks:
            proc = subprocess.run(
                spec.cmd,
                cwd=root,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            ok = proc.returncode == spec.expected_exit
            results.append((spec.name, spec.expected_exit, proc.returncode, ok))
            if not ok:
                print(f"--- FAILED STEP: {spec.name} ---", file=sys.stderr)
                if proc.stdout:
                    print(proc.stdout.rstrip(), file=sys.stderr)
                if proc.stderr:
                    print(proc.stderr.rstrip(), file=sys.stderr)

    print(f"{'Check':<36} {'Expected':>8} {'Actual':>8} {'Status':>8}")
    print("-" * 64)
    all_ok = True
    for name, exp, act, ok in results:
        status = "PASS" if ok else "FAIL"
        if not ok:
            all_ok = False
        print(f"{name:<36} {exp:>8} {act:>8} {status:>8}")

    return 0 if all_ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="run_all_checks.py",
        description="Run all kernel validators, fixture contract tests, and bundle checks sequentially.",
    )
    parser.parse_args(argv)
    root = Path(__file__).resolve().parent.parent
    return run_checks(root)


if __name__ == "__main__":
    sys.exit(main())
