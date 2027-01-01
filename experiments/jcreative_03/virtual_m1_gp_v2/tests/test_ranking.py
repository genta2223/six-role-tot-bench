"""Gate E Core + Stress Tests: Generic N=4 / N=9 / N=3 ranking, sums (6/36/450), shadows, tiebreaks."""

from __future__ import annotations

import itertools
import pathlib
import sys

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from compute_official_results import (  # noqa: E402
    aggregate_pairwise_round_robin,
    compute_final_9_with_shadows,
    compute_generic_n_ranking,
    compute_semifinal_block_results,
    decide_grand_final_champion,
)


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def _mk_rr_records(ids: list[str], all_tie: bool = False) -> list[dict[str, str]]:
    recs = []
    for u, v in itertools.combinations(ids, 2):
        for ord_ in ("AB", "BA"):
            pref = "TIE" if all_tie else ("A" if ord_ == "AB" else "B")
            recs.append({"pair_key": f"{u}__{v}", "u": u, "v": v, "order": ord_, "preference": pref})
    return recs


def test_01_semifinal_n4_points_sum_6_and_rank_sum_10() -> None:
    ids = ["D1", "D2", "D3", "D4"]
    agg = aggregate_pairwise_round_robin(ids, _mk_rr_records(ids))
    _expect(abs(agg["total_points_sum"] - 6.0) < 1e-9, f"Expected points sum 6.0, got {agg['total_points_sum']}")
    _expect(abs(agg["rank_sum"] - 10.0) < 1e-9, f"Expected rank sum 10.0, got {agg['rank_sum']}")
    rc = {"D1": 1.0, "D2": 2.0, "D3": 3.0, "D4": 4.0}
    res = compute_semifinal_block_results(ids, agg["ranks"], rc, agg["head_to_head"], ids)
    _expect(res["direct_qualifiers"] == ["D1", "D2"] and res["eliminated"] == ["D3", "D4"], f"Got: {res}")


def test_02_final_n9_points_sum_36_rank_sum_45_and_official_sum_450() -> None:
    ids = [f"F{i}" for i in range(1, 10)]
    agg = aggregate_pairwise_round_robin(ids, _mk_rr_records(ids))
    _expect(abs(agg["total_points_sum"] - 36.0) < 1e-9, f"Expected 36.0, got {agg['total_points_sum']}")
    _expect(abs(agg["rank_sum"] - 45.0) < 1e-9, f"Expected 45.0, got {agg['rank_sum']}")
    rc = {d: float(i) for i, d in enumerate(ids, 1)}
    rh = {d: float(10 - i) for i, d in enumerate(ids, 1)}
    res = compute_final_9_with_shadows(ids, agg["ranks"], rc, rh, agg["head_to_head"], ids)
    off = res["official"]
    _expect(abs(off["official_points_sum"] - 450.0) < 1e-9, f"Expected official points sum 450.0, got {off['official_points_sum']}")


def test_03_final_n9_formula_exact_match_100_27_minus_sum_div_24() -> None:
    ids = [f"F{i}" for i in range(1, 10)]
    rg = {d: float(i) for i, d in enumerate(ids, 1)}
    rc = {d: float(i) for i, d in enumerate(ids, 1)}
    rh = {d: float(i) for i, d in enumerate(ids, 1)}
    res = compute_final_9_with_shadows(ids, rg, rc, rh, {}, ids)
    for r in res["official"]["standings"]:
        br = r["block_ranks"]
        expected = 100.0 * (27.0 - br["gemini"] - br["chatgpt"] - br["human"]) / 24.0
        _expect(abs(r["official_score_unrounded"] - expected) < 1e-12, f"Formula mismatch for {r}")


def test_04_human_balanced_shadow_25_25_50_shifts_weight_to_human() -> None:
    ids = [f"F{i}" for i in range(1, 10)]
    rg = {d: float(i) for i, d in enumerate(ids, 1)}
    rc = {d: float(i) for i, d in enumerate(ids, 1)}
    rh = {d: float(10 - i) for i, d in enumerate(ids, 1)}  # Human strongly prefers F9
    res = compute_final_9_with_shadows(ids, rg, rc, rh, {}, ids)
    hb_top = res["HUMAN_BALANCED_SHADOW"]["standings"][0]["duo_id"]
    off_top = res["official"]["standings"][0]["duo_id"]
    _expect(off_top == "F1" and hb_top in ("F1", "F9"), f"Unexpected shadow shift: off={off_top}, hb={hb_top}")
    # Verify exact 25/25/50 value for F9: G=9, C=9, H=1 -> 100 * (0.25*0 + 0.25*0 + 0.50*1) = 50.0
    f9_hb = next(r for r in res["HUMAN_BALANCED_SHADOW"]["standings"] if r["duo_id"] == "F9")
    _expect(abs(f9_hb["official_score_unrounded"] - 50.0) < 1e-12, f"Expected 50.0 for F9 in 25/25/50 shadow: {f9_hb}")


def test_05_stress_all_tie_n9_resolves_deterministically_by_tiebreak_lock() -> None:
    ids = [f"F{i}" for i in range(1, 10)]
    agg = aggregate_pairwise_round_robin(ids, _mk_rr_records(ids, all_tie=True))
    tb = list(reversed(ids))
    res = compute_generic_n_ranking(ids, {"g": agg["ranks"], "c": agg["ranks"], "h": agg["ranks"]}, {"g": 1/3, "c": 1/3, "h": 1/3}, agg["head_to_head"], tb)
    _expect([r["duo_id"] for r in res["standings"]] == tb, "All-tie must follow pre-frozen tiebreak_lock order")


def test_06_grand_final_majority_vote() -> None:
    f3 = ["X", "Y", "Z"]
    perms = [["Y", "X", "Z"]] * 6
    res = decide_grand_final_champion(f3, perms, {"Y": 1.0, "X": 2.0, "Z": 3.0}, {"X": 1.0, "Y": 2.0, "Z": 3.0}, f3)
    _expect(res["champion_duo_id"] == "Y" and res["decided_by"] == "MAJORITY_VOTE", f"Got: {res}")


def test_07_stress_grand_final_1_1_1_tiebreak() -> None:
    f3 = ["X", "Y", "Z"]
    perms = [["X", "Y", "Z"]] * 6
    res = decide_grand_final_champion(
        f3, perms,
        {"Y": 1.0, "X": 2.0, "Z": 3.0},
        {"Z": 1.0, "X": 2.0, "Y": 3.0},
        ["Z", "Y", "X"],
    )
    # Rank sums: X=1+2+2=5, Y=2+1+3=6, Z=3+3+1=7 -> X wins!
    _expect(res["champion_duo_id"] == "X" and res["decided_by"] == "TIEBREAK_1_1_1", f"Got: {res}")


def test_08_invalid_block_rank_sum_rejected() -> None:
    ids = ["D1", "D2", "D3", "D4"]
    bad = {"D1": 1.0, "D2": 1.0, "D3": 1.0, "D4": 1.0}
    with pytest.raises(ValueError, match="BLOCK_RANK_SUM_INVALID"):
        compute_generic_n_ranking(ids, {"g": bad}, {"g": 1.0}, {}, ids)
