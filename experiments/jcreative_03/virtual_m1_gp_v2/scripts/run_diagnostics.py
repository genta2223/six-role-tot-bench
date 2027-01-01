#!/usr/bin/env python3
"""Research diagnostics, distinctiveness sensitivity, and Monte Carlo API budget exhaustion simulation."""

from __future__ import annotations

import math
import random
from typing import Any

from select_wildcard_shortlist import compute_distinctiveness_score


def kendall_tau_b(x: list[float], y: list[float]) -> float:
    n = len(x)
    c = d = tx = ty = 0
    for i in range(n):
        for j in range(i + 1, n):
            dx, dy = x[i] - x[j], y[i] - y[j]
            sx = 0 if abs(dx) < 1e-12 else (1 if dx > 0 else -1)
            sy = 0 if abs(dy) < 1e-12 else (1 if dy > 0 else -1)
            if sx == 0 and sy == 0:
                continue
            elif sx == 0:
                tx += 1
            elif sy == 0:
                ty += 1
            elif sx == sy:
                c += 1
            else:
                d += 1
    denom = math.sqrt((c + d + tx) * (c + d + ty))
    return ((c - d) / denom) if denom > 0 else 0.0


def run_distinctiveness_sensitivity(
    remaining_6_ids: list[str],
    cdoi_matrix: dict[tuple[str, str], float],
    all_16_ids: list[str],
) -> dict[str, Any]:
    """Compare max-only (1.0/0.0), official 60/40 (0.60/0.40), and minor weight jitters (0.55/0.45, 0.65/0.35)."""
    variants = {
        "official_60_40": (0.60, 0.40),
        "max_only_100_0": (1.00, 0.00),
        "jitter_55_45": (0.55, 0.45),
        "jitter_65_35": (0.65, 0.35),
    }
    winners: dict[str, str] = {}
    scores: dict[str, dict[str, float]] = {}
    for vname, (wm, wt) in variants.items():
        smap = {
            d: compute_distinctiveness_score(d, cdoi_matrix, all_16_ids, w_max=wm, w_top3=wt)["distinctiveness"]
            for d in remaining_6_ids
        }
        scores[vname] = smap
        winners[vname] = max(remaining_6_ids, key=lambda d: (smap[d], d))

    stable_jitter = (winners["official_60_40"] == winners["jitter_55_45"] == winners["jitter_65_35"])
    return {
        "winners": winners,
        "scores": scores,
        "stable_under_minor_weight_jitter": stable_jitter,
        "agrees_with_max_only": winners["official_60_40"] == winners["max_only_100_0"],
    }


def simulate_budget_exhaustion_probability(
    trials: int = 10000,
    seed: int = 20270101,
    mandatory_total: int = 225,
    hard_stop: int = 250,
    p_bp_regen: float = 0.04,
    p_script_repair: float = 0.08,
    p_tech_retry: float = 0.015,
) -> dict[str, Any]:
    """Monte Carlo simulation of API budget exhaustion probability under baseline & stress rates."""
    rng = random.Random(seed)
    exhausted = 0
    totals: list[int] = []
    for _ in range(trials):
        bp_extra = sum(1 for _ in range(16) if rng.random() < p_bp_regen)
        sc_extra = sum(1 for _ in range(56) if rng.random() < p_script_repair)
        tech_extra = sum(1 for _ in range(mandatory_total) if rng.random() < p_tech_retry)
        total = mandatory_total + bp_extra + sc_extra + tech_extra
        totals.append(total)
        if total > hard_stop:
            exhausted += 1
    totals.sort()
    prob = exhausted / trials
    return {
        "trials": trials,
        "hard_stop": hard_stop,
        "mandatory_total": mandatory_total,
        "exhausted_count": exhausted,
        "exhaustion_probability": prob,
        "p50_total_api": totals[int(0.50 * (trials - 1))],
        "p95_total_api": totals[int(0.95 * (trials - 1))],
        "p99_total_api": totals[int(0.99 * (trials - 1))],
        "below_5pct_gate": prob <= 0.05,
    }
