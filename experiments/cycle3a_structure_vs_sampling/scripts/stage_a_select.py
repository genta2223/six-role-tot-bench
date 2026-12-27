#!/usr/bin/env python3
"""Task 3 (Stage A): Label-free response normalization and majority-vote selector.

Strict Leakage Separation:
- Reads ONLY cycle2b_generations_432.jsonl.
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


EXP_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = EXP_ROOT.parent.parent

GENERATIONS_PATH = (
    REPO_ROOT
    / "results"
    / "cycle2b_gemini-3_5-flash-lite"
    / "production"
    / "cycle2b_generations_432.jsonl"
)
OUT_SELECTIONS_PATH = EXP_ROOT / "results" / "stage_a_selections.json"

START_TAG = "<<<FINAL_SUBMISSION>>>"
END_TAG = "<<<END_FINAL_SUBMISSION>>>"
IMPL_CATEGORY = "lightweight_implementation"


def extract_submission_body(raw_text: str) -> Tuple[Optional[str], bool]:
    """Extract submission text between a single strict start/end tag pair."""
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


def normalize_submission(raw_text: str, rep: int) -> Dict[str, Any]:
    """Deterministically normalize a single response without using any ground truth."""
    body, ok = extract_submission_body(raw_text)
    if not ok or body is None:
        return {
            "is_valid": False,
            "parse_kind": "invalid",
            "norm_key_distinct_invalid": f"INVALID_{rep}",
            "norm_key_pooled_invalid": "INVALID_POOLED",
        }

    try:
        parsed = json.loads(body, parse_float=Decimal, parse_int=Decimal)
        norm_obj = _normalize_json_value(parsed)
        canonical = json.dumps(norm_obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return {
            "is_valid": True,
            "parse_kind": "json",
            "norm_key_distinct_invalid": f"JSON:{canonical}",
            "norm_key_pooled_invalid": f"JSON:{canonical}",
        }
    except Exception:
        cleaned_text = re.sub(r"\s+", " ", body.strip())
        return {
            "is_valid": True,
            "parse_kind": "text",
            "norm_key_distinct_invalid": f"TEXT:{cleaned_text}",
            "norm_key_pooled_invalid": f"TEXT:{cleaned_text}",
        }


def resolve_vote_triple(rep_to_key: Mapping[int, str]) -> Dict[str, Any]:
    """Classify a 3-rep triple into AAA / AAB / ABC and identify selected equivalence class."""
    reps = sorted(rep_to_key.keys())
    if reps != [1, 2, 3]:
        raise ValueError(f"Expected reps [1, 2, 3], got {reps}.")

    counts = Counter(rep_to_key[r] for r in reps)
    most_common = counts.most_common()
    top_key, top_count = most_common[0]

    if top_count == 3:
        return {
            "pattern": "AAA",
            "selected_reps": [1, 2, 3],
            "majority_reps": [1, 2, 3],
            "minority_reps": [],
            "selected_key": top_key,
        }
    if top_count == 2:
        maj_reps = [r for r in reps if rep_to_key[r] == top_key]
        min_reps = [r for r in reps if rep_to_key[r] != top_key]
        return {
            "pattern": "AAB",
            "selected_reps": maj_reps,
            "majority_reps": maj_reps,
            "minority_reps": min_reps,
            "selected_key": top_key,
        }
    return {
        "pattern": "ABC",
        "selected_reps": [1, 2, 3],
        "majority_reps": [],
        "minority_reps": [],
        "selected_key": None,
    }


def run_stage_a(generations_path: Path = GENERATIONS_PATH, out_path: Path = OUT_SELECTIONS_PATH) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    for raw in generations_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line:
            rows.append(json.loads(line))
    if len(rows) != 432:
        raise ValueError(f"Expected 432 generation rows, got {len(rows)}.")

    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for row in rows:
        key = (str(row["task_id"]), str(row["group"]))
        grouped.setdefault(key, []).append(row)

    selections: List[Dict[str, Any]] = []
    pattern_summary_distinct: Dict[str, Counter[str]] = {}
    pattern_summary_pooled: Dict[str, Counter[str]] = {}

    for (tid, grp), group_rows in sorted(grouped.items()):
        if len(group_rows) != 3:
            raise ValueError(f"Expected 3 reps for ({tid}, {grp}), got {len(group_rows)}.")
        group_rows.sort(key=lambda r: int(r["rep"]))
        cat = str(group_rows[0]["category"])
        is_clean = bool(group_rows[0]["is_clean_control"])
        author_source = str(group_rows[0]["author_source"])
        vote_eligible = (cat != IMPL_CATEGORY)

        rep_details: Dict[str, Dict[str, Any]] = {}
        keys_distinct: Dict[int, str] = {}
        keys_pooled: Dict[int, str] = {}
        valid_reps: List[int] = []

        for r in group_rows:
            rep = int(r["rep"])
            if vote_eligible:
                norm = normalize_submission(str(r.get("raw_text", "")), rep)
                keys_distinct[rep] = norm["norm_key_distinct_invalid"]
                keys_pooled[rep] = norm["norm_key_pooled_invalid"]
                if norm["is_valid"]:
                    valid_reps.append(rep)
                rep_details[str(rep)] = {
                    "slot_idx": int(r["slot_idx"]),
                    "is_valid": norm["is_valid"],
                    "parse_kind": norm["parse_kind"],
                    "norm_key_distinct_invalid": norm["norm_key_distinct_invalid"],
                    "norm_key_pooled_invalid": norm["norm_key_pooled_invalid"],
                }
            else:
                _, ok = extract_submission_body(str(r.get("raw_text", "")))
                if ok:
                    valid_reps.append(rep)
                rep_details[str(rep)] = {
                    "slot_idx": int(r["slot_idx"]),
                    "is_valid": ok,
                    "parse_kind": "code_oracle_only",
                    "norm_key_distinct_invalid": None,
                    "norm_key_pooled_invalid": None,
                }

        entry: Dict[str, Any] = {
            "task_id": tid,
            "group": grp,
            "category": cat,
            "is_clean_control": is_clean,
            "author_source": author_source,
            "vote_eligible": vote_eligible,
            "valid_rep_count": len(valid_reps),
            "valid_reps": valid_reps,
            "reps": rep_details,
        }

        if vote_eligible:
            vote_distinct = resolve_vote_triple(keys_distinct)
            vote_pooled = resolve_vote_triple(keys_pooled)
            entry["vote_distinct_invalid"] = vote_distinct
            entry["vote_pooled_invalid"] = vote_pooled
            pattern_summary_distinct.setdefault(grp, Counter())[vote_distinct["pattern"]] += 1
            pattern_summary_pooled.setdefault(grp, Counter())[vote_pooled["pattern"]] += 1
        else:
            entry["vote_distinct_invalid"] = None
            entry["vote_pooled_invalid"] = None

        selections.append(entry)

    payload = {
        "schema_version": "1.0.0",
        "stage": "STAGE_A_LABEL_FREE_SELECTION",
        "total_task_group_triples": len(selections),
        "vote_eligible_triples": sum(1 for x in selections if x["vote_eligible"]),
        "oracle_only_triples": sum(1 for x in selections if not x["vote_eligible"]),
        "pattern_counts_distinct_invalid": {g: dict(sorted(c.items())) for g, c in sorted(pattern_summary_distinct.items())},
        "pattern_counts_pooled_invalid": {g: dict(sorted(c.items())) for g, c in sorted(pattern_summary_pooled.items())},
        "selections": selections,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return payload


def main() -> int:
    res = run_stage_a()
    print(
        json.dumps(
            {
                "stage": res["stage"],
                "total_task_group_triples": res["total_task_group_triples"],
                "vote_eligible_triples": res["vote_eligible_triples"],
                "oracle_only_triples": res["oracle_only_triples"],
                "pattern_counts_distinct_invalid": res["pattern_counts_distinct_invalid"],
                "pattern_counts_pooled_invalid": res["pattern_counts_pooled_invalid"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
