# grade_SA_LOG_C_03.py
import json

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"
REF = {"max_flow": 15, "s_side": ["A", "B", "S"], "cut_edges": ["A->C", "A->D", "B->D"]}
WEIGHTS = {"max_flow": 40, "s_side": 30, "cut_edges": 30}
VALID_V = {"S", "A", "B", "C", "D", "T"}


def _unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def _reject(_):
    raise ValueError("invalid numeric representation")


def _valid_dir_edge(e):
    return (
        type(e) is str
        and len(e) == 4
        and e[1:3] == "->"
        and e[0] in VALID_V
        and e[3] in VALID_V
        and e[0] != e[3]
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
        if type(data["max_flow"]) is not int or data["max_flow"] < 0:
            return 0
        s_side = data["s_side"]
        if (
            type(s_side) is not list
            or len(s_side) == 0
            or not all(type(v) is str and v in VALID_V for v in s_side)
            or s_side != sorted(set(s_side))
        ):
            return 0
        cut_edges = data["cut_edges"]
        if (
            type(cut_edges) is not list
            or len(cut_edges) == 0
            or not all(_valid_dir_edge(e) for e in cut_edges)
            or cut_edges != sorted(set(cut_edges))
        ):
            return 0
        return sum(WEIGHTS[k] for k in REF if data[k] == REF[k])
    except (ValueError, TypeError, RecursionError, OverflowError):
        return 0
