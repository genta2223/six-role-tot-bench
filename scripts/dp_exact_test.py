#!/usr/bin/env python3
"""Exact integer 1D-DP randomization test, stratified Satterthwaite & bootstrap CIs, and LOO suites.

Designed for six-role-tot-bench CYCLE_2B_INDEPENDENT_HOLDOUT (DESIGN_V1).
Pure Python standard library only.

Scientific Guards:
- AST assert == 0
- Exact arbitrary-precision integer arithmetic for primary p-value & alpha=0.05 rejection
- No missing-value imputation or zero-filling of undefined variance / degrees of freedom
"""

from __future__ import annotations

from collections import Counter
from fractions import Fraction
import math
import random
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


def exact_sign_flip_integer(
    diffs: Sequence[int],
    max_abs_diff: int = 300,
) -> Dict[str, Any]:
    """Exact two-sided sign-flip randomization test via arbitrary-precision integer 1D-DP.

    Args:
        diffs: Sequence of integer task differences d_i in [-max_abs_diff, max_abs_diff].
        max_abs_diff: Maximum allowed absolute integer difference per task (default: 300 for 3 reps x 100 pts).

    Returns:
        Dictionary containing exact numerator, denominator (2^K), Fraction p_fraction,
        float p_value, mean_delta, and exact integer alpha=0.05 decision (20 * numerator <= denominator).
    """
    if isinstance(diffs, (str, bytes)) or not isinstance(diffs, Sequence):
        raise ValueError("diffs must be a non-empty sequence of integers.")
    n_tasks = len(diffs)
    if n_tasks == 0:
        raise ValueError("diffs must be non-empty.")
    if type(max_abs_diff) is not int or max_abs_diff <= 0:
        raise ValueError("max_abs_diff must be a positive int.")

    validated: List[int] = []
    for idx, val in enumerate(diffs):
        if type(val) is not int:
            raise ValueError(f"diffs[{idx}] must be exact int (bool/float/None forbidden), got {type(val).__name__}.")
        if abs(val) > max_abs_diff:
            raise ValueError(f"diffs[{idx}]={val} exceeds allowed range [-{max_abs_diff}, {max_abs_diff}].")
        validated.append(val)

    dist: Counter[int] = Counter({0: 1})
    for d in validated:
        if d == 0:
            next_dist: Counter[int] = Counter()
            for s_val, count in dist.items():
                next_dist[s_val] += count * 2
            dist = next_dist
        else:
            next_dist = Counter()
            for s_val, count in dist.items():
                next_dist[s_val + d] += count
                next_dist[s_val - d] += count
            dist = next_dist

    denominator = 1 << n_tasks
    total_mass = sum(dist.values())
    if total_mass != denominator:
        raise ArithmeticError(
            f"DP probability mass conservation violated: sum(dist)={total_mass} != 2^{n_tasks}={denominator}."
        )

    raw_sum = sum(validated)
    observed_abs_sum = abs(raw_sum)
    numerator = sum(count for s_val, count in dist.items() if abs(s_val) >= observed_abs_sum)
    if numerator > denominator or numerator <= 0:
        raise ArithmeticError(f"Invalid exact numerator={numerator} for denominator={denominator}.")

    p_fraction = Fraction(numerator, denominator)
    mean_delta = raw_sum / float(n_tasks * max_abs_diff)
    return {
        "n_tasks": n_tasks,
        "observed_sum": raw_sum,
        "observed_abs_sum": observed_abs_sum,
        "mean_delta": mean_delta,
        "numerator": numerator,
        "denominator": denominator,
        "p_fraction": p_fraction,
        "p_value": float(p_fraction),
        "reject_alpha_005": (20 * numerator <= denominator),
    }


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for regularized incomplete beta function (modified Lentz algorithm)."""
    max_iter = 200
    eps = 3.0e-12
    fpmin = 1.0e-30

    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c

        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _regularized_incomplete_beta(x: float, a: float, b: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_bt = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    bt = math.exp(log_bt)
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _student_t_two_sided_cdf(t_val: float, df: float) -> float:
    """Return P(|T_df| <= t_val) for t_val >= 0, df > 0."""
    if t_val <= 0.0:
        return 0.0
    x = df / (df + t_val * t_val)
    two_tail = _regularized_incomplete_beta(x, df / 2.0, 0.5)
    return max(0.0, min(1.0, 1.0 - two_tail))


def _student_t_critical_95(df: float) -> float:
    """Compute exact two-sided 95% Student-t critical value (P(|T_df| <= t) = 0.95) via bisection."""
    if not math.isfinite(df) or df <= 0.0:
        raise ValueError(f"df must be finite and > 0, got {df!r}.")
    if df > 1e7:
        return 1.959963984540054
    target = 0.95
    lo = 0.0
    hi = 2.0
    while _student_t_two_sided_cdf(hi, df) < target:
        hi *= 2.0
        if hi > 1e6:
            break
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if _student_t_two_sided_cdf(mid, df) < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def stratified_satterthwaite_ci(
    strata_diffs: Mapping[str, Sequence[float]],
) -> Dict[str, Any]:
    """Compute equal-stratum-weight mean, SE, Satterthwaite df, and approximate 95% CI.

    Returns status='NOT_ESTIMABLE' with ci_lower=None, ci_upper=None when df or SE is undefined
    (e.g., all strata have zero variance or any stratum has n_h < 2). Never zero-fills.
    """
    if not isinstance(strata_diffs, Mapping) or len(strata_diffs) == 0:
        raise ValueError("strata_diffs must be a non-empty mapping.")

    h_count = len(strata_diffs)
    stratum_means: List[float] = []
    v_contribs: List[Tuple[float, int]] = []
    cannot_estimate_reason: Optional[str] = None

    for s_key in sorted(strata_diffs.keys()):
        raw_vals = strata_diffs[s_key]
        if not isinstance(raw_vals, Sequence) or isinstance(raw_vals, (str, bytes)) or len(raw_vals) == 0:
            raise ValueError(f"Stratum '{s_key}' must be a non-empty sequence.")
        vals: List[float] = []
        for v in raw_vals:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise ValueError(f"Stratum '{s_key}' contains non-finite or invalid value: {v!r}.")
            vals.append(float(v))
        n_h = len(vals)
        mean_h = sum(vals) / float(n_h)
        stratum_means.append(mean_h)
        if n_h < 2:
            cannot_estimate_reason = f"Stratum '{s_key}' has n_h={n_h} < 2."
            continue
        if all(x == vals[0] for x in vals):
            s2_h = 0.0
        else:
            ss_h = sum((x - mean_h) ** 2 for x in vals)
            s2_h = ss_h / float(n_h - 1)
        v_h = s2_h / float((h_count * h_count) * n_h)
        v_contribs.append((v_h, n_h))

    delta = sum(stratum_means) / float(h_count)
    if cannot_estimate_reason is not None:
        return {
            "status": "NOT_ESTIMABLE",
            "reason": cannot_estimate_reason,
            "n_strata": h_count,
            "delta": delta,
            "se": None,
            "df": None,
            "t_critical": None,
            "ci_lower": None,
            "ci_upper": None,
        }

    total_var = sum(v for v, _ in v_contribs)
    denom_df = sum((v * v) / float(n_h - 1) for v, n_h in v_contribs)
    if total_var <= 0.0 or denom_df <= 0.0 or not math.isfinite(total_var) or not math.isfinite(denom_df):
        return {
            "status": "NOT_ESTIMABLE",
            "reason": "ZERO_OR_UNDEFINED_VARIANCE",
            "n_strata": h_count,
            "delta": delta,
            "se": 0.0 if total_var == 0.0 else None,
            "df": None,
            "t_critical": None,
            "ci_lower": None,
            "ci_upper": None,
        }

    se = math.sqrt(total_var)
    df = (total_var * total_var) / denom_df
    if not math.isfinite(df) or df <= 0.0:
        return {
            "status": "NOT_ESTIMABLE",
            "reason": "UNDEFINED_DEGREES_OF_FREEDOM",
            "n_strata": h_count,
            "delta": delta,
            "se": se,
            "df": None,
            "t_critical": None,
            "ci_lower": None,
            "ci_upper": None,
        }

    t_crit = _student_t_critical_95(df)
    return {
        "status": "OK",
        "reason": None,
        "n_strata": h_count,
        "delta": delta,
        "se": se,
        "df": df,
        "t_critical": t_crit,
        "ci_lower": delta - t_crit * se,
        "ci_upper": delta + t_crit * se,
    }


def stratified_bootstrap_ci(
    strata_diffs: Mapping[str, Sequence[float]],
    n_boot: int = 100000,
    seed: int = 20261225,
) -> Dict[str, Any]:
    """Stratified task-cluster bootstrap 95% CI preserving equal stratum weights."""
    if not isinstance(strata_diffs, Mapping) or len(strata_diffs) == 0:
        raise ValueError("strata_diffs must be a non-empty mapping.")
    if type(n_boot) is not int or n_boot < 100:
        raise ValueError("n_boot must be an int >= 100.")

    ordered_strata: List[List[float]] = []
    for s_key in sorted(strata_diffs.keys()):
        raw_vals = strata_diffs[s_key]
        if not isinstance(raw_vals, Sequence) or isinstance(raw_vals, (str, bytes)) or len(raw_vals) == 0:
            raise ValueError(f"Stratum '{s_key}' must be a non-empty sequence.")
        vals: List[float] = []
        for v in raw_vals:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise ValueError(f"Stratum '{s_key}' contains invalid value: {v!r}.")
            vals.append(float(v))
        ordered_strata.append(vals)

    h_count = len(ordered_strata)
    obs_delta = sum(sum(s) / float(len(s)) for s in ordered_strata) / float(h_count)
    rng = random.Random(seed)
    boot_means: List[float] = []
    for _ in range(n_boot):
        s_sum = 0.0
        for s_vals in ordered_strata:
            n_h = len(s_vals)
            h_total = 0.0
            for _ in range(n_h):
                h_total += s_vals[rng.randrange(n_h)]
            s_sum += h_total / float(n_h)
        boot_means.append(s_sum / float(h_count))

    boot_means.sort()
    lo_idx = max(0, min(n_boot - 1, int(math.floor(0.025 * (n_boot - 1)))))
    hi_idx = max(0, min(n_boot - 1, int(math.ceil(0.975 * (n_boot - 1)))))
    return {
        "n_strata": h_count,
        "n_boot": n_boot,
        "seed": seed,
        "delta": obs_delta,
        "ci_lower": boot_means[lo_idx],
        "ci_upper": boot_means[hi_idx],
    }


def _summarize_loo_group(
    records: Sequence[Mapping[str, Any]],
    key_fn,
) -> Dict[str, Any]:
    groups = sorted({str(key_fn(r)) for r in records})
    excluded_results: Dict[str, Dict[str, Any]] = {}
    deltas: List[float] = []
    for g in groups:
        kept = [float(r["delta"]) for r in records if str(key_fn(r)) != g]
        if not kept:
            raise ValueError(f"Excluding '{g}' leaves 0 remaining tasks.")
        mean_d = sum(kept) / float(len(kept))
        excluded_results[g] = {
            "remaining_tasks": len(kept),
            "mean_delta": mean_d,
        }
        deltas.append(mean_d)
    min_key = min(excluded_results.keys(), key=lambda k: (excluded_results[k]["mean_delta"], k))
    max_key = max(excluded_results.keys(), key=lambda k: (excluded_results[k]["mean_delta"], k))
    return {
        "count": len(groups),
        "min_delta": min(deltas),
        "max_delta": max(deltas),
        "min_excluded_key": min_key,
        "max_excluded_key": max_key,
        "by_excluded": excluded_results,
    }


def compute_leave_one_out_suites(
    task_records: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Compute LOTO, LOCO, LOSO, and Leave-One-Stratum-Out robustness suites."""
    if not isinstance(task_records, Sequence) or len(task_records) < 2:
        raise ValueError("task_records must contain at least 2 task records.")

    normalized: List[Dict[str, Any]] = []
    for idx, rec in enumerate(task_records):
        if not isinstance(rec, Mapping):
            raise ValueError(f"task_records[{idx}] must be a mapping.")
        for req in ("task_id", "category", "is_clean", "author_source", "delta"):
            if req not in rec:
                raise ValueError(f"task_records[{idx}] missing required key '{req}'.")
        if not isinstance(rec["is_clean"], bool):
            raise ValueError(f"task_records[{idx}]['is_clean'] must be bool.")
        d_val = rec["delta"]
        if isinstance(d_val, bool) or not isinstance(d_val, (int, float)) or not math.isfinite(float(d_val)):
            raise ValueError(f"task_records[{idx}]['delta'] must be a finite number.")
        normalized.append(
            {
                "task_id": str(rec["task_id"]),
                "category": str(rec["category"]),
                "is_clean": bool(rec["is_clean"]),
                "author_source": str(rec["author_source"]),
                "delta": float(d_val),
            }
        )

    full_mean = sum(r["delta"] for r in normalized) / float(len(normalized))
    return {
        "n_tasks": len(normalized),
        "full_mean_delta": full_mean,
        "LOTO": _summarize_loo_group(normalized, lambda r: r["task_id"]),
        "LOCO": _summarize_loo_group(normalized, lambda r: r["category"]),
        "LOSO": _summarize_loo_group(normalized, lambda r: r["author_source"]),
        "Leave_One_Stratum_Out": _summarize_loo_group(
            normalized,
            lambda r: f"{r['category']}::{'Clean' if r['is_clean'] else 'Trap'}",
        ),
    }
