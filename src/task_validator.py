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

VALID_AUTHOR_SOURCES = ("external", "chatgpt", "neon")
EXPECTED_AUTHOR_QUOTAS = {"external": 6, "chatgpt": 3, "neon": 3}
EXPECTED_CLEAN_BY_AUTHOR = {"external": 2, "chatgpt": 1, "neon": 1}


class TaskSuiteValidationError(ValueError):
    """Raised when a benchmark task suite fails substantive 3-tier or cross-allocation checks."""


def validate_task_suite(
    suite_payload: Mapping[str, Any],
    raise_on_error: bool = False,
) -> Dict[str, Any]:
    """Validate 3-tier authoring quotas, provenance fields, and cross-allocation balance."""
    violations: List[str] = []

    if not isinstance(suite_payload, Mapping):
        violations.append("suite_payload must be a mapping.")
        return _finalize_validation(violations, {}, {}, 0, raise_on_error)

    tasks = suite_payload.get("tasks")
    if not isinstance(tasks, list) or len(tasks) == 0:
        violations.append("tasks must be a non-empty list.")
        return _finalize_validation(violations, {}, {}, 0, raise_on_error)

    seen_ids: set[str] = set()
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
        sel_rank = task.get("selection_rank")
        if isinstance(sel_rank, bool) or not isinstance(sel_rank, int) or sel_rank < 1:
            violations.append(f"Task '{task_id}' selection_rank must be int >= 1.")

        metric = task.get("primary_objective_metric")
        expected_metric = CATEGORY_TO_METRIC[category]
        if metric != expected_metric:
            violations.append(
                f"Task '{task_id}' ({category}) must use primary_objective_metric='{expected_metric}', got {metric!r}."
            )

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
    )


def _finalize_validation(
    violations: List[str],
    category_summary: Dict[str, Any],
    author_summary: Dict[str, Any],
    total_tasks: int,
    raise_on_error: bool,
) -> Dict[str, Any]:
    report = {
        "passed": len(violations) == 0,
        "total_tasks": total_tasks,
        "categories": category_summary,
        "author_sources": author_summary,
        "violations": violations,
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
