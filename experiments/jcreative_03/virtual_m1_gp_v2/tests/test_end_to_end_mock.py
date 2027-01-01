"""Gate E End-to-End Mock Tests: Full 30-state pipeline to SEALED, 225 mandatory APIs, manifest SHA-256."""

from __future__ import annotations

import pathlib
import sys

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_virtual_m1_v2 import main, run_end_to_end_mock_v2  # noqa: E402
from seal_manifest import verify_closure_manifest  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def test_01_full_30_state_e2e_mock_reaches_sealed(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "v2_e2e"
    res = run_end_to_end_mock_v2(out_root, seed=20270101)
    _expect(res["final_state"] == "SEALED", f"Expected SEALED, got {res['final_state']}")
    _expect(res["budget_used"] == 225 and res["mandatory_remaining"] == 0, f"Expected exact 225 mandatory APIs: {res}")
    _expect(abs(res["official_points_sum_9"] - 450.0) < 1e-9, f"Expected official points sum 450.0: {res}")

    ver = verify_closure_manifest(out_root)
    _expect(ver["passed"] is True and ver["checked_count"] == 7, f"Manifest verify failed: {ver}")


def test_02_tampered_sealed_artifact_fails_manifest_verify(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "v2_tamper"
    run_end_to_end_mock_v2(out_root, seed=20270101)
    target = out_root / "SEALED_RESULTS" / "official_results.json"
    target.write_bytes(target.read_bytes() + b"\n")
    ver = verify_closure_manifest(out_root)
    _expect(ver["passed"] is False and any("SHA_MISMATCH" in e for e in ver["errors"]), f"Expected SHA mismatch: {ver}")


def test_03_cli_gate_d_and_budget_sim_smoke() -> None:
    _expect(main(["--mode", "gate-d"]) == 0, "CLI --mode gate-d failed")
    _expect(main(["--mode", "budget-sim"]) == 0, "CLI --mode budget-sim failed")


def test_04_cli_e2e_mock_smoke(tmp_path: pathlib.Path) -> None:
    _expect(main(["--mode", "e2e-mock", "--out-root", str(tmp_path / "cli_e2e")]) == 0, "CLI --mode e2e-mock failed")
