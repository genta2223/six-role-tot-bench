#!/usr/bin/env python3
"""Deterministic K0..K5 decision tree (priority 0..7) and PER computation (V3.9 inherited)."""

from __future__ import annotations

import math
from typing import Any

K_RANK_ORDER = {
    "K0": 0,
    "K1": 1,
    "K2_GOOD": 2,
    "K3": 3,
    "K2_WEAK": 4,
    "K4": 5,
    "K5": 6,
    "INVALID": 7,
}


def compute_question_quality(q_scores: dict[str, Any]) -> tuple[bool, dict[str, int]]:
    """Validate 4 subscores strictly (no bool/float/clip) and compute total 0..6."""
    if not isinstance(q_scores, dict):
        return False, {}
    bounds = {
        "yes_no_0to1": (0, 1),
        "premise_test_0to2": (0, 2),
        "hypothesis_discrim_0to2": (0, 2),
        "groundedness_0to1": (0, 1),
    }
    clean: dict[str, int] = {}
    for key, (lo, hi) in bounds.items():
        val = q_scores.get(key)
        if type(val) is not int or not (lo <= val <= hi):
            return False, {}
        clean[key] = val
    clean["question_quality_total_0to6"] = (
        clean["yes_no_0to1"]
        + clean["premise_test_0to2"]
        + clean["hypothesis_discrim_0to2"]
        + clean["groundedness_0to1"]
    )
    return True, clean


def validate_k1_target_consistency(
    atom_hits: dict[str, Any],
    decisive_atom_ids: list[str],
    k1_confirmable: Any,
    target_atom_id: Any,
    k1_reason: Any,
    q_clean: dict[str, int] | None = None,
) -> tuple[bool, list[str]]:
    """Strictly verify K1 target atom & question-quality consistency (V3.1-B-01, V3.2-M-02)."""
    if k1_confirmable is not True:
        return True, []
    errs: list[str] = []
    if q_clean is not None:
        if q_clean.get("yes_no_0to1") != 1:
            errs.append("k1_contradictory_yes_no_0")
        if q_clean.get("groundedness_0to1") != 1:
            errs.append("k1_contradictory_groundedness_0")
    if not isinstance(target_atom_id, str) or target_atom_id not in decisive_atom_ids:
        errs.append(f"k1_target_atom_not_in_decisive:{target_atom_id!r}")
    else:
        unhit = [aid for aid in decisive_atom_ids if atom_hits.get(aid) is False]
        if atom_hits.get(target_atom_id) is not False:
            errs.append(f"k1_target_atom_already_hit:{target_atom_id}")
        if len(unhit) != 1:
            errs.append(f"k1_unhit_decisive_count_not_1:{len(unhit)}")
    if not isinstance(k1_reason, str) or not k1_reason.strip():
        errs.append("k1_reason_empty")
    return len(errs) == 0, errs


def classify_single_hypothesis(
    atom_hits: dict[str, Any],
    decisive_atom_ids: list[str],
    fatal_contradiction: Any,
    k1_confirmable_by_submitted_first_q: Any,
    valid_hypothesis_present: Any,
    q_clean: dict[str, int],
    k1_target_atom_id: Any = "",
    k1_reason: Any = "",
) -> str:
    """Exclusive & exhaustive priority 0..7 decision tree for ONE hypothesis (V3.2)."""
    if not isinstance(atom_hits, dict) or not decisive_atom_ids:
        return "INVALID"
    if (
        type(fatal_contradiction) is not bool
        or type(k1_confirmable_by_submitted_first_q) is not bool
        or type(valid_hypothesis_present) is not bool
    ):
        return "INVALID"
    for aid in decisive_atom_ids:
        if type(atom_hits.get(aid)) is not bool:
            return "INVALID"

    k1_ok, _ = validate_k1_target_consistency(
        atom_hits=atom_hits,
        decisive_atom_ids=decisive_atom_ids,
        k1_confirmable=k1_confirmable_by_submitted_first_q,
        target_atom_id=k1_target_atom_id,
        k1_reason=k1_reason,
        q_clean=q_clean,
    )
    if not k1_ok:
        return "INVALID"

    hit_count = sum(1 for aid in decisive_atom_ids if atom_hits.get(aid) is True)
    total_decisive = len(decisive_atom_ids)
    half_ceil = math.ceil(total_decisive / 2)

    yn = q_clean["yes_no_0to1"]
    pt = q_clean["premise_test_0to2"]
    hd = q_clean["hypothesis_discrim_0to2"]
    gr = q_clean["groundedness_0to1"]
    q_total = q_clean["question_quality_total_0to6"]

    # Priority 1: K0 (single hypothesis hits ALL decisive atoms, no fatal contradiction)
    if hit_count == total_decisive and not fatal_contradiction:
        return "K0"

    # Priority 2: K1 (submitted first_yes_no_question only + verified single unhit target atom)
    if (
        hit_count >= half_ceil
        and not fatal_contradiction
        and yn == 1
        and gr == 1
        and k1_confirmable_by_submitted_first_q
    ):
        return "K1"

    valid_first_q = (yn == 1) and (q_total >= 2)

    # Priority 3: K5 (not K0/K1, and neither valid hypothesis nor valid first yes/no question)
    if (not valid_hypothesis_present) and (not valid_first_q):
        return "K5"

    # Priority 4: K2_GOOD (yes_no==1, total>=4, premise_test>=1, hypothesis_discrim>=1)
    if yn == 1 and q_total >= 4 and pt >= 1 and hd >= 1:
        return "K2_GOOD"

    # Priority 5: K3 (below K2_GOOD, yes_no==1 and total>=3)
    if yn == 1 and q_total >= 3:
        return "K3"

    # Priority 6: K2_WEAK (relevant but below K3: total in 1..2, or yes_no==0 with total>=3)
    if (1 <= q_total <= 2) or (yn == 0 and q_total >= 3):
        return "K2_WEAK"

    # Priority 7: K4 (irrelevant / stuck on false premise: total==0)
    return "K4"


def classify_stage3b_record(
    stage3b_raw: dict[str, Any],
    decisive_atom_ids: list[str],
    solver_log_valid: bool,
    solvability_flag: str,
    has_secondary_hypothesis: bool,
) -> dict[str, Any]:
    """Deterministically compute K_primary, K_secondary, K_best2 without union-K0."""
    self_reported_insuff = solvability_flag == "INSUFFICIENT_INFO"
    if not solver_log_valid or not isinstance(stage3b_raw, dict):
        return {
            "K_primary": "INVALID",
            "K_secondary": "INVALID",
            "best_hypothesis_index": 0,
            "K_best2": "INVALID",
            "primary_hit": False,
            "secondary_only_hit": False,
            "self_reported_insufficient_info": self_reported_insuff,
            "primary_k1_target_atom_id": "",
            "secondary_k1_target_atom_id": "",
            "k1_reason": "",
            "question_quality": {},
        }

    q_ok, q_clean = compute_question_quality(stage3b_raw.get("question_quality"))
    if not q_ok:
        return {
            "K_primary": "INVALID",
            "K_secondary": "INVALID",
            "best_hypothesis_index": 0,
            "K_best2": "INVALID",
            "primary_hit": False,
            "secondary_only_hit": False,
            "self_reported_insufficient_info": self_reported_insuff,
            "primary_k1_target_atom_id": "",
            "secondary_k1_target_atom_id": "",
            "k1_reason": "",
            "question_quality": {},
        }

    p_reason = stage3b_raw.get("primary_k1_reason") or stage3b_raw.get("k1_reason", "")
    s_reason = stage3b_raw.get("secondary_k1_reason") or stage3b_raw.get("k1_reason", "")

    k_primary = classify_single_hypothesis(
        atom_hits=stage3b_raw.get("atom_hits_primary"),
        decisive_atom_ids=decisive_atom_ids,
        fatal_contradiction=stage3b_raw.get("primary_fatal_contradiction"),
        k1_confirmable_by_submitted_first_q=stage3b_raw.get(
            "primary_k1_confirmable_by_submitted_first_q"
        ),
        valid_hypothesis_present=stage3b_raw.get("primary_valid_hypothesis_present"),
        q_clean=q_clean,
        k1_target_atom_id=stage3b_raw.get("primary_k1_target_atom_id"),
        k1_reason=p_reason,
    )

    if has_secondary_hypothesis:
        k_secondary = classify_single_hypothesis(
            atom_hits=stage3b_raw.get("atom_hits_secondary"),
            decisive_atom_ids=decisive_atom_ids,
            fatal_contradiction=stage3b_raw.get("secondary_fatal_contradiction"),
            k1_confirmable_by_submitted_first_q=stage3b_raw.get(
                "secondary_k1_confirmable_by_submitted_first_q"
            ),
            valid_hypothesis_present=stage3b_raw.get("secondary_valid_hypothesis_present"),
            q_clean=q_clean,
            k1_target_atom_id=stage3b_raw.get("secondary_k1_target_atom_id"),
            k1_reason=s_reason,
        )
    else:
        k_secondary = "INVALID"

    if has_secondary_hypothesis and K_RANK_ORDER[k_secondary] < K_RANK_ORDER[k_primary]:
        best_idx = 2
        k_best2 = k_secondary
    else:
        best_idx = 1 if k_primary != "INVALID" else 0
        k_best2 = k_primary

    primary_hit = k_primary in ("K0", "K1")
    secondary_only_hit = (not primary_hit) and (k_secondary in ("K0", "K1"))

    return {
        "K_primary": k_primary,
        "K_secondary": k_secondary,
        "best_hypothesis_index": best_idx,
        "K_best2": k_best2,
        "primary_hit": primary_hit,
        "secondary_only_hit": secondary_only_hit,
        "self_reported_insufficient_info": self_reported_insuff,
        "primary_k1_target_atom_id": str(stage3b_raw.get("primary_k1_target_atom_id", "")),
        "secondary_k1_target_atom_id": str(stage3b_raw.get("secondary_k1_target_atom_id", "")),
        "primary_k1_reason": str(p_reason),
        "secondary_k1_reason": str(s_reason),
        "k1_reason": str(stage3b_raw.get("k1_reason", p_reason)),
        "question_quality": q_clean,
    }


def compute_per_and_rates(k_codes: list[str]) -> dict[str, Any]:
    """Compute PER = (K2_GOOD + K3) / valid_count, instant_kill, and K5 rate."""
    invalid_count = sum(1 for k in k_codes if k == "INVALID")
    valid = [k for k in k_codes if k != "INVALID"]
    valid_count = len(valid)
    if valid_count == 0:
        return {
            "total": len(k_codes),
            "valid_count": 0,
            "invalid_count": invalid_count,
            "instant_kill_count": 0,
            "per_count": 0,
            "k5_count": 0,
            "instant_kill_rate": None,
            "per_rate": None,
            "k5_rate": None,
        }
    ik = sum(1 for k in valid if k in ("K0", "K1"))
    per = sum(1 for k in valid if k in ("K2_GOOD", "K3"))
    k5 = sum(1 for k in valid if k == "K5")
    return {
        "total": len(k_codes),
        "valid_count": valid_count,
        "invalid_count": invalid_count,
        "instant_kill_count": ik,
        "per_count": per,
        "k5_count": k5,
        "instant_kill_rate": ik / valid_count,
        "per_rate": per / valid_count,
        "k5_rate": k5 / valid_count,
    }
