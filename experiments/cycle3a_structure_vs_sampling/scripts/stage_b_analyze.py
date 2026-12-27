#!/usr/bin/env python3
"""Task 4 (Stage B): Exact combinatorial enumeration, 3-term decomposition, and statistical analysis.

Joins Stage A label-free selections with Cycle 2B scores and generation token counts.
Computes:
1. Exact combinatorial enumeration (O_1, O_2, O_3, Worst@3, PerfectCoverage@1..3, ZeroRate)
2. Vote@3 theoretical upper bound & empirical measurement (AAA/AAB/ABC, a-b margin, wrong-consensus rate)
3. 3-term identity decomposition: S - V_3 = (S - M) - (O_3 - M) + (O_3 - V_3) and recovery rate eta
4. Primary & Secondary task-level statistics (Task-Cluster Bootstrap 10,000 seed=20261227, exact paired sign test, LOTO)
5. Measured token vs score/coverage tradeoff table (G3 x 1 vs G5 x 1 / x 2 / x 3).

Scientific Guards:
- AST assert == 0
- Zero missing-value imputation; exact rational/combinatorial calculations
"""

from __future__ import annotations

from collections import Counter
from itertools import combinations
import json
import math
from pathlib import Path
import random
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


EXP_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = EXP_ROOT.parent.parent

STAGE_A_PATH = EXP_ROOT / "results" / "stage_a_selections.json"
SCORES_PATH = REPO_ROOT / "results" / "cycle2b_gemini-3_5-flash-lite" / "production" / "cycle2b_scores_432.jsonl"
GENERATIONS_PATH = REPO_ROOT / "results" / "cycle2b_gemini-3_5-flash-lite" / "production" / "cycle2b_generations_432.jsonl"
OUT_REPORT_JSON = EXP_ROOT / "results" / "phase1_report.json"
OUT_SUMMARY_MD = EXP_ROOT / "results" / "phase1_summary.md"

GROUP_G3 = "G3_six_role_tot"
GROUP_G5 = "G5_role_free_tot"
BOOTSTRAP_N = 10000
BOOTSTRAP_SEED = 20261227

CATEGORIES = (
    "structural_discovery",
    "empirical_anatomy",
    "logic_trap",
    "lightweight_implementation",
)
NON_IMPL_CATEGORIES = (
    "structural_discovery",
    "empirical_anatomy",
    "logic_trap",
)


def compute_exact_oracle_metrics(scores_3: Sequence[float]) -> Dict[str, float]:
    """Compute exact combinatorial O_1, O_2, O_3, Worst@3, PerfectCoverage@1..3, ZeroRate for 3 draws."""
    if len(scores_3) != 3:
        raise ValueError(f"Expected exactly 3 scores, got {len(scores_3)}.")
    s_sorted = sorted(float(x) for x in scores_3)
    a, b, c = s_sorted[0], s_sorted[1], s_sorted[2]

    o1 = (a + b + c) / 3.0
    o2 = (b + 2.0 * c) / 3.0
    o3 = c

    # Explicit cross-check against all C(3, k) subset maxima (7 non-empty subsets)
    bf_o1 = sum(max(sub) for sub in combinations(s_sorted, 1)) / 3.0
    bf_o2 = sum(max(sub) for sub in combinations(s_sorted, 2)) / 3.0
    bf_o3 = max(s_sorted)
    if abs(o1 - bf_o1) > 1e-12 or abs(o2 - bf_o2) > 1e-12 or abs(o3 - bf_o3) > 1e-12:
        raise ValueError("Oracle combinatorial identity mismatch.")

    p1 = sum(1.0 for sub in combinations(s_sorted, 1) if max(sub) == 100.0) / 3.0
    p2 = sum(1.0 for sub in combinations(s_sorted, 2) if max(sub) == 100.0) / 3.0
    p3 = 1.0 if c == 100.0 else 0.0
    z_rate = sum(1.0 for x in s_sorted if x == 0.0) / 3.0

    return {
        "sorted_scores": s_sorted,
        "O1": o1,
        "O2": o2,
        "O3": o3,
        "Worst3": a,
        "PerfectCoverage1": p1,
        "PerfectCoverage2": p2,
        "PerfectCoverage3": p3,
        "ZeroRate": z_rate,
    }


def vote3_theoretical_upper_bound(mean_score: float) -> float:
    """Theoretical upper bound for 3-sample majority vote on [0, 100]: min(100, 1.5*M, M + 100/3)."""
    return min(100.0, 1.5 * mean_score, mean_score + 100.0 / 3.0)


def compute_vote3_score(rep_scores: Mapping[int, float], vote_info: Mapping[str, Any]) -> float:
    """Compute exact expected Vote@3 score from Stage A equivalence class."""
    sel_reps = list(vote_info["selected_reps"])
    if not sel_reps:
        raise ValueError("selected_reps must be non-empty.")
    return sum(float(rep_scores[int(r)]) for r in sel_reps) / float(len(sel_reps))


def compute_three_term_decomposition(
    s_score: float,
    m_score: float,
    o3_score: float,
    v3_score: float,
) -> Dict[str, float]:
    """Exact 3-term identity: S - V_3 = (S - M) - (O_3 - M) + (O_3 - V_3)."""
    g_structure = s_score - m_score
    g_search = o3_score - m_score
    l_selection = o3_score - v3_score
    lhs = s_score - v3_score
    rhs = g_structure - g_search + l_selection
    residual = abs(lhs - rhs)
    if residual > 1e-9:
        raise ValueError(f"3-term identity residual exceeded 1e-9: {residual}")
    return {
        "S_minus_V3": lhs,
        "G_structure": g_structure,
        "G_search": g_search,
        "L_selection": l_selection,
        "identity_residual": residual,
    }


def _exact_two_sided_sign_test_p(diffs: Sequence[float]) -> Dict[str, Any]:
    pos = sum(1 for d in diffs if d > 1e-12)
    neg = sum(1 for d in diffs if d < -1e-12)
    ties = len(diffs) - pos - neg
    n_nz = pos + neg
    if n_nz == 0:
        return {"n_pos": 0, "n_neg": 0, "n_ties": ties, "n_nonzero": 0, "p_value": 1.0}
    k = min(pos, neg)
    tail = sum(math.comb(n_nz, i) for i in range(k + 1))
    p_val = min(1.0, (2.0 * tail) / float(1 << n_nz))
    return {"n_pos": pos, "n_neg": neg, "n_ties": ties, "n_nonzero": n_nz, "p_value": p_val}


def _task_cluster_stats(
    task_ids: Sequence[str],
    diffs: Sequence[float],
    *,
    n_boot: int = BOOTSTRAP_N,
    seed: int = BOOTSTRAP_SEED,
) -> Dict[str, Any]:
    n = len(diffs)
    if n == 0 or len(task_ids) != n:
        raise ValueError("task_ids and diffs must be non-empty and equal length.")
    mean_d = sum(diffs) / float(n)

    rng = random.Random(seed)
    boot_means: List[float] = []
    for _ in range(n_boot):
        s = 0.0
        for _ in range(n):
            s += diffs[rng.randrange(n)]
        boot_means.append(s / float(n))
    boot_means.sort()
    lo_idx = max(0, min(n_boot - 1, int(math.floor(0.025 * (n_boot - 1)))))
    hi_idx = max(0, min(n_boot - 1, int(math.ceil(0.975 * (n_boot - 1)))))

    sign_res = _exact_two_sided_sign_test_p(diffs)

    loto_vals: List[Tuple[float, str]] = []
    if n >= 2:
        total_sum = sum(diffs)
        for tid, d in zip(task_ids, diffs):
            loto_vals.append(((total_sum - d) / float(n - 1), tid))
        loto_min_val, loto_min_tid = min(loto_vals, key=lambda x: (x[0], x[1]))
        loto_max_val, loto_max_tid = max(loto_vals, key=lambda x: (x[0], x[1]))
    else:
        loto_min_val, loto_min_tid = mean_d, task_ids[0]
        loto_max_val, loto_max_tid = mean_d, task_ids[0]

    return {
        "n_tasks": n,
        "mean_diff": mean_d,
        "bootstrap_95_ci": [boot_means[lo_idx], boot_means[hi_idx]],
        "sign_test": sign_res,
        "loto_min": loto_min_val,
        "loto_min_excluded": loto_min_tid,
        "loto_max": loto_max_val,
        "loto_max_excluded": loto_max_tid,
    }


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def _summarize_vote_subset(
    rows: Sequence[Mapping[str, Any]],
    *,
    group: str,
    rule_field: str,
) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        raise ValueError("Empty subset for vote summary.")
    m_vals = [float(r[group]["O1"]) for r in rows]
    o3_vals = [float(r[group]["O3"]) for r in rows]
    v3_vals = [float(r[group][rule_field]["V3"]) for r in rows]
    tb_vals = [float(r[group]["vote3_upper_bound"]) for r in rows]

    mean_m = sum(m_vals) / float(n)
    mean_o3 = sum(o3_vals) / float(n)
    mean_v3 = sum(v3_vals) / float(n)
    mean_task_bound = sum(tb_vals) / float(n)
    cat_bound = vote3_theoretical_upper_bound(mean_m)

    pat_counts = Counter(str(r[group][rule_field]["pattern"]) for r in rows)
    aab_rows = [r[group][rule_field] for r in rows if r[group][rule_field]["pattern"] == "AAB"]
    consensus_rows = [r[group][rule_field] for r in rows if r[group][rule_field]["pattern"] in ("AAA", "AAB")]

    aab_maj_scores = [float(x["majority_mean_score"]) for x in aab_rows]
    aab_min_scores = [float(x["minority_mean_score"]) for x in aab_rows]
    aab_margins = [float(x["majority_minus_minority"]) for x in aab_rows]
    aab_wrong_lt100 = sum(1 for x in aab_rows if float(x["majority_mean_score"]) < 100.0)
    aab_wrong_zero = sum(1 for x in aab_rows if float(x["majority_mean_score"]) == 0.0)

    cons_wrong_lt100 = sum(1 for x in consensus_rows if float(x["majority_mean_score"]) < 100.0)
    cons_wrong_zero = sum(1 for x in consensus_rows if float(x["majority_mean_score"]) == 0.0)

    denom = mean_o3 - mean_m
    eta = ((mean_v3 - mean_m) / denom) if abs(denom) > 1e-12 else None

    return {
        "n_tasks": n,
        "mean_O1_M": mean_m,
        "mean_O3": mean_o3,
        "mean_V3": mean_v3,
        "mean_per_task_upper_bound": mean_task_bound,
        "subset_mean_upper_bound": cat_bound,
        "recovery_rate_eta": eta,
        "patterns": {
            "AAA": pat_counts.get("AAA", 0),
            "AAB": pat_counts.get("AAB", 0),
            "ABC": pat_counts.get("ABC", 0),
            "AAA_rate": pat_counts.get("AAA", 0) / float(n),
            "AAB_rate": pat_counts.get("AAB", 0) / float(n),
            "ABC_rate": pat_counts.get("ABC", 0) / float(n),
        },
        "aab_diagnostics": {
            "count": len(aab_rows),
            "mean_majority_score": (sum(aab_maj_scores) / float(len(aab_rows))) if aab_rows else None,
            "mean_minority_score": (sum(aab_min_scores) / float(len(aab_rows))) if aab_rows else None,
            "mean_majority_minus_minority": (sum(aab_margins) / float(len(aab_rows))) if aab_rows else None,
            "wrong_consensus_lt100_count": aab_wrong_lt100,
            "wrong_consensus_lt100_rate": (aab_wrong_lt100 / float(len(aab_rows))) if aab_rows else None,
            "wrong_consensus_zero_count": aab_wrong_zero,
            "wrong_consensus_zero_rate": (aab_wrong_zero / float(len(aab_rows))) if aab_rows else None,
        },
        "all_consensus_diagnostics": {
            "count": len(consensus_rows),
            "wrong_consensus_lt100_count": cons_wrong_lt100,
            "wrong_consensus_lt100_rate": (cons_wrong_lt100 / float(len(consensus_rows))) if consensus_rows else None,
            "wrong_consensus_zero_count": cons_wrong_zero,
            "wrong_consensus_zero_rate": (cons_wrong_zero / float(len(consensus_rows))) if consensus_rows else None,
        },
    }


def _summarize_oracle_subset(rows: Sequence[Mapping[str, Any]], group: str) -> Dict[str, float]:
    n = float(len(rows))
    return {
        "n_tasks": len(rows),
        "O1": sum(float(r[group]["O1"]) for r in rows) / n,
        "O2": sum(float(r[group]["O2"]) for r in rows) / n,
        "O3": sum(float(r[group]["O3"]) for r in rows) / n,
        "Worst3": sum(float(r[group]["Worst3"]) for r in rows) / n,
        "PerfectCoverage1": sum(float(r[group]["PerfectCoverage1"]) for r in rows) / n,
        "PerfectCoverage2": sum(float(r[group]["PerfectCoverage2"]) for r in rows) / n,
        "PerfectCoverage3": sum(float(r[group]["PerfectCoverage3"]) for r in rows) / n,
        "ZeroRate": sum(float(r[group]["ZeroRate"]) for r in rows) / n,
    }


def run_stage_b() -> Dict[str, Any]:
    stage_a = json.loads(STAGE_A_PATH.read_text(encoding="utf-8"))
    score_rows = _load_jsonl(SCORES_PATH)
    gen_rows = _load_jsonl(GENERATIONS_PATH)

    score_map: Dict[Tuple[str, str, int], int] = {}
    for s in score_rows:
        score_map[(str(s["task_id"]), str(s["group"]), int(s["rep"]))] = int(s["score_int"])

    token_stats: Dict[str, Dict[str, List[int]]] = {
        GROUP_G3: {"in": [], "out": [], "total": []},
        GROUP_G5: {"in": [], "out": [], "total": []},
    }
    for g in gen_rows:
        grp = str(g["group"])
        in_t = g.get("in_tokens")
        out_t = g.get("out_tokens")
        if type(in_t) is int:
            token_stats[grp]["in"].append(in_t)
        if type(out_t) is int:
            token_stats[grp]["out"].append(out_t)
        if type(in_t) is int and type(out_t) is int:
            token_stats[grp]["total"].append(in_t + out_t)

    # Assemble per-task joined records
    by_task: Dict[str, Dict[str, Any]] = {}
    for sel in stage_a["selections"]:
        tid = str(sel["task_id"])
        grp = str(sel["group"])
        rep_scores = {rep: float(score_map[(tid, grp, rep)]) for rep in (1, 2, 3)}
        oracle = compute_exact_oracle_metrics([rep_scores[1], rep_scores[2], rep_scores[3]])
        ub = vote3_theoretical_upper_bound(oracle["O1"])

        grp_entry: Dict[str, Any] = dict(oracle)
        grp_entry["rep_scores"] = {str(r): rep_scores[r] for r in (1, 2, 3)}
        grp_entry["vote3_upper_bound"] = ub

        if sel["vote_eligible"]:
            for rule_key, src_key in (
                ("vote_distinct_invalid", "vote_distinct_invalid"),
                ("vote_pooled_invalid", "vote_pooled_invalid"),
            ):
                vinfo = sel[src_key]
                v3 = compute_vote3_score(rep_scores, vinfo)
                if v3 > ub + 1e-9:
                    raise ValueError(f"Vote@3={v3} exceeded theoretical bound {ub} on ({tid}, {grp}).")
                pat = str(vinfo["pattern"])
                maj_reps = list(vinfo["majority_reps"])
                min_reps = list(vinfo["minority_reps"])
                maj_mean = (sum(rep_scores[int(r)] for r in maj_reps) / float(len(maj_reps))) if maj_reps else None
                min_mean = (sum(rep_scores[int(r)] for r in min_reps) / float(len(min_reps))) if min_reps else None
                grp_entry[rule_key] = {
                    "pattern": pat,
                    "V3": v3,
                    "majority_mean_score": maj_mean,
                    "minority_mean_score": min_mean,
                    "majority_minus_minority": (maj_mean - min_mean) if (maj_mean is not None and min_mean is not None) else None,
                }
        else:
            grp_entry["vote_distinct_invalid"] = None
            grp_entry["vote_pooled_invalid"] = None

        t_rec = by_task.setdefault(
            tid,
            {
                "task_id": tid,
                "category": sel["category"],
                "is_clean_control": bool(sel["is_clean_control"]),
                "author_source": sel["author_source"],
                "vote_eligible": bool(sel["vote_eligible"]),
            },
        )
        t_rec[grp] = grp_entry

    all_tasks = [by_task[tid] for tid in sorted(by_task.keys())]
    if len(all_tasks) != 72:
        raise ValueError(f"Expected 72 joined tasks, got {len(all_tasks)}.")

    # Add per-task 3-term decomposition for vote-eligible tasks (G3 Single vs G5 Vote@3)
    for t in all_tasks:
        if t["vote_eligible"]:
            t["decomp_g3_vs_g5_distinct"] = compute_three_term_decomposition(
                s_score=t[GROUP_G3]["O1"],
                m_score=t[GROUP_G5]["O1"],
                o3_score=t[GROUP_G5]["O3"],
                v3_score=t[GROUP_G5]["vote_distinct_invalid"]["V3"],
            )
            t["decomp_g3_vs_g5_pooled"] = compute_three_term_decomposition(
                s_score=t[GROUP_G3]["O1"],
                m_score=t[GROUP_G5]["O1"],
                o3_score=t[GROUP_G5]["O3"],
                v3_score=t[GROUP_G5]["vote_pooled_invalid"]["V3"],
            )

    non_impl_tasks = [t for t in all_tasks if t["vote_eligible"]]

    # 1. Combinatorial Oracle summary (overall + by category)
    oracle_summary = {
        "overall_72": {
            GROUP_G3: _summarize_oracle_subset(all_tasks, GROUP_G3),
            GROUP_G5: _summarize_oracle_subset(all_tasks, GROUP_G5),
        },
        "by_category": {
            cat: {
                GROUP_G3: _summarize_oracle_subset([t for t in all_tasks if t["category"] == cat], GROUP_G3),
                GROUP_G5: _summarize_oracle_subset([t for t in all_tasks if t["category"] == cat], GROUP_G5),
            }
            for cat in CATEGORIES
        },
    }

    # 2. Vote@3 summary (54 non-impl + by category, both invalid rules, both G5 and G3)
    vote_summary = {}
    for rule_field in ("vote_distinct_invalid", "vote_pooled_invalid"):
        vote_summary[rule_field] = {
            "non_impl_54": {
                GROUP_G5: _summarize_vote_subset(non_impl_tasks, group=GROUP_G5, rule_field=rule_field),
                GROUP_G3: _summarize_vote_subset(non_impl_tasks, group=GROUP_G3, rule_field=rule_field),
            },
            "by_category": {
                cat: {
                    GROUP_G5: _summarize_vote_subset(
                        [t for t in non_impl_tasks if t["category"] == cat], group=GROUP_G5, rule_field=rule_field
                    ),
                    GROUP_G3: _summarize_vote_subset(
                        [t for t in non_impl_tasks if t["category"] == cat], group=GROUP_G3, rule_field=rule_field
                    ),
                }
                for cat in NON_IMPL_CATEGORIES
            },
        }

    # 3. 3-term decomposition summary (G3 Single vs G5 Vote@3 on 54 non-impl + by category)
    def _agg_decomp(subset: Sequence[Mapping[str, Any]], decomp_key: str) -> Dict[str, Any]:
        n = float(len(subset))
        mean_s = sum(t[GROUP_G3]["O1"] for t in subset) / n
        mean_m = sum(t[GROUP_G5]["O1"] for t in subset) / n
        mean_o3 = sum(t[GROUP_G5]["O3"] for t in subset) / n
        rule_k = "vote_distinct_invalid" if decomp_key.endswith("distinct") else "vote_pooled_invalid"
        mean_v3 = sum(t[GROUP_G5][rule_k]["V3"] for t in subset) / n
        dec = compute_three_term_decomposition(mean_s, mean_m, mean_o3, mean_v3)
        eta = ((mean_v3 - mean_m) / (mean_o3 - mean_m)) if abs(mean_o3 - mean_m) > 1e-12 else None
        dec["mean_S_G3_O1"] = mean_s
        dec["mean_M_G5_O1"] = mean_m
        dec["mean_G5_O3"] = mean_o3
        dec["mean_G5_V3"] = mean_v3
        dec["recovery_rate_eta"] = eta
        return dec

    decomp_summary = {
        "distinct_invalid": {
            "non_impl_54": _agg_decomp(non_impl_tasks, "decomp_g3_vs_g5_distinct"),
            "by_category": {
                cat: _agg_decomp([t for t in non_impl_tasks if t["category"] == cat], "decomp_g3_vs_g5_distinct")
                for cat in NON_IMPL_CATEGORIES
            },
        },
        "pooled_invalid": {
            "non_impl_54": _agg_decomp(non_impl_tasks, "decomp_g3_vs_g5_pooled"),
            "by_category": {
                cat: _agg_decomp([t for t in non_impl_tasks if t["category"] == cat], "decomp_g3_vs_g5_pooled")
                for cat in NON_IMPL_CATEGORIES
            },
        },
    }

    # 4. Primary & Secondary statistical comparisons
    def _eval_subset(subset: Sequence[Mapping[str, Any]], diff_fn) -> Dict[str, Any]:
        tids = [str(t["task_id"]) for t in subset]
        diffs = [float(diff_fn(t)) for t in subset]
        return _task_cluster_stats(tids, diffs, n_boot=BOOTSTRAP_N, seed=BOOTSTRAP_SEED)

    impl_clean_9 = [t for t in all_tasks if t["category"] == "lightweight_implementation" and t["is_clean_control"]]
    no_source_a_48 = [t for t in all_tasks if t["author_source"] != "Source A"]

    primary_oracle3 = {
        "overall_72": _eval_subset(all_tasks, lambda t: t[GROUP_G3]["O1"] - t[GROUP_G5]["O3"]),
        "by_category": {
            cat: _eval_subset(
                [t for t in all_tasks if t["category"] == cat],
                lambda t: t[GROUP_G3]["O1"] - t[GROUP_G5]["O3"],
            )
            for cat in CATEGORIES
        },
        "lightweight_implementation_Clean_9": _eval_subset(
            impl_clean_9, lambda t: t[GROUP_G3]["O1"] - t[GROUP_G5]["O3"]
        ),
        "excluding_Source_A_48": _eval_subset(
            no_source_a_48, lambda t: t[GROUP_G3]["O1"] - t[GROUP_G5]["O3"]
        ),
    }

    secondary_stats = {
        "G3_Single_minus_G5_Vote3_distinct": {
            "non_impl_54": _eval_subset(
                non_impl_tasks, lambda t: t[GROUP_G3]["O1"] - t[GROUP_G5]["vote_distinct_invalid"]["V3"]
            ),
            "by_category": {
                cat: _eval_subset(
                    [t for t in non_impl_tasks if t["category"] == cat],
                    lambda t: t[GROUP_G3]["O1"] - t[GROUP_G5]["vote_distinct_invalid"]["V3"],
                )
                for cat in NON_IMPL_CATEGORIES
            },
        },
        "G3_Single_minus_G5_Vote3_pooled": {
            "non_impl_54": _eval_subset(
                non_impl_tasks, lambda t: t[GROUP_G3]["O1"] - t[GROUP_G5]["vote_pooled_invalid"]["V3"]
            ),
        },
        "G3_Single_minus_G5_Oracle2": {
            "overall_72": _eval_subset(all_tasks, lambda t: t[GROUP_G3]["O1"] - t[GROUP_G5]["O2"]),
            "by_category": {
                cat: _eval_subset(
                    [t for t in all_tasks if t["category"] == cat],
                    lambda t: t[GROUP_G3]["O1"] - t[GROUP_G5]["O2"],
                )
                for cat in CATEGORIES
            },
        },
        "structure_x_parallel_interaction_I3": {
            "overall_72": _eval_subset(
                all_tasks,
                lambda t: (t[GROUP_G3]["O3"] - t[GROUP_G3]["O1"]) - (t[GROUP_G5]["O3"] - t[GROUP_G5]["O1"]),
            ),
            "by_category": {
                cat: _eval_subset(
                    [t for t in all_tasks if t["category"] == cat],
                    lambda t: (t[GROUP_G3]["O3"] - t[GROUP_G3]["O1"]) - (t[GROUP_G5]["O3"] - t[GROUP_G5]["O1"]),
                )
                for cat in CATEGORIES
            },
        },
    }

    # 5. Measured Token Comparison (G3 x 1 vs G5 x 1 / x 2 / x 3)
    g3_in = sum(token_stats[GROUP_G3]["in"]) / float(len(token_stats[GROUP_G3]["in"]))
    g3_out = sum(token_stats[GROUP_G3]["out"]) / float(len(token_stats[GROUP_G3]["out"]))
    g3_tot = sum(token_stats[GROUP_G3]["total"]) / float(len(token_stats[GROUP_G3]["total"]))
    g5_in = sum(token_stats[GROUP_G5]["in"]) / float(len(token_stats[GROUP_G5]["in"]))
    g5_out = sum(token_stats[GROUP_G5]["out"]) / float(len(token_stats[GROUP_G5]["out"]))
    g5_tot = sum(token_stats[GROUP_G5]["total"]) / float(len(token_stats[GROUP_G5]["total"]))

    ov_g3 = oracle_summary["overall_72"][GROUP_G3]
    ov_g5 = oracle_summary["overall_72"][GROUP_G5]
    v3_g5_54 = vote_summary["vote_distinct_invalid"]["non_impl_54"][GROUP_G5]["mean_V3"]
    g3_54_o1 = sum(t[GROUP_G3]["O1"] for t in non_impl_tasks) / float(len(non_impl_tasks))
    g5_54_o1 = sum(t[GROUP_G5]["O1"] for t in non_impl_tasks) / float(len(non_impl_tasks))
    g5_54_o2 = sum(t[GROUP_G5]["O2"] for t in non_impl_tasks) / float(len(non_impl_tasks))
    g5_54_o3 = sum(t[GROUP_G5]["O3"] for t in non_impl_tasks) / float(len(non_impl_tasks))

    token_comparison = [
        {
            "strategy": "G3 x 1 (Single)",
            "calls": 1,
            "mean_in_tokens": g3_in,
            "mean_out_tokens": g3_out,
            "mean_total_tokens": g3_tot,
            "all72_mean_score": ov_g3["O1"],
            "all72_perfect_coverage": ov_g3["PerfectCoverage1"],
            "non_impl54_mean_score": g3_54_o1,
        },
        {
            "strategy": "G5 x 1 (Single)",
            "calls": 1,
            "mean_in_tokens": g5_in,
            "mean_out_tokens": g5_out,
            "mean_total_tokens": g5_tot,
            "all72_mean_score": ov_g5["O1"],
            "all72_perfect_coverage": ov_g5["PerfectCoverage1"],
            "non_impl54_mean_score": g5_54_o1,
        },
        {
            "strategy": "G5 x 2 (Oracle@2)",
            "calls": 2,
            "mean_in_tokens": 2.0 * g5_in,
            "mean_out_tokens": 2.0 * g5_out,
            "mean_total_tokens": 2.0 * g5_tot,
            "all72_mean_score": ov_g5["O2"],
            "all72_perfect_coverage": ov_g5["PerfectCoverage2"],
            "non_impl54_mean_score": g5_54_o2,
        },
        {
            "strategy": "G5 x 3 (Oracle@3)",
            "calls": 3,
            "mean_in_tokens": 3.0 * g5_in,
            "mean_out_tokens": 3.0 * g5_out,
            "mean_total_tokens": 3.0 * g5_tot,
            "all72_mean_score": ov_g5["O3"],
            "all72_perfect_coverage": ov_g5["PerfectCoverage3"],
            "non_impl54_mean_score": g5_54_o3,
        },
        {
            "strategy": "G5 x 3 (Vote@3, non-impl 54)",
            "calls": 3,
            "mean_in_tokens": 3.0 * g5_in,
            "mean_out_tokens": 3.0 * g5_out,
            "mean_total_tokens": 3.0 * g5_tot,
            "all72_mean_score": None,
            "all72_perfect_coverage": None,
            "non_impl54_mean_score": v3_g5_54,
        },
    ]

    report = {
        "schema_version": "1.0.0",
        "experiment_phase": "CYCLE_3A_REPLAY_AND_SELECTION",
        "bootstrap_config": {"n_boot": BOOTSTRAP_N, "seed": BOOTSTRAP_SEED},
        "oracle_summary": oracle_summary,
        "vote_summary": vote_summary,
        "three_term_decomposition": decomp_summary,
        "primary_G3_Single_minus_G5_Oracle3": primary_oracle3,
        "secondary_statistics": secondary_stats,
        "token_comparison": token_comparison,
        "per_task_records": all_tasks,
    }

    OUT_REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_REPORT_JSON.write_bytes((json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    # Render phase1_summary.md
    md: List[str] = [
        "# STRUCTURE-vs-SAMPLING Phase 1 (`CYCLE_3A_REPLAY_AND_SELECTION`) Summary",
        "",
        f"- **Dataset**: Existing Cycle 2B 432 responses (72 tasks x 2 groups x 3 reps, API calls = `0`)",
        f"- **Bootstrap**: Task-cluster bootstrap `n_boot={BOOTSTRAP_N}`, `seed={BOOTSTRAP_SEED}`",
        "",
        "## 1. Exact Combinatorial Enumeration (72 Tasks x 2 Groups)",
        "| Subset | Group | O1 (Single) | O2 (Oracle@2) | O3 (Oracle@3) | Worst@3 | Perfect@1 | Perfect@2 | Perfect@3 | ZeroRate |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label, sub in [("Overall (72)", oracle_summary["overall_72"])] + [
        (cat, oracle_summary["by_category"][cat]) for cat in CATEGORIES
    ]:
        for grp in (GROUP_G3, GROUP_G5):
            st = sub[grp]
            md.append(
                f"| {label} | `{grp}` | {st['O1']:.2f} | {st['O2']:.2f} | {st['O3']:.2f} | {st['Worst3']:.2f} "
                f"| {st['PerfectCoverage1']*100:.1f}% | {st['PerfectCoverage2']*100:.1f}% | {st['PerfectCoverage3']*100:.1f}% | {st['ZeroRate']*100:.1f}% |"
            )

    md.extend([
        "",
        "## 2. Primary Comparison: `G3 Single - G5 Oracle@3`",
        "| Stratum | Tasks | Mean Diff (G3 O1 - G5 O3) | Bootstrap 95% CI | Sign Test p (pos/neg/tie) | LOTO [min, max] |",
        "| :--- | ---: | ---: | :---: | :--- | :---: |",
    ])
    primary_rows = [
        ("Overall (72)", primary_oracle3["overall_72"]),
        ("structural_discovery (18)", primary_oracle3["by_category"]["structural_discovery"]),
        ("empirical_anatomy (18)", primary_oracle3["by_category"]["empirical_anatomy"]),
        ("logic_trap (18)", primary_oracle3["by_category"]["logic_trap"]),
        ("lightweight_implementation (18)", primary_oracle3["by_category"]["lightweight_implementation"]),
        ("lightweight_implementation::Clean (9)", primary_oracle3["lightweight_implementation_Clean_9"]),
        ("Excluding Source A (48)", primary_oracle3["excluding_Source_A_48"]),
    ]
    for label, st in primary_rows:
        sn = st["sign_test"]
        md.append(
            f"| {label} | {st['n_tasks']} | {st['mean_diff']:+.2f} | [{st['bootstrap_95_ci'][0]:+.2f}, {st['bootstrap_95_ci'][1]:+.2f}] "
            f"| {sn['p_value']:.5g} ({sn['n_pos']}/{sn['n_neg']}/{sn['n_ties']}) | [{st['loto_min']:+.2f}, {st['loto_max']:+.2f}] |"
        )

    md.extend([
        "",
        "## 3. Non-Implementation 54 Tasks: `Vote@3`, AAA/AAB/ABC Distribution & Recovery Rate (Primary Rule: Invalid Distinct)",
        "| Subset | Group | M (O1) | V3 (Vote@3) | O3 (Oracle@3) | Bound (Task Mean / Subset) | Recovery eta | AAA / AAB / ABC | AAB (Maj - Min) | AAB Wrong (<100 / ==0) |",
        "| :--- | :--- | ---: | ---: | ---: | :---: | ---: | :---: | ---: | :---: |",
    ])
    v_dist = vote_summary["vote_distinct_invalid"]
    for label, sub in [("Non-Impl (54)", v_dist["non_impl_54"])] + [
        (cat, v_dist["by_category"][cat]) for cat in NON_IMPL_CATEGORIES
    ]:
        for grp in (GROUP_G5, GROUP_G3):
            vs = sub[grp]
            p = vs["patterns"]
            aab = vs["aab_diagnostics"]
            eta_s = f"{vs['recovery_rate_eta']*100:.1f}%" if vs["recovery_rate_eta"] is not None else "N/A"
            margin_s = f"{aab['mean_majority_minus_minority']:+.2f}" if aab["mean_majority_minus_minority"] is not None else "N/A"
            w_s = (
                f"{aab['wrong_consensus_lt100_count']}/{aab['count']} ({aab['wrong_consensus_lt100_rate']*100:.1f}%) / "
                f"{aab['wrong_consensus_zero_count']}/{aab['count']}"
                if aab["count"] > 0
                else "0/0"
            )
            md.append(
                f"| {label} | `{grp}` | {vs['mean_O1_M']:.2f} | {vs['mean_V3']:.2f} | {vs['mean_O3']:.2f} "
                f"| {vs['mean_per_task_upper_bound']:.2f} / {vs['subset_mean_upper_bound']:.2f} | {eta_s} "
                f"| {p['AAA']} / {p['AAB']} / {p['ABC']} | {margin_s} | {w_s} |"
            )

    md.extend([
        "",
        "## 4. Three-Term Identity Decomposition (`S - V3 = G_structure - G_search + L_selection`, G3 Single vs G5 Vote@3)",
        "| Subset | S (G3 O1) | M (G5 O1) | G5 O3 | G5 V3 | S - V3 | G_structure (S-M) | G_search (O3-M) | L_selection (O3-V3) | Recovery eta |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    d_dist = decomp_summary["distinct_invalid"]
    for label, dec in [("Non-Impl (54)", d_dist["non_impl_54"])] + [
        (cat, d_dist["by_category"][cat]) for cat in NON_IMPL_CATEGORIES
    ]:
        eta_s = f"{dec['recovery_rate_eta']*100:.1f}%" if dec["recovery_rate_eta"] is not None else "N/A"
        md.append(
            f"| {label} | {dec['mean_S_G3_O1']:.2f} | {dec['mean_M_G5_O1']:.2f} | {dec['mean_G5_O3']:.2f} | {dec['mean_G5_V3']:.2f} "
            f"| {dec['S_minus_V3']:+.2f} | {dec['G_structure']:+.2f} | {dec['G_search']:+.2f} | {dec['L_selection']:+.2f} | {eta_s} |"
        )

    md.extend([
        "",
        "## 5. Secondary Comparisons (`G3 Single - G5 Vote@3`, `G3 Single - G5 Oracle@2`, Interaction `I3`)",
        "| Comparison | Tasks | Mean Diff | Bootstrap 95% CI | Sign Test p (pos/neg/tie) | LOTO [min, max] |",
        "| :--- | ---: | ---: | :---: | :--- | :---: |",
    ])
    sec_rows = [
        ("G3 Single - G5 Vote@3 (Non-Impl 54, distinct invalid)", secondary_stats["G3_Single_minus_G5_Vote3_distinct"]["non_impl_54"]),
        ("G3 Single - G5 Vote@3 (Non-Impl 54, pooled invalid)", secondary_stats["G3_Single_minus_G5_Vote3_pooled"]["non_impl_54"]),
        ("G3 Single - G5 Vote@3 (structural_discovery 18)", secondary_stats["G3_Single_minus_G5_Vote3_distinct"]["by_category"]["structural_discovery"]),
        ("G3 Single - G5 Vote@3 (empirical_anatomy 18)", secondary_stats["G3_Single_minus_G5_Vote3_distinct"]["by_category"]["empirical_anatomy"]),
        ("G3 Single - G5 Vote@3 (logic_trap 18)", secondary_stats["G3_Single_minus_G5_Vote3_distinct"]["by_category"]["logic_trap"]),
        ("G3 Single - G5 Oracle@2 (Overall 72)", secondary_stats["G3_Single_minus_G5_Oracle2"]["overall_72"]),
        ("Interaction I3 = (G3 O3-O1) - (G5 O3-O1) (Overall 72)", secondary_stats["structure_x_parallel_interaction_I3"]["overall_72"]),
    ]
    for label, st in sec_rows:
        sn = st["sign_test"]
        md.append(
            f"| {label} | {st['n_tasks']} | {st['mean_diff']:+.2f} | [{st['bootstrap_95_ci'][0]:+.2f}, {st['bootstrap_95_ci'][1]:+.2f}] "
            f"| {sn['p_value']:.5g} ({sn['n_pos']}/{sn['n_neg']}/{sn['n_ties']}) | [{st['loto_min']:+.2f}, {st['loto_max']:+.2f}] |"
        )

    md.extend([
        "",
        "## 6. Measured Token Budget vs. Score / Coverage Tradeoff",
        "| Strategy | Calls | Mean In Tokens | Mean Out Tokens | Mean Total Tokens | All-72 Mean Score | All-72 Perfect Coverage | Non-Impl-54 Mean Score |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in token_comparison:
        a72 = f"{row['all72_mean_score']:.2f}" if row["all72_mean_score"] is not None else "N/A"
        p72 = f"{row['all72_perfect_coverage']*100:.1f}%" if row["all72_perfect_coverage"] is not None else "N/A"
        md.append(
            f"| {row['strategy']} | {row['calls']} | {row['mean_in_tokens']:.1f} | {row['mean_out_tokens']:.1f} "
            f"| {row['mean_total_tokens']:.1f} | {a72} | {p72} | {row['non_impl54_mean_score']:.2f} |"
        )

    OUT_SUMMARY_MD.write_bytes(("\n".join(md) + "\n").encode("utf-8"))
    return report


def main() -> int:
    report = run_stage_b()
    print(
        json.dumps(
            {
                "phase": report["experiment_phase"],
                "primary_overall_72": report["primary_G3_Single_minus_G5_Oracle3"]["overall_72"],
                "primary_structural_discovery_18": report["primary_G3_Single_minus_G5_Oracle3"]["by_category"]["structural_discovery"],
                "vote3_non_impl_54_G5": report["vote_summary"]["vote_distinct_invalid"]["non_impl_54"][GROUP_G5],
                "summary_md": str(OUT_SUMMARY_MD),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
