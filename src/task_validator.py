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
import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence


DEFAULT_TASKS_SCHEMA_PATH = Path(__file__).resolve().parents[1] / "benchmarks" / "tasks_schema.json"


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
) -> Dict[str, Any]:
    """Validate suite_payload against benchmarks/tasks_schema.json (JSON Schema Draft 2020-12)."""
    s_path = DEFAULT_TASKS_SCHEMA_PATH if schema_path is None else Path(schema_path)
    schema = json.loads(s_path.read_text(encoding="utf-8"))
    errors: List[str] = []

    try:
        from jsonschema import Draft202012Validator  # type: ignore

        validator = Draft202012Validator(schema)
        for err in sorted(validator.iter_errors(suite_payload), key=lambda e: list(e.path)):
            loc = ".".join(str(p) for p in err.path) or "$"
            errors.append(f"{loc}: {err.message}")
    except ImportError:
        _validate_schema_node(suite_payload, schema, schema, "$", errors)

    report = {
        "passed": len(errors) == 0,
        "schema_path": s_path.as_posix(),
        "schema_draft": "2020-12",
        "violations": errors,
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

        metric = task.get("primary_objective_metric")
        expected_metric = CATEGORY_TO_METRIC[category]
        if metric != expected_metric:
            violations.append(
                f"Task '{task_id}' ({category}) must use primary_objective_metric='{expected_metric}', got {metric!r}."
            )

    # C6-B04: Validate external_sampling_history when required or present
    if require_sampling_history or "external_sampling_history" in suite_payload:
        hist = suite_payload.get("external_sampling_history")
        if not isinstance(hist, Mapping):
            violations.append("Missing or invalid 'external_sampling_history' mapping.")
        else:
            pool_sha = hist.get("frozen_pool_sha256")
            if not isinstance(pool_sha, str) or len(pool_sha) != 64 or not all(
                c in "0123456789abcdef" for c in pool_sha.lower()
            ):
                violations.append("external_sampling_history.frozen_pool_sha256 must be a 64-char hex SHA-256.")
            if hist.get("sampling_seed") is None or isinstance(hist.get("sampling_seed"), bool):
                violations.append("external_sampling_history.sampling_seed must be an integer or string.")
            cand_recs = hist.get("candidate_records")
            if not isinstance(cand_recs, list) or len(cand_recs) < 6:
                violations.append("external_sampling_history.candidate_records must contain at least 6 records.")
            else:
                selected_fams: List[str] = []
                for c_idx, crec in enumerate(cand_recs):
                    if not isinstance(crec, Mapping):
                        violations.append(f"external_sampling_history.candidate_records[{c_idx}] must be a mapping.")
                        continue
                    if crec.get("status") == "selected":
                        cfam = crec.get("source_family_id")
                        if not isinstance(cfam, str) or len(cfam.strip()) < 2:
                            violations.append(f"Selected candidate_records[{c_idx}] missing valid source_family_id.")
                        else:
                            selected_fams.append(cfam.strip())
                if len(selected_fams) != len(set(selected_fams)):
                    violations.append("Duplicate source_family_id among selected external_sampling_history candidates.")
                missing_ext_fams = sorted(set(external_family_ids) - set(selected_fams))
                if missing_ext_fams:
                    violations.append(
                        f"External task source_family_id(s) not recorded as selected in external_sampling_history: {missing_ext_fams}."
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
