#!/usr/bin/env python3
"""JCREATIVE_03 Layer 1 Classical Short-Poem / Utaawase Self-Improvement Loop Runner.

Modes:
  --mode split     : Load/normalize inputs, isolate CL_REV_028/029, stratified 29/29 split, 3-zone export.
  --mode eval      : Blind AB/BA evaluation on train or holdout with OS-locked budget & tech retries.
  --mode diagnose  : Error auto-diagnosis & zero-leak audit report (strict Holdout isolation on train).
"""

from __future__ import annotations

import argparse
import collections
import errno
import hashlib
import json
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

EXPERIMENT_ID = "JCREATIVE_03_CLASSICAL_SELF_IMPROVE_V1"
EXCLUDED_SENSITIVITY_IDS = frozenset({"CL_REV_028", "CL_REV_029"})
JUDGE_NAME_MAP = {
    "釈阿（藤原俊成）": "藤原俊成",
}

STRATA_ORDER = (
    "rev_high_recognition",
    "rev_low_recognition",
    "utaawase_decided",
    "utaawase_draw",
)
TARGET_TRAIN_COUNTS_58 = {
    "rev_high_recognition": 7,
    "rev_low_recognition": 7,
    "utaawase_decided": 11,
    "utaawase_draw": 4,
}

VALID_PREFERENCES = ("A", "B", "TIE", "UNABLE_TO_JUDGE")
EVAL_AXES = ("comprehension_1to7", "naturalness_form_1to7", "resonance_peak_1to7")
DEFAULT_MODEL = "gemini-4-helium"
DEFAULT_MAX_OUTPUT_TOKENS = 8192
HARD_MAX_TECH_RETRIES = 10

PUBLIC_BLIND_ALLOWED_PAIR_KEYS = frozenset({"pair_id", "genre", "text_A", "text_B"})
PAIR_ID_RE = re.compile(r"^CLPAIR_(TR|HO)_[0-9]{2}_[0-9A-F]{8}$")
BLIND_FORBIDDEN_STATIC = (
    "draft_text",
    "final_text",
    "left_win",
    "right_win",
    "WIN_FINAL",
    "record_id",
    "初案",
    "定稿",
    "判詞",
    "松尾芭蕉",
    "藤原俊成",
    "釈阿",
    "assignment_key",
    "PRIVATE_KEY",
)


class ClassicalLoopGuardError(RuntimeError):
    """Raised on duplicate record_id, blind leak, holdout contamination, or budget cap."""


class ClassicalTransientApiError(RuntimeError):
    """Raised on empty response or JSON parse failure for bounded technical retries."""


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
                raise ClassicalLoopGuardError(f"BUDGET_LOCK_BUSY:{path}") from exc
            raise ClassicalLoopGuardError(f"BUDGET_LOCK_ERROR:{exc}") from exc
    if msvcrt is not None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, getattr(errno, "EDEADLK", -1)):
                raise ClassicalLoopGuardError(f"BUDGET_LOCK_BUSY:{path}") from exc
            raise ClassicalLoopGuardError(f"BUDGET_LOCK_ERROR:{exc}") from exc
    raise ClassicalLoopGuardError("BUDGET_LOCK_UNSUPPORTED")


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
    rubric_version: str,
    split: str,
    slot_id: str,
    model_requested: str,
    base_cap_for_run: int,
    is_tech_retry: bool = False,
    max_tech_retries: int = HARD_MAX_TECH_RETRIES,
) -> dict[str, Any]:
    """Atomically reserve an API slot under OS file lock with duplicate prevention & retry cap."""
    if max_tech_retries < 0 or max_tech_retries > HARD_MAX_TECH_RETRIES:
        raise ClassicalLoopGuardError(f"INVALID_MAX_TECH_RETRIES:{max_tech_retries}")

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

        run_rows = [
            r for r in rows if r.get("rubric_version") == rubric_version and r.get("split") == split
        ]
        base_used = sum(1 for r in run_rows if not r.get("is_tech_retry", False))
        retry_used = sum(1 for r in run_rows if r.get("is_tech_retry", False))

        if is_tech_retry:
            if retry_used >= max_tech_retries:
                raise ClassicalLoopGuardError(
                    f"TECH_RETRY_CAP_EXCEEDED:{rubric_version}:{split}:{retry_used}>={max_tech_retries}"
                )
        else:
            if base_used >= base_cap_for_run:
                raise ClassicalLoopGuardError(
                    f"SPLIT_BUDGET_CAP_EXCEEDED:{rubric_version}:{split}:{base_used}>={base_cap_for_run}"
                )
            if any(r.get("slot_id") == slot_id and not r.get("is_tech_retry", False) for r in rows):
                raise ClassicalLoopGuardError(f"DUPLICATE_BASE_SLOT:{slot_id}")

        rec = {
            "experiment_id": EXPERIMENT_ID,
            "reservation_seq": len(rows) + 1,
            "rubric_version": rubric_version,
            "split": split,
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
                raise ClassicalLoopGuardError(f"BUDGET_WRITE_FAILED:{budget_path}")
            written += n
        os.fsync(fd)
        return rec
    finally:
        _unlock_fd(fd)
        os.close(fd)


def prepare_three_zones(out_root: pathlib.Path) -> dict[str, pathlib.Path]:
    zones = {
        "PRIVATE_SOURCE": out_root / "PRIVATE_SOURCE",
        "PRIVATE_KEY": out_root / "PRIVATE_KEY",
        "PUBLIC_BLIND": out_root / "PUBLIC_BLIND",
    }
    for p in zones.values():
        p.mkdir(parents=True, exist_ok=True)
    return zones


def normalize_judge_name(raw_name: Any) -> str:
    if not isinstance(raw_name, str):
        return ""
    s = raw_name.strip()
    return JUDGE_NAME_MAP.get(s, s)


def _normalize_utaawase_outcome(raw_outcome: Any) -> str:
    tok = str(raw_outcome or "").strip().lower()
    if tok in ("left_win", "left", "左勝", "左"):
        return "left_win"
    if tok in ("right_win", "right", "右勝", "右"):
        return "right_win"
    if tok in ("draw", "tie", "持"):
        return "draw"
    raise ClassicalLoopGuardError(f"UNKNOWN_UTAAWASE_OUTCOME:{raw_outcome!r}")


def _extract_tag_list(raw: dict[str, Any], candidate_keys: tuple[str, ...]) -> list[str]:
    for key in candidate_keys:
        val = raw.get(key)
        if val is None:
            continue
        if isinstance(val, list):
            cleaned = [str(x).strip() for x in val if str(x).strip()]
            if cleaned:
                return cleaned
        elif isinstance(val, str) and val.strip():
            parts = [p.strip() for p in re.split(r"[,;/、|]", val) if p.strip()]
            if parts:
                return parts
    return []


def load_and_normalize_inputs(
    input_paths: list[pathlib.Path],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load multiple classical pair JSONs, check duplicate record_ids, isolate CL_REV_028/029."""
    seen_ids: set[str] = set()
    main_records: list[dict[str, Any]] = []
    excluded_sensitivity: list[dict[str, Any]] = []

    for ipath in input_paths:
        doc = json.loads(ipath.read_text(encoding="utf-8"))
        items = doc.get("items", doc) if isinstance(doc, dict) else doc
        if not isinstance(items, list):
            raise ClassicalLoopGuardError(f"INVALID_INPUT_FORMAT:{ipath}")

        for raw in items:
            if not isinstance(raw, dict):
                raise ClassicalLoopGuardError(f"ITEM_NOT_DICT:{ipath}")
            rid = str(raw.get("record_id") or "").strip()
            if not rid:
                raise ClassicalLoopGuardError(f"MISSING_RECORD_ID:{ipath}")
            if rid in seen_ids:
                raise ClassicalLoopGuardError(f"DUPLICATE_RECORD_ID:{rid}")
            seen_ids.add(rid)

            item_type = str(raw.get("pair_type") or raw.get("record_type") or raw.get("type") or "").strip()
            if not item_type:
                if "draft_text" in raw and "final_text" in raw:
                    item_type = "classical_revision_pair"
                elif "left_text" in raw and "right_text" in raw:
                    item_type = "utaawase_match"
                else:
                    raise ClassicalLoopGuardError(f"UNKNOWN_ITEM_TYPE:{rid}")

            raw_judge = raw.get("judge_name") or raw.get("judge") or ""
            judge_norm = normalize_judge_name(raw_judge)
            genre = str(raw.get("genre") or ("俳句" if item_type == "classical_revision_pair" else "和歌")).strip()

            if item_type == "classical_revision_pair":
                author = str(raw.get("author") or "").strip()
                recog = "high_recognition" if author == "松尾芭蕉" else "low_recognition"
                stratum = "rev_high_recognition" if recog == "high_recognition" else "rev_low_recognition"
                edit_tags = _extract_tag_list(
                    raw,
                    (
                        "edit_operation_tags",
                        "edit_tags",
                        "operation_tags",
                        "edit_operations",
                        "edit_type",
                        "revision_type",
                        "change_type",
                        "tags",
                    ),
                )
                norm_rec = {
                    "record_id": rid,
                    "pair_type": "classical_revision_pair",
                    "genre": genre,
                    "stratum": stratum,
                    "recognition_tier": recog,
                    "author": author,
                    "judge_name": raw_judge,
                    "judge_name_normalized": judge_norm,
                    "source": str(raw.get("source") or ""),
                    "candidate_roles": ("draft", "final"),
                    "candidate_texts": {
                        "draft": str(raw["draft_text"]).strip(),
                        "final": str(raw["final_text"]).strip(),
                    },
                    "gold_label": "WIN_FINAL",
                    "edit_operation_tags": edit_tags,
                    "hanshi_axes": [],
                    "hanshi_text": "",
                }
            elif item_type == "utaawase_match":
                outcome = _normalize_utaawase_outcome(
                    raw.get("verdict") or raw.get("outcome") or raw.get("gold_label") or raw.get("result")
                )
                stratum = "utaawase_draw" if outcome == "draw" else "utaawase_decided"
                hanshi_axes = _extract_tag_list(
                    raw,
                    (
                        "hanshi_axes",
                        "hanshi_scoring_axes",
                        "judge_axes",
                        "critique_axes",
                        "judgment_axes",
                        "judgement_axes",
                        "evaluation_axes",
                        "aesthetic_axes",
                        "axis_tags",
                        "primary_axis",
                        "hanshi_axis",
                    ),
                )
                norm_rec = {
                    "record_id": rid,
                    "pair_type": "utaawase_match",
                    "genre": genre,
                    "stratum": stratum,
                    "recognition_tier": "utaawase",
                    "author": str(raw.get("author") or ""),
                    "judge_name": raw_judge,
                    "judge_name_normalized": judge_norm,
                    "source": str(raw.get("source") or ""),
                    "candidate_roles": ("left", "right"),
                    "candidate_texts": {
                        "left": str(raw["left_text"]).strip(),
                        "right": str(raw["right_text"]).strip(),
                    },
                    "gold_label": outcome,
                    "edit_operation_tags": [],
                    "hanshi_axes": hanshi_axes,
                    "hanshi_text": str(raw.get("hanshi") or raw.get("hanshi_text") or ""),
                }
            else:
                raise ClassicalLoopGuardError(f"UNSUPPORTED_PAIR_TYPE:{rid}:{item_type}")

            if rid in EXCLUDED_SENSITIVITY_IDS:
                norm_rec["exclusion_reason"] = "PRE_SPECIFIED_TYPO_SENSITIVITY_ISOLATION"
                excluded_sensitivity.append(norm_rec)
            else:
                main_records.append(norm_rec)

    return main_records, excluded_sensitivity


def validate_blind_pack_zero_leak(
    pack_doc: dict[str, Any],
    extra_forbidden_tokens: list[str] | None = None,
) -> tuple[bool, list[str]]:
    """Verify strict allowlist and zero metadata/label/author/source leaks in PUBLIC_BLIND pack."""
    errors: list[str] = []
    pairs = pack_doc.get("pairs")
    if not isinstance(pairs, list) or not pairs:
        return False, ["BLIND_LEAK:empty_pairs"]

    seen_ids: set[str] = set()
    for idx, pair in enumerate(pairs):
        if not isinstance(pair, dict):
            errors.append(f"BLIND_LEAK:pair_{idx}_not_dict")
            continue
        extra_k = set(pair.keys()) - PUBLIC_BLIND_ALLOWED_PAIR_KEYS
        missing_k = PUBLIC_BLIND_ALLOWED_PAIR_KEYS - set(pair.keys())
        if extra_k:
            errors.append(f"BLIND_LEAK:DISALLOWED_KEYS[{idx}]:{sorted(extra_k)}")
        if missing_k:
            errors.append(f"BLIND_LEAK:MISSING_KEYS[{idx}]:{sorted(missing_k)}")
        pid = pair.get("pair_id")
        if not isinstance(pid, str) or not PAIR_ID_RE.fullmatch(pid):
            errors.append(f"BLIND_LEAK:INVALID_PAIR_ID[{idx}]:{pid!r}")
        elif pid in seen_ids:
            errors.append(f"BLIND_LEAK:DUPLICATE_PAIR_ID:{pid}")
        else:
            seen_ids.add(pid)

    serialized = json.dumps(pack_doc, ensure_ascii=False)
    for tok in list(BLIND_FORBIDDEN_STATIC) + (extra_forbidden_tokens or []):
        if isinstance(tok, str) and tok.strip() and tok in serialized:
            errors.append(f"BLIND_LEAK:FORBIDDEN_TOKEN:{tok}")

    return len(errors) == 0, errors


def run_mode_split(
    input_paths: list[pathlib.Path],
    out_root: pathlib.Path,
    seed: int = 20261231,
) -> dict[str, Any]:
    """Normalize inputs, isolate CL_REV_028/029, perform stratified 29/29 split, and write 3 zones."""
    zones = prepare_three_zones(out_root)
    main_records, excluded_sensitivity = load_and_normalize_inputs(input_paths)

    by_stratum: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for rec in main_records:
        by_stratum[rec["stratum"]].append(rec)

    rng = random.Random(seed)
    train_recs: list[dict[str, Any]] = []
    holdout_recs: list[dict[str, Any]] = []

    is_standard_58 = (
        len(main_records) == 58
        and len(by_stratum["rev_high_recognition"]) == 14
        and len(by_stratum["rev_low_recognition"]) == 14
        and len(by_stratum["utaawase_decided"]) == 21
        and len(by_stratum["utaawase_draw"]) == 9
    )

    for st in STRATA_ORDER:
        grp = sorted(by_stratum.get(st, []), key=lambda x: x["record_id"])
        rng.shuffle(grp)
        n_train = TARGET_TRAIN_COUNTS_58[st] if is_standard_58 else (len(grp) // 2)
        train_recs.extend(grp[:n_train])
        holdout_recs.extend(grp[n_train:])

    rng.shuffle(train_recs)
    rng.shuffle(holdout_recs)

    split_key_entries: dict[str, dict[str, Any]] = {}
    blind_packs: dict[str, dict[str, Any]] = {}

    for split_name, prefix, recs in (
        ("train", "TR", train_recs),
        ("holdout", "HO", holdout_recs),
    ):
        pub_pairs: list[dict[str, Any]] = []
        forbidden_extra: list[str] = [str(seed)]
        for idx, rec in enumerate(recs, start=1):
            rid = rec["record_id"]
            tok = hashlib.sha256(f"{seed}:{split_name}:{rid}:{idx}".encode("utf-8")).hexdigest()[:8].upper()
            pair_id = f"CLPAIR_{prefix}_{idx:02d}_{tok}"
            r1, r2 = rec["candidate_roles"]
            if rng.choice([True, False]):
                a_role, b_role = r1, r2
            else:
                a_role, b_role = r2, r1

            pub_pairs.append(
                {
                    "pair_id": pair_id,
                    "genre": rec["genre"],
                    "text_A": rec["candidate_texts"][a_role],
                    "text_B": rec["candidate_texts"][b_role],
                }
            )
            split_key_entries[pair_id] = {
                "pair_id": pair_id,
                "split": split_name,
                "record_id": rid,
                "pair_type": rec["pair_type"],
                "genre": rec["genre"],
                "stratum": rec["stratum"],
                "recognition_tier": rec["recognition_tier"],
                "A_role": a_role,
                "B_role": b_role,
                "gold_label": rec["gold_label"],
                "author": rec["author"],
                "judge_name": rec["judge_name"],
                "judge_name_normalized": rec["judge_name_normalized"],
                "source": rec["source"],
                "edit_operation_tags": rec["edit_operation_tags"],
                "hanshi_axes": rec["hanshi_axes"],
                "hanshi_text": rec["hanshi_text"],
            }
            forbidden_extra.append(rid)
            if rec["author"]:
                forbidden_extra.append(rec["author"])
            if rec["source"]:
                forbidden_extra.append(rec["source"])

        pack_doc = {
            "schema_version": "JCREATIVE_03_CLASSICAL_BLIND_PACK_V1",
            "split": split_name,
            "pair_count": len(pub_pairs),
            "pairs": pub_pairs,
        }
        ok_leak, leak_errs = validate_blind_pack_zero_leak(pack_doc, extra_forbidden_tokens=forbidden_extra)
        if not ok_leak:
            raise ClassicalLoopGuardError("BLIND_PACK_LEAK_ABORT: " + "; ".join(leak_errs))
        blind_packs[split_name] = pack_doc

    _write_json_lf(zones["PRIVATE_SOURCE"] / "normalized_main_records.json", {"records": main_records})
    _write_json_lf(zones["PRIVATE_SOURCE"] / "excluded_sensitivity.json", {"records": excluded_sensitivity})
    _write_json_lf(
        zones["PRIVATE_KEY"] / "split_and_key_private.json",
        {
            "experiment_id": EXPERIMENT_ID,
            "seed": seed,
            "main_count": len(main_records),
            "excluded_sensitivity_count": len(excluded_sensitivity),
            "train_count": len(train_recs),
            "holdout_count": len(holdout_recs),
            "entries": split_key_entries,
        },
    )
    _write_json_lf(zones["PUBLIC_BLIND"] / "blind_pack_train.json", blind_packs["train"])
    _write_json_lf(zones["PUBLIC_BLIND"] / "blind_pack_holdout.json", blind_packs["holdout"])

    stratum_summary = {
        st: {
            "train": sum(1 for r in train_recs if r["stratum"] == st),
            "holdout": sum(1 for r in holdout_recs if r["stratum"] == st),
        }
        for st in STRATA_ORDER
    }
    return {
        "status": "PASS",
        "mode": "split",
        "main_count": len(main_records),
        "excluded_sensitivity_ids": [r["record_id"] for r in excluded_sensitivity],
        "train_count": len(train_recs),
        "holdout_count": len(holdout_recs),
        "stratum_counts": stratum_summary,
    }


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


def _build_classical_eval_prompt(rubric: dict[str, Any], pair_id: str, genre: str, text_a: str, text_b: str) -> str:
    criteria_block = "\n".join(f"- {c}" for c in rubric.get("criteria", []))
    return (
        f"{rubric.get('system_instruction', '')}\n\n"
        f"評価基準:\n{criteria_block}\n\n"
        f"{rubric.get('preference_instruction', '')}\n\n"
        f"pair_id: {pair_id}\nジャンル: {genre}\n"
        f"【作品A】{text_a}\n"
        f"【作品B】{text_b}\n\n"
        '出力JSON形式（JSONのみ）: {"pair_id":"...","preference":"A|B|TIE|UNABLE_TO_JUDGE",'
        '"scores_A":{"comprehension_1to7":1,"naturalness_form_1to7":1,"resonance_peak_1to7":1},'
        '"scores_B":{"comprehension_1to7":1,"naturalness_form_1to7":1,"resonance_peak_1to7":1},'
        '"reason":"80文字以内の簡潔な根拠"}'
    )


def _mock_classical_eval_call(pair_id: str, text_a: str, text_b: str, model: str) -> dict[str, Any]:
    # Content-only deterministic mock (never touches gold labels)
    sa = 6 if len(text_a) >= len(text_b) else 5
    sb = 6 if len(text_b) > len(text_a) else 5
    if text_a == text_b or abs(len(text_a) - len(text_b)) == 0:
        pref = "TIE"
    elif len(text_a) > len(text_b):
        pref = "A"
    else:
        pref = "B"
    return {
        "model_requested": model,
        "model_version": f"{model}-mock-classical",
        "finish_reason": "STOP",
        "usage_metadata": {"prompt_token_count": 300, "candidates_token_count": 100, "thoughts_token_count": 50},
        "parsed": {
            "pair_id": pair_id,
            "preference": pref,
            "scores_A": {"comprehension_1to7": sa, "naturalness_form_1to7": sa, "resonance_peak_1to7": sa},
            "scores_B": {"comprehension_1to7": sb, "naturalness_form_1to7": sb, "resonance_peak_1to7": sb},
            "reason": "語調の収まりと余韻の明瞭さから比較判定した。",
        },
    }


def _live_classical_eval_call(model: str, prompt_text: str, max_output_tokens: int) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ClassicalLoopGuardError("PRECHECK_FAILED: GEMINI_API_KEY is missing")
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
        raise ClassicalTransientApiError(f"EMPTY_RESPONSE: finish_reason={fr}, usage={usage_meta}")
    try:
        parsed = json.loads(cleaned)
    except Exception as exc:
        raise ClassicalTransientApiError(f"JSON_PARSE_ERROR: finish_reason={fr}, usage={usage_meta}, err={exc}") from exc
    return {
        "model_requested": model,
        "model_version": str(getattr(resp, "model_version", model)),
        "finish_reason": fr,
        "usage_metadata": usage_meta,
        "parsed": parsed,
    }


def run_mode_eval(
    out_root: pathlib.Path,
    split: str,
    rubric_path: pathlib.Path,
    model: str = DEFAULT_MODEL,
    dry_run: bool = False,
    max_tech_retries: int = HARD_MAX_TECH_RETRIES,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    api_fn: Any = None,
) -> dict[str, Any]:
    """Run blind AB/BA evaluation on train or holdout split."""
    if split not in ("train", "holdout"):
        raise ClassicalLoopGuardError(f"INVALID_SPLIT:{split!r}")
    zones = prepare_three_zones(out_root)
    rubric = json.loads(rubric_path.read_text(encoding="utf-8"))
    rubric_version = str(rubric.get("rubric_version") or "").strip()
    if not rubric_version:
        raise ClassicalLoopGuardError("RUBRIC_MISSING_VERSION")

    pack_path = zones["PUBLIC_BLIND"] / f"blind_pack_{split}.json"
    if not pack_path.is_file():
        raise ClassicalLoopGuardError(f"BLIND_PACK_NOT_FOUND:{pack_path}")
    pack_doc = json.loads(pack_path.read_text(encoding="utf-8"))
    pairs = pack_doc["pairs"]
    base_cap = len(pairs) * 2

    budget_path = zones["PRIVATE_KEY"] / "budget_checkpoint_private.jsonl"
    eval_log_path = zones["PRIVATE_KEY"] / f"eval_log_{rubric_version}_{split}.jsonl"

    records: list[dict[str, Any]] = []
    for pair in pairs:
        pid = pair["pair_id"]
        genre = pair["genre"]
        for order in ("AB", "BA"):
            text_a = pair["text_A"] if order == "AB" else pair["text_B"]
            text_b = pair["text_B"] if order == "AB" else pair["text_A"]
            slot_id = f"eval::{rubric_version}::{split}::{pid}::{order}"

            reserve_budget_slot(
                budget_path=budget_path,
                rubric_version=rubric_version,
                split=split,
                slot_id=slot_id,
                model_requested=model,
                base_cap_for_run=base_cap,
                is_tech_retry=False,
                max_tech_retries=max_tech_retries,
            )

            attempt = 0
            while True:
                try:
                    if api_fn is not None:
                        resp = api_fn(pid, order, genre, text_a, text_b, model)
                    elif dry_run:
                        resp = _mock_classical_eval_call(pid, text_a, text_b, model)
                    else:
                        prompt_text = _build_classical_eval_prompt(rubric, pid, genre, text_a, text_b)
                        resp = _live_classical_eval_call(model, prompt_text, max_output_tokens)
                    break
                except ClassicalTransientApiError:
                    attempt += 1
                    if attempt > max_tech_retries:
                        raise
                    reserve_budget_slot(
                        budget_path=budget_path,
                        rubric_version=rubric_version,
                        split=split,
                        slot_id=f"{slot_id}::retry{attempt}",
                        model_requested=model,
                        base_cap_for_run=base_cap,
                        is_tech_retry=True,
                        max_tech_retries=max_tech_retries,
                    )

            parsed = resp["parsed"]
            pref = parsed.get("preference", "UNABLE_TO_JUDGE")
            if pref not in VALID_PREFERENCES:
                pref = "UNABLE_TO_JUDGE"

            rec = {
                "experiment_id": EXPERIMENT_ID,
                "rubric_version": rubric_version,
                "split": split,
                "slot_id": slot_id,
                "pair_id": pid,
                "presentation_order": order,
                "model_requested": resp["model_requested"],
                "model_version": resp["model_version"],
                "finish_reason": resp.get("finish_reason", "STOP"),
                "usage_metadata": resp.get("usage_metadata", {}),
                "preference": pref,
                "scores_A": parsed["scores_A"],
                "scores_B": parsed["scores_B"],
                "reason": str(parsed.get("reason", ""))[:80],
            }
            records.append(rec)
            _append_jsonl_lf(eval_log_path, rec)

    return {
        "status": "PASS",
        "mode": "eval",
        "rubric_version": rubric_version,
        "split": split,
        "records_written": len(records),
        "eval_log_path": str(eval_log_path),
    }


def _resolve_chosen_role(preference: str, order: str, a_role: str, b_role: str) -> str | None:
    if preference == "UNABLE_TO_JUDGE":
        return None
    if preference == "TIE":
        return "TIE"
    shown_a, shown_b = (a_role, b_role) if order == "AB" else (b_role, a_role)
    return shown_a if preference == "A" else shown_b


def _gold_winning_role(gold_label: str) -> str:
    if gold_label == "WIN_FINAL":
        return "final"
    if gold_label == "left_win":
        return "left"
    if gold_label == "right_win":
        return "right"
    if gold_label == "draw":
        return "TIE"
    raise ClassicalLoopGuardError(f"UNKNOWN_GOLD_LABEL:{gold_label!r}")


def _evaluate_train_go_nogo_gates(
    counts: dict[str, Any],
    baseline_comparison: dict[str, Any] | None,
) -> dict[str, Any]:
    """Evaluate preregistered 13 Train Go/No-Go gates (integer counts + baseline delta)."""
    non_tie_a = counts["non_tie_a_side_rate"]
    gates: dict[str, dict[str, Any]] = {
        "G01_overall_correct_ge_35": {"value": counts["overall_correct"], "threshold": ">=35/58", "passed": counts["overall_correct"] >= 35},
        "G02_decisive_correct_ge_33": {"value": counts["decisive_correct"], "threshold": ">=33/50", "passed": counts["decisive_correct"] >= 33},
        "G03_revision_correct_ge_19": {"value": counts["revision_correct"], "threshold": ">=19/28", "passed": counts["revision_correct"] >= 19},
        "G04_utaawase_decisive_correct_ge_12": {"value": counts["utaawase_decisive_correct"], "threshold": ">=12/22", "passed": counts["utaawase_decisive_correct"] >= 12},
        "G05_historical_tie_correct_ge_2": {"value": counts["historical_tie_correct"], "threshold": ">=2/8", "passed": counts["historical_tie_correct"] >= 2},
        "G06_stable_historical_tie_pairs_ge_1": {"value": counts["stable_historical_tie_pairs"], "threshold": ">=1", "passed": counts["stable_historical_tie_pairs"] >= 1},
        "G07_total_tie_predictions_le_10": {"value": counts["total_tie_predictions"], "threshold": "<=10", "passed": counts["total_tie_predictions"] <= 10},
        "G08_false_tie_predictions_le_3": {"value": counts["false_tie_predictions"], "threshold": "<=3", "passed": counts["false_tie_predictions"] <= 3},
        "G09_revision_tie_predictions_le_1": {"value": counts["revision_tie_predictions"], "threshold": "<=1", "passed": counts["revision_tie_predictions"] <= 1},
        "G10_position_consistent_pairs_ge_24": {"value": counts["position_consistent_pairs"], "threshold": ">=24/29", "passed": counts["position_consistent_pairs"] >= 24},
        "G11_non_tie_a_side_rate_40_to_60": {
            "value": non_tie_a,
            "threshold": "0.40..0.60",
            "passed": non_tie_a is not None and 0.40 <= non_tie_a <= 0.60,
        },
    }
    if baseline_comparison is not None:
        gates["G12_delta_overall_gt_0"] = {
            "value": baseline_comparison["delta_overall"],
            "threshold": ">0",
            "passed": baseline_comparison["delta_overall"] > 0,
        }
        gates["G13_improved_gt_worsened"] = {
            "value": f"{baseline_comparison['n_improved_prototypes']}>{baseline_comparison['n_worsened_prototypes']}",
            "threshold": "improved>worsened",
            "passed": baseline_comparison["n_improved_prototypes"] > baseline_comparison["n_worsened_prototypes"],
        }

    total_gates = len(gates)
    passed_gates = sum(1 for g in gates.values() if g["passed"])
    failed_names = [k for k, g in gates.items() if not g["passed"]]

    core_ok = (
        gates["G01_overall_correct_ge_35"]["passed"]
        and gates["G02_decisive_correct_ge_33"]["passed"]
        and gates["G10_position_consistent_pairs_ge_24"]["passed"]
        and (baseline_comparison is None or gates["G12_delta_overall_gt_0"]["passed"])
    )
    if passed_gates == total_gates:
        decision = "GO"
    elif core_ok and len(failed_names) <= 2:
        decision = "CONDITIONAL_GO"
    else:
        decision = "HOLD"

    return {
        "decision": decision,
        "passed_count": passed_gates,
        "total_gates": total_gates,
        "failed_gates": failed_names,
        "gates": gates,
    }


def run_mode_diagnose(
    out_root: pathlib.Path,
    rubric_version: str,
    split: str,
    baseline_rubric_version: str = "",
) -> dict[str, Any]:
    """Run error diagnosis and generate zero-leak audit report (strict Holdout isolation on train)."""
    if split not in ("train", "holdout"):
        raise ClassicalLoopGuardError(f"INVALID_SPLIT:{split!r}")
    zones = prepare_three_zones(out_root)

    # STRICT GUARD: only read the requested split's eval log; NEVER touch holdout log when split == 'train'
    eval_log_path = zones["PRIVATE_KEY"] / f"eval_log_{rubric_version}_{split}.jsonl"
    if not eval_log_path.is_file():
        raise ClassicalLoopGuardError(f"EVAL_LOG_NOT_FOUND:{eval_log_path}")
    eval_rows = _read_jsonl(eval_log_path)

    # Verify zero cross-split contamination in eval_rows
    for row in eval_rows:
        if row.get("split") != split:
            raise ClassicalLoopGuardError(
                f"HOLDOUT_CONTAMINATION_GUARD: found split={row.get('split')!r} while diagnosing {split!r}"
            )

    key_doc = json.loads((zones["PRIVATE_KEY"] / "split_and_key_private.json").read_text(encoding="utf-8"))
    # Filter strictly to the target split only (holdout entries are completely discarded when split == 'train')
    target_entries = {
        pid: meta
        for pid, meta in key_doc["entries"].items()
        if meta.get("split") == split
    }

    # Optional fallback for tag enrichment from normalized_main_records.json (same target record_ids only)
    norm_by_rid: dict[str, dict[str, Any]] = {}
    norm_path = zones["PRIVATE_SOURCE"] / "normalized_main_records.json"
    if norm_path.is_file():
        target_rids = {m["record_id"] for m in target_entries.values()}
        norm_doc = json.loads(norm_path.read_text(encoding="utf-8"))
        for rec in norm_doc.get("records", []):
            if rec.get("record_id") in target_rids:
                norm_by_rid[rec["record_id"]] = rec

    rows_by_pair: dict[str, dict[str, dict[str, Any]]] = collections.defaultdict(dict)
    for row in eval_rows:
        pid = row["pair_id"]
        if pid not in target_entries:
            raise ClassicalLoopGuardError(
                f"CROSS_SPLIT_PAIR_ID_DETECTED:{pid}_not_in_{split}"
            )
        rows_by_pair[pid][row["presentation_order"]] = row

    pair_scores: list[float] = []
    stratum_scores: dict[str, list[float]] = {st: [] for st in STRATA_ORDER}
    edit_tag_scores: dict[str, list[float]] = collections.defaultdict(list)
    hanshi_axis_all: dict[str, list[float]] = collections.defaultdict(list)
    hanshi_axis_decided: dict[str, list[float]] = collections.defaultdict(list)
    hanshi_axis_draw: dict[str, list[float]] = collections.defaultdict(list)
    error_axis_diffs: dict[str, list[float]] = {ax: [] for ax in EVAL_AXES}

    consistent_count = 0
    consistency_denom = 0
    total_judgments = len(eval_rows)
    a_side_count = sum(1 for r in eval_rows if r.get("preference") == "A")
    non_tie_judgments = [r for r in eval_rows if r.get("preference") in ("A", "B")]
    non_tie_a_count = sum(1 for r in non_tie_judgments if r.get("preference") == "A")
    tie_count = sum(1 for r in eval_rows if r.get("preference") == "TIE")
    unable_count = sum(1 for r in eval_rows if r.get("preference") == "UNABLE_TO_JUDGE")

    overall_correct = 0
    decisive_correct = 0
    decisive_total = 0
    revision_correct = 0
    revision_total = 0
    utaawase_decisive_correct = 0
    utaawase_decisive_total = 0
    historical_tie_correct = 0
    historical_tie_total = 0
    stable_historical_tie_pairs = 0
    false_tie_predictions = 0
    revision_tie_predictions = 0

    draw_total = 0
    draw_balanced_hits = 0
    per_pair_details: list[dict[str, Any]] = []

    for pid, meta in sorted(target_entries.items()):
        ord_map = rows_by_pair.get(pid, {})
        ab_row = ord_map.get("AB")
        ba_row = ord_map.get("BA")
        if ab_row is None or ba_row is None:
            continue

        a_role = meta["A_role"]
        b_role = meta["B_role"]
        gold_role = _gold_winning_role(meta["gold_label"])
        st_name = meta["stratum"]
        is_rev = st_name in ("rev_high_recognition", "rev_low_recognition")
        is_uta_dec = st_name == "utaawase_decided"
        is_draw = st_name == "utaawase_draw"

        c_ab = _resolve_chosen_role(ab_row["preference"], "AB", a_role, b_role)
        c_ba = _resolve_chosen_role(ba_row["preference"], "BA", a_role, b_role)

        if c_ab is not None and c_ba is not None:
            consistency_denom += 1
            if c_ab == c_ba:
                consistent_count += 1

        # Integer judgment-level counts
        for chosen, raw_pref in ((c_ab, ab_row["preference"]), (c_ba, ba_row["preference"])):
            is_hit = chosen == gold_role
            if is_hit:
                overall_correct += 1
            if is_draw:
                historical_tie_total += 1
                if is_hit:
                    historical_tie_correct += 1
            else:
                decisive_total += 1
                if is_hit:
                    decisive_correct += 1
                if raw_pref == "TIE":
                    false_tie_predictions += 1
            if is_rev:
                revision_total += 1
                if is_hit:
                    revision_correct += 1
                if raw_pref == "TIE":
                    revision_tie_predictions += 1
            if is_uta_dec:
                utaawase_decisive_total += 1
                if is_hit:
                    utaawase_decisive_correct += 1

        if is_draw and c_ab == "TIE" and c_ba == "TIE":
            stable_historical_tie_pairs += 1

        norm_fallback = norm_by_rid.get(meta["record_id"], {})
        edit_tags = (
            _extract_tag_list(meta, ("edit_operation_tags", "edit_operations", "edit_tags", "operation_tags"))
            or _extract_tag_list(norm_fallback, ("edit_operation_tags", "edit_operations", "edit_tags", "operation_tags"))
        )
        hanshi_axes = (
            _extract_tag_list(meta, ("hanshi_axes", "hanshi_scoring_axes", "judge_axes", "critique_axes"))
            or _extract_tag_list(norm_fallback, ("hanshi_axes", "hanshi_scoring_axes", "judge_axes", "critique_axes"))
        )

        if c_ab is None and c_ba is None:
            pair_acc: float | None = None
        else:
            hits = (1 if c_ab == gold_role else 0) + (1 if c_ba == gold_role else 0)
            pair_acc = hits / 2.0
            pair_scores.append(pair_acc)
            stratum_scores[st_name].append(pair_acc)
            for tag in edit_tags:
                edit_tag_scores[tag].append(pair_acc)
            for ax_tag in hanshi_axes:
                hanshi_axis_all[ax_tag].append(pair_acc)
                if is_draw:
                    hanshi_axis_draw[ax_tag].append(pair_acc)
                else:
                    hanshi_axis_decided[ax_tag].append(pair_acc)

        is_draw_balanced = False
        if is_draw:
            draw_total += 1
            if (c_ab == "TIE" and c_ba == "TIE") or (
                c_ab in ("left", "right") and c_ba in ("left", "right") and c_ab != c_ba
            ):
                is_draw_balanced = True
                draw_balanced_hits += 1

        # Compute 3-axis score diff on error pairs (pair_acc < 1.0)
        if pair_acc is not None and pair_acc < 1.0:
            for order, r in (("AB", ab_row), ("BA", ba_row)):
                shown_a, shown_b = (a_role, b_role) if order == "AB" else (b_role, a_role)
                if gold_role == "TIE":
                    diff_sign_a, diff_sign_b = r["scores_A"], r["scores_B"]
                else:
                    diff_sign_a = r["scores_A"] if shown_a == gold_role else r["scores_B"]
                    diff_sign_b = r["scores_B"] if shown_a == gold_role else r["scores_A"]
                for ax in EVAL_AXES:
                    error_axis_diffs[ax].append(float(diff_sign_a[ax]) - float(diff_sign_b[ax]))

        per_pair_details.append(
            {
                "pair_id": pid,
                "record_id": meta["record_id"],
                "stratum": st_name,
                "gold_label": meta["gold_label"],
                "chosen_AB": c_ab,
                "chosen_BA": c_ba,
                "pair_accuracy": pair_acc,
                "draw_balanced": is_draw_balanced if is_draw else None,
            }
        )

    mean_or_none = lambda xs: (round(sum(xs) / len(xs), 6) if xs else None)
    non_tie_a_rate = round(non_tie_a_count / len(non_tie_judgments), 6) if non_tie_judgments else None

    separated_counts = {
        "overall_correct": overall_correct,
        "overall_total": total_judgments,
        "decisive_correct": decisive_correct,
        "decisive_total": decisive_total,
        "revision_correct": revision_correct,
        "revision_total": revision_total,
        "utaawase_decisive_correct": utaawase_decisive_correct,
        "utaawase_decisive_total": utaawase_decisive_total,
        "historical_tie_correct": historical_tie_correct,
        "historical_tie_total": historical_tie_total,
        "stable_historical_tie_pairs": stable_historical_tie_pairs,
        "total_tie_predictions": tie_count,
        "false_tie_predictions": false_tie_predictions,
        "revision_tie_predictions": revision_tie_predictions,
        "position_consistent_pairs": consistent_count,
        "position_consistency_total_pairs": consistency_denom,
        "non_tie_a_side_rate": non_tie_a_rate,
    }

    baseline_comparison: dict[str, Any] | None = None
    if baseline_rubric_version:
        base_diag_path = zones["PRIVATE_KEY"] / f"diagnosis_{baseline_rubric_version}_{split}.json"
        if not base_diag_path.is_file():
            raise ClassicalLoopGuardError(f"BASELINE_DIAGNOSIS_NOT_FOUND:{base_diag_path}")
        base_doc = json.loads(base_diag_path.read_text(encoding="utf-8"))
        if base_doc.get("split") != split:
            raise ClassicalLoopGuardError("BASELINE_SPLIT_MISMATCH")
        base_by_pid = {
            x["pair_id"]: x.get("pair_accuracy")
            for x in base_doc.get("per_pair_private", [])
            if isinstance(x, dict) and "pair_id" in x
        }
        n_improved = 0
        n_worsened = 0
        n_unchanged = 0
        for cur in per_pair_details:
            b_acc = base_by_pid.get(cur["pair_id"])
            c_acc = cur.get("pair_accuracy")
            if b_acc is None or c_acc is None:
                continue
            if c_acc > b_acc:
                n_improved += 1
            elif c_acc < b_acc:
                n_worsened += 1
            else:
                n_unchanged += 1
        base_counts = base_doc.get("separated_counts")
        if isinstance(base_counts, dict) and "overall_correct" in base_counts:
            base_overall_c = int(base_counts["overall_correct"])
            base_decisive_c = int(base_counts["decisive_correct"])
            base_tie_c = int(base_counts["historical_tie_correct"])
        else:
            # Fallback for legacy diagnosis JSONs lacking separated_counts: recompute directly from baseline eval_log
            base_eval_path = zones["PRIVATE_KEY"] / f"eval_log_{baseline_rubric_version}_{split}.jsonl"
            if not base_eval_path.is_file():
                raise ClassicalLoopGuardError(f"BASELINE_EVAL_LOG_NOT_FOUND:{base_eval_path}")
            base_eval_rows = _read_jsonl(base_eval_path)
            base_overall_c = 0
            base_decisive_c = 0
            base_tie_c = 0
            for brow in base_eval_rows:
                if brow.get("split") != split:
                    raise ClassicalLoopGuardError(
                        f"HOLDOUT_CONTAMINATION_GUARD: baseline eval_log has split={brow.get('split')!r}"
                    )
                bpid = brow["pair_id"]
                bmeta = target_entries.get(bpid)
                if bmeta is None:
                    raise ClassicalLoopGuardError(f"CROSS_SPLIT_PAIR_ID_DETECTED:{bpid}_not_in_{split}")
                bgold = _gold_winning_role(bmeta["gold_label"])
                bchosen = _resolve_chosen_role(
                    brow["preference"], brow["presentation_order"], bmeta["A_role"], bmeta["B_role"]
                )
                if bchosen == bgold:
                    base_overall_c += 1
                    if bmeta["stratum"] == "utaawase_draw":
                        base_tie_c += 1
                    else:
                        base_decisive_c += 1
        baseline_comparison = {
            "baseline_rubric_version": baseline_rubric_version,
            "n_changed_prototypes": n_improved + n_worsened,
            "n_improved_prototypes": n_improved,
            "n_worsened_prototypes": n_worsened,
            "n_unchanged_prototypes": n_unchanged,
            "delta_overall": overall_correct - base_overall_c,
            "delta_decisive": decisive_correct - base_decisive_c,
            "delta_tie": historical_tie_correct - base_tie_c,
        }

    train_go_nogo = (
        _evaluate_train_go_nogo_gates(separated_counts, baseline_comparison)
        if split == "train"
        else None
    )

    by_hanshi_axis_summary: dict[str, dict[str, Any]] = {}
    for ax_tag in sorted(hanshi_axis_all.keys()):
        by_hanshi_axis_summary[ax_tag] = {
            "n": len(hanshi_axis_all[ax_tag]),
            "accuracy": mean_or_none(hanshi_axis_all[ax_tag]),
            "decided_n": len(hanshi_axis_decided[ax_tag]),
            "decided_accuracy": mean_or_none(hanshi_axis_decided[ax_tag]),
            "draw_n": len(hanshi_axis_draw[ax_tag]),
            "draw_accuracy": mean_or_none(hanshi_axis_draw[ax_tag]),
        }

    diagnosis = {
        "experiment_id": EXPERIMENT_ID,
        "rubric_version": rubric_version,
        "split": split,
        "evaluated_pairs": len(per_pair_details),
        "valid_pairs": len(pair_scores),
        "overall_accuracy": mean_or_none(pair_scores),
        "draw_balanced_rate": (round(draw_balanced_hits / draw_total, 6) if draw_total else None),
        "position_consistency_rate": (round(consistent_count / consistency_denom, 6) if consistency_denom else None),
        "a_side_preference_rate": (round(a_side_count / total_judgments, 6) if total_judgments else None),
        "tie_rate": (round(tie_count / total_judgments, 6) if total_judgments else None),
        "unable_to_judge_rate": (round(unable_count / total_judgments, 6) if total_judgments else None),
        "separated_counts": separated_counts,
        "baseline_comparison": baseline_comparison,
        "train_go_nogo_gates": train_go_nogo,
        "stratum_accuracy": {
            st: {"n": len(stratum_scores[st]), "accuracy": mean_or_none(stratum_scores[st])}
            for st in STRATA_ORDER
        },
        "error_breakdown": {
            "by_edit_operation_tag": {
                k: {"n": len(v), "accuracy": mean_or_none(v)} for k, v in sorted(edit_tag_scores.items())
            },
            "by_hanshi_axis": by_hanshi_axis_summary,
            "error_pairs_mean_axis_diff_gold_minus_other": {
                ax: mean_or_none(error_axis_diffs[ax]) for ax in EVAL_AXES
            },
        },
        "per_pair_private": per_pair_details,
    }

    diag_path = zones["PRIVATE_KEY"] / f"diagnosis_{rubric_version}_{split}.json"
    _write_json_lf(diag_path, diagnosis)

    # Generate zero-leak public audit report (NO poem texts, NO author names, NO holdout data when split == 'train')
    md_lines = [
        f"# Layer 1 古典短詩・歌合 独立監査レポート（Rubric `{rubric_version}` / Split `{split}`）",
        "",
        "## 1. 全体指標 ＆ 分離件数指標",
        "",
        "| 指標 | 値 |",
        "| :--- | :---: |",
        f"| 評価ペア数（有効数） | {diagnosis['evaluated_pairs']} ({diagnosis['valid_pairs']}) |",
        f"| 全体正解率 | {diagnosis['overall_accuracy']} |",
        f"| `overall_correct` | {separated_counts['overall_correct']} / {separated_counts['overall_total']} |",
        f"| `decisive_correct` | {separated_counts['decisive_correct']} / {separated_counts['decisive_total']} |",
        f"| `revision_correct` | {separated_counts['revision_correct']} / {separated_counts['revision_total']} |",
        f"| `utaawase_decisive_correct` | {separated_counts['utaawase_decisive_correct']} / {separated_counts['utaawase_decisive_total']} |",
        f"| `historical_tie_correct` | {separated_counts['historical_tie_correct']} / {separated_counts['historical_tie_total']} |",
        f"| `stable_historical_tie_pairs` | {separated_counts['stable_historical_tie_pairs']} |",
        f"| `total_tie_predictions` | {separated_counts['total_tie_predictions']} |",
        f"| `false_tie_predictions` | {separated_counts['false_tie_predictions']} |",
        f"| `revision_tie_predictions` | {separated_counts['revision_tie_predictions']} |",
        f"| `position_consistent_pairs` | {separated_counts['position_consistent_pairs']} / {separated_counts['position_consistency_total_pairs']} |",
        f"| `non_tie_a_side_rate` | {separated_counts['non_tie_a_side_rate']} |",
        f"| 歌合・持 均衡率 (`draw_balanced_rate`) | {diagnosis['draw_balanced_rate']} |",
        f"| AB/BA 位置整合率 | {diagnosis['position_consistency_rate']} |",
        f"| A 側選好率（全判定） | {diagnosis['a_side_preference_rate']} |",
        f"| TIE 率 | {diagnosis['tie_rate']} |",
        f"| UNABLE_TO_JUDGE 率 | {diagnosis['unable_to_judge_rate']} |",
        "",
    ]

    if baseline_comparison is not None:
        md_lines.extend(
            [
                f"## 1b. ベースライン比較（vs `{baseline_comparison['baseline_rubric_version']}`）",
                "",
                "| 比較指標 | 値 |",
                "| :--- | :---: |",
                f"| `n_changed_prototypes` | {baseline_comparison['n_changed_prototypes']} |",
                f"| `n_improved_prototypes` | {baseline_comparison['n_improved_prototypes']} |",
                f"| `n_worsened_prototypes` | {baseline_comparison['n_worsened_prototypes']} |",
                f"| `n_unchanged_prototypes` | {baseline_comparison['n_unchanged_prototypes']} |",
                f"| `delta_overall` | {baseline_comparison['delta_overall']:+d} |",
                f"| `delta_decisive` | {baseline_comparison['delta_decisive']:+d} |",
                f"| `delta_tie` | {baseline_comparison['delta_tie']:+d} |",
                "",
            ]
        )

    if train_go_nogo is not None:
        md_lines.extend(
            [
                f"## 1c. 事前登録 Train Go/No-Go ゲート判定：**`{train_go_nogo['decision']}`**（{train_go_nogo['passed_count']} / {train_go_nogo['total_gates']} PASS）",
                "",
                "| Gate | 実測値 | 閾値 | 判定 |",
                "| :--- | :---: | :---: | :---: |",
            ]
        )
        for gname, ginfo in train_go_nogo["gates"].items():
            md_lines.append(
                f"| `{gname}` | {ginfo['value']} | `{ginfo['threshold']}` | {'PASS' if ginfo['passed'] else 'FAIL'} |"
            )
        md_lines.append("")

    md_lines.extend(
        [
            "## 2. 層別成績",
            "",
            "| 層 | ペア数 | 正解率 |",
            "| :--- | :---: | :---: |",
        ]
    )
    for st in STRATA_ORDER:
        info = diagnosis["stratum_accuracy"][st]
        md_lines.append(f"| `{st}` | {info['n']} | {info['accuracy']} |")

    md_lines.extend(
        [
            "",
            "## 3. 誤答ペア構造内訳（本文・作家名非掲載）",
            "",
            "### 編集操作タグ別 正答率",
            "| 編集操作タグ | 件数 | 正答率 |",
            "| :--- | :---: | :---: |",
        ]
    )
    for k, v in diagnosis["error_breakdown"]["by_edit_operation_tag"].items():
        md_lines.append(f"| `{k}` | {v['n']} | {v['accuracy']} |")

    md_lines.extend(
        [
            "",
            "### 判詞軸別 正答率（全体・決着限定・持）",
            "| 判詞軸 | 全体件数 | 全体正答率 | 決着件数 | 決着正答率 | 持件数 | 持正答率 |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for k, v in diagnosis["error_breakdown"]["by_hanshi_axis"].items():
        md_lines.append(
            f"| `{k}` | {v['n']} | {v['accuracy']} | {v['decided_n']} | {v['decided_accuracy']} | {v['draw_n']} | {v['draw_accuracy']} |"
        )

    md_lines.extend(
        [
            "",
            "### 誤答ペアにおける 3 軸スコア差平均（正解側 − 他方）",
            "| 評価軸 | 平均スコア差 |",
            "| :--- | :---: |",
        ]
    )
    for ax in EVAL_AXES:
        md_lines.append(
            f"| `{ax}` | {diagnosis['error_breakdown']['error_pairs_mean_axis_diff_gold_minus_other'][ax]} |"
        )
    md_lines.append("")

    report_md = "\n".join(md_lines)
    report_path = zones["PUBLIC_BLIND"] / f"audit_report_{rubric_version}_{split}.md"
    _write_text_lf(report_path, report_md)

    return {
        "status": "PASS",
        "mode": "diagnose",
        "rubric_version": rubric_version,
        "split": split,
        "diagnosis_path": str(diag_path),
        "audit_report_path": str(report_path),
        "overall_accuracy": diagnosis["overall_accuracy"],
        "draw_balanced_rate": diagnosis["draw_balanced_rate"],
        "position_consistency_rate": diagnosis["position_consistency_rate"],
        "separated_counts": separated_counts,
        "baseline_comparison": baseline_comparison,
        "train_go_nogo_decision": train_go_nogo["decision"] if train_go_nogo else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JCREATIVE_03 Classical Short-Poem Self-Improvement Loop")
    parser.add_argument("--mode", choices=("split", "eval", "diagnose"), required=True)
    parser.add_argument("--out-root", type=str, required=True)
    parser.add_argument("--inputs", nargs="*", default=[], help="Input JSON files for --mode split")
    parser.add_argument("--seed", type=int, default=20261231)
    parser.add_argument("--split", choices=("train", "holdout"), default="train")
    parser.add_argument("--rubric", type=str, default="")
    parser.add_argument("--rubric-version", type=str, default="v0")
    parser.add_argument("--baseline-rubric-version", type=str, default="")
    parser.add_argument("--model", type=str, default=DEFAULT_MODEL)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--max-tech-retries", type=int, default=HARD_MAX_TECH_RETRIES)
    parser.add_argument("--max-output-tokens", type=int, default=DEFAULT_MAX_OUTPUT_TOKENS)
    args = parser.parse_args(argv)

    out_root = pathlib.Path(args.out_root)
    if args.mode == "split":
        if not args.inputs:
            raise ClassicalLoopGuardError("--inputs is required for --mode split")
        res = run_mode_split([pathlib.Path(p) for p in args.inputs], out_root, seed=args.seed)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.mode == "eval":
        if not args.rubric:
            raise ClassicalLoopGuardError("--rubric is required for --mode eval")
        res = run_mode_eval(
            out_root=out_root,
            split=args.split,
            rubric_path=pathlib.Path(args.rubric),
            model=args.model,
            dry_run=args.dry_run,
            max_tech_retries=args.max_tech_retries,
            max_output_tokens=args.max_output_tokens,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.mode == "diagnose":
        res = run_mode_diagnose(
            out_root=out_root,
            rubric_version=args.rubric_version,
            split=args.split,
            baseline_rubric_version=args.baseline_rubric_version,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
