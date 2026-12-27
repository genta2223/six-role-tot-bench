# grade_SA_STR_T_02.py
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
    "knot_x": 4,
    "knot_y": 15,
    "slopes": [3, -2],
    "predictions": [-12, 15, -7],
}
WEIGHTS = {"knot_x": 20, "knot_y": 20, "slopes": 20, "predictions": 40}


def grade(response_text: str) -> int:
    data = _extract_json(response_text)
    if data is None or data.keys() != REF.keys():
        return 0
    if type(data["knot_x"]) is not int or type(data["knot_y"]) is not int:
        return 0
    slopes = data["slopes"]
    if type(slopes) is not list or len(slopes) != 2 or not all(type(v) is int for v in slopes):
        return 0
    preds = data["predictions"]
    if type(preds) is not list or len(preds) != 3 or not all(type(v) is int for v in preds):
        return 0
    return sum(WEIGHTS[k] for k in REF if data[k] == REF[k])
