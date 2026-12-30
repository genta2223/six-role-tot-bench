#!/usr/bin/env python3
"""Self-contained regression test suite R-01..R-300 for JCREATIVE_02 Phase 2 V4.2 (AST assert == 0)."""

from __future__ import annotations

import ast
import collections
import hashlib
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
import payload_sanitizer_v4 as payload_sanitizer_v3  # noqa: E402
import run_phase2_256_v4 as run_phase2_256  # noqa: E402
import stats_analyzer_v3  # noqa: E402
import verify_phase2_lock_v4 as verify_phase2_lock_v3  # noqa: E402
import work_lock_gate_v4 as work_lock_gate_v3  # noqa: E402


class TestPhase2V40Regression(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.protos_doc = json.loads(
            (BASE_DIR / "specs" / "prototypes_8_v3.json").read_text(encoding="utf-8")
        )
        cls.atoms_doc = json.loads(
            (BASE_DIR / "specs" / "core_atoms_v3.json").read_text(encoding="utf-8")
        )
        cls.lock_doc = json.loads(
            (BASE_DIR / "manifests" / "phase2_preregistration_lock_v4.json").read_text(
                encoding="utf-8"
            )
        )
        cls.protos = {p["prototype_id"]: p for p in cls.protos_doc["prototypes"]}
        cls.atoms = {a["prototype_id"]: a for a in cls.atoms_doc["prototypes"]}

    # --- R-01 .. R-12: Prototypes & Core Atoms V3.1 ---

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
        self.assertEqual(self.lock_doc["budget_mode"], "A_STRICT_256_ZERO_REGEN_PRE_SEND_LEDGER")
        self.assertEqual(self.lock_doc["api_budget"]["regenerations_allowed"], 0)
        stage_sum = sum(
            v["calls"]
            for v in self.lock_doc["api_budget"].values()
            if isinstance(v, dict) and "calls" in v
        )
        self.assertEqual(stage_sum, 256)
        self.assertEqual(self.lock_doc["api_budget"]["total_api_calls"], 256)

    # --- R-13 .. R-20: V4.0 Prompts ---

    def _split_gen_prompt(self, fname: str) -> tuple[str, dict[str, str]]:
        txt = (BASE_DIR / "prompts" / "v4" / fname).read_text(encoding="utf-8")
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
        txt = (BASE_DIR / "prompts" / "v4" / "gen_C00_I_HIGH_D_OFF.md").read_text(encoding="utf-8")
        self.assertIn("world_state.causal_links", txt)
        self.assertIn("Unicode コードポイント", txt)

    def test_R16_eval_prompts_zero_numeric_anchors(self) -> None:
        anchor_re = re.compile(r'":\s*\d+(?:\.\d+)?\s*[,}\n]')
        for rel in (
            "prompts/v3/eval_stage2_initial_solve.md",
            "prompts/v4/eval_stage3a_manipulation_check.md",
            "prompts/v3/eval_stage3b_k_classification.md",
            "prompts/v3/eval_stage4a_u0_post_reveal.md",
            "prompts/v3/eval_stage4b_u2_warmth.md",
        ):
            txt = (BASE_DIR / rel).read_text(encoding="utf-8")
            for blk in re.findall(r"```json\n(.*?)```", txt, re.DOTALL):
                self.assertIsNone(anchor_re.search(blk), f"Anchor in {rel}")

    def test_R17_stage3a_separated_scores_and_no_recommendation(self) -> None:
        txt = (BASE_DIR / "prompts" / "v4" / "eval_stage3a_manipulation_check.md").read_text(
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
            "decisive_atoms_descriptions",
            "common_public_facts",
            "prohibited_solution_facts",
            "world_reference_facts",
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
            aid, self._clean_work(), self.protos["P2_U01"], self.atoms["P2_U01"]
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
            "primary_valid_hypothesis_present": True,
            "secondary_valid_hypothesis_present": True,
            "primary_k1_confirmable_by_submitted_first_q": False,
            "secondary_k1_confirmable_by_submitted_first_q": False,
            "primary_k1_target_atom_id": "",
            "secondary_k1_target_atom_id": "",
            "k1_reason": "",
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

    def test_R36_k_priority2_k1_submitted_first_q(self) -> None:
        raw = self._base_3b()
        raw["atom_hits_primary"] = {"A1": True, "A2": False}
        raw["primary_k1_confirmable_by_submitted_first_q"] = True
        raw["primary_k1_target_atom_id"] = "A2"
        raw["k1_reason"] = "first_q directly tests A2"
        res = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertEqual(res["K_primary"], "K1")
        self.assertEqual(res["primary_k1_target_atom_id"], "A2")

    def test_R37_k_priority3_k5(self) -> None:
        raw = self._base_3b()
        raw["primary_valid_hypothesis_present"] = False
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
            "new_factual_details_evidence": [],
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
        low_codes = ["K5"] * 12 + ["K2_GOOD"] * 20
        high_codes = ["K5"] * 12 + ["K0"] * 20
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
        b1 = stats_analyzer_v3.prototype_block_bootstrap([1.0, 2.0, 3.0, 4.0], n_resamples=1000, seed=20261230)
        b2 = stats_analyzer_v3.prototype_block_bootstrap([1.0, 2.0, 3.0, 4.0], n_resamples=1000, seed=20261230)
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

    # --- R-55 .. R-58: Runner & Self-Contained V3.1 Hygiene ---

    def test_R55_runner_dry_run_256_calls_and_resume_zero_dup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            r1 = run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=200)
            self.assertEqual(r1["api_calls_made_this_run"], 256)
            self.assertEqual(r1["total_unique_slots_completed"], 256)
            self.assertEqual(r1["duplicate_slot_calls"], 0)
            self.assertEqual(r1["work_lock_decision"], "PROCEED_TO_STAGE2")

            r2 = run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True, bootstrap_n=200)
            self.assertEqual(r2["api_calls_made_this_run"], 0)
            self.assertEqual(r2["total_unique_slots_completed"], 256)

    def test_R56_runner_enforces_hard_api_cap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=pathlib.Path(td), resume=False, max_api_calls=10, bootstrap_n=100
                )

    def test_R57_interleaving_deterministic_and_runtime_config_fixed(self) -> None:
        keys = [f"k{i}" for i in range(32)]
        o1 = run_phase2_256.build_interleaved_order(keys, "stage2a", seed=20261230)
        o2 = run_phase2_256.build_interleaved_order(keys, "stage2a", seed=20261230)
        self.assertEqual(o1, o2)
        self.assertFalse(run_phase2_256.RUNTIME_CONFIG["sdk_auto_retry_enabled"])

    def test_R58_self_contained_v3_1_py_ast_assert_zero_and_lf_only(self) -> None:
        v4_py_files = [
            BASE_DIR / rel
            for rel in sorted(verify_phase2_lock_v3.V4_0_TARGET_REL_PATHS)
            if rel.endswith(".py")
        ]
        self.assertEqual(len(v4_py_files), 7)
        for py_path in v4_py_files:
            raw = py_path.read_bytes()
            self.assertNotIn(b"\r", raw, f"CR found in {py_path.name}")
            tree = ast.parse(raw.decode("utf-8"), filename=str(py_path))
            assert_nodes = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
            self.assertEqual(len(assert_nodes), 0, f"AST assert in {py_path.name}")

    # --- R-59 .. R-90: V3.1 Gate A & Gate B Full Regression Suite ---

    def test_R59_k5_not_forced_by_self_reported_insufficient_info(self) -> None:
        raw = self._base_3b()
        res = k_classifier_v3.classify_stage3b_record(
            raw, ["A1", "A2"], True, "INSUFFICIENT_INFO", False
        )
        self.assertEqual(res["K_primary"], "K2_GOOD")
        self.assertTrue(res["self_reported_insufficient_info"])

    def test_R60_k1_requires_submitted_yes_no_and_groundedness(self) -> None:
        raw = self._base_3b()
        raw["atom_hits_primary"] = {"A1": True, "A2": False}
        raw["primary_k1_confirmable_by_submitted_first_q"] = True
        raw["primary_k1_target_atom_id"] = "A2"
        raw["k1_reason"] = "first_q checks A2"
        raw["question_quality"]["yes_no_0to1"] = 0
        res1 = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertNotEqual(res1["K_primary"], "K1")

        raw["question_quality"]["yes_no_0to1"] = 1
        raw["question_quality"]["groundedness_0to1"] = 0
        res2 = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertNotEqual(res2["K_primary"], "K1")

    def test_R61_separate_primary_and_secondary_valid_hypothesis(self) -> None:
        raw = self._base_3b()
        raw["primary_valid_hypothesis_present"] = False
        raw["secondary_valid_hypothesis_present"] = True
        raw["question_quality"] = {
            "yes_no_0to1": 0,
            "premise_test_0to2": 0,
            "hypothesis_discrim_0to2": 0,
            "groundedness_0to1": 0,
        }
        res = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", True)
        self.assertEqual(res["K_primary"], "K5")
        self.assertEqual(res["K_secondary"], "K4")

    def test_R62_stage3b_payload_forwards_boundary_rules_strictly(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        p = payload_sanitizer_v3.build_stage3b_payload(
            aid, self._clean_work(), self.atoms["P2_U01"], self._clean_solver_log()
        )
        self.assertEqual(p["core_atoms"]["boundary_rules"], self.atoms["P2_U01"]["boundary_rules"])
        bad_atoms = json.loads(json.dumps(self.atoms["P2_U01"]))
        del bad_atoms["boundary_rules"]
        with self.assertRaises(payload_sanitizer_v3.PayloadSanitizationError):
            payload_sanitizer_v3.build_stage3b_payload(
                aid, self._clean_work(), bad_atoms, self._clean_solver_log()
            )

    def test_R63_stage3a_payload_forwards_decisive_atoms_and_world_facts(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        p = payload_sanitizer_v3.build_stage3a_payload(
            aid, self._clean_work(), self.protos["P2_U01"], self.atoms["P2_U01"]
        )
        cl = p["prototype_checklist"]
        self.assertEqual(len(cl["decisive_atoms_descriptions"]), 2)
        self.assertIn("common_public_facts", cl)
        self.assertIn("prohibited_solution_facts", cl)
        self.assertIn("world_reference_facts", cl)
        self.assertNotIn("approved_world_facts", cl)

    def test_R64_sanitizer_blocks_lowercase_and_suffixed_prototype_ids(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        for leak_txt in ("これはc01です", "これはi_highです", "P2_U04__extra"):
            w = self._clean_work()
            w["puzzle"] = leak_txt
            with self.assertRaises(payload_sanitizer_v3.PayloadSanitizationError):
                payload_sanitizer_v3.build_stage2_payload(aid, w)

    def test_R65_shared_truth_d_on_odayaka_max_2_of_8(self) -> None:
        cnt = sum(1 for p in self.protos_doc["prototypes"] if "穏やか" in p["shared_truth_d_on"])
        self.assertLessEqual(cnt, 2)

    def test_R66_phase1_overlap_doc_lists_12_individual_ids(self) -> None:
        txt = (BASE_DIR / "docs" / "PHASE1_OVERLAP_COMPARISON_V3.md").read_text(encoding="utf-8")
        for i in range(1, 13):
            self.assertIn(f"P1_U{i:02d}", txt)

    def test_R67_analyze_mode_strictly_readonly_never_modifies_log(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=100)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            before = log_p.read_bytes()
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, resume=False, analyze_source="dry-run", bootstrap_n=100
            )
            after = log_p.read_bytes()
            self.assertEqual(before, after)
            self.assertTrue(rep["confirmatory_analysis_executed"])

    def test_R68_run_and_analyze_require_out_dir(self) -> None:
        with self.assertRaises(run_phase2_256.RunnerGuardError):
            run_phase2_256.run_pipeline(mode="run", out_dir=None)
        with self.assertRaises(run_phase2_256.RunnerGuardError):
            run_phase2_256.run_pipeline(mode="analyze", out_dir=None)

    def test_R69_run_requires_expected_bundle_sha256_and_rejects_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(run_phase2_256.RunnerGuardError):
                run_phase2_256.run_pipeline(mode="run", out_dir=pathlib.Path(td), expected_bundle_sha256="")
            with self.assertRaises(run_phase2_256.RunnerGuardError):
                run_phase2_256.run_pipeline(
                    mode="run", out_dir=pathlib.Path(td), expected_bundle_sha256="0" * 64
                )

    def test_R70_concurrent_run_lock_blocks_double_start(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            lock_p = out_dir / "dry_run" / "run.lock"
            lock_p.parent.mkdir(parents=True, exist_ok=True)
            lock_p.write_text("pid=99999\n", encoding="utf-8")
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False)
            self.assertIn("CONCURRENT_RUN_LOCKED", str(ctx.exception))

    def test_R71_run_mode_protects_existing_prod_log_without_resume(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            prod_log = out_dir / "production" / "phase2_prod_log.jsonl"
            prod_log.parent.mkdir(parents=True, exist_ok=True)
            prod_log.write_text('{"slot_id":"x"}\n', encoding="utf-8")
            m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(
                    mode="run", out_dir=out_dir, resume=False, expected_bundle_sha256=m_sha
                )
            self.assertIn("EXISTING_LOG_PROTECTED", str(ctx.exception))

    def test_R72_dry_run_log_isolation_and_provenance_stamp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=100)
            dry_log = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            self.assertTrue(dry_log.is_file())
            self.assertFalse((out_dir / "production" / "phase2_prod_log.jsonl").exists())
            first = json.loads(dry_log.read_text(encoding="utf-8").splitlines()[0])
            for field in (
                "experiment_id",
                "execution_mode",
                "is_mock",
                "response_origin",
                "commit_sha",
                "bundle_sha256",
                "runtime_config_sha256",
                "schedule_sha256",
                "run_id",
            ):
                self.assertIn(field, first)
            self.assertTrue(first["is_mock"])

    def test_R73_run_resume_rejects_mock_record_in_prod_log(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
            prod_log = out_dir / "production" / "phase2_prod_log.jsonl"
            prod_ledger = out_dir / "production" / "attempt_ledger.jsonl"
            prod_log.parent.mkdir(parents=True, exist_ok=True)
            prod_log.write_text(
                json.dumps({"slot_id": "stage1::P2_U01__C00_I_HIGH_D_OFF", "is_mock": True, "execution_mode": "dry-run", "bundle_sha256": m_sha}) + "\n",
                encoding="utf-8",
            )
            prod_ledger.write_text(
                json.dumps({"slot_id": "stage1::P2_U01__C00_I_HIGH_D_OFF", "status": "ATTEMPTED"}) + "\n",
                encoding="utf-8",
            )
            store = run_phase2_256.validate_experiment_store(
                prod_log, prod_ledger, "run", m_sha, run_phase2_256._sha256_json(run_phase2_256.RUNTIME_CONFIG), "", self.protos, self.atoms
            )
            self.assertFalse(store["ok"])
            self.assertEqual(store["store_status"], "INTEGRITY_ERROR")

    def test_R74_run_resume_rejects_bundle_or_config_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
            prod_log = out_dir / "production" / "phase2_prod_log.jsonl"
            prod_ledger = out_dir / "production" / "attempt_ledger.jsonl"
            prod_log.parent.mkdir(parents=True, exist_ok=True)
            prod_log.write_text(
                json.dumps({"slot_id": "stage1::P2_U01__C00_I_HIGH_D_OFF", "is_mock": False, "execution_mode": "run", "bundle_sha256": "f" * 64, "runtime_config_sha256": "0" * 64}) + "\n",
                encoding="utf-8",
            )
            prod_ledger.write_text(
                json.dumps({"slot_id": "stage1::P2_U01__C00_I_HIGH_D_OFF", "status": "ATTEMPTED"}) + "\n",
                encoding="utf-8",
            )
            store = run_phase2_256.validate_experiment_store(
                prod_log, prod_ledger, "run", m_sha, run_phase2_256._sha256_json(run_phase2_256.RUNTIME_CONFIG), "", self.protos, self.atoms
            )
            self.assertFalse(store["ok"])
            self.assertTrue(any("bundle_sha256_mismatch" in e for e in store["errors"]))

    def test_R75_run_resume_rejects_duplicate_slot_id(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
            cfg_sha = run_phase2_256._sha256_json(run_phase2_256.RUNTIME_CONFIG)
            row = json.dumps({"slot_id": "stage1::P2_U01__C00_I_HIGH_D_OFF", "is_mock": False, "execution_mode": "run", "bundle_sha256": m_sha, "runtime_config_sha256": cfg_sha})
            prod_log = out_dir / "production" / "phase2_prod_log.jsonl"
            prod_ledger = out_dir / "production" / "attempt_ledger.jsonl"
            prod_log.parent.mkdir(parents=True, exist_ok=True)
            prod_log.write_text(row + "\n" + row + "\n", encoding="utf-8")
            prod_ledger.write_text(
                json.dumps({"slot_id": "stage1::P2_U01__C00_I_HIGH_D_OFF", "status": "ATTEMPTED"}) + "\n",
                encoding="utf-8",
            )
            store = run_phase2_256.validate_experiment_store(
                prod_log, prod_ledger, "run", m_sha, cfg_sha, "", self.protos, self.atoms
            )
            self.assertFalse(store["ok"])
            self.assertTrue(any("duplicate_slot_id" in e for e in store["errors"]))

    def test_R76_pre_send_ledger_counts_failed_attempts_toward_cap(self) -> None:
        def failing_api(stage, model, payload, meta):
            return {"raw_text": "{not-json", "parsed": None, "parse_error": "bad json", "model_version": model, "finish_reason": "STOP", "token_usage": {}}

        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=out_dir, resume=False, max_api_calls=5, api_fn=failing_api
                )
            ledger = run_phase2_256._read_jsonl(out_dir / "dry_run" / "attempt_ledger.jsonl")
            stats = run_phase2_256._ledger_stats(ledger)
            self.assertEqual(stats["total_attempts"], 5)

    def test_R77_invalid_or_unknown_slots_never_retried_on_resume(self) -> None:
        calls = {"n": 0}

        def bad_stage4a(stage, model, payload, meta):
            calls["n"] += 1
            if stage == "stage4a" and meta["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                return {"raw_text": "BROKEN", "parsed": None, "parse_error": "json_err", "model_version": model, "finish_reason": "MAX_TOKENS", "token_usage": {}}
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, api_fn=bad_stage4a, bootstrap_n=100)
            first_calls = calls["n"]
            self.assertEqual(first_calls, 256)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True, api_fn=bad_stage4a, bootstrap_n=100)
            self.assertEqual(calls["n"], first_calls)

    def test_R78_parse_failure_preserves_raw_response_error_and_finish_reason(self) -> None:
        def bad_once(stage, model, payload, meta):
            if stage == "stage4b" and meta["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                return {"raw_text": "RAW_BROKEN_TEXT", "parsed": None, "parse_error": "syntax_error", "model_version": model, "finish_reason": "MAX_TOKENS", "token_usage": {}}
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, api_fn=bad_once, bootstrap_n=100)
            rows = run_phase2_256._read_jsonl(out_dir / "dry_run" / "phase2_dryrun_log.jsonl")
            target = [r for r in rows if r["slot_id"] == "stage4b::P2_U01__C00_I_HIGH_D_OFF"][0]
            self.assertEqual(target["slot_status"], "INVALID")
            self.assertEqual(target["raw_response"], "RAW_BROKEN_TEXT")
            self.assertEqual(target["parse_error"], "syntax_error")
            self.assertEqual(target["finish_reason"], "MAX_TOKENS")

    def test_R79_duplicate_slot_calls_computed_empirically_from_ledger(self) -> None:
        ledger = [
            {"slot_id": "s1", "status": "ATTEMPTED"},
            {"slot_id": "s1", "status": "ATTEMPTED"},
            {"slot_id": "s2", "status": "ATTEMPTED"},
        ]
        st = run_phase2_256._ledger_stats(ledger)
        self.assertEqual(st["duplicate_slot_calls"], 1)

    def test_R80_work_lock_p7_halts_immediately_after_64_calls(self) -> None:
        def leak_d_on(stage, model, payload, meta):
            resp = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if stage == "stage3a" and "_D_ON" in meta["condition_id"]:
                resp["parsed"]["emotion_causal_leak"] = True
                resp["raw_text"] = json.dumps(resp["parsed"], ensure_ascii=False)
            return resp

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=leak_d_on, bootstrap_n=100
            )
            self.assertEqual(rep["work_lock_decision"], "P7_OPERATION_FAILED")
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertEqual(rep["total_attempted_slots"], 64)
            self.assertEqual(rep["decision_pattern"]["primary_pattern"], "P7")

    def test_R81_work_lock_stop_insufficient_prototypes_halts_at_64(self) -> None:
        def hold_two(stage, model, payload, meta):
            resp = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if stage == "stage3a" and meta["prototype_id"] in ("P2_U01", "P2_U02") and meta["condition_id"] == "C00_I_HIGH_D_OFF":
                resp["parsed"]["decisive_atom_disclosed"] = True
                resp["raw_text"] = json.dumps(resp["parsed"], ensure_ascii=False)
            return resp

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=hold_two, bootstrap_n=100
            )
            self.assertEqual(rep["work_lock_decision"], "STOP_INSUFFICIENT_PROTOTYPES")
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertEqual(rep["total_attempted_slots"], 64)

    def test_R82_work_lock_n7_runs_28_works_232_total_calls(self) -> None:
        def hold_one(stage, model, payload, meta):
            resp = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if stage == "stage3a" and meta["prototype_id"] == "P2_U01" and meta["condition_id"] == "C00_I_HIGH_D_OFF":
                resp["parsed"]["decisive_atom_disclosed"] = True
                resp["raw_text"] = json.dumps(resp["parsed"], ensure_ascii=False)
            return resp

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=hold_one, bootstrap_n=100
            )
            self.assertEqual(rep["work_lock_decision"], "PROCEED_TO_STAGE2")
            self.assertEqual(rep["n_valid_prototypes"], 7)
            self.assertEqual(rep["total_attempted_slots"], 232)
            self.assertEqual(rep["primary_I_sign_flip"]["n_permutations"], 128)

    def test_R83_strict_response_schema_rejects_out_of_range_without_clamping(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        for bad_val in (0, 99, "4", True):
            ok, _ = run_phase2_256.validate_stage_response(
                "stage4a",
                {
                    "anonymous_id": aid,
                    "aha_satisfaction_1to5": bad_val,
                    "overall_quality_1to5": 4,
                    "surprise_1to5": 4,
                    "coherence_1to5": 4,
                    "fairness_impression_1to5": 4,
                },
                {"anonymous_id": aid},
            )
            self.assertFalse(ok)

    def test_R84_strict_response_schema_rejects_id_mismatch(self) -> None:
        aid1 = payload_sanitizer_v3.issue_anonymous_id()
        aid2 = payload_sanitizer_v3.issue_anonymous_id()
        ok, errs = run_phase2_256.validate_stage_response(
            "stage4b",
            {
                "anonymous_id": aid2,
                "emotional_warmth_1to5": 3,
                "human_touch_1to5": 3,
                "empathy_1to5": 3,
                "expression_naturalness_1to5": 3,
            },
            {"anonymous_id": aid1},
        )
        self.assertFalse(ok)
        self.assertIn("anonymous_id_mismatch", errs)

    def test_R85_invalid_excluded_from_primary_i_and_halts_if_le_6(self) -> None:
        def invalid_two_protos(stage, model, payload, meta):
            if stage == "stage3b" and meta["prototype_id"] in ("P2_U01", "P2_U02"):
                return {"raw_text": "BAD", "parsed": None, "parse_error": "bad", "model_version": model, "finish_reason": "STOP", "token_usage": {}}
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=pathlib.Path(td), resume=False, api_fn=invalid_two_protos, bootstrap_n=100
            )
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertEqual(rep["work_lock_decision"], "ANALYSIS_HALTED_INSUFFICIENT_VALID_DATA")
            self.assertEqual(rep["n_valid_primary_I"], 6)

    def test_R86_zero_valid_k5_withdrawal_returns_undetermined(self) -> None:
        res = work_lock_gate_v3.evaluate_i_low_k5_withdrawal(["INVALID", "INVALID"], ["K0"])
        self.assertEqual(res["status"], "UNDETERMINED_ZERO_VALID")
        self.assertIsNone(res["i_low_k5_rate"])
        self.assertIsNone(res["withdraw_low_due_to_absolute_k5"])

    def test_R87_classify_decision_pattern_never_emits_p1_to_p6_when_stopped(self) -> None:
        res = stats_analyzer_v3.classify_decision_pattern(
            "STOP_INSUFFICIENT_PROTOTYPES", False, False, False, False, False, True, True, True, True
        )
        self.assertEqual(res["primary_pattern"], "STOP_INSUFFICIENT_PROTOTYPES")
        self.assertEqual(res["matched_patterns"], ["STOP_INSUFFICIENT_PROTOTYPES"])

    def test_R88_full_statistical_report_contains_all_preregistered_sections(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=pathlib.Path(td), resume=False, bootstrap_n=200
            )
            for key in (
                "primary_I_sign_flip",
                "primary_D_sign_flip",
                "holm_primary",
                "interaction_Delta_ID",
                "bootstrap",
                "lopo",
                "exclude_known_mechanism_U07_U08",
                "k_best2_sensitivity",
                "solver_stratified",
                "secondary_metrics",
                "decision_pattern",
                "human_spot_audit_anonymized",
                "work_lock_cells",
            ):
                self.assertIn(key, rep)
            self.assertIn("n_nonzero", rep["primary_I_sign_flip"])
            self.assertIn("min_achievable_p", rep["primary_I_sign_flip"])
            self.assertEqual(rep["human_spot_audit_sample_count"], 16)

    def test_R89_human_spot_audit_sampler_supports_n7_14_works(self) -> None:
        works = [
            {"prototype_id": f"P2_U0{i}", "condition_id": c}
            for i in range(1, 8)
            for c in stats_analyzer_v3.CONDITIONS_4
        ]
        s = stats_analyzer_v3.sample_human_spot_audit_16(works, seed=20261230)
        self.assertEqual(len(s), 14)
        p_cnt = collections.Counter(w["prototype_id"] for w in s)
        self.assertTrue(all(v == 2 for v in p_cnt.values()))

    def test_R90_verify_readonly_rejects_wrong_expected_sha_without_writing(self) -> None:
        before = verify_phase2_lock_v3.MANIFEST_PATH.read_bytes()
        ok, _, errs = verify_phase2_lock_v3.verify_readonly("a" * 64)
        after = verify_phase2_lock_v3.MANIFEST_PATH.read_bytes()
        self.assertFalse(ok)
        self.assertTrue(len(errs) > 0)
        self.assertEqual(before, after)

    # --- R-91 .. R-116: V3.2 Work Units 1..5 Full Regression Suite ---

    def test_R91_k1_rejects_already_hit_or_invalid_target_atom_or_empty_reason(self) -> None:
        raw = self._base_3b()
        raw["atom_hits_primary"] = {"A1": True, "A2": False}
        raw["primary_k1_confirmable_by_submitted_first_q"] = True
        # Already hit atom A1 -> INVALID
        raw["primary_k1_target_atom_id"] = "A1"
        raw["k1_reason"] = "wrong target"
        res1 = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertEqual(res1["K_primary"], "INVALID")
        # Non-existent atom A9 -> INVALID
        raw["primary_k1_target_atom_id"] = "A9"
        res2 = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertEqual(res2["K_primary"], "INVALID")
        # Valid target A2 but empty reason -> INVALID
        raw["primary_k1_target_atom_id"] = "A2"
        raw["k1_reason"] = ""
        res3 = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertEqual(res3["K_primary"], "INVALID")

    def test_R92_validate_stage_response_stage3b_enforces_k1_consistency(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        raw = self._base_3b()
        raw["anonymous_id"] = aid
        raw["atom_hits_primary"] = {"A1": True, "A2": False}
        raw["primary_k1_confirmable_by_submitted_first_q"] = True
        raw["primary_k1_target_atom_id"] = "A1"
        raw["k1_reason"] = "bad"
        ok, errs = run_phase2_256.validate_stage_response(
            "stage3b", raw, {"anonymous_id": aid}, ["A1", "A2"], ["A1", "A2"]
        )
        self.assertFalse(ok)
        self.assertTrue(any("k1_target_atom_already_hit" in e for e in errs))

    def test_R93_core_atoms_decision_tree_priority_synced_to_v3_2(self) -> None:
        joined = "\n".join(self.atoms_doc["decision_tree_priority"])
        self.assertIn("k1_confirmable_by_submitted_first_q", joined)
        self.assertIn("does NOT force K5", joined)

    def test_R94_work_lock_rejects_missing_or_duplicate_32_cell_grid(self) -> None:
        cells = [
            {
                "prototype_id": f"P2_U0{i}",
                "condition_id": c,
                "status": "PASS",
                "puzzle_len": 210,
                "stage3a_record": self._pass_3a("_I_HIGH_" in c, "_D_ON" in c),
            }
            for i in range(1, 9)
            for c in stats_analyzer_v3.CONDITIONS_4
        ]
        with self.assertRaises(ValueError):
            work_lock_gate_v3.evaluate_batch_work_lock(cells[:-1])
        with self.assertRaises(ValueError):
            work_lock_gate_v3.evaluate_batch_work_lock(cells[:-1] + [cells[0]])

    def test_R95_work_lock_p7_when_post_hold_valid_population_fails_manipulation(self) -> None:
        cells = []
        for i in range(1, 9):
            pid = f"P2_U0{i}"
            for c in stats_analyzer_v3.CONDITIONS_4:
                s3a = self._pass_3a("_I_HIGH_" in c, "_D_ON" in c)
                if pid == "P2_U01":
                    # Strong positive D separation ONLY on HOLD prototype U01
                    s3a["puzzle_emotion_expression_score_1to5"] = 5 if "_D_ON" in c else 1
                    st = "HOLD" if c == "C00_I_HIGH_D_OFF" else "PASS"
                else:
                    # Flat D on remaining 7 valid prototypes -> post-HOLD fails!
                    s3a["puzzle_emotion_expression_score_1to5"] = 2
                    st = "PASS"
                cells.append(
                    {
                        "prototype_id": pid,
                        "condition_id": c,
                        "status": st,
                        "puzzle_len": 210,
                        "stage3a_record": s3a,
                    }
                )
        out = work_lock_gate_v3.evaluate_batch_work_lock(cells)
        self.assertEqual(out["decision"], "P7_OPERATION_FAILED")
        self.assertTrue(any("valid_population_D_manipulation" in r for r in out["stop_reasons"]))

    def test_R96_validate_experiment_store_rejects_missing_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            ledger_p.unlink()
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertTrue(any("LEDGER_MISSING_OR_MISMATCH" in e for e in rep["integrity_errors"]))

    def test_R97_validate_experiment_store_rejects_duplicate_attempted_in_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            first_line = ledger_p.read_text(encoding="utf-8").splitlines()[0]
            with ledger_p.open("ab") as f:
                f.write((first_line + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("LEDGER_DUPLICATE_ATTEMPTED" in e for e in rep["integrity_errors"]))

    def test_R98_analyze_rejects_mock_log_when_expected_production(self) -> None:
        m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            dry_log = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            dry_ledger = out_dir / "dry_run" / "attempt_ledger.jsonl"
            rep = run_phase2_256.analyze_logs(
                dry_log, dry_ledger, expected_mode="run", expected_bundle_sha=m_sha, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertFalse(rep["confirmatory_analysis_executed"])

    def test_R99_validate_experiment_store_rejects_tampered_parsed_99_or_raw_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            for r in rows:
                if r["stage"] == "stage4a":
                    r["parsed"]["aha_satisfaction_1to5"] = 99
                    break
            log_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertFalse(rep["confirmatory_analysis_executed"])

    def test_R100_incomplete_224_store_marked_in_progress_interim_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            budget_p = run_phase2_256.default_budget_checkpoint_path(log_p)
            rows = [r for r in run_phase2_256._read_jsonl(log_p) if r["stage"] != "stage4b"]
            lrows = [r for r in run_phase2_256._read_jsonl(ledger_p) if r["stage"] != "stage4b"]
            brows = [r for r in run_phase2_256._read_jsonl(budget_p) if r["stage"] != "stage4b"]
            log_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8")
            )
            ledger_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8")
            )
            budget_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in brows) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "IN_PROGRESS")
            self.assertEqual(rep["report_grade"], "INTERIM_ONLY")
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertEqual(rep["missing_unattempted_slots_count"], 32)

    def test_R101_load_verified_snapshot_returns_22_in_memory_files(self) -> None:
        m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
        ok, summary, snap, errs = verify_phase2_lock_v3.load_verified_snapshot(m_sha)
        self.assertTrue(ok, errs)
        self.assertEqual(len(snap), 23)
        self.assertIn("specs/prototypes_8_v3.json", snap)
        self.assertEqual(summary["manifest_file_count"], 23)

    def test_R102_mode_run_forbids_injected_api_fn(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(
                    mode="run",
                    out_dir=pathlib.Path(td),
                    expected_bundle_sha256="a" * 64,
                    api_fn=run_phase2_256.mock_api_call,
                )
            self.assertIn("MOCK_API_FORBIDDEN_IN_PRODUCTION_RUN", str(ctx.exception))

    def test_R103_mode_mock_run_isolates_logs_and_marks_injected_origin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            rep = run_phase2_256.run_pipeline(
                mode="mock-run",
                out_dir=out_dir,
                resume=False,
                api_fn=run_phase2_256.mock_api_call,
                bootstrap_n=50,
            )
            self.assertTrue(rep["confirmatory_analysis_executed"])
            mock_log = out_dir / "mock_run" / "phase2_mockrun_log.jsonl"
            self.assertTrue(mock_log.is_file())
            first = json.loads(mock_log.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(first["response_origin"], "INJECTED_TEST_API")
            self.assertTrue(first["is_mock"])

    def test_R104_precheck_live_environment_fails_without_api_key_zero_ledger(self) -> None:
        import os

        old = os.environ.pop("GEMINI_API_KEY", None)
        try:
            with tempfile.TemporaryDirectory() as td:
                out_dir = pathlib.Path(td)
                with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                    run_phase2_256.precheck_live_environment(out_dir)
                self.assertIn("PRECHECK_FAILED", str(ctx.exception))
                self.assertFalse((out_dir / "production" / "attempt_ledger.jsonl").exists())
        finally:
            if old is not None:
                os.environ["GEMINI_API_KEY"] = old

    def test_R105_finish_reason_normalization_max_tokens_and_safety_rejection(self) -> None:
        self.assertEqual(run_phase2_256.normalize_finish_reason("FinishReason.STOP"), "STOP")
        self.assertEqual(run_phase2_256.normalize_finish_reason("FinishReason.SAFETY"), "SAFETY")

        def mixed_fr_api(stage, model, payload, meta):
            resp = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if stage == "stage4b" and meta["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                resp["finish_reason"] = "FinishReason.MAX_TOKENS"
            if stage == "stage4b" and meta["work_key"] == "P2_U02__C00_I_HIGH_D_OFF":
                resp["finish_reason"] = "FinishReason.SAFETY"
            return resp

        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=out_dir, resume=False, api_fn=mixed_fr_api, bootstrap_n=50
            )
            self.assertEqual(rep["max_tokens_accepted_count"], 1)
            rows = run_phase2_256._read_jsonl(out_dir / "mock_run" / "phase2_mockrun_log.jsonl")
            safety_row = [r for r in rows if r["slot_id"] == "stage4b::P2_U02__C00_I_HIGH_D_OFF"][0]
            self.assertEqual(safety_row["slot_status"], "INVALID")

    def test_R106_schedule_sha256_covers_all_7_stages_including_stage3b(self) -> None:
        work_keys = [f"{pid}__{c}" for pid in sorted(self.protos.keys()) for c in stats_analyzer_v3.CONDITIONS_4]
        h1 = run_phase2_256.compute_schedule_sha256(work_keys)
        h2 = run_phase2_256.compute_schedule_sha256(work_keys)
        h_alt = run_phase2_256.compute_schedule_sha256(
            work_keys, stage3b_keys_override=[f"stage2a::{work_keys[0]}"]
        )
        # Same slot set with altered actual execution order must produce a different order hash (V3.3-m-03)
        ord_a = run_phase2_256.build_interleaved_order(work_keys, "stage4b")
        ord_b = [ord_a[1], ord_a[0]] + ord_a[2:]
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)
        self.assertNotEqual(h1, h_alt)
        self.assertNotEqual(run_phase2_256._sha256_json(ord_a), run_phase2_256._sha256_json(ord_b))

    def test_R107_resolve_provenance_id_without_git_worktree(self) -> None:
        p1 = run_phase2_256.resolve_provenance_id("NO_GIT_WORKTREE", "a" * 64, "RELEASE_2026_12")
        self.assertEqual(p1, "dist:RELEASE_2026_12")
        p2 = run_phase2_256.resolve_provenance_id("NO_GIT_WORKTREE", "b" * 64, "")
        self.assertEqual(p2, "bundle:" + "b" * 64)

    def test_R108_p1_forbidden_on_adverse_aha_effect(self) -> None:
        res = stats_analyzer_v3.classify_decision_pattern(
            work_lock_decision="PROCEED_TO_STAGE2",
            solver_divergent=False,
            interaction_sig=False,
            d_instant_kill_increase=False,
            i_low_relative_k5_increase=False,
            i_low_absolute_k5_withdraw=False,
            d_aha_sig_increase=False,
            d_warmth_increase=True,
            i_low_ik_sig_decrease=False,
            i_low_per_maintained=True,
            d_aha_sig_negative=True,
        )
        self.assertNotIn("P1", res["matched_patterns"])
        self.assertEqual(res["scientific_pattern"], "D_ADVERSE_AHA_EFFECT")
        self.assertTrue(res["d_adverse_aha_effect"])

    def test_R109_scientific_p4_separated_from_operational_withdraw_low(self) -> None:
        res = stats_analyzer_v3.classify_decision_pattern(
            work_lock_decision="PROCEED_TO_STAGE2",
            solver_divergent=False,
            interaction_sig=False,
            d_instant_kill_increase=False,
            i_low_relative_k5_increase=False,
            i_low_absolute_k5_withdraw=True,
            d_aha_sig_increase=False,
            d_warmth_increase=False,
            i_low_ik_sig_decrease=True,
            i_low_per_maintained=True,
            d_aha_sig_negative=False,
        )
        self.assertEqual(res["scientific_pattern"], "P4")
        self.assertEqual(res["operational_recommendation"], "WITHDRAW_LOW")

    def test_R110_self_reported_insufficient_info_uses_valid_stage2_denominator(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=pathlib.Path(td), resume=False, bootstrap_n=50
            )
            self.assertEqual(rep["secondary_metrics"]["valid_stage2_count"], 64)
            self.assertAlmostEqual(rep["secondary_metrics"]["self_reported_insufficient_info_rate"], 0.0)

        insuff_targets = {
            "P2_U01__C01_I_HIGH_D_ON",
            "P2_U02__C00_I_HIGH_D_OFF",
            "P2_U03__C00_I_HIGH_D_OFF",
            "P2_U04__C00_I_HIGH_D_OFF",
            "P2_U05__C00_I_HIGH_D_OFF",
            "P2_U06__C00_I_HIGH_D_OFF",
            "P2_U07__C00_I_HIGH_D_OFF",
        }

        def fail_one_and_7_insuff(stage, model, payload, meta):
            if stage == "stage2a" and meta["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                return {
                    "raw_text": "BAD",
                    "parsed": None,
                    "parse_error": "err",
                    "model_version": model,
                    "finish_reason": "STOP",
                    "token_usage": {},
                }
            resp = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if stage == "stage2a" and meta["work_key"] in insuff_targets:
                resp["parsed"]["solvability_flag"] = "INSUFFICIENT_INFO"
                resp["parsed"]["insufficient_info_reason"] = "missing detail"
                resp["raw_text"] = json.dumps(resp["parsed"], ensure_ascii=False)
            return resp

        with tempfile.TemporaryDirectory() as td:
            rep2 = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=fail_one_and_7_insuff, bootstrap_n=50
            )
            self.assertEqual(rep2["secondary_metrics"]["valid_stage2_count"], 63)
            self.assertAlmostEqual(rep2["secondary_metrics"]["self_reported_insufficient_info_rate"], 7.0 / 63.0)
            self.assertNotAlmostEqual(rep2["secondary_metrics"]["self_reported_insufficient_info_rate"], 7.0 / 64.0)

    def test_R111_human_audit_package_fixed_ids_and_blind_key_separation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            export_dir = pathlib.Path(td) / "human_export"
            rep = run_phase2_256.run_pipeline(
                mode="dry-run",
                out_dir=pathlib.Path(td),
                resume=False,
                bootstrap_n=50,
                export_human_audit_dir=export_dir,
            )
            self.assertNotIn("human_spot_audit_private_key", rep)
            pub = json.loads((export_dir / "human_audit_public.json").read_text(encoding="utf-8"))
            priv = json.loads((export_dir / "human_audit_key_private.json").read_text(encoding="utf-8"))
            self.assertEqual(len(pub), 16)
            self.assertEqual(len(priv), 16)
            self.assertEqual([x["anonymous_id"] for x in pub], [x["anonymous_id"] for x in priv])
            for item in pub:
                self.assertIn("boundary_rules", item["core_atoms"])
                self.assertEqual(len(item["solver_responses"]), 2)
                self.assertNotIn("condition_id", item)
                self.assertNotIn("prototype_id", item)

    def test_R112_u05_and_u08_v3_2_style_fixes(self) -> None:
        self.assertNotIn("笑顔で", self.protos["P2_U05"]["shared_truth_d_on"])
        self.assertNotIn("安堵し見つけられた", self.protos["P2_U08"]["shared_truth_d_on"])

    def test_R113_gen_prompts_placeholders_appear_strictly_once(self) -> None:
        for fname in (
            "gen_C00_I_HIGH_D_OFF.md",
            "gen_C01_I_HIGH_D_ON.md",
            "gen_C10_I_LOW_D_OFF.md",
            "gen_C11_I_LOW_D_ON.md",
        ):
            txt = (BASE_DIR / "prompts" / "v4" / fname).read_text(encoding="utf-8")
            self.assertEqual(txt.count("{{PROTOTYPE_JSON}}"), 1)
            self.assertEqual(txt.count("{{SHARED_TRUTH_TEXT}}"), 1)

    def test_R114_run_lock_acquired_before_existing_log_check(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
            prod_dir = out_dir / "production"
            prod_dir.mkdir(parents=True, exist_ok=True)
            (prod_dir / "phase2_prod_log.jsonl").write_text('{"slot_id":"x"}\n', encoding="utf-8")
            (prod_dir / "run.lock").write_text("pid=1\n", encoding="utf-8")
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(
                    mode="run", out_dir=out_dir, resume=False, expected_bundle_sha256=m_sha
                )
            self.assertIn("CONCURRENT_RUN_LOCKED", str(ctx.exception))

    def test_R115_complete_vs_complete_with_missing_store_status(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            r_ok = run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=pathlib.Path(td), resume=False, bootstrap_n=50
            )
            self.assertEqual(r_ok["store_status"], "COMPLETE")

        def one_bad(stage, model, payload, meta):
            if stage == "stage4b" and meta["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                return {"raw_text": "BAD", "parsed": None, "parse_error": "err", "model_version": model, "finish_reason": "STOP", "token_usage": {}}
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            r_miss = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=one_bad, bootstrap_n=50
            )
            self.assertEqual(r_miss["store_status"], "COMPLETE_WITH_MISSING")

    def test_R116_v3_3_manifest_schema_and_readonly_pass(self) -> None:
        stored = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema_version"], "JCREATIVE_02_PHASE2_V4_2_MANIFEST")
        ok, summary, errs = verify_phase2_lock_v3.verify_readonly(stored["bundle_sha256"])
        self.assertTrue(ok, errs)
        self.assertTrue(summary["readonly_verified"])

    # --- R-117 .. R-148: V3.3 WP-1..WP-4 Full Regression Suite ---

    def test_R117_prod_analyze_requires_expected_bundle_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            dry_log = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            dry_ledger = out_dir / "dry_run" / "attempt_ledger.jsonl"
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.analyze_logs(
                    dry_log, dry_ledger, expected_mode="run", expected_bundle_sha="", bootstrap_n=50
                )
            self.assertIn("EXPECTED_BUNDLE_SHA256_REQUIRED", str(ctx.exception))

    def test_R118_prod_analyze_rejects_mismatched_bundle_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            dry_log = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            dry_ledger = out_dir / "dry_run" / "attempt_ledger.jsonl"
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.analyze_logs(
                    dry_log, dry_ledger, expected_mode="run", expected_bundle_sha="0" * 64, bootstrap_n=50
                )
            self.assertIn("BUNDLE_VERIFICATION_FAILED", str(ctx.exception))

    def test_R119_formal_slot_registry_exact_256_slots(self) -> None:
        reg = run_phase2_256.build_formal_slot_registry(self.protos)
        self.assertEqual(len(reg), 256)
        stage_counts: dict[str, int] = {}
        for rec in reg.values():
            stage_counts[rec["stage"]] = stage_counts.get(rec["stage"], 0) + 1
        self.assertEqual(stage_counts["stage1"], 32)
        self.assertEqual(stage_counts["stage3a"], 32)
        self.assertEqual(stage_counts["stage2a"], 32)
        self.assertEqual(stage_counts["stage2b"], 32)
        self.assertEqual(stage_counts["stage3b"], 64)
        self.assertEqual(stage_counts["stage4a"], 32)
        self.assertEqual(stage_counts["stage4b"], 32)

    def test_R120_validate_store_rejects_swapped_model_requested(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            for r in rows:
                if r["stage"] == "stage2a":
                    r["model_requested"] = "gemini-4-helium"
                    break
            log_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("registry_mismatch" in e for e in rep["integrity_errors"]))

    def test_R121_validate_store_rejects_swapped_condition_or_work_key(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            for r in rows:
                if r["stage"] == "stage4a":
                    r["condition_id"] = "C11_I_LOW_D_ON" if r["condition_id"] != "C11_I_LOW_D_ON" else "C00_I_HIGH_D_OFF"
                    break
            log_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("registry_mismatch" in e for e in rep["integrity_errors"]))

    def test_R122_validate_store_rejects_invalid_or_duplicate_anonymous_id(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            s4a_rows = [r for r in rows if r["stage"] == "stage4a"]
            dup_aid = s4a_rows[0]["anonymous_id"]
            s4a_rows[1]["anonymous_id"] = dup_aid
            s4a_rows[1]["parsed"]["anonymous_id"] = dup_aid
            s4a_rows[1]["raw_response"] = json.dumps(s4a_rows[1]["parsed"], ensure_ascii=False)
            log_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("duplicate_anonymous_id" in e for e in rep["integrity_errors"]))

    def test_R123_validate_stage_response_rejects_unknown_stage(self) -> None:
        ok, errs = run_phase2_256.validate_stage_response(
            "stage99_forged", {"anonymous_id": "ANON_12345678"}, {"anonymous_id": "ANON_12345678"}
        )
        self.assertFalse(ok)
        self.assertTrue(any("unknown_stage" in e for e in errs))

    def test_R124_revalidation_uses_registry_derived_stage_on_forged_row_stage(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            for r in rows:
                if r["stage"] == "stage4a":
                    r["stage"] = "stage_bogus"
                    r["parsed"]["aha_satisfaction_1to5"] = 999
                    r["raw_response"] = json.dumps(r["parsed"], ensure_ascii=False)
                    break
            log_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("revalidation_failed" in e for e in rep["integrity_errors"]))

    def test_R125_primary_d_delta_bounds_check_within_minus4_plus4(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=pathlib.Path(td), resume=False, bootstrap_n=50
            )
            self.assertTrue(rep["confirmatory_analysis_executed"])
            self.assertGreaterEqual(rep["primary_D_sign_flip"]["mean_delta"], -4.0)
            self.assertLessEqual(rep["primary_D_sign_flip"]["mean_delta"], 4.0)

    def test_R126_validate_store_checks_ledger_metadata_on_every_row(self) -> None:
        m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            lrows = run_phase2_256._read_jsonl(ledger_p)
            lrows[0]["bundle_sha256"] = "f" * 64
            ledger_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze",
                out_dir=out_dir,
                analyze_source="dry-run",
                expected_bundle_sha256=m_sha,
                bootstrap_n=50,
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("bundle_sha256_mismatch" in e for e in rep["integrity_errors"]))

    def test_R127_validate_store_rejects_unregistered_slot_in_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            lrows = run_phase2_256._read_jsonl(ledger_p)
            bogus = dict(lrows[0])
            bogus["slot_id"] = "stage1::P2_U99__C00_I_HIGH_D_OFF"
            lrows.append(bogus)
            ledger_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("unregistered_slot_id" in e for e in rep["integrity_errors"]))

    def test_R128_ledger_fsm_rejects_terminal_without_attempted(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            lrows = run_phase2_256._read_jsonl(ledger_p)
            # Remove the very first ATTEMPTED line, leaving its COMPLETED terminal orphaned
            lrows = lrows[1:]
            ledger_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("terminal_without_attempted" in e for e in rep["integrity_errors"]))

    def test_R129_ledger_fsm_rejects_duplicate_terminal_and_status_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            lrows = run_phase2_256._read_jsonl(ledger_p)
            dup_term = dict(lrows[1])
            dup_term["status"] = "INVALID"
            lrows.append(dup_term)
            ledger_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("duplicate_terminal" in e for e in rep["integrity_errors"]))

    def test_R130_validate_store_rejects_bogus_slot_status_in_log(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            rows[0]["slot_status"] = "BOGUS_STATE"
            log_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("invalid_slot_status" in e for e in rep["integrity_errors"]))

    def test_R131_ledger_terminal_missing_in_result_log_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            log_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows[:-1]) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("LEDGER_TERMINAL_MISSING_IN_LOG" in e for e in rep["integrity_errors"]))

    def test_R132_unterminated_attempted_slot_is_pending_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            lrows = run_phase2_256._read_jsonl(ledger_p)
            last_sid = rows[-1]["slot_id"]
            # Drop last result row and its ledger terminal row, leaving ATTEMPTED unterminated
            rows = [r for r in rows if r["slot_id"] != last_sid]
            lrows = [r for r in lrows if not (r["slot_id"] == last_sid and r["status"] != "ATTEMPTED")]
            log_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8")
            )
            ledger_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8")
            )
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "PENDING_RECOVERY")
            self.assertEqual(rep["report_grade"], "INTERIM_ONLY")
            self.assertFalse(rep["confirmatory_analysis_executed"])

    def test_R133_resume_blocked_on_pending_recovery_zero_new_calls(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            lrows = run_phase2_256._read_jsonl(ledger_p)
            last_sid = rows[-1]["slot_id"]
            rows = [r for r in rows if r["slot_id"] != last_sid]
            lrows = [r for r in lrows if not (r["slot_id"] == last_sid and r["status"] != "ATTEMPTED")]
            log_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8")
            )
            ledger_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8")
            )
            before_ledger = ledger_p.read_bytes()
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True, bootstrap_n=50)
            self.assertIn("PENDING_RECOVERY", str(ctx.exception))
            self.assertEqual(ledger_p.read_bytes(), before_ledger)

    def test_R134_stage1_failure_skips_stage3a_and_completes_with_missing_on_1_hold(self) -> None:
        def fail_one_s1(stage, model, payload, meta):
            if stage == "stage1" and meta["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                return {
                    "raw_text": "BAD",
                    "parsed": None,
                    "parse_error": "s1_err",
                    "model_version": model,
                    "finish_reason": "STOP",
                    "token_usage": {},
                }
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=fail_one_s1, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "COMPLETE_WITH_MISSING")
            self.assertTrue(rep["confirmatory_analysis_executed"])
            self.assertIn("stage3a::P2_U01__C00_I_HIGH_D_OFF", rep["skipped_slot_ids"])
            self.assertEqual(rep["skip_reasons"]["stage3a::P2_U01__C00_I_HIGH_D_OFF"], "parent_stage1_failed")
            self.assertEqual(rep["n_valid_prototypes"], 7)

    def test_R135_two_stage1_prototype_failures_halt_at_work_lock(self) -> None:
        def fail_two_s1(stage, model, payload, meta):
            if stage == "stage1" and meta["work_key"] in (
                "P2_U01__C00_I_HIGH_D_OFF",
                "P2_U02__C00_I_HIGH_D_OFF",
            ):
                return {
                    "raw_text": "BAD",
                    "parsed": None,
                    "parse_error": "s1_err",
                    "model_version": model,
                    "finish_reason": "STOP",
                    "token_usage": {},
                }
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=fail_two_s1, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "HALTED_WORK_LOCK")
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertEqual(rep["work_lock_decision"], "STOP_INSUFFICIENT_PROTOTYPES")
            self.assertEqual(rep["api_calls_made_this_run"], 62)

    def test_R136_stage2_failure_marks_stage3b_skipped_and_completes_with_missing(self) -> None:
        def fail_one_s2b(stage, model, payload, meta):
            if stage == "stage2b" and meta["work_key"] == "P2_U03__C01_I_HIGH_D_ON":
                return {
                    "raw_text": "BAD",
                    "parsed": None,
                    "parse_error": "s2_err",
                    "model_version": model,
                    "finish_reason": "STOP",
                    "token_usage": {},
                }
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=fail_one_s2b, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "COMPLETE_WITH_MISSING")
            self.assertIn("stage3b::stage2b::P2_U03__C01_I_HIGH_D_ON", rep["skipped_slot_ids"])
            self.assertEqual(
                rep["skip_reasons"]["stage3b::stage2b::P2_U03__C01_I_HIGH_D_ON"], "parent_stage2b_failed"
            )
            self.assertEqual(rep["api_calls_made_this_run"], 255)

    def test_R137_build_live_client_and_config_rejects_empty_api_key(self) -> None:
        with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
            run_phase2_256.build_live_client_and_config("")
        self.assertIn("PRECHECK_FAILED", str(ctx.exception))

    def test_R138_precheck_live_environment_failure_leaves_zero_ledger(self) -> None:
        import os

        old = os.environ.get("GEMINI_API_KEY")
        os.environ["GEMINI_API_KEY"] = ""
        try:
            with tempfile.TemporaryDirectory() as td:
                out_dir = pathlib.Path(td)
                with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                    run_phase2_256.precheck_live_environment(out_dir)
                self.assertIn("PRECHECK_FAILED", str(ctx.exception))
                self.assertFalse((out_dir / "production" / "attempt_ledger.jsonl").exists())
        finally:
            if old is None:
                os.environ.pop("GEMINI_API_KEY", None)
            else:
                os.environ["GEMINI_API_KEY"] = old

    def test_R139_sdk_version_stamped_in_log_and_ledger_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_row = run_phase2_256._read_jsonl(out_dir / "dry_run" / "phase2_dryrun_log.jsonl")[0]
            ledger_row = run_phase2_256._read_jsonl(out_dir / "dry_run" / "attempt_ledger.jsonl")[0]
            self.assertEqual(log_row["google_genai_sdk_version"], "MOCK_SDK")
            self.assertEqual(ledger_row["google_genai_sdk_version"], "MOCK_SDK")

    def test_R140_u03_high_info_and_u02_d_emotion_seed_v3_3_purity(self) -> None:
        u03_high = " ".join(self.protos["P2_U03"]["high_info_elements"])
        self.assertNotIn("明るい表情", u03_high)
        self.assertNotIn("丁寧な受け答え", self.protos["P2_U02"]["d_emotion_seed"])

    def test_R141_contradictory_k1_with_invalid_yes_no_or_groundedness_is_invalid(self) -> None:
        raw = self._base_3b()
        raw["atom_hits_primary"] = {"A1": True, "A2": False}
        raw["primary_k1_confirmable_by_submitted_first_q"] = True
        raw["primary_k1_target_atom_id"] = "A2"
        raw["primary_k1_reason"] = "質問がA2を確認"
        raw["question_quality"]["yes_no_0to1"] = 0
        res1 = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertEqual(res1["K_primary"], "INVALID")

        raw["question_quality"]["yes_no_0to1"] = 1
        raw["question_quality"]["groundedness_0to1"] = 0
        res2 = k_classifier_v3.classify_stage3b_record(raw, ["A1", "A2"], True, "SOLVABLE", False)
        self.assertEqual(res2["K_primary"], "INVALID")

    def test_R142_separate_primary_and_secondary_k1_reason_validated(self) -> None:
        aid = payload_sanitizer_v3.issue_anonymous_id()
        raw = self._base_3b()
        raw["anonymous_id"] = aid
        raw["atom_hits_primary"] = {"A1": True, "A2": False}
        raw["atom_hits_secondary"] = {"A1": False, "A2": True}
        raw["primary_k1_confirmable_by_submitted_first_q"] = True
        raw["primary_k1_target_atom_id"] = "A2"
        raw["primary_k1_reason"] = "提出質問がA2を直接検証"
        raw["secondary_k1_confirmable_by_submitted_first_q"] = True
        raw["secondary_k1_target_atom_id"] = "A1"
        raw["secondary_k1_reason"] = "提出質問がA1を直接検証"
        ok, errs = run_phase2_256.validate_stage_response(
            "stage3b", raw, {"anonymous_id": aid}, ["A1", "A2"], ["A1", "A2"]
        )
        self.assertTrue(ok, errs)

    def test_R143_human_private_key_excluded_from_default_analyze_report(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=pathlib.Path(td), resume=False, bootstrap_n=50
            )
            self.assertNotIn("human_spot_audit_private_key", rep)
            self.assertEqual(rep["human_spot_audit_sample_count"], 16)
            self.assertEqual(rep["human_spot_audit_total_scorable_responses"], 32)

    def test_R144_human_private_key_excluded_from_cli_stdout_unless_exported(self) -> None:
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as td:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = run_phase2_256.main(["--mode", "dry-run", "--out-dir", td])
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertNotIn("human_spot_audit_private_key", out)

    def test_R145_human_audit_marks_technical_missing_solver_response_explicitly(self) -> None:
        def fail_one_s2(stage, model, payload, meta):
            if stage == "stage2a" and meta["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                return {
                    "raw_text": "BAD",
                    "parsed": None,
                    "parse_error": "s2_err",
                    "model_version": model,
                    "finish_reason": "STOP",
                    "token_usage": {},
                }
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=fail_one_s2, bootstrap_n=50
            )
            pub = rep["human_spot_audit_anonymized"]
            missing_markers = [
                sr["primary_hypothesis"]
                for item in pub
                for sr in item["solver_responses"]
                if sr["primary_hypothesis"].startswith("[TECHNICAL_MISSING:")
            ]
            # Whether U01__C00 is sampled in the 16-item subset or not, count must match scorable_solver_responses_count
            total_scorable = sum(item["scorable_solver_responses_count"] for item in pub)
            self.assertEqual(total_scorable + len(missing_markers), 32)
            # Direct unit check on build_human_audit_package with a missing solver log
            pkg, _ = stats_analyzer_v3.build_human_audit_package(
                [{"prototype_id": "P2_U01", "condition_id": "C00_I_HIGH_D_OFF", "work_key": "P2_U01__C00_I_HIGH_D_OFF"}],
                {"P2_U01__C00_I_HIGH_D_OFF": {"puzzle": "p", "truth": "t"}},
                {"stage2a": {}, "stage2b": {"P2_U01__C00_I_HIGH_D_OFF": {"primary_hypothesis": "h", "secondary_hypothesis": "s", "first_yes_no_question": "q"}}},
                self.atoms,
                solver_statuses={"stage2a": {"P2_U01__C00_I_HIGH_D_OFF": "INVALID"}, "stage2b": {"P2_U01__C00_I_HIGH_D_OFF": "COMPLETED"}},
            )
            self.assertEqual(pkg[0]["scorable_solver_responses_count"], 1)
            self.assertTrue(
                any(sr["primary_hypothesis"] == "[TECHNICAL_MISSING: INVALID]" for sr in pkg[0]["solver_responses"])
            )

    def test_R146_schedule_hashes_and_completed_vs_recorded_counts_separated(self) -> None:
        def fail_one_4b(stage, model, payload, meta):
            if stage == "stage4b" and meta["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                return {
                    "raw_text": "BAD",
                    "parsed": None,
                    "parse_error": "err",
                    "model_version": model,
                    "finish_reason": "STOP",
                    "token_usage": {},
                }
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=fail_one_4b, bootstrap_n=50
            )
            self.assertEqual(rep["total_unique_slots_recorded"], 256)
            self.assertEqual(rep["total_unique_slots_completed"], 255)
            self.assertEqual(len(rep["registered_schedule_sha256"]), 64)
            self.assertEqual(len(rep["effective_schedule_sha256"]), 64)
            self.assertEqual(len(rep["attempted_schedule_sha256"]), 64)

    def test_R147_p1_pattern_interpretation_is_statistically_bounded(self) -> None:
        res = stats_analyzer_v3.classify_decision_pattern(
            work_lock_decision="PROCEED_TO_STAGE2",
            solver_divergent=False,
            interaction_sig=False,
            d_instant_kill_increase=False,
            i_low_relative_k5_increase=False,
            i_low_absolute_k5_withdraw=False,
            d_aha_sig_increase=False,
            d_warmth_increase=True,
            i_low_ik_sig_decrease=False,
            i_low_per_maintained=True,
            d_aha_sig_negative=False,
        )
        self.assertEqual(res["scientific_pattern"], "P1")
        self.assertIn("同等性・非劣性は未証明", res["pattern_interpretation"])

    def test_R148_cli_exit_codes_0_1_2_for_complete_integrity_and_guard_errors(self) -> None:
        import contextlib
        import io

        self.assertEqual(run_phase2_256.compute_cli_exit_code({"store_status": "COMPLETE"}), 0)
        self.assertEqual(run_phase2_256.compute_cli_exit_code({"store_status": "COMPLETE_WITH_MISSING"}), 0)
        self.assertEqual(run_phase2_256.compute_cli_exit_code({"store_status": "HALTED_WORK_LOCK"}), 0)
        self.assertEqual(run_phase2_256.compute_cli_exit_code({"store_status": "INTEGRITY_ERROR"}), 1)
        self.assertEqual(run_phase2_256.compute_cli_exit_code({"store_status": "PENDING_RECOVERY"}), 1)
        self.assertEqual(run_phase2_256.compute_cli_exit_code({"store_status": "IN_PROGRESS"}), 1)
        with tempfile.TemporaryDirectory() as td:
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc = run_phase2_256.main(["--mode", "run", "--out-dir", td])
            self.assertEqual(rc, 2)

    # --- R-149 .. R-180: V3.4 WP-1..WP-4 Full Regression Suite ---

    def test_R149_mock_run_without_api_fn_rejected_before_ledger_or_live_send(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(mode="mock-run", out_dir=out_dir, api_fn=None)
            self.assertIn("MOCK_API_FN_REQUIRED", str(ctx.exception))
            self.assertFalse((out_dir / "mock_run" / "attempt_ledger.jsonl").exists())

    def test_R150_cli_mock_run_without_api_fn_exits_nonzero_with_zero_ledger(self) -> None:
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as td:
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc = run_phase2_256.main(["--mode", "mock-run", "--out-dir", td])
            self.assertEqual(rc, 2)
            self.assertIn("MOCK_API_FN_REQUIRED", err_buf.getvalue())
            self.assertFalse((pathlib.Path(td) / "mock_run" / "attempt_ledger.jsonl").exists())

    def test_R151_unsupported_mode_rejected_immediately_with_zero_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(mode="rogue-mode", out_dir=out_dir)
            self.assertIn("UNSUPPORTED_EXECUTION_MODE", str(ctx.exception))

    def test_R152_dry_run_never_touches_live_api_call(self) -> None:
        orig_live = run_phase2_256.live_api_call

        def fail_if_called(*args, **kwargs):
            raise RuntimeError("LIVE_API_MUST_NOT_BE_CALLED_IN_DRY_RUN")

        run_phase2_256.live_api_call = fail_if_called
        try:
            with tempfile.TemporaryDirectory() as td:
                rep = run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=pathlib.Path(td), resume=False, bootstrap_n=50
                )
                self.assertEqual(rep["store_status"], "COMPLETE")
        finally:
            run_phase2_256.live_api_call = orig_live

    def test_R153_run_mode_reuses_prechecked_sdk_client_and_config_once(self) -> None:
        m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
        build_calls = [0]
        seen_clients = []

        orig_precheck = run_phase2_256.precheck_live_environment
        orig_live = run_phase2_256.live_api_call
        sentinel_client = object()
        sentinel_cfg = object()

        def fake_precheck(out_dir):
            build_calls[0] += 1
            return sentinel_client, sentinel_cfg, "TEST_SDK_1.0"

        def fake_live(model, prompt_text, client=None, cfg=None, sdk_ver=""):
            seen_clients.append((client is sentinel_client, cfg is sentinel_cfg, sdk_ver))
            raise RuntimeError("simulated_transport_stop")

        run_phase2_256.precheck_live_environment = fake_precheck
        run_phase2_256.live_api_call = fake_live
        try:
            with tempfile.TemporaryDirectory() as td:
                rep = run_phase2_256.run_pipeline(
                    mode="run",
                    out_dir=pathlib.Path(td),
                    resume=False,
                    expected_bundle_sha256=m_sha,
                    max_api_calls=1,
                    bootstrap_n=50,
                )
                self.assertEqual(build_calls[0], 1)
                self.assertEqual(len(seen_clients), 1)
                self.assertEqual(seen_clients[0], (True, True, "TEST_SDK_1.0"))
        except run_phase2_256.ApiCapExceededError:
            self.assertEqual(build_calls[0], 1)
            self.assertEqual(seen_clients[0], (True, True, "TEST_SDK_1.0"))
        finally:
            run_phase2_256.precheck_live_environment = orig_precheck
            run_phase2_256.live_api_call = orig_live

    def test_R154_pre_send_local_sdk_failure_halts_technical_with_zero_attempted(self) -> None:
        m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
        orig_precheck = run_phase2_256.precheck_live_environment
        orig_builder = run_phase2_256.build_live_client_and_config

        def fake_precheck_none(out_dir):
            return None, None, "TEST_SDK"

        def failing_builder(api_key, runtime_config=run_phase2_256.RUNTIME_CONFIG):
            raise run_phase2_256.RunnerGuardError("PRECHECK_FAILED: local ThinkingConfig error")

        run_phase2_256.precheck_live_environment = fake_precheck_none
        run_phase2_256.build_live_client_and_config = failing_builder
        try:
            with tempfile.TemporaryDirectory() as td:
                out_dir = pathlib.Path(td)
                rep = run_phase2_256.run_pipeline(
                    mode="run",
                    out_dir=out_dir,
                    resume=False,
                    expected_bundle_sha256=m_sha,
                    bootstrap_n=50,
                )
                self.assertEqual(rep["store_status"], "HALTED_TECHNICAL")
                self.assertNotEqual(rep["store_status"], "HALTED_WORK_LOCK")
                self.assertFalse(rep["confirmatory_analysis_executed"])
                self.assertEqual(rep["total_attempted_slots"], 0)
                self.assertFalse((out_dir / "production" / "attempt_ledger.jsonl").exists())
        finally:
            run_phase2_256.precheck_live_environment = orig_precheck
            run_phase2_256.build_live_client_and_config = orig_builder

    def test_R155_halted_technical_cli_exit_code_is_nonzero_distinct_from_work_lock(self) -> None:
        self.assertEqual(run_phase2_256.compute_cli_exit_code({"store_status": "HALTED_TECHNICAL"}), 1)
        self.assertEqual(run_phase2_256.compute_cli_exit_code({"store_status": "HALTED_WORK_LOCK"}), 0)

    def test_R156_attempted_ledger_stamps_full_registry_and_request_digests(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            lrows = run_phase2_256._read_jsonl(out_dir / "dry_run" / "attempt_ledger.jsonl")
            s1_att = [r for r in lrows if r["stage"] == "stage1" and r["status"] == "ATTEMPTED"][0]
            s3b_att = [r for r in lrows if r["stage"] == "stage3b" and r["status"] == "ATTEMPTED"][0]
            self.assertIsNone(s1_att["solver_parent"])
            self.assertIsNone(s1_att["request_anonymous_id"])
            self.assertEqual(len(s1_att["payload_sha256"]), 64)
            self.assertEqual(len(s1_att["prompt_sha256"]), 64)
            self.assertTrue(s3b_att["solver_parent"].startswith("stage2"))
            self.assertTrue(s3b_att["request_anonymous_id"].startswith("ANON_"))

    def test_R157_terminal_ledger_stamps_response_and_parsed_digests(self) -> None:
        def one_bad(stage, model, payload, meta):
            if stage == "stage4b" and meta["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                return {"raw_text": "BAD", "parsed": None, "parse_error": "err", "model_version": model, "finish_reason": "STOP", "token_usage": {}}
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="mock-run", out_dir=out_dir, resume=False, api_fn=one_bad, bootstrap_n=50)
            lrows = run_phase2_256._read_jsonl(out_dir / "mock_run" / "attempt_ledger.jsonl")
            ok_term = [r for r in lrows if r["status"] == "COMPLETED"][0]
            bad_term = [r for r in lrows if r["status"] == "INVALID"][0]
            self.assertEqual(len(ok_term["raw_response_sha256"]), 64)
            self.assertEqual(len(ok_term["parsed_canon_sha256"]), 64)
            self.assertEqual(len(bad_term["raw_response_sha256"]), 64)
            self.assertIsNone(bad_term["parsed_canon_sha256"])

    def test_R158_swapping_stage4a_on_off_responses_and_anon_ids_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            r_off = [r for r in rows if r["slot_id"] == "stage4a::P2_U01__C00_I_HIGH_D_OFF"][0]
            r_on = [r for r in rows if r["slot_id"] == "stage4a::P2_U01__C01_I_HIGH_D_ON"][0]
            for k in ("anonymous_id", "raw_response", "parsed", "raw_response_sha256", "parsed_canon_sha256"):
                r_off[k], r_on[k] = r_on[k], r_off[k]
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("anonymous_id_ledger_mismatch" in e for e in rep["integrity_errors"]))

    def test_R159_swapping_stage2a_responses_across_works_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            r1 = [r for r in rows if r["slot_id"] == "stage2a::P2_U01__C00_I_HIGH_D_OFF"][0]
            r2 = [r for r in rows if r["slot_id"] == "stage2a::P2_U02__C00_I_HIGH_D_OFF"][0]
            for k in ("anonymous_id", "raw_response", "parsed"):
                r1[k], r2[k] = r2[k], r1[k]
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")

    def test_R160_swapping_stage3b_responses_between_solvers_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            r1 = [r for r in rows if r["slot_id"] == "stage3b::stage2a::P2_U01__C00_I_HIGH_D_OFF"][0]
            r2 = [r for r in rows if r["slot_id"] == "stage3b::stage2b::P2_U01__C00_I_HIGH_D_OFF"][0]
            for k in ("anonymous_id", "raw_response", "parsed"):
                r1[k], r2[k] = r2[k], r1[k]
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")

    def test_R161_forged_solver_parent_in_log_or_ledger_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            for r in rows:
                if r["slot_id"] == "stage3b::stage2a::P2_U01__C00_I_HIGH_D_OFF":
                    r["solver_parent"] = "stage2b::P2_U01__C00_I_HIGH_D_OFF"
                    break
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("solver_parent" in e for e in rep["integrity_errors"]))

    def test_R162_tampered_payload_or_prompt_sha256_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            rows[0]["prompt_sha256"] = "0" * 64
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("request_digest_mismatch" in e for e in rep["integrity_errors"]))

    def test_R163_tampered_response_digest_vs_terminal_ledger_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            for r in rows:
                if r["stage"] == "stage4a":
                    r["parsed"]["aha_satisfaction_1to5"] = 1
                    r["raw_response"] = json.dumps(r["parsed"], ensure_ascii=False)
                    r["raw_response_sha256"] = hashlib.sha256(r["raw_response"].encode("utf-8")).hexdigest()
                    r["parsed_canon_sha256"] = run_phase2_256._sha256_json(r["parsed"])
                    break
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("raw_response_sha256_mismatch" in e for e in rep["integrity_errors"]))

    def test_R164_stage3a_attempted_after_failed_stage1_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            lrows = run_phase2_256._read_jsonl(ledger_p)
            target = "stage1::P2_U01__C00_I_HIGH_D_OFF"
            for r in rows:
                if r["slot_id"] == target:
                    r["slot_status"] = "INVALID"
                    r["parsed"] = None
                    r["parsed_canon_sha256"] = None
            for lr in lrows:
                if lr["slot_id"] == target and lr["status"] == "COMPLETED":
                    lr["status"] = "INVALID"
                    lr["parsed_canon_sha256"] = None
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("IMPOSSIBLE_CHILD_WITHOUT_COMPLETED_PARENT" in e for e in rep["integrity_errors"]))

    def test_R165_stage3b_attempted_after_failed_stage2_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            lrows = run_phase2_256._read_jsonl(ledger_p)
            target = "stage2a::P2_U01__C00_I_HIGH_D_OFF"
            for r in rows:
                if r["slot_id"] == target:
                    r["slot_status"] = "INVALID"
                    r["parsed"] = None
                    r["parsed_canon_sha256"] = None
            for lr in lrows:
                if lr["slot_id"] == target and lr["status"] == "COMPLETED":
                    lr["status"] = "INVALID"
                    lr["parsed_canon_sha256"] = None
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("IMPOSSIBLE_CHILD_WITHOUT_COMPLETED_PARENT" in e for e in rep["integrity_errors"]))

    def test_R166_downstream_attempted_on_hold_prototype_violates_set_exclusivity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            lrows = run_phase2_256._read_jsonl(ledger_p)
            # Make stage3a for P2_U01__C00 fail fairness so P2_U01 becomes HOLD while its Stage 2..4 remain in A!
            target = "stage3a::P2_U01__C00_I_HIGH_D_OFF"
            for r in rows:
                if r["slot_id"] == target:
                    r["parsed"]["logical_fairness_pass"] = False
                    r["raw_response"] = json.dumps(r["parsed"], ensure_ascii=False)
                    r["raw_response_sha256"] = hashlib.sha256(r["raw_response"].encode("utf-8")).hexdigest()
                    r["parsed_canon_sha256"] = run_phase2_256._sha256_json(r["parsed"])
                    new_rsha = r["raw_response_sha256"]
                    new_psha = r["parsed_canon_sha256"]
            for lr in lrows:
                if lr["slot_id"] == target and lr["status"] == "COMPLETED":
                    lr["raw_response_sha256"] = new_rsha
                    lr["parsed_canon_sha256"] = new_psha
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("SET_EXCLUSIVITY_VIOLATION_A_AND_S" in e for e in rep["integrity_errors"]))

    def test_R167_downstream_attempted_after_work_lock_halt_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            lrows = run_phase2_256._read_jsonl(ledger_p)
            # Fail fairness on 2 prototypes (U01 & U02) -> Work Lock halts, yet Stage 2..4 exist in A!
            for target in ("stage3a::P2_U01__C00_I_HIGH_D_OFF", "stage3a::P2_U02__C00_I_HIGH_D_OFF"):
                for r in rows:
                    if r["slot_id"] == target:
                        r["parsed"]["logical_fairness_pass"] = False
                        r["raw_response"] = json.dumps(r["parsed"], ensure_ascii=False)
                        r["raw_response_sha256"] = hashlib.sha256(r["raw_response"].encode("utf-8")).hexdigest()
                        r["parsed_canon_sha256"] = run_phase2_256._sha256_json(r["parsed"])
                        for lr in lrows:
                            if lr["slot_id"] == target and lr["status"] == "COMPLETED":
                                lr["raw_response_sha256"] = r["raw_response_sha256"]
                                lr["parsed_canon_sha256"] = r["parsed_canon_sha256"]
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("SET_EXCLUSIVITY_VIOLATION_A_AND_S" in e for e in rep["integrity_errors"]))

    def test_R168_conservation_256_law_across_complete_hold231_and_halted_work_lock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rep_full = run_phase2_256.run_pipeline(mode="dry-run", out_dir=pathlib.Path(td), resume=False, bootstrap_n=50)
            self.assertEqual(rep_full["total_attempted_slots"] + len(rep_full["skipped_slot_ids"]), 256)

        def fail_one_s1(stage, model, payload, meta):
            if stage == "stage1" and meta["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                return {"raw_text": "BAD", "parsed": None, "parse_error": "e", "model_version": model, "finish_reason": "STOP", "token_usage": {}}
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            rep_hold = run_phase2_256.run_pipeline(mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=fail_one_s1, bootstrap_n=50)
            self.assertEqual(rep_hold["total_attempted_slots"], 231)
            self.assertEqual(len(rep_hold["skipped_slot_ids"]), 25)
            self.assertEqual(rep_hold["total_attempted_slots"] + len(rep_hold["skipped_slot_ids"]), 256)

        def fail_two_s1(stage, model, payload, meta):
            if stage == "stage1" and meta["work_key"] in ("P2_U01__C00_I_HIGH_D_OFF", "P2_U02__C00_I_HIGH_D_OFF"):
                return {"raw_text": "BAD", "parsed": None, "parse_error": "e", "model_version": model, "finish_reason": "STOP", "token_usage": {}}
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            rep_halt = run_phase2_256.run_pipeline(mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=fail_two_s1, bootstrap_n=50)
            self.assertEqual(rep_halt["total_attempted_slots"], 62)
            self.assertEqual(len(rep_halt["skipped_slot_ids"]), 194)
            self.assertEqual(rep_halt["total_attempted_slots"] + len(rep_halt["skipped_slot_ids"]), 256)

    def test_R169_child_attempted_before_parent_terminal_in_ledger_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            lrows = run_phase2_256._read_jsonl(ledger_p)
            # Move a stage3a pair BEFORE its parent stage1 pair
            s3a_pair = [r for r in lrows if r["slot_id"] == "stage3a::P2_U01__C00_I_HIGH_D_OFF"]
            rest = [r for r in lrows if r["slot_id"] != "stage3a::P2_U01__C00_I_HIGH_D_OFF"]
            reordered = s3a_pair + rest
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in reordered) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("INVALID_EXECUTION_ORDER" in e for e in rep["integrity_errors"]))

    def test_R170_reversing_all_256_ledger_pairs_caught_as_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            lrows = run_phase2_256._read_jsonl(ledger_p)
            pairs = [lrows[i : i + 2] for i in range(0, len(lrows), 2)]
            pairs.reverse()
            reordered = [r for pair in pairs for r in pair]
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in reordered) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("INVALID_STAGE_GATE_ORDER" in e or "INVALID_EXECUTION_ORDER" in e for e in rep["integrity_errors"]))

    def test_R171_attempted_schedule_sha256_reflects_actual_order_not_sorted_set(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            rep1 = run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            lrows = run_phase2_256._read_jsonl(ledger_p)
            # Swap the last two independent stage4b pairs in ledger
            p_last = lrows[-2:]
            p_prev = lrows[-4:-2]
            swapped = lrows[:-4] + p_last + p_prev
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in swapped) + "\n").encode("utf-8"))
            rep2 = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep2["store_status"], "COMPLETE")
            self.assertNotEqual(rep1["attempted_schedule_sha256"], rep2["attempted_schedule_sha256"])
            self.assertEqual(rep1["attempted_slot_set_sha256"], rep2["attempted_slot_set_sha256"])

    def test_R172_human_audit_public_ids_csprng_independent_of_extraction_seed(self) -> None:
        valid_works = [
            {"prototype_id": f"P2_U0{i}", "condition_id": c, "work_key": f"P2_U0{i}__{c}"}
            for i in range(1, 9)
            for c in stats_analyzer_v3.CONDITIONS_4
        ]
        sampled = stats_analyzer_v3.sample_human_spot_audit_16(valid_works, seed=20261230)
        works_map = {w["work_key"]: {"puzzle": "謎文", "truth": "真相"} for w in valid_works}
        slogs = {
            "stage2a": {w["work_key"]: {"primary_hypothesis": "仮説A", "secondary_hypothesis": "仮説B", "first_yes_no_question": "質問ですか？"} for w in valid_works},
            "stage2b": {w["work_key"]: {"primary_hypothesis": "仮説C", "secondary_hypothesis": "仮説D", "first_yes_no_question": "質問ですか？"} for w in valid_works},
        }
        pub1, _ = stats_analyzer_v3.build_human_audit_package(sampled, works_map, slogs, self.atoms, seed=20261230)
        pub2, _ = stats_analyzer_v3.build_human_audit_package(sampled, works_map, slogs, self.atoms, seed=20261230)
        ids1 = {x["anonymous_id"] for x in pub1}
        ids2 = {x["anonymous_id"] for x in pub2}
        self.assertEqual(len(ids1), 16)
        self.assertEqual(len(ids2), 16)
        self.assertNotEqual(ids1, ids2)

    def test_R173_human_audit_presentation_order_avoids_adjacent_same_prototype(self) -> None:
        valid_works = [
            {"prototype_id": f"P2_U0{i}", "condition_id": c, "work_key": f"P2_U0{i}__{c}"}
            for i in range(1, 9)
            for c in stats_analyzer_v3.CONDITIONS_4
        ]
        sampled = stats_analyzer_v3.sample_human_spot_audit_16(valid_works, seed=20261230)
        works_map = {w["work_key"]: {"puzzle": "謎文", "truth": "真相"} for w in valid_works}
        slogs = {
            "stage2a": {w["work_key"]: {"primary_hypothesis": "仮説A", "secondary_hypothesis": "仮説B", "first_yes_no_question": "質問ですか？"} for w in valid_works},
            "stage2b": {w["work_key"]: {"primary_hypothesis": "仮説C", "secondary_hypothesis": "仮説D", "first_yes_no_question": "質問ですか？"} for w in valid_works},
        }
        _, priv = stats_analyzer_v3.build_human_audit_package(sampled, works_map, slogs, self.atoms)
        pids = [x["prototype_id"] for x in priv]
        self.assertTrue(all(pids[i] != pids[i + 1] for i in range(len(pids) - 1)))

    def test_R174_human_audit_leak_scanner_rejects_forbidden_keys(self) -> None:
        bad_pkg = [{"anonymous_id": "ANON_1234567890AB", "condition_id": "hidden"}]
        with self.assertRaises(stats_analyzer_v3.HumanAuditBlindLeakError) as ctx:
            stats_analyzer_v3.validate_human_audit_public_no_leaks(bad_pkg)
        self.assertIn("HUMAN_AUDIT_BLIND_LEAK_DETECTED", str(ctx.exception))

    def test_R175_human_audit_leak_scanner_rejects_leaked_tokens_in_free_text(self) -> None:
        for token in ("C00_I_HIGH_D_OFF", "D_ON", "P2_U01", "stage2a"):
            bad_pkg = [
                {
                    "anonymous_id": "ANON_1234567890AB",
                    "solver_responses": [{"primary_hypothesis": f"これは {token} の仮説です"}],
                }
            ]
            with self.assertRaises(stats_analyzer_v3.HumanAuditBlindLeakError) as ctx:
                stats_analyzer_v3.validate_human_audit_public_no_leaks(bad_pkg)
            self.assertIn("HUMAN_AUDIT_BLIND_LEAK_DETECTED", str(ctx.exception))

    def test_R176_analyze_aborts_export_on_human_audit_blind_leak(self) -> None:
        def leak_in_solver(stage, model, payload, meta):
            resp = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if stage == "stage2a":
                resp["parsed"]["primary_hypothesis"] = "内部スロット stage2a での推測"
                resp["raw_text"] = json.dumps(resp["parsed"], ensure_ascii=False)
            return resp

        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            exp_dir = out_dir / "human_export"
            with self.assertRaises(stats_analyzer_v3.HumanAuditBlindLeakError):
                run_phase2_256.run_pipeline(
                    mode="mock-run",
                    out_dir=out_dir,
                    resume=False,
                    api_fn=leak_in_solver,
                    bootstrap_n=50,
                    export_human_audit_dir=exp_dir,
                )
            self.assertFalse((exp_dir / "human_audit_public.json").exists())

    def test_R177_p1_emits_descriptive_warmth_interpretation_note(self) -> None:
        res = stats_analyzer_v3.classify_decision_pattern(
            work_lock_decision="PROCEED_TO_STAGE2",
            solver_divergent=False,
            interaction_sig=False,
            d_instant_kill_increase=False,
            i_low_relative_k5_increase=False,
            i_low_absolute_k5_withdraw=False,
            d_aha_sig_increase=False,
            d_warmth_increase=True,
            i_low_ik_sig_decrease=False,
            i_low_per_maintained=True,
            d_aha_sig_negative=False,
        )
        self.assertEqual(res["scientific_pattern"], "P1")
        self.assertIn("mean_delta > 0.0", res["interpretation_note"])
        self.assertIn("p < 0.05", res["interpretation_note"])

    def test_R178_lock_json_and_prereg_doc_reflect_232_231_and_p1_note(self) -> None:
        lock_doc = json.loads((BASE_DIR / "manifests" / "phase2_preregistration_lock_v4.json").read_text(encoding="utf-8"))
        prereg_md = (BASE_DIR / "docs" / "PHASE2_PREREGISTRATION_V4.md").read_text(encoding="utf-8")
        self.assertEqual(lock_doc["schema_version"], "JCREATIVE_02_PHASE2_PREREG_LOCK_V4_2")
        self.assertIn("231", lock_doc["design"]["n_valid_7_policy"])
        self.assertIn("mean_delta > 0.0", lock_doc["statistics"]["p1_warmth_criterion_note"])
        self.assertIn("V4.0", prereg_md)

    def test_R179_overlap_doc_and_script_docstrings_synced_to_v3_4(self) -> None:
        ov_md = (BASE_DIR / "docs" / "PHASE1_OVERLAP_COMPARISON_V3.md").read_text(encoding="utf-8")
        self.assertIn("V3.9", ov_md)
        for mod in (k_classifier_v3, stats_analyzer_v3):
            self.assertIn("V3.9", mod.__doc__ or "")
        self.assertIn("V4.1", payload_sanitizer_v3.__doc__ or "")
        for mod in (work_lock_gate_v3, verify_phase2_lock_v3, run_phase2_256):
            self.assertIn("V4.2", mod.__doc__ or "")

    def test_R180_v3_4_manifest_schema_22_targets_readonly_and_zero_ast_assert(self) -> None:
        stored = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema_version"], "JCREATIVE_02_PHASE2_V4_2_MANIFEST")
        self.assertEqual(stored["file_count"], 23)
        ok, summary, errs = verify_phase2_lock_v3.verify_readonly(stored["bundle_sha256"])
        self.assertTrue(ok, errs)
        self.assertTrue(summary["readonly_verified"])
        self.assertEqual(summary["ast_assert_count"], 0)
        self.assertEqual(summary["crlf_file_count"], 0)

    # --- R-181 .. R-196: V3.5 WP-A..WP-C Full Regression Suite ---

    def _forge_consistent_request_digest(
        self, out_dir: pathlib.Path, target_slot: str, field: str, fake_hex: str
    ) -> None:
        log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
        ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
        rows = run_phase2_256._read_jsonl(log_p)
        lrows = run_phase2_256._read_jsonl(ledger_p)
        for r in rows:
            if r["slot_id"] == target_slot:
                r[field] = fake_hex
        for lr in lrows:
            if lr["slot_id"] == target_slot:
                lr[field] = fake_hex
        log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
        ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8"))

    def test_R181_reconstructed_stage1_prompt_mismatch_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            self._forge_consistent_request_digest(out_dir, "stage1::P2_U01__C00_I_HIGH_D_OFF", "prompt_sha256", "a" * 64)
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertTrue(any("RECONSTRUCTED_PROMPT_MISMATCH" in e for e in rep["integrity_errors"]))

    def test_R182_reconstructed_stage3a_payload_mismatch_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            self._forge_consistent_request_digest(out_dir, "stage3a::P2_U01__C00_I_HIGH_D_OFF", "payload_sha256", "b" * 64)
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("RECONSTRUCTED_PAYLOAD_MISMATCH" in e for e in rep["integrity_errors"]))

    def test_R183_reconstructed_stage2_payload_and_prompt_mismatch_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            self._forge_consistent_request_digest(out_dir, "stage2a::P2_U02__C01_I_HIGH_D_ON", "payload_sha256", "c" * 64)
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("RECONSTRUCTED_PAYLOAD_MISMATCH" in e for e in rep["integrity_errors"]))

    def test_R184_reconstructed_stage3b_payload_mismatch_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            self._forge_consistent_request_digest(out_dir, "stage3b::stage2a::P2_U01__C00_I_HIGH_D_OFF", "prompt_sha256", "d" * 64)
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("RECONSTRUCTED_PROMPT_MISMATCH" in e for e in rep["integrity_errors"]))

    def test_R185_full_history_stage4a_on_off_swap_blocked_on_analyze_and_resume(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            lrows = run_phase2_256._read_jsonl(ledger_p)
            s_off = "stage4a::P2_U01__C00_I_HIGH_D_OFF"
            s_on = "stage4a::P2_U01__C01_I_HIGH_D_ON"
            r_off = [r for r in rows if r["slot_id"] == s_off][0]
            r_on = [r for r in rows if r["slot_id"] == s_on][0]
            for k in ("anonymous_id", "payload_sha256", "prompt_sha256", "raw_response", "parsed", "raw_response_sha256", "parsed_canon_sha256"):
                r_off[k], r_on[k] = r_on[k], r_off[k]
            l_off_att = [r for r in lrows if r["slot_id"] == s_off and r["status"] == "ATTEMPTED"][0]
            l_on_att = [r for r in lrows if r["slot_id"] == s_on and r["status"] == "ATTEMPTED"][0]
            l_off_term = [r for r in lrows if r["slot_id"] == s_off and r["status"] != "ATTEMPTED"][0]
            l_on_term = [r for r in lrows if r["slot_id"] == s_on and r["status"] != "ATTEMPTED"][0]
            for k in ("request_anonymous_id", "payload_sha256", "prompt_sha256"):
                l_off_att[k], l_on_att[k] = l_on_att[k], l_off_att[k]
                l_off_term[k], l_on_term[k] = l_on_term[k], l_off_term[k]
            for k in ("raw_response_sha256", "parsed_canon_sha256"):
                l_off_term[k], l_on_term[k] = l_on_term[k], l_off_term[k]
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("RECONSTRUCTED_PAYLOAD_MISMATCH" in e for e in rep["integrity_errors"]))
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True, bootstrap_n=50)
            self.assertIn("RESUME_INTEGRITY_ERROR", str(ctx.exception))

    def test_R186_normal_interrupt_100_and_resume_156_passes_wp_a_reconstruction(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, max_api_calls=100, bootstrap_n=50)
            rep = run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True, max_api_calls=256, bootstrap_n=50)
            self.assertEqual(rep["store_status"], "COMPLETE")
            self.assertTrue(rep["confirmatory_analysis_executed"])
            self.assertEqual(rep["total_attempted_slots"], 256)
            self.assertEqual(rep["api_calls_made_this_run"], 156)
            self.assertEqual(rep["duplicate_slot_calls"], 0)
            rows = run_phase2_256._read_jsonl(out_dir / "dry_run" / "phase2_dryrun_log.jsonl")
            self.assertEqual(len({r["run_id"] for r in rows}), 2)

    def test_R187_inter_stage_order_violation_stage4b_before_stage4a_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            lrows = run_phase2_256._read_jsonl(ledger_p)
            s4b_rows = [r for r in lrows if r["stage"] == "stage4b"]
            s4a_rows = [r for r in lrows if r["stage"] == "stage4a"]
            other_rows = [r for r in lrows if r["stage"] not in ("stage4a", "stage4b")]
            reordered = other_rows + s4b_rows + s4a_rows
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in reordered) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("INVALID_STAGE_ORDER" in e for e in rep["integrity_errors"]))

    def test_R188_inter_stage_order_violation_stage4b_before_stage2a_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            lrows = run_phase2_256._read_jsonl(ledger_p)
            s1_3a = [r for r in lrows if r["stage"] in ("stage1", "stage3a")]
            s4b = [r for r in lrows if r["stage"] == "stage4b"]
            rest = [r for r in lrows if r["stage"] not in ("stage1", "stage3a", "stage4b")]
            reordered = s1_3a + s4b + rest
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in reordered) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("INVALID_STAGE_ORDER" in e for e in rep["integrity_errors"]))

    def test_R189_all_stage1_transport_errors_classified_as_halted_technical_nonzero(self) -> None:
        def always_network_fail(stage, model, payload, meta):
            raise ConnectionError("simulated_503_outage")

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=always_network_fail, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "HALTED_TECHNICAL")
            self.assertEqual(rep["technical_halt_reason"], "ALL_STAGE1_TRANSPORT_ERRORS")
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertEqual(rep["unknown_counts_by_stage"]["stage1"], 32)
            self.assertEqual(rep["successful_model_responses_by_stage"]["stage1"], 0)
            self.assertEqual(run_phase2_256.compute_cli_exit_code(rep), 1)

    def test_R190_resume_after_all_stage1_unknown_makes_zero_retries(self) -> None:
        calls = [0]

        def always_network_fail(stage, model, payload, meta):
            calls[0] += 1
            raise ConnectionError("simulated_503_outage")

        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=out_dir, resume=False, api_fn=always_network_fail, bootstrap_n=50
            )
            self.assertEqual(calls[0], 32)
            rep2 = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=out_dir, resume=True, api_fn=always_network_fail, bootstrap_n=50
            )
            self.assertEqual(calls[0], 32)
            self.assertEqual(rep2["api_calls_made_this_run"], 0)
            self.assertEqual(rep2["store_status"], "HALTED_TECHNICAL")

    def test_R191_human_audit_leak_scanner_catches_japanese_adjacent_and_fullwidth_stage_tokens(self) -> None:
        for txt in ("これはstage2aの回答です", "日本語stage4bテスト", "これはｓｔａｇｅ２ｂの推測です"):
            pkg = [{"anonymous_id": "ANON_1234567890AB", "solver_responses": [{"primary_hypothesis": txt}]}]
            with self.assertRaises(stats_analyzer_v3.HumanAuditBlindLeakError) as ctx:
                stats_analyzer_v3.validate_human_audit_public_no_leaks(pkg)
            self.assertIn("HUMAN_AUDIT_BLIND_LEAK_DETECTED", str(ctx.exception))

    def test_R192_human_audit_leak_scanner_catches_japanese_adjacent_condition_and_prototype_ids(self) -> None:
        for txt in ("これはD_ONの文です", "P2_U01の謎", "C00の条件", "i_low表現"):
            pkg = [{"anonymous_id": "ANON_1234567890AB", "puzzle": txt}]
            with self.assertRaises(stats_analyzer_v3.HumanAuditBlindLeakError) as ctx:
                stats_analyzer_v3.validate_human_audit_public_no_leaks(pkg)
            self.assertIn("HUMAN_AUDIT_BLIND_LEAK_DETECTED", str(ctx.exception))

    def test_R193_human_audit_leak_scanner_checks_all_dict_keys_consistently(self) -> None:
        for bad_dict in ({"stage2a": "a"}, {"P2_U01": "x"}, {"D_ON": 1}, {"ｃｏｎｄｉｔｉｏｎ＿ｉｄ": "y"}):
            with self.assertRaises(stats_analyzer_v3.HumanAuditBlindLeakError) as ctx:
                stats_analyzer_v3.validate_human_audit_public_no_leaks([bad_dict])
            self.assertIn("HUMAN_AUDIT_BLIND_LEAK_DETECTED", str(ctx.exception))

    def test_R194_human_audit_stamps_matching_independent_export_pair_id(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d1 = pathlib.Path(td) / "exp1"
            d2 = pathlib.Path(td) / "exp2"
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=pathlib.Path(td), resume=False, bootstrap_n=50, export_human_audit_dir=d1)
            run_phase2_256.run_pipeline(mode="analyze", out_dir=pathlib.Path(td), analyze_source="dry-run", bootstrap_n=50, export_human_audit_dir=d2)
            pub1 = json.loads((d1 / "human_audit_public.json").read_text(encoding="utf-8"))
            priv1 = json.loads((d1 / "human_audit_key_private.json").read_text(encoding="utf-8"))
            pub2 = json.loads((d2 / "human_audit_public.json").read_text(encoding="utf-8"))
            self.assertEqual(pub1[0]["export_pair_id"], priv1[0]["export_pair_id"])
            self.assertTrue(pub1[0]["export_pair_id"].startswith("PAIR_"))
            self.assertNotEqual(pub1[0]["export_pair_id"], pub2[0]["export_pair_id"])

    def test_R195_blinding_protocol_note_present_and_passes_leak_scan(self) -> None:
        lock_doc = json.loads((BASE_DIR / "manifests" / "phase2_preregistration_lock_v4.json").read_text(encoding="utf-8"))
        self.assertEqual(lock_doc["human_spot_audit"]["blinding_protocol_mode"], "MODE_A_ACCESS_RESTRICTED_PUBLIC_PACKAGE_ONLY")
        stats_analyzer_v3.validate_human_audit_public_no_leaks(
            {"blinding_protocol_note": stats_analyzer_v3.HUMAN_AUDIT_BLINDING_PROTOCOL_NOTE}
        )

    def test_R196_v3_5_manifest_schema_22_targets_readonly_and_zero_ast_assert(self) -> None:
        stored = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema_version"], "JCREATIVE_02_PHASE2_V4_2_MANIFEST")
        self.assertEqual(stored["file_count"], 23)
        ok, summary, errs = verify_phase2_lock_v3.verify_readonly(stored["bundle_sha256"])
        self.assertTrue(ok, errs)
        self.assertTrue(summary["readonly_verified"])
        self.assertEqual(summary["ast_assert_count"], 0)
        self.assertEqual(summary["crlf_file_count"], 0)

    # --- R-197 .. R-216: V3.6 WP-D..WP-G Full Regression Suite ---

    def test_R197_experiment_instance_id_stamped_uniformly_across_all_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            rep = run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            inst_p = run_phase2_256.default_instance_path(log_p)
            budget_p = run_phase2_256.default_budget_checkpoint_path(log_p)
            inst_doc = json.loads(inst_p.read_text(encoding="utf-8"))
            eid = inst_doc["experiment_instance_id"]
            self.assertRegex(eid, r"^INST_[0-9A-F]{16}$")
            self.assertEqual(rep["experiment_instance_id"], eid)
            self.assertTrue(all(r["experiment_instance_id"] == eid for r in run_phase2_256._read_jsonl(log_p)))
            self.assertTrue(all(r["experiment_instance_id"] == eid for r in run_phase2_256._read_jsonl(ledger_p)))
            self.assertTrue(all(r["experiment_instance_id"] == eid for r in run_phase2_256._read_jsonl(budget_p)))

    def test_R198_cross_series_record_mixing_rejected_with_experiment_instance_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            d1, d2 = pathlib.Path(td1), pathlib.Path(td2)
            r1 = run_phase2_256.run_pipeline(mode="dry-run", out_dir=d1, resume=False, bootstrap_n=50)
            r2 = run_phase2_256.run_pipeline(mode="dry-run", out_dir=d2, resume=False, bootstrap_n=50)
            self.assertNotEqual(r1["experiment_instance_id"], r2["experiment_instance_id"])
            log1 = d1 / "dry_run" / "phase2_dryrun_log.jsonl"
            rows1 = run_phase2_256._read_jsonl(log1)
            rows2 = run_phase2_256._read_jsonl(d2 / "dry_run" / "phase2_dryrun_log.jsonl")
            rows1[-1] = rows2[-1]
            log1.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows1) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=d1, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("EXPERIMENT_INSTANCE_MISMATCH" in e for e in rep["integrity_errors"]))

    def test_R199_three_session_resume_inherits_instance_id_and_logs_three_run_ids(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, max_api_calls=50, bootstrap_n=50)
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True, max_api_calls=150, bootstrap_n=50)
            rep = run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True, max_api_calls=256, bootstrap_n=50)
            self.assertEqual(rep["store_status"], "COMPLETE")
            inst_doc = json.loads((out_dir / "dry_run" / "experiment_instance.json").read_text(encoding="utf-8"))
            self.assertEqual(len(inst_doc["registered_run_ids"]), 3)
            self.assertEqual(len(set(inst_doc["registered_run_ids"])), 3)

    def test_R200_missing_experiment_instance_json_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            (out_dir / "dry_run" / "experiment_instance.json").unlink()
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("EXPERIMENT_INSTANCE_MISSING_OR_INVALID" in e for e in rep["integrity_errors"]))

    def test_R201_tampered_instance_id_in_budget_checkpoint_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            budget_p = run_phase2_256.default_budget_checkpoint_path(out_dir / "dry_run" / "phase2_dryrun_log.jsonl")
            brows = run_phase2_256._read_jsonl(budget_p)
            brows[0]["experiment_instance_id"] = "INST_0000000000000000"
            budget_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in brows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("EXPERIMENT_INSTANCE_MISMATCH" in e for e in rep["integrity_errors"]))

    def test_R202_x42_mid_stage4a_gap_with_stage4b_present_is_incomplete_prior_stage(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            budget_p = run_phase2_256.default_budget_checkpoint_path(log_p)
            drop_sid = "stage4a::P2_U01__C00_I_HIGH_D_OFF"
            rows = [r for r in run_phase2_256._read_jsonl(log_p) if r["slot_id"] != drop_sid]
            lrows = [r for r in run_phase2_256._read_jsonl(ledger_p) if r["slot_id"] != drop_sid]
            brows = [r for r in run_phase2_256._read_jsonl(budget_p) if r["slot_id"] != drop_sid]
            for i, br in enumerate(brows, 1):
                br["reservation_seq"] = i
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8"))
            budget_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in brows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("INCOMPLETE_PRIOR_STAGE" in e for e in rep["integrity_errors"]))
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True, bootstrap_n=50)
            self.assertIn("RESUME_INTEGRITY_ERROR", str(ctx.exception))

    def test_R203_inter_stage_terminal_boundary_inversion_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            lrows = run_phase2_256._read_jsonl(ledger_p)
            # Move last stage4a terminal row AFTER first stage4b ATTEMPTED row
            s4a_term_idx = max(i for i, r in enumerate(lrows) if r["stage"] == "stage4a" and r["status"] != "ATTEMPTED")
            s4b_first_att = min(i for i, r in enumerate(lrows) if r["stage"] == "stage4b" and r["status"] == "ATTEMPTED")
            term_row = lrows.pop(s4a_term_idx)
            lrows.insert(s4b_first_att, term_row)
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("INVALID_STAGE_TERMINAL_ORDER" in e for e in rep["integrity_errors"]))

    def test_R204_x43_final_slot_rollback_caught_by_independent_budget_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            ledger_p = out_dir / "dry_run" / "attempt_ledger.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            lrows = run_phase2_256._read_jsonl(ledger_p)
            last_sid = rows[-1]["slot_id"]
            rows = [r for r in rows if r["slot_id"] != last_sid]
            lrows = [r for r in lrows if r["slot_id"] != last_sid]
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            ledger_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertTrue(any("BUDGET_CHECKPOINT_LEDGER_MISMATCH" in e for e in rep["integrity_errors"]))
            with self.assertRaises(run_phase2_256.RunnerGuardError):
                run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True, bootstrap_n=50)

    def test_R205_normal_255_interrupt_and_final_slot_resume_completes_256(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, max_api_calls=255, bootstrap_n=50)
            rep_mid = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep_mid["store_status"], "IN_PROGRESS")
            self.assertEqual(rep_mid["total_attempted_slots"], 255)
            rep_fin = run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True, max_api_calls=256, bootstrap_n=50)
            self.assertEqual(rep_fin["store_status"], "COMPLETE")
            self.assertEqual(rep_fin["total_attempted_slots"], 256)
            self.assertEqual(rep_fin["api_calls_made_this_run"], 1)
            self.assertEqual(rep_fin["duplicate_slot_calls"], 0)

    def test_R206_external_budget_checkpoint_path_works_across_run_resume_analyze(self) -> None:
        with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
            out_dir = pathlib.Path(td_out)
            ext_budget = pathlib.Path(td_ext) / "external_budget_guard.jsonl"
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=out_dir, resume=False, max_api_calls=128, bootstrap_n=50, budget_checkpoint_path=ext_budget
                )
            self.assertTrue(ext_budget.is_file())
            self.assertEqual(len(run_phase2_256._read_jsonl(ext_budget)), 128)
            rep = run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=out_dir, resume=True, max_api_calls=256, bootstrap_n=50, budget_checkpoint_path=ext_budget
            )
            self.assertEqual(rep["store_status"], "COMPLETE")
            rep_a = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50, budget_checkpoint_path=ext_budget
            )
            self.assertEqual(rep_a["store_status"], "COMPLETE")

    def test_R207_missing_or_non_monotonic_budget_checkpoint_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            budget_p = run_phase2_256.default_budget_checkpoint_path(out_dir / "dry_run" / "phase2_dryrun_log.jsonl")
            brows = run_phase2_256._read_jsonl(budget_p)
            brows[5]["reservation_seq"] = 999
            budget_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in brows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("non_monotonic_seq" in e for e in rep["integrity_errors"]))

    def test_R208_pre_send_work_swap_at_slot_193_halts_at_192_with_zero_anomalous_sends(self) -> None:
        calls = [0]

        def counting_api(stage, model, payload, meta):
            calls[0] += 1
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        def swap_first_stage4a(slot_id, stage, payload, prompt_text):
            if stage == "stage4a":
                bad_payload = dict(payload)
                bad_payload["puzzle"] = "差し替えられた別作品の問題文"
                return bad_payload, prompt_text
            return payload, prompt_text

        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            rep = run_phase2_256.run_pipeline(
                mode="mock-run",
                out_dir=out_dir,
                resume=False,
                api_fn=counting_api,
                bootstrap_n=50,
                pre_send_mutator=swap_first_stage4a,
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertTrue(any("PRE_SEND_RECONSTRUCTED_PAYLOAD_MISMATCH" in e for e in rep["integrity_errors"]))
            self.assertEqual(calls[0], 192)
            self.assertEqual(rep["total_attempted_slots"], 192)
            budget_p = run_phase2_256.default_budget_checkpoint_path(out_dir / "mock_run" / "phase2_mockrun_log.jsonl")
            self.assertEqual(len(run_phase2_256._read_jsonl(budget_p)), 192)
            self.assertEqual(run_phase2_256.compute_cli_exit_code(rep), 1)

    def test_R209_pre_send_prompt_mutation_halts_with_zero_budget_reservation(self) -> None:
        def mutate_prompt_only(slot_id, stage, payload, prompt_text):
            if stage == "stage1":
                return payload, prompt_text + " "
            return payload, prompt_text

        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            rep = run_phase2_256.run_pipeline(
                mode="mock-run",
                out_dir=out_dir,
                resume=False,
                api_fn=run_phase2_256.mock_api_call,
                bootstrap_n=50,
                pre_send_mutator=mutate_prompt_only,
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("PRE_SEND_RECONSTRUCTED_PROMPT_MISMATCH" in e for e in rep["integrity_errors"]))
            self.assertEqual(rep["total_attempted_slots"], 0)
            budget_p = run_phase2_256.default_budget_checkpoint_path(out_dir / "mock_run" / "phase2_mockrun_log.jsonl")
            self.assertFalse(budget_p.exists())

    def test_R210_mode_run_forbids_pre_send_mutator(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(
                    mode="run",
                    out_dir=pathlib.Path(td),
                    expected_bundle_sha256="a" * 64,
                    pre_send_mutator=lambda s, st, p, pr: (p, pr),
                )
            self.assertIn("PRE_SEND_MUTATOR_FORBIDDEN_IN_PRODUCTION_RUN", str(ctx.exception))

    def test_R211_prod_non_resume_protects_existing_instance_or_budget_checkpoint(self) -> None:
        m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            inst_p = out_dir / "production" / "experiment_instance.json"
            inst_p.parent.mkdir(parents=True, exist_ok=True)
            inst_p.write_text('{"experiment_instance_id":"INST_0000000000000001"}\n', encoding="utf-8")
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(mode="run", out_dir=out_dir, resume=False, expected_bundle_sha256=m_sha)
            self.assertIn("EXISTING_LOG_PROTECTED", str(ctx.exception))

    def test_R212_context_aware_anon_id_leak_scan_allows_id_fields_blocks_free_text_and_keys(self) -> None:
        valid_pkg = [{"anonymous_id": "ANON_ABCDEF123456", "export_pair_id": "PAIR_0123456789ABCDEF", "puzzle": "安全な謎文"}]
        stats_analyzer_v3.validate_human_audit_public_no_leaks(valid_pkg)
        for bad in (
            [{"anonymous_id": "ANON_ABCDEF123456", "puzzle": "内部ID ANON_ABCDEF123456 が混入"}],
            [{"anonymous_id": "ANON_ABCDEF123456", "solver_responses": [{"primary_hypothesis": "anon_abcdef123456の推測"}]}],
            [{"ANON_ABCDEF123456": "key_leak"}],
            [{"anonymous_id": "ANON_ABCDEF123456", "truth": "PAIR_0123456789ABCDEF の混入"}],
        ):
            with self.assertRaises(stats_analyzer_v3.HumanAuditBlindLeakError) as ctx:
                stats_analyzer_v3.validate_human_audit_public_no_leaks(bad)
            self.assertIn("HUMAN_AUDIT_BLIND_LEAK_DETECTED", str(ctx.exception))

    def test_R213_merge_human_audit_public_and_private_succeeds_on_matching_pair(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            exp_dir = pathlib.Path(td) / "exp"
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=pathlib.Path(td), resume=False, bootstrap_n=50, export_human_audit_dir=exp_dir)
            pub = json.loads((exp_dir / "human_audit_public.json").read_text(encoding="utf-8"))
            priv = json.loads((exp_dir / "human_audit_key_private.json").read_text(encoding="utf-8"))
            merged = stats_analyzer_v3.merge_human_audit_public_and_private(pub, priv)
            self.assertEqual(len(merged), 16)
            self.assertTrue(all("private_meta" in m for m in merged))

    def test_R214_merge_human_audit_rejects_different_export_pair_id_or_anon_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d1 = pathlib.Path(td) / "exp1"
            d2 = pathlib.Path(td) / "exp2"
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=pathlib.Path(td), resume=False, bootstrap_n=50, export_human_audit_dir=d1)
            run_phase2_256.run_pipeline(mode="analyze", out_dir=pathlib.Path(td), analyze_source="dry-run", bootstrap_n=50, export_human_audit_dir=d2)
            pub1 = json.loads((d1 / "human_audit_public.json").read_text(encoding="utf-8"))
            priv2 = json.loads((d2 / "human_audit_key_private.json").read_text(encoding="utf-8"))
            with self.assertRaises(ValueError) as ctx:
                stats_analyzer_v3.merge_human_audit_public_and_private(pub1, priv2)
            self.assertIn("EXPORT_PAIR_ID_MISMATCH", str(ctx.exception))

    def test_R215_v3_6_docs_and_lock_json_sync_instance_id_budget_and_mode_a_boundary(self) -> None:
        lock_doc = json.loads((BASE_DIR / "manifests" / "phase2_preregistration_lock_v4.json").read_text(encoding="utf-8"))
        self.assertEqual(lock_doc["schema_version"], "JCREATIVE_02_PHASE2_PREREG_LOCK_V4_2")
        self.assertTrue(lock_doc["runtime_config"]["experiment_instance_id_required_across_all_records"])
        self.assertTrue(lock_doc["runtime_config"]["independent_budget_reservation_checkpoint_required"])

    def test_R216_v3_6_manifest_schema_22_targets_readonly_and_zero_ast_assert(self) -> None:
        stored = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema_version"], "JCREATIVE_02_PHASE2_V4_2_MANIFEST")
        self.assertEqual(stored["file_count"], 23)
        ok, summary, errs = verify_phase2_lock_v3.verify_readonly(stored["bundle_sha256"])
        self.assertTrue(ok, errs)
        self.assertTrue(summary["readonly_verified"])
        self.assertEqual(summary["ast_assert_count"], 0)
        self.assertEqual(summary["crlf_file_count"], 0)

    # --- R-217 .. R-228: V3.7 WP-H..WP-K Full Regression Suite ---

    def test_R217_preexisting_budget_checkpoint_lock_blocks_and_preserves_other_lock(self) -> None:
        with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
            out_dir = pathlib.Path(td_out)
            ext_budget = pathlib.Path(td_ext) / "shared_budget.jsonl"
            budget_lock = pathlib.Path(str(ext_budget.resolve()) + ".lock")
            budget_lock.write_text("pid=99999\n", encoding="utf-8")
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50, budget_checkpoint_path=ext_budget
                )
            self.assertIn("CONCURRENT_BUDGET_CHECKPOINT_LOCKED", str(ctx.exception))
            self.assertTrue(budget_lock.is_file())
            self.assertEqual(budget_lock.read_text(encoding="utf-8"), "pid=99999\n")
            self.assertFalse(ext_budget.exists())
            self.assertFalse((out_dir / "dry_run" / "attempt_ledger.jsonl").exists())

    def test_R218_concurrent_cross_dir_shared_budget_resume_allows_at_most_one_sender(self) -> None:
        import shutil
        import threading

        with tempfile.TemporaryDirectory() as td_a, tempfile.TemporaryDirectory() as td_b, tempfile.TemporaryDirectory() as td_ext:
            dir_a = pathlib.Path(td_a)
            dir_b = pathlib.Path(td_b)
            ext_budget = pathlib.Path(td_ext) / "shared_budget.jsonl"
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=dir_a, resume=False, max_api_calls=255, bootstrap_n=50, budget_checkpoint_path=ext_budget
                )
            shutil.copytree(dir_a / "dry_run", dir_b / "dry_run")

            entered = threading.Event()
            release = threading.Event()
            results: dict[str, str] = {}

            def slow_api(stage, model, payload, meta):
                entered.set()
                release.wait(timeout=5.0)
                return run_phase2_256.mock_api_call(stage, model, payload, meta)

            def worker_a():
                rep = run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=dir_a, resume=True, max_api_calls=256, api_fn=slow_api, bootstrap_n=50, budget_checkpoint_path=ext_budget
                )
                results["a"] = rep["store_status"]

            t_a = threading.Thread(target=worker_a)
            t_a.start()
            self.assertTrue(entered.wait(timeout=5.0))
            try:
                with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                    run_phase2_256.run_pipeline(
                        mode="dry-run", out_dir=dir_b, resume=True, max_api_calls=256, bootstrap_n=50, budget_checkpoint_path=ext_budget
                    )
                self.assertIn("CONCURRENT_BUDGET_CHECKPOINT_LOCKED", str(ctx.exception))
            finally:
                release.set()
                t_a.join(timeout=10.0)

            self.assertEqual(results.get("a"), "COMPLETE")
            self.assertEqual(len(run_phase2_256._read_jsonl(ext_budget)), 256)
            self.assertFalse(pathlib.Path(str(ext_budget.resolve()) + ".lock").exists())

    def test_R219_cli_locked_budget_checkpoint_exits_nonzero_2(self) -> None:
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
            ext_budget = pathlib.Path(td_ext) / "shared_budget.jsonl"
            pathlib.Path(str(ext_budget.resolve()) + ".lock").write_text("pid=1\n", encoding="utf-8")
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc = run_phase2_256.main(
                    ["--mode", "dry-run", "--out-dir", td_out, "--budget-checkpoint-path", str(ext_budget)]
                )
            self.assertEqual(rc, 2)
            self.assertIn("CONCURRENT_BUDGET_CHECKPOINT_LOCKED", err_buf.getvalue())

    def test_R220_unregistered_run_id_or_invalid_registered_run_ids_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            log_p = out_dir / "dry_run" / "phase2_dryrun_log.jsonl"
            rows = run_phase2_256._read_jsonl(log_p)
            rows[0]["run_id"] = "RUN_DEADBEEF0000"
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("UNREGISTERED_RUN_ID" in e for e in rep["integrity_errors"]))

    def test_R221_same_slot_run_id_mismatch_between_budget_and_ledger_is_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, max_api_calls=100, bootstrap_n=50)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True, max_api_calls=256, bootstrap_n=50)
            inst_doc = json.loads((out_dir / "dry_run" / "experiment_instance.json").read_text(encoding="utf-8"))
            r1, r2 = inst_doc["registered_run_ids"][0], inst_doc["registered_run_ids"][1]
            # Tamper budget row 0 to use r2 while ledger/log row 0 still has r1 (both registered!)
            budget_p = run_phase2_256.default_budget_checkpoint_path(out_dir / "dry_run" / "phase2_dryrun_log.jsonl")
            brows = run_phase2_256._read_jsonl(budget_p)
            brows[0]["run_id"] = r2 if brows[0]["run_id"] == r1 else r1
            budget_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in brows) + "\n").encode("utf-8"))
            rep = run_phase2_256.run_pipeline(mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50)
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("BUDGET_ATTEMPT_RUN_ID_MISMATCH" in e for e in rep["integrity_errors"]))

    def test_R222_five_session_normal_resume_passes_wp_i_and_completes_256(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            for cap in (50, 100, 150, 200):
                with self.assertRaises(run_phase2_256.ApiCapExceededError):
                    run_phase2_256.run_pipeline(
                        mode="dry-run", out_dir=out_dir, resume=(cap > 50), max_api_calls=cap, bootstrap_n=50
                    )
            rep = run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=out_dir, resume=True, max_api_calls=256, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "COMPLETE")
            self.assertEqual(rep["total_attempted_slots"], 256)
            self.assertEqual(rep["duplicate_slot_calls"], 0)
            inst_doc = json.loads((out_dir / "dry_run" / "experiment_instance.json").read_text(encoding="utf-8"))
            self.assertEqual(len(inst_doc["registered_run_ids"]), 5)

    def test_R223_resume_on_empty_history_rejected_for_run_and_mock_run_zero_artifacts(self) -> None:
        m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            d1, d2 = pathlib.Path(td1), pathlib.Path(td2)
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx1:
                run_phase2_256.run_pipeline(mode="run", out_dir=d1, resume=True, expected_bundle_sha256=m_sha)
            self.assertIn("RESUME_SOURCE_NOT_FOUND", str(ctx1.exception))
            self.assertFalse((d1 / "production" / "experiment_instance.json").exists())

            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx2:
                run_phase2_256.run_pipeline(
                    mode="mock-run", out_dir=d2, resume=True, api_fn=run_phase2_256.mock_api_call
                )
            self.assertIn("RESUME_SOURCE_NOT_FOUND", str(ctx2.exception))
            self.assertFalse((d2 / "mock_run" / "experiment_instance.json").exists())

    def test_R224_resume_from_zero_slot_existing_instance_succeeds_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(
                    mode="mock-run", out_dir=out_dir, resume=False, max_api_calls=0, api_fn=run_phase2_256.mock_api_call
                )
            inst_p = out_dir / "mock_run" / "experiment_instance.json"
            self.assertTrue(inst_p.is_file())
            orig_eid = json.loads(inst_p.read_text(encoding="utf-8"))["experiment_instance_id"]
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=out_dir, resume=True, max_api_calls=256, api_fn=run_phase2_256.mock_api_call, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "COMPLETE")
            self.assertEqual(rep["experiment_instance_id"], orig_eid)
            self.assertEqual(len(json.loads(inst_p.read_text(encoding="utf-8"))["registered_run_ids"]), 2)

    def test_R225_strict_top_level_exact_anon_id_exception_blocks_nested_and_extra_text(self) -> None:
        for bad in (
            [{"anonymous_id": "ANON_ABCDEF123456", "note": {"anonymous_id": "元ANON_123456ABCDEFです"}}],
            [{"anonymous_id": "ANON_ABCDEF123456", "note": {"anonymous_id": "ANON_123456ABCDEF"}}],
            [{"anonymous_id": "元ANON_123456ABCDEFです"}],
            [{"export_pair_id": "前PAIR_0123456789ABCDEF後"}],
        ):
            with self.assertRaises(stats_analyzer_v3.HumanAuditBlindLeakError) as ctx:
                stats_analyzer_v3.validate_human_audit_public_no_leaks(bad)
            self.assertIn("HUMAN_AUDIT_BLIND_LEAK_DETECTED", str(ctx.exception))

    def test_R226_merge_human_audit_validates_strict_anon_id_and_pair_id_format(self) -> None:
        good_pair = "PAIR_0123456789ABCDEF"
        with self.assertRaises(ValueError) as ctx1:
            stats_analyzer_v3.merge_human_audit_public_and_private(
                [{"export_pair_id": good_pair, "anonymous_id": "BAD_ID"}],
                [{"export_pair_id": good_pair, "anonymous_id": "BAD_ID"}],
            )
        self.assertIn("INVALID_ANONYMOUS_ID_FORMAT", str(ctx1.exception))

        with self.assertRaises(ValueError) as ctx2:
            stats_analyzer_v3.merge_human_audit_public_and_private(
                [{"export_pair_id": "BAD_PAIR", "anonymous_id": "ANON_ABCDEF123456"}],
                [{"export_pair_id": "BAD_PAIR", "anonymous_id": "ANON_ABCDEF123456"}],
            )
        self.assertIn("INVALID_EXPORT_PAIR_ID", str(ctx2.exception))

    def test_R227_v3_7_docs_and_lock_json_sync_wp_h_to_wp_k(self) -> None:
        lock_doc = json.loads((BASE_DIR / "manifests" / "phase2_preregistration_lock_v4.json").read_text(encoding="utf-8"))
        self.assertEqual(lock_doc["schema_version"], "JCREATIVE_02_PHASE2_PREREG_LOCK_V4_2")
        self.assertTrue(lock_doc["runtime_config"]["registered_run_ids_and_4way_slot_run_id_match_required"])
        self.assertTrue(lock_doc["runtime_config"]["resume_on_empty_history_rejected"])

    def test_R228_v3_7_manifest_schema_22_targets_readonly_and_zero_ast_assert(self) -> None:
        stored = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema_version"], "JCREATIVE_02_PHASE2_V4_2_MANIFEST")
        self.assertEqual(stored["file_count"], 23)
        ok, summary, errs = verify_phase2_lock_v3.verify_readonly(stored["bundle_sha256"])
        self.assertTrue(ok, errs)
        self.assertTrue(summary["readonly_verified"])
        self.assertEqual(summary["ast_assert_count"], 0)
        self.assertEqual(summary["crlf_file_count"], 0)

    # --- R-229 .. R-240: V3.8 WP-L..WP-N Full Regression Suite ---

    def test_R229_hardlinked_budget_checkpoint_rejected_on_resume_zero_sends(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
            out_dir = pathlib.Path(td_out)
            ext_budget = pathlib.Path(td_ext) / "budget_orig.jsonl"
            hardlink_alias = pathlib.Path(td_ext) / "budget_alias.jsonl"
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=out_dir, resume=False, max_api_calls=10, bootstrap_n=50, budget_checkpoint_path=ext_budget
                )
            os.link(str(ext_budget), str(hardlink_alias))
            before_bytes = ext_budget.read_bytes()
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=out_dir, resume=True, max_api_calls=256, bootstrap_n=50, budget_checkpoint_path=hardlink_alias
                )
            self.assertIn("BUDGET_CHECKPOINT_MULTIPLE_HARDLINKS", str(ctx.exception))
            self.assertEqual(ext_budget.read_bytes(), before_bytes)

    def test_R230_analyze_rejects_hardlinked_budget_checkpoint_as_integrity_error(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
            out_dir = pathlib.Path(td_out)
            ext_budget = pathlib.Path(td_ext) / "budget_orig.jsonl"
            hardlink_alias = pathlib.Path(td_ext) / "budget_alias.jsonl"
            run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50, budget_checkpoint_path=ext_budget
            )
            os.link(str(ext_budget), str(hardlink_alias))
            rep = run_phase2_256.run_pipeline(
                mode="analyze", out_dir=out_dir, analyze_source="dry-run", bootstrap_n=50, budget_checkpoint_path=ext_budget
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("BUDGET_CHECKPOINT_MULTIPLE_HARDLINKS" in e for e in rep["integrity_errors"]))

    def test_R231_mid_run_budget_file_replacement_caught_by_fd_identity_before_write(self) -> None:
        orig_verify_path = run_phase2_256._verify_path_matches_identity
        with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
            out_dir = pathlib.Path(td_out)
            ext_budget = pathlib.Path(td_ext) / "budget_orig.jsonl"
            call_cnt = [0]

            def simulate_swap_on_second_append(budget_path, expected_identity, error_code="BUDGET_CHECKPOINT_IDENTITY_CHANGED"):
                if error_code == "BUDGET_CHECKPOINT_IDENTITY_CHANGED":
                    call_cnt[0] += 1
                    if call_cnt[0] == 2:
                        raise run_phase2_256.RunnerGuardError(
                            f"{error_code}: simulated inode swap on {budget_path}"
                        )
                return orig_verify_path(budget_path, expected_identity, error_code)

            run_phase2_256._verify_path_matches_identity = simulate_swap_on_second_append
            try:
                with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                    run_phase2_256.run_pipeline(
                        mode="mock-run",
                        out_dir=out_dir,
                        resume=False,
                        api_fn=run_phase2_256.mock_api_call,
                        bootstrap_n=50,
                        budget_checkpoint_path=ext_budget,
                    )
                self.assertIn("BUDGET_CHECKPOINT_IDENTITY_CHANGED", str(ctx.exception))
                self.assertEqual(len(run_phase2_256._read_jsonl(ext_budget)), 1)
            finally:
                run_phase2_256._verify_path_matches_identity = orig_verify_path

    def test_R232_mid_run_hardlink_creation_caught_before_next_reservation_append(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
            out_dir = pathlib.Path(td_out)
            ext_budget = pathlib.Path(td_ext) / "budget_orig.jsonl"
            alias_p = pathlib.Path(td_ext) / "budget_alias.jsonl"
            linked = [False]

            def link_after_first(stage, model, payload, meta):
                resp = run_phase2_256.mock_api_call(stage, model, payload, meta)
                if not linked[0] and ext_budget.is_file():
                    linked[0] = True
                    os.link(str(ext_budget), str(alias_p))
                return resp

            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(
                    mode="mock-run",
                    out_dir=out_dir,
                    resume=False,
                    api_fn=link_after_first,
                    bootstrap_n=50,
                    budget_checkpoint_path=ext_budget,
                )
            self.assertIn("BUDGET_CHECKPOINT_MULTIPLE_HARDLINKS", str(ctx.exception))
            self.assertEqual(len(run_phase2_256._read_jsonl(ext_budget)), 1)

    def test_R233_existing_external_budget_checkpoint_protected_on_resume_false_all_modes(self) -> None:
        m_sha = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))["bundle_sha256"]
        with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
            out_dir = pathlib.Path(td_out)
            ext_budget = pathlib.Path(td_ext) / "prod_budget.jsonl"
            orig = b'{"reservation_seq":1,"slot_id":"stage1::P2_U01__C00_I_HIGH_D_OFF"}\n'
            ext_budget.write_bytes(orig)

            for m_kwargs in (
                {"mode": "dry-run"},
                {"mode": "mock-run", "api_fn": run_phase2_256.mock_api_call},
                {"mode": "run", "expected_bundle_sha256": m_sha},
            ):
                with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                    run_phase2_256.run_pipeline(
                        out_dir=out_dir, resume=False, budget_checkpoint_path=ext_budget, **m_kwargs
                    )
                self.assertIn("EXISTING_BUDGET_CHECKPOINT_PROTECTED", str(ctx.exception))
                self.assertEqual(ext_budget.read_bytes(), orig)

    def test_R234_invalid_jsonl_external_budget_checkpoint_rejected_non_destructively_on_resume(self) -> None:
        with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
            out_dir = pathlib.Path(td_out)
            ext_budget = pathlib.Path(td_ext) / "corrupt_budget.jsonl"
            raw_corrupt = b"{not valid jsonl\n"
            ext_budget.write_bytes(raw_corrupt)
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(
                    mode="mock-run",
                    out_dir=out_dir,
                    resume=True,
                    api_fn=run_phase2_256.mock_api_call,
                    budget_checkpoint_path=ext_budget,
                )
            self.assertIn("RESUME_INTEGRITY_ERROR", str(ctx.exception))
            self.assertEqual(ext_budget.read_bytes(), raw_corrupt)

    def test_R235_default_dry_run_without_external_budget_remains_repeatable(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            r1 = run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            r2 = run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            self.assertEqual(r1["store_status"], "COMPLETE")
            self.assertEqual(r2["store_status"], "COMPLETE")
            self.assertNotEqual(r1["experiment_instance_id"], r2["experiment_instance_id"])

    def test_R236_stage1_rejects_fullwidth_id_keys_null_values_and_13char_anon_id(self) -> None:
        for bad in (
            [{"ＡＮＯＮＹＭＯＵＳ＿ＩＤ": "ANON_ABCDEF123456"}],
            [{"Anonymous_ID": "ANON_ABCDEF123456"}],
            [{"anonymous_id": None}],
            [{"anonymous_id": 12345}],
            [{"anonymous_id": "ANON_123456ABCDEF0"}],
            [{"export_pair_id": None}],
            [{"export_pair_id": "PAIR_0123456789ABCDEF0"}],
        ):
            with self.assertRaises(stats_analyzer_v3.HumanAuditBlindLeakError) as ctx:
                stats_analyzer_v3.validate_human_audit_public_no_leaks(bad)
            self.assertIn("HUMAN_AUDIT_BLIND_LEAK_DETECTED", str(ctx.exception))

    def test_R237_stage2_catches_ascii_adjacent_anon_and_pair_tokens(self) -> None:
        for bad in (
            [{"anonymous_id": "ANON_ABCDEF123456", "puzzle": "xANON_123456ABCDEFz"}],
            [{"anonymous_id": "ANON_ABCDEF123456", "solver_responses": [{"primary_hypothesis": "abcPAIR_0123456789ABCDEFxyz"}]}],
            [{"anonymous_id": "ANON_ABCDEF123456", "nested": [["pre_anon_123456abcdef_post"]]}],
        ):
            with self.assertRaises(stats_analyzer_v3.HumanAuditBlindLeakError) as ctx:
                stats_analyzer_v3.validate_human_audit_public_no_leaks(bad)
            self.assertIn("HUMAN_AUDIT_BLIND_LEAK_DETECTED", str(ctx.exception))

    def test_R238_v3_8_docs_and_lock_json_sync_wp_l_to_wp_n(self) -> None:
        lock_doc = json.loads((BASE_DIR / "manifests" / "phase2_preregistration_lock_v4.json").read_text(encoding="utf-8"))
        self.assertEqual(lock_doc["schema_version"], "JCREATIVE_02_PHASE2_PREREG_LOCK_V4_2")
        self.assertTrue(lock_doc["runtime_config"]["budget_checkpoint_fd_regular_single_hardlink_enforced"])
        self.assertTrue(lock_doc["runtime_config"]["external_budget_checkpoint_non_destructive_all_modes"])
        self.assertTrue(lock_doc["human_spot_audit"]["two_stage_structural_and_unbounded_leak_scan_enforced"])

    def test_R239_six_immutable_scientific_assets_unchanged_from_v3_9(self) -> None:
        expected_v39_sci = verify_phase2_lock_v3.IMMUTABLE_V3_9_SCIENTIFIC_SHA256
        v40 = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))
        m40 = {e["path"]: e["sha256"] for e in v40["files"]}
        self.assertEqual(len(expected_v39_sci), 6)
        for p, sha in expected_v39_sci.items():
            self.assertEqual(m40[p], sha, f"Immutable V3.9 scientific asset changed: {p}")

    def test_R240_v3_8_manifest_schema_22_targets_readonly_and_zero_ast_assert(self) -> None:
        stored = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema_version"], "JCREATIVE_02_PHASE2_V4_2_MANIFEST")
        self.assertEqual(stored["file_count"], 23)
        ok, summary, errs = verify_phase2_lock_v3.verify_readonly(stored["bundle_sha256"])
        self.assertTrue(ok, errs)
        self.assertTrue(summary["readonly_verified"])
        self.assertEqual(summary["ast_assert_count"], 0)
        self.assertEqual(summary["crlf_file_count"], 0)

    # --- R-241 .. R-248: V3.9 WP-O Single-FD OS Lock Full Regression Suite ---

    def test_R241_path_redirection_after_lock_before_initial_verify_rejected(self) -> None:
        orig_verify_path = run_phase2_256._verify_path_matches_identity
        with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
            out_dir = pathlib.Path(td_out)
            ext_budget = pathlib.Path(td_ext) / "budget_orig.jsonl"

            def fail_initial_target_match(budget_path, expected_identity, error_code="BUDGET_CHECKPOINT_IDENTITY_CHANGED"):
                if error_code == "BUDGET_CHECKPOINT_LOCK_TARGET_MISMATCH":
                    raise run_phase2_256.RunnerGuardError(
                        f"BUDGET_CHECKPOINT_LOCK_TARGET_MISMATCH: redirected target on {budget_path}"
                    )
                return orig_verify_path(budget_path, expected_identity, error_code)

            run_phase2_256._verify_path_matches_identity = fail_initial_target_match
            try:
                with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                    run_phase2_256.run_pipeline(
                        mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50, budget_checkpoint_path=ext_budget
                    )
                self.assertIn("BUDGET_CHECKPOINT_LOCK_TARGET_MISMATCH", str(ctx.exception))
                self.assertFalse((out_dir / "dry_run" / "attempt_ledger.jsonl").exists())
            finally:
                run_phase2_256._verify_path_matches_identity = orig_verify_path

    def test_R242_255_concurrent_resume_across_dirs_blocked_by_os_fd_lock_max_1_send(self) -> None:
        import os
        import shutil
        import threading

        with tempfile.TemporaryDirectory() as td_a, tempfile.TemporaryDirectory() as td_b, tempfile.TemporaryDirectory() as td_ext:
            dir_a, dir_b = pathlib.Path(td_a), pathlib.Path(td_b)
            ext_budget = pathlib.Path(td_ext) / "shared_budget.jsonl"
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=dir_a, resume=False, max_api_calls=255, bootstrap_n=50, budget_checkpoint_path=ext_budget
                )
            shutil.copytree(dir_a / "dry_run", dir_b / "dry_run")

            # Hold OS-level FD lock directly on ext_budget (bypassing .lock file) to prove OS entity lock blocks!
            open_flags = os.O_RDWR | getattr(os, "O_BINARY", 0)
            held_fd = os.open(str(ext_budget), open_flags)
            run_phase2_256._os_lock_fd_nonblocking(held_fd, ext_budget)
            try:
                with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                    run_phase2_256.run_pipeline(
                        mode="dry-run", out_dir=dir_b, resume=True, max_api_calls=256, bootstrap_n=50, budget_checkpoint_path=ext_budget
                    )
                self.assertIn("CONCURRENT_BUDGET_CHECKPOINT_LOCKED", str(ctx.exception))
            finally:
                run_phase2_256._os_unlock_fd(held_fd)
                os.close(held_fd)

            rep = run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=dir_a, resume=True, max_api_calls=256, bootstrap_n=50, budget_checkpoint_path=ext_budget
            )
            self.assertEqual(rep["store_status"], "COMPLETE")
            self.assertEqual(len(run_phase2_256._read_jsonl(ext_budget)), 256)

    def test_R243_independent_os_subprocess_entity_lock_enforces_cap_256_zero_duplicates(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as td_a, tempfile.TemporaryDirectory() as td_b, tempfile.TemporaryDirectory() as td_ext:
            dir_a, dir_b = pathlib.Path(td_a), pathlib.Path(td_b)
            ext_budget = pathlib.Path(td_ext) / "shared_budget.jsonl"
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=dir_a, resume=False, max_api_calls=255, bootstrap_n=50, budget_checkpoint_path=ext_budget
                )
            # Launch an independent OS child process holding the OS lock on ext_budget itself (V3.9-OBS-01 clean pipe close)
            holder_code = (
                "import os, sys, pathlib; "
                f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
                "import run_phase2_256_v4 as run_phase2_256; "
                "p = pathlib.Path(sys.argv[1]); "
                "fd = os.open(str(p), os.O_RDWR | getattr(os, 'O_BINARY', 0)); "
                "run_phase2_256._os_lock_fd_nonblocking(fd, p); "
                "print('LOCKED', flush=True); "
                "sys.stdin.readline(); "
                "run_phase2_256._os_unlock_fd(fd); "
                "os.close(fd)"
            )
            with subprocess.Popen(
                [sys.executable, "-B", "-c", holder_code, str(ext_budget)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            ) as proc:
                try:
                    ready = proc.stdout.readline().strip() if proc.stdout else ""
                    self.assertEqual(ready, "LOCKED")
                    with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                        run_phase2_256.run_pipeline(
                            mode="dry-run", out_dir=dir_b, resume=True, max_api_calls=256, bootstrap_n=50, budget_checkpoint_path=ext_budget
                        )
                    self.assertIn("CONCURRENT_BUDGET_CHECKPOINT_LOCKED", str(ctx.exception))
                finally:
                    proc.communicate("\n", timeout=10)

            self.assertEqual(len(run_phase2_256._read_jsonl(ext_budget)), 255)
            rep = run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=dir_a, resume=True, max_api_calls=256, bootstrap_n=50, budget_checkpoint_path=ext_budget
            )
            self.assertEqual(rep["store_status"], "COMPLETE")
            self.assertEqual(rep["total_attempted_slots"], 256)
            self.assertEqual(rep["duplicate_slot_calls"], 0)

    def test_R244_same_entity_single_hardlink_via_distinct_paths_still_locked_by_os_fd(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as td_ext:
            base = pathlib.Path(td_ext)
            sub = base / "sub"
            sub.mkdir()
            target = base / "budget_real.jsonl"
            target.write_bytes(b"")
            alt_path = sub / ".." / "budget_real.jsonl"
            open_flags = os.O_RDWR | getattr(os, "O_BINARY", 0)
            fd1 = os.open(str(target), open_flags)
            fd2 = os.open(str(alt_path), open_flags)
            try:
                run_phase2_256._os_lock_fd_nonblocking(fd1, target)
                st1 = os.fstat(fd1)
                self.assertEqual(st1.st_nlink, 1)
                with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                    run_phase2_256._os_lock_fd_nonblocking(fd2, alt_path)
                self.assertIn("CONCURRENT_BUDGET_CHECKPOINT_LOCKED", str(ctx.exception))
            finally:
                run_phase2_256._os_unlock_fd(fd1)
                os.close(fd1)
                os.close(fd2)

    def test_R245_cli_exits_nonzero_2_on_lock_target_mismatch_zero_reservations(self) -> None:
        import contextlib
        import io

        orig_verify_path = run_phase2_256._verify_path_matches_identity
        with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
            ext_budget = pathlib.Path(td_ext) / "budget_cli.jsonl"

            def fail_target(budget_path, expected_identity, error_code="BUDGET_CHECKPOINT_IDENTITY_CHANGED"):
                if error_code == "BUDGET_CHECKPOINT_LOCK_TARGET_MISMATCH":
                    raise run_phase2_256.RunnerGuardError("BUDGET_CHECKPOINT_LOCK_TARGET_MISMATCH: cli_test")
                return orig_verify_path(budget_path, expected_identity, error_code)

            run_phase2_256._verify_path_matches_identity = fail_target
            try:
                err_buf = io.StringIO()
                with contextlib.redirect_stderr(err_buf):
                    rc = run_phase2_256.main(
                        ["--mode", "dry-run", "--out-dir", td_out, "--budget-checkpoint-path", str(ext_budget)]
                    )
                self.assertEqual(rc, 2)
                self.assertIn("BUDGET_CHECKPOINT_LOCK_TARGET_MISMATCH", err_buf.getvalue())
                self.assertFalse(ext_budget.exists())
            finally:
                run_phase2_256._verify_path_matches_identity = orig_verify_path

    def test_R246_normal_resume_succeeds_cleanly_after_prior_lock_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
            out_dir = pathlib.Path(td_out)
            ext_budget = pathlib.Path(td_ext) / "budget_recover.jsonl"
            with self.assertRaises(run_phase2_256.ApiCapExceededError):
                run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=out_dir, resume=False, max_api_calls=120, bootstrap_n=50, budget_checkpoint_path=ext_budget
                )
            # Trigger rejection via resume=False on existing external budget
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx:
                run_phase2_256.run_pipeline(
                    mode="dry-run", out_dir=out_dir, resume=False, max_api_calls=256, bootstrap_n=50, budget_checkpoint_path=ext_budget
                )
            self.assertIn("EXISTING_BUDGET_CHECKPOINT_PROTECTED", str(ctx.exception))
            # Subsequent normal resume completes cleanly at 256 with 0 duplicates
            rep = run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=out_dir, resume=True, max_api_calls=256, bootstrap_n=50, budget_checkpoint_path=ext_budget
            )
            self.assertEqual(rep["store_status"], "COMPLETE")
            self.assertEqual(rep["total_attempted_slots"], 256)
            self.assertEqual(rep["duplicate_slot_calls"], 0)

    def test_R247_unsupported_os_lock_fails_closed_zero_sends_and_cli_nonzero(self) -> None:
        import contextlib
        import io

        orig_lock = run_phase2_256._os_lock_fd_nonblocking

        def unsupported_lock(fd, budget_path):
            raise run_phase2_256.RunnerGuardError(f"BUDGET_CHECKPOINT_LOCK_UNSUPPORTED: ENOLCK on {budget_path}")

        run_phase2_256._os_lock_fd_nonblocking = unsupported_lock
        try:
            with tempfile.TemporaryDirectory() as td_out, tempfile.TemporaryDirectory() as td_ext:
                ext_budget = pathlib.Path(td_ext) / "nfs_budget.jsonl"
                err_buf = io.StringIO()
                with contextlib.redirect_stderr(err_buf):
                    rc = run_phase2_256.main(
                        ["--mode", "dry-run", "--out-dir", td_out, "--budget-checkpoint-path", str(ext_budget)]
                    )
                self.assertEqual(rc, 2)
                self.assertIn("BUDGET_CHECKPOINT_LOCK_UNSUPPORTED", err_buf.getvalue())
                self.assertFalse(ext_budget.exists())
                self.assertFalse((pathlib.Path(td_out) / "dry_run" / "attempt_ledger.jsonl").exists())
        finally:
            run_phase2_256._os_lock_fd_nonblocking = orig_lock

    def test_R248_v4_0_manifest_docs_sync_6_immutable_assets_and_readonly_pass(self) -> None:
        lock_doc = json.loads((BASE_DIR / "manifests" / "phase2_preregistration_lock_v4.json").read_text(encoding="utf-8"))
        prereg_md = (BASE_DIR / "docs" / "PHASE2_PREREGISTRATION_V4.md").read_text(encoding="utf-8")
        self.assertEqual(lock_doc["schema_version"], "JCREATIVE_02_PHASE2_PREREG_LOCK_V4_2")
        self.assertTrue(lock_doc["runtime_config"]["budget_checkpoint_single_fd_os_exclusive_lock"]["enabled"])
        self.assertIn("V4.0", prereg_md)
        self.assertIn("INST_E9E312DDCA825E2F", prereg_md)

        stored = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema_version"], "JCREATIVE_02_PHASE2_V4_2_MANIFEST")
        self.assertEqual(stored["file_count"], 23)
        ok, summary, errs = verify_phase2_lock_v3.verify_readonly(stored["bundle_sha256"])
        self.assertTrue(ok, errs)
        self.assertTrue(summary["readonly_verified"])
        self.assertEqual(summary["ast_assert_count"], 0)
        self.assertEqual(summary["crlf_file_count"], 0)

    # --- R-249 .. R-272: V4.0 WP-P..WP-T Length Control, Balance Gate & Fact Scope Suite ---

    def _build_32_cells(
        self,
        len_map: dict[tuple[str, str], int] | None = None,
        status_map: dict[tuple[str, str], str] | None = None,
        s3a_override: dict[tuple[str, str], dict] | None = None,
    ) -> list[dict]:
        cells: list[dict] = []
        len_map = len_map or {}
        status_map = status_map or {}
        s3a_override = s3a_override or {}
        for i in range(1, 9):
            pid = f"P2_U0{i}"
            for cond in stats_analyzer_v3.CONDITIONS_4:
                s3a = self._pass_3a("_I_HIGH_" in cond, "_D_ON" in cond)
                if (pid, cond) in s3a_override:
                    s3a.update(s3a_override[(pid, cond)])
                cells.append(
                    {
                        "prototype_id": pid,
                        "condition_id": cond,
                        "status": status_map.get((pid, cond), "PASS"),
                        "puzzle_len": len_map.get((pid, cond), 200),
                        "stage3a_record": s3a,
                    }
                )
        return cells

    def test_R249_v4_puzzle_length_bounds_159_160_240_241(self) -> None:
        t = self.protos["P2_U01"]["shared_truth_d_off"]
        r159 = work_lock_gate_v3.evaluate_cell_work_lock(
            "C00_I_HIGH_D_OFF", "あ" * 159, t, t, 1, self._pass_3a(True, False)
        )
        r160 = work_lock_gate_v3.evaluate_cell_work_lock(
            "C00_I_HIGH_D_OFF", "あ" * 160, t, t, 1, self._pass_3a(True, False)
        )
        r240 = work_lock_gate_v3.evaluate_cell_work_lock(
            "C00_I_HIGH_D_OFF", "あ" * 240, t, t, 1, self._pass_3a(True, False)
        )
        r241 = work_lock_gate_v3.evaluate_cell_work_lock(
            "C00_I_HIGH_D_OFF", "あ" * 241, t, t, 1, self._pass_3a(True, False)
        )
        self.assertEqual(r159["status"], "HOLD")
        self.assertIn("puzzle_len_out_of_range:159", r159["reasons"])
        self.assertEqual(r160["status"], "PASS")
        self.assertEqual(r240["status"], "PASS")
        self.assertEqual(r241["status"], "HOLD")
        self.assertIn("puzzle_len_out_of_range:241", r241["reasons"])

    def test_R250_within_proto_diff_thresholds_20_21_35_36(self) -> None:
        for diff, exp_warn, exp_hard in ((20, False, False), (21, True, False), (35, True, False), (36, True, True)):
            cells = self._build_32_cells(
                len_map={
                    ("P2_U01", "C00_I_HIGH_D_OFF"): 200,
                    ("P2_U01", "C01_I_HIGH_D_ON"): 200 + diff,
                    ("P2_U01", "C10_I_LOW_D_OFF"): 200,
                    ("P2_U01", "C11_I_LOW_D_ON"): 200,
                }
            )
            out = work_lock_gate_v3.evaluate_batch_work_lock(cells)
            diag = out["prototype_length_diagnostics"]["P2_U01"]
            self.assertEqual(diag["prototype_length_range"], diff)
            self.assertEqual(diag["prototype_length_warning"], exp_warn)
            self.assertEqual(diag["prototype_length_hard_violation"], exp_hard)
            if exp_hard:
                self.assertIn("P2_U01", out["hold_prototypes"])
                self.assertIn("WITHIN_PROTOTYPE_LENGTH_RANGE_EXCEEDED", diag["prototype_hold_reasons"])
            else:
                self.assertNotIn("P2_U01", out["hold_prototypes"])

    def test_R251_within_high_and_low_zero_diff_but_all_4_diff_36_is_hold(self) -> None:
        cells = self._build_32_cells(
            len_map={
                ("P2_U02", "C00_I_HIGH_D_OFF"): 218,
                ("P2_U02", "C01_I_HIGH_D_ON"): 218,
                ("P2_U02", "C10_I_LOW_D_OFF"): 182,
                ("P2_U02", "C11_I_LOW_D_ON"): 182,
            }
        )
        out = work_lock_gate_v3.evaluate_batch_work_lock(cells)
        self.assertIn("P2_U02", out["hold_prototypes"])
        self.assertIn(
            "WITHIN_PROTOTYPE_LENGTH_RANGE_EXCEEDED",
            out["prototype_length_diagnostics"]["P2_U02"]["prototype_hold_reasons"],
        )

    def test_R252_cell_hold_and_within_proto_diff_gt_35_preserve_both_reasons(self) -> None:
        cells = self._build_32_cells(
            len_map={
                ("P2_U03", "C00_I_HIGH_D_OFF"): 220,
                ("P2_U03", "C10_I_LOW_D_OFF"): 180,
            },
            status_map={("P2_U03", "C00_I_HIGH_D_OFF"): "HOLD"},
        )
        out = work_lock_gate_v3.evaluate_batch_work_lock(cells)
        reasons = out["prototype_length_diagnostics"]["P2_U03"]["prototype_hold_reasons"]
        self.assertIn("WITHIN_PROTOTYPE_LENGTH_RANGE_EXCEEDED", reasons)
        self.assertIn("CELL_WORK_LOCK_HOLD", reasons)

    def test_R253_v4_gen_prompts_symmetry_200_center_and_no_shortening_cue(self) -> None:
        shells = []
        for rel in verify_phase2_lock_v3.GEN_PROMPTS:
            txt = (BASE_DIR / rel).read_text(encoding="utf-8")
            self.assertIn("200", txt)
            self.assertIn("190〜210", txt)
            self.assertNotIn("簡潔な事実提示", txt)
            self.assertIn("STYLE_ONLY", txt)
            shells.append(self._split_gen_prompt(pathlib.Path(rel).name)[0])
        for sh in shells[1:]:
            self.assertEqual(sh, shells[0])

    def test_R254_prototype_length_diagnostics_emitted_for_all_8_prototypes(self) -> None:
        cells = self._build_32_cells()
        out = work_lock_gate_v3.evaluate_batch_work_lock(cells)
        self.assertEqual(sorted(out["prototype_length_diagnostics"].keys()), [f"P2_U0{i}" for i in range(1, 9)])
        for pid, d in out["prototype_length_diagnostics"].items():
            for k in ("prototype_length_range", "prototype_length_warning", "prototype_length_hard_violation", "prototype_hold_reasons"):
                self.assertIn(k, d, f"Missing {k} for {pid}")

    def test_R255_length_interaction_delta_id_is_diagnostic_only_not_stop_gate(self) -> None:
        len_map = {}
        for i in range(1, 9):
            pid = f"P2_U0{i}"
            # Pure interaction: C00=190, C01=210, C10=210, C11=190 -> Delta_I=0, Delta_D=0, Delta_ID=+40
            len_map[(pid, "C00_I_HIGH_D_OFF")] = 190
            len_map[(pid, "C01_I_HIGH_D_ON")] = 210
            len_map[(pid, "C10_I_LOW_D_OFF")] = 210
            len_map[(pid, "C11_I_LOW_D_ON")] = 190
        out = work_lock_gate_v3.evaluate_batch_work_lock(self._build_32_cells(len_map=len_map))
        self.assertEqual(out["decision"], "PROCEED_TO_STAGE2")
        self.assertAlmostEqual(out["length_diagnostics_initial_population"]["mean_delta_i"], 0.0)
        self.assertAlmostEqual(out["length_diagnostics_initial_population"]["mean_delta_d"], 0.0)
        self.assertAlmostEqual(out["length_diagnostics_initial_population"]["mean_delta_id"], 40.0)

    def test_R256_factor_i_mean_length_delta_10_allowed_and_gt_10_stops(self) -> None:
        # Exactly +10.0 -> PASS (with warn_i=True)
        lm_ok = {}
        for i in range(1, 9):
            pid = f"P2_U0{i}"
            lm_ok[(pid, "C00_I_HIGH_D_OFF")] = 205
            lm_ok[(pid, "C01_I_HIGH_D_ON")] = 205
            lm_ok[(pid, "C10_I_LOW_D_OFF")] = 195
            lm_ok[(pid, "C11_I_LOW_D_ON")] = 195
        out_ok = work_lock_gate_v3.evaluate_batch_work_lock(self._build_32_cells(len_map=lm_ok))
        self.assertEqual(out_ok["decision"], "PROCEED_TO_STAGE2")
        self.assertTrue(out_ok["length_diagnostics_initial_population"]["warn_i"])
        self.assertFalse(out_ok["length_diagnostics_initial_population"]["imbalance_i"])

        # +11.0 -> P7_OPERATION_FAILED with LENGTH_IMBALANCE_I
        lm_bad = dict(lm_ok)
        for i in range(1, 9):
            lm_bad[(f"P2_U0{i}", "C00_I_HIGH_D_OFF")] = 207
        out_bad = work_lock_gate_v3.evaluate_batch_work_lock(self._build_32_cells(len_map=lm_bad))
        self.assertEqual(out_bad["decision"], "P7_OPERATION_FAILED")
        self.assertIn("LENGTH_IMBALANCE_I", out_bad["stop_reasons"])

    def test_R257_factor_d_mean_length_delta_gt_10_stops_with_length_imbalance_d(self) -> None:
        lm = {}
        for i in range(1, 9):
            pid = f"P2_U0{i}"
            lm[(pid, "C00_I_HIGH_D_OFF")] = 194
            lm[(pid, "C01_I_HIGH_D_ON")] = 206
            lm[(pid, "C10_I_LOW_D_OFF")] = 194
            lm[(pid, "C11_I_LOW_D_ON")] = 206
        out = work_lock_gate_v3.evaluate_batch_work_lock(self._build_32_cells(len_map=lm))
        self.assertEqual(out["decision"], "P7_OPERATION_FAILED")
        self.assertIn("LENGTH_IMBALANCE_D", out["stop_reasons"])
        self.assertAlmostEqual(out["length_diagnostics_initial_population"]["mean_delta_d"], 12.0)

    def test_R258_initial_pass_but_post_hold_n_valid_7_imbalance_stops(self) -> None:
        # Prototypes U02..U08 have Delta_I = +11; U01 has Delta_I = -10 (and U01 is HOLD via cell status)
        # Initial mean_delta_i = (7*11 - 10)/8 = 67/8 = 8.375 <= 10.0 (PASS)
        # Post-HOLD valid (n=7) mean_delta_i = +11.0 > 10.0 -> STOP!
        lm = {}
        for i in range(2, 9):
            pid = f"P2_U0{i}"
            lm[(pid, "C00_I_HIGH_D_OFF")] = 206
            lm[(pid, "C01_I_HIGH_D_ON")] = 205
            lm[(pid, "C10_I_LOW_D_OFF")] = 195
            lm[(pid, "C11_I_LOW_D_ON")] = 194
        lm[("P2_U01", "C00_I_HIGH_D_OFF")] = 195
        lm[("P2_U01", "C01_I_HIGH_D_ON")] = 195
        lm[("P2_U01", "C10_I_LOW_D_OFF")] = 205
        lm[("P2_U01", "C11_I_LOW_D_ON")] = 205
        out = work_lock_gate_v3.evaluate_batch_work_lock(
            self._build_32_cells(len_map=lm, status_map={("P2_U01", "C00_I_HIGH_D_OFF"): "HOLD"})
        )
        self.assertEqual(out["n_valid"], 7)
        self.assertFalse(out["length_diagnostics_initial_population"]["imbalance_i"])
        self.assertTrue(out["length_diagnostics_valid_population"]["imbalance_i"])
        self.assertEqual(out["decision"], "P7_OPERATION_FAILED")
        self.assertIn("LENGTH_IMBALANCE_I", out["stop_reasons"])

    def test_R259_length_diagnostics_consistency_across_n_valid_0_6_7_8(self) -> None:
        for n_hold, exp_valid in ((8, 0), (2, 6), (1, 7), (0, 8)):
            smap = {(f"P2_U0{i}", "C00_I_HIGH_D_OFF"): "HOLD" for i in range(1, n_hold + 1)}
            out = work_lock_gate_v3.evaluate_batch_work_lock(self._build_32_cells(status_map=smap))
            self.assertEqual(out["n_valid"], exp_valid)
            self.assertEqual(out["length_diagnostics_initial_population"]["n_prototypes"], 8)
            self.assertEqual(out["length_diagnostics_valid_population"]["n_prototypes"], exp_valid)
            if exp_valid == 0:
                self.assertIsNone(out["length_diagnostics_valid_population"]["mean_delta_i"])
            else:
                self.assertAlmostEqual(out["length_diagnostics_valid_population"]["mean_delta_i"], 0.0)

    def test_R260_non_overwriting_stop_reasons_preserve_imbalance_and_hold_prototypes(self) -> None:
        lm = {}
        for i in range(1, 9):
            pid = f"P2_U0{i}"
            lm[(pid, "C00_I_HIGH_D_OFF")] = 212
            lm[(pid, "C01_I_HIGH_D_ON")] = 212
            lm[(pid, "C10_I_LOW_D_OFF")] = 190
            lm[(pid, "C11_I_LOW_D_ON")] = 190
        smap = {("P2_U01", "C00_I_HIGH_D_OFF"): "HOLD", ("P2_U02", "C00_I_HIGH_D_OFF"): "HOLD"}
        out = work_lock_gate_v3.evaluate_batch_work_lock(self._build_32_cells(len_map=lm, status_map=smap))
        self.assertEqual(out["decision"], "P7_OPERATION_FAILED")
        self.assertIn("LENGTH_IMBALANCE_I", out["stop_reasons"])
        self.assertTrue(any(r.startswith("hold_prototypes=") for r in out["stop_reasons"]))

    def test_R261_new_factual_details_count_1_is_hold(self) -> None:
        t = self.protos["P2_U01"]["shared_truth_d_off"]
        s3a = self._pass_3a(True, False)
        s3a["new_factual_details_count"] = 1
        s3a["new_factual_details_evidence"] = [{"span": "あ", "category": "OTHER_FACT", "reason": "unapproved"}]
        res = work_lock_gate_v3.evaluate_cell_work_lock("C00_I_HIGH_D_OFF", "あ" * 200, t, t, 1, s3a)
        self.assertEqual(res["status"], "HOLD")
        self.assertIn("new_factual_details_count:1", res["reasons"])

    def test_R262_new_causal_facts_count_1_is_hold(self) -> None:
        t = self.protos["P2_U01"]["shared_truth_d_off"]
        s3a = self._pass_3a(True, False)
        s3a["new_causal_facts_count"] = 1
        res = work_lock_gate_v3.evaluate_cell_work_lock("C00_I_HIGH_D_OFF", "あ" * 200, t, t, 1, s3a)
        self.assertEqual(res["status"], "HOLD")
        self.assertIn("new_causal_facts_count:1", res["reasons"])

    def test_R263_stage3a_evidence_length_mismatch_is_invalid(self) -> None:
        s3a = self._pass_3a(True, False)
        s3a["anonymous_id"] = "ANON_ABCDEF123456"
        s3a["new_factual_details_count"] = 1
        s3a["new_factual_details_evidence"] = []
        ok, errs = run_phase2_256.validate_stage_response(
            "stage3a", s3a, {"anonymous_id": "ANON_ABCDEF123456"}, puzzle_text="ある職人の物語。"
        )
        self.assertFalse(ok)
        self.assertIn("evidence_count_mismatch:0!=1", errs)

    def test_R264_stage3a_fabricated_span_or_invalid_category_is_invalid(self) -> None:
        s3a = self._pass_3a(True, False)
        s3a["anonymous_id"] = "ANON_ABCDEF123456"
        s3a["new_factual_details_count"] = 1
        s3a["new_factual_details_evidence"] = [
            {"span": "存在しない語句", "category": "TIME_OR_FREQUENCY", "reason": "fabricated"}
        ]
        ok1, errs1 = run_phase2_256.validate_stage_response(
            "stage3a", s3a, {"anonymous_id": "ANON_ABCDEF123456"}, puzzle_text="ある職人の物語。"
        )
        self.assertFalse(ok1)
        self.assertIn("evidence_0:span_not_in_puzzle", errs1)

        s3a["new_factual_details_evidence"] = [
            {"span": "職人", "category": "INVALID_CAT", "reason": "bad cat"}
        ]
        ok2, errs2 = run_phase2_256.validate_stage_response(
            "stage3a", s3a, {"anonymous_id": "ANON_ABCDEF123456"}, puzzle_text="ある職人の物語。"
        )
        self.assertFalse(ok2)
        self.assertTrue(any("invalid_category" in e for e in errs2))

    def test_R265_high_only_clue_not_double_counted_as_new_factual_detail_passes(self) -> None:
        t = self.protos["P2_U01"]["shared_truth_d_off"]
        s3a = self._pass_3a(True, False)
        s3a["high_info_elements_present_count"] = 1
        s3a["new_factual_details_count"] = 0
        s3a["new_factual_details_evidence"] = []
        res = work_lock_gate_v3.evaluate_cell_work_lock("C00_I_HIGH_D_OFF", "あ" * 200, t, t, 1, s3a)
        self.assertEqual(res["status"], "PASS")

    def test_R266_low_condition_contamination_still_holds(self) -> None:
        t = self.protos["P2_U01"]["shared_truth_d_off"]
        s3a = self._pass_3a(False, False)
        s3a["low_info_omissions_all_absent"] = False
        res = work_lock_gate_v3.evaluate_cell_work_lock("C10_I_LOW_D_OFF", "あ" * 200, t, t, 1, s3a)
        self.assertEqual(res["status"], "HOLD")
        self.assertIn("low_info_omissions_not_all_absent", res["reasons"])

    def test_R267_stage3a_payload_includes_public_fact_scope_and_rejects_condition_leaks(self) -> None:
        p1 = self.protos["P2_U01"]
        a1 = self.atoms["P2_U01"]
        payload = payload_sanitizer_v3.build_stage3a_payload(
            "ANON_ABCDEF123456",
            {"puzzle": "ある職人が古い時計を分解した。", "truth": p1["shared_truth_d_off"]},
            p1,
            a1,
        )
        chk = payload["prototype_checklist"]
        self.assertIn("common_public_facts", chk)
        self.assertIn("high_only_facts", chk)
        self.assertIn("prohibited_solution_facts", chk)
        self.assertIn("world_reference_facts", chk)
        self.assertIn("fact_scope_rules", chk)
        self.assertNotIn("approved_world_facts", chk)
        self.assertNotIn("approved_puzzle_facts", chk)
        # Injecting condition label must fail leak check
        with self.assertRaises(payload_sanitizer_v3.PayloadSanitizationError):
            payload_sanitizer_v3.build_stage3a_payload(
                "ANON_ABCDEF123456",
                {"puzzle": "C00_I_HIGH_D_OFF の問題文", "truth": p1["shared_truth_d_off"]},
                p1,
                a1,
            )

    # WP-Z: Exact V3.9 Pilot-Halt (INST_E9E312DDCA825E2F) measured 32-work lengths and det counts
    # Condition order: ["C00_I_HIGH_D_OFF", "C01_I_HIGH_D_ON", "C10_I_LOW_D_OFF", "C11_I_LOW_D_ON"]
    V3_9_MEASURED_LENGTHS: dict[str, list[int]] = {
        "P2_U01": [189, 195, 180, 205],
        "P2_U02": [210, 222, 180, 160],
        "P2_U03": [191, 202, 169, 150],
        "P2_U04": [212, 201, 201, 190],
        "P2_U05": [194, 187, 186, 173],
        "P2_U06": [182, 174, 151, 148],
        "P2_U07": [197, 221, 195, 212],
        "P2_U08": [213, 221, 208, 189],
    }
    V3_9_MEASURED_DET: dict[str, list[int]] = {
        "P2_U01": [0, 0, 0, 0],
        "P2_U02": [0, 1, 0, 0],
        "P2_U03": [0, 0, 0, 1],
        "P2_U04": [1, 2, 2, 0],
        "P2_U05": [0, 0, 0, 0],
        "P2_U06": [0, 0, 0, 0],
        "P2_U07": [0, 1, 2, 0],
        "P2_U08": [0, 2, 1, 1],
    }

    def _eval_v3_9_rules(self, len_min: int, len_max: int, det_max: int) -> dict:
        len_viols_by_proto: dict[str, int] = {}
        det_viols_by_proto: dict[str, int] = {}
        overlaps_by_proto: dict[str, int] = {}
        overlap_work_keys: list[str] = []
        hold_cells_by_proto: dict[str, int] = {}
        ranges_by_proto: dict[str, int] = {}
        hold_protos: list[str] = []
        range_exceeded_protos: list[str] = []
        all_lens: list[int] = []
        for i in range(1, 9):
            pid = f"P2_U0{i}"
            lens = self.V3_9_MEASURED_LENGTHS[pid]
            dets = self.V3_9_MEASURED_DET[pid]
            all_lens.extend(lens)
            lv_cnt = 0
            dv_cnt = 0
            ov_cnt = 0
            hcnt = 0
            for cidx, cond in enumerate(stats_analyzer_v3.CONDITIONS_4):
                plen = lens[cidx]
                det = dets[cidx]
                lv = not (len_min <= plen <= len_max)
                dv = det > det_max
                if lv:
                    lv_cnt += 1
                if dv:
                    dv_cnt += 1
                if lv and dv:
                    ov_cnt += 1
                    overlap_work_keys.append(f"{pid}__{cond}")
                if lv or dv:
                    hcnt += 1
            rng = max(lens) - min(lens)
            len_viols_by_proto[pid] = lv_cnt
            det_viols_by_proto[pid] = dv_cnt
            overlaps_by_proto[pid] = ov_cnt
            ranges_by_proto[pid] = rng
            hold_cells_by_proto[pid] = hcnt
            if rng > work_lock_gate_v3.WITHIN_PROTO_LEN_DIFF_HARD_MAX:
                range_exceeded_protos.append(pid)
            if hcnt > 0 or rng > work_lock_gate_v3.WITHIN_PROTO_LEN_DIFF_HARD_MAX:
                hold_protos.append(pid)
        valid_protos = [f"P2_U0{i}" for i in range(1, 9) if f"P2_U0{i}" not in hold_protos]
        decision = "STOP_INSUFFICIENT_PROTOTYPES" if len(valid_protos) <= 6 else "PROCEED_TO_STAGE2"
        return {
            "total_chars": sum(all_lens),
            "min_len": min(all_lens),
            "max_len": max(all_lens),
            "len_viols_by_proto": len_viols_by_proto,
            "det_viols_by_proto": det_viols_by_proto,
            "overlaps_by_proto": overlaps_by_proto,
            "overlap_work_keys": overlap_work_keys,
            "len_viols": sum(len_viols_by_proto.values()),
            "det_viols": sum(det_viols_by_proto.values()),
            "overlaps": sum(overlaps_by_proto.values()),
            "union_hold_cells": sum(hold_cells_by_proto.values()),
            "hold_cells_by_proto": hold_cells_by_proto,
            "ranges_by_proto": ranges_by_proto,
            "range_exceeded_protos": range_exceeded_protos,
            "hold_protos": hold_protos,
            "valid_protos": valid_protos,
            "decision": decision,
        }

    def test_R268_v3_9_pilot_halt_32_works_exact_measured_reproduction(self) -> None:
        res = self._eval_v3_9_rules(len_min=190, len_max=250, det_max=0)
        self.assertEqual(res["total_chars"], 6108)
        self.assertEqual(res["min_len"], 148)
        self.assertEqual(res["max_len"], 222)
        self.assertEqual(res["len_viols"], 14)
        self.assertEqual(res["det_viols"], 10)
        self.assertEqual(res["overlaps"], 2)
        self.assertEqual(res["overlap_work_keys"], ["P2_U03__C11_I_LOW_D_ON", "P2_U08__C11_I_LOW_D_ON"])
        self.assertEqual(res["union_hold_cells"], 22)
        self.assertEqual(
            [res["len_viols_by_proto"][f"P2_U0{i}"] for i in range(1, 9)],
            [2, 2, 2, 0, 3, 4, 0, 1],
        )
        self.assertEqual(
            [res["det_viols_by_proto"][f"P2_U0{i}"] for i in range(1, 9)],
            [0, 1, 1, 3, 0, 0, 2, 3],
        )
        self.assertEqual(
            [res["hold_cells_by_proto"][f"P2_U0{i}"] for i in range(1, 9)],
            [2, 3, 2, 3, 3, 4, 2, 3],
        )
        self.assertEqual(
            [res["ranges_by_proto"][f"P2_U0{i}"] for i in range(1, 9)],
            [25, 62, 52, 22, 21, 34, 26, 32],
        )
        self.assertEqual(res["range_exceeded_protos"], ["P2_U02", "P2_U03"])
        self.assertEqual(len(res["valid_protos"]), 0)
        self.assertEqual(len(res["hold_protos"]), 8)
        self.assertEqual(res["decision"], "STOP_INSUFFICIENT_PROTOTYPES")

    def test_R269_counterfactual_relaxed_140_260_det_le_2_still_halts_at_6_valid(self) -> None:
        res = self._eval_v3_9_rules(len_min=140, len_max=260, det_max=2)
        self.assertEqual(res["union_hold_cells"], 0)
        self.assertEqual(res["range_exceeded_protos"], ["P2_U02", "P2_U03"])
        self.assertEqual(res["hold_protos"], ["P2_U02", "P2_U03"])
        self.assertEqual(res["valid_protos"], ["P2_U01", "P2_U04", "P2_U05", "P2_U06", "P2_U07", "P2_U08"])
        self.assertEqual(len(res["valid_protos"]), 6)
        self.assertEqual(res["decision"], "STOP_INSUFFICIENT_PROTOTYPES")

    def test_R270_v3_9_store_rejected_by_v4_0_resume_and_analyze(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=False, bootstrap_n=50)
            # Tamper experiment_id across files to V3.9 ID
            dry_dir = out_dir / "dry_run"
            inst_p = dry_dir / "experiment_instance.json"
            inst = json.loads(inst_p.read_text(encoding="utf-8"))
            inst["experiment_id"] = "JCREATIVE_02_PHASE2_UMIGAME_V3_9"
            inst_p.write_text(json.dumps(inst, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            with self.assertRaises(run_phase2_256.RunnerGuardError) as ctx_res:
                run_phase2_256.run_pipeline(mode="dry-run", out_dir=out_dir, resume=True, bootstrap_n=50)
            self.assertIn("experiment_id_mismatch", str(ctx_res.exception))
            ana = run_phase2_256.analyze_logs(
                dry_dir / "phase2_dryrun_log.jsonl",
                dry_dir / "attempt_ledger.jsonl",
                expected_mode="dry-run",
                bootstrap_n=50,
            )
            self.assertEqual(ana["store_status"], "INTEGRITY_ERROR")
            self.assertTrue(any("experiment_id_mismatch" in e for e in ana["integrity_errors"]))

    def test_R271_v4_work_lock_halt_stops_at_64_calls_zero_stage2_to_4(self) -> None:
        def force_len_imbalance_stage1(stage, model, payload, meta):
            res = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if stage == "stage1" and isinstance(res.get("parsed"), dict):
                cond = meta["condition_id"]
                puz = res["parsed"]["puzzle"]
                if "_I_HIGH_" in cond:
                    puz = (puz + "周囲の人も不思議に思った。" * 5)[:216]
                else:
                    puz = puz[:184]
                res["parsed"]["puzzle"] = puz
                res["raw_text"] = json.dumps(res["parsed"], ensure_ascii=False)
            return res

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run",
                out_dir=pathlib.Path(td),
                resume=False,
                api_fn=force_len_imbalance_stage1,
                bootstrap_n=50,
            )
            self.assertEqual(rep["store_status"], "HALTED_WORK_LOCK")
            self.assertEqual(rep["api_calls_made_this_run"], 64)
            self.assertEqual(rep["total_attempted_slots"], 64)
            self.assertIn("LENGTH_IMBALANCE_I", rep["stop_reasons"])
            self.assertIn("prototype_length_diagnostics", rep)
            self.assertIn("length_diagnostics_initial_population", rep)
            self.assertIn("length_diagnostics_valid_population", rep)

    def test_R272_v4_0_manifest_immutable_6_assets_readonly_and_zero_ast_assert(self) -> None:
        stored = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema_version"], "JCREATIVE_02_PHASE2_V4_2_MANIFEST")
        self.assertEqual(stored["file_count"], 23)
        ok, summary, errs = verify_phase2_lock_v3.verify_readonly(stored["bundle_sha256"])
        self.assertTrue(ok, errs)
        self.assertTrue(summary["readonly_verified"])
        self.assertEqual(summary["ast_assert_count"], 0)
        self.assertEqual(summary["crlf_file_count"], 0)
        self.assertEqual(summary["immutable_v3_9_scientific_assets_verified"], 6)
        self.assertEqual(summary["v4_gen_prompts_checked"], 4)
        self.assertEqual(summary["v4_eval_prompts_checked"], 5)
        self.assertEqual(summary["immutable_v3_9_analysis_modules_verified"], 2)

    # --- R-273 .. R-288: V4.1 WP-U..WP-X Full Regression Suite ---

    def _load_scope_map(self) -> dict[str, dict]:
        doc = json.loads((BASE_DIR / "specs" / "public_fact_scope_v4_1.json").read_text(encoding="utf-8"))
        return {e["prototype_id"]: e for e in doc["prototypes"]}

    def test_R273_public_fact_scope_v4_1_complete_non_empty_and_disjoint_all_8(self) -> None:
        scopes = self._load_scope_map()
        self.assertEqual(sorted(scopes.keys()), [f"P2_U0{i}" for i in range(1, 9)])
        for pid, entry in scopes.items():
            for k in ("common_public_facts", "high_only_facts", "prohibited_solution_facts", "world_reference_facts"):
                self.assertIsInstance(entry.get(k), list)
                self.assertGreater(len(entry[k]), 0, f"Empty {k} in {pid}")
            self.assertEqual(entry["high_only_facts"], self.protos[pid]["high_info_elements"])
            cset = set(entry["common_public_facts"])
            self.assertEqual(len(cset & set(entry["prohibited_solution_facts"])), 0)
            self.assertEqual(len(cset & set(entry["high_only_facts"])), 0)

    def test_R274_world_state_facts_auto_approval_disabled_in_stage3a_payload(self) -> None:
        for pid, proto in self.protos.items():
            payload = payload_sanitizer_v3.build_stage3a_payload(
                "ANON_ABCDEF123456",
                {"puzzle": "問題文テスト。", "truth": proto["shared_truth_d_off"]},
                proto,
                self.atoms[pid],
            )
            chk = payload["prototype_checklist"]
            self.assertNotIn("approved_world_facts", chk)
            self.assertNotIn("approved_puzzle_facts", chk)
            self.assertNotEqual(set(chk["common_public_facts"]), set(proto["world_state"]["facts"]))

    def test_R275_u03_high_only_info_absent_from_common_public_facts(self) -> None:
        u03_common = " ".join(self._load_scope_map()["P2_U03"]["common_public_facts"])
        self.assertNotIn("翌週", u03_common)
        self.assertNotIn("通い続ける", u03_common)
        self.assertNotIn("初心者支援", u03_common)

    def test_R276_u04_solution_mechanism_absent_from_common_and_in_prohibited(self) -> None:
        u04 = self._load_scope_map()["P2_U04"]
        c_txt = " ".join(u04["common_public_facts"])
        p_txt = " ".join(u04["prohibited_solution_facts"])
        self.assertNotIn("役者", c_txt)
        self.assertNotIn("雇った", c_txt)
        self.assertNotIn("演出", c_txt)
        self.assertIn("役者", p_txt)
        self.assertIn("演出", p_txt)

    def test_R277_u07_thermal_expansion_mechanism_absent_from_common_and_in_prohibited(self) -> None:
        u07 = self._load_scope_map()["P2_U07"]
        c_txt = " ".join(u07["common_public_facts"])
        p_txt = " ".join(u07["prohibited_solution_facts"])
        self.assertNotIn("熱膨張", c_txt)
        self.assertNotIn("温め", c_txt)
        self.assertNotIn("冷やす", c_txt)
        self.assertIn("熱膨張", p_txt)
        self.assertIn("温め", p_txt)

    def test_R278_gen_4_prompts_and_stage3a_prompt_share_unified_fact_scope_definitions(self) -> None:
        required_tokens = (
            "common_public_facts",
            "high_only_facts",
            "prohibited_solution_facts",
            "world_reference_facts",
            "禁止規則は常に承認規則より優先",
        )
        for rel in verify_phase2_lock_v3.GEN_PROMPTS + ["prompts/v4/eval_stage3a_manipulation_check.md"]:
            txt = (BASE_DIR / rel).read_text(encoding="utf-8")
            for tok in required_tokens:
                self.assertIn(tok, txt, f"Missing {tok} in {rel}")

    def test_R279_low_condition_count_1_absent_true_is_hold_with_both_reason_codes(self) -> None:
        t = self.protos["P2_U03"]["shared_truth_d_off"]
        s3a = self._pass_3a(is_high=False, is_on=False)
        s3a["high_info_elements_present_count"] = 1
        s3a["low_info_omissions_all_absent"] = True
        res = work_lock_gate_v3.evaluate_cell_work_lock("C10_I_LOW_D_OFF", "あ" * 200, t, t, 1, s3a)
        self.assertEqual(res["status"], "HOLD")
        self.assertIn("LOW_HIGH_INFO_PRESENT", res["reasons"])
        self.assertIn("INCONSISTENT_INFO_MANIPULATION_FIELDS", res["reasons"])

    def test_R280_low_condition_count_2_absent_true_is_hold(self) -> None:
        t = self.protos["P2_U03"]["shared_truth_d_off"]
        s3a = self._pass_3a(is_high=False, is_on=False)
        s3a["high_info_elements_present_count"] = 2
        s3a["low_info_omissions_all_absent"] = True
        res = work_lock_gate_v3.evaluate_cell_work_lock("C10_I_LOW_D_OFF", "あ" * 200, t, t, 1, s3a)
        self.assertEqual(res["status"], "HOLD")
        self.assertIn("HIGH_INFO_COUNT_OUT_OF_SPEC", res["reasons"])
        self.assertIn("LOW_HIGH_INFO_PRESENT", res["reasons"])
        self.assertIn("INCONSISTENT_INFO_MANIPULATION_FIELDS", res["reasons"])

    def test_R281_low_condition_count_0_absent_false_is_hold(self) -> None:
        t = self.protos["P2_U03"]["shared_truth_d_off"]
        s3a = self._pass_3a(is_high=False, is_on=False)
        s3a["high_info_elements_present_count"] = 0
        s3a["low_info_omissions_all_absent"] = False
        res = work_lock_gate_v3.evaluate_cell_work_lock("C10_I_LOW_D_OFF", "あ" * 200, t, t, 1, s3a)
        self.assertEqual(res["status"], "HOLD")
        self.assertIn("low_info_omissions_not_all_absent", res["reasons"])

    def test_R282_low_condition_count_0_absent_true_passes(self) -> None:
        t = self.protos["P2_U03"]["shared_truth_d_off"]
        s3a = self._pass_3a(is_high=False, is_on=False)
        s3a["high_info_elements_present_count"] = 0
        s3a["low_info_omissions_all_absent"] = True
        res = work_lock_gate_v3.evaluate_cell_work_lock("C10_I_LOW_D_OFF", "あ" * 200, t, t, 1, s3a)
        self.assertEqual(res["status"], "PASS")

    def test_R283_high_condition_under_over_bool_none_rejected(self) -> None:
        t = self.protos["P2_U01"]["shared_truth_d_off"]
        for bad_val in (0, 2, -1, True, False, None):
            s3a = self._pass_3a(is_high=True, is_on=False)
            s3a["anonymous_id"] = "ANON_ABCDEF123456"
            s3a["high_info_elements_present_count"] = bad_val
            cell = work_lock_gate_v3.evaluate_cell_work_lock("C00_I_HIGH_D_OFF", "あ" * 200, t, t, 1, s3a)
            self.assertEqual(cell["status"], "HOLD", f"Expected HOLD for {bad_val!r}")
            if bad_val != 0:
                ok, errs = run_phase2_256.validate_stage_response(
                    "stage3a", s3a, {"anonymous_id": "ANON_ABCDEF123456"}, puzzle_text="あ" * 200, max_high_info_count=1
                )
                self.assertFalse(ok, f"Expected INVALID for {bad_val!r}")
                self.assertIn("HIGH_INFO_COUNT_OUT_OF_SPEC", errs)

    def test_R284_integrated_mock_run_1_low_contradiction_proto_completes_232_slots(self) -> None:
        def inject_1_low_contra(stage, model, payload, meta):
            res = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if stage == "stage3a" and meta["prototype_id"] == "P2_U03" and meta["condition_id"] == "C10_I_LOW_D_OFF":
                res["parsed"]["high_info_elements_present_count"] = 1
                res["parsed"]["low_info_omissions_all_absent"] = True
                res["raw_text"] = json.dumps(res["parsed"], ensure_ascii=False)
            return res

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=inject_1_low_contra, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "COMPLETE_WITH_MISSING")
            self.assertEqual(rep["n_valid_prototypes"], 7)
            self.assertEqual(rep["total_attempted_slots"], 232)
            self.assertTrue(rep["confirmatory_analysis_executed"])

    def test_R285_integrated_mock_run_2_low_contradiction_protos_v40_x12_halts_at_64(self) -> None:
        def inject_2_low_contra(stage, model, payload, meta):
            res = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if (
                stage == "stage3a"
                and meta["prototype_id"] in ("P2_U03", "P2_U04")
                and meta["condition_id"] == "C10_I_LOW_D_OFF"
            ):
                res["parsed"]["high_info_elements_present_count"] = 1
                res["parsed"]["low_info_omissions_all_absent"] = True
                res["raw_text"] = json.dumps(res["parsed"], ensure_ascii=False)
            return res

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=inject_2_low_contra, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "HALTED_WORK_LOCK")
            self.assertEqual(rep["api_calls_made_this_run"], 64)
            self.assertEqual(rep["total_attempted_slots"], 64)
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertEqual(rep["hold_prototypes"], ["P2_U03", "P2_U04"])
            self.assertEqual(rep["n_valid_prototypes"], 6)

    def test_R286_resume_and_analyze_preserve_identical_low_contradiction_halt_zero_sends(self) -> None:
        def inject_2_low_contra(stage, model, payload, meta):
            res = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if (
                stage == "stage3a"
                and meta["prototype_id"] in ("P2_U03", "P2_U04")
                and meta["condition_id"] == "C10_I_LOW_D_OFF"
            ):
                res["parsed"]["high_info_elements_present_count"] = 1
                res["parsed"]["low_info_omissions_all_absent"] = True
                res["raw_text"] = json.dumps(res["parsed"], ensure_ascii=False)
            return res

        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            r1 = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=out_dir, resume=False, api_fn=inject_2_low_contra, bootstrap_n=50
            )
            self.assertEqual(r1["store_status"], "HALTED_WORK_LOCK")
            r2 = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=out_dir, resume=True, api_fn=inject_2_low_contra, bootstrap_n=50
            )
            self.assertEqual(r2["store_status"], "HALTED_WORK_LOCK")
            self.assertEqual(r2["api_calls_made_this_run"], 0)
            self.assertFalse(r2["confirmatory_analysis_executed"])
            mock_dir = out_dir / "mock_run"
            ana = run_phase2_256.analyze_logs(
                mock_dir / "phase2_mockrun_log.jsonl",
                mock_dir / "attempt_ledger.jsonl",
                expected_mode="mock-run",
                bootstrap_n=50,
            )
            self.assertEqual(ana["store_status"], "HALTED_WORK_LOCK")
            self.assertFalse(ana["confirmatory_analysis_executed"])
            self.assertEqual(ana["hold_prototypes"], ["P2_U03", "P2_U04"])

    def test_R287_v3_9_real_32_and_counterfactual_consistency(self) -> None:
        strict = self._eval_v3_9_rules(190, 250, 0)
        relaxed = self._eval_v3_9_rules(140, 260, 2)
        self.assertEqual(len(strict["valid_protos"]), 0)
        self.assertEqual(len(relaxed["valid_protos"]), 6)
        self.assertEqual(strict["ranges_by_proto"]["P2_U02"], 62)
        self.assertEqual(strict["ranges_by_proto"]["P2_U03"], 52)
        self.assertEqual(strict["ranges_by_proto"]["P2_U06"], 34)
        self.assertEqual(strict["decision"], "STOP_INSUFFICIENT_PROTOTYPES")
        self.assertEqual(relaxed["decision"], "STOP_INSUFFICIENT_PROTOTYPES")

    def test_R288_wp_x_missing_population_disclosure_and_v4_1_full_readonly_manifest_pass(self) -> None:
        def fail_one_stage1(stage, model, payload, meta):
            if stage == "stage1" and meta["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                return {
                    "raw_text": "BAD",
                    "parsed": None,
                    "parse_error": "invalid_json",
                    "model_version": model,
                    "finish_reason": "STOP",
                    "token_usage": {},
                }
            return run_phase2_256.mock_api_call(stage, model, payload, meta)

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=fail_one_stage1, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "COMPLETE_WITH_MISSING")
            self.assertEqual(rep["n_valid_prototypes"], 7)
            self.assertEqual(rep["initial_planned_prototypes"], 8)
            self.assertEqual(rep["initial_length_evaluable_prototypes"], 7)
            self.assertEqual(rep["initial_length_excluded_prototypes"], ["P2_U01"])
            self.assertEqual(rep["initial_missing_cells"], 1)
            self.assertFalse(rep["initial_length_diagnostic_complete"])

        stored = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema_version"], "JCREATIVE_02_PHASE2_V4_2_MANIFEST")
        self.assertEqual(stored["file_count"], 23)
        ok, summary, errs = verify_phase2_lock_v3.verify_readonly(stored["bundle_sha256"])
        self.assertTrue(ok, errs)
        self.assertTrue(summary["readonly_verified"])
        self.assertEqual(summary["ast_assert_count"], 0)
        self.assertEqual(summary["crlf_file_count"], 0)
        self.assertEqual(summary["immutable_v3_9_scientific_assets_verified"], 6)
        self.assertEqual(summary["immutable_v3_9_analysis_modules_verified"], 2)
        self.assertTrue(summary["public_fact_scope_v4_1_verified"])

    # --- R-289 .. R-300: V4.2 WP-Y & WP-Z Full Regression Suite ---

    def test_R289_all_8_prototypes_have_1to1_high_info_and_low_omissions(self) -> None:
        self.assertEqual(len(self.protos), 8)
        for pid, proto in sorted(self.protos.items()):
            self.assertEqual(len(proto["high_info_elements"]), 1, f"{pid} high_info_elements != 1")
            self.assertGreaterEqual(len(proto["low_info_omissions"]), 1, f"{pid} low_info_omissions < 1")

    def test_R290_high_condition_count_1_absent_true_is_hold_with_both_reason_codes(self) -> None:
        t = self.protos["P2_U01"]["shared_truth_d_off"]
        s3a = self._pass_3a(is_high=True, is_on=False)
        s3a["high_info_elements_present_count"] = 1
        s3a["low_info_omissions_all_absent"] = True
        res = work_lock_gate_v3.evaluate_cell_work_lock("C00_I_HIGH_D_OFF", "あ" * 200, t, t, 1, s3a)
        self.assertEqual(res["status"], "HOLD")
        self.assertIn("HIGH_OMISSION_FLAG_MISMATCH", res["reasons"])
        self.assertIn("INCONSISTENT_INFO_MANIPULATION_FIELDS", res["reasons"])

    def test_R291_high_condition_count_1_absent_false_passes(self) -> None:
        t = self.protos["P2_U01"]["shared_truth_d_off"]
        s3a = self._pass_3a(is_high=True, is_on=False)
        s3a["high_info_elements_present_count"] = 1
        s3a["low_info_omissions_all_absent"] = False
        res = work_lock_gate_v3.evaluate_cell_work_lock("C00_I_HIGH_D_OFF", "あ" * 200, t, t, 1, s3a)
        self.assertEqual(res["status"], "PASS")

    def test_R292_high_condition_count_0_absent_true_or_false_is_hold(self) -> None:
        t = self.protos["P2_U01"]["shared_truth_d_off"]
        for absent_val in (True, False):
            s3a = self._pass_3a(is_high=True, is_on=False)
            s3a["high_info_elements_present_count"] = 0
            s3a["low_info_omissions_all_absent"] = absent_val
            res = work_lock_gate_v3.evaluate_cell_work_lock("C00_I_HIGH_D_OFF", "あ" * 200, t, t, 1, s3a)
            self.assertEqual(res["status"], "HOLD", f"Expected HOLD for absent={absent_val}")
            if absent_val:
                self.assertIn("HIGH_OMISSION_FLAG_MISMATCH", res["reasons"])

    def test_R293_low_condition_all_4_combinations_only_count_0_absent_true_passes(self) -> None:
        t = self.protos["P2_U03"]["shared_truth_d_off"]
        for cnt in (0, 1):
            for absent_val in (True, False):
                s3a = self._pass_3a(is_high=False, is_on=False)
                s3a["high_info_elements_present_count"] = cnt
                s3a["low_info_omissions_all_absent"] = absent_val
                res = work_lock_gate_v3.evaluate_cell_work_lock("C10_I_LOW_D_OFF", "あ" * 200, t, t, 1, s3a)
                expected = "PASS" if (cnt == 0 and absent_val is True) else "HOLD"
                self.assertEqual(res["status"], expected, f"cnt={cnt}, absent={absent_val}")

    def test_R294_integrated_mock_run_1_high_contradiction_proto_completes_232_slots(self) -> None:
        def inject_1_high_contra(stage, model, payload, meta):
            res = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if stage == "stage3a" and meta["prototype_id"] == "P2_U01" and meta["condition_id"] == "C00_I_HIGH_D_OFF":
                res["parsed"]["high_info_elements_present_count"] = 1
                res["parsed"]["low_info_omissions_all_absent"] = True
                res["raw_text"] = json.dumps(res["parsed"], ensure_ascii=False)
            return res

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=inject_1_high_contra, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "COMPLETE_WITH_MISSING")
            self.assertEqual(rep["n_valid_prototypes"], 7)
            self.assertEqual(rep["total_attempted_slots"], 232)
            self.assertTrue(rep["confirmatory_analysis_executed"])

    def test_R295_integrated_mock_run_2_high_contradiction_protos_halts_at_64(self) -> None:
        def inject_2_high_contra(stage, model, payload, meta):
            res = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if (
                stage == "stage3a"
                and meta["prototype_id"] in ("P2_U01", "P2_U02")
                and meta["condition_id"] == "C00_I_HIGH_D_OFF"
            ):
                res["parsed"]["high_info_elements_present_count"] = 1
                res["parsed"]["low_info_omissions_all_absent"] = True
                res["raw_text"] = json.dumps(res["parsed"], ensure_ascii=False)
            return res

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=inject_2_high_contra, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "HALTED_WORK_LOCK")
            self.assertEqual(rep["api_calls_made_this_run"], 64)
            self.assertEqual(rep["total_attempted_slots"], 64)
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertEqual(rep["hold_prototypes"], ["P2_U01", "P2_U02"])
            self.assertEqual(rep["n_valid_prototypes"], 6)

    def test_R296_v41_x11_high_puzzle_stripped_of_high_clue_with_contradictory_3a_halts_at_64(self) -> None:
        def inject_v41_x11(stage, model, payload, meta):
            res = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if (
                stage == "stage1"
                and meta["prototype_id"] in ("P2_U01", "P2_U02")
                and meta["condition_id"] == "C00_I_HIGH_D_OFF"
            ):
                # Strip high_info_elements from HIGH puzzle (simulating missing clue in HIGH)
                proto = self.protos[meta["prototype_id"]]
                puz = res["parsed"]["puzzle"]
                for hi in proto["high_info_elements"]:
                    puz = puz.replace(hi, "")
                while work_lock_gate_v3.normalized_char_len(puz) < 200:
                    puz += "周囲の人もその出来事を不思議に思い理由を尋ねた。"
                res["parsed"]["puzzle"] = puz[:200]
                res["raw_text"] = json.dumps(res["parsed"], ensure_ascii=False)
            elif (
                stage == "stage3a"
                and meta["prototype_id"] in ("P2_U01", "P2_U02")
                and meta["condition_id"] == "C00_I_HIGH_D_OFF"
            ):
                res["parsed"]["high_info_elements_present_count"] = 1
                res["parsed"]["low_info_omissions_all_absent"] = True
                res["raw_text"] = json.dumps(res["parsed"], ensure_ascii=False)
            return res

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=pathlib.Path(td), resume=False, api_fn=inject_v41_x11, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "HALTED_WORK_LOCK")
            self.assertEqual(rep["api_calls_made_this_run"], 64)
            self.assertFalse(rep["confirmatory_analysis_executed"])
            self.assertEqual(rep["hold_prototypes"], ["P2_U01", "P2_U02"])

    def test_R297_high_contradiction_resume_and_analyze_zero_additional_sends(self) -> None:
        def inject_2_high_contra(stage, model, payload, meta):
            res = run_phase2_256.mock_api_call(stage, model, payload, meta)
            if (
                stage == "stage3a"
                and meta["prototype_id"] in ("P2_U01", "P2_U02")
                and meta["condition_id"] == "C00_I_HIGH_D_OFF"
            ):
                res["parsed"]["high_info_elements_present_count"] = 1
                res["parsed"]["low_info_omissions_all_absent"] = True
                res["raw_text"] = json.dumps(res["parsed"], ensure_ascii=False)
            return res

        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            r1 = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=out_dir, resume=False, api_fn=inject_2_high_contra, bootstrap_n=50
            )
            self.assertEqual(r1["store_status"], "HALTED_WORK_LOCK")
            r2 = run_phase2_256.run_pipeline(
                mode="mock-run", out_dir=out_dir, resume=True, api_fn=inject_2_high_contra, bootstrap_n=50
            )
            self.assertEqual(r2["store_status"], "HALTED_WORK_LOCK")
            self.assertEqual(r2["api_calls_made_this_run"], 0)
            self.assertFalse(r2["confirmatory_analysis_executed"])
            mock_dir = out_dir / "mock_run"
            ana = run_phase2_256.analyze_logs(
                mock_dir / "phase2_mockrun_log.jsonl",
                mock_dir / "attempt_ledger.jsonl",
                expected_mode="mock-run",
                bootstrap_n=50,
            )
            self.assertEqual(ana["store_status"], "HALTED_WORK_LOCK")
            self.assertFalse(ana["confirmatory_analysis_executed"])
            self.assertEqual(ana["hold_prototypes"], ["P2_U01", "P2_U02"])

    def test_R298_v3_9_exact_32_works_lengths_and_det_match_6108_148_222(self) -> None:
        exp_lens = {
            "P2_U01": [189, 195, 180, 205],
            "P2_U02": [210, 222, 180, 160],
            "P2_U03": [191, 202, 169, 150],
            "P2_U04": [212, 201, 201, 190],
            "P2_U05": [194, 187, 186, 173],
            "P2_U06": [182, 174, 151, 148],
            "P2_U07": [197, 221, 195, 212],
            "P2_U08": [213, 221, 208, 189],
        }
        exp_det = {
            "P2_U01": [0, 0, 0, 0],
            "P2_U02": [0, 1, 0, 0],
            "P2_U03": [0, 0, 0, 1],
            "P2_U04": [1, 2, 2, 0],
            "P2_U05": [0, 0, 0, 0],
            "P2_U06": [0, 0, 0, 0],
            "P2_U07": [0, 1, 2, 0],
            "P2_U08": [0, 2, 1, 1],
        }
        self.assertEqual(self.V3_9_MEASURED_LENGTHS, exp_lens)
        self.assertEqual(self.V3_9_MEASURED_DET, exp_det)
        flat_lens = [v for pid in sorted(exp_lens) for v in exp_lens[pid]]
        self.assertEqual(len(flat_lens), 32)
        self.assertEqual(sum(flat_lens), 6108)
        self.assertEqual(min(flat_lens), 148)
        self.assertEqual(max(flat_lens), 222)

    def test_R299_v3_9_exact_ranges_violations_overlaps_and_hold_union(self) -> None:
        res = self._eval_v3_9_rules(190, 250, 0)
        self.assertEqual([res["ranges_by_proto"][f"P2_U0{i}"] for i in range(1, 9)], [25, 62, 52, 22, 21, 34, 26, 32])
        self.assertEqual([res["len_viols_by_proto"][f"P2_U0{i}"] for i in range(1, 9)], [2, 2, 2, 0, 3, 4, 0, 1])
        self.assertEqual([res["det_viols_by_proto"][f"P2_U0{i}"] for i in range(1, 9)], [0, 1, 1, 3, 0, 0, 2, 3])
        self.assertEqual([res["overlaps_by_proto"][f"P2_U0{i}"] for i in range(1, 9)], [0, 0, 1, 0, 0, 0, 0, 1])
        self.assertEqual(res["overlap_work_keys"], ["P2_U03__C11_I_LOW_D_ON", "P2_U08__C11_I_LOW_D_ON"])
        self.assertEqual([res["hold_cells_by_proto"][f"P2_U0{i}"] for i in range(1, 9)], [2, 3, 2, 3, 3, 4, 2, 3])
        self.assertEqual(res["union_hold_cells"], 22)

    def test_R300_strict_relaxed_normal_256_control_and_v4_2_manifest_immutable_14_pass(self) -> None:
        strict = self._eval_v3_9_rules(190, 250, 0)
        relaxed = self._eval_v3_9_rules(140, 260, 2)
        self.assertEqual(len(strict["valid_protos"]), 0)
        self.assertEqual(len(relaxed["valid_protos"]), 6)

        with tempfile.TemporaryDirectory() as td:
            rep = run_phase2_256.run_pipeline(
                mode="dry-run", out_dir=pathlib.Path(td), resume=False, bootstrap_n=50
            )
            self.assertEqual(rep["store_status"], "COMPLETE")
            self.assertEqual(rep["total_attempted_slots"], 256)
            self.assertEqual(rep["n_valid_prototypes"], 8)
            self.assertTrue(rep["confirmatory_analysis_executed"])
            self.assertTrue(rep["initial_length_diagnostic_complete"])

        stored = json.loads(verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema_version"], "JCREATIVE_02_PHASE2_V4_2_MANIFEST")
        self.assertEqual(stored["file_count"], 23)
        ok, summary, errs = verify_phase2_lock_v3.verify_readonly(stored["bundle_sha256"])
        self.assertTrue(ok, errs)
        self.assertTrue(summary["readonly_verified"])
        self.assertEqual(summary["ast_assert_count"], 0)
        self.assertEqual(summary["crlf_file_count"], 0)
        self.assertEqual(summary["immutable_14_assets_verified"], 14)
        self.assertEqual(summary["immutable_v3_9_scientific_assets_verified"], 6)
        self.assertEqual(summary["immutable_v3_9_analysis_modules_verified"], 2)
        self.assertEqual(summary["immutable_v4_1_scientific_assets_verified"], 6)


if __name__ == "__main__":
    unittest.main()
