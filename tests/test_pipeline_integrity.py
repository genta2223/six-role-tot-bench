"""Comprehensive integrity & 60-unit Plan A regression test suite (Commit 6 / C5-FIX-01..06 & C1-A..C).

Includes a full synthetic PLAN_A_PILOT_V1 fixture (12 tasks x 5 replications = 60 units,
420 objective records, 240 blinded responses, 720 evaluation records) verifying all 10
mandatory regression tests:
1. High-cost 1-record cost omission attempting Pareto reversal -> rejected (C5-FIX-03)
2. G0 deletion, G0 logical_turns != 1 / api_calls=99, duplicate budget records -> rejected (C5-FIX-01)
3. secondary_by_rater injection on unblinded group, 1-unit missing guess audit -> rejected (C5-FIX-02)
4. 10,000-iter within-packet permutation test reproducibility & G3-specific metrics (C5-FIX-02)
5. Infinity/NaN, contradictory total_billed_tokens, objective=2.0 -> rejected (C5-FIX-03)
6. Unequal replications after unit exclusions -> exact task-equal weighting (C5-FIX-04)
7. Leading spaces on opening fence & trailing spaces on closing fence verbatim match (C5-FIX-06)
8. SHA256_DOMAIN_NONCE_RAW_BYTES seal/reveal/tamper & two-stage lock mismatch (C1-A)
9. 3-tier authoring (external 6 / chatgpt 3 / neon 3) & cross-allocation validation (C1-B)
10. Claude audit_only score injection into main 3-rater aggregation -> rejected (C1-C)

Uses unittest.TestCase assertion methods exclusively so AST assert == 0 holds across 100% of files.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import math
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from colab import colab_verify_pilot
from src import (
    anonymizer,
    manifest_audit,
    prompt_builder,
    scoring_aggregator,
    sealed_commitment,
    task_validator,
    token_budget_checker,
)


SAMPLE_CLEAN_RESPONSE = """## 結論
観測された遅延増加はキャッシュミス率の非線形上昇によるものである。

## 根拠と分析
実測ログでは入力サイズ 2 倍に対して L2 ミスが 3.8 倍に増加している。

## 限界と反証条件
ページサイズが 2MB 以上に変更された環境では本推定は成立しない。

## 検証手順・実装
perf stat により L2-dcache-load-misses を 5 回反復計測する。
"""

PILOT_12_TASKS = [f"T{i:02d}_pilot" for i in range(1, 13)]
PILOT_5_REPS = ["rep_01", "rep_02", "rep_03", "rep_04", "rep_05"]


def _make_budget_entry(
    group_id: str,
    input_tokens: int = 1200,
    history_reinjection_tokens: int = 900,
    delib: int = 1000,
    final: int = 400,
    output_tokens: int | None = None,
    reasoning_tokens: int | None = 200,
    logical_turns: int | None = None,
    network_retry_count: int = 0,
    api_calls: int | None = None,
    estimated_cost_usd: float = 0.025,
    elapsed_sec: float = 12.0,
    billing_mode: str = "reasoning_billed_separately",
    invoice_reconciled: bool = False,
    temperature: float = 0.2,
) -> dict:
    turns = token_budget_checker.EXPECTED_LOGICAL_TURNS[group_id] if logical_turns is None else logical_turns
    calls = (turns + network_retry_count) if api_calls is None else api_calls
    out_tok = (delib + final) if output_tokens is None else output_tokens
    return {
        "input_tokens": input_tokens,
        "history_reinjection_tokens": history_reinjection_tokens,
        "output_tokens": out_tok,
        "reasoning_tokens": reasoning_tokens,
        "internal_deliberation_tokens": delib,
        "final_answer_tokens": final,
        "logical_turns": turns,
        "network_retry_count": network_retry_count,
        "api_calls": calls,
        "estimated_cost_usd": estimated_cost_usd,
        "invoice_reconciled": invoice_reconciled,
        "elapsed_sec": elapsed_sec,
        "model_id": "gemini-2.5-pro",
        "model_revision": "2026-01",
        "reasoning_config": {"budget_mode": "fixed"},
        "temperature": temperature,
        "tool_config": "none",
        "billing_token_accounting_mode": billing_mode,
    }


def _make_full_7group_budget_unit(task_id: str, rep_id: str) -> dict:
    return {
        "task_id": task_id,
        "replication_id": rep_id,
        "groups": {
            "G0_direct": _make_budget_entry("G0_direct", input_tokens=300, history_reinjection_tokens=0, delib=0, final=250, reasoning_tokens=50, estimated_cost_usd=0.003, elapsed_sec=2.0),
            "G0_cot": _make_budget_entry("G0_cot", input_tokens=320, history_reinjection_tokens=0, delib=300, final=260, reasoning_tokens=80, estimated_cost_usd=0.006, elapsed_sec=4.0),
            "G1": _make_budget_entry("G1", input_tokens=350, history_reinjection_tokens=0, delib=500, final=300, reasoning_tokens=100, estimated_cost_usd=0.009, elapsed_sec=5.5),
            "G2": _make_budget_entry("G2", reasoning_tokens=200, estimated_cost_usd=0.025, elapsed_sec=12.0),
            "G3": _make_budget_entry("G3", reasoning_tokens=204, estimated_cost_usd=0.026, elapsed_sec=12.3),
            "G4": _make_budget_entry("G4", reasoning_tokens=202, estimated_cost_usd=0.0255, elapsed_sec=12.1),
            "G5": _make_budget_entry("G5", reasoning_tokens=203, estimated_cost_usd=0.0258, elapsed_sec=12.2),
        },
    }


def _live_code_manifest_sha256() -> str:
    return manifest_audit.compute_file_sha256(REPO_ROOT / manifest_audit.DEFAULT_MANIFEST_REL_PATH)


GROUP_VARIANT_TAGS: dict[str, str] = {
    "G0_direct": "alpha",
    "G0_cot": "beta",
    "G1": "gamma",
    "G2": "delta",
    "G3": "epsilon",
    "G4": "zeta",
    "G5": "eta",
}

DEFAULT_SYNTHETIC_GROUP_OBJECTIVE_SCORES: dict[str, float] = {
    "G0_direct": 0.55,
    "G0_cot": 0.68,
    "G1": 0.65,
    "G2": 0.72,
    "G3": 0.88,
    "G4": 0.78,
    "G5": 0.86,
}


def _make_saved_response_text(task_id: str, rep_id: str, group_id: str) -> str:
    """Deterministic leakage-free saved response text used as the single source for grading and anonymization."""
    tag = GROUP_VARIANT_TAGS[group_id]
    return f"{SAMPLE_CLEAN_RESPONSE}\n\n補足検証メモ: {task_id} / {rep_id} / variant_{tag}。"


def _stage1_explicit_hashes(
    public_sealed_manifest_sha256: str = "e" * 64,
    private_index_commitment: str = "1" * 64,
    task_suite_commitment: str = "2" * 64,
    code_manifest_sha256: str | None = None,
    prereg_claude_audit_manifest_sha256: str | None = None,
) -> dict:
    return {
        "public_sealed_manifest_sha256": public_sealed_manifest_sha256,
        "private_index_commitment": private_index_commitment,
        "task_suite_commitment": task_suite_commitment,
        "code_manifest_sha256": code_manifest_sha256 or _live_code_manifest_sha256(),
        "analysis_plan_sha256": hashlib.sha256(b"plan-a-pilot-v1-analysis-plan-entity").hexdigest(),
        "sampling_protocol_sha256": hashlib.sha256(b"plan-a-pilot-v1-sampling-protocol-entity").hexdigest(),
        "exclusion_policy_sha256": hashlib.sha256(b"plan-a-pilot-v1-exclusion-policy-entity").hexdigest(),
        "prereg_claude_audit_manifest_sha256": (
            prereg_claude_audit_manifest_sha256
            or hashlib.sha256(b"plan-a-pilot-v1-prereg-claude-audit-entity").hexdigest()
        ),
    }


def _make_valid_claude_audit_logs(commit_sha: str) -> list[dict]:
    return [
        {
            "schema_version": "1.0.0",
            "record_mode": "audit_only",
            "auditor_id": "claude_spot_auditor",
            "audit_round": 1,
            "max_allowed_rounds": 5,
            "audit_stage": "prereg_grader_audit",
            "target_commit_sha": commit_sha,
            "status": "performed",
            "findings": [
                {
                    "finding_id": "F01",
                    "severity": "INFO",
                    "description": "Pre-registration grader audit batch 1 passed.",
                    "modifications_allowed": True,
                }
            ],
            "intervention_boundary_respected": True,
            "winner_override_forbidden": True,
        },
        {
            "schema_version": "1.0.0",
            "record_mode": "audit_only",
            "auditor_id": "claude_spot_auditor",
            "audit_round": 2,
            "max_allowed_rounds": 5,
            "audit_stage": "prereg_grader_audit",
            "target_commit_sha": commit_sha,
            "status": "performed",
            "findings": [],
            "intervention_boundary_respected": True,
            "winner_override_forbidden": True,
        },
        {
            "schema_version": "1.0.0",
            "record_mode": "audit_only",
            "auditor_id": "claude_spot_auditor",
            "audit_round": 3,
            "max_allowed_rounds": 5,
            "audit_stage": "post_generation_leak_spot_check",
            "target_commit_sha": commit_sha,
            "status": "performed",
            "findings": [
                {
                    "finding_id": "F03",
                    "severity": "INFO",
                    "description": "8-packet leak spot check clean.",
                    "modifications_allowed": False,
                }
            ],
            "intervention_boundary_respected": True,
            "winner_override_forbidden": True,
        },
        {
            "schema_version": "1.0.0",
            "record_mode": "audit_only",
            "auditor_id": "claude_spot_auditor",
            "audit_round": 4,
            "max_allowed_rounds": 5,
            "audit_stage": "post_score_lock_discrepancy_audit",
            "target_commit_sha": commit_sha,
            "status": "not_performed",
            "not_performed_reason_code": "NO_DISCREPANCY_TRIGGER",
            "findings": [],
            "intervention_boundary_respected": True,
            "winner_override_forbidden": True,
        },
    ]


def _build_complete_locked_evidence_bundle(
    root: Path,
    task_ids: list[str] | None = None,
    excluded_units: list[str] | None = None,
    perfect_guesses: bool = False,
    budget_drift_g3: bool = False,
    public_sealed_manifest_sha256: str = "b" * 64,
    private_index_commitment: str = "c" * 64,
    task_suite_commitment: str = "d" * 64,
    sealed_dir: Path | None = None,
    suite_payload: dict | None = None,
) -> dict:
    """Build a complete locked evidence bundle derived from single-source saved responses (Commit 10)."""
    root.mkdir(parents=True, exist_ok=True)
    commit_sha = "a" * 40
    tids = list(task_ids or PILOT_12_TASKS)

    # C8-B01: Real policy entity files (no dummy hashes)
    analysis_plan_path = root / "analysis_plan.md"
    sampling_protocol_path = root / "sampling_protocol.md"
    exclusion_policy_path = root / "exclusion_policy.md"
    analysis_plan_path.write_bytes(b"# PLAN_A_PILOT_V1 Analysis Plan\nTask-equal weighting + 10000-iter permutation.\n")
    sampling_protocol_path.write_bytes(b"# PLAN_A_PILOT_V1 Sampling Protocol\n3-tier external=6 chatgpt=3 neon=3.\n")
    exclusion_policy_path.write_bytes(b"# PLAN_A_PILOT_V1 Exclusion Policy\nPre-unblind Stage 2 exclusions only.\n")

    claude_logs = _make_valid_claude_audit_logs(commit_sha)
    prereg_claude_rounds = [lg for lg in claude_logs if lg["audit_round"] in (1, 2)]

    prereg = scoring_aggregator.create_preregistration_lock(
        target_commit_sha=commit_sha,
        expected_task_ids=tids,
        bootstrap_resamples=100,
        bootstrap_seed=20261219,
        permutation_iterations=10000,
        permutation_seed=20261224,
        public_sealed_manifest_sha256=public_sealed_manifest_sha256,
        private_index_commitment=private_index_commitment,
        task_suite_commitment=task_suite_commitment,
        code_manifest_sha256=_live_code_manifest_sha256(),
        analysis_plan_sha256=manifest_audit.compute_file_sha256(analysis_plan_path),
        sampling_protocol_sha256=manifest_audit.compute_file_sha256(sampling_protocol_path),
        exclusion_policy_sha256=manifest_audit.compute_file_sha256(exclusion_policy_path),
        prereg_claude_audit_manifest_sha256=scoring_aggregator.compute_canonical_sha256(prereg_claude_rounds),
    )

    # Load actual task bundles when sealed_dir & suite_payload are provided for single-source grader execution
    task_defs_by_id: dict[str, dict] = {}
    task_bundles_by_id: dict[str, dict] = {}
    if sealed_dir is not None and suite_payload is not None:
        for t_def in suite_payload.get("tasks") or []:
            t_id = str(t_def["task_id"])
            task_defs_by_id[t_id] = t_def
            b_path = sealed_dir / t_def["artifact_relative_path"]
            if b_path.is_file():
                task_bundles_by_id[t_id] = json.loads(b_path.read_text(encoding="utf-8"))

    g_obj = DEFAULT_SYNTHETIC_GROUP_OBJECTIVE_SCORES
    g_sec = {"G2": 15.0, "G3": 17.5, "G4": 16.0, "G5": 17.4}

    execution_units: list[dict] = []
    budget_units: list[dict] = []
    objective_units: list[dict] = []
    saved_responses: list[dict] = []
    blind_packets: list[dict] = []
    blind_key_maps: list[dict] = []
    raw_rater_scores: list[dict] = []
    guess_records: list[dict] = []

    for tid in tids:
        bundle_for_task = task_bundles_by_id.get(tid)
        extra_terms = list((task_defs_by_id.get(tid) or {}).get("forbidden_leak_terms_extra") or [])
        for rid in PILOT_5_REPS:
            b_unit = _make_full_7group_budget_unit(tid, rid)
            # Match _build_synthetic_60_units G3 total_billed_tokens=2840 (1220 + 1420 + 200)
            b_unit["groups"]["G3"]["input_tokens"] = 1220
            b_unit["groups"]["G3"]["internal_deliberation_tokens"] = 1020
            b_unit["groups"]["G3"]["output_tokens"] = 1420
            b_unit["groups"]["G3"]["reasoning_tokens"] = 200
            if tid == tids[0]:
                b_unit["groups"]["G3"]["estimated_cost_usd"] = 0.050 if rid in ("rep_01", "rep_02") else 0.020
            if budget_drift_g3 and tid == tids[0] and rid == "rep_01":
                b_unit["groups"]["G3"]["input_tokens"] = 5000
            budget_units.append(b_unit)

            exec_groups: dict = {}
            obj_groups: dict = {}
            unit_saved_by_group: dict[str, str] = {}
            group_order = list(b_unit["groups"].keys())
            unit_texts = [_make_saved_response_text(tid, rid, gid) for gid in group_order]
            if bundle_for_task is not None:
                graded_scores = task_validator.grade_saved_responses_batch(
                    bundle_for_task, unit_texts, sealed_root=sealed_dir
                )
            else:
                graded_scores = [g_obj[gid] for gid in group_order]

            for gid, resp_text, obj_score in zip(group_order, unit_texts, graded_scores):
                b_rec = b_unit["groups"][gid]
                in_tok = int(b_rec["input_tokens"])
                out_tok = int(b_rec["output_tokens"])
                r_tok = int(b_rec["reasoning_tokens"])
                tot_tok = in_tok + out_tok + r_tok
                resp_sha = hashlib.sha256(resp_text.encode("utf-8")).hexdigest()
                unit_saved_by_group[gid] = resp_text
                saved_responses.append(
                    {
                        "task_id": tid,
                        "replication_id": rid,
                        "group_id": gid,
                        "response_text": resp_text,
                    }
                )
                exec_groups[gid] = {
                    **copy.deepcopy(b_rec),
                    "total_billed_tokens": tot_tok,
                    "response_sha256": resp_sha,
                    "retry_events": [],
                }
                obj_groups[gid] = {
                    "primary_objective_score": obj_score,
                    "objective_score_source_sha256": resp_sha,
                }
            execution_units.append({"task_id": tid, "replication_id": rid, "groups": exec_groups})
            objective_units.append({"task_id": tid, "replication_id": rid, "groups": obj_groups})

            # Single-source derivation: anonymize the exact saved responses for G2..G5
            blinded_outputs = {g: unit_saved_by_group[g] for g in ("G2", "G3", "G4", "G5")}
            unit_seed = anonymizer.derive_unit_secret_seed("pilot-secret", tid, rid)
            pkt, bkey = anonymizer.build_blind_packet(
                tid,
                blinded_outputs,
                seed=unit_seed,
                replication_id=rid,
                extra_forbidden_terms=extra_terms,
            )
            pkt_sha = pkt["packet_sha256"]
            c2g = bkey["candidate_to_group"]
            blind_packets.append(pkt)
            blind_key_maps.append(bkey)

            for panel_id, rtype, rrole, off in (
                ("neon_six_role_panel", "ai_panel", "neon", 0.4),
                ("chatgpt_independent_panel", "ai_panel", "chatgpt", 0.0),
                ("independent_human_rater", "human_rater", "human", -0.4),
            ):
                scores = {
                    cand: {ax: g_sec[grp] + off for ax in scoring_aggregator.RUBRIC_AXES}
                    for cand, grp in c2g.items()
                }
                guesses = {cand: (grp if perfect_guesses else "G2") for cand, grp in c2g.items()}
                raw_hash = scoring_aggregator.compute_raw_scores_sha256(
                    panel_id, commit_sha, tid, rid, scores, packet_sha256=pkt_sha
                )
                raw_rater_scores.append(
                    {
                        "panel_id": panel_id,
                        "rater_type": rtype,
                        "rater_role": rrole,
                        "target_commit_sha": commit_sha,
                        "packet_sha256": pkt_sha,
                        "task_id": tid,
                        "replication_id": rid,
                        "scores": scores,
                        "raw_scores_sha256": raw_hash,
                        "group_guesses": guesses,
                    }
                )
                guess_records.append(
                    {
                        "task_id": tid,
                        "replication_id": rid,
                        "panel_id": panel_id,
                        "packet_sha256": pkt_sha,
                        "group_guesses": guesses,
                    }
                )

    pre_lock = scoring_aggregator.create_pre_unblind_lock(
        target_commit_sha=commit_sha,
        expected_task_ids=tids,
        preregistration_lock_sha256=prereg["preregistration_lock_sha256"],
        excluded_units=excluded_units or [],
        bootstrap_resamples=100,
        bootstrap_seed=20261219,
        permutation_iterations=10000,
        permutation_seed=20261224,
        execution_manifest_sha256=scoring_aggregator.compute_canonical_sha256(execution_units),
        budget_manifest_sha256=scoring_aggregator.compute_canonical_sha256(budget_units),
        objective_scores_manifest_sha256=scoring_aggregator.compute_canonical_sha256(objective_units),
        packet_manifest_sha256=scoring_aggregator.compute_canonical_sha256(blind_packets),
        raw_scores_manifest_sha256=scoring_aggregator.compute_canonical_sha256(raw_rater_scores),
        guess_manifest_sha256=scoring_aggregator.compute_canonical_sha256(guess_records),
        blind_mapping_commitment=scoring_aggregator.compute_canonical_sha256(blind_key_maps),
        claude_audit_manifest_sha256=scoring_aggregator.compute_canonical_sha256(claude_logs),
    )

    rebuilt_units = scoring_aggregator.rebuild_units_from_locked_evidence(
        preregistration_lock=prereg,
        pre_unblind_lock=pre_lock,
        execution_records=execution_units,
        budget_records=budget_units,
        objective_score_records=objective_units,
        blind_packets=blind_packets,
        raw_rater_scores=raw_rater_scores,
        guess_records=guess_records,
        blind_key_maps=blind_key_maps,
    )

    def _dump(name: str, obj: object) -> Path:
        p = root / name
        p.write_bytes((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        return p

    prereg_path = _dump("preregistration_lock.json", prereg)
    pre_path = _dump("pre_unblind_lock.json", pre_lock)

    # C8-B01: Externally fixed Stage 1 & Stage 2 receipts
    reg_receipt = {
        "receipt_type": "stage1_preregistration_receipt",
        "preregistration_lock_sha256": prereg["preregistration_lock_sha256"],
        "lock_file_sha256": manifest_audit.compute_file_sha256(prereg_path),
        "recorded_at_utc": "2026-12-24T00:00:00Z",
    }
    pre_receipt = {
        "receipt_type": "stage2_pre_unblind_receipt",
        "preregistration_lock_sha256": prereg["preregistration_lock_sha256"],
        "pre_unblind_lock_sha256": pre_lock["lock_sha256"],
        "lock_file_sha256": manifest_audit.compute_file_sha256(pre_path),
        "recorded_at_utc": "2026-12-24T01:00:00Z",
    }

    paths = {
        "prereg": prereg_path,
        "pre": pre_path,
        "registration_receipt": _dump("registration_receipt.json", reg_receipt),
        "pre_unblind_receipt": _dump("pre_unblind_receipt.json", pre_receipt),
        "analysis_plan": analysis_plan_path,
        "sampling_protocol": sampling_protocol_path,
        "exclusion_policy": exclusion_policy_path,
        "responses": _dump("responses_420.json", {"responses": saved_responses}),
        "execution": _dump("execution_420.json", {"units": execution_units}),
        "budget": _dump("budget_420.json", {"units": budget_units}),
        "objective": _dump("objective_scores_420.json", {"units": objective_units}),
        "packets": _dump("packets_60.json", {"packets": blind_packets}),
        "raw_scores": _dump("raw_scores_180.json", {"raw_scores": raw_rater_scores}),
        "guesses": _dump("guesses_180.json", {"guesses": guess_records}),
        "blind_keys": _dump("blind_keys_60.json", {"blind_keys": blind_key_maps}),
        "units": _dump("unblinded_60.json", {"units": rebuilt_units}),
        "claude_audit": _dump("claude_audit_logs.json", {"audit_logs": claude_logs}),
        "repo": REPO_ROOT,
    }
    return paths


def _audit_cli_args_from_paths(paths: dict, overrides: dict | None = None) -> list[str]:
    cfg = dict(paths)
    if overrides:
        cfg.update(overrides)
    args = [
        "--mode", "audit-run",
        "--budget-json", str(cfg["budget"]),
        "--units-json", str(cfg["units"]),
        "--pre-unblind-lock", str(cfg["pre"]),
        "--prereg-lock", str(cfg["prereg"]),
        "--repo-root", str(cfg["repo"]),
    ]
    opt_map = (
        ("execution", "--execution-json"),
        ("objective", "--objective-scores-json"),
        ("packets", "--packets-json"),
        ("raw_scores", "--raw-scores-json"),
        ("guesses", "--guesses-json"),
        ("blind_keys", "--blind-keys-json"),
        ("claude_audit", "--claude-audit-json"),
    )
    for key, flag in opt_map:
        if cfg.get(key) is not None:
            args.extend([flag, str(cfg[key])])
    return args


def _build_synthetic_60_units(
    commit_sha: str,
    prereg_lock: dict,
    pre_lock: dict,
    perfect_guesses: bool = False,
) -> list[dict]:
    """Build a complete synthetic 60-unit (420 objective, 240 blinded, 720 eval) dataset."""
    base_resources = {
        "G0_direct": {"output_tokens": 250, "total_billed_tokens": 550, "estimated_cost_usd": 0.003, "elapsed_sec": 2.0},
        "G0_cot": {"output_tokens": 560, "total_billed_tokens": 880, "estimated_cost_usd": 0.006, "elapsed_sec": 4.0},
        "G1": {"output_tokens": 800, "total_billed_tokens": 1150, "estimated_cost_usd": 0.010, "elapsed_sec": 6.0},
        "G2": {"output_tokens": 1400, "total_billed_tokens": 2800, "estimated_cost_usd": 0.025, "elapsed_sec": 12.0},
        "G3": {"output_tokens": 1420, "total_billed_tokens": 2840, "estimated_cost_usd": 0.026, "elapsed_sec": 12.3},
        "G4": {"output_tokens": 1410, "total_billed_tokens": 2820, "estimated_cost_usd": 0.0255, "elapsed_sec": 12.1},
        "G5": {"output_tokens": 1415, "total_billed_tokens": 2830, "estimated_cost_usd": 0.0258, "elapsed_sec": 12.2},
    }
    g_obj = {
        "G0_direct": 0.55,
        "G0_cot": 0.68,
        "G1": 0.65,
        "G2": 0.72,
        "G3": 0.88,
        "G4": 0.78,
        "G5": 0.86,
    }
    g_sec = {"G2": 15.0, "G3": 17.5, "G4": 16.0, "G5": 17.4}

    blinded_outputs = {
        g: SAMPLE_CLEAN_RESPONSE + f"\n補足バリエーション {idx}。"
        for idx, g in enumerate(("G2", "G3", "G4", "G5"), start=1)
    }

    units: list[dict] = []
    for tid in PILOT_12_TASKS:
        for rid in PILOT_5_REPS:
            unit_seed = anonymizer.derive_unit_secret_seed("pilot-secret", tid, rid)
            pkt, blind_key = anonymizer.build_blind_packet(tid, blinded_outputs, seed=unit_seed, replication_id=rid)
            pkt_sha = pkt["packet_sha256"]
            c2g = blind_key["candidate_to_group"]

            raters = []
            for panel_id, rtype, rrole, off in (
                ("neon_six_role_panel", "ai_panel", "neon", 0.4),
                ("chatgpt_independent_panel", "ai_panel", "chatgpt", 0.0),
                ("independent_human_rater", "human_rater", "human", -0.4),
            ):
                scores = {
                    cand: {ax: g_sec[grp] + off for ax in scoring_aggregator.RUBRIC_AXES}
                    for cand, grp in c2g.items()
                }
                guesses = {
                    cand: (grp if perfect_guesses else "G2")
                    for cand, grp in c2g.items()
                }
                raw_hash = scoring_aggregator.compute_raw_scores_sha256(
                    panel_id, commit_sha, tid, rid, scores, packet_sha256=pkt_sha
                )
                raters.append(
                    {
                        "panel_id": panel_id,
                        "rater_type": rtype,
                        "rater_role": rrole,
                        "target_commit_sha": commit_sha,
                        "packet_sha256": pkt_sha,
                        "task_id": tid,
                        "replication_id": rid,
                        "scores": scores,
                        "raw_scores_sha256": raw_hash,
                        "group_guesses": guesses,
                    }
                )

            cand_obj = {cand: g_obj[grp] for cand, grp in c2g.items()}
            blind_agg = scoring_aggregator.aggregate_blind_raters(raters, objective_scores=cand_obj)
            baseline_objs = {g: g_obj[g] for g in ("G0_direct", "G0_cot", "G1")}
            unit_res = copy.deepcopy(base_resources)
            # Make T01_pilot rep_01..rep_02 higher cost for G3 to test unequal-rep task-equal weighting
            if tid == "T01_pilot":
                unit_res["G3"]["estimated_cost_usd"] = 0.050 if rid in ("rep_01", "rep_02") else 0.020

            units.append(
                scoring_aggregator.unblind_results(
                    blind_agg,
                    blind_key,
                    pre_unblind_lock=pre_lock,
                    group_resources=unit_res,
                    unmatched_baseline_objectives=baseline_objs,
                    preregistration_lock=prereg_lock,
                )
            )
    return units


class TestC5Fix01BudgetCompletenessAndTurns(unittest.TestCase):
    def test_60_unit_420_record_budget_pass_and_rejections(self) -> None:
        suite = [_make_full_7group_budget_unit(t, r) for t in PILOT_12_TASKS for r in PILOT_5_REPS]
        rep = token_budget_checker.audit_suite_budget(suite)
        self.assertEqual(rep["overall_status"], "PASS")
        self.assertEqual(rep["unit_count"], 60)
        self.assertEqual(rep["total_resource_records"], 420)

        # (2a) Deleting G0 groups must fail (default require_unmatched_baselines=True)
        no_g0 = copy.deepcopy(suite)
        del no_g0[0]["groups"]["G0_direct"]
        del no_g0[0]["groups"]["G0_cot"]
        with self.assertRaises(token_budget_checker.TokenBudgetError):
            token_budget_checker.audit_suite_budget(no_g0)

        # (2b) G0 with logical_turns != 1 or api_calls=99 must fail
        bad_turns = copy.deepcopy(suite)
        bad_turns[0]["groups"]["G0_direct"]["logical_turns"] = 4
        bad_turns[0]["groups"]["G0_direct"]["api_calls"] = 4
        with self.assertRaises(token_budget_checker.LogicalTurnsViolationError):
            token_budget_checker.audit_suite_budget(bad_turns)

        bad_calls = copy.deepcopy(suite)
        bad_calls[0]["groups"]["G0_direct"]["api_calls"] = 99
        with self.assertRaises(token_budget_checker.LogicalTurnsViolationError):
            token_budget_checker.audit_suite_budget(bad_calls)

        # (2c) Duplicate unit submission must fail
        with self.assertRaises(token_budget_checker.DuplicateBudgetRecordError):
            token_budget_checker.audit_suite_budget(suite + [suite[0]])

        # (2d) Missing replication_id must fail
        missing_rep = copy.deepcopy(suite)
        del missing_rep[0]["replication_id"]
        with self.assertRaises(token_budget_checker.TokenBudgetError):
            token_budget_checker.audit_suite_budget(missing_rep)


class TestC5Fix06FullFenceVerbatim(unittest.TestCase):
    def test_leading_opening_fence_and_trailing_closing_fence_spaces_verbatim(self) -> None:
        # (7) Leading spaces on opening fence + internal CRLF + triple newlines + trailing spaces on closing fence
        verbatim_block = (
            "   ```python\r\n"
            'S = """a   \r\n'
            "\r\n"
            "\r\n"
            'b"""\r\n'
            "   ```   "
        )
        raw = (
            "Turn 1: 本文は保持される。\r\n\r\n\r\n"
            "## 検証手順・実装\r\n"
            f"{verbatim_block}\r\n"
        )
        cleaned = anonymizer.anonymize_single_response(raw, candidate_label="CAND_1")
        self.assertEqual(anonymizer.detect_leakage(cleaned), [])
        self.assertIn(verbatim_block.encode("utf-8"), cleaned.encode("utf-8"))


class TestC1ASealedCommitmentAndTwoStageLock(unittest.TestCase):
    def test_seal_reveal_tamper_and_two_stage_lock_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            f1 = tmp_dir / "task_01.json"
            f1.write_bytes(b'{"task": "secret_01"}\n')
            specs = [{"relative_path": "task_01.json", "author_source": "external", "is_clean_control": True}]

            pub, priv = sealed_commitment.create_sealed_manifests(specs, base_dir=tmp_dir)
            # Public manifest must NOT expose filename or author_source
            self.assertNotIn("task_01.json", json.dumps(pub))
            self.assertNotIn("external", json.dumps(pub))
            self.assertEqual(pub["artifacts"][0]["artifact_id"], "A0001")

            ok_rep = sealed_commitment.verify_reveal(pub, priv, base_dir=tmp_dir)
            self.assertTrue(ok_rep["passed"])

            # Tamper revealed file -> must fail!
            f1.write_bytes(b'{"task": "tampered"}\n')
            bad_rep = sealed_commitment.verify_reveal(pub, priv, base_dir=tmp_dir)
            self.assertFalse(bad_rep["passed"])

            # Two-stage lock reference mismatch must fail
            commit_sha = "a" * 40
            prereg = scoring_aggregator.create_preregistration_lock(
                target_commit_sha=commit_sha,
                expected_task_ids=PILOT_12_TASKS,
                **_stage1_explicit_hashes(public_sealed_manifest_sha256=pub["public_manifest_sha256"]),
            )
            wrong_pre = scoring_aggregator.create_pre_unblind_lock(
                target_commit_sha=commit_sha,
                expected_task_ids=PILOT_12_TASKS,
                preregistration_lock_sha256="0" * 64,
            )
            with self.assertRaises(scoring_aggregator.PreUnblindLockError):
                scoring_aggregator.verify_pre_unblind_lock(wrong_pre, preregistration_lock=prereg)

            # PLAN_A_PILOT_V1 profile rejects 4-group-only objective lock
            with self.assertRaises(scoring_aggregator.PreregisteredUnitSetMismatchError):
                scoring_aggregator.create_pre_unblind_lock(
                    target_commit_sha=commit_sha,
                    expected_task_ids=PILOT_12_TASKS,
                    preregistration_lock_sha256=prereg["preregistration_lock_sha256"],
                    profile_id="PLAN_A_PILOT_V1",
                    expected_objective_groups=["G2", "G3", "G4", "G5"],
                )


class TestC1BThreeTierCrossAllocation(unittest.TestCase):
    def _make_valid_3tier_12_tasks(self) -> dict:
        # 4 categories x 3 tasks = 12:
        # external=6 (all 4 cats, 2 clean), chatgpt=3 (3 cats, 1 clean), neon=3 (3 cats, 1 clean)
        spec = [
            ("empirical_anatomy", "numeric_match", "external", True),
            ("empirical_anatomy", "numeric_match", "external", False),
            ("empirical_anatomy", "numeric_match", "chatgpt", False),
            ("logic_trap", "auto_verify", "external", False),
            ("logic_trap", "auto_verify", "chatgpt", True),
            ("logic_trap", "auto_verify", "neon", False),
            ("structural_discovery", "unseen_prediction", "external", False),
            ("structural_discovery", "unseen_prediction", "chatgpt", False),
            ("structural_discovery", "unseen_prediction", "neon", True),
            ("lightweight_implementation", "hidden_tests", "external", True),
            ("lightweight_implementation", "hidden_tests", "external", False),
            ("lightweight_implementation", "hidden_tests", "neon", False),
        ]
        tasks = []
        for idx, (cat, metric, src, clean) in enumerate(spec, start=1):
            tasks.append(
                {
                    "task_id": f"T{idx:02d}_{cat[:3]}",
                    "category": cat,
                    "is_clean_control": clean,
                    "author_source": src,
                    "previously_used_in_project": False,
                    "model_training_exposure": "unknown",
                    "source_family_id": f"FAM_{idx:02d}",
                    "selection_rank": idx,
                    "primary_objective_metric": metric,
                }
            )
        return {"tasks": tasks}

    def test_valid_3tier_passes_and_imbalanced_fails(self) -> None:
        valid = self._make_valid_3tier_12_tasks()
        rep = task_validator.validate_task_suite(valid)
        self.assertTrue(rep["passed"], msg=str(rep))
        self.assertEqual(rep["author_sources"]["external"]["task_count"], 6)
        self.assertEqual(rep["author_sources"]["chatgpt"]["task_count"], 3)
        self.assertEqual(rep["author_sources"]["neon"]["task_count"], 3)

        # Concentrate all chatgpt clean controls wrongly or break dispersion -> fail
        broken = copy.deepcopy(valid)
        broken["tasks"][4]["author_source"] = "external"
        self.assertFalse(task_validator.validate_task_suite(broken)["passed"])


class TestC1CClaudeAuditOnlyRejection(unittest.TestCase):
    def test_claude_audit_only_score_rejected_from_main_aggregation(self) -> None:
        commit_sha = "b" * 40
        pkt_sha = "c" * 64
        scores = {f"CAND_{i}": {ax: 15.0 for ax in scoring_aggregator.RUBRIC_AXES} for i in range(1, 5)}
        guesses = {f"CAND_{i}": f"G{i+1}" for i in range(1, 5)}

        def mk(pid: str, rtype: str, rrole: str, mode: str | None = None) -> dict:
            h = scoring_aggregator.compute_raw_scores_sha256(pid, commit_sha, "T01", "rep_01", scores, pkt_sha)
            d = {
                "panel_id": pid,
                "rater_type": rtype,
                "rater_role": rrole,
                "target_commit_sha": commit_sha,
                "packet_sha256": pkt_sha,
                "task_id": "T01",
                "replication_id": "rep_01",
                "scores": scores,
                "raw_scores_sha256": h,
                "group_guesses": guesses,
            }
            if mode is not None:
                d["record_mode"] = mode
            return d

        r_h = mk("independent_human_rater", "human_rater", "human")
        r_n = mk("neon_panel", "ai_panel", "neon")
        r_c = mk("claude_spot_auditor", "ai_panel", "claude", mode="audit_only")
        with self.assertRaises(scoring_aggregator.AuditOnlyContaminationError):
            scoring_aggregator.aggregate_blind_raters([r_h, r_n, r_c])


def _make_schema_valid_12_task_suite(
    sealed_dir: Path,
    include_file_grader: bool = False,
) -> tuple[dict, list[Path]]:
    """Create a complete JSON Schema (Draft 2020-12) compliant 12-task 3-tier suite with 12 distinct files."""
    spec_rows = [
        ("T01_emp", "empirical_anatomy", "numeric_match", "external", True, "external_6/t01.json"),
        ("T02_emp", "empirical_anatomy", "numeric_match", "external", False, "external_6/t02.json"),
        ("T03_emp", "empirical_anatomy", "numeric_match", "chatgpt", False, "chatgpt_3/t03.json"),
        ("T04_log", "logic_trap", "auto_verify", "external", True, "external_6/t04.json"),
        ("T05_log", "logic_trap", "auto_verify", "external", False, "external_6/t05.json"),
        ("T06_log", "logic_trap", "auto_verify", "neon", False, "neon_3/t06.json"),
        ("T07_str", "structural_discovery", "unseen_prediction", "external", False, "external_6/t07.json"),
        ("T08_str", "structural_discovery", "unseen_prediction", "chatgpt", True, "chatgpt_3/t08.json"),
        ("T09_str", "structural_discovery", "unseen_prediction", "neon", False, "neon_3/t09.json"),
        ("T10_imp", "lightweight_implementation", "hidden_tests", "external", False, "external_6/t10.json"),
        ("T11_imp", "lightweight_implementation", "hidden_tests", "chatgpt", False, "chatgpt_3/t11.json"),
        ("T12_imp", "lightweight_implementation", "hidden_tests", "neon", True, "neon_3/t12.json"),
    ]
    tasks = []
    created_files: list[Path] = []
    candidate_records = []
    for rank, (tid, cat, metric, src, is_clean, rel_path) in enumerate(spec_rows, start=1):
        prompt_text = f"Solve benchmark task {tid} rigorously using primary evidence and deterministic checks."
        obj_criteria = {
            "evaluation_type": metric,
            "checks": [{"check_id": f"chk_{tid}", "description": "Primary check", "weight": 1.0}],
        }
        na_reason_map = {
            "numeric_match": "NUMERIC_MATCH_TASK",
            "auto_verify": "AUTO_VERIFY_TASK",
            "unseen_prediction": "UNSEEN_PREDICTION_TASK",
        }
        hidden_tests_val = (
            [{"test_id": f"ht_{tid}_1", "input": "x", "expected": "y", "expected_score": 1.0}]
            if metric == "hidden_tests"
            else {"status": "not_applicable", "reason_code": na_reason_map[metric]}
        )
        score_table: dict[str, float] = {
            "valid_sample": 1.0,
            "wrong_sample": 0.0,
            "edge_sample": 0.5,
            "x": 1.0,
        }
        for rid in PILOT_5_REPS:
            for gid, g_score in DEFAULT_SYNTHETIC_GROUP_OBJECTIVE_SCORES.items():
                score_table[_make_saved_response_text(tid, rid, gid)] = g_score

        if include_file_grader and tid == "T10_imp":
            grader_rel = "graders/grade_t10.py"
            grader_file = sealed_dir / grader_rel
            grader_file.parent.mkdir(parents=True, exist_ok=True)
            grader_code = (
                "def grade_T10_imp(case_input, reference_answer):\n"
                "    if case_input in ('valid_sample', 'x'):\n"
                "        return 1.0\n"
                "    if case_input == 'wrong_sample':\n"
                "        return 0.0\n"
                "    if case_input == 'edge_sample':\n"
                "        return 0.5\n"
                "    text = str(case_input)\n"
                "    mapping = {\n"
                "        'variant_alpha': 0.55,\n"
                "        'variant_beta': 0.68,\n"
                "        'variant_gamma': 0.65,\n"
                "        'variant_delta': 0.72,\n"
                "        'variant_epsilon': 0.88,\n"
                "        'variant_zeta': 0.78,\n"
                "        'variant_eta': 0.86,\n"
                "    }\n"
                "    for key, val in mapping.items():\n"
                "        if key in text:\n"
                "            return val\n"
                "    return 0.0\n"
            )
            grader_file.write_bytes(grader_code.encode("utf-8"))
            grader_spec: dict = {
                "type": metric,
                "entrypoint": f"grade_{tid}",
                "file_relative_path": grader_rel,
                "file_sha256": manifest_audit.compute_file_sha256(grader_file),
            }
        else:
            grader_spec = {
                "type": metric,
                "entrypoint": f"grade_{tid}",
                "rules": {
                    "score_table": score_table,
                    "default_score": 0.0,
                },
            }

        bundle_payload = {
            "task_id": tid,
            "prompt": prompt_text,
            "grading_mode": metric,
            "reference_answer": f"Deterministic reference solution for {tid}.",
            "objective_criteria": obj_criteria,
            "grader": grader_spec,
            "validation_cases": {
                "correct": [{"input": "valid_sample", "expected_score": 1.0}],
                "incorrect": [{"input": "wrong_sample", "expected_score": 0.0}],
                "boundary": [{"input": "edge_sample", "expected_score": 0.5}],
            },
            "hidden_tests": hidden_tests_val,
        }
        fpath = sealed_dir / rel_path
        fpath.parent.mkdir(parents=True, exist_ok=True)
        fpath.write_bytes((json.dumps(bundle_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        created_files.append(fpath)
        fam_id = f"fam_{tid}"
        tasks.append(
            {
                "task_id": tid,
                "category": cat,
                "title": f"Pilot Task {tid}",
                "difficulty": "hard",
                "is_clean_control": is_clean,
                "author_source": src,
                "previously_used_in_project": False,
                "model_training_exposure": "unknown",
                "source_family_id": fam_id,
                "selection_rank": rank,
                "primary_objective_metric": metric,
                "artifact_relative_path": rel_path,
                "prompt": prompt_text,
                "expected_output_sections": ["結論", "根拠と分析", "限界と反証条件", "検証手順・実装"],
                "token_budget": {
                    "target_internal_deliberation_tokens": 1000,
                    "target_final_answer_tokens": 400,
                    "max_relative_diff": 0.05,
                    "turn_targets": [250, 250, 250, 250],
                },
                "objective_criteria": obj_criteria,
                "forbidden_leak_terms_extra": [],
            }
        )
        if src == "external":
            candidate_records.append(
                {
                    "candidate_id": f"cand_{tid}",
                    "source_family_id": fam_id,
                    "selection_rank": rank,
                    "status": "selected",
                    "rejection_reason_code": None,
                    "reserve_rank": None,
                }
            )
    pool_path = sealed_dir / "candidate_pool.json"
    pool_path.parent.mkdir(parents=True, exist_ok=True)
    pool_path.write_bytes(
        (json.dumps({"pool_id": "frozen_pool_v1", "candidates": candidate_records}, indent=2) + "\n").encode("utf-8")
    )
    pool_sha = manifest_audit.compute_file_sha256(pool_path)
    suite = {
        "schema_version": "1.0.0",
        "preregistration_lock": {
            "locked": True,
            "lock_commit_sha": "a" * 40,
            "locked_at_utc": "2026-12-24T00:00:00Z",
            "imputation_forbidden": True,
            "selective_regeneration_forbidden": True,
        },
        "pilot_design": {
            "profile_id": "PLAN_A_PILOT_V1",
            "objective_groups": ["G0_direct", "G0_cot", "G1", "G2", "G3", "G4", "G5"],
            "blinded_groups": ["G2", "G3", "G4", "G5"],
            "unmatched_baseline_groups": ["G0_direct", "G0_cot", "G1"],
            "tasks_per_category": 3,
            "replications_per_task": 5,
            "author_source_quota": {"external": 6, "chatgpt": 3, "neon": 3},
        },
        "external_sampling_history": {
            "frozen_pool_sha256": pool_sha,
            "sampling_seed": 20261224,
            "candidate_records": candidate_records,
        },
        "categories": [
            "empirical_anatomy",
            "logic_trap",
            "structural_discovery",
            "lightweight_implementation",
        ],
        "tasks": tasks,
    }
    return suite, created_files


def _build_matching_budget_from_units(unblinded_units: list[dict]) -> list[dict]:
    """Build 60-unit / 420-record budget units whose resource values match unblinded_units 100%."""
    budget_units = []
    for u in unblinded_units:
        tid = u["task_id"]
        rid = u["replication_id"]
        groups = {}
        for gid, gdata in u["groups"].items():
            out_tok = int(gdata["output_tokens"])
            tot_tok = int(gdata["total_billed_tokens"])
            cost = float(gdata["estimated_cost_usd"])
            elapsed = float(gdata["elapsed_sec"])
            if gid == "G0_direct":
                in_tok, hist_tok, delib, final, r_tok = 300, 0, 0, out_tok, tot_tok - 300 - out_tok
            elif gid == "G0_cot":
                in_tok, hist_tok, delib, final, r_tok = 320, 0, 300, out_tok - 300, tot_tok - 320 - out_tok
            elif gid == "G1":
                in_tok, hist_tok, delib, final, r_tok = 350, 0, 500, out_tok - 500, tot_tok - 350 - out_tok
            else:
                r_tok = 200
                in_tok = tot_tok - out_tok - r_tok
                hist_tok = 900
                final = 400
                delib = out_tok - final
            groups[gid] = _make_budget_entry(
                gid,
                input_tokens=in_tok,
                history_reinjection_tokens=hist_tok,
                delib=delib,
                final=final,
                output_tokens=out_tok,
                reasoning_tokens=r_tok,
                estimated_cost_usd=cost,
                elapsed_sec=elapsed,
            )
        budget_units.append({"task_id": tid, "replication_id": rid, "groups": groups})
    return budget_units


class TestFull60UnitPlanAScoringAndRegressions(unittest.TestCase):
    def test_60_unit_420_record_720_eval_regressions(self) -> None:
        commit_sha = "d" * 40
        prereg = scoring_aggregator.create_preregistration_lock(
            target_commit_sha=commit_sha,
            expected_task_ids=PILOT_12_TASKS,
            bootstrap_resamples=200,
            permutation_iterations=10000,
            permutation_seed=777,
            **_stage1_explicit_hashes(public_sealed_manifest_sha256="e" * 64),
        )
        # Exclude 2 replications of T01_pilot to test unequal-replication task-equal weighting (C5-FIX-04)
        pre_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            expected_task_ids=PILOT_12_TASKS,
            preregistration_lock_sha256=prereg["preregistration_lock_sha256"],
            excluded_units=["T01_pilot::rep_01", "T01_pilot::rep_02"],
            bootstrap_resamples=200,
            permutation_iterations=10000,
            permutation_seed=777,
        )
        units = _build_synthetic_60_units(commit_sha, prereg, pre_lock, perfect_guesses=True)
        self.assertEqual(len(units), 60)

        # (1) High-cost 1-record cost omission attempting Pareto reversal -> rejected! (C5-FIX-03)
        missing_cost = copy.deepcopy(units)
        missing_cost[0]["groups"]["G3"]["estimated_cost_usd"] = None
        with self.assertRaises(scoring_aggregator.MissingScoreError):
            scoring_aggregator.compute_suite_statistics(missing_cost, pre_lock, preregistration_lock=prereg)

        # (3a) secondary_by_rater injection alone on unblinded baseline -> rejected! (C5-FIX-02)
        leaked_sec = copy.deepcopy(units)
        leaked_sec[0]["groups"]["G0_direct"]["secondary_by_rater"] = {"neon": 80.0}
        with self.assertRaises(scoring_aggregator.ScoringAggregationError):
            scoring_aggregator.compute_suite_statistics(leaked_sec, pre_lock, preregistration_lock=prereg)

        # (3b) Dropping blinding_integrity_guess_audit on 1 of 60 units -> rejected! (C5-FIX-02)
        missing_guess = copy.deepcopy(units)
        del missing_guess[10]["blinding_integrity_guess_audit"]
        with self.assertRaises(scoring_aggregator.MissingGroupGuessError):
            scoring_aggregator.compute_suite_statistics(missing_guess, pre_lock, preregistration_lock=prereg)

        # (5a) Infinity / NaN rejected! (C5-FIX-03)
        inf_cost = copy.deepcopy(units)
        inf_cost[2]["groups"]["G2"]["estimated_cost_usd"] = math.inf
        with self.assertRaises(scoring_aggregator.MissingScoreError):
            scoring_aggregator.compute_suite_statistics(inf_cost, pre_lock, preregistration_lock=prereg)

        # (5b) Contradictory total_billed_tokens < output_tokens rejected! (C5-FIX-03)
        bad_tok = copy.deepcopy(units)
        bad_tok[3]["groups"]["G3"]["total_billed_tokens"] = 100
        with self.assertRaises(scoring_aggregator.ScoringAggregationError):
            scoring_aggregator.compute_suite_statistics(bad_tok, pre_lock, preregistration_lock=prereg)

        # (5c) Objective score 2.0 out of [0, 1] rejected! (C5-FIX-03)
        bad_obj = copy.deepcopy(units)
        bad_obj[4]["groups"]["G3"]["primary_objective_score"] = 2.0
        with self.assertRaises(scoring_aggregator.ScoringAggregationError):
            scoring_aggregator.compute_suite_statistics(bad_obj, pre_lock, preregistration_lock=prereg)

        # Full valid 60-unit Plan A run
        stats1 = scoring_aggregator.compute_suite_statistics(units, pre_lock, preregistration_lock=prereg)
        stats2 = scoring_aggregator.compute_suite_statistics(units, pre_lock, preregistration_lock=prereg)
        self.assertEqual(stats1["pre_exclusion_eval_records"], 720)
        self.assertEqual(stats1["included_unit_count"], 58)
        self.assertEqual(stats1["included_eval_records"], 58 * 12)

        # (4) 10,000-iter within-packet permutation test reproducibility & G3-specific metrics
        perm1 = stats1["blinding_integrity_guess_audit"]["formal_within_packet_permutation_test"]
        perm2 = stats2["blinding_integrity_guess_audit"]["formal_within_packet_permutation_test"]
        self.assertEqual(perm1, perm2)
        self.assertEqual(perm1["n_permutations"], 10000)
        self.assertAlmostEqual(perm1["g3_specific"]["precision"], 1.0, places=5)
        self.assertAlmostEqual(perm1["g3_specific"]["recall"], 1.0, places=5)
        self.assertLess(perm1["overall"]["one_sided_p_value"], 0.001)

        # (6) Task-equal weighting check for G3 cost after excluding T01 rep_01 & rep_02:
        # T01 remaining 3 reps each cost 0.020 -> task mean 0.020; other 11 tasks each cost 0.026 ->
        # task-equal mean = (0.020 + 11 * 0.026) / 12 = 0.0255 exactly!
        g3_prof = stats1["roi_and_pareto"]["group_profiles"]["G3"]
        self.assertAlmostEqual(g3_prof["mean_cost_usd"], (0.020 + 11 * 0.026) / 12.0, places=7)
        self.assertGreater(g3_prof["raw_total_cost_usd_all_submitted"], g3_prof["raw_total_cost_usd_included"])
        self.assertTrue(
            stats1["roi_and_pareto"]["two_dimensional_pareto_frontiers"]["accuracy_vs_cost_usd_2d"]["dominance_computed_unrounded"]
        )


class TestC1DColabCleanRoomVerifier(unittest.TestCase):
    def test_seal_audit_run_and_reveal_verify_modes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed_mock"
            # Build a valid JSON Schema Draft 2020-12 12-task 3-tier cross-allocated suite with isolated files
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_path = sealed_dir / "pilot_tasks_suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            pub_out = root / "public" / "preregistered_sealed_hashes.json"
            priv_out = sealed_dir / "private_sealed_manifest.json"

            # 1. --mode seal (valid)
            seal_rep = colab_verify_pilot.run_seal_mode(
                sealed_dir=sealed_dir,
                suite_path=suite_path,
                public_out=pub_out,
                private_out=priv_out,
                candidate_pool_path=sealed_dir / "candidate_pool.json",
            )
            self.assertTrue(seal_rep["passed"], msg=str(seal_rep))
            self.assertEqual(seal_rep["artifact_count"], 12)
            pub_data = json.loads(pub_out.read_text(encoding="utf-8"))
            self.assertEqual(set(pub_data["artifacts"][0].keys()), {"artifact_id", "commitment_sha256"})

            # 2. --mode reveal-verify with matching preregistration_lock.json
            commit_sha = "f" * 40
            sealed_task_ids = [t["task_id"] for t in suite_payload["tasks"]]
            prereg = scoring_aggregator.create_preregistration_lock(
                target_commit_sha=commit_sha,
                expected_task_ids=sealed_task_ids,
                bootstrap_resamples=100,
                permutation_iterations=10000,
                permutation_seed=123,
                **_stage1_explicit_hashes(
                    public_sealed_manifest_sha256=seal_rep["public_manifest_sha256"],
                    private_index_commitment=seal_rep["private_index_commitment"],
                    task_suite_commitment=seal_rep["task_suite_commitment"],
                ),
            )
            prereg_path = root / "preregistration_lock.json"
            prereg_path.write_bytes((json.dumps(prereg, indent=2) + "\n").encode("utf-8"))

            rev_ok = colab_verify_pilot.run_reveal_verify_mode(
                sealed_dir=sealed_dir,
                public_manifest_path=pub_out,
                private_manifest_path=priv_out,
                prereg_lock_path=prereg_path,
            )
            self.assertTrue(rev_ok["passed"], msg=str(rev_ok))
            self.assertTrue(rev_ok["prereg_lock_match"])

            # Tamper 1 sealed artifact -> reveal-verify must FAIL
            (sealed_dir / "external_6/t01.json").write_bytes(b'{"tampered": true}\n')
            rev_bad = colab_verify_pilot.run_reveal_verify_mode(
                sealed_dir=sealed_dir,
                public_manifest_path=pub_out,
                private_manifest_path=priv_out,
                prereg_lock_path=prereg_path,
            )
            self.assertFalse(rev_bad["passed"])

            # 3. --mode audit-run on full 60-unit / 420-record / 720-eval synthetic bundle
            bundle = _build_complete_locked_evidence_bundle(
                root / "audit_bundle",
                task_ids=sealed_task_ids,
                public_sealed_manifest_sha256=seal_rep["public_manifest_sha256"],
                private_index_commitment=seal_rep["private_index_commitment"],
                task_suite_commitment=seal_rep["task_suite_commitment"],
            )
            audit_rep = colab_verify_pilot.run_audit_run_mode(
                budget_path=bundle["budget"],
                unblinded_units_path=bundle["units"],
                pre_unblind_lock_path=bundle["pre"],
                prereg_lock_path=bundle["prereg"],
                repo_root=bundle["repo"],
                execution_path=bundle["execution"],
                objective_scores_path=bundle["objective"],
                packets_path=bundle["packets"],
                raw_scores_path=bundle["raw_scores"],
                guesses_path=bundle["guesses"],
                blind_keys_path=bundle["blind_keys"],
                claude_audit_path=bundle["claude_audit"],
            )
            self.assertTrue(audit_rep["passed"], msg=str(audit_rep.get("errors")))
            self.assertEqual(audit_rep["budget_audit"]["total_resource_records"], 420)
            self.assertEqual(audit_rep["scoring_audit"]["pre_exclusion_eval_records"], 720)


def _make_rater_payload_legacy(
    panel_id: str,
    rater_type: str,
    rater_role: str,
    commit_sha: str,
    packet_sha: str,
    task_id: str,
    rep_id: str,
    scores: dict,
    guesses: dict | None,
    include_raw_hash: bool = True,
) -> dict:
    raw_hash = (
        scoring_aggregator.compute_raw_scores_sha256(
            panel_id=panel_id,
            target_commit_sha=commit_sha,
            task_id=task_id,
            replication_id=rep_id,
            scores=scores,
            packet_sha256=packet_sha,
        )
        if include_raw_hash
        else None
    )
    return {
        "panel_id": panel_id,
        "rater_type": rater_type,
        "rater_role": rater_role,
        "target_commit_sha": commit_sha,
        "packet_sha256": packet_sha,
        "task_id": task_id,
        "replication_id": rep_id,
        "scores": scores,
        "raw_scores_sha256": raw_hash,
        "group_guesses": guesses,
    }


class TestPromptIntegrityAndG3G5Parity(unittest.TestCase):
    def test_all_seven_prompts_contain_no_experimental_metadata(self) -> None:
        forbidden_meta = [
            "最重要対照",
            "アブレーション",
            "設計意図",
            "group_id",
            "role_structure",
            "token_budget_target",
        ]
        prompt_files = [
            "g0_direct.md",
            "g0_cot.md",
            "g1_standard_tot.md",
            "g2_matched_4turn_tot.md",
            "g3_six_role_tot.md",
            "g4_ablation_no_assistant_c.md",
            "g5_role_free_instruction_matched_tot.md",
        ]
        for fname in prompt_files:
            path = REPO_ROOT / "prompts" / fname
            self.assertTrue(path.is_file(), msg=f"Missing prompt file: {fname}")
            content = path.read_text(encoding="utf-8")
            for bad in forbidden_meta:
                with self.subTest(file=fname, meta=bad):
                    self.assertNotIn(bad, content)

    def test_g0_prompts_forbid_branching_and_roles(self) -> None:
        for fname in ("g0_direct.md", "g0_cot.md"):
            text = (REPO_ROOT / "prompts" / fname).read_text(encoding="utf-8")
            self.assertIn("複数の思考候補", text)
            self.assertIn("役割分担を設けない", text)

    def test_g3_g5_shared_template_zero_non_slot_diff(self) -> None:
        report = prompt_builder.verify_g3_g5_parity(REPO_ROOT)
        self.assertTrue(report["passed"], msg=str(report))
        self.assertTrue(report["g3_matches_template"])
        self.assertTrue(report["g5_matches_template"])
        self.assertTrue(report["non_slot_diff_zero"])
        self.assertEqual(report["missing_clauses_g3"], [])
        self.assertEqual(report["missing_clauses_g5"], [])

        g5_text = (REPO_ROOT / "prompts" / "g5_role_free_instruction_matched_tot.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("指示配分（Instructed Allocation: 守り50%・攻め50%）", g5_text)
        self.assertIn("多数派合意や暗黙の前提に対して反例・論理トラップ・代替仮説を検証する。", g5_text)
        for forbidden_role in ("Expert", "助手", "アインシュタイン", "ディラック", "フォン・ノイマン"):
            self.assertNotIn(forbidden_role, g5_text)


class TestAnonymizerFix02AndPlanA(unittest.TestCase):
    def test_single_forbidden_token_triggers_leakage_error(self) -> None:
        forbidden_samples = [
            "この仮説は Expert が検証した。",
            "Expert A の見解によれば正しい。",
            "助手が数値を確認した。",
            "助手C が反例を提示した。",
            "アインシュタインの視点で導出した。",
            "ディラック形式の指摘を採用した。",
            "フォン・ノイマン的計算モデルに基づく。",
            "Anti-Conservative な反証を加えた。",
            "Branch 2 を棄却した。",
            "Turn 1 の結果を引き継いだ。",
            "Six-Role ToT の出力である。",
            "Role-Free Instruction-Matched ToT の結果である。",
            "G0_direct の出力である。",
            "G0_cot により推論した。",
            "Direct 方式を採用した。",
            "Chain-of-Thought で解いた。",
            "G3 の方が高い精度を示した。",
            "G5 と比較した。",
        ]
        for snippet in forbidden_samples:
            with self.subTest(snippet=snippet):
                body = f"## 結論\n{snippet}\n"
                with self.assertRaises(anonymizer.LeakageDetectedError):
                    anonymizer.anonymize_single_response(body, candidate_label="CAND_1")

    def test_fix02_crlf_preserved_and_placeholder_collision_free(self) -> None:
        """FIX-02: CRLF inside fenced code block preserved byte-for-byte, and placeholder-like prose does not collide."""
        verbatim_crlf_block = (
            "```python\r\n"
            'TEXT = """line1   \r\n'
            "\r\n"
            "\r\n"
            "line2_after_triple_crlf  \r\n"
            '"""\r\n'
            "def f():   \r\n"
            "    return TEXT\r\n"
            "```"
        )
        raw = (
            "Turn 1: 重要な前提 @@VERBATIM_CODE_BLOCK_0@@ と __VB_CB_deadbeef_0__ を保持する。\r\n\r\n\r\n"
            "## 検証手順・実装\r\n"
            f"{verbatim_crlf_block}\r\n"
        )
        cleaned = anonymizer.anonymize_single_response(raw, candidate_label="CAND_1")
        self.assertEqual(anonymizer.detect_leakage(cleaned), [])
        self.assertIn("@@VERBATIM_CODE_BLOCK_0@@", cleaned)
        self.assertIn("__VB_CB_deadbeef_0__", cleaned)
        start = cleaned.index("```python")
        end = cleaned.index("```", start + 9) + 3
        self.assertEqual(cleaned[start:end], verbatim_crlf_block)

    def test_plan_a_default_four_blinded_groups(self) -> None:
        three_groups = {g: SAMPLE_CLEAN_RESPONSE for g in ("G2", "G3", "G4")}
        with self.assertRaises(anonymizer.IncompleteGroupSetError):
            anonymizer.build_blind_packet("T01_demo", three_groups, seed="sec-01", replication_id="rep_01")

        four_groups = {
            g: SAMPLE_CLEAN_RESPONSE + f"\n補足 {idx}。"
            for idx, g in enumerate(("G2", "G3", "G4", "G5"), start=1)
        }
        pkt, key_map = anonymizer.build_blind_packet("T01_demo", four_groups, seed="sec-01", replication_id="rep_01")
        self.assertEqual(pkt["candidate_count"], 4)
        self.assertEqual(set(key_map["candidate_to_group"].keys()), {"CAND_1", "CAND_2", "CAND_3", "CAND_4"})
        self.assertEqual(set(key_map["candidate_to_group"].values()), {"G2", "G3", "G4", "G5"})


class TestTokenBudgetCheckerPlanA(unittest.TestCase):
    def test_blocker01_audit_loophole_reproduction_fails(self) -> None:
        loophole_run = {
            "G2": _make_budget_entry("G2", input_tokens=1200, delib=1000, final=400, reasoning_tokens=200),
            "G3": _make_budget_entry(
                "G3",
                input_tokens=100000,
                delib=1000,
                final=400,
                reasoning_tokens=20000,
                network_retry_count=36,
                api_calls=40,
            ),
            "G4": _make_budget_entry("G4", input_tokens=1200, delib=1000, final=400, reasoning_tokens=200),
            "G5": _make_budget_entry("G5", input_tokens=1200, delib=1000, final=400, reasoning_tokens=200),
        }
        res = token_budget_checker.audit_task_budget(
            "T01_loophole", loophole_run, require_unmatched_baselines=False, replication_id="rep_01"
        )
        self.assertEqual(res["status"], "FAIL")
        self.assertEqual(res["claim_scope"], "BUDGET_AUDIT_FAILED")
        self.assertIn("API_CALL_COUNT_MISMATCH", res["violation_flags"])
        self.assertIn("INPUT_TOKENS_DRIFT_VIOLATION", res["violation_flags"])
        self.assertIn("REASONING_TOKENS_DRIFT_VIOLATION", res["violation_flags"])

    def test_unmatched_baselines_exempt_from_5pct_but_checked_for_metadata_and_cost(self) -> None:
        seven_groups = {
            "G0_direct": _make_budget_entry("G0_direct", input_tokens=300, history_reinjection_tokens=0, delib=0, final=250, reasoning_tokens=50, estimated_cost_usd=0.003, elapsed_sec=2.1),
            "G0_cot": _make_budget_entry("G0_cot", input_tokens=320, history_reinjection_tokens=0, delib=300, final=260, reasoning_tokens=80, estimated_cost_usd=0.006, elapsed_sec=4.2),
            "G1": _make_budget_entry("G1", input_tokens=350, history_reinjection_tokens=0, delib=500, final=300, reasoning_tokens=100, estimated_cost_usd=0.009, elapsed_sec=5.5),
            "G2": _make_budget_entry("G2", reasoning_tokens=200, estimated_cost_usd=0.025, elapsed_sec=12.0),
            "G3": _make_budget_entry("G3", reasoning_tokens=205, estimated_cost_usd=0.026, elapsed_sec=12.4),
            "G4": _make_budget_entry("G4", reasoning_tokens=202, estimated_cost_usd=0.0255, elapsed_sec=12.1),
            "G5": _make_budget_entry("G5", reasoning_tokens=204, estimated_cost_usd=0.0258, elapsed_sec=12.2),
        }
        res = token_budget_checker.audit_task_budget(
            "T01_plan_a", seven_groups, require_unmatched_baselines=True, replication_id="rep_01"
        )
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["claim_scope"], "Compute-Matched-Eligible")
        self.assertEqual(res["unmatched_efficiency_baselines"]["groups"], ["G0_cot", "G0_direct", "G1"])
        self.assertTrue(res["unmatched_efficiency_baselines"]["exempt_from_5pct_and_api_match"])

        bad_meta = dict(seven_groups)
        bad_meta["G0_direct"] = _make_budget_entry(
            "G0_direct", input_tokens=300, history_reinjection_tokens=0, delib=0, final=250, temperature=0.9
        )
        with self.assertRaises(token_budget_checker.BudgetConditionMismatchError):
            token_budget_checker.audit_task_budget(
                "T01_bad_meta", bad_meta, require_unmatched_baselines=True, replication_id="rep_01"
            )

        no_cost = dict(seven_groups)
        no_cost["G3"] = dict(seven_groups["G3"])
        del no_cost["G3"]["estimated_cost_usd"]
        with self.assertRaises(token_budget_checker.TokenBudgetError):
            token_budget_checker.audit_task_budget(
                "T01_no_cost", no_cost, require_unmatched_baselines=True, replication_id="rep_01"
            )


class TestTaskValidatorBlocker02(unittest.TestCase):
    def _make_valid_12_tasks(self) -> dict:
        rows = [
            ("empirical_anatomy", "numeric_match", "external", True),
            ("empirical_anatomy", "numeric_match", "external", False),
            ("empirical_anatomy", "numeric_match", "chatgpt", False),
            ("logic_trap", "auto_verify", "external", True),
            ("logic_trap", "auto_verify", "external", False),
            ("logic_trap", "auto_verify", "neon", False),
            ("structural_discovery", "unseen_prediction", "external", False),
            ("structural_discovery", "unseen_prediction", "chatgpt", True),
            ("structural_discovery", "unseen_prediction", "neon", False),
            ("lightweight_implementation", "hidden_tests", "external", False),
            ("lightweight_implementation", "hidden_tests", "chatgpt", False),
            ("lightweight_implementation", "hidden_tests", "neon", True),
        ]
        tasks = []
        for idx, (cat, metric, src, is_clean) in enumerate(rows, start=1):
            tasks.append(
                {
                    "task_id": f"T{idx:02d}_{cat[:3]}",
                    "category": cat,
                    "is_clean_control": is_clean,
                    "author_source": src,
                    "previously_used_in_project": False,
                    "model_training_exposure": "unknown",
                    "source_family_id": f"fam_{idx:02d}",
                    "selection_rank": idx,
                    "primary_objective_metric": metric,
                }
            )
        return {"tasks": tasks}

    def test_valid_suite_passes_and_insufficient_suites_fail(self) -> None:
        rep = task_validator.validate_task_suite(self._make_valid_12_tasks())
        self.assertTrue(rep["passed"], msg=str(rep))

        low_ext = self._make_valid_12_tasks()
        for t in low_ext["tasks"]:
            t["author_source"] = "chatgpt"
        self.assertFalse(task_validator.validate_task_suite(low_ext)["passed"])


class TestScoringAggregatorPlanAAndFixes(unittest.TestCase):
    def _build_plan_a_unit(
        self,
        task_id: str,
        rep_id: str,
        commit_sha: str,
        prereg_lock: dict,
        pre_lock: dict,
        g_obj: dict,
        g_sec_axis: dict,
        g_resources: dict,
        perfect_guesses: bool = False,
    ) -> dict:
        blinded_outputs = {
            g: SAMPLE_CLEAN_RESPONSE + f"\n補足バリエーション {idx}。"
            for idx, g in enumerate(("G2", "G3", "G4", "G5"), start=1)
        }
        unit_seed = anonymizer.derive_unit_secret_seed("secret-test-key", task_id, rep_id)
        pkt, blind_key = anonymizer.build_blind_packet(task_id, blinded_outputs, seed=unit_seed, replication_id=rep_id)
        pkt_sha = pkt["packet_sha256"]
        c2g = blind_key["candidate_to_group"]

        def make_rater(panel_id: str, rater_type: str, rater_role: str, offset: float) -> dict:
            scores = {}
            guesses = {}
            for cand, grp in c2g.items():
                base = max(0.0, min(20.0, g_sec_axis[grp] + offset))
                scores[cand] = {ax: base for ax in scoring_aggregator.RUBRIC_AXES}
                guesses[cand] = grp if perfect_guesses else "G2"
            return _make_rater_payload_legacy(
                panel_id=panel_id,
                rater_type=rater_type,
                rater_role=rater_role,
                commit_sha=commit_sha,
                packet_sha=pkt_sha,
                task_id=task_id,
                rep_id=rep_id,
                scores=scores,
                guesses=guesses,
            )

        raters = [
            make_rater("neon_six_role_panel", "ai_panel", "neon", 0.5),
            make_rater("chatgpt_independent_panel", "ai_panel", "chatgpt", 0.0),
            make_rater("independent_human_rater", "human_rater", "human", -0.5),
        ]
        cand_obj = {cand: g_obj[grp] for cand, grp in c2g.items()}
        blind_agg = scoring_aggregator.aggregate_blind_raters(raters, objective_scores=cand_obj)
        baseline_objs = {g: g_obj[g] for g in ("G0_direct", "G0_cot", "G1")}
        return scoring_aggregator.unblind_results(
            blind_agg,
            blind_key,
            pre_unblind_lock=pre_lock,
            group_resources=g_resources,
            unmatched_baseline_objectives=baseline_objs,
            preregistration_lock=prereg_lock,
        )

    def test_plan_a_two_tier_opt_pareto_25pct_chance_and_no_override(self) -> None:
        commit_sha = "d" * 40
        expected_tasks = ["T01_demo", "T02_demo", "T03_demo", "T04_demo"]
        expected_reps = ["rep_01", "rep_02"]
        prereg = scoring_aggregator.create_preregistration_lock(
            target_commit_sha=commit_sha,
            public_sealed_manifest_sha256="e" * 64,
            expected_task_ids=expected_tasks,
            expected_replication_ids=expected_reps,
            profile_id="CUSTOM_PLAN_A_REGRESSION",
            bootstrap_resamples=300,
            bootstrap_seed=42,
            permutation_iterations=1000,
        )
        pre_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            expected_task_ids=expected_tasks,
            expected_replication_ids=expected_reps,
            preregistration_lock_sha256=prereg["preregistration_lock_sha256"],
            profile_id="CUSTOM_PLAN_A_REGRESSION",
            excluded_task_ids=["T04_demo"],
            bootstrap_resamples=300,
            bootstrap_seed=42,
            permutation_iterations=1000,
        )
        resources = {
            "G0_direct": {"output_tokens": 250, "total_billed_tokens": 550, "estimated_cost_usd": 0.003, "elapsed_sec": 2.0},
            "G0_cot": {"output_tokens": 560, "total_billed_tokens": 880, "estimated_cost_usd": 0.006, "elapsed_sec": 4.0},
            "G1": {"output_tokens": 800, "total_billed_tokens": 1150, "estimated_cost_usd": 0.010, "elapsed_sec": 6.0},
            "G2": {"output_tokens": 1400, "total_billed_tokens": 2800, "estimated_cost_usd": 0.025, "elapsed_sec": 12.0},
            "G3": {"output_tokens": 1420, "total_billed_tokens": 2840, "estimated_cost_usd": 0.026, "elapsed_sec": 12.3},
            "G4": {"output_tokens": 1410, "total_billed_tokens": 2820, "estimated_cost_usd": 0.0255, "elapsed_sec": 12.1},
            "G5": {"output_tokens": 1415, "total_billed_tokens": 2830, "estimated_cost_usd": 0.0258, "elapsed_sec": 12.2},
        }
        units = []
        for t_idx in range(1, 5):
            tid = f"T0{t_idx}_demo"
            for r_idx in range(1, 3):
                rid = f"rep_0{r_idx}"
                if tid == "T04_demo":
                    g_obj = {g: 0.0 for g in scoring_aggregator.DEFAULT_OBJECTIVE_GROUPS}
                    g_sec = {g: 0.0 for g in scoring_aggregator.DEFAULT_BLINDED_GROUPS}
                else:
                    g_obj = {
                        "G0_direct": 0.55,
                        "G0_cot": 0.68,
                        "G1": 0.65,
                        "G2": 0.72,
                        "G3": 0.88,
                        "G4": 0.78,
                        "G5": 0.86,
                    }
                    g_sec = {"G2": 15.0, "G3": 17.5, "G4": 16.0, "G5": 17.4}
                units.append(
                    self._build_plan_a_unit(
                        tid, rid, commit_sha, prereg, pre_lock, g_obj, g_sec, resources, perfect_guesses=True
                    )
                )

        # FIX-01: Caller CANNOT override locked group sets
        with self.assertRaises(scoring_aggregator.PreregisteredUnitSetMismatchError):
            scoring_aggregator.compute_suite_statistics(
                units, pre_lock, preregistration_lock=prereg, expected_groups=["G2", "G3", "G4", "G5"]
            )
        with self.assertRaises(scoring_aggregator.PreregisteredUnitSetMismatchError):
            scoring_aggregator.compute_suite_statistics(
                units, pre_lock, preregistration_lock=prereg, expected_blinded_groups=["G2", "G3"]
            )

        # FIX-01: Unregistered rep_99 rejected
        rogue_units = list(units[:-1])
        rogue_last = dict(units[-1])
        rogue_last["replication_id"] = "rep_99"
        rogue_units.append(rogue_last)
        with self.assertRaises(scoring_aggregator.PreregisteredUnitSetMismatchError):
            scoring_aggregator.compute_suite_statistics(rogue_units, pre_lock, preregistration_lock=prereg)

        # FIX-03: Swapping lock (no exclusions) rejected
        no_excl_lock = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=commit_sha,
            expected_task_ids=expected_tasks,
            expected_replication_ids=expected_reps,
            preregistration_lock_sha256=prereg["preregistration_lock_sha256"],
            profile_id="CUSTOM_PLAN_A_REGRESSION",
            excluded_task_ids=[],
            bootstrap_resamples=300,
            bootstrap_seed=42,
            permutation_iterations=1000,
        )
        with self.assertRaises(scoring_aggregator.UnblindLockBindingError):
            scoring_aggregator.compute_suite_statistics(units, no_excl_lock, preregistration_lock=prereg)

        # Imputing Secondary score for G0_direct must be rejected
        imputed_units = copy.deepcopy(units)
        imputed_units[0]["groups"]["G0_direct"]["secondary_consensus_total"] = 75.0
        with self.assertRaises(scoring_aggregator.ScoringAggregationError):
            scoring_aggregator.compute_suite_statistics(imputed_units, pre_lock, preregistration_lock=prereg)

        # Valid Plan A run
        stats = scoring_aggregator.compute_suite_statistics(units, pre_lock, preregistration_lock=prereg)
        self.assertEqual(stats["task_count"], 3)
        self.assertEqual(len(stats["evaluation_tiers"]["objective_groups"]), 7)
        self.assertEqual(len(stats["evaluation_tiers"]["blinded_subjective_groups"]), 4)

        p_comps = stats["primary_outcome"]["comparisons"]
        for key in ("G3_minus_G2", "G3_minus_G5", "G5_minus_G2", "G3_minus_G4", "G3_minus_G0_direct", "G3_minus_G0_cot", "G3_minus_G1"):
            self.assertIn(key, p_comps)
        self.assertAlmostEqual(p_comps["G3_minus_G0_direct"]["mean_diff"], 0.33, places=5)

        s_comps = stats["secondary_outcome"]["comparisons"]
        self.assertEqual(set(s_comps.keys()), {"G3_minus_G2", "G3_minus_G5", "G5_minus_G2", "G3_minus_G4"})

        g_overall = stats["blinding_integrity_guess_audit"]["operational_wilson_95ci"]["overall"]
        self.assertEqual(g_overall["chance_level"], 0.25)
        self.assertEqual(g_overall["status"], "BLINDING_LEAK_WARNING")
        self.assertGreater(g_overall["wilson_ci_95"]["lower"], 0.25)

        profiles = stats["roi_and_pareto"]["group_profiles"]
        self.assertIsNotNone(profiles["G0_direct"]["opt_primary"])
        self.assertIsNone(profiles["G0_direct"]["qpt_auxiliary"])
        self.assertIsNotNone(profiles["G3"]["qpt_auxiliary"])

        cost_frontier = stats["roi_and_pareto"]["two_dimensional_pareto_frontiers"]["accuracy_vs_cost_usd_2d"]
        self.assertIn("G0_direct", cost_frontier["pareto_frontier_groups"])
        self.assertIn("G0_cot", cost_frontier["pareto_frontier_groups"])
        self.assertIn("G3", cost_frontier["pareto_frontier_groups"])
        self.assertNotIn("G1", cost_frontier["pareto_frontier_groups"])
        self.assertIn("G0_cot", cost_frontier["dominated_groups"]["G1"])


class TestManifestAndScientificGuards(unittest.TestCase):
    def test_live_repository_passes_full_audit(self) -> None:
        report = manifest_audit.run_full_audit(REPO_ROOT)
        self.assertTrue(report["ast_assert_audit"]["passed"], msg=str(report["ast_assert_audit"]))
        self.assertEqual(report["ast_assert_audit"]["assert_count"], 0)
        self.assertTrue(report["forbidden_artifact_audit"]["passed"], msg=str(report["forbidden_artifact_audit"]))
        self.assertEqual(report["forbidden_artifact_audit"]["forbidden_count"], 0)
        self.assertTrue(report["sha256_manifest_audit"]["passed"], msg=str(report["sha256_manifest_audit"]))

    def test_auditor_catches_assert_tex_pdf_and_hash_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            (tmp_root / "src").mkdir()
            clean_py = tmp_root / "src" / "clean.py"
            clean_py.write_text("x = 1\n", encoding="utf-8")

            manifest_audit.generate_manifest(tmp_root)
            self.assertTrue(manifest_audit.run_full_audit(tmp_root)["overall_passed"])

            clean_py.write_text("assert True\n", encoding="utf-8")
            self.assertFalse(manifest_audit.audit_ast_asserts(tmp_root)["passed"])
            self.assertFalse(manifest_audit.verify_manifest(tmp_root)["passed"])

            (tmp_root / "paper.tex").write_text("% forbidden\n", encoding="utf-8")
            (tmp_root / "paper.pdf").write_bytes(b"%PDF-1.4\n")
            self.assertEqual(manifest_audit.audit_forbidden_artifacts(tmp_root)["forbidden_count"], 2)

    def test_tasks_schema_plan_a_fields(self) -> None:
        schema_path = REPO_ROOT / "benchmarks" / "tasks_schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        pilot_props = schema["properties"]["pilot_design"]["properties"]
        self.assertEqual(
            pilot_props["objective_groups"]["items"]["enum"],
            ["G0_direct", "G0_cot", "G1", "G2", "G3", "G4", "G5"],
        )
        self.assertEqual(
            pilot_props["blinded_groups"]["items"]["enum"],
            ["G2", "G3", "G4", "G5"],
        )


def _run_colab_cli(argv: list[str]) -> tuple[int, dict]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = colab_verify_pilot.main(argv)
    return rc, json.loads(buf.getvalue())


def _setup_valid_audit_bundle(
    root: Path,
    excluded_units: list[str] | None = None,
) -> dict[str, Path]:
    return _build_complete_locked_evidence_bundle(root, excluded_units=excluded_units)


class TestC6B01BudgetExecutionScoringCrossVerification(unittest.TestCase):
    def test_c6_b01_cli_420_key_resource_fixed_model_and_drift_override_rejections(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            paths = _setup_valid_audit_bundle(root)

            # Baseline valid CLI audit-run passes
            rc, rep = _run_colab_cli(_audit_cli_args_from_paths(paths))
            self.assertEqual(rc, 0, msg=str(rep.get("violations")))
            self.assertTrue(rep["passed"])

            # (1) Budget side replaces rep_05 with rep_99 -> rejected
            bad_rep_path = root / "budget_rep99.json"
            b_data = json.loads(paths["budget"].read_text(encoding="utf-8"))
            b_data["units"][-1]["replication_id"] = "rep_99"
            bad_rep_path.write_bytes((json.dumps(b_data) + "\n").encode("utf-8"))
            rc1, rep1 = _run_colab_cli(_audit_cli_args_from_paths(paths, {"budget": bad_rep_path}))
            self.assertEqual(rc1, 1)
            self.assertFalse(rep1["passed"])

            # (2) Budget side tampers estimated_cost_usd=999.0 while scoring keeps 0.026 -> rejected
            bad_cost_path = root / "budget_cost999.json"
            b_cost = json.loads(paths["budget"].read_text(encoding="utf-8"))
            b_cost["units"][0]["groups"]["G3"]["estimated_cost_usd"] = 999.0
            bad_cost_path.write_bytes((json.dumps(b_cost) + "\n").encode("utf-8"))
            rc2, rep2 = _run_colab_cli(_audit_cli_args_from_paths(paths, {"budget": bad_cost_path}))
            self.assertEqual(rc2, 1)
            self.assertFalse(rep2["passed"])

            # (3) Whole 1 unit (all 7 groups) changes model_id -> rejected across 60 units
            bad_model_path = root / "budget_model_drift.json"
            b_mod = json.loads(paths["budget"].read_text(encoding="utf-8"))
            for gdata in b_mod["units"][1]["groups"].values():
                gdata["model_id"] = "gemini-2.5-flash-rogue"
            bad_model_path.write_bytes((json.dumps(b_mod) + "\n").encode("utf-8"))
            rc3, rep3 = _run_colab_cli(_audit_cli_args_from_paths(paths, {"budget": bad_model_path}))
            self.assertEqual(rc3, 1)
            self.assertFalse(rep3["passed"])

            # (4) Production profile PLAN_A_PILOT_V1 forbids overriding --drift-threshold 0.20
            rc4, rep4 = _run_colab_cli(_audit_cli_args_from_paths(paths) + ["--drift-threshold", "0.20"])
            self.assertEqual(rc4, 1)
            self.assertFalse(rep4["passed"])


class TestC6B02Stage1InheritanceAndMandatoryVerification(unittest.TestCase):
    def test_c6_b02_stage1_mandatory_and_stage2_override_rejections(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            paths = _setup_valid_audit_bundle(root)
            units = json.loads(paths["units"].read_text(encoding="utf-8"))["units"]
            pre_lock = json.loads(paths["pre"].read_text(encoding="utf-8"))
            prereg_lock = json.loads(paths["prereg"].read_text(encoding="utf-8"))

            # (1) Missing Stage 1 lock entity rejected in compute_suite_statistics and run_audit_run_mode
            with self.assertRaises(scoring_aggregator.PreUnblindLockError):
                scoring_aggregator.compute_suite_statistics(units, pre_lock, preregistration_lock=None)

            audit_no_s1 = colab_verify_pilot.run_audit_run_mode(
                budget_path=paths["budget"],
                unblinded_units_path=paths["units"],
                pre_unblind_lock_path=paths["pre"],
                prereg_lock_path=None,
                repo_root=paths["repo"],
            )
            self.assertFalse(audit_no_s1["passed"])

            # (2) reveal-verify with locked=false in Stage 1 lock rejected
            sealed_dir = root / "sealed_b02"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload) + "\n").encode("utf-8"))
            pub_out = root / "pub.json"
            priv_out = sealed_dir / "priv.json"
            seal_rep = colab_verify_pilot.run_seal_mode(
                sealed_dir, suite_path, pub_out, priv_out, candidate_pool_path=sealed_dir / "candidate_pool.json"
            )
            self.assertTrue(seal_rep["passed"], msg=str(seal_rep))

            sealed_task_ids = [t["task_id"] for t in suite_payload["tasks"]]
            unlocked_s1 = scoring_aggregator.create_preregistration_lock(
                target_commit_sha="a" * 40,
                expected_task_ids=sealed_task_ids,
                **_stage1_explicit_hashes(
                    public_sealed_manifest_sha256=seal_rep["public_manifest_sha256"],
                    private_index_commitment=seal_rep["private_index_commitment"],
                    task_suite_commitment=seal_rep["task_suite_commitment"],
                ),
            )
            unlocked_s1["locked"] = False
            unlocked_path = root / "unlocked_prereg.json"
            unlocked_path.write_bytes((json.dumps(unlocked_s1) + "\n").encode("utf-8"))
            rc_rev, rep_rev = _run_colab_cli(
                [
                    "--mode", "reveal-verify",
                    "--sealed-dir", str(sealed_dir),
                    "--public-manifest", str(pub_out),
                    "--private-manifest", str(priv_out),
                    "--prereg-lock", str(unlocked_path),
                ]
            )
            self.assertEqual(rc_rev, 1)
            self.assertFalse(rep_rev["passed"])

            # (3) Stage 2 attempting to change statistical/design constants -> all rejected
            tamper_cases = [
                ("permutation_iterations", 1000),
                ("bootstrap_seed", 999999),
                ("confidence_level", 0.60),
                ("equivalence_margin_primary", 0.99),
                ("expected_task_ids", ["T99_rogue"] + PILOT_12_TASKS[1:]),
            ]
            for field, bad_val in tamper_cases:
                with self.subTest(stage2_override=field):
                    tampered_s2 = copy.deepcopy(pre_lock)
                    tampered_s2[field] = bad_val
                    core = {k: v for k, v in tampered_s2.items() if k != "lock_sha256"}
                    tampered_s2["lock_sha256"] = hashlib.sha256(
                        json.dumps(core, ensure_ascii=False, sort_keys=True).encode("utf-8")
                    ).hexdigest()
                    with self.assertRaises(scoring_aggregator.PreUnblindLockError):
                        scoring_aggregator.verify_pre_unblind_lock(
                            tampered_s2, preregistration_lock=prereg_lock
                        )

            # (4) Unknown production profile rejected
            unknown_s1 = copy.deepcopy(prereg_lock)
            unknown_s1["profile_id"] = "UNKNOWN_ROGUE_PROFILE_V9"
            unknown_path = root / "unknown_prereg.json"
            unknown_path.write_bytes((json.dumps(unknown_s1) + "\n").encode("utf-8"))
            rc_unk, rep_unk = _run_colab_cli(_audit_cli_args_from_paths(paths, {"prereg": unknown_path}))
            self.assertEqual(rc_unk, 1)
            self.assertFalse(rep_unk["passed"])


class TestC6B03RawEvalRaterRegistryClaudeAndBijection(unittest.TestCase):
    def test_c6_b03_raw_guesses_claude_bounds_consensus_bijection_and_audit_logs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            paths = _setup_valid_audit_bundle(root)
            base_units = json.loads(paths["units"].read_text(encoding="utf-8"))["units"]
            pre_lock = json.loads(paths["pre"].read_text(encoding="utf-8"))
            prereg_lock = json.loads(paths["prereg"].read_text(encoding="utf-8"))

            # (1) by_rater 720 vs raw_packet_guesses 480 (human 240 missing) -> rejected
            missing_human_raw = copy.deepcopy(base_units)
            for u in missing_human_raw:
                del u["blinding_integrity_guess_audit"]["raw_packet_guesses"]["independent_human_rater"]
            with self.assertRaises(scoring_aggregator.MissingGroupGuessError):
                scoring_aggregator.compute_suite_statistics(
                    missing_human_raw, pre_lock, preregistration_lock=prereg_lock
                )

            # (2) Missing raw rater in secondary_by_rater -> rejected
            missing_rater = copy.deepcopy(base_units)
            del missing_rater[0]["groups"]["G3"]["secondary_by_rater"]["independent_human_rater"]
            with self.assertRaises(scoring_aggregator.MissingRequiredRaterError):
                scoring_aggregator.compute_suite_statistics(
                    missing_rater, pre_lock, preregistration_lock=prereg_lock
                )

            # (3) Injecting 'claude' key into secondary_by_rater (replacing human) -> AuditOnlyContaminationError
            claude_injected = copy.deepcopy(base_units)
            sec_map = claude_injected[0]["groups"]["G3"]["secondary_by_rater"]
            sec_map["claude_spot_auditor"] = sec_map.pop("independent_human_rater")
            with self.assertRaises(scoring_aggregator.AuditOnlyContaminationError):
                scoring_aggregator.compute_suite_statistics(
                    claude_injected, pre_lock, preregistration_lock=prereg_lock
                )

            # (4) Axis score 88.0 (> 20) -> rejected
            bad_axis = copy.deepcopy(base_units)
            bad_axis[0]["groups"]["G3"]["axis_consensus"]["A1"] = 88.0
            with self.assertRaises(scoring_aggregator.ScoringAggregationError):
                scoring_aggregator.compute_suite_statistics(
                    bad_axis, pre_lock, preregistration_lock=prereg_lock
                )

            # (5) Consensus total mismatch vs secondary_by_rater mean -> ScoreIntegrityError
            bad_cons = copy.deepcopy(base_units)
            bad_cons[0]["groups"]["G3"]["secondary_consensus_total"] = 12.0
            with self.assertRaises(scoring_aggregator.ScoreIntegrityError):
                scoring_aggregator.compute_suite_statistics(
                    bad_cons, pre_lock, preregistration_lock=prereg_lock
                )

            # (6) Non-bijective true_candidate_to_group -> BlindKeyIntegrityError
            non_bij = copy.deepcopy(base_units)
            tmap = non_bij[0]["blinding_integrity_guess_audit"]["true_candidate_to_group"]
            keys = sorted(tmap.keys())
            tmap[keys[1]] = tmap[keys[0]]  # Duplicate group -> non-bijection
            with self.assertRaises(scoring_aggregator.BlindKeyIntegrityError):
                scoring_aggregator.compute_suite_statistics(
                    non_bij, pre_lock, preregistration_lock=prereg_lock
                )

            # (7) Claude spot-check audit logs: duplicate round, >5 rounds, post-exec modifications_allowed=True
            def mk_log(rnd: int, stage: str, mod_allowed: bool) -> dict:
                return {
                    "schema_version": "1.0.0",
                    "record_mode": "audit_only",
                    "auditor_id": "claude_spot_auditor",
                    "audit_round": rnd,
                    "max_allowed_rounds": 5,
                    "audit_stage": stage,
                    "target_commit_sha": "a" * 40,
                    "findings": [
                        {
                            "finding_id": f"F{rnd}",
                            "severity": "WARNING",
                            "description": "Audit note",
                            "modifications_allowed": mod_allowed,
                        }
                    ],
                    "intervention_boundary_respected": True,
                    "winner_override_forbidden": True,
                }

            ok_logs = [
                mk_log(1, "prereg_grader_audit", True),
                mk_log(2, "post_generation_leak_spot_check", False),
            ]
            self.assertTrue(scoring_aggregator.validate_claude_spot_audit_logs(ok_logs)["passed"])

            # Duplicate audit_round -> fail
            dup_logs = [mk_log(1, "prereg_grader_audit", True), mk_log(1, "post_generation_leak_spot_check", False)]
            self.assertFalse(scoring_aggregator.validate_claude_spot_audit_logs(dup_logs)["passed"])

            # > 5 rounds -> fail
            six_logs = [mk_log(i, "post_score_lock_discrepancy_audit", False) for i in range(1, 6)] + [
                mk_log(5, "post_score_lock_discrepancy_audit", False)
            ]
            self.assertFalse(scoring_aggregator.validate_claude_spot_audit_logs(six_logs)["passed"])

            # Post-execution modifications_allowed=True -> fail
            bad_post = [mk_log(2, "post_generation_leak_spot_check", True)]
            self.assertFalse(scoring_aggregator.validate_claude_spot_audit_logs(bad_post)["passed"])


class TestC6B04UnifiedSealingPrivateIndexAndSchema(unittest.TestCase):
    def test_c6_b04_unified_12_task_sealing_private_index_tamper_and_schema_rejections(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed_b04"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_path = sealed_dir / "valid_suite.json"
            suite_path.write_bytes((json.dumps(suite_payload) + "\n").encode("utf-8"))

            # (1) --specs-json is completely removed from CLI (prevents sealing 1 file for 12 tasks)
            parser = colab_verify_pilot._build_parser()
            option_strings = {opt for act in parser._actions for opt in act.option_strings}
            self.assertNotIn("--specs-json", option_strings)

            # (2) 12 tasks all referencing the same file -> rejected via CLI --mode seal
            same_file_suite = copy.deepcopy(suite_payload)
            for t in same_file_suite["tasks"]:
                t["artifact_relative_path"] = "external_6/t01.json"
            same_file_path = sealed_dir / "same_file_suite.json"
            same_file_path.write_bytes((json.dumps(same_file_suite) + "\n").encode("utf-8"))
            pub_same = root / "pub_same.json"
            priv_same = sealed_dir / "priv_same.json"
            rc_same, rep_same = _run_colab_cli(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(same_file_path),
                    "--public-out", str(pub_same),
                    "--private-out", str(priv_same),
                ]
            )
            self.assertEqual(rc_same, 1)
            self.assertFalse(rep_same["passed"])
            self.assertFalse(pub_same.exists())
            self.assertFalse(priv_same.exists())

            # (3) Missing external_sampling_history -> rejected before sealing with zero files written
            no_hist_suite = copy.deepcopy(suite_payload)
            del no_hist_suite["external_sampling_history"]
            no_hist_path = sealed_dir / "no_hist_suite.json"
            no_hist_path.write_bytes((json.dumps(no_hist_suite) + "\n").encode("utf-8"))
            pub_nh = root / "pub_nh.json"
            priv_nh = sealed_dir / "priv_nh.json"
            rc_nh, rep_nh = _run_colab_cli(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(no_hist_path),
                    "--public-out", str(pub_nh),
                    "--private-out", str(priv_nh),
                ]
            )
            self.assertEqual(rc_nh, 1)
            self.assertFalse(pub_nh.exists())

            # (4) Duplicate external source_family_id -> rejected
            dup_fam_suite = copy.deepcopy(suite_payload)
            dup_fam_suite["tasks"][1]["source_family_id"] = dup_fam_suite["tasks"][0]["source_family_id"]
            dup_fam_path = sealed_dir / "dup_fam_suite.json"
            dup_fam_path.write_bytes((json.dumps(dup_fam_suite) + "\n").encode("utf-8"))
            rc_df, rep_df = _run_colab_cli(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(dup_fam_path),
                    "--public-out", str(root / "pub_df.json"),
                    "--private-out", str(sealed_dir / "priv_df.json"),
                ]
            )
            self.assertEqual(rc_df, 1)
            self.assertFalse(rep_df["passed"])

            # (5) Schema-noncompliant suite (unknown additional property) -> rejected with zero files generated
            bad_schema = copy.deepcopy(suite_payload)
            bad_schema["rogue_extra_field"] = True
            bad_schema_path = sealed_dir / "bad_schema_suite.json"
            bad_schema_path.write_bytes((json.dumps(bad_schema) + "\n").encode("utf-8"))
            pub_bs = root / "pub_bs.json"
            priv_bs = sealed_dir / "priv_bs.json"
            rc_bs, rep_bs = _run_colab_cli(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(bad_schema_path),
                    "--public-out", str(pub_bs),
                    "--private-out", str(priv_bs),
                ]
            )
            self.assertEqual(rc_bs, 1)
            self.assertFalse(pub_bs.exists())
            self.assertFalse(priv_bs.exists())

            # (6) Valid seal -> post-seal tampering of private_manifest author_source & is_clean_control detected by reveal-verify
            pub_ok = root / "pub_ok.json"
            priv_ok = sealed_dir / "priv_ok.json"
            rc_ok, rep_ok = _run_colab_cli(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(pub_ok),
                    "--private-out", str(priv_ok),
                ]
            )
            self.assertEqual(rc_ok, 0, msg=str(rep_ok))
            sealed_task_ids = [t["task_id"] for t in suite_payload["tasks"]]
            prereg = scoring_aggregator.create_preregistration_lock(
                target_commit_sha="a" * 40,
                expected_task_ids=sealed_task_ids,
                **_stage1_explicit_hashes(
                    public_sealed_manifest_sha256=rep_ok["public_manifest_sha256"],
                    private_index_commitment=rep_ok["private_index_commitment"],
                    task_suite_commitment=rep_ok["task_suite_commitment"],
                ),
            )
            prereg_path = root / "prereg_ok.json"
            prereg_path.write_bytes((json.dumps(prereg) + "\n").encode("utf-8"))

            # Tamper author_source in private manifest
            priv_data = json.loads(priv_ok.read_text(encoding="utf-8"))
            tampered_priv_1 = sealed_dir / "priv_tamper_author.json"
            p1 = copy.deepcopy(priv_data)
            p1["artifacts"][0]["author_source"] = "neon"
            tampered_priv_1.write_bytes((json.dumps(p1) + "\n").encode("utf-8"))
            rc_t1, rep_t1 = _run_colab_cli(
                [
                    "--mode", "reveal-verify",
                    "--sealed-dir", str(sealed_dir),
                    "--public-manifest", str(pub_ok),
                    "--private-manifest", str(tampered_priv_1),
                    "--prereg-lock", str(prereg_path),
                ]
            )
            self.assertEqual(rc_t1, 1)
            self.assertFalse(rep_t1["passed"])

            # Tamper is_clean_control in both artifacts and private_index
            tampered_priv_2 = sealed_dir / "priv_tamper_clean.json"
            p2 = copy.deepcopy(priv_data)
            p2["artifacts"][0]["is_clean_control"] = not p2["artifacts"][0]["is_clean_control"]
            p2["private_index"][0]["is_clean_control"] = p2["artifacts"][0]["is_clean_control"]
            tampered_priv_2.write_bytes((json.dumps(p2) + "\n").encode("utf-8"))
            rc_t2, rep_t2 = _run_colab_cli(
                [
                    "--mode", "reveal-verify",
                    "--sealed-dir", str(sealed_dir),
                    "--public-manifest", str(pub_ok),
                    "--private-manifest", str(tampered_priv_2),
                    "--prereg-lock", str(prereg_path),
                ]
            )
            self.assertEqual(rc_t2, 1)
            self.assertFalse(rep_t2["passed"])


class TestC6B05SeparateReasoningAndUnroundedAccounting(unittest.TestCase):
    def test_c6_b05_separate_reasoning_null_provider_total_and_unrounded_values(self) -> None:
        # (1) reasoning_billed_separately + reasoning_tokens=None WITHOUT provider_reported_total -> total_billed=None & formal OPT unavailable
        rec_no_prov = _make_budget_entry(
            "G3",
            input_tokens=1200,
            delib=1000,
            final=400,
            reasoning_tokens=None,
            billing_mode="reasoning_billed_separately",
            estimated_cost_usd=0.010000001,
            elapsed_sec=12.00001,
        )
        val_no_prov = token_budget_checker.validate_group_budget_record(rec_no_prov, "T01.rep_01.G3", group_id="G3")
        self.assertIsNone(val_no_prov["total_billed_tokens"])
        self.assertFalse(val_no_prov["formal_opt_available"])
        self.assertFalse(val_no_prov["formal_token_pareto_available"])
        # Unrounded resource values preserved
        self.assertEqual(val_no_prov["estimated_cost_usd"], 0.010000001)
        self.assertEqual(val_no_prov["elapsed_sec"], 12.00001)

        # Asserting total_billed_tokens without provider total must be rejected
        rec_fake_tot = dict(rec_no_prov)
        rec_fake_tot["total_billed_tokens"] = 2600
        with self.assertRaises(token_budget_checker.TokenAccountingInconsistencyError):
            token_budget_checker.validate_group_budget_record(rec_fake_tot, "T01.rep_01.G3", group_id="G3")

        # (2) reasoning_billed_separately + reasoning_tokens=None WITH provider_reported_total_billed_tokens -> accepted
        rec_with_prov = dict(rec_no_prov)
        rec_with_prov["provider_reported_total_billed_tokens"] = 2950
        val_with_prov = token_budget_checker.validate_group_budget_record(rec_with_prov, "T01.rep_01.G3", group_id="G3")
        self.assertEqual(val_with_prov["total_billed_tokens"], 2950)
        self.assertTrue(val_with_prov["formal_opt_available"])
        self.assertTrue(val_with_prov["formal_token_pareto_available"])

        # (3) Post-exclusion task-equal weighted OPT preserved accurately
        with tempfile.TemporaryDirectory() as td:
            paths = _setup_valid_audit_bundle(Path(td), excluded_units=["T01_pilot::rep_01", "T01_pilot::rep_02"])
            units = json.loads(paths["units"].read_text(encoding="utf-8"))["units"]
            pre_lock = json.loads(paths["pre"].read_text(encoding="utf-8"))
            prereg_lock = json.loads(paths["prereg"].read_text(encoding="utf-8"))
            stats = scoring_aggregator.compute_suite_statistics(units, pre_lock, preregistration_lock=prereg_lock)
            g3_prof = stats["roi_and_pareto"]["group_profiles"]["G3"]
            expected_opt = round(1000.0 * 0.88 / 2840.0, 6)
            self.assertAlmostEqual(g3_prof["opt_primary"], expected_opt, places=6)


class TestC6B06ColabGuardsNonDestructiveDualSeries(unittest.TestCase):
    def test_c6_b06_isolation_collision_overwrite_nondestructive_dual_series_and_repo_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed_b06"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload) + "\n").encode("utf-8"))

            # (1) Private manifest output outside sealed_dir -> rejected
            rc_out, rep_out = _run_colab_cli(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(root / "leaked_priv_outside.json"),
                ]
            )
            self.assertEqual(rc_out, 1)
            self.assertFalse(rep_out["passed"])
            self.assertFalse((root / "leaked_priv_outside.json").exists())

            # (2) Public and private output path collision -> rejected
            colliding = sealed_dir / "same_out.json"
            rc_col, rep_col = _run_colab_cli(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--public-out", str(colliding),
                    "--private-out", str(colliding),
                ]
            )
            self.assertEqual(rc_col, 1)
            self.assertFalse(rep_col["passed"])

            # (3) Overwrite prevention on existing production artifacts (seal + report-out)
            pub_ok = root / "pub_prod.json"
            priv_ok = sealed_dir / "priv_prod.json"
            rc_s1, _ = _run_colab_cli(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(pub_ok),
                    "--private-out", str(priv_ok),
                ]
            )
            self.assertEqual(rc_s1, 0)
            rc_s2, rep_s2 = _run_colab_cli(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(pub_ok),
                    "--private-out", str(priv_ok),
                ]
            )
            self.assertEqual(rc_s2, 1)
            self.assertFalse(rep_s2["passed"])

            # (4) Dual-series output (primary_all_attempts + sensitivity_preregistered) & non-destructive failure
            paths = _setup_valid_audit_bundle(root / "audit_case", excluded_units=["T01_pilot::rep_01", "T01_pilot::rep_02"])
            report_out = root / "audit_report.json"
            rc_a, rep_a = _run_colab_cli(
                _audit_cli_args_from_paths(paths) + ["--report-out", str(report_out)]
            )
            self.assertEqual(rc_a, 0, msg=str(rep_a.get("violations")))
            self.assertEqual(rep_a["integrity_status"], "PASS")
            self.assertEqual(rep_a["budget_matching_status"], "PASS")
            self.assertTrue(rep_a["all_attempts_preserved"])
            self.assertEqual(rep_a["submitted_units"], 60)
            self.assertEqual(rep_a["submitted_records"], 420)
            self.assertTrue(rep_a["analysis_integrity_passed"])
            self.assertFalse(rep_a["formal_release_allowed"])
            self.assertEqual(rep_a["primary_all_attempts"]["included_unit_count"], 60)
            self.assertEqual(rep_a["sensitivity_preregistered"]["included_unit_count"], 58)

            # Report overwrite refused
            rc_ow, rep_ow = _run_colab_cli(
                _audit_cli_args_from_paths(paths) + ["--report-out", str(report_out)]
            )
            self.assertEqual(rc_ow, 1)
            self.assertFalse(rep_ow["passed"])

            # (5) Non-destructive on repository guard failure (unrelated repo) & input bytes unchanged
            before_budget_bytes = paths["budget"].read_bytes()
            before_units_bytes = paths["units"].read_bytes()
            rogue_repo = root / "rogue_repo"
            (rogue_repo / "src").mkdir(parents=True)
            (rogue_repo / "src" / "clean.py").write_text("assert True\n", encoding="utf-8")
            rc_repo_fail, rep_repo_fail = _run_colab_cli(
                _audit_cli_args_from_paths(paths, {"repo": rogue_repo})
            )
            self.assertEqual(rc_repo_fail, 1)
            self.assertFalse(rep_repo_fail["passed"])
            self.assertFalse(rep_repo_fail["formal_release_allowed"])
            self.assertTrue(rep_repo_fail["all_attempts_preserved"])
            self.assertEqual(paths["budget"].read_bytes(), before_budget_bytes)
            self.assertEqual(paths["units"].read_bytes(), before_units_bytes)


def _run_colab_subprocess(argv: list[str]) -> tuple[int, dict]:
    """Execute colab/colab_verify_pilot.py in an independent child subprocess and parse JSON stdout."""
    cmd = [sys.executable, str(REPO_ROOT / "colab" / "colab_verify_pilot.py")] + list(argv)
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, cwd=str(REPO_ROOT))
    payload = json.loads(proc.stdout)
    return proc.returncode, payload


class TestE2ESubprocessIntegrity(unittest.TestCase):
    """Commit 8 mandatory independent-subprocess CLI E2E integration tests (E2E-01..E2E-24)."""

    def _assert_e2e_fail(self, rc: int, report: dict, expected_code: str) -> None:
        self.assertNotEqual(rc, 0, msg=f"Expected non-zero returncode, got {rc}; report={report}")
        self.assertIs(report.get("passed"), False, msg=str(report))
        self.assertIs(report.get("formal_release_allowed"), False, msg=str(report))
        self.assertIn(expected_code, report.get("error_codes", []), msg=f"Missing {expected_code} in {report.get('error_codes')}")

    def test_e2e_01_full_seal_prereg_audit_reveal_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            pub_out = root / "public" / "preregistered_sealed_hashes.json"
            priv_out = sealed_dir / "private_manifest.json"

            # 1. Seal
            rc_s, rep_s = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(pub_out),
                    "--private-out", str(priv_out),
                ]
            )
            self.assertEqual(rc_s, 0, msg=str(rep_s))
            self.assertTrue(rep_s["passed"])
            self.assertEqual(rep_s["error_codes"], [])

            # 2. Register Stage 1 + build Stage 2 locked evidence + audit-run
            sealed_task_ids = [t["task_id"] for t in suite_payload["tasks"]]
            bundle = _build_complete_locked_evidence_bundle(
                root / "run",
                task_ids=sealed_task_ids,
                public_sealed_manifest_sha256=rep_s["public_manifest_sha256"],
                private_index_commitment=rep_s["private_index_commitment"],
                task_suite_commitment=rep_s["task_suite_commitment"],
            )
            rc_a, rep_a = _run_colab_subprocess(_audit_cli_args_from_paths(bundle))
            self.assertEqual(rc_a, 0, msg=str(rep_a))
            self.assertTrue(rep_a["passed"])
            self.assertTrue(rep_a["analysis_integrity_passed"])
            self.assertFalse(rep_a["formal_release_allowed"])
            self.assertEqual(rep_a["error_codes"], [])

            # 3. Reveal-verify
            rc_r, rep_r = _run_colab_subprocess(
                [
                    "--mode", "reveal-verify",
                    "--sealed-dir", str(sealed_dir),
                    "--public-manifest", str(pub_out),
                    "--private-manifest", str(priv_out),
                    "--prereg-lock", str(bundle["prereg"]),
                ]
            )
            self.assertEqual(rc_r, 0, msg=str(rep_r))
            self.assertTrue(rep_r["passed"])
            self.assertTrue(rep_r["reveal_verified"])
            self.assertFalse(rep_r["formal_release_allowed"])
            self.assertEqual(rep_r["error_codes"], [])

    def test_e2e_02_g3_objective_score_single_tamper_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            tampered_units = json.loads(bundle["units"].read_text(encoding="utf-8"))
            tampered_units["units"][0]["groups"]["G3"]["primary_objective_score"] = 0.0
            tampered_path = root / "units_g3_1_tampered.json"
            tampered_path.write_bytes((json.dumps(tampered_units) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"units": tampered_path}))
            self._assert_e2e_fail(rc, rep, "OBJECTIVE_SCORE_TAMPERED")

    def test_e2e_03_g3_objective_score_all_60_tamper_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            tampered_units = json.loads(bundle["units"].read_text(encoding="utf-8"))
            for u in tampered_units["units"]:
                u["groups"]["G3"]["primary_objective_score"] = 0.0
            tampered_path = root / "units_g3_60_tampered.json"
            tampered_path.write_bytes((json.dumps(tampered_units) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"units": tampered_path}))
            self._assert_e2e_fail(rc, rep, "OBJECTIVE_SCORE_TAMPERED")

    def test_e2e_04_packet_sha256_missing_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            tampered_units = json.loads(bundle["units"].read_text(encoding="utf-8"))
            del tampered_units["units"][0]["packet_sha256"]
            tampered_path = root / "units_no_pkt_sha.json"
            tampered_path.write_bytes((json.dumps(tampered_units) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"units": tampered_path}))
            self._assert_e2e_fail(rc, rep, "PACKET_SHA256_MISSING")

    def test_e2e_05_raw_rater_scores_swap_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            tampered_raw = json.loads(bundle["raw_scores"].read_text(encoding="utf-8"))
            tampered_raw["raw_scores"][0]["scores"]["CAND_1"]["A1"] = 1.0
            tampered_path = root / "raw_scores_tampered.json"
            tampered_path.write_bytes((json.dumps(tampered_raw) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"raw_scores": tampered_path}))
            self._assert_e2e_fail(rc, rep, "RAW_SCORES_TAMPERED")

    def test_e2e_06_stage1_default_policy_tag_hash_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            bad_s1 = json.loads(bundle["prereg"].read_text(encoding="utf-8"))
            bad_s1["analysis_plan_sha256"] = scoring_aggregator._default_policy_hash("analysis_plan")
            core = {k: v for k, v in bad_s1.items() if k != "preregistration_lock_sha256"}
            bad_s1["preregistration_lock_sha256"] = scoring_aggregator.compute_canonical_sha256(core)
            bad_s1_path = root / "prereg_default_tag.json"
            bad_s1_path.write_bytes((json.dumps(bad_s1) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"prereg": bad_s1_path}))
            self._assert_e2e_fail(rc, rep, "STAGE1_DEFAULT_POLICY_HASH_FORBIDDEN")

    def test_e2e_07_execution_log_cost_999_usd_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            bad_exec = json.loads(bundle["execution"].read_text(encoding="utf-8"))
            bad_exec["units"][0]["groups"]["G3"]["estimated_cost_usd"] = 999.0
            bad_exec_path = root / "exec_cost_999.json"
            bad_exec_path.write_bytes((json.dumps(bad_exec) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"execution": bad_exec_path}))
            self._assert_e2e_fail(rc, rep, "EXECUTION_COST_MISMATCH")

    def test_e2e_08_execution_log_duplicate_record_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            bad_exec = json.loads(bundle["execution"].read_text(encoding="utf-8"))
            bad_exec["units"].append(copy.deepcopy(bad_exec["units"][0]))
            bad_exec_path = root / "exec_dup.json"
            bad_exec_path.write_bytes((json.dumps(bad_exec) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"execution": bad_exec_path}))
            self._assert_e2e_fail(rc, rep, "DUPLICATE_EXECUTION_RECORD")

    def test_e2e_09_execution_log_missing_disallows_release(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"execution": None}))
            self._assert_e2e_fail(rc, rep, "MISSING_EXECUTION_LOG")

    def test_e2e_10_response_vs_objective_source_hash_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            bad_exec = json.loads(bundle["execution"].read_text(encoding="utf-8"))
            bad_exec["units"][0]["groups"]["G3"]["response_sha256"] = "9" * 64
            bad_exec_path = root / "exec_resp_mismatch.json"
            bad_exec_path.write_bytes((json.dumps(bad_exec) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"execution": bad_exec_path}))
            self._assert_e2e_fail(rc, rep, "RESPONSE_OBJECTIVE_HASH_MISMATCH")

    def test_e2e_11_sealed_tasks_vs_stage1_task_id_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            pub_out = root / "pub.json"
            priv_out = sealed_dir / "priv.json"
            rc_s, rep_s = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(pub_out),
                    "--private-out", str(priv_out),
                ]
            )
            self.assertEqual(rc_s, 0, msg=str(rep_s))

            # Stage 1 registers 12 DIFFERENT task IDs than the 12 sealed tasks
            wrong_s1 = scoring_aggregator.create_preregistration_lock(
                target_commit_sha="a" * 40,
                expected_task_ids=[f"T{i:02d}_other" for i in range(1, 13)],
                **_stage1_explicit_hashes(
                    public_sealed_manifest_sha256=rep_s["public_manifest_sha256"],
                    private_index_commitment=rep_s["private_index_commitment"],
                    task_suite_commitment=rep_s["task_suite_commitment"],
                ),
            )
            wrong_s1_path = root / "prereg_wrong_tasks.json"
            wrong_s1_path.write_bytes((json.dumps(wrong_s1) + "\n").encode("utf-8"))
            rc_r, rep_r = _run_colab_subprocess(
                [
                    "--mode", "reveal-verify",
                    "--sealed-dir", str(sealed_dir),
                    "--public-manifest", str(pub_out),
                    "--private-manifest", str(priv_out),
                    "--prereg-lock", str(wrong_s1_path),
                ]
            )
            self._assert_e2e_fail(rc_r, rep_r, "STAGE1_TASK_SET_MISMATCH")

    def _run_post_seal_suite_tamper(self, mutator) -> tuple[int, dict]:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            pub_out = root / "pub.json"
            priv_out = sealed_dir / "priv.json"
            rc_s, rep_s = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(pub_out),
                    "--private-out", str(priv_out),
                ]
            )
            self.assertEqual(rc_s, 0, msg=str(rep_s))

            s1 = scoring_aggregator.create_preregistration_lock(
                target_commit_sha="a" * 40,
                expected_task_ids=[t["task_id"] for t in suite_payload["tasks"]],
                **_stage1_explicit_hashes(
                    public_sealed_manifest_sha256=rep_s["public_manifest_sha256"],
                    private_index_commitment=rep_s["private_index_commitment"],
                    task_suite_commitment=rep_s["task_suite_commitment"],
                ),
            )
            s1_path = root / "prereg.json"
            s1_path.write_bytes((json.dumps(s1) + "\n").encode("utf-8"))

            # Mutate live suite.json AFTER sealing
            mutated = copy.deepcopy(suite_payload)
            mutator(mutated)
            suite_path.write_bytes((json.dumps(mutated, indent=2) + "\n").encode("utf-8"))

            return _run_colab_subprocess(
                [
                    "--mode", "reveal-verify",
                    "--sealed-dir", str(sealed_dir),
                    "--public-manifest", str(pub_out),
                    "--private-manifest", str(priv_out),
                    "--prereg-lock", str(s1_path),
                ]
            )

    def test_e2e_12_post_seal_suite_prompt_tamper_fails(self) -> None:
        rc, rep = self._run_post_seal_suite_tamper(
            lambda s: s["tasks"][0].__setitem__("prompt", "Tampered prompt after sealing with sufficient length.")
        )
        self._assert_e2e_fail(rc, rep, "TASK_SUITE_COMMITMENT_MISMATCH")

    def test_e2e_13_post_seal_suite_objective_criteria_tamper_fails(self) -> None:
        rc, rep = self._run_post_seal_suite_tamper(
            lambda s: s["tasks"][0]["objective_criteria"]["checks"][0].__setitem__("description", "Tampered check")
        )
        self._assert_e2e_fail(rc, rep, "TASK_SUITE_COMMITMENT_MISMATCH")

    def test_e2e_14_post_seal_suite_sampling_seed_tamper_fails(self) -> None:
        rc, rep = self._run_post_seal_suite_tamper(
            lambda s: s["external_sampling_history"].__setitem__("sampling_seed", 99999999)
        )
        self._assert_e2e_fail(rc, rep, "TASK_SUITE_COMMITMENT_MISMATCH")

    def test_e2e_15_seal_empty_json_bundles_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, created_files = _make_schema_valid_12_task_suite(sealed_dir)
            for fpath in created_files:
                fpath.write_bytes(b"{}\n")
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "INVALID_TASK_BUNDLE_SCHEMA")

    def test_e2e_16_external_selected_candidates_seven_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_payload["external_sampling_history"]["candidate_records"].append(
                {
                    "candidate_id": "cand_extra_7",
                    "source_family_id": "fam_extra_7",
                    "selection_rank": 99,
                    "status": "selected",
                    "rejection_reason_code": None,
                    "reserve_rank": None,
                }
            )
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "INVALID_SELECTED_CANDIDATE_COUNT")

    def test_e2e_17_selection_rank_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_payload["external_sampling_history"]["candidate_records"][0]["selection_rank"] = 999
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "SELECTION_RANK_MISMATCH")

    def test_e2e_18_unrelated_self_consistent_repo_root_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root / "run")
            fake_repo = root / "fake_repo"
            fake_repo.mkdir()
            (fake_repo / "README.md").write_text("# Fake self-consistent repo\n", encoding="utf-8")
            manifest_audit.generate_manifest(fake_repo)
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"repo": fake_repo}))
            self._assert_e2e_fail(rc, rep, "UNRELATED_REPOSITORY")

    def test_e2e_19_public_out_equals_report_out_collision_fails_before_write(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            colliding = root / "colliding_out.json"
            priv_out = sealed_dir / "priv.json"
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--public-out", str(colliding),
                    "--private-out", str(priv_out),
                    "--report-out", str(colliding),
                ]
            )
            self._assert_e2e_fail(rc, rep, "OUTPUT_PATH_COLLISION")
            self.assertFalse(colliding.exists())
            self.assertFalse(priv_out.exists())

    def test_e2e_20_claude_audit_six_rounds_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            logs = _make_valid_claude_audit_logs("a" * 40)
            logs.append(dict(logs[3], audit_round=5))
            logs.append(dict(logs[3], audit_round=6))
            bad_claude_path = root / "claude_6_rounds.json"
            bad_claude_path.write_bytes((json.dumps({"audit_logs": logs}) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"claude_audit": bad_claude_path}))
            self._assert_e2e_fail(rc, rep, "CLAUDE_AUDIT_LIMIT_EXCEEDED")

    def test_e2e_21_claude_post_execution_modification_allowed_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            logs = _make_valid_claude_audit_logs("a" * 40)
            logs[2]["findings"][0]["modifications_allowed"] = True
            bad_claude_path = root / "claude_post_mod.json"
            bad_claude_path.write_bytes((json.dumps({"audit_logs": logs}) + "\n").encode("utf-8"))
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"claude_audit": bad_claude_path}))
            self._assert_e2e_fail(rc, rep, "CLAUDE_POST_EXEC_MODIFICATION_FORBIDDEN")

    def test_e2e_22_budget_drift_with_valid_evidence_preserves_attempts_and_blocks_release(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root, budget_drift_g3=True)
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle))
            self._assert_e2e_fail(rc, rep, "BUDGET_DRIFT_VIOLATION")
            self.assertEqual(rep["integrity_status"], "PASS")
            self.assertEqual(rep["budget_matching_status"], "FAIL")
            self.assertTrue(rep["all_attempts_preserved"])
            self.assertEqual(rep["submitted_units"], 60)
            self.assertEqual(rep["submitted_records"], 420)

    def test_e2e_23_stage2_two_exclusions_dual_series_60_58_and_720_696(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(
                root, excluded_units=["T01_pilot::rep_01", "T01_pilot::rep_02"]
            )
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle))
            self.assertEqual(rc, 0, msg=str(rep))
            self.assertTrue(rep["passed"])
            self.assertTrue(rep["analysis_integrity_passed"])
            self.assertFalse(rep["formal_release_allowed"])
            self.assertEqual(rep["primary_all_attempts"]["included_unit_count"], 60)
            self.assertEqual(rep["primary_all_attempts"]["included_eval_records"], 720)
            self.assertEqual(rep["sensitivity_preregistered"]["included_unit_count"], 58)
            self.assertEqual(rep["sensitivity_preregistered"]["included_eval_records"], 696)

    def test_e2e_24_all_input_files_byte_identical_before_and_after_run(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            input_keys = (
                "prereg", "pre", "execution", "budget", "objective",
                "packets", "raw_scores", "guesses", "blind_keys", "units", "claude_audit",
            )
            before_bytes = {k: bundle[k].read_bytes() for k in input_keys}
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle))
            self.assertEqual(rc, 0, msg=str(rep))
            self.assertTrue(rep["all_attempts_preserved"])
            self.assertTrue(rep["input_files_verified_unchanged"])
            for k in input_keys:
                self.assertEqual(bundle[k].read_bytes(), before_bytes[k], msg=f"Input file mutated: {k}")

    def _build_full_finalize_fixture(
        self,
        root: Path,
        include_file_grader: bool = False,
        excluded_units: list[str] | None = None,
    ) -> tuple[dict, Path, Path, Path, Path]:
        """Build a complete end-to-end fixture for --mode finalize (sealed suite + receipts + policies + responses)."""
        sealed_dir = root / "sealed"
        suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir, include_file_grader=include_file_grader)
        suite_path = sealed_dir / "suite.json"
        suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
        pool_path = sealed_dir / "candidate_pool.json"
        pub_out = root / "public" / "preregistered_sealed_hashes.json"
        priv_out = sealed_dir / "private_manifest.json"
        rc_s, rep_s = _run_colab_subprocess(
            [
                "--mode", "seal",
                "--sealed-dir", str(sealed_dir),
                "--suite-json", str(suite_path),
                "--candidate-pool-json", str(pool_path),
                "--public-out", str(pub_out),
                "--private-out", str(priv_out),
            ]
        )
        self.assertEqual(rc_s, 0, msg=str(rep_s))
        sealed_task_ids = [t["task_id"] for t in suite_payload["tasks"]]
        bundle = _build_complete_locked_evidence_bundle(
            root / "run",
            task_ids=sealed_task_ids,
            excluded_units=excluded_units,
            public_sealed_manifest_sha256=rep_s["public_manifest_sha256"],
            private_index_commitment=rep_s["private_index_commitment"],
            task_suite_commitment=rep_s["task_suite_commitment"],
            sealed_dir=sealed_dir,
            suite_payload=suite_payload,
        )
        return bundle, sealed_dir, pub_out, priv_out, suite_path

    def _finalize_cli_args(
        self,
        bundle: dict,
        sealed_dir: Path,
        pub_out: Path,
        priv_out: Path,
        overrides: dict | None = None,
    ) -> list[str]:
        cfg = dict(bundle)
        if overrides:
            cfg.update(overrides)
        args = [
            "--mode", "finalize",
            "--sealed-dir", str(sealed_dir),
            "--public-manifest", str(pub_out),
            "--private-manifest", str(priv_out),
            "--budget-json", str(cfg["budget"]),
            "--units-json", str(cfg["units"]),
            "--pre-unblind-lock", str(cfg["pre"]),
            "--prereg-lock", str(cfg["prereg"]),
            "--registration-receipt-json", str(cfg["registration_receipt"]),
            "--pre-unblind-receipt-json", str(cfg["pre_unblind_receipt"]),
            "--analysis-plan-file", str(cfg["analysis_plan"]),
            "--sampling-protocol-file", str(cfg["sampling_protocol"]),
            "--exclusion-policy-file", str(cfg["exclusion_policy"]),
            "--responses-json", str(cfg["responses"]),
            "--execution-json", str(cfg["execution"]),
            "--objective-scores-json", str(cfg["objective"]),
            "--packets-json", str(cfg["packets"]),
            "--raw-scores-json", str(cfg["raw_scores"]),
            "--guesses-json", str(cfg["guesses"]),
            "--blind-keys-json", str(cfg["blind_keys"]),
            "--repo-root", str(cfg["repo"]),
        ]
        if cfg.get("claude_audit") is not None:
            args.extend(["--claude-audit-json", str(cfg["claude_audit"])])
        if cfg.get("expected_stage1_receipt_sha256") is not None:
            args.extend(["--expected-stage1-receipt-sha256", str(cfg["expected_stage1_receipt_sha256"])])
        if cfg.get("expected_stage2_receipt_sha256") is not None:
            args.extend(["--expected-stage2-receipt-sha256", str(cfg["expected_stage2_receipt_sha256"])])
        if cfg.get("external_provenance_json") is not None:
            args.extend(["--external-provenance-json", str(cfg["external_provenance_json"])])
        return args

    def _snapshot_bytes(self, paths: list[Path]) -> dict[Path, bytes]:
        return {p: p.read_bytes() for p in paths if p.is_file()}

    def _assert_bytes_unchanged(self, snap: dict[Path, bytes]) -> None:
        for p, raw in snap.items():
            self.assertEqual(p.read_bytes(), raw, msg=f"Input file mutated: {p.name}")

    def test_e2e_25_finalize_full_provenance_pass_and_formal_release_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle, sealed_dir, pub_out, priv_out, suite_path = self._build_full_finalize_fixture(Path(td))
            watched = [pub_out, priv_out, suite_path] + [
                v for k, v in bundle.items() if k != "repo" and isinstance(v, Path)
            ]
            snap = self._snapshot_bytes(watched)
            rc, rep = _run_colab_subprocess(self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out))
            self.assertEqual(rc, 0, msg=str(rep))
            self.assertTrue(rep["passed"])
            self.assertTrue(rep["formal_release_allowed"])
            self.assertEqual(rep["error_codes"], [])
            checks = rep["release_gate_checks"]
            self.assertEqual(len(checks), 13)
            self.assertTrue(all(checks.values()), msg=str(checks))
            self._assert_bytes_unchanged(snap)

    def test_e2e_26_forged_stage2_with_tampered_scores_against_old_stage2_receipt_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(root)
            # Re-forge objective scores + Stage 2 lock + units together, keeping the externally fixed OLD Stage 2 receipt
            old_receipt = bundle["pre_unblind_receipt"]
            tampered_obj = json.loads(bundle["objective"].read_text(encoding="utf-8"))
            for u in tampered_obj["units"]:
                u["groups"]["G3"]["primary_objective_score"] = 0.0
            tampered_obj_path = root / "obj_forged.json"
            tampered_obj_path.write_bytes((json.dumps(tampered_obj) + "\n").encode("utf-8"))

            prereg = json.loads(bundle["prereg"].read_text(encoding="utf-8"))
            forged_pre = scoring_aggregator.create_pre_unblind_lock(
                target_commit_sha=prereg["code_commit_sha"],
                expected_task_ids=prereg["expected_task_ids"],
                preregistration_lock_sha256=prereg["preregistration_lock_sha256"],
                bootstrap_resamples=100,
                bootstrap_seed=20261219,
                permutation_iterations=10000,
                permutation_seed=20261224,
                execution_manifest_sha256=scoring_aggregator.compute_canonical_sha256(
                    json.loads(bundle["execution"].read_text(encoding="utf-8"))["units"]
                ),
                budget_manifest_sha256=scoring_aggregator.compute_canonical_sha256(
                    json.loads(bundle["budget"].read_text(encoding="utf-8"))["units"]
                ),
                objective_scores_manifest_sha256=scoring_aggregator.compute_canonical_sha256(tampered_obj["units"]),
                packet_manifest_sha256=scoring_aggregator.compute_canonical_sha256(
                    json.loads(bundle["packets"].read_text(encoding="utf-8"))["packets"]
                ),
                raw_scores_manifest_sha256=scoring_aggregator.compute_canonical_sha256(
                    json.loads(bundle["raw_scores"].read_text(encoding="utf-8"))["raw_scores"]
                ),
                guess_manifest_sha256=scoring_aggregator.compute_canonical_sha256(
                    json.loads(bundle["guesses"].read_text(encoding="utf-8"))["guesses"]
                ),
                blind_mapping_commitment=scoring_aggregator.compute_canonical_sha256(
                    json.loads(bundle["blind_keys"].read_text(encoding="utf-8"))["blind_keys"]
                ),
                claude_audit_manifest_sha256=scoring_aggregator.compute_canonical_sha256(
                    json.loads(bundle["claude_audit"].read_text(encoding="utf-8"))["audit_logs"]
                ),
            )
            forged_pre_path = root / "pre_forged.json"
            forged_pre_path.write_bytes((json.dumps(forged_pre) + "\n").encode("utf-8"))

            forged_units = scoring_aggregator.rebuild_units_from_locked_evidence(
                preregistration_lock=prereg,
                pre_unblind_lock=forged_pre,
                execution_records=json.loads(bundle["execution"].read_text(encoding="utf-8"))["units"],
                budget_records=json.loads(bundle["budget"].read_text(encoding="utf-8"))["units"],
                objective_score_records=tampered_obj["units"],
                blind_packets=json.loads(bundle["packets"].read_text(encoding="utf-8"))["packets"],
                raw_rater_scores=json.loads(bundle["raw_scores"].read_text(encoding="utf-8"))["raw_scores"],
                guess_records=json.loads(bundle["guesses"].read_text(encoding="utf-8"))["guesses"],
                blind_key_maps=json.loads(bundle["blind_keys"].read_text(encoding="utf-8"))["blind_keys"],
            )
            forged_units_path = root / "units_forged.json"
            forged_units_path.write_bytes((json.dumps({"units": forged_units}) + "\n").encode("utf-8"))

            snap = self._snapshot_bytes([old_receipt, forged_pre_path, tampered_obj_path, forged_units_path])
            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(
                    bundle,
                    sealed_dir,
                    pub_out,
                    priv_out,
                    overrides={"pre": forged_pre_path, "objective": tampered_obj_path, "units": forged_units_path},
                )
            )
            self._assert_e2e_fail(rc, rep, "STAGE2_RECEIPT_MISMATCH")
            self._assert_bytes_unchanged(snap)

    def test_e2e_27_analysis_plan_entity_hash_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(root)
            bad_plan = root / "tampered_analysis_plan.md"
            bad_plan.write_bytes(b"# Tampered Analysis Plan\nChanged after registration.\n")
            snap = self._snapshot_bytes([bad_plan, bundle["prereg"]])
            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out, overrides={"analysis_plan": bad_plan})
            )
            self._assert_e2e_fail(rc, rep, "POLICY_ENTITY_MISMATCH")
            self._assert_bytes_unchanged(snap)

    def test_e2e_28_saved_response_artifact_hash_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(root)
            bad_resp = json.loads(bundle["responses"].read_text(encoding="utf-8"))
            bad_resp["responses"][0]["response_text"] = "Tampered response text after execution."
            bad_resp_path = root / "responses_tampered.json"
            bad_resp_path.write_bytes((json.dumps(bad_resp) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([bad_resp_path, bundle["execution"]])
            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out, overrides={"responses": bad_resp_path})
            )
            self._assert_e2e_fail(rc, rep, "RESPONSE_ARTIFACT_HASH_MISMATCH")
            self._assert_bytes_unchanged(snap)

    def test_e2e_29_submitted_unit_target_commit_sha_swap_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            bad_units = json.loads(bundle["units"].read_text(encoding="utf-8"))
            bad_units["units"][0]["target_commit_sha"] = "f" * 40
            bad_units_path = root / "units_bad_commit.json"
            bad_units_path.write_bytes((json.dumps(bad_units) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([bad_units_path, bundle["pre"]])
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"units": bad_units_path}))
            self._assert_e2e_fail(rc, rep, "SUBMITTED_UNIT_COMMIT_MISMATCH")
            self._assert_bytes_unchanged(snap)

    def test_e2e_30_standalone_seal_audit_reveal_never_set_formal_release_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            pub_out = root / "pub.json"
            priv_out = sealed_dir / "priv.json"

            # Standalone seal
            rc_s, rep_s = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(pub_out),
                    "--private-out", str(priv_out),
                ]
            )
            self.assertEqual(rc_s, 0, msg=str(rep_s))
            self.assertTrue(rep_s["passed"])
            self.assertTrue(rep_s["sealing_allowed"])
            self.assertIs(rep_s["formal_release_allowed"], False)

            # Standalone audit-run
            bundle = _build_complete_locked_evidence_bundle(
                root / "run",
                task_ids=[t["task_id"] for t in suite_payload["tasks"]],
                public_sealed_manifest_sha256=rep_s["public_manifest_sha256"],
                private_index_commitment=rep_s["private_index_commitment"],
                task_suite_commitment=rep_s["task_suite_commitment"],
            )
            rc_a, rep_a = _run_colab_subprocess(_audit_cli_args_from_paths(bundle))
            self.assertEqual(rc_a, 0, msg=str(rep_a))
            self.assertTrue(rep_a["passed"])
            self.assertTrue(rep_a["analysis_integrity_passed"])
            self.assertIs(rep_a["formal_release_allowed"], False)

            # Standalone reveal-verify
            rc_r, rep_r = _run_colab_subprocess(
                [
                    "--mode", "reveal-verify",
                    "--sealed-dir", str(sealed_dir),
                    "--public-manifest", str(pub_out),
                    "--private-manifest", str(priv_out),
                    "--prereg-lock", str(bundle["prereg"]),
                ]
            )
            self.assertEqual(rc_r, 0, msg=str(rep_r))
            self.assertTrue(rep_r["passed"])
            self.assertTrue(rep_r["reveal_verified"])
            self.assertIs(rep_r["formal_release_allowed"], False)

    def test_e2e_31_post_seal_previously_used_in_project_tamper_fails(self) -> None:
        rc, rep = self._run_post_seal_suite_tamper(
            lambda s: s["tasks"][0].__setitem__("previously_used_in_project", True)
        )
        self._assert_e2e_fail(rc, rep, "TASK_SUITE_COMMITMENT_MISMATCH")

    def test_e2e_32_post_seal_model_training_exposure_tamper_fails(self) -> None:
        rc, rep = self._run_post_seal_suite_tamper(
            lambda s: s["tasks"][0].__setitem__("model_training_exposure", "known_unseen")
        )
        self._assert_e2e_fail(rc, rep, "TASK_SUITE_COMMITMENT_MISMATCH")

    def test_e2e_33_post_seal_forbidden_leak_terms_extra_tamper_fails(self) -> None:
        rc, rep = self._run_post_seal_suite_tamper(
            lambda s: s["tasks"][0].__setitem__("forbidden_leak_terms_extra", ["secret_post_seal_term"])
        )
        self._assert_e2e_fail(rc, rep, "TASK_SUITE_COMMITMENT_MISMATCH")

    def test_e2e_34_task_bundle_grader_integer_one_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, created_files = _make_schema_valid_12_task_suite(sealed_dir)
            b0 = json.loads(created_files[0].read_text(encoding="utf-8"))
            b0["grader"] = 1
            created_files[0].write_bytes((json.dumps(b0) + "\n").encode("utf-8"))
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([suite_path, created_files[0]])
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "INVALID_GRADER_SPEC")
            self._assert_bytes_unchanged(snap)

    def test_e2e_35_validation_cases_correct_null_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, created_files = _make_schema_valid_12_task_suite(sealed_dir)
            b0 = json.loads(created_files[0].read_text(encoding="utf-8"))
            b0["validation_cases"]["correct"] = [None]
            created_files[0].write_bytes((json.dumps(b0) + "\n").encode("utf-8"))
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([suite_path, created_files[0]])
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "INVALID_VALIDATION_CASE")
            self._assert_bytes_unchanged(snap)

    def test_e2e_36_hidden_tests_null_element_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, created_files = _make_schema_valid_12_task_suite(sealed_dir)
            # Index 9 (T10_imp) is grading_mode='hidden_tests'
            b9 = json.loads(created_files[9].read_text(encoding="utf-8"))
            b9["hidden_tests"] = [None]
            created_files[9].write_bytes((json.dumps(b9) + "\n").encode("utf-8"))
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([suite_path, created_files[9]])
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "INVALID_HIDDEN_TEST")
            self._assert_bytes_unchanged(snap)

    def test_e2e_37_grader_self_test_correct_case_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, created_files = _make_schema_valid_12_task_suite(sealed_dir)
            b0 = json.loads(created_files[0].read_text(encoding="utf-8"))
            # Grader returns 0.0 for 'wrong_input_for_correct_case', while expected_score is 1.0 -> self-test MUST FAIL
            b0["validation_cases"]["correct"][0]["input"] = "wrong_input_for_correct_case"
            created_files[0].write_bytes((json.dumps(b0) + "\n").encode("utf-8"))
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([suite_path, created_files[0]])
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "GRADER_SELF_TEST_FAILED")
            self._assert_bytes_unchanged(snap)

    def test_e2e_38_duplicate_external_selection_rank_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            # Duplicate selection_rank=1 across two external candidates
            suite_payload["external_sampling_history"]["candidate_records"][1]["selection_rank"] = 1
            suite_payload["tasks"][1]["selection_rank"] = 1
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([suite_path])
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(sealed_dir / "candidate_pool.json"),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "DUPLICATE_SELECTION_RANK")
            self._assert_bytes_unchanged(snap)

    def test_e2e_39_frozen_candidate_pool_entity_hash_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            tampered_pool = sealed_dir / "tampered_pool.json"
            tampered_pool.write_bytes(b'{"pool_id": "tampered_after_freeze"}\n')
            snap = self._snapshot_bytes([suite_path, tampered_pool])
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(tampered_pool),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "CANDIDATE_POOL_HASH_MISMATCH")
            self._assert_bytes_unchanged(snap)

    def test_e2e_40_claude_audit_empty_logs_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            empty_claude = root / "claude_empty.json"
            empty_claude.write_bytes(b'{"audit_logs": []}\n')
            snap = self._snapshot_bytes([empty_claude, bundle["pre"]])
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"claude_audit": empty_claude}))
            self._assert_e2e_fail(rc, rep, "CLAUDE_AUDIT_EMPTY")
            self._assert_bytes_unchanged(snap)

    def test_e2e_41_claude_audit_only_one_of_four_planned_rounds_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            one_round = _make_valid_claude_audit_logs("a" * 40)[:1]
            one_claude = root / "claude_one.json"
            one_claude.write_bytes((json.dumps({"audit_logs": one_round}) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([one_claude, bundle["pre"]])
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"claude_audit": one_claude}))
            self._assert_e2e_fail(rc, rep, "CLAUDE_AUDIT_PLANNED_ROUND_MISSING")
            self._assert_bytes_unchanged(snap)

    def test_e2e_42_claude_audit_unregistered_not_performed_reason_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = _build_complete_locked_evidence_bundle(root)
            logs = _make_valid_claude_audit_logs("a" * 40)
            logs[3]["not_performed_reason_code"] = "UNREGISTERED_AD_HOC_EXCUSE"
            bad_claude = root / "claude_unreg_reason.json"
            bad_claude.write_bytes((json.dumps({"audit_logs": logs}) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([bad_claude, bundle["pre"]])
            rc, rep = _run_colab_subprocess(_audit_cli_args_from_paths(bundle, {"claude_audit": bad_claude}))
            self._assert_e2e_fail(rc, rep, "CLAUDE_AUDIT_REASON_NOT_REGISTERED")
            self._assert_bytes_unchanged(snap)

    def test_e2e_43_claude_audit_registered_not_performed_reason_no_trigger_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(root)
            # Round 4 in _make_valid_claude_audit_logs uses status='not_performed' with
            # not_performed_reason_code='NO_DISCREPANCY_TRIGGER' while max rater diff < 15pt / < 8pt
            rc, rep = _run_colab_subprocess(self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out))
            self.assertEqual(rc, 0, msg=str(rep))
            self.assertTrue(rep["passed"])
            self.assertTrue(rep["formal_release_allowed"])
            self.assertTrue(rep["release_gate_checks"]["claude_policy_verified"])

    def test_e2e_44_frozen_claude_audit_log_swap_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(root)
            swapped_logs = _make_valid_claude_audit_logs("a" * 40)
            swapped_logs[2]["findings"][0]["description"] = "Swapped post-freeze audit description."
            swapped_path = root / "claude_swapped.json"
            swapped_path.write_bytes((json.dumps({"audit_logs": swapped_logs}) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([swapped_path, bundle["pre"]])
            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out, overrides={"claude_audit": swapped_path})
            )
            self._assert_e2e_fail(rc, rep, "CLAUDE_AUDIT_MANIFEST_MISMATCH")
            self._assert_bytes_unchanged(snap)

    def _rebind_stage2_for_replay_test(
        self,
        root: Path,
        bundle: dict,
        objective_units: list[dict] | None = None,
        blind_packets: list[dict] | None = None,
        blind_key_maps: list[dict] | None = None,
        raw_rater_scores: list[dict] | None = None,
        guess_records: list[dict] | None = None,
    ) -> dict:
        """Recompute Stage 2 lock, Stage 2 receipt, and rebuilt units so only the targeted replay gate triggers."""
        root.mkdir(parents=True, exist_ok=True)
        prereg = json.loads(bundle["prereg"].read_text(encoding="utf-8"))
        exec_units = json.loads(bundle["execution"].read_text(encoding="utf-8"))["units"]
        budget_units = json.loads(bundle["budget"].read_text(encoding="utf-8"))["units"]
        obj_units = (
            objective_units
            if objective_units is not None
            else json.loads(bundle["objective"].read_text(encoding="utf-8"))["units"]
        )
        pkts = (
            blind_packets
            if blind_packets is not None
            else json.loads(bundle["packets"].read_text(encoding="utf-8"))["packets"]
        )
        bkeys = (
            blind_key_maps
            if blind_key_maps is not None
            else json.loads(bundle["blind_keys"].read_text(encoding="utf-8"))["blind_keys"]
        )
        raw_sc = (
            raw_rater_scores
            if raw_rater_scores is not None
            else json.loads(bundle["raw_scores"].read_text(encoding="utf-8"))["raw_scores"]
        )
        guesses = (
            guess_records
            if guess_records is not None
            else json.loads(bundle["guesses"].read_text(encoding="utf-8"))["guesses"]
        )
        claude_logs = json.loads(bundle["claude_audit"].read_text(encoding="utf-8"))["audit_logs"]

        new_pre = scoring_aggregator.create_pre_unblind_lock(
            target_commit_sha=prereg["code_commit_sha"],
            expected_task_ids=prereg["expected_task_ids"],
            preregistration_lock_sha256=prereg["preregistration_lock_sha256"],
            bootstrap_resamples=100,
            bootstrap_seed=20261219,
            permutation_iterations=10000,
            permutation_seed=20261224,
            execution_manifest_sha256=scoring_aggregator.compute_canonical_sha256(exec_units),
            budget_manifest_sha256=scoring_aggregator.compute_canonical_sha256(budget_units),
            objective_scores_manifest_sha256=scoring_aggregator.compute_canonical_sha256(obj_units),
            packet_manifest_sha256=scoring_aggregator.compute_canonical_sha256(pkts),
            raw_scores_manifest_sha256=scoring_aggregator.compute_canonical_sha256(raw_sc),
            guess_manifest_sha256=scoring_aggregator.compute_canonical_sha256(guesses),
            blind_mapping_commitment=scoring_aggregator.compute_canonical_sha256(bkeys),
            claude_audit_manifest_sha256=scoring_aggregator.compute_canonical_sha256(claude_logs),
        )
        new_units = scoring_aggregator.rebuild_units_from_locked_evidence(
            preregistration_lock=prereg,
            pre_unblind_lock=new_pre,
            execution_records=exec_units,
            budget_records=budget_units,
            objective_score_records=obj_units,
            blind_packets=pkts,
            raw_rater_scores=raw_sc,
            guess_records=guesses,
            blind_key_maps=bkeys,
        )

        def _dump_local(name: str, obj: object) -> Path:
            p = root / name
            p.write_bytes((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
            return p

        new_pre_path = _dump_local("rebound_pre.json", new_pre)
        new_pre_receipt = {
            "receipt_type": "stage2_pre_unblind_receipt",
            "preregistration_lock_sha256": prereg["preregistration_lock_sha256"],
            "pre_unblind_lock_sha256": new_pre["lock_sha256"],
            "lock_file_sha256": manifest_audit.compute_file_sha256(new_pre_path),
            "recorded_at_utc": "2026-12-24T01:00:00Z",
        }
        overrides: dict = {
            "pre": new_pre_path,
            "pre_unblind_receipt": _dump_local("rebound_pre_receipt.json", new_pre_receipt),
            "units": _dump_local("rebound_units.json", {"units": new_units}),
        }
        if objective_units is not None:
            overrides["objective"] = _dump_local("rebound_objective.json", {"units": obj_units})
        if blind_packets is not None:
            overrides["packets"] = _dump_local("rebound_packets.json", {"packets": pkts})
        if blind_key_maps is not None:
            overrides["blind_keys"] = _dump_local("rebound_blind_keys.json", {"blind_keys": bkeys})
        if raw_rater_scores is not None:
            overrides["raw_scores"] = _dump_local("rebound_raw_scores.json", {"raw_scores": raw_sc})
        if guess_records is not None:
            overrides["guesses"] = _dump_local("rebound_guesses.json", {"guesses": guesses})
        return overrides

    def _mutate_blind_packets_and_rebind(
        self,
        root: Path,
        bundle: dict,
        mutate_all: bool,
    ) -> dict:
        pkts = json.loads(bundle["packets"].read_text(encoding="utf-8"))["packets"]
        bkeys = json.loads(bundle["blind_keys"].read_text(encoding="utf-8"))["blind_keys"]
        raw_sc = json.loads(bundle["raw_scores"].read_text(encoding="utf-8"))["raw_scores"]
        guesses = json.loads(bundle["guesses"].read_text(encoding="utf-8"))["guesses"]

        new_pkt_sha_by_unit: dict[tuple[str, str], str] = {}
        target_pkt_indices = range(len(pkts)) if mutate_all else [0]
        for idx in target_pkt_indices:
            pkt = pkts[idx]
            cand_indices = range(len(pkt["candidates"])) if mutate_all else [0]
            for c_idx in cand_indices:
                cand = pkt["candidates"][c_idx]
                cand["response_markdown"] = cand["response_markdown"] + "\n改変された盲検本文テキスト。\n"
                cand["char_count"] = len(cand["response_markdown"])
                cand["sha256"] = hashlib.sha256(cand["response_markdown"].encode("utf-8")).hexdigest()
            pkt_core = {k: v for k, v in pkt.items() if k != "packet_sha256"}
            new_sha = hashlib.sha256(
                json.dumps(pkt_core, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()
            pkt["packet_sha256"] = new_sha
            new_pkt_sha_by_unit[(pkt["task_id"], pkt["replication_id"])] = new_sha

        for bk in bkeys:
            ukey = (bk["task_id"], bk["replication_id"])
            if ukey in new_pkt_sha_by_unit:
                bk["packet_sha256"] = new_pkt_sha_by_unit[ukey]
                key_core = {
                    "task_id": bk["task_id"],
                    "replication_id": bk["replication_id"],
                    "seed_commitment_sha256": bk["seed_commitment_sha256"],
                    "packet_sha256": bk["packet_sha256"],
                    "candidate_to_group": bk["candidate_to_group"],
                }
                bk["key_seal_sha256"] = hashlib.sha256(
                    json.dumps(key_core, ensure_ascii=False, sort_keys=True).encode("utf-8")
                ).hexdigest()

        for rs in raw_sc:
            ukey = (rs["task_id"], rs["replication_id"])
            if ukey in new_pkt_sha_by_unit:
                rs["packet_sha256"] = new_pkt_sha_by_unit[ukey]
                rs["raw_scores_sha256"] = scoring_aggregator.compute_raw_scores_sha256(
                    panel_id=rs["panel_id"],
                    target_commit_sha=rs["target_commit_sha"],
                    task_id=rs["task_id"],
                    replication_id=rs["replication_id"],
                    scores=rs["scores"],
                    packet_sha256=rs["packet_sha256"],
                )

        for gr in guesses:
            ukey = (gr["task_id"], gr["replication_id"])
            if ukey in new_pkt_sha_by_unit:
                gr["packet_sha256"] = new_pkt_sha_by_unit[ukey]

        return self._rebind_stage2_for_replay_test(
            root=root,
            bundle=bundle,
            blind_packets=pkts,
            blind_key_maps=bkeys,
            raw_rater_scores=raw_sc,
            guess_records=guesses,
        )

    def test_e2e_45_finalize_full_420_objective_and_240_blind_replay_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle, sealed_dir, pub_out, priv_out, suite_path = self._build_full_finalize_fixture(Path(td))
            watched = [pub_out, priv_out, suite_path] + [
                v for k, v in bundle.items() if k != "repo" and isinstance(v, Path)
            ]
            snap = self._snapshot_bytes(watched)
            rc, rep = _run_colab_subprocess(self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out))
            self.assertEqual(rc, 0, msg=str(rep))
            self.assertTrue(rep["passed"])
            self.assertTrue(rep["formal_release_allowed"])
            self.assertEqual(rep["error_codes"], [])
            self.assertEqual(
                rep["objective_score_replay"],
                {
                    "status": "PASSED",
                    "expected_count": 420,
                    "verified_count": 420,
                    "mismatch_count": 0,
                    "missing_count": 0,
                    "not_run_count": 0,
                },
            )
            self.assertEqual(
                rep["blind_response_replay"],
                {
                    "status": "PASSED",
                    "expected_count": 240,
                    "verified_count": 240,
                    "mismatch_count": 0,
                    "missing_count": 0,
                    "not_run_count": 0,
                },
            )
            self.assertTrue(rep["release_gate_checks"]["objective_score_replay_verified"])
            self.assertTrue(rep["release_gate_checks"]["blind_response_replay_verified"])
            self.assertTrue(rep["local_receipt_consistent"])
            self.assertFalse(rep["external_receipt_pinned"])
            self._assert_bytes_unchanged(snap)

    def test_e2e_46_objective_score_replay_single_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(root)
            obj_units = json.loads(bundle["objective"].read_text(encoding="utf-8"))["units"]
            obj_units[0]["groups"]["G3"]["primary_objective_score"] = 0.0
            overrides = self._rebind_stage2_for_replay_test(root / "rebind", bundle, objective_units=obj_units)
            watched = [v for v in overrides.values() if isinstance(v, Path)] + [bundle["responses"]]
            snap = self._snapshot_bytes(watched)
            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out, overrides=overrides)
            )
            self._assert_e2e_fail(rc, rep, "OBJECTIVE_SCORE_REPLAY_MISMATCH")
            self.assertEqual(rep["objective_score_replay"]["mismatch_count"], 1)
            self.assertEqual(rep["objective_score_replay"]["verified_count"], 419)
            self.assertFalse(rep["release_gate_checks"]["objective_score_replay_verified"])
            self._assert_bytes_unchanged(snap)

    def test_e2e_47_objective_score_replay_all_420_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(root)
            obj_units = json.loads(bundle["objective"].read_text(encoding="utf-8"))["units"]
            for u in obj_units:
                for g_rec in u["groups"].values():
                    g_rec["primary_objective_score"] = 0.12345
            overrides = self._rebind_stage2_for_replay_test(root / "rebind", bundle, objective_units=obj_units)
            watched = [v for v in overrides.values() if isinstance(v, Path)] + [bundle["responses"]]
            snap = self._snapshot_bytes(watched)
            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out, overrides=overrides)
            )
            self._assert_e2e_fail(rc, rep, "OBJECTIVE_SCORE_REPLAY_MISMATCH")
            self.assertEqual(rep["objective_score_replay"]["mismatch_count"], 420)
            self.assertEqual(rep["objective_score_replay"]["verified_count"], 0)
            self._assert_bytes_unchanged(snap)

    def test_e2e_48_blind_response_replay_single_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(root)
            overrides = self._mutate_blind_packets_and_rebind(root / "rebind", bundle, mutate_all=False)
            watched = [v for v in overrides.values() if isinstance(v, Path)] + [bundle["responses"]]
            snap = self._snapshot_bytes(watched)
            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out, overrides=overrides)
            )
            self._assert_e2e_fail(rc, rep, "BLIND_RESPONSE_REPLAY_MISMATCH")
            self.assertEqual(rep["blind_response_replay"]["mismatch_count"], 1)
            self.assertEqual(rep["blind_response_replay"]["verified_count"], 239)
            self.assertFalse(rep["release_gate_checks"]["blind_response_replay_verified"])
            self._assert_bytes_unchanged(snap)

    def test_e2e_49_blind_response_replay_all_240_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(root)
            overrides = self._mutate_blind_packets_and_rebind(root / "rebind", bundle, mutate_all=True)
            watched = [v for v in overrides.values() if isinstance(v, Path)] + [bundle["responses"]]
            snap = self._snapshot_bytes(watched)
            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out, overrides=overrides)
            )
            self._assert_e2e_fail(rc, rep, "BLIND_RESPONSE_REPLAY_MISMATCH")
            self.assertEqual(rep["blind_response_replay"]["mismatch_count"], 240)
            self.assertEqual(rep["blind_response_replay"]["verified_count"], 0)
            self._assert_bytes_unchanged(snap)

    def test_e2e_50_post_seal_file_grader_modified_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(
                root, include_file_grader=True
            )
            grader_file = sealed_dir / "graders" / "grade_t10.py"
            grader_file.write_bytes(grader_file.read_bytes() + b"\n# tampered post-seal\n")
            snap = self._snapshot_bytes([grader_file, pub_out, priv_out])
            rc, rep = _run_colab_subprocess(self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out))
            self._assert_e2e_fail(rc, rep, "SEALED_DEPENDENCY_MISMATCH")
            self._assert_bytes_unchanged(snap)

    def test_e2e_51_post_seal_file_grader_deleted_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(
                root, include_file_grader=True
            )
            grader_file = sealed_dir / "graders" / "grade_t10.py"
            grader_file.unlink()
            snap = self._snapshot_bytes([pub_out, priv_out])
            rc, rep = _run_colab_subprocess(self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out))
            self._assert_e2e_fail(rc, rep, "SEALED_DEPENDENCY_MISSING")
            self._assert_bytes_unchanged(snap)

    def test_e2e_52_production_seal_without_candidate_pool_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([suite_path])
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "CANDIDATE_POOL_REQUIRED")
            self._assert_bytes_unchanged(snap)

    def test_e2e_53_seal_empty_candidate_pool_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            empty_pool = sealed_dir / "candidate_pool.json"
            empty_pool.write_bytes(b'{"candidates": []}\n')
            suite_payload["external_sampling_history"]["frozen_pool_sha256"] = manifest_audit.compute_file_sha256(
                empty_pool
            )
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([suite_path, empty_pool])
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(empty_pool),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "CANDIDATE_POOL_EMPTY")
            self._assert_bytes_unchanged(snap)

    def test_e2e_54_seal_selected_candidate_not_in_pool_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir)
            pool_path = sealed_dir / "candidate_pool.json"
            pool_obj = json.loads(pool_path.read_text(encoding="utf-8"))
            pool_obj["candidates"][0]["candidate_id"] = "cand_unrelated_not_selected"
            pool_path.write_bytes((json.dumps(pool_obj, indent=2) + "\n").encode("utf-8"))
            suite_payload["external_sampling_history"]["frozen_pool_sha256"] = manifest_audit.compute_file_sha256(
                pool_path
            )
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([suite_path, pool_path])
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(pool_path),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "SELECTED_CANDIDATE_NOT_IN_POOL")
            self._assert_bytes_unchanged(snap)

    def test_e2e_55_mandatory_hidden_test_missing_expectation_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, created_files = _make_schema_valid_12_task_suite(sealed_dir)
            # Index 9 (T10_imp) is grading_mode='hidden_tests'
            b9 = json.loads(created_files[9].read_text(encoding="utf-8"))
            b9["hidden_tests"] = [{"test_id": "unscored", "input": "x"}]
            created_files[9].write_bytes((json.dumps(b9, indent=2) + "\n").encode("utf-8"))
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            pool_path = sealed_dir / "candidate_pool.json"
            snap = self._snapshot_bytes([suite_path, created_files[9], pool_path])
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(pool_path),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "HIDDEN_TEST_EXPECTATION_MISSING")
            self._assert_bytes_unchanged(snap)

    def test_e2e_56_stage1_prereg_claude_manifest_sha256_missing_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(root)
            bad_s1 = json.loads(bundle["prereg"].read_text(encoding="utf-8"))
            bad_s1["prereg_claude_audit_manifest_sha256"] = None
            s1_core = {k: v for k, v in bad_s1.items() if k != "preregistration_lock_sha256"}
            bad_s1["preregistration_lock_sha256"] = scoring_aggregator.compute_canonical_sha256(s1_core)
            bad_s1_path = root / "prereg_no_claude_manifest.json"
            bad_s1_path.write_bytes((json.dumps(bad_s1, indent=2) + "\n").encode("utf-8"))
            bad_reg_receipt = {
                "receipt_type": "stage1_preregistration_receipt",
                "preregistration_lock_sha256": bad_s1["preregistration_lock_sha256"],
                "lock_file_sha256": manifest_audit.compute_file_sha256(bad_s1_path),
                "recorded_at_utc": "2026-12-24T00:00:00Z",
            }
            bad_reg_receipt_path = root / "reg_receipt_no_claude.json"
            bad_reg_receipt_path.write_bytes((json.dumps(bad_reg_receipt, indent=2) + "\n").encode("utf-8"))
            snap = self._snapshot_bytes([bad_s1_path, bad_reg_receipt_path])
            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(
                    bundle,
                    sealed_dir,
                    pub_out,
                    priv_out,
                    overrides={"prereg": bad_s1_path, "registration_receipt": bad_reg_receipt_path},
                )
            )
            self._assert_e2e_fail(rc, rep, "PREREG_CLAUDE_MANIFEST_MISSING")
            self._assert_bytes_unchanged(snap)

    def test_e2e_57_external_receipt_pin_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(root)
            s1_pin = manifest_audit.compute_file_sha256(bundle["registration_receipt"])
            wrong_s2_pin = "0" * 64
            snap = self._snapshot_bytes([bundle["registration_receipt"], bundle["pre_unblind_receipt"]])
            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(
                    bundle,
                    sealed_dir,
                    pub_out,
                    priv_out,
                    overrides={
                        "expected_stage1_receipt_sha256": s1_pin,
                        "expected_stage2_receipt_sha256": wrong_s2_pin,
                    },
                )
            )
            self._assert_e2e_fail(rc, rep, "EXTERNAL_RECEIPT_IDENTITY_MISMATCH")
            self.assertFalse(rep["external_receipt_pinned"])
            self._assert_bytes_unchanged(snap)

    def test_e2e_58_full_final_integration_with_external_pins_file_grader_and_full_replay_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, suite_path = self._build_full_finalize_fixture(
                root, include_file_grader=True
            )
            s1_pin = manifest_audit.compute_file_sha256(bundle["registration_receipt"])
            s2_pin = manifest_audit.compute_file_sha256(bundle["pre_unblind_receipt"])
            ext_prov_path = root / "external_provenance.json"
            ext_prov_path.write_bytes(
                (
                    json.dumps(
                        {
                            "expected_stage1_receipt_sha256": s1_pin,
                            "expected_stage2_receipt_sha256": s2_pin,
                        },
                        indent=2,
                    )
                    + "\n"
                ).encode("utf-8")
            )
            grader_file = sealed_dir / "graders" / "grade_t10.py"
            watched = [pub_out, priv_out, suite_path, grader_file, ext_prov_path] + [
                v for k, v in bundle.items() if k != "repo" and isinstance(v, Path)
            ]
            snap = self._snapshot_bytes(watched)
            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(
                    bundle,
                    sealed_dir,
                    pub_out,
                    priv_out,
                    overrides={
                        "expected_stage1_receipt_sha256": s1_pin,
                        "expected_stage2_receipt_sha256": s2_pin,
                        "external_provenance_json": ext_prov_path,
                    },
                )
            )
            self.assertEqual(rc, 0, msg=str(rep))
            self.assertTrue(rep["passed"])
            self.assertTrue(rep["formal_release_allowed"])
            self.assertTrue(rep["local_receipt_consistent"])
            self.assertTrue(rep["external_receipt_pinned"])
            self.assertEqual(rep["error_codes"], [])
            self.assertEqual(len(rep["release_gate_checks"]), 13)
            self.assertTrue(all(rep["release_gate_checks"].values()), msg=str(rep["release_gate_checks"]))
            self.assertEqual(
                rep["objective_score_replay"],
                {
                    "status": "PASSED",
                    "expected_count": 420,
                    "verified_count": 420,
                    "mismatch_count": 0,
                    "missing_count": 0,
                    "not_run_count": 0,
                },
            )
            self.assertEqual(
                rep["blind_response_replay"],
                {
                    "status": "PASSED",
                    "expected_count": 240,
                    "verified_count": 240,
                    "mismatch_count": 0,
                    "missing_count": 0,
                    "not_run_count": 0,
                },
            )
            self.assertTrue(rep["reveal_verify_report"]["dependencies_verified"])
            self.assertEqual(rep["reveal_verify_report"]["reveal_report"]["dependencies_verified_count"], 2)
            self._assert_bytes_unchanged(snap)

    def test_e2e_59_tampered_file_grader_never_executed_and_replay_not_run(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(
                root, include_file_grader=True
            )
            marker_file = root / "tampered_grader_executed.marker"
            grader_file = sealed_dir / "graders" / "grade_t10.py"
            malicious_code = (
                f"from pathlib import Path\n"
                f"Path({str(marker_file)!r}).write_text('EXECUTED', encoding='utf-8')\n"
                f"def grade_T10_imp(case_input, reference_answer):\n"
                f"    Path({str(marker_file)!r}).write_text('CALLED', encoding='utf-8')\n"
                f"    return 1.0\n"
            )
            grader_file.write_bytes(malicious_code.encode("utf-8"))
            snap = self._snapshot_bytes([grader_file, pub_out, priv_out])
            rc, rep = _run_colab_subprocess(self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out))
            self._assert_e2e_fail(rc, rep, "SEALED_DEPENDENCY_MISMATCH")
            self.assertFalse(rep["publication_authorized"])
            self.assertEqual(rep["objective_score_replay"]["status"], "NOT_RUN")
            self.assertEqual(rep["objective_score_replay"]["reason"], "SEALED_EVIDENCE_VERIFICATION_FAILED")
            self.assertEqual(rep["objective_score_replay"]["not_run_count"], 420)
            self.assertEqual(rep["objective_score_replay"]["mismatch_count"], 0)
            self.assertEqual(rep["blind_response_replay"]["status"], "NOT_RUN")
            self.assertEqual(rep["blind_response_replay"]["not_run_count"], 240)
            self.assertFalse(marker_file.exists(), msg="Tampered file-based grader MUST NEVER be executed!")
            self._assert_bytes_unchanged(snap)

    def test_e2e_60_missing_file_grader_stops_replay_with_not_run(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(
                root, include_file_grader=True
            )
            grader_file = sealed_dir / "graders" / "grade_t10.py"
            grader_file.unlink()
            snap = self._snapshot_bytes([pub_out, priv_out])
            rc, rep = _run_colab_subprocess(self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out))
            self._assert_e2e_fail(rc, rep, "SEALED_DEPENDENCY_MISSING")
            self.assertFalse(rep["publication_authorized"])
            self.assertEqual(rep["objective_score_replay"]["status"], "NOT_RUN")
            self.assertEqual(rep["objective_score_replay"]["reason"], "SEALED_EVIDENCE_VERIFICATION_FAILED")
            self.assertEqual(rep["objective_score_replay"]["not_run_count"], 420)
            self.assertEqual(rep["objective_score_replay"]["mismatch_count"], 0)
            self.assertEqual(rep["blind_response_replay"]["status"], "NOT_RUN")
            self.assertEqual(rep["blind_response_replay"]["not_run_count"], 240)
            self._assert_bytes_unchanged(snap)

    def test_e2e_61_non_numeric_expected_without_expected_score_rejected(self) -> None:
        for label, bad_expected in (
            ("unrelated_string", "totally unrelated output"),
            ("nonsense_dict", {"nonsense": False}),
        ):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                sealed_dir = root / "sealed"
                suite_payload, created_files = _make_schema_valid_12_task_suite(sealed_dir)
                b9 = json.loads(created_files[9].read_text(encoding="utf-8"))
                b9["hidden_tests"] = [{"test_id": f"ht_{label}", "input": "x", "expected": bad_expected}]
                created_files[9].write_bytes((json.dumps(b9, indent=2) + "\n").encode("utf-8"))
                suite_path = sealed_dir / "suite.json"
                suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
                pool_path = sealed_dir / "candidate_pool.json"
                snap = self._snapshot_bytes([suite_path, created_files[9], pool_path])
                rc, rep = _run_colab_subprocess(
                    [
                        "--mode", "seal",
                        "--sealed-dir", str(sealed_dir),
                        "--suite-json", str(suite_path),
                        "--candidate-pool-json", str(pool_path),
                        "--public-out", str(root / "pub.json"),
                        "--private-out", str(sealed_dir / "priv.json"),
                    ]
                )
                self._assert_e2e_fail(rc, rep, "HIDDEN_TEST_EXPECTATION_UNVERIFIABLE")
                self._assert_bytes_unchanged(snap)

    def test_e2e_62_out_of_range_numeric_expected_without_expected_score_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, created_files = _make_schema_valid_12_task_suite(sealed_dir)
            b9 = json.loads(created_files[9].read_text(encoding="utf-8"))
            b9["hidden_tests"] = [{"test_id": "ht_oob_num", "input": "x", "expected": 12345}]
            created_files[9].write_bytes((json.dumps(b9, indent=2) + "\n").encode("utf-8"))
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            pool_path = sealed_dir / "candidate_pool.json"
            snap = self._snapshot_bytes([suite_path, created_files[9], pool_path])
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(pool_path),
                    "--public-out", str(root / "pub.json"),
                    "--private-out", str(sealed_dir / "priv.json"),
                ]
            )
            self._assert_e2e_fail(rc, rep, "HIDDEN_TEST_EXPECTATION_UNVERIFIABLE")
            self._assert_bytes_unchanged(snap)

    def test_e2e_63_explicit_expected_score_hidden_test_self_verification_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, _ = _make_schema_valid_12_task_suite(sealed_dir, include_file_grader=True)
            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            pool_path = sealed_dir / "candidate_pool.json"
            pub_out = root / "pub.json"
            priv_out = sealed_dir / "priv.json"
            snap = self._snapshot_bytes([suite_path, pool_path, sealed_dir / "graders" / "grade_t10.py"])
            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(pool_path),
                    "--public-out", str(pub_out),
                    "--private-out", str(priv_out),
                ]
            )
            self.assertEqual(rc, 0, msg=str(rep))
            self.assertTrue(rep["passed"])
            self.assertTrue(rep["sealing_allowed"])
            self.assertFalse(rep["formal_release_allowed"])
            ht = rep["hidden_test_self_verification"]
            self.assertEqual(ht["skipped_count"], 0)
            self.assertEqual(ht["declared_count"], 3)
            self.assertEqual(ht["executed_count"], 3)
            self.assertEqual(ht["passed_count"], 3)
            self.assertEqual(list(sealed_dir.rglob("__pycache__")), [])
            self._assert_bytes_unchanged(snap)

    def test_e2e_64_full_final_integration_with_publication_authorized_and_dual_series_60_58(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, suite_path = self._build_full_finalize_fixture(
                root,
                include_file_grader=True,
                excluded_units=["T01_emp::rep_01", "T01_emp::rep_02"],
            )
            s1_pin = manifest_audit.compute_file_sha256(bundle["registration_receipt"])
            s2_pin = manifest_audit.compute_file_sha256(bundle["pre_unblind_receipt"])
            ext_prov_path = root / "external_provenance.json"
            ext_prov_path.write_bytes(
                (
                    json.dumps(
                        {
                            "expected_stage1_receipt_sha256": s1_pin,
                            "expected_stage2_receipt_sha256": s2_pin,
                        },
                        indent=2,
                    )
                    + "\n"
                ).encode("utf-8")
            )
            grader_file = sealed_dir / "graders" / "grade_t10.py"
            watched = [pub_out, priv_out, suite_path, grader_file, ext_prov_path] + [
                v for k, v in bundle.items() if k != "repo" and isinstance(v, Path)
            ]
            snap = self._snapshot_bytes(watched)
            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(
                    bundle,
                    sealed_dir,
                    pub_out,
                    priv_out,
                    overrides={
                        "expected_stage1_receipt_sha256": s1_pin,
                        "expected_stage2_receipt_sha256": s2_pin,
                        "external_provenance_json": ext_prov_path,
                    },
                )
            )
            self.assertEqual(rc, 0, msg=str(rep))
            self.assertTrue(rep["passed"])
            self.assertTrue(rep["formal_release_allowed"])
            self.assertTrue(rep["local_receipt_consistent"])
            self.assertTrue(rep["external_receipt_pinned"])
            self.assertTrue(rep["publication_authorized"])
            self.assertEqual(rep["error_codes"], [])
            self.assertEqual(len(rep["release_gate_checks"]), 13)
            self.assertTrue(all(rep["release_gate_checks"].values()), msg=str(rep["release_gate_checks"]))
            self.assertEqual(
                rep["objective_score_replay"],
                {
                    "status": "PASSED",
                    "expected_count": 420,
                    "verified_count": 420,
                    "mismatch_count": 0,
                    "missing_count": 0,
                    "not_run_count": 0,
                },
            )
            self.assertEqual(
                rep["blind_response_replay"],
                {
                    "status": "PASSED",
                    "expected_count": 240,
                    "verified_count": 240,
                    "mismatch_count": 0,
                    "missing_count": 0,
                    "not_run_count": 0,
                },
            )
            audit_rep = rep["audit_run_report"]
            self.assertEqual(audit_rep["primary_all_attempts"]["included_unit_count"], 60)
            self.assertEqual(audit_rep["primary_all_attempts"]["included_eval_records"], 720)
            self.assertEqual(audit_rep["sensitivity_preregistered"]["included_unit_count"], 58)
            self.assertEqual(audit_rep["sensitivity_preregistered"]["included_eval_records"], 696)
            self.assertEqual(list(sealed_dir.rglob("__pycache__")), [])
            self._assert_bytes_unchanged(snap)

    @staticmethod
    def _plant_stale_pyc_matching_stat(
        grader_file: Path,
        stale_source: str,
        current_source: str,
    ) -> Path:
        """Plant a TIMESTAMP .pyc for stale_source whose recorded size & mtime exactly match current_source."""
        stale_b = stale_source.encode("utf-8")
        curr_b = current_source.encode("utf-8")
        target_len = max(len(stale_b), len(curr_b)) + 4
        if len(stale_b) < target_len:
            stale_b = stale_b + b"\n#" + (b"a" * (target_len - len(stale_b) - 2))
        if len(curr_b) < target_len:
            curr_b = curr_b + b"\n#" + (b"b" * (target_len - len(curr_b) - 2))

        grader_file.write_bytes(stale_b)
        pyc_path = Path(
            py_compile.compile(
                str(grader_file),
                doraise=True,
                invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
            )
        )
        st = grader_file.stat()
        grader_file.write_bytes(curr_b)
        os.utime(grader_file, ns=(st.st_atime_ns, st.st_mtime_ns))
        return pyc_path

    def test_e2e_65_stale_pyc_passing_cache_cannot_hide_failing_grader_on_seal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            suite_payload, created_files = _make_schema_valid_12_task_suite(sealed_dir, include_file_grader=True)
            grader_file = sealed_dir / "graders" / "grade_t10.py"
            old_a_marker = root / "old_version_a_executed.marker"

            # Version A: passes self-test AND writes marker if executed
            stale_passing_a = (
                f"from pathlib import Path\n"
                f"Path({str(old_a_marker)!r}).write_text('A_LOADED', encoding='utf-8')\n"
                f"def grade_T10_imp(case_input, reference_answer):\n"
                f"    if case_input in ('valid_sample', 'x'):\n"
                f"        return 1.0\n"
                f"    if case_input == 'wrong_sample':\n"
                f"        return 0.0\n"
                f"    if case_input == 'edge_sample':\n"
                f"        return 0.5\n"
                f"    return 0.0\n"
            )
            # Version B: fails self-test (returns 0.0 for valid_sample)
            current_failing_b = (
                "def grade_T10_imp(case_input, reference_answer):\n"
                "    return 0.0\n"
            )
            pyc_path = self._plant_stale_pyc_matching_stat(grader_file, stale_passing_a, current_failing_b)
            self.assertTrue(pyc_path.is_file())

            # Update T10_imp bundle's file_sha256 to match current_failing_b on disk
            b9 = json.loads(created_files[9].read_text(encoding="utf-8"))
            b9["grader"]["file_sha256"] = manifest_audit.compute_file_sha256(grader_file)
            created_files[9].write_bytes((json.dumps(b9, indent=2) + "\n").encode("utf-8"))

            suite_path = sealed_dir / "suite.json"
            suite_path.write_bytes((json.dumps(suite_payload, indent=2) + "\n").encode("utf-8"))
            pool_path = sealed_dir / "candidate_pool.json"
            pub_out = root / "pub.json"
            priv_out = sealed_dir / "priv.json"

            rc, rep = _run_colab_subprocess(
                [
                    "--mode", "seal",
                    "--sealed-dir", str(sealed_dir),
                    "--suite-json", str(suite_path),
                    "--candidate-pool-json", str(pool_path),
                    "--public-out", str(pub_out),
                    "--private-out", str(priv_out),
                ]
            )
            self.assertEqual(rc, 1, msg=str(rep))
            self.assertIs(rep["passed"], False)
            self.assertIs(rep["formal_release_allowed"], False)
            self.assertIn("GRADER_SELF_TEST_FAILED", rep["error_codes"])
            self.assertFalse(old_a_marker.exists(), msg="Stale .pyc version A MUST NOT be executed!")
            self.assertFalse(pub_out.exists())
            self.assertFalse(priv_out.exists())

    def test_e2e_66_stale_pyc_cache_does_not_affect_finalize_replay_or_statistics(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(
                root, include_file_grader=True
            )
            grader_file = sealed_dir / "graders" / "grade_t10.py"
            sealed_b_bytes = grader_file.read_bytes()
            old_a_marker = root / "stale_a_finalize.marker"

            # Build stale version A with EXACT same byte length as sealed version B
            stale_a_code = (
                f"from pathlib import Path\n"
                f"Path({str(old_a_marker)!r}).write_text('A_EXEC', encoding='utf-8')\n"
                f"def grade_T10_imp(case_input, reference_answer):\n"
                f"    return 0.11\n"
            ).encode("utf-8")
            self.assertLessEqual(len(stale_a_code) + 2, len(sealed_b_bytes))
            stale_a_padded = stale_a_code + b"\n#" + (b"x" * (len(sealed_b_bytes) - len(stale_a_code) - 2))
            self.assertEqual(len(stale_a_padded), len(sealed_b_bytes))

            grader_file.write_bytes(stale_a_padded)
            pyc_path = Path(
                py_compile.compile(
                    str(grader_file),
                    doraise=True,
                    invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
                )
            )
            st = grader_file.stat()
            grader_file.write_bytes(sealed_b_bytes)
            os.utime(grader_file, ns=(st.st_atime_ns, st.st_mtime_ns))
            self.assertTrue(pyc_path.is_file())

            s1_pin = manifest_audit.compute_file_sha256(bundle["registration_receipt"])
            s2_pin = manifest_audit.compute_file_sha256(bundle["pre_unblind_receipt"])
            overrides = {
                "expected_stage1_receipt_sha256": s1_pin,
                "expected_stage2_receipt_sha256": s2_pin,
            }

            rc_with_pyc, rep_with_pyc = _run_colab_subprocess(
                self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out, overrides=overrides)
            )
            self.assertEqual(rc_with_pyc, 0, msg=str(rep_with_pyc))
            self.assertTrue(rep_with_pyc["passed"])
            self.assertTrue(rep_with_pyc["publication_authorized"])
            self.assertEqual(rep_with_pyc["error_codes"], [])
            self.assertEqual(len(rep_with_pyc["release_gate_checks"]), 13)
            self.assertTrue(all(rep_with_pyc["release_gate_checks"].values()))
            self.assertEqual(rep_with_pyc["objective_score_replay"]["verified_count"], 420)
            self.assertEqual(rep_with_pyc["blind_response_replay"]["verified_count"], 240)
            self.assertFalse(old_a_marker.exists(), msg="Stale .pyc version A MUST NOT be executed!")

            # Remove __pycache__ and verify identical replay & primary statistics
            shutil.rmtree(pyc_path.parent)
            rc_no_pyc, rep_no_pyc = _run_colab_subprocess(
                self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out, overrides=overrides)
            )
            self.assertEqual(rc_no_pyc, 0, msg=str(rep_no_pyc))
            self.assertEqual(rep_with_pyc["objective_score_replay"], rep_no_pyc["objective_score_replay"])
            self.assertEqual(rep_with_pyc["blind_response_replay"], rep_no_pyc["blind_response_replay"])
            self.assertEqual(
                rep_with_pyc["audit_run_report"]["primary_all_attempts"],
                rep_no_pyc["audit_run_report"]["primary_all_attempts"],
            )

    def test_e2e_67_old_grader_recorded_scores_with_stale_pyc_rejected_on_finalize(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle, sealed_dir, pub_out, priv_out, _ = self._build_full_finalize_fixture(
                root, include_file_grader=True
            )
            grader_file = sealed_dir / "graders" / "grade_t10.py"
            sealed_b_bytes = grader_file.read_bytes()

            # Plant stale .pyc for old version A that returns 0.33 for all T10_imp responses
            stale_a_code = (
                "def grade_T10_imp(case_input, reference_answer):\n"
                "    return 0.33\n"
            ).encode("utf-8")
            stale_a_padded = stale_a_code + b"\n#" + (b"y" * (len(sealed_b_bytes) - len(stale_a_code) - 2))
            grader_file.write_bytes(stale_a_padded)
            pyc_path = Path(
                py_compile.compile(
                    str(grader_file),
                    doraise=True,
                    invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
                )
            )
            st = grader_file.stat()
            grader_file.write_bytes(sealed_b_bytes)
            os.utime(grader_file, ns=(st.st_atime_ns, st.st_mtime_ns))
            self.assertTrue(pyc_path.is_file())

            # Record old version A's scores (0.33) for T10_imp and rebind Stage 2
            obj_units = json.loads(bundle["objective"].read_text(encoding="utf-8"))["units"]
            for u in obj_units:
                if u["task_id"] == "T10_imp":
                    for g_rec in u["groups"].values():
                        g_rec["primary_objective_score"] = 0.33
            overrides = self._rebind_stage2_for_replay_test(root / "rebind", bundle, objective_units=obj_units)
            overrides["expected_stage1_receipt_sha256"] = manifest_audit.compute_file_sha256(
                bundle["registration_receipt"]
            )
            overrides["expected_stage2_receipt_sha256"] = manifest_audit.compute_file_sha256(
                overrides["pre_unblind_receipt"]
            )

            rc, rep = _run_colab_subprocess(
                self._finalize_cli_args(bundle, sealed_dir, pub_out, priv_out, overrides=overrides)
            )
            self.assertEqual(rc, 1, msg=str(rep))
            self.assertIs(rep["passed"], False)
            self.assertIs(rep["publication_authorized"], False)
            self.assertIn("OBJECTIVE_SCORE_REPLAY_MISMATCH", rep["error_codes"])
            self.assertEqual(rep["objective_score_replay"]["mismatch_count"], 35)
            self.assertEqual(rep["objective_score_replay"]["verified_count"], 385)

    def test_e2e_68_subprocess_verified_bytes_rejects_hash_mismatch_and_invalid_hash_across_all_3_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sealed_dir = root / "sealed"
            grader_file = sealed_dir / "graders" / "spy_grader.py"
            grader_file.parent.mkdir(parents=True, exist_ok=True)
            load_marker = root / "module_loaded.marker"
            call_marker = root / "function_called.marker"

            spy_code = (
                f"from pathlib import Path\n"
                f"Path({str(load_marker)!r}).write_text('LOADED', encoding='utf-8')\n"
                f"def grade_spy(case_input, reference_answer):\n"
                f"    Path({str(call_marker)!r}).write_text('CALLED', encoding='utf-8')\n"
                f"    return 1.0\n"
            )
            grader_file.write_bytes(spy_code.encode("utf-8"))

            driver = (
                "import json, sys\n"
                "from pathlib import Path\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "from src import task_validator\n"
                "sealed_root = Path(sys.argv[2])\n"
                "results = {}\n"
                "for label, bad_sha in [('mismatch', '0' * 64), ('missing', None), ('invalid', 'not-a-hex-sha')]:\n"
                "    bundle = {\n"
                "        'task_id': 'T10_imp',\n"
                "        'reference_answer': 'ref',\n"
                "        'grader': {\n"
                "            'type': 'hidden_tests',\n"
                "            'entrypoint': 'grade_spy',\n"
                "            'file_relative_path': 'graders/spy_grader.py',\n"
                "            'file_sha256': bad_sha,\n"
                "        },\n"
                "        'validation_cases': {\n"
                "            'correct': [{'input': 'ok', 'expected_score': 1.0}],\n"
                "            'incorrect': [{'input': 'no', 'expected_score': 0.0}],\n"
                "            'boundary': [{'input': 'edge', 'expected_score': 0.5}],\n"
                "        },\n"
                "        'hidden_tests': [{'test_id': 'h1', 'input': 'ok', 'expected_score': 1.0}],\n"
                "    }\n"
                "    single_rejected = False\n"
                "    try:\n"
                "        task_validator.grade_saved_response(bundle, 'ok', sealed_root=sealed_root, expected_grader_sha256=bad_sha)\n"
                "    except task_validator.TaskSuiteValidationError:\n"
                "        single_rejected = True\n"
                "    batch_rejected = False\n"
                "    try:\n"
                "        task_validator.grade_saved_responses_batch(bundle, ['ok', 'no'], sealed_root=sealed_root, expected_grader_sha256=bad_sha)\n"
                "    except task_validator.TaskSuiteValidationError:\n"
                "        batch_rejected = True\n"
                "    st_rep = task_validator.run_grader_self_test(bundle, sealed_root=sealed_root)\n"
                "    selftest_rejected = (st_rep['passed'] is False)\n"
                "    results[label] = {\n"
                "        'single_rejected': single_rejected,\n"
                "        'batch_rejected': batch_rejected,\n"
                "        'selftest_rejected': selftest_rejected,\n"
                "    }\n"
                "print(json.dumps(results))\n"
            )
            proc = subprocess.run(
                [sys.executable, "-B", "-c", driver, str(REPO_ROOT), str(sealed_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            res = json.loads(proc.stdout)
            for label in ("mismatch", "missing", "invalid"):
                self.assertTrue(res[label]["single_rejected"], msg=f"{label}: single not rejected")
                self.assertTrue(res[label]["batch_rejected"], msg=f"{label}: batch not rejected")
                self.assertTrue(res[label]["selftest_rejected"], msg=f"{label}: self-test not rejected")
            self.assertFalse(load_marker.exists(), msg="Grader module MUST NOT be loaded when SHA-256 fails!")
            self.assertFalse(call_marker.exists(), msg="Grader function MUST NOT be called when SHA-256 fails!")


if __name__ == "__main__":
    unittest.main()
