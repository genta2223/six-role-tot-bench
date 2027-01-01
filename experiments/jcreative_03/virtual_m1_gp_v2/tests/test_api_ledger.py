"""Gate E Core + Stress Tests: 225+25=250 API budget ledger, headroom guard, reserve caps, Monte Carlo sim."""

from __future__ import annotations

import pathlib
import sys

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_diagnostics import simulate_budget_exhaustion_probability  # noqa: E402
from run_virtual_m1_v2 import ApiBudgetLedgerV2, V2StateGuardError  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def test_01_hard_stop_250_rejects_251st_call(tmp_path: pathlib.Path) -> None:
    ledger = ApiBudgetLedgerV2(tmp_path / "budget.jsonl", hard_stop=250)
    for i in range(250):
        ledger.reserve("stage", f"S_{i}", "mandatory", mandatory_remaining_after_this=0)
    with pytest.raises(V2StateGuardError, match="BUDGET_HEADROOM_EXHAUSTED"):
        ledger.reserve("stage", "S_250", "mandatory", mandatory_remaining_after_this=0)


def test_02_mandatory_headroom_guard_protects_remaining_mandatory_stages(tmp_path: pathlib.Path) -> None:
    ledger = ApiBudgetLedgerV2(tmp_path / "budget.jsonl", hard_stop=250)
    # Consume 200 calls; if 50 mandatory calls remain, spending a reserve call would require 200+1+50=251 > 250 -> REJECT!
    for i in range(200):
        ledger.reserve("stage", f"M_{i}", "mandatory", mandatory_remaining_after_this=max(0, 224 - i))
    with pytest.raises(V2StateGuardError, match="BUDGET_HEADROOM_EXHAUSTED"):
        ledger.reserve("stage", "REP_1", "script_repair", mandatory_remaining_after_this=50)


def test_03_reserve_pool_caps_4_12_9_enforced(tmp_path: pathlib.Path) -> None:
    ledger = ApiBudgetLedgerV2(tmp_path / "budget.jsonl", hard_stop=250)
    for i in range(4):
        ledger.reserve("bp", f"BPR_{i}", "blueprint_regen", mandatory_remaining_after_this=0)
    with pytest.raises(V2StateGuardError, match="RESERVE_POOL_EXHAUSTED:blueprint_regen"):
        ledger.reserve("bp", "BPR_4", "blueprint_regen", mandatory_remaining_after_this=0)

    for i in range(12):
        ledger.reserve("sc", f"SCR_{i}", "script_repair", mandatory_remaining_after_this=0)
    with pytest.raises(V2StateGuardError, match="RESERVE_POOL_EXHAUSTED:script_repair"):
        ledger.reserve("sc", "SCR_12", "script_repair", mandatory_remaining_after_this=0)

    for i in range(9):
        ledger.reserve("tr", f"TR_{i}", "tech_recovery", mandatory_remaining_after_this=0)
    with pytest.raises(V2StateGuardError, match="RESERVE_POOL_EXHAUSTED:tech_recovery"):
        ledger.reserve("tr", "TR_9", "tech_recovery", mandatory_remaining_after_this=0)


def test_04_duplicate_mandatory_slot_rejected(tmp_path: pathlib.Path) -> None:
    ledger = ApiBudgetLedgerV2(tmp_path / "budget.jsonl", hard_stop=250)
    ledger.reserve("qualify", "QUAL_01", "mandatory", mandatory_remaining_after_this=15)
    with pytest.raises(V2StateGuardError, match="DUPLICATE_MANDATORY_SLOT"):
        ledger.reserve("qualify", "QUAL_01", "mandatory", mandatory_remaining_after_this=15)


def test_05_monte_carlo_budget_exhaustion_baseline_below_5pct() -> None:
    sim = simulate_budget_exhaustion_probability(trials=10000, seed=20270101)
    _expect(sim["below_5pct_gate"] is True, f"Baseline exhaustion probability exceeded 5%: {sim}")
    _expect(sim["p95_total_api"] <= 250, f"p95 total API exceeded 250: {sim}")


def test_06_stress_high_failure_rate_triggers_exhaustion_detection() -> None:
    sim_stress = simulate_budget_exhaustion_probability(
        trials=2000, seed=20270101, p_bp_regen=0.35, p_script_repair=0.40, p_tech_retry=0.05
    )
    _expect(sim_stress["exhaustion_probability"] > 0.50, f"Stress scenario should expose exhaustion risk: {sim_stress}")


def test_07_stress_negative_mandatory_remaining_rejected(tmp_path: pathlib.Path) -> None:
    ledger = ApiBudgetLedgerV2(tmp_path / "budget.jsonl", hard_stop=250)
    with pytest.raises(V2StateGuardError, match="NEGATIVE_MANDATORY_REMAINING"):
        ledger.reserve("qualify", "Q1", "mandatory", mandatory_remaining_after_this=-1)
