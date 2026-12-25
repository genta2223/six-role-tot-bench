#!/usr/bin/env python3
"""Shared 0-100 integer grading utilities & deterministic QA runner for CYCLE_2B_INDEPENDENT_HOLDOUT.

Scientific Guards:
- AST assert == 0
- Strict single-pair tag extraction (no ambiguous duplicate-tag acceptance)
- Strict JSON parsing (rejects NaN/Infinity/-Infinity and duplicate object keys)
- Strict exact-int score validation in [0, 100] (rejects bool, float, None, out-of-range)
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple


FINAL_SUBMISSION_START_TAG = "<<<FINAL_SUBMISSION>>>"
FINAL_SUBMISSION_END_TAG = "<<<END_FINAL_SUBMISSION>>>"


def extract_final_submission(raw_text: str) -> Tuple[Optional[str], bool, str]:
    """Extract content between a single exact pair of <<<FINAL_SUBMISSION>>> ... <<<END_FINAL_SUBMISSION>>> tags.

    Returns:
        (content, True, "OK") if exactly one start tag and one end tag exist in valid order.
        (None, False, "TAG_MISSING") if raw_text is invalid or either tag is missing.
        (None, False, "DUPLICATE_TAG") if either tag appears more than once.
        (None, False, "TAG_ORDER_INVALID") if end tag appears before start tag.
    """
    if not isinstance(raw_text, str):
        return None, False, "TAG_MISSING"

    start_count = raw_text.count(FINAL_SUBMISSION_START_TAG)
    end_count = raw_text.count(FINAL_SUBMISSION_END_TAG)
    if start_count == 0 or end_count == 0:
        return None, False, "TAG_MISSING"
    if start_count > 1 or end_count > 1:
        return None, False, "DUPLICATE_TAG"

    start_idx = raw_text.index(FINAL_SUBMISSION_START_TAG)
    end_idx = raw_text.index(FINAL_SUBMISSION_END_TAG)
    content_start = start_idx + len(FINAL_SUBMISSION_START_TAG)
    if end_idx < content_start:
        return None, False, "TAG_ORDER_INVALID"

    return raw_text[content_start:end_idx].strip(), True, "OK"


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant forbidden: {token!r}.")


def _reject_duplicate_json_keys(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    obj: Dict[str, Any] = {}
    for key, val in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON object key forbidden: {key!r}.")
        obj[key] = val
    return obj


def parse_strict_json(text: str) -> Any:
    """Parse JSON strictly, rejecting NaN/Infinity/-Infinity and duplicate object keys."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("JSON input must be a non-empty string.")
    return json.loads(
        text,
        parse_constant=_reject_json_constant,
        object_pairs_hook=_reject_duplicate_json_keys,
    )


def parse_strict_number(text: Any) -> float:
    """Parse a finite numeric value strictly, rejecting bool, None, NaN, and Infinity."""
    if isinstance(text, bool) or text is None:
        raise ValueError(f"Invalid numeric value: {text!r}.")
    if isinstance(text, (int, float)):
        num = float(text)
    elif isinstance(text, str):
        stripped = text.strip()
        if not stripped:
            raise ValueError("Empty string is not a valid number.")
        num = float(stripped)
    else:
        raise ValueError(f"Unsupported numeric type: {type(text).__name__}.")
    if not math.isfinite(num):
        raise ValueError(f"Non-finite numeric value forbidden: {text!r}.")
    return num


def validate_int_score(score: Any) -> int:
    """Validate that score is an exact int (not bool/float) in [0, 100]."""
    if type(score) is not int:
        raise ValueError(f"Score must be exact int (got {type(score).__name__}: {score!r}).")
    if score < 0 or score > 100:
        raise ValueError(f"Score {score} out of allowed integer range [0, 100].")
    return score


def compute_file_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a file's raw bytes."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"File not found for SHA-256: {p}")
    hasher = hashlib.sha256()
    with p.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def run_grader_qa(
    grader_fn: Callable[[Any], Any],
    cases: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Run deterministic QA suite over a 0-100 integer grader function.

    Each case mapping must provide:
      - case_id: str (optional, auto-numbered if omitted)
      - input: raw input passed to grader_fn
      - expected_score: exact int in [0, 100] (or expected_min / expected_max bounds)
      - kind: optional tag (e.g. 'reference', 'wrong', 'partial', 'boundary', 'empty', 'malformed')

    Every case is executed TWICE to verify exact determinism (run1 == run2).
    """
    if not callable(grader_fn):
        raise ValueError("grader_fn must be callable.")
    if not isinstance(cases, Sequence) or isinstance(cases, (str, bytes)) or len(cases) == 0:
        raise ValueError("cases must be a non-empty sequence of case mappings.")

    case_results: List[Dict[str, Any]] = []
    failures: List[Dict[str, Any]] = []
    determinism_passed = True

    for idx, case in enumerate(cases):
        if not isinstance(case, Mapping):
            raise ValueError(f"cases[{idx}] must be a mapping.")
        case_id = str(case.get("case_id") or f"case_{idx + 1:02d}")
        case_kind = str(case.get("kind") or "unspecified")
        if "input" not in case:
            raise ValueError(f"Case '{case_id}' missing 'input'.")
        case_input = case["input"]

        has_exact = "expected_score" in case and case["expected_score"] is not None
        has_range = ("expected_min" in case and case["expected_min"] is not None) or (
            "expected_max" in case and case["expected_max"] is not None
        )
        if not has_exact and not has_range:
            raise ValueError(f"Case '{case_id}' must declare 'expected_score' or 'expected_min'/'expected_max'.")

        exp_exact = validate_int_score(case["expected_score"]) if has_exact else None
        exp_min = validate_int_score(case.get("expected_min", 0)) if has_range else None
        exp_max = validate_int_score(case.get("expected_max", 100)) if has_range else None

        err_msg: Optional[str] = None
        score_1: Optional[int] = None
        score_2: Optional[int] = None
        deterministic = False
        matched = False

        try:
            raw_1 = grader_fn(case_input)
            score_1 = validate_int_score(raw_1)
            raw_2 = grader_fn(case_input)
            score_2 = validate_int_score(raw_2)
            deterministic = score_1 == score_2
            if not deterministic:
                determinism_passed = False
                err_msg = f"Non-deterministic grader output: run1={score_1} != run2={score_2}."
            else:
                if exp_exact is not None:
                    matched = score_1 == exp_exact
                    if not matched:
                        err_msg = f"Score mismatch: actual={score_1} != expected={exp_exact}."
                else:
                    lo = 0 if exp_min is None else exp_min
                    hi = 100 if exp_max is None else exp_max
                    matched = lo <= score_1 <= hi
                    if not matched:
                        err_msg = f"Score {score_1} outside expected range [{lo}, {hi}]."
        except Exception as exc:  # noqa: BLE001
            err_msg = f"Grader raised {type(exc).__name__}: {exc}"

        case_passed = deterministic and matched and err_msg is None
        entry = {
            "case_id": case_id,
            "kind": case_kind,
            "passed": case_passed,
            "deterministic": deterministic,
            "score_run1": score_1,
            "score_run2": score_2,
            "expected_score": exp_exact,
            "error": err_msg,
        }
        case_results.append(entry)
        if not case_passed:
            failures.append(entry)

    return {
        "passed": len(failures) == 0 and determinism_passed,
        "total_cases": len(case_results),
        "passed_cases": len(case_results) - len(failures),
        "failed_cases": len(failures),
        "determinism_passed": determinism_passed,
        "failures": failures,
        "case_results": case_results,
    }
