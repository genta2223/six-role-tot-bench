"""Unit tests for FRONTIER_MATH_5 blind evaluation harness (AST assert == 0)."""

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

FM5_ROOT = Path(__file__).resolve().parents[1]
PUBLIC_PATH = FM5_ROOT / "tasks" / "frontier_math_5_public.json"
RUBRIC_PATH = FM5_ROOT / "tasks" / "frontier_math_5_rubric_sealed.json"
TEMPLATES_PATH = FM5_ROOT / "prompts" / "arm_templates.json"
RUNNER_PATH = FM5_ROOT / "scripts" / "run_frontier_math_5.py"

EXPECTED_CHATGPT_FOOTER = (
    "【出力形式】内容の省略や短縮はせず、詳細な査読・検算・根拠をすべて含めたうえで、"
    "回答全文をそのまま単一のコードブロック（```markdown ... ```）内の生Markdownテキストとしてチャット本文に直接出力してください"
    "（ファイル生成・Canvas出力は不要。コードブロック外への出力はしないこと）。"
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_runner_module():
    spec = importlib.util.spec_from_file_location("run_frontier_math_5", str(RUNNER_PATH))
    if spec is None or spec.loader is None:
        raise RuntimeError("Failed to load run_frontier_math_5 module spec.")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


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

    def test_run_and_dry_run_never_touch_sealed_rubric_and_retry_1(self) -> None:
        src = RUNNER_PATH.read_text(encoding="utf-8")
        self.assertIn("HttpRetryOptions", src)
        self.assertIn("attempts=1", src)

        tree = ast.parse(src, filename=str(RUNNER_PATH))
        funcs = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        self.assertIn("run_benchmark", funcs)
        self.assertIn("run_list_models", funcs)
        self.assertIn("run_export_review", funcs)

        # Verify run_benchmark and run_list_models never call _load_sealed_rubric_for_review or reference rubric_sealed
        for fname in ("run_benchmark", "run_list_models", "_build_blind_artifacts"):
            fnode = funcs[fname]
            for sub in ast.walk(fnode):
                if isinstance(sub, ast.Name):
                    self.assertNotEqual(sub.id, "_load_sealed_rubric_for_review")
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    self.assertNotIn("rubric_sealed", sub.value)

    def test_style_unblinding_strips_turn_and_role_preamble(self) -> None:
        mod = _load_runner_module()
        g3_dummy = (
            "### Turn 1: 独立仮説展開\n"
            "- Expert A: 対称性から考える。\n"
            "- 助手C: 反例をチェック。\n\n"
            "### Turn 2: 厳密検証\n"
            "- Expert B: 境界条件を点検。\n\n"
            "#### 最終解答\n"
            "最小値は 3 である。\n\n"
            "### 完全な証明\n"
            "構成と非存在証明をここに示す。\n"
        )
        cleaned, method = mod.extract_final_section_for_blind(g3_dummy)
        self.assertEqual(method, "extracted_final")
        self.assertIn("最小値は 3 である。", cleaned)
        self.assertIn("構成と非存在証明をここに示す。", cleaned)
        for forbidden in ("Turn 1", "Turn 2", "Expert A", "Expert B", "助手C"):
            self.assertNotIn(forbidden, cleaned)

        no_header_dummy = (
            "### Turn 1: 検討\n"
            "- Expert A: 仮説\n"
            "- 助手C: 点検\n"
            "結論として m = 3 が成り立つ。\n"
        )
        fb_cleaned, fb_method = mod.extract_final_section_for_blind(no_header_dummy)
        self.assertEqual(fb_method, "fallback_cleaned")
        self.assertIn("結論として m = 3 が成り立つ。", fb_cleaned)
        for forbidden in ("Turn 1", "Expert A", "助手C"):
            self.assertNotIn(forbidden, fb_cleaned)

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
            for leak_tok in (
                "G0_LONG_COT",
                "G3_SIX_ROLE_TOT",
                "gemini-3.5-flash-lite",
                "arm_templates",
                "Expert A",
                "Expert B",
                "助手C",
                "Turn 1",
                "Turn 2",
                "思考のプロセス",
                "extracted_final",
                "fallback_cleaned",
            ):
                self.assertNotIn(leak_tok, blind_md)
            for pid in ("FM5_P1", "FM5_P2", "FM5_P3", "FM5_P4", "FM5_P5"):
                self.assertIn(f"### {pid} — Response A", blind_md)
                self.assertIn(f"### {pid} — Response B", blind_md)

            blind_key = json.loads(blind_key_path.read_text(encoding="utf-8"))
            self.assertEqual(set(blind_key["mapping"].keys()), {"FM5_P1", "FM5_P2", "FM5_P3", "FM5_P4", "FM5_P5"})
            for pid, entry in blind_key["mapping"].items():
                arms = {entry["Response A"]["arm_id"], entry["Response B"]["arm_id"]}
                self.assertEqual(arms, {"G0_LONG_COT", "G3_SIX_ROLE_TOT"}, f"Invalid bijection for {pid}")
                self.assertEqual(entry["Response A"]["extraction_method"], "extracted_final")
                self.assertEqual(entry["Response B"]["extraction_method"], "extracted_final")

    def test_export_review_generates_blind_chatgpt_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            dry_cmd = [
                sys.executable,
                str(RUNNER_PATH),
                "--mode",
                "dry-run",
                "--model",
                "gemini-3.5-flash-lite",
                "--output-dir",
                tmpdir,
            ]
            p1 = subprocess.run(dry_cmd, capture_output=True, text=True, check=False)
            self.assertEqual(p1.returncode, 0, msg=p1.stderr)
            run_dir = Path(tmpdir) / "gemini-3.5-flash-lite"

            exp_cmd = [
                sys.executable,
                str(RUNNER_PATH),
                "--mode",
                "export-review",
                "--run-dir",
                str(run_dir),
                "--problem-ids",
                "FM5_P1,FM5_P2",
            ]
            p2 = subprocess.run(exp_cmd, capture_output=True, text=True, check=False)
            self.assertEqual(p2.returncode, 0, msg=p2.stderr + "\n" + p2.stdout)

            summary = json.loads(p2.stdout)
            self.assertEqual(summary["mode"], "export-review")
            self.assertEqual(summary["problem_count"], 2)
            prompt_path = Path(summary["prompt_path"])
            self.assertTrue(prompt_path.exists())

            prompt_md = prompt_path.read_text(encoding="utf-8")
            self.assertIn(EXPECTED_CHATGPT_FOOTER, prompt_md)
            self.assertIn("### FM5_P1 — Response A", prompt_md)
            self.assertIn("### FM5_P2 — Response B", prompt_md)
            self.assertNotIn("### FM5_P3 — Response A", prompt_md)
            self.assertIn("採点ルーブリック（合計 100 点）", prompt_md)

            for leak_tok in (
                "G0_LONG_COT",
                "G3_SIX_ROLE_TOT",
                "gemini-3.5-flash-lite",
                "Expert A",
                "助手C",
                "Turn 1",
                "思考のプロセス",
            ):
                self.assertNotIn(leak_tok, prompt_md)

    def test_resume_skips_completed_and_retries_error_slots(self) -> None:
        mod = _load_runner_module()
        public_doc = json.loads(PUBLIC_PATH.read_text(encoding="utf-8"))
        schedule = mod._build_schedule(list(public_doc["problems"]), seed=20261227)

        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "gemini-3.5-flash-lite"
            run_dir.mkdir(parents=True, exist_ok=True)
            ckpt_path = run_dir / "generations_checkpoint.jsonl"

            # Seed 4 completed slots (0..3) and 1 failed slot (4)
            seed_lines = []
            for idx in range(5):
                slot = schedule[idx]
                pid = slot["problem_id"]
                arm_id = slot["arm_id"]
                if idx < 4:
                    txt = f"### 最終解答\nRESUMED_OK_SLOT_{idx}\n\n### 完全な証明\nVerified cached proof."
                    rec = {
                        "slot_idx": idx,
                        "problem_id": pid,
                        "arm_id": arm_id,
                        "model": "gemini-3.5-flash-lite",
                        "mode": "dry-run",
                        "requested_max_output_tokens": 12288,
                        "model_output_limit": None,
                        "effective_max_tokens": 12288,
                        "temperature": 0.3,
                        "prompt_chars": 100,
                        "prompt_sha256": "0" * 64,
                        "response_text": txt,
                        "response_sha256": hashlib.sha256(txt.encode("utf-8")).hexdigest(),
                        "in_tokens": 100,
                        "out_tokens": 200,
                        "thinking_tokens": 300,
                        "total_tokens": 600,
                        "finish_reason": "STOP",
                        "latency_s": 1.23,
                        "error": None,
                        "utc_timestamp": "2026-12-28T00:00:00+00:00",
                    }
                else:
                    rec = {
                        "slot_idx": idx,
                        "problem_id": pid,
                        "arm_id": arm_id,
                        "model": "gemini-3.5-flash-lite",
                        "mode": "dry-run",
                        "requested_max_output_tokens": 12288,
                        "model_output_limit": None,
                        "effective_max_tokens": 12288,
                        "temperature": 0.3,
                        "prompt_chars": 100,
                        "prompt_sha256": "0" * 64,
                        "response_text": "",
                        "response_sha256": hashlib.sha256(b"").hexdigest(),
                        "in_tokens": None,
                        "out_tokens": None,
                        "thinking_tokens": None,
                        "total_tokens": None,
                        "finish_reason": "API_ERROR",
                        "latency_s": 600.0,
                        "error": "TimeoutError: simulated timeout",
                        "utc_timestamp": "2026-12-28T00:01:00+00:00",
                    }
                seed_lines.append(json.dumps(rec, ensure_ascii=False))
            ckpt_path.write_bytes(("\n".join(seed_lines) + "\n").encode("utf-8"))

            cmd = [
                sys.executable,
                str(RUNNER_PATH),
                "--mode",
                "dry-run",
                "--model",
                "gemini-3.5-flash-lite",
                "--output-dir",
                tmpdir,
                "--seed",
                "20261227",
                "--resume",
                "--request-timeout-s",
                "600",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr + "\n" + proc.stdout)

            # Verify progress logs on stderr (4 skipped, 6 started)
            self.assertEqual(proc.stderr.count("SKIP (resumed from checkpoint"), 4)
            self.assertEqual(proc.stderr.count("] START "), 6)

            # Verify final generations_10.jsonl has 10 clean records sorted 0..9
            gen_path = run_dir / "generations_10.jsonl"
            records = [
                json.loads(ln)
                for ln in gen_path.read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            self.assertEqual(len(records), 10)
            self.assertEqual([r["slot_idx"] for r in records], list(range(10)))
            for idx in range(4):
                self.assertIn(f"RESUMED_OK_SLOT_{idx}", records[idx]["response_text"])
                self.assertEqual(records[idx]["finish_reason"], "STOP")
            # Slot 4 was retried and succeeded
            self.assertIsNone(records[4]["error"])
            self.assertEqual(records[4]["finish_reason"], "DRY_RUN")

            lock = json.loads((run_dir / "run_lock.json").read_text(encoding="utf-8"))
            self.assertTrue(lock["resume"])
            self.assertEqual(lock["resumed_slots_count"], 4)
            self.assertEqual(lock["request_timeout_s"], 600)
            self.assertEqual(lock["api_error_count"], 0)

            # Verify blind_key.json matches a fresh non-resume run with the same seed
            with tempfile.TemporaryDirectory() as fresh_dir:
                fresh_cmd = [
                    sys.executable,
                    str(RUNNER_PATH),
                    "--mode",
                    "dry-run",
                    "--model",
                    "gemini-3.5-flash-lite",
                    "--output-dir",
                    fresh_dir,
                    "--seed",
                    "20261227",
                ]
                pf = subprocess.run(fresh_cmd, capture_output=True, text=True, check=False)
                self.assertEqual(pf.returncode, 0, msg=pf.stderr)
                k_resumed = json.loads((run_dir / "blind_key.json").read_text(encoding="utf-8"))
                k_fresh = json.loads(
                    (Path(fresh_dir) / "gemini-3.5-flash-lite" / "blind_key.json").read_text(encoding="utf-8")
                )
                for pid in ("FM5_P1", "FM5_P2", "FM5_P3", "FM5_P4", "FM5_P5"):
                    self.assertEqual(
                        k_resumed["mapping"][pid]["Response A"]["arm_id"],
                        k_fresh["mapping"][pid]["Response A"]["arm_id"],
                    )
                    self.assertEqual(
                        k_resumed["mapping"][pid]["Response B"]["arm_id"],
                        k_fresh["mapping"][pid]["Response B"]["arm_id"],
                    )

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
