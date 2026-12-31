"""Unit & end-to-end tests for JC03_M2_EXPLICITNESS_FUNCTION_BOUNDARY_V1 pipeline."""

from __future__ import annotations

import itertools
import json
import pathlib
import sys
from typing import Any

import pytest

SCRIPT_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import run_jc03_m2_boundary as m2  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def _sample_blueprint() -> dict[str, Any]:
    return m2._mock_blueprint_call("JC03_M2_001", "E1", "R", False, 0, m2.DEFAULT_MODEL)["parsed"]


def _sample_valid_pair(bp: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    m0 = m2._mock_stimulus_edit_call(bp, "M0", m2.DEFAULT_MODEL)["parsed"]["turns"]
    m1 = m2._mock_stimulus_edit_call(bp, "M1", m2.DEFAULT_MODEL)["parsed"]["turns"]
    return m0, m1


def test_validate_m2_pair_accepts_valid_pair() -> None:
    bp = _sample_blueprint()
    m0, m1 = _sample_valid_pair(bp)
    res = m2.validate_m2_pair(bp, m0, m1)
    _expect(res["passed"] is True, f"Expected valid pair to pass, got: {res}")
    _expect(res["violations"] == [], f"Expected empty violations: {res['violations']}")
    _expect(res["metrics"]["total_char_sym_diff"] <= 0.05, "Total char diff should be <= 5%")
    _expect(res["metrics"]["spoken_char_sym_diff"] <= 0.05, "Spoken char diff should be <= 5%")
    _expect(res["metrics"]["editable_char_sym_diff"] <= 0.35, "Editable char diff should be <= 35%")


def test_validate_m2_pair_rejects_stage_direction_addition() -> None:
    bp = _sample_blueprint()
    m0, m1 = _sample_valid_pair(bp)
    eid = bp["editable_turn_ids"][0]
    m1[eid] = {"speaker": m1[eid]["speaker"], "text": "（沈黙）" + m1[eid]["text"]}
    res = m2.validate_m2_pair(bp, m0, m1)
    _expect(res["passed"] is False, "Expected stage direction addition to fail")
    _expect(
        any(v.startswith("STAGE_DIRECTION_MISMATCH") for v in res["violations"]),
        f"Expected STAGE_DIRECTION_MISMATCH, got: {res['violations']}",
    )


def test_validate_m2_pair_rejects_ellipsis_increase() -> None:
    bp = _sample_blueprint()
    m0, m1 = _sample_valid_pair(bp)
    eid = bp["editable_turn_ids"][0]
    m1[eid] = {"speaker": m1[eid]["speaker"], "text": m1[eid]["text"] + "…"}
    res = m2.validate_m2_pair(bp, m0, m1)
    _expect(res["passed"] is False, "Expected ellipsis increase in M1 to fail")
    _expect(
        any(v.startswith("ELLIPSIS_INCREASED_IN_M1") for v in res["violations"]),
        f"Expected ELLIPSIS_INCREASED_IN_M1, got: {res['violations']}",
    )


def test_validate_m2_pair_rejects_final_punchline_change() -> None:
    bp = _sample_blueprint()
    m0, m1 = _sample_valid_pair(bp)
    m1[-1] = {"speaker": m1[-1]["speaker"], "text": "別のオチに差し替えたよ！"}
    res = m2.validate_m2_pair(bp, m0, m1)
    _expect(res["passed"] is False, "Expected final punchline modification to fail")
    _expect(
        any(v.startswith("FINAL_PUNCHLINE_MODIFIED") for v in res["violations"]),
        f"Expected FINAL_PUNCHLINE_MODIFIED, got: {res['violations']}",
    )


def test_validate_m2_pair_rejects_spoken_body_diff_over_5pct() -> None:
    bp = _sample_blueprint()
    m0, m1 = _sample_valid_pair(bp)
    eid = bp["editable_turn_ids"][0]
    # Add 50 spoken characters to M0 editable turn so spoken diff exceeds 5%
    m0[eid] = {
        "speaker": m0[eid]["speaker"],
        "text": m0[eid]["text"] + "さらに長々と状況を細かく補足して順番に最初から全部言い直しているんだよ本当に困るね。",
    }
    res = m2.validate_m2_pair(bp, m0, m1)
    _expect(res["passed"] is False, "Expected spoken body diff > 5% to fail")
    _expect(
        any(v.startswith("SPOKEN_CHAR_SYM_DIFF_EXCEEDED") for v in res["violations"]),
        f"Expected SPOKEN_CHAR_SYM_DIFF_EXCEEDED, got: {res['violations']}",
    )


def test_validate_m2_pair_rejects_editable_turns_diff_over_35pct() -> None:
    bp = _sample_blueprint()
    m0, m1 = _sample_valid_pair(bp)
    # Shrink both editable turns in M1 sharply so editable diff > 35%
    for eid in bp["editable_turn_ids"]:
        orig = m1[eid]["text"]
        sd = "".join(m2.STAGE_DIR_RE.findall(orig))
        m1[eid] = {"speaker": m1[eid]["speaker"], "text": f"{sd}無理だろ。"}
    res = m2.validate_m2_pair(bp, m0, m1)
    _expect(res["passed"] is False, "Expected editable turns diff > 35% to fail")
    _expect(
        any(v.startswith("EDITABLE_CHAR_SYM_DIFF_EXCEEDED") for v in res["violations"]),
        f"Expected EDITABLE_CHAR_SYM_DIFF_EXCEEDED, got: {res['violations']}",
    )


def test_validate_m2_pair_rejects_forbidden_dialogue_words() -> None:
    bp = _sample_blueprint()
    m0, m1 = _sample_valid_pair(bp)
    eid = bp["editable_turn_ids"][0]
    m1[eid] = {"speaker": m1[eid]["speaker"], "text": m1[eid]["text"].replace("いや", "M1")}
    res = m2.validate_m2_pair(bp, m0, m1)
    _expect(res["passed"] is False, "Expected forbidden word M1 to fail")
    _expect(
        any(v.startswith("FORBIDDEN_DIALOGUE_WORD") for v in res["violations"]),
        f"Expected FORBIDDEN_DIALOGUE_WORD, got: {res['violations']}",
    )


def test_exact_sign_flip_math_comb_verification() -> None:
    test_vectors = [
        [0, 0, 0, 0],
        [2, 2, 1, -1, 0],
        [2, 2, 2, 2, 1, 1, -1, -2],
        [1, 1, 1, 1, 1, 1, 2, 2],
    ]
    for z_vals in test_vectors:
        got = m2.exact_sign_flip_p_two_sided(z_vals)
        nz = [abs(z) for z in z_vals if z != 0]
        obs = abs(sum(z_vals))
        if not nz:
            expected_p = 1.0
        else:
            extreme = 0
            total = 0
            for signs in itertools.product((-1, 1), repeat=len(nz)):
                total += 1
                if abs(sum(s * v for s, v in zip(signs, nz))) >= obs:
                    extreme += 1
            expected_p = extreme / total
            _expect(got["extreme_outcomes"] == extreme, f"Extreme count mismatch for {z_vals}")
            _expect(got["total_outcomes"] == total, f"Total outcomes mismatch for {z_vals}")
        _expect(
            abs(got["p_two_sided"] - expected_p) < 1e-12,
            f"p mismatch for {z_vals}: got={got['p_two_sided']}, expected={expected_p}",
        )


def test_end_to_end_dry_run_reserve_switch_zero_key_eval_and_chatgpt_analyze(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "m2_run"

    # 1. gen-blueprints (--dry-run)
    res_bp = m2.run_mode_gen_blueprints(out_root=out_root, dry_run=True, seed=20270101)
    _expect(res_bp["status"] == "PASS", f"gen-blueprints failed: {res_bp}")
    _expect(res_bp["count"] == 40, f"Expected 40 blueprints, got {res_bp['count']}")
    _expect(res_bp["primary_count"] == 32 and res_bp["reserve_count"] == 8, "Expected 32 primary + 8 reserve")

    # 2. gen-stimuli with forced failure + repair failure on JC03_M2_001 -> automatic reserve switch!
    def _stim_api_with_forced_reserve(
        mode: str,
        slot_id: str,
        prompt: str,
        model: str,
        bp: dict[str, Any],
        condition: str,
        repair_violations: list[str] | None,
    ) -> dict[str, Any]:
        res = m2._mock_stimulus_edit_call(bp, condition, model, repair_violations=repair_violations)
        if bp["prototype_id"] == "JC03_M2_001" and condition == "M1":
            # Force stage-direction violation on both initial and repair_1 to trigger reserve switch
            eid = bp["editable_turn_ids"][0]
            res["parsed"]["turns"][eid]["text"] = "（強制違反ト書き）" + res["parsed"]["turns"][eid]["text"]
        return res

    res_stim = m2.run_mode_gen_stimuli(
        out_root=out_root,
        dry_run=True,
        seed=20270101,
        max_repair_budget=16,
        api_fn=_stim_api_with_forced_reserve,
    )
    _expect(res_stim["status"] == "PASS", f"gen-stimuli failed: {res_stim}")
    _expect(res_stim["accepted_count"] == 32, f"Expected 32 accepted stimuli, got {res_stim['accepted_count']}")
    _expect(res_stim["reserve_switches"] == 1, f"Expected 1 reserve switch, got {res_stim['reserve_switches']}")
    _expect(
        res_stim["repair_reserve_calls_used"] == 3,
        f"Expected 3 shared repair/reserve calls (1 repair + 2 reserve), got {res_stim['repair_reserve_calls_used']}",
    )

    audit_doc = json.loads((out_root / "PRIVATE_SOURCE" / "generation_audit.json").read_text(encoding="utf-8"))
    first_entry = audit_doc["entries"][0]
    _expect(first_entry["used_reserve"] is True, "Expected first primary prototype to switch to reserve")
    _expect(first_entry["final_prototype_id"] == "JC03_M2_005", f"Expected E1/R reserve JC03_M2_005, got {first_entry}")
    _expect(len(first_entry["attempts"]) == 3, f"Expected 3 attempts logged (init, repair_1, reserve), got {len(first_entry['attempts'])}")

    # Verify PUBLIC_BLIND ChatGPT AB-only & BA-only files exist and pass zero-leak check
    ab_md = (out_root / "PUBLIC_BLIND" / "chatgpt_blind_pack_AB_only.md").read_text(encoding="utf-8")
    ba_md = (out_root / "PUBLIC_BLIND" / "chatgpt_blind_pack_BA_only.md").read_text(encoding="utf-8")
    pack_doc = json.loads((out_root / "PUBLIC_BLIND" / "blind_pack_m2.json").read_text(encoding="utf-8"))
    leak_ok, leak_errs = m2.validate_public_blind_zero_leak(pack_doc=pack_doc, markdown_texts=[ab_md, ba_md])
    _expect(leak_ok, f"PUBLIC_BLIND leak detected: {leak_errs}")
    _expect("## M2P_01 (AB)" in ab_md and "## M2P_32 (AB)" in ab_md, "AB markdown missing pairs")
    _expect("## M2P_01 (BA)" in ba_md and "## M2P_32 (BA)" in ba_md, "BA markdown missing pairs")

    # 3. qualify (16 slots)
    res_qual = m2.run_mode_qualify(out_root=out_root, dry_run=True, seed=20270101)
    _expect(res_qual["total_slots"] == 16, f"Expected 16 qualification slots, got {res_qual['total_slots']}")
    _expect(res_qual["identical_tie_count"] == 4, f"Expected 4/4 identical TIE, got {res_qual}")
    _expect(res_qual["orthography_tie_count"] >= 3, f"Expected >=3/4 orthography TIE, got {res_qual}")
    _expect(res_qual["broken_comprehension_pass_count"] >= 7, f"Expected >=7/8 broken pass, got {res_qual}")
    _expect(res_qual["qualification_passed"] is True, f"Expected qualification_passed True: {res_qual}")

    # 4. eval (64 slots) with assignment_key_private.json temporarily REMOVED to prove zero key access!
    key_path = out_root / "PRIVATE_KEY" / "assignment_key_private.json"
    key_backup = key_path.read_bytes()
    key_path.unlink()
    try:
        res_eval = m2.run_mode_eval(out_root=out_root, dry_run=True, seed=20270101)
    finally:
        key_path.write_bytes(key_backup)

    _expect(res_eval["status"] == "PASS", f"eval failed: {res_eval}")
    _expect(res_eval["completed_slots"] == 64, f"Expected 64 completed slots, got {res_eval['completed_slots']}")
    _expect(res_eval["ab_first_prototypes"] == 16 and res_eval["ba_first_prototypes"] == 16, f"Unbalanced first order: {res_eval}")
    _expect("Delta_pref" not in res_eval and "M1" not in json.dumps(res_eval), "eval output must not leak outcomes")

    # 5. Unblinding guard check: truncate 1 line -> must fail
    eval_log_path = out_root / "PRIVATE_KEY" / "eval_log_gemini_private.jsonl"
    orig_log_bytes = eval_log_path.read_bytes()
    lines = orig_log_bytes.decode("utf-8").splitlines()
    eval_log_path.write_bytes(("\n".join(lines[:-1]) + "\n").encode("utf-8"))
    with pytest.raises(m2.ManzaiM2GuardError, match="UNBLINDING_GUARD_INCOMPLETE_SLOTS"):
        m2.run_mode_analyze(out_root=out_root, bootstrap_reps=500, seed=20270101)
    eval_log_path.write_bytes(orig_log_bytes)

    # 6. Build ChatGPT AB-only & BA-only JSONs (32 pairs each) and run analyze
    cg_ab_items: list[dict[str, Any]] = []
    cg_ba_items: list[dict[str, Any]] = []
    for p in pack_doc["pairs"]:
        pid = p["pair_id"]
        ab_mock = m2._mock_m2_eval_call(pid, p["script_A"], p["script_B"], "chatgpt-mock")["parsed"]
        ba_mock = m2._mock_m2_eval_call(pid, p["script_B"], p["script_A"], "chatgpt-mock")["parsed"]
        cg_ab_items.append({"pair_id": pid, "presentation_order": "AB", **ab_mock})
        cg_ba_items.append({"pair_id": pid, "presentation_order": "BA", **ba_mock})

    cg_ab_path = tmp_path / "chatgpt_ab.json"
    cg_ba_path = tmp_path / "chatgpt_ba.json"
    cg_ab_path.write_bytes(json.dumps({"presentation_order": "AB", "evaluations": cg_ab_items}, ensure_ascii=False).encode("utf-8"))
    cg_ba_path.write_bytes(json.dumps({"presentation_order": "BA", "evaluations": cg_ba_items}, ensure_ascii=False).encode("utf-8"))

    res_an = m2.run_mode_analyze(
        out_root=out_root,
        bootstrap_reps=2000,
        seed=20270101,
        chatgpt_ab_json=cg_ab_path,
        chatgpt_ba_json=cg_ba_path,
    )
    _expect(res_an["status"] == "PASS", f"analyze failed: {res_an}")
    _expect(res_an["gemini_verdict"] == "Level 3", f"Expected Level 3 on dry-run mock, got {res_an}")
    _expect(res_an["chatgpt_verdict"] == "Level 3", f"Expected ChatGPT Level 3, got {res_an}")

    analysis_doc = json.loads((out_root / "PRIVATE_KEY" / "m2_analysis_private.json").read_text(encoding="utf-8"))
    gem = analysis_doc["gemini"]
    _expect(gem["rf_decomposition"]["n_R"] == 16 and gem["rf_decomposition"]["n_F"] == 16, "Expected 16 R and 16 F")
    _expect(
        abs(
            gem["rf_decomposition"]["Interaction_RF"]
            - (gem["rf_decomposition"]["Delta_R"] - gem["rf_decomposition"]["Delta_F"])
        )
        < 1e-12,
        "Interaction_RF must equal Delta_R - Delta_F",
    )
    _expect(
        sum(gem["position_and_robustness"]["ab_ba_6state_counts"].values()) == 32,
        "AB/BA 6-state counts must sum to 32",
    )
    _expect(
        analysis_doc["cross_family_agreement"]["exact_directional_agreement_rate"] == 1.0,
        f"Expected 1.0 cross-family directional agreement, got {analysis_doc['cross_family_agreement']}",
    )

    # Verify public report contains ZERO script dialogue lines
    report_md = (out_root / "PUBLIC_BLIND" / "m2_final_report_public.md").read_text(encoding="utf-8")
    _expect("この前ね、" not in report_md and "A: " not in report_md, "Public report must not contain script text")


def test_level_verdict_boundaries() -> None:
    # Build synthetic 32-prototype assignment key (balanced 16 A=M1 / 16 A=M0)
    key_entries: dict[str, dict[str, Any]] = {}
    for idx in range(32):
        pid = f"M2P_{idx + 1:02d}"
        eng = m2.ENGINES[idx // 8]
        fn = "R" if (idx % 8) < 4 else "F"
        a_cond = "M1" if idx % 2 == 0 else "M0"
        b_cond = "M0" if a_cond == "M1" else "M1"
        key_entries[pid] = {
            "pair_id": pid,
            "prototype_id": f"JC03_M2_{idx + 1:03d}",
            "engine_primary": eng,
            "explanation_function": fn,
            "A_condition": a_cond,
            "B_condition": b_cond,
        }

    def _make_records(m1_win_prototypes: int, comp_m1: int = 6, comp_m0: int = 6) -> list[dict[str, Any]]:
        recs: list[dict[str, Any]] = []
        for idx, pid in enumerate(sorted(key_entries.keys())):
            ki = key_entries[pid]
            prefer_m1 = idx < m1_win_prototypes
            for ord_ in ("AB", "BA"):
                shown_a = ki["A_condition"] if ord_ == "AB" else ki["B_condition"]
                if prefer_m1:
                    pref = "A" if shown_a == "M1" else "B"
                else:
                    pref = "TIE"
                ca = comp_m1 if shown_a == "M1" else comp_m0
                cb = comp_m0 if shown_a == "M1" else comp_m1
                recs.append(
                    {
                        "pair_id": pid,
                        "presentation_order": ord_,
                        "result": {
                            "preference": pref,
                            "comprehension_A": ca,
                            "comprehension_B": cb,
                            "naturalness_A": 6,
                            "naturalness_B": 5,
                            "peak_strength_A": 6,
                            "peak_strength_B": 5,
                            "reason": "test",
                        },
                    }
                )
        return recs

    # 12/32 M1 wins + 20/32 TIE -> Delta_pref = 0.375 >= 0.25, pos_cons = 32/32, p = 2/2^12 < 0.05 -> Level 3
    s3 = m2._analyze_evaluator_records(_make_records(12), key_entries, bootstrap_reps=200, seed=1, constraint_violations=0)
    _expect(s3["verdict"]["level"] == "Level 3", f"Expected Level 3, got {s3['verdict']}")

    # Same 12/32 M1 wins, but constraint_violations = 1 -> Level 0
    s0_cv = m2._analyze_evaluator_records(_make_records(12), key_entries, bootstrap_reps=200, seed=1, constraint_violations=1)
    _expect(s0_cv["verdict"]["level"] == "Level 0", f"Expected Level 0 when constraint_violations>0, got {s0_cv['verdict']}")

    # 4/32 M1 wins -> Delta_pref = 0.125 (< 0.25) -> Level 1
    s1 = m2._analyze_evaluator_records(_make_records(4), key_entries, bootstrap_reps=200, seed=1, constraint_violations=0)
    _expect(s1["verdict"]["level"] == "Level 1", f"Expected Level 1, got {s1['verdict']}")

    # 0/32 M1 wins (all TIE) -> Delta_pref = 0.0 -> Level 0
    s0 = m2._analyze_evaluator_records(_make_records(0), key_entries, bootstrap_reps=200, seed=1, constraint_violations=0)
    _expect(s0["verdict"]["level"] == "Level 0", f"Expected Level 0, got {s0['verdict']}")


def test_cli_entrypoint_smoke(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "cli_smoke"
    for argv in (
        ["--mode", "gen-blueprints", "--out-root", str(out_root), "--dry-run"],
        ["--mode", "gen-stimuli", "--out-root", str(out_root), "--dry-run"],
        ["--mode", "qualify", "--out-root", str(out_root), "--dry-run"],
        ["--mode", "eval", "--out-root", str(out_root), "--dry-run"],
        ["--mode", "analyze", "--out-root", str(out_root), "--bootstrap-reps", "500"],
    ):
        rc = m2.main(argv)
        _expect(rc == 0, f"CLI failed for {argv}: rc={rc}")


def test_gen_blueprints_pilot_overlap_auto_regenerates_and_passes(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "bp_overlap_retry"
    attempts_for_001 = 0
    seen_prompts_for_001: list[str] = []

    def _mock_api(mode: str, slot_id: str, prompt: str, model: str) -> dict[str, Any]:
        nonlocal attempts_for_001
        pid = slot_id.split("__")[0].replace("BP_", "")
        seq_idx = int(pid.split("_")[-1]) - 1
        eng = m2.ENGINES[seq_idx // 10]
        fn = m2.EXPLANATION_FUNCTIONS[(seq_idx % 10) // 5]
        is_res = (seq_idx % 5) == 4
        res = m2._mock_blueprint_call(pid, eng, fn, is_res, seq_idx, model)
        if pid == "JC03_M2_001":
            attempts_for_001 += 1
            seen_prompts_for_001.append(prompt)
            if attempts_for_001 == 1:
                # 1st attempt intentionally returns a forbidden pilot theme
                res["parsed"]["premise_family_id"] = "pilot_supermarket_self_checkout"
        return res

    res_bp = m2.run_mode_gen_blueprints(
        out_root=out_root,
        dry_run=True,
        seed=20270101,
        max_bp_retries=12,
        api_fn=_mock_api,
    )
    _expect(res_bp["status"] == "PASS", f"Expected PASS after auto-regeneration, got: {res_bp}")
    _expect(res_bp["count"] == 40, f"Expected 40 blueprints, got {res_bp['count']}")
    _expect(res_bp["bp_retries_used"] == 1, f"Expected 1 bp retry used, got {res_bp['bp_retries_used']}")
    _expect(attempts_for_001 == 2, f"Expected 2 attempts for JC03_M2_001, got {attempts_for_001}")
    _expect(
        "pilot_supermarket_self_checkout" in seen_prompts_for_001[0],
        "1st prompt must explicitly list pilot_supermarket_self_checkout as forbidden",
    )
    _expect(
        "PILOT_THEME_OVERLAP:pilot_supermarket_self_checkout" in seen_prompts_for_001[1],
        "2nd prompt must include overlap violation feedback",
    )

    budget_rows = m2._read_jsonl(out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl")
    overlap_rows = [r for r in budget_rows if r.get("is_repair_or_overlap_retry") is True]
    _expect(len(overlap_rows) == 1, f"Expected 1 is_repair_or_overlap_retry budget entry, got {overlap_rows}")

    progress_rows = m2._read_jsonl(out_root / "PRIVATE_SOURCE" / "blueprints_40_progress.jsonl")
    _expect(len(progress_rows) == 40, f"Expected 40 lines in blueprints_40_progress.jsonl, got {len(progress_rows)}")


def test_gen_blueprints_progress_jsonl_resume_skips_completed(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "bp_resume"
    zones = m2.prepare_three_zones(out_root)
    progress_path = zones["PRIVATE_SOURCE"] / "blueprints_40_progress.jsonl"
    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"

    # Pre-populate first 10 blueprints in progress JSONL & base budget log
    pre_families: list[str] = []
    for seq_idx in range(10):
        pid = f"JC03_M2_{seq_idx + 1:03d}"
        eng = m2.ENGINES[seq_idx // 10]
        fn = m2.EXPLANATION_FUNCTIONS[(seq_idx % 10) // 5]
        is_res = (seq_idx % 5) == 4
        bp = m2._mock_blueprint_call(pid, eng, fn, is_res, seq_idx, m2.DEFAULT_MODEL)["parsed"]
        pre_families.append(bp["premise_family_id"])
        m2._append_jsonl_lf(progress_path, bp)
        m2.reserve_budget_slot(
            budget_path=budget_path,
            mode="gen-blueprints",
            slot_id=f"BP_{pid}",
            model_requested=m2.DEFAULT_MODEL,
            base_cap=40,
            budget_pool="base",
        )

    called_slots: list[str] = []
    first_resumed_prompt: list[str] = []

    def _tracking_api(mode: str, slot_id: str, prompt: str, model: str) -> dict[str, Any]:
        called_slots.append(slot_id)
        if not first_resumed_prompt:
            first_resumed_prompt.append(prompt)
        pid = slot_id.split("__")[0].replace("BP_", "")
        seq_idx = int(pid.split("_")[-1]) - 1
        eng = m2.ENGINES[seq_idx // 10]
        fn = m2.EXPLANATION_FUNCTIONS[(seq_idx % 10) // 5]
        is_res = (seq_idx % 5) == 4
        return m2._mock_blueprint_call(pid, eng, fn, is_res, seq_idx, model)

    res_bp = m2.run_mode_gen_blueprints(
        out_root=out_root,
        dry_run=True,
        seed=20270101,
        api_fn=_tracking_api,
    )
    _expect(res_bp["status"] == "PASS", f"Resumed gen-blueprints failed: {res_bp}")
    _expect(res_bp["resumed_skipped"] == 10, f"Expected 10 skipped on resume, got {res_bp['resumed_skipped']}")
    _expect(len(called_slots) == 30, f"Expected only 30 new API calls, got {len(called_slots)}")
    _expect(
        all(not s.startswith(f"BP_JC03_M2_{i:03d}") for i in range(1, 11) for s in called_slots),
        f"Completed prototypes must not be regenerated: {called_slots[:5]}",
    )
    _expect(
        pre_families[0] in first_resumed_prompt[0] and pre_families[-1] in first_resumed_prompt[0],
        "Resumed prompt must include already-generated premise_family_ids as forbidden",
    )

    final_doc = json.loads((zones["PRIVATE_SOURCE"] / "blueprints_40.json").read_text(encoding="utf-8"))
    _expect(final_doc["count"] == 40, f"Expected 40 blueprints in final JSON, got {final_doc['count']}")
    _expect(
        len(m2._read_jsonl(progress_path)) == 40,
        "Expected 40 lines in blueprints_40_progress.jsonl after resume",
    )
