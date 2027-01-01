"""Gate B unit & end-to-end tests (G-B01 through G-B14) for JC03_VIRTUAL_M1_GP_V1."""

from __future__ import annotations

import collections
import hashlib
import itertools
import json
import pathlib
import sys
from typing import Any

import pytest

SCRIPT_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import run_jc03_virtual_m1_gp as vm1  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def _run_full_dry_pipeline(out_root: pathlib.Path, plan: str = "recommended") -> dict[str, Any]:
    """Helper running all 9 modes end-to-end in --dry-run (0 live API)."""
    r_q = vm1.run_mode_qualify(out_root, dry_run=True)
    _expect(r_q["gate_status"] == "PASS", f"qualify failed: {r_q}")

    r_g = vm1.run_mode_generate(out_root, dry_run=True, seed=20270101)
    _expect(r_g["status"] == "PASS", f"generate failed: {r_g}")

    # Create human Round 1 ballot from template
    tpl_r1 = json.loads((out_root / "HUMAN_BLIND" / "round1_ballot_template.json").read_text(encoding="utf-8"))
    for idx, b in enumerate(tpl_r1["ballots"], 1):
        b["rank"] = idx
        b["score_100"] = 96 - idx * 2
        b["comment"] = f"印象的だった第{idx}組"
    vm1._write_json_lf(out_root / "HUMAN_BLIND" / "round1_ballot.json", tpl_r1)
    r_lh1 = vm1.run_mode_lock_human_r1(out_root)
    _expect(r_lh1["status"] == "PASS", f"lock-human-r1 failed: {r_lh1}")

    r_er1 = vm1.run_mode_eval_round1(out_root, dry_run=True, seed=20270101)
    _expect(r_er1["status"] == "PASS", f"eval-round1 failed: {r_er1}")

    # Create synthetic ChatGPT Round 1 Pack A & B JSONs
    ord_map = json.loads((out_root / "PRIVATE_KEY" / "judge_order_map.json").read_text(encoding="utf-8"))
    cg_a_path = out_root / "PUBLIC_BLIND" / "cg_r1_a.json"
    cg_b_path = out_root / "PUBLIC_BLIND" / "cg_r1_b.json"
    vm1._write_json_lf(
        cg_a_path,
        {"pack": "PACK_A", "rankings": [{"blind_id": cid, "rank": i, "score_100": 95 - i} for i, cid in enumerate(ord_map["chatgpt_r1_a_map"].keys(), 1)]},
    )
    vm1._write_json_lf(
        cg_b_path,
        {"pack": "PACK_B", "rankings": [{"blind_id": cid, "rank": 9 - i, "score_100": 87 + i} for i, cid in enumerate(ord_map["chatgpt_r1_b_map"].keys(), 1)]},
    )

    r_sf = vm1.run_mode_select_finalists(out_root, cg_a_path, cg_b_path, seed=20270101)
    _expect(r_sf["status"] == "PASS", f"select-finalists failed: {r_sf}")

    # Human final ballot
    tpl_f = json.loads((out_root / "HUMAN_BLIND" / "final_ballot_template.json").read_text(encoding="utf-8"))
    tpl_f["champion_vote"] = "FINAL_Y"
    for idx, b in enumerate(tpl_f["ballots"], 1):
        b["rank"] = 1 if b["blind_id"] == "FINAL_Y" else (2 if b["blind_id"] == "FINAL_X" else 3)
        b["score_100"] = 95 if b["rank"] == 1 else (90 if b["rank"] == 2 else 85)
    vm1._write_json_lf(out_root / "HUMAN_BLIND" / "final_ballot.json", tpl_f)
    r_lhf = vm1.run_mode_lock_human_final(out_root)
    _expect(r_lhf["status"] == "PASS", f"lock-human-final failed: {r_lhf}")

    r_ef = vm1.run_mode_eval_final(out_root, dry_run=True)
    _expect(r_ef["status"] == "PASS", f"eval-final failed: {r_ef}")

    r_er = vm1.run_mode_eval_research(out_root, plan=plan, dry_run=True, seed=20270101)
    _expect(r_er["status"] in ("PASS", "SKIPPED_MINIMUM_PLAN"), f"eval-research failed: {r_er}")

    cg_fa = out_root / "PUBLIC_BLIND" / "cg_fin_a.json"
    cg_fb = out_root / "PUBLIC_BLIND" / "cg_fin_b.json"
    vm1._write_json_lf(cg_fa, {"pack": "FINAL_A", "ranking": ["FINAL_Y", "FINAL_X", "FINAL_Z"]})
    vm1._write_json_lf(cg_fb, {"pack": "FINAL_B", "ranking": ["FINAL_Y", "FINAL_Z", "FINAL_X"]})

    r_fin = vm1.run_mode_finalize(out_root, cg_fa, cg_fb)
    _expect(r_fin["status"] == "PASS", f"finalize failed: {r_fin}")
    return {"qualify": r_q, "generate": r_g, "eval_r1": r_er1, "eval_final": r_ef, "eval_research": r_er, "finalize": r_fin}


def test_gb01_connected_bibd_and_topic_stratification() -> None:
    d = vm1.build_tournament_design_allocation(seed=20270101)
    duos = d["duos"]
    _expect(len(duos) == 8, f"Expected 8 duos, got {len(duos)}")

    # Connected BIBD: each engine appears twice with exact strategy pair
    by_eng = collections.defaultdict(set)
    for x in duos:
        by_eng[x["engine"]].add(x["strategy"])
    _expect(by_eng["E1"] == {"S0_DIRECT", "S1_IMPLICIT"}, f"Bad E1: {by_eng['E1']}")
    _expect(by_eng["E2"] == {"S1_IMPLICIT", "S2_SIX_ROLE"}, f"Bad E2: {by_eng['E2']}")
    _expect(by_eng["E3"] == {"S2_SIX_ROLE", "S3_CALLBACK"}, f"Bad E3: {by_eng['E3']}")
    _expect(by_eng["E4"] == {"S3_CALLBACK", "S0_DIRECT"}, f"Bad E4: {by_eng['E4']}")

    # Topic stratification: 2 per domain in R1, 2 per domain in R2, and R1 != R2 for every duo
    c1 = collections.Counter(x["topic_round1"] for x in duos)
    c2 = collections.Counter(x["topic_round2"] for x in duos)
    _expect(all(c1[t] == 2 and c2[t] == 2 for t in vm1.TOPIC_DOMAINS), f"Bad topic counts: R1={c1}, R2={c2}")
    _expect(all(x["topic_round1"] != x["topic_round2"] for x in duos), "Same duo must have distinct R1/R2 topics")


def test_gb02_blind_id_independence_from_slot_and_strategy() -> None:
    d1 = vm1.build_tournament_design_allocation(seed=101)
    d2 = vm1.build_tournament_design_allocation(seed=202)
    map1 = {x["blind_r1_id"]: (x["internal_slot"], x["strategy"]) for x in d1["duos"]}
    map2 = {x["blind_r1_id"]: (x["internal_slot"], x["strategy"]) for x in d2["duos"]}
    _expect(set(map1.keys()) == set(vm1.BLIND_R1_IDS), "All DUO_01..DUO_08 must be assigned")
    _expect(map1 != map2, "Blind ID assignment must vary independently with seed")


def test_gb03_human_blind_zero_secret_leak(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "gb03"
    vm1.run_mode_qualify(out_root, dry_run=True)
    vm1.run_mode_generate(out_root, dry_run=True, seed=20270101)
    strat_map = json.loads((out_root / "PRIVATE_KEY" / "strategy_assignment.json").read_text(encoding="utf-8"))
    stage_names = [v["stage_name"] for v in strat_map.values()]
    r1_html = (out_root / "HUMAN_BLIND" / "round1_reader.html").read_text(encoding="utf-8")
    r1_tpl = (out_root / "HUMAN_BLIND" / "round1_ballot_template.json").read_text(encoding="utf-8")
    ok, errs = vm1.validate_human_blind_zero_leak([r1_html, r1_tpl], extra_secret_tokens=stage_names)
    _expect(ok, f"HUMAN_BLIND leak detected: {errs}")


def test_gb04_and_gb05_round_robin_56_identity_and_position_states() -> None:
    records: list[dict[str, Any]] = []
    pairs = list(itertools.combinations(vm1.BLIND_R1_IDS, 2))
    for idx, (u, v) in enumerate(pairs):
        # Mix consistent win, one-win-one-tie, stable TIE, A-fixed flip, B-fixed flip
        if idx == 0:
            p_ab, p_ba = "TIE", "TIE"
        elif idx == 1:
            p_ab, p_ba = "A", "A"  # A-fixed flip
        elif idx == 2:
            p_ab, p_ba = "B", "B"  # B-fixed flip
        elif idx == 3:
            p_ab, p_ba = "A", "TIE"  # one win one tie
        else:
            p_ab, p_ba = "A", "B"  # consistent win for u
        for ord_, pref in (("AB", p_ab), ("BA", p_ba)):
            records.append({"slot_id": f"S_{idx}_{ord_}", "pair_key": f"{u}__{v}", "u": u, "v": v, "order": ord_, "result": {"preference": pref}})

    agg = vm1.aggregate_round_robin_56(records)
    _expect(abs(agg["total_points_sum"] - 28.0) < 1e-9, f"Total points must equal 28.0, got {agg['total_points_sum']}")
    st = agg["position_states"]
    _expect(st["STABLE_TIE"] == 1, f"Expected 1 STABLE_TIE: {st}")
    _expect(st["A_FIXED_FLIP"] == 1, f"Expected 1 A_FIXED_FLIP: {st}")
    _expect(st["B_FIXED_FLIP"] == 1, f"Expected 1 B_FIXED_FLIP: {st}")
    _expect(st["ONE_WIN_ONE_TIE"] == 1, f"Expected 1 ONE_WIN_ONE_TIE: {st}")
    _expect(st["CONSISTENT_WIN"] == 24, f"Expected 24 CONSISTENT_WIN: {st}")


def test_gb06_normalized_rank_formula_and_5stage_tiebreak() -> None:
    # DUO_01 and DUO_02 have identical Official score (ranks [1,4,4] vs [3,3,3] -> sum=9 -> both 71.42857...)
    # DUO_01 has 1 first-place block while DUO_02 has 0 -> Stage 2 tiebreak puts DUO_01 ahead!
    rank_g = {"DUO_01": 1.0, "DUO_02": 3.0, "DUO_03": 2.0, "DUO_04": 4.0, "DUO_05": 5.0, "DUO_06": 6.0, "DUO_07": 7.0, "DUO_08": 8.0}
    rank_c = {"DUO_01": 4.0, "DUO_02": 3.0, "DUO_03": 2.0, "DUO_04": 1.0, "DUO_05": 5.0, "DUO_06": 6.0, "DUO_07": 7.0, "DUO_08": 8.0}
    rank_h = {"DUO_01": 4.0, "DUO_02": 3.0, "DUO_03": 2.0, "DUO_04": 1.0, "DUO_05": 5.0, "DUO_06": 6.0, "DUO_07": 7.0, "DUO_08": 8.0}
    tb = list(reversed(vm1.BLIND_R1_IDS))
    res = vm1.compute_official_round1_ranking(rank_g, rank_c, rank_h, {}, tb)
    by_id = {r["blind_r1_id"]: r for r in res}
    _expect(
        abs(by_id["DUO_01"]["official_score_unrounded"] - by_id["DUO_02"]["official_score_unrounded"]) < 1e-12,
        "DUO_01 and DUO_02 should tie on unrounded Official score",
    )
    _expect(
        by_id["DUO_01"]["official_rank"] < by_id["DUO_02"]["official_rank"],
        f"Stage 2 tiebreak (first-place blocks) must rank DUO_01 above DUO_02: {res}",
    )


def test_gb07_final_6perm_and_1_1_1_tiebreak() -> None:
    perms = [{"ranking": ["FINAL_Z", "FINAL_X", "FINAL_Y"]} for _ in range(6)]
    agg = vm1.aggregate_final_6perm(perms, ["FINAL_X", "FINAL_Y", "FINAL_Z"])
    _expect(agg["vote"] == "FINAL_Z" and agg["rank_sums"]["FINAL_Z"] == 6, f"Bad 6perm agg: {agg}")

    # 1-1-1 tiebreak: votes X, Y, Z; rank sums X=5, Y=6, Z=7 -> X wins by min rank sum!
    champ = vm1.decide_final_champion(
        "FINAL_X", "FINAL_Y", "FINAL_Z",
        {"FINAL_X": 1.0, "FINAL_Y": 2.0, "FINAL_Z": 3.0},
        {"FINAL_Y": 1.0, "FINAL_X": 2.0, "FINAL_Z": 3.0},
        {"FINAL_Z": 1.0, "FINAL_X": 2.0, "FINAL_Y": 3.0},
        ["FINAL_Z", "FINAL_Y", "FINAL_X"],
    )
    _expect(champ["decided_by"] == "TIEBREAK_1_1_1" and champ["champion_final_id"] == "FINAL_X", f"Got: {champ}")


def test_gb08_human_ballot_lock_guards(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "gb08"
    vm1.run_mode_qualify(out_root, dry_run=True)
    vm1.run_mode_generate(out_root, dry_run=True, seed=20270101)

    with pytest.raises(vm1.VirtualM1GuardError, match="HUMAN_R1_BALLOT_NOT_LOCKED"):
        vm1.run_mode_eval_round1(out_root, dry_run=True)

    with pytest.raises(vm1.VirtualM1GuardError, match="HUMAN_FINAL_BALLOT_NOT_LOCKED"):
        vm1.run_mode_eval_final(out_root, dry_run=True)

    dummy = tmp_path / "dummy.json"
    vm1._write_json_lf(dummy, {"ranking": ["FINAL_X", "FINAL_Y", "FINAL_Z"]})
    with pytest.raises(vm1.VirtualM1GuardError, match="FINALIZE_PREREQUISITE_LOCKS_MISSING"):
        vm1.run_mode_finalize(out_root, dummy, dummy)


def test_gb09_250_api_hard_stop(tmp_path: pathlib.Path) -> None:
    bpath = tmp_path / "budget.jsonl"
    for i in range(250):
        vm1.reserve_budget_slot(bpath, "eval-round1", f"SLOT_{i}", vm1.DEFAULT_MODEL, max_budget_total=250)
    with pytest.raises(vm1.VirtualM1GuardError, match="HARD_BUDGET_CAP_REACHED"):
        vm1.reserve_budget_slot(bpath, "eval-round1", "SLOT_250", vm1.DEFAULT_MODEL, max_budget_total=250)


def test_gb10_resume_prevents_duplicate_api_reservation(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "gb10"
    r1 = vm1.run_mode_qualify(out_root, dry_run=True)
    used_after_first = r1["budget_used_total"]
    _expect(used_after_first == 16, f"Expected 16 slots on first qualify, got {used_after_first}")
    # Re-running qualify must skip all 16 completed slots with 0 additional API reservations
    r2 = vm1.run_mode_qualify(out_root, dry_run=True)
    _expect(r2["budget_used_total"] == 16, f"Expected 0 new slots on resume, got {r2['budget_used_total']}")


def test_gb11_cli_stdout_and_exception_zero_leak(tmp_path: pathlib.Path, capsys: pytest.CaptureFixture[str]) -> None:
    out_root = tmp_path / "gb11"
    vm1.main(["--mode", "qualify", "--out-root", str(out_root), "--dry-run"])
    vm1.main(["--mode", "generate", "--out-root", str(out_root), "--dry-run"])
    captured = capsys.readouterr().out
    strat_map = json.loads((out_root / "PRIVATE_KEY" / "strategy_assignment.json").read_text(encoding="utf-8"))
    for info in strat_map.values():
        _expect(info["stage_name"] not in captured, "Stage name leaked to stdout")
        _expect(info["strategy"] not in captured, "Strategy name leaked to stdout")
    _expect("独自の手順" not in captured, "Script text leaked to stdout")


def test_gb12_research_diagnostics_do_not_alter_official_results(tmp_path: pathlib.Path) -> None:
    root_min = tmp_path / "gb12_min"
    root_rec = tmp_path / "gb12_rec"
    _run_full_dry_pipeline(root_min, plan="minimum")
    _run_full_dry_pipeline(root_rec, plan="recommended")
    off_min = json.loads((root_min / "SEALED_RESULTS" / "official_results.json").read_text(encoding="utf-8"))
    off_rec = json.loads((root_rec / "SEALED_RESULTS" / "official_results.json").read_text(encoding="utf-8"))
    _expect(off_min["champion"]["blind_r1_id"] == off_rec["champion"]["blind_r1_id"], "Research eval altered champion!")
    _expect(off_min["round1_standings"] == off_rec["round1_standings"], "Research eval altered official standings!")


def test_gb13_qualification_gate_pass_warning_hold() -> None:
    def _mk(id_tie: int, orth_tie: int, brk_pass: int) -> list[dict[str, Any]]:
        recs: list[dict[str, Any]] = []
        for i in range(4):
            recs.append({"category": "identical", "intact_side": None, "result": {"preference": "TIE" if i < id_tie else "A", "comprehension_A": 5, "comprehension_B": 5}})
        for i in range(4):
            recs.append({"category": "orthography", "intact_side": None, "result": {"preference": "TIE" if i < orth_tie else "A", "comprehension_A": 5, "comprehension_B": 5}})
        for i in range(8):
            ok = i < brk_pass
            recs.append({"category": "broken", "intact_side": "A", "result": {"preference": "A" if ok else "B", "comprehension_A": 6 if ok else 3, "comprehension_B": 3 if ok else 6}})
        return recs

    _expect(vm1.evaluate_qualification_gate(_mk(4, 4, 8))["gate_status"] == "PASS", "4/4, 4/4, 8/8 must PASS")
    _expect(vm1.evaluate_qualification_gate(_mk(4, 2, 8))["gate_status"] == "WARNING", "1 warning must yield WARNING")
    _expect(vm1.evaluate_qualification_gate(_mk(4, 2, 6))["gate_status"] == "HOLD", "2 warnings must yield HOLD")
    _expect(vm1.evaluate_qualification_gate(_mk(3, 4, 8))["gate_status"] == "HOLD", "identical < 4 must yield HOLD")


def test_gb14_end_to_end_all_9_modes_and_closure_manifest_sha256(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "gb14"
    res = _run_full_dry_pipeline(out_root, plan="recommended")
    _expect(res["finalize"]["budget_used_total"] <= 250, f"Budget exceeded 250: {res['finalize']['budget_used_total']}")

    manifest_path = out_root / "SEALED_RESULTS" / "closure_manifest.json"
    _expect(manifest_path.is_file(), "closure_manifest.json missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for rel_path, expected_sha in manifest["artifact_sha256"].items():
        fp = out_root / rel_path
        _expect(fp.is_file(), f"Sealed artifact missing: {rel_path}")
        actual_sha = hashlib.sha256(fp.read_bytes()).hexdigest()
        _expect(actual_sha == expected_sha, f"SHA-256 mismatch for {rel_path}")
