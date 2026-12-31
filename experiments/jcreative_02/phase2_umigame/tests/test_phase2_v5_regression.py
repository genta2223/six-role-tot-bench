#!/usr/bin/env python3
"""Self-contained 101-test regression suite for JCREATIVE_02 Phase 2c V5.4 Gate S0.

Uses synthetic skeleton fixtures ONLY (zero final 32 stimulus works created at Gate S0).
Zero AST assert statements; zero ResourceWarning under -Walways::ResourceWarning.
Covers:
  - V5_01..V5_17 (17 core V5.0 tests)
  - R-18..R-41 (24 V5.1 WP-AF..WP-AJ tests)
  - R-42..R-65 (24 V5.2 WP-AK..WP-AO tests)
  - R-66..R-85 (20 V5.3 WP-AP..WP-AT tests)
  - R-86..R-101 (16 V5.4 WP-AU..WP-AY tests)
Total: 101 tests.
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
import run_stage3a_96_v5  # noqa: E402
import stage3a_gate_v5  # noqa: E402
import stimulus_builder_v5  # noqa: E402
import verify_phase2_lock_v5_s0  # noqa: E402

TEST_INSTANCE_ID = "INST_1122334455667788"
TEST_BUNDLE_SHA = "a" * 64


def _load_v3_protos() -> dict[str, dict[str, Any]]:
    data = json.loads((BASE_DIR / "specs" / "prototypes_8_v3.json").read_text(encoding="utf-8"))
    return {p["prototype_id"]: p for p in data["prototypes"]}


def _make_localized_mapping_entry(
    puzzle: str,
    clause_id: str,
    source_fact_id: str,
    scope: str,
    cond: str,
    exact_span: str,
    slot_type: str,
) -> dict[str, Any]:
    """Compute exact sentence_id, span_start, span_end for a synthetic fixture mapping entry."""
    pos = puzzle.index(exact_span)
    end = pos + len(exact_span)
    sents = stimulus_builder_v5.split_sentences_with_offsets(puzzle)
    sent_id = -1
    for s in sents:
        if s["start"] <= pos and end <= s["end"]:
            sent_id = s["sentence_id"]
            break
    return {
        "clause_id": clause_id,
        "source_fact_id": source_fact_id,
        "scope": scope,
        "condition": cond,
        "exact_span": exact_span,
        "sentence_id": sent_id,
        "span_start": pos,
        "span_end": end,
        "slot_type": slot_type,
        "semantic_change": False,
        "causal_hint_risk": False,
        "reviewer_decision": "PASS",
    }


def _make_synthetic_skeleton(
    v3_protos: dict[str, dict[str, Any]],
    i_high_extra: int = 2,
    d_on_extra: int = 2,
) -> dict[str, Any]:
    """Build a valid synthetic 8-prototype skeleton fixture meeting all WP-AB/AC/AD/AG/AN rules."""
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
        order = ["base:0", "info", "base:1", "emotion", "question"]

        mappings: list[dict[str, Any]] = []
        for cond in stimulus_builder_v5.CONDITIONS:
            is_high = "_I_HIGH_" in cond
            is_on = "_D_ON" in cond
            info_txt = info_high if is_high else info_low
            emo_txt = emo_on if is_on else emo_off
            puzzle = base0 + info_txt + base1 + emo_txt + fixed_q

            mappings.extend(
                [
                    _make_localized_mapping_entry(
                        puzzle, f"CL_{cond}_BASE0A", f"{pid}::COMMON::01", "COMMON", cond, s0a[:-1], "BASE"
                    ),
                    _make_localized_mapping_entry(
                        puzzle, f"CL_{cond}_BASE0B", f"{pid}::COMMON::01", "COMMON", cond, s0b[:-1], "BASE"
                    ),
                    _make_localized_mapping_entry(
                        puzzle, f"CL_{cond}_BASE1A", f"{pid}::COMMON::02", "COMMON", cond, s1a[:-1], "BASE"
                    ),
                    _make_localized_mapping_entry(
                        puzzle, f"CL_{cond}_BASE1B", f"{pid}::COMMON::02", "COMMON", cond, s1b[:-1], "BASE"
                    ),
                ]
            )
            if is_high:
                mappings.append(
                    _make_localized_mapping_entry(
                        puzzle,
                        f"CL_{cond}_INFO_HIGH",
                        f"{pid}::HIGH_ONLY::01",
                        "HIGH_ONLY",
                        cond,
                        info_high[:16],
                        "I_SLOT",
                    )
                )
            else:
                mappings.append(
                    _make_localized_mapping_entry(
                        puzzle,
                        f"CL_{cond}_INFO_LOW",
                        "STYLE_ONLY::PHRASING",
                        "STYLE_ONLY",
                        cond,
                        info_low[:16],
                        "I_SLOT",
                    )
                )
            mappings.append(
                _make_localized_mapping_entry(
                    puzzle,
                    f"CL_{cond}_EMO",
                    "STYLE_ONLY::TONE",
                    "STYLE_ONLY",
                    cond,
                    emo_txt[:12],
                    "D_SLOT",
                )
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
                "assembly_order": order,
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
    stimulus_bundle_sha256: str = TEST_BUNDLE_SHA,
    work_sha256_map: dict[str, str] | None = None,
    experiment_id: str = stage3a_gate_v5.STAGE3A_DEV_EXPERIMENT_ID,
    instance_id: str = TEST_INSTANCE_ID,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    idx = 0
    for pid in stage3a_gate_v5.EXPECTED_PROTOTYPES:
        for cond in stage3a_gate_v5.CONDITIONS:
            idx += 1
            wk = f"{pid}__{cond}"
            aid = f"ANON_{round_id:02X}{idx:010X}"
            rec = _make_passing_stage3a_record(cond, aid)
            if overrides and wk in overrides:
                rec.update(overrides[wk])
            wsha = (
                work_sha256_map[wk]
                if work_sha256_map is not None
                else hashlib.sha256(f"{stimulus_bundle_sha256}:{wk}".encode("utf-8")).hexdigest()
            )
            items.append(
                {
                    "experiment_id": experiment_id,
                    "experiment_instance_id": instance_id,
                    "round_id": round_id,
                    "revision": revision,
                    "slot_id": f"stage3a::r{round_id}::{wk}",
                    "work_key": wk,
                    "stimulus_bundle_sha256": stimulus_bundle_sha256,
                    "work_sha256": wsha,
                    "expected_anonymous_id": aid,
                    "slot_status": "COMPLETED",
                    "stage3a_record": rec,
                }
            )
    return items


def _build_real_gate_s2_package(
    root: pathlib.Path,
    stim_path: pathlib.Path,
    bundle: dict[str, Any],
) -> tuple[pathlib.Path, str, pathlib.Path, pathlib.Path]:
    """Run Stage 3A dev runner round 1 (dry-run) to generate real evidence + Gate S2 manifest."""
    s3a_dir = root / "stage3a_dev"
    s3a_res = run_stage3a_96_v5.run_stage3a_round(
        mode="dry-run",
        round_id=1,
        revision="rev_1",
        stimulus_lock_path=stim_path,
        expected_stimulus_sha256=bundle["bundle_sha256"],
        out_dir=s3a_dir,
    )
    ev_path = pathlib.Path(s3a_res["stage3a_evidence_path"])
    hist_path = pathlib.Path(s3a_res["revision_history_path"])
    fact_idx = stimulus_builder_v5.load_approved_fact_index()
    s2_doc = {
        "schema_version": stimulus_builder_v5.GATE_S2_MANIFEST_SCHEMA_VERSION,
        "experiment_id": stimulus_builder_v5.EXPERIMENT_ID,
        "gate_s0_bundle_sha256": "0" * 64,
        "skeleton_sha256": bundle["skeleton_sha256"],
        "approved_fact_index_sha256": fact_idx["sha256"],
        "work_sha256_map": bundle["work_sha256_map"],
        "stimulus_bundle_sha256": bundle["bundle_sha256"],
        "accepted_round_id": 1,
        "accepted_revision": "rev_1",
        "stage3a_evidence_sha256": s3a_res["stage3a_evidence_sha256"],
        "revision_history_sha256": s3a_res["revision_history_sha256"],
        "gate_s2_decision": "GO_GATE_E",
        "approved_for_gate_e": True,
    }
    s2_path = root / "gate_s2_manifest.json"
    s2_bytes = (json.dumps(s2_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    s2_path.write_bytes(s2_bytes)
    s2_sha = hashlib.sha256(s2_bytes).hexdigest()
    return s2_path, s2_sha, ev_path, hist_path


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
        skel_i = _make_synthetic_skeleton(self.v3_protos, i_high_extra=8)
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx_i:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel_i, expected_prototypes_v3=self.v3_protos)
        self.assertIn("MATCHED_I_PAIR_DIFF_EXCEEDED", str(ctx_i.exception))

        skel_d = _make_synthetic_skeleton(self.v3_protos, d_on_extra=8)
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
        self.assertEqual(summary["immutable_v5_1_assets_verified"], 2)
        self.assertEqual(summary["immutable_13_assets_verified"], 13)
        self.assertEqual(summary["approved_fact_index_facts_count"], 36)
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
        for m in skel["prototypes"][0]["clause_to_approved_fact_mapping"]:
            if m["scope"] == "HIGH_ONLY":
                m["source_fact_id"] = "P2_U01::COMMON::01"
                break
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("SOURCE_FACT_SCOPE_MISMATCH", str(ctx.exception))

    def test_R21_missing_high_only_fact_mapping_in_high_condition_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        for m in skel["prototypes"][0]["clause_to_approved_fact_mapping"]:
            if m["condition"] == "C00_I_HIGH_D_OFF" and m["scope"] == "HIGH_ONLY":
                m["scope"] = "STYLE_ONLY"
                m["source_fact_id"] = "STYLE_ONLY::PHRASING"
                break
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("MISSING_HIGH_ONLY_FACT_MAPPING", str(ctx.exception))

    def test_R22_formal_one_char_exact_span_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        m0 = skel["prototypes"][0]["clause_to_approved_fact_mapping"][0]
        m0["exact_span"] = "合"
        m0["span_end"] = m0["span_start"] + 1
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

    def test_R26_stage3a_core_truth_preserved_false_fails(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec["core_truth_preserved"] = False
        res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec, rec["anonymous_id"])
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("FAILED:core_truth_preserved", res["reasons"])

    def test_R27_stage3a_required_clues_all_present_false_fails(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec["required_clues_all_present"] = False
        res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec, rec["anonymous_id"])
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("FAILED:required_clues_all_present", res["reasons"])

    def test_R28_stage3a_question_target_preserved_false_fails(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec["question_target_preserved"] = False
        res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec, rec["anonymous_id"])
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("FAILED:question_target_preserved", res["reasons"])

    def test_R29_stage3a_logical_fairness_pass_false_fails(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec["logical_fairness_pass"] = False
        rec["fairness_issue_note"] = "missing necessary clue"
        res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec, rec["anonymous_id"])
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("FAILED:logical_fairness_pass", res["reasons"])

    def test_R30_stage3a_unauthorized_time_or_domain_hint_fails(self) -> None:
        rec_t = _make_passing_stage3a_record("C01_I_HIGH_D_ON")
        rec_t["unauthorized_time_hint"] = True
        res_t = stage3a_gate_v5.evaluate_work_stage3a("C01_I_HIGH_D_ON", rec_t, rec_t["anonymous_id"])
        self.assertEqual(res_t["status"], "FAIL")
        self.assertIn("FAILED:unauthorized_time_hint", res_t["reasons"])

        rec_d = _make_passing_stage3a_record("C10_I_LOW_D_OFF")
        rec_d["unauthorized_domain_hint"] = True
        res_d = stage3a_gate_v5.evaluate_work_stage3a("C10_I_LOW_D_OFF", rec_d, rec_d["anonymous_id"])
        self.assertEqual(res_d["status"], "FAIL")
        self.assertIn("FAILED:unauthorized_domain_hint", res_d["reasons"])

    def test_R31_stage3a_high_and_low_contradictory_responses_fail(self) -> None:
        rec_hi = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec_hi["high_info_elements_present_count"] = 1
        rec_hi["low_info_omissions_all_absent"] = True
        res_hi = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec_hi, rec_hi["anonymous_id"])
        self.assertEqual(res_hi["status"], "FAIL")
        self.assertIn("FAILED:INCONSISTENT_INFO_MANIPULATION_FIELDS", res_hi["reasons"])

        rec_lo = _make_passing_stage3a_record("C11_I_LOW_D_ON")
        rec_lo["high_info_elements_present_count"] = 1
        rec_lo["low_info_omissions_all_absent"] = True
        res_lo = stage3a_gate_v5.evaluate_work_stage3a("C11_I_LOW_D_ON", rec_lo, rec_lo["anonymous_id"])
        self.assertEqual(res_lo["status"], "FAIL")
        self.assertIn("FAILED:LOW_HIGH_INFO_PRESENT:1", res_lo["reasons"])
        self.assertIn("FAILED:INCONSISTENT_INFO_MANIPULATION_FIELDS", res_lo["reasons"])

    def test_R32_stage3a_det_and_evidence_mismatch_is_invalid(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec["new_factual_details_count"] = 1
        rec["new_factual_details_evidence"] = []
        res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec, rec["anonymous_id"])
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
            res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec, rec["anonymous_id"])
            self.assertEqual(res["status"], "INVALID", f"Expected INVALID for {field}={bad_val!r}")

        rec_missing = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        del rec_missing["core_truth_preserved"]
        res_m = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec_missing, rec_missing["anonymous_id"])
        self.assertEqual(res_m["status"], "INVALID")

    def test_R34_stage3a_prototype_delta_i_zero_or_reversed_fails_round(self) -> None:
        zero_ov = {
            f"P2_U01__{c}": {"puzzle_info_disclosure_score_1to5": 3}
            for c in stage3a_gate_v5.CONDITIONS
        }
        rep_zero = stage3a_gate_v5.evaluate_round_stage3a(
            round_id=1, revision="rev_1", works_records=_make_passing_stage3a_round(1, "rev_1", zero_ov)
        )
        self.assertFalse(rep_zero["round_passed"])
        self.assertTrue(any("P2_U01:PROTOTYPE_DELTA_I_NONPOSITIVE" in f for f in rep_zero["prototype_failures"]))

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
        fail_ov = {"P2_U01__C00_I_HIGH_D_OFF": {"emotion_causal_leak": True, "emotion_leak_note": "leak"}}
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
        fail_ov = {"P2_U08__C11_I_LOW_D_ON": {"logical_fairness_pass": False, "fairness_issue_note": "unfair"}}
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
        fail_ov = {"P2_U01__C00_I_HIGH_D_OFF": {"emotion_causal_leak": True, "emotion_leak_note": "leak"}}
        subs = [
            {"round_id": 1, "revision": "rev_1", "works_records": _make_passing_stage3a_round(1, "rev_1", fail_ov)},
            {"round_id": 2, "revision": "rev_2", "revision_reason": "r2", "works_records": _make_passing_stage3a_round(2, "rev_2", fail_ov)},
            {"round_id": 3, "revision": "rev_3", "revision_reason": "r3", "works_records": _make_passing_stage3a_round(3, "rev_3", fail_ov)},
            {"round_id": 4, "revision": "rev_4", "revision_reason": "r4", "works_records": _make_passing_stage3a_round(4, "rev_4")},
        ]
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx_r4:
            stage3a_gate_v5.evaluate_gate_s1_rounds(subs)
        self.assertIn("STAGE3A_ROUND_CAP_EXCEEDED", str(ctx_r4.exception))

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

            meta_tampered = copy.deepcopy(bundle)
            meta_tampered["length_diagnostics"]["population_mean_Delta_L_I"] = 99.0
            ok_mt, _, errs_mt = stimulus_builder_v5.verify_locked_stimulus_bundle(
                meta_tampered, expected_prototypes_v3=self.v3_protos
            )
            self.assertFalse(ok_mt)
            self.assertTrue(any("STIMULUS_LOCK_METADATA_TAMPERED" in e for e in errs_mt), errs_mt)

            s2_path, s2_sha, ev_path, hist_path = _build_real_gate_s2_package(root, stim_path, bundle)
            fact_idx = stimulus_builder_v5.load_approved_fact_index()
            ok_s2, _, errs_s2 = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path,
                expected_manifest_sha256=s2_sha,
                expected_stimulus_bundle_sha256=bundle["bundle_sha256"],
                expected_skeleton_sha256=bundle["skeleton_sha256"],
                expected_approved_fact_index_sha256=fact_idx["sha256"],
                expected_work_sha256_map=bundle["work_sha256_map"],
                stage3a_evidence_path=ev_path,
                revision_history_path=hist_path,
                require_live_production_evidence=False,
            )
            self.assertTrue(ok_s2, f"Gate S2 manifest verification failed: {errs_s2}")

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
                stage3a_evidence_path=ev_path,
                revision_history_path=hist_path,
                out_dir=root / "n7_out",
                api_fn=fail_1_proto_api,
                bootstrap_n=50,
            )
            self.assertEqual(rep_n7["store_status"], "COMPLETE_WITH_MISSING")
            self.assertTrue(rep_n7["confirmatory_analysis_executed"])
            self.assertEqual(rep_n7["n_valid_primary_I"], 7)
            self.assertEqual(rep_n7["n_valid_primary_D"], 8)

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


class TestPhase2V52AuditRemediation(unittest.TestCase):
    """WP-AK..WP-AO regression tests R-42..R-65 (24 tests)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.v3_protos = _load_v3_protos()

    # --- WP-AK: Stage 3A Round Provenance (R-42..R-47) ---

    def test_R42_missing_round_id_in_wrapper_rejected(self) -> None:
        items = _make_passing_stage3a_round(1, "rev_1")
        del items[0]["round_id"]
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx:
            stage3a_gate_v5.evaluate_round_stage3a(1, "rev_1", items)
        self.assertIn("PROVENANCE_FIELD_MISSING", str(ctx.exception))

    def test_R43_missing_revision_in_wrapper_rejected(self) -> None:
        items = _make_passing_stage3a_round(1, "rev_1")
        del items[0]["revision"]
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx:
            stage3a_gate_v5.evaluate_round_stage3a(1, "rev_1", items)
        self.assertIn("PROVENANCE_FIELD_MISSING", str(ctx.exception))

    def test_R44_transplanted_old_round_with_stripped_provenance_rejected(self) -> None:
        items = _make_passing_stage3a_round(2, "rev_2")
        for f in ("experiment_id", "experiment_instance_id", "stimulus_bundle_sha256", "work_sha256"):
            items[0].pop(f, None)
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx:
            stage3a_gate_v5.evaluate_round_stage3a(2, "rev_2", items)
        self.assertIn("PROVENANCE_FIELD_MISSING", str(ctx.exception))

    def test_R45_invalid_round_id_types_bool_str_none_rejected(self) -> None:
        for bad_rid in (True, "1", None):
            items = _make_passing_stage3a_round(1, "rev_1")
            items[0]["round_id"] = bad_rid
            with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx:
                stage3a_gate_v5.evaluate_round_stage3a(1, "rev_1", items)
            self.assertIn("PROVENANCE_INVALID_ROUND_ID", str(ctx.exception))

    def test_R46_relabeled_old_round_rejected_by_stimulus_bundle_sha256_binding(self) -> None:
        old_sha = "b" * 64
        new_sha = "c" * 64
        items = _make_passing_stage3a_round(2, "rev_2", stimulus_bundle_sha256=new_sha)
        # Transplant 1 work from old round with relabeled round_id/revision but old stimulus_bundle_sha256
        items[0]["stimulus_bundle_sha256"] = old_sha
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx:
            stage3a_gate_v5.evaluate_round_stage3a(
                2, "rev_2", items, expected_stimulus_bundle_sha256=new_sha
            )
        self.assertIn("PROVENANCE_STIMULUS_BUNDLE_SHA256_MISMATCH", str(ctx.exception))

    def test_R47_mismatched_work_sha256_rejected(self) -> None:
        items = _make_passing_stage3a_round(1, "rev_1")
        wmap = {it["work_key"]: it["work_sha256"] for it in items}
        items[0]["work_sha256"] = "d" * 64
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx:
            stage3a_gate_v5.evaluate_round_stage3a(
                1, "rev_1", items, expected_work_sha256_map=wmap
            )
        self.assertIn("WORK_SHA256_MISMATCH", str(ctx.exception))

    # --- WP-AL: Terminal Status, Anon ID, Auxiliary Notes (R-48..R-54) ---

    def test_R48_slot_status_missing_or_none_is_invalid(self) -> None:
        items_m = _make_passing_stage3a_round(1, "rev_1")
        del items_m[0]["slot_status"]
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx:
            stage3a_gate_v5.evaluate_round_stage3a(1, "rev_1", items_m)
        self.assertIn("PROVENANCE_FIELD_MISSING", str(ctx.exception))

        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        res_none = stage3a_gate_v5.evaluate_work_stage3a(
            "C00_I_HIGH_D_OFF", rec, rec["anonymous_id"], slot_status=None
        )
        self.assertEqual(res_none["status"], "INVALID")

    def test_R49_slot_status_failed_skipped_error_is_invalid(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        for st in ("FAILED", "SKIPPED", "ERROR", "UNKNOWN", "INVALID"):
            res = stage3a_gate_v5.evaluate_work_stage3a(
                "C00_I_HIGH_D_OFF", rec, rec["anonymous_id"], slot_status=st
            )
            self.assertEqual(res["status"], "INVALID", f"slot_status={st} must be INVALID")

    def test_R50_unknown_slot_status_string_is_invalid(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        res = stage3a_gate_v5.evaluate_work_stage3a(
            "C00_I_HIGH_D_OFF", rec, rec["anonymous_id"], slot_status="OK_UNREGISTERED"
        )
        self.assertEqual(res["status"], "INVALID")

    def test_R51_expected_anonymous_id_missing_or_none_is_invalid(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec, None)
        self.assertEqual(res["status"], "INVALID")
        self.assertTrue(any("expected_anonymous_id" in r for r in res["reasons"]))

    def test_R52_response_anonymous_id_missing_or_mismatched_is_invalid(self) -> None:
        rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF", "ANON_000000000001")
        res_mis = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec, "ANON_000000000002")
        self.assertEqual(res_mis["status"], "INVALID")

        del rec["anonymous_id"]
        res_del = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec, "ANON_000000000001")
        self.assertEqual(res_del["status"], "INVALID")

    def test_R53_duplicate_anonymous_id_within_round_rejected(self) -> None:
        items = _make_passing_stage3a_round(1, "rev_1")
        dup_aid = items[0]["expected_anonymous_id"]
        items[1]["expected_anonymous_id"] = dup_aid
        items[1]["stage3a_record"]["anonymous_id"] = dup_aid
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx:
            stage3a_gate_v5.evaluate_round_stage3a(1, "rev_1", items)
        self.assertIn("DUPLICATE_ANONYMOUS_ID_IN_ROUND", str(ctx.exception))

    def test_R54_auxiliary_note_fields_missing_wrong_type_or_empty_when_required_is_invalid(self) -> None:
        for bad_val in (None, 123, False):
            rec = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
            rec["emotion_leak_note"] = bad_val
            res = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec, rec["anonymous_id"])
            self.assertEqual(res["status"], "INVALID")

        rec_miss = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        del rec_miss["fairness_issue_note"]
        res_m = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec_miss, rec_miss["anonymous_id"])
        self.assertEqual(res_m["status"], "INVALID")

        rec_leak = _make_passing_stage3a_record("C00_I_HIGH_D_OFF")
        rec_leak["emotion_causal_leak"] = True
        rec_leak["emotion_leak_note"] = "   "
        res_l = stage3a_gate_v5.evaluate_work_stage3a("C00_I_HIGH_D_OFF", rec_leak, rec_leak["anonymous_id"])
        self.assertEqual(res_l["status"], "INVALID")
        self.assertIn("INVALID:empty_emotion_leak_note_when_leak_true", res_l["reasons"])

    # --- WP-AN: Localized Proposition Mapping (R-55..R-57) ---

    def test_R55_full_puzzle_exact_span_crossing_sentences_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        p0 = skel["prototypes"][0]
        full_puzzle = (
            p0["base_segments"][0]
            + p0["information_slots"]["HIGH"]
            + p0["base_segments"][1]
            + p0["emotion_slots"]["OFF"]
            + p0["fixed_question"]
        )
        m0 = p0["clause_to_approved_fact_mapping"][0]
        m0["exact_span"] = full_puzzle
        m0["span_start"] = 0
        m0["span_end"] = len(full_puzzle)
        m0["sentence_id"] = 0
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("SPAN_EXCEEDS_SINGLE_SENTENCE", str(ctx.exception))

    def test_R56_invalid_sentence_id_or_span_range_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        skel["prototypes"][0]["clause_to_approved_fact_mapping"][0]["sentence_id"] = 99
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("INVALID_SENTENCE_ID", str(ctx.exception))

        skel2 = _make_synthetic_skeleton(self.v3_protos)
        skel2["prototypes"][0]["clause_to_approved_fact_mapping"][0]["span_start"] = 5
        skel2["prototypes"][0]["clause_to_approved_fact_mapping"][0]["span_end"] = 2
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx2:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel2, expected_prototypes_v3=self.v3_protos)
        self.assertIn("INVALID_SPAN_RANGE", str(ctx2.exception))

    def test_R57_high_only_outside_i_slot_or_wrong_slot_type_rejected(self) -> None:
        skel = _make_synthetic_skeleton(self.v3_protos)
        p0 = skel["prototypes"][0]
        for m in p0["clause_to_approved_fact_mapping"]:
            if m["scope"] == "HIGH_ONLY":
                m["slot_type"] = "BASE"
                break
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
        self.assertIn("HIGH_ONLY_SLOT_TYPE_MISMATCH", str(ctx.exception))

        skel2 = _make_synthetic_skeleton(self.v3_protos)
        p0b = skel2["prototypes"][0]
        # Point HIGH_ONLY span to BASE0A text (outside I_SLOT range) while keeping slot_type == I_SLOT
        base_m = p0b["clause_to_approved_fact_mapping"][0]
        for m in p0b["clause_to_approved_fact_mapping"]:
            if m["condition"] == "C00_I_HIGH_D_OFF" and m["scope"] == "HIGH_ONLY":
                m["exact_span"] = base_m["exact_span"]
                m["sentence_id"] = base_m["sentence_id"]
                m["span_start"] = base_m["span_start"]
                m["span_end"] = base_m["span_end"]
                break
        with self.assertRaises(stimulus_builder_v5.StimulusValidationError) as ctx2:
            stimulus_builder_v5.build_locked_stimulus_bundle(skel2, expected_prototypes_v3=self.v3_protos)
        self.assertIn("HIGH_ONLY_OUTSIDE_I_SLOT_RANGE", str(ctx2.exception))

    # --- WP-AM: Dedicated 96-slot Stage 3A Dev Runner (R-58..R-63) ---

    def test_R58_stage3a_dev_runner_partial_resume_to_32_zero_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "dev32"
            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run",
                    round_id=1,
                    revision="rev_1",
                    stimulus_lock_path=stim_path,
                    expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir,
                    max_api_calls=16,
                )
            res = run_stage3a_96_v5.run_stage3a_round(
                mode="dry-run",
                round_id=1,
                revision="rev_1",
                stimulus_lock_path=stim_path,
                expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir,
                resume=True,
                max_api_calls=96,
            )
            self.assertEqual(res["decision"], "GATE_S1_PASS_READY_FOR_S2")
            self.assertEqual(res["api_calls_made_this_run"], 16)
            self.assertEqual(res["total_attempted_slots"], 32)

    def test_R59_stage3a_95_slot_independent_os_subprocess_contention_caps_at_96(self) -> None:
        with tempfile.TemporaryDirectory() as td_a, tempfile.TemporaryDirectory() as td_b, tempfile.TemporaryDirectory() as td_ext:
            dir_a = pathlib.Path(td_a)
            dir_b = pathlib.Path(td_b)
            ext_root = pathlib.Path(td_ext)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(ext_root, self.v3_protos)
            ext_budget = ext_root / "shared_stage3a_96_budget.jsonl"

            def fail_r1_r2_pass_r3(stage: str, model: str, payload: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                resp = run_stage3a_96_v5.mock_stage3a_api_call(model, payload, ctx)
                if ctx["round_id"] in (1, 2) and ctx["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                    resp["parsed"]["emotion_causal_leak"] = True
                    resp["parsed"]["emotion_leak_note"] = "fail r1/r2"
                    resp["raw_text"] = json.dumps(resp["parsed"], ensure_ascii=False)
                return resp

            r1 = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, out_dir=dir_a, api_fn=fail_r1_r2_pass_r3,
                budget_checkpoint_path=ext_budget,
            )
            self.assertEqual(r1["decision"], "GATE_S1_REVISION_REQUIRED")
            r2 = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=2, revision="rev_2", revision_reason="fix 1",
                stimulus_lock_path=stim_path, out_dir=dir_a, resume=True, api_fn=fail_r1_r2_pass_r3,
                budget_checkpoint_path=ext_budget,
            )
            self.assertEqual(r2["decision"], "GATE_S1_REVISION_REQUIRED")

            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=3, revision="rev_3", revision_reason="fix 2",
                    stimulus_lock_path=stim_path, out_dir=dir_a, resume=True, max_api_calls=95,
                    api_fn=fail_r1_r2_pass_r3, budget_checkpoint_path=ext_budget,
                )
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(ext_budget)), 95)
            shutil.copytree(dir_a / "stage3a_mock_run", dir_b / "stage3a_mock_run")

            holder_code = (
                "import os, sys, pathlib; "
                f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
                "import run_stage3a_96_v5 as r; "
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
                    with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                        run_stage3a_96_v5.run_stage3a_round(
                            mode="mock-run", round_id=3, revision="rev_3", revision_reason="fix 2",
                            stimulus_lock_path=stim_path, out_dir=dir_b, resume=True, max_api_calls=96,
                            api_fn=fail_r1_r2_pass_r3, budget_checkpoint_path=ext_budget,
                        )
                    self.assertIn("CONCURRENT_BUDGET_CHECKPOINT_LOCKED", str(ctx.exception))
                finally:
                    proc.communicate("\n", timeout=10)

            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(ext_budget)), 95)
            r3 = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=3, revision="rev_3", revision_reason="fix 2",
                stimulus_lock_path=stim_path, out_dir=dir_a, resume=True, max_api_calls=96,
                api_fn=fail_r1_r2_pass_r3, budget_checkpoint_path=ext_budget,
            )
            self.assertEqual(r3["decision"], "GATE_S1_PASS_READY_FOR_S2")
            self.assertEqual(r3["api_calls_made_this_run"], 1)
            self.assertEqual(r3["total_attempted_slots"], 96)
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(ext_budget)), 96)

    def test_R60_stage3a_97th_slot_and_round4_refused_before_reservation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, _, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            budget_p = root / "b97.jsonl"
            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, out_dir=root / "o1",
                    max_api_calls=97, budget_checkpoint_path=budget_p,
                )
            self.assertFalse(budget_p.exists())
            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=4, revision="rev_4", revision_reason="too many",
                    stimulus_lock_path=stim_path, out_dir=root / "o2",
                    budget_checkpoint_path=budget_p,
                )
            self.assertFalse(budget_p.exists())

    def test_R61_stage3a_unknown_and_invalid_counted_and_not_retried_on_resume(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, _, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "unk_inv"

            def flaky_s3a(stage: str, model: str, payload: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                if ctx["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                    raise RuntimeError("transport failure")
                if ctx["work_key"] == "P2_U01__C01_I_HIGH_D_ON":
                    return {"raw_text": "{bad json", "parsed": None, "parse_error": "bad json", "finish_reason": "STOP"}
                return run_stage3a_96_v5.mock_stage3a_api_call(model, payload, ctx)

            r1 = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, out_dir=out_dir, api_fn=flaky_s3a,
            )
            self.assertEqual(r1["decision"], "GATE_S1_REVISION_REQUIRED")
            self.assertEqual(r1["total_attempted_slots"], 32)
            self.assertEqual(r1["works_invalid_count"], 2)

            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=flaky_s3a,
                )
            self.assertIn("ROUND_ALREADY_TERMINAL", str(ctx.exception))

    def test_R62_stage3a_post_pass_separate_invocation_extra_round_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, _, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "post_pass"
            r1 = run_stage3a_96_v5.run_stage3a_round(
                mode="dry-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, out_dir=out_dir,
            )
            self.assertEqual(r1["decision"], "GATE_S1_PASS_READY_FOR_S2")
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=2, revision="rev_2", revision_reason="extra",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True,
                )
            self.assertIn("POST_PASS_ADDITIONAL_ROUND_FORBIDDEN", str(ctx.exception))

    def test_R63_stage3a_halted_series_history_omission_restart_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, _, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "halted_series"
            ext_budget = root / "halted_budget.jsonl"

            def always_fail(stage: str, model: str, payload: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                resp = run_stage3a_96_v5.mock_stage3a_api_call(model, payload, ctx)
                if ctx["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                    resp["parsed"]["emotion_causal_leak"] = True
                    resp["parsed"]["emotion_leak_note"] = "still leaking"
                    resp["raw_text"] = json.dumps(resp["parsed"], ensure_ascii=False)
                return resp

            run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, out_dir=out_dir, api_fn=always_fail, budget_checkpoint_path=ext_budget,
            )
            run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=2, revision="rev_2", revision_reason="r2",
                stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=always_fail, budget_checkpoint_path=ext_budget,
            )
            r3 = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=3, revision="rev_3", revision_reason="r3",
                stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=always_fail, budget_checkpoint_path=ext_budget,
            )
            self.assertEqual(r3["decision"], "GATE_S1_HALT_MAX_ROUNDS_EXCEEDED")

            # Attempt restart omitting history (resume=False) on same out_dir
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx_s:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=False, api_fn=always_fail,
                )
            self.assertIn("HALTED_SERIES_RESTART_FORBIDDEN", str(ctx_s.exception))

            # Attempt restart on a new out_dir reusing the halted external budget file
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx_b:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, out_dir=root / "new_dir", resume=False,
                    api_fn=always_fail, budget_checkpoint_path=ext_budget,
                )
            self.assertIn("EXISTING_BUDGET_CHECKPOINT_PROTECTED", str(ctx_b.exception))

    # --- WP-AO: Gate S2 Evidence Binding & Prod Skeleton Enforcement (R-64..R-65) ---

    def test_R64_gate_s2_rejects_none_revision_cross_series_synthetic_and_7of8_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_real_gate_s2_package(root, stim_path, bundle)
            s2_base = json.loads(s2_path.read_text(encoding="utf-8"))

            # (a) accepted_revision = None
            s2_none = copy.deepcopy(s2_base)
            s2_none["accepted_revision"] = None
            p_none = root / "s2_none.json"
            p_none.write_bytes((json.dumps(s2_none, indent=2) + "\n").encode("utf-8"))
            ok1, _, errs1 = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                p_none, stage3a_evidence_path=ev_path, revision_history_path=hist_path
            )
            self.assertFalse(ok1)
            self.assertTrue(any("GATE_S2_INVALID_ACCEPTED_REVISION" in e for e in errs1), errs1)

            # (b) is_synthetic_fixture = True
            s2_syn = copy.deepcopy(s2_base)
            s2_syn["is_synthetic_fixture"] = True
            p_syn = root / "s2_syn.json"
            p_syn.write_bytes((json.dumps(s2_syn, indent=2) + "\n").encode("utf-8"))
            ok2, _, errs2 = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                p_syn, stage3a_evidence_path=ev_path, revision_history_path=hist_path
            )
            self.assertFalse(ok2)
            self.assertTrue(any("GATE_S2_SYNTHETIC_FIXTURE_FORBIDDEN_IN_APPROVAL" in e for e in errs2), errs2)

            # (c) cross-series evidence transplant (different experiment_instance_id in history)
            hist_other = json.loads(hist_path.read_text(encoding="utf-8"))
            hist_other["experiment_instance_id"] = "INST_FFFFFFFFFFFFFFFF"
            p_hist_other = root / "hist_other.json"
            hbytes = (json.dumps(hist_other, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            p_hist_other.write_bytes(hbytes)
            s2_cross = copy.deepcopy(s2_base)
            s2_cross["revision_history_sha256"] = hashlib.sha256(hbytes).hexdigest()
            p_cross = root / "s2_cross.json"
            p_cross.write_bytes((json.dumps(s2_cross, indent=2) + "\n").encode("utf-8"))
            ok3, _, errs3 = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                p_cross, stage3a_evidence_path=ev_path, revision_history_path=p_hist_other
            )
            self.assertFalse(ok3)
            self.assertTrue(any("GATE_S2_CROSS_SERIES_EVIDENCE_TRANSPLANT_DETECTED" in e for e in errs3), errs3)

            # (d) 7/8 prototype evidence (1 work failed) rejected even if manifest claims GO_GATE_E
            ev_7of8 = json.loads(ev_path.read_text(encoding="utf-8"))
            ev_7of8["works_records"][0]["stage3a_record"]["emotion_causal_leak"] = True
            ev_7of8["works_records"][0]["stage3a_record"]["emotion_leak_note"] = "failed 1 proto"
            new_raw = json.dumps(ev_7of8["works_records"][0]["stage3a_record"], ensure_ascii=False)
            ev_7of8["works_records"][0]["raw_response"] = new_raw
            ev_7of8["works_records"][0]["raw_response_sha256"] = hashlib.sha256(new_raw.encode("utf-8")).hexdigest()
            ev_7of8["works_records"][0]["parsed_response_sha256"] = stage3a_gate_v5.sha256_canonical_json(
                ev_7of8["works_records"][0]["stage3a_record"]
            )
            p_ev7 = root / "ev_7of8.json"
            ev7_bytes = (json.dumps(ev_7of8, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            p_ev7.write_bytes(ev7_bytes)
            s2_7 = copy.deepcopy(s2_base)
            s2_7["stage3a_evidence_sha256"] = hashlib.sha256(ev7_bytes).hexdigest()
            p_s2_7 = root / "s2_7of8.json"
            p_s2_7.write_bytes((json.dumps(s2_7, indent=2) + "\n").encode("utf-8"))
            ok4, _, errs4 = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                p_s2_7,
                stage3a_evidence_path=p_ev7,
                revision_history_path=hist_path,
                require_live_production_evidence=False,
            )
            self.assertFalse(ok4)
            self.assertTrue(any("GATE_S2_EVIDENCE_NOT_8_OF_8_PASS" in e for e in errs4), errs4)

    def test_R65_fabricated_evidence_hash_and_prod_run_without_skeleton_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_real_gate_s2_package(root, stim_path, bundle)

            # (a) Fabricated evidence SHA-256 rejected
            s2_fab = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_fab["stage3a_evidence_sha256"] = "f" * 64
            p_fab = root / "s2_fab.json"
            p_fab.write_bytes((json.dumps(s2_fab, indent=2) + "\n").encode("utf-8"))
            ok_fab, _, errs_fab = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                p_fab, stage3a_evidence_path=ev_path, revision_history_path=hist_path
            )
            self.assertFalse(ok_fab)
            self.assertTrue(any("GATE_S2_EVIDENCE_SHA256_MISMATCH" in e for e in errs_fab), errs_fab)

            # (b) Production run mode without --skeleton-path rejected before lock/budget/send
            if verify_phase2_lock_v5_s0.MANIFEST_PATH.is_file():
                stored = json.loads(verify_phase2_lock_v5_s0.MANIFEST_PATH.read_text(encoding="utf-8"))
                bsha = stored["bundle_sha256"]
                with self.assertRaises(run_phase2_192_v5.RunnerGuardError) as ctx:
                    run_phase2_192_v5.run_pipeline(
                        mode="run",
                        stimulus_lock_path=stim_path,
                        expected_stimulus_sha256=bundle["bundle_sha256"],
                        expected_bundle_sha256=bsha,
                        out_dir=root / "prod_no_skel",
                        skeleton_path=None,
                    )
                self.assertIn("SKELETON_PATH_REQUIRED_IN_PROD_RUN", str(ctx.exception))


def _build_simulated_live_gate_s2_package(
    root: pathlib.Path,
    stim_path: pathlib.Path,
    bundle: dict[str, Any],
) -> tuple[pathlib.Path, str, pathlib.Path, pathlib.Path]:
    """Build a verification-only Gate S2 package with simulated LIVE_GEMINI_API provenance."""
    s2_path, _, ev_path, hist_path = _build_real_gate_s2_package(root, stim_path, bundle)
    ev_doc = json.loads(ev_path.read_text(encoding="utf-8"))
    for wrec in ev_doc["works_records"]:
        wrec["execution_mode"] = "run"
        wrec["is_mock"] = False
        wrec["response_origin"] = "LIVE_GEMINI_API"
        wrec["model_version"] = "gemini-4-helium-001"
    ev_bytes = (json.dumps(ev_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    ev_path.write_bytes(ev_bytes)
    ev_sha = hashlib.sha256(ev_bytes).hexdigest()

    s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
    s2_doc["stage3a_evidence_sha256"] = ev_sha
    s2_bytes = (json.dumps(s2_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    s2_path.write_bytes(s2_bytes)
    s2_sha = hashlib.sha256(s2_bytes).hexdigest()
    return s2_path, s2_sha, ev_path, hist_path


class TestPhase2V53AuditRemediation(unittest.TestCase):
    """WP-AP..WP-AT regression tests R-66..R-85 (20 tests)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.v3_protos = _load_v3_protos()

    # --- WP-AP: Pre-send Active Round Locking (R-66..R-69) ---

    def test_R66_interrupted_round_revision_change_rejected_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "ap_rev"
            budget_p = root / "ap_rev_budget.jsonl"
            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, max_api_calls=1, budget_checkpoint_path=budget_p,
                )
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 1)

            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1_CHANGED",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, max_api_calls=96, budget_checkpoint_path=budget_p,
                )
            self.assertIn("ACTIVE_ROUND_METADATA_MISMATCH:active_revision", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 1)

    def test_R67_interrupted_round_stimulus_bundle_change_rejected_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "s1").mkdir(parents=True, exist_ok=True)
            stim1, bundle1, _ = _write_synthetic_stimulus_lock(root / "s1", self.v3_protos)
            (root / "s2").mkdir(parents=True, exist_ok=True)
            skel2 = _make_synthetic_skeleton(self.v3_protos, i_high_extra=3, d_on_extra=2)
            bundle2 = stimulus_builder_v5.build_locked_stimulus_bundle(skel2, expected_prototypes_v3=self.v3_protos)
            stim2 = root / "s2" / "stim2.json"
            stim2.write_bytes((json.dumps(bundle2, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

            out_dir = root / "ap_stim"
            budget_p = root / "ap_stim_budget.jsonl"
            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim1, expected_stimulus_sha256=bundle1["bundle_sha256"],
                    out_dir=out_dir, max_api_calls=1, budget_checkpoint_path=budget_p,
                )
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 1)

            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim2, expected_stimulus_sha256=bundle2["bundle_sha256"],
                    out_dir=out_dir, resume=True, max_api_calls=96, budget_checkpoint_path=budget_p,
                )
            self.assertIn("ACTIVE_ROUND_METADATA_MISMATCH", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 1)

    def test_R68_interrupted_round_skeleton_or_work_hash_change_rejected_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "ap_skel"
            budget_p = root / "ap_skel_budget.jsonl"
            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, max_api_calls=1, budget_checkpoint_path=budget_p,
                )
            state_p = out_dir / "stage3a_dry_run" / "stage3a_dev_state.json"
            st = json.loads(state_p.read_text(encoding="utf-8"))
            st["active_skeleton_sha256"] = "e" * 64
            state_p.write_bytes((json.dumps(st, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, max_api_calls=96, budget_checkpoint_path=budget_p,
                )
            self.assertIn("ACTIVE_ROUND_METADATA_MISMATCH:active_skeleton_sha256", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 1)

    def test_R69_resume_succeeds_cleanly_after_mismatch_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "ap_recover"
            budget_p = root / "ap_recover_budget.jsonl"
            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, max_api_calls=1, budget_checkpoint_path=budget_p,
                )
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_WRONG",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, max_api_calls=96, budget_checkpoint_path=budget_p,
                )
            # Now resume with original valid revision & stimulus -> completes cleanly to 32
            res = run_stage3a_96_v5.run_stage3a_round(
                mode="dry-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir, resume=True, max_api_calls=96, budget_checkpoint_path=budget_p,
            )
            self.assertEqual(res["decision"], "GATE_S1_PASS_READY_FOR_S2")
            self.assertEqual(res["api_calls_made_this_run"], 31)
            self.assertEqual(res["total_attempted_slots"], 32)
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 32)

    # --- WP-AQ: Raw/Parsed/Request Digest & Required slot_id (R-70..R-74) ---

    def test_R70_raw_false_vs_parsed_true_integrity_error(self) -> None:
        items = _make_passing_stage3a_round(1, "rev_1")
        raw_obj = copy.deepcopy(items[0]["stage3a_record"])
        raw_obj["core_truth_preserved"] = False
        items[0]["raw_response"] = json.dumps(raw_obj, ensure_ascii=False)
        items[0]["raw_response_sha256"] = hashlib.sha256(items[0]["raw_response"].encode("utf-8")).hexdigest()
        items[0]["parsed_response_sha256"] = stage3a_gate_v5.sha256_canonical_json(items[0]["stage3a_record"])
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx:
            stage3a_gate_v5.evaluate_round_stage3a(1, "rev_1", items, require_raw_binding=True)
        self.assertIn("RAW_VS_PARSED_MISMATCH", str(ctx.exception))

    def test_R71_raw_true_vs_parsed_false_and_bool_int_mismatch_rejected(self) -> None:
        items = _make_passing_stage3a_round(1, "rev_1")
        items[0]["raw_response"] = json.dumps(items[0]["stage3a_record"], ensure_ascii=False)
        items[0]["raw_response_sha256"] = hashlib.sha256(items[0]["raw_response"].encode("utf-8")).hexdigest()
        items[0]["stage3a_record"]["core_truth_preserved"] = False
        items[0]["parsed_response_sha256"] = stage3a_gate_v5.sha256_canonical_json(items[0]["stage3a_record"])
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx:
            stage3a_gate_v5.evaluate_round_stage3a(1, "rev_1", items, require_raw_binding=True)
        self.assertIn("RAW_VS_PARSED_MISMATCH", str(ctx.exception))

        # Type-strict check: bool True vs int 1 must NOT be equal
        self.assertFalse(stage3a_gate_v5.strict_json_equal({"a": True}, {"a": 1}))

    def test_R72_raw_response_missing_or_unparseable_rejected(self) -> None:
        items_m = _make_passing_stage3a_round(1, "rev_1")
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx_m:
            stage3a_gate_v5.evaluate_round_stage3a(1, "rev_1", items_m, require_raw_binding=True)
        self.assertIn("RAW_RESPONSE_MISSING_OR_EMPTY", str(ctx_m.exception))

        items_u = _make_passing_stage3a_round(1, "rev_1")
        items_u[0]["raw_response"] = "{not valid json"
        items_u[0]["raw_response_sha256"] = hashlib.sha256(b"{not valid json").hexdigest()
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx_u:
            stage3a_gate_v5.evaluate_round_stage3a(1, "rev_1", items_u, require_raw_binding=True)
        self.assertIn("RAW_RESPONSE_UNPARSEABLE", str(ctx_u.exception))

    def test_R73_slot_id_missing_or_old_round_transplanted_rejected(self) -> None:
        items_m = _make_passing_stage3a_round(1, "rev_1")
        del items_m[0]["slot_id"]
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx_m:
            stage3a_gate_v5.evaluate_round_stage3a(1, "rev_1", items_m)
        self.assertIn("PROVENANCE_FIELD_MISSING", str(ctx_m.exception))

        items_old = _make_passing_stage3a_round(2, "rev_2")
        items_old[0]["slot_id"] = f"stage3a::r1::{items_old[0]['work_key']}"
        with self.assertRaises(stage3a_gate_v5.GateS1GuardError) as ctx_old:
            stage3a_gate_v5.evaluate_round_stage3a(2, "rev_2", items_old)
        self.assertIn("PROVENANCE_SLOT_ID_MISMATCH", str(ctx_old.exception))

    def test_R74_request_digest_mismatch_in_log_rejected_on_resume(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "req_digest"
            budget_p = root / "req_digest_budget.jsonl"
            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, max_api_calls=1, budget_checkpoint_path=budget_p,
                )
            log_p = out_dir / "stage3a_dry_run" / "stage3a_log.jsonl"
            rows = run_stage3a_96_v5._read_jsonl(log_p)
            rows[0]["prompt_sha256"] = "0" * 64
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))

            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, max_api_calls=96, budget_checkpoint_path=budget_p,
                )
            self.assertIn("RESUME_INTEGRITY_ERROR", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 1)

    # --- WP-AR: Independent Terminal-State Reconstruction (R-75..R-78) ---

    def test_R75_terminal_decision_tampered_pass_to_in_progress_rejected_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "ar_pass"
            budget_p = root / "ar_pass_budget.jsonl"
            run_stage3a_96_v5.run_stage3a_round(
                mode="dry-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir, budget_checkpoint_path=budget_p,
            )
            state_p = out_dir / "stage3a_dry_run" / "stage3a_dev_state.json"
            st = json.loads(state_p.read_text(encoding="utf-8"))
            st["terminal_decision"] = "IN_PROGRESS"
            state_p.write_bytes((json.dumps(st, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=2, revision="rev_2", revision_reason="tamper test",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STATE_TERMINAL_DECISION_MISMATCH", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 32)

    def test_R76_terminal_decision_tampered_halt_to_in_progress_rejected_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "ar_halt"
            budget_p = root / "ar_halt_budget.jsonl"

            def always_fail(stage: str, model: str, payload: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                resp = run_stage3a_96_v5.mock_stage3a_api_call(model, payload, ctx)
                if ctx["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                    resp["parsed"]["emotion_causal_leak"] = True
                    resp["parsed"]["emotion_leak_note"] = "leak"
                    resp["raw_text"] = json.dumps(resp["parsed"], ensure_ascii=False)
                return resp

            run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, out_dir=out_dir, api_fn=always_fail, budget_checkpoint_path=budget_p,
            )
            run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=2, revision="rev_2", revision_reason="r2",
                stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=always_fail, budget_checkpoint_path=budget_p,
            )
            run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=3, revision="rev_3", revision_reason="r3",
                stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=always_fail, budget_checkpoint_path=budget_p,
            )
            state_p = out_dir / "stage3a_mock_run" / "stage3a_dev_state.json"
            st = json.loads(state_p.read_text(encoding="utf-8"))
            st["terminal_decision"] = "IN_PROGRESS"
            state_p.write_bytes((json.dumps(st, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=3, revision="rev_3", revision_reason="r3",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=always_fail, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STATE_TERMINAL_DECISION_MISMATCH", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 96)

    def test_R77_accepted_round_id_deleted_in_state_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "ar_acc"
            budget_p = root / "ar_acc_budget.jsonl"
            run_stage3a_96_v5.run_stage3a_round(
                mode="dry-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, out_dir=out_dir, budget_checkpoint_path=budget_p,
            )
            state_p = out_dir / "stage3a_dry_run" / "stage3a_dev_state.json"
            st = json.loads(state_p.read_text(encoding="utf-8"))
            st["accepted_round_id"] = None
            state_p.write_bytes((json.dumps(st, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=2, revision="rev_2", revision_reason="r2",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STATE_ACCEPTED_ROUND_ID_MISMATCH", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 32)

    def test_R78_past_round_history_tampered_in_state_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "ar_hist"
            budget_p = root / "ar_hist_budget.jsonl"
            run_stage3a_96_v5.run_stage3a_round(
                mode="dry-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, out_dir=out_dir, budget_checkpoint_path=budget_p,
            )
            state_p = out_dir / "stage3a_dry_run" / "stage3a_dev_state.json"
            st = json.loads(state_p.read_text(encoding="utf-8"))
            st["rounds"][0]["round_passed"] = False
            state_p.write_bytes((json.dumps(st, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=2, revision="rev_2", revision_reason="r2",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STATE_ROUND_HISTORY_MISMATCH", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 32)

    # --- WP-AS: Gate S2 Live Production Provenance & Revision History Continuity (R-79..R-85) ---

    def test_R79_dry_run_evidence_rejected_by_gate_s2_prod_verifier(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, s2_sha, ev_path, hist_path = _build_real_gate_s2_package(root, stim_path, bundle)
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path,
                expected_manifest_sha256=s2_sha,
                stage3a_evidence_path=ev_path,
                revision_history_path=hist_path,
                require_live_production_evidence=True,
            )
            self.assertFalse(ok)
            self.assertTrue(any("GATE_S2_NON_PRODUCTION_EVIDENCE_MODE" in e for e in errs), errs)
            self.assertTrue(any("GATE_S2_MOCK_EVIDENCE_FORBIDDEN" in e for e in errs), errs)
            self.assertTrue(any("GATE_S2_NON_LIVE_RESPONSE_ORIGIN" in e for e in errs), errs)

    def test_R80_mock_run_evidence_rejected_by_gate_s2_prod_verifier(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s3a_res = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=root / "s3a_mock",
                api_fn=lambda st, m, p, c: run_stage3a_96_v5.mock_stage3a_api_call(m, p, c),
            )
            ev_path = pathlib.Path(s3a_res["stage3a_evidence_path"])
            hist_path = pathlib.Path(s3a_res["revision_history_path"])
            fact_idx = stimulus_builder_v5.load_approved_fact_index()
            s2_doc = {
                "schema_version": stimulus_builder_v5.GATE_S2_MANIFEST_SCHEMA_VERSION,
                "experiment_id": stimulus_builder_v5.EXPERIMENT_ID,
                "gate_s0_bundle_sha256": "0" * 64,
                "skeleton_sha256": bundle["skeleton_sha256"],
                "approved_fact_index_sha256": fact_idx["sha256"],
                "work_sha256_map": bundle["work_sha256_map"],
                "stimulus_bundle_sha256": bundle["bundle_sha256"],
                "accepted_round_id": 1,
                "accepted_revision": "rev_1",
                "stage3a_evidence_sha256": s3a_res["stage3a_evidence_sha256"],
                "revision_history_sha256": s3a_res["revision_history_sha256"],
                "gate_s2_decision": "GO_GATE_E",
                "approved_for_gate_e": True,
            }
            s2_path = root / "s2_mock.json"
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path,
                stage3a_evidence_path=ev_path,
                revision_history_path=hist_path,
                require_live_production_evidence=True,
            )
            self.assertFalse(ok)
            self.assertTrue(any("GATE_S2_NON_PRODUCTION_EVIDENCE_MODE" in e for e in errs), errs)

    def test_R81_missing_provenance_fields_in_evidence_rejected_by_gate_s2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            ev_doc = json.loads(ev_path.read_text(encoding="utf-8"))
            del ev_doc["works_records"][0]["response_origin"]
            ev_bytes = (json.dumps(ev_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            ev_path.write_bytes(ev_bytes)
            s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_doc["stage3a_evidence_sha256"] = hashlib.sha256(ev_bytes).hexdigest()
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path,
                stage3a_evidence_path=ev_path,
                revision_history_path=hist_path,
                require_live_production_evidence=True,
            )
            self.assertFalse(ok)
            self.assertTrue(any("GATE_S2_NON_LIVE_RESPONSE_ORIGIN" in e for e in errs), errs)

    def test_R82_empty_revision_history_rounds_rejected_by_gate_s2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            hist_doc = json.loads(hist_path.read_text(encoding="utf-8"))
            hist_doc["rounds"] = []
            hbytes = (json.dumps(hist_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            hist_path.write_bytes(hbytes)
            s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_doc["revision_history_sha256"] = hashlib.sha256(hbytes).hexdigest()
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path,
                stage3a_evidence_path=ev_path,
                revision_history_path=hist_path,
                require_live_production_evidence=True,
            )
            self.assertFalse(ok)
            self.assertTrue(any("GATE_S2_HISTORY_ROUNDS_EMPTY_OR_EXCEEDED" in e for e in errs), errs)

    def test_R83_non_sequential_revision_history_rounds_rejected_by_gate_s2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            hist_doc = json.loads(hist_path.read_text(encoding="utf-8"))
            hist_doc["rounds"][0]["round_id"] = 2
            hbytes = (json.dumps(hist_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            hist_path.write_bytes(hbytes)
            s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_doc["revision_history_sha256"] = hashlib.sha256(hbytes).hexdigest()
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path,
                stage3a_evidence_path=ev_path,
                revision_history_path=hist_path,
                require_live_production_evidence=True,
            )
            self.assertFalse(ok)
            self.assertTrue(any("GATE_S2_HISTORY_ROUNDS_NON_SEQUENTIAL" in e for e in errs), errs)

    def test_R84_extra_round_after_passing_round_in_history_rejected_by_gate_s2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            hist_doc = json.loads(hist_path.read_text(encoding="utf-8"))
            extra_r = copy.deepcopy(hist_doc["rounds"][0])
            extra_r["round_id"] = 2
            extra_r["revision"] = "rev_2"
            extra_r["revision_reason"] = "unpermitted extra round after pass"
            extra_r["cumulative_api_calls"] = 64
            hist_doc["rounds"].append(extra_r)
            hbytes = (json.dumps(hist_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            hist_path.write_bytes(hbytes)
            s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_doc["revision_history_sha256"] = hashlib.sha256(hbytes).hexdigest()
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path,
                stage3a_evidence_path=ev_path,
                revision_history_path=hist_path,
                require_live_production_evidence=True,
            )
            self.assertFalse(ok)
            self.assertTrue(any("GATE_S2_HISTORY_EXTRA_ROUND_AFTER_PASS" in e for e in errs), errs)

    def test_R85_simulated_live_production_evidence_passes_strict_gate_s2_verifier(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, s2_sha, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            fact_idx = stimulus_builder_v5.load_approved_fact_index()
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path,
                expected_manifest_sha256=s2_sha,
                expected_stimulus_bundle_sha256=bundle["bundle_sha256"],
                expected_skeleton_sha256=bundle["skeleton_sha256"],
                expected_approved_fact_index_sha256=fact_idx["sha256"],
                expected_work_sha256_map=bundle["work_sha256_map"],
                stage3a_evidence_path=ev_path,
                revision_history_path=hist_path,
                require_live_production_evidence=True,
            )
            self.assertTrue(ok, f"Simulated live production Gate S2 verification failed: {errs}")


class TestPhase2V54AuditRemediation(unittest.TestCase):
    """WP-AU..WP-AY regression tests R-86..R-101 (16 tests)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.v3_protos = _load_v3_protos()

    def _run_round1_to_n(
        self, root: pathlib.Path, n_slots: int
    ) -> tuple[pathlib.Path, dict[str, Any], pathlib.Path, pathlib.Path]:
        stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
        out_dir = root / "out"
        budget_p = root / "budget.jsonl"
        if n_slots < 32:
            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, max_api_calls=n_slots, budget_checkpoint_path=budget_p,
                )
        else:
            run_stage3a_96_v5.run_stage3a_round(
                mode="dry-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir, max_api_calls=96, budget_checkpoint_path=budget_p,
            )
        return stim_path, bundle, out_dir, budget_p

    # --- WP-AU: Three-Way Terminal Status Equality (R-86..R-92) ---

    def test_R86_slot_status_completed_to_invalid_alone_rejected_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 32)
            log_p = out_dir / "stage3a_dry_run" / "stage3a_log.jsonl"
            rows = run_stage3a_96_v5._read_jsonl(log_p)
            rows[0]["slot_status"] = "INVALID"
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=2, revision="rev_2", revision_reason="r2",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STAGE3A_TERMINAL_STATUS_MISMATCH", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 32)

    def test_R87_slot_status_completed_to_unknown_alone_rejected_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 32)
            log_p = out_dir / "stage3a_dry_run" / "stage3a_log.jsonl"
            rows = run_stage3a_96_v5._read_jsonl(log_p)
            rows[0]["slot_status"] = "UNKNOWN"
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=2, revision="rev_2", revision_reason="r2",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STAGE3A_TERMINAL_STATUS_MISMATCH", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 32)

    def test_R88_terminal_status_altered_alone_rejected_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 31)
            log_p = out_dir / "stage3a_dry_run" / "stage3a_log.jsonl"
            rows = run_stage3a_96_v5._read_jsonl(log_p)
            rows[0]["terminal_status"] = "INVALID"
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STAGE3A_TERMINAL_STATUS_MISMATCH", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 31)

    def test_R89_terminal_ledger_status_altered_alone_rejected_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 31)
            led_p = out_dir / "stage3a_dry_run" / "stage3a_attempt_ledger.jsonl"
            lrows = run_stage3a_96_v5._read_jsonl(led_p)
            for lr in lrows:
                if lr["status"] == "COMPLETED":
                    lr["status"] = "UNKNOWN"
                    break
            led_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in lrows) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STAGE3A_TERMINAL_STATUS_MISMATCH", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 31)

    def test_R90_missing_or_unknown_terminal_status_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 31)
            log_p = out_dir / "stage3a_dry_run" / "stage3a_log.jsonl"
            rows = run_stage3a_96_v5._read_jsonl(log_p)
            del rows[0]["terminal_status"]
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STAGE3A_TERMINAL_STATUS_MISMATCH", str(ctx.exception))

            rows[0]["terminal_status"] = "BOGUS_OK"
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx2:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STAGE3A_TERMINAL_STATUS_MISMATCH", str(ctx2.exception))

    def test_R91_legitimate_unknown_and_invalid_counted_and_zero_retry_on_partial_resume(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "legit_unk"
            budget_p = root / "legit_unk_budget.jsonl"
            ordered = run_stage3a_96_v5.build_round_interleaved_order(
                [f"{p}__{c}" for p in stage3a_gate_v5.EXPECTED_PROTOTYPES for c in stage3a_gate_v5.CONDITIONS], 1
            )
            wk_unk, wk_inv = ordered[0], ordered[1]

            def api_fn(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                if ctx["work_key"] == wk_unk:
                    raise RuntimeError("transient network drop")
                if ctx["work_key"] == wk_inv:
                    return {"raw_text": "{broken", "parsed": None, "parse_error": "json err", "finish_reason": "STOP"}
                return run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)

            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, out_dir=out_dir, max_api_calls=16,
                    api_fn=api_fn, budget_checkpoint_path=budget_p,
                )
            res = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, max_api_calls=96,
                api_fn=api_fn, budget_checkpoint_path=budget_p,
            )
            self.assertEqual(res["decision"], "GATE_S1_REVISION_REQUIRED")
            self.assertEqual(res["api_calls_made_this_run"], 16)
            self.assertEqual(res["total_attempted_slots"], 32)
            self.assertEqual(res["works_invalid_count"], 2)

    def test_R92_repaired_31_slot_round_resumes_1_slot_and_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 31)
            log_p = out_dir / "stage3a_dry_run" / "stage3a_log.jsonl"
            orig_bytes = log_p.read_bytes()
            rows = run_stage3a_96_v5._read_jsonl(log_p)
            rows[0]["terminal_status"] = "UNKNOWN"
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
                )
            # Repair log back to consistent state and resume -> completes with 1 additional slot
            log_p.write_bytes(orig_bytes)
            res = run_stage3a_96_v5.run_stage3a_round(
                mode="dry-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
            )
            self.assertEqual(res["decision"], "GATE_S1_PASS_READY_FOR_S2")
            self.assertEqual(res["api_calls_made_this_run"], 1)
            self.assertEqual(res["total_attempted_slots"], 32)

    # --- WP-AV: Pre-Reservation Boundary Recovery (R-93..R-94) ---

    def test_R93_round2_zero_reservation_halt_recovers_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "av_r2"
            budget_p = root / "av_r2_budget.jsonl"

            def fail_r1_pass_r2(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                resp = run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)
                if ctx["round_id"] == 1 and ctx["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                    resp["parsed"]["emotion_causal_leak"] = True
                    resp["parsed"]["emotion_leak_note"] = "r1 fail"
                    resp["raw_text"] = json.dumps(resp["parsed"], ensure_ascii=False)
                return resp

            r1 = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, out_dir=out_dir, api_fn=fail_r1_pass_r2, budget_checkpoint_path=budget_p,
            )
            self.assertEqual(r1["decision"], "GATE_S1_REVISION_REQUIRED")

            # Hit cap at exact 32-slot boundary before any Round 2 reservation
            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=2, revision="rev_2", revision_reason="fix 1",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, max_api_calls=32,
                    api_fn=fail_r1_pass_r2, budget_checkpoint_path=budget_p,
                )
            # Recover cleanly with max_api_calls=96
            r2 = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=2, revision="rev_2", revision_reason="fix 1",
                stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, max_api_calls=96,
                api_fn=fail_r1_pass_r2, budget_checkpoint_path=budget_p,
            )
            self.assertEqual(r2["decision"], "GATE_S1_PASS_READY_FOR_S2")
            self.assertEqual(r2["total_attempted_slots"], 64)

    def test_R94_round3_zero_reservation_halt_and_round_prepared_recovers_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            out_dir = root / "av_r3"
            budget_p = root / "av_r3_budget.jsonl"

            def fail_r1_r2_pass_r3(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                resp = run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)
                if ctx["round_id"] in (1, 2) and ctx["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                    resp["parsed"]["emotion_causal_leak"] = True
                    resp["parsed"]["emotion_leak_note"] = "r1/r2 fail"
                    resp["raw_text"] = json.dumps(resp["parsed"], ensure_ascii=False)
                return resp

            run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, out_dir=out_dir, api_fn=fail_r1_r2_pass_r3, budget_checkpoint_path=budget_p,
            )
            run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=2, revision="rev_2", revision_reason="fix 1",
                stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=fail_r1_r2_pass_r3, budget_checkpoint_path=budget_p,
            )
            # Hit cap at 64-slot boundary before any Round 3 reservation
            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=3, revision="rev_3", revision_reason="fix 2",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, max_api_calls=64,
                    api_fn=fail_r1_r2_pass_r3, budget_checkpoint_path=budget_p,
                )
            # Also simulate crash right after writing ROUND_PREPARED state with 0 Round 3 reservations
            state_p = out_dir / "stage3a_mock_run" / "stage3a_dev_state.json"
            st_doc = json.loads(state_p.read_text(encoding="utf-8"))
            run_stage3a_96_v5._set_active_round_fields(
                st_doc, 3, "rev_3", "fix 2", bundle["bundle_sha256"],
                bundle["skeleton_sha256"], bundle["work_sha256_map"], st_doc["bundle_sha256"]
            )
            st_doc["terminal_decision"] = "ROUND_PREPARED"
            state_p.write_bytes((json.dumps(st_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

            r3 = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=3, revision="rev_3", revision_reason="fix 2",
                stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, max_api_calls=96,
                api_fn=fail_r1_r2_pass_r3, budget_checkpoint_path=budget_p,
            )
            self.assertEqual(r3["decision"], "GATE_S1_PASS_READY_FOR_S2")
            self.assertEqual(r3["total_attempted_slots"], 96)

    # --- WP-AW: Completed Round 11-Field Reconciliation (R-95..R-97) ---

    def _make_failed_round1_store(self, root: pathlib.Path) -> tuple[pathlib.Path, dict[str, Any], pathlib.Path, pathlib.Path, Any]:
        stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
        out_dir = root / "aw_out"
        budget_p = root / "aw_budget.jsonl"

        def fail_r1(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
            resp = run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)
            if ctx["round_id"] == 1 and ctx["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                resp["parsed"]["emotion_causal_leak"] = True
                resp["parsed"]["emotion_leak_note"] = "fail r1"
                resp["raw_text"] = json.dumps(resp["parsed"], ensure_ascii=False)
            return resp

        run_stage3a_96_v5.run_stage3a_round(
            mode="mock-run", round_id=1, revision="rev_1",
            stimulus_lock_path=stim_path, out_dir=out_dir, api_fn=fail_r1, budget_checkpoint_path=budget_p,
        )
        return stim_path, bundle, out_dir, budget_p, fail_r1

    def test_R95_past_round_revision_tampered_in_state_rejected_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, _, out_dir, budget_p, api_fn = self._make_failed_round1_store(root)
            state_p = out_dir / "stage3a_mock_run" / "stage3a_dev_state.json"
            st = json.loads(state_p.read_text(encoding="utf-8"))
            st["rounds"][0]["revision"] = "rev_1_TAMPERED"
            state_p.write_bytes((json.dumps(st, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=2, revision="rev_2", revision_reason="r2",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=api_fn, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STATE_ROUND_HISTORY_MISMATCH:round=1:revision", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 32)

    def test_R96_past_round_stimulus_hash_tampered_in_state_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, _, out_dir, budget_p, api_fn = self._make_failed_round1_store(root)
            state_p = out_dir / "stage3a_mock_run" / "stage3a_dev_state.json"
            st = json.loads(state_p.read_text(encoding="utf-8"))
            st["rounds"][0]["stimulus_bundle_sha256"] = "0" * 64
            state_p.write_bytes((json.dumps(st, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=2, revision="rev_2", revision_reason="r2",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=api_fn, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STATE_ROUND_HISTORY_MISMATCH:round=1:stimulus_bundle_sha256", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 32)

    def test_R97_past_round_works_pass_count_tampered_in_state_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, _, out_dir, budget_p, api_fn = self._make_failed_round1_store(root)
            state_p = out_dir / "stage3a_mock_run" / "stage3a_dev_state.json"
            st = json.loads(state_p.read_text(encoding="utf-8"))
            st["rounds"][0]["works_pass_count"] = 32
            state_p.write_bytes((json.dumps(st, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=2, revision="rev_2", revision_reason="r2",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=api_fn, budget_checkpoint_path=budget_p,
                )
            self.assertIn("STATE_ROUND_HISTORY_MISMATCH:round=1:works_pass_count", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 32)

    # --- WP-AX: Gate S2 Passing History & 32-Work Request Digest Reconstruction (R-98..R-101) ---

    def test_R98_gate_s2_history_stimulus_bundle_mismatch_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            hist_doc = json.loads(hist_path.read_text(encoding="utf-8"))
            hist_doc["rounds"][0]["stimulus_bundle_sha256"] = "1" * 64
            hbytes = (json.dumps(hist_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            hist_path.write_bytes(hbytes)
            s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_doc["revision_history_sha256"] = hashlib.sha256(hbytes).hexdigest()
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            works_by_key = {w["work_key"]: w for w in bundle["works"]}
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path, stage3a_evidence_path=ev_path, revision_history_path=hist_path,
                require_live_production_evidence=True, works_by_key=works_by_key,
            )
            self.assertFalse(ok)
            self.assertTrue(any("GATE_S2_HISTORY_STIMULUS_BUNDLE_MISMATCH" in e for e in errs), errs)

    def test_R99_gate_s2_history_pass_count_mismatch_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            hist_doc = json.loads(hist_path.read_text(encoding="utf-8"))
            hist_doc["rounds"][0]["works_pass_count"] = 31
            hbytes = (json.dumps(hist_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            hist_path.write_bytes(hbytes)
            s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_doc["revision_history_sha256"] = hashlib.sha256(hbytes).hexdigest()
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            works_by_key = {w["work_key"]: w for w in bundle["works"]}
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path, stage3a_evidence_path=ev_path, revision_history_path=hist_path,
                require_live_production_evidence=True, works_by_key=works_by_key,
            )
            self.assertFalse(ok)
            self.assertTrue(any("GATE_S2_HISTORY_PASS_COUNT_MISMATCH" in e for e in errs), errs)

    def test_R100_gate_s2_evidence_prompt_sha256_tamper_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            ev_doc = json.loads(ev_path.read_text(encoding="utf-8"))
            ev_doc["works_records"][0]["prompt_sha256"] = "9" * 64
            ev_bytes = (json.dumps(ev_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            ev_path.write_bytes(ev_bytes)
            s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_doc["stage3a_evidence_sha256"] = hashlib.sha256(ev_bytes).hexdigest()
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            works_by_key = {w["work_key"]: w for w in bundle["works"]}
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path, stage3a_evidence_path=ev_path, revision_history_path=hist_path,
                require_live_production_evidence=True, works_by_key=works_by_key,
            )
            self.assertFalse(ok)
            self.assertTrue(any("GATE_S2_EVIDENCE_PROMPT_SHA256_MISMATCH" in e for e in errs), errs)

    def test_R101_gate_s2_evidence_payload_sha256_tamper_rejected_and_valid_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, s2_sha, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            works_by_key = {w["work_key"]: w for w in bundle["works"]}

            # First verify untampered simulated live evidence with full 32-work request reconstruction PASSES
            ok_valid, _, errs_valid = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path, expected_manifest_sha256=s2_sha,
                stage3a_evidence_path=ev_path, revision_history_path=hist_path,
                require_live_production_evidence=True, works_by_key=works_by_key,
            )
            self.assertTrue(ok_valid, f"Expected valid live Gate S2 package to pass: {errs_valid}")

            # Now tamper payload_sha256 on 1 work -> rejected
            ev_doc = json.loads(ev_path.read_text(encoding="utf-8"))
            ev_doc["works_records"][0]["payload_sha256"] = "8" * 64
            ev_bytes = (json.dumps(ev_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            ev_path.write_bytes(ev_bytes)
            s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_doc["stage3a_evidence_sha256"] = hashlib.sha256(ev_bytes).hexdigest()
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            ok_bad, _, errs_bad = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path, stage3a_evidence_path=ev_path, revision_history_path=hist_path,
                require_live_production_evidence=True, works_by_key=works_by_key,
            )
            self.assertFalse(ok_bad)
            self.assertTrue(any("GATE_S2_EVIDENCE_PAYLOAD_SHA256_MISMATCH" in e for e in errs_bad), errs_bad)


class TestPhase2V55AuditRemediation(unittest.TestCase):
    """Regression tests R-102..R-121 covering V5.5 audit closure (WP-AZ..WP-BD)."""

    @classmethod
    def setUpClass(cls) -> None:
        v3_data = json.loads((BASE_DIR / "specs" / "prototypes_8_v3.json").read_text(encoding="utf-8"))
        cls.v3_protos = {p["prototype_id"]: p for p in v3_data["prototypes"]}

    def _run_round1_to_n(
        self, root: pathlib.Path, n: int, api_fn: Any = None, mode: str = "dry-run"
    ) -> tuple[pathlib.Path, dict[str, Any], pathlib.Path, pathlib.Path]:
        stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
        out_dir = root / "s3a_v55"
        budget_p = root / "s3a_v55_budget.jsonl"
        if n < 32:
            with self.assertRaises(run_stage3a_96_v5.Stage3AApiCapExceededError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode=mode,
                    round_id=1,
                    revision="rev_1",
                    stimulus_lock_path=stim_path,
                    expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir,
                    max_api_calls=n,
                    api_fn=api_fn,
                    budget_checkpoint_path=budget_p,
                )
        else:
            run_stage3a_96_v5.run_stage3a_round(
                mode=mode,
                round_id=1,
                revision="rev_1",
                stimulus_lock_path=stim_path,
                expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir,
                max_api_calls=96,
                api_fn=api_fn,
                budget_checkpoint_path=budget_p,
            )
        return stim_path, bundle, out_dir, budget_p

    # --- WP-AZ: Canonical Terminal Classification & Non-Empty parse_error (R-102..R-107) ---

    def test_R102_raw_text_null_classified_invalid_with_nonempty_reason(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            ordered = run_stage3a_96_v5.build_round_interleaved_order(
                [f"{p}__{c}" for p in stage3a_gate_v5.EXPECTED_PROTOTYPES for c in stage3a_gate_v5.CONDITIONS], 1
            )
            wk_null = ordered[0]

            def api_fn(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                if ctx["work_key"] == wk_null:
                    return {"raw_text": "null", "parsed": None, "parse_error": "", "finish_reason": "STOP"}
                return run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)

            _, _, out_dir, _ = self._run_round1_to_n(root, 32, api_fn=api_fn, mode="mock-run")
            rows = run_stage3a_96_v5._read_jsonl(out_dir / "stage3a_mock_run" / "stage3a_log.jsonl")
            target = next(r for r in rows if r["work_key"] == wk_null)
            self.assertEqual(target["slot_status"], "INVALID")
            self.assertEqual(target["terminal_status"], "INVALID")
            self.assertEqual(target["parse_error"], "NULL_RESPONSE")
            self.assertIsNone(target["stage3a_record"])

    def test_R103_finish_reason_safety_classified_invalid_with_nonempty_reason(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            ordered = run_stage3a_96_v5.build_round_interleaved_order(
                [f"{p}__{c}" for p in stage3a_gate_v5.EXPECTED_PROTOTYPES for c in stage3a_gate_v5.CONDITIONS], 1
            )
            wk_safety = ordered[0]

            def api_fn(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                resp = run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)
                if ctx["work_key"] == wk_safety:
                    resp["finish_reason"] = "SAFETY"
                return resp

            _, _, out_dir, _ = self._run_round1_to_n(root, 32, api_fn=api_fn, mode="mock-run")
            rows = run_stage3a_96_v5._read_jsonl(out_dir / "stage3a_mock_run" / "stage3a_log.jsonl")
            target = next(r for r in rows if r["work_key"] == wk_safety)
            self.assertEqual(target["slot_status"], "INVALID")
            self.assertEqual(target["terminal_status"], "INVALID")
            self.assertIn("UNACCEPTED_FINISH_REASON:SAFETY", target["parse_error"])
            self.assertIsNone(target["stage3a_record"])

    def test_R104_finish_reason_other_classified_invalid_with_nonempty_reason(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            ordered = run_stage3a_96_v5.build_round_interleaved_order(
                [f"{p}__{c}" for p in stage3a_gate_v5.EXPECTED_PROTOTYPES for c in stage3a_gate_v5.CONDITIONS], 1
            )
            wk_other = ordered[0]

            def api_fn(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                resp = run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)
                if ctx["work_key"] == wk_other:
                    resp["finish_reason"] = "OTHER"
                return resp

            _, _, out_dir, _ = self._run_round1_to_n(root, 32, api_fn=api_fn, mode="mock-run")
            rows = run_stage3a_96_v5._read_jsonl(out_dir / "stage3a_mock_run" / "stage3a_log.jsonl")
            target = next(r for r in rows if r["work_key"] == wk_other)
            self.assertEqual(target["slot_status"], "INVALID")
            self.assertEqual(target["terminal_status"], "INVALID")
            self.assertIn("UNACCEPTED_FINISH_REASON:OTHER", target["parse_error"])
            self.assertIsNone(target["stage3a_record"])

    def test_R105_legitimate_null_and_safety_invalid_round1_resumes_into_round2_and_passes_at_64(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            ordered = run_stage3a_96_v5.build_round_interleaved_order(
                [f"{p}__{c}" for p in stage3a_gate_v5.EXPECTED_PROTOTYPES for c in stage3a_gate_v5.CONDITIONS], 1
            )
            wk_null, wk_safety = ordered[0], ordered[1]

            def api_fn(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                if ctx["round_id"] == 1 and ctx["work_key"] == wk_null:
                    return {"raw_text": "null", "parsed": None, "parse_error": "", "finish_reason": "STOP"}
                if ctx["round_id"] == 1 and ctx["work_key"] == wk_safety:
                    resp = run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)
                    resp["finish_reason"] = "SAFETY"
                    return resp
                return run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)

            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 32, api_fn=api_fn, mode="mock-run")
            r2 = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=2, revision="rev_2", revision_reason="fix r1 invalids",
                stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir, resume=True, max_api_calls=96, api_fn=api_fn, budget_checkpoint_path=budget_p,
            )
            self.assertEqual(r2["decision"], "GATE_S1_PASS_READY_FOR_S2")
            self.assertEqual(r2["api_calls_made_this_run"], 32)
            self.assertEqual(r2["total_attempted_slots"], 64)

    def test_R106_legitimate_null_and_safety_invalid_31_slot_halt_resumes_only_1_slot(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            ordered = run_stage3a_96_v5.build_round_interleaved_order(
                [f"{p}__{c}" for p in stage3a_gate_v5.EXPECTED_PROTOTYPES for c in stage3a_gate_v5.CONDITIONS], 1
            )
            wk_null, wk_safety = ordered[0], ordered[1]

            def api_fn(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                if ctx["work_key"] == wk_null:
                    return {"raw_text": "null", "parsed": None, "parse_error": "", "finish_reason": "STOP"}
                if ctx["work_key"] == wk_safety:
                    resp = run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)
                    resp["finish_reason"] = "SAFETY"
                    return resp
                return run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)

            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 31, api_fn=api_fn, mode="mock-run")
            res = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir, resume=True, max_api_calls=96, api_fn=api_fn, budget_checkpoint_path=budget_p,
            )
            self.assertEqual(res["decision"], "GATE_S1_REVISION_REQUIRED")
            self.assertEqual(res["api_calls_made_this_run"], 1)
            self.assertEqual(res["total_attempted_slots"], 32)
            self.assertEqual(res["works_invalid_count"], 2)

    def test_R107_mixed_unknown_and_invalid_preserves_consumption_and_zero_retry(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            ordered = run_stage3a_96_v5.build_round_interleaved_order(
                [f"{p}__{c}" for p in stage3a_gate_v5.EXPECTED_PROTOTYPES for c in stage3a_gate_v5.CONDITIONS], 1
            )
            wk_unk, wk_null, wk_safety = ordered[0], ordered[1], ordered[2]
            seen_calls: list[str] = []

            def api_fn(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                seen_calls.append(ctx["work_key"])
                if ctx["work_key"] == wk_unk:
                    raise RuntimeError("socket timeout")
                if ctx["work_key"] == wk_null:
                    return {"raw_text": "null", "parsed": None, "parse_error": "", "finish_reason": "STOP"}
                if ctx["work_key"] == wk_safety:
                    resp = run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)
                    resp["finish_reason"] = "SAFETY"
                    return resp
                return run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)

            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 20, api_fn=api_fn, mode="mock-run")
            res = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir, resume=True, max_api_calls=96, api_fn=api_fn, budget_checkpoint_path=budget_p,
            )
            self.assertEqual(res["decision"], "GATE_S1_REVISION_REQUIRED")
            self.assertEqual(res["api_calls_made_this_run"], 12)
            self.assertEqual(res["total_attempted_slots"], 32)
            self.assertEqual(res["works_invalid_count"], 3)
            self.assertEqual(len(seen_calls), 32)
            self.assertEqual(len(set(seen_calls)), 32)

    # --- WP-BA: Round 1 Pre-Reservation ROUND_PREPARED State (R-108..R-110) ---

    def test_R108_round1_pre_reservation_halt_saves_round_prepared(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _, _, out_dir, budget_p = self._run_round1_to_n(root, 0)
            st = json.loads((out_dir / "stage3a_dry_run" / "stage3a_dev_state.json").read_text(encoding="utf-8"))
            self.assertEqual(st["terminal_decision"], "ROUND_PREPARED")
            self.assertEqual(st["active_round_id"], 1)
            self.assertEqual(st["active_revision"], "rev_1")
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 0)

    def test_R109_round1_zero_reservation_round_prepared_resumes_cleanly_to_32_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 0)
            res = run_stage3a_96_v5.run_stage3a_round(
                mode="dry-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir, resume=True, max_api_calls=96, budget_checkpoint_path=budget_p,
            )
            self.assertEqual(res["decision"], "GATE_S1_PASS_READY_FOR_S2")
            self.assertEqual(res["api_calls_made_this_run"], 32)
            self.assertEqual(res["total_attempted_slots"], 32)

    def test_R110_round1_zero_reservation_round_prepared_rejects_stimulus_change_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _, _, out_dir, budget_p = self._run_round1_to_n(root, 0)
            alt_dir = root / "alt_stim"
            alt_dir.mkdir(parents=True, exist_ok=True)
            skel = _make_synthetic_skeleton(self.v3_protos, d_on_extra=3)
            alt_bundle = stimulus_builder_v5.build_locked_stimulus_bundle(skel, expected_prototypes_v3=self.v3_protos)
            alt_stim_path = alt_dir / "alt_lock.json"
            alt_stim_path.write_bytes((json.dumps(alt_bundle, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=alt_stim_path, expected_stimulus_sha256=alt_bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, max_api_calls=96, budget_checkpoint_path=budget_p,
                )
            self.assertIn("ACTIVE_ROUND_METADATA_MISMATCH", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 0)

    # --- WP-BB: Common COMPLETED Integrity Validation (R-111..R-114) ---

    def test_R111_completed_with_safety_finish_reason_rejected_on_resume_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 31)
            log_p = out_dir / "stage3a_dry_run" / "stage3a_log.jsonl"
            rows = run_stage3a_96_v5._read_jsonl(log_p)
            rows[0]["finish_reason"] = "SAFETY"
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
                )
            self.assertIn("COMPLETED_UNACCEPTED_FINISH_REASON", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 31)

    def test_R112_completed_with_nonempty_parse_error_rejected_on_resume_zero_sends(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 31)
            log_p = out_dir / "stage3a_dry_run" / "stage3a_log.jsonl"
            rows = run_stage3a_96_v5._read_jsonl(log_p)
            rows[0]["parse_error"] = "stale_parse_error"
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="dry-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, budget_checkpoint_path=budget_p,
                )
            self.assertIn("COMPLETED_NON_EMPTY_PARSE_ERROR", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 31)

    def test_R113_gate_s2_completed_with_safety_finish_reason_rejected_before_env_check(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            ev_doc = json.loads(ev_path.read_text(encoding="utf-8"))
            ev_doc["works_records"][0]["finish_reason"] = "SAFETY"
            ev_bytes = (json.dumps(ev_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            ev_path.write_bytes(ev_bytes)
            s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_doc["stage3a_evidence_sha256"] = hashlib.sha256(ev_bytes).hexdigest()
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            works_by_key = {w["work_key"]: w for w in bundle["works"]}
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path, stage3a_evidence_path=ev_path, revision_history_path=hist_path,
                require_live_production_evidence=True, works_by_key=works_by_key,
            )
            self.assertFalse(ok)
            self.assertTrue(any("COMPLETED_UNACCEPTED_FINISH_REASON" in e for e in errs), errs)

    def test_R114_gate_s2_missing_terminal_status_rejected_before_env_check(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            ev_doc = json.loads(ev_path.read_text(encoding="utf-8"))
            del ev_doc["works_records"][0]["terminal_status"]
            ev_bytes = (json.dumps(ev_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            ev_path.write_bytes(ev_bytes)
            s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_doc["stage3a_evidence_sha256"] = hashlib.sha256(ev_bytes).hexdigest()
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            works_by_key = {w["work_key"]: w for w in bundle["works"]}
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path, stage3a_evidence_path=ev_path, revision_history_path=hist_path,
                require_live_production_evidence=True, works_by_key=works_by_key,
            )
            self.assertFalse(ok)
            self.assertTrue(any("STAGE3A_TERMINAL_STATUS_MISMATCH" in e for e in errs), errs)

    # --- WP-BC: Strict Type Checking on Round History & Gate S2 History (R-115..R-119) ---

    def _make_failed_round1_store(self, root: pathlib.Path) -> tuple[pathlib.Path, dict[str, Any], pathlib.Path, pathlib.Path, Any]:
        stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
        out_dir = root / "bc_out"
        budget_p = root / "bc_budget.jsonl"

        def fail_r1(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
            resp = run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)
            if ctx["round_id"] == 1 and ctx["work_key"] == "P2_U01__C00_I_HIGH_D_OFF":
                resp["parsed"]["emotion_causal_leak"] = True
                resp["parsed"]["emotion_leak_note"] = "fail r1"
                resp["raw_text"] = json.dumps(resp["parsed"], ensure_ascii=False)
            return resp

        run_stage3a_96_v5.run_stage3a_round(
            mode="mock-run", round_id=1, revision="rev_1",
            stimulus_lock_path=stim_path, out_dir=out_dir, api_fn=fail_r1, budget_checkpoint_path=budget_p,
        )
        return stim_path, bundle, out_dir, budget_p, fail_r1

    def test_R115_state_round_history_round_id_bool_true_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, _, out_dir, budget_p, api_fn = self._make_failed_round1_store(root)
            state_p = out_dir / "stage3a_mock_run" / "stage3a_dev_state.json"
            st = json.loads(state_p.read_text(encoding="utf-8"))
            st["rounds"][0]["round_id"] = True
            state_p.write_bytes((json.dumps(st, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=2, revision="rev_2", revision_reason="r2",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=api_fn, budget_checkpoint_path=budget_p,
                )
            self.assertIn("ROUND_HISTORY_TYPE_ERROR:round_id", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 32)

    def test_R116_state_round_history_round_passed_int_zero_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, _, out_dir, budget_p, api_fn = self._make_failed_round1_store(root)
            state_p = out_dir / "stage3a_mock_run" / "stage3a_dev_state.json"
            st = json.loads(state_p.read_text(encoding="utf-8"))
            st["rounds"][0]["round_passed"] = 0
            state_p.write_bytes((json.dumps(st, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=2, revision="rev_2", revision_reason="r2",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=api_fn, budget_checkpoint_path=budget_p,
                )
            self.assertIn("ROUND_HISTORY_TYPE_ERROR:round_passed", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 32)

    def test_R117_state_round_history_works_fail_count_bool_true_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, _, out_dir, budget_p, api_fn = self._make_failed_round1_store(root)
            state_p = out_dir / "stage3a_mock_run" / "stage3a_dev_state.json"
            st = json.loads(state_p.read_text(encoding="utf-8"))
            st["rounds"][0]["works_fail_count"] = True
            state_p.write_bytes((json.dumps(st, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=2, revision="rev_2", revision_reason="r2",
                    stimulus_lock_path=stim_path, out_dir=out_dir, resume=True, api_fn=api_fn, budget_checkpoint_path=budget_p,
                )
            self.assertIn("ROUND_HISTORY_TYPE_ERROR:works_fail_count", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 32)

    def test_R118_gate_s2_history_works_pass_count_float_32_0_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            hist_doc = json.loads(hist_path.read_text(encoding="utf-8"))
            hist_doc["rounds"][0]["works_pass_count"] = 32.0
            hbytes = (json.dumps(hist_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            hist_path.write_bytes(hbytes)
            s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_doc["revision_history_sha256"] = hashlib.sha256(hbytes).hexdigest()
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            works_by_key = {w["work_key"]: w for w in bundle["works"]}
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path, stage3a_evidence_path=ev_path, revision_history_path=hist_path,
                require_live_production_evidence=True, works_by_key=works_by_key,
            )
            self.assertFalse(ok)
            self.assertTrue(any("ROUND_HISTORY_TYPE_ERROR:works_pass_count" in e for e in errs), errs)

    def test_R119_gate_s2_history_works_fail_count_bool_false_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            stim_path, bundle, _ = _write_synthetic_stimulus_lock(root, self.v3_protos)
            s2_path, _, ev_path, hist_path = _build_simulated_live_gate_s2_package(root, stim_path, bundle)
            hist_doc = json.loads(hist_path.read_text(encoding="utf-8"))
            hist_doc["rounds"][0]["works_fail_count"] = False
            hbytes = (json.dumps(hist_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            hist_path.write_bytes(hbytes)
            s2_doc = json.loads(s2_path.read_text(encoding="utf-8"))
            s2_doc["revision_history_sha256"] = hashlib.sha256(hbytes).hexdigest()
            s2_path.write_bytes((json.dumps(s2_doc, indent=2) + "\n").encode("utf-8"))
            works_by_key = {w["work_key"]: w for w in bundle["works"]}
            ok, _, errs = stimulus_builder_v5.verify_gate_s2_approval_manifest(
                manifest_path=s2_path, stage3a_evidence_path=ev_path, revision_history_path=hist_path,
                require_live_production_evidence=True, works_by_key=works_by_key,
            )
            self.assertFalse(ok)
            self.assertTrue(any("ROUND_HISTORY_TYPE_ERROR:works_fail_count" in e for e in errs), errs)

    # --- WP-BD: Independent Raw Response Hash Verification for INVALID/UNKNOWN (R-120..R-121) ---

    def test_R120_invalid_raw_response_tampered_alone_rejected_hash_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            ordered = run_stage3a_96_v5.build_round_interleaved_order(
                [f"{p}__{c}" for p in stage3a_gate_v5.EXPECTED_PROTOTYPES for c in stage3a_gate_v5.CONDITIONS], 1
            )
            wk_null = ordered[0]

            def api_fn(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                if ctx["work_key"] == wk_null:
                    return {"raw_text": "null", "parsed": None, "parse_error": "", "finish_reason": "STOP"}
                return run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)

            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 31, api_fn=api_fn, mode="mock-run")
            log_p = out_dir / "stage3a_mock_run" / "stage3a_log.jsonl"
            rows = run_stage3a_96_v5._read_jsonl(log_p)
            for r in rows:
                if r["work_key"] == wk_null:
                    r["raw_response"] = "tampered_invalid_raw_payload"
                    break
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError) as ctx:
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, max_api_calls=96, api_fn=api_fn, budget_checkpoint_path=budget_p,
                )
            self.assertIn("RAW_RESPONSE_SHA256_MISMATCH", str(ctx.exception))
            self.assertEqual(len(run_stage3a_96_v5._read_jsonl(budget_p)), 31)

    def test_R121_invalid_raw_response_preserved_and_repaired_resumes_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            ordered = run_stage3a_96_v5.build_round_interleaved_order(
                [f"{p}__{c}" for p in stage3a_gate_v5.EXPECTED_PROTOTYPES for c in stage3a_gate_v5.CONDITIONS], 1
            )
            wk_null = ordered[0]

            def api_fn(st: str, m: str, p: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
                if ctx["work_key"] == wk_null:
                    return {"raw_text": "null", "parsed": None, "parse_error": "", "finish_reason": "STOP"}
                return run_stage3a_96_v5.mock_stage3a_api_call(m, p, ctx)

            stim_path, bundle, out_dir, budget_p = self._run_round1_to_n(root, 31, api_fn=api_fn, mode="mock-run")
            log_p = out_dir / "stage3a_mock_run" / "stage3a_log.jsonl"
            orig_bytes = log_p.read_bytes()
            rows = run_stage3a_96_v5._read_jsonl(log_p)
            for r in rows:
                if r["work_key"] == wk_null:
                    r["raw_response"] = "tampered_invalid_raw_payload"
                    break
            log_p.write_bytes(("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode("utf-8"))
            with self.assertRaises(run_stage3a_96_v5.Stage3AGuardError):
                run_stage3a_96_v5.run_stage3a_round(
                    mode="mock-run", round_id=1, revision="rev_1",
                    stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                    out_dir=out_dir, resume=True, max_api_calls=96, api_fn=api_fn, budget_checkpoint_path=budget_p,
                )
            # Repair log back to original preserved INVALID raw_response and resume -> finishes remaining 1 slot cleanly
            log_p.write_bytes(orig_bytes)
            res = run_stage3a_96_v5.run_stage3a_round(
                mode="mock-run", round_id=1, revision="rev_1",
                stimulus_lock_path=stim_path, expected_stimulus_sha256=bundle["bundle_sha256"],
                out_dir=out_dir, resume=True, max_api_calls=96, api_fn=api_fn, budget_checkpoint_path=budget_p,
            )
            self.assertEqual(res["decision"], "GATE_S1_REVISION_REQUIRED")
            self.assertEqual(res["api_calls_made_this_run"], 1)
            self.assertEqual(res["total_attempted_slots"], 32)
            self.assertEqual(res["works_invalid_count"], 1)


if __name__ == "__main__":
    unittest.main()
