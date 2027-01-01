#!/usr/bin/env python3
"""JC03 Virtual Manzai Grand Prix V2 (PLAN_B_9_WILDCARD_2_PLUS_1) 30-State Machine & Budget Ledger."""

from __future__ import annotations

import argparse
import errno
import hashlib
import itertools
import json
import os
import pathlib
import random
import sys
from typing import Any

try:
    import fcntl  # type: ignore
except ImportError:
    fcntl = None  # type: ignore

try:
    import msvcrt  # type: ignore
except ImportError:
    msvcrt = None  # type: ignore

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from allocate_blocks import allocate_exclusive_48_topics, allocate_semifinal_blocks
from build_registry import build_duo_registry, extract_generator_profile
from calibrate_cdoi_gate_d import run_gate_d_calibration
from compute_cdoi_light import compute_cdoi_pair
from compute_official_results import (
    aggregate_pairwise_round_robin,
    compute_final_9_with_shadows,
    compute_semifinal_block_results,
    decide_grand_final_champion,
)
from export_blind_packs import build_chatgpt_reverse_packs, build_human_reader_html, validate_blind_zero_leak
from import_chatgpt_votes import parse_and_validate_chatgpt_rankings
from resolve_conflicts import resolve_blueprint_conflicts
from run_diagnostics import kendall_tau_b, simulate_budget_exhaustion_probability
from seal_manifest import seal_closure_manifest, verify_closure_manifest
from select_wildcard_shortlist import select_wildcard_shortlist_2_plus_1
from validate_blueprints import validate_all_48_blueprints

CONFIG_DIR = pathlib.Path(__file__).resolve().parents[1] / "config"
RULES_CFG = json.loads((CONFIG_DIR / "tournament_rules_v2.json").read_text(encoding="utf-8"))
BUDGET_CFG = json.loads((CONFIG_DIR / "api_budget_v2.json").read_text(encoding="utf-8"))
STATES_30: tuple[str, ...] = tuple(RULES_CFG["states_30"])
HARD_STOP_TOTAL = int(BUDGET_CFG["hard_stop_total"])


class V2StateGuardError(RuntimeError):
    """Raised on illegal state transitions, budget headroom exhaustion, or B-20 retroactive mutation."""


def _write_json_lf(path: pathlib.Path, obj: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _write_text_lf(path: pathlib.Path, text: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _lock_fd(fd: int) -> None:
    if fcntl is not None:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError as exc:
            raise V2StateGuardError("BUDGET_LOCK_BUSY") from exc
    if msvcrt is not None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            raise V2StateGuardError("BUDGET_LOCK_BUSY") from exc
    raise V2StateGuardError("BUDGET_LOCK_UNSUPPORTED")


def _unlock_fd(fd: int) -> None:
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_UN)
        elif msvcrt is not None:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    except Exception:
        pass


class ApiBudgetLedgerV2:
    """OS-locked trial-based API budget ledger enforcing consumed + 1 + mandatory_remaining <= 250."""

    def __init__(self, ledger_path: pathlib.Path, hard_stop: int = HARD_STOP_TOTAL) -> None:
        self.ledger_path = ledger_path
        self.hard_stop = hard_stop
        self.reserve_caps = dict(BUDGET_CFG["reserve_pools"])

    def read_rows(self) -> list[dict[str, Any]]:
        if not self.ledger_path.is_file():
            return []
        return [json.loads(l) for l in self.ledger_path.read_text(encoding="utf-8").splitlines() if l.strip()]

    def reserve(
        self,
        stage: str,
        slot_id: str,
        pool: str,
        mandatory_remaining_after_this: int,
    ) -> dict[str, Any]:
        """Atomically reserve 1 API call; checks hard stop, reserve pool cap, & mandatory headroom."""
        if pool not in ("mandatory", "blueprint_regen", "script_repair", "tech_recovery"):
            raise V2StateGuardError(f"INVALID_POOL:{pool}")
        if mandatory_remaining_after_this < 0:
            raise V2StateGuardError("NEGATIVE_MANDATORY_REMAINING")

        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
        fd = os.open(str(self.ledger_path), flags, 0o600)
        try:
            _lock_fd(fd)
            os.lseek(fd, 0, os.SEEK_SET)
            chunks: list[bytes] = []
            while True:
                c = os.read(fd, 65536)
                if not c:
                    break
                chunks.append(c)
            rows = [json.loads(l) for l in b"".join(chunks).decode("utf-8").splitlines() if l.strip()]
            consumed = len(rows)

            if pool == "mandatory" and any(r.get("slot_id") == slot_id and r.get("pool") == "mandatory" for r in rows):
                raise V2StateGuardError(f"DUPLICATE_MANDATORY_SLOT:{slot_id}")

            # Hard stop + mandatory headroom guard: consumed + 1 + mandatory_remaining <= hard_stop
            if consumed + 1 + mandatory_remaining_after_this > self.hard_stop:
                raise V2StateGuardError(
                    f"BUDGET_HEADROOM_EXHAUSTED:consumed={consumed},rem={mandatory_remaining_after_this},cap={self.hard_stop}"
                )

            if pool != "mandatory":
                pool_used = sum(1 for r in rows if r.get("pool") == pool)
                if pool_used >= self.reserve_caps[pool]:
                    raise V2StateGuardError(f"RESERVE_POOL_EXHAUSTED:{pool}:{pool_used}/{self.reserve_caps[pool]}")

            rec = {
                "seq": consumed + 1,
                "stage": stage,
                "slot_id": slot_id,
                "pool": pool,
                "mandatory_remaining_after": mandatory_remaining_after_this,
            }
            os.lseek(fd, 0, os.SEEK_END)
            os.write(fd, (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8"))
            os.fsync(fd)
            return rec
        finally:
            _unlock_fd(fd)
            os.close(fd)


class V2StateMachine:
    """Enforces sequential 30-state transitions, human-lock-before-AI-reveal, and B-20 immutability."""

    def __init__(self, out_root: pathlib.Path) -> None:
        self.out_root = out_root
        self.state_path = out_root / "PRIVATE_KEY" / "state_machine.json"
        self.scored_scripts_path = out_root / "PRIVATE_KEY" / "scored_scripts_lock.json"

    def current_state(self) -> str:
        if not self.state_path.is_file():
            return "INIT"
        return str(json.loads(self.state_path.read_text(encoding="utf-8")).get("state", "INIT"))

    def transition(self, next_state: str, prereq_files: list[pathlib.Path] | None = None) -> str:
        cur = self.current_state()
        if next_state not in STATES_30:
            raise V2StateGuardError(f"UNKNOWN_STATE:{next_state}")
        cur_idx = STATES_30.index(cur)
        nxt_idx = STATES_30.index(next_state)
        if nxt_idx != cur_idx + 1:
            raise V2StateGuardError(f"ILLEGAL_TRANSITION:{cur}->{next_state}")
        for fp in prereq_files or []:
            if not fp.is_file():
                raise V2StateGuardError(f"MISSING_PREREQ_LOCK:{fp.name}")
        _write_json_lf(self.state_path, {"state": next_state, "prev_state": cur, "step_index": nxt_idx})
        return next_state

    def lock_scored_scripts(self, script_hashes: dict[str, str]) -> None:
        existing = json.loads(self.scored_scripts_path.read_text(encoding="utf-8")) if self.scored_scripts_path.is_file() else {}
        for sid, sha in script_hashes.items():
            if sid in existing and existing[sid] != sha:
                raise V2StateGuardError(f"B20_RETROACTIVE_SCRIPT_MUTATION:{sid}")
            existing[sid] = sha
        _write_json_lf(self.scored_scripts_path, existing)

    def assert_not_retroactively_modified(self, script_id: str, new_sha: str) -> None:
        if not self.scored_scripts_path.is_file():
            return
        existing = json.loads(self.scored_scripts_path.read_text(encoding="utf-8"))
        if script_id in existing and existing[script_id] != new_sha:
            raise V2StateGuardError(f"B20_RETROACTIVE_SCRIPT_MUTATION:{script_id}")


def _mk_mock_blueprint(duo: dict[str, Any], slot_round: str, topic_info: dict[str, str], idx: int) -> dict[str, Any]:
    did = duo["duo_id"]
    lbl = topic_info["topic_label"]
    t_prim = duo["technique_profile"]["assigned"]["primary"]
    return {
        "blueprint_id": f"BP_{did}_{slot_round}",
        "duo_id": did,
        "slot_round": slot_round,
        "topic_mid_id": topic_info["topic_mid_id"],
        "topic_leaf_id": topic_info["topic_leaf_id"],
        "active_plan_index": 0,
        "primary_plan": {
            "core_idea": f"{lbl}で第{idx}番の独自作法を貫く企画",
            "abnormal_rule": f"{lbl}の進行を第{idx}規定で細分化して管理する異常規則",
            "escalation_steps": [f"{lbl}導入{idx}", f"{lbl}飛躍{idx}", f"{lbl}極限{idx}"],
            "punchline_structure": f"最後に{lbl}の基準が逆転して第{idx}組が退散するオチ",
            "declared_techniques": [t_prim],
        },
        "alt_plans": [
            {
                "core_idea": f"{lbl}を別角度の対話第{idx}案で料理する代替企画1",
                "abnormal_rule": f"{lbl}の担当者になりきる代替規則1番{idx}",
                "escalation_steps": [f"代替1A_{idx}", f"代替1B_{idx}"],
                "punchline_structure": f"代替1オチ_{lbl}_{idx}",
                "declared_techniques": [duo["technique_profile"]["assigned"]["secondary"]],
            },
            {
                "core_idea": f"{lbl}を逆転視点第{idx}案で展開する代替企画2",
                "abnormal_rule": f"{lbl}の順番を逆算する代替規則2番{idx}",
                "escalation_steps": [f"代替2A_{idx}", f"代替2B_{idx}"],
                "punchline_structure": f"代替2オチ_{lbl}_{idx}",
                "declared_techniques": [duo["technique_profile"]["assigned"]["curveball"]],
            },
        ],
    }


def _mk_mock_script(bp: dict[str, Any], duo: dict[str, Any], seq: int) -> dict[str, Any]:
    plan = bp["primary_plan"]
    turns: list[dict[str, str]] = []
    for t in range(34):
        sp = "A" if t % 2 == 0 else "B"
        txt = (
            f"{bp['topic_leaf_id']}の{seq}番第{t+1}手で{plan['core_idea'][:14]}を試したんだ。"
            if sp == "A"
            else f"{bp['topic_leaf_id']}の{seq}番第{t+1}手で{plan['abnormal_rule'][:12]}はやりすぎだろ！"
        )
        turns.append({"speaker": sp, "text": txt})
    return {
        "script_id": f"SC_{bp['duo_id']}_{bp['slot_round']}",
        "duo_id": bp["duo_id"],
        "slot_round": bp["slot_round"],
        "topic_leaf_id": bp["topic_leaf_id"],
        "turns": turns,
        "script_text": "\n".join(f"{t['speaker']}: {t['text']}" for t in turns),
        "metadata_features": {
            "premise": plan["core_idea"],
            "progression": " ".join(plan["escalation_steps"]),
            "punchline": plan["punchline_structure"],
            "techniques": plan["declared_techniques"],
            "turn_rhythm": len(turns),
        },
    }


def run_end_to_end_mock_v2(out_root: pathlib.Path, seed: int = 20270101) -> dict[str, Any]:
    """Execute all 30 states end-to-end in 0-API mock mode, reaching SEALED cleanly."""
    sm = V2StateMachine(out_root)
    ledger = ApiBudgetLedgerV2(out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl")
    rng = random.Random(seed)
    rem_mandatory = int(BUDGET_CFG["mandatory_total"])

    def _spend_mandatory(stage: str, slot_id: str) -> None:
        nonlocal rem_mandatory
        rem_mandatory -= 1
        ledger.reserve(stage, slot_id, "mandatory", rem_mandatory)

    # 1-2: Gate C & Gate D
    _write_json_lf(out_root / "PRIVATE_KEY" / "gate_c_lock.json", {"status": "RESOLVED", "target": "SLOT_7_R1"})
    sm.transition("GATE_C_RESOLVED", [out_root / "PRIVATE_KEY" / "gate_c_lock.json"])

    gate_d = run_gate_d_calibration()
    if not gate_d["gate_d_passed"]:
        raise V2StateGuardError("GATE_D_FAILED")
    _write_json_lf(out_root / "PRIVATE_KEY" / "gate_d_lock.json", gate_d)
    sm.transition("GATE_D_CALIBRATED", [out_root / "PRIVATE_KEY" / "gate_d_lock.json"])

    # Qualify 16 mandatory mock APIs
    for i in range(1, 17):
        _spend_mandatory("qualify", f"QUAL_{i:02d}")

    # 3-5: Registry, 4x4 Blocks, 48 Exclusive Topics
    reg = build_duo_registry(seed=seed)
    _write_json_lf(out_root / "PRIVATE_KEY" / "duo_registry.json", reg)
    sm.transition("REGISTRY_BUILT", [out_root / "PRIVATE_KEY" / "duo_registry.json"])

    blocks_doc = allocate_semifinal_blocks(reg, seed=seed)
    _write_json_lf(out_root / "PRIVATE_KEY" / "blocks_allocation.json", blocks_doc)
    sm.transition("BLOCKS_ALLOCATED", [out_root / "PRIVATE_KEY" / "blocks_allocation.json"])

    topics_doc = allocate_exclusive_48_topics(reg, seed=seed)
    _write_json_lf(out_root / "PRIVATE_KEY" / "topics_48.json", topics_doc)
    sm.transition("TOPICS_ASSIGNED", [out_root / "PRIVATE_KEY" / "topics_48.json"])

    # 6-8: 48 Blueprints (16 API) -> Conflict Resolution -> Lock
    duo_by_id = {d["duo_id"]: d for d in reg["duos"]}
    bps: list[dict[str, Any]] = []
    seq = 1
    for d in reg["duos"]:
        _spend_mandatory("gen_blueprints", f"BP_{d['duo_id']}")
        _ = extract_generator_profile(d)
        for sr in ("A", "B", "C"):
            bps.append(_mk_mock_blueprint(d, sr, topics_doc["assignments"][d["duo_id"]][sr], seq))
            seq += 1
    _write_json_lf(out_root / "PRIVATE_SOURCE" / "blueprints_48.json", {"blueprints": bps})
    sm.transition("BLUEPRINTS_GENERATED", [out_root / "PRIVATE_SOURCE" / "blueprints_48.json"])

    val48 = validate_all_48_blueprints(bps)
    if not val48["passed"]:
        raise V2StateGuardError(f"BLUEPRINTS_48_INVALID:{val48['errors']}")
    res_conf = resolve_blueprint_conflicts(bps)
    if res_conf["status"] != "BLUEPRINTS_LOCKED":
        raise V2StateGuardError("BLUEPRINT_CONFLICTS_UNRESOLVED")
    sm.transition("BLUEPRINTS_CONFLICTS_RESOLVED")
    _write_json_lf(out_root / "PRIVATE_KEY" / "blueprints_lock.json", {"status": "LOCKED", "count": 48})
    sm.transition("BLUEPRINTS_LOCKED", [out_root / "PRIVATE_KEY" / "blueprints_lock.json"])

    # 9-10: Scripts A (32 API: 16 base + 16 rev) & CDOI_V1_LIGHT
    bp_by_duo_r = {(b["duo_id"], b["slot_round"]): b for b in res_conf["blueprints"]}
    scripts_a: dict[str, dict[str, Any]] = {}
    for idx, d in enumerate(reg["duos"], 1):
        did = d["duo_id"]
        _spend_mandatory("gen_scripts_a", f"BASE_A_{did}")
        _spend_mandatory("gen_scripts_a", f"REV_A_{did}")
        scripts_a[did] = _mk_mock_script(bp_by_duo_r[(did, "A")], d, idx)
    sm.transition("SCRIPTS_A_GENERATED")

    cdoi_a_matrix: dict[tuple[str, str], float] = {}
    for da, db in itertools.combinations(sorted(scripts_a.keys()), 2):
        cr = compute_cdoi_pair(scripts_a[da], scripts_a[db])
        if cr["status"] != "PASS":
            raise V2StateGuardError(f"CDOI_A_FAILED:{da}:{db}")
        cdoi_a_matrix[(da, db)] = float(cr["cdoi_unrounded"])
    sm.transition("SCRIPTS_A_CDOI_PASSED")

    # 11-13: Semifinal (4 blocks x 12 = 48 Gemini API + 8 ChatGPT reverse imports)
    tb_order = [d["duo_id"] for d in reg["duos"]]
    rng.shuffle(tb_order)
    direct_8: list[str] = []
    elim_8: list[str] = []
    semi_results: dict[str, Any] = {}

    for bname, bduos in blocks_doc["blocks"].items():
        recs: list[dict[str, Any]] = []
        for u, v in itertools.combinations(bduos, 2):
            for ord_ in ("AB", "BA"):
                _spend_mandatory("eval_semifinal_gemini", f"SEMI_{bname}_{u}_{v}_{ord_}")
                u_wins = int(hashlib.sha256(u.encode()).hexdigest()[:6], 16) > int(hashlib.sha256(v.encode()).hexdigest()[:6], 16)
                pref = ("A" if u_wins else "B") if ord_ == "AB" else ("B" if u_wins else "A")
                recs.append({"pair_key": f"{u}__{v}", "u": u, "v": v, "order": ord_, "preference": pref})
        agg_g = aggregate_pairwise_round_robin(bduos, recs)
        # ChatGPT mock import with list->evaluations recovery verification
        cg_raw = [{"blind_id": d, "rank": i + 1, "score_100": 92 - i * 3} for i, d in enumerate(bduos)]
        cg_parsed = parse_and_validate_chatgpt_rankings(cg_raw, bduos)
        bres = compute_semifinal_block_results(bduos, agg_g["ranks"], cg_parsed["rank_by_blind_id"], agg_g["head_to_head"], tb_order)
        semi_results[bname] = bres
        direct_8.extend(bres["direct_qualifiers"])
        elim_8.extend(bres["eliminated"])

    sm.lock_scored_scripts({scripts_a[d]["script_id"]: hashlib.sha256(scripts_a[d]["script_text"].encode()).hexdigest() for d in scripts_a})
    sm.transition("SEMIFINAL_GEMINI_EVAL_DONE")
    sm.transition("SEMIFINAL_CHATGPT_IMPORTED")
    _write_json_lf(out_root / "PRIVATE_KEY" / "semifinal_results_lock.json", semi_results)
    sm.transition("SEMIFINAL_RESULTS_LOCKED", [out_root / "PRIVATE_KEY" / "semifinal_results_lock.json"])

    # 14-18: Wildcard 2+1 (2 Gemini API + ChatGPT + Human blind export & lock)
    _spend_mandatory("eval_wildcard_gemini", "WC_GEMINI_A")
    _spend_mandatory("eval_wildcard_gemini", "WC_GEMINI_B")
    sm.transition("WILDCARD_AI_REEVAL_DONE")

    rk_e = {d: float(i) for i, d in enumerate(elim_8, 1)}
    wc_short = select_wildcard_shortlist_2_plus_1(elim_8, rk_e, rk_e, rk_e, rk_e, cdoi_a_matrix, [d["duo_id"] for d in reg["duos"]], tb_order, seed=seed)
    _write_json_lf(out_root / "PRIVATE_KEY" / "wildcard_shortlist_lock.json", wc_short)
    sm.transition("WILDCARD_SHORTLIST_LOCKED", [out_root / "PRIVATE_KEY" / "wildcard_shortlist_lock.json"])

    wc_entries = [{"blind_id": x["blind_id"], "script_text": scripts_a[x["duo_id"]]["script_text"]} for x in wc_short["anonymous_shortlist_private_map"]]
    wc_html = build_human_reader_html("敗者復活戦（3組）", "WILDCARD", wc_entries, "wildcard_ballot.json", first_read_no_deja_vu=True)
    ok_l, errs_l = validate_blind_zero_leak([wc_html], extra_secrets=[d["stage_name"] for d in reg["duos"]])
    if not ok_l:
        raise V2StateGuardError(f"WC_BLIND_LEAK:{errs_l}")
    _write_text_lf(out_root / "HUMAN_BLIND" / "wildcard_reader.html", wc_html)
    sm.transition("WILDCARD_HUMAN_BLIND_EXPORTED", [out_root / "HUMAN_BLIND" / "wildcard_reader.html"])

    wc_winner_blind = wc_entries[0]["blind_id"]
    wc_winner_duo = next(x["duo_id"] for x in wc_short["anonymous_shortlist_private_map"] if x["blind_id"] == wc_winner_blind)
    _write_json_lf(out_root / "HUMAN_BLIND" / "wildcard_ballot_lock.json", {"selected_winner_id": wc_winner_blind})
    sm.transition("WILDCARD_HUMAN_BALLOT_LOCKED", [out_root / "HUMAN_BLIND" / "wildcard_ballot_lock.json"])
    _write_json_lf(out_root / "PRIVATE_KEY" / "wildcard_winner_lock.json", {"winner_duo_id": wc_winner_duo})
    sm.transition("WILDCARD_WINNER_LOCKED", [out_root / "PRIVATE_KEY" / "wildcard_winner_lock.json"])

    # 19-25: Final 9 (Scripts B: 18 API, CDOI, Human Blind + Lock, Gemini 72 API + 9 abs100, ChatGPT 9-work reverse)
    finalists_9 = direct_8 + [wc_winner_duo]
    scripts_b: dict[str, dict[str, Any]] = {}
    for idx, did in enumerate(finalists_9, 101):
        _spend_mandatory("gen_scripts_b", f"BASE_B_{did}")
        _spend_mandatory("gen_scripts_b", f"REV_B_{did}")
        scripts_b[did] = _mk_mock_script(bp_by_duo_r[(did, "B")], duo_by_id[did], idx)
    sm.transition("SCRIPTS_B_GENERATED")

    for da, db in itertools.combinations(finalists_9, 2):
        if compute_cdoi_pair(scripts_b[da], scripts_b[db])["status"] != "PASS":
            raise V2StateGuardError("CDOI_B_FAILED")
    sm.transition("SCRIPTS_B_CDOI_PASSED")

    f9_shuffled = list(finalists_9)
    rng.shuffle(f9_shuffled)
    f9_entries = [{"blind_id": f"F9_{i:02d}", "duo_id": d, "script_text": scripts_b[d]["script_text"]} for i, d in enumerate(f9_shuffled, 1)]
    r1_html = build_human_reader_html("決勝ファーストラウンド（9組）", "FINAL", f9_entries, "round1_ballot.json", include_post_reveal_survey=True)
    cg_f9_packs = build_chatgpt_reverse_packs(f9_entries, "決勝9組ブラインド評価", "CGF9A", "CGF9B")
    ok_l2, errs_l2 = validate_blind_zero_leak([r1_html, cg_f9_packs["pack_a_md"], cg_f9_packs["pack_b_md"]], extra_secrets=[d["stage_name"] for d in reg["duos"]])
    if not ok_l2:
        raise V2StateGuardError(f"FINAL_BLIND_LEAK:{errs_l2}")
    _write_text_lf(out_root / "HUMAN_BLIND" / "round1_reader.html", r1_html)
    _write_text_lf(out_root / "PUBLIC_BLIND" / "chatgpt_final9_pack_A.md", cg_f9_packs["pack_a_md"])
    _write_text_lf(out_root / "PUBLIC_BLIND" / "chatgpt_final9_pack_B.md", cg_f9_packs["pack_b_md"])
    sm.transition("FINAL_HUMAN_BLIND_EXPORTED", [out_root / "HUMAN_BLIND" / "round1_reader.html"])

    rank_h9 = {d: float(i) for i, d in enumerate(f9_shuffled, 1)}
    _write_json_lf(out_root / "HUMAN_BLIND" / "final9_human_ballot_lock.json", {"ranks": rank_h9})
    sm.transition("FINAL_HUMAN_BALLOT_LOCKED", [out_root / "HUMAN_BLIND" / "final9_human_ballot_lock.json"])

    f9_recs: list[dict[str, Any]] = []
    for u, v in itertools.combinations(finalists_9, 2):
        for ord_ in ("AB", "BA"):
            _spend_mandatory("eval_final_gemini", f"F9_{u}_{v}_{ord_}")
            u_wins = int(hashlib.sha256(u.encode()).hexdigest()[:6], 16) > int(hashlib.sha256(v.encode()).hexdigest()[:6], 16)
            pref = ("A" if u_wins else "B") if ord_ == "AB" else ("B" if u_wins else "A")
            f9_recs.append({"pair_key": f"{u}__{v}", "u": u, "v": v, "order": ord_, "preference": pref})
    for did in finalists_9:
        _spend_mandatory("eval_abs100_final", f"ABS100_{did}")
    agg_f9_g = aggregate_pairwise_round_robin(finalists_9, f9_recs)
    sm.transition("FINAL_GEMINI_EVAL_DONE")

    rank_c9 = {d: float(i) for i, d in enumerate(reversed(finalists_9), 1)}
    sm.transition("FINAL_CHATGPT_IMPORTED")

    final9_res = compute_final_9_with_shadows(
        finalists_9, agg_f9_g["ranks"], rank_c9, rank_h9, agg_f9_g["head_to_head"], tb_order,
        pure_ai_top3_shadow_ids=wc_short["pure_ai_top3_shadow_ids"],
    )
    _write_json_lf(out_root / "PRIVATE_KEY" / "final_results_lock.json", final9_res)
    sm.transition("FINAL_RESULTS_LOCKED", [out_root / "PRIVATE_KEY" / "final_results_lock.json"])

    # 26-29: Grand Final 3 (Scripts C: 6 API, Human Lock, Gemini 6-perm: 6 API, Seal)
    gf3 = final9_res["grand_final_3"]
    scripts_c: dict[str, dict[str, Any]] = {}
    for idx, did in enumerate(gf3, 201):
        _spend_mandatory("gen_scripts_c", f"BASE_C_{did}")
        _spend_mandatory("gen_scripts_c", f"REV_C_{did}")
        scripts_c[did] = _mk_mock_script(bp_by_duo_r[(did, "C")], duo_by_id[did], idx)
    sm.transition("SCRIPTS_C_GENERATED")

    gf_entries = [{"blind_id": f"GF_{i}", "script_text": scripts_c[d]["script_text"]} for i, d in enumerate(gf3, 1)]
    gf_html = build_human_reader_html("最終決戦（3組）", "GRAND_FINAL", gf_entries, "grand_final_ballot.json")
    _write_text_lf(out_root / "HUMAN_BLIND" / "grand_final_reader.html", gf_html)
    rank_h3 = {d: float(i) for i, d in enumerate(gf3, 1)}
    _write_json_lf(out_root / "HUMAN_BLIND" / "grand_final_ballot_lock.json", {"ranks": rank_h3})
    sm.transition("GRAND_FINAL_HUMAN_BALLOT_LOCKED", [out_root / "HUMAN_BLIND" / "grand_final_ballot_lock.json"])

    g_perms: list[list[str]] = []
    for p_idx, perm in enumerate(itertools.permutations(gf3), 1):
        _spend_mandatory("eval_grand_final_gemini", f"GF_PERM_{p_idx}")
        g_perms.append(list(gf3))
    rank_c3 = {d: float(i) for i, d in enumerate(gf3, 1)}
    champ_res = decide_grand_final_champion(gf3, g_perms, rank_c3, rank_h3, tb_order)
    sm.transition("GRAND_FINAL_AI_EVAL_DONE")

    # Seal official results, diagnostics, and closure manifest
    _write_json_lf(
        out_root / "SEALED_RESULTS" / "official_results.json",
        {"final9": final9_res, "grand_final": champ_res, "chatgpt_center_fixed_duo": cg_f9_packs["center_fixed_duo_id"]},
    )
    _write_json_lf(
        out_root / "SEALED_RESULTS" / "research_diagnostics.json",
        {
            "tau_G_H_final9": kendall_tau_b([agg_f9_g["ranks"][d] for d in finalists_9], [rank_h9[d] for d in finalists_9]),
            "budget_used": len(ledger.read_rows()),
            "budget_sim": simulate_budget_exhaustion_probability(trials=2000, seed=seed),
        },
    )
    sealed = seal_closure_manifest(
        out_root,
        [
            "SEALED_RESULTS/official_results.json",
            "SEALED_RESULTS/research_diagnostics.json",
            "PRIVATE_KEY/gate_c_lock.json",
            "PRIVATE_KEY/gate_d_lock.json",
            "PRIVATE_KEY/final_results_lock.json",
            "HUMAN_BLIND/final9_human_ballot_lock.json",
            "HUMAN_BLIND/grand_final_ballot_lock.json",
        ],
    )
    ver = verify_closure_manifest(out_root)
    if not ver["passed"]:
        raise V2StateGuardError(f"MANIFEST_VERIFY_FAILED:{ver['errors']}")
    sm.transition("SEALED", [out_root / "SEALED_RESULTS" / "closure_manifest.json"])

    return {
        "final_state": sm.current_state(),
        "budget_used": len(ledger.read_rows()),
        "mandatory_remaining": rem_mandatory,
        "champion_duo_id": champ_res["champion_duo_id"],
        "official_points_sum_9": final9_res["official"]["official_points_sum"],
        "closure_manifest_sha256": sealed["manifest_sha256"],
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="JC03 Virtual M-1 GP V2 State Machine CLI")
    p.add_argument("--mode", required=True, choices=("gate-d", "e2e-mock", "budget-sim"))
    p.add_argument("--out-root", type=pathlib.Path, default=None)
    p.add_argument("--seed", type=int, default=20270101)
    args = p.parse_args(argv)
    if args.mode == "gate-d":
        res = run_gate_d_calibration()
    elif args.mode == "budget-sim":
        res = simulate_budget_exhaustion_probability(trials=10000, seed=args.seed)
    else:
        if args.out_root is None:
            raise V2StateGuardError("MISSING_OUT_ROOT")
        res = run_end_to_end_mock_v2(args.out_root, seed=args.seed)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
