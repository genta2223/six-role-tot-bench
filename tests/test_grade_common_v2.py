"""Unit tests for scripts/grade_common_v2.py (CYCLE_2B_INDEPENDENT_HOLDOUT / DESIGN_V1).

Scientific Guard: AST assert == 0 (unittest.TestCase methods exclusively).
"""

from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import grade_common_v2  # noqa: E402


class TestGradeCommonV2(unittest.TestCase):
    def test_extract_final_submission_valid_missing_duplicate_and_order(self) -> None:
        ok_raw = "Reasoning...\n<<<FINAL_SUBMISSION>>>\n{\"answer\": 42}\n<<<END_FINAL_SUBMISSION>>>\n"
        content, ok, status = grade_common_v2.extract_final_submission(ok_raw)
        self.assertTrue(ok)
        self.assertEqual(status, "OK")
        self.assertEqual(content, '{"answer": 42}')

        # Missing tags
        c_miss, ok_miss, st_miss = grade_common_v2.extract_final_submission("No tags here.")
        self.assertIsNone(c_miss)
        self.assertFalse(ok_miss)
        self.assertEqual(st_miss, "TAG_MISSING")

        # Duplicate tags forbidden
        dup_raw = (
            "<<<FINAL_SUBMISSION>>>first<<<END_FINAL_SUBMISSION>>>\n"
            "<<<FINAL_SUBMISSION>>>second<<<END_FINAL_SUBMISSION>>>"
        )
        c_dup, ok_dup, st_dup = grade_common_v2.extract_final_submission(dup_raw)
        self.assertIsNone(c_dup)
        self.assertFalse(ok_dup)
        self.assertEqual(st_dup, "DUPLICATE_TAG")

        # Reversed order forbidden
        rev_raw = "<<<END_FINAL_SUBMISSION>>>oops<<<FINAL_SUBMISSION>>>"
        c_rev, ok_rev, st_rev = grade_common_v2.extract_final_submission(rev_raw)
        self.assertIsNone(c_rev)
        self.assertFalse(ok_rev)
        self.assertEqual(st_rev, "TAG_ORDER_INVALID")

    def test_parse_strict_json_rejects_duplicate_keys_and_nan_inf(self) -> None:
        parsed = grade_common_v2.parse_strict_json('{"a": 1, "b": [2, 3]}')
        self.assertEqual(parsed, {"a": 1, "b": [2, 3]})

        for bad_json in (
            '{"a": 1, "a": 2}',
            '{"x": NaN}',
            '{"x": Infinity}',
            '{"x": -Infinity}',
            "",
        ):
            with self.subTest(bad_json=bad_json):
                with self.assertRaises(ValueError):
                    grade_common_v2.parse_strict_json(bad_json)

    def test_parse_strict_number_and_validate_int_score(self) -> None:
        self.assertAlmostEqual(grade_common_v2.parse_strict_number(" -3.25 "), -3.25)
        self.assertAlmostEqual(grade_common_v2.parse_strict_number(42), 42.0)

        for bad_num in ("NaN", "inf", "-Infinity", True, False, None, "", "abc"):
            with self.subTest(bad_num=bad_num):
                with self.assertRaises(ValueError):
                    grade_common_v2.parse_strict_number(bad_num)

        self.assertEqual(grade_common_v2.validate_int_score(0), 0)
        self.assertEqual(grade_common_v2.validate_int_score(100), 100)
        for bad_score in (True, False, 50.0, -1, 101, None, "100"):
            with self.subTest(bad_score=bad_score):
                with self.assertRaises(ValueError):
                    grade_common_v2.validate_int_score(bad_score)

    def test_run_grader_qa_pass_and_nondeterministic_detection(self) -> None:
        def deterministic_grader(raw_text: str) -> int:
            content, ok, _ = grade_common_v2.extract_final_submission(raw_text)
            if not ok or content is None:
                return 0
            if content == "42":
                return 100
            if content == "41":
                return 50
            return 0

        cases = [
            {"case_id": "ref", "kind": "reference", "input": "<<<FINAL_SUBMISSION>>>42<<<END_FINAL_SUBMISSION>>>", "expected_score": 100},
            {"case_id": "partial", "kind": "partial", "input": "<<<FINAL_SUBMISSION>>>41<<<END_FINAL_SUBMISSION>>>", "expected_score": 50},
            {"case_id": "wrong", "kind": "wrong", "input": "<<<FINAL_SUBMISSION>>>0<<<END_FINAL_SUBMISSION>>>", "expected_score": 0},
            {"case_id": "empty", "kind": "empty", "input": "", "expected_score": 0},
            {"case_id": "malformed", "kind": "malformed", "input": "<<<FINAL_SUBMISSION>>>42", "expected_score": 0},
        ]
        rep = grade_common_v2.run_grader_qa(deterministic_grader, cases)
        self.assertTrue(rep["passed"], msg=str(rep))
        self.assertTrue(rep["determinism_passed"])
        self.assertEqual(rep["passed_cases"], 5)
        self.assertEqual(rep["failed_cases"], 0)

        # Non-deterministic grader MUST be caught
        counter = {"n": 0}

        def flaky_grader(_raw: str) -> int:
            counter["n"] += 1
            return 100 if counter["n"] % 2 == 1 else 90

        bad_rep = grade_common_v2.run_grader_qa(flaky_grader, cases[:1])
        self.assertFalse(bad_rep["passed"])
        self.assertFalse(bad_rep["determinism_passed"])
        self.assertEqual(bad_rep["failed_cases"], 1)

    def test_compute_file_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.txt"
            raw = b"cycle2b-hash-check\n"
            p.write_bytes(raw)
            self.assertEqual(
                grade_common_v2.compute_file_sha256(p),
                hashlib.sha256(raw).hexdigest(),
            )


if __name__ == "__main__":
    unittest.main()
