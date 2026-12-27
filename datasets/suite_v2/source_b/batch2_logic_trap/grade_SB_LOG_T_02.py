# grade_SB_LOG_T_02.py
import json


START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"

REF = {
    "fixed": 4,
    "actions": "0110",
    "adaptive": 7,
    "by_state": ["1001", "0100", "1000", "0011"],
}

WEIGHTS = {
    "fixed": 25,
    "actions": 25,
    "adaptive": 25,
    "by_state": 25,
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


def _mask(value):
    return (
        type(value) is str
        and len(value) == 4
        and all(c in "01" for c in value)
        and "1" in value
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

        if type(data["fixed"]) is not int:
            return 0

        if type(data["adaptive"]) is not int:
            return 0

        if not _mask(data["actions"]):
            return 0

        states = data["by_state"]

        if (
            type(states) is not list
            or len(states) != 4
            or not all(_mask(value) for value in states)
        ):
            return 0

        return sum(
            WEIGHTS[key]
            for key in REF
            if data[key] == REF[key]
        )

    except (ValueError, TypeError, RecursionError, OverflowError):
        return 0
