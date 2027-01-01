"""Gate E Core Tests: CDOI_V1_LIGHT weights, 50.0 boundary, hard gates, symmetry, Gate D 56-pair calibration."""

from __future__ import annotations

import pathlib
import sys

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from calibrate_cdoi_gate_d import _mk_script, run_gate_d_calibration  # noqa: E402
from compute_cdoi_light import compute_cdoi_pair, evaluate_cdoi_decision_from_components, load_cdoi_config, longest_common_substring_chars  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def test_01_cdoi_weights_sum_to_1_and_frozen_corpus() -> None:
    cfg = load_cdoi_config()
    w = cfg["weights"]
    _expect(abs(sum(w.values()) - 1.0) < 1e-12, f"Weights must sum to 1.0: {w}")
    _expect(w["O1_surface"] == 0.10 and w["O2_premise"] == 0.35 and w["O3_progression"] == 0.20 and w["O4_punchline"] == 0.25 and w["O5_rhythm_and_technique"] == 0.10, "Exact weights mismatch")
    _expect(cfg["frozen_reference_corpus"]["retrain_during_tournament"] is False, "Must forbid retraining during tournament")


def test_02_boundary_50_exact_pass_and_50_000001_ng() -> None:
    val_eq, st_eq = evaluate_cdoi_decision_from_components(0.5, 0.5, 0.5, 0.5, 0.5)
    _expect(abs(val_eq - 50.0) < 1e-12 and st_eq == "PASS", f"50.000000 must PASS, got {val_eq} {st_eq}")
    val_gt, st_gt = evaluate_cdoi_decision_from_components(0.5, 0.5, 0.5, 0.5, 0.5000001)
    _expect(val_gt > 50.0 and st_gt == "NG", f"50.000001 must NG, got {val_gt} {st_gt}")


def test_03_exact_duplicate_and_long_span_hard_gates() -> None:
    s1 = _mk_script("S1", "D1", "夜行バスのリクライニングを分度器で測り続ける男と注意する相方", "夜行バス角度測定", "分度器交渉", "全員水平就寝", ["T01"])
    s2 = _mk_script("S2", "D2", "夜行バスのリクライニングを分度器で測り続ける男と注意する相方", "夜行バス角度測定", "分度器交渉", "全員水平就寝", ["T01"])
    r = compute_cdoi_pair(s1, s2)
    _expect(r["status"] == "NG" and "EXACT_NORMALIZED_DUPLICATE" in r["hard_gate_triggers"], f"Expected exact dup NG: {r}")

    span = "受付の前で持ち物を全部並べて角度を定規で測り続けてから印鑑の濃さを五段階で審査する異常な手順"
    _expect(longest_common_substring_chars(span, "別文" + span + "末尾") == len(span), "LCS exact check failed")


def test_04_missing_feature_never_silent_pass_returns_hold() -> None:
    s1 = _mk_script("S1", "D1", "台本Aの本文", "前提A", "展開A", "オチA", ["T01"])
    s2 = _mk_script("S2", "D2", "台本Bの本文", "前提B", "展開B", "", ["T02"])
    r = compute_cdoi_pair(s1, s2)
    _expect(r["status"] == "HOLD" and "MISSING_FEATURE_HOLD" in r["hard_gate_triggers"] and r["cdoi_unrounded"] is None, f"Expected HOLD: {r}")


def test_05_same_duo_persona_allowed_but_core_reuse_ng() -> None:
    s_a = _mk_script("S1", "D1", "図書館の予約本受け取り期限を秒単位で交渉する話", "図書館予約期限の秒単位交渉", "裁判形式陳述", "自分のメモ帳だったオチ", ["T01", "T02"], 36)
    s_b = _mk_script("S2", "D1", "火星移住区の町内運動会で重力調整を議論する話", "火星運動会の重力公平議論", "軌道計算変更", "玉が衛星軌道に乗るオチ", ["T01", "T02"], 36)
    r_ok = compute_cdoi_pair(s_a, s_b)
    _expect(r_ok["status"] == "PASS", f"Same duo distinct script must PASS: {r_ok}")

    s_reuse = _mk_script("S3", "D1", "別の言い回しだが図書館の予約本受け取り期限を秒単位で交渉する話", "図書館予約期限の秒単位交渉", "裁判形式陳述", "自分のメモ帳だったオチ", ["T01", "T02"], 36)
    r_ng = compute_cdoi_pair(s_a, s_reuse)
    _expect(r_ng["status"] == "NG" and "SAME_DUO_SCRIPT_REUSE" in r_ng["hard_gate_triggers"], f"Same duo core reuse must NG: {r_ng}")


def test_06_cdoi_symmetry_exact() -> None:
    s1 = _mk_script("S1", "D1", "商店街の福引ガラガラ回転速度を物理学で語る", "福引物理学", "黒板講義化", "白玉が隣町まで転がる", ["T02", "T05"], 34)
    s2 = _mk_script("S2", "D2", "銭湯の電気風呂をソムリエ口調で語る", "電気風呂ソムリエ", "産地と年代講義", "電源が切れていたオチ", ["T05", "T09"], 40)
    r12 = compute_cdoi_pair(s1, s2)
    r21 = compute_cdoi_pair(s2, s1)
    _expect(abs(r12["cdoi_unrounded"] - r21["cdoi_unrounded"]) < 1e-12 and r12["status"] == r21["status"], "CDOI must be strictly symmetric")


def test_07_gate_d_56_anchor_calibration_all_criteria_pass() -> None:
    res = run_gate_d_calibration()
    _expect(res["total_anchors"] == 56 and res["dev_count"] == 28 and res["holdout_count"] == 28, f"Expected 56 (28/28): {res}")
    _expect(res["gate_d_passed"] is True, f"Gate D failed checks: {res['checks']}")


def test_08_stress_extreme_punctuation_normalization() -> None:
    s1 = _mk_script("S1", "D1", "A: 今日は、すごい！！「本当に？」", "前提A", "展開A", "オチA", ["T01"])
    s2 = _mk_script("S2", "D2", "A: 今日はすごい本当に", "前提A", "展開A", "オチA", ["T01"])
    r = compute_cdoi_pair(s1, s2)
    _expect(r["status"] == "NG" and "EXACT_NORMALIZED_DUPLICATE" in r["hard_gate_triggers"], f"Punctuation-only diff must trigger exact dup: {r}")
