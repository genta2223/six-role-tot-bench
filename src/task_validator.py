"""Substantive benchmark task suite validator (Cycle 0R2 / BLOCKER-02).

Validates actual benchmark task suites beyond JSON Schema:
1. External unseen ratio >= 50% (author_source == "external_unseen").
2. Every one of the 4 categories has >= min_clean_controls_per_category (default 1)
   clean control task (is_clean_control == True).
3. Category counts meet minimum pilot requirements (default >= 3 per category -> 12 tasks).
4. Primary objective metric matches the category specification.
5. Unique task_id enforcement and no missing required fields.

Scientific Guards:
- AST assert == 0
- No missing value imputation
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence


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

VALID_AUTHOR_SOURCES = frozenset({"internal", "external_unseen"})


class TaskSuiteValidationError(ValueError):
    """Raised when a benchmark task suite fails substantive experimental validity checks."""


def validate_task_suite(
    suite_payload: Mapping[str, Any],
    min_external_unseen_ratio: float = 0.50,
    min_clean_controls_per_category: int = 1,
    min_tasks_per_category: int = 3,
    raise_on_error: bool = False,
) -> Dict[str, Any]:
    """Validate substantive constraints of a benchmark task suite."""
    violations: List[str] = []

    if not isinstance(suite_payload, Mapping):
        violations.append("suite_payload must be a mapping.")
        return _finalize_validation(violations, {}, 0, 0.0, raise_on_error)

    tasks = suite_payload.get("tasks")
    if not isinstance(tasks, list) or len(tasks) == 0:
        violations.append("tasks must be a non-empty list.")
        return _finalize_validation(violations, {}, 0, 0.0, raise_on_error)

    seen_ids: set[str] = set()
    category_counts: Dict[str, int] = {cat: 0 for cat in REQUIRED_CATEGORIES}
    clean_control_counts: Dict[str, int] = {cat: 0 for cat in REQUIRED_CATEGORIES}
    external_unseen_count = 0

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
            clean_control_counts[category] += 1

        author_source = task.get("author_source")
        if author_source not in VALID_AUTHOR_SOURCES:
            violations.append(f"Task '{task_id}' has invalid author_source: {author_source!r}.")
        elif author_source == "external_unseen":
            external_unseen_count += 1

        metric = task.get("primary_objective_metric")
        expected_metric = CATEGORY_TO_METRIC[category]
        if metric != expected_metric:
            violations.append(
                f"Task '{task_id}' ({category}) must use primary_objective_metric='{expected_metric}', got {metric!r}."
            )

    total_tasks = len(tasks)
    external_ratio = external_unseen_count / float(total_tasks) if total_tasks > 0 else 0.0
    if external_ratio < min_external_unseen_ratio:
        violations.append(
            f"External unseen task ratio {external_ratio:.4f} ({external_unseen_count}/{total_tasks}) "
            f"is below required minimum {min_external_unseen_ratio:.2f}."
        )

    for cat in REQUIRED_CATEGORIES:
        if category_counts[cat] < min_tasks_per_category:
            violations.append(
                f"Category '{cat}' has {category_counts[cat]} task(s), below required minimum {min_tasks_per_category}."
            )
        if clean_control_counts[cat] < min_clean_controls_per_category:
            violations.append(
                f"Category '{cat}' has {clean_control_counts[cat]} clean control(s), "
                f"below required minimum {min_clean_controls_per_category}."
            )

    category_summary = {
        cat: {
            "task_count": category_counts[cat],
            "clean_control_count": clean_control_counts[cat],
        }
        for cat in REQUIRED_CATEGORIES
    }
    return _finalize_validation(
        violations=violations,
        category_summary=category_summary,
        total_tasks=total_tasks,
        external_ratio=external_ratio,
        raise_on_error=raise_on_error,
    )


def _finalize_validation(
    violations: List[str],
    category_summary: Dict[str, Any],
    total_tasks: int,
    external_ratio: float,
    raise_on_error: bool,
) -> Dict[str, Any]:
    report = {
        "passed": len(violations) == 0,
        "total_tasks": total_tasks,
        "external_unseen_ratio": round(external_ratio, 6),
        "categories": category_summary,
        "violations": violations,
    }
    if raise_on_error and violations:
        raise TaskSuiteValidationError("; ".join(violations))
    return report


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate substantive constraints of a benchmark task suite JSON.")
    parser.add_argument("--input", required=True, help="Path to benchmark tasks JSON.")
    parser.add_argument("--min-external-ratio", type=float, default=0.50)
    parser.add_argument("--min-clean-per-category", type=int, default=1)
    parser.add_argument("--min-tasks-per-category", type=int, default=3)
    args = parser.parse_args(argv)

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    report = validate_task_suite(
        payload,
        min_external_unseen_ratio=args.min_external_ratio,
        min_clean_controls_per_category=args.min_clean_per_category,
        min_tasks_per_category=args.min_tasks_per_category,
        raise_on_error=False,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
