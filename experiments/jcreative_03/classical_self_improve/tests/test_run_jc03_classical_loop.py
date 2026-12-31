#!/usr/bin/env python3
"""Unit and integration tests for JCREATIVE_03 Layer 1 Classical Self-Improvement Loop."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

LOOP_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = LOOP_ROOT / "scripts"
RUBRIC_V0 = LOOP_ROOT / "rubrics" / "rubric_v0.json"
RUBRIC_V1 = LOOP_ROOT / "rubrics" / "rubric_v1.json"
RUBRIC_V2 = LOOP_ROOT / "rubrics" / "rubric_v2.json"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_jc03_classical_loop as cloop  # noqa: E402


def _write_synthetic_60_inputs(root: pathlib.Path) -> list[pathlib.Path]:
    """Create 2 synthetic JSON files totaling 60 items (58 main + CL_REV_028/029)."""
    root.mkdir(parents=True, exist_ok=True)
    rev_items = []
    # 14 Basho (high_recognition)
    for i in range(1, 15):
        rev_items.append(
            {
                "record_id": f"CL_REV_{i:03d}",
                "pair_type": "classical_revision_pair",
                "genre": "俳句",
                "author": "松尾芭蕉",
                "source": f"合成句集A_{i:02d}",
                "draft_text": f"春風に 遠山の霞 眺むかな（番{i:02d}）",
                "final_text": f"春風や 遠山の峰 静かなり（番{i:02d}・余韻）",
                "edit_operation_tags": ["kireji_shift", "noun_sharpening"],
            }
        )
    # 14 non-Basho (low_recognition)
    for i in range(15, 28):
        rev_items.append(
            {
                "record_id": f"CL_REV_{i:03d}",
                "pair_type": "classical_revision_pair",
                "genre": "和歌",
                "author": f"合成歌人_{i:02d}",
                "source": f"合成歌集B_{i:02d}",
                "draft_text": f"秋霧の 立ちのぼる空 眺むれば（番{i:02d}）",
                "final_text": f"秋霧の 晴れゆく嶺を 仰ぎ見て（番{i:02d}・整韻）",
                "edit_operation_tags": ["imagery_focus"],
            }
        )
    # 14th low_recognition item (CL_REV_030)
    rev_items.append(
        {
            "record_id": "CL_REV_030",
            "pair_type": "classical_revision_pair",
            "genre": "和歌",
            "author": "合成歌人_30",
            "source": "合成歌集B_30",
            "draft_text": "冬枯れの 庭に降りしく 霜の色（番30）",
            "final_text": "冬枯れの 庭の白霜 冴え渡る（番30・整韻）",
            "edit_operation_tags": ["imagery_focus"],
        }
    )
    # 2 excluded typo sensitivity items (CL_REV_028, CL_REV_029)
    for ex_id in ("CL_REV_028", "CL_REV_029"):
        rev_items.append(
            {
                "record_id": ex_id,
                "pair_type": "classical_revision_pair",
                "genre": "俳句",
                "author": "合成誤植作家",
                "source": "合成誤植出典",
                "draft_text": f"誤植初案テスト {ex_id}",
                "final_text": f"誤植定稿テスト {ex_id}",
                "edit_operation_tags": ["typo_excluded"],
            }
        )

    uta_items = []
    # 21 decided utaawase matches (mix left_win / right_win, includes 釈阿（藤原俊成）)
    for i in range(1, 22):
        verdict = "left_win" if i % 2 == 1 else "right_win"
        judge = "釈阿（藤原俊成）" if i <= 10 else "藤原定家"
        uta_items.append(
            {
                "record_id": f"CL_UTA_{i:03d}",
                "pair_type": "utaawase_match",
                "genre": "和歌",
                "judge_name": judge,
                "source": f"合成歌合_{i:02d}",
                "left_text": f"左歌の 合成詠草 霞たつ 峰の松風（番{i:02d}）",
                "right_text": f"右歌の 合成詠草 夕暮れに 響く鐘の音（番{i:02d}・長）",
                "verdict": verdict,
                "hanshi_axes": ["yugen_tone", "diction_balance"],
                "hanshi": f"合成判詞テキスト_{i:02d}",
            }
        )
    # 9 draw utaawase matches
    for i in range(22, 31):
        uta_items.append(
            {
                "record_id": f"CL_UTA_{i:03d}",
                "pair_type": "utaawase_match",
                "genre": "和歌",
                "judge_name": "釈阿（藤原俊成）",
                "source": f"合成歌合_持_{i:02d}",
                "left_text": f"持番左 合成の月 澄み渡る 夜半の静寂（番{i:02d}）",
                "right_text": f"持番右 合成の露 置きそふ 秋の草むら（番{i:02d}）",
                "verdict": "draw",
                "hanshi_axes": ["symmetry_draw"],
                "hanshi": f"左右ともに優劣つけがたく持とす_{i:02d}",
            }
        )

    p1 = root / "batch17_synth.json"
    p2 = root / "batch19_synth.json"
    p1.write_bytes((json.dumps({"meta": {"batch": 17}, "items": rev_items}, ensure_ascii=False) + "\n").encode("utf-8"))
    p2.write_bytes((json.dumps({"meta": {"batch": 19}, "items": uta_items}, ensure_ascii=False) + "\n").encode("utf-8"))
    return [p1, p2]


def test_01_split_excludes_typos_stratifies_29_29_and_zero_blind_leak(tmp_path: pathlib.Path) -> None:
    inputs = _write_synthetic_60_inputs(tmp_path / "inputs")
    out_root = tmp_path / "run_out"
    res = cloop.run_mode_split(inputs, out_root, seed=20261231)

    assert res["status"] == "PASS"
    assert res["main_count"] == 58
    assert sorted(res["excluded_sensitivity_ids"]) == ["CL_REV_028", "CL_REV_029"]
    assert res["train_count"] == 29
    assert res["holdout_count"] == 29
    assert res["stratum_counts"] == {
        "rev_high_recognition": {"train": 7, "holdout": 7},
        "rev_low_recognition": {"train": 7, "holdout": 7},
        "utaawase_decided": {"train": 11, "holdout": 10},
        "utaawase_draw": {"train": 4, "holdout": 5},
    }

    # Verify judge_name_normalized mapping
    key_doc = json.loads((out_root / "PRIVATE_KEY" / "split_and_key_private.json").read_text(encoding="utf-8"))
    shaku_entries = [e for e in key_doc["entries"].values() if e["judge_name"] == "釈阿（藤原俊成）"]
    assert len(shaku_entries) == 19
    assert all(e["judge_name_normalized"] == "藤原俊成" for e in shaku_entries)

    # Verify PUBLIC_BLIND strict allowlist & zero leak
    for sp in ("train", "holdout"):
        pack = json.loads((out_root / "PUBLIC_BLIND" / f"blind_pack_{sp}.json").read_text(encoding="utf-8"))
        assert pack["pair_count"] == 29
        for pair in pack["pairs"]:
            assert set(pair.keys()) == {"pair_id", "genre", "text_A", "text_B"}
        ok, errs = cloop.validate_blind_pack_zero_leak(pack, extra_forbidden_tokens=["20261231", "合成判詞", "合成歌人"])
        assert ok is True, errs


def test_02_duplicate_record_id_rejected(tmp_path: pathlib.Path) -> None:
    p = tmp_path / "dup.json"
    item = {
        "record_id": "CL_REV_001",
        "pair_type": "classical_revision_pair",
        "author": "松尾芭蕉",
        "draft_text": "初案A",
        "final_text": "定稿A",
    }
    p.write_bytes((json.dumps({"items": [item, item]}, ensure_ascii=False) + "\n").encode("utf-8"))
    with pytest.raises(cloop.ClassicalLoopGuardError, match="DUPLICATE_RECORD_ID"):
        cloop.load_and_normalize_inputs([p])


def test_03_eval_dry_run_budget_guard_duplicate_prevention_and_retry(tmp_path: pathlib.Path) -> None:
    inputs = _write_synthetic_60_inputs(tmp_path / "inputs")
    out_root = tmp_path / "run_out"
    cloop.run_mode_split(inputs, out_root, seed=20261231)

    res = cloop.run_mode_eval(out_root=out_root, split="train", rubric_path=RUBRIC_V0, dry_run=True)
    assert res["status"] == "PASS"
    assert res["records_written"] == 58  # 29 * 2 (AB/BA)

    # Re-running eval on same (v0, train) must fail due to budget cap / duplicate base slot
    with pytest.raises(cloop.ClassicalLoopGuardError, match="SPLIT_BUDGET_CAP_EXCEEDED|DUPLICATE_BASE_SLOT"):
        cloop.run_mode_eval(out_root=out_root, split="train", rubric_path=RUBRIC_V0, dry_run=True)

    # Tech retry recovery on transient error (using rubric_v1_test)
    r_v1 = tmp_path / "rubric_v1.json"
    r_v1.write_bytes(RUBRIC_V0.read_text(encoding="utf-8").replace('"v0"', '"v1"').encode("utf-8"))
    attempts = {"first_done": False}

    def flaky_api(pid: str, order: str, genre: str, ta: str, tb: str, model: str) -> dict:
        if not attempts["first_done"]:
            attempts["first_done"] = True
            raise cloop.ClassicalTransientApiError("EMPTY_RESPONSE:MAX_TOKENS")
        return cloop._mock_classical_eval_call(pid, ta, tb, model)

    res_v1 = cloop.run_mode_eval(out_root=out_root, split="train", rubric_path=r_v1, api_fn=flaky_api)
    assert res_v1["records_written"] == 58
    brows = cloop._read_jsonl(out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl")
    v1_retries = [r for r in brows if r["rubric_version"] == "v1" and r["is_tech_retry"]]
    assert len(v1_retries) == 1


def test_04_diagnose_holdout_isolation_and_exact_score_math(tmp_path: pathlib.Path) -> None:
    inputs = _write_synthetic_60_inputs(tmp_path / "inputs")
    out_root = tmp_path / "run_out"
    cloop.run_mode_split(inputs, out_root, seed=20261231)

    # Delete blind_pack_holdout.json to prove train diagnose NEVER touches holdout data!
    (out_root / "PUBLIC_BLIND" / "blind_pack_holdout.json").unlink()

    cloop.run_mode_eval(out_root=out_root, split="train", rubric_path=RUBRIC_V0, dry_run=True)
    diag_res = cloop.run_mode_diagnose(out_root=out_root, rubric_version="v0", split="train")
    assert diag_res["status"] == "PASS"

    diag_doc = json.loads(pathlib.Path(diag_res["diagnosis_path"]).read_text(encoding="utf-8"))
    assert diag_doc["evaluated_pairs"] == 29
    assert diag_doc["valid_pairs"] == 29
    assert diag_doc["stratum_accuracy"]["rev_high_recognition"]["n"] == 7
    assert diag_doc["stratum_accuracy"]["rev_low_recognition"]["n"] == 7
    assert diag_doc["stratum_accuracy"]["utaawase_decided"]["n"] == 11
    assert diag_doc["stratum_accuracy"]["utaawase_draw"]["n"] == 4
    # In our mock, final_text is longer than draft_text -> rev pairs score 1.0, draw texts have equal length -> TIE (1.0)
    assert diag_doc["stratum_accuracy"]["rev_high_recognition"]["accuracy"] == pytest.approx(1.0)
    assert diag_doc["stratum_accuracy"]["utaawase_draw"]["accuracy"] == pytest.approx(1.0)
    assert diag_doc["draw_balanced_rate"] == pytest.approx(1.0)
    assert diag_doc["position_consistency_rate"] == pytest.approx(1.0)

    # Verify audit_report_v0_train.md contains ZERO poem text, ZERO author names, ZERO holdout info
    md_text = pathlib.Path(diag_res["audit_report_path"]).read_text(encoding="utf-8")
    assert "松尾芭蕉" not in md_text
    assert "遠山の峰" not in md_text
    assert "holdout" not in md_text.lower()
    assert "CLPAIR_HO_" not in md_text

    # Inject a holdout row into train log -> must be blocked by HOLDOUT_CONTAMINATION_GUARD
    train_log = out_root / "PRIVATE_KEY" / "eval_log_v0_train.jsonl"
    cloop._append_jsonl_lf(
        train_log,
        {"split": "holdout", "pair_id": "CLPAIR_HO_01_00000000", "presentation_order": "AB", "preference": "A"},
    )
    with pytest.raises(cloop.ClassicalLoopGuardError, match="HOLDOUT_CONTAMINATION_GUARD"):
        cloop.run_mode_diagnose(out_root=out_root, rubric_version="v0", split="train")


def test_05_rubric_v1_schema_matches_v0_and_v0_unchanged() -> None:
    r0 = json.loads(RUBRIC_V0.read_text(encoding="utf-8"))
    r1 = json.loads(RUBRIC_V1.read_text(encoding="utf-8"))
    assert set(r0.keys()) == set(r1.keys())
    assert r0["schema_version"] == r1["schema_version"] == "JCREATIVE_03_CLASSICAL_RUBRIC_V1"
    assert r0["rubric_version"] == "v0"
    assert r1["rubric_version"] == "v1"
    assert len(r1["criteria"]) == 3
    assert "REV_01-REV_03" in r1["description"]
    assert "歴史的仮名遣い" in r1["system_instruction"]
    assert "双方の何が拮抗したかを明示してください" in r1["preference_instruction"]


def test_06_diagnose_nonempty_tag_tables_and_baseline_13_gate_go_nogo(tmp_path: pathlib.Path) -> None:
    inputs = _write_synthetic_60_inputs(tmp_path / "inputs")
    out_root = tmp_path / "run_out"
    cloop.run_mode_split(inputs, out_root, seed=20261231)

    # v0 baseline: always returns TIE -> overall_correct=8/58 (only the 4 draw pairs * 2)
    def v0_all_tie_api(pid: str, order: str, genre: str, ta: str, tb: str, model: str) -> dict:
        return {
            "model_requested": model,
            "model_version": f"{model}-mock",
            "finish_reason": "STOP",
            "usage_metadata": {"prompt_token_count": 100, "candidates_token_count": 40, "thoughts_token_count": 10},
            "parsed": {
                "pair_id": pid,
                "preference": "TIE",
                "scores_A": {"comprehension_1to7": 5, "naturalness_form_1to7": 5, "resonance_peak_1to7": 5},
                "scores_B": {"comprehension_1to7": 5, "naturalness_form_1to7": 5, "resonance_peak_1to7": 5},
                "reason": "拮抗しているため持とした。",
            },
        }

    cloop.run_mode_eval(out_root=out_root, split="train", rubric_path=RUBRIC_V0, api_fn=v0_all_tie_api)
    d0 = cloop.run_mode_diagnose(out_root=out_root, rubric_version="v0", split="train")
    assert d0["separated_counts"]["overall_correct"] == 8
    assert d0["separated_counts"]["total_tie_predictions"] == 58
    assert d0["train_go_nogo_decision"] == "HOLD"

    # v1: dry-run mock (hits all rev + draw + ~half utaawase_decided -> passes all 13 gates -> GO)
    cloop.run_mode_eval(out_root=out_root, split="train", rubric_path=RUBRIC_V1, dry_run=True)
    d1 = cloop.run_mode_diagnose(
        out_root=out_root,
        rubric_version="v1",
        split="train",
        baseline_rubric_version="v0",
    )
    diag1 = json.loads(pathlib.Path(d1["diagnosis_path"]).read_text(encoding="utf-8"))
    md1 = pathlib.Path(d1["audit_report_path"]).read_text(encoding="utf-8")

    # Verify tag tables are non-empty and include decided/draw breakdown
    assert "kireji_shift" in diag1["error_breakdown"]["by_edit_operation_tag"]
    assert "yugen_tone" in diag1["error_breakdown"]["by_hanshi_axis"]
    assert diag1["error_breakdown"]["by_hanshi_axis"]["yugen_tone"]["decided_n"] == 11
    assert diag1["error_breakdown"]["by_hanshi_axis"]["symmetry_draw"]["draw_n"] == 4
    assert "`kireji_shift`" in md1
    assert "`yugen_tone`" in md1
    assert "`symmetry_draw`" in md1

    # Verify baseline comparison and 13-gate evaluation
    bc = diag1["baseline_comparison"]
    assert bc["baseline_rubric_version"] == "v0"
    assert bc["delta_overall"] > 0
    assert bc["n_improved_prototypes"] > bc["n_worsened_prototypes"]
    gates = diag1["train_go_nogo_gates"]
    assert gates["total_gates"] == 13
    assert gates["decision"] in ("GO", "CONDITIONAL_GO")
    assert "事前登録 Train Go/No-Go ゲート判定" in md1


def test_07_rubric_v2_matches_v1_system_and_criteria_verbatim() -> None:
    r1 = json.loads(RUBRIC_V1.read_text(encoding="utf-8"))
    r2 = json.loads(RUBRIC_V2.read_text(encoding="utf-8"))
    assert set(r1.keys()) == set(r2.keys())
    assert r2["schema_version"] == "JCREATIVE_03_CLASSICAL_RUBRIC_V1"
    assert r2["rubric_version"] == "v2"
    assert r2["system_instruction"] == r1["system_instruction"]
    assert r2["criteria"] == r1["criteria"]
    assert r2["preference_instruction"] != r1["preference_instruction"]
    assert "異なる評価軸で具体的な長所と難が相殺し合い" in r2["preference_instruction"]


def test_08_legacy_baseline_delta_recompute_and_hanshi_scoring_axes_fallback(tmp_path: pathlib.Path) -> None:
    inputs = _write_synthetic_60_inputs(tmp_path / "inputs")
    out_root = tmp_path / "run_out"
    cloop.run_mode_split(inputs, out_root, seed=20261231)

    # Simulate legacy split_and_key_private.json with empty tags, while normalized_main_records.json
    # has edit_operations / hanshi_scoring_axes keys
    key_p = out_root / "PRIVATE_KEY" / "split_and_key_private.json"
    key_doc = json.loads(key_p.read_text(encoding="utf-8"))
    for entry in key_doc["entries"].values():
        entry["edit_operation_tags"] = []
        entry["hanshi_axes"] = []
    key_p.write_bytes((json.dumps(key_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    norm_p = out_root / "PRIVATE_SOURCE" / "normalized_main_records.json"
    norm_doc = json.loads(norm_p.read_text(encoding="utf-8"))
    for rec in norm_doc["records"]:
        if rec["pair_type"] == "classical_revision_pair":
            rec["edit_operation_tags"] = []
            rec["edit_operations"] = ["legacy_edit_op_tag"]
        else:
            rec["hanshi_axes"] = []
            rec["hanshi_scoring_axes"] = ["legacy_hanshi_scoring_axis"]
    norm_p.write_bytes((json.dumps(norm_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    # Run v0 (all TIE -> 8/58 correct) and strip separated_counts to simulate legacy diagnosis_v0_train.json
    def v0_all_tie_api(pid: str, order: str, genre: str, ta: str, tb: str, model: str) -> dict:
        return {
            "model_requested": model,
            "model_version": f"{model}-mock",
            "finish_reason": "STOP",
            "usage_metadata": {"prompt_token_count": 100, "candidates_token_count": 40, "thoughts_token_count": 10},
            "parsed": {
                "pair_id": pid,
                "preference": "TIE",
                "scores_A": {"comprehension_1to7": 5, "naturalness_form_1to7": 5, "resonance_peak_1to7": 5},
                "scores_B": {"comprehension_1to7": 5, "naturalness_form_1to7": 5, "resonance_peak_1to7": 5},
                "reason": "拮抗しているため持とした。",
            },
        }

    cloop.run_mode_eval(out_root=out_root, split="train", rubric_path=RUBRIC_V0, api_fn=v0_all_tie_api)
    d0 = cloop.run_mode_diagnose(out_root=out_root, rubric_version="v0", split="train")
    diag0_p = pathlib.Path(d0["diagnosis_path"])
    diag0_doc = json.loads(diag0_p.read_text(encoding="utf-8"))
    del diag0_doc["separated_counts"]
    diag0_p.write_bytes((json.dumps(diag0_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    # Run v2 and diagnose against legacy v0 -> delta_overall MUST be (v2_overall - 8), NOT (v2_overall - 0)!
    cloop.run_mode_eval(out_root=out_root, split="train", rubric_path=RUBRIC_V2, dry_run=True)
    d2 = cloop.run_mode_diagnose(
        out_root=out_root, rubric_version="v2", split="train", baseline_rubric_version="v0"
    )
    diag2 = json.loads(pathlib.Path(d2["diagnosis_path"]).read_text(encoding="utf-8"))
    expected_delta = diag2["separated_counts"]["overall_correct"] - 8
    assert diag2["baseline_comparison"]["delta_overall"] == expected_delta
    assert diag2["baseline_comparison"]["delta_tie"] == diag2["separated_counts"]["historical_tie_correct"] - 8
    assert "legacy_edit_op_tag" in diag2["error_breakdown"]["by_edit_operation_tag"]
    assert "legacy_hanshi_scoring_axis" in diag2["error_breakdown"]["by_hanshi_axis"]


def test_09_holdout_interleaved_116_slots_balance_and_no_key_access(tmp_path: pathlib.Path) -> None:
    inputs = _write_synthetic_60_inputs(tmp_path / "inputs")
    out_root = tmp_path / "run_out"
    cloop.run_mode_split(inputs, out_root, seed=20261231)

    # Temporarily move split_and_key_private.json away during holdout-interleaved to PROVE zero access!
    key_p = out_root / "PRIVATE_KEY" / "split_and_key_private.json"
    key_backup = key_p.read_bytes()
    key_p.unlink()

    res = cloop.run_mode_holdout_interleaved(
        out_root=out_root,
        rubric_a_path=RUBRIC_V0,
        rubric_b_path=RUBRIC_V1,
        seed=20270101,
        dry_run=True,
    )
    assert res["status"] == "PASS"
    assert res["total_slots_executed"] == 116
    assert res["slots_by_version"] == {"v0": 58, "v1": 58}
    assert res["balance_summary"]["first_version_counts"] == {"v0": 14, "v1": 15}
    assert res["balance_summary"]["first_order_counts"] == {"AB": 14, "BA": 15}
    # Ensure stdout metadata has ZERO accuracy/win-loss keys
    assert "overall_accuracy" not in res
    assert "delta_decisive" not in res

    sched = json.loads(pathlib.Path(res["schedule_path"]).read_text(encoding="utf-8"))
    assert len(sched["slots"]) == 116
    assert len({s["slot_id"] for s in sched["slots"]}) == 116

    # Restore key and test incomplete unblind guard (if 1 row missing from v1 log -> blocked)
    key_p.write_bytes(key_backup)
    v1_log = out_root / "PRIVATE_KEY" / "eval_log_v1_holdout.jsonl"
    orig_v1_lines = v1_log.read_text(encoding="utf-8").splitlines()
    v1_log.write_bytes(("\n".join(orig_v1_lines[:-1]) + "\n").encode("utf-8"))
    with pytest.raises(cloop.ClassicalLoopGuardError, match="HOLDOUT_INCOMPLETE_UNBLIND_BLOCKED"):
        cloop.run_mode_holdout_analyze(out_root, "v0", "v1", bootstrap_reps=200, seed=20270101)


def test_10_exact_sign_flip_and_holdout_analyze_level3_and_tie_precision_none(tmp_path: pathlib.Path) -> None:
    # 1. Exact sign-flip verification: a=4 (+1,+1,+1,+1), b=1 (+2) -> T_obs=6, only 1 of 32 perms gives +6 and 1 gives -6 -> p = 2/32 = 0.0625
    sf1 = cloop.exact_two_sided_sign_flip_p([1, 1, 1, 1, 2, 0, 0])
    assert sf1["a_abs1"] == 4 and sf1["b_abs2"] == 1
    assert sf1["extreme_count"] == 2 and sf1["total_permutations"] == 32
    assert sf1["p_value_two_sided"] == pytest.approx(2.0 / 32.0)

    # 2. End-to-end holdout-analyze with controlled v0 (wrong on 6 decided pairs) vs v1 (all decided right, 0 TIE predictions)
    inputs = _write_synthetic_60_inputs(tmp_path / "inputs")
    out_root = tmp_path / "run_out"
    cloop.run_mode_split(inputs, out_root, seed=20261231)
    key_doc = json.loads((out_root / "PRIVATE_KEY" / "split_and_key_private.json").read_text(encoding="utf-8"))
    ho_entries = {pid: m for pid, m in key_doc["entries"].items() if m["split"] == "holdout"}
    decided_pids = sorted(pid for pid, m in ho_entries.items() if m["stratum"] != "utaawase_draw")
    flip_set = set(decided_pids[:6])  # v0 fails both orders on 6 decided pairs, v1 gets them right -> z=+2 on 6 pairs -> delta_decisive=+12, p=2/64=0.03125 < 0.05!

    def controlled_api(ver: str, pid: str, order: str, genre: str, ta: str, tb: str, model: str) -> dict:
        m = ho_entries[pid]
        gold = cloop._gold_winning_role(m["gold_label"])
        shown_a, shown_b = (m["A_role"], m["B_role"]) if order == "AB" else (m["B_role"], m["A_role"])
        if gold == "TIE":
            # Never predict TIE on candidate v1 -> tests tie_precision is None and HISTORICAL_TIE_RECOGNITION_UNRESOLVED!
            pref = "A" if shown_a == "left" else "B"
        else:
            right_pref = "A" if shown_a == gold else "B"
            wrong_pref = "B" if right_pref == "A" else "A"
            pref = wrong_pref if (ver == "v0" and pid in flip_set) else right_pref
        return {
            "model_requested": model,
            "model_version": f"{model}-mock",
            "finish_reason": "STOP",
            "usage_metadata": {"prompt_token_count": 200, "candidates_token_count": 60, "thoughts_token_count": 20},
            "parsed": {
                "pair_id": pid,
                "preference": pref,
                "scores_A": {"comprehension_1to7": 6, "naturalness_form_1to7": 6, "resonance_peak_1to7": 6},
                "scores_B": {"comprehension_1to7": 5, "naturalness_form_1to7": 5, "resonance_peak_1to7": 5},
                "reason": "制御テスト応答。",
            },
        }

    cloop.run_mode_holdout_interleaved(
        out_root=out_root, rubric_a_path=RUBRIC_V0, rubric_b_path=RUBRIC_V1, seed=20270101, api_fn=controlled_api
    )
    ares = cloop.run_mode_holdout_analyze(
        out_root=out_root, baseline_rubric_version="v0", candidate_rubric_version="v1", bootstrap_reps=2000, seed=20270101
    )
    assert ares["status"] == "PASS"
    assert ares["level"] == 3
    assert ares["verdict_code"] == "STATISTICALLY_SUPPORTED_DIRECTIONAL_GENERALIZATION"
    assert ares["delta_decisive"] == 12
    assert ares["p_exact_two_sided"] == pytest.approx(2.0 / 64.0)
    assert "HISTORICAL_TIE_RECOGNITION_UNRESOLVED" in ares["caveat_flags"]

    adoc = json.loads(pathlib.Path(ares["analysis_path"]).read_text(encoding="utf-8"))
    assert adoc["key_secondary_all_29"]["decomposition_exact_match"] is True
    assert adoc["negative_scope_draw_5"]["candidate"]["precision"] is None
    assert adoc["verdict"]["all_l2_passed"] is True
    md_text = pathlib.Path(ares["report_path"]).read_text(encoding="utf-8")
    assert "松尾芭蕉" not in md_text
    assert "遠山の峰" not in md_text


def test_11_closure_01_to_05_accuracy_scale_tie_ba_loco_and_original_errata(tmp_path: pathlib.Path) -> None:
    inputs = _write_synthetic_60_inputs(tmp_path / "inputs")
    out_root = tmp_path / "run_out"
    cloop.run_mode_split(inputs, out_root, seed=20261231)
    key_p = out_root / "PRIVATE_KEY" / "split_and_key_private.json"
    key_doc = json.loads(key_p.read_text(encoding="utf-8"))
    ho_entries = {pid: m for pid, m in key_doc["entries"].items() if m["split"] == "holdout"}
    decided_pids = sorted(pid for pid, m in ho_entries.items() if m["stratum"] != "utaawase_draw")
    flip_set = set(decided_pids[:6])  # v0 wrong on 6 decided pairs (12 judgments), plus 1 False TIE on v0!
    false_tie_pid = decided_pids[0]

    def api_fn(ver: str, pid: str, order: str, genre: str, ta: str, tb: str, model: str) -> dict:
        m = ho_entries[pid]
        gold = cloop._gold_winning_role(m["gold_label"])
        shown_a, shown_b = (m["A_role"], m["B_role"]) if order == "AB" else (m["B_role"], m["A_role"])
        if gold == "TIE":
            pref = "A" if shown_a == "left" else "B"  # 0 TIE hits on both v0 and v1
        elif ver == "v0" and pid == false_tie_pid and order == "AB":
            pref = "TIE"  # 1 False TIE on v0 -> specificity=47/48, tie_balanced_accuracy=47/96!
        else:
            right_pref = "A" if shown_a == gold else "B"
            wrong_pref = "B" if right_pref == "A" else "A"
            pref = wrong_pref if (ver == "v0" and pid in flip_set) else right_pref
        return {
            "model_requested": model,
            "model_version": f"{model}-mock",
            "finish_reason": "STOP",
            "usage_metadata": {"prompt_token_count": 200, "candidates_token_count": 60, "thoughts_token_count": 20},
            "parsed": {
                "pair_id": pid,
                "preference": pref,
                "scores_A": {"comprehension_1to7": 6, "naturalness_form_1to7": 6, "resonance_peak_1to7": 6},
                "scores_B": {"comprehension_1to7": 5, "naturalness_form_1to7": 5, "resonance_peak_1to7": 5},
                "reason": "CLOSURE検証応答。",
            },
        }

    cloop.run_mode_holdout_interleaved(
        out_root=out_root, rubric_a_path=RUBRIC_V0, rubric_b_path=RUBRIC_V1, seed=20270101, api_fn=api_fn
    )

    # Plant a pre-existing original analysis & report to verify CLOSURE-05 _original preservation & invariance check
    orig_stub_json = out_root / "PRIVATE_KEY" / "holdout_final_analysis_v0_vs_v1.json"
    orig_stub_md = out_root / "PUBLIC_BLIND" / "holdout_final_report_v0_vs_v1.md"
    orig_stub_json.write_bytes(
        json.dumps(
            {
                "primary_decided_24": {
                    "delta_decisive": 12,
                    "exact_sign_flip": {"p_value_two_sided": 2.0 / 64.0},
                },
                "verdict": {"level": 3},
            }
        ).encode("utf-8")
    )
    orig_stub_md.write_bytes(b"# Original stub report\n")

    ares = cloop.run_mode_holdout_analyze(
        out_root=out_root, baseline_rubric_version="v0", candidate_rubric_version="v1", bootstrap_reps=2000, seed=20270101
    )
    adoc = json.loads(pathlib.Path(ares["corrected_analysis_path"]).read_text(encoding="utf-8"))

    # CLOSURE-01 / CLOSURE-04: Accuracy scale & exact convolution CI
    p24 = adoc["primary_decided_24"]
    assert p24["Delta_D"] == pytest.approx(12.0 / 48.0)
    assert p24["delta_accuracy"] == pytest.approx(0.25)
    assert p24["delta_percentage_points"] == pytest.approx(25.0)
    assert p24["delta_mean_correct_count_per_prototype"] == pytest.approx(0.5)
    assert p24["exact_empirical_prototype_percentile_ci_accuracy"]["ci_low"] <= 0.25
    assert p24["exact_empirical_prototype_percentile_ci_accuracy"]["ci_high"] >= 0.25

    # CLOSURE-02: True TIE Balanced Accuracy (v0 = 47/96, v1 = 0.5, precision = None)
    neg_base = adoc["negative_scope_draw_5"]["baseline"]
    neg_cand = adoc["negative_scope_draw_5"]["candidate"]
    assert neg_base["tp"] == 0 and neg_base["fp"] == 1 and neg_base["fn"] == 10 and neg_base["tn"] == 47
    assert neg_base["tie_balanced_accuracy"] == pytest.approx(47.0 / 96.0, abs=1e-6)
    assert neg_cand["tp"] == 0 and neg_cand["fp"] == 0 and neg_cand["fn"] == 10 and neg_cand["tn"] == 48
    assert neg_cand["tie_balanced_accuracy"] == pytest.approx(0.5)
    assert neg_cand["precision"] is None

    # CLOSURE-03 / F-15 / F-16: Multi-contest LOCO == COMPLETED, LOAO table, transition sum == 29
    loco = adoc["sensitivity_analyses"]["leave_one_contest_out_utaawase_decided_10"]
    assert loco["loco_status"] == "COMPLETED"
    assert loco["n_contests"] == 10
    assert len(loco["per_contest_exclusions"]) == 10
    loao = adoc["sensitivity_analyses"]["leave_one_author_out_revision_14"]
    assert len(loao["per_author_exclusions"]) == loao["n_authors"]
    trans = adoc["position_and_bias"]["consistency_transition_29"]
    assert sum(trans.values()) == 29

    # CLOSURE-05: _original backups, errata, closure_manifest
    assert (out_root / "PRIVATE_KEY" / "holdout_final_analysis_v0_vs_v1_original.json").is_file()
    assert (out_root / "PUBLIC_BLIND" / "holdout_final_report_v0_vs_v1_original.md").is_file()
    errata = json.loads(pathlib.Path(ares["errata_path"]).read_text(encoding="utf-8"))
    assert errata["primary_invariance"]["unchanged_from_original"] is True
    cman = json.loads(pathlib.Path(ares["closure_manifest_path"]).read_text(encoding="utf-8"))
    assert cman["sealed_sha256"]["eval_log_v0_holdout.jsonl"] is not None
    assert cman["sealed_sha256"]["holdout_final_analysis_v0_vs_v1_corrected_v1.json"] is not None

    # Single-contest LOCO branch -> NOT_ESTIMABLE_SINGLE_OBSERVED_CONTEST
    for m in key_doc["entries"].values():
        if m["split"] == "holdout" and m["stratum"] == "utaawase_decided":
            m["source"] = "単一歌合テスト"
    key_p.write_bytes((json.dumps(key_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    ares_single = cloop.run_mode_holdout_analyze(
        out_root=out_root, baseline_rubric_version="v0", candidate_rubric_version="v1", bootstrap_reps=200, seed=20270101
    )
    adoc_single = json.loads(pathlib.Path(ares_single["corrected_analysis_path"]).read_text(encoding="utf-8"))
    assert adoc_single["sensitivity_analyses"]["leave_one_contest_out_utaawase_decided_10"]["loco_status"] == "NOT_ESTIMABLE_SINGLE_OBSERVED_CONTEST"




