# grade_SB_EMP_C_03.py
import json
from decimal import Decimal

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"
# Each key maps to (correct value, integer points), in output order.
RULES = {
    'row_a': [('0.2222', 6), ('0.4444', 6), ('0.3333', 6)],
    'row_b': [('0.375', 6), ('0.25', 6), ('0.375', 6)],
    'row_c': [('0.4286', 6), ('0.2857', 6), ('0.2857', 6)],
    'after_two': [('0.3458', 15), ('0.3222', 15), ('0.3321', 16)],
}


def reject(_):
    raise ValueError("non-finite constant")


def unique(pairs):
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
        obj = json.loads(body, object_pairs_hook=unique, parse_int=Decimal,
                         parse_float=Decimal, parse_constant=reject)
        if type(obj) is not dict or obj.keys() != RULES.keys():
            return 0
        score = 0
        for key, items in RULES.items():
            value = obj[key]
            values = [value] if len(items) == 1 else value
            if type(values) is not list or len(values) != len(items):
                return 0
            for x, (target, points) in zip(values, items):
                if type(x) is not Decimal or not x.is_finite():
                    return 0
                if x == Decimal(target):
                    score += points
        return score
    except (ValueError, ArithmeticError, RecursionError, OverflowError):
        return 0
