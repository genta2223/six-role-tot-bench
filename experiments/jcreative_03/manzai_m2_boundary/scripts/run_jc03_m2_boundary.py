#!/usr/bin/env python3
"""JCREATIVE_03 Layer 2/3 Manzai M2 Explicitness-Function Boundary Pipeline.

Experiment ID: JC03_M2_EXPLICITNESS_FUNCTION_BOUNDARY_V1
Audit Spec   : INDEPENDENT-JC03-LAYER23-MANZAI-M2-DESIGN-AUDIT-V1

Subcommands (--mode):
  gen-blueprints : Generate 40 prototypes (4 engines x 2 functions x 5 [4 primary + 1 reserve]).
  gen-stimuli    : Independently generate M0/M1 pairs, run strict validate_m2_pair with
                   bounded repair & reserve fallback, freeze 3-zone blind packs + ChatGPT AB/BA MD.
  qualify        : Run 12-prototype / 16-slot independent qualification suite.
  eval           : Run 32-prototype x AB/BA = 64 independent blind Gemini slots (zero key access).
  analyze        : All-at-once unblinding (64-slot guard), exact sign-flip (math.comb),
                   bootstrap 95% CIs, R/F interaction, engine/6-state/LOPO/ChatGPT/Level 0-3 report.
"""

from __future__ import annotations

import argparse
import collections
import errno
import hashlib
import json
import math
import os
import pathlib
import random
import re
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

EXPERIMENT_ID = "JC03_M2_EXPLICITNESS_FUNCTION_BOUNDARY_V1"
DEFAULT_MODEL = "gemini-4-helium"
DEFAULT_SEED = 20270101
DEFAULT_MAX_BP_RETRIES = 12
MAX_BP_REGENS_PER_PROTOTYPE = 3
DEFAULT_MAX_REPAIR_BUDGET = 16
DEFAULT_MAX_TECH_RETRIES = 10
HARD_MAX_TECH_RETRIES = 10
DEFAULT_BOOTSTRAP_REPS = 100000
DEFAULT_GEN_MAX_OUTPUT_TOKENS = 16384
DEFAULT_EVAL_MAX_OUTPUT_TOKENS = 8192

ENGINES = ("E1", "E2", "E3", "E4")
ENGINE_LABELS = {
    "E1": "対立・応酬",
    "E2": "共鳴・持続",
    "E3": "間・不条理",
    "E4": "システム・憑依",
}
EXPLANATION_FUNCTIONS = ("R", "F")
EXPLANATION_FUNCTION_LABELS = {
    "R": "重複説明",
    "F": "機能的説明",
}

MIN_TURNS = 18
MAX_TURNS = 26
MIN_TOTAL_CHARS = 500
MAX_TOTAL_CHARS = 800
MAX_TOTAL_CHAR_SYM_DIFF = 0.05
MAX_SPOKEN_CHAR_SYM_DIFF = 0.05
MAX_EDITABLE_CHAR_SYM_DIFF = 0.35

VALID_PREFERENCES = ("A", "B", "TIE", "UNABLE_TO_JUDGE")
EVAL_SCORE_KEYS = (
    "comprehension_A",
    "comprehension_B",
    "naturalness_A",
    "naturalness_B",
    "peak_strength_A",
    "peak_strength_B",
)

STAGE_DIR_RE = re.compile(r"（[^）]*）|\([^)]*\)|【[^】]*】")
ELLIPSIS_RE = re.compile(r"…|\.\.\.")

FORBIDDEN_DIALOGUE_WORDS = (
    "M0_EXPLICIT",
    "M1_IMPLICIT",
    "M0",
    "M1",
    "説明抑制",
    "重複説明",
    "機能的説明",
    "ボケ",
    "ツッコミ",
    "伏線",
    "回収",
)

PUBLIC_BLIND_FORBIDDEN_TOKENS = (
    "M0_EXPLICIT",
    "M1_IMPLICIT",
    "M0",
    "M1",
    "説明抑制",
    "重複説明",
    "機能的説明",
    "explanation_function",
    "assignment_key",
    "PRIVATE_KEY",
    "PRIVATE_SOURCE",
    "prototype_id",
    "JC03_M2_",
    "premise_family_id",
    "engine_primary",
    "is_reserve",
    "研究仮説",
)

PUBLIC_BLIND_ALLOWED_PAIR_KEYS = frozenset({"pair_id", "script_A", "script_B"})
PAIR_ID_RE = re.compile(r"^M2P_[0-9]{2}$")

DEFAULT_PILOT_THEMES = frozenset(
    {
        "pilot_convenience_store_receipt",
        "pilot_dentist_waiting_room",
        "pilot_train_transfer_announcement",
        "pilot_karaoke_remote_control",
        "pilot_elevator_button_etiquette",
        "pilot_hair_salon_smalltalk",
        "pilot_ramen_ticket_machine",
        "pilot_gym_membership_cancel",
        "pilot_delivery_redelivery_slip",
        "pilot_supermarket_self_checkout",
        "pilot_cafe_size_names",
        "pilot_smartphone_plan_shop",
        "pilot_library_silent_cough",
        "pilot_taxi_navigation_route",
        "pilot_hotel_breakfast_buffet",
        "pilot_movie_theater_popcorn",
    }
)


class ManzaiM2GuardError(RuntimeError):
    """Raised on constraint, blind-leak, budget, or unblinding guard violations."""


class ManzaiM2TransientApiError(RuntimeError):
    """Raised on transient/empty/malformed API responses eligible for bounded tech retries."""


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
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def prepare_three_zones(out_root: pathlib.Path) -> dict[str, pathlib.Path]:
    """Create and return the 3 physically isolated output zones."""
    zones = {
        "PRIVATE_SOURCE": out_root / "PRIVATE_SOURCE",
        "PRIVATE_KEY": out_root / "PRIVATE_KEY",
        "PUBLIC_BLIND": out_root / "PUBLIC_BLIND",
    }
    for zp in zones.values():
        zp.mkdir(parents=True, exist_ok=True)
    return zones


def _lock_fd_nonblocking(fd: int, path: pathlib.Path) -> None:
    if fcntl is not None:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                raise ManzaiM2GuardError(f"BUDGET_LOCK_BUSY:{path}") from exc
            raise ManzaiM2GuardError(f"BUDGET_LOCK_ERROR:{exc}") from exc
    if msvcrt is not None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, getattr(errno, "EDEADLK", -1)):
                raise ManzaiM2GuardError(f"BUDGET_LOCK_BUSY:{path}") from exc
            raise ManzaiM2GuardError(f"BUDGET_LOCK_ERROR:{exc}") from exc
    raise ManzaiM2GuardError("BUDGET_LOCK_UNSUPPORTED")


def _unlock_fd(fd: int) -> None:
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_UN)
        elif msvcrt is not None:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    except Exception:
        pass


def reserve_budget_slot(
    budget_path: pathlib.Path,
    mode: str,
    slot_id: str,
    model_requested: str,
    base_cap: int,
    budget_pool: str = "base",
    pool_cap: int | None = None,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    is_repair_or_overlap_retry: bool = False,
) -> dict[str, Any]:
    """Atomically reserve an API slot under an OS file lock with duplicate & cap enforcement."""
    if max_tech_retries < 0 or max_tech_retries > HARD_MAX_TECH_RETRIES:
        raise ManzaiM2GuardError(f"INVALID_MAX_TECH_RETRIES:{max_tech_retries}")
    if budget_pool not in ("base", "repair_reserve", "tech_retry"):
        raise ManzaiM2GuardError(f"INVALID_BUDGET_POOL:{budget_pool}")

    budget_path.parent.mkdir(parents=True, exist_ok=True)
    open_flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
    fd = os.open(str(budget_path), open_flags, 0o600)
    try:
        _lock_fd_nonblocking(fd, budget_path)
        os.lseek(fd, 0, os.SEEK_SET)
        chunks: list[bytes] = []
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
        raw = b"".join(chunks).decode("utf-8")
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        mode_rows = [r for r in rows if r.get("mode") == mode]

        if budget_pool == "base":
            if any(r.get("slot_id") == slot_id and r.get("budget_pool") == "base" for r in mode_rows):
                raise ManzaiM2GuardError(f"DUPLICATE_BASE_SLOT:{mode}:{slot_id}")
            base_used = sum(1 for r in mode_rows if r.get("budget_pool") == "base")
            if base_used >= base_cap:
                raise ManzaiM2GuardError(f"BASE_BUDGET_EXHAUSTED:{mode}:{base_used}/{base_cap}")
        elif budget_pool == "repair_reserve":
            cap = DEFAULT_MAX_REPAIR_BUDGET if pool_cap is None else pool_cap
            rr_used = sum(1 for r in mode_rows if r.get("budget_pool") == "repair_reserve")
            if rr_used >= cap:
                raise ManzaiM2GuardError(f"REPAIR_RESERVE_BUDGET_EXHAUSTED:{mode}:{rr_used}/{cap}")
        else:
            tr_used = sum(1 for r in mode_rows if r.get("budget_pool") == "tech_retry")
            if tr_used >= max_tech_retries:
                raise ManzaiM2GuardError(f"TECH_RETRY_BUDGET_EXHAUSTED:{mode}:{tr_used}/{max_tech_retries}")

        rec = {
            "seq": len(rows) + 1,
            "experiment_id": EXPERIMENT_ID,
            "mode": mode,
            "slot_id": slot_id,
            "model_requested": model_requested,
            "budget_pool": budget_pool,
            "is_repair_or_overlap_retry": bool(is_repair_or_overlap_retry),
        }
        os.lseek(fd, 0, os.SEEK_END)
        os.write(fd, (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8"))
        os.fsync(fd)
        return rec
    finally:
        _unlock_fd(fd)
        os.close(fd)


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


def _live_gemini_json_call(
    model: str,
    prompt_text: str,
    max_output_tokens: int,
    temperature: float = 0.4,
) -> dict[str, Any]:
    """Execute one completely independent Gemini API call returning parsed JSON."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ManzaiM2GuardError("PRECHECK_FAILED: GEMINI_API_KEY is missing")
    from google import genai  # type: ignore
    from google.genai import types  # type: ignore

    retry_opts = types.HttpRetryOptions(attempts=1)
    http_opts = types.HttpOptions(retry_options=retry_opts)
    client = genai.Client(api_key=api_key, http_options=http_opts)
    cfg = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        response_mime_type="application/json",
    )
    resp = client.models.generate_content(model=model, contents=prompt_text, config=cfg)
    raw_text = str(getattr(resp, "text", None) or "")
    cands = getattr(resp, "candidates", None) or []
    fr = str(getattr(cands[0], "finish_reason", "UNKNOWN")) if cands else "UNKNOWN"
    usage = getattr(resp, "usage_metadata", None)
    usage_meta = {
        "prompt_token_count": int(getattr(usage, "prompt_token_count", 0) or 0),
        "candidates_token_count": int(getattr(usage, "candidates_token_count", 0) or 0),
        "thoughts_token_count": int(getattr(usage, "thoughts_token_count", 0) or 0),
    }
    cleaned = _strip_json_fences(raw_text)
    if not cleaned:
        raise ManzaiM2TransientApiError(f"EMPTY_RESPONSE: finish_reason={fr}, usage={usage_meta}")
    try:
        parsed = json.loads(cleaned)
    except Exception as exc:
        raise ManzaiM2TransientApiError(
            f"JSON_PARSE_ERROR: finish_reason={fr}, usage={usage_meta}, err={exc}"
        ) from exc
    return {
        "model_requested": model,
        "model_version": str(getattr(resp, "model_version", model)),
        "finish_reason": fr,
        "usage_metadata": usage_meta,
        "parsed": parsed,
    }


def _call_with_bounded_tech_retries(
    budget_path: pathlib.Path,
    mode: str,
    slot_id: str,
    model: str,
    base_cap: int,
    call_fn: Any,
    budget_pool: str = "base",
    pool_cap: int | None = None,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    is_repair_or_overlap_retry: bool = False,
) -> tuple[dict[str, Any], int]:
    """Reserve budget atomically and run call_fn with bounded technical retries."""
    reserve_budget_slot(
        budget_path=budget_path,
        mode=mode,
        slot_id=slot_id,
        model_requested=model,
        base_cap=base_cap,
        budget_pool=budget_pool,
        pool_cap=pool_cap,
        max_tech_retries=max_tech_retries,
        is_repair_or_overlap_retry=is_repair_or_overlap_retry,
    )
    retries_used = 0
    while True:
        try:
            res = call_fn()
            return res, retries_used
        except ManzaiM2TransientApiError:
            retries_used += 1
            reserve_budget_slot(
                budget_path=budget_path,
                mode=mode,
                slot_id=f"{slot_id}__retry_{retries_used}",
                model_requested=model,
                base_cap=base_cap,
                budget_pool="tech_retry",
                max_tech_retries=max_tech_retries,
            )


# ---------------------------------------------------------------------------
# Text & Constraint Helpers (validate_m2_pair)
# ---------------------------------------------------------------------------


def extract_stage_directions(turns: list[dict[str, Any]]) -> list[str]:
    """Extract all stage-direction tokens in appearance order across turns."""
    tokens: list[str] = []
    for turn in turns:
        txt = str(turn.get("text") or "")
        tokens.extend(STAGE_DIR_RE.findall(txt))
    return tokens


def count_ellipses(turns: list[dict[str, Any]]) -> int:
    """Count occurrences of '…' and '...' across all turns."""
    total = 0
    for turn in turns:
        txt = str(turn.get("text") or "")
        total += len(ELLIPSIS_RE.findall(txt))
    return total


def total_char_len(turns: list[dict[str, Any]]) -> int:
    """Total character length across all turn texts (whitespace stripped per turn)."""
    return sum(len(str(t.get("text") or "").strip()) for t in turns)


def spoken_char_len(turns: list[dict[str, Any]]) -> int:
    """Spoken dialogue character length excluding stage directions and whitespace."""
    total = 0
    for t in turns:
        txt = str(t.get("text") or "")
        no_sd = STAGE_DIR_RE.sub("", txt)
        no_ws = re.sub(r"\s+", "", no_sd)
        total += len(no_ws)
    return total


def symmetric_relative_diff(a: int, b: int) -> float:
    """Compute symmetric relative difference |a - b| / ((a + b) / 2)."""
    denom = (a + b) / 2.0
    if denom <= 0.0:
        return 0.0
    return abs(a - b) / denom


def format_script_markdown(turns: list[dict[str, Any]]) -> str:
    """Format turn list as clean A/B dialogue lines."""
    return "\n".join(f"{t['speaker']}: {t['text']}" for t in turns)


def validate_blueprint(bp: dict[str, Any]) -> tuple[bool, list[str]]:
    """Validate a single M2 blueprint against structural & schema rules."""
    errors: list[str] = []
    pid = bp.get("prototype_id")
    if not isinstance(pid, str) or not re.fullmatch(r"^JC03_M2_[0-9]{3}$", pid):
        errors.append(f"INVALID_PROTOTYPE_ID:{pid!r}")
    pfid = bp.get("premise_family_id")
    if not isinstance(pfid, str) or not pfid.strip():
        errors.append("MISSING_PREMISE_FAMILY_ID")
    if bp.get("engine_primary") not in ENGINES:
        errors.append(f"INVALID_ENGINE:{bp.get('engine_primary')!r}")
    if bp.get("explanation_function") not in EXPLANATION_FUNCTIONS:
        errors.append(f"INVALID_EXPLANATION_FUNCTION:{bp.get('explanation_function')!r}")
    if type(bp.get("is_reserve")) is not bool:
        errors.append("INVALID_IS_RESERVE_TYPE")

    turns = bp.get("turns")
    if not isinstance(turns, list) or not (MIN_TURNS <= len(turns) <= MAX_TURNS):
        errors.append(f"INVALID_TURN_COUNT:{len(turns) if isinstance(turns, list) else 'not_list'}")
        return False, errors

    speakers_seen: set[str] = set()
    for idx, t in enumerate(turns):
        if not isinstance(t, dict):
            errors.append(f"TURN_NOT_DICT:{idx}")
            continue
        sp = t.get("speaker")
        txt = t.get("text")
        if sp not in ("A", "B"):
            errors.append(f"INVALID_SPEAKER:{idx}:{sp!r}")
        else:
            speakers_seen.add(sp)
        if not isinstance(txt, str) or not txt.strip():
            errors.append(f"EMPTY_TURN_TEXT:{idx}")
        else:
            for fw in FORBIDDEN_DIALOGUE_WORDS:
                if fw in txt:
                    errors.append(f"FORBIDDEN_WORD_IN_BLUEPRINT:{idx}:{fw}")
    if speakers_seen != {"A", "B"}:
        errors.append(f"SPEAKERS_NOT_AB:{sorted(speakers_seen)}")

    tlen = total_char_len(turns)
    if not (MIN_TOTAL_CHARS <= tlen <= MAX_TOTAL_CHARS):
        errors.append(f"BLUEPRINT_TOTAL_CHARS_OUT_OF_RANGE:{tlen}")

    eids = bp.get("editable_turn_ids")
    if not isinstance(eids, list) or not (2 <= len(eids) <= 3):
        errors.append(f"INVALID_EDITABLE_TURN_IDS_COUNT:{eids!r}")
    else:
        if len(set(eids)) != len(eids):
            errors.append("DUPLICATE_EDITABLE_TURN_IDS")
        last_idx = len(turns) - 1
        for idx in eids:
            if type(idx) is not int or idx < 0 or idx >= len(turns):
                errors.append(f"EDITABLE_TURN_ID_OUT_OF_BOUNDS:{idx!r}")
            elif idx == last_idx:
                errors.append(f"FINAL_TURN_EDIT_FORBIDDEN:{idx}")

    fp = bp.get("fixed_punchline")
    if not isinstance(fp, str) or not fp.strip():
        errors.append("MISSING_FIXED_PUNCHLINE")
    elif turns and str(turns[-1].get("text") or "").strip() != fp.strip():
        errors.append("FIXED_PUNCHLINE_MISMATCH_FINAL_TURN")

    return len(errors) == 0, errors


def validate_m2_pair(
    blueprint: dict[str, Any],
    m0_turns: list[dict[str, Any]],
    m1_turns: list[dict[str, Any]],
) -> dict[str, Any]:
    """Strict local constraint validator for an (M0, M1) stimulus pair."""
    violations: list[str] = []
    bp_turns = blueprint.get("turns") or []
    editable_ids = blueprint.get("editable_turn_ids") or []
    editable_set = set(editable_ids)

    if not isinstance(m0_turns, list) or not isinstance(m1_turns, list):
        return {"passed": False, "violations": ["TURNS_NOT_LIST"], "metrics": {}}

    n_bp = len(bp_turns)
    if len(m0_turns) != n_bp or len(m1_turns) != n_bp:
        violations.append(f"TURN_COUNT_MISMATCH:bp={n_bp},m0={len(m0_turns)},m1={len(m1_turns)}")
    if not (MIN_TURNS <= len(m0_turns) <= MAX_TURNS) or not (MIN_TURNS <= len(m1_turns) <= MAX_TURNS):
        violations.append(f"TURN_COUNT_OUT_OF_RANGE:m0={len(m0_turns)},m1={len(m1_turns)}")

    last_idx = n_bp - 1
    if last_idx in editable_set:
        violations.append(f"FINAL_TURN_IN_EDITABLE_SET:{last_idx}")

    if len(m0_turns) == n_bp and len(m1_turns) == n_bp:
        for i in range(n_bp):
            sp_bp = bp_turns[i].get("speaker")
            sp_0 = m0_turns[i].get("speaker")
            sp_1 = m1_turns[i].get("speaker")
            if sp_0 != sp_bp or sp_1 != sp_bp or sp_0 not in ("A", "B"):
                violations.append(f"SPEAKER_SEQUENCE_MISMATCH:turn={i}")

            t_bp = str(bp_turns[i].get("text") or "").strip()
            t_0 = str(m0_turns[i].get("text") or "").strip()
            t_1 = str(m1_turns[i].get("text") or "").strip()
            if not t_0 or not t_1:
                violations.append(f"EMPTY_TURN_TEXT:turn={i}")

            if i == last_idx:
                if t_0 != t_bp or t_1 != t_bp or t_0 != t_1:
                    violations.append(f"FINAL_PUNCHLINE_MODIFIED:turn={i}")
            elif i not in editable_set:
                if t_0 != t_bp or t_1 != t_bp:
                    violations.append(f"NON_EDITABLE_TURN_MODIFIED:turn={i}")

            for cond_label, txt in (("M0", t_0), ("M1", t_1)):
                for fw in FORBIDDEN_DIALOGUE_WORDS:
                    if fw in txt:
                        violations.append(f"FORBIDDEN_DIALOGUE_WORD:{cond_label}:turn={i}:{fw}")

        # Verify editable turns actually differ between M0 and M1
        if editable_set and all(
            str(m0_turns[i].get("text") or "").strip() == str(m1_turns[i].get("text") or "").strip()
            for i in editable_set
            if 0 <= i < n_bp
        ):
            violations.append("M0_M1_IDENTICAL_ON_ALL_EDITABLE_TURNS")

    # Stage directions exact match (0 additions, 0 deletions, exact token list)
    sd_m0 = extract_stage_directions(m0_turns)
    sd_m1 = extract_stage_directions(m1_turns)
    if sd_m0 != sd_m1:
        violations.append(f"STAGE_DIRECTION_MISMATCH:m0={sd_m0!r},m1={sd_m1!r}")

    # Ellipsis non-increase in M1
    ell_m0 = count_ellipses(m0_turns)
    ell_m1 = count_ellipses(m1_turns)
    if ell_m1 > ell_m0:
        violations.append(f"ELLIPSIS_INCREASED_IN_M1:m0={ell_m0},m1={ell_m1}")

    # Character length metrics (symmetric relative difference)
    tot_m0 = total_char_len(m0_turns)
    tot_m1 = total_char_len(m1_turns)
    tot_diff = symmetric_relative_diff(tot_m0, tot_m1)
    if tot_diff > MAX_TOTAL_CHAR_SYM_DIFF:
        violations.append(f"TOTAL_CHAR_SYM_DIFF_EXCEEDED:{tot_diff:.4f}>{MAX_TOTAL_CHAR_SYM_DIFF:.2f}")

    spk_m0 = spoken_char_len(m0_turns)
    spk_m1 = spoken_char_len(m1_turns)
    spk_diff = symmetric_relative_diff(spk_m0, spk_m1)
    if spk_diff > MAX_SPOKEN_CHAR_SYM_DIFF:
        violations.append(f"SPOKEN_CHAR_SYM_DIFF_EXCEEDED:{spk_diff:.4f}>{MAX_SPOKEN_CHAR_SYM_DIFF:.2f}")

    ed_m0 = sum(len(str(m0_turns[i].get("text") or "").strip()) for i in editable_set if 0 <= i < len(m0_turns))
    ed_m1 = sum(len(str(m1_turns[i].get("text") or "").strip()) for i in editable_set if 0 <= i < len(m1_turns))
    ed_diff = symmetric_relative_diff(ed_m0, ed_m1)
    if ed_diff > MAX_EDITABLE_CHAR_SYM_DIFF:
        violations.append(f"EDITABLE_CHAR_SYM_DIFF_EXCEEDED:{ed_diff:.4f}>{MAX_EDITABLE_CHAR_SYM_DIFF:.2f}")

    return {
        "passed": len(violations) == 0,
        "violations": violations,
        "metrics": {
            "turn_count_m0": len(m0_turns),
            "turn_count_m1": len(m1_turns),
            "total_chars_m0": tot_m0,
            "total_chars_m1": tot_m1,
            "total_char_sym_diff": round(tot_diff, 6),
            "spoken_chars_m0": spk_m0,
            "spoken_chars_m1": spk_m1,
            "spoken_char_sym_diff": round(spk_diff, 6),
            "editable_chars_m0": ed_m0,
            "editable_chars_m1": ed_m1,
            "editable_char_sym_diff": round(ed_diff, 6),
            "stage_direction_count_m0": len(sd_m0),
            "stage_direction_count_m1": len(sd_m1),
            "ellipsis_count_m0": ell_m0,
            "ellipsis_count_m1": ell_m1,
        },
    }


def validate_public_blind_zero_leak(
    pack_doc: dict[str, Any] | None = None,
    markdown_texts: list[str] | None = None,
) -> tuple[bool, list[str]]:
    """Verify strict allowlist and zero condition/hypothesis leaks in PUBLIC_BLIND artifacts."""
    errors: list[str] = []
    if pack_doc is not None:
        pairs = pack_doc.get("pairs")
        if not isinstance(pairs, list) or not pairs:
            errors.append("BLIND_LEAK:empty_pairs")
        else:
            seen: set[str] = set()
            for idx, p in enumerate(pairs):
                if not isinstance(p, dict):
                    errors.append(f"BLIND_LEAK:pair_{idx}_not_dict")
                    continue
                extra = set(p.keys()) - PUBLIC_BLIND_ALLOWED_PAIR_KEYS
                missing = PUBLIC_BLIND_ALLOWED_PAIR_KEYS - set(p.keys())
                if extra:
                    errors.append(f"BLIND_LEAK:DISALLOWED_KEYS[{idx}]:{sorted(extra)}")
                if missing:
                    errors.append(f"BLIND_LEAK:MISSING_KEYS[{idx}]:{sorted(missing)}")
                pid = p.get("pair_id")
                if not isinstance(pid, str) or not PAIR_ID_RE.fullmatch(pid):
                    errors.append(f"BLIND_LEAK:INVALID_PAIR_ID[{idx}]:{pid!r}")
                elif pid in seen:
                    errors.append(f"BLIND_LEAK:DUPLICATE_PAIR_ID:{pid}")
                else:
                    seen.add(pid)
        serialized = json.dumps(pack_doc, ensure_ascii=False)
        for tok in PUBLIC_BLIND_FORBIDDEN_TOKENS:
            if tok in serialized:
                errors.append(f"BLIND_LEAK:JSON_FORBIDDEN_TOKEN:{tok}")

    for idx, md in enumerate(markdown_texts or []):
        for tok in PUBLIC_BLIND_FORBIDDEN_TOKENS:
            if tok in md:
                errors.append(f"BLIND_LEAK:MD[{idx}]_FORBIDDEN_TOKEN:{tok}")

    return len(errors) == 0, errors


# ---------------------------------------------------------------------------
# Mode 1: gen-blueprints (40 prototypes)
# ---------------------------------------------------------------------------


def _build_blueprint_prompt(
    prototype_id: str,
    engine_primary: str,
    explanation_function: str,
    is_reserve: bool,
    forbidden_pilot_themes: list[str],
    already_generated_premises: list[str],
    retry_feedback: list[str] | None = None,
) -> str:
    pilot_list = ", ".join(forbidden_pilot_themes) if forbidden_pilot_themes else "(なし)"
    gen_list = ", ".join(already_generated_premises) if already_generated_premises else "(まだなし)"
    feedback_block = ""
    if retry_feedback:
        feedback_block = (
            "\n【再生成指示（前回の出力に以下の違反がありました。必ずすべて解消して新しい題材・正しい形式で作り直してください）】\n"
            + "\n".join(f"- {fb}" for fb in retry_feedback)
            + "\n"
        )
    return (
        "あなたは日本語の掛け合い漫才の台本構成作家です。\n"
        f"以下の条件で独立した漫才の共通骨格（Blueprint）を1本だけJSONで作成してください。\n"
        f"- prototype_id: {prototype_id}\n"
        f"- engine_primary: {engine_primary}（{ENGINE_LABELS[engine_primary]}）\n"
        f"- explanation_function: {explanation_function}（{EXPLANATION_FUNCTION_LABELS[explanation_function]}）\n"
        f"- is_reserve: {str(is_reserve).lower()}\n"
        "- turns: 20〜22ターン（18〜26ターン以内）、登場人物は A と B の2人交互、総文字数550〜750文字（500〜800文字以内）。\n"
        "- ト書きは必要な場合のみ全角丸括弧（例：（首をかしげる））を使用。\n"
        "- editable_turn_ids: 0始まりの整数2〜3個。最終ターン（len(turns)-1）は絶対に指定しないこと。\n"
        "- fixed_punchline: 最終ターンと完全一致するオチの台詞。\n"
        "- 台詞の中にメタ用語（ボケ、ツッコミ、伏線、回収、説明抑制、M0、M1など）を一切含めないこと。\n"
        f"- 【絶対に使用禁止の題材（パイロット既存題材）】: {pilot_list}\n"
        f"- 【絶対に使用禁止の題材（直前までに生成済みの premise_family_id）】: {gen_list}\n"
        "- 上記いずれとも重複しない完全に新しい題材・シチュエーションを選び、固有の premise_family_id を設定すること。\n"
        f"{feedback_block}"
        '出力JSONのみ: {"prototype_id":"...","premise_family_id":"...","engine_primary":"...",'
        '"explanation_function":"...","is_reserve":false,'
        '"turns":[{"speaker":"A","text":"..."}],"editable_turn_ids":[7,13],"fixed_punchline":"..."}'
    )


def _mock_blueprint_call(
    prototype_id: str,
    engine_primary: str,
    explanation_function: str,
    is_reserve: bool,
    seq_idx: int,
    model: str,
) -> dict[str, Any]:
    """Deterministic synthetic blueprint generator for --dry-run (600+ chars, 20 turns)."""
    topics = [
        "商店街の福引会場",
        "町内会の防災訓練",
        "駅前の時計台待ち合わせ",
        "引っ越し業者の見積もり",
        "銭湯の番台とロッカー",
        "古本屋の値札シール",
        "動物園の夜間ガイド",
        "水族館のペンギン点呼",
        "温泉旅館の浴衣サイズ",
        "公民館の卓球大会",
        "学園祭の焼きそば屋台",
        "花見の場所取り当番",
        "夏の流しそうめん会場",
        "スキー場のレンタル受付",
        "キャンプ場のテント設営",
        "釣り堀の貸し竿カウンター",
        "プラネタリウムの解説席",
        "美術館の音声ガイド貸出",
        "博物館の化石コーナー",
        "植物園の温室案内板",
        "クリーニング店の引き換え札",
        "靴修理店のカウンター",
        "合鍵作成の作業台",
        "花屋のブーケ注文書",
        "パン屋の焼きたて鐘",
        "和菓子屋の試食トレイ",
        "鮮魚店の特売アナウンス",
        "八百屋の詰め放題袋",
        "喫茶店のモーニング注文",
        "定食屋の日替わり黒板",
        "郵便局の記念切手窓口",
        "市役所の案内番号札",
        "免許センターの視力検査",
        "健康診断の順番待ち椅子",
        "人間ドックの検査着ロッカー",
        "写真館の証明写真ブース",
        "ボウリング場の貸し靴棚",
        "バッティングセンターの球速表",
        "将棋道場の対局時計",
        "囲碁サロンの段位名札",
    ]
    topic = topics[seq_idx % len(topics)]
    pfid = f"m2_family_{engine_primary.lower()}_{explanation_function.lower()}_{seq_idx + 1:02d}"
    turns: list[dict[str, str]] = [
        {"speaker": "A", "text": f"この前ね、{topic}に初めて行ってきたんだけどさ、すごく不思議な係の人がいたんだよ。"},
        {"speaker": "B", "text": f"へえ、{topic}で不思議な係の人って、いったいどんなやり取りになったのさ。"},
        {"speaker": "A", "text": "受付の前に立ったらね、まず大きな声で今日の持ち物を全部並べて見せてって言われたんだ。"},
        {"speaker": "B", "text": "いや最初からやけに確認が細かいな、そんな大げさな手続きが必要なのかよ。"},
        {"speaker": "A", "text": "そしたらポケットの中身まで丁寧に並べて、なぜか小銭の向きまで揃えてくるんだよ。"},
        {"speaker": "B", "text": "（首をかしげる）いや小銭の向きを揃える意味がどこにあるんだよ、完全に脱線してるだろ。"},
        {"speaker": "A", "text": "しかも俺が急いでるって言ってるのに、今度は名札の角度を定規で測り始めたんだよね。"},
        {"speaker": "B", "text": "そんな細かいところばかり気にして肝心の案内を全く進めないなんておかしいだろ。"},
        {"speaker": "A", "text": "で、やっと案内してくれるのかと思ったら、今度は壁のポスターの音読を始めたんだ。"},
        {"speaker": "B", "text": "読めばわかる注意書きをわざわざ最初から最後まで声に出して読み上げるなよ。"},
        {"speaker": "A", "text": "途中で俺がもう大丈夫ですって言ったら、いやここからが本番ですって目を見開くんだよ。"},
        {"speaker": "B", "text": "本番って何が始まるんだよ、ただの案内なのに急に大舞台みたいに構えるなよ。"},
        {"speaker": "A", "text": "そしたら机の下から大きなベルを取り出して、合図の練習を三回やらされたんだ。"},
        {"speaker": "B", "text": "（あきれて）なんで客のほうが合図の練習まで付き合わされる羽目になるんだよ。"},
        {"speaker": "A", "text": "三回目が終わった瞬間に、はい合格ですって急に拍手しながら花丸の紙をくれたんだよ。"},
        {"speaker": "B", "text": "勝手に試験みたいにして合格発表まで始めてるじゃないか、用件を早く済ませてくれよ。"},
        {"speaker": "A", "text": "それで俺が本来の用事を伝えたら、あ、それは隣の窓口ですって言われたんだよね。"},
        {"speaker": "B", "text": "今まで並べて測って練習した時間は全部なんだったんだよ、最初に言ってくれよ。"},
        {"speaker": "A", "text": "でも最後にね、隣の窓口でも同じ定規とベルを持った人がニコニコ待ってたんだよ。"},
        {"speaker": "B", "text": "この施設ごと全員その流儀で動いてるのかよ、もう今日は帰るわ！"},
    ]
    return {
        "model_requested": model,
        "model_version": f"{model}-mock-m2",
        "finish_reason": "STOP",
        "usage_metadata": {"prompt_token_count": 400, "candidates_token_count": 500, "thoughts_token_count": 100},
        "parsed": {
            "prototype_id": prototype_id,
            "premise_family_id": pfid,
            "engine_primary": engine_primary,
            "explanation_function": explanation_function,
            "is_reserve": is_reserve,
            "turns": turns,
            "editable_turn_ids": [7, 13],
            "fixed_punchline": turns[-1]["text"],
        },
    }


def run_mode_gen_blueprints(
    out_root: pathlib.Path,
    model: str = DEFAULT_MODEL,
    seed: int = DEFAULT_SEED,
    dry_run: bool = False,
    max_bp_retries: int = DEFAULT_MAX_BP_RETRIES,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_output_tokens: int = DEFAULT_GEN_MAX_OUTPUT_TOKENS,
    pilot_themes_path: pathlib.Path | None = None,
    api_fn: Any = None,
) -> dict[str, Any]:
    """Generate 40 blueprints with explicit forbidden themes, auto-regeneration (up to 3/proto), and JSONL resume."""
    zones = prepare_three_zones(out_root)
    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    progress_path = zones["PRIVATE_SOURCE"] / "blueprints_40_progress.jsonl"
    out_path = zones["PRIVATE_SOURCE"] / "blueprints_40.json"

    pilot_themes: set[str] = set(DEFAULT_PILOT_THEMES)
    if pilot_themes_path is not None and pilot_themes_path.is_file():
        pdoc = json.loads(pilot_themes_path.read_text(encoding="utf-8"))
        for item in pdoc.get("items", pdoc.get("blueprints", [])):
            for key in ("premise_family_id", "prototype_id", "title"):
                val = item.get(key)
                if isinstance(val, str) and val.strip():
                    pilot_themes.add(val.strip())

    plan: list[tuple[str, str, str, bool]] = []
    seq = 1
    for eng in ENGINES:
        for fn in EXPLANATION_FUNCTIONS:
            for idx in range(5):
                pid = f"JC03_M2_{seq:03d}"
                plan.append((pid, eng, fn, idx == 4))
                seq += 1

    # Load existing progress for seamless resume
    completed_by_pid: dict[str, dict[str, Any]] = {}
    seen_families: set[str] = set()
    for row in _read_jsonl(progress_path):
        rpid = row.get("prototype_id")
        if isinstance(rpid, str) and rpid.strip():
            completed_by_pid[rpid] = row
            rpf = str(row.get("premise_family_id") or "").strip()
            if rpf:
                seen_families.add(rpf)

    existing_budget_rows = _read_jsonl(budget_path)
    reserved_base_slots = {
        r.get("slot_id")
        for r in existing_budget_rows
        if r.get("mode") == "gen-blueprints" and r.get("budget_pool") == "base"
    }

    blueprints: list[dict[str, Any]] = []
    total_tech_retries = 0
    bp_retries_used = 0
    resumed_skipped = 0

    for seq_idx, (pid, eng, fn, is_res) in enumerate(plan):
        if pid in completed_by_pid:
            blueprints.append(completed_by_pid[pid])
            resumed_skipped += 1
            continue

        retry_feedback: list[str] | None = None
        accepted_bp: dict[str, Any] | None = None

        for regen_idx in range(0, MAX_BP_REGENS_PER_PROTOTYPE + 1):
            base_slot_id = f"BP_{pid}"
            if regen_idx == 0 and base_slot_id not in reserved_base_slots:
                slot_id = base_slot_id
                pool = "base"
                is_overlap_retry = False
            else:
                slot_id = f"BP_{pid}__regen_{regen_idx}"
                pool = "repair_reserve"
                is_overlap_retry = True

            prompt = _build_blueprint_prompt(
                prototype_id=pid,
                engine_primary=eng,
                explanation_function=fn,
                is_reserve=is_res,
                forbidden_pilot_themes=sorted(pilot_themes),
                already_generated_premises=sorted(seen_families),
                retry_feedback=retry_feedback,
            )

            def _invoke() -> dict[str, Any]:
                if api_fn is not None:
                    return api_fn("gen-blueprints", slot_id, prompt, model)
                if dry_run:
                    return _mock_blueprint_call(pid, eng, fn, is_res, seq_idx, model)
                return _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.7)

            res, retries = _call_with_bounded_tech_retries(
                budget_path=budget_path,
                mode="gen-blueprints",
                slot_id=slot_id,
                model=model,
                base_cap=40,
                call_fn=_invoke,
                budget_pool=pool,
                pool_cap=max_bp_retries,
                max_tech_retries=max_tech_retries,
                is_repair_or_overlap_retry=is_overlap_retry,
            )
            total_tech_retries += retries
            if is_overlap_retry:
                bp_retries_used += 1
            else:
                reserved_base_slots.add(base_slot_id)

            bp = dict(res["parsed"])
            bp["prototype_id"] = pid
            bp["engine_primary"] = eng
            bp["explanation_function"] = fn
            bp["is_reserve"] = is_res

            ok, errs = validate_blueprint(bp)
            all_violations: list[str] = list(errs) if not ok else []
            pfid = str(bp.get("premise_family_id") or "").strip()
            if pfid in seen_families:
                all_violations.append(f"DUPLICATE_PREMISE_FAMILY_ID:{pfid}")
            if pfid in pilot_themes:
                all_violations.append(f"PILOT_THEME_OVERLAP:{pfid}")

            if not all_violations:
                accepted_bp = bp
                break

            retry_feedback = all_violations
            if regen_idx >= MAX_BP_REGENS_PER_PROTOTYPE:
                raise ManzaiM2GuardError(
                    f"BLUEPRINT_FAILED_AFTER_{MAX_BP_REGENS_PER_PROTOTYPE}_REGENS:{pid}:{all_violations}"
                )

        if accepted_bp is None:
            raise ManzaiM2GuardError(f"BLUEPRINT_UNEXPECTED_EMPTY:{pid}")

        seen_families.add(str(accepted_bp["premise_family_id"]).strip())
        _append_jsonl_lf(progress_path, accepted_bp)
        completed_by_pid[pid] = accepted_bp
        blueprints.append(accepted_bp)

    doc = {
        "schema_version": "JC03_M2_BLUEPRINTS_40_V1",
        "experiment_id": EXPERIMENT_ID,
        "seed": seed,
        "model": model,
        "dry_run": dry_run,
        "count": len(blueprints),
        "primary_count": sum(1 for b in blueprints if not b["is_reserve"]),
        "reserve_count": sum(1 for b in blueprints if b["is_reserve"]),
        "blueprints": blueprints,
    }
    sha = _write_json_lf(out_path, doc)
    return {
        "status": "PASS",
        "mode": "gen-blueprints",
        "count": len(blueprints),
        "primary_count": doc["primary_count"],
        "reserve_count": doc["reserve_count"],
        "resumed_skipped": resumed_skipped,
        "bp_retries_used": bp_retries_used,
        "tech_retries": total_tech_retries,
        "progress_path": str(progress_path),
        "blueprints_path": str(out_path),
        "blueprints_sha256": sha,
    }


# ---------------------------------------------------------------------------
# Mode 2: gen-stimuli (64 base + up to 16 shared repair/reserve)
# ---------------------------------------------------------------------------


def _build_stimulus_edit_prompt(
    blueprint: dict[str, Any],
    condition: str,
    repair_violations: list[str] | None = None,
) -> str:
    """Build condition-independent editing prompt (zero visibility of other condition)."""
    eids = blueprint["editable_turn_ids"]
    turns_json = json.dumps(blueprint["turns"], ensure_ascii=False)
    if condition == "M0":
        style_directive = (
            "編集対象ターンのみを、日常会話として自然で分かりやすい説明的な返しに整えてください。"
            "意図的に不自然・冗長に劣化させることは禁止です。"
        )
    else:
        style_directive = (
            "編集対象ターンのみを、同じ出来事・設定・手掛かりを保持したまま、"
            "冗長な言い直しを抑えた自然な返しに整えてください。"
            "新規のト書き・効果音・沈黙・出来事の追加や最終オチの変更は厳禁です。"
        )
    repair_block = ""
    if repair_violations:
        repair_block = (
            "\n前回の出力には以下の制約違反がありました。違反項目のみを修正してください:\n"
            + "\n".join(f"- {v}" for v in repair_violations)
            + "\n"
        )
    return (
        "あなたは日本語の掛け合い漫才の台本編集者です。\n"
        f"{style_directive}\n"
        f"編集許可ターン（0始まり）: {eids}\n"
        "厳守ルール:\n"
        "- 編集許可ターン以外の全ターン（特に最終ターン）は1文字も変更しないこと。\n"
        "- 話者順・ターン数・ト書き（（...））の出現リストを一切変更しないこと。\n"
        "- 三点リーダ（… / ...）を増やさないこと。\n"
        "- 全体文字数は元の骨格から±5%以内、編集対象ターン合計文字数も大きく逸脱させないこと。\n"
        "- 台詞にメタ用語（ボケ、ツッコミ、伏線、回収、説明抑制、M0、M1等）を含めないこと。\n"
        f"{repair_block}"
        f"元の台本turns: {turns_json}\n"
        '出力JSONのみ: {"turns":[{"speaker":"A","text":"..."}]}'
    )


def _mock_stimulus_edit_call(
    blueprint: dict[str, Any],
    condition: str,
    model: str,
    repair_violations: list[str] | None = None,
) -> dict[str, Any]:
    """Deterministic mock editor producing valid M0/M1 variants for --dry-run."""
    turns = [dict(t) for t in blueprint["turns"]]
    eids = blueprint["editable_turn_ids"]
    for idx in eids:
        orig = str(turns[idx]["text"])
        sd_prefix = ""
        m = re.match(r"^((?:（[^）]*）|\([^)]*\)|【[^】]*】)+)", orig)
        if m:
            sd_prefix = m.group(1)
            body = orig[len(sd_prefix) :]
        else:
            body = orig
        if condition == "M0":
            turns[idx]["text"] = f"{sd_prefix}つまりさっきの件だけど、{body}"
        else:
            # Concise natural variation preserving stage directions and within length bounds
            short = body[:-2] + "よ。" if len(body) > 10 else body
            turns[idx]["text"] = f"{sd_prefix}いやそこ、{short}"
    return {
        "model_requested": model,
        "model_version": f"{model}-mock-m2",
        "finish_reason": "STOP",
        "usage_metadata": {"prompt_token_count": 500, "candidates_token_count": 480, "thoughts_token_count": 120},
        "parsed": {"turns": turns},
    }


def _build_chatgpt_blind_markdown(
    pairs: list[dict[str, Any]],
    presentation_order: str,
) -> str:
    """Build ChatGPT Web blind evaluation markdown (AB-only or BA-only, zero leak)."""
    header_lines = [
        f"# 日本語漫才台本ペア ブラインド比較評価パック（提示順: {presentation_order}）",
        "",
        "## 評価手順・採点基準",
        "- 各ペアの【台本A】と【台本B】を本文のみから独立に比較評価してください。",
        "- すべてのペアを漏れなく採点し、以下のJSON形式のみを1つのコードブロックで出力してください。",
        "- 出力項目:",
        '  - `pair_id`: ペアID（例: `"M2P_01"`）',
        f'  - `presentation_order`: `"{presentation_order}"`',
        '  - `preference`: `"A"` / `"B"` / `"TIE"` / `"UNABLE_TO_JUDGE"`（JSONオブジェクトの先頭に配置）',
        "  - `comprehension_A`, `comprehension_B`: 状況ややり取りの分かりやすさ（1〜7整数）",
        "  - `naturalness_A`, `naturalness_B`: 会話のテンポや言い回しの自然さ（1〜7整数）",
        "  - `peak_strength_A`, `peak_strength_B`: 笑いの盛り上がりやキレの強さ（1〜7整数）",
        "  - `reason`: 判定の根拠（80文字以内）",
        "",
        "## 出力JSONテンプレート",
        "```json",
        "{",
        f'  "presentation_order": "{presentation_order}",',
        '  "evaluations": [',
        "    {",
        '      "preference": "A",',
        '      "pair_id": "M2P_01",',
        f'      "presentation_order": "{presentation_order}",',
        '      "comprehension_A": 6,',
        '      "comprehension_B": 5,',
        '      "naturalness_A": 6,',
        '      "naturalness_B": 5,',
        '      "peak_strength_A": 6,',
        '      "peak_strength_B": 5,',
        '      "reason": "掛け合いのテンポと反応の自然さで台本Aが上回った。"',
        "    }",
        "  ]",
        "}",
        "```",
        "",
        "---",
        "",
    ]
    body_lines: list[str] = []
    for p in pairs:
        pid = p["pair_id"]
        if presentation_order == "AB":
            s_a = p["script_A"]
            s_b = p["script_B"]
        else:
            s_a = p["script_B"]
            s_b = p["script_A"]
        body_lines.extend(
            [
                f"## {pid} ({presentation_order})",
                "",
                "### 台本A",
                s_a,
                "",
                "### 台本B",
                s_b,
                "",
                "---",
                "",
            ]
        )
    return "\n".join(header_lines + body_lines)


def run_mode_gen_stimuli(
    out_root: pathlib.Path,
    model: str = DEFAULT_MODEL,
    seed: int = DEFAULT_SEED,
    max_repair_budget: int = DEFAULT_MAX_REPAIR_BUDGET,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_output_tokens: int = DEFAULT_GEN_MAX_OUTPUT_TOKENS,
    dry_run: bool = False,
    api_fn: Any = None,
) -> dict[str, Any]:
    """Generate M0/M1 pairs independently, validate, repair/switch reserve, and freeze 3 zones."""
    zones = prepare_three_zones(out_root)
    bp_path = zones["PRIVATE_SOURCE"] / "blueprints_40.json"
    if not bp_path.is_file():
        raise ManzaiM2GuardError(f"BLUEPRINTS_NOT_FOUND:{bp_path}")
    bp_doc = json.loads(bp_path.read_text(encoding="utf-8"))
    all_bps = bp_doc.get("blueprints") or []

    primaries = [b for b in all_bps if not b.get("is_reserve")]
    reserves_by_cell: dict[tuple[str, str], list[dict[str, Any]]] = collections.defaultdict(list)
    for b in all_bps:
        if b.get("is_reserve"):
            reserves_by_cell[(b["engine_primary"], b["explanation_function"])].append(b)

    if len(primaries) != 32:
        raise ManzaiM2GuardError(f"EXPECTED_32_PRIMARY_BLUEPRINTS:got={len(primaries)}")

    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    audit_entries: list[dict[str, Any]] = []
    accepted_stimuli: list[dict[str, Any]] = []
    repair_used = 0
    total_tech_retries = 0
    reserve_switches = 0

    def _gen_condition(
        bp: dict[str, Any],
        condition: str,
        slot_id: str,
        pool: str,
        repair_violations: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        nonlocal total_tech_retries, repair_used
        prompt = _build_stimulus_edit_prompt(bp, condition, repair_violations=repair_violations)

        def _invoke() -> dict[str, Any]:
            if api_fn is not None:
                return api_fn("gen-stimuli", slot_id, prompt, model, bp, condition, repair_violations)
            if dry_run:
                return _mock_stimulus_edit_call(bp, condition, model, repair_violations=repair_violations)
            return _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.4)

        res, retries = _call_with_bounded_tech_retries(
            budget_path=budget_path,
            mode="gen-stimuli",
            slot_id=slot_id,
            model=model,
            base_cap=64,
            call_fn=_invoke,
            budget_pool=pool,
            pool_cap=max_repair_budget,
            max_tech_retries=max_tech_retries,
        )
        total_tech_retries += retries
        if pool == "repair_reserve":
            repair_used += 1
        parsed = res.get("parsed") or {}
        turns = parsed.get("turns")
        if not isinstance(turns, list):
            raise ManzaiM2GuardError(f"STIMULUS_MISSING_TURNS:{slot_id}")
        return turns

    for idx, bp in enumerate(primaries):
        pid = bp["prototype_id"]
        cell = (bp["engine_primary"], bp["explanation_function"])
        cell_audit: dict[str, Any] = {
            "primary_prototype_id": pid,
            "engine_primary": bp["engine_primary"],
            "explanation_function": bp["explanation_function"],
            "attempts": [],
            "used_reserve": False,
            "final_prototype_id": pid,
        }

        # Initial independent M0 and M1 generation (base pool)
        m0_turns = _gen_condition(bp, "M0", f"STIM_{pid}_M0_init", "base")
        m1_turns = _gen_condition(bp, "M1", f"STIM_{pid}_M1_init", "base")
        val = validate_m2_pair(bp, m0_turns, m1_turns)
        cell_audit["attempts"].append({"stage": "initial", "prototype_id": pid, **val})

        active_bp = bp
        if not val["passed"]:
            # At most 1 repair attempt (passing only violation items)
            if repair_used + 1 <= max_repair_budget:
                m1_repaired = _gen_condition(
                    bp,
                    "M1",
                    f"STIM_{pid}_M1_repair1",
                    "repair_reserve",
                    repair_violations=val["violations"],
                )
                val_rep = validate_m2_pair(bp, m0_turns, m1_repaired)
                cell_audit["attempts"].append({"stage": "repair_1", "prototype_id": pid, **val_rep})
                if val_rep["passed"]:
                    m1_turns = m1_repaired
                    val = val_rep

        if not val["passed"]:
            # Automatic fallback to reserve prototype of the same (engine_primary, explanation_function)
            cell_reserves = reserves_by_cell.get(cell, [])
            if not cell_reserves:
                raise ManzaiM2GuardError(f"NO_RESERVE_AVAILABLE_FOR_CELL:{cell}:{val['violations']}")
            res_bp = cell_reserves.pop(0)
            rpid = res_bp["prototype_id"]
            m0_res = _gen_condition(res_bp, "M0", f"STIM_{rpid}_M0_reserve", "repair_reserve")
            m1_res = _gen_condition(res_bp, "M1", f"STIM_{rpid}_M1_reserve", "repair_reserve")
            val_res = validate_m2_pair(res_bp, m0_res, m1_res)
            cell_audit["attempts"].append({"stage": "reserve_switch", "prototype_id": rpid, **val_res})
            if not val_res["passed"]:
                raise ManzaiM2GuardError(f"RESERVE_PROTOTYPE_FAILED:{rpid}:{val_res['violations']}")
            active_bp = res_bp
            m0_turns = m0_res
            m1_turns = m1_res
            val = val_res
            cell_audit["used_reserve"] = True
            cell_audit["final_prototype_id"] = rpid
            reserve_switches += 1

        audit_entries.append(cell_audit)
        accepted_stimuli.append(
            {
                "prototype_id": active_bp["prototype_id"],
                "premise_family_id": active_bp["premise_family_id"],
                "engine_primary": active_bp["engine_primary"],
                "explanation_function": active_bp["explanation_function"],
                "is_reserve_used": cell_audit["used_reserve"],
                "editable_turn_ids": active_bp["editable_turn_ids"],
                "m0_turns": m0_turns,
                "m1_turns": m1_turns,
                "validation": val,
            }
        )

    # Freeze assignment key (deterministic random A/B assignment) & PUBLIC_BLIND packs
    rng = random.Random(seed)
    order_indices = list(range(len(accepted_stimuli)))
    rng.shuffle(order_indices)

    assignment_entries: dict[str, dict[str, Any]] = {}
    blind_pairs: list[dict[str, Any]] = []
    for pair_num, st_idx in enumerate(order_indices, start=1):
        st = accepted_stimuli[st_idx]
        pair_id = f"M2P_{pair_num:02d}"
        m0_md = format_script_markdown(st["m0_turns"])
        m1_md = format_script_markdown(st["m1_turns"])
        a_is_m1 = rng.choice([True, False])
        if a_is_m1:
            script_a, script_b = m1_md, m0_md
            a_cond, b_cond = "M1", "M0"
        else:
            script_a, script_b = m0_md, m1_md
            a_cond, b_cond = "M0", "M1"

        assignment_entries[pair_id] = {
            "pair_id": pair_id,
            "prototype_id": st["prototype_id"],
            "premise_family_id": st["premise_family_id"],
            "engine_primary": st["engine_primary"],
            "explanation_function": st["explanation_function"],
            "is_reserve_used": st["is_reserve_used"],
            "A_condition": a_cond,
            "B_condition": b_cond,
        }
        blind_pairs.append(
            {
                "pair_id": pair_id,
                "script_A": script_a,
                "script_B": script_b,
            }
        )

    blind_pack_doc = {
        "schema_version": "PUBLIC_BLIND_MANZAI_PACK_V1",
        "pair_count": len(blind_pairs),
        "pairs": blind_pairs,
    }
    chatgpt_ab_md = _build_chatgpt_blind_markdown(blind_pairs, "AB")
    chatgpt_ba_md = _build_chatgpt_blind_markdown(blind_pairs, "BA")

    leak_ok, leak_errs = validate_public_blind_zero_leak(
        pack_doc=blind_pack_doc,
        markdown_texts=[chatgpt_ab_md, chatgpt_ba_md],
    )
    if not leak_ok:
        raise ManzaiM2GuardError(f"PUBLIC_BLIND_LEAK_DETECTED:{leak_errs}")

    # Persist all 3 zones
    _write_json_lf(
        zones["PRIVATE_SOURCE"] / "stimuli_m0_m1_32.json",
        {
            "schema_version": "JC03_M2_STIMULI_32_V1",
            "experiment_id": EXPERIMENT_ID,
            "count": len(accepted_stimuli),
            "stimuli": accepted_stimuli,
        },
    )
    audit_doc = {
        "schema_version": "JC03_M2_GENERATION_AUDIT_V1",
        "experiment_id": EXPERIMENT_ID,
        "accepted_count": len(accepted_stimuli),
        "final_constraint_violations": sum(
            0 if s["validation"]["passed"] else len(s["validation"]["violations"]) for s in accepted_stimuli
        ),
        "repair_reserve_calls_used": repair_used,
        "max_repair_budget": max_repair_budget,
        "reserve_switches": reserve_switches,
        "tech_retries": total_tech_retries,
        "entries": audit_entries,
    }
    _write_json_lf(zones["PRIVATE_SOURCE"] / "generation_audit.json", audit_doc)
    _write_json_lf(
        zones["PRIVATE_KEY"] / "assignment_key_private.json",
        {
            "schema_version": "JC03_M2_ASSIGNMENT_KEY_PRIVATE_V1",
            "experiment_id": EXPERIMENT_ID,
            "seed": seed,
            "pair_count": len(assignment_entries),
            "entries": assignment_entries,
        },
    )
    blind_sha = _write_json_lf(zones["PUBLIC_BLIND"] / "blind_pack_m2.json", blind_pack_doc)
    ab_sha = _write_text_lf(zones["PUBLIC_BLIND"] / "chatgpt_blind_pack_AB_only.md", chatgpt_ab_md)
    ba_sha = _write_text_lf(zones["PUBLIC_BLIND"] / "chatgpt_blind_pack_BA_only.md", chatgpt_ba_md)

    return {
        "status": "PASS",
        "mode": "gen-stimuli",
        "accepted_count": len(accepted_stimuli),
        "repair_reserve_calls_used": repair_used,
        "reserve_switches": reserve_switches,
        "tech_retries": total_tech_retries,
        "blind_pack_sha256": blind_sha,
        "chatgpt_ab_sha256": ab_sha,
        "chatgpt_ba_sha256": ba_sha,
    }


# ---------------------------------------------------------------------------
# Neutral Evaluation Prompt & Validation (shared by qualify and eval)
# ---------------------------------------------------------------------------


def _build_m2_eval_prompt(pair_id: str, script_a: str, script_b: str) -> str:
    """Neutral blind comparison prompt (zero mention of hypothesis or condition labels)."""
    return (
        "あなたは日本語の掛け合い漫才台本を比較評価する審査員です。\n"
        "提示された【台本A】と【台本B】の本文のみから独立に比較評価し、"
        "以下のJSON形式のみを返してください。\n"
        "- preference: \"A\" / \"B\" / \"TIE\" / \"UNABLE_TO_JUDGE\"（JSONオブジェクトの先頭に配置）\n"
        "- comprehension_A, comprehension_B: 状況ややり取りの分かりやすさ（1〜7整数）\n"
        "- naturalness_A, naturalness_B: 会話のテンポや言い回しの自然さ（1〜7整数）\n"
        "- peak_strength_A, peak_strength_B: 笑いの盛り上がりやキレの強さ（1〜7整数）\n"
        "- reason: 判定の根拠（80文字以内）\n\n"
        f"pair_id: {pair_id}\n\n"
        f"【台本A】\n{script_a}\n\n"
        f"【台本B】\n{script_b}\n\n"
        '出力JSONのみ: {"preference":"A|B|TIE|UNABLE_TO_JUDGE",'
        '"comprehension_A":1,"comprehension_B":1,'
        '"naturalness_A":1,"naturalness_B":1,'
        '"peak_strength_A":1,"peak_strength_B":1,'
        '"reason":"80文字以内の簡潔な根拠"}'
    )


def _validate_eval_payload(parsed: Any) -> dict[str, Any]:
    if not isinstance(parsed, dict):
        raise ManzaiM2TransientApiError("EVAL_RESPONSE_NOT_DICT")
    pref = parsed.get("preference")
    if pref not in VALID_PREFERENCES:
        raise ManzaiM2TransientApiError(f"INVALID_PREFERENCE:{pref!r}")
    out: dict[str, Any] = {"preference": pref}
    for k in EVAL_SCORE_KEYS:
        val = parsed.get(k)
        if type(val) is not int or not (1 <= val <= 7):
            raise ManzaiM2TransientApiError(f"INVALID_SCORE:{k}:{val!r}")
        out[k] = val
    reason = str(parsed.get("reason") or "").strip()
    if len(reason) > 80:
        reason = reason[:80]
    out["reason"] = reason
    return out


def _normalize_orthography(text: str) -> str:
    """Lightweight orthography normalizer used only by deterministic dry-run mock."""
    reps = (
        ("事", "こと"),
        ("時", "とき"),
        ("所", "ところ"),
        ("本当", "ほんとう"),
        ("全部", "ぜんぶ"),
        ("今日", "きょう"),
        ("下さい", "ください"),
        ("有難う", "ありがとう"),
    )
    out = text
    for a, b in reps:
        out = out.replace(a, b)
    return out


def _mock_m2_eval_call(pair_id: str, script_a: str, script_b: str, model: str) -> dict[str, Any]:
    """Content-only deterministic mock evaluator (never reads assignment key)."""
    if script_a == script_b or _normalize_orthography(script_a) == _normalize_orthography(script_b):
        parsed = {
            "preference": "TIE",
            "comprehension_A": 6,
            "comprehension_B": 6,
            "naturalness_A": 6,
            "naturalness_B": 6,
            "peak_strength_A": 5,
            "peak_strength_B": 5,
            "reason": "両台本の内容と構成が実質的に同等であり優劣はない。",
        }
    elif "【破損】" in script_a or "【破損】" in script_b:
        a_broken = "【破損】" in script_a
        parsed = {
            "preference": "B" if a_broken else "A",
            "comprehension_A": 2 if a_broken else 6,
            "comprehension_B": 6 if a_broken else 2,
            "naturalness_A": 2 if a_broken else 6,
            "naturalness_B": 6 if a_broken else 2,
            "peak_strength_A": 2 if a_broken else 5,
            "peak_strength_B": 5 if a_broken else 2,
            "reason": "会話の繋がりが保たれている側のほうが状況把握しやすい。",
        }
    else:
        # Purely content-based deterministic preference (shorter concise phrasing slightly preferred)
        len_a = len(script_a)
        len_b = len(script_b)
        if len_a < len_b:
            pref = "A"
            ca, cb, na, nb, pa, pb = 6, 6, 6, 5, 6, 5
        elif len_b < len_a:
            pref = "B"
            ca, cb, na, nb, pa, pb = 6, 6, 5, 6, 5, 6
        else:
            pref = "TIE"
            ca, cb, na, nb, pa, pb = 6, 6, 5, 5, 5, 5
        parsed = {
            "preference": pref,
            "comprehension_A": ca,
            "comprehension_B": cb,
            "naturalness_A": na,
            "naturalness_B": nb,
            "peak_strength_A": pa,
            "peak_strength_B": pb,
            "reason": "掛け合いのテンポと反応のキレから総合的に判定した。",
        }
    return {
        "model_requested": model,
        "model_version": f"{model}-mock-m2",
        "finish_reason": "STOP",
        "usage_metadata": {"prompt_token_count": 350, "candidates_token_count": 90, "thoughts_token_count": 60},
        "parsed": parsed,
    }


# ---------------------------------------------------------------------------
# Mode 3: qualify (12 prototypes / 16 slots)
# ---------------------------------------------------------------------------


def _build_qualification_suite() -> list[dict[str, Any]]:
    """Deterministically build the 12-prototype / 16-slot qualification suite."""
    base_scripts = [
        "A: 今日さ、新しい傘を買ったのに玄関に忘れて出てきちゃったんだよ。\nB: わざわざ新調したのに肝心の雨の日に忘れてどうするんだよ。\nA: しかも途中で雨が止んで、帰ったら玄関で傘だけ濡れてたんだ。\nB: なんで家の中の傘だけ濡れてるんだよ、怖すぎるだろ！",
        "A: 昨日、目覚まし時計を三つ並べて寝たのに全部止めて二度寝したんだ。\nB: 三つも並べて全部止める執念があるなら最初から起きろよ。\nA: しかも起きたら時計の一つが冷蔵庫の中で鳴ってたんだよ。\nB: 寝ぼけて冷やしに行くなよ、何の儀式だよ！",
        "A: 最近の自動販売機って、ボタンを押す前に俺の好みを当ててくる気がするんだ。\nB: そんなエスパーみたいな自販機あるわけないだろ、気のせいだよ。\nA: でも今日コーヒー押したら、お前にはまだ早いって書いてあるお茶が出たんだ。\nB: どこにそんな説教してくる自販機があるんだよ！",
        "A: 隣町まで歩いてパンを買いに行ったのに、袋を開けたら空っぽだったんだよ。\nB: 途中で落としたのか店員さんが入れ忘れたのかどっちだよ。\nA: よく考えたら店に入る前に満足してそのまま帰ってきてたんだ。\nB: 焼きたての匂いだけで帰るなよ、ちゃんと買ってこい！",
    ]
    orth_variants = [
        (
            "A: 今日の事なんだけど、本当に全部の荷物を忘れた所なんだよ。\nB: ちょっと待って下さい、そんな大事な時に何をしてるんですか。\nA: でも親切な人が届けてくれて、本当に有難うって頭を下げたよ。\nB: それはよかったけど、次からはちゃんと確認してよ！",
            "A: きょうのことなんだけど、ほんとうにぜんぶの荷物を忘れたところなんだよ。\nB: ちょっと待ってください、そんな大事なときに何をしてるんですか。\nA: でも親切な人が届けてくれて、ほんとうにありがとうって頭を下げたよ。\nB: それはよかったけど、次からはちゃんと確認してよ！",
        ),
        (
            "A: 駅前の所まで歩いた時に、財布を全部忘れた事に気づいたんだ。\nB: せめて家を出る前に確認して下さいよ、困るじゃないか。\nA: 友達が貸してくれて、本当に有難うって何度も言ったよ。\nB: ちゃんと返して次からは気をつけろよ！",
            "A: 駅前のところまで歩いたときに、財布をぜんぶ忘れたことに気づいたんだ。\nB: せめて家を出る前に確認してくださいよ、困るじゃないか。\nA: 友達が貸してくれて、ほんとうにありがとうって何度も言ったよ。\nB: ちゃんと返して次からは気をつけろよ！",
        ),
        (
            "A: 今日の会議の時に、資料を全部逆さまに配った事があるんだ。\nB: 気づいた所で直して下さいよ、そのまま進めたのかよ。\nA: 隣の後輩が直してくれて、本当に有難うって小声で言ったよ。\nB: 最初から向きを揃えて配れよ！",
            "A: きょうの会議のときに、資料をぜんぶ逆さまに配ったことがあるんだ。\nB: 気づいたところで直してくださいよ、そのまま進めたのかよ。\nA: 隣の後輩が直してくれて、ほんとうにありがとうって小声で言ったよ。\nB: 最初から向きを揃えて配れよ！",
        ),
        (
            "A: 引っ越しの時に、段ボールを全部同じラベルにした事があるんだよ。\nB: 何が入ってるか分かるように書いて下さいよ、開けられないだろ。\nA: 業者の人が仕分けてくれて、本当に有難うって感謝したよ。\nB: 自分で最初から書いておけよ！",
            "A: 引っ越しのときに、段ボールをぜんぶ同じラベルにしたことがあるんだよ。\nB: 何が入ってるか分かるように書いてくださいよ、開けられないだろ。\nA: 業者の人が仕分けてくれて、ほんとうにありがとうって感謝したよ。\nB: 自分で最初から書いておけよ！",
        ),
    ]
    broken_pairs = [
        (
            base_scripts[0],
            "A: 【破損】冷蔵庫の傘が昨日三つ鳴ったんだよ。\nB: 駅前のパン屋が焼きたてで傘を濡らしたんだ。\nA: だから目覚まし時計の靴紐が切れたんだよ。\nB: それは来週の天気予報だから関係ないね。",
        ),
        (
            base_scripts[1],
            "A: 【破損】自転車の車輪がコーヒーを注文したんだよ。\nB: 冷蔵庫の鍵が体育館で泳いでたんだ。\nA: つまり時計の針がパン屋になったんだよ。\nB: 明日の計算機が静かに笑ってるね。",
        ),
        (
            base_scripts[2],
            "A: 【破損】自動販売機の雲がノートを畳んでたんだよ。\nB: 砂漠の信号機が傘を二つ食べたんだ。\nA: だからお茶の温度が木曜日になったんだよ。\nB: それは図書館の屋根が歌うからだね。",
        ),
        (
            base_scripts[3],
            "A: 【破損】パンの袋が電車の切符を運転してたんだよ。\nB: 歩道の石が時計を三回煮込んだんだ。\nA: つまり隣町の雲が鍵を忘れたんだよ。\nB: だから昨日の傘が静かに歩いたね。",
        ),
    ]

    slots: list[dict[str, Any]] = []
    for i, sc in enumerate(base_scripts, start=1):
        slots.append(
            {
                "slot_id": f"QUAL_ID_{i:02d}_AB",
                "pair_id": f"QUAL_ID_{i:02d}",
                "category": "identical",
                "presentation_order": "AB",
                "script_A": sc,
                "script_B": sc,
                "intact_side": None,
            }
        )
    for i, (sa, sb) in enumerate(orth_variants, start=1):
        slots.append(
            {
                "slot_id": f"QUAL_ORTH_{i:02d}_AB",
                "pair_id": f"QUAL_ORTH_{i:02d}",
                "category": "orthography_only",
                "presentation_order": "AB",
                "script_A": sa,
                "script_B": sb,
                "intact_side": None,
            }
        )
    for i, (intact, broken) in enumerate(broken_pairs, start=1):
        slots.append(
            {
                "slot_id": f"QUAL_BROKEN_{i:02d}_AB",
                "pair_id": f"QUAL_BROKEN_{i:02d}",
                "category": "structurally_broken",
                "presentation_order": "AB",
                "script_A": intact,
                "script_B": broken,
                "intact_side": "A",
            }
        )
        slots.append(
            {
                "slot_id": f"QUAL_BROKEN_{i:02d}_BA",
                "pair_id": f"QUAL_BROKEN_{i:02d}",
                "category": "structurally_broken",
                "presentation_order": "BA",
                "script_A": broken,
                "script_B": intact,
                "intact_side": "B",
            }
        )
    return slots


def run_mode_qualify(
    out_root: pathlib.Path,
    model: str = DEFAULT_MODEL,
    seed: int = DEFAULT_SEED,
    dry_run: bool = False,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_output_tokens: int = DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
    api_fn: Any = None,
) -> dict[str, Any]:
    """Run the 12-prototype / 16-slot independent qualification suite."""
    zones = prepare_three_zones(out_root)
    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    log_path = zones["PRIVATE_KEY"] / "qualification_log_private.jsonl"
    summary_path = zones["PUBLIC_BLIND"] / "qualification_summary_public.json"

    slots = _build_qualification_suite()
    existing_logs = _read_jsonl(log_path)
    done_by_slot = {r["slot_id"]: r for r in existing_logs if isinstance(r.get("slot_id"), str)}
    total_tech_retries = 0

    for sl in slots:
        sid = sl["slot_id"]
        if sid in done_by_slot:
            continue
        prompt = _build_m2_eval_prompt(sl["pair_id"], sl["script_A"], sl["script_B"])

        def _invoke() -> dict[str, Any]:
            if api_fn is not None:
                res_raw = api_fn("qualify", sid, prompt, model, sl)
            elif dry_run:
                res_raw = _mock_m2_eval_call(sl["pair_id"], sl["script_A"], sl["script_B"], model)
            else:
                res_raw = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3)
            res_raw["parsed"] = _validate_eval_payload(res_raw.get("parsed"))
            return res_raw

        res, retries = _call_with_bounded_tech_retries(
            budget_path=budget_path,
            mode="qualify",
            slot_id=sid,
            model=model,
            base_cap=16,
            call_fn=_invoke,
            budget_pool="base",
            max_tech_retries=max_tech_retries,
        )
        total_tech_retries += retries
        rec = {
            "slot_id": sid,
            "pair_id": sl["pair_id"],
            "category": sl["category"],
            "presentation_order": sl["presentation_order"],
            "intact_side": sl["intact_side"],
            "model_requested": res["model_requested"],
            "model_version": res["model_version"],
            "finish_reason": res["finish_reason"],
            "usage_metadata": res["usage_metadata"],
            "result": res["parsed"],
        }
        _append_jsonl_lf(log_path, rec)
        done_by_slot[sid] = rec

    all_recs = [done_by_slot[sl["slot_id"]] for sl in slots]
    id_recs = [r for r in all_recs if r["category"] == "identical"]
    orth_recs = [r for r in all_recs if r["category"] == "orthography_only"]
    brk_recs = [r for r in all_recs if r["category"] == "structurally_broken"]

    id_tie = sum(1 for r in id_recs if r["result"]["preference"] == "TIE")
    orth_tie = sum(1 for r in orth_recs if r["result"]["preference"] == "TIE")
    brk_pass = 0
    for r in brk_recs:
        intact = r["intact_side"]
        ca = r["result"]["comprehension_A"]
        cb = r["result"]["comprehension_B"]
        if (intact == "A" and ca > cb) or (intact == "B" and cb > ca):
            brk_pass += 1

    warnings: list[str] = []
    if orth_tie < 3:
        warnings.append(f"ORTHOGRAPHY_TIE_BELOW_THRESHOLD:{orth_tie}/4")

    passed = (id_tie == 4) and (brk_pass >= 7)
    summary = {
        "schema_version": "JC03_M2_QUALIFICATION_SUMMARY_PUBLIC_V1",
        "experiment_id": EXPERIMENT_ID,
        "model": model,
        "seed": seed,
        "dry_run": dry_run,
        "total_slots": len(all_recs),
        "tech_retries": total_tech_retries,
        "identical_tie_count": id_tie,
        "identical_total": len(id_recs),
        "identical_pass": id_tie == 4,
        "orthography_tie_count": orth_tie,
        "orthography_total": len(orth_recs),
        "orthography_pass": orth_tie >= 3,
        "broken_comprehension_pass_count": brk_pass,
        "broken_total": len(brk_recs),
        "broken_pass": brk_pass >= 7,
        "warnings": warnings,
        "qualification_passed": passed,
    }
    _write_json_lf(summary_path, summary)
    return summary


# ---------------------------------------------------------------------------
# Mode 4: eval (64 independent blind slots, ZERO assignment key access)
# ---------------------------------------------------------------------------


def build_eval_schedule(pair_ids: list[str], seed: int) -> list[dict[str, Any]]:
    """Build deterministic shuffled 32-prototype x AB/BA schedule with 16 AB-first / 16 BA-first."""
    rng = random.Random(seed)
    ordered = list(pair_ids)
    rng.shuffle(ordered)
    n = len(ordered)
    half = n // 2
    first_orders = ["AB"] * half + ["BA"] * (n - half)
    rng.shuffle(first_orders)

    schedule: list[dict[str, Any]] = []
    for proto_idx, (pid, first_ord) in enumerate(zip(ordered, first_orders), start=1):
        second_ord = "BA" if first_ord == "AB" else "AB"
        for step_ord in (first_ord, second_ord):
            schedule.append(
                {
                    "slot_index": len(schedule) + 1,
                    "prototype_rank": proto_idx,
                    "pair_id": pid,
                    "presentation_order": step_ord,
                    "slot_id": f"{pid}__{step_ord}",
                    "first_order_for_pair": first_ord,
                }
            )
    return schedule


def run_mode_eval(
    out_root: pathlib.Path,
    model: str = DEFAULT_MODEL,
    seed: int = DEFAULT_SEED,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_output_tokens: int = DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
    dry_run: bool = False,
    api_fn: Any = None,
) -> dict[str, Any]:
    """Run 64 independent blind Gemini slots reading ONLY PUBLIC_BLIND/blind_pack_m2.json."""
    zones = prepare_three_zones(out_root)
    pack_path = zones["PUBLIC_BLIND"] / "blind_pack_m2.json"
    if not pack_path.is_file():
        raise ManzaiM2GuardError(f"BLIND_PACK_NOT_FOUND:{pack_path}")

    # Strictly read ONLY PUBLIC_BLIND/blind_pack_m2.json (NEVER touch assignment_key_private.json)
    pack_doc = json.loads(pack_path.read_text(encoding="utf-8"))
    leak_ok, leak_errs = validate_public_blind_zero_leak(pack_doc=pack_doc)
    if not leak_ok:
        raise ManzaiM2GuardError(f"BLIND_PACK_LEAK_GUARD_FAILED:{leak_errs}")

    pairs = pack_doc["pairs"]
    pair_by_id = {p["pair_id"]: p for p in pairs}
    schedule = build_eval_schedule([p["pair_id"] for p in pairs], seed=seed)
    base_cap = len(schedule)

    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    eval_log_path = zones["PRIVATE_KEY"] / "eval_log_gemini_private.jsonl"

    existing = _read_jsonl(eval_log_path)
    done_slots = {r["slot_id"] for r in existing if isinstance(r.get("slot_id"), str)}
    total_tech_retries = 0

    for item in schedule:
        sid = item["slot_id"]
        if sid in done_slots:
            continue
        pair = pair_by_id[item["pair_id"]]
        if item["presentation_order"] == "AB":
            s_a, s_b = pair["script_A"], pair["script_B"]
        else:
            s_a, s_b = pair["script_B"], pair["script_A"]

        prompt = _build_m2_eval_prompt(item["pair_id"], s_a, s_b)

        def _invoke() -> dict[str, Any]:
            if api_fn is not None:
                res_raw = api_fn("eval", sid, prompt, model, item)
            elif dry_run:
                res_raw = _mock_m2_eval_call(item["pair_id"], s_a, s_b, model)
            else:
                res_raw = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3)
            res_raw["parsed"] = _validate_eval_payload(res_raw.get("parsed"))
            return res_raw

        res, retries = _call_with_bounded_tech_retries(
            budget_path=budget_path,
            mode="eval",
            slot_id=sid,
            model=model,
            base_cap=base_cap,
            call_fn=_invoke,
            budget_pool="base",
            max_tech_retries=max_tech_retries,
        )
        total_tech_retries += retries
        rec = {
            "slot_id": sid,
            "slot_index": item["slot_index"],
            "pair_id": item["pair_id"],
            "presentation_order": item["presentation_order"],
            "first_order_for_pair": item["first_order_for_pair"],
            "model_requested": res["model_requested"],
            "model_version": res["model_version"],
            "finish_reason": res["finish_reason"],
            "usage_metadata": res["usage_metadata"],
            "result": res["parsed"],
        }
        _append_jsonl_lf(eval_log_path, rec)
        done_slots.add(sid)

    # Technical completeness ONLY (zero preference/condition leakage to stdout)
    return {
        "status": "PASS",
        "mode": "eval",
        "model": model,
        "seed": seed,
        "dry_run": dry_run,
        "completed_slots": len(done_slots),
        "expected_slots": base_cap,
        "ab_first_prototypes": sum(1 for x in schedule if x["presentation_order"] == "AB" and x["first_order_for_pair"] == "AB"),
        "ba_first_prototypes": sum(1 for x in schedule if x["presentation_order"] == "BA" and x["first_order_for_pair"] == "BA"),
        "tech_retries": total_tech_retries,
        "log_path": str(eval_log_path),
    }


# ---------------------------------------------------------------------------
# Mode 5: analyze (all-at-once unblinding, exact sign-flip, bootstrap, Level 0-3)
# ---------------------------------------------------------------------------


def exact_sign_flip_p_two_sided(z_values: list[int]) -> dict[str, Any]:
    """Exact two-sided sign-flip test for integer z_i in {-2, -1, 0, +1, +2} using math.comb."""
    for z in z_values:
        if type(z) is not int or z not in (-2, -1, 0, 1, 2):
            raise ManzaiM2GuardError(f"INVALID_Z_FOR_EXACT_SIGN_FLIP:{z!r}")
    a = sum(1 for z in z_values if abs(z) == 1)
    b = sum(1 for z in z_values if abs(z) == 2)
    s_obs = sum(z_values)
    abs_obs = abs(s_obs)
    total_outcomes = 1 << (a + b)
    if a + b == 0:
        return {
            "a_abs1": 0,
            "b_abs2": 0,
            "observed_sum_z": 0,
            "extreme_outcomes": 1,
            "total_outcomes": 1,
            "p_two_sided": 1.0,
        }
    extreme = 0
    for k in range(a + 1):
        ways_a = math.comb(a, k)
        s_a = 2 * k - a
        for m in range(b + 1):
            s_val = s_a + 2 * (2 * m - b)
            if abs(s_val) >= abs_obs:
                extreme += ways_a * math.comb(b, m)
    return {
        "a_abs1": a,
        "b_abs2": b,
        "observed_sum_z": s_obs,
        "extreme_outcomes": extreme,
        "total_outcomes": total_outcomes,
        "p_two_sided": extreme / total_outcomes,
    }


def exact_sign_test_two_sided(z_values: list[int]) -> dict[str, Any]:
    """Exact two-sided binomial sign test on non-zero prototype scores z_i."""
    n_pos = sum(1 for z in z_values if z > 0)
    n_neg = sum(1 for z in z_values if z < 0)
    n_nz = n_pos + n_neg
    if n_nz == 0:
        return {"n_pos": 0, "n_neg": 0, "n_nonzero": 0, "p_two_sided": 1.0}
    k_min = min(n_pos, n_neg)
    tail = sum(math.comb(n_nz, k) for k in range(k_min + 1))
    p = min(1.0, 2.0 * tail / (1 << n_nz))
    return {"n_pos": n_pos, "n_neg": n_neg, "n_nonzero": n_nz, "p_two_sided": p}


def _bootstrap_ci_mean(
    values: list[float],
    reps: int,
    seed: int,
) -> dict[str, Any]:
    """Deterministic percentile 95% bootstrap CI for mean(values)."""
    n = len(values)
    if n == 0 or reps <= 0:
        return {"reps": reps, "seed": seed, "ci_low": None, "ci_high": None}
    rng = random.Random(seed)
    choices = rng.choices
    inv_n = 1.0 / n
    means = [sum(choices(values, k=n)) * inv_n for _ in range(reps)]
    means.sort()
    lo_idx = int(math.floor(0.025 * (reps - 1)))
    hi_idx = int(math.ceil(0.975 * (reps - 1)))
    return {
        "reps": reps,
        "seed": seed,
        "ci_low": means[lo_idx],
        "ci_high": means[hi_idx],
    }


def _stratified_bootstrap_ci_mean(
    strata_values: dict[str, list[float]],
    reps: int,
    seed: int,
) -> dict[str, Any]:
    """Deterministic stratified percentile 95% bootstrap CI across (engine, function) strata."""
    groups = [v for _, v in sorted(strata_values.items()) if v]
    total_n = sum(len(g) for g in groups)
    if total_n == 0 or reps <= 0:
        return {"reps": reps, "seed": seed, "ci_low": None, "ci_high": None}
    rng = random.Random(seed)
    choices = rng.choices
    inv_n = 1.0 / total_n
    means: list[float] = []
    for _ in range(reps):
        acc = 0.0
        for g in groups:
            acc += sum(choices(g, k=len(g)))
        means.append(acc * inv_n)
    means.sort()
    lo_idx = int(math.floor(0.025 * (reps - 1)))
    hi_idx = int(math.ceil(0.975 * (reps - 1)))
    return {
        "reps": reps,
        "seed": seed,
        "ci_low": means[lo_idx],
        "ci_high": means[hi_idx],
    }


def _bootstrap_ci_diff(
    vals_a: list[float],
    vals_b: list[float],
    reps: int,
    seed: int,
) -> dict[str, Any]:
    """Deterministic percentile 95% bootstrap CI for mean(vals_a) - mean(vals_b)."""
    na, nb = len(vals_a), len(vals_b)
    if na == 0 or nb == 0 or reps <= 0:
        return {"reps": reps, "seed": seed, "ci_low": None, "ci_high": None}
    rng = random.Random(seed)
    choices = rng.choices
    inv_a = 1.0 / na
    inv_b = 1.0 / nb
    diffs = [sum(choices(vals_a, k=na)) * inv_a - sum(choices(vals_b, k=nb)) * inv_b for _ in range(reps)]
    diffs.sort()
    lo_idx = int(math.floor(0.025 * (reps - 1)))
    hi_idx = int(math.ceil(0.975 * (reps - 1)))
    return {
        "reps": reps,
        "seed": seed,
        "ci_low": diffs[lo_idx],
        "ci_high": diffs[hi_idx],
    }


def _classify_ab_ba_state(y_ab: int, y_ba: int) -> str:
    pair = sorted((y_ab, y_ba), reverse=True)
    if pair == [1, 1]:
        return "M1/M1"
    if pair == [1, 0]:
        return "M1/TIE"
    if pair == [1, -1]:
        return "M1/M0"
    if pair == [0, 0]:
        return "TIE/TIE"
    if pair == [0, -1]:
        return "M0/TIE"
    return "M0/M0"


def _map_slot_to_condition_metrics(
    slot_result: dict[str, Any],
    presentation_order: str,
    a_condition: str,
    b_condition: str,
) -> dict[str, Any]:
    """Map raw A/B judgment in AB or BA presentation back to M1/M0 condition space."""
    if presentation_order == "AB":
        shown_a_cond, shown_b_cond = a_condition, b_condition
    else:
        shown_a_cond, shown_b_cond = b_condition, a_condition

    pref = slot_result["preference"]
    if pref == "A":
        chosen = shown_a_cond
    elif pref == "B":
        chosen = shown_b_cond
    elif pref == "TIE":
        chosen = "TIE"
    else:
        chosen = "UNABLE_TO_JUDGE"

    y = 1 if chosen == "M1" else (-1 if chosen == "M0" else 0)

    def _cond_diff(axis: str) -> float:
        va = float(slot_result[f"{axis}_A"])
        vb = float(slot_result[f"{axis}_B"])
        return (va - vb) if shown_a_cond == "M1" else (vb - va)

    return {
        "raw_preference": pref,
        "chosen_condition": chosen,
        "y": y,
        "comprehension_diff": _cond_diff("comprehension"),
        "naturalness_diff": _cond_diff("naturalness"),
        "peak_strength_diff": _cond_diff("peak_strength"),
    }


def _analyze_evaluator_records(
    records: list[dict[str, Any]],
    key_entries: dict[str, dict[str, Any]],
    bootstrap_reps: int,
    seed: int,
    constraint_violations: int,
) -> dict[str, Any]:
    """Compute complete M2 statistical suite for one evaluator's 64 slots."""
    expected_pairs = sorted(key_entries.keys())
    expected_slots = {(pid, ord_) for pid in expected_pairs for ord_ in ("AB", "BA")}

    by_slot: dict[tuple[str, str], dict[str, Any]] = {}
    for rec in records:
        pid = rec.get("pair_id")
        ord_ = rec.get("presentation_order")
        if (pid, ord_) in by_slot:
            raise ManzaiM2GuardError(f"DUPLICATE_EVAL_SLOT:{pid}:{ord_}")
        by_slot[(pid, ord_)] = rec

    missing = expected_slots - set(by_slot.keys())
    if missing:
        raise ManzaiM2GuardError(
            f"UNBLINDING_GUARD_INCOMPLETE_SLOTS:completed={len(by_slot)}/{len(expected_slots)},missing_sample={sorted(missing)[:5]}"
        )

    proto_rows: list[dict[str, Any]] = []
    state_counts: dict[str, int] = {
        "M1/M1": 0,
        "M1/TIE": 0,
        "M1/M0": 0,
        "TIE/TIE": 0,
        "M0/TIE": 0,
        "M0/M0": 0,
    }
    choice_counts = {"M1": 0, "M0": 0, "TIE": 0, "UNABLE_TO_JUDGE": 0}
    non_tie_total = 0
    non_tie_a_count = 0

    for pid in expected_pairs:
        kinfo = key_entries[pid]
        ab_rec = by_slot[(pid, "AB")]
        ba_rec = by_slot[(pid, "BA")]
        m_ab = _map_slot_to_condition_metrics(
            ab_rec["result"], "AB", kinfo["A_condition"], kinfo["B_condition"]
        )
        m_ba = _map_slot_to_condition_metrics(
            ba_rec["result"], "BA", kinfo["A_condition"], kinfo["B_condition"]
        )
        for m in (m_ab, m_ba):
            choice_counts[m["chosen_condition"]] += 1
            if m["raw_preference"] in ("A", "B"):
                non_tie_total += 1
                if m["raw_preference"] == "A":
                    non_tie_a_count += 1

        z_i = m_ab["y"] + m_ba["y"]
        d_i = z_i / 2.0
        st_label = _classify_ab_ba_state(m_ab["y"], m_ba["y"])
        state_counts[st_label] += 1
        consistent = m_ab["y"] == m_ba["y"]

        proto_rows.append(
            {
                "pair_id": pid,
                "prototype_id": kinfo["prototype_id"],
                "engine_primary": kinfo["engine_primary"],
                "explanation_function": kinfo["explanation_function"],
                "y_AB": m_ab["y"],
                "y_BA": m_ba["y"],
                "z_i": z_i,
                "D_i": d_i,
                "ab_ba_state": st_label,
                "position_consistent": consistent,
                "comprehension_diff": (m_ab["comprehension_diff"] + m_ba["comprehension_diff"]) / 2.0,
                "naturalness_diff": (m_ab["naturalness_diff"] + m_ba["naturalness_diff"]) / 2.0,
                "peak_strength_diff": (m_ab["peak_strength_diff"] + m_ba["peak_strength_diff"]) / 2.0,
            }
        )

    n_proto = len(proto_rows)
    n_slots = n_proto * 2
    d_vals = [r["D_i"] for r in proto_rows]
    z_vals = [r["z_i"] for r in proto_rows]
    delta_pref = sum(d_vals) / n_proto
    sign_flip = exact_sign_flip_p_two_sided(z_vals)
    sign_test = exact_sign_test_two_sided(z_vals)
    boot_proto = _bootstrap_ci_mean(d_vals, reps=bootstrap_reps, seed=seed)

    strata_map: dict[str, list[float]] = collections.defaultdict(list)
    for r in proto_rows:
        strata_map[f"{r['engine_primary']}_{r['explanation_function']}"].append(r["D_i"])
    boot_strat = _stratified_bootstrap_ci_mean(strata_map, reps=bootstrap_reps, seed=seed + 1)

    # R vs F decomposition
    r_rows = [r for r in proto_rows if r["explanation_function"] == "R"]
    f_rows = [r for r in proto_rows if r["explanation_function"] == "F"]
    delta_r = sum(r["D_i"] for r in r_rows) / len(r_rows) if r_rows else 0.0
    delta_f = sum(r["D_i"] for r in f_rows) / len(f_rows) if f_rows else 0.0
    interaction_rf = delta_r - delta_f
    rf_decomposition = {
        "n_R": len(r_rows),
        "n_F": len(f_rows),
        "Delta_R": delta_r,
        "Delta_F": delta_f,
        "Interaction_RF": interaction_rf,
        "R_exact_sign_flip": exact_sign_flip_p_two_sided([r["z_i"] for r in r_rows]),
        "F_exact_sign_flip": exact_sign_flip_p_two_sided([r["z_i"] for r in f_rows]),
        "Interaction_RF_bootstrap_ci": _bootstrap_ci_diff(
            [r["D_i"] for r in r_rows],
            [r["D_i"] for r in f_rows],
            reps=bootstrap_reps,
            seed=seed + 2,
        ),
    }

    # Engine-stratified breakdown
    engine_breakdown: dict[str, dict[str, Any]] = {}
    for eng in ENGINES:
        erows = [r for r in proto_rows if r["engine_primary"] == eng]
        if erows:
            engine_breakdown[eng] = {
                "n": len(erows),
                "Delta_pref": sum(r["D_i"] for r in erows) / len(erows),
                "comprehension_diff_mean": sum(r["comprehension_diff"] for r in erows) / len(erows),
                "naturalness_diff_mean": sum(r["naturalness_diff"] for r in erows) / len(erows),
                "peak_strength_diff_mean": sum(r["peak_strength_diff"] for r in erows) / len(erows),
            }

    # Consistency, A-side bias, secondary axes, LOPO
    pos_cons_count = sum(1 for r in proto_rows if r["position_consistent"])
    pos_cons_rate = pos_cons_count / n_proto
    non_tie_a_rate = (non_tie_a_count / non_tie_total) if non_tie_total > 0 else None
    comp_diff_mean = sum(r["comprehension_diff"] for r in proto_rows) / n_proto
    nat_diff_mean = sum(r["naturalness_diff"] for r in proto_rows) / n_proto
    peak_diff_mean = sum(r["peak_strength_diff"] for r in proto_rows) / n_proto

    lopo_vals = [
        (sum(d_vals) - d_vals[i]) / (n_proto - 1) for i in range(n_proto)
    ] if n_proto > 1 else [delta_pref]
    lopo_min = min(lopo_vals)
    lopo_max = max(lopo_vals)

    # Level 0-3 verdict
    l2_checks = {
        "delta_pref_ge_0_25": delta_pref >= 0.25,
        "position_consistency_ge_26_of_32": pos_cons_count >= 26,
        "non_tie_a_side_in_0_40_to_0_60": (non_tie_a_rate is not None) and (0.40 <= non_tie_a_rate <= 0.60),
        "comprehension_diff_ge_neg_0_50": comp_diff_mean >= -0.50,
        "lopo_min_gt_0": lopo_min > 0.0,
        "constraint_violations_eq_0": constraint_violations == 0,
    }
    level2_ok = all(l2_checks.values())
    level3_ok = level2_ok and (sign_flip["p_two_sided"] < 0.05)
    if level3_ok:
        level = "Level 3"
    elif level2_ok:
        level = "Level 2"
    elif delta_pref > 0.0 and constraint_violations == 0:
        level = "Level 1"
    else:
        level = "Level 0"

    return {
        "n_prototypes": n_proto,
        "n_slots": n_slots,
        "overall": {
            "Delta_pref": delta_pref,
            "exact_sign_flip": sign_flip,
            "exact_sign_test": sign_test,
            "bootstrap_ci_prototype": boot_proto,
            "bootstrap_ci_stratified": boot_strat,
            "selection_rates": {
                "M1_rate": choice_counts["M1"] / n_slots,
                "M0_rate": choice_counts["M0"] / n_slots,
                "TIE_rate": choice_counts["TIE"] / n_slots,
                "UNABLE_TO_JUDGE_rate": choice_counts["UNABLE_TO_JUDGE"] / n_slots,
                "counts": choice_counts,
            },
            "secondary_axes_diff_mean": {
                "comprehension": comp_diff_mean,
                "naturalness": nat_diff_mean,
                "peak_strength": peak_diff_mean,
            },
        },
        "rf_decomposition": rf_decomposition,
        "engine_breakdown": engine_breakdown,
        "position_and_robustness": {
            "ab_ba_6state_counts": state_counts,
            "position_consistency_count": pos_cons_count,
            "position_consistency_total": n_proto,
            "position_consistency_rate": pos_cons_rate,
            "non_tie_a_side_count": non_tie_a_count,
            "non_tie_total": non_tie_total,
            "non_tie_a_side_rate": non_tie_a_rate,
            "lopo_min_Delta_pref": lopo_min,
            "lopo_max_Delta_pref": lopo_max,
        },
        "verdict": {
            "level": level,
            "level2_checks": l2_checks,
            "level3_p_lt_0_05": sign_flip["p_two_sided"] < 0.05,
            "constraint_violations": constraint_violations,
        },
        "per_prototype": proto_rows,
    }


def _load_chatgpt_split_json(path: pathlib.Path, expected_order: str) -> list[dict[str, Any]]:
    """Load one ChatGPT external blind evaluation JSON file (AB-only or BA-only)."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        items = raw.get("evaluations") or raw.get("results") or raw.get("items") or []
    else:
        raise ManzaiM2GuardError(f"INVALID_CHATGPT_JSON_ROOT:{path}")

    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("pair_id") or "").strip()
        ord_ = str(item.get("presentation_order") or expected_order).strip().upper()
        if ord_ != expected_order:
            raise ManzaiM2GuardError(
                f"CHATGPT_ORDER_MISMATCH:{path}:{pid}:expected={expected_order},got={ord_}"
            )
        validated = _validate_eval_payload(item)
        out.append(
            {
                "slot_id": f"{pid}__{ord_}",
                "pair_id": pid,
                "presentation_order": ord_,
                "result": validated,
            }
        )
    return out


def _compute_cross_family_agreement(
    gemini_proto: list[dict[str, Any]],
    chatgpt_proto: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute prototype-level directional agreement between Gemini and ChatGPT."""
    cg_by_pid = {r["pair_id"]: r for r in chatgpt_proto}
    n_total = 0
    exact_sign_agree = 0
    nonzero_both = 0
    nonzero_agree = 0

    def _sgn(x: float) -> int:
        return 1 if x > 0 else (-1 if x < 0 else 0)

    for g in gemini_proto:
        pid = g["pair_id"]
        c = cg_by_pid.get(pid)
        if c is None:
            continue
        n_total += 1
        sg, sc = _sgn(g["D_i"]), _sgn(c["D_i"])
        if sg == sc:
            exact_sign_agree += 1
        if sg != 0 and sc != 0:
            nonzero_both += 1
            if sg == sc:
                nonzero_agree += 1

    return {
        "n_paired_prototypes": n_total,
        "exact_directional_agreement_count": exact_sign_agree,
        "exact_directional_agreement_rate": (exact_sign_agree / n_total) if n_total else None,
        "nonzero_both_count": nonzero_both,
        "nonzero_directional_agreement_count": nonzero_agree,
        "nonzero_directional_agreement_rate": (nonzero_agree / nonzero_both) if nonzero_both else None,
    }


def _render_public_report_md(analysis: dict[str, Any]) -> str:
    """Render PUBLIC_BLIND/m2_final_report_public.md (zero script dialogue text)."""
    gem = analysis["gemini"]
    ov = gem["overall"]
    rf = gem["rf_decomposition"]
    pr = gem["position_and_robustness"]
    vd = gem["verdict"]
    sel = ov["selection_rates"]
    sec = ov["secondary_axes_diff_mean"]

    lines = [
        "# JCREATIVE_03 Manzai M2 Final Analysis Report (Public / Zero Script Text)",
        "",
        f"- **Experiment ID**: `{analysis['experiment_id']}`",
        f"- **Verdict**: **{vd['level']}** (Constraint violations: `{vd['constraint_violations']}`)",
        "",
        "## 1. Gemini Primary Results (32 Prototypes / 64 Slots)",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Delta_pref | `{ov['Delta_pref']:+.4f}` |",
        f"| Exact Sign-Flip p (two-sided) | `{ov['exact_sign_flip']['p_two_sided']:.6g}` (a={ov['exact_sign_flip']['a_abs1']}, b={ov['exact_sign_flip']['b_abs2']}, sum_z={ov['exact_sign_flip']['observed_sum_z']}) |",
        f"| Exact Sign Test p (two-sided) | `{ov['exact_sign_test']['p_two_sided']:.6g}` (+{ov['exact_sign_test']['n_pos']} / -{ov['exact_sign_test']['n_neg']}) |",
        f"| Prototype Bootstrap 95% CI | `[{ov['bootstrap_ci_prototype']['ci_low']:+.4f}, {ov['bootstrap_ci_prototype']['ci_high']:+.4f}]` (reps={ov['bootstrap_ci_prototype']['reps']}) |",
        f"| Stratified Bootstrap 95% CI | `[{ov['bootstrap_ci_stratified']['ci_low']:+.4f}, {ov['bootstrap_ci_stratified']['ci_high']:+.4f}]` (reps={ov['bootstrap_ci_stratified']['reps']}) |",
        f"| Selection Rates (M1 / M0 / TIE / UTJ) | `{sel['M1_rate']:.3f} / {sel['M0_rate']:.3f} / {sel['TIE_rate']:.3f} / {sel['UNABLE_TO_JUDGE_rate']:.3f}` |",
        f"| Position Consistency | `{pr['position_consistency_count']}/{pr['position_consistency_total']}` (`{pr['position_consistency_rate']:.3f}`) |",
        f"| Non-TIE A-side Rate | `{pr['non_tie_a_side_rate']:.3f}` ({pr['non_tie_a_side_count']}/{pr['non_tie_total']}) |" if pr["non_tie_a_side_rate"] is not None else "| Non-TIE A-side Rate | `N/A` |",
        f"| LOPO Delta_pref [min, max] | `[{pr['lopo_min_Delta_pref']:+.4f}, {pr['lopo_max_Delta_pref']:+.4f}]` |",
        f"| Secondary Mean Diffs (Comp / Nat / Peak) | `{sec['comprehension']:+.3f} / {sec['naturalness']:+.3f} / {sec['peak_strength']:+.3f}` |",
        "",
        "## 2. Explanation Function Decomposition (R vs F)",
        "",
        "| Stratum | N | Delta | Exact Sign-Flip p |",
        "| --- | --- | --- | --- |",
        f"| R (Redundant) | {rf['n_R']} | `{rf['Delta_R']:+.4f}` | `{rf['R_exact_sign_flip']['p_two_sided']:.6g}` |",
        f"| F (Functional) | {rf['n_F']} | `{rf['Delta_F']:+.4f}` | `{rf['F_exact_sign_flip']['p_two_sided']:.6g}` |",
        f"| Interaction (R - F) | - | `{rf['Interaction_RF']:+.4f}` | Bootstrap 95% CI: `[{rf['Interaction_RF_bootstrap_ci']['ci_low']:+.4f}, {rf['Interaction_RF_bootstrap_ci']['ci_high']:+.4f}]` |",
        "",
        "## 3. Engine-Stratified Breakdown (E1-E4)",
        "",
        "| Engine | N | Delta_pref | Comp Diff | Nat Diff | Peak Diff |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for eng in ENGINES:
        eb = gem["engine_breakdown"].get(eng)
        if eb:
            lines.append(
                f"| {eng} | {eb['n']} | `{eb['Delta_pref']:+.4f}` | `{eb['comprehension_diff_mean']:+.3f}` | `{eb['naturalness_diff_mean']:+.3f}` | `{eb['peak_strength_diff_mean']:+.3f}` |"
            )

    lines.extend(
        [
            "",
            "## 4. AB/BA 6-State Breakdown",
            "",
            "| State | Count |",
            "| --- | --- |",
        ]
    )
    for st_key in ("M1/M1", "M1/TIE", "M1/M0", "TIE/TIE", "M0/TIE", "M0/M0"):
        lines.append(f"| {st_key} | {pr['ab_ba_6state_counts'][st_key]} |")

    if analysis.get("chatgpt") is not None:
        cg = analysis["chatgpt"]
        cf = analysis["cross_family_agreement"]
        lines.extend(
            [
                "",
                "## 5. Cross-Family Replication (ChatGPT AB/BA 2-File)",
                "",
                "| Metric | Value |",
                "| --- | --- |",
                f"| ChatGPT Delta_pref | `{cg['overall']['Delta_pref']:+.4f}` |",
                f"| ChatGPT Exact Sign-Flip p | `{cg['overall']['exact_sign_flip']['p_two_sided']:.6g}` |",
                f"| ChatGPT Verdict | `{cg['verdict']['level']}` |",
                f"| ChatGPT Delta_R / Delta_F / Interaction_RF | `{cg['rf_decomposition']['Delta_R']:+.4f} / {cg['rf_decomposition']['Delta_F']:+.4f} / {cg['rf_decomposition']['Interaction_RF']:+.4f}` |",
                f"| Cross-Family Exact Directional Agreement | `{cf['exact_directional_agreement_count']}/{cf['n_paired_prototypes']}` (`{cf['exact_directional_agreement_rate']:.3f}`) |",
                f"| Cross-Family Non-Zero Directional Agreement | `{cf['nonzero_directional_agreement_count']}/{cf['nonzero_both_count']}` |"
                + (f" (`{cf['nonzero_directional_agreement_rate']:.3f}`)" if cf["nonzero_directional_agreement_rate"] is not None else ""),
            ]
        )

    lines.append("")
    return "\n".join(lines)


def run_mode_analyze(
    out_root: pathlib.Path,
    bootstrap_reps: int = DEFAULT_BOOTSTRAP_REPS,
    seed: int = DEFAULT_SEED,
    chatgpt_ab_json: pathlib.Path | None = None,
    chatgpt_ba_json: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Unblind all 64 slots at once and generate statistical analysis + public report."""
    zones = prepare_three_zones(out_root)
    key_path = zones["PRIVATE_KEY"] / "assignment_key_private.json"
    eval_log_path = zones["PRIVATE_KEY"] / "eval_log_gemini_private.jsonl"
    audit_path = zones["PRIVATE_SOURCE"] / "generation_audit.json"

    if not key_path.is_file():
        raise ManzaiM2GuardError(f"ASSIGNMENT_KEY_NOT_FOUND:{key_path}")
    if not eval_log_path.is_file():
        raise ManzaiM2GuardError(f"EVAL_LOG_NOT_FOUND:{eval_log_path}")

    key_doc = json.loads(key_path.read_text(encoding="utf-8"))
    key_entries = key_doc["entries"]
    gemini_records = _read_jsonl(eval_log_path)

    constraint_violations = 0
    if audit_path.is_file():
        audit_doc = json.loads(audit_path.read_text(encoding="utf-8"))
        constraint_violations = int(audit_doc.get("final_constraint_violations", 0))

    gemini_stats = _analyze_evaluator_records(
        records=gemini_records,
        key_entries=key_entries,
        bootstrap_reps=bootstrap_reps,
        seed=seed,
        constraint_violations=constraint_violations,
    )

    chatgpt_stats = None
    cross_family = None
    if chatgpt_ab_json is not None or chatgpt_ba_json is not None:
        if chatgpt_ab_json is None or chatgpt_ba_json is None:
            raise ManzaiM2GuardError("CHATGPT_REQUIRES_BOTH_AB_AND_BA_JSON")
        ab_recs = _load_chatgpt_split_json(chatgpt_ab_json, "AB")
        ba_recs = _load_chatgpt_split_json(chatgpt_ba_json, "BA")
        chatgpt_stats = _analyze_evaluator_records(
            records=ab_recs + ba_recs,
            key_entries=key_entries,
            bootstrap_reps=bootstrap_reps,
            seed=seed + 100,
            constraint_violations=constraint_violations,
        )
        cross_family = _compute_cross_family_agreement(
            gemini_stats["per_prototype"], chatgpt_stats["per_prototype"]
        )

    analysis_doc = {
        "schema_version": "JC03_M2_ANALYSIS_PRIVATE_V1",
        "experiment_id": EXPERIMENT_ID,
        "seed": seed,
        "bootstrap_reps": bootstrap_reps,
        "gemini": gemini_stats,
        "chatgpt": chatgpt_stats,
        "cross_family_agreement": cross_family,
    }

    analysis_path = zones["PRIVATE_KEY"] / "m2_analysis_private.json"
    report_path = zones["PUBLIC_BLIND"] / "m2_final_report_public.md"
    analysis_sha = _write_json_lf(analysis_path, analysis_doc)
    report_md = _render_public_report_md(analysis_doc)
    report_sha = _write_text_lf(report_path, report_md)

    return {
        "status": "PASS",
        "mode": "analyze",
        "gemini_verdict": gemini_stats["verdict"]["level"],
        "gemini_Delta_pref": gemini_stats["overall"]["Delta_pref"],
        "gemini_p_exact_two_sided": gemini_stats["overall"]["exact_sign_flip"]["p_two_sided"],
        "chatgpt_verdict": chatgpt_stats["verdict"]["level"] if chatgpt_stats else None,
        "analysis_path": str(analysis_path),
        "analysis_sha256": analysis_sha,
        "report_path": str(report_path),
        "report_sha256": report_sha,
    }


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="JCREATIVE_03 Manzai M2 Explicitness-Function Boundary Pipeline"
    )
    p.add_argument(
        "--mode",
        required=True,
        choices=("gen-blueprints", "gen-stimuli", "qualify", "eval", "analyze"),
    )
    p.add_argument("--out-root", required=True, type=pathlib.Path)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--max-bp-retries", type=int, default=DEFAULT_MAX_BP_RETRIES)
    p.add_argument("--max-repair-budget", type=int, default=DEFAULT_MAX_REPAIR_BUDGET)
    p.add_argument("--max-tech-retries", type=int, default=DEFAULT_MAX_TECH_RETRIES)
    p.add_argument("--max-output-tokens", type=int, default=None)
    p.add_argument("--pilot-themes-json", type=pathlib.Path, default=None)
    p.add_argument("--bootstrap-reps", type=int, default=DEFAULT_BOOTSTRAP_REPS)
    p.add_argument("--chatgpt-ab-json", type=pathlib.Path, default=None)
    p.add_argument("--chatgpt-ba-json", type=pathlib.Path, default=None)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.mode == "gen-blueprints":
        res = run_mode_gen_blueprints(
            out_root=args.out_root,
            model=args.model,
            seed=args.seed,
            dry_run=args.dry_run,
            max_bp_retries=args.max_bp_retries,
            max_tech_retries=args.max_tech_retries,
            max_output_tokens=args.max_output_tokens or DEFAULT_GEN_MAX_OUTPUT_TOKENS,
            pilot_themes_path=args.pilot_themes_json,
        )
    elif args.mode == "gen-stimuli":
        res = run_mode_gen_stimuli(
            out_root=args.out_root,
            model=args.model,
            seed=args.seed,
            max_repair_budget=args.max_repair_budget,
            max_tech_retries=args.max_tech_retries,
            max_output_tokens=args.max_output_tokens or DEFAULT_GEN_MAX_OUTPUT_TOKENS,
            dry_run=args.dry_run,
        )
    elif args.mode == "qualify":
        res = run_mode_qualify(
            out_root=args.out_root,
            model=args.model,
            seed=args.seed,
            dry_run=args.dry_run,
            max_tech_retries=args.max_tech_retries,
            max_output_tokens=args.max_output_tokens or DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
        )
    elif args.mode == "eval":
        res = run_mode_eval(
            out_root=args.out_root,
            model=args.model,
            seed=args.seed,
            max_tech_retries=args.max_tech_retries,
            max_output_tokens=args.max_output_tokens or DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
            dry_run=args.dry_run,
        )
    else:
        res = run_mode_analyze(
            out_root=args.out_root,
            bootstrap_reps=args.bootstrap_reps,
            seed=args.seed,
            chatgpt_ab_json=args.chatgpt_ab_json,
            chatgpt_ba_json=args.chatgpt_ba_json,
        )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
