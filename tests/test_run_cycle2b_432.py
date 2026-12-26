"""Unit tests for colab/run_cycle2b_432.py using synthetic 72-task sealed suites.

Scientific Guards:
- AST assert == 0 (uses unittest.TestCase assertions only)
- Synthetic data only; zero access to real sealed folders; zero API calls
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from colab import run_cycle2b_432 as runner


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


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _build_synthetic_sealed_suite(root: Path) -> tuple[Path, Path]:
    """Create a synthetic 72-task (144-file) sealed suite + matching lock file in root."""
    suite_dir = root / "synthetic_suite_v2"
    suite_dir.mkdir(parents=True, exist_ok=True)

    grader_template = (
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

    files_map: dict[str, dict[str, object]] = {}
    sums_lines: list[str] = []

    fam_idx = 0
    for src_dir, prefix in SOURCES:
        for cat_idx, cat in enumerate(CATEGORIES, start=1):
            bdir_rel = f"{src_dir}/batch{cat_idx}_{cat}"
            bdir = suite_dir / bdir_rel
            bdir.mkdir(parents=True, exist_ok=True)
            for is_clean in (False, True):
                tc = "C" if is_clean else "T"
                for rank in (1, 2, 3):
                    fam_idx += 1
                    tid = f"{prefix}_{cat[:3].upper()}_{tc}_{rank:02d}"
                    task_obj = {
                        "task_id": tid,
                        "source_family_id": f"SYN_FAM_{fam_idx:03d}",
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
                    j_rel = f"{bdir_rel}/{tid}.json"
                    p_rel = f"{bdir_rel}/grade_{tid}.py"
                    j_bytes = (json.dumps(task_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                    p_bytes = grader_template.encode("utf-8")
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
        "sealed_suite_reference": {
            "suite": "synthetic_suite_v2",
            "manifest_master_sha256": _sha256_bytes(manifest_bytes),
            "sha256sums_master_sha256": _sha256_bytes(sums_bytes),
        },
    }
    lock_path = root / "synthetic_lock.json"
    lock_path.write_bytes((json.dumps(lock_obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return suite_dir, lock_path


class TestRunCycle2B432(unittest.TestCase):
    def test_preregistration_lock_file_valid(self) -> None:
        lock_path = REPO_ROOT / "manifests" / "cycle2b_preregistration_lock.json"
        lock = runner.load_lock_file(lock_path)
        self.assertEqual(lock["experiment_id"], "CYCLE_2B_INDEPENDENT_HOLDOUT")
        self.assertEqual(lock["design_profile"], "DESIGN_V1")
        self.assertEqual(lock["total_tasks"], 72)
        self.assertEqual(lock["total_slots"], 432)
        self.assertEqual(lock["assignment_seed"], 20261226)
        self.assertEqual(lock["sealed_suite_reference"]["source_c_audit_verdict"], "GO")

    def test_dry_run_end_to_end_and_resume(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_dry_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path = _build_synthetic_sealed_suite(root)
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
            self.assertTrue(payload["independent_regrade_verified"])

            # Verify output artifacts exist and have expected structure
            schedule_path = out_dir / runner.SCHEDULE_FILENAME
            results_path = out_dir / runner.RESULTS_FILENAME
            report_json = out_dir / runner.REPORT_JSON_FILENAME
            report_md = out_dir / runner.REPORT_MD_FILENAME
            self.assertTrue(schedule_path.is_file())
            self.assertTrue(results_path.is_file())
            self.assertTrue(report_json.is_file())
            self.assertTrue(report_md.is_file())

            lines = [ln for ln in results_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 432)
            first_rec = json.loads(lines[0])
            self.assertIsNone(first_rec["thinking_tokens"])

            # Re-run dry-run to confirm resume skips all 432 completed slots without duplicating rows
            res2 = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(res2.returncode, 0, msg=res2.stderr or res2.stdout)
            lines2 = [ln for ln in results_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines2), 432)

    def test_seal_tamper_rejected_with_nonzero_exit(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_tamper_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            # Tamper 1 byte in a sealed grader file
            target_grader = suite_dir / "source_a" / "batch1_empirical_anatomy" / "grade_SA_EMP_T_01.py"
            target_grader.write_text(target_grader.read_text(encoding="utf-8") + "# tampered\n", encoding="utf-8")

            cmd = [
                sys.executable,
                str(REPO_ROOT / "colab" / "run_cycle2b_432.py"),
                "--suite-dir", str(suite_dir),
                "--lock-file", str(lock_path),
                "--output-dir", str(out_dir),
                "--mode", "verify-seal",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("SEALED_FILE_HASH_MISMATCH", res.stderr + res.stdout)

    def test_api_failure_aborts_without_zero_score_pollution(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c2b_abort_") as tmp:
            root = Path(tmp)
            suite_dir, lock_path = _build_synthetic_sealed_suite(root)
            out_dir = root / "out"

            seal_info = runner.verify_sealed_suite(suite_dir, lock_path)
            tasks_by_id = runner.load_verified_tasks(suite_dir, seal_info["verified_files"])
            lock = seal_info["lock"]
            schedule = runner.ensure_schedule(tasks_by_id, lock, out_dir)

            call_count = [0]

            def _failing_caller(_prompt: str) -> dict:
                call_count[0] += 1
                if call_count[0] == 1:
                    return {
                        "raw_text": '<<<FINAL_SUBMISSION>>>{"ans":42}<<<END_FINAL_SUBMISSION>>>',
                        "finish_reason": "STOP",
                        "in_tokens": 100,
                        "out_tokens": 50,
                        "thinking_tokens": None,
                        "latency_s": 0.001,
                    }
                raise RuntimeError("503 Service Unavailable")

            with self.assertRaises(runner.ExecutionAbortError):
                runner.execute_slots(
                    schedule=schedule,
                    tasks_by_id=tasks_by_id,
                    output_dir=out_dir,
                    lock=lock,
                    repo_root=REPO_ROOT,
                    caller_fn=_failing_caller,
                    ping_fn=None,
                    max_retries=2,
                    backoff_base_s=0.001,
                )

            # Slot 1 was flushed; slot 2 failed and MUST NOT have been written as 0-score pollution
            results_path = out_dir / runner.RESULTS_FILENAME
            lines = [ln for ln in results_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["slot_idx"], 1)


if __name__ == "__main__":
    unittest.main()
