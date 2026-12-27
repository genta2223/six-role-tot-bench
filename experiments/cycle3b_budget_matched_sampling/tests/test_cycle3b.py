"""Unit tests for Cycle 3B (120-API Budget-Matched Sampling) preregistration locks and dry-run.

Scientific Guards:
- AST assert == 0 (unittest.TestCase assertions only)
- Zero API calls; synthetic/isolated dry-run directory
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

EXP3B_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = EXP3B_ROOT.parent.parent
SCRIPTS_DIR = EXP3B_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_cycle3b_120 as runner


class TestCycle3BBudgetMatchedSampling(unittest.TestCase):
    def test_verify_lock_and_prompt_parity(self) -> None:
        info = runner.verify_execution_lock()
        self.assertTrue(info["verified"])
        self.assertTrue(info["cot_prompt_byte_identical"])
        self.assertEqual(
            (EXP3B_ROOT / "prompts" / "g3_structured.md").read_bytes(),
            (REPO_ROOT / "prompts" / "g3_six_role_tot.md").read_bytes(),
        )
        arms = info["design_lock"]["arms"]
        self.assertEqual(arms[runner.ARM_COT_HIGH]["prompt_sha256"], arms[runner.ARM_COT_LOW]["prompt_sha256"])

    def test_schedule_120_slots_exact_balance(self) -> None:
        info = runner.verify_execution_lock()
        self.assertEqual(
            info["arm_counts"],
            {runner.ARM_G3: 24, runner.ARM_COT_HIGH: 24, runner.ARM_COT_LOW: 72},
        )
        slots = info["schedule"]["slots"]
        self.assertEqual(len(slots), 120)
        self.assertEqual(sorted(int(s["slot_idx"]) for s in slots), list(range(120)))

    def test_stage_a_zero_label_leakage(self) -> None:
        stage_a_file = SCRIPTS_DIR / "stage_a_cycle3b.py"
        tree = ast.parse(stage_a_file.read_text(encoding="utf-8"), filename=str(stage_a_file))
        forbidden = ("cycle3b_scores", "score_int", "grade_", "grader", "suite_v2", "scoring_lock")
        for node in ast.walk(tree):
            self.assertNotIsInstance(node, ast.Assert)
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                low = node.value.lower()
                for bad in forbidden:
                    self.assertNotIn(bad, low)
            elif isinstance(node, ast.Name):
                low = node.id.lower()
                for bad in forbidden:
                    self.assertNotIn(bad, low)

    def test_dry_run_120_slots_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory(prefix="c3b_dry_") as tmp:
            out_dir = Path(tmp) / "runs"
            cmd = [
                sys.executable,
                str(SCRIPTS_DIR / "run_cycle3b_120.py"),
                "--mode", "dry-run",
                "--output-dir", str(out_dir),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, msg=res.stderr or res.stdout)
            payload = json.loads(res.stdout)
            self.assertEqual(payload["mode"], "dry-run")
            self.assertEqual(payload["api_error_count"], 0)

            dry_dir = out_dir / "dry_run"
            self.assertTrue((dry_dir / runner.GENERATION_LOCK_FILENAME).is_file())
            self.assertTrue((dry_dir / runner.STAGE_A_FILENAME).is_file())
            self.assertTrue((dry_dir / runner.SCORING_LOCK_FILENAME).is_file())
            self.assertTrue((dry_dir / runner.REPORT_JSON_FILENAME).is_file())
            self.assertTrue((dry_dir / runner.REPORT_MD_FILENAME).is_file())
            self.assertFalse((out_dir / "production").exists())

            gen_lines = [ln for ln in (dry_dir / runner.GENERATIONS_FILENAME).read_text(encoding="utf-8").splitlines() if ln.strip()]
            score_lines = [ln for ln in (dry_dir / runner.SCORES_FILENAME).read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(gen_lines), 120)
            self.assertEqual(len(score_lines), 120)

    def test_ast_assert_zero_all_cycle3b_scripts(self) -> None:
        py_files = sorted(EXP3B_ROOT.rglob("*.py"))
        self.assertGreaterEqual(len(py_files), 4)
        for p in py_files:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
            asserts = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
            self.assertEqual(len(asserts), 0, msg=f"Found AST assert in {p}")


if __name__ == "__main__":
    unittest.main()
