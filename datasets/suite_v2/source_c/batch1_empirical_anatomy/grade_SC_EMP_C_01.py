# grade_SC_EMP_C_01.py
import json
import math
from decimal import Decimal

START = "<<<FINAL_SUBMISSION>>>"
END = "<<<END_FINAL_SUBMISSION>>>"
ALLOW_FLOAT = True
SCHEMA = {'coefficients': 'decimal_list', 'prediction': 'decimal'}
EXPECTED = {'coefficients': ['2.0857', '2.0714', '4.6286'], 'prediction': '248.0143'}
POINTS = {'coefficients': 50, 'prediction': 50}


def _unique_pairs(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def _reject_float(s):
    raise ValueError("float not allowed")


def _reject_const(s):
    raise ValueError("non-finite constant")


def _valid_type(val, kind):
    if kind == "int":
        return type(val) is int
    if kind == "fraction":
        return (
            type(val) is list
            and len(val) == 2
            and type(val[0]) is int
            and type(val[1]) is int
            and val[1] > 0
            and math.gcd(abs(val[0]), val[1]) == 1
        )
    if kind == "int_list":
        return type(val) is list and len(val) > 0 and all(type(x) is int for x in val)
    if kind == "decimal":
        return type(val) is Decimal and val.is_finite()
    if kind == "decimal_list":
        return type(val) is list and len(val) > 0 and all(type(x) is Decimal and x.is_finite() for x in val)
    return False


def _match(val, exp, kind):
    if kind in ("int", "fraction", "int_list"):
        return val == exp
    if kind == "decimal":
        return val == Decimal(exp)
    if kind == "decimal_list":
        return len(val) == len(exp) and all(a == Decimal(b) for a, b in zip(val, exp))
    return False


def grade(response_text: str) -> int:
    if type(response_text) is not str:
        return 0
    if response_text.count(START) != 1 or response_text.count(END) != 1:
        return 0
    _, _, tail = response_text.partition(START)
    body, found, _ = tail.partition(END)
    if not found or not body.strip():
        return 0
    try:
        if ALLOW_FLOAT:
            obj = json.loads(
                body,
                object_pairs_hook=_unique_pairs,
                parse_int=Decimal,
                parse_float=Decimal,
                parse_constant=_reject_const,
            )
        else:
            obj = json.loads(
                body,
                object_pairs_hook=_unique_pairs,
                parse_int=int,
                parse_float=_reject_float,
                parse_constant=_reject_const,
            )
        if type(obj) is not dict or obj.keys() != SCHEMA.keys():
            return 0
        for k, kind in SCHEMA.items():
            if not _valid_type(obj[k], kind):
                return 0
        score = 0
        for k, kind in SCHEMA.items():
            if _match(obj[k], EXPECTED[k], kind):
                score += POINTS[k]
        return score
    except Exception:
        return 0
