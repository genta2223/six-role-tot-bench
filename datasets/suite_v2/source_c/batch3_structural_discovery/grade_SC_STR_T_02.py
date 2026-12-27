# grade_SC_STR_T_02.py
import json
import math
import re

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"
FENCE_RE = re.compile(r"(?m)^\s*(?:```|~~~)")
SCHEMA = {'k_frac': 'fraction', 'predicted_v': 'fraction'}
EXPECTED = {'k_frac': [3, 4], 'predicted_v': [729, 4]}
RUBRIC = {'k_frac': 50, 'predicted_v': 50}


def _unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def _reject(_):
    raise ValueError("disallowed numeric representation")


def _valid_type(val, kind) -> bool:
    if kind == "int":
        return type(val) is int
    if kind == "fraction":
        return (
            type(val) is list
            and len(val) == 2
            and type(val[0]) is int
            and type(val[1]) is int
            and val[1] > 0
            and math.gcd(abs(val[0]), val[1]) == 1
        )
    return False


def grade(response_text: str) -> int:
    if type(response_text) is not str:
        return 0
    if response_text.count(START) != 1 or response_text.count(END) != 1:
        return 0
    left = response_text.index(START) + len(START)
    right = response_text.index(END)
    if left >= right:
        return 0
    body = response_text[left:right].strip()
    if not body or FENCE_RE.search(body):
        return 0
    try:
        data = json.loads(
            body,
            object_pairs_hook=_unique,
            parse_float=_reject,
            parse_constant=_reject,
        )
        if type(data) is not dict or data.keys() != SCHEMA.keys():
            return 0
        # Phase 1: strict type validation on ALL fields before awarding any points
        for k, kind in SCHEMA.items():
            if not _valid_type(data[k], kind):
                return 0
        # Phase 2: score
        score = 0
        for k, pts in RUBRIC.items():
            if data[k] == EXPECTED[k]:
                score += pts
        return score
    except (ValueError, TypeError, RecursionError, OverflowError):
        return 0
