# grade_SB_LOG_C_02.py
import json


START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"

REF = {
    "time": 16,
    "slack": [0, 2, 0, 2, 3, 0, 3, 0],
    "path": "ACFH",
}

WEIGHTS = {
    "time": 30,
    "slack": 40,
    "path": 30,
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


def _path(value):
    return (
        type(value) is str
        and len(value) == 4
        and all(c in "ABCDEFGH" for c in value)
        and len(set(value)) == 4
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

        if not _nonnegative_int(data["time"]):
            return 0

        slack = data["slack"]

        if (
            type(slack) is not list
            or len(slack) != 8
            or not all(_nonnegative_int(x) for x in slack)
        ):
            return 0

        if not _path(data["path"]):
            return 0

        return sum(
            WEIGHTS[key]
            for key in REF
            if data[key] == REF[key]
        )

    except (ValueError, TypeError, RecursionError, OverflowError):
        return 0
