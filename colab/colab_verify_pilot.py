"""Colab CPU clean-room verifier for six-role-tot-bench (Commit 6 / C1-D).

Executes isolated sealing, end-to-end production run auditing, and post-experiment
commit-and-reveal verification exclusively inside a Colab CPU runtime separated from
the local implementation agent (Anti).

Supported modes:
1. --mode seal
   - Validates the 12-task 3-tier cross-allocation suite via src.task_validator.
   - Generates paired public (opaque) and private (isolated) manifests via
     src.sealed_commitment (SHA256_DOMAIN_NONCE_RAW_BYTES, 32-byte nonce).
   - Verifies that zero private metadata leaks into the public manifest.
2. --mode audit-run
   - Verifies 60-unit / 420-record PLAN_A_PILOT_V1 token/cost/turn budget via
     src.token_budget_checker (require_unmatched_baselines=True).
   - Verifies two-stage lock binding, 720-eval permutation blinding test,
     task-equal ROI/OPT, unrounded 2D Pareto frontiers, and Claude audit_only guard
     via src.scoring_aggregator.
   - Optionally runs repository scientific guard audit via src.manifest_audit.
3. --mode reveal-verify
   - Verifies post-experiment revealed artifacts against pre-registered public
     commitments and isolated private manifest via src.sealed_commitment.verify_reveal.
   - Optionally verifies public_manifest_sha256 binding against preregistration_lock.json.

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
    {"relative_path", "raw_sha256", "nonce_hex", "author_source", "is_clean_control"}
)


def _write_lf_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.write_bytes(serialized.encode("utf-8"))


def _extract_specs_from_suite(suite_payload: Mapping[str, Any]) -> List[Dict[str, Any]]:
    tasks = suite_payload.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("suite_payload['tasks'] must be a non-empty list.")
    specs: List[Dict[str, Any]] = []
    for idx, task in enumerate(tasks):
        if not isinstance(task, Mapping):
            raise ValueError(f"Task entry at index {idx} must be a mapping.")
        rel_path = task.get("artifact_relative_path") or task.get("relative_path")
        if not isinstance(rel_path, str) or not rel_path.strip():
            raise ValueError(
                f"Task '{task.get('task_id', idx)}' missing 'artifact_relative_path' (or 'relative_path')."
            )
        specs.append(
            {
                "relative_path": rel_path.strip(),
                "author_source": task.get("author_source"),
                "is_clean_control": task.get("is_clean_control"),
            }
        )
    return specs


def _check_public_manifest_opacity(public_manifest: Mapping[str, Any]) -> List[str]:
    violations: List[str] = []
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
    specs_path: Optional[Path] = None,
    deterministic_nonces: Optional[Mapping[str, bytes]] = None,
) -> Dict[str, Any]:
    """Validate 12-task 3-tier suite and generate sealed public/private commitment manifests."""
    errors: List[str] = []
    try:
        suite_payload = json.loads(suite_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {
            "mode": "seal",
            "passed": False,
            "errors": [f"Failed to load suite JSON ({suite_path}): {exc}"],
        }

    suite_validation = task_validator.validate_task_suite(suite_payload, raise_on_error=False)
    if not suite_validation["passed"]:
        return {
            "mode": "seal",
            "passed": False,
            "task_suite_validation": suite_validation,
            "errors": ["Task suite failed 3-tier / cross-allocation validation; sealing aborted."],
        }

    try:
        if specs_path is not None:
            artifact_specs = json.loads(specs_path.read_text(encoding="utf-8"))
        else:
            artifact_specs = _extract_specs_from_suite(suite_payload)
        public_manifest, private_manifest = sealed_commitment.create_sealed_manifests(
            artifact_specs=artifact_specs,
            base_dir=sealed_dir,
            deterministic_nonces=deterministic_nonces,
        )
    except (OSError, ValueError, sealed_commitment.SealedCommitmentError) as exc:
        return {
            "mode": "seal",
            "passed": False,
            "task_suite_validation": suite_validation,
            "errors": [str(exc)],
        }

    opacity_violations = _check_public_manifest_opacity(public_manifest)
    if opacity_violations:
        errors.extend(opacity_violations)
        return {
            "mode": "seal",
            "passed": False,
            "task_suite_validation": suite_validation,
            "errors": errors,
        }

    _write_lf_json(public_out, public_manifest)
    _write_lf_json(private_out, private_manifest)

    return {
        "mode": "seal",
        "passed": True,
        "scheme": sealed_commitment.SCHEME_ID,
        "artifact_count": public_manifest["artifact_count"],
        "public_manifest_sha256": public_manifest["public_manifest_sha256"],
        "public_out": public_out.as_posix(),
        "private_out": private_out.as_posix(),
        "task_suite_validation": suite_validation,
        "errors": [],
    }


def run_audit_run_mode(
    budget_path: Path,
    unblinded_units_path: Path,
    pre_unblind_lock_path: Path,
    prereg_lock_path: Path,
    repo_root: Optional[Path] = None,
    drift_threshold: float = token_budget_checker.DEFAULT_DRIFT_THRESHOLD,
) -> Dict[str, Any]:
    """Run clean-room PLAN_A_PILOT_V1 budget, scoring/Pareto/permutation, and optional repo guard audits."""
    errors: List[str] = []
    budget_report: Optional[Dict[str, Any]] = None
    scoring_report: Optional[Dict[str, Any]] = None
    repo_audit: Optional[Dict[str, Any]] = None

    try:
        budget_payload = json.loads(budget_path.read_text(encoding="utf-8"))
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
        )
        if budget_report["overall_status"] != "PASS":
            errors.append(
                f"Budget audit failed: claim_scope={budget_report['claim_scope']}, "
                f"failed_units={budget_report['failed_units']}."
            )
    except (OSError, ValueError, token_budget_checker.TokenBudgetError) as exc:
        errors.append(f"Budget audit error: {exc}")

    try:
        units_payload = json.loads(unblinded_units_path.read_text(encoding="utf-8"))
        unblinded_units = (
            units_payload["units"]
            if isinstance(units_payload, dict) and "units" in units_payload
            else units_payload
        )
        pre_lock = json.loads(pre_unblind_lock_path.read_text(encoding="utf-8"))
        prereg_lock = json.loads(prereg_lock_path.read_text(encoding="utf-8"))
        scoring_report = scoring_aggregator.compute_suite_statistics(
            unblinded_units=unblinded_units,
            pre_unblind_lock=pre_lock,
            preregistration_lock=prereg_lock,
        )
    except (OSError, ValueError, scoring_aggregator.ScoringAggregationError) as exc:
        errors.append(f"Scoring aggregation error: {exc}")

    if repo_root is not None:
        try:
            repo_audit = manifest_audit.run_full_audit(repo_root)
            if not repo_audit["overall_passed"]:
                errors.append("Repository scientific guard / SHA-256 manifest audit failed.")
        except (OSError, ValueError) as exc:
            errors.append(f"Repository audit error: {exc}")

    passed = (
        len(errors) == 0
        and budget_report is not None
        and budget_report["overall_status"] == "PASS"
        and scoring_report is not None
        and (repo_audit is None or repo_audit["overall_passed"])
    )
    return {
        "mode": "audit-run",
        "passed": passed,
        "profile_id": "PLAN_A_PILOT_V1",
        "budget_audit": budget_report,
        "scoring_audit": scoring_report,
        "repo_guard_audit": repo_audit,
        "errors": errors,
    }


def run_reveal_verify_mode(
    sealed_dir: Path,
    public_manifest_path: Path,
    private_manifest_path: Path,
    prereg_lock_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Verify revealed sealed artifacts against pre-registered public manifest and optional Stage 1 lock."""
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

    prereg_lock_checked = False
    prereg_lock_match: Optional[bool] = None
    if prereg_lock_path is not None:
        prereg_lock_checked = True
        try:
            prereg_lock = json.loads(prereg_lock_path.read_text(encoding="utf-8"))
            expected_pub_sha = prereg_lock.get("public_sealed_manifest_sha256")
            actual_pub_sha = public_manifest.get("public_manifest_sha256")
            prereg_lock_match = bool(expected_pub_sha) and expected_pub_sha == actual_pub_sha
            if not prereg_lock_match:
                violations.append(
                    f"preregistration_lock.public_sealed_manifest_sha256 ({expected_pub_sha!r}) "
                    f"does not match public_manifest_sha256 ({actual_pub_sha!r})."
                )
        except (OSError, ValueError) as exc:
            prereg_lock_match = False
            violations.append(f"Failed to read preregistration_lock.json: {exc}")

    passed = bool(reveal_report["passed"]) and len(violations) == 0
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
        description="Colab CPU clean-room verifier for six-role-tot-bench (C1-D)."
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
    parser.add_argument("--suite-json", help="[seal] Path to 12-task pilot suite JSON.")
    parser.add_argument("--specs-json", help="[seal] Optional explicit artifact specs JSON.")
    parser.add_argument("--public-out", help="[seal] Output path for preregistered_sealed_hashes.json.")
    parser.add_argument("--private-out", help="[seal] Output path for isolated private manifest JSON.")

    parser.add_argument("--budget-json", help="[audit-run] Path to 60-unit / 420-record budget JSON.")
    parser.add_argument("--units-json", help="[audit-run] Path to 60-unit unblinded scoring JSON.")
    parser.add_argument("--pre-unblind-lock", help="[audit-run] Path to pre_unblind_lock.json.")
    parser.add_argument("--prereg-lock", help="[audit-run / reveal-verify] Path to preregistration_lock.json.")
    parser.add_argument("--repo-root", help="[audit-run] Optional repository root for scientific guard audit.")
    parser.add_argument(
        "--drift-threshold",
        type=float,
        default=token_budget_checker.DEFAULT_DRIFT_THRESHOLD,
        help="[audit-run] Token budget relative drift threshold (default: 0.05).",
    )

    parser.add_argument("--public-manifest", help="[reveal-verify] Path to preregistered_sealed_hashes.json.")
    parser.add_argument("--private-manifest", help="[reveal-verify] Path to isolated private manifest JSON.")
    parser.add_argument("--report-out", help="Optional output path for structured JSON report.")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    sealed_dir = Path(args.sealed_dir)

    if args.mode == "seal":
        if not args.suite_json or not args.public_out or not args.private_out:
            parser.error("--mode seal requires --suite-json, --public-out, and --private-out.")
        report = run_seal_mode(
            sealed_dir=sealed_dir,
            suite_path=Path(args.suite_json),
            public_out=Path(args.public_out),
            private_out=Path(args.private_out),
            specs_path=Path(args.specs_json) if args.specs_json else None,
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
        )
    else:
        if not args.public_manifest or not args.private_manifest:
            parser.error("--mode reveal-verify requires --public-manifest and --private-manifest.")
        report = run_reveal_verify_mode(
            sealed_dir=sealed_dir,
            public_manifest_path=Path(args.public_manifest),
            private_manifest_path=Path(args.private_manifest),
            prereg_lock_path=Path(args.prereg_lock) if args.prereg_lock else None,
        )

    if args.report_out:
        _write_lf_json(Path(args.report_out), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
