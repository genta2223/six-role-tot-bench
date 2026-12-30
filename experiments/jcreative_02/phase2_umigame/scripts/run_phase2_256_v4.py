#!/usr/bin/env python3
"""Production 256-API runner for JCREATIVE_02 Phase 2 V4.1 (Budget Mode A: 0 regen).

Strict V4.1 guarantees (WP-P..WP-X):
  - Full inheritance of V3.9 Gate B GO safety layer (single-FD OS exclusive lock, st_nlink==1,
    non-destructive external budget guard, experiment_instance_id, 4-way run_id match,
    pre-send expected payload/prompt reconstruction, inter-stage terminal completion barrier).
  - Isolated experiment_id (JCREATIVE_02_PHASE2_UMIGAME_V4_1), rejecting V3.9/V4.0 store mixing.
  - WP-U explicit public_fact_scope_v4_1.json separation (no world_state.facts auto-approval).
  - WP-V deterministic info-manipulation consistency (HIGH/LOW bounds, bool rejection, LOW count==0 & absent==True).
  - WP-X explicit missing-population disclosure on initial length diagnostics.
    (length == new_factual_details_count, allowed category, exact substring span in puzzle).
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
import subprocess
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

import k_classifier_v3  # noqa: E402
import payload_sanitizer_v4 as payload_sanitizer_v3  # noqa: E402
import stats_analyzer_v3  # noqa: E402
import verify_phase2_lock_v4 as verify_phase2_lock_v3  # noqa: E402
import work_lock_gate_v4 as work_lock_gate_v3  # noqa: E402

EXPERIMENT_ID = "JCREATIVE_02_PHASE2_UMIGAME_V4_1"
MAX_API_CALLS = 256
INTERLEAVE_SEED = 20261230
SUPPORTED_MODES = {"dry-run", "mock-run", "run", "analyze"}
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
INSTANCE_ID_RE = re.compile(r"^INST_[0-9A-F]{16}$")
RUN_ID_RE = re.compile(r"^RUN_[0-9A-F]{12}$")
FORMAL_STAGE_ORDER = (
    "stage1",
    "stage3a",
    "stage2a",
    "stage2b",
    "stage3b",
    "stage4a",
    "stage4b",
)
STAGE_RANK = {st: i for i, st in enumerate(FORMAL_STAGE_ORDER)}
CONDITIONS = [
    "C00_I_HIGH_D_OFF",
    "C01_I_HIGH_D_ON",
    "C10_I_LOW_D_OFF",
    "C11_I_LOW_D_ON",
]

VALID_STAGES = {
    "stage1",
    "stage3a",
    "stage2a",
    "stage2b",
    "stage3b",
    "stage4a",
    "stage4b",
}

TERMINAL_STATUSES = {"COMPLETED", "INVALID", "UNKNOWN"}
LEDGER_STATUSES = {"ATTEMPTED"} | TERMINAL_STATUSES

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


class TechnicalHaltError(RuntimeError):
    """Raised on pre-send local SDK/config failure to halt as HALTED_TECHNICAL (0 ATTEMPTED)."""


class PreSendIntegrityError(RuntimeError):
    """Raised before budget reservation / ATTEMPTED / SDK send on request reconstruction mismatch."""


def default_instance_path(log_path: pathlib.Path) -> pathlib.Path:
    return log_path.parent / "experiment_instance.json"


def default_budget_checkpoint_path(log_path: pathlib.Path) -> pathlib.Path:
    return log_path.parent.parent / "budget_guard" / f"{log_path.parent.name}_budget_reservation_ledger.jsonl"


def _write_json_flush(path: pathlib.Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        f.write((json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())


def _verify_budget_fd_identity(
    fd: int,
    budget_path: pathlib.Path,
    expected_identity: tuple[int, int] | None = None,
) -> tuple[int, int]:
    """Verify open FD is a regular file with st_nlink == 1 and stable (st_dev, st_ino) (WP-L)."""
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        raise RunnerGuardError(f"BUDGET_CHECKPOINT_NOT_REGULAR_FILE: {budget_path}")
    if st.st_nlink != 1:
        raise RunnerGuardError(
            f"BUDGET_CHECKPOINT_MULTIPLE_HARDLINKS: st_nlink={st.st_nlink} for {budget_path}"
        )
    ident = (int(st.st_dev), int(st.st_ino))
    if expected_identity is not None and ident != expected_identity:
        raise RunnerGuardError(
            f"BUDGET_CHECKPOINT_IDENTITY_CHANGED: {ident} != {expected_identity} for {budget_path}"
        )
    return ident


def _verify_budget_file_identity(
    budget_path: pathlib.Path,
    expected_identity: tuple[int, int] | None = None,
) -> tuple[int, int]:
    """Open budget_path and verify regular file + single hardlink + identity via fstat(fd) (WP-L)."""
    fd = os.open(str(budget_path), os.O_RDONLY)
    try:
        return _verify_budget_fd_identity(fd, budget_path, expected_identity)
    finally:
        os.close(fd)


def _os_lock_fd_nonblocking(fd: int, budget_path: pathlib.Path) -> None:
    """Acquire non-blocking OS-level exclusive lock on the open budget_fd entity (WP-O)."""
    if fcntl is not None:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError as exc:
            raise RunnerGuardError(
                f"CONCURRENT_BUDGET_CHECKPOINT_LOCKED: OS flock busy on {budget_path}"
            ) from exc
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, getattr(errno, "EWOULDBLOCK", errno.EAGAIN)):
                raise RunnerGuardError(
                    f"CONCURRENT_BUDGET_CHECKPOINT_LOCKED: OS flock busy on {budget_path}"
                ) from exc
            raise RunnerGuardError(
                f"BUDGET_CHECKPOINT_LOCK_UNSUPPORTED: OS flock failed ({exc}) on {budget_path}"
            ) from exc
    if msvcrt is not None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except (BlockingIOError, PermissionError) as exc:
            raise RunnerGuardError(
                f"CONCURRENT_BUDGET_CHECKPOINT_LOCKED: OS msvcrt lock busy on {budget_path}"
            ) from exc
        except OSError as exc:
            if exc.errno in (
                errno.EACCES,
                errno.EAGAIN,
                getattr(errno, "EDEADLK", -1),
                getattr(errno, "EWOULDBLOCK", -1),
            ):
                raise RunnerGuardError(
                    f"CONCURRENT_BUDGET_CHECKPOINT_LOCKED: OS msvcrt lock busy on {budget_path}"
                ) from exc
            raise RunnerGuardError(
                f"BUDGET_CHECKPOINT_LOCK_UNSUPPORTED: OS msvcrt lock failed ({exc}) on {budget_path}"
            ) from exc
    raise RunnerGuardError(
        f"BUDGET_CHECKPOINT_LOCK_UNSUPPORTED: no OS file lock backend available for {budget_path}"
    )


def _os_unlock_fd(fd: int) -> None:
    """Release OS-level exclusive lock held on budget_fd (best-effort in finally)."""
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_UN)
        elif msvcrt is not None:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    except Exception:
        pass


def _read_jsonl_from_fd(fd: int) -> list[dict[str, Any]]:
    """Read entire JSONL content directly from the held, locked file descriptor (WP-O)."""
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


def _verify_path_matches_identity(
    budget_path: pathlib.Path,
    expected_identity: tuple[int, int],
    error_code: str = "BUDGET_CHECKPOINT_IDENTITY_CHANGED",
) -> None:
    try:
        pst = os.stat(str(budget_path))
    except OSError as exc:
        raise RunnerGuardError(f"{error_code}: stat failed on {budget_path}: {exc}") from exc
    path_ident = (int(pst.st_dev), int(pst.st_ino))
    if path_ident != expected_identity:
        raise RunnerGuardError(
            f"{error_code}: path {path_ident} != fd {expected_identity} for {budget_path}"
        )


def _append_budget_reservation_on_fd(
    fd: int,
    budget_path: pathlib.Path,
    record: dict[str, Any],
    expected_identity: tuple[int, int],
) -> tuple[int, int]:
    """Verify held FD identity, st_nlink == 1, and path match BEFORE appending directly to fd (WP-O)."""
    ident = _verify_budget_fd_identity(fd, budget_path, expected_identity)
    _verify_path_matches_identity(budget_path, ident, "BUDGET_CHECKPOINT_IDENTITY_CHANGED")
    data = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
    os.lseek(fd, 0, os.SEEK_END)
    written = 0
    while written < len(data):
        n = os.write(fd, data[written:])
        if n <= 0:
            raise RunnerGuardError(f"BUDGET_CHECKPOINT_WRITE_FAILED: {budget_path}")
        written += n
    os.fsync(fd)
    return ident


def _append_budget_reservation_checked(
    budget_path: pathlib.Path,
    record: dict[str, Any],
    expected_identity: tuple[int, int] | None = None,
) -> tuple[int, int]:
    """Verify FD identity & st_nlink == 1 BEFORE writing any byte to budget checkpoint (WP-L)."""
    budget_path.parent.mkdir(parents=True, exist_ok=True)
    with budget_path.open("ab") as f:
        fd = f.fileno()
        ident = _verify_budget_fd_identity(fd, budget_path, expected_identity)
        f.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
        f.flush()
        os.fsync(fd)
        return ident


def _sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def normalize_finish_reason(raw_reason: Any) -> str:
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
    if distribution_id.strip():
        return f"dist:{distribution_id.strip()}"
    if commit_sha and commit_sha != "NO_GIT_WORKTREE":
        return f"git:{commit_sha}"
    if bundle_sha:
        return f"bundle:{bundle_sha}"
    raise RunnerGuardError(
        "PROVENANCE_ID_REQUIRED: neither git commit, distribution_id, nor bundle_sha256 available"
    )


def build_interleaved_order(keys: list[str], stage_tag: str, seed: int = INTERLEAVE_SEED) -> list[str]:
    digest = hashlib.sha256(f"{seed}:{stage_tag}".encode("utf-8")).hexdigest()
    stage_seed = int(digest[:16], 16)
    ordered = list(sorted(keys))
    rng = random.Random(stage_seed)
    rng.shuffle(ordered)
    return ordered


def build_formal_slot_registry(
    protos: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Deterministically build the exact 256 formal slot registry (V3.2-B-02)."""
    registry: dict[str, dict[str, Any]] = {}
    work_keys = [f"{pid}__{cond}" for pid in sorted(protos.keys()) for cond in CONDITIONS]
    stage_models = [
        ("stage1", "gemini-3.5-flash"),
        ("stage3a", "gemini-4-helium"),
        ("stage2a", "gemini-3.5-flash"),
        ("stage2b", "gemini-4-helium"),
        ("stage4a", "gemini-4-helium"),
        ("stage4b", "gemini-4-helium"),
    ]
    for wk in work_keys:
        pid, cond = wk.split("__")
        for st, mdl in stage_models:
            sid = f"{st}::{wk}"
            registry[sid] = {
                "slot_id": sid,
                "stage": st,
                "work_key": wk,
                "prototype_id": pid,
                "condition_id": cond,
                "model_requested": mdl,
                "solver_parent": None,
            }
        for solver in ("stage2a", "stage2b"):
            sid = f"stage3b::{solver}::{wk}"
            registry[sid] = {
                "slot_id": sid,
                "stage": "stage3b",
                "work_key": wk,
                "prototype_id": pid,
                "condition_id": cond,
                "model_requested": "gemini-4-helium",
                "solver_parent": f"{solver}::{wk}",
            }
    return registry


def compute_schedule_sha256(
    work_keys: list[str],
    stage3b_keys_override: list[str] | None = None,
) -> str:
    """Compute canonical registered schedule hash across ALL 7 stages including stage3b."""
    s3b_keys = (
        list(stage3b_keys_override)
        if stage3b_keys_override is not None
        else [f"{solver}::{wk}" for solver in ("stage2a", "stage2b") for wk in work_keys]
    )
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
    def read_text(rel: str) -> str:
        if snapshot is not None:
            return snapshot[rel].decode("utf-8")
        return (BASE_DIR / rel).read_text(encoding="utf-8")

    protos_data = json.loads(read_text("specs/prototypes_8_v3.json"))
    atoms_data = json.loads(read_text("specs/core_atoms_v3.json"))
    scope_data = json.loads(read_text("specs/public_fact_scope_v4_1.json"))
    scopes = {s["prototype_id"]: s for s in scope_data["prototypes"]}
    protos = {}
    for p in protos_data["prototypes"]:
        pid = p["prototype_id"]
        p_copy = dict(p)
        p_copy["public_fact_scope"] = scopes[pid]
        protos[pid] = p_copy
    atoms = {a["prototype_id"]: a for a in atoms_data["prototypes"]}

    prompt_rels = [
        "prompts/v4/gen_C00_I_HIGH_D_OFF.md",
        "prompts/v4/gen_C01_I_HIGH_D_ON.md",
        "prompts/v4/gen_C10_I_LOW_D_OFF.md",
        "prompts/v4/gen_C11_I_LOW_D_ON.md",
        "prompts/v3/eval_stage2_initial_solve.md",
        "prompts/v4/eval_stage3a_manipulation_check.md",
        "prompts/v3/eval_stage3b_k_classification.md",
        "prompts/v3/eval_stage4a_u0_post_reveal.md",
        "prompts/v3/eval_stage4b_u2_warmth.md",
    ]
    prompts = {rel: read_text(rel) for rel in prompt_rels}
    return protos, atoms, prompts


def load_v3_specs() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    protos, atoms, _ = load_specs_and_prompts(None)
    return protos, atoms


def build_stage_request_materials(
    reg: dict[str, Any],
    protos: dict[str, dict[str, Any]],
    atoms: dict[str, dict[str, Any]],
    prompts: dict[str, str],
    works_by_key: dict[str, dict[str, Any]],
    solver_logs_by_slot: dict[str, dict[str, Any]],
    req_anon_id: str | None,
) -> tuple[dict[str, Any], str]:
    """Deterministically build canonical (payload, prompt_text) for any official slot (V4.0)."""
    st = reg["stage"]
    wk = reg["work_key"]
    pid = reg["prototype_id"]
    cond = reg["condition_id"]
    proto = protos[pid]

    if st == "stage1":
        tpl = prompts[f"prompts/v4/gen_{cond}.md"]
        shared_truth = proto["shared_truth_d_on"] if "_D_ON" in cond else proto["shared_truth_d_off"]
        payload = {"work_key": wk}
        prompt_text = tpl.replace(
            "{{PROTOTYPE_JSON}}", json.dumps(proto, ensure_ascii=False)
        ).replace("{{SHARED_TRUTH_TEXT}}", shared_truth)
        return payload, prompt_text

    if not isinstance(req_anon_id, str) or not req_anon_id:
        raise ValueError(f"missing_request_anonymous_id:{reg['slot_id']}")
    work = works_by_key.get(wk)
    if not isinstance(work, dict) or not work:
        raise ValueError(f"missing_parent_work:{wk}")

    if st == "stage3a":
        payload = payload_sanitizer_v3.build_stage3a_payload(req_anon_id, work, proto, atoms[pid])
        prompt_text = prompts["prompts/v4/eval_stage3a_manipulation_check.md"].replace(
            "{{STAGE3A_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
        )
        return payload, prompt_text
    if st in ("stage2a", "stage2b"):
        payload = payload_sanitizer_v3.build_stage2_payload(req_anon_id, work)
        prompt_text = prompts["prompts/v3/eval_stage2_initial_solve.md"].replace(
            "{{STAGE2_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
        )
        return payload, prompt_text
    if st == "stage3b":
        parent_slot = reg["solver_parent"]
        slog = solver_logs_by_slot.get(parent_slot)
        if not isinstance(slog, dict) or not slog:
            raise ValueError(f"missing_parent_solver_log:{parent_slot}")
        payload = payload_sanitizer_v3.build_stage3b_payload(req_anon_id, work, atoms[pid], slog)
        prompt_text = prompts["prompts/v3/eval_stage3b_k_classification.md"].replace(
            "{{STAGE3B_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
        )
        return payload, prompt_text
    if st == "stage4a":
        payload = payload_sanitizer_v3.build_stage4a_payload(req_anon_id, work)
        prompt_text = prompts["prompts/v3/eval_stage4a_u0_post_reveal.md"].replace(
            "{{STAGE4A_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
        )
        return payload, prompt_text
    if st == "stage4b":
        payload = payload_sanitizer_v3.build_stage4b_payload(req_anon_id, work)
        prompt_text = prompts["prompts/v3/eval_stage4b_u2_warmth.md"].replace(
            "{{STAGE4B_PAYLOAD_JSON}}", json.dumps(payload, ensure_ascii=False)
        )
        return payload, prompt_text
    raise ValueError(f"unsupported_stage:{st}")


def _is_int_in_range(val: Any, lo: int, hi: int) -> bool:
    return type(val) is int and lo <= val <= hi


def validate_stage_response(
    stage: str,
    parsed: Any,
    expected_ids: dict[str, str],
    atom_ids: list[str] | None = None,
    decisive_atom_ids: list[str] | None = None,
    puzzle_text: str | None = None,
    max_high_info_count: int | None = None,
) -> tuple[bool, list[str]]:
    """Strict response schema validation for official 7 stages ONLY (V4.1 incl. Stage 3A evidence & HI bounds)."""
    if stage not in VALID_STAGES:
        return False, [f"unknown_stage:{stage}"]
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
        hi_max = max_high_info_count if max_high_info_count is not None else 2
        if not _is_int_in_range(parsed.get("high_info_elements_present_count"), 0, hi_max):
            errs.append("HIGH_INFO_COUNT_OUT_OF_SPEC")
        for cf in ("new_causal_facts_count", "new_factual_details_count"):
            if not _is_int_in_range(parsed.get(cf), 0, 20):
                errs.append(f"out_of_range_0to20:{cf}")
        # WP-S: Strict mechanical validation of new_factual_details_evidence
        ev = parsed.get("new_factual_details_evidence")
        det_cnt = parsed.get("new_factual_details_count")
        if not isinstance(ev, list):
            errs.append("invalid_new_factual_details_evidence:not_list")
        elif type(det_cnt) is int and len(ev) != det_cnt:
            errs.append(f"evidence_count_mismatch:{len(ev)}!={det_cnt}")
        else:
            for eidx, eitem in enumerate(ev):
                if not isinstance(eitem, dict):
                    errs.append(f"evidence_{eidx}:not_dict")
                    continue
                span = eitem.get("span")
                cat = eitem.get("category")
                reason = eitem.get("reason")
                if not isinstance(span, str) or not span.strip():
                    errs.append(f"evidence_{eidx}:empty_span")
                elif puzzle_text is not None and span not in puzzle_text:
                    errs.append(f"evidence_{eidx}:span_not_in_puzzle")
                if not isinstance(cat, str) or cat not in payload_sanitizer_v3.ALLOWED_EVIDENCE_CATEGORIES:
                    errs.append(f"evidence_{eidx}:invalid_category:{cat!r}")
                if not isinstance(reason, str) or not reason.strip():
                    errs.append(f"evidence_{eidx}:empty_reason")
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
        q_ok, q_clean = k_classifier_v3.compute_question_quality(parsed.get("question_quality"))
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
        p_reason = parsed.get("primary_k1_reason") or parsed.get("k1_reason", "")
        s_reason = parsed.get("secondary_k1_reason") or parsed.get("k1_reason", "")
        if dec_ids and isinstance(parsed.get("atom_hits_primary"), dict):
            k1p_ok, k1p_errs = k_classifier_v3.validate_k1_target_consistency(
                parsed["atom_hits_primary"],
                dec_ids,
                parsed.get("primary_k1_confirmable_by_submitted_first_q"),
                parsed.get("primary_k1_target_atom_id"),
                p_reason,
                q_clean if q_ok else None,
            )
            if not k1p_ok:
                errs.extend(k1p_errs)
        if dec_ids and isinstance(parsed.get("atom_hits_secondary"), dict):
            k1s_ok, k1s_errs = k_classifier_v3.validate_k1_target_consistency(
                parsed["atom_hits_secondary"],
                dec_ids,
                parsed.get("secondary_k1_confirmable_by_submitted_first_q"),
                parsed.get("secondary_k1_target_atom_id"),
                s_reason,
                q_clean if q_ok else None,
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


def _is_sha256_hex(val: Any) -> bool:
    return isinstance(val, str) and bool(SHA256_HEX_RE.fullmatch(val))


def _ledger_stats(ledger_rows: list[dict[str, Any]]) -> dict[str, Any]:
    attempt_counts: collections.Counter[str] = collections.Counter()
    terminal_counts: collections.Counter[str] = collections.Counter()
    terminal_status: dict[str, str] = {}
    latest_status: dict[str, str] = {}
    attempted_rows: dict[str, dict[str, Any]] = {}
    terminal_rows: dict[str, dict[str, Any]] = {}
    attempted_order: list[str] = []
    attempted_idx: dict[str, int] = {}
    terminal_idx: dict[str, int] = {}
    fsm_errors: list[str] = []

    for idx, row in enumerate(ledger_rows):
        sid = row.get("slot_id", "")
        st = row.get("status", "")
        if st not in LEDGER_STATUSES:
            fsm_errors.append(f"ledger_row_{idx}:invalid_status:{st!r}")
            continue
        if st == "ATTEMPTED":
            attempt_counts[sid] += 1
            attempted_order.append(sid)
            if sid not in attempted_idx:
                attempted_idx[sid] = idx
                attempted_rows[sid] = row
        else:
            if attempt_counts[sid] == 0:
                fsm_errors.append(f"ledger_row_{idx}:terminal_without_attempted:{sid}")
            terminal_counts[sid] += 1
            if terminal_counts[sid] > 1:
                fsm_errors.append(f"ledger_row_{idx}:duplicate_terminal:{sid}")
            terminal_status[sid] = st
            terminal_idx[sid] = idx
            terminal_rows[sid] = row
        latest_status[sid] = st

    total_attempts = sum(attempt_counts.values())
    duplicate_calls = sum(max(0, c - 1) for c in attempt_counts.values())
    attempted_only_slots = sorted(
        sid for sid in attempt_counts if sid not in terminal_status
    )
    return {
        "attempt_counts": attempt_counts,
        "terminal_counts": terminal_counts,
        "terminal_status": terminal_status,
        "latest_status": latest_status,
        "attempted_rows": attempted_rows,
        "terminal_rows": terminal_rows,
        "attempted_order": attempted_order,
        "attempted_idx": attempted_idx,
        "terminal_idx": terminal_idx,
        "attempted_only_slots": attempted_only_slots,
        "total_attempts": total_attempts,
        "duplicate_slot_calls": duplicate_calls,
        "fsm_errors": fsm_errors,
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
    prompts: dict[str, str] | None = None,
    instance_path: pathlib.Path | None = None,
    budget_checkpoint_path: pathlib.Path | None = None,
    budget_fd: int | None = None,
) -> dict[str, Any]:
    """Unified V3.9 store validator: single-FD budget read, instance_id, stage barrier, reconstruction."""
    errors: list[str] = []
    registry = build_formal_slot_registry(protos)
    reg_set = set(registry.keys())
    if prompts is None:
        _, _, prompts = load_specs_and_prompts(None)
    inst_p = instance_path if instance_path is not None else default_instance_path(log_path)
    budget_p = (
        budget_checkpoint_path
        if budget_checkpoint_path is not None
        else default_budget_checkpoint_path(log_path)
    )

    has_log = log_path.is_file()
    has_ledger = ledger_path.is_file()
    has_inst = inst_p.is_file()
    has_budget = (budget_fd is not None) or budget_p.is_file()

    if has_log and not has_ledger:
        errors.append("LEDGER_MISSING_OR_MISMATCH: result log exists without attempt_ledger.jsonl")
    log_rows = _read_jsonl(log_path) if has_log else []
    ledger_rows = _read_jsonl(ledger_path) if has_ledger else []
    budget_rows: list[dict[str, Any]] = []
    if budget_fd is not None:
        try:
            _verify_budget_fd_identity(budget_fd, budget_p)
        except RunnerGuardError as exc:
            errors.append(str(exc))
        try:
            budget_rows = _read_jsonl_from_fd(budget_fd)
        except Exception as exc:
            errors.append(f"BUDGET_CHECKPOINT_LEDGER_MISMATCH:invalid_jsonl:{exc}")
    elif has_budget:
        try:
            _verify_budget_file_identity(budget_p)
        except RunnerGuardError as exc:
            errors.append(str(exc))
        try:
            budget_rows = _read_jsonl(budget_p)
        except Exception as exc:
            errors.append(f"BUDGET_CHECKPOINT_LEDGER_MISMATCH:invalid_jsonl:{exc}")
    lstats = _ledger_stats(ledger_rows)
    errors.extend(lstats["fsm_errors"])

    # WP-D & WP-I: experiment_instance.json & registered_run_ids validation
    expected_instance_id = ""
    registered_run_set: set[str] = set()
    if has_log or has_ledger or has_budget or has_inst:
        if not has_inst:
            errors.append("EXPERIMENT_INSTANCE_MISSING_OR_INVALID: experiment_instance.json missing")
        else:
            try:
                inst_doc = json.loads(inst_p.read_text(encoding="utf-8"))
                eid = inst_doc.get("experiment_instance_id", "")
                if not isinstance(eid, str) or not INSTANCE_ID_RE.fullmatch(eid):
                    errors.append(f"EXPERIMENT_INSTANCE_MISSING_OR_INVALID:{eid!r}")
                else:
                    expected_instance_id = eid
                if inst_doc.get("experiment_id") != EXPERIMENT_ID:
                    errors.append("EXPERIMENT_INSTANCE_MISSING_OR_INVALID:experiment_id_mismatch")
                if inst_doc.get("execution_mode") != expected_mode:
                    errors.append("EXPERIMENT_INSTANCE_MISSING_OR_INVALID:execution_mode_mismatch")
                if expected_bundle_sha and inst_doc.get("bundle_sha256") != expected_bundle_sha:
                    errors.append("EXPERIMENT_INSTANCE_MISSING_OR_INVALID:bundle_sha256_mismatch")
                reg_runs = inst_doc.get("registered_run_ids")
                if (
                    not isinstance(reg_runs, list)
                    or len(reg_runs) == 0
                    or any(not isinstance(r, str) or not RUN_ID_RE.fullmatch(r) for r in reg_runs)
                    or len(reg_runs) != len(set(reg_runs))
                ):
                    errors.append("EXPERIMENT_INSTANCE_MISSING_OR_INVALID:invalid_registered_run_ids")
                else:
                    registered_run_set = set(reg_runs)
            except Exception as exc:
                errors.append(f"EXPERIMENT_INSTANCE_MISSING_OR_INVALID:parse_error:{exc}")

    # WP-E2 & WP-I: Independent budget reservation checkpoint validation
    budget_slots: set[str] = set()
    budget_run_by_slot: dict[str, Any] = {}
    if (has_log or has_ledger) and not has_budget:
        errors.append("BUDGET_CHECKPOINT_LEDGER_MISMATCH: budget reservation checkpoint missing")
    for bidx, brow in enumerate(budget_rows):
        bsid = brow.get("slot_id")
        if bsid not in registry:
            errors.append(f"BUDGET_CHECKPOINT_LEDGER_MISMATCH:unregistered_slot:{bsid}")
            continue
        if brow.get("reservation_seq") != bidx + 1:
            errors.append(
                f"BUDGET_CHECKPOINT_LEDGER_MISMATCH:non_monotonic_seq:{brow.get('reservation_seq')}!={bidx + 1}"
            )
        if bsid in budget_slots:
            errors.append(f"BUDGET_CHECKPOINT_LEDGER_MISMATCH:duplicate_reservation:{bsid}")
        budget_slots.add(bsid)
        budget_run_by_slot[bsid] = brow.get("run_id")
        if brow.get("stage") != registry[bsid]["stage"]:
            errors.append(f"BUDGET_CHECKPOINT_LEDGER_MISMATCH:stage_mismatch:{bsid}")
        if brow.get("experiment_id") != EXPERIMENT_ID:
            errors.append(f"BUDGET_CHECKPOINT_LEDGER_MISMATCH:experiment_id_mismatch:{bsid}")
        if expected_instance_id and brow.get("experiment_instance_id") != expected_instance_id:
            errors.append(f"EXPERIMENT_INSTANCE_MISMATCH:budget_row_{bidx}:{bsid}")
        if registered_run_set and brow.get("run_id") not in registered_run_set:
            errors.append(f"UNREGISTERED_RUN_ID:budget_row_{bidx}:{bsid}:{brow.get('run_id')!r}")
        if expected_bundle_sha and brow.get("bundle_sha256") != expected_bundle_sha:
            errors.append(f"BUDGET_CHECKPOINT_LEDGER_MISMATCH:bundle_sha256_mismatch:{bsid}")
    if len(budget_rows) > max_api_calls:
        errors.append(f"BUDGET_CHECKPOINT_LEDGER_MISMATCH:cap_exceeded:{len(budget_rows)}>{max_api_calls}")

    expect_mock = expected_mode != "run"
    ledger_anon_by_stage: dict[str, set[str]] = collections.defaultdict(set)

    # Full metadata, registry, request attribution & digest validation on EVERY ledger row (WP-2, WP-D, WP-I)
    for idx, lrow in enumerate(ledger_rows):
        sid = lrow.get("slot_id")
        if sid not in registry:
            errors.append(f"ledger_row_{idx}:unregistered_slot_id:{sid}")
            continue
        reg = registry[sid]
        for attr in ("stage", "work_key", "prototype_id", "condition_id", "model_requested", "solver_parent"):
            if lrow.get(attr) != reg[attr]:
                errors.append(f"ledger_row_{idx}:registry_mismatch:{sid}:{attr}:{lrow.get(attr)!r}!={reg[attr]!r}")
        if lrow.get("experiment_id") != EXPERIMENT_ID:
            errors.append(f"ledger_row_{idx}:experiment_id_mismatch:{sid}")
        if expected_instance_id and lrow.get("experiment_instance_id") != expected_instance_id:
            errors.append(f"EXPERIMENT_INSTANCE_MISMATCH:ledger_row_{idx}:{sid}")
        if registered_run_set and lrow.get("run_id") not in registered_run_set:
            errors.append(f"UNREGISTERED_RUN_ID:ledger_row_{idx}:{sid}:{lrow.get('run_id')!r}")
        if lrow.get("execution_mode") != expected_mode:
            errors.append(f"ledger_row_{idx}:execution_mode_mismatch:{sid}")
        if lrow.get("is_mock") is not expect_mock:
            errors.append(f"ledger_row_{idx}:is_mock_mismatch:{sid}")
        if expected_bundle_sha and lrow.get("bundle_sha256") != expected_bundle_sha:
            errors.append(f"ledger_row_{idx}:bundle_sha256_mismatch:{sid}")
        if expected_cfg_sha and lrow.get("runtime_config_sha256") != expected_cfg_sha:
            errors.append(f"ledger_row_{idx}:runtime_config_sha256_mismatch:{sid}")
        if expected_schedule_sha and lrow.get("schedule_sha256") != expected_schedule_sha:
            errors.append(f"ledger_row_{idx}:schedule_sha256_mismatch:{sid}")
        if not _is_sha256_hex(lrow.get("payload_sha256")):
            errors.append(f"ledger_row_{idx}:invalid_payload_sha256:{sid}")
        if not _is_sha256_hex(lrow.get("prompt_sha256")):
            errors.append(f"ledger_row_{idx}:invalid_prompt_sha256:{sid}")

        req_aid = lrow.get("request_anonymous_id")
        if reg["stage"] == "stage1":
            if req_aid is not None:
                errors.append(f"ledger_row_{idx}:stage1_must_have_null_request_anonymous_id:{sid}")
        else:
            try:
                payload_sanitizer_v3.validate_anonymous_id(req_aid)
            except payload_sanitizer_v3.PayloadSanitizationError:
                errors.append(f"ledger_row_{idx}:invalid_request_anonymous_id:{sid}:{req_aid!r}")
            else:
                if lrow.get("status") == "ATTEMPTED":
                    if req_aid in ledger_anon_by_stage[reg["stage"]]:
                        errors.append(f"ledger_row_{idx}:duplicate_request_anonymous_id:{reg['stage']}:{req_aid}")
                    ledger_anon_by_stage[reg["stage"]].add(req_aid)

        if lrow.get("status") in TERMINAL_STATUSES:
            att = lstats["attempted_rows"].get(sid)
            if att is not None:
                for k in ("request_anonymous_id", "payload_sha256", "prompt_sha256"):
                    if lrow.get(k) != att.get(k):
                        errors.append(f"ledger_row_{idx}:terminal_vs_attempted_mismatch:{sid}:{k}")
            rsha = lrow.get("raw_response_sha256")
            if rsha is not None and not _is_sha256_hex(rsha):
                errors.append(f"ledger_row_{idx}:invalid_raw_response_sha256:{sid}")
            psha = lrow.get("parsed_canon_sha256")
            if lrow.get("status") == "COMPLETED":
                if not _is_sha256_hex(psha):
                    errors.append(f"ledger_row_{idx}:missing_parsed_canon_sha256:{sid}")
            elif psha is not None:
                errors.append(f"ledger_row_{idx}:non_completed_must_have_null_parsed_canon_sha256:{sid}")

    if lstats["total_attempts"] > max_api_calls:
        errors.append(f"LEDGER_CAP_EXCEEDED:{lstats['total_attempts']}>{max_api_calls}")
    if lstats["duplicate_slot_calls"] > 0:
        errors.append(f"LEDGER_DUPLICATE_ATTEMPTED:{lstats['duplicate_slot_calls']}")

    seen_slots: set[str] = set()
    by_slot: dict[str, dict[str, Any]] = {}
    anon_by_stage: dict[str, set[str]] = collections.defaultdict(set)

    for idx, row in enumerate(log_rows):
        sid = row.get("slot_id")
        if not isinstance(sid, str) or sid not in registry:
            errors.append(f"row_{idx}:unregistered_or_missing_slot_id:{sid!r}")
            continue
        if sid in seen_slots:
            errors.append(f"duplicate_slot_id:{sid}")
            continue
        seen_slots.add(sid)
        by_slot[sid] = row
        reg = registry[sid]

        # Official registry attribute verification (6 attributes including solver_parent)
        for attr in ("stage", "work_key", "prototype_id", "condition_id", "model_requested", "solver_parent"):
            if row.get(attr) != reg[attr]:
                errors.append(f"registry_mismatch:{sid}:{attr}:{row.get(attr)!r}!={reg[attr]!r}")

        slot_status = row.get("slot_status")
        if slot_status not in TERMINAL_STATUSES:
            errors.append(f"invalid_slot_status:{sid}:{slot_status!r}")
        if sid not in lstats["attempt_counts"]:
            errors.append(f"LEDGER_MISSING_OR_MISMATCH:slot_not_in_ledger:{sid}")
        elif sid not in lstats["terminal_status"]:
            errors.append(f"LEDGER_MISSING_OR_MISMATCH:missing_ledger_terminal:{sid}")
        elif lstats["terminal_status"][sid] != slot_status:
            errors.append(
                f"LEDGER_STATUS_MISMATCH:{sid}:ledger={lstats['terminal_status'][sid]}!=log={slot_status}"
            )

        if row.get("experiment_id") != EXPERIMENT_ID:
            errors.append(f"experiment_id_mismatch:{sid}")
        if expected_instance_id and row.get("experiment_instance_id") != expected_instance_id:
            errors.append(f"EXPERIMENT_INSTANCE_MISMATCH:log_row:{sid}")
        if registered_run_set and row.get("run_id") not in registered_run_set:
            errors.append(f"UNREGISTERED_RUN_ID:log_row:{sid}:{row.get('run_id')!r}")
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

        # 3-way request attribution & digest check against ledger (WP-2)
        att_row = lstats["attempted_rows"].get(sid)
        term_row = lstats["terminal_rows"].get(sid)
        if att_row is not None:
            for k in ("payload_sha256", "prompt_sha256"):
                if row.get(k) != att_row.get(k):
                    errors.append(f"request_digest_mismatch:{sid}:{k}")

        reg_stage = reg["stage"]
        if reg_stage == "stage1":
            if row.get("anonymous_id") not in (None, ""):
                errors.append(f"stage1_unexpected_anonymous_id:{sid}:{row.get('anonymous_id')!r}")
        else:
            aid = row.get("anonymous_id")
            try:
                payload_sanitizer_v3.validate_anonymous_id(aid)
            except payload_sanitizer_v3.PayloadSanitizationError:
                errors.append(f"invalid_anonymous_id:{sid}:{aid!r}")
            else:
                if aid in anon_by_stage[reg_stage]:
                    errors.append(f"duplicate_anonymous_id:{reg_stage}:{aid}")
                anon_by_stage[reg_stage].add(aid)
                if att_row is not None and aid != att_row.get("request_anonymous_id"):
                    errors.append(
                        f"anonymous_id_ledger_mismatch:{sid}:log={aid}!={att_row.get('request_anonymous_id')}"
                    )

        raw_resp = row.get("raw_response")
        parsed = row.get("parsed")
        computed_raw_sha = (
            hashlib.sha256(raw_resp.encode("utf-8")).hexdigest()
            if isinstance(raw_resp, str) and raw_resp
            else None
        )
        computed_parsed_sha = (
            _sha256_json(parsed) if (slot_status == "COMPLETED" and parsed is not None) else None
        )
        if term_row is not None:
            if computed_raw_sha != term_row.get("raw_response_sha256") or row.get("raw_response_sha256") != term_row.get("raw_response_sha256"):
                errors.append(f"raw_response_sha256_mismatch:{sid}")
            if computed_parsed_sha != term_row.get("parsed_canon_sha256") or row.get("parsed_canon_sha256") != term_row.get("parsed_canon_sha256"):
                errors.append(f"parsed_canon_sha256_mismatch:{sid}")

        # Re-validate COMPLETED records using REGISTRY-derived stage (V3.2-B-03)
        if slot_status == "COMPLETED":
            norm_fr = normalize_finish_reason(row.get("finish_reason"))
            if norm_fr not in ACCEPTED_FINISH_REASONS:
                errors.append(f"invalid_finish_reason_on_completed:{sid}:{norm_fr}")
            if not isinstance(raw_resp, str):
                errors.append(f"missing_raw_response:{sid}")
            else:
                try:
                    reparsed = json.loads(raw_resp)
                    if reparsed != parsed:
                        errors.append(f"raw_response_parsed_mismatch:{sid}")
                except Exception:
                    errors.append(f"raw_response_unparseable:{sid}")
            pid = reg["prototype_id"]
            cond = reg["condition_id"]
            exp_ids = (
                {"prototype_id": pid, "condition_id": cond}
                if reg_stage == "stage1"
                else {"anonymous_id": str(row.get("anonymous_id", ""))}
            )
            a_ids = [a["atom_id"] for a in atoms[pid]["required_atoms"]]
            dec_ids = atoms[pid]["decisive_atom_ids"]
            p_txt = None
            if reg_stage == "stage3a":
                s1_parent = by_slot.get(f"stage1::{reg['work_key']}")
                if s1_parent and s1_parent.get("slot_status") == "COMPLETED" and isinstance(s1_parent.get("parsed"), dict):
                    p_txt = s1_parent["parsed"].get("puzzle")
            v_ok, v_errs = validate_stage_response(
                reg_stage,
                parsed,
                exp_ids,
                a_ids,
                dec_ids,
                puzzle_text=p_txt,
                max_high_info_count=len(protos[pid]["high_info_elements"]),
            )
            if not v_ok:
                errors.append(f"revalidation_failed:{sid}:{';'.join(v_errs)}")

    # Bidirectional check: every ledger terminal slot must exist in result log
    for sid in lstats["terminal_status"]:
        if sid not in by_slot:
            errors.append(f"LEDGER_TERMINAL_MISSING_IN_LOG:{sid}")

    # Set invariants: A <= R, T <= A, L == T, and bidirectional budget checkpoint match (WP-E2)
    a_set = set(lstats["attempt_counts"].keys())
    t_set = set(lstats["terminal_status"].keys())
    l_set = set(by_slot.keys())
    if not a_set.issubset(reg_set):
        errors.append("SET_INVARIANT_VIOLATION:A_not_subset_R")
    if not t_set.issubset(a_set):
        errors.append("SET_INVARIANT_VIOLATION:T_not_subset_A")
    if l_set != t_set:
        errors.append("SET_INVARIANT_VIOLATION:L_not_equal_T")
    if (has_budget or has_ledger) and budget_slots != a_set:
        missing_in_ledger = sorted(budget_slots - a_set)
        missing_in_budget = sorted(a_set - budget_slots)
        errors.append(
            f"BUDGET_CHECKPOINT_LEDGER_MISMATCH:reserved_not_in_ledger={missing_in_ledger[:5]},ledger_not_reserved={missing_in_budget[:5]}"
        )

    # WP-I: Per-slot 4-way run_id equality (budget == attempted == terminal == result)
    for sid in sorted(a_set | budget_slots | l_set):
        b_rid = budget_run_by_slot.get(sid)
        att_rid = (lstats["attempted_rows"].get(sid) or {}).get("run_id")
        term_rid = (lstats["terminal_rows"].get(sid) or {}).get("run_id")
        log_rid = (by_slot.get(sid) or {}).get("run_id")
        if b_rid is not None and att_rid is not None and b_rid != att_rid:
            errors.append(f"BUDGET_ATTEMPT_RUN_ID_MISMATCH:{sid}:{b_rid}!={att_rid}")
        present_rids = [r for r in (b_rid, att_rid, term_rid, log_rid) if r is not None]
        if len(set(present_rids)) > 1:
            errors.append(
                f"SLOT_RUN_ID_MISMATCH:{sid}:budget={b_rid},att={att_rid},term={term_rid},log={log_rid}"
            )

    # Parent-child reachability & execution order checks across ALL attempted slots (WP-3)
    att_idx = lstats["attempted_idx"]
    term_idx = lstats["terminal_idx"]
    for sid in a_set:
        if sid not in registry:
            continue
        reg = registry[sid]
        st = reg["stage"]
        wk = reg["work_key"]
        if st == "stage3a":
            parent = f"stage1::{wk}"
            prec = by_slot.get(parent)
            if not prec or prec.get("slot_status") != "COMPLETED":
                errors.append(f"IMPOSSIBLE_CHILD_WITHOUT_COMPLETED_PARENT:{sid}<-{parent}")
            elif parent in term_idx and sid in att_idx and term_idx[parent] >= att_idx[sid]:
                errors.append(f"INVALID_EXECUTION_ORDER:{sid}_before_{parent}")
        elif st == "stage3b":
            parent = reg["solver_parent"]
            prec = by_slot.get(parent)
            if not prec or prec.get("slot_status") != "COMPLETED":
                errors.append(f"IMPOSSIBLE_CHILD_WITHOUT_COMPLETED_PARENT:{sid}<-{parent}")
            elif parent in term_idx and sid in att_idx and term_idx[parent] >= att_idx[sid]:
                errors.append(f"INVALID_EXECUTION_ORDER:{sid}_before_{parent}")
        elif st in ("stage2a", "stage2b", "stage4a", "stage4b"):
            p1 = f"stage1::{wk}"
            p3a = f"stage3a::{wk}"
            for p in (p1, p3a):
                prec = by_slot.get(p)
                if not prec or prec.get("slot_status") != "COMPLETED":
                    errors.append(f"IMPOSSIBLE_DOWNSTREAM_WITHOUT_COMPLETED_PARENT:{sid}<-{p}")
                elif p in term_idx and sid in att_idx and term_idx[p] >= att_idx[sid]:
                    errors.append(f"INVALID_EXECUTION_ORDER:{sid}_before_{p}")

    # Stage-gate ordering: any downstream Stage 2/3B/4 attempt must occur AFTER all Stage 1 & 3A terminals
    s1_s3a_term_indices = [
        term_idx[s] for s in t_set if s in registry and registry[s]["stage"] in ("stage1", "stage3a") and s in term_idx
    ]
    downstream_att_indices = [
        (s, att_idx[s])
        for s in a_set
        if s in registry and registry[s]["stage"] in ("stage2a", "stage2b", "stage3b", "stage4a", "stage4b") and s in att_idx
    ]
    if s1_s3a_term_indices and downstream_att_indices:
        max_gate_idx = max(s1_s3a_term_indices)
        for ds, didx in downstream_att_indices:
            if didx < max_gate_idx:
                errors.append(f"INVALID_STAGE_GATE_ORDER:{ds}_before_work_lock_complete")

    # Strict inter-stage ordering & terminal completion boundary across ATTEMPTED sequence (V3.4-M-01, V3.5-M-02)
    max_stage_rank = -1
    stage_first_att: dict[str, int] = {}
    stage_last_term: dict[str, int] = {}
    for sid in lstats["attempted_order"]:
        if sid not in registry:
            continue
        st = registry[sid]["stage"]
        r = STAGE_RANK[st]
        if r < max_stage_rank:
            errors.append(f"INVALID_STAGE_ORDER:{sid}:rank={r}<prev_max={max_stage_rank}")
        else:
            max_stage_rank = r
        if sid in att_idx and (st not in stage_first_att or att_idx[sid] < stage_first_att[st]):
            stage_first_att[st] = att_idx[sid]
    for sid in t_set:
        if sid not in registry or sid not in term_idx:
            continue
        st = registry[sid]["stage"]
        if st not in stage_last_term or term_idx[sid] > stage_last_term[st]:
            stage_last_term[st] = term_idx[sid]
    for i, s_prev in enumerate(FORMAL_STAGE_ORDER):
        for s_next in FORMAL_STAGE_ORDER[i + 1 :]:
            if s_prev in stage_last_term and s_next in stage_first_att:
                if stage_last_term[s_prev] >= stage_first_att[s_next]:
                    errors.append(f"INVALID_STAGE_TERMINAL_ORDER:{s_prev}_after_{s_next}")

    # WP-A: Independent deterministic reconstruction of expected payload & prompt digests (V3.4-B-01)
    completed_works: dict[str, dict[str, Any]] = {}
    completed_solvers: dict[str, dict[str, Any]] = {}
    for sid, rec in by_slot.items():
        if rec.get("slot_status") == "COMPLETED" and isinstance(rec.get("parsed"), dict):
            reg = registry[sid]
            if reg["stage"] == "stage1":
                completed_works[reg["work_key"]] = rec["parsed"]
            elif reg["stage"] in ("stage2a", "stage2b"):
                completed_solvers[sid] = rec["parsed"]

    for sid, att_row in lstats["attempted_rows"].items():
        if sid not in registry:
            continue
        reg = registry[sid]
        try:
            exp_payload, exp_prompt = build_stage_request_materials(
                reg=reg,
                protos=protos,
                atoms=atoms,
                prompts=prompts,
                works_by_key=completed_works,
                solver_logs_by_slot=completed_solvers,
                req_anon_id=att_row.get("request_anonymous_id"),
            )
        except Exception as exc:
            errors.append(f"RECONSTRUCTED_REQUEST_FAILED:{sid}:{exc}")
            continue
        exp_payload_sha = _sha256_json(exp_payload)
        exp_prompt_sha = hashlib.sha256(exp_prompt.encode("utf-8")).hexdigest()
        term_row = lstats["terminal_rows"].get(sid)
        log_row = by_slot.get(sid)
        if (
            att_row.get("payload_sha256") != exp_payload_sha
            or (term_row is not None and term_row.get("payload_sha256") != exp_payload_sha)
            or (log_row is not None and log_row.get("payload_sha256") != exp_payload_sha)
        ):
            errors.append(f"RECONSTRUCTED_PAYLOAD_MISMATCH:{sid}")
        if (
            att_row.get("prompt_sha256") != exp_prompt_sha
            or (term_row is not None and term_row.get("prompt_sha256") != exp_prompt_sha)
            or (log_row is not None and log_row.get("prompt_sha256") != exp_prompt_sha)
        ):
            errors.append(f"RECONSTRUCTED_PROMPT_MISMATCH:{sid}")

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
            "skipped_slot_ids": [],
            "skip_reasons": {},
        }

    # Unterminated ATTEMPTED slots -> PENDING_RECOVERY (V3.2-B-05)
    if lstats["attempted_only_slots"]:
        return {
            "ok": True,
            "store_status": "PENDING_RECOVERY",
            "errors": [],
            "by_slot": by_slot,
            "ledger_stats": lstats,
            "planned_slots": 256,
            "attempted_planned_slots": lstats["total_attempts"],
            "missing_unattempted_slots": lstats["attempted_only_slots"],
            "skipped_slot_ids": [],
            "skip_reasons": {},
        }

    # Dependency SKIPPED tracking & 7-state completion classification (WP-3)
    work_keys = [f"{pid}__{cond}" for pid in sorted(protos.keys()) for cond in CONDITIONS]
    skipped_slot_ids: list[str] = []
    skip_reasons: dict[str, str] = {}

    stage1_slots = [f"stage1::{wk}" for wk in work_keys]
    stage3a_effective: list[str] = []
    for wk in work_keys:
        s1_rec = by_slot.get(f"stage1::{wk}")
        if s1_rec and s1_rec.get("slot_status") != "COMPLETED":
            s3a_id = f"stage3a::{wk}"
            skipped_slot_ids.append(s3a_id)
            skip_reasons[s3a_id] = "parent_stage1_failed"
        else:
            stage3a_effective.append(f"stage3a::{wk}")

    unattempted_1_3a = [
        s for s in (stage1_slots + stage3a_effective) if s not in lstats["attempt_counts"]
    ]
    if unattempted_1_3a:
        # WP-E1: If stage3a has any ATTEMPTED slot while stage1 is incomplete -> INCOMPLETE_PRIOR_STAGE
        missing_s1 = [s for s in stage1_slots if s not in t_set]
        if missing_s1 and "stage3a" in stage_first_att:
            return {
                "ok": False,
                "store_status": "INTEGRITY_ERROR",
                "experiment_instance_id": expected_instance_id,
                "errors": [f"INCOMPLETE_PRIOR_STAGE:stage1_missing_before_stage3a:{missing_s1[:5]}"],
                "by_slot": by_slot,
                "ledger_stats": lstats,
                "planned_slots": 0,
                "attempted_planned_slots": 0,
                "missing_unattempted_slots": [],
                "skipped_slot_ids": [],
                "skip_reasons": {},
            }
        # Even while IN_PROGRESS, reject any downstream attempt before Work Lock is complete
        if downstream_att_indices:
            return {
                "ok": False,
                "store_status": "INTEGRITY_ERROR",
                "experiment_instance_id": expected_instance_id,
                "errors": ["DOWNSTREAM_ATTEMPTED_BEFORE_WORK_LOCK_COMPLETE"],
                "by_slot": by_slot,
                "ledger_stats": lstats,
                "planned_slots": 0,
                "attempted_planned_slots": 0,
                "missing_unattempted_slots": [],
                "skipped_slot_ids": [],
                "skip_reasons": {},
            }
        return {
            "ok": True,
            "store_status": "IN_PROGRESS",
            "experiment_instance_id": expected_instance_id,
            "errors": [],
            "by_slot": by_slot,
            "ledger_stats": lstats,
            "planned_slots": len(stage1_slots) + len(stage3a_effective),
            "attempted_planned_slots": lstats["total_attempts"],
            "missing_unattempted_slots": unattempted_1_3a,
            "skipped_slot_ids": sorted(skipped_slot_ids),
            "skip_reasons": skip_reasons,
        }

    # V3.4-M-02: All 32 Stage 1 slots failed with transport/runtime UNKNOWN -> HALTED_TECHNICAL
    stage1_unknown_count = sum(
        1 for s in stage1_slots if by_slot.get(s, {}).get("slot_status") == "UNKNOWN"
    )
    stage1_completed_count = sum(
        1 for s in stage1_slots if by_slot.get(s, {}).get("slot_status") == "COMPLETED"
    )
    if stage1_unknown_count == len(stage1_slots) and stage1_completed_count == 0:
        for wk in work_keys:
            for s in (
                f"stage2a::{wk}",
                f"stage2b::{wk}",
                f"stage3b::stage2a::{wk}",
                f"stage3b::stage2b::{wk}",
                f"stage4a::{wk}",
                f"stage4b::{wk}",
            ):
                skipped_slot_ids.append(s)
                skip_reasons[s] = "all_stage1_transport_errors"
        s_set = set(skipped_slot_ids)
        set_errs_t: list[str] = []
        if a_set & s_set:
            set_errs_t.append(f"SET_EXCLUSIVITY_VIOLATION_A_AND_S:{sorted(a_set & s_set)[:5]}")
        if l_set & s_set:
            set_errs_t.append(f"SET_EXCLUSIVITY_VIOLATION_L_AND_S:{sorted(l_set & s_set)[:5]}")
        if len(a_set) + len(s_set) != 256 or (a_set | s_set) != reg_set:
            set_errs_t.append(f"CONSERVATION_256_VIOLATION:lenA={len(a_set)},lenS={len(s_set)}")
        if set_errs_t:
            return {
                "ok": False,
                "store_status": "INTEGRITY_ERROR",
                "errors": set_errs_t,
                "by_slot": by_slot,
                "ledger_stats": lstats,
                "planned_slots": 0,
                "attempted_planned_slots": 0,
                "missing_unattempted_slots": [],
                "skipped_slot_ids": [],
                "skip_reasons": {},
            }
        return {
            "ok": True,
            "store_status": "HALTED_TECHNICAL",
            "experiment_instance_id": expected_instance_id,
            "technical_halt_reason": "ALL_STAGE1_TRANSPORT_ERRORS",
            "errors": [],
            "by_slot": by_slot,
            "ledger_stats": lstats,
            "planned_slots": len(stage1_slots),
            "attempted_planned_slots": lstats["total_attempts"],
            "missing_unattempted_slots": [],
            "skipped_slot_ids": sorted(skipped_slot_ids),
            "skip_reasons": skip_reasons,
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
        for wk in work_keys:
            for s in (
                f"stage2a::{wk}",
                f"stage2b::{wk}",
                f"stage3b::stage2a::{wk}",
                f"stage3b::stage2b::{wk}",
                f"stage4a::{wk}",
                f"stage4b::{wk}",
            ):
                skipped_slot_ids.append(s)
                skip_reasons[s] = f"work_lock_halted:{wl['decision']}"
        s_set = set(skipped_slot_ids)
        set_errs: list[str] = []
        if a_set & s_set:
            set_errs.append(f"SET_EXCLUSIVITY_VIOLATION_A_AND_S:{sorted(a_set & s_set)[:5]}")
        if l_set & s_set:
            set_errs.append(f"SET_EXCLUSIVITY_VIOLATION_L_AND_S:{sorted(l_set & s_set)[:5]}")
        if len(a_set) + len(s_set) != 256 or (a_set | s_set) != reg_set:
            set_errs.append(f"CONSERVATION_256_VIOLATION:lenA={len(a_set)},lenS={len(s_set)}")
        if set_errs:
            return {
                "ok": False,
                "store_status": "INTEGRITY_ERROR",
                "errors": set_errs,
                "by_slot": by_slot,
                "ledger_stats": lstats,
                "planned_slots": 0,
                "attempted_planned_slots": 0,
                "missing_unattempted_slots": [],
                "skipped_slot_ids": [],
                "skip_reasons": {},
            }
        return {
            "ok": True,
            "store_status": "HALTED_WORK_LOCK",
            "experiment_instance_id": expected_instance_id,
            "errors": [],
            "by_slot": by_slot,
            "ledger_stats": lstats,
            "planned_slots": len(stage1_slots) + len(stage3a_effective),
            "attempted_planned_slots": lstats["total_attempts"],
            "missing_unattempted_slots": [],
            "skipped_slot_ids": sorted(skipped_slot_ids),
            "skip_reasons": skip_reasons,
        }

    # Record HOLD prototype skips
    for pid in wl["hold_prototypes"]:
        for cond in CONDITIONS:
            wk = f"{pid}__{cond}"
            for s in (
                f"stage2a::{wk}",
                f"stage2b::{wk}",
                f"stage3b::stage2a::{wk}",
                f"stage3b::stage2b::{wk}",
                f"stage4a::{wk}",
                f"stage4b::{wk}",
            ):
                skipped_slot_ids.append(s)
                skip_reasons[s] = "work_lock_prototype_hold"

    valid_wks = [f"{pid}__{cond}" for pid in wl["valid_prototypes"] for cond in CONDITIONS]
    required_by_stage: dict[str, list[str]] = {
        "stage1": list(stage1_slots),
        "stage3a": list(stage3a_effective),
        "stage2a": [f"stage2a::{wk}" for wk in valid_wks],
        "stage2b": [f"stage2b::{wk}" for wk in valid_wks],
        "stage3b": [],
        "stage4a": [f"stage4a::{wk}" for wk in valid_wks],
        "stage4b": [f"stage4b::{wk}" for wk in valid_wks],
    }
    effective_planned: list[str] = list(stage1_slots) + list(stage3a_effective)
    for wk in valid_wks:
        effective_planned.extend([f"stage2a::{wk}", f"stage2b::{wk}", f"stage4a::{wk}", f"stage4b::{wk}"])
        for solver in ("stage2a", "stage2b"):
            parent = by_slot.get(f"{solver}::{wk}")
            s3b_id = f"stage3b::{solver}::{wk}"
            if parent and parent.get("slot_status") != "COMPLETED":
                skipped_slot_ids.append(s3b_id)
                skip_reasons[s3b_id] = f"parent_{solver}_failed"
            else:
                effective_planned.append(s3b_id)
                required_by_stage["stage3b"].append(s3b_id)

    s_set = set(skipped_slot_ids)
    set_errs = []
    if not s_set.issubset(reg_set):
        set_errs.append("SET_INVARIANT_VIOLATION:S_not_subset_R")
    if a_set & s_set:
        set_errs.append(f"SET_EXCLUSIVITY_VIOLATION_A_AND_S:{sorted(a_set & s_set)[:5]}")
    if l_set & s_set:
        set_errs.append(f"SET_EXCLUSIVITY_VIOLATION_L_AND_S:{sorted(l_set & s_set)[:5]}")

    # WP-E1: Strict prior-stage completeness barrier across all 7 formal stages
    for idx_next, s_next in enumerate(FORMAL_STAGE_ORDER):
        if s_next not in stage_first_att:
            continue
        for s_prev in FORMAL_STAGE_ORDER[:idx_next]:
            missing_prev = [s for s in required_by_stage[s_prev] if s not in t_set]
            if missing_prev:
                set_errs.append(
                    f"INCOMPLETE_PRIOR_STAGE:{s_prev}_missing_before_{s_next}:{missing_prev[:5]}"
                )

    missing_unattempted = [s for s in effective_planned if s not in lstats["attempt_counts"]]
    if missing_unattempted:
        store_status = "IN_PROGRESS"
    else:
        if len(a_set) + len(s_set) != 256 or (a_set | s_set) != reg_set:
            set_errs.append(f"CONSERVATION_256_VIOLATION:lenA={len(a_set)},lenS={len(s_set)}")
        has_missing_or_invalid = any(
            by_slot.get(s, {}).get("slot_status") != "COMPLETED" for s in effective_planned
        ) or bool(skipped_slot_ids)
        store_status = "COMPLETE_WITH_MISSING" if has_missing_or_invalid else "COMPLETE"

    if set_errs:
        return {
            "ok": False,
            "store_status": "INTEGRITY_ERROR",
            "experiment_instance_id": expected_instance_id,
            "errors": set_errs,
            "by_slot": by_slot,
            "ledger_stats": lstats,
            "planned_slots": 0,
            "attempted_planned_slots": 0,
            "missing_unattempted_slots": [],
            "skipped_slot_ids": [],
            "skip_reasons": {},
        }

    return {
        "ok": True,
        "store_status": store_status,
        "experiment_instance_id": expected_instance_id,
        "errors": [],
        "by_slot": by_slot,
        "ledger_stats": lstats,
        "planned_slots": len(effective_planned),
        "attempted_planned_slots": len(effective_planned) - len(missing_unattempted),
        "missing_unattempted_slots": missing_unattempted,
        "skipped_slot_ids": sorted(skipped_slot_ids),
        "skip_reasons": skip_reasons,
        "effective_planned_slots": sorted(effective_planned),
    }


def build_live_client_and_config(
    api_key: str,
    runtime_config: dict[str, Any] = RUNTIME_CONFIG,
) -> tuple[Any, Any, str]:
    """Unified SDK client + config builder used by BOTH precheck and live_api_call (V3.3-B-04)."""
    if not isinstance(api_key, str) or not api_key.strip():
        raise RunnerGuardError("PRECHECK_FAILED: GEMINI_API_KEY is missing")
    try:
        from google import genai  # type: ignore
        from google.genai import types  # type: ignore

        retry_opts = types.HttpRetryOptions(attempts=1)
        http_opts = types.HttpOptions(retry_options=retry_opts)
        client = genai.Client(api_key=api_key.strip(), http_options=http_opts)
        thinking_cfg = types.ThinkingConfig(thinking_budget=runtime_config["thinking_budget"])
        cfg = types.GenerateContentConfig(
            temperature=runtime_config["temperature"],
            max_output_tokens=runtime_config["max_output_tokens"],
            thinking_config=thinking_cfg,
            response_mime_type="application/json",
        )
        try:
            sdk_ver = importlib.metadata.version("google-genai")
        except Exception:
            sdk_ver = str(getattr(genai, "__version__", "UNKNOWN_SDK_VERSION"))
        return client, cfg, sdk_ver
    except RunnerGuardError:
        raise
    except Exception as exc:
        raise RunnerGuardError(f"PRECHECK_FAILED: google-genai SDK/config build failed: {exc}") from exc


def precheck_live_environment(out_dir: pathlib.Path) -> tuple[Any, Any, str]:
    """Verify API key, build reusable (client, cfg, sdk_ver), and check out_dir writability."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    client, cfg, sdk_ver = build_live_client_and_config(api_key, RUNTIME_CONFIG)
    try:
        probe_dir = out_dir / "production"
        probe_dir.mkdir(parents=True, exist_ok=True)
        probe = probe_dir / f".precheck_{os.getpid()}.tmp"
        probe.write_bytes(b"ok\n")
        probe.unlink()
    except Exception as exc:
        raise RunnerGuardError(f"PRECHECK_FAILED: out_dir not writable: {exc}") from exc
    return client, cfg, sdk_ver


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
    if work_lock_gate_v3.normalized_char_len(base) > 205:
        base = base[:200] + "。"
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
            "new_factual_details_evidence": [],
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
            "primary_k1_reason": "",
            "secondary_k1_reason": "",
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
        "model_version": f"{model}-mock-v4.0",
        "finish_reason": "STOP",
        "token_usage": {"prompt_tokens": 500, "output_tokens": 250, "thinking_tokens": 100},
    }


def live_api_call(
    model: str,
    prompt_text: str,
    client: Any = None,
    cfg: Any = None,
    sdk_ver: str = "",
) -> dict[str, Any]:
    if client is None or cfg is None:
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        client, cfg, sdk_ver = build_live_client_and_config(api_key, RUNTIME_CONFIG)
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


def analyze_logs(
    log_path: pathlib.Path,
    ledger_path: pathlib.Path,
    expected_mode: str = "run",
    expected_bundle_sha: str = "",
    bootstrap_n: int = stats_analyzer_v3.DEFAULT_BOOTSTRAP_N,
    snapshot: dict[str, bytes] | None = None,
    export_human_audit_dir: pathlib.Path | None = None,
    budget_checkpoint_path: pathlib.Path | None = None,
    budget_fd: int | None = None,
) -> dict[str, Any]:
    """Strictly read-only analysis (writes human audit files ONLY if export_human_audit_dir set)."""
    if expected_mode == "run" and snapshot is None:
        if not expected_bundle_sha.strip():
            raise RunnerGuardError(
                "EXPECTED_BUNDLE_SHA256_REQUIRED: production analyze requires --expected-bundle-sha256"
            )
        ok_snap, _, snapshot, snap_errs = verify_phase2_lock_v3.load_verified_snapshot(
            expected_bundle_sha
        )
        if not ok_snap:
            raise RunnerGuardError(f"BUNDLE_VERIFICATION_FAILED: {'; '.join(snap_errs)}")

    protos, atoms, prompts = load_specs_and_prompts(snapshot)
    work_keys = [f"{pid}__{cond}" for pid in sorted(protos.keys()) for cond in CONDITIONS]
    cfg_sha = _sha256_json(RUNTIME_CONFIG)
    reg_sched_sha = compute_schedule_sha256(work_keys)

    store = validate_experiment_store(
        log_path=log_path,
        ledger_path=ledger_path,
        expected_mode=expected_mode,
        expected_bundle_sha=expected_bundle_sha.strip().lower(),
        expected_cfg_sha=cfg_sha,
        expected_schedule_sha=reg_sched_sha,
        protos=protos,
        atoms=atoms,
        prompts=prompts,
        budget_checkpoint_path=budget_checkpoint_path,
        budget_fd=budget_fd,
    )
    lstats = store["ledger_stats"]
    by_slot = store["by_slot"]
    completed_count = sum(1 for r in by_slot.values() if r.get("slot_status") == "COMPLETED")
    recorded_count = len(by_slot)
    attempted_sched_sha = _sha256_json(lstats["attempted_order"])
    attempted_set_sha = _sha256_json(sorted(lstats["attempted_order"]))
    effective_sched_sha = _sha256_json(store.get("effective_planned_slots", []))

    unknown_counts_by_stage = {st: 0 for st in FORMAL_STAGE_ORDER}
    successful_model_responses_by_stage = {st: 0 for st in FORMAL_STAGE_ORDER}
    for rec in by_slot.values():
        st = rec.get("stage")
        if st in unknown_counts_by_stage:
            if rec.get("slot_status") == "UNKNOWN":
                unknown_counts_by_stage[st] += 1
            elif rec.get("slot_status") == "COMPLETED":
                successful_model_responses_by_stage[st] += 1

    base_meta = {
        "store_status": store["store_status"],
        "experiment_instance_id": store.get("experiment_instance_id", ""),
        "total_attempted_slots": lstats["total_attempts"],
        "total_unique_slots_completed": completed_count,
        "total_unique_slots_recorded": recorded_count,
        "duplicate_slot_calls": lstats["duplicate_slot_calls"],
        "unknown_counts_by_stage": unknown_counts_by_stage,
        "successful_model_responses_by_stage": successful_model_responses_by_stage,
        "registered_schedule_sha256": reg_sched_sha,
        "effective_schedule_sha256": effective_sched_sha,
        "attempted_schedule_sha256": attempted_sched_sha,
        "attempted_slot_set_sha256": attempted_set_sha,
        "skipped_slot_ids": store["skipped_slot_ids"],
        "skip_reasons": store["skip_reasons"],
    }

    if not store["ok"]:
        return {
            **base_meta,
            "confirmatory_analysis_executed": False,
            "integrity_errors": store["errors"],
        }

    if store["store_status"] == "HALTED_TECHNICAL":
        return {
            **base_meta,
            "confirmatory_analysis_executed": False,
            "work_lock_decision": "HALTED_TECHNICAL",
            "technical_halt_reason": store.get("technical_halt_reason", "ALL_STAGE1_TRANSPORT_ERRORS"),
        }

    if store["store_status"] in ("IN_PROGRESS", "PENDING_RECOVERY"):
        return {
            **base_meta,
            "confirmatory_analysis_executed": False,
            "report_grade": "INTERIM_ONLY",
            "planned_slots": store["planned_slots"],
            "attempted_planned_slots": store["attempted_planned_slots"],
            "missing_unattempted_slots_count": len(store["missing_unattempted_slots"]),
        }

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
            **base_meta,
            "confirmatory_analysis_executed": False,
            "work_lock_decision": wl_summary["decision"],
            "stop_reasons": wl_summary["stop_reasons"],
            "hold_prototypes": wl_summary["hold_prototypes"],
            "n_valid_prototypes": wl_summary["n_valid"],
            "prototype_length_diagnostics": wl_summary["prototype_length_diagnostics"],
            "length_diagnostics_initial_population": wl_summary["length_diagnostics_initial_population"],
            "length_diagnostics_valid_population": wl_summary["length_diagnostics_valid_population"],
            "initial_planned_prototypes": wl_summary["length_diagnostics_initial_population"]["initial_planned_prototypes"],
            "initial_length_evaluable_prototypes": wl_summary["length_diagnostics_initial_population"]["initial_length_evaluable_prototypes"],
            "initial_length_excluded_prototypes": wl_summary["length_diagnostics_initial_population"]["initial_length_excluded_prototypes"],
            "initial_missing_cells": wl_summary["length_diagnostics_initial_population"]["initial_missing_cells"],
            "initial_length_diagnostic_complete": wl_summary["length_diagnostics_initial_population"]["initial_length_diagnostic_complete"],
            "manipulation_means": wl_summary["manipulation_means"],
            "manipulation_means_valid_population": wl_summary["manipulation_means_valid_population"],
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
    solver_statuses: dict[str, dict[str, str]] = {"stage2a": {}, "stage2b": {}}
    valid_stage2_count = 0
    self_insuff_count = 0

    for solver in ("stage2a", "stage2b"):
        for pid in valid_protos:
            for cond in CONDITIONS:
                wk = f"{pid}__{cond}"
                sk = f"{solver}::{wk}"
                r2 = by_slot.get(f"{solver}::{wk}")
                r3b = by_slot.get(f"stage3b::{sk}")
                solver_statuses[solver][wk] = r2.get("slot_status", "MISSING") if r2 else "MISSING"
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
            **base_meta,
            "confirmatory_analysis_executed": False,
            "work_lock_decision": "ANALYSIS_HALTED_INSUFFICIENT_VALID_DATA",
            "invalid_excluded_prototypes": invalid_excluded_protos,
            "n_valid_primary_I": len(ik_cells),
            "n_valid_primary_D": len(aha_cells),
            "max_tokens_accepted_count": max_tokens_accepted,
            "decision_pattern": dp,
        }

    ik_deltas = stats_analyzer_v3.compute_prototype_deltas(ik_cells)
    aha_deltas = stats_analyzer_v3.compute_prototype_deltas(aha_cells)
    # Primary D prototype delta bounds sanity check [-4.0, +4.0] (V3.2-B-03)
    for pid, dv in aha_deltas.items():
        if not (-4.0 <= dv["Delta_D"] <= 4.0):
            return {
                **base_meta,
                "store_status": "INTEGRITY_ERROR",
                "confirmatory_analysis_executed": False,
                "integrity_errors": [f"primary_D_delta_out_of_bounds:{pid}:{dv['Delta_D']}"],
            }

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
        human_sample_raw,
        works_by_key,
        solver_logs_valid,
        atoms,
        seed=INTERLEAVE_SEED,
        solver_statuses=solver_statuses,
    )
    total_scorable_human = sum(x["scorable_solver_responses_count"] for x in human_public_pkg)

    # Physical separation & pre-publication leak scan: export ONLY when export_human_audit_dir set (WP-4)
    stats_analyzer_v3.validate_human_audit_public_no_leaks(human_public_pkg)
    if export_human_audit_dir is not None:
        export_human_audit_dir.mkdir(parents=True, exist_ok=True)
        (export_human_audit_dir / "human_audit_public.json").write_bytes(
            (json.dumps(human_public_pkg, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        )
        (export_human_audit_dir / "human_audit_key_private.json").write_bytes(
            (json.dumps(human_private_key, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        )

    return {
        **base_meta,
        "confirmatory_analysis_executed": True,
        "work_lock_decision": wl_summary["decision"],
        "prototype_length_diagnostics": wl_summary["prototype_length_diagnostics"],
        "length_diagnostics_initial_population": wl_summary["length_diagnostics_initial_population"],
        "length_diagnostics_valid_population": wl_summary["length_diagnostics_valid_population"],
        "initial_planned_prototypes": wl_summary["length_diagnostics_initial_population"]["initial_planned_prototypes"],
        "initial_length_evaluable_prototypes": wl_summary["length_diagnostics_initial_population"]["initial_length_evaluable_prototypes"],
        "initial_length_excluded_prototypes": wl_summary["length_diagnostics_initial_population"]["initial_length_excluded_prototypes"],
        "initial_missing_cells": wl_summary["length_diagnostics_initial_population"]["initial_missing_cells"],
        "initial_length_diagnostic_complete": wl_summary["length_diagnostics_initial_population"]["initial_length_diagnostic_complete"],
        "n_valid_prototypes": len(valid_protos),
        "n_valid_primary_I": len(ik_cells),
        "n_valid_primary_D": len(aha_cells),
        "invalid_excluded_prototypes": invalid_excluded_protos,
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
        "human_spot_audit_total_scorable_responses": total_scorable_human,
        "human_spot_audit_export_pair_id": human_public_pkg[0]["export_pair_id"] if human_public_pkg else "",
        "human_spot_audit_blinding_protocol_note": stats_analyzer_v3.HUMAN_AUDIT_BLINDING_PROTOCOL_NOTE,
        "human_spot_audit_anonymized": human_public_pkg,
        "work_lock_cells": [
            {"prototype_id": c["prototype_id"], "condition_id": c["condition_id"], "status": c["status"], "reasons": c["reasons"]}
            for c in cell_lock_results
        ],
    }


def _acquire_lock(lock_path: pathlib.Path, error_code: str = "CONCURRENT_RUN_LOCKED") -> None:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"pid={os.getpid()}\n".encode("utf-8"))
        os.close(fd)
    except FileExistsError as exc:
        raise RunnerGuardError(f"{error_code}: {lock_path.name} already exists") from exc


def _release_lock(lock_path: pathlib.Path) -> None:
    if lock_path.is_file():
        lock_path.unlink()


def compute_cli_exit_code(report: dict[str, Any]) -> int:
    """Map store_status to explicit CLI exit code (V3.2-M-07)."""
    st = report.get("store_status", "")
    if st in ("COMPLETE", "COMPLETE_WITH_MISSING", "HALTED_WORK_LOCK"):
        return 0
    return 1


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
    export_human_audit_dir: pathlib.Path | None = None,
    budget_checkpoint_path: pathlib.Path | None = None,
    pre_send_mutator: Any = None,
) -> dict[str, Any]:
    if mode not in SUPPORTED_MODES:
        raise RunnerGuardError(f"UNSUPPORTED_EXECUTION_MODE: {mode!r}")
    if mode == "run" and api_fn is not None:
        raise RunnerGuardError("MOCK_API_FORBIDDEN_IN_PRODUCTION_RUN: use mode='mock-run' for injected api_fn")
    if mode == "run" and pre_send_mutator is not None:
        raise RunnerGuardError("PRE_SEND_MUTATOR_FORBIDDEN_IN_PRODUCTION_RUN")
    if mode == "mock-run" and api_fn is None:
        raise RunnerGuardError("MOCK_API_FN_REQUIRED: mode='mock-run' requires an explicit api_fn")
    if mode in ("run", "analyze") and out_dir is None:
        raise RunnerGuardError(f"OUT_DIR_REQUIRED: --out-dir is mandatory for --mode {mode}")

    temp_ctx = None
    if out_dir is None:
        temp_ctx = tempfile.TemporaryDirectory(prefix="phase2_v3_6_dryrun_")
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
                export_human_audit_dir=export_human_audit_dir,
                budget_checkpoint_path=budget_checkpoint_path,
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
        instance_path = default_instance_path(log_path)
        budget_path = (
            budget_checkpoint_path
            if budget_checkpoint_path is not None
            else default_budget_checkpoint_path(log_path)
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
            # WP-H: Acquire companion path lock in fixed order (run.lock -> budget.lock)
            _acquire_lock(budget_lock_path, "CONCURRENT_BUDGET_CHECKPOINT_LOCKED")
            budget_lock_acquired = True

            external_budget_specified = budget_checkpoint_path is not None
            # WP-M: Non-destructive protection for explicit --budget-checkpoint-path across ALL modes
            if external_budget_specified and (not resume) and budget_path.is_file():
                raise RunnerGuardError(
                    "EXISTING_BUDGET_CHECKPOINT_PROTECTED: explicit --budget-checkpoint-path already exists with resume=False"
                )

            has_any_store = (
                log_path.is_file()
                or ledger_path.is_file()
                or instance_path.is_file()
                or budget_path.is_file()
            )
            if mode == "run" and (not resume) and has_any_store:
                raise RunnerGuardError("EXISTING_LOG_PROTECTED: pass --resume or use a new --out-dir")
            # WP-J: Reject --resume on empty history for run/mock-run (zero new instance/budget/sends)
            if resume and mode in ("run", "mock-run") and not has_any_store:
                raise RunnerGuardError(
                    "RESUME_SOURCE_NOT_FOUND: no existing experiment artifacts found for --resume"
                )

            # WP-O: Open budget_fd directly, acquire OS-level exclusive lock on entity, verify FD & path
            budget_path.parent.mkdir(parents=True, exist_ok=True)
            existed_before = budget_path.exists()
            open_flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
            budget_fd = os.open(str(budget_path), open_flags, 0o600)
            created_fresh_budget = not existed_before
            _os_lock_fd_nonblocking(budget_fd, budget_path)
            os_lock_acquired = True

            budget_identity: tuple[int, int] = _verify_budget_fd_identity(budget_fd, budget_path)
            _verify_path_matches_identity(
                budget_path, budget_identity, "BUDGET_CHECKPOINT_LOCK_TARGET_MISMATCH"
            )

            live_client: Any = None
            live_cfg: Any = None
            sdk_ver = "MOCK_SDK"
            if mode == "run":
                live_client, live_cfg, sdk_ver = precheck_live_environment(out_dir)

            protos, atoms, prompts = load_specs_and_prompts(snapshot)
            registry = build_formal_slot_registry(protos)
            runtime_cfg_sha = _sha256_json(RUNTIME_CONFIG)
            work_keys = [f"{pid}__{cond}" for pid in sorted(protos.keys()) for cond in CONDITIONS]
            schedule_sha = compute_schedule_sha256(work_keys)
            commit_sha = _get_git_commit_sha()
            provenance_id = resolve_provenance_id(commit_sha, bundle_sha, distribution_id)
            run_id = f"RUN_{uuid.uuid4().hex[:12].upper()}"

            if mode in ("dry-run", "mock-run") and not resume:
                for p in (log_path, ledger_path, instance_path):
                    if p.is_file():
                        p.unlink()
                if not external_budget_specified:
                    os.lseek(budget_fd, 0, os.SEEK_SET)
                    os.ftruncate(budget_fd, 0)
                    os.fsync(budget_fd)

            completed_by_slot: dict[str, dict[str, Any]] = {}
            attempted_slots: set[str] = set()
            latest_ledger_status: dict[str, str] = {}
            total_attempts = 0
            experiment_instance_id = ""

            if resume and has_any_store:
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
                    prompts=prompts,
                    instance_path=instance_path,
                    budget_checkpoint_path=budget_path,
                    budget_fd=budget_fd,
                )
                if not store["ok"]:
                    raise RunnerGuardError(f"RESUME_INTEGRITY_ERROR: {'; '.join(store['errors'])}")
                if store["store_status"] == "PENDING_RECOVERY":
                    raise RunnerGuardError(
                        f"PENDING_RECOVERY: unterminated ATTEMPTED slots found: {store['missing_unattempted_slots']}"
                    )
                completed_by_slot = dict(store["by_slot"])
                lstats = store["ledger_stats"]
                latest_ledger_status = dict(lstats["latest_status"])
                attempted_slots = set(latest_ledger_status.keys())
                total_attempts = lstats["total_attempts"]
                inst_doc = json.loads(instance_path.read_text(encoding="utf-8"))
                experiment_instance_id = inst_doc["experiment_instance_id"]
                reg_runs = list(inst_doc.get("registered_run_ids", []))
                reg_runs.append(run_id)
                inst_doc["registered_run_ids"] = reg_runs
                _write_json_flush(instance_path, inst_doc)
            else:
                experiment_instance_id = f"INST_{secrets.token_hex(8).upper()}"
                _write_json_flush(
                    instance_path,
                    {
                        "experiment_id": EXPERIMENT_ID,
                        "experiment_instance_id": experiment_instance_id,
                        "bundle_sha256": bundle_sha,
                        "execution_mode": mode,
                        "registered_run_ids": [run_id],
                    },
                )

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
                puzzle_text: str | None = None,
            ) -> dict[str, Any]:
                nonlocal total_attempts, api_calls_made_this_run, live_client, live_cfg, sdk_ver, budget_identity, reservations_written_this_run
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

                # Explicit mode guard & pre-send local SDK check BEFORE writing budget/ATTEMPTED (WP-1)
                if mode == "mock-run":
                    if api_fn is None:
                        raise RunnerGuardError("MOCK_API_FN_REQUIRED: mode='mock-run' requires api_fn")
                elif mode == "run":
                    if api_fn is not None:
                        raise RunnerGuardError("MOCK_API_FORBIDDEN_IN_PRODUCTION_RUN")
                    if live_client is None or live_cfg is None:
                        try:
                            api_key = os.environ.get("GEMINI_API_KEY", "").strip()
                            live_client, live_cfg, sdk_ver = build_live_client_and_config(
                                api_key, RUNTIME_CONFIG
                            )
                        except Exception as exc:
                            raise TechnicalHaltError(
                                f"PRE_SEND_SDK_BUILD_FAILED:{slot_id}:{exc}"
                            ) from exc
                elif mode != "dry-run":
                    raise RunnerGuardError(f"UNSUPPORTED_EXECUTION_MODE: {mode!r}")

                reg = registry[slot_id]
                if pre_send_mutator is not None and mode == "mock-run":
                    payload, prompt_text = pre_send_mutator(slot_id, stage, payload, prompt_text)

                req_anon_id = None if stage == "stage1" else payload.get("anonymous_id")

                # WP-F: Pre-send independent expected payload & prompt verification BEFORE budget/ATTEMPTED/SDK
                saved_works: dict[str, dict[str, Any]] = {}
                saved_solvers: dict[str, dict[str, Any]] = {}
                for csid, crec in completed_by_slot.items():
                    if crec.get("slot_status") == "COMPLETED" and isinstance(crec.get("parsed"), dict):
                        creg = registry[csid]
                        if creg["stage"] == "stage1":
                            saved_works[creg["work_key"]] = crec["parsed"]
                        elif creg["stage"] in ("stage2a", "stage2b"):
                            saved_solvers[csid] = crec["parsed"]
                try:
                    exp_payload, exp_prompt = build_stage_request_materials(
                        reg=reg,
                        protos=protos,
                        atoms=atoms,
                        prompts=prompts,
                        works_by_key=saved_works,
                        solver_logs_by_slot=saved_solvers,
                        req_anon_id=req_anon_id,
                    )
                except Exception as exc:
                    raise PreSendIntegrityError(f"PRE_SEND_RECONSTRUCTED_REQUEST_FAILED:{slot_id}:{exc}") from exc

                payload_sha = _sha256_json(payload)
                prompt_sha = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
                if payload != exp_payload or payload_sha != _sha256_json(exp_payload):
                    raise PreSendIntegrityError(f"PRE_SEND_RECONSTRUCTED_PAYLOAD_MISMATCH:{slot_id}")
                if prompt_text != exp_prompt or prompt_sha != hashlib.sha256(exp_prompt.encode("utf-8")).hexdigest():
                    raise PreSendIntegrityError(f"PRE_SEND_RECONSTRUCTED_PROMPT_MISMATCH:{slot_id}")

                meta_stamp = {
                    "experiment_id": EXPERIMENT_ID,
                    "experiment_instance_id": experiment_instance_id,
                    "execution_mode": mode,
                    "is_mock": is_mock,
                    "response_origin": resp_origin,
                    "commit_sha": commit_sha,
                    "provenance_id": provenance_id,
                    "google_genai_sdk_version": sdk_ver,
                    "bundle_sha256": bundle_sha,
                    "runtime_config_sha256": runtime_cfg_sha,
                    "schedule_sha256": schedule_sha,
                    "run_id": run_id,
                }
                req_stamp = {
                    "slot_id": slot_id,
                    "stage": reg["stage"],
                    "work_key": reg["work_key"],
                    "prototype_id": reg["prototype_id"],
                    "condition_id": reg["condition_id"],
                    "model_requested": reg["model_requested"],
                    "solver_parent": reg["solver_parent"],
                    "request_anonymous_id": req_anon_id,
                    "payload_sha256": payload_sha,
                    "prompt_sha256": prompt_sha,
                }

                # WP-E2 & WP-O: Verify held FD identity + st_nlink == 1 + path match, append directly to budget_fd
                budget_identity = _append_budget_reservation_on_fd(
                    budget_fd,
                    budget_path,
                    {
                        "experiment_id": EXPERIMENT_ID,
                        "experiment_instance_id": experiment_instance_id,
                        "reservation_seq": total_attempts + 1,
                        "slot_id": slot_id,
                        "stage": reg["stage"],
                        "bundle_sha256": bundle_sha,
                        "run_id": run_id,
                    },
                    expected_identity=budget_identity,
                )
                reservations_written_this_run += 1
                _append_jsonl_flush(
                    ledger_path,
                    {**meta_stamp, **req_stamp, "status": "ATTEMPTED"},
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
                    if mode == "dry-run":
                        resp = (
                            api_fn(stage, model, payload, context_meta)
                            if api_fn is not None
                            else mock_api_call(stage, model, payload, context_meta)
                        )
                    elif mode == "mock-run":
                        resp = api_fn(stage, model, payload, context_meta)
                    elif mode == "run":
                        resp = live_api_call(
                            model, prompt_text, client=live_client, cfg=live_cfg, sdk_ver=sdk_ver
                        )
                    else:
                        raise RunnerGuardError(f"UNSUPPORTED_EXECUTION_MODE: {mode!r}")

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
                            stage,
                            parsed,
                            expected_ids,
                            atom_ids,
                            decisive_atom_ids,
                            puzzle_text=puzzle_text,
                            max_high_info_count=len(protos[reg["prototype_id"]]["high_info_elements"]),
                        )
                        if not v_ok:
                            slot_status = "INVALID"
                            parse_error = "schema_validation_failed: " + "; ".join(v_errs)
                except Exception as exc:
                    slot_status = "UNKNOWN"
                    parse_error = f"transport_or_runtime_error: {exc}"

                parsed_for_store = parsed if slot_status == "COMPLETED" else None
                raw_resp_sha = (
                    hashlib.sha256(raw_text.encode("utf-8")).hexdigest() if raw_text else None
                )
                parsed_canon_sha = (
                    _sha256_json(parsed_for_store) if parsed_for_store is not None else None
                )

                _append_jsonl_flush(
                    ledger_path,
                    {
                        **meta_stamp,
                        **req_stamp,
                        "raw_response_sha256": raw_resp_sha,
                        "parsed_canon_sha256": parsed_canon_sha,
                        "status": slot_status,
                    },
                )
                record = {
                    **meta_stamp,
                    "slot_id": slot_id,
                    "slot_status": slot_status,
                    "stage": reg["stage"],
                    "model_requested": reg["model_requested"],
                    "model_version": model_ver,
                    "finish_reason": finish_reason,
                    "token_usage": token_usage,
                    "runtime_config": RUNTIME_CONFIG,
                    "anonymous_id": req_anon_id,
                    "work_key": reg["work_key"],
                    "prototype_id": reg["prototype_id"],
                    "condition_id": reg["condition_id"],
                    "solver_parent": reg["solver_parent"],
                    "payload_sha256": payload_sha,
                    "prompt_sha256": prompt_sha,
                    "raw_response_sha256": raw_resp_sha,
                    "parsed_canon_sha256": parsed_canon_sha,
                    "raw_response": raw_text,
                    "parse_error": parse_error,
                    "parsed": parsed_for_store,
                }
                _append_jsonl_flush(log_path, record)
                completed_by_slot[slot_id] = record
                return record

            try:
                # Stage 1 (32)
                works_by_key: dict[str, dict[str, Any]] = {}
                for wk in build_interleaved_order(work_keys, "stage1"):
                    pid, cond = wk.split("__")
                    proto = protos[pid]
                    tpl = prompts[f"prompts/v4/gen_{cond}.md"]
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

                # Stage 3A (32; SKIPPED if parent Stage 1 failed)
                anon_3a = payload_sanitizer_v3.issue_stage_anonymous_ids(work_keys)
                tpl_3a = prompts["prompts/v4/eval_stage3a_manipulation_check.md"]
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
                            puzzle_text=work.get("puzzle", ""),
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
                        log_path,
                        ledger_path,
                        expected_mode=mode,
                        expected_bundle_sha=bundle_sha,
                        bootstrap_n=bootstrap_n,
                        snapshot=snapshot,
                        export_human_audit_dir=export_human_audit_dir,
                        budget_checkpoint_path=budget_path,
                        budget_fd=budget_fd,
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
                    log_path,
                    ledger_path,
                    expected_mode=mode,
                    expected_bundle_sha=bundle_sha,
                    bootstrap_n=bootstrap_n,
                    snapshot=snapshot,
                    export_human_audit_dir=export_human_audit_dir,
                    budget_checkpoint_path=budget_path,
                    budget_fd=budget_fd,
                )
                report["mode"] = mode
                report["api_calls_made_this_run"] = api_calls_made_this_run
                report["max_api_calls_cap"] = max_api_calls
                return report
            except PreSendIntegrityError as exc:
                return {
                    "mode": mode,
                    "experiment_instance_id": experiment_instance_id,
                    "store_status": "INTEGRITY_ERROR",
                    "confirmatory_analysis_executed": False,
                    "integrity_errors": [str(exc)],
                    "api_calls_made_this_run": api_calls_made_this_run,
                    "total_attempted_slots": total_attempts,
                    "max_api_calls_cap": max_api_calls,
                }
            except TechnicalHaltError as exc:
                return {
                    "mode": mode,
                    "experiment_instance_id": experiment_instance_id,
                    "store_status": "HALTED_TECHNICAL",
                    "confirmatory_analysis_executed": False,
                    "technical_halt_reason": str(exc),
                    "api_calls_made_this_run": api_calls_made_this_run,
                    "total_attempted_slots": total_attempts,
                    "max_api_calls_cap": max_api_calls,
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
    parser = argparse.ArgumentParser(description="JCREATIVE_02 Phase 2 V4.0 256-API runner")
    parser.add_argument("--mode", choices=["dry-run", "mock-run", "run", "analyze"], default="dry-run")
    parser.add_argument("--out-dir", type=str, default="", help="Output directory (mandatory for run/analyze)")
    parser.add_argument("--resume", action="store_true", help="Resume from existing log")
    parser.add_argument("--expected-bundle-sha256", type=str, default="", help="Mandatory for run & prod analyze")
    parser.add_argument("--analyze-source", choices=["production", "dry-run", "mock-run"], default="production")
    parser.add_argument("--distribution-id", type=str, default="", help="Optional distribution provenance ID")
    parser.add_argument(
        "--export-human-audit-dir",
        type=str,
        default="",
        help="Optional explicit directory to export separated human_audit_public.json and human_audit_key_private.json",
    )
    parser.add_argument(
        "--budget-checkpoint-path",
        type=str,
        default="",
        help="Optional independent path for append-only budget reservation checkpoint ledger",
    )
    args = parser.parse_args(argv)

    out_dir = pathlib.Path(args.out_dir) if args.out_dir else None
    export_dir = pathlib.Path(args.export_human_audit_dir) if args.export_human_audit_dir else None
    budget_p = pathlib.Path(args.budget_checkpoint_path) if args.budget_checkpoint_path else None
    try:
        summary = run_pipeline(
            mode=args.mode,
            out_dir=out_dir,
            resume=args.resume,
            expected_bundle_sha256=args.expected_bundle_sha256,
            analyze_source=args.analyze_source,
            distribution_id=args.distribution_id,
            export_human_audit_dir=export_dir,
            budget_checkpoint_path=budget_p,
        )
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return compute_cli_exit_code(summary)
    except (
        RunnerGuardError,
        ApiCapExceededError,
        stats_analyzer_v3.HumanAuditBlindLeakError,
    ) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
