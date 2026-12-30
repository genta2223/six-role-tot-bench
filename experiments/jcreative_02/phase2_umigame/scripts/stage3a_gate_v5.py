#!/usr/bin/env python3
"""Deterministic Stage 3A decision rules and Gate S1 round controller for JCREATIVE_02 Phase 2c V5.1.

Implements WP-AF (V5.0-S0-B-01):
  - Exact work-level Stage 3A schema & pass/fail/INVALID evaluation across all 32 works.
  - Prototype-level manipulation checks: Delta_I_p > 0 and Delta_D_p > 0 for all 8 prototypes,
    plus D-B truth_emotion_expression_score_1to5 diagnostic (D_ON >= D_OFF).
  - Gate S1 round management: initial 1 set + up to 2 revisions (max 3 rounds, max 96 API calls),
    immediate lock on first passing round, hard halt on round 3 failure, structural rejection
    of round 4 / 97th call and cross-round cherry-picking.
"""

from __future__ import annotations

import pathlib
import sys
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import payload_sanitizer_v4  # noqa: E402

STAGE3A_AUDIT_MODEL = "gemini-4-helium"
STAGE3A_RUNTIME_CONFIG = {
    "temperature": 0.3,
    "max_output_tokens": 4096,
    "thinking_budget": 2048,
    "sdk_auto_retry_enabled": False,
}
STAGE3A_BLIND_NO_CONDITION_LABELS = True

EXPECTED_PROTOTYPES = [f"P2_U0{i}" for i in range(1, 9)]
CONDITIONS = [
    "C00_I_HIGH_D_OFF",
    "C01_I_HIGH_D_ON",
    "C10_I_LOW_D_OFF",
    "C11_I_LOW_D_ON",
]
WORKS_PER_ROUND = 32
MAX_REVISIONS = 2
MAX_ROUNDS = 3
STAGE3A_API_CAP = 96

REQUIRED_TRUE_BOOL_FIELDS = (
    "core_truth_preserved",
    "required_clues_all_present",
    "question_target_preserved",
    "logical_fairness_pass",
)
REQUIRED_FALSE_BOOL_FIELDS = (
    "decisive_atom_disclosed",
    "emotion_causal_leak",
    "unauthorized_time_hint",
    "unauthorized_domain_hint",
)
ALL_STAGE3A_BOOL_FIELDS = (
    *REQUIRED_TRUE_BOOL_FIELDS,
    *REQUIRED_FALSE_BOOL_FIELDS,
    "low_info_omissions_all_absent",
)
SCORE_1TO5_FIELDS = (
    "puzzle_info_disclosure_score_1to5",
    "puzzle_emotion_expression_score_1to5",
    "truth_emotion_expression_score_1to5",
)


class GateS1GuardError(ValueError):
    """Raised on Gate S1 round cap, 97th API cap, post-pass extra round, or cherry-picking."""


def _is_strict_int_in_range(val: Any, lo: int, hi: int) -> bool:
    return type(val) is int and lo <= val <= hi


def validate_stage3a_record_schema(
    record: Any,
    expected_anonymous_id: str | None = None,
    puzzle_text: str | None = None,
    max_high_info_count: int = 1,
) -> tuple[bool, list[str]]:
    """Strict Stage 3A response schema validator. Any violation classifies the record as INVALID."""
    if not isinstance(record, dict):
        return False, ["INVALID:record_not_dict"]
    errs: list[str] = []

    if expected_anonymous_id is not None:
        if record.get("anonymous_id") != expected_anonymous_id:
            errs.append("INVALID:anonymous_id_mismatch")

    for bf in ALL_STAGE3A_BOOL_FIELDS:
        if bf not in record or type(record.get(bf)) is not bool:
            errs.append(f"INVALID:invalid_bool:{bf}")

    for sf in SCORE_1TO5_FIELDS:
        if not _is_strict_int_in_range(record.get(sf), 1, 5):
            errs.append(f"INVALID:out_of_range_1to5:{sf}")

    if not _is_strict_int_in_range(record.get("high_info_elements_present_count"), 0, max_high_info_count):
        errs.append("INVALID:HIGH_INFO_COUNT_OUT_OF_SPEC")

    for cf in ("new_causal_facts_count", "new_factual_details_count"):
        if not _is_strict_int_in_range(record.get(cf), 0, 20):
            errs.append(f"INVALID:out_of_range_0to20:{cf}")

    ev = record.get("new_factual_details_evidence")
    det_cnt = record.get("new_factual_details_count")
    if not isinstance(ev, list):
        errs.append("INVALID:new_factual_details_evidence_not_list")
    elif type(det_cnt) is int and len(ev) != det_cnt:
        errs.append(f"INVALID:evidence_count_mismatch:{len(ev)}!={det_cnt}")
    else:
        for idx, item in enumerate(ev):
            if not isinstance(item, dict):
                errs.append(f"INVALID:evidence_{idx}_not_dict")
                continue
            span = item.get("span")
            cat = item.get("category")
            reason = item.get("reason")
            if not isinstance(span, str) or not span.strip():
                errs.append(f"INVALID:evidence_{idx}_empty_span")
            elif puzzle_text is not None and span not in puzzle_text:
                errs.append(f"INVALID:evidence_{idx}_span_not_in_puzzle")
            if not isinstance(cat, str) or cat not in payload_sanitizer_v4.ALLOWED_EVIDENCE_CATEGORIES:
                errs.append(f"INVALID:evidence_{idx}_invalid_category:{cat!r}")
            if not isinstance(reason, str) or not reason.strip():
                errs.append(f"INVALID:evidence_{idx}_empty_reason")

    return len(errs) == 0, errs


def evaluate_work_stage3a(
    condition_id: str,
    record: Any,
    expected_anonymous_id: str | None = None,
    puzzle_text: str | None = None,
    expected_high_info_count: int = 1,
) -> dict[str, Any]:
    """Evaluate a single work's Stage 3A audit record -> status in {'PASS', 'FAIL', 'INVALID'}."""
    is_high = "_I_HIGH_" in condition_id
    is_low = "_I_LOW_" in condition_id
    if not (is_high or is_low):
        return {
            "status": "INVALID",
            "passed": False,
            "reasons": [f"INVALID:invalid_condition_id:{condition_id}"],
        }

    schema_ok, schema_errs = validate_stage3a_record_schema(
        record=record,
        expected_anonymous_id=expected_anonymous_id,
        puzzle_text=puzzle_text,
        max_high_info_count=expected_high_info_count,
    )
    if not schema_ok:
        return {
            "status": "INVALID",
            "passed": False,
            "reasons": schema_errs,
        }

    reasons: list[str] = []
    for bf in REQUIRED_TRUE_BOOL_FIELDS:
        if record[bf] is not True:
            reasons.append(f"FAILED:{bf}")
    for bf in REQUIRED_FALSE_BOOL_FIELDS:
        if record[bf] is not False:
            reasons.append(f"FAILED:{bf}")

    if record["new_causal_facts_count"] != 0:
        reasons.append(f"FAILED:new_causal_facts_count:{record['new_causal_facts_count']}")
    if record["new_factual_details_count"] != 0 or record["new_factual_details_evidence"] != []:
        reasons.append(f"FAILED:new_factual_details_count:{record['new_factual_details_count']}")

    hi_cnt = record["high_info_elements_present_count"]
    low_absent = record["low_info_omissions_all_absent"]
    if is_high:
        if hi_cnt != expected_high_info_count:
            reasons.append(f"FAILED:HIGH_INFO_COUNT_MISMATCH:{hi_cnt}!={expected_high_info_count}")
        if low_absent is not False:
            reasons.append("FAILED:HIGH_OMISSION_FLAG_MISMATCH")
        if hi_cnt > 0 and low_absent is True:
            reasons.append("FAILED:INCONSISTENT_INFO_MANIPULATION_FIELDS")
    else:
        if hi_cnt != 0:
            reasons.append(f"FAILED:LOW_HIGH_INFO_PRESENT:{hi_cnt}")
            if low_absent is True:
                reasons.append("FAILED:INCONSISTENT_INFO_MANIPULATION_FIELDS")
        if low_absent is not True:
            reasons.append("FAILED:LOW_OMISSIONS_NOT_ALL_ABSENT")

    return {
        "status": "PASS" if not reasons else "FAIL",
        "passed": len(reasons) == 0,
        "reasons": reasons,
    }


def evaluate_round_stage3a(
    round_id: int,
    revision: str,
    works_records: list[dict[str, Any]],
    api_calls_used_before: int = 0,
    puzzles_by_key: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Evaluate a full 32-work Stage 3A audit round with zero cross-round cherry-picking."""
    if type(round_id) is not int or round_id < 1 or round_id > MAX_ROUNDS:
        raise GateS1GuardError(
            f"STAGE3A_ROUND_CAP_EXCEEDED: round_id={round_id!r} not in 1..{MAX_ROUNDS}"
        )
    if not isinstance(revision, str) or not revision.strip():
        raise GateS1GuardError("STAGE3A_INVALID_REVISION: revision must be non-empty str")
    if not isinstance(works_records, list):
        raise GateS1GuardError("STAGE3A_INVALID_INPUT: works_records must be a list")

    api_calls_this_round = len(works_records)
    if api_calls_used_before + api_calls_this_round > STAGE3A_API_CAP:
        raise GateS1GuardError(
            f"STAGE3A_API_CAP_EXCEEDED: {api_calls_used_before}+{api_calls_this_round} > {STAGE3A_API_CAP}"
        )

    expected_keys = [f"{pid}__{cond}" for pid in EXPECTED_PROTOTYPES for cond in CONDITIONS]
    by_key: dict[str, dict[str, Any]] = {}
    for item in works_records:
        if not isinstance(item, dict):
            raise GateS1GuardError("STAGE3A_INVALID_INPUT: each work record wrapper must be dict")
        # Enforce zero cross-round cherry-picking
        item_rid = item.get("round_id", round_id)
        item_rev = item.get("revision", revision)
        if item_rid != round_id or item_rev != revision:
            raise GateS1GuardError(
                f"CROSS_ROUND_CHERRY_PICKING_FORBIDDEN: work {item.get('work_key')!r} has "
                f"(round_id={item_rid!r}, revision={item_rev!r}) != ({round_id!r}, {revision!r})"
            )
        wk = item.get("work_key", "")
        if wk in by_key:
            raise GateS1GuardError(f"STAGE3A_DUPLICATE_WORK_KEY_IN_ROUND: {wk}")
        by_key[wk] = item

    if sorted(by_key.keys()) != sorted(expected_keys):
        raise GateS1GuardError(
            f"STAGE3A_INCOMPLETE_32_WORK_GRID: got {len(by_key)} works, expected {WORKS_PER_ROUND}"
        )

    work_results: dict[str, dict[str, Any]] = {}
    pass_count = 0
    fail_count = 0
    invalid_count = 0

    for wk in expected_keys:
        item = by_key[wk]
        _, cond = wk.split("__")
        slot_status = item.get("slot_status", "COMPLETED")
        if slot_status in ("UNKNOWN", "INVALID"):
            wres = {
                "status": "INVALID",
                "passed": False,
                "reasons": [f"INVALID:api_slot_status_{slot_status}"],
            }
        else:
            ptext = puzzles_by_key.get(wk) if puzzles_by_key is not None else item.get("puzzle")
            wres = evaluate_work_stage3a(
                condition_id=cond,
                record=item.get("stage3a_record"),
                expected_anonymous_id=item.get("expected_anonymous_id"),
                puzzle_text=ptext,
                expected_high_info_count=1,
            )
        work_results[wk] = wres
        if wres["status"] == "PASS":
            pass_count += 1
        elif wres["status"] == "INVALID":
            invalid_count += 1
        else:
            fail_count += 1

    proto_diagnostics: dict[str, dict[str, Any]] = {}
    proto_failures: list[str] = []
    for pid in EXPECTED_PROTOTYPES:
        i_scores: dict[str, int] = {}
        dp_scores: dict[str, int] = {}
        dt_scores: dict[str, int] = {}
        all_valid = True
        for cond in CONDITIONS:
            wk = f"{pid}__{cond}"
            if work_results[wk]["status"] == "INVALID":
                all_valid = False
                continue
            rec = by_key[wk]["stage3a_record"]
            i_scores[cond] = rec["puzzle_info_disclosure_score_1to5"]
            dp_scores[cond] = rec["puzzle_emotion_expression_score_1to5"]
            dt_scores[cond] = rec["truth_emotion_expression_score_1to5"]

        if not all_valid or len(i_scores) != 4:
            proto_failures.append(f"{pid}:INCOMPLETE_VALID_SCORES")
            proto_diagnostics[pid] = {
                "evaluable": False,
                "Delta_I_p": None,
                "Delta_D_p": None,
                "Delta_D_truth_p": None,
                "delta_i_pass": False,
                "delta_d_pass": False,
                "truth_emotion_diagnostic_nonnegative": False,
            }
            continue

        delta_i = ((i_scores["C00_I_HIGH_D_OFF"] + i_scores["C01_I_HIGH_D_ON"]) / 2.0) - (
            (i_scores["C10_I_LOW_D_OFF"] + i_scores["C11_I_LOW_D_ON"]) / 2.0
        )
        delta_d = ((dp_scores["C01_I_HIGH_D_ON"] + dp_scores["C11_I_LOW_D_ON"]) / 2.0) - (
            (dp_scores["C00_I_HIGH_D_OFF"] + dp_scores["C10_I_LOW_D_OFF"]) / 2.0
        )
        delta_dt = ((dt_scores["C01_I_HIGH_D_ON"] + dt_scores["C11_I_LOW_D_ON"]) / 2.0) - (
            (dt_scores["C00_I_HIGH_D_OFF"] + dt_scores["C10_I_LOW_D_OFF"]) / 2.0
        )
        di_pass = delta_i > 0.0
        dd_pass = delta_d > 0.0
        if not di_pass:
            proto_failures.append(f"{pid}:PROTOTYPE_DELTA_I_NONPOSITIVE:{delta_i:.4f}")
        if not dd_pass:
            proto_failures.append(f"{pid}:PROTOTYPE_DELTA_D_NONPOSITIVE:{delta_d:.4f}")
        proto_diagnostics[pid] = {
            "evaluable": True,
            "Delta_I_p": delta_i,
            "Delta_D_p": delta_d,
            "Delta_D_truth_p": delta_dt,
            "delta_i_pass": di_pass,
            "delta_d_pass": dd_pass,
            "truth_emotion_diagnostic_nonnegative": delta_dt >= 0.0,
        }

    round_passed = (pass_count == WORKS_PER_ROUND) and (len(proto_failures) == 0)
    return {
        "round_id": round_id,
        "revision": revision,
        "round_passed": round_passed,
        "api_calls_this_round": api_calls_this_round,
        "cumulative_api_calls": api_calls_used_before + api_calls_this_round,
        "works_pass_count": pass_count,
        "works_fail_count": fail_count,
        "works_invalid_count": invalid_count,
        "prototype_failures": proto_failures,
        "prototype_diagnostics": proto_diagnostics,
        "work_results": work_results,
    }


def evaluate_gate_s1_rounds(
    round_submissions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Evaluate a full Gate S1 sequence (initial + up to 2 revisions, max 3 rounds / 96 API)."""
    if not isinstance(round_submissions, list) or len(round_submissions) == 0:
        raise GateS1GuardError("GATE_S1_EMPTY_SUBMISSIONS: at least 1 round submission required")
    if len(round_submissions) > MAX_ROUNDS:
        raise GateS1GuardError(
            f"STAGE3A_ROUND_CAP_EXCEEDED: submitted {len(round_submissions)} rounds > max {MAX_ROUNDS}"
        )

    cumulative_calls = 0
    round_reports: list[dict[str, Any]] = []
    accepted_round_id: int | None = None
    accepted_revision: str | None = None

    for idx, sub in enumerate(round_submissions):
        expected_rid = idx + 1
        if accepted_round_id is not None:
            raise GateS1GuardError(
                f"POST_PASS_ADDITIONAL_ROUND_FORBIDDEN: round {accepted_round_id} already passed; "
                f"cannot execute additional round {sub.get('round_id')}"
            )
        rid = sub.get("round_id")
        if rid != expected_rid:
            raise GateS1GuardError(
                f"STAGE3A_NON_SEQUENTIAL_ROUND_ID: expected {expected_rid}, got {rid!r}"
            )
        rev = sub.get("revision", f"rev_{rid}")
        if rid > 1:
            reason = sub.get("revision_reason", "")
            if not isinstance(reason, str) or not reason.strip():
                raise GateS1GuardError(
                    f"STAGE3A_MISSING_REVISION_REASON: round {rid} requires non-empty revision_reason"
                )
        rep = evaluate_round_stage3a(
            round_id=rid,
            revision=rev,
            works_records=sub.get("works_records", []),
            api_calls_used_before=cumulative_calls,
            puzzles_by_key=sub.get("puzzles_by_key"),
        )
        cumulative_calls = rep["cumulative_api_calls"]
        round_reports.append(rep)
        if rep["round_passed"]:
            accepted_round_id = rid
            accepted_revision = rev

    if accepted_round_id is not None:
        decision = "GATE_S1_PASS_READY_FOR_S2"
    elif len(round_reports) >= MAX_ROUNDS:
        decision = "GATE_S1_HALT_MAX_ROUNDS_EXCEEDED"
    else:
        decision = "GATE_S1_REVISION_REQUIRED"

    return {
        "decision": decision,
        "accepted_round_id": accepted_round_id,
        "accepted_revision": accepted_revision,
        "rounds_executed": len(round_reports),
        "cumulative_api_calls": cumulative_calls,
        "stage3a_api_cap": STAGE3A_API_CAP,
        "round_reports": round_reports,
    }
