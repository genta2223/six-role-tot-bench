"""Integrity test suite for six-role-tot-bench pipeline and scientific guards (Cycle 0R).

Covers MUST-01 through MUST-05:
- G5 role-free prompt & zero experimental metadata leakage in prompts/*.md
- Pre-header semantic preservation in anonymizer
- Exact 5-group set enforcement ({G1..G5})
- Independent secret seed derivation per (task_id, replication_id)
- Separated internal_deliberation / final_answer 5% budget audit & Token-Budget-Matched scope
- Primary objective outcome + Task-level Cluster Bootstrap 95% CI
- ICC(2,1), ICC(3,1), Kendall's W, Kendall's tau-b inter-rater reliability
- Independent human rater schema, raw_scores_sha256 immutability, pre_unblind_lock enforcement
- AST assert == 0, .tex/.pdf == 0, SHA-256 100% manifest integrity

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


def _make_budget_entry(
    delib: int,
    final: int,
    reasoning_tokens=None,
    temperature: float = 0.2,
) -> dict:
    return {
        "input_tokens": 1200,
        "history_reinjection_tokens": 900,
        "output_tokens": delib + final,
        "reasoning_tokens": reasoning_tokens,
        "internal_deliberation_tokens": delib,
        "final_answer_tokens": final,
        "api_calls": 4,
        "model_id": "gemini-2.5-pro",
        "reasoning_config": {"budget_mode": "fixed"},
        "temperature": temperature,
        "tool_config": "none",
    }


class TestPromptIntegrityAndG5(unittest.TestCase):
    def test_prompts_contain_no_experimental_metadata(self) -> None:
        forbidden_meta = [
            "最重要対照",
            "アブレーション",
            "設計意図",
            "group_id",
            "role_structure",
            "token_budget_target",
        ]
        prompt_files = [
            "g1_standard_tot.md",
            "g2_matched_4turn_tot.md",
            "g3_six_role_tot.md",
            "g4_ablation_no_assistant_c.md",
            "g5_role_free_instruction_matched_tot.md",
        ]
        for fname in prompt_files:
            path = REPO_ROOT / "prompts" / fname
            self.assertTrue(path.is_file(), msg=f"Missing prompt file: {fname}")
            content = path.read_text(encoding="utf-8")
            for bad in forbidden_meta:
                with self.subTest(file=fname, meta=bad):
                    self.assertNotIn(bad, content)

    def test_g5_is_role_free_and_has_offense_defense_definition(self) -> None:
        g5_text = (REPO_ROOT / "prompts" / "g5_role_free_instruction_matched_tot.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("守り", g5_text)
        self.assertIn("攻め", g5_text)
        self.assertIn("50%", g5_text)
        for forbidden_role in ("Expert", "助手", "アインシュタイン", "ディラック", "フォン・ノイマン"):
            self.assertNotIn(forbidden_role, g5_text)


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
            "Role-Free Instruction-Matched ToT の結果である。",
            "G3 の方が高い精度を示した。",
            "G5 と比較した。",
        ]
        for snippet in forbidden_samples:
            with self.subTest(snippet=snippet):
                body = f"## 結論\n{snippet}\n"
                with self.assertRaises(anonymizer.LeakageDetectedError):
                    anonymizer.anonymize_single_response(body, candidate_label="CAND_1")

    def test_semantic_preservation_of_pre_header_text(self) -> None:
        raw_with_preamble = (
            "重要前置き結論: 臨界閾値は 42.718 であり、UNIQUE_LEAD_KEYWORD を満たす。\n"
            "補助数値: サンプル数は 1024 件である。\n\n"
            "## 1. 根拠と分析\n"
            "一次ログの分散比は 1.93 である。\n\n"
            "## 2. 限界と反証条件\n"
            "極端な外れ値下では再検証が必要である。\n\n"
            "## 3. 検証手順・実装\n"
            "単体テストを実行する。\n"
        )
        cleaned = anonymizer.anonymize_single_response(raw_with_preamble, candidate_label="CAND_1")
        self.assertEqual(anonymizer.detect_leakage(cleaned), [])
        self.assertIn("42.718", cleaned)
        self.assertIn("UNIQUE_LEAD_KEYWORD", cleaned)
        self.assertIn("1024", cleaned)
        self.assertIn("1.93", cleaned)
        self.assertIn("## 結論", cleaned)
        self.assertIn("## 根拠と分析", cleaned)

    def test_exact_five_group_set_enforced(self) -> None:
        three_groups = {
            "G1": SAMPLE_CLEAN_RESPONSE,
            "G2": SAMPLE_CLEAN_RESPONSE,
            "G3": SAMPLE_CLEAN_RESPONSE,
        }
        with self.assertRaises(anonymizer.IncompleteGroupSetError):
            anonymizer.build_blind_packet("T01_demo", three_groups, seed="sec-01", replication_id="rep_01")

        six_groups = {
            "G1": SAMPLE_CLEAN_RESPONSE,
            "G2": SAMPLE_CLEAN_RESPONSE,
            "G3": SAMPLE_CLEAN_RESPONSE,
            "G4": SAMPLE_CLEAN_RESPONSE,
            "G5": SAMPLE_CLEAN_RESPONSE,
            "G6": SAMPLE_CLEAN_RESPONSE,
        }
        with self.assertRaises(anonymizer.IncompleteGroupSetError):
            anonymizer.build_blind_packet("T01_demo", six_groups, seed="sec-01", replication_id="rep_01")

    def test_independent_secret_seed_per_task_and_replication(self) -> None:
        s1 = anonymizer.derive_unit_secret_seed("master-secret-key", "T01_demo", "rep_01")
        s2 = anonymizer.derive_unit_secret_seed("master-secret-key", "T01_demo", "rep_02")
        s3 = anonymizer.derive_unit_secret_seed("master-secret-key", "T02_demo", "rep_01")
        self.assertNotEqual(s1, s2)
        self.assertNotEqual(s1, s3)
        self.assertNotEqual(s2, s3)

        five_groups = {
            "G1": SAMPLE_CLEAN_RESPONSE + "\n案1。",
            "G2": SAMPLE_CLEAN_RESPONSE + "\n案2。",
            "G3": SAMPLE_CLEAN_RESPONSE + "\n案3。",
            "G4": SAMPLE_CLEAN_RESPONSE + "\n案4。",
            "G5": SAMPLE_CLEAN_RESPONSE + "\n案5。",
        }
        pkt1, key1 = anonymizer.build_blind_packet("T01_demo", five_groups, seed=s1, replication_id="rep_01")
        pkt2, key2 = anonymizer.build_blind_packet("T01_demo", five_groups, seed=s2, replication_id="rep_02")
        self.assertEqual(pkt1["candidate_count"], 5)
        self.assertEqual(set(key1["candidate_to_group"].keys()), {"CAND_1", "CAND_2", "CAND_3", "CAND_4", "CAND_5"})
        self.assertEqual(set(key1["candidate_to_group"].values()), {"G1", "G2", "G3", "G4", "G5"})
        self.assertNotEqual(key1["seed_commitment_sha256"], key2["seed_commitment_sha256"])


class TestTokenBudgetCheckerMust02(unittest.TestCase):
    def test_separated_audit_5pct_pass_and_drift_warning(self) -> None:
        matched_pass = {
            "G2": _make_budget_entry(delib=1000, final=400, reasoning_tokens=None),
            "G3": _make_budget_entry(delib=1030, final=410, reasoning_tokens=None),
            "G4": _make_budget_entry(delib=1010, final=405, reasoning_tokens=None),
            "G5": _make_budget_entry(delib=1020, final=408, reasoning_tokens=None),
        }
        res_pass = token_budget_checker.audit_task_budget("T01_pass", matched_pass)
        self.assertEqual(res_pass["status"], "PASS")
        self.assertFalse(res_pass["budget_drift_flagged"])
        self.assertEqual(res_pass["claim_scope"], "Token-Budget-Matched")
        self.assertFalse(res_pass["selective_regeneration_allowed"])

        # Deliberation within 5%, but final_answer drifts > 5% -> caught by separated audit!
        matched_drift = {
            "G2": _make_budget_entry(delib=1000, final=400, reasoning_tokens=200),
            "G3": _make_budget_entry(delib=1020, final=460, reasoning_tokens=210),
            "G4": _make_budget_entry(delib=1010, final=405, reasoning_tokens=205),
            "G5": _make_budget_entry(delib=1015, final=402, reasoning_tokens=200),
        }
        res_drift = token_budget_checker.audit_task_budget("T02_drift", matched_drift)
        self.assertEqual(res_drift["status"], "BUDGET_DRIFT_WARNING")
        self.assertTrue(res_drift["budget_drift_flagged"])
        self.assertIn("FINAL_ANSWER_DRIFT_GT_5PCT", res_drift["violation_flags"])
        self.assertEqual(res_drift["separated_audit"]["internal_deliberation_tokens"]["status"], "PASS")
        self.assertEqual(res_drift["separated_audit"]["final_answer_tokens"]["status"], "BUDGET_DRIFT_WARNING")
        self.assertEqual(res_drift["claim_scope"], "Compute-Matched-Eligible")

    def test_fixed_metadata_mismatch_and_missing_field_raise(self) -> None:
        mismatched = {
            "G2": _make_budget_entry(delib=1000, final=400, temperature=0.2),
            "G3": _make_budget_entry(delib=1000, final=400, temperature=0.7),
            "G4": _make_budget_entry(delib=1000, final=400, temperature=0.2),
            "G5": _make_budget_entry(delib=1000, final=400, temperature=0.2),
        }
        with self.assertRaises(token_budget_checker.BudgetConditionMismatchError):
            token_budget_checker.audit_task_budget("T03_meta", mismatched)

        missing_field = {
            "G2": _make_budget_entry(delib=1000, final=400),
            "G3": _make_budget_entry(delib=1000, final=400),
            "G4": _make_budget_entry(delib=1000, final=400),
            "G5": _make_budget_entry(delib=1000, final=400),
        }
        del missing_field["G3"]["reasoning_tokens"]
        with self.assertRaises(token_budget_checker.TokenBudgetError):
            token_budget_checker.audit_task_budget("T04_missing", missing_field)


class TestScoringAggregatorMust03_04_05(unittest.TestCase):
    def _build_unblinded_unit(
        self,
        task_id: str,
        rep_id: str,
        commit_sha: str,
        pre_lock: dict,
        g_obj: dict,
        g_sec_axis: dict,
    ) -> dict:
        five_groups = {
            g: SAMPLE_CLEAN_RESPONSE + f"\n補足バリエーション {idx}。"
            for idx, g in enumerate(("G1", "G2", "G3", "G4", "G5"), start=1)
        }
        unit_seed = anonymizer.derive_unit_secret_seed("secret-test-key", task_id, rep_id)
        _, blind_key = anonymizer.build_blind_packet(task_id, five_groups, seed=unit_seed, replication_id=rep_id)
        c2g = blind_key["candidate_to_group"]

        def make_rater(panel_id: str, rater_type: str, offset: float) -> dict:
            scores = {}
            guesses = {}
            for cand, grp in c2g.items():
                base = max(0.0, min(20.0, g_sec_axis[grp] + offset))
                scores[cand] = {ax: base for ax in scoring_aggregator.RUBRIC_AXES}
                guesses[cand] = "G1"  # chance-level guess
            raw_hash = scoring_aggregator.compute_raw_scores_sha256(
                panel_id=panel_id,
                target_commit_sha=commit_sha,
                task_id=task_id,
                replication_id=rep_id,
                scores=scores,
            )
            return {
                "panel_id": panel_id,
                "rater_type": rater_type,
                "target_commit_sha": commit_sha,
                "task_id": task_id,
                "replication_id": rep_id,
                "scores": scores,
                "raw_scores_sha256": raw_hash,
                "group_guesses": guesses,
            }

        raters = [
            make_rater("neon_six_role_panel", "ai_panel", 0.5),
            make_rater("chatgpt_independent_panel", "ai_panel", 0.0),
            make_rater("independent_human_rater", "human_rater", -0.5),
        ]
        cand_obj = {cand: g_obj[grp] for cand, grp in c2g.items()}
        blind_agg = scoring_aggregator.aggregate_blind_raters(raters, objective_scores=cand_obj)
        self.assertTrue(blind_agg["has_human_rater"])
        self.assertIsNotNone(blind_agg["inter_rater_agreement"]["icc_2_1"])
        self.assertIsNotNone(blind_agg["inter_rater_agreement"]["icc_3_1"])
        self.assertIsNotNone(blind_agg["inter_rater_agreement"]["kendalls_w"])

        return scoring_aggregator.unblind_results(
            blind_agg,
            blind_key,
            pre_unblind_lock=pre_lock,
            group_output_tokens={"G1": 600, "G2": 1400, "G3": 1420, "G4": 1410, "G5": 1415},
        )

    def test_pre_unblind_lock_enforcement_and_tamper_detection(self) -> None:
        commit_sha = "c" * 40
        five_groups = {g: SAMPLE_CLEAN_RESPONSE for g in ("G1", "G2", "G3", "G4", "G5")}
        _, blind_key = anonymizer.build_blind_packet("T01_lock", five_groups, seed="s1", replication_id="rep_01")
        scores = {f"CAND_{i}": {ax: 14.0 + i for ax in scoring_aggregator.RUBRIC_AXES} for i in range(1, 6)}
        pa = {
            "panel_id": "neon",
            "rater_type": "ai_panel",
            "target_commit_sha": commit_sha,
            "task_id": "T01_lock",
            "replication_id": "rep_01",
            "scores": scores,
        }
        pb = {
            "panel_id": "human",
            "rater_type": "human_rater",
            "target_commit_sha": commit_sha,
            "task_id": "T01_lock",
            "replication_id": "rep_01",
            "scores": scores,
        }
        blind_agg = scoring_aggregator.aggregate_blind_raters(
            [pa, pb],
            objective_scores={f"CAND_{i}": 0.8 for i in range(1, 6)},
        )

        # Missing lock must fail
        with self.assertRaises(scoring_aggregator.PreUnblindLockError):
            scoring_aggregator.unblind_results(blind_agg, blind_key, pre_unblind_lock=None)

        # Tampered lock hash must fail
        valid_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            exclusion_flags={},
            bootstrap_resamples=500,
        )
        tampered_lock = dict(valid_lock)
        tampered_lock["bootstrap_resamples"] = 999
        with self.assertRaises(scoring_aggregator.PreUnblindLockError):
            scoring_aggregator.unblind_results(blind_agg, blind_key, pre_unblind_lock=tampered_lock)

        # Tampered raw_scores_sha256 must fail
        pa_tampered = dict(pa)
        pa_tampered["raw_scores_sha256"] = "0" * 64
        with self.assertRaises(scoring_aggregator.ScoreIntegrityError):
            scoring_aggregator.aggregate_blind_raters([pa_tampered, pb])

    def test_primary_objective_and_task_level_cluster_bootstrap_ci(self) -> None:
        commit_sha = "d" * 40
        pre_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            exclusion_flags={},
            bootstrap_resamples=500,
            bootstrap_seed=42,
        )
        units = []
        # 4 tasks x 2 replications = 8 units, but task_count MUST be 4 (no replication inflation!)
        for t_idx in range(1, 5):
            tid = f"T0{t_idx}_demo"
            for r_idx in range(1, 3):
                rid = f"rep_0{r_idx}"
                g_obj = {
                    "G1": 0.50,
                    "G2": 0.70,
                    "G3": 0.85,
                    "G4": 0.75,
                    "G5": 0.84,
                }
                g_sec = {
                    "G1": 13.0,
                    "G2": 15.0,
                    "G3": 17.5,
                    "G4": 16.0,
                    "G5": 17.4,
                }
                units.append(self._build_unblinded_unit(tid, rid, commit_sha, pre_lock, g_obj, g_sec))

        suite_stats = scoring_aggregator.compute_suite_statistics(units, pre_lock)
        self.assertEqual(suite_stats["task_count"], 4)
        self.assertEqual(suite_stats["total_units"], 8)
        self.assertEqual(suite_stats["aggregation_unit"], "task_level_mean_difference")

        prim_g3_g2 = suite_stats["primary_outcome"]["comparisons"]["G3_minus_G2"]
        self.assertAlmostEqual(prim_g3_g2["mean_diff"], 0.15, places=5)
        self.assertEqual(prim_g3_g2["win_loss_tie"]["wins"], 4)
        self.assertGreater(prim_g3_g2["cluster_bootstrap_ci"]["lower"], 0.0)

        prim_g3_g5 = suite_stats["primary_outcome"]["comparisons"]["G3_minus_G5"]
        self.assertTrue(prim_g3_g5["within_equivalence_margin"])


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

            clean_py.write_text("assert True\n", encoding="utf-8")
            ast_res = manifest_audit.audit_ast_asserts(tmp_root)
            self.assertFalse(ast_res["passed"])
            self.assertEqual(ast_res["assert_count"], 1)

            man_res = manifest_audit.verify_manifest(tmp_root)
            self.assertFalse(man_res["passed"])
            self.assertEqual(len(man_res["hash_mismatches"]), 1)

            (tmp_root / "paper.tex").write_text("% forbidden\n", encoding="utf-8")
            (tmp_root / "paper.pdf").write_bytes(b"%PDF-1.4\n")
            art_res = manifest_audit.audit_forbidden_artifacts(tmp_root)
            self.assertFalse(art_res["passed"])
            self.assertEqual(art_res["forbidden_count"], 2)

    def test_tasks_schema_cycle0r_fields(self) -> None:
        schema_path = REPO_ROOT / "benchmarks" / "tasks_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        task_req = set(schema["$defs"]["task"]["required"])
        self.assertIn("is_clean_control", task_req)
        self.assertIn("author_source", task_req)
        self.assertIn("primary_objective_metric", task_req)
        self.assertEqual(
            schema["properties"]["pilot_design"]["properties"]["groups"]["items"]["enum"],
            ["G1", "G2", "G3", "G4", "G5"],
        )


if __name__ == "__main__":
    unittest.main()
