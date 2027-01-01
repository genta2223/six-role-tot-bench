"""Gate E Core + Stress Tests: 1,080 cross-duo pair scan, min-edit vertex cover, alt switch & regen cap."""

from __future__ import annotations

import copy
import pathlib
import sys
from typing import Any

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from allocate_blocks import allocate_exclusive_48_topics  # noqa: E402
from build_registry import build_duo_registry  # noqa: E402
from resolve_conflicts import detect_cross_duo_conflicts, resolve_blueprint_conflicts  # noqa: E402
from run_virtual_m1_v2 import _mk_mock_blueprint  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def _make_clean_48() -> list[dict[str, Any]]:
    reg = build_duo_registry(seed=20270101)
    topics = allocate_exclusive_48_topics(reg, seed=20270101)
    bps = []
    seq = 1
    for d in reg["duos"]:
        for sr in ("A", "B", "C"):
            bps.append(_mk_mock_blueprint(d, sr, topics["assignments"][d["duo_id"]][sr], seq))
            seq += 1
    return bps


def test_01_checks_exactly_1080_cross_duo_pairs() -> None:
    bps = _make_clean_48()
    scan = detect_cross_duo_conflicts(bps)
    _expect(scan["cross_duo_pairs_checked"] == 1080, f"Expected 1,080 cross-duo pairs, got {scan['cross_duo_pairs_checked']}")
    _expect(scan["total_issues"] == 0, f"Clean 48 should have 0 issues: {scan}")


def test_02_resolves_pair_conflict_with_zero_api_alt_switch() -> None:
    bps = _make_clean_48()
    # Inject cross-duo overlap between V2_D01_A and V2_D02_A
    bps[3]["primary_plan"]["core_idea"] = bps[0]["primary_plan"]["core_idea"]
    bps[3]["primary_plan"]["abnormal_rule"] = bps[0]["primary_plan"]["abnormal_rule"]
    res = resolve_blueprint_conflicts(bps)
    _expect(res["status"] == "BLUEPRINTS_LOCKED", f"Expected resolved lock: {res}")
    _expect(res["alt_switches_used"] == 1 and res["regens_used"] == 0, f"Expected 1 alt switch & 0 API regen: {res}")


def test_03_min_edit_vertex_cover_picks_hub_node_first() -> None:
    bps = _make_clean_48()
    # Make BP_V2_D01_A collide with 3 other duos -> hub degree 3, should switch only BP_V2_D01_A (1 edit)!
    hub_core = "共通の衝突中心発想ハブテスト企画"
    hub_rule = "共通の衝突異常規則ハブテスト規定"
    for idx in (0, 3, 6, 9):
        bps[idx]["primary_plan"]["core_idea"] = hub_core
        bps[idx]["primary_plan"]["abnormal_rule"] = hub_rule
    # Only make hub's alt_plan clean; wait—all alt_plans are already distinct!
    # With hub colliding against 3, switching hub alone leaves 3 pairwise collisions among (3,6,9).
    # Instead collide (0 with 3) and (0 with 6) with distinct shared pairs? Easy: give 3 & 6 different pairs with 0?
    # Better: 0 shares core+rule with 3 and core+punch with 6 (while 3 and 6 do not collide with each other!)
    bps = _make_clean_48()
    bps[0]["primary_plan"]["core_idea"] = "共通中心発想ハブ案"
    bps[3]["primary_plan"]["core_idea"] = "共通中心発想ハブ案"
    bps[6]["primary_plan"]["core_idea"] = "共通中心発想ハブ案"
    bps[3]["primary_plan"]["abnormal_rule"] = bps[0]["primary_plan"]["abnormal_rule"]
    bps[6]["primary_plan"]["punchline_structure"] = bps[0]["primary_plan"]["punchline_structure"]
    res = resolve_blueprint_conflicts(bps)
    _expect(res["status"] == "BLUEPRINTS_LOCKED" and res["alt_switches_used"] == 1, f"Vertex cover should fix hub in 1 switch: {res}")
    _expect(res["audit_log"][0]["blueprint_id"] == bps[0]["blueprint_id"], f"Should pick hub node: {res['audit_log']}")


def test_04_stress_exhausted_alts_triggers_bounded_regen() -> None:
    bps = _make_clean_48()
    # Contaminate primary AND both alt plans of BP_V2_D01_A with forbidden template
    bad = "月額サブスクの解約窓口で引き止めアンケートが延々続く"
    bps[0]["primary_plan"]["core_idea"] = bad
    bps[0]["alt_plans"][0]["core_idea"] = bad
    bps[0]["alt_plans"][1]["core_idea"] = bad

    def _regen(bp: dict[str, Any], reasons: list[str]) -> dict[str, Any]:
        nb = copy.deepcopy(bp)
        nb["primary_plan"]["core_idea"] = "完全に新規の夜行バス座席交渉企画"
        return nb

    res = resolve_blueprint_conflicts(bps, regen_fn=_regen, max_global_regens=4)
    _expect(res["status"] == "BLUEPRINTS_LOCKED" and res["regens_used"] == 1, f"Expected 1 bounded regen: {res}")


def test_05_stress_unresolved_over_regen_cap_halts_before_scoring() -> None:
    bps = _make_clean_48()
    bad = "月額サブスクの解約窓口で引き止めアンケートが延々続く"
    for i in range(5):
        bps[i * 3]["primary_plan"]["core_idea"] = bad
        bps[i * 3]["alt_plans"][0]["core_idea"] = bad
        bps[i * 3]["alt_plans"][1]["core_idea"] = bad
    res = resolve_blueprint_conflicts(bps, regen_fn=None, max_global_regens=4)
    _expect(res["status"] == "HOLD_BEFORE_SCORING" and res["remaining_issues"] > 0, f"Expected HOLD_BEFORE_SCORING: {res}")


def test_06_stress_forbidden_template_switch_clears_without_api() -> None:
    bps = _make_clean_48()
    bps[0]["primary_plan"]["core_idea"] = "魔王城の最終決戦で四天王と帰宅時間の予定を調整する"
    res = resolve_blueprint_conflicts(bps)
    _expect(res["status"] == "BLUEPRINTS_LOCKED" and res["alt_switches_used"] == 1 and res["regens_used"] == 0, f"Got: {res}")
