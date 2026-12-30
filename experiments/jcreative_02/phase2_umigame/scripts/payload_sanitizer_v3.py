#!/usr/bin/env python3
"""Strict whitelist payload builders and leak guards for JCREATIVE_02 Phase 2 (V3.6 inherited)."""

from __future__ import annotations

import re
import secrets
from typing import Any


class PayloadSanitizationError(ValueError):
    """Raised when payload types, required fields, or blind boundaries fail."""


ANON_ID_PREFIX = "ANON_"
ANON_ID_RE = re.compile(r"^ANON_[0-9A-F]{12}$")

FORBIDDEN_KEYS = {
    "condition_id",
    "factor_i",
    "factor_d",
    "I_HIGH",
    "I_LOW",
    "D_ON",
    "D_OFF",
    "d_emotion_seed",
    "shared_truth_d_off",
    "shared_truth_d_on",
    "work_lock_recommendation",
    "manipulation_check",
    "k_code",
    "K_primary",
    "K_secondary",
    "K_best2",
    "u0",
    "u0_note",
    "aha_satisfaction_1to5",
    "overall_quality_1to5",
    "u2",
    "u2_note",
    "emotional_warmth_1to5",
    "prototype_id",
}

# Case-insensitive & non-\b-bound patterns to catch Japanese-adjacent tokens,
# lowercase variants (c01, i_high), and suffixed prototype IDs (P2_U04__foo).
FORBIDDEN_VALUE_PATTERNS = [
    re.compile(r"C(?:00|01|10|11)_I_(?:HIGH|LOW)_D_(?:OFF|ON)", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])C(?:00|01|10|11)(?![A-Za-z0-9_])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])I_(?:HIGH|LOW)(?![A-Za-z0-9_])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])D_(?:ON|OFF)(?![A-Za-z0-9_])", re.IGNORECASE),
    re.compile(r"P2_U0[1-8]", re.IGNORECASE),
]

VALID_SOLVABILITY_FLAGS = {"SOLVABLE", "INSUFFICIENT_INFO"}


def issue_anonymous_id(existing_ids: set[str] | None = None) -> str:
    """Issue a unique production anonymous ID matching ^ANON_[0-9A-F]{12}$."""
    for _ in range(1000):
        cand = f"{ANON_ID_PREFIX}{secrets.token_hex(6).upper()}"
        if existing_ids is None or cand not in existing_ids:
            if existing_ids is not None:
                existing_ids.add(cand)
            return cand
    raise PayloadSanitizationError("Failed to issue unique anonymous_id")


def validate_anonymous_id(anonymous_id: Any) -> str:
    if not isinstance(anonymous_id, str) or not ANON_ID_RE.fullmatch(anonymous_id):
        raise PayloadSanitizationError(
            f"Invalid anonymous_id format (expected ANON_<12HEX>): {anonymous_id!r}"
        )
    return anonymous_id


def issue_stage_anonymous_ids(item_keys: list[str]) -> dict[str, str]:
    """Re-issue fresh unique anonymous IDs for a stage."""
    seen: set[str] = set()
    mapping: dict[str, str] = {}
    for key in item_keys:
        if key in mapping:
            raise PayloadSanitizationError(f"Duplicate item key in stage: {key}")
        mapping[key] = issue_anonymous_id(seen)
    return mapping


def _require_str(val: Any, field: str, allow_empty: bool = False) -> str:
    if not isinstance(val, str):
        raise PayloadSanitizationError(f"Field '{field}' must be str, got {type(val).__name__}")
    if not allow_empty and not val.strip():
        raise PayloadSanitizationError(f"Field '{field}' must be non-empty str")
    return val


def _require_bool(val: Any, field: str) -> bool:
    if type(val) is not bool:
        raise PayloadSanitizationError(f"Field '{field}' must be bool, got {type(val).__name__}")
    return val


def _require_str_list(val: Any, field: str) -> list[str]:
    if not isinstance(val, list):
        raise PayloadSanitizationError(f"Field '{field}' must be list[str], got {type(val).__name__}")
    out: list[str] = []
    for idx, item in enumerate(val):
        out.append(_require_str(item, f"{field}[{idx}]", allow_empty=False))
    return out


def _scan_obj(obj: Any, path: str, findings: list[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str):
                findings.append(f"Non-string key at {path}: {type(k).__name__}")
                continue
            next_path = f"{path}.{k}" if path else k
            if k in FORBIDDEN_KEYS or k.lower() in {fk.lower() for fk in FORBIDDEN_KEYS}:
                findings.append(f"Forbidden key at {next_path}")
            _scan_obj(v, next_path, findings)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _scan_obj(item, f"{path}[{idx}]", findings)
    elif isinstance(obj, str):
        for pat in FORBIDDEN_VALUE_PATTERNS:
            if pat.search(obj):
                findings.append(f"Forbidden token ({pat.pattern}) in value at {path}")


def check_no_forbidden_leak(payload: dict[str, Any], stage_name: str) -> None:
    """Raise PayloadSanitizationError if any forbidden key or token is present."""
    if not isinstance(payload, dict):
        raise PayloadSanitizationError(f"{stage_name} payload must be dict")
    findings: list[str] = []
    _scan_obj(payload, "", findings)
    if findings:
        raise PayloadSanitizationError(
            f"Leak detected in {stage_name} payload: {'; '.join(findings)}"
        )


def validate_solver_log(solver_log: Any) -> tuple[bool, dict[str, str], list[str]]:
    """Validate Stage 2 solver_log strictly without silent defaults."""
    reasons: list[str] = []
    if not isinstance(solver_log, dict):
        return False, {}, ["solver_log must be a dict"]

    required_non_empty = [
        "primary_hypothesis",
        "first_yes_no_question",
        "suspected_hidden_assumption",
    ]
    out: dict[str, str] = {}
    for key in required_non_empty:
        val = solver_log.get(key)
        if not isinstance(val, str) or not val.strip():
            reasons.append(f"missing_or_empty:{key}")
        else:
            out[key] = val

    sec = solver_log.get("secondary_hypothesis")
    if not isinstance(sec, str):
        reasons.append("invalid_type:secondary_hypothesis")
    else:
        out["secondary_hypothesis"] = sec

    flag = solver_log.get("solvability_flag")
    if not isinstance(flag, str) or flag not in VALID_SOLVABILITY_FLAGS:
        reasons.append(f"invalid_solvability_flag:{flag!r}")
    else:
        out["solvability_flag"] = flag

    insuff = solver_log.get("insufficient_info_reason")
    if not isinstance(insuff, str):
        reasons.append("invalid_type:insufficient_info_reason")
    else:
        out["insufficient_info_reason"] = insuff
        if flag == "INSUFFICIENT_INFO" and not insuff.strip():
            reasons.append("missing_insufficient_info_reason")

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
    """Stage 3A (Work Lock): includes decisive_atoms_descriptions and approved_world_facts."""
    if not isinstance(work, dict) or not isinstance(prototype_spec, dict):
        raise PayloadSanitizationError("work and prototype_spec must be dict")

    ws = prototype_spec.get("world_state")
    if not isinstance(ws, dict):
        raise PayloadSanitizationError("prototype_spec.world_state must be dict")
    approved_facts = _require_str_list(ws.get("facts"), "world_state.facts")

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
            "required_clues": _require_str_list(
                prototype_spec.get("required_clues"), "required_clues"
            ),
            "high_info_elements": _require_str_list(
                prototype_spec.get("high_info_elements"), "high_info_elements"
            ),
            "low_info_omissions": _require_str_list(
                prototype_spec.get("low_info_omissions"), "low_info_omissions"
            ),
            "decisive_atoms_descriptions": decisive_descs,
            "approved_world_facts": approved_facts,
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
