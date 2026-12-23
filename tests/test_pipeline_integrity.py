"""Integrity and regression test suite for six-role-tot-bench (Commit 5 / Plan A).

Covers:
- Pure prompts for all 7 groups (G0_direct, G0_cot, G1..G5) with zero experimental metadata
- Shared-template G3/G5 0 non-slot diff & Instructed Allocation wording
- FIX-02: Pre-CRLF verbatim code block preservation (\\r\\n intact) & collision-free dynamic placeholder
- Plan A 4-group blinding ({G2..G5}) + G0_direct/G0_cot/Direct/Chain-of-Thought leakage detection
- Plan A token budget checker: mandatory estimated_cost_usd & elapsed_sec, 5% + api_calls on G2..G5 only,
  G0_direct/G0_cot/G1 as Unmatched Efficiency Baselines (exempt from 5%/api_calls, metadata checked)
- FIX-01: Caller override of pre_unblind_lock group sets forbidden; exact Cartesian product for both tiers
- FIX-03: Post-unblind lock swap (no-exclusion lock / other-commit lock) rejected
- Plan A 2-tier scoring: 7-group objective + 4-group blinded, no Secondary imputation for G0/G1,
  4-group Blinding Guess Test (chance 25%, warning > 40% / Wilson CI lower > 25%),
  OPT & Pareto Frontiers (cost/tokens/time), Exploratory ROI comparisons
- AST assert == 0, .tex/.pdf == 0, SHA-256 100% manifest integrity

Note: Uses unittest.TestCase assertion methods exclusively so AST assert == 0
holds across 100% of Python files and runs under both unittest and pytest.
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

from src import (
    anonymizer,
    manifest_audit,
    prompt_builder,
    scoring_aggregator,
    task_validator,
    token_budget_checker,
)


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
    input_tokens: int = 1200,
    history_reinjection_tokens: int = 900,
    delib: int = 1000,
    final: int = 400,
    output_tokens: int | None = None,
    reasoning_tokens: int | None = None,
    api_calls: int = 4,
    estimated_cost_usd: float = 0.025,
    elapsed_sec: float = 12.5,
    temperature: float = 0.2,
) -> dict:
    out_tok = (delib + final) if output_tokens is None else output_tokens
    return {
        "input_tokens": input_tokens,
        "history_reinjection_tokens": history_reinjection_tokens,
        "output_tokens": out_tok,
        "reasoning_tokens": reasoning_tokens,
        "internal_deliberation_tokens": delib,
        "final_answer_tokens": final,
        "api_calls": api_calls,
        "estimated_cost_usd": estimated_cost_usd,
        "elapsed_sec": elapsed_sec,
        "model_id": "gemini-2.5-pro",
        "reasoning_config": {"budget_mode": "fixed"},
        "temperature": temperature,
        "tool_config": "none",
    }


def _make_rater_payload(
    panel_id: str,
    rater_type: str,
    rater_role: str,
    commit_sha: str,
    packet_sha: str,
    task_id: str,
    rep_id: str,
    scores: dict,
    guesses: dict | None,
    include_raw_hash: bool = True,
) -> dict:
    raw_hash = (
        scoring_aggregator.compute_raw_scores_sha256(
            panel_id=panel_id,
            target_commit_sha=commit_sha,
            task_id=task_id,
            replication_id=rep_id,
            scores=scores,
            packet_sha256=packet_sha,
        )
        if include_raw_hash
        else None
    )
    return {
        "panel_id": panel_id,
        "rater_type": rater_type,
        "rater_role": rater_role,
        "target_commit_sha": commit_sha,
        "packet_sha256": packet_sha,
        "task_id": task_id,
        "replication_id": rep_id,
        "scores": scores,
        "raw_scores_sha256": raw_hash,
        "group_guesses": guesses,
    }


class TestPromptIntegrityAndG3G5Parity(unittest.TestCase):
    def test_all_seven_prompts_contain_no_experimental_metadata(self) -> None:
        forbidden_meta = [
            "最重要対照",
            "アブレーション",
            "設計意図",
            "group_id",
            "role_structure",
            "token_budget_target",
        ]
        prompt_files = [
            "g0_direct.md",
            "g0_cot.md",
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

    def test_g0_prompts_forbid_branching_and_roles(self) -> None:
        for fname in ("g0_direct.md", "g0_cot.md"):
            text = (REPO_ROOT / "prompts" / fname).read_text(encoding="utf-8")
            self.assertIn("複数の思考候補", text)
            self.assertIn("役割分担を設けない", text)

    def test_g3_g5_shared_template_zero_non_slot_diff(self) -> None:
        report = prompt_builder.verify_g3_g5_parity(REPO_ROOT)
        self.assertTrue(report["passed"], msg=str(report))
        self.assertTrue(report["g3_matches_template"])
        self.assertTrue(report["g5_matches_template"])
        self.assertTrue(report["non_slot_diff_zero"])
        self.assertEqual(report["missing_clauses_g3"], [])
        self.assertEqual(report["missing_clauses_g5"], [])

        g5_text = (REPO_ROOT / "prompts" / "g5_role_free_instruction_matched_tot.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("指示配分（Instructed Allocation: 守り50%・攻め50%）", g5_text)
        self.assertIn("多数派合意や暗黙の前提に対して反例・論理トラップ・代替仮説を検証する。", g5_text)
        for forbidden_role in ("Expert", "助手", "アインシュタイン", "ディラック", "フォン・ノイマン"):
            self.assertNotIn(forbidden_role, g5_text)


class TestAnonymizerFix02AndPlanA(unittest.TestCase):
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
            "G0_direct の出力である。",
            "G0_cot により推論した。",
            "Direct 方式を採用した。",
            "Chain-of-Thought で解いた。",
            "G3 の方が高い精度を示した。",
            "G5 と比較した。",
        ]
        for snippet in forbidden_samples:
            with self.subTest(snippet=snippet):
                body = f"## 結論\n{snippet}\n"
                with self.assertRaises(anonymizer.LeakageDetectedError):
                    anonymizer.anonymize_single_response(body, candidate_label="CAND_1")

    def test_fix02_crlf_preserved_and_placeholder_collision_free(self) -> None:
        """FIX-02: CRLF inside fenced code block preserved byte-for-byte, and placeholder-like prose does not collide."""
        verbatim_crlf_block = (
            "```python\r\n"
            'TEXT = """line1   \r\n'
            "\r\n"
            "\r\n"
            "line2_after_triple_crlf  \r\n"
            '"""\r\n'
            "def f():   \r\n"
            "    return TEXT\r\n"
            "```"
        )
        # Deliberately include old/fake placeholder strings in prose to verify collision immunity
        raw = (
            "Turn 1: 重要な前提 @@VERBATIM_CODE_BLOCK_0@@ と __VB_CB_deadbeef_0__ を保持する。\r\n\r\n\r\n"
            "## 検証手順・実装\r\n"
            f"{verbatim_crlf_block}\r\n"
        )
        cleaned = anonymizer.anonymize_single_response(raw, candidate_label="CAND_1")
        self.assertEqual(anonymizer.detect_leakage(cleaned), [])
        self.assertIn("@@VERBATIM_CODE_BLOCK_0@@", cleaned)
        self.assertIn("__VB_CB_deadbeef_0__", cleaned)
        start = cleaned.index("```python")
        end = cleaned.index("```", start + 9) + 3
        self.assertEqual(cleaned[start:end], verbatim_crlf_block)

    def test_plan_a_default_four_blinded_groups(self) -> None:
        # 3 groups -> rejected
        three_groups = {g: SAMPLE_CLEAN_RESPONSE for g in ("G2", "G3", "G4")}
        with self.assertRaises(anonymizer.IncompleteGroupSetError):
            anonymizer.build_blind_packet("T01_demo", three_groups, seed="sec-01", replication_id="rep_01")

        # Exact 4 blinded groups (G2..G5) -> accepted as CAND_1..CAND_4
        four_groups = {
            g: SAMPLE_CLEAN_RESPONSE + f"\n補足 {idx}。"
            for idx, g in enumerate(("G2", "G3", "G4", "G5"), start=1)
        }
        pkt, key_map = anonymizer.build_blind_packet("T01_demo", four_groups, seed="sec-01", replication_id="rep_01")
        self.assertEqual(pkt["candidate_count"], 4)
        self.assertEqual(set(key_map["candidate_to_group"].keys()), {"CAND_1", "CAND_2", "CAND_3", "CAND_4"})
        self.assertEqual(set(key_map["candidate_to_group"].values()), {"G2", "G3", "G4", "G5"})


class TestTokenBudgetCheckerPlanA(unittest.TestCase):
    def test_blocker01_audit_loophole_reproduction_fails(self) -> None:
        loophole_run = {
            "G2": _make_budget_entry(input_tokens=1200, delib=1000, final=400, reasoning_tokens=200, api_calls=4),
            "G3": _make_budget_entry(input_tokens=100000, delib=1000, final=400, reasoning_tokens=20000, api_calls=40),
            "G4": _make_budget_entry(input_tokens=1200, delib=1000, final=400, reasoning_tokens=200, api_calls=4),
            "G5": _make_budget_entry(input_tokens=1200, delib=1000, final=400, reasoning_tokens=200, api_calls=4),
        }
        res = token_budget_checker.audit_task_budget("T01_loophole", loophole_run)
        self.assertEqual(res["status"], "FAIL")
        self.assertEqual(res["claim_scope"], "BUDGET_AUDIT_FAILED")
        self.assertIn("API_CALL_COUNT_MISMATCH", res["violation_flags"])
        self.assertIn("INPUT_TOKENS_DRIFT_VIOLATION", res["violation_flags"])
        self.assertIn("REASONING_TOKENS_DRIFT_VIOLATION", res["violation_flags"])

    def test_unmatched_baselines_exempt_from_5pct_but_checked_for_metadata_and_cost(self) -> None:
        seven_groups = {
            "G0_direct": _make_budget_entry(input_tokens=300, history_reinjection_tokens=0, delib=0, final=250, reasoning_tokens=50, api_calls=1, estimated_cost_usd=0.003, elapsed_sec=2.1),
            "G0_cot": _make_budget_entry(input_tokens=320, history_reinjection_tokens=0, delib=300, final=260, reasoning_tokens=80, api_calls=1, estimated_cost_usd=0.006, elapsed_sec=4.2),
            "G1": _make_budget_entry(input_tokens=350, history_reinjection_tokens=0, delib=500, final=300, reasoning_tokens=100, api_calls=1, estimated_cost_usd=0.009, elapsed_sec=5.5),
            "G2": _make_budget_entry(reasoning_tokens=200, api_calls=4, estimated_cost_usd=0.025, elapsed_sec=12.0),
            "G3": _make_budget_entry(reasoning_tokens=205, api_calls=4, estimated_cost_usd=0.026, elapsed_sec=12.4),
            "G4": _make_budget_entry(reasoning_tokens=202, api_calls=4, estimated_cost_usd=0.0255, elapsed_sec=12.1),
            "G5": _make_budget_entry(reasoning_tokens=204, api_calls=4, estimated_cost_usd=0.0258, elapsed_sec=12.2),
        }
        res = token_budget_checker.audit_task_budget("T01_plan_a", seven_groups, require_unmatched_baselines=True)
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["claim_scope"], "Compute-Matched-Eligible")
        self.assertEqual(res["unmatched_efficiency_baselines"]["groups"], ["G0_cot", "G0_direct", "G1"])
        self.assertTrue(res["unmatched_efficiency_baselines"]["exempt_from_5pct_and_api_match"])

        # Fixed metadata mismatch on G0_direct must STILL raise BudgetConditionMismatchError
        bad_meta = dict(seven_groups)
        bad_meta["G0_direct"] = _make_budget_entry(input_tokens=300, history_reinjection_tokens=0, delib=0, final=250, api_calls=1, temperature=0.9)
        with self.assertRaises(token_budget_checker.BudgetConditionMismatchError):
            token_budget_checker.audit_task_budget("T01_bad_meta", bad_meta, require_unmatched_baselines=True)

        # Missing estimated_cost_usd must raise TokenBudgetError
        no_cost = dict(seven_groups)
        no_cost["G3"] = dict(seven_groups["G3"])
        del no_cost["G3"]["estimated_cost_usd"]
        with self.assertRaises(token_budget_checker.TokenBudgetError):
            token_budget_checker.audit_task_budget("T01_no_cost", no_cost)


class TestTaskValidatorBlocker02(unittest.TestCase):
    def _make_valid_12_tasks(self) -> dict:
        cats = [
            ("empirical_anatomy", "numeric_match"),
            ("logic_trap", "auto_verify"),
            ("structural_discovery", "unseen_prediction"),
            ("lightweight_implementation", "hidden_tests"),
        ]
        tasks = []
        idx = 1
        for cat, metric in cats:
            for k in range(3):
                tasks.append(
                    {
                        "task_id": f"T{idx:02d}_{cat[:3]}_{k}",
                        "category": cat,
                        "is_clean_control": (k == 0),
                        "author_source": "external_unseen" if (k < 2) else "internal",
                        "primary_objective_metric": metric,
                    }
                )
                idx += 1
        return {"tasks": tasks}

    def test_valid_suite_passes_and_insufficient_suites_fail(self) -> None:
        rep = task_validator.validate_task_suite(self._make_valid_12_tasks())
        self.assertTrue(rep["passed"], msg=str(rep))

        low_ext = self._make_valid_12_tasks()
        for t in low_ext["tasks"]:
            t["author_source"] = "internal"
        self.assertFalse(task_validator.validate_task_suite(low_ext)["passed"])


class TestScoringAggregatorPlanAAndFixes(unittest.TestCase):
    def _build_plan_a_unit(
        self,
        task_id: str,
        rep_id: str,
        commit_sha: str,
        pre_lock: dict,
        g_obj: dict,
        g_sec_axis: dict,
        g_resources: dict,
        perfect_guesses: bool = False,
    ) -> dict:
        blinded_outputs = {
            g: SAMPLE_CLEAN_RESPONSE + f"\n補足バリエーション {idx}。"
            for idx, g in enumerate(("G2", "G3", "G4", "G5"), start=1)
        }
        unit_seed = anonymizer.derive_unit_secret_seed("secret-test-key", task_id, rep_id)
        pkt, blind_key = anonymizer.build_blind_packet(task_id, blinded_outputs, seed=unit_seed, replication_id=rep_id)
        pkt_sha = pkt["packet_sha256"]
        c2g = blind_key["candidate_to_group"]

        def make_rater(panel_id: str, rater_type: str, rater_role: str, offset: float) -> dict:
            scores = {}
            guesses = {}
            for cand, grp in c2g.items():
                base = max(0.0, min(20.0, g_sec_axis[grp] + offset))
                scores[cand] = {ax: base for ax in scoring_aggregator.RUBRIC_AXES}
                guesses[cand] = grp if perfect_guesses else "G2"
            return _make_rater_payload(
                panel_id=panel_id,
                rater_type=rater_type,
                rater_role=rater_role,
                commit_sha=commit_sha,
                packet_sha=pkt_sha,
                task_id=task_id,
                rep_id=rep_id,
                scores=scores,
                guesses=guesses,
            )

        raters = [
            make_rater("neon_six_role_panel", "ai_panel", "neon", 0.5),
            make_rater("chatgpt_independent_panel", "ai_panel", "chatgpt", 0.0),
            make_rater("independent_human_rater", "human_rater", "human", -0.5),
        ]
        cand_obj = {cand: g_obj[grp] for cand, grp in c2g.items()}
        blind_agg = scoring_aggregator.aggregate_blind_raters(raters, objective_scores=cand_obj)
        baseline_objs = {g: g_obj[g] for g in ("G0_direct", "G0_cot", "G1")}
        return scoring_aggregator.unblind_results(
            blind_agg,
            blind_key,
            pre_unblind_lock=pre_lock,
            group_resources=g_resources,
            unmatched_baseline_objectives=baseline_objs,
        )

    def test_plan_a_two_tier_opt_pareto_25pct_chance_and_no_override(self) -> None:
        commit_sha = "d" * 40
        expected_tasks = ["T01_demo", "T02_demo", "T03_demo", "T04_demo"]
        expected_reps = ["rep_01", "rep_02"]
        pre_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            expected_task_ids=expected_tasks,
            expected_replication_ids=expected_reps,
            excluded_task_ids=["T04_demo"],
            bootstrap_resamples=300,
            bootstrap_seed=42,
        )
        resources = {
            "G0_direct": {"output_tokens": 250, "total_billed_tokens": 550, "estimated_cost_usd": 0.003, "elapsed_sec": 2.0},
            "G0_cot": {"output_tokens": 560, "total_billed_tokens": 880, "estimated_cost_usd": 0.006, "elapsed_sec": 4.0},
            "G1": {"output_tokens": 800, "total_billed_tokens": 1150, "estimated_cost_usd": 0.010, "elapsed_sec": 6.0},
            "G2": {"output_tokens": 1400, "total_billed_tokens": 2800, "estimated_cost_usd": 0.025, "elapsed_sec": 12.0},
            "G3": {"output_tokens": 1420, "total_billed_tokens": 2840, "estimated_cost_usd": 0.026, "elapsed_sec": 12.3},
            "G4": {"output_tokens": 1410, "total_billed_tokens": 2820, "estimated_cost_usd": 0.0255, "elapsed_sec": 12.1},
            "G5": {"output_tokens": 1415, "total_billed_tokens": 2830, "estimated_cost_usd": 0.0258, "elapsed_sec": 12.2},
        }
        units = []
        for t_idx in range(1, 5):
            tid = f"T0{t_idx}_demo"
            for r_idx in range(1, 3):
                rid = f"rep_0{r_idx}"
                if tid == "T04_demo":
                    g_obj = {g: 0.0 for g in scoring_aggregator.DEFAULT_OBJECTIVE_GROUPS}
                    g_sec = {g: 0.0 for g in scoring_aggregator.DEFAULT_BLINDED_GROUPS}
                else:
                    g_obj = {
                        "G0_direct": 0.55,
                        "G0_cot": 0.68,
                        "G1": 0.65,  # Dominated by G0_cot (lower accuracy & higher cost/tokens/time)
                        "G2": 0.72,
                        "G3": 0.88,
                        "G4": 0.78,
                        "G5": 0.86,
                    }
                    g_sec = {"G2": 15.0, "G3": 17.5, "G4": 16.0, "G5": 17.4}
                units.append(
                    self._build_plan_a_unit(
                        tid, rid, commit_sha, pre_lock, g_obj, g_sec, resources, perfect_guesses=True
                    )
                )

        # FIX-01 remaining guard: Caller CANNOT override locked group sets!
        with self.assertRaises(scoring_aggregator.PreregisteredUnitSetMismatchError):
            scoring_aggregator.compute_suite_statistics(
                units, pre_lock, expected_groups=["G2", "G3", "G4", "G5"]
            )
        with self.assertRaises(scoring_aggregator.PreregisteredUnitSetMismatchError):
            scoring_aggregator.compute_suite_statistics(
                units, pre_lock, expected_blinded_groups=["G2", "G3"]
            )

        # FIX-01: Unregistered rep_99 rejected
        rogue_units = list(units[:-1])
        rogue_last = dict(units[-1])
        rogue_last["replication_id"] = "rep_99"
        rogue_units.append(rogue_last)
        with self.assertRaises(scoring_aggregator.PreregisteredUnitSetMismatchError):
            scoring_aggregator.compute_suite_statistics(rogue_units, pre_lock)

        # FIX-03: Swapping lock (no exclusions or different commit) rejected
        no_excl_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            expected_task_ids=expected_tasks,
            expected_replication_ids=expected_reps,
            excluded_task_ids=[],
            bootstrap_resamples=300,
        )
        with self.assertRaises(scoring_aggregator.UnblindLockBindingError):
            scoring_aggregator.compute_suite_statistics(units, no_excl_lock)

        # Imputing Secondary score for G0_direct must be rejected
        imputed_units = list(units)
        bad_u = dict(units[0])
        bad_groups = dict(bad_u["groups"])
        bad_g0 = dict(bad_groups["G0_direct"])
        bad_g0["secondary_consensus_total"] = 75.0
        bad_groups["G0_direct"] = bad_g0
        bad_u["groups"] = bad_groups
        imputed_units[0] = bad_u
        with self.assertRaises(scoring_aggregator.ScoringAggregationError):
            scoring_aggregator.compute_suite_statistics(imputed_units, pre_lock)

        # Valid Plan A run
        stats = scoring_aggregator.compute_suite_statistics(units, pre_lock)
        self.assertEqual(stats["task_count"], 3)
        self.assertEqual(len(stats["evaluation_tiers"]["objective_groups"]), 7)
        self.assertEqual(len(stats["evaluation_tiers"]["blinded_subjective_groups"]), 4)

        # Primary comparisons include G3-G2, G3-G5, G5-G2, G3-G4, and Exploratory ROI (G3-G0_direct/G0_cot/G1)
        p_comps = stats["primary_outcome"]["comparisons"]
        for key in ("G3_minus_G2", "G3_minus_G5", "G5_minus_G2", "G3_minus_G4", "G3_minus_G0_direct", "G3_minus_G0_cot", "G3_minus_G1"):
            self.assertIn(key, p_comps)
        self.assertAlmostEqual(p_comps["G3_minus_G0_direct"]["mean_diff"], 0.33, places=5)

        # Secondary comparisons cover ONLY blinded 4 groups
        s_comps = stats["secondary_outcome"]["comparisons"]
        self.assertEqual(set(s_comps.keys()), {"G3_minus_G2", "G3_minus_G5", "G5_minus_G2", "G3_minus_G4"})

        # 4-group Blinding Integrity Guess Test: chance_level == 0.25, perfect guesses -> BLINDING_LEAK_WARNING
        g_overall = stats["blinding_integrity_guess_audit"]["overall"]
        self.assertEqual(g_overall["chance_level"], 0.25)
        self.assertEqual(g_overall["status"], "BLINDING_LEAK_WARNING")
        self.assertGreater(g_overall["wilson_ci_95"]["lower"], 0.25)

        # ROI: OPT computed for all 7 groups; QPT None for G0/G1; Pareto Frontier excludes dominated G1
        profiles = stats["roi_and_pareto"]["group_profiles"]
        self.assertIsNotNone(profiles["G0_direct"]["opt_primary"])
        self.assertIsNone(profiles["G0_direct"]["qpt_auxiliary"])
        self.assertIsNotNone(profiles["G3"]["qpt_auxiliary"])

        cost_frontier = stats["roi_and_pareto"]["pareto_frontiers"]["accuracy_vs_cost_usd"]
        self.assertIn("G0_direct", cost_frontier["pareto_frontier_groups"])
        self.assertIn("G0_cot", cost_frontier["pareto_frontier_groups"])
        self.assertIn("G3", cost_frontier["pareto_frontier_groups"])
        self.assertNotIn("G1", cost_frontier["pareto_frontier_groups"])
        self.assertIn("G0_cot", cost_frontier["dominated_groups"]["G1"])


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
            self.assertFalse(manifest_audit.audit_ast_asserts(tmp_root)["passed"])
            self.assertFalse(manifest_audit.verify_manifest(tmp_root)["passed"])

            (tmp_root / "paper.tex").write_text("% forbidden\n", encoding="utf-8")
            (tmp_root / "paper.pdf").write_bytes(b"%PDF-1.4\n")
            self.assertEqual(manifest_audit.audit_forbidden_artifacts(tmp_root)["forbidden_count"], 2)

    def test_tasks_schema_plan_a_fields(self) -> None:
        schema_path = REPO_ROOT / "benchmarks" / "tasks_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        pilot_props = schema["properties"]["pilot_design"]["properties"]
        self.assertEqual(
            pilot_props["objective_groups"]["items"]["enum"],
            ["G0_direct", "G0_cot", "G1", "G2", "G3", "G4", "G5"],
        )
        self.assertEqual(
            pilot_props["blinded_groups"]["items"]["enum"],
            ["G2", "G3", "G4", "G5"],
        )


if __name__ == "__main__":
    unittest.main()
