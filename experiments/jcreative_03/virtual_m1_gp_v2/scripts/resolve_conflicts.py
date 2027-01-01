#!/usr/bin/env python3
"""D1: Batch conflict detection (all 1,080 cross-duo pairs) & minimum-edit vertex-cover resolution."""

from __future__ import annotations

import collections
import copy
import itertools
from typing import Any, Callable

from compute_cdoi_light import _frozen_tfidf_cosine, _build_frozen_idf, load_cdoi_config
from validate_blueprints import get_active_plan, load_forbidden_templates, validate_single_blueprint

MAX_ALT_SWITCHES_PER_BP = 2
MAX_BLUEPRINT_REGENS_GLOBAL = 4


def detect_cross_duo_conflicts(
    blueprints: list[dict[str, Any]],
    sim_threshold: float = 0.65,
) -> dict[str, Any]:
    """Inspect all 1,080 cross-duo blueprint pairs and single-blueprint violations."""
    cdoi_cfg = load_cdoi_config()
    fcfg = load_forbidden_templates()
    idf = _build_frozen_idf(cdoi_cfg)
    default_idf = 3.5

    single_errors: dict[str, list[str]] = {}
    for bp in blueprints:
        ok, errs = validate_single_blueprint(bp, fcfg)
        if not ok:
            single_errors[bp["blueprint_id"]] = errs

    pair_conflicts: list[dict[str, Any]] = []
    cross_duo_pairs_checked = 0
    for bp_a, bp_b in itertools.combinations(blueprints, 2):
        if bp_a["duo_id"] == bp_b["duo_id"]:
            continue
        cross_duo_pairs_checked += 1
        pa, pb = get_active_plan(bp_a), get_active_plan(bp_b)
        sim_core = _frozen_tfidf_cosine(str(pa.get("core_idea", "")), str(pb.get("core_idea", "")), idf, default_idf)
        sim_rule = _frozen_tfidf_cosine(str(pa.get("abnormal_rule", "")), str(pb.get("abnormal_rule", "")), idf, default_idf)
        sim_punch = _frozen_tfidf_cosine(str(pa.get("punchline_structure", "")), str(pb.get("punchline_structure", "")), idf, default_idf)

        reasons: list[str] = []
        if sim_core >= sim_threshold and sim_rule >= sim_threshold:
            reasons.append("CORE_IDEA_AND_ABNORMAL_RULE_OVERLAP")
        if sim_core >= sim_threshold and sim_punch >= sim_threshold:
            reasons.append("CORE_IDEA_AND_PUNCHLINE_OVERLAP")
        if reasons:
            pair_conflicts.append(
                {
                    "bp_a": bp_a["blueprint_id"],
                    "bp_b": bp_b["blueprint_id"],
                    "reasons": reasons,
                    "sim_core": round(sim_core, 4),
                    "sim_rule": round(sim_rule, 4),
                    "sim_punch": round(sim_punch, 4),
                }
            )

    return {
        "cross_duo_pairs_checked": cross_duo_pairs_checked,
        "single_errors": single_errors,
        "pair_conflicts": pair_conflicts,
        "total_issues": len(single_errors) + len(pair_conflicts),
    }


def resolve_blueprint_conflicts(
    blueprints: list[dict[str, Any]],
    regen_fn: Callable[[dict[str, Any], list[str]], dict[str, Any]] | None = None,
    max_global_regens: int = MAX_BLUEPRINT_REGENS_GLOBAL,
) -> dict[str, Any]:
    """Resolve conflicts via min-edit vertex-cover alt switches (0 API) then bounded regen (<=4 API)."""
    bps = copy.deepcopy(blueprints)
    by_id = {b["blueprint_id"]: b for b in bps}
    alt_switches_used = 0
    regens_used = 0
    audit_log: list[dict[str, Any]] = []

    for _round in range(40):
        scan = detect_cross_duo_conflicts(bps)
        if scan["total_issues"] == 0:
            return {
                "status": "BLUEPRINTS_LOCKED",
                "blueprints": bps,
                "cross_duo_pairs_checked": scan["cross_duo_pairs_checked"],
                "alt_switches_used": alt_switches_used,
                "regens_used": regens_used,
                "remaining_issues": 0,
                "audit_log": audit_log,
            }

        # Pick target blueprint with highest conflict degree (minimum-edit greedy vertex cover)
        degree: collections.Counter[str] = collections.Counter()
        for bpid in scan["single_errors"]:
            degree[bpid] += 3
        for pc in scan["pair_conflicts"]:
            degree[pc["bp_a"]] += 1
            degree[pc["bp_b"]] += 1

        # Prefer nodes that still have unused alt_plans (0 API) before spending regen API
        candidates = sorted(
            degree.keys(),
            key=lambda bid: (-(1 if by_id[bid]["active_plan_index"] < MAX_ALT_SWITCHES_PER_BP else 0), -degree[bid], bid),
        )
        target_id = candidates[0]
        target_bp = by_id[target_id]

        if target_bp["active_plan_index"] < MAX_ALT_SWITCHES_PER_BP:
            target_bp["active_plan_index"] += 1
            alt_switches_used += 1
            audit_log.append({"action": "ALT_SWITCH", "blueprint_id": target_id, "new_plan_index": target_bp["active_plan_index"], "api_cost": 0})
        elif regen_fn is not None and regens_used < max_global_regens:
            reasons = scan["single_errors"].get(target_id, []) + [
                r for pc in scan["pair_conflicts"] if target_id in (pc["bp_a"], pc["bp_b"]) for r in pc["reasons"]
            ]
            new_bp = regen_fn(target_bp, reasons)
            new_bp["active_plan_index"] = 0
            idx_pos = next(i for i, x in enumerate(bps) if x["blueprint_id"] == target_id)
            bps[idx_pos] = new_bp
            by_id[target_id] = new_bp
            regens_used += 1
            audit_log.append({"action": "BLUEPRINT_REGEN", "blueprint_id": target_id, "api_cost": 1})
        else:
            return {
                "status": "HOLD_BEFORE_SCORING",
                "blueprints": bps,
                "cross_duo_pairs_checked": scan["cross_duo_pairs_checked"],
                "alt_switches_used": alt_switches_used,
                "regens_used": regens_used,
                "remaining_issues": scan["total_issues"],
                "audit_log": audit_log,
            }

    final_scan = detect_cross_duo_conflicts(bps)
    return {
        "status": "BLUEPRINTS_LOCKED" if final_scan["total_issues"] == 0 else "HOLD_BEFORE_SCORING",
        "blueprints": bps,
        "cross_duo_pairs_checked": final_scan["cross_duo_pairs_checked"],
        "alt_switches_used": alt_switches_used,
        "regens_used": regens_used,
        "remaining_issues": final_scan["total_issues"],
        "audit_log": audit_log,
    }
