# grade_SB_LOG_C_01.py
import json


START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"

REF = {
    "count": 18,
    "maximum": 53,
    "solution": [7, 6, 1, 0],
}

WEIGHTS = {
    "count": 40,
    "maximum": 30,
    "solution": 30,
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


def _nonnegative_int(value):
    return type(value) is int and value >= 0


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

        if not _nonnegative_int(data["count"]):
            return 0

        if not _nonnegative_int(data["maximum"]):
            return 0

        solution = data["solution"]

        if (
            type(solution) is not list
            or len(solution) != 4
            or not all(_nonnegative_int(x) for x in solution)
        ):
            return 0

        return sum(
            WEIGHTS[key]
            for key in REF
            if data[key] == REF[key]
        )

    except (ValueError, TypeError, RecursionError, OverflowError):
        return 0
