"""Colab CPU clean-room verifier for six-role-tot-bench (Commit 9 / C8-B01..C8-B03).

Executes isolated sealing, end-to-end production run auditing, post-experiment
commit-and-reveal verification, and unified final release gating exclusively inside
a Colab CPU runtime separated from the local implementation agent (Anti).

Supported modes:
1. --mode seal
   - Pre-flight path checks before writing 1 byte.
   - Mandatory JSON Schema (Draft 2020-12) validation via jsonschema.Draft202012Validator.
   - Substantive 12-task 3-tier cross-allocation, selection_rank uniqueness, and candidate pool SHA-256 check.
   - Strict task bundle schema validation (schemas/task_bundle_schema.json) & deterministic grader_self_test.
   - Commits all 12 artifacts, private_index, and full normalized private_suite (all validated attributes).
   - Always returns formal_release_allowed=False (sealing_allowed=True on PASS).
2. --mode audit-run
   - Verifies Stage 1 / Stage 2 locks, optional/mandatory external receipts, real policy files,
     420 saved response artifacts, rebuilt 60 units, 420-key 3-way resource/metadata match,
     planned 4-round Claude audit completeness & manifest hash, runtime repo identity, and input immutability.
   - Always returns formal_release_allowed=False when run standalone without reveal verification.
3. --mode reveal-verify
   - Verifies all 12 revealed artifacts, live suite.json against task_suite_commitment,
     re-runs Draft 2020-12 schema + substantive suite validation, and enforces 4-way task ID equality.
   - Always returns formal_release_allowed=False when run standalone.
4. --mode finalize
   - Unified release gate combining external Stage 1/2 receipts, real policy files, 420 saved responses,
     full audit-run, and full reveal-verify.
   - Returns formal_release_allowed=True ONLY when ALL 11 release gate conditions PASS.

Scientific Guards:
- AST assert == 0
- No missing value imputation
- LF-only JSON output for cross-platform SHA-256 reproducibility
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src import (  # noqa: E402
    anonymizer,
    manifest_audit,
    scoring_aggregator,
    sealed_commitment,
    task_validator,
    token_budget_checker,
)


DEFAULT_COLAB_SEALED_DIR = "/content/drive/MyDrive/six-role-tot-bench-sealed"
FORBIDDEN_PUBLIC_KEYS = frozenset(
    {
        "relative_path",
        "raw_sha256",
        "nonce_hex",
        "author_source",
        "is_clean_control",
        "prompt",
        "task_id",
        "private_index",
        "private_index_nonce_hex",
        "private_suite",
        "task_suite_nonce_hex",
        "suite_relative_path",
        "dependencies",
        "dependencies_nonce_hex",
    }
)

REQUIRED_REPO_ENTRYPOINTS: tuple[str, ...] = (
    "colab/colab_verify_pilot.py",
    "src/scoring_aggregator.py",
    "src/token_budget_checker.py",
    "src/sealed_commitment.py",
    "src/task_validator.py",
    "src/manifest_audit.py",
    "manifests/sha256_manifest.json",
)


def _is_within_directory(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _write_lf_json(path: Path, payload: Mapping[str, Any], allow_overwrite: bool = False) -> None:
    if not allow_overwrite and path.exists():
        raise FileExistsError(f"Refusing to overwrite existing production artifact: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.write_bytes(serialized.encode("utf-8"))


def _hash_existing_files(paths: Sequence[Optional[Path]]) -> Dict[str, str]:
    snapshots: Dict[str, str] = {}
    for p in paths:
        if p is not None and p.is_file():
            resolved = p.resolve()
            snapshots[resolved.name + "::" + str(len(snapshots))] = manifest_audit.compute_file_sha256(resolved)
    return snapshots


def _preflight_check_paths(
    input_paths: Sequence[tuple[str, Optional[Path]]],
    output_paths: Sequence[tuple[str, Optional[Path]]],
    private_output_paths: Sequence[tuple[str, Optional[Path]]] = (),
    sealed_root: Optional[Path] = None,
) -> tuple[List[str], List[str]]:
    """C7-B04: Check all input/output paths BEFORE writing a single byte."""
    violations: List[str] = []
    error_codes: List[str] = []

    resolved_inputs: List[tuple[str, Path]] = []
    for label, p in input_paths:
        if p is not None:
            resolved_inputs.append((label, p.resolve()))

    resolved_outputs: List[tuple[str, Path]] = []
    for label, p in output_paths:
        if p is not None:
            resolved_outputs.append((label, p.resolve()))

    for i in range(len(resolved_outputs)):
        lbl_a, path_a = resolved_outputs[i]
        for j in range(i + 1, len(resolved_outputs)):
            lbl_b, path_b = resolved_outputs[j]
            if path_a == path_b:
                violations.append(f"Output path collision between '{lbl_a}' and '{lbl_b}'.")
                error_codes.append("OUTPUT_PATH_COLLISION")

    for out_lbl, out_p in resolved_outputs:
        for in_lbl, in_p in resolved_inputs:
            if out_p == in_p:
                violations.append(f"Output path '{out_lbl}' collides with input path '{in_lbl}'.")
                error_codes.append("INPUT_OUTPUT_PATH_COLLISION")

    for out_lbl, out_p in resolved_outputs:
        if out_p.exists():
            violations.append(f"Refusing to overwrite existing output artifact for '{out_lbl}'.")
            error_codes.append("OUTPUT_ALREADY_EXISTS")

    if sealed_root is not None:
        s_root = sealed_root.resolve()
        for priv_lbl, priv_p in private_output_paths:
            if priv_p is not None and not _is_within_directory(priv_p.resolve(), s_root):
                violations.append(f"Private output '{priv_lbl}' must reside strictly inside sealed_dir.")
                error_codes.append("PRIVATE_OUTPUT_OUTSIDE_SEALED_DIR")

    return violations, sorted(set(error_codes))


def _extract_specs_from_suite(suite_payload: Mapping[str, Any]) -> List[Dict[str, Any]]:
    tasks = suite_payload.get("tasks")
    if not isinstance(tasks, list) or len(tasks) != 12:
        raise ValueError(
            f"PLAN_A_PILOT_V1 requires exactly 12 tasks in suite_payload['tasks'], got {len(tasks) if isinstance(tasks, list) else 0}."
        )
    specs: List[Dict[str, Any]] = []
    for idx, task in enumerate(tasks):
        if not isinstance(task, Mapping):
            raise ValueError(f"Task entry at index {idx} must be a mapping.")
        rel_path = task.get("artifact_relative_path")
        if not isinstance(rel_path, str) or not rel_path.strip():
            raise ValueError(
                f"Task '{task.get('task_id', idx)}' missing required 'artifact_relative_path'."
            )
        specs.append(
            {
                "task_id": task.get("task_id"),
                "category": task.get("category"),
                "relative_path": rel_path.strip(),
                "author_source": task.get("author_source"),
                "is_clean_control": task.get("is_clean_control"),
                "source_family_id": task.get("source_family_id"),
                "selection_rank": task.get("selection_rank"),
            }
        )
    return specs


def _check_public_manifest_opacity(public_manifest: Mapping[str, Any]) -> List[str]:
    violations: List[str] = []
    top_leaked = sorted(set(public_manifest.keys()) & FORBIDDEN_PUBLIC_KEYS)
    if top_leaked:
        violations.append(f"public_manifest top-level leaked private keys: {top_leaked}.")
    artifacts = public_manifest.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        violations.append("public_manifest.artifacts must be a non-empty list.")
        return violations
    for idx, entry in enumerate(artifacts):
        if not isinstance(entry, Mapping):
            violations.append(f"public_manifest.artifacts[{idx}] is not a mapping.")
            continue
        leaked = sorted(set(entry.keys()) & FORBIDDEN_PUBLIC_KEYS)
        if leaked:
            violations.append(
                f"public_manifest.artifacts[{idx}] leaked private keys: {leaked}."
            )
    return violations


def _extract_list_payload(payload: Any, list_key: str) -> List[Any]:
    if isinstance(payload, Mapping) and list_key in payload and isinstance(payload[list_key], list):
        return payload[list_key]
    if isinstance(payload, list):
        return payload
    raise ValueError(f"Expected JSON list or object containing '{list_key}' list.")


def _extract_error_code(exc: Exception, default_code: str) -> str:
    code = getattr(exc, "error_code", None)
    if isinstance(code, str) and code.strip():
        return code
    return default_code


def _extract_bundle_dependencies(
    bundle_obj: Mapping[str, Any],
    task_id: str,
) -> List[Dict[str, Any]]:
    """C9-B02: Extract all external files referenced by a task bundle (file-based grader, data, hidden tests)."""
    deps: List[Dict[str, Any]] = []
    grader = bundle_obj.get("grader")
    if isinstance(grader, Mapping) and isinstance(grader.get("file_relative_path"), str) and grader["file_relative_path"].strip():
        deps.append(
            {
                "kind": "grader_file",
                "relative_path": grader["file_relative_path"].strip(),
                "expected_sha256": grader.get("file_sha256"),
                "task_id": task_id,
            }
        )
    ext_deps = bundle_obj.get("external_dependencies")
    if isinstance(ext_deps, list):
        for item in ext_deps:
            if isinstance(item, Mapping) and isinstance(item.get("relative_path"), str) and item["relative_path"].strip():
                deps.append(
                    {
                        "kind": str(item.get("kind") or "external_dependency"),
                        "relative_path": item["relative_path"].strip(),
                        "expected_sha256": item.get("sha256"),
                        "task_id": task_id,
                    }
                )
    for opt_field in ("reference_answer_file", "hidden_tests_file", "data_file"):
        fval = bundle_obj.get(opt_field)
        if isinstance(fval, Mapping) and isinstance(fval.get("relative_path"), str) and fval["relative_path"].strip():
            deps.append(
                {
                    "kind": opt_field,
                    "relative_path": fval["relative_path"].strip(),
                    "expected_sha256": fval.get("sha256"),
                    "task_id": task_id,
                }
            )
    return deps


def _validate_candidate_pool_file(
    pool_path: Optional[Path],
    suite_payload: Mapping[str, Any],
) -> tuple[bool, List[str], List[str], Optional[Dict[str, Any]]]:
    """C9-B02: Validate mandatory candidate pool entity (existence, SHA-256, >=6 candidates, unique IDs, selected membership)."""
    if pool_path is None:
        return (
            False,
            ["PLAN_A_PILOT_V1 --mode seal requires --candidate-pool-json."],
            ["CANDIDATE_POOL_REQUIRED"],
            None,
        )
    pool_resolved = pool_path.resolve()
    if not pool_resolved.is_file():
        return (
            False,
            ["candidate_pool_json file not found."],
            ["CANDIDATE_POOL_HASH_MISMATCH"],
            None,
        )
    hist = suite_payload.get("external_sampling_history") or {}
    expected_pool_sha = hist.get("frozen_pool_sha256")
    actual_pool_sha = manifest_audit.compute_file_sha256(pool_resolved)
    if actual_pool_sha != expected_pool_sha:
        return (
            False,
            ["Frozen candidate pool file SHA-256 does not match external_sampling_history.frozen_pool_sha256."],
            ["CANDIDATE_POOL_HASH_MISMATCH"],
            None,
        )
    try:
        pool_obj = json.loads(pool_resolved.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return (
            False,
            ["candidate_pool_json is not valid UTF-8 JSON."],
            ["CANDIDATE_POOL_EMPTY"],
            None,
        )
    candidates = pool_obj.get("candidates") if isinstance(pool_obj, Mapping) else None
    if not isinstance(candidates, list) or len(candidates) < 6:
        return (
            False,
            [
                f"Candidate pool must contain at least 6 candidates, got {len(candidates) if isinstance(candidates, list) else 0}."
            ],
            ["CANDIDATE_POOL_EMPTY"],
            None,
        )
    pool_by_id: Dict[str, Mapping[str, Any]] = {}
    for c_idx, c_item in enumerate(candidates):
        if not isinstance(c_item, Mapping):
            return (
                False,
                [f"candidate_pool.candidates[{c_idx}] must be an object."],
                ["CANDIDATE_POOL_INVALID"],
                None,
            )
        cid = c_item.get("candidate_id")
        if not isinstance(cid, str) or not cid.strip():
            return (
                False,
                [f"candidate_pool.candidates[{c_idx}] missing non-empty candidate_id."],
                ["CANDIDATE_POOL_INVALID"],
                None,
            )
        if cid in pool_by_id:
            return (
                False,
                [f"Duplicate candidate_id '{cid}' in candidate_pool_json."],
                ["DUPLICATE_CANDIDATE_ID"],
                None,
            )
        pool_by_id[cid] = c_item

    selected_recs = [
        rec
        for rec in (hist.get("candidate_records") or [])
        if isinstance(rec, Mapping) and rec.get("status") == "selected"
    ]
    for s_rec in selected_recs:
        s_cid = str(s_rec.get("candidate_id", ""))
        s_fam = s_rec.get("source_family_id")
        if s_cid not in pool_by_id:
            return (
                False,
                [f"Selected candidate '{s_cid}' not found in candidate_pool_json."],
                ["SELECTED_CANDIDATE_NOT_IN_POOL"],
                None,
            )
        p_fam = pool_by_id[s_cid].get("source_family_id")
        if p_fam != s_fam:
            return (
                False,
                [
                    f"Selected candidate '{s_cid}' source_family_id mismatch vs candidate_pool_json ({s_fam!r} != {p_fam!r})."
                ],
                ["SELECTED_CANDIDATE_NOT_IN_POOL"],
                None,
            )

    return (
        True,
        [],
        [],
        {
            "candidate_count": len(candidates),
            "pool_sha256": actual_pool_sha,
        },
    )


def _resolve_and_verify_external_receipt_pins(
    registration_receipt_path: Optional[Path],
    pre_unblind_receipt_path: Optional[Path],
    expected_stage1_receipt_sha256: Optional[str] = None,
    expected_stage2_receipt_sha256: Optional[str] = None,
    external_provenance_path: Optional[Path] = None,
) -> tuple[bool, bool, List[str], List[str]]:
    """C9-B03: Verify externally pinned receipt SHA-256 values provided independently by an auditor.

    Returns (pins_valid_or_absent, external_receipt_pinned, violations, error_codes).
    """
    violations: List[str] = []
    error_codes: List[str] = []
    exp_s1 = expected_stage1_receipt_sha256
    exp_s2 = expected_stage2_receipt_sha256

    if external_provenance_path is not None:
        try:
            prov_obj = json.loads(external_provenance_path.read_text(encoding="utf-8"))
            if not isinstance(prov_obj, Mapping):
                raise ValueError("external_provenance_json must be a JSON object.")
        except (OSError, ValueError) as exc:
            return (
                False,
                False,
                [f"Failed to load external_provenance_json: {exc}"],
                ["EXTERNAL_RECEIPT_IDENTITY_MISMATCH"],
            )
        json_s1 = prov_obj.get("expected_stage1_receipt_sha256")
        json_s2 = prov_obj.get("expected_stage2_receipt_sha256")
        if json_s1 is not None:
            if exp_s1 is not None and exp_s1.lower() != str(json_s1).lower():
                violations.append("CLI --expected-stage1-receipt-sha256 conflicts with external_provenance_json.")
                error_codes.append("EXTERNAL_RECEIPT_IDENTITY_MISMATCH")
            else:
                exp_s1 = str(json_s1)
        if json_s2 is not None:
            if exp_s2 is not None and exp_s2.lower() != str(json_s2).lower():
                violations.append("CLI --expected-stage2-receipt-sha256 conflicts with external_provenance_json.")
                error_codes.append("EXTERNAL_RECEIPT_IDENTITY_MISMATCH")
            else:
                exp_s2 = str(json_s2)

    s1_pinned = False
    s2_pinned = False
    if exp_s1 is not None:
        if not scoring_aggregator._is_valid_hex(exp_s1, 64):
            violations.append("expected_stage1_receipt_sha256 must be a valid 64-char hex SHA-256.")
            error_codes.append("EXTERNAL_RECEIPT_IDENTITY_MISMATCH")
        elif registration_receipt_path is None or not registration_receipt_path.is_file():
            violations.append("Stage 1 registration receipt file missing for external pin comparison.")
            error_codes.append("EXTERNAL_RECEIPT_IDENTITY_MISMATCH")
        else:
            actual_s1_sha = manifest_audit.compute_file_sha256(registration_receipt_path)
            if actual_s1_sha != exp_s1.lower():
                violations.append(
                    "Local Stage 1 receipt SHA-256 does not match externally pinned expected_stage1_receipt_sha256."
                )
                error_codes.append("EXTERNAL_RECEIPT_IDENTITY_MISMATCH")
            else:
                s1_pinned = True

    if exp_s2 is not None:
        if not scoring_aggregator._is_valid_hex(exp_s2, 64):
            violations.append("expected_stage2_receipt_sha256 must be a valid 64-char hex SHA-256.")
            error_codes.append("EXTERNAL_RECEIPT_IDENTITY_MISMATCH")
        elif pre_unblind_receipt_path is None or not pre_unblind_receipt_path.is_file():
            violations.append("Stage 2 pre_unblind receipt file missing for external pin comparison.")
            error_codes.append("EXTERNAL_RECEIPT_IDENTITY_MISMATCH")
        else:
            actual_s2_sha = manifest_audit.compute_file_sha256(pre_unblind_receipt_path)
            if actual_s2_sha != exp_s2.lower():
                violations.append(
                    "Local Stage 2 receipt SHA-256 does not match externally pinned expected_stage2_receipt_sha256."
                )
                error_codes.append("EXTERNAL_RECEIPT_IDENTITY_MISMATCH")
            else:
                s2_pinned = True

    external_receipt_pinned = s1_pinned and s2_pinned and len(violations) == 0
    return len(violations) == 0, external_receipt_pinned, violations, sorted(set(error_codes))


def _verify_receipt_file(
    receipt_path: Optional[Path],
    expected_receipt_type: str,
    lock_payload: Mapping[str, Any],
    lock_file_path: Path,
    lock_sha_field: str,
    receipt_sha_field: str,
    error_code: str,
    expected_prereg_sha: Optional[str] = None,
) -> tuple[bool, List[str], List[str]]:
    """C8-B01: Verify an externally fixed Stage 1 / Stage 2 receipt against the lock payload and file bytes."""
    if receipt_path is None:
        return False, [f"Missing external receipt ({expected_receipt_type})."], [error_code]
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, [f"Failed to load external receipt ({expected_receipt_type})."], [error_code]
    if not isinstance(receipt, Mapping):
        return False, [f"Invalid external receipt structure ({expected_receipt_type})."], [error_code]
    if receipt.get("receipt_type") != expected_receipt_type:
        return False, [f"Unexpected receipt_type (expected {expected_receipt_type})."], [error_code]

    expected_lock_sha = lock_payload.get(lock_sha_field)
    if not expected_lock_sha or receipt.get(receipt_sha_field) != expected_lock_sha:
        return False, [f"{receipt_sha_field} does not match externally fixed receipt."], [error_code]
    if expected_prereg_sha is not None and receipt.get("preregistration_lock_sha256") != expected_prereg_sha:
        return False, ["Receipt preregistration_lock_sha256 does not match Stage 1 lock."], [error_code]
    if "lock_file_sha256" in receipt and receipt["lock_file_sha256"] is not None:
        actual_file_sha = manifest_audit.compute_file_sha256(lock_file_path)
        if receipt["lock_file_sha256"] != actual_file_sha:
            return False, ["Lock file raw SHA-256 does not match externally fixed receipt."], [error_code]
    return True, [], []


def run_seal_mode(
    sealed_dir: Path,
    suite_path: Path,
    public_out: Path,
    private_out: Path,
    deterministic_nonces: Optional[Mapping[str, bytes]] = None,
    schema_path: Optional[Path] = None,
    report_out: Optional[Path] = None,
    candidate_pool_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Validate 12-task 3-tier suite, task bundles, grader self-tests, and candidate pool, then seal."""
    sealed_root = sealed_dir.resolve()
    suite_resolved = suite_path.resolve()
    pub_resolved = public_out.resolve()
    priv_resolved = private_out.resolve()

    pf_violations, pf_codes = _preflight_check_paths(
        input_paths=[
            ("suite_json", suite_resolved),
            ("candidate_pool_json", candidate_pool_path),
        ],
        output_paths=[
            ("public_out", pub_resolved),
            ("private_out", priv_resolved),
            ("report_out", report_out),
        ],
        private_output_paths=[("private_out", priv_resolved)],
        sealed_root=sealed_root,
    )
    if not _is_within_directory(suite_resolved, sealed_root):
        pf_violations.append("suite_json input must reside strictly inside sealed_dir.")
        pf_codes = sorted(set(pf_codes) | {"SUITE_OUTSIDE_SEALED_DIR"})
    if pf_violations:
        return {
            "mode": "seal",
            "passed": False,
            "sealing_allowed": False,
            "formal_release_allowed": False,
            "error_codes": pf_codes,
            "errors": pf_violations,
        }

    try:
        suite_payload = json.loads(suite_resolved.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {
            "mode": "seal",
            "passed": False,
            "sealing_allowed": False,
            "formal_release_allowed": False,
            "error_codes": ["SUITE_JSON_LOAD_ERROR"],
            "errors": ["Failed to load suite_json."],
        }

    schema_validation = task_validator.validate_against_tasks_schema(
        suite_payload, schema_path=schema_path, raise_on_error=False, require_draft202012=True
    )
    if not schema_validation["passed"]:
        return {
            "mode": "seal",
            "passed": False,
            "sealing_allowed": False,
            "formal_release_allowed": False,
            "schema_validation": {
                "passed": False,
                "schema_draft": "2020-12",
                "violation_count": len(schema_validation["violations"]),
            },
            "error_codes": schema_validation.get("error_codes") or ["TASKS_SCHEMA_VIOLATION"],
            "errors": ["Task suite failed JSON Schema (Draft 2020-12) validation; sealing aborted."],
        }

    suite_validation = task_validator.validate_task_suite(
        suite_payload, raise_on_error=False, require_sampling_history=True
    )
    if not suite_validation["passed"]:
        return {
            "mode": "seal",
            "passed": False,
            "sealing_allowed": False,
            "formal_release_allowed": False,
            "schema_validation": {"passed": True, "schema_draft": "2020-12"},
            "task_suite_validation": suite_validation,
            "error_codes": suite_validation.get("error_codes") or ["TASK_SUITE_VALIDATION_FAILED"],
            "errors": ["Task suite failed 3-tier / cross-allocation / sampling-history validation; sealing aborted."],
        }

    # C8-B02 & C9-B02: Mandatory candidate pool entity verification in PLAN_A_PILOT_V1
    pool_ok, pool_v, pool_c, pool_info = _validate_candidate_pool_file(candidate_pool_path, suite_payload)
    if not pool_ok:
        return {
            "mode": "seal",
            "passed": False,
            "sealing_allowed": False,
            "formal_release_allowed": False,
            "schema_validation": {"passed": True, "schema_draft": "2020-12"},
            "task_suite_validation": suite_validation,
            "error_codes": pool_c,
            "errors": pool_v,
        }
    candidate_pool_verified = True

    # C7-B03, C8-B02 & C9-B02: Validate all 12 sealed artifact files + run deterministic grader_self_test + collect dependencies
    bundle_violations: List[str] = []
    bundle_error_codes: List[str] = []
    artifact_task_ids: set[str] = set()
    suite_task_ids: set[str] = set()
    total_self_test_cases = 0
    hidden_test_summary = {
        "declared_count": 0,
        "executed_count": 0,
        "passed_count": 0,
        "skipped_count": 0,
    }
    dependency_specs: List[Dict[str, Any]] = []
    if candidate_pool_path is not None and _is_within_directory(candidate_pool_path.resolve(), sealed_root):
        dependency_specs.append(
            {
                "dependency_id": "D_CANDIDATE_POOL",
                "kind": "candidate_pool",
                "relative_path": candidate_pool_path.resolve().relative_to(sealed_root).as_posix(),
                "expected_sha256": (suite_payload.get("external_sampling_history") or {}).get("frozen_pool_sha256"),
                "task_id": None,
            }
        )

    for idx, task in enumerate(suite_payload.get("tasks") or []):
        tid = str(task.get("task_id", f"task_{idx}"))
        suite_task_ids.add(tid)
        rel_path = str(task.get("artifact_relative_path", "")).strip()
        full_art_path = (sealed_root / rel_path).resolve()
        if not _is_within_directory(full_art_path, sealed_root):
            bundle_violations.append(f"Artifact[{idx}] path escapes sealed_dir.")
            bundle_error_codes.append("SEALED_PATH_ESCAPE")
            continue
        if not full_art_path.is_file():
            bundle_violations.append(f"Artifact[{idx}] file not found inside sealed_dir.")
            bundle_error_codes.append("ARTIFACT_FILE_MISSING")
            continue
        try:
            bundle_obj = json.loads(full_art_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            bundle_violations.append(f"Artifact[{idx}] is not valid UTF-8 JSON.")
            bundle_error_codes.append("INVALID_TASK_BUNDLE_SCHEMA")
            continue
        b_rep = task_validator.validate_task_bundle_file(
            bundle_obj,
            suite_task=task,
            context=f"artifact[{idx}]",
            sealed_root=sealed_root,
            require_draft202012=True,
        )
        if not b_rep["passed"]:
            bundle_violations.extend(b_rep["violations"])
            bundle_error_codes.extend(b_rep["error_codes"])
            continue
        if b_rep.get("task_id"):
            artifact_task_ids.add(str(b_rep["task_id"]))

        st_rep = task_validator.run_grader_self_test(
            bundle_obj, context=f"artifact[{idx}]", sealed_root=sealed_root
        )
        ht_rep = st_rep.get("hidden_test_self_verification") or {}
        hidden_test_summary["declared_count"] += int(ht_rep.get("declared_count", 0))
        hidden_test_summary["executed_count"] += int(ht_rep.get("executed_count", 0))
        hidden_test_summary["passed_count"] += int(ht_rep.get("passed_count", 0))
        hidden_test_summary["skipped_count"] += int(ht_rep.get("skipped_count", 0))
        if not st_rep["passed"]:
            bundle_violations.extend(st_rep["violations"])
            bundle_error_codes.extend(st_rep["error_codes"])
        else:
            total_self_test_cases += int(st_rep["checked_cases"])
            for dep in _extract_bundle_dependencies(bundle_obj, tid):
                dependency_specs.append(
                    {
                        "dependency_id": f"D{len(dependency_specs) + 1:04d}",
                        **dep,
                    }
                )

    if bundle_violations:
        return {
            "mode": "seal",
            "passed": False,
            "sealing_allowed": False,
            "formal_release_allowed": False,
            "schema_validation": {"passed": True, "schema_draft": "2020-12"},
            "task_suite_validation": suite_validation,
            "hidden_test_self_verification": hidden_test_summary,
            "error_codes": sorted(set(bundle_error_codes)),
            "errors": bundle_violations,
        }

    if artifact_task_ids != suite_task_ids or len(suite_task_ids) != 12:
        return {
            "mode": "seal",
            "passed": False,
            "sealing_allowed": False,
            "formal_release_allowed": False,
            "error_codes": ["SEAL_TASK_SET_MISMATCH"],
            "errors": ["Task ID set mismatch between suite.json and sealed artifact bundles."],
        }

    try:
        artifact_specs = _extract_specs_from_suite(suite_payload)
        suite_rel_posix = suite_resolved.relative_to(sealed_root).as_posix()
        public_manifest, private_manifest = sealed_commitment.create_sealed_manifests(
            artifact_specs=artifact_specs,
            base_dir=sealed_root,
            deterministic_nonces=deterministic_nonces,
            suite_payload=suite_payload,
            suite_relative_path=suite_rel_posix,
            dependency_specs=dependency_specs,
        )
    except (OSError, ValueError, sealed_commitment.SealedCommitmentError) as exc:
        err_msg = str(exc)
        err_code = "DUPLICATE_SEALED_ARTIFACT" if "Duplicate artifact file" in err_msg else "SEAL_COMMITMENT_ERROR"
        return {
            "mode": "seal",
            "passed": False,
            "sealing_allowed": False,
            "formal_release_allowed": False,
            "schema_validation": {"passed": True, "schema_draft": "2020-12"},
            "task_suite_validation": suite_validation,
            "error_codes": [err_code],
            "errors": [err_msg],
        }

    if public_manifest.get("artifact_count") != 12:
        return {
            "mode": "seal",
            "passed": False,
            "sealing_allowed": False,
            "formal_release_allowed": False,
            "error_codes": ["INVALID_ARTIFACT_COUNT"],
            "errors": [f"Expected exactly 12 sealed artifacts, got {public_manifest.get('artifact_count')}."],
        }

    opacity_violations = _check_public_manifest_opacity(public_manifest)
    if opacity_violations:
        return {
            "mode": "seal",
            "passed": False,
            "sealing_allowed": False,
            "formal_release_allowed": False,
            "error_codes": ["PUBLIC_MANIFEST_OPACITY_VIOLATION"],
            "errors": opacity_violations,
        }

    _write_lf_json(pub_resolved, public_manifest, allow_overwrite=False)
    _write_lf_json(priv_resolved, private_manifest, allow_overwrite=False)

    return {
        "mode": "seal",
        "passed": True,
        "sealing_allowed": True,
        "formal_release_allowed": False,
        "scheme": sealed_commitment.SCHEME_ID,
        "artifact_count": public_manifest["artifact_count"],
        "grader_self_test_cases_passed": total_self_test_cases,
        "hidden_test_self_verification": hidden_test_summary,
        "candidate_pool_verified": candidate_pool_verified,
        "candidate_pool_count": pool_info["candidate_count"] if pool_info else 0,
        "dependencies_sealed_count": len(dependency_specs),
        "public_manifest_sha256": public_manifest["public_manifest_sha256"],
        "private_index_commitment": public_manifest["private_index_commitment"],
        "task_suite_commitment": public_manifest["task_suite_commitment"],
        "dependencies_commitment": public_manifest.get("dependencies_commitment"),
        "public_out": pub_resolved.name,
        "private_manifest_written_in_sealed_dir": True,
        "schema_validation": {"passed": True, "schema_draft": "2020-12"},
        "task_suite_validation": suite_validation,
        "error_codes": [],
        "errors": [],
    }


def _count_submitted_entries(payload: Any) -> tuple[int, int]:
    units = payload["units"] if isinstance(payload, Mapping) and "units" in payload else payload
    if not isinstance(units, list):
        return 0, 0
    rec_count = 0
    for u in units:
        if isinstance(u, Mapping) and isinstance(u.get("groups"), Mapping):
            rec_count += len(u["groups"])
    return len(units), rec_count


def run_audit_run_mode(
    budget_path: Path,
    unblinded_units_path: Path,
    pre_unblind_lock_path: Path,
    prereg_lock_path: Optional[Path],
    repo_root: Optional[Path] = REPO_ROOT,
    drift_threshold: float = token_budget_checker.DEFAULT_DRIFT_THRESHOLD,
    execution_path: Optional[Path] = None,
    objective_scores_path: Optional[Path] = None,
    packets_path: Optional[Path] = None,
    raw_scores_path: Optional[Path] = None,
    guesses_path: Optional[Path] = None,
    blind_keys_path: Optional[Path] = None,
    claude_audit_path: Optional[Path] = None,
    registration_receipt_path: Optional[Path] = None,
    pre_unblind_receipt_path: Optional[Path] = None,
    analysis_plan_file: Optional[Path] = None,
    sampling_protocol_file: Optional[Path] = None,
    exclusion_policy_file: Optional[Path] = None,
    responses_path: Optional[Path] = None,
    require_external_provenance: bool = False,
    expected_stage1_receipt_sha256: Optional[str] = None,
    expected_stage2_receipt_sha256: Optional[str] = None,
    external_provenance_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run clean-room PLAN_A_PILOT_V1 evidence-bound audit. Standalone audit-run always sets formal_release_allowed=False."""
    violations: List[str] = []
    error_codes: List[str] = []
    budget_report: Optional[Dict[str, Any]] = None
    primary_all_attempts: Optional[Dict[str, Any]] = None
    sensitivity_preregistered: Optional[Dict[str, Any]] = None
    repo_audit: Optional[Dict[str, Any]] = None
    claude_audit_report: Optional[Dict[str, Any]] = None
    prereg_lock: Optional[Dict[str, Any]] = None
    pre_lock: Optional[Dict[str, Any]] = None
    execution_records: Optional[List[Dict[str, Any]]] = None
    budget_records: Optional[List[Dict[str, Any]]] = None
    objective_score_records: Optional[List[Dict[str, Any]]] = None
    blind_packets: Optional[List[Dict[str, Any]]] = None
    raw_rater_scores: Optional[List[Dict[str, Any]]] = None
    guess_records: Optional[List[Dict[str, Any]]] = None
    blind_key_maps: Optional[List[Dict[str, Any]]] = None
    saved_response_records: Optional[List[Dict[str, Any]]] = None

    submitted_units = 0
    submitted_records = 0

    prereg_receipt_verified = False
    pre_unblind_receipt_verified = False
    external_receipt_pinned = False
    policy_entities_verified = False
    evidence_rebuild_verified = False
    resource_integrity_verified = False

    all_input_paths: List[Optional[Path]] = [
        budget_path,
        unblinded_units_path,
        pre_unblind_lock_path,
        prereg_lock_path,
        execution_path,
        objective_scores_path,
        packets_path,
        raw_scores_path,
        guesses_path,
        blind_keys_path,
        claude_audit_path,
        registration_receipt_path,
        pre_unblind_receipt_path,
        analysis_plan_file,
        sampling_protocol_file,
        exclusion_policy_file,
        responses_path,
        external_provenance_path,
    ]
    before_hashes = _hash_existing_files(all_input_paths)

    # 1. Stage 1 preregistration_lock entity
    if prereg_lock_path is None:
        violations.append("Stage 1 preregistration_lock.json is mandatory for formal audit-run.")
        error_codes.append("STAGE1_LOCK_MISSING")
    else:
        try:
            prereg_lock = json.loads(prereg_lock_path.read_text(encoding="utf-8"))
            scoring_aggregator.verify_preregistration_lock(
                prereg_lock, require_production_profile=True
            )
        except (OSError, ValueError, scoring_aggregator.ScoringAggregationError) as exc:
            violations.append(f"Stage 1 preregistration_lock error: {exc}")
            error_codes.append(_extract_error_code(exc, "STAGE1_LOCK_INVALID"))
            prereg_lock = None

    # 1b. C8-B01: External Stage 1 registration receipt verification
    if prereg_lock is not None and prereg_lock_path is not None:
        if registration_receipt_path is not None or require_external_provenance:
            r1_ok, r1_v, r1_c = _verify_receipt_file(
                receipt_path=registration_receipt_path,
                expected_receipt_type="stage1_preregistration_receipt",
                lock_payload=prereg_lock,
                lock_file_path=prereg_lock_path,
                lock_sha_field="preregistration_lock_sha256",
                receipt_sha_field="preregistration_lock_sha256",
                error_code="STAGE1_RECEIPT_MISMATCH",
            )
            prereg_receipt_verified = r1_ok
            violations.extend(r1_v)
            error_codes.extend(r1_c)

    # 1c. C8-B01: Real policy entity files SHA-256 verification (forbids dummy '0'*64 hashes)
    if prereg_lock is not None:
        policy_pairs = (
            ("analysis_plan_file", analysis_plan_file, "analysis_plan_sha256"),
            ("sampling_protocol_file", sampling_protocol_file, "sampling_protocol_sha256"),
            ("exclusion_policy_file", exclusion_policy_file, "exclusion_policy_sha256"),
        )
        any_policy_supplied = any(p is not None for _, p, _ in policy_pairs)
        if any_policy_supplied or require_external_provenance:
            all_pol_ok = True
            for p_lbl, p_path, lock_key in policy_pairs:
                if p_path is None or not p_path.is_file() or p_path.stat().st_size == 0:
                    all_pol_ok = False
                    violations.append(f"Missing or empty real policy entity file for '{p_lbl}'.")
                    error_codes.append("POLICY_ENTITY_MISMATCH")
                    continue
                actual_p_sha = manifest_audit.compute_file_sha256(p_path)
                if actual_p_sha != prereg_lock.get(lock_key):
                    all_pol_ok = False
                    violations.append(
                        f"Policy entity file '{p_lbl}' SHA-256 does not match Stage 1 '{lock_key}'."
                    )
                    error_codes.append("POLICY_ENTITY_MISMATCH")
            policy_entities_verified = all_pol_ok

    # 2. C7-B02: --execution-json is MANDATORY
    if execution_path is None:
        violations.append("PLAN_A_PILOT_V1 requires --execution-json for 420-record three-way verification.")
        error_codes.append("MISSING_EXECUTION_LOG")
    else:
        try:
            exec_payload = json.loads(execution_path.read_text(encoding="utf-8"))
            execution_records = _extract_list_payload(exec_payload, "units")
        except (OSError, ValueError) as exc:
            violations.append(f"Execution log load error: {exc}")
            error_codes.append("EXECUTION_LOG_LOAD_ERROR")

    # 3. C7-B01: Locked primary evidence files
    evidence_specs = (
        ("objective_scores_json", objective_scores_path, "units"),
        ("packets_json", packets_path, "packets"),
        ("raw_scores_json", raw_scores_path, "raw_scores"),
        ("guesses_json", guesses_path, "guesses"),
        ("blind_keys_json", blind_keys_path, "blind_keys"),
    )
    loaded_evidence: Dict[str, List[Dict[str, Any]]] = {}
    for ev_name, ev_path, list_key in evidence_specs:
        if ev_path is None:
            violations.append(f"PLAN_A_PILOT_V1 requires locked evidence input '--{ev_name.replace('_', '-')}'.")
            error_codes.append("MISSING_LOCKED_EVIDENCE")
        else:
            try:
                raw_ev = json.loads(ev_path.read_text(encoding="utf-8"))
                loaded_evidence[ev_name] = _extract_list_payload(raw_ev, list_key)
            except (OSError, ValueError) as exc:
                violations.append(f"Failed to load {ev_name}: {exc}")
                error_codes.append("EVIDENCE_LOAD_ERROR")

    objective_score_records = loaded_evidence.get("objective_scores_json")
    blind_packets = loaded_evidence.get("packets_json")
    raw_rater_scores = loaded_evidence.get("raw_scores_json")
    guess_records = loaded_evidence.get("guesses_json")
    blind_key_maps = loaded_evidence.get("blind_keys_json")

    # 3b. C8-B01: Saved 420 response artifacts hash check
    if responses_path is not None:
        try:
            resp_payload = json.loads(responses_path.read_text(encoding="utf-8"))
            if isinstance(resp_payload, Mapping) and "responses" in resp_payload:
                saved_response_records = _extract_list_payload(resp_payload, "responses")
            else:
                saved_response_records = _extract_list_payload(resp_payload, "units")
        except (OSError, ValueError) as exc:
            violations.append(f"Failed to load saved responses JSON: {exc}")
            error_codes.append("RESPONSE_ARTIFACT_HASH_MISMATCH")
    elif require_external_provenance:
        violations.append("Final release requires --responses-json for 420 saved response hash verification.")
        error_codes.append("RESPONSE_ARTIFACT_HASH_MISMATCH")

    # 4. Budget audit
    budget_matching_status = "ERROR"
    try:
        budget_payload = json.loads(budget_path.read_text(encoding="utf-8"))
        b_units, b_recs = _count_submitted_entries(budget_payload)
        submitted_units = max(submitted_units, b_units)
        submitted_records = max(submitted_records, b_recs)
        budget_records = _extract_list_payload(budget_payload, "units")
        budget_report = token_budget_checker.audit_suite_budget(
            records=budget_records,
            require_unmatched_baselines=True,
            drift_threshold=drift_threshold,
            profile_id="PLAN_A_PILOT_V1",
            preregistration_lock=prereg_lock,
        )
        budget_matching_status = str(budget_report["overall_status"])
        if budget_matching_status != "PASS":
            violations.append(
                f"Budget audit failed: claim_scope={budget_report['claim_scope']}, "
                f"failed_units={budget_report['failed_units']}."
            )
            error_codes.append("BUDGET_DRIFT_VIOLATION")
        if not budget_report.get("formal_opt_available", False):
            violations.append(
                "Formal OPT / token Pareto unavailable (unobservable reasoning_tokens billed separately without provider total)."
            )
            error_codes.append("FORMAL_OPT_UNAVAILABLE")
    except (OSError, ValueError, token_budget_checker.TokenBudgetError) as exc:
        violations.append(f"Budget audit error: {exc}")
        if isinstance(exc, token_budget_checker.DuplicateBudgetRecordError):
            error_codes.append("DUPLICATE_BUDGET_RECORD")
        elif isinstance(exc, token_budget_checker.BudgetConditionMismatchError):
            error_codes.append("BUDGET_CONDITION_MISMATCH")
        else:
            error_codes.append("BUDGET_AUDIT_ERROR")

    # 5. Scoring rebuild from locked evidence + Stage 2 receipt + 420-key 3-way verification
    try:
        units_payload = json.loads(unblinded_units_path.read_text(encoding="utf-8"))
        u_units, u_recs = _count_submitted_entries(units_payload)
        submitted_units = max(submitted_units, u_units)
        submitted_records = max(submitted_records, u_recs)
        submitted_units_list = _extract_list_payload(units_payload, "units")
        pre_lock = json.loads(pre_unblind_lock_path.read_text(encoding="utf-8"))

        # C8-B01: External Stage 2 pre_unblind receipt verification
        if prereg_lock is not None and (pre_unblind_receipt_path is not None or require_external_provenance):
            r2_ok, r2_v, r2_c = _verify_receipt_file(
                receipt_path=pre_unblind_receipt_path,
                expected_receipt_type="stage2_pre_unblind_receipt",
                lock_payload=pre_lock,
                lock_file_path=pre_unblind_lock_path,
                lock_sha_field="lock_sha256",
                receipt_sha_field="pre_unblind_lock_sha256",
                error_code="STAGE2_RECEIPT_MISMATCH",
                expected_prereg_sha=prereg_lock.get("preregistration_lock_sha256"),
            )
            pre_unblind_receipt_verified = r2_ok
            violations.extend(r2_v)
            error_codes.extend(r2_c)

        if prereg_lock is not None:
            if budget_report is not None and execution_records is not None:
                scoring_aggregator.cross_verify_budget_and_scoring(
                    budget_audit_report=budget_report,
                    unblinded_units=submitted_units_list,
                    preregistration_lock=prereg_lock,
                    execution_records=execution_records,
                    objective_score_records=objective_score_records,
                )
                if saved_response_records is not None and objective_score_records is not None:
                    scoring_aggregator.verify_saved_responses_against_execution(
                        saved_response_records=saved_response_records,
                        execution_records=execution_records,
                        objective_score_records=objective_score_records,
                        preregistration_lock=prereg_lock,
                    )
                resource_integrity_verified = True

            if (
                execution_records is not None
                and budget_records is not None
                and objective_score_records is not None
                and blind_packets is not None
                and raw_rater_scores is not None
                and guess_records is not None
                and blind_key_maps is not None
            ):
                rebuilt_units = scoring_aggregator.rebuild_units_from_locked_evidence(
                    preregistration_lock=prereg_lock,
                    pre_unblind_lock=pre_lock,
                    execution_records=execution_records,
                    budget_records=budget_records,
                    objective_score_records=objective_score_records,
                    blind_packets=blind_packets,
                    raw_rater_scores=raw_rater_scores,
                    guess_records=guess_records,
                    blind_key_maps=blind_key_maps,
                    submitted_units=submitted_units_list,
                )
                evidence_rebuild_verified = True
                primary_all_attempts = scoring_aggregator.compute_suite_statistics(
                    unblinded_units=rebuilt_units,
                    pre_unblind_lock=pre_lock,
                    preregistration_lock=prereg_lock,
                    require_production_profile=True,
                    ignore_exclusions=True,
                )
                sensitivity_preregistered = scoring_aggregator.compute_suite_statistics(
                    unblinded_units=rebuilt_units,
                    pre_unblind_lock=pre_lock,
                    preregistration_lock=prereg_lock,
                    require_production_profile=True,
                    ignore_exclusions=False,
                )
    except (OSError, ValueError, scoring_aggregator.ScoringAggregationError) as exc:
        violations.append(f"Scoring / evidence integrity error: {exc}")
        error_codes.append(_extract_error_code(exc, "SCORING_INTEGRITY_ERROR"))

    # 6. C7-B05 & C8-B03: Claude planned 4-round audit log completeness, reasons, & manifest hash binding
    claude_audit_ok = True
    if prereg_lock is not None:
        claude_policy = prereg_lock.get("claude_audit_policy") or {}
        if claude_policy.get("enabled") is True:
            if claude_audit_path is None:
                claude_audit_ok = False
                violations.append("Stage 1 claude_audit_policy.enabled=True requires --claude-audit-json.")
                error_codes.append("MISSING_CLAUDE_AUDIT_LOG")
            else:
                try:
                    claude_payload = json.loads(claude_audit_path.read_text(encoding="utf-8"))
                    claude_logs = _extract_list_payload(claude_payload, "audit_logs")
                    claude_audit_report = scoring_aggregator.validate_claude_spot_audit_logs(
                        claude_logs,
                        raise_on_error=False,
                        expected_commit_sha=prereg_lock.get("code_commit_sha"),
                        claude_audit_policy=claude_policy,
                        raw_rater_scores=raw_rater_scores,
                        require_planned_rounds=True,
                    )
                    if not claude_audit_report["passed"]:
                        claude_audit_ok = False
                        violations.extend(claude_audit_report["violations"])
                        error_codes.extend(claude_audit_report.get("error_codes") or ["CLAUDE_AUDIT_POLICY_VIOLATION"])

                    # C8-B03: Verify Claude audit logs manifest hashes against Stage 1 & Stage 2 locks
                    if pre_lock is not None:
                        expected_s2_claude_sha = pre_lock.get("claude_audit_manifest_sha256")
                        actual_s2_claude_sha = scoring_aggregator.compute_canonical_sha256(claude_logs)
                        if not expected_s2_claude_sha or actual_s2_claude_sha != expected_s2_claude_sha:
                            claude_audit_ok = False
                            violations.append(
                                "Claude audit logs SHA-256 does not match Stage 2 claude_audit_manifest_sha256."
                            )
                            error_codes.append("CLAUDE_AUDIT_MANIFEST_MISMATCH")

                    expected_s1_claude_sha = prereg_lock.get("prereg_claude_audit_manifest_sha256")
                    if not expected_s1_claude_sha or not scoring_aggregator._is_valid_hex(expected_s1_claude_sha, 64):
                        claude_audit_ok = False
                        violations.append(
                            "Stage 1 prereg_claude_audit_manifest_sha256 is mandatory when claude_audit_policy.enabled=True."
                        )
                        error_codes.append("PREREG_CLAUDE_MANIFEST_MISSING")
                    else:
                        prereg_rounds = [
                            lg for lg in claude_logs
                            if isinstance(lg, Mapping) and lg.get("audit_round") in (1, 2)
                        ]
                        actual_s1_claude_sha = scoring_aggregator.compute_canonical_sha256(prereg_rounds)
                        if actual_s1_claude_sha != expected_s1_claude_sha:
                            claude_audit_ok = False
                            violations.append(
                                "Pre-registration Claude audit rounds (1..2) SHA-256 does not match Stage 1 prereg_claude_audit_manifest_sha256."
                            )
                            error_codes.append("CLAUDE_AUDIT_MANIFEST_MISMATCH")
                except (OSError, ValueError) as exc:
                    claude_audit_ok = False
                    violations.append(f"Failed to load Claude audit log JSON: {exc}")
                    error_codes.append("CLAUDE_AUDIT_LOAD_ERROR")

    # 6b. C9-B03: External receipt pinning verification (separate local_receipt_consistent vs external_receipt_pinned)
    ext_pins_ok, external_receipt_pinned, pin_v, pin_c = _resolve_and_verify_external_receipt_pins(
        registration_receipt_path=registration_receipt_path,
        pre_unblind_receipt_path=pre_unblind_receipt_path,
        expected_stage1_receipt_sha256=expected_stage1_receipt_sha256,
        expected_stage2_receipt_sha256=expected_stage2_receipt_sha256,
        external_provenance_path=external_provenance_path,
    )
    if not ext_pins_ok:
        violations.extend(pin_v)
        error_codes.extend(pin_c)
    local_receipt_consistent = bool(prereg_receipt_verified and pre_unblind_receipt_verified)

    # 7. C7-B04: Mandatory runtime repository identity & SHA-256 manifest audit
    repo_identity_ok = False
    if repo_root is None:
        violations.append("Repository guard audit (repo_root) is mandatory for PLAN_A_PILOT_V1.")
        error_codes.append("UNRELATED_REPOSITORY")
    else:
        resolved_repo = repo_root.resolve()
        if resolved_repo != REPO_ROOT.resolve():
            violations.append("Supplied --repo-root does not match runtime repository root.")
            error_codes.append("UNRELATED_REPOSITORY")
        else:
            missing_entrypoints = [
                ep for ep in REQUIRED_REPO_ENTRYPOINTS if not (resolved_repo / ep).is_file()
            ]
            if missing_entrypoints:
                violations.append(f"Repository missing required entrypoints: {missing_entrypoints}.")
                error_codes.append("UNRELATED_REPOSITORY")
            else:
                try:
                    manifest_file = resolved_repo / manifest_audit.DEFAULT_MANIFEST_REL_PATH
                    actual_code_manifest_sha = manifest_audit.compute_file_sha256(manifest_file)
                    if (
                        prereg_lock is not None
                        and actual_code_manifest_sha != prereg_lock.get("code_manifest_sha256")
                    ):
                        violations.append(
                            "manifests/sha256_manifest.json SHA-256 does not match Stage 1 code_manifest_sha256."
                        )
                        error_codes.append("CODE_MANIFEST_SHA256_MISMATCH")
                    repo_audit = manifest_audit.run_full_audit(resolved_repo)
                    if not repo_audit["overall_passed"]:
                        violations.append("Repository scientific guard / SHA-256 manifest audit failed.")
                        error_codes.append("REPO_GUARD_AUDIT_FAILED")
                    else:
                        repo_identity_ok = (
                            prereg_lock is not None
                            and actual_code_manifest_sha == prereg_lock.get("code_manifest_sha256")
                        )
                except (OSError, ValueError) as exc:
                    violations.append(f"Repository audit error: {exc}")
                    error_codes.append("REPO_GUARD_AUDIT_FAILED")

    # 8. C7-B04: Genuinely verify all input files remained byte-for-byte unchanged
    after_hashes = _hash_existing_files(all_input_paths)
    input_files_unchanged = bool(before_hashes) and (before_hashes == after_hashes)
    all_attempts_preserved = input_files_unchanged and submitted_units > 0

    non_budget_violations = [v for v in violations if not v.startswith("Budget audit failed:")]
    integrity_ok = (
        prereg_lock is not None
        and primary_all_attempts is not None
        and sensitivity_preregistered is not None
        and evidence_rebuild_verified
        and resource_integrity_verified
        and claude_audit_ok
        and repo_identity_ok
        and repo_audit is not None
        and bool(repo_audit["overall_passed"])
        and len(non_budget_violations) == 0
    )
    budget_ok = (
        budget_report is not None
        and budget_report["overall_status"] == "PASS"
        and bool(budget_report.get("formal_opt_available", False))
    )
    passed = len(violations) == 0 and integrity_ok and budget_ok and all_attempts_preserved
    integrity_status = "PASS" if integrity_ok else "FAIL"

    if not integrity_ok:
        claim_scope = "INTEGRITY_FAILED"
    elif budget_report is not None:
        claim_scope = str(budget_report["claim_scope"])
    else:
        claim_scope = "BUDGET_AUDIT_FAILED"

    sorted_codes = sorted(set(error_codes))
    if not passed and not sorted_codes:
        sorted_codes = ["AUDIT_RUN_FAILED"]

    return {
        "mode": "audit-run",
        "passed": passed,
        "analysis_integrity_passed": passed,
        "formal_release_allowed": False,
        "profile_id": "PLAN_A_PILOT_V1",
        "integrity_status": integrity_status,
        "budget_matching_status": budget_matching_status,
        "all_attempts_preserved": all_attempts_preserved,
        "input_files_verified_unchanged": input_files_unchanged,
        "submitted_units": submitted_units,
        "submitted_records": submitted_records,
        "local_receipt_consistent": local_receipt_consistent,
        "external_receipt_pinned": external_receipt_pinned,
        "provenance_checks": {
            "preregistration_receipt_verified": prereg_receipt_verified,
            "pre_unblind_receipt_verified": pre_unblind_receipt_verified,
            "local_receipt_consistent": local_receipt_consistent,
            "external_receipt_pinned": external_receipt_pinned,
            "policy_entities_verified": policy_entities_verified,
            "evidence_rebuild_verified": evidence_rebuild_verified,
            "resource_integrity_verified": resource_integrity_verified,
            "budget_claim_verified": budget_ok,
            "claude_policy_verified": claude_audit_ok,
            "repository_identity_verified": repo_identity_ok,
            "input_files_unchanged": input_files_unchanged,
        },
        "error_codes": sorted_codes,
        "violations": violations,
        "primary_all_attempts": primary_all_attempts,
        "sensitivity_preregistered": sensitivity_preregistered,
        "claim_scope": claim_scope,
        "budget_audit": budget_report,
        "scoring_audit": sensitivity_preregistered,
        "claude_audit": claude_audit_report,
        "repo_guard_audit": repo_audit,
        "errors": violations,
    }


def run_reveal_verify_mode(
    sealed_dir: Path,
    public_manifest_path: Path,
    private_manifest_path: Path,
    prereg_lock_path: Optional[Path] = None,
    suite_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Verify revealed sealed artifacts, live suite.json (schema + substantive), and 4-way task ID set equality."""
    violations: List[str] = []
    error_codes: List[str] = []
    try:
        public_manifest = json.loads(public_manifest_path.read_text(encoding="utf-8"))
        private_manifest = json.loads(private_manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {
            "mode": "reveal-verify",
            "passed": False,
            "reveal_verified": False,
            "formal_release_allowed": False,
            "error_codes": ["MANIFEST_LOAD_ERROR"],
            "violations": ["Failed to load commitment manifests."],
        }

    reveal_report = sealed_commitment.verify_reveal(
        public_manifest=public_manifest,
        private_manifest=private_manifest,
        base_dir=sealed_dir,
        raise_on_error=False,
        require_task_suite_commitment=True,
        suite_path=suite_path,
    )
    violations.extend(reveal_report["violations"])
    error_codes.extend(reveal_report.get("error_codes") or [])

    # C8-B02 & C9-B02: Re-run Draft 2020-12 Schema + substantive suite + external dependency + candidate pool re-validation
    sealed_suite_revalidated = False
    dependencies_revalidated = True
    live_suite_path = suite_path
    if live_suite_path is None and private_manifest.get("suite_relative_path"):
        live_suite_path = (sealed_dir.resolve() / str(private_manifest["suite_relative_path"])).resolve()
    if live_suite_path is not None and live_suite_path.is_file():
        try:
            live_suite_payload = json.loads(live_suite_path.read_text(encoding="utf-8"))
            schema_rep = task_validator.validate_against_tasks_schema(
                live_suite_payload, raise_on_error=False, require_draft202012=True
            )
            if not schema_rep["passed"]:
                violations.append("Revealed suite.json failed JSON Schema (Draft 2020-12) re-validation.")
                error_codes.extend(schema_rep.get("error_codes") or ["TASKS_SCHEMA_VIOLATION"])
            sub_rep = task_validator.validate_task_suite(
                live_suite_payload, raise_on_error=False, require_sampling_history=True
            )
            if not sub_rep["passed"]:
                violations.append("Revealed suite.json failed substantive 3-tier / sampling-history re-validation.")
                error_codes.extend(sub_rep.get("error_codes") or ["TASK_SUITE_VALIDATION_FAILED"])
            sealed_suite_revalidated = bool(schema_rep["passed"]) and bool(sub_rep["passed"])

            # C9-B02: Cross-verify all bundle external dependencies & candidate pool dependency
            sealed_deps_by_rel = {
                Path(str(d.get("relative_path", ""))).as_posix(): d
                for d in (private_manifest.get("dependencies") or [])
                if isinstance(d, Mapping) and d.get("relative_path")
            }
            for d_entry in (private_manifest.get("dependencies") or []):
                if isinstance(d_entry, Mapping) and d_entry.get("kind") == "candidate_pool":
                    cp_path = (sealed_dir.resolve() / str(d_entry.get("relative_path", ""))).resolve()
                    if not cp_path.is_file():
                        dependencies_revalidated = False
                        violations.append("Sealed candidate_pool dependency missing on reveal-verify.")
                        error_codes.append("SEALED_DEPENDENCY_MISSING")
                    else:
                        cp_ok, cp_v, cp_c, _ = _validate_candidate_pool_file(cp_path, live_suite_payload)
                        if not cp_ok:
                            dependencies_revalidated = False
                            violations.extend(cp_v)
                            error_codes.extend(cp_c)

            for t_idx, task in enumerate(live_suite_payload.get("tasks") or []):
                if not isinstance(task, Mapping):
                    continue
                tid = str(task.get("task_id", f"task_{t_idx}"))
                rel_p = str(task.get("artifact_relative_path", "")).strip()
                art_full = (sealed_dir.resolve() / rel_p).resolve()
                if not _is_within_directory(art_full, sealed_dir.resolve()) or not art_full.is_file():
                    continue
                try:
                    b_obj = json.loads(art_full.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                for dep in _extract_bundle_dependencies(b_obj, tid):
                    d_rel_posix = Path(dep["relative_path"]).as_posix()
                    d_full = (sealed_dir.resolve() / d_rel_posix).resolve()
                    if not _is_within_directory(d_full, sealed_dir.resolve()):
                        dependencies_revalidated = False
                        violations.append(f"{tid}: dependency path escapes sealed_dir ({d_rel_posix}).")
                        error_codes.append("SEALED_PATH_ESCAPE")
                        continue
                    if not d_full.is_file():
                        dependencies_revalidated = False
                        violations.append(f"{tid}: referenced dependency missing ({d_rel_posix}).")
                        error_codes.append("SEALED_DEPENDENCY_MISSING")
                        continue
                    actual_d_sha = manifest_audit.compute_file_sha256(d_full)
                    if dep.get("expected_sha256") and actual_d_sha != dep["expected_sha256"]:
                        dependencies_revalidated = False
                        violations.append(f"{tid}: referenced dependency SHA-256 mismatch ({d_rel_posix}).")
                        error_codes.append("SEALED_DEPENDENCY_MISMATCH")
                        continue
                    if d_rel_posix in sealed_deps_by_rel and sealed_deps_by_rel[d_rel_posix].get("raw_sha256") != actual_d_sha:
                        dependencies_revalidated = False
                        violations.append(f"{tid}: dependency SHA-256 differs from sealed dependencies manifest ({d_rel_posix}).")
                        error_codes.append("SEALED_DEPENDENCY_MISMATCH")
        except (OSError, ValueError):
            violations.append("Failed to parse revealed suite.json during re-validation.")
            error_codes.append("TASK_SUITE_COMMITMENT_MISMATCH")

    # C6-B02 & C7-B03: Mandatory Stage 1 preregistration_lock verification + 4-way task ID set equality
    prereg_lock_checked = False
    prereg_lock_match: Optional[bool] = False
    if prereg_lock_path is None:
        violations.append("Stage 1 preregistration_lock.json is mandatory for formal reveal-verify.")
        error_codes.append("STAGE1_LOCK_MISSING")
    else:
        prereg_lock_checked = True
        try:
            prereg_lock = json.loads(prereg_lock_path.read_text(encoding="utf-8"))
            scoring_aggregator.verify_preregistration_lock(
                prereg_lock, require_production_profile=True
            )
            expected_pub_sha = prereg_lock.get("public_sealed_manifest_sha256")
            actual_pub_sha = public_manifest.get("public_manifest_sha256")
            pub_match = bool(expected_pub_sha) and expected_pub_sha == actual_pub_sha
            if not pub_match:
                violations.append("preregistration_lock.public_sealed_manifest_sha256 mismatch.")
                error_codes.append("PUBLIC_MANIFEST_SHA256_MISMATCH")

            expected_idx_commit = prereg_lock.get("private_index_commitment")
            actual_idx_commit = public_manifest.get("private_index_commitment")
            idx_match = bool(expected_idx_commit) and expected_idx_commit == actual_idx_commit
            if not idx_match:
                violations.append("preregistration_lock.private_index_commitment mismatch.")
                error_codes.append("PRIVATE_INDEX_COMMITMENT_MISMATCH")

            expected_suite_commit = prereg_lock.get("task_suite_commitment")
            actual_suite_commit = public_manifest.get("task_suite_commitment")
            suite_commit_match = bool(expected_suite_commit) and expected_suite_commit == actual_suite_commit
            if not suite_commit_match:
                violations.append("preregistration_lock.task_suite_commitment mismatch.")
                error_codes.append("TASK_SUITE_COMMITMENT_MISMATCH")

            stage1_task_ids = set(prereg_lock.get("expected_task_ids") or [])
            revealed_task_ids = set(reveal_report.get("revealed_task_ids") or [])
            task_set_match = len(stage1_task_ids) == 12 and stage1_task_ids == revealed_task_ids
            if not task_set_match:
                violations.append(
                    "Stage 1 expected_task_ids does not match revealed sealed task_id set."
                )
                error_codes.append("STAGE1_TASK_SET_MISMATCH")

            prereg_lock_match = pub_match and idx_match and suite_commit_match and task_set_match
        except (OSError, ValueError, scoring_aggregator.ScoringAggregationError) as exc:
            prereg_lock_match = False
            violations.append(f"Stage 1 preregistration_lock verification failed: {exc}")
            error_codes.append(_extract_error_code(exc, "STAGE1_LOCK_INVALID"))

    passed = (
        bool(reveal_report["passed"])
        and bool(prereg_lock_match)
        and sealed_suite_revalidated
        and dependencies_revalidated
        and len(violations) == 0
    )
    sorted_codes = sorted(set(error_codes))
    if not passed and not sorted_codes:
        sorted_codes = ["REVEAL_VERIFY_FAILED"]
    return {
        "mode": "reveal-verify",
        "passed": passed,
        "reveal_verified": passed,
        "sealed_suite_verified": sealed_suite_revalidated and dependencies_revalidated and bool(reveal_report["passed"]),
        "dependencies_verified": dependencies_revalidated and bool(reveal_report["passed"]),
        "formal_release_allowed": False,
        "error_codes": sorted_codes,
        "reveal_report": reveal_report,
        "prereg_lock_checked": prereg_lock_checked,
        "prereg_lock_match": prereg_lock_match,
        "violations": violations,
    }


def _load_verified_suite_and_bundles(
    sealed_dir: Path,
    private_manifest_path: Path,
    suite_path: Optional[Path] = None,
) -> tuple[Dict[str, Mapping[str, Any]], Dict[str, Mapping[str, Any]]]:
    """Load verified task definitions and task bundle payloads keyed by task_id."""
    priv_manifest = json.loads(private_manifest_path.read_text(encoding="utf-8"))
    live_suite_path = suite_path
    if live_suite_path is None and priv_manifest.get("suite_relative_path"):
        live_suite_path = (sealed_dir.resolve() / str(priv_manifest["suite_relative_path"])).resolve()
    if live_suite_path is None or not live_suite_path.is_file():
        raise ValueError("Verified suite.json path could not be resolved for replay.")
    suite_obj = json.loads(live_suite_path.read_text(encoding="utf-8"))
    verified_tasks: Dict[str, Mapping[str, Any]] = {}
    verified_bundles: Dict[str, Mapping[str, Any]] = {}
    for task in suite_obj.get("tasks") or []:
        if not isinstance(task, Mapping) or not task.get("task_id"):
            continue
        tid = str(task["task_id"])
        verified_tasks[tid] = task
        rel_p = str(task.get("artifact_relative_path", "")).strip()
        art_full = (sealed_dir.resolve() / rel_p).resolve()
        if _is_within_directory(art_full, sealed_dir.resolve()) and art_full.is_file():
            verified_bundles[tid] = json.loads(art_full.read_text(encoding="utf-8"))
    return verified_tasks, verified_bundles


def _replay_objective_scores(
    sealed_dir: Path,
    prereg_lock: Mapping[str, Any],
    verified_bundles: Mapping[str, Mapping[str, Any]],
    saved_response_records: Sequence[Mapping[str, Any]],
    objective_score_records: Sequence[Mapping[str, Any]],
    verified_dependency_shas: Optional[Mapping[str, str]] = None,
) -> tuple[bool, Dict[str, Any], List[str], List[str]]:
    """C9-B01 & C10-B01: Re-grade all 420 saved responses through verified task bundles & verified graders."""
    exp_tasks = [str(t) for t in prereg_lock.get("expected_task_ids") or []]
    exp_reps = [str(r) for r in prereg_lock.get("expected_replication_ids") or []]
    exp_groups = [str(g) for g in prereg_lock.get("expected_objective_groups") or []]
    expected_keys = [(t, r, g) for t in exp_tasks for r in exp_reps for g in exp_groups]
    expected_count = len(expected_keys)

    try:
        resp_index = scoring_aggregator.build_unique_index(
            saved_response_records, source_name="responses", duplicate_error_code="OBJECTIVE_SCORE_REPLAY_MISMATCH"
        )
        obj_index = scoring_aggregator.build_unique_index(
            objective_score_records, source_name="objective", duplicate_error_code="OBJECTIVE_SCORE_REPLAY_MISMATCH"
        )
    except scoring_aggregator.ScoringAggregationError as exc:
        return (
            False,
            {
                "status": "FAILED",
                "expected_count": expected_count,
                "verified_count": 0,
                "mismatch_count": 0,
                "missing_count": expected_count,
                "not_run_count": 0,
            },
            [f"Objective score replay index error: {exc}"],
            ["OBJECTIVE_SCORE_REPLAY_MISMATCH"],
        )

    verified_count = 0
    mismatch_count = 0
    missing_count = 0
    violations: List[str] = []

    for tid in exp_tasks:
        bundle_obj = verified_bundles.get(tid)
        task_keys = [(tid, r, g) for r in exp_reps for g in exp_groups]
        if bundle_obj is None:
            missing_count += len(task_keys)
            violations.append(f"Missing verified task bundle for '{tid}' during objective score replay.")
            continue

        present_keys: List[tuple[str, str, str]] = []
        present_texts: List[str] = []
        present_recorded: List[float] = []
        for key in task_keys:
            r_rec = resp_index.get(key)
            o_rec = obj_index.get(key)
            if r_rec is None or o_rec is None or not isinstance(r_rec.get("response_text"), str):
                missing_count += 1
                violations.append(f"Missing response_text or objective score at {key}.")
                continue
            rec_score_raw = o_rec.get("primary_objective_score")
            if isinstance(rec_score_raw, bool) or not isinstance(rec_score_raw, (int, float)) or not math.isfinite(float(rec_score_raw)):
                missing_count += 1
                violations.append(f"Invalid recorded primary_objective_score at {key}.")
                continue
            present_keys.append(key)
            present_texts.append(r_rec["response_text"])
            present_recorded.append(float(rec_score_raw))

        if not present_keys:
            continue

        expected_grader_sha: Optional[str] = None
        grader_cfg = bundle_obj.get("grader")
        if isinstance(grader_cfg, Mapping) and isinstance(grader_cfg.get("file_relative_path"), str):
            rel_posix = Path(grader_cfg["file_relative_path"]).as_posix()
            if verified_dependency_shas and rel_posix in verified_dependency_shas:
                expected_grader_sha = verified_dependency_shas[rel_posix]
            elif grader_cfg.get("file_sha256") is not None:
                expected_grader_sha = str(grader_cfg["file_sha256"])

        try:
            recomputed_scores = task_validator.grade_saved_responses_batch(
                bundle_payload=bundle_obj,
                response_texts=present_texts,
                sealed_root=sealed_dir,
                expected_grader_sha256=expected_grader_sha,
            )
        except (OSError, ValueError, task_validator.TaskSuiteValidationError) as exc:
            mismatch_count += len(present_keys)
            violations.append(f"Objective score replay grader execution failed for '{tid}': {exc}")
            continue

        for key, recomputed, recorded in zip(present_keys, recomputed_scores, present_recorded):
            if math.isclose(recomputed, recorded, rel_tol=0.0, abs_tol=1e-12):
                verified_count += 1
            else:
                mismatch_count += 1
                if len(violations) < 10:
                    violations.append(
                        f"Objective score replay mismatch at {key}: recomputed={recomputed} != recorded={recorded}."
                    )

    passed = verified_count == expected_count and mismatch_count == 0 and missing_count == 0
    summary = {
        "status": "PASSED" if passed else "FAILED",
        "expected_count": expected_count,
        "verified_count": verified_count,
        "mismatch_count": mismatch_count,
        "missing_count": missing_count,
        "not_run_count": 0,
    }
    return passed, summary, violations, ([] if passed else ["OBJECTIVE_SCORE_REPLAY_MISMATCH"])


def _replay_blind_responses(
    prereg_lock: Mapping[str, Any],
    verified_tasks: Mapping[str, Mapping[str, Any]],
    saved_response_records: Sequence[Mapping[str, Any]],
    blind_packets: Sequence[Mapping[str, Any]],
    blind_key_maps: Sequence[Mapping[str, Any]],
) -> tuple[bool, Dict[str, Any], List[str], List[str]]:
    """C9-B01: Re-anonymize all 240 blinded responses from saved responses and verify byte-for-byte equality."""
    exp_tasks = [str(t) for t in prereg_lock.get("expected_task_ids") or []]
    exp_reps = [str(r) for r in prereg_lock.get("expected_replication_ids") or []]
    exp_blind_groups = set(str(g) for g in prereg_lock.get("expected_blinded_groups") or [])
    expected_count = len(exp_tasks) * len(exp_reps) * len(exp_blind_groups)

    try:
        resp_index = scoring_aggregator.build_unique_index(
            saved_response_records, source_name="responses", duplicate_error_code="BLIND_RESPONSE_REPLAY_MISMATCH"
        )
    except scoring_aggregator.ScoringAggregationError as exc:
        return (
            False,
            {
                "status": "FAILED",
                "expected_count": expected_count,
                "verified_count": 0,
                "mismatch_count": 0,
                "missing_count": expected_count,
                "not_run_count": 0,
            },
            [f"Blind response replay index error: {exc}"],
            ["BLIND_RESPONSE_REPLAY_MISMATCH"],
        )

    pkt_by_unit: Dict[tuple[str, str], Mapping[str, Any]] = {}
    for pkt in blind_packets:
        if isinstance(pkt, Mapping) and pkt.get("task_id") and pkt.get("replication_id"):
            pkt_by_unit[(str(pkt["task_id"]), str(pkt["replication_id"]))] = pkt

    key_by_unit: Dict[tuple[str, str], Mapping[str, Any]] = {}
    for bk in blind_key_maps:
        if isinstance(bk, Mapping) and bk.get("task_id") and bk.get("replication_id"):
            key_by_unit[(str(bk["task_id"]), str(bk["replication_id"]))] = bk

    verified_count = 0
    mismatch_count = 0
    missing_count = 0
    violations: List[str] = []

    for tid in exp_tasks:
        task_def = verified_tasks.get(tid)
        extra_terms = list(task_def.get("forbidden_leak_terms_extra") or []) if isinstance(task_def, Mapping) else []
        for rid in exp_reps:
            pkt = pkt_by_unit.get((tid, rid))
            bkey = key_by_unit.get((tid, rid))
            if pkt is None or bkey is None:
                missing_count += len(exp_blind_groups)
                violations.append(f"Missing blind packet or blind key map at ({tid}, {rid}).")
                continue
            c2g = bkey.get("candidate_to_group")
            candidates = pkt.get("candidates")
            if not isinstance(c2g, Mapping) or not isinstance(candidates, list):
                missing_count += len(exp_blind_groups)
                violations.append(f"Malformed blind packet or candidate_to_group at ({tid}, {rid}).")
                continue
            cand_by_id = {
                str(c.get("candidate_id")): c
                for c in candidates
                if isinstance(c, Mapping) and c.get("candidate_id")
            }
            for cid, gid in sorted(c2g.items()):
                if str(gid) not in exp_blind_groups:
                    continue
                cand_obj = cand_by_id.get(str(cid))
                resp_rec = resp_index.get((tid, rid, str(gid)))
                if (
                    cand_obj is None
                    or resp_rec is None
                    or not isinstance(cand_obj.get("response_markdown"), str)
                    or not isinstance(resp_rec.get("response_text"), str)
                ):
                    missing_count += 1
                    violations.append(f"Missing candidate markdown or saved response at ({tid}, {rid}, {cid}->{gid}).")
                    continue
                try:
                    recomputed_md = anonymizer.anonymize_single_response(
                        resp_rec["response_text"],
                        candidate_label=str(cid),
                        extra_forbidden_terms=extra_terms,
                    )
                except anonymizer.AnonymizationError as exc:
                    mismatch_count += 1
                    if len(violations) < 10:
                        violations.append(f"Re-anonymization failed at ({tid}, {rid}, {cid}->{gid}): {exc}")
                    continue
                submitted_md = cand_obj["response_markdown"]
                if recomputed_md.encode("utf-8") == submitted_md.encode("utf-8"):
                    verified_count += 1
                else:
                    mismatch_count += 1
                    if len(violations) < 10:
                        violations.append(
                            f"Blind response replay byte mismatch at ({tid}, {rid}, {cid}->{gid})."
                        )

    passed = verified_count == expected_count and mismatch_count == 0 and missing_count == 0
    summary = {
        "status": "PASSED" if passed else "FAILED",
        "expected_count": expected_count,
        "verified_count": verified_count,
        "mismatch_count": mismatch_count,
        "missing_count": missing_count,
        "not_run_count": 0,
    }
    return passed, summary, violations, ([] if passed else ["BLIND_RESPONSE_REPLAY_MISMATCH"])


def run_finalize_mode(
    sealed_dir: Path,
    public_manifest_path: Path,
    private_manifest_path: Path,
    budget_path: Path,
    unblinded_units_path: Path,
    pre_unblind_lock_path: Path,
    prereg_lock_path: Path,
    registration_receipt_path: Path,
    pre_unblind_receipt_path: Path,
    analysis_plan_file: Path,
    sampling_protocol_file: Path,
    exclusion_policy_file: Path,
    responses_path: Path,
    execution_path: Path,
    objective_scores_path: Path,
    packets_path: Path,
    raw_scores_path: Path,
    guesses_path: Path,
    blind_keys_path: Path,
    claude_audit_path: Optional[Path] = None,
    repo_root: Optional[Path] = REPO_ROOT,
    drift_threshold: float = token_budget_checker.DEFAULT_DRIFT_THRESHOLD,
    suite_path: Optional[Path] = None,
    expected_stage1_receipt_sha256: Optional[str] = None,
    expected_stage2_receipt_sha256: Optional[str] = None,
    external_provenance_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """C8-B01 & C9-B01..C9-B03: Unified final release gate. Returns formal_release_allowed=True ONLY when all 13 checks PASS."""
    all_inputs: List[Optional[Path]] = [
        public_manifest_path,
        private_manifest_path,
        suite_path,
        budget_path,
        unblinded_units_path,
        pre_unblind_lock_path,
        prereg_lock_path,
        registration_receipt_path,
        pre_unblind_receipt_path,
        analysis_plan_file,
        sampling_protocol_file,
        exclusion_policy_file,
        responses_path,
        execution_path,
        objective_scores_path,
        packets_path,
        raw_scores_path,
        guesses_path,
        blind_keys_path,
        claude_audit_path,
        external_provenance_path,
    ]
    before_hashes = _hash_existing_files(all_inputs)

    audit_rep = run_audit_run_mode(
        budget_path=budget_path,
        unblinded_units_path=unblinded_units_path,
        pre_unblind_lock_path=pre_unblind_lock_path,
        prereg_lock_path=prereg_lock_path,
        repo_root=repo_root,
        drift_threshold=drift_threshold,
        execution_path=execution_path,
        objective_scores_path=objective_scores_path,
        packets_path=packets_path,
        raw_scores_path=raw_scores_path,
        guesses_path=guesses_path,
        blind_keys_path=blind_keys_path,
        claude_audit_path=claude_audit_path,
        registration_receipt_path=registration_receipt_path,
        pre_unblind_receipt_path=pre_unblind_receipt_path,
        analysis_plan_file=analysis_plan_file,
        sampling_protocol_file=sampling_protocol_file,
        exclusion_policy_file=exclusion_policy_file,
        responses_path=responses_path,
        require_external_provenance=True,
        expected_stage1_receipt_sha256=expected_stage1_receipt_sha256,
        expected_stage2_receipt_sha256=expected_stage2_receipt_sha256,
        external_provenance_path=external_provenance_path,
    )
    reveal_rep = run_reveal_verify_mode(
        sealed_dir=sealed_dir,
        public_manifest_path=public_manifest_path,
        private_manifest_path=private_manifest_path,
        prereg_lock_path=prereg_lock_path,
        suite_path=suite_path,
    )

    # C9-B01 & C10-B01: Execute replay ONLY when reveal-verify and sealed suite/dependency verification PASS
    sealed_evidence_verified = (
        reveal_rep.get("passed") is True
        and reveal_rep.get("sealed_suite_verified") is True
        and reveal_rep.get("reveal_verified") is True
    )
    obj_replay_ok = False
    obj_replay_summary: Dict[str, Any] = {
        "status": "NOT_RUN",
        "reason": "SEALED_EVIDENCE_VERIFICATION_FAILED",
        "expected_count": 420,
        "verified_count": 0,
        "mismatch_count": 0,
        "missing_count": 0,
        "not_run_count": 420,
    }
    blind_replay_ok = False
    blind_replay_summary: Dict[str, Any] = {
        "status": "NOT_RUN",
        "reason": "SEALED_EVIDENCE_VERIFICATION_FAILED",
        "expected_count": 240,
        "verified_count": 0,
        "mismatch_count": 0,
        "missing_count": 0,
        "not_run_count": 240,
    }
    replay_violations: List[str] = []
    replay_codes: List[str] = []

    if sealed_evidence_verified:
        try:
            prereg_obj = json.loads(prereg_lock_path.read_text(encoding="utf-8"))
            priv_manifest_obj = json.loads(private_manifest_path.read_text(encoding="utf-8"))
            verified_dep_shas = {
                Path(str(d["relative_path"])).as_posix(): str(d["raw_sha256"])
                for d in (priv_manifest_obj.get("dependencies") or [])
                if isinstance(d, Mapping) and d.get("relative_path") and d.get("raw_sha256")
            }
            verified_tasks, verified_bundles = _load_verified_suite_and_bundles(
                sealed_dir=sealed_dir,
                private_manifest_path=private_manifest_path,
                suite_path=suite_path,
            )
            resp_raw = json.loads(responses_path.read_text(encoding="utf-8"))
            saved_resps = (
                _extract_list_payload(resp_raw, "responses")
                if isinstance(resp_raw, Mapping) and "responses" in resp_raw
                else _extract_list_payload(resp_raw, "units")
            )
            obj_units = _extract_list_payload(json.loads(objective_scores_path.read_text(encoding="utf-8")), "units")
            pkt_list = _extract_list_payload(json.loads(packets_path.read_text(encoding="utf-8")), "packets")
            bkey_list = _extract_list_payload(json.loads(blind_keys_path.read_text(encoding="utf-8")), "blind_keys")

            obj_replay_ok, obj_replay_summary, obj_v, obj_c = _replay_objective_scores(
                sealed_dir=sealed_dir,
                prereg_lock=prereg_obj,
                verified_bundles=verified_bundles,
                saved_response_records=saved_resps,
                objective_score_records=obj_units,
                verified_dependency_shas=verified_dep_shas,
            )
            replay_violations.extend(obj_v)
            replay_codes.extend(obj_c)

            blind_replay_ok, blind_replay_summary, blind_v, blind_c = _replay_blind_responses(
                prereg_lock=prereg_obj,
                verified_tasks=verified_tasks,
                saved_response_records=saved_resps,
                blind_packets=pkt_list,
                blind_key_maps=bkey_list,
            )
            replay_violations.extend(blind_v)
            replay_codes.extend(blind_c)
        except (OSError, ValueError) as exc:
            obj_replay_summary = {
                "status": "FAILED",
                "expected_count": 420,
                "verified_count": 0,
                "mismatch_count": 0,
                "missing_count": 420,
                "not_run_count": 0,
            }
            blind_replay_summary = {
                "status": "FAILED",
                "expected_count": 240,
                "verified_count": 0,
                "mismatch_count": 0,
                "missing_count": 240,
                "not_run_count": 0,
            }
            replay_violations.append(f"Replay verification setup error: {exc}")
            replay_codes.extend(["OBJECTIVE_SCORE_REPLAY_MISMATCH", "BLIND_RESPONSE_REPLAY_MISMATCH"])

    after_hashes = _hash_existing_files(all_inputs)
    all_inputs_unchanged = bool(before_hashes) and (before_hashes == after_hashes)

    prov = audit_rep.get("provenance_checks") or {}
    release_gate_checks = {
        "preregistration_receipt_verified": bool(prov.get("preregistration_receipt_verified")),
        "pre_unblind_receipt_verified": bool(prov.get("pre_unblind_receipt_verified")),
        "policy_entities_verified": bool(prov.get("policy_entities_verified")),
        "sealed_suite_verified": bool(reveal_rep.get("sealed_suite_verified")),
        "evidence_rebuild_verified": bool(prov.get("evidence_rebuild_verified")),
        "resource_integrity_verified": bool(prov.get("resource_integrity_verified")),
        "budget_claim_verified": bool(prov.get("budget_claim_verified")),
        "claude_policy_verified": bool(prov.get("claude_policy_verified")),
        "repository_identity_verified": bool(prov.get("repository_identity_verified")),
        "input_files_unchanged": all_inputs_unchanged and bool(prov.get("input_files_unchanged")),
        "reveal_verified": bool(reveal_rep.get("reveal_verified")),
        "objective_score_replay_verified": obj_replay_ok,
        "blind_response_replay_verified": blind_replay_ok,
    }

    combined_codes = sorted(
        set(audit_rep.get("error_codes") or [])
        | set(reveal_rep.get("error_codes") or [])
        | set(replay_codes)
    )
    combined_violations = (
        list(audit_rep.get("violations") or [])
        + list(reveal_rep.get("violations") or [])
        + replay_violations
    )
    formal_release_allowed = all(release_gate_checks.values()) and len(combined_codes) == 0
    local_receipt_consistent = bool(audit_rep.get("local_receipt_consistent"))
    external_receipt_pinned = bool(audit_rep.get("external_receipt_pinned"))
    publication_authorized = (
        formal_release_allowed is True
        and local_receipt_consistent is True
        and external_receipt_pinned is True
        and len(combined_codes) == 0
    )

    return {
        "mode": "finalize",
        "passed": formal_release_allowed,
        "formal_release_allowed": formal_release_allowed,
        "publication_authorized": publication_authorized,
        "profile_id": "PLAN_A_PILOT_V1",
        "local_receipt_consistent": local_receipt_consistent,
        "external_receipt_pinned": external_receipt_pinned,
        "release_gate_checks": release_gate_checks,
        "objective_score_replay": obj_replay_summary,
        "blind_response_replay": blind_replay_summary,
        "all_attempts_preserved": all_inputs_unchanged and bool(audit_rep.get("all_attempts_preserved")),
        "input_files_verified_unchanged": all_inputs_unchanged,
        "error_codes": combined_codes,
        "violations": combined_violations,
        "audit_run_report": audit_rep,
        "reveal_verify_report": reveal_rep,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Colab CPU clean-room verifier for six-role-tot-bench (Commit 9 / C8-B01..C8-B03)."
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=("seal", "audit-run", "reveal-verify", "finalize"),
        help="Clean-room operation mode.",
    )
    parser.add_argument(
        "--sealed-dir",
        default=DEFAULT_COLAB_SEALED_DIR,
        help=f"Isolated sealed directory (Colab default: {DEFAULT_COLAB_SEALED_DIR}).",
    )
    parser.add_argument("--suite-json", help="[seal / reveal-verify / finalize] Path to 12-task pilot suite JSON inside sealed-dir.")
    parser.add_argument("--candidate-pool-json", help="[seal] Frozen external candidate pool entity JSON for SHA-256 verification.")
    parser.add_argument("--public-out", help="[seal] Output path for preregistered_sealed_hashes.json.")
    parser.add_argument("--private-out", help="[seal] Output path for isolated private manifest JSON inside sealed-dir.")

    parser.add_argument("--budget-json", help="[audit-run / finalize] Path to 60-unit / 420-record budget JSON.")
    parser.add_argument("--units-json", help="[audit-run / finalize] Path to 60-unit unblinded scoring JSON.")
    parser.add_argument("--execution-json", help="[audit-run / finalize] Mandatory execution log JSON for 420-key 3-way check.")
    parser.add_argument("--objective-scores-json", help="[audit-run / finalize] Mandatory locked objective scores JSON.")
    parser.add_argument("--packets-json", help="[audit-run / finalize] Mandatory locked blinded packets JSON.")
    parser.add_argument("--raw-scores-json", help="[audit-run / finalize] Mandatory locked raw 3-rater scores JSON.")
    parser.add_argument("--guesses-json", help="[audit-run / finalize] Mandatory locked group guesses JSON.")
    parser.add_argument("--blind-keys-json", help="[audit-run / finalize] Mandatory disclosed blind key maps JSON.")
    parser.add_argument("--claude-audit-json", help="[audit-run / finalize] Claude spot-check audit logs JSON.")
    parser.add_argument("--registration-receipt-json", help="[audit-run / finalize] External Stage 1 registration receipt JSON.")
    parser.add_argument("--pre-unblind-receipt-json", help="[audit-run / finalize] External Stage 2 pre-unblind receipt JSON.")
    parser.add_argument(
        "--expected-stage1-receipt-sha256",
        help="[audit-run / finalize] Externally pinned SHA-256 of the Stage 1 registration receipt file.",
    )
    parser.add_argument(
        "--expected-stage2-receipt-sha256",
        help="[audit-run / finalize] Externally pinned SHA-256 of the Stage 2 pre-unblind receipt file.",
    )
    parser.add_argument(
        "--external-provenance-json",
        help="[audit-run / finalize] Optional externally fixed provenance JSON containing expected Stage 1/2 receipt SHA-256 pins.",
    )
    parser.add_argument("--analysis-plan-file", help="[audit-run / finalize] Real analysis plan policy file.")
    parser.add_argument("--sampling-protocol-file", help="[audit-run / finalize] Real sampling protocol policy file.")
    parser.add_argument("--exclusion-policy-file", help="[audit-run / finalize] Real exclusion policy file.")
    parser.add_argument("--responses-json", help="[audit-run / finalize] Saved 420 response artifacts JSON.")
    parser.add_argument("--pre-unblind-lock", help="[audit-run / finalize] Path to pre_unblind_lock.json.")
    parser.add_argument("--prereg-lock", help="[audit-run / reveal-verify / finalize] Mandatory path to preregistration_lock.json.")
    parser.add_argument(
        "--repo-root",
        default=str(REPO_ROOT),
        help="[audit-run / finalize] Repository root for mandatory scientific guard audit (must match runtime REPO_ROOT).",
    )
    parser.add_argument(
        "--drift-threshold",
        type=float,
        default=token_budget_checker.DEFAULT_DRIFT_THRESHOLD,
        help="[audit-run / finalize] Token budget relative drift threshold (fixed at 0.05 for PLAN_A_PILOT_V1).",
    )

    parser.add_argument("--public-manifest", help="[reveal-verify / finalize] Path to preregistered_sealed_hashes.json.")
    parser.add_argument("--private-manifest", help="[reveal-verify / finalize] Path to isolated private manifest JSON.")
    parser.add_argument("--report-out", help="Optional output path for structured JSON report (no overwrite).")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    sealed_dir = Path(args.sealed_dir)
    report_out_path = Path(args.report_out) if args.report_out else None

    if args.mode == "seal":
        if not args.suite_json or not args.public_out or not args.private_out:
            parser.error("--mode seal requires --suite-json, --public-out, and --private-out.")
        pf_v, pf_c = _preflight_check_paths(
            input_paths=[
                ("suite_json", Path(args.suite_json)),
                ("candidate_pool_json", Path(args.candidate_pool_json) if args.candidate_pool_json else None),
            ],
            output_paths=[
                ("public_out", Path(args.public_out)),
                ("private_out", Path(args.private_out)),
                ("report_out", report_out_path),
            ],
            private_output_paths=[("private_out", Path(args.private_out))],
            sealed_root=sealed_dir,
        )
        if pf_v:
            err_report = {
                "mode": "seal",
                "passed": False,
                "sealing_allowed": False,
                "formal_release_allowed": False,
                "error_codes": pf_c,
                "errors": pf_v,
            }
            print(json.dumps(err_report, ensure_ascii=False, indent=2))
            return 1
        report = run_seal_mode(
            sealed_dir=sealed_dir,
            suite_path=Path(args.suite_json),
            public_out=Path(args.public_out),
            private_out=Path(args.private_out),
            report_out=report_out_path,
            candidate_pool_path=Path(args.candidate_pool_json) if args.candidate_pool_json else None,
        )
    elif args.mode == "audit-run":
        if not args.budget_json or not args.units_json or not args.pre_unblind_lock or not args.prereg_lock:
            parser.error(
                "--mode audit-run requires --budget-json, --units-json, --pre-unblind-lock, and --prereg-lock."
            )
        in_pairs = [
            ("budget_json", Path(args.budget_json)),
            ("units_json", Path(args.units_json)),
            ("pre_unblind_lock", Path(args.pre_unblind_lock)),
            ("prereg_lock", Path(args.prereg_lock)),
            ("execution_json", Path(args.execution_json) if args.execution_json else None),
            ("objective_scores_json", Path(args.objective_scores_json) if args.objective_scores_json else None),
            ("packets_json", Path(args.packets_json) if args.packets_json else None),
            ("raw_scores_json", Path(args.raw_scores_json) if args.raw_scores_json else None),
            ("guesses_json", Path(args.guesses_json) if args.guesses_json else None),
            ("blind_keys_json", Path(args.blind_keys_json) if args.blind_keys_json else None),
            ("claude_audit_json", Path(args.claude_audit_json) if args.claude_audit_json else None),
            ("registration_receipt_json", Path(args.registration_receipt_json) if args.registration_receipt_json else None),
            ("pre_unblind_receipt_json", Path(args.pre_unblind_receipt_json) if args.pre_unblind_receipt_json else None),
            ("analysis_plan_file", Path(args.analysis_plan_file) if args.analysis_plan_file else None),
            ("sampling_protocol_file", Path(args.sampling_protocol_file) if args.sampling_protocol_file else None),
            ("exclusion_policy_file", Path(args.exclusion_policy_file) if args.exclusion_policy_file else None),
            ("responses_json", Path(args.responses_json) if args.responses_json else None),
            ("external_provenance_json", Path(args.external_provenance_json) if args.external_provenance_json else None),
        ]
        pf_v, pf_c = _preflight_check_paths(
            input_paths=in_pairs,
            output_paths=[("report_out", report_out_path)],
        )
        if pf_v:
            err_report = {
                "mode": "audit-run",
                "passed": False,
                "analysis_integrity_passed": False,
                "formal_release_allowed": False,
                "error_codes": pf_c,
                "errors": pf_v,
            }
            print(json.dumps(err_report, ensure_ascii=False, indent=2))
            return 1
        report = run_audit_run_mode(
            budget_path=Path(args.budget_json),
            unblinded_units_path=Path(args.units_json),
            pre_unblind_lock_path=Path(args.pre_unblind_lock),
            prereg_lock_path=Path(args.prereg_lock),
            repo_root=Path(args.repo_root) if args.repo_root else None,
            drift_threshold=args.drift_threshold,
            execution_path=Path(args.execution_json) if args.execution_json else None,
            objective_scores_path=Path(args.objective_scores_json) if args.objective_scores_json else None,
            packets_path=Path(args.packets_json) if args.packets_json else None,
            raw_scores_path=Path(args.raw_scores_json) if args.raw_scores_json else None,
            guesses_path=Path(args.guesses_json) if args.guesses_json else None,
            blind_keys_path=Path(args.blind_keys_json) if args.blind_keys_json else None,
            claude_audit_path=Path(args.claude_audit_json) if args.claude_audit_json else None,
            registration_receipt_path=Path(args.registration_receipt_json) if args.registration_receipt_json else None,
            pre_unblind_receipt_path=Path(args.pre_unblind_receipt_json) if args.pre_unblind_receipt_json else None,
            analysis_plan_file=Path(args.analysis_plan_file) if args.analysis_plan_file else None,
            sampling_protocol_file=Path(args.sampling_protocol_file) if args.sampling_protocol_file else None,
            exclusion_policy_file=Path(args.exclusion_policy_file) if args.exclusion_policy_file else None,
            responses_path=Path(args.responses_json) if args.responses_json else None,
            expected_stage1_receipt_sha256=args.expected_stage1_receipt_sha256,
            expected_stage2_receipt_sha256=args.expected_stage2_receipt_sha256,
            external_provenance_path=Path(args.external_provenance_json) if args.external_provenance_json else None,
        )
    elif args.mode == "reveal-verify":
        if not args.public_manifest or not args.private_manifest or not args.prereg_lock:
            parser.error(
                "--mode reveal-verify requires --public-manifest, --private-manifest, and --prereg-lock."
            )
        in_pairs = [
            ("public_manifest", Path(args.public_manifest)),
            ("private_manifest", Path(args.private_manifest)),
            ("prereg_lock", Path(args.prereg_lock)),
            ("suite_json", Path(args.suite_json) if args.suite_json else None),
        ]
        pf_v, pf_c = _preflight_check_paths(
            input_paths=in_pairs,
            output_paths=[("report_out", report_out_path)],
        )
        if pf_v:
            err_report = {
                "mode": "reveal-verify",
                "passed": False,
                "reveal_verified": False,
                "formal_release_allowed": False,
                "error_codes": pf_c,
                "errors": pf_v,
            }
            print(json.dumps(err_report, ensure_ascii=False, indent=2))
            return 1
        report = run_reveal_verify_mode(
            sealed_dir=sealed_dir,
            public_manifest_path=Path(args.public_manifest),
            private_manifest_path=Path(args.private_manifest),
            prereg_lock_path=Path(args.prereg_lock),
            suite_path=Path(args.suite_json) if args.suite_json else None,
        )
    else:
        required_finalize = (
            args.public_manifest,
            args.private_manifest,
            args.budget_json,
            args.units_json,
            args.pre_unblind_lock,
            args.prereg_lock,
            args.registration_receipt_json,
            args.pre_unblind_receipt_json,
            args.analysis_plan_file,
            args.sampling_protocol_file,
            args.exclusion_policy_file,
            args.responses_json,
            args.execution_json,
            args.objective_scores_json,
            args.packets_json,
            args.raw_scores_json,
            args.guesses_json,
            args.blind_keys_json,
        )
        if not all(required_finalize):
            parser.error(
                "--mode finalize requires --public-manifest, --private-manifest, --budget-json, --units-json, "
                "--pre-unblind-lock, --prereg-lock, --registration-receipt-json, --pre-unblind-receipt-json, "
                "--analysis-plan-file, --sampling-protocol-file, --exclusion-policy-file, --responses-json, "
                "--execution-json, --objective-scores-json, --packets-json, --raw-scores-json, --guesses-json, and --blind-keys-json."
            )
        in_pairs = [
            ("public_manifest", Path(args.public_manifest)),
            ("private_manifest", Path(args.private_manifest)),
            ("suite_json", Path(args.suite_json) if args.suite_json else None),
            ("budget_json", Path(args.budget_json)),
            ("units_json", Path(args.units_json)),
            ("pre_unblind_lock", Path(args.pre_unblind_lock)),
            ("prereg_lock", Path(args.prereg_lock)),
            ("registration_receipt_json", Path(args.registration_receipt_json)),
            ("pre_unblind_receipt_json", Path(args.pre_unblind_receipt_json)),
            ("analysis_plan_file", Path(args.analysis_plan_file)),
            ("sampling_protocol_file", Path(args.sampling_protocol_file)),
            ("exclusion_policy_file", Path(args.exclusion_policy_file)),
            ("responses_json", Path(args.responses_json)),
            ("execution_json", Path(args.execution_json)),
            ("objective_scores_json", Path(args.objective_scores_json)),
            ("packets_json", Path(args.packets_json)),
            ("raw_scores_json", Path(args.raw_scores_json)),
            ("guesses_json", Path(args.guesses_json)),
            ("blind_keys_json", Path(args.blind_keys_json)),
            ("claude_audit_json", Path(args.claude_audit_json) if args.claude_audit_json else None),
            ("external_provenance_json", Path(args.external_provenance_json) if args.external_provenance_json else None),
        ]
        pf_v, pf_c = _preflight_check_paths(
            input_paths=in_pairs,
            output_paths=[("report_out", report_out_path)],
        )
        if pf_v:
            err_report = {
                "mode": "finalize",
                "passed": False,
                "formal_release_allowed": False,
                "error_codes": pf_c,
                "errors": pf_v,
            }
            print(json.dumps(err_report, ensure_ascii=False, indent=2))
            return 1
        report = run_finalize_mode(
            sealed_dir=sealed_dir,
            public_manifest_path=Path(args.public_manifest),
            private_manifest_path=Path(args.private_manifest),
            budget_path=Path(args.budget_json),
            unblinded_units_path=Path(args.units_json),
            pre_unblind_lock_path=Path(args.pre_unblind_lock),
            prereg_lock_path=Path(args.prereg_lock),
            registration_receipt_path=Path(args.registration_receipt_json),
            pre_unblind_receipt_path=Path(args.pre_unblind_receipt_json),
            analysis_plan_file=Path(args.analysis_plan_file),
            sampling_protocol_file=Path(args.sampling_protocol_file),
            exclusion_policy_file=Path(args.exclusion_policy_file),
            responses_path=Path(args.responses_json),
            execution_path=Path(args.execution_json),
            objective_scores_path=Path(args.objective_scores_json),
            packets_path=Path(args.packets_json),
            raw_scores_path=Path(args.raw_scores_json),
            guesses_path=Path(args.guesses_json),
            blind_keys_path=Path(args.blind_keys_json),
            claude_audit_path=Path(args.claude_audit_json) if args.claude_audit_json else None,
            repo_root=Path(args.repo_root) if args.repo_root else None,
            drift_threshold=args.drift_threshold,
            suite_path=Path(args.suite_json) if args.suite_json else None,
            expected_stage1_receipt_sha256=args.expected_stage1_receipt_sha256,
            expected_stage2_receipt_sha256=args.expected_stage2_receipt_sha256,
            external_provenance_path=Path(args.external_provenance_json) if args.external_provenance_json else None,
        )

    if report_out_path is not None:
        _write_lf_json(report_out_path, report, allow_overwrite=False)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
