#!/usr/bin/env python3
"""Self-contained regression test suite for JCREATIVE_02 Phase 2c V5.0 Gate S0.

Uses synthetic skeleton fixtures ONLY (zero final 32 stimulus works created at Gate S0).
Zero AST assert statements; zero ResourceWarning under -Walways::ResourceWarning.
"""

from __future__ import annotations

import copy
import json
import os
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
    """Build a valid synthetic 8-prototype skeleton fixture meeting all WP-AB/AC/AD rules."""
    protos_out: list[dict[str, Any]] = []
    for idx, pid in enumerate(stimulus_builder_v5.EXPECTED_PROTOTYPES):
        v3p = v3_protos[pid]
        base0 = (
            f"合成検証用の共通骨格導入部{idx + 1}として、登場人物は所定の場所で規則的な行動をとった。"
            "周囲の人間はその状況を目撃していたが、不正や偶然ではなかった。"
        )
        base1 = (
            "その後、当事者は目的を達成してその場を離れた。"
            "関係者は状況の理由を整理しようとした。"
        )
        # Control exact lengths so total is ~200 chars and pair diffs <= 5
        info_low = "手掛かりは限定されており、細部の確認手順は語られていない。"
        info_high = "手掛かりとして重要な確認手順が明示的に観察されていた。" + ("〇" * max(0, i_high_extra))
        emo_off = "出来事は淡々とした事実として淡白に記録された。"
        emo_on = "出来事は穏やかな余韻を伴う表現で丁寧に記された。" + ("・" * max(0, d_on_extra))
        fixed_q = "なぜこのような行動をとったのだろうか。"

        mappings: list[dict[str, Any]] = []
        for cond in stimulus_builder_v5.CONDITIONS:
            is_high = "_I_HIGH_" in cond
            is_on = "_D_ON" in cond
            mappings.append(
                {
                    "clause_id": f"CL_{cond}_BASE0",
                    "source_fact_id": f"{pid}_COMMON_01",
                    "scope": "COMMON",
                    "condition": cond,
                    "exact_span": base0[:20],
                    "semantic_change": False,
                    "causal_hint_risk": False,
                    "reviewer_decision": "PASS",
                }
            )
            if is_high:
                mappings.append(
                    {
                        "clause_id": f"CL_{cond}_INFO_HIGH",
                        "source_fact_id": f"{pid}_HIGH_01",
                        "scope": "HIGH_ONLY",
                        "condition": cond,
                        "exact_span": info_high[:16],
                        "semantic_change": False,
                        "causal_hint_risk": False,
                        "reviewer_decision": "PASS",
                    }
                )
            mappings.append(
                {
                    "clause_id": f"CL_{cond}_EMO",
                    "source_fact_id": "STYLE_ONLY_TONE",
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
        # Re-sign a tampered C11 with +2 chars so Delta_L_ID becomes -2 != 0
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
        # info_high longer than info_low by 6 chars
        skel_i = _make_synthetic_skeleton(self.v3_protos)
        p0 = skel_i["prototypes"][0]
        p0["information_slots"]["HIGH"] = p0["information_slots"]["LOW"] + "あいうえおか"
        for m in p0["clause_to_approved_fact_mapping"]:
            if m["scope"] == "HIGH_ONLY":
                m["exact_span"] = p0["information_slots"]["HIGH"][:16]
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx_i:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel_i, expected_prototypes_v3=self.v3_protos)
        self.assertIn("MATCHED_I_PAIR_DIFF_EXCEEDED", str(ctx_i.exception))

        # emotion_on longer than emotion_off by 6 chars
        skel_d = _make_synthetic_skeleton(self.v3_protos)
        p1 = skel_d["prototypes"][1]
        p1["emotion_slots"]["ON"] = p1["emotion_slots"]["OFF"] + "かきくけこさ"
        for m in p1["clause_to_approved_fact_mapping"]:
            if m["scope"] == "STYLE_ONLY" and "_D_ON" in m["condition"]:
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
        self.assertEqual(summary["ast_assert_count"], 0)
        self.assertEqual(summary["crlf_file_count"], 0)
        self.assertEqual(summary["tex_pdf_count"], 0)
        self.assertEqual(summary["secret_or_abspath_hits"], 0)
        self.assertTrue(summary["gate_s0_final_stimuli_absent"])


if __name__ == "__main__":
    unittest.main()
