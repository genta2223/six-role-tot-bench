"""Unit tests for scripts/generate_cycle2b_manifest.py (CYCLE_2B_INDEPENDENT_HOLDOUT / DESIGN_V1).

Scientific Guard: AST assert == 0 (unittest.TestCase methods exclusively).
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import generate_cycle2b_manifest as gen_manifest  # noqa: E402


def _make_dummy_72_tasks() -> list[dict]:
    tasks: list[dict] = []
    idx = 0
    for cat in gen_manifest.REQUIRED_CATEGORIES:
        for is_clean in (False, True):
            for src in gen_manifest.REQUIRED_AUTHOR_SOURCES:
                for k in range(1, 4):
                    idx += 1
                    tasks.append(
                        {
                            "task_id": f"C2B_T{idx:02d}",
                            "category": cat,
                            "is_clean": is_clean,
                            "author_source": src,
                            "source_family_id": f"fam_c2b_{idx:02d}",
                        }
                    )
    return tasks


class TestCycle2BManifestGenerator(unittest.TestCase):
    def test_432_unique_slots_216_paired_blocks_and_alternating_order(self) -> None:
        tasks = _make_dummy_72_tasks()
        manifest = gen_manifest.generate_cycle2b_manifest(
            tasks=tasks,
            coin_seed=20261225,
            block_seed=99887766,
        )
        self.assertEqual(manifest["experiment_id"], "CYCLE_2B_INDEPENDENT_HOLDOUT")
        self.assertEqual(manifest["task_count"], 72)
        self.assertEqual(manifest["block_count"], 216)
        self.assertEqual(manifest["slot_count"], 432)
        self.assertEqual(len(manifest["slots"]), 432)
        self.assertEqual(len(manifest["manifest_sha256"]), 64)

        slot_indices = [s["slot_idx"] for s in manifest["slots"]]
        self.assertEqual(slot_indices, list(range(1, 433)))

        # Verify all 216 paired blocks
        blocks: dict[int, list[dict]] = {}
        for slot in manifest["slots"]:
            blocks.setdefault(slot["block_idx"], []).append(slot)
        self.assertEqual(sorted(blocks.keys()), list(range(1, 217)))

        seen_task_rep: set[tuple[str, int]] = set()
        seen_task_rep_group: set[tuple[str, int, str]] = set()
        for blk_idx, pair in blocks.items():
            self.assertEqual(len(pair), 2, msg=f"Block {blk_idx} does not have 2 slots.")
            s0, s1 = pair[0], pair[1]
            self.assertEqual(s0["task_id"], s1["task_id"])
            self.assertEqual(s0["rep"], s1["rep"])
            self.assertEqual(s0["task_coin_z"], s1["task_coin_z"])
            self.assertEqual({s0["group"], s1["group"]}, {gen_manifest.GROUP_G3, gen_manifest.GROUP_G5})

            # Strict alternating lead order based on Z_i and rep
            z = s0["task_coin_z"]
            rep = s0["rep"]
            if z == 0:
                expected_order = (
                    (gen_manifest.GROUP_G3, gen_manifest.GROUP_G5)
                    if rep in (1, 3)
                    else (gen_manifest.GROUP_G5, gen_manifest.GROUP_G3)
                )
            else:
                expected_order = (
                    (gen_manifest.GROUP_G5, gen_manifest.GROUP_G3)
                    if rep in (1, 3)
                    else (gen_manifest.GROUP_G3, gen_manifest.GROUP_G5)
                )
            self.assertEqual((s0["group"], s1["group"]), expected_order)
            seen_task_rep.add((s0["task_id"], rep))
            seen_task_rep_group.add((s0["task_id"], rep, s0["group"]))
            seen_task_rep_group.add((s1["task_id"], rep, s1["group"]))

            # Multi-model schema defaults
            for s in pair:
                self.assertEqual(s["backend"], "gemini")
                self.assertEqual(s["model_id"], "gemini-3.5-flash-lite")
                self.assertEqual(s["max_output_tokens"], 8192)
                self.assertEqual(s["temperature"], 0.3)
                self.assertEqual(s["max_attempts"], 3)

        self.assertEqual(len(seen_task_rep), 216)
        self.assertEqual(len(seen_task_rep_group), 432)

    def test_determinism_same_seed_and_variation_different_seed(self) -> None:
        tasks = _make_dummy_72_tasks()
        m1 = gen_manifest.generate_cycle2b_manifest(tasks, coin_seed=101, block_seed=202)
        m2 = gen_manifest.generate_cycle2b_manifest(tasks, coin_seed=101, block_seed=202)
        self.assertEqual(m1["manifest_sha256"], m2["manifest_sha256"])
        self.assertEqual(m1["slots"], m2["slots"])

        m_diff_coin = gen_manifest.generate_cycle2b_manifest(tasks, coin_seed=102, block_seed=202)
        self.assertNotEqual(m1["task_coins"], m_diff_coin["task_coins"])
        self.assertNotEqual(m1["manifest_sha256"], m_diff_coin["manifest_sha256"])

        m_diff_block = gen_manifest.generate_cycle2b_manifest(tasks, coin_seed=101, block_seed=203)
        self.assertEqual(m1["task_coins"], m_diff_block["task_coins"])
        self.assertNotEqual(
            [(s["task_id"], s["rep"]) for s in m1["slots"]],
            [(s["task_id"], s["rep"]) for s in m_diff_block["slots"]],
        )

    def test_imbalanced_cells_and_duplicates_raise_value_error(self) -> None:
        tasks = _make_dummy_72_tasks()

        # Cell imbalance (flip one Trap to Clean -> cell has 4 and 2 instead of 3 and 3)
        imbalanced = copy.deepcopy(tasks)
        imbalanced[0]["is_clean"] = True
        with self.assertRaises(ValueError):
            gen_manifest.generate_cycle2b_manifest(imbalanced, coin_seed=1, block_seed=2)

        # Duplicate source_family_id
        dup_fam = copy.deepcopy(tasks)
        dup_fam[1]["source_family_id"] = dup_fam[0]["source_family_id"]
        with self.assertRaises(ValueError):
            gen_manifest.generate_cycle2b_manifest(dup_fam, coin_seed=1, block_seed=2)

        # Wrong task count (71)
        with self.assertRaises(ValueError):
            gen_manifest.generate_cycle2b_manifest(tasks[:-1], coin_seed=1, block_seed=2)

    def test_cli_generates_openai_compat_manifest(self) -> None:
        tasks = _make_dummy_72_tasks()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tasks_path = root / "tasks_72.json"
            out_path = root / "manifest_432.json"
            tasks_path.write_bytes((json.dumps({"tasks": tasks}, indent=2) + "\n").encode("utf-8"))
            proc = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "scripts" / "generate_cycle2b_manifest.py"),
                    "--tasks-json", str(tasks_path),
                    "--out", str(out_path),
                    "--coin-seed", "42",
                    "--block-seed", "84",
                    "--backend", "openai_compat",
                    "--model-id", "qwen2.5-32b-instruct",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue(out_path.is_file())
            loaded = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["slot_count"], 432)
            self.assertEqual(loaded["backend"], "openai_compat")
            self.assertEqual(loaded["model_id"], "qwen2.5-32b-instruct")


if __name__ == "__main__":
    unittest.main()
