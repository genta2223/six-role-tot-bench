# grade_SC_STR_T_01.py
import json
import re

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"
FENCE_RE = re.compile(r"(?m)^\s*(?:```|~~~)")
REF = {"C": 25, "y_list": [0]}
POINTS = {"C": 50, "y_list": 50}


def _reject(_):
    raise ValueError("disallowed numeric representation")


def _unique(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError("duplicate key")
        obj[k] = v
    return obj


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
        obj = json.loads(
            body,
            object_pairs_hook=_unique,
            parse_float=_reject,
            parse_constant=_reject,
        )
        if type(obj) is not dict or obj.keys() != REF.keys():
            return 0
        # Phase 1: strict domain & format validation on ALL fields before awarding any points
        if type(obj["C"]) is not int or obj["C"] <= 0:
            return 0
        yl = obj["y_list"]
        if type(yl) is not list or len(yl) == 0 or not all(type(v) is int for v in yl):
            return 0
        if yl != sorted(yl):
            return 0
        # Phase 2: score
        score = 0
        for k, pts in POINTS.items():
            if obj[k] == REF[k]:
                score += pts
        return score
    except (ValueError, TypeError, RecursionError, OverflowError):
        return 0
