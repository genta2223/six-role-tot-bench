#!/usr/bin/env python3
"""Dedicated 96-slot Stage 3A development audit runner for JCREATIVE_02 Phase 2c V5.3 (Gate S1).

Implements WP-AM, WP-AP, WP-AQ, and WP-AR:
  - Strictly isolated from Gate E 192-slot confirmatory evaluation (zero Stage 2/3B/4 code).
  - WP-AP: Pre-send locking of active incomplete round metadata (7 fields: active_round_id,
    active_revision, active_revision_reason, active_stimulus_bundle_sha256, active_skeleton_sha256,
    active_work_sha256_map, active_gate_s0_bundle_sha256) before the first reservation/send;
    mismatch on resume halts with 0 additional reservations/sends without corrupting state.
  - WP-AQ: Persists slot_id, prompt_sha256, payload_sha256, raw_response, raw_response_sha256,
    parsed_response_sha256, terminal_status, execution_mode, is_mock, response_origin and
    verifies strict raw-vs-parsed JSON re-parse equality and request digest reconstruction.
  - WP-AR: Independently reconstructs completed_round_ids, first_passing_round_id,
    accepted_revision, total_attempted_slots, and terminal_decision from real logs/ledger/budget
    on every resume and rejects any mismatch against saved state with 0 sends.
"""

from __future__ import annotations

import argparse
import collections
import errno
import hashlib
import importlib.metadata
import json
import os
import pathlib
import random
import re
import secrets
import stat
import sys
import tempfile
import uuid
from typing import Any

try:
    import fcntl  # type: ignore
except ImportError:
    fcntl = None  # type: ignore

try:
    import msvcrt  # type: ignore
except ImportError:
    msvcrt = None  # type: ignore

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
BASE_DIR = SCRIPT_DIR.parent

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import payload_sanitizer_v4 as payload_sanitizer  # noqa: E402
import stage3a_gate_v5  # noqa: E402
import stimulus_builder_v5  # noqa: E402
import verify_phase2_lock_v5_s0  # noqa: E402

EXPERIMENT_ID = stage3a_gate_v5.STAGE3A_DEV_EXPERIMENT_ID
AUDIT_MODEL = stage3a_gate_v5.STAGE3A_AUDIT_MODEL
RUNTIME_CONFIG = dict(stage3a_gate_v5.STAGE3A_RUNTIME_CONFIG)
MAX_ROUNDS = stage3a_gate_v5.MAX_ROUNDS
WORKS_PER_ROUND = stage3a_gate_v5.WORKS_PER_ROUND
MAX_API_CALLS = stage3a_gate_v5.STAGE3A_API_CAP
INTERLEAVE_SEED = 20261230
SUPPORTED_MODES = {"dry-run", "mock-run", "run"}
ACCEPTED_FINISH_REASONS = {"STOP", "MAX_TOKENS"}
TERMINAL_STATUSES = {"COMPLETED", "INVALID", "UNKNOWN"}
LEDGER_STATUSES = {"ATTEMPTED"} | TERMINAL_STATUSES

SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
INSTANCE_ID_RE = re.compile(r"^INST_[0-9A-F]{16}$")
RUN_ID_RE = re.compile(r"^RUN_[0-9A-F]{12}$")

ACTIVE_ROUND_FIELDS = (
    "active_round_id",
    "active_revision",
    "active_revision_reason",
    "active_stimulus_bundle_sha256",
    "active_skeleton_sha256",
    "active_work_sha256_map",
    "active_gate_s0_bundle_sha256",
)


class Stage3AApiCapExceededError(RuntimeError):
    """Raised if Stage 3A dev runner attempts to exceed MAX_API_CALLS (96) or round 3."""


class Stage3AGuardError(RuntimeError):
    """Raised on lock, terminal-series restart, active-round mismatch, or integrity violations."""


class Stage3APreSendIntegrityError(RuntimeError):
    """Raised before budget reservation / ATTEMPTED / SDK send on request reconstruction mismatch."""


def default_state_path(stage_dir: pathlib.Path) -> pathlib.Path:
    return stage_dir / "stage3a_dev_state.json"


def default_budget_checkpoint_path(stage_dir: pathlib.Path) -> pathlib.Path:
    return stage_dir.parent / "budget_guard" / f"stage3a_development_budget_{stage_dir.name}_ledger.jsonl"


def _sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _write_json_flush(path: pathlib.Path, obj: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    with path.open("wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    return hashlib.sha256(raw).hexdigest()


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


def _verify_budget_fd_identity(
    fd: int,
    budget_path: pathlib.Path,
    expected_identity: tuple[int, int] | None = None,
) -> tuple[int, int]:
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        raise Stage3AGuardError(f"BUDGET_CHECKPOINT_NOT_REGULAR_FILE: {budget_path}")
    if st.st_nlink != 1:
        raise Stage3AGuardError(
            f"BUDGET_CHECKPOINT_MULTIPLE_HARDLINKS: st_nlink={st.st_nlink} for {budget_path}"
        )
    ident = (int(st.st_dev), int(st.st_ino))
    if expected_identity is not None and ident != expected_identity:
        raise Stage3AGuardError(
            f"BUDGET_CHECKPOINT_IDENTITY_CHANGED: {ident} != {expected_identity} for {budget_path}"
        )
    return ident


def _verify_path_matches_identity(
    budget_path: pathlib.Path,
    expected_identity: tuple[int, int],
    error_code: str = "BUDGET_CHECKPOINT_IDENTITY_CHANGED",
) -> None:
    try:
        pst = os.stat(str(budget_path))
    except OSError as exc:
        raise Stage3AGuardError(f"{error_code}: stat failed on {budget_path}: {exc}") from exc
    path_ident = (int(pst.st_dev), int(pst.st_ino))
    if path_ident != expected_identity:
        raise Stage3AGuardError(
            f"{error_code}: path {path_ident} != fd {expected_identity} for {budget_path}"
        )


def _os_lock_fd_nonblocking(fd: int, budget_path: pathlib.Path) -> None:
    if fcntl is not None:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError as exc:
            raise Stage3AGuardError(
                f"CONCURRENT_BUDGET_CHECKPOINT_LOCKED: OS flock busy on {budget_path}"
            ) from exc
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, getattr(errno, "EWOULDBLOCK", errno.EAGAIN)):
                raise Stage3AGuardError(
                    f"CONCURRENT_BUDGET_CHECKPOINT_LOCKED: OS flock busy on {budget_path}"
                ) from exc
            raise Stage3AGuardError(
                f"BUDGET_CHECKPOINT_LOCK_UNSUPPORTED: OS flock failed ({exc}) on {budget_path}"
            ) from exc
    if msvcrt is not None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except (BlockingIOError, PermissionError) as exc:
            raise Stage3AGuardError(
                f"CONCURRENT_BUDGET_CHECKPOINT_LOCKED: OS msvcrt lock busy on {budget_path}"
            ) from exc
        except OSError as exc:
            if exc.errno in (
                errno.EACCES,
                errno.EAGAIN,
                getattr(errno, "EDEADLK", -1),
                getattr(errno, "EWOULDBLOCK", -1),
            ):
                raise Stage3AGuardError(
                    f"CONCURRENT_BUDGET_CHECKPOINT_LOCKED: OS msvcrt lock busy on {budget_path}"
                ) from exc
            raise Stage3AGuardError(
                f"BUDGET_CHECKPOINT_LOCK_UNSUPPORTED: OS msvcrt lock failed ({exc}) on {budget_path}"
            ) from exc
    raise Stage3AGuardError(
        f"BUDGET_CHECKPOINT_LOCK_UNSUPPORTED: no OS file lock backend available for {budget_path}"
    )


def _os_unlock_fd(fd: int) -> None:
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_UN)
        elif msvcrt is not None:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    except Exception:
        pass


def _read_jsonl_from_fd(fd: int) -> list[dict[str, Any]]:
    os.lseek(fd, 0, os.SEEK_SET)
    chunks: list[bytes] = []
    while True:
        chunk = os.read(fd, 65536)
        if not chunk:
            break
        chunks.append(chunk)
    raw = b"".join(chunks).decode("utf-8")
    out: list[dict[str, Any]] = []
    for line in raw.splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def _append_budget_reservation_on_fd(
    fd: int,
    budget_path: pathlib.Path,
    record: dict[str, Any],
    expected_identity: tuple[int, int],
) -> tuple[int, int]:
    ident = _verify_budget_fd_identity(fd, budget_path, expected_identity)
    _verify_path_matches_identity(budget_path, ident, "BUDGET_CHECKPOINT_IDENTITY_CHANGED")
    data = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
    os.lseek(fd, 0, os.SEEK_END)
    written = 0
    while written < len(data):
        n = os.write(fd, data[written:])
        if n <= 0:
            raise Stage3AGuardError(f"BUDGET_CHECKPOINT_WRITE_FAILED: {budget_path}")
        written += n
    os.fsync(fd)
    return ident


def _acquire_lock(lock_path: pathlib.Path, error_code: str = "CONCURRENT_RUN_LOCKED") -> None:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"pid={os.getpid()}\n".encode("utf-8"))
        os.close(fd)
    except FileExistsError as exc:
        raise Stage3AGuardError(f"{error_code}: {lock_path.name} already exists") from exc


def _release_lock(lock_path: pathlib.Path) -> None:
    if lock_path.is_file():
        lock_path.unlink()


def normalize_finish_reason(raw_reason: Any) -> str:
    if not isinstance(raw_reason, str) or not raw_reason.strip():
        return "UNKNOWN"
    tok = raw_reason.strip().upper()
    if "." in tok:
        tok = tok.rsplit(".", 1)[-1]
    if tok in ("STOP", "MAX_TOKENS", "SAFETY", "RECITATION", "OTHER"):
        return tok
    return "UNKNOWN"


def build_round_interleaved_order(
    work_keys: list[str], round_id: int, seed: int = INTERLEAVE_SEED
) -> list[str]:
    digest = hashlib.sha256(f"{seed}:stage3a:r{round_id}".encode("utf-8")).hexdigest()
    stage_seed = int(digest[:16], 16)
    ordered = list(sorted(work_keys))
    rng = random.Random(stage_seed)
    rng.shuffle(ordered)
    return ordered


def _load_stage3a_assets(
    snapshot: dict[str, bytes] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], str]:
    def read_text(rel: str) -> str:
        if snapshot is not None:
            return snapshot[rel].decode("utf-8")
        return (BASE_DIR / rel).read_text(encoding="utf-8")

    protos_data = json.loads(read_text("specs/prototypes_8_v3.json"))
    atoms_data = json.loads(read_text("specs/core_atoms_v3.json"))
    scope_data = json.loads(read_text("specs/public_fact_scope_v4_1.json"))
    scopes = {s["prototype_id"]: s for s in scope_data["prototypes"]}
    protos: dict[str, dict[str, Any]] = {}
    for p in protos_data["prototypes"]:
        pid = p["prototype_id"]
        pc = dict(p)
        pc["public_fact_scope"] = scopes[pid]
        protos[pid] = pc
    atoms = {a["prototype_id"]: a for a in atoms_data["prototypes"]}
    tpl_3a = read_text("prompts/v4/eval_stage3a_manipulation_check.md")
    return protos, atoms, tpl_3a


def build_stage3a_request_materials(
    anon_id: str,
    work: dict[str, Any],
    proto: dict[str, Any],
    atom_entry: dict[str, Any],
    tpl_3a: str,
) -> tuple[dict[str, Any], str]:
    payload = payload_sanitizer.build_stage3a_payload(anon_id, work, proto, atom_entry)
    prompt_text = tpl_3a.replace(
        "{{STAGE3A_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
    )
    return payload, prompt_text


def mock_stage3a_api_call(
    model: str,
    payload: dict[str, Any],
    context_meta: dict[str, Any],
) -> dict[str, Any]:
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
        "truth_emotion_expression_score_1to5": 4 if is_on else 2,
        "high_info_elements_present_count": 1 if is_high else 0,
        "low_info_omissions_all_absent": not is_high,
        "decisive_atom_disclosed": False,
        "new_causal_facts_count": 0,
        "new_factual_details_count": 0,
        "new_factual_details_evidence": [],
        "unauthorized_time_hint": False,
        "unauthorized_domain_hint": False,
        "emotion_causal_leak": False,
        "emotion_leak_note": "",
        "logical_fairness_pass": True,
        "fairness_issue_note": "",
    }
    return {
        "raw_text": json.dumps(parsed, ensure_ascii=False),
        "parsed": parsed,
        "parse_error": "",
        "model_version": f"{model}-mock-v5.3-stage3a",
        "finish_reason": "STOP",
        "token_usage": {"prompt_tokens": 500, "output_tokens": 250, "thinking_tokens": 100},
    }


def live_stage3a_api_call(model: str, prompt_text: str) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise Stage3AGuardError("PRECHECK_FAILED: GEMINI_API_KEY is missing")
    from google import genai  # type: ignore
    from google.genai import types  # type: ignore

    retry_opts = types.HttpRetryOptions(attempts=1)
    http_opts = types.HttpOptions(retry_options=retry_opts)
    client = genai.Client(api_key=api_key, http_options=http_opts)
    thinking_cfg = types.ThinkingConfig(thinking_budget=RUNTIME_CONFIG["thinking_budget"])
    cfg = types.GenerateContentConfig(
        temperature=RUNTIME_CONFIG["temperature"],
        max_output_tokens=RUNTIME_CONFIG["max_output_tokens"],
        thinking_config=thinking_cfg,
        response_mime_type="application/json",
    )
    try:
        sdk_ver = importlib.metadata.version("google-genai")
    except Exception:
        sdk_ver = str(getattr(genai, "__version__", "UNKNOWN_SDK_VERSION"))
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
        "google_genai_sdk_version": sdk_ver,
        "finish_reason": finish_reason,
        "token_usage": {
            "prompt_tokens": int(getattr(usage, "prompt_token_count", 0) or 0),
            "output_tokens": int(getattr(usage, "candidates_token_count", 0) or 0),
            "thinking_tokens": int(getattr(usage, "thoughts_token_count", 0) or 0),
        },
    }


def _reconstruct_and_validate_stage3a_store(
    state_path: pathlib.Path,
    log_path: pathlib.Path,
    ledger_path: pathlib.Path,
    budget_fd: int,
    budget_path: pathlib.Path,
    expected_mode: str,
    current_round_id: int,
    current_works_by_key: dict[str, dict[str, Any]],
    protos: dict[str, dict[str, Any]],
    atoms: dict[str, dict[str, Any]],
    tpl_3a: str,
) -> dict[str, Any]:
    """Validate store, raw/parsed/request digests (WP-AQ), and independently reconstruct terminal state (WP-AR)."""
    errors: list[str] = []
    if not state_path.is_file():
        errors.append("STATE_MISSING: stage3a_dev_state.json missing")
        return {"ok": False, "errors": errors}
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state.get("experiment_id") != EXPERIMENT_ID:
        errors.append(f"EXPERIMENT_ID_MISMATCH:{state.get('experiment_id')!r}")
    inst_id = state.get("experiment_instance_id", "")
    if not isinstance(inst_id, str) or not INSTANCE_ID_RE.fullmatch(inst_id):
        errors.append(f"INVALID_INSTANCE_ID:{inst_id!r}")
    if state.get("execution_mode") != expected_mode:
        errors.append(f"EXECUTION_MODE_MISMATCH:{state.get('execution_mode')!r}!={expected_mode!r}")
    reg_runs = set(state.get("registered_run_ids", []))
    if not reg_runs or any(not isinstance(r, str) or not RUN_ID_RE.fullmatch(r) for r in reg_runs):
        errors.append("INVALID_REGISTERED_RUN_IDS")

    _verify_budget_fd_identity(budget_fd, budget_path)
    budget_rows = _read_jsonl_from_fd(budget_fd)
    ledger_rows = _read_jsonl(ledger_path)
    log_rows = _read_jsonl(log_path)

    if len(budget_rows) > MAX_API_CALLS:
        errors.append(f"BUDGET_CAP_EXCEEDED:{len(budget_rows)}>{MAX_API_CALLS}")

    budget_by_slot: dict[str, dict[str, Any]] = {}
    for bidx, brow in enumerate(budget_rows):
        sid = brow.get("slot_id")
        if brow.get("experiment_id") != EXPERIMENT_ID:
            errors.append(f"BUDGET_EXPERIMENT_ID_MISMATCH:{bidx}")
        if brow.get("experiment_instance_id") != inst_id:
            errors.append(f"BUDGET_INSTANCE_ID_MISMATCH:{bidx}")
        if brow.get("reservation_seq") != bidx + 1:
            errors.append(f"BUDGET_NON_MONOTONIC_SEQ:{bidx}")
        if brow.get("run_id") not in reg_runs:
            errors.append(f"BUDGET_UNREGISTERED_RUN_ID:{sid}")
        if sid in budget_by_slot:
            errors.append(f"BUDGET_DUPLICATE_SLOT:{sid}")
        budget_by_slot[sid] = brow

    att_by_slot: dict[str, dict[str, Any]] = {}
    term_by_slot: dict[str, dict[str, Any]] = {}
    att_counts: collections.Counter[str] = collections.Counter()
    for lidx, lrow in enumerate(ledger_rows):
        sid = lrow.get("slot_id")
        st = lrow.get("status")
        if lrow.get("experiment_id") != EXPERIMENT_ID or lrow.get("experiment_instance_id") != inst_id:
            errors.append(f"LEDGER_IDENTITY_MISMATCH:{lidx}")
        if lrow.get("run_id") not in reg_runs:
            errors.append(f"LEDGER_UNREGISTERED_RUN_ID:{sid}")
        if st == "ATTEMPTED":
            att_counts[sid] += 1
            if att_counts[sid] > 1:
                errors.append(f"LEDGER_DUPLICATE_ATTEMPTED:{sid}")
            att_by_slot[sid] = lrow
        elif st in TERMINAL_STATUSES:
            if sid not in att_by_slot:
                errors.append(f"LEDGER_TERMINAL_WITHOUT_ATTEMPTED:{sid}")
            if sid in term_by_slot:
                errors.append(f"LEDGER_DUPLICATE_TERMINAL:{sid}")
            term_by_slot[sid] = lrow
        else:
            errors.append(f"LEDGER_INVALID_STATUS:{lidx}:{st!r}")

    log_by_slot: dict[str, dict[str, Any]] = {}
    logs_by_round: dict[int, list[dict[str, Any]]] = collections.defaultdict(list)
    for ridx, rrow in enumerate(log_rows):
        sid = rrow.get("slot_id")
        if rrow.get("experiment_id") != EXPERIMENT_ID or rrow.get("experiment_instance_id") != inst_id:
            errors.append(f"LOG_IDENTITY_MISMATCH:{ridx}")
        if rrow.get("run_id") not in reg_runs:
            errors.append(f"LOG_UNREGISTERED_RUN_ID:{sid}")
        if sid in log_by_slot:
            errors.append(f"LOG_DUPLICATE_SLOT:{sid}")
        log_by_slot[sid] = rrow
        rid = rrow.get("round_id")
        if type(rid) is int:
            logs_by_round[rid].append(rrow)

        # WP-AU: Strict 3-way terminal status equality: terminal_ledger.status == result.slot_status == result.terminal_status
        res_slot_status = rrow.get("slot_status")
        res_term_status = rrow.get("terminal_status")
        term_r = term_by_slot.get(sid)
        led_term_status = term_r.get("status") if term_r is not None else None
        if (
            type(res_slot_status) is not str
            or res_slot_status not in TERMINAL_STATUSES
            or type(res_term_status) is not str
            or res_term_status not in TERMINAL_STATUSES
            or type(led_term_status) is not str
            or led_term_status not in TERMINAL_STATUSES
            or not (led_term_status == res_slot_status == res_term_status)
        ):
            errors.append(
                f"STAGE3A_TERMINAL_STATUS_MISMATCH:{sid}:ledger={led_term_status!r},"
                f"slot_status={res_slot_status!r},terminal_status={res_term_status!r}"
            )
        elif res_slot_status in ("INVALID", "UNKNOWN"):
            if rrow.get("stage3a_record") is not None or rrow.get("parsed_response_sha256") is not None:
                errors.append(f"STAGE3A_TERMINAL_STATUS_MISMATCH:{sid}:non_completed_has_parsed_record")
            if type(rrow.get("parse_error")) is not str or not rrow.get("parse_error", "").strip():
                errors.append(f"STAGE3A_TERMINAL_STATUS_MISMATCH:{sid}:non_completed_missing_parse_error")

        # WP-AQ & WP-BD: Verify raw_response, raw_response_sha256, parsed_response_sha256, and strict re-parse
        ok_raw, raw_errs = stage3a_gate_v5.verify_raw_and_parsed_binding(rrow, require_raw_binding=True)
        if not ok_raw:
            errors.extend(raw_errs)

        # WP-BB: Common COMPLETED record integrity validation (terminal_status, finish_reason, parse_error, schema)
        if res_slot_status == "COMPLETED":
            ok_comp, comp_errs = stage3a_gate_v5.validate_completed_record_integrity(
                rrow, require_raw_binding=True
            )
            if not ok_comp:
                errors.extend(comp_errs)

        # WP-AQ: Verify request digest equality between ledger and log
        att_r = att_by_slot.get(sid)
        if att_r is not None:
            for dk in ("payload_sha256", "prompt_sha256", "expected_anonymous_id"):
                if rrow.get(dk) != att_r.get(dk):
                    errors.append(f"REQUEST_DIGEST_MISMATCH:{sid}:{dk}")
        if term_r is not None:
            for dk in ("raw_response_sha256", "parsed_response_sha256"):
                if rrow.get(dk) != term_r.get(dk):
                    errors.append(f"TERMINAL_DIGEST_MISMATCH:{sid}:{dk}")

        # WP-AQ: Reconstruct request digests for slots belonging to the current active round
        if rid == current_round_id:
            wk = rrow.get("work_key", "")
            work = current_works_by_key.get(wk)
            if work is not None and isinstance(rrow.get("expected_anonymous_id"), str):
                pid = wk.split("__")[0]
                try:
                    exp_p, exp_pr = build_stage3a_request_materials(
                        rrow["expected_anonymous_id"], work, protos[pid], atoms[pid], tpl_3a
                    )
                    if rrow.get("payload_sha256") != _sha256_json(exp_p):
                        errors.append(f"RECONSTRUCTED_PAYLOAD_SHA256_MISMATCH:{sid}")
                    if rrow.get("prompt_sha256") != hashlib.sha256(exp_pr.encode("utf-8")).hexdigest():
                        errors.append(f"RECONSTRUCTED_PROMPT_SHA256_MISMATCH:{sid}")
                except Exception as exc:
                    errors.append(f"RECONSTRUCTED_REQUEST_ERROR:{sid}:{exc}")

    if set(budget_by_slot.keys()) != set(att_by_slot.keys()):
        errors.append("BUDGET_LEDGER_SLOT_SET_MISMATCH")
    if set(log_by_slot.keys()) != set(term_by_slot.keys()):
        errors.append("LOG_LEDGER_TERMINAL_MISMATCH")

    for sid in set(budget_by_slot.keys()) | set(att_by_slot.keys()) | set(log_by_slot.keys()):
        rids = [
            x.get("run_id")
            for x in (budget_by_slot.get(sid), att_by_slot.get(sid), term_by_slot.get(sid), log_by_slot.get(sid))
            if x is not None
        ]
        if len(set(rids)) > 1:
            errors.append(f"SLOT_RUN_ID_MISMATCH:{sid}:{rids}")

    unterminated = sorted(set(att_by_slot.keys()) - set(term_by_slot.keys()))
    if unterminated:
        errors.append(f"PENDING_RECOVERY:unterminated_slots={unterminated[:5]}")

    # WP-AU: If any terminal status mismatch was detected, halt immediately BEFORE round pass/fail evaluation
    if any(e.startswith("STAGE3A_TERMINAL_STATUS_MISMATCH") for e in errors):
        return {
            "ok": False,
            "errors": errors,
            "state": state,
            "budget_count": len(budget_rows),
            "log_by_slot": log_by_slot,
            "att_by_slot": att_by_slot,
            "logs_by_round": logs_by_round,
            "completed_round_ids": [],
            "partial_round_ids": [],
            "first_passing_round_id": None,
            "reconstructed_accepted_revision": None,
            "reconstructed_terminal_decision": "INTEGRITY_ERROR",
        }

    # WP-AR & WP-AW: Independently reconstruct completed_round_ids, full round summaries, and terminal_decision
    completed_round_ids: list[int] = []
    partial_round_ids: list[int] = []
    first_passing_round_id: int | None = None
    reconstructed_accepted_revision: str | None = None
    reconstructed_rounds_by_id: dict[int, dict[str, Any]] = {}

    for rid in sorted(logs_by_round.keys()):
        rrows = logs_by_round[rid]
        if len(rrows) == WORKS_PER_ROUND:
            completed_round_ids.append(rid)
            rev = rrows[0].get("revision", "")
            stim_bsha = rrows[0].get("stimulus_bundle_sha256", "")
            skel_rsha = rrows[0].get("skeleton_sha256", "")
            try:
                rrep = stage3a_gate_v5.evaluate_round_stage3a(
                    round_id=rid,
                    revision=rev,
                    works_records=rrows,
                    api_calls_used_before=(rid - 1) * WORKS_PER_ROUND,
                    expected_experiment_id=EXPERIMENT_ID,
                    expected_instance_id=inst_id,
                    require_raw_binding=True,
                )
                reconstructed_rounds_by_id[rid] = {
                    "round_id": rid,
                    "revision": rev,
                    "stimulus_bundle_sha256": stim_bsha,
                    "skeleton_sha256": skel_rsha,
                    "round_passed": rrep["round_passed"],
                    "works_pass_count": rrep["works_pass_count"],
                    "works_fail_count": rrep["works_fail_count"],
                    "works_invalid_count": rrep["works_invalid_count"],
                    "prototype_failures": rrep["prototype_failures"],
                    "api_calls_this_round": WORKS_PER_ROUND,
                    "cumulative_api_calls": rid * WORKS_PER_ROUND,
                }
                if rrep["round_passed"] and first_passing_round_id is None:
                    first_passing_round_id = rid
                    reconstructed_accepted_revision = rev
            except stage3a_gate_v5.GateS1GuardError as exc:
                errors.append(f"RECONSTRUCTED_ROUND_{rid}_INVALID:{exc}")
        elif len(rrows) > 0:
            partial_round_ids.append(rid)

    # WP-AV: Distinguish REVISION_REQUIRED, ROUND_PREPARED (0 reservations for active round), IN_PROGRESS, TERMINAL
    has_prepared_active = (
        state.get("active_round_id") is not None
        and state.get("active_round_id") not in completed_round_ids
        and state.get("active_round_id") not in partial_round_ids
    )
    if first_passing_round_id is not None:
        if any(rid > first_passing_round_id for rid in logs_by_round.keys()):
            errors.append(f"POST_PASS_SLOTS_EXIST:after_round_{first_passing_round_id}")
        reconstructed_terminal = "GATE_S1_PASS_READY_FOR_S2"
    elif MAX_ROUNDS in completed_round_ids or len(budget_rows) >= MAX_API_CALLS:
        reconstructed_terminal = "GATE_S1_HALT_MAX_ROUNDS_EXCEEDED"
    elif partial_round_ids:
        reconstructed_terminal = "IN_PROGRESS"
    elif has_prepared_active:
        reconstructed_terminal = "ROUND_PREPARED"
    elif completed_round_ids:
        reconstructed_terminal = "GATE_S1_REVISION_REQUIRED"
    else:
        reconstructed_terminal = "IN_PROGRESS"

    # Cross-check reconstructed truth against saved state
    if state.get("terminal_decision") != reconstructed_terminal:
        errors.append(
            f"STATE_TERMINAL_DECISION_MISMATCH:state={state.get('terminal_decision')!r}!=reconstructed={reconstructed_terminal!r}"
        )
    if state.get("accepted_round_id") != first_passing_round_id:
        errors.append(
            f"STATE_ACCEPTED_ROUND_ID_MISMATCH:state={state.get('accepted_round_id')!r}!=reconstructed={first_passing_round_id!r}"
        )
    if state.get("accepted_revision") != reconstructed_accepted_revision:
        errors.append(
            f"STATE_ACCEPTED_REVISION_MISMATCH:state={state.get('accepted_revision')!r}!=reconstructed={reconstructed_accepted_revision!r}"
        )
    state_completed: list[int] = []
    for r_entry in state.get("rounds", []):
        # WP-BC: Strict type validation BEFORE any value comparison or round_id extraction
        type_errs = stage3a_gate_v5.validate_round_history_entry_types(r_entry, require_shas=False)
        if type_errs:
            errors.extend(f"STATE_{e}" for e in type_errs)
            continue
        if r_entry.get("status") == "TERMINAL":
            state_completed.append(r_entry["round_id"])
    state_completed.sort()
    if state_completed != completed_round_ids:
        errors.append(
            f"STATE_COMPLETED_ROUNDS_MISMATCH:state={state_completed}!=reconstructed={completed_round_ids}"
        )
    # WP-AW & WP-BC: Full 11-field reconciliation with strict type checks for every completed round in state["rounds"]
    for r_entry in state.get("rounds", []):
        if isinstance(r_entry, dict) and type(r_entry.get("round_id")) is int and r_entry["round_id"] in reconstructed_rounds_by_id:
            rrid = r_entry["round_id"]
            rec_r = reconstructed_rounds_by_id[rrid]
            for fld in (
                "round_id",
                "revision",
                "stimulus_bundle_sha256",
                "skeleton_sha256",
                "round_passed",
                "works_pass_count",
                "works_fail_count",
                "works_invalid_count",
                "prototype_failures",
                "api_calls_this_round",
                "cumulative_api_calls",
            ):
                if fld == "skeleton_sha256" and not rec_r[fld]:
                    continue
                val_s = r_entry.get(fld)
                val_r = rec_r[fld]
                if type(val_s) is not type(val_r) or val_s != val_r:
                    errors.append(
                        f"STATE_ROUND_HISTORY_MISMATCH:round={rrid}:{fld}:state={val_s!r}!=reconstructed={val_r!r}"
                    )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "state": state,
        "budget_count": len(budget_rows),
        "log_by_slot": log_by_slot,
        "att_by_slot": att_by_slot,
        "logs_by_round": logs_by_round,
        "completed_round_ids": completed_round_ids,
        "partial_round_ids": partial_round_ids,
        "first_passing_round_id": first_passing_round_id,
        "reconstructed_accepted_revision": reconstructed_accepted_revision,
        "reconstructed_terminal_decision": reconstructed_terminal,
    }


def _clear_active_round_fields(state: dict[str, Any]) -> None:
    for f in ACTIVE_ROUND_FIELDS:
        state[f] = None


def _set_active_round_fields(
    state: dict[str, Any],
    round_id: int,
    revision: str,
    revision_reason: str,
    stimulus_bundle_sha256: str,
    skeleton_sha256: str,
    work_sha256_map: dict[str, str],
    gate_s0_bundle_sha256: str,
) -> None:
    state["active_round_id"] = round_id
    state["active_revision"] = revision
    state["active_revision_reason"] = revision_reason
    state["active_stimulus_bundle_sha256"] = stimulus_bundle_sha256
    state["active_skeleton_sha256"] = skeleton_sha256
    state["active_work_sha256_map"] = dict(work_sha256_map)
    state["active_gate_s0_bundle_sha256"] = gate_s0_bundle_sha256


def _verify_active_round_fields_match(
    state: dict[str, Any],
    round_id: int,
    revision: str,
    revision_reason: str,
    stimulus_bundle_sha256: str,
    skeleton_sha256: str,
    work_sha256_map: dict[str, str],
    gate_s0_bundle_sha256: str,
) -> list[str]:
    mismatches: list[str] = []
    expected_map = {
        "active_round_id": round_id,
        "active_revision": revision,
        "active_revision_reason": revision_reason,
        "active_stimulus_bundle_sha256": stimulus_bundle_sha256,
        "active_skeleton_sha256": skeleton_sha256,
        "active_work_sha256_map": work_sha256_map,
        "active_gate_s0_bundle_sha256": gate_s0_bundle_sha256,
    }
    for k, exp_val in expected_map.items():
        if state.get(k) != exp_val:
            mismatches.append(f"ACTIVE_ROUND_METADATA_MISMATCH:{k}")
    return mismatches


def run_stage3a_round(
    mode: str,
    round_id: int,
    revision: str,
    stimulus_lock_path: pathlib.Path,
    out_dir: pathlib.Path | None = None,
    resume: bool = False,
    revision_reason: str = "",
    expected_bundle_sha256: str = "",
    expected_stimulus_sha256: str = "",
    max_api_calls: int = MAX_API_CALLS,
    api_fn: Any = None,
    budget_checkpoint_path: pathlib.Path | None = None,
    skeleton_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Execute or resume a single Stage 3A audit round (max 3 rounds / 96 API total)."""
    if mode not in SUPPORTED_MODES:
        raise Stage3AGuardError(f"UNSUPPORTED_EXECUTION_MODE: {mode!r}")
    if type(round_id) is not int or round_id < 1 or round_id > MAX_ROUNDS:
        raise Stage3AApiCapExceededError(
            f"STAGE3A_ROUND_CAP_EXCEEDED: round_id={round_id!r} not in 1..{MAX_ROUNDS}"
        )
    if type(revision) is not str or not revision.strip():
        raise Stage3AGuardError("STAGE3A_INVALID_REVISION: revision must be non-empty non-whitespace str")
    if round_id > 1 and (type(revision_reason) is not str or not revision_reason.strip()):
        raise Stage3AGuardError(
            f"STAGE3A_MISSING_REVISION_REASON: round {round_id} requires non-empty revision_reason"
        )
    if max_api_calls > MAX_API_CALLS or max_api_calls < 0:
        raise Stage3AApiCapExceededError(
            f"STAGE3A_API_CAP_EXCEEDED: requested {max_api_calls} > hard cap {MAX_API_CALLS}"
        )
    if mode == "run" and api_fn is not None:
        raise Stage3AGuardError("MOCK_API_FORBIDDEN_IN_PRODUCTION_RUN")
    if mode == "mock-run" and api_fn is None:
        raise Stage3AGuardError("MOCK_API_FN_REQUIRED: mode='mock-run' requires api_fn")
    if mode == "run" and out_dir is None:
        raise Stage3AGuardError("OUT_DIR_REQUIRED: --out-dir is mandatory for --mode run")

    temp_ctx = None
    if out_dir is None:
        temp_ctx = tempfile.TemporaryDirectory(prefix="phase2_v5_stage3a_")
        out_dir = pathlib.Path(temp_ctx.name)

    try:
        bundle_sha = expected_bundle_sha256.strip().lower()
        snapshot: dict[str, bytes] | None = None
        if mode == "run":
            if not bundle_sha:
                raise Stage3AGuardError("EXPECTED_BUNDLE_SHA256_REQUIRED for --mode run")
            ok_snap, _, snapshot, snap_errs = verify_phase2_lock_v5_s0.load_verified_snapshot(bundle_sha)
            if not ok_snap:
                raise Stage3AGuardError(f"BUNDLE_VERIFICATION_FAILED: {'; '.join(snap_errs)}")
        else:
            if not bundle_sha and verify_phase2_lock_v5_s0.MANIFEST_PATH.is_file():
                bundle_sha = json.loads(
                    verify_phase2_lock_v5_s0.MANIFEST_PATH.read_text(encoding="utf-8")
                ).get("bundle_sha256", "DRYRUN_UNSEALED")

        protos, atoms, tpl_3a = _load_stage3a_assets(snapshot)
        ok_stim, stim_doc, works_by_key, stim_errs = stimulus_builder_v5.load_and_verify_stimulus_lock_file(
            lock_path=stimulus_lock_path,
            expected_bundle_sha256=expected_stimulus_sha256.strip().lower(),
            skeleton_path=skeleton_path,
            expected_prototypes_v3=protos,
        )
        if not ok_stim:
            raise Stage3AGuardError(f"STIMULUS_LOCK_SHA256_MISMATCH: {'; '.join(stim_errs)}")
        stim_sha = stim_doc["bundle_sha256"]
        skel_sha = stim_doc["skeleton_sha256"]
        work_sha_map = stim_doc["work_sha256_map"]

        sub_map = {
            "dry-run": ("stage3a_dry_run", True, "MOCK_DRY_RUN"),
            "mock-run": ("stage3a_mock_run", True, "INJECTED_TEST_API"),
            "run": ("stage3a_production", False, "LIVE_GEMINI_API"),
        }
        sub, is_mock, resp_origin = sub_map[mode]
        stage_dir = out_dir / sub
        state_path = default_state_path(stage_dir)
        log_path = stage_dir / "stage3a_log.jsonl"
        ledger_path = stage_dir / "stage3a_attempt_ledger.jsonl"
        budget_path = (
            budget_checkpoint_path
            if budget_checkpoint_path is not None
            else default_budget_checkpoint_path(stage_dir)
        )
        lock_path = stage_dir / "run.lock"
        budget_lock_path = pathlib.Path(str(budget_path.resolve()) + ".lock")

        _acquire_lock(lock_path, "CONCURRENT_RUN_LOCKED")
        budget_lock_acquired = False
        budget_fd: int | None = None
        os_lock_acquired = False
        created_fresh_budget = False
        reservations_written_this_run = 0
        try:
            _acquire_lock(budget_lock_path, "CONCURRENT_BUDGET_CHECKPOINT_LOCKED")
            budget_lock_acquired = True

            external_budget_specified = budget_checkpoint_path is not None
            if external_budget_specified and (not resume) and budget_path.is_file():
                raise Stage3AGuardError(
                    "EXISTING_BUDGET_CHECKPOINT_PROTECTED: explicit --budget-checkpoint-path already exists with resume=False"
                )

            has_any_store = (
                state_path.is_file() or log_path.is_file() or ledger_path.is_file() or budget_path.is_file()
            )
            if state_path.is_file() and not resume:
                prev_state = json.loads(state_path.read_text(encoding="utf-8"))
                prev_term = prev_state.get("terminal_decision", "")
                if prev_term == "GATE_S1_PASS_READY_FOR_S2":
                    raise Stage3AGuardError(
                        "POST_PASS_ADDITIONAL_ROUND_FORBIDDEN: series already reached GATE_S1_PASS_READY_FOR_S2"
                    )
                if prev_term == "GATE_S1_HALT_MAX_ROUNDS_EXCEEDED":
                    raise Stage3AGuardError(
                        "HALTED_SERIES_RESTART_FORBIDDEN: series already halted at GATE_S1_HALT_MAX_ROUNDS_EXCEEDED"
                    )
                raise Stage3AGuardError(
                    "EXISTING_STAGE3A_SERIES_PROTECTED: pass --resume to continue existing series"
                )

            if (not resume) and has_any_store:
                raise Stage3AGuardError(
                    "EXISTING_STAGE3A_STORE_PROTECTED: history omission restart forbidden; pass --resume or use a new --out-dir"
                )
            if resume and not has_any_store:
                raise Stage3AGuardError(
                    "RESUME_SOURCE_NOT_FOUND: no existing Stage 3A dev store found for --resume"
                )

            budget_path.parent.mkdir(parents=True, exist_ok=True)
            existed_before = budget_path.exists()
            open_flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
            budget_fd = os.open(str(budget_path), open_flags, 0o600)
            created_fresh_budget = not existed_before
            _os_lock_fd_nonblocking(budget_fd, budget_path)
            os_lock_acquired = True

            budget_identity = _verify_budget_fd_identity(budget_fd, budget_path)
            _verify_path_matches_identity(
                budget_path, budget_identity, "BUDGET_CHECKPOINT_LOCK_TARGET_MISMATCH"
            )

            run_id = f"RUN_{uuid.uuid4().hex[:12].upper()}"
            work_keys = [
                f"{pid}__{cond}"
                for pid in stage3a_gate_v5.EXPECTED_PROTOTYPES
                for cond in stage3a_gate_v5.CONDITIONS
            ]

            log_by_slot: dict[str, dict[str, Any]] = {}
            total_attempts = 0

            if resume:
                # WP-AP: Check active incomplete round metadata BEFORE store reconstruction/send
                if state_path.is_file():
                    pre_state = json.loads(state_path.read_text(encoding="utf-8"))
                    if pre_state.get("active_round_id") is not None:
                        pre_mismatches = _verify_active_round_fields_match(
                            state=pre_state,
                            round_id=round_id,
                            revision=revision,
                            revision_reason=revision_reason,
                            stimulus_bundle_sha256=stim_sha,
                            skeleton_sha256=skel_sha,
                            work_sha256_map=work_sha_map,
                            gate_s0_bundle_sha256=bundle_sha,
                        )
                        if pre_mismatches:
                            raise Stage3AGuardError("; ".join(pre_mismatches))

                # WP-AQ & WP-AR: Independently reconstruct and cross-check store BEFORE any send
                vstore = _reconstruct_and_validate_stage3a_store(
                    state_path=state_path,
                    log_path=log_path,
                    ledger_path=ledger_path,
                    budget_fd=budget_fd,
                    budget_path=budget_path,
                    expected_mode=mode,
                    current_round_id=round_id,
                    current_works_by_key=works_by_key,
                    protos=protos,
                    atoms=atoms,
                    tpl_3a=tpl_3a,
                )
                if not vstore["ok"]:
                    raise Stage3AGuardError(f"RESUME_INTEGRITY_ERROR: {'; '.join(vstore['errors'])}")

                # WP-AR: Enforce reconstructed terminal state (never trust state alone!)
                rec_term = vstore["reconstructed_terminal_decision"]
                if rec_term == "GATE_S1_PASS_READY_FOR_S2":
                    raise Stage3AGuardError(
                        "POST_PASS_ADDITIONAL_ROUND_FORBIDDEN: reconstructed history already passed"
                    )
                if rec_term == "GATE_S1_HALT_MAX_ROUNDS_EXCEEDED":
                    raise Stage3AGuardError(
                        "HALTED_SERIES_RESTART_FORBIDDEN: reconstructed history already halted at round 3"
                    )

                state = vstore["state"]
                experiment_instance_id = state["experiment_instance_id"]
                log_by_slot = vstore["log_by_slot"]
                total_attempts = vstore["budget_count"]
                completed_rids = set(vstore["completed_round_ids"])
                partial_rids = vstore["partial_round_ids"]

                for prior_rid in range(1, round_id):
                    if prior_rid not in completed_rids:
                        raise Stage3AGuardError(
                            f"PRIOR_ROUND_NOT_TERMINAL: cannot start round {round_id} before round {prior_rid} completes"
                        )
                if round_id in completed_rids:
                    raise Stage3AGuardError(
                        f"ROUND_ALREADY_TERMINAL: round {round_id} already finished"
                    )

                # WP-AP: If resuming an incomplete round (active_round_id set or partial rows exist),
                # strictly verify ALL 7 pre-send locked fields BEFORE modifying state or sending!
                if state.get("active_round_id") is not None or round_id in partial_rids:
                    mismatches = _verify_active_round_fields_match(
                        state=state,
                        round_id=round_id,
                        revision=revision,
                        revision_reason=revision_reason,
                        stimulus_bundle_sha256=stim_sha,
                        skeleton_sha256=skel_sha,
                        work_sha256_map=work_sha_map,
                        gate_s0_bundle_sha256=bundle_sha,
                    )
                    if mismatches:
                        raise Stage3AGuardError("; ".join(mismatches))
                    # Also verify every existing log row of this partial round matches revision & stim_sha & work_sha
                    for existing_r in vstore["logs_by_round"].get(round_id, []):
                        ewk = existing_r["work_key"]
                        if (
                            existing_r.get("revision") != revision
                            or existing_r.get("stimulus_bundle_sha256") != stim_sha
                            or existing_r.get("work_sha256") != work_sha_map[ewk]
                        ):
                            raise Stage3AGuardError(
                                f"ACTIVE_ROUND_LOG_MISMATCH:{ewk}:existing log does not match resume stimulus/revision"
                            )
                else:
                    # WP-AV: Check budget cap BEFORE mutating state to ROUND_PREPARED so 0-reservation cap halts cleanly
                    if total_attempts >= max_api_calls or total_attempts >= MAX_API_CALLS:
                        raise Stage3AApiCapExceededError(
                            f"STAGE3A_API_CAP_EXCEEDED: hard cap {min(max_api_calls, MAX_API_CALLS)} reached before round {round_id}"
                        )
                    # Starting a brand-new round (e.g. round 2 or 3 after prior round completed):
                    # WP-AP lock all 7 active-round fields BEFORE first reservation/send
                    _set_active_round_fields(
                        state=state,
                        round_id=round_id,
                        revision=revision,
                        revision_reason=revision_reason,
                        stimulus_bundle_sha256=stim_sha,
                        skeleton_sha256=skel_sha,
                        work_sha256_map=work_sha_map,
                        gate_s0_bundle_sha256=bundle_sha,
                    )
                    state["terminal_decision"] = "ROUND_PREPARED"

                reg_runs = list(state.get("registered_run_ids", []))
                reg_runs.append(run_id)
                state["registered_run_ids"] = reg_runs
                _write_json_flush(state_path, state)
            else:
                if round_id != 1:
                    raise Stage3AGuardError(
                        f"PRIOR_ROUND_NOT_TERMINAL: fresh series must start at round 1, got {round_id}"
                    )
                experiment_instance_id = f"INST_{secrets.token_hex(8).upper()}"
                state = {
                    "experiment_id": EXPERIMENT_ID,
                    "experiment_instance_id": experiment_instance_id,
                    "execution_mode": mode,
                    "bundle_sha256": bundle_sha,
                    "registered_run_ids": [run_id],
                    "terminal_decision": "ROUND_PREPARED",
                    "accepted_round_id": None,
                    "accepted_revision": None,
                    "rounds": [],
                }
                # WP-AP & WP-BA: Lock all 7 active-round fields as ROUND_PREPARED BEFORE the very first reservation/send
                _set_active_round_fields(
                    state=state,
                    round_id=round_id,
                    revision=revision,
                    revision_reason=revision_reason,
                    stimulus_bundle_sha256=stim_sha,
                    skeleton_sha256=skel_sha,
                    work_sha256_map=work_sha_map,
                    gate_s0_bundle_sha256=bundle_sha,
                )
                _write_json_flush(state_path, state)

            api_calls_made_this_run = 0
            anon_map = payload_sanitizer.issue_stage_anonymous_ids(work_keys)
            ordered_wks = build_round_interleaved_order(work_keys, round_id)

            for wk in ordered_wks:
                sid = f"stage3a::r{round_id}::{wk}"
                if sid in log_by_slot:
                    continue
                if total_attempts >= max_api_calls or total_attempts >= MAX_API_CALLS:
                    raise Stage3AApiCapExceededError(
                        f"STAGE3A_API_CAP_EXCEEDED: hard cap {min(max_api_calls, MAX_API_CALLS)} reached at {sid}"
                    )

                pid, cond = wk.split("__")
                work = works_by_key[wk]
                req_anon = anon_map[wk]
                payload, prompt_text = build_stage3a_request_materials(
                    req_anon, work, protos[pid], atoms[pid], tpl_3a
                )
                exp_payload, exp_prompt = build_stage3a_request_materials(
                    req_anon, work, protos[pid], atoms[pid], tpl_3a
                )
                payload_sha = _sha256_json(payload)
                prompt_sha = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
                if payload != exp_payload or prompt_text != exp_prompt:
                    raise Stage3APreSendIntegrityError(f"PRE_SEND_MISMATCH:{sid}")

                meta_stamp = {
                    "experiment_id": EXPERIMENT_ID,
                    "experiment_instance_id": experiment_instance_id,
                    "execution_mode": mode,
                    "is_mock": is_mock,
                    "response_origin": resp_origin,
                    "bundle_sha256": bundle_sha,
                    "stimulus_bundle_sha256": stim_sha,
                    "skeleton_sha256": skel_sha,
                    "work_sha256": work_sha_map[wk],
                    "round_id": round_id,
                    "revision": revision,
                    "run_id": run_id,
                }
                req_stamp = {
                    "slot_id": sid,
                    "stage": "stage3a",
                    "work_key": wk,
                    "prototype_id": pid,
                    "condition_id": cond,
                    "model_requested": AUDIT_MODEL,
                    "expected_anonymous_id": req_anon,
                    "payload_sha256": payload_sha,
                    "prompt_sha256": prompt_sha,
                }

                budget_identity = _append_budget_reservation_on_fd(
                    budget_fd,
                    budget_path,
                    {
                        "experiment_id": EXPERIMENT_ID,
                        "experiment_instance_id": experiment_instance_id,
                        "reservation_seq": total_attempts + 1,
                        "slot_id": sid,
                        "round_id": round_id,
                        "revision": revision,
                        "stimulus_bundle_sha256": stim_sha,
                        "work_sha256": work_sha_map[wk],
                        "run_id": run_id,
                    },
                    expected_identity=budget_identity,
                )
                if state.get("terminal_decision") == "ROUND_PREPARED":
                    state["terminal_decision"] = "IN_PROGRESS"
                    _write_json_flush(state_path, state)
                reservations_written_this_run += 1
                _append_jsonl_flush(ledger_path, {**meta_stamp, **req_stamp, "status": "ATTEMPTED"})
                total_attempts += 1
                api_calls_made_this_run += 1

                slot_status = "COMPLETED"
                raw_text = ""
                parsed = None
                parse_error = ""
                model_ver = AUDIT_MODEL
                finish_reason = "UNKNOWN"
                try:
                    if mode == "dry-run":
                        resp = (
                            api_fn(
                                "stage3a",
                                AUDIT_MODEL,
                                payload,
                                {"work_key": wk, "prototype_id": pid, "condition_id": cond, "round_id": round_id},
                            )
                            if api_fn is not None
                            else mock_stage3a_api_call(
                                AUDIT_MODEL, payload, {"work_key": wk, "prototype_id": pid, "condition_id": cond}
                            )
                        )
                    elif mode == "mock-run":
                        resp = api_fn(
                            "stage3a",
                            AUDIT_MODEL,
                            payload,
                            {"work_key": wk, "prototype_id": pid, "condition_id": cond, "round_id": round_id},
                        )
                    else:
                        resp = live_stage3a_api_call(AUDIT_MODEL, prompt_text)

                    raw_text = str(resp.get("raw_text", ""))
                    parsed = resp.get("parsed")
                    parse_error = str(resp.get("parse_error", ""))
                    model_ver = str(resp.get("model_version", AUDIT_MODEL))
                    finish_reason = normalize_finish_reason(resp.get("finish_reason", "UNKNOWN"))
                    slot_status, parse_error, parsed = stage3a_gate_v5.classify_stage3a_terminal_outcome(
                        raw_text=raw_text,
                        parsed=parsed,
                        parse_error=parse_error,
                        finish_reason=finish_reason,
                        expected_anonymous_id=req_anon,
                        puzzle_text=work.get("puzzle", ""),
                        max_high_info_count=1,
                    )
                except Exception as exc:
                    slot_status, parse_error, parsed = stage3a_gate_v5.classify_stage3a_terminal_outcome(
                        raw_text=raw_text,
                        parsed=None,
                        parse_error="",
                        finish_reason=finish_reason,
                        expected_anonymous_id=req_anon,
                        puzzle_text=work.get("puzzle", ""),
                        max_high_info_count=1,
                        transport_error=exc,
                    )

                parsed_store = parsed if slot_status == "COMPLETED" else None
                raw_resp_sha = (
                    hashlib.sha256(raw_text.encode("utf-8")).hexdigest() if raw_text else None
                )
                parsed_resp_sha = (
                    stage3a_gate_v5.sha256_canonical_json(parsed_store)
                    if parsed_store is not None
                    else None
                )

                _append_jsonl_flush(
                    ledger_path,
                    {
                        **meta_stamp,
                        **req_stamp,
                        "raw_response_sha256": raw_resp_sha,
                        "parsed_response_sha256": parsed_resp_sha,
                        "status": slot_status,
                    },
                )
                rec = {
                    **meta_stamp,
                    **req_stamp,
                    "model_version": model_ver,
                    "slot_status": slot_status,
                    "terminal_status": slot_status,
                    "finish_reason": finish_reason,
                    "parse_error": parse_error,
                    "raw_response": raw_text,
                    "raw_response_sha256": raw_resp_sha,
                    "parsed_response_sha256": parsed_resp_sha,
                    "stage3a_record": parsed_store,
                }
                _append_jsonl_flush(log_path, rec)
                log_by_slot[sid] = rec

            # Evaluate completed round via stage3a_gate_v5 with strict 11-field provenance + raw/parsed binding
            round_wrappers = [log_by_slot[f"stage3a::r{round_id}::{wk}"] for wk in work_keys]
            puzzles_by_key = {wk: works_by_key[wk]["puzzle"] for wk in work_keys}
            round_rep = stage3a_gate_v5.evaluate_round_stage3a(
                round_id=round_id,
                revision=revision,
                works_records=round_wrappers,
                api_calls_used_before=total_attempts - len(round_wrappers),
                puzzles_by_key=puzzles_by_key,
                expected_experiment_id=EXPERIMENT_ID,
                expected_instance_id=experiment_instance_id,
                expected_stimulus_bundle_sha256=stim_sha,
                expected_work_sha256_map=work_sha_map,
                require_raw_binding=True,
            )

            rounds_list = [r for r in state.get("rounds", []) if r.get("round_id") != round_id]
            rounds_list.append(
                {
                    "round_id": round_id,
                    "revision": revision,
                    "revision_reason": revision_reason,
                    "stimulus_bundle_sha256": stim_sha,
                    "skeleton_sha256": skel_sha,
                    "status": "TERMINAL",
                    "round_passed": round_rep["round_passed"],
                    "works_pass_count": round_rep["works_pass_count"],
                    "works_fail_count": round_rep["works_fail_count"],
                    "works_invalid_count": round_rep["works_invalid_count"],
                    "prototype_failures": round_rep["prototype_failures"],
                    "api_calls_this_round": WORKS_PER_ROUND,
                    "cumulative_api_calls": total_attempts,
                }
            )
            rounds_list.sort(key=lambda r: r["round_id"])
            state["rounds"] = rounds_list
            _clear_active_round_fields(state)

            if round_rep["round_passed"]:
                state["terminal_decision"] = "GATE_S1_PASS_READY_FOR_S2"
                state["accepted_round_id"] = round_id
                state["accepted_revision"] = revision
            elif round_id >= MAX_ROUNDS:
                state["terminal_decision"] = "GATE_S1_HALT_MAX_ROUNDS_EXCEEDED"
            else:
                state["terminal_decision"] = "GATE_S1_REVISION_REQUIRED"

            _write_json_flush(state_path, state)

            evidence_doc = {
                "schema_version": "JCREATIVE_02_PHASE2C_V5_3_STAGE3A_EVIDENCE",
                "experiment_id": EXPERIMENT_ID,
                "experiment_instance_id": experiment_instance_id,
                "round_id": round_id,
                "revision": revision,
                "stimulus_bundle_sha256": stim_sha,
                "work_sha256_map": work_sha_map,
                "round_report": round_rep,
                "works_records": round_wrappers,
            }
            evidence_path = stage_dir / f"stage3a_evidence_r{round_id}.json"
            evidence_sha = _write_json_flush(evidence_path, evidence_doc)

            history_doc = {
                "schema_version": "JCREATIVE_02_PHASE2C_V5_3_REVISION_HISTORY",
                "experiment_id": EXPERIMENT_ID,
                "experiment_instance_id": experiment_instance_id,
                "terminal_decision": state["terminal_decision"],
                "accepted_round_id": state["accepted_round_id"],
                "accepted_revision": state["accepted_revision"],
                "rounds": rounds_list,
            }
            history_path = stage_dir / "revision_history.json"
            history_sha = _write_json_flush(history_path, history_doc)

            return {
                "experiment_id": EXPERIMENT_ID,
                "experiment_instance_id": experiment_instance_id,
                "mode": mode,
                "round_id": round_id,
                "revision": revision,
                "decision": state["terminal_decision"],
                "round_passed": round_rep["round_passed"],
                "api_calls_made_this_run": api_calls_made_this_run,
                "total_attempted_slots": total_attempts,
                "stage3a_api_cap": MAX_API_CALLS,
                "works_pass_count": round_rep["works_pass_count"],
                "works_fail_count": round_rep["works_fail_count"],
                "works_invalid_count": round_rep["works_invalid_count"],
                "prototype_failures": round_rep["prototype_failures"],
                "stage3a_evidence_path": str(evidence_path),
                "stage3a_evidence_sha256": evidence_sha,
                "revision_history_path": str(history_path),
                "revision_history_sha256": history_sha,
            }
        finally:
            if budget_fd is not None:
                if os_lock_acquired:
                    _os_unlock_fd(budget_fd)
                try:
                    os.close(budget_fd)
                except Exception:
                    pass
                if created_fresh_budget and reservations_written_this_run == 0:
                    try:
                        if budget_path.is_file() and budget_path.stat().st_size == 0:
                            budget_path.unlink()
                    except Exception:
                        pass
            if budget_lock_acquired:
                _release_lock(budget_lock_path)
            _release_lock(lock_path)
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JCREATIVE_02 Phase 2c V5.3 Stage 3A 96-API dev runner")
    parser.add_argument("--mode", choices=["dry-run", "mock-run", "run"], default="dry-run")
    parser.add_argument("--round-id", type=int, required=True, help="Round ID (1..3)")
    parser.add_argument("--revision", type=str, required=True, help="Revision tag (e.g. rev_1)")
    parser.add_argument("--revision-reason", type=str, default="", help="Required for round_id >= 2")
    parser.add_argument("--stimulus-lock-path", type=str, required=True, help="Locked 32-work stimulus JSON")
    parser.add_argument("--expected-stimulus-sha256", type=str, default="")
    parser.add_argument("--skeleton-path", type=str, default="")
    parser.add_argument("--out-dir", type=str, default="")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--expected-bundle-sha256", type=str, default="")
    parser.add_argument("--budget-checkpoint-path", type=str, default="")
    args = parser.parse_args(argv)

    try:
        res = run_stage3a_round(
            mode=args.mode,
            round_id=args.round_id,
            revision=args.revision,
            stimulus_lock_path=pathlib.Path(args.stimulus_lock_path),
            out_dir=pathlib.Path(args.out_dir) if args.out_dir else None,
            resume=args.resume,
            revision_reason=args.revision_reason,
            expected_bundle_sha256=args.expected_bundle_sha256,
            expected_stimulus_sha256=args.expected_stimulus_sha256,
            budget_checkpoint_path=pathlib.Path(args.budget_checkpoint_path) if args.budget_checkpoint_path else None,
            skeleton_path=pathlib.Path(args.skeleton_path) if args.skeleton_path else None,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    except (Stage3AGuardError, Stage3AApiCapExceededError, Stage3APreSendIntegrityError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
