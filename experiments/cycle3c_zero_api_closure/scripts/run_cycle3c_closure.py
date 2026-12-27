#!/usr/bin/env python3
"""Cycle 3C Zero-API Evidence Closure (P0-01..P0-05 + P1 + Lock Verification + Claim Freeze).

Verifies all Cycle 3B lock SHA-256 hashes, preserves confirmatory results verbatim,
and executes all 5 exploratory evidence-closure analyses on the existing 552 responses
(Cycle 2B 432 + Cycle 3B 120) with 0 additional API calls.

Scientific Guards:
- AST assert == 0
- Read-only against all Cycle 2B and Cycle 3B production artifacts
- Strict separation between confirmatory and exploratory outputs; zero post-hoc exclusions
"""

from __future__ import annotations

from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import random
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


EXP3C_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = EXP3C_ROOT.parent.parent

C2B_GEN_PATH = REPO_ROOT / "results" / "cycle2b_gemini-3_5-flash-lite" / "production" / "cycle2b_generations_432.jsonl"
C2B_SCORE_PATH = REPO_ROOT / "results" / "cycle2b_gemini-3_5-flash-lite" / "production" / "cycle2b_scores_432.jsonl"
C3A_REPORT_PATH = REPO_ROOT / "experiments" / "cycle3a_structure_vs_sampling" / "results" / "phase1_report.json"

C3B_PROD_DIR = REPO_ROOT / "experiments" / "cycle3b_budget_matched_sampling" / "results" / "production"
C3B_EXEC_LOCK_PATH = REPO_ROOT / "experiments" / "cycle3b_budget_matched_sampling" / "manifests" / "cycle3b_execution_lock.json"

OUT_DIR = EXP3C_ROOT / "results"

ARM_G3 = "G3_STRUCTURED_1"
ARM_HIGH = "COT_HIGH_CAP_1"
ARM_LOW = "COT_LOW_CAP_3"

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
BOOT_N = 100000
BOOT_SEED = 20261228


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _percentile(sorted_vals: Sequence[float], p: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        raise ValueError("Empty sequence for percentile.")
    if n == 1:
        return float(sorted_vals[0])
    pos = (p / 100.0) * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo]) * (1.0 - frac) + float(sorted_vals[hi]) * frac


def _mean_median_iqr(vals: Sequence[float]) -> Dict[str, Optional[float]]:
    if not vals:
        return {"mean": None, "median": None, "q25": None, "q75": None, "iqr": None}
    s = sorted(float(x) for x in vals)
    q25 = _percentile(s, 25.0)
    q50 = _percentile(s, 50.0)
    q75 = _percentile(s, 75.0)
    return {
        "mean": sum(s) / float(len(s)),
        "median": q50,
        "q25": q25,
        "q75": q75,
        "iqr": q75 - q25,
    }


def _paired_bootstrap_stats(
    task_ids: Sequence[str],
    diffs: Sequence[float],
    *,
    n_boot: int = BOOT_N,
    seed: int = BOOT_SEED,
) -> Dict[str, Any]:
    n = len(diffs)
    if n == 0 or len(task_ids) != n:
        raise ValueError("Non-empty equal-length task_ids and diffs required.")
    mean_d = sum(diffs) / float(n)
    rng = random.Random(seed)
    boots: List[float] = []
    for _ in range(n_boot):
        s = 0.0
        for _ in range(n):
            s += diffs[rng.randrange(n)]
        boots.append(s / float(n))
    boots.sort()
    lo = max(0, min(n_boot - 1, int(math.floor(0.025 * (n_boot - 1)))))
    hi = max(0, min(n_boot - 1, int(math.ceil(0.975 * (n_boot - 1)))))

    wins = sum(1 for d in diffs if d > 1e-12)
    losses = sum(1 for d in diffs if d < -1e-12)
    ties = n - wins - losses

    if n >= 2:
        tot = sum(diffs)
        loto = [((tot - d) / float(n - 1), tid) for tid, d in zip(task_ids, diffs)]
        l_min, l_min_id = min(loto, key=lambda x: (x[0], x[1]))
        l_max, l_max_id = max(loto, key=lambda x: (x[0], x[1]))
    else:
        l_min, l_min_id = mean_d, task_ids[0]
        l_max, l_max_id = mean_d, task_ids[0]

    return {
        "n_tasks": n,
        "mean_diff": mean_d,
        "bootstrap_95_ci": [boots[lo], boots[hi]],
        "win_loss_tie": {"wins": wins, "losses": losses, "ties": ties},
        "loto_min": l_min,
        "loto_min_excluded": l_min_id,
        "loto_max": l_max,
        "loto_max_excluded": l_max_id,
    }


def verify_cycle3b_locks() -> Dict[str, Any]:
    """Verify 100% SHA-256 integrity of Cycle 3B production locks and all 7 production files."""
    exec_lock = json.loads(C3B_EXEC_LOCK_PATH.read_text(encoding="utf-8"))
    gl_path = C3B_PROD_DIR / "cycle3b_generation_lock.json"
    sl_path = C3B_PROD_DIR / "cycle3b_scoring_lock.json"
    gen_path = C3B_PROD_DIR / "cycle3b_generations_120.jsonl"
    stage_a_path = C3B_PROD_DIR / "cycle3b_stage_a_selections.json"
    scores_path = C3B_PROD_DIR / "cycle3b_scores_120.jsonl"

    gl = json.loads(gl_path.read_text(encoding="utf-8"))
    sl = json.loads(sl_path.read_text(encoding="utf-8"))

    gl_core = {k: v for k, v in gl.items() if k != "generation_lock_sha256"}
    sl_core = {k: v for k, v in sl.items() if k != "scoring_lock_sha256"}

    checks = {
        "execution_lock_match_gl": gl["execution_lock_sha256"] == exec_lock["execution_lock_sha256"],
        "execution_lock_match_sl": sl["execution_lock_sha256"] == exec_lock["execution_lock_sha256"],
        "generation_lock_self_sha": gl["generation_lock_sha256"] == _sha256_bytes(_canonical_json_bytes(gl_core)),
        "scoring_lock_self_sha": sl["scoring_lock_sha256"] == _sha256_bytes(_canonical_json_bytes(sl_core)),
        "scoring_lock_binds_gen_lock": sl["generation_lock_sha256"] == gl["generation_lock_sha256"],
        "generations_jsonl_sha": _sha256_bytes(gen_path.read_bytes()) == gl["generations_jsonl_sha256"],
        "stage_a_json_sha": _sha256_bytes(stage_a_path.read_bytes()) == sl["stage_a_sha256"],
        "scores_jsonl_sha": _sha256_bytes(scores_path.read_bytes()) == sl["scores_jsonl_sha256"],
    }
    if not all(checks.values()):
        raise ValueError(f"CYCLE_3B_LOCK_VERIFICATION_FAILED: {checks}")
    return {
        "verified": True,
        "checks": checks,
        "execution_lock_sha256": exec_lock["execution_lock_sha256"],
        "generation_lock_sha256": gl["generation_lock_sha256"],
        "scoring_lock_sha256": sl["scoring_lock_sha256"],
    }


def _write_csv_lf(path: Path, fieldnames: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k) for k in fieldnames})


def run_closure() -> Dict[str, Any]:
    lock_check = verify_cycle3b_locks()

    c3a_report = json.loads(C3A_REPORT_PATH.read_text(encoding="utf-8"))
    c2b_by_tid = {t["task_id"]: t for t in c3a_report["per_task_records"]}

    c3b_report = json.loads((C3B_PROD_DIR / "cycle3b_analysis_report.json").read_text(encoding="utf-8"))
    c3b_stage_a = json.loads((C3B_PROD_DIR / "cycle3b_stage_a_selections.json").read_text(encoding="utf-8"))
    c3b_gens = _load_jsonl(C3B_PROD_DIR / "cycle3b_generations_120.jsonl")
    c3b_scores = _load_jsonl(C3B_PROD_DIR / "cycle3b_scores_120.jsonl")

    gen_by_key = {(r["task_id"], r["arm"], int(r["rep_id"])): r for r in c3b_gens}
    score_by_key = {(r["task_id"], r["arm"], int(r["rep_id"])): r for r in c3b_scores}
    sel_by_tid = {s["task_id"]: s for s in c3b_stage_a["selections"]}
    c3b_by_tid = {t["task_id"]: t for t in c3b_report["per_task"]}
    tids_24 = sorted(c3b_by_tid.keys())
    non_impl_tids_18 = [tid for tid in tids_24 if c3b_by_tid[tid]["vote_eligible"]]

    # =========================================================================
    # P0-01: Matched 24-task Cycle 2B vs Cycle 3B comparison & (B-A) + (C-B)
    # =========================================================================
    matched_csv_rows: List[Dict[str, Any]] = []
    for tid in tids_24:
        c2 = c2b_by_tid[tid]
        c3 = c3b_by_tid[tid]
        matched_csv_rows.append(
            {
                "task_id": tid,
                "category": c3["category"],
                "is_clean_control": c3["is_clean_control"],
                "author_source": c3["author_source"],
                "vote_eligible": c3["vote_eligible"],
                "c2b_G3_Single": round(float(c2["G3_six_role_tot"]["O1"]), 4),
                "c2b_G5_Single": round(float(c2["G5_role_free_tot"]["O1"]), 4),
                "c2b_G5_Oracle3": round(float(c2["G5_role_free_tot"]["O3"]), 4),
                "c3b_G3_1": float(c3["G3_score"]),
                "c3b_COT_HIGH_1": float(c3["COT_HIGH_score"]),
                "c3b_COT_LOW_Mean": round(float(c3["COT_LOW_O1"]), 4),
                "c3b_COT_LOW_Vote3": round(float(c3["COT_LOW_V3"]), 4) if c3["COT_LOW_V3"] is not None else "",
                "c3b_COT_LOW_Oracle3": float(c3["COT_LOW_O3"]),
                "delta_G3_c3b_minus_c2b": round(float(c3["G3_score"]) - float(c2["G3_six_role_tot"]["O1"]), 4),
            }
        )
    _write_csv_lf(
        OUT_DIR / "cycle3c_matched_task_table.csv",
        list(matched_csv_rows[0].keys()),
        matched_csv_rows,
    )

    def _agg_matched(tids_sub: Sequence[str], c2b_all_sub: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        n_all = float(len(c2b_all_sub))
        n_sub = float(len(tids_sub))
        a_g3 = sum(float(t["G3_six_role_tot"]["O1"]) for t in c2b_all_sub) / n_all
        a_g5 = sum(float(t["G5_role_free_tot"]["O1"]) for t in c2b_all_sub) / n_all
        a_g5_o3 = sum(float(t["G5_role_free_tot"]["O3"]) for t in c2b_all_sub) / n_all

        b_g3 = sum(float(c2b_by_tid[tid]["G3_six_role_tot"]["O1"]) for tid in tids_sub) / n_sub
        b_g5 = sum(float(c2b_by_tid[tid]["G5_role_free_tot"]["O1"]) for tid in tids_sub) / n_sub
        b_g5_o3 = sum(float(c2b_by_tid[tid]["G5_role_free_tot"]["O3"]) for tid in tids_sub) / n_sub

        c_g3 = sum(float(c3b_by_tid[tid]["G3_score"]) for tid in tids_sub) / n_sub
        c_high = sum(float(c3b_by_tid[tid]["COT_HIGH_score"]) for tid in tids_sub) / n_sub
        c_low_m = sum(float(c3b_by_tid[tid]["COT_LOW_O1"]) for tid in tids_sub) / n_sub
        c_low_o3 = sum(float(c3b_by_tid[tid]["COT_LOW_O3"]) for tid in tids_sub) / n_sub
        v3_vals = [float(c3b_by_tid[tid]["COT_LOW_V3"]) for tid in tids_sub if c3b_by_tid[tid]["COT_LOW_V3"] is not None]
        c_low_v3 = (sum(v3_vals) / float(len(v3_vals))) if len(v3_vals) == len(tids_sub) else None

        total_diff = c_g3 - a_g3
        selection_diff = b_g3 - a_g3
        run_diff = c_g3 - b_g3
        if abs(total_diff - (selection_diff + run_diff)) > 1e-9:
            raise ValueError("P0-01 decomposition identity violated.")

        return {
            "n_c2b_all": len(c2b_all_sub),
            "n_matched": len(tids_sub),
            "A_c2b_all_G3_Single": a_g3,
            "A_c2b_all_G5_Single": a_g5,
            "A_c2b_all_G5_Oracle3": a_g5_o3,
            "B_c2b_matched_G3_Single": b_g3,
            "B_c2b_matched_G5_Single": b_g5,
            "B_c2b_matched_G5_Oracle3": b_g5_o3,
            "C_c3b_matched_G3_1": c_g3,
            "C_c3b_matched_COT_HIGH_1": c_high,
            "C_c3b_matched_COT_LOW_Mean": c_low_m,
            "C_c3b_matched_COT_LOW_Vote3": c_low_v3,
            "C_c3b_matched_COT_LOW_Oracle3": c_low_o3,
            "decomp_C_minus_A": total_diff,
            "decomp_B_minus_A_selection_effect": selection_diff,
            "decomp_C_minus_B_run_to_run_effect": run_diff,
        }

    p0_01 = {
        "overall_24_vs_72": _agg_matched(tids_24, c3a_report["per_task_records"]),
        "non_impl_18_vs_54": _agg_matched(non_impl_tids_18, [t for t in c3a_report["per_task_records"] if t["vote_eligible"]]),
        "by_category": {
            cat: _agg_matched(
                [tid for tid in tids_24 if c3b_by_tid[tid]["category"] == cat],
                [t for t in c3a_report["per_task_records"] if t["category"] == cat],
            )
            for cat in CATEGORIES
        },
    }

    # =========================================================================
    # P0-02: MAX_TOKENS (15/72) & TagOK Truncation Decomposition
    # =========================================================================
    trunc_per_task_rows: List[Dict[str, Any]] = []
    low_trunc_count_by_tid: Dict[str, int] = {}
    for tid in tids_24:
        t_cnt = sum(
            1 for rep in (1, 2, 3)
            if "MAX_TOKENS" in str(gen_by_key[(tid, ARM_LOW, rep)].get("finish_reason", ""))
        )
        low_trunc_count_by_tid[tid] = t_cnt
        c3 = c3b_by_tid[tid]
        trunc_per_task_rows.append(
            {
                "task_id": tid,
                "category": c3["category"],
                "vote_eligible": c3["vote_eligible"],
                "low_max_tokens_count": t_cnt,
                "G3_score": c3["G3_score"],
                "COT_HIGH_score": c3["COT_HIGH_score"],
                "COT_LOW_Mean": round(float(c3["COT_LOW_O1"]), 4),
                "COT_LOW_Vote3": round(float(c3["COT_LOW_V3"]), 4) if c3["COT_LOW_V3"] is not None else "",
                "COT_LOW_Oracle3": c3["COT_LOW_O3"],
            }
        )
    _write_csv_lf(
        OUT_DIR / "cycle3c_truncation_analysis.csv",
        list(trunc_per_task_rows[0].keys()),
        trunc_per_task_rows,
    )

    def _summarize_trunc_bucket(tids_pool: Sequence[str]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for k in (0, 1, 2, 3):
            sub = [tid for tid in tids_pool if low_trunc_count_by_tid[tid] == k]
            if not sub:
                out[f"{k}_of_3"] = {"n_tasks": 0}
                continue
            n = float(len(sub))
            v3_vals = [float(c3b_by_tid[tid]["COT_LOW_V3"]) for tid in sub if c3b_by_tid[tid]["COT_LOW_V3"] is not None]
            out[f"{k}_of_3"] = {
                "n_tasks": len(sub),
                "task_ids": sub,
                "mean_G3": sum(float(c3b_by_tid[tid]["G3_score"]) for tid in sub) / n,
                "mean_COT_HIGH": sum(float(c3b_by_tid[tid]["COT_HIGH_score"]) for tid in sub) / n,
                "mean_COT_LOW_Mean": sum(float(c3b_by_tid[tid]["COT_LOW_O1"]) for tid in sub) / n,
                "mean_COT_LOW_Vote3": (sum(v3_vals) / float(len(v3_vals))) if v3_vals else None,
                "mean_COT_LOW_Oracle3": sum(float(c3b_by_tid[tid]["COT_LOW_O3"]) for tid in sub) / n,
            }
        return out

    # Category-level truncation & MAX_TOKENS x TagOK cross-tab
    trunc_by_cat: Dict[str, Any] = {}
    for cat in CATEGORIES:
        trunc_by_cat[cat] = {}
        for arm in (ARM_G3, ARM_HIGH, ARM_LOW):
            rows_ca = [g for g in c3b_gens if g["category"] == cat and g["arm"] == arm]
            mt = sum(1 for g in rows_ca if "MAX_TOKENS" in str(g.get("finish_reason", "")))
            tf = sum(1 for g in rows_ca if not bool(g.get("tag_ok")))
            trunc_by_cat[cat][arm] = {
                "n_calls": len(rows_ca),
                "max_tokens_count": mt,
                "max_tokens_rate": mt / float(len(rows_ca)),
                "tag_fail_count": tf,
                "tag_fail_rate": tf / float(len(rows_ca)),
            }

    cross_tab: Dict[str, Dict[str, int]] = {}
    trunc_vs_nontrunc_scores: Dict[str, Any] = {}
    for arm in (ARM_G3, ARM_HIGH, ARM_LOW):
        rows_a = [g for g in c3b_gens if g["arm"] == arm]
        mt_tok_ok = mt_tok_fail = st_tok_ok = st_tok_fail = 0
        mt_scores: List[float] = []
        nt_scores: List[float] = []
        for g in rows_a:
            is_mt = "MAX_TOKENS" in str(g.get("finish_reason", ""))
            tok_ok = bool(g.get("tag_ok"))
            sc = float(score_by_key[(g["task_id"], arm, int(g["rep_id"]))]["score_int"])
            if is_mt:
                mt_scores.append(sc)
                if tok_ok:
                    mt_tok_ok += 1
                else:
                    mt_tok_fail += 1
            else:
                nt_scores.append(sc)
                if tok_ok:
                    st_tok_ok += 1
                else:
                    st_tok_fail += 1
        cross_tab[arm] = {
            "MAX_TOKENS_and_TagOK": mt_tok_ok,
            "MAX_TOKENS_and_TagFail": mt_tok_fail,
            "STOP_and_TagOK": st_tok_ok,
            "STOP_and_TagFail": st_tok_fail,
        }
        trunc_vs_nontrunc_scores[arm] = {
            "truncated_count": len(mt_scores),
            "truncated_mean_score": (sum(mt_scores) / float(len(mt_scores))) if mt_scores else None,
            "non_truncated_count": len(nt_scores),
            "non_truncated_mean_score": (sum(nt_scores) / float(len(nt_scores))) if nt_scores else None,
        }

    # Sensitivity on non-impl 18: 0-trunc tasks vs >=1-trunc tasks (exploratory, non-causal)
    non_impl_0_trunc = [tid for tid in non_impl_tids_18 if low_trunc_count_by_tid[tid] == 0]
    non_impl_ge1_trunc = [tid for tid in non_impl_tids_18 if low_trunc_count_by_tid[tid] >= 1]
    p0_02 = {
        "buckets_all_24": _summarize_trunc_bucket(tids_24),
        "buckets_non_impl_18": _summarize_trunc_bucket(non_impl_tids_18),
        "by_category_arm": trunc_by_cat,
        "max_tokens_x_tag_ok": cross_tab,
        "truncated_vs_non_truncated_scores": trunc_vs_nontrunc_scores,
        "exploratory_primary_sensitivity_non_impl_18": {
            "zero_truncation_tasks": {
                "n_tasks": len(non_impl_0_trunc),
                "mean_G3": sum(float(c3b_by_tid[t]["G3_score"]) for t in non_impl_0_trunc) / float(len(non_impl_0_trunc)),
                "mean_COT_LOW_Vote3": sum(float(c3b_by_tid[t]["COT_LOW_V3"]) for t in non_impl_0_trunc) / float(len(non_impl_0_trunc)),
                "mean_diff_G3_minus_LOW_V3": sum(float(c3b_by_tid[t]["G3_score"]) - float(c3b_by_tid[t]["COT_LOW_V3"]) for t in non_impl_0_trunc) / float(len(non_impl_0_trunc)),
            },
            "ge1_truncation_tasks": {
                "n_tasks": len(non_impl_ge1_trunc),
                "mean_G3": sum(float(c3b_by_tid[t]["G3_score"]) for t in non_impl_ge1_trunc) / float(len(non_impl_ge1_trunc)),
                "mean_COT_LOW_Vote3": sum(float(c3b_by_tid[t]["COT_LOW_V3"]) for t in non_impl_ge1_trunc) / float(len(non_impl_ge1_trunc)),
                "mean_diff_G3_minus_LOW_V3": sum(float(c3b_by_tid[t]["G3_score"]) - float(c3b_by_tid[t]["COT_LOW_V3"]) for t in non_impl_ge1_trunc) / float(len(non_impl_ge1_trunc)),
            },
        },
    }

    # =========================================================================
    # P0-03: Paired HIGH vs LOW Comparisons & Required Recovery Rate
    # =========================================================================
    paired_comparisons = {
        "HIGH_minus_LOW_Vote3_non_impl_18": _paired_bootstrap_stats(
            non_impl_tids_18,
            [float(c3b_by_tid[t]["COT_HIGH_score"]) - float(c3b_by_tid[t]["COT_LOW_V3"]) for t in non_impl_tids_18],
        ),
        "HIGH_minus_LOW_Mean_non_impl_18": _paired_bootstrap_stats(
            non_impl_tids_18,
            [float(c3b_by_tid[t]["COT_HIGH_score"]) - float(c3b_by_tid[t]["COT_LOW_O1"]) for t in non_impl_tids_18],
        ),
        "HIGH_minus_LOW_Oracle3_non_impl_18": _paired_bootstrap_stats(
            non_impl_tids_18,
            [float(c3b_by_tid[t]["COT_HIGH_score"]) - float(c3b_by_tid[t]["COT_LOW_O3"]) for t in non_impl_tids_18],
        ),
        "G3_minus_HIGH_non_impl_18": _paired_bootstrap_stats(
            non_impl_tids_18,
            [float(c3b_by_tid[t]["G3_score"]) - float(c3b_by_tid[t]["COT_HIGH_score"]) for t in non_impl_tids_18],
        ),
        "G3_minus_LOW_Oracle3_non_impl_18": _paired_bootstrap_stats(
            non_impl_tids_18,
            [float(c3b_by_tid[t]["G3_score"]) - float(c3b_by_tid[t]["COT_LOW_O3"]) for t in non_impl_tids_18],
        ),
        "HIGH_minus_LOW_Mean_all_24": _paired_bootstrap_stats(
            tids_24,
            [float(c3b_by_tid[t]["COT_HIGH_score"]) - float(c3b_by_tid[t]["COT_LOW_O1"]) for t in tids_24],
        ),
        "HIGH_minus_LOW_Oracle3_all_24": _paired_bootstrap_stats(
            tids_24,
            [float(c3b_by_tid[t]["COT_HIGH_score"]) - float(c3b_by_tid[t]["COT_LOW_O3"]) for t in tids_24],
        ),
    }

    # Bootstrap 95% CI for recovery rate eta on non-impl 18
    num_i = [float(c3b_by_tid[t]["COT_LOW_V3"]) - float(c3b_by_tid[t]["COT_LOW_O1"]) for t in non_impl_tids_18]
    den_i = [float(c3b_by_tid[t]["COT_LOW_O3"]) - float(c3b_by_tid[t]["COT_LOW_O1"]) for t in non_impl_tids_18]
    obs_eta = sum(num_i) / sum(den_i)
    rng_eta = random.Random(BOOT_SEED)
    eta_boots: List[float] = []
    zero_den_cnt = 0
    n18 = len(non_impl_tids_18)
    for _ in range(BOOT_N):
        sn = 0.0
        sd = 0.0
        for _ in range(n18):
            idx = rng_eta.randrange(n18)
            sn += num_i[idx]
            sd += den_i[idx]
        if abs(sd) <= 1e-12:
            zero_den_cnt += 1
            continue
        eta_boots.append(sn / sd)
    eta_boots.sort()
    vb = len(eta_boots)
    lo_e = max(0, min(vb - 1, int(math.floor(0.025 * (vb - 1)))))
    hi_e = max(0, min(vb - 1, int(math.ceil(0.975 * (vb - 1)))))

    def _req_eta_row(sub_tids: Sequence[str]) -> Dict[str, Any]:
        n = float(len(sub_tids))
        m_low = sum(float(c3b_by_tid[t]["COT_LOW_O1"]) for t in sub_tids) / n
        o3_low = sum(float(c3b_by_tid[t]["COT_LOW_O3"]) for t in sub_tids) / n
        v3_low = sum(float(c3b_by_tid[t]["COT_LOW_V3"]) for t in sub_tids) / n
        t_g3 = sum(float(c3b_by_tid[t]["G3_score"]) for t in sub_tids) / n
        t_high = sum(float(c3b_by_tid[t]["COT_HIGH_score"]) for t in sub_tids) / n
        denom = o3_low - m_low
        return {
            "n_tasks": len(sub_tids),
            "M_low": m_low,
            "O3_low": o3_low,
            "V3_low": v3_low,
            "search_gain_G": denom,
            "recovered_R": v3_low - m_low,
            "selection_loss_L": o3_low - v3_low,
            "observed_eta": ((v3_low - m_low) / denom) if abs(denom) > 1e-12 else None,
            "target_G3": t_g3,
            "eta_required_to_match_G3": ((t_g3 - m_low) / denom) if abs(denom) > 1e-12 else None,
            "target_COT_HIGH": t_high,
            "eta_required_to_match_COT_HIGH": ((t_high - m_low) / denom) if abs(denom) > 1e-12 else None,
        }

    p0_03 = {
        "paired_comparisons": paired_comparisons,
        "eta_bootstrap_100k_non_impl_18": {
            "n_boot": BOOT_N,
            "seed": BOOT_SEED,
            "valid_iterations": vb,
            "zero_denom_count": zero_den_cnt,
            "observed_eta": obs_eta,
            "ci95": [eta_boots[lo_e], eta_boots[hi_e]],
        },
        "required_recovery_rate": {
            "non_impl_18": _req_eta_row(non_impl_tids_18),
            "by_category": {
                cat: _req_eta_row([t for t in non_impl_tids_18 if c3b_by_tid[t]["category"] == cat])
                for cat in NON_IMPL_CATEGORIES
            },
        },
    }

    # =========================================================================
    # P0-04: Vote Failure Decomposition (AAA / AAB / ABC, invalid/MAX_TOKENS)
    # =========================================================================
    vote_csv_rows: List[Dict[str, Any]] = []
    for tid in non_impl_tids_18:
        sel = sel_by_tid[tid]
        vinfo = sel["vote_distinct_invalid"]
        pat = vinfo["pattern"]
        reps_s = {r: float(score_by_key[(tid, ARM_LOW, r)]["score_int"]) for r in (1, 2, 3)}
        m_val = sum(reps_s.values()) / 3.0
        v3_val = float(c3b_by_tid[tid]["COT_LOW_V3"])
        n_tag_fail = sum(1 for r in (1, 2, 3) if not bool(gen_by_key[(tid, ARM_LOW, r)]["tag_ok"]))
        n_max_tok = low_trunc_count_by_tid[tid]
        maj_reps = vinfo["majority_reps"]
        min_reps = vinfo["minority_reps"]
        maj_sc = (sum(reps_s[r] for r in maj_reps) / float(len(maj_reps))) if maj_reps else None
        min_sc = (sum(reps_s[r] for r in min_reps) / float(len(min_reps))) if min_reps else None
        cmp_label = "VOTE_GT_MEAN" if v3_val > m_val + 1e-9 else ("VOTE_LT_MEAN" if v3_val < m_val - 1e-9 else "VOTE_EQ_MEAN")
        vote_csv_rows.append(
            {
                "task_id": tid,
                "category": c3b_by_tid[tid]["category"],
                "pattern": pat,
                "rep1_score": reps_s[1],
                "rep2_score": reps_s[2],
                "rep3_score": reps_s[3],
                "COT_LOW_Mean": round(m_val, 4),
                "COT_LOW_Vote3": round(v3_val, 4),
                "COT_LOW_Oracle3": c3b_by_tid[tid]["COT_LOW_O3"],
                "vote_vs_mean": cmp_label,
                "aab_maj_score": maj_sc if maj_sc is not None else "",
                "aab_min_score": min_sc if min_sc is not None else "",
                "aab_maj_minus_min": (maj_sc - min_sc) if (maj_sc is not None and min_sc is not None) else "",
                "n_tag_fail_of_3": n_tag_fail,
                "n_max_tokens_of_3": n_max_tok,
            }
        )
    _write_csv_lf(
        OUT_DIR / "cycle3c_vote_failure_analysis.csv",
        list(vote_csv_rows[0].keys()),
        vote_csv_rows,
    )

    def _agg_vote_failure(rows_sub: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        n = len(rows_sub)
        pats = Counter(r["pattern"] for r in rows_sub)
        cmps = Counter(r["vote_vs_mean"] for r in rows_sub)
        aab = [r for r in rows_sub if r["pattern"] == "AAB"]
        abc = [r for r in rows_sub if r["pattern"] == "ABC"]
        abc_with_invalid = sum(1 for r in abc if int(r["n_tag_fail_of_3"]) >= 1)
        abc_with_maxtok = sum(1 for r in abc if int(r["n_max_tokens_of_3"]) >= 1)
        return {
            "n_tasks": n,
            "AAA": pats.get("AAA", 0),
            "AAB": pats.get("AAB", 0),
            "ABC": pats.get("ABC", 0),
            "vote_gt_mean": cmps.get("VOTE_GT_MEAN", 0),
            "vote_lt_mean": cmps.get("VOTE_LT_MEAN", 0),
            "vote_eq_mean": cmps.get("VOTE_EQ_MEAN", 0),
            "aab_count": len(aab),
            "aab_mean_maj_score": (sum(float(r["aab_maj_score"]) for r in aab) / float(len(aab))) if aab else None,
            "aab_mean_min_score": (sum(float(r["aab_min_score"]) for r in aab) / float(len(aab))) if aab else None,
            "aab_mean_maj_minus_min": (sum(float(r["aab_maj_minus_min"]) for r in aab) / float(len(aab))) if aab else None,
            "abc_count": len(abc),
            "abc_with_ge1_tag_fail": abc_with_invalid,
            "abc_with_ge1_max_tokens": abc_with_maxtok,
            "total_tag_fails_in_subset": sum(int(r["n_tag_fail_of_3"]) for r in rows_sub),
            "total_max_tokens_in_subset": sum(int(r["n_max_tokens_of_3"]) for r in rows_sub),
        }

    p0_04 = {
        "non_impl_18": _agg_vote_failure(vote_csv_rows),
        "by_category": {
            cat: _agg_vote_failure([r for r in vote_csv_rows if r["category"] == cat])
            for cat in NON_IMPL_CATEGORIES
        },
        "per_task": vote_csv_rows,
    }

    # =========================================================================
    # P0-05: Realized Resource Accounting (All 24 vs Non-Impl 18 separated)
    # =========================================================================
    resource_csv_rows: List[Dict[str, Any]] = []
    p0_05: Dict[str, Any] = {}
    for scope_name, tids_scope in (("all_24", tids_24), ("non_impl_18", non_impl_tids_18)):
        p0_05[scope_name] = {}
        for arm in (ARM_G3, ARM_HIGH, ARM_LOW):
            reps_list = [1] if arm != ARM_LOW else [1, 2, 3]
            per_task_in: List[float] = []
            per_task_out: List[float] = []
            per_task_tot: List[float] = []
            per_task_lat: List[float] = []
            cap_util: List[float] = []
            mt_cnt = 0
            tok_ok_cnt = 0
            n_calls = 0

            for tid in tids_scope:
                t_in = 0.0
                t_out = 0.0
                t_lat = 0.0
                for r in reps_list:
                    g = gen_by_key[(tid, arm, r)]
                    n_calls += 1
                    in_t = float(g["in_tokens"])
                    out_t = float(g["out_tokens"])
                    lat_s = float(g["latency_s"])
                    cap_val = float(g["max_output_tokens"])
                    t_in += in_t
                    t_out += out_t
                    t_lat += lat_s
                    cap_util.append(out_t / cap_val)
                    if "MAX_TOKENS" in str(g.get("finish_reason", "")):
                        mt_cnt += 1
                    if bool(g.get("tag_ok")):
                        tok_ok_cnt += 1
                per_task_in.append(t_in)
                per_task_out.append(t_out)
                per_task_tot.append(t_in + t_out)
                per_task_lat.append(t_lat)

            in_st = _mean_median_iqr(per_task_in)
            out_st = _mean_median_iqr(per_task_out)
            tot_st = _mean_median_iqr(per_task_tot)
            lat_st = _mean_median_iqr(per_task_lat)
            util_st = _mean_median_iqr(cap_util)

            entry = {
                "scope": scope_name,
                "arm": arm,
                "n_tasks": len(tids_scope),
                "n_calls": n_calls,
                "in_tokens_per_task": in_st,
                "out_tokens_per_task": out_st,
                "total_tokens_per_task": tot_st,
                "latency_s_per_task": lat_st,
                "cap_utilization_per_call": util_st,
                "max_tokens_count": mt_cnt,
                "max_tokens_rate": mt_cnt / float(n_calls),
                "tag_ok_count": tok_ok_cnt,
                "tag_ok_rate": tok_ok_cnt / float(n_calls),
            }
            p0_05[scope_name][arm] = entry
            resource_csv_rows.append(
                {
                    "scope": scope_name,
                    "arm": arm,
                    "n_tasks": len(tids_scope),
                    "n_calls": n_calls,
                    "in_tok_mean": round(in_st["mean"], 1),
                    "in_tok_median": round(in_st["median"], 1),
                    "in_tok_iqr": round(in_st["iqr"], 1),
                    "out_tok_mean": round(out_st["mean"], 1),
                    "out_tok_median": round(out_st["median"], 1),
                    "out_tok_iqr": round(out_st["iqr"], 1),
                    "tot_tok_mean": round(tot_st["mean"], 1),
                    "tot_tok_median": round(tot_st["median"], 1),
                    "tot_tok_iqr": round(tot_st["iqr"], 1),
                    "cap_util_mean": round(util_st["mean"], 4),
                    "latency_s_mean": round(lat_st["mean"], 2),
                    "latency_s_median": round(lat_st["median"], 2),
                    "latency_s_iqr": round(lat_st["iqr"], 2),
                    "max_tokens_count": mt_cnt,
                    "max_tokens_rate": round(mt_cnt / float(n_calls), 4),
                    "tag_ok_rate": round(tok_ok_cnt / float(n_calls), 4),
                }
            )
    _write_csv_lf(
        OUT_DIR / "cycle3c_resource_accounting.csv",
        list(resource_csv_rows[0].keys()),
        resource_csv_rows,
    )

    # P1 auxiliary: Trap/Clean & Source A/B/C summaries
    def _p1_slice(sub_tids: Sequence[str]) -> Dict[str, Any]:
        n = float(len(sub_tids))
        v3_sub = [t for t in sub_tids if c3b_by_tid[t]["COT_LOW_V3"] is not None]
        return {
            "n_tasks": len(sub_tids),
            "mean_G3": sum(float(c3b_by_tid[t]["G3_score"]) for t in sub_tids) / n,
            "mean_COT_HIGH": sum(float(c3b_by_tid[t]["COT_HIGH_score"]) for t in sub_tids) / n,
            "mean_COT_LOW_Mean": sum(float(c3b_by_tid[t]["COT_LOW_O1"]) for t in sub_tids) / n,
            "mean_COT_LOW_Oracle3": sum(float(c3b_by_tid[t]["COT_LOW_O3"]) for t in sub_tids) / n,
            "mean_COT_LOW_Vote3_non_impl": (
                sum(float(c3b_by_tid[t]["COT_LOW_V3"]) for t in v3_sub) / float(len(v3_sub)) if v3_sub else None
            ),
            "G3_minus_HIGH": sum(float(c3b_by_tid[t]["G3_score"]) - float(c3b_by_tid[t]["COT_HIGH_score"]) for t in sub_tids) / n,
        }

    p1_aux = {
        "by_attribute_all_24": {
            "Trap": _p1_slice([t for t in tids_24 if not c3b_by_tid[t]["is_clean_control"]]),
            "Clean": _p1_slice([t for t in tids_24 if c3b_by_tid[t]["is_clean_control"]]),
        },
        "by_author_source_all_24": {
            src: _p1_slice([t for t in tids_24 if c3b_by_tid[t]["author_source"] == src])
            for src in ("source_a", "source_b", "source_c")
        },
    }

    report = {
        "schema_version": "1.0.0",
        "experiment_phase": "CYCLE_3C_ZERO_API_EVIDENCE_CLOSURE",
        "lock_verification": lock_check,
        "confirmatory_cycle3b_verbatim": {
            "primary_G3_minus_COT_LOW_Vote3_non_impl_18": c3b_report["primary_G3_minus_COT_LOW_Vote3_non_impl_18"],
            "key_secondary_G3_minus_COT_HIGH_all_24": c3b_report["key_secondary_G3_minus_COT_HIGH_all_24"],
        },
        "exploratory_P0_01_matched_24_vs_c2b": p0_01,
        "exploratory_P0_02_truncation_decomposition": p0_02,
        "exploratory_P0_03_paired_high_vs_low_and_eta": p0_03,
        "exploratory_P0_04_vote_failure_decomposition": p0_04,
        "exploratory_P0_05_resource_accounting": p0_05,
        "exploratory_P1_attribute_and_source": p1_aux,
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "cycle3c_analysis_report.json").write_bytes(
        (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    )

    # Task 2a: Machine-readable Claim Freeze Manifest
    claim_freeze = {
        "schema_version": "1.0.0",
        "experiment_phase": "CYCLE_3C_ZERO_API_EVIDENCE_CLOSURE",
        "GREEN_allowed_claims": [
            "In Phase 1 (Cycle 2B replay, 432 responses across 72 tasks), G3_six_role_tot Single (56.62) outperformed G5_role_free_tot Vote@3 (32.45 on 54 non-impl tasks; diff +17.91, 95% CI [+7.64, +28.33]) and outperformed G5 Oracle@3 on structural_discovery (+16.96, 95% CI [+2.50, +33.15]).",
            "Across both Phase 1 (G5 eta = 14.5%, 95% CI [-0.64%, 33.54%]) and Phase 2 (COT_LOW_CAP_3 eta = 10.1%, 95% CI [-7.8%, +34.4%]), label-free 3-sample majority voting recovered only a small fraction of Oracle@3 search gain on open-ended non-implementation tasks.",
            "In Phase 2 (Cycle 3B preregistered 120-API budget-matched experiment), confirmatory Primary (G3 - COT_LOW_CAP_3 Vote@3 on 18 non-impl tasks: +7.48 pts, 95% CI [-12.26, +27.93]) and Key Secondary (G3 - COT_HIGH_CAP_1 on 24 tasks: -4.71 pts, 95% CI [-25.25, +15.83]) were statistically inconclusive (both 95% CIs span zero).",
            "In Phase 2 exploratory analysis, COT_HIGH_CAP_1 (1x12,288 cap) outperformed COT_LOW_CAP_3 Vote@3 (3x4,096 cap) on the 18 non-implementation tasks while using substantially fewer realized total tokens and incurring lower MAX_TOKENS truncation.",
            "On lightweight_implementation (both Phase 1 and Phase 2), multi-sample Oracle@3 reached near-ceiling (94.4%-100.0%), demonstrating high sampling leverage when an external deterministic verifier is available.",
        ],
        "YELLOW_exploratory_hypotheses_only": [
            "Tighter per-call output ceilings (4,096 tokens) increase MAX_TOKENS truncation on logic/discovery tasks, which may degrade COT_LOW_CAP_3 consensus formation.",
            "On structural_discovery 6 tasks in Cycle 3B, the drop in G3 score relative to Cycle 2B reflects both task-subset sampling variation (B-A) and single-replication run-to-run variance (C-B).",
            "High-cap single-call CoT may dominate low-cap 3-sample majority voting when per-call reasoning depth is constrained and no external verifier exists.",
        ],
        "RED_forbidden_claims": [
            "Claiming that G3_STRUCTURED_1 significantly beat COT_LOW_CAP_3 Vote@3 or COT_HIGH_CAP_1 in Phase 2 (confirmatory 95% CIs include 0).",
            "Claiming that COT_HIGH_CAP_1 significantly beat G3_STRUCTURED_1 (Key Secondary CI [-25.25, +15.83] includes 0).",
            "Claiming causal proof that MAX_TOKENS truncation alone caused COT_LOW_CAP_3 underperformance (post-treatment stratification is non-causal).",
            "Claiming generalization beyond gemini-3.5-flash-lite without cross-vendor replication.",
            "Overwriting confirmatory Cycle 3B metrics or excluding truncated/hard tasks post-hoc.",
        ],
    }
    (OUT_DIR / "claim_freeze_manifest.json").write_bytes(
        (json.dumps(claim_freeze, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    )
    return report


def main() -> int:
    rep = run_closure()
    print(
        json.dumps(
            {
                "lock_verified": rep["lock_verification"]["verified"],
                "P0_01_str_6": rep["exploratory_P0_01_matched_24_vs_c2b"]["by_category"]["structural_discovery"],
                "P0_03_eta_boot": rep["exploratory_P0_03_paired_high_vs_low_and_eta"]["eta_bootstrap_100k_non_impl_18"],
                "P0_03_HIGH_minus_LOW_V3": rep["exploratory_P0_03_paired_high_vs_low_and_eta"]["paired_comparisons"]["HIGH_minus_LOW_Vote3_non_impl_18"],
                "P0_04_non_impl_18": rep["exploratory_P0_04_vote_failure_decomposition"]["non_impl_18"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

