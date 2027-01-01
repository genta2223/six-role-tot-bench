"""Gate E Core Tests: Gate C metadata resolution, forbidden core-idea templates, blueprint schema."""

from __future__ import annotations

import pathlib
import sys

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from allocate_blocks import allocate_exclusive_48_topics  # noqa: E402
from build_registry import build_duo_registry  # noqa: E402
from run_virtual_m1_v2 import _mk_mock_blueprint  # noqa: E402
from validate_blueprints import load_forbidden_templates, match_forbidden_templates, validate_all_48_blueprints, validate_single_blueprint  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def test_01_gate_c_slot7_r1_multi_label_resolved() -> None:
    cfg = load_forbidden_templates()
    gc = cfg["gate_c_resolution"]
    _expect(gc["target_work"] == "SLOT_7_R1" and gc["status"] == "RESOLVED", f"Bad Gate C: {gc}")
    _expect(gc["primary_topic"] == "DEMON_KING_FINAL_BATTLE", "Wrong primary_topic")
    _expect(gc["multi_label_allowed"] is True and len(gc["topic_cluster_ids"]) >= 2, "Multi-label must be recorded")
    _expect(len(cfg["v1_topic_index_16"]) == 16, "Expected all 16 V1 works indexed")


def test_02_seven_forbidden_templates_present() -> None:
    cfg = load_forbidden_templates()
    ids = {t["template_id"] for t in cfg["forbidden_templates"]}
    expected = {
        "SUBSCRIPTION_CANCELLATION_RETENTION",
        "DEMON_KING_FINAL_BATTLE",
        "SOCIAL_DINNER_PROMISE_LITERALIZATION",
        "REFRIGERATOR_LAST_BITE_OWNERSHIP",
        "REPEATING_DAY_TIME_LOOP",
        "GARBAGE_SORTING_RULE_ESCALATION",
        "HOUSEWORK_FAIRNESS_SCORING",
    }
    _expect(ids == expected, f"Forbidden templates mismatch: {ids}")


def test_03_single_word_not_banned_core_idea_banned() -> None:
    # Single word "冷蔵庫" alone MUST NOT trigger ban
    hits_single = match_forbidden_templates("引っ越し見積もりで冷蔵庫の搬入幅を測る掛け合い")
    _expect(hits_single == [], f"Single word must NOT trigger ban: {hits_single}")
    # Core idea match (>=2 cue groups) MUST trigger ban
    hits_core = match_forbidden_templates("冷蔵庫の残り一口を放置する暗黙のルールと所有権の心理戦")
    _expect("REFRIGERATOR_LAST_BITE_OWNERSHIP" in hits_core, f"Core idea must trigger ban: {hits_core}")


def test_04_forbidden_template_blocks_blueprint_validation() -> None:
    reg = build_duo_registry(seed=20270101)
    topics = allocate_exclusive_48_topics(reg, seed=20270101)
    bp = _mk_mock_blueprint(reg["duos"][0], "A", topics["assignments"]["V2_D01"]["A"], 1)
    bp["primary_plan"]["core_idea"] = "月額サブスクの解約窓口で引き止めアンケートが延々続く騒動"
    ok, errs = validate_single_blueprint(bp)
    _expect(not ok and any("SUBSCRIPTION_CANCELLATION_RETENTION" in e for e in errs), f"Expected template block: {errs}")


def test_05_missing_required_plan_field_rejected() -> None:
    reg = build_duo_registry(seed=20270101)
    topics = allocate_exclusive_48_topics(reg, seed=20270101)
    bp = _mk_mock_blueprint(reg["duos"][0], "A", topics["assignments"]["V2_D01"]["A"], 1)
    bp["primary_plan"]["punchline_structure"] = ""
    ok, errs = validate_single_blueprint(bp)
    _expect(not ok and any("MISSING_PLAN_FIELD:punchline_structure" in e for e in errs), f"Expected missing field error: {errs}")


def test_06_validate_all_48_blueprints_clean_and_duplicate_leaf_rejected() -> None:
    reg = build_duo_registry(seed=20270101)
    topics = allocate_exclusive_48_topics(reg, seed=20270101)
    bps = []
    seq = 1
    for d in reg["duos"]:
        for sr in ("A", "B", "C"):
            bps.append(_mk_mock_blueprint(d, sr, topics["assignments"][d["duo_id"]][sr], seq))
            seq += 1
    res_ok = validate_all_48_blueprints(bps)
    _expect(res_ok["passed"] is True and res_ok["checked_count"] == 48, f"Clean 48 should pass: {res_ok}")

    bps[1]["topic_leaf_id"] = bps[0]["topic_leaf_id"]
    res_dup = validate_all_48_blueprints(bps)
    _expect(res_dup["passed"] is False and any("DUPLICATE_TOPIC_LEAF" in e for e in res_dup["errors"]), f"Expected dup leaf error: {res_dup}")
