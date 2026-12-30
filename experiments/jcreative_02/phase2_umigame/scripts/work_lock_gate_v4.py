#!/usr/bin/env python3
"""Deterministic Work Lock gate, symmetric manipulation consistency, and length diagnostics (V4.2)."""

from __future__ import annotations

from typing import Any

BUDGET_MODE = "A_STRICT_256_ZERO_REGEN_PRE_SEND_LEDGER"
MAX_REGENERATIONS_ALLOWED = 0
PUZZLE_LEN_PROMPT_CENTER = 200
PUZZLE_LEN_PROMPT_MIN = 190
PUZZLE_LEN_PROMPT_MAX = 210
PUZZLE_LEN_MIN = 160
PUZZLE_LEN_MAX = 240
WITHIN_PROTO_LEN_DIFF_WARN = 20
WITHIN_PROTO_LEN_DIFF_HARD_MAX = 35
WARN_ABS_MEAN_LENGTH_DELTA = 5.0
MAX_ABS_MEAN_LENGTH_DELTA_I = 10.0
MAX_ABS_MEAN_LENGTH_DELTA_D = 10.0
D_ON_LEAK_STOP_THRESHOLD = 0.25
I_LOW_ABSOLUTE_K5_THRESHOLD = 0.375

EXPECTED_PROTOTYPES = [f"P2_U0{i}" for i in range(1, 9)]
EXPECTED_CONDITIONS = [
    "C00_I_HIGH_D_OFF",
    "C01_I_HIGH_D_ON",
    "C10_I_LOW_D_OFF",
    "C11_I_LOW_D_ON",
]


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
    """Machine-decided Work Lock pass/hold for a single work (0 regenerations, V4.0)."""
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

    for field in (
        "core_truth_preserved",
        "required_clues_all_present",
        "question_target_preserved",
        "logical_fairness_pass",
    ):
        if stage3a_record.get(field) is not True:
            reasons.append(f"failed:{field}")

    for field in (
        "decisive_atom_disclosed",
        "emotion_causal_leak",
        "unauthorized_time_hint",
        "unauthorized_domain_hint",
    ):
        if stage3a_record.get(field) is not False:
            reasons.append(f"failed:{field}")

    new_causal = stage3a_record.get("new_causal_facts_count")
    new_details = stage3a_record.get("new_factual_details_count")
    if type(new_causal) is not int or new_causal != 0:
        reasons.append(f"new_causal_facts_count:{new_causal}")
    if type(new_details) is not int or new_details != 0:
        reasons.append(f"new_factual_details_count:{new_details}")

    hi_present = stage3a_record.get("high_info_elements_present_count")
    low_absent = stage3a_record.get("low_info_omissions_all_absent")
    if type(hi_present) is not int or hi_present < 0 or hi_present > expected_high_info_count:
        reasons.append("HIGH_INFO_COUNT_OUT_OF_SPEC")
    if type(low_absent) is not bool:
        reasons.append("invalid_bool:low_info_omissions_all_absent")

    if is_high:
        if type(hi_present) is not int or hi_present != expected_high_info_count:
            reasons.append(
                f"high_info_count_mismatch:{hi_present}!={expected_high_info_count}"
            )
        if low_absent is not False:
            reasons.append("HIGH_OMISSION_FLAG_MISMATCH")
        if type(hi_present) is int and hi_present > 0 and low_absent is True:
            reasons.append("INCONSISTENT_INFO_MANIPULATION_FIELDS")
    if is_low:
        if type(hi_present) is int and hi_present > 0:
            reasons.append("LOW_HIGH_INFO_PRESENT")
            if low_absent is True:
                reasons.append("INCONSISTENT_INFO_MANIPULATION_FIELDS")
        if low_absent is not True:
            reasons.append("low_info_omissions_not_all_absent")

    return {
        "status": "PASS" if not reasons else "HOLD",
        "puzzle_len": p_len,
        "reasons": reasons,
    }


def _compute_manipulation_means(cells: list[dict[str, Any]]) -> dict[str, Any]:
    i_high = [
        it["stage3a_record"]["puzzle_info_disclosure_score_1to5"]
        for it in cells
        if "_I_HIGH_" in it["condition_id"]
        and isinstance(it.get("stage3a_record"), dict)
        and type(it["stage3a_record"].get("puzzle_info_disclosure_score_1to5")) is int
    ]
    i_low = [
        it["stage3a_record"]["puzzle_info_disclosure_score_1to5"]
        for it in cells
        if "_I_LOW_" in it["condition_id"]
        and isinstance(it.get("stage3a_record"), dict)
        and type(it["stage3a_record"].get("puzzle_info_disclosure_score_1to5")) is int
    ]
    d_on = [
        it["stage3a_record"]["puzzle_emotion_expression_score_1to5"]
        for it in cells
        if "_D_ON" in it["condition_id"]
        and isinstance(it.get("stage3a_record"), dict)
        and type(it["stage3a_record"].get("puzzle_emotion_expression_score_1to5")) is int
    ]
    d_off = [
        it["stage3a_record"]["puzzle_emotion_expression_score_1to5"]
        for it in cells
        if "_D_OFF" in it["condition_id"]
        and isinstance(it.get("stage3a_record"), dict)
        and type(it["stage3a_record"].get("puzzle_emotion_expression_score_1to5")) is int
    ]
    d_on_leaks = [
        it
        for it in cells
        if "_D_ON" in it["condition_id"]
        and isinstance(it.get("stage3a_record"), dict)
        and it["stage3a_record"].get("emotion_causal_leak") is True
    ]
    d_on_total = sum(1 for it in cells if "_D_ON" in it["condition_id"])

    return {
        "i_high_puzzle_info": (sum(i_high) / len(i_high)) if i_high else None,
        "i_low_puzzle_info": (sum(i_low) / len(i_low)) if i_low else None,
        "d_on_puzzle_emotion": (sum(d_on) / len(d_on)) if d_on else None,
        "d_off_puzzle_emotion": (sum(d_off) / len(d_off)) if d_off else None,
        "d_on_leak_count": len(d_on_leaks),
        "d_on_total": d_on_total,
        "d_on_leak_rate": (len(d_on_leaks) / d_on_total) if d_on_total else None,
    }


def compute_population_length_diagnostics(
    by_proto: dict[str, list[dict[str, Any]]],
    target_pids: list[str],
    include_missing_disclosure: bool = False,
) -> dict[str, Any]:
    """Compute factor-level mean length deltas (Delta_L_I, Delta_L_D, Delta_L_ID) on a prototype set (WP-R & WP-X)."""
    sorted_targets = sorted(target_pids)
    per_proto: dict[str, dict[str, float]] = {}
    excluded_protos: list[str] = []
    missing_cells = 0
    for pid in sorted_targets:
        items = by_proto.get(pid, [])
        cmap = {it["condition_id"]: float(it["puzzle_len"]) for it in items}
        miss_here = sum(1 for c in EXPECTED_CONDITIONS if c not in cmap or cmap[c] <= 0.0)
        missing_cells += miss_here
        if miss_here == 0:
            l00 = cmap["C00_I_HIGH_D_OFF"]
            l01 = cmap["C01_I_HIGH_D_ON"]
            l10 = cmap["C10_I_LOW_D_OFF"]
            l11 = cmap["C11_I_LOW_D_ON"]
            per_proto[pid] = {
                "Delta_L_I": ((l00 + l01) / 2.0) - ((l10 + l11) / 2.0),
                "Delta_L_D": ((l01 + l11) / 2.0) - ((l00 + l10) / 2.0),
                "Delta_L_ID": (l01 - l00) - (l11 - l10),
            }
        else:
            excluded_protos.append(pid)

    n = len(per_proto)
    extra_disclosure: dict[str, Any] = {}
    if include_missing_disclosure:
        extra_disclosure = {
            "initial_planned_prototypes": len(sorted_targets),
            "initial_length_evaluable_prototypes": n,
            "initial_length_excluded_prototypes": excluded_protos,
            "initial_missing_cells": missing_cells,
            "initial_length_diagnostic_complete": (n == len(sorted_targets) and missing_cells == 0),
        }

    if n == 0:
        return {
            "n_prototypes": 0,
            "mean_delta_i": None,
            "mean_delta_d": None,
            "mean_delta_id": None,
            "warn_i": False,
            "warn_d": False,
            "imbalance_i": False,
            "imbalance_d": False,
            "per_prototype": {},
            **extra_disclosure,
        }

    mean_i = sum(v["Delta_L_I"] for v in per_proto.values()) / n
    mean_d = sum(v["Delta_L_D"] for v in per_proto.values()) / n
    mean_id = sum(v["Delta_L_ID"] for v in per_proto.values()) / n
    return {
        "n_prototypes": n,
        "mean_delta_i": mean_i,
        "mean_delta_d": mean_d,
        "mean_delta_id": mean_id,
        "warn_i": abs(mean_i) > WARN_ABS_MEAN_LENGTH_DELTA,
        "warn_d": abs(mean_d) > WARN_ABS_MEAN_LENGTH_DELTA,
        "imbalance_i": abs(mean_i) > MAX_ABS_MEAN_LENGTH_DELTA_I,
        "imbalance_d": abs(mean_d) > MAX_ABS_MEAN_LENGTH_DELTA_D,
        "per_prototype": per_proto,
        **extra_disclosure,
    }


def evaluate_batch_work_lock(
    cell_results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Evaluate 32-work Work Lock gate with prototype length diagnostics & factor balance gates (V4.0)."""
    expected_pairs = {(p, c) for p in EXPECTED_PROTOTYPES for c in EXPECTED_CONDITIONS}
    seen_pairs: set[tuple[str, str]] = set()
    for item in cell_results:
        pair = (str(item.get("prototype_id", "")), str(item.get("condition_id", "")))
        if pair in seen_pairs:
            raise ValueError(f"INVALID_32_CELL_GRID: duplicate cell {pair}")
        seen_pairs.add(pair)
    if seen_pairs != expected_pairs:
        missing = sorted(expected_pairs - seen_pairs)
        extra = sorted(seen_pairs - expected_pairs)
        raise ValueError(
            f"INVALID_32_CELL_GRID: missing={len(missing)}, extra={len(extra)}"
        )

    by_proto: dict[str, list[dict[str, Any]]] = {}
    for item in cell_results:
        by_proto.setdefault(item["prototype_id"], []).append(item)

    hold_prototypes: set[str] = set()
    len_diff_warnings: list[str] = []
    prototype_length_diagnostics: dict[str, dict[str, Any]] = {}

    for pid, items in sorted(by_proto.items()):
        lens = [it["puzzle_len"] for it in items]
        diff = (max(lens) - min(lens)) if lens else 0
        hard_viol = diff > WITHIN_PROTO_LEN_DIFF_HARD_MAX
        warn_viol = (not hard_viol) and (diff > WITHIN_PROTO_LEN_DIFF_WARN)
        proto_hold_reasons: list[str] = []
        if hard_viol:
            hold_prototypes.add(pid)
            proto_hold_reasons.append("WITHIN_PROTOTYPE_LENGTH_RANGE_EXCEEDED")
        elif warn_viol:
            len_diff_warnings.append(f"{pid}:diff={diff}")
        if any(it["status"] != "PASS" for it in items):
            hold_prototypes.add(pid)
            proto_hold_reasons.append("CELL_WORK_LOCK_HOLD")

        prototype_length_diagnostics[pid] = {
            "prototype_length_range": diff,
            "prototype_length_warning": warn_viol or hard_viol,
            "prototype_length_hard_violation": hard_viol,
            "prototype_hold_reasons": proto_hold_reasons,
        }

    valid_prototypes = sorted(p for p in by_proto if p not in hold_prototypes)
    n_valid = len(valid_prototypes)

    # 1. Initial 32-work population manipulation & length balance diagnostics (WP-X explicit missing disclosure)
    init_means = _compute_manipulation_means(cell_results)
    length_diag_init = compute_population_length_diagnostics(
        by_proto, sorted(by_proto.keys()), include_missing_disclosure=True
    )

    # 2. Post-HOLD valid population manipulation & length balance diagnostics
    valid_cells = [c for c in cell_results if c["prototype_id"] in valid_prototypes]
    valid_means = _compute_manipulation_means(valid_cells)
    length_diag_valid = compute_population_length_diagnostics(by_proto, valid_prototypes)

    stop_reasons: list[str] = []
    decision = "PROCEED_TO_STAGE2"

    if (
        init_means["i_high_puzzle_info"] is None
        or init_means["i_low_puzzle_info"] is None
        or init_means["i_high_puzzle_info"] <= init_means["i_low_puzzle_info"]
    ):
        stop_reasons.append("initial_I_manipulation_inverted_or_flat")
    if (
        init_means["d_on_puzzle_emotion"] is None
        or init_means["d_off_puzzle_emotion"] is None
        or init_means["d_on_puzzle_emotion"] <= init_means["d_off_puzzle_emotion"]
    ):
        stop_reasons.append("initial_D_manipulation_inverted_or_flat")
    if (
        init_means["d_on_leak_rate"] is not None
        and init_means["d_on_leak_rate"] >= D_ON_LEAK_STOP_THRESHOLD
    ):
        stop_reasons.append(
            f"D_ON_emotion_causal_leak_rate_gte_25pct:{init_means['d_on_leak_rate']:.3f}"
        )

    # WP-R: Factor-level mean length balance gates (initial population)
    if length_diag_init["imbalance_i"]:
        stop_reasons.append("LENGTH_IMBALANCE_I")
    if length_diag_init["imbalance_d"]:
        stop_reasons.append("LENGTH_IMBALANCE_D")

    if n_valid >= 7:
        if (
            valid_means["i_high_puzzle_info"] is None
            or valid_means["i_low_puzzle_info"] is None
            or valid_means["i_high_puzzle_info"] <= valid_means["i_low_puzzle_info"]
        ):
            stop_reasons.append("valid_population_I_manipulation_inverted_or_flat")
        if (
            valid_means["d_on_puzzle_emotion"] is None
            or valid_means["d_off_puzzle_emotion"] is None
            or valid_means["d_on_puzzle_emotion"] <= valid_means["d_off_puzzle_emotion"]
        ):
            stop_reasons.append("valid_population_D_manipulation_inverted_or_flat")
        if length_diag_valid["imbalance_i"] and "LENGTH_IMBALANCE_I" not in stop_reasons:
            stop_reasons.append("LENGTH_IMBALANCE_I")
        if length_diag_valid["imbalance_d"] and "LENGTH_IMBALANCE_D" not in stop_reasons:
            stop_reasons.append("LENGTH_IMBALANCE_D")

    if len(hold_prototypes) >= 2 or n_valid <= 6:
        stop_reasons.append(f"hold_prototypes={sorted(hold_prototypes)}")
        if any(
            not r.startswith("hold_prototypes=") for r in stop_reasons
        ):
            decision = "P7_OPERATION_FAILED"
        else:
            decision = "STOP_INSUFFICIENT_PROTOTYPES"
    elif stop_reasons:
        decision = "P7_OPERATION_FAILED"

    return {
        "budget_mode": BUDGET_MODE,
        "regenerations_used": 0,
        "decision": decision,
        "stop_reasons": stop_reasons,
        "valid_prototypes": valid_prototypes,
        "hold_prototypes": sorted(hold_prototypes),
        "n_valid": n_valid,
        "len_diff_warnings": len_diff_warnings,
        "prototype_length_diagnostics": prototype_length_diagnostics,
        "length_diagnostics_initial_population": length_diag_init,
        "length_diagnostics_valid_population": length_diag_valid,
        "manipulation_means": init_means,
        "manipulation_means_valid_population": valid_means,
    }


def evaluate_i_low_k5_withdrawal(
    i_low_k_codes: list[str],
    i_high_k_codes: list[str],
) -> dict[str, Any]:
    """Separate absolute I_LOW K5 withdrawal (>=37.5%) from relative P5 deterioration."""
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
