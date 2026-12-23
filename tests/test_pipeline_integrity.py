"""Comprehensive integrity & 60-unit Plan A regression test suite (Commit 6 / C5-FIX-01..06 & C1-A..C).

Includes a full synthetic PLAN_A_PILOT_V1 fixture (12 tasks x 5 replications = 60 units,
420 objective records, 240 blinded responses, 720 evaluation records) verifying all 10
mandatory regression tests:
1. High-cost 1-record cost omission attempting Pareto reversal -> rejected (C5-FIX-03)
2. G0 deletion, G0 logical_turns != 1 / api_calls=99, duplicate budget records -> rejected (C5-FIX-01)
3. secondary_by_rater injection on unblinded group, 1-unit missing guess audit -> rejected (C5-FIX-02)
4. 10,000-iter within-packet permutation test reproducibility & G3-specific metrics (C5-FIX-02)
5. Infinity/NaN, contradictory total_billed_tokens, objective=2.0 -> rejected (C5-FIX-03)
6. Unequal replications after unit exclusions -> exact task-equal weighting (C5-FIX-04)
7. Leading spaces on opening fence & trailing spaces on closing fence verbatim match (C5-FIX-06)
8. SHA256_DOMAIN_NONCE_RAW_BYTES seal/reveal/tamper & two-stage lock mismatch (C1-A)
9. 3-tier authoring (external 6 / chatgpt 3 / neon 3) & cross-allocation validation (C1-B)
10. Claude audit_only score injection into main 3-rater aggregation -> rejected (C1-C)

Uses unittest.TestCase assertion methods exclusively so AST assert == 0 holds across 100% of files.
"""

from __future__ import annotations

import copy
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from colab import colab_verify_pilot
from src import (
    anonymizer,
    manifest_audit,
    prompt_builder,
    scoring_aggregator,
    sealed_commitment,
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

PILOT_12_TASKS = [f"T{i:02d}_pilot" for i in range(1, 13)]
PILOT_5_REPS = ["rep_01", "rep_02", "rep_03", "rep_04", "rep_05"]


def _make_budget_entry(
    group_id: str,
    input_tokens: int = 1200,
    history_reinjection_tokens: int = 900,
    delib: int = 1000,
    final: int = 400,
    output_tokens: int | None = None,
    reasoning_tokens: int | None = 200,
    logical_turns: int | None = None,
    network_retry_count: int = 0,
    api_calls: int | None = None,
    estimated_cost_usd: float = 0.025,
    elapsed_sec: float = 12.0,
    billing_mode: str = "reasoning_billed_separately",
    invoice_reconciled: bool = False,
    temperature: float = 0.2,
) -> dict:
    turns = token_budget_checker.EXPECTED_LOGICAL_TURNS[group_id] if logical_turns is None else logical_turns
    calls = (turns + network_retry_count) if api_calls is None else api_calls
    out_tok = (delib + final) if output_tokens is None else output_tokens
    return {
        "input_tokens": input_tokens,
        "history_reinjection_tokens": history_reinjection_tokens,
        "output_tokens": out_tok,
        "reasoning_tokens": reasoning_tokens,
        "internal_deliberation_tokens": delib,
        "final_answer_tokens": final,
        "logical_turns": turns,
        "network_retry_count": network_retry_count,
        "api_calls": calls,
        "estimated_cost_usd": estimated_cost_usd,
        "invoice_reconciled": invoice_reconciled,
        "elapsed_sec": elapsed_sec,
        "model_id": "gemini-2.5-pro",
        "reasoning_config": {"budget_mode": "fixed"},
        "temperature": temperature,
        "tool_config": "none",
        "billing_token_accounting_mode": billing_mode,
    }


def _make_full_7group_budget_unit(task_id: str, rep_id: str) -> dict:
    return {
        "task_id": task_id,
        "replication_id": rep_id,
        "groups": {
            "G0_direct": _make_budget_entry("G0_direct", input_tokens=300, history_reinjection_tokens=0, delib=0, final=250, reasoning_tokens=50, estimated_cost_usd=0.003, elapsed_sec=2.0),
            "G0_cot": _make_budget_entry("G0_cot", input_tokens=320, history_reinjection_tokens=0, delib=300, final=260, reasoning_tokens=80, estimated_cost_usd=0.006, elapsed_sec=4.0),
            "G1": _make_budget_entry("G1", input_tokens=350, history_reinjection_tokens=0, delib=500, final=300, reasoning_tokens=100, estimated_cost_usd=0.009, elapsed_sec=5.5),
            "G2": _make_budget_entry("G2", reasoning_tokens=200, estimated_cost_usd=0.025, elapsed_sec=12.0),
            "G3": _make_budget_entry("G3", reasoning_tokens=204, estimated_cost_usd=0.026, elapsed_sec=12.3),
            "G4": _make_budget_entry("G4", reasoning_tokens=202, estimated_cost_usd=0.0255, elapsed_sec=12.1),
            "G5": _make_budget_entry("G5", reasoning_tokens=203, estimated_cost_usd=0.0258, elapsed_sec=12.2),
        },
    }


def _build_synthetic_60_units(
    commit_sha: str,
    prereg_lock: dict,
    pre_lock: dict,
    perfect_guesses: bool = False,
) -> list[dict]:
    """Build a complete synthetic 60-unit (420 objective, 240 blinded, 720 eval) dataset."""
    base_resources = {
        "G0_direct": {"output_tokens": 250, "total_billed_tokens": 550, "estimated_cost_usd": 0.003, "elapsed_sec": 2.0},
        "G0_cot": {"output_tokens": 560, "total_billed_tokens": 880, "estimated_cost_usd": 0.006, "elapsed_sec": 4.0},
        "G1": {"output_tokens": 800, "total_billed_tokens": 1150, "estimated_cost_usd": 0.010, "elapsed_sec": 6.0},
        "G2": {"output_tokens": 1400, "total_billed_tokens": 2800, "estimated_cost_usd": 0.025, "elapsed_sec": 12.0},
        "G3": {"output_tokens": 1420, "total_billed_tokens": 2840, "estimated_cost_usd": 0.026, "elapsed_sec": 12.3},
        "G4": {"output_tokens": 1410, "total_billed_tokens": 2820, "estimated_cost_usd": 0.0255, "elapsed_sec": 12.1},
        "G5": {"output_tokens": 1415, "total_billed_tokens": 2830, "estimated_cost_usd": 0.0258, "elapsed_sec": 12.2},
    }
    g_obj = {
        "G0_direct": 0.55,
        "G0_cot": 0.68,
        "G1": 0.65,
        "G2": 0.72,
        "G3": 0.88,
        "G4": 0.78,
        "G5": 0.86,
    }
    g_sec = {"G2": 15.0, "G3": 17.5, "G4": 16.0, "G5": 17.4}

    blinded_outputs = {
        g: SAMPLE_CLEAN_RESPONSE + f"\n補足バリエーション {idx}。"
        for idx, g in enumerate(("G2", "G3", "G4", "G5"), start=1)
    }

    units: list[dict] = []
    for tid in PILOT_12_TASKS:
        for rid in PILOT_5_REPS:
            unit_seed = anonymizer.derive_unit_secret_seed("pilot-secret", tid, rid)
            pkt, blind_key = anonymizer.build_blind_packet(tid, blinded_outputs, seed=unit_seed, replication_id=rid)
            pkt_sha = pkt["packet_sha256"]
            c2g = blind_key["candidate_to_group"]

            raters = []
            for panel_id, rtype, rrole, off in (
                ("neon_six_role_panel", "ai_panel", "neon", 0.4),
                ("chatgpt_independent_panel", "ai_panel", "chatgpt", 0.0),
                ("independent_human_rater", "human_rater", "human", -0.4),
            ):
                scores = {
                    cand: {ax: g_sec[grp] + off for ax in scoring_aggregator.RUBRIC_AXES}
                    for cand, grp in c2g.items()
                }
                guesses = {
                    cand: (grp if perfect_guesses else "G2")
                    for cand, grp in c2g.items()
                }
                raw_hash = scoring_aggregator.compute_raw_scores_sha256(
                    panel_id, commit_sha, tid, rid, scores, packet_sha256=pkt_sha
                )
                raters.append(
                    {
                        "panel_id": panel_id,
                        "rater_type": rtype,
                        "rater_role": rrole,
                        "target_commit_sha": commit_sha,
                        "packet_sha256": pkt_sha,
                        "task_id": tid,
                        "replication_id": rid,
                        "scores": scores,
                        "raw_scores_sha256": raw_hash,
                        "group_guesses": guesses,
                    }
                )

            cand_obj = {cand: g_obj[grp] for cand, grp in c2g.items()}
            blind_agg = scoring_aggregator.aggregate_blind_raters(raters, objective_scores=cand_obj)
            baseline_objs = {g: g_obj[g] for g in ("G0_direct", "G0_cot", "G1")}
            unit_res = copy.deepcopy(base_resources)
            # Make T01_pilot rep_01..rep_02 higher cost for G3 to test unequal-rep task-equal weighting
            if tid == "T01_pilot":
                unit_res["G3"]["estimated_cost_usd"] = 0.050 if rid in ("rep_01", "rep_02") else 0.020

            units.append(
                scoring_aggregator.unblind_results(
                    blind_agg,
                    blind_key,
                    pre_unblind_lock=pre_lock,
                    group_resources=unit_res,
                    unmatched_baseline_objectives=baseline_objs,
                    preregistration_lock=prereg_lock,
                )
            )
    return units


class TestC5Fix01BudgetCompletenessAndTurns(unittest.TestCase):
    def test_60_unit_420_record_budget_pass_and_rejections(self) -> None:
        suite = [_make_full_7group_budget_unit(t, r) for t in PILOT_12_TASKS for r in PILOT_5_REPS]
        rep = token_budget_checker.audit_suite_budget(suite)
        self.assertEqual(rep["overall_status"], "PASS")
        self.assertEqual(rep["unit_count"], 60)
        self.assertEqual(rep["total_resource_records"], 420)

        # (2a) Deleting G0 groups must fail (default require_unmatched_baselines=True)
        no_g0 = copy.deepcopy(suite)
        del no_g0[0]["groups"]["G0_direct"]
        del no_g0[0]["groups"]["G0_cot"]
        with self.assertRaises(token_budget_checker.TokenBudgetError):
            token_budget_checker.audit_suite_budget(no_g0)

        # (2b) G0 with logical_turns != 1 or api_calls=99 must fail
        bad_turns = copy.deepcopy(suite)
        bad_turns[0]["groups"]["G0_direct"]["logical_turns"] = 4
        bad_turns[0]["groups"]["G0_direct"]["api_calls"] = 4
        with self.assertRaises(token_budget_checker.LogicalTurnsViolationError):
            token_budget_checker.audit_suite_budget(bad_turns)

        bad_calls = copy.deepcopy(suite)
        bad_calls[0]["groups"]["G0_direct"]["api_calls"] = 99
        with self.assertRaises(token_budget_checker.LogicalTurnsViolationError):
            token_budget_checker.audit_suite_budget(bad_calls)

        # (2c) Duplicate unit submission must fail
        with self.assertRaises(token_budget_checker.DuplicateBudgetRecordError):
            token_budget_checker.audit_suite_budget(suite + [suite[0]])

        # (2d) Missing replication_id must fail
        missing_rep = copy.deepcopy(suite)
        del missing_rep[0]["replication_id"]
        with self.assertRaises(token_budget_checker.TokenBudgetError):
            token_budget_checker.audit_suite_budget(missing_rep)


class TestC5Fix06FullFenceVerbatim(unittest.TestCase):
    def test_leading_opening_fence_and_trailing_closing_fence_spaces_verbatim(self) -> None:
        # (7) Leading spaces on opening fence + internal CRLF + triple newlines + trailing spaces on closing fence
        verbatim_block = (
            "   ```python\r\n"
            'S = """a   \r\n'
            "\r\n"
            "\r\n"
            'b"""\r\n'
            "   ```   "
        )
        raw = (
            "Turn 1: 本文は保持される。\r\n\r\n\r\n"
            "## 検証手順・実装\r\n"
            f"{verbatim_block}\r\n"
        )
        cleaned = anonymizer.anonymize_single_response(raw, candidate_label="CAND_1")
        self.assertEqual(anonymizer.detect_leakage(cleaned), [])
        self.assertIn(verbatim_block.encode("utf-8"), cleaned.encode("utf-8"))


class TestC1ASealedCommitmentAndTwoStageLock(unittest.TestCase):
    def test_seal_reveal_tamper_and_two_stage_lock_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            f1 = tmp_dir / "task_01.json"
            f1.write_bytes(b'{"task": "secret_01"}\n')
            specs = [{"relative_path": "task_01.json", "author_source": "external", "is_clean_control": True}]

            pub, priv = sealed_commitment.create_sealed_manifests(specs, base_dir=tmp_dir)
            # Public manifest must NOT expose filename or author_source
            self.assertNotIn("task_01.json", json.dumps(pub))
            self.assertNotIn("external", json.dumps(pub))
            self.assertEqual(pub["artifacts"][0]["artifact_id"], "A0001")

            ok_rep = sealed_commitment.verify_reveal(pub, priv, base_dir=tmp_dir)
            self.assertTrue(ok_rep["passed"])

            # Tamper revealed file -> must fail!
            f1.write_bytes(b'{"task": "tampered"}\n')
            bad_rep = sealed_commitment.verify_reveal(pub, priv, base_dir=tmp_dir)
            self.assertFalse(bad_rep["passed"])

            # Two-stage lock reference mismatch must fail
            commit_sha = "a" * 40
            prereg = scoring_aggregator.create_preregistration_lock(
                target_commit_sha=commit_sha,
                public_sealed_manifest_sha256=pub["public_manifest_sha256"],
                expected_task_ids=PILOT_12_TASKS,
            )
            wrong_pre = scoring_aggregator.create_pre_unblind_lock(
                target_commit_sha=commit_sha,
                expected_task_ids=PILOT_12_TASKS,
                preregistration_lock_sha256="0" * 64,
            )
            with self.assertRaises(scoring_aggregator.PreUnblindLockError):
                scoring_aggregator.verify_pre_unblind_lock(wrong_pre, preregistration_lock=prereg)

            # PLAN_A_PILOT_V1 profile rejects 4-group-only objective lock
            with self.assertRaises(scoring_aggregator.PreregisteredUnitSetMismatchError):
                scoring_aggregator.create_pre_unblind_lock(
                    target_commit_sha=commit_sha,
                    expected_task_ids=PILOT_12_TASKS,
                    preregistration_lock_sha256=prereg["preregistration_lock_sha256"],
                    profile_id="PLAN_A_PILOT_V1",
                    expected_objective_groups=["G2", "G3", "G4", "G5"],
                )


class TestC1BThreeTierCrossAllocation(unittest.TestCase):
    def _make_valid_3tier_12_tasks(self) -> dict:
        # 4 categories x 3 tasks = 12:
        # external=6 (all 4 cats, 2 clean), chatgpt=3 (3 cats, 1 clean), neon=3 (3 cats, 1 clean)
        spec = [
            ("empirical_anatomy", "numeric_match", "external", True),
            ("empirical_anatomy", "numeric_match", "external", False),
            ("empirical_anatomy", "numeric_match", "chatgpt", False),
            ("logic_trap", "auto_verify", "external", False),
            ("logic_trap", "auto_verify", "chatgpt", True),
            ("logic_trap", "auto_verify", "neon", False),
            ("structural_discovery", "unseen_prediction", "external", False),
            ("structural_discovery", "unseen_prediction", "chatgpt", False),
            ("structural_discovery", "unseen_prediction", "neon", True),
            ("lightweight_implementation", "hidden_tests", "external", True),
            ("lightweight_implementation", "hidden_tests", "external", False),
            ("lightweight_implementation", "hidden_tests", "neon", False),
        ]
        tasks = []
        for idx, (cat, metric, src, clean) in enumerate(spec, start=1):
            tasks.append(
                {
                    "task_id": f"T{idx:02d}_{cat[:3]}",
                    "category": cat,
                    "is_clean_control": clean,
                    "author_source": src,
                    "previously_used_in_project": False,
                    "model_training_exposure": "unknown",
                    "source_family_id": f"FAM_{idx:02d}",
                    "selection_rank": idx,
                    "primary_objective_metric": metric,
                }
            )
        return {"tasks": tasks}

    def test_valid_3tier_passes_and_imbalanced_fails(self) -> None:
        valid = self._make_valid_3tier_12_tasks()
        rep = task_validator.validate_task_suite(valid)
        self.assertTrue(rep["passed"], msg=str(rep))
        self.assertEqual(rep["author_sources"]["external"]["task_count"], 6)
        self.assertEqual(rep["author_sources"]["chatgpt"]["task_count"], 3)
        self.assertEqual(rep["author_sources"]["neon"]["task_count"], 3)

        # Concentrate all chatgpt clean controls wrongly or break dispersion -> fail
        broken = copy.deepcopy(valid)
        broken["tasks"][4]["author_source"] = "external"
        self.assertFalse(task_validator.validate_task_suite(broken)["passed"])


class TestC1CClaudeAuditOnlyRejection(unittest.TestCase):
    def test_claude_audit_only_score_rejected_from_main_aggregation(self) -> None:
        commit_sha = "b" * 40
        pkt_sha = "c" * 64
        scores = {f"CAND_{i}": {ax: 15.0 for ax in scoring_aggregator.RUBRIC_AXES} for i in range(1, 5)}
        guesses = {f"CAND_{i}": f"G{i+1}" for i in range(1, 5)}

        def mk(pid: str, rtype: str, rrole: str, mode: str | None = None) -> dict:
            h = scoring_aggregator.compute_raw_scores_sha256(pid, commit_sha, "T01", "rep_01", scores, pkt_sha)
            d = {
                "panel_id": pid,
                "rater_type": rtype,
                "rater_role": rrole,
                "target_commit_sha": commit_sha,
                "packet_sha256": pkt_sha,
                "task_id": "T01",
                "replication_id": "rep_01",
                "scores": scores,
                "raw_scores_sha256": h,
                "group_guesses": guesses,
            }
            if mode is not None:
                d["record_mode"] = mode
            return d

        r_h = mk("independent_human_rater", "human_rater", "human")
        r_n = mk("neon_panel", "ai_panel", "neon")
        r_c = mk("claude_spot_auditor", "ai_panel", "claude", mode="audit_only")
        with self.assertRaises(scoring_aggregator.AuditOnlyContaminationError):
            scoring_aggregator.aggregate_blind_raters([r_h, r_n, r_c])


class TestFull60UnitPlanAScoringAndRegressions(unittest.TestCase):
    def test_60_unit_420_record_720_eval_regressions(self) -> None:
        commit_sha = "d" * 40
        prereg = scoring_aggregator.create_preregistration_lock(
            target_commit_sha=commit_sha,
            public_sealed_manifest_sha256="e" * 64,
            expected_task_ids=PILOT_12_TASKS,
            bootstrap_resamples=200,
            permutation_iterations=10000,
        )
        # Exclude 2 replications of T01_pilot to test unequal-replication task-equal weighting (C5-FIX-04)
        pre_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            expected_task_ids=PILOT_12_TASKS,
            preregistration_lock_sha256=prereg["preregistration_lock_sha256"],
            excluded_units=["T01_pilot::rep_01", "T01_pilot::rep_02"],
            bootstrap_resamples=200,
            permutation_iterations=10000,
            permutation_seed=777,
        )
        units = _build_synthetic_60_units(commit_sha, prereg, pre_lock, perfect_guesses=True)
        self.assertEqual(len(units), 60)

        # (1) High-cost 1-record cost omission attempting Pareto reversal -> rejected! (C5-FIX-03)
        missing_cost = copy.deepcopy(units)
        missing_cost[0]["groups"]["G3"]["estimated_cost_usd"] = None
        with self.assertRaises(scoring_aggregator.MissingScoreError):
            scoring_aggregator.compute_suite_statistics(missing_cost, pre_lock, preregistration_lock=prereg)

        # (3a) secondary_by_rater injection alone on unblinded baseline -> rejected! (C5-FIX-02)
        leaked_sec = copy.deepcopy(units)
        leaked_sec[0]["groups"]["G0_direct"]["secondary_by_rater"] = {"neon": 80.0}
        with self.assertRaises(scoring_aggregator.ScoringAggregationError):
            scoring_aggregator.compute_suite_statistics(leaked_sec, pre_lock, preregistration_lock=prereg)

        # (3b) Dropping blinding_integrity_guess_audit on 1 of 60 units -> rejected! (C5-FIX-02)
        missing_guess = copy.deepcopy(units)
        del missing_guess[10]["blinding_integrity_guess_audit"]
        with self.assertRaises(scoring_aggregator.MissingGroupGuessError):
            scoring_aggregator.compute_suite_statistics(missing_guess, pre_lock, preregistration_lock=prereg)

        # (5a) Infinity / NaN rejected! (C5-FIX-03)
        inf_cost = copy.deepcopy(units)
        inf_cost[2]["groups"]["G2"]["estimated_cost_usd"] = math.inf
        with self.assertRaises(scoring_aggregator.MissingScoreError):
            scoring_aggregator.compute_suite_statistics(inf_cost, pre_lock, preregistration_lock=prereg)

        # (5b) Contradictory total_billed_tokens < output_tokens rejected! (C5-FIX-03)
        bad_tok = copy.deepcopy(units)
        bad_tok[3]["groups"]["G3"]["total_billed_tokens"] = 100
        with self.assertRaises(scoring_aggregator.ScoringAggregationError):
            scoring_aggregator.compute_suite_statistics(bad_tok, pre_lock, preregistration_lock=prereg)

        # (5c) Objective score 2.0 out of [0, 1] rejected! (C5-FIX-03)
        bad_obj = copy.deepcopy(units)
        bad_obj[4]["groups"]["G3"]["primary_objective_score"] = 2.0
        with self.assertRaises(scoring_aggregator.ScoringAggregationError):
            scoring_aggregator.compute_suite_statistics(bad_obj, pre_lock, preregistration_lock=prereg)

        # Full valid 60-unit Plan A run
        stats1 = scoring_aggregator.compute_suite_statistics(units, pre_lock, preregistration_lock=prereg)
        stats2 = scoring_aggregator.compute_suite_statistics(units, pre_lock, preregistration_lock=prereg)
        self.assertEqual(stats1["pre_exclusion_eval_records"], 720)
        self.assertEqual(stats1["included_unit_count"], 58)
        self.assertEqual(stats1["included_eval_records"], 58 * 12)

        # (4) 10,000-iter within-packet permutation test reproducibility & G3-specific metrics
        perm1 = stats1["blinding_integrity_guess_audit"]["formal_within_packet_permutation_test"]
        perm2 = stats2["blinding_integrity_guess_audit"]["formal_within_packet_permutation_test"]
        self.assertEqual(perm1, perm2)
        self.assertEqual(perm1["n_permutations"], 10000)
        self.assertAlmostEqual(perm1["g3_specific"]["precision"], 1.0, places=5)
        self.assertAlmostEqual(perm1["g3_specific"]["recall"], 1.0, places=5)
        self.assertLess(perm1["overall"]["one_sided_p_value"], 0.001)

        # (6) Task-equal weighting check for G3 cost after excluding T01 rep_01 & rep_02:
        # T01 remaining 3 reps each cost 0.020 -> task mean 0.020; other 11 tasks each cost 0.026 ->
        # task-equal mean = (0.020 + 11 * 0.026) / 12 = 0.0255 exactly!
        g3_prof = stats1["roi_and_pareto"]["group_profiles"]["G3"]
        self.assertAlmostEqual(g3_prof["mean_cost_usd"], (0.020 + 11 * 0.026) / 12.0, places=7)
        self.assertGreater(g3_prof["raw_total_cost_usd_all_submitted"], g3_prof["raw_total_cost_usd_included"])
        self.assertTrue(
            stats1["roi_and_pareto"]["two_dimensional_pareto_frontiers"]["accuracy_vs_cost_usd_2d"]["dominance_computed_unrounded"]
        )


class TestC1DColabCleanRoomVerifier(unittest.TestCase):
    def test_seal_audit_run_and_reveal_verify_modes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed_mock"
            # Build a valid 12-task 3-tier cross-allocated suite with isolated files
            spec_rows = [
                ("T01", "empirical_anatomy", "numeric_match", "external", True, "external_6/t01.json"),
                ("T02", "empirical_anatomy", "numeric_match", "external", False, "external_6/t02.json"),
                ("T03", "empirical_anatomy", "numeric_match", "chatgpt", False, "chatgpt_3/t03.json"),
                ("T04", "logic_trap", "auto_verify", "external", True, "external_6/t04.json"),
                ("T05", "logic_trap", "auto_verify", "external", False, "external_6/t05.json"),
                ("T06", "logic_trap", "auto_verify", "neon", False, "neon_3/t06.json"),
                ("T07", "structural_discovery", "unseen_prediction", "external", False, "external_6/t07.json"),
                ("T08", "structural_discovery", "unseen_prediction", "chatgpt", True, "chatgpt_3/t08.json"),
                ("T09", "structural_discovery", "unseen_prediction", "neon", False, "neon_3/t09.json"),
                ("T10", "lightweight_implementation", "hidden_tests", "external", False, "external_6/t10.json"),
                ("T11", "lightweight_implementation", "hidden_tests", "chatgpt", False, "chatgpt_3/t11.json"),
                ("T12", "lightweight_implementation", "hidden_tests", "neon", True, "neon_3/t12.json"),
            ]
            tasks = []
            for rank, (tid, cat, metric, src, is_clean, rel_path) in enumerate(spec_rows, start=1):
                fpath = sealed_dir / rel_path
                fpath.parent.mkdir(parents=True, exist_ok=True)
                fpath.write_bytes(f'{{"task_id": "{tid}", "clean": {str(is_clean).lower()}}}\n'.encode("utf-8"))
                tasks.append(
                    {
                        "task_id": tid,
                        "category": cat,
                        "primary_objective_metric": metric,
                        "author_source": src,
                        "is_clean_control": is_clean,
                        "previously_used_in_project": False,
                        "model_training_exposure": "unknown",
                        "source_family_id": f"fam_{tid}",
                        "selection_rank": rank,
                        "artifact_relative_path": rel_path,
                    }
                )

            suite_path = sealed_dir / "pilot_tasks_suite.json"
            suite_path.write_bytes((json.dumps({"tasks": tasks}, indent=2) + "\n").encode("utf-8"))
            pub_out = root / "public" / "preregistered_sealed_hashes.json"
            priv_out = sealed_dir / "private_sealed_manifest.json"

            # 1. --mode seal (valid)
            seal_rep = colab_verify_pilot.run_seal_mode(
                sealed_dir=sealed_dir,
                suite_path=suite_path,
                public_out=pub_out,
                private_out=priv_out,
            )
            self.assertTrue(seal_rep["passed"], msg=str(seal_rep))
            self.assertEqual(seal_rep["artifact_count"], 12)
            pub_data = json.loads(pub_out.read_text(encoding="utf-8"))
            self.assertEqual(set(pub_data["artifacts"][0].keys()), {"artifact_id", "commitment_sha256"})

            # 2. --mode reveal-verify with matching preregistration_lock.json
            commit_sha = "f" * 40
            prereg = scoring_aggregator.create_preregistration_lock(
                target_commit_sha=commit_sha,
                public_sealed_manifest_sha256=seal_rep["public_manifest_sha256"],
                expected_task_ids=PILOT_12_TASKS,
                bootstrap_resamples=100,
                permutation_iterations=10000,
            )
            prereg_path = root / "preregistration_lock.json"
            prereg_path.write_bytes((json.dumps(prereg, indent=2) + "\n").encode("utf-8"))

            rev_ok = colab_verify_pilot.run_reveal_verify_mode(
                sealed_dir=sealed_dir,
                public_manifest_path=pub_out,
                private_manifest_path=priv_out,
                prereg_lock_path=prereg_path,
            )
            self.assertTrue(rev_ok["passed"], msg=str(rev_ok))
            self.assertTrue(rev_ok["prereg_lock_match"])

            # Tamper 1 sealed artifact -> reveal-verify must FAIL
            (sealed_dir / "external_6/t01.json").write_bytes(b'{"tampered": true}\n')
            rev_bad = colab_verify_pilot.run_reveal_verify_mode(
                sealed_dir=sealed_dir,
                public_manifest_path=pub_out,
                private_manifest_path=priv_out,
                prereg_lock_path=prereg_path,
            )
            self.assertFalse(rev_bad["passed"])

            # 3. --mode audit-run on full 60-unit / 420-record / 720-eval synthetic bundle
            pre_lock = scoring_aggregator.create_pre_unblind_lock(
                target_commit_sha=commit_sha,
                expected_task_ids=PILOT_12_TASKS,
                preregistration_lock_sha256=prereg["preregistration_lock_sha256"],
                bootstrap_resamples=100,
                permutation_iterations=10000,
                permutation_seed=123,
            )
            pre_lock_path = root / "pre_unblind_lock.json"
            pre_lock_path.write_bytes((json.dumps(pre_lock, indent=2) + "\n").encode("utf-8"))

            budget_units = [
                _make_full_7group_budget_unit(tid, rid)
                for tid in PILOT_12_TASKS
                for rid in PILOT_5_REPS
            ]
            budget_path = root / "budget_420.json"
            budget_path.write_bytes((json.dumps({"units": budget_units}) + "\n").encode("utf-8"))

            unblinded_units = _build_synthetic_60_units(commit_sha, prereg, pre_lock, perfect_guesses=False)
            units_path = root / "unblinded_60.json"
            units_path.write_bytes((json.dumps({"units": unblinded_units}) + "\n").encode("utf-8"))

            audit_rep = colab_verify_pilot.run_audit_run_mode(
                budget_path=budget_path,
                unblinded_units_path=units_path,
                pre_unblind_lock_path=pre_lock_path,
                prereg_lock_path=prereg_path,
                repo_root=None,
            )
            self.assertTrue(audit_rep["passed"], msg=str(audit_rep.get("errors")))
            self.assertEqual(audit_rep["budget_audit"]["total_resource_records"], 420)
            self.assertEqual(audit_rep["scoring_audit"]["pre_exclusion_eval_records"], 720)


class TestManifestPromptAndScientificGuards(unittest.TestCase):
    def test_prompt_parity_and_live_repository_audit(self) -> None:
        self.assertTrue(prompt_builder.verify_g3_g5_parity(REPO_ROOT)["passed"])
        report = manifest_audit.run_full_audit(REPO_ROOT)
        self.assertTrue(report["ast_assert_audit"]["passed"], msg=str(report["ast_assert_audit"]))
        self.assertEqual(report["ast_assert_audit"]["assert_count"], 0)
        self.assertTrue(report["forbidden_artifact_audit"]["passed"], msg=str(report["forbidden_artifact_audit"]))
        self.assertEqual(report["forbidden_artifact_audit"]["forbidden_count"], 0)
        self.assertTrue(report["sha256_manifest_audit"]["passed"], msg=str(report["sha256_manifest_audit"]))


if __name__ == "__main__":
    unittest.main()
