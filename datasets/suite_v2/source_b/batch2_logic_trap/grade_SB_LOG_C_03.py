# grade_SB_LOG_C_03.py
import json
from math import gcd


START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"

REF = {
    "area": [77, 2],
    "x": [893, 231],
    "y": [680, 231],
    "side": "NEG",
}

WEIGHTS = {
    "area": 25,
    "x": 25,
    "y": 25,
    "side": 25,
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


def _fraction(value):
    return (
        type(value) is list
        and len(value) == 2
        and type(value[0]) is int
        and type(value[1]) is int
        and value[1] > 0
        and gcd(value[0], value[1]) == 1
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

        if not all(_fraction(data[key]) for key in ("area", "x", "y")):
            return 0

        if data["area"][0] <= 0:
            return 0

        if (
            type(data["side"]) is not str
            or data["side"] not in ("POS", "ON", "NEG")
        ):
            return 0

        return sum(
            WEIGHTS[key]
            for key in REF
            if data[key] == REF[key]
        )

    except (ValueError, TypeError, RecursionError, OverflowError):
        return 0
