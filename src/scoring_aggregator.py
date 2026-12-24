"""Blind scoring aggregator, 2-tier Plan A evaluator, permutation test, Pareto ROI & two-stage lock (Commit 6).

Enforces C5-FIX-01..04, C1-A, and C1-C:
1. Fixed production profile PLAN_A_PILOT_V1 (12 tasks x 5 reps = 60 units; 420 objective; 240 blinded; 720 eval records).
2. Two-stage lock: preregistration_lock.json -> pre_unblind_lock.json (mandatory SHA-256 reference).
3. Full 5-field unblinded baseline check for G0_direct/G0_cot/G1 (secondary_consensus_total,
   secondary_by_rater, axis_consensus, source_candidate_id all None; blinded_subjective_evaluated False).
4. Exact 720-record guess completeness + 10,000-iteration within-packet permutation test
   reporting overall, per-rater, and G3-specific precision/recall/accuracy & one-sided p-values.
5. Zero-tolerance pre-exclusion validation (math.isfinite, 0<=O<=1, 0<=S<=100, T>=output_tokens>0,
   cost>=0, elapsed>0, NO total_billed_tokens fallback, zero-missing ROI).
6. Task-equal weighting for mean accuracy/tokens/cost/latency/OPT and unrounded 2D Pareto frontiers,
   plus separate raw_total_cost_usd reporting.
7. Immediate rejection of Claude / audit_only records from main evaluation aggregation.

Scientific Guards:
- AST assert == 0
- No missing value imputation
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import math
import random
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple


RUBRIC_AXES: Tuple[str, ...] = ("A1", "A2", "A3", "A4", "A5")
AXIS_MIN = 0.0
AXIS_MAX = 20.0
VALID_RATER_TYPES = frozenset({"ai_panel", "human_rater"})
REQUIRED_RATER_ROLES: FrozenSet[str] = frozenset({"human", "neon", "chatgpt"})

DEFAULT_OBJECTIVE_GROUPS: Tuple[str, ...] = (
    "G0_direct",
    "G0_cot",
    "G1",
    "G2",
    "G3",
    "G4",
    "G5",
)
DEFAULT_BLINDED_GROUPS: Tuple[str, ...] = ("G2", "G3", "G4", "G5")
DEFAULT_UNMATCHED_BASELINE_GROUPS: Tuple[str, ...] = ("G0_direct", "G0_cot", "G1")
DEFAULT_EXPECTED_REPLICATIONS: Tuple[str, ...] = (
    "rep_01",
    "rep_02",
    "rep_03",
    "rep_04",
    "rep_05",
)

PLAN_A_PILOT_V1: Dict[str, Any] = {
    "profile_id": "PLAN_A_PILOT_V1",
    "tasks": 12,
    "replications": 5,
    "exact_unit_count": 60,
    "exact_objective_records": 420,
    "exact_blinded_responses": 240,
    "exact_blinded_eval_records": 720,
    "objective_groups": DEFAULT_OBJECTIVE_GROUPS,
    "blinded_groups": DEFAULT_BLINDED_GROUPS,
    "unmatched_groups": DEFAULT_UNMATCHED_BASELINE_GROUPS,
}

VALID_BLINDED_GROUP_IDS: FrozenSet[str] = frozenset(DEFAULT_BLINDED_GROUPS)
WILSON_Z_95 = 1.959963984540054
BLINDING_ACCURACY_WARNING_THRESHOLD = 0.40
DEFAULT_PERMUTATION_ITERATIONS = 10000
DEFAULT_BOOTSTRAP_RESAMPLES = 10000
DEFAULT_BOOTSTRAP_SEED = 20261219
DEFAULT_PERMUTATION_SEED = 20261224
DEFAULT_CONFIDENCE_LEVEL = 0.95
DEFAULT_SESOI_PRIMARY_OBJECTIVE = 0.08
DEFAULT_EQUIVALENCE_MARGIN_PRIMARY = 0.05
DEFAULT_SESOI_SECONDARY_RUBRIC = 5.0
DEFAULT_EQUIVALENCE_MARGIN_SECONDARY = 3.0
DEFAULT_BUDGET_DRIFT_THRESHOLD = 0.05

DEFAULT_RATER_REGISTRY: Dict[str, str] = {
    "human": "independent_human_rater",
    "neon": "neon_six_role_panel",
    "chatgpt": "chatgpt_independent_panel",
}

KNOWN_PRODUCTION_PROFILES: FrozenSet[str] = frozenset({"PLAN_A_PILOT_V1"})
KNOWN_TEST_PROFILES: FrozenSet[str] = frozenset({"CUSTOM_PLAN_A_REGRESSION"})
KNOWN_PROFILES: FrozenSet[str] = KNOWN_PRODUCTION_PROFILES | KNOWN_TEST_PROFILES

STAGE1_INHERITED_FIELDS: Tuple[str, ...] = (
    "profile_id",
    "target_commit_sha",
    "code_commit_sha",
    "expected_task_ids",
    "expected_replication_ids",
    "expected_objective_groups",
    "expected_blinded_groups",
    "bootstrap_resamples",
    "bootstrap_seed",
    "permutation_iterations",
    "permutation_seed",
    "confidence_level",
    "sesoi_primary_objective",
    "equivalence_margin_primary",
    "sesoi_secondary_rubric",
    "equivalence_margin_secondary",
    "budget_drift_threshold",
    "rater_registry",
)

CLAUDE_POST_EXECUTION_STAGES: FrozenSet[str] = frozenset(
    {"post_generation_leak_spot_check", "post_score_lock_discrepancy_audit"}
)
CLAUDE_VALID_STAGES: FrozenSet[str] = frozenset({"prereg_grader_audit"}) | CLAUDE_POST_EXECUTION_STAGES
CLAUDE_MAX_ALLOWED_ROUNDS = 5

DEFAULT_CLAUDE_ROUND_PLAN: Dict[str, str] = {
    "1": "prereg_grader_audit",
    "2": "prereg_grader_audit",
    "3": "post_generation_leak_spot_check",
    "4": "post_score_lock_discrepancy_audit",
}

DEFAULT_CLAUDE_ALLOWED_NOT_PERFORMED_REASONS: Tuple[str, ...] = (
    "NO_DISCREPANCY_TRIGGER",
    "CLAUDE_QUOTA_UNAVAILABLE",
    "SERVICE_UNAVAILABLE",
    "RESERVE_NOT_TRIGGERED",
)

DEFAULT_CLAUDE_AUDIT_POLICY: Dict[str, Any] = {
    "enabled": True,
    "mode": "audit_only",
    "maximum_rounds": 5,
    "planned_rounds": 4,
    "reserve_round": 5,
    "round_plan": dict(DEFAULT_CLAUDE_ROUND_PLAN),
    "allowed_not_performed_reasons": list(DEFAULT_CLAUDE_ALLOWED_NOT_PERFORMED_REASONS),
    "post_execution_modification": False,
    "winner_override": False,
}

STAGE2_EVIDENCE_HASH_FIELDS: Tuple[str, ...] = (
    "execution_manifest_sha256",
    "budget_manifest_sha256",
    "objective_scores_manifest_sha256",
    "packet_manifest_sha256",
    "raw_scores_manifest_sha256",
    "guess_manifest_sha256",
    "blind_mapping_commitment",
    "exclusion_decisions_sha256",
    "claude_audit_manifest_sha256",
)


def _default_policy_hash(tag: str) -> str:
    return hashlib.sha256(f"six-role-tot-bench:policy:{tag}:v1".encode("utf-8")).hexdigest()


FORBIDDEN_DEFAULT_POLICY_HASHES: FrozenSet[str] = frozenset(
    {
        _default_policy_hash("private_index_commitment"),
        _default_policy_hash("task_suite_commitment"),
        _default_policy_hash("analysis_plan"),
        _default_policy_hash("sampling_protocol"),
        _default_policy_hash("exclusion_policy"),
        _default_policy_hash("code_manifest"),
        _default_policy_hash("prereg_claude_audit_manifest"),
    }
)


def compute_canonical_sha256(payload: Any) -> str:
    """Compute deterministic UTF-8 SHA-256 of any JSON-serializable payload."""
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def compute_exclusion_decisions_sha256(
    excluded_task_ids: Sequence[str],
    excluded_units: Sequence[str],
    exclusion_flags: Optional[Mapping[str, Any]],
) -> str:
    """Compute deterministic SHA-256 over Stage 2 exclusion decisions."""
    payload = {
        "excluded_task_ids": sorted({str(t) for t in excluded_task_ids}),
        "excluded_units": sorted({str(u) for u in excluded_units}),
        "exclusion_flags": dict(sorted((exclusion_flags or {}).items())),
    }
    return compute_canonical_sha256(payload)


def _validate_claude_audit_policy(policy: Any, profile_id: str) -> Dict[str, Any]:
    if not isinstance(policy, Mapping):
        raise PreUnblindLockError(
            "claude_audit_policy must be a mapping.",
            error_code="CLAUDE_AUDIT_POLICY_VIOLATION",
        )
    enabled = policy.get("enabled")
    mode = policy.get("mode")
    max_rounds = policy.get("maximum_rounds")
    planned_rounds = policy.get("planned_rounds")
    post_exec_mod = policy.get("post_execution_modification")
    winner_override = policy.get("winner_override")

    if not isinstance(enabled, bool):
        raise PreUnblindLockError(
            "claude_audit_policy.enabled must be a boolean.",
            error_code="CLAUDE_AUDIT_POLICY_VIOLATION",
        )
    if mode != "audit_only":
        raise PreUnblindLockError(
            f"claude_audit_policy.mode must be 'audit_only', got {mode!r}.",
            error_code="CLAUDE_AUDIT_POLICY_VIOLATION",
        )
    if isinstance(max_rounds, bool) or not isinstance(max_rounds, int) or max_rounds != CLAUDE_MAX_ALLOWED_ROUNDS:
        raise PreUnblindLockError(
            f"claude_audit_policy.maximum_rounds must be {CLAUDE_MAX_ALLOWED_ROUNDS}, got {max_rounds!r}.",
            error_code="CLAUDE_AUDIT_POLICY_VIOLATION",
        )
    if isinstance(planned_rounds, bool) or not isinstance(planned_rounds, int) or not (0 <= planned_rounds <= max_rounds):
        raise PreUnblindLockError(
            f"claude_audit_policy.planned_rounds must be int in [0, {max_rounds}], got {planned_rounds!r}.",
            error_code="CLAUDE_AUDIT_POLICY_VIOLATION",
        )
    if profile_id == "PLAN_A_PILOT_V1" and planned_rounds != 4:
        raise PreUnblindLockError(
            f"PLAN_A_PILOT_V1 requires claude_audit_policy.planned_rounds == 4, got {planned_rounds!r}.",
            error_code="CLAUDE_AUDIT_POLICY_VIOLATION",
        )
    if post_exec_mod is not False:
        raise PreUnblindLockError(
            "claude_audit_policy.post_execution_modification must be False.",
            error_code="CLAUDE_AUDIT_POLICY_VIOLATION",
        )
    if winner_override is not False:
        raise PreUnblindLockError(
            "claude_audit_policy.winner_override must be False.",
            error_code="CLAUDE_AUDIT_POLICY_VIOLATION",
        )
    reserve_round = policy.get("reserve_round", 5)
    if isinstance(reserve_round, bool) or not isinstance(reserve_round, int) or reserve_round != 5:
        raise PreUnblindLockError(
            f"claude_audit_policy.reserve_round must be 5, got {reserve_round!r}.",
            error_code="CLAUDE_AUDIT_POLICY_VIOLATION",
        )
    round_plan = policy.get("round_plan", DEFAULT_CLAUDE_ROUND_PLAN)
    if not isinstance(round_plan, Mapping) or len(round_plan) != planned_rounds:
        raise PreUnblindLockError(
            "claude_audit_policy.round_plan must be a mapping matching planned_rounds.",
            error_code="CLAUDE_AUDIT_POLICY_VIOLATION",
        )
    norm_round_plan: Dict[str, str] = {}
    for rk, rv in sorted(round_plan.items(), key=lambda kv: str(kv[0])):
        if str(rk) not in {"1", "2", "3", "4", "5"} or rv not in CLAUDE_VALID_STAGES:
            raise PreUnblindLockError(
                f"Invalid claude_audit_policy.round_plan entry: {rk!r} -> {rv!r}.",
                error_code="CLAUDE_AUDIT_POLICY_VIOLATION",
            )
        norm_round_plan[str(rk)] = str(rv)
    allowed_reasons = policy.get("allowed_not_performed_reasons", list(DEFAULT_CLAUDE_ALLOWED_NOT_PERFORMED_REASONS))
    if not isinstance(allowed_reasons, list) or not all(isinstance(r, str) and r.strip() for r in allowed_reasons):
        raise PreUnblindLockError(
            "claude_audit_policy.allowed_not_performed_reasons must be a list of non-empty strings.",
            error_code="CLAUDE_AUDIT_POLICY_VIOLATION",
        )
    return {
        "enabled": enabled,
        "mode": "audit_only",
        "maximum_rounds": max_rounds,
        "planned_rounds": planned_rounds,
        "reserve_round": reserve_round,
        "round_plan": norm_round_plan,
        "allowed_not_performed_reasons": list(allowed_reasons),
        "post_execution_modification": False,
        "winner_override": False,
    }


def _is_valid_hex(value: Any, length: int) -> bool:
    if not isinstance(value, str) or len(value) != length:
        return False
    return all(ch in "0123456789abcdef" for ch in value.lower())


def _validate_rater_registry(registry: Any) -> Dict[str, str]:
    if not isinstance(registry, Mapping):
        raise PreUnblindLockError("rater_registry must be a mapping of {human, neon, chatgpt} -> panel_id.")
    if set(registry.keys()) != REQUIRED_RATER_ROLES:
        raise PreUnblindLockError(
            f"rater_registry keys must be exactly {sorted(REQUIRED_RATER_ROLES)}, got {sorted(registry.keys())}."
        )
    normalized: Dict[str, str] = {}
    seen_ids: set[str] = set()
    for role in sorted(REQUIRED_RATER_ROLES):
        pid = registry[role]
        if not isinstance(pid, str) or not pid.strip():
            raise PreUnblindLockError(f"rater_registry['{role}'] must be a non-empty string.")
        if "claude" in pid.lower():
            raise AuditOnlyContaminationError(
                f"rater_registry['{role}'] cannot register Claude auditor '{pid}'."
            )
        if pid in seen_ids:
            raise PreUnblindLockError(f"Duplicate panel_id '{pid}' in rater_registry.")
        seen_ids.add(pid)
        normalized[role] = pid
    return normalized


class ScoringAggregationError(ValueError):
    """Base error for scoring aggregation and unblinding."""

    def __init__(self, message: str, error_code: Optional[str] = None) -> None:
        super().__init__(message)
        self.error_code = error_code


class MissingScoreError(ScoringAggregationError):
    """Raised when any required score, resource, or metadata field is missing or non-finite."""


class CommitMismatchError(ScoringAggregationError):
    """Raised when independent evaluation raters did not evaluate the exact same commit SHA."""


class ScoreIntegrityError(ScoringAggregationError):
    """Raised when submitted raw_scores_sha256 is missing, empty, or does not match raw scores."""


class PacketHashMismatchError(ScoringAggregationError):
    """Raised when packet_sha256 is missing or inconsistent across raters or blind key map."""


class MissingRequiredRaterError(ScoringAggregationError):
    """Raised when the required 3-rater set (human, neon, chatgpt) is incomplete."""


class AuditOnlyContaminationError(ScoringAggregationError):
    """Raised when a Claude or audit_only record attempts to enter main evaluation aggregation."""


class MissingGroupGuessError(ScoringAggregationError):
    """Raised when Blinding Integrity Guess Test (group_guesses) is missing or incomplete."""


class DuplicateUnitError(ScoringAggregationError):
    """Raised when duplicate (task_id, replication_id) or candidate entries are supplied."""


class IncompleteSuiteError(ScoringAggregationError):
    """Raised when suite task/replication/group completeness does not match expected design."""


class BlindKeyIntegrityError(ScoringAggregationError):
    """Raised when the blind key seal or packet digest does not match."""


class PreUnblindLockError(ScoringAggregationError):
    """Raised when preregistration_lock or pre_unblind_lock is missing, unlocked, tampered, or mismatched."""


class PreregisteredUnitSetMismatchError(ScoringAggregationError):
    """Raised when actual units or caller-supplied group sets conflict with the pre-registered lock."""


class UnblindLockBindingError(ScoringAggregationError):
    """Raised when post-unblind aggregation lock SHA-256 or target_commit_sha does not match unit bindings."""


def _parse_axis_score(value: Any, context: str) -> float:
    if value is None or value == "":
        raise MissingScoreError(f"Missing score in {context} (imputation forbidden).")
    if isinstance(value, bool):
        raise MissingScoreError(f"Boolean is not a valid score in {context}.")
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise MissingScoreError(f"Non-numeric score {value!r} in {context}.") from exc
    if not math.isfinite(num):
        raise MissingScoreError(f"Non-finite score {value!r} in {context} (imputation forbidden).")
    if num < AXIS_MIN or num > AXIS_MAX:
        raise ScoringAggregationError(
            f"Score {num} out of bounds [{AXIS_MIN}, {AXIS_MAX}] in {context}."
        )
    return num


def _require_finite_range(
    value: Any,
    context: str,
    min_val: Optional[float] = None,
    max_val: Optional[float] = None,
    strict_min: bool = False,
) -> float:
    if value is None or isinstance(value, bool):
        raise MissingScoreError(f"Missing or invalid numeric value in {context}: {value!r}.")
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise MissingScoreError(f"Non-numeric value in {context}: {value!r}.") from exc
    if not math.isfinite(num):
        raise MissingScoreError(f"Non-finite value in {context}: {value!r}.")
    if min_val is not None:
        if strict_min and num <= min_val:
            raise ScoringAggregationError(f"Value {num} must be > {min_val} in {context}.")
        if not strict_min and num < min_val:
            raise ScoringAggregationError(f"Value {num} must be >= {min_val} in {context}.")
    if max_val is not None and num > max_val:
        raise ScoringAggregationError(f"Value {num} must be <= {max_val} in {context}.")
    return num


def _infer_rater_role(panel_id: str, rater_type: str, explicit_role: Optional[str]) -> str:
    if explicit_role is not None:
        role = str(explicit_role).strip().lower()
        if role:
            return role
    if rater_type == "human_rater":
        return "human"
    lowered = panel_id.lower()
    if "claude" in lowered:
        return "claude"
    if "human" in lowered:
        return "human"
    if "neon" in lowered:
        return "neon"
    if "chatgpt" in lowered or "gpt" in lowered:
        return "chatgpt"
    return lowered


def compute_raw_scores_sha256(
    panel_id: str,
    target_commit_sha: str,
    task_id: str,
    replication_id: str,
    scores: Mapping[str, Mapping[str, float]],
    packet_sha256: Optional[str] = None,
) -> str:
    canonical_scores = {
        str(cand): {axis: float(scores[cand][axis]) for axis in RUBRIC_AXES}
        for cand in sorted(scores.keys())
    }
    payload: Dict[str, Any] = {
        "panel_id": panel_id,
        "target_commit_sha": target_commit_sha,
        "task_id": task_id,
        "replication_id": replication_id,
        "scores": canonical_scores,
    }
    if packet_sha256 is not None:
        payload["packet_sha256"] = packet_sha256
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def wilson_score_interval(
    successes: int,
    total: int,
    z: float = WILSON_Z_95,
) -> Tuple[float, float]:
    if total <= 0 or successes < 0 or successes > total:
        raise ScoringAggregationError(f"Invalid binomial counts: successes={successes}, total={total}.")
    p_hat = successes / float(total)
    z2 = z * z
    denom = 1.0 + z2 / float(total)
    center = (p_hat + z2 / (2.0 * total)) / denom
    margin = (z / denom) * math.sqrt((p_hat * (1.0 - p_hat) + z2 / (4.0 * total)) / float(total))
    return max(0.0, center - margin), min(1.0, center + margin)


def _validate_panel_payload(payload: Mapping[str, Any], source: str) -> Dict[str, Any]:
    # C1-C: Reject Claude / audit_only records immediately
    record_mode = str(payload.get("record_mode") or "").strip().lower()
    panel_id = payload.get("panel_id")
    explicit_role = payload.get("rater_role")
    if record_mode == "audit_only":
        raise AuditOnlyContaminationError(
            f"Record in {source} is marked record_mode='audit_only' and cannot enter main aggregation."
        )
    if isinstance(panel_id, str) and "claude" in panel_id.lower():
        raise AuditOnlyContaminationError(
            f"Claude spot-check auditor ('{panel_id}') cannot enter main 3-rater evaluation aggregation."
        )
    if isinstance(explicit_role, str) and explicit_role.strip().lower() == "claude":
        raise AuditOnlyContaminationError(
            f"rater_role='claude' in {source} is audit_only and forbidden from main aggregation."
        )

    rater_type = payload.get("rater_type", "ai_panel")
    commit_sha = payload.get("target_commit_sha")
    packet_sha = payload.get("packet_sha256")
    task_id = payload.get("task_id")
    replication_id = payload.get("replication_id")
    raw_scores = payload.get("scores")
    provided_hash = payload.get("raw_scores_sha256")
    guesses = payload.get("group_guesses")

    if not panel_id or not isinstance(panel_id, str):
        raise MissingScoreError(f"Missing panel_id in {source}.")
    if rater_type not in VALID_RATER_TYPES:
        raise ScoringAggregationError(f"Invalid rater_type '{rater_type}' in {source}.")
    if not commit_sha or not isinstance(commit_sha, str) or len(commit_sha) != 40:
        raise MissingScoreError(f"Missing or invalid 40-char target_commit_sha in {source}.")
    if not packet_sha or not isinstance(packet_sha, str) or len(packet_sha) != 64:
        raise PacketHashMismatchError(f"Missing or invalid 64-char packet_sha256 in {source}.")
    if not task_id or not isinstance(task_id, str):
        raise MissingScoreError(f"Missing task_id in {source}.")
    if not replication_id or not isinstance(replication_id, str):
        raise MissingScoreError(f"Missing replication_id in {source}.")
    if not isinstance(raw_scores, Mapping) or not raw_scores:
        raise MissingScoreError(f"Missing scores mapping in {source}.")

    validated_scores: Dict[str, Dict[str, float]] = {}
    for cand_id, axes in raw_scores.items():
        if not isinstance(axes, Mapping):
            raise MissingScoreError(f"Axes for {cand_id} in {source} must be a mapping.")
        axis_scores: Dict[str, float] = {}
        for axis in RUBRIC_AXES:
            axis_scores[axis] = _parse_axis_score(axes.get(axis), f"{source}:{cand_id}.{axis}")
        validated_scores[str(cand_id)] = axis_scores

    if not provided_hash or not isinstance(provided_hash, str) or len(provided_hash) != 64:
        raise ScoreIntegrityError(
            f"Missing or invalid 64-char raw_scores_sha256 for {panel_id} ({source})."
        )
    hash_with_pkt = compute_raw_scores_sha256(
        panel_id=panel_id,
        target_commit_sha=commit_sha,
        task_id=task_id,
        replication_id=replication_id,
        scores=validated_scores,
        packet_sha256=packet_sha,
    )
    hash_without_pkt = compute_raw_scores_sha256(
        panel_id=panel_id,
        target_commit_sha=commit_sha,
        task_id=task_id,
        replication_id=replication_id,
        scores=validated_scores,
        packet_sha256=None,
    )
    if provided_hash not in (hash_with_pkt, hash_without_pkt):
        raise ScoreIntegrityError(
            f"Immutable raw_scores_sha256 mismatch for {panel_id} ({source})."
        )

    if not isinstance(guesses, Mapping) or not guesses:
        raise MissingGroupGuessError(
            f"Missing Blinding Integrity Guess Test (group_guesses) for {panel_id} ({source})."
        )
    validated_guesses: Dict[str, str] = {}
    for cand_id in validated_scores.keys():
        gval = guesses.get(cand_id)
        if not isinstance(gval, str) or gval not in VALID_BLINDED_GROUP_IDS:
            raise MissingGroupGuessError(
                f"Missing or invalid blinded group_guess for {cand_id} in {panel_id} ({source}): got {gval!r}."
            )
        validated_guesses[cand_id] = gval

    inferred_role = _infer_rater_role(panel_id, rater_type, explicit_role)
    if inferred_role == "claude":
        raise AuditOnlyContaminationError(f"Claude rater ('{panel_id}') forbidden in main aggregation.")

    return {
        "panel_id": panel_id,
        "rater_type": rater_type,
        "rater_role": inferred_role,
        "target_commit_sha": commit_sha,
        "packet_sha256": packet_sha,
        "task_id": task_id,
        "replication_id": replication_id,
        "scores": validated_scores,
        "raw_scores_sha256": provided_hash,
        "group_guesses": validated_guesses,
    }


def _average_ranks(values: Sequence[float]) -> Tuple[List[float], float]:
    n = len(values)
    indexed = sorted(enumerate(values), key=lambda pair: pair[1])
    ranks = [0.0] * n
    tie_correction = 0.0
    i = 0
    while i < n:
        j = i
        while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j + 2) / 2.0
        for pos in range(i, j + 1):
            ranks[indexed[pos][0]] = avg_rank
        t = j - i + 1
        if t > 1:
            tie_correction += float(t**3 - t)
        i = j + 1
    return ranks, tie_correction


def compute_icc_2_1_and_3_1(matrix: Sequence[Sequence[float]]) -> Tuple[Optional[float], Optional[float]]:
    n = len(matrix)
    if n < 2:
        return None, None
    k = len(matrix[0])
    if k < 2 or any(len(row) != k for row in matrix):
        return None, None

    grand_mean = sum(sum(row) for row in matrix) / float(n * k)
    row_means = [sum(row) / float(k) for row in matrix]
    col_means = [sum(matrix[i][j] for i in range(n)) / float(n) for j in range(k)]

    ss_between = k * sum((rm - grand_mean) ** 2 for rm in row_means)
    ss_raters = n * sum((cm - grand_mean) ** 2 for cm in col_means)
    ss_error = sum(
        (matrix[i][j] - row_means[i] - col_means[j] + grand_mean) ** 2
        for i in range(n)
        for j in range(k)
    )

    bms = ss_between / float(n - 1)
    jms = ss_raters / float(k - 1)
    ems = ss_error / float((n - 1) * (k - 1))

    denom_2_1 = bms + (k - 1) * ems + (k / float(n)) * (jms - ems)
    denom_3_1 = bms + (k - 1) * ems

    icc_2_1 = (bms - ems) / denom_2_1 if denom_2_1 != 0.0 else None
    icc_3_1 = (bms - ems) / denom_3_1 if denom_3_1 != 0.0 else None
    return icc_2_1, icc_3_1


def compute_kendalls_w(matrix: Sequence[Sequence[float]]) -> Optional[float]:
    n = len(matrix)
    if n < 2:
        return None
    k = len(matrix[0])
    if k < 2 or any(len(row) != k for row in matrix):
        return None

    rank_sums = [0.0] * n
    total_tie_corr = 0.0
    for j in range(k):
        col = [matrix[i][j] for i in range(n)]
        ranks, tie_corr = _average_ranks(col)
        total_tie_corr += tie_corr
        for i in range(n):
            rank_sums[i] += ranks[i]

    mean_rank_sum = sum(rank_sums) / float(n)
    s_stat = sum((rs - mean_rank_sum) ** 2 for rs in rank_sums)
    denom = (k**2) * (n**3 - n) - k * total_tie_corr
    if denom <= 0.0:
        return None
    return (12.0 * s_stat) / float(denom)


def compute_kendalls_tau_b(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    n = len(xs)
    if n < 2 or len(ys) != n:
        return None
    concordant = 0
    discordant = 0
    ties_x = 0
    ties_y = 0
    for i in range(n):
        for j in range(i + 1, n):
            dx = xs[i] - xs[j]
            dy = ys[i] - ys[j]
            if dx == 0.0 and dy == 0.0:
                continue
            if dx == 0.0:
                ties_x += 1
            elif dy == 0.0:
                ties_y += 1
            elif dx * dy > 0.0:
                concordant += 1
            else:
                discordant += 1
    denom = math.sqrt((concordant + discordant + ties_x) * (concordant + discordant + ties_y))
    if denom == 0.0:
        return None
    return (concordant - discordant) / denom


def _pearson_r(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    n = len(xs)
    if n < 2 or len(ys) != n:
        return None
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    den_x = math.sqrt(sum((x - mean_x) ** 2 for x in xs))
    den_y = math.sqrt(sum((y - mean_y) ** 2 for y in ys))
    if den_x == 0.0 or den_y == 0.0:
        return None
    return num / (den_x * den_y)


def aggregate_blind_raters(
    raters: Sequence[Mapping[str, Any]],
    objective_scores: Optional[Mapping[str, float]] = None,
    required_rater_roles: Sequence[str] = ("human", "neon", "chatgpt"),
) -> Dict[str, Any]:
    """Aggregate exact 3-rater set (human, neon, chatgpt) for blinded 4 groups."""
    validated = [_validate_panel_payload(r, source=f"rater_{i}") for i, r in enumerate(raters)]
    if len(validated) != len(required_rater_roles):
        raise MissingRequiredRaterError(
            f"Main aggregation requires exactly {len(required_rater_roles)} raters "
            f"({list(required_rater_roles)}), got {len(validated)}."
        )

    ref = validated[0]
    ref_cands = set(ref["scores"].keys())

    panel_ids_seen: set[str] = set()
    present_roles: set[str] = set()
    has_human_type = False

    for r in validated:
        if r["panel_id"] in panel_ids_seen:
            raise DuplicateUnitError(f"Duplicate panel_id '{r['panel_id']}' in raters.")
        panel_ids_seen.add(r["panel_id"])
        present_roles.add(r["rater_role"])
        if r["rater_type"] == "human_rater":
            has_human_type = True
        if r["target_commit_sha"] != ref["target_commit_sha"]:
            raise CommitMismatchError(
                f"Raters evaluated different commits: {ref['target_commit_sha']} vs {r['target_commit_sha']}."
            )
        if r["packet_sha256"] != ref["packet_sha256"]:
            raise PacketHashMismatchError(
                f"Raters evaluated different packets: {ref['packet_sha256']} vs {r['packet_sha256']}."
            )
        if r["task_id"] != ref["task_id"] or r["replication_id"] != ref["replication_id"]:
            raise ScoringAggregationError(
                f"Raters evaluated different units: ({ref['task_id']}, {ref['replication_id']}) "
                f"vs ({r['task_id']}, {r['replication_id']})."
            )
        if set(r["scores"].keys()) != ref_cands:
            raise MissingScoreError(
                f"Candidate mismatch across raters: {sorted(ref_cands)} vs {sorted(r['scores'].keys())}."
            )

    if present_roles != set(required_rater_roles) or not has_human_type:
        raise MissingRequiredRaterError(
            f"Required rater roles {sorted(required_rater_roles)} with human_rater not satisfied "
            f"(present={sorted(present_roles)}, has_human_type={has_human_type})."
        )

    sorted_cands = sorted(ref_cands)
    totals_matrix: List[List[float]] = []
    candidate_summary: Dict[str, Dict[str, Any]] = {}
    disagreement_flags: List[Dict[str, Any]] = []

    for cand in sorted_cands:
        rater_totals: Dict[str, float] = {}
        row_totals: List[float] = []
        for r in validated:
            tot = sum(r["scores"][cand].values())
            rater_totals[r["panel_id"]] = round(tot, 4)
            row_totals.append(tot)
        totals_matrix.append(row_totals)

        axis_consensus: Dict[str, float] = {}
        for axis in RUBRIC_AXES:
            vals = [r["scores"][cand][axis] for r in validated]
            axis_consensus[axis] = round(sum(vals) / len(vals), 4)
            spread = max(vals) - min(vals)
            if spread >= 5.0:
                disagreement_flags.append(
                    {
                        "candidate_id": cand,
                        "axis": axis,
                        "by_rater": {r["panel_id"]: r["scores"][cand][axis] for r in validated},
                        "spread": round(spread, 4),
                    }
                )

        obj_val: Optional[float] = None
        if objective_scores is not None:
            if cand not in objective_scores:
                raise MissingScoreError(f"Missing objective score for {cand} (imputation forbidden).")
            obj_val = _require_finite_range(
                objective_scores[cand], context=f"objective.{cand}", min_val=0.0, max_val=1.0
            )

        candidate_summary[cand] = {
            "primary_objective_score": obj_val,
            "secondary_consensus_total": sum(row_totals) / float(len(row_totals)),
            "secondary_by_rater": rater_totals,
            "axis_consensus": axis_consensus,
        }

    icc_2_1, icc_3_1 = compute_icc_2_1_and_3_1(totals_matrix)
    kendall_w = compute_kendalls_w(totals_matrix)

    pairwise_metrics: Dict[str, Dict[str, Any]] = {}
    all_pair_maes: List[float] = []
    for i in range(len(validated)):
        for j in range(i + 1, len(validated)):
            xs = [totals_matrix[row_idx][i] for row_idx in range(len(sorted_cands))]
            ys = [totals_matrix[row_idx][j] for row_idx in range(len(sorted_cands))]
            mae = sum(abs(a - b) for a, b in zip(xs, ys)) / len(xs)
            all_pair_maes.append(mae)
            pr = _pearson_r(xs, ys)
            tau_b = compute_kendalls_tau_b(xs, ys)
            pair_key = f"{validated[i]['panel_id']}__vs__{validated[j]['panel_id']}"
            pairwise_metrics[pair_key] = {
                "total_score_mae": round(mae, 4),
                "pearson_r": round(pr, 6) if pr is not None else None,
                "kendalls_tau_b": round(tau_b, 6) if tau_b is not None else None,
            }

    consensus_mean = sum(c["secondary_consensus_total"] for c in candidate_summary.values()) / len(sorted_cands)
    per_rater_diagnostics: Dict[str, Dict[str, Any]] = {}
    for col_idx, r in enumerate(validated):
        col_vals = [totals_matrix[row_idx][col_idx] for row_idx in range(len(sorted_cands))]
        rmean = sum(col_vals) / len(col_vals)
        per_rater_diagnostics[r["panel_id"]] = {
            "rater_type": r["rater_type"],
            "rater_role": r["rater_role"],
            "raw_scores_sha256": r["raw_scores_sha256"],
            "mean_total_score": round(rmean, 4),
            "bias_vs_consensus_mean": round(rmean - consensus_mean, 4),
        }

    group_guesses_by_rater = {r["panel_id"]: r["group_guesses"] for r in validated}

    return {
        "blinded": True,
        "task_id": ref["task_id"],
        "replication_id": ref["replication_id"],
        "target_commit_sha": ref["target_commit_sha"],
        "packet_sha256": ref["packet_sha256"],
        "raters": [
            {
                "panel_id": r["panel_id"],
                "rater_type": r["rater_type"],
                "rater_role": r["rater_role"],
                "raw_scores_sha256": r["raw_scores_sha256"],
            }
            for r in validated
        ],
        "has_human_rater": has_human_type,
        "present_rater_roles": sorted(present_roles),
        "inter_rater_agreement": {
            "icc_2_1": round(icc_2_1, 6) if icc_2_1 is not None else None,
            "icc_3_1": round(icc_3_1, 6) if icc_3_1 is not None else None,
            "kendalls_w": round(kendall_w, 6) if kendall_w is not None else None,
            "mean_pairwise_mae": round(sum(all_pair_maes) / len(all_pair_maes), 4),
            "pairwise": pairwise_metrics,
            "disagreement_flags_ge_5": disagreement_flags,
        },
        "per_rater_diagnostics": per_rater_diagnostics,
        "group_guesses_by_rater": group_guesses_by_rater,
        "candidates": candidate_summary,
    }


def create_preregistration_lock(
    target_commit_sha: str,
    public_sealed_manifest_sha256: str,
    profile_id: str = "PLAN_A_PILOT_V1",
    expected_task_ids: Sequence[str] = (),
    expected_replication_ids: Sequence[str] = DEFAULT_EXPECTED_REPLICATIONS,
    expected_objective_groups: Sequence[str] = DEFAULT_OBJECTIVE_GROUPS,
    expected_blinded_groups: Sequence[str] = DEFAULT_BLINDED_GROUPS,
    bootstrap_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED,
    permutation_iterations: int = DEFAULT_PERMUTATION_ITERATIONS,
    permutation_seed: int = DEFAULT_PERMUTATION_SEED,
    confidence_level: float = DEFAULT_CONFIDENCE_LEVEL,
    sesoi_primary_objective: float = DEFAULT_SESOI_PRIMARY_OBJECTIVE,
    equivalence_margin_primary: float = DEFAULT_EQUIVALENCE_MARGIN_PRIMARY,
    sesoi_secondary_rubric: float = DEFAULT_SESOI_SECONDARY_RUBRIC,
    equivalence_margin_secondary: float = DEFAULT_EQUIVALENCE_MARGIN_SECONDARY,
    budget_drift_threshold: float = DEFAULT_BUDGET_DRIFT_THRESHOLD,
    rater_registry: Optional[Mapping[str, str]] = None,
    code_commit_sha: Optional[str] = None,
    code_manifest_sha256: Optional[str] = None,
    preregistration_commit_sha: Optional[str] = None,
    private_index_commitment: Optional[str] = None,
    task_suite_commitment: Optional[str] = None,
    analysis_plan_sha256: Optional[str] = None,
    sampling_protocol_sha256: Optional[str] = None,
    exclusion_policy_sha256: Optional[str] = None,
    claude_audit_policy: Optional[Mapping[str, Any]] = None,
    prereg_claude_audit_manifest_sha256: Optional[str] = None,
) -> Dict[str, Any]:
    """Stage 1 lock (pre-execution): immutably freezes ALL statistical, design, rater, and commitment constants.

    C7-B01: In production profile PLAN_A_PILOT_V1, fixed-tag default policy hashes are strictly
    forbidden; all real file/entity hashes must be explicitly provided.
    """
    resolved_code_sha = target_commit_sha if code_commit_sha is None else code_commit_sha
    if not _is_valid_hex(target_commit_sha, 40) or not _is_valid_hex(resolved_code_sha, 40):
        raise PreUnblindLockError("target_commit_sha / code_commit_sha must be a 40-char hex string.")
    if target_commit_sha != resolved_code_sha:
        raise PreUnblindLockError("target_commit_sha and code_commit_sha must match.")
    if preregistration_commit_sha is not None and not _is_valid_hex(preregistration_commit_sha, 40):
        raise PreUnblindLockError("preregistration_commit_sha must be a 40-char hex string when provided.")
    if not _is_valid_hex(public_sealed_manifest_sha256, 64):
        raise PreUnblindLockError("public_sealed_manifest_sha256 must be a 64-char hex string.")

    is_production = profile_id in KNOWN_PRODUCTION_PROFILES

    if is_production:
        explicit_required = (
            ("code_manifest_sha256", code_manifest_sha256),
            ("private_index_commitment", private_index_commitment),
            ("task_suite_commitment", task_suite_commitment),
            ("analysis_plan_sha256", analysis_plan_sha256),
            ("sampling_protocol_sha256", sampling_protocol_sha256),
            ("exclusion_policy_sha256", exclusion_policy_sha256),
        )
        for fname, fval in explicit_required:
            if fval is None:
                raise PreUnblindLockError(
                    f"PLAN_A_PILOT_V1 forbids default tag hash; explicit '{fname}' is mandatory.",
                    error_code="STAGE1_DEFAULT_POLICY_HASH_FORBIDDEN",
                )
            if not _is_valid_hex(fval, 64):
                raise PreUnblindLockError(
                    f"{fname} must be a 64-char hex string.",
                    error_code="STAGE1_LOCK_INVALID",
                )
            if fval in FORBIDDEN_DEFAULT_POLICY_HASHES:
                raise PreUnblindLockError(
                    f"PLAN_A_PILOT_V1 forbids default tag hash for '{fname}'.",
                    error_code="STAGE1_DEFAULT_POLICY_HASH_FORBIDDEN",
                )
        resolved_code_manifest = str(code_manifest_sha256)
        resolved_private_idx = str(private_index_commitment)
        resolved_task_suite = str(task_suite_commitment)
        resolved_analysis_sha = str(analysis_plan_sha256)
        resolved_sampling_sha = str(sampling_protocol_sha256)
        resolved_exclusion_sha = str(exclusion_policy_sha256)
    else:
        resolved_code_manifest = (
            _default_policy_hash("code_manifest") if code_manifest_sha256 is None else code_manifest_sha256
        )
        resolved_private_idx = (
            _default_policy_hash("private_index_commitment")
            if private_index_commitment is None
            else private_index_commitment
        )
        resolved_task_suite = (
            _default_policy_hash("task_suite_commitment")
            if task_suite_commitment is None
            else task_suite_commitment
        )
        resolved_analysis_sha = (
            _default_policy_hash("analysis_plan") if analysis_plan_sha256 is None else analysis_plan_sha256
        )
        resolved_sampling_sha = (
            _default_policy_hash("sampling_protocol")
            if sampling_protocol_sha256 is None
            else sampling_protocol_sha256
        )
        resolved_exclusion_sha = (
            _default_policy_hash("exclusion_policy")
            if exclusion_policy_sha256 is None
            else exclusion_policy_sha256
        )
        for fname, fval in (
            ("code_manifest_sha256", resolved_code_manifest),
            ("private_index_commitment", resolved_private_idx),
            ("task_suite_commitment", resolved_task_suite),
            ("analysis_plan_sha256", resolved_analysis_sha),
            ("sampling_protocol_sha256", resolved_sampling_sha),
            ("exclusion_policy_sha256", resolved_exclusion_sha),
        ):
            if not _is_valid_hex(fval, 64):
                raise PreUnblindLockError(f"{fname} must be a 64-char hex string.")

    validated_claude_policy = _validate_claude_audit_policy(
        DEFAULT_CLAUDE_AUDIT_POLICY if claude_audit_policy is None else claude_audit_policy,
        profile_id=profile_id,
    )

    if is_production and validated_claude_policy["enabled"] is True:
        if prereg_claude_audit_manifest_sha256 is None or not _is_valid_hex(prereg_claude_audit_manifest_sha256, 64):
            raise PreUnblindLockError(
                "PLAN_A_PILOT_V1 with claude_audit_policy.enabled=True requires a valid 64-char hex 'prereg_claude_audit_manifest_sha256'.",
                error_code="PREREG_CLAUDE_MANIFEST_MISSING",
            )
        if prereg_claude_audit_manifest_sha256 in FORBIDDEN_DEFAULT_POLICY_HASHES:
            raise PreUnblindLockError(
                "PLAN_A_PILOT_V1 forbids default tag hash for 'prereg_claude_audit_manifest_sha256'.",
                error_code="STAGE1_DEFAULT_POLICY_HASH_FORBIDDEN",
            )
    elif prereg_claude_audit_manifest_sha256 is not None:
        if not _is_valid_hex(prereg_claude_audit_manifest_sha256, 64):
            raise PreUnblindLockError(
                "prereg_claude_audit_manifest_sha256 must be a 64-char hex string.",
                error_code="STAGE1_LOCK_INVALID",
            )
        if is_production and prereg_claude_audit_manifest_sha256 in FORBIDDEN_DEFAULT_POLICY_HASHES:
            raise PreUnblindLockError(
                "PLAN_A_PILOT_V1 forbids default tag hash for 'prereg_claude_audit_manifest_sha256'.",
                error_code="STAGE1_DEFAULT_POLICY_HASH_FORBIDDEN",
            )

    if bootstrap_resamples < 100:
        raise PreUnblindLockError("bootstrap_resamples must be >= 100.")
    if permutation_iterations < 1000:
        raise PreUnblindLockError("permutation_iterations must be >= 1000.")
    if not (0.0 < confidence_level < 1.0):
        raise PreUnblindLockError("confidence_level must be in (0, 1).")
    if not math.isfinite(budget_drift_threshold) or budget_drift_threshold <= 0.0:
        raise PreUnblindLockError("budget_drift_threshold must be finite and > 0.")

    validated_registry = _validate_rater_registry(
        DEFAULT_RATER_REGISTRY if rater_registry is None else rater_registry
    )

    _validate_profile_constraints(
        profile_id=profile_id,
        expected_task_ids=expected_task_ids,
        expected_replication_ids=expected_replication_ids,
        expected_objective_groups=expected_objective_groups,
        expected_blinded_groups=expected_blinded_groups,
    )

    if profile_id == "PLAN_A_PILOT_V1":
        if permutation_iterations < DEFAULT_PERMUTATION_ITERATIONS:
            raise PreUnblindLockError(
                f"PLAN_A_PILOT_V1 requires permutation_iterations >= {DEFAULT_PERMUTATION_ITERATIONS}."
            )
        if not math.isclose(confidence_level, DEFAULT_CONFIDENCE_LEVEL, rel_tol=0.0, abs_tol=1e-12):
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires confidence_level == 0.95.")
        if not math.isclose(budget_drift_threshold, DEFAULT_BUDGET_DRIFT_THRESHOLD, rel_tol=0.0, abs_tol=1e-12):
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires budget_drift_threshold == 0.05.")
        if not math.isclose(sesoi_primary_objective, DEFAULT_SESOI_PRIMARY_OBJECTIVE, rel_tol=0.0, abs_tol=1e-12):
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires sesoi_primary_objective == 0.08.")
        if not math.isclose(equivalence_margin_primary, DEFAULT_EQUIVALENCE_MARGIN_PRIMARY, rel_tol=0.0, abs_tol=1e-12):
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires equivalence_margin_primary == 0.05.")
        if not math.isclose(sesoi_secondary_rubric, DEFAULT_SESOI_SECONDARY_RUBRIC, rel_tol=0.0, abs_tol=1e-12):
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires sesoi_secondary_rubric == 5.0.")
        if not math.isclose(equivalence_margin_secondary, DEFAULT_EQUIVALENCE_MARGIN_SECONDARY, rel_tol=0.0, abs_tol=1e-12):
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires equivalence_margin_secondary == 3.0.")

    core = {
        "schema_version": "3.0.0",
        "lock_stage": "preregistration_lock",
        "locked": True,
        "profile_id": profile_id,
        "code_commit_sha": resolved_code_sha,
        "code_manifest_sha256": resolved_code_manifest,
        "preregistration_commit_sha": preregistration_commit_sha,
        "target_commit_sha": target_commit_sha,
        "public_sealed_manifest_sha256": public_sealed_manifest_sha256,
        "private_index_commitment": resolved_private_idx,
        "task_suite_commitment": resolved_task_suite,
        "analysis_plan_sha256": resolved_analysis_sha,
        "sampling_protocol_sha256": resolved_sampling_sha,
        "exclusion_policy_sha256": resolved_exclusion_sha,
        "claude_audit_policy": validated_claude_policy,
        "prereg_claude_audit_manifest_sha256": prereg_claude_audit_manifest_sha256,
        "expected_task_ids": sorted({str(t) for t in expected_task_ids}),
        "expected_replication_ids": sorted({str(r) for r in expected_replication_ids}),
        "expected_objective_groups": sorted({str(g) for g in expected_objective_groups}),
        "expected_blinded_groups": sorted({str(g) for g in expected_blinded_groups}),
        "bootstrap_resamples": int(bootstrap_resamples),
        "bootstrap_seed": int(bootstrap_seed),
        "permutation_iterations": int(permutation_iterations),
        "permutation_seed": int(permutation_seed),
        "confidence_level": float(confidence_level),
        "sesoi_primary_objective": float(sesoi_primary_objective),
        "equivalence_margin_primary": float(equivalence_margin_primary),
        "sesoi_secondary_rubric": float(sesoi_secondary_rubric),
        "equivalence_margin_secondary": float(equivalence_margin_secondary),
        "budget_drift_threshold": float(budget_drift_threshold),
        "rater_registry": validated_registry,
    }
    encoded = json.dumps(core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    out = dict(core)
    out["preregistration_lock_sha256"] = hashlib.sha256(encoded).hexdigest()
    return out


def verify_preregistration_lock(
    lock_payload: Optional[Mapping[str, Any]],
    require_production_profile: bool = False,
) -> None:
    if not isinstance(lock_payload, Mapping):
        raise PreUnblindLockError("preregistration_lock is missing or invalid.", error_code="STAGE1_LOCK_INVALID")
    required = (
        "schema_version",
        "lock_stage",
        "locked",
        "profile_id",
        "code_commit_sha",
        "code_manifest_sha256",
        "target_commit_sha",
        "public_sealed_manifest_sha256",
        "private_index_commitment",
        "task_suite_commitment",
        "analysis_plan_sha256",
        "sampling_protocol_sha256",
        "exclusion_policy_sha256",
        "claude_audit_policy",
        "expected_task_ids",
        "expected_replication_ids",
        "expected_objective_groups",
        "expected_blinded_groups",
        "bootstrap_resamples",
        "bootstrap_seed",
        "permutation_iterations",
        "permutation_seed",
        "confidence_level",
        "sesoi_primary_objective",
        "equivalence_margin_primary",
        "sesoi_secondary_rubric",
        "equivalence_margin_secondary",
        "budget_drift_threshold",
        "rater_registry",
        "preregistration_lock_sha256",
    )
    for field in required:
        if field not in lock_payload or lock_payload[field] is None:
            raise PreUnblindLockError(
                f"preregistration_lock missing required field '{field}'.",
                error_code="STAGE1_LOCK_INVALID",
            )
    if lock_payload["locked"] is not True or lock_payload["lock_stage"] != "preregistration_lock":
        raise PreUnblindLockError("preregistration_lock is not properly locked.", error_code="STAGE1_LOCK_UNLOCKED")

    profile_id = str(lock_payload["profile_id"])
    allowed_profiles = KNOWN_PRODUCTION_PROFILES if require_production_profile else KNOWN_PROFILES
    if profile_id not in allowed_profiles:
        raise PreUnblindLockError(
            f"Unknown or non-permitted profile_id in preregistration_lock: {profile_id!r}.",
            error_code="STAGE1_LOCK_INVALID",
        )

    if not _is_valid_hex(lock_payload["code_commit_sha"], 40) or lock_payload["code_commit_sha"] != lock_payload["target_commit_sha"]:
        raise PreUnblindLockError(
            "preregistration_lock code_commit_sha / target_commit_sha invalid or mismatched.",
            error_code="STAGE1_LOCK_INVALID",
        )
    if lock_payload.get("preregistration_commit_sha") is not None and not _is_valid_hex(
        lock_payload.get("preregistration_commit_sha"), 40
    ):
        raise PreUnblindLockError(
            "preregistration_lock preregistration_commit_sha must be 40-char hex when provided.",
            error_code="STAGE1_LOCK_INVALID",
        )

    hash_fields = (
        "code_manifest_sha256",
        "public_sealed_manifest_sha256",
        "private_index_commitment",
        "task_suite_commitment",
        "analysis_plan_sha256",
        "sampling_protocol_sha256",
        "exclusion_policy_sha256",
    )
    for hfield in hash_fields:
        hval = lock_payload[hfield]
        if not _is_valid_hex(hval, 64):
            raise PreUnblindLockError(
                f"preregistration_lock '{hfield}' must be a 64-char hex string.",
                error_code="STAGE1_LOCK_INVALID",
            )
        if profile_id in KNOWN_PRODUCTION_PROFILES and hval in FORBIDDEN_DEFAULT_POLICY_HASHES:
            raise PreUnblindLockError(
                f"PLAN_A_PILOT_V1 forbids default tag hash for '{hfield}'.",
                error_code="STAGE1_DEFAULT_POLICY_HASH_FORBIDDEN",
            )

    validated_claude_policy = _validate_claude_audit_policy(
        lock_payload["claude_audit_policy"], profile_id=profile_id
    )
    pc_sha = lock_payload.get("prereg_claude_audit_manifest_sha256")
    if profile_id in KNOWN_PRODUCTION_PROFILES and validated_claude_policy["enabled"] is True:
        if pc_sha is None or not _is_valid_hex(pc_sha, 64):
            raise PreUnblindLockError(
                "PLAN_A_PILOT_V1 with claude_audit_policy.enabled=True requires a valid 64-char hex 'prereg_claude_audit_manifest_sha256'.",
                error_code="PREREG_CLAUDE_MANIFEST_MISSING",
            )
        if pc_sha in FORBIDDEN_DEFAULT_POLICY_HASHES:
            raise PreUnblindLockError(
                "PLAN_A_PILOT_V1 forbids default tag hash for 'prereg_claude_audit_manifest_sha256'.",
                error_code="STAGE1_DEFAULT_POLICY_HASH_FORBIDDEN",
            )
    elif pc_sha is not None:
        if not _is_valid_hex(pc_sha, 64):
            raise PreUnblindLockError(
                "preregistration_lock 'prereg_claude_audit_manifest_sha256' must be a 64-char hex string.",
                error_code="STAGE1_LOCK_INVALID",
            )
        if profile_id in KNOWN_PRODUCTION_PROFILES and pc_sha in FORBIDDEN_DEFAULT_POLICY_HASHES:
            raise PreUnblindLockError(
                "PLAN_A_PILOT_V1 forbids default tag hash for 'prereg_claude_audit_manifest_sha256'.",
                error_code="STAGE1_DEFAULT_POLICY_HASH_FORBIDDEN",
            )

    _validate_rater_registry(lock_payload["rater_registry"])
    _validate_profile_constraints(
        profile_id=profile_id,
        expected_task_ids=lock_payload["expected_task_ids"],
        expected_replication_ids=lock_payload["expected_replication_ids"],
        expected_objective_groups=lock_payload["expected_objective_groups"],
        expected_blinded_groups=lock_payload["expected_blinded_groups"],
    )

    if profile_id == "PLAN_A_PILOT_V1":
        if int(lock_payload["permutation_iterations"]) < DEFAULT_PERMUTATION_ITERATIONS:
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires permutation_iterations >= 10000.")
        if not math.isclose(float(lock_payload["confidence_level"]), DEFAULT_CONFIDENCE_LEVEL, rel_tol=0.0, abs_tol=1e-12):
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires confidence_level == 0.95.")
        if not math.isclose(float(lock_payload["budget_drift_threshold"]), DEFAULT_BUDGET_DRIFT_THRESHOLD, rel_tol=0.0, abs_tol=1e-12):
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires budget_drift_threshold == 0.05.")
        if not math.isclose(float(lock_payload["sesoi_primary_objective"]), DEFAULT_SESOI_PRIMARY_OBJECTIVE, rel_tol=0.0, abs_tol=1e-12):
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires sesoi_primary_objective == 0.08.")
        if not math.isclose(float(lock_payload["equivalence_margin_primary"]), DEFAULT_EQUIVALENCE_MARGIN_PRIMARY, rel_tol=0.0, abs_tol=1e-12):
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires equivalence_margin_primary == 0.05.")
        if not math.isclose(float(lock_payload["sesoi_secondary_rubric"]), DEFAULT_SESOI_SECONDARY_RUBRIC, rel_tol=0.0, abs_tol=1e-12):
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires sesoi_secondary_rubric == 5.0.")
        if not math.isclose(float(lock_payload["equivalence_margin_secondary"]), DEFAULT_EQUIVALENCE_MARGIN_SECONDARY, rel_tol=0.0, abs_tol=1e-12):
            raise PreUnblindLockError("PLAN_A_PILOT_V1 requires equivalence_margin_secondary == 3.0.")

    core = {k: v for k, v in lock_payload.items() if k != "preregistration_lock_sha256"}
    computed = hashlib.sha256(
        json.dumps(core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    if computed != lock_payload["preregistration_lock_sha256"]:
        raise PreUnblindLockError(
            "preregistration_lock_sha256 integrity verification failed.",
            error_code="STAGE1_LOCK_SHA256_MISMATCH",
        )


def _validate_profile_constraints(
    profile_id: str,
    expected_task_ids: Sequence[str],
    expected_replication_ids: Sequence[str],
    expected_objective_groups: Sequence[str],
    expected_blinded_groups: Sequence[str],
) -> None:
    if profile_id not in KNOWN_PROFILES:
        raise PreUnblindLockError(f"Unknown profile_id: {profile_id!r}.")
    if not expected_task_ids or not expected_replication_ids:
        raise PreUnblindLockError("expected_task_ids and expected_replication_ids must be non-empty.")
    if not expected_objective_groups or not expected_blinded_groups:
        raise PreUnblindLockError("expected_objective_groups and expected_blinded_groups must be non-empty.")
    if not set(expected_blinded_groups).issubset(set(expected_objective_groups)):
        raise PreUnblindLockError("expected_blinded_groups must be a subset of expected_objective_groups.")
    if profile_id == "PLAN_A_PILOT_V1":
        if len(set(expected_task_ids)) != PLAN_A_PILOT_V1["tasks"]:
            raise PreregisteredUnitSetMismatchError(
                f"PLAN_A_PILOT_V1 requires exactly {PLAN_A_PILOT_V1['tasks']} tasks, got {len(set(expected_task_ids))}."
            )
        if len(set(expected_replication_ids)) != PLAN_A_PILOT_V1["replications"]:
            raise PreregisteredUnitSetMismatchError(
                f"PLAN_A_PILOT_V1 requires exactly {PLAN_A_PILOT_V1['replications']} replications."
            )
        if set(expected_objective_groups) != set(PLAN_A_PILOT_V1["objective_groups"]):
            raise PreregisteredUnitSetMismatchError(
                f"PLAN_A_PILOT_V1 requires exact 7 objective groups {list(PLAN_A_PILOT_V1['objective_groups'])}, "
                f"got {sorted(expected_objective_groups)}."
            )
        if set(expected_blinded_groups) != set(PLAN_A_PILOT_V1["blinded_groups"]):
            raise PreregisteredUnitSetMismatchError(
                f"PLAN_A_PILOT_V1 requires exact 4 blinded groups {list(PLAN_A_PILOT_V1['blinded_groups'])}, "
                f"got {sorted(expected_blinded_groups)}."
            )


def create_pre_unblind_lock(
    target_commit_sha: str,
    expected_task_ids: Sequence[str],
    preregistration_lock_sha256: str,
    profile_id: str = "PLAN_A_PILOT_V1",
    expected_replication_ids: Sequence[str] = DEFAULT_EXPECTED_REPLICATIONS,
    expected_objective_groups: Sequence[str] = DEFAULT_OBJECTIVE_GROUPS,
    expected_blinded_groups: Sequence[str] = DEFAULT_BLINDED_GROUPS,
    exclusion_flags: Optional[Mapping[str, Any]] = None,
    excluded_task_ids: Sequence[str] = (),
    excluded_units: Sequence[str] = (),
    bootstrap_resamples: int = 10000,
    bootstrap_seed: int = 20261219,
    permutation_iterations: int = DEFAULT_PERMUTATION_ITERATIONS,
    permutation_seed: int = 20261224,
    confidence_level: float = 0.95,
    sesoi_primary_objective: float = 0.08,
    equivalence_margin_primary: float = 0.05,
    sesoi_secondary_rubric: float = 5.0,
    equivalence_margin_secondary: float = 3.0,
    execution_manifest_sha256: Optional[str] = None,
    budget_manifest_sha256: Optional[str] = None,
    objective_scores_manifest_sha256: Optional[str] = None,
    packet_manifest_sha256: Optional[str] = None,
    raw_scores_manifest_sha256: Optional[str] = None,
    guess_manifest_sha256: Optional[str] = None,
    blind_mapping_commitment: Optional[str] = None,
    exclusion_decisions_sha256: Optional[str] = None,
    claude_audit_manifest_sha256: Optional[str] = None,
) -> Dict[str, Any]:
    """Stage 2 lock (post-execution, pre-unblind): binds to preregistration_lock_sha256 and all pre-unblind evidence manifests."""
    if not isinstance(target_commit_sha, str) or len(target_commit_sha) != 40:
        raise PreUnblindLockError("target_commit_sha must be a 40-char hex string.")
    if not isinstance(preregistration_lock_sha256, str) or len(preregistration_lock_sha256) != 64:
        raise PreUnblindLockError("preregistration_lock_sha256 must be a 64-char hex string.")
    if bootstrap_resamples < 100:
        raise PreUnblindLockError("bootstrap_resamples must be >= 100.")
    if permutation_iterations < 1000:
        raise PreUnblindLockError("permutation_iterations must be >= 1000.")
    if not (0.0 < confidence_level < 1.0):
        raise PreUnblindLockError("confidence_level must be in (0, 1).")

    _validate_profile_constraints(
        profile_id=profile_id,
        expected_task_ids=expected_task_ids,
        expected_replication_ids=expected_replication_ids,
        expected_objective_groups=expected_objective_groups,
        expected_blinded_groups=expected_blinded_groups,
    )

    computed_excl_sha = compute_exclusion_decisions_sha256(
        excluded_task_ids=excluded_task_ids,
        excluded_units=excluded_units,
        exclusion_flags=exclusion_flags,
    )
    if exclusion_decisions_sha256 is not None and exclusion_decisions_sha256 != computed_excl_sha:
        raise PreUnblindLockError(
            "exclusion_decisions_sha256 does not match excluded_task_ids/excluded_units/exclusion_flags.",
            error_code="STAGE2_LOCK_INVALID",
        )

    evidence_hashes = {
        "execution_manifest_sha256": execution_manifest_sha256,
        "budget_manifest_sha256": budget_manifest_sha256,
        "objective_scores_manifest_sha256": objective_scores_manifest_sha256,
        "packet_manifest_sha256": packet_manifest_sha256,
        "raw_scores_manifest_sha256": raw_scores_manifest_sha256,
        "guess_manifest_sha256": guess_manifest_sha256,
        "blind_mapping_commitment": blind_mapping_commitment,
        "exclusion_decisions_sha256": computed_excl_sha,
        "claude_audit_manifest_sha256": claude_audit_manifest_sha256,
    }
    for ef_name, ef_val in evidence_hashes.items():
        if ef_val is not None and not _is_valid_hex(ef_val, 64):
            raise PreUnblindLockError(
                f"Stage 2 '{ef_name}' must be a 64-char hex string.",
                error_code="STAGE2_LOCK_INVALID",
            )

    core: Dict[str, Any] = {
        "schema_version": "6.0.0",
        "lock_stage": "pre_unblind_lock",
        "locked": True,
        "profile_id": profile_id,
        "preregistration_lock_sha256": preregistration_lock_sha256,
        "target_commit_sha": target_commit_sha,
        "expected_task_ids": sorted({str(t) for t in expected_task_ids}),
        "expected_replication_ids": sorted({str(r) for r in expected_replication_ids}),
        "expected_objective_groups": sorted({str(g) for g in expected_objective_groups}),
        "expected_blinded_groups": sorted({str(g) for g in expected_blinded_groups}),
        "bootstrap_resamples": int(bootstrap_resamples),
        "bootstrap_seed": int(bootstrap_seed),
        "permutation_iterations": int(permutation_iterations),
        "permutation_seed": int(permutation_seed),
        "confidence_level": float(confidence_level),
        "sesoi_primary_objective": float(sesoi_primary_objective),
        "equivalence_margin_primary": float(equivalence_margin_primary),
        "sesoi_secondary_rubric": float(sesoi_secondary_rubric),
        "equivalence_margin_secondary": float(equivalence_margin_secondary),
        "excluded_task_ids": sorted({str(t) for t in excluded_task_ids}),
        "excluded_units": sorted({str(u) for u in excluded_units}),
        "exclusion_flags": dict(sorted((exclusion_flags or {}).items())),
        "exclusion_decisions_sha256": computed_excl_sha,
    }
    for ef_name, ef_val in evidence_hashes.items():
        if ef_name != "exclusion_decisions_sha256" and ef_val is not None:
            core[ef_name] = ef_val

    encoded = json.dumps(core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    lock_payload = dict(core)
    lock_payload["lock_sha256"] = hashlib.sha256(encoded).hexdigest()
    return lock_payload


def verify_pre_unblind_lock(
    lock_payload: Optional[Mapping[str, Any]],
    expected_commit_sha: Optional[str] = None,
    preregistration_lock: Optional[Mapping[str, Any]] = None,
    require_preregistration_lock: bool = False,
    require_production_profile: bool = False,
    require_evidence_hashes: bool = False,
) -> None:
    if not isinstance(lock_payload, Mapping):
        raise PreUnblindLockError("Pre-unblind lock is required before unblinding.", error_code="STAGE2_LOCK_INVALID")
    if require_preregistration_lock and preregistration_lock is None:
        raise PreUnblindLockError("Stage 1 preregistration_lock entity is mandatory.", error_code="STAGE1_LOCK_MISSING")

    base_required = (
        "schema_version",
        "lock_stage",
        "locked",
        "preregistration_lock_sha256",
        "excluded_task_ids",
        "excluded_units",
        "exclusion_flags",
        "lock_sha256",
    )
    for field_name in base_required:
        if field_name not in lock_payload or lock_payload[field_name] is None:
            raise PreUnblindLockError(
                f"Pre-unblind lock missing required field '{field_name}'.",
                error_code="STAGE2_LOCK_INVALID",
            )
    if lock_payload["locked"] is not True or lock_payload["lock_stage"] != "pre_unblind_lock":
        raise PreUnblindLockError("Pre-unblind lock is not properly locked.", error_code="STAGE2_LOCK_UNLOCKED")

    if "exclusion_decisions_sha256" in lock_payload and lock_payload["exclusion_decisions_sha256"] is not None:
        expected_excl_sha = compute_exclusion_decisions_sha256(
            excluded_task_ids=lock_payload["excluded_task_ids"],
            excluded_units=lock_payload["excluded_units"],
            exclusion_flags=lock_payload["exclusion_flags"],
        )
        if lock_payload["exclusion_decisions_sha256"] != expected_excl_sha:
            raise PreUnblindLockError(
                "Stage 2 exclusion_decisions_sha256 does not match exclusion fields.",
                error_code="STAGE2_EVIDENCE_HASH_MISSING",
            )

    if require_evidence_hashes:
        for ef_name in STAGE2_EVIDENCE_HASH_FIELDS:
            ef_val = lock_payload.get(ef_name)
            if not _is_valid_hex(ef_val, 64):
                raise PreUnblindLockError(
                    f"Stage 2 pre_unblind_lock missing or invalid required evidence hash '{ef_name}'.",
                    error_code="STAGE2_EVIDENCE_HASH_MISSING",
                )

    if "profile_id" in lock_payload and lock_payload["profile_id"] is not None:
        if str(lock_payload["profile_id"]) not in KNOWN_PROFILES:
            raise PreUnblindLockError(f"Unknown profile_id in pre_unblind_lock: {lock_payload['profile_id']!r}.")
        if (
            "expected_task_ids" in lock_payload
            and "expected_replication_ids" in lock_payload
            and "expected_objective_groups" in lock_payload
            and "expected_blinded_groups" in lock_payload
        ):
            _validate_profile_constraints(
                profile_id=str(lock_payload["profile_id"]),
                expected_task_ids=lock_payload["expected_task_ids"],
                expected_replication_ids=lock_payload["expected_replication_ids"],
                expected_objective_groups=lock_payload["expected_objective_groups"],
                expected_blinded_groups=lock_payload["expected_blinded_groups"],
            )

    if expected_commit_sha is not None and "target_commit_sha" in lock_payload:
        if lock_payload["target_commit_sha"] != expected_commit_sha:
            raise PreUnblindLockError(
                f"Pre-unblind lock commit SHA mismatch: {lock_payload['target_commit_sha']} vs {expected_commit_sha}."
            )

    core = {k: v for k, v in lock_payload.items() if k != "lock_sha256"}
    computed = hashlib.sha256(
        json.dumps(core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    if computed != lock_payload["lock_sha256"]:
        raise PreUnblindLockError("Pre-unblind lock SHA-256 integrity verification failed.")

    # C1-A & C6-B02: Two-stage lock consistency verification (Stage 2 CANNOT override ANY Stage 1 constant)
    if preregistration_lock is not None:
        verify_preregistration_lock(
            preregistration_lock,
            require_production_profile=require_production_profile,
        )
        if lock_payload["preregistration_lock_sha256"] != preregistration_lock["preregistration_lock_sha256"]:
            raise PreUnblindLockError(
                "Two-stage lock mismatch: pre_unblind_lock.preregistration_lock_sha256 does not match preregistration_lock."
            )
        if expected_commit_sha is not None and preregistration_lock["target_commit_sha"] != expected_commit_sha:
            raise PreUnblindLockError(
                f"Stage 1 lock commit SHA mismatch: {preregistration_lock['target_commit_sha']} vs {expected_commit_sha}."
            )
        for field in STAGE1_INHERITED_FIELDS:
            if field in lock_payload and lock_payload[field] is not None:
                s2_val = lock_payload[field]
                s1_val = preregistration_lock[field]
                if isinstance(s1_val, float):
                    if not isinstance(s2_val, (int, float)) or isinstance(s2_val, bool) or not math.isclose(
                        float(s2_val), s1_val, rel_tol=0.0, abs_tol=1e-12
                    ):
                        raise PreUnblindLockError(
                            f"Stage 2 cannot override Stage 1 statistical constant '{field}': "
                            f"stage2={s2_val!r} != stage1={s1_val!r}."
                        )
                elif s2_val != s1_val:
                    raise PreUnblindLockError(
                        f"Stage 2 cannot override Stage 1 constant '{field}': "
                        f"stage2={s2_val!r} != stage1={s1_val!r}."
                    )


def verify_blind_key_seal(blind_key_map: Mapping[str, Any]) -> None:
    required = (
        "task_id",
        "replication_id",
        "seed_commitment_sha256",
        "packet_sha256",
        "candidate_to_group",
        "key_seal_sha256",
    )
    for field_name in required:
        if field_name not in blind_key_map or blind_key_map[field_name] is None:
            raise BlindKeyIntegrityError(f"Blind key map missing required field '{field_name}'.")

    canonical = json.dumps(
        {
            "task_id": blind_key_map["task_id"],
            "replication_id": blind_key_map["replication_id"],
            "seed_commitment_sha256": blind_key_map["seed_commitment_sha256"],
            "packet_sha256": blind_key_map["packet_sha256"],
            "candidate_to_group": blind_key_map["candidate_to_group"],
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    computed = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if computed != blind_key_map["key_seal_sha256"]:
        raise BlindKeyIntegrityError("Blind key seal SHA-256 verification failed.")


def _evaluate_guess_accuracy(
    correct: int,
    total: int,
    num_groups: int = 4,
    accuracy_warning_threshold: float = BLINDING_ACCURACY_WARNING_THRESHOLD,
) -> Dict[str, Any]:
    chance = 1.0 / float(num_groups)
    acc = correct / float(total)
    ci_low, ci_high = wilson_score_interval(correct, total)
    leak_warning = (ci_low > chance) or (acc > accuracy_warning_threshold)
    return {
        "correct": correct,
        "total": total,
        "accuracy": round(acc, 4),
        "chance_level": round(chance, 4),
        "accuracy_warning_threshold": accuracy_warning_threshold,
        "wilson_ci_95": {
            "lower": round(ci_low, 4),
            "upper": round(ci_high, 4),
        },
        "status": "BLINDING_LEAK_WARNING" if leak_warning else "PASS",
    }


def _validate_resource_entry(res: Mapping[str, Any], context: str) -> Dict[str, Any]:
    """C5-FIX-03: Strict finite checks, NO fallback from total_billed_tokens to output_tokens."""
    if not isinstance(res, Mapping):
        raise MissingScoreError(f"Missing resource mapping in {context}.")
    if "total_billed_tokens" not in res or res["total_billed_tokens"] is None:
        raise MissingScoreError(
            f"Missing total_billed_tokens in {context} (fallback to output_tokens is forbidden)."
        )
    if "output_tokens" not in res or res["output_tokens"] is None:
        raise MissingScoreError(f"Missing output_tokens in {context}.")

    total_tok = res["total_billed_tokens"]
    out_tok = res["output_tokens"]
    if isinstance(total_tok, bool) or not isinstance(total_tok, int) or total_tok <= 0:
        raise MissingScoreError(f"Invalid total_billed_tokens in {context}: {total_tok!r}")
    if isinstance(out_tok, bool) or not isinstance(out_tok, int) or out_tok <= 0:
        raise MissingScoreError(f"Invalid output_tokens in {context}: {out_tok!r}")
    if total_tok < out_tok:
        raise ScoringAggregationError(
            f"Contradictory tokens in {context}: total_billed_tokens ({total_tok}) < output_tokens ({out_tok})."
        )

    cost = _require_finite_range(res.get("estimated_cost_usd"), f"{context}.estimated_cost_usd", min_val=0.0)
    elapsed = _require_finite_range(res.get("elapsed_sec"), f"{context}.elapsed_sec", min_val=0.0, strict_min=True)

    return {
        "output_tokens": int(out_tok),
        "total_billed_tokens": int(total_tok),
        "estimated_cost_usd": cost,
        "elapsed_sec": elapsed,
    }


def unblind_results(
    blind_aggregate: Mapping[str, Any],
    blind_key_map: Mapping[str, Any],
    pre_unblind_lock: Optional[Mapping[str, Any]],
    group_resources: Mapping[str, Mapping[str, Any]],
    unmatched_baseline_objectives: Optional[Mapping[str, float]] = None,
    preregistration_lock: Optional[Mapping[str, Any]] = None,
    required_rater_roles: Sequence[str] = ("human", "neon", "chatgpt"),
) -> Dict[str, Any]:
    """Final-stage unblinding for blinded 4 groups (G2..G5) plus attachment of G0/G1 objective baselines."""
    verify_pre_unblind_lock(
        pre_unblind_lock,
        expected_commit_sha=blind_aggregate.get("target_commit_sha"),
        preregistration_lock=preregistration_lock,
    )
    verify_blind_key_seal(blind_key_map)

    present_roles = set(blind_aggregate.get("present_rater_roles") or [])
    if present_roles != set(required_rater_roles) or not blind_aggregate.get("has_human_rater"):
        raise MissingRequiredRaterError(
            f"Unblinding rejected: required rater roles {list(required_rater_roles)} not satisfied."
        )

    agg_pkt_sha = blind_aggregate.get("packet_sha256")
    key_pkt_sha = blind_key_map.get("packet_sha256")
    if not agg_pkt_sha or agg_pkt_sha != key_pkt_sha:
        raise PacketHashMismatchError(
            f"Packet SHA-256 mismatch during unblinding: aggregate={agg_pkt_sha} vs key={key_pkt_sha}."
        )

    if (
        blind_aggregate.get("task_id") != blind_key_map.get("task_id")
        or blind_aggregate.get("replication_id") != blind_key_map.get("replication_id")
    ):
        raise BlindKeyIntegrityError("Unit (task_id, replication_id) mismatch during unblinding.")

    mapping: Mapping[str, str] = blind_key_map["candidate_to_group"]
    blind_candidates: Mapping[str, Any] = blind_aggregate["candidates"]
    if set(mapping.keys()) != set(blind_candidates.keys()):
        raise BlindKeyIntegrityError("Candidate keys in blind map do not match blind aggregate.")

    locked_blinded = set(
        (preregistration_lock or pre_unblind_lock)["expected_blinded_groups"]
    )
    if len(mapping) != len(locked_blinded) or set(mapping.values()) != locked_blinded:
        raise PreregisteredUnitSetMismatchError(
            f"Blinded key map groups {sorted(mapping.values())} must be a bijection onto locked expected_blinded_groups {sorted(locked_blinded)}."
        )

    guesses_by_rater = blind_aggregate.get("group_guesses_by_rater")
    if not isinstance(guesses_by_rater, Mapping) or len(guesses_by_rater) != len(required_rater_roles):
        raise MissingGroupGuessError("Unblinding rejected: complete 3-rater group_guesses_by_rater is required.")

    by_group: Dict[str, Dict[str, Any]] = {}
    for cand_id, group_id in sorted(mapping.items()):
        entry = dict(blind_candidates[cand_id])
        entry["source_candidate_id"] = cand_id
        entry["blinded_subjective_evaluated"] = True
        if group_id not in group_resources:
            raise MissingScoreError(f"Missing resource metrics for group '{group_id}' (imputation forbidden).")
        res = _validate_resource_entry(group_resources[group_id], context=f"{blind_aggregate['task_id']}.{group_id}")
        entry.update(res)
        if entry["primary_objective_score"] is not None:
            _require_finite_range(entry["primary_objective_score"], f"{group_id}.primary_objective_score", 0.0, 1.0)
        by_group[group_id] = entry

    if unmatched_baseline_objectives is not None:
        for base_gid, raw_obj in sorted(unmatched_baseline_objectives.items()):
            if base_gid in by_group:
                raise DuplicateUnitError(f"Baseline group '{base_gid}' duplicates a blinded group.")
            fobj = _require_finite_range(raw_obj, f"baseline.{base_gid}.objective", min_val=0.0, max_val=1.0)
            if base_gid not in group_resources:
                raise MissingScoreError(f"Missing resource metrics for baseline '{base_gid}' (imputation forbidden).")
            res = _validate_resource_entry(group_resources[base_gid], context=f"{blind_aggregate['task_id']}.{base_gid}")
            base_entry: Dict[str, Any] = {
                "primary_objective_score": fobj,
                "secondary_consensus_total": None,
                "secondary_by_rater": None,
                "axis_consensus": None,
                "source_candidate_id": None,
                "blinded_subjective_evaluated": False,
                **res,
            }
            by_group[base_gid] = base_entry

    guess_audit_by_rater: Dict[str, Any] = {}
    total_correct = 0
    total_guesses = 0
    for rater_id, guesses in sorted(guesses_by_rater.items()):
        correct = 0
        total = 0
        for cand_id, true_group in mapping.items():
            if cand_id not in guesses:
                raise MissingGroupGuessError(f"Missing group_guess for {cand_id} from rater '{rater_id}'.")
            total += 1
            if guesses[cand_id] == true_group:
                correct += 1
        total_correct += correct
        total_guesses += total
        guess_audit_by_rater[rater_id] = _evaluate_guess_accuracy(
            correct, total, num_groups=len(mapping)
        )

    overall_guess_audit = _evaluate_guess_accuracy(
        total_correct, total_guesses, num_groups=len(mapping)
    )

    return {
        "blinded": False,
        "task_id": blind_aggregate["task_id"],
        "replication_id": blind_aggregate["replication_id"],
        "target_commit_sha": blind_aggregate["target_commit_sha"],
        "packet_sha256": key_pkt_sha,
        "pre_unblind_lock_sha256": pre_unblind_lock["lock_sha256"],
        "inter_rater_agreement": blind_aggregate["inter_rater_agreement"],
        "per_rater_diagnostics": blind_aggregate["per_rater_diagnostics"],
        "blinding_integrity_guess_audit": {
            "overall": overall_guess_audit,
            "by_rater": guess_audit_by_rater,
            "raw_packet_guesses": {str(k): dict(v) for k, v in sorted(guesses_by_rater.items())},
            "true_candidate_to_group": dict(sorted(mapping.items())),
        },
        "groups": dict(sorted(by_group.items())),
    }


def run_within_packet_permutation_test(
    units: Sequence[Mapping[str, Any]],
    n_permutations: int = DEFAULT_PERMUTATION_ITERATIONS,
    seed: int = 20261224,
) -> Dict[str, Any]:
    """C5-FIX-02: Exact within-packet permutation test (shared permutation across all 3 raters per packet).

    Reports observed accuracy, per-rater accuracy, G3-specific precision/recall/accuracy,
    and one-sided permutation p-values over >= 10,000 iterations.
    """
    if n_permutations < 1000:
        raise ScoringAggregationError("n_permutations must be >= 1000.")
    if not units:
        raise MissingGroupGuessError("No units available for within-packet permutation test.")

    first_audit = units[0].get("blinding_integrity_guess_audit") or {}
    rater_ids = sorted((first_audit.get("raw_packet_guesses") or {}).keys())
    if not rater_ids:
        raise MissingGroupGuessError("Missing raw_packet_guesses for permutation test.")

    all_perms = list(itertools.permutations(range(4)))  # 24 exact permutations of 4 blinded candidates
    n_perms_per_pkt = len(all_perms)

    # Precompute per-packet, per-permutation (24) exact match counts for blazingly fast 10,000+ iterations
    pkt_overall_table: List[List[int]] = []
    pkt_rater_tables: Dict[str, List[List[int]]] = {rid: [] for rid in rater_ids}
    pkt_g3_tp_table: List[List[int]] = []
    pkt_g3_correct_table: List[List[int]] = []

    obs_overall = 0
    obs_by_rater: Dict[str, int] = {rid: 0 for rid in rater_ids}
    obs_g3_tp = 0
    obs_g3_pred_pos = 0
    obs_g3_true_pos = 0
    obs_g3_correct = 0
    total_eval_records = 0

    for unit in units:
        ga = unit.get("blinding_integrity_guess_audit")
        if not isinstance(ga, Mapping):
            raise MissingGroupGuessError(f"Unit ({unit.get('task_id')}, {unit.get('replication_id')}) missing blinding_integrity_guess_audit.")
        raw_guesses = ga.get("raw_packet_guesses")
        true_map = ga.get("true_candidate_to_group")
        if not isinstance(raw_guesses, Mapping) or not isinstance(true_map, Mapping):
            raise MissingGroupGuessError(f"Unit ({unit.get('task_id')}, {unit.get('replication_id')}) missing raw_packet_guesses/true_candidate_to_group.")
        if sorted(raw_guesses.keys()) != rater_ids:
            raise MissingGroupGuessError("Inconsistent rater set across packets in permutation test.")
        cands = sorted(true_map.keys())
        if len(cands) != 4:
            raise MissingGroupGuessError(f"Expected 4 blinded candidates per packet, got {len(cands)}.")
        true_labels = [true_map[c] for c in cands]

        # Observed counts
        for rid in rater_ids:
            g_dict = raw_guesses[rid]
            for idx_c, c in enumerate(cands):
                guess_lbl = g_dict[c]
                true_lbl = true_labels[idx_c]
                total_eval_records += 1
                if guess_lbl == true_lbl:
                    obs_overall += 1
                    obs_by_rater[rid] += 1
                is_true_g3 = true_lbl == "G3"
                is_pred_g3 = guess_lbl == "G3"
                if is_true_g3:
                    obs_g3_true_pos += 1
                if is_pred_g3:
                    obs_g3_pred_pos += 1
                if is_true_g3 and is_pred_g3:
                    obs_g3_tp += 1
                if is_true_g3 == is_pred_g3:
                    obs_g3_correct += 1

        # Precompute 24 permutation outcomes for this packet (same permutation applied to all 3 raters)
        ov_row = [0] * n_perms_per_pkt
        r_rows = {rid: [0] * n_perms_per_pkt for rid in rater_ids}
        g3_tp_row = [0] * n_perms_per_pkt
        g3_corr_row = [0] * n_perms_per_pkt

        for p_idx, perm in enumerate(all_perms):
            perm_true = [true_labels[perm[k]] for k in range(4)]
            for rid in rater_ids:
                g_dict = raw_guesses[rid]
                r_hits = 0
                for k, c in enumerate(cands):
                    g_lbl = g_dict[c]
                    t_lbl = perm_true[k]
                    if g_lbl == t_lbl:
                        r_hits += 1
                    is_t_g3 = t_lbl == "G3"
                    is_p_g3 = g_lbl == "G3"
                    if is_t_g3 and is_p_g3:
                        g3_tp_row[p_idx] += 1
                    if is_t_g3 == is_p_g3:
                        g3_corr_row[p_idx] += 1
                r_rows[rid][p_idx] = r_hits
                ov_row[p_idx] += r_hits

        pkt_overall_table.append(ov_row)
        for rid in rater_ids:
            pkt_rater_tables[rid].append(r_rows[rid])
        pkt_g3_tp_table.append(g3_tp_row)
        pkt_g3_correct_table.append(g3_corr_row)

    # Monte Carlo within-packet permutation sampling
    rng = random.Random(seed)
    n_packets = len(units)
    ge_overall = 0
    ge_by_rater: Dict[str, int] = {rid: 0 for rid in rater_ids}
    ge_g3_tp = 0
    ge_g3_correct = 0

    for _ in range(n_permutations):
        s_ov = 0
        s_r = {rid: 0 for rid in rater_ids}
        s_g3_tp = 0
        s_g3_corr = 0
        for pkt_i in range(n_packets):
            p_idx = rng.randrange(n_perms_per_pkt)
            s_ov += pkt_overall_table[pkt_i][p_idx]
            s_g3_tp += pkt_g3_tp_table[pkt_i][p_idx]
            s_g3_corr += pkt_g3_correct_table[pkt_i][p_idx]
            for rid in rater_ids:
                s_r[rid] += pkt_rater_tables[rid][pkt_i][p_idx]
        if s_ov >= obs_overall:
            ge_overall += 1
        if s_g3_tp >= obs_g3_tp:
            ge_g3_tp += 1
        if s_g3_corr >= obs_g3_correct:
            ge_g3_correct += 1
        for rid in rater_ids:
            if s_r[rid] >= obs_by_rater[rid]:
                ge_by_rater[rid] += 1

    per_rater_n = total_eval_records // len(rater_ids)
    p_overall = (1 + ge_overall) / float(n_permutations + 1)
    g3_precision = (obs_g3_tp / float(obs_g3_pred_pos)) if obs_g3_pred_pos > 0 else None
    g3_recall = (obs_g3_tp / float(obs_g3_true_pos)) if obs_g3_true_pos > 0 else None
    g3_accuracy = obs_g3_correct / float(total_eval_records)

    return {
        "n_permutations": n_permutations,
        "seed": seed,
        "packet_count": n_packets,
        "total_eval_records": total_eval_records,
        "overall": {
            "observed_correct": obs_overall,
            "observed_accuracy": round(obs_overall / float(total_eval_records), 6),
            "one_sided_p_value": round(p_overall, 6),
        },
        "by_rater": {
            rid: {
                "observed_correct": obs_by_rater[rid],
                "observed_accuracy": round(obs_by_rater[rid] / float(per_rater_n), 6),
                "one_sided_p_value": round((1 + ge_by_rater[rid]) / float(n_permutations + 1), 6),
            }
            for rid in rater_ids
        },
        "g3_specific": {
            "true_positives": obs_g3_tp,
            "predicted_positives": obs_g3_pred_pos,
            "actual_positives": obs_g3_true_pos,
            "precision": round(g3_precision, 6) if g3_precision is not None else None,
            "recall": round(g3_recall, 6) if g3_recall is not None else None,
            "accuracy": round(g3_accuracy, 6),
            "one_sided_p_value_recall": round((1 + ge_g3_tp) / float(n_permutations + 1), 6),
            "one_sided_p_value_accuracy": round((1 + ge_g3_correct) / float(n_permutations + 1), 6),
        },
    }


def compute_pareto_frontier(
    unrounded_profiles: Mapping[str, Mapping[str, float]],
    objective_key: str,
    resource_key: str,
) -> Dict[str, Any]:
    """C5-FIX-03: Identify non-dominated 2D Pareto Frontier using UNROUNDED floating-point values."""
    groups = sorted(unrounded_profiles.keys())
    frontier: List[str] = []
    dominated_by: Dict[str, List[str]] = {}

    for g_a in groups:
        obj_a = float(unrounded_profiles[g_a][objective_key])
        res_a = float(unrounded_profiles[g_a][resource_key])
        dominators: List[str] = []
        for g_b in groups:
            if g_a == g_b:
                continue
            obj_b = float(unrounded_profiles[g_b][objective_key])
            res_b = float(unrounded_profiles[g_b][resource_key])
            if obj_b >= obj_a and res_b <= res_a and (obj_b > obj_a or res_b < res_a):
                dominators.append(g_b)
        if not dominators:
            frontier.append(g_a)
        else:
            dominated_by[g_a] = dominators

    return {
        "frontier_type": "2d_pairwise_pareto_frontier",
        "dominance_computed_unrounded": True,
        "objective_metric": objective_key,
        "resource_metric": resource_key,
        "pareto_frontier_groups": frontier,
        "dominated_groups": dominated_by,
    }


def _task_cluster_bootstrap_stats(
    task_diffs: Sequence[float],
    resamples: int,
    seed: int,
    confidence_level: float = 0.95,
    equivalence_margin: Optional[float] = None,
) -> Dict[str, Any]:
    n_tasks = len(task_diffs)
    if n_tasks == 0:
        raise MissingScoreError("No task-level differences available for bootstrap CI.")

    mean_diff = sum(task_diffs) / float(n_tasks)
    wins = sum(1 for d in task_diffs if d > 0.0)
    losses = sum(1 for d in task_diffs if d < 0.0)
    ties = sum(1 for d in task_diffs if d == 0.0)

    rng = random.Random(seed)
    boot_means: List[float] = []
    for _ in range(resamples):
        sample_sum = 0.0
        for _ in range(n_tasks):
            sample_sum += task_diffs[rng.randrange(n_tasks)]
        boot_means.append(sample_sum / float(n_tasks))
    boot_means.sort()

    alpha = 1.0 - confidence_level
    low_idx = max(0, min(resamples - 1, int(math.floor((alpha / 2.0) * resamples))))
    high_idx = max(0, min(resamples - 1, int(math.ceil((1.0 - alpha / 2.0) * resamples)) - 1))
    ci_low = boot_means[low_idx]
    ci_high = boot_means[high_idx]

    out: Dict[str, Any] = {
        "task_count": n_tasks,
        "mean_diff": round(mean_diff, 6),
        "win_loss_tie": {
            "wins": wins,
            "losses": losses,
            "ties": ties,
            "win_rate": round(wins / float(n_tasks), 4),
            "loss_rate": round(losses / float(n_tasks), 4),
            "tie_rate": round(ties / float(n_tasks), 4),
        },
        "cluster_bootstrap_ci": {
            "confidence_level": confidence_level,
            "resamples": resamples,
            "seed": seed,
            "lower": round(ci_low, 6),
            "upper": round(ci_high, 6),
        },
    }
    if equivalence_margin is not None:
        out["equivalence_margin"] = equivalence_margin
        out["within_equivalence_margin"] = bool(
            ci_low >= -equivalence_margin and ci_high <= equivalence_margin
        )
    return out


def build_unique_index(
    records: Sequence[Mapping[str, Any]],
    source_name: str,
    duplicate_error_code: Optional[str] = None,
) -> Dict[Tuple[str, str, str], Mapping[str, Any]]:
    """C7-B02: Index (task_id, replication_id, group_id) records BEFORE any set conversion, rejecting duplicates immediately."""
    if not isinstance(records, Sequence) or isinstance(records, (str, bytes)):
        raise ScoringAggregationError(
            f"[{source_name}] records must be a sequence.",
            error_code="INVALID_RECORD_STRUCTURE",
        )
    index: Dict[Tuple[str, str, str], Mapping[str, Any]] = {}
    dup_code = duplicate_error_code or f"DUPLICATE_{source_name.upper()}_RECORD"

    for r_idx, rec in enumerate(records):
        if not isinstance(rec, Mapping):
            raise ScoringAggregationError(
                f"[{source_name}] record[{r_idx}] must be a mapping.",
                error_code="INVALID_RECORD_STRUCTURE",
            )
        tid = str(rec.get("task_id", ""))
        rid = str(rec.get("replication_id", ""))
        if not tid or not rid:
            raise MissingScoreError(
                f"[{source_name}] record[{r_idx}] missing task_id or replication_id.",
                error_code="MISSING_UNIT_KEY",
            )
        if "accounting" in rec and isinstance(rec["accounting"], Mapping):
            for gid, gdata in rec["accounting"].items():
                key = (tid, rid, str(gid))
                if key in index:
                    raise DuplicateUnitError(
                        f"[{source_name}] Duplicate key detected before set conversion: {key}.",
                        error_code=dup_code,
                    )
                index[key] = gdata
        elif "groups" in rec and isinstance(rec["groups"], Mapping):
            for gid, gdata in rec["groups"].items():
                key = (tid, rid, str(gid))
                if key in index:
                    raise DuplicateUnitError(
                        f"[{source_name}] Duplicate key detected before set conversion: {key}.",
                        error_code=dup_code,
                    )
                index[key] = gdata
        else:
            gid = str(rec.get("group_id", ""))
            if not gid:
                raise MissingScoreError(
                    f"[{source_name}] record[{r_idx}] missing group_id.",
                    error_code="MISSING_UNIT_KEY",
                )
            key = (tid, rid, gid)
            if key in index:
                raise DuplicateUnitError(
                    f"[{source_name}] Duplicate key detected before set conversion: {key}.",
                    error_code=dup_code,
                )
            index[key] = rec
    return index


def cross_verify_budget_and_scoring(
    budget_audit_report: Mapping[str, Any],
    unblinded_units: Sequence[Mapping[str, Any]],
    preregistration_lock: Mapping[str, Any],
    execution_records: Optional[Sequence[Mapping[str, Any]]] = None,
    objective_score_records: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """C6-B01 & C7-B02: Enforce 100% 420-key and exact three-way field match across Stage 1 lock, execution, budget, and scoring."""
    verify_preregistration_lock(preregistration_lock)
    exp_tasks = list(preregistration_lock["expected_task_ids"])
    exp_reps = list(preregistration_lock["expected_replication_ids"])
    exp_groups = list(preregistration_lock["expected_objective_groups"])
    expected_keys = {
        (str(t), str(r), str(g))
        for t in exp_tasks
        for r in exp_reps
        for g in exp_groups
    }

    budget_units = budget_audit_report.get("units")
    if not isinstance(budget_units, Sequence):
        raise ScoringAggregationError("budget_audit_report missing 'units' sequence.")

    budget_map = build_unique_index(
        budget_units, source_name="budget", duplicate_error_code="DUPLICATE_BUDGET_RECORD"
    )
    scoring_map = build_unique_index(
        unblinded_units, source_name="scoring", duplicate_error_code="DUPLICATE_SCORING_RECORD"
    )

    if set(budget_map.keys()) != expected_keys:
        raise PreregisteredUnitSetMismatchError(
            f"Budget log 420-key set mismatch against Stage 1 lock: "
            f"missing={len(expected_keys - set(budget_map.keys()))}, "
            f"unexpected={len(set(budget_map.keys()) - expected_keys)}.",
            error_code="BUDGET_KEY_SET_MISMATCH",
        )
    if set(scoring_map.keys()) != expected_keys:
        raise PreregisteredUnitSetMismatchError(
            f"Scoring log 420-key set mismatch against Stage 1 lock: "
            f"missing={len(expected_keys - set(scoring_map.keys()))}, "
            f"unexpected={len(set(scoring_map.keys()) - expected_keys)}.",
            error_code="SCORING_KEY_SET_MISMATCH",
        )

    exec_map: Optional[Dict[Tuple[str, str, str], Mapping[str, Any]]] = None
    if execution_records is not None:
        exec_map = build_unique_index(
            execution_records,
            source_name="execution",
            duplicate_error_code="DUPLICATE_EXECUTION_RECORD",
        )
        if set(exec_map.keys()) != expected_keys:
            raise PreregisteredUnitSetMismatchError(
                f"Execution log 420-key set mismatch against Stage 1 lock: "
                f"missing={len(expected_keys - set(exec_map.keys()))}, "
                f"unexpected={len(set(exec_map.keys()) - expected_keys)}.",
                error_code="EXECUTION_KEY_SET_MISMATCH",
            )

    obj_map: Optional[Dict[Tuple[str, str, str], Mapping[str, Any]]] = None
    if objective_score_records is not None:
        obj_map = build_unique_index(
            objective_score_records,
            source_name="objective",
            duplicate_error_code="DUPLICATE_OBJECTIVE_RECORD",
        )
        if set(obj_map.keys()) != expected_keys:
            raise PreregisteredUnitSetMismatchError(
                f"Objective score log 420-key set mismatch against Stage 1 lock: "
                f"missing={len(expected_keys - set(obj_map.keys()))}, "
                f"unexpected={len(set(obj_map.keys()) - expected_keys)}.",
                error_code="OBJECTIVE_KEY_SET_MISMATCH",
            )

    for key in sorted(expected_keys):
        b_rec = budget_map[key]
        s_rec = scoring_map[key]
        ctx = f"{key[0]}.{key[1]}.{key[2]}"
        if b_rec.get("total_billed_tokens") is None:
            raise MissingScoreError(
                f"Budget record {ctx} has total_billed_tokens=None; formal OPT/token Pareto rejected.",
                error_code="TOTAL_BILLED_TOKENS_MISSING",
            )
        for int_field in ("output_tokens", "total_billed_tokens"):
            if b_rec.get(int_field) != s_rec.get(int_field):
                raise ScoreIntegrityError(
                    f"Resource mismatch between budget and scoring at {ctx} for '{int_field}': "
                    f"budget={b_rec.get(int_field)!r} vs scoring={s_rec.get(int_field)!r}.",
                    error_code="RESOURCE_VALUE_MISMATCH",
                )
        for flt_field in ("estimated_cost_usd", "elapsed_sec"):
            b_val = _require_finite_range(b_rec.get(flt_field), f"budget.{ctx}.{flt_field}", min_val=0.0)
            s_val = _require_finite_range(s_rec.get(flt_field), f"scoring.{ctx}.{flt_field}", min_val=0.0)
            if not math.isclose(b_val, s_val, rel_tol=0.0, abs_tol=1e-12):
                raise ScoreIntegrityError(
                    f"Resource mismatch between budget and scoring at {ctx} for '{flt_field}': "
                    f"budget={b_val!r} vs scoring={s_val!r}.",
                    error_code="RESOURCE_VALUE_MISMATCH",
                )

        # C7-B02: Full execution <-> budget <-> scoring exact match
        if exec_map is not None:
            e_rec = exec_map[key]
            # Three-way exact integer token fields
            for int_field in ("output_tokens", "total_billed_tokens"):
                e_val = e_rec.get(int_field)
                if e_val != b_rec.get(int_field) or e_val != s_rec.get(int_field):
                    raise ScoreIntegrityError(
                        f"Three-way mismatch at {ctx} for '{int_field}': "
                        f"exec={e_val!r}, budget={b_rec.get(int_field)!r}, scoring={s_rec.get(int_field)!r}.",
                        error_code="EXECUTION_TOKEN_MISMATCH",
                    )
            # Execution <-> Budget exact fixed condition & accounting fields
            for eb_field in (
                "model_id",
                "model_revision",
                "logical_turns",
                "api_calls",
                "billing_token_accounting_mode",
                "input_tokens",
                "reasoning_tokens",
                "reasoning_config",
                "tool_config",
            ):
                if eb_field == "model_revision":
                    e_mr = e_rec.get("model_revision")
                    b_mr = b_rec.get("model_revision")
                    if not isinstance(e_mr, str) or not e_mr.strip() or e_mr != b_mr:
                        raise ScoreIntegrityError(
                            f"Execution vs budget mismatch at {ctx} for 'model_revision': "
                            f"exec={e_mr!r} vs budget={b_mr!r}.",
                            error_code="EXECUTION_METADATA_MISMATCH",
                        )
                elif e_rec.get(eb_field) != b_rec.get(eb_field):
                    raise ScoreIntegrityError(
                        f"Execution vs budget mismatch at {ctx} for '{eb_field}': "
                        f"exec={e_rec.get(eb_field)!r} vs budget={b_rec.get(eb_field)!r}.",
                        error_code="EXECUTION_METADATA_MISMATCH",
                    )
            e_temp = _require_finite_range(e_rec.get("temperature"), f"exec.{ctx}.temperature")
            b_temp = _require_finite_range(b_rec.get("temperature"), f"budget.{ctx}.temperature")
            if not math.isclose(e_temp, b_temp, rel_tol=0.0, abs_tol=1e-12):
                raise ScoreIntegrityError(
                    f"Execution vs budget temperature mismatch at {ctx}: exec={e_temp!r} vs budget={b_temp!r}.",
                    error_code="EXECUTION_METADATA_MISMATCH",
                )

            # Unrounded numeric match for estimated_cost_usd and elapsed_sec
            e_cost = _require_finite_range(e_rec.get("estimated_cost_usd"), f"exec.{ctx}.estimated_cost_usd", min_val=0.0)
            b_cost = _require_finite_range(b_rec.get("estimated_cost_usd"), f"budget.{ctx}.estimated_cost_usd", min_val=0.0)
            if not math.isclose(e_cost, b_cost, rel_tol=0.0, abs_tol=1e-12):
                raise ScoreIntegrityError(
                    f"Execution vs budget estimated_cost_usd mismatch at {ctx}: exec={e_cost!r} vs budget={b_cost!r}.",
                    error_code="EXECUTION_COST_MISMATCH",
                )
            e_elap = _require_finite_range(e_rec.get("elapsed_sec"), f"exec.{ctx}.elapsed_sec", min_val=0.0, strict_min=True)
            b_elap = _require_finite_range(b_rec.get("elapsed_sec"), f"budget.{ctx}.elapsed_sec", min_val=0.0, strict_min=True)
            if not math.isclose(e_elap, b_elap, rel_tol=0.0, abs_tol=1e-12):
                raise ScoreIntegrityError(
                    f"Execution vs budget elapsed_sec mismatch at {ctx}: exec={e_elap!r} vs budget={b_elap!r}.",
                    error_code="EXECUTION_ELAPSED_MISMATCH",
                )

            # Response <-> Objective score source hash binding
            resp_sha = e_rec.get("response_sha256")
            if not _is_valid_hex(resp_sha, 64):
                raise ScoreIntegrityError(
                    f"Execution record {ctx} missing valid 64-char response_sha256.",
                    error_code="RESPONSE_OBJECTIVE_HASH_MISMATCH",
                )
            if obj_map is not None:
                o_rec = obj_map[key]
                obj_src_sha = o_rec.get("objective_score_source_sha256")
                if not _is_valid_hex(obj_src_sha, 64) or obj_src_sha != resp_sha:
                    raise ScoreIntegrityError(
                        f"Response vs objective_score_source_sha256 mismatch at {ctx}: "
                        f"response={resp_sha!r} vs objective_source={obj_src_sha!r}.",
                        error_code="RESPONSE_OBJECTIVE_HASH_MISMATCH",
                    )

    return {
        "passed": True,
        "verified_keys": len(expected_keys),
        "execution_log_checked": execution_records is not None,
        "objective_source_hash_checked": execution_records is not None and objective_score_records is not None,
    }


def _verify_blind_packet_integrity(packet: Mapping[str, Any], context: str) -> str:
    """Verify packet_sha256 is present and matches canonical recomputation."""
    pkt_sha = packet.get("packet_sha256")
    if not _is_valid_hex(pkt_sha, 64):
        raise PacketHashMismatchError(
            f"Blind packet {context} missing or invalid 64-char packet_sha256.",
            error_code="PACKET_SHA256_MISSING",
        )
    core = {k: v for k, v in packet.items() if k != "packet_sha256"}
    recomputed = hashlib.sha256(
        json.dumps(core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    if recomputed != pkt_sha:
        raise PacketHashMismatchError(
            f"Blind packet {context} packet_sha256 mismatch (tampered packet).",
            error_code="PACKET_MANIFEST_TAMPERED",
        )
    return str(pkt_sha)


def _compare_submitted_against_rebuilt_units(
    rebuilt_units: Sequence[Mapping[str, Any]],
    submitted_units: Sequence[Mapping[str, Any]],
    locked_obj_groups: Sequence[str],
    locked_blind_groups: Sequence[str],
) -> None:
    """C7-B01: Enforce 100% field-by-field exact match between submitted units.json and locked-evidence rebuild."""
    rebuilt_by_key: Dict[Tuple[str, str], Mapping[str, Any]] = {
        (str(u["task_id"]), str(u["replication_id"])): u for u in rebuilt_units
    }
    submitted_by_key: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    for idx, su in enumerate(submitted_units):
        if not isinstance(su, Mapping):
            raise ScoreIntegrityError(f"submitted_units[{idx}] must be a mapping.", error_code="SUBMITTED_UNITS_MISMATCH")
        key = (str(su.get("task_id", "")), str(su.get("replication_id", "")))
        if key in submitted_by_key:
            raise DuplicateUnitError(
                f"Duplicate unit in submitted_units: {key}.",
                error_code="DUPLICATE_SCORING_RECORD",
            )
        submitted_by_key[key] = su

    if set(submitted_by_key.keys()) != set(rebuilt_by_key.keys()):
        raise PreregisteredUnitSetMismatchError(
            "submitted_units (task_id, replication_id) key set does not match rebuilt locked evidence.",
            error_code="SCORING_KEY_SET_MISMATCH",
        )

    blind_set = set(locked_blind_groups)
    for key in sorted(rebuilt_by_key.keys()):
        ru = rebuilt_by_key[key]
        su = submitted_by_key[key]
        ctx = f"{key[0]}.{key[1]}"

        # Verify packet_sha256 present and identical
        s_pkt = su.get("packet_sha256")
        if not _is_valid_hex(s_pkt, 64):
            raise PacketHashMismatchError(
                f"Submitted unit {ctx} missing or invalid packet_sha256.",
                error_code="PACKET_SHA256_MISSING",
            )
        if s_pkt != ru["packet_sha256"]:
            raise PacketHashMismatchError(
                f"Submitted unit {ctx} packet_sha256 does not match locked packet.",
                error_code="PACKET_MANIFEST_TAMPERED",
            )

        # Verify per_rater_diagnostics present and identical
        s_diag = su.get("per_rater_diagnostics")
        if not isinstance(s_diag, Mapping) or len(s_diag) == 0:
            raise ScoreIntegrityError(
                f"Submitted unit {ctx} missing per_rater_diagnostics.",
                error_code="RATER_DIAGNOSTICS_MISSING",
            )
        if s_diag != ru["per_rater_diagnostics"]:
            raise ScoreIntegrityError(
                f"Submitted unit {ctx} per_rater_diagnostics does not match locked raw rater scores.",
                error_code="RAW_SCORES_TAMPERED",
            )

        if su.get("inter_rater_agreement") != ru["inter_rater_agreement"]:
            raise ScoreIntegrityError(
                f"Submitted unit {ctx} inter_rater_agreement does not match locked raw rater scores.",
                error_code="RAW_SCORES_TAMPERED",
            )

        if su.get("blinding_integrity_guess_audit") != ru["blinding_integrity_guess_audit"]:
            raise ScoreIntegrityError(
                f"Submitted unit {ctx} blinding_integrity_guess_audit does not match locked guesses/mapping.",
                error_code="GUESS_MANIFEST_TAMPERED",
            )

        if su.get("pre_unblind_lock_sha256") != ru["pre_unblind_lock_sha256"]:
            raise UnblindLockBindingError(
                f"Submitted unit {ctx} pre_unblind_lock_sha256 mismatch.",
                error_code="STAGE2_LOCK_MISMATCH",
            )

        # C8-B01: Explicitly compare target_commit_sha and blinded state on submitted units
        if su.get("target_commit_sha") != ru["target_commit_sha"]:
            raise ScoreIntegrityError(
                f"Submitted unit {ctx} target_commit_sha ({su.get('target_commit_sha')!r}) "
                f"does not match locked evidence ({ru['target_commit_sha']!r}).",
                error_code="SUBMITTED_UNIT_COMMIT_MISMATCH",
            )
        if su.get("blinded") != ru["blinded"]:
            raise ScoreIntegrityError(
                f"Submitted unit {ctx} blinded state ({su.get('blinded')!r}) "
                f"does not match locked evidence ({ru['blinded']!r}).",
                error_code="SUBMITTED_UNIT_STATE_MISMATCH",
            )

        s_groups = su.get("groups")
        r_groups = ru["groups"]
        if not isinstance(s_groups, Mapping) or set(s_groups.keys()) != set(locked_obj_groups):
            raise PreregisteredUnitSetMismatchError(
                f"Submitted unit {ctx} group keys mismatch.",
                error_code="SCORING_KEY_SET_MISMATCH",
            )

        for gid in locked_obj_groups:
            sg = s_groups[gid]
            rg = r_groups[gid]
            gctx = f"{ctx}.{gid}"
            s_obj = _require_finite_range(sg.get("primary_objective_score"), f"{gctx}.primary_objective_score", 0.0, 1.0)
            r_obj = float(rg["primary_objective_score"])
            if not math.isclose(s_obj, r_obj, rel_tol=0.0, abs_tol=1e-12):
                raise ScoreIntegrityError(
                    f"Submitted unit {gctx} primary_objective_score ({s_obj}) tampered vs locked objective evidence ({r_obj}).",
                    error_code="OBJECTIVE_SCORE_TAMPERED",
                )
            for int_f in ("output_tokens", "total_billed_tokens"):
                if sg.get(int_f) != rg.get(int_f):
                    raise ScoreIntegrityError(
                        f"Submitted unit {gctx} '{int_f}' mismatch vs locked budget.",
                        error_code="RESOURCE_VALUE_MISMATCH",
                    )
            for flt_f in ("estimated_cost_usd", "elapsed_sec"):
                sv = _require_finite_range(sg.get(flt_f), f"{gctx}.{flt_f}", min_val=0.0)
                rv = float(rg[flt_f])
                if not math.isclose(sv, rv, rel_tol=0.0, abs_tol=1e-12):
                    raise ScoreIntegrityError(
                        f"Submitted unit {gctx} '{flt_f}' mismatch vs locked budget.",
                        error_code="RESOURCE_VALUE_MISMATCH",
                    )
            if gid in blind_set:
                s_sec = _require_finite_range(
                    sg.get("secondary_consensus_total"), f"{gctx}.secondary_consensus_total", 0.0, 100.0
                )
                r_sec = float(rg["secondary_consensus_total"])
                if not math.isclose(s_sec, r_sec, rel_tol=0.0, abs_tol=1e-6):
                    raise ScoreIntegrityError(
                        f"Submitted unit {gctx} secondary_consensus_total ({s_sec}) tampered vs locked raw scores ({r_sec}).",
                        error_code="RAW_SCORES_TAMPERED",
                    )
                if sg.get("secondary_by_rater") != rg.get("secondary_by_rater") or sg.get("axis_consensus") != rg.get("axis_consensus"):
                    raise ScoreIntegrityError(
                        f"Submitted unit {gctx} secondary_by_rater/axis_consensus tampered vs locked raw scores.",
                        error_code="RAW_SCORES_TAMPERED",
                    )
                if sg.get("source_candidate_id") != rg.get("source_candidate_id") or sg.get("blinded_subjective_evaluated") is not True:
                    raise BlindKeyIntegrityError(
                        f"Submitted unit {gctx} blinding metadata mismatch.",
                        error_code="BLIND_MAPPING_TAMPERED",
                    )
            else:
                if (
                    sg.get("secondary_consensus_total") is not None
                    or sg.get("secondary_by_rater") is not None
                    or sg.get("axis_consensus") is not None
                    or sg.get("source_candidate_id") is not None
                    or sg.get("blinded_subjective_evaluated") is not False
                ):
                    raise ScoringAggregationError(
                        f"Submitted baseline {gctx} violated secondary isolation.",
                        error_code="BASELINE_ISOLATION_VIOLATION",
                    )


def rebuild_units_from_locked_evidence(
    preregistration_lock: Mapping[str, Any],
    pre_unblind_lock: Mapping[str, Any],
    execution_records: Sequence[Mapping[str, Any]],
    budget_records: Sequence[Mapping[str, Any]],
    objective_score_records: Sequence[Mapping[str, Any]],
    blind_packets: Sequence[Mapping[str, Any]],
    raw_rater_scores: Sequence[Mapping[str, Any]],
    guess_records: Sequence[Mapping[str, Any]],
    blind_key_maps: Sequence[Mapping[str, Any]],
    submitted_units: Optional[Sequence[Mapping[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """C7-B01: Verify ALL Stage 1 & Stage 2 locked evidence manifests and rebuild canonical 60 evaluation units."""
    verify_pre_unblind_lock(
        pre_unblind_lock,
        preregistration_lock=preregistration_lock,
        require_preregistration_lock=True,
        require_production_profile=(preregistration_lock.get("profile_id") in KNOWN_PRODUCTION_PROFILES),
        require_evidence_hashes=True,
    )

    # 1. Verify all 7 Stage 2 evidence manifest hashes against pre_unblind_lock
    manifest_checks = (
        ("execution_manifest_sha256", execution_records, "EXECUTION_MANIFEST_TAMPERED"),
        ("budget_manifest_sha256", budget_records, "BUDGET_MANIFEST_TAMPERED"),
        ("objective_scores_manifest_sha256", objective_score_records, "OBJECTIVE_SCORE_TAMPERED"),
        ("packet_manifest_sha256", blind_packets, "PACKET_MANIFEST_TAMPERED"),
        ("raw_scores_manifest_sha256", raw_rater_scores, "RAW_SCORES_TAMPERED"),
        ("guess_manifest_sha256", guess_records, "GUESS_MANIFEST_TAMPERED"),
        ("blind_mapping_commitment", blind_key_maps, "BLIND_MAPPING_TAMPERED"),
    )
    for lock_field, payload_obj, err_code in manifest_checks:
        actual_sha = compute_canonical_sha256(payload_obj)
        expected_sha = pre_unblind_lock[lock_field]
        if actual_sha != expected_sha:
            raise ScoreIntegrityError(
                f"Stage 2 evidence hash mismatch for '{lock_field}': "
                f"expected={expected_sha}, actual={actual_sha}.",
                error_code=err_code,
            )

    exp_tasks = list(preregistration_lock["expected_task_ids"])
    exp_reps = list(preregistration_lock["expected_replication_ids"])
    locked_obj_groups = list(preregistration_lock["expected_objective_groups"])
    locked_blind_groups = list(preregistration_lock["expected_blinded_groups"])
    unblinded_groups = [g for g in locked_obj_groups if g not in set(locked_blind_groups)]
    expected_unit_keys = {(str(t), str(r)) for t in exp_tasks for r in exp_reps}
    expected_420_keys = {(str(t), str(r), str(g)) for t in exp_tasks for r in exp_reps for g in locked_obj_groups}
    rater_registry = _validate_rater_registry(preregistration_lock["rater_registry"])
    expected_rater_ids = set(rater_registry.values())

    # 2. Index 420-key evidence tables BEFORE any set conversion
    exec_index = build_unique_index(execution_records, "execution", "DUPLICATE_EXECUTION_RECORD")
    budget_index = build_unique_index(budget_records, "budget", "DUPLICATE_BUDGET_RECORD")
    obj_index = build_unique_index(objective_score_records, "objective", "DUPLICATE_OBJECTIVE_RECORD")
    if set(exec_index.keys()) != expected_420_keys:
        raise PreregisteredUnitSetMismatchError("Execution records 420-key mismatch.", error_code="EXECUTION_KEY_SET_MISMATCH")
    if set(budget_index.keys()) != expected_420_keys:
        raise PreregisteredUnitSetMismatchError("Budget records 420-key mismatch.", error_code="BUDGET_KEY_SET_MISMATCH")
    if set(obj_index.keys()) != expected_420_keys:
        raise PreregisteredUnitSetMismatchError("Objective score records 420-key mismatch.", error_code="OBJECTIVE_KEY_SET_MISMATCH")

    # Verify response_sha256 == objective_score_source_sha256 for all 420 records
    for key in sorted(expected_420_keys):
        r_sha = exec_index[key].get("response_sha256")
        o_sha = obj_index[key].get("objective_score_source_sha256")
        if not _is_valid_hex(r_sha, 64) or not _is_valid_hex(o_sha, 64) or r_sha != o_sha:
            raise ScoreIntegrityError(
                f"response_sha256 != objective_score_source_sha256 at {key}.",
                error_code="RESPONSE_OBJECTIVE_HASH_MISMATCH",
            )

    # 3. Index 60 blind packets and verify packet_sha256
    pkt_by_unit: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    for p_idx, pkt in enumerate(blind_packets):
        if not isinstance(pkt, Mapping):
            raise PacketHashMismatchError(f"blind_packets[{p_idx}] must be a mapping.", error_code="PACKET_MANIFEST_TAMPERED")
        ukey = (str(pkt.get("task_id", "")), str(pkt.get("replication_id", "")))
        if ukey in pkt_by_unit:
            raise DuplicateUnitError(f"Duplicate blind packet for {ukey}.", error_code="DUPLICATE_PACKET_RECORD")
        _verify_blind_packet_integrity(pkt, context=f"{ukey[0]}.{ukey[1]}")
        pkt_by_unit[ukey] = pkt
    if set(pkt_by_unit.keys()) != expected_unit_keys:
        raise PreregisteredUnitSetMismatchError("Blind packets unit key set mismatch.", error_code="PACKET_MANIFEST_TAMPERED")

    # 4. Index 60 blind key maps and verify seal & packet_sha256 binding
    key_by_unit: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    for k_idx, bkey in enumerate(blind_key_maps):
        if not isinstance(bkey, Mapping):
            raise BlindKeyIntegrityError(f"blind_key_maps[{k_idx}] must be a mapping.", error_code="BLIND_MAPPING_TAMPERED")
        verify_blind_key_seal(bkey)
        ukey = (str(bkey["task_id"]), str(bkey["replication_id"]))
        if ukey in key_by_unit:
            raise DuplicateUnitError(f"Duplicate blind key map for {ukey}.", error_code="DUPLICATE_BLIND_KEY")
        if bkey["packet_sha256"] != pkt_by_unit[ukey]["packet_sha256"]:
            raise PacketHashMismatchError(
                f"Blind key map packet_sha256 mismatch at {ukey}.",
                error_code="PACKET_MANIFEST_TAMPERED",
            )
        key_by_unit[ukey] = bkey
    if set(key_by_unit.keys()) != expected_unit_keys:
        raise PreregisteredUnitSetMismatchError("Blind key maps unit key set mismatch.", error_code="BLIND_MAPPING_TAMPERED")

    # 5. Index 180 guess records and 180 raw rater score records
    guess_index: Dict[Tuple[str, str, str], Mapping[str, Any]] = {}
    for g_idx, grec in enumerate(guess_records):
        if not isinstance(grec, Mapping):
            raise MissingGroupGuessError(f"guess_records[{g_idx}] must be a mapping.", error_code="GUESS_MANIFEST_TAMPERED")
        gkey = (str(grec.get("task_id", "")), str(grec.get("replication_id", "")), str(grec.get("panel_id", "")))
        if gkey in guess_index:
            raise DuplicateUnitError(f"Duplicate guess record for {gkey}.", error_code="DUPLICATE_GUESS_RECORD")
        guess_index[gkey] = grec

    raters_by_unit: Dict[Tuple[str, str], List[Dict[str, Any]]] = {ukey: [] for ukey in expected_unit_keys}
    seen_rater_keys: set[Tuple[str, str, str]] = set()
    for r_idx, rrec in enumerate(raw_rater_scores):
        if not isinstance(rrec, Mapping):
            raise ScoreIntegrityError(f"raw_rater_scores[{r_idx}] must be a mapping.", error_code="RAW_SCORES_TAMPERED")
        tid = str(rrec.get("task_id", ""))
        rid = str(rrec.get("replication_id", ""))
        pid = str(rrec.get("panel_id", ""))
        ukey = (tid, rid)
        rkey = (tid, rid, pid)
        if rkey in seen_rater_keys:
            raise DuplicateUnitError(f"Duplicate raw rater score for {rkey}.", error_code="DUPLICATE_RAW_SCORE_RECORD")
        seen_rater_keys.add(rkey)
        if ukey not in raters_by_unit:
            raise PreregisteredUnitSetMismatchError(f"Unexpected unit {ukey} in raw_rater_scores.", error_code="RAW_SCORES_TAMPERED")
        if pid not in expected_rater_ids:
            if "claude" in pid.lower():
                raise AuditOnlyContaminationError(f"Claude auditor '{pid}' in raw_rater_scores.", error_code="CLAUDE_CONTAMINATION")
            raise MissingRequiredRaterError(f"Unregistered rater '{pid}' in raw_rater_scores.", error_code="RAW_SCORES_TAMPERED")
        if rrec.get("packet_sha256") != pkt_by_unit[ukey]["packet_sha256"]:
            raise PacketHashMismatchError(
                f"Raw rater score packet_sha256 mismatch at {rkey}.",
                error_code="PACKET_MANIFEST_TAMPERED",
            )
        if rkey not in guess_index:
            raise MissingGroupGuessError(f"Missing guess record for {rkey}.", error_code="GUESS_MANIFEST_TAMPERED")
        grec = guess_index[rkey]
        if grec.get("packet_sha256") != pkt_by_unit[ukey]["packet_sha256"]:
            raise PacketHashMismatchError(f"Guess record packet_sha256 mismatch at {rkey}.", error_code="GUESS_MANIFEST_TAMPERED")
        if "group_guesses" in rrec and rrec["group_guesses"] != grec.get("group_guesses"):
            raise ScoreIntegrityError(
                f"Group guesses mismatch between raw_rater_scores and guess_records at {rkey}.",
                error_code="GUESS_MANIFEST_TAMPERED",
            )
        merged_rater = dict(rrec)
        merged_rater["group_guesses"] = grec["group_guesses"]
        raters_by_unit[ukey].append(merged_rater)

    expected_rater_triples = {(t, r, p) for t in exp_tasks for r in exp_reps for p in expected_rater_ids}
    if seen_rater_keys != expected_rater_triples or set(guess_index.keys()) != expected_rater_triples:
        raise MissingRequiredRaterError(
            "raw_rater_scores / guess_records do not match exact 60 x 3 rater Cartesian set.",
            error_code="RAW_SCORES_TAMPERED",
        )

    # 6. Rebuild all 60 canonical units from locked primary evidence
    rebuilt_units: List[Dict[str, Any]] = []
    for tid in sorted(exp_tasks):
        for rid in sorted(exp_reps):
            ukey = (tid, rid)
            bkey = key_by_unit[ukey]
            c2g: Mapping[str, str] = bkey["candidate_to_group"]
            cand_obj = {
                cand: _require_finite_range(
                    obj_index[(tid, rid, grp)].get("primary_objective_score"),
                    f"objective.{tid}.{rid}.{grp}",
                    0.0,
                    1.0,
                )
                for cand, grp in c2g.items()
            }
            blind_agg = aggregate_blind_raters(raters_by_unit[ukey], objective_scores=cand_obj)
            baseline_objs = {
                g: _require_finite_range(
                    obj_index[(tid, rid, g)].get("primary_objective_score"),
                    f"objective.{tid}.{rid}.{g}",
                    0.0,
                    1.0,
                )
                for g in unblinded_groups
            }
            unit_resources: Dict[str, Dict[str, Any]] = {}
            for g in locked_obj_groups:
                brec = budget_index[(tid, rid, g)]
                b_mode = brec.get("billing_token_accounting_mode")
                in_tok = int(brec["input_tokens"])
                out_tok = int(brec["output_tokens"])
                r_tok = brec.get("reasoning_tokens")
                prov_tot = brec.get("provider_reported_total_billed_tokens")
                if "total_billed_tokens" in brec and brec["total_billed_tokens"] is not None:
                    tot_tok = int(brec["total_billed_tokens"])
                elif b_mode == "reasoning_included_in_output":
                    tot_tok = in_tok + out_tok
                elif r_tok is not None:
                    tot_tok = in_tok + out_tok + int(r_tok)
                elif prov_tot is not None:
                    tot_tok = int(prov_tot)
                else:
                    raise MissingScoreError(
                        f"Budget record {tid}.{rid}.{g} lacks total_billed_tokens.",
                        error_code="TOTAL_BILLED_TOKENS_MISSING",
                    )
                unit_resources[g] = {
                    "output_tokens": out_tok,
                    "total_billed_tokens": tot_tok,
                    "estimated_cost_usd": float(brec["estimated_cost_usd"]),
                    "elapsed_sec": float(brec["elapsed_sec"]),
                }
            rebuilt_units.append(
                unblind_results(
                    blind_agg,
                    bkey,
                    pre_unblind_lock=pre_unblind_lock,
                    group_resources=unit_resources,
                    unmatched_baseline_objectives=baseline_objs,
                    preregistration_lock=preregistration_lock,
                )
            )

    # 7. If submitted_units provided, enforce 100% exact field-by-field match
    if submitted_units is not None:
        _compare_submitted_against_rebuilt_units(
            rebuilt_units=rebuilt_units,
            submitted_units=submitted_units,
            locked_obj_groups=locked_obj_groups,
            locked_blind_groups=locked_blind_groups,
        )

    return rebuilt_units


def verify_saved_responses_against_execution(
    saved_response_records: Sequence[Mapping[str, Any]],
    execution_records: Sequence[Mapping[str, Any]],
    objective_score_records: Sequence[Mapping[str, Any]],
    preregistration_lock: Mapping[str, Any],
) -> Dict[str, Any]:
    """C8-B01: Recompute SHA-256 of all 420 saved response artifacts and enforce 3-way hash equality."""
    exp_tasks = list(preregistration_lock["expected_task_ids"])
    exp_reps = list(preregistration_lock["expected_replication_ids"])
    exp_groups = list(preregistration_lock["expected_objective_groups"])
    expected_keys = {
        (str(t), str(r), str(g))
        for t in exp_tasks
        for r in exp_reps
        for g in exp_groups
    }
    resp_index = build_unique_index(
        saved_response_records, source_name="responses", duplicate_error_code="DUPLICATE_RESPONSE_RECORD"
    )
    exec_index = build_unique_index(
        execution_records, source_name="execution", duplicate_error_code="DUPLICATE_EXECUTION_RECORD"
    )
    obj_index = build_unique_index(
        objective_score_records, source_name="objective", duplicate_error_code="DUPLICATE_OBJECTIVE_RECORD"
    )
    if set(resp_index.keys()) != expected_keys:
        raise PreregisteredUnitSetMismatchError(
            f"Saved response records 420-key mismatch: missing={len(expected_keys - set(resp_index.keys()))}, "
            f"unexpected={len(set(resp_index.keys()) - expected_keys)}.",
            error_code="RESPONSE_ARTIFACT_HASH_MISMATCH",
        )
    for key in sorted(expected_keys):
        r_rec = resp_index[key]
        e_rec = exec_index[key]
        o_rec = obj_index[key]
        r_text = r_rec.get("response_text")
        if not isinstance(r_text, str) or len(r_text) == 0:
            raise ScoreIntegrityError(
                f"Saved response {key} missing non-empty 'response_text'.",
                error_code="RESPONSE_ARTIFACT_HASH_MISMATCH",
            )
        recomputed_sha = hashlib.sha256(r_text.encode("utf-8")).hexdigest()
        exec_sha = e_rec.get("response_sha256")
        obj_sha = o_rec.get("objective_score_source_sha256")
        if recomputed_sha != exec_sha or recomputed_sha != obj_sha:
            raise ScoreIntegrityError(
                f"Saved response SHA-256 mismatch at {key}: saved={recomputed_sha}, "
                f"execution={exec_sha}, objective_source={obj_sha}.",
                error_code="RESPONSE_ARTIFACT_HASH_MISMATCH",
            )
    return {"passed": True, "verified_responses": len(expected_keys)}


def _has_discrepancy_trigger_in_raw_scores(
    raw_rater_scores: Sequence[Mapping[str, Any]],
    total_threshold: float = 15.0,
    axis_threshold: float = 8.0,
) -> bool:
    """Check whether any unit/candidate exhibits inter-rater discrepancy >= 15pt total or >= 8pt single axis."""
    by_unit: Dict[Tuple[str, str], List[Mapping[str, Any]]] = {}
    for rec in raw_rater_scores:
        if not isinstance(rec, Mapping):
            continue
        ukey = (str(rec.get("task_id", "")), str(rec.get("replication_id", "")))
        by_unit.setdefault(ukey, []).append(rec)

    for _ukey, rlist in by_unit.items():
        if len(rlist) < 2:
            continue
        first_scores = rlist[0].get("scores")
        if not isinstance(first_scores, Mapping):
            continue
        for cand_id in first_scores.keys():
            totals: List[float] = []
            axis_vals: Dict[str, List[float]] = {ax: [] for ax in RUBRIC_AXES}
            for r in rlist:
                sc = (r.get("scores") or {}).get(cand_id)
                if not isinstance(sc, Mapping):
                    continue
                row_tot = 0.0
                for ax in RUBRIC_AXES:
                    v = float(sc.get(ax, 0.0))
                    axis_vals[ax].append(v)
                    row_tot += v
                totals.append(row_tot)
            if len(totals) >= 2 and (max(totals) - min(totals)) >= total_threshold:
                return True
            for ax in RUBRIC_AXES:
                if len(axis_vals[ax]) >= 2 and (max(axis_vals[ax]) - min(axis_vals[ax])) >= axis_threshold:
                    return True
    return False


def validate_claude_spot_audit_logs(
    audit_logs: Sequence[Mapping[str, Any]],
    raise_on_error: bool = False,
    expected_commit_sha: Optional[str] = None,
    claude_audit_policy: Optional[Mapping[str, Any]] = None,
    raw_rater_scores: Optional[Sequence[Mapping[str, Any]]] = None,
    require_planned_rounds: bool = False,
) -> Dict[str, Any]:
    """C6-B03, C7-B05 & C8-B03: Validate Claude spot-check audit logs against Stage 1 policy & planned rounds."""
    violations: List[str] = []
    error_codes: List[str] = []
    max_allowed = CLAUDE_MAX_ALLOWED_ROUNDS
    round_plan: Dict[str, str] = dict(DEFAULT_CLAUDE_ROUND_PLAN)
    allowed_not_performed: set[str] = set(DEFAULT_CLAUDE_ALLOWED_NOT_PERFORMED_REASONS)
    if isinstance(claude_audit_policy, Mapping):
        if isinstance(claude_audit_policy.get("maximum_rounds"), int):
            max_allowed = int(claude_audit_policy["maximum_rounds"])
        if isinstance(claude_audit_policy.get("round_plan"), Mapping):
            round_plan = {str(k): str(v) for k, v in claude_audit_policy["round_plan"].items()}
        if isinstance(claude_audit_policy.get("allowed_not_performed_reasons"), list):
            allowed_not_performed = {str(r) for r in claude_audit_policy["allowed_not_performed_reasons"]}

    if not isinstance(audit_logs, Sequence) or isinstance(audit_logs, (str, bytes)):
        violations.append("audit_logs must be a sequence.")
        error_codes.append("CLAUDE_AUDIT_POLICY_VIOLATION")
        if raise_on_error:
            raise AuditOnlyContaminationError("; ".join(violations), error_code="CLAUDE_AUDIT_POLICY_VIOLATION")
        return {"passed": False, "log_count": 0, "violations": violations, "error_codes": error_codes}

    if require_planned_rounds and len(audit_logs) == 0:
        violations.append("Claude spot-check audit_logs is empty (planned rounds 1..4 required).")
        error_codes.append("CLAUDE_AUDIT_EMPTY")

    if len(audit_logs) > max_allowed:
        violations.append(
            f"Claude spot-check total rounds ({len(audit_logs)}) exceeds max_allowed_rounds ({max_allowed})."
        )
        error_codes.append("CLAUDE_AUDIT_LIMIT_EXCEEDED")

    seen_rounds: set[int] = set()
    for idx, log in enumerate(audit_logs):
        ctx = f"claude_audit_log[{idx}]"
        if not isinstance(log, Mapping):
            violations.append(f"{ctx} must be a mapping.")
            error_codes.append("CLAUDE_AUDIT_POLICY_VIOLATION")
            continue
        if log.get("schema_version") != "1.0.0":
            violations.append(f"{ctx}: schema_version must be '1.0.0'.")
            error_codes.append("CLAUDE_AUDIT_POLICY_VIOLATION")
        if log.get("record_mode") != "audit_only":
            violations.append(f"{ctx}: record_mode must be 'audit_only'.")
            error_codes.append("CLAUDE_AUDIT_POLICY_VIOLATION")
        auditor_id = log.get("auditor_id")
        if not isinstance(auditor_id, str) or not auditor_id.startswith("claude"):
            violations.append(f"{ctx}: auditor_id must start with 'claude', got {auditor_id!r}.")
            error_codes.append("CLAUDE_AUDIT_POLICY_VIOLATION")
        max_rounds = log.get("max_allowed_rounds")
        if max_rounds != max_allowed:
            violations.append(f"{ctx}: max_allowed_rounds must be {max_allowed}, got {max_rounds!r}.")
            error_codes.append("CLAUDE_AUDIT_POLICY_VIOLATION")
        audit_round = log.get("audit_round")
        if isinstance(audit_round, bool) or not isinstance(audit_round, int) or not (1 <= audit_round <= max_allowed):
            violations.append(f"{ctx}: audit_round must be integer in [1, {max_allowed}], got {audit_round!r}.")
            error_codes.append("CLAUDE_AUDIT_LIMIT_EXCEEDED")
        elif audit_round in seen_rounds:
            violations.append(f"{ctx}: duplicate audit_round={audit_round} across Claude audit logs.")
            error_codes.append("CLAUDE_AUDIT_DUPLICATE_ROUND")
        else:
            seen_rounds.add(audit_round)

        stage = log.get("audit_stage")
        if stage not in CLAUDE_VALID_STAGES:
            violations.append(f"{ctx}: invalid audit_stage={stage!r}.")
            error_codes.append("CLAUDE_AUDIT_POLICY_VIOLATION")
        elif (
            require_planned_rounds
            and isinstance(audit_round, int)
            and str(audit_round) in round_plan
            and stage != round_plan[str(audit_round)]
        ):
            violations.append(
                f"{ctx}: audit_round={audit_round} requires audit_stage='{round_plan[str(audit_round)]}', got {stage!r}."
            )
            error_codes.append("CLAUDE_AUDIT_STAGE_MISMATCH")

        log_commit = log.get("target_commit_sha")
        if not _is_valid_hex(log_commit, 40):
            violations.append(f"{ctx}: invalid 40-char target_commit_sha.")
            error_codes.append("CLAUDE_AUDIT_COMMIT_MISMATCH")
        elif expected_commit_sha is not None and log_commit != expected_commit_sha:
            violations.append(
                f"{ctx}: target_commit_sha ({log_commit}) does not match Stage 1 code_commit_sha ({expected_commit_sha})."
            )
            error_codes.append("CLAUDE_AUDIT_COMMIT_MISMATCH")
        if log.get("intervention_boundary_respected") is not True:
            violations.append(f"{ctx}: intervention_boundary_respected must be True.")
            error_codes.append("CLAUDE_AUDIT_POLICY_VIOLATION")
        if log.get("winner_override_forbidden") is not True:
            violations.append(f"{ctx}: winner_override_forbidden must be True.")
            error_codes.append("CLAUDE_AUDIT_POLICY_VIOLATION")

        findings = log.get("findings")
        if not isinstance(findings, list):
            violations.append(f"{ctx}: findings must be a list.")
            error_codes.append("CLAUDE_AUDIT_POLICY_VIOLATION")
            continue

        # C8-B03: Strict status & registered not_performed_reason_code verification
        status = log.get("status", "performed")
        if status == "not_performed":
            reason_code = log.get("not_performed_reason_code")
            if not isinstance(reason_code, str) or not reason_code.strip():
                violations.append(f"{ctx}: status='not_performed' requires non-empty not_performed_reason_code.")
                error_codes.append("CLAUDE_AUDIT_REASON_NOT_REGISTERED")
            elif reason_code not in allowed_not_performed:
                violations.append(
                    f"{ctx}: not_performed_reason_code '{reason_code}' is not in Stage 1 allowed_not_performed_reasons."
                )
                error_codes.append("CLAUDE_AUDIT_REASON_NOT_REGISTERED")
            elif reason_code == "NO_DISCREPANCY_TRIGGER" and raw_rater_scores is not None:
                if _has_discrepancy_trigger_in_raw_scores(raw_rater_scores):
                    violations.append(
                        f"{ctx}: not_performed_reason_code='NO_DISCREPANCY_TRIGGER' contradicted by actual >=15pt/>=8pt rater discrepancy."
                    )
                    error_codes.append("CLAUDE_AUDIT_STATUS_MISMATCH")
            if len(findings) > 0:
                violations.append(f"{ctx}: status='not_performed' cannot contain non-empty findings.")
                error_codes.append("CLAUDE_AUDIT_STATUS_MISMATCH")
        elif status != "performed":
            violations.append(f"{ctx}: invalid status={status!r}.")
            error_codes.append("CLAUDE_AUDIT_STATUS_MISMATCH")

        for f_idx, finding in enumerate(findings):
            if not isinstance(finding, Mapping):
                violations.append(f"{ctx}.findings[{f_idx}] must be a mapping.")
                error_codes.append("CLAUDE_AUDIT_POLICY_VIOLATION")
                continue
            mod_allowed = finding.get("modifications_allowed")
            if not isinstance(mod_allowed, bool):
                violations.append(f"{ctx}.findings[{f_idx}]: modifications_allowed must be bool.")
                error_codes.append("CLAUDE_AUDIT_POLICY_VIOLATION")
            elif stage in CLAUDE_POST_EXECUTION_STAGES and mod_allowed is True:
                violations.append(
                    f"{ctx}.findings[{f_idx}]: modifications_allowed=True is forbidden during post-execution stage '{stage}'."
                )
                error_codes.append("CLAUDE_POST_EXEC_MODIFICATION_FORBIDDEN")

    if require_planned_rounds and len(audit_logs) > 0:
        required_rounds = {int(k) for k in round_plan.keys()}
        missing_rounds = sorted(required_rounds - seen_rounds)
        if missing_rounds:
            violations.append(
                f"Missing required planned Claude audit round(s): {missing_rounds}."
            )
            error_codes.append("CLAUDE_AUDIT_PLANNED_ROUND_MISSING")

    sorted_codes = sorted(set(error_codes))
    report = {
        "passed": len(violations) == 0,
        "log_count": len(audit_logs),
        "seen_rounds": sorted(seen_rounds),
        "violations": violations,
        "error_codes": sorted_codes,
    }
    if raise_on_error and violations:
        raise AuditOnlyContaminationError("; ".join(violations), error_code=sorted_codes[0] if sorted_codes else None)
    return report


def compute_suite_statistics(
    unblinded_units: Sequence[Mapping[str, Any]],
    pre_unblind_lock: Mapping[str, Any],
    preregistration_lock: Optional[Mapping[str, Any]] = None,
    expected_objective_groups: Optional[Sequence[str]] = None,
    expected_blinded_groups: Optional[Sequence[str]] = None,
    expected_groups: Optional[Sequence[str]] = None,
    budget_audit_report: Optional[Mapping[str, Any]] = None,
    execution_records: Optional[Sequence[Mapping[str, Any]]] = None,
    require_production_profile: bool = False,
    ignore_exclusions: bool = False,
) -> Dict[str, Any]:
    """Compute Plan A 2-tier statistics, task-equal ROI/OPT, 2D unrounded Pareto frontiers, and permutation test."""
    verify_pre_unblind_lock(
        pre_unblind_lock,
        preregistration_lock=preregistration_lock,
        require_preregistration_lock=True,
        require_production_profile=require_production_profile,
    )
    if preregistration_lock is None:
        raise PreUnblindLockError("Stage 1 preregistration_lock entity is mandatory.")
    if not unblinded_units:
        raise MissingScoreError("No unblinded units provided for suite statistics.")

    # C6-B01: Cross-verify budget & execution logs against Stage 1 lock and scoring units if provided
    if budget_audit_report is not None:
        cross_verify_budget_and_scoring(
            budget_audit_report=budget_audit_report,
            unblinded_units=unblinded_units,
            preregistration_lock=preregistration_lock,
            execution_records=execution_records,
        )

    # C6-B02: Inherit ALL design, rater, and statistical constants strictly from Stage 1 preregistration_lock
    lock_sha = str(pre_unblind_lock["lock_sha256"])
    lock_commit = str(preregistration_lock["target_commit_sha"])
    exp_tasks = list(preregistration_lock["expected_task_ids"])
    exp_reps = list(preregistration_lock["expected_replication_ids"])
    locked_obj_groups = list(preregistration_lock["expected_objective_groups"])
    locked_blind_groups = list(preregistration_lock["expected_blinded_groups"])
    rater_registry = _validate_rater_registry(preregistration_lock["rater_registry"])
    expected_rater_ids = set(rater_registry.values())

    # FIX-01: Forbid caller override of locked group sets
    if expected_groups is not None and set(expected_groups) != set(locked_obj_groups):
        raise PreregisteredUnitSetMismatchError("Caller cannot override locked expected_objective_groups.")
    if expected_objective_groups is not None and set(expected_objective_groups) != set(locked_obj_groups):
        raise PreregisteredUnitSetMismatchError("Caller cannot override locked expected_objective_groups.")
    if expected_blinded_groups is not None and set(expected_blinded_groups) != set(locked_blind_groups):
        raise PreregisteredUnitSetMismatchError("Caller cannot override locked expected_blinded_groups.")

    obj_group_set = set(locked_obj_groups)
    blind_group_set = set(locked_blind_groups)
    unblinded_only_set = obj_group_set - blind_group_set

    seen_units: set[Tuple[str, str]] = set()
    actual_obj_triples: set[Tuple[str, str, str]] = set()
    actual_blind_triples: set[Tuple[str, str, str]] = set()
    raw_total_cost_all_submitted: Dict[str, float] = {g: 0.0 for g in locked_obj_groups}
    total_pre_exclusion_eval_records = 0

    # C5-FIX-02, C5-FIX-03 & C6-B03: Strict pre-exclusion validation across ALL submitted records (420 objective, 720 eval)
    for idx, unit in enumerate(unblinded_units):
        unit_lock_sha = unit.get("pre_unblind_lock_sha256")
        unit_commit_sha = unit.get("target_commit_sha")
        if not unit_lock_sha or unit_lock_sha != lock_sha:
            raise UnblindLockBindingError(f"Unit index {idx} pre_unblind_lock_sha256 mismatch.")
        if not unit_commit_sha or unit_commit_sha != lock_commit:
            raise UnblindLockBindingError(f"Unit index {idx} target_commit_sha mismatch.")

        task_id = str(unit.get("task_id", ""))
        rep_id = str(unit.get("replication_id", ""))
        if not task_id or not rep_id:
            raise MissingScoreError("Every unit must specify task_id and replication_id.")
        unit_key = (task_id, rep_id)
        if unit_key in seen_units:
            raise DuplicateUnitError(f"Duplicate unit detected in suite: ({task_id}, {rep_id}).")
        seen_units.add(unit_key)

        # C5-FIX-02 & C6-B03: Verify blinding_integrity_guess_audit, raw_packet_guesses (720), rater IDs, and bijection
        g_audit_unit = unit.get("blinding_integrity_guess_audit")
        if not isinstance(g_audit_unit, Mapping) or not isinstance(g_audit_unit.get("by_rater"), Mapping):
            raise MissingGroupGuessError(
                f"Unit ({task_id}, {rep_id}) missing blinding_integrity_guess_audit."
            )
        by_rater_g = g_audit_unit["by_rater"]
        raw_guesses = g_audit_unit.get("raw_packet_guesses")
        true_map = g_audit_unit.get("true_candidate_to_group")

        if not isinstance(raw_guesses, Mapping):
            raise MissingGroupGuessError(
                f"Unit ({task_id}, {rep_id}) missing raw_packet_guesses."
            )
        if not isinstance(true_map, Mapping):
            raise BlindKeyIntegrityError(
                f"Unit ({task_id}, {rep_id}) missing true_candidate_to_group."
            )
        # Bijection check: 4 distinct candidates <-> 4 distinct blinded groups (G2..G5)
        if len(true_map) != len(blind_group_set) or set(true_map.values()) != blind_group_set:
            raise BlindKeyIntegrityError(
                f"Unit ({task_id}, {rep_id}) true_candidate_to_group is not a bijection onto {sorted(blind_group_set)}: {dict(true_map)!r}."
            )

        for rid_check in list(by_rater_g.keys()) + list(raw_guesses.keys()):
            if "claude" in str(rid_check).lower():
                raise AuditOnlyContaminationError(
                    f"Claude auditor '{rid_check}' contaminated blinding_integrity_guess_audit in ({task_id}, {rep_id})."
                )
        if set(by_rater_g.keys()) != expected_rater_ids:
            raise MissingRequiredRaterError(
                f"Unit ({task_id}, {rep_id}) by_rater IDs {sorted(by_rater_g.keys())} != "
                f"Stage 1 rater_registry {sorted(expected_rater_ids)}."
            )
        if set(raw_guesses.keys()) != expected_rater_ids:
            raise MissingGroupGuessError(
                f"Unit ({task_id}, {rep_id}) raw_packet_guesses rater IDs {sorted(raw_guesses.keys())} != "
                f"Stage 1 rater_registry {sorted(expected_rater_ids)}."
            )

        expected_cands = set(true_map.keys())
        for rid in sorted(expected_rater_ids):
            rstat = by_rater_g[rid]
            r_raw = raw_guesses[rid]
            if not isinstance(r_raw, Mapping) or set(r_raw.keys()) != expected_cands:
                raise MissingGroupGuessError(
                    f"Unit ({task_id}, {rep_id}) raw_packet_guesses['{rid}'] missing candidates."
                )
            recomputed_correct = 0
            for cand_id in expected_cands:
                g_val = r_raw[cand_id]
                if g_val not in blind_group_set:
                    raise MissingGroupGuessError(
                        f"Unit ({task_id}, {rep_id}) invalid raw guess '{g_val}' from '{rid}' for '{cand_id}'."
                    )
                if g_val == true_map[cand_id]:
                    recomputed_correct += 1
            if int(rstat.get("total", 0)) != len(blind_group_set):
                raise MissingGroupGuessError(
                    f"Unit ({task_id}, {rep_id}) rater '{rid}' guess count {rstat.get('total')} != {len(blind_group_set)}."
                )
            if int(rstat.get("correct", -1)) != recomputed_correct:
                raise ScoreIntegrityError(
                    f"Unit ({task_id}, {rep_id}) rater '{rid}' guess correct count mismatch: "
                    f"reported={rstat.get('correct')} vs recomputed={recomputed_correct}."
                )
            total_pre_exclusion_eval_records += len(expected_cands)

        groups = unit.get("groups")
        if not isinstance(groups, Mapping) or set(groups.keys()) != obj_group_set:
            raise PreregisteredUnitSetMismatchError(
                f"Unit ({task_id}, {rep_id}) group set mismatch: expected {sorted(obj_group_set)}."
            )

        for gid, gdata in groups.items():
            ctx = f"{task_id}.{rep_id}.{gid}"
            actual_obj_triples.add((task_id, rep_id, str(gid)))
            _require_finite_range(gdata.get("primary_objective_score"), f"{ctx}.primary_objective_score", 0.0, 1.0)
            res = _validate_resource_entry(gdata, context=ctx)
            raw_total_cost_all_submitted[gid] += res["estimated_cost_usd"]

            if gid in blind_group_set:
                sec_total = _require_finite_range(
                    gdata.get("secondary_consensus_total"), f"{ctx}.secondary_consensus_total", 0.0, 100.0
                )
                sec_by_rater = gdata.get("secondary_by_rater")
                if not isinstance(sec_by_rater, Mapping):
                    raise MissingScoreError(f"Blinded group {ctx} missing secondary_by_rater.")
                for rid_k in sec_by_rater.keys():
                    if "claude" in str(rid_k).lower():
                        raise AuditOnlyContaminationError(
                            f"Claude auditor '{rid_k}' contaminated secondary_by_rater in {ctx}."
                        )
                if set(sec_by_rater.keys()) != expected_rater_ids:
                    raise MissingRequiredRaterError(
                        f"Blinded group {ctx} secondary_by_rater IDs {sorted(sec_by_rater.keys())} != "
                        f"Stage 1 rater_registry {sorted(expected_rater_ids)}."
                    )
                rater_vals = [
                    _require_finite_range(sec_by_rater[rid], f"{ctx}.secondary_by_rater.{rid}", 0.0, 100.0)
                    for rid in sorted(expected_rater_ids)
                ]
                recomputed_mean_total = sum(rater_vals) / float(len(rater_vals))
                if not math.isclose(recomputed_mean_total, sec_total, rel_tol=0.0, abs_tol=1e-2):
                    raise ScoreIntegrityError(
                        f"Blinded group {ctx} secondary_consensus_total ({sec_total}) != "
                        f"recomputed mean of secondary_by_rater ({recomputed_mean_total})."
                    )

                axis_cons = gdata.get("axis_consensus")
                if not isinstance(axis_cons, Mapping) or set(axis_cons.keys()) != set(RUBRIC_AXES):
                    raise MissingScoreError(f"Blinded group {ctx} must have all 5 axes in axis_consensus.")
                axis_sum = 0.0
                for ax in RUBRIC_AXES:
                    axis_sum += _require_finite_range(
                        axis_cons[ax], f"{ctx}.axis_consensus.{ax}", AXIS_MIN, AXIS_MAX
                    )
                if not math.isclose(axis_sum, sec_total, rel_tol=0.0, abs_tol=1e-2):
                    raise ScoreIntegrityError(
                        f"Blinded group {ctx} sum(axis_consensus) ({axis_sum}) != "
                        f"secondary_consensus_total ({sec_total})."
                    )

                src_cand = gdata.get("source_candidate_id")
                if not src_cand or gdata.get("blinded_subjective_evaluated") is not True:
                    raise ScoringAggregationError(f"Blinded group {ctx} missing blinding metadata.")
                if true_map.get(src_cand) != gid:
                    raise BlindKeyIntegrityError(
                        f"Blinded group {ctx} source_candidate_id '{src_cand}' maps to '{true_map.get(src_cand)}' != '{gid}'."
                    )
                actual_blind_triples.add((task_id, rep_id, str(gid)))
            elif gid in unblinded_only_set:
                # C5-FIX-02: Strict 5-field check for unblinded baselines (G0_direct, G0_cot, G1)
                if (
                    gdata.get("secondary_consensus_total") is not None
                    or gdata.get("secondary_by_rater") is not None
                    or gdata.get("axis_consensus") is not None
                    or gdata.get("source_candidate_id") is not None
                    or gdata.get("blinded_subjective_evaluated") is not False
                ):
                    raise ScoringAggregationError(
                        f"Unblinded baseline {ctx} violated 5-field Secondary isolation "
                        "(all secondary/candidate fields must be None and blinded_subjective_evaluated must be False)."
                    )

    # Exact Cartesian product checks for BOTH tiers
    expected_obj_triples = {(t, r, g) for t in exp_tasks for r in exp_reps for g in locked_obj_groups}
    expected_blind_triples = {(t, r, g) for t in exp_tasks for r in exp_reps for g in locked_blind_groups}
    if actual_obj_triples != expected_obj_triples:
        raise PreregisteredUnitSetMismatchError(
            f"Objective tier Cartesian mismatch: missing={len(expected_obj_triples - actual_obj_triples)}, "
            f"unexpected={len(actual_obj_triples - expected_obj_triples)}."
        )
    if actual_blind_triples != expected_blind_triples:
        raise PreregisteredUnitSetMismatchError(
            f"Blinded tier Cartesian mismatch: missing={len(expected_blind_triples - actual_blind_triples)}, "
            f"unexpected={len(actual_blind_triples - expected_blind_triples)}."
        )

    # Apply pre_unblind_lock exclusions (unless computing all-attempts primary series)
    excluded_task_set: set[str] = set()
    excluded_unit_set: set[str] = set()
    if not ignore_exclusions:
        excluded_task_set = set(pre_unblind_lock.get("excluded_task_ids") or [])
        excluded_unit_set = set(pre_unblind_lock.get("excluded_units") or [])
        for flag_key, flag_val in (pre_unblind_lock.get("exclusion_flags") or {}).items():
            is_excluded = (
                flag_val is True
                or (isinstance(flag_val, Mapping) and flag_val.get("exclude") is True)
            )
            if is_excluded:
                if "::" in str(flag_key):
                    excluded_unit_set.add(str(flag_key))
                else:
                    excluded_task_set.add(str(flag_key))

    included_units: List[Mapping[str, Any]] = []
    actually_excluded_units: List[str] = []
    actually_excluded_tasks: set[str] = set()

    for unit in unblinded_units:
        task_id = str(unit["task_id"])
        rep_id = str(unit["replication_id"])
        unit_str = f"{task_id}::{rep_id}"
        if task_id in excluded_task_set:
            actually_excluded_units.append(unit_str)
            actually_excluded_tasks.add(task_id)
            continue
        if unit_str in excluded_unit_set:
            actually_excluded_units.append(unit_str)
            continue
        included_units.append(unit)

    if not included_units:
        raise IncompleteSuiteError("All units were excluded by pre_unblind_lock; nothing left to aggregate.")

    # C5-FIX-04: Collect per-task per-group lists for Task-Equal Weighting
    by_task_primary: Dict[str, Dict[str, List[float]]] = {}
    by_task_secondary: Dict[str, Dict[str, List[float]]] = {}
    by_task_tokens: Dict[str, Dict[str, List[float]]] = {}
    by_task_out_tokens: Dict[str, Dict[str, List[float]]] = {}
    by_task_cost: Dict[str, Dict[str, List[float]]] = {}
    by_task_elapsed: Dict[str, Dict[str, List[float]]] = {}
    raw_total_cost_included: Dict[str, float] = {g: 0.0 for g in locked_obj_groups}

    suite_guess_correct_by_rater: Dict[str, int] = {}
    suite_guess_total_by_rater: Dict[str, int] = {}

    for unit in included_units:
        task_id = str(unit["task_id"])
        groups = unit["groups"]
        for store in (by_task_primary, by_task_secondary, by_task_tokens, by_task_out_tokens, by_task_cost, by_task_elapsed):
            store.setdefault(task_id, {})

        for gid, gdata in groups.items():
            by_task_primary[task_id].setdefault(gid, []).append(float(gdata["primary_objective_score"]))
            by_task_tokens[task_id].setdefault(gid, []).append(float(gdata["total_billed_tokens"]))
            by_task_out_tokens[task_id].setdefault(gid, []).append(float(gdata["output_tokens"]))
            by_task_cost[task_id].setdefault(gid, []).append(float(gdata["estimated_cost_usd"]))
            by_task_elapsed[task_id].setdefault(gid, []).append(float(gdata["elapsed_sec"]))
            raw_total_cost_included[gid] += float(gdata["estimated_cost_usd"])
            if gid in blind_group_set:
                by_task_secondary[task_id].setdefault(gid, []).append(float(gdata["secondary_consensus_total"]))

        g_audit = unit["blinding_integrity_guess_audit"]["by_rater"]
        for rater_id, rstat in g_audit.items():
            suite_guess_correct_by_rater[rater_id] = (
                suite_guess_correct_by_rater.get(rater_id, 0) + int(rstat["correct"])
            )
            suite_guess_total_by_rater[rater_id] = (
                suite_guess_total_by_rater.get(rater_id, 0) + int(rstat["total"])
            )

    sorted_tasks = sorted(by_task_primary.keys())
    k_tasks = float(len(sorted_tasks))
    resamples = int(preregistration_lock["bootstrap_resamples"])
    base_seed = int(preregistration_lock["bootstrap_seed"])
    perm_iters = int(preregistration_lock["permutation_iterations"])
    perm_seed = int(preregistration_lock["permutation_seed"])
    conf = float(preregistration_lock["confidence_level"])
    eq_prim = float(preregistration_lock["equivalence_margin_primary"])
    eq_sec = float(preregistration_lock["equivalence_margin_secondary"])

    primary_results: Dict[str, Any] = {}
    secondary_results: Dict[str, Any] = {}

    primary_comparisons = (
        ("G3_minus_G2", "G3", "G2", "primary", None, 0),
        ("G3_minus_G5", "G3", "G5", "mechanism", eq_prim, 1),
        ("G5_minus_G2", "G5", "G2", "checklist_effect", None, 2),
        ("G3_minus_G4", "G3", "G4", "ablation", None, 3),
        ("G3_minus_G0_direct", "G3", "G0_direct", "exploratory_roi_secondary", None, 4),
        ("G3_minus_G0_cot", "G3", "G0_cot", "exploratory_roi_secondary", None, 5),
        ("G3_minus_G1", "G3", "G1", "exploratory_roi_secondary", None, 6),
    )
    for cname, ga, gb, role, eq_p, offset in primary_comparisons:
        if ga not in obj_group_set or gb not in obj_group_set:
            continue
        p_diffs = [
            (sum(by_task_primary[tid][ga]) / len(by_task_primary[tid][ga]))
            - (sum(by_task_primary[tid][gb]) / len(by_task_primary[tid][gb]))
            for tid in sorted_tasks
        ]
        p_stat = _task_cluster_bootstrap_stats(
            p_diffs, resamples=resamples, seed=base_seed + offset * 10, confidence_level=conf, equivalence_margin=eq_p
        )
        p_stat["comparison_role"] = role
        primary_results[cname] = p_stat

    secondary_comparisons = (
        ("G3_minus_G2", "G3", "G2", "primary", None, 0),
        ("G3_minus_G5", "G3", "G5", "mechanism", eq_sec, 1),
        ("G5_minus_G2", "G5", "G2", "checklist_effect", None, 2),
        ("G3_minus_G4", "G3", "G4", "ablation", None, 3),
    )
    for cname, ga, gb, role, eq_s, offset in secondary_comparisons:
        if ga not in blind_group_set or gb not in blind_group_set:
            continue
        s_diffs = [
            (sum(by_task_secondary[tid][ga]) / len(by_task_secondary[tid][ga]))
            - (sum(by_task_secondary[tid][gb]) / len(by_task_secondary[tid][gb]))
            for tid in sorted_tasks
        ]
        s_stat = _task_cluster_bootstrap_stats(
            s_diffs, resamples=resamples, seed=base_seed + offset * 10 + 1, confidence_level=conf, equivalence_margin=eq_s
        )
        s_stat["comparison_role"] = role
        secondary_results[cname] = s_stat

    # C5-FIX-04 & C5-FIX-03: Task-equal weighted ROI/OPT + UNROUNDED 2D Pareto frontiers
    unrounded_profiles: Dict[str, Dict[str, float]] = {}
    display_profiles: Dict[str, Dict[str, Any]] = {}
    for g in locked_obj_groups:
        mean_obj = sum(sum(by_task_primary[tid][g]) / len(by_task_primary[tid][g]) for tid in sorted_tasks) / k_tasks
        mean_tok = sum(sum(by_task_tokens[tid][g]) / len(by_task_tokens[tid][g]) for tid in sorted_tasks) / k_tasks
        mean_out = sum(sum(by_task_out_tokens[tid][g]) / len(by_task_out_tokens[tid][g]) for tid in sorted_tasks) / k_tasks
        mean_cost = sum(sum(by_task_cost[tid][g]) / len(by_task_cost[tid][g]) for tid in sorted_tasks) / k_tasks
        mean_elap = sum(sum(by_task_elapsed[tid][g]) / len(by_task_elapsed[tid][g]) for tid in sorted_tasks) / k_tasks
        opt_val = 1000.0 * mean_obj / mean_tok

        mean_sec: Optional[float] = None
        qpt_val: Optional[float] = None
        if g in blind_group_set:
            mean_sec = sum(sum(by_task_secondary[tid][g]) / len(by_task_secondary[tid][g]) for tid in sorted_tasks) / k_tasks
            qpt_val = 1000.0 * mean_sec / mean_out

        unrounded_profiles[g] = {
            "mean_objective_accuracy": mean_obj,
            "mean_total_tokens": mean_tok,
            "mean_cost_usd": mean_cost,
            "mean_elapsed_sec": mean_elap,
        }
        display_profiles[g] = {
            "weighting": "task_equal_weighted",
            "mean_objective_accuracy": round(mean_obj, 6),
            "mean_secondary_rubric": round(mean_sec, 4) if mean_sec is not None else None,
            "opt_primary": round(opt_val, 6),
            "qpt_auxiliary": round(qpt_val, 4) if qpt_val is not None else None,
            "mean_total_tokens": round(mean_tok, 2),
            "mean_cost_usd": round(mean_cost, 8),
            "mean_elapsed_sec": round(mean_elap, 4),
            "raw_total_cost_usd_included": round(raw_total_cost_included[g], 8),
            "raw_total_cost_usd_all_submitted": round(raw_total_cost_all_submitted[g], 8),
        }

    two_d_pareto_frontiers = {
        "accuracy_vs_cost_usd_2d": compute_pareto_frontier(
            unrounded_profiles, "mean_objective_accuracy", "mean_cost_usd"
        ),
        "accuracy_vs_total_tokens_2d": compute_pareto_frontier(
            unrounded_profiles, "mean_objective_accuracy", "mean_total_tokens"
        ),
        "accuracy_vs_elapsed_sec_2d": compute_pareto_frontier(
            unrounded_profiles, "mean_objective_accuracy", "mean_elapsed_sec"
        ),
    }

    # Operational Wilson 95% CI + Formal within-packet permutation test (>= 10,000 iterations)
    suite_guess_by_rater: Dict[str, Any] = {}
    tot_c = 0
    tot_n = 0
    for rid in sorted(suite_guess_total_by_rater.keys()):
        c = suite_guess_correct_by_rater[rid]
        n = suite_guess_total_by_rater[rid]
        tot_c += c
        tot_n += n
        suite_guess_by_rater[rid] = _evaluate_guess_accuracy(c, n, num_groups=len(blind_group_set))
    suite_guess_overall = _evaluate_guess_accuracy(tot_c, tot_n, num_groups=len(blind_group_set))

    perm_test_report = run_within_packet_permutation_test(
        included_units, n_permutations=perm_iters, seed=perm_seed
    )

    return {
        "profile_id": preregistration_lock["profile_id"],
        "task_count": len(sorted_tasks),
        "total_units_submitted": len(unblinded_units),
        "included_unit_count": len(included_units),
        "pre_exclusion_eval_records": total_pre_exclusion_eval_records,
        "included_eval_records": tot_n,
        "aggregation_unit": "task_equal_weighted_mean_difference",
        "evaluation_tiers": {
            "objective_groups": locked_obj_groups,
            "blinded_subjective_groups": locked_blind_groups,
            "unblinded_baseline_groups": sorted(unblinded_only_set),
        },
        "preregistration_lock_sha256": preregistration_lock["preregistration_lock_sha256"],
        "pre_unblind_lock_sha256": pre_unblind_lock["lock_sha256"],
        "exclusion_audit": {
            "excluded_task_ids": sorted(actually_excluded_tasks),
            "excluded_units": sorted(actually_excluded_units),
            "excluded_unit_count": len(actually_excluded_units),
            "included_task_ids": sorted_tasks,
        },
        "blinding_integrity_guess_audit": {
            "operational_wilson_95ci": {
                "overall": suite_guess_overall,
                "by_rater": suite_guess_by_rater,
            },
            "formal_within_packet_permutation_test": perm_test_report,
        },
        "primary_outcome": {
            "metric": "objective_accuracy",
            "sesoi": float(preregistration_lock["sesoi_primary_objective"]),
            "comparisons": primary_results,
        },
        "secondary_outcome": {
            "metric": "five_axis_100pt_rubric_blinded_4groups",
            "sesoi": float(preregistration_lock["sesoi_secondary_rubric"]),
            "comparisons": secondary_results,
        },
        "roi_and_pareto": {
            "weighting_scheme": "task_equal_weighted",
            "group_profiles": display_profiles,
            "unrounded_group_profiles": unrounded_profiles,
            "two_dimensional_pareto_frontiers": two_d_pareto_frontiers,
        },
    }
