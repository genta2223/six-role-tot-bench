# grade_SC_EMP_C_03.py
import json
from decimal import Decimal

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"
RULES = {'p_hat': ('0.5686', 40), 'variance': ('0.0007', 40), 'standard_error': ('0.0265', 20)}


def _reject(_):
    raise ValueError("non-finite constant")


def _unique(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError("duplicate key")
        obj[k] = v
    return obj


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
        obj = json.loads(
            response_text[left:right],
            object_pairs_hook=_unique,
            parse_int=Decimal,
            parse_float=Decimal,
            parse_constant=_reject,
        )
        if type(obj) is not dict or obj.keys() != RULES.keys():
            return 0
        # Phase 1: Validate all field types strictly before awarding any points
        for key in RULES:
            val = obj[key]
            if type(val) is not Decimal or not val.is_finite():
                return 0
        # Phase 2: Score
        score = 0
        for key, (target, pts) in RULES.items():
            if obj[key] == Decimal(target):
                score += pts
        return score
    except (ValueError, TypeError, ArithmeticError, RecursionError, OverflowError):
        return 0
