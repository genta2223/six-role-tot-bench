"""Token budget, cost/latency accounting, and Plan A production completeness auditor (Commit 6).

Enforces C5-FIX-01, C5-FIX-03, and C5-FIX-04:
1. Fixed production profile PLAN_A_PILOT_V1:
   - 12 tasks x 5 replications = 60 units x 7 groups = 420 resource records.
   - Default require_unmatched_baselines=True (4-group-only PASS is disabled).
   - Duplicate (task_id, replication_id, group_id) and missing replication_id rejected.
2. Logical generation turn enforcement:
   - G0_direct, G0_cot, G1 MUST have logical_turns == 1.
   - G2..G5 MUST have logical_turns == 4.
   - Transport retries tracked separately in network_retry_count (api_calls == logical_turns + network_retry_count).
3. Billing token accounting mode (prevents double-counting input+output+reasoning):
   - billing_token_accounting_mode in {'reasoning_included_in_output', 'reasoning_billed_separately'}
   - invoice_reconciled: bool explicitly separated from estimated_cost_usd.
   - Unobservable reasoning_tokens=null emits explicit caveat (never assumed zero billing).
4. Strict finite checks (math.isfinite) and accounting inequalities across all 420 records.

Scientific Guards:
- AST assert == 0
- No missing value imputation
- Selective regeneration forbidden
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


MATCHED_GROUPS: Tuple[str, ...] = ("G2", "G3", "G4", "G5")
UNMATCHED_BASELINE_GROUPS: Tuple[str, ...] = ("G0_direct", "G0_cot", "G1")
ALL_SEVEN_GROUPS: Tuple[str, ...] = UNMATCHED_BASELINE_GROUPS + MATCHED_GROUPS

EXPECTED_LOGICAL_TURNS: Dict[str, int] = {
    "G0_direct": 1,
    "G0_cot": 1,
    "G1": 1,
    "G2": 4,
    "G3": 4,
    "G4": 4,
    "G5": 4,
}

PLAN_A_PILOT_V1: Dict[str, Any] = {
    "profile_id": "PLAN_A_PILOT_V1",
    "tasks": 12,
    "replications": 5,
    "exact_unit_count": 60,
    "exact_group_count_per_unit": 7,
    "exact_resource_records": 420,
    "objective_groups": ALL_SEVEN_GROUPS,
    "blinded_groups": MATCHED_GROUPS,
    "unmatched_groups": UNMATCHED_BASELINE_GROUPS,
    "expected_logical_turns": EXPECTED_LOGICAL_TURNS,
}

FIXED_METADATA_FIELDS: Tuple[str, ...] = (
    "model_id",
    "reasoning_config",
    "temperature",
    "tool_config",
    "billing_token_accounting_mode",
)
VALID_BILLING_MODES = frozenset(
    {"reasoning_included_in_output", "reasoning_billed_separately"}
)
DEFAULT_DRIFT_THRESHOLD = 0.05

AUDITED_ALWAYS_TOKEN_FIELDS: Tuple[Tuple[str, str], ...] = (
    ("input_tokens", "INPUT_TOKENS_DRIFT_VIOLATION"),
    ("history_reinjection_tokens", "HISTORY_REINJECTION_TOKENS_DRIFT_VIOLATION"),
    ("output_tokens", "TOTAL_OUTPUT_DRIFT_VIOLATION"),
    ("internal_deliberation_tokens", "INTERNAL_DELIBERATION_DRIFT_VIOLATION"),
    ("final_answer_tokens", "FINAL_ANSWER_DRIFT_VIOLATION"),
)


class TokenBudgetError(ValueError):
    """Raised when required token/cost/latency/metadata fields are missing, invalid, or mismatched."""


class BudgetConditionMismatchError(TokenBudgetError):
    """Raised when fixed experimental conditions differ across groups."""


class TokenAccountingInconsistencyError(TokenBudgetError):
    """Raised when token breakdown violates accounting inequalities or billing mode rules."""


class DuplicateBudgetRecordError(TokenBudgetError):
    """Raised when duplicate (task_id, replication_id, group_id) records are submitted."""


class LogicalTurnsViolationError(TokenBudgetError):
    """Raised when a group violates its fixed logical_turns or api_calls accounting."""


def _require_int(
    record: Mapping[str, Any],
    key: str,
    context: str,
    allow_zero: bool = False,
) -> int:
    if key not in record or record[key] is None:
        raise TokenBudgetError(f"Missing required metric '{key}' in {context} (imputation forbidden).")
    val = record[key]
    if isinstance(val, bool) or not isinstance(val, int):
        raise TokenBudgetError(f"Metric '{key}' in {context} must be an integer, got: {val!r}")
    if allow_zero:
        if val < 0:
            raise TokenBudgetError(f"Metric '{key}' in {context} must be >= 0, got: {val}")
    else:
        if val <= 0:
            raise TokenBudgetError(f"Metric '{key}' in {context} must be > 0, got: {val}")
    return val


def _require_float(
    record: Mapping[str, Any],
    key: str,
    context: str,
    allow_zero: bool = False,
) -> float:
    if key not in record or record[key] is None:
        raise TokenBudgetError(f"Missing required metric '{key}' in {context} (imputation forbidden).")
    val = record[key]
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TokenBudgetError(f"Metric '{key}' in {context} must be numeric, got: {val!r}")
    fval = float(val)
    if not math.isfinite(fval):
        raise TokenBudgetError(f"Metric '{key}' in {context} must be finite, got: {val!r}")
    if allow_zero:
        if fval < 0.0:
            raise TokenBudgetError(f"Metric '{key}' in {context} must be >= 0.0, got: {fval}")
    else:
        if fval <= 0.0:
            raise TokenBudgetError(f"Metric '{key}' in {context} must be > 0.0, got: {fval}")
    return fval


def _require_bool(record: Mapping[str, Any], key: str, context: str) -> bool:
    if key not in record or not isinstance(record[key], bool):
        raise TokenBudgetError(f"Metric '{key}' in {context} must be a boolean.")
    return bool(record[key])


def _require_optional_nonneg_int(
    record: Mapping[str, Any],
    key: str,
    context: str,
) -> Optional[int]:
    if key not in record:
        raise TokenBudgetError(
            f"Field '{key}' must be explicitly present (int or null) in {context} (imputation forbidden)."
        )
    val = record[key]
    if val is None:
        return None
    if isinstance(val, bool) or not isinstance(val, int) or val < 0:
        raise TokenBudgetError(f"Metric '{key}' in {context} must be None or integer >= 0, got: {val!r}")
    return val


def _require_fixed_metadata(record: Mapping[str, Any], context: str) -> Dict[str, Any]:
    meta: Dict[str, Any] = {}
    for field_name in FIXED_METADATA_FIELDS:
        if field_name not in record or record[field_name] is None:
            raise TokenBudgetError(
                f"Missing required fixed condition metadata '{field_name}' in {context}."
            )
        val = record[field_name]
        if field_name == "model_id":
            if not isinstance(val, str) or not val.strip():
                raise TokenBudgetError(f"'model_id' in {context} must be a non-empty string.")
        elif field_name == "temperature":
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
                raise TokenBudgetError(f"'temperature' in {context} must be finite numeric, got: {val!r}")
        elif field_name == "billing_token_accounting_mode":
            if val not in VALID_BILLING_MODES:
                raise TokenBudgetError(
                    f"Invalid billing_token_accounting_mode in {context}: {val!r} "
                    f"(must be one of {sorted(VALID_BILLING_MODES)})."
                )
        meta[field_name] = val
    return meta


def validate_group_budget_record(
    record: Mapping[str, Any],
    context: str,
    group_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate all mandatory fields (tokens, turns, retries, billing mode, cost, latency, metadata)."""
    if not isinstance(record, Mapping):
        raise TokenBudgetError(f"Budget record for {context} must be a mapping.")

    input_tokens = _require_int(record, "input_tokens", context, allow_zero=False)
    history_reinjection_tokens = _require_int(
        record, "history_reinjection_tokens", context, allow_zero=True
    )
    output_tokens = _require_int(record, "output_tokens", context, allow_zero=False)
    reasoning_tokens = _require_optional_nonneg_int(record, "reasoning_tokens", context)
    internal_deliberation_tokens = _require_int(
        record, "internal_deliberation_tokens", context, allow_zero=True
    )
    final_answer_tokens = _require_int(record, "final_answer_tokens", context, allow_zero=False)
    logical_turns = _require_int(record, "logical_turns", context, allow_zero=False)
    network_retry_count = _require_int(record, "network_retry_count", context, allow_zero=True)
    api_calls = _require_int(record, "api_calls", context, allow_zero=False)
    estimated_cost_usd = _require_float(record, "estimated_cost_usd", context, allow_zero=True)
    invoice_reconciled = _require_bool(record, "invoice_reconciled", context)
    elapsed_sec = _require_float(record, "elapsed_sec", context, allow_zero=False)
    fixed_meta = _require_fixed_metadata(record, context)
    model_revision = record.get("model_revision")
    if model_revision is not None:
        if not isinstance(model_revision, str) or not model_revision.strip():
            raise TokenBudgetError(f"'model_revision' in {context} must be a non-empty string.")
        fixed_meta["model_revision"] = model_revision
    billing_mode = fixed_meta["billing_token_accounting_mode"]

    # Enforce fixed logical_turns per group and exact api_calls == logical_turns + network_retry_count
    if group_id is not None and group_id in EXPECTED_LOGICAL_TURNS:
        expected_turns = EXPECTED_LOGICAL_TURNS[group_id]
        if logical_turns != expected_turns:
            raise LogicalTurnsViolationError(
                f"Logical turns violation in {context}: group '{group_id}' requires "
                f"logical_turns == {expected_turns}, got {logical_turns}."
            )
    if api_calls != logical_turns + network_retry_count:
        raise LogicalTurnsViolationError(
            f"API call accounting mismatch in {context}: api_calls ({api_calls}) != "
            f"logical_turns ({logical_turns}) + network_retry_count ({network_retry_count})."
        )

    # Token subset inequalities
    if internal_deliberation_tokens + final_answer_tokens > output_tokens:
        raise TokenAccountingInconsistencyError(
            f"Accounting inconsistency in {context}: "
            f"internal_deliberation_tokens ({internal_deliberation_tokens}) + "
            f"final_answer_tokens ({final_answer_tokens}) > output_tokens ({output_tokens})."
        )
    if history_reinjection_tokens > input_tokens:
        raise TokenAccountingInconsistencyError(
            f"Accounting inconsistency in {context}: "
            f"history_reinjection_tokens ({history_reinjection_tokens}) > input_tokens ({input_tokens})."
        )

    # Billing token accounting mode (prevents double counting input + output + reasoning)
    provider_total_raw = record.get("provider_reported_total_billed_tokens")
    provider_reported_total: Optional[int] = None
    if provider_total_raw is not None:
        provider_reported_total = _require_int(
            record, "provider_reported_total_billed_tokens", context, allow_zero=False
        )

    formal_opt_available = True
    formal_token_pareto_available = True
    computed_total_billed: Optional[int]

    if billing_mode == "reasoning_included_in_output":
        if reasoning_tokens is not None and reasoning_tokens > output_tokens:
            raise TokenAccountingInconsistencyError(
                f"Accounting inconsistency in {context}: reasoning_tokens ({reasoning_tokens}) > "
                f"output_tokens ({output_tokens}) under mode 'reasoning_included_in_output'."
            )
        computed_total_billed = input_tokens + output_tokens
        if provider_reported_total is not None and provider_reported_total != computed_total_billed:
            raise TokenAccountingInconsistencyError(
                f"provider_reported_total_billed_tokens contradiction in {context}: "
                f"provider={provider_reported_total}, expected={computed_total_billed}."
            )
    else:
        if reasoning_tokens is not None:
            computed_total_billed = input_tokens + output_tokens + reasoning_tokens
            if provider_reported_total is not None and provider_reported_total != computed_total_billed:
                raise TokenAccountingInconsistencyError(
                    f"provider_reported_total_billed_tokens contradiction in {context}: "
                    f"provider={provider_reported_total}, expected={computed_total_billed}."
                )
        elif provider_reported_total is not None:
            if provider_reported_total < input_tokens + output_tokens:
                raise TokenAccountingInconsistencyError(
                    f"provider_reported_total_billed_tokens ({provider_reported_total}) < "
                    f"input_tokens + output_tokens ({input_tokens + output_tokens}) in {context}."
                )
            computed_total_billed = provider_reported_total
        else:
            # C6-B05: No fallback to input + output + 0 when reasoning is billed separately and unobservable
            computed_total_billed = None
            formal_opt_available = False
            formal_token_pareto_available = False

    if "total_billed_tokens" in record and record["total_billed_tokens"] is not None:
        supplied_total = _require_int(record, "total_billed_tokens", context, allow_zero=False)
        if computed_total_billed is None:
            raise TokenAccountingInconsistencyError(
                f"total_billed_tokens ({supplied_total}) cannot be asserted in {context} when "
                "billing_token_accounting_mode='reasoning_billed_separately' and "
                "reasoning_tokens is None without provider_reported_total_billed_tokens."
            )
        if supplied_total < output_tokens or supplied_total != computed_total_billed:
            raise TokenAccountingInconsistencyError(
                f"total_billed_tokens contradiction in {context}: supplied={supplied_total}, "
                f"expected={computed_total_billed} under billing_mode='{billing_mode}'."
            )

    return {
        "input_tokens": input_tokens,
        "history_reinjection_tokens": history_reinjection_tokens,
        "output_tokens": output_tokens,
        "reasoning_tokens": reasoning_tokens,
        "internal_deliberation_tokens": internal_deliberation_tokens,
        "final_answer_tokens": final_answer_tokens,
        "total_billed_tokens": computed_total_billed,
        "provider_reported_total_billed_tokens": provider_reported_total,
        "formal_opt_available": formal_opt_available,
        "formal_token_pareto_available": formal_token_pareto_available,
        "logical_turns": logical_turns,
        "network_retry_count": network_retry_count,
        "api_calls": api_calls,
        "estimated_cost_usd": estimated_cost_usd,
        "display_estimated_cost_usd": round(estimated_cost_usd, 8),
        "invoice_reconciled": invoice_reconciled,
        "elapsed_sec": elapsed_sec,
        "display_elapsed_sec": round(elapsed_sec, 4),
        "billing_token_accounting_mode": billing_mode,
        "model_id": fixed_meta["model_id"],
        "model_revision": model_revision,
        "reasoning_config": fixed_meta["reasoning_config"],
        "temperature": fixed_meta["temperature"],
        "tool_config": fixed_meta["tool_config"],
        "reasoning_billing_caveat": (
            "reasoning_tokens is unobservable (null); do NOT assume zero reasoning billing."
            if reasoning_tokens is None
            else None
        ),
        "fixed_metadata": fixed_meta,
    }


def compute_relative_diff(a: int, b: int) -> float:
    if a < 0 or b < 0:
        raise TokenBudgetError(f"Values must be non-negative integers, got a={a}, b={b}.")
    hi = max(a, b)
    if hi == 0:
        return 0.0
    return abs(b - a) / float(hi)


def compute_spread_relative_diff(values: Sequence[int]) -> float:
    if not values or any(v < 0 for v in values):
        raise TokenBudgetError(f"All values must be non-negative integers, got {values!r}.")
    hi = max(values)
    lo = min(values)
    if hi == 0:
        return 0.0
    return (hi - lo) / float(hi)


def audit_task_budget(
    task_id: str,
    group_metrics: Mapping[str, Mapping[str, Any]],
    matched_groups: Sequence[str] = MATCHED_GROUPS,
    unmatched_baselines: Sequence[str] = UNMATCHED_BASELINE_GROUPS,
    require_unmatched_baselines: bool = True,
    drift_threshold: float = DEFAULT_DRIFT_THRESHOLD,
    replication_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Audit strict 5% budget matching on G2..G5 and accounting/turns/metadata on G0_direct/G0_cot/G1.

    Default require_unmatched_baselines=True enforces full 7-group Plan A completeness.
    """
    if not task_id or not isinstance(task_id, str):
        raise TokenBudgetError("task_id must be a non-empty string.")
    if not replication_id or not isinstance(replication_id, str):
        raise TokenBudgetError(f"Missing replication_id for task '{task_id}' (imputation forbidden).")
    if drift_threshold <= 0.0:
        raise TokenBudgetError("drift_threshold must be > 0.")

    allowed_groups = set(matched_groups) | set(unmatched_baselines)
    extra_groups = sorted(set(group_metrics.keys()) - allowed_groups)
    if extra_groups:
        raise TokenBudgetError(f"Unexpected group IDs in ({task_id}, {replication_id}): {extra_groups}.")

    validated_matched: Dict[str, Dict[str, Any]] = {}
    for gid in matched_groups:
        if gid not in group_metrics:
            raise TokenBudgetError(
                f"Missing matched group '{gid}' in ({task_id}, {replication_id}) (imputation forbidden)."
            )
        validated_matched[gid] = validate_group_budget_record(
            group_metrics[gid], context=f"{task_id}.{replication_id}.{gid}", group_id=gid
        )

    validated_baselines: Dict[str, Dict[str, Any]] = {}
    for gid in unmatched_baselines:
        if gid in group_metrics:
            validated_baselines[gid] = validate_group_budget_record(
                group_metrics[gid], context=f"{task_id}.{replication_id}.{gid}", group_id=gid
            )
        elif require_unmatched_baselines:
            raise TokenBudgetError(
                f"Missing unmatched efficiency baseline '{gid}' in ({task_id}, {replication_id}) (imputation forbidden)."
            )

    ref_group = matched_groups[0]
    ref_meta = validated_matched[ref_group]["fixed_metadata"]
    for gid, rec in list(validated_matched.items())[1:] + list(validated_baselines.items()):
        cur_meta = rec["fixed_metadata"]
        if cur_meta != ref_meta:
            raise BudgetConditionMismatchError(
                f"Fixed condition mismatch in ({task_id}, {replication_id}) between "
                f"{ref_group}={ref_meta} and {gid}={cur_meta}."
            )

    violation_flags: List[str] = []

    # Exact API call count equality ONLY on matched_groups (G2..G5)
    api_calls_by_group = {g: validated_matched[g]["api_calls"] for g in matched_groups}
    api_calls_exact_match = len(set(api_calls_by_group.values())) == 1
    if not api_calls_exact_match:
        violation_flags.append("API_CALL_COUNT_MISMATCH")

    # Full-field token drift audit (<= 5%) ONLY on matched_groups (G2..G5)
    separated_audit: Dict[str, Dict[str, Any]] = {}
    for field_name, flag_name in AUDITED_ALWAYS_TOKEN_FIELDS:
        vals = [validated_matched[g][field_name] for g in matched_groups]
        spread = compute_spread_relative_diff(vals)
        field_pass = spread <= drift_threshold
        if not field_pass:
            violation_flags.append(flag_name)
        separated_audit[field_name] = {
            "by_group": {g: validated_matched[g][field_name] for g in matched_groups},
            "spread_rel_diff": round(spread, 6),
            "status": "PASS" if field_pass else "FAIL",
        }

    reasoning_vals = [validated_matched[g]["reasoning_tokens"] for g in matched_groups]
    all_reasoning_null = all(v is None for v in reasoning_vals)
    all_reasoning_present = all(v is not None for v in reasoning_vals)

    if all_reasoning_present:
        int_reasoning = [int(v) for v in reasoning_vals if v is not None]
        r_spread = compute_spread_relative_diff(int_reasoning)
        r_pass = r_spread <= drift_threshold
        if not r_pass:
            violation_flags.append("REASONING_TOKENS_DRIFT_VIOLATION")
        separated_audit["reasoning_tokens"] = {
            "by_group": {g: validated_matched[g]["reasoning_tokens"] for g in matched_groups},
            "spread_rel_diff": round(r_spread, 6),
            "status": "PASS" if r_pass else "FAIL",
        }
    elif all_reasoning_null:
        separated_audit["reasoning_tokens"] = {
            "by_group": {g: None for g in matched_groups},
            "spread_rel_diff": None,
            "status": "UNOBSERVABLE",
            "caveat": "reasoning_tokens is unobservable (null); do NOT assume zero reasoning billing.",
        }
    else:
        violation_flags.append("REASONING_TOKENS_OBSERVABILITY_MISMATCH")
        separated_audit["reasoning_tokens"] = {
            "by_group": {g: validated_matched[g]["reasoning_tokens"] for g in matched_groups},
            "spread_rel_diff": None,
            "status": "FAIL",
        }

    passed = len(violation_flags) == 0
    status = "PASS" if passed else "FAIL"
    if not passed:
        claim_scope = "BUDGET_AUDIT_FAILED"
    elif all_reasoning_present:
        claim_scope = "Compute-Matched-Eligible"
    else:
        claim_scope = "Token-Budget-Matched-Only"

    all_accounting: Dict[str, Dict[str, Any]] = {}
    unit_formal_opt_available = True
    unit_formal_token_pareto_available = True
    for g, rec in {**validated_baselines, **validated_matched}.items():
        if not rec["formal_opt_available"]:
            unit_formal_opt_available = False
        if not rec["formal_token_pareto_available"]:
            unit_formal_token_pareto_available = False
        all_accounting[g] = {
            "group_role": "unmatched_efficiency_baseline" if g in validated_baselines else "budget_matched",
            "input_tokens": rec["input_tokens"],
            "history_reinjection_tokens": rec["history_reinjection_tokens"],
            "output_tokens": rec["output_tokens"],
            "reasoning_tokens": rec["reasoning_tokens"],
            "internal_deliberation_tokens": rec["internal_deliberation_tokens"],
            "final_answer_tokens": rec["final_answer_tokens"],
            "total_billed_tokens": rec["total_billed_tokens"],
            "provider_reported_total_billed_tokens": rec["provider_reported_total_billed_tokens"],
            "formal_opt_available": rec["formal_opt_available"],
            "formal_token_pareto_available": rec["formal_token_pareto_available"],
            "logical_turns": rec["logical_turns"],
            "network_retry_count": rec["network_retry_count"],
            "api_calls": rec["api_calls"],
            "estimated_cost_usd": rec["estimated_cost_usd"],
            "display_estimated_cost_usd": rec["display_estimated_cost_usd"],
            "invoice_reconciled": rec["invoice_reconciled"],
            "elapsed_sec": rec["elapsed_sec"],
            "display_elapsed_sec": rec["display_elapsed_sec"],
            "billing_token_accounting_mode": rec["billing_token_accounting_mode"],
            "model_id": rec["model_id"],
            "model_revision": rec["model_revision"],
            "reasoning_config": rec["reasoning_config"],
            "temperature": rec["temperature"],
            "tool_config": rec["tool_config"],
            "reasoning_billing_caveat": rec["reasoning_billing_caveat"],
        }

    return {
        "task_id": task_id,
        "replication_id": replication_id,
        "status": status,
        "budget_drift_flagged": not passed,
        "violation_flags": violation_flags,
        "drift_threshold": drift_threshold,
        "claim_scope": claim_scope,
        "formal_opt_available": unit_formal_opt_available,
        "formal_token_pareto_available": unit_formal_token_pareto_available,
        "audited_matched_groups": list(matched_groups),
        "unmatched_efficiency_baselines": {
            "groups": sorted(validated_baselines.keys()),
            "exempt_from_5pct_and_api_match": True,
            "logical_turns_and_metadata_verified": True,
        },
        "api_calls_audit": {
            "by_group": api_calls_by_group,
            "exact_match": api_calls_exact_match,
            "status": "PASS" if api_calls_exact_match else "FAIL",
        },
        "reasoning_tokens_observable": all_reasoning_present,
        "selective_regeneration_allowed": False,
        "fixed_metadata": ref_meta,
        "separated_audit": separated_audit,
        "accounting": all_accounting,
    }


def audit_suite_budget(
    records: Sequence[Mapping[str, Any]],
    matched_groups: Sequence[str] = MATCHED_GROUPS,
    require_unmatched_baselines: bool = True,
    drift_threshold: float = DEFAULT_DRIFT_THRESHOLD,
    profile_id: Optional[str] = "PLAN_A_PILOT_V1",
    preregistration_lock: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Audit budget balance, suite-wide fixed metadata, and production completeness across a full suite."""
    if not records:
        raise TokenBudgetError("No task records provided for token budget audit.")

    if not math.isfinite(drift_threshold) or drift_threshold <= 0.0:
        raise TokenBudgetError(f"drift_threshold must be finite and > 0, got {drift_threshold!r}.")

    if profile_id == "PLAN_A_PILOT_V1":
        require_unmatched_baselines = True
        matched_groups = PLAN_A_PILOT_V1["blinded_groups"]
        locked_threshold = DEFAULT_DRIFT_THRESHOLD
        if preregistration_lock is not None and "budget_drift_threshold" in preregistration_lock:
            locked_threshold = float(preregistration_lock["budget_drift_threshold"])
        if not math.isclose(drift_threshold, locked_threshold, rel_tol=0.0, abs_tol=1e-12):
            raise TokenBudgetError(
                f"PLAN_A_PILOT_V1 forbids overriding budget_drift_threshold ({locked_threshold}); "
                f"got {drift_threshold}."
            )
    elif profile_id is not None and profile_id not in ("CUSTOM_PLAN_A_REGRESSION",):
        raise TokenBudgetError(f"Unknown production profile_id: {profile_id!r}.")

    per_unit: List[Dict[str, Any]] = []
    seen_unit_keys: set[Tuple[str, str]] = set()
    seen_record_keys: set[Tuple[str, str, str]] = set()
    failed_units = 0
    all_units_reasoning_observable = True
    suite_formal_opt_available = True
    suite_formal_token_pareto_available = True
    suite_ref_meta: Optional[Dict[str, Any]] = None

    totals_by_field: Dict[str, Dict[str, int]] = {
        fname: {g: 0 for g in matched_groups}
        for fname, _ in AUDITED_ALWAYS_TOKEN_FIELDS
    }
    totals_reasoning: Dict[str, int] = {g: 0 for g in matched_groups}
    totals_api_calls: Dict[str, int] = {g: 0 for g in matched_groups}
    totals_cost_usd: Dict[str, float] = {}
    totals_elapsed_sec: Dict[str, float] = {}
    total_resource_records = 0

    for rec in records:
        task_id = rec.get("task_id")
        rep_id = rec.get("replication_id")
        if not task_id or not isinstance(task_id, str):
            raise TokenBudgetError("Every suite record must specify non-empty task_id.")
        if not rep_id or not isinstance(rep_id, str):
            raise TokenBudgetError(f"Missing replication_id for task '{task_id}' (imputation forbidden).")
        unit_key = (task_id, rep_id)
        if unit_key in seen_unit_keys:
            raise DuplicateBudgetRecordError(f"Duplicate budget unit detected: ({task_id}, {rep_id}).")
        seen_unit_keys.add(unit_key)

        groups_payload = rec.get("groups")
        if not isinstance(groups_payload, Mapping):
            raise TokenBudgetError(f"Unit ({task_id}, {rep_id}) missing 'groups' mapping.")
        for gid in groups_payload.keys():
            rkey = (task_id, rep_id, str(gid))
            if rkey in seen_record_keys:
                raise DuplicateBudgetRecordError(f"Duplicate resource record: {rkey}.")
            seen_record_keys.add(rkey)

        unit_res = audit_task_budget(
            task_id=task_id,
            group_metrics=groups_payload,
            matched_groups=matched_groups,
            require_unmatched_baselines=require_unmatched_baselines,
            drift_threshold=drift_threshold,
            replication_id=rep_id,
        )
        # C6-B01: Enforce suite-wide single fixed experimental condition across ALL 60 units
        if suite_ref_meta is None:
            suite_ref_meta = dict(unit_res["fixed_metadata"])
        elif unit_res["fixed_metadata"] != suite_ref_meta:
            raise BudgetConditionMismatchError(
                f"Suite-wide fixed condition mismatch in ({task_id}, {rep_id}): "
                f"expected {suite_ref_meta}, got {unit_res['fixed_metadata']}."
            )

        per_unit.append(unit_res)
        total_resource_records += len(unit_res["accounting"])
        if unit_res["status"] != "PASS":
            failed_units += 1
        if not unit_res["reasoning_tokens_observable"]:
            all_units_reasoning_observable = False
        if not unit_res["formal_opt_available"]:
            suite_formal_opt_available = False
        if not unit_res["formal_token_pareto_available"]:
            suite_formal_token_pareto_available = False
        for g, acc in unit_res["accounting"].items():
            # C6-B05: Preserve unrounded floating-point totals
            totals_cost_usd[g] = totals_cost_usd.get(g, 0.0) + acc["estimated_cost_usd"]
            totals_elapsed_sec[g] = totals_elapsed_sec.get(g, 0.0) + acc["elapsed_sec"]
        for g in matched_groups:
            acc = unit_res["accounting"][g]
            for fname, _ in AUDITED_ALWAYS_TOKEN_FIELDS:
                totals_by_field[fname][g] += acc[fname]
            totals_api_calls[g] += acc["api_calls"]
            if acc["reasoning_tokens"] is not None:
                totals_reasoning[g] += acc["reasoning_tokens"]

    # C6-B01: Exact Cartesian product check against Stage 1 preregistration lock
    if preregistration_lock is not None:
        exp_tasks = preregistration_lock.get("expected_task_ids") or []
        exp_reps = preregistration_lock.get("expected_replication_ids") or []
        exp_groups = preregistration_lock.get("expected_objective_groups") or []
        expected_keys = {
            (str(t), str(r), str(g))
            for t in exp_tasks
            for r in exp_reps
            for g in exp_groups
        }
        if seen_record_keys != expected_keys:
            missing = len(expected_keys - seen_record_keys)
            unexpected = len(seen_record_keys - expected_keys)
            raise TokenBudgetError(
                f"Budget log 420-key Cartesian mismatch against Stage 1 lock: "
                f"missing={missing}, unexpected={unexpected}."
            )

    # Production profile completeness enforcement (PLAN_A_PILOT_V1: 60 units, 7 groups/unit, 420 records)
    if profile_id == "PLAN_A_PILOT_V1":
        if len(per_unit) != PLAN_A_PILOT_V1["exact_unit_count"]:
            raise TokenBudgetError(
                f"PLAN_A_PILOT_V1 requires exact_unit_count={PLAN_A_PILOT_V1['exact_unit_count']}, "
                f"got {len(per_unit)}."
            )
        if total_resource_records != PLAN_A_PILOT_V1["exact_resource_records"]:
            raise TokenBudgetError(
                f"PLAN_A_PILOT_V1 requires exact_resource_records={PLAN_A_PILOT_V1['exact_resource_records']}, "
                f"got {total_resource_records}."
            )

    agg_flags: List[str] = []
    if len(set(totals_api_calls.values())) != 1:
        agg_flags.append("AGGREGATE_API_CALL_COUNT_MISMATCH")

    agg_fields: Dict[str, Any] = {}
    for fname, flag_name in AUDITED_ALWAYS_TOKEN_FIELDS:
        spread = compute_spread_relative_diff(list(totals_by_field[fname].values()))
        if spread > drift_threshold:
            agg_flags.append(f"AGGREGATE_{flag_name}")
        agg_fields[fname] = {
            "by_group": totals_by_field[fname],
            "spread_rel_diff": round(spread, 6),
        }

    if all_units_reasoning_observable:
        r_spread = compute_spread_relative_diff(list(totals_reasoning.values()))
        if r_spread > drift_threshold:
            agg_flags.append("AGGREGATE_REASONING_TOKENS_DRIFT_VIOLATION")
        agg_fields["reasoning_tokens"] = {
            "by_group": totals_reasoning,
            "spread_rel_diff": round(r_spread, 6),
        }
    else:
        agg_fields["reasoning_tokens"] = {
            "by_group": {g: None for g in matched_groups},
            "spread_rel_diff": None,
        }

    overall_pass = failed_units == 0 and len(agg_flags) == 0
    if not overall_pass:
        claim_scope = "BUDGET_AUDIT_FAILED"
    elif all_units_reasoning_observable:
        claim_scope = "Compute-Matched-Eligible"
    else:
        claim_scope = "Token-Budget-Matched-Only"

    return {
        "profile_id": profile_id,
        "overall_status": "PASS" if overall_pass else "FAIL",
        "claim_scope": claim_scope,
        "formal_opt_available": suite_formal_opt_available,
        "formal_token_pareto_available": suite_formal_token_pareto_available,
        "drift_threshold": drift_threshold,
        "selective_regeneration_allowed": False,
        "fixed_metadata": suite_ref_meta,
        "unit_count": len(per_unit),
        "total_resource_records": total_resource_records,
        "failed_units": failed_units,
        "aggregate": {
            "violation_flags": agg_flags,
            "api_calls": totals_api_calls,
            "raw_total_estimated_cost_usd_by_group": dict(sorted(totals_cost_usd.items())),
            "display_total_estimated_cost_usd_by_group": {
                g: round(v, 8) for g, v in sorted(totals_cost_usd.items())
            },
            "raw_total_elapsed_sec_by_group": dict(sorted(totals_elapsed_sec.items())),
            "display_total_elapsed_sec_by_group": {
                g: round(v, 4) for g, v in sorted(totals_elapsed_sec.items())
            },
            **agg_fields,
        },
        "units": per_unit,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Plan A 7-group cost/latency & strict 5% budget matching on G2..G5."
    )
    parser.add_argument("--input", required=True, help="JSON file containing budget unit records.")
    parser.add_argument("--drift-threshold", type=float, default=DEFAULT_DRIFT_THRESHOLD)
    parser.add_argument("--profile-id", default="PLAN_A_PILOT_V1", help="Profile ID (default: PLAN_A_PILOT_V1).")
    parser.add_argument("--prereg-lock", help="Optional Stage 1 preregistration_lock.json for 420-key verification.")
    args = parser.parse_args(argv)

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    records = payload["units"] if isinstance(payload, dict) and "units" in payload else payload
    prereg_lock = json.loads(Path(args.prereg_lock).read_text(encoding="utf-8")) if args.prereg_lock else None
    report = audit_suite_budget(
        records=records,
        require_unmatched_baselines=True,
        drift_threshold=args.drift_threshold,
        profile_id=args.profile_id,
        preregistration_lock=prereg_lock,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
