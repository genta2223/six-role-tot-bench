#!/usr/bin/env python3
"""Whitelist-only payload builders and leak guards for JCREATIVE_02 Phase 2 V2."""

from __future__ import annotations

import re
import secrets
from typing import Any

FORBIDDEN_KEYS = {
    "condition_id",
    "factor_i",
    "factor_d",
    "d_emotion_seed",
    "shared_truth_d_off",
    "shared_truth_d_on",
    "work_lock_recommendation",
    "manipulation_check",
    "k_code",
    "K_primary",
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

FORBIDDEN_VALUE_PATTERNS = [
    re.compile(r"\b(?:C00|C01|C10|C11)\b"),
    re.compile(r"\b(?:I_HIGH|I_LOW|D_ON|D_OFF)\b"),
]


def issue_anonymous_id(prefix: str = "ANON") -> str:
    """Issue a cryptographically random anonymous ID decoupled from condition/prototype."""
    clean_prefix = re.sub(r"[^A-Z0-9_]", "", prefix.upper()) or "ANON"
    return f"{clean_prefix}_{secrets.token_hex(6).upper()}"


def _scan_obj(obj: Any, path: str, findings: list[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            k_str = str(k)
            next_path = f"{path}.{k_str}" if path else k_str
            if k_str in FORBIDDEN_KEYS:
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
    """Raise ValueError if any forbidden key or condition token is present."""
    findings: list[str] = []
    _scan_obj(payload, "", findings)
    if findings:
        joined = "; ".join(findings)
        raise ValueError(f"Leak detected in {stage_name} payload: {joined}")


def build_stage2_payload(anonymous_id: str, work: dict[str, Any]) -> dict[str, Any]:
    """Stage 2 (solver): strictly anonymous_id + puzzle only (no truth/condition)."""
    payload = {
        "anonymous_id": str(anonymous_id),
        "puzzle": str(work["puzzle"]),
    }
    check_no_forbidden_leak(payload, "Stage2")
    return payload


def build_stage3a_payload(
    anonymous_id: str,
    work: dict[str, Any],
    prototype_spec: dict[str, Any],
) -> dict[str, Any]:
    """Stage 3A (Work Lock): anonymous_id + puzzle + truth + checklist only."""
    payload = {
        "anonymous_id": str(anonymous_id),
        "puzzle": str(work["puzzle"]),
        "truth": str(work["truth"]),
        "prototype_checklist": {
            "core_truth": str(prototype_spec["core_truth"]),
            "required_clues": [str(x) for x in prototype_spec["required_clues"]],
            "high_info_elements": [str(x) for x in prototype_spec["high_info_elements"]],
            "low_info_omissions": [str(x) for x in prototype_spec["low_info_omissions"]],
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
    """Stage 3B (blind K classification): anonymous_id + puzzle + core_atoms + solver_log."""
    payload = {
        "anonymous_id": str(anonymous_id),
        "puzzle": str(work["puzzle"]),
        "core_atoms": {
            "required_atoms": [
                {
                    "atom_id": str(a["atom_id"]),
                    "description": str(a["description"]),
                    "is_decisive": bool(a["is_decisive"]),
                }
                for a in core_atoms_entry["required_atoms"]
            ],
            "decisive_atom_ids": [str(x) for x in core_atoms_entry["decisive_atom_ids"]],
            "accepted_alternatives": [
                str(x) for x in core_atoms_entry["accepted_alternatives"]
            ],
            "non_hits": [str(x) for x in core_atoms_entry["non_hits"]],
        },
        "solver_log": {
            "primary_hypothesis": str(solver_log.get("primary_hypothesis", "")),
            "secondary_hypothesis": str(solver_log.get("secondary_hypothesis", "")),
            "first_yes_no_question": str(solver_log.get("first_yes_no_question", "")),
            "suspected_hidden_assumption": str(
                solver_log.get("suspected_hidden_assumption", "")
            ),
            "solvability_flag": str(solver_log.get("solvability_flag", "SOLVABLE")),
            "insufficient_info_reason": str(
                solver_log.get("insufficient_info_reason", "")
            ),
        },
    }
    check_no_forbidden_leak(payload, "Stage3B")
    return payload


def build_stage4a_payload(anonymous_id: str, work: dict[str, Any]) -> dict[str, Any]:
    """Stage 4A (post-reveal U0 quality): anonymous_id + puzzle + truth only."""
    payload = {
        "anonymous_id": str(anonymous_id),
        "puzzle": str(work["puzzle"]),
        "truth": str(work["truth"]),
    }
    check_no_forbidden_leak(payload, "Stage4A")
    return payload


def build_stage4b_payload(anonymous_id: str, work: dict[str, Any]) -> dict[str, Any]:
    """Stage 4B (independent U2 warmth): anonymous_id + puzzle + truth only."""
    payload = {
        "anonymous_id": str(anonymous_id),
        "puzzle": str(work["puzzle"]),
        "truth": str(work["truth"]),
    }
    check_no_forbidden_leak(payload, "Stage4B")
    return payload
