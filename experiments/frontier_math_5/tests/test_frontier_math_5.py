"""Unit tests for FRONTIER_MATH_5 blind evaluation harness (AST assert == 0)."""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FM5_ROOT = Path(__file__).resolve().parents[1]
PUBLIC_PATH = FM5_ROOT / "tasks" / "frontier_math_5_public.json"
RUBRIC_PATH = FM5_ROOT / "tasks" / "frontier_math_5_rubric_sealed.json"
TEMPLATES_PATH = FM5_ROOT / "prompts" / "arm_templates.json"
RUNNER_PATH = FM5_ROOT / "scripts" / "run_frontier_math_5.py"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestFrontierMath5(unittest.TestCase):
    def test_public_tasks_spoiler_free(self) -> None:
        doc = json.loads(PUBLIC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["suite_id"], "FRONTIER_MATH_5")
        self.assertIn("common_instructions", doc)
        problems = doc["problems"]
        self.assertEqual(len(problems), 5)
        expected_ids = ["FM5_P1", "FM5_P2", "FM5_P3", "FM5_P4", "FM5_P5"]
        self.assertEqual([p["problem_id"] for p in problems], expected_ids)

        forbidden_keys = {
            "title",
            "source",
            "field",
            "classification",
            "is_clean_control",
            "trap",
            "answer",
            "solution",
            "rubric",
            "rubric_100",
            "key_solution_points",
        }
        raw_lower = PUBLIC_PATH.read_text(encoding="utf-8").lower()
        for tok in ("chatgpt", "gemini", "rubric", "trap", "clean", "解答要点"):
            self.assertNotIn(tok, raw_lower)
        for prob in problems:
            self.assertEqual(set(prob.keys()), {"problem_id", "statement"})
            self.assertTrue(set(prob.keys()).isdisjoint(forbidden_keys))
            self.assertGreater(len(prob["statement"]), 100)

    def test_sealed_rubric_structure_and_100_points(self) -> None:
        doc = json.loads(RUBRIC_PATH.read_text(encoding="utf-8"))
        problems = doc["problems"]
        self.assertEqual(len(problems), 5)
        sources = [p["source"] for p in problems]
        self.assertEqual(sources.count("ChatGPT"), 3)
        self.assertEqual(sources.count("Gemini"), 2)
        for prob in problems:
            self.assertEqual(sum(prob["rubric_100"].values()), 100)

    def test_runner_never_references_sealed_rubric_and_sets_retry_1(self) -> None:
        src = RUNNER_PATH.read_text(encoding="utf-8")
        self.assertNotIn("rubric_sealed", src)
        self.assertNotIn("frontier_math_5_rubric_sealed", src)
        self.assertIn("HttpRetryOptions", src)
        self.assertIn("attempts=1", src)

    def test_dry_run_end_to_end_and_blind_pack_zero_leak(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cmd = [
                sys.executable,
                str(RUNNER_PATH),
                "--mode",
                "dry-run",
                "--model",
                "gemini-3.5-flash-lite",
                "--output-dir",
                tmpdir,
                "--max-output-tokens",
                "12288",
                "--temperature",
                "0.3",
                "--seed",
                "20261227",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr + "\n" + proc.stdout)

            run_dir = Path(tmpdir) / "gemini-3.5-flash-lite"
            gen_path = run_dir / "generations_10.jsonl"
            lock_path = run_dir / "run_lock.json"
            blind_md_path = run_dir / "blind_review_pack.md"
            blind_key_path = run_dir / "blind_key.json"

            for p in (gen_path, lock_path, blind_md_path, blind_key_path):
                self.assertTrue(p.exists(), f"Missing artifact: {p}")

            lines = [ln for ln in gen_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 10)
            records = [json.loads(ln) for ln in lines]
            pairs = {(r["problem_id"], r["arm_id"]) for r in records}
            self.assertEqual(len(pairs), 10)
            self.assertEqual([r["slot_idx"] for r in records], list(range(10)))

            lock = json.loads(lock_path.read_text(encoding="utf-8"))
            self.assertEqual(lock["total_slots"], 10)
            self.assertEqual(lock["http_retry_attempts"], 1)
            self.assertEqual(lock["effective_max_tokens"], 12288)
            self.assertEqual(lock["output_hashes"]["generations_10.jsonl"], _sha256_file(gen_path))
            self.assertEqual(lock["output_hashes"]["blind_review_pack.md"], _sha256_file(blind_md_path))
            self.assertEqual(lock["output_hashes"]["blind_key.json"], _sha256_file(blind_key_path))

            blind_md = blind_md_path.read_text(encoding="utf-8")
            for leak_tok in ("G0_LONG_COT", "G3_SIX_ROLE_TOT", "gemini-3.5-flash-lite", "arm_templates"):
                self.assertNotIn(leak_tok, blind_md)
            for pid in ("FM5_P1", "FM5_P2", "FM5_P3", "FM5_P4", "FM5_P5"):
                self.assertIn(f"### {pid} — Response A", blind_md)
                self.assertIn(f"### {pid} — Response B", blind_md)

            blind_key = json.loads(blind_key_path.read_text(encoding="utf-8"))
            self.assertEqual(set(blind_key["mapping"].keys()), {"FM5_P1", "FM5_P2", "FM5_P3", "FM5_P4", "FM5_P5"})
            for pid, entry in blind_key["mapping"].items():
                arms = {entry["Response A"]["arm_id"], entry["Response B"]["arm_id"]}
                self.assertEqual(arms, {"G0_LONG_COT", "G3_SIX_ROLE_TOT"}, f"Invalid bijection for {pid}")

    def test_ast_assert_zero_and_lf_unified(self) -> None:
        py_files = sorted(FM5_ROOT.rglob("*.py"))
        self.assertGreaterEqual(len(py_files), 2)
        for p in py_files:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
            asserts = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
            self.assertEqual(len(asserts), 0, f"Found ast.Assert in {p}")
        for p in FM5_ROOT.rglob("*"):
            if p.is_file() and p.suffix in {".py", ".json", ".md"}:
                self.assertNotIn(b"\r\n", p.read_bytes(), f"CRLF found in {p}")


if __name__ == "__main__":
    unittest.main()
