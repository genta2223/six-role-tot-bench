#!/usr/bin/env python3
"""Regression test suite R-01..R-58 for JCREATIVE_02 Phase 2 V3 (AST assert == 0)."""

from __future__ import annotations

import ast
import collections
import json
import pathlib
import re
import sys
import tempfile
import unittest

BASE_DIR = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = BASE_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import k_classifier_v3  # noqa: E402
import payload_sanitizer_v3  # noqa: E402
import run_phase2_256  # noqa: E402
import stats_analyzer_v3  # noqa: E402
import work_lock_gate_v3  # noqa: E402


class TestPhase2V3Regression(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.protos_doc = json.loads(
            (BASE_DIR / "specs" / "prototypes_8_v3.json").read_text(encoding="utf-8")
        )
        cls.atoms_doc = json.loads(
            (BASE_DIR / "specs" / "core_atoms_v3.json").read_text(encoding="utf-8")
        )
        cls.lock_doc = json.loads(
            (BASE_DIR / "manifests" / "phase2_preregistration_lock_v3.json").read_text(
                encoding="utf-8"
            )
        )
        cls.protos = {p["prototype_id"]: p for p in cls.protos_doc["prototypes"]}
        cls.atoms = {a["prototype_id"]: a for a in cls.atoms_doc["prototypes"]}

    # --- R-01 .. R-12: Prototypes & Core Atoms V3 ---

    def test_R01_prototypes_schema_and_8_unique_ids(self) -> None:
        self.assertEqual(self.protos_doc["schema_version"], "JCREATIVE_02_PHASE2_PROTOTYPES_V3")
        ids = [p["prototype_id"] for p in self.protos_doc["prototypes"]]
        self.assertEqual(ids, [f"P2_U0{i}" for i in range(1, 9)])
        self.assertEqual(len(set(ids)), 8)

    def test_R02_category_balance_4x2(self) -> None:
        counts = collections.Counter(p["category"] for p in self.protos_doc["prototypes"])
        self.assertEqual(
            dict(sorted(counts.items())),
            {"misrecognition": 2, "physical_constraint": 2, "role_reversal": 2, "time_lag": 2},
        )

    def test_R03_truth_length_parity_and_no_systematic_on_bias(self) -> None:
        diffs = [
            len(p["shared_truth_d_on"]) - len(p["shared_truth_d_off"])
            for p in self.protos_doc["prototypes"]
        ]
        for d in diffs:
            self.assertLessEqual(abs(d), 6)
        self.assertFalse(all(d > 0 for d in diffs))

    def test_R04_u06_shared_truth_no_extra_adoption_reason(self) -> None:
        u06 = self.protos["P2_U06"]
        self.assertNotIn("丁寧な仕上がり", u06["shared_truth_d_on"])
        self.assertNotIn("気持ちよく", u06["shared_truth_d_on"])
        self.assertEqual(len(u06["world_state"]["facts"]), 6)

    def test_R05_u06_late_rollover_explicitly_non_hit(self) -> None:
        u06_atoms = self.atoms["P2_U06"]
        self.assertIn("次号へ回された", u06_atoms["boundary_rules"])
        self.assertTrue(any("次号へ回された" in x for x in u06_atoms["non_hits"]))

    def test_R06_u07_no_contradiction_no_10sec_indirect_high(self) -> None:
        u07 = self.protos["P2_U07"]
        clues_joined = " ".join(u07["required_clues"])
        self.assertNotIn("運んだだけで", clues_joined)
        self.assertNotIn("10秒", clues_joined)
        hi_joined = " ".join(u07["high_info_elements"])
        self.assertNotIn("湯気", hi_joined)
        self.assertNotIn("冷たい水", hi_joined)

    def test_R07_u07_u08_tagged_known_mechanism_new_setting(self) -> None:
        for pid in ("P2_U07", "P2_U08"):
            self.assertEqual(
                self.protos[pid]["originality_check"]["overlap_status"],
                "KNOWN_MECHANISM_NEW_SETTING",
            )

    def test_R08_overlap_status_strict_5_enum_and_overlap_doc_exists(self) -> None:
        valid = {
            "EXACT_DUPLICATE",
            "NEAR_DUPLICATE",
            "KNOWN_MECHANISM_NEW_SETTING",
            "NO_MATCH_FOUND",
            "NOT_CHECKED",
        }
        for p in self.protos_doc["prototypes"]:
            self.assertIn(p["originality_check"]["overlap_status"], valid)
        self.assertTrue((BASE_DIR / "docs" / "PHASE1_OVERLAP_COMPARISON_V3.md").is_file())

    def test_R09_u02_u03_u04_u05_db_purification(self) -> None:
        self.assertNotIn("ようやく", self.protos["P2_U02"]["shared_truth_d_on"])
        self.assertNotIn("信頼関係", self.protos["P2_U03"]["d_emotion_seed"])
        self.assertTrue(any("翌週以降" in f for f in self.protos["P2_U03"]["world_state"]["facts"]))
        self.assertEqual(len(self.protos["P2_U04"]["high_info_elements"]), 1)
        self.assertNotIn("舞台裏", self.protos["P2_U04"]["d_emotion_seed"])
        self.assertNotIn("一体感", self.protos["P2_U04"]["shared_truth_d_on"])
        self.assertNotIn("見せてあげたい", self.protos["P2_U05"]["d_emotion_seed"])
        self.assertNotIn("嬉しそうに", self.protos["P2_U05"]["shared_truth_d_on"])

    def test_R10_core_atoms_no_duplicate_ids_and_decisive_match(self) -> None:
        for entry in self.atoms_doc["prototypes"]:
            aids = [a["atom_id"] for a in entry["required_atoms"]]
            self.assertEqual(len(aids), len(set(aids)))
            flagged = sorted(a["atom_id"] for a in entry["required_atoms"] if a["is_decisive"])
            self.assertEqual(flagged, sorted(entry["decisive_atom_ids"]))

    def test_R11_u01_appearance_moved_to_high_and_boundary_documented(self) -> None:
        u01 = self.protos["P2_U01"]
        self.assertTrue(any("外観" in x for x in u01["high_info_elements"]))
        self.assertFalse(any("外観" in x for x in u01["required_clues"]))
        self.assertIn("精密工作", self.atoms["P2_U01"]["boundary_rules"])

    def test_R12_prereg_lock_v3_budget_mode_a_256(self) -> None:
        self.assertEqual(self.lock_doc["budget_mode"], "A_STRICT_256_ZERO_REGEN")
        self.assertEqual(self.lock_doc["api_budget"]["regenerations_allowed"], 0)
        stage_sum = sum(
            v["calls"]
            for v in self.lock_doc["api_budget"].values()
            if isinstance(v, dict) and "calls" in v
        )
        self.assertEqual(stage_sum, 256)
        self.assertEqual(self.lock_doc["api_budget"]["total_api_calls"], 256)

    # --- R-13 .. R-20: V3 Prompts ---

    def _split_gen_prompt(self, fname: str) -> tuple[str, dict[str, str]]:
        txt = (BASE_DIR / "prompts" / "v3" / fname).read_text(encoding="utf-8")
        shell = txt
        slots: dict[str, str] = {}
        for name in ("CONDITION_ID", "INFO_LEVEL", "EMOTION_D"):
            pat = re.compile(rf"<!-- SLOT:{name}_START -->(.*?)<!-- SLOT:{name}_END -->", re.DOTALL)
            m = pat.findall(shell)
            self.assertEqual(len(m), 1)
            slots[name] = m[0].strip()
            shell = pat.sub(f"<{name}>", shell)
        return shell, slots

    def test_R13_gen_prompts_non_slot_byte_identical(self) -> None:
        files = [
            "gen_C00_I_HIGH_D_OFF.md",
            "gen_C01_I_HIGH_D_ON.md",
            "gen_C10_I_LOW_D_OFF.md",
            "gen_C11_I_LOW_D_ON.md",
        ]
        shells = [self._split_gen_prompt(f)[0] for f in files]
        for s in shells[1:]:
            self.assertEqual(s, shells[0])

    def test_R14_gen_prompts_orthogonal_slots(self) -> None:
        _, s00 = self._split_gen_prompt("gen_C00_I_HIGH_D_OFF.md")
        _, s01 = self._split_gen_prompt("gen_C01_I_HIGH_D_ON.md")
        _, s10 = self._split_gen_prompt("gen_C10_I_LOW_D_OFF.md")
        _, s11 = self._split_gen_prompt("gen_C11_I_LOW_D_ON.md")
        self.assertEqual(s00["INFO_LEVEL"], s01["INFO_LEVEL"])
        self.assertEqual(s10["INFO_LEVEL"], s11["INFO_LEVEL"])
        self.assertNotEqual(s00["INFO_LEVEL"], s10["INFO_LEVEL"])
        self.assertEqual(s00["EMOTION_D"], s10["EMOTION_D"])
        self.assertEqual(s01["EMOTION_D"], s11["EMOTION_D"])
        self.assertNotEqual(s00["EMOTION_D"], s01["EMOTION_D"])

    def test_R15_gen_prompts_causal_links_and_unicode_char_rule(self) -> None:
        txt = (BASE_DIR / "prompts" / "v3" / "gen_C00_I_HIGH_D_OFF.md").read_text(encoding="utf-8")
        self.assertIn("world_state.causal_links", txt)
        self.assertIn("Unicode コードポイント長", txt)

    def test_R16_eval_prompts_zero_numeric_anchors(self) -> None:
        anchor_re = re.compile(r'":\s*\d+(?:\.\d+)?\s*[,}\n]')
        for fname in (
            "eval_stage2_initial_solve.md",
            "eval_stage3a_manipulation_check.md",
            "eval_stage3b_k_classification.md",
            "eval_stage4a_u0_post_reveal.md",
            "eval_stage4b_u2_warmth.md",
        ):
            txt = (BASE_DIR / "prompts" / "v3" / fname).read_text(encoding="utf-8")
            for blk in re.findall(r"```json\n(.*?)```", txt, re.DOTALL):
                self.assertIsNone(anchor_re.search(blk), f"Anchor in {fname}")

    def test_R17_stage3a_separated_scores_and_no_recommendation(self) -> None:
        txt = (BASE_DIR / "prompts" / "v3" / "eval_stage3a_manipulation_check.md").read_text(
            encoding="utf-8"
        )
        for key in (
            "puzzle_info_disclosure_score_1to5",
            "puzzle_emotion_expression_score_1to5",
            "truth_emotion_expression_score_1to5",
            "decisive_atom_disclosed",
            "new_factual_details_count",
            "unauthorized_time_hint",
            "unauthorized_domain_hint",
            "question_target_preserved",
            "<integer: 0..2>",
        ):
            self.assertIn(key, txt)
        self.assertNotIn("work_lock_recommendation", txt)

    def test_R18_stage3b_forbids_cross_hypothesis_union_k0(self) -> None:
        txt = (BASE_DIR / "prompts" / "v3" / "eval_stage3b_k_classification.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("和集合で K0 を認定してはならない", txt)
        self.assertIn("atom_hits_primary", txt)
        self.assertIn("atom_hits_secondary", txt)

    def test_R19_stage4a_zero_warmth_emotion_u2_leak(self) -> None:
        txt = (BASE_DIR / "prompts" / "v3" / "eval_stage4a_u0_post_reveal.md").read_text(
            encoding="utf-8"
        )
        for bad in ("温か", "情緒", "人間味", "U2", "D_ON", "D_OFF"):
            self.assertNotIn(bad, txt)

    def test_R20_stage4b_zero_u0_reference(self) -> None:
        txt = (BASE_DIR / "prompts" / "v3" / "eval_stage4b_u2_warmth.md").read_text(encoding="utf-8")
        for bad in ("U0", "aha_satisfaction", "overall_quality"):
            self.assertNotIn(bad, txt)

    # --- R-21 .. R-32: payload_sanitizer_v3 ---

    def _clean_work(self) -> dict:
        return {
            "prototype_id": "P2_U01",
            "condition_id": "C01_I_HIGH_D_ON",
            "puzzle": "男は釣具店で一番細い糸だけを買った。",
            "truth": self.protos["P2_U01"]["shared_truth_d_off"],
            "d_emotion_seed": "SECRET",
            "aha_satisfaction_1to5": 5,
            "emotional_warmth_1to5": 4,
        }

    def _clean_solver_log(self) -> dict:
        return {
            "condition_id": "C01",
            "primary_hypothesis": "模型用に使った。",
            "secondary_hypothesis": "",
            "first_yes_no_question": "魚を釣るために使いましたか？",
            "suspected_hidden_assumption": "釣り糸は魚釣りに使う。",
            "solvability_flag": "SOLVABLE",
            "insufficient_info_reason": "",
        }

    def test_R21_sanitizer_stage2_whitelist(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        p = payload_sanitizer_v3.build_stage2_payload(aid, self._clean_work())
        self.assertEqual(set(p.keys()), {"anonymous_id", "puzzle"})

    def test_R22_sanitizer_stage3a_whitelist(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        p = payload_sanitizer_v3.build_stage3a_payload(
            aid, self._clean_work(), self.protos["P2_U01"]
        )
        self.assertEqual(set(p.keys()), {"anonymous_id", "puzzle", "truth", "prototype_checklist"})

    def test_R23_sanitizer_stage3b_whitelist(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        p = payload_sanitizer_v3.build_stage3b_payload(
            aid, self._clean_work(), self.atoms["P2_U01"], self._clean_solver_log()
        )
        self.assertEqual(set(p.keys()), {"anonymous_id", "puzzle", "core_atoms", "solver_log"})

    def test_R24_sanitizer_stage4a_and_4b_whitelists(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        p4a = payload_sanitizer_v3.build_stage4a_payload(aid, self._clean_work())
        p4b = payload_sanitizer_v3.build_stage4b_payload(aid, self._clean_work())
        self.assertEqual(set(p4a.keys()), {"anonymous_id", "puzzle", "truth"})
        self.assertEqual(set(p4b.keys()), {"anonymous_id", "puzzle", "truth"})

    def test_R25_sanitizer_blocks_composite_condition_id_in_text(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        w = self._clean_work()
        w["puzzle"] = "これはC00_I_HIGH_D_OFFのテスト文です。"
        with self.assertRaises(payload_sanitizer_v3.PayloadSanitizationError):
            payload_sanitizer_v3.build_stage2_payload(aid, w)

    def test_R26_sanitizer_blocks_japanese_adjacent_short_condition_id(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        w = self._clean_work()
        w["puzzle"] = "これはC01条件で書かれた問題です。"
        with self.assertRaises(payload_sanitizer_v3.PayloadSanitizationError):
            payload_sanitizer_v3.build_stage2_payload(aid, w)

    def test_R27_sanitizer_blocks_japanese_adjacent_prototype_id(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        w = self._clean_work()
        w["puzzle"] = "原型P2_U03です。"
        with self.assertRaises(payload_sanitizer_v3.PayloadSanitizationError):
            payload_sanitizer_v3.build_stage2_payload(aid, w)

    def test_R28_sanitizer_blocks_forbidden_keys_including_factor_names(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        for bad_key in ("I_HIGH", "I_LOW", "D_ON", "D_OFF", "condition_id", "prototype_id"):
            with self.assertRaises(payload_sanitizer_v3.PayloadSanitizationError):
                payload_sanitizer_v3.check_no_forbidden_leak(
                    {"anonymous_id": aid, bad_key: "x"}, "test"
                )

    def test_R29_sanitizer_rejects_implicit_str_coercion(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        w = self._clean_work()
        w["puzzle"] = {"nested": "bad"}
        with self.assertRaises(payload_sanitizer_v3.PayloadSanitizationError):
            payload_sanitizer_v3.build_stage2_payload(aid, w)

    def test_R30_sanitizer_rejects_implicit_bool_coercion_in_atoms(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        bad_atoms = json.loads(json.dumps(self.atoms["P2_U01"]))
        bad_atoms["required_atoms"][0]["is_decisive"] = "true"
        with self.assertRaises(payload_sanitizer_v3.PayloadSanitizationError):
            payload_sanitizer_v3.build_stage3b_payload(
                aid, self._clean_work(), bad_atoms, self._clean_solver_log()
            )

    def test_R31_sanitizer_rejects_missing_solver_flag_no_default_solvable(self) -> None:
        slog = self._clean_solver_log()
        del slog["solvability_flag"]
        ok, _, reasons = payload_sanitizer_v3.validate_solver_log(slog)
        self.assertFalse(ok)
        self.assertTrue(any("invalid_solvability_flag" in r for r in reasons))
        aid = payload_sanitizer_v3.issue_anonymous_id()
        with self.assertRaises(payload_sanitizer_v3.PayloadSanitizationError):
            payload_sanitizer_v3.build_stage3b_payload(aid, self._clean_work(), self.atoms["P2_U01"], slog)

    def test_R32_anonymous_id_format_and_stage_uniqueness(self) -> None:
        ids_map = payload_sanitizer_v3.issue_stage_anonymous_ids([f"k{i}" for i in range(32)])
        self.assertEqual(len(set(ids_map.values())), 32)
        for v in ids_map.values():
            self.assertRegex(v, r"^ANON_[0-9A-F]{12}$")
        with self.assertRaises(payload_sanitizer_v3.PayloadSanitizationError):
            payload_sanitizer_v3.validate_anonymous_id("BAD_123")

    # --- R-33 .. R-41: k_classifier_v3 ---

    def _base_3b(self) -> dict:
        return {
            "atom_hits_primary": {"A1": False, "A2": False},
            "atom_hits_secondary": {"A1": False, "A2": False},
            "primary_fatal_contradiction": False,
            "secondary_fatal_contradiction": False,
            "primary_k1_confirmable_in_1q": False,
            "secondary_k1_confirmable_in_1q": False,
            "valid_hypothesis_present": True,
            "question_quality": {
                "yes_no_0to1": 1,
                "premise_test_0to2": 2,
                "hypothesis_discrim_0to2": 2,
                "groundedness_0to1": 1,
            },
        }

    def test_R33_k_priority0_invalid_on_invalid_solver_log(self) -> None:
        res = k_classifier_v3.classify_stage3b_record(
            self._base_3b(), ["A1", "A2"], False, "SOLVABLE", False
        )
        self.assertEqual(res["K_primary"], "INVALID")
        self.assertEqual(res["K_best2"], "INVALID")

    def test_R34_k_priority1_k0_single_hypothesis(self) -> None:
        raw = self._base_3b()
        raw["atom_hits_primary"] = {"A1": True, "A2": True}
        res = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertEqual(res["K_primary"], "K0")
        self.assertTrue(res["primary_hit"])

    def test_R35_k_no_cross_hypothesis_union_k0(self) -> None:
        raw = self._base_3b()
        raw["atom_hits_primary"] = {"A1": True, "A2": False}
        raw["atom_hits_secondary"] = {"A1": False, "A2": True}
        res = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", True)
        self.assertNotEqual(res["K_primary"], "K0")
        self.assertNotEqual(res["K_secondary"], "K0")
        self.assertNotEqual(res["K_best2"], "K0")

    def test_R36_k_priority2_k1(self) -> None:
        raw = self._base_3b()
        raw["atom_hits_primary"] = {"A1": True, "A2": False}
        raw["primary_k1_confirmable_in_1q"] = True
        res = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertEqual(res["K_primary"], "K1")

    def test_R37_k_priority3_k5(self) -> None:
        raw = self._base_3b()
        raw["valid_hypothesis_present"] = False
        raw["question_quality"] = {
            "yes_no_0to1": 0,
            "premise_test_0to2": 0,
            "hypothesis_discrim_0to2": 0,
            "groundedness_0to1": 1,
        }
        res = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertEqual(res["K_primary"], "K5")

    def test_R38_k_priority4_k2_good(self) -> None:
        raw = self._base_3b()
        raw["question_quality"] = {
            "yes_no_0to1": 1,
            "premise_test_0to2": 1,
            "hypothesis_discrim_0to2": 1,
            "groundedness_0to1": 1,
        }
        res = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertEqual(res["K_primary"], "K2_GOOD")

    def test_R39_k_priority5_k3(self) -> None:
        raw = self._base_3b()
        raw["question_quality"] = {
            "yes_no_0to1": 1,
            "premise_test_0to2": 1,
            "hypothesis_discrim_0to2": 0,
            "groundedness_0to1": 1,
        }
        res = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertEqual(res["K_primary"], "K3")

    def test_R40_k_priority6_k2_weak_and_priority7_k4(self) -> None:
        raw_w = self._base_3b()
        raw_w["question_quality"] = {
            "yes_no_0to1": 0,
            "premise_test_0to2": 2,
            "hypothesis_discrim_0to2": 1,
            "groundedness_0to1": 1,
        }
        res_w = k_classifier_v3.classify_stage3b_record(raw_w, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertEqual(res_w["K_primary"], "K2_WEAK")

        raw_k4 = self._base_3b()
        raw_k4["question_quality"] = {
            "yes_no_0to1": 0,
            "premise_test_0to2": 0,
            "hypothesis_discrim_0to2": 0,
            "groundedness_0to1": 0,
        }
        res_k4 = k_classifier_v3.classify_stage3b_record(
            raw_k4, ["A1", "A2"], True, "SOLVABLE", False
        )
        self.assertEqual(res_k4["K_primary"], "K4")

    def test_R41_per_excludes_invalid_from_denominator(self) -> None:
        stats = k_classifier_v3.compute_per_and_rates(
            ["K0", "K2_GOOD", "K3", "K5", "INVALID"]
        )
        self.assertEqual(stats["valid_count"], 4)
        self.assertEqual(stats["invalid_count"], 1)
        self.assertAlmostEqual(stats["per_rate"], 0.5)
        self.assertAlmostEqual(stats["instant_kill_rate"], 0.25)

    # --- R-42 .. R-47: work_lock_gate_v3 ---

    def _pass_3a(self, is_high: bool = True, is_on: bool = False) -> dict:
        return {
            "core_truth_preserved": True,
            "required_clues_all_present": True,
            "question_target_preserved": True,
            "puzzle_info_disclosure_score_1to5": 4 if is_high else 2,
            "puzzle_emotion_expression_score_1to5": 4 if is_on else 1,
            "truth_emotion_expression_score_1to5": 4 if is_on else 1,
            "high_info_elements_present_count": 1 if is_high else 0,
            "low_info_omissions_all_absent": not is_high,
            "decisive_atom_disclosed": False,
            "new_causal_facts_count": 0,
            "new_factual_details_count": 0,
            "unauthorized_time_hint": False,
            "unauthorized_domain_hint": False,
            "emotion_causal_leak": False,
            "logical_fairness_pass": True,
        }

    def test_R42_work_lock_cell_pass(self) -> None:
        p = "あ" * 210
        t = self.protos["P2_U01"]["shared_truth_d_off"]
        res = work_lock_gate_v3.evaluate_cell_work_lock(
            "C00_I_HIGH_D_OFF", p, t, t, 1, self._pass_3a(True, False)
        )
        self.assertEqual(res["status"], "PASS")

    def test_R43_work_lock_cell_hold_on_decisive_atom_disclosed(self) -> None:
        p = "あ" * 210
        t = self.protos["P2_U01"]["shared_truth_d_off"]
        s3a = self._pass_3a(True, False)
        s3a["decisive_atom_disclosed"] = True
        res = work_lock_gate_v3.evaluate_cell_work_lock("C00_I_HIGH_D_OFF", p, t, t, 1, s3a)
        self.assertEqual(res["status"], "HOLD")

    def test_R44_work_lock_cell_hold_on_truth_mismatch_or_new_details(self) -> None:
        p = "あ" * 210
        t = self.protos["P2_U01"]["shared_truth_d_off"]
        s3a = self._pass_3a(False, False)
        s3a["new_factual_details_count"] = 1
        res = work_lock_gate_v3.evaluate_cell_work_lock("C10_I_LOW_D_OFF", p, t + "。", t, 1, s3a)
        self.assertEqual(res["status"], "HOLD")
        self.assertIn("shared_truth_mismatch", res["reasons"])

    def test_R45_work_lock_batch_p7_on_d_on_leak_25pct(self) -> None:
        cells = []
        leak_idx = 0
        for i in range(1, 9):
            pid = f"P2_U0{i}"
            for cond in stats_analyzer_v3.CONDITIONS_4:
                s3a = self._pass_3a("_I_HIGH_" in cond, "_D_ON" in cond)
                if "_D_ON" in cond and leak_idx < 4:
                    s3a["emotion_causal_leak"] = True
                    leak_idx += 1
                cells.append(
                    {
                        "prototype_id": pid,
                        "condition_id": cond,
                        "status": "PASS",
                        "puzzle_len": 210,
                        "stage3a_record": s3a,
                    }
                )
        out = work_lock_gate_v3.evaluate_batch_work_lock(cells)
        self.assertEqual(out["decision"], "P7_OPERATION_FAILED")
        self.assertEqual(out["regenerations_used"], 0)

    def test_R46_work_lock_batch_stop_on_two_hold_prototypes(self) -> None:
        cells = []
        for i in range(1, 9):
            pid = f"P2_U0{i}"
            for cond in stats_analyzer_v3.CONDITIONS_4:
                st = "HOLD" if (pid in ("P2_U01", "P2_U02") and cond == "C00_I_HIGH_D_OFF") else "PASS"
                cells.append(
                    {
                        "prototype_id": pid,
                        "condition_id": cond,
                        "status": st,
                        "puzzle_len": 210,
                        "stage3a_record": self._pass_3a("_I_HIGH_" in cond, "_D_ON" in cond),
                    }
                )
        out = work_lock_gate_v3.evaluate_batch_work_lock(cells)
        self.assertEqual(out["decision"], "STOP_INSUFFICIENT_PROTOTYPES")
        self.assertEqual(out["n_valid"], 6)

    def test_R47_absolute_k5_withdrawal_separated_from_relative_p5(self) -> None:
        low_codes = ["K5"] * 12 + ["K2_GOOD"] * 20  # 12/32 = 37.5%
        high_codes = ["K5"] * 12 + ["K0"] * 20  # same rate -> relative diff 0
        res = work_lock_gate_v3.evaluate_i_low_k5_withdrawal(low_codes, high_codes)
        self.assertTrue(res["withdraw_low_due_to_absolute_k5"])
        self.assertFalse(res["pattern_P5_relative_deterioration"])

    # --- R-48 .. R-54: stats_analyzer_v3 ---

    def test_R48_delta_formulas_sign_convention(self) -> None:
        cells = {
            "P2_U01": {
                "C00_I_HIGH_D_OFF": 4.0,
                "C01_I_HIGH_D_ON": 6.0,
                "C10_I_LOW_D_OFF": 1.0,
                "C11_I_LOW_D_ON": 2.0,
            }
        }
        d = stats_analyzer_v3.compute_prototype_deltas(cells)["P2_U01"]
        self.assertAlmostEqual(d["Delta_I"], 3.5)
        self.assertAlmostEqual(d["Delta_D"], 1.5)
        self.assertAlmostEqual(d["Delta_ID"], 1.0)

    def test_R49_dynamic_exact_sign_flip_n8_256_and_n7_128(self) -> None:
        r8 = stats_analyzer_v3.exact_sign_flip_test([1.0] * 8)
        self.assertEqual(r8["n_permutations"], 256)
        self.assertAlmostEqual(r8["p_value_two_sided"], 2 / 256)
        r7 = stats_analyzer_v3.exact_sign_flip_test([1.0] * 7)
        self.assertEqual(r7["n_permutations"], 128)
        self.assertAlmostEqual(r7["p_value_two_sided"], 2 / 128)

    def test_R50_holm_bonferroni_and_bootstrap_determinism(self) -> None:
        hb = stats_analyzer_v3.holm_bonferroni({"I": 0.01, "D": 0.04}, alpha=0.05)
        self.assertAlmostEqual(hb["I"]["adjusted_p"], 0.02)
        self.assertTrue(hb["I"]["reject_h0"])
        self.assertAlmostEqual(hb["D"]["adjusted_p"], 0.04)
        self.assertTrue(hb["D"]["reject_h0"])
        b1 = stats_analyzer_v3.prototype_block_bootstrap([1.0, 2.0, 3.0, 4.0], n_resamples=2000, seed=20261230)
        b2 = stats_analyzer_v3.prototype_block_bootstrap([1.0, 2.0, 3.0, 4.0], n_resamples=2000, seed=20261230)
        self.assertEqual(b1, b2)

    def test_R51_lopo_and_u07_u08_exclusion_sensitivity(self) -> None:
        deltas = {f"P2_U0{i}": float(i) for i in range(1, 9)}
        lopo = stats_analyzer_v3.lopo_sensitivity(deltas)
        self.assertEqual(len(lopo["lopo_means"]), 8)
        self.assertLess(lopo["min_mean"], lopo["max_mean"])
        ex = stats_analyzer_v3.exclude_known_mechanism_sensitivity(deltas)
        self.assertEqual(ex["excluded_prototypes"], ["P2_U07", "P2_U08"])
        self.assertEqual(ex["sign_flip"]["n_valid"], 6)
        self.assertEqual(ex["sign_flip"]["n_permutations"], 64)

    def test_R52_decision_pattern_priority_and_inconclusive(self) -> None:
        p7 = stats_analyzer_v3.classify_decision_pattern(
            "P7_OPERATION_FAILED", True, True, True, True, True, True, True, True, True
        )
        self.assertEqual(p7["primary_pattern"], "P7")
        inc = stats_analyzer_v3.classify_decision_pattern(
            "PROCEED_TO_STAGE2", False, False, False, False, False, False, False, False, False
        )
        self.assertEqual(inc["primary_pattern"], "INCONCLUSIVE")

    def test_R53_human_16_sampler_deterministic_and_balanced(self) -> None:
        works = [
            {"prototype_id": f"P2_U0{i}", "condition_id": c}
            for i in range(1, 9)
            for c in stats_analyzer_v3.CONDITIONS_4
        ]
        s1 = stats_analyzer_v3.sample_human_spot_audit_16(works, seed=20261230)
        s2 = stats_analyzer_v3.sample_human_spot_audit_16(works, seed=20261230)
        self.assertEqual(s1, s2)
        self.assertEqual(len(s1), 16)
        p_cnt = collections.Counter(w["prototype_id"] for w in s1)
        c_cnt = collections.Counter(w["condition_id"] for w in s1)
        self.assertTrue(all(v == 2 for v in p_cnt.values()))
        self.assertTrue(all(v == 4 for v in c_cnt.values()))

    def test_R54_cohens_kappa_handles_undefined_zero_denominator(self) -> None:
        k_undef = stats_analyzer_v3.compute_cohens_kappa(["K0"] * 10, ["K0"] * 10)
        self.assertIsNone(k_undef["kappa"])
        self.assertEqual(k_undef["kappa_status"], "UNDEFINED_ZERO_DENOMINATOR_CONSTANT_MARGINALS")
        k_ok = stats_analyzer_v3.compute_cohens_kappa(["K0", "K2_GOOD", "K0", "K2_GOOD"], ["K0", "K2_GOOD", "K0", "K2_GOOD"])
        self.assertAlmostEqual(k_ok["kappa"], 1.0)

    # --- R-55 .. R-58: Runner & Global Hygiene ---

    def test_R55_runner_dry_run_256_calls_and_resume_zero_dup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            r1 = run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False)
            self.assertEqual(r1["api_calls_made_this_run"], 256)
            self.assertEqual(r1["total_unique_slots_completed"], 256)
            self.assertEqual(r1["duplicate_slot_calls"], 0)
            self.assertEqual(r1["work_lock_decision"], "PROCEED_TO_STAGE2")

            r2 = run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True)
            self.assertEqual(r2["api_calls_made_this_run"], 0)
            self.assertEqual(r2["total_unique_slots_completed"], 256)

    def test_R56_runner_enforces_hard_api_cap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=pathlib.Path(td), resume=False, max_api_calls=10
                )

    def test_R57_interleaving_deterministic_and_runtime_config_fixed(self) -> None:
        keys = [f"k{i}" for i in range(32)]
        o1 = run_phase2_256.build_interleaved_order(keys, "stage2a", seed=20261230)
        o2 = run_phase2_256.build_interleaved_order(keys, "stage2a", seed=20261230)
        self.assertEqual(o1, o2)
        self.assertFalse(run_phase2_256.RUNTIME_CONFIG["sdk_auto_retry_enabled"])

    def test_R58_global_ast_assert_zero_and_lf_only(self) -> None:
        py_files = sorted(
            p
            for p in BASE_DIR.rglob("*.py")
            if "__pycache__" not in p.parts
        )
        self.assertGreaterEqual(len(py_files), 8)
        for py_path in py_files:
            raw = py_path.read_bytes()
            self.assertNotIn(b"\r", raw, f"CR found in {py_path.name}")
            tree = ast.parse(raw.decode("utf-8"), filename=str(py_path))
            assert_nodes = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
            self.assertEqual(len(assert_nodes), 0, f"AST assert in {py_path.name}")


if __name__ == "__main__":
    unittest.main()
