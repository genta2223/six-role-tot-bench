"""Token budget and separated deliberation/final-answer auditor (Cycle 0R / MUST-02).

Responsibilities:
1. Require full multi-turn accounting fields without imputation:
   - input_tokens, history_reinjection_tokens, output_tokens, reasoning_tokens (nullable),
     internal_deliberation_tokens, final_answer_tokens, api_calls
   - fixed condition metadata: model_id, reasoning_config, temperature, tool_config
2. Audit internal_deliberation_tokens and final_answer_tokens SEPARATELY across
   matched 4-turn groups (G2, G3, G4, G5) with a strict 5% target threshold.
3. Flag any > 5% drift with BUDGET_DRIFT_WARNING and explicit violation flags while
   retaining all trials (selective regeneration forbidden).
4. Restrict claim_scope to 'Token-Budget-Matched' whenever reasoning_tokens is null.

Scientific Guards:
- AST assert == 0
- No missing value imputation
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


class TokenBudgetError(ValueError):
    """Raised when required token/metadata fields are missing, invalid, or mismatched."""


class BudgetConditionMismatchError(TokenBudgetError):
    """Raised when fixed experimental conditions differ across matched groups."""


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
    """Validate all mandatory MUST-02 fields for a single group run."""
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
    """Compute |b - a| / max(a, b) for positive integers."""
    if a <= 0 or b <= 0:
        raise TokenBudgetError(f"Values must be positive integers, got a={a}, b={b}.")
    return abs(b - a) / float(max(a, b))


def compute_spread_relative_diff(values: Sequence[int]) -> float:
    """Compute (max - min) / max across a group of positive integers."""
    if not values or any(v <= 0 for v in values):
        raise TokenBudgetError(f"All values must be positive integers, got {values!r}.")
    hi = max(values)
    lo = min(values)
    return (hi - lo) / float(hi)


def audit_task_budget(
    task_id: str,
    group_metrics: Mapping[str, Mapping[str, Any]],
    matched_groups: Sequence[str] = MATCHED_GROUPS,
    drift_threshold: float = DEFAULT_DRIFT_THRESHOLD,
    replication_id: str = "rep_01",
) -> Dict[str, Any]:
    """Perform separated internal-deliberation & final-answer budget audit for a task unit."""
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

    # Separated audits: internal_deliberation_tokens, final_answer_tokens, output_tokens
    delib_vals = [validated[g]["internal_deliberation_tokens"] for g in matched_groups]
    final_vals = [validated[g]["final_answer_tokens"] for g in matched_groups]
    out_vals = [validated[g]["output_tokens"] for g in matched_groups]

    delib_spread = compute_spread_relative_diff(delib_vals)
    final_spread = compute_spread_relative_diff(final_vals)
    out_spread = compute_spread_relative_diff(out_vals)

    violation_flags: List[str] = []
    if delib_spread > drift_threshold:
        violation_flags.append("INTERNAL_DELIBERATION_DRIFT_GT_5PCT")
    if final_spread > drift_threshold:
        violation_flags.append("FINAL_ANSWER_DRIFT_GT_5PCT")
    if out_spread > drift_threshold:
        violation_flags.append("TOTAL_OUTPUT_DRIFT_GT_5PCT")

    # Pairwise G3 vs G2 / G5 / G4 breakdowns when present
    pairwise: Dict[str, Dict[str, Any]] = {}
    if "G3" in validated:
        for ref in ("G2", "G5", "G4"):
            if ref in validated:
                d_diff = compute_relative_diff(
                    validated[ref]["internal_deliberation_tokens"],
                    validated["G3"]["internal_deliberation_tokens"],
                )
                f_diff = compute_relative_diff(
                    validated[ref]["final_answer_tokens"],
                    validated["G3"]["final_answer_tokens"],
                )
                o_diff = compute_relative_diff(
                    validated[ref]["output_tokens"],
                    validated["G3"]["output_tokens"],
                )
                pairwise[f"G3_vs_{ref}"] = {
                    "internal_deliberation_rel_diff": round(d_diff, 6),
                    "final_answer_rel_diff": round(f_diff, 6),
                    "output_rel_diff": round(o_diff, 6),
                    "status": (
                        "PASS"
                        if max(d_diff, f_diff, o_diff) <= drift_threshold
                        else "BUDGET_DRIFT_WARNING"
                    ),
                }

    any_null_reasoning = any(validated[g]["reasoning_tokens"] is None for g in matched_groups)
    claim_scope = "Token-Budget-Matched" if any_null_reasoning else "Compute-Matched-Eligible"
    status = "PASS" if not violation_flags else "BUDGET_DRIFT_WARNING"

    return {
        "task_id": task_id,
        "replication_id": replication_id,
        "status": status,
        "budget_drift_flagged": len(violation_flags) > 0,
        "violation_flags": violation_flags,
        "drift_threshold": drift_threshold,
        "claim_scope": claim_scope,
        "reasoning_tokens_observable": not any_null_reasoning,
        "selective_regeneration_allowed": False,
        "fixed_metadata": ref_meta,
        "separated_audit": {
            "internal_deliberation_tokens": {
                "by_group": {g: validated[g]["internal_deliberation_tokens"] for g in matched_groups},
                "spread_rel_diff": round(delib_spread, 6),
                "status": "PASS" if delib_spread <= drift_threshold else "BUDGET_DRIFT_WARNING",
            },
            "final_answer_tokens": {
                "by_group": {g: validated[g]["final_answer_tokens"] for g in matched_groups},
                "spread_rel_diff": round(final_spread, 6),
                "status": "PASS" if final_spread <= drift_threshold else "BUDGET_DRIFT_WARNING",
            },
            "output_tokens": {
                "by_group": {g: validated[g]["output_tokens"] for g in matched_groups},
                "spread_rel_diff": round(out_spread, 6),
                "status": "PASS" if out_spread <= drift_threshold else "BUDGET_DRIFT_WARNING",
            },
        },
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
    drift_flagged_count = 0
    any_null_reasoning = False

    totals_delib: Dict[str, int] = {g: 0 for g in matched_groups}
    totals_final: Dict[str, int] = {g: 0 for g in matched_groups}
    totals_out: Dict[str, int] = {g: 0 for g in matched_groups}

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
        if unit_res["budget_drift_flagged"]:
            drift_flagged_count += 1
        if not unit_res["reasoning_tokens_observable"]:
            any_null_reasoning = True
        for g in matched_groups:
            totals_delib[g] += unit_res["accounting"][g]["internal_deliberation_tokens"]
            totals_final[g] += unit_res["accounting"][g]["final_answer_tokens"]
            totals_out[g] += unit_res["accounting"][g]["output_tokens"]

    agg_delib_spread = compute_spread_relative_diff(list(totals_delib.values()))
    agg_final_spread = compute_spread_relative_diff(list(totals_final.values()))
    agg_out_spread = compute_spread_relative_diff(list(totals_out.values()))

    agg_flags: List[str] = []
    if agg_delib_spread > drift_threshold:
        agg_flags.append("AGGREGATE_INTERNAL_DELIBERATION_DRIFT_GT_5PCT")
    if agg_final_spread > drift_threshold:
        agg_flags.append("AGGREGATE_FINAL_ANSWER_DRIFT_GT_5PCT")
    if agg_out_spread > drift_threshold:
        agg_flags.append("AGGREGATE_TOTAL_OUTPUT_DRIFT_GT_5PCT")

    overall_status = (
        "BUDGET_DRIFT_WARNING"
        if (drift_flagged_count > 0 or len(agg_flags) > 0)
        else "PASS"
    )

    return {
        "overall_status": overall_status,
        "claim_scope": "Token-Budget-Matched" if any_null_reasoning else "Compute-Matched-Eligible",
        "drift_threshold": drift_threshold,
        "selective_regeneration_allowed": False,
        "unit_count": len(per_unit),
        "drift_flagged_units": drift_flagged_count,
        "aggregate": {
            "violation_flags": agg_flags,
            "internal_deliberation_tokens": {
                "by_group": totals_delib,
                "spread_rel_diff": round(agg_delib_spread, 6),
            },
            "final_answer_tokens": {
                "by_group": totals_final,
                "spread_rel_diff": round(agg_final_spread, 6),
            },
            "output_tokens": {
                "by_group": totals_out,
                "spread_rel_diff": round(agg_out_spread, 6),
            },
        },
        "units": per_unit,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit G2..G5 token budget with separated deliberation/final-answer checks."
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
