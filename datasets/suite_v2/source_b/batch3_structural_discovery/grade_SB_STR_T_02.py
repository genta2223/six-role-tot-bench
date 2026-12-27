# grade_SB_STR_T_02.py
import json

_START = "<<<FINAL_SUBMISSION>>>"
_END = "<<<END_FINAL_SUBMISSION>>>"
_REF = {'base': 12, 'main': [3, -2, 5, 4], 'pair': [6, 0, 0, 0, 0, -3], 'prediction': [24, 21, 16, 25]}
_POINTS = {'base': 10, 'main': 20, 'pair': 30, 'prediction': [10, 10, 10, 10]}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _reject(token):
    raise ValueError("invalid number")


def _ints(values, size):
    return (type(values) is list and len(values) == size
            and all(type(v) is int for v in values))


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
            type(d["base"]) is int
            and _ints(d["main"], 4)
            and _ints(d["pair"], 6)
            and sum(v != 0 for v in d["pair"]) <= 2
            and _ints(d["prediction"], 4)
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
