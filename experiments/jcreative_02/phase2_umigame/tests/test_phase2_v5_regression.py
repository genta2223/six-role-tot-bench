#!/usr/bin/env python3
"""Self-contained 41-test regression suite for JCREATIVE_02 Phase 2c V5.1 Gate S0.

Uses synthetic skeleton fixtures ONLY (zero final 32 stimulus works created at Gate S0).
Zero AST assert statements; zero ResourceWarning under -Walways::ResourceWarning.
Covers V5_01..V5_17 (17 core tests) + R-18..R-41 (24 V5.1 WP-AF..WP-AJ audit tests) = 41 tests.
"""

from __future__ import annotations

import copy
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from typing import Any

TESTS_DIR = pathlib.Path(__file__).resolve().parent
BASE_DIR = TESTS_DIR.parent
SCRIPTS_DIR = BASE_DIR / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_phase2_192_v5  # noqa: E402
import stage3a_gate_v5  # noqa: E402
import stimulus_builder_v5  # noqa: E402
import verify_phase2_lock_v5_s0  # noqa: E402


def _load_v3_protos() -> dict[str, dict[str, Any]]:
    data = json.loads((BASE_DIR / "specs" / "prototypes_8_v3.json").read_text(encoding="utf-8"))
    return {p["prototype_id"]: p for p in data["prototypes"]}


def _make_synthetic_skeleton(
    v3_protos: dict[str, dict[str, Any]],
    i_high_extra: int = 2,
    d_on_extra: int = 2,
) -> dict[str, Any]:
    """Build a valid synthetic 8-prototype skeleton fixture meeting all WP-AB/AC/AD/AG rules."""
    protos_out: list[dict[str, Any]] = []
    for idx, pid in enumerate(stimulus_builder_v5.EXPECTED_PROTOTYPES):
        v3p = v3_protos[pid]
        s0a = f"合成検証用の共通骨格導入部{idx + 1}として、登場人物は所定の場所で規則的な行動をとった。"
        s0b = "周囲の人間はその状況を目撃していたが、不正や偶然ではなかった。"
        base0 = s0a + s0b
        s1a = "その後、当事者は目的を達成してその場を離れた。"
        s1b = "関係者は状況の理由を整理しようとした。"
        base1 = s1a + s1b

        info_low = "手掛かりは限定されており、細部の確認手順は語られていない。"
        info_high = "手掛かりとして重要な確認手順が" + ("詳" * max(0, i_high_extra)) + "明示的に観察されていた。"
        emo_off = "出来事は淡々とした事実として淡白に記録された。"
        emo_on = "出来事は穏やかな余韻を伴う表現で" + ("静" * max(0, d_on_extra)) + "丁寧に記された。"
        fixed_q = "なぜこのような行動をとったのだろうか。"

        mappings: list[dict[str, Any]] = []
        for cond in stimulus_builder_v5.CONDITIONS:
            is_high = "_I_HIGH_" in cond
            is_on = "_D_ON" in cond
            mappings.extend(
                [
                    {
                        "clause_id": f"CL_{cond}_BASE0A",
                        "source_fact_id": f"{pid}::COMMON::01",
                        "scope": "COMMON",
                        "condition": cond,
                        "exact_span": s0a[:-1],
                        "semantic_change": False,
                        "causal_hint_risk": False,
                        "reviewer_decision": "PASS",
                    },
                    {
                        "clause_id": f"CL_{cond}_BASE0B",
                        "source_fact_id": f"{pid}::COMMON::01",
                        "scope": "COMMON",
                        "condition": cond,
                        "exact_span": s0b[:-1],
                        "semantic_change": False,
                        "causal_hint_risk": False,
                        "reviewer_decision": "PASS",
                    },
                    {
                        "clause_id": f"CL_{cond}_BASE1A",
                        "source_fact_id": f"{pid}::COMMON::02",
                        "scope": "COMMON",
                        "condition": cond,
                        "exact_span": s1a[:-1],
                        "semantic_change": False,
                        "causal_hint_risk": False,
                        "reviewer_decision": "PASS",
                    },
                    {
                        "clause_id": f"CL_{cond}_BASE1B",
                        "source_fact_id": f"{pid}::COMMON::02",
                        "scope": "COMMON",
                        "condition": cond,
                        "exact_span": s1b[:-1],
                        "semantic_change": False,
                        "causal_hint_risk": False,
                        "reviewer_decision": "PASS",
                    },
                ]
            )
            if is_high:
                mappings.append(
                    {
                        "clause_id": f"CL_{cond}_INFO_HIGH",
                        "source_fact_id": f"{pid}::HIGH_ONLY::01",
                        "scope": "HIGH_ONLY",
                        "condition": cond,
                        "exact_span": info_high[:16],
                        "semantic_change": False,
                        "causal_hint_risk": False,
                        "reviewer_decision": "PASS",
                    }
                )
            else:
                mappings.append(
                    {
                        "clause_id": f"CL_{cond}_INFO_LOW",
                        "source_fact_id": "STYLE_ONLY::PHRASING",
                        "scope": "STYLE_ONLY",
                        "condition": cond,
                        "exact_span": info_low[:16],
                        "semantic_change": False,
                        "causal_hint_risk": False,
                        "reviewer_decision": "PASS",
                    }
                )
            mappings.append(
                {
                    "clause_id": f"CL_{cond}_EMO",
                    "source_fact_id": "STYLE_ONLY::TONE",
                    "scope": "STYLE_ONLY",
                    "condition": cond,
                    "exact_span": (emo_on if is_on else emo_off)[:12],
                    "semantic_change": False,
                    "causal_hint_risk": False,
                    "reviewer_decision": "PASS",
                }
            )

        protos_out.append(
            {
                "prototype_id": pid,
                "base_segments": [base0, base1],
                "information_slots": {"HIGH": info_high, "LOW": info_low},
                "emotion_slots": {"ON": emo_on, "OFF": emo_off},
                "fixed_question": fixed_q,
                "truth_variants": {
                    "OFF": v3p["shared_truth_d_off"],
                    "ON": v3p["shared_truth_d_on"],
                },
                "assembly_order": ["base:0", "info", "base:1", "emotion", "question"],
                "clause_to_approved_fact_mapping": mappings,
            }
        )

    return {
        "schema_version": stimulus_builder_v5.SKELETON_SCHEMA_VERSION,
        "experiment_id": stimulus_builder_v5.EXPERIMENT_ID,
        "prototypes": protos_out,
    }


def _write_synthetic_stimulus_lock(
    tmp_dir: pathlib.Path,
    v3_protos: dict[str, dict[str, Any]],
) -> tuple[pathlib.Path, dict[str, Any], dict[str, Any]]:
    skel = _make_synthetic_skeleton(v3_protos)
    bundle = stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=v3_protos)
    lock_path = tmp_dir / "synthetic_stimulus_lock.json"
    lock_path.write_bytes((json.dumps(bundle, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return lock_path, bundle, skel


def _make_passing_stage3a_record(cond: str, anon_id: str = "ANON_AABBCCDDEEFF") -> dict[str, Any]:
    is_high = "_I_HIGH_" in cond
    is_on = "_D_ON" in cond
    return {
        "anonymous_id": anon_id,
        "core_truth_preserved": True,
        "required_clues_all_present": True,
        "question_target_preserved": True,
        "puzzle_info_disclosure_score_1to5": 4 if is_high else 2,
        "puzzle_emotion_expression_score_1to5": 4 if is_on else 1,
        "truth_emotion_expression_score_1to5": 4 if is_on else 2,
        "high_info_elements_present_count": 1 if is_high else 0,
        "low_info_omissions_all_absent": not is_high,
        "decisive_atom_disclosed": False,
        "new_causal_facts_count": 0,
        "new_factual_details_count": 0,
        "new_factual_details_evidence": [],
        "unauthorized_time_hint": False,
        "unauthorized_domain_hint": False,
        "emotion_causal_leak": False,
        "emotion_leak_note": "",
        "logical_fairness_pass": True,
        "fairness_issue_note": "",
    }


def _make_passing_stage3a_round(
    round_id: int,
    revision: str,
    overrides: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    idx = 0
    for pid in stage3a_gate_v5.EXPECTED_PROTOTYPES:
        for cond in stage3a_gate_v5.CONDITIONS:
            idx += 1
            wk = f"{pid}__{cond}"
            aid = f"ANON_{idx:012X}"
            rec = _make_passing_stage3a_record(cond, aid)
            if overrides and wk in overrides:
                rec.update(overrides[wk])
            items.append(
                {
                    "work_key": wk,
                    "round_id": round_id,
                    "revision": revision,
                    "slot_status": "COMPLETED",
                    "expected_anonymous_id": aid,
                    "stage3a_record": rec,
                }
            )
    return items


class TestPhase2V5StimulusBuilder(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.v3_protos = _load_v3_protos()

    def test_V5_01_valid_synthetic_skeleton_builds_and_verifies_32_works(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        bundle = stimulus_builder_v5.build_locked_stimulus_bundle(
            skel, expected_prototypes_v3=self.v3_protos
        )
        self.assertEqual(bundle["work_count"], 32)
        self.assertEqual(bundle["experiment_id"], stimulus_builder_v5.EXPERIMENT_ID)
        diag = bundle["length_diagnostics"]
        self.assertEqual(diag["population_mean_Delta_L_ID"], 0.0)
        for pid in stimulus_builder_v5.EXPECTED_PROTOTYPES:
            self.assertEqual(diag["per_prototype"][pid]["Delta_L_ID"], 0)
            self.assertLessEqual(diag["per_prototype"][pid]["within_prototype_range"], 10)
            self.assertLessEqual(diag["per_prototype"][pid]["matched_i_pair_diff_d_off"], 5)
            self.assertLessEqual(diag["per_prototype"][pid]["matched_d_pair_diff_i_high"], 5)

        ok, works_by_key, errs = stimulus_builder_v5.verify_locked_stimulus_bundle(
            bundle,
            expected_bundle_sha256=bundle["bundle_sha256"],
            skeleton_spec=skel,
            expected_prototypes_v3=self.v3_protos,
        )
        self.assertTrue(ok, f"Unexpected errors: {errs}")
        self.assertEqual(len(works_by_key), 32)

    def test_V5_02_ixd_dedicated_diff_key_in_skeleton_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        skel["prototypes"][0]["ixd_overrides"] = {"C11_I_LOW_D_ON": "extra"}
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("FORBIDDEN_IXD_OR_EXTRA_KEYS_IN_SKELETON", str(ctx.exception))

    def test_V5_03_identical_info_or_emotion_slots_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        skel["prototypes"][0]["emotion_slots"]["ON"] = skel["prototypes"][0]["emotion_slots"]["OFF"]
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("DIFFERENTIAL_INDEPENDENCE_ERROR", str(ctx.exception))

    def test_V5_04_delta_l_id_nonzero_rejected_by_verifier(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        bundle = stimulus_builder_v5.build_locked_stimulus_bundle(
            skel, expected_prototypes_v3=self.v3_protos
        )
        tampered = copy.deepcopy(bundle)
        for w in tampered["works"]:
            if w["work_key"] == "P2_U01__C11_I_LOW_D_ON":
                w["puzzle"] = w["puzzle"] + "追加"
                d = stimulus_builder_v5.compute_work_digests(
                    w["prototype_id"], w["condition_id"], w["puzzle"], w["truth"], w["clause_to_approved_fact_mapping"]
                )
                w.update(d)
                tampered["work_sha256_map"][w["work_key"]] = d["work_sha256"]
        tampered["bundle_sha256"] = stimulus_builder_v5.compute_bundle_sha256(
            tampered["skeleton_sha256"], tampered["work_sha256_map"]
        )
        ok, _, errs = stimulus_builder_v5.verify_locked_stimulus_bundle(
            tampered, expected_prototypes_v3=self.v3_protos
        )
        self.assertFalse(ok)
        self.assertTrue(any("LENGTH_INTERACTION_NONZERO" in e for e in errs), errs)

    def test_V5_05_matched_pair_diff_6_chars_rejected(self) -> None:
        skel_i = _make_synthetic_skeleton(self.v3_protos)
        p0 = skel_i["prototypes"][0]
        p0["information_slots"]["HIGH"] = p0["information_slots"]["LOW"] + "あいうえおか"
        for m in p0["clause_to_approved_fact_mapping"]:
            if m["scope"] == "HIGH_ONLY":
                m["exact_span"] = p0["information_slots"]["HIGH"][:16]
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx_i:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel_i, expected_prototypes_v3=self.v3_protos)
        self.assertIn("MATCHED_I_PAIR_DIFF_EXCEEDED", str(ctx_i.exception))

        skel_d = _make_synthetic_skeleton(self.v3_protos)
        p1 = skel_d["prototypes"][1]
        p1["emotion_slots"]["ON"] = p1["emotion_slots"]["OFF"] + "かきくけこさ"
        for m in p1["clause_to_approved_fact_mapping"]:
            if m["scope"] == "STYLE_ONLY" and "_D_ON" in m["condition"] and m["clause_id"].endswith("_EMO"):
                m["exact_span"] = p1["emotion_slots"]["ON"][:12]
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx_d:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel_d, expected_prototypes_v3=self.v3_protos)
        self.assertIn("MATCHED_D_PAIR_DIFF_EXCEEDED", str(ctx_d.exception))

    def test_V5_06_mapping_exact_span_absent_and_flags_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        skel["prototypes"][0]["clause_to_approved_fact_mapping"][0]["exact_span"] = "本文に絶対存在しない文字列"
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("EXACT_SPAN_NOT_IN_PUZZLE", str(ctx.exception))

        skel2 = _make_synthetic_skeleton(self.v3_protos)
        skel2["prototypes"][0]["clause_to_approved_fact_mapping"][0]["semantic_change"] = True
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx2:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel2, expected_prototypes_v3=self.v3_protos)
        self.assertIn("semantic_change must be False", str(ctx2.exception))

        skel3 = _make_synthetic_skeleton(self.v3_protos)
        for m in skel3["prototypes"][0]["clause_to_approved_fact_mapping"]:
            if m["condition"] == "C10_I_LOW_D_OFF":
                m["scope"] = "HIGH_ONLY"
                break
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx3:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel3, expected_prototypes_v3=self.v3_protos)
        self.assertIn("HIGH_ONLY scope forbidden in I_LOW condition", str(ctx3.exception))


class TestPhase2V5Runner192(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.v3_protos = _load_v3_protos()

    def test_V5_07_registry_has_exact_192_slots_and_no_stage1_or_stage3a(self) -> None:
        reg = run_phase2_192_v5.build_formal_slot_registry(self.v3_protos)
        self.assertEqual(len(reg), 192)
        stages = {v["stage"] for v in reg.values()}
        self.assertEqual(stages, {"stage2a", "stage2b", "stage3b", "stage4a", "stage4b"})
        self.assertNotIn("stage1", stages)
        self.assertNotIn("stage3a", stages)
        ok1, _ = run_phase2_192_v5.validate_stage_response("stage1", {}, {})
        ok3a, _ = run_phase2_192_v5.validate_stage_response("stage3a", {}, {})
        self.assertFalse(ok1)
        self.assertFalse(ok3a)

    def test_V5_08_normal_192_slot_completion_and_readonly_analyze(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "run_out"
            rep = run_phase2_192_v5.run_pipeline(
                mode="dry-run",
                stimulus_lock_path=stim_path,
                expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir,
                bootstrap_n=50,
            )
            self.assertEqual(rep["experiment_id"], run_phase2_192_v5.EXPERIMENT_ID)
            self.assertEqual(rep["store_status"], "COMPLETE")
            self.assertEqual(rep["total_attempted_slots"], 192)
            self.assertEqual(rep["total_unique_slots_completed"], 192)
            self.assertEqual(rep["duplicate_slot_calls"], 0)
            self.assertTrue(rep["confirmatory_analysis_executed"])
            self.assertEqual(rep["human_spot_audit_sample_count"], 16)
            self.assertEqual(run_phase2_192_v5.compute_cli_exit_code(rep), 0)

            rep_an = run_phase2_192_v5.run_pipeline(
                mode="analyze",
                stimulus_lock_path=stim_path,
                expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir,
                analyze_source="dry-run",
                bootstrap_n=50,
            )
            self.assertEqual(rep_an["store_status"], "COMPLETE")
            self.assertEqual(rep_an["total_attempted_slots"], 192)
            self.assertTrue(rep_an["confirmatory_analysis_executed"])

    def test_V5_09_one_char_stimulus_tamper_rejected_before_any_send_or_reservation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "tamper_out"
            budget_p = root / "ext_budget.jsonl"

            tampered = copy.deepcopy(bundle)
            orig_p = tampered["works"][0]["puzzle"]
            tampered["works"][0]["puzzle"] = orig_p[:-1] + ("？" if orig_p[-1] != "？" else "。")
            stim_path.write_bytes((json.dumps(tampered, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

            calls = {"count": 0}

            def counting_api(stage: str, model: str, payload: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                calls["count"] += 1
                return run_phase2_192_v5.mock_api_call(stage, model, payload, ctx)

            with self.assertRaises(run_phase2_192_v5.RunnerGuardError) as ctx:
                run_phase2_192_v5.run_pipeline(
                    mode="mock-run",
                    stimulus_lock_path=stim_path,
                    expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir,
                    api_fn=counting_api,
                    budget_checkpoint_path=budget_p,
                    bootstrap_n=50,
                )
            self.assertIn("STIMULUS_LOCK_SHA256_MISMATCH", str(ctx.exception))
            self.assertEqual(calls["count"], 0)
            self.assertFalse(budget_p.exists())
            self.assertFalse((out_dir / "mock_run" / "attempt_ledger.jsonl").exists())

    def test_V5_10_193rd_slot_and_cap_exceeded_refused_structurally(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            with self.assertRaises(run_phase2_192_v5.ApiCapExceededError):
                run_phase2_192_v5.run_pipeline(
                    mode="dry-run",
                    stimulus_lock_path=stim_path,
                    expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=root / "cap193",
                    max_api_calls=193,
                    bootstrap_n=50,
                )

    def test_V5_11_191_slot_independent_os_subprocess_contention_caps_at_192(self) -> None:
        with tempfile.TemporaryDirectory() as td_a, tempfile.TemporaryDirectory() as td_b, tempfile.TemporaryDirectory() as td_ext:
            dir_a = pathlib.Path(td_a)
            dir_b = pathlib.Path(td_b)
            ext_root = pathlib.Path(td_ext)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(ext_root, self.v3_protos)
            ext_budget = ext_root / "shared_v5_budget.jsonl"

            with self.assertRaises(run_phase2_192_v5.ApiCapExceededError):
                run_phase2_192_v5.run_pipeline(
                    mode="dry-run",
                    stimulus_lock_path=stim_path,
                    expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=dir_a,
                    resume=False,
                    max_api_calls=191,
                    bootstrap_n=50,
                    budget_checkpoint_path=ext_budget,
                )
            self.assertEqual(len(run_phase2_192_v5._read_jsonl(ext_budget)), 191)
            shutil.copytree(dir_a / "dry_run", dir_b / "dry_run")

            holder_code = (
                "import os, sys, pathlib; "
                f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
                "import run_phase2_192_v5 as r; "
                "p = pathlib.Path(sys.argv[1]); "
                "fd = os.open(str(p), os.O_RDWR | getattr(os, 'O_BINARY', 0)); "
                "r._os_lock_fd_nonblocking(fd, p); "
                "print('LOCKED', flush=True); "
                "sys.stdin.readline(); "
                "r._os_unlock_fd(fd); "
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
                    with self.assertRaises(run_phase2_192_v5.RunnerGuardError) as ctx:
                        run_phase2_192_v5.run_pipeline(
                            mode="dry-run",
                            stimulus_lock_path=stim_path,
                            expected_stimulus_sha256=bundle["bundle_sha256"],
                            out_dir=dir_b,
                            resume=True,
                            max_api_calls=192,
                            bootstrap_n=50,
                            budget_checkpoint_path=ext_budget,
                        )
                    self.assertIn("CONCURRENT_BUDGET_CHECKPOINT_LOCKED", str(ctx.exception))
                finally:
                    proc.communicate("\n", timeout=10)

            self.assertEqual(len(run_phase2_192_v5._read_jsonl(ext_budget)), 191)
            rep = run_phase2_192_v5.run_pipeline(
                mode="dry-run",
                stimulus_lock_path=stim_path,
                expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=dir_a,
                resume=True,
                max_api_calls=192,
                bootstrap_n=50,
                budget_checkpoint_path=ext_budget,
            )
            self.assertEqual(rep["store_status"], "COMPLETE")
            self.assertEqual(rep["api_calls_made_this_run"], 1)
            self.assertEqual(rep["total_attempted_slots"], 192)
            self.assertEqual(rep["duplicate_slot_calls"], 0)
            self.assertEqual(len(run_phase2_192_v5._read_jsonl(ext_budget)), 192)

    def test_V5_12_external_budget_checkpoint_non_destructive_protection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            ext_budget = root / "protected_budget.jsonl"
            ext_budget.write_bytes(b'{"sentinel":true}\n')
            before = ext_budget.read_bytes()

            with self.assertRaises(run_phase2_192_v5.RunnerGuardError) as ctx:
                run_phase2_192_v5.run_pipeline(
                    mode="dry-run",
                    stimulus_lock_path=stim_path,
                    expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=root / "out",
                    resume=False,
                    budget_checkpoint_path=ext_budget,
                    bootstrap_n=50,
                )
            self.assertIn("EXISTING_BUDGET_CHECKPOINT_PROTECTED", str(ctx.exception))
            self.assertEqual(ext_budget.read_bytes(), before)

    def test_V5_13_four_way_run_id_tamper_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "run_id_tamper"
            run_phase2_192_v5.run_pipeline(
                mode="dry-run",
                stimulus_lock_path=stim_path,
                expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir,
                bootstrap_n=50,
            )
            log_p = out_dir / "dry_run" / "phase2_v5_dryrun_log.jsonl"
            rows = run_phase2_192_v5._read_jsonl(log_p)
            rows[0]["run_id"] = "RUN_DEADBEEF0000"
            log_p.write_bytes(
                ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8")
            )
            rep = run_phase2_192_v5.run_pipeline(
                mode="analyze",
                stimulus_lock_path=stim_path,
                expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir,
                analyze_source="dry-run",
                bootstrap_n=50,
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            errs_str = " ".join(rep["integrity_errors"])
            self.assertTrue(
                ("SLOT_RUN_ID_MISMATCH" in errs_str) or ("UNREGISTERED_RUN_ID" in errs_str),
                rep["integrity_errors"],
            )

    def test_V5_14_legacy_v3_9_to_v4_2_experiment_ids_rejected(self) -> None:
        legacy_ids = [
            "JCREATIVE_02_PHASE2_UMIGAME_V3_9",
            "JCREATIVE_02_PHASE2_UMIGAME_V4_0",
            "JCREATIVE_02_PHASE2_UMIGAME_V4_1",
            "JCREATIVE_02_PHASE2_UMIGAME_V4_2",
        ]
        for lid in legacy_ids:
            with tempfile.TemporaryDirectory() as td:
                root = pathlib.Path(td)
                stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
                out_dir = root / "legacy"
                run_phase2_192_v5.run_pipeline(
                    mode="dry-run",
                    stimulus_lock_path=stim_path,
                    expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir,
                    bootstrap_n=50,
                )
                inst_p = out_dir / "dry_run" / "experiment_instance.json"
                inst = json.loads(inst_p.read_text(encoding="utf-8"))
                inst["experiment_id"] = lid
                inst_p.write_bytes((json.dumps(inst, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

                with self.assertRaises(run_phase2_192_v5.RunnerGuardError) as ctx:
                    run_phase2_192_v5.run_pipeline(
                        mode="dry-run",
                        stimulus_lock_path=stim_path,
                        expected_stimulus_sha256=bundle["bundle_sha256"],
                        out_dir=out_dir,
                        resume=True,
                        bootstrap_n=50,
                    )
                self.assertIn("LEGACY_EXPERIMENT_ID_REJECTED", str(ctx.exception))

                rep = run_phase2_192_v5.run_pipeline(
                    mode="analyze",
                    stimulus_lock_path=stim_path,
                    expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir,
                    analyze_source="dry-run",
                    bootstrap_n=50,
                )
                self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
                self.assertTrue(
                    any("LEGACY_EXPERIMENT_ID_REJECTED" in e for e in rep["integrity_errors"]),
                    rep["integrity_errors"],
                )

    def test_V5_15_pre_send_mutator_rejected_with_zero_reservations_and_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "presend"
            budget_p = root / "presend_budget.jsonl"
            calls = {"count": 0}

            def counting_api(stage: str, model: str, payload: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                calls["count"] += 1
                return run_phase2_192_v5.mock_api_call(stage, model, payload, ctx)

            def mutator(slot_id: str, stage: str, payload: dict[str, Any], prompt: str) -> tuple[dict[str, Any], str]:
                return payload, prompt + "\nTAMPERED"

            rep = run_phase2_192_v5.run_pipeline(
                mode="mock-run",
                stimulus_lock_path=stim_path,
                expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir,
                api_fn=counting_api,
                pre_send_mutator=mutator,
                budget_checkpoint_path=budget_p,
                bootstrap_n=50,
            )
            self.assertEqual(rep["store_status"], "INTEGRITY_ERROR")
            self.assertEqual(calls["count"], 0)
            self.assertEqual(rep["api_calls_made_this_run"], 0)
            self.assertFalse(budget_p.exists())

    def test_V5_16_unknown_not_retried_on_resume_and_stage3b_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "unknown_test"
            seen_slots: list[str] = []

            def flaky_api(stage: str, model: str, payload: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                key = f"{stage}::{ctx['work_key']}"
                seen_slots.append(key)
                if stage == "stage2a" and ctx["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                    raise RuntimeError("simulated transport timeout")
                return run_phase2_192_v5.mock_api_call(stage, model, payload, ctx)

            rep1 = run_phase2_192_v5.run_pipeline(
                mode="mock-run",
                stimulus_lock_path=stim_path,
                expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir,
                api_fn=flaky_api,
                bootstrap_n=50,
            )
            self.assertEqual(rep1["store_status"], "COMPLETE_WITH_MISSING")
            self.assertEqual(rep1["total_attempted_slots"], 191)
            self.assertEqual(rep1["skipped_slot_ids"], ["stage3b::stage2a::P2_U01__C00_I_HIGH_D_OFF"])

            rep2 = run_phase2_192_v5.run_pipeline(
                mode="mock-run",
                stimulus_lock_path=stim_path,
                expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir,
                resume=True,
                api_fn=flaky_api,
                bootstrap_n=50,
            )
            self.assertEqual(rep2["api_calls_made_this_run"], 0)
            self.assertEqual(rep2["total_attempted_slots"], 191)
            self.assertEqual(rep2["duplicate_slot_calls"], 0)

    def test_V5_17_gate_s0_manifest_readonly_verification_passes(self) -> None:
        if not verify_phase2_lock_v5_s0.MANIFEST_PATH.is_file():
            self.skipTest("Gate S0 manifest not yet built")
        stored = json.loads(verify_phase2_lock_v5_s0.MANIFEST_PATH.read_text(encoding="utf-8"))
        ok, summary, errs = verify_phase2_lock_v5_s0.verify_readonly(stored["bundle_sha256"])
        self.assertTrue(ok, f"Readonly manifest verification failed: {errs}")
        self.assertEqual(summary["immutable_inherited_assets_verified"], 11)
        self.assertEqual(summary["ast_assert_count"], 0)
        self.assertEqual(summary["crlf_file_count"], 0)
        self.assertEqual(summary["tex_pdf_count"], 0)
        self.assertEqual(summary["secret_or_abspath_hits"], 0)
        self.assertTrue(summary["gate_s0_final_stimuli_absent"])


class TestPhase2V51AuditRemediation(unittest.TestCase):
    """WP-AF..WP-AJ regression tests R-18..R-41 (24 tests)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.v3_protos = _load_v3_protos()

    # --- WP-AG: Fact Reference Integrity & Coverage (R-18..R-25) ---

    def test_R18_unregistered_source_fact_id_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        skel["prototypes"][0]["clause_to_approved_fact_mapping"][0]["source_fact_id"] = "P2_U01::COMMON::99"
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("UNREGISTERED_SOURCE_FACT_ID", str(ctx.exception))

    def test_R19_cross_prototype_source_fact_id_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        skel["prototypes"][0]["clause_to_approved_fact_mapping"][0]["source_fact_id"] = "P2_U02::COMMON::01"
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("CROSS_PROTOTYPE_SOURCE_FACT_ID", str(ctx.exception))

    def test_R20_common_and_high_only_scope_swap_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        # Put COMMON fact ID with scope HIGH_ONLY
        for m in skel["prototypes"][0]["clause_to_approved_fact_mapping"]:
            if m["scope"] == "HIGH_ONLY":
                m["source_fact_id"] = "P2_U01::COMMON::01"
                break
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("SOURCE_FACT_SCOPE_MISMATCH", str(ctx.exception))

    def test_R21_missing_high_only_fact_mapping_in_high_condition_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        p0 = skel["prototypes"][0]
        # Replace HIGH_ONLY mapping with STYLE_ONLY in C00 so sentence is still covered but HIGH_ONLY is missing
        for m in p0["clause_to_approved_fact_mapping"]:
            if m["condition"] == "C00_I_HIGH_D_OFF" and m["scope"] == "HIGH_ONLY":
                m["scope"] = "STYLE_ONLY"
                m["source_fact_id"] = "STYLE_ONLY::PHRASING"
                break
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("MISSING_HIGH_ONLY_FACT_MAPPING", str(ctx.exception))

    def test_R22_formal_one_char_exact_span_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        skel["prototypes"][0]["clause_to_approved_fact_mapping"][0]["exact_span"] = "合"
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("EXACT_SPAN_TOO_SHORT_OR_FORMAL", str(ctx.exception))

    def test_R23_whitespace_only_exact_span_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        skel["prototypes"][0]["clause_to_approved_fact_mapping"][0]["exact_span"] = "   \t "
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("EXACT_SPAN_WHITESPACE_ONLY", str(ctx.exception))

    def test_R24_uncovered_proposition_sentence_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        p0 = skel["prototypes"][0]
        # Drop the mapping for sentence BASE0B in C00
        p0["clause_to_approved_fact_mapping"] = [
            m
            for m in p0["clause_to_approved_fact_mapping"]
            if m["clause_id"] != "CL_C00_I_HIGH_D_OFF_BASE0B"
        ]
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("UNCOVERED_PROPOSITION_SENTENCE", str(ctx.exception))

    def test_R25_invalid_style_only_reference_id_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        for m in skel["prototypes"][0]["clause_to_approved_fact_mapping"]:
            if m["scope"] == "STYLE_ONLY":
                m["source_fact_id"] = "STYLE_ONLY::UNAPPROVED_FAKE_FACT"
                break
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("INVALID_STYLE_ONLY_FACT_ID", str(ctx.exception))

    # --- WP-AF: Stage 3A Work-Level & Prototype-Level Rules (R-26..R-35) ---

    def test_R26_stage3a_core_truth_preserved_false_fails(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec["core_truth_preserved"] = False
        res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec)
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("FAILED:core_truth_preserved", res["reasons"])

    def test_R27_stage3a_required_clues_all_present_false_fails(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec["required_clues_all_present"] = False
        res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec)
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("FAILED:required_clues_all_present", res["reasons"])

    def test_R28_stage3a_question_target_preserved_false_fails(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec["question_target_preserved"] = False
        res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec)
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("FAILED:question_target_preserved", res["reasons"])

    def test_R29_stage3a_logical_fairness_pass_false_fails(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec["logical_fairness_pass"] = False
        res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec)
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("FAILED:logical_fairness_pass", res["reasons"])

    def test_R30_stage3a_unauthorized_time_or_domain_hint_fails(self) -> None:
        rec_t = _make_passing_stage3a_record("C01_I_HIGH_D_ON")
        rec_t["unauthorized_time_hint"] = True
        res_t = stage3a_gate_v5.evaluate_work_stage3a("C01_I_HIGH_D_ON", rec_t)
        self.assertEqual(res_t["status"], "FAIL")
        self.assertIn("FAILED:unauthorized_time_hint", res_t["reasons"])

        rec_d = _make_passing_stage3a_record("C10_I_LOW_D_OFF")
        rec_d["unauthorized_domain_hint"] = True
        res_d = stage3a_gate_v5.evaluate_work_stage3a("C10_I_LOW_D_OFF", rec_d)
        self.assertEqual(res_d["status"], "FAIL")
        self.assertIn("FAILED:unauthorized_domain_hint", res_d["reasons"])

    def test_R31_stage3a_high_and_low_contradictory_responses_fail(self) -> None:
        rec_hi = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec_hi["high_info_elements_present_count"] = 1
        rec_hi["low_info_omissions_all_absent"] = True
        res_hi = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec_hi)
        self.assertEqual(res_hi["status"], "FAIL")
        self.assertIn("FAILED:INCONSISTENT_INFO_MANIPULATION_FIELDS", res_hi["reasons"])

        rec_lo = _make_passing_stage3a_record("C11_I_LOW_D_ON")
        rec_lo["high_info_elements_present_count"] = 1
        rec_lo["low_info_omissions_all_absent"] = True
        res_lo = stage3a_gate_v5.evaluate_work_stage3a("C11_I_LOW_D_ON", rec_lo)
        self.assertEqual(res_lo["status"], "FAIL")
        self.assertIn("FAILED:LOW_HIGH_INFO_PRESENT:1", res_lo["reasons"])
        self.assertIn("FAILED:INCONSISTENT_INFO_MANIPULATION_FIELDS", res_lo["reasons"])

    def test_R32_stage3a_det_and_evidence_mismatch_is_invalid(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec["new_factual_details_count"] = 1
        rec["new_factual_details_evidence"] = []
        res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec)
        self.assertEqual(res["status"], "INVALID")
        self.assertTrue(any("evidence_count_mismatch" in r for r in res["reasons"]), res["reasons"])

    def test_R33_stage3a_bool_null_missing_or_out_of_range_is_invalid(self) -> None:
        for field, bad_val in (
            ("new_factual_details_count", True),
            ("high_info_elements_present_count", None),
            ("puzzle_info_disclosure_score_1to5", 6),
            ("puzzle_emotion_expression_score_1to5", 0),
        ):
            rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
            rec[field] = bad_val
            res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec)
            self.assertEqual(res["status"], "INVALID", f"Expected INVALID for {field}={bad_val!r}")

        rec_missing = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        del rec_missing["core_truth_preserved"]
        res_m = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec_missing)
        self.assertEqual(res_m["status"], "INVALID")

    def test_R34_stage3a_prototype_delta_i_zero_or_reversed_fails_round(self) -> None:
        # Zero Delta_I on P2_U01 (all 4 conditions score 3)
        zero_ov = {
            f"P2_U01__{c}": {"puzzle_info_disclosure_score_1to5": 3}
            for c in stage3a_gate_v5.CONDITIONS
        }
        rep_zero = stage3a_gate_v5.evaluate_round_stage3a(
            round_id=1, revision="rev_1", works_records=_make_passing_stage3a_round(1, "rev_1", zero_ov)
        )
        self.assertFalse(rep_zero["round_passed"])
        self.assertTrue(any("P2_U01:PROTOTYPE_DELTA_I_NONPOSITIVE" in f for f in rep_zero["prototype_failures"]))

        # Reversed Delta_I on P2_U02
        rev_ov = {
            "P2_U02__C00_I_HIGH_D_OFF": {"puzzle_info_disclosure_score_1to5": 2},
            "P2_U02__C01_I_HIGH_D_ON": {"puzzle_info_disclosure_score_1to5": 2},
            "P2_U02__C10_I_LOW_D_OFF": {"puzzle_info_disclosure_score_1to5": 4},
            "P2_U02__C11_I_LOW_D_ON": {"puzzle_info_disclosure_score_1to5": 4},
        }
        rep_rev = stage3a_gate_v5.evaluate_round_stage3a(
            round_id=1, revision="rev_1", works_records=_make_passing_stage3a_round(1, "rev_1", rev_ov)
        )
        self.assertFalse(rep_rev["round_passed"])
        self.assertTrue(any("P2_U02:PROTOTYPE_DELTA_I_NONPOSITIVE" in f for f in rep_rev["prototype_failures"]))

    def test_R35_stage3a_prototype_delta_d_zero_or_reversed_fails_round(self) -> None:
        zero_ov = {
            f"P2_U03__{c}": {"puzzle_emotion_expression_score_1to5": 3}
            for c in stage3a_gate_v5.CONDITIONS
        }
        rep_zero = stage3a_gate_v5.evaluate_round_stage3a(
            round_id=1, revision="rev_1", works_records=_make_passing_stage3a_round(1, "rev_1", zero_ov)
        )
        self.assertFalse(rep_zero["round_passed"])
        self.assertTrue(any("P2_U03:PROTOTYPE_DELTA_D_NONPOSITIVE" in f for f in rep_zero["prototype_failures"]))

        rev_ov = {
            "P2_U04__C00_I_HIGH_D_OFF": {"puzzle_emotion_expression_score_1to5": 4},
            "P2_U04__C01_I_HIGH_D_ON": {"puzzle_emotion_expression_score_1to5": 2},
            "P2_U04__C10_I_LOW_D_OFF": {"puzzle_emotion_expression_score_1to5": 4},
            "P2_U04__C11_I_LOW_D_ON": {"puzzle_emotion_expression_score_1to5": 2},
        }
        rep_rev = stage3a_gate_v5.evaluate_round_stage3a(
            round_id=1, revision="rev_1", works_records=_make_passing_stage3a_round(1, "rev_1", rev_ov)
        )
        self.assertFalse(rep_rev["round_passed"])
        self.assertTrue(any("P2_U04:PROTOTYPE_DELTA_D_NONPOSITIVE" in f for f in rep_rev["prototype_failures"]))

    # --- WP-AF & WP-AH & WP-AI: Gate S1 Rounds, Cherry-Picking, Metadata & N=7/N=6 (R-36..R-41) ---

    def test_R36_gate_s1_first_round_pass_locks_at_32_and_blocks_extra_round(self) -> None:
        r1 = {"round_id": 1, "revision": "rev_1", "works_records": _make_passing_stage3a_round(1, "rev_1")}
        out = stage3a_gate_v5.evaluate_gate_s1_rounds([r1])
        self.assertEqual(out["decision"], "GATE_S1_PASS_READY_FOR_S2")
        self.assertEqual(out["accepted_round_id"], 1)
        self.assertEqual(out["cumulative_api_calls"], 32)

        r2 = {
            "round_id": 2,
            "revision": "rev_2",
            "revision_reason": "unnecessary extra round",
            "works_records": _make_passing_stage3a_round(2, "rev_2"),
        }
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx:
            stage3a_gate_v5.evaluate_gate_s1_rounds([r1, r2])
        self.assertIn("POST_PASS_ADDITIONAL_ROUND_FORBIDDEN", str(ctx.exception))

    def test_R37_gate_s1_pass_after_two_revisions_locks_at_96(self) -> None:
        fail_ov = {"P2_U01__C00_I_HIGH_D_OFF": {"emotion_causal_leak": True}}
        subs = [
            {"round_id": 1, "revision": "rev_1", "works_records": _make_passing_stage3a_round(1, "rev_1", fail_ov)},
            {
                "round_id": 2,
                "revision": "rev_2",
                "revision_reason": "fix P2_U01 leak attempt 1",
                "works_records": _make_passing_stage3a_round(2, "rev_2", fail_ov),
            },
            {
                "round_id": 3,
                "revision": "rev_3",
                "revision_reason": "fix P2_U01 leak attempt 2",
                "works_records": _make_passing_stage3a_round(3, "rev_3"),
            },
        ]
        out = stage3a_gate_v5.evaluate_gate_s1_rounds(subs)
        self.assertEqual(out["decision"], "GATE_S1_PASS_READY_FOR_S2")
        self.assertEqual(out["accepted_round_id"], 3)
        self.assertEqual(out["rounds_executed"], 3)
        self.assertEqual(out["cumulative_api_calls"], 96)

    def test_R38_gate_s1_round_3_failure_halts_permanently(self) -> None:
        fail_ov = {"P2_U08__C11_I_LOW_D_ON": {"logical_fairness_pass": False}}
        subs = [
            {"round_id": 1, "revision": "rev_1", "works_records": _make_passing_stage3a_round(1, "rev_1", fail_ov)},
            {
                "round_id": 2,
                "revision": "rev_2",
                "revision_reason": "rev 2",
                "works_records": _make_passing_stage3a_round(2, "rev_2", fail_ov),
            },
            {
                "round_id": 3,
                "revision": "rev_3",
                "revision_reason": "rev 3",
                "works_records": _make_passing_stage3a_round(3, "rev_3", fail_ov),
            },
        ]
        out = stage3a_gate_v5.evaluate_gate_s1_rounds(subs)
        self.assertEqual(out["decision"], "GATE_S1_HALT_MAX_ROUNDS_EXCEEDED")
        self.assertIsNone(out["accepted_round_id"])
        self.assertEqual(out["cumulative_api_calls"], 96)

    def test_R39_gate_s1_round_4_and_97th_api_call_rejected_structurally(self) -> None:
        fail_ov = {"P2_U01__C00_I_HIGH_D_OFF": {"emotion_causal_leak": True}}
        subs = [
            {"round_id": 1, "revision": "rev_1", "works_records": _make_passing_stage3a_round(1, "rev_1", fail_ov)},
            {"round_id": 2, "revision": "rev_2", "revision_reason": "r2", "works_records": _make_passing_stage3a_round(2, "rev_2", fail_ov)},
            {"round_id": 3, "revision": "rev_3", "revision_reason": "r3", "works_records": _make_passing_stage3a_round(3, "rev_3", fail_ov)},
            {"round_id": 4, "revision": "rev_4", "revision_reason": "r4", "works_records": _make_passing_stage3a_round(4, "rev_4")},
        ]
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx_r4:
            stage3a_gate_v5.evaluate_gate_s1_rounds(subs)
        self.assertIn("STAGE3A_ROUND_CAP_EXCEEDED", str(ctx_r4.exception))

        # Direct 97th API call attempt on round 3 with 65 prior calls
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx_97:
            stage3a_gate_v5.evaluate_round_stage3a(
                round_id=3,
                revision="rev_3",
                works_records=_make_passing_stage3a_round(3, "rev_3"),
                api_calls_used_before=65,
            )
        self.assertIn("STAGE3A_API_CAP_EXCEEDED", str(ctx_97.exception))

    def test_R40_gate_s1_cross_round_cherry_picking_rejected(self) -> None:
        mixed = _make_passing_stage3a_round(2, "rev_2")
        mixed[0]["round_id"] = 1
        mixed[0]["revision"] = "rev_1"
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx:
            stage3a_gate_v5.evaluate_round_stage3a(round_id=2, revision="rev_2", works_records=mixed)
        self.assertIn("CROSS_ROUND_CHERRY_PICKING_FORBIDDEN", str(ctx.exception))

    def test_R41_metadata_tamper_gate_s2_manifest_and_n7_allow_vs_n6_halt_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)

            # 1) Derived metadata tamper (length_diagnostics altered without changing puzzle text) rejected
            meta_tampered = copy.deepcopy(bundle)
            meta_tampered["length_diagnostics"]["population_mean_Delta_L_I"] = 99.0
            ok_mt, _, errs_mt = stimulus_builder_v5.verify_locked_stimulus_bundle(
                meta_tampered, expected_prototypes_v3=self.v3_protos
            )
            self.assertFalse(ok_mt)
            self.assertTrue(any("STIMULUS_LOCK_METADATA_TAMPERED" in e for e in errs_mt), errs_mt)

            # 2) Gate S2 approval manifest verification PASS & tamper FAIL
            fact_idx = stimulus_builder_v5.load_approved_fact_index()
            s2_doc = {
                "schema_version": stimulus_builder_v5.GATE_S2_MANIFEST_SCHEMA_VERSION,
                "experiment_id": stimulus_builder_v5.EXPERIMENT_ID,
                "gate_s0_bundle_sha256": "0" * 64,
                "skeleton_sha256": bundle["skeleton_sha256"],
                "approved_fact_index_sha256": fact_idx["sha256"],
                "work_sha256_map": bundle["work_sha256_map"],
                "stimulus_bundle_sha256": bundle["bundle_sha256"],
                "accepted_revision": "rev_1",
                "stage3a_evidence_sha256": "1" * 64,
                "revision_history_sha256": "2" * 64,
                "gate_s2_decision": "GO_GATE_E",
                "approved_for_gate_e": True,
            }
            s2_path = root / "gate_s2_manifest.json"
            s2_bytes = (json.dumps(s2_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            s2_path.write_bytes(s2_bytes)
            s2_sha = hashlib.sha256(s2_bytes).hexdigest()
            ok_s2, _, errs_s2 = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path,
                expected_manifest_sha256=s2_sha,
                expected_stimulus_bundle_sha256=bundle["bundle_sha256"],
                expected_skeleton_sha256=bundle["skeleton_sha256"],
                expected_approved_fact_index_sha256=fact_idx["sha256"],
                expected_work_sha256_map=bundle["work_sha256_map"],
            )
            self.assertTrue(ok_s2, f"Gate S2 manifest verification failed: {errs_s2}")

            # 3) Gate E technical missingness boundary: 1 prototype failed -> N=7 allowed (confirmatory runs)
            def fail_1_proto_api(stage: str, model: str, payload: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                if stage == "stage2a" and ctx["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                    raise RuntimeError("technical error proto 1")
                return run_phase2_192_v5.mock_api_call(stage, model, payload, ctx)

            rep_n7 = run_phase2_192_v5.run_pipeline(
                mode="mock-run",
                stimulus_lock_path=stim_path,
                expected_stimulus_sha256=bundle["bundle_sha256"],
                gate_s2_manifest_path=s2_path,
                expected_gate_s2_manifest_sha256=s2_sha,
                out_dir=root / "n7_out",
                api_fn=fail_1_proto_api,
                bootstrap_n=50,
            )
            self.assertEqual(rep_n7["store_status"], "COMPLETE_WITH_MISSING")
            self.assertTrue(rep_n7["confirmatory_analysis_executed"])
            self.assertEqual(rep_n7["n_valid_primary_I"], 7)
            self.assertEqual(rep_n7["n_valid_primary_D"], 8)

            # 4) Gate E technical missingness boundary: 2 prototypes failed -> N=6 halts confirmatory analysis
            def fail_2_protos_api(stage: str, model: str, payload: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                if stage == "stage2a" and ctx["work_key"] in (
                    "P2_U01__C00_I_HIGH_D_OFF",
                    "P2_U02__C00_I_HIGH_D_OFF",
                ):
                    raise RuntimeError("technical error 2 protos")
                return run_phase2_192_v5.mock_api_call(stage, model, payload, ctx)

            rep_n6 = run_phase2_192_v5.run_pipeline(
                mode="mock-run",
                stimulus_lock_path=stim_path,
                expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=root / "n6_out",
                api_fn=fail_2_protos_api,
                bootstrap_n=50,
            )
            self.assertEqual(rep_n6["store_status"], "COMPLETE_WITH_MISSING")
            self.assertFalse(rep_n6["confirmatory_analysis_executed"])
            self.assertEqual(rep_n6["n_valid_primary_I"], 6)


if __name__ == "__main__":
    unittest.main()
