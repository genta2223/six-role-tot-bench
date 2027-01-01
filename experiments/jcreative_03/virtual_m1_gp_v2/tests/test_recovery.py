"""Gate E Core + Stress Tests: SHADOW_BATCH_04 bare-list recovery (0 API), 30-state guards, B-20 immutability."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from import_chatgpt_votes import ChatGPTImportError, parse_and_validate_chatgpt_rankings  # noqa: E402
from run_virtual_m1_v2 import V2StateGuardError, V2StateMachine  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def test_01_shadow_batch_04_bare_list_recovery_zero_api() -> None:
    expected = ["C1", "C2", "C3", "C4"]
    bare_list_json = json.dumps(
        [{"blind_id": cid, "rank": i, "score_100": 95 - i * 3} for i, cid in enumerate(expected, 1)],
        ensure_ascii=False,
    )
    res = parse_and_validate_chatgpt_rankings(bare_list_json, expected)
    _expect(res["recovered_from_bare_list"] is True, "Must flag bare-list recovery")
    _expect(res["local_reparse_api_cost"] == 0, "Local reparse must cost 0 API")
    _expect(res["rank_by_blind_id"]["C1"] == 1.0 and res["rank_by_blind_id"]["C4"] == 4.0, f"Bad ranks: {res}")


def test_02_stress_chatgpt_import_rejects_missing_id_and_duplicate_id() -> None:
    expected = ["C1", "C2", "C3", "C4"]
    dup = [{"blind_id": "C1", "rank": 1}, {"blind_id": "C1", "rank": 2}, {"blind_id": "C3", "rank": 3}, {"blind_id": "C4", "rank": 4}]
    with pytest.raises(ChatGPTImportError, match="DUPLICATE_BLIND_ID"):
        parse_and_validate_chatgpt_rankings(dup, expected)

    wrong_id = [{"blind_id": "C1", "rank": 1}, {"blind_id": "C2", "rank": 2}, {"blind_id": "C3", "rank": 3}, {"blind_id": "CX", "rank": 4}]
    with pytest.raises(ChatGPTImportError, match="ID_SET_MISMATCH"):
        parse_and_validate_chatgpt_rankings(wrong_id, expected)


def test_03_stress_chatgpt_import_rejects_incomplete_ranks_and_out_of_range_score() -> None:
    expected = ["C1", "C2", "C3", "C4"]
    bad_ranks = [{"blind_id": "C1", "rank": 1}, {"blind_id": "C2", "rank": 1}, {"blind_id": "C3", "rank": 3}, {"blind_id": "C4", "rank": 4}]
    with pytest.raises(ChatGPTImportError, match="RANK_COMPLETENESS_FAILED"):
        parse_and_validate_chatgpt_rankings(bad_ranks, expected)

    bad_score = [{"blind_id": "C1", "rank": 1, "score_100": 105}, {"blind_id": "C2", "rank": 2}, {"blind_id": "C3", "rank": 3}, {"blind_id": "C4", "rank": 4}]
    with pytest.raises(ChatGPTImportError, match="INVALID_SCORE_100"):
        parse_and_validate_chatgpt_rankings(bad_score, expected)


def test_04_stress_state_machine_rejects_skipping_state(tmp_path: pathlib.Path) -> None:
    sm = V2StateMachine(tmp_path / "sm")
    with pytest.raises(V2StateGuardError, match="ILLEGAL_TRANSITION"):
        sm.transition("SEALED")


def test_05_stress_state_machine_rejects_missing_prereq_lock(tmp_path: pathlib.Path) -> None:
    sm = V2StateMachine(tmp_path / "sm2")
    with pytest.raises(V2StateGuardError, match="MISSING_PREREQ_LOCK"):
        sm.transition("GATE_C_RESOLVED", [tmp_path / "nonexistent_lock.json"])


def test_06_stress_b20_retroactive_scored_script_mutation_blocked(tmp_path: pathlib.Path) -> None:
    sm = V2StateMachine(tmp_path / "sm_b20")
    sm.lock_scored_scripts({"SC_V2_D01_A": "abc123"})
    # Same hash OK
    sm.assert_not_retroactively_modified("SC_V2_D01_A", "abc123")
    # Different hash MUST FAIL (B-20)
    with pytest.raises(V2StateGuardError, match="B20_RETROACTIVE_SCRIPT_MUTATION"):
        sm.assert_not_retroactively_modified("SC_V2_D01_A", "def456")


def test_07_fenced_markdown_json_recovery_zero_api() -> None:
    fenced = '```json\n{"evaluations":[{"blind_id":"A1","rank":1},{"blind_id":"A2","rank":2}]}\n```'
    res = parse_and_validate_chatgpt_rankings(fenced, ["A1", "A2"])
    _expect(res["local_reparse_api_cost"] == 0 and res["rank_by_blind_id"]["A1"] == 1.0, f"Got: {res}")
