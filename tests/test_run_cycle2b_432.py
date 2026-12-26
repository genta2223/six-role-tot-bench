"""Unit & adversarial regression tests for colab/run_cycle2b_432.py (B-01..B-07, M-01..M-03).

Scientific Guards:
- AST assert == 0 (uses unittest.TestCase assertions only)
- Synthetic data only; zero access to real sealed folders; zero API calls
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from colab import run_cycle2b_432 as runner
from scripts.generate_cycle2b_manifest import GROUP_G3, GROUP_G5, generate_cycle2b_manifest


CATEGORIES = (
    "empirical_anatomy",
    "logic_trap",
    "structural_discovery",
    "lightweight_implementation",
)
SOURCES = (
    ("source_a", "SA"),
    ("source_b", "SB"),
    ("source_c", "SC"),
)

DEFAULT_GRADER_TEMPLATE = (
    'import json\n'
    'START = "<<<FINAL_SUBMISSION>>>"\n'
    'END = "<<<END_FINAL_SUBMISSION>>>"\n'
    'def grade(response_text: str) -> int:\n'
    '    if type(response_text) is not str:\n'
    '        return 0\n'
    '    if response_text.count(START) != 1 or response_text.count(END) != 1:\n'
    '        return 0\n'
    '    body = response_text.split(START, 1)[1].split(END, 1)[0].strip()\n'
    '    try:\n'
    '        obj = json.loads(body)\n'
    '    except Exception:\n'
    '        return 0\n'
    '    return 100 if obj == {"ans": 42} else 0\n'
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _build_synthetic_sealed_suite(
    root: Path,
    *,
    assignment_seed: int = 20261226,
    grader_overrides: dict[str, str] | None = None,
) -> tuple[Path, Path, Path]:
    """Create a synthetic 72-task (144-file) sealed suite + matching lock file + synthetic trusted manifest."""
    suite_dir = root / "synthetic_suite_v2"
    suite_dir.mkdir(parents=True, exist_ok=True)
    overrides = grader_overrides or {}

    files_map: dict[str, dict[str, object]] = {}
    sums_lines: list[str] = []
    task_meta_list: list[dict[str, object]] = []

    fam_idx = 0
    for src_dir, prefix in SOURCES:
        norm_src = runner.EXPECTED_AUTHOR_SOURCE_MAP[src_dir]
        for cat_idx, cat in enumerate(CATEGORIES, start=1):
            bdir_rel = f"{src_dir}/batch{cat_idx}_{cat}"
            bdir = suite_dir / bdir_rel
            bdir.mkdir(parents=True, exist_ok=True)
            for is_clean in (False, True):
                tc = "C" if is_clean else "T"
                for rank in (1, 2, 3):
                    fam_idx += 1
                    tid = f"{prefix}_{cat[:3].upper()}_{tc}_{rank:02d}"
                    fam_id = f"SYN_FAM_{fam_idx:03d}"
                    task_obj = {
                        "task_id": tid,
                        "source_family_id": fam_id,
                        "author_source": src_dir,
                        "category": cat,
                        "is_clean_control": is_clean,
                        "selection_rank": rank,
                        "title": f"Synthetic task {tid}",
                        "prompt": f"Return {{\"ans\": 42}} inside final submission tags for {tid}.",
                        "scoring_rubric_100": {"ans": 100},
                        "reference_answer_submission": '<<<FINAL_SUBMISSION>>>{"ans":42}<<<END_FINAL_SUBMISSION>>>',
                        "reference_derivation": "Synthetic constant 42.",
                        "qa_cases": [
                            {
                                "case_id": f"{tid}_ref",
                                "kind": "reference",
                                "input": '<<<FINAL_SUBMISSION>>>{"ans":42}<<<END_FINAL_SUBMISSION>>>',
                                "expected_score": 100,
                            }
                        ],
                    }
                    task_meta_list.append(
                        {
                            "task_id": tid,
                            "category": cat,
                            "is_clean": is_clean,
                            "author_source": norm_src,
                            "source_family_id": fam_id,
                        }
                    )
                    j_rel = f"{bdir_rel}/{tid}.json"
                    p_rel = f"{bdir_rel}/grade_{tid}.py"
                    j_bytes = (json.dumps(task_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                    p_src = overrides.get(tid, DEFAULT_GRADER_TEMPLATE)
                    p_bytes = p_src.encode("utf-8")
                    (suite_dir / j_rel).write_bytes(j_bytes)
                    (suite_dir / p_rel).write_bytes(p_bytes)
                    j_sha = _sha256_bytes(j_bytes)
                    p_sha = _sha256_bytes(p_bytes)
                    files_map[j_rel] = {"sha256": j_sha, "bytes": len(j_bytes)}
                    files_map[p_rel] = {"sha256": p_sha, "bytes": len(p_bytes)}
                    sums_lines.append(f"{j_sha}  {j_rel}")
                    sums_lines.append(f"{p_sha}  {p_rel}")

    sums_lines.sort(key=lambda ln: ln.split("  ", 1)[1])
    sums_bytes = ("\n".join(sums_lines) + "\n").encode("utf-8")
    sums_path = suite_dir / runner.SEALED_SHA256SUMS_NAME
    sums_path.write_bytes(sums_bytes)

    manifest_obj = {
        "schema_version": "1.0.0",
        "file_count": len(files_map),
        "files": dict(sorted(files_map.items())),
    }
    manifest_bytes = (json.dumps(manifest_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    manifest_path = suite_dir / runner.SEALED_MANIFEST_NAME
    manifest_path.write_bytes(manifest_bytes)

    coin_seed, block_seed = runner._derive_seeds(assignment_seed)
    exp_sched = generate_cycle2b_manifest(
        tasks=task_meta_list,
        coin_seed=coin_seed,
        block_seed=block_seed,
        backend="gemini",
        model_id="gemini-3.5-flash-lite",
        max_output_tokens=8192,
        temperature=0.3,
        max_attempts=3,
        experiment_id="CYCLE_2B_INDEPENDENT_HOLDOUT",
    )
    exp_core = runner._extract_schedule_core(exp_sched)
    exp_msha, exp_bsha = runner.compute_schedule_hashes(exp_core)

    lock_obj = {
        "schema_version": "1.0.0",
        "experiment_id": "CYCLE_2B_INDEPENDENT_HOLDOUT",
        "design_profile": "DESIGN_V1",
        "gate_a_commit_sha": "e58d9bc5d90e2061c76b49da43ae8f3a4925ee0a",
        "target_model": "gemini-3.5-flash-lite",
        "max_output_tokens": 8192,
        "temperature": 0.3,
        "groups": ["G3_six_role_tot", "G5_role_free_tot"],
        "total_tasks": 72,
        "replications_per_group": 3,
        "total_slots": 432,
        "assignment_seed": assignment_seed,
        "coin_seed": coin_seed,
        "block_seed": block_seed,
        "author_source_mapping": dict(runner.EXPECTED_AUTHOR_SOURCE_MAP),
        "expected_schedule_manifest_sha256": exp_msha,
        "expected_schedule_body_canon_sha256": exp_bsha,
        "bootstrap_iterations": 100000,
        "bootstrap_seed": 20261225,
        "sealed_suite_reference": {
            "suite": "synthetic_suite_v2",
            "manifest_master_sha256": _sha256_bytes(manifest_bytes),
            "sha256sums_master_sha256": _sha256_bytes(sums_bytes),
        },
    }
    lock_bytes = (json.dumps(lock_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    lock_path = root / "synthetic_lock.json"
    lock_path.write_bytes(lock_bytes)

    trusted_manifest_obj = {
        "schema_version": "1.0.0",
        "files": {
            runner.TRUSTED_LOCK_REL_PATH: {
                "sha256": _sha256_bytes(lock_bytes),
                "bytes": len(lock_bytes),
            }
        },
    }
    trusted_manifest_path = root / "synthetic_trusted_manifest.json"
    trusted_manifest_path.write_bytes(
        (json.dumps(trusted_manifest_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    )
    return suite_dir, lock_path, trusted_manifest_path


def _run_synthetic_production_generation(
    suite_dir: Path,
    lock_path: Path,
    trusted_manifest_path: Path,
    out_dir: Path,
    *,
    g3_correct: bool = True,
    g5_correct: bool = False,
) -> tuple[Path, dict, dict, dict]:
    """Run Stage-1 production generation with a deterministic mock caller and return (work_dir, seal_info, schedule, gen_lock)."""
    work_dir = runner.resolve_work_dir(out_dir, "production")
    seal_info = runner.verify_sealed_suite(
        suite_dir,
        lock_path,
        execution_mode="production",
        trusted_manifest_path=trusted_manifest_path,
    )
    lock = seal_info["lock"]
    lock_sha = seal_info["lock_sha256"]
    tasks_by_id = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)
    run_id = "prod-test-001"
    schedule = runner.ensure_schedule(
        tasks_by_id,
        lock,
        lock_sha,
        work_dir,
        execution_mode="production",
        run_id=run_id,
    )
    slot_lookup = {
        runner.render_slot_prompt(REPO_ROOT, str(s["group"]), tasks_by_id[str(s["task_id"])]["prompt"], int(lock["max_output_tokens"])): (
            str(s["task_id"]),
            str(s["group"]),
        )
        for s in schedule["slots"]
    }

    def _caller(prompt_text: str) -> dict:
        tid, grp = slot_lookup[prompt_text]
        ref_sub = tasks_by_id[tid]["reference_answer_submission"]
        wrong_sub = "<<<FINAL_SUBMISSION>>>{}<<<END_FINAL_SUBMISSION>>>"
        if grp == GROUP_G3:
            raw = ref_sub if g3_correct else wrong_sub
        else:
            raw = ref_sub if g5_correct else wrong_sub
        return {
            "raw_text": raw,
            "candidates_present": True,
            "finish_reason": "STOP",
            "in_tokens": 300,
            "out_tokens": 120,
            "thinking_tokens": None,
            "usage_metadata_raw": {
                "prompt_token_count": 300,
                "candidates_token_count": 120,
                "thoughts_token_count": None,
            },
            "latency_s": 0.001,
            "sdk_version": "test-sdk-1.2.3",
            "sdk_auto_retry_disabled": True,
        }

    gen_lock = runner.execute_generation_slots(
        schedule=schedule,
        tasks_by_id=tasks_by_id,
        seal_info=seal_info,
        work_dir=work_dir,
        lock=lock,
        lock_sha256=lock_sha,
        repo_root=REPO_ROOT,
        execution_mode="production",
        run_id=run_id,
        caller_fn=_caller,
        ping_fn=None,
        runtime_meta={"sdk_version": "test-sdk-1.2.3", "sdk_auto_retry_disabled": True},
    )
    return work_dir, seal_info, schedule, gen_lock


class TestRunCycle2B432(unittest.TestCase):
    def test_preregistration_lock_file_valid(self) -> None:
        lock_path = REPO_ROOT / "manifests" / "cycle2b_preregistration_lock.json"
        lock, lock_sha = runner.load_lock_file(lock_path, execution_mode="dry_run")
        self.assertEqual(len(lock_sha), 64)
        self.assertEqual(lock["experiment_id"], "CYCLE_2B_INDEPENDENT_HOLDOUT")
        self.assertEqual(lock["design_profile"], "DESIGN_V1")
        self.assertEqual(lock["total_tasks"], 72)
        self.assertEqual(lock["total_slots"], 432)
        self.assertEqual(lock["assignment_seed"], 20261226)
        self.assertEqual(lock["coin_seed"], 20261226)
        self.assertEqual(lock["block_seed"], 446131143)
        self.assertEqual(lock["bootstrap_iterations"], 100000)
        self.assertEqual(lock["bootstrap_seed"], 20261225)
        self.assertEqual(
            lock["expected_schedule_manifest_sha256"],
            "99c76b83e65326094120ec7652f0bbef9bb1c70eab06b1d128dd7b5a67bc008b",
        )
        self.assertEqual(
            lock["expected_schedule_body_canon_sha256"],
            "ddc2d8e454da7975ce9815f272743d7cac4136048de2e8732a5c19c5ae3b8747",
        )
        self.assertEqual(lock["sealed_suite_reference"]["source_c_audit_verdict"], "GO")

    def test_dry_run_end_to_end_and_resume(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_dry_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, _ = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            cmd = [
                sys.executable,
                str(REPO_ROOT / "colab" / "run_cycle2b_432.py"),
                "--suite-dir", str(suite_dir),
                "--lock-file", str(lock_path),
                "--output-dir", str(out_dir),
                "--mode", "dry-run",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, msg=res.stderr or res.stdout)
            payload = json.loads(res.stdout)
            self.assertEqual(payload["total_slots_verified"], 432)
            self.assertEqual(payload["execution_mode"], "dry_run")
            self.assertTrue(payload["independent_regrade_verified"])

            # Verify dry-run outputs live strictly under out_dir/dry_run and NOT out_dir/production
            dry_dir = out_dir / "dry_run"
            self.assertTrue((dry_dir / runner.DRY_RUN_MARKER_FILENAME).is_file())
            self.assertTrue((dry_dir / runner.SCHEDULE_FILENAME).is_file())
            self.assertTrue((dry_dir / runner.GENERATIONS_FILENAME).is_file())
            self.assertTrue((dry_dir / runner.GENERATION_LOCK_FILENAME).is_file())
            self.assertTrue((dry_dir / runner.SCORES_FILENAME).is_file())
            self.assertTrue((dry_dir / runner.SCORING_LOCK_FILENAME).is_file())
            self.assertTrue((dry_dir / runner.REPORT_JSON_FILENAME).is_file())
            self.assertTrue((dry_dir / runner.REPORT_MD_FILENAME).is_file())
            self.assertFalse((out_dir / "production").exists())

            gen_lines = [ln for ln in (dry_dir / runner.GENERATIONS_FILENAME).read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(gen_lines), 432)
            first_rec = json.loads(gen_lines[0])
            self.assertIsNone(first_rec["thinking_tokens"])
            self.assertNotIn("score_int", first_rec)

            # Resume dry-run should skip all 432 slots without duplicating rows
            res2 = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(res2.returncode, 0, msg=res2.stderr or res2.stdout)
            gen_lines2 = [ln for ln in (dry_dir / runner.GENERATIONS_FILENAME).read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(gen_lines2), 432)

    def test_b01_two_stage_locks_and_no_score_in_run(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_b01_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, _, _, gen_lock = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir
            )
            # 1) Generation JSONL must contain zero score_int fields
            gen_path = work_dir / runner.GENERATIONS_FILENAME
            for ln in gen_path.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    self.assertNotIn("score_int", json.loads(ln))

            # 2) Analyze before scoring lock exists must fail with IncompleteDataError and write INCOMPLETE
            with self.assertRaises(runner.IncompleteDataError):
                runner.analyze_results(
                    suite_dir=suite_dir,
                    lock_file=lock_path,
                    output_dir=out_dir,
                    execution_mode="production",
                    trusted_manifest_path=trusted_manifest,
                )
            rep_inc = json.loads((work_dir / runner.REPORT_JSON_FILENAME).read_text(encoding="utf-8"))
            self.assertEqual(rep_inc["final_status"], "INCOMPLETE")

            # 3) Run isolated score stage -> creates Scoring Lock bound to Generation Lock
            scoring_lock = runner.score_generations(
                suite_dir=suite_dir,
                lock_file=lock_path,
                output_dir=out_dir,
                execution_mode="production",
                trusted_manifest_path=trusted_manifest,
            )
            self.assertEqual(scoring_lock["generation_lock_sha256"], gen_lock["generation_lock_sha256"])

            # 4) Tampering Scoring Lock must fail analyze with SealVerificationError and write INVALID
            sl_path = work_dir / runner.SCORING_LOCK_FILENAME
            orig_sl = sl_path.read_bytes()
            sl_obj = json.loads(orig_sl.decode("utf-8"))
            sl_obj["run_id"] = "tampered-run-id"
            sl_path.write_bytes((json.dumps(sl_obj, indent=2) + "\n").encode("utf-8"))
            with self.assertRaises(runner.SealVerificationError):
                runner.analyze_results(
                    suite_dir=suite_dir,
                    lock_file=lock_path,
                    output_dir=out_dir,
                    execution_mode="production",
                    trusted_manifest_path=trusted_manifest,
                )
            rep_inv = json.loads((work_dir / runner.REPORT_JSON_FILENAME).read_text(encoding="utf-8"))
            self.assertEqual(rep_inv["final_status"], "INVALID")

            # Restore Scoring Lock and verify full production analyze completes (also validates M-01 n_boot=100000!)
            sl_path.write_bytes(orig_sl)
            report = runner.analyze_results(
                suite_dir=suite_dir,
                lock_file=lock_path,
                output_dir=out_dir,
                execution_mode="production",
                trusted_manifest_path=trusted_manifest,
            )
            self.assertEqual(report["final_status"], "STRONG_REPLICATION")
            self.assertEqual(report["bootstrap_config"]["n_boot"], 100000)
            self.assertEqual(report["bootstrap_config"]["seed"], 20261225)
            self.assertEqual(report["auxiliary_intervals"]["stratified_bootstrap_95_ci"]["n_boot"], 100000)

    def test_b02_dry_run_production_isolation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_b02_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            runner.run_dry_run(suite_dir, lock_path, out_dir, REPO_ROOT)
            dry_dir = out_dir / "dry_run"

            # Pointing production mode directly at dry_run directory must be rejected
            with self.assertRaises(runner.SealVerificationError) as ctx:
                runner.resolve_work_dir(dry_dir, "production")
            self.assertIn("DRY_RUN_CONTAMINATION_DETECTED", str(ctx.exception))

            # Even if someone copies dry_run artifacts into production/, production score & analyze must reject
            prod_dir = out_dir / "production"
            prod_dir.mkdir(parents=True, exist_ok=True)
            for item in dry_dir.iterdir():
                if item.is_file():
                    (prod_dir / item.name).write_bytes(item.read_bytes())

            with self.assertRaises(runner.SealVerificationError) as ctx2:
                runner.score_generations(
                    suite_dir=suite_dir,
                    lock_file=lock_path,
                    output_dir=out_dir,
                    execution_mode="production",
                    trusted_manifest_path=trusted_manifest,
                )
            self.assertIn("DRY_RUN_CONTAMINATION_DETECTED", str(ctx2.exception))

            # Even if marker file is deleted, execution_mode="dry_run" inside schedule/records/locks must be rejected
            (prod_dir / runner.DRY_RUN_MARKER_FILENAME).unlink()
            with self.assertRaises(runner.SealVerificationError):
                runner.analyze_results(
                    suite_dir=suite_dir,
                    lock_file=lock_path,
                    output_dir=out_dir,
                    execution_mode="production",
                    trusted_manifest_path=trusted_manifest,
                )

    def test_b03_schedule_and_record_tamper_attacks(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_b03_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, seal_info, schedule, _ = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir
            )
            lock = seal_info["lock"]
            lock_sha = seal_info["lock_sha256"]
            tasks_by_id = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)
            exp_prompts = runner._compute_expected_prompt_hashes(schedule, tasks_by_id, lock, REPO_ROOT)

            # 1) Schedule body tampered while keeping manifest_sha256 field unchanged
            sched_path = work_dir / runner.SCHEDULE_FILENAME
            orig_sched_bytes = sched_path.read_bytes()
            tampered_sched = json.loads(orig_sched_bytes.decode("utf-8"))
            tampered_sched["slots"][0]["group"] = (
                GROUP_G5 if tampered_sched["slots"][0]["group"] == GROUP_G3 else GROUP_G3
            )
            sched_path.write_bytes((json.dumps(tampered_sched, indent=2) + "\n").encode("utf-8"))
            with self.assertRaises(runner.SealVerificationError):
                runner.ensure_schedule(
                    tasks_by_id, lock, lock_sha, work_dir, execution_mode="production", run_id="prod-test-001"
                )
            sched_path.write_bytes(orig_sched_bytes)

            # Load valid records for targeted field-spoofing attacks
            valid_recs = runner._load_jsonl_by_slot(work_dir / runner.GENERATIONS_FILENAME)

            # 2) Different seed / schedule_manifest_sha256 mixed in
            bad_seed = {k: dict(v) for k, v in valid_recs.items()}
            bad_seed[1]["schedule_manifest_sha256"] = "0" * 64
            with self.assertRaises(runner.SealVerificationError):
                runner.validate_slot_records(
                    bad_seed, schedule=schedule, tasks_by_id=tasks_by_id, lock=lock, lock_sha256=lock_sha,
                    expected_prompt_hashes=exp_prompts, execution_mode="production", kind="generation", require_complete=True,
                )

            # 3) rep=1 spoofing
            bad_rep = {k: dict(v) for k, v in valid_recs.items()}
            for rec in bad_rep.values():
                rec["rep"] = 1
            with self.assertRaises(runner.SealVerificationError):
                runner.validate_slot_records(
                    bad_rep, schedule=schedule, tasks_by_id=tasks_by_id, lock=lock, lock_sha256=lock_sha,
                    expected_prompt_hashes=exp_prompts, execution_mode="production", kind="generation", require_complete=True,
                )

            # 4) model='other' spoofing
            bad_model = {k: dict(v) for k, v in valid_recs.items()}
            bad_model[1]["model"] = "other"
            with self.assertRaises(runner.SealVerificationError):
                runner.validate_slot_records(
                    bad_model, schedule=schedule, tasks_by_id=tasks_by_id, lock=lock, lock_sha256=lock_sha,
                    expected_prompt_hashes=exp_prompts, execution_mode="production", kind="generation", require_complete=True,
                )

            # 5) Full G3 <-> G5 group label swap
            swapped = {k: dict(v) for k, v in valid_recs.items()}
            for rec in swapped.values():
                rec["group"] = GROUP_G5 if rec["group"] == GROUP_G3 else GROUP_G3
            with self.assertRaises(runner.SealVerificationError):
                runner.validate_slot_records(
                    swapped, schedule=schedule, tasks_by_id=tasks_by_id, lock=lock, lock_sha256=lock_sha,
                    expected_prompt_hashes=exp_prompts, execution_mode="production", kind="generation", require_complete=True,
                )

    def test_b04_cumulative_attempts_across_restarts_billing_and_empty_sdk(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_b04_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)

            # Case A: 503 across restarts -> cumulative 3 attempts max; 4th attempt refused without calling API
            out_a = root / "out_a"
            work_a = runner.resolve_work_dir(out_a, "production")
            seal_info = runner.verify_sealed_suite(
                suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest
            )
            lock = seal_info["lock"]
            lock_sha = seal_info["lock_sha256"]
            tasks = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)
            schedule = runner.ensure_schedule(
                tasks, lock, lock_sha, work_a, execution_mode="production", run_id="b04-a"
            )

            # First run: fail 2 times on slot 1 (max_retries=2 in run 1 to simulate crash/stop after 2 attempts)
            calls_a = [0]

            def _fail_503(_prompt: str) -> dict:
                calls_a[0] += 1
                raise RuntimeError("503 Service Unavailable")

            with self.assertRaises(runner.IncompleteDataError):
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_a,
                    lock=lock, lock_sha256=lock_sha, repo_root=REPO_ROOT, execution_mode="production",
                    run_id="b04-a", caller_fn=_fail_503, max_retries=2, backoff_base_s=0.001,
                )
            self.assertEqual(calls_a[0], 2)

            # Second run (restart with standard max_retries=3): only 1 more attempt allowed (cumulative=3)
            with self.assertRaises(runner.IncompleteDataError):
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_a,
                    lock=lock, lock_sha256=lock_sha, repo_root=REPO_ROOT, execution_mode="production",
                    run_id="b04-a", caller_fn=_fail_503, max_retries=3, backoff_base_s=0.001,
                )
            self.assertEqual(calls_a[0], 3)

            # Third run (restart): cumulative attempts already 3 -> 4th attempt MUST be refused with 0 API calls!
            with self.assertRaises(runner.IncompleteDataError):
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_a,
                    lock=lock, lock_sha256=lock_sha, repo_root=REPO_ROOT, execution_mode="production",
                    run_id="b04-a", caller_fn=_fail_503, max_retries=3, backoff_base_s=0.001,
                )
            self.assertEqual(calls_a[0], 3)
            status_a = json.loads((work_a / runner.RUN_STATUS_FILENAME).read_text(encoding="utf-8"))
            self.assertEqual(status_a["status"], "INCOMPLETE_CONFIRMATORY_DATA")
            self.assertEqual(len(runner._load_jsonl_by_slot(work_a / runner.GENERATIONS_FILENAME)), 0)

            # Case B: Billing / quota 429 must NOT retry (aborts on attempt 1)
            out_b = root / "out_b"
            work_b = runner.resolve_work_dir(out_b, "production")
            schedule_b = runner.ensure_schedule(
                tasks, lock, lock_sha, work_b, execution_mode="production", run_id="b04-b"
            )
            calls_b = [0]

            def _fail_billing(_prompt: str) -> dict:
                calls_b[0] += 1
                raise RuntimeError("429 You exceeded your current quota, please check your plan and billing details")

            with self.assertRaises(runner.IncompleteDataError):
                runner.execute_generation_slots(
                    schedule=schedule_b, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_b,
                    lock=lock, lock_sha256=lock_sha, repo_root=REPO_ROOT, execution_mode="production",
                    run_id="b04-b", caller_fn=_fail_billing, max_retries=3, backoff_base_s=0.001,
                )
            self.assertEqual(calls_b[0], 1)

            # Case C: Abnormal empty SDK response must NOT be accepted as 0-score empty text
            out_c = root / "out_c"
            work_c = runner.resolve_work_dir(out_c, "production")
            schedule_c = runner.ensure_schedule(
                tasks, lock, lock_sha, work_c, execution_mode="production", run_id="b04-c"
            )

            def _empty_sdk(_prompt: str) -> dict:
                return {
                    "raw_text": "",
                    "candidates_present": False,
                    "finish_reason": None,
                    "in_tokens": None,
                    "out_tokens": None,
                    "thinking_tokens": None,
                    "usage_metadata_raw": None,
                    "latency_s": 0.001,
                }

            with self.assertRaises(runner.IncompleteDataError):
                runner.execute_generation_slots(
                    schedule=schedule_c, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_c,
                    lock=lock, lock_sha256=lock_sha, repo_root=REPO_ROOT, execution_mode="production",
                    run_id="b04-c", caller_fn=_empty_sdk, max_retries=3, backoff_base_s=0.001,
                )
            self.assertEqual(len(runner._load_jsonl_by_slot(work_c / runner.GENERATIONS_FILENAME)), 0)

    def test_b05_altered_seed_lock_rejected_in_production_cli(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_b05_") as tmp:
            root = Path(tmp)
            suite_dir, alt_lock_path, _ = _build_synthetic_sealed_suite(root, assignment_seed=99999999)
            out_dir = root / "out"

            cmd = [
                sys.executable,
                str(REPO_ROOT / "colab" / "run_cycle2b_432.py"),
                "--suite-dir", str(suite_dir),
                "--lock-file", str(alt_lock_path),
                "--output-dir", str(out_dir),
                "--mode", "verify-seal",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("PREREGISTRATION_LOCK_UNTRUSTED_OR_TAMPERED", res.stderr + res.stdout)

    def test_b06_extra_file_symlink_and_in_memory_byte_reuse(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_b06_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)

            # 1) Unregistered extra.py must be rejected
            extra_file = suite_dir / "extra.py"
            extra_file.write_text("print('sneaky')\n", encoding="utf-8")
            with self.assertRaises(runner.SealVerificationError) as ctx:
                runner.verify_sealed_suite(
                    suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest
                )
            self.assertIn("SEALED_UNREGISTERED_FILE", str(ctx.exception))
            extra_file.unlink()

            # 2) Symlink inside suite_dir must be rejected (real symlink if OS permits, else patched is_symlink)
            sym_path = suite_dir / "link_extra.py"
            created_real_symlink = False
            try:
                os.symlink(str(suite_dir / runner.SEALED_MANIFEST_NAME), str(sym_path))
                created_real_symlink = True
            except OSError:
                created_real_symlink = False

            if created_real_symlink:
                with self.assertRaises(runner.SealVerificationError) as ctx_sym:
                    runner.verify_sealed_suite(
                        suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest
                    )
                self.assertIn("SEALED_UNEXPECTED_SYMLINK", str(ctx_sym.exception))
                sym_path.unlink()
            else:
                orig_is_symlink = Path.is_symlink

                def _fake_is_symlink(self_p: Path) -> bool:
                    if self_p.name == "SA_EMP_T_01.json":
                        return True
                    return orig_is_symlink(self_p)

                with mock.patch.object(Path, "is_symlink", _fake_is_symlink):
                    with self.assertRaises(runner.SealVerificationError) as ctx_sym:
                        runner.verify_sealed_suite(
                            suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest
                        )
                    self.assertIn("SEALED_UNEXPECTED_SYMLINK", str(ctx_sym.exception))

            # 3) Verified in-memory bytes are reused even if disk JSON is mutated after verify_sealed_suite
            seal_info = runner.verify_sealed_suite(
                suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest
            )
            disk_json = suite_dir / "source_a" / "batch1_empirical_anatomy" / "SA_EMP_T_01.json"
            disk_json.write_text('{"corrupted": true}\n', encoding="utf-8")
            tasks = runner.load_verified_tasks(
                seal_info["verified_bytes"], seal_info["verified_files"], seal_info["lock"]
            )
            self.assertEqual(tasks["SA_EMP_T_01"]["task_id"], "SA_EMP_T_01")
            self.assertIn("SA_EMP_T_01", tasks["SA_EMP_T_01"]["prompt"])

    def test_b07_isolated_subprocess_strips_api_key_and_rejects_bad_grader(self) -> None:
        # 1) Grader checks that GEMINI_API_KEY is NOT present in subprocess environment
        env_check_grader = (
            'import os\n'
            'def grade(response_text: str) -> int:\n'
            '    if "GEMINI_API_KEY" in os.environ or "GOOGLE_API_KEY" in os.environ:\n'
            '        return 0\n'
            '    return 100\n'
        )
        with tempfile.TemporaryDirectory(prefix="c2b_b07_env_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(
                root, grader_overrides={"SA_EMP_T_01": env_check_grader}
            )
            seal_info = runner.verify_sealed_suite(
                suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest
            )
            tasks = runner.load_verified_tasks(
                seal_info["verified_bytes"], seal_info["verified_files"], seal_info["lock"]
            )
            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "TOP_SECRET_KEY", "GOOGLE_API_KEY": "TOP_SECRET_2"}):
                scores = runner.grade_in_isolated_subprocess(
                    tasks, [{"slot_idx": 1, "task_id": "SA_EMP_T_01", "raw_text": "anything"}]
                )
            self.assertEqual(scores[1], 100)

        # 2) Crashing grader raises ScoringExecutionError (never converted to 0)
        crash_grader = (
            'import sys\n'
            'def grade(response_text: str) -> int:\n'
            '    sys.exit(7)\n'
        )
        with tempfile.TemporaryDirectory(prefix="c2b_b07_crash_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(
                root, grader_overrides={"SA_EMP_T_01": crash_grader}
            )
            seal_info = runner.verify_sealed_suite(
                suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest
            )
            tasks = runner.load_verified_tasks(
                seal_info["verified_bytes"], seal_info["verified_files"], seal_info["lock"]
            )
            with self.assertRaises(runner.ScoringExecutionError):
                runner.grade_in_isolated_subprocess(
                    tasks, [{"slot_idx": 1, "task_id": "SA_EMP_T_01", "raw_text": "anything"}]
                )

        # 3) Grader returning bool/float raises ScoringExecutionError (never converted to 0)
        bool_grader = (
            'def grade(response_text: str):\n'
            '    return True\n'
        )
        with tempfile.TemporaryDirectory(prefix="c2b_b07_bool_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(
                root, grader_overrides={"SA_EMP_T_01": bool_grader}
            )
            seal_info = runner.verify_sealed_suite(
                suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest
            )
            tasks = runner.load_verified_tasks(
                seal_info["verified_bytes"], seal_info["verified_files"], seal_info["lock"]
            )
            with self.assertRaises(runner.ScoringExecutionError):
                runner.grade_in_isolated_subprocess(
                    tasks, [{"slot_idx": 1, "task_id": "SA_EMP_T_01", "raw_text": "anything"}]
                )

    def test_m01_m02_m03_secondary_holm_historical_and_labels(self) -> None:
        # M-03 exact decision matrix labels
        self.assertEqual(runner._classify_outcome(0.20, True), "STRONG_REPLICATION")
        self.assertEqual(runner._classify_outcome(0.05, True), "POSITIVE_REPLICATION")
        self.assertEqual(runner._classify_outcome(-0.05, True), "DIRECTIONAL_REFUTATION")
        self.assertEqual(runner._classify_outcome(0.05, False), "INCONCLUSIVE_POSITIVE")
        self.assertEqual(runner._classify_outcome(0.0, False), "INCONCLUSIVE_NULL_OR_NEGATIVE")
        self.assertEqual(runner._classify_outcome(-0.05, False), "INCONCLUSIVE_NULL_OR_NEGATIVE")

        # Full dry-run with zero delta (G3 == G5) checks M-02 outputs & INCONCLUSIVE_NULL_OR_NEGATIVE
        with tempfile.TemporaryDirectory(prefix="c2b_m02_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, _, _, _ = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir, g3_correct=True, g5_correct=True
            )
            # Check B-07 provenance fields on generation records
            first_gen = json.loads((work_dir / runner.GENERATIONS_FILENAME).read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(first_gen["sdk_version"], "test-sdk-1.2.3")
            self.assertIsNone(first_gen["thinking_tokens"])
            self.assertEqual(first_gen["usage_metadata_raw"]["candidates_token_count"], 120)
            self.assertIsNone(first_gen["usage_metadata_raw"]["thoughts_token_count"])

            runner.score_generations(
                suite_dir=suite_dir,
                lock_file=lock_path,
                output_dir=out_dir,
                execution_mode="production",
                trusted_manifest_path=trusted_manifest,
            )
            report = runner.analyze_results(
                suite_dir=suite_dir,
                lock_file=lock_path,
                output_dir=out_dir,
                execution_mode="production",
                trusted_manifest_path=trusted_manifest,
            )
            self.assertEqual(report["final_status"], "INCONCLUSIVE_NULL_OR_NEGATIVE")
            self.assertEqual(report["primary_confirmatory"]["outcome_classification"], "INCONCLUSIVE_NULL_OR_NEGATIVE")
            sec = report["secondary_exploratory_family"]
            self.assertIn("Trap", sec)
            self.assertIn("Clean", sec)
            self.assertIn("Trap_x_Clean_interaction", sec)
            for key in ("Trap", "Clean", "Trap_x_Clean_interaction"):
                self.assertIn("holm_adjusted_p_value", sec[key])
                self.assertIn("reject_holm_alpha_005", sec[key])
            self.assertIn("PRED-02", sec["prediction_evaluations"])
            self.assertIn("PRED-04", sec["prediction_evaluations"])
            hist = report["auxiliary_intervals"]["historical_mixture_sensitivity"]
            self.assertEqual(hist["weights"], {"Trap": "2/3", "Clean": "1/3"})
            self.assertEqual(hist["delta_historical_mixture"], 0.0)

            md_text = (work_dir / runner.REPORT_MD_FILENAME).read_text(encoding="utf-8")
            self.assertIn("Holm-Bonferroni", md_text)
            self.assertIn("Historical Mixture Sensitivity", md_text)
            self.assertIn("INCONCLUSIVE_NULL_OR_NEGATIVE", md_text)

    def test_seal_tamper_rejected_with_nonzero_exit(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_tamper_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            target_grader = suite_dir / "source_a" / "batch1_empirical_anatomy" / "grade_SA_EMP_T_01.py"
            target_grader.write_text(target_grader.read_text(encoding="utf-8") + "# tampered\n", encoding="utf-8")

            with self.assertRaises(runner.SealVerificationError) as ctx:
                runner.verify_sealed_suite(
                    suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest
                )
            self.assertIn("SEALED_FILE_HASH_MISMATCH", str(ctx.exception))

    def test_r01_rerun_after_generation_lock_immutable_and_zero_api_calls(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r01_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, seal_info, schedule, _ = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir
            )
            gl_path = work_dir / runner.GENERATION_LOCK_FILENAME
            before_bytes = gl_path.read_bytes()
            before_sha = _sha256_bytes(before_bytes)

            lock = seal_info["lock"]
            lock_sha = seal_info["lock_sha256"]
            tasks = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)

            ping_calls = [0]
            api_calls = [0]

            def _ping() -> None:
                ping_calls[0] += 1

            def _caller(_prompt: str) -> dict:
                api_calls[0] += 1
                raise RuntimeError("Should not be called")

            runner.execute_generation_slots(
                schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                lock=lock, lock_sha256=lock_sha, repo_root=REPO_ROOT, execution_mode="production",
                run_id=schedule["run_id"], caller_fn=_caller, ping_fn=_ping,
            )
            self.assertEqual(ping_calls[0], 0)
            self.assertEqual(api_calls[0], 0)
            self.assertEqual(_sha256_bytes(gl_path.read_bytes()), before_sha)
            self.assertEqual(gl_path.read_bytes(), before_bytes)

    def test_r02_tamper_raw_text_after_generation_lock_rejected_not_resealed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r02_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, seal_info, schedule, _ = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir
            )
            gl_path = work_dir / runner.GENERATION_LOCK_FILENAME
            orig_gl_bytes = gl_path.read_bytes()

            gen_path = work_dir / runner.GENERATIONS_FILENAME
            lines = [json.loads(ln) for ln in gen_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            lines[0]["raw_text"] = '<<<FINAL_SUBMISSION>>>{"ans":999}<<<END_FINAL_SUBMISSION>>>'
            lines[0]["raw_text_sha256"] = _sha256_bytes(lines[0]["raw_text"].encode("utf-8"))
            gen_path.write_bytes(("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n").encode("utf-8"))

            lock = seal_info["lock"]
            tasks = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)
            with self.assertRaises(runner.SealVerificationError):
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                    lock=lock, lock_sha256=seal_info["lock_sha256"], repo_root=REPO_ROOT,
                    execution_mode="production", run_id=schedule["run_id"],
                    caller_fn=lambda _p: {}, ping_fn=None,
                )
            self.assertEqual(gl_path.read_bytes(), orig_gl_bytes)

    def test_r03_tamper_usage_metadata_after_generation_lock_rejected_not_resealed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r03_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, seal_info, schedule, _ = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir
            )
            gl_path = work_dir / runner.GENERATION_LOCK_FILENAME
            orig_gl_bytes = gl_path.read_bytes()

            gen_path = work_dir / runner.GENERATIONS_FILENAME
            lines = [json.loads(ln) for ln in gen_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            lines[0]["usage_metadata_raw"]["candidates_token_count"] = 99999
            gen_path.write_bytes(("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n").encode("utf-8"))

            lock = seal_info["lock"]
            tasks = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)
            with self.assertRaises(runner.SealVerificationError):
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                    lock=lock, lock_sha256=seal_info["lock_sha256"], repo_root=REPO_ROOT,
                    execution_mode="production", run_id=schedule["run_id"],
                    caller_fn=lambda _p: {}, ping_fn=None,
                )
            self.assertEqual(gl_path.read_bytes(), orig_gl_bytes)

    def test_r04_empty_attempt_log_rejected_on_lock_rerun_and_analyze(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r04_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, seal_info, schedule, _ = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir
            )
            runner.score_generations(
                suite_dir=suite_dir, lock_file=lock_path, output_dir=out_dir,
                execution_mode="production", trusted_manifest_path=trusted_manifest,
            )

            # Wipe attempt log to empty file
            att_path = work_dir / runner.ATTEMPT_LOG_FILENAME
            att_path.write_bytes(b"")

            lock = seal_info["lock"]
            tasks = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)

            # 1) Rerun rejected
            with self.assertRaises(runner.SealVerificationError):
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                    lock=lock, lock_sha256=seal_info["lock_sha256"], repo_root=REPO_ROOT,
                    execution_mode="production", run_id=schedule["run_id"],
                    caller_fn=lambda _p: {}, ping_fn=None,
                )
            # 2) Analyze rejected
            with self.assertRaises(runner.SealVerificationError):
                runner.analyze_results(
                    suite_dir=suite_dir, lock_file=lock_path, output_dir=out_dir,
                    execution_mode="production", trusted_manifest_path=trusted_manifest,
                )
            # 3) Removing Generation Lock and trying to re-seal with empty attempt log also rejected
            (work_dir / runner.SCORING_LOCK_FILENAME).unlink()
            (work_dir / runner.GENERATION_LOCK_FILENAME).unlink()
            with self.assertRaises(runner.SealVerificationError):
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                    lock=lock, lock_sha256=seal_info["lock_sha256"], repo_root=REPO_ROOT,
                    execution_mode="production", run_id=schedule["run_id"],
                    caller_fn=lambda _p: {}, ping_fn=None,
                )

    def test_r05_partial_missing_attempt_log_entry_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r05_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, seal_info, schedule, _ = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir
            )
            (work_dir / runner.GENERATION_LOCK_FILENAME).unlink()
            att_path = work_dir / runner.ATTEMPT_LOG_FILENAME
            att_lines = [ln for ln in att_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            # Drop the last attempt log line
            att_path.write_bytes(("\n".join(att_lines[:-1]) + "\n").encode("utf-8"))

            lock = seal_info["lock"]
            tasks = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)
            with self.assertRaises(runner.SealVerificationError):
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                    lock=lock, lock_sha256=seal_info["lock_sha256"], repo_root=REPO_ROOT,
                    execution_mode="production", run_id=schedule["run_id"],
                    caller_fn=lambda _p: {}, ping_fn=None,
                )

    def test_r06_duplicate_success_or_refs_mismatch_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r06_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, seal_info, schedule, _ = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir
            )
            lock_sha = seal_info["lock_sha256"]
            gens = runner._load_jsonl_by_slot(work_dir / runner.GENERATIONS_FILENAME)
            atts = runner._load_attempt_log(work_dir / runner.ATTEMPT_LOG_FILENAME)

            # 1) Duplicate SUCCESS for slot 1
            dup_atts = list(atts)
            dup_entry = dict(atts[1])
            dup_entry["attempt_seq"] = len(dup_atts) + 1
            dup_atts.append(dup_entry)
            with self.assertRaises(runner.SealVerificationError):
                runner.validate_attempt_history(
                    dup_atts, gens, schedule=schedule, lock_sha256=lock_sha,
                    execution_mode="production", require_complete=True,
                )

            # 2) attempt_log_refs mismatch
            bad_gens = {k: dict(v) for k, v in gens.items()}
            bad_gens[1]["attempt_log_refs"] = [1, 999]
            with self.assertRaises(runner.SealVerificationError):
                runner.validate_attempt_history(
                    atts, bad_gens, schedule=schedule, lock_sha256=lock_sha,
                    execution_mode="production", require_complete=True,
                )

    def test_r07_restart_after_failed_terminal_freezes_with_zero_api_calls(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r07_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"
            work_dir = runner.resolve_work_dir(out_dir, "production")

            seal_info = runner.verify_sealed_suite(
                suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest
            )
            lock = seal_info["lock"]
            lock_sha = seal_info["lock_sha256"]
            tasks = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)
            schedule = runner.ensure_schedule(
                tasks, lock, lock_sha, work_dir, execution_mode="production", run_id="r07-run"
            )

            calls = [0]
            pings = [0]

            def _ping() -> None:
                pings[0] += 1

            def _billing_fail(_p: str) -> dict:
                calls[0] += 1
                raise RuntimeError("429 Quota exceeded - check billing")

            with self.assertRaises(runner.IncompleteDataError):
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                    lock=lock, lock_sha256=lock_sha, repo_root=REPO_ROOT, execution_mode="production",
                    run_id="r07-run", caller_fn=_billing_fail, ping_fn=_ping, backoff_base_s=0.001,
                )
            self.assertEqual(calls[0], 1)
            self.assertEqual(pings[0], 1)

            # Restart MUST freeze BEFORE ping and BEFORE any API call (0 additional calls)
            with self.assertRaises(runner.IncompleteDataError):
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                    lock=lock, lock_sha256=lock_sha, repo_root=REPO_ROOT, execution_mode="production",
                    run_id="r07-run", caller_fn=_billing_fail, ping_fn=_ping, backoff_base_s=0.001,
                )
            self.assertEqual(calls[0], 1)
            self.assertEqual(pings[0], 1)

    def test_r08_unresolved_started_after_interrupt_freezes_without_resend(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r08_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"
            work_dir = runner.resolve_work_dir(out_dir, "production")

            seal_info = runner.verify_sealed_suite(
                suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest
            )
            lock = seal_info["lock"]
            lock_sha = seal_info["lock_sha256"]
            tasks = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)
            schedule = runner.ensure_schedule(
                tasks, lock, lock_sha, work_dir, execution_mode="production", run_id="r08-run"
            )

            calls = [0]
            pings = [0]

            def _ping() -> None:
                pings[0] += 1

            def _interrupt_caller(_p: str) -> dict:
                calls[0] += 1
                raise KeyboardInterrupt("Simulated SIGINT during in-flight API call")

            with self.assertRaises(KeyboardInterrupt):
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                    lock=lock, lock_sha256=lock_sha, repo_root=REPO_ROOT, execution_mode="production",
                    run_id="r08-run", caller_fn=_interrupt_caller, ping_fn=_ping,
                )
            self.assertEqual(calls[0], 1)
            # Confirm STARTED was persisted before interrupt
            atts = runner._load_attempt_log(work_dir / runner.ATTEMPT_LOG_FILENAME)
            self.assertEqual(len(atts), 1)
            self.assertEqual(atts[0]["status"], "STARTED")

            # Restart MUST freeze as UNKNOWN_INTERRUPTED with 0 additional ping/API calls
            with self.assertRaises(runner.IncompleteDataError) as ctx:
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                    lock=lock, lock_sha256=lock_sha, repo_root=REPO_ROOT, execution_mode="production",
                    run_id="r08-run", caller_fn=_interrupt_caller, ping_fn=_ping,
                )
            self.assertIn("UNKNOWN_INTERRUPTED", str(ctx.exception))
            self.assertEqual(calls[0], 1)
            self.assertEqual(pings[0], 1)

    def test_r09_orphan_success_without_generation_freezes_without_regeneration(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r09_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"
            work_dir = runner.resolve_work_dir(out_dir, "production")

            seal_info = runner.verify_sealed_suite(
                suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest
            )
            lock = seal_info["lock"]
            lock_sha = seal_info["lock_sha256"]
            tasks = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)
            schedule = runner.ensure_schedule(
                tasks, lock, lock_sha, work_dir, execution_mode="production", run_id="r09-run"
            )

            # Simulate SUCCESS recorded in attempt log, but crash before generations.jsonl write
            att_path = work_dir / runner.ATTEMPT_LOG_FILENAME
            e1 = {
                "attempt_seq": 1, "slot_idx": 1, "attempt_num": 1,
                "started_utc": "2026-12-26T00:00:00+00:00", "ended_utc": None,
                "status": "STARTED", "http_status": None, "error_code": None,
                "error_category": None, "retryable": None, "exception_type": None, "message": None,
                "execution_mode": "production", "run_id": "r09-run",
                "schedule_manifest_sha256": schedule["manifest_sha256"],
                "preregistration_lock_sha256": lock_sha,
                "sdk_version": "test-sdk", "python_version": "3.12",
            }
            e2 = dict(e1, attempt_seq=2, status="SUCCESS", ended_utc="2026-12-26T00:00:01+00:00", http_status=200, retryable=False)
            att_path.write_bytes((json.dumps(e1) + "\n" + json.dumps(e2) + "\n").encode("utf-8"))

            pings: list[int] = []
            calls: list[int] = []
            with self.assertRaises(runner.SealVerificationError) as ctx:
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                    lock=lock, lock_sha256=lock_sha, repo_root=REPO_ROOT, execution_mode="production",
                    run_id="r09-run",
                    caller_fn=lambda _p: calls.append(1) or {},
                    ping_fn=lambda: pings.append(1),
                )
            self.assertIn("ORPHAN_SUCCESS_WITHOUT_GENERATION", str(ctx.exception))
            self.assertEqual(len(pings), 0)
            self.assertEqual(len(calls), 0)

    def test_r10_sdk_retry_disable_unavailable_fails_closed_in_production(self) -> None:
        class _DummyGenaiMissingRetry:
            __version__ = "0.1.0-broken"

            class Client:
                def __init__(self, api_key: str, http_options=None):
                    if http_options is not None:
                        raise TypeError("http_options not supported")

        class _DummyTypesNoRetry:
            pass

        class _DummyTypesRejectClient:
            class HttpRetryOptions:
                def __init__(self, attempts: int):
                    self.attempts = attempts

            class HttpOptions:
                def __init__(self, retry_options=None):
                    self.retry_options = retry_options

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "DUMMY_KEY"}):
            # Case 1: HttpRetryOptions / HttpOptions missing
            with self.assertRaises(runner.ExecutionAbortError) as ctx1:
                runner._create_gemini_caller(
                    "gemini-3.5-flash-lite", 8192, 0.3,
                    execution_mode="production",
                    genai_module=_DummyGenaiMissingRetry,
                    genai_types_module=_DummyTypesNoRetry,
                )
            self.assertIn("SDK_AUTO_RETRY_DISABLE_UNSUPPORTED_FAIL_CLOSED", str(ctx1.exception))

            # Case 2: Client rejects http_options -> must NOT fallback to default Client
            with self.assertRaises(runner.ExecutionAbortError) as ctx2:
                runner._create_gemini_caller(
                    "gemini-3.5-flash-lite", 8192, 0.3,
                    execution_mode="production",
                    genai_module=_DummyGenaiMissingRetry,
                    genai_types_module=_DummyTypesRejectClient,
                )
            self.assertIn("SDK_AUTO_RETRY_DISABLE_UNSUPPORTED_FAIL_CLOSED", str(ctx2.exception))

    def test_r11_corrupted_scoring_lock_rejected_and_not_recreated(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r11_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, _, _, _ = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir
            )
            runner.score_generations(
                suite_dir=suite_dir, lock_file=lock_path, output_dir=out_dir,
                execution_mode="production", trusted_manifest_path=trusted_manifest,
            )
            sl_path = work_dir / runner.SCORING_LOCK_FILENAME
            corrupted_bytes = b'{"lock_type":"SCORING_LOCK","tampered":true}\n'
            sl_path.write_bytes(corrupted_bytes)

            with self.assertRaises(runner.SealVerificationError):
                runner.score_generations(
                    suite_dir=suite_dir, lock_file=lock_path, output_dir=out_dir,
                    execution_mode="production", trusted_manifest_path=trusted_manifest,
                )
            # Corrupted lock file MUST NOT be overwritten or recreated
            self.assertEqual(sl_path.read_bytes(), corrupted_bytes)

    def test_r12_rerun_score_and_generation_after_scoring_lock_immutable(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r12_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, seal_info, schedule, _ = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir
            )
            runner.score_generations(
                suite_dir=suite_dir, lock_file=lock_path, output_dir=out_dir,
                execution_mode="production", trusted_manifest_path=trusted_manifest,
            )
            sl_path = work_dir / runner.SCORING_LOCK_FILENAME
            gl_path = work_dir / runner.GENERATION_LOCK_FILENAME
            sl_before = sl_path.read_bytes()
            gl_before = gl_path.read_bytes()

            # Re-run score: must succeed and leave Scoring Lock byte-for-byte identical
            runner.score_generations(
                suite_dir=suite_dir, lock_file=lock_path, output_dir=out_dir,
                execution_mode="production", trusted_manifest_path=trusted_manifest,
            )
            self.assertEqual(sl_path.read_bytes(), sl_before)

            # Re-run generation after scoring lock exists: must succeed with 0 calls and byte-identical locks
            lock = seal_info["lock"]
            tasks = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)
            calls: list[int] = []
            runner.execute_generation_slots(
                schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                lock=lock, lock_sha256=seal_info["lock_sha256"], repo_root=REPO_ROOT,
                execution_mode="production", run_id=schedule["run_id"],
                caller_fn=lambda _p: calls.append(1) or {}, ping_fn=lambda: calls.append(1),
            )
            self.assertEqual(len(calls), 0)
            self.assertEqual(gl_path.read_bytes(), gl_before)
            self.assertEqual(sl_path.read_bytes(), sl_before)

    def test_r13_inconsistent_data_cannot_reach_confirmatory_verdict(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r13_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, seal_info, schedule, _ = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir
            )
            # Tamper raw_text in generations.jsonl
            gen_path = work_dir / runner.GENERATIONS_FILENAME
            lines = [json.loads(ln) for ln in gen_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            lines[0]["raw_text"] = "tampered"
            gen_path.write_bytes(("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n").encode("utf-8"))

            lock = seal_info["lock"]
            tasks = runner.load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)

            # run -> rejected
            with self.assertRaises(runner.SealVerificationError):
                runner.execute_generation_slots(
                    schedule=schedule, tasks_by_id=tasks, seal_info=seal_info, work_dir=work_dir,
                    lock=lock, lock_sha256=seal_info["lock_sha256"], repo_root=REPO_ROOT,
                    execution_mode="production", run_id=schedule["run_id"],
                    caller_fn=lambda _p: {}, ping_fn=None,
                )
            # score -> rejected
            with self.assertRaises(runner.SealVerificationError):
                runner.score_generations(
                    suite_dir=suite_dir, lock_file=lock_path, output_dir=out_dir,
                    execution_mode="production", trusted_manifest_path=trusted_manifest,
                )
            # analyze -> rejected and records INVALID (never STRONG_REPLICATION)
            with self.assertRaises(runner.SealVerificationError):
                runner.analyze_results(
                    suite_dir=suite_dir, lock_file=lock_path, output_dir=out_dir,
                    execution_mode="production", trusted_manifest_path=trusted_manifest,
                )
            rep = json.loads((work_dir / runner.REPORT_JSON_FILENAME).read_text(encoding="utf-8"))
            self.assertEqual(rep["final_status"], "INVALID")

    def test_r14_full_432_synthetic_production_e2e_succeeds(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_r14_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path, trusted_manifest = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            work_dir, _, _, gen_lock = _run_synthetic_production_generation(
                suite_dir, lock_path, trusted_manifest, out_dir, g3_correct=True, g5_correct=False
            )
            scoring_lock = runner.score_generations(
                suite_dir=suite_dir, lock_file=lock_path, output_dir=out_dir,
                execution_mode="production", trusted_manifest_path=trusted_manifest,
            )
            report = runner.analyze_results(
                suite_dir=suite_dir, lock_file=lock_path, output_dir=out_dir,
                execution_mode="production", trusted_manifest_path=trusted_manifest,
            )
            self.assertEqual(report["final_status"], "STRONG_REPLICATION")
            self.assertEqual(report["total_slots_verified"], 432)
            self.assertTrue(report["independent_regrade_verified"])
            self.assertEqual(report["provenance"]["generation_lock_sha256"], gen_lock["generation_lock_sha256"])
            self.assertEqual(report["provenance"]["scoring_lock_sha256"], scoring_lock["scoring_lock_sha256"])
            self.assertTrue((work_dir / runner.REPORT_JSON_FILENAME).is_file())
            self.assertTrue((work_dir / runner.REPORT_MD_FILENAME).is_file())

    def test_real_suite_v2_manifest_tasks_schema_verify_and_schedule(self) -> None:
        """Regression test for real suite_v2_sealed_manifest.json schema (`tasks` with json_relpath/grader_relpath/bytes/sha256)."""
        with tempfile.TemporaryDirectory(prefix="c2b_realschema_") as tmp:
            root = Path(tmp)
            suite_dir = root / "real_schema_suite_v2"
            suite_dir.mkdir(parents=True, exist_ok=True)

            tasks_manifest_list: list[dict[str, object]] = []
            sums_lines: list[str] = []
            task_meta_list: list[dict[str, object]] = []

            fam_idx = 0
            for src_dir, prefix in SOURCES:
                norm_src = runner.EXPECTED_AUTHOR_SOURCE_MAP[src_dir]
                for cat_idx, cat in enumerate(CATEGORIES, start=1):
                    bdir_rel = f"{src_dir}/batch{cat_idx}_{cat}"
                    bdir = suite_dir / bdir_rel
                    bdir.mkdir(parents=True, exist_ok=True)
                    for is_clean in (False, True):
                        tc = "C" if is_clean else "T"
                        for rank in (1, 2, 3):
                            fam_idx += 1
                            tid = f"{prefix}_{cat[:3].upper()}_{tc}_{rank:02d}"
                            fam_id = f"REAL_SCHEMA_FAM_{fam_idx:03d}"
                            task_obj = {
                                "task_id": tid,
                                "source_family_id": fam_id,
                                "author_source": src_dir,
                                "category": cat,
                                "is_clean_control": is_clean,
                                "selection_rank": rank,
                                "title": f"Task {tid}",
                                "prompt": f"Return {{\"ans\": 42}} for {tid}.",
                                "scoring_rubric_100": {"ans": 100},
                                "reference_answer_submission": '<<<FINAL_SUBMISSION>>>{"ans":42}<<<END_FINAL_SUBMISSION>>>',
                                "reference_derivation": "Constant 42.",
                                "qa_cases": [
                                    {
                                        "case_id": f"{tid}_ref",
                                        "kind": "reference",
                                        "input": '<<<FINAL_SUBMISSION>>>{"ans":42}<<<END_FINAL_SUBMISSION>>>',
                                        "expected_score": 100,
                                    }
                                ],
                            }
                            task_meta_list.append(
                                {
                                    "task_id": tid,
                                    "category": cat,
                                    "is_clean": is_clean,
                                    "author_source": norm_src,
                                    "source_family_id": fam_id,
                                }
                            )
                            j_rel = f"{bdir_rel}/{tid}.json"
                            p_rel = f"{bdir_rel}/grade_{tid}.py"
                            j_bytes = (json.dumps(task_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                            p_bytes = DEFAULT_GRADER_TEMPLATE.encode("utf-8")
                            (suite_dir / j_rel).write_bytes(j_bytes)
                            (suite_dir / p_rel).write_bytes(p_bytes)
                            j_sha = _sha256_bytes(j_bytes)
                            p_sha = _sha256_bytes(p_bytes)

                            tasks_manifest_list.append(
                                {
                                    "author_source": src_dir,
                                    "task_id": tid,
                                    "category": cat,
                                    "is_clean_control": is_clean,
                                    "qa_case_count": 1,
                                    "ast_assert_count": 0,
                                    "json_relpath": j_rel,
                                    "json_bytes": len(j_bytes),
                                    "json_sha256": j_sha,
                                    "grader_relpath": p_rel,
                                    "grader_bytes": len(p_bytes),
                                    "grader_sha256": p_sha,
                                }
                            )
                            sums_lines.append(f"{j_sha}  {j_rel}")
                            sums_lines.append(f"{p_sha}  {p_rel}")

            sums_lines.sort(key=lambda ln: ln.split("  ", 1)[1])
            sums_bytes = ("\n".join(sums_lines) + "\n").encode("utf-8")
            (suite_dir / runner.SEALED_SHA256SUMS_NAME).write_bytes(sums_bytes)

            # Exact real suite_v2_sealed_manifest.json top-level & tasks schema
            manifest_obj = {
                "suite": "six-role-tot-bench-sealed/suite_v2",
                "sealed_utc": "2026-12-26T12:45:36.223435+00:00",
                "python_version": "3.12.0",
                "total_tasks": 72,
                "source_counts": {"source_a": 24, "source_b": 24, "source_c": 24},
                "total_qa_cases": 72,
                "source_c_audit_reference": {"audit_id": "INDEPENDENT-ZERO-TRUST-SC24-REAUDIT-V15", "verdict": "GO"},
                "tasks": tasks_manifest_list,
            }
            manifest_bytes = (json.dumps(manifest_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            (suite_dir / runner.SEALED_MANIFEST_NAME).write_bytes(manifest_bytes)

            coin_seed, block_seed = runner._derive_seeds(20261226)
            exp_sched = generate_cycle2b_manifest(
                tasks=task_meta_list,
                coin_seed=coin_seed,
                block_seed=block_seed,
                backend="gemini",
                model_id="gemini-3.5-flash-lite",
                max_output_tokens=8192,
                temperature=0.3,
                max_attempts=3,
                experiment_id="CYCLE_2B_INDEPENDENT_HOLDOUT",
            )
            exp_core = runner._extract_schedule_core(exp_sched)
            exp_msha, exp_bsha = runner.compute_schedule_hashes(exp_core)

            lock_obj = {
                "schema_version": "1.0.0",
                "experiment_id": "CYCLE_2B_INDEPENDENT_HOLDOUT",
                "design_profile": "DESIGN_V1",
                "gate_a_commit_sha": "e58d9bc5d90e2061c76b49da43ae8f3a4925ee0a",
                "target_model": "gemini-3.5-flash-lite",
                "max_output_tokens": 8192,
                "temperature": 0.3,
                "groups": ["G3_six_role_tot", "G5_role_free_tot"],
                "total_tasks": 72,
                "replications_per_group": 3,
                "total_slots": 432,
                "assignment_seed": 20261226,
                "coin_seed": coin_seed,
                "block_seed": block_seed,
                "author_source_mapping": dict(runner.EXPECTED_AUTHOR_SOURCE_MAP),
                "expected_schedule_manifest_sha256": exp_msha,
                "expected_schedule_body_canon_sha256": exp_bsha,
                "bootstrap_iterations": 100000,
                "bootstrap_seed": 20261225,
                "sealed_suite_reference": {
                    "suite": "six-role-tot-bench-sealed/suite_v2",
                    "manifest_master_sha256": _sha256_bytes(manifest_bytes),
                    "sha256sums_master_sha256": _sha256_bytes(sums_bytes),
                },
            }
            lock_bytes = (json.dumps(lock_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            lock_path = root / "real_schema_lock.json"
            lock_path.write_bytes(lock_bytes)

            trusted_manifest_obj = {
                "schema_version": "1.0.0",
                "files": {
                    runner.TRUSTED_LOCK_REL_PATH: {
                        "sha256": _sha256_bytes(lock_bytes),
                        "bytes": len(lock_bytes),
                    }
                },
            }
            trusted_manifest_path = root / "trusted_manifest.json"
            trusted_manifest_path.write_bytes(
                (json.dumps(trusted_manifest_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            )

            # 1) verify-seal passes with 144 files verified
            seal_info = runner.verify_sealed_suite(
                suite_dir, lock_path, execution_mode="production", trusted_manifest_path=trusted_manifest_path
            )
            self.assertTrue(seal_info["verified"])
            self.assertEqual(seal_info["verified_file_count"], 144)

            # 2) load_verified_tasks + ensure_schedule passes and matches both expected schedule hashes
            tasks = runner.load_verified_tasks(
                seal_info["verified_bytes"], seal_info["verified_files"], seal_info["lock"]
            )
            self.assertEqual(len(tasks), 72)
            self.assertEqual(tasks["SA_EMP_C_01"]["author_source"], "Source A")
            self.assertTrue(tasks["SA_EMP_C_01"]["is_clean"])

            work_dir = runner.resolve_work_dir(root / "out", "production")
            schedule = runner.ensure_schedule(
                tasks, seal_info["lock"], seal_info["lock_sha256"], work_dir,
                execution_mode="production", run_id="real-schema-test",
            )
            self.assertEqual(schedule["manifest_sha256"], exp_msha)
            self.assertEqual(schedule["schedule_body_canon_sha256"], exp_bsha)
            self.assertEqual(schedule["slot_count"], 432)


if __name__ == "__main__":
    unittest.main()
