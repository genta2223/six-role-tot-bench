"""Unit tests for FRONTIER_MATH_48 Gate A Design Lock (AST assert == 0)."""

from __future__ import annotations

import ast
import importlib.util
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FM48_ROOT = Path(__file__).resolve().parents[1]
PREREG_JSON_PATH = FM48_ROOT / "preregistration" / "FM48_FRONTIER_HEADROOM_PREREG_V1.json"
TEMPLATES_PATH = FM48_ROOT / "prompts" / "arm_templates.json"
STATS_PATH = FM48_ROOT / "analysis" / "fm48_stats.py"
VALIDATOR_PATH = FM48_ROOT / "scripts" / "fm48_validator.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to load {name} from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestFM48GateA(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.stats = _load_module("fm48_stats", STATS_PATH)
        cls.validator = _load_module("fm48_validator", VALIDATOR_PATH)
        cls.prereg = json.loads(PREREG_JSON_PATH.read_text(encoding="utf-8"))
        cls.templates = json.loads(TEMPLATES_PATH.read_text(encoding="utf-8"))

    def test_preregistration_keys_and_orthogonal_counts(self) -> None:
        self.assertEqual(self.prereg["suite_id"], "FRONTIER_MATH_48")
        self.assertEqual(self.prereg["prereg_id"], "FM48_FRONTIER_HEADROOM_PREREG_V1")
        self.assertEqual(self.prereg["primary_model"], "gemini-4-helium")
        self.assertEqual(self.prereg["comparison_model"], "gemini-3.5-flash")
        td = self.prereg["task_design"]
        self.assertEqual(td["n_calibration_tasks"], 24)
        self.assertEqual(td["n_primary_tasks"], 48)
        self.assertEqual(td["n_reserve_tasks"], 16)
        self.assertEqual(sum(td["primary_design"]["author_sources"].values()), 48)
        self.assertEqual(sum(self.prereg["scoring"]["rubric_breakdown"].values()), 100)
        self.assertEqual(self.prereg["planned_api_calls"]["menu_c_minimum_recommended"]["total"], 168)
        self.assertEqual(self.prereg["planned_api_calls"]["menu_d_full_recommended"]["total"], 264)
        self.assertEqual(len(self.prereg["predictions"]), 6)

    def test_arm_templates_parity_and_g5_forbidden_terms_zero(self) -> None:
        arms = self.templates["arms"]
        self.assertEqual(
            set(arms.keys()),
            {"G0_LONG_COT", "G3_SIX_ROLE_TOT", "G5_ROLE_FREE_MATCHED"},
        )
        suffix = self.templates["common_output_suffix"]
        self.assertIn("<<<FINAL_SUBMISSION>>>", suffix)
        self.assertIn("<<<END_FINAL_SUBMISSION>>>", suffix)
        for arm_id, cfg in arms.items():
            self.assertIn("{{COMMON_OUTPUT_SUFFIX}}", cfg["template"], f"Missing suffix placeholder in {arm_id}")
        g5_tpl = arms["G5_ROLE_FREE_MATCHED"]["template"]
        for forbidden in ("Expert", "助手", "アインシュタイン", "ディラック", "フォン・ノイマン", "6役割", "6人", "Turn 1"):
            self.assertNotIn(forbidden, g5_tpl)
        self.assertEqual(self.validator.validate_arm_templates(self.templates), [])

    def test_paired_t_and_tost_known_values(self) -> None:
        # Known sample: diffs = [10, 12, 14, 16, 18] -> mean=14, sd=sqrt(10), se=sqrt(2), t=14/sqrt(2)=9.899495, df=4
        diffs = [10.0, 12.0, 14.0, 16.0, 18.0]
        res = self.stats.paired_t_test_and_ci(diffs, alpha=0.05)
        self.assertEqual(res["n"], 5)
        self.assertEqual(res["df"], 4)
        self.assertAlmostEqual(res["mean_diff"], 14.0, places=9)
        self.assertAlmostEqual(res["se"], math.sqrt(2.0), places=9)
        self.assertAlmostEqual(res["t_stat"], 14.0 / math.sqrt(2.0), places=6)
        self.assertLess(res["p_value"], 0.001)
        self.assertAlmostEqual(res["t_crit"], 2.776445105, places=5)

        # TOST should NOT show equivalence for mean=14 with margin=5
        tost_no = self.stats.tost_equivalence(diffs, margin=5.0, alpha=0.05)
        self.assertFalse(tost_no["equivalent"])

        # Tight null sample around 0 -> TOST MUST show equivalence within [-5, +5]
        null_diffs = [-1.0, 0.5, -0.5, 1.0, 0.0, -0.8, 0.8, 0.2, -0.2, 0.0]
        tost_yes = self.stats.tost_equivalence(null_diffs, margin=5.0, alpha=0.05)
        self.assertTrue(tost_yes["equivalent"])
        self.assertLess(tost_yes["tost_p"], 0.001)
        self.assertGreater(tost_yes["ci90"][0], -5.0)
        self.assertLess(tost_yes["ci90"][1], 5.0)

    def test_welch_holm_and_mc_sign_flip_reproducibility(self) -> None:
        w = self.stats.welch_t_test([20.0, 22.0, 24.0, 26.0], [2.0, 4.0, 6.0, 8.0])
        self.assertAlmostEqual(w["mean_diff"], 18.0, places=9)
        self.assertLess(w["p_value"], 0.001)

        # Holm-Bonferroni known ordering: [0.01, 0.04, 0.03, 0.20] -> [0.04, 0.08, 0.09, 0.20]
        adj = self.stats.holm_bonferroni([0.01, 0.04, 0.03, 0.20])
        self.assertAlmostEqual(adj[0], 0.04, places=9)
        self.assertAlmostEqual(adj[2], 0.09, places=9)
        self.assertAlmostEqual(adj[1], 0.09, places=9)
        self.assertAlmostEqual(adj[3], 0.20, places=9)

        # Fixed-seed Monte Carlo sign flip reproducibility
        sample = [5.0, 7.0, 9.0, 11.0, 13.0, 15.0]
        mc1 = self.stats.mc_sign_flip_test(sample, n_iter=5000, seed=20261228)
        mc2 = self.stats.mc_sign_flip_test(sample, n_iter=5000, seed=20261228)
        self.assertEqual(mc1["extreme_count"], mc2["extreme_count"])
        self.assertEqual(mc1["p_value"], mc2["p_value"])
        self.assertLess(mc1["p_value"], 0.05)

    def test_classify_primary_verdict_all_6_classes(self) -> None:
        v1 = self.stats.classify_primary_verdict({"mean_diff": 12.0, "p_value": 0.01}, {"equivalent": False, "margin": 5.0})
        v2 = self.stats.classify_primary_verdict({"mean_diff": 6.0, "p_value": 0.02}, {"equivalent": False, "margin": 5.0})
        v3 = self.stats.classify_primary_verdict({"mean_diff": 0.5, "p_value": 0.60}, {"equivalent": True, "margin": 5.0})
        v4 = self.stats.classify_primary_verdict({"mean_diff": 4.0, "p_value": 0.30}, {"equivalent": False, "margin": 5.0})
        v5 = self.stats.classify_primary_verdict({"mean_diff": -6.0, "p_value": 0.02}, {"equivalent": False, "margin": 5.0})
        v6 = self.stats.classify_primary_verdict({"mean_diff": -12.0, "p_value": 0.01}, {"equivalent": False, "margin": 5.0})

        self.assertEqual(
            [v1, v2, v3, v4, v5, v6],
            [
                "STRONG_POSITIVE_PERFORMANCE_EFFECT",
                "MODEST_POSITIVE_PERFORMANCE_EFFECT",
                "PRACTICALLY_EQUIVALENT_NULL",
                "INCONCLUSIVE_UNDERPOWERED_OR_BORDERLINE",
                "MODEST_NEGATIVE_PERFORMANCE_EFFECT",
                "STRONG_NEGATIVE_PERFORMANCE_EFFECT",
            ],
        )

    def test_loto_lodo_loso_and_resource_metrics(self) -> None:
        recs = [
            {"task_id": "T1", "domain": "F1", "source_id": "SourceA", "diff": 2.0},
            {"task_id": "T2", "domain": "F1", "source_id": "SourceB", "diff": 4.0},
            {"task_id": "T3", "domain": "F2", "source_id": "SourceA", "diff": 6.0},
            {"task_id": "T4", "domain": "F2", "source_id": "SourceB", "diff": 40.0},
        ]
        loo = self.stats.loto_lodo_loso_audit(recs)
        self.assertAlmostEqual(loo["full_mean_diff"], 13.0, places=9)
        self.assertEqual(loo["influence_max_task_id"], "T4")
        self.assertAlmostEqual(loo["influence_max"], 9.0, places=9)
        self.assertFalse(loo["LOTO"]["sign_flip"])

        res_recs = [
            {"arm_id": "G0_LONG_COT", "S_full": 60, "out_tokens": 2000, "thinking_tokens": 10000, "total_tokens": 12500, "finish_reason": "STOP", "generation_cap": 65536},
            {"arm_id": "G3_SIX_ROLE_TOT", "S_full": 72, "out_tokens": 3000, "thinking_tokens": 9000, "total_tokens": 13000, "finish_reason": "STOP", "generation_cap": 65536},
        ]
        rm = self.stats.compute_resource_metrics(res_recs)
        self.assertAlmostEqual(rm["R_H"], 0.9, places=9)
        self.assertAlmostEqual(rm["R_O"], 1.5, places=9)
        self.assertLess(rm["delta_p_H"], 0.0)
        self.assertFalse(rm["cap_warnings"]["any_cap_warning"])

        # Thinking-only 100% cap exhaustion (out_tokens=None, thinking_tokens=65536, upper_cap_ratio=None)
        trunc_recs = [
            {"arm_id": "G0_LONG_COT", "S_full": 0, "out_tokens": None, "thinking_tokens": 65536, "total_tokens": 66500, "finish_reason": "FinishReason.MAX_TOKENS", "generation_cap": 65536, "upper_cap_ratio": None},
            {"arm_id": "G3_SIX_ROLE_TOT", "S_full": 80, "out_tokens": 4000, "thinking_tokens": 20000, "total_tokens": 25000, "finish_reason": "FinishReason.STOP", "generation_cap": 65536, "upper_cap_ratio": 0.366211},
        ]
        rm_trunc = self.stats.compute_resource_metrics(trunc_recs)
        self.assertEqual(rm_trunc["over_95_rate_a"], 1.0)
        self.assertEqual(rm_trunc["max_U_a"], 1.0)
        self.assertTrue(rm_trunc["cap_warnings"]["over_95pct_utilization_warning"])

    def test_preregistration_v1_1_amendment_present(self) -> None:
        amend_json = FM48_ROOT / "preregistration" / "FM48_FRONTIER_HEADROOM_PREREG_V1_1_AMENDMENT.json"
        amend_md = FM48_ROOT / "preregistration" / "FM48_FRONTIER_HEADROOM_PREREG_V1_1_AMENDMENT.md"
        self.assertTrue(amend_json.exists())
        self.assertTrue(amend_md.exists())
        doc = json.loads(amend_json.read_text(encoding="utf-8"))
        self.assertEqual(doc["amendment_id"], "FM48_FRONTIER_HEADROOM_PREREG_V1_1_AMENDMENT")
        self.assertEqual(doc["base_prereg_id"], "FM48_FRONTIER_HEADROOM_PREREG_V1")
        self.assertTrue(doc["recalibration_preservation"]["official_recalibration_preserved_intact"])
        self.assertEqual(doc["dev_pilot_04"]["n_tasks"], 4)
        self.assertTrue(doc["dev_pilot_04"]["permanent_exclusion_from_primary_48"])

    def test_validator_cli_pass_and_negative_rejection(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(VALIDATOR_PATH), "--verify-gate-a"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + "\n" + proc.stdout)
        rep = json.loads(proc.stdout)
        self.assertTrue(rep["passed"])

        # Negative test: inject forbidden role term into G5 template
        bad_tpl = json.loads(TEMPLATES_PATH.read_text(encoding="utf-8"))
        bad_tpl["arms"]["G5_ROLE_FREE_MATCHED"]["template"] += "\nExpert A が検証する。"
        errs = self.validator.validate_arm_templates(bad_tpl)
        self.assertTrue(any("forbidden role term" in e for e in errs))

        # Negative test: missing design cards dir fails
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_dir = Path(tmpdir) / "nonexistent"
            bad_rep = self.validator.verify_gate_a(design_cards_dir=missing_dir)
            self.assertFalse(bad_rep["passed"])

    def test_ast_assert_zero_and_lf_in_fm48(self) -> None:
        py_files = sorted(FM48_ROOT.rglob("*.py"))
        self.assertGreaterEqual(len(py_files), 3)
        for p in py_files:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
            asserts = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
            self.assertEqual(len(asserts), 0, f"Found ast.Assert in {p}")
        for p in FM48_ROOT.rglob("*"):
            if p.is_file() and p.suffix in {".py", ".json", ".md"}:
                self.assertNotIn(b"\r\n", p.read_bytes(), f"CRLF found in {p}")


if __name__ == "__main__":
    unittest.main()
