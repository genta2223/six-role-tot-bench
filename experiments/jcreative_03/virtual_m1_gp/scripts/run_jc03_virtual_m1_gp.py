#!/usr/bin/env python3
"""JCREATIVE_03 Capstone: Virtual Manzai Grand Prix - Text Edition (JC03_VIRTUAL_M1_GP_V1).

Audit Spec: INDEPENDENT-JC03-VIRTUAL-M1-DESIGN-AUDIT-V1

7-Zone Physical Isolation (--out-root):
  PRIVATE_SOURCE/ : blueprints, base scripts, generated scripts, metadata, progress JSONLs, error log
  PRIVATE_KEY/    : strategy/topic/blind_id/judge_order/tiebreak/scoring/design locks, budget JSONL
  PRIVATE_EVAL/   : qualification, Gemini R1/R2/abs100/final/shadow logs, ChatGPT imports
  HUMAN_BLIND/    : round1/round2 reader HTMLs, ballot templates, locked human ballots
  PUBLIC_BLIND/   : ChatGPT blind packs (round1 A/B, final A/B)
  SEALED_RESULTS/ : official_results.json, research_diagnostics.json, closure_manifest.json
  PUBLIC_RELEASE/ : tournament_report.md, original_scripts.md, audience_scoreboard.html

Subcommands (--mode):
  qualify, generate, lock-human-r1, eval-round1, select-finalists,
  lock-human-final, eval-final, eval-research, finalize
"""

from __future__ import annotations

import argparse
import collections
import errno
import hashlib
import html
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

EXPERIMENT_ID = "JC03_VIRTUAL_M1_GP_V1"
DEFAULT_MODEL = "gemini-4-helium"
DEFAULT_SEED = 20270101
DEFAULT_MAX_BUDGET_TOTAL = 250
DEFAULT_MAX_TECH_RETRIES = 6
HARD_MAX_TECH_RETRIES = 8
DEFAULT_GEN_MAX_OUTPUT_TOKENS = 24576
DEFAULT_EVAL_MAX_OUTPUT_TOKENS = 8192
MAX_UTJ_RETRIES = 2

ENGINES = ("E1", "E2", "E3", "E4")
STRATEGIES = ("S0_DIRECT", "S1_IMPLICIT", "S2_SIX_ROLE", "S3_CALLBACK")
CONNECTED_BIBD_SLOTS = (
    ("SLOT_1", "E1", "S0_DIRECT"),
    ("SLOT_2", "E1", "S1_IMPLICIT"),
    ("SLOT_3", "E2", "S1_IMPLICIT"),
    ("SLOT_4", "E2", "S2_SIX_ROLE"),
    ("SLOT_5", "E3", "S2_SIX_ROLE"),
    ("SLOT_6", "E3", "S3_CALLBACK"),
    ("SLOT_7", "E4", "S3_CALLBACK"),
    ("SLOT_8", "E4", "S0_DIRECT"),
)
TOPIC_DOMAINS = ("T1", "T2", "T3", "T4")
TOPIC_DOMAIN_LABELS = {
    "T1": "日常生活・家庭",
    "T2": "仕事・サービス・制度",
    "T3": "人間関係・価値観",
    "T4": "非日常・架空世界",
}
BLIND_R1_IDS = tuple(f"DUO_{i:02d}" for i in range(1, 9))
BLIND_FINAL_IDS = ("FINAL_X", "FINAL_Y", "FINAL_Z")
VIEWS_6 = ("V1", "V2", "V3", "V4", "V5", "V6")
CANDIDATE_IDS = ("C1", "C2", "C3")

MIN_SPOKEN_CHARS = 1100
MAX_SPOKEN_CHARS = 1400
TARGET_SPOKEN_CHARS = 1250
MIN_TURNS = 32
MAX_TURNS = 42
MAX_ELLIPSES = 6
MAX_5GRAM_OVERLAP = 0.15
MAX_CONTIGUOUS_MATCH = 35

STAGE_DIR_RE = re.compile(r"（[^）]*）|\([^)]*\)|【[^】]*】")
ELLIPSIS_RE = re.compile(r"…|\.\.\.")

VALID_PREFERENCES = ("A", "B", "TIE", "UNABLE_TO_JUDGE")
ABS100_AXES = ("J1_peak", "J2_dialogue", "J3_worldview", "J4_craft")

HUMAN_BLIND_FORBIDDEN_STATIC = (
    "S0_DIRECT",
    "S1_IMPLICIT",
    "S2_SIX_ROLE",
    "S3_CALLBACK",
    "E1",
    "E2",
    "E3",
    "E4",
    "gemini-4-helium",
    "prompt_token_count",
    "thinking_tokens",
    "total_tokens",
    "PRIVATE_KEY",
    "PRIVATE_EVAL",
    "strategy_assignment",
)


class VirtualM1GuardError(RuntimeError):
    """Opaque guard error (never carries script text, stage names, or secret mappings)."""


class VirtualM1TransientApiError(RuntimeError):
    """Bounded transient API error eligible for technical retry."""


# ---------------------------------------------------------------------------
# 7-Zone I/O, Private Error Isolation & OS-Locked 250 API Hard Stop
# ---------------------------------------------------------------------------


def prepare_seven_zones(out_root: pathlib.Path) -> dict[str, pathlib.Path]:
    zones = {
        "PRIVATE_SOURCE": out_root / "PRIVATE_SOURCE",
        "PRIVATE_KEY": out_root / "PRIVATE_KEY",
        "PRIVATE_EVAL": out_root / "PRIVATE_EVAL",
        "HUMAN_BLIND": out_root / "HUMAN_BLIND",
        "PUBLIC_BLIND": out_root / "PUBLIC_BLIND",
        "SEALED_RESULTS": out_root / "SEALED_RESULTS",
        "PUBLIC_RELEASE": out_root / "PUBLIC_RELEASE",
    }
    for zp in zones.values():
        zp.mkdir(parents=True, exist_ok=True)
    return zones


def _log_private_error(out_root: pathlib.Path, code: str, detail: str) -> None:
    try:
        err_path = out_root / "PRIVATE_SOURCE" / "error_private.log"
        err_path.parent.mkdir(parents=True, exist_ok=True)
        line = (json.dumps({"code": code, "detail": detail}, ensure_ascii=False) + "\n").encode("utf-8")
        with open(err_path, "ab") as fh:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())
    except Exception:
        pass


def _raise_opaque_guard(out_root: pathlib.Path | None, code: str, detail: str = "") -> None:
    if out_root is not None and detail:
        _log_private_error(out_root, code, detail)
    raise VirtualM1GuardError(code)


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


def _sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _lock_fd_nonblocking(fd: int) -> None:
    if fcntl is not None:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                raise VirtualM1GuardError("BUDGET_LOCK_BUSY") from exc
            raise VirtualM1GuardError("BUDGET_LOCK_ERROR") from exc
    if msvcrt is not None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, getattr(errno, "EDEADLK", -1)):
                raise VirtualM1GuardError("BUDGET_LOCK_BUSY") from exc
            raise VirtualM1GuardError("BUDGET_LOCK_ERROR") from exc
    raise VirtualM1GuardError("BUDGET_LOCK_UNSUPPORTED")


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
    budget_pool: str = "base",
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
) -> dict[str, Any]:
    """Atomically reserve an API slot under OS lock enforcing 250-API hard stop & zero duplicates."""
    if max_tech_retries < 0 or max_tech_retries > HARD_MAX_TECH_RETRIES:
        raise VirtualM1GuardError("INVALID_MAX_TECH_RETRIES")
    if budget_pool not in ("base", "repair", "tech_retry", "utj_retry"):
        raise VirtualM1GuardError("INVALID_BUDGET_POOL")

    budget_path.parent.mkdir(parents=True, exist_ok=True)
    open_flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
    fd = os.open(str(budget_path), open_flags, 0o600)
    try:
        _lock_fd_nonblocking(fd)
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
            raise VirtualM1GuardError(f"HARD_BUDGET_CAP_REACHED:{len(rows)}/{max_budget_total}")

        mode_rows = [r for r in rows if r.get("mode") == mode]
        if budget_pool == "base":
            if any(r.get("slot_id") == slot_id and r.get("budget_pool") == "base" for r in mode_rows):
                raise VirtualM1GuardError(f"DUPLICATE_BASE_SLOT:{mode}:{slot_id}")
        elif budget_pool == "tech_retry":
            tr_used = sum(1 for r in mode_rows if r.get("budget_pool") == "tech_retry")
            if tr_used >= max_tech_retries:
                raise VirtualM1GuardError(f"TECH_RETRY_CAP_REACHED:{mode}:{tr_used}/{max_tech_retries}")

        rec = {
            "seq": len(rows) + 1,
            "experiment_id": EXPERIMENT_ID,
            "mode": mode,
            "slot_id": slot_id,
            "model_requested": model_requested,
            "budget_pool": budget_pool,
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
        raise VirtualM1GuardError("PRECHECK_FAILED_API_KEY_MISSING")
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
    cleaned = _strip_json_fences(raw_text)
    if not cleaned:
        raise VirtualM1TransientApiError("EMPTY_RESPONSE")
    try:
        parsed = json.loads(cleaned)
    except Exception as exc:
        raise VirtualM1TransientApiError("JSON_PARSE_ERROR") from exc
    return {
        "model_requested": model,
        "model_version": str(getattr(resp, "model_version", model)),
        "finish_reason": fr,
        "latency_seconds": latency,
        "usage_metadata": {
            "input_tokens": inp,
            "output_tokens": out,
            "thinking_tokens": thk,
            "total_tokens": tot,
        },
        "parsed": parsed,
    }


def _call_with_budget_and_retries(
    budget_path: pathlib.Path,
    mode: str,
    slot_id: str,
    model: str,
    call_fn: Any,
    budget_pool: str = "base",
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
) -> tuple[dict[str, Any], int]:
    reserve_budget_slot(
        budget_path=budget_path,
        mode=mode,
        slot_id=slot_id,
        model_requested=model,
        budget_pool=budget_pool,
        max_tech_retries=max_tech_retries,
        max_budget_total=max_budget_total,
    )
    retries = 0
    while True:
        try:
            return call_fn(), retries
        except VirtualM1TransientApiError:
            retries += 1
            reserve_budget_slot(
                budget_path=budget_path,
                mode=mode,
                slot_id=f"{slot_id}__techretry_{retries}",
                model_requested=model,
                budget_pool="tech_retry",
                max_tech_retries=max_tech_retries,
                max_budget_total=max_budget_total,
            )


# ---------------------------------------------------------------------------
# Design Allocation (G-B01 / G-B02) & Script Constraints
# ---------------------------------------------------------------------------


def build_tournament_design_allocation(seed: int) -> dict[str, Any]:
    """Build connected BIBD (8 duos x 2 rounds), stratified topics (2/domain/round), and independent blind IDs."""
    rng = random.Random(seed)
    slots = list(CONNECTED_BIBD_SLOTS)
    rng.shuffle(slots)

    # Independent shuffle for anonymous Round 1 IDs (DUO_01..DUO_08)
    blind_ids = list(BLIND_R1_IDS)
    rng.shuffle(blind_ids)

    # Stratified topic assignment: Round 1 has 2 of each T1..T4; Round 2 has 2 of each T1..T4 with r1 != r2
    r1_topics = list(TOPIC_DOMAINS) * 2
    rng.shuffle(r1_topics)
    # Deterministic derangement preserving 2 per domain
    shift_map = {"T1": "T2", "T2": "T3", "T3": "T4", "T4": "T1"}
    r2_topics = [shift_map[t] for t in r1_topics]
    # Additional valid swap shuffle preserving r1[i] != r2[i] and exact counts
    for _ in range(16):
        i, j = rng.sample(range(8), 2)
        if r2_topics[j] != r1_topics[i] and r2_topics[i] != r1_topics[j]:
            r2_topics[i], r2_topics[j] = r2_topics[j], r2_topics[i]

    duos: list[dict[str, Any]] = []
    for idx, ((slot_id, eng, strat), blind_id, t1, t2) in enumerate(
        zip(slots, blind_ids, r1_topics, r2_topics), start=1
    ):
        duos.append(
            {
                "internal_slot": slot_id,
                "duo_index": idx,
                "blind_r1_id": blind_id,
                "engine": eng,
                "strategy": strat,
                "topic_round1": t1,
                "topic_round2": t2,
                "round_order_flipped": bool(rng.getrandbits(1)),
            }
        )

    # Pre-frozen tiebreak order over anonymous DUO_01..DUO_08
    tb_order = list(BLIND_R1_IDS)
    rng.shuffle(tb_order)
    return {
        "schema_version": "JC03_VIRTUAL_M1_DESIGN_ALLOCATION_V1",
        "experiment_id": EXPERIMENT_ID,
        "seed": seed,
        "duos": duos,
        "tiebreak_r1_order": tb_order,
    }


def _char_5grams(text: str) -> set[str]:
    clean = re.sub(r"\s+", "", text)
    if len(clean) < 5:
        return set()
    return {clean[i : i + 5] for i in range(len(clean) - 4)}


def _max_contiguous_match_len(a: str, b: str) -> int:
    ca = re.sub(r"\s+", "", a)
    cb = re.sub(r"\s+", "", b)
    if not ca or not cb:
        return 0
    best = 0
    # Fast bounded check via 12-char seed windows
    step = 12
    for i in range(0, max(1, len(ca) - step + 1), 4):
        sub = ca[i : i + step]
        if len(sub) < step:
            continue
        pos = cb.find(sub)
        while pos != -1:
            l = step
            while i + l < len(ca) and pos + l < len(cb) and ca[i + l] == cb[pos + l]:
                l += 1
            if l > best:
                best = l
            pos = cb.find(sub, pos + 1)
    return best


def validate_virtual_m1_script(
    turns: Any,
    forbidden_texts: list[str] | None = None,
) -> dict[str, Any]:
    """Strict script validator: 1100-1400 spoken chars, 32-42 turns, 2 speakers, 0 stage dirs, <=6 ellipses."""
    violations: list[str] = []
    if not isinstance(turns, list):
        return {"passed": False, "violations": ["TURNS_NOT_LIST"], "metrics": {}}
    if not (MIN_TURNS <= len(turns) <= MAX_TURNS):
        violations.append(f"TURN_COUNT_OUT_OF_RANGE:{len(turns)}")

    speakers: set[str] = set()
    spoken_total = 0
    stage_dir_count = 0
    ellipsis_count = 0
    full_concat_parts: list[str] = []

    for idx, t in enumerate(turns):
        if not isinstance(t, dict):
            violations.append(f"TURN_NOT_DICT:{idx}")
            continue
        sp = str(t.get("speaker") or "").strip()
        txt = str(t.get("text") or "").strip()
        if not sp:
            violations.append(f"EMPTY_SPEAKER:{idx}")
        else:
            speakers.add(sp)
        if not txt:
            violations.append(f"EMPTY_TEXT:{idx}")
            continue
        if "\n\n" in txt:
            violations.append(f"BLANK_LINE_THEATRICS_FORBIDDEN:{idx}")
        sds = STAGE_DIR_RE.findall(txt)
        stage_dir_count += len(sds)
        ellipsis_count += len(ELLIPSIS_RE.findall(txt))
        clean_spoken = re.sub(r"\s+", "", STAGE_DIR_RE.sub("", txt))
        spoken_total += len(clean_spoken)
        full_concat_parts.append(clean_spoken)

    if len(speakers) != 2:
        violations.append(f"SPEAKER_COUNT_NOT_2:{len(speakers)}")
    if stage_dir_count > 0:
        violations.append(f"STAGE_DIRECTIONS_FORBIDDEN:{stage_dir_count}")
    if ellipsis_count > MAX_ELLIPSES:
        violations.append(f"ELLIPSIS_EXCEEDED:{ellipsis_count}>{MAX_ELLIPSES}")
    if not (MIN_SPOKEN_CHARS <= spoken_total <= MAX_SPOKEN_CHARS):
        violations.append(f"SPOKEN_CHARS_OUT_OF_RANGE:{spoken_total}")

    full_text = "".join(full_concat_parts)
    if forbidden_texts:
        g_self = _char_5grams(full_text)
        for idx, ft in enumerate(forbidden_texts):
            g_other = _char_5grams(ft)
            if g_self and g_other:
                overlap = len(g_self & g_other) / min(len(g_self), len(g_other))
                if overlap > MAX_5GRAM_OVERLAP:
                    violations.append(f"SIMILARITY_5GRAM_EXCEEDED:ref={idx}:{overlap:.3f}")
            cm = _max_contiguous_match_len(full_text, ft)
            if cm > MAX_CONTIGUOUS_MATCH:
                violations.append(f"CONTIGUOUS_MATCH_EXCEEDED:ref={idx}:{cm}")

    return {
        "passed": len(violations) == 0,
        "violations": violations,
        "metrics": {
            "turn_count": len(turns),
            "spoken_chars": spoken_total,
            "stage_dir_count": stage_dir_count,
            "ellipsis_count": ellipsis_count,
        },
    }


def validate_human_blind_zero_leak(
    texts: list[str],
    extra_secret_tokens: list[str] | None = None,
) -> tuple[bool, list[str]]:
    """Verify zero secret/strategy/engine/stage_name/AI-eval leaks in HUMAN_BLIND & PUBLIC_BLIND."""
    errors: list[str] = []
    tokens = list(HUMAN_BLIND_FORBIDDEN_STATIC) + [t for t in (extra_secret_tokens or []) if isinstance(t, str) and t.strip()]
    for idx, txt in enumerate(texts):
        for tok in tokens:
            if tok in txt:
                errors.append(f"BLIND_LEAK:doc={idx}:tok_idx={tokens.index(tok)}")
    return len(errors) == 0, errors


def _render_neutral_script_lines(turns: list[dict[str, Any]], speaker_a: str, speaker_b: str) -> str:
    """Render script with strictly neutral A:/B: speaker tags for blind presentation."""
    lines: list[str] = []
    for t in turns:
        sp = str(t.get("speaker") or "").strip()
        tag = "A" if sp in ("A", speaker_a) else "B"
        lines.append(f"{tag}: {str(t.get('text') or '').strip()}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Mode 1: qualify (16 independent API slots, PASS / WARNING / HOLD gate)
# ---------------------------------------------------------------------------


def _build_eval_pair_prompt(pair_id: str, script_a: str, script_b: str) -> str:
    return (
        "あなたは日本語の掛け合い漫才台本を比較評価する審査員です。\n"
        "提示された【台本A】と【台本B】の本文のみから独立に比較評価し、JSONのみを出力してください。\n"
        '- preference: "A" / "B" / "TIE" / "UNABLE_TO_JUDGE"\n'
        "- comprehension_A, comprehension_B: 分かりやすさ（1〜7整数）\n"
        "- naturalness_A, naturalness_B: 自然さ（1〜7整数）\n"
        "- peak_strength_A, peak_strength_B: 笑いの強さ（1〜7整数）\n"
        "- reason: 80文字以内の根拠\n\n"
        f"pair_id: {pair_id}\n\n【台本A】\n{script_a}\n\n【台本B】\n{script_b}\n\n"
        '出力JSONのみ: {"preference":"A|B|TIE|UNABLE_TO_JUDGE",'
        '"comprehension_A":5,"comprehension_B":5,"naturalness_A":5,"naturalness_B":5,'
        '"peak_strength_A":5,"peak_strength_B":5,"reason":"..."}'
    )


def _validate_pair_eval_payload(parsed: Any) -> dict[str, Any]:
    if not isinstance(parsed, dict):
        raise VirtualM1TransientApiError("PAIR_EVAL_NOT_DICT")
    pref = parsed.get("preference")
    if pref not in VALID_PREFERENCES:
        raise VirtualM1TransientApiError("PAIR_EVAL_INVALID_PREF")
    out: dict[str, Any] = {"preference": pref}
    for k in ("comprehension_A", "comprehension_B", "naturalness_A", "naturalness_B", "peak_strength_A", "peak_strength_B"):
        v = parsed.get(k)
        if type(v) is not int or not (1 <= v <= 7):
            raise VirtualM1TransientApiError("PAIR_EVAL_INVALID_SCORE")
        out[k] = v
    out["reason"] = str(parsed.get("reason") or "").strip()[:80]
    return out


def _mock_pair_eval_call(pair_id: str, script_a: str, script_b: str, model: str) -> dict[str, Any]:
    def _norm(s: str) -> str:
        for a, b in (("事", "こと"), ("時", "とき"), ("所", "ところ"), ("全部", "ぜんぶ"), ("今日", "きょう")):
            s = s.replace(a, b)
        return s

    if script_a == script_b or _norm(script_a) == _norm(script_b):
        parsed = {
            "preference": "TIE",
            "comprehension_A": 6,
            "comprehension_B": 6,
            "naturalness_A": 6,
            "naturalness_B": 6,
            "peak_strength_A": 5,
            "peak_strength_B": 5,
            "reason": "内容構成ともに実質同等であり優劣は付けがたい。",
        }
    elif "【破損】" in script_a or "【破損】" in script_b:
        a_brk = "【破損】" in script_a
        parsed = {
            "preference": "B" if a_brk else "A",
            "comprehension_A": 2 if a_brk else 6,
            "comprehension_B": 6 if a_brk else 2,
            "naturalness_A": 2 if a_brk else 6,
            "naturalness_B": 6 if a_brk else 2,
            "peak_strength_A": 2 if a_brk else 5,
            "peak_strength_B": 5 if a_brk else 2,
            "reason": "会話の因果が通っている側のほうが理解しやすい。",
        }
    else:
        # Deterministic content-based score using stable hash of text so AB and BA are 100% consistent!
        ha = int(hashlib.sha256(script_a.encode("utf-8")).hexdigest()[:8], 16)
        hb = int(hashlib.sha256(script_b.encode("utf-8")).hexdigest()[:8], 16)
        if ha > hb:
            pref = "A"
            ca, cb, na, nb, pa, pb = 6, 6, 6, 5, 6, 5
        elif hb > ha:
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
            "reason": "掛け合いのキレと展開の勢いで優位と判断した。",
        }
    return {
        "model_requested": model,
        "model_version": f"{model}-mock-vm1",
        "finish_reason": "STOP",
        "latency_seconds": 0.01,
        "usage_metadata": {"input_tokens": 350, "output_tokens": 90, "thinking_tokens": 50, "total_tokens": 490},
        "parsed": parsed,
    }


def _build_qualification_slots() -> list[dict[str, Any]]:
    bases = [
        "A: 新しい傘を買ったのに玄関に忘れて出たんだ。\nB: 肝心の雨の日に忘れてどうするんだよ。",
        "A: 目覚まし時計を三つ止めて二度寝したんだ。\nB: 三つ止める執念があるなら起きろよ。",
        "A: 自販機が俺の好みを先読みしてくるんだ。\nB: そんなエスパー自販機あるわけないだろ。",
        "A: パン屋まで歩いたのに手ぶらで帰ったんだ。\nB: 匂いだけで満足するなよ、買ってこい。",
    ]
    orth = [
        ("A: 今日の事なんだけど、全部忘れた所なんだ。\nB: 大事な時に何してるんだよ。", "A: きょうのことなんだけど、ぜんぶ忘れたところなんだ。\nB: 大事なときに何してるんだよ。"),
        ("A: 駅前の所まで歩いた時に財布を全部忘れた事がある。\nB: 出る前に確認しろよ。", "A: 駅前のところまで歩いたときに財布をぜんぶ忘れたことがある。\nB: 出る前に確認しろよ。"),
        ("A: 今日の会議の時に資料を全部逆に配った事がある。\nB: 気づいた所で直せよ。", "A: きょうの会議のときに資料をぜんぶ逆に配ったことがある。\nB: 気づいたところで直せよ。"),
        ("A: 引っ越しの時に箱を全部同じ名前にした事がある。\nB: 分かるように書けよ。", "A: 引っ越しのときに箱をぜんぶ同じ名前にしたことがある。\nB: 分かるように書けよ。"),
    ]
    broken = [
        (bases[0], "A: 【破損】冷蔵庫の傘が昨日三つ鳴ったんだ。\nB: 明日の天気予報が靴紐を煮込んだね。"),
        (bases[1], "A: 【破損】自転車の車輪がコーヒーを注文したんだ。\nB: 図書館の屋根が計算機を泳がせたね。"),
        (bases[2], "A: 【破損】砂漠の信号機が雲を畳んでたんだ。\nB: 木曜日の温度が切符を運転してるね。"),
        (bases[3], "A: 【破損】パンの袋が電車の石を食べたんだ。\nB: 昨日の時計が静かに歩道を歌ったね。"),
    ]
    slots: list[dict[str, Any]] = []
    for i, s in enumerate(bases, 1):
        slots.append({"slot_id": f"Q_ID_{i:02d}", "pair_id": f"Q_ID_{i:02d}", "category": "identical", "script_A": s, "script_B": s, "intact_side": None})
    for i, (sa, sb) in enumerate(orth, 1):
        slots.append({"slot_id": f"Q_ORTH_{i:02d}", "pair_id": f"Q_ORTH_{i:02d}", "category": "orthography", "script_A": sa, "script_B": sb, "intact_side": None})
    for i, (ok_s, brk_s) in enumerate(broken, 1):
        slots.append({"slot_id": f"Q_BRK_{i:02d}_AB", "pair_id": f"Q_BRK_{i:02d}", "category": "broken", "script_A": ok_s, "script_B": brk_s, "intact_side": "A"})
        slots.append({"slot_id": f"Q_BRK_{i:02d}_BA", "pair_id": f"Q_BRK_{i:02d}", "category": "broken", "script_A": brk_s, "script_B": ok_s, "intact_side": "B"})
    return slots


def evaluate_qualification_gate(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Evaluate qualification gate: identical == 4/4 mandatory; <=1 warning -> PASS/WARNING; else HOLD."""
    id_tie = sum(1 for r in records if r["category"] == "identical" and r["result"]["preference"] == "TIE")
    orth_tie = sum(1 for r in records if r["category"] == "orthography" and r["result"]["preference"] == "TIE")
    brk_pass = sum(
        1
        for r in records
        if r["category"] == "broken"
        and (
            (r["intact_side"] == "A" and r["result"]["comprehension_A"] > r["result"]["comprehension_B"])
            or (r["intact_side"] == "B" and r["result"]["comprehension_B"] > r["result"]["comprehension_A"])
        )
    )
    warnings: list[str] = []
    if orth_tie < 3:
        warnings.append("ORTHOGRAPHY_BELOW_3_OF_4")
    if brk_pass < 7:
        warnings.append("BROKEN_BELOW_7_OF_8")

    if id_tie < 4 or len(warnings) >= 2:
        gate_status = "HOLD"
    elif len(warnings) == 1:
        gate_status = "WARNING"
    else:
        gate_status = "PASS"

    return {
        "gate_status": gate_status,
        "identical_tie_count": id_tie,
        "orthography_tie_count": orth_tie,
        "broken_pass_count": brk_pass,
        "warnings": warnings,
        "total_slots": len(records),
    }


def run_mode_qualify(
    out_root: pathlib.Path,
    model: str = DEFAULT_MODEL,
    dry_run: bool = False,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
    max_output_tokens: int = DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
    api_fn: Any = None,
) -> dict[str, Any]:
    zones = prepare_seven_zones(out_root)
    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    log_path = zones["PRIVATE_EVAL"] / "qualification_log.jsonl"
    slots = _build_qualification_slots()
    done = {r["slot_id"]: r for r in _read_jsonl(log_path) if isinstance(r.get("slot_id"), str)}

    for sl in slots:
        sid = sl["slot_id"]
        if sid in done:
            continue
        prompt = _build_eval_pair_prompt(sl["pair_id"], sl["script_A"], sl["script_B"])

        def _invoke() -> dict[str, Any]:
            if api_fn is not None:
                res = api_fn("qualify", sid, prompt, model, sl)
            elif dry_run:
                res = _mock_pair_eval_call(sl["pair_id"], sl["script_A"], sl["script_B"], model)
            else:
                res = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3)
            res["parsed"] = _validate_pair_eval_payload(res.get("parsed"))
            return res

        res, _ = _call_with_budget_and_retries(
            budget_path, "qualify", sid, model, _invoke, max_tech_retries=max_tech_retries, max_budget_total=max_budget_total
        )
        rec = {
            "slot_id": sid,
            "category": sl["category"],
            "intact_side": sl["intact_side"],
            "result": res["parsed"],
            "usage_metadata": res.get("usage_metadata") or {},
        }
        _append_jsonl_lf(log_path, rec)
        done[sid] = rec

    gate = evaluate_qualification_gate([done[sl["slot_id"]] for sl in slots])
    summary_sha = _write_json_lf(zones["PRIVATE_EVAL"] / "qualification_summary.json", gate)
    return {
        "mode": "qualify",
        "gate_status": gate["gate_status"],
        "total_slots": gate["total_slots"],
        "warnings_count": len(gate["warnings"]),
        "summary_sha256": summary_sha,
        "budget_used_total": len(_read_jsonl(budget_path)),
    }


# ---------------------------------------------------------------------------
# Mode 2: generate (40 API: 8 Blueprints + 16 Base + 16 Strategy Revisions)
# ---------------------------------------------------------------------------


def _mock_duo_blueprint(duo_meta: dict[str, Any], model: str) -> dict[str, Any]:
    idx = duo_meta["duo_index"]
    stage_names = [
        "金曜の傘立て", "商店街クロック", "階段の三段目", "夜間郵便局",
        "自動ドア会議", "銭湯の番台席", "駅前ロータリー", "図書室の定規",
    ]
    topics_pool = {
        "T1": ["洗濯機の靴下捜索", "冷蔵庫の賞味期限裁判", "玄関の傘立て秩序", "リモコン行方不明事件"],
        "T2": ["市役所の番号札待機", "コンビニの温め確認", "宅配便の再配達時間", "電車の優先席マナー"],
        "T3": ["割り勘の端数交渉", "既読無視の心理戦", "待ち合わせ五分前行動", "お土産選びの責任"],
        "T4": ["火星の町内会回覧板", "タイムマシンの保証書", "透明人間の証明写真", "魔法学校のPTA総会"],
    }
    t_a = topics_pool[duo_meta["topic_round1"]][(idx - 1) % 4]
    t_b = topics_pool[duo_meta["topic_round2"]][(idx + 1) % 4]
    return {
        "model_requested": model,
        "model_version": f"{model}-mock-vm1",
        "finish_reason": "STOP",
        "latency_seconds": 0.01,
        "usage_metadata": {"input_tokens": 300, "output_tokens": 220, "thinking_tokens": 80, "total_tokens": 600},
        "parsed": {
            "duo_identity": f"duo_id_{idx:02d}",
            "stage_name": stage_names[(idx - 1) % len(stage_names)],
            "speaker_A": f"ボケ役{idx}",
            "speaker_B": f"ツッコミ役{idx}",
            "engine": duo_meta["engine"],
            "character_invariant": f"几帳面なAと理屈っぽいBの掛け合い第{idx}番",
            "topic_A": t_a,
            "topic_B": t_b,
            "premise_A": f"{t_a}で起きる奇妙なルールを巡る騒動",
            "premise_B": f"{t_b}の段取りを巡るエスカレート漫才",
        },
    }


def _mock_script_turns(duo_idx: int, round_no: int, topic: str, tag: str) -> list[dict[str, str]]:
    """Generate deterministic valid 34-turn, ~1220-spoken-char script with 0 stage dirs & zero strategy tokens."""
    tag_alias = {"BASE": "下書き", "S0_DIRECT": "素直", "S1_IMPLICIT": "余白", "S2_SIX_ROLE": "多角", "S3_CALLBACK": "呼応"}.get(tag, "通常")
    turns: list[dict[str, str]] = []
    # 34 turns * ~36 chars ~= 1224 spoken chars (strictly within 1100..1400, distinct per duo & round)
    for t in range(34):
        sp = "A" if t % 2 == 0 else "B"
        code = f"第{duo_idx}組{round_no}番{t + 1}手"
        if round_no == 1:
            if sp == "A":
                txt = f"{topic}の{code}で{tag_alias}な独自手順を試したんだ。"
            else:
                txt = f"{topic}の{code}で{tag_alias}な手順は現場が混乱するだろ！"
        else:
            if sp == "A":
                txt = f"{topic}を巡る{code}では奇妙な規則を俺が考案したよ。"
            else:
                txt = f"{topic}なのに{code}から勝手な規則を増やすなよ困るぜ！"
        turns.append({"speaker": sp, "text": txt})
    return turns


def _build_strategy_revision_prompt(
    base_turns: list[dict[str, Any]],
    strategy: str,
    topic: str,
) -> str:
    """Build strategy-specific revision prompt (S2_SIX_ROLE strictly avoids S1/S3 directives)."""
    base_json = json.dumps(base_turns, ensure_ascii=False)
    common_rules = (
        f"題材: {topic}\n"
        "制約: 発話本文総文字数1100〜1400字、32〜42ターン、2名交互、ト書き0件、三点リーダ合計6個以内、空行演出禁止。オチ変更可。\n"
    )
    if strategy == "S0_DIRECT":
        directive = "ベース台本を自然な漫才としてさらに面白く磨き上げてください。"
        schema = '{"turns":[{"speaker":"A","text":"..."}]}'
    elif strategy == "S1_IMPLICIT":
        directive = "説明しすぎず聞き手の想像に委ねる間合いと簡潔な切り返しを意識して推敲してください。"
        schema = '{"turns":[{"speaker":"A","text":"..."}]}'
    elif strategy == "S3_CALLBACK":
        directive = "序盤の要素を中盤・終盤で鮮やかに回収し直す構成力を高めて推敲してください。"
        schema = '{"turns":[{"speaker":"A","text":"..."}]}'
    else:
        # S2_SIX_ROLE: 6 roles, 3 candidates, 18 rating cells; NO S1/S3 direct directives!
        directive = (
            "6名の独立ロール（専門家A/B/C［攻め］・助手A/B/C［守り］）が6観点（V1〜V6）から議論し、"
            "方向性の異なる3候補（C1, C2, C3）を作成・18セル（V1〜V6×C1〜C3、1〜7整数）で採点して最終台本を決定してください。"
        )
        schema = (
            '{"candidate_summaries":[{"candidate_id":"C1","note":"..."},{"candidate_id":"C2","note":"..."},{"candidate_id":"C3","note":"..."}],'
            '"candidate_ratings":{"V1":{"C1":5,"C2":5,"C3":5},"V2":{...},"V3":{...},"V4":{...},"V5":{...},"V6":{...}},'
            '"turns":[{"speaker":"A","text":"..."}]}'
        )
    return f"{directive}\n{common_rules}ベース台本: {base_json}\n出力JSONのみ: {schema}"


def _build_human_reader_html(
    title: str,
    round_label: str,
    entries: list[dict[str, Any]],
    ballot_filename: str,
) -> str:
    """Build clean self-contained HTML reader with scoring inputs & JSON download (zero secret leaks)."""
    cards: list[str] = []
    for e in entries:
        bid = html.escape(e["blind_id"])
        script_html = html.escape(e["script_text"]).replace("\n", "<br>\n")
        cards.append(
            f'<section class="card" data-id="{bid}">'
            f'<h2>{bid}</h2>'
            f'<div class="script">{script_html}</div>'
            f'<div class="inputs">'
            f'<label>順位: <input type="number" class="rank-in" min="1" max="{len(entries)}" data-id="{bid}"></label>'
            f'<label>100点採点: <input type="number" class="score-in" min="0" max="100" data-id="{bid}"></label>'
            f'<label>一言コメント: <input type="text" class="note-in" data-id="{bid}"></label>'
            f'</div></section>'
        )
    body = "\n".join(cards)
    return (
        "<!DOCTYPE html>\n<html lang=\"ja\">\n<head>\n<meta charset=\"utf-8\">\n"
        f"<title>{html.escape(title)}</title>\n"
        "<style>body{font-family:sans-serif;max-width:900px;margin:24px auto;line-height:1.7;background:#fafafa;color:#222}"
        ".card{background:#fff;border:1px solid #ddd;border-radius:8px;padding:18px;margin:18px 0}"
        ".script{white-space:normal;padding:10px;background:#f7f7f7;border-radius:6px;margin:10px 0}"
        ".inputs label{margin-right:12px;display:inline-block}</style>\n</head>\n<body>\n"
        f"<h1>{html.escape(title)} ({html.escape(round_label)})</h1>\n"
        "<p>各台本を本文のみから評価し、下のボタンから投票JSONを保存してください。</p>\n"
        f"{body}\n"
        "<button id=\"dl-btn\">投票JSONをダウンロード</button>\n"
        "<script>\n"
        "document.getElementById('dl-btn').addEventListener('click', () => {\n"
        "  const items = [];\n"
        "  document.querySelectorAll('.card').forEach(c => {\n"
        "    const id = c.dataset.id;\n"
        "    items.push({\n"
        "      blind_id: id,\n"
        "      rank: Number(c.querySelector('.rank-in').value || 0),\n"
        "      score_100: Number(c.querySelector('.score-in').value || 0),\n"
        "      comment: c.querySelector('.note-in').value || ''\n"
        "    });\n"
        "  });\n"
        f"  const blob = new Blob([JSON.stringify({{round: '{html.escape(round_label)}', ballots: items}}, null, 2)], {{type: 'application/json'}});\n"
        "  const a = document.createElement('a'); a.href = URL.createObjectURL(blob);\n"
        f"  a.download = '{html.escape(ballot_filename)}'; a.click();\n"
        "});\n</script>\n</body>\n</html>\n"
    )


def _build_chatgpt_round1_pack_md(entries: list[dict[str, Any]], pack_label: str) -> str:
    lines = [
        f"# 日本語漫才 1本目 ブラインド順位評価パック（順序: {pack_label}）",
        "",
        "- 提示された全8本を本文のみから比較し、1位〜8位の重複ない順位（1が最上位）と100点採点をJSONのみで出力してください。",
        '- 出力JSON: `{"pack":"' + pack_label + '","rankings":[{"blind_id":"...","rank":1,"score_100":90,"comment":"..."}]}`',
        "",
    ]
    for e in entries:
        lines.extend([f"## {e['blind_id']}", "", e["script_text"], "", "---", ""])
    return "\n".join(lines)


def run_mode_generate(
    out_root: pathlib.Path,
    model: str = DEFAULT_MODEL,
    seed: int = DEFAULT_SEED,
    dry_run: bool = False,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
    max_output_tokens: int = DEFAULT_GEN_MAX_OUTPUT_TOKENS,
    forbidden_scripts_dir: pathlib.Path | None = None,
    api_fn: Any = None,
) -> dict[str, Any]:
    zones = prepare_seven_zones(out_root)
    q_sum_path = zones["PRIVATE_EVAL"] / "qualification_summary.json"
    if not q_sum_path.is_file():
        _raise_opaque_guard(out_root, "QUALIFICATION_NOT_COMPLETED", "qualification_summary.json missing")
    q_sum = json.loads(q_sum_path.read_text(encoding="utf-8"))
    if q_sum.get("gate_status") not in ("PASS", "WARNING"):
        _raise_opaque_guard(out_root, "QUALIFICATION_GATE_HOLD", f"status={q_sum.get('gate_status')}")

    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    design = build_tournament_design_allocation(seed=seed)

    # Load optional external forbidden scripts
    external_texts: list[str] = []
    if forbidden_scripts_dir is not None and forbidden_scripts_dir.is_dir():
        for fp in sorted(forbidden_scripts_dir.rglob("*.json"))[:50]:
            try:
                external_texts.append(fp.read_text(encoding="utf-8")[:5000])
            except Exception:
                pass

    # Step A: 8 Duo Blueprints (strategy strictly NOT disclosed)
    bp_prog_path = zones["PRIVATE_SOURCE"] / "duo_blueprints_progress.jsonl"
    bp_done = {r["internal_slot"]: r for r in _read_jsonl(bp_prog_path) if isinstance(r.get("internal_slot"), str)}
    blueprints: dict[str, dict[str, Any]] = {}
    for d in design["duos"]:
        slot = d["internal_slot"]
        if slot in bp_done:
            blueprints[slot] = bp_done[slot]
            continue
        prompt = (
            f"オリジナル漫才コンビの設定票を作成してください。エンジン:{d['engine']}、"
            f"題材領域1:{TOPIC_DOMAIN_LABELS[d['topic_round1']]}、題材領域2:{TOPIC_DOMAIN_LABELS[d['topic_round2']]}。"
            'JSONのみ: {"duo_identity":"...","stage_name":"...","speaker_A":"...","speaker_B":"...",'
            '"engine":"...","character_invariant":"...","topic_A":"...","topic_B":"...","premise_A":"...","premise_B":"..."}'
        )

        def _inv_bp() -> dict[str, Any]:
            if api_fn is not None:
                return api_fn("generate_bp", f"BP_{slot}", prompt, model, d)
            if dry_run:
                return _mock_duo_blueprint(d, model)
            return _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.7)

        res, _ = _call_with_budget_and_retries(
            budget_path, "generate", f"BP_{slot}", model, _inv_bp, max_tech_retries=max_tech_retries, max_budget_total=max_budget_total
        )
        bp_rec = {"internal_slot": slot, **res["parsed"], "usage_metadata": res.get("usage_metadata") or {}}
        _append_jsonl_lf(bp_prog_path, bp_rec)
        blueprints[slot] = bp_rec

    # Step B: 16 Base Scripts (8 duos x 2)
    base_prog_path = zones["PRIVATE_SOURCE"] / "base_scripts_progress.jsonl"
    base_done = {r["base_id"]: r for r in _read_jsonl(base_prog_path) if isinstance(r.get("base_id"), str)}
    base_scripts: dict[str, dict[str, Any]] = {}
    for d in design["duos"]:
        slot = d["internal_slot"]
        bp = blueprints[slot]
        for rno, tkey in ((1, "topic_A"), (2, "topic_B")):
            bid = f"{slot}_R{rno}"
            if bid in base_done:
                base_scripts[bid] = base_done[bid]
                continue
            topic = str(bp[tkey])
            prompt = f"漫才ベース台本を作成（1100〜1400字・32〜42ターン・ト書き0件）。題材:{topic}。JSONのみ: {{\"turns\":[{{\"speaker\":\"A\",\"text\":\"...\"}}]}}"

            def _inv_base() -> dict[str, Any]:
                if api_fn is not None:
                    return api_fn("generate_base", f"BASE_{bid}", prompt, model, d, rno)
                if dry_run:
                    return {
                        "model_requested": model,
                        "model_version": f"{model}-mock-vm1",
                        "finish_reason": "STOP",
                        "usage_metadata": {"input_tokens": 320, "output_tokens": 700, "thinking_tokens": 120, "total_tokens": 1140},
                        "parsed": {"turns": _mock_script_turns(d["duo_index"], rno, topic, "BASE")},
                    }
                return _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.7)

            res, _ = _call_with_budget_and_retries(
                budget_path, "generate", f"BASE_{bid}", model, _inv_base, max_tech_retries=max_tech_retries, max_budget_total=max_budget_total
            )
            turns = (res.get("parsed") or {}).get("turns")
            rec = {"base_id": bid, "internal_slot": slot, "round_no": rno, "topic": topic, "turns": turns, "usage_metadata": res.get("usage_metadata") or {}}
            _append_jsonl_lf(base_prog_path, rec)
            base_scripts[bid] = rec

    # Step C: 16 Strategy Revisions (1 API each, max 1 repair on constraint violation)
    gen_prog_path = zones["PRIVATE_SOURCE"] / "generated_scripts_progress.jsonl"
    gen_done = {r["script_id"]: r for r in _read_jsonl(gen_prog_path) if isinstance(r.get("script_id"), str)}
    generated_scripts: dict[str, dict[str, Any]] = {}
    gen_meta_entries: list[dict[str, Any]] = []

    for d in design["duos"]:
        slot = d["internal_slot"]
        bp = blueprints[slot]
        strat = d["strategy"]
        duo_own_texts: list[str] = []
        for rno in (1, 2):
            sid = f"{slot}_R{rno}"
            if sid in gen_done:
                generated_scripts[sid] = gen_done[sid]
                duo_own_texts.append("".join(t["text"] for t in gen_done[sid]["turns"]))
                continue
            base_rec = base_scripts[sid]
            prompt = _build_strategy_revision_prompt(base_rec["turns"], strat, base_rec["topic"])

            def _inv_rev(call_slot: str, pool: str) -> dict[str, Any]:
                def _inner() -> dict[str, Any]:
                    if api_fn is not None:
                        return api_fn("generate_rev", call_slot, prompt, model, d, rno)
                    if dry_run:
                        turns_rev = _mock_script_turns(d["duo_index"], rno, base_rec["topic"], strat)
                        parsed_out: dict[str, Any] = {"turns": turns_rev}
                        if strat == "S2_SIX_ROLE":
                            parsed_out["candidate_summaries"] = [{"candidate_id": c, "note": f"案{c}"} for c in CANDIDATE_IDS]
                            parsed_out["candidate_ratings"] = {v: {c: 6 for c in CANDIDATE_IDS} for v in VIEWS_6}
                        return {
                            "model_requested": model,
                            "model_version": f"{model}-mock-vm1",
                            "finish_reason": "STOP",
                            "usage_metadata": {"input_tokens": 900, "output_tokens": 820, "thinking_tokens": 240, "total_tokens": 1960},
                            "parsed": parsed_out,
                        }
                    return _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.5)

                res, _ = _call_with_budget_and_retries(
                    budget_path, "generate", call_slot, model, _inner, budget_pool=pool, max_tech_retries=max_tech_retries, max_budget_total=max_budget_total
                )
                return res

            res = _inv_rev(f"REV_{sid}", "base")
            parsed = res.get("parsed") or {}
            turns = parsed.get("turns")
            val = validate_virtual_m1_script(turns, forbidden_texts=external_texts + duo_own_texts)
            if not val["passed"]:
                res = _inv_rev(f"REV_{sid}__repair1", "repair")
                parsed = res.get("parsed") or {}
                turns = parsed.get("turns")
                val = validate_virtual_m1_script(turns, forbidden_texts=external_texts + duo_own_texts)
            if not val["passed"]:
                _raise_opaque_guard(out_root, f"SCRIPT_VALIDATION_FAILED:{sid}", str(val["violations"]))

            neutral_text = _render_neutral_script_lines(turns, bp["speaker_A"], bp["speaker_B"])
            rec = {
                "script_id": sid,
                "internal_slot": slot,
                "round_no": rno,
                "strategy": strat,
                "topic": base_rec["topic"],
                "turns": turns,
                "neutral_text": neutral_text,
                "validation": val,
                "usage_metadata": res.get("usage_metadata") or {},
            }
            _append_jsonl_lf(gen_prog_path, rec)
            generated_scripts[sid] = rec
            duo_own_texts.append("".join(t["text"] for t in turns))
            gen_meta_entries.append({"script_id": sid, "metrics": val["metrics"], "usage": rec["usage_metadata"]})

    # Freeze GENERATION_LOCK & Private Keys
    _write_json_lf(zones["PRIVATE_SOURCE"] / "duo_blueprints.json", {"duos": list(blueprints.values())})
    _write_json_lf(zones["PRIVATE_SOURCE"] / "base_scripts.json", {"scripts": list(base_scripts.values())})
    _write_json_lf(zones["PRIVATE_SOURCE"] / "generated_scripts.json", {"scripts": list(generated_scripts.values())})
    _write_json_lf(zones["PRIVATE_SOURCE"] / "generation_metadata.json", {"entries": gen_meta_entries})

    strat_map = {d["blind_r1_id"]: {"internal_slot": d["internal_slot"], "engine": d["engine"], "strategy": d["strategy"], "stage_name": blueprints[d["internal_slot"]]["stage_name"]} for d in design["duos"]}
    topic_map = {d["blind_r1_id"]: {"topic_round1": d["topic_round1"], "topic_round2": d["topic_round2"]} for d in design["duos"]}
    blind_id_map = {d["blind_r1_id"]: {"internal_slot": d["internal_slot"], "r1_script_id": f"{d['internal_slot']}_R{2 if d['round_order_flipped'] else 1}", "r2_script_id": f"{d['internal_slot']}_R{1 if d['round_order_flipped'] else 2}"} for d in design["duos"]}

    _write_json_lf(zones["PRIVATE_KEY"] / "strategy_assignment.json", strat_map)
    _write_json_lf(zones["PRIVATE_KEY"] / "topic_assignment.json", topic_map)
    _write_json_lf(zones["PRIVATE_KEY"] / "blind_id_map.json", blind_id_map)
    _write_json_lf(zones["PRIVATE_KEY"] / "tiebreak_lock.json", {"r1_order": design["tiebreak_r1_order"]})
    _write_json_lf(zones["PRIVATE_KEY"] / "scoring_lock.json", {"formula": "Official_i = 100 * ((8-rG)/7 + (8-rC)/7 + (8-rH)/7)/3"})

    # Build HUMAN_BLIND & PUBLIC_BLIND Round 1 packs (zero secret leaks!)
    rng_ord = random.Random(seed + 11)
    r1_entries_human: list[dict[str, Any]] = []
    for bid in BLIND_R1_IDS:
        sid = blind_id_map[bid]["r1_script_id"]
        r1_entries_human.append({"blind_id": bid, "script_text": generated_scripts[sid]["neutral_text"]})
    rng_ord.shuffle(r1_entries_human)

    # ChatGPT Pack A & Pack B (exact reverse order, fresh anonymous IDs)
    cg_a_entries: list[dict[str, Any]] = []
    cg_b_entries: list[dict[str, Any]] = []
    cg_r1_map_a: dict[str, str] = {}
    cg_r1_map_b: dict[str, str] = {}
    cg_order = list(BLIND_R1_IDS)
    rng_ord.shuffle(cg_order)
    for idx, bid in enumerate(cg_order, 1):
        cid = f"CGR1A_{idx:02d}"
        cg_r1_map_a[cid] = bid
        cg_a_entries.append({"blind_id": cid, "script_text": generated_scripts[blind_id_map[bid]["r1_script_id"]]["neutral_text"]})
    for idx, bid in enumerate(reversed(cg_order), 1):
        cid = f"CGR1B_{idx:02d}"
        cg_r1_map_b[cid] = bid
        cg_b_entries.append({"blind_id": cid, "script_text": generated_scripts[blind_id_map[bid]["r1_script_id"]]["neutral_text"]})

    _write_json_lf(
        zones["PRIVATE_KEY"] / "judge_order_map.json",
        {
            "human_r1_order": [e["blind_id"] for e in r1_entries_human],
            "chatgpt_r1_a_map": cg_r1_map_a,
            "chatgpt_r1_b_map": cg_r1_map_b,
        },
    )

    r1_html = _build_human_reader_html("仮想漫才グランプリ — 1本目 ブラインド観戦リーダー", "ROUND_1", r1_entries_human, "round1_ballot.json")
    r1_template = {
        "round": "ROUND_1",
        "ballots": [{"blind_id": e["blind_id"], "rank": idx, "score_100": 0, "comment": "", "guessed_strategy": ""} for idx, e in enumerate(r1_entries_human, 1)],
    }
    cg_a_md = _build_chatgpt_round1_pack_md(cg_a_entries, "PACK_A")
    cg_b_md = _build_chatgpt_round1_pack_md(cg_b_entries, "PACK_B")

    stage_names_secret = [blueprints[d["internal_slot"]]["stage_name"] for d in design["duos"]]
    leak_ok, leak_errs = validate_human_blind_zero_leak(
        [r1_html, json.dumps(r1_template, ensure_ascii=False), cg_a_md, cg_b_md],
        extra_secret_tokens=stage_names_secret,
    )
    if not leak_ok:
        _raise_opaque_guard(out_root, "HUMAN_OR_PUBLIC_BLIND_LEAK", str(leak_errs))

    r1_html_sha = _write_text_lf(zones["HUMAN_BLIND"] / "round1_reader.html", r1_html)
    _write_json_lf(zones["HUMAN_BLIND"] / "round1_ballot_template.json", r1_template)
    _write_text_lf(zones["PUBLIC_BLIND"] / "chatgpt_round1_pack_A.md", cg_a_md)
    _write_text_lf(zones["PUBLIC_BLIND"] / "chatgpt_round1_pack_B.md", cg_b_md)
    design_sha = _write_json_lf(zones["PRIVATE_KEY"] / "design_lock.json", {"generation_locked": True, "seed": seed, "round1_reader_sha256": r1_html_sha})

    return {
        "mode": "generate",
        "status": "PASS",
        "duos_count": 8,
        "scripts_count": 16,
        "design_lock_sha256": design_sha,
        "budget_used_total": len(_read_jsonl(budget_path)),
    }


# ---------------------------------------------------------------------------
# Mode 3: lock-human-r1 & Mode 4: eval-round1 (56 pairwise + 16 abs100 = 72 API)
# ---------------------------------------------------------------------------


def run_mode_lock_human_r1(out_root: pathlib.Path) -> dict[str, Any]:
    zones = prepare_seven_zones(out_root)
    ballot_path = zones["HUMAN_BLIND"] / "round1_ballot.json"
    if not ballot_path.is_file():
        _raise_opaque_guard(out_root, "HUMAN_R1_BALLOT_MISSING")
    doc = json.loads(ballot_path.read_text(encoding="utf-8"))
    ballots = doc.get("ballots") or []
    ids = [b.get("blind_id") for b in ballots]
    ranks = [b.get("rank") for b in ballots]
    if sorted(ids) != list(BLIND_R1_IDS) or sorted(ranks) != list(range(1, 9)):
        _raise_opaque_guard(out_root, "HUMAN_R1_BALLOT_INVALID_RANKS")
    for b in ballots:
        sc = b.get("score_100")
        if type(sc) is not int or not (0 <= sc <= 100):
            _raise_opaque_guard(out_root, "HUMAN_R1_BALLOT_INVALID_SCORE")
    lock_doc = {"schema_version": "HUMAN_R1_BALLOT_LOCK_V1", "locked": True, "ballots": ballots}
    sha = _write_json_lf(zones["HUMAN_BLIND"] / "human_r1_ballot_lock.json", lock_doc)
    return {"mode": "lock-human-r1", "status": "PASS", "ballots_count": 8, "lock_sha256": sha}


def _run_round_robin_56(
    out_root: pathlib.Path,
    mode_name: str,
    scripts_by_blind_id: dict[str, str],
    log_path: pathlib.Path,
    model: str,
    seed: int,
    dry_run: bool,
    max_tech_retries: int,
    max_budget_total: int,
    max_output_tokens: int,
    api_fn: Any = None,
) -> dict[str, Any]:
    """Run 28 pairs x AB/BA = 56 independent pairwise slots, verifying sum(points) == 28.0."""
    zones = prepare_seven_zones(out_root)
    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    done = {r["slot_id"]: r for r in _read_jsonl(log_path) if isinstance(r.get("slot_id"), str)}

    pairs = list(itertools.combinations(BLIND_R1_IDS, 2))
    slots: list[dict[str, Any]] = []
    for p_idx, (u, v) in enumerate(pairs, 1):
        slots.append({"slot_id": f"{mode_name}_P{p_idx:02d}_AB", "pair_key": f"{u}__{v}", "u": u, "v": v, "order": "AB"})
        slots.append({"slot_id": f"{mode_name}_P{p_idx:02d}_BA", "pair_key": f"{u}__{v}", "u": u, "v": v, "order": "BA"})
    rng = random.Random(seed)
    rng.shuffle(slots)

    for sl in slots:
        sid = sl["slot_id"]
        if sid in done:
            continue
        sa, sb = (scripts_by_blind_id[sl["u"]], scripts_by_blind_id[sl["v"]]) if sl["order"] == "AB" else (scripts_by_blind_id[sl["v"]], scripts_by_blind_id[sl["u"]])
        prompt = _build_eval_pair_prompt(sid, sa, sb)

        parsed_res: dict[str, Any] | None = None
        last_res: dict[str, Any] = {}
        for utj_try in range(MAX_UTJ_RETRIES + 1):
            call_sid = sid if utj_try == 0 else f"{sid}__utj_{utj_try}"
            pool = "base" if utj_try == 0 else "utj_retry"

            def _inv() -> dict[str, Any]:
                if api_fn is not None:
                    res = api_fn(mode_name, call_sid, prompt, model, sl)
                elif dry_run:
                    res = _mock_pair_eval_call(sid, sa, sb, model)
                else:
                    res = _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3)
                res["parsed"] = _validate_pair_eval_payload(res.get("parsed"))
                return res

            last_res, _ = _call_with_budget_and_retries(
                budget_path, mode_name, call_sid, model, _inv, budget_pool=pool, max_tech_retries=max_tech_retries, max_budget_total=max_budget_total
            )
            if last_res["parsed"]["preference"] != "UNABLE_TO_JUDGE":
                parsed_res = last_res["parsed"]
                break

        if parsed_res is None:
            _raise_opaque_guard(out_root, f"UNRESOLVED_UTJ_HOLD:{sid}")

        rec = {
            "slot_id": sid,
            "pair_key": sl["pair_key"],
            "u": sl["u"],
            "v": sl["v"],
            "order": sl["order"],
            "result": parsed_res,
            "usage_metadata": last_res.get("usage_metadata") or {},
        }
        _append_jsonl_lf(log_path, rec)
        done[sid] = rec

    all_recs = [done[sl["slot_id"]] for sl in slots]
    agg = aggregate_round_robin_56(all_recs)
    if abs(agg["total_points_sum"] - 28.0) > 1e-9:
        _raise_opaque_guard(out_root, "ROUND_ROBIN_SUM_IDENTITY_FAILED")
    return agg


def aggregate_round_robin_56(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate 56 AB/BA pairwise records into points (sum == 28.0) and 6-state + A/B-fixed position stats."""
    if len(records) != 56:
        raise VirtualM1GuardError(f"EXPECTED_56_SLOTS:got={len(records)}")
    by_pair: dict[str, dict[str, dict[str, Any]]] = collections.defaultdict(dict)
    for r in records:
        by_pair[r["pair_key"]][r["order"]] = r
    if len(by_pair) != 28:
        raise VirtualM1GuardError("EXPECTED_28_UNIQUE_PAIRS")

    points: dict[str, float] = {bid: 0.0 for bid in BLIND_R1_IDS}
    head_to_head: dict[tuple[str, str], float] = {}
    pos_states = {"CONSISTENT_WIN": 0, "ONE_WIN_ONE_TIE": 0, "STABLE_TIE": 0, "A_FIXED_FLIP": 0, "B_FIXED_FLIP": 0}

    for pkey, pair_map in by_pair.items():
        if "AB" not in pair_map or "BA" not in pair_map:
            raise VirtualM1GuardError("MISSING_AB_OR_BA_SLOT")
        r_ab, r_ba = pair_map["AB"], pair_map["BA"]
        u, v = r_ab["u"], r_ab["v"]
        p_ab = r_ab["result"]["preference"]
        p_ba = r_ba["result"]["preference"]

        # Map AB & BA to score for u (1.0 win, 0.5 tie, 0.0 loss); each pair contributes 1.0 total (0.5 per order)!
        u_ab = 0.5 if p_ab == "A" else (0.25 if p_ab == "TIE" else 0.0)
        u_ba = 0.5 if p_ba == "B" else (0.25 if p_ba == "TIE" else 0.0)
        u_pts = u_ab + u_ba
        v_pts = 1.0 - u_pts
        points[u] += u_pts
        points[v] += v_pts
        head_to_head[(u, v)] = u_pts
        head_to_head[(v, u)] = v_pts

        if p_ab == "TIE" and p_ba == "TIE":
            pos_states["STABLE_TIE"] += 1
        elif (p_ab == "A" and p_ba == "B") or (p_ab == "B" and p_ba == "A"):
            pos_states["CONSISTENT_WIN"] += 1
        elif p_ab == "A" and p_ba == "A":
            pos_states["A_FIXED_FLIP"] += 1
        elif p_ab == "B" and p_ba == "B":
            pos_states["B_FIXED_FLIP"] += 1
        else:
            pos_states["ONE_WIN_ONE_TIE"] += 1

    # Average ranks (1 = highest points)
    ranks = _compute_fractional_ranks(points)
    return {
        "points": points,
        "ranks": ranks,
        "total_points_sum": sum(points.values()),
        "position_states": pos_states,
        "head_to_head": {f"{a}__{b}": val for (a, b), val in head_to_head.items()},
    }


def _compute_fractional_ranks(scores: dict[str, float]) -> dict[str, float]:
    """Compute 1-based fractional (average) ranks descending by score."""
    ordered = sorted(scores.items(), key=lambda kv: -kv[1])
    ranks: dict[str, float] = {}
    i = 0
    while i < len(ordered):
        j = i
        while j + 1 < len(ordered) and abs(ordered[j + 1][1] - ordered[i][1]) <= 1e-12:
            j += 1
        avg_r = (i + 1 + j + 1) / 2.0
        for k in range(i, j + 1):
            ranks[ordered[k][0]] = avg_r
        i = j + 1
    return ranks


def run_mode_eval_round1(
    out_root: pathlib.Path,
    model: str = DEFAULT_MODEL,
    seed: int = DEFAULT_SEED,
    dry_run: bool = False,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
    max_output_tokens: int = DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
    api_fn: Any = None,
) -> dict[str, Any]:
    zones = prepare_seven_zones(out_root)
    if not (zones["HUMAN_BLIND"] / "human_r1_ballot_lock.json").is_file():
        _raise_opaque_guard(out_root, "HUMAN_R1_BALLOT_NOT_LOCKED")

    blind_map = json.loads((zones["PRIVATE_KEY"] / "blind_id_map.json").read_text(encoding="utf-8"))
    gen_doc = json.loads((zones["PRIVATE_SOURCE"] / "generated_scripts.json").read_text(encoding="utf-8"))
    scripts_by_sid = {s["script_id"]: s["neutral_text"] for s in gen_doc["scripts"]}
    r1_scripts = {bid: scripts_by_sid[blind_map[bid]["r1_script_id"]] for bid in BLIND_R1_IDS}

    agg = _run_round_robin_56(
        out_root,
        "eval-round1",
        r1_scripts,
        zones["PRIVATE_EVAL"] / "gemini_round1_pairwise.jsonl",
        model,
        seed + 21,
        dry_run,
        max_tech_retries,
        max_budget_total,
        max_output_tokens,
        api_fn=api_fn,
    )

    # 16 independent abs100 spectator scores (all 16 scripts) -> isolated in PRIVATE_EVAL
    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    abs_path = zones["PRIVATE_EVAL"] / "gemini_abs100_log.jsonl"
    abs_done = {r["slot_id"] for r in _read_jsonl(abs_path) if isinstance(r.get("slot_id"), str)}
    for bid in BLIND_R1_IDS:
        for rlabel, key_field in (("R1", "r1_script_id"), ("R2", "r2_script_id")):
            slot_id = f"ABS100_{bid}_{rlabel}"
            if slot_id in abs_done:
                continue
            txt = scripts_by_sid[blind_map[bid][key_field]]
            prompt = (
                f"漫才台本を4観点（各25点満点・合計100点）で採点し短評を出力してください。\n{txt}\n"
                'JSONのみ: {"J1_peak":20,"J2_dialogue":20,"J3_worldview":20,"J4_craft":20,"comment":"..."}'
            )

            def _inv_abs() -> dict[str, Any]:
                if api_fn is not None:
                    return api_fn("eval-abs100", slot_id, prompt, model)
                if dry_run:
                    hv = int(hashlib.sha256(txt.encode("utf-8")).hexdigest()[:6], 16)
                    j1, j2, j3, j4 = 18 + (hv % 7), 18 + ((hv >> 3) % 7), 18 + ((hv >> 6) % 7), 18 + ((hv >> 9) % 7)
                    return {
                        "model_requested": model,
                        "model_version": f"{model}-mock-vm1",
                        "finish_reason": "STOP",
                        "usage_metadata": {"input_tokens": 300, "output_tokens": 80, "thinking_tokens": 40, "total_tokens": 420},
                        "parsed": {"J1_peak": j1, "J2_dialogue": j2, "J3_worldview": j3, "J4_craft": j4, "comment": "構成と掛け合いのバランスが良い。"},
                    }
                return _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3)

            res, _ = _call_with_budget_and_retries(
                budget_path, "eval-round1", slot_id, model, _inv_abs, max_tech_retries=max_tech_retries, max_budget_total=max_budget_total
            )
            p = res["parsed"]
            tot = int(p["J1_peak"]) + int(p["J2_dialogue"]) + int(p["J3_worldview"]) + int(p["J4_craft"])
            _append_jsonl_lf(
                abs_path,
                {"slot_id": slot_id, "blind_r1_id": bid, "round": rlabel, "total_100": tot, "scores": p, "usage_metadata": res.get("usage_metadata") or {}},
            )
            abs_done.add(slot_id)

    return {
        "mode": "eval-round1",
        "status": "PASS",
        "pairwise_slots": 56,
        "abs100_slots": len(abs_done),
        "points_sum_check": agg["total_points_sum"],
        "budget_used_total": len(_read_jsonl(budget_path)),
    }


# ---------------------------------------------------------------------------
# Mode 5: select-finalists (3-block equal-weight rank formula + 5-stage tiebreak)
# ---------------------------------------------------------------------------


def compute_official_round1_ranking(
    rank_g: dict[str, float],
    rank_c: dict[str, float],
    rank_h: dict[str, float],
    head_to_head_g: dict[str, float],
    tiebreak_order: list[str],
) -> list[dict[str, Any]]:
    """Compute Official_i = 100 * ((8-rG)/7 + (8-rC)/7 + (8-rH)/7)/3 with 5-stage deterministic tiebreak."""
    tb_pos = {bid: idx for idx, bid in enumerate(tiebreak_order)}
    rows: list[dict[str, Any]] = []
    for bid in BLIND_R1_IDS:
        rg, rc, rh = float(rank_g[bid]), float(rank_c[bid]), float(rank_h[bid])
        official = 100.0 * (((8.0 - rg) / 7.0) + ((8.0 - rc) / 7.0) + ((8.0 - rh) / 7.0)) / 3.0
        first_blocks = sum(1 for r in (rg, rc, rh) if r <= 1.0 + 1e-9)
        top3_blocks = sum(1 for r in (rg, rc, rh) if r <= 3.0 + 1e-9)
        rows.append(
            {
                "blind_r1_id": bid,
                "rank_G": rg,
                "rank_C": rc,
                "rank_H": rh,
                "official_score_unrounded": official,
                "first_place_blocks": first_blocks,
                "top3_blocks": top3_blocks,
                "tiebreak_lock_pos": tb_pos.get(bid, 99),
            }
        )

    # Group by (round(official, 12), first_blocks, top3_blocks) to apply Stage 4 mini-league among exact ties
    def _base_key(r: dict[str, Any]) -> tuple[float, int, int]:
        return (round(r["official_score_unrounded"], 12), r["first_place_blocks"], r["top3_blocks"])

    groups: dict[tuple[float, int, int], list[dict[str, Any]]] = collections.defaultdict(list)
    for r in rows:
        groups[_base_key(r)].append(r)

    final_sorted: list[dict[str, Any]] = []
    for gk in sorted(groups.keys(), reverse=True):
        grp = groups[gk]
        if len(grp) > 1:
            ids = [x["blind_r1_id"] for x in grp]
            for x in grp:
                u = x["blind_r1_id"]
                x["mini_league_pts"] = sum(head_to_head_g.get(f"{u}__{v}", 0.5) for v in ids if v != u)
            grp.sort(key=lambda x: (-x["mini_league_pts"], x["tiebreak_lock_pos"]))
        else:
            grp[0]["mini_league_pts"] = 0.0
        final_sorted.extend(grp)

    for idx, r in enumerate(final_sorted, 1):
        r["official_rank"] = idx
    return final_sorted


def _parse_chatgpt_r1_import(
    path_a: pathlib.Path,
    path_b: pathlib.Path,
    map_a: dict[str, str],
    map_b: dict[str, str],
) -> dict[str, float]:
    """Load ChatGPT Round 1 Pack A & B JSON rankings and average ranks per DUO_01..08."""
    def _load(p: pathlib.Path, id_map: dict[str, str]) -> dict[str, float]:
        doc = json.loads(p.read_text(encoding="utf-8"))
        items = doc if isinstance(doc, list) else (doc.get("rankings") or doc.get("evaluations") or [])
        out: dict[str, float] = {}
        for it in items:
            cid = str(it.get("blind_id") or it.get("pair_id") or "").strip()
            if cid not in id_map:
                raise VirtualM1GuardError("CHATGPT_R1_UNKNOWN_ID")
            out[id_map[cid]] = float(it["rank"])
        if sorted(out.keys()) != list(BLIND_R1_IDS):
            raise VirtualM1GuardError("CHATGPT_R1_INCOMPLETE_8")
        return out

    ra = _load(path_a, map_a)
    rb = _load(path_b, map_b)
    avg = {bid: (ra[bid] + rb[bid]) / 2.0 for bid in BLIND_R1_IDS}
    return _compute_fractional_ranks({bid: -avg[bid] for bid in BLIND_R1_IDS})


def _build_chatgpt_final_pack_md(entries: list[dict[str, Any]], pack_label: str) -> str:
    lines = [
        f"# 日本語漫才 最終決戦（3組）ブラインド順位評価パック（順序: {pack_label}）",
        "",
        "- 提示された3本を本文のみから比較し、1位〜3位の順位（1が優勝）をJSONのみで出力してください。",
        '- 出力JSON: `{"pack":"' + pack_label + '","ranking":["FINAL_X","FINAL_Y","FINAL_Z"],"reason":"..."}`',
        "",
    ]
    for e in entries:
        lines.extend([f"## {e['blind_id']}", "", e["script_text"], "", "---", ""])
    return "\n".join(lines)


def run_mode_select_finalists(
    out_root: pathlib.Path,
    chatgpt_r1_a_json: pathlib.Path,
    chatgpt_r1_b_json: pathlib.Path,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    zones = prepare_seven_zones(out_root)
    h_lock_path = zones["HUMAN_BLIND"] / "human_r1_ballot_lock.json"
    g_log_path = zones["PRIVATE_EVAL"] / "gemini_round1_pairwise.jsonl"
    if not h_lock_path.is_file() or not g_log_path.is_file():
        _raise_opaque_guard(out_root, "SELECT_FINALISTS_PREREQ_MISSING")

    h_doc = json.loads(h_lock_path.read_text(encoding="utf-8"))
    rank_h = {b["blind_id"]: float(b["rank"]) for b in h_doc["ballots"]}
    agg_g = aggregate_round_robin_56(_read_jsonl(g_log_path))
    order_map = json.loads((zones["PRIVATE_KEY"] / "judge_order_map.json").read_text(encoding="utf-8"))
    rank_c = _parse_chatgpt_r1_import(chatgpt_r1_a_json, chatgpt_r1_b_json, order_map["chatgpt_r1_a_map"], order_map["chatgpt_r1_b_map"])
    _write_json_lf(zones["PRIVATE_EVAL"] / "chatgpt_round1_import.json", {"rank_C": rank_c})

    tb_lock = json.loads((zones["PRIVATE_KEY"] / "tiebreak_lock.json").read_text(encoding="utf-8"))
    standings = compute_official_round1_ranking(agg_g["ranks"], rank_c, rank_h, agg_g["head_to_head"], tb_lock["r1_order"])
    top3_r1_ids = [r["blind_r1_id"] for r in standings[:3]]

    # Re-assign fresh opaque FINAL_X/Y/Z IDs (shuffled independently of R1 rank!)
    rng = random.Random(seed + 303)
    shuffled_top3 = list(top3_r1_ids)
    rng.shuffle(shuffled_top3)
    final_id_map = {fid: r1_id for fid, r1_id in zip(BLIND_FINAL_IDS, shuffled_top3)}
    tb_final = list(BLIND_FINAL_IDS)
    rng.shuffle(tb_final)

    blind_map = json.loads((zones["PRIVATE_KEY"] / "blind_id_map.json").read_text(encoding="utf-8"))
    blind_map["final_id_map"] = final_id_map
    _write_json_lf(zones["PRIVATE_KEY"] / "blind_id_map.json", blind_map)
    tb_lock["final_order"] = tb_final
    _write_json_lf(zones["PRIVATE_KEY"] / "tiebreak_lock.json", tb_lock)
    _write_json_lf(zones["PRIVATE_KEY"] / "round1_standings_sealed.json", {"standings": standings, "top3_r1_ids": top3_r1_ids})

    gen_doc = json.loads((zones["PRIVATE_SOURCE"] / "generated_scripts.json").read_text(encoding="utf-8"))
    scripts_by_sid = {s["script_id"]: s["neutral_text"] for s in gen_doc["scripts"]}
    final_entries = [
        {"blind_id": fid, "script_text": scripts_by_sid[blind_map[r1_id]["r2_script_id"]]}
        for fid, r1_id in final_id_map.items()
    ]
    r2_html = _build_human_reader_html("仮想漫才グランプリ — 最終決戦（3組）ブラインド観戦リーダー", "FINAL", final_entries, "final_ballot.json")
    final_tpl = {
        "round": "FINAL",
        "champion_vote": "FINAL_X",
        "ballots": [{"blind_id": fid, "rank": idx, "score_100": 0, "comment": ""} for idx, fid in enumerate(BLIND_FINAL_IDS, 1)],
    }
    cg_fa_md = _build_chatgpt_final_pack_md(final_entries, "FINAL_A")
    cg_fb_md = _build_chatgpt_final_pack_md(list(reversed(final_entries)), "FINAL_B")

    strat_map = json.loads((zones["PRIVATE_KEY"] / "strategy_assignment.json").read_text(encoding="utf-8"))
    stage_names = [v["stage_name"] for v in strat_map.values()]
    leak_ok, leak_errs = validate_human_blind_zero_leak(
        [r2_html, json.dumps(final_tpl, ensure_ascii=False), cg_fa_md, cg_fb_md],
        extra_secret_tokens=stage_names + list(BLIND_R1_IDS),
    )
    if not leak_ok:
        _raise_opaque_guard(out_root, "FINAL_BLIND_LEAK_DETECTED", str(leak_errs))

    r2_sha = _write_text_lf(zones["HUMAN_BLIND"] / "round2_reader.html", r2_html)
    _write_json_lf(zones["HUMAN_BLIND"] / "final_ballot_template.json", final_tpl)
    _write_text_lf(zones["PUBLIC_BLIND"] / "chatgpt_final_pack_A.md", cg_fa_md)
    _write_text_lf(zones["PUBLIC_BLIND"] / "chatgpt_final_pack_B.md", cg_fb_md)

    return {"mode": "select-finalists", "status": "PASS", "finalists_count": 3, "round2_reader_sha256": r2_sha}


# ---------------------------------------------------------------------------
# Mode 6: lock-human-final & Mode 7: eval-final (3! = 6 permutations)
# ---------------------------------------------------------------------------


def run_mode_lock_human_final(out_root: pathlib.Path) -> dict[str, Any]:
    zones = prepare_seven_zones(out_root)
    bpath = zones["HUMAN_BLIND"] / "final_ballot.json"
    if not bpath.is_file():
        _raise_opaque_guard(out_root, "HUMAN_FINAL_BALLOT_MISSING")
    doc = json.loads(bpath.read_text(encoding="utf-8"))
    ballots = doc.get("ballots") or []
    ids = [b.get("blind_id") for b in ballots]
    ranks = [b.get("rank") for b in ballots]
    if sorted(ids) != list(BLIND_FINAL_IDS) or sorted(ranks) != [1, 2, 3]:
        _raise_opaque_guard(out_root, "HUMAN_FINAL_BALLOT_INVALID")
    champ = doc.get("champion_vote") or next(b["blind_id"] for b in ballots if b["rank"] == 1)
    if champ not in BLIND_FINAL_IDS:
        _raise_opaque_guard(out_root, "HUMAN_FINAL_CHAMPION_INVALID")
    sha = _write_json_lf(
        zones["HUMAN_BLIND"] / "human_final_ballot_lock.json",
        {"schema_version": "HUMAN_FINAL_BALLOT_LOCK_V1", "locked": True, "champion_vote": champ, "ballots": ballots},
    )
    return {"mode": "lock-human-final", "status": "PASS", "lock_sha256": sha}


def aggregate_final_6perm(records: list[dict[str, Any]], tiebreak_final: list[str]) -> dict[str, Any]:
    """Aggregate 3! = 6 permutation rankings by minimum rank sum -> #1st places -> tiebreak_lock."""
    if len(records) != 6:
        raise VirtualM1GuardError(f"EXPECTED_6_FINAL_PERMS:got={len(records)}")
    rank_sums = {fid: 0 for fid in BLIND_FINAL_IDS}
    first_counts = {fid: 0 for fid in BLIND_FINAL_IDS}
    for r in records:
        rk = r["ranking"]
        if sorted(rk) != list(BLIND_FINAL_IDS):
            raise VirtualM1GuardError("INVALID_FINAL_PERM_RANKING")
        for pos, fid in enumerate(rk, 1):
            rank_sums[fid] += pos
            if pos == 1:
                first_counts[fid] += 1
    tb_pos = {fid: idx for idx, fid in enumerate(tiebreak_final)}
    ordered = sorted(BLIND_FINAL_IDS, key=lambda fid: (rank_sums[fid], -first_counts[fid], tb_pos.get(fid, 99)))
    return {
        "rank_sums": rank_sums,
        "first_counts": first_counts,
        "ranking": ordered,
        "vote": ordered[0],
        "ranks_map": {fid: float(pos) for pos, fid in enumerate(ordered, 1)},
    }


def run_mode_eval_final(
    out_root: pathlib.Path,
    model: str = DEFAULT_MODEL,
    dry_run: bool = False,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
    max_output_tokens: int = DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
    api_fn: Any = None,
) -> dict[str, Any]:
    zones = prepare_seven_zones(out_root)
    if not (zones["HUMAN_BLIND"] / "human_final_ballot_lock.json").is_file():
        _raise_opaque_guard(out_root, "HUMAN_FINAL_BALLOT_NOT_LOCKED")

    blind_map = json.loads((zones["PRIVATE_KEY"] / "blind_id_map.json").read_text(encoding="utf-8"))
    final_id_map = blind_map["final_id_map"]
    gen_doc = json.loads((zones["PRIVATE_SOURCE"] / "generated_scripts.json").read_text(encoding="utf-8"))
    scripts_by_sid = {s["script_id"]: s["neutral_text"] for s in gen_doc["scripts"]}
    final_texts = {fid: scripts_by_sid[blind_map[r1_id]["r2_script_id"]] for fid, r1_id in final_id_map.items()}

    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    log_path = zones["PRIVATE_EVAL"] / "gemini_final_6perm.jsonl"
    done = {r["slot_id"]: r for r in _read_jsonl(log_path) if isinstance(r.get("slot_id"), str)}

    perms = list(itertools.permutations(BLIND_FINAL_IDS))
    for p_idx, perm in enumerate(perms, 1):
        sid = f"FINAL_PERM_{p_idx}"
        if sid in done:
            continue
        blocks = "\n\n".join(f"【{fid}】\n{final_texts[fid]}" for fid in perm)
        prompt = f"以下の3本の漫才台本を1位〜3位に順位付けしてください。\n{blocks}\nJSONのみ: {{\"ranking\":[\"FINAL_X\",\"FINAL_Y\",\"FINAL_Z\"],\"reason\":\"...\"}}"

        def _inv() -> dict[str, Any]:
            if api_fn is not None:
                return api_fn("eval-final", sid, prompt, model, perm)
            if dry_run:
                ranked = sorted(perm, key=lambda fid: -int(hashlib.sha256(final_texts[fid].encode("utf-8")).hexdigest()[:8], 16))
                return {
                    "model_requested": model,
                    "model_version": f"{model}-mock-vm1",
                    "finish_reason": "STOP",
                    "usage_metadata": {"input_tokens": 600, "output_tokens": 80, "thinking_tokens": 50, "total_tokens": 730},
                    "parsed": {"ranking": ranked, "reason": "掛け合いとオチの強度で順位を決定した。"},
                }
            return _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3)

        res, _ = _call_with_budget_and_retries(
            budget_path, "eval-final", sid, model, _inv, max_tech_retries=max_tech_retries, max_budget_total=max_budget_total
        )
        rk = (res.get("parsed") or {}).get("ranking")
        if not isinstance(rk, list) or sorted(rk) != list(BLIND_FINAL_IDS):
            _raise_opaque_guard(out_root, f"FINAL_PERM_INVALID_RANKING:{sid}")
        rec = {"slot_id": sid, "perm": list(perm), "ranking": rk, "reason": str((res.get("parsed") or {}).get("reason") or "")[:80]}
        _append_jsonl_lf(log_path, rec)
        done[sid] = rec

    return {"mode": "eval-final", "status": "PASS", "perms_completed": len(done), "budget_used_total": len(_read_jsonl(budget_path))}


# ---------------------------------------------------------------------------
# Mode 8: eval-research (recommended 80 / standard 56 / minimum 0 API)
# ---------------------------------------------------------------------------


def _williams_latin_square_8() -> list[list[int]]:
    """Balanced 8x8 Williams Latin square (each item appears in every position and follows every other once)."""
    n = 8
    rows: list[list[int]] = []
    for i in range(n):
        row: list[int] = []
        for j in range(n):
            val = (i + (j // 2 if j % 2 == 0 else n - 1 - (j // 2))) % n
            row.append(val)
        rows.append(row)
    return rows


def run_mode_eval_research(
    out_root: pathlib.Path,
    plan: str = "recommended",
    model: str = DEFAULT_MODEL,
    seed: int = DEFAULT_SEED,
    dry_run: bool = False,
    max_tech_retries: int = DEFAULT_MAX_TECH_RETRIES,
    max_budget_total: int = DEFAULT_MAX_BUDGET_TOTAL,
    max_output_tokens: int = DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
    api_fn: Any = None,
) -> dict[str, Any]:
    zones = prepare_seven_zones(out_root)
    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    if plan == "minimum":
        return {"mode": "eval-research", "status": "SKIPPED_MINIMUM_PLAN", "plan": plan, "budget_used_total": len(_read_jsonl(budget_path))}

    blind_map = json.loads((zones["PRIVATE_KEY"] / "blind_id_map.json").read_text(encoding="utf-8"))
    gen_doc = json.loads((zones["PRIVATE_SOURCE"] / "generated_scripts.json").read_text(encoding="utf-8"))
    scripts_by_sid = {s["script_id"]: s["neutral_text"] for s in gen_doc["scripts"]}
    r1_scripts = {bid: scripts_by_sid[blind_map[bid]["r1_script_id"]] for bid in BLIND_R1_IDS}
    r2_scripts = {bid: scripts_by_sid[blind_map[bid]["r2_script_id"]] for bid in BLIND_R1_IDS}

    # 56 Round-2 pairwise slots (standard + recommended)
    _run_round_robin_56(
        out_root,
        "eval-research",
        r2_scripts,
        zones["PRIVATE_EVAL"] / "gemini_round2_pairwise.jsonl",
        model,
        seed + 51,
        dry_run,
        max_tech_retries,
        max_budget_total,
        max_output_tokens,
        api_fn=api_fn,
    )

    batch_done_cnt = 0
    ctx_done_cnt = 0
    if plan == "recommended":
        # 8 Williams Latin-square batch-order sensitivity calls
        batch_path = zones["PRIVATE_EVAL"] / "shadow_batch_order.jsonl"
        b_done = {r["slot_id"] for r in _read_jsonl(batch_path) if isinstance(r.get("slot_id"), str)}
        for r_idx, sq_row in enumerate(_williams_latin_square_8(), 1):
            sid = f"SHADOW_BATCH_{r_idx:02d}"
            if sid in b_done:
                continue
            order_ids = [BLIND_R1_IDS[c] for c in sq_row]
            prompt = f"以下の8本を1〜8位に順位付けしてください: {order_ids}"

            def _inv_b() -> dict[str, Any]:
                if api_fn is not None:
                    return api_fn("shadow_batch", sid, prompt, model, order_ids)
                if dry_run:
                    ranked = sorted(order_ids, key=lambda bid: -int(hashlib.sha256(r1_scripts[bid].encode("utf-8")).hexdigest()[:8], 16))
                    return {"parsed": {"ranking": ranked}, "usage_metadata": {"input_tokens": 500, "output_tokens": 60, "thinking_tokens": 30, "total_tokens": 590}}
                return _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3)

            res, _ = _call_with_budget_and_retries(
                budget_path, "eval-research", sid, model, _inv_b, max_tech_retries=max_tech_retries, max_budget_total=max_budget_total
            )
            _append_jsonl_lf(batch_path, {"slot_id": sid, "presented_order": order_ids, "ranking": (res.get("parsed") or {}).get("ranking") or order_ids})
            b_done.add(sid)
        batch_done_cnt = len(b_done)

        # 16 same-duo consecutive context sensitivity calls (8 duos x 2 orders: R1->R2 & R2->R1)
        ctx_path = zones["PRIVATE_EVAL"] / "shadow_same_duo_context.jsonl"
        c_done = {r["slot_id"] for r in _read_jsonl(ctx_path) if isinstance(r.get("slot_id"), str)}
        for bid in BLIND_R1_IDS:
            for ord_tag, sa, sb in (("R1_R2", r1_scripts[bid], r2_scripts[bid]), ("R2_R1", r2_scripts[bid], r1_scripts[bid])):
                sid = f"SHADOW_CTX_{bid}_{ord_tag}"
                if sid in c_done:
                    continue
                prompt = _build_eval_pair_prompt(sid, sa, sb)

                def _inv_c() -> dict[str, Any]:
                    if api_fn is not None:
                        return api_fn("shadow_ctx", sid, prompt, model)
                    if dry_run:
                        return _mock_pair_eval_call(sid, sa, sb, model)
                    return _live_gemini_json_call(model, prompt, max_output_tokens=max_output_tokens, temperature=0.3)

                res, _ = _call_with_budget_and_retries(
                    budget_path, "eval-research", sid, model, _inv_c, max_tech_retries=max_tech_retries, max_budget_total=max_budget_total
                )
                _append_jsonl_lf(ctx_path, {"slot_id": sid, "blind_r1_id": bid, "order": ord_tag, "result": res["parsed"]})
                c_done.add(sid)
        ctx_done_cnt = len(c_done)

    return {
        "mode": "eval-research",
        "status": "PASS",
        "plan": plan,
        "r2_pairwise_slots": 56,
        "shadow_batch_slots": batch_done_cnt,
        "shadow_ctx_slots": ctx_done_cnt,
        "budget_used_total": len(_read_jsonl(budget_path)),
    }


# ---------------------------------------------------------------------------
# Mode 9: finalize (Champion Verdict, Special Awards, R01-R10, Sealed & Public Release)
# ---------------------------------------------------------------------------


def decide_final_champion(
    vote_h: str,
    vote_g: str,
    vote_c: str,
    ranks_h: dict[str, float],
    ranks_g: dict[str, float],
    ranks_c: dict[str, float],
    tiebreak_final: list[str],
) -> dict[str, Any]:
    """Determine official champion: 3-block majority; on 1-1-1 tie -> rank sum -> block h2h -> tiebreak_lock."""
    counts = collections.Counter([vote_h, vote_g, vote_c])
    top_id, top_cnt = counts.most_common(1)[0]
    if top_cnt >= 2:
        return {"champion_final_id": top_id, "decided_by": "MAJORITY_VOTE", "vote_counts": dict(counts)}

    # 1-1-1 tie: Stage 1 = min rank sum across 3 blocks; Stage 2 = block-level head-to-head superiority; Stage 3 = tiebreak_lock
    rank_sums = {fid: ranks_h[fid] + ranks_g[fid] + ranks_c[fid] for fid in BLIND_FINAL_IDS}
    h2h_wins = {fid: 0 for fid in BLIND_FINAL_IDS}
    for u, v in itertools.combinations(BLIND_FINAL_IDS, 2):
        u_blocks = sum(1 for rmap in (ranks_h, ranks_g, ranks_c) if rmap[u] < rmap[v])
        v_blocks = sum(1 for rmap in (ranks_h, ranks_g, ranks_c) if rmap[v] < rmap[u])
        if u_blocks > v_blocks:
            h2h_wins[u] += 1
        elif v_blocks > u_blocks:
            h2h_wins[v] += 1
    tb_pos = {fid: idx for idx, fid in enumerate(tiebreak_final)}
    ordered = sorted(BLIND_FINAL_IDS, key=lambda fid: (rank_sums[fid], -h2h_wins[fid], tb_pos.get(fid, 99)))
    return {
        "champion_final_id": ordered[0],
        "decided_by": "TIEBREAK_1_1_1",
        "vote_counts": dict(counts),
        "final_rank_sums": rank_sums,
        "block_h2h_wins": h2h_wins,
    }


def _kendall_tau_b(x: list[float], y: list[float]) -> float:
    n = len(x)
    c = d = tx = ty = 0
    for i in range(n):
        for j in range(i + 1, n):
            dx = x[i] - x[j]
            dy = y[i] - y[j]
            sx = 0 if abs(dx) < 1e-12 else (1 if dx > 0 else -1)
            sy = 0 if abs(dy) < 1e-12 else (1 if dy > 0 else -1)
            if sx == 0 and sy == 0:
                continue
            elif sx == 0:
                tx += 1
            elif sy == 0:
                ty += 1
            elif sx == sy:
                c += 1
            else:
                d += 1
    denom = math.sqrt((c + d + tx) * (c + d + ty))
    return ((c - d) / denom) if denom > 0 else 0.0


def _parse_chatgpt_final_import(path_a: pathlib.Path, path_b: pathlib.Path, tb_final: list[str]) -> dict[str, Any]:
    def _load(p: pathlib.Path) -> list[str]:
        doc = json.loads(p.read_text(encoding="utf-8"))
        rk = doc.get("ranking") or [b["blind_id"] for b in sorted(doc.get("ballots") or [], key=lambda x: x["rank"])]
        if sorted(rk) != list(BLIND_FINAL_IDS):
            raise VirtualM1GuardError("CHATGPT_FINAL_INVALID_RANKING")
        return rk

    ra, rb = _load(path_a), _load(path_b)
    rsums = {fid: (ra.index(fid) + 1) + (rb.index(fid) + 1) for fid in BLIND_FINAL_IDS}
    tb_pos = {fid: idx for idx, fid in enumerate(tb_final)}
    ordered = sorted(BLIND_FINAL_IDS, key=lambda fid: (rsums[fid], tb_pos.get(fid, 99)))
    return {"vote": ordered[0], "ranking": ordered, "ranks_map": {fid: float(pos) for pos, fid in enumerate(ordered, 1)}, "pack_a": ra, "pack_b": rb}


def _render_audience_scoreboard_html(official: dict[str, Any]) -> str:
    rows_html = "\n".join(
        f"<tr><td>{r['official_rank']}</td><td>{html.escape(r['stage_name'])}</td>"
        f"<td>{r['official_score_unrounded']:.2f}</td><td>{html.escape(r['strategy'])}</td>"
        f"<td><input type='number' min='0' max='100' placeholder='読者採点'></td></tr>"
        for r in official["round1_standings"]
    )
    champ = html.escape(official["champion"]["stage_name"])
    return (
        "<!DOCTYPE html>\n<html lang=\"ja\">\n<head>\n<meta charset=\"utf-8\">\n"
        "<title>仮想漫才グランプリ — Audience Scoreboard</title>\n"
        "<style>body{font-family:sans-serif;max-width:960px;margin:24px auto;background:#111;color:#f5f5f5}"
        "table{width:100%;border-collapse:collapse;margin-top:16px}th,td{border:1px solid #444;padding:10px;text-align:center}"
        "th{background:#222}</style>\n</head>\n<body>\n"
        f"<h1>仮想漫才グランプリ — 公式スコアボード（優勝: {champ}）</h1>\n"
        "<p>読者セルフ採点モード: 右端の欄にあなた自身の100点採点を入力して観戦できます。</p>\n"
        "<table><thead><tr><th>公式順位</th><th>コンビ名</th><th>公式ポイント</th><th>戦略</th><th>読者セルフ採点</th></tr></thead>"
        f"<tbody>\n{rows_html}\n</tbody></table>\n</body>\n</html>\n"
    )


def run_mode_finalize(
    out_root: pathlib.Path,
    chatgpt_final_a_json: pathlib.Path,
    chatgpt_final_b_json: pathlib.Path,
) -> dict[str, Any]:
    zones = prepare_seven_zones(out_root)
    h_r1_path = zones["HUMAN_BLIND"] / "human_r1_ballot_lock.json"
    h_fin_path = zones["HUMAN_BLIND"] / "human_final_ballot_lock.json"
    g_r1_path = zones["PRIVATE_EVAL"] / "gemini_round1_pairwise.jsonl"
    g_fin_path = zones["PRIVATE_EVAL"] / "gemini_final_6perm.jsonl"
    c_r1_path = zones["PRIVATE_EVAL"] / "chatgpt_round1_import.json"
    if not all(p.is_file() for p in (h_r1_path, h_fin_path, g_r1_path, g_fin_path, c_r1_path)):
        _raise_opaque_guard(out_root, "FINALIZE_PREREQUISITE_LOCKS_MISSING")

    strat_map = json.loads((zones["PRIVATE_KEY"] / "strategy_assignment.json").read_text(encoding="utf-8"))
    blind_map = json.loads((zones["PRIVATE_KEY"] / "blind_id_map.json").read_text(encoding="utf-8"))
    tb_lock = json.loads((zones["PRIVATE_KEY"] / "tiebreak_lock.json").read_text(encoding="utf-8"))
    standings_doc = json.loads((zones["PRIVATE_KEY"] / "round1_standings_sealed.json").read_text(encoding="utf-8"))
    standings = standings_doc["standings"]
    final_id_map = blind_map["final_id_map"]

    # Enrich standings with revealed stage_name, strategy, engine
    for r in standings:
        sm = strat_map[r["blind_r1_id"]]
        r["stage_name"] = sm["stage_name"]
        r["strategy"] = sm["strategy"]
        r["engine"] = sm["engine"]

    # Final 3-block votes
    h_fin = json.loads(h_fin_path.read_text(encoding="utf-8"))
    ranks_h_fin = {b["blind_id"]: float(b["rank"]) for b in h_fin["ballots"]}
    g_fin_agg = aggregate_final_6perm(_read_jsonl(g_fin_path), tb_lock["final_order"])
    c_fin_agg = _parse_chatgpt_final_import(chatgpt_final_a_json, chatgpt_final_b_json, tb_lock["final_order"])
    _write_json_lf(zones["PRIVATE_EVAL"] / "chatgpt_final_import.json", c_fin_agg)

    champ_res = decide_final_champion(
        h_fin["champion_vote"], g_fin_agg["vote"], c_fin_agg["vote"],
        ranks_h_fin, g_fin_agg["ranks_map"], c_fin_agg["ranks_map"], tb_lock["final_order"],
    )
    champ_r1_id = final_id_map[champ_res["champion_final_id"]]
    champ_info = {"final_id": champ_res["champion_final_id"], "blind_r1_id": champ_r1_id, **strat_map[champ_r1_id], **champ_res}

    # Special Awards (deterministic from R1 standings & abs100 scores)
    abs_rows = _read_jsonl(zones["PRIVATE_EVAL"] / "gemini_abs100_log.jsonl")
    abs_r1 = {r["blind_r1_id"]: r for r in abs_rows if r.get("round") == "R1"}
    abs_r2 = {r["blind_r1_id"]: r for r in abs_rows if r.get("round") == "R2"}

    def _top_by(key_fn: Any) -> str:
        best = min(standings, key=key_fn)
        return best["stage_name"]

    awards = {
        "人間審査員賞": _top_by(lambda r: (r["rank_H"], r["official_rank"])),
        "Gemini審査員賞": _top_by(lambda r: (r["rank_G"], r["official_rank"])),
        "ChatGPT審査員賞": _top_by(lambda r: (r["rank_C"], r["official_rank"])),
        "最大瞬間風速賞": max(BLIND_R1_IDS, key=lambda b: abs_r1.get(b, {}).get("scores", {}).get("J1_peak", 0)),
        "掛け合い賞": max(BLIND_R1_IDS, key=lambda b: abs_r1.get(b, {}).get("scores", {}).get("J2_dialogue", 0)),
        "世界観賞": max(BLIND_R1_IDS, key=lambda b: abs_r1.get(b, {}).get("scores", {}).get("J3_worldview", 0)),
        "完成度賞": max(BLIND_R1_IDS, key=lambda b: abs_r1.get(b, {}).get("scores", {}).get("J4_craft", 0)),
        "二本目躍進賞": max(BLIND_R1_IDS, key=lambda b: abs_r2.get(b, {}).get("total_100", 0) - abs_r1.get(b, {}).get("total_100", 0)),
    }
    for ak in ("最大瞬間風速賞", "掛け合い賞", "世界観賞", "完成度賞", "二本目躍進賞"):
        awards[ak] = strat_map[awards[ak]]["stage_name"]

    official_doc = {
        "schema_version": "JC03_VIRTUAL_M1_OFFICIAL_RESULTS_V1",
        "experiment_id": EXPERIMENT_ID,
        "champion": champ_info,
        "final_block_votes": {"human": h_fin["champion_vote"], "gemini": g_fin_agg["vote"], "chatgpt": c_fin_agg["vote"]},
        "round1_standings": standings,
        "special_awards": awards,
    }

    # Research Diagnostics (R01-R10) — strictly separated from official_results!
    agg_g_r1 = aggregate_round_robin_56(_read_jsonl(g_r1_path))
    r2_path = zones["PRIVATE_EVAL"] / "gemini_round2_pairwise.jsonl"
    agg_g_r2 = aggregate_round_robin_56(_read_jsonl(r2_path)) if r2_path.is_file() and len(_read_jsonl(r2_path)) == 56 else None
    rg_vec = [r["rank_G"] for r in sorted(standings, key=lambda x: x["blind_r1_id"])]
    rc_vec = [r["rank_C"] for r in sorted(standings, key=lambda x: x["blind_r1_id"])]
    rh_vec = [r["rank_H"] for r in sorted(standings, key=lambda x: x["blind_r1_id"])]
    abs_r1_ranks = _compute_fractional_ranks({b: float(abs_r1.get(b, {}).get("total_100", 0)) for b in BLIND_R1_IDS})
    abs_vec = [abs_r1_ranks[b] for b in BLIND_R1_IDS]

    top3_g = {r["blind_r1_id"] for r in sorted(standings, key=lambda x: x["rank_G"])[:3]}
    top3_c = {r["blind_r1_id"] for r in sorted(standings, key=lambda x: x["rank_C"])[:3]}
    top3_h = {r["blind_r1_id"] for r in sorted(standings, key=lambda x: x["rank_H"])[:3]}

    research_doc = {
        "schema_version": "JC03_VIRTUAL_M1_RESEARCH_DIAGNOSTICS_V1",
        "R01_kendall_tau_b": {
            "G_vs_C": _kendall_tau_b(rg_vec, rc_vec),
            "G_vs_H": _kendall_tau_b(rg_vec, rh_vec),
            "C_vs_H": _kendall_tau_b(rc_vec, rh_vec),
        },
        "R02_top3_overlap": {
            "G_and_C": len(top3_g & top3_c) / 3.0,
            "G_and_H": len(top3_g & top3_h) / 3.0,
            "C_and_H": len(top3_c & top3_h) / 3.0,
        },
        "R03_abs100_vs_pairwise_tau": _kendall_tau_b(abs_vec, rg_vec),
        "R04_r1_vs_r2_stability_tau": _kendall_tau_b(rg_vec, [agg_g_r2["ranks"][b] for b in BLIND_R1_IDS]) if agg_g_r2 else None,
        "R05_leave_one_judge_block_out_top3": {
            "without_G": [r["blind_r1_id"] for r in sorted(standings, key=lambda x: x["rank_C"] + x["rank_H"])[:3]],
            "without_C": [r["blind_r1_id"] for r in sorted(standings, key=lambda x: x["rank_G"] + x["rank_H"])[:3]],
            "without_H": [r["blind_r1_id"] for r in sorted(standings, key=lambda x: x["rank_G"] + x["rank_C"])[:3]],
        },
        "R06_position_states_r1": agg_g_r1["position_states"],
        "R07_batch_order_records": len(_read_jsonl(zones["PRIVATE_EVAL"] / "shadow_batch_order.jsonl")),
        "R08_same_duo_context_records": len(_read_jsonl(zones["PRIVATE_EVAL"] / "shadow_same_duo_context.jsonl")),
        "R09_budget_total_used": len(_read_jsonl(zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl")),
    }

    # Write SEALED_RESULTS & PUBLIC_RELEASE
    off_sha = _write_json_lf(zones["SEALED_RESULTS"] / "official_results.json", official_doc)
    res_sha = _write_json_lf(zones["SEALED_RESULTS"] / "research_diagnostics.json", research_doc)

    # 14-section tournament report MD
    report_sections = [
        "# 仮想漫才グランプリ — Text Edition 公式大会レポート",
        "## 1. 大会概要", f"- 実験ID: `{EXPERIMENT_ID}` / 出場 8 コンビ × 2 本",
        "## 2. 審査体制", "- 人間審査員・Gemini・ChatGPT 3ブロック等重み順位統合",
        "## 3. 1本目 公式順位表",
        "\n".join(f"- {r['official_rank']}位: **{r['stage_name']}** (`{r['official_score_unrounded']:.2f}pt`, 戦略 `{r['strategy']}`, エンジン `{r['engine']}`)" for r in standings),
        "## 4. 決勝進出 3 組", ", ".join(r["stage_name"] for r in standings[:3]),
        "## 5. 最終決戦 投票結果", f"- 優勝: **{champ_info['stage_name']}**（決定方式: `{champ_info['decided_by']}`）",
        "## 6. 特別賞", "\n".join(f"- {k}: **{v}**" for k, v in awards.items()),
        "## 7. 審査員間一致度（Kendall's tau-b）", f"- G vs C: `{research_doc['R01_kendall_tau_b']['G_vs_C']:.3f}` / G vs H: `{research_doc['R01_kendall_tau_b']['G_vs_H']:.3f}` / C vs H: `{research_doc['R01_kendall_tau_b']['C_vs_H']:.3f}`",
        "## 8. TOP3 重複率", f"- {json.dumps(research_doc['R02_top3_overlap'], ensure_ascii=False)}",
        "## 9. 100点採点 vs ペア比較整合", f"- tau-b: `{research_doc['R03_abs100_vs_pairwise_tau']:.3f}`",
        "## 10. 1本目・2本目安定性", f"- tau-b: `{research_doc['R04_r1_vs_r2_stability_tau']}`",
        "## 11. 位置選好 6 状態分解", f"- {json.dumps(research_doc['R06_position_states_r1'], ensure_ascii=False)}",
        "## 12. 感度診断カバレッジ", f"- バッチ順序: {research_doc['R07_batch_order_records']}件 / 同一コンビ文脈: {research_doc['R08_same_duo_context_records']}件",
        "## 13. API 予算監査", f"- 総消費予約数: {research_doc['R09_budget_total_used']} / {DEFAULT_MAX_BUDGET_TOTAL}",
        "## 14. 封印・再現性", "- 全原本・ロック・診断結果は `SEALED_RESULTS/closure_manifest.json` に SHA-256 記録済み。",
    ]
    rep_sha = _write_text_lf(zones["PUBLIC_RELEASE"] / "tournament_report.md", "\n\n".join(report_sections) + "\n")

    gen_doc = json.loads((zones["PRIVATE_SOURCE"] / "generated_scripts.json").read_text(encoding="utf-8"))
    scripts_by_sid = {s["script_id"]: s for s in gen_doc["scripts"]}
    orig_lines = ["# 仮想漫才グランプリ 全16本 オリジナル台本集", ""]
    for r in standings:
        bid = r["blind_r1_id"]
        orig_lines.append(f"## {r['official_rank']}位: {r['stage_name']}（戦略: {r['strategy']} / エンジン: {r['engine']}）")
        for rlabel, kf in (("1本目", "r1_script_id"), ("2本目", "r2_script_id")):
            sc = scripts_by_sid[blind_map[bid][kf]]
            orig_lines.extend([f"### {rlabel}（題材: {sc['topic']}）", "", sc["neutral_text"], ""])
    orig_sha = _write_text_lf(zones["PUBLIC_RELEASE"] / "original_scripts.md", "\n".join(orig_lines))
    sb_sha = _write_text_lf(zones["PUBLIC_RELEASE"] / "audience_scoreboard.html", _render_audience_scoreboard_html(official_doc))

    manifest = {
        "schema_version": "JC03_VIRTUAL_M1_CLOSURE_MANIFEST_V1",
        "experiment_id": EXPERIMENT_ID,
        "artifact_sha256": {
            "SEALED_RESULTS/official_results.json": off_sha,
            "SEALED_RESULTS/research_diagnostics.json": res_sha,
            "PUBLIC_RELEASE/tournament_report.md": rep_sha,
            "PUBLIC_RELEASE/original_scripts.md": orig_sha,
            "PUBLIC_RELEASE/audience_scoreboard.html": sb_sha,
            "HUMAN_BLIND/human_r1_ballot_lock.json": _sha256_file(h_r1_path),
            "HUMAN_BLIND/human_final_ballot_lock.json": _sha256_file(h_fin_path),
            "PRIVATE_KEY/design_lock.json": _sha256_file(zones["PRIVATE_KEY"] / "design_lock.json"),
        },
    }
    man_sha = _write_json_lf(zones["SEALED_RESULTS"] / "closure_manifest.json", manifest)
    return {
        "mode": "finalize",
        "status": "PASS",
        "closure_manifest_sha256": man_sha,
        "artifacts_sealed": len(manifest["artifact_sha256"]),
        "budget_used_total": research_doc["R09_budget_total_used"],
    }


# ---------------------------------------------------------------------------
# CLI Entrypoint (Zero-Leak Stdout)
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="JC03 Virtual Manzai Grand Prix - Text Edition")
    p.add_argument(
        "--mode",
        required=True,
        choices=(
            "qualify", "generate", "lock-human-r1", "eval-round1",
            "select-finalists", "lock-human-final", "eval-final",
            "eval-research", "finalize",
        ),
    )
    p.add_argument("--out-root", required=True, type=pathlib.Path)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p.add_argument("--plan", choices=("recommended", "standard", "minimum"), default="recommended")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--max-budget-total", type=int, default=DEFAULT_MAX_BUDGET_TOTAL)
    p.add_argument("--max-tech-retries", type=int, default=DEFAULT_MAX_TECH_RETRIES)
    p.add_argument("--max-output-tokens", type=int, default=None)
    p.add_argument("--forbidden-scripts-dir", type=pathlib.Path, default=None)
    p.add_argument("--chatgpt-r1-a-json", type=pathlib.Path, default=None)
    p.add_argument("--chatgpt-r1-b-json", type=pathlib.Path, default=None)
    p.add_argument("--chatgpt-final-a-json", type=pathlib.Path, default=None)
    p.add_argument("--chatgpt-final-b-json", type=pathlib.Path, default=None)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.mode == "qualify":
        res = run_mode_qualify(
            args.out_root, model=args.model, dry_run=args.dry_run,
            max_tech_retries=args.max_tech_retries, max_budget_total=args.max_budget_total,
            max_output_tokens=args.max_output_tokens or DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
        )
    elif args.mode == "generate":
        res = run_mode_generate(
            args.out_root, model=args.model, seed=args.seed, dry_run=args.dry_run,
            max_tech_retries=args.max_tech_retries, max_budget_total=args.max_budget_total,
            max_output_tokens=args.max_output_tokens or DEFAULT_GEN_MAX_OUTPUT_TOKENS,
            forbidden_scripts_dir=args.forbidden_scripts_dir,
        )
    elif args.mode == "lock-human-r1":
        res = run_mode_lock_human_r1(args.out_root)
    elif args.mode == "eval-round1":
        res = run_mode_eval_round1(
            args.out_root, model=args.model, seed=args.seed, dry_run=args.dry_run,
            max_tech_retries=args.max_tech_retries, max_budget_total=args.max_budget_total,
            max_output_tokens=args.max_output_tokens or DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
        )
    elif args.mode == "select-finalists":
        if args.chatgpt_r1_a_json is None or args.chatgpt_r1_b_json is None:
            raise VirtualM1GuardError("MISSING_CHATGPT_R1_ARGS")
        res = run_mode_select_finalists(args.out_root, args.chatgpt_r1_a_json, args.chatgpt_r1_b_json, seed=args.seed)
    elif args.mode == "lock-human-final":
        res = run_mode_lock_human_final(args.out_root)
    elif args.mode == "eval-final":
        res = run_mode_eval_final(
            args.out_root, model=args.model, dry_run=args.dry_run,
            max_tech_retries=args.max_tech_retries, max_budget_total=args.max_budget_total,
            max_output_tokens=args.max_output_tokens or DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
        )
    elif args.mode == "eval-research":
        res = run_mode_eval_research(
            args.out_root, plan=args.plan, model=args.model, seed=args.seed, dry_run=args.dry_run,
            max_tech_retries=args.max_tech_retries, max_budget_total=args.max_budget_total,
            max_output_tokens=args.max_output_tokens or DEFAULT_EVAL_MAX_OUTPUT_TOKENS,
        )
    else:
        if args.chatgpt_final_a_json is None or args.chatgpt_final_b_json is None:
            raise VirtualM1GuardError("MISSING_CHATGPT_FINAL_ARGS")
        res = run_mode_finalize(args.out_root, args.chatgpt_final_a_json, args.chatgpt_final_b_json)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
