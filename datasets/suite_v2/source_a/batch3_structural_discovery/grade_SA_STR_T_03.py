# grade_SA_STR_T_03.py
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

REF = ['ABAABB', 'CBBABB', 'BCBABC']
WEIGHTS = (34, 33, 33)
VALID_CHARS = {"A", "B", "C"}


def grade(response_text: str) -> int:
    data = _extract_json(response_text)
    if data is None or data.keys() != {"predictions"}:
        return 0
    preds = data["predictions"]
    if type(preds) is not list or len(preds) != 3:
        return 0
    for item in preds:
        if type(item) is not str or len(item) == 0:
            return 0
        if not all(ch in VALID_CHARS for ch in item):
            return 0
    return sum(WEIGHTS[i] for i in range(3) if preds[i] == REF[i])
