"""Production CLI dry-run E2E test: all 17 stages sequentially -> SEALED, budget=225, resume dedup."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_virtual_m1_v2 import V2StateGuardError, _read_jsonl, _write_json_lf, main  # noqa: E402
from seal_manifest import verify_closure_manifest  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def test_01_all_17_production_modes_cli_dry_run_to_sealed_and_resume_dedup(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "v2_prod_dry"
    base_args = ["--out-root", str(out_root), "--seed", "20270101", "--dry-run"]

    # 1-5: preflight -> qualify -> blueprints -> semi -> eval-semi-gemini
    for mode in ("init-preflight", "qualify", "generate-blueprints", "generate-semi", "eval-semi-gemini"):
        _expect(main(["--mode", mode, *base_args]) == 0, f"Mode {mode} failed")

    # Resume dedup check: re-running qualify & eval-semi-gemini must add 0 budget rows!
    used_before = len(_read_jsonl(out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl"))
    _expect(used_before == 112, f"Expected 112 APIs after stage 5 (16+16+32+48), got {used_before}")
    _expect(main(["--mode", "qualify", *base_args]) == 0, "Resume qualify failed")
    _expect(main(["--mode", "eval-semi-gemini", *base_args]) == 0, "Resume eval-semi-gemini failed")
    used_after = len(_read_jsonl(out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl"))
    _expect(used_after == used_before, f"Resume caused duplicate API reservation: {used_before}->{used_after}")

    # Create mock ChatGPT semifinal 8 JSONs (mix bare-list SHADOW_BATCH_04 format & object format!)
    semi_maps = json.loads((out_root / "PRIVATE_KEY" / "chatgpt_semi_maps.json").read_text(encoding="utf-8"))
    for bname, maps in semi_maps.items():
        ids_a = list(maps["map_a"].keys())
        ids_b = list(maps["map_b"].keys())
        # Pack A as bare list (tests SHADOW_BATCH_04 0-API recovery!)
        _write_json_lf(
            out_root / "PUBLIC_BLIND" / f"chatgpt_semi_block_{bname}_eval_a.json",
            [{"blind_id": cid, "rank": i, "score_100": 94 - i * 3} for i, cid in enumerate(ids_a, 1)],
        )
        _write_json_lf(
            out_root / "PUBLIC_BLIND" / f"chatgpt_semi_block_{bname}_eval_b.json",
            {"evaluations": [{"blind_id": cid, "rank": 5 - i, "score_100": 82 + i * 3} for i, cid in enumerate(ids_b, 1)]},
        )

    # 6-7: select-direct8 -> eval-wildcard-ai
    _expect(main(["--mode", "select-direct8", *base_args]) == 0, "select-direct8 failed")
    _expect(main(["--mode", "eval-wildcard-ai", *base_args]) == 0, "eval-wildcard-ai failed")

    # Create mock ChatGPT wildcard 2 JSONs
    wc_maps = json.loads((out_root / "PRIVATE_KEY" / "chatgpt_wildcard_maps.json").read_text(encoding="utf-8"))
    _write_json_lf(
        out_root / "PUBLIC_BLIND" / "chatgpt_wildcard_eval_a.json",
        {"evaluations": [{"blind_id": cid, "rank": i} for i, cid in enumerate(wc_maps["map_a"].keys(), 1)]},
    )
    _write_json_lf(
        out_root / "PUBLIC_BLIND" / "chatgpt_wildcard_eval_b.json",
        {"evaluations": [{"blind_id": cid, "rank": 9 - i} for i, cid in enumerate(wc_maps["map_b"].keys(), 1)]},
    )

    # 8-9: prepare-wildcard-human -> write human ballot -> lock-human-wildcard
    _expect(main(["--mode", "prepare-wildcard-human", *base_args]) == 0, "prepare-wildcard-human failed")
    wc_tpl = json.loads((out_root / "HUMAN_BLIND" / "wildcard_ballot_template.json").read_text(encoding="utf-8"))
    _write_json_lf(out_root / "HUMAN_BLIND" / "wildcard_ballot.json", wc_tpl)
    _expect(main(["--mode", "lock-human-wildcard", *base_args]) == 0, "lock-human-wildcard failed")

    # 10-12: generate-final-r1 -> human lock guard check -> lock-human-r1 -> eval-final-r1-gemini
    _expect(main(["--mode", "generate-final-r1", *base_args]) == 0, "generate-final-r1 failed")
    with pytest.raises(V2StateGuardError, match="HUMAN_R1_BALLOT_NOT_LOCKED"):
        main(["--mode", "eval-final-r1-gemini", *base_args])

    r1_tpl = json.loads((out_root / "HUMAN_BLIND" / "round1_ballot_template.json").read_text(encoding="utf-8"))
    _write_json_lf(out_root / "HUMAN_BLIND" / "round1_ballot.json", r1_tpl)
    _expect(main(["--mode", "lock-human-r1", *base_args]) == 0, "lock-human-r1 failed")
    _expect(main(["--mode", "eval-final-r1-gemini", *base_args]) == 0, "eval-final-r1-gemini failed")

    # Create mock ChatGPT final 9 2 JSONs
    f9_maps = json.loads((out_root / "PRIVATE_KEY" / "final9_blind_maps.json").read_text(encoding="utf-8"))
    _write_json_lf(
        out_root / "PUBLIC_BLIND" / "chatgpt_final9_eval_a.json",
        {"evaluations": [{"blind_id": cid, "rank": i} for i, cid in enumerate(f9_maps["chatgpt_map_a"].keys(), 1)]},
    )
    _write_json_lf(
        out_root / "PUBLIC_BLIND" / "chatgpt_final9_eval_b.json",
        {"evaluations": [{"blind_id": cid, "rank": 10 - i} for i, cid in enumerate(f9_maps["chatgpt_map_b"].keys(), 1)]},
    )

    # 13-16: select-grand-final -> generate-grand-final -> lock-human-grand-final -> eval-grand-final-gemini
    _expect(main(["--mode", "select-grand-final", *base_args]) == 0, "select-grand-final failed")
    _expect(main(["--mode", "generate-grand-final", *base_args]) == 0, "generate-grand-final failed")
    gf_tpl = json.loads((out_root / "HUMAN_BLIND" / "grand_final_ballot_template.json").read_text(encoding="utf-8"))
    _write_json_lf(out_root / "HUMAN_BLIND" / "grand_final_ballot.json", gf_tpl)
    _expect(main(["--mode", "lock-human-grand-final", *base_args]) == 0, "lock-human-grand-final failed")
    _expect(main(["--mode", "eval-grand-final-gemini", *base_args]) == 0, "eval-grand-final-gemini failed")

    # Create mock ChatGPT grand final 2 JSONs -> 17: finalize
    gf_maps = json.loads((out_root / "PRIVATE_KEY" / "grand_final_blind_maps.json").read_text(encoding="utf-8"))
    _write_json_lf(
        out_root / "PUBLIC_BLIND" / "chatgpt_grand_final_eval_a.json",
        {"evaluations": [{"blind_id": cid, "rank": i} for i, cid in enumerate(gf_maps["chatgpt_map_a"].keys(), 1)]},
    )
    _write_json_lf(
        out_root / "PUBLIC_BLIND" / "chatgpt_grand_final_eval_b.json",
        {"evaluations": [{"blind_id": cid, "rank": 4 - i} for i, cid in enumerate(gf_maps["chatgpt_map_b"].keys(), 1)]},
    )
    _expect(main(["--mode", "finalize", *base_args]) == 0, "finalize failed")

    # Verify final state == SEALED, exact budget == 225, and closure_manifest SHA-256 PASS
    state_doc = json.loads((out_root / "PRIVATE_KEY" / "state_machine.json").read_text(encoding="utf-8"))
    _expect(state_doc["state"] == "SEALED", f"Expected SEALED, got {state_doc}")
    final_budget = len(_read_jsonl(out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl"))
    _expect(final_budget == 225, f"Expected exact 225 mandatory APIs, got {final_budget}")
    ver = verify_closure_manifest(out_root)
    _expect(ver["passed"] is True and ver["checked_count"] == 7, f"Manifest verify failed: {ver}")
