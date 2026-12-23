"""Token budget, cost/latency accounting, and separated 4-group audit (Commit 5 / Plan A).

Plan A Architecture:
1. Strict 5% full-field drift audit & exact api_calls equality apply ONLY to the
   4 budget-matched groups: G2, G3, G4, G5.
2. G0_direct, G0_cot, and G1 are audited as 'Unmatched Efficiency Baselines':
   they must satisfy token accounting inequalities, fixed condition metadata equality
   (model_id, reasoning_config, temperature, tool_config), and cost/latency logging,
   but are EXEMPT from 5% budget matching and api_calls equality.
3. All 7 groups MUST record actual billed cost ('estimated_cost_usd') and wall-clock
   processing latency ('elapsed_sec') without imputation.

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

FIXED_METADATA_FIELDS: Tuple[str, ...] = (
    "model_id",
    "reasoning_config",
    "temperature",
    "tool_config",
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
    """Raised when token breakdown violates accounting inequalities (e.g., double counting)."""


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
    if math.isnan(fval) or math.isinf(fval):
        raise TokenBudgetError(f"Metric '{key}' in {context} must be finite, got: {val!r}")
    if allow_zero:
        if fval < 0.0:
            raise TokenBudgetError(f"Metric '{key}' in {context} must be >= 0.0, got: {fval}")
    else:
        if fval <= 0.0:
            raise TokenBudgetError(f"Metric '{key}' in {context} must be > 0.0, got: {fval}")
    return fval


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
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise TokenBudgetError(f"'temperature' in {context} must be numeric, got: {val!r}")
        meta[field_name] = val
    return meta


def validate_group_budget_record(record: Mapping[str, Any], context: str) -> Dict[str, Any]:
    """Validate all mandatory fields (tokens, cost, latency, metadata) and accounting inequalities."""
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
    api_calls = _require_int(record, "api_calls", context, allow_zero=False)
    estimated_cost_usd = _require_float(record, "estimated_cost_usd", context, allow_zero=True)
    elapsed_sec = _require_float(record, "elapsed_sec", context, allow_zero=False)
    fixed_meta = _require_fixed_metadata(record, context)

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

    total_billed_tokens = input_tokens + output_tokens + (reasoning_tokens or 0)

    return {
        "input_tokens": input_tokens,
        "history_reinjection_tokens": history_reinjection_tokens,
        "output_tokens": output_tokens,
        "reasoning_tokens": reasoning_tokens,
        "internal_deliberation_tokens": internal_deliberation_tokens,
        "final_answer_tokens": final_answer_tokens,
        "total_billed_tokens": total_billed_tokens,
        "api_calls": api_calls,
        "estimated_cost_usd": round(estimated_cost_usd, 8),
        "elapsed_sec": round(elapsed_sec, 4),
        "fixed_metadata": fixed_meta,
    }


def compute_relative_diff(a: int, b: int) -> float:
    """Compute |b - a| / max(a, b) for non-negative integers (0.0 if both are 0)."""
    if a < 0 or b < 0:
        raise TokenBudgetError(f"Values must be non-negative integers, got a={a}, b={b}.")
    hi = max(a, b)
    if hi == 0:
        return 0.0
    return abs(b - a) / float(hi)


def compute_spread_relative_diff(values: Sequence[int]) -> float:
    """Compute (max - min) / max across non-negative integers (0.0 if all are 0)."""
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
    require_unmatched_baselines: bool = False,
    drift_threshold: float = DEFAULT_DRIFT_THRESHOLD,
    replication_id: str = "rep_01",
) -> Dict[str, Any]:
    """Audit strict 5% budget matching on G2..G5 and accounting/metadata-only on G0_direct/G0_cot/G1."""
    if not task_id or not isinstance(task_id, str):
        raise TokenBudgetError("task_id must be a non-empty string.")
    if drift_threshold <= 0.0:
        raise TokenBudgetError("drift_threshold must be > 0.")

    validated_matched: Dict[str, Dict[str, Any]] = {}
    for gid in matched_groups:
        if gid not in group_metrics:
            raise TokenBudgetError(
                f"Missing matched group '{gid}' in ({task_id}, {replication_id}) (imputation forbidden)."
            )
        validated_matched[gid] = validate_group_budget_record(
            group_metrics[gid], context=f"{task_id}.{replication_id}.{gid}"
        )

    validated_baselines: Dict[str, Dict[str, Any]] = {}
    for gid in unmatched_baselines:
        if gid in group_metrics:
            validated_baselines[gid] = validate_group_budget_record(
                group_metrics[gid], context=f"{task_id}.{replication_id}.{gid}"
            )
        elif require_unmatched_baselines:
            raise TokenBudgetError(
                f"Missing unmatched efficiency baseline '{gid}' in ({task_id}, {replication_id}) (imputation forbidden)."
            )

    # Verify fixed experimental metadata match across ALL present groups (matched + baselines)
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

    # 1. Exact API call count equality enforcement ONLY on matched_groups (G2..G5)
    api_calls_by_group = {g: validated_matched[g]["api_calls"] for g in matched_groups}
    api_calls_exact_match = len(set(api_calls_by_group.values())) == 1
    if not api_calls_exact_match:
        violation_flags.append("API_CALL_COUNT_MISMATCH")

    # 2. Full-field token drift audit (<= 5%) ONLY on matched_groups (G2..G5)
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

    # 3. Reasoning tokens audit on matched_groups (G2..G5)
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
        }
    else:
        violation_flags.append("REASONING_TOKENS_OBSERVABILITY_MISMATCH")
        separated_audit["reasoning_tokens"] = {
            "by_group": {g: validated_matched[g]["reasoning_tokens"] for g in matched_groups},
            "spread_rel_diff": None,
            "status": "FAIL",
        }

    # 4. Pairwise G3 vs G2 / G5 / G4 breakdowns
    pairwise: Dict[str, Dict[str, Any]] = {}
    if "G3" in validated_matched:
        for ref in ("G2", "G5", "G4"):
            if ref in validated_matched:
                pair_diffs: Dict[str, Optional[float]] = {}
                pair_violated = validated_matched["G3"]["api_calls"] != validated_matched[ref]["api_calls"]
                for field_name, _ in AUDITED_ALWAYS_TOKEN_FIELDS:
                    d = compute_relative_diff(validated_matched[ref][field_name], validated_matched["G3"][field_name])
                    pair_diffs[f"{field_name}_rel_diff"] = round(d, 6)
                    if d > drift_threshold:
                        pair_violated = True
                r_g3 = validated_matched["G3"]["reasoning_tokens"]
                r_ref = validated_matched[ref]["reasoning_tokens"]
                if r_g3 is not None and r_ref is not None:
                    rd = compute_relative_diff(r_ref, r_g3)
                    pair_diffs["reasoning_tokens_rel_diff"] = round(rd, 6)
                    if rd > drift_threshold:
                        pair_violated = True
                elif r_g3 is None and r_ref is None:
                    pair_diffs["reasoning_tokens_rel_diff"] = None
                else:
                    pair_diffs["reasoning_tokens_rel_diff"] = None
                    pair_violated = True
                pairwise[f"G3_vs_{ref}"] = {
                    **pair_diffs,
                    "api_calls_match": validated_matched["G3"]["api_calls"] == validated_matched[ref]["api_calls"],
                    "status": "PASS" if not pair_violated else "FAIL",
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
    for g, rec in {**validated_baselines, **validated_matched}.items():
        all_accounting[g] = {
            "group_role": "unmatched_efficiency_baseline" if g in validated_baselines else "budget_matched",
            "input_tokens": rec["input_tokens"],
            "history_reinjection_tokens": rec["history_reinjection_tokens"],
            "output_tokens": rec["output_tokens"],
            "reasoning_tokens": rec["reasoning_tokens"],
            "internal_deliberation_tokens": rec["internal_deliberation_tokens"],
            "final_answer_tokens": rec["final_answer_tokens"],
            "total_billed_tokens": rec["total_billed_tokens"],
            "api_calls": rec["api_calls"],
            "estimated_cost_usd": rec["estimated_cost_usd"],
            "elapsed_sec": rec["elapsed_sec"],
        }

    return {
        "task_id": task_id,
        "replication_id": replication_id,
        "status": status,
        "budget_drift_flagged": not passed,
        "violation_flags": violation_flags,
        "drift_threshold": drift_threshold,
        "claim_scope": claim_scope,
        "audited_matched_groups": list(matched_groups),
        "unmatched_efficiency_baselines": {
            "groups": sorted(validated_baselines.keys()),
            "exempt_from_5pct_and_api_match": True,
            "accounting_and_metadata_verified": True,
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
        "pairwise": pairwise,
        "accounting": all_accounting,
    }


def audit_suite_budget(
    records: Sequence[Mapping[str, Any]],
    matched_groups: Sequence[str] = MATCHED_GROUPS,
    require_unmatched_baselines: bool = False,
    drift_threshold: float = DEFAULT_DRIFT_THRESHOLD,
) -> Dict[str, Any]:
    """Audit budget balance across a full suite of (task_id, replication_id) runs."""
    if not records:
        raise TokenBudgetError("No task records provided for token budget audit.")

    per_unit: List[Dict[str, Any]] = []
    failed_units = 0
    all_units_reasoning_observable = True

    totals_by_field: Dict[str, Dict[str, int]] = {
        fname: {g: 0 for g in matched_groups}
        for fname, _ in AUDITED_ALWAYS_TOKEN_FIELDS
    }
    totals_reasoning: Dict[str, int] = {g: 0 for g in matched_groups}
    totals_api_calls: Dict[str, int] = {g: 0 for g in matched_groups}
    totals_cost_usd: Dict[str, float] = {}
    totals_elapsed_sec: Dict[str, float] = {}

    for rec in records:
        task_id = rec.get("task_id")
        rep_id = str(rec.get("replication_id", "rep_01"))
        groups_payload = rec.get("groups") if "groups" in rec else rec
        unit_res = audit_task_budget(
            task_id=str(task_id) if task_id is not None else "",
            group_metrics=groups_payload,
            matched_groups=matched_groups,
            require_unmatched_baselines=require_unmatched_baselines,
            drift_threshold=drift_threshold,
            replication_id=rep_id,
        )
        per_unit.append(unit_res)
        if unit_res["status"] != "PASS":
            failed_units += 1
        if not unit_res["reasoning_tokens_observable"]:
            all_units_reasoning_observable = False
        for g, acc in unit_res["accounting"].items():
            totals_cost_usd[g] = round(totals_cost_usd.get(g, 0.0) + acc["estimated_cost_usd"], 8)
            totals_elapsed_sec[g] = round(totals_elapsed_sec.get(g, 0.0) + acc["elapsed_sec"], 4)
        for g in matched_groups:
            acc = unit_res["accounting"][g]
            for fname, _ in AUDITED_ALWAYS_TOKEN_FIELDS:
                totals_by_field[fname][g] += acc[fname]
            totals_api_calls[g] += acc["api_calls"]
            if acc["reasoning_tokens"] is not None:
                totals_reasoning[g] += acc["reasoning_tokens"]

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
        "overall_status": "PASS" if overall_pass else "FAIL",
        "claim_scope": claim_scope,
        "drift_threshold": drift_threshold,
        "selective_regeneration_allowed": False,
        "unit_count": len(per_unit),
        "failed_units": failed_units,
        "aggregate": {
            "violation_flags": agg_flags,
            "api_calls": totals_api_calls,
            "estimated_cost_usd_by_group": dict(sorted(totals_cost_usd.items())),
            "elapsed_sec_by_group": dict(sorted(totals_elapsed_sec.items())),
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
    parser.add_argument("--require-baselines", action="store_true")
    args = parser.parse_args(argv)

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    records = payload["units"] if isinstance(payload, dict) and "units" in payload else payload
    report = audit_suite_budget(
        records=records,
        require_unmatched_baselines=args.require_baselines,
        drift_threshold=args.drift_threshold,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
