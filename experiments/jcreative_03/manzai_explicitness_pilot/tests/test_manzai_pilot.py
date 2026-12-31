#!/usr/bin/env python3
"""Unit and integration tests for JCREATIVE_03 Manzai Explicitness Pilot."""

from __future__ import annotations

import copy
import json
import pathlib
import sys

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_jc03_manzai_pilot as runner  # noqa: E402
import validate_manzai_pilot as validator  # noqa: E402


def _make_valid_pair() -> tuple[list[dict], list[dict], list[dict], list[int]]:
    bp = runner.make_synthetic_primary_blueprints()[0]
    skel_resp = runner._mock_skeleton_call(bp, "gemini-4-helium")["parsed"]
    skel = skel_resp["utterances"]
    edit_idx = skel_resp["edit_slot_indices"]
    m0_rep = runner._mock_edit_call(bp, skel, edit_idx, "M0_EXPLICIT", "gemini-4-helium")["parsed"]["slot_replacements"]
    m1_rep = runner._mock_edit_call(bp, skel, edit_idx, "M1_IMPLICIT", "gemini-4-helium")["parsed"]["slot_replacements"]
    m0 = runner._apply_slot_replacements(skel, edit_idx, m0_rep)
    m1 = runner._apply_slot_replacements(skel, edit_idx, m1_rep)
    return skel, m0, m1, edit_idx


def test_01_valid_pair_passes_stage_a_constraints() -> None:
    skel, m0, m1, edit_idx = _make_valid_pair()
    res = validator.validate_pair_constraints(skel, m0, m1, edit_idx)
    assert res["passed"] is True, res["errors"]
    assert res["status"] == "PASS"
    assert 500 <= res["metrics"]["char_len_m0"] <= 800
    assert 500 <= res["metrics"]["char_len_m1"] <= 800
    assert res["metrics"]["relative_length_diff"] <= 0.05


def test_02_fixed_utterance_mismatch_detected() -> None:
    skel, m0, m1, edit_idx = _make_valid_pair()
    m1_bad = copy.deepcopy(m1)
    m1_bad[2]["text"] = m1_bad[2]["text"] + "余計な一言。"
    res = validator.validate_pair_constraints(skel, m0, m1_bad, edit_idx)
    assert res["passed"] is False
    assert res["status"] == "CONSTRAINT_FAILURE"
    assert any("FIXED_UTTERANCE_MISMATCH_AT_2" in e for e in res["errors"])


def test_03_relative_length_diff_over_5pct_flagged_as_constraint_failure() -> None:
    skel, m0, m1, edit_idx = _make_valid_pair()
    m1_long = copy.deepcopy(m1)
    m1_long[edit_idx[0]]["text"] += "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろ"
    res = validator.validate_pair_constraints(skel, m0, m1_long, edit_idx)
    assert res["passed"] is False
    assert res["status"] == "CONSTRAINT_FAILURE"
    assert any("REL_LEN_DIFF_EXCEEDED" in e for e in res["errors"])


@pytest.mark.parametrize("bad_word", validator.FORBIDDEN_META_WORDS)
def test_04_forbidden_meta_words_detected(bad_word: str) -> None:
    skel, m0, m1, edit_idx = _make_valid_pair()
    m0_bad = copy.deepcopy(m0)
    m0_bad[edit_idx[0]]["text"] = f"これは{bad_word}の台詞やねん。"
    res = validator.validate_pair_constraints(skel, m0_bad, m1, edit_idx)
    assert res["passed"] is False
    assert any(f"FORBIDDEN_META_WORD:M0_EXPLICIT:idx={edit_idx[0]}:word={bad_word}" in e for e in res["errors"])


def test_05_non_alternating_speaker_rejected() -> None:
    skel, m0, m1, edit_idx = _make_valid_pair()
    m0_bad = copy.deepcopy(m0)
    m0_bad[1]["speaker"] = "A"
    res = validator.validate_pair_constraints(skel, m0_bad, m1, edit_idx)
    assert res["passed"] is False
    assert any("NON_ALTERNATING_SPEAKER" in e for e in res["errors"])


def test_06_public_blind_pack_leak_detection() -> None:
    clean_pack = {
        "schema_version": "JCREATIVE_03_PUBLIC_BLIND_PACK_V1",
        "pack_id": "PACK_123456789ABC",
        "pair_count": 1,
        "pairs": [
            {
                "pair_id": "PAIR_01_ABCD1234",
                "script_A": "A: こんにちは\nB: どうも",
                "script_B": "A: こんにちは\nB: よろしく",
            }
        ],
    }
    ok = validator.validate_public_blind_pack(clean_pack, markdown_text="# 評価パック")
    assert ok["passed"] is True, ok["errors"]

    # Disallowed extra key
    bad_key_pack = copy.deepcopy(clean_pack)
    bad_key_pack["pairs"][0]["condition"] = "M0_EXPLICIT"
    r1 = validator.validate_public_blind_pack(bad_key_pack)
    assert r1["passed"] is False
    assert any("DISALLOWED_PAIR_KEYS" in e for e in r1["errors"])
    assert any("M0_EXPLICIT" in e for e in r1["errors"])

    # Leak inside ChatGPT markdown
    r2 = validator.validate_public_blind_pack(
        clean_pack,
        markdown_text="seed=20261231 JC03_E1_01 gemini-4-helium",
        extra_forbidden_tokens=["20261231", "JC03_E1_01"],
    )
    assert r2["passed"] is False
    assert any("20261231" in e for e in r2["errors"])
    assert any("JC03_E1_01" in e for e in r2["errors"])
    assert any("gemini-" in e for e in r2["errors"])


def test_07_dry_run_end_to_end_and_three_zone_isolation(tmp_path: pathlib.Path) -> None:
    res = runner.run_dry_run_pipeline(out_root=tmp_path, seed=20261231)
    assert res["status"] == "PASS"
    assert res["primary_blueprints"] == 16
    assert res["constraint_failures"] == 0
    assert res["blind_pack_pairs"] == 16
    assert res["budget_reservations"] == 112  # 16 + 32 + 64
    assert res["eval_records"] == 64  # 16 * 2 orders * 2 Gemini tiers

    # Verify 3-zone physical separation
    priv_src = tmp_path / "PRIVATE_SOURCE"
    priv_key = tmp_path / "PRIVATE_KEY"
    pub_blind = tmp_path / "PUBLIC_BLIND"
    assert (priv_src / "skeletons.json").is_file()
    assert (priv_src / "edited_pairs.json").is_file()
    assert (priv_key / "assignment_key_private.json").is_file()
    assert (priv_key / "run_seed_private.json").is_file()
    assert (priv_key / "budget_checkpoint_private.jsonl").is_file()
    assert (priv_key / "eval_log_private.jsonl").is_file()
    assert (pub_blind / "blind_pack_public.json").is_file()
    assert (pub_blind / "chatgpt_blind_eval_pack.md").is_file()
    assert (pub_blind / "analysis_summary_public.json").is_file()

    # PUBLIC_BLIND must NOT contain any private key file
    pub_names = {p.name for p in pub_blind.iterdir()}
    assert "assignment_key_private.json" not in pub_names
    assert "run_seed_private.json" not in pub_names

    # Re-validate PUBLIC_BLIND with zero leak tolerance
    pack_doc = json.loads((pub_blind / "blind_pack_public.json").read_text(encoding="utf-8"))
    md_text = (pub_blind / "chatgpt_blind_eval_pack.md").read_text(encoding="utf-8")
    assign_doc = json.loads((priv_key / "assignment_key_private.json").read_text(encoding="utf-8"))
    extra = ["20261231"] + [v["prototype_id"] for v in assign_doc["assignments"].values()]
    vblind = validator.validate_public_blind_pack(pack_doc, markdown_text=md_text, extra_forbidden_tokens=extra)
    assert vblind["passed"] is True, vblind["errors"]

    # Verify model_requested and model_version both recorded on eval logs
    eval_rows = runner._read_jsonl(priv_key / "eval_log_private.jsonl")
    assert len(eval_rows) == 64
    assert all(r.get("model_requested") and r.get("model_version") for r in eval_rows)


def test_08_budget_stage_cap_and_tech_retry_cap_enforced(tmp_path: pathlib.Path) -> None:
    bpath = tmp_path / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl"
    for i in range(16):
        runner.reserve_budget_slot(bpath, "skeleton", f"skeleton::P{i:02d}", "gemini-4-helium")
    with pytest.raises(runner.ManzaiPilotGuardError, match="STAGE_BUDGET_CAP_EXCEEDED"):
        runner.reserve_budget_slot(bpath, "skeleton", "skeleton::P16", "gemini-4-helium")

    for i in range(10):
        runner.reserve_budget_slot(bpath, "skeleton", f"skeleton::P00::retry{i}", "gemini-4-helium", is_tech_retry=True)
    with pytest.raises(runner.ManzaiPilotGuardError, match="TECH_RETRY_CAP_EXCEEDED"):
        runner.reserve_budget_slot(bpath, "skeleton", "skeleton::P00::retry10", "gemini-4-helium", is_tech_retry=True)


def test_09_analysis_separates_tie_and_unable_to_judge_and_computes_consistency() -> None:
    assignment_key = {
        "PAIR_01_AAAAAAAA": {
            "prototype_id": "JC03_E1_01",
            "engine": "E1",
            "A_condition": "M0_EXPLICIT",
            "B_condition": "M1_IMPLICIT",
        },
        "PAIR_02_BBBBBBBB": {
            "prototype_id": "JC03_E2_01",
            "engine": "E2",
            "A_condition": "M1_IMPLICIT",
            "B_condition": "M0_EXPLICIT",
        },
        "PAIR_03_CCCCCCCC": {
            "prototype_id": "JC03_E3_01",
            "engine": "E3",
            "A_condition": "M0_EXPLICIT",
            "B_condition": "M1_IMPLICIT",
        },
    }
    base_scores = {"comprehension_1to7": 5, "naturalness_1to7": 5, "peak_strength_1to7": 5}
    hi_scores = {"comprehension_1to7": 5, "naturalness_1to7": 6, "peak_strength_1to7": 7}

    eval_records = [
        # PAIR_01: consistent M1_IMPLICIT preference across AB (B) and BA (A) -> Delta_pref = +1.0
        {
            "judge_tier": "gemini_helium",
            "pair_id": "PAIR_01_AAAAAAAA",
            "presentation_order": "AB",
            "preference": "B",
            "scores_A": base_scores,
            "scores_B": hi_scores,
            "low_score_flag_le2": False,
            "high_score_flag_ge6": True,
        },
        {
            "judge_tier": "gemini_helium",
            "pair_id": "PAIR_01_AAAAAAAA",
            "presentation_order": "BA",
            "preference": "A",
            "scores_A": hi_scores,
            "scores_B": base_scores,
            "low_score_flag_le2": False,
            "high_score_flag_ge6": True,
        },
        # PAIR_02: consistent TIE across AB and BA -> Delta_pref = 0.0 (counted as valid!)
        {
            "judge_tier": "gemini_helium",
            "pair_id": "PAIR_02_BBBBBBBB",
            "presentation_order": "AB",
            "preference": "TIE",
            "scores_A": base_scores,
            "scores_B": base_scores,
            "low_score_flag_le2": False,
            "high_score_flag_ge6": False,
        },
        {
            "judge_tier": "gemini_helium",
            "pair_id": "PAIR_02_BBBBBBBB",
            "presentation_order": "BA",
            "preference": "TIE",
            "scores_A": base_scores,
            "scores_B": base_scores,
            "low_score_flag_le2": False,
            "high_score_flag_ge6": False,
        },
        # PAIR_03: UNABLE_TO_JUDGE in both orders -> missing (None), NOT merged into TIE!
        {
            "judge_tier": "gemini_helium",
            "pair_id": "PAIR_03_CCCCCCCC",
            "presentation_order": "AB",
            "preference": "UNABLE_TO_JUDGE",
            "scores_A": base_scores,
            "scores_B": base_scores,
            "low_score_flag_le2": False,
            "high_score_flag_ge6": False,
        },
        {
            "judge_tier": "gemini_helium",
            "pair_id": "PAIR_03_CCCCCCCC",
            "presentation_order": "BA",
            "preference": "UNABLE_TO_JUDGE",
            "scores_A": base_scores,
            "scores_B": base_scores,
            "low_score_flag_le2": False,
            "high_score_flag_ge6": False,
        },
    ]

    chatgpt_doc = {
        "model_version": "chatgpt-test",
        "evaluations": [
            {"pair_id": "PAIR_01_AAAAAAAA", "preference": "B", "scores_A": base_scores, "scores_B": hi_scores},
            {"pair_id": "PAIR_02_BBBBBBBB", "preference": "TIE", "scores_A": base_scores, "scores_B": base_scores},
            {"pair_id": "PAIR_03_CCCCCCCC", "preference": "UNABLE_TO_JUDGE", "scores_A": base_scores, "scores_B": base_scores},
        ],
    }

    summary = runner.analyze_evaluations(eval_records, assignment_key, chatgpt_eval_doc=chatgpt_doc)
    gh = summary["tiers"]["gemini_helium"]
    assert gh["valid_prototypes"] == 2
    assert gh["missing_prototypes_unable_to_judge"] == 1
    assert gh["per_prototype_Delta_pref"]["JC03_E1_01"] == 1.0
    assert gh["per_prototype_Delta_pref"]["JC03_E2_01"] == 0.0
    assert gh["per_prototype_Delta_pref"]["JC03_E3_01"] is None
    assert gh["mean_Delta_pref"] == pytest.approx(0.5)  # (1.0 + 0.0) / 2, NOT / 3!
    assert gh["position_consistency_rate"] == pytest.approx(1.0)
    assert gh["tie_rate"] == pytest.approx(2.0 / 6.0)
    assert gh["unable_to_judge_rate"] == pytest.approx(2.0 / 6.0)

    cm = summary["cross_model_agreement"]["gemini_2tier_vs_chatgpt"]
    assert cm["n_common_prototypes"] == 2
    assert cm["directional_agreement_rate"] == pytest.approx(1.0)
    assert cm["mae"] == pytest.approx(0.0)
    assert cm["spearman_rho"] == pytest.approx(1.0)


def test_10_batch21_items_and_primary_engine_prefix_compat(tmp_path: pathlib.Path) -> None:
    engines_full = ("E1_conflict", "E2_resonance", "E3_pause_absurdity", "E4_system_embodiment")
    items = []
    idx = 0
    for eng_full in engines_full:
        for sub in range(1, 5):
            idx += 1
            items.append(
                {
                    "item_id": f"B21_{idx:02d}",
                    "tier": "primary",
                    "primary_engine": eng_full,
                    "core_boke_premise": f"前提{idx}",
                    "relationship": "幼馴染",
                    "fixed_ending_direction": "静かな収束",
                    "explicit_vs_implicit_slots": ["slot1", "slot2"],
                }
            )
    # Add 4 reserve items that must be filtered out
    for r in range(4):
        items.append({"item_id": f"B21_RES_{r}", "tier": "reserve", "primary_engine": "E1_conflict"})

    bp_path = tmp_path / "batch21_manzai_20_blueprints.json"
    bp_path.write_bytes((json.dumps({"items": items}, ensure_ascii=False) + "\n").encode("utf-8"))

    loaded = runner.load_primary_blueprints(bp_path)
    assert len(loaded) == 16
    assert [b["engine"] for b in loaded[:4]] == ["E1", "E1", "E1", "E1"]
    assert [b["engine"] for b in loaded[4:8]] == ["E2", "E2", "E2", "E2"]
    assert [b["engine"] for b in loaded[8:12]] == ["E3", "E3", "E3", "E3"]
    assert [b["engine"] for b in loaded[12:16]] == ["E4", "E4", "E4", "E4"]
    assert loaded[0]["prototype_id"] == "B21_01"
    assert loaded[0]["core_boke_premise"] == "前提1"
    assert loaded[0]["relationship"] == "幼馴染"
    assert loaded[0]["fixed_ending_direction"] == "静かな収束"
    assert loaded[0]["explicit_vs_implicit_slots"] == ["slot1", "slot2"]


def test_11_empty_max_tokens_diagnostics_fence_strip_and_tech_retry(tmp_path: pathlib.Path) -> None:
    class _FakeCand:
        def __init__(self, fr: str) -> None:
            self.finish_reason = fr

    class _FakeUsage:
        def __init__(self, p: int, c: int, t: int) -> None:
            self.prompt_token_count = p
            self.candidates_token_count = c
            self.thoughts_token_count = t

    class _FakeResp:
        def __init__(self, text: str, fr: str, p: int, c: int, t: int) -> None:
            self.text = text
            self.candidates = [_FakeCand(fr)]
            self.usage_metadata = _FakeUsage(p, c, t)
            self.model_version = "gemini-4-helium-001"

    # 1. Empty text with MAX_TOKENS raises explicit diagnostic error
    empty_resp = _FakeResp("", "MAX_TOKENS", 1200, 0, 4096)
    with pytest.raises(runner.ManzaiPilotTransientApiError) as exc_info:
        runner._parse_gemini_response_object(empty_resp, "gemini-4-helium")
    msg = str(exc_info.value)
    assert "MAX_TOKENS" in msg
    assert '"thoughts_token_count": 4096' in msg
    assert '"prompt_token_count": 1200' in msg

    # 2. Markdown ```json ... ``` fence is cleanly stripped and usage/finish_reason preserved
    fenced_resp = _FakeResp('```json\n{"ok": true}\n```', "STOP", 500, 120, 300)
    parsed_ok = runner._parse_gemini_response_object(fenced_resp, "gemini-4-helium")
    assert parsed_ok["parsed"] == {"ok": True}
    assert parsed_ok["finish_reason"] == "STOP"
    assert parsed_ok["usage_metadata"] == {
        "prompt_token_count": 500,
        "candidates_token_count": 120,
        "thoughts_token_count": 300,
    }

    # 3. _execute_with_tech_retry recovers on retry 1 and records 1 base + 1 retry slot
    bpath = tmp_path / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl"
    calls = {"n": 0}

    def flaky_call() -> dict:
        calls["n"] += 1
        if calls["n"] == 1:
            return runner._parse_gemini_response_object(empty_resp, "gemini-4-helium")
        return runner._parse_gemini_response_object(fenced_resp, "gemini-4-helium")

    out = runner._execute_with_tech_retry(bpath, "skeleton", "skeleton::P01", "gemini-4-helium", flaky_call, 10)
    assert out["parsed"] == {"ok": True}
    assert calls["n"] == 2
    brows = runner._read_jsonl(bpath)
    assert len(brows) == 2
    assert brows[0]["is_tech_retry"] is False
    assert brows[1]["is_tech_retry"] is True


def test_12_chatgpt_external_ab_and_ba_reversal_preserved() -> None:
    assignment_key = {
        "PAIR_01_AAAAAAAA": {
            "prototype_id": "JC03_E1_01",
            "engine": "E1",
            "A_condition": "M0_EXPLICIT",
            "B_condition": "M1_IMPLICIT",
        },
        "PAIR_02_BBBBBBBB": {
            "prototype_id": "JC03_E2_01",
            "engine": "E2",
            "A_condition": "M1_IMPLICIT",
            "B_condition": "M0_EXPLICIT",
        },
    }
    base = {"comprehension_1to7": 5, "naturalness_1to7": 5, "peak_strength_1to7": 5}
    hi = {"comprehension_1to7": 5, "naturalness_1to7": 6, "peak_strength_1to7": 7}
    # Both pairs consistently prefer M1_IMPLICIT across AB and BA presentations!
    # Without the L1030 fix, BA would be treated as AB and cancel out to Delta_pref = 0.0.
    chatgpt_doc = {
        "model_version": "chatgpt-external-ab-ba",
        "evaluations": [
            {"pair_id": "PAIR_01_AAAAAAAA", "presentation_order": "AB", "preference": "B", "scores_A": base, "scores_B": hi},
            {"pair_id": "PAIR_01_AAAAAAAA", "presentation_order": "BA", "preference": "A", "scores_A": hi, "scores_B": base},
            {"pair_id": "PAIR_02_BBBBBBBB", "presentation_order": "AB", "preference": "A", "scores_A": hi, "scores_B": base},
            {"pair_id": "PAIR_02_BBBBBBBB", "presentation_order": "BA", "preference": "B", "scores_A": base, "scores_B": hi},
        ],
    }
    summary = runner.analyze_evaluations([], assignment_key, chatgpt_eval_doc=chatgpt_doc)
    cg = summary["tiers"]["chatgpt_cross_family"]
    assert cg["position_consistency_rate"] == pytest.approx(1.0)
    assert cg["mean_Delta_pref"] == pytest.approx(1.0)
    assert cg["per_prototype_Delta_pref"]["JC03_E1_01"] == pytest.approx(1.0)
    assert cg["per_prototype_Delta_pref"]["JC03_E2_01"] == pytest.approx(1.0)
    assert cg["secondary_axes_mean_diff_m1_minus_m0"]["peak_strength_1to7"] == pytest.approx(2.0)


