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


def _make_rater_payload_legacy(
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
        three_groups = {g: SAMPLE_CLEAN_RESPONSE for g in ("G2", "G3", "G4")}
        with self.assertRaises(anonymizer.IncompleteGroupSetError):
            anonymizer.build_blind_packet("T01_demo", three_groups, seed="sec-01", replication_id="rep_01")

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
            "G2": _make_budget_entry("G2", input_tokens=1200, delib=1000, final=400, reasoning_tokens=200),
            "G3": _make_budget_entry(
                "G3",
                input_tokens=100000,
                delib=1000,
                final=400,
                reasoning_tokens=20000,
                network_retry_count=36,
                api_calls=40,
            ),
            "G4": _make_budget_entry("G4", input_tokens=1200, delib=1000, final=400, reasoning_tokens=200),
            "G5": _make_budget_entry("G5", input_tokens=1200, delib=1000, final=400, reasoning_tokens=200),
        }
        res = token_budget_checker.audit_task_budget(
            "T01_loophole", loophole_run, require_unmatched_baselines=False, replication_id="rep_01"
        )
        self.assertEqual(res["status"], "FAIL")
        self.assertEqual(res["claim_scope"], "BUDGET_AUDIT_FAILED")
        self.assertIn("API_CALL_COUNT_MISMATCH", res["violation_flags"])
        self.assertIn("INPUT_TOKENS_DRIFT_VIOLATION", res["violation_flags"])
        self.assertIn("REASONING_TOKENS_DRIFT_VIOLATION", res["violation_flags"])

    def test_unmatched_baselines_exempt_from_5pct_but_checked_for_metadata_and_cost(self) -> None:
        seven_groups = {
            "G0_direct": _make_budget_entry("G0_direct", input_tokens=300, history_reinjection_tokens=0, delib=0, final=250, reasoning_tokens=50, estimated_cost_usd=0.003, elapsed_sec=2.1),
            "G0_cot": _make_budget_entry("G0_cot", input_tokens=320, history_reinjection_tokens=0, delib=300, final=260, reasoning_tokens=80, estimated_cost_usd=0.006, elapsed_sec=4.2),
            "G1": _make_budget_entry("G1", input_tokens=350, history_reinjection_tokens=0, delib=500, final=300, reasoning_tokens=100, estimated_cost_usd=0.009, elapsed_sec=5.5),
            "G2": _make_budget_entry("G2", reasoning_tokens=200, estimated_cost_usd=0.025, elapsed_sec=12.0),
            "G3": _make_budget_entry("G3", reasoning_tokens=205, estimated_cost_usd=0.026, elapsed_sec=12.4),
            "G4": _make_budget_entry("G4", reasoning_tokens=202, estimated_cost_usd=0.0255, elapsed_sec=12.1),
            "G5": _make_budget_entry("G5", reasoning_tokens=204, estimated_cost_usd=0.0258, elapsed_sec=12.2),
        }
        res = token_budget_checker.audit_task_budget(
            "T01_plan_a", seven_groups, require_unmatched_baselines=True, replication_id="rep_01"
        )
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["claim_scope"], "Compute-Matched-Eligible")
        self.assertEqual(res["unmatched_efficiency_baselines"]["groups"], ["G0_cot", "G0_direct", "G1"])
        self.assertTrue(res["unmatched_efficiency_baselines"]["exempt_from_5pct_and_api_match"])

        bad_meta = dict(seven_groups)
        bad_meta["G0_direct"] = _make_budget_entry(
            "G0_direct", input_tokens=300, history_reinjection_tokens=0, delib=0, final=250, temperature=0.9
        )
        with self.assertRaises(token_budget_checker.BudgetConditionMismatchError):
            token_budget_checker.audit_task_budget(
                "T01_bad_meta", bad_meta, require_unmatched_baselines=True, replication_id="rep_01"
            )

        no_cost = dict(seven_groups)
        no_cost["G3"] = dict(seven_groups["G3"])
        del no_cost["G3"]["estimated_cost_usd"]
        with self.assertRaises(token_budget_checker.TokenBudgetError):
            token_budget_checker.audit_task_budget(
                "T01_no_cost", no_cost, require_unmatched_baselines=True, replication_id="rep_01"
            )


class TestTaskValidatorBlocker02(unittest.TestCase):
    def _make_valid_12_tasks(self) -> dict:
        rows = [
            ("empirical_anatomy", "numeric_match", "external", True),
            ("empirical_anatomy", "numeric_match", "external", False),
            ("empirical_anatomy", "numeric_match", "chatgpt", False),
            ("logic_trap", "auto_verify", "external", True),
            ("logic_trap", "auto_verify", "external", False),
            ("logic_trap", "auto_verify", "neon", False),
            ("structural_discovery", "unseen_prediction", "external", False),
            ("structural_discovery", "unseen_prediction", "chatgpt", True),
            ("structural_discovery", "unseen_prediction", "neon", False),
            ("lightweight_implementation", "hidden_tests", "external", False),
            ("lightweight_implementation", "hidden_tests", "chatgpt", False),
            ("lightweight_implementation", "hidden_tests", "neon", True),
        ]
        tasks = []
        for idx, (cat, metric, src, is_clean) in enumerate(rows, start=1):
            tasks.append(
                {
                    "task_id": f"T{idx:02d}_{cat[:3]}",
                    "category": cat,
                    "is_clean_control": is_clean,
                    "author_source": src,
                    "previously_used_in_project": False,
                    "model_training_exposure": "unknown",
                    "source_family_id": f"fam_{idx:02d}",
                    "selection_rank": idx,
                    "primary_objective_metric": metric,
                }
            )
        return {"tasks": tasks}

    def test_valid_suite_passes_and_insufficient_suites_fail(self) -> None:
        rep = task_validator.validate_task_suite(self._make_valid_12_tasks())
        self.assertTrue(rep["passed"], msg=str(rep))

        low_ext = self._make_valid_12_tasks()
        for t in low_ext["tasks"]:
            t["author_source"] = "chatgpt"
        self.assertFalse(task_validator.validate_task_suite(low_ext)["passed"])


class TestScoringAggregatorPlanAAndFixes(unittest.TestCase):
    def _build_plan_a_unit(
        self,
        task_id: str,
        rep_id: str,
        commit_sha: str,
        prereg_lock: dict,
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
            return _make_rater_payload_legacy(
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
            preregistration_lock=prereg_lock,
        )

    def test_plan_a_two_tier_opt_pareto_25pct_chance_and_no_override(self) -> None:
        commit_sha = "d" * 40
        expected_tasks = ["T01_demo", "T02_demo", "T03_demo", "T04_demo"]
        expected_reps = ["rep_01", "rep_02"]
        prereg = scoring_aggregator.create_preregistration_lock(
            target_commit_sha=commit_sha,
            public_sealed_manifest_sha256="e" * 64,
            expected_task_ids=expected_tasks,
            expected_replication_ids=expected_reps,
            profile_id="CUSTOM_PLAN_A_REGRESSION",
            bootstrap_resamples=300,
            bootstrap_seed=42,
            permutation_iterations=1000,
        )
        pre_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            expected_task_ids=expected_tasks,
            expected_replication_ids=expected_reps,
            preregistration_lock_sha256=prereg["preregistration_lock_sha256"],
            profile_id="CUSTOM_PLAN_A_REGRESSION",
            excluded_task_ids=["T04_demo"],
            bootstrap_resamples=300,
            bootstrap_seed=42,
            permutation_iterations=1000,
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
                        "G1": 0.65,
                        "G2": 0.72,
                        "G3": 0.88,
                        "G4": 0.78,
                        "G5": 0.86,
                    }
                    g_sec = {"G2": 15.0, "G3": 17.5, "G4": 16.0, "G5": 17.4}
                units.append(
                    self._build_plan_a_unit(
                        tid, rid, commit_sha, prereg, pre_lock, g_obj, g_sec, resources, perfect_guesses=True
                    )
                )

        # FIX-01: Caller CANNOT override locked group sets
        with self.assertRaises(scoring_aggregator.PreregisteredUnitSetMismatchError):
            scoring_aggregator.compute_suite_statistics(
                units, pre_lock, preregistration_lock=prereg, expected_groups=["G2", "G3", "G4", "G5"]
            )
        with self.assertRaises(scoring_aggregator.PreregisteredUnitSetMismatchError):
            scoring_aggregator.compute_suite_statistics(
                units, pre_lock, preregistration_lock=prereg, expected_blinded_groups=["G2", "G3"]
            )

        # FIX-01: Unregistered rep_99 rejected
        rogue_units = list(units[:-1])
        rogue_last = dict(units[-1])
        rogue_last["replication_id"] = "rep_99"
        rogue_units.append(rogue_last)
        with self.assertRaises(scoring_aggregator.PreregisteredUnitSetMismatchError):
            scoring_aggregator.compute_suite_statistics(rogue_units, pre_lock, preregistration_lock=prereg)

        # FIX-03: Swapping lock (no exclusions) rejected
        no_excl_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            expected_task_ids=expected_tasks,
            expected_replication_ids=expected_reps,
            preregistration_lock_sha256=prereg["preregistration_lock_sha256"],
            profile_id="CUSTOM_PLAN_A_REGRESSION",
            excluded_task_ids=[],
            bootstrap_resamples=300,
            permutation_iterations=1000,
        )
        with self.assertRaises(scoring_aggregator.UnblindLockBindingError):
            scoring_aggregator.compute_suite_statistics(units, no_excl_lock, preregistration_lock=prereg)

        # Imputing Secondary score for G0_direct must be rejected
        imputed_units = copy.deepcopy(units)
        imputed_units[0]["groups"]["G0_direct"]["secondary_consensus_total"] = 75.0
        with self.assertRaises(scoring_aggregator.ScoringAggregationError):
            scoring_aggregator.compute_suite_statistics(imputed_units, pre_lock, preregistration_lock=prereg)

        # Valid Plan A run
        stats = scoring_aggregator.compute_suite_statistics(units, pre_lock, preregistration_lock=prereg)
        self.assertEqual(stats["task_count"], 3)
        self.assertEqual(len(stats["evaluation_tiers"]["objective_groups"]), 7)
        self.assertEqual(len(stats["evaluation_tiers"]["blinded_subjective_groups"]), 4)

        p_comps = stats["primary_outcome"]["comparisons"]
        for key in ("G3_minus_G2", "G3_minus_G5", "G5_minus_G2", "G3_minus_G4", "G3_minus_G0_direct", "G3_minus_G0_cot", "G3_minus_G1"):
            self.assertIn(key, p_comps)
        self.assertAlmostEqual(p_comps["G3_minus_G0_direct"]["mean_diff"], 0.33, places=5)

        s_comps = stats["secondary_outcome"]["comparisons"]
        self.assertEqual(set(s_comps.keys()), {"G3_minus_G2", "G3_minus_G5", "G5_minus_G2", "G3_minus_G4"})

        g_overall = stats["blinding_integrity_guess_audit"]["operational_wilson_95ci"]["overall"]
        self.assertEqual(g_overall["chance_level"], 0.25)
        self.assertEqual(g_overall["status"], "BLINDING_LEAK_WARNING")
        self.assertGreater(g_overall["wilson_ci_95"]["lower"], 0.25)

        profiles = stats["roi_and_pareto"]["group_profiles"]
        self.assertIsNotNone(profiles["G0_direct"]["opt_primary"])
        self.assertIsNone(profiles["G0_direct"]["qpt_auxiliary"])
        self.assertIsNotNone(profiles["G3"]["qpt_auxiliary"])

        cost_frontier = stats["roi_and_pareto"]["two_dimensional_pareto_frontiers"]["accuracy_vs_cost_usd_2d"]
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
