#!/usr/bin/env python3
"""Task 2: Score-blind stratified selection of 24 tasks for Cycle 3B (seed = 20261227).

Selects strictly from datasets/suite_v2/suite_v2_sealed_manifest.json metadata ONLY
(NEVER reads scores or generations):
- 4 categories x 2 attributes (Trap / Clean) = 8 cells
- Within each cell, selects strictly 1 task from each of source_a, source_b, source_c (1:1:1)
- Total: 24 tasks (6 per category, 12 Trap / 12 Clean, 8 per author_source).

Scientific Guards:
- AST assert == 0
- Pure metadata selection; zero outcome leakage
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import random
from typing import Any, Dict, List, Tuple


EXP_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = EXP_ROOT.parent.parent

MANIFEST_PATH = REPO_ROOT / "datasets" / "suite_v2" / "suite_v2_sealed_manifest.json"
OUT_CONFIG_PATH = EXP_ROOT / "configs" / "cycle3b_selected_24_tasks.json"
SELECTION_SEED = 20261227

CATEGORIES = (
    "empirical_anatomy",
    "lightweight_implementation",
    "logic_trap",
    "structural_discovery",
)
SOURCES = ("source_a", "source_b", "source_c")


def select_24_tasks(seed: int = SELECTION_SEED) -> Dict[str, Any]:
    manifest_bytes = MANIFEST_PATH.read_bytes()
    manifest_sha256 = hashlib.sha256(manifest_bytes).hexdigest()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    tasks = list(manifest["tasks"])
    if len(tasks) != 72:
        raise ValueError(f"Expected 72 tasks in manifest, got {len(tasks)}.")

    cells: Dict[Tuple[str, bool, str], List[Dict[str, Any]]] = {}
    for t in tasks:
        key = (str(t["category"]), bool(t["is_clean_control"]), str(t["author_source"]))
        cells.setdefault(key, []).append(t)

    rng = random.Random(seed)
    selected: List[Dict[str, Any]] = []
    for cat in CATEGORIES:
        for is_clean in (False, True):
            for src in SOURCES:
                pool = sorted(cells.get((cat, is_clean, src), []), key=lambda x: str(x["task_id"]))
                if len(pool) != 3:
                    raise ValueError(
                        f"Expected 3 candidate tasks in cell ({cat}, is_clean={is_clean}, {src}), got {len(pool)}."
                    )
                chosen = rng.choice(pool)
                selected.append(
                    {
                        "task_id": chosen["task_id"],
                        "category": chosen["category"],
                        "is_clean_control": bool(chosen["is_clean_control"]),
                        "author_source": chosen["author_source"],
                        "json_relpath": chosen["json_relpath"],
                    }
                )

    if len(selected) != 24:
        raise ValueError(f"Expected 24 selected tasks, got {len(selected)}.")

    payload = {
        "schema_version": "1.0.0",
        "selection_policy": "SCORE_BLIND_STRATIFIED_1_1_1_PER_CELL",
        "seed": seed,
        "source_manifest_relpath": "datasets/suite_v2/suite_v2_sealed_manifest.json",
        "source_manifest_sha256": manifest_sha256,
        "total_selected": len(selected),
        "balance_summary": {
            "by_category": {c: sum(1 for x in selected if x["category"] == c) for c in CATEGORIES},
            "by_attribute": {
                "Trap": sum(1 for x in selected if not x["is_clean_control"]),
                "Clean": sum(1 for x in selected if x["is_clean_control"]),
            },
            "by_author_source": {s: sum(1 for x in selected if x["author_source"] == s) for s in SOURCES},
        },
        "selected_task_ids": [x["task_id"] for x in selected],
        "tasks": selected,
    }

    OUT_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_CONFIG_PATH.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return payload


def main() -> int:
    res = select_24_tasks(SELECTION_SEED)
    print(
        json.dumps(
            {
                "selected": res["total_selected"],
                "seed": res["seed"],
                "balance_summary": res["balance_summary"],
                "selected_task_ids": res["selected_task_ids"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
