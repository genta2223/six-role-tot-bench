# grade_SA_STR_T_01.py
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

REF = {
    "preperiod": 3,
    "period": 5,
    "predictions": [6, 0, 1],
}
WEIGHTS = {"preperiod": 25, "period": 25, "predictions": 50}


def grade(response_text: str) -> int:
    data = _extract_json(response_text)
    if data is None or data.keys() != REF.keys():
        return 0
    if type(data["preperiod"]) is not int or data["preperiod"] < 0:
        return 0
    if type(data["period"]) is not int or data["period"] < 1:
        return 0
    preds = data["predictions"]
    if type(preds) is not list or len(preds) != 3:
        return 0
    if not all(type(v) is int for v in preds):
        return 0
    return sum(WEIGHTS[k] for k in REF if data[k] == REF[k])
