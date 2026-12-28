"""Gate A Design Lock & Design Card validator for FRONTIER_MATH_48 (AST assert == 0)."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

FM48_ROOT = Path(__file__).resolve().parents[1]
PREREG_JSON_PATH = FM48_ROOT / "preregistration" / "FM48_FRONTIER_HEADROOM_PREREG_V1.json"
PREREG_MD_PATH = FM48_ROOT / "preregistration" / "FM48_FRONTIER_HEADROOM_PREREG_V1.md"
ARM_TEMPLATES_PATH = FM48_ROOT / "prompts" / "arm_templates.json"
SCHEMAS_DIR = FM48_ROOT / "schemas"

DEFAULT_G5_FORBIDDEN_TERMS = (
    "Expert",
    "助手",
    "アインシュタイン",
    "ディラック",
    "フォン・ノイマン",
    "6役割",
    "6人",
    "6名",
    "研究検討チーム",
    "専門家",
    "ペルソナ",
    "役割定義",
    "Turn 1",
    "Turn 2",
    "Turn 3",
    "Turn 4",
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def validate_preregistration(prereg_doc: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    if prereg_doc.get("suite_id") != "FRONTIER_MATH_48":
        errors.append(f"Invalid suite_id: {prereg_doc.get('suite_id')}")
    if prereg_doc.get("prereg_id") != "FM48_FRONTIER_HEADROOM_PREREG_V1":
        errors.append(f"Invalid prereg_id: {prereg_doc.get('prereg_id')}")
    if prereg_doc.get("primary_model") != "gemini-4-helium":
        errors.append(f"Invalid primary_model: {prereg_doc.get('primary_model')}")
    if prereg_doc.get("comparison_model") != "gemini-3.5-flash":
        errors.append(f"Invalid comparison_model: {prereg_doc.get('comparison_model')}")
    if prereg_doc.get("primary_arms") != ["G0_LONG_COT", "G3_SIX_ROLE_TOT", "G5_ROLE_FREE_MATCHED"]:
        errors.append(f"Invalid primary_arms: {prereg_doc.get('primary_arms')}")
    if prereg_doc.get("comparison_arms") != ["G0_LONG_COT", "G3_SIX_ROLE_TOT"]:
        errors.append(f"Invalid comparison_arms: {prereg_doc.get('comparison_arms')}")

    td = prereg_doc.get("task_design", {})
    if td.get("n_calibration_tasks") != 24:
        errors.append(f"Expected n_calibration_tasks=24, got {td.get('n_calibration_tasks')}")
    if td.get("n_primary_tasks") != 48:
        errors.append(f"Expected n_primary_tasks=48, got {td.get('n_primary_tasks')}")
    if td.get("n_reserve_tasks") != 16:
        errors.append(f"Expected n_reserve_tasks=16, got {td.get('n_reserve_tasks')}")

    pd = td.get("primary_design", {})
    sources = pd.get("author_sources", {})
    if sum(sources.values()) != 48 or set(sources.values()) != {16}:
        errors.append(f"Author sources must be 3x16=48, got {sources}")
    tc = pd.get("trap_clean_per_cell", {})
    if tc.get("Trap") != 3 or tc.get("Clean") != 3:
        errors.append(f"trap_clean_per_cell must be 3/3, got {tc}")

    sc = prereg_doc.get("scoring", {})
    rb = sc.get("rubric_breakdown", {})
    if sum(rb.values()) != 100:
        errors.append(f"Scoring rubric must sum to 100, got {sum(rb.values())}")
    if sc.get("recorded_score_metrics") != ["S_full", "S_obj"]:
        errors.append(f"Invalid recorded_score_metrics: {sc.get('recorded_score_metrics')}")

    sp = prereg_doc.get("statistical_plan", {})
    sec = sp.get("secondary_tests_holm", [])
    if len(sec) != 4 or sp.get("holm_correction_family_size") != 4:
        errors.append("Expected 4 secondary Holm tests.")
    if len(sp.get("primary_verdict_classes", [])) != 6:
        errors.append("Expected 6 primary verdict classes.")

    preds = prereg_doc.get("predictions", [])
    if [p.get("id") for p in preds] != ["P01", "P02", "P03", "P04", "P05", "P06"]:
        errors.append("Predictions must be P01..P06.")

    api = prereg_doc.get("planned_api_calls", {})
    if api.get("menu_c_minimum_recommended", {}).get("total") != 168:
        errors.append("Menu C total must be 168.")
    if api.get("menu_d_full_recommended", {}).get("total") != 264:
        errors.append("Menu D total must be 264.")

    return errors


def validate_arm_templates(templates_doc: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    if templates_doc.get("suite_id") != "FRONTIER_MATH_48":
        errors.append(f"Invalid templates suite_id: {templates_doc.get('suite_id')}")
    suffix = str(templates_doc.get("common_output_suffix", ""))
    for req_tok in ("<<<FINAL_SUBMISSION>>>", "<<<END_FINAL_SUBMISSION>>>", "### 最終解答", "### 完全な証明"):
        if req_tok not in suffix:
            errors.append(f"common_output_suffix missing token: {req_tok}")

    arms = templates_doc.get("arms", {})
    expected_arms = ("G0_LONG_COT", "G3_SIX_ROLE_TOT", "G5_ROLE_FREE_MATCHED")
    if set(arms.keys()) != set(expected_arms):
        errors.append(f"Expected arms {expected_arms}, got {sorted(arms.keys())}")
        return errors

    for arm_id in expected_arms:
        cfg = arms[arm_id]
        tpl = str(cfg.get("template", ""))
        for ph in ("{{COMMON_INSTRUCTIONS}}", "{{PROBLEM_STATEMENT}}", "{{COMMON_OUTPUT_SUFFIX}}"):
            if ph not in tpl:
                errors.append(f"Arm {arm_id} missing placeholder: {ph}")
        expected_hash = str(cfg.get("template_sha256", ""))
        actual_hash = _sha256_text(tpl)
        if expected_hash != actual_hash:
            errors.append(f"Arm {arm_id} template_sha256 mismatch: expected {expected_hash}, actual {actual_hash}")

    # G5 forbidden role terms check
    g5_tpl = str(arms["G5_ROLE_FREE_MATCHED"]["template"])
    forbidden = list(templates_doc.get("g5_forbidden_role_terms", [])) or list(DEFAULT_G5_FORBIDDEN_TERMS)
    for term in set(list(DEFAULT_G5_FORBIDDEN_TERMS) + forbidden):
        if term in g5_tpl:
            errors.append(f"G5_ROLE_FREE_MATCHED contains forbidden role term: {term}")

    # G3 and G5 step-parity check
    if arms["G3_SIX_ROLE_TOT"].get("step_parity_group") != "four_stage_matched":
        errors.append("G3 step_parity_group must be four_stage_matched.")
    if arms["G5_ROLE_FREE_MATCHED"].get("step_parity_group") != "four_stage_matched":
        errors.append("G5 step_parity_group must be four_stage_matched.")
    if arms["G5_ROLE_FREE_MATCHED"].get("role_framing") is not False:
        errors.append("G5 role_framing must be false.")
    if arms["G3_SIX_ROLE_TOT"].get("role_framing") is not True:
        errors.append("G3 role_framing must be true.")

    return errors


def validate_design_cards_dir(cards_dir: Path) -> List[str]:
    """Validate orthogonal balance and schema of design cards if a directory is provided."""
    errors: List[str] = []
    if not cards_dir.exists():
        return [f"Design cards directory does not exist: {cards_dir}"]
    card_files = sorted(cards_dir.glob("*.json"))
    if not card_files:
        return [f"No design card JSON files found in {cards_dir}"]

    required_keys = {
        "task_id",
        "split",
        "domain",
        "search_structure",
        "trap_type",
        "difficulty_level",
        "source_id",
        "core_math_signature",
        "verification_plan",
    }
    cards: List[Dict[str, Any]] = []
    seen_ids = set()
    for p in card_files:
        c = json.loads(p.read_text(encoding="utf-8"))
        missing = required_keys - set(c.keys())
        if missing:
            errors.append(f"{p.name}: missing required keys {sorted(missing)}")
            continue
        tid = str(c["task_id"])
        if tid in seen_ids:
            errors.append(f"Duplicate task_id: {tid}")
        seen_ids.add(tid)
        cards.append(c)

    primary = [c for c in cards if c.get("split") == "primary"]
    if primary:
        if len(primary) != 48:
            errors.append(f"Primary split must have 48 cards, got {len(primary)}")
        cell_counts = Counter((c["domain"], c["search_structure"]) for c in primary)
        if len(cell_counts) != 8 or any(v != 6 for v in cell_counts.values()):
            errors.append(f"Primary 8 domain x structure cells must have 6 cards each, got {dict(cell_counts)}")
        src_counts = Counter(c["source_id"] for c in primary)
        if dict(src_counts) != {"SourceA": 16, "SourceB": 16, "SourceC": 16}:
            errors.append(f"Primary author sources must be 16/16/16, got {dict(src_counts)}")

    return errors


def verify_gate_a(
    prereg_path: Path = PREREG_JSON_PATH,
    templates_path: Path = ARM_TEMPLATES_PATH,
    design_cards_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    for req_file in (
        prereg_path,
        PREREG_MD_PATH,
        templates_path,
        SCHEMAS_DIR / "design_card_schema.json",
        SCHEMAS_DIR / "task_schema.json",
        SCHEMAS_DIR / "grader_result_schema.json",
    ):
        if not req_file.exists():
            errors.append(f"Missing required Gate A file: {req_file}")

    if not errors:
        prereg_doc = json.loads(prereg_path.read_text(encoding="utf-8"))
        templates_doc = json.loads(templates_path.read_text(encoding="utf-8"))
        errors.extend(validate_preregistration(prereg_doc))
        errors.extend(validate_arm_templates(templates_doc))
        for schema_name in ("design_card_schema.json", "task_schema.json", "grader_result_schema.json"):
            s_doc = json.loads((SCHEMAS_DIR / schema_name).read_text(encoding="utf-8"))
            if "$schema" not in s_doc or "required" not in s_doc:
                errors.append(f"Invalid JSON schema structure: {schema_name}")

    if design_cards_dir is not None:
        errors.extend(validate_design_cards_dir(design_cards_dir))

    return {
        "gate": "GATE_A_DESIGN_LOCK",
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="FM48 Gate A Design Lock validator.")
    parser.add_argument("--verify-gate-a", action="store_true", help="Verify Gate A artifacts.")
    parser.add_argument("--design-cards-dir", default=None, help="Optional directory of design cards to validate.")
    args = parser.parse_args(argv)

    cards_path = Path(args.design_cards_dir) if args.design_cards_dir else None
    report = verify_gate_a(design_cards_dir=cards_path)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
