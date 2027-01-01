"""Gate E Core Tests: Human/ChatGPT blind pack zero-leak, 0-4 secondary ratings, 9-work center-fixed diagnostic."""

from __future__ import annotations

import pathlib
import sys

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from export_blind_packs import build_chatgpt_reverse_packs, build_human_reader_html, validate_blind_zero_leak  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def test_01_wildcard_reader_first_read_deja_vu_not_applicable_and_zero_leak() -> None:
    entries = [{"blind_id": f"WC_{i}", "script_text": f"A: 台本{i}だよ。\nB: 本当かよ！"} for i in range(1, 4)]
    h = build_human_reader_html("敗者復活戦", "WILDCARD", entries, "wildcard_ballot.json", first_read_no_deja_vu=True)
    _expect("NOT_APPLICABLE" in h, "First-read wildcard reader must mark deja_vu as NOT_APPLICABLE")
    _expect("笑い度(0-4)" in h and "もう1本読みたいか(0-4)" in h, "Missing 0-4 secondary rating controls")
    ok, errs = validate_blind_zero_leak([h], extra_secrets=["金曜の傘立て", "商店街クロック"])
    _expect(ok, f"Unexpected leak: {errs}")


def test_02_final_reader_includes_post_reveal_survey_and_deja_vu_0_4() -> None:
    entries = [{"blind_id": f"F9_{i:02d}", "script_text": f"A: 決勝台本{i}。\nB: すごいな！"} for i in range(1, 10)]
    h = build_human_reader_html("決勝9組", "FINAL", entries, "round1_ballot.json", first_read_no_deja_vu=False, include_post_reveal_survey=True)
    _expect("既視感(0-4)" in h, "Final reader must include 0-4 deja_vu input")
    _expect("事後認識アンケート" in h, "Final reader must include post-reveal survey section")


def test_03_chatgpt_9work_reverse_records_center_fixed_5th_item() -> None:
    entries = [{"duo_id": f"V2_D{i:02d}", "script_text": f"A: 演目{i}\nB: 返し{i}"} for i in range(1, 10)]
    packs = build_chatgpt_reverse_packs(entries, "決勝9組評価", "CGF9A", "CGF9B")
    _expect(packs["center_fixed_position_1based"] == 5, f"Expected 5th position center-fixed, got {packs['center_fixed_position_1based']}")
    _expect(packs["center_fixed_duo_id"] == "V2_D05", f"Expected V2_D05 at center, got {packs['center_fixed_duo_id']}")
    _expect(packs["map_a"]["CGF9A_05"] == packs["map_b"]["CGF9B_05"] == "V2_D05", "5th item must match in forward & reverse packs")


def test_04_blind_leak_validator_catches_strategy_origin_and_stage_names() -> None:
    ok, errs = validate_blind_zero_leak(["独自性枠のS2_SIX_ROLEコンビ 金曜の傘立て"], extra_secrets=["金曜の傘立て"])
    _expect(not ok and len(errs) >= 3, f"Expected multiple leaks detected: {errs}")


def test_05_chatgpt_reverse_packs_zero_leak() -> None:
    entries = [{"duo_id": f"V2_D{i:02d}", "script_text": f"A: こんにちは{i}\nB: こんばんは{i}"} for i in range(1, 10)]
    packs = build_chatgpt_reverse_packs(entries, "決勝9組評価", "CGF9A", "CGF9B")
    ok, errs = validate_blind_zero_leak([packs["pack_a_md"], packs["pack_b_md"]], extra_secrets=[f"V2_D{i:02d}" for i in range(1, 10)])
    _expect(ok, f"ChatGPT packs leaked secret tokens: {errs}")


def test_06_grand_final_3_reader_zero_leak() -> None:
    entries = [{"blind_id": f"GF_{i}", "script_text": f"A: 最終決戦{i}\nB: 決めるぞ！"} for i in range(1, 4)]
    h = build_human_reader_html("最終決戦", "GRAND_FINAL", entries, "grand_final_ballot.json")
    ok, errs = validate_blind_zero_leak([h])
    _expect(ok, f"Grand final reader leak: {errs}")


def test_07_human_reader_score_based_auto_ranking_and_tiebreak_ui() -> None:
    entries = [{"blind_id": f"F9_{i:02d}", "script_text": f"A: 決勝台本{i}\nB: 返し{i}"} for i in range(1, 10)]
    h = build_human_reader_html("決勝9組", "FINAL", entries, "round1_ballot.json", include_post_reveal_survey=True)
    _expect('class="rank-in"' not in h, "Manual rank-in input must be removed in auto-ranking UI")
    for marker in (
        'class="score-in"',
        'class="auto-rank-badge"',
        'id="auto-rank-preview"',
        'id="tie-guide"',
        "computeAutoRanking",
        "swapTie",
        "round1_ballot.json",
    ):
        _expect(marker in h, f"Auto-ranking reader HTML missing marker: {marker}")
    ok, errs = validate_blind_zero_leak([h])
    _expect(ok, f"Auto-ranking reader leaked forbidden token: {errs}")
