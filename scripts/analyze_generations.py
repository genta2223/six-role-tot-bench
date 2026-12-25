#!/usr/bin/env python3
"""Multi-generation & G6 benchmark JSONL analyzer for six-role-tot-bench (P0/P1 Statistical Upgrade).

Reads one or more JSONL result files (e.g., results_420_gemini-3_1-flash-lite_max4096.jsonl,
results_420_gemini-3_5-flash-lite_max4096.jsonl, and optional results_60_g6_*.jsonl) and
outputs a publication-grade Markdown report containing:
  1. API reliability, format compliance (TagOK | API OK), and missingness sensitivity bounds
     (All-Rows err=0, Valid-Only API OK, Manski [0, 1] Lower/Upper bounds, AvgTok).
  2. Per-task (12 x G) replication-mean table per model (All / Trap / Clean task-equal means).
  3. Primary Task-Level Analysis:
     - Exact two-sided sign-flip permutation test (ALL: 2^12=4096, Trap: 2^8=256, Clean: 2^4=16;
       notes theoretical min p=0.125 for Clean n=4)
     - Holm-Bonferroni adjusted p-values within each contrast family
     - Task-cluster bootstrap 95% CI
     - Pairwise-difference Intraclass Correlation Coefficient (ICC(1))
     - Leave-One-Task-Out (LOTO) min/max mean diff and maximum-contributing task
  4. Trap x Clean Interaction Analysis (Delta_Trap - Delta_Clean) with stratified task-cluster
     bootstrap 95% CI, exact task-label permutation p-value (C(12,4)=495), and Holm-Bonferroni p.
  5. Auxiliary Analysis (Fixed 12 Tasks, Unit-Level ~60-pair bootstrap & sign-flip test) clearly
     separated from the primary task-level inference.
  6. Trap-proportion sensitivity analysis S_g(q) = q*S_Trap + (1-q)*S_Clean for
     q in {0%, 25%, 50%, 66.7% (2/3), 75%, 100%}.
  7. Per-task (T01..T12) G3 vs G5 difference table visualizing generation-scaling recovery.

Scientific Guards:
- AST assert == 0
- No silent missing-value imputation (explicitly separates valid-only vs Manski [0,1] bounds)
- Pure Python stdlib (runs in both local environments and Google Colab)
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import random
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


GROUP_DISPLAY_ORDER: Tuple[str, ...] = (
    "G0_direct",
    "G0_cot",
    "G1",
    "G2",
    "G3",
    "G4",
    "G5",
    "G6",
)

DEFAULT_WITHIN_MODEL_PAIRS: Tuple[Tuple[str, str, str], ...] = (
    ("G3", "G2", "Primary (G3 - G2)"),
    ("G3", "G5", "Mechanism (G3 - G5)"),
    ("G3", "G4", "Ablation (G3 - G4)"),
    ("G3", "G0_direct", "ROI (G3 - G0_direct)"),
    ("G3", "G1", "Baseline (G3 - G1)"),
    ("G5", "G2", "Checklist (G5 - G2)"),
    ("G3", "G6", "G3 vs G6"),
    ("G6", "G5", "G6 vs G5"),
    ("G6", "G2", "G6 vs G2"),
)

TRAP_SENSITIVITY_GRID: Tuple[Tuple[str, float], ...] = (
    ("0%", 0.0),
    ("25%", 0.25),
    ("50%", 0.50),
    ("66.7%", 2.0 / 3.0),
    ("75%", 0.75),
    ("100%", 1.0),
)


def _infer_model_from_filename(path: Path) -> str:
    stem = path.stem
    stem = re.sub(r"^results_(?:420|60)(?:_g[0-9a-z_]+)?_", "", stem, flags=re.IGNORECASE)
    return stem or path.stem


def _parse_optional_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "1", "yes", "clean"):
            return True
        if low in ("false", "0", "no", "trap"):
            return False
    return None


def _parse_optional_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


def _parse_optional_int(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _extract_record(
    raw: Mapping[str, Any],
    default_model: str,
    suite_clean_map: Mapping[str, bool],
) -> Dict[str, Any]:
    model = str(
        raw.get("model")
        or raw.get("model_id")
        or raw.get("model_name")
        or default_model
    ).strip()
    group = str(raw.get("group") or raw.get("group_id") or "").strip()
    task_id = str(raw.get("task_id") or "").strip()
    rep_raw = raw.get("replication_id")
    if rep_raw is None:
        rep_raw = raw.get("rep_id")
    if rep_raw is None:
        rep_raw = raw.get("rep")
    rep_id = str(rep_raw).strip() if rep_raw is not None else ""

    score_raw = raw.get("primary_objective_score")
    if score_raw is None:
        score_raw = raw.get("objective_score")
    if score_raw is None:
        score_raw = raw.get("score")
    if isinstance(score_raw, bool):
        score: Optional[float] = 1.0 if score_raw else 0.0
    else:
        score = _parse_optional_float(score_raw)

    out_tok = _parse_optional_int(raw.get("out_tokens"))
    if out_tok is None:
        out_tok = _parse_optional_int(raw.get("output_tokens"))
    if out_tok is None:
        out_tok = _parse_optional_int(raw.get("completion_tokens"))

    is_clean = _parse_optional_bool(raw.get("is_clean"))
    if is_clean is None:
        is_clean = _parse_optional_bool(raw.get("is_clean_control"))
    if is_clean is None and raw.get("task_type") is not None:
        tt = str(raw.get("task_type")).strip().lower()
        if tt == "clean":
            is_clean = True
        elif tt == "trap":
            is_clean = False
    if is_clean is None and task_id in suite_clean_map:
        is_clean = suite_clean_map[task_id]

    tag_ok = _parse_optional_bool(raw.get("tag_ok"))
    if tag_ok is None:
        tag_ok = _parse_optional_bool(raw.get("format_ok"))
    if tag_ok is None:
        tag_ok = _parse_optional_bool(raw.get("has_required_tags"))

    return {
        "model": model,
        "group": group,
        "task_id": task_id,
        "rep_id": rep_id,
        "score": score,
        "out_tokens": out_tok,
        "is_clean": is_clean,
        "tag_ok": tag_ok,
    }


def load_jsonl_records(
    input_specs: Sequence[str],
    suite_clean_map: Mapping[str, bool],
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Load JSONL files (accepting 'path' or 'label=path'). Preserves model order."""
    records: List[Dict[str, Any]] = []
    model_order: List[str] = []

    for spec in input_specs:
        if "=" in spec and not Path(spec).exists():
            label, path_str = spec.split("=", 1)
            label = label.strip()
            file_path = Path(path_str.strip())
        else:
            file_path = Path(spec.strip())
            label = ""

        if not file_path.is_file():
            raise FileNotFoundError(f"JSONL input file not found: {file_path}")

        default_model = label or _infer_model_from_filename(file_path)
        with file_path.open("r", encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, start=1):
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    raw = json.loads(stripped)
                except ValueError as exc:
                    raise ValueError(f"Invalid JSON at {file_path}:{line_no}: {exc}") from exc
                if not isinstance(raw, Mapping):
                    raise ValueError(f"Expected JSON object at {file_path}:{line_no}.")
                rec = _extract_record(raw, default_model=default_model, suite_clean_map=suite_clean_map)
                if label:
                    rec["model"] = label
                if rec["model"] not in model_order:
                    model_order.append(rec["model"])
                records.append(rec)

    return records, model_order


def _is_api_success(rec: Mapping[str, Any]) -> bool:
    out_tok = rec.get("out_tokens")
    if out_tok is None:
        return rec.get("score") is not None
    return int(out_tok) > 0


def _mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / float(len(values))


def _task_equal_mean_with_missing_fill(
    rows: Sequence[Mapping[str, Any]],
    missing_fill: Optional[float] = None,
) -> Optional[float]:
    """Compute task-equal mean. If missing_fill is None, uses valid API-success rows only."""
    by_task: Dict[str, List[float]] = {}
    for row in rows:
        tid = str(row.get("task_id") or "")
        if not tid:
            continue
        if _is_api_success(row) and row.get("score") is not None:
            by_task.setdefault(tid, []).append(float(row["score"]))
        elif missing_fill is not None:
            by_task.setdefault(tid, []).append(float(missing_fill))
    if not by_task:
        return None
    task_means = [sum(vals) / float(len(vals)) for vals in by_task.values()]
    return sum(task_means) / float(len(task_means))


def _fmt_pct(val: Optional[float]) -> str:
    if val is None or not math.isfinite(val):
        return "N/A"
    return f"{val * 100.0:.1f}%"


def _fmt_float(val: Optional[float], digits: int = 3) -> str:
    if val is None or not math.isfinite(val):
        return "N/A"
    return f"{val:.{digits}f}"


def _fmt_signed(val: Optional[float], digits: int = 3) -> str:
    if val is None or not math.isfinite(val):
        return "N/A"
    return f"{val:+.{digits}f}"


def _fmt_tok(val: Optional[float]) -> str:
    if val is None or not math.isfinite(val):
        return "N/A"
    return f"{val:.1f}"


def _canonical_group_rank(group_name: str) -> Tuple[int, str]:
    for idx, canonical in enumerate(GROUP_DISPLAY_ORDER):
        if group_name == canonical or group_name.startswith(canonical + "_"):
            return (idx, group_name)
    return (999, group_name)


def _sort_groups(groups: Sequence[str]) -> List[str]:
    return sorted(set(groups), key=_canonical_group_rank)


def _resolve_group_alias(target: str, available_groups: Sequence[str]) -> Optional[str]:
    """Resolve short canonical group IDs (e.g. 'G3') against exact or long-form names (e.g. 'G3_six_role_tot')."""
    if target in available_groups:
        return target
    prefix = target + "_"
    matches = sorted(g for g in available_groups if g.startswith(prefix))
    if matches:
        return matches[0]
    return None


def holm_bonferroni_adjust(p_values: Sequence[Optional[float]]) -> List[Optional[float]]:
    """Step-down Holm-Bonferroni adjusted p-values for a family of tests (preserving None slots)."""
    valid_entries = [(idx, float(p)) for idx, p in enumerate(p_values) if p is not None and math.isfinite(p)]
    m = len(valid_entries)
    adjusted: List[Optional[float]] = [None] * len(p_values)
    if m == 0:
        return adjusted
    valid_entries.sort(key=lambda pair: pair[1])
    running_max = 0.0
    for rank_idx, (orig_idx, raw_p) in enumerate(valid_entries):
        mult = m - rank_idx
        cand = min(1.0, raw_p * float(mult))
        if cand > running_max:
            running_max = cand
        adjusted[orig_idx] = running_max
    return adjusted


def _compute_oneway_icc(cluster_values: Mapping[str, Sequence[float]]) -> Optional[float]:
    """One-way random-effects ICC(1) of paired unit differences clustered by task."""
    clusters = [list(vals) for vals in cluster_values.values() if len(vals) > 0]
    k_groups = len(clusters)
    n_total = sum(len(c) for c in clusters)
    if k_groups < 2 or n_total <= k_groups:
        return None
    grand_mean = sum(sum(c) for c in clusters) / float(n_total)
    ss_between = 0.0
    ss_within = 0.0
    sum_n2 = 0.0
    for c in clusters:
        nc = len(c)
        c_mean = sum(c) / float(nc)
        ss_between += nc * ((c_mean - grand_mean) ** 2)
        ss_within += sum((x - c_mean) ** 2 for x in c)
        sum_n2 += float(nc * nc)
    ms_between = ss_between / float(k_groups - 1)
    ms_within = ss_within / float(n_total - k_groups)
    k0 = (float(n_total) - (sum_n2 / float(n_total))) / float(k_groups - 1)
    if k0 <= 0.0:
        return None
    denom = ms_between + (k0 - 1.0) * ms_within
    if denom <= 0.0:
        return None
    return (ms_between - ms_within) / denom


def _compute_loto(task_ids: Sequence[str], diffs: Sequence[float]) -> Dict[str, Any]:
    """Leave-One-Task-Out sensitivity: min/max mean diff and maximum-contributing task."""
    n = len(diffs)
    if n < 2:
        return {
            "loto_min": None,
            "loto_max": None,
            "max_contrib_task": "N/A",
            "max_contrib_shift": None,
        }
    total = sum(diffs)
    full_mean = total / float(n)
    loto_means: List[Tuple[str, float, float]] = []
    for tid, d in zip(task_ids, diffs):
        loo_mean = (total - d) / float(n - 1)
        shift = abs(loo_mean - full_mean)
        loto_means.append((tid, loo_mean, shift))
    loto_min = min(x[1] for x in loto_means)
    loto_max = max(x[1] for x in loto_means)
    top = max(loto_means, key=lambda x: (x[2], x[0]))
    return {
        "loto_min": loto_min,
        "loto_max": loto_max,
        "max_contrib_task": top[0],
        "max_contrib_shift": top[2],
    }


def _exact_or_mc_sign_flip_p(
    values: Sequence[float],
    n_perm: int = 10000,
    seed: int = 20261224,
    exact_max_n: int = 14,
) -> Tuple[Optional[float], str]:
    n = len(values)
    if n == 0:
        return None, "none"
    obs_abs = abs(sum(values) / float(n))
    tol = 1e-12
    if n <= exact_max_n:
        total = 1 << n
        extreme = 0
        for signs in itertools.product((-1.0, 1.0), repeat=n):
            perm_mean = sum(s * v for s, v in zip(signs, values)) / float(n)
            if abs(perm_mean) + tol >= obs_abs:
                extreme += 1
        return extreme / float(total), f"exact(2^{n}={total})"
    rng = random.Random(seed + 1)
    extreme = 0
    for _ in range(n_perm):
        s_val = 0.0
        for v in values:
            s_val += v if rng.random() < 0.5 else -v
        if abs(s_val / float(n)) + tol >= obs_abs:
            extreme += 1
    return (extreme + 1) / float(n_perm + 1), f"mc({n_perm})"


def _bootstrap_mean_ci(
    values: Sequence[float],
    n_boot: int = 10000,
    seed: int = 20261224,
) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    n = len(values)
    if n == 0:
        return None, None, None
    obs_mean = sum(values) / float(n)
    rng = random.Random(seed)
    boots: List[float] = []
    for _ in range(n_boot):
        s_val = 0.0
        for _ in range(n):
            s_val += values[rng.randrange(n)]
        boots.append(s_val / float(n))
    boots.sort()
    lo_idx = max(0, min(n_boot - 1, int(math.floor(0.025 * (n_boot - 1)))))
    hi_idx = max(0, min(n_boot - 1, int(math.ceil(0.975 * (n_boot - 1)))))
    return obs_mean, boots[lo_idx], boots[hi_idx]


def _extract_paired_structure(
    rows_a: Sequence[Mapping[str, Any]],
    rows_b: Sequence[Mapping[str, Any]],
    task_clean_map: Mapping[str, Optional[bool]],
    subset: str = "ALL",
) -> Tuple[List[str], List[float], Dict[str, List[float]], List[float]]:
    """Build matched (task_id, rep_id) paired diffs for ALL, TRAP, or CLEAN tasks."""
    map_a: Dict[Tuple[str, str], float] = {}
    for r in rows_a:
        if _is_api_success(r) and r.get("score") is not None and r.get("task_id"):
            map_a[(str(r["task_id"]), str(r.get("rep_id", "")))] = float(r["score"])

    map_b: Dict[Tuple[str, str], float] = {}
    for r in rows_b:
        if _is_api_success(r) and r.get("score") is not None and r.get("task_id"):
            map_b[(str(r["task_id"]), str(r.get("rep_id", "")))] = float(r["score"])

    matched_keys = sorted(set(map_a.keys()) & set(map_b.keys()))
    by_task: Dict[str, List[float]] = {}
    unit_diffs: List[float] = []
    for tid, rid in matched_keys:
        is_c = task_clean_map.get(tid)
        if subset == "TRAP" and is_c is not False:
            continue
        if subset == "CLEAN" and is_c is not True:
            continue
        diff_val = map_a[(tid, rid)] - map_b[(tid, rid)]
        by_task.setdefault(tid, []).append(diff_val)
        unit_diffs.append(diff_val)

    task_ids = sorted(by_task.keys())
    task_diffs = [sum(by_task[t]) / float(len(by_task[t])) for t in task_ids]
    return task_ids, task_diffs, by_task, unit_diffs


def compute_interaction_trap_minus_clean(
    trap_diffs: Sequence[float],
    clean_diffs: Sequence[float],
    n_boot: int = 10000,
    n_perm: int = 10000,
    seed: int = 20261224,
) -> Dict[str, Any]:
    """Compute Trap x Clean interaction (Delta_Trap - Delta_Clean) with stratified bootstrap 95% CI and exact permutation p."""
    nt = len(trap_diffs)
    nc = len(clean_diffs)
    if nt == 0 or nc == 0:
        return {
            "n_trap": nt,
            "n_clean": nc,
            "delta_trap": _mean(trap_diffs),
            "delta_clean": _mean(clean_diffs),
            "interaction": None,
            "ci_low": None,
            "ci_high": None,
            "p_value": None,
            "perm_method": "none",
        }
    mean_t = sum(trap_diffs) / float(nt)
    mean_c = sum(clean_diffs) / float(nc)
    obs_inter = mean_t - mean_c

    # Stratified task-cluster bootstrap 95% CI
    rng = random.Random(seed + 17)
    boot_inters: List[float] = []
    for _ in range(n_boot):
        bt = sum(trap_diffs[rng.randrange(nt)] for _ in range(nt)) / float(nt)
        bc = sum(clean_diffs[rng.randrange(nc)] for _ in range(nc)) / float(nc)
        boot_inters.append(bt - bc)
    boot_inters.sort()
    lo_idx = max(0, min(n_boot - 1, int(math.floor(0.025 * (n_boot - 1)))))
    hi_idx = max(0, min(n_boot - 1, int(math.ceil(0.975 * (n_boot - 1)))))

    # Exact two-sample task-label permutation test (C(12, 4) = 495 for pilot)
    pooled = list(trap_diffs) + list(clean_diffs)
    n_tot = len(pooled)
    total_sum = sum(pooled)
    obs_abs = abs(obs_inter)
    tol = 1e-12
    n_comb = math.comb(n_tot, nc)
    if n_comb <= 20000:
        extreme = 0
        for clean_idx in itertools.combinations(range(n_tot), nc):
            c_sum = sum(pooled[i] for i in clean_idx)
            t_sum = total_sum - c_sum
            perm_inter = (t_sum / float(nt)) - (c_sum / float(nc))
            if abs(perm_inter) + tol >= obs_abs:
                extreme += 1
        p_val = extreme / float(n_comb)
        perm_method = f"exact(C({n_tot},{nc})={n_comb})"
    else:
        perm_rng = random.Random(seed + 19)
        extreme = 0
        for _ in range(n_perm):
            shuffled = list(pooled)
            perm_rng.shuffle(shuffled)
            c_sum = sum(shuffled[:nc])
            t_sum = total_sum - c_sum
            perm_inter = (t_sum / float(nt)) - (c_sum / float(nc))
            if abs(perm_inter) + tol >= obs_abs:
                extreme += 1
        p_val = (extreme + 1) / float(n_perm + 1)
        perm_method = f"mc({n_perm})"

    return {
        "n_trap": nt,
        "n_clean": nc,
        "delta_trap": mean_t,
        "delta_clean": mean_c,
        "interaction": obs_inter,
        "ci_low": boot_inters[lo_idx],
        "ci_high": boot_inters[hi_idx],
        "p_value": p_val,
        "perm_method": perm_method,
    }


def _summarize_reliability_and_bounds(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    n_total = len(rows)
    valid_rows = [r for r in rows if _is_api_success(r)]
    n_valid = len(valid_rows)
    n_err = n_total - n_valid
    api_rate = (n_valid / float(n_total)) if n_total > 0 else None

    tag_vals_valid = [1.0 if r["tag_ok"] else 0.0 for r in valid_rows if isinstance(r.get("tag_ok"), bool)]
    tag_ok_given_api = _mean(tag_vals_valid)

    tok_vals_valid = [float(r["out_tokens"]) for r in valid_rows if r.get("out_tokens") is not None]
    avg_tok_valid = _mean(tok_vals_valid)

    score_valid_all = _task_equal_mean_with_missing_fill(rows, missing_fill=None)
    score_all_err0 = _task_equal_mean_with_missing_fill(rows, missing_fill=0.0)
    score_bound_low = score_all_err0
    score_bound_high = _task_equal_mean_with_missing_fill(rows, missing_fill=1.0)

    trap_rows = [r for r in rows if r.get("is_clean") is False]
    clean_rows = [r for r in rows if r.get("is_clean") is True]
    score_valid_trap = _task_equal_mean_with_missing_fill(trap_rows, missing_fill=None)
    score_valid_clean = _task_equal_mean_with_missing_fill(clean_rows, missing_fill=None)

    return {
        "n_total": n_total,
        "n_valid": n_valid,
        "n_err": n_err,
        "api_rate": api_rate,
        "tag_ok_given_api": tag_ok_given_api,
        "score_all_err0": score_all_err0,
        "score_valid_all": score_valid_all,
        "score_valid_trap": score_valid_trap,
        "score_valid_clean": score_valid_clean,
        "bound_low": score_bound_low,
        "bound_high": score_bound_high,
        "avg_tok_valid": avg_tok_valid,
    }


def render_markdown_report(
    records: Sequence[Mapping[str, Any]],
    model_order: Sequence[str],
    n_boot: int = 10000,
    n_perm: int = 10000,
    seed: int = 20261224,
) -> str:
    lines: List[str] = []
    n_total_all = len(records)
    n_valid_all = sum(1 for r in records if _is_api_success(r))
    n_err_all = n_total_all - n_valid_all

    all_tasks = sorted({str(r["task_id"]) for r in records if r.get("task_id")})
    task_clean_map: Dict[str, Optional[bool]] = {}
    for r in records:
        tid = str(r.get("task_id") or "")
        if tid and tid not in task_clean_map and isinstance(r.get("is_clean"), bool):
            task_clean_map[tid] = bool(r["is_clean"])

    by_mg_all: Dict[Tuple[str, str], List[Mapping[str, Any]]] = {}
    by_mg_valid: Dict[Tuple[str, str], List[Mapping[str, Any]]] = {}
    for rec in records:
        key = (str(rec["model"]), str(rec["group"]))
        by_mg_all.setdefault(key, []).append(rec)
        if _is_api_success(rec):
            by_mg_valid.setdefault(key, []).append(rec)

    lines.append("# Multi-Generation & G6 Benchmark Statistical Analysis Report")
    lines.append("")
    lines.append(
        f"- **Total rows loaded**: {n_total_all} "
        f"(API success `out_tokens > 0`: {n_valid_all}, API error `out_tokens == 0`: {n_err_all})"
    )
    lines.append(f"- **Models**: {', '.join(f'`{m}`' for m in model_order)}")
    lines.append(
        f"- **Tasks**: {len(all_tasks)} total "
        f"(Trap: {sum(1 for t in all_tasks if task_clean_map.get(t) is False)}, "
        f"Clean: {sum(1 for t in all_tasks if task_clean_map.get(t) is True)})"
    )
    lines.append(
        f"- **Inference**: Primary = Task-level exact 2-sided sign-flip permutation test "
        f"(ALL $2^{{12}}=4096$, Trap $2^8=256$, Clean $2^4=16$; **note: Clean theoretical minimum two-sided $p = 0.125$**) "
        f"+ Task-cluster bootstrap 95% CI ({n_boot} resamples, seed={seed}) + Holm-Bonferroni family-wise correction."
    )
    lines.append("")

    # =========================================================================
    # SECTION 1: API Reliability, TagOK | API OK, & Missingness Bounds
    # =========================================================================
    lines.append("## 1. API Reliability, Format Compliance & Missingness Sensitivity Bounds")
    lines.append("")
    lines.append(
        "| Model | Group | API Success (`out>0`) | TagOK \\| API OK | All-Rows (`err=0`) | Valid-Only (`API OK`) | "
        "Trap (`API OK`) | Clean (`API OK`) | Bounds `[0, 1]` | AvgTok (`API OK`) |"
    )
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---|---:|")

    reliability_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for model in model_order:
        groups = _sort_groups([g for (m, g) in by_mg_all.keys() if m == model])
        for grp in groups:
            s = _summarize_reliability_and_bounds(by_mg_all.get((model, grp), []))
            reliability_cache[(model, grp)] = s
            api_str = f"{s['n_valid']}/{s['n_total']} ({_fmt_pct(s['api_rate'])})"
            bounds_str = f"[{_fmt_pct(s['bound_low'])}, {_fmt_pct(s['bound_high'])}]"
            lines.append(
                f"| `{model}` | `{grp}` | {api_str} | {_fmt_pct(s['tag_ok_given_api'])} | "
                f"{_fmt_pct(s['score_all_err0'])} | {_fmt_pct(s['score_valid_all'])} | "
                f"{_fmt_pct(s['score_valid_trap'])} | {_fmt_pct(s['score_valid_clean'])} | "
                f"{bounds_str} | {_fmt_tok(s['avg_tok_valid'])} |"
            )
    lines.append("")

    # =========================================================================
    # SECTION 2: Per-Task (12 x G) Replication-Mean Matrix per Model
    # =========================================================================
    lines.append("## 2. Per-Task Replication-Mean Table (Task-Level Primary Units, `API OK`)")
    lines.append("")
    for model in model_order:
        groups = _sort_groups([g for (m, g) in by_mg_all.keys() if m == model])
        lines.append(f"### Model: `{model}`")
        lines.append("")
        header = ["Task", "Type"] + [f"`{g}`" for g in groups]
        lines.append("| " + " | ".join(header) + " |")
        lines.append("|" + "|".join(["---", "---"] + ["---:"] * len(groups)) + "|")

        group_task_means_all: Dict[str, List[float]] = {g: [] for g in groups}
        group_task_means_trap: Dict[str, List[float]] = {g: [] for g in groups}
        group_task_means_clean: Dict[str, List[float]] = {g: [] for g in groups}

        for tid in all_tasks:
            is_c = task_clean_map.get(tid)
            t_label = "Clean" if is_c is True else ("Trap" if is_c is False else "N/A")
            cells = [f"`{tid}`", t_label]
            for g in groups:
                vals = [
                    float(r["score"])
                    for r in by_mg_valid.get((model, g), [])
                    if r.get("task_id") == tid and r.get("score") is not None
                ]
                m_val = _mean(vals)
                if m_val is not None:
                    group_task_means_all[g].append(m_val)
                    if is_c is False:
                        group_task_means_trap[g].append(m_val)
                    elif is_c is True:
                        group_task_means_clean[g].append(m_val)
                cells.append(_fmt_float(m_val))
            lines.append("| " + " | ".join(cells) + " |")

        for lbl, bucket in (
            ("**All Mean (Task-Equal)**", group_task_means_all),
            ("**Trap Mean (Task-Equal)**", group_task_means_trap),
            ("**Clean Mean (Task-Equal)**", group_task_means_clean),
        ):
            row = [lbl, "—"] + [f"**{_fmt_float(_mean(bucket[g]))}**" for g in groups]
            lines.append("| " + " | ".join(row) + " |")
        lines.append("")

    # =========================================================================
    # SECTION 3: Primary Task-Level Exact Sign-Flip, Holm-Bonferroni, ICC, LOTO
    # =========================================================================
    lines.append("## 3. Primary Task-Level Inference (Exact Sign-Flip, Holm-Bonferroni, Cluster Bootstrap, ICC & LOTO)")
    lines.append("")
    lines.append(
        "> **Note**: Exact two-sided sign-flip enumeration has zero Monte Carlo error "
        "(`ALL`: $2^{12}=4096$, `Trap`: $2^8=256$, `Clean`: $2^4=16$). "
        "For `Clean` ($n=4$ tasks), the theoretical minimum two-sided exact $p$-value is **$0.125$** ($2/16$)."
    )
    lines.append("")

    # Collect contrast definitions grouped into logical Holm-Bonferroni families
    contrast_families: List[Tuple[str, List[Tuple[str, str, Sequence[Mapping[str, Any]], Sequence[Mapping[str, Any]]]]]] = []
    for model in model_order:
        present = _sort_groups([g for (m, g) in by_mg_valid.keys() if m == model])
        fam_items: List[Tuple[str, str, Sequence[Mapping[str, Any]], Sequence[Mapping[str, Any]]]] = []
        for ga, gb, label in DEFAULT_WITHIN_MODEL_PAIRS:
            ra = _resolve_group_alias(ga, present)
            rb = _resolve_group_alias(gb, present)
            if ra is not None and rb is not None:
                fam_items.append((f"`{model}`", label, by_mg_valid[(model, ra)], by_mg_valid[(model, rb)]))
        if fam_items:
            contrast_families.append((f"Within-Model: `{model}`", fam_items))

    if len(model_order) >= 2:
        for idx in range(len(model_order) - 1):
            m_base = model_order[idx]
            m_next = model_order[idx + 1]
            base_groups = _sort_groups([g for (m, g) in by_mg_valid.keys() if m == m_base])
            next_groups = _sort_groups([g for (m, g) in by_mg_valid.keys() if m == m_next])
            fam_items = []
            seen_pairs: set[Tuple[str, str]] = set()
            for canonical in GROUP_DISPLAY_ORDER:
                rb = _resolve_group_alias(canonical, base_groups)
                rn = _resolve_group_alias(canonical, next_groups)
                if rb is not None and rn is not None and (rn, rb) not in seen_pairs:
                    seen_pairs.add((rn, rb))
                    g_lbl = rn if rn == rb else canonical
                    fam_items.append(
                        (f"`{m_next}` − `{m_base}`", f"`{g_lbl}` scaling", by_mg_valid[(m_next, rn)], by_mg_valid[(m_base, rb)])
                    )
            for g in _sort_groups(list(set(base_groups) & set(next_groups))):
                if (g, g) not in seen_pairs:
                    seen_pairs.add((g, g))
                    fam_items.append(
                        (f"`{m_next}` − `{m_base}`", f"`{g}` scaling", by_mg_valid[(m_next, g)], by_mg_valid[(m_base, g)])
                    )
            if fam_items:
                contrast_families.append((f"Cross-Generation: `{m_next}` − `{m_base}`", fam_items))

    for subset_name in ("ALL", "TRAP", "CLEAN"):
        lines.append(f"### 3.{ {'ALL': 1, 'TRAP': 2, 'CLEAN': 3}[subset_name] } Subset: `{subset_name}`")
        lines.append("")
        lines.append(
            "| Family | Contrast | Tasks | Mean Δ | Task-Cluster 95% CI | Exact Raw p | Holm p | ICC(1) | "
            "LOTO [Min, Max] | Max-Contrib Task | Method |"
        )
        lines.append("|---|---|---:|---:|---|---:|---:|---:|---|---|---|")

        any_row = False
        for fam_label, fam_items in contrast_families:
            computed_rows: List[Dict[str, Any]] = []
            for scope_lbl, contrast_lbl, rows_a, rows_b in fam_items:
                tids, t_diffs, by_task_units, _ = _extract_paired_structure(
                    rows_a, rows_b, task_clean_map=task_clean_map, subset=subset_name
                )
                mean_d, ci_lo, ci_hi = _bootstrap_mean_ci(t_diffs, n_boot=n_boot, seed=seed)
                raw_p, p_method = _exact_or_mc_sign_flip_p(t_diffs, n_perm=n_perm, seed=seed)
                icc_val = _compute_oneway_icc(by_task_units)
                loto = _compute_loto(tids, t_diffs)
                computed_rows.append(
                    {
                        "scope": scope_lbl,
                        "contrast": contrast_lbl,
                        "n_tasks": len(tids),
                        "mean_d": mean_d,
                        "ci_lo": ci_lo,
                        "ci_hi": ci_hi,
                        "raw_p": raw_p,
                        "p_method": p_method,
                        "icc": icc_val,
                        "loto": loto,
                    }
                )
            holm_ps = holm_bonferroni_adjust([r["raw_p"] for r in computed_rows])
            for r, h_p in zip(computed_rows, holm_ps):
                ci_s = (
                    f"[{_fmt_signed(r['ci_lo'])}, {_fmt_signed(r['ci_hi'])}]"
                    if r["ci_lo"] is not None
                    else "N/A"
                )
                loto_s = (
                    f"[{_fmt_signed(r['loto']['loto_min'])}, {_fmt_signed(r['loto']['loto_max'])}]"
                    if r["loto"]["loto_min"] is not None
                    else "N/A"
                )
                mc_task = (
                    f"`{r['loto']['max_contrib_task']}` (|shift|={_fmt_float(r['loto']['max_contrib_shift'])})"
                    if r["loto"]["max_contrib_shift"] is not None
                    else "N/A"
                )
                lines.append(
                    f"| {r['scope']} | {r['contrast']} | {r['n_tasks']} | {_fmt_signed(r['mean_d'])} | "
                    f"{ci_s} | {_fmt_float(r['raw_p'], 4)} | {_fmt_float(h_p, 4)} | {_fmt_float(r['icc'], 3)} | "
                    f"{loto_s} | {mc_task} | {r['p_method']} |"
                )
                any_row = True
        if not any_row:
            lines.append("| — | No paired contrasts available | 0 | N/A | N/A | N/A | N/A | N/A | N/A | N/A | none |")
        lines.append("")

    # =========================================================================
    # SECTION 4: Trap x Clean Interaction Analysis (Delta_Trap - Delta_Clean)
    # =========================================================================
    lines.append("## 4. Trap × Clean Interaction Analysis ($\\Delta_{\\text{Trap}} - \\Delta_{\\text{Clean}}$)")
    lines.append("")
    lines.append(
        "| Family | Contrast | Trap / Clean Tasks | $\\Delta_{\\text{Trap}}$ | $\\Delta_{\\text{Clean}}$ | "
        "Interaction | Stratified Bootstrap 95% CI | Exact Perm p | Holm p | Method |"
    )
    lines.append("|---|---|---:|---:|---:|---:|---|---:|---:|---|")

    any_inter = False
    for _fam_label, fam_items in contrast_families:
        inter_rows: List[Dict[str, Any]] = []
        for scope_lbl, contrast_lbl, rows_a, rows_b in fam_items:
            _, trap_diffs, _, _ = _extract_paired_structure(rows_a, rows_b, task_clean_map=task_clean_map, subset="TRAP")
            _, clean_diffs, _, _ = _extract_paired_structure(rows_a, rows_b, task_clean_map=task_clean_map, subset="CLEAN")
            res = compute_interaction_trap_minus_clean(
                trap_diffs, clean_diffs, n_boot=n_boot, n_perm=n_perm, seed=seed
            )
            inter_rows.append({"scope": scope_lbl, "contrast": contrast_lbl, "res": res})
        holm_ps = holm_bonferroni_adjust([r["res"]["p_value"] for r in inter_rows])
        for item, h_p in zip(inter_rows, holm_ps):
            res = item["res"]
            ci_s = (
                f"[{_fmt_signed(res['ci_low'])}, {_fmt_signed(res['ci_high'])}]"
                if res["ci_low"] is not None
                else "N/A"
            )
            lines.append(
                f"| {item['scope']} | {item['contrast']} | {res['n_trap']} / {res['n_clean']} | "
                f"{_fmt_signed(res['delta_trap'])} | {_fmt_signed(res['delta_clean'])} | "
                f"{_fmt_signed(res['interaction'])} | {ci_s} | {_fmt_float(res['p_value'], 4)} | "
                f"{_fmt_float(h_p, 4)} | {res['perm_method']} |"
            )
            any_inter = True
    if not any_inter:
        lines.append("| — | No interaction contrasts available | 0 / 0 | N/A | N/A | N/A | N/A | N/A | N/A | none |")
    lines.append("")

    # =========================================================================
    # SECTION 5: Auxiliary Analysis (Fixed 12 Tasks, Unit-Level ~60 Pairs)
    # =========================================================================
    lines.append("## 5. Auxiliary Analysis: Fixed-12-Task Unit-Level Paired Tests (Aux, ~60 Matched Units)")
    lines.append("")
    lines.append(
        "> **Scope Warning**: Unit-level paired tests treat replications within the fixed 12 tasks as paired units "
        "and are reported strictly as **auxiliary (Aux)** analyses; formal generalization across tasks relies on Section 3."
    )
    lines.append("")
    lines.append("| Family | Contrast | Matched Units | Unit Mean Δ | Unit Bootstrap 95% CI | Unit Sign-Flip p | Holm p | Method |")
    lines.append("|---|---|---:|---:|---|---:|---:|---|")

    any_aux = False
    for _fam_label, fam_items in contrast_families:
        aux_rows: List[Dict[str, Any]] = []
        for scope_lbl, contrast_lbl, rows_a, rows_b in fam_items:
            _, _, _, unit_diffs = _extract_paired_structure(rows_a, rows_b, task_clean_map=task_clean_map, subset="ALL")
            u_mean, u_lo, u_hi = _bootstrap_mean_ci(unit_diffs, n_boot=n_boot, seed=seed + 31)
            u_p, u_method = _exact_or_mc_sign_flip_p(unit_diffs, n_perm=n_perm, seed=seed + 31)
            aux_rows.append(
                {
                    "scope": scope_lbl,
                    "contrast": contrast_lbl,
                    "n_units": len(unit_diffs),
                    "u_mean": u_mean,
                    "u_lo": u_lo,
                    "u_hi": u_hi,
                    "u_p": u_p,
                    "u_method": u_method,
                }
            )
        holm_ps = holm_bonferroni_adjust([r["u_p"] for r in aux_rows])
        for r, h_p in zip(aux_rows, holm_ps):
            ci_s = (
                f"[{_fmt_signed(r['u_lo'])}, {_fmt_signed(r['u_hi'])}]"
                if r["u_lo"] is not None
                else "N/A"
            )
            lines.append(
                f"| {r['scope']} | {r['contrast']} | {r['n_units']} | {_fmt_signed(r['u_mean'])} | "
                f"{ci_s} | {_fmt_float(r['u_p'], 4)} | {_fmt_float(h_p, 4)} | {r['u_method']} |"
            )
            any_aux = True
    if not any_aux:
        lines.append("| — | No auxiliary unit pairs available | 0 | N/A | N/A | N/A | N/A | none |")
    lines.append("")

    # =========================================================================
    # SECTION 6: Trap-Proportion Sensitivity Analysis S_g(q)
    # =========================================================================
    lines.append("## 6. Trap-Proportion Sensitivity Analysis ($S_g(q) = q S_{g,\\text{Trap}} + (1 - q) S_{g,\\text{Clean}}$)")
    lines.append("")
    q_headers = [f"q={lbl}" for lbl, _ in TRAP_SENSITIVITY_GRID]
    lines.append("| Model | Group | " + " | ".join(q_headers) + " |")
    lines.append("|---|---|" + "|".join(["---:"] * len(q_headers)) + "|")
    for model in model_order:
        groups = _sort_groups([g for (m, g) in by_mg_all.keys() if m == model])
        for grp in groups:
            s = reliability_cache[(model, grp)]
            s_trap = s["score_valid_trap"]
            s_clean = s["score_valid_clean"]
            q_cells: List[str] = []
            for _lbl, q_val in TRAP_SENSITIVITY_GRID:
                if s_trap is not None and s_clean is not None:
                    q_cells.append(_fmt_pct(q_val * s_trap + (1.0 - q_val) * s_clean))
                else:
                    q_cells.append("N/A")
            lines.append(f"| `{model}` | `{grp}` | " + " | ".join(q_cells) + " |")
    lines.append("")

    # =========================================================================
    # SECTION 7: Per-Task (T01..T12) G3 vs G5 Breakdown (Generation Recovery)
    # =========================================================================
    lines.append("## 7. Per-Task (T01–T12) `G3` vs `G5` Breakdown (Generation-Scaling Recovery, `API OK`)")
    lines.append("")
    header_cols = ["Task", "Type"]
    for m in model_order:
        header_cols.extend([f"`{m}` G3", f"`{m}` G5", f"`{m}` Δ(G3−G5)"])
    if len(model_order) >= 2:
        header_cols.extend(["ΔG3 (Last−First)", "ΔG5 (Last−First)"])

    lines.append("| " + " | ".join(header_cols) + " |")
    lines.append("|" + "|".join(["---", "---"] + ["---:"] * (len(header_cols) - 2)) + "|")

    per_model_g3_key: Dict[str, Optional[str]] = {}
    per_model_g5_key: Dict[str, Optional[str]] = {}
    for m in model_order:
        present_m = _sort_groups([g for (mod, g) in by_mg_valid.keys() if mod == m])
        per_model_g3_key[m] = _resolve_group_alias("G3", present_m)
        per_model_g5_key[m] = _resolve_group_alias("G5", present_m)

    per_model_g3_means: Dict[str, List[float]] = {m: [] for m in model_order}
    per_model_g5_means: Dict[str, List[float]] = {m: [] for m in model_order}

    for tid in all_tasks:
        is_c = task_clean_map.get(tid)
        t_label = "Clean" if is_c is True else ("Trap" if is_c is False else "N/A")
        row_cells = [f"`{tid}`", t_label]
        g3_by_m: Dict[str, Optional[float]] = {}
        g5_by_m: Dict[str, Optional[float]] = {}
        for m in model_order:
            k3 = per_model_g3_key[m]
            k5 = per_model_g5_key[m]
            g3_scores = [
                float(r["score"])
                for r in (by_mg_valid.get((m, k3), []) if k3 is not None else [])
                if r.get("task_id") == tid and r.get("score") is not None
            ]
            g5_scores = [
                float(r["score"])
                for r in (by_mg_valid.get((m, k5), []) if k5 is not None else [])
                if r.get("task_id") == tid and r.get("score") is not None
            ]
            m3 = _mean(g3_scores)
            m5 = _mean(g5_scores)
            g3_by_m[m] = m3
            g5_by_m[m] = m5
            if m3 is not None:
                per_model_g3_means[m].append(m3)
            if m5 is not None:
                per_model_g5_means[m].append(m5)
            delta = (m3 - m5) if (m3 is not None and m5 is not None) else None
            row_cells.extend([_fmt_float(m3), _fmt_float(m5), _fmt_signed(delta)])

        if len(model_order) >= 2:
            first_m = model_order[0]
            last_m = model_order[-1]
            dg3 = (
                g3_by_m[last_m] - g3_by_m[first_m]
                if g3_by_m[last_m] is not None and g3_by_m[first_m] is not None
                else None
            )
            dg5 = (
                g5_by_m[last_m] - g5_by_m[first_m]
                if g5_by_m[last_m] is not None and g5_by_m[first_m] is not None
                else None
            )
            row_cells.extend([_fmt_signed(dg3), _fmt_signed(dg5)])
        lines.append("| " + " | ".join(row_cells) + " |")

    summary_cells = ["**Task-Equal Mean**", "—"]
    for m in model_order:
        mean_g3 = _mean(per_model_g3_means[m])
        mean_g5 = _mean(per_model_g5_means[m])
        mean_delta = (mean_g3 - mean_g5) if (mean_g3 is not None and mean_g5 is not None) else None
        summary_cells.extend(
            [f"**{_fmt_float(mean_g3)}**", f"**{_fmt_float(mean_g5)}**", f"**{_fmt_signed(mean_delta)}**"]
        )
    if len(model_order) >= 2:
        first_m = model_order[0]
        last_m = model_order[-1]
        m_g3_first = _mean(per_model_g3_means[first_m])
        m_g3_last = _mean(per_model_g3_means[last_m])
        m_g5_first = _mean(per_model_g5_means[first_m])
        m_g5_last = _mean(per_model_g5_means[last_m])
        dg3_all = (m_g3_last - m_g3_first) if (m_g3_last is not None and m_g3_first is not None) else None
        dg5_all = (m_g5_last - m_g5_first) if (m_g5_last is not None and m_g5_first is not None) else None
        summary_cells.extend([f"**{_fmt_signed(dg3_all)}**", f"**{_fmt_signed(dg5_all)}**"])
    lines.append("| " + " | ".join(summary_cells) + " |")
    lines.append("")

    return "\n".join(lines)


def _load_suite_clean_map(suite_json_path: Optional[Path]) -> Dict[str, bool]:
    if suite_json_path is None:
        return {}
    payload = json.loads(suite_json_path.read_text(encoding="utf-8"))
    mapping: Dict[str, bool] = {}
    for task in payload.get("tasks") or []:
        if isinstance(task, Mapping) and task.get("task_id") and isinstance(task.get("is_clean_control"), bool):
            mapping[str(task["task_id"])] = bool(task["is_clean_control"])
    return mapping


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analyze multi-generation & G6 JSONL benchmark results and emit a P0/P1 Markdown statistical report."
    )
    parser.add_argument(
        "inputs",
        nargs="+",
        help="One or more JSONL paths (optionally prefixed as 'label=path').",
    )
    parser.add_argument(
        "--suite-json",
        type=Path,
        default=None,
        help="Optional suite.json to look up is_clean_control flags when absent from JSONL rows.",
    )
    parser.add_argument(
        "--bootstrap",
        type=int,
        default=10000,
        help="Number of paired task-cluster bootstrap resamples (default: 10000).",
    )
    parser.add_argument(
        "--permutations",
        type=int,
        default=10000,
        help="Monte Carlo sign-flip permutations when n > 14 (default: 10000; exact 2^n for n <= 14).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=20261224,
        help="Random seed for bootstrap and permutation tests (default: 20261224).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional output Markdown file path (writes LF UTF-8). Prints to stdout if omitted.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    suite_clean_map = _load_suite_clean_map(args.suite_json)
    records, model_order = load_jsonl_records(args.inputs, suite_clean_map=suite_clean_map)
    report_md = render_markdown_report(
        records=records,
        model_order=model_order,
        n_boot=args.bootstrap,
        n_perm=args.permutations,
        seed=args.seed,
    )
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(report_md.encode("utf-8"))
    else:
        sys.stdout.write(report_md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
