"""Substantive 3-tier benchmark task suite & cross-allocation validator (Commit 6 / C1-B).

Validates actual 12-task pilot suites beyond JSON Schema:
1. Exact 3-tier author_source quota: external == 6, chatgpt == 3, neon == 3.
2. Required per-task provenance fields:
   - previously_used_in_project == False
   - model_training_exposure == "unknown"
   - source_family_id (non-empty str)
   - selection_rank (int >= 1)
   - is_clean_control (bool)
3. Cross-allocation constraints:
   - All 4 categories have exactly 3 tasks (12 total).
   - Each of the 4 categories has exactly 1 clean control (is_clean_control == True).
   - Clean control ratio is 1/3 within EVERY author_source:
     external: 2/6, chatgpt: 1/3, neon: 1/3.
   - chatgpt tasks are spread across 3 distinct categories.
   - neon tasks are spread across 3 distinct categories.
   - external tasks exist in ALL 4 categories (>= 1 per category).
4. Primary objective metric matches the category specification.

Scientific Guards:
- AST assert == 0
- No missing value imputation
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence


DEFAULT_TASKS_SCHEMA_PATH = Path(__file__).resolve().parents[1] / "benchmarks" / "tasks_schema.json"
DEFAULT_TASK_BUNDLE_SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas" / "task_bundle_schema.json"


REQUIRED_CATEGORIES = (
    "empirical_anatomy",
    "logic_trap",
    "structural_discovery",
    "lightweight_implementation",
)

CATEGORY_TO_METRIC = {
    "empirical_anatomy": "numeric_match",
    "logic_trap": "auto_verify",
    "structural_discovery": "unseen_prediction",
    "lightweight_implementation": "hidden_tests",
}

VALID_AUTHOR_SOURCES = ("external", "chatgpt", "neon")
EXPECTED_AUTHOR_QUOTAS = {"external": 6, "chatgpt": 3, "neon": 3}
EXPECTED_CLEAN_BY_AUTHOR = {"external": 2, "chatgpt": 1, "neon": 1}
VALID_HIDDEN_TESTS_NA_REASONS = frozenset(
    {
        "NUMERIC_MATCH_TASK",
        "AUTO_VERIFY_TASK",
        "UNSEEN_PREDICTION_TASK",
        "NON_CODE_GRADING_MODE",
    }
)


class TaskSuiteValidationError(ValueError):
    """Raised when a benchmark task suite fails substantive 3-tier or cross-allocation checks."""


def _is_non_empty_value(value: Any) -> bool:
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return len(value) > 0
    if isinstance(value, (int, float)):
        return True
    return False


def validate_task_bundle_file(
    bundle_payload: Any,
    suite_task: Mapping[str, Any],
    context: str = "task_bundle",
    sealed_root: Optional[Path] = None,
    bundle_schema_path: Optional[Path] = None,
    require_draft202012: bool = True,
) -> Dict[str, Any]:
    """C7-B03 & C8-B02: Validate that a sealed artifact file is a substantive task bundle matching suite.json."""
    violations: List[str] = []
    error_codes: List[str] = []

    if not isinstance(bundle_payload, Mapping) or len(bundle_payload) == 0:
        violations.append(f"{context}: task bundle must be a non-empty JSON object (empty '{{}}' forbidden).")
        error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")
        return {"passed": False, "violations": violations, "error_codes": error_codes}

    expected_tid = suite_task.get("task_id")
    expected_prompt = suite_task.get("prompt")
    expected_metric = suite_task.get("primary_objective_metric")
    expected_criteria = suite_task.get("objective_criteria")

    b_tid = bundle_payload.get("task_id")
    if not isinstance(b_tid, str) or not b_tid.strip():
        violations.append(f"{context}: missing non-empty 'task_id'.")
        error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")
    elif b_tid != expected_tid:
        violations.append(f"{context}: task_id mismatch vs suite.json ({b_tid!r} != {expected_tid!r}).")
        error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")

    b_prompt = bundle_payload.get("prompt")
    if not isinstance(b_prompt, str) or len(b_prompt.strip()) < 20:
        violations.append(f"{context}: missing non-empty 'prompt' (min 20 chars).")
        error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")
    elif b_prompt != expected_prompt:
        violations.append(f"{context}: prompt mismatch vs suite.json.")
        error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")

    b_mode = bundle_payload.get("grading_mode")
    if not isinstance(b_mode, str) or b_mode not in set(CATEGORY_TO_METRIC.values()):
        violations.append(f"{context}: invalid or missing 'grading_mode'.")
        error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")
    elif b_mode != expected_metric:
        violations.append(
            f"{context}: grading_mode ({b_mode!r}) does not match suite primary_objective_metric ({expected_metric!r})."
        )
        error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")

    if not _is_non_empty_value(bundle_payload.get("reference_answer")):
        violations.append(f"{context}: missing non-empty 'reference_answer'.")
        error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")

    b_criteria = bundle_payload.get("objective_criteria")
    if not isinstance(b_criteria, Mapping) or len(b_criteria) == 0:
        violations.append(f"{context}: missing non-empty 'objective_criteria'.")
        error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")
    elif b_criteria != expected_criteria:
        violations.append(f"{context}: objective_criteria mismatch vs suite.json.")
        error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")

    # C8-B02: Strict object-only grader validation (forbids integer 1, empty string, empty dict)
    grader = bundle_payload.get("grader")
    if not isinstance(grader, Mapping) or len(grader) == 0:
        violations.append(f"{context}: 'grader' must be a structured object with 'type' and 'entrypoint'.")
        error_codes.append("INVALID_GRADER_SPEC")
    else:
        g_type = grader.get("type")
        g_entry = grader.get("entrypoint")
        if not isinstance(g_type, str) or g_type not in set(CATEGORY_TO_METRIC.values()):
            violations.append(f"{context}: grader.type invalid: {g_type!r}.")
            error_codes.append("INVALID_GRADER_SPEC")
        elif b_mode in set(CATEGORY_TO_METRIC.values()) and g_type != b_mode:
            violations.append(f"{context}: grader.type ({g_type!r}) != grading_mode ({b_mode!r}).")
            error_codes.append("INVALID_GRADER_SPEC")
        if not isinstance(g_entry, str) or not g_entry.strip():
            violations.append(f"{context}: grader.entrypoint must be a non-empty string.")
            error_codes.append("INVALID_GRADER_SPEC")
        if "file_relative_path" in grader:
            g_rel = grader.get("file_relative_path")
            g_sha = grader.get("file_sha256")
            if not isinstance(g_rel, str) or not g_rel.strip():
                violations.append(f"{context}: grader.file_relative_path must be a non-empty string.")
                error_codes.append("INVALID_GRADER_SPEC")
            elif not isinstance(g_sha, str) or len(g_sha) != 64 or not all(
                c in "0123456789abcdef" for c in g_sha.lower()
            ):
                violations.append(f"{context}: grader.file_sha256 must be a 64-char hex SHA-256.")
                error_codes.append("INVALID_GRADER_SPEC")
            elif sealed_root is not None:
                g_full = (sealed_root.resolve() / g_rel).resolve()
                try:
                    g_full.relative_to(sealed_root.resolve())
                    within = True
                except ValueError:
                    within = False
                if not within or not g_full.is_file():
                    violations.append(f"{context}: referenced grader file missing or outside sealed_root.")
                    error_codes.append("INVALID_GRADER_SPEC")
                else:
                    actual_g_sha = hashlib.sha256(g_full.read_bytes()).hexdigest()
                    if actual_g_sha != g_sha:
                        violations.append(f"{context}: referenced grader file SHA-256 mismatch.")
                        error_codes.append("INVALID_GRADER_SPEC")

    # C8-B02: Strict object-only validation_cases (forbids [null], out-of-range expected_score, unreasoned null input)
    vcases = bundle_payload.get("validation_cases")
    if not isinstance(vcases, Mapping):
        violations.append(f"{context}: missing 'validation_cases' mapping.")
        error_codes.append("INVALID_VALIDATION_CASE")
    else:
        for case_key in ("correct", "incorrect", "boundary"):
            case_val = vcases.get(case_key)
            if not isinstance(case_val, list) or len(case_val) == 0:
                violations.append(f"{context}: validation_cases['{case_key}'] must be a non-empty list.")
                error_codes.append("INVALID_VALIDATION_CASE")
                continue
            for c_idx, c_item in enumerate(case_val):
                if not isinstance(c_item, Mapping):
                    violations.append(
                        f"{context}: validation_cases.{case_key}[{c_idx}] must be an object (null/primitive forbidden)."
                    )
                    error_codes.append("INVALID_VALIDATION_CASE")
                    continue
                if "input" not in c_item:
                    violations.append(f"{context}: validation_cases.{case_key}[{c_idx}] missing 'input'.")
                    error_codes.append("INVALID_VALIDATION_CASE")
                elif c_item["input"] is None:
                    c_reason = c_item.get("case_reason")
                    if not isinstance(c_reason, str) or not c_reason.strip():
                        violations.append(
                            f"{context}: validation_cases.{case_key}[{c_idx}] with input=null requires non-empty 'case_reason'."
                        )
                        error_codes.append("INVALID_VALIDATION_CASE")
                exp_score = c_item.get("expected_score")
                if (
                    isinstance(exp_score, bool)
                    or not isinstance(exp_score, (int, float))
                    or not math.isfinite(float(exp_score))
                    or not (0.0 <= float(exp_score) <= 1.0)
                ):
                    violations.append(
                        f"{context}: validation_cases.{case_key}[{c_idx}].expected_score must be finite in [0, 1]."
                    )
                    error_codes.append("INVALID_VALIDATION_CASE")

    # C8-B02, C9-B02 & C10-B02: Strict hidden_tests validation (explicit expected_score in [0, 1] mandatory; no implicit fallback)
    def _validate_hidden_test_list(h_list: Sequence[Any]) -> None:
        for h_idx, h_item in enumerate(h_list):
            if (
                not isinstance(h_item, Mapping)
                or not isinstance(h_item.get("test_id"), str)
                or not h_item["test_id"].strip()
                or "input" not in h_item
            ):
                violations.append(
                    f"{context}: hidden_tests[{h_idx}] must be an object with non-empty 'test_id' and 'input'."
                )
                error_codes.append("INVALID_HIDDEN_TEST")
                continue
            exp_score_val = h_item.get("expected_score")
            has_valid_expected_score = (
                "expected_score" in h_item
                and not isinstance(exp_score_val, bool)
                and isinstance(exp_score_val, (int, float))
                and math.isfinite(float(exp_score_val))
                and 0.0 <= float(exp_score_val) <= 1.0
            )
            if not has_valid_expected_score:
                if "expected_score" not in h_item or exp_score_val is None:
                    if "expected" in h_item and h_item["expected"] is not None:
                        violations.append(
                            f"{context}: hidden_tests[{h_idx}] provides 'expected' without explicit 'expected_score' in [0, 1] (implicit fallback forbidden)."
                        )
                        error_codes.append("HIDDEN_TEST_EXPECTATION_UNVERIFIABLE")
                    else:
                        violations.append(
                            f"{context}: hidden_tests[{h_idx}] missing required 'expected_score' in [0, 1]."
                        )
                        error_codes.append("HIDDEN_TEST_EXPECTATION_MISSING")
                else:
                    violations.append(
                        f"{context}: hidden_tests[{h_idx}].expected_score must be a finite number in [0, 1]."
                    )
                    error_codes.append("HIDDEN_TEST_EXPECTATION_UNVERIFIABLE")

    hidden_tests = bundle_payload.get("hidden_tests")
    if b_mode == "hidden_tests":
        if not isinstance(hidden_tests, list) or len(hidden_tests) == 0:
            violations.append(f"{context}: grading_mode='hidden_tests' requires a non-empty list of hidden_tests.")
            error_codes.append("INVALID_HIDDEN_TEST")
        else:
            _validate_hidden_test_list(hidden_tests)
    elif hidden_tests is not None:
        if isinstance(hidden_tests, Mapping) and hidden_tests.get("status") == "not_applicable":
            reason = hidden_tests.get("reason_code")
            if reason not in VALID_HIDDEN_TESTS_NA_REASONS:
                violations.append(
                    f"{context}: hidden_tests not_applicable requires predefined reason_code, got {reason!r}."
                )
                error_codes.append("INVALID_HIDDEN_TEST")
        elif isinstance(hidden_tests, list) and len(hidden_tests) > 0:
            _validate_hidden_test_list(hidden_tests)
        else:
            violations.append(f"{context}: hidden_tests must be a non-empty list of objects or predefined not_applicable.")
            error_codes.append("INVALID_HIDDEN_TEST")

    # Validate against schemas/task_bundle_schema.json via Draft 2020-12
    s_path = DEFAULT_TASK_BUNDLE_SCHEMA_PATH if bundle_schema_path is None else Path(bundle_schema_path)
    if s_path.is_file():
        b_schema = json.loads(s_path.read_text(encoding="utf-8"))
        try:
            from jsonschema import Draft202012Validator  # type: ignore

            validator = Draft202012Validator(b_schema)
            for err in sorted(validator.iter_errors(bundle_payload), key=lambda e: list(e.path)):
                loc = ".".join(str(p) for p in err.path) or "$"
                violations.append(f"{context}.schema.{loc}: {err.message}")
                if not error_codes:
                    error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")
        except ImportError:
            if require_draft202012:
                violations.append("jsonschema.Draft202012Validator is required for task bundle validation.")
                error_codes.append("JSONSCHEMA_VALIDATOR_MISSING")

    if violations and not error_codes:
        error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")
    return {
        "passed": len(violations) == 0,
        "task_id": b_tid if isinstance(b_tid, str) else None,
        "violations": violations,
        "error_codes": sorted(set(error_codes)),
    }


def _evaluate_declarative_grader(
    grader: Mapping[str, Any],
    case_input: Any,
    reference_answer: Any,
) -> float:
    """Deterministic built-in evaluator for declarative grader specs."""
    rules = grader.get("rules")
    if isinstance(rules, Mapping):
        score_table = rules.get("score_table")
        if isinstance(score_table, Mapping):
            key = "__NULL__" if case_input is None else str(case_input)
            if key in score_table:
                return float(score_table[key])
            return float(rules.get("default_score", 0.0))
        if "numeric_target" in rules:
            tol = float(rules.get("tolerance", 1e-6))
            try:
                val = float(case_input)
                target = float(rules["numeric_target"])
                return 1.0 if abs(val - target) <= tol else 0.0
            except (TypeError, ValueError):
                return 0.0
    if case_input == reference_answer:
        return 1.0
    return 0.0


def _verify_file_grader_sha256_before_launch(
    grader_file: Path,
    expected_sha256: Optional[str],
) -> str:
    """C10-B01 & C11-B01: Enforce valid 64-char hex expected_sha256 and verify file SHA-256 before launch."""
    if (
        not isinstance(expected_sha256, str)
        or len(expected_sha256) != 64
        or any(ch not in "0123456789abcdef" for ch in expected_sha256.lower())
    ):
        raise TaskSuiteValidationError(
            "Valid 64-char hex expected_sha256 is mandatory for file-based grader execution."
        )
    if not grader_file.is_file():
        raise TaskSuiteValidationError(f"File-based grader missing before execution: {grader_file.name}.")
    expected_lower = expected_sha256.lower()
    actual_sha = hashlib.sha256(grader_file.read_bytes()).hexdigest()
    if actual_sha != expected_lower:
        raise TaskSuiteValidationError(
            f"File-based grader SHA-256 mismatch immediately prior to execution ({actual_sha} != {expected_lower})."
        )
    return expected_lower


def _evaluate_file_grader(
    grader_file: Path,
    entrypoint: str,
    case_input: Any,
    reference_answer: Any,
    timeout_sec: float = 5.0,
    expected_sha256: Optional[str] = None,
) -> float:
    """C11-B01: Execute a file-based Python grader by compiling & executing verified source bytes directly."""
    verified_sha = _verify_file_grader_sha256_before_launch(grader_file, expected_sha256)
    runner = (
        "import hashlib, importlib.util, json, pathlib, sys\n"
        "grader_path = pathlib.Path(sys.argv[1])\n"
        "entrypoint = sys.argv[2]\n"
        "expected_sha = sys.argv[3].lower()\n"
        "if len(expected_sha) != 64 or any(c not in '0123456789abcdef' for c in expected_sha):\n"
        "    raise ValueError('Invalid expected_sha256 passed to grader subprocess.')\n"
        "source_bytes = grader_path.read_bytes()\n"
        "actual_sha = hashlib.sha256(source_bytes).hexdigest()\n"
        "if actual_sha != expected_sha:\n"
        "    raise ValueError(f'Child SHA-256 mismatch: {actual_sha} != {expected_sha}')\n"
        "spec = importlib.util.spec_from_file_location('sealed_grader', str(grader_path))\n"
        "mod = importlib.util.module_from_spec(spec)\n"
        "code = compile(source_bytes, str(grader_path), 'exec', dont_inherit=True)\n"
        "exec(code, mod.__dict__)\n"
        "fn = getattr(mod, entrypoint)\n"
        "payload = json.loads(sys.stdin.read())\n"
        "res = fn(payload['input'], payload['reference_answer'])\n"
        "print(json.dumps({'score': float(res)}))\n"
    )
    sub_env = dict(os.environ)
    sub_env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-B", "-c", runner, str(grader_file), entrypoint, verified_sha],
        input=json.dumps({"input": case_input, "reference_answer": reference_answer}),
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=False,
        env=sub_env,
    )
    if proc.returncode != 0:
        raise TaskSuiteValidationError(f"Grader subprocess exited with code {proc.returncode}.")
    parsed = json.loads(proc.stdout)
    score = float(parsed["score"])
    if not math.isfinite(score) or not (0.0 <= score <= 1.0):
        raise TaskSuiteValidationError(f"Grader returned out-of-range score: {score!r}.")
    return score


def _evaluate_file_grader_batch(
    grader_file: Path,
    entrypoint: str,
    case_inputs: Sequence[Any],
    reference_answer: Any,
    timeout_sec: float = 15.0,
    expected_sha256: Optional[str] = None,
) -> List[float]:
    """C11-B01: Batch-execute a file-based Python grader by compiling & executing verified source bytes directly."""
    verified_sha = _verify_file_grader_sha256_before_launch(grader_file, expected_sha256)
    runner = (
        "import hashlib, importlib.util, json, pathlib, sys\n"
        "grader_path = pathlib.Path(sys.argv[1])\n"
        "entrypoint = sys.argv[2]\n"
        "expected_sha = sys.argv[3].lower()\n"
        "if len(expected_sha) != 64 or any(c not in '0123456789abcdef' for c in expected_sha):\n"
        "    raise ValueError('Invalid expected_sha256 passed to grader subprocess.')\n"
        "source_bytes = grader_path.read_bytes()\n"
        "actual_sha = hashlib.sha256(source_bytes).hexdigest()\n"
        "if actual_sha != expected_sha:\n"
        "    raise ValueError(f'Child SHA-256 mismatch: {actual_sha} != {expected_sha}')\n"
        "spec = importlib.util.spec_from_file_location('sealed_grader', str(grader_path))\n"
        "mod = importlib.util.module_from_spec(spec)\n"
        "code = compile(source_bytes, str(grader_path), 'exec', dont_inherit=True)\n"
        "exec(code, mod.__dict__)\n"
        "fn = getattr(mod, entrypoint)\n"
        "payload = json.loads(sys.stdin.read())\n"
        "ref = payload['reference_answer']\n"
        "scores = [float(fn(inp, ref)) for inp in payload['inputs']]\n"
        "print(json.dumps({'scores': scores}))\n"
    )
    sub_env = dict(os.environ)
    sub_env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-B", "-c", runner, str(grader_file), entrypoint, verified_sha],
        input=json.dumps({"inputs": list(case_inputs), "reference_answer": reference_answer}),
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=False,
        env=sub_env,
    )
    if proc.returncode != 0:
        raise TaskSuiteValidationError(f"Grader subprocess exited with code {proc.returncode}.")
    parsed = json.loads(proc.stdout)
    raw_scores = parsed.get("scores")
    if not isinstance(raw_scores, list) or len(raw_scores) != len(case_inputs):
        raise TaskSuiteValidationError("Grader batch output length mismatch.")
    out_scores: List[float] = []
    for score_val in raw_scores:
        score = float(score_val)
        if not math.isfinite(score) or not (0.0 <= score <= 1.0):
            raise TaskSuiteValidationError(f"Grader returned out-of-range score: {score!r}.")
        out_scores.append(score)
    return out_scores


def grade_saved_response(
    bundle_payload: Mapping[str, Any],
    response_text: Any,
    sealed_root: Optional[Path] = None,
    timeout_sec: float = 5.0,
    expected_grader_sha256: Optional[str] = None,
) -> float:
    """C9-B01 & C10-B01: Re-grade a saved response through the verified task bundle's declarative or file-based Python grader."""
    grader = bundle_payload.get("grader")
    if not isinstance(grader, Mapping):
        raise TaskSuiteValidationError("Task bundle missing structured 'grader' object.")
    ref_answer = bundle_payload.get("reference_answer")

    if isinstance(grader.get("file_relative_path"), str) and grader["file_relative_path"].strip():
        if sealed_root is None:
            raise TaskSuiteValidationError("sealed_root is required for file-based grader execution.")
        g_full = (sealed_root.resolve() / grader["file_relative_path"]).resolve()
        try:
            g_full.relative_to(sealed_root.resolve())
        except ValueError as exc:
            raise TaskSuiteValidationError("File-based grader escapes sealed_root.") from exc
        if not g_full.is_file():
            raise TaskSuiteValidationError(f"File-based grader missing: {grader['file_relative_path']}.")
        exp_sha = expected_grader_sha256 if expected_grader_sha256 is not None else grader.get("file_sha256")
        score = _evaluate_file_grader(
            grader_file=g_full,
            entrypoint=str(grader["entrypoint"]),
            case_input=response_text,
            reference_answer=ref_answer,
            timeout_sec=timeout_sec,
            expected_sha256=str(exp_sha) if exp_sha is not None else None,
        )
    else:
        score = _evaluate_declarative_grader(
            grader=grader,
            case_input=response_text,
            reference_answer=ref_answer,
        )

    if not math.isfinite(score) or not (0.0 <= score <= 1.0):
        raise TaskSuiteValidationError(f"Grader returned invalid score: {score!r}.")
    return float(score)


def grade_saved_responses_batch(
    bundle_payload: Mapping[str, Any],
    response_texts: Sequence[Any],
    sealed_root: Optional[Path] = None,
    timeout_sec: float = 15.0,
    expected_grader_sha256: Optional[str] = None,
) -> List[float]:
    """C9-B01 & C10-B01: Batch replay grading for a single task bundle (declarative or file-based Python grader)."""
    grader = bundle_payload.get("grader")
    if not isinstance(grader, Mapping):
        raise TaskSuiteValidationError("Task bundle missing structured 'grader' object.")
    if isinstance(grader.get("file_relative_path"), str) and grader["file_relative_path"].strip():
        if sealed_root is None:
            raise TaskSuiteValidationError("sealed_root is required for file-based grader execution.")
        g_full = (sealed_root.resolve() / grader["file_relative_path"]).resolve()
        try:
            g_full.relative_to(sealed_root.resolve())
        except ValueError as exc:
            raise TaskSuiteValidationError("File-based grader escapes sealed_root.") from exc
        if not g_full.is_file():
            raise TaskSuiteValidationError(f"File-based grader missing: {grader['file_relative_path']}.")
        exp_sha = expected_grader_sha256 if expected_grader_sha256 is not None else grader.get("file_sha256")
        return _evaluate_file_grader_batch(
            grader_file=g_full,
            entrypoint=str(grader["entrypoint"]),
            case_inputs=response_texts,
            reference_answer=bundle_payload.get("reference_answer"),
            timeout_sec=timeout_sec,
            expected_sha256=str(exp_sha) if exp_sha is not None else None,
        )
    return [
        grade_saved_response(bundle_payload, txt, sealed_root=sealed_root, timeout_sec=timeout_sec)
        for txt in response_texts
    ]


def run_grader_self_test(
    bundle_payload: Mapping[str, Any],
    context: str = "task_bundle",
    sealed_root: Optional[Path] = None,
    timeout_sec: float = 5.0,
) -> Dict[str, Any]:
    """C8-B02 & C9-B02: Execute deterministic grader self-test over correct/incorrect/boundary cases and all hidden_tests."""
    violations: List[str] = []
    self_test_error_codes: List[str] = []
    grader = bundle_payload.get("grader")
    vcases = bundle_payload.get("validation_cases")
    ref_answer = bundle_payload.get("reference_answer")

    if not isinstance(grader, Mapping) or not isinstance(vcases, Mapping):
        return {
            "passed": False,
            "checked_cases": 0,
            "hidden_test_self_verification": {
                "declared_count": 0,
                "executed_count": 0,
                "passed_count": 0,
                "skipped_count": 0,
            },
            "violations": [f"{context}: missing grader or validation_cases for self-test."],
            "error_codes": ["GRADER_SELF_TEST_FAILED"],
        }

    grader_file: Optional[Path] = None
    if isinstance(grader.get("file_relative_path"), str) and sealed_root is not None:
        grader_file = (sealed_root.resolve() / grader["file_relative_path"]).resolve()

    def _run_once(inp: Any) -> float:
        if grader_file is not None:
            return _evaluate_file_grader(
                grader_file=grader_file,
                entrypoint=str(grader["entrypoint"]),
                case_input=inp,
                reference_answer=ref_answer,
                timeout_sec=timeout_sec,
                expected_sha256=str(grader["file_sha256"]) if grader.get("file_sha256") is not None else None,
            )
        return _evaluate_declarative_grader(grader=grader, case_input=inp, reference_answer=ref_answer)

    checked_cases = 0
    for bucket in ("correct", "incorrect", "boundary"):
        for c_idx, c_item in enumerate(vcases.get(bucket) or []):
            if not isinstance(c_item, Mapping):
                violations.append(f"{context}.validation_cases.{bucket}[{c_idx}]: invalid case object.")
                self_test_error_codes.append("GRADER_SELF_TEST_FAILED")
                continue
            expected = float(c_item["expected_score"])
            try:
                score_1 = _run_once(c_item["input"])
                score_2 = _run_once(c_item["input"])
            except (OSError, ValueError, subprocess.TimeoutExpired, TaskSuiteValidationError) as exc:
                violations.append(f"{context}.validation_cases.{bucket}[{c_idx}]: grader execution error ({exc}).")
                self_test_error_codes.append("GRADER_SELF_TEST_FAILED")
                continue
            checked_cases += 1
            if not math.isclose(score_1, score_2, rel_tol=0.0, abs_tol=1e-12):
                violations.append(
                    f"{context}.validation_cases.{bucket}[{c_idx}]: non-deterministic grader output ({score_1} != {score_2})."
                )
                self_test_error_codes.append("GRADER_SELF_TEST_FAILED")
            elif not math.isclose(score_1, expected, rel_tol=0.0, abs_tol=1e-9):
                violations.append(
                    f"{context}.validation_cases.{bucket}[{c_idx}]: grader score {score_1} != expected_score {expected}."
                )
                self_test_error_codes.append("GRADER_SELF_TEST_FAILED")

    hidden_declared = 0
    hidden_executed = 0
    hidden_passed = 0
    hidden_skipped = 0
    hidden_tests = bundle_payload.get("hidden_tests")
    if isinstance(hidden_tests, list):
        for h_idx, h_item in enumerate(hidden_tests):
            hidden_declared += 1
            if not isinstance(h_item, Mapping):
                hidden_skipped += 1
                violations.append(f"{context}.hidden_tests[{h_idx}]: invalid hidden test object.")
                self_test_error_codes.append("INVALID_HIDDEN_TEST")
                continue
            exp_score_val = h_item.get("expected_score")
            has_exp_score = (
                "expected_score" in h_item
                and not isinstance(exp_score_val, bool)
                and isinstance(exp_score_val, (int, float))
                and math.isfinite(float(exp_score_val))
                and 0.0 <= float(exp_score_val) <= 1.0
            )
            if not has_exp_score:
                hidden_skipped += 1
                if ("expected_score" not in h_item or exp_score_val is None) and (
                    "expected" not in h_item or h_item["expected"] is None
                ):
                    violations.append(
                        f"{context}.hidden_tests[{h_idx}]: missing expected_score (skipped hidden test forbidden)."
                    )
                    self_test_error_codes.append("HIDDEN_TEST_EXPECTATION_MISSING")
                else:
                    violations.append(
                        f"{context}.hidden_tests[{h_idx}]: missing or invalid explicit expected_score in [0, 1] (implicit fallback forbidden)."
                    )
                    self_test_error_codes.append("HIDDEN_TEST_EXPECTATION_UNVERIFIABLE")
                continue
            expected_h = float(exp_score_val)
            try:
                h_s1 = _run_once(h_item["input"])
                h_s2 = _run_once(h_item["input"])
            except (OSError, ValueError, subprocess.TimeoutExpired, TaskSuiteValidationError) as exc:
                violations.append(f"{context}.hidden_tests[{h_idx}]: grader execution error ({exc}).")
                self_test_error_codes.append("GRADER_SELF_TEST_FAILED")
                continue
            checked_cases += 1
            hidden_executed += 1
            if not math.isclose(h_s1, h_s2, rel_tol=0.0, abs_tol=1e-12):
                violations.append(f"{context}.hidden_tests[{h_idx}]: non-deterministic grader output.")
                self_test_error_codes.append("GRADER_SELF_TEST_FAILED")
            elif not math.isclose(h_s1, expected_h, rel_tol=0.0, abs_tol=1e-9):
                violations.append(
                    f"{context}.hidden_tests[{h_idx}]: grader score {h_s1} != expected_score {expected_h}."
                )
                self_test_error_codes.append("GRADER_SELF_TEST_FAILED")
            else:
                hidden_passed += 1

    if hidden_skipped > 0 and "HIDDEN_TEST_EXPECTATION_MISSING" not in self_test_error_codes:
        self_test_error_codes.append("HIDDEN_TEST_EXPECTATION_MISSING")

    passed = len(violations) == 0 and checked_cases > 0 and hidden_skipped == 0
    if not passed and not self_test_error_codes:
        self_test_error_codes.append("GRADER_SELF_TEST_FAILED")

    return {
        "passed": passed,
        "checked_cases": checked_cases,
        "hidden_test_self_verification": {
            "declared_count": hidden_declared,
            "executed_count": hidden_executed,
            "passed_count": hidden_passed,
            "skipped_count": hidden_skipped,
        },
        "violations": violations,
        "error_codes": sorted(set(self_test_error_codes)),
    }


def _check_json_type(value: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        return any(_check_json_type(value, t) for t in expected)
    if expected == "object":
        return isinstance(value, Mapping)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def _validate_schema_node(
    instance: Any,
    schema: Mapping[str, Any],
    root_schema: Mapping[str, Any],
    path: str,
    errors: List[str],
) -> None:
    if "$ref" in schema:
        ref = str(schema["$ref"])
        if ref.startswith("#/$defs/"):
            def_name = ref.split("#/$defs/", 1)[1]
            target = (root_schema.get("$defs") or {}).get(def_name)
            if isinstance(target, Mapping):
                _validate_schema_node(instance, target, root_schema, path, errors)
                return
        errors.append(f"{path}: unresolved $ref {ref!r}.")
        return

    if "type" in schema and not _check_json_type(instance, schema["type"]):
        errors.append(f"{path}: expected type {schema['type']!r}, got {type(instance).__name__}.")
        return

    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}, got {instance!r}.")

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: value {instance!r} not in enum {schema['enum']!r}.")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < int(schema["minLength"]):
            errors.append(f"{path}: string length {len(instance)} < minLength {schema['minLength']}.")
        if "pattern" in schema and re.search(str(schema["pattern"]), instance) is None:
            errors.append(f"{path}: string {instance!r} does not match pattern {schema['pattern']!r}.")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: value {instance} < minimum {schema['minimum']}.")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: value {instance} > maximum {schema['maximum']}.")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < int(schema["minItems"]):
            errors.append(f"{path}: array length {len(instance)} < minItems {schema['minItems']}.")
        if "maxItems" in schema and len(instance) > int(schema["maxItems"]):
            errors.append(f"{path}: array length {len(instance)} > maxItems {schema['maxItems']}.")
        if schema.get("uniqueItems") is True:
            serialized = [json.dumps(x, ensure_ascii=False, sort_keys=True) for x in instance]
            if len(serialized) != len(set(serialized)):
                errors.append(f"{path}: array violates uniqueItems=true.")
        item_schema = schema.get("items")
        if isinstance(item_schema, Mapping):
            for idx, item in enumerate(instance):
                _validate_schema_node(item, item_schema, root_schema, f"{path}[{idx}]", errors)

    if isinstance(instance, Mapping):
        for req_key in schema.get("required") or []:
            if req_key not in instance:
                errors.append(f"{path}: missing required property '{req_key}'.")
        props = schema.get("properties") or {}
        if schema.get("additionalProperties") is False:
            extra = sorted(set(instance.keys()) - set(props.keys()))
            if extra:
                errors.append(f"{path}: unexpected additionalProperties {extra}.")
        for prop_key, prop_val in instance.items():
            if prop_key in props and isinstance(props[prop_key], Mapping):
                _validate_schema_node(prop_val, props[prop_key], root_schema, f"{path}.{prop_key}", errors)


def validate_against_tasks_schema(
    suite_payload: Mapping[str, Any],
    schema_path: Optional[Path] = None,
    raise_on_error: bool = False,
    require_draft202012: bool = True,
) -> Dict[str, Any]:
    """Validate suite_payload against benchmarks/tasks_schema.json (JSON Schema Draft 2020-12).

    C7-B03: In production mode (require_draft202012=True), fallback without jsonschema.Draft202012Validator
    is strictly forbidden and immediately fails.
    """
    s_path = DEFAULT_TASKS_SCHEMA_PATH if schema_path is None else Path(schema_path)
    schema = json.loads(s_path.read_text(encoding="utf-8"))
    errors: List[str] = []
    error_codes: List[str] = []

    try:
        from jsonschema import Draft202012Validator  # type: ignore

        validator = Draft202012Validator(schema)
        for err in sorted(validator.iter_errors(suite_payload), key=lambda e: list(e.path)):
            loc = ".".join(str(p) for p in err.path) or "$"
            errors.append(f"{loc}: {err.message}")
        if errors:
            error_codes.append("TASKS_SCHEMA_VIOLATION")
    except ImportError:
        if require_draft202012:
            errors.append(
                "jsonschema.Draft202012Validator is required in production mode (fallback forbidden)."
            )
            error_codes.append("JSONSCHEMA_VALIDATOR_MISSING")
        else:
            _validate_schema_node(suite_payload, schema, schema, "$", errors)
            if errors:
                error_codes.append("TASKS_SCHEMA_VIOLATION")

    report = {
        "passed": len(errors) == 0,
        "schema_path": s_path.as_posix(),
        "schema_draft": "2020-12",
        "violations": errors,
        "error_codes": error_codes,
    }
    if raise_on_error and errors:
        raise TaskSuiteValidationError("; ".join(errors))
    return report


def validate_task_suite(
    suite_payload: Mapping[str, Any],
    raise_on_error: bool = False,
    require_sampling_history: bool = False,
    require_schema: bool = False,
    schema_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Validate 3-tier authoring quotas, provenance, family uniqueness, sampling history, and cross-allocation."""
    violations: List[str] = []

    if not isinstance(suite_payload, Mapping):
        violations.append("suite_payload must be a mapping.")
        return _finalize_validation(violations, {}, {}, 0, raise_on_error)

    if require_schema:
        schema_rep = validate_against_tasks_schema(suite_payload, schema_path=schema_path, raise_on_error=False)
        if not schema_rep["passed"]:
            violations.extend(f"schema: {v}" for v in schema_rep["violations"])

    tasks = suite_payload.get("tasks")
    if not isinstance(tasks, list) or len(tasks) == 0:
        violations.append("tasks must be a non-empty list.")
        return _finalize_validation(violations, {}, {}, 0, raise_on_error)

    seen_ids: set[str] = set()
    seen_family_ids: set[str] = set()
    external_family_ids: List[str] = []
    external_rank_by_family: Dict[str, int] = {}
    error_codes: List[str] = []
    category_counts: Dict[str, int] = {cat: 0 for cat in REQUIRED_CATEGORIES}
    clean_by_category: Dict[str, int] = {cat: 0 for cat in REQUIRED_CATEGORIES}
    author_counts: Dict[str, int] = {src: 0 for src in VALID_AUTHOR_SOURCES}
    clean_by_author: Dict[str, int] = {src: 0 for src in VALID_AUTHOR_SOURCES}
    categories_by_author: Dict[str, set[str]] = {src: set() for src in VALID_AUTHOR_SOURCES}

    for idx, task in enumerate(tasks):
        if not isinstance(task, Mapping):
            violations.append(f"Task index {idx} is not a mapping.")
            continue

        task_id = task.get("task_id")
        if not isinstance(task_id, str) or not task_id.strip():
            violations.append(f"Task index {idx} missing valid task_id.")
        elif task_id in seen_ids:
            violations.append(f"Duplicate task_id detected: '{task_id}'.")
        else:
            seen_ids.add(task_id)

        category = task.get("category")
        if category not in CATEGORY_TO_METRIC:
            violations.append(f"Task '{task_id}' has invalid category: {category!r}.")
            continue
        category_counts[category] += 1

        is_clean = task.get("is_clean_control")
        if not isinstance(is_clean, bool):
            violations.append(f"Task '{task_id}' missing boolean 'is_clean_control'.")
        elif is_clean:
            clean_by_category[category] += 1

        author_source = task.get("author_source")
        if author_source not in EXPECTED_AUTHOR_QUOTAS:
            violations.append(
                f"Task '{task_id}' has invalid author_source: {author_source!r} "
                f"(must be one of {list(VALID_AUTHOR_SOURCES)})."
            )
        else:
            author_counts[author_source] += 1
            categories_by_author[author_source].add(category)
            if is_clean is True:
                clean_by_author[author_source] += 1

        if task.get("previously_used_in_project") is not False:
            violations.append(
                f"Task '{task_id}' must have previously_used_in_project=False."
            )
        if task.get("model_training_exposure") != "unknown":
            violations.append(
                f"Task '{task_id}' must declare model_training_exposure='unknown'."
            )
        fam_id = task.get("source_family_id")
        if not isinstance(fam_id, str) or len(fam_id.strip()) < 2:
            violations.append(f"Task '{task_id}' missing valid source_family_id.")
        else:
            fam_norm = fam_id.strip()
            if fam_norm in seen_family_ids:
                violations.append(
                    f"Duplicate source_family_id '{fam_norm}' detected across tasks (task '{task_id}')."
                )
            else:
                seen_family_ids.add(fam_norm)
            if author_source == "external":
                external_family_ids.append(fam_norm)

        sel_rank = task.get("selection_rank")
        if isinstance(sel_rank, bool) or not isinstance(sel_rank, int) or sel_rank < 1:
            violations.append(f"Task '{task_id}' selection_rank must be int >= 1.")
        elif author_source == "external" and isinstance(fam_id, str) and len(fam_id.strip()) >= 2:
            external_rank_by_family[fam_id.strip()] = sel_rank

        metric = task.get("primary_objective_metric")
        expected_metric = CATEGORY_TO_METRIC[category]
        if metric != expected_metric:
            violations.append(
                f"Task '{task_id}' ({category}) must use primary_objective_metric='{expected_metric}', got {metric!r}."
            )

    # C6-B04 & C7-B03: Strict external_sampling_history validation
    if require_sampling_history or "external_sampling_history" in suite_payload:
        hist = suite_payload.get("external_sampling_history")
        if not isinstance(hist, Mapping):
            violations.append("Missing or invalid 'external_sampling_history' mapping.")
            error_codes.append("MISSING_SAMPLING_HISTORY")
        else:
            pool_sha = hist.get("frozen_pool_sha256")
            if not isinstance(pool_sha, str) or len(pool_sha) != 64 or not all(
                c in "0123456789abcdef" for c in pool_sha.lower()
            ):
                violations.append("external_sampling_history.frozen_pool_sha256 must be a 64-char hex SHA-256.")
                error_codes.append("INVALID_SAMPLING_HISTORY")
            if hist.get("sampling_seed") is None or isinstance(hist.get("sampling_seed"), bool):
                violations.append("external_sampling_history.sampling_seed must be an integer or string.")
                error_codes.append("INVALID_SAMPLING_HISTORY")
            cand_recs = hist.get("candidate_records")
            if not isinstance(cand_recs, list) or len(cand_recs) < 6:
                violations.append("external_sampling_history.candidate_records must contain at least 6 records.")
                error_codes.append("INVALID_SAMPLING_HISTORY")
            else:
                selected_fams: List[str] = []
                selected_rank_by_fam: Dict[str, int] = {}
                seen_cand_ids: set[str] = set()
                seen_selection_ranks: set[tuple[str, int]] = set()
                for c_idx, crec in enumerate(cand_recs):
                    if not isinstance(crec, Mapping):
                        violations.append(f"external_sampling_history.candidate_records[{c_idx}] must be a mapping.")
                        error_codes.append("INVALID_SAMPLING_HISTORY")
                        continue
                    cid = crec.get("candidate_id")
                    if not isinstance(cid, str) or not cid.strip():
                        violations.append(f"external_sampling_history.candidate_records[{c_idx}] missing candidate_id.")
                        error_codes.append("INVALID_SAMPLING_HISTORY")
                    elif cid in seen_cand_ids:
                        violations.append(f"Duplicate candidate_id '{cid}' in external_sampling_history.candidate_records.")
                        error_codes.append("DUPLICATE_CANDIDATE_ID")
                    else:
                        seen_cand_ids.add(cid)

                    crank = crec.get("selection_rank")
                    stratum = str(crec.get("sampling_stratum_id") or "__GLOBAL__")
                    if isinstance(crank, int) and not isinstance(crank, bool) and crank >= 1:
                        rank_key = (stratum, crank)
                        if rank_key in seen_selection_ranks:
                            violations.append(
                                f"Duplicate selection_rank {crank} in stratum '{stratum}' of external_sampling_history."
                            )
                            error_codes.append("DUPLICATE_SELECTION_RANK")
                        else:
                            seen_selection_ranks.add(rank_key)
                    else:
                        violations.append(
                            f"candidate_records[{c_idx}] invalid selection_rank: {crank!r}."
                        )
                        error_codes.append("SELECTION_RANK_MISMATCH")

                    if crec.get("status") == "selected":
                        cfam = crec.get("source_family_id")
                        if not isinstance(cfam, str) or len(cfam.strip()) < 2:
                            violations.append(f"Selected candidate_records[{c_idx}] missing valid source_family_id.")
                            error_codes.append("INVALID_SAMPLING_HISTORY")
                        else:
                            cfam_norm = cfam.strip()
                            selected_fams.append(cfam_norm)
                            if isinstance(crank, int) and not isinstance(crank, bool) and crank >= 1:
                                selected_rank_by_fam[cfam_norm] = crank

                if len(selected_fams) != 6:
                    violations.append(
                        f"external_sampling_history must have exactly 6 selected candidates, got {len(selected_fams)}."
                    )
                    error_codes.append("INVALID_SELECTED_CANDIDATE_COUNT")
                if len(selected_fams) != len(set(selected_fams)):
                    violations.append("Duplicate source_family_id among selected external_sampling_history candidates.")
                    error_codes.append("DUPLICATE_SOURCE_FAMILY_ID")
                if set(selected_fams) != set(external_family_ids):
                    missing_ext_fams = sorted(set(external_family_ids) - set(selected_fams))
                    extra_sel_fams = sorted(set(selected_fams) - set(external_family_ids))
                    violations.append(
                        f"Selected external_sampling_history family set mismatch vs external tasks: "
                        f"missing={missing_ext_fams}, extra={extra_sel_fams}."
                    )
                    error_codes.append("SELECTED_FAMILY_SET_MISMATCH")
                for fam, t_rank in sorted(external_rank_by_family.items()):
                    if fam in selected_rank_by_fam and selected_rank_by_fam[fam] != t_rank:
                        violations.append(
                            f"selection_rank mismatch for external family '{fam}': "
                            f"task={t_rank} != candidate_record={selected_rank_by_fam[fam]}."
                        )
                        error_codes.append("SELECTION_RANK_MISMATCH")

    # 1. Exact category counts (3 per category = 12 total) & 1 clean control per category
    for cat in REQUIRED_CATEGORIES:
        if category_counts[cat] != 3:
            violations.append(
                f"Category '{cat}' has {category_counts[cat]} task(s), expected exactly 3."
            )
        if clean_by_category[cat] != 1:
            violations.append(
                f"Category '{cat}' has {clean_by_category[cat]} clean control(s), expected exactly 1."
            )

    # 2. Exact 3-tier author_source quotas (external=6, chatgpt=3, neon=3) & 1/3 clean control ratio
    for src, expected_n in EXPECTED_AUTHOR_QUOTAS.items():
        if author_counts[src] != expected_n:
            violations.append(
                f"Author source '{src}' has {author_counts[src]} task(s), expected exactly {expected_n}."
            )
        if clean_by_author[src] != EXPECTED_CLEAN_BY_AUTHOR[src]:
            violations.append(
                f"Author source '{src}' has {clean_by_author[src]} clean control(s), "
                f"expected exactly {EXPECTED_CLEAN_BY_AUTHOR[src]} (1/3 ratio)."
            )

    # 3. Cross-allocation dispersion constraints
    if len(categories_by_author["external"]) != 4:
        violations.append(
            f"External tasks must cover all 4 categories, got {sorted(categories_by_author['external'])}."
        )
    if len(categories_by_author["chatgpt"]) != 3:
        violations.append(
            f"ChatGPT tasks must be distributed across 3 distinct categories, got {sorted(categories_by_author['chatgpt'])}."
        )
    if len(categories_by_author["neon"]) != 3:
        violations.append(
            f"Neon tasks must be distributed across 3 distinct categories, got {sorted(categories_by_author['neon'])}."
        )

    category_summary = {
        cat: {
            "task_count": category_counts[cat],
            "clean_control_count": clean_by_category[cat],
        }
        for cat in REQUIRED_CATEGORIES
    }
    author_summary = {
        src: {
            "task_count": author_counts[src],
            "clean_control_count": clean_by_author[src],
            "categories_covered": sorted(categories_by_author[src]),
        }
        for src in VALID_AUTHOR_SOURCES
    }
    return _finalize_validation(
        violations=violations,
        category_summary=category_summary,
        author_summary=author_summary,
        total_tasks=len(tasks),
        raise_on_error=raise_on_error,
        error_codes=error_codes,
    )


def _finalize_validation(
    violations: List[str],
    category_summary: Dict[str, Any],
    author_summary: Dict[str, Any],
    total_tasks: int,
    raise_on_error: bool,
    error_codes: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    codes = sorted(set(error_codes or []))
    if violations and not codes:
        codes = ["TASK_SUITE_VALIDATION_FAILED"]
    report = {
        "passed": len(violations) == 0,
        "total_tasks": total_tasks,
        "categories": category_summary,
        "author_sources": author_summary,
        "violations": violations,
        "error_codes": codes,
    }
    if raise_on_error and violations:
        raise TaskSuiteValidationError("; ".join(violations))
    return report


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate 3-tier authoring and cross-allocation of a benchmark task suite.")
    parser.add_argument("--input", required=True, help="Path to benchmark tasks JSON.")
    args = parser.parse_args(argv)

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    report = validate_task_suite(payload, raise_on_error=False)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
