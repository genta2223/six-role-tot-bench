#!/usr/bin/env python3
"""D1: Blueprint validator & core-idea forbidden template matcher (no single-word bans)."""

from __future__ import annotations

import json
import pathlib
from typing import Any

CONFIG_DIR = pathlib.Path(__file__).resolve().parents[1] / "config"
REQUIRED_PLAN_FIELDS = ("core_idea", "abnormal_rule", "escalation_steps", "punchline_structure", "declared_techniques")


def load_forbidden_templates() -> dict[str, Any]:
    return json.loads((CONFIG_DIR / "forbidden_templates_v2.json").read_text(encoding="utf-8"))


def match_forbidden_templates(text: str, config: dict[str, Any] | None = None) -> list[str]:
    """Match forbidden V1 templates by core-idea mechanism (>=2 cue groups; NEVER single-word ban)."""
    cfg = config if config is not None else load_forbidden_templates()
    min_groups = int(cfg.get("matching_policy", {}).get("minimum_cue_groups_required", 2))
    hits: list[str] = []
    for tpl in cfg.get("forbidden_templates", []):
        groups = tpl.get("cue_groups") or []
        matched_groups = sum(1 for grp in groups if any(cue in text for cue in grp))
        if matched_groups >= min_groups:
            hits.append(str(tpl["template_id"]))
    return hits


def get_active_plan(bp: dict[str, Any]) -> dict[str, Any]:
    idx = int(bp.get("active_plan_index", 0))
    if idx == 0:
        return bp.get("primary_plan") or {}
    alts = bp.get("alt_plans") or []
    if 1 <= idx <= len(alts):
        return alts[idx - 1] or {}
    return {}


def validate_single_blueprint(bp: dict[str, Any], forbidden_cfg: dict[str, Any] | None = None) -> tuple[bool, list[str]]:
    errors: list[str] = []
    for key in ("blueprint_id", "duo_id", "slot_round", "topic_mid_id", "topic_leaf_id"):
        if not isinstance(bp.get(key), str) or not str(bp.get(key)).strip():
            errors.append(f"MISSING_FIELD:{key}")
    alts = bp.get("alt_plans")
    if not isinstance(alts, list) or len(alts) != 2:
        errors.append("ALT_PLANS_MUST_BE_2")
    plan = get_active_plan(bp)
    for f in REQUIRED_PLAN_FIELDS:
        val = plan.get(f)
        if val is None or (isinstance(val, str) and not val.strip()) or (isinstance(val, list) and len(val) == 0):
            errors.append(f"MISSING_PLAN_FIELD:{f}")
    if not errors:
        combined = " ".join(
            [
                str(plan.get("core_idea", "")),
                str(plan.get("abnormal_rule", "")),
                str(plan.get("punchline_structure", "")),
                " ".join(str(x) for x in (plan.get("escalation_steps") or [])),
            ]
        )
        for hit in match_forbidden_templates(combined, forbidden_cfg):
            errors.append(f"FORBIDDEN_TEMPLATE_MATCH:{hit}")
    return len(errors) == 0, errors


def validate_all_48_blueprints(blueprints: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate 48 blueprints for count, exclusive topic_leaf_id, distinct duo mid-categories, and plan integrity."""
    forbidden_cfg = load_forbidden_templates()
    errors: list[str] = []
    if len(blueprints) != 48:
        errors.append(f"EXPECTED_48_BLUEPRINTS:got={len(blueprints)}")

    seen_leaves: set[str] = set()
    mids_by_duo: dict[str, list[str]] = {}
    for bp in blueprints:
        ok, errs = validate_single_blueprint(bp, forbidden_cfg)
        if not ok:
            errors.extend(f"{bp.get('blueprint_id')}:{e}" for e in errs)
        leaf = str(bp.get("topic_leaf_id") or "")
        if leaf in seen_leaves:
            errors.append(f"DUPLICATE_TOPIC_LEAF:{leaf}")
        seen_leaves.add(leaf)
        did = str(bp.get("duo_id") or "")
        mids_by_duo.setdefault(did, []).append(str(bp.get("topic_mid_id") or ""))

    for did, mids in mids_by_duo.items():
        if len(set(mids)) != len(mids):
            errors.append(f"DUO_DUPLICATE_MID_CATEGORY:{did}:{mids}")

    return {"passed": len(errors) == 0, "errors": errors, "checked_count": len(blueprints)}
