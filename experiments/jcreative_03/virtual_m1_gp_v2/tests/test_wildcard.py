"""Gate E Core Tests: Wildcard 2+1 shortlist, no AI rank floor on distinctiveness, zero origin leak."""

from __future__ import annotations

import pathlib
import sys

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_diagnostics import run_distinctiveness_sensitivity  # noqa: E402
from select_wildcard_shortlist import compute_distinctiveness_score, select_wildcard_shortlist_2_plus_1  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def _sample_cdoi_matrix(all_16: list[str], unique_duo: str) -> dict[tuple[str, str], float]:
    mat: dict[tuple[str, str], float] = {}
    for i, a in enumerate(all_16):
        for j, b in enumerate(all_16):
            if i < j:
                mat[(a, b)] = 5.0 if unique_duo in (a, b) else 32.0
    return mat


def test_01_distinctiveness_formula_exact_60_40() -> None:
    all_4 = ["D1", "D2", "D3", "D4"]
    mat = {("D1", "D2"): 40.0, ("D1", "D3"): 30.0, ("D1", "D4"): 20.0}
    res = compute_distinctiveness_score("D1", mat, all_4)
    # max=40, mean_top3=(40+30+20)/3=30 -> 100 - (0.6*40 + 0.4*30) = 100 - 36 = 64.0
    _expect(abs(res["distinctiveness"] - 64.0) < 1e-12, f"Expected 64.0, got {res}")


def test_02_wildcard_selects_ai_top2_and_distinctiveness_with_no_ai_floor() -> None:
    all_16 = [f"V2_D{i:02d}" for i in range(1, 17)]
    elim_8 = all_16[8:]
    # Put V2_D16 at dead last (rank 8.0) in AI re-eval, but most distinctive! Must still win Distinctiveness slot!
    rk = {d: float(i) for i, d in enumerate(elim_8, 1)}
    mat = _sample_cdoi_matrix(all_16, unique_duo="V2_D16")
    res = select_wildcard_shortlist_2_plus_1(elim_8, rk, rk, rk, rk, mat, all_16, all_16, seed=20270101)
    _expect(res["ai_top2_duo_ids"] == ["V2_D09", "V2_D10"], f"Wrong AI top 2: {res['ai_top2_duo_ids']}")
    _expect(res["distinctiveness_duo_id"] == "V2_D16", f"Distinctiveness must ignore AI rank floor: {res['distinctiveness_duo_id']}")
    _expect(res["pure_ai_top3_shadow_ids"] == ["V2_D09", "V2_D10", "V2_D11"], "Wrong PURE_AI_TOP3 shadow")


def test_03_wildcard_rank_sum_36_guard() -> None:
    all_16 = [f"V2_D{i:02d}" for i in range(1, 17)]
    elim_8 = all_16[8:]
    bad_rk = {d: 1.0 for d in elim_8}
    mat = _sample_cdoi_matrix(all_16, "V2_D16")
    with pytest.raises(ValueError, match="WILDCARD_RANK_SUM_NOT_36"):
        select_wildcard_shortlist_2_plus_1(elim_8, bad_rk, bad_rk, bad_rk, bad_rk, mat, all_16, all_16)


def test_04_wildcard_public_shortlist_hides_slot_origin() -> None:
    all_16 = [f"V2_D{i:02d}" for i in range(1, 17)]
    elim_8 = all_16[8:]
    rk = {d: float(i) for i, d in enumerate(elim_8, 1)}
    mat = _sample_cdoi_matrix(all_16, "V2_D16")
    res = select_wildcard_shortlist_2_plus_1(elim_8, rk, rk, rk, rk, mat, all_16, all_16, seed=20270101)
    _expect(res["public_blind_ids"] == ["WC_1", "WC_2", "WC_3"], f"Expected opaque WC_1..3: {res['public_blind_ids']}")


def test_05_judge_gap_is_diagnostic_only() -> None:
    all_16 = [f"V2_D{i:02d}" for i in range(1, 17)]
    elim_8 = all_16[8:]
    rk_g = {d: float(i) for i, d in enumerate(elim_8, 1)}
    rk_c = {d: float(9 - i) for i, d in enumerate(elim_8, 1)}
    mat = _sample_cdoi_matrix(all_16, "V2_D16")
    res = select_wildcard_shortlist_2_plus_1(elim_8, rk_g, rk_g, rk_c, rk_c, mat, all_16, all_16)
    _expect(all("judge_gap_diagnostic" in r for r in res["reeval_table"]), "JudgeGap diagnostic must be recorded")


def test_06_distinctiveness_sensitivity_analysis() -> None:
    all_16 = [f"V2_D{i:02d}" for i in range(1, 17)]
    rem_6 = all_16[10:]
    mat = _sample_cdoi_matrix(all_16, "V2_D16")
    sens = run_distinctiveness_sensitivity(rem_6, mat, all_16)
    _expect(sens["winners"]["official_60_40"] == "V2_D16" and sens["stable_under_minor_weight_jitter"] is True, f"Got: {sens}")
