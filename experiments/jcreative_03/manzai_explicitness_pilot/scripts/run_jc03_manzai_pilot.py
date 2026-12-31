#!/usr/bin/env python3
"""JCREATIVE_03 Manzai Explicitness Pilot Runner (Stages 1..4 + dry-run).

Implements 3-zone physical isolation (PRIVATE_SOURCE / PRIVATE_KEY / PUBLIC_BLIND),
OS-locked JSONL budget checkpointing with technical retry cap (<= 10),
local Stage A constraint validation, ChatGPT blind evaluation pack export,
and multi-model (Gemini 2-tier + ChatGPT) statistical analysis.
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
import sys
import tempfile
import uuid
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

import validate_manzai_pilot as validator  # noqa: E402

EXPERIMENT_ID = "JCREATIVE_03_MANZAI_EXPLICITNESS_PILOT_V1"
ENGINES = ("E1", "E2", "E3", "E4")
EXPECTED_PRIMARY_COUNT = 16
STAGE_BUDGET_CAPS = {
    "skeleton": 16,
    "edit": 32,
    "eval": 64,
}
BASE_TOTAL_BUDGET = sum(STAGE_BUDGET_CAPS.values())  # 112
HARD_MAX_TECH_RETRIES = 10
DEFAULT_MAX_OUTPUT_TOKENS = 16384

VALID_PREFERENCES = ("A", "B", "TIE", "UNABLE_TO_JUDGE")
SECONDARY_AXES = ("comprehension_1to7", "naturalness_1to7", "peak_strength_1to7")

DEFAULT_MODELS = {
    "skeleton": "gemini-4-helium",
    "edit": "gemini-4-helium",
    "eval_flash": "gemini-2.5-flash",
    "eval_helium": "gemini-4-helium",
}


class ManzaiPilotGuardError(RuntimeError):
    """Raised on budget cap, lock contention, schema violation, or blind-isolation leak."""


class ManzaiPilotTransientApiError(RuntimeError):
    """Raised on empty response / JSON parse failure with finish_reason & usage diagnostics."""

    def __init__(
        self,
        message: str,
        finish_reason: str = "UNKNOWN",
        usage_metadata: dict[str, int] | None = None,
    ) -> None:
        super().__init__(message)
        self.finish_reason = finish_reason
        self.usage_metadata = usage_metadata or {}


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
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def _lock_fd_nonblocking(fd: int, path: pathlib.Path) -> None:
    if fcntl is not None:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                raise ManzaiPilotGuardError(f"BUDGET_LOCK_BUSY:{path}") from exc
            raise ManzaiPilotGuardError(f"BUDGET_LOCK_ERROR:{exc}") from exc
    if msvcrt is not None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, getattr(errno, "EDEADLK", -1)):
                raise ManzaiPilotGuardError(f"BUDGET_LOCK_BUSY:{path}") from exc
            raise ManzaiPilotGuardError(f"BUDGET_LOCK_ERROR:{exc}") from exc
    raise ManzaiPilotGuardError("BUDGET_LOCK_UNSUPPORTED")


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
    stage: str,
    slot_id: str,
    model_requested: str,
    is_tech_retry: bool = False,
    max_tech_retries: int = HARD_MAX_TECH_RETRIES,
) -> dict[str, Any]:
    """Atomically reserve one API slot under an OS file lock with stage and retry caps."""
    if max_tech_retries < 0 or max_tech_retries > HARD_MAX_TECH_RETRIES:
        raise ManzaiPilotGuardError(
            f"INVALID_MAX_TECH_RETRIES:{max_tech_retries}>hard_cap_{HARD_MAX_TECH_RETRIES}"
        )
    if stage not in STAGE_BUDGET_CAPS:
        raise ManzaiPilotGuardError(f"INVALID_STAGE:{stage!r}")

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

        total_cap = BASE_TOTAL_BUDGET + max_tech_retries
        if len(rows) >= total_cap:
            raise ManzaiPilotGuardError(f"TOTAL_BUDGET_CAP_EXCEEDED:{len(rows)}>={total_cap}")

        stage_base_count = sum(
            1 for r in rows if r.get("stage") == stage and not r.get("is_tech_retry", False)
        )
        retry_count = sum(1 for r in rows if r.get("is_tech_retry", False))
        if is_tech_retry:
            if retry_count >= max_tech_retries:
                raise ManzaiPilotGuardError(
                    f"TECH_RETRY_CAP_EXCEEDED:{retry_count}>={max_tech_retries}"
                )
        else:
            if stage_base_count >= STAGE_BUDGET_CAPS[stage]:
                raise ManzaiPilotGuardError(
                    f"STAGE_BUDGET_CAP_EXCEEDED:{stage}:{stage_base_count}>={STAGE_BUDGET_CAPS[stage]}"
                )
            if any(r.get("slot_id") == slot_id and not r.get("is_tech_retry", False) for r in rows):
                raise ManzaiPilotGuardError(f"DUPLICATE_BASE_SLOT_RESERVATION:{slot_id}")

        rec = {
            "experiment_id": EXPERIMENT_ID,
            "reservation_seq": len(rows) + 1,
            "stage": stage,
            "slot_id": slot_id,
            "model_requested": model_requested,
            "is_tech_retry": bool(is_tech_retry),
        }
        line = (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8")
        os.lseek(fd, 0, os.SEEK_END)
        written = 0
        while written < len(line):
            n = os.write(fd, line[written:])
            if n <= 0:
                raise ManzaiPilotGuardError(f"BUDGET_WRITE_FAILED:{budget_path}")
            written += n
        os.fsync(fd)
        return rec
    finally:
        _unlock_fd(fd)
        os.close(fd)


def prepare_three_zones(out_root: pathlib.Path) -> dict[str, pathlib.Path]:
    """Create and return the 3 physically isolated output zones."""
    zones = {
        "PRIVATE_SOURCE": out_root / "PRIVATE_SOURCE",
        "PRIVATE_KEY": out_root / "PRIVATE_KEY",
        "PUBLIC_BLIND": out_root / "PUBLIC_BLIND",
    }
    for p in zones.values():
        p.mkdir(parents=True, exist_ok=True)
    return zones


def make_synthetic_primary_blueprints() -> list[dict[str, Any]]:
    """Build 16 deterministic synthetic primary blueprints (E1..E4 x 4) for dry-run / tests."""
    themes = [
        ("深夜のコンビニレジ", "ポイントカードの提示"),
        ("町内会の防災訓練", "バケツリレーの順番"),
        ("初めての陶芸体験", "ろくろの回転速度"),
        ("駅前の喫茶店", "モーニングのトースト"),
        ("図書館の返却カウンター", "延滞の通知はがき"),
        ("銭湯の番台前", "ロッカーの鍵番号"),
        ("商店街の福引き会場", "ガラガラの玉の色"),
        ("引っ越し当日の玄関", "段ボールの行き先表示"),
        ("映画館の売店", "ポップコーンのサイズ"),
        ("美容院のカウンセリング", "前髪の長さ指定"),
        ("水族館のペンギン舎", "エサやりの解説放送"),
        ("高速道路のサービスエリア", "ご当地ソフトクリーム"),
        ("病院の待合室", "診察券の受付番号"),
        ("花見の場所取り", "ブルーシートの広さ"),
        ("スマホ機種変更の店頭", "データ移行の待ち時間"),
        ("家電量販店の炊飯器売り場", "保温機能の説明"),
    ]
    out: list[dict[str, Any]] = []
    idx = 0
    for eng in ENGINES:
        for sub in range(1, 5):
            setting, motif = themes[idx]
            out.append(
                {
                    "prototype_id": f"JC03_{eng}_{sub:02d}",
                    "engine": eng,
                    "tier": "primary",
                    "title": f"{setting}でのやりとり",
                    "setting": setting,
                    "motif": motif,
                    "premise": f"{setting}で{motif}をめぐって話が食い違う。",
                }
            )
            idx += 1
    return out


def _normalize_engine_code(raw_engine: Any) -> str:
    """Normalize 'E1'..'E4' or 'E1_conflict'..'E4_system_embodiment' to 'E1'..'E4'."""
    if not isinstance(raw_engine, str) or not raw_engine.strip():
        return ""
    tok = raw_engine.strip().upper()
    prefix = tok.split("_", 1)[0]
    return prefix if prefix in ENGINES else ""


def load_primary_blueprints(blueprints_path: pathlib.Path | None) -> list[dict[str, Any]]:
    """Load tier == 'primary' 16 blueprints (E1..E4 x 4) from JSON (supports 'blueprints' or 'items')."""
    if blueprints_path is None:
        return make_synthetic_primary_blueprints()
    raw = json.loads(blueprints_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        if isinstance(raw.get("blueprints"), list):
            items = raw["blueprints"]
        elif isinstance(raw.get("items"), list):
            items = raw["items"]
        else:
            raise ManzaiPilotGuardError(
                "BLUEPRINTS_INVALID_FORMAT: expected list or dict with 'blueprints' or 'items'"
            )
    elif isinstance(raw, list):
        items = raw
    else:
        raise ManzaiPilotGuardError(
            "BLUEPRINTS_INVALID_FORMAT: expected list or dict with 'blueprints' or 'items'"
        )

    primaries: list[dict[str, Any]] = []
    for idx, b in enumerate(items):
        if not isinstance(b, dict) or b.get("tier") != "primary":
            continue
        norm = dict(b)
        raw_eng = b.get("engine") if b.get("engine") is not None else b.get("primary_engine")
        eng = _normalize_engine_code(raw_eng)
        if not eng:
            raise ManzaiPilotGuardError(f"INVALID_ENGINE_CODE:{raw_eng!r}")
        norm["engine"] = eng
        if not norm.get("prototype_id"):
            norm["prototype_id"] = str(b.get("item_id") or b.get("id") or f"JC03_{eng}_{idx + 1:02d}")
        primaries.append(norm)

    if len(primaries) != EXPECTED_PRIMARY_COUNT:
        raise ManzaiPilotGuardError(
            f"PRIMARY_BLUEPRINT_COUNT_MISMATCH: expected {EXPECTED_PRIMARY_COUNT}, got {len(primaries)}"
        )
    by_eng = collections.Counter(b.get("engine") for b in primaries)
    for eng in ENGINES:
        if by_eng.get(eng, 0) != 4:
            raise ManzaiPilotGuardError(f"ENGINE_BALANCE_MISMATCH: {dict(by_eng)}")
    return primaries


def format_script_text(utterances: list[dict[str, Any]]) -> str:
    return "\n".join(f"{u['speaker']}: {u['text']}" for u in utterances)


def _mock_skeleton_call(bp: dict[str, Any], model: str) -> dict[str, Any]:
    setting = bp.get("setting", "近所の店")
    motif = bp.get("motif", "注文の手順")
    utterances = [
        {"speaker": "A", "text": f"この前、{setting}に行ってんけど聞いてほしい話があるねん。"},
        {"speaker": "B", "text": f"おお、{setting}か。何があったん？"},
        {"speaker": "A", "text": f"{motif}の番になった瞬間に妙な空気が流れたんよ。"},
        {"speaker": "B", "text": "何か手順でも間違えたんか？普通にこなせば済むやろ。"},
        {"speaker": "A", "text": "前日の夜から段取りを頭の中で何度も練習して臨んだねん。"},
        {"speaker": "B", "text": f"{motif}に前日から予行演習する人あんまりおらんて。"},
        {"speaker": "A", "text": "そしたら順番が来た瞬間、財布やなく家の鍵を出してもうてん。"},
        {"speaker": "B", "text": "なんで家の鍵を出すねん。普通に使うもんを持っとけや。"},
        {"speaker": "A", "text": "気づいたのに引っ込めるのが恥ずかしくて押し通そうとしたんよ。"},
        {"speaker": "B", "text": "素直に引っ込めろや。鍵を出し続けて解決する場面はないで。"},
        {"speaker": "A", "text": "そしたら店員さんも律儀で、鍵を見て丁寧にお辞儀してくれはった。"},
        {"speaker": "B", "text": "優しすぎて余計に気まずいやろ。なんで無言で礼儀正しくなるねん。"},
        {"speaker": "A", "text": "俺も背筋を伸ばして、これで一式そろいましたよねって真顔で言うた。"},
        {"speaker": "B", "text": "（編集スロット1）"},
        {"speaker": "A", "text": "それで後ろのお客さんまでポケットから鍵を出し始めてん。"},
        {"speaker": "B", "text": "（編集スロット2）"},
        {"speaker": "A", "text": "結局そのまま列全体が鍵を見せ合う集会みたいになって、俺だけ帰ったわ。"},
        {"speaker": "B", "text": "（編集スロット3）"},
        {"speaker": "A", "text": "次からはちゃんと確認してから並ぶようにするわ。"},
        {"speaker": "B", "text": "そらそうせな、また合鍵交換会になってまうで。もうええわ。"},
    ]
    return {
        "model_requested": model,
        "model_version": f"{model}-mock-jc03",
        "parsed": {
            "utterances": utterances,
            "edit_slot_indices": [13, 15, 17],
        },
    }


def _mock_edit_call(
    bp: dict[str, Any],
    skeleton_utterances: list[dict[str, Any]],
    edit_slot_indices: list[int],
    condition: str,
    model: str,
) -> dict[str, Any]:
    if condition == "M0_EXPLICIT":
        replacements = {
            str(edit_slot_indices[0]): "いや、鍵しか出してへんのに一式そろうわけないやろ。必要なもんが何一つ出てへんねん。",
            str(edit_slot_indices[1]): "後ろの人も真似して鍵を出したらあかんやろ。間違った流れが列全体に広がってどうすんねん。",
            str(edit_slot_indices[2]): "勝手に不思議な集会にして静かに帰るなや。最後まで自分が始めた勘違いの責任を取らなあかんやろ。",
        }
    else:
        replacements = {
            str(edit_slot_indices[0]): "何がそろうねん！お前の手元にあるん、ただの玄関の金属の塊だけやないか、しっかりせえ。",
            str(edit_slot_indices[1]): "なんで後ろまで感染してんねん！そんな新しい作法、今日この店で急に始まったわけちゃうぞ。",
            str(edit_slot_indices[2]): "静かに帰るな！お前が先頭で始めた謎の儀式を放置したまま店を出る度胸がすごすぎるわ。",
        }
    return {
        "model_requested": model,
        "model_version": f"{model}-mock-jc03",
        "parsed": {"slot_replacements": replacements},
    }


def _mock_eval_call(
    pair_id: str,
    order: str,
    script_a: str,
    script_b: str,
    model: str,
    seed: int,
) -> dict[str, Any]:
    # Deterministic content-based mock preference (depends only on script text, NOT condition label)
    score_a = 5 if "感染" in script_a or "儀式" in script_a else 4
    score_b = 5 if "感染" in script_b or "儀式" in script_b else 4
    digest = int(hashlib.sha256(f"{seed}:{pair_id}:{model}".encode("utf-8")).hexdigest()[:8], 16)
    if digest % 11 == 0:
        pref = "TIE"
    elif score_a > score_b:
        pref = "A"
    elif score_b > score_a:
        pref = "B"
    else:
        pref = "TIE"

    comp_a = 6 if score_a == 4 else 5
    comp_b = 6 if score_b == 4 else 5
    nat_a = 6 if score_a == 5 else 5
    nat_b = 6 if score_b == 5 else 5
    peak_a = 6 if score_a == 5 else 4
    peak_b = 6 if score_b == 5 else 4
    all_scores = (comp_a, comp_b, nat_a, nat_b, peak_a, peak_b)

    return {
        "model_requested": model,
        "model_version": f"{model}-mock-jc03",
        "parsed": {
            "pair_id": pair_id,
            "preference": pref,
            "scores_A": {
                "comprehension_1to7": comp_a,
                "naturalness_1to7": nat_a,
                "peak_strength_1to7": peak_a,
            },
            "scores_B": {
                "comprehension_1to7": comp_b,
                "naturalness_1to7": nat_b,
                "peak_strength_1to7": peak_b,
            },
            "low_score_flag_le2": any(s <= 2 for s in all_scores),
            "high_score_flag_ge6": any(s >= 6 for s in all_scores),
            "axis_reasons": {
                "comprehension": "やりとりの前提と流れが明確に追える。",
                "naturalness": "テンポと会話の掛け合いが自然。",
                "peak_strength": "終盤の言い回しの切れ味に差がある。",
            },
        },
    }


def _strip_json_fences(raw_text: str) -> str:
    """Strip optional leading/trailing markdown ```json ... ``` code fences."""
    txt = raw_text.strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    return txt


def _extract_usage_metadata(resp: Any) -> dict[str, int]:
    usage = getattr(resp, "usage_metadata", None)
    if isinstance(usage, dict):
        return {
            "prompt_token_count": int(usage.get("prompt_token_count") or 0),
            "candidates_token_count": int(usage.get("candidates_token_count") or 0),
            "thoughts_token_count": int(usage.get("thoughts_token_count") or 0),
        }
    return {
        "prompt_token_count": int(getattr(usage, "prompt_token_count", 0) or 0),
        "candidates_token_count": int(getattr(usage, "candidates_token_count", 0) or 0),
        "thoughts_token_count": int(getattr(usage, "thoughts_token_count", 0) or 0),
    }


def _extract_finish_reason(resp: Any) -> str:
    cands = getattr(resp, "candidates", None) or []
    if cands:
        fr = getattr(cands[0], "finish_reason", None)
        if fr is not None:
            return str(fr)
    fr_top = getattr(resp, "finish_reason", None)
    return str(fr_top) if fr_top is not None else "UNKNOWN"


def _parse_gemini_response_object(resp: Any, model: str) -> dict[str, Any]:
    """Parse a Gemini response object with fence stripping and explicit finish_reason/usage diagnostics."""
    raw_text = str(getattr(resp, "text", None) or "")
    finish_reason = _extract_finish_reason(resp)
    usage_meta = _extract_usage_metadata(resp)
    cleaned = _strip_json_fences(raw_text)
    if not cleaned:
        raise ManzaiPilotTransientApiError(
            f"GEMINI_EMPTY_RESPONSE: model={model}, finish_reason={finish_reason}, "
            f"usage_metadata={json.dumps(usage_meta, ensure_ascii=False)}",
            finish_reason=finish_reason,
            usage_metadata=usage_meta,
        )
    try:
        parsed = json.loads(cleaned)
    except Exception as exc:
        raise ManzaiPilotTransientApiError(
            f"GEMINI_JSON_PARSE_ERROR: model={model}, finish_reason={finish_reason}, "
            f"usage_metadata={json.dumps(usage_meta, ensure_ascii=False)}, error={exc}",
            finish_reason=finish_reason,
            usage_metadata=usage_meta,
        ) from exc
    return {
        "model_requested": model,
        "model_version": str(getattr(resp, "model_version", model)),
        "finish_reason": finish_reason,
        "usage_metadata": usage_meta,
        "parsed": parsed,
    }


def _live_gemini_json_call(
    model: str,
    prompt_text: str,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ManzaiPilotGuardError("PRECHECK_FAILED: GEMINI_API_KEY is missing")
    from google import genai  # type: ignore
    from google.genai import types  # type: ignore

    retry_opts = types.HttpRetryOptions(attempts=1)
    http_opts = types.HttpOptions(retry_options=retry_opts)
    client = genai.Client(api_key=api_key, http_options=http_opts)
    cfg = types.GenerateContentConfig(
        temperature=0.3,
        max_output_tokens=max_output_tokens,
        response_mime_type="application/json",
    )
    resp = client.models.generate_content(model=model, contents=prompt_text, config=cfg)
    return _parse_gemini_response_object(resp, model)


def _execute_with_tech_retry(
    budget_path: pathlib.Path,
    stage: str,
    slot_id: str,
    model: str,
    call_fn: Any,
    max_tech_retries: int,
) -> dict[str, Any]:
    """Reserve base slot and catch ManzaiPilotTransientApiError with bounded tech retries."""
    reserve_budget_slot(budget_path, stage, slot_id, model, False, max_tech_retries)
    attempt = 0
    while True:
        try:
            return call_fn()
        except ManzaiPilotTransientApiError:
            attempt += 1
            if attempt > max_tech_retries:
                raise
            reserve_budget_slot(
                budget_path,
                stage,
                f"{slot_id}::retry{attempt}",
                model,
                is_tech_retry=True,
                max_tech_retries=max_tech_retries,
            )


def _build_skeleton_prompt(bp: dict[str, Any]) -> str:
    return (
        "以下の設計票に基づき、20〜24発話（A/B交互、合計550〜720文字目安）の漫才共通骨格をJSONで出力してください。\n"
        "禁止語（ボケ/ツッコミ/伏線/回収/説明抑制/M0/M1）は台詞に含めないでください。\n"
        "後段で局所編集する2〜3箇所のインデックス（edit_slot_indices）を指定してください。\n"
        f"設計票: {json.dumps(bp, ensure_ascii=False)}\n"
        '出力JSON形式: {"utterances":[{"speaker":"A","text":"..."},...],"edit_slot_indices":[13,15,17]}'
    )


def _build_edit_prompt(
    bp: dict[str, Any],
    skeleton_utterances: list[dict[str, Any]],
    edit_slot_indices: list[int],
    condition: str,
) -> str:
    style_desc = (
        "自然な説明を添えて分かりやすく返すスタイル"
        if condition == "M0_EXPLICIT"
        else "説明を抑え、短い切れ味と余白で返すスタイル"
    )
    slot_guidance = bp.get("explicit_vs_implicit_slots")
    guidance_line = (
        f"スロット設計メモ: {json.dumps(slot_guidance, ensure_ascii=False)}\n"
        if slot_guidance is not None
        else ""
    )
    return (
        f"以下の共通骨格の指定インデックス {edit_slot_indices} のみを「{style_desc}」で書き換えてください。\n"
        "指定インデックス以外の発話は一切変更しないでください。全体文字数差を5%以内に収めてください。\n"
        "禁止語（ボケ/ツッコミ/伏線/回収/説明抑制/M0/M1）は台詞に含めないでください。\n"
        f"{guidance_line}"
        f"共通骨格: {json.dumps(skeleton_utterances, ensure_ascii=False)}\n"
        '出力JSON形式: {"slot_replacements":{"13":"...","15":"...","17":"..."}}'
    )


def _build_eval_prompt(pair_id: str, script_a: str, script_b: str) -> str:
    return (
        "以下は2本の漫才台本（作品A・作品B）です。先入観を持たず独立に比較評価し、JSONのみを返してください。\n"
        "preference は A / B / TIE / UNABLE_TO_JUDGE のいずれか1つを選んでください。\n"
        f"pair_id: {pair_id}\n\n"
        f"【作品A】\n{script_a}\n\n"
        f"【作品B】\n{script_b}\n\n"
        '出力JSON形式: {"pair_id":"...","preference":"A|B|TIE|UNABLE_TO_JUDGE",'
        '"scores_A":{"comprehension_1to7":1,"naturalness_1to7":1,"peak_strength_1to7":1},'
        '"scores_B":{"comprehension_1to7":1,"naturalness_1to7":1,"peak_strength_1to7":1},'
        '"low_score_flag_le2":false,"high_score_flag_ge6":false,'
        '"axis_reasons":{"comprehension":"...","naturalness":"...","peak_strength":"..."}}'
    )


def render_chatgpt_blind_markdown(pack_doc: dict[str, Any]) -> str:
    """Render a zero-leak standalone Markdown blind evaluation prompt for ChatGPT."""
    lines = [
        "# ブラインド比較評価パック（16ペア・単一JSON出力）",
        "",
        "## 評価手順",
        "- 以下に匿名化された 16 ペアの掛け合い台本（作品A・作品B）を提示します。",
        "- 各ペアについて独立に比較し、以下の項目を **単一の JSON コードブロックのみ** で出力してください。",
        "- `preference`: `\"A\"` / `\"B\"` / `\"TIE\"` / `\"UNABLE_TO_JUDGE\"` のいずれか",
        "- `scores_A`, `scores_B`: 各 1〜7 整数（`comprehension_1to7`, `naturalness_1to7`, `peak_strength_1to7`）",
        "- `low_score_flag_le2`: いずれかの軸が 2 以下なら `true`、`high_score_flag_ge6`: いずれかの軸が 6 以上なら `true`",
        "- `axis_reasons`: `comprehension`, `naturalness`, `peak_strength` の簡潔な根拠",
        "",
        "### 出力 JSON スキーマ",
        "```json",
        "{",
        '  "evaluations": [',
        "    {",
        '      "pair_id": "PAIR_01_XXXXXXXX",',
        '      "preference": "A",',
        '      "scores_A": {"comprehension_1to7": 5, "naturalness_1to7": 5, "peak_strength_1to7": 5},',
        '      "scores_B": {"comprehension_1to7": 5, "naturalness_1to7": 5, "peak_strength_1to7": 5},',
        '      "low_score_flag_le2": false,',
        '      "high_score_flag_ge6": false,',
        '      "axis_reasons": {"comprehension": "...", "naturalness": "...", "peak_strength": "..."}',
        "    }",
        "  ]",
        "}",
        "```",
        "",
        "---",
        "",
    ]
    for pair in pack_doc["pairs"]:
        lines.append(f"## {pair['pair_id']}")
        lines.append("")
        lines.append("### 作品A")
        lines.append("```text")
        lines.append(pair["script_A"])
        lines.append("```")
        lines.append("")
        lines.append("### 作品B")
        lines.append("```text")
        lines.append(pair["script_B"])
        lines.append("```")
        lines.append("")
    return "\n".join(lines) + "\n"


def _apply_slot_replacements(
    skeleton_utterances: list[dict[str, Any]],
    edit_slot_indices: list[int],
    slot_replacements: dict[str, str],
) -> list[dict[str, Any]]:
    edited = [dict(u) for u in skeleton_utterances]
    for idx in edit_slot_indices:
        key = str(idx)
        if key not in slot_replacements:
            raise ManzaiPilotGuardError(f"MISSING_SLOT_REPLACEMENT:{idx}")
        edited[idx]["text"] = str(slot_replacements[key])
    return edited


def run_stage_skeleton(
    blueprints: list[dict[str, Any]],
    zones: dict[str, pathlib.Path],
    model: str,
    is_dry_run: bool,
    max_tech_retries: int,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
) -> list[dict[str, Any]]:
    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    gen_log_path = zones["PRIVATE_KEY"] / "generation_log_private.jsonl"
    _write_json_lf(zones["PRIVATE_SOURCE"] / "blueprints_primary_16.json", {"blueprints": blueprints})

    skeletons: list[dict[str, Any]] = []
    for bp in blueprints:
        pid = bp["prototype_id"]
        slot_id = f"skeleton::{pid}"
        resp = _execute_with_tech_retry(
            budget_path=budget_path,
            stage="skeleton",
            slot_id=slot_id,
            model=model,
            call_fn=(
                (lambda b=bp: _mock_skeleton_call(b, model))
                if is_dry_run
                else (lambda b=bp: _live_gemini_json_call(model, _build_skeleton_prompt(b), max_output_tokens))
            ),
            max_tech_retries=max_tech_retries,
        )

        parsed = resp["parsed"]
        entry = {
            "prototype_id": pid,
            "engine": bp["engine"],
            "utterances": parsed["utterances"],
            "edit_slot_indices": parsed["edit_slot_indices"],
            "model_requested": resp["model_requested"],
            "model_version": resp["model_version"],
            "finish_reason": resp.get("finish_reason", "STOP"),
            "usage_metadata": resp.get("usage_metadata", {}),
        }
        skeletons.append(entry)
        _append_jsonl_lf(
            gen_log_path,
            {
                "stage": "skeleton",
                "slot_id": slot_id,
                "prototype_id": pid,
                "model_requested": resp["model_requested"],
                "model_version": resp["model_version"],
                "finish_reason": resp.get("finish_reason", "STOP"),
                "usage_metadata": resp.get("usage_metadata", {}),
            },
        )

    _write_json_lf(zones["PRIVATE_SOURCE"] / "skeletons.json", {"skeletons": skeletons})
    return skeletons


def run_stage_edit(
    blueprints: list[dict[str, Any]],
    skeletons: list[dict[str, Any]],
    zones: dict[str, pathlib.Path],
    model: str,
    is_dry_run: bool,
    max_tech_retries: int,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
) -> list[dict[str, Any]]:
    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    gen_log_path = zones["PRIVATE_KEY"] / "generation_log_private.jsonl"
    bp_map = {b["prototype_id"]: b for b in blueprints}

    edited_pairs: list[dict[str, Any]] = []
    for skel in skeletons:
        pid = skel["prototype_id"]
        bp = bp_map[pid]
        skel_utts = skel["utterances"]
        edit_idx = skel["edit_slot_indices"]

        cond_utts: dict[str, list[dict[str, Any]]] = {}
        cond_models: dict[str, dict[str, str]] = {}
        for cond in ("M0_EXPLICIT", "M1_IMPLICIT"):
            slot_id = f"edit::{pid}::{cond}"
            resp = _execute_with_tech_retry(
                budget_path=budget_path,
                stage="edit",
                slot_id=slot_id,
                model=model,
                call_fn=(
                    (lambda b=bp, su=skel_utts, ei=edit_idx, c=cond: _mock_edit_call(b, su, ei, c, model))
                    if is_dry_run
                    else (
                        lambda b=bp, su=skel_utts, ei=edit_idx, c=cond: _live_gemini_json_call(
                            model, _build_edit_prompt(b, su, ei, c), max_output_tokens
                        )
                    )
                ),
                max_tech_retries=max_tech_retries,
            )

            cond_utts[cond] = _apply_slot_replacements(
                skel_utts, edit_idx, resp["parsed"]["slot_replacements"]
            )
            cond_models[cond] = {
                "model_requested": resp["model_requested"],
                "model_version": resp["model_version"],
            }
            _append_jsonl_lf(
                gen_log_path,
                {
                    "stage": "edit",
                    "slot_id": slot_id,
                    "prototype_id": pid,
                    "condition": cond,
                    "model_requested": resp["model_requested"],
                    "model_version": resp["model_version"],
                    "finish_reason": resp.get("finish_reason", "STOP"),
                    "usage_metadata": resp.get("usage_metadata", {}),
                },
            )

        vrep = validator.validate_pair_constraints(
            skel_utts, cond_utts["M0_EXPLICIT"], cond_utts["M1_IMPLICIT"], edit_idx
        )
        edited_pairs.append(
            {
                "prototype_id": pid,
                "engine": skel["engine"],
                "edit_slot_indices": edit_idx,
                "M0_EXPLICIT": cond_utts["M0_EXPLICIT"],
                "M1_IMPLICIT": cond_utts["M1_IMPLICIT"],
                "models": cond_models,
                "validation": vrep,
            }
        )

    _write_json_lf(zones["PRIVATE_SOURCE"] / "edited_pairs.json", {"pairs": edited_pairs})
    return edited_pairs


def build_and_verify_blind_pack(
    edited_pairs: list[dict[str, Any]],
    zones: dict[str, pathlib.Path],
    seed: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build randomized PUBLIC_BLIND pack + ChatGPT markdown and PRIVATE_KEY assignment key."""
    rng = random.Random(seed)
    order_indices = list(range(len(edited_pairs)))
    rng.shuffle(order_indices)

    public_pairs: list[dict[str, Any]] = []
    assignment_key: dict[str, dict[str, Any]] = {}
    extra_forbidden = [str(seed)]

    for rank, idx in enumerate(order_indices, start=1):
        ep = edited_pairs[idx]
        pid = ep["prototype_id"]
        extra_forbidden.append(pid)
        token = hashlib.sha256(f"{seed}:{pid}:{rank}".encode("utf-8")).hexdigest()[:8].upper()
        pair_id = f"PAIR_{rank:02d}_{token}"
        m0_first = rng.choice([True, False])
        a_cond = "M0_EXPLICIT" if m0_first else "M1_IMPLICIT"
        b_cond = "M1_IMPLICIT" if m0_first else "M0_EXPLICIT"

        public_pairs.append(
            {
                "pair_id": pair_id,
                "script_A": format_script_text(ep[a_cond]),
                "script_B": format_script_text(ep[b_cond]),
            }
        )
        assignment_key[pair_id] = {
            "prototype_id": pid,
            "engine": ep["engine"],
            "A_condition": a_cond,
            "B_condition": b_cond,
            "validation_status": ep["validation"]["status"],
        }

    pack_doc = {
        "schema_version": "JCREATIVE_03_PUBLIC_BLIND_PACK_V1",
        "pack_id": f"PACK_{hashlib.sha256(f'{seed}:pack'.encode('utf-8')).hexdigest()[:12].upper()}",
        "pair_count": len(public_pairs),
        "pairs": public_pairs,
    }
    md_text = render_chatgpt_blind_markdown(pack_doc)

    # Strict allowlist & leak verification BEFORE writing PUBLIC_BLIND
    vblind = validator.validate_public_blind_pack(
        pack_doc, markdown_text=md_text, extra_forbidden_tokens=extra_forbidden
    )
    if not vblind["passed"]:
        raise ManzaiPilotGuardError("PUBLIC_BLIND_LEAK_DETECTED: " + "; ".join(vblind["errors"]))

    _write_json_lf(zones["PUBLIC_BLIND"] / "blind_pack_public.json", pack_doc)
    _write_text_lf(zones["PUBLIC_BLIND"] / "chatgpt_blind_eval_pack.md", md_text)
    _write_json_lf(
        zones["PRIVATE_KEY"] / "assignment_key_private.json",
        {"experiment_id": EXPERIMENT_ID, "assignments": assignment_key},
    )
    _write_json_lf(
        zones["PRIVATE_KEY"] / "run_seed_private.json",
        {"experiment_id": EXPERIMENT_ID, "seed": seed},
    )
    return pack_doc, assignment_key


def run_stage_eval(
    pack_doc: dict[str, Any],
    zones: dict[str, pathlib.Path],
    flash_model: str,
    helium_model: str,
    seed: int,
    is_dry_run: bool,
    max_tech_retries: int,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
) -> list[dict[str, Any]]:
    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    eval_log_path = zones["PRIVATE_KEY"] / "eval_log_private.jsonl"

    records: list[dict[str, Any]] = []
    tiers = (("gemini_flash", flash_model), ("gemini_helium", helium_model))

    for judge_tier, model_name in tiers:
        for pair in pack_doc["pairs"]:
            pair_id = pair["pair_id"]
            for order in ("AB", "BA"):
                script_a = pair["script_A"] if order == "AB" else pair["script_B"]
                script_b = pair["script_B"] if order == "AB" else pair["script_A"]
                slot_id = f"eval::{judge_tier}::{pair_id}::{order}"
                resp = _execute_with_tech_retry(
                    budget_path=budget_path,
                    stage="eval",
                    slot_id=slot_id,
                    model=model_name,
                    call_fn=(
                        (lambda pid=pair_id, o=order, sa=script_a, sb=script_b, m=model_name: _mock_eval_call(pid, o, sa, sb, m, seed))
                        if is_dry_run
                        else (
                            lambda pid=pair_id, sa=script_a, sb=script_b, m=model_name: _live_gemini_json_call(
                                m, _build_eval_prompt(pid, sa, sb), max_output_tokens
                            )
                        )
                    ),
                    max_tech_retries=max_tech_retries,
                )

                parsed = resp["parsed"]
                pref = parsed.get("preference", "UNABLE_TO_JUDGE")
                if pref not in VALID_PREFERENCES:
                    pref = "UNABLE_TO_JUDGE"

                rec = {
                    "stage": "eval",
                    "slot_id": slot_id,
                    "judge_family": "gemini",
                    "judge_tier": judge_tier,
                    "pair_id": pair_id,
                    "presentation_order": order,
                    "model_requested": resp["model_requested"],
                    "model_version": resp["model_version"],
                    "finish_reason": resp.get("finish_reason", "STOP"),
                    "usage_metadata": resp.get("usage_metadata", {}),
                    "preference": pref,
                    "scores_A": parsed["scores_A"],
                    "scores_B": parsed["scores_B"],
                    "low_score_flag_le2": bool(parsed.get("low_score_flag_le2", False)),
                    "high_score_flag_ge6": bool(parsed.get("high_score_flag_ge6", False)),
                    "axis_reasons": parsed.get("axis_reasons", {}),
                }
                records.append(rec)
                _append_jsonl_lf(eval_log_path, rec)

    return records


def _map_preference_to_delta(
    preference: str,
    presentation_order: str,
    a_condition: str,
    b_condition: str,
) -> float | None:
    """Map presented preference (A/B/TIE/UNABLE_TO_JUDGE) to +1 (M1), 0 (TIE), -1 (M0), or None (missing)."""
    if preference == "UNABLE_TO_JUDGE":
        return None
    if preference == "TIE":
        return 0.0
    if presentation_order == "AB":
        shown_a_cond, shown_b_cond = a_condition, b_condition
    else:
        shown_a_cond, shown_b_cond = b_condition, a_condition
    chosen_cond = shown_a_cond if preference == "A" else shown_b_cond
    return 1.0 if chosen_cond == "M1_IMPLICIT" else -1.0


def _average_ranks(vals: list[float]) -> list[float]:
    n = len(vals)
    indexed = sorted(enumerate(vals), key=lambda kv: kv[1])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_r = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg_r
        i = j + 1
    return ranks


def compute_spearman_rho(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    rx = _average_ranks(xs)
    ry = _average_ranks(ys)
    mx = sum(rx) / len(rx)
    my = sum(ry) / len(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    if dx == 0.0 or dy == 0.0:
        return None
    return num / (dx * dy)


def analyze_evaluations(
    eval_records: list[dict[str, Any]],
    assignment_key: dict[str, dict[str, Any]],
    chatgpt_eval_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Aggregate Stage 4 statistics across Gemini 2 tiers and optional ChatGPT blind JSON."""
    all_records = list(eval_records)
    if chatgpt_eval_doc is not None:
        cg_list = chatgpt_eval_doc.get("evaluations", [])
        for ev in cg_list:
            pref = ev.get("preference", "UNABLE_TO_JUDGE")
            if pref not in VALID_PREFERENCES:
                pref = "UNABLE_TO_JUDGE"
            all_records.append(
                {
                    "stage": "eval",
                    "judge_family": "chatgpt",
                    "judge_tier": "chatgpt_cross_family",
                    "pair_id": ev["pair_id"],
                    "presentation_order": ev.get("presentation_order", "AB"),
                    "model_requested": "chatgpt-external-blind",
                    "model_version": str(chatgpt_eval_doc.get("model_version", "chatgpt-external-blind")),
                    "preference": pref,
                    "scores_A": ev["scores_A"],
                    "scores_B": ev["scores_B"],
                    "low_score_flag_le2": bool(ev.get("low_score_flag_le2", False)),
                    "high_score_flag_ge6": bool(ev.get("high_score_flag_ge6", False)),
                    "axis_reasons": ev.get("axis_reasons", {}),
                }
            )

    by_tier: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for rec in all_records:
        by_tier[rec["judge_tier"]].append(rec)

    tier_summaries: dict[str, Any] = {}
    proto_delta_by_tier: dict[str, dict[str, float]] = {}

    for tier, trecs in sorted(by_tier.items()):
        total_n = len(trecs)
        tie_n = sum(1 for r in trecs if r["preference"] == "TIE")
        unable_n = sum(1 for r in trecs if r["preference"] == "UNABLE_TO_JUDGE")
        a_side_n = sum(1 for r in trecs if r["preference"] == "A")
        low_flag_n = sum(1 for r in trecs if r.get("low_score_flag_le2"))
        high_flag_n = sum(1 for r in trecs if r.get("high_score_flag_ge6"))

        # Group by prototype for Delta_pref and AB/BA position consistency
        by_proto: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
        by_engine_deltas: dict[str, list[float]] = collections.defaultdict(list)
        axis_diffs: dict[str, list[float]] = {ax: [] for ax in SECONDARY_AXES}
        axis_diffs_by_engine: dict[str, dict[str, list[float]]] = {
            eng: {ax: [] for ax in SECONDARY_AXES} for eng in ENGINES
        }

        for r in trecs:
            meta = assignment_key[r["pair_id"]]
            pid = meta["prototype_id"]
            eng = meta["engine"]
            order = r.get("presentation_order", "AB")
            delta = _map_preference_to_delta(
                r["preference"], order, meta["A_condition"], meta["B_condition"]
            )
            by_proto[pid].append({"order": order, "delta": delta, "preference": r["preference"]})

            if order == "AB":
                m1_scores = r["scores_A"] if meta["A_condition"] == "M1_IMPLICIT" else r["scores_B"]
                m0_scores = r["scores_A"] if meta["A_condition"] == "M0_EXPLICIT" else r["scores_B"]
            else:
                m1_scores = r["scores_A"] if meta["B_condition"] == "M1_IMPLICIT" else r["scores_B"]
                m0_scores = r["scores_A"] if meta["B_condition"] == "M0_EXPLICIT" else r["scores_B"]

            for ax in SECONDARY_AXES:
                diff = float(m1_scores[ax]) - float(m0_scores[ax])
                axis_diffs[ax].append(diff)
                if eng in axis_diffs_by_engine:
                    axis_diffs_by_engine[eng][ax].append(diff)

        per_proto_delta: dict[str, float | None] = {}
        consistent_pairs = 0
        evaluable_consistency_pairs = 0

        for pid, items in sorted(by_proto.items()):
            valid_deltas = [x["delta"] for x in items if x["delta"] is not None]
            if valid_deltas:
                mean_d = sum(valid_deltas) / len(valid_deltas)
                per_proto_delta[pid] = mean_d
                eng = next(m["engine"] for m in assignment_key.values() if m["prototype_id"] == pid)
                by_engine_deltas[eng].append(mean_d)
            else:
                per_proto_delta[pid] = None

            by_ord = {x["order"]: x["delta"] for x in items}
            if "AB" in by_ord and "BA" in by_ord and by_ord["AB"] is not None and by_ord["BA"] is not None:
                evaluable_consistency_pairs += 1
                if by_ord["AB"] == by_ord["BA"]:
                    consistent_pairs += 1

        valid_proto_vals = [v for v in per_proto_delta.values() if v is not None]
        proto_delta_by_tier[tier] = {k: v for k, v in per_proto_delta.items() if v is not None}

        tier_summaries[tier] = {
            "total_judgments": total_n,
            "valid_prototypes": len(valid_proto_vals),
            "missing_prototypes_unable_to_judge": sum(1 for v in per_proto_delta.values() if v is None),
            "mean_Delta_pref": (sum(valid_proto_vals) / len(valid_proto_vals)) if valid_proto_vals else None,
            "position_consistency_rate": (
                consistent_pairs / evaluable_consistency_pairs if evaluable_consistency_pairs else None
            ),
            "a_side_bias_rate": (a_side_n / total_n) if total_n else None,
            "tie_rate": (tie_n / total_n) if total_n else None,
            "unable_to_judge_rate": (unable_n / total_n) if total_n else None,
            "m1_low_score_flag_le2_rate": (low_flag_n / total_n) if total_n else None,
            "m1_high_score_flag_ge6_rate": (high_flag_n / total_n) if total_n else None,
            "secondary_axes_mean_diff_m1_minus_m0": {
                ax: (sum(vals) / len(vals) if vals else None) for ax, vals in axis_diffs.items()
            },
            "by_engine": {
                eng: {
                    "mean_Delta_pref": (
                        sum(by_engine_deltas[eng]) / len(by_engine_deltas[eng])
                        if by_engine_deltas[eng]
                        else None
                    ),
                    "secondary_axes_mean_diff_m1_minus_m0": {
                        ax: (sum(axis_diffs_by_engine[eng][ax]) / len(axis_diffs_by_engine[eng][ax]))
                        if axis_diffs_by_engine[eng][ax]
                        else None
                        for ax in SECONDARY_AXES
                    },
                }
                for eng in ENGINES
            },
            "per_prototype_Delta_pref": per_proto_delta,
        }

    # Cross-model agreement: Gemini pooled (flash+helium) vs ChatGPT (if present)
    cross_model: dict[str, Any] = {}
    gemini_tiers = [t for t in proto_delta_by_tier if t.startswith("gemini_")]
    if gemini_tiers and "chatgpt_cross_family" in proto_delta_by_tier:
        gem_pooled: dict[str, float] = {}
        all_pids = sorted({pid for t in gemini_tiers for pid in proto_delta_by_tier[t]})
        for pid in all_pids:
            vals = [proto_delta_by_tier[t][pid] for t in gemini_tiers if pid in proto_delta_by_tier[t]]
            if vals:
                gem_pooled[pid] = sum(vals) / len(vals)

        cg_map = proto_delta_by_tier["chatgpt_cross_family"]
        common_pids = sorted(set(gem_pooled.keys()) & set(cg_map.keys()))
        if common_pids:
            g_vals = [gem_pooled[p] for p in common_pids]
            c_vals = [cg_map[p] for p in common_pids]
            sign = lambda v: 1 if v > 0 else (-1 if v < 0 else 0)
            dir_agree = sum(1 for a, b in zip(g_vals, c_vals) if sign(a) == sign(b)) / len(common_pids)
            mae = sum(abs(a - b) for a, b in zip(g_vals, c_vals)) / len(common_pids)
            rho = compute_spearman_rho(g_vals, c_vals)
            cross_model["gemini_2tier_vs_chatgpt"] = {
                "n_common_prototypes": len(common_pids),
                "directional_agreement_rate": dir_agree,
                "mae": mae,
                "spearman_rho": rho,
            }

    return {
        "experiment_id": EXPERIMENT_ID,
        "tiers": tier_summaries,
        "cross_model_agreement": cross_model,
    }


def run_dry_run_pipeline(
    out_root: pathlib.Path,
    blueprints_path: pathlib.Path | None = None,
    seed: int = 20261231,
    max_tech_retries: int = HARD_MAX_TECH_RETRIES,
) -> dict[str, Any]:
    """Run all 4 stages end-to-end with 0 live API calls."""
    zones = prepare_three_zones(out_root)
    blueprints = load_primary_blueprints(blueprints_path)
    skeletons = run_stage_skeleton(
        blueprints, zones, DEFAULT_MODELS["skeleton"], True, max_tech_retries
    )
    edited_pairs = run_stage_edit(
        blueprints, skeletons, zones, DEFAULT_MODELS["edit"], True, max_tech_retries
    )
    constraint_failures = [
        ep["prototype_id"] for ep in edited_pairs if not ep["validation"]["passed"]
    ]
    if constraint_failures:
        raise ManzaiPilotGuardError(f"DRY_RUN_CONSTRAINT_FAILURES:{constraint_failures}")

    pack_doc, assignment_key = build_and_verify_blind_pack(edited_pairs, zones, seed)
    eval_records = run_stage_eval(
        pack_doc,
        zones,
        DEFAULT_MODELS["eval_flash"],
        DEFAULT_MODELS["eval_helium"],
        seed,
        True,
        max_tech_retries,
    )

    # Synthetic ChatGPT blind JSON for end-to-end Stage 4 cross-model analysis verification
    synth_cg = {
        "model_version": "chatgpt-mock-cross-family",
        "evaluations": [
            _mock_eval_call(p["pair_id"], "AB", p["script_A"], p["script_B"], "chatgpt-mock", seed + 7)["parsed"]
            for p in pack_doc["pairs"]
        ],
    }
    summary = analyze_evaluations(eval_records, assignment_key, chatgpt_eval_doc=synth_cg)
    _write_json_lf(zones["PUBLIC_BLIND"] / "analysis_summary_public.json", summary)

    budget_rows = _read_jsonl(zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl")
    return {
        "status": "PASS",
        "mode": "dry-run",
        "out_root": str(out_root),
        "primary_blueprints": len(blueprints),
        "constraint_failures": len(constraint_failures),
        "blind_pack_pairs": len(pack_doc["pairs"]),
        "budget_reservations": len(budget_rows),
        "eval_records": len(eval_records),
        "cross_model_agreement": summary["cross_model_agreement"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JCREATIVE_03 Manzai Explicitness Pilot Runner")
    parser.add_argument(
        "--mode",
        choices=("dry-run", "skeleton", "edit", "eval", "analyze"),
        required=True,
    )
    parser.add_argument("--blueprints-path", type=str, default="", help="Path to batch21_manzai_20_blueprints.json")
    parser.add_argument("--out-root", type=str, default="", help="Output root containing 3 isolated zones")
    parser.add_argument("--seed", type=int, default=20261231)
    parser.add_argument("--chatgpt-eval-json", type=str, default="", help="Optional ChatGPT blind JSON for --mode analyze")
    parser.add_argument("--max-tech-retries", type=int, default=HARD_MAX_TECH_RETRIES)
    parser.add_argument("--max-output-tokens", type=int, default=DEFAULT_MAX_OUTPUT_TOKENS)
    parser.add_argument("--skeleton-model", type=str, default=DEFAULT_MODELS["skeleton"])
    parser.add_argument("--edit-model", type=str, default=DEFAULT_MODELS["edit"])
    parser.add_argument("--flash-model", type=str, default=DEFAULT_MODELS["eval_flash"])
    parser.add_argument("--helium-model", type=str, default=DEFAULT_MODELS["eval_helium"])
    args = parser.parse_args(argv)

    bp_path = pathlib.Path(args.blueprints_path) if args.blueprints_path else None
    temp_ctx = None
    if args.out_root:
        out_root = pathlib.Path(args.out_root)
    elif args.mode == "dry-run":
        temp_ctx = tempfile.TemporaryDirectory(prefix="jc03_manzai_dryrun_")
        out_root = pathlib.Path(temp_ctx.name)
    else:
        raise ManzaiPilotGuardError("--out-root is required for non-dry-run modes")

    try:
        if args.mode == "dry-run":
            res = run_dry_run_pipeline(
                out_root=out_root,
                blueprints_path=bp_path,
                seed=args.seed,
                max_tech_retries=args.max_tech_retries,
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0

        zones = prepare_three_zones(out_root)
        if args.mode == "skeleton":
            blueprints = load_primary_blueprints(bp_path)
            skels = run_stage_skeleton(
                blueprints, zones, args.skeleton_model, False, args.max_tech_retries, args.max_output_tokens
            )
            print(json.dumps({"status": "PASS", "mode": "skeleton", "count": len(skels)}, indent=2))
            return 0

        if args.mode == "edit":
            blueprints = json.loads((zones["PRIVATE_SOURCE"] / "blueprints_primary_16.json").read_text(encoding="utf-8"))["blueprints"]
            skels = json.loads((zones["PRIVATE_SOURCE"] / "skeletons.json").read_text(encoding="utf-8"))["skeletons"]
            pairs = run_stage_edit(
                blueprints, skels, zones, args.edit_model, False, args.max_tech_retries, args.max_output_tokens
            )
            fails = [p["prototype_id"] for p in pairs if not p["validation"]["passed"]]
            print(json.dumps({"status": "PASS" if not fails else "CONSTRAINT_FAILURE", "mode": "edit", "count": len(pairs), "failures": fails}, indent=2))
            return 0

        if args.mode == "eval":
            pairs = json.loads((zones["PRIVATE_SOURCE"] / "edited_pairs.json").read_text(encoding="utf-8"))["pairs"]
            pack_doc, _ = build_and_verify_blind_pack(pairs, zones, args.seed)
            recs = run_stage_eval(
                pack_doc, zones, args.flash_model, args.helium_model, args.seed, False, args.max_tech_retries, args.max_output_tokens
            )
            print(json.dumps({"status": "PASS", "mode": "eval", "eval_records": len(recs)}, indent=2))
            return 0

        if args.mode == "analyze":
            eval_recs = _read_jsonl(zones["PRIVATE_KEY"] / "eval_log_private.jsonl")
            assign_key = json.loads((zones["PRIVATE_KEY"] / "assignment_key_private.json").read_text(encoding="utf-8"))["assignments"]
            cg_doc = json.loads(pathlib.Path(args.chatgpt_eval_json).read_text(encoding="utf-8")) if args.chatgpt_eval_json else None
            summary = analyze_evaluations(eval_recs, assign_key, chatgpt_eval_doc=cg_doc)
            _write_json_lf(zones["PUBLIC_BLIND"] / "analysis_summary_public.json", summary)
            print(json.dumps(summary, indent=2, ensure_ascii=False))
            return 0
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()
    return 1


if __name__ == "__main__":
    sys.exit(main())
