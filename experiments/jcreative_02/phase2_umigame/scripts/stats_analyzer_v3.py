#!/usr/bin/env python3
"""Statistical analysis, exact sign-flip test, bootstrap, LOPO, and human 16-item sampler."""

from __future__ import annotations

import itertools
import math
import random
from typing import Any

DEFAULT_SEED = 20261230
DEFAULT_BOOTSTRAP_N = 100000
KNOWN_MECHANISM_PROTOTYPES = {"P2_U07", "P2_U08"}
CONDITIONS_4 = [
    "C00_I_HIGH_D_OFF",
    "C01_I_HIGH_D_ON",
    "C10_I_LOW_D_OFF",
    "C11_I_LOW_D_ON",
]


def compute_prototype_deltas(
    cell_values: dict[str, dict[str, float]],
) -> dict[str, dict[str, float]]:
    """Compute Delta_I, Delta_D, Delta_ID per prototype with fixed sign convention.

    cell_values: {prototype_id: {condition_id: float_metric}}
    Sign convention:
      Delta_I  = ((C00 + C01) - (C10 + C11)) / 2   (I_HIGH - I_LOW)
      Delta_D  = ((C01 + C11) - (C00 + C10)) / 2   (D_ON - D_OFF)
      Delta_ID = (C01 - C00) - (C11 - C10)         (interaction)
    """
    out: dict[str, dict[str, float]] = {}
    for pid in sorted(cell_values.keys()):
        c = cell_values[pid]
        c00 = float(c["C00_I_HIGH_D_OFF"])
        c01 = float(c["C01_I_HIGH_D_ON"])
        c10 = float(c["C10_I_LOW_D_OFF"])
        c11 = float(c["C11_I_LOW_D_ON"])
        out[pid] = {
            "Delta_I": ((c00 + c01) - (c10 + c11)) / 2.0,
            "Delta_D": ((c01 + c11) - (c00 + c10)) / 2.0,
            "Delta_ID": (c01 - c00) - (c11 - c10),
        }
    return out


def exact_sign_flip_test(deltas: list[float]) -> dict[str, Any]:
    """Dynamic exact 2^n_valid two-sided sign-flip randomization test.

    Assumes sign symmetry of prototype-level paired differences under H0.
    """
    n = len(deltas)
    if n == 0:
        return {
            "n_valid": 0,
            "n_permutations": 0,
            "mean_delta": None,
            "p_value_two_sided": None,
            "assumption": "sign_symmetry_under_H0",
        }
    obs_abs = abs(sum(deltas))
    n_perm = 1 << n
    extreme = 0
    for signs in itertools.product((-1.0, 1.0), repeat=n):
        stat = abs(sum(s * d for s, d in zip(signs, deltas)))
        if stat >= obs_abs - 1e-12:
            extreme += 1
    return {
        "n_valid": n,
        "n_permutations": n_perm,
        "mean_delta": sum(deltas) / n,
        "p_value_two_sided": extreme / n_perm,
        "assumption": "sign_symmetry_under_H0",
    }


def holm_bonferroni(p_values: dict[str, float], alpha: float = 0.05) -> dict[str, dict[str, Any]]:
    """Holm-Bonferroni step-down multiplicity correction."""
    items = sorted(p_values.items(), key=lambda kv: kv[1])
    m = len(items)
    results: dict[str, dict[str, Any]] = {}
    running_max = 0.0
    rejected_all_prev = True
    for rank_idx, (name, raw_p) in enumerate(items):
        adj = min(1.0, raw_p * (m - rank_idx))
        if adj < running_max:
            adj = running_max
        else:
            running_max = adj
        reject = rejected_all_prev and (adj <= alpha)
        if not reject:
            rejected_all_prev = False
        results[name] = {
            "raw_p": raw_p,
            "adjusted_p": adj,
            "reject_h0": reject,
            "alpha": alpha,
        }
    return results


def prototype_block_bootstrap(
    deltas: list[float],
    n_resamples: int = DEFAULT_BOOTSTRAP_N,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Prototype-block percentile 95% bootstrap CI (default 100,000 resamples)."""
    n = len(deltas)
    if n == 0:
        return {"mean": None, "ci_low": None, "ci_high": None, "n_resamples": 0, "seed": seed}
    rng = random.Random(seed)
    means = [0.0] * n_resamples
    inv_n = 1.0 / n
    for i in range(n_resamples):
        acc = 0.0
        for _ in range(n):
            acc += deltas[rng.randrange(n)]
        means[i] = acc * inv_n
    means.sort()
    lo_idx = int(0.025 * (n_resamples - 1))
    hi_idx = int(0.975 * (n_resamples - 1))
    return {
        "mean": sum(deltas) * inv_n,
        "ci_low": means[lo_idx],
        "ci_high": means[hi_idx],
        "n_resamples": n_resamples,
        "seed": seed,
        "method": "prototype_block_percentile",
    }


def lopo_sensitivity(deltas_by_proto: dict[str, float]) -> dict[str, Any]:
    """Leave-One-Prototype-Out sensitivity analysis."""
    pids = sorted(deltas_by_proto.keys())
    if len(pids) <= 1:
        return {"lopo_means": {}, "min_mean": None, "max_mean": None}
    lopo_means: dict[str, float] = {}
    for omitted in pids:
        rem = [deltas_by_proto[p] for p in pids if p != omitted]
        lopo_means[omitted] = sum(rem) / len(rem)
    vals = list(lopo_means.values())
    return {
        "lopo_means": lopo_means,
        "min_mean": min(vals),
        "max_mean": max(vals),
    }


def exclude_known_mechanism_sensitivity(
    deltas_by_proto: dict[str, float],
) -> dict[str, Any]:
    """Exploratory sensitivity excluding KNOWN_MECHANISM_NEW_SETTING (U07, U08)."""
    kept = {
        pid: val
        for pid, val in sorted(deltas_by_proto.items())
        if pid not in KNOWN_MECHANISM_PROTOTYPES
    }
    vals = list(kept.values())
    sf = exact_sign_flip_test(vals)
    return {
        "excluded_prototypes": sorted(KNOWN_MECHANISM_PROTOTYPES),
        "kept_prototypes": sorted(kept.keys()),
        "sign_flip": sf,
    }


def classify_decision_pattern(
    work_lock_decision: str,
    solver_divergent: bool,
    interaction_sig: bool,
    d_instant_kill_increase: bool,
    i_low_relative_k5_increase: bool,
    i_low_absolute_k5_withdraw: bool,
    d_aha_sig_increase: bool,
    d_warmth_increase: bool,
    i_low_ik_sig_decrease: bool,
    i_low_per_maintained: bool,
) -> dict[str, Any]:
    """Priority-ordered decision classifier: P7 -> P8 -> P6 -> P3/P5 -> P2/P4/P1 -> INCONCLUSIVE."""
    matched: list[str] = []
    if work_lock_decision == "P7_OPERATION_FAILED":
        return {
            "primary_pattern": "P7",
            "matched_patterns": ["P7"],
            "withdraw_low_due_to_absolute_k5": i_low_absolute_k5_withdraw,
            "pattern_P5_relative_deterioration": i_low_relative_k5_increase,
        }
    if solver_divergent:
        matched.append("P8")
    if interaction_sig:
        matched.append("P6")
    if d_instant_kill_increase:
        matched.append("P3")
    if i_low_relative_k5_increase:
        matched.append("P5")
    if d_aha_sig_increase and not d_instant_kill_increase:
        matched.append("P2")
    if i_low_ik_sig_decrease and i_low_per_maintained and not i_low_relative_k5_increase:
        matched.append("P4")
    if d_warmth_increase and not d_aha_sig_increase and not d_instant_kill_increase:
        matched.append("P1")

    primary = matched[0] if matched else "INCONCLUSIVE"
    return {
        "primary_pattern": primary,
        "matched_patterns": matched if matched else ["INCONCLUSIVE"],
        "withdraw_low_due_to_absolute_k5": i_low_absolute_k5_withdraw,
        "pattern_P5_relative_deterioration": i_low_relative_k5_increase,
    }


def sample_human_spot_audit_16(
    works: list[dict[str, Any]],
    seed: int = DEFAULT_SEED,
) -> list[dict[str, Any]]:
    """Deterministic stratified sampling of 16 works (2 per prototype, 4 per condition).

    Uses fixed prototype/condition sort order and random.Random(seed).
    """
    by_proto: dict[str, dict[str, dict[str, Any]]] = {}
    for w in works:
        by_proto.setdefault(w["prototype_id"], {})[w["condition_id"]] = w

    pids = sorted(by_proto.keys())
    if len(pids) != 8:
        raise ValueError(f"Expected 8 prototypes for 16-item audit sampling, got {len(pids)}")

    # 6 possible pairs of 2 conditions out of 4; assign balanced 4-per-condition using 2 complementary pairs x 4
    pair_pool = [
        ("C00_I_HIGH_D_OFF", "C01_I_HIGH_D_ON"),
        ("C10_I_LOW_D_OFF", "C11_I_LOW_D_ON"),
        ("C00_I_HIGH_D_OFF", "C10_I_LOW_D_OFF"),
        ("C01_I_HIGH_D_ON", "C11_I_LOW_D_ON"),
        ("C00_I_HIGH_D_OFF", "C11_I_LOW_D_ON"),
        ("C01_I_HIGH_D_ON", "C10_I_LOW_D_OFF"),
        ("C00_I_HIGH_D_OFF", "C11_I_LOW_D_ON"),
        ("C01_I_HIGH_D_ON", "C10_I_LOW_D_OFF"),
    ]
    rng = random.Random(seed)
    rng.shuffle(pair_pool)

    sampled: list[dict[str, Any]] = []
    for pid, (c1, c2) in zip(pids, pair_pool):
        sampled.append(by_proto[pid][c1])
        sampled.append(by_proto[pid][c2])
    return sampled


def compute_cohens_kappa(labels_a: list[str], labels_b: list[str]) -> dict[str, Any]:
    """Compute exact agreement rate and Cohen's kappa (explicitly null if pe == 1.0)."""
    if len(labels_a) != len(labels_b) or len(labels_a) == 0:
        return {
            "n": 0,
            "agreement_rate": None,
            "kappa": None,
            "kappa_status": "UNDEFINED_EMPTY_OR_MISMATCH",
        }
    n = len(labels_a)
    po = sum(1 for a, b in zip(labels_a, labels_b) if a == b) / n
    cats = sorted(set(labels_a) | set(labels_b))
    pe = 0.0
    for c in cats:
        pa = sum(1 for a in labels_a if a == c) / n
        pb = sum(1 for b in labels_b if b == c) / n
        pe += pa * pb
    if math.isclose(1.0 - pe, 0.0, abs_tol=1e-12):
        return {
            "n": n,
            "agreement_rate": po,
            "kappa": None,
            "kappa_status": "UNDEFINED_ZERO_DENOMINATOR_CONSTANT_MARGINALS",
        }
    return {
        "n": n,
        "agreement_rate": po,
        "kappa": (po - pe) / (1.0 - pe),
        "kappa_status": "OK",
    }
