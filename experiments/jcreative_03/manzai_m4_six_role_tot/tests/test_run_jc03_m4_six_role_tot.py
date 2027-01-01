"""Unit & end-to-end tests for JC03_M4_SIX_ROLE_TOT_MANZAI_V1 pipeline."""

from __future__ import annotations

import copy
import json
import pathlib
import sys
from typing import Any

import pytest

SCRIPT_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import run_jc03_m4_six_role_tot as m4  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def _sample_bp() -> dict[str, Any]:
    return m4._mock_m4_blueprint_call("JC03_M4_001", "E1", "O1", False, 0, m4.DEFAULT_MODEL)["parsed"]


def _sample_g3_payload(bp: dict[str, Any]) -> dict[str, Any]:
    return m4._mock_m4_revision_call(bp, "G3", m4.DEFAULT_MODEL)["parsed"]


def test_01_prompt_parity_rejects_unauthorized_diff() -> None:
    bp = _sample_bp()
    vo = m4.build_view_order_for_prototype(bp["prototype_id"], seed=20270101)
    b_g0 = m4.build_revision_prompt_blocks(bp, "G0", vo)
    b_g3 = m4.build_revision_prompt_blocks(bp, "G3", vo)
    b_g5 = m4.build_revision_prompt_blocks(bp, "G5", vo)

    ok_res = m4.validate_g3_g5_prompt_parity(b_g3, b_g5, vo, vo, vo, blocks_g0=b_g0)
    _expect(ok_res["passed"] is True, "Clean G3/G5 prompts must pass parity audit")
    _expect(ok_res["differing_blocks"] == ["ROLE_ASSIGNMENT"], f"Only ROLE_ASSIGNMENT may differ: {ok_res}")

    # Inject unauthorized diff into SELECTION_RULE
    bad_g3 = dict(b_g3)
    bad_g3["SELECTION_RULE"] = bad_g3["SELECTION_RULE"] + "\n追加の秘密ルール。"
    with pytest.raises(m4.ManzaiM4GuardError, match="UNAUTHORIZED_PROMPT_DIFF_IN_BLOCK:SELECTION_RULE"):
        m4.validate_g3_g5_prompt_parity(bad_g3, b_g5, vo, vo, vo, blocks_g0=b_g0)

    # Mismatched view order must also fail
    with pytest.raises(m4.ManzaiM4GuardError, match="VIEW_ORDER_MISMATCH"):
        m4.validate_g3_g5_prompt_parity(b_g3, b_g5, vo, vo, list(reversed(vo)), blocks_g0=b_g0)


@pytest.mark.parametrize("bad_word", ["説明を削れ", "説明抑制", "M2", "全会一致", "M-1審査員"])
def test_02_prompt_parity_rejects_forbidden_words(bad_word: str) -> None:
    bp = _sample_bp()
    vo = m4.build_view_order_for_prototype(bp["prototype_id"], seed=20270101)
    b_g3 = m4.build_revision_prompt_blocks(bp, "G3", vo)
    b_g5 = m4.build_revision_prompt_blocks(bp, "G5", vo)
    b_g3["ROLE_ASSIGNMENT"] = b_g3["ROLE_ASSIGNMENT"] + f"\n注意: {bad_word}"
    with pytest.raises(m4.ManzaiM4GuardError, match="FORBIDDEN_PROMPT_WORD"):
        m4.validate_g3_g5_prompt_parity(b_g3, b_g5, vo, vo, vo)


def test_03_validate_revision_rejects_candidate_count_2_or_4() -> None:
    bp = _sample_bp()
    p2 = _sample_g3_payload(bp)
    p2["candidate_edits"] = p2["candidate_edits"][:2]
    r2 = m4.validate_m4_revision(bp, "G3", p2)
    _expect(r2["passed"] is False, "2 candidates must FAIL")
    _expect(any("INVALID_CANDIDATE_COUNT:2" in v for v in r2["violations"]), f"Unexpected violations: {r2['violations']}")

    p4 = _sample_g3_payload(bp)
    p4["candidate_edits"].append({"candidate_id": "C4", "edits": p4["candidate_edits"][0]["edits"]})
    r4 = m4.validate_m4_revision(bp, "G3", p4)
    _expect(r4["passed"] is False, "4 candidates must FAIL")
    _expect(any("INVALID_CANDIDATE_COUNT:4" in v for v in r4["violations"]), f"Unexpected violations: {r4['violations']}")


def test_04_validate_revision_rejects_missing_rating_view() -> None:
    bp = _sample_bp()
    p = _sample_g3_payload(bp)
    del p["candidate_ratings"]["V6"]
    r = m4.validate_m4_revision(bp, "G3", p)
    _expect(r["passed"] is False, "Missing rating view V6 must FAIL")
    _expect(any("MISSING_RATING_VIEWS" in v for v in r["violations"]), f"Unexpected violations: {r['violations']}")


def test_05_validate_revision_rejects_fixed_turn_and_final_punchline_change() -> None:
    bp = _sample_bp()
    p_fixed = _sample_g3_payload(bp)
    p_fixed["final_edits"].append({"turn_index": 0, "text": "冒頭を書き換えたよ。"})
    r_fixed = m4.validate_m4_revision(bp, "G3", p_fixed)
    _expect(r_fixed["passed"] is False, "Editing fixed non-editable turn must FAIL")
    _expect(any("NON_EDITABLE_TURN_MODIFIED" in v for v in r_fixed["violations"]), f"Got: {r_fixed['violations']}")

    p_last = _sample_g3_payload(bp)
    p_last["final_edits"].append({"turn_index": len(bp["turns"]) - 1, "text": "オチを勝手に変更したよ！"})
    r_last = m4.validate_m4_revision(bp, "G3", p_last)
    _expect(r_last["passed"] is False, "Editing final punchline must FAIL")
    _expect(any("FINAL_PUNCHLINE_EDIT_ATTEMPTED" in v for v in r_last["violations"]), f"Got: {r_last['violations']}")


def test_06_validate_revision_rejects_length_over_2_5pct_and_stage_direction_add() -> None:
    bp = _sample_bp()
    p_len = _sample_g3_payload(bp)
    p_len["final_edits"][0]["text"] = p_len["final_edits"][0]["text"] + "長すぎる追加説明をどんどん書き足して二点五パーセントを大きく超えさせる。"
    r_len = m4.validate_m4_revision(bp, "G3", p_len)
    _expect(r_len["passed"] is False, "Total chars > Base +2.5% must FAIL")
    _expect(any("TOTAL_CHARS_OUT_OF_BAND" in v for v in r_len["violations"]), f"Got: {r_len['violations']}")

    p_sd = _sample_g3_payload(bp)
    p_sd["final_edits"][0]["text"] = "（間）" + p_sd["final_edits"][0]["text"][3:]
    r_sd = m4.validate_m4_revision(bp, "G3", p_sd)
    _expect(r_sd["passed"] is False, "Adding stage direction must FAIL")
    _expect(any("STAGE_DIRECTION_MISMATCH" in v for v in r_sd["violations"]), f"Got: {r_sd['violations']}")


def test_07_accepts_zero_change_unchanged_and_identical_g3_g5() -> None:
    bp = _sample_bp()
    eids = sorted(bp["editable_turn_ids"])
    unchanged_edits = [{"turn_index": i, "text": bp["turns"][i]["text"]} for i in eids]
    payload = _sample_g3_payload(bp)
    payload["selection_type"] = "UNCHANGED"
    payload["selected_candidate_ids"] = []
    payload["final_edits"] = unchanged_edits

    r_g3 = m4.validate_m4_revision(bp, "G3", payload)
    r_g5 = m4.validate_m4_revision(bp, "G5", copy.deepcopy(payload))
    _expect(r_g3["passed"] is True and r_g3["metrics"]["is_unchanged"] is True, f"0-change G3 must PASS: {r_g3}")
    _expect(r_g5["passed"] is True and r_g5["metrics"]["is_unchanged"] is True, f"0-change G5 must PASS: {r_g5}")
    _expect(r_g3["revised_turns"] == r_g5["revised_turns"], "Identical G3/G5 revised_turns must both be accepted")


def test_08_separates_stable_tie_position_flip_and_utj_missing() -> None:
    key_entries = {
        "P01": {"pair_id": "P01", "prototype_id": "JC03_M4_001", "engine_primary": "E1", "A_condition": "G3", "B_condition": "G5"},
        "P02": {"pair_id": "P02", "prototype_id": "JC03_M4_002", "engine_primary": "E2", "A_condition": "G3", "B_condition": "G5"},
        "P03": {"pair_id": "P03", "prototype_id": "JC03_M4_003", "engine_primary": "E3", "A_condition": "G3", "B_condition": "G5"},
    }

    def _rec(pid: str, ord_: str, pref: str) -> dict[str, Any]:
        return {
            "pair_id": pid,
            "presentation_order": ord_,
            "result": {
                "preference": pref,
                "comprehension_A": 6,
                "comprehension_B": 6,
                "naturalness_A": 6,
                "naturalness_B": 6,
                "peak_strength_A": 6,
                "peak_strength_B": 6,
                "reason": "ok",
            },
        }

    records = [
        # P01: TIE/TIE (stable TIE)
        _rec("P01", "AB", "TIE"),
        _rec("P01", "BA", "TIE"),
        # P02: A in AB (=G3) and A in BA (=G5) -> G3/G5 position flip!
        _rec("P02", "AB", "A"),
        _rec("P02", "BA", "A"),
        # P03: UNABLE_TO_JUDGE in BA -> UTJ_MISSING (separated from valid denominator)
        _rec("P03", "AB", "A"),
        _rec("P03", "BA", "UNABLE_TO_JUDGE"),
    ]
    res = m4.evaluate_comparison_records(records, key_entries, "G3", "G5", bootstrap_reps=200, seed=1)
    st = res["ab_ba_6state_counts"]
    _expect(st["TIE/TIE"] == 1, f"Expected 1 stable TIE/TIE: {st}")
    _expect(st["G3/G5"] == 1, f"Expected 1 position-flip G3/G5: {st}")
    _expect(st["UTJ_MISSING"] == 1, f"Expected 1 UTJ_MISSING: {st}")
    _expect(res["n_prototypes_valid"] == 2 and res["n_prototypes_utj_missing"] == 1, f"UTJ must be excluded from valid N: {res}")


def test_09_duplicate_slot_fails_and_public_blind_zero_leak() -> None:
    key_entries = {"P01": {"pair_id": "P01", "prototype_id": "JC03_M4_001", "engine_primary": "E1", "A_condition": "G3", "B_condition": "G5"}}
    dup_rec = {
        "pair_id": "P01",
        "presentation_order": "AB",
        "result": {"preference": "A", "comprehension_A": 6, "comprehension_B": 5, "naturalness_A": 6, "naturalness_B": 5, "peak_strength_A": 6, "peak_strength_B": 5, "reason": "ok"},
    }
    with pytest.raises(m4.ManzaiM4GuardError, match="DUPLICATE_EVAL_SLOT"):
        m4.evaluate_comparison_records([dup_rec, dup_rec], key_entries, "G3", "G5", bootstrap_reps=100, seed=1)

    ok_clean, errs_clean = m4.validate_public_blind_zero_leak(
        json_docs=[{"pairs": [{"pair_id": "M4P_01", "script_A": "A: こんにちは", "script_B": "A: こんばんは"}]}],
        markdown_texts=["# ブラインド評価パック\n## CGAB_01 (AB)"],
    )
    _expect(ok_clean and not errs_clean, f"Clean public pack should pass: {errs_clean}")

    ok_leak, errs_leak = m4.validate_public_blind_zero_leak(
        json_docs=[{"pairs": [{"pair_id": "M4P_01", "script_A": "G3案です", "script_B": "Expert A"}]}],
        markdown_texts=["M2 の説明抑制テスト"],
    )
    _expect(not ok_leak and len(errs_leak) >= 3, f"Leak must be detected: {errs_leak}")


def test_10_exact_sign_flip_all_zero_and_all_32_same_direction() -> None:
    r_zero = m4.exact_sign_flip_p_two_sided([0] * 32)
    _expect(r_zero["p_two_sided"] == 1.0, f"All-zero z_i must yield p=1.0, got {r_zero}")

    r_pos = m4.exact_sign_flip_p_two_sided([2] * 32)
    expected_p = 2.0 / (1 << 32)
    _expect(abs(r_pos["p_two_sided"] - expected_p) < 1e-18, f"All +2 must yield 2/2^32, got {r_pos}")
    _expect(r_pos["extreme_outcomes"] == 2 and r_pos["total_outcomes"] == (1 << 32), f"Unexpected counts: {r_pos}")

    r_neg = m4.exact_sign_flip_p_two_sided([-2] * 32)
    _expect(abs(r_neg["p_two_sided"] - expected_p) < 1e-18, f"All -2 must yield 2/2^32, got {r_neg}")


def test_11_two_sided_symmetric_level_verdict_both_directions() -> None:
    base_adv = {
        "Delta_pref": 0.50,
        "sum_z": 32,
        "exact_sign_flip": {"p_two_sided": 0.0001},
        "position_consistency_count": 30,
        "lopo": {"min": 0.45, "max": 0.52, "all_same_sign": True},
    }
    v_adv = m4.compute_symmetric_level_verdict(base_adv, integrity_pass=True)
    _expect(v_adv["level"] == 3 and v_adv["label"] == "STATISTICALLY_SUPPORTED_G3_ADVANTAGE", f"Got: {v_adv}")

    base_dis = {
        "Delta_pref": -0.50,
        "sum_z": -32,
        "exact_sign_flip": {"p_two_sided": 0.0001},
        "position_consistency_count": 30,
        "lopo": {"min": -0.52, "max": -0.45, "all_same_sign": True},
    }
    v_dis = m4.compute_symmetric_level_verdict(base_dis, integrity_pass=True)
    _expect(v_dis["level"] == 3 and v_dis["label"] == "STATISTICALLY_SUPPORTED_G3_DISADVANTAGE", f"Got: {v_dis}")

    base_zero = {
        "Delta_pref": 0.0,
        "sum_z": 0,
        "exact_sign_flip": {"p_two_sided": 1.0},
        "position_consistency_count": 32,
        "lopo": {"min": 0.0, "max": 0.0, "all_same_sign": False},
    }
    v_zero = m4.compute_symmetric_level_verdict(base_zero, integrity_pass=True)
    _expect(v_zero["level"] == 0 and v_zero["label"] == "NO_NET_PREFERENCE_DIRECTION", f"Got: {v_zero}")


def test_12_eval_diag_budget_branching_16_8_0(tmp_path: pathlib.Path) -> None:
    def _prep_diag_root(name: str, existing_budget_count: int) -> pathlib.Path:
        root = tmp_path / name
        zones = m4.prepare_three_zones(root)
        block_a = [{"pair_id": f"M4DA_{i:02d}", "script_A": "A: やあ！\nB: うん！", "script_B": "A: やあ。\nB: うん。"} for i in range(1, 9)]
        block_b = [{"pair_id": f"M4DB_{i:02d}", "script_A": "A: やあ！\nB: うん！", "script_B": "A: やあ。\nB: うん。"} for i in range(1, 9)]
        m4._write_json_lf(
            zones["PUBLIC_BLIND"] / "blind_pack_m4_diag.json",
            {"schema_version": "PUBLIC_BLIND_DIAG_PACK_V1", "block_a_count": 8, "block_b_count": 8, "block_a_pairs": block_a, "block_b_pairs": block_b},
        )
        bpath = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
        for i in range(existing_budget_count):
            m4._append_jsonl_lf(bpath, {"seq": i + 1, "mode": "eval-core", "slot_id": f"S_{i}", "budget_pool": "base"})
        return root

    # Branch 1: remaining = 300 - 260 = 40 >= 32 -> 16 prototypes (32 slots)
    r16 = m4.run_mode_eval_diag(_prep_diag_root("diag16", 260), max_budget_total=300, dry_run=True)
    _expect(r16["branch"] == "BLOCK_A_AND_B_16" and r16["prototypes_executed"] == 16 and r16["completed_slots"] == 32, f"Got: {r16}")

    # Branch 2: remaining = 300 - 280 = 20 (16..31) -> Block A only: 8 prototypes (16 slots)
    r8 = m4.run_mode_eval_diag(_prep_diag_root("diag8", 280), max_budget_total=300, dry_run=True)
    _expect(r8["branch"] == "BLOCK_A_ONLY_8" and r8["prototypes_executed"] == 8 and r8["completed_slots"] == 16, f"Got: {r8}")

    # Branch 3: remaining = 300 - 290 = 10 (< 16) -> 0 prototypes (SKIPPED)
    r0 = m4.run_mode_eval_diag(_prep_diag_root("diag0", 290), max_budget_total=300, dry_run=True)
    _expect(r0["branch"] == "SKIPPED_INSUFFICIENT_BUDGET_0" and r0["prototypes_executed"] == 0 and r0["status"] == "SKIPPED", f"Got: {r0}")


def test_13_end_to_end_dry_run_all_modes_zero_key_eval_chatgpt_and_10_jsons(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "m4_e2e"

    # 1. gen-blueprints
    r_bp = m4.run_mode_gen_blueprints(out_root=out_root, dry_run=True, seed=20270101)
    _expect(r_bp["status"] == "PASS" and r_bp["count"] == 36, f"gen-blueprints failed: {r_bp}")
    _expect(r_bp["primary_count"] == 32 and r_bp["reserve_count"] == 4, f"Expected 32+4: {r_bp}")
    _expect(r_bp["diag_block_a_count"] == 8 and r_bp["diag_block_b_count"] == 8, f"Expected 8+8 diag blocks: {r_bp}")

    # 2. gen-revisions
    r_rev = m4.run_mode_gen_revisions(out_root=out_root, dry_run=True, seed=20270101)
    _expect(r_rev["status"] == "PASS" and r_rev["accepted_count"] == 32, f"gen-revisions failed: {r_rev}")
    _expect((out_root / "PRIVATE_SOURCE" / "prompt_parity_audit.json").is_file(), "Missing prompt_parity_audit.json")

    # Verify ChatGPT AB & BA markdowns have distinct IDs and pass zero-leak check
    ab_md = (out_root / "PUBLIC_BLIND" / "chatgpt_m4_primary_AB_only.md").read_text(encoding="utf-8")
    ba_md = (out_root / "PUBLIC_BLIND" / "chatgpt_m4_primary_BA_only.md").read_text(encoding="utf-8")
    _expect("## CGAB_01 (AB)" in ab_md and "## CGAB_32 (AB)" in ab_md, "Missing CGAB IDs")
    _expect("## CGBA_01 (BA)" in ba_md and "## CGBA_32 (BA)" in ba_md, "Missing CGBA IDs")

    # 3 & 4. eval-core (128) & eval-diag (32) with assignment_key_private.json REMOVED (proves zero key access!)
    key_path = out_root / "PRIVATE_KEY" / "assignment_key_private.json"
    key_backup = key_path.read_bytes()
    key_path.unlink()
    try:
        r_core = m4.run_mode_eval_core(out_root=out_root, dry_run=True, seed=20270101)
        r_diag = m4.run_mode_eval_diag(out_root=out_root, dry_run=True, seed=20270101)
    finally:
        key_path.write_bytes(key_backup)

    _expect(r_core["status"] == "PASS" and r_core["completed_slots"] == 128, f"eval-core failed: {r_core}")
    _expect(r_diag["status"] == "PASS" and r_diag["completed_slots"] == 32, f"eval-diag failed: {r_diag}")

    # 5. Build ChatGPT AB-only & BA-only JSONs and run analyze
    key_doc = json.loads(key_path.read_text(encoding="utf-8"))
    core_pack = json.loads((out_root / "PUBLIC_BLIND" / "blind_pack_m4_core.json").read_text(encoding="utf-8"))
    core_by_id = {p["pair_id"]: p for p in core_pack["pairs"]}

    cg_ab_evals: list[dict[str, Any]] = []
    for cid, k in key_doc["chatgpt_ab_entries"].items():
        p = core_by_id[k["core_pair_id"]]
        res = m4._mock_m4_eval_call(cid, p["script_A"], p["script_B"], "chatgpt-mock")["parsed"]
        cg_ab_evals.append({"pair_id": cid, "presentation_order": "AB", **res})

    cg_ba_evals: list[dict[str, Any]] = []
    for cid, k in key_doc["chatgpt_ba_entries"].items():
        p = core_by_id[k["core_pair_id"]]
        res = m4._mock_m4_eval_call(cid, p["script_B"], p["script_A"], "chatgpt-mock")["parsed"]
        cg_ba_evals.append({"pair_id": cid, "presentation_order": "BA", **res})

    cg_ab_path = tmp_path / "cg_ab.json"
    cg_ba_path = tmp_path / "cg_ba.json"
    cg_ab_path.write_bytes(json.dumps({"presentation_order": "AB", "evaluations": cg_ab_evals}, ensure_ascii=False).encode("utf-8"))
    cg_ba_path.write_bytes(json.dumps({"presentation_order": "BA", "evaluations": cg_ba_evals}, ensure_ascii=False).encode("utf-8"))

    r_an = m4.run_mode_analyze(
        out_root=out_root,
        bootstrap_reps=2000,
        seed=20270101,
        chatgpt_ab_json=cg_ab_path,
        chatgpt_ba_json=cg_ba_path,
    )
    _expect(r_an["status"] == "PASS", f"analyze failed: {r_an}")
    _expect(r_an["verdict_level"] == 3 and r_an["verdict_label"] == "STATISTICALLY_SUPPORTED_G3_ADVANTAGE", f"Got: {r_an}")
    _expect(r_an["cross_family_flag"] == "CROSS_FAMILY_DIRECTION_REPLICATED", f"Got: {r_an}")

    # Verify all 10 required JSON artifacts in PRIVATE_KEY/ + public MD report (zero script dialogue)
    expected_jsons = (
        "m4_primary_results.json",
        "m4_secondary_results.json",
        "m4_structure_diagnostic.json",
        "m4_cross_family_results.json",
        "m4_edit_metrics.json",
        "m4_candidate_metrics.json",
        "m4_compute_audit.json",
        "m4_sensitivity_report.json",
        "m4_final_verdict.json",
        "m4_closure_manifest.json",
    )
    for fn in expected_jsons:
        fp = out_root / "PRIVATE_KEY" / fn
        _expect(fp.is_file(), f"Missing required analysis artifact: {fn}")

    pub_md = (out_root / "PUBLIC_BLIND" / "m4_final_report_public.md").read_text(encoding="utf-8")
    _expect("この前さ、" not in pub_md and "A: " not in pub_md, "Public report must not contain script text")


def test_14_cli_entrypoint_smoke(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "m4_cli"
    for argv in (
        ["--mode", "gen-blueprints", "--out-root", str(out_root), "--dry-run"],
        ["--mode", "gen-revisions", "--out-root", str(out_root), "--dry-run"],
        ["--mode", "eval-core", "--out-root", str(out_root), "--dry-run"],
        ["--mode", "eval-diag", "--out-root", str(out_root), "--dry-run"],
        ["--mode", "analyze", "--out-root", str(out_root), "--bootstrap-reps", "500"],
    ):
        rc = m4.main(argv)
        _expect(rc == 0, f"CLI failed for {argv}: rc={rc}")
