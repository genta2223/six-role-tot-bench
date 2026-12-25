"""Unit tests for scripts/dp_exact_test.py (CYCLE_2B_INDEPENDENT_HOLDOUT / DESIGN_V1).

Covers all 12 mandatory exact integer DP randomization test verifications, plus
stratified Satterthwaite CI, stratified bootstrap CI, and LOO suites.

Scientific Guard: AST assert == 0 (unittest.TestCase methods exclusively).
"""

from __future__ import annotations

from fractions import Fraction
import itertools
import math
import random
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import dp_exact_test  # noqa: E402


class TestExactSignFlipIntegerDP(unittest.TestCase):
    def test_01_all_zero_diffs_p_equals_one(self) -> None:
        res = dp_exact_test.exact_sign_flip_integer([0, 0, 0, 0, 0])
        self.assertEqual(res["p_fraction"], Fraction(1, 1))
        self.assertEqual(res["numerator"], 32)
        self.assertEqual(res["denominator"], 32)
        self.assertFalse(res["reject_alpha_005"])

    def test_02_single_nonzero_task_p_equals_one(self) -> None:
        res = dp_exact_test.exact_sign_flip_integer([150])
        self.assertEqual(res["p_fraction"], Fraction(1, 1))
        self.assertEqual(res["numerator"], 2)
        self.assertEqual(res["denominator"], 2)
        self.assertFalse(res["reject_alpha_005"])

    def test_03_two_nonzero_same_direction_p_equals_half(self) -> None:
        res = dp_exact_test.exact_sign_flip_integer([40, 80])
        self.assertEqual(res["p_fraction"], Fraction(1, 2))
        self.assertEqual(res["numerator"], 2)
        self.assertEqual(res["denominator"], 4)
        self.assertFalse(res["reject_alpha_005"])

    def test_04_all_nonzero_same_direction_k6(self) -> None:
        res = dp_exact_test.exact_sign_flip_integer([10, 20, 30, 40, 50, 60])
        self.assertEqual(res["p_fraction"], Fraction(2, 64))
        self.assertEqual(res["numerator"], 2)
        self.assertEqual(res["denominator"], 64)
        self.assertTrue(res["reject_alpha_005"])

    def test_05_full_sign_flip_invariance(self) -> None:
        diffs = [12, -35, 77, 104, -18, 200, -5, 63]
        flipped = [-d for d in diffs]
        r1 = dp_exact_test.exact_sign_flip_integer(diffs)
        r2 = dp_exact_test.exact_sign_flip_integer(flipped)
        self.assertEqual(r1["numerator"], r2["numerator"])
        self.assertEqual(r1["denominator"], r2["denominator"])
        self.assertEqual(r1["p_fraction"], r2["p_fraction"])

    def test_06_task_order_shuffle_invariance(self) -> None:
        diffs = [25, -10, 90, 0, -45, 130, 15, -60, 44, 19]
        shuffled = list(diffs)
        random.Random(12345).shuffle(shuffled)
        r1 = dp_exact_test.exact_sign_flip_integer(diffs)
        r2 = dp_exact_test.exact_sign_flip_integer(shuffled)
        self.assertEqual(r1["numerator"], r2["numerator"])
        self.assertEqual(r1["denominator"], r2["denominator"])
        self.assertEqual(r1["p_fraction"], r2["p_fraction"])

    def test_07_adding_zero_diff_tasks_preserves_p(self) -> None:
        base = [50, -20, 80, 30, -10, 40]
        extended = base + [0, 0, 0, 0]
        r1 = dp_exact_test.exact_sign_flip_integer(base)
        r2 = dp_exact_test.exact_sign_flip_integer(extended)
        self.assertEqual(r1["p_fraction"], r2["p_fraction"])
        self.assertEqual(r2["numerator"], r1["numerator"] * (1 << 4))
        self.assertEqual(r2["denominator"], r1["denominator"] * (1 << 4))

    def test_08_exact_match_vs_brute_force_k10(self) -> None:
        diffs = [17, -23, 41, 0, 88, -12, 35, -9, 64, 27]
        dp_res = dp_exact_test.exact_sign_flip_integer(diffs)

        obs = abs(sum(diffs))
        bf_num = 0
        bf_den = 0
        for signs in itertools.product((-1, 1), repeat=len(diffs)):
            bf_den += 1
            if abs(sum(s * d for s, d in zip(signs, diffs))) >= obs:
                bf_num += 1

        self.assertEqual(dp_res["numerator"], bf_num)
        self.assertEqual(dp_res["denominator"], bf_den)
        self.assertEqual(dp_res["p_fraction"], Fraction(bf_num, bf_den))

    def test_09_72_tasks_max_int_and_mixed_no_overflow(self) -> None:
        max_diffs = [300] * 72
        res_max = dp_exact_test.exact_sign_flip_integer(max_diffs)
        self.assertEqual(res_max["denominator"], 1 << 72)
        self.assertEqual(res_max["numerator"], 2)
        self.assertEqual(res_max["observed_abs_sum"], 21600)
        self.assertTrue(math.isclose(res_max["mean_delta"], 1.0, rel_tol=0.0, abs_tol=1e-12))
        self.assertTrue(res_max["reject_alpha_005"])

        rng = random.Random(20261225)
        mixed = [rng.randint(-300, 300) for _ in range(72)]
        res_mix = dp_exact_test.exact_sign_flip_integer(mixed)
        self.assertEqual(res_mix["denominator"], 1 << 72)
        self.assertGreaterEqual(res_mix["numerator"], 2)
        self.assertLessEqual(res_mix["numerator"], 1 << 72)

    def test_10_ties_included_with_greater_or_equal(self) -> None:
        # diffs = [10, 10, -10] -> sum = 10, |sum| = 10
        # All 8 sign combos produce sums in {-30, -10, -10, -10, 10, 10, 10, 30}, ALL have |s| >= 10!
        res = dp_exact_test.exact_sign_flip_integer([10, 10, -10])
        self.assertEqual(res["observed_abs_sum"], 10)
        self.assertEqual(res["numerator"], 8)
        self.assertEqual(res["denominator"], 8)
        self.assertEqual(res["p_fraction"], Fraction(1, 1))

    def test_11_invalid_inputs_raise_value_error(self) -> None:
        bad_inputs = [
            [],
            [None],
            [1.5],
            [True],
            [False],
            [301],
            [-301],
            [10, "20"],
        ]
        for bad in bad_inputs:
            with self.subTest(bad_input=bad):
                with self.assertRaises(ValueError):
                    dp_exact_test.exact_sign_flip_integer(bad)  # type: ignore[arg-type]

    def test_12_exact_alpha_boundary_and_satterthwaite_not_estimable(self) -> None:
        # K=5 all positive -> numerator=2, denominator=32 -> 20*2=40 > 32 -> False (p=0.0625)
        res_k5 = dp_exact_test.exact_sign_flip_integer([10] * 5)
        self.assertEqual(res_k5["numerator"], 2)
        self.assertEqual(res_k5["denominator"], 32)
        self.assertFalse(res_k5["reject_alpha_005"])

        # K=6 all positive -> numerator=2, denominator=64 -> 20*2=40 <= 64 -> True (p=0.03125)
        res_k6 = dp_exact_test.exact_sign_flip_integer([10] * 6)
        self.assertEqual(res_k6["numerator"], 2)
        self.assertEqual(res_k6["denominator"], 64)
        self.assertTrue(res_k6["reject_alpha_005"])

        # Zero variance across all 8 strata -> NOT_ESTIMABLE (no zero-filling!)
        zero_var_strata = {f"S{h}": [0.10] * 9 for h in range(1, 9)}
        ci_zero = dp_exact_test.stratified_satterthwaite_ci(zero_var_strata)
        self.assertEqual(ci_zero["status"], "NOT_ESTIMABLE")
        self.assertIsNone(ci_zero["df"])
        self.assertIsNone(ci_zero["ci_lower"])
        self.assertIsNone(ci_zero["ci_upper"])

        # Non-zero variance across 8 strata -> valid Satterthwaite CI & bootstrap CI
        rng = random.Random(20261225)
        ok_strata = {f"S{h}": [0.15 + rng.uniform(-0.08, 0.08) for _ in range(9)] for h in range(1, 9)}
        ci_ok = dp_exact_test.stratified_satterthwaite_ci(ok_strata)
        self.assertEqual(ci_ok["status"], "OK")
        self.assertGreater(ci_ok["df"], 0.0)
        self.assertLess(ci_ok["ci_lower"], ci_ok["delta"])
        self.assertGreater(ci_ok["ci_upper"], ci_ok["delta"])

        boot_1 = dp_exact_test.stratified_bootstrap_ci(ok_strata, n_boot=500, seed=20261225)
        boot_2 = dp_exact_test.stratified_bootstrap_ci(ok_strata, n_boot=500, seed=20261225)
        self.assertEqual(boot_1, boot_2)
        self.assertLess(boot_1["ci_lower"], boot_1["ci_upper"])

    def test_13_leave_one_out_suites_loto_loco_loso_stratum(self) -> None:
        categories = ("empirical_anatomy", "logic_trap", "structural_discovery", "lightweight_implementation")
        sources = ("Source A", "Source B", "Source C")
        records = []
        idx = 0
        for cat in categories:
            for is_clean in (False, True):
                for src in sources:
                    for k in range(3):
                        idx += 1
                        records.append(
                            {
                                "task_id": f"C2B_{idx:02d}",
                                "category": cat,
                                "is_clean": is_clean,
                                "author_source": src,
                                "delta": 0.10 + (0.05 if not is_clean else -0.02) + (k * 0.01),
                            }
                        )
        loo = dp_exact_test.compute_leave_one_out_suites(records)
        self.assertEqual(loo["n_tasks"], 72)
        self.assertEqual(loo["LOTO"]["count"], 72)
        self.assertEqual(loo["LOCO"]["count"], 4)
        self.assertEqual(loo["LOSO"]["count"], 3)
        self.assertEqual(loo["Leave_One_Stratum_Out"]["count"], 8)
        self.assertEqual(loo["LOTO"]["by_excluded"]["C2B_01"]["remaining_tasks"], 71)
        self.assertEqual(loo["LOCO"]["by_excluded"]["empirical_anatomy"]["remaining_tasks"], 54)
        self.assertEqual(loo["LOSO"]["by_excluded"]["Source A"]["remaining_tasks"], 48)
        self.assertEqual(loo["Leave_One_Stratum_Out"]["by_excluded"]["empirical_anatomy::Trap"]["remaining_tasks"], 63)


if __name__ == "__main__":
    unittest.main()
