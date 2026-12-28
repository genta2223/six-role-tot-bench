"""Unit tests for FRONTIER_MATH_48 Gate B calibration runner & extractor (AST assert == 0)."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FM48_ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = FM48_ROOT / "runner" / "run_fm48_calibration.py"
EXTRACTOR_PATH = FM48_ROOT / "runner" / "fm48_extractor.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to load {name} from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_mock_calibration_tasks(tasks_dir: Path, count: int = 24) -> None:
    tasks_dir.mkdir(parents=True, exist_ok=True)
    domains = ["F1", "F2", "F3", "F4"]
    structs = ["B", "D"]
    levels = ["L2", "L3", "L4"]
    sources = ["SourceA", "SourceB", "SourceC"]
    idx = 0
    for d in domains:
        for s in structs:
            for lv in levels:
                if idx >= count:
                    return
                idx += 1
                tid = f"FM48_CAL_{d}_{s}_{idx:02d}"
                doc = {
                    "task_id": tid,
                    "split": "calibration",
                    "domain": d,
                    "search_structure": s,
                    "trap_type": "Trap" if (idx % 2 == 1) else "Clean",
                    "difficulty_level": lv,
                    "source_id": sources[idx % 3],
                    "statement": f"Mock calibration problem {tid} ({d}/{s}/{lv}): prove the exact invariant.",
                }
                (tasks_dir / f"{tid}.json").write_bytes(
                    (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                )


class TestFM48GateBRunner(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = _load_module("run_fm48_calibration", RUNNER_PATH)
        cls.extractor = _load_module("fm48_extractor", EXTRACTOR_PATH)

    def test_extractor_tag_and_fallback_verbatim(self) -> None:
        tagged = (
            "Preamble thought\n"
            "<<<FINAL_SUBMISSION>>>\n"
            "### 最終解答\nAnswer = 42\n"
            "<<<END_FINAL_SUBMISSION>>>\n"
        )
        res = self.extractor.extract_final_submission(tagged)
        self.assertTrue(res["tag_ok"])
        self.assertEqual(res["extraction_status"], "TAG_EXTRACTED")
        self.assertEqual(res["extracted_text"], "### 最終解答\nAnswer = 42")

        untagged = "No tags at all!\n  Keep whitespace & symbols $x^2 + y^2 = 1$ verbatim.\n"
        fb = self.extractor.extract_final_submission(untagged)
        self.assertFalse(fb["tag_ok"])
        self.assertEqual(fb["extraction_status"], "FALLBACK_FULL")
        self.assertEqual(fb["extracted_text"], untagged)

    def test_arm_hard_guard_and_split_guard(self) -> None:
        with self.assertRaises(ValueError):
            self.runner._enforce_gate_b_arm("G3_SIX_ROLE_TOT")
        with self.assertRaises(ValueError):
            self.runner._enforce_gate_b_arm("G5_ROLE_FREE_MATCHED")

        with tempfile.TemporaryDirectory() as tmpdir:
            tdir = Path(tmpdir) / "tasks"
            odir = Path(tmpdir) / "out"
            _write_mock_calibration_tasks(tdir, count=4)
            # CLI rejects G3
            proc = subprocess.run(
                [
                    sys.executable,
                    str(RUNNER_PATH),
                    "--mode",
                    "dry-run",
                    "--tasks-dir",
                    str(tdir),
                    "--output-dir",
                    str(odir),
                    "--arm",
                    "G3_SIX_ROLE_TOT",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("GATE_B_ARM_FORBIDDEN", proc.stderr)

            # Reject primary task inside calibration tasks dir
            bad_task = json.loads((tdir / "FM48_CAL_F1_B_01.json").read_text(encoding="utf-8"))
            bad_task["split"] = "primary"
            (tdir / "FM48_CAL_F1_B_01.json").write_bytes(json.dumps(bad_task).encode("utf-8"))
            with self.assertRaises(ValueError):
                self.runner._load_calibration_tasks(tdir)

    def test_dry_run_24_and_resume_skips_completed_retries_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tdir = Path(tmpdir) / "tasks"
            odir = Path(tmpdir) / "out"
            _write_mock_calibration_tasks(tdir, count=24)

            proc = subprocess.run(
                [
                    sys.executable,
                    str(RUNNER_PATH),
                    "--mode",
                    "dry-run",
                    "--tasks-dir",
                    str(tdir),
                    "--output-dir",
                    str(odir),
                    "--seed",
                    "20261228",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr + "\n" + proc.stdout)
            cal_path = odir / "calibration_24.jsonl"
            self.assertTrue(cal_path.exists())
            recs = [json.loads(ln) for ln in cal_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(recs), 24)
            self.assertEqual([r["slot_idx"] for r in recs], list(range(24)))
            self.assertTrue(all(r["arm_id"] == "G0_LONG_COT" for r in recs))
            self.assertTrue(all(r["extraction_status"] == "TAG_EXTRACTED" for r in recs))

            # Now test --resume: seed checkpoint with 6 completed + 2 API_ERROR slots
            rdir = Path(tmpdir) / "out_resume"
            rdir.mkdir(parents=True, exist_ok=True)
            ckpt = rdir / "calibration_checkpoint.jsonl"
            seed_rows = []
            for idx in range(8):
                base = dict(recs[idx])
                if idx < 6:
                    base["response_text"] = f"<<<FINAL_SUBMISSION>>>\nCACHED_SLOT_{idx}\n<<<END_FINAL_SUBMISSION>>>"
                    base["response_sha256"] = hashlib.sha256(base["response_text"].encode("utf-8")).hexdigest()
                    base["finish_reason"] = "STOP"
                    base["error"] = None
                else:
                    base["response_text"] = ""
                    base["finish_reason"] = "API_ERROR"
                    base["error"] = "TimeoutError: simulated"
                seed_rows.append(json.dumps(base, ensure_ascii=False))
            ckpt.write_bytes(("\n".join(seed_rows) + "\n").encode("utf-8"))

            proc2 = subprocess.run(
                [
                    sys.executable,
                    str(RUNNER_PATH),
                    "--mode",
                    "dry-run",
                    "--tasks-dir",
                    str(tdir),
                    "--output-dir",
                    str(rdir),
                    "--seed",
                    "20261228",
                    "--resume",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc2.returncode, 0, msg=proc2.stderr + "\n" + proc2.stdout)
            self.assertEqual(proc2.stderr.count("SKIP (resumed)"), 6)
            self.assertEqual(proc2.stderr.count("] START "), 18)

            resumed_recs = [
                json.loads(ln)
                for ln in (rdir / "calibration_24.jsonl").read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            self.assertEqual(len(resumed_recs), 24)
            for idx in range(6):
                self.assertIn(f"CACHED_SLOT_{idx}", resumed_recs[idx]["response_text"])
                self.assertEqual(resumed_recs[idx]["finish_reason"], "STOP")
            for idx in (6, 7):
                self.assertIsNone(resumed_recs[idx]["error"])
                self.assertEqual(resumed_recs[idx]["finish_reason"], "DRY_RUN")

            lock = json.loads((rdir / "calibration_lock.json").read_text(encoding="utf-8"))
            self.assertEqual(lock["resumed_slots_count"], 6)
            self.assertEqual(lock["api_error_count"], 0)

    def test_decide_all_10_boundary_points_and_cli(self) -> None:
        expected_boundaries = [
            (24.9, "STOP_AND_REDESIGN", False, True, None),
            (25.0, "EASE_AND_RECALIBRATE", True, False, 48),
            (39.9, "EASE_AND_RECALIBRATE", True, False, 48),
            (40.0, "INCREASE_L2_L3_SHARE", False, False, 48),
            (54.9, "INCREASE_L2_L3_SHARE", False, False, 48),
            (55.0, "MAINTAIN_DISTRIBUTION", False, False, 48),
            (75.0, "MAINTAIN_DISTRIBUTION", False, False, 48),
            (75.1, "INCREASE_L3_L4_SHARE", False, False, 48),
            (85.0, "INCREASE_L3_L4_SHARE", False, False, 48),
            (85.1, "HARDEN_AND_RECALIBRATE", True, False, 48),
        ]
        for score, exp_action, exp_recal, exp_halt, exp_alloc_sum in expected_boundaries:
            dec = self.runner.classify_calibration_mean(score)
            self.assertEqual(dec["action"], exp_action, f"Mismatch at boundary {score}")
            self.assertEqual(dec["recalibration_required"], exp_recal, f"Recal mismatch at {score}")
            self.assertEqual(dec["halt_experiment"], exp_halt, f"Halt mismatch at {score}")
            alloc = dec["recommended_primary_48_difficulty_allocation"]
            if exp_alloc_sum is None:
                self.assertIsNone(alloc)
            else:
                self.assertEqual(sum(alloc.values()), exp_alloc_sum)

        # CLI --mode decide end-to-end check
        with tempfile.TemporaryDirectory() as tmpdir:
            s_path = Path(tmpdir) / "scores.jsonl"
            o_path = Path(tmpdir) / "decision.json"
            rows = [
                {"task_id": "FM48_CAL_F1_B_01", "domain": "F1", "search_structure": "B", "difficulty_level": "L2", "S_full": 60, "S_obj": 55, "finish_reason": "STOP", "upper_cap_ratio": 0.40},
                {"task_id": "FM48_CAL_F2_D_02", "domain": "F2", "search_structure": "D", "difficulty_level": "L3", "S_full": 64, "S_obj": 60, "finish_reason": "STOP", "upper_cap_ratio": 0.50},
            ]
            s_path.write_bytes(("\n".join(json.dumps(r) for r in rows) + "\n").encode("utf-8"))
            proc = subprocess.run(
                [sys.executable, str(RUNNER_PATH), "--mode", "decide", "--scores-jsonl", str(s_path), "--output-json", str(o_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            rep = json.loads(o_path.read_text(encoding="utf-8"))
            self.assertAlmostEqual(rep["mean_S_full"], 62.0, places=4)
            self.assertEqual(rep["decision"]["action"], "MAINTAIN_DISTRIBUTION")
            self.assertIn("F1", rep["diagnostics"]["by_domain"])
            self.assertIn("B", rep["diagnostics"]["by_search_structure"])

    def test_upper_cap_ratio_thinking_only_out_none_and_decide_count(self) -> None:
        self.assertEqual(self.runner.compute_upper_cap_ratio(None, 65536, 65536), 1.0)
        self.assertEqual(self.runner.compute_upper_cap_ratio(3902, 61634, 65536), 1.0)
        self.assertEqual(self.runner.compute_upper_cap_ratio(12604, 50900, 65536), 0.968994)
        self.assertIsNone(self.runner.compute_upper_cap_ratio(None, None, 65536))
        self.assertIsNone(self.runner.compute_upper_cap_ratio(100, 100, 0))

        with tempfile.TemporaryDirectory() as tmpdir:
            s_path = Path(tmpdir) / "scores_trunc.jsonl"
            o_path = Path(tmpdir) / "decision_trunc.json"
            rows = [
                {
                    "task_id": "FM48_CAL_F2_D_02",
                    "domain": "F2",
                    "search_structure": "D",
                    "S_full": 0,
                    "S_obj": 0,
                    "finish_reason": "FinishReason.MAX_TOKENS",
                    "out_tokens": None,
                    "thinking_tokens": 65536,
                    "generation_cap": 65536,
                    "upper_cap_ratio": None,
                },
                {
                    "task_id": "FM48_CAL_F4_B_03",
                    "domain": "F4",
                    "search_structure": "B",
                    "S_full": 70,
                    "S_obj": 83,
                    "finish_reason": "FinishReason.MAX_TOKENS",
                    "out_tokens": 3902,
                    "thinking_tokens": 61634,
                    "generation_cap": 65536,
                    "upper_cap_ratio": 1.0,
                },
                {
                    "task_id": "FM48_CAL_F1_B_01",
                    "domain": "F1",
                    "search_structure": "B",
                    "S_full": 100,
                    "S_obj": 100,
                    "finish_reason": "FinishReason.STOP",
                    "out_tokens": 10000,
                    "thinking_tokens": 20000,
                    "generation_cap": 65536,
                    "upper_cap_ratio": 0.457764,
                },
            ]
            s_path.write_bytes(("\n".join(json.dumps(r) for r in rows) + "\n").encode("utf-8"))
            proc = subprocess.run(
                [sys.executable, str(RUNNER_PATH), "--mode", "decide", "--scores-jsonl", str(s_path), "--output-json", str(o_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            rep = json.loads(o_path.read_text(encoding="utf-8"))
            self.assertEqual(rep["diagnostics"]["direct_truncation_count"], 2)
            self.assertEqual(rep["diagnostics"]["over_95pct_cap_count"], 2)

    def test_ast_assert_zero_and_lf_in_gate_b_files(self) -> None:
        for p in (RUNNER_PATH, EXTRACTOR_PATH, Path(__file__).resolve()):
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {p}")
            tree = ast.parse(raw.decode("utf-8"), filename=str(p))
            asserts = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
            self.assertEqual(len(asserts), 0, f"Found ast.Assert in {p}")


if __name__ == "__main__":
    unittest.main()
