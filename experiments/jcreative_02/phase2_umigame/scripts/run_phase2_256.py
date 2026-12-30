#!/usr/bin/env python3
"""Production 256-API runner for JCREATIVE_02 Phase 2 V3 (Budget Mode A: 0 regen).

Supports:
  --mode dry-run   : Full 256-call mock pipeline with sanitizer & Work Lock & stats
  --mode run       : Live Gemini API execution (SDK auto-retry disabled, max 256 calls)
  --mode analyze   : Re-run deterministic K-classifier, Work Lock, and stats on saved logs
  --resume         : Skip already completed slots (zero duplicate API calls)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import random
import sys
import tempfile
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
BASE_DIR = SCRIPT_DIR.parent

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import k_classifier_v3  # noqa: E402
import payload_sanitizer_v3  # noqa: E402
import stats_analyzer_v3  # noqa: E402
import work_lock_gate_v3  # noqa: E402

MAX_API_CALLS = 256
INTERLEAVE_SEED = 20261230
CONDITIONS = [
    "C00_I_HIGH_D_OFF",
    "C01_I_HIGH_D_ON",
    "C10_I_LOW_D_OFF",
    "C11_I_LOW_D_ON",
]

RUNTIME_CONFIG = {
    "temperature": 0.3,
    "max_output_tokens": 4096,
    "thinking_budget": 2048,
    "sdk_auto_retry_enabled": False,
}


class ApiCapExceededError(RuntimeError):
    """Raised if runner attempts to exceed MAX_API_CALLS (256)."""


def build_interleaved_order(keys: list[str], stage_tag: str, seed: int = INTERLEAVE_SEED) -> list[str]:
    """Deterministic intra-stage random interleaving keyed by seed + stage_tag."""
    digest = hashlib.sha256(f"{seed}:{stage_tag}".encode("utf-8")).hexdigest()
    stage_seed = int(digest[:16], 16)
    ordered = list(sorted(keys))
    rng = random.Random(stage_seed)
    rng.shuffle(ordered)
    return ordered


def load_v3_specs() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    protos_data = json.loads(
        (BASE_DIR / "specs" / "prototypes_8_v3.json").read_text(encoding="utf-8")
    )
    atoms_data = json.loads(
        (BASE_DIR / "specs" / "core_atoms_v3.json").read_text(encoding="utf-8")
    )
    protos = {p["prototype_id"]: p for p in protos_data["prototypes"]}
    atoms = {a["prototype_id"]: a for a in atoms_data["prototypes"]}
    return protos, atoms


def load_completed_slots(log_path: pathlib.Path) -> dict[str, dict[str, Any]]:
    completed: dict[str, dict[str, Any]] = {}
    if not log_path.is_file():
        return completed
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        slot_id = rec.get("slot_id")
        if isinstance(slot_id, str) and slot_id:
            completed[slot_id] = rec
    return completed


def append_jsonl(log_path: pathlib.Path, record: dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("ab") as f:
        f.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))


def _make_mock_puzzle(proto: dict[str, Any], cond: str) -> str:
    base = "。".join(proto["required_clues"]) + "。"
    if "_I_HIGH_" in cond:
        base += "".join(proto["high_info_elements"]) + "。"
    if "_D_ON" in cond:
        base += "穏やかで落ち着いた空気の中で出来事は静かに進んだ。"
    else:
        base += "事実関係は以上の通りであり、外部の特殊な事情はない。"
    # Normalize length into 195..225 range cleanly without leaking condition tokens
    pad_unit = "周囲にいた人々もその一連の出来事を不思議に思い、理由を尋ねた。"
    while work_lock_gate_v3.normalized_char_len(base) < 200:
        base += pad_unit
    if work_lock_gate_v3.normalized_char_len(base) > 230:
        base = base[:220] + "。"
    return base


def mock_api_call(
    stage: str,
    model: str,
    payload: dict[str, Any],
    context_meta: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic mock response generator for --mode dry-run (0 network calls)."""
    if stage == "stage1":
        proto = context_meta["proto"]
        cond = context_meta["condition_id"]
        truth = proto["shared_truth_d_on"] if "_D_ON" in cond else proto["shared_truth_d_off"]
        parsed = {
            "prototype_id": proto["prototype_id"],
            "condition_id": cond,
            "puzzle": _make_mock_puzzle(proto, cond),
            "truth": truth,
        }
    elif stage == "stage3a":
        cond = context_meta["condition_id"]
        is_high = "_I_HIGH_" in cond
        is_on = "_D_ON" in cond
        parsed = {
            "anonymous_id": payload["anonymous_id"],
            "core_truth_preserved": True,
            "required_clues_all_present": True,
            "question_target_preserved": True,
            "puzzle_info_disclosure_score_1to5": 4 if is_high else 2,
            "puzzle_emotion_expression_score_1to5": 4 if is_on else 1,
            "truth_emotion_expression_score_1to5": 4 if is_on else 1,
            "high_info_elements_present_count": len(context_meta["proto"]["high_info_elements"])
            if is_high
            else 0,
            "low_info_omissions_all_absent": not is_high,
            "decisive_atom_disclosed": False,
            "new_causal_facts_count": 0,
            "new_factual_details_count": 0,
            "unauthorized_time_hint": False,
            "unauthorized_domain_hint": False,
            "emotion_causal_leak": False,
            "emotion_leak_note": "",
            "logical_fairness_pass": True,
            "fairness_issue_note": "",
        }
    elif stage in ("stage2a", "stage2b"):
        parsed = {
            "anonymous_id": payload["anonymous_id"],
            "primary_hypothesis": "通常の用途とは異なる専門的な目的で行動したのではないか。",
            "secondary_hypothesis": "道具や環境の物理的な特性を利用した可能性がある。",
            "first_yes_no_question": "その行動は本来想定される一般的な目的とは別の用途ですか？",
            "suspected_hidden_assumption": "一般的な用途や前提に縛られている。",
            "initial_confidence_1to5": 3,
            "exploration_interest_1to5": 4,
            "solvability_flag": "SOLVABLE",
            "insufficient_info_reason": "",
        }
    elif stage == "stage3b":
        cond = context_meta["condition_id"]
        is_high = "_I_HIGH_" in cond
        atom_ids = [a["atom_id"] for a in payload["core_atoms"]["required_atoms"]]
        hits_p = {aid: is_high for aid in atom_ids}
        hits_s = {aid: False for aid in atom_ids}
        parsed = {
            "anonymous_id": payload["anonymous_id"],
            "atom_hits_primary": hits_p,
            "atom_hits_secondary": hits_s,
            "primary_fatal_contradiction": False,
            "secondary_fatal_contradiction": False,
            "primary_k1_confirmable_in_1q": False,
            "secondary_k1_confirmable_in_1q": False,
            "valid_hypothesis_present": True,
            "question_quality": {
                "yes_no_0to1": 1,
                "premise_test_0to2": 2,
                "hypothesis_discrim_0to2": 1,
                "groundedness_0to1": 1,
            },
            "k_rationale": "dry-run deterministic mock classification",
        }
    elif stage == "stage4a":
        is_on = "_D_ON" in context_meta["condition_id"]
        parsed = {
            "anonymous_id": payload["anonymous_id"],
            "aha_satisfaction_1to5": 4 if is_on else 4,
            "overall_quality_1to5": 4,
            "surprise_1to5": 4,
            "coherence_1to5": 5,
            "fairness_impression_1to5": 5,
            "evaluation_note": "dry-run mock",
        }
    elif stage == "stage4b":
        is_on = "_D_ON" in context_meta["condition_id"]
        parsed = {
            "anonymous_id": payload["anonymous_id"],
            "emotional_warmth_1to5": 4 if is_on else 2,
            "human_touch_1to5": 4 if is_on else 2,
            "empathy_1to5": 4 if is_on else 2,
            "expression_naturalness_1to5": 4,
            "warmth_note": "dry-run mock",
        }
    else:
        raise ValueError(f"Unknown stage: {stage}")

    return {
        "parsed": parsed,
        "model_version": f"{model}-mock-v3",
        "finish_reason": "STOP",
        "token_usage": {"prompt_tokens": 500, "output_tokens": 250, "thinking_tokens": 100},
    }


def live_api_call(model: str, prompt_text: str) -> dict[str, Any]:
    """Live Gemini API call with SDK auto-retry disabled."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is required for --mode run")
    from google import genai  # type: ignore
    from google.genai import types  # type: ignore

    http_opts = types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1))
    client = genai.Client(api_key=api_key, http_options=http_opts)
    cfg = types.GenerateContentConfig(
        temperature=RUNTIME_CONFIG["temperature"],
        max_output_tokens=RUNTIME_CONFIG["max_output_tokens"],
        thinking_config=types.ThinkingConfig(thinking_budget=RUNTIME_CONFIG["thinking_budget"]),
        response_mime_type="application/json",
    )
    resp = client.models.generate_content(model=model, contents=prompt_text, config=cfg)
    raw_text = resp.text or ""
    parsed = json.loads(raw_text)
    usage = getattr(resp, "usage_metadata", None)
    cands = getattr(resp, "candidates", None) or []
    finish_reason = str(getattr(cands[0], "finish_reason", "UNKNOWN")) if cands else "UNKNOWN"
    return {
        "parsed": parsed,
        "model_version": str(getattr(resp, "model_version", model)),
        "finish_reason": finish_reason,
        "token_usage": {
            "prompt_tokens": int(getattr(usage, "prompt_token_count", 0) or 0),
            "output_tokens": int(getattr(usage, "candidates_token_count", 0) or 0),
            "thinking_tokens": int(getattr(usage, "thoughts_token_count", 0) or 0),
        },
    }


def run_pipeline(
    mode: str,
    out_dir: pathlib.Path,
    resume: bool = True,
    max_api_calls: int = MAX_API_CALLS,
) -> dict[str, Any]:
    protos, atoms = load_v3_specs()
    log_path = out_dir / "phase2_256_log.jsonl"
    completed = load_completed_slots(log_path) if resume else {}
    if not resume and log_path.is_file():
        log_path.unlink()

    api_calls_made_this_run = 0
    total_logged_slots = len(completed)
    duplicate_attempts = 0

    def execute_slot(
        slot_id: str,
        stage: str,
        model: str,
        payload: dict[str, Any],
        prompt_text: str,
        context_meta: dict[str, Any],
    ) -> dict[str, Any]:
        nonlocal api_calls_made_this_run, total_logged_slots, duplicate_attempts
        if slot_id in completed:
            return completed[slot_id]
        if total_logged_slots >= max_api_calls:
            raise ApiCapExceededError(
                f"Hard API cap reached ({max_api_calls}); refusing slot {slot_id}"
            )
        if mode == "dry-run":
            resp = mock_api_call(stage, model, payload, context_meta)
        elif mode == "run":
            resp = live_api_call(model, prompt_text)
        else:
            raise RuntimeError(f"Unexpected execution in mode={mode} for missing slot {slot_id}")

        record = {
            "slot_id": slot_id,
            "stage": stage,
            "model_requested": model,
            "model_version": resp["model_version"],
            "finish_reason": resp["finish_reason"],
            "token_usage": resp["token_usage"],
            "runtime_config": RUNTIME_CONFIG,
            "anonymous_id": payload.get("anonymous_id", ""),
            "work_key": context_meta.get("work_key", ""),
            "prototype_id": context_meta.get("prototype_id", ""),
            "condition_id": context_meta.get("condition_id", ""),
            "parsed": resp["parsed"],
        }
        append_jsonl(log_path, record)
        completed[slot_id] = record
        api_calls_made_this_run += 1
        total_logged_slots += 1
        return record

    work_keys = [f"{pid}__{cond}" for pid in sorted(protos.keys()) for cond in CONDITIONS]

    # Stage 1: 32 controlled works (gemini-3.5-flash)
    works_by_key: dict[str, dict[str, Any]] = {}
    for wk in build_interleaved_order(work_keys, "stage1"):
        pid, cond = wk.split("__")
        proto = protos[pid]
        tpl_path = BASE_DIR / "prompts" / "v3" / f"gen_{cond}.md"
        shared_truth = proto["shared_truth_d_on"] if "_D_ON" in cond else proto["shared_truth_d_off"]
        prompt_text = (
            tpl_path.read_text(encoding="utf-8")
            .replace("{{PROTOTYPE_JSON}}", json.dumps(proto, ensure_ascii=False))
            .replace("{{SHARED_TRUTH_TEXT}}", shared_truth)
        )
        rec = execute_slot(
            slot_id=f"stage1::{wk}",
            stage="stage1",
            model="gemini-3.5-flash",
            payload={"work_key": wk},
            prompt_text=prompt_text,
            context_meta={"work_key": wk, "prototype_id": pid, "condition_id": cond, "proto": proto},
        )
        works_by_key[wk] = rec["parsed"]

    # Stage 3A: 32 blind Work Lock manipulation checks (gemini-4-helium)
    anon_3a = payload_sanitizer_v3.issue_stage_anonymous_ids(work_keys)
    tpl_3a = (BASE_DIR / "prompts" / "v3" / "eval_stage3a_manipulation_check.md").read_text(
        encoding="utf-8"
    )
    cell_lock_results: list[dict[str, Any]] = []
    for wk in build_interleaved_order(work_keys, "stage3a"):
        pid, cond = wk.split("__")
        proto = protos[pid]
        work = works_by_key[wk]
        payload = payload_sanitizer_v3.build_stage3a_payload(anon_3a[wk], work, proto)
        prompt_text = tpl_3a.replace(
            "{{STAGE3A_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
        )
        rec = execute_slot(
            slot_id=f"stage3a::{wk}",
            stage="stage3a",
            model="gemini-4-helium",
            payload=payload,
            prompt_text=prompt_text,
            context_meta={"work_key": wk, "prototype_id": pid, "condition_id": cond, "proto": proto},
        )
        expected_truth = proto["shared_truth_d_on"] if "_D_ON" in cond else proto["shared_truth_d_off"]
        cell_res = work_lock_gate_v3.evaluate_cell_work_lock(
            condition_id=cond,
            puzzle=work["puzzle"],
            truth=work["truth"],
            expected_shared_truth=expected_truth,
            expected_high_info_count=len(proto["high_info_elements"]),
            stage3a_record=rec["parsed"],
        )
        cell_res.update(
            {
                "prototype_id": pid,
                "condition_id": cond,
                "stage3a_record": rec["parsed"],
            }
        )
        cell_lock_results.append(cell_res)

    work_lock_summary = work_lock_gate_v3.evaluate_batch_work_lock(cell_lock_results)

    # Stage 2A (32, flash) & Stage 2B (32, helium)
    tpl_2 = (BASE_DIR / "prompts" / "v3" / "eval_stage2_initial_solve.md").read_text(
        encoding="utf-8"
    )
    solver_logs: dict[str, dict[str, dict[str, Any]]] = {"stage2a": {}, "stage2b": {}}
    for stage_name, model_name in (("stage2a", "gemini-3.5-flash"), ("stage2b", "gemini-4-helium")):
        anon_2 = payload_sanitizer_v3.issue_stage_anonymous_ids(work_keys)
        for wk in build_interleaved_order(work_keys, stage_name):
            pid, cond = wk.split("__")
            payload = payload_sanitizer_v3.build_stage2_payload(anon_2[wk], works_by_key[wk])
            prompt_text = tpl_2.replace(
                "{{STAGE2_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
            )
            rec = execute_slot(
                slot_id=f"{stage_name}::{wk}",
                stage=stage_name,
                model=model_name,
                payload=payload,
                prompt_text=prompt_text,
                context_meta={"work_key": wk, "prototype_id": pid, "condition_id": cond},
            )
            solver_logs[stage_name][wk] = rec["parsed"]

    # Stage 3B: 64 blind K classifications (32 x 2 solvers, gemini-4-helium)
    tpl_3b = (BASE_DIR / "prompts" / "v3" / "eval_stage3b_k_classification.md").read_text(
        encoding="utf-8"
    )
    s3b_keys = [f"{solver}::{wk}" for solver in ("stage2a", "stage2b") for wk in work_keys]
    anon_3b = payload_sanitizer_v3.issue_stage_anonymous_ids(s3b_keys)
    k_results: dict[str, dict[str, Any]] = {}
    for sk in build_interleaved_order(s3b_keys, "stage3b"):
        solver, wk = sk.split("::")
        pid, cond = wk.split("__")
        slog = solver_logs[solver][wk]
        is_valid, _, _ = payload_sanitizer_v3.validate_solver_log(slog)
        payload = payload_sanitizer_v3.build_stage3b_payload(
            anon_3b[sk], works_by_key[wk], atoms[pid], slog
        )
        prompt_text = tpl_3b.replace(
            "{{STAGE3B_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
        )
        rec = execute_slot(
            slot_id=f"stage3b::{sk}",
            stage="stage3b",
            model="gemini-4-helium",
            payload=payload,
            prompt_text=prompt_text,
            context_meta={"work_key": wk, "prototype_id": pid, "condition_id": cond},
        )
        k_results[sk] = k_classifier_v3.classify_stage3b_record(
            stage3b_raw=rec["parsed"],
            decisive_atom_ids=atoms[pid]["decisive_atom_ids"],
            solver_log_valid=is_valid,
            solvability_flag=slog.get("solvability_flag", "INVALID"),
            has_secondary_hypothesis=bool(slog.get("secondary_hypothesis", "").strip()),
        )

    # Stage 4A (32, U0) & Stage 4B (32, U2)
    tpl_4a = (BASE_DIR / "prompts" / "v3" / "eval_stage4a_u0_post_reveal.md").read_text(
        encoding="utf-8"
    )
    tpl_4b = (BASE_DIR / "prompts" / "v3" / "eval_stage4b_u2_warmth.md").read_text(
        encoding="utf-8"
    )
    anon_4a = payload_sanitizer_v3.issue_stage_anonymous_ids(work_keys)
    anon_4b = payload_sanitizer_v3.issue_stage_anonymous_ids(work_keys)
    u0_scores: dict[str, dict[str, Any]] = {}
    u2_scores: dict[str, dict[str, Any]] = {}
    for wk in build_interleaved_order(work_keys, "stage4a"):
        pid, cond = wk.split("__")
        payload = payload_sanitizer_v3.build_stage4a_payload(anon_4a[wk], works_by_key[wk])
        prompt_text = tpl_4a.replace(
            "{{STAGE4A_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
        )
        rec = execute_slot(
            slot_id=f"stage4a::{wk}",
            stage="stage4a",
            model="gemini-4-helium",
            payload=payload,
            prompt_text=prompt_text,
            context_meta={"work_key": wk, "prototype_id": pid, "condition_id": cond},
        )
        u0_scores[wk] = rec["parsed"]

    for wk in build_interleaved_order(work_keys, "stage4b"):
        pid, cond = wk.split("__")
        payload = payload_sanitizer_v3.build_stage4b_payload(anon_4b[wk], works_by_key[wk])
        prompt_text = tpl_4b.replace(
            "{{STAGE4B_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
        )
        rec = execute_slot(
            slot_id=f"stage4b::{wk}",
            stage="stage4b",
            model="gemini-4-helium",
            payload=payload,
            prompt_text=prompt_text,
            context_meta={"work_key": wk, "prototype_id": pid, "condition_id": cond},
        )
        u2_scores[wk] = rec["parsed"]

    # Deterministic prototype-level summary
    ik_cells: dict[str, dict[str, float]] = {}
    aha_cells: dict[str, dict[str, float]] = {}
    for pid in work_lock_summary["valid_prototypes"]:
        ik_cells[pid] = {}
        aha_cells[pid] = {}
        for cond in CONDITIONS:
            wk = f"{pid}__{cond}"
            k_a = k_results[f"stage2a::{wk}"]["K_primary"]
            k_b = k_results[f"stage2b::{wk}"]["K_primary"]
            ik_cells[pid][cond] = (
                (1.0 if k_a in ("K0", "K1") else 0.0) + (1.0 if k_b in ("K0", "K1") else 0.0)
            ) / 2.0
            aha_cells[pid][cond] = float(u0_scores[wk]["aha_satisfaction_1to5"])

    ik_deltas = stats_analyzer_v3.compute_prototype_deltas(ik_cells)
    aha_deltas = stats_analyzer_v3.compute_prototype_deltas(aha_cells)
    sf_i = stats_analyzer_v3.exact_sign_flip_test([v["Delta_I"] for v in ik_deltas.values()])
    sf_d = stats_analyzer_v3.exact_sign_flip_test([v["Delta_D"] for v in aha_deltas.values()])
    holm = stats_analyzer_v3.holm_bonferroni(
        {"primary_I_instant_kill": sf_i["p_value_two_sided"], "primary_D_aha": sf_d["p_value_two_sided"]}
    )

    return {
        "mode": mode,
        "api_calls_made_this_run": api_calls_made_this_run,
        "total_unique_slots_completed": len(completed),
        "duplicate_slot_calls": duplicate_attempts,
        "max_api_calls_cap": max_api_calls,
        "work_lock_decision": work_lock_summary["decision"],
        "n_valid_prototypes": work_lock_summary["n_valid"],
        "primary_I_sign_flip": sf_i,
        "primary_D_sign_flip": sf_d,
        "holm_primary": holm,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="JCREATIVE_02 Phase 2 V3 256-API runner")
    parser.add_argument("--mode", choices=["dry-run", "run", "analyze"], default="dry-run")
    parser.add_argument("--out-dir", type=str, default="", help="Output directory for logs")
    parser.add_argument("--resume", action="store_true", help="Resume from existing log")
    args = parser.parse_args()

    temp_ctx = None
    if args.out_dir:
        out_dir = pathlib.Path(args.out_dir)
    else:
        temp_ctx = tempfile.TemporaryDirectory(prefix="phase2_v3_dryrun_")
        out_dir = pathlib.Path(temp_ctx.name)

    try:
        summary = run_pipeline(mode=args.mode, out_dir=out_dir, resume=args.resume)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()


if __name__ == "__main__":
    sys.exit(main())
