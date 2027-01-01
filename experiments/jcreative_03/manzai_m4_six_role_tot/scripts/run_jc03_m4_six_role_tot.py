#!/usr/bin/env python3
"""JCREATIVE_03 Layer 2/3 Manzai M4 Six-Role ToT Revision Pipeline.

Experiment ID: JC03_M4_SIX_ROLE_TOT_MANZAI_V1
Audit Spec   : INDEPENDENT-JC03-LAYER23-MANZAI-M4-DESIGN-AUDIT-V1

Subcommands (--mode):
  gen-blueprints : Generate 36 prototypes (32 primary [4 engines x 4 opportunities x 2]
                   + 4 reserves [1/engine & 1/opportunity]) with progressive JSONL resume
                   and deterministic pre-fixed 16-prototype diag subset (Block A 8 + Block B 8).
  gen-revisions  : Static G3/G5 prompt parity audit, independent G0/G3/G5 revision generation
                   (6 balanced order permutations), strict validate_m4_revision with bounded
                   repair/reserve switch, and 3-zone blind lock + ChatGPT AB/BA 2-file MD packs.
  eval-core      : 128 independent blind Gemini slots (G3 vs G5: 64 + G3 vs G0: 64), zero key access.
  eval-diag      : Budget-gated G5 vs G0 diagnostic (16 / 8 / 0 prototypes) using ONLY budget count.
  analyze        : All-at-once unblinding (128-slot guard), exact sign-flip (math.comb), fixed
                   gatekeeping + Holm, two-sided symmetric Level 0-3 verdict, homogenization /
                   Levenshtein / candidate diversity / compute audit, 10 JSONs + public MD report.
"""

from __future__ import annotations

import argparse
import collections
import errno
import hashlib
import itertools
import json
import math
import os
import pathlib
import random
import re
import statistics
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

EXPERIMENT_ID = "JC03_M4_SIX_ROLE_TOT_MANZAI_V1"
DEFAULT_MODEL = "gemini-4-helium"
DEFAULT_SEED = 20270101
DEFAULT_MAX_BP_RETRIES = 12
MAX_BP_REGENS_PER_PROTOTYPE = 3
DEFAULT_MAX_REPAIR_BUDGET = 12
DEFAULT_MAX_TECH_RETRIES = 8
HARD_MAX_TECH_RETRIES = 8
DEFAULT_MAX_BUDGET_TOTAL = 300
DEFAULT_GEN_MAX_OUTPUT_TOKENS = 24576
DEFAULT_EVAL_MAX_OUTPUT_TOKENS = 8192
DEFAULT_BOOTSTRAP_REPS = 100000

ENGINES = ("E1", "E2", "E3", "E4")
ENGINE_LABELS = {
    "E1": "対立・応酬",
    "E2": "共鳴・持続",
    "E3": "間・不条理",
    "E4": "システム・憑依",
}
REVISION_OPPORTUNITIES = ("O1", "O2", "O3", "O4")
OPPORTUNITY_LABELS = {
    "O1": "展開更新",
    "O2": "人物固有性",
    "O3": "言語表現",
    "O4": "局所接続",
}

VIEWS_ORDER_CANONICAL = ("V1", "V2", "V3", "V4", "V5", "V6")
SHARED_VIEW_DEFS = {
    "V1": {
        "stance": "攻め",
        "g3_role": "Expert A",
        "focus": "展開・意外性",
        "desc": "会話の展開に新鮮な広がりや予想外の角度が生まれているか",
    },
    "V2": {
        "stance": "守り",
        "g3_role": "Assistant A",
        "focus": "意味・因果",
        "desc": "前提・状況・因果関係に無理や破綻が生じていないか",
    },
    "V3": {
        "stance": "攻め",
        "g3_role": "Expert B",
        "focus": "人物・掛け合い",
        "desc": "AとBそれぞれの人物像や掛け合いの勢いが際立っているか",
    },
    "V4": {
        "stance": "守り",
        "g3_role": "Assistant B",
        "focus": "会話・一貫性",
        "desc": "前後の発話との自然な繋がりや口調の一貫性が保たれているか",
    },
    "V5": {
        "stance": "攻め",
        "g3_role": "Expert C",
        "focus": "笑いの強度・印象",
        "desc": "言い回しや切り返しに強い笑い・印象的なキレがあるか",
    },
    "V6": {
        "stance": "守り",
        "g3_role": "Assistant C",
        "focus": "全体構成・副作用",
        "desc": "局所編集が後半の流れや固定オチの効きを損なっていないか",
    },
}

CANDIDATE_IDS = ("C1", "C2", "C3")
SELECTION_TYPES = ("SINGLE", "MERGE", "UNCHANGED")
CONDITIONS = ("G0", "G3", "G5")
CONDITION_PERMS = list(itertools.permutations(CONDITIONS))

MIN_TURNS = 18
MAX_TURNS = 26
MIN_TOTAL_CHARS = 500
MAX_TOTAL_CHARS = 800
REQUIRED_EDITABLE_TURNS = 6
TOTAL_CHAR_MIN_RATIO = 0.975
TOTAL_CHAR_MAX_RATIO = 1.025
EDITABLE_CHAR_MIN_RATIO = 0.90
EDITABLE_CHAR_MAX_RATIO = 1.10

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

PROMPT_FORBIDDEN_WORDS = (
    "説明を削れ",
    "説明抑制",
    "言い尽くさない",
    "ツッコミを短く",
    "M2",
    "全員が納得",
    "全会一致",
    "6人ToTの有効性",
    "M-1審査員",
)

DIALOGUE_FORBIDDEN_WORDS = (
    "G0",
    "G3",
    "G5",
    "M0",
    "M1",
    "M2",
    "説明抑制",
    "ボケ",
    "ツッコミ",
    "伏線",
    "回収",
)

PUBLIC_BLIND_FORBIDDEN_TOKENS = (
    "G0",
    "G3",
    "G5",
    "Expert A",
    "Expert B",
    "Expert C",
    "Assistant A",
    "Assistant B",
    "Assistant C",
    "6人ToT",
    "candidate_edits",
    "candidate_ratings",
    "selection_type",
    "説明を削れ",
    "説明抑制",
    "M2",
    "assignment_key",
    "PRIVATE_KEY",
    "PRIVATE_SOURCE",
    "prototype_id",
    "JC03_M4_",
    "premise_family_id",
    "engine_primary",
    "revision_opportunity",
    "研究仮説",
)

EXPLANATION_PROXY_DICT = (
    "つまり",
    "だから",
    "要するに",
    "というのは",
    "なぜなら",
    "ってことは",
    "要は",
    "結局",
    "言ってるだろ",
    "説明すると",
)

COMPUTE_WARNING_BANDS = {
    "input_tokens": (0.95, 1.05),
    "output_tokens": (0.85, 1.15),
    "thinking_tokens": (0.80, 1.20),
    "total_tokens": (0.85, 1.15),
}

DEFAULT_FORBIDDEN_THEMES = frozenset(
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


class ManzaiM4GuardError(RuntimeError):
    """Raised on prompt parity, constraint, blind-leak, budget, or unblinding violations."""


class ManzaiM4TransientApiError(RuntimeError):
    """Raised on transient/empty/malformed API responses eligible for bounded tech retries."""


# ---------------------------------------------------------------------------
# I/O & OS-Locked Budget Utilities
# ---------------------------------------------------------------------------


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
                raise ManzaiM4GuardError(f"BUDGET_LOCK_BUSY:{path}") from exc
            raise ManzaiM4GuardError(f"BUDGET_LOCK_ERROR:{exc}") from exc
    if msvcrt is not None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, getattr(errno, "EDEADLK", -1)):
                raise ManzaiM4GuardError(f"BUDGET_LOCK_BUSY:{path}") from exc
            raise ManzaiM4GuardError(f"BUDGET_LOCK_ERROR:{exc}") from exc
    raise ManzaiM4GuardError("BUDGET_LOCK_UNSUPPORTED")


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
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
    is_repair_or_overlap_retry: bool = False,
) -> dict[str, Any]:
    """Atomically reserve an API slot under an OS lock enforcing pool & total caps."""
    if max_tech_retries < 0 or max_tech_retries > HARD_MAX_TECH_RETRIES:
        raise ManzaiM4GuardError(f"INVALID_MAX_TECH_RETRIES:{max_tech_retries}")
    if budget_pool not in ("base", "repair_reserve", "tech_retry"):
        raise ManzaiM4GuardError(f"INVALID_BUDGET_POOL:{budget_pool}")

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
        if len(rows) >= max_budget_total:
            raise ManzaiM4GuardError(f"TOTAL_BUDGET_EXHAUSTED:{len(rows)}/{max_budget_total}")

        mode_rows = [r for r in rows if r.get("mode") == mode]
        if budget_pool == "base":
            if any(r.get("slot_id") == slot_id and r.get("budget_pool") == "base" for r in mode_rows):
                raise ManzaiM4GuardError(f"DUPLICATE_BASE_SLOT:{mode}:{slot_id}")
            base_used = sum(1 for r in mode_rows if r.get("budget_pool") == "base")
            if base_used >= base_cap:
                raise ManzaiM4GuardError(f"BASE_BUDGET_EXHAUSTED:{mode}:{base_used}/{base_cap}")
        elif budget_pool == "repair_reserve":
            cap = DEFAULT_MAX_REPAIR_BUDGET if pool_cap is None else pool_cap
            rr_used = sum(1 for r in mode_rows if r.get("budget_pool") == "repair_reserve")
            if rr_used >= cap:
                raise ManzaiM4GuardError(f"REPAIR_RESERVE_BUDGET_EXHAUSTED:{mode}:{rr_used}/{cap}")
        else:
            tr_used = sum(1 for r in mode_rows if r.get("budget_pool") == "tech_retry")
            if tr_used >= max_tech_retries:
                raise ManzaiM4GuardError(f"TECH_RETRY_BUDGET_EXHAUSTED:{mode}:{tr_used}/{max_tech_retries}")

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
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ManzaiM4GuardError("PRECHECK_FAILED: GEMINI_API_KEY is missing")
    from google import genai  # type: ignore
    from google.genai import types  # type: ignore

    t0 = time.perf_counter()
    retry_opts = types.HttpRetryOptions(attempts=1)
    http_opts = types.HttpOptions(retry_options=retry_opts)
    client = genai.Client(api_key=api_key, http_options=http_opts)
    cfg = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        response_mime_type="application/json",
    )
    resp = client.models.generate_content(model=model, contents=prompt_text, config=cfg)
    latency = round(time.perf_counter() - t0, 4)
    raw_text = str(getattr(resp, "text", None) or "")
    cands = getattr(resp, "candidates", None) or []
    fr = str(getattr(cands[0], "finish_reason", "UNKNOWN")) if cands else "UNKNOWN"
    usage = getattr(resp, "usage_metadata", None)
    inp = int(getattr(usage, "prompt_token_count", 0) or 0)
    out = int(getattr(usage, "candidates_token_count", 0) or 0)
    thk = int(getattr(usage, "thoughts_token_count", 0) or 0)
    tot = int(getattr(usage, "total_token_count", 0) or (inp + out + thk))
    usage_meta = {
        "input_tokens": inp,
        "output_tokens": out,
        "thinking_tokens": thk,
        "total_tokens": tot,
    }
    cleaned = _strip_json_fences(raw_text)
    if not cleaned:
        raise ManzaiM4TransientApiError(f"EMPTY_RESPONSE: finish_reason={fr}, usage={usage_meta}")
    try:
        parsed = json.loads(cleaned)
    except Exception as exc:
        raise ManzaiM4TransientApiError(
            f"JSON_PARSE_ERROR: finish_reason={fr}, usage={usage_meta}, err={exc}"
        ) from exc
    return {
        "model_requested": model,
        "model_version": str(getattr(resp, "model_version", model)),
        "finish_reason": fr,
        "latency_seconds": latency,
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
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
    is_repair_or_overlap_retry: bool = False,
) -> tuple[dict[str, Any], int]:
    reserve_budget_slot(
        budget_path=budget_path,
        mode=mode,
        slot_id=slot_id,
        model_requested=model,
        base_cap=base_cap,
        budget_pool=budget_pool,
        pool_cap=pool_cap,
        max_tech_retries=max_tech_retries,
        max_budget_total=max_budget_total,
        is_repair_or_overlap_retry=is_repair_or_overlap_retry,
    )
    retries_used = 0
    while True:
        try:
            res = call_fn()
            return res, retries_used
        except ManzaiM4TransientApiError:
            retries_used += 1
            reserve_budget_slot(
                budget_path=budget_path,
                mode=mode,
                slot_id=f"{slot_id}__retry_{retries_used}",
                model_requested=model,
                base_cap=base_cap,
                budget_pool="tech_retry",
                max_tech_retries=max_tech_retries,
                max_budget_total=max_budget_total,
                is_repair_or_overlap_retry=is_repair_or_overlap_retry,
            )


# ---------------------------------------------------------------------------
# Text Helpers & Strict Validators
# ---------------------------------------------------------------------------


def extract_stage_directions(turns: list[dict[str, Any]]) -> list[str]:
    tokens: list[str] = []
    for t in turns:
        tokens.extend(STAGE_DIR_RE.findall(str(t.get("text") or "")))
    return tokens


def total_char_len(turns: list[dict[str, Any]]) -> int:
    return sum(len(str(t.get("text") or "").strip()) for t in turns)


def spoken_char_len(turns: list[dict[str, Any]]) -> int:
    total = 0
    for t in turns:
        no_sd = STAGE_DIR_RE.sub("", str(t.get("text") or ""))
        total += len(re.sub(r"\s+", "", no_sd))
    return total


def format_script_markdown(turns: list[dict[str, Any]]) -> str:
    return "\n".join(f"{t['speaker']}: {t['text']}" for t in turns)


def _split_contiguous_windows(indices: list[int]) -> list[list[int]]:
    if not indices:
        return []
    ordered = sorted(indices)
    windows: list[list[int]] = [[ordered[0]]]
    for x in ordered[1:]:
        if x == windows[-1][-1] + 1:
            windows[-1].append(x)
        else:
            windows.append([x])
    return windows


def validate_m4_blueprint(bp: dict[str, Any]) -> tuple[bool, list[str]]:
    """Validate M4 blueprint schema: 18-26 turns, 500-800 chars, 2 mid-to-late windows = 6 turns."""
    errors: list[str] = []
    pid = bp.get("prototype_id")
    if not isinstance(pid, str) or not re.fullmatch(r"^JC03_M4_[0-9]{3}$", pid):
        errors.append(f"INVALID_PROTOTYPE_ID:{pid!r}")
    pfid = bp.get("premise_family_id")
    if not isinstance(pfid, str) or not pfid.strip():
        errors.append("MISSING_PREMISE_FAMILY_ID")
    if bp.get("engine_primary") not in ENGINES:
        errors.append(f"INVALID_ENGINE:{bp.get('engine_primary')!r}")
    if bp.get("revision_opportunity") not in REVISION_OPPORTUNITIES:
        errors.append(f"INVALID_OPPORTUNITY:{bp.get('revision_opportunity')!r}")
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
            for fw in DIALOGUE_FORBIDDEN_WORDS:
                if fw in txt:
                    errors.append(f"FORBIDDEN_WORD_IN_BLUEPRINT:{idx}:{fw}")
    if speakers_seen != {"A", "B"}:
        errors.append(f"SPEAKERS_NOT_AB:{sorted(speakers_seen)}")

    tlen = total_char_len(turns)
    if not (MIN_TOTAL_CHARS <= tlen <= MAX_TOTAL_CHARS):
        errors.append(f"BLUEPRINT_TOTAL_CHARS_OUT_OF_RANGE:{tlen}")

    eids = bp.get("editable_turn_ids")
    if not isinstance(eids, list) or len(eids) != REQUIRED_EDITABLE_TURNS:
        errors.append(f"INVALID_EDITABLE_TURN_IDS_COUNT:{eids!r}")
    elif len(set(eids)) != REQUIRED_EDITABLE_TURNS:
        errors.append("DUPLICATE_EDITABLE_TURN_IDS")
    else:
        last_idx = len(turns) - 1
        bad_idx = False
        for idx in eids:
            if type(idx) is not int or idx < 0 or idx >= len(turns):
                errors.append(f"EDITABLE_TURN_ID_OUT_OF_BOUNDS:{idx!r}")
                bad_idx = True
            elif idx in (0, 1):
                errors.append(f"INTRO_TURN_EDIT_FORBIDDEN:{idx}")
                bad_idx = True
            elif idx == last_idx:
                errors.append(f"FINAL_TURN_EDIT_FORBIDDEN:{idx}")
                bad_idx = True
        if not bad_idx:
            windows = _split_contiguous_windows(eids)
            if len(windows) != 2:
                errors.append(f"EDITABLE_WINDOWS_MUST_BE_2:{windows}")
            ed_speakers = {turns[i]["speaker"] for i in eids}
            if ed_speakers != {"A", "B"}:
                errors.append(f"EDITABLE_TURNS_MUST_INCLUDE_BOTH_SPEAKERS:{sorted(ed_speakers)}")

    fp = bp.get("fixed_punchline")
    if not isinstance(fp, str) or not fp.strip():
        errors.append("MISSING_FIXED_PUNCHLINE")
    elif turns and str(turns[-1].get("text") or "").strip() != fp.strip():
        errors.append("FIXED_PUNCHLINE_MISMATCH_FINAL_TURN")

    return len(errors) == 0, errors


# ---------------------------------------------------------------------------
# Shared Template & G3/G5 Prompt Parity Audit (BLOCKER M4-B01..B04)
# ---------------------------------------------------------------------------


def build_view_order_for_prototype(prototype_id: str, seed: int) -> list[str]:
    """Deterministic per-prototype 6-view ordering shared across G0, G3, and G5."""
    h = int(hashlib.sha256(f"{seed}:{prototype_id}".encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(h)
    order = list(VIEWS_ORDER_CANONICAL)
    rng.shuffle(order)
    return order


def build_revision_prompt_blocks(
    blueprint: dict[str, Any],
    condition: str,
    view_order: list[str],
    repair_violations: list[str] | None = None,
) -> dict[str, str]:
    """Construct modular prompt blocks for G0 / G3 / G5 from shared components."""
    if condition not in CONDITIONS:
        raise ManzaiM4GuardError(f"INVALID_CONDITION:{condition!r}")
    if sorted(view_order) != list(VIEWS_ORDER_CANONICAL):
        raise ManzaiM4GuardError(f"INVALID_VIEW_ORDER:{view_order!r}")

    turns = blueprint["turns"]
    eids = sorted(blueprint["editable_turn_ids"])
    base_tot = total_char_len(turns)
    base_spk = spoken_char_len(turns)
    base_ed = sum(len(str(turns[i]["text"]).strip()) for i in eids)
    tot_lo, tot_hi = math.ceil(base_tot * TOTAL_CHAR_MIN_RATIO), math.floor(base_tot * TOTAL_CHAR_MAX_RATIO)
    spk_lo, spk_hi = math.ceil(base_spk * TOTAL_CHAR_MIN_RATIO), math.floor(base_spk * TOTAL_CHAR_MAX_RATIO)
    ed_lo, ed_hi = math.ceil(base_ed * EDITABLE_CHAR_MIN_RATIO), math.floor(base_ed * EDITABLE_CHAR_MAX_RATIO)

    windows = _split_contiguous_windows(eids)
    script_lines = "\n".join(f"[{i}] {t['speaker']}: {t['text']}" for i, t in enumerate(turns))
    views_lines = "\n".join(
        f"- {vid}（{SHARED_VIEW_DEFS[vid]['stance']}・{SHARED_VIEW_DEFS[vid]['focus']}）: {SHARED_VIEW_DEFS[vid]['desc']}"
        for vid in view_order
    )

    base_task = (
        "あなたは日本語の掛け合い漫才台本の推敲タスクを担当します。\n"
        "与えられたベース台本の指定された編集窓（6発話）のみを対象に、漫才としての面白さ・自然さ・完成度を高める推敲を行ってください。"
    )
    input_script = f"【ベース台本】\n{script_lines}"
    edit_windows = f"【編集許可窓（2区間・計6発話）】\n編集許可ターン番号: {eids}（区間: {windows}）"
    shared_views = f"【共通評価6観点（提示順固定）】\n{views_lines}"
    constraints = (
        "【厳守制約】\n"
        f"- 編集許可ターン {eids} 以外の全ターン（特に冒頭および最終ターン {len(turns) - 1}）は1文字も変更しないこと。\n"
        "- 話者順・ターン数・ト書き（（...） / (...) / 【...】）の出現リストを一切変更しないこと。\n"
        f"- 推敲後の総文字数は {tot_lo}〜{tot_hi} 文字（ベース {base_tot} 文字の 97.5%〜102.5%）、"
        f"発話本文文字数は {spk_lo}〜{spk_hi} 文字（ベース {base_spk} 文字の 97.5%〜102.5%）以内に収めること。\n"
        f"- 編集許可6発話の合計文字数は {ed_lo}〜{ed_hi} 文字（ベース {base_ed} 文字の 90%〜110%）以内に収めること。\n"
        "- 台詞にメタ用語・条件ラベルを含めないこと。無変更（0発話変更）も正当な選択肢として許容される。"
    )
    if repair_violations:
        constraints += "\n【前回違反の修正指示】\n" + "\n".join(f"- {v}" for v in repair_violations)

    output_final_edits = (
        "【最終出力形式（final_edits）】\n"
        f"編集許可ターン {eids} すべてについて "
        '{"turn_index": 整数, "text": "推敲後テキスト"} の配列として final_edits を出力すること。'
    )

    if condition == "G0":
        return {
            "BASE_TASK": base_task,
            "INPUT_SCRIPT": input_script,
            "EDIT_WINDOWS": edit_windows,
            "SHARED_VIEWS": shared_views,
            "CONSTRAINTS": constraints,
            "OUTPUT_FINAL_EDITS": output_final_edits,
            "G0_OUTPUT_SCHEMA": '出力JSONのみ: {"final_edits":[{"turn_index":8,"text":"..."}]}',
        }

    # Shared search/candidate/selection blocks for BOTH G3 and G5 (byte-identical)
    search_protocol = (
        "【候補探索プロトコル】\n"
        "編集許可6発話に対して方向性の異なる推敲候補を厳密に3案（C1, C2, C3）作成し、"
        "共通評価6観点（V1〜V6）すべてについて各候補を1〜7整数で採点したうえで最終案を決定すること。"
    )
    candidate_schema = (
        "【共通出力JSONスキーマ】\n"
        '{"candidate_edits":[{"candidate_id":"C1","edits":[{"turn_index":8,"text":"..."}]},'
        '{"candidate_id":"C2","edits":[...]},{"candidate_id":"C3","edits":[...]}],'
        '"candidate_ratings":{"V1":{"C1":5,"C2":5,"C3":5},"V2":{...},"V3":{...},"V4":{...},"V5":{...},"V6":{...}},'
        '"selection_type":"SINGLE|MERGE|UNCHANGED",'
        '"selected_candidate_ids":["C1"],'
        '"final_edits":[{"turn_index":8,"text":"..."}]}'
    )
    selection_rule = (
        "【最終統合規則】\n"
        "単一候補の採択（SINGLE）、複数候補の部分統合（MERGE）、またはベース台本維持（UNCHANGED）のいずれも許容される。"
        "単純平均の最大化や下限最大化などの固定集計式は強制しない。"
    )

    if condition == "G3":
        role_lines = "\n".join(
            f"- {SHARED_VIEW_DEFS[vid]['g3_role']}（{SHARED_VIEW_DEFS[vid]['stance']}担当）: {vid}（{SHARED_VIEW_DEFS[vid]['focus']}）を担当"
            for vid in view_order
        )
        role_assignment = (
            "【役割分担（6名独立ロール体制）】\n"
            "6名の独立した専門家3名（攻め）・助手3名（守り）が各自の担当観点から議論し、3候補を生成・採点・統合する。\n"
            f"{role_lines}"
        )
    else:
        role_assignment = (
            "【役割分担（単一総合編集者体制）】\n"
            "1名の総合編集者が役割分割を行わず、共通評価6観点（V1〜V6）をすべて自身で点検しながら3候補を生成・採点・統合する。"
        )

    return {
        "BASE_TASK": base_task,
        "INPUT_SCRIPT": input_script,
        "EDIT_WINDOWS": edit_windows,
        "SHARED_VIEWS": shared_views,
        "CONSTRAINTS": constraints,
        "OUTPUT_FINAL_EDITS": output_final_edits,
        "SEARCH_PROTOCOL": search_protocol,
        "CANDIDATE_SCHEMA": candidate_schema,
        "SELECTION_RULE": selection_rule,
        "ROLE_ASSIGNMENT": role_assignment,
    }


def render_prompt_from_blocks(blocks: dict[str, str]) -> str:
    return "\n\n".join(blocks.values())


def validate_g3_g5_prompt_parity(
    blocks_g3: dict[str, str],
    blocks_g5: dict[str, str],
    view_order_g0: list[str],
    view_order_g3: list[str],
    view_order_g5: list[str],
    blocks_g0: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Static parity audit: ONLY ROLE_ASSIGNMENT may differ between G3 and G5; zero forbidden words."""
    errors: list[str] = []
    if not (view_order_g3 == view_order_g5 == view_order_g0):
        errors.append(f"VIEW_ORDER_MISMATCH:g0={view_order_g0},g3={view_order_g3},g5={view_order_g5}")

    keys_g3 = set(blocks_g3.keys())
    keys_g5 = set(blocks_g5.keys())
    if keys_g3 != keys_g5:
        errors.append(f"BLOCK_KEYS_MISMATCH:only_g3={sorted(keys_g3 - keys_g5)},only_g5={sorted(keys_g5 - keys_g3)}")

    differing_blocks: list[str] = []
    for k in sorted(keys_g3 & keys_g5):
        if blocks_g3[k] != blocks_g5[k]:
            differing_blocks.append(k)
            if k != "ROLE_ASSIGNMENT":
                errors.append(f"UNAUTHORIZED_PROMPT_DIFF_IN_BLOCK:{k}")

    if "ROLE_ASSIGNMENT" not in differing_blocks:
        errors.append("ROLE_ASSIGNMENT_NOT_DIFFERENTIATED")

    for cond_name, bmap in (("G0", blocks_g0), ("G3", blocks_g3), ("G5", blocks_g5)):
        if bmap is None:
            continue
        full_text = render_prompt_from_blocks(bmap)
        for fw in PROMPT_FORBIDDEN_WORDS:
            if fw in full_text:
                errors.append(f"FORBIDDEN_PROMPT_WORD:{cond_name}:{fw}")

    if errors:
        raise ManzaiM4GuardError(f"G3_G5_PROMPT_PARITY_FAILED:{errors}")

    return {
        "passed": True,
        "view_order": view_order_g3,
        "differing_blocks": differing_blocks,
        "g3_prompt_sha256": hashlib.sha256(render_prompt_from_blocks(blocks_g3).encode("utf-8")).hexdigest(),
        "g5_prompt_sha256": hashlib.sha256(render_prompt_from_blocks(blocks_g5).encode("utf-8")).hexdigest(),
    }


def apply_final_edits(
    base_turns: list[dict[str, Any]],
    editable_turn_ids: list[int],
    final_edits: Any,
) -> tuple[list[dict[str, Any]] | None, list[str]]:
    """Apply final_edits onto base_turns and verify only editable_turn_ids are touched."""
    errors: list[str] = []
    if not isinstance(final_edits, list):
        return None, ["FINAL_EDITS_NOT_LIST"]

    edit_map: dict[int, str] = {}
    for item in final_edits:
        if not isinstance(item, dict):
            errors.append("FINAL_EDIT_ITEM_NOT_DICT")
            continue
        idx = item.get("turn_index")
        txt = item.get("text")
        if type(idx) is not int:
            errors.append(f"FINAL_EDIT_INVALID_INDEX:{idx!r}")
            continue
        if idx in edit_map:
            errors.append(f"FINAL_EDIT_DUPLICATE_INDEX:{idx}")
            continue
        if not isinstance(txt, str) or not txt.strip():
            errors.append(f"FINAL_EDIT_EMPTY_TEXT:{idx}")
            continue
        edit_map[idx] = txt.strip()

    expected_set = set(editable_turn_ids)
    last_idx = len(base_turns) - 1
    if last_idx in edit_map:
        errors.append(f"FINAL_PUNCHLINE_EDIT_ATTEMPTED:{last_idx}")
    extra = sorted(set(edit_map.keys()) - expected_set)
    missing = sorted(expected_set - set(edit_map.keys()))
    if extra:
        errors.append(f"NON_EDITABLE_TURN_MODIFIED:{extra}")
    if missing:
        errors.append(f"MISSING_EDITABLE_TURNS:{missing}")
    if errors:
        return None, errors

    revised = [dict(t) for t in base_turns]
    for idx, txt in edit_map.items():
        revised[idx]["text"] = txt
    return revised, []


def validate_m4_revision(
    blueprint: dict[str, Any],
    condition: str,
    parsed_payload: Any,
) -> dict[str, Any]:
    """Strict local constraint validator for a single G0 / G3 / G5 revision output."""
    violations: list[str] = []
    if not isinstance(parsed_payload, dict):
        return {"passed": False, "violations": ["PAYLOAD_NOT_DICT"], "revised_turns": None, "metrics": {}}

    base_turns = blueprint["turns"]
    eids = sorted(blueprint["editable_turn_ids"])
    editable_set = set(eids)

    # Validate G3/G5 search artifacts (strictly 3 candidates & 6x3=18 ratings)
    if condition in ("G3", "G5"):
        cands = parsed_payload.get("candidate_edits")
        if not isinstance(cands, list) or len(cands) != 3:
            violations.append(
                f"INVALID_CANDIDATE_COUNT:{len(cands) if isinstance(cands, list) else 'not_list'}"
            )
        else:
            seen_cids: list[str] = []
            for c in cands:
                if not isinstance(c, dict):
                    violations.append("CANDIDATE_NOT_DICT")
                    continue
                cid = c.get("candidate_id")
                seen_cids.append(str(cid))
                cedits = c.get("edits")
                c_turns, c_errs = apply_final_edits(base_turns, eids, cedits)
                if c_errs:
                    violations.append(f"CANDIDATE_EDITS_INVALID:{cid}:{c_errs}")
                elif c_turns is not None:
                    if extract_stage_directions(c_turns) != extract_stage_directions(base_turns):
                        violations.append(f"CANDIDATE_STAGE_DIRECTION_MISMATCH:{cid}")
            if sorted(seen_cids) != list(CANDIDATE_IDS):
                violations.append(f"CANDIDATE_IDS_MISMATCH:{seen_cids}")

        ratings = parsed_payload.get("candidate_ratings")
        if not isinstance(ratings, dict):
            violations.append("MISSING_CANDIDATE_RATINGS")
        else:
            missing_views = [v for v in VIEWS_ORDER_CANONICAL if v not in ratings]
            if missing_views:
                violations.append(f"MISSING_RATING_VIEWS:{missing_views}")
            for vid in VIEWS_ORDER_CANONICAL:
                row = ratings.get(vid)
                if not isinstance(row, dict):
                    violations.append(f"RATING_ROW_NOT_DICT:{vid}")
                    continue
                for cid in CANDIDATE_IDS:
                    val = row.get(cid)
                    if type(val) is not int or not (1 <= val <= 7):
                        violations.append(f"INVALID_RATING_CELL:{vid}:{cid}:{val!r}")

        sel_type = parsed_payload.get("selection_type")
        if sel_type not in SELECTION_TYPES:
            violations.append(f"INVALID_SELECTION_TYPE:{sel_type!r}")
        sel_ids = parsed_payload.get("selected_candidate_ids")
        if not isinstance(sel_ids, list) or any(x not in CANDIDATE_IDS for x in sel_ids):
            violations.append(f"INVALID_SELECTED_CANDIDATE_IDS:{sel_ids!r}")

    # Apply and validate final_edits
    revised_turns, edit_errs = apply_final_edits(base_turns, eids, parsed_payload.get("final_edits"))
    if edit_errs or revised_turns is None:
        violations.extend(edit_errs)
        return {"passed": False, "violations": violations, "revised_turns": None, "metrics": {}}

    # Verify non-editable turns, speaker sequence, final punchline, stage directions
    last_idx = len(base_turns) - 1
    for i in range(len(base_turns)):
        if revised_turns[i]["speaker"] != base_turns[i]["speaker"]:
            violations.append(f"SPEAKER_MISMATCH:{i}")
        if i == last_idx and revised_turns[i]["text"] != base_turns[i]["text"]:
            violations.append(f"FINAL_PUNCHLINE_MODIFIED:{i}")
        if i not in editable_set and revised_turns[i]["text"] != base_turns[i]["text"]:
            violations.append(f"NON_EDITABLE_TURN_MODIFIED:{i}")
        for fw in DIALOGUE_FORBIDDEN_WORDS:
            if fw in revised_turns[i]["text"]:
                violations.append(f"FORBIDDEN_DIALOGUE_WORD:turn={i}:{fw}")

    sd_base = extract_stage_directions(base_turns)
    sd_rev = extract_stage_directions(revised_turns)
    if sd_rev != sd_base:
        violations.append(f"STAGE_DIRECTION_MISMATCH:base={sd_base!r},rev={sd_rev!r}")

    # Strict length bounds relative to Base (guarantees <= 5.0% cross-condition diff)
    base_tot = total_char_len(base_turns)
    rev_tot = total_char_len(revised_turns)
    tot_lo, tot_hi = math.ceil(base_tot * TOTAL_CHAR_MIN_RATIO), math.floor(base_tot * TOTAL_CHAR_MAX_RATIO)
    if not (tot_lo <= rev_tot <= tot_hi):
        violations.append(f"TOTAL_CHARS_OUT_OF_BAND:{rev_tot} not in [{tot_lo},{tot_hi}]")

    base_spk = spoken_char_len(base_turns)
    rev_spk = spoken_char_len(revised_turns)
    spk_lo, spk_hi = math.ceil(base_spk * TOTAL_CHAR_MIN_RATIO), math.floor(base_spk * TOTAL_CHAR_MAX_RATIO)
    if not (spk_lo <= rev_spk <= spk_hi):
        violations.append(f"SPOKEN_CHARS_OUT_OF_BAND:{rev_spk} not in [{spk_lo},{spk_hi}]")

    base_ed = sum(len(str(base_turns[i]["text"]).strip()) for i in eids)
    rev_ed = sum(len(str(revised_turns[i]["text"]).strip()) for i in eids)
    ed_lo, ed_hi = math.ceil(base_ed * EDITABLE_CHAR_MIN_RATIO), math.floor(base_ed * EDITABLE_CHAR_MAX_RATIO)
    if not (ed_lo <= rev_ed <= ed_hi):
        violations.append(f"EDITABLE_CHARS_OUT_OF_BAND:{rev_ed} not in [{ed_lo},{ed_hi}]")

    changed_turns = sum(1 for i in eids if revised_turns[i]["text"] != base_turns[i]["text"])

    return {
        "passed": len(violations) == 0,
        "violations": violations,
        "revised_turns": revised_turns,
        "metrics": {
            "base_total_chars": base_tot,
            "rev_total_chars": rev_tot,
            "base_spoken_chars": base_spk,
            "rev_spoken_chars": rev_spk,
            "base_editable_chars": base_ed,
            "rev_editable_chars": rev_ed,
            "changed_turn_count": changed_turns,
            "is_unchanged": changed_turns == 0,
        },
    }


def validate_public_blind_zero_leak(
    json_docs: list[dict[str, Any]] | None = None,
    markdown_texts: list[str] | None = None,
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    for idx, doc in enumerate(json_docs or []):
        ser = json.dumps(doc, ensure_ascii=False)
        for tok in PUBLIC_BLIND_FORBIDDEN_TOKENS:
            if tok in ser:
                errors.append(f"BLIND_LEAK:JSON[{idx}]:{tok}")
    for idx, md in enumerate(markdown_texts or []):
        for tok in PUBLIC_BLIND_FORBIDDEN_TOKENS:
            if tok in md:
                errors.append(f"BLIND_LEAK:MD[{idx}]:{tok}")
    return len(errors) == 0, errors


# ---------------------------------------------------------------------------
# Mode 1: gen-blueprints (36 prototypes: 32 primary + 4 reserves)
# ---------------------------------------------------------------------------


def _build_m4_blueprint_prompt(
    prototype_id: str,
    engine_primary: str,
    revision_opportunity: str,
    is_reserve: bool,
    forbidden_external_themes: list[str],
    already_generated_premises: list[str],
    retry_feedback: list[str] | None = None,
) -> str:
    ext_list = ", ".join(forbidden_external_themes) if forbidden_external_themes else "(なし)"
    gen_list = ", ".join(already_generated_premises) if already_generated_premises else "(まだなし)"
    fb_block = ""
    if retry_feedback:
        fb_block = (
            "\n【再生成指示（前回の出力に以下の違反がありました。すべて解消して作り直してください）】\n"
            + "\n".join(f"- {fb}" for fb in retry_feedback)
            + "\n"
        )
    return (
        "あなたは日本語の掛け合い漫才の台本構成作家です。\n"
        f"以下の条件で独立した漫才のベース台本（Blueprint）を1本だけJSONで作成してください。\n"
        f"- prototype_id: {prototype_id}\n"
        f"- engine_primary: {engine_primary}（{ENGINE_LABELS[engine_primary]}）\n"
        f"- revision_opportunity: {revision_opportunity}（{OPPORTUNITY_LABELS[revision_opportunity]}）\n"
        f"- is_reserve: {str(is_reserve).lower()}\n"
        "- turns: 20〜22ターン（18〜26ターン以内）、登場人物は A と B の2人交互、総文字数550〜750文字（500〜800文字以内）。\n"
        "- ト書きは必要な場合のみ全角丸括弧（例：（首をかしげる））を使用。\n"
        "- editable_turn_ids: 中盤〜終盤の連続2区間・計6発話（0始まり整数、冒頭0/1および最終ターンlen(turns)-1は禁止、A/B双方を含むこと）。\n"
        "- fixed_punchline: 最終ターンと完全一致するオチの台詞。\n"
        f"- 【絶対に使用禁止の既存題材】: {ext_list}\n"
        f"- 【絶対に使用禁止の生成済み premise_family_id】: {gen_list}\n"
        f"{fb_block}"
        '出力JSONのみ: {"prototype_id":"...","premise_family_id":"...","engine_primary":"...",'
        '"revision_opportunity":"...","is_reserve":false,'
        '"turns":[{"speaker":"A","text":"..."}],"editable_turn_ids":[7,8,9,13,14,15],"fixed_punchline":"..."}'
    )


def _mock_m4_blueprint_call(
    prototype_id: str,
    engine_primary: str,
    revision_opportunity: str,
    is_reserve: bool,
    seq_idx: int,
    model: str,
) -> dict[str, Any]:
    topics = [
        "商店街のスタンプラリー",
        "町内会の回覧板リレー",
        "駅前のレンタサイクル返却",
        "引っ越し前の冷蔵庫整理",
        "銭湯のフルーツ牛乳選び",
        "古本屋の均一ワゴン",
        "動物園の地図折り畳み",
        "水族館のイルカ席確保",
        "温泉街の射的屋台",
        "公民館の囲碁クラブ見学",
        "学園祭の案内看板係",
        "花見のブルーシート固定",
        "夏祭りの金魚すくい",
        "スキー場のリフト乗り場",
        "キャンプ場の薪割り体験",
        "釣り堀のバケツ係",
        "プラネタリウムの座席リクライニング",
        "美術館のロッカー百円玉",
        "博物館の音声ボタン操作",
        "植物園の順路矢印",
        "クリーニング店のハンガー返却",
        "靴修理店の引き換え番号",
        "合鍵ショップの試し差し",
        "花屋のラッピング色選び",
        "パン屋のトングカチカチ",
        "和菓子屋の進物用掛け紙",
        "鮮魚店の氷袋サービス",
        "八百屋の試食みかん",
        "喫茶店の砂糖スティック",
        "定食屋の味噌汁おかわり",
        "郵便局の不在票カウンター",
        "市役所の申請書見本台",
        "写真館の姿勢アドバイス",
        "ボウリング場のスコア修正",
        "将棋道場の駒並べ手順",
        "図書館の返却ポスト投函",
    ]
    topic = topics[seq_idx % len(topics)]
    pfid = f"m4_family_{engine_primary.lower()}_{revision_opportunity.lower()}_{seq_idx + 1:02d}"
    turns: list[dict[str, str]] = [
        {"speaker": "A", "text": f"この前さ、{topic}に行ったら妙に段取りにこだわる係員がいたんだ。"},
        {"speaker": "B", "text": f"へえ、{topic}でどんなやり取りになったんだよ。"},
        {"speaker": "A", "text": "順番が来たら、まず深呼吸を二回して一歩前へ出ろって言われたんだ。"},
        {"speaker": "B", "text": "最初から大げさだな、普通に手続きしてくれればいいじゃないか。"},
        {"speaker": "A", "text": "荷物を置いたら、角度が少し斜めなのでやり直しましょうって止めるんだよ。"},
        {"speaker": "B", "text": "（首をかしげる）荷物の角度なんて誰も気にしてないだろ、何の検査だよ。"},
        {"speaker": "A", "text": "置き直したら、今度は靴のかかとを揃えて姿勢を確認し始めたんだよね。"},
        {"speaker": "B", "text": "いつになったら本題に入るんだよ、細かく揃える理由が分からないよ。"},
        {"speaker": "A", "text": "やっと案内かと思ったら、壁の注意書きを声に出して一緒に読むんだ。"},
        {"speaker": "B", "text": "見れば分かる案内をわざわざ二人で唱和する意味がないだろ。"},
        {"speaker": "A", "text": "もう理解しましたって言ったら、気持ちがまだ整っていませんって返されたよ。"},
        {"speaker": "B", "text": "気持ちまで勝手に判定されるのかよ、普通の用事に来ただけなのに。"},
        {"speaker": "A", "text": "そしたら机の下から小さな旗を出して、返事の練習を始めたんだよね。"},
        {"speaker": "B", "text": "（あきれて）なんで客が旗の合図で返事の練習までやらされるんだよ。"},
        {"speaker": "A", "text": "三回できたら、急に満面の笑みで最優秀参加者ですって拍手されたんだ。"},
        {"speaker": "B", "text": "勝手に大会みたいな評価を付けるなよ、本来の用件を進めてくれよ。"},
        {"speaker": "A", "text": "それで最初の用事を伝えたら、あ、向かいの受付ですって指差したんだ。"},
        {"speaker": "B", "text": "今までの準備運動と練習は全部なんだったんだよ、最初に言ってくれよ。"},
        {"speaker": "A", "text": "向かいの受付に行ったら、別の旗を持った係員が深呼吸から始めてたんだよ。"},
        {"speaker": "B", "text": "施設ごと全員その作法で動いてるのかよ、もう今日は出直すわ！"},
    ]
    return {
        "model_requested": model,
        "model_version": f"{model}-mock-m4",
        "finish_reason": "STOP",
        "latency_seconds": 0.01,
        "usage_metadata": {"input_tokens": 420, "output_tokens": 510, "thinking_tokens": 110, "total_tokens": 1040},
        "parsed": {
            "prototype_id": prototype_id,
            "premise_family_id": pfid,
            "engine_primary": engine_primary,
            "revision_opportunity": revision_opportunity,
            "is_reserve": is_reserve,
            "turns": turns,
            "editable_turn_ids": [7, 8, 9, 13, 14, 15],
            "fixed_punchline": turns[-1]["text"],
        },
    }


def _select_diag_blocks(primaries: list[dict[str, Any]], seed: int) -> tuple[list[str], list[str]]:
    """Pre-fix deterministic 16-prototype diagnostic subset: Block A (8: 2/engine) + Block B (8: 2/engine)."""
    rng = random.Random(seed + 404)
    block_a: list[str] = []
    block_b: list[str] = []
    for eng in ENGINES:
        grp = [b["prototype_id"] for b in primaries if b["engine_primary"] == eng]
        grp.sort()
        rng.shuffle(grp)
        block_a.extend(grp[:2])
        block_b.extend(grp[2:4])
    return block_a, block_b


def run_mode_gen_blueprints(
    out_root: pathlib.Path,
    model: str = DEFAULT_MODEL,
    seed: int = DEFAULT_SEED,
    dry_run: bool = False,
    max_bp_retries: int = DEFAULT_MAX_BP_RETRIES,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
    max_output_tokens: int = DEFAULT_GEN_MAX_OUTPUT_TOKENS,
    forbidden_themes_path: pathlib.Path | None = None,
    api_fn: Any = None,
) -> dict[str, Any]:
    zones = prepare_three_zones(out_root)
    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    progress_path = zones["PRIVATE_SOURCE"] / "blueprints_36_progress.jsonl"
    out_path = zones["PRIVATE_SOURCE"] / "blueprints_36.json"

    forbidden_external: set[str] = set(DEFAULT_FORBIDDEN_THEMES)
    if forbidden_themes_path is not None and forbidden_themes_path.is_file():
        fdoc = json.loads(forbidden_themes_path.read_text(encoding="utf-8"))
        for item in fdoc.get("items", fdoc.get("blueprints", [])):
            for k in ("premise_family_id", "prototype_id", "title"):
                v = item.get(k)
                if isinstance(v, str) and v.strip():
                    forbidden_external.add(v.strip())

    # 32 primary (4 engines x 4 opportunities x 2) + 4 reserves (1 per engine & 1 per opportunity)
    plan: list[tuple[str, str, str, bool]] = []
    seq = 1
    for eng in ENGINES:
        for opp in REVISION_OPPORTUNITIES:
            for _ in range(2):
                plan.append((f"JC03_M4_{seq:03d}", eng, opp, False))
                seq += 1
    for eng, opp in zip(ENGINES, REVISION_OPPORTUNITIES):
        plan.append((f"JC03_M4_{seq:03d}", eng, opp, True))
        seq += 1

    completed_by_pid: dict[str, dict[str, Any]] = {}
    seen_families: set[str] = set()
    for row in _read_jsonl(progress_path):
        rpid = row.get("prototype_id")
        if isinstance(rpid, str) and rpid.strip():
            completed_by_pid[rpid] = row
            rpf = str(row.get("premise_family_id") or "").strip()
            if rpf:
                seen_families.add(rpf)

    existing_budget = _read_jsonl(budget_path)
    reserved_base = {
        r.get("slot_id")
        for r in existing_budget
        if r.get("mode") == "gen-blueprints" and r.get("budget_pool") == "base"
    }

    blueprints: list[dict[str, Any]] = []
    resumed_skipped = 0
    bp_retries_used = 0
    total_tech_retries = 0

    for seq_idx, (pid, eng, opp, is_res) in enumerate(plan):
        if pid in completed_by_pid:
            blueprints.append(completed_by_pid[pid])
            resumed_skipped += 1
            continue

        retry_feedback: list[str] | None = None
        accepted_bp: dict[str, Any] | None = None

        for regen_idx in range(0, MAX_BP_REGENS_PER_PROTOTYPE + 1):
            base_slot_id = f"BP_{pid}"
            if regen_idx == 0 and base_slot_id not in reserved_base:
                slot_id = base_slot_id
                pool = "base"
                is_overlap_retry = False
            else:
                slot_id = f"BP_{pid}__regen_{regen_idx}"
                pool = "repair_reserve"
                is_overlap_retry = True

            prompt = _build_m4_blueprint_prompt(
                prototype_id=pid,
                engine_primary=eng,
                revision_opportunity=opp,
                is_reserve=is_res,
                forbidden_external_themes=sorted(forbidden_external),
                already_generated_premises=sorted(seen_families),
                retry_feedback=retry_feedback,
            )

            def _invoke() -> dict[str, Any]:
                if api_fn is not None:
                    return api_fn("gen-blueprints", slot_id, prompt, model)
                if dry_run:
                    return _mock_m4_blueprint_call(pid, eng, opp, is_res, seq_idx, model)
                return _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.7)

            res, retries = _call_with_bounded_tech_retries(
                budget_path=budget_path,
                mode="gen-blueprints",
                slot_id=slot_id,
                model=model,
                base_cap=36,
                call_fn=_invoke,
                budget_pool=pool,
                pool_cap=max_bp_retries,
                max_tech_retries=max_tech_retries,
                max_budget_total=max_budget_total,
                is_repair_or_overlap_retry=is_overlap_retry,
            )
            total_tech_retries += retries
            if is_overlap_retry:
                bp_retries_used += 1
            else:
                reserved_base.add(base_slot_id)

            bp = dict(res["parsed"])
            bp["prototype_id"] = pid
            bp["engine_primary"] = eng
            bp["revision_opportunity"] = opp
            bp["is_reserve"] = is_res

            ok, errs = validate_m4_blueprint(bp)
            violations = list(errs) if not ok else []
            pfid = str(bp.get("premise_family_id") or "").strip()
            if pfid in seen_families:
                violations.append(f"DUPLICATE_PREMISE_FAMILY_ID:{pfid}")
            if pfid in forbidden_external:
                violations.append(f"FORBIDDEN_THEME_OVERLAP:{pfid}")

            if not violations:
                accepted_bp = bp
                break

            retry_feedback = violations
            if regen_idx >= MAX_BP_REGENS_PER_PROTOTYPE:
                raise ManzaiM4GuardError(f"BLUEPRINT_FAILED_AFTER_{MAX_BP_REGENS_PER_PROTOTYPE}_REGENS:{pid}:{violations}")

        if accepted_bp is None:
            raise ManzaiM4GuardError(f"BLUEPRINT_UNEXPECTED_EMPTY:{pid}")

        seen_families.add(str(accepted_bp["premise_family_id"]).strip())
        _append_jsonl_lf(progress_path, accepted_bp)
        completed_by_pid[pid] = accepted_bp
        blueprints.append(accepted_bp)

    primaries = [b for b in blueprints if not b["is_reserve"]]
    block_a, block_b = _select_diag_blocks(primaries, seed=seed)

    doc = {
        "schema_version": "JC03_M4_BLUEPRINTS_36_V1",
        "experiment_id": EXPERIMENT_ID,
        "seed": seed,
        "model": model,
        "dry_run": dry_run,
        "count": len(blueprints),
        "primary_count": len(primaries),
        "reserve_count": sum(1 for b in blueprints if b["is_reserve"]),
        "diag_subset_block_a": block_a,
        "diag_subset_block_b": block_b,
        "blueprints": blueprints,
    }
    sha = _write_json_lf(out_path, doc)
    return {
        "status": "PASS",
        "mode": "gen-blueprints",
        "count": len(blueprints),
        "primary_count": doc["primary_count"],
        "reserve_count": doc["reserve_count"],
        "diag_block_a_count": len(block_a),
        "diag_block_b_count": len(block_b),
        "resumed_skipped": resumed_skipped,
        "bp_retries_used": bp_retries_used,
        "tech_retries": total_tech_retries,
        "blueprints_path": str(out_path),
        "blueprints_sha256": sha,
    }


# ---------------------------------------------------------------------------
# Mode 2: gen-revisions (96 base API: G0/G3/G5 + parity audit + blind freeze)
# ---------------------------------------------------------------------------


def _mock_m4_revision_call(
    blueprint: dict[str, Any],
    condition: str,
    model: str,
) -> dict[str, Any]:
    """Deterministic mock revision generator preserving exact length/stage-direction rules."""
    turns = blueprint["turns"]
    eids = sorted(blueprint["editable_turn_ids"])

    def _vary_text(orig: str, tag: str) -> str:
        # Keep stage directions untouched and maintain exact/near-exact character count
        m = re.match(r"^((?:（[^）]*）|\([^)]*\)|【[^】]*】)+)", orig)
        sd = m.group(1) if m else ""
        body = orig[len(sd) :]
        if tag == "G0":
            return f"{sd}{body.replace('よ。', 'さ。').replace('だ。', 'ぞ。')}"
        if tag == "C1":
            return f"{sd}{body.replace('よ。', 'な。').replace('んだ。', 'のさ。')}"
        if tag == "C2":
            return f"{sd}{body.replace('だろ、', 'だろ！').replace('だよ。', 'だね。')}"
        if tag == "C3":
            return f"{sd}{body.replace('ないよ。', 'ないさ。').replace('んだよね。', 'んだよな。')}"
        if tag == "G3_FINAL":
            return f"{sd}{body.replace('よ。', 'ね！').replace('んだ。', 'のさ！')}"
        return f"{sd}{body.replace('よ。', 'ぞ。').replace('んだ。', 'んだな。')}"

    if condition == "G0":
        edits = [{"turn_index": i, "text": _vary_text(turns[i]["text"], "G0")} for i in eids]
        return {
            "model_requested": model,
            "model_version": f"{model}-mock-m4",
            "finish_reason": "STOP",
            "latency_seconds": 0.02,
            "usage_metadata": {"input_tokens": 900, "output_tokens": 220, "thinking_tokens": 180, "total_tokens": 1300},
            "parsed": {"final_edits": edits},
        }

    c1_edits = [{"turn_index": i, "text": _vary_text(turns[i]["text"], "C1")} for i in eids]
    c2_edits = [{"turn_index": i, "text": _vary_text(turns[i]["text"], "C2")} for i in eids]
    c3_edits = [{"turn_index": i, "text": _vary_text(turns[i]["text"], "C3")} for i in eids]
    final_tag = "G3_FINAL" if condition == "G3" else "G5_FINAL"
    final_edits = [{"turn_index": i, "text": _vary_text(turns[i]["text"], final_tag)} for i in eids]

    ratings = {
        vid: {"C1": 6 if condition == "G3" else 5, "C2": 5, "C3": 5 if condition == "G3" else 6}
        for vid in VIEWS_ORDER_CANONICAL
    }
    return {
        "model_requested": model,
        "model_version": f"{model}-mock-m4",
        "finish_reason": "STOP",
        "latency_seconds": 0.03,
        "usage_metadata": {"input_tokens": 1200, "output_tokens": 760, "thinking_tokens": 420, "total_tokens": 2380},
        "parsed": {
            "candidate_edits": [
                {"candidate_id": "C1", "edits": c1_edits},
                {"candidate_id": "C2", "edits": c2_edits},
                {"candidate_id": "C3", "edits": c3_edits},
            ],
            "candidate_ratings": ratings,
            "selection_type": "MERGE" if condition == "G3" else "SINGLE",
            "selected_candidate_ids": ["C1", "C2"] if condition == "G3" else ["C3"],
            "final_edits": final_edits,
        },
    }


def _build_chatgpt_m4_blind_markdown(
    pairs: list[dict[str, Any]],
    presentation_order: str,
) -> str:
    """Neutral ChatGPT Web blind evaluation markdown (M2-identical prompt, zero condition/hypothesis leak)."""
    lines = [
        f"# 日本語漫才台本ペア ブラインド比較評価パック（提示順: {presentation_order}）",
        "",
        "## 評価手順・採点基準",
        "- 各ペアの【台本A】と【台本B】を本文のみから独立に比較評価してください。",
        "- すべてのペアを漏れなく採点し、以下のJSON形式のみを1つのコードブロックで出力してください。",
        "- 出力項目:",
        '  - `pair_id`: ペアID',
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
        f'      "pair_id": "{pairs[0]["pair_id"] if pairs else "CGAB_01"}",',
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
    for p in pairs:
        lines.extend(
            [
                f"## {p['pair_id']} ({presentation_order})",
                "",
                "### 台本A",
                p["script_A"],
                "",
                "### 台本B",
                p["script_B"],
                "",
                "---",
                "",
            ]
        )
    return "\n".join(lines)


def run_mode_gen_revisions(
    out_root: pathlib.Path,
    model: str = DEFAULT_MODEL,
    seed: int = DEFAULT_SEED,
    max_repair_budget: int = DEFAULT_MAX_REPAIR_BUDGET,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
    max_output_tokens: int = DEFAULT_GEN_MAX_OUTPUT_TOKENS,
    dry_run: bool = False,
    api_fn: Any = None,
) -> dict[str, Any]:
    zones = prepare_three_zones(out_root)
    bp_path = zones["PRIVATE_SOURCE"] / "blueprints_36.json"
    if not bp_path.is_file():
        raise ManzaiM4GuardError(f"BLUEPRINTS_NOT_FOUND:{bp_path}")
    bp_doc = json.loads(bp_path.read_text(encoding="utf-8"))
    all_bps = bp_doc.get("blueprints") or []
    primaries = [b for b in all_bps if not b.get("is_reserve")]
    reserves_by_engine: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for b in all_bps:
        if b.get("is_reserve"):
            reserves_by_engine[b["engine_primary"]].append(b)
    if len(primaries) != 32:
        raise ManzaiM4GuardError(f"EXPECTED_32_PRIMARY_BLUEPRINTS:got={len(primaries)}")

    # 1. Static G3/G5 prompt parity audit across all 36 prototypes
    parity_entries: list[dict[str, Any]] = []
    view_orders: dict[str, list[str]] = {}
    for bp in all_bps:
        pid = bp["prototype_id"]
        vo = build_view_order_for_prototype(pid, seed=seed)
        view_orders[pid] = vo
        b_g0 = build_revision_prompt_blocks(bp, "G0", vo)
        b_g3 = build_revision_prompt_blocks(bp, "G3", vo)
        b_g5 = build_revision_prompt_blocks(bp, "G5", vo)
        p_res = validate_g3_g5_prompt_parity(b_g3, b_g5, vo, vo, vo, blocks_g0=b_g0)
        parity_entries.append({"prototype_id": pid, **p_res})
    parity_doc = {
        "schema_version": "JC03_M4_PROMPT_PARITY_AUDIT_V1",
        "experiment_id": EXPERIMENT_ID,
        "seed": seed,
        "all_passed": True,
        "checked_count": len(parity_entries),
        "entries": parity_entries,
    }
    _write_json_lf(zones["PRIVATE_SOURCE"] / "prompt_parity_audit.json", parity_doc)

    # 2. Balanced 6-permutation condition order across 32 primary prototypes + progressive resume
    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    progress_path = zones["PRIVATE_SOURCE"] / "revisions_g0_g3_g5_progress.jsonl"
    completed_by_primary: dict[str, dict[str, Any]] = {
        r["primary_prototype_id"]: r for r in _read_jsonl(progress_path) if isinstance(r.get("primary_prototype_id"), str)
    }

    rng_perm = random.Random(seed + 101)
    perm_schedule = [CONDITION_PERMS[i % 6] for i in range(32)]
    rng_perm.shuffle(perm_schedule)

    accepted_revisions: list[dict[str, Any]] = []
    audit_entries: list[dict[str, Any]] = []
    repair_used = 0
    reserve_switches = 0
    total_tech_retries = 0
    resumed_skipped = 0

    def _run_one_cond(
        bp: dict[str, Any],
        cond: str,
        slot_id: str,
        pool: str,
        repair_violations: list[str] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        nonlocal repair_used, total_tech_retries
        vo = view_orders[bp["prototype_id"]]
        blocks = build_revision_prompt_blocks(bp, cond, vo, repair_violations=repair_violations)
        prompt = render_prompt_from_blocks(blocks)

        def _invoke() -> dict[str, Any]:
            if api_fn is not None:
                return api_fn("gen-revisions", slot_id, prompt, model, bp, cond, repair_violations)
            if dry_run:
                return _mock_m4_revision_call(bp, cond, model)
            return _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.5)

        res, retries = _call_with_bounded_tech_retries(
            budget_path=budget_path,
            mode="gen-revisions",
            slot_id=slot_id,
            model=model,
            base_cap=96,
            call_fn=_invoke,
            budget_pool=pool,
            pool_cap=max_repair_budget,
            max_tech_retries=max_tech_retries,
            max_budget_total=max_budget_total,
            is_repair_or_overlap_retry=(pool == "repair_reserve"),
        )
        total_tech_retries += retries
        if pool == "repair_reserve":
            repair_used += 1
        val = validate_m4_revision(bp, cond, res.get("parsed"))
        telemetry = {
            "slot_id": slot_id,
            "model_requested": res.get("model_requested", model),
            "model_version": res.get("model_version", model),
            "finish_reason": res.get("finish_reason", "UNKNOWN"),
            "latency_seconds": float(res.get("latency_seconds", 0.0)),
            "technical_retry_count": retries,
            **(res.get("usage_metadata") or {}),
        }
        return {"parsed": res.get("parsed"), "validation": val, "telemetry": telemetry}, val

    for idx, bp in enumerate(primaries):
        pid = bp["prototype_id"]
        if pid in completed_by_primary:
            rec = completed_by_primary[pid]
            accepted_revisions.append(rec)
            audit_entries.append(rec["audit"])
            resumed_skipped += 1
            continue

        cond_order = list(perm_schedule[idx])
        cell_audit: dict[str, Any] = {
            "primary_prototype_id": pid,
            "engine_primary": bp["engine_primary"],
            "condition_order": cond_order,
            "used_reserve": False,
            "final_prototype_id": pid,
            "attempts": [],
        }

        active_bp = bp
        cond_outputs: dict[str, dict[str, Any]] = {}
        failed_any = False

        for cond in cond_order:
            out_c, val_c = _run_one_cond(bp, cond, f"REV_{pid}_{cond}_init", "base")
            cell_audit["attempts"].append({"stage": "initial", "prototype_id": pid, "condition": cond, "passed": val_c["passed"], "violations": val_c["violations"]})
            if not val_c["passed"] and repair_used + 1 <= max_repair_budget:
                out_rep, val_rep = _run_one_cond(
                    bp, cond, f"REV_{pid}_{cond}_repair1", "repair_reserve", repair_violations=val_c["violations"]
                )
                cell_audit["attempts"].append({"stage": "repair_1", "prototype_id": pid, "condition": cond, "passed": val_rep["passed"], "violations": val_rep["violations"]})
                if val_rep["passed"]:
                    out_c, val_c = out_rep, val_rep
            if not val_c["passed"]:
                failed_any = True
                break
            cond_outputs[cond] = out_c

        if failed_any:
            eng_reserves = reserves_by_engine.get(bp["engine_primary"], [])
            if not eng_reserves:
                raise ManzaiM4GuardError(f"NO_RESERVE_FOR_ENGINE:{bp['engine_primary']}:{pid}")
            res_bp = eng_reserves.pop(0)
            rpid = res_bp["prototype_id"]
            cond_outputs = {}
            for cond in cond_order:
                out_r, val_r = _run_one_cond(res_bp, cond, f"REV_{rpid}_{cond}_reserve", "repair_reserve")
                cell_audit["attempts"].append({"stage": "reserve_switch", "prototype_id": rpid, "condition": cond, "passed": val_r["passed"], "violations": val_r["violations"]})
                if not val_r["passed"]:
                    raise ManzaiM4GuardError(f"RESERVE_REVISION_FAILED:{rpid}:{cond}:{val_r['violations']}")
                cond_outputs[cond] = out_r
            active_bp = res_bp
            cell_audit["used_reserve"] = True
            cell_audit["final_prototype_id"] = rpid
            reserve_switches += 1

        rev_rec = {
            "primary_prototype_id": pid,
            "prototype_id": active_bp["prototype_id"],
            "premise_family_id": active_bp["premise_family_id"],
            "engine_primary": active_bp["engine_primary"],
            "revision_opportunity": active_bp["revision_opportunity"],
            "is_reserve_used": cell_audit["used_reserve"],
            "editable_turn_ids": active_bp["editable_turn_ids"],
            "base_turns": active_bp["turns"],
            "view_order": view_orders[active_bp["prototype_id"]],
            "conditions": cond_outputs,
            "audit": cell_audit,
        }
        _append_jsonl_lf(progress_path, rev_rec)
        accepted_revisions.append(rev_rec)
        audit_entries.append(cell_audit)

    # 3. Freeze stimulus lock, assignment key, and PUBLIC_BLIND packs
    rng = random.Random(seed + 202)
    # Map primary_prototype_id -> accepted revision (preserves pre-fixed diag Block A / B!)
    rev_by_primary = {r["primary_prototype_id"]: r for r in accepted_revisions}
    block_a_prim = list(bp_doc.get("diag_subset_block_a") or [])
    block_b_prim = list(bp_doc.get("diag_subset_block_b") or [])

    def _build_blind_comparison(
        rev_list: list[dict[str, Any]],
        cond_left_target: str,
        cond_right_target: str,
        id_prefix: str,
        comparison_name: str,
        block_tag_map: dict[str, str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
        n = len(rev_list)
        half = n // 2
        a_is_left_flags = [True] * half + [False] * (n - half)
        rng.shuffle(a_is_left_flags)
        shuffled = list(rev_list)
        rng.shuffle(shuffled)
        blind_list: list[dict[str, Any]] = []
        key_map: dict[str, dict[str, Any]] = {}
        for i, (rev, a_is_left) in enumerate(zip(shuffled, a_is_left_flags), start=1):
            pair_id = f"{id_prefix}_{i:02d}"
            c_left_md = format_script_markdown(rev["conditions"][cond_left_target]["validation"]["revised_turns"])
            c_right_md = format_script_markdown(rev["conditions"][cond_right_target]["validation"]["revised_turns"])
            if a_is_left:
                s_a, s_b = c_left_md, c_right_md
                a_cond, b_cond = cond_left_target, cond_right_target
            else:
                s_a, s_b = c_right_md, c_left_md
                a_cond, b_cond = cond_right_target, cond_left_target
            blind_list.append({"pair_id": pair_id, "script_A": s_a, "script_B": s_b})
            entry = {
                "pair_id": pair_id,
                "comparison": comparison_name,
                "primary_prototype_id": rev["primary_prototype_id"],
                "prototype_id": rev["prototype_id"],
                "engine_primary": rev["engine_primary"],
                "revision_opportunity": rev["revision_opportunity"],
                "A_condition": a_cond,
                "B_condition": b_cond,
            }
            if block_tag_map is not None:
                entry["diag_block"] = block_tag_map.get(rev["primary_prototype_id"], "UNKNOWN")
            key_map[pair_id] = entry
        return blind_list, key_map

    # Core comparisons: G3 vs G5 (32) and G3 vs G0 (32) -> merged into opaque CORE_01..64
    b35, k35 = _build_blind_comparison(accepted_revisions, "G3", "G5", "TMP35", "G3_vs_G5")
    b30, k30 = _build_blind_comparison(accepted_revisions, "G3", "G0", "TMP30", "G3_vs_G0")
    combined_core = [(b, k35[b["pair_id"]]) for b in b35] + [(b, k30[b["pair_id"]]) for b in b30]
    rng.shuffle(combined_core)
    core_blind_pairs: list[dict[str, Any]] = []
    core_key_entries: dict[str, dict[str, Any]] = {}
    for idx, (b_item, k_item) in enumerate(combined_core, start=1):
        new_id = f"M4P_{idx:02d}"
        core_blind_pairs.append({"pair_id": new_id, "script_A": b_item["script_A"], "script_B": b_item["script_B"]})
        k_copy = dict(k_item)
        k_copy["pair_id"] = new_id
        core_key_entries[new_id] = k_copy

    # Diagnostic comparison: G5 vs G0 (Block A 8 + Block B 8)
    block_map = {p: "A" for p in block_a_prim}
    block_map.update({p: "B" for p in block_b_prim})
    diag_revs_a = [rev_by_primary[p] for p in block_a_prim if p in rev_by_primary]
    diag_revs_b = [rev_by_primary[p] for p in block_b_prim if p in rev_by_primary]
    bd_a, kd_a = _build_blind_comparison(diag_revs_a, "G5", "G0", "M4DA", "G5_vs_G0", block_tag_map=block_map)
    bd_b, kd_b = _build_blind_comparison(diag_revs_b, "G5", "G0", "M4DB", "G5_vs_G0", block_tag_map=block_map)
    diag_blind_doc = {
        "schema_version": "PUBLIC_BLIND_DIAG_PACK_V1",
        "block_a_count": len(bd_a),
        "block_b_count": len(bd_b),
        "block_a_pairs": bd_a,
        "block_b_pairs": bd_b,
    }
    diag_key_entries = {**kd_a, **kd_b}

    # ChatGPT Primary G3 vs G5 2-file packs: DISTINCT anonymous IDs and INDEPENDENT orders for AB vs BA!
    cg_ab_pairs: list[dict[str, Any]] = []
    cg_ba_pairs: list[dict[str, Any]] = []
    cg_key_ab: dict[str, dict[str, Any]] = {}
    cg_key_ba: dict[str, dict[str, Any]] = {}

    g35_core_items = [(p, core_key_entries[p["pair_id"]]) for p in core_blind_pairs if core_key_entries[p["pair_id"]]["comparison"] == "G3_vs_G5"]
    ab_order = list(g35_core_items)
    ba_order = list(g35_core_items)
    rng.shuffle(ab_order)
    rng.shuffle(ba_order)

    for idx, (p, k) in enumerate(ab_order, start=1):
        cid = f"CGAB_{idx:02d}"
        cg_ab_pairs.append({"pair_id": cid, "script_A": p["script_A"], "script_B": p["script_B"]})
        cg_key_ab[cid] = {
            "pair_id": cid,
            "core_pair_id": p["pair_id"],
            "prototype_id": k["prototype_id"],
            "engine_primary": k["engine_primary"],
            "presentation_order": "AB",
            "shown_A_condition": k["A_condition"],
            "shown_B_condition": k["B_condition"],
        }

    for idx, (p, k) in enumerate(ba_order, start=1):
        cid = f"CGBA_{idx:02d}"
        cg_ba_pairs.append({"pair_id": cid, "script_A": p["script_B"], "script_B": p["script_A"]})
        cg_key_ba[cid] = {
            "pair_id": cid,
            "core_pair_id": p["pair_id"],
            "prototype_id": k["prototype_id"],
            "engine_primary": k["engine_primary"],
            "presentation_order": "BA",
            "shown_A_condition": k["B_condition"],
            "shown_B_condition": k["A_condition"],
        }

    core_blind_doc = {
        "schema_version": "PUBLIC_BLIND_CORE_PACK_V1",
        "pair_count": len(core_blind_pairs),
        "pairs": core_blind_pairs,
    }
    cg_ab_md = _build_chatgpt_m4_blind_markdown(cg_ab_pairs, "AB")
    cg_ba_md = _build_chatgpt_m4_blind_markdown(cg_ba_pairs, "BA")

    leak_ok, leak_errs = validate_public_blind_zero_leak(
        json_docs=[core_blind_doc, diag_blind_doc],
        markdown_texts=[cg_ab_md, cg_ba_md],
    )
    if not leak_ok:
        raise ManzaiM4GuardError(f"PUBLIC_BLIND_LEAK_DETECTED:{leak_errs}")

    # Persist all 3 zones
    _write_json_lf(
        zones["PRIVATE_SOURCE"] / "revisions_g0_g3_g5_32.json",
        {
            "schema_version": "JC03_M4_REVISIONS_32_V1",
            "experiment_id": EXPERIMENT_ID,
            "seed": seed,
            "count": len(accepted_revisions),
            "revisions": accepted_revisions,
        },
    )
    final_violations = sum(
        0 if r["conditions"][c]["validation"]["passed"] else len(r["conditions"][c]["validation"]["violations"])
        for r in accepted_revisions
        for c in CONDITIONS
    )
    _write_json_lf(
        zones["PRIVATE_SOURCE"] / "generation_audit.json",
        {
            "schema_version": "JC03_M4_GENERATION_AUDIT_V1",
            "experiment_id": EXPERIMENT_ID,
            "accepted_count": len(accepted_revisions),
            "final_constraint_violations": final_violations,
            "repair_reserve_calls_used": repair_used,
            "max_repair_budget": max_repair_budget,
            "reserve_switches": reserve_switches,
            "resumed_skipped": resumed_skipped,
            "tech_retries": total_tech_retries,
            "entries": audit_entries,
        },
    )
    _write_json_lf(
        zones["PRIVATE_KEY"] / "assignment_key_private.json",
        {
            "schema_version": "JC03_M4_ASSIGNMENT_KEY_PRIVATE_V1",
            "experiment_id": EXPERIMENT_ID,
            "seed": seed,
            "core_entries": core_key_entries,
            "diag_entries": diag_key_entries,
            "chatgpt_ab_entries": cg_key_ab,
            "chatgpt_ba_entries": cg_key_ba,
        },
    )
    core_sha = _write_json_lf(zones["PUBLIC_BLIND"] / "blind_pack_m4_core.json", core_blind_doc)
    diag_sha = _write_json_lf(zones["PUBLIC_BLIND"] / "blind_pack_m4_diag.json", diag_blind_doc)
    ab_sha = _write_text_lf(zones["PUBLIC_BLIND"] / "chatgpt_m4_primary_AB_only.md", cg_ab_md)
    ba_sha = _write_text_lf(zones["PUBLIC_BLIND"] / "chatgpt_m4_primary_BA_only.md", cg_ba_md)

    return {
        "status": "PASS",
        "mode": "gen-revisions",
        "accepted_count": len(accepted_revisions),
        "repair_reserve_calls_used": repair_used,
        "reserve_switches": reserve_switches,
        "resumed_skipped": resumed_skipped,
        "tech_retries": total_tech_retries,
        "core_blind_sha256": core_sha,
        "diag_blind_sha256": diag_sha,
        "chatgpt_ab_sha256": ab_sha,
        "chatgpt_ba_sha256": ba_sha,
    }


# ---------------------------------------------------------------------------
# Neutral Evaluation Prompt & Modes 3 & 4: eval-core (128) & eval-diag (0/16/32)
# ---------------------------------------------------------------------------


def _build_m4_eval_prompt(pair_id: str, script_a: str, script_b: str) -> str:
    return (
        "あなたは日本語の掛け合い漫才台本を比較評価する審査員です。\n"
        "提示された【台本A】と【台本B】の本文のみから独立に比較評価し、"
        "以下のJSON形式のみを返してください。\n"
        '- preference: "A" / "B" / "TIE" / "UNABLE_TO_JUDGE"（JSONオブジェクトの先頭に配置）\n'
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
        raise ManzaiM4TransientApiError("EVAL_RESPONSE_NOT_DICT")
    pref = parsed.get("preference")
    if pref not in VALID_PREFERENCES:
        raise ManzaiM4TransientApiError(f"INVALID_PREFERENCE:{pref!r}")
    out: dict[str, Any] = {"preference": pref}
    for k in EVAL_SCORE_KEYS:
        v = parsed.get(k)
        if type(v) is not int or not (1 <= v <= 7):
            raise ManzaiM4TransientApiError(f"INVALID_SCORE:{k}:{v!r}")
        out[k] = v
    reason = str(parsed.get("reason") or "").strip()
    if len(reason) > 80:
        reason = reason[:80]
    out["reason"] = reason
    return out


def _mock_m4_eval_call(pair_id: str, script_a: str, script_b: str, model: str) -> dict[str, Any]:
    """Content-only deterministic mock evaluator (never reads assignment key)."""
    if script_a == script_b:
        parsed = {
            "preference": "TIE",
            "comprehension_A": 6,
            "comprehension_B": 6,
            "naturalness_A": 6,
            "naturalness_B": 6,
            "peak_strength_A": 5,
            "peak_strength_B": 5,
            "reason": "両台本は同一内容であり優劣はない。",
        }
    else:
        score_a = script_a.count("！")
        score_b = script_b.count("！")
        if score_a > score_b:
            pref = "A"
            ca, cb, na, nb, pa, pb = 6, 6, 6, 5, 6, 5
        elif score_b > score_a:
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
            "reason": "掛け合いの勢いと反応のキレから総合的に比較判定した。",
        }
    return {
        "model_requested": model,
        "model_version": f"{model}-mock-m4",
        "finish_reason": "STOP",
        "latency_seconds": 0.01,
        "usage_metadata": {"input_tokens": 360, "output_tokens": 90, "thinking_tokens": 60, "total_tokens": 510},
        "parsed": parsed,
    }


def _build_balanced_eval_schedule(pair_ids: list[str], seed: int) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    ordered = list(pair_ids)
    rng.shuffle(ordered)
    n = len(ordered)
    half = n // 2
    first_orders = ["AB"] * half + ["BA"] * (n - half)
    rng.shuffle(first_orders)
    schedule: list[dict[str, Any]] = []
    for pid, first_ord in zip(ordered, first_orders):
        second_ord = "BA" if first_ord == "AB" else "AB"
        for ord_ in (first_ord, second_ord):
            schedule.append(
                {
                    "slot_index": len(schedule) + 1,
                    "pair_id": pid,
                    "presentation_order": ord_,
                    "slot_id": f"{pid}__{ord_}",
                    "first_order_for_pair": first_ord,
                }
            )
    return schedule


def run_mode_eval_core(
    out_root: pathlib.Path,
    model: str = DEFAULT_MODEL,
    seed: int = DEFAULT_SEED,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
    max_output_tokens: int = DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
    dry_run: bool = False,
    api_fn: Any = None,
) -> dict[str, Any]:
    """Run 128 independent blind core slots reading ONLY PUBLIC_BLIND/blind_pack_m4_core.json."""
    zones = prepare_three_zones(out_root)
    pack_path = zones["PUBLIC_BLIND"] / "blind_pack_m4_core.json"
    if not pack_path.is_file():
        raise ManzaiM4GuardError(f"CORE_BLIND_PACK_NOT_FOUND:{pack_path}")
    pack_doc = json.loads(pack_path.read_text(encoding="utf-8"))
    leak_ok, leak_errs = validate_public_blind_zero_leak(json_docs=[pack_doc])
    if not leak_ok:
        raise ManzaiM4GuardError(f"CORE_BLIND_PACK_LEAK:{leak_errs}")

    pairs = pack_doc["pairs"]
    pair_by_id = {p["pair_id"]: p for p in pairs}
    schedule = _build_balanced_eval_schedule([p["pair_id"] for p in pairs], seed=seed)
    base_cap = len(schedule)

    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    eval_log_path = zones["PRIVATE_KEY"] / "eval_log_gemini_core_private.jsonl"
    existing = _read_jsonl(eval_log_path)
    done_slots = {r["slot_id"] for r in existing if isinstance(r.get("slot_id"), str)}
    total_tech_retries = 0

    for item in schedule:
        sid = item["slot_id"]
        if sid in done_slots:
            continue
        p = pair_by_id[item["pair_id"]]
        s_a, s_b = (p["script_A"], p["script_B"]) if item["presentation_order"] == "AB" else (p["script_B"], p["script_A"])
        prompt = _build_m4_eval_prompt(item["pair_id"], s_a, s_b)

        def _invoke() -> dict[str, Any]:
            if api_fn is not None:
                res_raw = api_fn("eval-core", sid, prompt, model, item)
            elif dry_run:
                res_raw = _mock_m4_eval_call(item["pair_id"], s_a, s_b, model)
            else:
                res_raw = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3)
            res_raw["parsed"] = _validate_eval_payload(res_raw.get("parsed"))
            return res_raw

        res, retries = _call_with_bounded_tech_retries(
            budget_path=budget_path,
            mode="eval-core",
            slot_id=sid,
            model=model,
            base_cap=base_cap,
            call_fn=_invoke,
            budget_pool="base",
            max_tech_retries=max_tech_retries,
            max_budget_total=max_budget_total,
        )
        total_tech_retries += retries
        _append_jsonl_lf(
            eval_log_path,
            {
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
            },
        )
        done_slots.add(sid)

    return {
        "status": "PASS",
        "mode": "eval-core",
        "model": model,
        "seed": seed,
        "dry_run": dry_run,
        "completed_slots": len(done_slots),
        "expected_slots": base_cap,
        "tech_retries": total_tech_retries,
        "log_path": str(eval_log_path),
    }


def run_mode_eval_diag(
    out_root: pathlib.Path,
    model: str = DEFAULT_MODEL,
    seed: int = DEFAULT_SEED,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
    max_output_tokens: int = DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
    dry_run: bool = False,
    api_fn: Any = None,
) -> dict[str, Any]:
    """Budget-gated G5 vs G0 diagnostic (16 / 8 / 0 prototypes) reading ONLY budget count & blind diag pack."""
    zones = prepare_three_zones(out_root)
    diag_pack_path = zones["PUBLIC_BLIND"] / "blind_pack_m4_diag.json"
    if not diag_pack_path.is_file():
        raise ManzaiM4GuardError(f"DIAG_BLIND_PACK_NOT_FOUND:{diag_pack_path}")
    diag_doc = json.loads(diag_pack_path.read_text(encoding="utf-8"))
    leak_ok, leak_errs = validate_public_blind_zero_leak(json_docs=[diag_doc])
    if not leak_ok:
        raise ManzaiM4GuardError(f"DIAG_BLIND_PACK_LEAK:{leak_errs}")

    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    eval_log_path = zones["PRIVATE_KEY"] / "eval_log_gemini_diag_private.jsonl"
    existing_logs = _read_jsonl(eval_log_path)
    done_slots = {r["slot_id"] for r in existing_logs if isinstance(r.get("slot_id"), str)}

    total_reserved = len(_read_jsonl(budget_path))
    remaining_budget = max_budget_total - total_reserved

    if remaining_budget >= 32:
        branch = "BLOCK_A_AND_B_16"
        selected_pairs = list(diag_doc["block_a_pairs"]) + list(diag_doc["block_b_pairs"])
    elif remaining_budget >= 16:
        branch = "BLOCK_A_ONLY_8"
        selected_pairs = list(diag_doc["block_a_pairs"])
    else:
        branch = "SKIPPED_INSUFFICIENT_BUDGET_0"
        selected_pairs = []

    if not selected_pairs:
        _append_jsonl_lf(
            eval_log_path,
            {
                "record_type": "DIAG_SKIP_META",
                "branch": branch,
                "total_reserved_before": total_reserved,
                "max_budget_total": max_budget_total,
                "remaining_budget": remaining_budget,
                "reason": "REMAINING_BUDGET_BELOW_16",
            },
        )
        return {
            "status": "SKIPPED",
            "mode": "eval-diag",
            "branch": branch,
            "prototypes_executed": 0,
            "completed_slots": 0,
            "remaining_budget_before": remaining_budget,
            "log_path": str(eval_log_path),
        }

    pair_by_id = {p["pair_id"]: p for p in selected_pairs}
    schedule = _build_balanced_eval_schedule([p["pair_id"] for p in selected_pairs], seed=seed + 77)
    base_cap = len(schedule)
    total_tech_retries = 0

    for item in schedule:
        sid = item["slot_id"]
        if sid in done_slots:
            continue
        p = pair_by_id[item["pair_id"]]
        s_a, s_b = (p["script_A"], p["script_B"]) if item["presentation_order"] == "AB" else (p["script_B"], p["script_A"])
        prompt = _build_m4_eval_prompt(item["pair_id"], s_a, s_b)

        def _invoke() -> dict[str, Any]:
            if api_fn is not None:
                res_raw = api_fn("eval-diag", sid, prompt, model, item)
            elif dry_run:
                res_raw = _mock_m4_eval_call(item["pair_id"], s_a, s_b, model)
            else:
                res_raw = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3)
            res_raw["parsed"] = _validate_eval_payload(res_raw.get("parsed"))
            return res_raw

        res, retries = _call_with_bounded_tech_retries(
            budget_path=budget_path,
            mode="eval-diag",
            slot_id=sid,
            model=model,
            base_cap=base_cap,
            call_fn=_invoke,
            budget_pool="base",
            max_tech_retries=max_tech_retries,
            max_budget_total=max_budget_total,
        )
        total_tech_retries += retries
        _append_jsonl_lf(
            eval_log_path,
            {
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
            },
        )
        done_slots.add(sid)

    return {
        "status": "PASS",
        "mode": "eval-diag",
        "branch": branch,
        "prototypes_executed": len(selected_pairs),
        "completed_slots": len(done_slots),
        "expected_slots": base_cap,
        "remaining_budget_before": remaining_budget,
        "tech_retries": total_tech_retries,
        "log_path": str(eval_log_path),
    }


# ---------------------------------------------------------------------------
# Mode 5: analyze (Exact Sign-Flip, Gatekeeping+Holm, Level 0-3, Homogenization, 10 JSONs)
# ---------------------------------------------------------------------------


def exact_sign_flip_p_two_sided(z_values: list[int]) -> dict[str, Any]:
    """Exact two-sided sign-flip test on integer z_i in {-2, -1, 0, +1, +2} using math.comb."""
    for z in z_values:
        if type(z) is not int or z not in (-2, -1, 0, 1, 2):
            raise ManzaiM4GuardError(f"INVALID_Z_FOR_SIGN_FLIP:{z!r}")
    a = sum(1 for z in z_values if abs(z) == 1)
    b = sum(1 for z in z_values if abs(z) == 2)
    s_obs = sum(z_values)
    abs_obs = abs(s_obs)
    total = 1 << (a + b)
    if a + b == 0:
        return {
            "a_abs1": 0,
            "b_abs2": 0,
            "observed_sum_z": 0,
            "extreme_outcomes": 1,
            "total_outcomes": 1,
            "min_attainable_p": 1.0,
            "p_two_sided": 1.0,
        }
    extreme = 0
    for k in range(a + 1):
        wa = math.comb(a, k)
        sa = 2 * k - a
        for m in range(b + 1):
            if abs(sa + 2 * (2 * m - b)) >= abs_obs:
                extreme += wa * math.comb(b, m)
    return {
        "a_abs1": a,
        "b_abs2": b,
        "observed_sum_z": s_obs,
        "extreme_outcomes": extreme,
        "total_outcomes": total,
        "min_attainable_p": min(1.0, 2.0 / total),
        "p_two_sided": extreme / total,
    }


def exact_sign_test_two_sided(z_values: list[int]) -> dict[str, Any]:
    n_pos = sum(1 for z in z_values if z > 0)
    n_neg = sum(1 for z in z_values if z < 0)
    n_nz = n_pos + n_neg
    if n_nz == 0:
        return {"n_pos": 0, "n_neg": 0, "n_nonzero": 0, "p_two_sided": 1.0}
    k_min = min(n_pos, n_neg)
    tail = sum(math.comb(n_nz, k) for k in range(k_min + 1))
    return {"n_pos": n_pos, "n_neg": n_neg, "n_nonzero": n_nz, "p_two_sided": min(1.0, 2.0 * tail / (1 << n_nz))}


def _exact_sign_flip_float_permutation(values: list[float], reps: int = 10000, seed: int = DEFAULT_SEED) -> float:
    """Two-sided sign-flip permutation p-value for continuous prototype-level differences."""
    nz = [v for v in values if abs(v) > 1e-12]
    if not nz:
        return 1.0
    obs = abs(sum(nz))
    rng = random.Random(seed)
    extreme = 0
    for _ in range(reps):
        s = sum(v if rng.getrandbits(1) else -v for v in nz)
        if abs(s) >= obs - 1e-12:
            extreme += 1
    return (extreme + 1) / (reps + 1)


def _bootstrap_ci_mean(values: list[float], reps: int, seed: int) -> dict[str, Any]:
    n = len(values)
    if n == 0 or reps <= 0:
        return {"reps": reps, "seed": seed, "ci_low": None, "ci_high": None}
    rng = random.Random(seed)
    choices = rng.choices
    inv_n = 1.0 / n
    means = [sum(choices(values, k=n)) * inv_n for _ in range(reps)]
    means.sort()
    return {
        "reps": reps,
        "seed": seed,
        "ci_low": means[int(math.floor(0.025 * (reps - 1)))],
        "ci_high": means[int(math.ceil(0.975 * (reps - 1)))],
    }


def _classify_6state(y_ab: int | None, y_ba: int | None, pos_label: str, neg_label: str) -> str:
    if y_ab is None or y_ba is None:
        return "UTJ_MISSING"
    pair = sorted((y_ab, y_ba), reverse=True)
    if pair == [1, 1]:
        return f"{pos_label}/{pos_label}"
    if pair == [1, 0]:
        return f"{pos_label}/TIE"
    if pair == [0, 0]:
        return "TIE/TIE"
    if pair == [1, -1]:
        return f"{pos_label}/{neg_label}"
    if pair == [0, -1]:
        return f"{neg_label}/TIE"
    return f"{neg_label}/{neg_label}"


def evaluate_comparison_records(
    records: list[dict[str, Any]],
    key_entries: dict[str, dict[str, Any]],
    pos_cond: str,
    neg_cond: str,
    bootstrap_reps: int,
    seed: int,
    require_all_pairs: bool = True,
) -> dict[str, Any]:
    """Evaluate one pairwise comparison (e.g. G3 vs G5, G3 vs G0, or G5 vs G0) with UTJ separation."""
    by_slot: dict[tuple[str, str], dict[str, Any]] = {}
    for rec in records:
        pid = rec.get("pair_id")
        ord_ = rec.get("presentation_order")
        if pid not in key_entries:
            continue
        if (pid, ord_) in by_slot:
            raise ManzaiM4GuardError(f"DUPLICATE_EVAL_SLOT:{pid}:{ord_}")
        by_slot[(pid, ord_)] = rec

    target_pids = sorted(key_entries.keys())
    if require_all_pairs:
        expected = {(pid, o) for pid in target_pids for o in ("AB", "BA")}
        missing = expected - set(by_slot.keys())
        if missing:
            raise ManzaiM4GuardError(f"INCOMPLETE_SLOTS:{pos_cond}_vs_{neg_cond}:missing={len(missing)}")
    else:
        target_pids = [pid for pid in target_pids if (pid, "AB") in by_slot and (pid, "BA") in by_slot]

    state_keys = (
        f"{pos_cond}/{pos_cond}",
        f"{pos_cond}/TIE",
        "TIE/TIE",
        f"{pos_cond}/{neg_cond}",
        f"{neg_cond}/TIE",
        f"{neg_cond}/{neg_cond}",
        "UTJ_MISSING",
    )
    state_counts = {k: 0 for k in state_keys}
    choice_counts = {pos_cond: 0, neg_cond: 0, "TIE": 0, "UNABLE_TO_JUDGE": 0}
    non_tie_total = 0
    non_tie_a = 0

    proto_rows: list[dict[str, Any]] = []
    for pid in target_pids:
        kinfo = key_entries[pid]
        ab = by_slot[(pid, "AB")]["result"]
        ba = by_slot[(pid, "BA")]["result"]

        def _map_one(res: dict[str, Any], ord_: str) -> tuple[int | None, dict[str, float]]:
            nonlocal non_tie_total, non_tie_a
            sa, sb = (kinfo["A_condition"], kinfo["B_condition"]) if ord_ == "AB" else (kinfo["B_condition"], kinfo["A_condition"])
            pref = res["preference"]
            if pref in ("A", "B"):
                non_tie_total += 1
                if pref == "A":
                    non_tie_a += 1
            if pref == "A":
                chosen = sa
            elif pref == "B":
                chosen = sb
            elif pref == "TIE":
                chosen = "TIE"
            else:
                chosen = "UNABLE_TO_JUDGE"
            choice_counts[chosen] += 1
            y_val: int | None = None if chosen == "UNABLE_TO_JUDGE" else (1 if chosen == pos_cond else (-1 if chosen == neg_cond else 0))

            diffs: dict[str, float] = {}
            for ax in ("comprehension", "naturalness", "peak_strength"):
                va, vb = float(res[f"{ax}_A"]), float(res[f"{ax}_B"])
                diffs[ax] = (va - vb) if sa == pos_cond else (vb - va)
            return y_val, diffs

        y_ab, d_ab = _map_one(ab, "AB")
        y_ba, d_ba = _map_one(ba, "BA")
        st_label = _classify_6state(y_ab, y_ba, pos_cond, neg_cond)
        state_counts[st_label] += 1

        is_utj = (y_ab is None) or (y_ba is None)
        z_i: int | None = None if is_utj else (int(y_ab) + int(y_ba))
        d_i: float | None = None if z_i is None else (z_i / 2.0)
        consistent = (not is_utj) and (y_ab == y_ba)

        proto_rows.append(
            {
                "pair_id": pid,
                "prototype_id": kinfo["prototype_id"],
                "engine_primary": kinfo["engine_primary"],
                "y_AB": y_ab,
                "y_BA": y_ba,
                "z_i": z_i,
                "D_i": d_i,
                "state": st_label,
                "is_utj_missing": is_utj,
                "position_consistent": consistent,
                "comprehension_diff": (d_ab["comprehension"] + d_ba["comprehension"]) / 2.0,
                "naturalness_diff": (d_ab["naturalness"] + d_ba["naturalness"]) / 2.0,
                "peak_strength_diff": (d_ab["peak_strength"] + d_ba["peak_strength"]) / 2.0,
            }
        )

    valid_rows = [r for r in proto_rows if not r["is_utj_missing"]]
    n_total = len(proto_rows)
    n_valid = len(valid_rows)
    d_vals = [float(r["D_i"]) for r in valid_rows]
    z_vals = [int(r["z_i"]) for r in valid_rows]
    delta_pref = (sum(d_vals) / n_valid) if n_valid > 0 else 0.0
    sign_flip = exact_sign_flip_p_two_sided(z_vals)
    sign_test = exact_sign_test_two_sided(z_vals)
    boot_ci = _bootstrap_ci_mean(d_vals, reps=bootstrap_reps, seed=seed)

    # LOPO
    lopo_vals = [(sum(d_vals) - d_vals[i]) / (n_valid - 1) for i in range(n_valid)] if n_valid > 1 else [delta_pref]
    lopo_min = min(lopo_vals) if lopo_vals else 0.0
    lopo_max = max(lopo_vals) if lopo_vals else 0.0
    if delta_pref > 0:
        lopo_same_sign = all(v > 0 for v in lopo_vals)
    elif delta_pref < 0:
        lopo_same_sign = all(v < 0 for v in lopo_vals)
    else:
        lopo_same_sign = False

    # Leave-One-Engine-Out (LOEO)
    loeo: dict[str, float] = {}
    for eng in ENGINES:
        rem = [float(r["D_i"]) for r in valid_rows if r["engine_primary"] != eng]
        if rem:
            loeo[f"without_{eng}"] = sum(rem) / len(rem)

    pos_cons_count = sum(1 for r in valid_rows if r["position_consistent"])
    peak_diffs = [r["peak_strength_diff"] for r in proto_rows]
    peak_mean = (sum(peak_diffs) / n_total) if n_total else 0.0
    peak_p = _exact_sign_flip_float_permutation(peak_diffs, reps=min(10000, max(1000, bootstrap_reps)), seed=seed + 33)

    return {
        "comparison": f"{pos_cond}_vs_{neg_cond}",
        "n_prototypes_total": n_total,
        "n_prototypes_valid": n_valid,
        "n_prototypes_utj_missing": n_total - n_valid,
        "Delta_pref": delta_pref,
        "sum_z": sum(z_vals),
        "exact_sign_flip": sign_flip,
        "exact_sign_test": sign_test,
        "bootstrap_ci_95": boot_ci,
        "lopo": {"min": lopo_min, "max": lopo_max, "all_same_sign": lopo_same_sign},
        "loeo": loeo,
        "ab_ba_6state_counts": state_counts,
        "position_consistency_count": pos_cons_count,
        "position_consistency_rate": (pos_cons_count / n_valid) if n_valid else 0.0,
        "non_tie_a_side_rate": (non_tie_a / non_tie_total) if non_tie_total else None,
        "choice_counts": choice_counts,
        "secondary_axes": {
            "comprehension_diff_mean": (sum(r["comprehension_diff"] for r in proto_rows) / n_total) if n_total else 0.0,
            "naturalness_diff_mean": (sum(r["naturalness_diff"] for r in proto_rows) / n_total) if n_total else 0.0,
            "peak_strength_diff_mean": peak_mean,
            "peak_strength_p_two_sided": peak_p,
        },
        "per_prototype": proto_rows,
    }


def compute_symmetric_level_verdict(
    primary_stats: dict[str, Any],
    integrity_pass: bool,
) -> dict[str, Any]:
    """Two-sided symmetric Level 0-3 verdict for G3 vs G5."""
    delta = float(primary_stats["Delta_pref"])
    sum_z = int(primary_stats["sum_z"])
    p_val = float(primary_stats["exact_sign_flip"]["p_two_sided"])
    pos_cons = int(primary_stats["position_consistency_count"])
    lopo_same = bool(primary_stats["lopo"]["all_same_sign"])

    if not integrity_pass or abs(delta) < 1e-12:
        return {
            "level": 0,
            "label": "NO_NET_PREFERENCE_DIRECTION",
            "direction": "NONE",
            "integrity_pass": integrity_pass,
            "level2_checks": {
                "abs_delta_ge_0_25": False,
                "abs_sum_z_ge_16": False,
                "lopo_same_sign": False,
                "position_consistency_ge_26": pos_cons >= 26,
                "integrity_pass": integrity_pass,
            },
            "p_two_sided_lt_0_05": p_val < 0.05,
        }

    direction = "ADVANTAGE" if delta > 0 else "DISADVANTAGE"
    l2_checks = {
        "abs_delta_ge_0_25": abs(delta) >= 0.25,
        "abs_sum_z_ge_16": abs(sum_z) >= 16,
        "lopo_same_sign": lopo_same,
        "position_consistency_ge_26": pos_cons >= 26,
        "integrity_pass": integrity_pass,
    }
    l2_ok = all(l2_checks.values())
    l3_ok = l2_ok and (p_val < 0.05)

    if l3_ok:
        level = 3
        label = f"STATISTICALLY_SUPPORTED_G3_{direction}"
    elif l2_ok:
        level = 2
        label = f"PRACTICALLY_MEANINGFUL_G3_{direction}"
    else:
        level = 1
        label = f"DESCRIPTIVE_G3_{direction}"

    return {
        "level": level,
        "label": label,
        "direction": direction,
        "integrity_pass": integrity_pass,
        "level2_checks": l2_checks,
        "p_two_sided_lt_0_05": p_val < 0.05,
    }


def _levenshtein_normalized(a: str, b: str) -> float:
    if a == b:
        return 0.0
    la, lb = len(a), len(b)
    if la == 0 or lb == 0:
        return 1.0
    prev = list(range(lb + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i] + [0] * lb
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[lb] / max(la, lb)


def _char_ngrams(text: str, ns: tuple[int, ...] = (2, 3, 4)) -> list[str]:
    clean = re.sub(r"\s+", "", text)
    grams: list[str] = []
    for n in ns:
        if len(clean) >= n:
            grams.extend(clean[i : i + n] for i in range(len(clean) - n + 1))
    return grams


def _tfidf_mean_pairwise_cosine(texts: list[str]) -> tuple[float, list[float]]:
    """Compute mean pairwise char 2-4-gram TF-IDF cosine similarity and per-prototype mean similarity."""
    n = len(texts)
    if n < 2:
        return 0.0, [0.0] * n
    doc_tfs: list[collections.Counter[str]] = []
    df: collections.Counter[str] = collections.Counter()
    for txt in texts:
        cnt = collections.Counter(_char_ngrams(txt))
        doc_tfs.append(cnt)
        for g in cnt:
            df[g] += 1

    vecs: list[dict[str, float]] = []
    norms: list[float] = []
    for cnt in doc_tfs:
        vec: dict[str, float] = {}
        sq = 0.0
        for g, tf in cnt.items():
            w = float(tf) * (math.log((n + 1.0) / (df[g] + 1.0)) + 1.0)
            vec[g] = w
            sq += w * w
        vecs.append(vec)
        norms.append(math.sqrt(sq) if sq > 0 else 1.0)

    per_proto = [0.0] * n
    pair_sum = 0.0
    pair_cnt = 0
    for i in range(n):
        vi, ni = vecs[i], norms[i]
        for j in range(i + 1, n):
            vj, nj = vecs[j], norms[j]
            # iterate smaller dict
            small, large = (vi, vj) if len(vi) <= len(vj) else (vj, vi)
            dot = sum(w * large.get(k, 0.0) for k, w in small.items())
            cos = dot / (ni * nj)
            per_proto[i] += cos
            per_proto[j] += cos
            pair_sum += cos
            pair_cnt += 1
    per_proto = [s / (n - 1) for s in per_proto]
    return (pair_sum / pair_cnt) if pair_cnt else 0.0, per_proto


def _distinct_n(texts: list[str], n: int) -> float:
    all_g: list[str] = []
    for t in texts:
        all_g.extend(_char_ngrams(t, ns=(n,)))
    return (len(set(all_g)) / len(all_g)) if all_g else 0.0


def _explanation_proxy_rate(texts: list[str]) -> float:
    if not texts:
        return 0.0
    hits = sum(sum(t.count(w) for w in EXPLANATION_PROXY_DICT) for t in texts)
    return hits / len(texts)


def _compute_edit_and_candidate_metrics(
    revisions: list[dict[str, Any]],
    seed: int,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Compute Priority 3 homogenization/edit metrics, candidate diversity, and compute audit."""
    def _window_text(turns: list[dict[str, Any]], eids: list[int]) -> str:
        return "\n".join(str(turns[i]["text"]).strip() for i in sorted(eids))

    win_texts: dict[str, list[str]] = {"Base": [], "G0": [], "G3": [], "G5": []}
    lev_vs_base: dict[str, list[float]] = {"G0": [], "G3": [], "G5": []}
    lev_g3_g5: list[float] = []
    changed_rates: dict[str, list[float]] = {"G0": [], "G3": [], "G5": []}
    unchanged_counts: dict[str, int] = {"G0": 0, "G3": 0, "G5": 0}
    identical_g3_g5 = 0

    cand_div: dict[str, list[float]] = {"G3": [], "G5": []}
    sel_types: dict[str, collections.Counter[str]] = {"G3": collections.Counter(), "G5": collections.Counter()}
    sel_cids: dict[str, collections.Counter[str]] = {"G3": collections.Counter(), "G5": collections.Counter()}
    telemetry_lists: dict[str, dict[str, list[float]]] = {
        c: collections.defaultdict(list) for c in CONDITIONS
    }

    for r in revisions:
        eids = sorted(r["editable_turn_ids"])
        base_t = _window_text(r["base_turns"], eids)
        win_texts["Base"].append(base_t)
        cond_win: dict[str, str] = {}
        for c in CONDITIONS:
            cdata = r["conditions"][c]
            rev_turns = cdata["validation"]["revised_turns"]
            wt = _window_text(rev_turns, eids)
            cond_win[c] = wt
            win_texts[c].append(wt)
            lev_vs_base[c].append(_levenshtein_normalized(base_t, wt))
            chg = int(cdata["validation"]["metrics"]["changed_turn_count"])
            changed_rates[c].append(chg / len(eids))
            if chg == 0:
                unchanged_counts[c] += 1

            tel = cdata.get("telemetry") or {}
            for tk in ("input_tokens", "output_tokens", "thinking_tokens", "total_tokens", "latency_seconds"):
                telemetry_lists[c][tk].append(float(tel.get(tk, 0.0)))

            if c in ("G3", "G5"):
                parsed = cdata["parsed"]
                sel_types[c][str(parsed.get("selection_type"))] += 1
                for sid in parsed.get("selected_candidate_ids") or []:
                    sel_cids[c][str(sid)] += 1
                c_texts: list[str] = []
                for cand in parsed.get("candidate_edits") or []:
                    c_turns, _ = apply_final_edits(r["base_turns"], eids, cand.get("edits"))
                    if c_turns is not None:
                        c_texts.append(_window_text(c_turns, eids))
                if len(c_texts) == 3:
                    d12 = _levenshtein_normalized(c_texts[0], c_texts[1])
                    d13 = _levenshtein_normalized(c_texts[0], c_texts[2])
                    d23 = _levenshtein_normalized(c_texts[1], c_texts[2])
                    cand_div[c].append((d12 + d13 + d23) / 3.0)

        lev_g3_g5.append(_levenshtein_normalized(cond_win["G3"], cond_win["G5"]))
        if cond_win["G3"] == cond_win["G5"]:
            identical_g3_g5 += 1

    # TF-IDF cosine similarity + Delta_Homogeneity + prototype-level permutation test & jackknife
    hom_scores: dict[str, float] = {}
    hom_per_proto: dict[str, list[float]] = {}
    for k in ("Base", "G0", "G3", "G5"):
        mean_cos, pp = _tfidf_mean_pairwise_cosine(win_texts[k])
        hom_scores[k] = mean_cos
        hom_per_proto[k] = pp

    delta_hom_g3_g5_pp = [g3 - g5 for g3, g5 in zip(hom_per_proto["G3"], hom_per_proto["G5"])]
    n_p = len(delta_hom_g3_g5_pp)
    jk_means = [(sum(delta_hom_g3_g5_pp) - delta_hom_g3_g5_pp[i]) / (n_p - 1) for i in range(n_p)] if n_p > 1 else [0.0]
    jk_avg = sum(jk_means) / len(jk_means)
    jk_se = math.sqrt(((n_p - 1) / n_p) * sum((m - jk_avg) ** 2 for m in jk_means)) if n_p > 1 else 0.0

    edit_metrics = {
        "schema_version": "JC03_M4_EDIT_METRICS_V1",
        "homogeneity_tfidf_cosine": {
            **hom_scores,
            "Delta_Homogeneity_G3_vs_Base": hom_scores["G3"] - hom_scores["Base"],
            "Delta_Homogeneity_G5_vs_Base": hom_scores["G5"] - hom_scores["Base"],
            "Delta_Homogeneity_G3_vs_G5": hom_scores["G3"] - hom_scores["G5"],
            "G3_vs_G5_permutation_p_two_sided": _exact_sign_flip_float_permutation(delta_hom_g3_g5_pp, reps=5000, seed=seed + 55),
            "G3_vs_G5_jackknife_se": jk_se,
        },
        "normalized_levenshtein_vs_base": {c: (sum(v) / len(v) if v else 0.0) for c, v in lev_vs_base.items()},
        "normalized_levenshtein_G3_vs_G5_mean": (sum(lev_g3_g5) / len(lev_g3_g5)) if lev_g3_g5 else 0.0,
        "identical_G3_G5_count": identical_g3_g5,
        "distinct_2": {k: _distinct_n(win_texts[k], 2) for k in ("Base", "G0", "G3", "G5")},
        "distinct_3": {k: _distinct_n(win_texts[k], 3) for k in ("Base", "G0", "G3", "G5")},
        "changed_utterance_rate": {c: (sum(v) / len(v) if v else 0.0) for c, v in changed_rates.items()},
        "unchanged_prototype_count": unchanged_counts,
        "explanation_proxy_per_prototype": {k: _explanation_proxy_rate(win_texts[k]) for k in ("Base", "G0", "G3", "G5")},
    }

    n_rev = len(revisions) or 1
    candidate_metrics = {
        "schema_version": "JC03_M4_CANDIDATE_METRICS_V1",
        "candidate_diversity_mean_levenshtein": {c: (sum(v) / len(v) if v else 0.0) for c, v in cand_div.items()},
        "selection_type_counts": {c: dict(sel_types[c]) for c in ("G3", "G5")},
        "selection_type_rates": {
            c: {st: sel_types[c].get(st, 0) / n_rev for st in SELECTION_TYPES} for c in ("G3", "G5")
        },
        "selected_candidate_id_counts": {c: dict(sel_cids[c]) for c in ("G3", "G5")},
    }

    # Compute audit: G3 / G5 median ratios and warning flags
    medians: dict[str, dict[str, float]] = {}
    for c in CONDITIONS:
        medians[c] = {
            tk: float(statistics.median(telemetry_lists[c][tk])) if telemetry_lists[c][tk] else 0.0
            for tk in ("input_tokens", "output_tokens", "thinking_tokens", "total_tokens", "latency_seconds")
        }
    g3_g5_ratios: dict[str, float | None] = {}
    warnings: list[str] = []
    for tk, (lo, hi) in COMPUTE_WARNING_BANDS.items():
        m3 = medians["G3"][tk]
        m5 = medians["G5"][tk]
        ratio = (m3 / m5) if m5 > 0 else None
        g3_g5_ratios[tk] = ratio
        if ratio is not None and not (lo <= ratio <= hi):
            warnings.append(f"COMPUTE_RATIO_OUT_OF_BAND:{tk}:ratio={ratio:.4f},band=[{lo},{hi}]")

    compute_audit = {
        "schema_version": "JC03_M4_COMPUTE_AUDIT_V1",
        "medians_by_condition": medians,
        "g3_over_g5_median_ratios": g3_g5_ratios,
        "warning_bands": {k: list(v) for k, v in COMPUTE_WARNING_BANDS.items()},
        "warnings": warnings,
        "within_all_bands": len(warnings) == 0,
    }
    return edit_metrics, candidate_metrics, compute_audit


def _load_chatgpt_m4_files(
    ab_path: pathlib.Path,
    ba_path: pathlib.Path,
    cg_key_ab: dict[str, dict[str, Any]],
    cg_key_ba: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Load ChatGPT AB-only & BA-only JSONs (distinct anonymous IDs) and align to core G3 vs G5 pairs."""
    def _extract(path: pathlib.Path, exp_ord: str) -> list[dict[str, Any]]:
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw if isinstance(raw, list) else (raw.get("evaluations") or raw.get("results") or raw.get("items") or [])
        out: list[dict[str, Any]] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            pid = str(it.get("pair_id") or "").strip()
            ord_ = str(it.get("presentation_order") or exp_ord).strip().upper()
            if ord_ != exp_ord:
                raise ManzaiM4GuardError(f"CHATGPT_ORDER_MISMATCH:{path}:{pid}:expected={exp_ord},got={ord_}")
            out.append({"pair_id": pid, "presentation_order": ord_, "result": _validate_eval_payload(it)})
        return out

    ab_items = _extract(ab_path, "AB")
    ba_items = _extract(ba_path, "BA")

    # Map distinct CGAB_xx / CGBA_xx back to core_pair_id for unified 32-prototype AB/BA evaluation
    unified_records: list[dict[str, Any]] = []
    unified_key: dict[str, dict[str, Any]] = {}

    for it in ab_items:
        k = cg_key_ab.get(it["pair_id"])
        if k is None:
            raise ManzaiM4GuardError(f"UNKNOWN_CHATGPT_AB_PAIR_ID:{it['pair_id']}")
        cpid = k["core_pair_id"]
        unified_key[cpid] = {
            "pair_id": cpid,
            "prototype_id": k["prototype_id"],
            "engine_primary": k["engine_primary"],
            "A_condition": k["shown_A_condition"],
            "B_condition": k["shown_B_condition"],
        }
        unified_records.append({"pair_id": cpid, "presentation_order": "AB", "result": it["result"]})

    for it in ba_items:
        k = cg_key_ba.get(it["pair_id"])
        if k is None:
            raise ManzaiM4GuardError(f"UNKNOWN_CHATGPT_BA_PAIR_ID:{it['pair_id']}")
        cpid = k["core_pair_id"]
        unified_records.append({"pair_id": cpid, "presentation_order": "BA", "result": it["result"]})

    return unified_records, unified_key


def _render_m4_public_report_md(
    primary: dict[str, Any],
    secondary: dict[str, Any],
    diag: dict[str, Any],
    cross: dict[str, Any],
    edit_m: dict[str, Any],
    cand_m: dict[str, Any],
    comp_a: dict[str, Any],
    verdict: dict[str, Any],
) -> str:
    """Render PUBLIC_BLIND/m4_final_report_public.md (zero script dialogue text)."""
    lines = [
        "# JCREATIVE_03 Manzai M4 Six-Role ToT Final Analysis Report (Public / Zero Script Text)",
        "",
        f"- **Experiment ID**: `{EXPERIMENT_ID}`",
        f"- **Final Verdict**: **Level {verdict['level']} — `{verdict['label']}`**",
        f"- **Cross-Family Flag**: `{cross['replication_flag']}`",
        "",
        "## 1. Primary Endpoint (G3 vs G5, 32 Prototypes)",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Delta_35 | `{primary['Delta_pref']:+.4f}` (sum_z={primary['sum_z']}) |",
        f"| Exact Sign-Flip p (two-sided) | `{primary['exact_sign_flip']['p_two_sided']:.6g}` (min_p={primary['exact_sign_flip']['min_attainable_p']:.6g}) |",
        f"| Exact Sign Test p (two-sided) | `{primary['exact_sign_test']['p_two_sided']:.6g}` (+{primary['exact_sign_test']['n_pos']} / -{primary['exact_sign_test']['n_neg']}) |",
        f"| Prototype Bootstrap 95% CI | `[{primary['bootstrap_ci_95']['ci_low']:+.4f}, {primary['bootstrap_ci_95']['ci_high']:+.4f}]` |",
        f"| Position Consistency | `{primary['position_consistency_count']}/{primary['n_prototypes_valid']}` (`{primary['position_consistency_rate']:.3f}`) |",
        f"| LOPO [min, max] | `[{primary['lopo']['min']:+.4f}, {primary['lopo']['max']:+.4f}]` (same_sign={primary['lopo']['all_same_sign']}) |",
        f"| UTJ Missing Prototypes | `{primary['n_prototypes_utj_missing']}` |",
        "",
        "## 2. Fixed Gatekeeping + Holm Key Secondaries",
        "",
        f"- **Gatekeeping Status**: `{secondary['gatekeeping_status']}`",
        f"- **G3 vs G0 Delta_30**: `{secondary['g3_vs_g0']['Delta_pref']:+.4f}` (raw p=`{secondary['g3_vs_g0']['exact_sign_flip']['p_two_sided']:.6g}`)",
        f"- **G3 vs G5 Peak Diff**: `{secondary['g3_vs_g5_peak']['mean_diff']:+.4f}` (raw p=`{secondary['g3_vs_g5_peak']['p_two_sided']:.6g}`)",
        "",
        "## 3. Mechanism Diagnostic (G5 vs G0)",
        "",
        f"- **Executed Prototypes**: `{diag['executed_prototypes']}`",
        f"- **Non-transitive Triangle Cycle**: `{diag['non_transitive_cycle']}`",
        "",
        "## 4. Homogenization, Edit Distance, Candidate Diversity & Compute Audit",
        "",
        f"- **Delta_Homogeneity (G3 vs G5)**: `{edit_m['homogeneity_tfidf_cosine']['Delta_Homogeneity_G3_vs_G5']:+.5f}` (perm p=`{edit_m['homogeneity_tfidf_cosine']['G3_vs_G5_permutation_p_two_sided']:.4f}`)",
        f"- **Mean Normalized Levenshtein (G3 vs G5)**: `{edit_m['normalized_levenshtein_G3_vs_G5_mean']:.4f}`",
        f"- **Candidate Diversity (G3 / G5)**: `{cand_m['candidate_diversity_mean_levenshtein']['G3']:.4f} / {cand_m['candidate_diversity_mean_levenshtein']['G5']:.4f}`",
        f"- **Compute Within All Bands**: `{comp_a['within_all_bands']}` (warnings={len(comp_a['warnings'])})",
        "",
    ]
    return "\n".join(lines)


def run_mode_analyze(
    out_root: pathlib.Path,
    bootstrap_reps: int = DEFAULT_BOOTSTRAP_REPS,
    seed: int = DEFAULT_SEED,
    chatgpt_ab_json: pathlib.Path | None = None,
    chatgpt_ba_json: pathlib.Path | None = None,
) -> dict[str, Any]:
    zones = prepare_three_zones(out_root)
    key_path = zones["PRIVATE_KEY"] / "assignment_key_private.json"
    core_log_path = zones["PRIVATE_KEY"] / "eval_log_gemini_core_private.jsonl"
    diag_log_path = zones["PRIVATE_KEY"] / "eval_log_gemini_diag_private.jsonl"
    rev_path = zones["PRIVATE_SOURCE"] / "revisions_g0_g3_g5_32.json"
    audit_path = zones["PRIVATE_SOURCE"] / "generation_audit.json"
    parity_path = zones["PRIVATE_SOURCE"] / "prompt_parity_audit.json"

    if not key_path.is_file():
        raise ManzaiM4GuardError(f"ASSIGNMENT_KEY_NOT_FOUND:{key_path}")
    if not core_log_path.is_file():
        raise ManzaiM4GuardError(f"CORE_EVAL_LOG_NOT_FOUND:{core_log_path}")

    key_doc = json.loads(key_path.read_text(encoding="utf-8"))
    core_key = key_doc["core_entries"]
    diag_key = key_doc.get("diag_entries") or {}
    core_records = _read_jsonl(core_log_path)

    # All-at-once 128-slot unblinding guard
    g35_keys = {k: v for k, v in core_key.items() if v["comparison"] == "G3_vs_G5"}
    g30_keys = {k: v for k, v in core_key.items() if v["comparison"] == "G3_vs_G0"}

    primary_stats = evaluate_comparison_records(
        core_records, g35_keys, "G3", "G5", bootstrap_reps=bootstrap_reps, seed=seed, require_all_pairs=True
    )
    g30_stats = evaluate_comparison_records(
        core_records, g30_keys, "G3", "G0", bootstrap_reps=bootstrap_reps, seed=seed + 10, require_all_pairs=True
    )

    # Fixed Gatekeeping + Holm across Key Secondaries
    gate_open = primary_stats["exact_sign_flip"]["p_two_sided"] < 0.05
    p_g30 = float(g30_stats["exact_sign_flip"]["p_two_sided"])
    p_peak = float(primary_stats["secondary_axes"]["peak_strength_p_two_sided"])
    holm_items = sorted([("g3_vs_g0_pref", p_g30), ("g3_vs_g5_peak", p_peak)], key=lambda x: x[1])
    holm_adj: dict[str, dict[str, Any]] = {}
    if gate_open:
        p1_adj = min(1.0, holm_items[0][1] * 2.0)
        p2_adj = min(1.0, max(p1_adj, holm_items[1][1] * 1.0))
        holm_adj[holm_items[0][0]] = {"raw_p": holm_items[0][1], "holm_p": p1_adj, "confirmatory_significant": p1_adj < 0.05}
        holm_adj[holm_items[1][0]] = {"raw_p": holm_items[1][1], "holm_p": p2_adj, "confirmatory_significant": p2_adj < 0.05}
    else:
        for name, rp in holm_items:
            holm_adj[name] = {"raw_p": rp, "holm_p": None, "confirmatory_significant": False}

    secondary_doc = {
        "schema_version": "JC03_M4_SECONDARY_RESULTS_V1",
        "gatekeeping_status": "CONFIRMATORY_GATE_OPEN_HOLM_APPLIED" if gate_open else "DESCRIPTIVE_EXPLORATORY_ONLY",
        "primary_p_two_sided": primary_stats["exact_sign_flip"]["p_two_sided"],
        "holm_results": holm_adj,
        "g3_vs_g0": g30_stats,
        "g3_vs_g5_peak": {
            "mean_diff": primary_stats["secondary_axes"]["peak_strength_diff_mean"],
            "p_two_sided": p_peak,
        },
    }

    # Mechanism Diagnostic (G5 vs G0 on executed 16 / 8 / 0 subset + same-subset G3 vs G5, G3 vs G0)
    diag_records = [r for r in _read_jsonl(diag_log_path) if r.get("record_type") != "DIAG_SKIP_META"]
    g50_stats = evaluate_comparison_records(
        diag_records, diag_key, "G5", "G0", bootstrap_reps=bootstrap_reps, seed=seed + 20, require_all_pairs=False
    )
    exec_proto_ids = {r["prototype_id"] for r in g50_stats["per_prototype"]}
    sub_g35 = [r["D_i"] for r in primary_stats["per_prototype"] if r["prototype_id"] in exec_proto_ids and r["D_i"] is not None]
    sub_g30 = [r["D_i"] for r in g30_stats["per_prototype"] if r["prototype_id"] in exec_proto_ids and r["D_i"] is not None]
    d35_sub = (sum(sub_g35) / len(sub_g35)) if sub_g35 else None
    d30_sub = (sum(sub_g30) / len(sub_g30)) if sub_g30 else None
    d50_sub = g50_stats["Delta_pref"] if exec_proto_ids else None

    def _sgn(x: float | None) -> int:
        if x is None or abs(x) < 1e-12:
            return 0
        return 1 if x > 0 else -1

    s35, s50, s30 = _sgn(d35_sub), _sgn(d50_sub), _sgn(d30_sub)
    non_transitive = (s35 != 0) and (s35 == s50) and (s30 == -s35)
    diag_doc = {
        "schema_version": "JC03_M4_STRUCTURE_DIAGNOSTIC_V1",
        "executed_prototypes": len(exec_proto_ids),
        "g5_vs_g0": g50_stats,
        "same_subset_delta_35": d35_sub,
        "same_subset_delta_30": d30_sub,
        "same_subset_delta_50": d50_sub,
        "non_transitive_cycle": non_transitive,
    }

    # Cross-family replication (ChatGPT AB/BA 2-file)
    if chatgpt_ab_json is not None or chatgpt_ba_json is not None:
        if chatgpt_ab_json is None or chatgpt_ba_json is None:
            raise ManzaiM4GuardError("CHATGPT_REQUIRES_BOTH_AB_AND_BA_JSON")
        cg_recs, cg_key = _load_chatgpt_m4_files(
            chatgpt_ab_json, chatgpt_ba_json, key_doc["chatgpt_ab_entries"], key_doc["chatgpt_ba_entries"]
        )
        cg_stats = evaluate_comparison_records(
            cg_recs, cg_key, "G3", "G5", bootstrap_reps=bootstrap_reps, seed=seed + 40, require_all_pairs=True
        )
        sg, sc = _sgn(primary_stats["Delta_pref"]), _sgn(cg_stats["Delta_pref"])
        if sg != 0 and sg == sc:
            rep_flag = "CROSS_FAMILY_DIRECTION_REPLICATED"
        elif sg != 0 and sc == -sg:
            rep_flag = "REVERSED"
        else:
            rep_flag = "NOT_REPLICATED"

        cg_by_proto = {r["prototype_id"]: r for r in cg_stats["per_prototype"]}
        paired = 0
        agree = 0
        reversed_cnt = 0
        for g in primary_stats["per_prototype"]:
            c = cg_by_proto.get(g["prototype_id"])
            if c is None or g["D_i"] is None or c["D_i"] is None:
                continue
            paired += 1
            if _sgn(g["D_i"]) == _sgn(c["D_i"]):
                agree += 1
            elif _sgn(g["D_i"]) != 0 and _sgn(c["D_i"]) == -_sgn(g["D_i"]):
                reversed_cnt += 1

        cross_doc = {
            "schema_version": "JC03_M4_CROSS_FAMILY_RESULTS_V1",
            "replication_flag": rep_flag,
            "chatgpt_primary_g3_vs_g5": cg_stats,
            "paired_prototypes": paired,
            "directional_agreement_rate": (agree / paired) if paired else None,
            "directional_reversal_rate": (reversed_cnt / paired) if paired else None,
        }
    else:
        cross_doc = {
            "schema_version": "JC03_M4_CROSS_FAMILY_RESULTS_V1",
            "replication_flag": "NOT_AVAILABLE",
            "chatgpt_primary_g3_vs_g5": None,
            "paired_prototypes": 0,
            "directional_agreement_rate": None,
            "directional_reversal_rate": None,
        }

    # Edit / Homogenization / Candidate / Compute audit
    revisions_list = json.loads(rev_path.read_text(encoding="utf-8")).get("revisions", []) if rev_path.is_file() else []
    edit_metrics, cand_metrics, compute_audit = _compute_edit_and_candidate_metrics(revisions_list, seed=seed)

    # Integrity & Verdict
    constraint_violations = int(json.loads(audit_path.read_text(encoding="utf-8")).get("final_constraint_violations", 0)) if audit_path.is_file() else 0
    parity_ok = bool(json.loads(parity_path.read_text(encoding="utf-8")).get("all_passed", False)) if parity_path.is_file() else True
    integrity_pass = (constraint_violations == 0) and parity_ok and (primary_stats["n_prototypes_total"] == 32)
    verdict_doc = {
        "schema_version": "JC03_M4_FINAL_VERDICT_V1",
        "experiment_id": EXPERIMENT_ID,
        **compute_symmetric_level_verdict(primary_stats, integrity_pass=integrity_pass),
        "cross_family_replication_flag": cross_doc["replication_flag"],
    }

    sensitivity_doc = {
        "schema_version": "JC03_M4_SENSITIVITY_REPORT_V1",
        "lopo_primary": primary_stats["lopo"],
        "loeo_primary": primary_stats["loeo"],
        "non_tie_a_side_rate_primary": primary_stats["non_tie_a_side_rate"],
        "utj_missing_primary": primary_stats["n_prototypes_utj_missing"],
        "identical_G3_G5_count": edit_metrics["identical_G3_G5_count"],
    }

    # Write 9 analysis JSONs + closure manifest (10th JSON) + public report MD
    outputs_map = {
        "m4_primary_results.json": {"schema_version": "JC03_M4_PRIMARY_RESULTS_V1", **primary_stats},
        "m4_secondary_results.json": secondary_doc,
        "m4_structure_diagnostic.json": diag_doc,
        "m4_cross_family_results.json": cross_doc,
        "m4_edit_metrics.json": edit_metrics,
        "m4_candidate_metrics.json": cand_metrics,
        "m4_compute_audit.json": compute_audit,
        "m4_sensitivity_report.json": sensitivity_doc,
        "m4_final_verdict.json": verdict_doc,
    }
    sha_manifest: dict[str, str] = {}
    for fname, obj in outputs_map.items():
        sha_manifest[fname] = _write_json_lf(zones["PRIVATE_KEY"] / fname, obj)

    report_md = _render_m4_public_report_md(
        primary_stats, secondary_doc, diag_doc, cross_doc, edit_metrics, cand_metrics, compute_audit, verdict_doc
    )
    report_sha = _write_text_lf(zones["PUBLIC_BLIND"] / "m4_final_report_public.md", report_md)
    sha_manifest["m4_final_report_public.md"] = report_sha

    closure_doc = {
        "schema_version": "JC03_M4_CLOSURE_MANIFEST_V1",
        "experiment_id": EXPERIMENT_ID,
        "seed": seed,
        "bootstrap_reps": bootstrap_reps,
        "verdict_level": verdict_doc["level"],
        "verdict_label": verdict_doc["label"],
        "artifact_sha256": sha_manifest,
    }
    closure_sha = _write_json_lf(zones["PRIVATE_KEY"] / "m4_closure_manifest.json", closure_doc)

    return {
        "status": "PASS",
        "mode": "analyze",
        "verdict_level": verdict_doc["level"],
        "verdict_label": verdict_doc["label"],
        "Delta_35": primary_stats["Delta_pref"],
        "p_exact_two_sided": primary_stats["exact_sign_flip"]["p_two_sided"],
        "gatekeeping_status": secondary_doc["gatekeeping_status"],
        "cross_family_flag": cross_doc["replication_flag"],
        "closure_manifest_sha256": closure_sha,
        "report_path": str(zones["PUBLIC_BLIND"] / "m4_final_report_public.md"),
    }


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="JCREATIVE_03 Manzai M4 Six-Role ToT Pipeline")
    p.add_argument(
        "--mode",
        required=True,
        choices=("gen-blueprints", "gen-revisions", "eval-core", "eval-diag", "analyze"),
    )
    p.add_argument("--out-root", required=True, type=pathlib.Path)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--max-bp-retries", type=int, default=DEFAULT_MAX_BP_RETRIES)
    p.add_argument("--max-repair-budget", type=int, default=DEFAULT_MAX_REPAIR_BUDGET)
    p.add_argument("--max-tech-retries", type=int, default=DEFAULT_MAX_TECH_RETRIES)
    p.add_argument("--max-budget-total", type=int, default=DEFAULT_MAX_BUDGET_TOTAL)
    p.add_argument("--max-output-tokens", type=int, default=None)
    p.add_argument("--forbidden-themes-json", type=pathlib.Path, default=None)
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
            max_budget_total=args.max_budget_total,
            max_output_tokens=args.max_output_tokens or DEFAULT_GEN_MAX_OUTPUT_TOKENS,
            forbidden_themes_path=args.forbidden_themes_json,
        )
    elif args.mode == "gen-revisions":
        res = run_mode_gen_revisions(
            out_root=args.out_root,
            model=args.model,
            seed=args.seed,
            max_repair_budget=args.max_repair_budget,
            max_tech_retries=args.max_tech_retries,
            max_budget_total=args.max_budget_total,
            max_output_tokens=args.max_output_tokens or DEFAULT_GEN_MAX_OUTPUT_TOKENS,
            dry_run=args.dry_run,
        )
    elif args.mode == "eval-core":
        res = run_mode_eval_core(
            out_root=args.out_root,
            model=args.model,
            seed=args.seed,
            max_tech_retries=args.max_tech_retries,
            max_budget_total=args.max_budget_total,
            max_output_tokens=args.max_output_tokens or DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
            dry_run=args.dry_run,
        )
    elif args.mode == "eval-diag":
        res = run_mode_eval_diag(
            out_root=args.out_root,
            model=args.model,
            seed=args.seed,
            max_tech_retries=args.max_tech_retries,
            max_budget_total=args.max_budget_total,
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
