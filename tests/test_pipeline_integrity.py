"""Integrity and regression test suite for six-role-tot-bench (Cycle 0R2).

Covers MUST-01..05 and BLOCKER-01..04:
- Shared-template G3/G5 0 non-slot diff & Instructed Allocation wording
- BLOCKER-01: Full-field 5% budget audit, exact api_calls match, accounting inequalities,
  and audit reproduction (input 1200 vs 100000, reasoning 200 vs 20000, api_calls 4 vs 40 -> FAIL)
- BLOCKER-02: Substantive task suite validator (>=50% external_unseen, >=1 clean control/category),
  duplicate unit rejection, full-pilot completeness check, Wilson 95% CI Blinding Leak Warning
- BLOCKER-03: Prefix-only stripping ('Turn 1: 重要な条件' preserves body) & fenced code block protection
- BLOCKER-04: Mandatory 3 raters (human/neon/chatgpt), mandatory raw_scores_sha256,
  mandatory packet_sha256 match, mandatory group_guesses, actual pre_unblind_lock exclusion enforcement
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


class TestAnonymizerBlocker03(unittest.TestCase):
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

    def test_prefix_only_stripping_preserves_line_body_and_code_blocks(self) -> None:
        raw = (
            "Turn 1: 重要な条件は n >= 16 である。\n"
            "Branch 2: 境界条件 n=0 では収束する。\n\n"
            "## 根拠と分析\n"
            "Expert A: 構造的不変量により上限が定まる。\n\n"
            "## 検証手順・実装\n"
            "```python\n"
            "def verify(n: int) -> bool:\n"
            "    # ## 結論 はコードコメントなので見出し分割されない\n"
            "    return n >= 16\n"
            "```\n"
        )
        cleaned = anonymizer.anonymize_single_response(raw, candidate_label="CAND_1")
        self.assertEqual(anonymizer.detect_leakage(cleaned), [])
        self.assertIn("重要な条件は n >= 16 である。", cleaned)
        self.assertIn("境界条件 n=0 では収束する。", cleaned)
        self.assertIn("構造的不変量により上限が定まる。", cleaned)
        self.assertIn("def verify(n: int) -> bool:", cleaned)
        self.assertIn("# ## 結論 はコードコメントなので見出し分割されない", cleaned)
        self.assertNotIn("Turn 1", cleaned)
        self.assertNotIn("Branch 2", cleaned)
        self.assertNotIn("Expert A", cleaned)

        # Leaked role token inside a code block must still be caught by Leakage Detector
        leaked_code = (
            "## 検証手順・実装\n"
            "```python\n"
            "# Expert A が実装\n"
            "x = 1\n"
            "```\n"
        )
        with self.assertRaises(anonymizer.LeakageDetectedError):
            anonymizer.anonymize_single_response(leaked_code, candidate_label="CAND_2")

    def test_fix02_code_block_verbatim_preservation(self) -> None:
        """FIX-02: Consecutive newlines and trailing spaces inside fenced code blocks must be preserved byte-for-byte."""
        verbatim_block = (
            "```python\n"
            'TEXT = """line1   \n'
            "\n"
            "\n"
            "line2_after_triple_newline  \n"
            '"""\n'
            "def f():   \n"
            "    return TEXT\n"
            "```"
        )
        raw = (
            "Turn 1: 重要な前提である。\n\n\n\n"
            "## 検証手順・実装\n"
            f"{verbatim_block}\n"
        )
        cleaned = anonymizer.anonymize_single_response(raw, candidate_label="CAND_3")
        self.assertEqual(anonymizer.detect_leakage(cleaned), [])
        self.assertIn("重要な前提である。", cleaned)
        # Extract the fenced code block from anonymized output and verify exact equality (==)
        start = cleaned.index("```python")
        end = cleaned.index("```", start + 9) + 3
        extracted_block = cleaned[start:end]
        self.assertEqual(extracted_block, verbatim_block)

    def test_exact_five_group_set_and_independent_secret_seeds(self) -> None:
        three_groups = {g: SAMPLE_CLEAN_RESPONSE for g in ("G1", "G2", "G3")}
        with self.assertRaises(anonymizer.IncompleteGroupSetError):
            anonymizer.build_blind_packet("T01_demo", three_groups, seed="sec-01", replication_id="rep_01")

        s1 = anonymizer.derive_unit_secret_seed("master-secret-key", "T01_demo", "rep_01")
        s2 = anonymizer.derive_unit_secret_seed("master-secret-key", "T01_demo", "rep_02")
        self.assertNotEqual(s1, s2)


class TestTokenBudgetCheckerBlocker01(unittest.TestCase):
    def test_blocker01_audit_loophole_reproduction_fails(self) -> None:
        """Exact reproduction from CYCLE_0R_PRE_EXEC_AUDIT:
        G2 (input 1200, reasoning 200, api_calls 4, internal 1000, final 400)
        vs G3 (input 100000, reasoning 20000, api_calls 40, internal 1000, final 400)
        MUST FAIL and be downgraded to BUDGET_AUDIT_FAILED.
        """
        loophole_run = {
            "G2": _make_budget_entry(input_tokens=1200, history_reinjection_tokens=900, delib=1000, final=400, reasoning_tokens=200, api_calls=4),
            "G3": _make_budget_entry(input_tokens=100000, history_reinjection_tokens=900, delib=1000, final=400, reasoning_tokens=20000, api_calls=40),
            "G4": _make_budget_entry(input_tokens=1200, history_reinjection_tokens=900, delib=1000, final=400, reasoning_tokens=200, api_calls=4),
            "G5": _make_budget_entry(input_tokens=1200, history_reinjection_tokens=900, delib=1000, final=400, reasoning_tokens=200, api_calls=4),
        }
        res = token_budget_checker.audit_task_budget("T01_loophole", loophole_run)
        self.assertEqual(res["status"], "FAIL")
        self.assertEqual(res["claim_scope"], "BUDGET_AUDIT_FAILED")
        self.assertFalse(res["api_calls_audit"]["exact_match"])
        self.assertIn("API_CALL_COUNT_MISMATCH", res["violation_flags"])
        self.assertIn("INPUT_TOKENS_DRIFT_VIOLATION", res["violation_flags"])
        self.assertIn("REASONING_TOKENS_DRIFT_VIOLATION", res["violation_flags"])

    def test_accounting_inconsistency_and_claim_scope_classification(self) -> None:
        # internal + final > output must raise TokenAccountingInconsistencyError
        bad_breakdown = {
            "G2": _make_budget_entry(delib=1000, final=500, output_tokens=1200),
            "G3": _make_budget_entry(delib=1000, final=400),
            "G4": _make_budget_entry(delib=1000, final=400),
            "G5": _make_budget_entry(delib=1000, final=400),
        }
        with self.assertRaises(token_budget_checker.TokenAccountingInconsistencyError):
            token_budget_checker.audit_task_budget("T02_bad_sum", bad_breakdown)

        # history_reinjection > input must raise TokenAccountingInconsistencyError
        bad_history = {
            "G2": _make_budget_entry(input_tokens=500, history_reinjection_tokens=800),
            "G3": _make_budget_entry(),
            "G4": _make_budget_entry(),
            "G5": _make_budget_entry(),
        }
        with self.assertRaises(token_budget_checker.TokenAccountingInconsistencyError):
            token_budget_checker.audit_task_budget("T03_bad_hist", bad_history)

        # All PASS + null reasoning -> Token-Budget-Matched-Only
        pass_null = {g: _make_budget_entry(reasoning_tokens=None) for g in ("G2", "G3", "G4", "G5")}
        res_null = token_budget_checker.audit_task_budget("T04_null", pass_null)
        self.assertEqual(res_null["status"], "PASS")
        self.assertEqual(res_null["claim_scope"], "Token-Budget-Matched-Only")

        # All PASS + non-null reasoning within 5% -> Compute-Matched-Eligible
        pass_full = {
            "G2": _make_budget_entry(reasoning_tokens=200),
            "G3": _make_budget_entry(reasoning_tokens=205),
            "G4": _make_budget_entry(reasoning_tokens=202),
            "G5": _make_budget_entry(reasoning_tokens=204),
        }
        res_full = token_budget_checker.audit_task_budget("T05_full", pass_full)
        self.assertEqual(res_full["status"], "PASS")
        self.assertEqual(res_full["claim_scope"], "Compute-Matched-Eligible")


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
        valid_suite = self._make_valid_12_tasks()
        rep = task_validator.validate_task_suite(valid_suite)
        self.assertTrue(rep["passed"], msg=str(rep))
        self.assertGreaterEqual(rep["external_unseen_ratio"], 0.5)

        # Low external_unseen ratio (< 50%) must fail
        low_ext = self._make_valid_12_tasks()
        for t in low_ext["tasks"]:
            t["author_source"] = "internal"
        low_ext["tasks"][0]["author_source"] = "external_unseen"
        rep_low = task_validator.validate_task_suite(low_ext)
        self.assertFalse(rep_low["passed"])

        # Missing clean control in a category must fail
        no_clean = self._make_valid_12_tasks()
        for t in no_clean["tasks"]:
            if t["category"] == "logic_trap":
                t["is_clean_control"] = False
        rep_clean = task_validator.validate_task_suite(no_clean)
        self.assertFalse(rep_clean["passed"])


class TestScoringAggregatorBlocker02And04(unittest.TestCase):
    def _build_unit(
        self,
        task_id: str,
        rep_id: str,
        commit_sha: str,
        pre_lock: dict,
        g_obj: dict,
        g_sec_axis: dict,
        perfect_guesses: bool = False,
    ) -> dict:
        five_groups = {
            g: SAMPLE_CLEAN_RESPONSE + f"\n補足バリエーション {idx}。"
            for idx, g in enumerate(("G1", "G2", "G3", "G4", "G5"), start=1)
        }
        unit_seed = anonymizer.derive_unit_secret_seed("secret-test-key", task_id, rep_id)
        pkt, blind_key = anonymizer.build_blind_packet(task_id, five_groups, seed=unit_seed, replication_id=rep_id)
        pkt_sha = pkt["packet_sha256"]
        c2g = blind_key["candidate_to_group"]

        def make_rater(panel_id: str, rater_type: str, rater_role: str, offset: float) -> dict:
            scores = {}
            guesses = {}
            for cand, grp in c2g.items():
                base = max(0.0, min(20.0, g_sec_axis[grp] + offset))
                scores[cand] = {ax: base for ax in scoring_aggregator.RUBRIC_AXES}
                guesses[cand] = grp if perfect_guesses else "G1"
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
        return scoring_aggregator.unblind_results(
            blind_agg,
            blind_key,
            pre_unblind_lock=pre_lock,
            group_output_tokens={"G1": 600, "G2": 1400, "G3": 1420, "G4": 1410, "G5": 1415},
        )

    def test_blocker04_five_mandatory_guards(self) -> None:
        commit_sha = "e" * 40
        five_groups = {
            g: SAMPLE_CLEAN_RESPONSE + f"\n案 {idx}。"
            for idx, g in enumerate(("G1", "G2", "G3", "G4", "G5"), start=1)
        }
        pkt, blind_key = anonymizer.build_blind_packet("T01_b04", five_groups, seed="s1", replication_id="rep_01")
        pkt_sha = pkt["packet_sha256"]
        scores = {f"CAND_{i}": {ax: 14.0 + i for ax in scoring_aggregator.RUBRIC_AXES} for i in range(1, 6)}
        guesses = {f"CAND_{i}": f"G{i}" for i in range(1, 6)}
        obj = {f"CAND_{i}": 0.8 for i in range(1, 6)}
        pre_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            expected_task_ids=["T01_b04"],
            expected_replication_ids=["rep_01"],
            bootstrap_resamples=200,
        )

        r_neon = _make_rater_payload("neon_panel", "ai_panel", "neon", commit_sha, pkt_sha, "T01_b04", "rep_01", scores, guesses)
        r_gpt = _make_rater_payload("chatgpt_panel", "ai_panel", "chatgpt", commit_sha, pkt_sha, "T01_b04", "rep_01", scores, guesses)
        r_human = _make_rater_payload("human_rater_1", "human_rater", "human", commit_sha, pkt_sha, "T01_b04", "rep_01", scores, guesses)

        # (1) Missing human rater -> MissingRequiredRaterError
        with self.assertRaises(scoring_aggregator.MissingRequiredRaterError):
            scoring_aggregator.aggregate_blind_raters([r_neon, r_gpt], objective_scores=obj)

        # (2) Missing raw_scores_sha256 -> ScoreIntegrityError
        r_no_hash = _make_rater_payload("human_rater_1", "human_rater", "human", commit_sha, pkt_sha, "T01_b04", "rep_01", scores, guesses, include_raw_hash=False)
        with self.assertRaises(scoring_aggregator.ScoreIntegrityError):
            scoring_aggregator.aggregate_blind_raters([r_neon, r_gpt, r_no_hash], objective_scores=obj)

        # (3) Missing group_guesses -> MissingGroupGuessError
        r_no_guess = _make_rater_payload("human_rater_1", "human_rater", "human", commit_sha, pkt_sha, "T01_b04", "rep_01", scores, guesses=None)
        with self.assertRaises(scoring_aggregator.MissingGroupGuessError):
            scoring_aggregator.aggregate_blind_raters([r_neon, r_gpt, r_no_guess], objective_scores=obj)

        # (4) Mismatched packet_sha256 -> PacketHashMismatchError
        wrong_pkt_sha = "f" * 64
        r_wrong_pkt = _make_rater_payload("human_rater_1", "human_rater", "human", commit_sha, wrong_pkt_sha, "T01_b04", "rep_01", scores, guesses)
        with self.assertRaises(scoring_aggregator.PacketHashMismatchError):
            scoring_aggregator.aggregate_blind_raters([r_neon, r_gpt, r_wrong_pkt], objective_scores=obj)

        # Also mismatch between blind_aggregate and blind_key_map at unblinding
        r_n_w = _make_rater_payload("neon_panel", "ai_panel", "neon", commit_sha, wrong_pkt_sha, "T01_b04", "rep_01", scores, guesses)
        r_g_w = _make_rater_payload("chatgpt_panel", "ai_panel", "chatgpt", commit_sha, wrong_pkt_sha, "T01_b04", "rep_01", scores, guesses)
        agg_wrong = scoring_aggregator.aggregate_blind_raters([r_n_w, r_g_w, r_wrong_pkt], objective_scores=obj)
        with self.assertRaises(scoring_aggregator.PacketHashMismatchError):
            scoring_aggregator.unblind_results(agg_wrong, blind_key, pre_unblind_lock=pre_lock)

    def test_exclusions_duplicate_rejection_g5_minus_g2_and_wilson_leak_warning(self) -> None:
        commit_sha = "d" * 40
        expected_tasks = ["T01_demo", "T02_demo", "T03_demo", "T04_demo"]
        expected_reps = ["rep_01", "rep_02"]
        # (5) Exclude T04_demo via pre_unblind_lock!
        pre_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            expected_task_ids=expected_tasks,
            expected_replication_ids=expected_reps,
            excluded_task_ids=["T04_demo"],
            bootstrap_resamples=300,
            bootstrap_seed=42,
        )
        units = []
        for t_idx in range(1, 5):
            tid = f"T0{t_idx}_demo"
            for r_idx in range(1, 3):
                rid = f"rep_0{r_idx}"
                # Give T04_demo an extreme opposite value so we can prove it is excluded!
                if tid == "T04_demo":
                    g_obj = {"G1": 1.0, "G2": 1.0, "G3": 0.0, "G4": 0.0, "G5": 0.0}
                    g_sec = {"G1": 20.0, "G2": 20.0, "G3": 0.0, "G4": 0.0, "G5": 0.0}
                else:
                    g_obj = {"G1": 0.50, "G2": 0.70, "G3": 0.85, "G4": 0.75, "G5": 0.84}
                    g_sec = {"G1": 13.0, "G2": 15.0, "G3": 17.5, "G4": 16.0, "G5": 17.4}
                units.append(
                    self._build_unit(tid, rid, commit_sha, pre_lock, g_obj, g_sec, perfect_guesses=True)
                )

        # Duplicate unit rejection
        with self.assertRaises(scoring_aggregator.DuplicateUnitError):
            scoring_aggregator.compute_suite_statistics(
                units + [units[0]],
                pre_lock,
                expected_task_count=4,
                expected_replications_per_task=2,
            )

        # Explicit count mismatch check must reject when caller expects 12 tasks
        with self.assertRaises(scoring_aggregator.IncompleteSuiteError):
            scoring_aggregator.compute_suite_statistics(
                units, pre_lock, expected_task_count=12, expected_replications_per_task=5
            )

        # FIX-01: Replacing 1 valid replication_id with unregistered 'rep_99' (same total count) must fail!
        rogue_units = list(units[:-1])
        rogue_last = dict(units[-1])
        rogue_last["replication_id"] = "rep_99"
        rogue_units.append(rogue_last)
        with self.assertRaises(scoring_aggregator.PreregisteredUnitSetMismatchError):
            scoring_aggregator.compute_suite_statistics(rogue_units, pre_lock)

        # FIX-03 (1): Swapping in another valid lock (same commit, NO exclusions) must fail!
        no_excl_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            expected_task_ids=expected_tasks,
            expected_replication_ids=expected_reps,
            excluded_task_ids=[],
            bootstrap_resamples=300,
            bootstrap_seed=42,
        )
        with self.assertRaises(scoring_aggregator.UnblindLockBindingError):
            scoring_aggregator.compute_suite_statistics(units, no_excl_lock)

        # FIX-03 (2): Swapping in another valid lock with a different commit SHA must fail!
        other_commit_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha="9" * 40,
            expected_task_ids=expected_tasks,
            expected_replication_ids=expected_reps,
            excluded_task_ids=["T04_demo"],
            bootstrap_resamples=300,
            bootstrap_seed=42,
        )
        with self.assertRaises(scoring_aggregator.UnblindLockBindingError):
            scoring_aggregator.compute_suite_statistics(units, other_commit_lock)

        # With the exact bound lock, T04_demo must be ACTUALLY excluded -> task_count == 3
        stats = scoring_aggregator.compute_suite_statistics(units, pre_lock)
        self.assertEqual(stats["task_count"], 3)
        self.assertEqual(stats["exclusion_audit"]["excluded_task_ids"], ["T04_demo"])
        self.assertEqual(stats["exclusion_audit"]["excluded_unit_count"], 2)
        self.assertEqual(stats["included_unit_count"], 6)

        # Because T04_demo was excluded, G3 - G2 must be +0.15 exactly (not dragged down!)
        prim = stats["primary_outcome"]["comparisons"]
        self.assertAlmostEqual(prim["G3_minus_G2"]["mean_diff"], 0.15, places=5)
        self.assertAlmostEqual(prim["G5_minus_G2"]["mean_diff"], 0.14, places=5)
        self.assertTrue(prim["G3_minus_G5"]["within_equivalence_margin"])

        # Perfect guesses (100% >> 20% chance) must trigger BLINDING_LEAK_WARNING with Wilson 95% CI
        guess_overall = stats["blinding_integrity_guess_audit"]["overall"]
        self.assertEqual(guess_overall["status"], "BLINDING_LEAK_WARNING")
        self.assertGreater(guess_overall["wilson_ci_95"]["lower"], 0.20)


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
