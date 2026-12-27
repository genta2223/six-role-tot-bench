# grade_SA_STR_C_02.py
import json

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _reject(value):
    raise ValueError("invalid numeric representation")


def _extract_json(response_text: str):
    if type(response_text) is not str:
        return None
    if response_text.count(START) != 1 or response_text.count(END) != 1:
        return None
    left = response_text.index(START) + len(START)
    right = response_text.index(END)
    if left >= right:
        return None
    try:
        data = json.loads(
            response_text[left:right],
            object_pairs_hook=_unique,
            parse_constant=_reject,
            parse_float=_reject,
        )
    except (ValueError, TypeError, RecursionError, OverflowError):
        return None
    if type(data) is not dict:
        return None
    return data

REF = [1, 0, 1, 0, 1, 1, 0, 1]


def grade(response_text: str) -> int:
    data = _extract_json(response_text)
    if data is None or data.keys() != {"accepted"}:
        return 0
    acc = data["accepted"]
    if type(acc) is not list or len(acc) != 8:
        return 0
    if not all(type(v) is int and v in (0, 1) for v in acc):
        return 0
    score = 0
    if acc[:4] == REF[:4]:
        score += 50
    if acc[4:] == REF[4:]:
        score += 50
    return score
