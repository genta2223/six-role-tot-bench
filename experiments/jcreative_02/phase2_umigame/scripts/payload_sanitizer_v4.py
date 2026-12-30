#!/usr/bin/env python3
"""Strict whitelist payload builders and Stage 3A fact-scope alignment for JCREATIVE_02 Phase 2 V4.0."""

from __future__ import annotations

import re
import secrets
from typing import Any

ANON_ID_PREFIX = "ANON_"
ANON_ID_RE = re.compile(r"^ANON_[0-9A-F]{12}$")

ALLOWED_EVIDENCE_CATEGORIES = {
    "TIME_OR_FREQUENCY",
    "LOCATION_OR_SCALE",
    "ACTOR_OR_RELATION",
    "ACTION_OR_REACTION",
    "OBJECT_OR_EQUIPMENT",
    "PSYCHOLOGICAL_STATE",
    "DOMAIN_OR_OCCUPATION",
    "OTHER_FACT",
}

FORBIDDEN_KEYS = {
    "condition_id",
    "factor_i",
    "factor_d",
    "i_high",
    "i_low",
    "d_on",
    "d_off",
    "d_emotion_seed",
    "prototype_id",
    "category",
    "originality_check",
    "shared_truth_d_off",
    "shared_truth_d_on",
    "work_lock_recommendation",
    "manipulation_check",
    "k_code",
    "k_primary",
    "k_secondary",
    "k_best2",
    "u0",
    "u0_note",
    "aha_satisfaction_1to5",
    "overall_quality_1to5",
    "u2",
    "u2_note",
    "emotional_warmth_1to5",
    "solver_model",
    "model_version",
    "stage4a_scores",
    "stage4b_scores",
    "stage3a_scores",
    "stage3b_scores",
    "k_label",
}

# Case-insensitive & non-\b-bound patterns to catch Japanese-adjacent tokens,
# lowercase variants (c01, i_high), and suffixed prototype IDs (P2_U04__foo).
FORBIDDEN_VALUE_PATTERNS = [
    re.compile(r"C(?:00|01|10|11)_I_(?:HIGH|LOW)_D_(?:OFF|ON)", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])C(?:00|01|10|11)(?![A-Za-z0-9_])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])I_(?:HIGH|LOW)(?![A-Za-z0-9_])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])D_(?:ON|OFF)(?![A-Za-z0-9_])", re.IGNORECASE),
    re.compile(r"P2_U0[1-8]", re.IGNORECASE),
    re.compile(r"gemini-3\.5-flash", re.IGNORECASE),
    re.compile(r"gemini-4-helium", re.IGNORECASE),
]

VALID_SOLVABILITY_FLAGS = {"SOLVABLE", "INSUFFICIENT_INFO"}

STAGE3A_FACT_SCOPE_RULES = (
    "4区分: (1) approved_puzzle_facts は問題文掲載承認済み共通事実（未承認細部に非計上）, "
    "(2) high_info_elements は高開示専用手掛かり（high_info_elements_present_count のみ計上し "
    "new_factual_details_count へ二重計上しない）, "
    "(3) STYLE_ONLY（既存事実の構文・接続・情緒的語調のみ）は未承認細部に非計上, "
    "(4) 上記いずれにも該当しない未承認細部のみ new_factual_details_count と "
    "new_factual_details_evidence（puzzle 実在 span 必須）へ計上する。"
)


class PayloadSanitizationError(ValueError):
    """Raised when payload types, required fields, or blind boundaries fail."""


def issue_anonymous_id() -> str:
    return f"{ANON_ID_PREFIX}{secrets.token_hex(6).upper()}"


def validate_anonymous_id(anon_id: Any) -> str:
    if not isinstance(anon_id, str) or not ANON_ID_RE.fullmatch(anon_id):
        raise PayloadSanitizationError(f"Invalid anonymous_id: {anon_id!r}")
    return anon_id


def issue_stage_anonymous_ids(item_keys: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    used: set[str] = set()
    for key in item_keys:
        aid = issue_anonymous_id()
        while aid in used:
            aid = issue_anonymous_id()
        used.add(aid)
        out[key] = aid
    return out


def _require_str(val: Any, field: str, allow_empty: bool = False) -> str:
    if not isinstance(val, str):
        raise PayloadSanitizationError(f"Field '{field}' must be str, got {type(val).__name__}")
    if not allow_empty and not val.strip():
        raise PayloadSanitizationError(f"Field '{field}' must be non-empty str")
    return val


def _require_str_list(val: Any, field: str, allow_empty: bool = False) -> list[str]:
    if not isinstance(val, list):
        raise PayloadSanitizationError(f"Field '{field}' must be list[str], got {type(val).__name__}")
    if not allow_empty and len(val) == 0:
        raise PayloadSanitizationError(f"Field '{field}' must be non-empty list[str]")
    out: list[str] = []
    for i, item in enumerate(val):
        out.append(_require_str(item, f"{field}[{i}]"))
    return out


def _require_bool(val: Any, field: str) -> bool:
    if type(val) is not bool:
        raise PayloadSanitizationError(f"Field '{field}' must be bool, got {type(val).__name__}")
    return val


def _walk_and_check_leaks(obj: Any, path: str = "root") -> list[str]:
    violations: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str):
                violations.append(f"Non-string key at {path}")
                continue
            if k.lower() in FORBIDDEN_KEYS:
                violations.append(f"Forbidden key '{k}' at {path}")
            violations.extend(_walk_and_check_leaks(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            violations.extend(_walk_and_check_leaks(item, f"{path}[{idx}]"))
    elif isinstance(obj, str):
        for pat in FORBIDDEN_VALUE_PATTERNS:
            if pat.search(obj):
                violations.append(f"Forbidden token ({pat.pattern}) in value at {path}")
    return violations


def check_no_forbidden_leak(payload: dict[str, Any], stage_name: str) -> None:
    if not isinstance(payload, dict):
        raise PayloadSanitizationError(f"{stage_name} payload must be a dict")
    violations = _walk_and_check_leaks(payload)
    if violations:
        raise PayloadSanitizationError(
            f"Leak detected in {stage_name} payload: {'; '.join(violations)}"
        )


def validate_solver_log(solver_log: Any) -> tuple[bool, dict[str, Any], list[str]]:
    """Strict Stage 2 solver log validator: missing/invalid fields -> INVALID."""
    if not isinstance(solver_log, dict):
        return False, {}, ["solver_log_not_dict"]

    reasons: list[str] = []
    out: dict[str, Any] = {}

    for req_field in ("primary_hypothesis", "first_yes_no_question"):
        val = solver_log.get(req_field)
        if not isinstance(val, str) or not val.strip():
            reasons.append(f"missing_or_empty:{req_field}")
        else:
            out[req_field] = val.strip()

    for opt_field in ("secondary_hypothesis", "suspected_hidden_assumption", "insufficient_info_reason"):
        val = solver_log.get(opt_field, "")
        if not isinstance(val, str):
            reasons.append(f"non_str:{opt_field}")
        else:
            out[opt_field] = val.strip()

    flag = solver_log.get("solvability_flag")
    if not isinstance(flag, str) or flag not in VALID_SOLVABILITY_FLAGS:
        reasons.append(f"invalid_solvability_flag:{flag!r}")
    else:
        out["solvability_flag"] = flag

    if reasons:
        return False, {}, reasons
    return True, out, []


def build_stage2_payload(anonymous_id: str, work: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(work, dict):
        raise PayloadSanitizationError("work must be dict")
    payload = {
        "anonymous_id": validate_anonymous_id(anonymous_id),
        "puzzle": _require_str(work.get("puzzle"), "puzzle"),
    }
    check_no_forbidden_leak(payload, "Stage2")
    return payload


def build_stage3a_payload(
    anonymous_id: str,
    work: dict[str, Any],
    prototype_spec: dict[str, Any],
    core_atoms_entry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Stage 3A (Work Lock, V4.0): aligned approved_puzzle_facts + fact_scope_rules, strictly blind."""
    if not isinstance(work, dict) or not isinstance(prototype_spec, dict):
        raise PayloadSanitizationError("work and prototype_spec must be dict")

    ws = prototype_spec.get("world_state")
    if not isinstance(ws, dict):
        raise PayloadSanitizationError("prototype_spec.world_state must be dict")
    approved_facts = _require_str_list(ws.get("facts"), "world_state.facts")
    req_clues = _require_str_list(prototype_spec.get("required_clues"), "required_clues")

    # Unified common puzzle-publishable facts (deduplicated, preserving order)
    approved_puzzle_facts: list[str] = []
    seen_f: set[str] = set()
    for f in req_clues + approved_facts:
        if f not in seen_f:
            seen_f.add(f)
            approved_puzzle_facts.append(f)

    decisive_descs: list[str] = []
    if core_atoms_entry is not None:
        if not isinstance(core_atoms_entry, dict):
            raise PayloadSanitizationError("core_atoms_entry must be dict")
        raw_atoms = core_atoms_entry.get("required_atoms")
        if not isinstance(raw_atoms, list) or not raw_atoms:
            raise PayloadSanitizationError("core_atoms_entry.required_atoms must be non-empty list")
        for idx, atom in enumerate(raw_atoms):
            if not isinstance(atom, dict):
                raise PayloadSanitizationError(f"required_atoms[{idx}] must be dict")
            if _require_bool(atom.get("is_decisive"), f"required_atoms[{idx}].is_decisive"):
                decisive_descs.append(
                    _require_str(atom.get("description"), f"required_atoms[{idx}].description")
                )

    payload = {
        "anonymous_id": validate_anonymous_id(anonymous_id),
        "puzzle": _require_str(work.get("puzzle"), "puzzle"),
        "truth": _require_str(work.get("truth"), "truth"),
        "prototype_checklist": {
            "core_truth": _require_str(prototype_spec.get("core_truth"), "core_truth"),
            "required_clues": req_clues,
            "high_info_elements": _require_str_list(
                prototype_spec.get("high_info_elements"), "high_info_elements"
            ),
            "low_info_omissions": _require_str_list(
                prototype_spec.get("low_info_omissions"), "low_info_omissions"
            ),
            "decisive_atoms_descriptions": decisive_descs,
            "approved_world_facts": approved_facts,
            "approved_puzzle_facts": approved_puzzle_facts,
            "fact_scope_rules": STAGE3A_FACT_SCOPE_RULES,
        },
    }
    check_no_forbidden_leak(payload, "Stage3A")
    return payload


def build_stage3b_payload(
    anonymous_id: str,
    work: dict[str, Any],
    core_atoms_entry: dict[str, Any],
    solver_log: dict[str, Any],
) -> dict[str, Any]:
    """Stage 3B (blind K classification): forwards boundary_rules strictly."""
    if (
        not isinstance(work, dict)
        or not isinstance(core_atoms_entry, dict)
        or not isinstance(solver_log, dict)
    ):
        raise PayloadSanitizationError("work, core_atoms_entry, solver_log must be dict")

    is_valid, clean_log, reasons = validate_solver_log(solver_log)
    if not is_valid:
        raise PayloadSanitizationError(
            f"INVALID solver_log (do not default to SOLVABLE): {', '.join(reasons)}"
        )

    raw_atoms = core_atoms_entry.get("required_atoms")
    if not isinstance(raw_atoms, list) or len(raw_atoms) == 0:
        raise PayloadSanitizationError("required_atoms must be non-empty list")
    clean_atoms = []
    for idx, atom in enumerate(raw_atoms):
        if not isinstance(atom, dict):
            raise PayloadSanitizationError(f"required_atoms[{idx}] must be dict")
        clean_atoms.append(
            {
                "atom_id": _require_str(atom.get("atom_id"), f"required_atoms[{idx}].atom_id"),
                "description": _require_str(
                    atom.get("description"), f"required_atoms[{idx}].description"
                ),
                "is_decisive": _require_bool(
                    atom.get("is_decisive"), f"required_atoms[{idx}].is_decisive"
                ),
            }
        )

    payload = {
        "anonymous_id": validate_anonymous_id(anonymous_id),
        "puzzle": _require_str(work.get("puzzle"), "puzzle"),
        "core_atoms": {
            "required_atoms": clean_atoms,
            "decisive_atom_ids": _require_str_list(
                core_atoms_entry.get("decisive_atom_ids"), "decisive_atom_ids"
            ),
            "accepted_alternatives": _require_str_list(
                core_atoms_entry.get("accepted_alternatives"), "accepted_alternatives"
            ),
            "boundary_rules": _require_str(
                core_atoms_entry.get("boundary_rules"), "boundary_rules"
            ),
            "non_hits": _require_str_list(core_atoms_entry.get("non_hits"), "non_hits"),
        },
        "solver_log": clean_log,
    }
    check_no_forbidden_leak(payload, "Stage3B")
    return payload


def build_stage4a_payload(anonymous_id: str, work: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(work, dict):
        raise PayloadSanitizationError("work must be dict")
    payload = {
        "anonymous_id": validate_anonymous_id(anonymous_id),
        "puzzle": _require_str(work.get("puzzle"), "puzzle"),
        "truth": _require_str(work.get("truth"), "truth"),
    }
    check_no_forbidden_leak(payload, "Stage4A")
    return payload


def build_stage4b_payload(anonymous_id: str, work: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(work, dict):
        raise PayloadSanitizationError("work must be dict")
    payload = {
        "anonymous_id": validate_anonymous_id(anonymous_id),
        "puzzle": _require_str(work.get("puzzle"), "puzzle"),
        "truth": _require_str(work.get("truth"), "truth"),
    }
    check_no_forbidden_leak(payload, "Stage4B")
    return payload
