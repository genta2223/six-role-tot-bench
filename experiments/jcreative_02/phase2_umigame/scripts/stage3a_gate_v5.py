#!/usr/bin/env python3
"""Deterministic Stage 3A decision rules and Gate S1 round controller for JCREATIVE_02 Phase 2c V5.2.

Implements WP-AF, WP-AK, and WP-AL (V5.1-S0-B-01, V5.1-S0-B-02, V5.1-S0-m-01):
  - Strict 10-field wrapper provenance enforcement (zero default fallbacks; strict int round_id,
    non-empty revision, unified experiment_id/experiment_instance_id/stimulus_bundle_sha256,
    exact per-work work_sha256 binding, and unique anonymous IDs per round).
  - Strict terminal slot_status whitelist: ONLY slot_status == "COMPLETED" may be evaluated for PASS;
    missing/None/FAILED/SKIPPED/ERROR/UNKNOWN/INVALID/unknown strings are all classified as INVALID.
  - Mandatory expected_anonymous_id and response anonymous_id matching (ASCII ANON_[0-9A-F]{12}).
  - Strict schema validation of emotion_leak_note & fairness_issue_note (must exist, strict str,
    non-empty when emotion_causal_leak is True / logical_fairness_pass is False).
  - Prototype-level manipulation checks: Delta_I_p > 0 and Delta_D_p > 0 for all 8 prototypes;
    Delta_D_truth_p is recorded as a diagnostic only (negative value does not independently fail).
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import re
import sys
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import payload_sanitizer_v4  # noqa: E402

STAGE3A_DEV_EXPERIMENT_ID = "JCREATIVE_02_PHASE2C_V5_STAGE3A_DEV"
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
ACCEPTED_FINISH_REASONS = ("STOP", "MAX_TOKENS")
TERMINAL_STATUSES = ("COMPLETED", "INVALID", "UNKNOWN")
EMPTY_STRING_SHA256 = hashlib.sha256(b"").hexdigest()

SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
INSTANCE_ID_RE = re.compile(r"^INST_[0-9A-F]{16}$")

REQUIRED_WRAPPER_FIELDS = (
    "experiment_id",
    "experiment_instance_id",
    "round_id",
    "revision",
    "slot_id",
    "work_key",
    "stimulus_bundle_sha256",
    "work_sha256",
    "expected_anonymous_id",
    "slot_status",
    "stage3a_record",
)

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
AUX_NOTE_FIELDS = (
    "emotion_leak_note",
    "fairness_issue_note",
)


class GateS1GuardError(ValueError):
    """Raised on Gate S1 round cap, 97th API cap, provenance violation, or cherry-picking."""


def _is_strict_int_in_range(val: Any, lo: int, hi: int) -> bool:
    return type(val) is int and lo <= val <= hi


def _is_valid_anon_id(val: Any) -> bool:
    try:
        payload_sanitizer_v4.validate_anonymous_id(val)
        return True
    except payload_sanitizer_v4.PayloadSanitizationError:
        return False


def sha256_canonical_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def strict_json_equal(a: Any, b: Any) -> bool:
    """Type-strict recursive JSON equality (distinguishes bool from int)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        if set(a.keys()) != set(b.keys()):
            return False
        return all(strict_json_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        if len(a) != len(b):
            return False
        return all(strict_json_equal(x, y) for x, y in zip(a, b))
    return a == b


def classify_stage3a_terminal_outcome(
    raw_text: str,
    parsed: Any,
    parse_error: str,
    finish_reason: str,
    expected_anonymous_id: Any,
    puzzle_text: str | None = None,
    max_high_info_count: int = 1,
    transport_error: BaseException | str | None = None,
) -> tuple[str, str, Any]:
    """Canonical Stage 3A terminal status classifier (WP-AZ).

    Guarantees non-empty normalized parse_error for every INVALID/UNKNOWN outcome,
    and empty string parse_error for COMPLETED.
    """
    if transport_error is not None:
        return "UNKNOWN", f"TRANSPORT_ERROR:{transport_error}", None

    raw_pe = str(parse_error or "").strip()
    if type(finish_reason) is not str or finish_reason not in ACCEPTED_FINISH_REASONS:
        reason = f"UNACCEPTED_FINISH_REASON:{finish_reason}"
        if raw_pe:
            reason = f"{reason}; {raw_pe}"
        return "INVALID", reason, None

    if raw_pe:
        reason = raw_pe if raw_pe.startswith("JSON_PARSE_ERROR:") else f"JSON_PARSE_ERROR:{raw_pe}"
        return "INVALID", reason, None

    if parsed is None:
        return "INVALID", "NULL_RESPONSE", None

    ok_s, s_errs = validate_stage3a_record_schema(
        record=parsed,
        expected_anonymous_id=expected_anonymous_id,
        puzzle_text=puzzle_text,
        max_high_info_count=max_high_info_count,
    )
    if not ok_s:
        return "INVALID", "SCHEMA_VALIDATION_ERROR:" + "; ".join(s_errs), None

    return "COMPLETED", "", parsed


def validate_round_history_entry_types(
    entry: Any,
    require_shas: bool = False,
) -> list[str]:
    """Strict type validation for round history entries (WP-BC: blocks bool/float coercion)."""
    errs: list[str] = []
    if not isinstance(entry, dict):
        return ["ROUND_HISTORY_ENTRY_NOT_DICT"]

    for int_f in (
        "round_id",
        "works_pass_count",
        "works_fail_count",
        "works_invalid_count",
        "api_calls_this_round",
        "cumulative_api_calls",
    ):
        val = entry.get(int_f)
        if type(val) is not int:
            errs.append(f"ROUND_HISTORY_TYPE_ERROR:{int_f}:expected_int_got_{type(val).__name__}:{val!r}")

    rp = entry.get("round_passed")
    if type(rp) is not bool:
        errs.append(f"ROUND_HISTORY_TYPE_ERROR:round_passed:expected_bool_got_{type(rp).__name__}:{rp!r}")

    rev = entry.get("revision")
    if type(rev) is not str or not rev.strip():
        errs.append(f"ROUND_HISTORY_TYPE_ERROR:revision:expected_nonempty_str_got_{type(rev).__name__}")

    for sha_f in ("stimulus_bundle_sha256", "skeleton_sha256"):
        sval = entry.get(sha_f)
        if require_shas:
            if type(sval) is not str or not SHA256_HEX_RE.fullmatch(sval):
                errs.append(f"ROUND_HISTORY_TYPE_ERROR:{sha_f}:expected_64hex_got_{sval!r}")
        elif sval not in (None, ""):
            if type(sval) is not str or not SHA256_HEX_RE.fullmatch(sval):
                errs.append(f"ROUND_HISTORY_TYPE_ERROR:{sha_f}:expected_64hex_got_{sval!r}")

    pf = entry.get("prototype_failures")
    if type(pf) is not list or any(type(x) is not str for x in pf):
        errs.append(f"ROUND_HISTORY_TYPE_ERROR:prototype_failures:expected_list_of_str")

    return errs


def verify_raw_and_parsed_binding(
    item: dict[str, Any],
    require_raw_binding: bool = False,
) -> tuple[bool, list[str]]:
    """Verify raw_response, raw_response_sha256, parsed_response_sha256, and strict re-parse match (WP-AQ & WP-BD)."""
    wk = item.get("work_key", "UNKNOWN")
    slot_status = item.get("slot_status")
    has_any_raw_field = any(
        k in item for k in ("raw_response", "raw_response_sha256", "parsed_response_sha256")
    )

    if slot_status == "COMPLETED":
        if not require_raw_binding and not has_any_raw_field:
            return True, []

        errs: list[str] = []
        raw_resp = item.get("raw_response")
        raw_sha = item.get("raw_response_sha256")
        parsed_sha = item.get("parsed_response_sha256")
        rec = item.get("stage3a_record")

        if type(raw_resp) is not str or not raw_resp.strip():
            errs.append(f"RAW_RESPONSE_MISSING_OR_EMPTY:{wk}")
            return False, errs

        computed_raw_sha = hashlib.sha256(raw_resp.encode("utf-8")).hexdigest()
        if require_raw_binding or raw_sha is not None:
            if raw_sha != computed_raw_sha:
                errs.append(f"RAW_RESPONSE_SHA256_MISMATCH:{wk}:{raw_sha}!={computed_raw_sha}")

        try:
            reparsed = json.loads(raw_resp)
        except Exception as exc:
            errs.append(f"RAW_RESPONSE_UNPARSEABLE:{wk}:{exc}")
            return False, errs

        if not strict_json_equal(reparsed, rec):
            errs.append(f"RAW_VS_PARSED_MISMATCH:{wk}")

        if isinstance(rec, dict):
            computed_parsed_sha = sha256_canonical_json(rec)
            if require_raw_binding or parsed_sha is not None:
                if parsed_sha != computed_parsed_sha:
                    errs.append(
                        f"PARSED_RESPONSE_SHA256_MISMATCH:{wk}:{parsed_sha}!={computed_parsed_sha}"
                    )

        if require_raw_binding or "parse_error" in item:
            pe = item.get("parse_error")
            if type(pe) is not str or pe != "":
                errs.append(f"COMPLETED_NON_EMPTY_PARSE_ERROR:{wk}:{pe!r}")

        return len(errs) == 0, errs

    if slot_status in ("INVALID", "UNKNOWN"):
        if not require_raw_binding and not has_any_raw_field:
            return True, []

        errs = []
        raw_resp = item.get("raw_response")
        raw_sha = item.get("raw_response_sha256")
        parsed_sha = item.get("parsed_response_sha256")
        rec = item.get("stage3a_record")

        if type(raw_resp) is not str:
            errs.append(f"NON_COMPLETED_RAW_RESPONSE_NOT_STR:{wk}:{type(raw_resp).__name__}")
        elif raw_resp == "":
            if raw_sha not in (None, EMPTY_STRING_SHA256):
                errs.append(f"RAW_RESPONSE_SHA256_MISMATCH:{wk}:{raw_sha}!=None_or_empty_sha256")
        else:
            computed_raw_sha = hashlib.sha256(raw_resp.encode("utf-8")).hexdigest()
            if raw_sha != computed_raw_sha:
                errs.append(f"RAW_RESPONSE_SHA256_MISMATCH:{wk}:{raw_sha}!={computed_raw_sha}")

        if rec is not None or parsed_sha is not None:
            errs.append(f"STAGE3A_TERMINAL_STATUS_MISMATCH:{wk}:non_completed_has_parsed_record")

        if require_raw_binding or "parse_error" in item:
            pe = item.get("parse_error")
            if type(pe) is not str or not pe.strip():
                errs.append(f"STAGE3A_TERMINAL_STATUS_MISMATCH:{wk}:non_completed_missing_parse_error")

        return len(errs) == 0, errs

    if require_raw_binding:
        return False, [f"STAGE3A_TERMINAL_STATUS_MISMATCH:{wk}:invalid_slot_status={slot_status!r}"]
    return True, []


def validate_completed_record_integrity(
    item: dict[str, Any],
    require_raw_binding: bool = True,
) -> tuple[bool, list[str]]:
    """Common WP-BB integrity validator for COMPLETED records (shared by resume & Gate S2)."""
    errs: list[str] = []
    wk = item.get("work_key", "UNKNOWN")
    s_st = item.get("slot_status")
    t_st = item.get("terminal_status")
    if s_st != "COMPLETED" or type(t_st) is not str or t_st != "COMPLETED":
        errs.append(
            f"STAGE3A_TERMINAL_STATUS_MISMATCH:{wk}:slot_status={s_st!r},terminal_status={t_st!r}"
        )

    fr = item.get("finish_reason")
    if type(fr) is not str or fr not in ACCEPTED_FINISH_REASONS:
        errs.append(f"COMPLETED_UNACCEPTED_FINISH_REASON:{wk}:{fr!r}")

    pe = item.get("parse_error")
    if type(pe) is not str or pe != "":
        errs.append(f"COMPLETED_NON_EMPTY_PARSE_ERROR:{wk}:{pe!r}")

    ok_raw, raw_errs = verify_raw_and_parsed_binding(item, require_raw_binding=require_raw_binding)
    if not ok_raw:
        errs.extend(raw_errs)

    ok_schema, schema_errs = validate_stage3a_record_schema(
        record=item.get("stage3a_record"),
        expected_anonymous_id=item.get("expected_anonymous_id"),
        puzzle_text=item.get("puzzle"),
        max_high_info_count=1,
    )
    if not ok_schema:
        errs.extend(schema_errs)

    return len(errs) == 0, errs


def validate_stage3a_record_schema(
    record: Any,
    expected_anonymous_id: Any,
    puzzle_text: str | None = None,
    max_high_info_count: int = 1,
) -> tuple[bool, list[str]]:
    """Strict Stage 3A response schema validator (WP-AL). Any violation classifies as INVALID."""
    errs: list[str] = []
    if not _is_valid_anon_id(expected_anonymous_id):
        errs.append(f"INVALID:missing_or_invalid_expected_anonymous_id:{expected_anonymous_id!r}")

    if not isinstance(record, dict):
        errs.append("INVALID:record_not_dict")
        return False, errs

    resp_aid = record.get("anonymous_id")
    if not _is_valid_anon_id(resp_aid):
        errs.append(f"INVALID:missing_or_invalid_response_anonymous_id:{resp_aid!r}")
    elif _is_valid_anon_id(expected_anonymous_id) and resp_aid != expected_anonymous_id:
        errs.append(f"INVALID:anonymous_id_mismatch:{resp_aid}!={expected_anonymous_id}")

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

    # WP-AL / V5.1-S0-m-01: Auxiliary note fields must exist and be strict str
    for nf in AUX_NOTE_FIELDS:
        if nf not in record or type(record.get(nf)) is not str:
            errs.append(f"INVALID:invalid_note_field:{nf}")

    if record.get("emotion_causal_leak") is True:
        enote = record.get("emotion_leak_note")
        if type(enote) is str and not enote.strip():
            errs.append("INVALID:empty_emotion_leak_note_when_leak_true")
    if record.get("logical_fairness_pass") is False:
        fnote = record.get("fairness_issue_note")
        if type(fnote) is str and not fnote.strip():
            errs.append("INVALID:empty_fairness_issue_note_when_fairness_false")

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
    expected_anonymous_id: Any,
    slot_status: Any = "COMPLETED",
    puzzle_text: str | None = None,
    expected_high_info_count: int = 1,
) -> dict[str, Any]:
    """Evaluate a single work's Stage 3A audit record -> status in {'PASS', 'FAIL', 'INVALID'}.

    WP-AL: ONLY slot_status == "COMPLETED" can proceed to schema & pass evaluation.
    """
    if slot_status != "COMPLETED":
        return {
            "status": "INVALID",
            "passed": False,
            "reasons": [f"INVALID:non_completed_slot_status:{slot_status!r}"],
        }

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
    expected_experiment_id: str | None = None,
    expected_instance_id: str | None = None,
    expected_stimulus_bundle_sha256: str | None = None,
    expected_work_sha256_map: dict[str, str] | None = None,
    require_raw_binding: bool = False,
) -> dict[str, Any]:
    """Evaluate a full 32-work Stage 3A audit round with strict WP-AK & WP-AL provenance binding."""
    if type(round_id) is not int or round_id < 1 or round_id > MAX_ROUNDS:
        raise GateS1GuardError(
            f"STAGE3A_ROUND_CAP_EXCEEDED: round_id={round_id!r} must be strict int in 1..{MAX_ROUNDS}"
        )
    if type(revision) is not str or not revision.strip():
        raise GateS1GuardError("STAGE3A_INVALID_REVISION: revision must be non-empty non-whitespace str")
    if not isinstance(works_records, list):
        raise GateS1GuardError("STAGE3A_INVALID_INPUT: works_records must be a list")

    api_calls_this_round = len(works_records)
    if api_calls_used_before + api_calls_this_round > STAGE3A_API_CAP:
        raise GateS1GuardError(
            f"STAGE3A_API_CAP_EXCEEDED: {api_calls_used_before}+{api_calls_this_round} > {STAGE3A_API_CAP}"
        )

    expected_keys = [f"{pid}__{cond}" for pid in EXPECTED_PROTOTYPES for cond in CONDITIONS]
    by_key: dict[str, dict[str, Any]] = {}
    seen_exp_ids: set[str] = set()
    seen_inst_ids: set[str] = set()
    seen_bundle_shas: set[str] = set()
    seen_expected_anons: set[str] = set()
    seen_response_anons: set[str] = set()

    for idx, item in enumerate(works_records):
        if not isinstance(item, dict):
            raise GateS1GuardError(f"STAGE3A_INVALID_INPUT: works_records[{idx}] must be dict")

        # WP-AK: All 10 wrapper fields are strictly required (zero default fallbacks!)
        for req in REQUIRED_WRAPPER_FIELDS:
            if req not in item:
                raise GateS1GuardError(
                    f"PROVENANCE_FIELD_MISSING: works_records[{idx}] missing required field '{req}'"
                )

        item_exp = item["experiment_id"]
        item_inst = item["experiment_instance_id"]
        item_rid = item["round_id"]
        item_rev = item["revision"]
        wk = item["work_key"]
        item_bsha = item["stimulus_bundle_sha256"]
        item_wsha = item["work_sha256"]
        item_exp_anon = item["expected_anonymous_id"]

        if type(item_exp) is not str or not item_exp.strip():
            raise GateS1GuardError(f"PROVENANCE_INVALID_EXPERIMENT_ID: works_records[{idx}]:{item_exp!r}")
        if expected_experiment_id is not None and item_exp != expected_experiment_id:
            raise GateS1GuardError(
                f"PROVENANCE_EXPERIMENT_ID_MISMATCH: {wk}: {item_exp!r} != {expected_experiment_id!r}"
            )
        seen_exp_ids.add(item_exp)

        if type(item_inst) is not str or not INSTANCE_ID_RE.fullmatch(item_inst):
            raise GateS1GuardError(f"PROVENANCE_INVALID_INSTANCE_ID: works_records[{idx}]:{item_inst!r}")
        if expected_instance_id is not None and item_inst != expected_instance_id:
            raise GateS1GuardError(
                f"PROVENANCE_INSTANCE_ID_MISMATCH: {wk}: {item_inst!r} != {expected_instance_id!r}"
            )
        seen_inst_ids.add(item_inst)

        if type(item_rid) is not int or item_rid < 1 or item_rid > MAX_ROUNDS:
            raise GateS1GuardError(
                f"PROVENANCE_INVALID_ROUND_ID: {wk}: round_id={item_rid!r} must be strict int 1..{MAX_ROUNDS}"
            )
        if type(item_rev) is not str or not item_rev.strip():
            raise GateS1GuardError(f"PROVENANCE_INVALID_REVISION: {wk}: revision={item_rev!r}")
        if item_rid != round_id or item_rev != revision:
            raise GateS1GuardError(
                f"CROSS_ROUND_CHERRY_PICKING_FORBIDDEN: work {wk!r} has "
                f"(round_id={item_rid!r}, revision={item_rev!r}) != ({round_id!r}, {revision!r})"
            )

        if type(item_bsha) is not str or not SHA256_HEX_RE.fullmatch(item_bsha):
            raise GateS1GuardError(f"PROVENANCE_INVALID_STIMULUS_BUNDLE_SHA256: {wk}:{item_bsha!r}")
        if expected_stimulus_bundle_sha256 is not None and item_bsha != expected_stimulus_bundle_sha256:
            raise GateS1GuardError(
                f"PROVENANCE_STIMULUS_BUNDLE_SHA256_MISMATCH: {wk}: {item_bsha} != {expected_stimulus_bundle_sha256}"
            )
        seen_bundle_shas.add(item_bsha)

        if type(item_wsha) is not str or not SHA256_HEX_RE.fullmatch(item_wsha):
            raise GateS1GuardError(f"PROVENANCE_INVALID_WORK_SHA256: {wk}:{item_wsha!r}")
        if expected_work_sha256_map is not None:
            exp_wsha = expected_work_sha256_map.get(wk)
            if exp_wsha is None or item_wsha != exp_wsha:
                raise GateS1GuardError(
                    f"WORK_SHA256_MISMATCH: {wk}: {item_wsha} != {exp_wsha}"
                )

        exp_sid = f"stage3a::r{round_id}::{wk}"
        if type(item["slot_id"]) is not str or item["slot_id"] != exp_sid:
            raise GateS1GuardError(
                f"PROVENANCE_SLOT_ID_MISMATCH: {wk}: {item['slot_id']!r} != {exp_sid!r}"
            )

        # WP-AU: If terminal_status is present on wrapper, enforce strict match with slot_status & whitelist
        if "terminal_status" in item:
            t_st = item["terminal_status"]
            s_st = item["slot_status"]
            if t_st not in ("COMPLETED", "INVALID", "UNKNOWN") or s_st != t_st:
                raise GateS1GuardError(
                    f"STAGE3A_TERMINAL_STATUS_MISMATCH: {wk}: slot_status={s_st!r} != terminal_status={t_st!r}"
                )

        ok_raw, raw_errs = verify_raw_and_parsed_binding(item, require_raw_binding=require_raw_binding)
        if not ok_raw:
            raise GateS1GuardError("RAW_PARSED_INTEGRITY_ERROR: " + "; ".join(raw_errs))

        if type(wk) is not str or wk in by_key:
            raise GateS1GuardError(f"STAGE3A_DUPLICATE_OR_INVALID_WORK_KEY_IN_ROUND: {wk!r}")
        by_key[wk] = item

        if _is_valid_anon_id(item_exp_anon):
            if item_exp_anon in seen_expected_anons:
                raise GateS1GuardError(
                    f"DUPLICATE_ANONYMOUS_ID_IN_ROUND: expected_anonymous_id={item_exp_anon} on {wk}"
                )
            seen_expected_anons.add(item_exp_anon)

        rec = item.get("stage3a_record")
        if isinstance(rec, dict):
            raid = rec.get("anonymous_id")
            if _is_valid_anon_id(raid):
                if raid in seen_response_anons:
                    raise GateS1GuardError(
                        f"DUPLICATE_ANONYMOUS_ID_IN_ROUND: response anonymous_id={raid} on {wk}"
                    )
                seen_response_anons.add(raid)

    if len(seen_exp_ids) != 1:
        raise GateS1GuardError(f"PROVENANCE_MIXED_EXPERIMENT_IDS: {sorted(seen_exp_ids)}")
    if len(seen_inst_ids) != 1:
        raise GateS1GuardError(f"PROVENANCE_MIXED_INSTANCE_IDS: {sorted(seen_inst_ids)}")
    if len(seen_bundle_shas) != 1:
        raise GateS1GuardError(f"PROVENANCE_MIXED_STIMULUS_BUNDLES: {sorted(seen_bundle_shas)}")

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
        ptext = puzzles_by_key.get(wk) if puzzles_by_key is not None else item.get("puzzle")
        wres = evaluate_work_stage3a(
            condition_id=cond,
            record=item["stage3a_record"],
            expected_anonymous_id=item["expected_anonymous_id"],
            slot_status=item["slot_status"],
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
        # Delta_D_truth_p is diagnostic only (negative value recorded, does NOT independently fail round)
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
        "experiment_id": next(iter(seen_exp_ids)),
        "experiment_instance_id": next(iter(seen_inst_ids)),
        "stimulus_bundle_sha256": next(iter(seen_bundle_shas)),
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
    series_exp_id: str | None = None
    series_inst_id: str | None = None

    for idx, sub in enumerate(round_submissions):
        expected_rid = idx + 1
        if accepted_round_id is not None:
            raise GateS1GuardError(
                f"POST_PASS_ADDITIONAL_ROUND_FORBIDDEN: round {accepted_round_id} already passed; "
                f"cannot execute additional round {sub.get('round_id')}"
            )
        rid = sub.get("round_id")
        if type(rid) is not int or rid != expected_rid:
            raise GateS1GuardError(
                f"STAGE3A_NON_SEQUENTIAL_ROUND_ID: expected strict int {expected_rid}, got {rid!r}"
            )
        rev = sub.get("revision")
        if type(rev) is not str or not rev.strip():
            raise GateS1GuardError(
                f"STAGE3A_INVALID_REVISION: round {rid} requires non-empty non-whitespace revision"
            )
        if rid > 1:
            reason = sub.get("revision_reason", "")
            if type(reason) is not str or not reason.strip():
                raise GateS1GuardError(
                    f"STAGE3A_MISSING_REVISION_REASON: round {rid} requires non-empty revision_reason"
                )
        rep = evaluate_round_stage3a(
            round_id=rid,
            revision=rev,
            works_records=sub.get("works_records", []),
            api_calls_used_before=cumulative_calls,
            puzzles_by_key=sub.get("puzzles_by_key"),
            expected_experiment_id=sub.get("expected_experiment_id", series_exp_id),
            expected_instance_id=sub.get("expected_instance_id", series_inst_id),
            expected_stimulus_bundle_sha256=sub.get("expected_stimulus_bundle_sha256"),
            expected_work_sha256_map=sub.get("expected_work_sha256_map"),
        )
        if series_exp_id is None:
            series_exp_id = rep["experiment_id"]
            series_inst_id = rep["experiment_instance_id"]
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
        "experiment_id": series_exp_id or "",
        "experiment_instance_id": series_inst_id or "",
        "decision": decision,
        "accepted_round_id": accepted_round_id,
        "accepted_revision": accepted_revision,
        "rounds_executed": len(round_reports),
        "cumulative_api_calls": cumulative_calls,
        "stage3a_api_cap": STAGE3A_API_CAP,
        "round_reports": round_reports,
    }
