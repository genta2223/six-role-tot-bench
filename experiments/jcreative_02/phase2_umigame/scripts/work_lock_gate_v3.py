#!/usr/bin/env python3
"""Deterministic Work Lock gate and withdrawal evaluator (Budget Mode A: 0 regen, V3.1)."""

from __future__ import annotations

from typing import Any

BUDGET_MODE = "A_STRICT_256_ZERO_REGEN_PRE_SEND_LEDGER"
MAX_REGENERATIONS_ALLOWED = 0
PUZZLE_LEN_MIN = 190
PUZZLE_LEN_MAX = 250
WITHIN_PROTO_LEN_DIFF_WARN = 20
WITHIN_PROTO_LEN_DIFF_HARD_MAX = 35
D_ON_LEAK_STOP_THRESHOLD = 0.25
I_LOW_ABSOLUTE_K5_THRESHOLD = 0.375


def normalized_char_len(text: str) -> int:
    """Unicode codepoint count after strip() and LF normalization."""
    return len(text.replace("\r\n", "\n").replace("\r", "\n").strip())


def evaluate_cell_work_lock(
    condition_id: str,
    puzzle: str,
    truth: str,
    expected_shared_truth: str,
    expected_high_info_count: int,
    stage3a_record: dict[str, Any],
) -> dict[str, Any]:
    """Machine-decided Work Lock pass/hold for a single work (0 regenerations)."""
    reasons: list[str] = []
    if not isinstance(puzzle, str) or not isinstance(truth, str):
        return {"status": "HOLD", "puzzle_len": 0, "reasons": ["invalid_work_types"]}

    p_len = normalized_char_len(puzzle)
    if truth != expected_shared_truth:
        reasons.append("shared_truth_mismatch")
    if not (PUZZLE_LEN_MIN <= p_len <= PUZZLE_LEN_MAX):
        reasons.append(f"puzzle_len_out_of_range:{p_len}")

    is_high = "_I_HIGH_" in condition_id
    is_low = "_I_LOW_" in condition_id
    if not (is_high or is_low):
        reasons.append(f"invalid_condition_id:{condition_id}")

    if not isinstance(stage3a_record, dict) or not stage3a_record:
        reasons.append("invalid_or_missing_stage3a_record")
        return {"status": "HOLD", "puzzle_len": p_len, "reasons": reasons}

    bool_true_checks = [
        "core_truth_preserved",
        "required_clues_all_present",
        "question_target_preserved",
        "logical_fairness_pass",
    ]
    for field in bool_true_checks:
        if stage3a_record.get(field) is not True:
            reasons.append(f"failed:{field}")

    bool_false_checks = [
        "decisive_atom_disclosed",
        "emotion_causal_leak",
        "unauthorized_time_hint",
        "unauthorized_domain_hint",
    ]
    for field in bool_false_checks:
        if stage3a_record.get(field) is not False:
            reasons.append(f"failed:{field}")

    new_causal = stage3a_record.get("new_causal_facts_count")
    new_details = stage3a_record.get("new_factual_details_count")
    if type(new_causal) is not int or new_causal != 0:
        reasons.append(f"new_causal_facts_count:{new_causal}")
    if type(new_details) is not int or new_details != 0:
        reasons.append(f"new_factual_details_count:{new_details}")

    if is_high:
        hi_present = stage3a_record.get("high_info_elements_present_count")
        if type(hi_present) is not int or hi_present != expected_high_info_count:
            reasons.append(
                f"high_info_count_mismatch:{hi_present}!={expected_high_info_count}"
            )
    if is_low:
        if stage3a_record.get("low_info_omissions_all_absent") is not True:
            reasons.append("low_info_omissions_not_all_absent")

    return {
        "status": "PASS" if not reasons else "HOLD",
        "puzzle_len": p_len,
        "reasons": reasons,
    }


def evaluate_batch_work_lock(
    cell_results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Evaluate 32-work Work Lock gate on single initial=final population (Budget A)."""
    by_proto: dict[str, list[dict[str, Any]]] = {}
    for item in cell_results:
        by_proto.setdefault(item["prototype_id"], []).append(item)

    hold_prototypes: set[str] = set()
    len_diff_warnings: list[str] = []
    for pid, items in sorted(by_proto.items()):
        lens = [it["puzzle_len"] for it in items]
        diff = max(lens) - min(lens) if lens else 0
        if diff > WITHIN_PROTO_LEN_DIFF_HARD_MAX:
            hold_prototypes.add(pid)
        elif diff > WITHIN_PROTO_LEN_DIFF_WARN:
            len_diff_warnings.append(f"{pid}:diff={diff}")
        if any(it["status"] != "PASS" for it in items):
            hold_prototypes.add(pid)

    valid_prototypes = sorted(p for p in by_proto if p not in hold_prototypes)
    n_valid = len(valid_prototypes)

    i_high_scores = [
        it["stage3a_record"]["puzzle_info_disclosure_score_1to5"]
        for it in cell_results
        if "_I_HIGH_" in it["condition_id"]
        and isinstance(it.get("stage3a_record"), dict)
        and type(it["stage3a_record"].get("puzzle_info_disclosure_score_1to5")) is int
    ]
    i_low_scores = [
        it["stage3a_record"]["puzzle_info_disclosure_score_1to5"]
        for it in cell_results
        if "_I_LOW_" in it["condition_id"]
        and isinstance(it.get("stage3a_record"), dict)
        and type(it["stage3a_record"].get("puzzle_info_disclosure_score_1to5")) is int
    ]
    d_on_scores = [
        it["stage3a_record"]["puzzle_emotion_expression_score_1to5"]
        for it in cell_results
        if "_D_ON" in it["condition_id"]
        and isinstance(it.get("stage3a_record"), dict)
        and type(it["stage3a_record"].get("puzzle_emotion_expression_score_1to5")) is int
    ]
    d_off_scores = [
        it["stage3a_record"]["puzzle_emotion_expression_score_1to5"]
        for it in cell_results
        if "_D_OFF" in it["condition_id"]
        and isinstance(it.get("stage3a_record"), dict)
        and type(it["stage3a_record"].get("puzzle_emotion_expression_score_1to5")) is int
    ]
    d_on_leaks = [
        it
        for it in cell_results
        if "_D_ON" in it["condition_id"]
        and isinstance(it.get("stage3a_record"), dict)
        and it["stage3a_record"].get("emotion_causal_leak") is True
    ]
    d_on_total = sum(1 for it in cell_results if "_D_ON" in it["condition_id"])

    mean_i_high = sum(i_high_scores) / len(i_high_scores) if i_high_scores else 0.0
    mean_i_low = sum(i_low_scores) / len(i_low_scores) if i_low_scores else 0.0
    mean_d_on = sum(d_on_scores) / len(d_on_scores) if d_on_scores else 0.0
    mean_d_off = sum(d_off_scores) / len(d_off_scores) if d_off_scores else 0.0
    d_on_leak_rate = (len(d_on_leaks) / d_on_total) if d_on_total else 0.0

    stop_reasons: list[str] = []
    decision = "PROCEED_TO_STAGE2"

    if not i_high_scores or not i_low_scores or mean_i_high <= mean_i_low:
        stop_reasons.append("I_manipulation_inverted_or_flat")
    if not d_on_scores or not d_off_scores or mean_d_on <= mean_d_off:
        stop_reasons.append("D_manipulation_inverted_or_flat")
    if d_on_leak_rate >= D_ON_LEAK_STOP_THRESHOLD:
        stop_reasons.append(f"D_ON_emotion_causal_leak_rate_gte_25pct:{d_on_leak_rate:.3f}")

    if stop_reasons:
        decision = "P7_OPERATION_FAILED"
    elif len(hold_prototypes) >= 2 or n_valid <= 6:
        decision = "STOP_INSUFFICIENT_PROTOTYPES"
        stop_reasons.append(f"hold_prototypes={sorted(hold_prototypes)}")

    return {
        "budget_mode": BUDGET_MODE,
        "regenerations_used": 0,
        "decision": decision,
        "stop_reasons": stop_reasons,
        "valid_prototypes": valid_prototypes,
        "hold_prototypes": sorted(hold_prototypes),
        "n_valid": n_valid,
        "len_diff_warnings": len_diff_warnings,
        "manipulation_means": {
            "i_high_puzzle_info": mean_i_high,
            "i_low_puzzle_info": mean_i_low,
            "d_on_puzzle_emotion": mean_d_on,
            "d_off_puzzle_emotion": mean_d_off,
            "d_on_leak_count": len(d_on_leaks),
            "d_on_total": d_on_total,
            "d_on_leak_rate": d_on_leak_rate,
        },
    }


def evaluate_i_low_k5_withdrawal(
    i_low_k_codes: list[str],
    i_high_k_codes: list[str],
) -> dict[str, Any]:
    """Separate absolute I_LOW K5 withdrawal (>=37.5%) from relative P5 deterioration.

    Safely returns UNDETERMINED_ZERO_VALID when i_low_valid_count == 0.
    """
    low_valid = [k for k in i_low_k_codes if k != "INVALID"]
    high_valid = [k for k in i_high_k_codes if k != "INVALID"]
    low_k5 = sum(1 for k in low_valid if k == "K5")
    high_k5 = sum(1 for k in high_valid if k == "K5")

    if len(low_valid) == 0:
        return {
            "status": "UNDETERMINED_ZERO_VALID",
            "i_low_k5_count": 0,
            "i_low_valid_count": 0,
            "i_low_k5_rate": None,
            "i_high_k5_rate": (high_k5 / len(high_valid)) if high_valid else None,
            "withdraw_low_due_to_absolute_k5": None,
            "pattern_P5_relative_deterioration": None,
        }

    low_rate = low_k5 / len(low_valid)
    high_rate = (high_k5 / len(high_valid)) if high_valid else None
    rel_det = ((low_rate - high_rate) > 0.0) if high_rate is not None else None
    return {
        "status": "OK",
        "i_low_k5_count": low_k5,
        "i_low_valid_count": len(low_valid),
        "i_low_k5_rate": low_rate,
        "i_high_k5_rate": high_rate,
        "withdraw_low_due_to_absolute_k5": low_rate >= I_LOW_ABSOLUTE_K5_THRESHOLD,
        "pattern_P5_relative_deterioration": rel_det,
    }
