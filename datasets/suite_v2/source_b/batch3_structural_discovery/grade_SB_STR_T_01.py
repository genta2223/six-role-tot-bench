# grade_SB_STR_T_01.py
import json

_START = "<<<FINAL_SUBMISSION>>>"
_END = "<<<END_FINAL_SUBMISSION>>>"
_REF = {'low': 3, 'high': 7, 'output': '11001111001000'}
_POINTS = {'low': 20, 'high': 20, 'output': 60}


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
            type(d["low"]) is int
            and type(d["high"]) is int
            and 0 <= d["low"] < d["high"] <= 10
            and type(d["output"]) is str
            and len(d["output"]) == 14
            and set(d["output"]) <= set("01")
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
