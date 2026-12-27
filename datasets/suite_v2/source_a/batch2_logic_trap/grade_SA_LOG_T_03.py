# grade_SA_LOG_T_03.py
import json

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"
REF = {"distances": [1, 6, 3, 6, 2], "path": "SBACDE"}
WEIGHTS = {"distances": 60, "path": 40}


def _unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def _reject(_):
    raise ValueError("invalid numeric representation")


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
        dists = data["distances"]
        if type(dists) is not list or len(dists) != 5 or not all(type(x) is int for x in dists):
            return 0
        path = data["path"]
        if type(path) is not str or len(path) < 2 or not all(c in "SABCDE" for c in path):
            return 0
        return sum(WEIGHTS[k] for k in REF if data[k] == REF[k])
    except (ValueError, TypeError, RecursionError, OverflowError):
        return 0
