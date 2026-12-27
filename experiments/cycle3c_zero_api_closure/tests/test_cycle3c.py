"""Unit tests for CYCLE_3C_ZERO_API_EVIDENCE_CLOSURE (AST assert == 0)."""

from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
C3B_PROD = REPO_ROOT / "experiments" / "cycle3b_budget_matched_sampling" / "results" / "production"
C3C_ROOT = REPO_ROOT / "experiments" / "cycle3c_zero_api_closure"
C3C_OUT = C3C_ROOT / "results"
C3C_PAPER = C3C_ROOT / "docs" / "PAPER_STRUCTURE_VS_SAMPLING_V1.md"


class TestCycle3CClosure(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.c3c_report = json.loads((C3C_OUT / "cycle3c_analysis_report.json").read_text(encoding="utf-8"))
        cls.c3b_report = json.loads((C3B_PROD / "cycle3b_analysis_report.json").read_text(encoding="utf-8"))
        cls.claim_freeze = json.loads((C3C_OUT / "claim_freeze_manifest.json").read_text(encoding="utf-8"))

    def test_cycle3b_lock_verification_passes(self) -> None:
        lv = self.c3c_report["lock_verification"]
        self.assertTrue(lv["verified"])
        self.assertEqual(len(lv["checks"]), 8)
        self.assertTrue(all(bool(v) for v in lv["checks"].values()))

    def test_confirmatory_immutability_within_1e9(self) -> None:
        orig_p = self.c3b_report["primary_G3_minus_COT_LOW_Vote3_non_impl_18"]
        copy_p = self.c3c_report["confirmatory_cycle3b_verbatim"]["primary_G3_minus_COT_LOW_Vote3_non_impl_18"]
        self.assertAlmostEqual(float(copy_p["mean_diff"]), float(orig_p["mean_diff"]), delta=1e-9)
        self.assertAlmostEqual(float(copy_p["bootstrap_95_ci"][0]), float(orig_p["bootstrap_95_ci"][0]), delta=1e-9)
        self.assertAlmostEqual(float(copy_p["bootstrap_95_ci"][1]), float(orig_p["bootstrap_95_ci"][1]), delta=1e-9)

        orig_s = self.c3b_report["key_secondary_G3_minus_COT_HIGH_all_24"]
        copy_s = self.c3c_report["confirmatory_cycle3b_verbatim"]["key_secondary_G3_minus_COT_HIGH_all_24"]
        self.assertAlmostEqual(float(copy_s["mean_diff"]), float(orig_s["mean_diff"]), delta=1e-9)
        self.assertAlmostEqual(float(copy_s["bootstrap_95_ci"][0]), float(orig_s["bootstrap_95_ci"][0]), delta=1e-9)
        self.assertAlmostEqual(float(copy_s["bootstrap_95_ci"][1]), float(orig_s["bootstrap_95_ci"][1]), delta=1e-9)

    def test_p0_01_decomposition_identity(self) -> None:
        p01 = self.c3c_report["exploratory_P0_01_matched_24_vs_c2b"]
        blocks = [p01["overall_24_vs_72"], p01["non_impl_18_vs_54"]] + list(p01["by_category"].values())
        for blk in blocks:
            c_minus_a = float(blk["decomp_C_minus_A"])
            b_minus_a = float(blk["decomp_B_minus_A_selection_effect"])
            c_minus_b = float(blk["decomp_C_minus_B_run_to_run_effect"])
            self.assertAlmostEqual(c_minus_a, b_minus_a + c_minus_b, delta=1e-9)
            self.assertAlmostEqual(
                c_minus_a,
                float(blk["C_c3b_matched_G3_1"]) - float(blk["A_c2b_all_G3_Single"]),
                delta=1e-9,
            )

    def test_p0_03_gain_and_required_eta_identities(self) -> None:
        req = self.c3c_report["exploratory_P0_03_paired_high_vs_low_and_eta"]["required_recovery_rate"]
        blocks = [req["non_impl_18"]] + list(req["by_category"].values())
        for blk in blocks:
            g = float(blk["search_gain_G"])
            r = float(blk["recovered_R"])
            l_val = float(blk["selection_loss_L"])
            self.assertAlmostEqual(g, r + l_val, delta=1e-9)
            self.assertAlmostEqual(g, float(blk["O3_low"]) - float(blk["M_low"]), delta=1e-9)
            if abs(g) > 1e-12:
                self.assertAlmostEqual(float(blk["observed_eta"]), r / g, delta=1e-9)
                self.assertAlmostEqual(
                    float(blk["eta_required_to_match_G3"]),
                    (float(blk["target_G3"]) - float(blk["M_low"])) / g,
                    delta=1e-9,
                )
                self.assertAlmostEqual(
                    float(blk["eta_required_to_match_COT_HIGH"]),
                    (float(blk["target_COT_HIGH"]) - float(blk["M_low"])) / g,
                    delta=1e-9,
                )

    def test_p0_02_p0_04_p0_05_invariants(self) -> None:
        p02 = self.c3c_report["exploratory_P0_02_truncation_decomposition"]
        self.assertEqual(p02["truncated_vs_non_truncated_scores"]["COT_LOW_CAP_3"]["truncated_count"], 15)
        self.assertEqual(p02["truncated_vs_non_truncated_scores"]["COT_LOW_CAP_3"]["non_truncated_count"], 57)

        p04 = self.c3c_report["exploratory_P0_04_vote_failure_decomposition"]["non_impl_18"]
        self.assertEqual(p04["AAA"] + p04["AAB"] + p04["ABC"], 18)
        self.assertEqual(p04["vote_gt_mean"] + p04["vote_lt_mean"] + p04["vote_eq_mean"], 18)

        p05 = self.c3c_report["exploratory_P0_05_resource_accounting"]
        self.assertIn("all_24", p05)
        self.assertIn("non_impl_18", p05)
        self.assertEqual(p05["all_24"]["G3_STRUCTURED_1"]["max_tokens_count"], 0)
        self.assertEqual(p05["all_24"]["COT_HIGH_CAP_1"]["max_tokens_count"], 0)
        self.assertEqual(p05["all_24"]["COT_LOW_CAP_3"]["max_tokens_count"], 15)
        self.assertEqual(p05["all_24"]["COT_LOW_CAP_3"]["n_calls"], 72)
        self.assertEqual(p05["non_impl_18"]["COT_LOW_CAP_3"]["n_calls"], 54)

    def test_claim_freeze_and_paper_lf_and_sections(self) -> None:
        self.assertGreaterEqual(len(self.claim_freeze["GREEN_allowed_claims"]), 4)
        self.assertGreaterEqual(len(self.claim_freeze["YELLOW_exploratory_hypotheses_only"]), 2)
        self.assertGreaterEqual(len(self.claim_freeze["RED_forbidden_claims"]), 4)

        raw = C3C_PAPER.read_bytes()
        self.assertNotIn(b"\r\n", raw)
        text = raw.decode("utf-8")
        for header in (
            "## 1. Abstract (English) / 日本語要旨",
            "## 2. Introduction",
            "## 3. Experimental Design",
            "## 4. Phase 1 Results",
            "## 5. Phase 2 Confirmatory Results",
            "## 6. Exploratory Mechanistic Analyses",
            "## 7. Discussion & Claim Freeze",
            "## 8. Limitations & Threats to Validity",
            "## 9. Reproducibility & Audit Trail",
            "## 10. Conclusion & Claim Boundaries",
        ):
            self.assertIn(header, text)

    def test_ast_assert_zero_in_cycle3c(self) -> None:
        py_files = sorted(C3C_ROOT.rglob("*.py"))
        self.assertGreaterEqual(len(py_files), 2)
        for p in py_files:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
            asserts = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
            self.assertEqual(len(asserts), 0, f"Found ast.Assert in {p}")


if __name__ == "__main__":
    unittest.main()
