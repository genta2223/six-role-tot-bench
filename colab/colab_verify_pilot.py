"""Colab CPU clean-room verifier for six-role-tot-bench (Commit 7 / C6-B01..C6-B06).

Executes isolated sealing, end-to-end production run auditing, and post-experiment
commit-and-reveal verification exclusively inside a Colab CPU runtime separated from
the local implementation agent (Anti).

Supported modes:
1. --mode seal
   - Enforces isolation path guards, output collision guard, and no-overwrite guard.
   - Runs mandatory JSON Schema (Draft 2020-12) validation against benchmarks/tasks_schema.json.
   - Validates 12-task 3-tier cross-allocation, source_family_id uniqueness, and
     external_sampling_history via src.task_validator.
   - Resolves 12 distinct sealed artifact files directly from the validated task suite
     and commits both the 12 artifacts and the normalized private index via
     SHA256_DOMAIN_NONCE_RAW_BYTES (32-byte nonce).
2. --mode audit-run
   - Enforces mandatory Stage 1 preregistration_lock.json verification (PLAN_A_PILOT_V1),
     forbids overriding budget_drift_threshold (0.05), enforces suite-wide fixed model,
     and cross-verifies all 420 keys and exact resource values across budget/execution/scoring.
   - Enforces mandatory repository scientific guard & SHA-256 manifest audit.
   - Preserves all input attempts non-destructively and outputs dual-series analysis
     (primary_all_attempts + sensitivity_preregistered).
3. --mode reveal-verify
   - Enforces mandatory Stage 1 preregistration_lock.json entity verification (locked=true,
     profile_id=PLAN_A_PILOT_V1, public_sealed_manifest_sha256, private_index_commitment).
   - Verifies all revealed artifacts and committed private_index metadata against
     preregistered_sealed_hashes.json and isolated private manifest.

Scientific Guards:
- AST assert == 0
- No missing value imputation
- LF-only JSON output for cross-platform SHA-256 reproducibility
"""

from __future__ import annotations

import argparse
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
    }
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


def run_seal_mode(
    sealed_dir: Path,
    suite_path: Path,
    public_out: Path,
    private_out: Path,
    deterministic_nonces: Optional[Mapping[str, bytes]] = None,
    schema_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Validate 12-task 3-tier suite (Schema + substantive) and generate sealed public/private manifests."""
    errors: List[str] = []
    sealed_root = sealed_dir.resolve()
    suite_resolved = suite_path.resolve()
    pub_resolved = public_out.resolve()
    priv_resolved = private_out.resolve()

    # C6-B06: Isolation path, output collision, and overwrite prevention guards
    if not _is_within_directory(suite_resolved, sealed_root):
        return {
            "mode": "seal",
            "passed": False,
            "errors": ["Suite input path must reside strictly inside the isolated sealed directory."],
        }
    if not _is_within_directory(priv_resolved, sealed_root):
        return {
            "mode": "seal",
            "passed": False,
            "errors": ["Private manifest output path must reside strictly inside the isolated sealed directory."],
        }
    if pub_resolved == priv_resolved:
        return {
            "mode": "seal",
            "passed": False,
            "errors": ["Public and private manifest output paths must not collide."],
        }
    if pub_resolved.exists():
        return {
            "mode": "seal",
            "passed": False,
            "errors": ["Refusing to overwrite existing public sealed manifest."],
        }
    if priv_resolved.exists():
        return {
            "mode": "seal",
            "passed": False,
            "errors": ["Refusing to overwrite existing private sealed manifest."],
        }

    try:
        suite_payload = json.loads(suite_resolved.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {
            "mode": "seal",
            "passed": False,
            "errors": [f"Failed to load suite JSON: {exc}"],
        }

    # C6-B04: Mandatory JSON Schema (Draft 2020-12) validation BEFORE sealing
    schema_validation = task_validator.validate_against_tasks_schema(
        suite_payload, schema_path=schema_path, raise_on_error=False
    )
    if not schema_validation["passed"]:
        return {
            "mode": "seal",
            "passed": False,
            "schema_validation": schema_validation,
            "errors": ["Task suite failed JSON Schema (Draft 2020-12) validation; sealing aborted."],
        }

    suite_validation = task_validator.validate_task_suite(
        suite_payload, raise_on_error=False, require_sampling_history=True
    )
    if not suite_validation["passed"]:
        return {
            "mode": "seal",
            "passed": False,
            "schema_validation": schema_validation,
            "task_suite_validation": suite_validation,
            "errors": ["Task suite failed 3-tier / cross-allocation / sampling-history validation; sealing aborted."],
        }

    try:
        artifact_specs = _extract_specs_from_suite(suite_payload)
        public_manifest, private_manifest = sealed_commitment.create_sealed_manifests(
            artifact_specs=artifact_specs,
            base_dir=sealed_root,
            deterministic_nonces=deterministic_nonces,
        )
    except (OSError, ValueError, sealed_commitment.SealedCommitmentError) as exc:
        return {
            "mode": "seal",
            "passed": False,
            "schema_validation": schema_validation,
            "task_suite_validation": suite_validation,
            "errors": [str(exc)],
        }

    if public_manifest.get("artifact_count") != 12:
        return {
            "mode": "seal",
            "passed": False,
            "schema_validation": schema_validation,
            "task_suite_validation": suite_validation,
            "errors": [f"Expected exactly 12 sealed artifacts, got {public_manifest.get('artifact_count')}."],
        }

    opacity_violations = _check_public_manifest_opacity(public_manifest)
    if opacity_violations:
        errors.extend(opacity_violations)
        return {
            "mode": "seal",
            "passed": False,
            "schema_validation": schema_validation,
            "task_suite_validation": suite_validation,
            "errors": errors,
        }

    _write_lf_json(pub_resolved, public_manifest, allow_overwrite=False)
    _write_lf_json(priv_resolved, private_manifest, allow_overwrite=False)

    # C6-B06: Do NOT expose private file paths or task prompt text in public report
    return {
        "mode": "seal",
        "passed": True,
        "scheme": sealed_commitment.SCHEME_ID,
        "artifact_count": public_manifest["artifact_count"],
        "public_manifest_sha256": public_manifest["public_manifest_sha256"],
        "private_index_commitment": public_manifest["private_index_commitment"],
        "public_out": pub_resolved.name,
        "private_manifest_written_in_sealed_dir": True,
        "schema_validation": {"passed": True, "schema_draft": "2020-12"},
        "task_suite_validation": suite_validation,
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
) -> Dict[str, Any]:
    """Run clean-room PLAN_A_PILOT_V1 budget, cross-verification, dual-series scoring, and mandatory repo audit."""
    violations: List[str] = []
    budget_report: Optional[Dict[str, Any]] = None
    primary_all_attempts: Optional[Dict[str, Any]] = None
    sensitivity_preregistered: Optional[Dict[str, Any]] = None
    repo_audit: Optional[Dict[str, Any]] = None
    prereg_lock: Optional[Dict[str, Any]] = None
    pre_lock: Optional[Dict[str, Any]] = None
    execution_records: Optional[List[Dict[str, Any]]] = None

    submitted_units = 0
    submitted_records = 0

    # C6-B02: Stage 1 preregistration_lock entity is MANDATORY in formal audit-run
    if prereg_lock_path is None:
        violations.append("Stage 1 preregistration_lock.json is mandatory for formal audit-run.")
    else:
        try:
            prereg_lock = json.loads(prereg_lock_path.read_text(encoding="utf-8"))
            scoring_aggregator.verify_preregistration_lock(
                prereg_lock, require_production_profile=True
            )
        except (OSError, ValueError, scoring_aggregator.ScoringAggregationError) as exc:
            violations.append(f"Stage 1 preregistration_lock error: {exc}")
            prereg_lock = None

    # Load optional execution log
    if execution_path is not None:
        try:
            exec_payload = json.loads(execution_path.read_text(encoding="utf-8"))
            execution_records = (
                exec_payload["units"]
                if isinstance(exec_payload, dict) and "units" in exec_payload
                else exec_payload
            )
        except (OSError, ValueError) as exc:
            violations.append(f"Execution log load error: {exc}")

    # Budget audit (non-destructive; never mutates budget_path)
    budget_matching_status = "ERROR"
    try:
        budget_payload = json.loads(budget_path.read_text(encoding="utf-8"))
        b_units, b_recs = _count_submitted_entries(budget_payload)
        submitted_units = max(submitted_units, b_units)
        submitted_records = max(submitted_records, b_recs)
        budget_records = (
            budget_payload["units"]
            if isinstance(budget_payload, dict) and "units" in budget_payload
            else budget_payload
        )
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
        if not budget_report.get("formal_opt_available", False):
            violations.append(
                "Formal OPT / token Pareto unavailable (unobservable reasoning_tokens billed separately without provider total)."
            )
    except (OSError, ValueError, token_budget_checker.TokenBudgetError) as exc:
        violations.append(f"Budget audit error: {exc}")

    # Scoring aggregation & C6-B01 cross-verification + C6-B06 dual-series analysis
    try:
        units_payload = json.loads(unblinded_units_path.read_text(encoding="utf-8"))
        u_units, u_recs = _count_submitted_entries(units_payload)
        submitted_units = max(submitted_units, u_units)
        submitted_records = max(submitted_records, u_recs)
        unblinded_units = (
            units_payload["units"]
            if isinstance(units_payload, dict) and "units" in units_payload
            else units_payload
        )
        pre_lock = json.loads(pre_unblind_lock_path.read_text(encoding="utf-8"))
        if prereg_lock is not None:
            # Cross-verify budget <-> scoring <-> execution keys & resource values (C6-B01)
            if budget_report is not None:
                scoring_aggregator.cross_verify_budget_and_scoring(
                    budget_audit_report=budget_report,
                    unblinded_units=unblinded_units,
                    preregistration_lock=prereg_lock,
                    execution_records=execution_records,
                )
            # Series 1: Primary all-attempts analysis (zero exclusions)
            primary_all_attempts = scoring_aggregator.compute_suite_statistics(
                unblinded_units=unblinded_units,
                pre_unblind_lock=pre_lock,
                preregistration_lock=prereg_lock,
                require_production_profile=True,
                ignore_exclusions=True,
            )
            # Series 2: Preregistered sensitivity analysis (Stage 2 exclusions applied)
            sensitivity_preregistered = scoring_aggregator.compute_suite_statistics(
                unblinded_units=unblinded_units,
                pre_unblind_lock=pre_lock,
                preregistration_lock=prereg_lock,
                require_production_profile=True,
                ignore_exclusions=False,
            )
    except (OSError, ValueError, scoring_aggregator.ScoringAggregationError) as exc:
        violations.append(f"Scoring aggregation error: {exc}")

    # C6-B06: Mandatory repository scientific guard / SHA-256 manifest audit in production mode
    if repo_root is None:
        violations.append("Repository guard audit (repo_root) is mandatory for PLAN_A_PILOT_V1.")
    else:
        try:
            repo_audit = manifest_audit.run_full_audit(repo_root)
            if not repo_audit["overall_passed"]:
                violations.append("Repository scientific guard / SHA-256 manifest audit failed.")
        except (OSError, ValueError) as exc:
            violations.append(f"Repository audit error: {exc}")

    integrity_ok = (
        prereg_lock is not None
        and primary_all_attempts is not None
        and sensitivity_preregistered is not None
        and repo_audit is not None
        and bool(repo_audit["overall_passed"])
    )
    budget_ok = (
        budget_report is not None
        and budget_report["overall_status"] == "PASS"
        and bool(budget_report.get("formal_opt_available", False))
    )
    passed = len(violations) == 0 and integrity_ok and budget_ok
    integrity_status = "PASS" if (integrity_ok and len([v for v in violations if not v.startswith("Budget audit failed:")]) == 0) else "FAIL"

    if not integrity_ok:
        claim_scope = "INTEGRITY_FAILED"
    elif budget_report is not None:
        claim_scope = str(budget_report["claim_scope"])
    else:
        claim_scope = "BUDGET_AUDIT_FAILED"

    return {
        "mode": "audit-run",
        "passed": passed,
        "profile_id": "PLAN_A_PILOT_V1",
        "integrity_status": integrity_status,
        "budget_matching_status": budget_matching_status,
        "all_attempts_preserved": True,
        "submitted_units": submitted_units,
        "submitted_records": submitted_records,
        "violations": violations,
        "primary_all_attempts": primary_all_attempts,
        "sensitivity_preregistered": sensitivity_preregistered,
        "claim_scope": claim_scope,
        "formal_release_allowed": passed,
        "budget_audit": budget_report,
        "scoring_audit": sensitivity_preregistered,
        "repo_guard_audit": repo_audit,
        "errors": violations,
    }


def run_reveal_verify_mode(
    sealed_dir: Path,
    public_manifest_path: Path,
    private_manifest_path: Path,
    prereg_lock_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Verify revealed sealed artifacts against pre-registered public manifest and mandatory Stage 1 lock."""
    violations: List[str] = []
    try:
        public_manifest = json.loads(public_manifest_path.read_text(encoding="utf-8"))
        private_manifest = json.loads(private_manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {
            "mode": "reveal-verify",
            "passed": False,
            "violations": [f"Failed to load commitment manifests: {exc}"],
        }

    reveal_report = sealed_commitment.verify_reveal(
        public_manifest=public_manifest,
        private_manifest=private_manifest,
        base_dir=sealed_dir,
        raise_on_error=False,
    )
    violations.extend(reveal_report["violations"])

    # C6-B02: Stage 1 preregistration_lock entity is MANDATORY in formal reveal-verify
    prereg_lock_checked = False
    prereg_lock_match: Optional[bool] = False
    if prereg_lock_path is None:
        violations.append("Stage 1 preregistration_lock.json is mandatory for formal reveal-verify.")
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
                violations.append(
                    f"preregistration_lock.public_sealed_manifest_sha256 ({expected_pub_sha!r}) "
                    f"does not match public_manifest_sha256 ({actual_pub_sha!r})."
                )
            expected_idx_commit = prereg_lock.get("private_index_commitment")
            actual_idx_commit = public_manifest.get("private_index_commitment")
            idx_match = bool(expected_idx_commit) and expected_idx_commit == actual_idx_commit
            if not idx_match:
                violations.append(
                    f"preregistration_lock.private_index_commitment ({expected_idx_commit!r}) "
                    f"does not match public_manifest.private_index_commitment ({actual_idx_commit!r})."
                )
            prereg_lock_match = pub_match and idx_match
        except (OSError, ValueError, scoring_aggregator.ScoringAggregationError) as exc:
            prereg_lock_match = False
            violations.append(f"Stage 1 preregistration_lock verification failed: {exc}")

    passed = bool(reveal_report["passed"]) and bool(prereg_lock_match) and len(violations) == 0
    return {
        "mode": "reveal-verify",
        "passed": passed,
        "reveal_report": reveal_report,
        "prereg_lock_checked": prereg_lock_checked,
        "prereg_lock_match": prereg_lock_match,
        "violations": violations,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Colab CPU clean-room verifier for six-role-tot-bench (Commit 7 / C6-B01..C6-B06)."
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
    parser.add_argument("--suite-json", help="[seal] Path to 12-task pilot suite JSON inside sealed-dir.")
    parser.add_argument("--public-out", help="[seal] Output path for preregistered_sealed_hashes.json.")
    parser.add_argument("--private-out", help="[seal] Output path for isolated private manifest JSON inside sealed-dir.")

    parser.add_argument("--budget-json", help="[audit-run] Path to 60-unit / 420-record budget JSON.")
    parser.add_argument("--units-json", help="[audit-run] Path to 60-unit unblinded scoring JSON.")
    parser.add_argument("--execution-json", help="[audit-run] Optional execution log JSON for 420-key cross-check.")
    parser.add_argument("--pre-unblind-lock", help="[audit-run] Path to pre_unblind_lock.json.")
    parser.add_argument("--prereg-lock", help="[audit-run / reveal-verify] Mandatory path to preregistration_lock.json.")
    parser.add_argument(
        "--repo-root",
        default=str(REPO_ROOT),
        help="[audit-run] Repository root for mandatory scientific guard audit (default: repo root).",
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

    if args.report_out and Path(args.report_out).exists():
        err_report = {
            "mode": args.mode,
            "passed": False,
            "errors": [f"Refusing to overwrite existing report file: {Path(args.report_out).name}"],
        }
        print(json.dumps(err_report, ensure_ascii=False, indent=2))
        return 1

    if args.mode == "seal":
        if not args.suite_json or not args.public_out or not args.private_out:
            parser.error("--mode seal requires --suite-json, --public-out, and --private-out.")
        report = run_seal_mode(
            sealed_dir=sealed_dir,
            suite_path=Path(args.suite_json),
            public_out=Path(args.public_out),
            private_out=Path(args.private_out),
        )
    elif args.mode == "audit-run":
        if not args.budget_json or not args.units_json or not args.pre_unblind_lock or not args.prereg_lock:
            parser.error(
                "--mode audit-run requires --budget-json, --units-json, --pre-unblind-lock, and --prereg-lock."
            )
        report = run_audit_run_mode(
            budget_path=Path(args.budget_json),
            unblinded_units_path=Path(args.units_json),
            pre_unblind_lock_path=Path(args.pre_unblind_lock),
            prereg_lock_path=Path(args.prereg_lock),
            repo_root=Path(args.repo_root) if args.repo_root else None,
            drift_threshold=args.drift_threshold,
            execution_path=Path(args.execution_json) if args.execution_json else None,
        )
    else:
        if not args.public_manifest or not args.private_manifest or not args.prereg_lock:
            parser.error(
                "--mode reveal-verify requires --public-manifest, --private-manifest, and --prereg-lock."
            )
        report = run_reveal_verify_mode(
            sealed_dir=sealed_dir,
            public_manifest_path=Path(args.public_manifest),
            private_manifest_path=Path(args.private_manifest),
            prereg_lock_path=Path(args.prereg_lock),
        )

    if args.report_out:
        _write_lf_json(Path(args.report_out), report, allow_overwrite=False)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
