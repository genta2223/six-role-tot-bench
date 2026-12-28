"""Unit tests for JCREATIVE_01 Layer-1 mechanical validators and frozen arm templates."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

JCREATIVE_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = JCREATIVE_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from jcreative_layer1_check import (  # noqa: E402
    check_575_reading,
    check_manzai,
    check_poem_bundle,
    count_mora,
    deduplicate_candidates,
    normalize_poem,
    validate_arm_templates_parity,
)


def _build_valid_manzai(final_utterance: str = "もうええわ！") -> str:
    lines = []
    for i in range(19):
        speaker = "ボケ" if i % 2 == 0 else "ツッコミ"
        body = f"話題の珈琲と冷蔵庫の件です{i + 1}" if i == 0 else f"それは確かに面白い展開ですね{i + 1}"
        lines.append(f"{speaker}：{body}")
    lines.append(f"ツッコミ：{final_utterance}")
    return "\n".join(lines)


class TestMoraCounting(unittest.TestCase):
    def test_basic_yoon_sokuon_hatsuon_choon(self) -> None:
        # しゃ=1, きょう=2 (きょ+う), しゅん=2 (しゅ+ん), きっぷ=3, コーヒー=4
        self.assertEqual(count_mora("しゃ"), (1, []))
        self.assertEqual(count_mora("きょう"), (2, []))
        self.assertEqual(count_mora("しゅん"), (2, []))
        self.assertEqual(count_mora("きっぷ"), (3, []))
        self.assertEqual(count_mora("コーヒー"), (4, []))
        self.assertEqual(count_mora("てぃーたいむ"), (5, []))

    def test_575_valid_and_invalid(self) -> None:
        # はるのうみ (5) / ひねもすのたり (7) / のたりかな (5)
        ok_res = check_575_reading("はるのうみ ひねもすのたり のたりかな")
        self.assertTrue(ok_res["ok"])
        self.assertEqual(ok_res["mora_counts"], [5, 7, 5])

        # With yoon + sokuon + hatsuon + choon:
        # きょうのあさ (5: きょ+う+の+あ+さ) / コーヒーいれて (7: コ+ー+ヒ+ー+い+れ+て) / しゅんぷうや (5: しゅ+ん+ぷ+う+や)
        ok_special = check_575_reading("きょうのあさ コーヒーいれて しゅんぷうや")
        self.assertTrue(ok_special["ok"])
        self.assertEqual(ok_special["mora_counts"], [5, 7, 5])

        # Wrong mora count (5-8-5)
        bad_res = check_575_reading("はるのうみ ひねもすのたりよ のたりかな")
        self.assertFalse(bad_res["ok"])
        self.assertEqual(bad_res["mora_counts"], [5, 8, 5])

        # Non-kana character in reading
        bad_kana = check_575_reading("春の海 ひねもすのたり のたりかな")
        self.assertFalse(bad_kana["ok"])
        self.assertTrue(any("non_kana_char" in e for e in bad_kana["errors"]))


class TestManzaiLayer1(unittest.TestCase):
    def test_valid_manzai_pass(self) -> None:
        script = _build_valid_manzai("もうええわ！")
        res = check_manzai(
            script,
            expected_turns=20,
            min_chars=200,
            max_chars=500,
            required_terms=("珈琲", "冷蔵庫"),
            forbidden_terms=("禁句ワード",),
            final_turn_max_chars=18,
            allowed_speakers=("ボケ", "ツッコミ"),
        )
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(res["turn_count"], 20)
        self.assertTrue(res["alternating_ok"])
        self.assertLessEqual(res["final_turn_chars"], 18)

    def test_manzai_negative_cases(self) -> None:
        # 1) Wrong turn count (19 turns)
        short_script = "\n".join(_build_valid_manzai().splitlines()[:19])
        res_short = check_manzai(short_script, expected_turns=20)
        self.assertFalse(res_short["ok"])
        self.assertTrue(any("turn_count_mismatch" in e for e in res_short["errors"]))

        # 2) Non-alternating speakers
        lines = _build_valid_manzai().splitlines()
        lines[1] = "ボケ：連続して話してしまった"
        res_alt = check_manzai("\n".join(lines), expected_turns=20)
        self.assertFalse(res_alt["ok"])
        self.assertFalse(res_alt["alternating_ok"])

        # 3) Missing required term & forbidden term present
        res_terms = check_manzai(
            _build_valid_manzai(),
            required_terms=("存在しない指定語",),
            forbidden_terms=("冷蔵庫",),
        )
        self.assertFalse(res_terms["ok"])
        self.assertEqual(res_terms["missing_required_terms"], ["存在しない指定語"])
        self.assertEqual(res_terms["found_forbidden_terms"], ["冷蔵庫"])

        # 4) Final utterance exceeds 18 chars
        res_final = check_manzai(
            _build_valid_manzai("これは十九文字以上あるとても長い最終発言です"),
            final_turn_max_chars=18,
        )
        self.assertFalse(res_final["ok"])
        self.assertTrue(any("final_turn_too_long" in e for e in res_final["errors"]))


class TestPoemBundleLayer1(unittest.TestCase):
    def test_valid_k3_bundle_pass(self) -> None:
        bundle = (
            "候補1: 今日の朝 コーヒー淹れて 春風や（きょうのあさ コーヒーいれて しゅんぷうや）\n"
            "候補2: 切符買う 駅のホームに さくら舞う（きっぷかう えきのホームに さくらまう）\n"
            "候補3: しゃぼん玉 ふわり浮かんで 消えてゆく（しゃぼんだま ふわりうかんで きえてゆく）\n"
            "選択: 候補2\n"
        )
        res = check_poem_bundle(bundle, forbidden_terms=("冬",))
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(res["candidate_count"], 3)
        self.assertEqual(res["selected_index"], 2)
        self.assertEqual(res["deduplication"]["unique_count"], 3)
        self.assertEqual(res["deduplication"]["duplicate_count"], 0)

    def test_poem_bundle_deduplication_and_negative_cases(self) -> None:
        # Duplicate candidates differing only in spaces/punctuation
        dup_bundle = (
            "候補1: 春の海、ひねもすのたり のたりかな（はるのうみ ひねもすのたり のたりかな）\n"
            "候補2: 春の海 ひねもすのたり、のたりかな！（はるのうみ ひねもすのたり のたりかな）\n"
            "候補3: 切符買う 駅のホームに さくら舞う（きっぷかう えきのホームに さくらまう）\n"
            "選択: 候補1\n"
        )
        res_dup = check_poem_bundle(dup_bundle)
        self.assertTrue(res_dup["ok"], res_dup["errors"])
        self.assertEqual(res_dup["deduplication"]["unique_count"], 2)
        self.assertEqual(res_dup["deduplication"]["duplicate_count"], 1)
        self.assertEqual(
            res_dup["deduplication"]["duplicate_groups"][0]["candidate_indices"],
            [1, 2],
        )

        # Negative: missing selection line + forbidden term + wrong mora
        bad_bundle = (
            "候補1: 冬の朝 コーヒー淹れて 春風や（ふゆのあさ コーヒーいれて しゅんぷうや）\n"
            "候補2: 切符買う 駅のホームに さくら舞うよ（きっぷかう えきのホームに さくらまうよ）\n"
            "候補3: しゃぼん玉 ふわり浮かんで 消えてゆく（しゃぼんだま ふわりうかんで きえてゆく）\n"
        )
        res_bad = check_poem_bundle(bad_bundle, forbidden_terms=("冬",))
        self.assertFalse(res_bad["ok"])
        self.assertTrue(any("missing_selection_line" in e for e in res_bad["errors"]))
        self.assertTrue(any("forbidden_term_present:冬" in e for e in res_bad["errors"]))
        self.assertTrue(any("candidate_2:phrase_3_mora_mismatch" in e for e in res_bad["errors"]))

    def test_normalize_poem_direct(self) -> None:
        self.assertEqual(
            normalize_poem("「春の海」、ひねもすのたり　のたりかな！"),
            normalize_poem("春の海 ひねもすのたり のたりかな"),
        )
        dedup = deduplicate_candidates(
            [
                {"index": 1, "surface": "春の海、のたりかな"},
                {"index": 2, "surface": "春の海 のたりかな！"},
            ]
        )
        self.assertEqual(dedup["unique_count"], 1)


class TestJCreativeFrozenArtifacts(unittest.TestCase):
    def test_arm_templates_v1_sha256_and_g3_g5_parity(self) -> None:
        tpl_path = JCREATIVE_ROOT / "prompts" / "arm_templates_v1.json"
        res = validate_arm_templates_parity(tpl_path)
        self.assertTrue(res["ok"], res["errors"])

    def test_preregistration_v1_consistency(self) -> None:
        prereg_path = JCREATIVE_ROOT / "preregistration" / "JCREATIVE_01_PHASE1_PREREG_V1.json"
        doc = json.loads(prereg_path.read_text(encoding="utf-8"))
        self.assertEqual(doc["study_classification"], "Exploratory Replication")
        self.assertEqual(doc["task_design"]["independent_task_count"], 16)
        self.assertEqual(doc["sampling_and_budget"]["total_generation_api_calls"], 60)
        self.assertEqual(doc["statistical_analysis_plan"]["primary_comparison"], "G3_V1 vs G5_V1")
        self.assertTrue(doc["integrity_guards"]["g3_v1_modification_forbidden_until_phase1_complete"])


if __name__ == "__main__":
    unittest.main()
