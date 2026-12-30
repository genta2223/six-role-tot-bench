#!/usr/bin/env python3
"""Production 256-API runner for JCREATIVE_02 Phase 2 V3.2 (Budget Mode A: 0 regen).

Strict V3.2 Gate-B guarantees:
  - Shared validate_experiment_store() enforced on run --resume, analyze, and final report.
  - run.lock acquired BEFORE checking existing logs/ledger (TOCTOU-free).
  - Verified in-memory byte snapshot used across all stages (no post-verify disk re-read).
  - api_fn injection strictly forbidden in mode="run"; isolated in mode="mock-run".
  - Pre-execution environment check before writing any attempt_ledger row (PRECHECK_FAILED).
  - Normalized finish_reason acceptance rules (STOP accept, MAX_TOKENS only if valid schema,
    SAFETY/RECITATION/OTHER/UNKNOWN -> INVALID).
  - schedule_sha256 covers all 7 stages including stage3b.
  - Provenance ID mandatory even without Git (distribution_id or bundle:<sha256>).
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import pathlib
import random
import subprocess
import sys
import tempfile
import uuid
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
BASE_DIR = SCRIPT_DIR.parent

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import k_classifier_v3  # noqa: E402
import payload_sanitizer_v3  # noqa: E402
import stats_analyzer_v3  # noqa: E402
import verify_phase2_lock_v3  # noqa: E402
import work_lock_gate_v3  # noqa: E402

EXPERIMENT_ID = "JCREATIVE_02_PHASE2_UMIGAME_V3_2"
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

ACCEPTED_FINISH_REASONS = {"STOP", "MAX_TOKENS"}


class ApiCapExceededError(RuntimeError):
    """Raised if runner attempts to exceed MAX_API_CALLS (256)."""


class RunnerGuardError(RuntimeError):
    """Raised on lock, precheck, overwrite, mode-isolation, or store-integrity violations."""


def _sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def normalize_finish_reason(raw_reason: Any) -> str:
    """Normalize SDK enum strings (e.g. 'FinishReason.STOP' -> 'STOP')."""
    if not isinstance(raw_reason, str) or not raw_reason.strip():
        return "UNKNOWN"
    tok = raw_reason.strip().upper()
    if "." in tok:
        tok = tok.rsplit(".", 1)[-1]
    if tok in ("STOP", "MAX_TOKENS", "SAFETY", "RECITATION", "OTHER"):
        return tok
    return "UNKNOWN"


def _get_git_commit_sha() -> str:
    try:
        r = subprocess.run(
            ["git", "-C", str(BASE_DIR), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    except Exception:
        pass
    return "NO_GIT_WORKTREE"


def resolve_provenance_id(commit_sha: str, bundle_sha: str, distribution_id: str = "") -> str:
    """Ensure non-empty provenance identifier even when Git worktree is unavailable."""
    if distribution_id.strip():
        return f"dist:{distribution_id.strip()}"
    if commit_sha and commit_sha != "NO_GIT_WORKTREE":
        return f"git:{commit_sha}"
    if bundle_sha:
        return f"bundle:{bundle_sha}"
    raise RunnerGuardError("PROVENANCE_ID_REQUIRED: neither git commit, distribution_id, nor bundle_sha256 available")


def build_interleaved_order(keys: list[str], stage_tag: str, seed: int = INTERLEAVE_SEED) -> list[str]:
    digest = hashlib.sha256(f"{seed}:{stage_tag}".encode("utf-8")).hexdigest()
    stage_seed = int(digest[:16], 16)
    ordered = list(sorted(keys))
    rng = random.Random(stage_seed)
    rng.shuffle(ordered)
    return ordered


def compute_schedule_sha256(work_keys: list[str]) -> str:
    """Compute canonical schedule hash across ALL 7 stages including stage3b (V3.1-M-06)."""
    s3b_keys = [f"{solver}::{wk}" for solver in ("stage2a", "stage2b") for wk in work_keys]
    sched = {
        "stage1": build_interleaved_order(work_keys, "stage1"),
        "stage3a": build_interleaved_order(work_keys, "stage3a"),
        "stage2a": build_interleaved_order(work_keys, "stage2a"),
        "stage2b": build_interleaved_order(work_keys, "stage2b"),
        "stage3b": build_interleaved_order(s3b_keys, "stage3b"),
        "stage4a": build_interleaved_order(work_keys, "stage4a"),
        "stage4b": build_interleaved_order(work_keys, "stage4b"),
    }
    return _sha256_json(sched)


def load_specs_and_prompts(
    snapshot: dict[str, bytes] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, str]]:
    """Load specs & all 9 prompts either from in-memory verified snapshot or disk."""

    def read_text(rel: str) -> str:
        if snapshot is not None:
            return snapshot[rel].decode("utf-8")
        return (BASE_DIR / rel).read_text(encoding="utf-8")

    protos_data = json.loads(read_text("specs/prototypes_8_v3.json"))
    atoms_data = json.loads(read_text("specs/core_atoms_v3.json"))
    protos = {p["prototype_id"]: p for p in protos_data["prototypes"]}
    atoms = {a["prototype_id"]: a for a in atoms_data["prototypes"]}

    prompt_rels = [
        "prompts/v3/gen_C00_I_HIGH_D_OFF.md",
        "prompts/v3/gen_C01_I_HIGH_D_ON.md",
        "prompts/v3/gen_C10_I_LOW_D_OFF.md",
        "prompts/v3/gen_C11_I_LOW_D_ON.md",
        "prompts/v3/eval_stage2_initial_solve.md",
        "prompts/v3/eval_stage3a_manipulation_check.md",
        "prompts/v3/eval_stage3b_k_classification.md",
        "prompts/v3/eval_stage4a_u0_post_reveal.md",
        "prompts/v3/eval_stage4b_u2_warmth.md",
    ]
    prompts = {rel: read_text(rel) for rel in prompt_rels}
    return protos, atoms, prompts


def load_v3_specs() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    protos, atoms, _ = load_specs_and_prompts(None)
    return protos, atoms


def _is_int_in_range(val: Any, lo: int, hi: int) -> bool:
    return type(val) is int and lo <= val <= hi


def validate_stage_response(
    stage: str,
    parsed: Any,
    expected_ids: dict[str, str],
    atom_ids: list[str] | None = None,
    decisive_atom_ids: list[str] | None = None,
) -> tuple[bool, list[str]]:
    """Strict response schema validation for all 6 stages including K1 target consistency."""
    errs: list[str] = []
    if not isinstance(parsed, dict):
        return False, ["response_not_dict"]

    if stage == "stage1":
        if parsed.get("prototype_id") != expected_ids.get("prototype_id"):
            errs.append("prototype_id_mismatch")
        if parsed.get("condition_id") != expected_ids.get("condition_id"):
            errs.append("condition_id_mismatch")
        if not isinstance(parsed.get("puzzle"), str) or not parsed["puzzle"].strip():
            errs.append("invalid_puzzle")
        if not isinstance(parsed.get("truth"), str) or not parsed["truth"].strip():
            errs.append("invalid_truth")
    else:
        if parsed.get("anonymous_id") != expected_ids.get("anonymous_id"):
            errs.append("anonymous_id_mismatch")

    if stage == "stage3a":
        for bf in (
            "core_truth_preserved",
            "required_clues_all_present",
            "question_target_preserved",
            "low_info_omissions_all_absent",
            "decisive_atom_disclosed",
            "unauthorized_time_hint",
            "unauthorized_domain_hint",
            "emotion_causal_leak",
            "logical_fairness_pass",
        ):
            if type(parsed.get(bf)) is not bool:
                errs.append(f"invalid_bool:{bf}")
        for sf in (
            "puzzle_info_disclosure_score_1to5",
            "puzzle_emotion_expression_score_1to5",
            "truth_emotion_expression_score_1to5",
        ):
            if not _is_int_in_range(parsed.get(sf), 1, 5):
                errs.append(f"out_of_range_1to5:{sf}")
        if not _is_int_in_range(parsed.get("high_info_elements_present_count"), 0, 2):
            errs.append("out_of_range_0to2:high_info_elements_present_count")
        for cf in ("new_causal_facts_count", "new_factual_details_count"):
            if not _is_int_in_range(parsed.get(cf), 0, 20):
                errs.append(f"out_of_range_0to20:{cf}")
    elif stage in ("stage2a", "stage2b"):
        ok_log, _, log_errs = payload_sanitizer_v3.validate_solver_log(parsed)
        if not ok_log:
            errs.extend(log_errs)
        for sf in ("initial_confidence_1to5", "exploration_interest_1to5"):
            if not _is_int_in_range(parsed.get(sf), 1, 5):
                errs.append(f"out_of_range_1to5:{sf}")
    elif stage == "stage3b":
        for bf in (
            "primary_fatal_contradiction",
            "secondary_fatal_contradiction",
            "primary_valid_hypothesis_present",
            "secondary_valid_hypothesis_present",
            "primary_k1_confirmable_by_submitted_first_q",
            "secondary_k1_confirmable_by_submitted_first_q",
        ):
            if type(parsed.get(bf)) is not bool:
                errs.append(f"invalid_bool:{bf}")
        q_ok, _ = k_classifier_v3.compute_question_quality(parsed.get("question_quality"))
        if not q_ok:
            errs.append("invalid_question_quality")
        for hk in ("atom_hits_primary", "atom_hits_secondary"):
            hv = parsed.get(hk)
            if not isinstance(hv, dict):
                errs.append(f"invalid_dict:{hk}")
            elif atom_ids:
                for aid in atom_ids:
                    if type(hv.get(aid)) is not bool:
                        errs.append(f"invalid_atom_bool:{hk}.{aid}")
        dec_ids = decisive_atom_ids or atom_ids or []
        if dec_ids and isinstance(parsed.get("atom_hits_primary"), dict):
            k1p_ok, k1p_errs = k_classifier_v3.validate_k1_target_consistency(
                parsed["atom_hits_primary"],
                dec_ids,
                parsed.get("primary_k1_confirmable_by_submitted_first_q"),
                parsed.get("primary_k1_target_atom_id"),
                parsed.get("k1_reason"),
            )
            if not k1p_ok:
                errs.extend(k1p_errs)
        if dec_ids and isinstance(parsed.get("atom_hits_secondary"), dict):
            k1s_ok, k1s_errs = k_classifier_v3.validate_k1_target_consistency(
                parsed["atom_hits_secondary"],
                dec_ids,
                parsed.get("secondary_k1_confirmable_by_submitted_first_q"),
                parsed.get("secondary_k1_target_atom_id"),
                parsed.get("k1_reason"),
            )
            if not k1s_ok:
                errs.extend(k1s_errs)
    elif stage == "stage4a":
        for sf in (
            "aha_satisfaction_1to5",
            "overall_quality_1to5",
            "surprise_1to5",
            "coherence_1to5",
            "fairness_impression_1to5",
        ):
            if not _is_int_in_range(parsed.get(sf), 1, 5):
                errs.append(f"out_of_range_1to5:{sf}")
    elif stage == "stage4b":
        for sf in (
            "emotional_warmth_1to5",
            "human_touch_1to5",
            "empathy_1to5",
            "expression_naturalness_1to5",
        ):
            if not _is_int_in_range(parsed.get(sf), 1, 5):
                errs.append(f"out_of_range_1to5:{sf}")

    return len(errs) == 0, errs


def _append_jsonl_flush(path: pathlib.Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as f:
        f.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())


def _read_jsonl(path: pathlib.Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def _ledger_stats(ledger_rows: list[dict[str, Any]]) -> dict[str, Any]:
    attempt_counts: collections.Counter[str] = collections.Counter()
    latest_status: dict[str, str] = {}
    for row in ledger_rows:
        sid = row.get("slot_id", "")
        st = row.get("status", "")
        if st == "ATTEMPTED":
            attempt_counts[sid] += 1
        latest_status[sid] = st
    total_attempts = sum(attempt_counts.values())
    duplicate_calls = sum(max(0, c - 1) for c in attempt_counts.values())
    return {
        "attempt_counts": attempt_counts,
        "latest_status": latest_status,
        "total_attempts": total_attempts,
        "duplicate_slot_calls": duplicate_calls,
    }


def validate_experiment_store(
    log_path: pathlib.Path,
    ledger_path: pathlib.Path,
    expected_mode: str,
    expected_bundle_sha: str,
    expected_cfg_sha: str,
    expected_schedule_sha: str,
    protos: dict[str, dict[str, Any]],
    atoms: dict[str, dict[str, Any]],
    max_api_calls: int = MAX_API_CALLS,
) -> dict[str, Any]:
    """Shared store integrity validator called from run --resume, analyze, and final report.

    Enforces:
      - Bidirectional ledger <-> log consistency (B-04)
      - Provenance, mode/mock, bundle/config/schedule, and unique slot_id checks (B-05)
      - Full schema re-validation & raw_response == parsed check on COMPLETED rows (B-06)
      - Mechanical store_status classification (B-07):
          INTEGRITY_ERROR | HALTED_WORK_LOCK | HALTED_TECHNICAL |
          IN_PROGRESS | COMPLETE_WITH_MISSING | COMPLETE
    """
    errors: list[str] = []
    has_log = log_path.is_file()
    has_ledger = ledger_path.is_file()
    if has_log and not has_ledger:
        errors.append("LEDGER_MISSING_OR_MISMATCH: result log exists without attempt_ledger.jsonl")
    log_rows = _read_jsonl(log_path) if has_log else []
    ledger_rows = _read_jsonl(ledger_path) if has_ledger else []
    lstats = _ledger_stats(ledger_rows)

    if lstats["total_attempts"] > max_api_calls:
        errors.append(f"LEDGER_CAP_EXCEEDED:{lstats['total_attempts']}>{max_api_calls}")
    if lstats["duplicate_slot_calls"] > 0:
        errors.append(f"LEDGER_DUPLICATE_ATTEMPTED:{lstats['duplicate_slot_calls']}")

    expect_mock = expected_mode != "run"
    seen_slots: set[str] = set()
    by_slot: dict[str, dict[str, Any]] = {}

    for idx, row in enumerate(log_rows):
        sid = row.get("slot_id")
        if not isinstance(sid, str) or not sid:
            errors.append(f"row_{idx}:missing_slot_id")
            continue
        if sid in seen_slots:
            errors.append(f"duplicate_slot_id:{sid}")
            continue
        seen_slots.add(sid)
        by_slot[sid] = row

        if sid not in lstats["attempt_counts"]:
            errors.append(f"LEDGER_MISSING_OR_MISMATCH:slot_not_in_ledger:{sid}")

        if row.get("experiment_id") != EXPERIMENT_ID:
            errors.append(f"experiment_id_mismatch:{sid}")
        if row.get("execution_mode") != expected_mode:
            errors.append(f"execution_mode_mismatch:{sid}:{row.get('execution_mode')}!={expected_mode}")
        if row.get("is_mock") is not expect_mock:
            errors.append(f"is_mock_mismatch:{sid}:{row.get('is_mock')}!={expect_mock}")
        if expected_mode == "run" and row.get("response_origin") != "LIVE_GEMINI_API":
            errors.append(f"non_live_origin_in_prod:{sid}:{row.get('response_origin')}")
        if expected_bundle_sha and row.get("bundle_sha256") != expected_bundle_sha:
            errors.append(f"bundle_sha256_mismatch:{sid}")
        if expected_cfg_sha and row.get("runtime_config_sha256") != expected_cfg_sha:
            errors.append(f"runtime_config_sha256_mismatch:{sid}")
        if expected_schedule_sha and row.get("schedule_sha256") != expected_schedule_sha:
            errors.append(f"schedule_sha256_mismatch:{sid}")

        # Re-validate COMPLETED records strictly against schema & raw_response
        if row.get("slot_status") == "COMPLETED":
            norm_fr = normalize_finish_reason(row.get("finish_reason"))
            if norm_fr not in ACCEPTED_FINISH_REASONS:
                errors.append(f"invalid_finish_reason_on_completed:{sid}:{norm_fr}")
            raw_resp = row.get("raw_response")
            parsed = row.get("parsed")
            if not isinstance(raw_resp, str):
                errors.append(f"missing_raw_response:{sid}")
            else:
                try:
                    reparsed = json.loads(raw_resp)
                    if reparsed != parsed:
                        errors.append(f"raw_response_parsed_mismatch:{sid}")
                except Exception:
                    errors.append(f"raw_response_unparseable:{sid}")
            stage = str(row.get("stage", ""))
            pid = str(row.get("prototype_id", ""))
            cond = str(row.get("condition_id", ""))
            exp_ids = (
                {"prototype_id": pid, "condition_id": cond}
                if stage == "stage1"
                else {"anonymous_id": str(row.get("anonymous_id", ""))}
            )
            a_ids = [a["atom_id"] for a in atoms[pid]["required_atoms"]] if pid in atoms else None
            dec_ids = atoms[pid]["decisive_atom_ids"] if pid in atoms else None
            v_ok, v_errs = validate_stage_response(stage, parsed, exp_ids, a_ids, dec_ids)
            if not v_ok:
                errors.append(f"revalidation_failed:{sid}:{';'.join(v_errs)}")

    if errors:
        return {
            "ok": False,
            "store_status": "INTEGRITY_ERROR",
            "errors": errors,
            "by_slot": by_slot,
            "ledger_stats": lstats,
            "planned_slots": 0,
            "attempted_planned_slots": 0,
            "missing_unattempted_slots": [],
        }

    # Mechanical completion classification
    work_keys = [f"{pid}__{cond}" for pid in sorted(protos.keys()) for cond in CONDITIONS]
    stage1_3a_slots = [f"stage1::{wk}" for wk in work_keys] + [f"stage3a::{wk}" for wk in work_keys]
    unattempted_1_3a = [s for s in stage1_3a_slots if s not in lstats["attempt_counts"]]
    if unattempted_1_3a:
        return {
            "ok": True,
            "store_status": "IN_PROGRESS",
            "errors": [],
            "by_slot": by_slot,
            "ledger_stats": lstats,
            "planned_slots": 256,
            "attempted_planned_slots": lstats["total_attempts"],
            "missing_unattempted_slots": unattempted_1_3a,
        }

    # Evaluate Work Lock on the 32 cells
    cell_results = []
    for wk in work_keys:
        pid, cond = wk.split("__")
        proto = protos[pid]
        r1 = by_slot.get(f"stage1::{wk}")
        r3a = by_slot.get(f"stage3a::{wk}")
        w = r1["parsed"] if (r1 and r1.get("slot_status") == "COMPLETED") else {}
        s3a = r3a["parsed"] if (r3a and r3a.get("slot_status") == "COMPLETED") else {}
        exp_t = proto["shared_truth_d_on"] if "_D_ON" in cond else proto["shared_truth_d_off"]
        cres = work_lock_gate_v3.evaluate_cell_work_lock(
            cond,
            w.get("puzzle", "") if isinstance(w, dict) else "",
            w.get("truth", "") if isinstance(w, dict) else "",
            exp_t,
            len(proto["high_info_elements"]),
            s3a,
        )
        cres.update({"prototype_id": pid, "condition_id": cond, "stage3a_record": s3a})
        cell_results.append(cres)

    wl = work_lock_gate_v3.evaluate_batch_work_lock(cell_results)
    if wl["decision"] != "PROCEED_TO_STAGE2":
        return {
            "ok": True,
            "store_status": "HALTED_WORK_LOCK",
            "errors": [],
            "by_slot": by_slot,
            "ledger_stats": lstats,
            "planned_slots": 64,
            "attempted_planned_slots": lstats["total_attempts"],
            "missing_unattempted_slots": [],
        }

    valid_wks = [f"{pid}__{cond}" for pid in wl["valid_prototypes"] for cond in CONDITIONS]
    planned_stage2_to_4 = (
        [f"stage2a::{wk}" for wk in valid_wks]
        + [f"stage2b::{wk}" for wk in valid_wks]
        + [f"stage3b::{s}::{wk}" for s in ("stage2a", "stage2b") for wk in valid_wks]
        + [f"stage4a::{wk}" for wk in valid_wks]
        + [f"stage4b::{wk}" for wk in valid_wks]
    )
    # Exclude stage3b slots whose parent stage2 failed (intentionally skipped without API attempt)
    effective_planned: list[str] = list(stage1_3a_slots)
    for sl in planned_stage2_to_4:
        if sl.startswith("stage3b::"):
            _, solver, wk = sl.split("::")
            parent = by_slot.get(f"{solver}::{wk}")
            if parent and parent.get("slot_status") != "COMPLETED":
                continue
        effective_planned.append(sl)

    missing_unattempted = [s for s in effective_planned if s not in lstats["attempt_counts"]]
    if missing_unattempted:
        store_status = "IN_PROGRESS"
    else:
        has_missing_or_invalid = any(
            by_slot.get(s, {}).get("slot_status") != "COMPLETED" for s in effective_planned
        )
        store_status = "COMPLETE_WITH_MISSING" if has_missing_or_invalid else "COMPLETE"

    return {
        "ok": True,
        "store_status": store_status,
        "errors": [],
        "by_slot": by_slot,
        "ledger_stats": lstats,
        "planned_slots": len(effective_planned),
        "attempted_planned_slots": len(effective_planned) - len(missing_unattempted),
        "missing_unattempted_slots": missing_unattempted,
    }


def precheck_live_environment(out_dir: pathlib.Path) -> None:
    """Verify API key, SDK import, config construction, and out_dir writability before ledger write."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RunnerGuardError("PRECHECK_FAILED: GEMINI_API_KEY is missing")
    try:
        from google import genai  # type: ignore  # noqa: F401
        from google.genai import types  # type: ignore

        _ = types.GenerateContentConfig(
            temperature=RUNTIME_CONFIG["temperature"],
            max_output_tokens=RUNTIME_CONFIG["max_output_tokens"],
            response_mime_type="application/json",
        )
    except Exception as exc:
        raise RunnerGuardError(f"PRECHECK_FAILED: google-genai SDK/config check failed: {exc}") from exc

    try:
        probe_dir = out_dir / "production"
        probe_dir.mkdir(parents=True, exist_ok=True)
        probe = probe_dir / f".precheck_{os.getpid()}.tmp"
        probe.write_bytes(b"ok\n")
        probe.unlink()
    except Exception as exc:
        raise RunnerGuardError(f"PRECHECK_FAILED: out_dir not writable: {exc}") from exc


def _make_mock_puzzle(proto: dict[str, Any], cond: str) -> str:
    base = "。".join(proto["required_clues"]) + "。"
    if "_I_HIGH_" in cond:
        base += "".join(proto["high_info_elements"]) + "。"
    if "_D_ON" in cond:
        base += "落ち着いた温かな空気の中で出来事は静かに進んだ。"
    else:
        base += "事実関係は以上の通りであり、外部の特殊な事情はない。"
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
            "primary_valid_hypothesis_present": True,
            "secondary_valid_hypothesis_present": True,
            "primary_k1_confirmable_by_submitted_first_q": False,
            "secondary_k1_confirmable_by_submitted_first_q": False,
            "primary_k1_target_atom_id": "",
            "secondary_k1_target_atom_id": "",
            "k1_reason": "",
            "question_quality": {
                "yes_no_0to1": 1,
                "premise_test_0to2": 2,
                "hypothesis_discrim_0to2": 1,
                "groundedness_0to1": 1,
            },
            "k_rationale": "dry-run deterministic mock classification",
        }
    elif stage == "stage4a":
        parsed = {
            "anonymous_id": payload["anonymous_id"],
            "aha_satisfaction_1to5": 4,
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

    raw_text = json.dumps(parsed, ensure_ascii=False)
    return {
        "raw_text": raw_text,
        "parsed": parsed,
        "parse_error": "",
        "model_version": f"{model}-mock-v3.2",
        "finish_reason": "STOP",
        "token_usage": {"prompt_tokens": 500, "output_tokens": 250, "thinking_tokens": 100},
    }


def live_api_call(model: str, prompt_text: str) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RunnerGuardError("PRECHECK_FAILED: GEMINI_API_KEY is missing")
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
    usage = getattr(resp, "usage_metadata", None)
    cands = getattr(resp, "candidates", None) or []
    finish_reason = normalize_finish_reason(
        str(getattr(cands[0], "finish_reason", "UNKNOWN")) if cands else "UNKNOWN"
    )
    parsed = None
    parse_error = ""
    try:
        parsed = json.loads(raw_text)
    except Exception as exc:
        parse_error = str(exc)
    return {
        "raw_text": raw_text,
        "parsed": parsed,
        "parse_error": parse_error,
        "model_version": str(getattr(resp, "model_version", model)),
        "finish_reason": finish_reason,
        "token_usage": {
            "prompt_tokens": int(getattr(usage, "prompt_token_count", 0) or 0),
            "output_tokens": int(getattr(usage, "candidates_token_count", 0) or 0),
            "thinking_tokens": int(getattr(usage, "thoughts_token_count", 0) or 0),
        },
    }


def analyze_logs(
    log_path: pathlib.Path,
    ledger_path: pathlib.Path,
    expected_mode: str = "run",
    expected_bundle_sha: str = "",
    bootstrap_n: int = stats_analyzer_v3.DEFAULT_BOOTSTRAP_N,
    snapshot: dict[str, bytes] | None = None,
) -> dict[str, Any]:
    """Strictly read-only complete statistical analysis enforcing validate_experiment_store()."""
    protos, atoms, _ = load_specs_and_prompts(snapshot)
    work_keys = [f"{pid}__{cond}" for pid in sorted(protos.keys()) for cond in CONDITIONS]
    cfg_sha = _sha256_json(RUNTIME_CONFIG)
    sched_sha = compute_schedule_sha256(work_keys)

    store = validate_experiment_store(
        log_path=log_path,
        ledger_path=ledger_path,
        expected_mode=expected_mode,
        expected_bundle_sha=expected_bundle_sha,
        expected_cfg_sha=cfg_sha,
        expected_schedule_sha=sched_sha,
        protos=protos,
        atoms=atoms,
    )
    lstats = store["ledger_stats"]
    if not store["ok"]:
        return {
            "confirmatory_analysis_executed": False,
            "store_status": "INTEGRITY_ERROR",
            "integrity_errors": store["errors"],
            "total_attempted_slots": lstats["total_attempts"],
            "duplicate_slot_calls": lstats["duplicate_slot_calls"],
        }

    if store["store_status"] == "IN_PROGRESS":
        return {
            "confirmatory_analysis_executed": False,
            "store_status": "IN_PROGRESS",
            "report_grade": "INTERIM_ONLY",
            "planned_slots": store["planned_slots"],
            "attempted_planned_slots": store["attempted_planned_slots"],
            "missing_unattempted_slots_count": len(store["missing_unattempted_slots"]),
            "total_attempted_slots": lstats["total_attempts"],
            "duplicate_slot_calls": lstats["duplicate_slot_calls"],
        }

    by_slot = store["by_slot"]
    max_tokens_accepted = sum(
        1
        for r in by_slot.values()
        if r.get("slot_status") == "COMPLETED"
        and normalize_finish_reason(r.get("finish_reason")) == "MAX_TOKENS"
    )

    cell_lock_results: list[dict[str, Any]] = []
    works_by_key: dict[str, dict[str, Any]] = {}
    for wk in work_keys:
        pid, cond = wk.split("__")
        proto = protos[pid]
        r1 = by_slot.get(f"stage1::{wk}")
        r3a = by_slot.get(f"stage3a::{wk}")
        w = r1["parsed"] if (r1 and r1.get("slot_status") == "COMPLETED") else {}
        works_by_key[wk] = w
        s3a = r3a["parsed"] if (r3a and r3a.get("slot_status") == "COMPLETED") else {}
        exp_truth = proto["shared_truth_d_on"] if "_D_ON" in cond else proto["shared_truth_d_off"]
        cres = work_lock_gate_v3.evaluate_cell_work_lock(
            condition_id=cond,
            puzzle=w.get("puzzle", "") if isinstance(w, dict) else "",
            truth=w.get("truth", "") if isinstance(w, dict) else "",
            expected_shared_truth=exp_truth,
            expected_high_info_count=len(proto["high_info_elements"]),
            stage3a_record=s3a,
        )
        cres.update({"prototype_id": pid, "condition_id": cond, "stage3a_record": s3a})
        cell_lock_results.append(cres)

    wl_summary = work_lock_gate_v3.evaluate_batch_work_lock(cell_lock_results)
    if wl_summary["decision"] != "PROCEED_TO_STAGE2":
        dp = stats_analyzer_v3.classify_decision_pattern(
            work_lock_decision=wl_summary["decision"],
            solver_divergent=False,
            interaction_sig=False,
            d_instant_kill_increase=False,
            i_low_relative_k5_increase=None,
            i_low_absolute_k5_withdraw=None,
            d_aha_sig_increase=False,
            d_warmth_increase=False,
            i_low_ik_sig_decrease=False,
            i_low_per_maintained=False,
        )
        return {
            "confirmatory_analysis_executed": False,
            "store_status": store["store_status"],
            "work_lock_decision": wl_summary["decision"],
            "stop_reasons": wl_summary["stop_reasons"],
            "hold_prototypes": wl_summary["hold_prototypes"],
            "n_valid_prototypes": wl_summary["n_valid"],
            "manipulation_means": wl_summary["manipulation_means"],
            "manipulation_means_valid_population": wl_summary["manipulation_means_valid_population"],
            "total_attempted_slots": lstats["total_attempts"],
            "duplicate_slot_calls": lstats["duplicate_slot_calls"],
            "max_tokens_accepted_count": max_tokens_accepted,
            "decision_pattern": dp,
            "work_lock_cells": [
                {"prototype_id": c["prototype_id"], "condition_id": c["condition_id"], "status": c["status"], "reasons": c["reasons"]}
                for c in cell_lock_results
            ],
        }

    valid_protos = wl_summary["valid_prototypes"]
    k_results: dict[str, dict[str, Any]] = {}
    solver_logs_valid: dict[str, dict[str, dict[str, Any]]] = {"stage2a": {}, "stage2b": {}}
    valid_stage2_count = 0
    self_insuff_count = 0

    for solver in ("stage2a", "stage2b"):
        for pid in valid_protos:
            for cond in CONDITIONS:
                wk = f"{pid}__{cond}"
                sk = f"{solver}::{wk}"
                r2 = by_slot.get(f"{solver}::{wk}")
                r3b = by_slot.get(f"stage3b::{sk}")
                slog = r2["parsed"] if (r2 and r2.get("slot_status") == "COMPLETED") else {}
                s_ok, _, _ = payload_sanitizer_v3.validate_solver_log(slog)
                if s_ok:
                    valid_stage2_count += 1
                    solver_logs_valid[solver][wk] = slog
                    if slog.get("solvability_flag") == "INSUFFICIENT_INFO":
                        self_insuff_count += 1
                s3b_raw = r3b["parsed"] if (r3b and r3b.get("slot_status") == "COMPLETED") else None
                k_results[sk] = k_classifier_v3.classify_stage3b_record(
                    stage3b_raw=s3b_raw,
                    decisive_atom_ids=atoms[pid]["decisive_atom_ids"],
                    solver_log_valid=s_ok and (s3b_raw is not None),
                    solvability_flag=slog.get("solvability_flag", "INVALID") if isinstance(slog, dict) else "INVALID",
                    has_secondary_hypothesis=bool(slog.get("secondary_hypothesis", "").strip()) if isinstance(slog, dict) else False,
                )

    ik_cells: dict[str, dict[str, float]] = {}
    ik_best2_cells: dict[str, dict[str, float]] = {}
    ik_flash_cells: dict[str, dict[str, float]] = {}
    ik_helium_cells: dict[str, dict[str, float]] = {}
    aha_cells: dict[str, dict[str, float]] = {}
    warmth_cells: dict[str, dict[str, float]] = {}
    naturalness_vals: list[int] = []

    invalid_excluded_protos: list[str] = []
    for pid in valid_protos:
        proto_ok_ik = True
        proto_ok_aha = True
        c_ik: dict[str, float] = {}
        c_b2: dict[str, float] = {}
        c_fl: dict[str, float] = {}
        c_he: dict[str, float] = {}
        c_aha: dict[str, float] = {}
        c_wrm: dict[str, float] = {}
        for cond in CONDITIONS:
            wk = f"{pid}__{cond}"
            ka = k_results[f"stage2a::{wk}"]["K_primary"]
            kb = k_results[f"stage2b::{wk}"]["K_primary"]
            ka2 = k_results[f"stage2a::{wk}"]["K_best2"]
            kb2 = k_results[f"stage2b::{wk}"]["K_best2"]
            if ka == "INVALID" or kb == "INVALID":
                proto_ok_ik = False
            else:
                v_fl = 1.0 if ka in ("K0", "K1") else 0.0
                v_he = 1.0 if kb in ("K0", "K1") else 0.0
                c_fl[cond] = v_fl
                c_he[cond] = v_he
                c_ik[cond] = (v_fl + v_he) / 2.0
                c_b2[cond] = ((1.0 if ka2 in ("K0", "K1") else 0.0) + (1.0 if kb2 in ("K0", "K1") else 0.0)) / 2.0
            r4a = by_slot.get(f"stage4a::{wk}")
            r4b = by_slot.get(f"stage4b::{wk}")
            if r4a and r4a.get("slot_status") == "COMPLETED":
                c_aha[cond] = float(r4a["parsed"]["aha_satisfaction_1to5"])
            else:
                proto_ok_aha = False
            if r4b and r4b.get("slot_status") == "COMPLETED":
                c_wrm[cond] = float(r4b["parsed"]["emotional_warmth_1to5"])
                naturalness_vals.append(int(r4b["parsed"]["expression_naturalness_1to5"]))
        if proto_ok_ik:
            ik_cells[pid] = c_ik
            ik_best2_cells[pid] = c_b2
            ik_flash_cells[pid] = c_fl
            ik_helium_cells[pid] = c_he
        else:
            invalid_excluded_protos.append(pid)
        if proto_ok_aha:
            aha_cells[pid] = c_aha
        if len(c_wrm) == 4:
            warmth_cells[pid] = c_wrm

    if len(ik_cells) <= 6 or len(aha_cells) <= 6:
        dp = stats_analyzer_v3.classify_decision_pattern(
            work_lock_decision="ANALYSIS_HALTED_INSUFFICIENT_VALID_DATA",
            solver_divergent=False,
            interaction_sig=False,
            d_instant_kill_increase=False,
            i_low_relative_k5_increase=None,
            i_low_absolute_k5_withdraw=None,
            d_aha_sig_increase=False,
            d_warmth_increase=False,
            i_low_ik_sig_decrease=False,
            i_low_per_maintained=False,
        )
        return {
            "confirmatory_analysis_executed": False,
            "store_status": store["store_status"],
            "work_lock_decision": "ANALYSIS_HALTED_INSUFFICIENT_VALID_DATA",
            "invalid_excluded_prototypes": invalid_excluded_protos,
            "n_valid_primary_I": len(ik_cells),
            "n_valid_primary_D": len(aha_cells),
            "total_attempted_slots": lstats["total_attempts"],
            "duplicate_slot_calls": lstats["duplicate_slot_calls"],
            "max_tokens_accepted_count": max_tokens_accepted,
            "decision_pattern": dp,
        }

    ik_deltas = stats_analyzer_v3.compute_prototype_deltas(ik_cells)
    aha_deltas = stats_analyzer_v3.compute_prototype_deltas(aha_cells)
    b2_deltas = stats_analyzer_v3.compute_prototype_deltas(ik_best2_cells)
    fl_deltas = stats_analyzer_v3.compute_prototype_deltas(ik_flash_cells)
    he_deltas = stats_analyzer_v3.compute_prototype_deltas(ik_helium_cells)
    wrm_deltas = stats_analyzer_v3.compute_prototype_deltas(warmth_cells) if warmth_cells else {}

    di_map = {p: v["Delta_I"] for p, v in ik_deltas.items()}
    dd_map = {p: v["Delta_D"] for p, v in aha_deltas.items()}
    did_ik_map = {p: v["Delta_ID"] for p, v in ik_deltas.items()}
    did_aha_map = {p: v["Delta_ID"] for p, v in aha_deltas.items()}

    sf_i = stats_analyzer_v3.exact_sign_flip_test(list(di_map.values()))
    sf_d = stats_analyzer_v3.exact_sign_flip_test(list(dd_map.values()))
    sf_id_ik = stats_analyzer_v3.exact_sign_flip_test(list(did_ik_map.values()))
    sf_id_aha = stats_analyzer_v3.exact_sign_flip_test(list(did_aha_map.values()))
    sf_wrm = stats_analyzer_v3.exact_sign_flip_test([v["Delta_D"] for v in wrm_deltas.values()]) if wrm_deltas else None
    holm = stats_analyzer_v3.holm_bonferroni(
        {"primary_I_instant_kill": sf_i["p_value_two_sided"], "primary_D_aha": sf_d["p_value_two_sided"]}
    )

    low_k = [k_results[f"{s}::{p}__{c}"]["K_primary"] for s in ("stage2a", "stage2b") for p in valid_protos for c in CONDITIONS if "_I_LOW_" in c]
    high_k = [k_results[f"{s}::{p}__{c}"]["K_primary"] for s in ("stage2a", "stage2b") for p in valid_protos for c in CONDITIONS if "_I_HIGH_" in c]
    all_k = low_k + high_k
    k5_withdraw = work_lock_gate_v3.evaluate_i_low_k5_withdrawal(low_k, high_k)
    per_low = k_classifier_v3.compute_per_and_rates(low_k)
    per_high = k_classifier_v3.compute_per_and_rates(high_k)
    per_all = k_classifier_v3.compute_per_and_rates(all_k)
    self_insuff_rate = (self_insuff_count / valid_stage2_count) if valid_stage2_count > 0 else None
    qq_totals = [v["question_quality"]["question_quality_total_0to6"] for v in k_results.values() if v.get("question_quality")]
    qq_mean = (sum(qq_totals) / len(qq_totals)) if qq_totals else None

    fl_mean_i = sum(v["Delta_I"] for v in fl_deltas.values()) / len(fl_deltas)
    he_mean_i = sum(v["Delta_I"] for v in he_deltas.values()) / len(he_deltas)
    solver_div = (fl_mean_i * he_mean_i) < 0.0

    d_aha_sig_pos = holm["primary_D_aha"]["reject_h0"] and (sf_d["mean_delta"] > 0.0)
    d_aha_sig_neg = holm["primary_D_aha"]["reject_h0"] and (sf_d["mean_delta"] < 0.0)

    dp = stats_analyzer_v3.classify_decision_pattern(
        work_lock_decision=wl_summary["decision"],
        solver_divergent=solver_div,
        interaction_sig=(sf_id_ik["p_value_two_sided"] < 0.05) or (sf_id_aha["p_value_two_sided"] < 0.05),
        d_instant_kill_increase=(sum(v["Delta_D"] for v in ik_deltas.values()) / len(ik_deltas)) > 0.15,
        i_low_relative_k5_increase=k5_withdraw["pattern_P5_relative_deterioration"],
        i_low_absolute_k5_withdraw=k5_withdraw["withdraw_low_due_to_absolute_k5"],
        d_aha_sig_increase=d_aha_sig_pos,
        d_warmth_increase=bool(sf_wrm and sf_wrm["mean_delta"] > 0.0),
        i_low_ik_sig_decrease=holm["primary_I_instant_kill"]["reject_h0"] and (sf_i["mean_delta"] > 0.0),
        i_low_per_maintained=(per_low["per_rate"] or 0.0) >= (per_high["per_rate"] or 0.0),
        d_aha_sig_negative=d_aha_sig_neg,
    )

    valid_works_list = [
        {"prototype_id": pid, "condition_id": cond, "work_key": f"{pid}__{cond}"}
        for pid in valid_protos
        for cond in CONDITIONS
    ]
    human_sample_raw = stats_analyzer_v3.sample_human_spot_audit_16(valid_works_list, seed=INTERLEAVE_SEED)
    human_public_pkg, human_private_key = stats_analyzer_v3.build_human_audit_package(
        human_sample_raw, works_by_key, solver_logs_valid, atoms, seed=INTERLEAVE_SEED
    )

    return {
        "confirmatory_analysis_executed": True,
        "store_status": store["store_status"],
        "work_lock_decision": wl_summary["decision"],
        "n_valid_prototypes": len(valid_protos),
        "n_valid_primary_I": len(ik_cells),
        "n_valid_primary_D": len(aha_cells),
        "invalid_excluded_prototypes": invalid_excluded_protos,
        "total_attempted_slots": lstats["total_attempts"],
        "duplicate_slot_calls": lstats["duplicate_slot_calls"],
        "max_tokens_accepted_count": max_tokens_accepted,
        "primary_I_sign_flip": sf_i,
        "primary_D_sign_flip": sf_d,
        "holm_primary": holm,
        "interaction_Delta_ID": {"instant_kill": sf_id_ik, "aha_satisfaction": sf_id_aha},
        "bootstrap": {
            "primary_I": stats_analyzer_v3.prototype_block_bootstrap(list(di_map.values()), n_resamples=bootstrap_n),
            "primary_D": stats_analyzer_v3.prototype_block_bootstrap(list(dd_map.values()), n_resamples=bootstrap_n),
        },
        "lopo": {
            "primary_I": stats_analyzer_v3.lopo_sensitivity(di_map),
            "primary_D": stats_analyzer_v3.lopo_sensitivity(dd_map),
        },
        "exclude_known_mechanism_U07_U08": {
            "primary_I": stats_analyzer_v3.exclude_known_mechanism_sensitivity(di_map),
            "primary_D": stats_analyzer_v3.exclude_known_mechanism_sensitivity(dd_map),
        },
        "k_best2_sensitivity": stats_analyzer_v3.exact_sign_flip_test([v["Delta_I"] for v in b2_deltas.values()]),
        "solver_stratified": {
            "flash_Delta_I_mean": fl_mean_i,
            "helium_Delta_I_mean": he_mean_i,
            "solver_divergent": solver_div,
        },
        "secondary_metrics": {
            "per_all": per_all,
            "per_i_low": per_low,
            "per_i_high": per_high,
            "k5_withdrawal": k5_withdraw,
            "valid_stage2_count": valid_stage2_count,
            "self_reported_insufficient_info_rate": self_insuff_rate,
            "question_quality_mean_0to6": qq_mean,
            "stage4b_warmth_sign_flip": sf_wrm,
            "stage4b_naturalness_mean": (sum(naturalness_vals) / len(naturalness_vals)) if naturalness_vals else None,
        },
        "decision_pattern": dp,
        "human_spot_audit_sample_count": len(human_public_pkg),
        "human_spot_audit_anonymized": human_public_pkg,
        "human_spot_audit_private_key": human_private_key,
        "work_lock_cells": [
            {"prototype_id": c["prototype_id"], "condition_id": c["condition_id"], "status": c["status"], "reasons": c["reasons"]}
            for c in cell_lock_results
        ],
    }


def _acquire_lock(lock_path: pathlib.Path) -> None:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"pid={os.getpid()}\n".encode("utf-8"))
        os.close(fd)
    except FileExistsError as exc:
        raise RunnerGuardError(f"CONCURRENT_RUN_LOCKED: {lock_path.name} already exists") from exc


def _release_lock(lock_path: pathlib.Path) -> None:
    if lock_path.is_file():
        lock_path.unlink()


def run_pipeline(
    mode: str,
    out_dir: pathlib.Path | None,
    resume: bool = False,
    expected_bundle_sha256: str = "",
    max_api_calls: int = MAX_API_CALLS,
    api_fn: Any = None,
    bootstrap_n: int = stats_analyzer_v3.DEFAULT_BOOTSTRAP_N,
    analyze_source: str = "production",
    distribution_id: str = "",
) -> dict[str, Any]:
    if mode == "run" and api_fn is not None:
        raise RunnerGuardError("MOCK_API_FORBIDDEN_IN_PRODUCTION_RUN: use mode='mock-run' for injected api_fn")
    if mode in ("run", "analyze") and out_dir is None:
        raise RunnerGuardError(f"OUT_DIR_REQUIRED: --out-dir is mandatory for --mode {mode}")

    temp_ctx = None
    if out_dir is None:
        temp_ctx = tempfile.TemporaryDirectory(prefix="phase2_v3_2_dryrun_")
        out_dir = pathlib.Path(temp_ctx.name)

    try:
        if mode == "analyze":
            sub_map = {
                "production": ("production", "phase2_prod_log.jsonl", "run"),
                "dry-run": ("dry_run", "phase2_dryrun_log.jsonl", "dry-run"),
                "mock-run": ("mock_run", "phase2_mockrun_log.jsonl", "mock-run"),
            }
            sub, fname, exp_mode = sub_map[analyze_source]
            log_path = out_dir / sub / fname
            ledger_path = out_dir / sub / "attempt_ledger.jsonl"
            if not log_path.is_file():
                raise RunnerGuardError(f"ANALYZE_LOG_NOT_FOUND: {log_path}")
            return analyze_logs(
                log_path=log_path,
                ledger_path=ledger_path,
                expected_mode=exp_mode,
                expected_bundle_sha=expected_bundle_sha256.strip().lower(),
                bootstrap_n=bootstrap_n,
            )

        bundle_sha = expected_bundle_sha256.strip().lower()
        snapshot: dict[str, bytes] | None = None
        if mode == "run":
            if not bundle_sha:
                raise RunnerGuardError("EXPECTED_BUNDLE_SHA256_REQUIRED for --mode run")
            ok_lock, _, snapshot, lock_errs = verify_phase2_lock_v3.load_verified_snapshot(bundle_sha)
            if not ok_lock:
                raise RunnerGuardError(f"BUNDLE_VERIFICATION_FAILED: {'; '.join(lock_errs)}")
        else:
            if not bundle_sha and verify_phase2_lock_v3.MANIFEST_PATH.is_file():
                bundle_sha = json.loads(
                    verify_phase2_lock_v3.MANIFEST_PATH.read_text(encoding="utf-8")
                ).get("bundle_sha256", "DRYRUN_UNSEALED")

        mode_dirs = {
            "dry-run": ("dry_run", "phase2_dryrun_log.jsonl", True, "MOCK_DRY_RUN"),
            "mock-run": ("mock_run", "phase2_mockrun_log.jsonl", True, "INJECTED_TEST_API"),
            "run": ("production", "phase2_prod_log.jsonl", False, "LIVE_GEMINI_API"),
        }
        sub, fname, is_mock, resp_origin = mode_dirs[mode]
        stage_dir = out_dir / sub
        log_path = stage_dir / fname
        ledger_path = stage_dir / "attempt_ledger.jsonl"
        lock_path = stage_dir / "run.lock"

        # Lock FIRST before checking existing logs/ledger (V3.1-B-03 TOCTOU fix)
        _acquire_lock(lock_path)
        try:
            if mode == "run" and (not resume) and (log_path.is_file() or ledger_path.is_file()):
                raise RunnerGuardError("EXISTING_LOG_PROTECTED: pass --resume or use a new --out-dir")

            if mode == "run":
                precheck_live_environment(out_dir)

            protos, atoms, prompts = load_specs_and_prompts(snapshot)
            runtime_cfg_sha = _sha256_json(RUNTIME_CONFIG)
            work_keys = [f"{pid}__{cond}" for pid in sorted(protos.keys()) for cond in CONDITIONS]
            schedule_sha = compute_schedule_sha256(work_keys)
            commit_sha = _get_git_commit_sha()
            provenance_id = resolve_provenance_id(commit_sha, bundle_sha, distribution_id)
            run_id = f"RUN_{uuid.uuid4().hex[:12].upper()}"

            if mode in ("dry-run", "mock-run") and not resume:
                if log_path.is_file():
                    log_path.unlink()
                if ledger_path.is_file():
                    ledger_path.unlink()

            completed_by_slot: dict[str, dict[str, Any]] = {}
            attempted_slots: set[str] = set()
            latest_ledger_status: dict[str, str] = {}
            total_attempts = 0

            if resume and (log_path.is_file() or ledger_path.is_file()):
                store = validate_experiment_store(
                    log_path=log_path,
                    ledger_path=ledger_path,
                    expected_mode=mode,
                    expected_bundle_sha=bundle_sha,
                    expected_cfg_sha=runtime_cfg_sha,
                    expected_schedule_sha=schedule_sha,
                    protos=protos,
                    atoms=atoms,
                    max_api_calls=max_api_calls,
                )
                if not store["ok"]:
                    raise RunnerGuardError(
                        f"RESUME_INTEGRITY_ERROR: {'; '.join(store['errors'])}"
                    )
                completed_by_slot = dict(store["by_slot"])
                lstats = store["ledger_stats"]
                latest_ledger_status = dict(lstats["latest_status"])
                attempted_slots = set(latest_ledger_status.keys())
                total_attempts = lstats["total_attempts"]

            api_calls_made_this_run = 0

            def execute_slot(
                slot_id: str,
                stage: str,
                model: str,
                payload: dict[str, Any],
                prompt_text: str,
                context_meta: dict[str, Any],
                expected_ids: dict[str, str],
                atom_ids: list[str] | None = None,
                decisive_atom_ids: list[str] | None = None,
            ) -> dict[str, Any]:
                nonlocal total_attempts, api_calls_made_this_run
                if slot_id in completed_by_slot:
                    return completed_by_slot[slot_id]
                if slot_id in attempted_slots:
                    return {
                        "slot_id": slot_id,
                        "slot_status": latest_ledger_status.get(slot_id, "UNKNOWN"),
                        "parsed": None,
                    }
                if total_attempts >= max_api_calls:
                    raise ApiCapExceededError(
                        f"Hard API cap reached ({max_api_calls}); refusing slot {slot_id}"
                    )

                meta_stamp = {
                    "experiment_id": EXPERIMENT_ID,
                    "execution_mode": mode,
                    "is_mock": is_mock,
                    "response_origin": resp_origin,
                    "commit_sha": commit_sha,
                    "provenance_id": provenance_id,
                    "bundle_sha256": bundle_sha,
                    "runtime_config_sha256": runtime_cfg_sha,
                    "schedule_sha256": schedule_sha,
                    "run_id": run_id,
                }

                _append_jsonl_flush(
                    ledger_path,
                    {**meta_stamp, "slot_id": slot_id, "stage": stage, "status": "ATTEMPTED"},
                )
                attempted_slots.add(slot_id)
                total_attempts += 1
                api_calls_made_this_run += 1

                slot_status = "COMPLETED"
                raw_text = ""
                parsed = None
                parse_error = ""
                model_ver = model
                finish_reason = "UNKNOWN"
                token_usage: dict[str, int] = {}

                try:
                    if api_fn is not None:
                        resp = api_fn(stage, model, payload, context_meta)
                    elif mode == "dry-run":
                        resp = mock_api_call(stage, model, payload, context_meta)
                    else:
                        resp = live_api_call(model, prompt_text)

                    raw_text = str(resp.get("raw_text", ""))
                    parsed = resp.get("parsed")
                    parse_error = str(resp.get("parse_error", ""))
                    model_ver = str(resp.get("model_version", model))
                    finish_reason = normalize_finish_reason(resp.get("finish_reason", "UNKNOWN"))
                    token_usage = resp.get("token_usage", {})

                    if finish_reason not in ACCEPTED_FINISH_REASONS:
                        slot_status = "INVALID"
                        parse_error = f"rejected_finish_reason:{finish_reason}"
                    elif parse_error or parsed is None:
                        slot_status = "INVALID"
                    else:
                        v_ok, v_errs = validate_stage_response(
                            stage, parsed, expected_ids, atom_ids, decisive_atom_ids
                        )
                        if not v_ok:
                            slot_status = "INVALID"
                            parse_error = "schema_validation_failed: " + "; ".join(v_errs)
                except Exception as exc:
                    slot_status = "UNKNOWN"
                    parse_error = f"transport_or_runtime_error: {exc}"

                _append_jsonl_flush(
                    ledger_path,
                    {**meta_stamp, "slot_id": slot_id, "stage": stage, "status": slot_status},
                )
                record = {
                    **meta_stamp,
                    "slot_id": slot_id,
                    "slot_status": slot_status,
                    "stage": stage,
                    "model_requested": model,
                    "model_version": model_ver,
                    "finish_reason": finish_reason,
                    "token_usage": token_usage,
                    "runtime_config": RUNTIME_CONFIG,
                    "anonymous_id": payload.get("anonymous_id", ""),
                    "work_key": context_meta.get("work_key", ""),
                    "prototype_id": context_meta.get("prototype_id", ""),
                    "condition_id": context_meta.get("condition_id", ""),
                    "raw_response": raw_text,
                    "parse_error": parse_error,
                    "parsed": parsed if slot_status == "COMPLETED" else None,
                }
                _append_jsonl_flush(log_path, record)
                completed_by_slot[slot_id] = record
                return record

            # Stage 1 (32)
            works_by_key: dict[str, dict[str, Any]] = {}
            for wk in build_interleaved_order(work_keys, "stage1"):
                pid, cond = wk.split("__")
                proto = protos[pid]
                tpl = prompts[f"prompts/v3/gen_{cond}.md"]
                shared_truth = proto["shared_truth_d_on"] if "_D_ON" in cond else proto["shared_truth_d_off"]
                prompt_text = tpl.replace(
                    "{{PROTOTYPE_JSON}}", json.dumps(proto, ensure_ascii=False)
                ).replace("{{SHARED_TRUTH_TEXT}}", shared_truth)
                rec = execute_slot(
                    slot_id=f"stage1::{wk}",
                    stage="stage1",
                    model="gemini-3.5-flash",
                    payload={"work_key": wk},
                    prompt_text=prompt_text,
                    context_meta={"work_key": wk, "prototype_id": pid, "condition_id": cond, "proto": proto},
                    expected_ids={"prototype_id": pid, "condition_id": cond},
                )
                works_by_key[wk] = rec["parsed"] if rec["slot_status"] == "COMPLETED" else {}

            # Stage 3A (32) -> Work Lock Gate
            anon_3a = payload_sanitizer_v3.issue_stage_anonymous_ids(work_keys)
            tpl_3a = prompts["prompts/v3/eval_stage3a_manipulation_check.md"]
            cell_lock_results: list[dict[str, Any]] = []
            for wk in build_interleaved_order(work_keys, "stage3a"):
                pid, cond = wk.split("__")
                proto = protos[pid]
                work = works_by_key[wk]
                if work:
                    payload = payload_sanitizer_v3.build_stage3a_payload(
                        anon_3a[wk], work, proto, atoms[pid]
                    )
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
                        expected_ids={"anonymous_id": anon_3a[wk]},
                    )
                    s3a = rec["parsed"] if rec["slot_status"] == "COMPLETED" else {}
                else:
                    s3a = {}
                exp_truth = proto["shared_truth_d_on"] if "_D_ON" in cond else proto["shared_truth_d_off"]
                cres = work_lock_gate_v3.evaluate_cell_work_lock(
                    condition_id=cond,
                    puzzle=work.get("puzzle", "") if isinstance(work, dict) else "",
                    truth=work.get("truth", "") if isinstance(work, dict) else "",
                    expected_shared_truth=exp_truth,
                    expected_high_info_count=len(proto["high_info_elements"]),
                    stage3a_record=s3a,
                )
                cres.update({"prototype_id": pid, "condition_id": cond, "stage3a_record": s3a})
                cell_lock_results.append(cres)

            wl_summary = work_lock_gate_v3.evaluate_batch_work_lock(cell_lock_results)
            if wl_summary["decision"] != "PROCEED_TO_STAGE2":
                report = analyze_logs(
                    log_path, ledger_path, expected_mode=mode, expected_bundle_sha=bundle_sha,
                    bootstrap_n=bootstrap_n, snapshot=snapshot,
                )
                report["mode"] = mode
                report["api_calls_made_this_run"] = api_calls_made_this_run
                report["max_api_calls_cap"] = max_api_calls
                return report

            valid_work_keys = [
                f"{pid}__{cond}" for pid in wl_summary["valid_prototypes"] for cond in CONDITIONS
            ]
            tpl_2 = prompts["prompts/v3/eval_stage2_initial_solve.md"]
            solver_logs: dict[str, dict[str, dict[str, Any]]] = {"stage2a": {}, "stage2b": {}}
            for stage_name, model_name in (("stage2a", "gemini-3.5-flash"), ("stage2b", "gemini-4-helium")):
                anon_2 = payload_sanitizer_v3.issue_stage_anonymous_ids(valid_work_keys)
                for wk in build_interleaved_order(valid_work_keys, stage_name):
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
                        expected_ids={"anonymous_id": anon_2[wk]},
                    )
                    solver_logs[stage_name][wk] = rec["parsed"] if rec["slot_status"] == "COMPLETED" else {}

            tpl_3b = prompts["prompts/v3/eval_stage3b_k_classification.md"]
            s3b_keys = [f"{solver}::{wk}" for solver in ("stage2a", "stage2b") for wk in valid_work_keys]
            anon_3b = payload_sanitizer_v3.issue_stage_anonymous_ids(s3b_keys)
            for sk in build_interleaved_order(s3b_keys, "stage3b"):
                solver, wk = sk.split("::")
                pid, cond = wk.split("__")
                slog = solver_logs[solver][wk]
                s_ok, _, _ = payload_sanitizer_v3.validate_solver_log(slog)
                if not s_ok:
                    continue
                payload = payload_sanitizer_v3.build_stage3b_payload(
                    anon_3b[sk], works_by_key[wk], atoms[pid], slog
                )
                prompt_text = tpl_3b.replace(
                    "{{STAGE3B_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
                )
                execute_slot(
                    slot_id=f"stage3b::{sk}",
                    stage="stage3b",
                    model="gemini-4-helium",
                    payload=payload,
                    prompt_text=prompt_text,
                    context_meta={"work_key": wk, "prototype_id": pid, "condition_id": cond},
                    expected_ids={"anonymous_id": anon_3b[sk]},
                    atom_ids=[a["atom_id"] for a in atoms[pid]["required_atoms"]],
                    decisive_atom_ids=atoms[pid]["decisive_atom_ids"],
                )

            tpl_4a = prompts["prompts/v3/eval_stage4a_u0_post_reveal.md"]
            tpl_4b = prompts["prompts/v3/eval_stage4b_u2_warmth.md"]
            anon_4a = payload_sanitizer_v3.issue_stage_anonymous_ids(valid_work_keys)
            anon_4b = payload_sanitizer_v3.issue_stage_anonymous_ids(valid_work_keys)
            for wk in build_interleaved_order(valid_work_keys, "stage4a"):
                pid, cond = wk.split("__")
                payload = payload_sanitizer_v3.build_stage4a_payload(anon_4a[wk], works_by_key[wk])
                prompt_text = tpl_4a.replace(
                    "{{STAGE4A_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
                )
                execute_slot(
                    slot_id=f"stage4a::{wk}",
                    stage="stage4a",
                    model="gemini-4-helium",
                    payload=payload,
                    prompt_text=prompt_text,
                    context_meta={"work_key": wk, "prototype_id": pid, "condition_id": cond},
                    expected_ids={"anonymous_id": anon_4a[wk]},
                )

            for wk in build_interleaved_order(valid_work_keys, "stage4b"):
                pid, cond = wk.split("__")
                payload = payload_sanitizer_v3.build_stage4b_payload(anon_4b[wk], works_by_key[wk])
                prompt_text = tpl_4b.replace(
                    "{{STAGE4B_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
                )
                execute_slot(
                    slot_id=f"stage4b::{wk}",
                    stage="stage4b",
                    model="gemini-4-helium",
                    payload=payload,
                    prompt_text=prompt_text,
                    context_meta={"work_key": wk, "prototype_id": pid, "condition_id": cond},
                    expected_ids={"anonymous_id": anon_4b[wk]},
                )

            report = analyze_logs(
                log_path, ledger_path, expected_mode=mode, expected_bundle_sha=bundle_sha,
                bootstrap_n=bootstrap_n, snapshot=snapshot,
            )
            report["mode"] = mode
            report["api_calls_made_this_run"] = api_calls_made_this_run
            report["total_unique_slots_completed"] = len(completed_by_slot)
            report["max_api_calls_cap"] = max_api_calls
            return report
        finally:
            _release_lock(lock_path)
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()


def main() -> int:
    parser = argparse.ArgumentParser(description="JCREATIVE_02 Phase 2 V3.2 256-API runner")
    parser.add_argument("--mode", choices=["dry-run", "mock-run", "run", "analyze"], default="dry-run")
    parser.add_argument("--out-dir", type=str, default="", help="Output directory (mandatory for run/analyze)")
    parser.add_argument("--resume", action="store_true", help="Resume from existing log")
    parser.add_argument("--expected-bundle-sha256", type=str, default="", help="Mandatory for --mode run")
    parser.add_argument("--analyze-source", choices=["production", "dry-run", "mock-run"], default="production")
    parser.add_argument("--distribution-id", type=str, default="", help="Optional distribution provenance ID")
    args = parser.parse_args()

    out_dir = pathlib.Path(args.out_dir) if args.out_dir else None
    summary = run_pipeline(
        mode=args.mode,
        out_dir=out_dir,
        resume=args.resume,
        expected_bundle_sha256=args.expected_bundle_sha256,
        analyze_source=args.analyze_source,
        distribution_id=args.distribution_id,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
