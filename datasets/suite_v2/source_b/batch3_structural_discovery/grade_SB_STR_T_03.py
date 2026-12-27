# grade_SB_STR_T_03.py
import json

_START = "<<<FINAL_SUBMISSION>>>"
_END = "<<<END_FINAL_SUBMISSION>>>"
_REF = {'neighbors': 'CROSS', 'rule': 'TWO', 'boundary': 'WRAP', 'grid': ['00010', '10100', '10011', '00101', '01101']}
_POINTS = {'neighbors': 15, 'rule': 15, 'boundary': 20, 'grid': [10, 10, 10, 10, 10]}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _reject(token):
    raise ValueError("invalid number")


def grade(response_text: str) -> int:
    s = response_text
    if type(s) is not str or s.count(_START) != 1 or s.count(_END) != 1:
        return 0
    left = s.index(_START) + len(_START)
    right = s.index(_END)
    if left >= right:
        return 0
    try:
        d = json.loads(s[left:right], object_pairs_hook=_unique,
                       parse_float=_reject, parse_constant=_reject)
        if type(d) is not dict or d.keys() != _REF.keys():
            return 0
        if not (
            d["neighbors"] in ("CROSS", "DIAG", "ALL")
            and d["rule"] in ("TWO", "GE3", "ODD")
            and d["boundary"] in ("ZERO", "WRAP")
            and type(d["grid"]) is list
            and len(d["grid"]) == 5
            and all(type(r) is str and len(r) == 5 and set(r) <= set("01") for r in d["grid"])
        ):
            return 0

        score = 0
        for key, points in _POINTS.items():
            if type(points) is int:
                if d[key] == _REF[key]:
                    score += points
            else:
                for value, target, weight in zip(d[key], _REF[key], points):
                    if value == target:
                        score += weight
        return score
    except (ValueError, TypeError, OverflowError, RecursionError):
        return 0
