# grade_SA_EMP_C_01.py
import json
from decimal import Decimal

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"
RULES = {
    'ssb': ('104', 20),
    'ssw': ('34', 20),
    'msb': ('52', 15),
    'msw': ('3.7778', 15),
    'f_stat': ('13.7647', 30),
}


def _reject(_):
    raise ValueError("non-finite constant")


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def grade(response_text: str) -> int:
    if type(response_text) is not str:
        return 0
    if response_text.count(START) != 1 or response_text.count(END) != 1:
        return 0
    _, _, tail = response_text.partition(START)
    body, found, _ = tail.partition(END)
    if not found:
        return 0
    try:
        obj = json.loads(
            body,
            object_pairs_hook=_unique,
            parse_int=Decimal,
            parse_float=Decimal,
            parse_constant=_reject,
        )
        if type(obj) is not dict or obj.keys() != RULES.keys():
            return 0
        score = 0
        for key, (target, points) in RULES.items():
            val = obj[key]
            if type(val) is not Decimal or not val.is_finite():
                return 0
            if val == Decimal(target):
                score += points
        return score
    except (ValueError, ArithmeticError, RecursionError, OverflowError):
        return 0
