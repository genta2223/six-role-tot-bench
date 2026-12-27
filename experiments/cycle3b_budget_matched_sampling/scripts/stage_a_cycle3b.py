#!/usr/bin/env python3
"""Cycle 3B Stage A: Strictly label-free normalization and majority-vote selector for COT_LOW_CAP_3.

Strict Leakage Separation:
- Reads ONLY cycle3b_generations_120.jsonl.
- NEVER imports, loads, or references any evaluation outcomes or verification scripts.

Scientific Guards:
- AST assert == 0
- Deterministic a priori normalization (JSON key-sort + Decimal normalization; whitespace normalization for text)
- Lightweight implementation tasks marked vote_eligible=False (Oracle-only)
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple


START_TAG = "<<<FINAL_SUBMISSION>>>"
END_TAG = "<<<END_FINAL_SUBMISSION>>>"
IMPL_CATEGORY = "lightweight_implementation"
ARM_COT_LOW = "COT_LOW_CAP_3"


def extract_submission_body(raw_text: str) -> Tuple[Optional[str], bool]:
    if not isinstance(raw_text, str):
        return None, False
    if raw_text.count(START_TAG) != 1 or raw_text.count(END_TAG) != 1:
        return None, False
    s_idx = raw_text.index(START_TAG)
    e_idx = raw_text.index(END_TAG)
    if e_idx < s_idx:
        return None, False
    body = raw_text[s_idx + len(START_TAG):e_idx].strip()
    if not body:
        return None, False
    return body, True


def _normalize_decimal(d: Decimal) -> str:
    if not d.is_finite():
        return str(d)
    if d == 0:
        return "0"
    norm = d.normalize()
    sign, digits, exp = norm.as_tuple()
    if exp >= 0:
        num_str = "".join(str(x) for x in digits) + ("0" * exp)
    else:
        raw_digits = "".join(str(x) for x in digits)
        pos = len(raw_digits) + exp
        if pos > 0:
            num_str = raw_digits[:pos] + "." + raw_digits[pos:]
        else:
            num_str = "0." + ("0" * (-pos)) + raw_digits
        num_str = num_str.rstrip("0").rstrip(".")
    return ("-" if sign else "") + num_str


def _normalize_json_value(val: Any) -> Any:
    if isinstance(val, bool) or val is None:
        return val
    if isinstance(val, Decimal):
        return {"__num__": _normalize_decimal(val)}
    if isinstance(val, int):
        return {"__num__": str(val)}
    if isinstance(val, float):
        try:
            return {"__num__": _normalize_decimal(Decimal(str(val)))}
        except InvalidOperation:
            return {"__num__": str(val)}
    if isinstance(val, str):
        return re.sub(r"\s+", " ", val.strip())
    if isinstance(val, list):
        return [_normalize_json_value(item) for item in val]
    if isinstance(val, dict):
        return {str(k).strip(): _normalize_json_value(v) for k, v in sorted(val.items(), key=lambda kv: str(kv[0]).strip())}
    return str(val)


def normalize_submission(raw_text: str, rep_id: int, status: str) -> Dict[str, Any]:
    if status != "OK":
        return {
            "is_valid": False,
            "parse_kind": "api_error",
            "norm_key_distinct_invalid": f"API_ERR_{rep_id}",
        }
    body, ok = extract_submission_body(raw_text)
    if not ok or body is None:
        return {
            "is_valid": False,
            "parse_kind": "invalid",
            "norm_key_distinct_invalid": f"INVALID_{rep_id}",
        }
    try:
        parsed = json.loads(body, parse_float=Decimal, parse_int=Decimal)
        norm_obj = _normalize_json_value(parsed)
        canonical = json.dumps(norm_obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return {
            "is_valid": True,
            "parse_kind": "json",
            "norm_key_distinct_invalid": f"JSON:{canonical}",
        }
    except Exception:
        cleaned = re.sub(r"\s+", " ", body.strip())
        return {
            "is_valid": True,
            "parse_kind": "text",
            "norm_key_distinct_invalid": f"TEXT:{cleaned}",
        }


def resolve_vote_triple(rep_to_key: Mapping[int, str]) -> Dict[str, Any]:
    reps = sorted(rep_to_key.keys())
    if reps != [1, 2, 3]:
        raise ValueError(f"Expected reps [1, 2, 3], got {reps}.")
    counts = Counter(rep_to_key[r] for r in reps)
    top_key, top_count = counts.most_common(1)[0]
    if top_count == 3:
        return {"pattern": "AAA", "selected_reps": [1, 2, 3], "majority_reps": [1, 2, 3], "minority_reps": []}
    if top_count == 2:
        maj = [r for r in reps if rep_to_key[r] == top_key]
        mn = [r for r in reps if rep_to_key[r] != top_key]
        return {"pattern": "AAB", "selected_reps": maj, "majority_reps": maj, "minority_reps": mn}
    return {"pattern": "ABC", "selected_reps": [1, 2, 3], "majority_reps": [], "minority_reps": []}


def run_stage_a_cycle3b(generations_path: Path, out_path: Path) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    for raw in generations_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line:
            rows.append(json.loads(line))
    if len(rows) != 120:
        raise ValueError(f"Expected 120 generation rows, got {len(rows)}.")

    low_by_task: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        if row.get("arm") == ARM_COT_LOW:
            low_by_task.setdefault(str(row["task_id"]), []).append(row)

    selections: List[Dict[str, Any]] = []
    pat_counts: Counter[str] = Counter()
    for tid, t_rows in sorted(low_by_task.items()):
        if len(t_rows) != 3:
            raise ValueError(f"Expected 3 COT_LOW_CAP_3 reps for {tid}, got {len(t_rows)}.")
        t_rows.sort(key=lambda r: int(r["rep_id"]))
        cat = str(t_rows[0]["category"])
        vote_eligible = (cat != IMPL_CATEGORY)
        rep_keys: Dict[int, str] = {}
        rep_meta: Dict[str, Any] = {}
        for r in t_rows:
            rep = int(r["rep_id"])
            if vote_eligible:
                norm = normalize_submission(str(r.get("raw_text", "")), rep, str(r.get("status", "OK")))
                rep_keys[rep] = norm["norm_key_distinct_invalid"]
                rep_meta[str(rep)] = norm
            else:
                rep_meta[str(rep)] = {"parse_kind": "code_oracle_only"}

        vote_res = resolve_vote_triple(rep_keys) if vote_eligible else None
        if vote_res is not None:
            pat_counts[vote_res["pattern"]] += 1

        selections.append(
            {
                "task_id": tid,
                "category": cat,
                "is_clean_control": bool(t_rows[0]["is_clean_control"]),
                "author_source": str(t_rows[0]["author_source"]),
                "vote_eligible": vote_eligible,
                "reps": rep_meta,
                "vote_distinct_invalid": vote_res,
            }
        )

    payload = {
        "schema_version": "1.0.0",
        "stage": "CYCLE_3B_STAGE_A_LABEL_FREE_SELECTION",
        "total_tasks": len(selections),
        "vote_eligible_tasks": sum(1 for x in selections if x["vote_eligible"]),
        "oracle_only_tasks": sum(1 for x in selections if not x["vote_eligible"]),
        "pattern_counts": dict(sorted(pat_counts.items())),
        "selections": selections,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return payload
