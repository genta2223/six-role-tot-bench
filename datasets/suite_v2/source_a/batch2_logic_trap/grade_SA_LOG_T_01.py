# grade_SA_LOG_T_01.py
import json
from math import gcd

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"
REF = {"single_win": [[5, 9], [5, 9], [5, 9]], "double_win": [[37, 81], [13, 27], [13, 27]]}
WEIGHTS = {"single_win": 40, "double_win": 60}


def _unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def _reject(_):
    raise ValueError("invalid numeric representation")


def _prob(q):
    return (
        type(q) is list
        and len(q) == 2
        and type(q[0]) is int
        and type(q[1]) is int
        and q[1] > 0
        and 0 <= q[0] <= q[1]
        and gcd(q[0], q[1]) == 1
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
        data = json.loads(
            response_text[left:right],
            object_pairs_hook=_unique,
            parse_constant=_reject,
            parse_float=_reject,
        )
        if type(data) is not dict or data.keys() != REF.keys():
            return 0
        for key in REF:
            vec = data[key]
            if type(vec) is not list or len(vec) != 3 or not all(_prob(q) for q in vec):
                return 0
        return sum(WEIGHTS[k] for k in REF if data[k] == REF[k])
    except (ValueError, TypeError, RecursionError, OverflowError):
        return 0
