# grade_SB_LOG_T_01.py
import json
from math import gcd


START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"

REF = {
    "likelihood": [[3, 10], [9, 28], [1, 4]],
    "posterior": [[42, 197], [135, 394], [175, 394]],
}

WEIGHTS = {
    "likelihood": 30,
    "posterior": 70,
}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _reject(value):
    raise ValueError("invalid numeric representation")


def _probability(q):
    return (
        type(q) is list
        and len(q) == 2
        and type(q[0]) is int
        and type(q[1]) is int
        and q[1] > 0
        and 0 <= q[0] <= q[1]
        and gcd(q[0], q[1]) == 1
    )


def _vector(value):
    return (
        type(value) is list
        and len(value) == 3
        and all(_probability(q) for q in value)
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

        if not all(_vector(data[key]) for key in REF):
            return 0

        return sum(
            WEIGHTS[key]
            for key in REF
            if data[key] == REF[key]
        )

    except (ValueError, TypeError, RecursionError, OverflowError):
        return 0
