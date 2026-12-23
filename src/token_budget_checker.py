"""Token budget, full-compute accounting, and separated deliberation/final-answer auditor (Cycle 0R2 / BLOCKER-01).

Responsibilities:
1. Require full multi-turn accounting fields without imputation:
   - input_tokens, history_reinjection_tokens, output_tokens, reasoning_tokens (nullable),
     internal_deliberation_tokens, final_answer_tokens, api_calls
   - fixed condition metadata: model_id, reasoning_config, temperature, tool_config
2. Enforce internal accounting consistency (prevent double-counting / impossible breakdowns):
   - internal_deliberation_tokens + final_answer_tokens <= output_tokens
   - history_reinjection_tokens <= input_tokens
   - no negative counts
3. Enforce exact api_calls equality across matched groups (even 1 call difference -> FAIL).
4. Audit ALL token fields at <= 5% relative spread across matched groups (G2..G5):
   - input_tokens, history_reinjection_tokens, output_tokens,
     internal_deliberation_tokens, final_answer_tokens, and reasoning_tokens (when non-null).
5. Automatically classify claim_scope:
   - Compute-Matched-Eligible ONLY if PASS across ALL fields + exact api_calls + non-null reasoning_tokens
   - Token-Budget-Matched-Only if PASS across all observable fields + exact api_calls, with null reasoning_tokens
   - BUDGET_AUDIT_FAILED on any violation (status == "FAIL")

Scientific Guards:
- AST assert == 0
- No missing value imputation
- Selective regeneration forbidden
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


MATCHED_GROUPS: Tuple[str, ...] = ("G2", "G3", "G4", "G5")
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
    """Raised when required token/metadata fields are missing, invalid, or mismatched."""


class BudgetConditionMismatchError(TokenBudgetError):
    """Raised when fixed experimental conditions differ across matched groups."""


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
    """Validate all mandatory MUST-02 / BLOCKER-01 fields and accounting consistency."""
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
    fixed_meta = _require_fixed_metadata(record, context)

    # Accounting consistency checks (prevent double counting or impossible subsets)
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

    return {
        "input_tokens": input_tokens,
        "history_reinjection_tokens": history_reinjection_tokens,
        "output_tokens": output_tokens,
        "reasoning_tokens": reasoning_tokens,
        "internal_deliberation_tokens": internal_deliberation_tokens,
        "final_answer_tokens": final_answer_tokens,
        "api_calls": api_calls,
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
    drift_threshold: float = DEFAULT_DRIFT_THRESHOLD,
    replication_id: str = "rep_01",
) -> Dict[str, Any]:
    """Perform full-field compute/token budget audit for a (task_id, replication_id) unit."""
    if not task_id or not isinstance(task_id, str):
        raise TokenBudgetError("task_id must be a non-empty string.")
    if drift_threshold <= 0.0:
        raise TokenBudgetError("drift_threshold must be > 0.")

    validated: Dict[str, Dict[str, Any]] = {}
    for gid in matched_groups:
        if gid not in group_metrics:
            raise TokenBudgetError(
                f"Missing matched group '{gid}' in ({task_id}, {replication_id}) (imputation forbidden)."
            )
        validated[gid] = validate_group_budget_record(
            group_metrics[gid], context=f"{task_id}.{replication_id}.{gid}"
        )

    # Verify fixed experimental metadata match across all matched groups
    ref_group = matched_groups[0]
    ref_meta = validated[ref_group]["fixed_metadata"]
    for gid in matched_groups[1:]:
        cur_meta = validated[gid]["fixed_metadata"]
        if cur_meta != ref_meta:
            raise BudgetConditionMismatchError(
                f"Fixed condition mismatch in ({task_id}, {replication_id}) between "
                f"{ref_group}={ref_meta} and {gid}={cur_meta}."
            )

    violation_flags: List[str] = []

    # 1. Exact API call count equality enforcement
    api_calls_by_group = {g: validated[g]["api_calls"] for g in matched_groups}
    api_calls_exact_match = len(set(api_calls_by_group.values())) == 1
    if not api_calls_exact_match:
        violation_flags.append("API_CALL_COUNT_MISMATCH")

    # 2. Full-field token drift audit (<= 5% across ALL fields)
    separated_audit: Dict[str, Dict[str, Any]] = {}
    for field_name, flag_name in AUDITED_ALWAYS_TOKEN_FIELDS:
        vals = [validated[g][field_name] for g in matched_groups]
        spread = compute_spread_relative_diff(vals)
        field_pass = spread <= drift_threshold
        if not field_pass:
            violation_flags.append(flag_name)
        separated_audit[field_name] = {
            "by_group": {g: validated[g][field_name] for g in matched_groups},
            "spread_rel_diff": round(spread, 6),
            "status": "PASS" if field_pass else "FAIL",
        }

    # 3. Reasoning tokens audit (all null -> Token-Budget-Matched-Only; mixed -> FAIL; all int -> 5% check)
    reasoning_vals = [validated[g]["reasoning_tokens"] for g in matched_groups]
    all_reasoning_null = all(v is None for v in reasoning_vals)
    all_reasoning_present = all(v is not None for v in reasoning_vals)

    if all_reasoning_present:
        int_reasoning = [int(v) for v in reasoning_vals if v is not None]
        r_spread = compute_spread_relative_diff(int_reasoning)
        r_pass = r_spread <= drift_threshold
        if not r_pass:
            violation_flags.append("REASONING_TOKENS_DRIFT_VIOLATION")
        separated_audit["reasoning_tokens"] = {
            "by_group": {g: validated[g]["reasoning_tokens"] for g in matched_groups},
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
            "by_group": {g: validated[g]["reasoning_tokens"] for g in matched_groups},
            "spread_rel_diff": None,
            "status": "FAIL",
        }

    # 4. Pairwise G3 vs G2 / G5 / G4 breakdowns when present
    pairwise: Dict[str, Dict[str, Any]] = {}
    if "G3" in validated:
        for ref in ("G2", "G5", "G4"):
            if ref in validated:
                pair_diffs: Dict[str, Optional[float]] = {}
                pair_violated = validated["G3"]["api_calls"] != validated[ref]["api_calls"]
                for field_name, _ in AUDITED_ALWAYS_TOKEN_FIELDS:
                    d = compute_relative_diff(validated[ref][field_name], validated["G3"][field_name])
                    pair_diffs[f"{field_name}_rel_diff"] = round(d, 6)
                    if d > drift_threshold:
                        pair_violated = True
                r_g3 = validated["G3"]["reasoning_tokens"]
                r_ref = validated[ref]["reasoning_tokens"]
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
                    "api_calls_match": validated["G3"]["api_calls"] == validated[ref]["api_calls"],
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

    return {
        "task_id": task_id,
        "replication_id": replication_id,
        "status": status,
        "budget_drift_flagged": not passed,
        "violation_flags": violation_flags,
        "drift_threshold": drift_threshold,
        "claim_scope": claim_scope,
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
        "accounting": {
            g: {
                "input_tokens": validated[g]["input_tokens"],
                "history_reinjection_tokens": validated[g]["history_reinjection_tokens"],
                "output_tokens": validated[g]["output_tokens"],
                "reasoning_tokens": validated[g]["reasoning_tokens"],
                "internal_deliberation_tokens": validated[g]["internal_deliberation_tokens"],
                "final_answer_tokens": validated[g]["final_answer_tokens"],
                "api_calls": validated[g]["api_calls"],
            }
            for g in matched_groups
        },
    }


def audit_suite_budget(
    records: Sequence[Mapping[str, Any]],
    matched_groups: Sequence[str] = MATCHED_GROUPS,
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

    for rec in records:
        task_id = rec.get("task_id")
        rep_id = str(rec.get("replication_id", "rep_01"))
        groups_payload = rec.get("groups") if "groups" in rec else rec
        unit_res = audit_task_budget(
            task_id=str(task_id) if task_id is not None else "",
            group_metrics=groups_payload,
            matched_groups=matched_groups,
            drift_threshold=drift_threshold,
            replication_id=rep_id,
        )
        per_unit.append(unit_res)
        if unit_res["status"] != "PASS":
            failed_units += 1
        if not unit_res["reasoning_tokens_observable"]:
            all_units_reasoning_observable = False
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
            **agg_fields,
        },
        "units": per_unit,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit G2..G5 compute/token budget with strict 5% full-field checks."
    )
    parser.add_argument("--input", required=True, help="JSON file containing budget unit records.")
    parser.add_argument("--drift-threshold", type=float, default=DEFAULT_DRIFT_THRESHOLD)
    args = parser.parse_args(argv)

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    records = payload["units"] if isinstance(payload, dict) and "units" in payload else payload
    report = audit_suite_budget(records=records, drift_threshold=args.drift_threshold)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
