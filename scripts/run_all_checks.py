#!/usr/bin/env python3
"""Unified deterministic test runner for the episteme-rd-kernel repository."""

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
            name="fetch (query-matrix + probe)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; "
                    "r=subprocess.run([sys.executable,'.agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py',"
                    "'--input-records','tests/fixtures/collection_dedupe_3tier.json',"
                    "'--query-matrix','tests/fixtures/query_matrix_sample.json','--probe'],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(r.stdout); "
                    "assert d['probe_mode'] is True; "
                    "assert 'NOT (perovskite OR \"solar cell\")' in d['query_matrix']['compiled_boolean']; "
                    "assert d['probe_diagnostics']['missing_abstract_count']==2; "
                    "assert d['probe_diagnostics']['review_count']==1; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="fetch (3-tier dedupe+jsonl+bib)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, re, subprocess, sys; from pathlib import Path; "
                    f"cp=Path({str(tmp_dir / 'harvest_cp.json')!r}); "
                    f"jl=Path({str(tmp_dir / '02_corpus_unified.jsonl')!r}); "
                    f"bib=Path({str(tmp_dir / 'library.bib')!r}); "
                    f"q=Path({str(tmp_dir / 'v170_q.csv')!r}); "
                    "r=subprocess.run([sys.executable,'.agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py',"
                    "'--input-records','tests/fixtures/collection_dedupe_3tier.json',"
                    "'--query-matrix','tests/fixtures/query_matrix_sample.json',"
                    "'--checkpoint',str(cp),'--out-jsonl',str(jl),'--out-bib',str(bib),'--queue-csv',str(q)],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(r.stdout); "
                    "db=d['counts']['dedupe_breakdown']; "
                    "assert db=={'by_doi':1,'by_pmid_pmcid':1,'by_title_year_author':1}, db; "
                    "assert cp.is_file() and json.loads(cp.read_text())['records_fetched']==3; "
                    "rows=[json.loads(l) for l in jl.read_text().splitlines() if l.strip()]; "
                    "assert len(rows)==3; "
                    "assert {x['source_provenance'] for x in rows}=={'db_search','author_seed'}; "
                    "bib_keys=re.findall(r'@\\s*[A-Za-z]+\\s*\\{\\s*([^,\\s]+)\\s*,',bib.read_text()); "
                    "active_keys=[x['citekey'] for x in rows if not x['is_retracted']]; "
                    "assert bib_keys==active_keys, (bib_keys, active_keys); "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="litmap (5-signal + kill-switch)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; from pathlib import Path; "
                    f"oj=Path({str(tmp_dir / '03_landscape.json')!r}); "
                    f"om=Path({str(tmp_dir / '02_problem.md')!r}); "
                    "r=subprocess.run([sys.executable,'.agents/skills/epistemic-perspective-engine/scripts/litmap_gap_analyzer.py',"
                    "'--input','tests/fixtures/litmap_5signal_corpus.jsonl',"
                    "'--discipline','agricultural-nanobiotechnology','--allow-small-seed',"
                    "'--out-json',str(oj),'--out-md',str(om)],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(oj.read_text()); fg=d['five_signal_gaps']; "
                    "assert fg['scale_translation_cliff']['cliff_detected'] is True; "
                    "assert fg['contradiction_null_density']['signal_count']>=1; "
                    "assert fg['review_staleness_velocity']['is_stale'] is True; "
                    "assert fg['control_characterization_deficit']['evaluated'] is True; "
                    "assert 'dls_hydrodynamic_size' in fg['control_characterization_deficit']['missing_checks']; "
                    "assert len(fg['blocked_non_sequitur_pairs'])>=1; "
                    "assert all('kill_switch_risk' in i for i in d['simulated_ideas']); "
                    "assert 'Kill-Switch Risk' in om.read_text(); "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="funnel (gold-seed pass)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; from pathlib import Path; "
                    f"f=Path({str(tmp_dir / 'gs_ok.json')!r}); p=Path({str(tmp_dir / 'gs_ok_p.json')!r}); "
                    "r=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py',"
                    "'--input','tests/fixtures/funnel_gold_gray.json','--seed-dois','10.1016/j.gold.2025.001',"
                    "'--gold-seeds','10.1016/j.gold.2025.001','--negative-terms','perovskite',"
                    "'--target-fit-min','1','--target-fit-max','10','--out-funnel',str(f),'--out-prisma',str(p)],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(f.read_text()); "
                    "assert d['gold_seed_calibration']['recall']==1.0; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="funnel (gold-seed killed fail)",
            cmd=(
                sys.executable,
                ".agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py",
                "--input",
                "tests/fixtures/funnel_gold_gray.json",
                "--seed-dois",
                "10.1016/j.gold.2025.001",
                "--gold-seeds",
                "10.1016/j.retracted.2024.004",
                "--negative-terms",
                "perovskite",
                "--target-fit-min",
                "1",
                "--target-fit-max",
                "10",
                "--out-funnel",
                str(tmp_dir / "gs_fail.json"),
                "--out-prisma",
                str(tmp_dir / "gs_fail_p.json"),
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="funnel (3-bucket + kappa reconcile)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import csv, json, subprocess, sys; from pathlib import Path; "
                    f"f1=Path({str(tmp_dir / 'tb1.json')!r}); p1=Path({str(tmp_dir / 'tp1.json')!r}); "
                    f"qc=Path({str(tmp_dir / '05_adj.csv')!r}); "
                    f"f2=Path({str(tmp_dir / 'tb2.json')!r}); p2=Path({str(tmp_dir / 'tp2.json')!r}); "
                    "r1=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py',"
                    "'--input','tests/fixtures/funnel_gold_gray.json','--seed-dois','10.1016/j.gold.2025.001',"
                    "'--gold-seeds','10.1016/j.gold.2025.001','--negative-terms','perovskite',"
                    "'--gray-low','0.15','--gray-high','0.75','--out-adjudication-csv',str(qc),"
                    "'--target-fit-min','1','--target-fit-max','10','--out-funnel',str(f1),'--out-prisma',str(p1)],capture_output=True,text=True); "
                    "assert r1.returncode==0, r1.stderr; "
                    "hdr=list(csv.DictReader(qc.open()).fieldnames or []); "
                    "expected=['record_id','doi','title','year','score','triage_reason','reviewer_a_decision','reviewer_b_decision','author_final_decision','reason_code']; "
                    "assert hdr==expected, hdr; "
                    "d1=json.loads(f1.read_text()); "
                    "assert d1['prisma_counts']['gray_zone_pending']>=1; "
                    "r2=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py',"
                    "'--reconcile-adjudication','tests/fixtures/adjudicated_sample.csv','--funnel-in',str(f1),"
                    "'--out-funnel',str(f2),'--out-prisma',str(p2)],capture_output=True,text=True); "
                    "assert r2.returncode==0, r2.stderr; "
                    "d2=json.loads(f2.read_text()); "
                    "kappa=d2['adjudication_reconciliation']['inter_rater']['kappa']; "
                    "assert isinstance(kappa,(int,float)), kappa; "
                    "pc=d2['prisma_counts']; "
                    "assert (pc['identified']-pc['duplicates_removed'])==(pc['included_stratum_a']+pc['included_stratum_b']+pc['gray_zone_pending']+pc['excluded_coded']), pc; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="evidence_boundary (schema valid)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, sys; from pathlib import Path; "
                    "s=json.loads(Path('schemas/evidence-boundary.schema.json').read_text()); "
                    "d=json.loads(Path('tests/fixtures/evidence_boundary_valid.json').read_text()); "
                    "req=s['required']; "
                    "missing=[k for k in req if k not in d]; "
                    "assert not missing, missing; "
                    "assert d['writability_verdict'] in s['properties']['writability_verdict']['enum']; "
                    "assert isinstance(d['strict_confirmed_criteria'],list) and len(d['strict_confirmed_criteria'])>=1; "
                    "assert isinstance(d['control_equivalence_checks'],list) and len(d['control_equivalence_checks'])>=1; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="question_matrix (500ch PASS)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import csv, json, subprocess, sys; from pathlib import Path; "
                    f"oj=Path({str(tmp_dir / '01_qm.json')!r}); oc=Path({str(tmp_dir / '01_qm.csv')!r}); "
                    "r=subprocess.run([sys.executable,'.agents/skills/epistemic-perspective-engine/scripts/question_matrix_builder.py',"
                    "'--outline','tests/fixtures/outline_v2_valid.json',"
                    "'--evidence-boundary','tests/fixtures/evidence_boundary_valid.json',"
                    "'--target-count','70','--max-chars','500','--max-similarity','0.60',"
                    "'--batch-size','8','--prune-duplicates','--out-json',str(oj),'--out-csv',str(oc)],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(oj.read_text()); "
                    "assert d['verdict']=='PASS' and d['counts']['over_max_chars']==0; "
                    "assert d['counts']['kept_questions']>=1; "
                    "assert all(q['char_count']<=500 for q in d['questions']); "
                    "assert all(q['batch_id'].startswith('B') and q['question_id'].startswith('Q') for q in d['questions']); "
                    "rows=list(csv.DictReader(oc.open())); "
                    "assert len(rows)==len(d['questions']); "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="question_matrix (>500ch+dup FAIL)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import subprocess, sys; "
                    "r=subprocess.run([sys.executable,'.agents/skills/epistemic-perspective-engine/scripts/question_matrix_builder.py',"
                    "'--outline','tests/fixtures/outline_v2_invalid.json','--max-chars','500','--max-similarity','0.60'],capture_output=True,text=True); "
                    "assert r.returncode==1; "
                    "assert 'MAX_CHARS_EXCEEDED' in r.stderr and 'REDUNDANT_QUESTION' in r.stderr, r.stderr; "
                    "sys.exit(1)"
                ),
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="chunked_curator (scopus 150-row)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import csv, json, subprocess, sys; from pathlib import Path; "
                    f"sc=Path({str(tmp_dir / 'scopus_155.csv')!r}); "
                    f"sd=Path({str(tmp_dir / 'scopus_secs')!r}); "
                    f"mp=Path({str(tmp_dir / 'scopus_master')!r}); "
                    "fh=sc.open('w',newline=''); w=csv.DictWriter(fh,fieldnames=['DOI','Title','Abstract','Authors','Year','Source title','Document Type','quartile']); "
                    "w.writeheader(); "
                    "[w.writerow({'DOI':('10.1000/sc.1' if i in (1,2,3) else f'10.1000/sc.{i}'),"
                    "'Title':f'Encapsulated botanical nanoemulsion trial {i}',"
                    "'Abstract':('perovskite solar cell baseline' if i%15==0 else 'blank-vehicle control evaluated in trial'),"
                    "'Authors':'J. Smith; M. Lee','Year':'2025','Source title':'Ind. Crops','Document Type':'Article','quartile':'Q1'}) for i in range(1,156)]; "
                    "fh.close(); "
                    "r=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/chunked_curator.py',"
                    "'--mode','scopus-chunks','--input',str(sc),'--chunk-size','150',"
                    "'--evidence-boundary','tests/fixtures/evidence_boundary_valid.json',"
                    "'--out-sections-dir',str(sd),'--out-master',str(mp)],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(r.stdout); "
                    "assert d['total']==155 and d['duplicates']==2 and d['chunks_processed']==2; "
                    "assert d['total']==d['useful']+d['archived']+d['duplicates'], d; "
                    "assert d['archive_breakdown'].get('EXCL_OPPOSITE_QUESTION',0)>=1; "
                    "assert (mp/'master_reference_pool.csv').is_file() and (mp/'master_reference_pool.json').is_file(); "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="chunked_curator (section-batches)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; from pathlib import Path; "
                    f"sd=Path({str(tmp_dir / 'batch_secs')!r}); "
                    f"mp=Path({str(tmp_dir / 'batch_master')!r}); "
                    "r=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/chunked_curator.py',"
                    "'--mode','section-batches','--input','tests/fixtures/section_batches_sample.json',"
                    "'--evidence-boundary','tests/fixtures/evidence_boundary_valid.json',"
                    "'--out-sections-dir',str(sd),'--out-master',str(mp)],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(r.stdout); "
                    "assert d['unique_records']==5 and d['duplicates_merged']==1, d; "
                    "eb=d['evidence_boundary_counts']; "
                    "assert eb.get('strict_confirmed',0)>=1 and eb.get('adjacent_context',0)>=1 and eb.get('opposite_question_exclude',0)==1, eb; "
                    "qt=d['quality_tier_counts']; "
                    "assert qt.get('Q3_Q4_flagged',0)>=1 and qt.get('predatory_or_retracted_blocked',0)==1, qt; "
                    "assert (sd/'figure_blueprints_template.md').is_file(); "
                    "assert (sd/'section_3.1.csv').is_file() and (sd/'section_3.1.md').is_file(); "
                    "mrec=json.loads((mp/'master_reference_pool.json').read_text())['records']; "
                    "smith=next(x for x in mrec if x['doi']=='10.1016/j.indcrop.2016.001'); "
                    "assert smith['primary_section']=='3.1' and '3.2' in smith['cross_section_tags'], smith; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="verify_author_year_refs (valid)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import csv, json, subprocess, sys; from pathlib import Path; "
                    f"mc=Path({str(tmp_dir / 'mendeley_checklist.csv')!r}); "
                    "r=subprocess.run([sys.executable,'.agents/skills/grounded-humanizer-and-linter/scripts/verify_author_year_refs.py',"
                    "'--input','tests/fixtures/author_year_draft_valid.md',"
                    "'--master-pool','tests/fixtures/master_pool_v2_sample.json',"
                    "'--out-mendeley-csv',str(mc)],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(r.stdout); "
                    "assert d['verdict']=='PASS' and d['unique_matched_records']==4, d; "
                    "rows=list(csv.DictReader(mc.open())); "
                    "assert len(rows)==4 and [x['doi'] for x in rows]==["
                    "'10.1016/j.indcrop.2016.001','10.1021/acs.jafc.2020.002','10.1007/s11356-022-003','10.1016/j.agwat.2023.010']; "
                    "assert list(rows[0].keys())==['appearance_order','author_year_tag','doi','doi_url','title','journal','year','evidence_boundary','correction_flag']; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="verify_author_year_refs (invalid)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import subprocess, sys; "
                    "r=subprocess.run([sys.executable,'.agents/skills/grounded-humanizer-and-linter/scripts/verify_author_year_refs.py',"
                    "'--input','tests/fixtures/author_year_draft_invalid.md',"
                    "'--master-pool','tests/fixtures/master_pool_v2_sample.json'],capture_output=True,text=True); "
                    "assert r.returncode==1; "
                    "assert 'UNMATCHED_CITATION' in r.stderr and 'BLOCKED_SOURCE' in r.stderr and 'OPPOSITE_QUESTION_CITED_POSITIVE' in r.stderr, r.stderr; "
                    "sys.exit(1)"
                ),
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="v200b (qm->batches->packet)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; from pathlib import Path; "
                    f"sb=Path({str(tmp_dir / 'sb.json')!r}); "
                    f"qcsv=Path({str(tmp_dir / 'sb_q.csv')!r}); "
                    f"sdir=Path({str(tmp_dir / 'sb_secs')!r}); "
                    f"mp=Path({str(tmp_dir / 'sb_master')!r}); "
                    f"cont=Path({str(tmp_dir / 'continuity_14.md')!r}); "
                    f"pkt=Path({str(tmp_dir / 'packet_3.1.md')!r}); "
                    "cont.write_text('\\n'.join(f'- Prior point {i}' for i in range(1,15))+'\\n'); "
                    "r1=subprocess.run([sys.executable,'.agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py',"
                    "'--input-records','tests/fixtures/section_batches_sample.json',"
                    "'--from-question-matrix','tests/fixtures/question_matrix_mini.json',"
                    "'--out-section-batches',str(sb),'--queue-csv',str(qcsv)],capture_output=True,text=True); "
                    "assert r1.returncode==0, r1.stderr; "
                    "sbd=json.loads(sb.read_text()); "
                    "assert sbd['questions_processed']==2 and sbd['total_mapped_records']>=2, sbd; "
                    "r2=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/chunked_curator.py',"
                    "'--mode','section-batches','--input',str(sb),"
                    "'--evidence-boundary','tests/fixtures/evidence_boundary_valid.json',"
                    "'--out-sections-dir',str(sdir),'--out-master',str(mp)],capture_output=True,text=True); "
                    "assert r2.returncode==0, r2.stderr; "
                    "r3=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/chunked_curator.py',"
                    "'--mode','section-packet','--section-id','3.1',"
                    "'--master-pool',str(mp / 'master_reference_pool.json'),"
                    "'--prior-continuity',str(cont),'--out-packet',str(pkt)],capture_output=True,text=True); "
                    "assert r3.returncode==0, r3.stderr; "
                    "pd=json.loads(r3.stdout); "
                    "assert pd['active_records']>=1 and pd['continuity_truncated'] is True, pd; "
                    "pt=pkt.read_text(); "
                    "assert 'Allowed Inline Citations' in pt and 'truncated to 10 lines' in pt; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="verify_compute_outputs (valid)",
            cmd=(
                sys.executable,
                ".agents/skills/stats-meta-reconciler/scripts/verify_compute_outputs.py",
                "--raw-outputs",
                "tests/fixtures/raw_compute_outputs.json",
                "--input",
                "tests/fixtures/compute_draft_valid.md",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="verify_compute_outputs (invalid)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import subprocess, sys; "
                    "r=subprocess.run([sys.executable,'.agents/skills/stats-meta-reconciler/scripts/verify_compute_outputs.py',"
                    "'--raw-outputs','tests/fixtures/raw_compute_outputs.json',"
                    "'--input','tests/fixtures/compute_draft_invalid.md'],capture_output=True,text=True); "
                    "assert r.returncode==1; "
                    "assert 'VALUE_MISMATCH' in r.stderr and 'IDENTIFIER_MISMATCH' in r.stderr and 'VERSION_MISMATCH' in r.stderr, r.stderr; "
                    "sys.exit(1)"
                ),
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="atomic_notes->packet->verify_refs",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; from pathlib import Path; "
                    f"mp=Path({str(tmp_dir / 'an_master')!r}); "
                    f"sd=Path({str(tmp_dir / 'an_secs')!r}); "
                    f"pkt=Path({str(tmp_dir / 'an_pkt_3.1.md')!r}); "
                    f"dr=Path({str(tmp_dir / 'an_draft.md')!r}); "
                    f"mc=Path({str(tmp_dir / 'an_mendeley.csv')!r}); "
                    "r1=subprocess.run([sys.executable,'.agents/skills/external-tool-ingestor/scripts/ingest_strategy_inputs.py',"
                    "'--mode','atomic-notes','--input-dir','tests/fixtures/atomic_notes_sample',"
                    "'--out-master',str(mp),'--out-sections-dir',str(sd)],capture_output=True,text=True); "
                    "assert r1.returncode==0, r1.stderr; "
                    "assert json.loads(r1.stdout)['unique_records']==2; "
                    "r2=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/chunked_curator.py',"
                    "'--mode','section-packet','--section-id','3.1',"
                    "'--master-pool',str(mp/'master_reference_pool.json'),'--out-packet',str(pkt)],capture_output=True,text=True); "
                    "assert r2.returncode==0, r2.stderr; "
                    "assert json.loads(r2.stdout)['active_records']==2; "
                    "dr.write_text('Crosslinked shells stabilized droplets (Smith et al., 2016) vs bulk emulsions (Yoon et al., 2020).\\n'); "
                    "r3=subprocess.run([sys.executable,'.agents/skills/grounded-humanizer-and-linter/scripts/verify_author_year_refs.py',"
                    "'--input',str(dr),'--master-pool',str(mp/'master_reference_pool.json'),"
                    "'--out-mendeley-csv',str(mc)],capture_output=True,text=True); "
                    "assert r3.returncode==0, r3.stderr; "
                    "assert json.loads(r3.stdout)['unique_matched_records']==2; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="ingest_strategy (figures-first)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; from pathlib import Path; "
                    f"oj=Path({str(tmp_dir / 'ff_out.json')!r}); "
                    f"om=Path({str(tmp_dir / 'ff_out.md')!r}); "
                    "r=subprocess.run([sys.executable,'.agents/skills/external-tool-ingestor/scripts/ingest_strategy_inputs.py',"
                    "'--mode','figures-first','--figures-dir','tests/fixtures/figures_first_sample',"
                    "'--out-outline',str(oj),'--out-md',str(om)],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(oj.read_text()); "
                    "assert d['display_assets_count']==2 and d['requires_70_question_matrix'] is False; "
                    "assert d['drafting_order']==['2','3','4','1','0']; "
                    "assert 'Whitesides Figures-First' in om.read_text(); "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="reverse_outline (clean PASS)",
            cmd=(
                sys.executable,
                ".agents/skills/grounded-humanizer-and-linter/scripts/reverse_outline_audit.py",
                "--input",
                "tests/fixtures/reverse_outline_clean.md",
                "--strict",
                "--out-json",
                str(tmp_dir / "ro_clean.json"),
                "--out-md",
                str(tmp_dir / "ro_clean.md"),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="reverse_outline (--strict FAIL)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; "
                    "r=subprocess.run([sys.executable,'.agents/skills/grounded-humanizer-and-linter/scripts/reverse_outline_audit.py',"
                    "'--input','tests/fixtures/reverse_outline_issues.md','--strict'],capture_output=True,text=True); "
                    "assert r.returncode==1; "
                    "d=json.loads(r.stdout); c=d['counts']; "
                    "assert c['redundant_pairs']>=1, c; "
                    "assert c['uncited_quantitative_paragraphs']>=1, c; "
                    "assert c['unit_convention_conflicts']>=2, c; "
                    "sys.exit(1)"
                ),
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="optional_disclosure (5 publishers)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import subprocess, sys\n"
                    "for p in ['generic','elsevier','springer-nature','wiley','frontiers']:\n"
                    "    r=subprocess.run([sys.executable,'.agents/skills/public-research-compliance-guard/scripts/optional_disclosure_note.py',"
                    "'--publisher',p,'--tools','episteme-rd, local scripts'],capture_output=True,text=True)\n"
                    "    assert r.returncode==0, (p, r.stderr)\n"
                    "    assert 'verified' in r.stdout.lower() and 'episteme-rd' in r.stdout, (p, r.stdout)\n"
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="episteme facade (help+parity)",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import subprocess, sys; "
                    "rh=subprocess.run([sys.executable,'scripts/episteme.py','--help'],capture_output=True,text=True); "
                    "assert rh.returncode==0 and 'reverse-outline' in rh.stdout and 'ingest-strategy' in rh.stdout; "
                    "rv=subprocess.run([sys.executable,'scripts/episteme.py','validate'],capture_output=True,text=True); "
                    "assert rv.returncode==0, rv.stderr; "
                    "rf=subprocess.run([sys.executable,'scripts/episteme.py','verify-compute',"
                    "'--raw-outputs','tests/fixtures/raw_compute_outputs.json',"
                    "'--input','tests/fixtures/compute_draft_invalid.md'],capture_output=True,text=True); "
                    "assert rf.returncode==1, rf.returncode; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="route --list (v2.2.0-a)",
            cmd=(sys.executable, "scripts/episteme.py", "route", "--list"),
            expected_exit=0,
        ),
        CheckSpec(
            name="route gemini stage 3 --json",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys; "
                    "r=subprocess.run([sys.executable,'scripts/episteme.py','route',"
                    "'--platform','gemini-web-antigravity','--stage','3','--json'],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "d=json.loads(r.stdout); "
                    "assert d['platform']=='gemini-web-antigravity'; "
                    "assert d['routing_slots']['skill_surface']=='gemini_skills_zip_or_cli'; "
                    "assert d['script_sandbox_network'] is False; "
                    "assert d['stage_fallback']['stage']==3 and d['stage_fallback']['stage_key']=='stage_3_collection'; "
                    "assert 'episteme.py' in d['stage_fallback']['invariant_cli']; "
                    "sys.exit(0)"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="route chatgpt stage 1",
            cmd=(
                sys.executable,
                "scripts/episteme.py",
                "route",
                "--platform",
                "chatgpt-project-plugins",
                "--stage",
                "1",
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="route invalid-app (exit 1)",
            cmd=(
                sys.executable,
                "scripts/episteme.py",
                "route",
                "--platform",
                "invalid-app",
            ),
            expected_exit=1,
        ),
        CheckSpec(
            name="init --platform relay smoke",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import shutil, subprocess, sys; from pathlib import Path; "
                    "base=Path('/tmp/episteme_v220a_smoke'); "
                    "shutil.rmtree(base, ignore_errors=True); "
                    "r=subprocess.run([sys.executable,'scripts/episteme.py','init',"
                    "'--slug','v220a-smoke','--base-dir',str(base),"
                    "'--platform','claude-cowork-code','--force'],capture_output=True,text=True); "
                    "assert r.returncode==0, r.stderr; "
                    "ws=base/'v220a-smoke'; "
                    "manifest=(ws/'manifest.yaml').read_text(); "
                    "resume=(ws/'state/ACTIVE_RESUME.md').read_text(); "
                    "assert 'primary_platform: \"claude-cowork-code\"' in manifest, manifest; "
                    "assert 'allow_cross_app_relay: true' in manifest, manifest; "
                    "assert '## Platform Relay State' in resume and 'discovery/packets/' in resume, resume; "
                    "shutil.rmtree(base); "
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
        CheckSpec(
            name="cross_platform_bundle_gate",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, re, sys, zipfile\n"
                    "from pathlib import Path\n"
                    "mods=['setup-episteme','epistemic-perspective-engine','prisma-s-calibration','contradiction-and-reconciler','grounded-humanizer-and-linter']\n"
                    "gemini_zips=[Path('dist/gemini-skills/episteme-rd-orchestrator.zip')]+[Path(f'dist/gemini-skills/modular/{m}.zip') for m in mods]\n"
                    "claude_zips=[Path('dist/claude-skills/episteme-rd-orchestrator.zip')]+[Path(f'dist/claude-skills/modular/{m}.zip') for m in mods]\n"
                    "codex_zips=[Path('dist/chatgpt-codex-skills/episteme-rd-orchestrator.zip')]\n"
                    "all_zips=gemini_zips+claude_zips+codex_zips\n"
                    "assert len(all_zips)==13\n"
                    "bad_gem={'.py','.js','.sh','.pyc','.zip','.doc','.xls','.ppt'}\n"
                    "name_re=re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*$')\n"
                    "for zp in all_zips:\n"
                    "    assert zp.is_file(), f'Missing {zp}'\n"
                    "    assert zp.stat().st_size < 100*1024*1024, f'Too big {zp}'\n"
                    "    with zipfile.ZipFile(zp) as zf:\n"
                    "        assert zf.testzip() is None, f'Corrupt {zp}'\n"
                    "        names=[n for n in zf.namelist() if not n.endswith('/')]\n"
                    "        assert 1 <= len(names) <= 100, (zp, len(names))\n"
                    "        tops={n.split('/',1)[0] for n in names}\n"
                    "        assert len(tops)==1, (zp, tops)\n"
                    "        top=next(iter(tops))\n"
                    "        skill_entry=f'{top}/SKILL.md'\n"
                    "        assert skill_entry in names, (zp, skill_entry)\n"
                    "        for n in names:\n"
                    "            parts=n.split('/')\n"
                    "            assert not any(pt.startswith('.') for pt in parts), (zp, n)\n"
                    "            ext=Path(n).suffix.lower()\n"
                    "            assert ext!='.pyc', (zp, n)\n"
                    "            if zp in gemini_zips:\n"
                    "                assert ext not in bad_gem, (zp, n)\n"
                    "        txt=zf.read(skill_entry).decode('utf-8')\n"
                    "        assert txt.startswith('---\\n'), (zp, 'no fm')\n"
                    "        fm_end=txt.index('\\n---\\n', 4)\n"
                    "        fm_raw=txt[4:fm_end]\n"
                    "        body=txt[fm_end+5:]\n"
                    "        assert len(body)<500000, (zp, len(body))\n"
                    "        fm={}\n"
                    "        for ln in fm_raw.splitlines():\n"
                    "            if ':' in ln:\n"
                    "                k,v=ln.split(':',1); fm[k.strip()]=v.strip().strip('\"').strip(\"'\")\n"
                    "        nm=fm.get('name',''); ds=fm.get('description','')\n"
                    "        assert nm==top, (zp, nm, top)\n"
                    "        assert name_re.match(nm) and 1<=len(nm)<=64, (zp, nm)\n"
                    "        assert 'anthropic' not in nm and 'claude' not in nm, (zp, nm)\n"
                    "        assert ds and len(ds)<=1024 and '\\\\$' not in ds, (zp, len(ds))\n"
                    "        if top=='episteme-rd-orchestrator':\n"
                    "            refs=sorted(set(re.findall(r'references/[A-Za-z0-9._-]+', txt)))\n"
                    "            assert refs, (zp, 'no refs listed')\n"
                    "            for ref in refs:\n"
                    "                assert f'{top}/{ref}' in names, (zp, ref)\n"
                    "mp=Path('dist/chatgpt-codex-skills/plugin-manifest.json')\n"
                    "assert mp.is_file(), 'Missing plugin-manifest.json'\n"
                    "md=json.loads(mp.read_text(encoding='utf-8'))\n"
                    "assert md['modular_skills']==mods, md\n"
                    "assert set(md['supported_strategies'])=={'question-matrix-curated','figures-first-empirical','atomic-notes-zettelkasten','manuscript-rescue-revision'}, md\n"
                    "assert md['orchestrator_skill']=='episteme-rd-orchestrator'\n"
                    "assert md['mcp_server']=='scripts/episteme_mcp.py' and md['mcp_transport']=='stdio'\n"
                    "assert len(md['mcp_tools'])==18 and 'episteme_route' in md['mcp_tools'] and 'episteme_status' in md['mcp_tools'] and 'episteme_next' in md['mcp_tools'], md\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="mcp_stdio_protocol_gate",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys\n"
                    "from pathlib import Path\n"
                    "req_lines = [\n"
                    "    json.dumps({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-03-26'}}),\n"
                    "    json.dumps({'jsonrpc':'2.0','method':'notifications/initialized'}),\n"
                    "    json.dumps({'jsonrpc':'2.0','id':2,'method':'ping'}),\n"
                    "    json.dumps({'jsonrpc':'2.0','id':3,'method':'tools/list'}),\n"
                    "    json.dumps({'jsonrpc':'2.0','id':4,'method':'tools/call','params':{'name':'episteme_route','arguments':{'platform':'gemini-web-antigravity','stage':3,'json':True}}}),\n"
                    "    json.dumps({'jsonrpc':'2.0','id':5,'method':'tools/call','params':{'name':'episteme_validate','arguments':{}}}),\n"
                    "    json.dumps({'jsonrpc':'2.0','id':6,'method':'tools/call','params':{'name':'episteme_verify_compute','arguments':{'raw_outputs':'tests/fixtures/raw_compute_outputs.json','input':'tests/fixtures/compute_draft_valid.md'}}}),\n"
                    "    json.dumps({'jsonrpc':'2.0','id':7,'method':'tools/call','params':{'name':'episteme_verify_compute','arguments':{'raw_outputs':'tests/fixtures/raw_compute_outputs.json','input':'tests/fixtures/compute_draft_invalid.md'}}}),\n"
                    "    json.dumps({'jsonrpc':'2.0','id':8,'method':'tools/call','params':{'name':'episteme_reverse_outline','arguments':{'input':'tests/fixtures/reverse_outline_clean.md','out_json':'data/raw/forbidden.json'}}}),\n"
                    "    json.dumps({'jsonrpc':'2.0','id':9,'method':'tools/call','params':{'name':'nonexistent_tool','arguments':{}}}),\n"
                    "    json.dumps({'jsonrpc':'2.0','id':10,'method':'ping'}),\n"
                    "]\n"
                    "proc = subprocess.run([sys.executable,'scripts/episteme_mcp.py'], input='\\n'.join(req_lines)+'\\n', capture_output=True, text=True, check=False)\n"
                    "assert proc.returncode==0, proc.stderr\n"
                    "lines=[ln for ln in proc.stdout.splitlines() if ln.strip()]\n"
                    "assert len(lines)==10, (len(lines), lines)\n"
                    "resps={json.loads(ln)['id']: json.loads(ln) for ln in lines}\n"
                    "# 1. initialize\n"
                    "init_r=resps[1]['result']\n"
                    "assert init_r['serverInfo']['name']=='episteme-rd' and 'tools' in init_r['capabilities']\n"
                    "# 2. notification emitted zero lines (verified by len(lines)==10 for 10 ids)\n"
                    "# 3. ping\n"
                    "assert resps[2]['result']=={}\n"
                    "# 4. tools/list matches plugin-manifest.json mcp_tools 1:1\n"
                    "tool_names=[t['name'] for t in resps[3]['result']['tools']]\n"
                    "mf=json.loads(Path('dist/chatgpt-codex-skills/plugin-manifest.json').read_text(encoding='utf-8'))\n"
                    "assert tool_names==mf['mcp_tools'], (tool_names, mf['mcp_tools'])\n"
                    "# 5. episteme_route\n"
                    "r4=resps[4]['result']; assert r4['isError'] is False\n"
                    "p4=json.loads(r4['content'][0]['text'])\n"
                    "assert json.loads(p4['stdout'])['platform']=='gemini-web-antigravity'\n"
                    "# 6. episteme_validate\n"
                    "assert resps[5]['result']['isError'] is False\n"
                    "# 7. episteme_verify_compute valid vs invalid\n"
                    "assert resps[6]['result']['isError'] is False\n"
                    "assert resps[7]['result']['isError'] is True\n"
                    "# 8. immutable path blocked\n"
                    "r8=resps[8]['result']; assert r8['isError'] is True and 'IMMUTABLE_PATH_BLOCKED' in r8['content'][0]['text']\n"
                    "# 9. unknown tool error without crashing server loop\n"
                    "assert 'error' in resps[9] and resps[9]['error']['code']==-32602\n"
                    "assert resps[10]['result']=={}\n"
                    "print(f'MCP_STDIO_OK tools={len(tool_names)} checks=9/9')\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v231_epmc_raw_html_surname",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    raw={\n"
                    "        'resultList': {'result': [\n"
                    "            {'doi':'10.1016/j.indcrop.2024.1','title':'&lt;i&gt;Azadirachta indica&lt;/i&gt; nanoemulsion foliar control','abstractText':'&lt;b&gt;Test&lt;/b&gt; &amp;amp; efficacy 50%.','pubYear':'2024','authorString':'Kumari S, Hashem AS','journalInfo':{'journal':{'title':'Industrial &lt;i&gt;Crops&lt;/i&gt;'}},'citedByCount':12,'isOpenAccess':'Y','pmcid':'PMC1111111'},\n"
                    "            {'doi':'10.1007/s12345-022-0001-x','title':'Lemus foliar biopolymer essential oil nanoemulsion','abstractText':'Foliar spray against pests.','pubYear':'2022','authorString':'Lemus de la Cruz M, Silva R','journalInfo':{'journal':{'title':'Pest Science'}},'citedByCount':8,'isOpenAccess':'N'},\n"
                    "            {'doi':'10.1016/j.old.2010.1','title':'Legacy 2010 paper','abstractText':'Old record.','pubYear':'2010','authorString':'Oldman A','journalInfo':{'journal':{'title':'Old J'}},'citedByCount':2,'isOpenAccess':'N'}\n"
                    "        ]}\n"
                    "    }\n"
                    "    inp=tp/'epmc.json'; out=tp/'meta.json'; qcsv=tp/'queue.csv'\n"
                    "    inp.write_text(json.dumps(raw), encoding='utf-8')\n"
                    "    r=subprocess.run([sys.executable,'.agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py','--input-records',str(inp),'--year-min','2015','--year-max','2026','--out-json',str(out),'--queue-csv',str(qcsv)],capture_output=True,text=True,check=False)\n"
                    "    assert r.returncode==0, r.stderr\n"
                    "    summary=json.loads(r.stdout)\n"
                    "    assert 'records' not in summary, summary.keys()\n"
                    "    data=json.loads(out.read_text(encoding='utf-8'))\n"
                    "    assert data['counts']['filtered_out_by_year']==1, data['counts']\n"
                    "    recs=data['records']; assert len(recs)==2, recs\n"
                    "    for rec in recs:\n"
                    "        assert '<i' not in rec['title'] and '&lt;' not in rec['title'], rec['title']\n"
                    "        assert '<b' not in rec['abstract'] and '&lt;' not in rec['abstract'], rec['abstract']\n"
                    "        assert '<i' not in rec.get('journal',''), rec.get('journal','')\n"
                    "    cites={r['doi']:r.get('citekey','') for r in recs}\n"
                    "    firsts={r['doi']:r.get('first_author','') for r in recs}\n"
                    "    assert cites['10.1016/j.indcrop.2024.1']=='kumari2024azadirachta', cites\n"
                    "    assert cites['10.1007/s12345-022-0001-x']=='lemusdelacruz2022lemus', cites\n"
                    "    assert firsts['10.1016/j.indcrop.2024.1']=='Kumari S', firsts\n"
                    "    assert firsts['10.1007/s12345-022-0001-x']=='Lemus de la Cruz M', firsts\n"
                    "    assert b'\\r\\n' not in qcsv.read_bytes(), 'CRLF in queue.csv'\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v231_preprint_gate_and_verify",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    batches={'records':[\n"
                    "        {'section_id':'1','question_id':'Q1','doi':'10.1016/j.indcrop.2025.1','title':'Foliar chitosan essential oil nanoemulsion','abstract':'Controlled pest assay on tomato leaf.','year':2025,'authors':['Smith A','Jones B'],'journal':'Ind Crops','is_oa':True,'evidence_role':'primary_experimental'},\n"
                    "        {'section_id':'1','question_id':'Q1','doi':'10.21203/rs.3.rs-99999/v1','title':'Preprint foliar essential oil nanoemulsion','abstract':'Preliminary preprint result.','year':2025,'authors':['Pre P'],'journal':'Research Square','is_oa':True,'evidence_role':'primary_experimental'}\n"
                    "    ]}\n"
                    "    eb={'schema_version':'1.0.0','strict_confirmed_criteria':['foliar essential oil nanoemulsion'],'adjacent_context_criteria':['chitosan'],'opposite_question_exclusions':['human cancer cytotoxicity'],'writability_verdict':'critical_narrative_ready','control_equivalence_checks':['blank_vehicle']}\n"
                    "    bp=tp/'batches.json'; ep=tp/'eb.json'; sdir=tp/'secs'; mstem=tp/'master_reference_pool'; pkt=tp/'pkt1.md'\n"
                    "    bp.write_text(json.dumps(batches),encoding='utf-8'); ep.write_text(json.dumps(eb),encoding='utf-8')\n"
                    "    r1=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/chunked_curator.py','--mode','section-batches','--input',str(bp),'--evidence-boundary',str(ep),'--out-sections-dir',str(sdir),'--out-master',str(mstem)],capture_output=True,text=True,check=False)\n"
                    "    assert r1.returncode==0, r1.stderr\n"
                    "    mpath=tp/'master_reference_pool.json'; assert mpath.is_file(), list(tp.iterdir())\n"
                    "    pool=json.loads(mpath.read_text(encoding='utf-8'))['records']\n"
                    "    pre=[x for x in pool if 'rs.3.' in x['doi']]; assert len(pre)==1\n"
                    "    assert pre[0]['is_preprint'] is True and pre[0]['quality_tier']=='Q3_Q4_flagged', pre[0]\n"
                    "    assert pre[0]['evidence_role']=='preprint_monitoring_only', pre[0]\n"
                    "    r2=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/chunked_curator.py','--mode','section-packet','--section-id','1','--master-pool',str(mpath),'--out-packet',str(pkt)],capture_output=True,text=True,check=False)\n"
                    "    assert r2.returncode==0, r2.stderr\n"
                    "    ptxt=pkt.read_text(encoding='utf-8')\n"
                    "    assert '## Quarantined (Preprint / Missing-DOI' in ptxt and '10.21203/rs.3.rs-99999/v1' in ptxt.split('## Quarantined')[1], ptxt\n"
                    "    assert '10.21203/rs.3.rs-99999/v1' not in ptxt.split('## Quarantined')[0], ptxt\n"
                    "    draft=tp/'draft.md'; draft.write_text('Efficacy was reported (Pre, 2025).\\n',encoding='utf-8')\n"
                    "    r3=subprocess.run([sys.executable,'.agents/skills/grounded-humanizer-and-linter/scripts/verify_author_year_refs.py','--input',str(draft),'--master-pool',str(mpath)],capture_output=True,text=True,check=False)\n"
                    "    assert r3.returncode==1 and 'PREPRINT_CITED_POSITIVE' in r3.stdout, (r3.returncode, r3.stdout, r3.stderr)\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v231_boundary_zero_yield_disambig",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    batches={'records':[\n"
                    "        {'section_id':'1','question_id':'Q1','doi':'10.1016/a.2026.1','title':'Foliar chitosan essential oil nanoemulsion droplet stability','abstract':'Foliar spray on crop pest leaves with essential oil nanoemulsion droplet stability.','year':2026,'authors':['Gunesdogdu M'],'journal':'J1','is_oa':True},\n"
                    "        {'section_id':'1','question_id':'Q1','doi':'10.1016/a.2026.2','title':'Foliar essential oil nanoemulsion UV persistence','abstract':'Foliar essential oil nanoemulsion UV protection on crop leaves.','year':2026,'authors':['Gunesdogdu M'],'journal':'J2','is_oa':True},\n"
                    "        {'section_id':'2','question_id':'Q2','doi':'10.1016/a.2026.1','title':'Foliar chitosan essential oil nanoemulsion droplet stability','abstract':'Foliar spray on crop pest leaves.','year':2026,'authors':['Gunesdogdu M'],'journal':'J1','is_oa':True},\n"
                    "        {'section_id':'3','question_id':'Q3','doi':'10.1016/a.2026.2','title':'Foliar essential oil nanoemulsion UV persistence','abstract':'Foliar essential oil nanoemulsion UV protection.','year':2026,'authors':['Gunesdogdu M'],'journal':'J2','is_oa':True}\n"
                    "    ]}\n"
                    "    eb={'schema_version':'1.0.0','strict_confirmed_criteria':['foliar essential oil nanoemulsion'],'adjacent_context_criteria':['chitosan droplet stability'],'opposite_question_exclusions':['in vitro human tumor therapy only'],'writability_verdict':'critical_narrative_ready','control_equivalence_checks':['blank_vehicle']}\n"
                    "    bp=tp/'b.json'; ep=tp/'eb.json'; sdir=tp/'secs'; mstem=tp/'master_reference_pool'\n"
                    "    bp.write_text(json.dumps(batches),encoding='utf-8'); ep.write_text(json.dumps(eb),encoding='utf-8')\n"
                    "    r1=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/chunked_curator.py','--mode','section-batches','--input',str(bp),'--evidence-boundary',str(ep),'--out-sections-dir',str(sdir),'--out-master',str(mstem)],capture_output=True,text=True,check=False)\n"
                    "    assert r1.returncode==0, r1.stderr\n"
                    "    assert (tp/'master_reference_pool.json').is_file() and (tp/'master_reference_pool.csv').is_file()\n"
                    "    for sid in ('1','2','3'): assert (sdir/f'section_{sid}.csv').is_file() and (sdir/f'section_{sid}.md').is_file(), sid\n"
                    "    pool=json.loads((tp/'master_reference_pool.json').read_text(encoding='utf-8'))['records']\n"
                    "    assert all(x['evidence_boundary']!='opposite_question_exclude' for x in pool), pool\n"
                    "    tags=sorted(x['author_year_tag'] for x in pool)\n"
                    "    assert tags==['(Gunesdogdu, 2026a)','(Gunesdogdu, 2026b)'], tags\n"
                    "    eb_empty={'records':[{'section_id':'1','question_id':'Q1','doi':'10.1/opp','title':'In vitro human tumor therapy only','abstract':'Human cancer cell line only.','year':2024,'authors':['X Y']}]}\n"
                    "    bp2=tp/'b_empty.json'; bp2.write_text(json.dumps(eb_empty),encoding='utf-8')\n"
                    "    r2=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/chunked_curator.py','--mode','section-batches','--input',str(bp2),'--evidence-boundary',str(ep),'--out-sections-dir',str(tp/'s2'),'--out-master',str(tp/'m2')],capture_output=True,text=True,check=False)\n"
                    "    assert r2.returncode==1 and 'FAIL_ZERO_YIELD' in r2.stdout, (r2.returncode, r2.stdout, r2.stderr)\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v231_unicode_citations_lf_preflight",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    pool={'records':[\n"
                    "        {'doi':'10.1016/u.2022.1','author_year_tag':'(Lemus de la Cruz et al., 2022)','title':'T1','journal':'J1','year':2022,'evidence_boundary':'strict_confirmed','is_preprint':False},\n"
                    "        {'doi':'10.1016/u.2026.1','author_year_tag':'(Güneşdoğdu, 2026)','title':'T2','journal':'J2','year':2026,'evidence_boundary':'strict_confirmed','is_preprint':False},\n"
                    "        {'doi':'10.1016/u.2026.2','author_year_tag':'(Güneşdoğdu & Abacı, 2026)','title':'T3','journal':'J3','year':2026,'evidence_boundary':'adjacent_context','is_preprint':False},\n"
                    "    ]}\n"
                    "    mp=tp/'pool.json'; mp.write_text(json.dumps(pool),encoding='utf-8')\n"
                    "    draft=tp/'draft.md'; csvp=tp/'mendeley.csv'\n"
                    "    draft.write_text(\n"
                    "        '# Title\\n\\n## Abstract\\nNon-exhaustive critical narrative review of nanoemulsions (65% efficacy).\\n\\n'\n"
                    "        '## 1. Efficacy\\nStability reached 72% across trials (Lemus de la Cruz et al., 2022; Güneşdoğdu, 2026; Güneşdoğdu & Abacı, 2026).\\n\\n'\n"
                    "        '## Limitations\\nScope is purposive and non-exhaustive; contrasting evidence and negative outcomes are discussed.\\n\\n'\n"
                    "        '| Study | Metric |\\n| --- | --- |\\n| A | 72% |\\n',\n"
                    "        encoding='utf-8'\n"
                    "    )\n"
                    "    r1=subprocess.run([sys.executable,'.agents/skills/grounded-humanizer-and-linter/scripts/verify_author_year_refs.py','--input',str(draft),'--master-pool',str(mp),'--out-mendeley-csv',str(csvp)],capture_output=True,text=True,check=False)\n"
                    "    assert r1.returncode==0, (r1.stdout, r1.stderr)\n"
                    "    rep=json.loads(r1.stdout); assert rep['unique_matched_records']==3, rep\n"
                    "    assert b'\\r\\n' not in csvp.read_bytes(), 'CRLF in mendeley csv'\n"
                    "    r2=subprocess.run([sys.executable,'.agents/skills/grounded-humanizer-and-linter/scripts/reverse_outline_audit.py','--input',str(draft),'--strict'],capture_output=True,text=True,check=False)\n"
                    "    assert r2.returncode==0, (r2.stdout, r2.stderr)\n"
                    "    r3=subprocess.run([sys.executable,'.agents/skills/publisher-compiler/scripts/preflight_check.py','--input',str(draft),'--profile','elsevier','--article-type','critical-review','--allow-draft'],capture_output=True,text=True,check=False)\n"
                    "    assert r3.returncode==0, (r3.stdout, r3.stderr)\n"
                    "    pr=json.loads(r3.stdout); assert pr['metrics']['cited_keys']>=3, pr['metrics']\n"
                    "    bad=tp/'bad.md'; bad.write_text('Unparsed ref (xWeird, 2025) claim.\\n',encoding='utf-8')\n"
                    "    r4=subprocess.run([sys.executable,'.agents/skills/grounded-humanizer-and-linter/scripts/verify_author_year_refs.py','--input',str(bad),'--master-pool',str(mp)],capture_output=True,text=True,check=False)\n"
                    "    assert r4.returncode==1 and 'UNPARSED_CITATION_SUSPECT' in r4.stdout, (r4.returncode, r4.stdout)\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v231_litmap_deficit_and_track",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    recs=[]\n"
                    "    for i in range(18):\n"
                    "        has_bv=(i==0)\n"
                    "        recs.append({'doi':f'10.1000/lm.{i}','title':f'Biopolymer essential oil nanoemulsion foliar {i}','abstract':('blank vehicle control tested' if has_bv else 'foliar droplet efficacy without comparator'),'year':2022+(i%4),'concepts':['essential oil','nanoemulsion','foliar' if i%2==0 else 'chitosan'],'cited_by_count':5+i,'is_oa':(i%2==0),'oa_status':'gold' if i%2==0 else 'closed','study_type':'primary'})\n"
                    "    inp=tp/'corp.json'; outj=tp/'gap.json'; outm=tp/'brief.md'\n"
                    "    inp.write_text(json.dumps({'records':recs}),encoding='utf-8')\n"
                    "    r=subprocess.run([sys.executable,'.agents/skills/epistemic-perspective-engine/scripts/litmap_gap_analyzer.py','--input',str(inp),'--article-type','critical-review','--discipline','agricultural-nanobiotechnology','--out-json',str(outj),'--out-md',str(outm)],capture_output=True,text=True,check=False)\n"
                    "    assert r.returncode==0, r.stderr\n"
                    "    summary=json.loads(r.stdout); assert 'structural_holes' not in summary, summary.keys()\n"
                    "    gap=json.loads(outj.read_text(encoding='utf-8'))\n"
                    "    ctrl=gap['five_signal_gaps']['control_characterization_deficit']\n"
                    "    assert ctrl['threshold_pct']==25.0 and len(ctrl['missing_or_deficient_checks'])>=1, ctrl\n"
                    "    assert any(idea['recommended_article_type']=='critical-review' for idea in gap['simulated_ideas']), gap['simulated_ideas']\n"
                    "    assert 'discovery/protocol_spec.json' in outm.read_text(encoding='utf-8')\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v240_html_math_and_arxiv_xml",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    epmc={'resultList':{'result':[{'doi':'10.1001/j.2026.1','title':'Trial &lt;i&gt;T&lt;/i&gt;','abstractText':'HR 0.84; P < .001; UACR <2000 mg/g <h3>Conclusions</h3>Benefit holds.','pubYear':'2026','authorString':'Smith A','journalInfo':{'journal':{'title':'JAMA'}},'isOpenAccess':'Y','pmcid':'PMC999'}]}}\n"
                    "    ep=tp/'epmc.json'; out=tp/'h.json'; q=tp/'q.csv'\n"
                    "    ep.write_text(json.dumps(epmc),encoding='utf-8')\n"
                    "    r1=subprocess.run([sys.executable,'.agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py','--input-records',str(ep),'--out-json',str(out),'--queue-csv',str(q)],capture_output=True,text=True,check=False)\n"
                    "    assert r1.returncode==0, r1.stderr\n"
                    "    ab=json.loads(out.read_text())['records'][0]['abstract']\n"
                    "    assert 'P < .001' in ab and 'UACR <2000 mg/g' in ab and '<h3>' not in ab, ab\n"
                    "    axml='''<?xml version=\"1.0\" encoding=\"UTF-8\"?><feed xmlns=\"http://www.w3.org/2005/Atom\" xmlns:arxiv=\"http://arxiv.org/schemas/atom\"><entry><id>http://arxiv.org/abs/2612.12345v1</id><title>Test RAG Paper</title><summary>Evaluating hallucination mitigation with NDCG@10.</summary><published>2026-12-01T00:00:00Z</published><author><name>Jane Doe</name></author><category term=\"cs.CL\"/><arxiv:primary_category term=\"cs.CL\"/></entry></feed>'''\n"
                    "    ap=tp/'arxiv.xml'; ao=tp/'a.json'\n"
                    "    ap.write_text(axml,encoding='utf-8')\n"
                    "    r2=subprocess.run([sys.executable,'.agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py','--input-records',str(ap),'--out-json',str(ao),'--queue-csv',str(q)],capture_output=True,text=True,check=False)\n"
                    "    assert r2.returncode==0, r2.stderr\n"
                    "    arec=json.loads(ao.read_text())['records'][0]\n"
                    "    assert arec['doi']=='10.48550/arxiv.2612.12345' and arec['is_preprint'] is True and arec['pdf_url'].endswith('.pdf'), arec\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v240_ai_preprint_and_metric_refs",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    batches={'records':[{'section_id':'1','doi':'10.48550/arXiv.2612.11111','title':'Graph RAG Benchmark','abstract':'Multi-hop RAG evaluation.','year':2026,'authors':['Mu T'],'is_preprint':True}]}\n"
                    "    bp=tp/'b.json'; bp.write_text(json.dumps(batches),encoding='utf-8')\n"
                    "    m_ai=tp/'m_ai'; pkt_ai=tp/'pkt_ai.md'\n"
                    "    r1=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/chunked_curator.py','--mode','section-batches','--discipline','computational-ai','--input',str(bp),'--out-master',str(m_ai)],capture_output=True,text=True,check=False)\n"
                    "    assert r1.returncode==0, r1.stderr\n"
                    "    rec_ai=json.loads((m_ai/'master_reference_pool.json').read_text())['records'][0]\n"
                    "    assert rec_ai['evidence_role']=='preprint_primary_eligible' and rec_ai['quality_tier']=='preprint_eligible_cs', rec_ai\n"
                    "    r2=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/chunked_curator.py','--mode','section-packet','--discipline','computational-ai','--section-id','1','--master-pool',str(m_ai/'master_reference_pool.json'),'--out-packet',str(pkt_ai)],capture_output=True,text=True,check=False)\n"
                    "    assert r2.returncode==0 and '[arXiv preprint]' in pkt_ai.read_text(), pkt_ai.read_text()\n"
                    "    draft=tp/'d.md'; draft.write_text('Metrics [NDCG@10 = 0.89, Recall@10 = 0.81] improved (Mu, 2026).\\n',encoding='utf-8')\n"
                    "    r3=subprocess.run([sys.executable,'.agents/skills/grounded-humanizer-and-linter/scripts/verify_author_year_refs.py','--discipline','computational-ai','--input',str(draft),'--master-pool',str(m_ai/'master_reference_pool.json')],capture_output=True,text=True,check=False)\n"
                    "    assert r3.returncode==0, (r3.stdout, r3.stderr)\n"
                    "    rep3=json.loads(r3.stdout); assert rep3['unmatched_count']==0 and rep3['preprints_cited_advisory']==1, rep3\n"
                    "    r4=subprocess.run([sys.executable,'.agents/skills/grounded-humanizer-and-linter/scripts/verify_author_year_refs.py','--discipline','life-medical','--input',str(draft),'--master-pool',str(m_ai/'master_reference_pool.json')],capture_output=True,text=True,check=False)\n"
                    "    assert r4.returncode==1 and 'PREPRINT_CITED_POSITIVE' in r4.stdout, (r4.returncode, r4.stdout)\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v240_multisection_and_screen_hygiene",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    rh=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py','--help'],capture_output=True,text=True,check=False)\n"
                    "    assert rh.returncode==0 and '100% recall calibration.' in ' '.join(rh.stdout.split()), rh.stdout\n"
                    "    bad_csv=tp/'bad.csv'; bad_csv.write_text('doi,reviewer_a,reviewer_b\\n10.1/x,include,include\\n',encoding='utf-8')\n"
                    "    rf=subprocess.run([sys.executable,'.agents/skills/prisma-s-calibration/scripts/screen_corpus_funnel.py','--reconcile-adjudication',str(bad_csv),'--out-funnel',str(tp/'f.json')],capture_output=True,text=True,check=False)\n"
                    "    assert rf.returncode==1 and not Path('prisma_counts.json').exists(), (rf.returncode, rf.stderr)\n"
                    "    corp={'records':[{'doi':'10.1/a','title':'Cardiovascular outcome semaglutide kidney renal trial','abstract':'Type 2 diabetes cardiovascular and renal kidney outcomes.','year':2025,'authors':['A B']}]}\n"
                    "    qm={'questions':[\n"
                    "        {'question_id':'Q1','batch_id':'B01','section_id':'1','evidence_angle':'mechanism','question':'cardiovascular outcome semaglutide trial'},\n"
                    "        {'question_id':'Q2','batch_id':'B01','section_id':'2','evidence_angle':'comparison','question':'kidney renal outcome diabetes'}\n"
                    "    ]}\n"
                    "    cp=tp/'c.json'; qp=tp/'q.json'; sb=tp/'sb.json'\n"
                    "    cp.write_text(json.dumps(corp),encoding='utf-8'); qp.write_text(json.dumps(qm),encoding='utf-8')\n"
                    "    r=subprocess.run([sys.executable,'.agents/skills/source-acquisition-and-doi-gate/scripts/fetch_open_metadata.py','--input-records',str(cp),'--from-question-matrix',str(qp),'--out-section-batches',str(sb),'--queue-csv',str(tp/'queue.csv')],capture_output=True,text=True,check=False)\n"
                    "    assert r.returncode==0, r.stderr\n"
                    "    sbrecs=json.loads(sb.read_text())['records']\n"
                    "    secs={x['section_id'] for x in sbrecs}\n"
                    "    assert {'1','2'}<=secs and all(set(x['matched_sections'])=={'1','2'} for x in sbrecs), sbrecs\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v240_si_units_tables_and_preflight",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    d=tp/'u.md'; d.write_text('# Results\\nMix A: 35.8 MPa at 2400 kg/m3. Mix B: 42.1 N/mm2 at 2350 kg/m³.\\n',encoding='utf-8')\n"
                    "    r1=subprocess.run([sys.executable,'.agents/skills/grounded-humanizer-and-linter/scripts/reverse_outline_audit.py','--input',str(d),'--strict','--allow-empirical-uncited'],capture_output=True,text=True,check=False)\n"
                    "    assert r1.returncode==1 and 'stress_mpa' in r1.stdout and 'density' in r1.stdout, r1.stdout\n"
                    "    figs=tp/'manuscript'/'figures'; tbls=tp/'manuscript'/'tables'\n"
                    "    figs.mkdir(parents=True); tbls.mkdir(parents=True)\n"
                    "    (figs/'f1.svg').write_text('<svg/>',encoding='utf-8'); (tbls/'t1.csv').write_text('a,b\\n1,2\\n',encoding='utf-8')\n"
                    "    r2=subprocess.run([sys.executable,'.agents/skills/external-tool-ingestor/scripts/ingest_strategy_inputs.py','--mode','figures-first','--figures-dir',str(figs),'--out-outline',str(tp/'o.json'),'--out-md',str(tp/'o.md')],capture_output=True,text=True,check=False)\n"
                    "    assert r2.returncode==0, r2.stderr\n"
                    "    assert json.loads(r2.stdout)['display_assets_count']==2, r2.stdout\n"
                    "    pf=tp/'pf.md'; pf.write_text('# Title\\n\\n## Abstract\\nEmpirical test.\\n\\n## Methods\\nControl groups and n = 10 replicates.\\n\\n## Results\\nMean 35 MPa.\\n\\n## Declarations\\nFunding: none. Data availability: repo. AI assistance disclosure: local checks.\\n',encoding='utf-8')\n"
                    "    r3=subprocess.run([sys.executable,'.agents/skills/publisher-compiler/scripts/preflight_check.py','--input',str(pf),'--profile','elsevier','--article-type','original-research-empirical'],capture_output=True,text=True,check=False)\n"
                    "    assert 'AI disclosure' not in r3.stdout, r3.stdout\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v240_route_status_and_mcp_strict",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    ri=subprocess.run([sys.executable,'scripts/episteme.py','init','--slug','demo-v240','--base-dir',str(tp),'--article-type','original-research-computational','--discipline','computational-ai','--strategy','figures-first-empirical','--platform','open-local-stack'],capture_output=True,text=True,check=False)\n"
                    "    assert ri.returncode==0, ri.stderr\n"
                    "    ws=tp/'demo-v240'\n"
                    "    rr=subprocess.run([sys.executable,'scripts/episteme.py','route','--workspace',str(ws),'--stage','3','--json'],capture_output=True,text=True,check=False)\n"
                    "    assert rr.returncode==0, rr.stderr\n"
                    "    rp=json.loads(rr.stdout); assert rp['workflow_strategy']=='figures-first-empirical' and 'verify-compute' in rp['stage_fallback']['invariant_cli'], rp\n"
                    "    rs=subprocess.run([sys.executable,'scripts/episteme.py','status','--workspace',str(ws),'--json'],capture_output=True,text=True,check=False)\n"
                    "    assert rs.returncode==0, rs.stderr\n"
                    "    sp=json.loads(rs.stdout); assert sp['profile']['workflow_strategy']=='figures-first-empirical' and sp['next_command'], sp\n"
                    "    reqs=[\n"
                    "        json.dumps({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'episteme_verify_compute','arguments':{'raw_outputs':'a','input':'b','bogus_key':'x'}}}),\n"
                    "        json.dumps({'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':'episteme_verify_compute','arguments':{'raw_outputs':'a','input':'b','out_json':'data/raw/blocked.json'}}}),\n"
                    "        json.dumps({'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'episteme_status','arguments':{'workspace':str(ws),'json':True}}}),\n"
                    "    ]\n"
                    "    pm=subprocess.run([sys.executable,'scripts/episteme_mcp.py'],input='\\n'.join(reqs)+'\\n',capture_output=True,text=True,check=False)\n"
                    "    assert pm.returncode==0, pm.stderr\n"
                    "    res={json.loads(ln)['id']:json.loads(ln) for ln in pm.stdout.splitlines() if ln.strip()}\n"
                    "    assert res[1]['error']['code']==-32602 and 'bogus_key' in res[1]['error']['message'], res[1]\n"
                    "    assert res[2]['result']['isError'] is True and 'IMMUTABLE_PATH_BLOCKED' in res[2]['result']['content'][0]['text'], res[2]\n"
                    "    assert res[3]['result']['isError'] is False, res[3]\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v250_relay_conductor_stages_and_strategies",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    ri=subprocess.run([sys.executable,'scripts/episteme.py','init','--slug','rc-demo','--base-dir',str(tp),'--article-type','critical-review','--discipline','agricultural-nanobiotechnology','--strategy','question-matrix-curated','--platform','gemini-web-antigravity'],capture_output=True,text=True,check=False)\n"
                    "    assert ri.returncode==0, ri.stderr\n"
                    "    ws=tp/'rc-demo'\n"
                    "    rn=subprocess.run([sys.executable,'scripts/episteme.py','next','--workspace',str(ws),'--target-app','gemini','--write'],capture_output=True,text=True,check=False)\n"
                    "    assert rn.returncode==0, rn.stderr\n"
                    "    out=rn.stdout\n"
                    "    assert '## Next Move (Relay Card' in out and 'Completed & Verified:' in out and 'Your Scientific Decision' in out and 'Where to Go Next & Copy-Paste Prompt:' in out and 'Copy-Paste Prompt:' in out, out\n"
                    "    np=ws/'handoffs'/'next_prompt.md'\n"
                    "    assert np.is_file() and '## Next Move (Relay Card' in np.read_text(encoding='utf-8')\n"
                    "    ar=(ws/'state'/'ACTIVE_RESUME.md').read_text(encoding='utf-8')\n"
                    "    assert '## Next Move Pointer' in ar, ar\n"
                    "    rj=subprocess.run([sys.executable,'scripts/episteme.py','next','--workspace',str(ws),'--target-app','claude','--json'],capture_output=True,text=True,check=False)\n"
                    "    assert rj.returncode==0, rj.stderr\n"
                    "    jd=json.loads(rj.stdout)\n"
                    "    assert jd['target_app']=='claude' and 'stage_from' in jd and 'stage_to' in jd and 'copy_paste_prompt' in jd, jd.keys()\n"
                    "    rm=subprocess.run([sys.executable,'scripts/episteme.py','next','--workspace',str(tp/'missing-ws')],capture_output=True,text=True,check=False)\n"
                    "    assert rm.returncode==1, rm.returncode\n"
                    "    rf=subprocess.run([sys.executable,'scripts/episteme.py','init','--slug','rc-ff','--base-dir',str(tp),'--article-type','original-research-empirical','--discipline','materials-chemical','--strategy','figures-first-empirical','--platform','open-local-stack'],capture_output=True,text=True,check=False)\n"
                    "    assert rf.returncode==0, rf.stderr\n"
                    "    rnf=subprocess.run([sys.executable,'scripts/episteme.py','next','--workspace',str(tp/'rc-ff'),'--json'],capture_output=True,text=True,check=False)\n"
                    "    assert rnf.returncode==0 and json.loads(rnf.stdout)['profile']['workflow_strategy']=='figures-first-empirical', rnf.stdout\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v250_orchestrator_skill_and_release_bundles",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, sys, zipfile\n"
                    "from pathlib import Path\n"
                    "rel=Path('dist/release-bundles')\n"
                    "expected=['episteme-rd-orchestrator-gemini.zip','episteme-rd-orchestrator-claude.zip','episteme-rd-orchestrator-chatgpt-codex.zip','plugin-manifest.json']\n"
                    "for fn in expected:\n"
                    "    assert (rel/fn).is_file(), f'Missing {rel/fn}'\n"
                    "mf=json.loads((rel/'plugin-manifest.json').read_text(encoding='utf-8'))\n"
                    "assert mf['bundle_version']=='2.5.1', mf\n"
                    "assert len(mf['mcp_tools'])==18 and 'episteme_next' in mf['mcp_tools'], mf\n"
                    "for zname in expected[:3]:\n"
                    "    zp=rel/zname\n"
                    "    with zipfile.ZipFile(zp) as zf:\n"
                    "        assert zf.testzip() is None, zp\n"
                    "        md=zf.read('episteme-rd-orchestrator/SKILL.md').decode('utf-8')\n"
                    "        assert '## Next Move (Relay Card' in md, zname\n"
                    "        assert 'OPEN FRESH CHAT' in md and 'SAME CHAT' in md, zname\n"
                    "        for cmd in ['init','status','next','route','probe','harvest','ideate','questions','screen','curate','packet','ingest-strategy','verify-refs','verify-compute','reverse-outline','preflight','disclosure','validate','check','mcp']:\n"
                    "            assert cmd in md, (zname, cmd)\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v250_mcp_next_and_arxiv_hyphen_filter",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    ri=subprocess.run([sys.executable,'scripts/episteme.py','init','--slug','mcp-next','--base-dir',str(tp),'--article-type','critical-review','--discipline','computational-ai'],capture_output=True,text=True,check=False)\n"
                    "    assert ri.returncode==0, ri.stderr\n"
                    "    ws=tp/'mcp-next'\n"
                    "    reqs=[\n"
                    "        json.dumps({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'episteme_next','arguments':{'workspace':str(ws),'target_app':'gemini','json':True}}}),\n"
                    "        json.dumps({'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':'episteme_next','arguments':{'workspace':str(ws),'bogus':1}}}),\n"
                    "    ]\n"
                    "    pm=subprocess.run([sys.executable,'scripts/episteme_mcp.py'],input='\\n'.join(reqs)+'\\n',capture_output=True,text=True,check=False)\n"
                    "    assert pm.returncode==0, pm.stderr\n"
                    "    res={json.loads(ln)['id']:json.loads(ln) for ln in pm.stdout.splitlines() if ln.strip()}\n"
                    "    assert res[1]['result']['isError'] is False, res[1]\n"
                    "    p1=json.loads(res[1]['result']['content'][0]['text'])\n"
                    "    assert json.loads(p1['stdout'])['target_app']=='gemini'\n"
                    "    assert res[2]['error']['code']==-32602, res[2]\n"
                    "    sys.path.insert(0,'.agents/skills/epistemic-perspective-engine/scripts')\n"
                    "    import litmap_gap_analyzer as lga\n"
                    "    for code in ['quant-ph','hep-th','hep-ph','cond-mat','astro-ph','gr-qc','q-bio','q-fin']:\n"
                    "        assert lga._is_noise_concept(code) is True, code\n"
                    "    assert lga._is_noise_concept('retrieval-augmented generation') is False\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v251_stub_and_outline_gating",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    subprocess.run([sys.executable,'scripts/episteme.py','init','--slug','sr-v251','--base-dir',str(tp),'--article-type','systematic-review','--discipline','life-medical','--strategy','question-matrix-curated'],check=True,stdout=subprocess.DEVNULL)\n"
                    "    sr=tp/'sr-v251'\n"
                    "    def nxt(ws): return json.loads(subprocess.check_output([sys.executable,'scripts/episteme.py','next','--workspace',str(ws),'--json'],text=True))\n"
                    "    assert nxt(sr)['state_key']=='qm_harvest'\n"
                    "    (sr/'discovery/02_corpus_unified.jsonl').write_text('{\"doi\":\"10.1/a\"}\\n',encoding='utf-8')\n"
                    "    assert nxt(sr)['state_key']=='qm_ideate'\n"
                    "    (sr/'discovery/03_landscape_ideation.json').write_text('{\"simulated_ideas\":[]}',encoding='utf-8')\n"
                    "    c_hcp2=nxt(sr)\n"
                    "    assert c_hcp2['state_key']=='qm_lock_boundary_outline' and c_hcp2['hcp_gate']=='HCP 2', c_hcp2\n"
                    "    assert ' questions ' not in c_hcp2['local_verification_command'], c_hcp2\n"
                    "    (sr/'discovery/evidence_boundary.json').write_text(json.dumps({'status':'locked','strict_confirmed_criteria':['randomized controlled trial']}),encoding='utf-8')\n"
                    "    (sr/'discovery/outline.json').write_text(json.dumps({'sections':[{'id':'1','title':'Methods'},{'id':'2','title':'Results'}]}),encoding='utf-8')\n"
                    "    c_scr=nxt(sr)\n"
                    "    assert c_scr['state_key']=='qm_sr_screen' and 'screen ' in c_scr['local_verification_command'] and '--target-fit-max' in c_scr['local_verification_command'], c_scr\n"
                    "    (sr/'discovery/04_screening_triage.json').write_text('{}',encoding='utf-8')\n"
                    "    assert nxt(sr)['state_key']=='qm_questions'\n"
                    "    (sr/'discovery/01_question_matrix.json').write_text('{\"questions\":[]}',encoding='utf-8')\n"
                    "    assert nxt(sr)['state_key']=='qm_section_batches'\n"
                    "    (sr/'discovery/section_batches.json').write_text('{\"records\":[]}',encoding='utf-8')\n"
                    "    c_cur=nxt(sr)\n"
                    "    assert c_cur['state_key']=='qm_curate' and 'master_reference_pool.json' in c_cur['local_verification_command'], c_cur\n"
                    "    (sr/'synthesis/master_reference_pool.json').write_text('{\"records\":[]}',encoding='utf-8')\n"
                    "    # Interleaved packet_1 -> draft_1 -> packet_2(--continuity-file) -> draft_2 -> assemble\n"
                    "    assert nxt(sr)['state_key']=='qm_packet' and 'packet_1.md' in nxt(sr)['local_verification_command']\n"
                    "    (sr/'discovery/packets').mkdir(parents=True,exist_ok=True)\n"
                    "    (sr/'discovery/packets/packet_1.md').write_text('# P1\\n',encoding='utf-8')\n"
                    "    c_d1=nxt(sr)\n"
                    "    assert c_d1['state_key']=='qm_draft_section' and c_d1['chat_mode']=='OPEN FRESH CHAT', c_d1\n"
                    "    real_body=' '.join(['evidence']*90)+'\\n'\n"
                    "    (sr/'manuscript/section_1.md').write_text(real_body,encoding='utf-8')\n"
                    "    (sr/'handoffs').mkdir(parents=True,exist_ok=True)\n"
                    "    (sr/'handoffs/continuity_1.md').write_text('- prior line 1\\n',encoding='utf-8')\n"
                    "    c_p2=nxt(sr)\n"
                    "    assert c_p2['state_key']=='qm_packet' and 'packet_2.md' in c_p2['local_verification_command'] and '--continuity-file' in c_p2['local_verification_command'], c_p2\n"
                    "    (sr/'discovery/packets/packet_2.md').write_text('# P2\\n',encoding='utf-8')\n"
                    "    assert nxt(sr)['state_key']=='qm_draft_section'\n"
                    "    (sr/'manuscript/section_2.md').write_text(real_body,encoding='utf-8')\n"
                    "    assert nxt(sr)['state_key']=='qm_assemble_draft'\n"
                    "    (sr/'manuscript/draft_assembled.md').write_text(real_body,encoding='utf-8')\n"
                    "    assert nxt(sr)['state_key']=='qm_verify_preflight'\n"
                    "    subprocess.run([sys.executable,'scripts/episteme.py','init','--slug','or-v251','--base-dir',str(tp),'--article-type','original-research-empirical','--discipline','materials-chemical','--strategy','figures-first-empirical'],check=True,stdout=subprocess.DEVNULL)\n"
                    "    orw=tp/'or-v251'\n"
                    "    assert nxt(orw)['state_key']=='ff_lock_raw'\n"
                    "    (orw/'data/raw/exp.csv').write_text('a,b\\n1,2\\n',encoding='utf-8')\n"
                    "    assert nxt(orw)['state_key']=='ff_ingest_figures'\n"
                    "    (orw/'discovery/outline_figures_first.json').write_text('{\"display_assets\":[]}',encoding='utf-8')\n"
                    "    assert nxt(orw)['state_key']=='ff_comparator_harvest'\n"
                    "    (orw/'discovery/02_corpus_unified.jsonl').write_text('{\"doi\":\"10.1/c\"}\\n',encoding='utf-8')\n"
                    "    assert nxt(orw)['state_key']=='ff_comparator_curate'\n"
                    "    (orw/'synthesis/master_reference_pool.json').write_text('{\"records\":[]}',encoding='utf-8')\n"
                    "    c_ofd=nxt(orw)\n"
                    "    assert c_ofd['state_key']=='ff_draft' and c_ofd['chat_mode']=='OPEN FRESH CHAT', c_ofd\n"
                    "    (orw/'manuscript/draft_assembled.md').write_text(real_body,encoding='utf-8')\n"
                    "    assert nxt(orw)['state_key']=='ff_verify_preflight'\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v251_status_next_strategy_parity_and_notebooklm",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    for strat in ['question-matrix-curated','figures-first-empirical','atomic-notes-zettelkasten','manuscript-rescue-revision']:\n"
                    "        slug=f'p-{strat[:6]}'\n"
                    "        subprocess.run([sys.executable,'scripts/episteme.py','init','--slug',slug,'--base-dir',str(tp),'--article-type','critical-review','--discipline','computational-ai','--strategy',strat],check=True,stdout=subprocess.DEVNULL)\n"
                    "        ws=tp/slug\n"
                    "        st=json.loads(subprocess.check_output([sys.executable,'scripts/episteme.py','status','--workspace',str(ws),'--json'],text=True))\n"
                    "        nx=json.loads(subprocess.check_output([sys.executable,'scripts/episteme.py','next','--workspace',str(ws),'--target-app','notebooklm','--json'],text=True))\n"
                    "        assert st['state_key']==nx['state_key'], (strat, st['state_key'], nx['state_key'])\n"
                    "        assert st['next_command']==nx['local_verification_command'], (strat, st['next_command'], nx['local_verification_command'])\n"
                    "        assert nx['target_app']=='notebooklm'\n"
                    "    qm=tp/'p-questi'\n"
                    "    (qm/'discovery/02_corpus_unified.jsonl').write_text('{\"doi\":\"10.1/x\"}\\n',encoding='utf-8')\n"
                    "    nb=json.loads(subprocess.check_output([sys.executable,'scripts/episteme.py','next','--workspace',str(qm),'--target-app','notebooklm','--json'],text=True))\n"
                    "    assert any('[FORMAT_NOTE]' in x and 'NotebookLM' in x for x in nb['format_notes']), nb\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v251_blind_app_bundle_contracts",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import sys, zipfile\n"
                    "from pathlib import Path\n"
                    "rel=Path('dist/release-bundles')\n"
                    "for zname in ['episteme-rd-orchestrator-gemini.zip','episteme-rd-orchestrator-claude.zip','episteme-rd-orchestrator-chatgpt-codex.zip']:\n"
                    "    zp=rel/zname\n"
                    "    assert zp.is_file(), zp\n"
                    "    with zipfile.ZipFile(zp) as zf:\n"
                    "        assert zf.testzip() is None, zp\n"
                    "        names=set(zf.namelist())\n"
                    "        assert 'episteme-rd-orchestrator/references/outline.schema.json' in names, (zname, names)\n"
                    "        assert 'episteme-rd-orchestrator/references/artifact-contracts.md' in names, (zname, names)\n"
                    "        ac=zf.read('episteme-rd-orchestrator/references/artifact-contracts.md').decode('utf-8')\n"
                    "        for tok in ['raw_compute_outputs.json','gold_seeds.json','NotebookLM','evidence_boundary.json','outline.json','flat-corpus','Risk of Bias','Validation Boundary']:\n"
                    "            assert tok in ac, (zname, tok)\n"
                    "        if 'gemini' in zname:\n"
                    "            assert not any(n.endswith('.py') or n.endswith('.sh') for n in names), names\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v251_packet_abstracts_and_gold_seed_table",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    corp=tp/'c.jsonl'; gj=tp/'g.json'; gmd=tp/'g.md'; mp=tp/'mp.json'; pkt=tp/'p1.md'\n"
                    "    rows=[\n"
                    "        {'doi':f'10.1000/sglt.{i}','title':f'Randomized trial {i} of SGLT2 inhibitor','abstract':f'Patients had eGFR <60 mL/min and HR 0.8{i}.','year':2025,'authors':['Smith J'],'journal':'Lancet','study_type':'research-article','is_oa':True,'concepts':['sglt2','heart failure']}\n"
                    "        for i in range(1,16)\n"
                    "    ]\n"
                    "    corp.write_text('\\n'.join(json.dumps(r) for r in rows)+'\\n',encoding='utf-8')\n"
                    "    subprocess.run([sys.executable,'scripts/episteme.py','ideate','--input',str(corp),'--article-type','critical-review','--discipline','life-medical','--out-json',str(gj),'--out-md',str(gmd)],check=True,stdout=subprocess.DEVNULL)\n"
                    "    md_txt=gmd.read_text(encoding='utf-8')\n"
                    "    assert '## Candidate Gold-Seed DOIs' in md_txt and md_txt.count('10.1000/sglt.')>=3, md_txt\n"
                    "    subprocess.run([sys.executable,'scripts/episteme.py','curate','--mode','flat-corpus','--input-jsonl',str(corp),'--discipline','life-medical','--out-master',str(mp)],check=True,stdout=subprocess.DEVNULL)\n"
                    "    subprocess.run([sys.executable,'scripts/episteme.py','packet','--section-id','1','--master-pool',str(mp),'--discipline','life-medical','--out-packet',str(pkt)],check=True,stdout=subprocess.DEVNULL)\n"
                    "    ptxt=pkt.read_text(encoding='utf-8')\n"
                    "    assert '## Grounded Evidence Snippets' in ptxt and 'Randomized trial 1 of SGLT2 inhibitor' in ptxt and 'eGFR <60 mL/min' in ptxt, ptxt\n"
                    "    assert 'vehicle/bulk/comparator' not in ptxt, ptxt\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v251_or_comparator_split_and_preflight_regex",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, subprocess, sys, tempfile\n"
                    "from pathlib import Path\n"
                    "with tempfile.TemporaryDirectory() as td:\n"
                    "    tp=Path(td)\n"
                    "    draft=tp/'or.md'\n"
                    "    draft.write_text('# Title\\n\\n## Abstract\\nBenchmark test.\\n\\n## Methods\\nPython 3.12 with random_seed = 42 comparing BM25 baseline.\\n\\n## Results\\nSee Table 1: metrics in tables/table1_ir.csv.\\n\\n![Chart](fig1.svg)\\n\\n## Discussion\\n**Limitations & Validation Boundary**: heuristic labels only.\\n\\n## Declarations\\nFunding: none. AI disclosure: local checks.\\n',encoding='utf-8')\n"
                    "    rp=subprocess.run([sys.executable,'scripts/episteme.py','preflight','--input',str(draft),'--profile','elsevier','--article-type','original-research-computational'],capture_output=True,text=True,check=False)\n"
                    "    assert rp.returncode==0, (rp.stdout, rp.stderr)\n"
                    "    pd=json.loads(rp.stdout)\n"
                    "    assert pd['metrics']['tables']>=1, pd['metrics']\n"
                    "sys.exit(0)\n"
                ),
            ),
            expected_exit=0,
        ),
        CheckSpec(
            name="v251_version_sync_and_release_bundles",
            cmd=(
                sys.executable,
                "-c",
                (
                    "import json, sys, zipfile\n"
                    "from pathlib import Path\n"
                    "for mp in ['plugin.json','.claude-plugin/plugin.json']:\n"
                    "    assert json.loads(Path(mp).read_text(encoding='utf-8'))['version']=='2.5.1', mp\n"
                    "mf=json.loads(Path('dist/release-bundles/plugin-manifest.json').read_text(encoding='utf-8'))\n"
                    "assert mf['bundle_version']=='2.5.1' and len(mf['mcp_tools'])==18, mf\n"
                    "for fn in ['episteme-rd-orchestrator-gemini.zip','episteme-rd-orchestrator-claude.zip','episteme-rd-orchestrator-chatgpt-codex.zip']:\n"
                    "    with zipfile.ZipFile(Path('dist/release-bundles')/fn) as zf:\n"
                    "        assert zf.testzip() is None, fn\n"
                    "sys.exit(0)\n"
                ),
            ),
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
