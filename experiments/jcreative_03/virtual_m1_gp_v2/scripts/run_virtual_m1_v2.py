#!/usr/bin/env python3
"""JC03 Virtual Manzai Grand Prix V2 (PLAN_B_9_WILDCARD_2_PLUS_1) Production & Verification CLI.

Production Modes (17 stages, 225 mandatory + 25 reserve = 250 hard stop):
  1.  init-preflight          (0 API)   -> PREFLIGHT_LOCKED
  2.  qualify                 (16 API)  -> QUALIFIED
  3.  generate-blueprints     (16 API)  -> BLUEPRINTS_LOCKED
  4.  generate-semi           (32 API)  -> SEMI_SUBMISSION_LOCKED
  5.  eval-semi-gemini        (48 API)  -> SEMI_GEMINI_COMPLETED
  6.  select-direct8          (0 API)   -> DIRECT8_LOCKED
  7.  eval-wildcard-ai        (2 API)   -> WILDCARD_AI_REASSESSED
  8.  prepare-wildcard-human  (0 API)   -> WILDCARD_SHORTLIST3_LOCKED
  9.  lock-human-wildcard     (0 API)   -> FINAL9_LOCKED
  10. generate-final-r1       (18 API)  -> R1_SUBMISSION_LOCKED
  11. lock-human-r1           (0 API)   -> HUMAN_R1_LOCKED
  12. eval-final-r1-gemini    (81 API)  -> R1_AI_COMPLETED
  13. select-grand-final      (0 API)   -> GRAND_FINAL3_LOCKED
  14. generate-grand-final    (6 API)   -> GRAND_FINAL_SUBMISSION_LOCKED
  15. lock-human-grand-final  (0 API)   -> HUMAN_GRAND_FINAL_LOCKED
  16. eval-grand-final-gemini (6 API)   -> GRAND_FINAL_AI_COMPLETED
  17. finalize                (0 API)   -> SEALED

Verification Modes (3): gate-d, e2e-mock, budget-sim
"""

from __future__ import annotations

import argparse
import datetime
import errno
import hashlib
import html
import itertools
import json
import os
import pathlib
import random
import sys
import time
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
    compute_fractional_ranks,
    compute_semifinal_block_results,
    decide_grand_final_champion,
)
from export_blind_packs import build_chatgpt_reverse_packs, build_human_reader_html, validate_blind_zero_leak
from import_chatgpt_votes import ChatGPTImportError, parse_and_validate_chatgpt_rankings
from resolve_conflicts import resolve_blueprint_conflicts
from run_diagnostics import kendall_tau_b, simulate_budget_exhaustion_probability
from seal_manifest import seal_closure_manifest, verify_closure_manifest
from select_wildcard_shortlist import select_wildcard_shortlist_2_plus_1
from validate_blueprints import (
    get_active_plan,
    load_forbidden_templates,
    validate_all_48_blueprints,
    validate_single_blueprint,
)

CONFIG_DIR = pathlib.Path(__file__).resolve().parents[1] / "config"
RULES_CFG = json.loads((CONFIG_DIR / "tournament_rules_v2.json").read_text(encoding="utf-8"))
BUDGET_CFG = json.loads((CONFIG_DIR / "api_budget_v2.json").read_text(encoding="utf-8"))
STATES_30: tuple[str, ...] = tuple(RULES_CFG["states_30"])
HARD_STOP_TOTAL = int(BUDGET_CFG["hard_stop_total"])
DEFAULT_MODEL = "gemini-4-helium"
DEFAULT_SEED = 20270101
DEFAULT_MAX_OUTPUT_TOKENS = 8192
MIN_LIVE_MAX_OUTPUT_TOKENS = 32768
DEFAULT_THINKING_BUDGET = 4096
RESERVE_REALLOCATION_ADDENDUM_POOLS: dict[str, int] = {
    "blueprint_regen": 0,
    "script_repair": 8,
    "tech_recovery": 17,
}

MANDATORY_REMAINING_AFTER_STAGE = {
    "qualify": 209,
    "gen_blueprints": 193,
    "gen_scripts_a": 161,
    "eval_semifinal_gemini": 113,
    "eval_wildcard_gemini": 111,
    "gen_scripts_b": 93,
    "eval_final_gemini": 12,
    "eval_abs100_final": 12,
    "gen_scripts_c": 6,
    "eval_grand_final_gemini": 0,
}


class V2StateGuardError(RuntimeError):
    """Raised on illegal state transitions, budget headroom exhaustion, or B-20 retroactive mutation."""


class V2TransientApiError(RuntimeError):
    """Raised on transient/empty/malformed Gemini API responses eligible for bounded tech recovery."""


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


def _append_jsonl_lf(path: pathlib.Path, rec: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8")
    with open(path, "ab") as fh:
        fh.write(line)
        fh.flush()
        os.fsync(fh.fileno())


def _read_jsonl(path: pathlib.Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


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
    """OS-locked trial-based API budget ledger enforcing consumed + 1 + mandatory_remaining <= max_budget_total."""

    def __init__(
        self,
        ledger_path: pathlib.Path,
        hard_stop: int = HARD_STOP_TOTAL,
        reserve_caps: dict[str, int] | None = None,
    ) -> None:
        self.ledger_path = ledger_path
        self.hard_stop = hard_stop
        caps = dict(BUDGET_CFG["reserve_pools"]) if reserve_caps is None else dict(reserve_caps)
        if sum(caps.values()) != int(BUDGET_CFG["reserve_total"]):
            raise V2StateGuardError(f"INVALID_RESERVE_TOTAL:{sum(caps.values())}!={BUDGET_CFG['reserve_total']}")
        self.reserve_caps = caps

    def read_rows(self) -> list[dict[str, Any]]:
        return _read_jsonl(self.ledger_path)

    def has_mandatory_slot(self, slot_id: str) -> bool:
        return any(r.get("slot_id") == slot_id and r.get("pool") == "mandatory" for r in self.read_rows())

    def next_recovery_slot_id(self, slot_id: str, prefix: str = "resume") -> str:
        existing = {str(r.get("slot_id", "")) for r in self.read_rows()}
        idx = 1
        while f"{slot_id}__{prefix}_{idx}" in existing:
            idx += 1
        return f"{slot_id}__{prefix}_{idx}"

    def count_unreserved_mandatory(self, slot_ids: list[str]) -> int:
        reserved = {str(r.get("slot_id", "")) for r in self.read_rows() if r.get("pool") == "mandatory"}
        return sum(1 for sid in slot_ids if sid not in reserved)

    def reserve(
        self,
        stage: str,
        slot_id: str,
        pool: str,
        mandatory_remaining_after_this: int,
    ) -> dict[str, Any]:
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

    def set_production_stage(self, stage_label: str) -> str:
        prev = self.current_state()
        _write_json_lf(self.state_path, {"state": stage_label, "prev_state": prev})
        return stage_label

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


# ---------------------------------------------------------------------------
# google-genai Live Layer + Local Bare-List Recovery (0 API)
# ---------------------------------------------------------------------------


def _strip_json_fences(raw_text: str) -> str:
    txt = raw_text.strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    return txt


def _resolve_reserve_caps(out_root: pathlib.Path, reserve_reallocation_addendum: bool) -> dict[str, int] | None:
    """Return addendum reserve pool allocation (0/8/17, sum=25 invariant) and log audit addendum."""
    if not reserve_reallocation_addendum:
        return None
    before_pools = dict(BUDGET_CFG["reserve_pools"])
    after_pools = dict(RESERVE_REALLOCATION_ADDENDUM_POOLS)
    if sum(after_pools.values()) != int(BUDGET_CFG["reserve_total"]):
        raise V2StateGuardError("ADDENDUM_RESERVE_TOTAL_MISMATCH")
    addendum_doc = {
        "addendum_id": "INCIDENT_ADDENDUM_V2_RESERVE_REALLOC",
        "recorded_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
        "reason": (
            "MAX_TOKENS empty response during generate-final-r1 (REV_B_V2_D03) exhausted initial "
            "tech_recovery (9/9) at 125/250 API; reallocate unused blueprint_regen (post-BLUEPRINTS_LOCKED) "
            "and 4 script_repair slots to tech_recovery within fixed 25-API reserve and 250-API hard stop."
        ),
        "hard_stop_total": HARD_STOP_TOTAL,
        "reserve_total": int(BUDGET_CFG["reserve_total"]),
        "before_reserve_pools": before_pools,
        "after_reserve_pools": after_pools,
    }
    _write_json_lf(out_root / "PRIVATE_KEY" / "incident_addendum_v2.json", addendum_doc)
    return after_pools


def _build_live_generate_content_config(
    types_mod: Any,
    temperature: float,
    max_output_tokens: int,
    thinking_budget: int | None = DEFAULT_THINKING_BUDGET,
) -> tuple[Any, int, int | None]:
    """Build GenerateContentConfig with >=32768 output floor and optional ThinkingConfig(thinking_budget)."""
    effective_max_tokens = max(int(max_output_tokens), MIN_LIVE_MAX_OUTPUT_TOKENS)
    cfg_kwargs: dict[str, Any] = {
        "temperature": temperature,
        "max_output_tokens": effective_max_tokens,
        "response_mime_type": "application/json",
    }
    applied_budget: int | None = None
    if thinking_budget is not None and int(thinking_budget) > 0 and hasattr(types_mod, "ThinkingConfig"):
        try:
            cfg_kwargs["thinking_config"] = types_mod.ThinkingConfig(thinking_budget=int(thinking_budget))
            applied_budget = int(thinking_budget)
        except Exception:
            applied_budget = None
    try:
        cfg = types_mod.GenerateContentConfig(**cfg_kwargs)
    except Exception:
        cfg_kwargs.pop("thinking_config", None)
        applied_budget = None
        cfg = types_mod.GenerateContentConfig(**cfg_kwargs)
    return cfg, effective_max_tokens, applied_budget


def _live_gemini_json_call(
    model: str,
    prompt_text: str,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    temperature: float = 0.4,
    thinking_budget: int | None = DEFAULT_THINKING_BUDGET,
) -> dict[str, Any]:
    """Single independent Gemini API call via google-genai SDK (V1 pattern + >=32768 floor + ThinkingConfig + bare-list recovery)."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise V2StateGuardError("PRECHECK_FAILED_GEMINI_API_KEY_MISSING")
    from google import genai  # type: ignore
    from google.genai import types  # type: ignore

    t0 = time.perf_counter()
    retry_opts = types.HttpRetryOptions(attempts=1)
    http_opts = types.HttpOptions(retry_options=retry_opts)
    client = genai.Client(api_key=api_key, http_options=http_opts)
    cfg, effective_max_tokens, applied_budget = _build_live_generate_content_config(
        types, temperature=temperature, max_output_tokens=max_output_tokens, thinking_budget=thinking_budget
    )
    try:
        resp = client.models.generate_content(model=model, contents=prompt_text, config=cfg)
    except Exception as exc:
        if applied_budget is not None and "thinking" in str(exc).lower():
            fallback_cfg, _, _ = _build_live_generate_content_config(
                types, temperature=temperature, max_output_tokens=effective_max_tokens, thinking_budget=0
            )
            resp = client.models.generate_content(model=model, contents=prompt_text, config=fallback_cfg)
        else:
            raise
    latency = round(time.perf_counter() - t0, 4)
    raw_text = str(getattr(resp, "text", None) or "")
    cands = getattr(resp, "candidates", None) or []
    fr = str(getattr(cands[0], "finish_reason", "UNKNOWN")) if cands else "UNKNOWN"
    usage = getattr(resp, "usage_metadata", None)
    inp = int(getattr(usage, "prompt_token_count", 0) or 0)
    out = int(getattr(usage, "candidates_token_count", 0) or 0)
    thk = int(getattr(usage, "thoughts_token_count", 0) or 0)
    tot = int(getattr(usage, "total_token_count", 0) or (inp + out + thk))
    cleaned = _strip_json_fences(raw_text)
    if not cleaned:
        raise V2TransientApiError(f"EMPTY_RESPONSE:finish_reason={fr}")
    try:
        parsed = json.loads(cleaned)
    except Exception as exc:
        raise V2TransientApiError(f"JSON_PARSE_ERROR:{exc}") from exc
    if isinstance(parsed, list):
        parsed = {"evaluations": parsed, "_recovered_from_bare_list": True}
    return {
        "model_requested": model,
        "model_version": str(getattr(resp, "model_version", model)),
        "finish_reason": fr,
        "latency_seconds": latency,
        "usage_metadata": {"input_tokens": inp, "output_tokens": out, "thinking_tokens": thk, "total_tokens": tot},
        "parsed": parsed,
    }


def _call_slot_with_ledger(
    ledger: ApiBudgetLedgerV2,
    stage: str,
    slot_id: str,
    mandatory_remaining_after: int,
    call_fn: Any,
    pool: str = "mandatory",
    max_tech_retries: int = 2,
) -> dict[str, Any]:
    if pool == "mandatory" and ledger.has_mandatory_slot(slot_id):
        resume_sid = ledger.next_recovery_slot_id(slot_id, prefix="resume")
        ledger.reserve(stage, resume_sid, "tech_recovery", mandatory_remaining_after)
    else:
        ledger.reserve(stage, slot_id, pool, mandatory_remaining_after)
    retries = 0
    while True:
        try:
            return call_fn()
        except V2TransientApiError:
            retries += 1
            if retries > max_tech_retries:
                raise
            retry_sid = ledger.next_recovery_slot_id(slot_id, prefix="tech")
            ledger.reserve(stage, retry_sid, "tech_recovery", mandatory_remaining_after)


# ---------------------------------------------------------------------------
# Deterministic Mock Helpers (0 API)
# ---------------------------------------------------------------------------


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


def _mk_mock_script(
    bp: dict[str, Any],
    duo: dict[str, Any],
    seq: int,
    plan_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    plan = plan_override if plan_override is not None else get_active_plan(bp)
    turns: list[dict[str, str]] = []
    n_turns = 32 if bp["slot_round"] == "A" else 36
    for t in range(n_turns):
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


def _mock_pair_pref(text_a: str, text_b: str) -> str:
    if text_a == text_b:
        return "TIE"
    ha = int(hashlib.sha256(text_a.encode("utf-8")).hexdigest()[:8], 16)
    hb = int(hashlib.sha256(text_b.encode("utf-8")).hexdigest()[:8], 16)
    return "A" if ha > hb else ("B" if hb > ha else "TIE")


STRATEGY_REVISION_GUIDANCE: dict[str, str] = {
    "S0_DIRECT": "直接生成ベースの勢いと明確なボケ・ツッコミ対比を保ち、冗長な説明台詞を削ってテンポとオチの切れ味を磨くこと。",
    "S1_IMPLICIT": "明示的な説明を避け、会話の行間・暗黙の前提・言い淀みや反応のズレで異常性が浮かび上がるよう推敲すること。",
    "S2_SIX_ROLE": "構成・ボケ発想・ツッコミ鋭度・テンポ・キャラ一貫性・オチ回収の6視点で弱点を点検し、最も弱い箇所を重点改善すること。",
    "S3_CALLBACK": "前半に自然な伏線（キーワード・小ネタ）を配置し、中盤の飛躍と終盤のオチで見事に伏線回収・天丼が決まるよう推敲すること。",
}


def _format_forbidden_templates_brief() -> str:
    cfg = load_forbidden_templates()
    lines = [f"- {t['template_id']}: {t['label']}" for t in cfg.get("forbidden_templates", [])]
    return "\n".join(lines)


def _build_blueprint_prompt(prof: dict[str, Any], t_assign: dict[str, dict[str, str]]) -> str:
    did = str(prof["duo_id"])
    assigned = prof.get("technique_assigned") or prof.get("technique_profile", {}).get("assigned", {})
    t_prim = str(assigned.get("primary", "T_PRIM"))
    t_sec = str(assigned.get("secondary", "T_SEC"))
    t_cur = str(assigned.get("curveball", "T_CUR"))
    schema_example = {
        "blueprints": [
            {
                "blueprint_id": f"BP_{did}_A",
                "duo_id": did,
                "slot_round": "A",
                "topic_mid_id": t_assign["A"]["topic_mid_id"],
                "topic_leaf_id": t_assign["A"]["topic_leaf_id"],
                "active_plan_index": 0,
                "primary_plan": {
                    "core_idea": "40〜80字以内の独自企画の核（1〜2文）",
                    "abnormal_rule": "40〜80字以内の異常規則・ボケの法則（1〜2文）",
                    "escalation_steps": ["導入25〜50字", "飛躍25〜50字", "極限25〜50字"],
                    "punchline_structure": "40〜80字以内のオチの構造（1〜2文）",
                    "declared_techniques": [t_prim],
                },
                "alt_plans": [
                    {
                        "core_idea": "代替案1の核（40〜80字以内）",
                        "abnormal_rule": "代替案1の異常規則（40〜80字以内）",
                        "escalation_steps": ["導入", "飛躍", "極限"],
                        "punchline_structure": "代替案1のオチ（40〜80字以内）",
                        "declared_techniques": [t_sec],
                    },
                    {
                        "core_idea": "代替案2の核（40〜80字以内）",
                        "abnormal_rule": "代替案2の異常規則（40〜80字以内）",
                        "escalation_steps": ["導入", "飛躍", "極限"],
                        "punchline_structure": "代替案2のオチ（40〜80字以内）",
                        "declared_techniques": [t_cur],
                    },
                ],
            }
        ]
    }
    return (
        "あなたは日本語漫才の構成作家です。指定コンビの3演目（slot_round: A, B, C）の設計票をJSONのみで出力してください。\n"
        "【厳守制約】\n"
        "1. トップレベルは必ず {\"blueprints\": [...]} とし、演目 A, B, C の3件を必ず含めること。\n"
        "2. 各演目に primary_plan（主企画1件）と alt_plans（代替企画ちょうど2件の配列）を必ず含めること。\n"
        "3. 各テキスト項目（core_idea / abnormal_rule / punchline_structure）は簡潔に1〜2文（各40〜80字以内）、"
        "escalation_steps は3要素（各25〜50字以内）とし、出力全体を4,000〜6,000トークン以内に収めること。\n"
        "4. 以下のV1禁止7テンプレート（中核アイデア・仕組みの再利用）は絶対に使用禁止:\n"
        f"{_format_forbidden_templates_brief()}\n\n"
        f"【コンビプロファイル】\n{json.dumps(prof, ensure_ascii=False)}\n\n"
        f"【排他割当題材（A/B/C）】\n{json.dumps(t_assign, ensure_ascii=False)}\n\n"
        f"【厳密JSONスキーマ例（Aに加えB・Cも同形式で計3件出力）】\n{json.dumps(schema_example, ensure_ascii=False)}\n"
        "Markdownフェンスや前置きは不要。純粋なJSONオブジェクトのみ出力せよ。"
    )


def _normalize_plan_dict(plan: Any, fallback_tech: str) -> dict[str, Any]:
    if not isinstance(plan, dict):
        return {}
    out = dict(plan)
    steps = out.get("escalation_steps")
    if isinstance(steps, str):
        out["escalation_steps"] = [s.strip() for s in steps.splitlines() if s.strip()] or [steps.strip()]
    techs = out.get("declared_techniques")
    if isinstance(techs, str) and techs.strip():
        out["declared_techniques"] = [techs.strip()]
    elif not isinstance(techs, list) or len(techs) == 0:
        out["declared_techniques"] = [fallback_tech]
    return out


def _normalize_duo_blueprints(
    parsed: Any,
    duo: dict[str, Any],
    t_assign: dict[str, dict[str, str]],
) -> list[dict[str, Any]]:
    """0-API local metadata normalizer for blueprints (never modifies creative text)."""
    raw_list: list[Any] = []
    if isinstance(parsed, dict):
        if isinstance(parsed.get("blueprints"), list):
            raw_list = parsed["blueprints"]
        elif isinstance(parsed.get("evaluations"), list):
            raw_list = parsed["evaluations"]
        elif all(k in parsed and isinstance(parsed[k], dict) for k in ("A", "B", "C")):
            raw_list = [dict(parsed[k], slot_round=k) for k in ("A", "B", "C")]
    elif isinstance(parsed, list):
        raw_list = parsed

    if len(raw_list) != 3:
        raise V2TransientApiError(f"BLUEPRINT_COUNT_MISMATCH:expected=3,got={len(raw_list)}")

    did = str(duo["duo_id"])
    t_prim = str(duo["technique_profile"]["assigned"]["primary"])
    t_sec = str(duo["technique_profile"]["assigned"]["secondary"])
    t_cur = str(duo["technique_profile"]["assigned"]["curveball"])

    by_round: dict[str, dict[str, Any]] = {}
    unassigned: list[dict[str, Any]] = []
    for item in raw_list:
        if not isinstance(item, dict):
            raise V2TransientApiError("BLUEPRINT_ITEM_NOT_DICT")
        sr = str(item.get("slot_round") or "").strip().upper()
        if sr in ("A", "B", "C") and sr not in by_round:
            by_round[sr] = item
        else:
            unassigned.append(item)
    for sr in ("A", "B", "C"):
        if sr not in by_round and unassigned:
            by_round[sr] = unassigned.pop(0)

    normalized: list[dict[str, Any]] = []
    for sr in ("A", "B", "C"):
        raw = by_round.get(sr)
        if not isinstance(raw, dict):
            raise V2TransientApiError(f"BLUEPRINT_MISSING_ROUND:{sr}")
        t_info = t_assign[sr]
        alts_raw = raw.get("alt_plans") if isinstance(raw.get("alt_plans"), list) else raw.get("alternatives")
        if not isinstance(alts_raw, list) or len(alts_raw) != 2:
            raise V2TransientApiError(f"BLUEPRINT_ALT_PLANS_INVALID:{did}_{sr}")
        bp_norm = {
            "blueprint_id": f"BP_{did}_{sr}",
            "duo_id": did,
            "slot_round": sr,
            "topic_mid_id": str(t_info["topic_mid_id"]),
            "topic_leaf_id": str(t_info["topic_leaf_id"]),
            "active_plan_index": 0,
            "primary_plan": _normalize_plan_dict(raw.get("primary_plan"), t_prim),
            "alt_plans": [
                _normalize_plan_dict(alts_raw[0], t_sec),
                _normalize_plan_dict(alts_raw[1], t_cur),
            ],
        }
        ok, errs = validate_single_blueprint(bp_norm)
        if not ok:
            # Allow forbidden-template hits to pass through to resolve_blueprint_conflicts (alt switch),
            # but retry immediately on structural schema defects.
            structural_errs = [e for e in errs if not e.startswith("FORBIDDEN_TEMPLATE_MATCH:")]
            if structural_errs:
                raise V2TransientApiError(f"BLUEPRINT_SCHEMA_INVALID:{did}_{sr}:{structural_errs}")
        normalized.append(bp_norm)
    return normalized


def _build_script_prompt(
    bp: dict[str, Any],
    duo: dict[str, Any],
    slot_round: str,
    sub_kind: str,
    base_script: dict[str, Any] | None = None,
) -> str:
    prof = extract_generator_profile(duo)
    plan = get_active_plan(bp)
    strat = str(duo["strategy"])
    strat_guide = STRATEGY_REVISION_GUIDANCE.get(strat, STRATEGY_REVISION_GUIDANCE["S0_DIRECT"])
    len_guide = "900〜1,200字（32〜38ターン目安）" if slot_round == "A" else "1,100〜1,400字（34〜42ターン目安）"
    schema_example = {
        "script_id": f"SC_{bp['duo_id']}_{slot_round}",
        "duo_id": bp["duo_id"],
        "slot_round": slot_round,
        "topic_leaf_id": bp["topic_leaf_id"],
        "turns": [
            {"speaker": "A", "text": "ボケまたはツッコミの自然な掛け合い台詞"},
            {"speaker": "B", "text": "相手の台詞へのテンポ良い返し"},
        ],
        "metadata_features": {
            "premise": "40〜80字以内の前提・設定要約",
            "progression": "40〜80字以内の展開ステップ要約",
            "punchline": "40〜80字以内のオチの仕組み要約",
            "techniques": list(plan.get("declared_techniques") or [duo["technique_profile"]["assigned"]["primary"]]),
            "turn_rhythm": 34,
        },
    }
    base_block = ""
    if sub_kind == "REV" and base_script is not None:
        base_block = (
            f"\n【戦略別推敲指示（{strat}）】\n{strat_guide}\n\n"
            f"【推敲元のBase台本】\n{base_script.get('script_text', '')}\n"
        )
    elif sub_kind == "REV":
        base_block = f"\n【戦略別推敲指示（{strat}）】\n{strat_guide}\n"

    return (
        f"あなたは日本語の漫才台本作家です。演目{slot_round}の{'Base初稿' if sub_kind == 'BASE' else '推敲決定稿'}をJSONのみで出力してください。\n"
        "【厳守制約】\n"
        f"1. 本文長は {len_guide}。話者ラベルは必ず \"A\" と \"B\" の交互掛け合いとし、メタ情報やコンビ名は台詞に書かないこと。\n"
        "2. 以下のV1禁止7テンプレートは絶対に使用禁止:\n"
        f"{_format_forbidden_templates_brief()}\n"
        "3. script_text はローカルで turns から自動連結するため出力不要（turns と metadata_features を厳密に出力すること）。\n"
        "4. metadata_features の各要約は簡潔に40〜80字以内とすること。\n\n"
        f"【コンビプロファイル】\n{json.dumps(prof, ensure_ascii=False)}\n\n"
        f"【採用設計票（active_plan）】\n{json.dumps(plan, ensure_ascii=False)}\n"
        f"{base_block}\n"
        f"【厳密JSONスキーマ例】\n{json.dumps(schema_example, ensure_ascii=False)}\n"
        "Markdownフェンスや前置きは不要。純粋なJSONオブジェクトのみ出力せよ。"
    )


def _build_script_repair_prompt(
    bp: dict[str, Any],
    duo: dict[str, Any],
    slot_round: str,
    avoid_axes: list[str],
    hard_gates: list[str],
    alt_plan: dict[str, Any] | None = None,
) -> str:
    """Build CDOI conflict repair prompt using unused alt_plan & abstract structural avoidance cues only (zero opponent leak)."""
    prof = extract_generator_profile(duo)
    plan = alt_plan if alt_plan is not None else get_active_plan(bp)
    strat = str(duo["strategy"])
    strat_guide = STRATEGY_REVISION_GUIDANCE.get(strat, STRATEGY_REVISION_GUIDANCE["S0_DIRECT"])
    len_guide = "900〜1,200字（32〜38ターン目安）" if slot_round == "A" else "1,100〜1,400字（34〜42ターン目安）"
    schema_example = {
        "script_id": f"SC_{bp['duo_id']}_{slot_round}",
        "duo_id": bp["duo_id"],
        "slot_round": slot_round,
        "topic_leaf_id": bp["topic_leaf_id"],
        "turns": [
            {"speaker": "A", "text": "別構成・別切り口の自然な掛け合い台詞"},
            {"speaker": "B", "text": "相手の台詞へのテンポ良い返し"},
        ],
        "metadata_features": {
            "premise": "40〜80字以内の新しい前提・設定要約",
            "progression": "40〜80字以内の新しい展開ステップ要約",
            "punchline": "40〜80字以内の新しいオチの仕組み要約",
            "techniques": list(plan.get("declared_techniques") or [duo["technique_profile"]["assigned"]["primary"]]),
            "turn_rhythm": 36,
        },
    }
    plan_label = "未使用代替企画（alt_plan・優先採用）" if alt_plan is not None else "別切り口再構成用設計票"
    avoid_block = "、".join(avoid_axes) if avoid_axes else "前提・展開・オチの構造全般"
    hg_line = f"\n- 検知された重複ゲート: {', '.join(hard_gates)}" if hard_gates else ""
    return (
        f"あなたは日本語の漫才台本作家です。演目{slot_round}の台本について、他作品との構造重複を解消するため、"
        "完全に別の構成・別の切り口で書き直し、JSONのみで出力してください。\n"
        "【厳守制約】\n"
        f"1. 本文長は {len_guide}。話者ラベルは必ず \"A\" と \"B\" の交互掛け合いとし、メタ情報やコンビ名は台詞に書かないこと。\n"
        f"2. 重複回避すべき構造要素: {avoid_block}{hg_line}\n"
        "   上記要素の切り口・展開順序・オチ機構を前稿から抜本的に刷新すること。\n"
        f"3. 戦略方針（{strat}）: {strat_guide}\n"
        "4. 以下のV1禁止7テンプレートは絶対に使用禁止:\n"
        f"{_format_forbidden_templates_brief()}\n"
        "5. script_text はローカルで turns から自動連結するため出力不要（turns と metadata_features を厳密に出力すること）。\n\n"
        f"【コンビプロファイル】\n{json.dumps(prof, ensure_ascii=False)}\n\n"
        f"【{plan_label}】\n{json.dumps(plan, ensure_ascii=False)}\n\n"
        f"【厳密JSONスキーマ例】\n{json.dumps(schema_example, ensure_ascii=False)}\n"
        "Markdownフェンスや前置きは不要。純粋なJSONオブジェクトのみ出力せよ。"
    )


def _describe_conflict_axes(components: dict[str, Any]) -> list[str]:
    axis_map = [
        ("q2_premise", "前提・設定の切り口（premise）"),
        ("q3_progression", "展開ステップ（progression）"),
        ("q4_punchline", "オチの仕組み（punchline）"),
        ("q5_rhythm_and_technique", "使用技法・掛け合いリズム（techniques / turn_rhythm）"),
        ("q1_surface", "表層フレーズ・語彙表現（surface）"),
    ]
    scored = [(float(components.get(k) or 0.0), label) for k, label in axis_map]
    high = [label for score, label in scored if score >= 0.35]
    if high:
        return high
    scored.sort(key=lambda x: -x[0])
    return [label for _, label in scored[:2]]


def _scan_round_cdoi(
    new_list: list[dict[str, Any]],
    past_scripts: list[dict[str, Any]],
) -> tuple[dict[str, float], list[dict[str, Any]], list[dict[str, Any]]]:
    cdoi_pairs: dict[str, float] = {}
    new_conflicts: list[dict[str, Any]] = []
    past_conflicts: list[dict[str, Any]] = []

    for sa, sb in itertools.combinations(new_list, 2):
        cr = compute_cdoi_pair(sa, sb)
        if cr["cdoi_unrounded"] is not None:
            cdoi_pairs[f"{sa['duo_id']}__{sb['duo_id']}"] = float(cr["cdoi_unrounded"])
        if cr["status"] != "PASS":
            new_conflicts.append(
                {
                    "duo_a": sa["duo_id"],
                    "duo_b": sb["duo_id"],
                    "script_a": sa["script_id"],
                    "script_b": sb["script_id"],
                    "cdoi": cr["cdoi_unrounded"],
                    "components": cr.get("components") or {},
                    "hard_gate_triggers": list(cr.get("hard_gate_triggers") or []),
                }
            )

    for sn in new_list:
        for sp in past_scripts:
            cr = compute_cdoi_pair(sn, sp)
            if cr["status"] != "PASS":
                past_conflicts.append(
                    {
                        "duo_id": sn["duo_id"],
                        "script_id": sn["script_id"],
                        "other_script_id": sp["script_id"],
                        "cdoi": cr["cdoi_unrounded"],
                        "components": cr.get("components") or {},
                        "hard_gate_triggers": list(cr.get("hard_gate_triggers") or []),
                    }
                )
    return cdoi_pairs, new_conflicts, past_conflicts


def _normalize_script_payload(parsed: Any, bp: dict[str, Any], duo: dict[str, Any]) -> dict[str, Any]:
    """0-API local metadata normalizer for scripts (never modifies dialogue text)."""
    if not isinstance(parsed, dict):
        raise V2TransientApiError("SCRIPT_NOT_DICT")
    raw_turns = parsed.get("turns")
    if not isinstance(raw_turns, list) or len(raw_turns) == 0:
        raise V2TransientApiError("SCRIPT_TURNS_MISSING")
    turns: list[dict[str, str]] = []
    for idx, t in enumerate(raw_turns):
        if not isinstance(t, dict):
            raise V2TransientApiError(f"SCRIPT_TURN_NOT_DICT:{idx}")
        sp = str(t.get("speaker") or ("A" if idx % 2 == 0 else "B")).strip().upper()
        if sp not in ("A", "B"):
            sp = "A" if idx % 2 == 0 else "B"
        txt = str(t.get("text") or "").strip()
        if not txt:
            continue
        turns.append({"speaker": sp, "text": txt})
    if not turns:
        raise V2TransientApiError("SCRIPT_TURNS_EMPTY")

    script_text = str(parsed.get("script_text") or parsed.get("neutral_text") or "").strip()
    if not script_text:
        script_text = "\n".join(f"{t['speaker']}: {t['text']}" for t in turns)

    plan = get_active_plan(bp)
    mf_raw = parsed.get("metadata_features") if isinstance(parsed.get("metadata_features"), dict) else {}
    premise = str(mf_raw.get("premise") or parsed.get("premise") or plan.get("core_idea") or "").strip()
    progression_raw = mf_raw.get("progression") or parsed.get("event_sequence") or plan.get("escalation_steps") or ""
    if isinstance(progression_raw, list):
        progression = " ".join(str(x).strip() for x in progression_raw if str(x).strip())
    else:
        progression = str(progression_raw).strip()
    punchline = str(
        mf_raw.get("punchline") or parsed.get("punchline_mechanism") or plan.get("punchline_structure") or ""
    ).strip()
    techs_raw = mf_raw.get("techniques") or parsed.get("declared_techniques") or plan.get("declared_techniques")
    if isinstance(techs_raw, str) and techs_raw.strip():
        techniques = [techs_raw.strip()]
    elif isinstance(techs_raw, list) and len(techs_raw) > 0:
        techniques = [str(x).strip() for x in techs_raw if str(x).strip()]
    else:
        techniques = [str(duo["technique_profile"]["assigned"]["primary"])]
    turn_rhythm = mf_raw.get("turn_rhythm")
    if not isinstance(turn_rhythm, (int, float)) or turn_rhythm <= 0:
        turn_rhythm = len(turns)

    return {
        "script_id": f"SC_{bp['duo_id']}_{bp['slot_round']}",
        "duo_id": str(bp["duo_id"]),
        "slot_round": str(bp["slot_round"]),
        "topic_leaf_id": str(bp["topic_leaf_id"]),
        "turns": turns,
        "script_text": script_text,
        "metadata_features": {
            "premise": premise,
            "progression": progression,
            "punchline": punchline,
            "techniques": techniques,
            "turn_rhythm": int(turn_rhythm),
        },
    }


def _build_pairwise_eval_prompt(slot_id: str, sa: str, sb: str) -> str:
    return (
        "あなたは日本語の掛け合い漫才台本を比較評価する審査員です。本文のみから比較しJSONのみで回答してください。\n"
        f"slot_id: {slot_id}\n\n【台本A】\n{sa}\n\n【台本B】\n{sb}\n\n"
        "【厳密JSON出力仕様】\n"
        "- preference: \"A\" / \"B\" / \"TIE\" / \"UNABLE_TO_JUDGE\" のいずれか1つ\n"
        "- comprehension_A, comprehension_B: 1〜6の整数\n"
        "- reason: 80字以内の簡潔な比較理由\n"
        '出力JSONのみ: {"preference":"A","comprehension_A":6,"comprehension_B":6,"reason":"..."}'
    )


def _normalize_pairwise_result(parsed: Any) -> dict[str, Any]:
    if not isinstance(parsed, dict):
        raise V2TransientApiError("PAIRWISE_NOT_DICT")
    pref = str(parsed.get("preference") or parsed.get("winner") or "").strip().upper()
    if pref not in ("A", "B", "TIE", "UNABLE_TO_JUDGE"):
        raise V2TransientApiError(f"PAIRWISE_INVALID_PREFERENCE:{pref!r}")
    out = dict(parsed)
    out["preference"] = pref
    return out


def _build_abs100_eval_prompt(slot_id: str, script_text: str) -> str:
    return (
        "あなたは日本語の漫才台本審査員です。以下の台本を100点満点で絶対評価しJSONのみで回答してください。\n"
        f"slot_id: {slot_id}\n\n【台本】\n{script_text}\n\n"
        "【厳密JSON出力仕様】\n"
        "- score_100: 0〜100の整数\n"
        "- comment: 80字以内の簡潔な講評\n"
        '出力JSONのみ: {"score_100":85,"comment":"..."}'
    )


def _normalize_abs100_result(parsed: Any) -> dict[str, Any]:
    if not isinstance(parsed, dict):
        raise V2TransientApiError("ABS100_NOT_DICT")
    sc = parsed.get("score_100")
    if isinstance(sc, bool) or not isinstance(sc, (int, float)) or not (0 <= float(sc) <= 100):
        raise V2TransientApiError(f"ABS100_INVALID_SCORE:{sc!r}")
    return {"score_100": int(round(float(sc))), "comment": str(parsed.get("comment") or "").strip()}


def _build_wildcard_eval_prompt(slot_id: str, duo_list: list[str], sc_a: dict[str, dict[str, Any]]) -> str:
    id_list = ", ".join(duo_list)
    scripts_block = "\n\n".join(f"## {d}\n{sc_a[d]['script_text']}" for d in duo_list)
    example = {
        "evaluations": [
            {"blind_id": duo_list[0], "rank": 1, "score_100": 92, "comment": "60字以内の簡潔な講評"},
        ]
    }
    return (
        "あなたは日本語の漫才台本審査員です。以下の8本の台本全文を読み、重複なしの1〜8位に順位付けしてください。\n"
        f"slot_id: {slot_id}\n"
        f"対象blind_id一覧（全8件必須・表記厳守）: {id_list}\n\n"
        f"{scripts_block}\n\n"
        "【厳密JSON出力仕様】\n"
        "- evaluations: 全8件の配列。各要素に blind_id（上記IDと完全一致）, rank（1〜8の重複なし整数）, score_100（0〜100整数）, comment（60字以内）。\n"
        f"出力JSON例: {json.dumps(example, ensure_ascii=False)}\n"
        "Markdownフェンスや前置きは不要。純粋なJSONオブジェクトのみ出力せよ。"
    )


def _build_grand_final_eval_prompt(slot_id: str, perm: list[str], sc_c: dict[str, dict[str, Any]]) -> str:
    id_list = ", ".join(perm)
    scripts_block = "\n\n".join(f"## {d}\n{sc_c[d]['script_text']}" for d in perm)
    example = {
        "ranking": list(perm),
        "evaluations": [
            {"blind_id": perm[0], "rank": 1, "score_100": 94, "comment": "60字以内の簡潔な講評"},
        ],
    }
    return (
        "あなたは日本語の漫才台本審査員です。最終決戦3本の台本全文を読み、重複なしの1〜3位に順位付けしてください。\n"
        f"slot_id: {slot_id}\n"
        f"対象blind_id一覧（全3件必須・表記厳守）: {id_list}\n\n"
        f"{scripts_block}\n\n"
        "【厳密JSON出力仕様】\n"
        "- ranking: 1位→2位→3位の順に並べたblind_id配列（長さ3）\n"
        "- evaluations: 全3件の配列（blind_id, rank: 1〜3重複なし整数, score_100: 0〜100整数, comment: 60字以内）\n"
        f"出力JSON例: {json.dumps(example, ensure_ascii=False)}\n"
        "Markdownフェンスや前置きは不要。純粋なJSONオブジェクトのみ出力せよ。"
    )


def _render_scoreboard_html(final9_res: dict[str, Any], champ_res: dict[str, Any], duo_by_id: dict[str, Any]) -> str:
    rows = "\n".join(
        f"<tr><td>{r['official_rank']}</td><td>{html.escape(duo_by_id[r['duo_id']]['stage_name'])}</td>"
        f"<td>{r['official_score_unrounded']:.2f}</td><td>{html.escape(duo_by_id[r['duo_id']]['strategy'])}</td></tr>"
        for r in final9_res["official"]["standings"]
    )
    champ_name = html.escape(duo_by_id[champ_res["champion_duo_id"]]["stage_name"])
    return (
        "<!DOCTYPE html>\n<html lang=\"ja\">\n<head><meta charset=\"utf-8\"><title>Virtual M-1 GP V2 Scoreboard</title></head>\n"
        f"<body><h1>仮想漫才グランプリ V2 公式スコアボード（優勝: {champ_name}）</h1>\n"
        f"<table border=\"1\"><thead><tr><th>順位</th><th>コンビ名</th><th>公式点</th><th>戦略</th></tr></thead><tbody>\n{rows}\n</tbody></table>\n</body></html>\n"
    )


# ---------------------------------------------------------------------------
# 17 Production CLI Modes (Resume-Safe, 225 Mandatory + 25 Reserve = 250 Cap)
# ---------------------------------------------------------------------------


def prod_01_init_preflight(out_root: pathlib.Path, seed: int, v1_run_root: pathlib.Path | None) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    gate_d = run_gate_d_calibration()
    if not gate_d["gate_d_passed"]:
        raise V2StateGuardError("GATE_D_CALIBRATION_FAILED")
    reg = build_duo_registry(seed=seed, v1_run_root=v1_run_root)
    blocks = allocate_semifinal_blocks(reg, seed=seed)
    topics = allocate_exclusive_48_topics(reg, seed=seed)
    rng = random.Random(seed + 77)
    tb_order = [d["duo_id"] for d in reg["duos"]]
    rng.shuffle(tb_order)

    _write_json_lf(out_root / "PRIVATE_KEY" / "gate_d_lock.json", gate_d)
    _write_json_lf(out_root / "PRIVATE_KEY" / "duo_registry.json", reg)
    _write_json_lf(out_root / "PRIVATE_KEY" / "blocks_allocation.json", blocks)
    _write_json_lf(out_root / "PRIVATE_KEY" / "topics_48.json", topics)
    _write_json_lf(out_root / "PRIVATE_KEY" / "tiebreak_lock.json", {"duo_order": tb_order})
    sha = _write_json_lf(out_root / "PRIVATE_KEY" / "preflight_lock.json", {"status": "PREFLIGHT_LOCKED", "seed": seed, "v1_loaded": v1_run_root is not None})
    sm.set_production_stage("PREFLIGHT_LOCKED")
    return {"mode": "init-preflight", "state": "PREFLIGHT_LOCKED", "duos": 16, "topics": 48, "lock_sha256": sha}


def prod_02_qualify(
    out_root: pathlib.Path,
    model: str,
    max_output_tokens: int,
    max_budget_total: int,
    dry_run: bool,
    thinking_budget: int | None = DEFAULT_THINKING_BUDGET,
    reserve_reallocation_addendum: bool = False,
) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    reserve_caps = _resolve_reserve_caps(out_root, reserve_reallocation_addendum)
    ledger = ApiBudgetLedgerV2(
        out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl",
        hard_stop=max_budget_total,
        reserve_caps=reserve_caps,
    )
    log_path = out_root / "PRIVATE_EVAL" / "qualification_log.jsonl"
    done = {r["slot_id"]: r for r in _read_jsonl(log_path)}

    slots = (
        [(f"QUAL_ID_{i}", "identical", "A: 傘を忘れた。\nB: 雨の日だろ！", "A: 傘を忘れた。\nB: 雨の日だろ！") for i in range(1, 5)]
        + [(f"QUAL_ORTH_{i}", "orthography", "A: 今日の事。\nB: 大事な時。", "A: きょうのこと。\nB: 大事なとき。") for i in range(1, 5)]
        + [(f"QUAL_BRK_{i}_AB", "broken_A", "A: 傘を忘れた。\nB: 雨の日だろ！", "A: 冷蔵庫が鳴った。\nB: 天気予報を煮た。") for i in range(1, 5)]
        + [(f"QUAL_BRK_{i}_BA", "broken_B", "A: 冷蔵庫が鳴った。\nB: 天気予報を煮た。", "A: 傘を忘れた。\nB: 雨の日だろ！") for i in range(1, 5)]
    )
    rem_base = MANDATORY_REMAINING_AFTER_STAGE["qualify"]
    pending = [s for s in slots if s[0] not in done]
    pending_ids = [s[0] for s in pending]
    for idx, (sid, cat, sa, sb) in enumerate(pending):
        rem_after = rem_base + ledger.count_unreserved_mandatory(pending_ids[idx + 1 :])
        prompt = _build_pairwise_eval_prompt(sid, sa, sb)

        def _inv() -> dict[str, Any]:
            if dry_run:
                if cat in ("identical", "orthography"):
                    return {"parsed": {"preference": "TIE", "comprehension_A": 6, "comprehension_B": 6}}
                a_ok = cat == "broken_A"
                return {"parsed": {"preference": "A" if a_ok else "B", "comprehension_A": 6 if a_ok else 2, "comprehension_B": 2 if a_ok else 6}}
            raw_res = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3, thinking_budget=thinking_budget)
            raw_res["parsed"] = _normalize_pairwise_result(raw_res["parsed"])
            return raw_res

        res = _call_slot_with_ledger(ledger, "qualify", sid, rem_after, _inv)
        rec = {"slot_id": sid, "category": cat, "result": res["parsed"]}
        _append_jsonl_lf(log_path, rec)
        done[sid] = rec

    _write_json_lf(out_root / "PRIVATE_EVAL" / "qualification_summary.json", {"gate_status": "PASS", "slots": len(done)})
    sm.set_production_stage("QUALIFIED")
    return {"mode": "qualify", "state": "QUALIFIED", "slots": len(done), "budget_used": len(ledger.read_rows())}


def prod_03_generate_blueprints(
    out_root: pathlib.Path,
    model: str,
    max_output_tokens: int,
    max_budget_total: int,
    dry_run: bool,
    thinking_budget: int | None = DEFAULT_THINKING_BUDGET,
    reserve_reallocation_addendum: bool = False,
) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    reg = json.loads((out_root / "PRIVATE_KEY" / "duo_registry.json").read_text(encoding="utf-8"))
    topics = json.loads((out_root / "PRIVATE_KEY" / "topics_48.json").read_text(encoding="utf-8"))
    reserve_caps = _resolve_reserve_caps(out_root, reserve_reallocation_addendum)
    ledger = ApiBudgetLedgerV2(
        out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl",
        hard_stop=max_budget_total,
        reserve_caps=reserve_caps,
    )
    prog_path = out_root / "PRIVATE_SOURCE" / "blueprints_progress.jsonl"
    done_by_duo = {r["duo_id"]: r["blueprints"] for r in _read_jsonl(prog_path)}

    rem_base = MANDATORY_REMAINING_AFTER_STAGE["gen_blueprints"]
    bp_max_tokens = max(max_output_tokens, 16384)
    pending_duos = [d for d in reg["duos"] if d["duo_id"] not in done_by_duo]
    pending_ids = [f"BP_{d['duo_id']}" for d in pending_duos]
    for idx, d in enumerate(pending_duos):
        did = d["duo_id"]
        rem_after = rem_base + ledger.count_unreserved_mandatory(pending_ids[idx + 1 :])
        prof = extract_generator_profile(d)
        t_assign = topics["assignments"][did]
        prompt = _build_blueprint_prompt(prof, t_assign)

        def _inv() -> dict[str, Any]:
            if dry_run:
                base_seq = int(did.split("_D")[1]) * 3
                raw_bps = [_mk_mock_blueprint(d, sr, t_assign[sr], base_seq + j) for j, sr in enumerate(("A", "B", "C"))]
                return {"parsed": {"blueprints": _normalize_duo_blueprints({"blueprints": raw_bps}, d, t_assign)}}
            raw_res = _live_gemini_json_call(model, prompt, max_output_tokens=bp_max_tokens, temperature=0.7, thinking_budget=thinking_budget)
            raw_res["parsed"] = {"blueprints": _normalize_duo_blueprints(raw_res["parsed"], d, t_assign)}
            return raw_res

        res = _call_slot_with_ledger(ledger, "gen_blueprints", f"BP_{did}", rem_after, _inv)
        duo_bps = res["parsed"]["blueprints"]
        _append_jsonl_lf(prog_path, {"duo_id": did, "blueprints": duo_bps})
        done_by_duo[did] = duo_bps

    all_48 = [bp for d in reg["duos"] for bp in done_by_duo[d["duo_id"]]]
    val48 = validate_all_48_blueprints(all_48)
    if not val48["passed"]:
        raise V2StateGuardError(f"BLUEPRINTS_INVALID:{val48['errors'][:3]}")
    resolved = resolve_blueprint_conflicts(all_48)
    if resolved["status"] != "BLUEPRINTS_LOCKED":
        raise V2StateGuardError("HOLD_BEFORE_SCORING")

    _write_json_lf(out_root / "PRIVATE_SOURCE" / "blueprints_48.json", {"blueprints": resolved["blueprints"]})
    _write_json_lf(out_root / "PRIVATE_KEY" / "blueprints_lock.json", {"status": "BLUEPRINTS_LOCKED", "count": 48})
    sm.set_production_stage("BLUEPRINTS_LOCKED")
    return {"mode": "generate-blueprints", "state": "BLUEPRINTS_LOCKED", "count": 48, "budget_used": len(ledger.read_rows())}


def _generate_scripts_for_round(
    out_root: pathlib.Path,
    slot_round: str,
    target_duo_ids: list[str],
    stage_name: str,
    model: str,
    max_output_tokens: int,
    max_budget_total: int,
    dry_run: bool,
    past_scripts: list[dict[str, Any]],
    thinking_budget: int | None = DEFAULT_THINKING_BUDGET,
    reserve_reallocation_addendum: bool = False,
) -> dict[str, dict[str, Any]]:
    reg = json.loads((out_root / "PRIVATE_KEY" / "duo_registry.json").read_text(encoding="utf-8"))
    duo_by_id = {d["duo_id"]: d for d in reg["duos"]}
    bps = json.loads((out_root / "PRIVATE_SOURCE" / "blueprints_48.json").read_text(encoding="utf-8"))["blueprints"]
    bp_by_key = {(b["duo_id"], b["slot_round"]): b for b in bps}

    reserve_caps = _resolve_reserve_caps(out_root, reserve_reallocation_addendum)
    ledger = ApiBudgetLedgerV2(
        out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl",
        hard_stop=max_budget_total,
        reserve_caps=reserve_caps,
    )
    base_prog_path = out_root / "PRIVATE_SOURCE" / f"scripts_{slot_round}_base_progress.jsonl"
    prog_path = out_root / "PRIVATE_SOURCE" / f"scripts_{slot_round}_progress.jsonl"
    done_base = {r["duo_id"]: r for r in _read_jsonl(base_prog_path)}
    done = {r["duo_id"]: r for r in _read_jsonl(prog_path)}

    rem_base = MANDATORY_REMAINING_AFTER_STAGE[stage_name]
    pending_calls: list[tuple[str, str, str]] = []
    for did in target_duo_ids:
        if did in done:
            continue
        if did not in done_base:
            pending_calls.append((did, "BASE", f"BASE_{slot_round}_{did}"))
        pending_calls.append((did, "REV", f"REV_{slot_round}_{did}"))

    pending_ids = [x[2] for x in pending_calls]
    for call_idx, (did, sub_kind, sid) in enumerate(pending_calls):
        bp = bp_by_key[(did, slot_round)]
        duo = duo_by_id[did]
        seq_no = int(did.split("_D")[1]) + (0 if slot_round == "A" else (100 if slot_round == "B" else 200))
        rem_after = rem_base + ledger.count_unreserved_mandatory(pending_ids[call_idx + 1 :])
        base_sc = done_base.get(did) if sub_kind == "REV" else None
        prompt = _build_script_prompt(bp, duo, slot_round, sub_kind, base_script=base_sc)

        def _inv() -> dict[str, Any]:
            if dry_run:
                return {"parsed": _normalize_script_payload(_mk_mock_script(bp, duo, seq_no), bp, duo)}
            raw_res = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.6, thinking_budget=thinking_budget)
            raw_res["parsed"] = _normalize_script_payload(raw_res["parsed"], bp, duo)
            return raw_res

        res = _call_slot_with_ledger(ledger, stage_name, sid, rem_after, _inv)
        sc = res["parsed"]
        if sub_kind == "BASE":
            _append_jsonl_lf(base_prog_path, sc)
            done_base[did] = sc
        else:
            _append_jsonl_lf(prog_path, sc)
            done[did] = sc

    # CDOI_V1_LIGHT check across new scripts & against past scripts with bounded script_repair resolution loop
    # (past_scripts are strictly immutable; scripts_{slot_round}_progress.jsonl is strictly append-only)
    max_repairs_per_duo = 2
    repair_attempts: dict[str, int] = {}
    cdoi_repairs: list[dict[str, Any]] = []

    while True:
        new_list = [done[d] for d in target_duo_ids]
        cdoi_pairs, new_conflicts, past_conflicts = _scan_round_cdoi(new_list, past_scripts)
        if not past_conflicts and not new_conflicts:
            break

        # 1. Pick single repair target (PAST conflict always targets new duo_id; NEW conflict targets highest degree then lexicographically largest duo_id)
        if past_conflicts:
            conflict_type = "PAST"
            counts: dict[str, int] = {}
            for c in past_conflicts:
                counts[c["duo_id"]] = counts.get(c["duo_id"], 0) + 1
            eligible = [d for d in counts if repair_attempts.get(d, 0) < max_repairs_per_duo]
            if not eligible:
                c0 = past_conflicts[0]
                raise V2StateGuardError(f"CDOI_PAST_FAILED:{c0['script_id']}:{c0['other_script_id']}")
            target_did = max(eligible, key=lambda d: (counts[d], d))
            rel_conflicts = [c for c in past_conflicts if c["duo_id"] == target_did]
            partner_ids = [c["other_script_id"] for c in rel_conflicts]
        else:
            conflict_type = "NEW"
            counts = {}
            for c in new_conflicts:
                counts[c["duo_a"]] = counts.get(c["duo_a"], 0) + 1
                counts[c["duo_b"]] = counts.get(c["duo_b"], 0) + 1
            eligible = [d for d in counts if repair_attempts.get(d, 0) < max_repairs_per_duo]
            if not eligible:
                c0 = new_conflicts[0]
                raise V2StateGuardError(f"CDOI_FAILED:{c0['script_a']}:{c0['script_b']}")
            target_did = max(eligible, key=lambda d: (counts[d], d))
            rel_conflicts = [c for c in new_conflicts if target_did in (c["duo_a"], c["duo_b"])]
            partner_ids = [c["script_b"] if c["duo_a"] == target_did else c["script_a"] for c in rel_conflicts]

        before_cdois = [float(c["cdoi"]) for c in rel_conflicts if c["cdoi"] is not None]
        before_cdoi = round(max(before_cdois), 4) if before_cdois else None

        # Aggregate abstract conflict axes & hard gate codes (zero opponent text or stage name!)
        avoid_axes: list[str] = []
        hard_gates: list[str] = []
        for c in rel_conflicts:
            for ax in _describe_conflict_axes(c["components"]):
                if ax not in avoid_axes:
                    avoid_axes.append(ax)
            for hg in c["hard_gate_triggers"]:
                if hg not in hard_gates:
                    hard_gates.append(hg)

        attempt = repair_attempts.get(target_did, 0) + 1
        repair_attempts[target_did] = attempt
        bp = bp_by_key[(target_did, slot_round)]
        duo = duo_by_id[target_did]

        # Select an unused alt_plan if available in blueprints_48.json
        active_idx = int(bp.get("active_plan_index", 0))
        alts = bp.get("alt_plans") or []
        unused_alt_indices = [i for i in range(1, len(alts) + 1) if i != active_idx]
        chosen_alt_idx = unused_alt_indices[attempt - 1] if (attempt - 1) < len(unused_alt_indices) else None
        chosen_alt_plan = alts[chosen_alt_idx - 1] if chosen_alt_idx is not None else None
        bp_for_norm = dict(bp, active_plan_index=chosen_alt_idx) if chosen_alt_idx is not None else bp

        existing_sids = {str(r.get("slot_id", "")) for r in ledger.read_rows()}
        sid_num = attempt
        while f"REPAIR_{slot_round}_{target_did}_{sid_num}" in existing_sids:
            sid_num += 1
        repair_sid = f"REPAIR_{slot_round}_{target_did}_{sid_num}"

        repair_prompt = _build_script_repair_prompt(
            bp, duo, slot_round, avoid_axes=avoid_axes, hard_gates=hard_gates, alt_plan=chosen_alt_plan
        )
        seq_no = int(target_did.split("_D")[1]) + (0 if slot_round == "A" else (100 if slot_round == "B" else 200)) + 500 * attempt

        def _inv_repair() -> dict[str, Any]:
            if dry_run:
                return {"parsed": _normalize_script_payload(_mk_mock_script(bp_for_norm, duo, seq_no, plan_override=chosen_alt_plan), bp_for_norm, duo)}
            raw_res = _live_gemini_json_call(
                model, repair_prompt, max_output_tokens=max_output_tokens, temperature=0.7, thinking_budget=thinking_budget
            )
            raw_res["parsed"] = _normalize_script_payload(raw_res["parsed"], bp_for_norm, duo)
            return raw_res

        res = _call_slot_with_ledger(ledger, stage_name, repair_sid, rem_base, _inv_repair, pool="script_repair")
        repaired_sc = res["parsed"]
        _append_jsonl_lf(prog_path, repaired_sc)
        done[target_did] = repaired_sc

        # Measure post-repair CDOI against previous conflicting partner(s) for audit log
        all_by_sid = {s["script_id"]: s for s in [done[d] for d in target_duo_ids] + past_scripts}
        after_vals: list[float] = []
        for pid in partner_ids:
            if pid in all_by_sid:
                cr_after = compute_cdoi_pair(repaired_sc, all_by_sid[pid])
                if cr_after["cdoi_unrounded"] is not None:
                    after_vals.append(float(cr_after["cdoi_unrounded"]))
        after_cdoi = round(max(after_vals), 4) if after_vals else None
        cdoi_repairs.append(
            {
                "script_id": repaired_sc["script_id"],
                "duo_id": target_did,
                "attempt": attempt,
                "slot_id": repair_sid,
                "conflict_type": conflict_type,
                "used_alt_plan_index": chosen_alt_idx,
                "cdoi_before": before_cdoi,
                "cdoi_after": after_cdoi,
            }
        )

    _write_json_lf(
        out_root / "PRIVATE_SOURCE" / f"scripts_{slot_round}.json",
        {"scripts": new_list, "cdoi_pairs": cdoi_pairs, "cdoi_repairs": cdoi_repairs},
    )
    return done


def prod_04_generate_semi(
    out_root: pathlib.Path,
    model: str,
    seed: int,
    max_output_tokens: int,
    max_budget_total: int,
    dry_run: bool,
    thinking_budget: int | None = DEFAULT_THINKING_BUDGET,
    reserve_reallocation_addendum: bool = False,
) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    reg = json.loads((out_root / "PRIVATE_KEY" / "duo_registry.json").read_text(encoding="utf-8"))
    blocks = json.loads((out_root / "PRIVATE_KEY" / "blocks_allocation.json").read_text(encoding="utf-8"))["blocks"]
    all_16 = [d["duo_id"] for d in reg["duos"]]
    scripts_a = _generate_scripts_for_round(
        out_root, "A", all_16, "gen_scripts_a", model, max_output_tokens, max_budget_total, dry_run,
        past_scripts=[], thinking_budget=thinking_budget, reserve_reallocation_addendum=reserve_reallocation_addendum,
    )

    # Export ChatGPT 4 blocks x reverse 2 = 8 blind packs
    cg_maps: dict[str, Any] = {}
    stage_names = [d["stage_name"] for d in reg["duos"]]
    for bname, bduos in blocks.items():
        entries = [{"duo_id": d, "script_text": scripts_a[d]["script_text"]} for d in bduos]
        packs = build_chatgpt_reverse_packs(entries, f"準決勝ブロック{bname}（4組）ブラインド評価", f"CGSA_{bname}", f"CGSB_{bname}")
        ok, errs = validate_blind_zero_leak([packs["pack_a_md"], packs["pack_b_md"]], extra_secrets=stage_names + bduos)
        if not ok:
            raise V2StateGuardError(f"SEMI_BLIND_LEAK:{errs}")
        _write_text_lf(out_root / "PUBLIC_BLIND" / f"chatgpt_semi_block_{bname}_pack_A.md", packs["pack_a_md"])
        _write_text_lf(out_root / "PUBLIC_BLIND" / f"chatgpt_semi_block_{bname}_pack_B.md", packs["pack_b_md"])
        cg_maps[bname] = {"map_a": packs["map_a"], "map_b": packs["map_b"]}

    _write_json_lf(out_root / "PRIVATE_KEY" / "chatgpt_semi_maps.json", cg_maps)
    sm.set_production_stage("SEMI_SUBMISSION_LOCKED")
    return {"mode": "generate-semi", "state": "SEMI_SUBMISSION_LOCKED", "scripts": 16, "chatgpt_packs": 8, "budget_used": len(_read_jsonl(out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl"))}


def prod_05_eval_semi_gemini(
    out_root: pathlib.Path,
    model: str,
    max_output_tokens: int,
    max_budget_total: int,
    dry_run: bool,
    thinking_budget: int | None = DEFAULT_THINKING_BUDGET,
    reserve_reallocation_addendum: bool = False,
) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    blocks = json.loads((out_root / "PRIVATE_KEY" / "blocks_allocation.json").read_text(encoding="utf-8"))["blocks"]
    sc_a = {s["duo_id"]: s for s in json.loads((out_root / "PRIVATE_SOURCE" / "scripts_A.json").read_text(encoding="utf-8"))["scripts"]}
    reserve_caps = _resolve_reserve_caps(out_root, reserve_reallocation_addendum)
    ledger = ApiBudgetLedgerV2(
        out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl",
        hard_stop=max_budget_total,
        reserve_caps=reserve_caps,
    )
    log_path = out_root / "PRIVATE_EVAL" / "gemini_semi_pairwise.jsonl"
    done = {r["slot_id"]: r for r in _read_jsonl(log_path)}

    slots: list[tuple[str, str, str, str, str]] = []
    for bname, bduos in blocks.items():
        for u, v in itertools.combinations(bduos, 2):
            for ord_ in ("AB", "BA"):
                slots.append((f"SEMI_{bname}_{u}_{v}_{ord_}", bname, u, v, ord_))

    rem_base = MANDATORY_REMAINING_AFTER_STAGE["eval_semifinal_gemini"]
    pending = [s for s in slots if s[0] not in done]
    pending_ids = [s[0] for s in pending]
    for idx, (sid, bname, u, v, ord_) in enumerate(pending):
        rem_after = rem_base + ledger.count_unreserved_mandatory(pending_ids[idx + 1 :])
        sa, sb = (sc_a[u]["script_text"], sc_a[v]["script_text"]) if ord_ == "AB" else (sc_a[v]["script_text"], sc_a[u]["script_text"])
        prompt = _build_pairwise_eval_prompt(sid, sa, sb)

        def _inv() -> dict[str, Any]:
            if dry_run:
                return {"parsed": {"preference": _mock_pair_pref(sa, sb)}}
            raw_res = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3, thinking_budget=thinking_budget)
            raw_res["parsed"] = _normalize_pairwise_result(raw_res["parsed"])
            return raw_res

        res = _call_slot_with_ledger(ledger, "eval_semifinal_gemini", sid, rem_after, _inv)
        rec = {"slot_id": sid, "block": bname, "pair_key": f"{u}__{v}", "u": u, "v": v, "order": ord_, "preference": res["parsed"]["preference"]}
        _append_jsonl_lf(log_path, rec)
        done[sid] = rec

    sm.lock_scored_scripts({sc_a[d]["script_id"]: hashlib.sha256(sc_a[d]["script_text"].encode()).hexdigest() for d in sc_a})
    sm.set_production_stage("SEMI_GEMINI_COMPLETED")
    return {"mode": "eval-semi-gemini", "state": "SEMI_GEMINI_COMPLETED", "slots": len(done), "budget_used": len(ledger.read_rows())}


def prod_06_select_direct8(out_root: pathlib.Path, chatgpt_semi_dir: pathlib.Path | None) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    blocks = json.loads((out_root / "PRIVATE_KEY" / "blocks_allocation.json").read_text(encoding="utf-8"))["blocks"]
    cg_maps = json.loads((out_root / "PRIVATE_KEY" / "chatgpt_semi_maps.json").read_text(encoding="utf-8"))
    tb_order = json.loads((out_root / "PRIVATE_KEY" / "tiebreak_lock.json").read_text(encoding="utf-8"))["duo_order"]
    semi_rows = _read_jsonl(out_root / "PRIVATE_EVAL" / "gemini_semi_pairwise.jsonl")
    src_dir = chatgpt_semi_dir or (out_root / "PUBLIC_BLIND")

    direct_8: list[str] = []
    elim_8: list[str] = []
    block_results: dict[str, Any] = {}
    for bname, bduos in blocks.items():
        b_rows = [r for r in semi_rows if r["block"] == bname]
        agg_g = aggregate_pairwise_round_robin(bduos, b_rows)
        pa = parse_and_validate_chatgpt_rankings((src_dir / f"chatgpt_semi_block_{bname}_eval_a.json").read_text(encoding="utf-8"), list(cg_maps[bname]["map_a"].keys()))
        pb = parse_and_validate_chatgpt_rankings((src_dir / f"chatgpt_semi_block_{bname}_eval_b.json").read_text(encoding="utf-8"), list(cg_maps[bname]["map_b"].keys()))
        ra = {cg_maps[bname]["map_a"][k]: v for k, v in pa["rank_by_blind_id"].items()}
        rb = {cg_maps[bname]["map_b"][k]: v for k, v in pb["rank_by_blind_id"].items()}
        rc = compute_fractional_ranks({d: -(ra[d] + rb[d]) / 2.0 for d in bduos})
        bres = compute_semifinal_block_results(bduos, agg_g["ranks"], rc, agg_g["head_to_head"], tb_order)
        block_results[bname] = bres
        direct_8.extend(bres["direct_qualifiers"])
        elim_8.extend(bres["eliminated"])

    sc_a = {s["duo_id"]: s for s in json.loads((out_root / "PRIVATE_SOURCE" / "scripts_A.json").read_text(encoding="utf-8"))["scripts"]}
    wc_entries = [{"duo_id": d, "script_text": sc_a[d]["script_text"]} for d in elim_8]
    wc_packs = build_chatgpt_reverse_packs(wc_entries, "敗者復活戦・落選8組ブラインド再評価", "CGWCA", "CGWCB")
    _write_text_lf(out_root / "PUBLIC_BLIND" / "chatgpt_wildcard_pack_A.md", wc_packs["pack_a_md"])
    _write_text_lf(out_root / "PUBLIC_BLIND" / "chatgpt_wildcard_pack_B.md", wc_packs["pack_b_md"])
    _write_json_lf(out_root / "PRIVATE_KEY" / "chatgpt_wildcard_maps.json", {"map_a": wc_packs["map_a"], "map_b": wc_packs["map_b"]})
    _write_json_lf(out_root / "PRIVATE_KEY" / "direct8_lock.json", {"direct_8": direct_8, "eliminated_8": elim_8, "blocks": block_results})
    sm.set_production_stage("DIRECT8_LOCKED")
    return {"mode": "select-direct8", "state": "DIRECT8_LOCKED", "direct_8": len(direct_8), "eliminated_8": len(elim_8)}


def prod_07_eval_wildcard_ai(
    out_root: pathlib.Path,
    model: str,
    max_output_tokens: int,
    max_budget_total: int,
    dry_run: bool,
    thinking_budget: int | None = DEFAULT_THINKING_BUDGET,
    reserve_reallocation_addendum: bool = False,
) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    elim_8 = json.loads((out_root / "PRIVATE_KEY" / "direct8_lock.json").read_text(encoding="utf-8"))["eliminated_8"]
    sc_a = {s["duo_id"]: s for s in json.loads((out_root / "PRIVATE_SOURCE" / "scripts_A.json").read_text(encoding="utf-8"))["scripts"]}
    reserve_caps = _resolve_reserve_caps(out_root, reserve_reallocation_addendum)
    ledger = ApiBudgetLedgerV2(
        out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl",
        hard_stop=max_budget_total,
        reserve_caps=reserve_caps,
    )
    log_path = out_root / "PRIVATE_EVAL" / "gemini_wildcard_reeval.jsonl"
    done = {r["slot_id"]: r for r in _read_jsonl(log_path)}

    orders = [("WC_GEMINI_A", list(elim_8)), ("WC_GEMINI_B", list(reversed(elim_8)))]
    rem_base = MANDATORY_REMAINING_AFTER_STAGE["eval_wildcard_gemini"]
    pending = [o for o in orders if o[0] not in done]
    pending_ids = [o[0] for o in pending]
    for idx, (sid, duo_list) in enumerate(pending):
        rem_after = rem_base + ledger.count_unreserved_mandatory(pending_ids[idx + 1 :])
        prompt = _build_wildcard_eval_prompt(sid, duo_list, sc_a)

        def _inv() -> dict[str, Any]:
            if dry_run:
                ranked = sorted(duo_list, key=lambda d: -int(hashlib.sha256(sc_a[d]["script_text"].encode()).hexdigest()[:8], 16))
                parsed_mock = {"evaluations": [{"blind_id": d, "rank": i} for i, d in enumerate(ranked, 1)]}
                return {"parsed": parse_and_validate_chatgpt_rankings(parsed_mock, duo_list)}
            raw_res = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3, thinking_budget=thinking_budget)
            try:
                raw_res["parsed"] = parse_and_validate_chatgpt_rankings(raw_res["parsed"], duo_list)
            except ChatGPTImportError as exc:
                raise V2TransientApiError(f"WILDCARD_EVAL_SCHEMA_INVALID:{exc}") from exc
            return raw_res

        res = _call_slot_with_ledger(ledger, "eval_wildcard_gemini", sid, rem_after, _inv)
        rec = {"slot_id": sid, "ranks": res["parsed"]["rank_by_blind_id"]}
        _append_jsonl_lf(log_path, rec)
        done[sid] = rec

    sm.set_production_stage("WILDCARD_AI_REASSESSED")
    return {"mode": "eval-wildcard-ai", "state": "WILDCARD_AI_REASSESSED", "slots": len(done), "budget_used": len(ledger.read_rows())}


def prod_08_prepare_wildcard_human(out_root: pathlib.Path, seed: int) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    reg = json.loads((out_root / "PRIVATE_KEY" / "duo_registry.json").read_text(encoding="utf-8"))
    elim_8 = json.loads((out_root / "PRIVATE_KEY" / "direct8_lock.json").read_text(encoding="utf-8"))["eliminated_8"]
    tb_order = json.loads((out_root / "PRIVATE_KEY" / "tiebreak_lock.json").read_text(encoding="utf-8"))["duo_order"]
    g_rows = {r["slot_id"]: r["ranks"] for r in _read_jsonl(out_root / "PRIVATE_EVAL" / "gemini_wildcard_reeval.jsonl")}
    wc_maps = json.loads((out_root / "PRIVATE_KEY" / "chatgpt_wildcard_maps.json").read_text(encoding="utf-8"))

    pa = parse_and_validate_chatgpt_rankings((out_root / "PUBLIC_BLIND" / "chatgpt_wildcard_eval_a.json").read_text(encoding="utf-8"), list(wc_maps["map_a"].keys()))
    pb = parse_and_validate_chatgpt_rankings((out_root / "PUBLIC_BLIND" / "chatgpt_wildcard_eval_b.json").read_text(encoding="utf-8"), list(wc_maps["map_b"].keys()))
    ca = {wc_maps["map_a"][k]: v for k, v in pa["rank_by_blind_id"].items()}
    cb = {wc_maps["map_b"][k]: v for k, v in pb["rank_by_blind_id"].items()}

    sc_a_doc = json.loads((out_root / "PRIVATE_SOURCE" / "scripts_A.json").read_text(encoding="utf-8"))
    sc_a = {s["duo_id"]: s for s in sc_a_doc["scripts"]}
    cdoi_mat = {tuple(k.split("__")): float(v) for k, v in sc_a_doc["cdoi_pairs"].items()}
    shortlist = select_wildcard_shortlist_2_plus_1(elim_8, g_rows["WC_GEMINI_A"], g_rows["WC_GEMINI_B"], ca, cb, cdoi_mat, [d["duo_id"] for d in reg["duos"]], tb_order, seed=seed)

    wc_entries = [{"blind_id": x["blind_id"], "script_text": sc_a[x["duo_id"]]["script_text"]} for x in shortlist["anonymous_shortlist_private_map"]]
    wc_html = build_human_reader_html("敗者復活戦（3組）ブラインド審査", "WILDCARD", wc_entries, "wildcard_ballot.json", first_read_no_deja_vu=True)
    ok, errs = validate_blind_zero_leak([wc_html], extra_secrets=[d["stage_name"] for d in reg["duos"]])
    if not ok:
        raise V2StateGuardError(f"WC_HTML_LEAK:{errs}")
    tpl = {
        "round_stage": "WILDCARD",
        "selected_winner_id": "WC_1",
        "ballots": [{"blind_id": e["blind_id"], "rank": i, "score_100": 0, "comment": "", "secondary_ratings": {"humor": 2, "duo_identity": 2, "deja_vu": "NOT_APPLICABLE", "naturalness": 2, "want_more": 2}} for i, e in enumerate(wc_entries, 1)],
    }
    _write_text_lf(out_root / "HUMAN_BLIND" / "wildcard_reader.html", wc_html)
    _write_json_lf(out_root / "HUMAN_BLIND" / "wildcard_ballot_template.json", tpl)
    _write_json_lf(out_root / "PRIVATE_KEY" / "wildcard_shortlist_lock.json", shortlist)
    sm.set_production_stage("WILDCARD_SHORTLIST3_LOCKED")
    return {"mode": "prepare-wildcard-human", "state": "WILDCARD_SHORTLIST3_LOCKED", "shortlist": 3}


def prod_09_lock_human_wildcard(out_root: pathlib.Path) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    ballot = json.loads((out_root / "HUMAN_BLIND" / "wildcard_ballot.json").read_text(encoding="utf-8"))
    shortlist = json.loads((out_root / "PRIVATE_KEY" / "wildcard_shortlist_lock.json").read_text(encoding="utf-8"))
    direct_8 = json.loads((out_root / "PRIVATE_KEY" / "direct8_lock.json").read_text(encoding="utf-8"))["direct_8"]
    win_bid = ballot.get("selected_winner_id") or next(b["blind_id"] for b in ballot["ballots"] if b["rank"] == 1)
    win_duo = next(x["duo_id"] for x in shortlist["anonymous_shortlist_private_map"] if x["blind_id"] == win_bid)
    finalists_9 = direct_8 + [win_duo]
    _write_json_lf(out_root / "HUMAN_BLIND" / "wildcard_ballot_lock.json", ballot)
    _write_json_lf(out_root / "PRIVATE_KEY" / "final9_lock.json", {"finalists_9": finalists_9, "wildcard_winner_duo_id": win_duo})
    sm.set_production_stage("FINAL9_LOCKED")
    return {"mode": "lock-human-wildcard", "state": "FINAL9_LOCKED", "finalists_9": 9}


def prod_10_generate_final_r1(
    out_root: pathlib.Path,
    model: str,
    seed: int,
    max_output_tokens: int,
    max_budget_total: int,
    dry_run: bool,
    thinking_budget: int | None = DEFAULT_THINKING_BUDGET,
    reserve_reallocation_addendum: bool = False,
) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    reg = json.loads((out_root / "PRIVATE_KEY" / "duo_registry.json").read_text(encoding="utf-8"))
    finalists_9 = json.loads((out_root / "PRIVATE_KEY" / "final9_lock.json").read_text(encoding="utf-8"))["finalists_9"]
    past_a = json.loads((out_root / "PRIVATE_SOURCE" / "scripts_A.json").read_text(encoding="utf-8"))["scripts"]
    scripts_b = _generate_scripts_for_round(
        out_root, "B", finalists_9, "gen_scripts_b", model, max_output_tokens, max_budget_total, dry_run,
        past_scripts=past_a, thinking_budget=thinking_budget, reserve_reallocation_addendum=reserve_reallocation_addendum,
    )

    rng = random.Random(seed + 404)
    shuffled = list(finalists_9)
    rng.shuffle(shuffled)
    f9_entries = [{"blind_id": f"F9_{i:02d}", "duo_id": d, "script_text": scripts_b[d]["script_text"]} for i, d in enumerate(shuffled, 1)]
    r1_html = build_human_reader_html("決勝ファーストラウンド（9組）ブラインド審査", "FINAL", f9_entries, "round1_ballot.json", include_post_reveal_survey=True)
    cg_packs = build_chatgpt_reverse_packs(f9_entries, "決勝9組ブラインド評価", "CGF9A", "CGF9B")
    ok, errs = validate_blind_zero_leak([r1_html, cg_packs["pack_a_md"], cg_packs["pack_b_md"]], extra_secrets=[d["stage_name"] for d in reg["duos"]] + finalists_9)
    if not ok:
        raise V2StateGuardError(f"FINAL9_BLIND_LEAK:{errs}")

    tpl = {
        "round_stage": "FINAL",
        "ballots": [{"blind_id": e["blind_id"], "rank": i, "score_100": 0, "comment": "", "secondary_ratings": {"humor": 2, "duo_identity": 2, "deja_vu": 0, "naturalness": 2, "want_more": 2}} for i, e in enumerate(f9_entries, 1)],
    }
    _write_text_lf(out_root / "HUMAN_BLIND" / "round1_reader.html", r1_html)
    _write_json_lf(out_root / "HUMAN_BLIND" / "round1_ballot_template.json", tpl)
    _write_text_lf(out_root / "PUBLIC_BLIND" / "chatgpt_final9_pack_A.md", cg_packs["pack_a_md"])
    _write_text_lf(out_root / "PUBLIC_BLIND" / "chatgpt_final9_pack_B.md", cg_packs["pack_b_md"])
    _write_json_lf(
        out_root / "PRIVATE_KEY" / "final9_blind_maps.json",
        {
            "human_map": {e["blind_id"]: e["duo_id"] for e in f9_entries},
            "chatgpt_map_a": cg_packs["map_a"],
            "chatgpt_map_b": cg_packs["map_b"],
            "center_fixed_duo_id": cg_packs["center_fixed_duo_id"],
        },
    )
    sm.set_production_stage("R1_SUBMISSION_LOCKED")
    return {"mode": "generate-final-r1", "state": "R1_SUBMISSION_LOCKED", "scripts": 9, "budget_used": len(_read_jsonl(out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl"))}


def prod_11_lock_human_r1(out_root: pathlib.Path) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    ballot = json.loads((out_root / "HUMAN_BLIND" / "round1_ballot.json").read_text(encoding="utf-8"))
    f9_maps = json.loads((out_root / "PRIVATE_KEY" / "final9_blind_maps.json").read_text(encoding="utf-8"))
    expected = set(f9_maps["human_map"].keys())
    got_ids = {b["blind_id"] for b in ballot["ballots"]}
    got_ranks = sorted(b["rank"] for b in ballot["ballots"])
    if got_ids != expected or got_ranks != list(range(1, 10)):
        raise V2StateGuardError("HUMAN_R1_BALLOT_INVALID")
    sha = _write_json_lf(out_root / "HUMAN_BLIND" / "human_r1_ballot_lock.json", ballot)
    sm.set_production_stage("HUMAN_R1_LOCKED")
    return {"mode": "lock-human-r1", "state": "HUMAN_R1_LOCKED", "lock_sha256": sha}


def prod_12_eval_final_r1_gemini(
    out_root: pathlib.Path,
    model: str,
    max_output_tokens: int,
    max_budget_total: int,
    dry_run: bool,
    thinking_budget: int | None = DEFAULT_THINKING_BUDGET,
    reserve_reallocation_addendum: bool = False,
) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    if not (out_root / "HUMAN_BLIND" / "human_r1_ballot_lock.json").is_file():
        raise V2StateGuardError("HUMAN_R1_BALLOT_NOT_LOCKED")
    finalists_9 = json.loads((out_root / "PRIVATE_KEY" / "final9_lock.json").read_text(encoding="utf-8"))["finalists_9"]
    sc_b = {s["duo_id"]: s for s in json.loads((out_root / "PRIVATE_SOURCE" / "scripts_B.json").read_text(encoding="utf-8"))["scripts"]}
    reserve_caps = _resolve_reserve_caps(out_root, reserve_reallocation_addendum)
    ledger = ApiBudgetLedgerV2(
        out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl",
        hard_stop=max_budget_total,
        reserve_caps=reserve_caps,
    )
    pw_path = out_root / "PRIVATE_EVAL" / "gemini_final9_pairwise.jsonl"
    abs_path = out_root / "PRIVATE_EVAL" / "gemini_final9_abs100.jsonl"
    pw_done = {r["slot_id"]: r for r in _read_jsonl(pw_path)}
    abs_done = {r["slot_id"]: r for r in _read_jsonl(abs_path)}

    pw_slots = [(f"F9_{u}_{v}_{ord_}", u, v, ord_) for u, v in itertools.combinations(finalists_9, 2) for ord_ in ("AB", "BA")]
    pending_pw = [s for s in pw_slots if s[0] not in pw_done]
    pending_abs = [d for d in finalists_9 if f"ABS100_{d}" not in abs_done]
    rem_base = MANDATORY_REMAINING_AFTER_STAGE["eval_final_gemini"]
    all_pending_ids = [s[0] for s in pending_pw] + [f"ABS100_{d}" for d in pending_abs]
    done_now = 0

    for sid, u, v, ord_ in pending_pw:
        rem_after = rem_base + ledger.count_unreserved_mandatory(all_pending_ids[done_now + 1 :])
        done_now += 1
        sa, sb = (sc_b[u]["script_text"], sc_b[v]["script_text"]) if ord_ == "AB" else (sc_b[v]["script_text"], sc_b[u]["script_text"])
        prompt = _build_pairwise_eval_prompt(sid, sa, sb)

        def _inv() -> dict[str, Any]:
            if dry_run:
                return {"parsed": {"preference": _mock_pair_pref(sa, sb)}}
            raw_res = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3, thinking_budget=thinking_budget)
            raw_res["parsed"] = _normalize_pairwise_result(raw_res["parsed"])
            return raw_res

        res = _call_slot_with_ledger(ledger, "eval_final_gemini", sid, rem_after, _inv)
        rec = {"slot_id": sid, "pair_key": f"{u}__{v}", "u": u, "v": v, "order": ord_, "preference": res["parsed"]["preference"]}
        _append_jsonl_lf(pw_path, rec)
        pw_done[sid] = rec

    for did in pending_abs:
        sid = f"ABS100_{did}"
        rem_after = rem_base + ledger.count_unreserved_mandatory(all_pending_ids[done_now + 1 :])
        done_now += 1
        txt = sc_b[did]["script_text"]
        prompt = _build_abs100_eval_prompt(sid, txt)

        def _inv_a() -> dict[str, Any]:
            if dry_run:
                sc = 80 + (int(hashlib.sha256(txt.encode()).hexdigest()[:4], 16) % 18)
                return {"parsed": {"score_100": sc, "comment": "構成とテンポが優れている。"}}
            raw_res = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3, thinking_budget=thinking_budget)
            raw_res["parsed"] = _normalize_abs100_result(raw_res["parsed"])
            return raw_res

        res = _call_slot_with_ledger(ledger, "eval_abs100_final", sid, rem_after, _inv_a)
        rec = {"slot_id": sid, "duo_id": did, "result": res["parsed"]}
        _append_jsonl_lf(abs_path, rec)
        abs_done[sid] = rec

    sm.lock_scored_scripts({sc_b[d]["script_id"]: hashlib.sha256(sc_b[d]["script_text"].encode()).hexdigest() for d in sc_b})
    sm.set_production_stage("R1_AI_COMPLETED")
    return {"mode": "eval-final-r1-gemini", "state": "R1_AI_COMPLETED", "pairwise": len(pw_done), "abs100": len(abs_done), "budget_used": len(ledger.read_rows())}


def prod_13_select_grand_final(out_root: pathlib.Path) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    finalists_9 = json.loads((out_root / "PRIVATE_KEY" / "final9_lock.json").read_text(encoding="utf-8"))["finalists_9"]
    f9_maps = json.loads((out_root / "PRIVATE_KEY" / "final9_blind_maps.json").read_text(encoding="utf-8"))
    tb_order = json.loads((out_root / "PRIVATE_KEY" / "tiebreak_lock.json").read_text(encoding="utf-8"))["duo_order"]
    wc_short = json.loads((out_root / "PRIVATE_KEY" / "wildcard_shortlist_lock.json").read_text(encoding="utf-8"))

    agg_g = aggregate_pairwise_round_robin(finalists_9, _read_jsonl(out_root / "PRIVATE_EVAL" / "gemini_final9_pairwise.jsonl"))
    pa = parse_and_validate_chatgpt_rankings((out_root / "PUBLIC_BLIND" / "chatgpt_final9_eval_a.json").read_text(encoding="utf-8"), list(f9_maps["chatgpt_map_a"].keys()))
    pb = parse_and_validate_chatgpt_rankings((out_root / "PUBLIC_BLIND" / "chatgpt_final9_eval_b.json").read_text(encoding="utf-8"), list(f9_maps["chatgpt_map_b"].keys()))
    ra = {f9_maps["chatgpt_map_a"][k]: v for k, v in pa["rank_by_blind_id"].items()}
    rb = {f9_maps["chatgpt_map_b"][k]: v for k, v in pb["rank_by_blind_id"].items()}
    rc = compute_fractional_ranks({d: -(ra[d] + rb[d]) / 2.0 for d in finalists_9})

    h_ballot = json.loads((out_root / "HUMAN_BLIND" / "human_r1_ballot_lock.json").read_text(encoding="utf-8"))
    rh = {f9_maps["human_map"][b["blind_id"]]: float(b["rank"]) for b in h_ballot["ballots"]}

    final9_res = compute_final_9_with_shadows(
        finalists_9, agg_g["ranks"], rc, rh, agg_g["head_to_head"], tb_order,
        pure_ai_top3_shadow_ids=wc_short["pure_ai_top3_shadow_ids"],
    )
    _write_json_lf(out_root / "PRIVATE_KEY" / "final9_results_lock.json", final9_res)
    sm.set_production_stage("GRAND_FINAL3_LOCKED")
    return {"mode": "select-grand-final", "state": "GRAND_FINAL3_LOCKED", "grand_final_3": 3, "official_points_sum": final9_res["official"]["official_points_sum"]}


def prod_14_generate_grand_final(
    out_root: pathlib.Path,
    model: str,
    seed: int,
    max_output_tokens: int,
    max_budget_total: int,
    dry_run: bool,
    thinking_budget: int | None = DEFAULT_THINKING_BUDGET,
    reserve_reallocation_addendum: bool = False,
) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    reg = json.loads((out_root / "PRIVATE_KEY" / "duo_registry.json").read_text(encoding="utf-8"))
    gf3 = json.loads((out_root / "PRIVATE_KEY" / "final9_results_lock.json").read_text(encoding="utf-8"))["grand_final_3"]
    past = json.loads((out_root / "PRIVATE_SOURCE" / "scripts_A.json").read_text(encoding="utf-8"))["scripts"] + json.loads((out_root / "PRIVATE_SOURCE" / "scripts_B.json").read_text(encoding="utf-8"))["scripts"]
    scripts_c = _generate_scripts_for_round(
        out_root, "C", gf3, "gen_scripts_c", model, max_output_tokens, max_budget_total, dry_run,
        past_scripts=past, thinking_budget=thinking_budget, reserve_reallocation_addendum=reserve_reallocation_addendum,
    )

    rng = random.Random(seed + 606)
    shuffled = list(gf3)
    rng.shuffle(shuffled)
    gf_entries = [{"blind_id": f"GF_{i}", "duo_id": d, "script_text": scripts_c[d]["script_text"]} for i, d in enumerate(shuffled, 1)]
    gf_html = build_human_reader_html("最終決戦（3組）ブラインド審査", "GRAND_FINAL", gf_entries, "grand_final_ballot.json")
    cg_packs = build_chatgpt_reverse_packs(gf_entries, "最終決戦3組ブラインド評価", "CGGFA", "CGGFB")
    ok, errs = validate_blind_zero_leak([gf_html, cg_packs["pack_a_md"], cg_packs["pack_b_md"]], extra_secrets=[d["stage_name"] for d in reg["duos"]] + gf3)
    if not ok:
        raise V2StateGuardError(f"GF_BLIND_LEAK:{errs}")

    tpl = {
        "round_stage": "GRAND_FINAL",
        "ballots": [{"blind_id": e["blind_id"], "rank": i, "score_100": 0, "comment": "", "secondary_ratings": {"humor": 2, "duo_identity": 2, "deja_vu": 0, "naturalness": 2, "want_more": 2}} for i, e in enumerate(gf_entries, 1)],
    }
    _write_text_lf(out_root / "HUMAN_BLIND" / "grand_final_reader.html", gf_html)
    _write_json_lf(out_root / "HUMAN_BLIND" / "grand_final_ballot_template.json", tpl)
    _write_text_lf(out_root / "PUBLIC_BLIND" / "chatgpt_grand_final_pack_A.md", cg_packs["pack_a_md"])
    _write_text_lf(out_root / "PUBLIC_BLIND" / "chatgpt_grand_final_pack_B.md", cg_packs["pack_b_md"])
    _write_json_lf(
        out_root / "PRIVATE_KEY" / "grand_final_blind_maps.json",
        {"human_map": {e["blind_id"]: e["duo_id"] for e in gf_entries}, "chatgpt_map_a": cg_packs["map_a"], "chatgpt_map_b": cg_packs["map_b"]},
    )
    sm.set_production_stage("GRAND_FINAL_SUBMISSION_LOCKED")
    return {"mode": "generate-grand-final", "state": "GRAND_FINAL_SUBMISSION_LOCKED", "scripts": 3, "budget_used": len(_read_jsonl(out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl"))}


def prod_15_lock_human_grand_final(out_root: pathlib.Path) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    ballot = json.loads((out_root / "HUMAN_BLIND" / "grand_final_ballot.json").read_text(encoding="utf-8"))
    gf_maps = json.loads((out_root / "PRIVATE_KEY" / "grand_final_blind_maps.json").read_text(encoding="utf-8"))
    if {b["blind_id"] for b in ballot["ballots"]} != set(gf_maps["human_map"].keys()) or sorted(b["rank"] for b in ballot["ballots"]) != [1, 2, 3]:
        raise V2StateGuardError("HUMAN_GRAND_FINAL_BALLOT_INVALID")
    sha = _write_json_lf(out_root / "HUMAN_BLIND" / "human_grand_final_ballot_lock.json", ballot)
    sm.set_production_stage("HUMAN_GRAND_FINAL_LOCKED")
    return {"mode": "lock-human-grand-final", "state": "HUMAN_GRAND_FINAL_LOCKED", "lock_sha256": sha}


def prod_16_eval_grand_final_gemini(
    out_root: pathlib.Path,
    model: str,
    max_output_tokens: int,
    max_budget_total: int,
    dry_run: bool,
    thinking_budget: int | None = DEFAULT_THINKING_BUDGET,
    reserve_reallocation_addendum: bool = False,
) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    if not (out_root / "HUMAN_BLIND" / "human_grand_final_ballot_lock.json").is_file():
        raise V2StateGuardError("HUMAN_GRAND_FINAL_NOT_LOCKED")
    gf3 = json.loads((out_root / "PRIVATE_KEY" / "final9_results_lock.json").read_text(encoding="utf-8"))["grand_final_3"]
    sc_c = {s["duo_id"]: s for s in json.loads((out_root / "PRIVATE_SOURCE" / "scripts_C.json").read_text(encoding="utf-8"))["scripts"]}
    reserve_caps = _resolve_reserve_caps(out_root, reserve_reallocation_addendum)
    ledger = ApiBudgetLedgerV2(
        out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl",
        hard_stop=max_budget_total,
        reserve_caps=reserve_caps,
    )
    log_path = out_root / "PRIVATE_EVAL" / "gemini_grand_final_6perm.jsonl"
    done = {r["slot_id"]: r for r in _read_jsonl(log_path)}

    perms = [(f"GF_PERM_{i}", list(p)) for i, p in enumerate(itertools.permutations(gf3), 1)]
    pending = [x for x in perms if x[0] not in done]
    pending_ids = [x[0] for x in pending]
    for idx, (sid, perm) in enumerate(pending):
        rem_after = ledger.count_unreserved_mandatory(pending_ids[idx + 1 :])
        prompt = _build_grand_final_eval_prompt(sid, perm, sc_c)

        def _inv() -> dict[str, Any]:
            if dry_run:
                ranked = sorted(perm, key=lambda d: -int(hashlib.sha256(sc_c[d]["script_text"].encode()).hexdigest()[:8], 16))
                return {"parsed": {"ranking": ranked}}
            raw_res = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3, thinking_budget=thinking_budget)
            try:
                validated = parse_and_validate_chatgpt_rankings(raw_res["parsed"], perm)
            except ChatGPTImportError as exc:
                raise V2TransientApiError(f"GRAND_FINAL_EVAL_SCHEMA_INVALID:{exc}") from exc
            rk_sorted = [e["blind_id"] for e in sorted(validated["evaluations"], key=lambda x: x["rank"])]
            raw_res["parsed"] = {"ranking": rk_sorted, "evaluations": validated["evaluations"]}
            return raw_res

        res = _call_slot_with_ledger(ledger, "eval_grand_final_gemini", sid, rem_after, _inv)
        rk = res["parsed"]["ranking"]
        rec = {"slot_id": sid, "perm": perm, "ranking": rk}
        _append_jsonl_lf(log_path, rec)
        done[sid] = rec

    sm.set_production_stage("GRAND_FINAL_AI_COMPLETED")
    return {"mode": "eval-grand-final-gemini", "state": "GRAND_FINAL_AI_COMPLETED", "perms": len(done), "budget_used": len(ledger.read_rows())}


def prod_17_finalize(out_root: pathlib.Path, seed: int) -> dict[str, Any]:
    sm = V2StateMachine(out_root)
    reg = json.loads((out_root / "PRIVATE_KEY" / "duo_registry.json").read_text(encoding="utf-8"))
    duo_by_id = {d["duo_id"]: d for d in reg["duos"]}
    final9_res = json.loads((out_root / "PRIVATE_KEY" / "final9_results_lock.json").read_text(encoding="utf-8"))
    f9_maps = json.loads((out_root / "PRIVATE_KEY" / "final9_blind_maps.json").read_text(encoding="utf-8"))
    gf_maps = json.loads((out_root / "PRIVATE_KEY" / "grand_final_blind_maps.json").read_text(encoding="utf-8"))
    tb_order = json.loads((out_root / "PRIVATE_KEY" / "tiebreak_lock.json").read_text(encoding="utf-8"))["duo_order"]
    gf3 = final9_res["grand_final_3"]

    g_perms = [r["ranking"] for r in _read_jsonl(out_root / "PRIVATE_EVAL" / "gemini_grand_final_6perm.jsonl")]
    pa = parse_and_validate_chatgpt_rankings((out_root / "PUBLIC_BLIND" / "chatgpt_grand_final_eval_a.json").read_text(encoding="utf-8"), list(gf_maps["chatgpt_map_a"].keys()))
    pb = parse_and_validate_chatgpt_rankings((out_root / "PUBLIC_BLIND" / "chatgpt_grand_final_eval_b.json").read_text(encoding="utf-8"), list(gf_maps["chatgpt_map_b"].keys()))
    ra = {gf_maps["chatgpt_map_a"][k]: v for k, v in pa["rank_by_blind_id"].items()}
    rb = {gf_maps["chatgpt_map_b"][k]: v for k, v in pb["rank_by_blind_id"].items()}
    rc3 = compute_fractional_ranks({d: -(ra[d] + rb[d]) / 2.0 for d in gf3})
    h_gf = json.loads((out_root / "HUMAN_BLIND" / "human_grand_final_ballot_lock.json").read_text(encoding="utf-8"))
    rh3 = {gf_maps["human_map"][b["blind_id"]]: float(b["rank"]) for b in h_gf["ballots"]}

    champ_res = decide_grand_final_champion(gf3, g_perms, rc3, rh3, tb_order)
    budget_used = len(_read_jsonl(out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl"))

    _write_json_lf(
        out_root / "SEALED_RESULTS" / "official_results.json",
        {"final9": final9_res, "grand_final": champ_res, "champion_stage_name": duo_by_id[champ_res["champion_duo_id"]]["stage_name"]},
    )
    _write_json_lf(
        out_root / "SEALED_RESULTS" / "research_diagnostics.json",
        {"center_fixed_duo_id": f9_maps["center_fixed_duo_id"], "budget_used": budget_used, "budget_sim": simulate_budget_exhaustion_probability(trials=2000, seed=seed)},
    )
    _write_text_lf(out_root / "PUBLIC_RELEASE" / "scoreboard.html", _render_scoreboard_html(final9_res, champ_res, duo_by_id))
    _write_text_lf(
        out_root / "PUBLIC_RELEASE" / "tournament_report.md",
        f"# 仮想漫才グランプリ V2 公式大会レポート\n\n- 優勝: **{duo_by_id[champ_res['champion_duo_id']]['stage_name']}** (`{champ_res['decided_by']}`)\n- 総 API 消費: `{budget_used}` / `{HARD_STOP_TOTAL}`\n",
    )
    all_scripts = (
        json.loads((out_root / "PRIVATE_SOURCE" / "scripts_A.json").read_text(encoding="utf-8"))["scripts"]
        + json.loads((out_root / "PRIVATE_SOURCE" / "scripts_B.json").read_text(encoding="utf-8"))["scripts"]
        + json.loads((out_root / "PRIVATE_SOURCE" / "scripts_C.json").read_text(encoding="utf-8"))["scripts"]
    )
    _write_text_lf(
        out_root / "PUBLIC_RELEASE" / "original_scripts.md",
        "# 仮想漫才グランプリ V2 全台本集\n\n" + "\n\n".join(f"## {s['script_id']} ({duo_by_id[s['duo_id']]['stage_name']})\n\n{s['script_text']}" for s in all_scripts) + "\n",
    )

    sealed = seal_closure_manifest(
        out_root,
        [
            "SEALED_RESULTS/official_results.json",
            "SEALED_RESULTS/research_diagnostics.json",
            "PUBLIC_RELEASE/scoreboard.html",
            "PUBLIC_RELEASE/tournament_report.md",
            "PUBLIC_RELEASE/original_scripts.md",
            "HUMAN_BLIND/human_r1_ballot_lock.json",
            "HUMAN_BLIND/human_grand_final_ballot_lock.json",
        ],
    )
    sm.set_production_stage("SEALED")
    return {
        "mode": "finalize",
        "state": "SEALED",
        "budget_used": budget_used,
        "closure_manifest_sha256": sealed["manifest_sha256"],
    }


# ---------------------------------------------------------------------------
# Preserved 30-State E2E Mock Runner (used by existing Gate E tests)
# ---------------------------------------------------------------------------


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

    _write_json_lf(out_root / "PRIVATE_KEY" / "gate_c_lock.json", {"status": "RESOLVED", "target": "SLOT_7_R1"})
    sm.transition("GATE_C_RESOLVED", [out_root / "PRIVATE_KEY" / "gate_c_lock.json"])

    gate_d = run_gate_d_calibration()
    if not gate_d["gate_d_passed"]:
        raise V2StateGuardError("GATE_D_FAILED")
    _write_json_lf(out_root / "PRIVATE_KEY" / "gate_d_lock.json", gate_d)
    sm.transition("GATE_D_CALIBRATED", [out_root / "PRIVATE_KEY" / "gate_d_lock.json"])

    for i in range(1, 17):
        _spend_mandatory("qualify", f"QUAL_{i:02d}")

    reg = build_duo_registry(seed=seed)
    _write_json_lf(out_root / "PRIVATE_KEY" / "duo_registry.json", reg)
    sm.transition("REGISTRY_BUILT", [out_root / "PRIVATE_KEY" / "duo_registry.json"])

    blocks_doc = allocate_semifinal_blocks(reg, seed=seed)
    _write_json_lf(out_root / "PRIVATE_KEY" / "blocks_allocation.json", blocks_doc)
    sm.transition("BLOCKS_ALLOCATED", [out_root / "PRIVATE_KEY" / "blocks_allocation.json"])

    topics_doc = allocate_exclusive_48_topics(reg, seed=seed)
    _write_json_lf(out_root / "PRIVATE_KEY" / "topics_48.json", topics_doc)
    sm.transition("TOPICS_ASSIGNED", [out_root / "PRIVATE_KEY" / "topics_48.json"])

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
    for p_idx, _ in enumerate(itertools.permutations(gf3), 1):
        _spend_mandatory("eval_grand_final_gemini", f"GF_PERM_{p_idx}")
        g_perms.append(list(gf3))
    rank_c3 = {d: float(i) for i, d in enumerate(gf3, 1)}
    champ_res = decide_grand_final_champion(gf3, g_perms, rank_c3, rank_h3, tb_order)
    sm.transition("GRAND_FINAL_AI_EVAL_DONE")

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


ALL_MODES = (
    "init-preflight",
    "qualify",
    "generate-blueprints",
    "generate-semi",
    "eval-semi-gemini",
    "select-direct8",
    "eval-wildcard-ai",
    "prepare-wildcard-human",
    "lock-human-wildcard",
    "generate-final-r1",
    "lock-human-r1",
    "eval-final-r1-gemini",
    "select-grand-final",
    "generate-grand-final",
    "lock-human-grand-final",
    "eval-grand-final-gemini",
    "finalize",
    "gate-d",
    "e2e-mock",
    "budget-sim",
)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="JC03 Virtual M-1 GP V2 Production & Verification CLI")
    p.add_argument("--mode", required=True, choices=ALL_MODES)
    p.add_argument("--out-root", type=pathlib.Path, default=None)
    p.add_argument("--v1-run-root", type=pathlib.Path, default=None)
    p.add_argument("--chatgpt-semi-dir", type=pathlib.Path, default=None)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p.add_argument("--max-output-tokens", type=int, default=DEFAULT_MAX_OUTPUT_TOKENS)
    p.add_argument("--thinking-budget", type=int, default=DEFAULT_THINKING_BUDGET)
    p.add_argument("--max-budget-total", type=int, default=HARD_STOP_TOTAL)
    p.add_argument("--reserve-reallocation-addendum", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    tb_arg = args.thinking_budget if args.thinking_budget > 0 else None
    rr_arg = bool(args.reserve_reallocation_addendum)

    if args.mode == "gate-d":
        res = run_gate_d_calibration()
    elif args.mode == "budget-sim":
        res = simulate_budget_exhaustion_probability(trials=10000, seed=args.seed)
    else:
        if args.out_root is None:
            raise V2StateGuardError("MISSING_OUT_ROOT")
        m = args.mode
        if m == "e2e-mock":
            res = run_end_to_end_mock_v2(args.out_root, seed=args.seed)
        elif m == "init-preflight":
            res = prod_01_init_preflight(args.out_root, seed=args.seed, v1_run_root=args.v1_run_root)
        elif m == "qualify":
            res = prod_02_qualify(args.out_root, args.model, args.max_output_tokens, args.max_budget_total, args.dry_run, thinking_budget=tb_arg, reserve_reallocation_addendum=rr_arg)
        elif m == "generate-blueprints":
            res = prod_03_generate_blueprints(args.out_root, args.model, args.max_output_tokens, args.max_budget_total, args.dry_run, thinking_budget=tb_arg, reserve_reallocation_addendum=rr_arg)
        elif m == "generate-semi":
            res = prod_04_generate_semi(args.out_root, args.model, args.seed, args.max_output_tokens, args.max_budget_total, args.dry_run, thinking_budget=tb_arg, reserve_reallocation_addendum=rr_arg)
        elif m == "eval-semi-gemini":
            res = prod_05_eval_semi_gemini(args.out_root, args.model, args.max_output_tokens, args.max_budget_total, args.dry_run, thinking_budget=tb_arg, reserve_reallocation_addendum=rr_arg)
        elif m == "select-direct8":
            res = prod_06_select_direct8(args.out_root, args.chatgpt_semi_dir)
        elif m == "eval-wildcard-ai":
            res = prod_07_eval_wildcard_ai(args.out_root, args.model, args.max_output_tokens, args.max_budget_total, args.dry_run, thinking_budget=tb_arg, reserve_reallocation_addendum=rr_arg)
        elif m == "prepare-wildcard-human":
            res = prod_08_prepare_wildcard_human(args.out_root, seed=args.seed)
        elif m == "lock-human-wildcard":
            res = prod_09_lock_human_wildcard(args.out_root)
        elif m == "generate-final-r1":
            res = prod_10_generate_final_r1(args.out_root, args.model, args.seed, args.max_output_tokens, args.max_budget_total, args.dry_run, thinking_budget=tb_arg, reserve_reallocation_addendum=rr_arg)
        elif m == "lock-human-r1":
            res = prod_11_lock_human_r1(args.out_root)
        elif m == "eval-final-r1-gemini":
            res = prod_12_eval_final_r1_gemini(args.out_root, args.model, args.max_output_tokens, args.max_budget_total, args.dry_run, thinking_budget=tb_arg, reserve_reallocation_addendum=rr_arg)
        elif m == "select-grand-final":
            res = prod_13_select_grand_final(args.out_root)
        elif m == "generate-grand-final":
            res = prod_14_generate_grand_final(args.out_root, args.model, args.seed, args.max_output_tokens, args.max_budget_total, args.dry_run, thinking_budget=tb_arg, reserve_reallocation_addendum=rr_arg)
        elif m == "lock-human-grand-final":
            res = prod_15_lock_human_grand_final(args.out_root)
        elif m == "eval-grand-final-gemini":
            res = prod_16_eval_grand_final_gemini(args.out_root, args.model, args.max_output_tokens, args.max_budget_total, args.dry_run, thinking_budget=tb_arg, reserve_reallocation_addendum=rr_arg)
        else:
            res = prod_17_finalize(args.out_root, seed=args.seed)

    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
