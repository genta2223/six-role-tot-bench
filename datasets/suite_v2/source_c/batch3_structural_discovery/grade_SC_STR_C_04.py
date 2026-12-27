# grade_SC_STR_C_04.py
import json
import math

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"
RULES = {'n': ('int', 5, 25), 'p': ('frac', [3, 5], 25), 'prob': ('frac', [243, 3125], 50)}


def _reject(_):
    raise ValueError("disallowed numeric representation")


def _unique(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError("duplicate key")
        obj[k] = v
    return obj


def _valid_frac(val) -> bool:
    return (
        type(val) is list
        and len(val) == 2
        and type(val[0]) is int
        and type(val[1]) is int
        and val[1] > 0
        and math.gcd(abs(val[0]), val[1]) == 1
    )


def grade(response_text: str) -> int:
    if type(response_text) is not str:
        return 0
    if response_text.count(START) != 1 or response_text.count(END) != 1:
        return 0
    left = response_text.index(START) + len(START)
    right = response_text.index(END)
    if left >= right:
        return 0
    try:
        obj = json.loads(
            response_text[left:right],
            object_pairs_hook=_unique,
            parse_float=_reject,
            parse_constant=_reject,
        )
        if type(obj) is not dict or obj.keys() != RULES.keys():
            return 0
        # Phase 1: Validate all field types/formats strictly before awarding any points
        for key, (kind, _, _) in RULES.items():
            val = obj[key]
            if kind == "int":
                if type(val) is not int:
                    return 0
            elif kind == "frac":
                if not _valid_frac(val):
                    return 0
            else:
                return 0
        # Phase 2: Score
        score = 0
        for key, (_, target, pts) in RULES.items():
            if obj[key] == target:
                score += pts
        return score
    except (ValueError, TypeError, RecursionError, OverflowError):
        return 0
