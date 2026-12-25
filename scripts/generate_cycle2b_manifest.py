#!/usr/bin/env python3
"""Deterministic 432-slot execution manifest generator for CYCLE_2B_INDEPENDENT_HOLDOUT (DESIGN_V1).

Generates:
- 72 independent fair coins Z_i in {0, 1} (strictly NO stratum or global balance forcing)
- 216 paired blocks (task_id, rep in 1..3) with alternating G3/G5 lead order determined by Z_i:
    Z_i == 0: rep1=(G3, G5), rep2=(G5, G3), rep3=(G3, G5)
    Z_i == 1: rep1=(G5, G3), rep2=(G3, G5), rep3=(G5, G3)
- Independent block-order shuffle using block_seed -> 432 ordered execution slots (slot_idx = 1..432)
- Multi-model compatible schema (backend='gemini' | 'openai_compat', model_id, max_output_tokens=8192,
  temperature=0.3, max_attempts=3) + canonical manifest_sha256.

Scientific Guards:
- AST assert == 0
- Pure Python standard library only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


EXPERIMENT_ID = "CYCLE_2B_INDEPENDENT_HOLDOUT"
DESIGN_VERSION = "DESIGN_V1"

REQUIRED_CATEGORIES: Tuple[str, ...] = (
    "empirical_anatomy",
    "logic_trap",
    "structural_discovery",
    "lightweight_implementation",
)
REQUIRED_AUTHOR_SOURCES: Tuple[str, ...] = ("Source A", "Source B", "Source C")
EXPECTED_TASKS_PER_CELL = 3
EXPECTED_TOTAL_TASKS = 72
EXPECTED_REPS = 3
GROUP_G3 = "G3_six_role_tot"
GROUP_G5 = "G5_role_free_tot"


def validate_72_task_metadata(tasks: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Validate strict 72-task orthogonal 24-cell structure (4 categories x 2 Clean/Trap x 3 sources x 3 tasks)."""
    if not isinstance(tasks, Sequence) or isinstance(tasks, (str, bytes)):
        raise ValueError("tasks must be a sequence of task metadata mappings.")
    if len(tasks) != EXPECTED_TOTAL_TASKS:
        raise ValueError(f"Expected exactly {EXPECTED_TOTAL_TASKS} tasks, got {len(tasks)}.")

    seen_task_ids: set[str] = set()
    seen_family_ids: set[str] = set()
    cell_counts: Dict[Tuple[str, bool, str], int] = {
        (cat, is_clean, src): 0
        for cat in REQUIRED_CATEGORIES
        for is_clean in (False, True)
        for src in REQUIRED_AUTHOR_SOURCES
    }

    normalized: List[Dict[str, Any]] = []
    for idx, task in enumerate(tasks):
        if not isinstance(task, Mapping):
            raise ValueError(f"Task at index {idx} must be a mapping.")
        tid = task.get("task_id")
        if not isinstance(tid, str) or not tid.strip():
            raise ValueError(f"Task at index {idx} missing non-empty string 'task_id'.")
        tid = tid.strip()
        if tid in seen_task_ids:
            raise ValueError(f"Duplicate task_id detected: '{tid}'.")
        seen_task_ids.add(tid)

        fam_id = task.get("source_family_id")
        if not isinstance(fam_id, str) or not fam_id.strip():
            raise ValueError(f"Task '{tid}' missing non-empty string 'source_family_id'.")
        fam_id = fam_id.strip()
        if fam_id in seen_family_ids:
            raise ValueError(f"Duplicate source_family_id detected: '{fam_id}' (task '{tid}').")
        seen_family_ids.add(fam_id)

        cat = task.get("category")
        if cat not in REQUIRED_CATEGORIES:
            raise ValueError(f"Task '{tid}' has invalid category: {cat!r}.")

        is_clean = task.get("is_clean")
        if not isinstance(is_clean, bool):
            raise ValueError(f"Task '{tid}' missing boolean 'is_clean'.")

        src = task.get("author_source")
        if src not in REQUIRED_AUTHOR_SOURCES:
            raise ValueError(f"Task '{tid}' has invalid author_source: {src!r}.")

        cell_counts[(cat, is_clean, src)] += 1
        normalized.append(
            {
                "task_id": tid,
                "category": cat,
                "is_clean": is_clean,
                "author_source": src,
                "source_family_id": fam_id,
            }
        )

    imbalanced = [
        f"{cell}={cnt}" for cell, cnt in sorted(cell_counts.items()) if cnt != EXPECTED_TASKS_PER_CELL
    ]
    if imbalanced:
        raise ValueError(
            f"Orthogonal 24-cell balance violated (expected {EXPECTED_TASKS_PER_CELL} per cell): {', '.join(imbalanced[:8])}"
        )

    normalized.sort(key=lambda item: item["task_id"])
    return normalized


def _pair_order_for_rep(task_coin_z: int, rep: int) -> Tuple[str, str]:
    """Return alternating (first_group, second_group) for rep in {1, 2, 3} given fair coin Z_i in {0, 1}."""
    if task_coin_z not in (0, 1):
        raise ValueError(f"task_coin_z must be 0 or 1, got {task_coin_z!r}.")
    if rep not in (1, 2, 3):
        raise ValueError(f"rep must be 1, 2, or 3, got {rep!r}.")
    # Z_i == 0: rep1=(G3,G5), rep2=(G5,G3), rep3=(G3,G5)
    # Z_i == 1: rep1=(G5,G3), rep2=(G3,G5), rep3=(G5,G3)
    g3_first = ((task_coin_z == 0) and (rep in (1, 3))) or ((task_coin_z == 1) and (rep == 2))
    return (GROUP_G3, GROUP_G5) if g3_first else (GROUP_G5, GROUP_G3)


def generate_cycle2b_manifest(
    tasks: Sequence[Mapping[str, Any]],
    coin_seed: int,
    block_seed: int,
    backend: str = "gemini",
    model_id: str = "gemini-3.5-flash-lite",
    max_output_tokens: int = 8192,
    temperature: float = 0.3,
    max_attempts: int = 3,
    experiment_id: str = EXPERIMENT_ID,
) -> Dict[str, Any]:
    """Generate deterministic 432-slot / 216-block Cycle 2B execution manifest with SHA-256."""
    if type(coin_seed) is not int or type(block_seed) is not int:
        raise ValueError("coin_seed and block_seed must be integers.")
    if backend not in ("gemini", "openai_compat"):
        raise ValueError(f"Unsupported backend: {backend!r} (must be 'gemini' or 'openai_compat').")
    if not isinstance(model_id, str) or not model_id.strip():
        raise ValueError("model_id must be a non-empty string.")
    if type(max_output_tokens) is not int or max_output_tokens <= 0:
        raise ValueError("max_output_tokens must be a positive int.")
    if type(max_attempts) is not int or max_attempts < 1:
        raise ValueError("max_attempts must be an int >= 1.")

    validated_tasks = validate_72_task_metadata(tasks)

    # Independent fair coin per task (strictly NO forced balancing)
    coin_rng = random.Random(coin_seed)
    task_coins: Dict[str, int] = {}
    blocks: List[Dict[str, Any]] = []
    for task in validated_tasks:
        z_i = coin_rng.randint(0, 1)
        task_coins[task["task_id"]] = z_i
        for rep in (1, 2, 3):
            blocks.append(
                {
                    "task": task,
                    "rep": rep,
                    "task_coin_z": z_i,
                    "group_order": _pair_order_for_rep(z_i, rep),
                }
            )

    # Independent shuffle of all 216 paired blocks
    block_rng = random.Random(block_seed)
    block_rng.shuffle(blocks)

    slots: List[Dict[str, Any]] = []
    slot_idx = 0
    for block_idx, blk in enumerate(blocks, start=1):
        task = blk["task"]
        rep = blk["rep"]
        z_i = blk["task_coin_z"]
        for grp in blk["group_order"]:
            slot_idx += 1
            slots.append(
                {
                    "experiment_id": experiment_id,
                    "slot_idx": slot_idx,
                    "block_idx": block_idx,
                    "task_id": task["task_id"],
                    "category": task["category"],
                    "is_clean": task["is_clean"],
                    "author_source": task["author_source"],
                    "source_family_id": task["source_family_id"],
                    "rep": rep,
                    "group": grp,
                    "task_coin_z": z_i,
                    "backend": backend,
                    "model_id": model_id,
                    "max_output_tokens": max_output_tokens,
                    "temperature": float(temperature),
                    "max_attempts": max_attempts,
                }
            )

    manifest_core = {
        "schema_version": "1.0.0",
        "experiment_id": experiment_id,
        "design_version": DESIGN_VERSION,
        "coin_seed": coin_seed,
        "block_seed": block_seed,
        "backend": backend,
        "model_id": model_id,
        "max_output_tokens": max_output_tokens,
        "temperature": float(temperature),
        "max_attempts": max_attempts,
        "task_count": len(validated_tasks),
        "block_count": len(blocks),
        "slot_count": len(slots),
        "task_coins": task_coins,
        "slots": slots,
    }
    canonical_bytes = json.dumps(manifest_core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    manifest_sha256 = hashlib.sha256(canonical_bytes).hexdigest()

    manifest = dict(manifest_core)
    manifest["manifest_sha256"] = manifest_sha256
    return manifest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate deterministic 432-slot execution manifest for CYCLE_2B_INDEPENDENT_HOLDOUT."
    )
    parser.add_argument("--tasks-json", type=Path, required=True, help="Path to 72-task metadata JSON.")
    parser.add_argument("--out", type=Path, required=True, help="Output manifest JSON path (LF UTF-8).")
    parser.add_argument("--coin-seed", type=int, required=True, help="RNG seed for 72 independent fair coins.")
    parser.add_argument("--block-seed", type=int, required=True, help="Independent RNG seed for 216-block shuffle.")
    parser.add_argument(
        "--backend",
        choices=("gemini", "openai_compat"),
        default="gemini",
        help="Execution backend identifier (default: gemini).",
    )
    parser.add_argument(
        "--model-id",
        default="gemini-3.5-flash-lite",
        help="Target model identifier (default: gemini-3.5-flash-lite).",
    )
    parser.add_argument("--max-output-tokens", type=int, default=8192, help="Nominal max_output_tokens (default: 8192).")
    parser.add_argument("--temperature", type=float, default=0.3, help="Sampling temperature (default: 0.3).")
    parser.add_argument("--max-attempts", type=int, default=3, help="Max API retry attempts (default: 3).")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    payload = json.loads(args.tasks_json.read_text(encoding="utf-8"))
    tasks = payload["tasks"] if isinstance(payload, Mapping) and "tasks" in payload else payload
    manifest = generate_cycle2b_manifest(
        tasks=tasks,
        coin_seed=args.coin_seed,
        block_seed=args.block_seed,
        backend=args.backend,
        model_id=args.model_id,
        max_output_tokens=args.max_output_tokens,
        temperature=args.temperature,
        max_attempts=args.max_attempts,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes((json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    print(
        json.dumps(
            {
                "generated": True,
                "experiment_id": manifest["experiment_id"],
                "task_count": manifest["task_count"],
                "block_count": manifest["block_count"],
                "slot_count": manifest["slot_count"],
                "manifest_sha256": manifest["manifest_sha256"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
