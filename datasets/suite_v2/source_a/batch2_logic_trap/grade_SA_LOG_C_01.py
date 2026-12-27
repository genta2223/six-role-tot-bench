# grade_SA_LOG_C_01.py
import json

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"
REF = {"total_weight": 20, "edges": ["A-B", "B-C", "C-D", "D-E", "E-F"]}
WEIGHTS = {"total_weight": 40, "edges": 60}


def _unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def _reject(_):
    raise ValueError("invalid numeric representation")


def _valid_edge(e):
    return (
        type(e) is str
        and len(e) == 3
        and e[1] == "-"
        and e[0] in "ABCDEF"
        and e[2] in "ABCDEF"
        and e[0] < e[2]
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
        if type(data["total_weight"]) is not int or data["total_weight"] <= 0:
            return 0
        edges = data["edges"]
        if (
            type(edges) is not list
            or len(edges) != 5
            or not all(_valid_edge(e) for e in edges)
            or edges != sorted(set(edges))
        ):
            return 0
        return sum(WEIGHTS[k] for k in REF if data[k] == REF[k])
    except (ValueError, TypeError, RecursionError, OverflowError):
        return 0
