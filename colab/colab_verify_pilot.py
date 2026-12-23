"""Colab CPU clean-room verifier for six-role-tot-bench (Commit 8 / C7-B01..C7-B05).

Executes isolated sealing, end-to-end production run auditing, and post-experiment
commit-and-reveal verification exclusively inside a Colab CPU runtime separated from
the local implementation agent (Anti).

Supported modes:
1. --mode seal
   - Pre-flight path checks (isolation, output collision, input/output collision, no-overwrite)
     before writing 1 byte.
   - Mandatory JSON Schema (Draft 2020-12) validation via jsonschema.Draft202012Validator
     (fallback forbidden in production mode).
   - Substantive 12-task 3-tier cross-allocation & strict external_sampling_history validation
     (exact 6 selected, exact family set equality, unique candidate_id, exact selection_rank).
   - Substantive task bundle schema validation on all 12 sealed artifact files (empty '{}' forbidden).
   - Commits all 12 artifacts, private_index, and normalized private_suite (task_suite_commitment)
     via SHA256_DOMAIN_NONCE_RAW_BYTES (32-byte nonce).
2. --mode audit-run
   - Pre-flight path checks and pre/post SHA-256 verification of all input files
     (genuinely verified all_attempts_preserved).
   - Mandatory Stage 1 preregistration_lock.json (PLAN_A_PILOT_V1; default policy tag hashes forbidden).
   - Mandatory Stage 2 pre_unblind_lock.json with all 8 evidence manifest hashes.
   - Mandatory --execution-json, locked primary evidence (--objective-scores-json, --packets-json,
     --raw-scores-json, --guesses-json, --blind-keys-json), and --claude-audit-json (when enabled).
   - Rebuilds all 60 evaluation units from locked evidence via rebuild_units_from_locked_evidence()
     and enforces 100% exact field-by-field match with submitted --units-json.
   - Enforces 420-key three-way exact match (execution / budget / scoring) via build_unique_index()
     and response_sha256 == objective_score_source_sha256 binding.
   - Enforces runtime repository identity (supplied repo_root == runtime REPO_ROOT),
     code_manifest_sha256 match, required entrypoints, and manifest_audit --verify PASS.
3. --mode reveal-verify
   - Mandatory Stage 1 preregistration_lock.json verification including public_sealed_manifest_sha256,
     private_index_commitment, task_suite_commitment, and 4-way exact task ID set equality
     (T_suite == T_artifact == T_private_index == T_Stage1).

Scientific Guards:
- AST assert == 0
- No missing value imputation
- LF-only JSON output for cross-platform SHA-256 reproducibility
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src import (  # noqa: E402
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
    """C7-B04: Check all input/output paths BEFORE writing a single byte.

    Never includes private file paths in error messages (field names & error_codes only).
    """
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

    # 1. Output-vs-output collision check
    for i in range(len(resolved_outputs)):
        lbl_a, path_a = resolved_outputs[i]
        for j in range(i + 1, len(resolved_outputs)):
            lbl_b, path_b = resolved_outputs[j]
            if path_a == path_b:
                violations.append(f"Output path collision between '{lbl_a}' and '{lbl_b}'.")
                error_codes.append("OUTPUT_PATH_COLLISION")

    # 2. Output-vs-input collision check
    for out_lbl, out_p in resolved_outputs:
        for in_lbl, in_p in resolved_inputs:
            if out_p == in_p:
                violations.append(f"Output path '{out_lbl}' collides with input path '{in_lbl}'.")
                error_codes.append("INPUT_OUTPUT_PATH_COLLISION")

    # 3. Existing output file overwrite prevention
    for out_lbl, out_p in resolved_outputs:
        if out_p.exists():
            violations.append(f"Refusing to overwrite existing output artifact for '{out_lbl}'.")
            error_codes.append("OUTPUT_ALREADY_EXISTS")

    # 4. Private outputs strictly inside sealed_root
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


def run_seal_mode(
    sealed_dir: Path,
    suite_path: Path,
    public_out: Path,
    private_out: Path,
    deterministic_nonces: Optional[Mapping[str, bytes]] = None,
    schema_path: Optional[Path] = None,
    report_out: Optional[Path] = None,
) -> Dict[str, Any]:
    """Validate 12-task 3-tier suite (Schema + substantive + task bundles) and generate sealed public/private manifests."""
    sealed_root = sealed_dir.resolve()
    suite_resolved = suite_path.resolve()
    pub_resolved = public_out.resolve()
    priv_resolved = private_out.resolve()

    # C7-B04: Pre-flight path checks BEFORE reading/writing anything
    pf_violations, pf_codes = _preflight_check_paths(
        input_paths=[("suite_json", suite_resolved)],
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
            "formal_release_allowed": False,
            "error_codes": ["SUITE_JSON_LOAD_ERROR"],
            "errors": ["Failed to load suite_json."],
        }

    # C6-B04 & C7-B03: Mandatory JSON Schema (Draft 2020-12) validation via jsonschema.Draft202012Validator (no fallback)
    schema_validation = task_validator.validate_against_tasks_schema(
        suite_payload, schema_path=schema_path, raise_on_error=False, require_draft202012=True
    )
    if not schema_validation["passed"]:
        return {
            "mode": "seal",
            "passed": False,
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
            "formal_release_allowed": False,
            "schema_validation": {"passed": True, "schema_draft": "2020-12"},
            "task_suite_validation": suite_validation,
            "error_codes": suite_validation.get("error_codes") or ["TASK_SUITE_VALIDATION_FAILED"],
            "errors": ["Task suite failed 3-tier / cross-allocation / sampling-history validation; sealing aborted."],
        }

    # C7-B03: Validate all 12 sealed artifact files as substantive task bundles (forbid empty '{}')
    bundle_violations: List[str] = []
    bundle_error_codes: List[str] = []
    artifact_task_ids: set[str] = set()
    suite_task_ids: set[str] = set()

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
            bundle_obj, suite_task=task, context=f"artifact[{idx}]"
        )
        if not b_rep["passed"]:
            bundle_violations.extend(b_rep["violations"])
            bundle_error_codes.extend(b_rep["error_codes"])
        elif b_rep.get("task_id"):
            artifact_task_ids.add(str(b_rep["task_id"]))

    if bundle_violations:
        return {
            "mode": "seal",
            "passed": False,
            "formal_release_allowed": False,
            "schema_validation": {"passed": True, "schema_draft": "2020-12"},
            "task_suite_validation": suite_validation,
            "error_codes": sorted(set(bundle_error_codes)),
            "errors": bundle_violations,
        }

    if artifact_task_ids != suite_task_ids or len(suite_task_ids) != 12:
        return {
            "mode": "seal",
            "passed": False,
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
        )
    except (OSError, ValueError, sealed_commitment.SealedCommitmentError) as exc:
        err_msg = str(exc)
        err_code = "DUPLICATE_SEALED_ARTIFACT" if "Duplicate artifact file" in err_msg else "SEAL_COMMITMENT_ERROR"
        return {
            "mode": "seal",
            "passed": False,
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
            "formal_release_allowed": False,
            "error_codes": ["INVALID_ARTIFACT_COUNT"],
            "errors": [f"Expected exactly 12 sealed artifacts, got {public_manifest.get('artifact_count')}."],
        }

    opacity_violations = _check_public_manifest_opacity(public_manifest)
    if opacity_violations:
        return {
            "mode": "seal",
            "passed": False,
            "formal_release_allowed": False,
            "error_codes": ["PUBLIC_MANIFEST_OPACITY_VIOLATION"],
            "errors": opacity_violations,
        }

    _write_lf_json(pub_resolved, public_manifest, allow_overwrite=False)
    _write_lf_json(priv_resolved, private_manifest, allow_overwrite=False)

    return {
        "mode": "seal",
        "passed": True,
        "formal_release_allowed": True,
        "scheme": sealed_commitment.SCHEME_ID,
        "artifact_count": public_manifest["artifact_count"],
        "public_manifest_sha256": public_manifest["public_manifest_sha256"],
        "private_index_commitment": public_manifest["private_index_commitment"],
        "task_suite_commitment": public_manifest["task_suite_commitment"],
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


def _extract_error_code(exc: Exception, default_code: str) -> str:
    code = getattr(exc, "error_code", None)
    if isinstance(code, str) and code.strip():
        return code
    return default_code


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
) -> Dict[str, Any]:
    """Run clean-room PLAN_A_PILOT_V1 evidence-bound audit, 420-key 3-way check, Claude audit, and repo identity check."""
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

    submitted_units = 0
    submitted_records = 0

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
    ]
    before_hashes = _hash_existing_files(all_input_paths)

    # 1. Stage 1 preregistration_lock entity is MANDATORY in formal audit-run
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

    # 2. C7-B02: --execution-json is MANDATORY in production profile PLAN_A_PILOT_V1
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

    # 3. C7-B01: Locked primary evidence files are MANDATORY in production profile PLAN_A_PILOT_V1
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

    # 4. Budget audit (non-destructive; never mutates budget_path)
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

    # 5. Scoring rebuild from locked evidence + 420-key 3-way verification + dual-series statistics
    try:
        units_payload = json.loads(unblinded_units_path.read_text(encoding="utf-8"))
        u_units, u_recs = _count_submitted_entries(units_payload)
        submitted_units = max(submitted_units, u_units)
        submitted_records = max(submitted_records, u_recs)
        submitted_units_list = _extract_list_payload(units_payload, "units")
        pre_lock = json.loads(pre_unblind_lock_path.read_text(encoding="utf-8"))

        if prereg_lock is not None:
            # First run 3-way cross-verification on execution / budget / submitted scoring (catches duplicate exec / cost=999 early)
            if budget_report is not None and execution_records is not None:
                scoring_aggregator.cross_verify_budget_and_scoring(
                    budget_audit_report=budget_report,
                    unblinded_units=submitted_units_list,
                    preregistration_lock=prereg_lock,
                    execution_records=execution_records,
                    objective_score_records=objective_score_records,
                )

            # C7-B01: Rebuild units strictly from Stage 1 & Stage 2 locked primary evidence and compare 100% with submitted units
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
                # Pass ONLY rebuilt units to statistical aggregation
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

    # 6. C7-B05: Claude spot-check audit log integration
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
                    )
                    if not claude_audit_report["passed"]:
                        claude_audit_ok = False
                        violations.extend(claude_audit_report["violations"])
                        error_codes.extend(claude_audit_report.get("error_codes") or ["CLAUDE_AUDIT_POLICY_VIOLATION"])
                except (OSError, ValueError) as exc:
                    claude_audit_ok = False
                    violations.append(f"Failed to load Claude audit log JSON: {exc}")
                    error_codes.append("CLAUDE_AUDIT_LOAD_ERROR")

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
        "profile_id": "PLAN_A_PILOT_V1",
        "integrity_status": integrity_status,
        "budget_matching_status": budget_matching_status,
        "all_attempts_preserved": all_attempts_preserved,
        "input_files_verified_unchanged": input_files_unchanged,
        "submitted_units": submitted_units,
        "submitted_records": submitted_records,
        "error_codes": sorted_codes,
        "violations": violations,
        "primary_all_attempts": primary_all_attempts,
        "sensitivity_preregistered": sensitivity_preregistered,
        "claim_scope": claim_scope,
        "formal_release_allowed": passed,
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
    """Verify revealed sealed artifacts, live suite.json, and 4-way task ID set equality against Stage 1 lock."""
    violations: List[str] = []
    error_codes: List[str] = []
    try:
        public_manifest = json.loads(public_manifest_path.read_text(encoding="utf-8"))
        private_manifest = json.loads(private_manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {
            "mode": "reveal-verify",
            "passed": False,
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

            # C7-B03: 4-way exact task ID set equality (T_suite == T_artifact == T_private_index == T_Stage1)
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

    passed = bool(reveal_report["passed"]) and bool(prereg_lock_match) and len(violations) == 0
    sorted_codes = sorted(set(error_codes))
    if not passed and not sorted_codes:
        sorted_codes = ["REVEAL_VERIFY_FAILED"]
    return {
        "mode": "reveal-verify",
        "passed": passed,
        "formal_release_allowed": passed,
        "error_codes": sorted_codes,
        "reveal_report": reveal_report,
        "prereg_lock_checked": prereg_lock_checked,
        "prereg_lock_match": prereg_lock_match,
        "violations": violations,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Colab CPU clean-room verifier for six-role-tot-bench (Commit 8 / C7-B01..C7-B05)."
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=("seal", "audit-run", "reveal-verify"),
        help="Clean-room operation mode.",
    )
    parser.add_argument(
        "--sealed-dir",
        default=DEFAULT_COLAB_SEALED_DIR,
        help=f"Isolated sealed directory (Colab default: {DEFAULT_COLAB_SEALED_DIR}).",
    )
    parser.add_argument("--suite-json", help="[seal / reveal-verify] Path to 12-task pilot suite JSON inside sealed-dir.")
    parser.add_argument("--public-out", help="[seal] Output path for preregistered_sealed_hashes.json.")
    parser.add_argument("--private-out", help="[seal] Output path for isolated private manifest JSON inside sealed-dir.")

    parser.add_argument("--budget-json", help="[audit-run] Path to 60-unit / 420-record budget JSON.")
    parser.add_argument("--units-json", help="[audit-run] Path to 60-unit unblinded scoring JSON.")
    parser.add_argument("--execution-json", help="[audit-run] Mandatory execution log JSON for 420-key 3-way check.")
    parser.add_argument("--objective-scores-json", help="[audit-run] Mandatory locked objective scores JSON.")
    parser.add_argument("--packets-json", help="[audit-run] Mandatory locked blinded packets JSON.")
    parser.add_argument("--raw-scores-json", help="[audit-run] Mandatory locked raw 3-rater scores JSON.")
    parser.add_argument("--guesses-json", help="[audit-run] Mandatory locked group guesses JSON.")
    parser.add_argument("--blind-keys-json", help="[audit-run] Mandatory disclosed blind key maps JSON.")
    parser.add_argument("--claude-audit-json", help="[audit-run] Claude spot-check audit logs JSON (mandatory when enabled in Stage 1).")
    parser.add_argument("--pre-unblind-lock", help="[audit-run] Path to pre_unblind_lock.json.")
    parser.add_argument("--prereg-lock", help="[audit-run / reveal-verify] Mandatory path to preregistration_lock.json.")
    parser.add_argument(
        "--repo-root",
        default=str(REPO_ROOT),
        help="[audit-run] Repository root for mandatory scientific guard audit (must match runtime REPO_ROOT).",
    )
    parser.add_argument(
        "--drift-threshold",
        type=float,
        default=token_budget_checker.DEFAULT_DRIFT_THRESHOLD,
        help="[audit-run] Token budget relative drift threshold (fixed at 0.05 for PLAN_A_PILOT_V1).",
    )

    parser.add_argument("--public-manifest", help="[reveal-verify] Path to preregistered_sealed_hashes.json.")
    parser.add_argument("--private-manifest", help="[reveal-verify] Path to isolated private manifest JSON.")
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
            input_paths=[("suite_json", Path(args.suite_json))],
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
        ]
        pf_v, pf_c = _preflight_check_paths(
            input_paths=in_pairs,
            output_paths=[("report_out", report_out_path)],
        )
        if pf_v:
            err_report = {
                "mode": "audit-run",
                "passed": False,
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
        )
    else:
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

    if report_out_path is not None:
        _write_lf_json(report_out_path, report, allow_overwrite=False)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
