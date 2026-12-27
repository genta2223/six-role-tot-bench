#!/usr/bin/env python3
"""Build Cycle 3B (120-API Budget-Matched Sampling) preregistration locks and schedule.

Generates under experiments/cycle3b_budget_matched_sampling/manifests/:
- cycle3b_design_lock.json
- cycle3b_request_schedule.json (120 slots: 24 G3_STRUCTURED_1, 24 COT_HIGH_CAP_1, 72 COT_LOW_CAP_3)
- cycle3b_predictions.json (H1..H8)
- cycle3b_execution_lock.json (SHA-256 seal of all configs, prompts, and 24 tasks + 24 graders)

Scientific Guards:
- AST assert == 0
- Byte-identical copy of prompts/g3_six_role_tot.md -> prompts/g3_structured.md
- Byte-identical prompt shared between COT_HIGH_CAP_1 and COT_LOW_CAP_3
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
from typing import Any, Dict, List, Optional, Sequence


EXP3B_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = EXP3B_ROOT.parent.parent

SELECTED_24_PATH = (
    REPO_ROOT
    / "experiments"
    / "cycle3a_structure_vs_sampling"
    / "configs"
    / "cycle3b_selected_24_tasks.json"
)
SUITE_MANIFEST_PATH = REPO_ROOT / "datasets" / "suite_v2" / "suite_v2_sealed_manifest.json"
REPO_G3_PROMPT_PATH = REPO_ROOT / "prompts" / "g3_six_role_tot.md"

LOCAL_G3_PROMPT_PATH = EXP3B_ROOT / "prompts" / "g3_structured.md"
LOCAL_COT_PROMPT_PATH = EXP3B_ROOT / "prompts" / "cot_common.md"
MANIFESTS_DIR = EXP3B_ROOT / "manifests"

ARM_G3 = "G3_STRUCTURED_1"
ARM_COT_HIGH = "COT_HIGH_CAP_1"
ARM_COT_LOW = "COT_LOW_CAP_3"

BUDGET_PROFILES: Dict[str, Dict[str, int]] = {
    "12288": {
        ARM_G3: 12288,
        ARM_COT_HIGH: 12288,
        ARM_COT_LOW: 4096,
    },
    "8190": {
        ARM_G3: 8190,
        ARM_COT_HIGH: 8190,
        ARM_COT_LOW: 2730,
    },
}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _write_json_lf(path: Path, obj: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)
    return _sha256_bytes(raw)


def build_locks(budget_profile: str = "12288") -> Dict[str, Any]:
    if budget_profile not in BUDGET_PROFILES:
        raise ValueError(f"Unsupported budget_profile={budget_profile!r}; choose from {sorted(BUDGET_PROFILES.keys())}.")

    # Ensure g3_structured.md is an exact byte-for-byte copy of prompts/g3_six_role_tot.md
    repo_g3_bytes = REPO_G3_PROMPT_PATH.read_bytes()
    LOCAL_G3_PROMPT_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_G3_PROMPT_PATH.write_bytes(repo_g3_bytes)
    if LOCAL_G3_PROMPT_PATH.read_bytes() != repo_g3_bytes:
        raise RuntimeError("Failed to create byte-identical copy of g3_structured.md.")

    if not LOCAL_COT_PROMPT_PATH.is_file():
        raise FileNotFoundError(f"Missing cot_common.md at {LOCAL_COT_PROMPT_PATH}")
    cot_bytes = LOCAL_COT_PROMPT_PATH.read_bytes()
    if b"\r\n" in cot_bytes:
        cot_bytes = cot_bytes.replace(b"\r\n", b"\n")
        LOCAL_COT_PROMPT_PATH.write_bytes(cot_bytes)

    sel_cfg = json.loads(SELECTED_24_PATH.read_text(encoding="utf-8"))
    selected_tasks: List[Dict[str, Any]] = list(sel_cfg["tasks"])
    if len(selected_tasks) != 24:
        raise ValueError(f"Expected 24 selected tasks, got {len(selected_tasks)}.")

    suite_manifest = json.loads(SUITE_MANIFEST_PATH.read_text(encoding="utf-8"))
    suite_by_id = {str(t["task_id"]): t for t in suite_manifest["tasks"]}

    caps = BUDGET_PROFILES[budget_profile]
    execution_seed = 20261229

    # 1. cycle3b_design_lock.json
    design_lock = {
        "schema_version": "1.0.0",
        "experiment_id": "CYCLE_3B_BUDGET_MATCHED_SAMPLING",
        "design_profile": "STRUCTURE_VS_SAMPLING_V1",
        "target_model": "gemini-3.5-flash-lite",
        "temperature": 0.3,
        "independent_context": True,
        "tools_enabled": False,
        "sdk_auto_retry_disabled": True,
        "max_total_api_calls": 120,
        "api_failure_policy": "RECORD_SEPARATELY_NO_ZERO_SCORE_CONFLATION",
        "active_budget_profile": budget_profile,
        "fallback_budget_profile_if_8192_hard_cap": "8190",
        "budget_profiles": BUDGET_PROFILES,
        "arms": {
            ARM_G3: {
                "calls_per_task": 1,
                "total_calls": 24,
                "max_output_tokens": caps[ARM_G3],
                "prompt_relpath": "experiments/cycle3b_budget_matched_sampling/prompts/g3_structured.md",
                "prompt_sha256": _sha256_bytes(repo_g3_bytes),
            },
            ARM_COT_HIGH: {
                "calls_per_task": 1,
                "total_calls": 24,
                "max_output_tokens": caps[ARM_COT_HIGH],
                "prompt_relpath": "experiments/cycle3b_budget_matched_sampling/prompts/cot_common.md",
                "prompt_sha256": _sha256_bytes(cot_bytes),
            },
            ARM_COT_LOW: {
                "calls_per_task": 3,
                "total_calls": 72,
                "max_output_tokens": caps[ARM_COT_LOW],
                "prompt_relpath": "experiments/cycle3b_budget_matched_sampling/prompts/cot_common.md",
                "prompt_sha256": _sha256_bytes(cot_bytes),
            },
        },
        "cot_high_low_prompt_byte_identical": True,
        "task_selection_seed": int(sel_cfg["seed"]),
        "execution_seed": execution_seed,
        "total_tasks": 24,
        "non_impl_tasks": 18,
        "impl_tasks": 6,
        "primary_comparison": {
            "id": "G3_MINUS_COT_LOW_CAP_VOTE3",
            "subset": "non_implementation_18_tasks",
            "estimand": "Mean(G3_STRUCTURED_1 - COT_LOW_CAP_3_Vote3)",
        },
        "key_secondary_comparison": {
            "id": "G3_MINUS_COT_HIGH_CAP",
            "subset": "all_24_tasks",
            "estimand": "Mean(G3_STRUCTURED_1 - COT_HIGH_CAP_1)",
        },
        "bootstrap_iterations": 100000,
        "bootstrap_seed": 20261228,
    }
    design_lock_sha = _write_json_lf(MANIFESTS_DIR / "cycle3b_design_lock.json", design_lock)

    # 2. cycle3b_request_schedule.json (120 slots with within-task randomized interleaving)
    rng = random.Random(execution_seed)
    ordered_tasks = sorted(selected_tasks, key=lambda x: str(x["task_id"]))
    rng.shuffle(ordered_tasks)

    slots: List[Dict[str, Any]] = []
    slot_idx = 0
    for task_order_idx, t in enumerate(ordered_tasks):
        tid = str(t["task_id"])
        task_slots = [
            (ARM_G3, 1, caps[ARM_G3], "experiments/cycle3b_budget_matched_sampling/prompts/g3_structured.md"),
            (ARM_COT_HIGH, 1, caps[ARM_COT_HIGH], "experiments/cycle3b_budget_matched_sampling/prompts/cot_common.md"),
            (ARM_COT_LOW, 1, caps[ARM_COT_LOW], "experiments/cycle3b_budget_matched_sampling/prompts/cot_common.md"),
            (ARM_COT_LOW, 2, caps[ARM_COT_LOW], "experiments/cycle3b_budget_matched_sampling/prompts/cot_common.md"),
            (ARM_COT_LOW, 3, caps[ARM_COT_LOW], "experiments/cycle3b_budget_matched_sampling/prompts/cot_common.md"),
        ]
        rng.shuffle(task_slots)
        for arm, rep_id, max_tok, prompt_rel in task_slots:
            slot_seed = int(
                hashlib.sha256(f"{execution_seed}:{tid}:{arm}:{rep_id}".encode("utf-8")).hexdigest()[:8],
                16,
            )
            slots.append(
                {
                    "slot_idx": slot_idx,
                    "task_order_idx": task_order_idx,
                    "task_id": tid,
                    "category": t["category"],
                    "is_clean_control": bool(t["is_clean_control"]),
                    "author_source": t["author_source"],
                    "arm": arm,
                    "rep_id": rep_id,
                    "max_output_tokens": max_tok,
                    "temperature": 0.3,
                    "prompt_relpath": prompt_rel,
                    "slot_seed": slot_seed,
                }
            )
            slot_idx += 1

    schedule_core = {
        "schema_version": "1.0.0",
        "experiment_id": "CYCLE_3B_BUDGET_MATCHED_SAMPLING",
        "execution_seed": execution_seed,
        "budget_profile": budget_profile,
        "total_slots": len(slots),
        "arm_counts": {
            ARM_G3: sum(1 for s in slots if s["arm"] == ARM_G3),
            ARM_COT_HIGH: sum(1 for s in slots if s["arm"] == ARM_COT_HIGH),
            ARM_COT_LOW: sum(1 for s in slots if s["arm"] == ARM_COT_LOW),
        },
        "slots": slots,
    }
    schedule_obj = dict(schedule_core)
    schedule_obj["schedule_sha256"] = _sha256_bytes(_canonical_json_bytes(schedule_core))
    schedule_file_sha = _write_json_lf(MANIFESTS_DIR / "cycle3b_request_schedule.json", schedule_obj)

    # 3. cycle3b_predictions.json (H1..H8)
    predictions = {
        "schema_version": "1.0.0",
        "experiment_id": "CYCLE_3B_BUDGET_MATCHED_SAMPLING",
        "hypotheses": [
            {
                "id": "H1",
                "target": "Primary: G3_STRUCTURED_1 - COT_LOW_CAP_3 (Vote@3) on non-impl 18 tasks",
                "predicted_direction": "positive",
                "predicted_range_pts": [5.0, 25.0],
                "rationale": "Single structured 6-role ToT outperforms 3x short-cap CoT majority voting under matched nominal token cap.",
            },
            {
                "id": "H2",
                "target": "Key Secondary: G3_STRUCTURED_1 - COT_HIGH_CAP_1 on all 24 tasks",
                "predicted_direction": "positive",
                "predicted_range_pts": [3.0, 20.0],
                "rationale": "Explicit functional role structure outperforms unguided long-budget CoT on open-ended reasoning tasks.",
            },
            {
                "id": "H3",
                "target": "structural_discovery (6 tasks): G3_STRUCTURED_1 - COT_LOW_CAP_3 (Vote@3)",
                "predicted_direction": "strongly_positive",
                "predicted_range_pts": [10.0, 45.0],
                "rationale": "Largest structure advantage expected in structural discovery where unguided sampling fails to converge.",
            },
            {
                "id": "H4",
                "target": "lightweight_implementation::Clean (3 tasks): G3_STRUCTURED_1 vs COT_HIGH_CAP_1 / COT_LOW_CAP_3 Oracle@3",
                "predicted_direction": "zero_or_negative",
                "predicted_range_pts": [-30.0, 5.0],
                "rationale": "Exploratory negative/null boundary on clear-spec clean implementation tasks.",
            },
            {
                "id": "H5",
                "target": "COT_LOW_CAP_3 recovery rate eta on non-impl 18 tasks",
                "predicted_direction": "low_to_moderate",
                "predicted_range_ratio": [0.0, 0.35],
                "rationale": "Majority voting recovers only a minority of Oracle@3 search gain due to ABC dispersion and wrong consensus.",
            },
            {
                "id": "H6",
                "target": "COT_LOW_CAP_3 truncation rate vs COT_HIGH_CAP_1",
                "predicted_direction": "higher_or_equal",
                "predicted_range_pts": [0.0, 25.0],
                "rationale": "Tighter per-call cap (4096 vs 12288) may increase MAX_TOKENS truncations on complex tasks.",
            },
            {
                "id": "H7",
                "target": "G3_STRUCTURED_1 vs COT_LOW_CAP_3 Oracle@3 on structural_discovery (6 tasks)",
                "predicted_direction": "positive_or_parity",
                "predicted_range_pts": [-5.0, 30.0],
                "rationale": "Tests whether structure exceeds even 3-sample oracle search on structural discovery.",
            },
            {
                "id": "H8",
                "target": "Measured total output tokens: G3_STRUCTURED_1 vs COT_LOW_CAP_3 (sum of 3 calls)",
                "predicted_direction": "lower_for_G3",
                "predicted_range_ratio": [0.30, 0.85],
                "rationale": "Single G3 call uses substantially fewer realized total tokens than 3 parallel CoT calls.",
            },
        ],
    }
    predictions_sha = _write_json_lf(MANIFESTS_DIR / "cycle3b_predictions.json", predictions)

    # 4. cycle3b_execution_lock.json (seals all manifests, prompts, and 24 tasks + 24 graders)
    sealed_task_files: Dict[str, str] = {}
    for t in sorted(selected_tasks, key=lambda x: str(x["task_id"])):
        tid = str(t["task_id"])
        st = suite_by_id[tid]
        j_rel = f"datasets/suite_v2/{st['json_relpath']}"
        g_rel = f"datasets/suite_v2/{st['grader_relpath']}"
        sealed_task_files[j_rel] = _sha256_bytes((REPO_ROOT / j_rel).read_bytes())
        sealed_task_files[g_rel] = _sha256_bytes((REPO_ROOT / g_rel).read_bytes())

    exec_core = {
        "schema_version": "1.0.0",
        "experiment_id": "CYCLE_3B_BUDGET_MATCHED_SAMPLING",
        "budget_profile": budget_profile,
        "locked_files": {
            "experiments/cycle3a_structure_vs_sampling/configs/cycle3b_selected_24_tasks.json": _sha256_bytes(SELECTED_24_PATH.read_bytes()),
            "experiments/cycle3b_budget_matched_sampling/prompts/g3_structured.md": _sha256_bytes(LOCAL_G3_PROMPT_PATH.read_bytes()),
            "experiments/cycle3b_budget_matched_sampling/prompts/cot_common.md": _sha256_bytes(LOCAL_COT_PROMPT_PATH.read_bytes()),
            "prompts/g3_six_role_tot.md": _sha256_bytes(repo_g3_bytes),
            "experiments/cycle3b_budget_matched_sampling/manifests/cycle3b_design_lock.json": design_lock_sha,
            "experiments/cycle3b_budget_matched_sampling/manifests/cycle3b_request_schedule.json": schedule_file_sha,
            "experiments/cycle3b_budget_matched_sampling/manifests/cycle3b_predictions.json": predictions_sha,
        },
        "schedule_sha256": schedule_obj["schedule_sha256"],
        "sealed_24_tasks_and_graders_count": len(sealed_task_files),
        "sealed_24_tasks_and_graders": dict(sorted(sealed_task_files.items())),
    }
    exec_lock = dict(exec_core)
    exec_lock["execution_lock_sha256"] = _sha256_bytes(_canonical_json_bytes(exec_core))
    _write_json_lf(MANIFESTS_DIR / "cycle3b_execution_lock.json", exec_lock)

    return {
        "budget_profile": budget_profile,
        "total_slots": len(slots),
        "arm_counts": schedule_core["arm_counts"],
        "schedule_sha256": schedule_obj["schedule_sha256"],
        "execution_lock_sha256": exec_lock["execution_lock_sha256"],
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build Cycle 3B preregistration locks and 120-slot schedule.")
    parser.add_argument("--budget-profile", choices=("12288", "8190"), default="12288")
    args = parser.parse_args(argv)
    res = build_locks(budget_profile=args.budget_profile)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
