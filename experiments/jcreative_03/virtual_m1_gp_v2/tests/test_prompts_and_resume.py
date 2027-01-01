"""Regression tests for production prompt schemas, 0-API metadata normalizers, and tamper-free ledger resume."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from allocate_blocks import allocate_exclusive_48_topics  # noqa: E402
from build_registry import build_duo_registry, extract_generator_profile  # noqa: E402
from compute_cdoi_light import compute_cdoi_pair  # noqa: E402
from run_virtual_m1_v2 import (  # noqa: E402
    ApiBudgetLedgerV2,
    V2StateGuardError,
    V2TransientApiError,
    _append_jsonl_lf,
    _build_abs100_eval_prompt,
    _build_blueprint_prompt,
    _build_grand_final_eval_prompt,
    _build_live_generate_content_config,
    _build_pairwise_eval_prompt,
    _build_script_prompt,
    _build_script_repair_prompt,
    _build_wildcard_eval_prompt,
    _generate_scripts_for_round,
    _mk_mock_blueprint,
    _mk_mock_script,
    _normalize_abs100_result,
    _normalize_duo_blueprints,
    _normalize_pairwise_result,
    _normalize_script_payload,
    _read_jsonl,
    _resolve_reserve_caps,
    main,
)
from validate_blueprints import load_forbidden_templates  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def test_01_blueprint_prompt_contains_schema_forbidden_templates_and_conciseness() -> None:
    reg = build_duo_registry(seed=20270101)
    topics = allocate_exclusive_48_topics(reg, seed=20270101)
    duo = reg["duos"][0]
    prof = extract_generator_profile(duo)
    t_assign = topics["assignments"][duo["duo_id"]]

    prompt = _build_blueprint_prompt(prof, t_assign)
    for key in (
        "blueprints",
        "blueprint_id",
        "duo_id",
        "slot_round",
        "topic_mid_id",
        "topic_leaf_id",
        "active_plan_index",
        "primary_plan",
        "alt_plans",
        "core_idea",
        "abnormal_rule",
        "escalation_steps",
        "punchline_structure",
        "declared_techniques",
        "40〜80字",
    ):
        _expect(key in prompt, f"Blueprint prompt missing required key/rule: {key}")

    fcfg = load_forbidden_templates()
    for tpl in fcfg["forbidden_templates"]:
        _expect(tpl["template_id"] in prompt, f"Blueprint prompt missing forbidden template: {tpl['template_id']}")


def test_02_script_prompt_contains_schema_length_and_all_4_strategies() -> None:
    reg = build_duo_registry(seed=20270101)
    topics = allocate_exclusive_48_topics(reg, seed=20270101)
    seen_strategies: set[str] = set()
    for duo in reg["duos"]:
        strat = duo["strategy"]
        if strat in seen_strategies:
            continue
        seen_strategies.add(strat)
        bp_a = _mk_mock_blueprint(duo, "A", topics["assignments"][duo["duo_id"]]["A"], 1)
        bp_b = _mk_mock_blueprint(duo, "B", topics["assignments"][duo["duo_id"]]["B"], 2)

        p_base_a = _build_script_prompt(bp_a, duo, "A", "BASE")
        p_rev_b = _build_script_prompt(bp_b, duo, "B", "REV", base_script={"script_text": "A: テスト\nB: 返し"})

        _expect("900〜1,200字" in p_base_a, "Semi script prompt must specify 900-1200 chars")
        _expect("1,100〜1,400字" in p_rev_b, "Final script prompt must specify 1100-1400 chars")
        _expect(strat in p_rev_b and "A: テスト" in p_rev_b, f"REV prompt must include strategy {strat} and base draft")
        for key in (
            "script_id",
            "duo_id",
            "slot_round",
            "topic_leaf_id",
            "turns",
            "metadata_features",
            "premise",
            "progression",
            "punchline",
            "techniques",
            "turn_rhythm",
        ):
            _expect(key in p_base_a and key in p_rev_b, f"Script prompt missing required key: {key}")

    _expect(seen_strategies == {"S0_DIRECT", "S1_IMPLICIT", "S2_SIX_ROLE", "S3_CALLBACK"}, f"Missing strategies: {seen_strategies}")


def test_03_eval_prompts_contain_required_json_keys_and_full_scripts() -> None:
    tail_marker = "END_MARKER_BEYOND_250_CHARS_UNIQUE"
    long_text = ("A: 掛け合いの導入ボケです。\nB: 鋭いツッコミを入れます。\n" * 15) + f"A: {tail_marker}\nB: オチです！"
    _expect(len(long_text) > 300, "Test script must exceed 300 chars")

    p_pair = _build_pairwise_eval_prompt("PAIR_1", long_text, long_text)
    for k in ("preference", "comprehension_A", "comprehension_B", "reason"):
        _expect(k in p_pair, f"Pairwise prompt missing {k}")

    p_abs = _build_abs100_eval_prompt("ABS_1", long_text)
    for k in ("score_100", "comment"):
        _expect(k in p_abs, f"Abs100 prompt missing {k}")

    ids8 = [f"V2_D{i:02d}" for i in range(1, 9)]
    sc_a = {d: {"script_text": long_text} for d in ids8}
    p_wc = _build_wildcard_eval_prompt("WC_GEMINI_A", ids8, sc_a)
    for k in ("evaluations", "blind_id", "rank", "score_100", tail_marker):
        _expect(k in p_wc, f"Wildcard prompt missing {k} (or truncated script)")

    ids3 = ["V2_D01", "V2_D02", "V2_D03"]
    sc_c = {d: {"script_text": long_text} for d in ids3}
    p_gf = _build_grand_final_eval_prompt("GF_PERM_1", ids3, sc_c)
    for k in ("ranking", "evaluations", "blind_id", "rank", tail_marker):
        _expect(k in p_gf, f"Grand final prompt missing {k} (or truncated script)")


def test_04_local_normalizers_preserve_creative_text_and_fix_metadata() -> None:
    reg = build_duo_registry(seed=20270101)
    topics = allocate_exclusive_48_topics(reg, seed=20270101)
    duo = reg["duos"][0]
    t_assign = topics["assignments"][duo["duo_id"]]

    # Simulate model returning `alternatives` alias and slightly drifted metadata IDs
    raw_parsed = {
        "blueprints": [
            {
                "blueprint_id": "WRONG_ID",
                "slot_round": sr,
                "primary_plan": {
                    "core_idea": f"独自企画{sr}",
                    "abnormal_rule": f"異常規則{sr}",
                    "escalation_steps": f"導入{sr}\n飛躍{sr}\n極限{sr}",
                    "punchline_structure": f"オチ{sr}",
                },
                "alternatives": [
                    {
                        "core_idea": f"代替1_{sr}",
                        "abnormal_rule": f"代替規則1_{sr}",
                        "escalation_steps": ["a", "b"],
                        "punchline_structure": f"代替オチ1_{sr}",
                    },
                    {
                        "core_idea": f"代替2_{sr}",
                        "abnormal_rule": f"代替規則2_{sr}",
                        "escalation_steps": ["c", "d"],
                        "punchline_structure": f"代替オチ2_{sr}",
                    },
                ],
            }
            for sr in ("A", "B", "C")
        ]
    }
    norm_bps = _normalize_duo_blueprints(raw_parsed, duo, t_assign)
    _expect(len(norm_bps) == 3, f"Expected 3 normalized blueprints, got {len(norm_bps)}")
    _expect(norm_bps[0]["blueprint_id"] == f"BP_{duo['duo_id']}_A", "blueprint_id must be deterministically normalized")
    _expect(norm_bps[0]["primary_plan"]["core_idea"] == "独自企画A", "Creative core_idea must remain unmodified")
    _expect(len(norm_bps[0]["alt_plans"]) == 2, "alternatives must normalize to alt_plans")

    # Script normalizer: auto-joins script_text and derives turn_rhythm & metadata_features cleanly
    raw_script = {
        "turns": [{"speaker": "A", "text": "商店街の福引で一等が当たったんだ。"}, {"speaker": "B", "text": "景品が町内会規約の原本っておかしいだろ！"}],
    }
    sc1 = _normalize_script_payload(raw_script, norm_bps[0], duo)
    sc2 = _normalize_script_payload(
        {"turns": [{"speaker": "A", "text": "図書館の司書が全力で実況中継してくる。"}, {"speaker": "B", "text": "静かにしろって看板の真下で叫ぶな！"}]},
        norm_bps[1],
        duo,
    )
    _expect("A: 商店街の福引で一等が当たったんだ。" in sc1["script_text"], "script_text must be auto-joined from turns")
    _expect(sc1["metadata_features"]["turn_rhythm"] == 2, "turn_rhythm must derive from len(turns)")
    cdoi_res = compute_cdoi_pair(sc1, sc2)
    _expect(cdoi_res["status"] != "HOLD", f"Normalized scripts must not trigger MISSING_FEATURE_HOLD: {cdoi_res}")

    # Pairwise & abs100 normalizers
    _expect(_normalize_pairwise_result({"winner": "b"})["preference"] == "B", "winner alias must normalize to preference")
    with pytest.raises(V2TransientApiError):
        _normalize_pairwise_result({"preference": "INVALID"})
    _expect(_normalize_abs100_result({"score_100": 88.4})["score_100"] == 88, "abs100 score must round cleanly")
    with pytest.raises(V2TransientApiError):
        _normalize_abs100_result({"score_100": 150})


def test_05_tamper_free_resume_from_colab_bp_v2_d01_failure_state(tmp_path: pathlib.Path) -> None:
    """Reproduce exact Colab failure (19/250: qualify 16 + BP_V2_D01 + tech_1 + tech_2) and resume cleanly."""
    out_root = tmp_path / "colab_resume"
    base_args = ["--out-root", str(out_root), "--seed", "20270101", "--dry-run"]
    _expect(main(["--mode", "init-preflight", *base_args]) == 0, "init-preflight failed")
    _expect(main(["--mode", "qualify", *base_args]) == 0, "qualify failed")

    ledger_path = out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl"
    ledger = ApiBudgetLedgerV2(ledger_path, hard_stop=250)
    # Simulate Colab BP_V2_D01 failure: mandatory + 2 tech_recovery rows written, progress.jsonl still empty
    ledger.reserve("gen_blueprints", "BP_V2_D01", "mandatory", 208)
    ledger.reserve("gen_blueprints", "BP_V2_D01__tech_1", "tech_recovery", 208)
    ledger.reserve("gen_blueprints", "BP_V2_D01__tech_2", "tech_recovery", 208)

    before_lines = ledger_path.read_text(encoding="utf-8").splitlines()
    _expect(len(before_lines) == 19, f"Expected 19 ledger rows before resume, got {len(before_lines)}")

    # Re-run generate-blueprints without touching the ledger!
    _expect(main(["--mode", "generate-blueprints", *base_args]) == 0, "Tamper-free resume generate-blueprints failed")

    after_lines = ledger_path.read_text(encoding="utf-8").splitlines()
    _expect(after_lines[:19] == before_lines, "Original 19 ledger rows MUST remain byte-for-byte untouched!")
    _expect(len(after_lines) == 35, f"Expected 35 rows (19 + 1 resume + 15 remaining mandatory), got {len(after_lines)}")

    rows = _read_jsonl(ledger_path)
    resume_row = rows[19]
    _expect(
        resume_row["slot_id"] == "BP_V2_D01__resume_1"
        and resume_row["pool"] == "tech_recovery"
        and resume_row["mandatory_remaining_after"] == 208,
        f"Unexpected resume row: {resume_row}",
    )
    next_row = rows[20]
    _expect(
        next_row["slot_id"] == "BP_V2_D02"
        and next_row["pool"] == "mandatory"
        and next_row["mandatory_remaining_after"] == 207,
        f"Unexpected BP_V2_D02 row: {next_row}",
    )
    bps_doc = json.loads((out_root / "PRIVATE_SOURCE" / "blueprints_48.json").read_text(encoding="utf-8"))
    _expect(len(bps_doc["blueprints"]) == 48, "All 48 blueprints must be locked after resume")


def test_06_multi_failed_mandatory_slots_no_double_counting_headroom(tmp_path: pathlib.Path) -> None:
    """When multiple mandatory slots are already reserved, count_unreserved_mandatory must not double-count them."""
    ledger = ApiBudgetLedgerV2(tmp_path / "budget.jsonl", hard_stop=250)
    ledger.reserve("gen_blueprints", "BP_V2_D01", "mandatory", 208)
    ledger.reserve("gen_blueprints", "BP_V2_D02", "mandatory", 207)

    future_ids = [f"BP_V2_D{i:02d}" for i in range(2, 17)]  # 15 slots, but BP_V2_D02 is already reserved!
    unreserved = ledger.count_unreserved_mandatory(future_ids)
    _expect(unreserved == 14, f"Expected 14 unreserved mandatory slots (excluding already-reserved BP_V2_D02), got {unreserved}")


def test_07_live_generate_content_config_floor_32768_and_thinking_budget() -> None:
    class _FakeThinkingConfig:
        def __init__(self, thinking_budget: int) -> None:
            self.thinking_budget = thinking_budget

    class _FakeGenerateContentConfig:
        def __init__(self, **kwargs: object) -> None:
            self.kwargs = kwargs

    class _FakeTypes:
        ThinkingConfig = _FakeThinkingConfig
        GenerateContentConfig = _FakeGenerateContentConfig

    cfg1, eff1, bud1 = _build_live_generate_content_config(_FakeTypes, temperature=0.4, max_output_tokens=8192, thinking_budget=4096)
    _expect(eff1 == 32768 and cfg1.kwargs["max_output_tokens"] == 32768, f"Expected 32768 floor, got {eff1} / {cfg1.kwargs}")
    _expect(bud1 == 4096 and cfg1.kwargs["thinking_config"].thinking_budget == 4096, f"Expected thinking_budget=4096, got {bud1}")

    cfg2, eff2, bud2 = _build_live_generate_content_config(_FakeTypes, temperature=0.6, max_output_tokens=49152, thinking_budget=0)
    _expect(eff2 == 49152 and cfg2.kwargs["max_output_tokens"] == 49152, f"Expected CLI override 49152 preserved, got {eff2}")
    _expect(bud2 is None and "thinking_config" not in cfg2.kwargs, f"Expected thinking_config omitted for budget=0: {cfg2.kwargs}")


def test_08_reserve_reallocation_addendum_preserves_25_and_250_and_allows_tech_10_plus(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "addendum_run"
    caps = _resolve_reserve_caps(out_root, reserve_reallocation_addendum=True)
    _expect(caps == {"blueprint_regen": 0, "script_repair": 8, "tech_recovery": 17}, f"Unexpected addendum caps: {caps}")
    _expect(sum(caps.values()) == 25, f"Total reserve must remain 25, got {sum(caps.values())}")

    addendum_path = out_root / "PRIVATE_KEY" / "incident_addendum_v2.json"
    _expect(addendum_path.is_file(), "incident_addendum_v2.json must be written when addendum flag is enabled")
    addendum = json.loads(addendum_path.read_text(encoding="utf-8"))
    _expect(
        addendum["addendum_id"] == "INCIDENT_ADDENDUM_V2_RESERVE_REALLOC"
        and addendum["hard_stop_total"] == 250
        and addendum["reserve_total"] == 25
        and addendum["before_reserve_pools"] == {"blueprint_regen": 4, "script_repair": 12, "tech_recovery": 9}
        and addendum["after_reserve_pools"] == {"blueprint_regen": 0, "script_repair": 8, "tech_recovery": 17},
        f"Unexpected addendum payload: {addendum}",
    )

    ledger = ApiBudgetLedgerV2(out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl", hard_stop=250, reserve_caps=caps)
    with pytest.raises(V2StateGuardError, match="RESERVE_POOL_EXHAUSTED:blueprint_regen"):
        ledger.reserve("gen_blueprints", "BPR_1", "blueprint_regen", mandatory_remaining_after_this=0)

    # 17 tech_recovery calls must succeed (including 10th..17th); 18th must fail
    for i in range(1, 18):
        ledger.reserve("gen_scripts_b", f"TR_{i}", "tech_recovery", mandatory_remaining_after_this=0)
    with pytest.raises(V2StateGuardError, match="RESERVE_POOL_EXHAUSTED:tech_recovery"):
        ledger.reserve("gen_scripts_b", "TR_18", "tech_recovery", mandatory_remaining_after_this=0)

    # CLI integration check: after 9 tech_recovery calls already in ledger, --reserve-reallocation-addendum allows 10th
    cli_root = tmp_path / "cli_addendum"
    base_args = ["--out-root", str(cli_root), "--seed", "20270101", "--dry-run"]
    _expect(main(["--mode", "init-preflight", *base_args]) == 0, "init-preflight failed")
    _expect(main(["--mode", "qualify", *base_args]) == 0, "qualify failed")
    cli_ledger = ApiBudgetLedgerV2(cli_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl", hard_stop=250)
    cli_ledger.reserve("gen_blueprints", "BP_V2_D01", "mandatory", 208)
    for k in range(1, 10):
        cli_ledger.reserve("gen_blueprints", f"BP_V2_D01__tech_{k}", "tech_recovery", 208)
    # Without addendum: 10th tech_recovery fails
    with pytest.raises(V2StateGuardError, match="RESERVE_POOL_EXHAUSTED:tech_recovery"):
        main(["--mode", "generate-blueprints", *base_args])
    # With addendum: 10th tech_recovery succeeds and writes incident_addendum_v2.json
    _expect(main(["--mode", "generate-blueprints", *base_args, "--reserve-reallocation-addendum"]) == 0, "CLI addendum resume failed")
    _expect((cli_root / "PRIVATE_KEY" / "incident_addendum_v2.json").is_file(), "CLI addendum must write incident_addendum_v2.json")


def test_09_cdoi_new_vs_new_conflict_repairs_single_target_and_appends_progress(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "cdoi_new_repair"
    base_args = ["--out-root", str(out_root), "--seed", "20270101", "--dry-run"]
    _expect(main(["--mode", "init-preflight", *base_args]) == 0, "init-preflight failed")
    _expect(main(["--mode", "qualify", *base_args]) == 0, "qualify failed")
    _expect(main(["--mode", "generate-blueprints", *base_args]) == 0, "generate-blueprints failed")

    reg = json.loads((out_root / "PRIVATE_KEY" / "duo_registry.json").read_text(encoding="utf-8"))
    duo_by_id = {d["duo_id"]: d for d in reg["duos"]}
    bps = json.loads((out_root / "PRIVATE_SOURCE" / "blueprints_48.json").read_text(encoding="utf-8"))["blueprints"]
    bp_by_key = {(b["duo_id"], b["slot_round"]): b for b in bps}

    # Verify repair prompt does not leak opponent stage name or text
    rp = _build_script_repair_prompt(
        bp_by_key[("V2_D09", "B")],
        duo_by_id["V2_D09"],
        "B",
        avoid_axes=["前提・設定の切り口（premise）"],
        hard_gates=["CALIBRATED_PREMISE_AND_PUNCHLINE_HIGH_OVERLAP"],
        alt_plan=bp_by_key[("V2_D09", "B")]["alt_plans"][0],
    )
    _expect(duo_by_id["V2_D03"]["stage_name"] not in rp, "Repair prompt must never include opponent stage_name")
    _expect("1,100〜1,400字" in rp and "alt_plan" in rp, "Repair prompt must include length target and alt_plan")

    # Seed scripts_B_progress.jsonl with colliding SC_V2_D03_B & SC_V2_D09_B
    sc_d03 = _mk_mock_script(bp_by_key[("V2_D03", "B")], duo_by_id["V2_D03"], 103)
    sc_d09_colliding = dict(sc_d03, script_id="SC_V2_D09_B", duo_id="V2_D09", topic_leaf_id=bp_by_key[("V2_D09", "B")]["topic_leaf_id"])
    prog_path = out_root / "PRIVATE_SOURCE" / "scripts_B_progress.jsonl"
    _append_jsonl_lf(prog_path, sc_d03)
    _append_jsonl_lf(prog_path, sc_d09_colliding)
    orig_lines = prog_path.read_text(encoding="utf-8").splitlines()

    done = _generate_scripts_for_round(
        out_root, "B", ["V2_D03", "V2_D09"], "gen_scripts_b", "gemini-4-helium", 8192, 250, True, past_scripts=[]
    )
    after_lines = prog_path.read_text(encoding="utf-8").splitlines()
    _expect(after_lines[:2] == orig_lines and len(after_lines) == 3, f"Progress JSONL must be append-only (2->3), got {len(after_lines)}")
    _expect(done["V2_D03"]["script_text"] == sc_d03["script_text"], "Non-target V2_D03 must remain untouched")
    _expect(done["V2_D09"]["script_text"] != sc_d09_colliding["script_text"], "Target V2_D09 must be repaired")

    sc_doc = json.loads((out_root / "PRIVATE_SOURCE" / "scripts_B.json").read_text(encoding="utf-8"))
    repairs = sc_doc.get("cdoi_repairs") or []
    _expect(len(repairs) == 1 and repairs[0]["duo_id"] == "V2_D09" and repairs[0]["conflict_type"] == "NEW", f"Bad repairs: {repairs}")
    _expect(repairs[0]["slot_id"] == "REPAIR_B_V2_D09_1" and repairs[0]["used_alt_plan_index"] == 1, f"Bad repair slot: {repairs}")

    ledger_rows = _read_jsonl(out_root / "PRIVATE_KEY" / "budget_checkpoint_private.jsonl")
    sr_rows = [r for r in ledger_rows if r.get("pool") == "script_repair"]
    _expect(len(sr_rows) == 1 and sr_rows[0]["slot_id"] == "REPAIR_B_V2_D09_1", f"Expected 1 script_repair ledger row, got {sr_rows}")


def test_10_cdoi_past_conflict_repairs_only_new_script_and_leaves_past_immutable(tmp_path: pathlib.Path) -> None:
    out_root = tmp_path / "cdoi_past_repair"
    base_args = ["--out-root", str(out_root), "--seed", "20270101", "--dry-run"]
    _expect(main(["--mode", "init-preflight", *base_args]) == 0, "init-preflight failed")
    _expect(main(["--mode", "qualify", *base_args]) == 0, "qualify failed")
    _expect(main(["--mode", "generate-blueprints", *base_args]) == 0, "generate-blueprints failed")

    reg = json.loads((out_root / "PRIVATE_KEY" / "duo_registry.json").read_text(encoding="utf-8"))
    duo_by_id = {d["duo_id"]: d for d in reg["duos"]}
    bps = json.loads((out_root / "PRIVATE_SOURCE" / "blueprints_48.json").read_text(encoding="utf-8"))["blueprints"]
    bp_by_key = {(b["duo_id"], b["slot_round"]): b for b in bps}

    past_sc = _mk_mock_script(bp_by_key[("V2_D03", "A")], duo_by_id["V2_D03"], 3)
    past_snapshot = json.dumps([past_sc], ensure_ascii=False, sort_keys=True)

    # Seed new V2_D03 round-B script colliding with past round-A script, plus clean V2_D09 round-B script
    colliding_new = dict(past_sc, script_id="SC_V2_D03_B", slot_round="B", topic_leaf_id=bp_by_key[("V2_D03", "B")]["topic_leaf_id"])
    clean_d09 = _mk_mock_script(bp_by_key[("V2_D09", "B")], duo_by_id["V2_D09"], 109)
    prog_path = out_root / "PRIVATE_SOURCE" / "scripts_B_progress.jsonl"
    _append_jsonl_lf(prog_path, colliding_new)
    _append_jsonl_lf(prog_path, clean_d09)

    past_list = [past_sc]
    done = _generate_scripts_for_round(
        out_root, "B", ["V2_D03", "V2_D09"], "gen_scripts_b", "gemini-4-helium", 8192, 250, True, past_scripts=past_list
    )
    _expect(json.dumps(past_list, ensure_ascii=False, sort_keys=True) == past_snapshot, "Past scripts MUST remain strictly immutable")
    _expect(done["V2_D03"]["script_text"] != colliding_new["script_text"], "New V2_D03 must be repaired against past conflict")
    _expect(done["V2_D09"]["script_text"] == clean_d09["script_text"], "Non-conflicting V2_D09 must remain untouched")

    sc_doc = json.loads((out_root / "PRIVATE_SOURCE" / "scripts_B.json").read_text(encoding="utf-8"))
    repairs = sc_doc.get("cdoi_repairs") or []
    _expect(len(repairs) == 1 and repairs[0]["duo_id"] == "V2_D03" and repairs[0]["conflict_type"] == "PAST", f"Bad past repairs: {repairs}")
