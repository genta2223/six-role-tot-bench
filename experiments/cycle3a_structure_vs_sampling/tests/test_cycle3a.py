"""Unit tests for STRUCTURE-vs-SAMPLING Phase 1 (CYCLE_3A_REPLAY_AND_SELECTION).

Scientific Guards:
- AST assert == 0 (uses unittest.TestCase assertions only)
- Verifies combinatorial identities, Vote@3 theoretical upper bounds, 3-term identity,
  and strict AST-level zero label leakage in scripts/stage_a_select.py.
"""

from __future__ import annotations

import ast
from itertools import combinations
from pathlib import Path
import random
import sys
import unittest

EXP_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = EXP_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import stage_a_select
import stage_b_analyze


class TestCycle3AStructureVsSampling(unittest.TestCase):
    def test_oracle_identity(self) -> None:
        """Verify O_1, O_2, O_3 match brute-force C(3,k) mean maxima and diminishing returns O_2-O_1 >= O_3-O_2."""
        rng = random.Random(20261227)
        triples = [
            (0, 0, 0),
            (100, 100, 100),
            (0, 50, 100),
            (0, 0, 100),
            (0, 100, 100),
            (17, 42, 89),
        ]
        for _ in range(500):
            triples.append((rng.randint(0, 100), rng.randint(0, 100), rng.randint(0, 100)))

        for x, y, z in triples:
            res = stage_b_analyze.compute_exact_oracle_metrics([x, y, z])
            bf_o1 = sum(max(c) for c in combinations((x, y, z), 1)) / 3.0
            bf_o2 = sum(max(c) for c in combinations((x, y, z), 2)) / 3.0
            bf_o3 = max(x, y, z)
            self.assertAlmostEqual(res["O1"], bf_o1, places=12)
            self.assertAlmostEqual(res["O2"], bf_o2, places=12)
            self.assertAlmostEqual(res["O3"], bf_o3, places=12)
            # Diminishing marginal returns of k=2 vs k=3: (O2 - O1) >= (O3 - O2)
            self.assertGreaterEqual((res["O2"] - res["O1"]) + 1e-12, (res["O3"] - res["O2"]))

    def test_vote_bounds(self) -> None:
        """Verify Vote@3 <= min(100, 1.5*M, M + 100/3) and 3-term identity residual < 1e-9."""
        rng = random.Random(20261227)
        patterns = (
            ("AAA", [1, 2, 3]),
            ("AAB_12", [1, 2]),
            ("AAB_13", [1, 3]),
            ("AAB_23", [2, 3]),
            ("ABC", [1, 2, 3]),
        )
        for _ in range(1000):
            s1, s2, s3 = rng.uniform(0.0, 100.0), rng.uniform(0.0, 100.0), rng.uniform(0.0, 100.0)
            s_g3 = rng.uniform(0.0, 100.0)
            rep_scores = {1: s1, 2: s2, 3: s3}
            oracle = stage_b_analyze.compute_exact_oracle_metrics([s1, s2, s3])
            m_val = oracle["O1"]
            o3_val = oracle["O3"]
            ub = stage_b_analyze.vote3_theoretical_upper_bound(m_val)

            for _, sel_reps in patterns:
                v3 = stage_b_analyze.compute_vote3_score(rep_scores, {"selected_reps": sel_reps})
                self.assertLessEqual(v3, ub + 1e-9)
                dec = stage_b_analyze.compute_three_term_decomposition(s_g3, m_val, o3_val, v3)
                self.assertLess(dec["identity_residual"], 1e-9)

    def test_no_label_leakage(self) -> None:
        """AST audit of scripts/stage_a_select.py: zero references to score files, graders, or forbidden modules."""
        stage_a_file = SCRIPTS_DIR / "stage_a_select.py"
        src = stage_a_file.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(stage_a_file))

        forbidden_substrings = (
            "cycle2b_scores",
            "score_int",
            "grade_",
            "grader",
            "suite_v2",
            "scoring_lock",
        )
        forbidden_modules = (
            "stage_b_analyze",
            "grade_common_v2",
            "run_cycle2b_432",
        )

        for node in ast.walk(tree):
            self.assertNotIsInstance(node, ast.Assert, msg="AST assert forbidden in stage_a_select.py")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for fm in forbidden_modules:
                        self.assertNotIn(fm, alias.name)
            elif isinstance(node, ast.ImportFrom):
                mod_name = node.module or ""
                for fm in forbidden_modules:
                    self.assertNotIn(fm, mod_name)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                low = node.value.lower()
                for bad in forbidden_substrings:
                    self.assertNotIn(bad, low, msg=f"Forbidden label/grader string '{bad}' found in stage_a_select.py")
            elif isinstance(node, ast.Name):
                low_id = node.id.lower()
                for bad in forbidden_substrings:
                    self.assertNotIn(bad, low_id, msg=f"Forbidden identifier '{bad}' found in stage_a_select.py")

    def test_ast_assert_zero_all_cycle3a_scripts(self) -> None:
        """Verify AST assert == 0 across all Python files under experiments/cycle3a_structure_vs_sampling/."""
        py_files = sorted(EXP_ROOT.rglob("*.py"))
        self.assertGreaterEqual(len(py_files), 5)
        for p in py_files:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
            asserts = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
            self.assertEqual(len(asserts), 0, msg=f"Found AST assert in {p}")


if __name__ == "__main__":
    unittest.main()
