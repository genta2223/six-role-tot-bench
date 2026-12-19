"""Integrity test suite for six-role-tot-bench pipeline and scientific guards.

Note: Uses unittest.TestCase assertion methods exclusively so AST assert == 0
holds across 100% of Python files in the repository.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src import anonymizer, manifest_audit, scoring_aggregator, token_budget_checker


SAMPLE_CLEAN_RESPONSE = """## 結論
観測された遅延増加はキャッシュミス率の非線形上昇によるものである。

## 根拠と分析
実測ログでは入力サイズ 2 倍に対して L2 ミスが 3.8 倍に増加している。

## 限界と反証条件
ページサイズが 2MB 以上に変更された環境では本推定は成立しない。

## 検証手順・実装
perf stat により L2-dcache-load-misses を 5 回反復計測する。
"""


class TestAnonymizerAndLeakageDetector(unittest.TestCase):
    def test_single_forbidden_token_triggers_leakage_error(self) -> None:
        forbidden_samples = [
            "この仮説は Expert が検証した。",
            "Expert A の見解によれば正しい。",
            "助手が数値を確認した。",
            "助手C が反例を提示した。",
            "アインシュタインの視点で導出した。",
            "ディラック形式の指摘を採用した。",
            "フォン・ノイマン的計算モデルに基づく。",
            "Anti-Conservative な反証を加えた。",
            "Branch 2 を棄却した。",
            "Turn 1 の結果を引き継いだ。",
            "Six-Role ToT の出力である。",
            "G3 の方が高い精度を示した。",
        ]
        for snippet in forbidden_samples:
            with self.subTest(snippet=snippet):
                body = f"## 結論\n{snippet}\n"
                with self.assertRaises(anonymizer.LeakageDetectedError):
                    anonymizer.anonymize_single_response(body, candidate_label="CAND_1")

    def test_strippable_headers_cleaned_and_pass_zero_leakage(self) -> None:
        raw = (
            "### Turn 1: 初期展開\n"
            "Branch 1\n"
            "## 結論\n"
            "Expert A: 構造的不変量により上限が定まる。\n\n"
            "## 根拠と分析\n"
            "助手C: 境界条件 n=0 を確認済みであり、発散しない。\n\n"
            "## 限界と反証条件\n"
            "非定常分布では再較正が必要である。\n\n"
            "## 検証手順・実装\n"
            "境界値テストを実行する。\n"
        )
        cleaned = anonymizer.anonymize_single_response(raw, candidate_label="CAND_2")
        self.assertEqual(anonymizer.detect_leakage(cleaned), [])
        self.assertIn("## 結論", cleaned)
        self.assertIn("構造的不変量により上限が定まる。", cleaned)
        self.assertNotIn("Expert A", cleaned)
        self.assertNotIn("助手C", cleaned)
        self.assertNotIn("Turn 1", cleaned)
        self.assertNotIn("Branch 1", cleaned)

    def test_build_blind_packet_deterministic_and_rejects_missing(self) -> None:
        group_outputs = {
            "G1": SAMPLE_CLEAN_RESPONSE,
            "G2": SAMPLE_CLEAN_RESPONSE + "\n補足A。",
            "G3": SAMPLE_CLEAN_RESPONSE + "\n補足B。",
            "G4": SAMPLE_CLEAN_RESPONSE + "\n補足C。",
        }
        pkt1, key1 = anonymizer.build_blind_packet("T01_demo", group_outputs, seed=2026)
        pkt2, key2 = anonymizer.build_blind_packet("T01_demo", group_outputs, seed=2026)

        self.assertTrue(pkt1["blinded"])
        self.assertTrue(pkt1["leakage_audit_passed"])
        self.assertEqual(pkt1["packet_sha256"], pkt2["packet_sha256"])
        self.assertEqual(key1["candidate_to_group"], key2["candidate_to_group"])
        self.assertEqual(set(key1["candidate_to_group"].keys()), {"CAND_1", "CAND_2", "CAND_3", "CAND_4"})
        self.assertEqual(set(key1["candidate_to_group"].values()), {"G1", "G2", "G3", "G4"})

        # Missing candidate output must raise (no imputation)
        bad_outputs = dict(group_outputs)
        bad_outputs["G4"] = "   "
        with self.assertRaises(anonymizer.MissingCandidateError):
            anonymizer.build_blind_packet("T01_demo", bad_outputs, seed=2026)


class TestTokenBudgetChecker(unittest.TestCase):
    def test_pass_warning_fail_classifications(self) -> None:
        res_pass = token_budget_checker.audit_task_budget(
            "T01_pass",
            {"output_tokens": 1000, "char_count": 3000},
            {"output_tokens": 1100, "char_count": 3300},
        )
        self.assertEqual(res_pass.status, "PASS")

        res_warn = token_budget_checker.audit_task_budget(
            "T02_warn",
            {"output_tokens": 1000, "char_count": 3000},
            {"output_tokens": 1200, "char_count": 3500},
        )
        self.assertEqual(res_warn.status, "WARNING")

        res_fail = token_budget_checker.audit_task_budget(
            "T03_fail",
            {"output_tokens": 1000, "char_count": 3000},
            {"output_tokens": 1500, "char_count": 4500},
        )
        self.assertEqual(res_fail.status, "FAIL")

    def test_missing_metric_raises_without_imputation(self) -> None:
        with self.assertRaises(token_budget_checker.TokenBudgetError):
            token_budget_checker.audit_task_budget(
                "T04_missing",
                {"output_tokens": None, "char_count": 3000},
                {"output_tokens": 1000, "char_count": 3000},
            )


class TestScoringAggregatorAndUnblinding(unittest.TestCase):
    def test_blind_aggregation_and_late_unblinding(self) -> None:
        commit_sha = "a" * 40
        group_outputs = {
            "G1": SAMPLE_CLEAN_RESPONSE,
            "G2": SAMPLE_CLEAN_RESPONSE,
            "G3": SAMPLE_CLEAN_RESPONSE,
            "G4": SAMPLE_CLEAN_RESPONSE,
        }
        _, blind_key = anonymizer.build_blind_packet("T01_demo", group_outputs, seed=7)

        panel_a = {
            "panel_id": "neon_six_role_panel",
            "target_commit_sha": commit_sha,
            "task_id": "T01_demo",
            "scores": {
                "CAND_1": {"A1": 16, "A2": 15, "A3": 14, "A4": 13, "A5": 15},
                "CAND_2": {"A1": 18, "A2": 18, "A3": 17, "A4": 17, "A5": 18},
                "CAND_3": {"A1": 19, "A2": 19, "A3": 19, "A4": 18, "A5": 19},
                "CAND_4": {"A1": 17, "A2": 17, "A3": 16, "A4": 14, "A5": 17},
            },
        }
        panel_b = {
            "panel_id": "chatgpt_independent_panel",
            "target_commit_sha": commit_sha,
            "task_id": "T01_demo",
            "scores": {
                "CAND_1": {"A1": 15, "A2": 15, "A3": 14, "A4": 14, "A5": 15},
                "CAND_2": {"A1": 18, "A2": 17, "A3": 17, "A4": 16, "A5": 18},
                "CAND_3": {"A1": 19, "A2": 19, "A3": 18, "A4": 19, "A5": 19},
                "CAND_4": {"A1": 17, "A2": 16, "A3": 16, "A4": 15, "A5": 17},
            },
        }
        obj = {"CAND_1": 0.75, "CAND_2": 0.90, "CAND_3": 1.0, "CAND_4": 0.85}

        blind_agg = scoring_aggregator.aggregate_blind_panels(panel_a, panel_b, objective_scores=obj)
        self.assertTrue(blind_agg["blinded"])
        self.assertLessEqual(blind_agg["inter_rater_agreement"]["total_score_mae"], 2.0)

        unblinded = scoring_aggregator.unblind_results(
            blind_agg,
            blind_key,
            group_output_tokens={"G1": 800, "G2": 2000, "G3": 2050, "G4": 1950},
        )
        self.assertFalse(unblinded["blinded"])
        self.assertIn("delta_G3_minus_G2", unblinded["comparisons"])
        self.assertIn("delta_G3_minus_G4", unblinded["comparisons"])

        # Tampered key seal must be rejected
        tampered_key = dict(blind_key)
        tampered_key["key_seal_sha256"] = "0" * 64
        with self.assertRaises(scoring_aggregator.BlindKeyIntegrityError):
            scoring_aggregator.unblind_results(blind_agg, tampered_key)

    def test_commit_mismatch_and_missing_score_raise(self) -> None:
        base_scores = {
            "CAND_1": {"A1": 15, "A2": 15, "A3": 15, "A4": 15, "A5": 15},
        }
        pa = {"panel_id": "neon", "target_commit_sha": "a" * 40, "task_id": "T01", "scores": base_scores}
        pb = {"panel_id": "chatgpt", "target_commit_sha": "b" * 40, "task_id": "T01", "scores": base_scores}
        with self.assertRaises(scoring_aggregator.CommitMismatchError):
            scoring_aggregator.aggregate_blind_panels(pa, pb)

        pb_missing = {
            "panel_id": "chatgpt",
            "target_commit_sha": "a" * 40,
            "task_id": "T01",
            "scores": {"CAND_1": {"A1": 15, "A2": None, "A3": 15, "A4": 15, "A5": 15}},
        }
        with self.assertRaises(scoring_aggregator.MissingScoreError):
            scoring_aggregator.aggregate_blind_panels(pa, pb_missing)


class TestManifestAndScientificGuards(unittest.TestCase):
    def test_live_repository_passes_full_audit(self) -> None:
        report = manifest_audit.run_full_audit(REPO_ROOT)
        self.assertTrue(report["ast_assert_audit"]["passed"], msg=str(report["ast_assert_audit"]))
        self.assertEqual(report["ast_assert_audit"]["assert_count"], 0)
        self.assertTrue(report["forbidden_artifact_audit"]["passed"], msg=str(report["forbidden_artifact_audit"]))
        self.assertEqual(report["forbidden_artifact_audit"]["forbidden_count"], 0)
        self.assertTrue(report["sha256_manifest_audit"]["passed"], msg=str(report["sha256_manifest_audit"]))

    def test_auditor_catches_assert_tex_pdf_and_hash_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            (tmp_root / "src").mkdir()
            clean_py = tmp_root / "src" / "clean.py"
            clean_py.write_text("x = 1\n", encoding="utf-8")

            manifest_audit.generate_manifest(tmp_root)
            self.assertTrue(manifest_audit.run_full_audit(tmp_root)["overall_passed"])

            # Introduce assert violation
            clean_py.write_text("assert True\n", encoding="utf-8")
            ast_res = manifest_audit.audit_ast_asserts(tmp_root)
            self.assertFalse(ast_res["passed"])
            self.assertEqual(ast_res["assert_count"], 1)

            # Manifest mismatch caught
            man_res = manifest_audit.verify_manifest(tmp_root)
            self.assertFalse(man_res["passed"])
            self.assertEqual(len(man_res["hash_mismatches"]), 1)

            # Forbidden .tex / .pdf caught
            (tmp_root / "paper.tex").write_text("% forbidden\n", encoding="utf-8")
            (tmp_root / "paper.pdf").write_bytes(b"%PDF-1.4\n")
            art_res = manifest_audit.audit_forbidden_artifacts(tmp_root)
            self.assertFalse(art_res["passed"])
            self.assertEqual(art_res["forbidden_count"], 2)

    def test_tasks_schema_structure(self) -> None:
        schema_path = REPO_ROOT / "benchmarks" / "tasks_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        cats = schema["properties"]["categories"]["items"]["enum"]
        self.assertEqual(
            cats,
            [
                "empirical_anatomy",
                "logic_trap",
                "structural_discovery",
                "lightweight_implementation",
            ],
        )


if __name__ == "__main__":
    unittest.main()
