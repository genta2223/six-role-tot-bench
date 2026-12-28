"""Statistical analysis & resource accounting engine for FRONTIER_MATH_48 (AST assert == 0).

Pure Python standard-library implementation (no external runtime dependencies required)
for exact reproducibility across local and Colab environments.
"""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

# ---------------------------------------------------------------------------
# Pure-stdlib Student's t distribution (CDF & inverse CDF via Lentz betainc)
# ---------------------------------------------------------------------------


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for regularized incomplete beta I_x(a, b) (Modified Lentz)."""
    max_iter = 300
    eps = 3.0e-14
    fpmin = 1.0e-300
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


def _reg_inc_beta(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta function I_x(a, b) for 0 <= x <= 1."""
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


def student_t_cdf(t_val: float, df: float) -> float:
    """Cumulative distribution function P(T <= t_val) for Student's t(df)."""
    if df <= 0.0:
        raise ValueError(f"df must be positive, got {df}")
    if math.isnan(t_val):
        return float("nan")
    if math.isinf(t_val):
        return 1.0 if t_val > 0 else 0.0
    if t_val == 0.0:
        return 0.5
    x = df / (df + t_val * t_val)
    ib = _reg_inc_beta(df / 2.0, 0.5, x)
    if t_val > 0.0:
        return 1.0 - 0.5 * ib
    return 0.5 * ib


def student_t_sf(t_val: float, df: float) -> float:
    """Survival function P(T >= t_val) = 1 - CDF(t_val)."""
    return student_t_cdf(-t_val, df)


def student_t_ppf(prob: float, df: float) -> float:
    """Inverse CDF (quantile) for Student's t(df), 0 < prob < 1, via bisection."""
    if not (0.0 < prob < 1.0):
        raise ValueError(f"prob must be in (0, 1), got {prob}")
    if df <= 0.0:
        raise ValueError(f"df must be positive, got {df}")
    if abs(prob - 0.5) < 1e-15:
        return 0.0
    if prob < 0.5:
        return -student_t_ppf(1.0 - prob, df)

    lo = 0.0
    hi = 1.0
    while student_t_cdf(hi, df) < prob:
        hi *= 2.0
        if hi > 1e9:
            break
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if student_t_cdf(mid, df) < prob:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12 * max(1.0, hi):
            break
    return 0.5 * (lo + hi)


# ---------------------------------------------------------------------------
# Core inferential procedures
# ---------------------------------------------------------------------------


def _sample_mean_and_var(values: Sequence[float]) -> Tuple[float, float]:
    n = len(values)
    if n < 2:
        raise ValueError(f"At least 2 observations required, got {n}")
    mean = sum(values) / float(n)
    ss = sum((v - mean) ** 2 for v in values)
    return mean, ss / float(n - 1)


def paired_t_test_and_ci(diffs: Sequence[float], alpha: float = 0.05) -> Dict[str, Any]:
    """Two-sided paired t-test and (1 - alpha) confidence interval on task-level differences."""
    vals = [float(x) for x in diffs]
    n = len(vals)
    if n < 2:
        raise ValueError(f"paired_t_test_and_ci requires n >= 2, got {n}")
    if not (0.0 < alpha < 1.0):
        raise ValueError(f"alpha must be in (0, 1), got {alpha}")
    df = n - 1
    mean, var = _sample_mean_and_var(vals)
    sd = math.sqrt(var)
    se = sd / math.sqrt(float(n))
    t_crit = student_t_ppf(1.0 - alpha / 2.0, float(df))

    if se == 0.0:
        if mean == 0.0:
            t_stat = 0.0
            p_val = 1.0
        else:
            t_stat = math.copysign(float("inf"), mean)
            p_val = 0.0
        ci = [mean, mean]
    else:
        t_stat = mean / se
        p_val = min(1.0, 2.0 * student_t_sf(abs(t_stat), float(df)))
        ci = [mean - t_crit * se, mean + t_crit * se]

    return {
        "n": n,
        "df": df,
        "alpha": alpha,
        "mean_diff": mean,
        "sd": sd,
        "se": se,
        "t_stat": t_stat,
        "p_value": p_val,
        "t_crit": t_crit,
        "ci": ci,
    }


def tost_equivalence(
    diffs: Sequence[float],
    margin: float = 5.0,
    alpha: float = 0.05,
) -> Dict[str, Any]:
    """Two One-Sided Tests (TOST) for practical equivalence within [-margin, +margin]."""
    if margin <= 0.0:
        raise ValueError(f"margin must be positive, got {margin}")
    vals = [float(x) for x in diffs]
    n = len(vals)
    if n < 2:
        raise ValueError(f"tost_equivalence requires n >= 2, got {n}")
    df = n - 1
    mean, var = _sample_mean_and_var(vals)
    se = math.sqrt(var) / math.sqrt(float(n))
    t_crit_90 = student_t_ppf(1.0 - alpha, float(df))

    if se == 0.0:
        t_lower = float("inf") if mean > -margin else float("-inf")
        p_lower = 0.0 if mean > -margin else 1.0
        t_upper = float("-inf") if mean < margin else float("inf")
        p_upper = 0.0 if mean < margin else 1.0
        ci_tost = [mean, mean]
    else:
        # H0_lower: mu <= -margin vs H1: mu > -margin
        t_lower = (mean - (-margin)) / se
        p_lower = student_t_sf(t_lower, float(df))
        # H0_upper: mu >= +margin vs H1: mu < +margin
        t_upper = (mean - margin) / se
        p_upper = student_t_cdf(t_upper, float(df))
        ci_tost = [mean - t_crit_90 * se, mean + t_crit_90 * se]

    tost_p = max(p_lower, p_upper)
    return {
        "n": n,
        "df": df,
        "margin": margin,
        "alpha": alpha,
        "mean_diff": mean,
        "se": se,
        "t_lower": t_lower,
        "p_lower": p_lower,
        "t_upper": t_upper,
        "p_upper": p_upper,
        "tost_p": tost_p,
        "ci90": ci_tost,
        "equivalent": bool(tost_p < alpha),
    }


def welch_t_test(
    x: Sequence[float],
    y: Sequence[float],
    alpha: float = 0.05,
) -> Dict[str, Any]:
    """Two-sided Welch's t-test for independent groups (e.g., Breadth B vs Depth D)."""
    vx = [float(v) for v in x]
    vy = [float(v) for v in y]
    nx, ny = len(vx), len(vy)
    if nx < 2 or ny < 2:
        raise ValueError(f"welch_t_test requires at least 2 observations per group, got ({nx}, {ny})")
    mx, varx = _sample_mean_and_var(vx)
    my, vary = _sample_mean_and_var(vy)
    diff = mx - my
    sx2_n = varx / float(nx)
    sy2_n = vary / float(ny)
    se = math.sqrt(sx2_n + sy2_n)

    if se == 0.0:
        df = float(nx + ny - 2)
        t_stat = 0.0 if diff == 0.0 else math.copysign(float("inf"), diff)
        p_val = 1.0 if diff == 0.0 else 0.0
        ci = [diff, diff]
    else:
        num = (sx2_n + sy2_n) ** 2
        den = (sx2_n ** 2) / float(nx - 1) + (sy2_n ** 2) / float(ny - 1)
        df = num / den
        t_stat = diff / se
        p_val = min(1.0, 2.0 * student_t_sf(abs(t_stat), df))
        t_crit = student_t_ppf(1.0 - alpha / 2.0, df)
        ci = [diff - t_crit * se, diff + t_crit * se]

    return {
        "n_x": nx,
        "n_y": ny,
        "mean_x": mx,
        "mean_y": my,
        "mean_diff": diff,
        "se": se,
        "df": df,
        "t_stat": t_stat,
        "p_value": p_val,
        "ci": ci,
    }


def holm_bonferroni(
    p_values: Union[Sequence[float], Mapping[str, float]],
) -> Union[List[float], Dict[str, float]]:
    """Holm-Bonferroni step-down adjusted p-values preserving input order/keys."""
    if isinstance(p_values, Mapping):
        keys = list(p_values.keys())
        adj_list = holm_bonferroni([float(p_values[k]) for k in keys])
        return {k: float(v) for k, v in zip(keys, adj_list)}  # type: ignore[arg-type]

    vals = [float(p) for p in p_values]
    m = len(vals)
    if m == 0:
        return []
    for p in vals:
        if not (0.0 <= p <= 1.0):
            raise ValueError(f"p-value must be in [0, 1], got {p}")

    indexed = sorted(enumerate(vals), key=lambda pair: pair[1])
    adjusted = [0.0] * m
    running_max = 0.0
    for rank, (orig_idx, p_raw) in enumerate(indexed):
        factor = m - rank
        val = min(1.0, p_raw * float(factor))
        if val < running_max:
            val = running_max
        else:
            running_max = val
        adjusted[orig_idx] = val
    return adjusted


def mc_sign_flip_test(
    diffs: Sequence[float],
    n_iter: int = 1_000_000,
    seed: int = 20261228,
) -> Dict[str, Any]:
    """Fixed-seed Monte Carlo two-sided sign-flip permutation test on task-level differences."""
    vals = [float(x) for x in diffs]
    n = len(vals)
    if n == 0:
        raise ValueError("diffs must be non-empty")
    if n_iter <= 0:
        raise ValueError(f"n_iter must be positive, got {n_iter}")

    obs_sum = abs(sum(vals))
    if obs_sum == 0.0:
        return {
            "n": n,
            "n_iter": n_iter,
            "seed": seed,
            "obs_mean_diff": 0.0,
            "extreme_count": n_iter,
            "p_value": 1.0,
        }

    rng = random.Random(seed)
    nonzero = [v for v in vals if v != 0.0]
    k = len(nonzero)
    tol = 1e-12
    extreme = 0
    getrandbits = rng.getrandbits
    for _ in range(n_iter):
        bits = getrandbits(k)
        s = 0.0
        for idx in range(k):
            if (bits >> idx) & 1:
                s += nonzero[idx]
            else:
                s -= nonzero[idx]
        if abs(s) >= obs_sum - tol:
            extreme += 1

    p_val = float(extreme + 1) / float(n_iter + 1)
    return {
        "n": n,
        "n_iter": n_iter,
        "seed": seed,
        "obs_mean_diff": sum(vals) / float(n),
        "extreme_count": extreme,
        "p_value": p_val,
    }


def loto_lodo_loso_audit(records: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Compute Leave-One-Task-Out, Leave-One-Domain-Out, Leave-One-Source-Out, and Influence_max.

    Each record must contain: 'task_id', 'domain', 'source_id', 'diff'.
    """
    n = len(records)
    if n < 2:
        raise ValueError(f"loto_lodo_loso_audit requires at least 2 records, got {n}")
    full_mean = sum(float(r["diff"]) for r in records) / float(n)
    full_sign = 1 if full_mean > 0 else (-1 if full_mean < 0 else 0)

    def _loo_by_key(key: str) -> Dict[str, Any]:
        groups = sorted({str(r[key]) for r in records})
        out: Dict[str, float] = {}
        for g in groups:
            kept = [float(r["diff"]) for r in records if str(r[key]) != g]
            if not kept:
                continue
            out[g] = sum(kept) / float(len(kept))
        if not out:
            return {"count": 0, "min": None, "max": None, "sign_flip": False, "by_excluded": {}}
        min_k = min(out, key=lambda k: out[k])
        max_k = max(out, key=lambda k: out[k])
        sign_flip = any(
            (full_sign > 0 and v <= 0.0) or (full_sign < 0 and v >= 0.0)
            for v in out.values()
        )
        return {
            "count": len(out),
            "min": out[min_k],
            "min_excluded": min_k,
            "max": out[max_k],
            "max_excluded": max_k,
            "sign_flip": sign_flip,
            "by_excluded": out,
        }

    loto = _loo_by_key("task_id")
    lodo = _loo_by_key("domain")
    loso = _loo_by_key("source_id")

    influences = {
        tid: abs(full_mean - mean_wo)
        for tid, mean_wo in loto["by_excluded"].items()
    }
    max_inf_tid = max(influences, key=lambda k: influences[k])
    return {
        "n_tasks": n,
        "full_mean_diff": full_mean,
        "influence_max": influences[max_inf_tid],
        "influence_max_task_id": max_inf_tid,
        "LOTO": loto,
        "LODO": lodo,
        "LOSO": loso,
    }


def classify_primary_verdict(
    t_res: Mapping[str, Any],
    tost_res: Mapping[str, Any],
    target: float = 10.0,
    margin: float = 5.0,
    alpha: float = 0.05,
) -> str:
    """Classify primary confirmatory result into one of 6 preregistered verdict classes."""
    mean_diff = float(t_res["mean_diff"])
    p_val = float(t_res["p_value"])
    equiv = bool(tost_res["equivalent"])

    if p_val < alpha:
        if mean_diff >= target:
            return "STRONG_POSITIVE_PERFORMANCE_EFFECT"
        if mean_diff > 0.0:
            return "MODEST_POSITIVE_PERFORMANCE_EFFECT"
        if mean_diff <= -target:
            return "STRONG_NEGATIVE_PERFORMANCE_EFFECT"
        if mean_diff < 0.0:
            return "MODEST_NEGATIVE_PERFORMANCE_EFFECT"

    if equiv and float(tost_res.get("margin", margin)) <= margin + 1e-12:
        return "PRACTICALLY_EQUIVALENT_NULL"
    return "INCONCLUSIVE_UNDERPOWERED_OR_BORDERLINE"


def compute_resource_metrics(
    records: Sequence[Mapping[str, Any]],
    arm_a: str = "G0_LONG_COT",
    arm_b: str = "G3_SIX_ROLE_TOT",
) -> Dict[str, Any]:
    """Compute R_H, R_O, R_T, R_E, delta p_H, and cap proximity warnings for arm_b vs arm_a."""
    a_recs = [r for r in records if str(r["arm_id"]) == arm_a]
    b_recs = [r for r in records if str(r["arm_id"]) == arm_b]
    if not a_recs or not b_recs:
        raise ValueError(f"Records missing for arms {arm_a} ({len(a_recs)}) or {arm_b} ({len(b_recs)})")

    def _agg(sub: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        n = len(sub)
        s_sum = sum(float(r["S_full"]) for r in sub)
        o_sum = sum(int(r["out_tokens"]) for r in sub if r.get("out_tokens") is not None)
        t_sum = sum(int(r["total_tokens"]) for r in sub if r.get("total_tokens") is not None)
        has_think = all(r.get("thinking_tokens") is not None for r in sub)
        h_sum: Optional[int] = sum(int(r["thinking_tokens"]) for r in sub) if has_think else None
        p_h: Optional[float] = (
            float(h_sum) / float(h_sum + o_sum) if (h_sum is not None and (h_sum + o_sum) > 0) else None
        )
        trunc_cnt = sum(1 for r in sub if "MAX_TOKENS" in str(r.get("finish_reason", "")))
        over_95_cnt = 0
        max_u = 0.0
        for r in sub:
            u_val = r.get("upper_cap_ratio")
            if u_val is None:
                cap = float(r.get("generation_cap") or 0)
                if cap > 0 and (r.get("out_tokens") is not None or r.get("thinking_tokens") is not None):
                    ho = (int(r["out_tokens"]) if r.get("out_tokens") is not None else 0) + (
                        int(r["thinking_tokens"]) if r.get("thinking_tokens") is not None else 0
                    )
                    u_val = float(ho) / cap
            if u_val is not None:
                uf = float(u_val)
                if uf > max_u:
                    max_u = uf
                if uf > 0.95:
                    over_95_cnt += 1
        return {
            "n": n,
            "score_sum": s_sum,
            "out_sum": o_sum,
            "think_sum": h_sum,
            "total_sum": t_sum,
            "p_H": p_h,
            "trunc_rate": float(trunc_cnt) / float(n),
            "over_95_rate": float(over_95_cnt) / float(n),
            "max_U": max_u,
        }

    ga = _agg(a_recs)
    gb = _agg(b_recs)
    r_h = (
        float(gb["think_sum"]) / float(ga["think_sum"])
        if (ga["think_sum"] is not None and gb["think_sum"] is not None and ga["think_sum"] > 0)
        else None
    )
    r_o = float(gb["out_sum"]) / float(ga["out_sum"]) if ga["out_sum"] > 0 else None
    r_t = float(gb["total_sum"]) / float(ga["total_sum"]) if ga["total_sum"] > 0 else None
    eff_a = ga["score_sum"] / float(ga["total_sum"]) if ga["total_sum"] > 0 else None
    eff_b = gb["score_sum"] / float(gb["total_sum"]) if gb["total_sum"] > 0 else None
    r_e = (eff_b / eff_a) if (eff_a is not None and eff_b is not None and eff_a > 0) else None
    delta_ph = (
        gb["p_H"] - ga["p_H"] if (ga["p_H"] is not None and gb["p_H"] is not None) else None
    )

    max_trunc_rate = max(ga["trunc_rate"], gb["trunc_rate"])
    trunc_gap = abs(gb["trunc_rate"] - ga["trunc_rate"])
    max_over_95_rate = max(ga["over_95_rate"], gb["over_95_rate"])

    warnings = {
        "direct_truncation_warning": max_trunc_rate >= 0.10,
        "between_arm_truncation_gap_warning": trunc_gap >= 0.10,
        "over_95pct_utilization_warning": max_over_95_rate >= 0.25,
    }
    warnings["any_cap_warning"] = any(warnings.values())

    return {
        "arm_a": arm_a,
        "arm_b": arm_b,
        "R_H": r_h,
        "R_O": r_o,
        "R_T": r_t,
        "R_E": r_e,
        "p_H_a": ga["p_H"],
        "p_H_b": gb["p_H"],
        "delta_p_H": delta_ph,
        "max_U_a": ga["max_U"],
        "max_U_b": gb["max_U"],
        "trunc_rate_a": ga["trunc_rate"],
        "trunc_rate_b": gb["trunc_rate"],
        "over_95_rate_a": ga["over_95_rate"],
        "over_95_rate_b": gb["over_95_rate"],
        "cap_warnings": warnings,
    }
