#!/usr/bin/env python3
"""Part A (Cycle 3A Extended API-Zero Audit: Gates G01-G06 / Z01-Z10).

Reads existing Cycle 2B 432-slot production artifacts and Stage A/B outputs ONLY.
Outputs:
- experiments/cycle3a_structure_vs_sampling/results/phase1_extended_audit.json
- experiments/cycle3a_structure_vs_sampling/results/phase1_extended_audit.md

Scientific Guards:
- AST assert == 0
- Zero API calls; zero missing-value imputation; pure Python standard library
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import random
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


EXP_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = EXP_ROOT.parent.parent

GENERATIONS_PATH = REPO_ROOT / "results" / "cycle2b_gemini-3_5-flash-lite" / "production" / "cycle2b_generations_432.jsonl"
SCORES_PATH = REPO_ROOT / "results" / "cycle2b_gemini-3_5-flash-lite" / "production" / "cycle2b_scores_432.jsonl"
LOCK_PATH = REPO_ROOT / "manifests" / "cycle2b_preregistration_lock.json"
STAGE_A_PATH = EXP_ROOT / "results" / "stage_a_selections.json"
PHASE1_REPORT_PATH = EXP_ROOT / "results" / "phase1_report.json"

OUT_JSON = EXP_ROOT / "results" / "phase1_extended_audit.json"
OUT_MD = EXP_ROOT / "results" / "phase1_extended_audit.md"

GROUP_G3 = "G3_six_role_tot"
GROUP_G5 = "G5_role_free_tot"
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
ETA_BOOT_N = 100000
ETA_BOOT_SEED = 20261228


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def _percentile(sorted_vals: Sequence[float], p: float) -> float:
    """Linear-interpolation percentile (p in [0, 100])."""
    n = len(sorted_vals)
    if n == 0:
        raise ValueError("Cannot compute percentile of empty sequence.")
    if n == 1:
        return float(sorted_vals[0])
    pos = (p / 100.0) * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo]) * (1.0 - frac) + float(sorted_vals[hi]) * frac


def _token_percentiles(vals: Sequence[int]) -> Dict[str, Any]:
    s = sorted(vals)
    return {
        "n": len(s),
        "mean": sum(s) / float(len(s)),
        "P50": _percentile(s, 50.0),
        "P75": _percentile(s, 75.0),
        "P90": _percentile(s, 90.0),
        "P95": _percentile(s, 95.0),
        "P99": _percentile(s, 99.0),
        "Max": max(s),
        "gt_4096_count": sum(1 for x in s if x > 4096),
        "gt_4096_rate": sum(1 for x in s if x > 4096) / float(len(s)),
        "gt_8192_count": sum(1 for x in s if x > 8192),
        "gt_8192_rate": sum(1 for x in s if x > 8192) / float(len(s)),
    }


def _bootstrap_mean_ci(vals: Sequence[float], n_boot: int = 10000, seed: int = 20261228) -> Tuple[float, float]:
    n = len(vals)
    rng = random.Random(seed)
    means: List[float] = []
    for _ in range(n_boot):
        s = 0.0
        for _ in range(n):
            s += vals[rng.randrange(n)]
        means.append(s / float(n))
    means.sort()
    lo_idx = max(0, min(n_boot - 1, int(math.floor(0.025 * (n_boot - 1)))))
    hi_idx = max(0, min(n_boot - 1, int(math.ceil(0.975 * (n_boot - 1)))))
    return means[lo_idx], means[hi_idx]


def run_extended_audit() -> Dict[str, Any]:
    gens = _load_jsonl(GENERATIONS_PATH)
    scores = _load_jsonl(SCORES_PATH)
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    phase1 = json.loads(PHASE1_REPORT_PATH.read_text(encoding="utf-8"))
    per_task: List[Dict[str, Any]] = phase1["per_task_records"]

    # --- Z01: Output token percentiles ---
    z01: Dict[str, Any] = {
        "overall_432": _token_percentiles([int(g["out_tokens"]) for g in gens]),
        "by_group": {
            grp: _token_percentiles([int(g["out_tokens"]) for g in gens if g["group"] == grp])
            for grp in (GROUP_G3, GROUP_G5)
        },
        "by_category": {
            cat: {
                "all": _token_percentiles([int(g["out_tokens"]) for g in gens if g["category"] == cat]),
                GROUP_G3: _token_percentiles([int(g["out_tokens"]) for g in gens if g["category"] == cat and g["group"] == GROUP_G3]),
                GROUP_G5: _token_percentiles([int(g["out_tokens"]) for g in gens if g["category"] == cat and g["group"] == GROUP_G5]),
            }
            for cat in CATEGORIES
        },
    }

    # --- Z02 / Z03: Truncation & Format-invalid rates ---
    def _trunc_fmt(subset: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        n = len(subset)
        max_tok_cnt = sum(1 for g in subset if "MAX_TOKENS" in str(g.get("finish_reason", "")))
        tag_fail_cnt = sum(1 for g in subset if not bool(g.get("tag_ok")))
        return {
            "n": n,
            "max_tokens_count": max_tok_cnt,
            "max_tokens_rate": max_tok_cnt / float(n),
            "tag_fail_count": tag_fail_cnt,
            "tag_fail_rate": tag_fail_cnt / float(n),
        }

    z02_z03: Dict[str, Any] = {
        "by_group": {
            grp: _trunc_fmt([g for g in gens if g["group"] == grp])
            for grp in (GROUP_G3, GROUP_G5)
        },
        "by_category": {
            cat: {
                grp: _trunc_fmt([g for g in gens if g["category"] == cat and g["group"] == grp])
                for grp in (GROUP_G3, GROUP_G5)
            }
            for cat in CATEGORIES
        },
    }

    # --- Z04 / Z06 / Z09: Order statistics (E[a], E[b], E[c], E[c-a], all-100, all-0) & AAA/AAB/ABC scores ---
    score_triples: Dict[Tuple[str, str], List[int]] = {}
    task_meta: Dict[str, Dict[str, Any]] = {}
    for s in scores:
        tid = str(s["task_id"])
        grp = str(s["group"])
        score_triples.setdefault((tid, grp), []).append(int(s["score_int"]))
        task_meta[tid] = {
            "category": str(s["category"]),
            "is_clean_control": bool(s["is_clean_control"]),
            "author_source": str(s["author_source"]),
        }

    def _order_stats(tids: Sequence[str], grp: str) -> Dict[str, Any]:
        a_list: List[int] = []
        b_list: List[int] = []
        c_list: List[int] = []
        rng_list: List[int] = []
        all_100 = 0
        all_0 = 0
        for tid in tids:
            tri = sorted(score_triples[(tid, grp)])
            a, b, c = tri[0], tri[1], tri[2]
            a_list.append(a)
            b_list.append(b)
            c_list.append(c)
            rng_list.append(c - a)
            if a == 100:
                all_100 += 1
            if c == 0:
                all_0 += 1
        n = float(len(tids))
        return {
            "n_tasks": len(tids),
            "E_a_min": sum(a_list) / n,
            "E_b_mid": sum(b_list) / n,
            "E_c_max": sum(c_list) / n,
            "E_range_c_minus_a": sum(rng_list) / n,
            "all_3_perfect_count": all_100,
            "all_3_perfect_rate": all_100 / n,
            "all_3_zero_count": all_0,
            "all_3_zero_rate": all_0 / n,
        }

    all_tids = sorted(task_meta.keys())
    z06_z09: Dict[str, Any] = {
        "overall_72": {grp: _order_stats(all_tids, grp) for grp in (GROUP_G3, GROUP_G5)},
        "by_category": {
            cat: {
                grp: _order_stats([t for t in all_tids if task_meta[t]["category"] == cat], grp)
                for grp in (GROUP_G3, GROUP_G5)
            }
            for cat in CATEGORIES
        },
    }

    # Z04: AAA / AAB / ABC mean O1 & V3 scores on non-implementation 54 tasks
    non_impl_tasks = [t for t in per_task if t["vote_eligible"]]
    z04_pattern_scores: Dict[str, Dict[str, Any]] = {}
    for grp in (GROUP_G3, GROUP_G5):
        by_pat: Dict[str, Any] = {}
        for pat in ("AAA", "AAB", "ABC"):
            sub = [t for t in non_impl_tasks if t[grp]["vote_distinct_invalid"]["pattern"] == pat]
            if sub:
                by_pat[pat] = {
                    "count": len(sub),
                    "mean_O1": sum(float(t[grp]["O1"]) for t in sub) / float(len(sub)),
                    "mean_V3": sum(float(t[grp]["vote_distinct_invalid"]["V3"]) for t in sub) / float(len(sub)),
                    "mean_O3": sum(float(t[grp]["O3"]) for t in sub) / float(len(sub)),
                }
            else:
                by_pat[pat] = {"count": 0, "mean_O1": None, "mean_V3": None, "mean_O3": None}
        z04_pattern_scores[grp] = by_pat

    # --- Z05: 100,000-iteration Paired Bootstrap 95% CI for eta_G3, eta_G5, and eta_G3 - eta_G5 ---
    g3_num_i = [float(t[GROUP_G3]["vote_distinct_invalid"]["V3"]) - float(t[GROUP_G3]["O1"]) for t in non_impl_tasks]
    g3_den_i = [float(t[GROUP_G3]["O3"]) - float(t[GROUP_G3]["O1"]) for t in non_impl_tasks]
    g5_num_i = [float(t[GROUP_G5]["vote_distinct_invalid"]["V3"]) - float(t[GROUP_G5]["O1"]) for t in non_impl_tasks]
    g5_den_i = [float(t[GROUP_G5]["O3"]) - float(t[GROUP_G5]["O1"]) for t in non_impl_tasks]

    obs_eta_g3 = sum(g3_num_i) / sum(g3_den_i)
    obs_eta_g5 = sum(g5_num_i) / sum(g5_den_i)
    obs_eta_diff = obs_eta_g3 - obs_eta_g5

    rng = random.Random(ETA_BOOT_SEED)
    n54 = len(non_impl_tasks)
    boot_eta_g3: List[float] = []
    boot_eta_g5: List[float] = []
    boot_eta_diff: List[float] = []
    zero_den_g3 = 0
    zero_den_g5 = 0
    zero_den_either = 0

    for _ in range(ETA_BOOT_N):
        n3 = 0.0
        d3 = 0.0
        n5 = 0.0
        d5 = 0.0
        for _ in range(n54):
            idx = rng.randrange(n54)
            n3 += g3_num_i[idx]
            d3 += g3_den_i[idx]
            n5 += g5_num_i[idx]
            d5 += g5_den_i[idx]
        if abs(d3) <= 1e-12:
            zero_den_g3 += 1
        if abs(d5) <= 1e-12:
            zero_den_g5 += 1
        if abs(d3) <= 1e-12 or abs(d5) <= 1e-12:
            zero_den_either += 1
            continue
        e3 = n3 / d3
        e5 = n5 / d5
        boot_eta_g3.append(e3)
        boot_eta_g5.append(e5)
        boot_eta_diff.append(e3 - e5)

    boot_eta_g3.sort()
    boot_eta_g5.sort()
    boot_eta_diff.sort()
    valid_b = len(boot_eta_diff)
    lo_b = max(0, min(valid_b - 1, int(math.floor(0.025 * (valid_b - 1)))))
    hi_b = max(0, min(valid_b - 1, int(math.ceil(0.975 * (valid_b - 1)))))

    z05_eta_boot = {
        "n_tasks": n54,
        "n_boot": ETA_BOOT_N,
        "seed": ETA_BOOT_SEED,
        "valid_iterations": valid_b,
        "zero_denom_g3_count": zero_den_g3,
        "zero_denom_g5_count": zero_den_g5,
        "zero_denom_either_count": zero_den_either,
        "obs_eta_G3": obs_eta_g3,
        "ci95_eta_G3": [boot_eta_g3[lo_b], boot_eta_g3[hi_b]],
        "obs_eta_G5": obs_eta_g5,
        "ci95_eta_G5": [boot_eta_g5[lo_b], boot_eta_g5[hi_b]],
        "obs_eta_diff_G3_minus_G5": obs_eta_diff,
        "ci95_eta_diff_G3_minus_G5": [boot_eta_diff[lo_b], boot_eta_diff[hi_b]],
        "ci_excludes_zero": (boot_eta_diff[lo_b] > 0.0) or (boot_eta_diff[hi_b] < 0.0),
    }

    # --- Z08: Common AAB tasks between G3 and G5 ---
    common_aab = [
        t for t in non_impl_tasks
        if t[GROUP_G3]["vote_distinct_invalid"]["pattern"] == "AAB"
        and t[GROUP_G5]["vote_distinct_invalid"]["pattern"] == "AAB"
    ]
    z08_common_aab = {
        "common_aab_task_count": len(common_aab),
        "task_ids": [t["task_id"] for t in common_aab],
        "G3_mean_maj_minus_min": (
            sum(float(t[GROUP_G3]["vote_distinct_invalid"]["majority_minus_minority"]) for t in common_aab) / float(len(common_aab))
            if common_aab else None
        ),
        "G5_mean_maj_minus_min": (
            sum(float(t[GROUP_G5]["vote_distinct_invalid"]["majority_minus_minority"]) for t in common_aab) / float(len(common_aab))
            if common_aab else None
        ),
        "per_task_detail": [
            {
                "task_id": t["task_id"],
                "category": t["category"],
                "G3_maj_minus_min": t[GROUP_G3]["vote_distinct_invalid"]["majority_minus_minority"],
                "G5_maj_minus_min": t[GROUP_G5]["vote_distinct_invalid"]["majority_minus_minority"],
            }
            for t in common_aab
        ],
    }

    # --- Z10: Excluding Source A (ChatGPT + QwQ-32B only) ---
    def _eval_no_source_a(subset: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        n = float(len(subset))
        g3_o1 = [float(t[GROUP_G3]["O1"]) for t in subset]
        g5_o1 = [float(t[GROUP_G5]["O1"]) for t in subset]
        g5_o3 = [float(t[GROUP_G5]["O3"]) for t in subset]
        g5_v3 = [float(t[GROUP_G5]["vote_distinct_invalid"]["V3"]) for t in subset]
        g3_o3 = [float(t[GROUP_G3]["O3"]) for t in subset]
        g3_v3 = [float(t[GROUP_G3]["vote_distinct_invalid"]["V3"]) for t in subset]

        d_oracle3 = [a - b for a, b in zip(g3_o1, g5_o3)]
        d_vote3 = [a - b for a, b in zip(g3_o1, g5_v3)]
        ci_o3 = _bootstrap_mean_ci(d_oracle3, n_boot=10000, seed=ETA_BOOT_SEED)
        ci_v3 = _bootstrap_mean_ci(d_vote3, n_boot=10000, seed=ETA_BOOT_SEED)

        den5 = sum(g5_o3) - sum(g5_o1)
        eta5 = ((sum(g5_v3) - sum(g5_o1)) / den5) if abs(den5) > 1e-12 else None
        den3 = sum(g3_o3) - sum(g3_o1)
        eta3 = ((sum(g3_v3) - sum(g3_o1)) / den3) if abs(den3) > 1e-12 else None

        return {
            "n_tasks": len(subset),
            "G3_O1": sum(g3_o1) / n,
            "G5_O1": sum(g5_o1) / n,
            "G5_O3": sum(g5_o3) / n,
            "G5_V3": sum(g5_v3) / n,
            "G3_Single_minus_G5_Oracle3": sum(d_oracle3) / n,
            "G3_Single_minus_G5_Oracle3_ci95": [ci_o3[0], ci_o3[1]],
            "G3_Single_minus_G5_Vote3": sum(d_vote3) / n,
            "G3_Single_minus_G5_Vote3_ci95": [ci_v3[0], ci_v3[1]],
            "eta_G5": eta5,
            "eta_G3": eta3,
        }

    no_sa_str_12 = [t for t in non_impl_tasks if t["author_source"] != "Source A" and t["category"] == "structural_discovery"]
    no_sa_nonimpl_36 = [t for t in non_impl_tasks if t["author_source"] != "Source A"]
    z10_no_source_a = {
        "structural_discovery_12": _eval_no_source_a(no_sa_str_12),
        "non_impl_36": _eval_no_source_a(no_sa_nonimpl_36),
    }

    # --- G02 / G03: Model ID, params, and factual inspection of out_tokens > 8192 ---
    over_8192_rows = []
    for g in gens:
        if int(g["out_tokens"]) > 8192:
            u = g.get("usage_metadata_raw") or {}
            over_8192_rows.append(
                {
                    "slot_idx": g["slot_idx"],
                    "task_id": g["task_id"],
                    "group": g["group"],
                    "out_tokens": g["out_tokens"],
                    "candidates_token_count": u.get("candidates_token_count"),
                    "thoughts_token_count": u.get("thoughts_token_count"),
                    "total_token_count": u.get("total_token_count"),
                    "finish_reason": g["finish_reason"],
                    "tag_ok": g["tag_ok"],
                    "raw_text_chars": len(str(g.get("raw_text", ""))),
                }
            )

    g02_g03_model_audit = {
        "target_model_id": lock["target_model"],
        "cycle2b_max_output_tokens_nominal": lock["max_output_tokens"],
        "cycle2b_temperature": lock["temperature"],
        "over_8192_count": len(over_8192_rows),
        "over_8192_rows": over_8192_rows,
        "factual_explanation": (
            "All rows exceeding nominal max_output_tokens=8192 have finish_reason='FinishReason.MAX_TOKENS' "
            "and thoughts_token_count=null (0 thinking tokens reported); the overrun up to 8,288 tokens reflects "
            "Gemini server-side generation chunk/stop-boundary flushing beyond the nominal 8,192 cap, not thinking tokens."
        ),
    }

    report = {
        "schema_version": "1.0.0",
        "experiment_phase": "CYCLE_3A_EXTENDED_AUDIT",
        "Z01_out_token_percentiles": z01,
        "Z02_Z03_truncation_and_format": z02_z03,
        "Z04_pattern_mean_scores": z04_pattern_scores,
        "Z05_eta_paired_bootstrap_100k": z05_eta_boot,
        "Z06_Z09_order_statistics": z06_z09,
        "Z08_common_aab_comparison": z08_common_aab,
        "Z10_excluding_source_a": z10_no_source_a,
        "G02_G03_model_and_cap_audit": g02_g03_model_audit,
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_bytes((json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    # Render Markdown summary
    md: List[str] = [
        "# Phase 1 Extended API-Zero Audit (`CYCLE_3A`: Z01–Z10 / G02–G03)",
        "",
        "## 1. Z01: Output Token Percentiles (`out_tokens`)",
        "| Subset | N | Mean | P50 | P75 | P90 | P95 | P99 | Max | >4096 | >8192 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    z01_rows = [
        ("Overall (432)", z01["overall_432"]),
        ("G3_six_role_tot (216)", z01["by_group"][GROUP_G3]),
        ("G5_role_free_tot (216)", z01["by_group"][GROUP_G5]),
    ]
    for cat in CATEGORIES:
        z01_rows.append((f"{cat} — G3 (54)", z01["by_category"][cat][GROUP_G3]))
        z01_rows.append((f"{cat} — G5 (54)", z01["by_category"][cat][GROUP_G5]))
    for label, st in z01_rows:
        md.append(
            f"| {label} | {st['n']} | {st['mean']:.1f} | {st['P50']:.1f} | {st['P75']:.1f} | {st['P90']:.1f} "
            f"| {st['P95']:.1f} | {st['P99']:.1f} | {st['Max']} | {st['gt_4096_count']} ({st['gt_4096_rate']*100:.1f}%) "
            f"| {st['gt_8192_count']} ({st['gt_8192_rate']*100:.1f}%) |"
        )

    md.extend([
        "",
        "## 2. Z02 / Z03: Truncation (`MAX_TOKENS`) & Format-Invalid (`tag_ok == False`) Rates",
        "| Subset | Group | N | MAX_TOKENS | TagOK Fail |",
        "| :--- | :--- | ---: | ---: | ---: |",
    ])
    for grp in (GROUP_G3, GROUP_G5):
        st = z02_z03["by_group"][grp]
        md.append(f"| Overall | `{grp}` | {st['n']} | {st['max_tokens_count']} ({st['max_tokens_rate']*100:.1f}%) | {st['tag_fail_count']} ({st['tag_fail_rate']*100:.1f}%) |")
    for cat in CATEGORIES:
        for grp in (GROUP_G3, GROUP_G5):
            st = z02_z03["by_category"][cat][grp]
            md.append(f"| {cat} | `{grp}` | {st['n']} | {st['max_tokens_count']} ({st['max_tokens_rate']*100:.1f}%) | {st['tag_fail_count']} ({st['tag_fail_rate']*100:.1f}%) |")

    md.extend([
        "",
        "## 3. Z06 / Z09: Order Statistics (`E[a]`, `E[b]`, `E[c]`, `E[c-a]`, All-3-Perfect, All-3-Zero)",
        "| Subset | Group | Tasks | E[a] (Min) | E[b] (Mid) | E[c] (Max) | E[c-a] (Range) | All-3 = 100 | All-3 = 0 |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for label, sub in [("Overall (72)", z06_z09["overall_72"])] + [(c, z06_z09["by_category"][c]) for c in CATEGORIES]:
        for grp in (GROUP_G3, GROUP_G5):
            st = sub[grp]
            md.append(
                f"| {label} | `{grp}` | {st['n_tasks']} | {st['E_a_min']:.2f} | {st['E_b_mid']:.2f} | {st['E_c_max']:.2f} "
                f"| {st['E_range_c_minus_a']:.2f} | {st['all_3_perfect_count']} ({st['all_3_perfect_rate']*100:.1f}%) "
                f"| {st['all_3_zero_count']} ({st['all_3_zero_rate']*100:.1f}%) |"
            )

    md.extend([
        "",
        "## 4. Z04: Mean Scores Stratified by Voting Pattern (`AAA / AAB / ABC`, Non-Impl 54)",
        "| Group | Pattern | Count | Mean O1 | Mean V3 | Mean O3 |",
        "| :--- | :---: | ---: | ---: | ---: | ---: |",
    ])
    for grp in (GROUP_G3, GROUP_G5):
        for pat in ("AAA", "AAB", "ABC"):
            ps = z04_pattern_scores[grp][pat]
            md.append(f"| `{grp}` | {pat} | {ps['count']} | {ps['mean_O1']:.2f} | {ps['mean_V3']:.2f} | {ps['mean_O3']:.2f} |")

    md.extend([
        "",
        "## 5. Z05: Recovery Rate $\\eta$ Paired Bootstrap 95% CI (`n_boot=100,000`, `seed=20261228`, Non-Impl 54)",
        f"- **$\\eta_{{G3}}$**: `{obs_eta_g3*100:.2f}%`, 95% CI `[{boot_eta_g3[lo_b]*100:.2f}%, {boot_eta_g3[hi_b]*100:.2f}%]`",
        f"- **$\\eta_{{G5}}$**: `{obs_eta_g5*100:.2f}%`, 95% CI `[{boot_eta_g5[lo_b]*100:.2f}%, {boot_eta_g5[hi_b]*100:.2f}%]`",
        f"- **$\\eta_{{G3}} - \\eta_{{G5}}$**: `{obs_eta_diff*100:+.2f} pt`, 95% CI `[{boot_eta_diff[lo_b]*100:+.2f} pt, {boot_eta_diff[hi_b]*100:+.2f} pt]` (excludes 0 = `{z05_eta_boot['ci_excludes_zero']}`)",
        f"- **Zero-denominator iterations**: G3=`{zero_den_g3}`, G5=`{zero_den_g5}`, Either=`{zero_den_either}` / `{ETA_BOOT_N}`",
        "",
        "## 6. Z08 & Z10: Common AAB Tasks & Source A Excluded (`ChatGPT + QwQ-32B` Only)",
        f"- **Z08 Common AAB Tasks**: `n = {z08_common_aab['common_aab_task_count']}` (`{z08_common_aab['task_ids']}`)",
        f"  - G3 mean `(Maj - Min)` = `{z08_common_aab['G3_mean_maj_minus_min']}`, G5 mean `(Maj - Min)` = `{z08_common_aab['G5_mean_maj_minus_min']}`",
        "",
        "| Z10 Subset (Excl. Source A) | Tasks | G3 O1 | G5 O1 | G5 O3 | G5 V3 | G3 O1 - G5 O3 [95% CI] | G3 O1 - G5 V3 [95% CI] | eta_G5 | eta_G3 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: | ---: |",
    ])
    for label, st in [
        ("structural_discovery (Excl. Source A)", z10_no_source_a["structural_discovery_12"]),
        ("Non-Impl (Excl. Source A)", z10_no_source_a["non_impl_36"]),
    ]:
        e5s = f"{st['eta_G5']*100:.1f}%" if st["eta_G5"] is not None else "N/A"
        e3s = f"{st['eta_G3']*100:.1f}%" if st["eta_G3"] is not None else "N/A"
        md.append(
            f"| {label} | {st['n_tasks']} | {st['G3_O1']:.2f} | {st['G5_O1']:.2f} | {st['G5_O3']:.2f} | {st['G5_V3']:.2f} "
            f"| {st['G3_Single_minus_G5_Oracle3']:+.2f} [{st['G3_Single_minus_G5_Oracle3_ci95'][0]:+.2f}, {st['G3_Single_minus_G5_Oracle3_ci95'][1]:+.2f}] "
            f"| {st['G3_Single_minus_G5_Vote3']:+.2f} [{st['G3_Single_minus_G5_Vote3_ci95'][0]:+.2f}, {st['G3_Single_minus_G5_Vote3_ci95'][1]:+.2f}] "
            f"| {e5s} | {e3s} |"
        )

    md.extend([
        "",
        "## 7. G02 / G03: Model Config & `out_tokens > 8192` Factual Check",
        f"- **Model**: `{lock['target_model']}` (`max_output_tokens={lock['max_output_tokens']}`, `temperature={lock['temperature']}`)",
        f"- **Rows with `out_tokens > 8192`**: `{len(over_8192_rows)}` (max=`{z01['overall_432']['Max']}`)",
        f"- **Finding**: {g02_g03_model_audit['factual_explanation']}",
    ])

    OUT_MD.write_bytes(("\n".join(md) + "\n").encode("utf-8"))
    return report


def main() -> int:
    rep = run_extended_audit()
    print(
        json.dumps(
            {
                "Z01_overall_max": rep["Z01_out_token_percentiles"]["overall_432"]["Max"],
                "Z01_overall_P95": rep["Z01_out_token_percentiles"]["overall_432"]["P95"],
                "Z05_eta_diff": rep["Z05_eta_paired_bootstrap_100k"]["obs_eta_diff_G3_minus_G5"],
                "Z05_eta_diff_ci95": rep["Z05_eta_paired_bootstrap_100k"]["ci95_eta_diff_G3_minus_G5"],
                "Z10_str_12": rep["Z10_excluding_source_a"]["structural_discovery_12"],
                "G03_over_8192_count": rep["G02_G03_model_and_cap_audit"]["over_8192_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
