#!/usr/bin/env python3
"""Production 432-slot verifier, runner, isolated scorer, and analyzer for CYCLE_2B_INDEPENDENT_HOLDOUT (DESIGN_V1).

Modes:
- verify-seal : Verify preregistration lock trust anchor, sealed suite master SHA-256 hashes,
                complete file set (no extra files/symlinks), and all 144 sealed files in memory.
- run         : Verify seal & schedule, enforce immutable existing locks, validate attempt history &
                resume freeze rules, execute remaining slots (generation ONLY, zero grading/score_int)
                with pre-call STARTED fsync and cumulative 3-attempt cap, and exclusively write
                cycle2b_generation_lock.json once all 432 responses are complete and validated.
- score       : Verify seal, schedule, Generation Lock, and attempt history; enforce immutable existing
                Scoring Lock; grade all 432 raw responses inside an isolated subprocess
                (python -B -I, API credentials stripped, byte-verified compile/exec); exclusively write
                cycle2b_scores_432.jsonl and cycle2b_scoring_lock.json.
- analyze     : Verify seal, schedule, Generation Lock, Scoring Lock, and attempt history; validate all
                432 records 1-to-1; independently re-grade in isolated subprocess; run exact 1D-DP
                primary test, 3-comparison Holm-Bonferroni secondary family (Trap, Clean, Trap x Clean),
                Historical Mixture (2/3 Trap, 1/3 Clean), Satterthwaite & Stratified Bootstrap CIs,
                and LOO robustness suites.
- dry-run     : Isolated end-to-end verification under <output_dir>/dry_run (zero API calls, never touches production).

Scientific Guards:
- AST assert == 0
- Zero missing-value imputation; thinking_tokens=None preserved as null; raw SDK token counts never clipped
- Strict two-stage immutable locks (O_EXCL creation; zero silent overwrite or repair)
- Physical & logical isolation between dry_run and production outputs
- Single-read byte-verified sealed suite & isolated credential-stripped scoring subprocess
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import time
import uuid
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.dp_exact_test import (
    compute_leave_one_out_suites,
    exact_sign_flip_integer,
    stratified_bootstrap_ci,
    stratified_satterthwaite_ci,
)
from scripts.generate_cycle2b_manifest import (
    GROUP_G3,
    GROUP_G5,
    generate_cycle2b_manifest,
)
from scripts.grade_common_v2 import (
    extract_final_submission,
    validate_int_score,
)
from src.prompt_builder import build_g3_and_g5, verify_g3_g5_parity


SEALED_MANIFEST_NAME = "suite_v2_sealed_manifest.json"
SEALED_SHA256SUMS_NAME = "suite_v2_SHA256SUMS.txt"

SCHEDULE_FILENAME = "cycle2b_schedule_432.json"
ATTEMPT_LOG_FILENAME = "cycle2b_attempt_log.jsonl"
GENERATIONS_FILENAME = "cycle2b_generations_432.jsonl"
GENERATION_LOCK_FILENAME = "cycle2b_generation_lock.json"
SCORES_FILENAME = "cycle2b_scores_432.jsonl"
SCORING_LOCK_FILENAME = "cycle2b_scoring_lock.json"
RUN_STATUS_FILENAME = "cycle2b_run_status.json"
REPORT_JSON_FILENAME = "cycle2b_analysis_report.json"
REPORT_MD_FILENAME = "cycle2b_analysis_summary.md"
DRY_RUN_MARKER_FILENAME = ".dry_run_marker"

TRUSTED_LOCK_REL_PATH = "manifests/cycle2b_preregistration_lock.json"
TRUSTED_MANIFEST_REL_PATH = "manifests/sha256_manifest.json"

EXPECTED_EXPERIMENT_ID = "CYCLE_2B_INDEPENDENT_HOLDOUT"
EXPECTED_DESIGN_PROFILE = "DESIGN_V1"
EXPECTED_MODEL_ID = "gemini-3.5-flash-lite"
EXPECTED_MAX_OUTPUT_TOKENS = 8192
EXPECTED_TEMPERATURE = 0.3
EXPECTED_GROUPS = [GROUP_G3, GROUP_G5]
EXPECTED_TASK_COUNT = 72
EXPECTED_REPS = 3
EXPECTED_SEALED_FILES = 144
EXPECTED_SLOTS = 432
EXPECTED_BOOTSTRAP_ITERATIONS = 100000
EXPECTED_BOOTSTRAP_SEED = 20261225
DRY_RUN_BOOTSTRAP_ITERATIONS = 500
MAX_RETRIES = 3

VALID_ATTEMPT_STATUSES: Set[str] = {
    "STARTED",
    "SUCCESS",
    "FAILED_RETRYABLE",
    "FAILED_TERMINAL",
    "UNKNOWN_INTERRUPTED",
}

EXPECTED_AUTHOR_SOURCE_MAP: Dict[str, str] = {
    "source_a": "Source A",
    "source_b": "Source B",
    "source_c": "Source C",
}

SCHEDULE_CORE_KEYS: Tuple[str, ...] = (
    "schema_version",
    "experiment_id",
    "design_version",
    "coin_seed",
    "block_seed",
    "backend",
    "model_id",
    "max_output_tokens",
    "temperature",
    "max_attempts",
    "task_count",
    "block_count",
    "slot_count",
    "task_coins",
    "slots",
)

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

_SENSITIVE_ENV_SUBSTRINGS: Tuple[str, ...] = (
    "API_KEY",
    "TOKEN",
    "SECRET",
    "CREDENTIAL",
    "AUTH",
    "PASSWORD",
    "PASSWD",
    "GEMINI",
    "GOOGLE",
    "OPENAI",
    "ANTHROPIC",
    "AWS_",
    "AZURE_",
    "GCP_",
)

_SAFE_SUBPROCESS_ENV_KEYS: Tuple[str, ...] = (
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "TMPDIR",
    "HOME",
    "LANG",
    "LC_ALL",
    "LOCALAPPDATA",
)

# Isolated subprocess worker script (zero assert statements, byte-verified compile/exec, strict int check)
_ISOLATED_SCORER_WORKER = r'''
import base64
import hashlib
import json
import sys
import types

def main():
    payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    graders_spec = payload["graders"]
    items = payload["items"]

    loaded_graders = {}
    for tid, ginfo in graders_spec.items():
        source_bytes = base64.b64decode(ginfo["source_b64"].encode("ascii"))
        expected_sha = ginfo["expected_sha256"].lower()
        actual_sha = hashlib.sha256(source_bytes).hexdigest()
        if actual_sha != expected_sha:
            raise RuntimeError(f"SUBPROCESS_GRADER_HASH_MISMATCH:{tid}:{expected_sha}:{actual_sha}")
        mod = types.ModuleType(f"isolated_grader_{tid}")
        mod.__file__ = ginfo["rel_path"]
        code_obj = compile(source_bytes, ginfo["rel_path"], "exec", dont_inherit=True)
        exec(code_obj, mod.__dict__)
        fn = getattr(mod, "grade", None)
        if not callable(fn):
            raise RuntimeError(f"SUBPROCESS_GRADER_MISSING_FN:{tid}")
        loaded_graders[tid] = fn

    results = []
    for item in items:
        slot_idx = item["slot_idx"]
        tid = item["task_id"]
        raw_text = item["raw_text"]
        score = loaded_graders[tid](raw_text)
        if type(score) is not int or score < 0 or score > 100:
            raise RuntimeError(
                f"SUBPROCESS_INVALID_SCORE_RETURN:slot={slot_idx}:task={tid}:type={type(score).__name__}:val={score!r}"
            )
        results.append({"slot_idx": slot_idx, "task_id": tid, "score_int": score})

    sys.stdout.buffer.write(json.dumps({"ok": True, "results": results}, ensure_ascii=False).encode("utf-8"))
    sys.stdout.buffer.flush()

if __name__ == "__main__":
    main()
'''


class SealVerificationError(RuntimeError):
    """Raised when preregistration lock, sealed suite, schedule, attempt history, or two-stage lock verification fails (INVALID)."""


class ExecutionAbortError(RuntimeError):
    """Raised when API execution fails and aborts cleanly without 0-score pollution."""


class IncompleteDataError(ExecutionAbortError):
    """Raised when confirmatory data is incomplete or frozen (INCOMPLETE_CONFIRMATORY_DATA)."""


class EmptyAPIResponseError(RuntimeError):
    """Raised when SDK returns an abnormal completely empty response (no text, no candidates, no usage, no finish_reason)."""


class ScoringExecutionError(RuntimeError):
    """Raised when isolated scoring subprocess crashes, times out, or returns an invalid score."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp_path), str(target))
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _atomic_write_json(target: Path, obj: Any) -> str:
    data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    _atomic_write_bytes(target, data)
    return _sha256_bytes(data)


def _write_exclusive_json(target: Path, obj: Any) -> str:
    """Create a lock file exclusively (O_CREAT | O_EXCL | O_WRONLY) so overwriting an existing lock is physically impossible (E-R1)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    try:
        fd = os.open(str(target), flags, 0o600)
    except FileExistsError as exc:
        raise SealVerificationError(
            f"LOCK_IMMUTABLE_OVERWRITE_FORBIDDEN: lock file already exists at {target}"
        ) from exc
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
    except Exception:
        if target.exists():
            try:
                target.unlink()
            except OSError:
                pass
        raise
    return _sha256_bytes(data)


def _is_hex64(val: Any) -> bool:
    return isinstance(val, str) and bool(_HEX64_RE.match(val.lower()))


def _derive_seeds(assignment_seed: int) -> Tuple[int, int]:
    """Derive independent coin_seed and block_seed deterministically from assignment_seed."""
    if type(assignment_seed) is not int:
        raise ValueError(f"assignment_seed must be int, got {type(assignment_seed).__name__}.")
    coin_seed = assignment_seed
    block_digest = hashlib.sha256(f"{assignment_seed}:block_order".encode("utf-8")).hexdigest()
    block_seed = int(block_digest[:8], 16)
    if block_seed == coin_seed:
        block_seed += 1
    return coin_seed, block_seed


def resolve_work_dir(output_dir: Path, execution_mode: str) -> Path:
    """Physically isolate production and dry_run output directories and block cross-contamination."""
    if execution_mode not in ("production", "dry_run"):
        raise ValueError(f"Unsupported execution_mode: {execution_mode!r}")

    base = output_dir.resolve()
    if execution_mode == "production":
        if base.name == "dry_run" or (base / DRY_RUN_MARKER_FILENAME).exists():
            raise SealVerificationError(
                f"DRY_RUN_CONTAMINATION_DETECTED: production mode cannot target dry_run directory ({base})."
            )
        work_dir = base / "production"
        if work_dir.exists():
            if (work_dir / DRY_RUN_MARKER_FILENAME).exists():
                raise SealVerificationError(
                    f"DRY_RUN_CONTAMINATION_DETECTED: found {DRY_RUN_MARKER_FILENAME} inside {work_dir}."
                )
            for item in work_dir.iterdir():
                if "dry_run" in item.name.lower():
                    raise SealVerificationError(
                        f"DRY_RUN_CONTAMINATION_DETECTED: unexpected dry_run artifact '{item.name}' in {work_dir}."
                    )
        return work_dir

    return base / "dry_run"


def _write_dry_run_marker(work_dir: Path, run_id: str) -> None:
    marker_path = work_dir / DRY_RUN_MARKER_FILENAME
    if marker_path.is_file():
        return
    payload = {
        "execution_mode": "dry_run",
        "run_id": run_id,
        "created_utc": _utc_now_iso(),
        "note": "Isolated dry-run output directory. Rejected by all production modes.",
    }
    _atomic_write_json(marker_path, payload)


def load_lock_file(
    lock_file: Path,
    *,
    execution_mode: str = "production",
    repo_root: Path = REPO_ROOT,
    trusted_manifest_path: Optional[Path] = None,
) -> Tuple[Dict[str, Any], str]:
    """Read preregistration lock once, validate all DESIGN_V1 fields/types, and enforce repo trust anchor in production."""
    if not lock_file.is_file():
        raise SealVerificationError(f"PREREGISTRATION_LOCK_MISSING: {lock_file}")
    lock_bytes = lock_file.read_bytes()
    lock_sha256 = _sha256_bytes(lock_bytes)
    try:
        lock = json.loads(lock_bytes.decode("utf-8"))
    except Exception as exc:
        raise SealVerificationError(f"PREREGISTRATION_LOCK_INVALID_JSON: {exc}") from exc

    if not isinstance(lock, dict):
        raise SealVerificationError("PREREGISTRATION_LOCK_INVALID: root must be a JSON object.")

    if lock.get("experiment_id") != EXPECTED_EXPERIMENT_ID:
        raise SealVerificationError(
            f"PREREGISTRATION_LOCK_INVALID: experiment_id={lock.get('experiment_id')!r} != {EXPECTED_EXPERIMENT_ID!r}"
        )
    if lock.get("design_profile") != EXPECTED_DESIGN_PROFILE:
        raise SealVerificationError(
            f"PREREGISTRATION_LOCK_INVALID: design_profile={lock.get('design_profile')!r} != {EXPECTED_DESIGN_PROFILE!r}"
        )
    if not isinstance(lock.get("target_model"), str) or not lock["target_model"].strip():
        raise SealVerificationError("PREREGISTRATION_LOCK_INVALID: target_model must be a non-empty string.")
    if execution_mode == "production" and lock["target_model"] != EXPECTED_MODEL_ID:
        raise SealVerificationError(
            f"PREREGISTRATION_LOCK_INVALID: target_model={lock['target_model']!r} != {EXPECTED_MODEL_ID!r}"
        )

    for int_key, expected_val in (
        ("max_output_tokens", EXPECTED_MAX_OUTPUT_TOKENS),
        ("total_tasks", EXPECTED_TASK_COUNT),
        ("replications_per_group", EXPECTED_REPS),
        ("total_slots", EXPECTED_SLOTS),
        ("bootstrap_iterations", EXPECTED_BOOTSTRAP_ITERATIONS),
        ("bootstrap_seed", EXPECTED_BOOTSTRAP_SEED),
    ):
        val = lock.get(int_key)
        if type(val) is not int or val != expected_val:
            raise SealVerificationError(
                f"PREREGISTRATION_LOCK_INVALID: {int_key}={val!r} (type={type(val).__name__}) != {expected_val!r}"
            )

    temp = lock.get("temperature")
    if isinstance(temp, bool) or not isinstance(temp, (int, float)) or not math.isfinite(float(temp)):
        raise SealVerificationError(f"PREREGISTRATION_LOCK_INVALID: temperature={temp!r}")
    if float(temp) != EXPECTED_TEMPERATURE:
        raise SealVerificationError(
            f"PREREGISTRATION_LOCK_INVALID: temperature={temp!r} != {EXPECTED_TEMPERATURE!r}"
        )

    if lock.get("groups") != EXPECTED_GROUPS:
        raise SealVerificationError(
            f"PREREGISTRATION_LOCK_INVALID: groups={lock.get('groups')!r} != {EXPECTED_GROUPS!r}"
        )

    for seed_key in ("assignment_seed", "coin_seed", "block_seed"):
        if type(lock.get(seed_key)) is not int:
            raise SealVerificationError(
                f"PREREGISTRATION_LOCK_INVALID: {seed_key} must be strict int, got {type(lock.get(seed_key)).__name__}."
            )
    if lock["coin_seed"] == lock["block_seed"]:
        raise SealVerificationError("PREREGISTRATION_LOCK_INVALID: coin_seed and block_seed must be distinct.")

    derived_coin, derived_block = _derive_seeds(lock["assignment_seed"])
    if lock["coin_seed"] != derived_coin or lock["block_seed"] != derived_block:
        raise SealVerificationError(
            f"PREREGISTRATION_LOCK_INVALID: coin_seed/block_seed ({lock['coin_seed']}, {lock['block_seed']}) "
            f"do not match assignment_seed={lock['assignment_seed']} derivation ({derived_coin}, {derived_block})."
        )

    src_map = lock.get("author_source_mapping")
    if src_map != EXPECTED_AUTHOR_SOURCE_MAP:
        raise SealVerificationError(
            f"PREREGISTRATION_LOCK_INVALID: author_source_mapping={src_map!r} != {EXPECTED_AUTHOR_SOURCE_MAP!r}"
        )

    for hkey in ("expected_schedule_manifest_sha256", "expected_schedule_body_canon_sha256"):
        if not _is_hex64(lock.get(hkey)):
            raise SealVerificationError(f"PREREGISTRATION_LOCK_INVALID: {hkey}={lock.get(hkey)!r}")

    ref = lock.get("sealed_suite_reference")
    if not isinstance(ref, Mapping):
        raise SealVerificationError("PREREGISTRATION_LOCK_INVALID: missing 'sealed_suite_reference'.")
    for key in ("manifest_master_sha256", "sha256sums_master_sha256"):
        if not _is_hex64(ref.get(key)):
            raise SealVerificationError(f"PREREGISTRATION_LOCK_INVALID: sealed_suite_reference.{key}={ref.get(key)!r}")

    if execution_mode == "production":
        manifest_path = trusted_manifest_path if trusted_manifest_path is not None else (repo_root / TRUSTED_MANIFEST_REL_PATH)
        if not manifest_path.is_file():
            raise SealVerificationError(f"TRUSTED_REPO_MANIFEST_MISSING: {manifest_path}")
        repo_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        files_dict = repo_manifest.get("files")
        if not isinstance(files_dict, Mapping) or TRUSTED_LOCK_REL_PATH not in files_dict:
            raise SealVerificationError(
                f"TRUSTED_REPO_MANIFEST_INVALID: missing entry for {TRUSTED_LOCK_REL_PATH}."
            )
        trusted_entry = files_dict[TRUSTED_LOCK_REL_PATH]
        trusted_sha = trusted_entry.get("sha256") if isinstance(trusted_entry, Mapping) else None
        if not _is_hex64(trusted_sha):
            raise SealVerificationError(f"TRUSTED_REPO_MANIFEST_INVALID: bad sha256 for {TRUSTED_LOCK_REL_PATH}.")
        if lock_sha256 != str(trusted_sha).lower():
            raise SealVerificationError(
                f"PREREGISTRATION_LOCK_UNTRUSTED_OR_TAMPERED: actual_sha256={lock_sha256}, "
                f"trusted_sha256={str(trusted_sha).lower()}"
            )

    return lock, lock_sha256


def _parse_sha256sums(sums_text: str) -> Dict[str, str]:
    entries: Dict[str, str] = {}
    for line_no, raw_line in enumerate(sums_text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise SealVerificationError(f"Malformed SHA256SUMS line {line_no}: {raw_line!r}")
        digest, rel_path = parts[0].lower(), parts[1].strip().lstrip("*").replace("\\", "/")
        if not _is_hex64(digest):
            raise SealVerificationError(f"Invalid SHA-256 digest on line {line_no}: {digest!r}")
        if rel_path in entries:
            raise SealVerificationError(f"Duplicate path in SHA256SUMS: {rel_path}")
        entries[rel_path] = digest
    return entries


def _extract_manifest_file_entries(manifest_obj: Mapping[str, Any]) -> Tuple[Dict[str, str], Dict[str, int]]:
    """Extract ({rel_posix_path: sha256}, {rel_posix_path: bytes}) from suite_v2_sealed_manifest.json.

    Supports both the real suite_v2 schema (`tasks` list with `json_relpath`/`json_bytes`/`json_sha256`
    and `grader_relpath`/`grader_bytes`/`grader_sha256`) and legacy/synthetic `files` dict/list layouts.
    """
    hashes: Dict[str, str] = {}
    sizes: Dict[str, int] = {}

    tasks_field = manifest_obj.get("tasks")
    if isinstance(tasks_field, list):
        for item in tasks_field:
            if not isinstance(item, Mapping):
                continue
            for p_keys, h_key, b_key in (
                (("json_relpath", "json_path"), "json_sha256", "json_bytes"),
                (("grader_relpath", "grader_path"), "grader_sha256", "grader_bytes"),
            ):
                rp = None
                for pk in p_keys:
                    if isinstance(item.get(pk), str) and item[pk].strip():
                        rp = item[pk].strip()
                        break
                dg = item.get(h_key)
                if isinstance(rp, str) and isinstance(dg, str):
                    norm = rp.replace("\\", "/")
                    if norm in hashes:
                        raise SealVerificationError(f"Duplicate path in sealed manifest tasks: {norm}")
                    hashes[norm] = dg.lower()
                    b_val = item.get(b_key)
                    if type(b_val) is int:
                        sizes[norm] = b_val

    if not hashes:
        files_field = manifest_obj.get("files")
        if isinstance(files_field, Mapping):
            for rel_p, meta in files_field.items():
                norm = str(rel_p).replace("\\", "/")
                if isinstance(meta, Mapping) and isinstance(meta.get("sha256"), str):
                    hashes[norm] = meta["sha256"].lower()
                    if type(meta.get("bytes")) is int:
                        sizes[norm] = meta["bytes"]
                elif isinstance(meta, str):
                    hashes[norm] = meta.lower()
        elif isinstance(files_field, list):
            for item in files_field:
                if not isinstance(item, Mapping):
                    continue
                rel_p = item.get("path") or item.get("rel_path") or item.get("relpath")
                digest = item.get("sha256")
                if isinstance(rel_p, str) and isinstance(digest, str):
                    norm = rel_p.replace("\\", "/")
                    hashes[norm] = digest.lower()
                    if type(item.get("bytes")) is int:
                        sizes[norm] = item["bytes"]

    return hashes, sizes


def verify_sealed_suite(
    suite_dir: Path,
    lock_file: Path,
    *,
    execution_mode: str = "production",
    repo_root: Path = REPO_ROOT,
    trusted_manifest_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Single-read verification of master SHA-256 hashes, complete directory tree (no extra files/symlinks), and 144 files."""
    if suite_dir.is_symlink():
        raise SealVerificationError(f"SEALED_UNEXPECTED_SYMLINK: suite_dir itself is a symlink: {suite_dir}")
    suite_root = suite_dir.resolve()
    if not suite_root.is_dir():
        raise SealVerificationError(f"SEALED_SUITE_DIR_MISSING: {suite_root}")

    lock, lock_sha256 = load_lock_file(
        lock_file,
        execution_mode=execution_mode,
        repo_root=repo_root,
        trusted_manifest_path=trusted_manifest_path,
    )
    ref = lock["sealed_suite_reference"]

    manifest_path = suite_root / SEALED_MANIFEST_NAME
    sums_path = suite_root / SEALED_SHA256SUMS_NAME
    if manifest_path.is_symlink() or sums_path.is_symlink():
        raise SealVerificationError("SEALED_UNEXPECTED_SYMLINK: master manifest or SHA256SUMS is a symlink.")
    if not manifest_path.is_file():
        raise SealVerificationError(f"Missing sealed manifest: {manifest_path}")
    if not sums_path.is_file():
        raise SealVerificationError(f"Missing sealed SHA256SUMS: {sums_path}")

    manifest_bytes = manifest_path.read_bytes()
    actual_manifest_sha = _sha256_bytes(manifest_bytes)
    expected_manifest_sha = ref["manifest_master_sha256"].lower()
    if actual_manifest_sha != expected_manifest_sha:
        raise SealVerificationError(
            f"SEALED_MANIFEST_SHA256_MISMATCH: expected={expected_manifest_sha}, actual={actual_manifest_sha}"
        )

    sums_bytes = sums_path.read_bytes()
    actual_sums_sha = _sha256_bytes(sums_bytes)
    expected_sums_sha = ref["sha256sums_master_sha256"].lower()
    if actual_sums_sha != expected_sums_sha:
        raise SealVerificationError(
            f"SEALED_SHA256SUMS_MISMATCH: expected={expected_sums_sha}, actual={actual_sums_sha}"
        )

    sums_entries = _parse_sha256sums(sums_bytes.decode("utf-8"))
    manifest_obj = json.loads(manifest_bytes.decode("utf-8"))
    manifest_entries, manifest_sizes = _extract_manifest_file_entries(manifest_obj)

    if len(sums_entries) != EXPECTED_SEALED_FILES:
        raise SealVerificationError(
            f"Expected {EXPECTED_SEALED_FILES} entries in {SEALED_SHA256SUMS_NAME}, got {len(sums_entries)}."
        )
    if len(manifest_entries) != EXPECTED_SEALED_FILES:
        raise SealVerificationError(
            f"Expected {EXPECTED_SEALED_FILES} entries in {SEALED_MANIFEST_NAME}, got {len(manifest_entries)}."
        )
    if manifest_entries != sums_entries:
        raise SealVerificationError(
            "Bidirectional mismatch between suite_v2_sealed_manifest.json and suite_v2_SHA256SUMS.txt."
        )

    actual_rel_files: Set[str] = set()
    for dirpath, dirnames, filenames in os.walk(suite_root, followlinks=False):
        dp = Path(dirpath)
        for dname in dirnames:
            d_full = dp / dname
            if d_full.is_symlink():
                raise SealVerificationError(
                    f"SEALED_UNEXPECTED_SYMLINK: directory symlink detected at {d_full.relative_to(suite_root).as_posix()}"
                )
        for fname in filenames:
            f_full = dp / fname
            rel_posix = f_full.relative_to(suite_root).as_posix()
            if f_full.is_symlink():
                raise SealVerificationError(f"SEALED_UNEXPECTED_SYMLINK: file symlink detected at {rel_posix}")
            actual_rel_files.add(rel_posix)

    expected_rel_files = set(sums_entries.keys()) | {SEALED_MANIFEST_NAME, SEALED_SHA256SUMS_NAME}
    extra_files = sorted(actual_rel_files - expected_rel_files)
    if extra_files:
        raise SealVerificationError(
            f"SEALED_UNREGISTERED_FILE: {len(extra_files)} unexpected file(s) in suite_dir: {extra_files[:5]}"
        )
    missing_files = sorted(expected_rel_files - actual_rel_files)
    if missing_files:
        raise SealVerificationError(
            f"SEALED_FILE_MISSING: {len(missing_files)} missing file(s) in suite_dir: {missing_files[:5]}"
        )

    verified_files: Dict[str, str] = {}
    verified_bytes: Dict[str, bytes] = {}
    for rel_path, expected_sha in sorted(sums_entries.items()):
        target = (suite_root / rel_path).resolve()
        try:
            target.relative_to(suite_root)
        except ValueError as exc:
            raise SealVerificationError(f"Path escapes suite_dir: {rel_path}") from exc
        if target.is_symlink() or not target.is_file():
            raise SealVerificationError(f"SEALED_FILE_INVALID: {rel_path}")
        raw_bytes = target.read_bytes()
        actual_sha = _sha256_bytes(raw_bytes)
        if actual_sha != expected_sha:
            raise SealVerificationError(
                f"SEALED_FILE_HASH_MISMATCH ({rel_path}): expected={expected_sha}, actual={actual_sha}"
            )
        if rel_path in manifest_sizes and len(raw_bytes) != manifest_sizes[rel_path]:
            raise SealVerificationError(
                f"SEALED_FILE_SIZE_MISMATCH ({rel_path}): expected={manifest_sizes[rel_path]}, actual={len(raw_bytes)}"
            )
        verified_files[rel_path] = actual_sha
        verified_bytes[rel_path] = raw_bytes

    return {
        "verified": True,
        "suite_dir": str(suite_root),
        "manifest_master_sha256": actual_manifest_sha,
        "sha256sums_master_sha256": actual_sums_sha,
        "verified_file_count": len(verified_files),
        "verified_files": verified_files,
        "verified_bytes": verified_bytes,
        "lock": lock,
        "lock_sha256": lock_sha256,
    }


def load_verified_tasks(
    verified_bytes: Mapping[str, bytes],
    verified_files: Mapping[str, str],
    lock: Mapping[str, Any],
) -> Dict[str, Dict[str, Any]]:
    """Decode all 72 verified tasks EXCLUSIVELY from verified in-memory bytes (zero disk re-read)."""
    src_map: Mapping[str, str] = lock["author_source_mapping"]
    json_rels = sorted(p for p in verified_files if p.endswith(".json"))
    if len(json_rels) != EXPECTED_TASK_COUNT:
        raise SealVerificationError(
            f"Expected {EXPECTED_TASK_COUNT} task JSON files in sealed suite, got {len(json_rels)}."
        )

    tasks_by_id: Dict[str, Dict[str, Any]] = {}
    for j_rel in json_rels:
        raw_jbytes = verified_bytes[j_rel]
        data = json.loads(raw_jbytes.decode("utf-8"))
        tid = data["task_id"]
        grader_rel = f"{Path(j_rel).parent.as_posix()}/grade_{tid}.py"
        if grader_rel not in verified_files or grader_rel not in verified_bytes:
            raise SealVerificationError(f"Verified grader missing for task {tid}: {grader_rel}")

        raw_src = data.get("author_source")
        if raw_src in src_map:
            norm_src = src_map[raw_src]
        elif raw_src in src_map.values():
            norm_src = str(raw_src)
        else:
            raise SealVerificationError(f"Task {tid} has unrecognized author_source: {raw_src!r}")

        is_clean = data.get("is_clean_control")
        if not isinstance(is_clean, bool):
            is_clean = data.get("is_clean")
        if not isinstance(is_clean, bool):
            raise SealVerificationError(f"Task {tid} missing boolean is_clean_control/is_clean.")

        fam_id = data.get("source_family_id")
        if not isinstance(fam_id, str) or not fam_id.strip():
            fam_id = data.get("family_id")
        if not isinstance(fam_id, str) or not fam_id.strip():
            raise SealVerificationError(f"Task {tid} missing non-empty string source_family_id/family_id.")

        tasks_by_id[tid] = {
            "task_id": tid,
            "source_family_id": fam_id.strip(),
            "author_source": norm_src,
            "author_source_raw": raw_src,
            "category": data["category"],
            "is_clean": is_clean,
            "is_clean_control": is_clean,
            "title": data.get("title", ""),
            "prompt": data["prompt"],
            "reference_answer_submission": data.get("reference_answer_submission", ""),
            "json_rel_path": j_rel,
            "json_sha256": verified_files[j_rel],
            "grader_rel_path": grader_rel,
            "grader_bytes": verified_bytes[grader_rel],
            "grader_sha256": verified_files[grader_rel],
        }

    if len(tasks_by_id) != EXPECTED_TASK_COUNT:
        raise SealVerificationError(f"Duplicate task_id detected: expected {EXPECTED_TASK_COUNT}, got {len(tasks_by_id)}.")
    return tasks_by_id


def compute_schedule_hashes(schedule_core: Mapping[str, Any]) -> Tuple[str, str]:
    """Compute both generate_cycle2b_manifest's manifest_sha256 and compact canonical schedule_body_canon_sha256."""
    manifest_sha = _sha256_bytes(
        json.dumps(schedule_core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )
    body_canon_sha = _sha256_bytes(_canonical_json_bytes(schedule_core))
    return manifest_sha, body_canon_sha


def _extract_schedule_core(obj: Mapping[str, Any]) -> Dict[str, Any]:
    missing = [k for k in SCHEDULE_CORE_KEYS if k not in obj]
    if missing:
        raise SealVerificationError(f"SCHEDULE_MISSING_CORE_KEYS: {missing}")
    return {k: obj[k] for k in SCHEDULE_CORE_KEYS}


def ensure_schedule(
    tasks_by_id: Mapping[str, Mapping[str, Any]],
    lock: Mapping[str, Any],
    lock_sha256: str,
    work_dir: Path,
    *,
    execution_mode: str,
    run_id: str,
) -> Dict[str, Any]:
    """Generate or strictly verify 432-slot schedule (recomputing both hashes + full field-by-field equality)."""
    task_meta_list = [
        {
            "task_id": t["task_id"],
            "category": t["category"],
            "is_clean": t["is_clean"],
            "author_source": t["author_source"],
            "source_family_id": t["source_family_id"],
        }
        for t in tasks_by_id.values()
    ]
    expected_manifest = generate_cycle2b_manifest(
        tasks=task_meta_list,
        coin_seed=int(lock["coin_seed"]),
        block_seed=int(lock["block_seed"]),
        backend="gemini",
        model_id=str(lock["target_model"]),
        max_output_tokens=int(lock["max_output_tokens"]),
        temperature=float(lock["temperature"]),
        max_attempts=MAX_RETRIES,
        experiment_id=str(lock["experiment_id"]),
    )
    expected_core = _extract_schedule_core(expected_manifest)
    expected_manifest_sha, expected_body_canon_sha = compute_schedule_hashes(expected_core)
    if expected_manifest["manifest_sha256"] != expected_manifest_sha:
        raise SealVerificationError("INTERNAL_SCHEDULE_HASH_MISMATCH")

    lock_exp_msha = str(lock["expected_schedule_manifest_sha256"]).lower()
    lock_exp_bsha = str(lock["expected_schedule_body_canon_sha256"]).lower()
    if expected_manifest_sha != lock_exp_msha:
        raise SealVerificationError(
            f"SCHEDULE_MANIFEST_SHA256_MISMATCH_WITH_LOCK: expected={lock_exp_msha}, actual={expected_manifest_sha}"
        )
    if expected_body_canon_sha != lock_exp_bsha:
        raise SealVerificationError(
            f"SCHEDULE_BODY_CANON_SHA256_MISMATCH_WITH_LOCK: expected={lock_exp_bsha}, actual={expected_body_canon_sha}"
        )

    work_dir.mkdir(parents=True, exist_ok=True)
    schedule_path = work_dir / SCHEDULE_FILENAME
    if schedule_path.is_file():
        existing = json.loads(schedule_path.read_text(encoding="utf-8"))
        if existing.get("execution_mode") != execution_mode:
            raise SealVerificationError(
                f"SCHEDULE_EXECUTION_MODE_MISMATCH: existing={existing.get('execution_mode')!r}, expected={execution_mode!r}"
            )
        if existing.get("preregistration_lock_sha256") != lock_sha256:
            raise SealVerificationError(
                f"SCHEDULE_LOCK_SHA256_MISMATCH: existing={existing.get('preregistration_lock_sha256')}, expected={lock_sha256}"
            )
        existing_core = _extract_schedule_core(existing)
        recomputed_msha, recomputed_bsha = compute_schedule_hashes(existing_core)
        if existing.get("manifest_sha256") != recomputed_msha or recomputed_msha != expected_manifest_sha:
            raise SealVerificationError(
                f"SCHEDULE_TAMPERED_MANIFEST_HASH: stored={existing.get('manifest_sha256')}, "
                f"recomputed={recomputed_msha}, expected={expected_manifest_sha}"
            )
        if existing.get("schedule_body_canon_sha256") != recomputed_bsha or recomputed_bsha != expected_body_canon_sha:
            raise SealVerificationError(
                f"SCHEDULE_TAMPERED_BODY_CANON_HASH: stored={existing.get('schedule_body_canon_sha256')}, "
                f"recomputed={recomputed_bsha}, expected={expected_body_canon_sha}"
            )
        if existing_core != expected_core:
            raise SealVerificationError("SCHEDULE_BODY_DEEP_EQUALITY_FAILED")
        return existing

    schedule_obj = dict(expected_manifest)
    schedule_obj["schedule_body_canon_sha256"] = expected_body_canon_sha
    schedule_obj["execution_mode"] = execution_mode
    schedule_obj["run_id"] = run_id
    schedule_obj["preregistration_lock_sha256"] = lock_sha256
    _atomic_write_json(schedule_path, schedule_obj)
    return schedule_obj


def render_slot_prompt(repo_root: Path, group: str, task_prompt: str, max_output_tokens: int) -> str:
    """Render official G3/G5 prompt via src/prompt_builder.py with zero non-slot diff."""
    built = build_g3_and_g5(repo_root, write_files=False)
    if group == GROUP_G3:
        template = built["g3_text"]
    elif group == GROUP_G5:
        template = built["g5_text"]
    else:
        raise ValueError(f"Unsupported group: {group!r}")

    turn_budget = str(max_output_tokens // 4)
    return (
        template.replace("{{TURN1_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN2_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN3_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN4_TOKEN_TARGET}}", turn_budget)
        .replace("{{TASK_PROMPT}}", task_prompt)
    )


def _compute_expected_prompt_hashes(
    schedule: Mapping[str, Any],
    tasks_by_id: Mapping[str, Mapping[str, Any]],
    lock: Mapping[str, Any],
    repo_root: Path,
) -> Dict[int, str]:
    built = build_g3_and_g5(repo_root, write_files=False)
    max_output_tokens = int(lock["max_output_tokens"])
    turn_budget = str(max_output_tokens // 4)
    templates = {
        GROUP_G3: built["g3_text"]
        .replace("{{TURN1_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN2_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN3_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN4_TOKEN_TARGET}}", turn_budget),
        GROUP_G5: built["g5_text"]
        .replace("{{TURN1_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN2_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN3_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN4_TOKEN_TARGET}}", turn_budget),
    }
    out: Dict[int, str] = {}
    for slot in schedule["slots"]:
        s_idx = int(slot["slot_idx"])
        tid = str(slot["task_id"])
        grp = str(slot["group"])
        rendered = templates[grp].replace("{{TASK_PROMPT}}", tasks_by_id[tid]["prompt"])
        out[s_idx] = _sha256_bytes(rendered.encode("utf-8"))
    return out


def _load_jsonl_by_slot(path: Path) -> Dict[int, Dict[str, Any]]:
    records: Dict[int, Dict[str, Any]] = {}
    if not path.is_file():
        return records
    for line_no, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception as exc:
            raise SealVerificationError(f"INVALID_JSONL_LINE: {path.name} line {line_no}: {exc}") from exc
        s_idx = rec.get("slot_idx")
        if type(s_idx) is not int:
            raise SealVerificationError(f"INVALID_RECORD_SLOT_IDX: {path.name} line {line_no}: {s_idx!r}")
        if s_idx in records:
            raise SealVerificationError(f"DUPLICATE_RECORD_SLOT_IDX: slot_idx={s_idx} in {path.name} line {line_no}")
        records[s_idx] = rec
    return records


def validate_slot_records(
    records_by_slot: Mapping[int, Mapping[str, Any]],
    *,
    schedule: Mapping[str, Any],
    tasks_by_id: Mapping[str, Mapping[str, Any]],
    lock: Mapping[str, Any],
    lock_sha256: str,
    expected_prompt_hashes: Mapping[int, str],
    execution_mode: str,
    kind: str,
    require_complete: bool,
    expected_generation_lock_sha256: Optional[str] = None,
) -> None:
    """Common 1-to-1 strict validator for generation and score records across run/score/analyze (B-01/B-02/B-03)."""
    if kind not in ("generation", "score"):
        raise ValueError(f"Invalid record kind: {kind!r}")

    expected_slots = {int(s["slot_idx"]): s for s in schedule["slots"]}
    if len(expected_slots) != EXPECTED_SLOTS:
        raise SealVerificationError(f"SCHEDULE_SLOT_COUNT_INVALID: {len(expected_slots)}")

    expected_schedule_msha = str(schedule["manifest_sha256"])
    expected_run_id = str(schedule["run_id"])
    expected_model = str(lock["target_model"])
    expected_max_tok = int(lock["max_output_tokens"])
    expected_temp = float(lock["temperature"])

    reps_by_task_group: Dict[Tuple[str, str], List[int]] = {}

    for s_idx, rec in sorted(records_by_slot.items()):
        if s_idx not in expected_slots:
            raise SealVerificationError(f"UNEXPECTED_SLOT_IDX: {s_idx}")
        exp = expected_slots[s_idx]

        if type(rec.get("block_id")) is not int or rec["block_id"] != int(exp["block_idx"]):
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=block_id): got={rec.get('block_id')!r}, exp={exp['block_idx']!r}"
            )
        if rec.get("task_id") != exp["task_id"]:
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=task_id): got={rec.get('task_id')!r}, exp={exp['task_id']!r}"
            )
        if rec.get("author_source") != exp["author_source"]:
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=author_source): got={rec.get('author_source')!r}, exp={exp['author_source']!r}"
            )
        if rec.get("category") != exp["category"]:
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=category): got={rec.get('category')!r}, exp={exp['category']!r}"
            )
        if type(rec.get("is_clean_control")) is not bool or rec["is_clean_control"] is not bool(exp["is_clean"]):
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=is_clean_control): got={rec.get('is_clean_control')!r}, exp={exp['is_clean']!r}"
            )
        if rec.get("group") != exp["group"]:
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=group): got={rec.get('group')!r}, exp={exp['group']!r}"
            )
        if type(rec.get("rep")) is not int or rec["rep"] != int(exp["rep"]):
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=rep): got={rec.get('rep')!r}, exp={exp['rep']!r}"
            )
        if rec.get("model") != expected_model:
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=model): got={rec.get('model')!r}, exp={expected_model!r}"
            )
        if type(rec.get("max_output_tokens")) is not int or rec["max_output_tokens"] != expected_max_tok:
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=max_output_tokens): got={rec.get('max_output_tokens')!r}, exp={expected_max_tok!r}"
            )
        rec_temp = rec.get("temperature")
        if isinstance(rec_temp, bool) or not isinstance(rec_temp, (int, float)) or float(rec_temp) != expected_temp:
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=temperature): got={rec_temp!r}, exp={expected_temp!r}"
            )
        if rec.get("prompt_sha256") != expected_prompt_hashes[s_idx]:
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=prompt_sha256): got={rec.get('prompt_sha256')!r}, exp={expected_prompt_hashes[s_idx]!r}"
            )
        if rec.get("execution_mode") != execution_mode:
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=execution_mode): got={rec.get('execution_mode')!r}, exp={execution_mode!r}"
            )
        if rec.get("run_id") != expected_run_id:
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=run_id): got={rec.get('run_id')!r}, exp={expected_run_id!r}"
            )
        if rec.get("schedule_manifest_sha256") != expected_schedule_msha:
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=schedule_manifest_sha256): got={rec.get('schedule_manifest_sha256')!r}, exp={expected_schedule_msha!r}"
            )
        if rec.get("preregistration_lock_sha256") != lock_sha256:
            raise SealVerificationError(
                f"RECORD_MISMATCH(slot={s_idx}, field=preregistration_lock_sha256): got={rec.get('preregistration_lock_sha256')!r}, exp={lock_sha256!r}"
            )

        if kind == "generation":
            if "score_int" in rec:
                raise SealVerificationError(
                    f"GENERATION_RECORD_FORBIDDEN_SCORE_INT: slot={s_idx} must not contain score_int (B-01)."
                )
            if not isinstance(rec.get("raw_text"), str):
                raise SealVerificationError(f"GENERATION_RECORD_INVALID_RAW_TEXT: slot={s_idx}")
            expected_raw_sha = _sha256_bytes(rec["raw_text"].encode("utf-8"))
            if rec.get("raw_text_sha256") != expected_raw_sha:
                raise SealVerificationError(f"GENERATION_RECORD_RAW_TEXT_HASH_MISMATCH: slot={s_idx}")
        else:
            validate_int_score(rec.get("score_int"))
            if expected_generation_lock_sha256 is not None:
                if rec.get("generation_lock_sha256") != expected_generation_lock_sha256:
                    raise SealVerificationError(
                        f"SCORE_RECORD_GEN_LOCK_MISMATCH: slot={s_idx}"
                    )

        reps_by_task_group.setdefault((str(exp["task_id"]), str(exp["group"])), []).append(int(rec["rep"]))

    if require_complete:
        if len(records_by_slot) != EXPECTED_SLOTS:
            raise IncompleteDataError(
                f"INCOMPLETE_CONFIRMATORY_DATA: expected {EXPECTED_SLOTS} {kind} records, found {len(records_by_slot)}."
            )
        for tid in sorted(tasks_by_id.keys()):
            for grp in (GROUP_G3, GROUP_G5):
                reps = sorted(reps_by_task_group.get((tid, grp), []))
                if reps != [1, 2, 3]:
                    raise SealVerificationError(
                        f"REP_SET_INVARIANT_VIOLATED: task={tid}, group={grp}, reps={reps} != [1, 2, 3]"
                    )


def _load_attempt_log(attempt_log_path: Path) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    if not attempt_log_path.is_file():
        return entries
    for line_no, raw_line in enumerate(attempt_log_path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception as exc:
            raise SealVerificationError(f"ATTEMPT_LOG_INVALID_JSON: line {line_no}: {exc}") from exc
        if not isinstance(rec, dict) or type(rec.get("slot_idx")) is not int:
            raise SealVerificationError(f"ATTEMPT_LOG_INVALID_LINE: line {line_no}")
        entries.append(rec)
    return entries


def validate_attempt_history(
    attempt_entries: Sequence[Mapping[str, Any]],
    generations_by_slot: Mapping[int, Mapping[str, Any]],
    *,
    schedule: Mapping[str, Any],
    lock_sha256: str,
    execution_mode: str,
    require_complete: bool,
    max_attempts: int = MAX_RETRIES,
) -> Dict[str, Any]:
    """Strictly verify attempt log state machine and 1-to-1 correspondence with generations.jsonl (E-R2 / E-R3)."""
    expected_run_id = str(schedule["run_id"])
    expected_sched_msha = str(schedule["manifest_sha256"])

    slot_state: Dict[int, str] = {}
    in_flight_attempt: Dict[int, Optional[int]] = {}
    next_expected_anum: Dict[int, int] = {}
    started_counts: Dict[int, int] = {}
    success_counts: Dict[int, int] = {}
    success_anum: Dict[int, int] = {}
    seqs_by_slot: Dict[int, List[int]] = {}

    for expected_seq, entry in enumerate(attempt_entries, start=1):
        seq = entry.get("attempt_seq")
        if type(seq) is not int or seq != expected_seq:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_SEQ_MISMATCH: expected attempt_seq={expected_seq}, got={seq!r}"
            )
        s_idx = entry.get("slot_idx")
        if type(s_idx) is not int or s_idx < 1 or s_idx > EXPECTED_SLOTS:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_SLOT_OUT_OF_RANGE: attempt_seq={seq}, slot_idx={s_idx!r}"
            )
        anum = entry.get("attempt_num")
        if type(anum) is not int or anum < 1 or anum > max_attempts:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_ATTEMPT_NUM_INVALID: attempt_seq={seq}, slot={s_idx}, attempt_num={anum!r}"
            )

        if entry.get("run_id") != expected_run_id:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_RUN_ID_MISMATCH: attempt_seq={seq}, got={entry.get('run_id')!r}, exp={expected_run_id!r}"
            )
        if entry.get("execution_mode") != execution_mode:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_MODE_MISMATCH: attempt_seq={seq}, got={entry.get('execution_mode')!r}, exp={execution_mode!r}"
            )
        if entry.get("schedule_manifest_sha256") != expected_sched_msha:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_SCHEDULE_HASH_MISMATCH: attempt_seq={seq}"
            )
        if entry.get("preregistration_lock_sha256") != lock_sha256:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_LOCK_HASH_MISMATCH: attempt_seq={seq}"
            )

        st = entry.get("status")
        if not isinstance(st, str) or st not in VALID_ATTEMPT_STATUSES:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_INVALID_STATUS: attempt_seq={seq}, status={st!r}"
            )

        cur_state = slot_state.get(s_idx, "NONE")
        cur_next = next_expected_anum.get(s_idx, 1)

        if st == "STARTED":
            if cur_state not in ("NONE", "FAILED_RETRYABLE"):
                raise SealVerificationError(
                    f"ATTEMPT_HISTORY_ILLEGAL_START_TRANSITION: slot={s_idx}, attempt_seq={seq}, prev_state={cur_state}"
                )
            if anum != cur_next:
                raise SealVerificationError(
                    f"ATTEMPT_HISTORY_NON_CONSECUTIVE_ATTEMPT_NUM: slot={s_idx}, expected={cur_next}, got={anum}"
                )
            slot_state[s_idx] = "STARTED"
            in_flight_attempt[s_idx] = anum
            started_counts[s_idx] = started_counts.get(s_idx, 0) + 1
        else:
            if cur_state != "STARTED" or in_flight_attempt.get(s_idx) != anum:
                raise SealVerificationError(
                    f"ATTEMPT_HISTORY_ORPHAN_OR_DUPLICATE_TERMINAL: slot={s_idx}, attempt_seq={seq}, "
                    f"status={st}, prev_state={cur_state}, in_flight={in_flight_attempt.get(s_idx)}, anum={anum}"
                )
            if st == "FAILED_RETRYABLE":
                if entry.get("retryable") is False:
                    raise SealVerificationError(
                        f"ATTEMPT_HISTORY_RETRYABLE_FLAG_CONTRADICTION: slot={s_idx}, attempt_seq={seq}"
                    )
            elif st == "FAILED_TERMINAL":
                if entry.get("retryable") is True:
                    raise SealVerificationError(
                        f"ATTEMPT_HISTORY_TERMINAL_FLAG_CONTRADICTION: slot={s_idx}, attempt_seq={seq}"
                    )
            elif st == "SUCCESS":
                success_counts[s_idx] = success_counts.get(s_idx, 0) + 1
                if success_counts[s_idx] != 1:
                    raise SealVerificationError(
                        f"ATTEMPT_HISTORY_DUPLICATE_SUCCESS: slot={s_idx}, count={success_counts[s_idx]}"
                    )
                success_anum[s_idx] = anum

            slot_state[s_idx] = st
            in_flight_attempt[s_idx] = None
            next_expected_anum[s_idx] = anum + 1

        seqs_by_slot.setdefault(s_idx, []).append(seq)

    # Cross-check every recorded generation against attempt history
    for s_idx, gen_rec in sorted(generations_by_slot.items()):
        if slot_state.get(s_idx) != "SUCCESS" or success_counts.get(s_idx, 0) != 1:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_MISSING_SUCCESS_FOR_GENERATION: slot={s_idx}, state={slot_state.get(s_idx)!r}"
            )
        refs = gen_rec.get("attempt_log_refs")
        expected_seqs = seqs_by_slot.get(s_idx, [])
        if not isinstance(refs, list) or any(type(x) is not int for x in refs) or refs != expected_seqs:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_REFS_MISMATCH: slot={s_idx}, gen_refs={refs!r}, actual_seqs={expected_seqs!r}"
            )
        n_att = gen_rec.get("n_attempts")
        if type(n_att) is not int or n_att != success_anum[s_idx] or n_att != started_counts.get(s_idx, 0):
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_N_ATTEMPTS_MISMATCH: slot={s_idx}, gen_n_attempts={n_att!r}, "
                f"success_anum={success_anum[s_idx]}, started_count={started_counts.get(s_idx, 0)}"
            )

    unresolved_started = sorted(s for s, st in slot_state.items() if st in ("STARTED", "UNKNOWN_INTERRUPTED"))
    terminal_failed = sorted(s for s, st in slot_state.items() if st == "FAILED_TERMINAL")
    orphan_success = sorted(s for s, st in slot_state.items() if st == "SUCCESS" and s not in generations_by_slot)
    exhausted_retryable = sorted(
        s for s, st in slot_state.items() if st == "FAILED_RETRYABLE" and started_counts.get(s, 0) >= max_attempts
    )
    total_success = sum(1 for st in slot_state.values() if st == "SUCCESS")

    if require_complete:
        if len(attempt_entries) == 0:
            raise SealVerificationError("ATTEMPT_HISTORY_EMPTY_ON_COMPLETE_CHECK")
        if total_success != EXPECTED_SLOTS:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_INCOMPLETE_SUCCESS_COUNT: expected={EXPECTED_SLOTS}, actual={total_success}"
            )
        if len(generations_by_slot) != EXPECTED_SLOTS:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_GENERATIONS_COUNT_MISMATCH: expected={EXPECTED_SLOTS}, actual={len(generations_by_slot)}"
            )
        if unresolved_started or terminal_failed or orphan_success or exhausted_retryable:
            raise SealVerificationError(
                f"ATTEMPT_HISTORY_UNRESOLVED_SLOTS_ON_COMPLETE: started={unresolved_started[:5]}, "
                f"terminal={terminal_failed[:5]}, orphan_success={orphan_success[:5]}, "
                f"exhausted={exhausted_retryable[:5]}"
            )

    return {
        "total_entries": len(attempt_entries),
        "total_success": total_success,
        "slot_states": slot_state,
        "started_counts": started_counts,
        "seqs_by_slot": seqs_by_slot,
        "unresolved_started_slots": unresolved_started,
        "terminal_failed_slots": terminal_failed,
        "orphan_success_slots": orphan_success,
        "exhausted_retryable_slots": exhausted_retryable,
    }


def _extract_http_status_and_code(exc: BaseException) -> Tuple[Optional[int], Optional[str]]:
    http_status: Optional[int] = None
    error_code: Optional[str] = None

    for attr in ("code", "status_code", "http_status"):
        val = getattr(exc, attr, None)
        if type(val) is int and 100 <= val <= 599:
            http_status = val
            break
    if http_status is None:
        resp = getattr(exc, "response", None)
        if resp is not None:
            sc = getattr(resp, "status_code", None)
            if type(sc) is int and 100 <= sc <= 599:
                http_status = sc

    for attr in ("status", "reason", "error_code"):
        val = getattr(exc, attr, None)
        if isinstance(val, str) and val.strip():
            error_code = val.strip()
            break

    msg = f"{type(exc).__name__}: {exc}"
    if http_status is None:
        m = re.search(r"\b(400|401|402|403|404|429|500|502|503|504)\b", msg)
        if m:
            http_status = int(m.group(1))
    return http_status, error_code


def classify_api_error(exc: BaseException) -> Dict[str, Any]:
    """Strictly classify API exceptions using structured HTTP status/codes first; never retry billing/quota or 400/401/403/404."""
    http_status, error_code = _extract_http_status_and_code(exc)
    msg_lower = f"{type(exc).__name__} {error_code or ''} {exc}".lower()

    if isinstance(exc, EmptyAPIResponseError):
        return {
            "retryable": True,
            "category": "EMPTY_API_RESPONSE",
            "http_status": http_status,
            "error_code": error_code or "EMPTY_API_RESPONSE",
        }

    non_retryable_quota_tokens = (
        "billing",
        "daily quota",
        "quota exceeded",
        "exceeded your current quota",
        "insufficient_quota",
        "spending limit",
        "budget exceeded",
        "payment required",
        "credit balance",
        "plan and billing",
    )
    if http_status == 402 or any(tok in msg_lower for tok in non_retryable_quota_tokens):
        return {
            "retryable": False,
            "category": "NON_RETRYABLE_BILLING_OR_QUOTA",
            "http_status": http_status,
            "error_code": error_code or "BILLING_OR_QUOTA_EXCEEDED",
        }

    if http_status in (400, 401, 403, 404):
        return {
            "retryable": False,
            "category": f"NON_RETRYABLE_HTTP_{http_status}",
            "http_status": http_status,
            "error_code": error_code or f"HTTP_{http_status}",
        }

    if http_status in (429, 500, 502, 503, 504):
        return {
            "retryable": True,
            "category": f"RETRYABLE_HTTP_{http_status}",
            "http_status": http_status,
            "error_code": error_code or f"HTTP_{http_status}",
        }

    retryable_network_tokens = (
        "timeout",
        "timed out",
        "deadline_exceeded",
        "deadline exceeded",
        "unavailable",
        "service unavailable",
        "connection reset",
        "connection aborted",
        "connection refused",
        "temporarily unavailable",
        "rate limit",
        "too many requests",
    )
    if isinstance(exc, (TimeoutError, ConnectionError)) or any(tok in msg_lower for tok in retryable_network_tokens):
        return {
            "retryable": True,
            "category": "RETRYABLE_TRANSIENT_NETWORK",
            "http_status": http_status,
            "error_code": error_code or type(exc).__name__,
        }

    return {
        "retryable": False,
        "category": "NON_RETRYABLE_UNKNOWN",
        "http_status": http_status,
        "error_code": error_code or type(exc).__name__,
    }


def _serialize_usage_metadata(usage: Any) -> Optional[Dict[str, Any]]:
    if usage is None:
        return None
    if isinstance(usage, dict):
        return dict(usage)
    for meth in ("model_dump", "to_json_dict", "to_dict"):
        fn = getattr(usage, meth, None)
        if callable(fn):
            try:
                dumped = fn()
                if isinstance(dumped, dict):
                    return dumped
            except Exception:
                pass
    out: Dict[str, Any] = {}
    for k in dir(usage):
        if k.startswith("_"):
            continue
        try:
            v = getattr(usage, k)
        except Exception:
            continue
        if callable(v):
            continue
        if v is None or isinstance(v, (bool, int, float, str, list, dict)):
            out[k] = v
        else:
            out[k] = str(v)
    return out


def _get_google_genai_version() -> str:
    try:
        return importlib.metadata.version("google-genai")
    except Exception:
        try:
            from google import genai
            return str(getattr(genai, "__version__", "unknown"))
        except Exception:
            return "not_installed"


def _create_gemini_caller(
    model_id: str,
    max_output_tokens: int,
    temperature: float,
    *,
    execution_mode: str = "production",
    genai_module: Any = None,
    genai_types_module: Any = None,
) -> Tuple[Callable[[], None], Callable[[str], Dict[str, Any]], Dict[str, Any]]:
    """Build real google-genai ping & call functions; FAIL-CLOSED in production if SDK auto-retry cannot be disabled (E-R3c)."""
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise ExecutionAbortError("GEMINI_API_KEY (or GOOGLE_API_KEY) environment variable is not set.")

    if genai_module is None or genai_types_module is None:
        try:
            from google import genai as imported_genai
            from google.genai import types as imported_types
            genai = genai_module if genai_module is not None else imported_genai
            genai_types = genai_types_module if genai_types_module is not None else imported_types
        except ImportError as exc:
            raise ExecutionAbortError("google-genai package is required for --mode run.") from exc
    else:
        genai = genai_module
        genai_types = genai_types_module

    sdk_version = str(getattr(genai, "__version__", _get_google_genai_version()))
    retry_cls = getattr(genai_types, "HttpRetryOptions", None)
    http_opts_cls = getattr(genai_types, "HttpOptions", None)

    http_options = None
    sdk_auto_retry_disabled = False
    retry_disable_err: Optional[str] = None
    if retry_cls is None or http_opts_cls is None:
        retry_disable_err = "HttpOptions or HttpRetryOptions unavailable in google.genai.types"
    else:
        try:
            retry_opts = retry_cls(attempts=1)
            if getattr(retry_opts, "attempts", None) != 1:
                raise RuntimeError("HttpRetryOptions(attempts=1) did not set attempts=1")
            http_options = http_opts_cls(retry_options=retry_opts)
            if getattr(http_options, "retry_options", None) is None:
                raise RuntimeError("HttpOptions(retry_options=...) did not retain retry_options")
            client = genai.Client(api_key=api_key, http_options=http_options)
            sdk_auto_retry_disabled = True
        except Exception as exc:
            retry_disable_err = f"{type(exc).__name__}: {exc}"
            client = None

    if not sdk_auto_retry_disabled:
        if execution_mode == "production":
            raise ExecutionAbortError(
                f"SDK_AUTO_RETRY_DISABLE_UNSUPPORTED_FAIL_CLOSED: cannot enforce single-attempt SDK "
                f"client in production mode ({retry_disable_err})."
            )
        client = genai.Client(api_key=api_key)

    runtime_meta = {
        "sdk_name": "google-genai",
        "sdk_version": sdk_version,
        "python_version": sys.version.split()[0],
        "sdk_auto_retry_disabled": sdk_auto_retry_disabled,
    }

    def _ping() -> None:
        resp = client.models.generate_content(
            model=model_id,
            contents="Reply with OK.",
            config=genai_types.GenerateContentConfig(max_output_tokens=16, temperature=0.0),
        )
        if not getattr(resp, "text", None):
            raise ExecutionAbortError("API ping returned empty response.")

    def _call(prompt_text: str) -> Dict[str, Any]:
        t0 = time.perf_counter()
        resp = client.models.generate_content(
            model=model_id,
            contents=prompt_text,
            config=genai_types.GenerateContentConfig(
                max_output_tokens=max_output_tokens,
                temperature=temperature,
            ),
        )
        latency_s = time.perf_counter() - t0
        raw_text = getattr(resp, "text", None)
        usage = getattr(resp, "usage_metadata", None)
        usage_raw = _serialize_usage_metadata(usage)
        in_tokens = getattr(usage, "prompt_token_count", None) if usage is not None else None
        out_tokens = getattr(usage, "candidates_token_count", None) if usage is not None else None
        thinking_tokens = getattr(usage, "thoughts_token_count", None) if usage is not None else None
        cands = getattr(resp, "candidates", None)
        candidates_present = bool(cands and len(cands) > 0)
        finish_reason = None
        if candidates_present:
            fr = getattr(cands[0], "finish_reason", None)
            finish_reason = str(fr) if fr is not None else None

        return {
            "raw_text": "" if raw_text is None else str(raw_text),
            "candidates_present": candidates_present,
            "finish_reason": finish_reason,
            "in_tokens": in_tokens,
            "out_tokens": out_tokens,
            "thinking_tokens": thinking_tokens,
            "usage_metadata_raw": usage_raw,
            "latency_s": latency_s,
            "sdk_version": sdk_version,
            "sdk_auto_retry_disabled": sdk_auto_retry_disabled,
        }

    return _ping, _call, runtime_meta


def _write_generation_lock(
    *,
    work_dir: Path,
    lock: Mapping[str, Any],
    lock_sha256: str,
    seal_info: Mapping[str, Any],
    schedule: Mapping[str, Any],
    execution_mode: str,
    run_id: str,
) -> Dict[str, Any]:
    gen_path = work_dir / GENERATIONS_FILENAME
    sched_path = work_dir / SCHEDULE_FILENAME
    attempt_path = work_dir / ATTEMPT_LOG_FILENAME
    if not attempt_path.is_file() or attempt_path.stat().st_size == 0:
        raise SealVerificationError("ATTEMPT_LOG_MISSING_OR_EMPTY_BEFORE_GENERATION_LOCK")
    lock_core = {
        "schema_version": "1.0.0",
        "lock_type": "GENERATION_LOCK",
        "experiment_id": lock["experiment_id"],
        "design_profile": lock["design_profile"],
        "execution_mode": execution_mode,
        "run_id": run_id,
        "locked_utc": _utc_now_iso(),
        "total_slots": EXPECTED_SLOTS,
        "preregistration_lock_sha256": lock_sha256,
        "schedule_manifest_sha256": schedule["manifest_sha256"],
        "schedule_body_canon_sha256": schedule["schedule_body_canon_sha256"],
        "schedule_file_sha256": _sha256_file(sched_path),
        "generations_jsonl_sha256": _sha256_file(gen_path),
        "attempt_log_jsonl_sha256": _sha256_file(attempt_path),
        "sealed_manifest_master_sha256": seal_info["manifest_master_sha256"],
        "sealed_sha256sums_master_sha256": seal_info["sha256sums_master_sha256"],
    }
    gen_lock = dict(lock_core)
    gen_lock["generation_lock_sha256"] = _sha256_bytes(_canonical_json_bytes(lock_core))
    _write_exclusive_json(work_dir / GENERATION_LOCK_FILENAME, gen_lock)
    return gen_lock


def verify_generation_lock(
    *,
    work_dir: Path,
    lock: Mapping[str, Any],
    lock_sha256: str,
    seal_info: Mapping[str, Any],
    schedule: Mapping[str, Any],
    tasks_by_id: Mapping[str, Mapping[str, Any]],
    expected_prompt_hashes: Mapping[int, str],
    execution_mode: str,
) -> Tuple[Dict[str, Any], str]:
    """Verify cycle2b_generation_lock.json integrity, file hashes, all 432 generation records, and full attempt history."""
    gl_path = work_dir / GENERATION_LOCK_FILENAME
    if not gl_path.is_file():
        raise IncompleteDataError(f"GENERATION_LOCK_MISSING: {gl_path}")

    gl_bytes = gl_path.read_bytes()
    gl_file_sha = _sha256_bytes(gl_bytes)
    try:
        gl = json.loads(gl_bytes.decode("utf-8"))
    except Exception as exc:
        raise SealVerificationError(f"GENERATION_LOCK_CORRUPTED_JSON: {exc}") from exc

    if not isinstance(gl, dict) or gl.get("lock_type") != "GENERATION_LOCK":
        raise SealVerificationError("GENERATION_LOCK_INVALID_TYPE")
    if gl.get("execution_mode") != execution_mode:
        raise SealVerificationError(
            f"GENERATION_LOCK_MODE_MISMATCH: got={gl.get('execution_mode')!r}, expected={execution_mode!r}"
        )
    if gl.get("run_id") != schedule.get("run_id"):
        raise SealVerificationError("GENERATION_LOCK_RUN_ID_MISMATCH")
    if gl.get("experiment_id") != lock["experiment_id"] or gl.get("design_profile") != lock["design_profile"]:
        raise SealVerificationError("GENERATION_LOCK_EXPERIMENT_MISMATCH")
    if gl.get("total_slots") != EXPECTED_SLOTS:
        raise SealVerificationError(f"GENERATION_LOCK_SLOTS_MISMATCH: {gl.get('total_slots')!r}")

    core = {k: v for k, v in gl.items() if k != "generation_lock_sha256"}
    recomputed_gl_sha = _sha256_bytes(_canonical_json_bytes(core))
    if gl.get("generation_lock_sha256") != recomputed_gl_sha:
        raise SealVerificationError("GENERATION_LOCK_SELF_HASH_MISMATCH")

    if gl.get("preregistration_lock_sha256") != lock_sha256:
        raise SealVerificationError("GENERATION_LOCK_PREREG_HASH_MISMATCH")
    if gl.get("schedule_manifest_sha256") != schedule["manifest_sha256"]:
        raise SealVerificationError("GENERATION_LOCK_SCHEDULE_MANIFEST_HASH_MISMATCH")
    if gl.get("schedule_body_canon_sha256") != schedule["schedule_body_canon_sha256"]:
        raise SealVerificationError("GENERATION_LOCK_SCHEDULE_BODY_HASH_MISMATCH")
    if gl.get("sealed_manifest_master_sha256") != seal_info["manifest_master_sha256"]:
        raise SealVerificationError("GENERATION_LOCK_SEALED_MANIFEST_HASH_MISMATCH")
    if gl.get("sealed_sha256sums_master_sha256") != seal_info["sha256sums_master_sha256"]:
        raise SealVerificationError("GENERATION_LOCK_SEALED_SUMS_HASH_MISMATCH")

    gen_path = work_dir / GENERATIONS_FILENAME
    sched_path = work_dir / SCHEDULE_FILENAME
    attempt_path = work_dir / ATTEMPT_LOG_FILENAME
    if not gen_path.is_file() or not sched_path.is_file() or not attempt_path.is_file():
        raise SealVerificationError("GENERATION_LOCK_ARTIFACT_MISSING")

    if _sha256_file(gen_path) != gl.get("generations_jsonl_sha256"):
        raise SealVerificationError("GENERATION_LOCK_GENERATIONS_JSONL_HASH_MISMATCH")
    if _sha256_file(sched_path) != gl.get("schedule_file_sha256"):
        raise SealVerificationError("GENERATION_LOCK_SCHEDULE_FILE_HASH_MISMATCH")
    if _sha256_file(attempt_path) != gl.get("attempt_log_jsonl_sha256"):
        raise SealVerificationError("GENERATION_LOCK_ATTEMPT_LOG_HASH_MISMATCH")

    generations = _load_jsonl_by_slot(gen_path)
    validate_slot_records(
        generations,
        schedule=schedule,
        tasks_by_id=tasks_by_id,
        lock=lock,
        lock_sha256=lock_sha256,
        expected_prompt_hashes=expected_prompt_hashes,
        execution_mode=execution_mode,
        kind="generation",
        require_complete=True,
    )
    attempt_entries = _load_attempt_log(attempt_path)
    validate_attempt_history(
        attempt_entries,
        generations,
        schedule=schedule,
        lock_sha256=lock_sha256,
        execution_mode=execution_mode,
        require_complete=True,
    )

    return gl, gl_file_sha


def _write_scoring_lock(
    *,
    work_dir: Path,
    lock: Mapping[str, Any],
    lock_sha256: str,
    seal_info: Mapping[str, Any],
    schedule: Mapping[str, Any],
    gen_lock: Mapping[str, Any],
    gen_lock_file_sha: str,
    execution_mode: str,
    run_id: str,
) -> Dict[str, Any]:
    gen_path = work_dir / GENERATIONS_FILENAME
    scores_path = work_dir / SCORES_FILENAME
    lock_core = {
        "schema_version": "1.0.0",
        "lock_type": "SCORING_LOCK",
        "experiment_id": lock["experiment_id"],
        "design_profile": lock["design_profile"],
        "execution_mode": execution_mode,
        "run_id": run_id,
        "locked_utc": _utc_now_iso(),
        "total_slots": EXPECTED_SLOTS,
        "preregistration_lock_sha256": lock_sha256,
        "schedule_manifest_sha256": schedule["manifest_sha256"],
        "schedule_body_canon_sha256": schedule["schedule_body_canon_sha256"],
        "generation_lock_sha256": gen_lock["generation_lock_sha256"],
        "generation_lock_file_sha256": gen_lock_file_sha,
        "generations_jsonl_sha256": _sha256_file(gen_path),
        "scores_jsonl_sha256": _sha256_file(scores_path),
        "sealed_manifest_master_sha256": seal_info["manifest_master_sha256"],
        "sealed_sha256sums_master_sha256": seal_info["sha256sums_master_sha256"],
    }
    scoring_lock = dict(lock_core)
    scoring_lock["scoring_lock_sha256"] = _sha256_bytes(_canonical_json_bytes(lock_core))
    _write_exclusive_json(work_dir / SCORING_LOCK_FILENAME, scoring_lock)
    return scoring_lock


def verify_scoring_lock(
    *,
    work_dir: Path,
    lock: Mapping[str, Any],
    lock_sha256: str,
    seal_info: Mapping[str, Any],
    schedule: Mapping[str, Any],
    tasks_by_id: Mapping[str, Mapping[str, Any]],
    expected_prompt_hashes: Mapping[int, str],
    gen_lock: Mapping[str, Any],
    gen_lock_file_sha: str,
    execution_mode: str,
) -> Dict[str, Any]:
    """Verify cycle2b_scoring_lock.json integrity, cryptographic binding to Generation Lock, and all 432 score records."""
    sl_path = work_dir / SCORING_LOCK_FILENAME
    if not sl_path.is_file():
        raise IncompleteDataError(f"SCORING_LOCK_MISSING: {sl_path}")

    try:
        sl = json.loads(sl_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SealVerificationError(f"SCORING_LOCK_CORRUPTED_JSON: {exc}") from exc

    if not isinstance(sl, dict) or sl.get("lock_type") != "SCORING_LOCK":
        raise SealVerificationError("SCORING_LOCK_INVALID_TYPE")
    if sl.get("execution_mode") != execution_mode:
        raise SealVerificationError(
            f"SCORING_LOCK_MODE_MISMATCH: got={sl.get('execution_mode')!r}, expected={execution_mode!r}"
        )
    if sl.get("run_id") != gen_lock.get("run_id"):
        raise SealVerificationError("SCORING_LOCK_RUN_ID_MISMATCH")
    if sl.get("experiment_id") != lock["experiment_id"] or sl.get("design_profile") != lock["design_profile"]:
        raise SealVerificationError("SCORING_LOCK_EXPERIMENT_MISMATCH")
    if sl.get("total_slots") != EXPECTED_SLOTS:
        raise SealVerificationError(f"SCORING_LOCK_SLOTS_MISMATCH: {sl.get('total_slots')!r}")

    core = {k: v for k, v in sl.items() if k != "scoring_lock_sha256"}
    recomputed_sl_sha = _sha256_bytes(_canonical_json_bytes(core))
    if sl.get("scoring_lock_sha256") != recomputed_sl_sha:
        raise SealVerificationError("SCORING_LOCK_SELF_HASH_MISMATCH")

    if sl.get("preregistration_lock_sha256") != lock_sha256:
        raise SealVerificationError("SCORING_LOCK_PREREG_HASH_MISMATCH")
    if sl.get("schedule_manifest_sha256") != schedule["manifest_sha256"]:
        raise SealVerificationError("SCORING_LOCK_SCHEDULE_MANIFEST_HASH_MISMATCH")
    if sl.get("schedule_body_canon_sha256") != schedule["schedule_body_canon_sha256"]:
        raise SealVerificationError("SCORING_LOCK_SCHEDULE_BODY_HASH_MISMATCH")
    if sl.get("generation_lock_sha256") != gen_lock["generation_lock_sha256"]:
        raise SealVerificationError("SCORING_LOCK_GEN_LOCK_HASH_MISMATCH")
    if sl.get("generation_lock_file_sha256") != gen_lock_file_sha:
        raise SealVerificationError("SCORING_LOCK_GEN_LOCK_FILE_HASH_MISMATCH")
    if sl.get("sealed_manifest_master_sha256") != seal_info["manifest_master_sha256"]:
        raise SealVerificationError("SCORING_LOCK_SEALED_MANIFEST_HASH_MISMATCH")
    if sl.get("sealed_sha256sums_master_sha256") != seal_info["sha256sums_master_sha256"]:
        raise SealVerificationError("SCORING_LOCK_SEALED_SUMS_HASH_MISMATCH")

    gen_path = work_dir / GENERATIONS_FILENAME
    scores_path = work_dir / SCORES_FILENAME
    if not scores_path.is_file() or not gen_path.is_file():
        raise SealVerificationError("SCORING_LOCK_ARTIFACT_MISSING")
    if _sha256_file(gen_path) != sl.get("generations_jsonl_sha256"):
        raise SealVerificationError("SCORING_LOCK_GENERATIONS_JSONL_HASH_MISMATCH")
    if _sha256_file(scores_path) != sl.get("scores_jsonl_sha256"):
        raise SealVerificationError("SCORING_LOCK_SCORES_JSONL_HASH_MISMATCH")

    generations = _load_jsonl_by_slot(gen_path)
    scores = _load_jsonl_by_slot(scores_path)
    validate_slot_records(
        scores,
        schedule=schedule,
        tasks_by_id=tasks_by_id,
        lock=lock,
        lock_sha256=lock_sha256,
        expected_prompt_hashes=expected_prompt_hashes,
        execution_mode=execution_mode,
        kind="score",
        require_complete=True,
        expected_generation_lock_sha256=gen_lock["generation_lock_sha256"],
    )
    for s_idx in range(1, EXPECTED_SLOTS + 1):
        gen_raw_sha = _sha256_bytes(str(generations[s_idx]["raw_text"]).encode("utf-8"))
        if scores[s_idx].get("raw_text_sha256") != gen_raw_sha:
            raise SealVerificationError(f"SCORE_RAW_TEXT_SHA256_MISMATCH: slot={s_idx}")

    return sl


def execute_generation_slots(
    *,
    schedule: Mapping[str, Any],
    tasks_by_id: Mapping[str, Mapping[str, Any]],
    seal_info: Mapping[str, Any],
    work_dir: Path,
    lock: Mapping[str, Any],
    lock_sha256: str,
    repo_root: Path,
    execution_mode: str,
    run_id: str,
    caller_fn: Callable[[str], Dict[str, Any]],
    ping_fn: Optional[Callable[[], None]] = None,
    max_retries: int = MAX_RETRIES,
    backoff_base_s: float = 2.0,
    runtime_meta: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Execute uncompleted generation slots ONLY (no grading/score_int), enforcing immutable locks and strict resume freeze (E-R1/E-R2/E-R3)."""
    parity = verify_g3_g5_parity(repo_root)
    if not parity.get("passed"):
        raise SealVerificationError(f"G3/G5 prompt parity check failed: {parity}")

    expected_prompt_hashes = _compute_expected_prompt_hashes(schedule, tasks_by_id, lock, repo_root)

    # E-R1: Check existing Scoring Lock / Generation Lock BEFORE any Ping, API call, or file modification
    scoring_lock_path = work_dir / SCORING_LOCK_FILENAME
    gen_lock_path = work_dir / GENERATION_LOCK_FILENAME
    if scoring_lock_path.exists():
        if not gen_lock_path.exists():
            raise SealVerificationError("SCORING_LOCK_EXISTS_WITHOUT_GENERATION_LOCK")
        existing_gl, existing_gl_file_sha = verify_generation_lock(
            work_dir=work_dir,
            lock=lock,
            lock_sha256=lock_sha256,
            seal_info=seal_info,
            schedule=schedule,
            tasks_by_id=tasks_by_id,
            expected_prompt_hashes=expected_prompt_hashes,
            execution_mode=execution_mode,
        )
        verify_scoring_lock(
            work_dir=work_dir,
            lock=lock,
            lock_sha256=lock_sha256,
            seal_info=seal_info,
            schedule=schedule,
            tasks_by_id=tasks_by_id,
            expected_prompt_hashes=expected_prompt_hashes,
            gen_lock=existing_gl,
            gen_lock_file_sha=existing_gl_file_sha,
            execution_mode=execution_mode,
        )
        return existing_gl

    if gen_lock_path.exists():
        existing_gl, _ = verify_generation_lock(
            work_dir=work_dir,
            lock=lock,
            lock_sha256=lock_sha256,
            seal_info=seal_info,
            schedule=schedule,
            tasks_by_id=tasks_by_id,
            expected_prompt_hashes=expected_prompt_hashes,
            execution_mode=execution_mode,
        )
        return existing_gl

    work_dir.mkdir(parents=True, exist_ok=True)
    if execution_mode == "dry_run":
        _write_dry_run_marker(work_dir, run_id)

    generations_path = work_dir / GENERATIONS_FILENAME
    attempt_log_path = work_dir / ATTEMPT_LOG_FILENAME

    completed = _load_jsonl_by_slot(generations_path)
    if completed:
        validate_slot_records(
            completed,
            schedule=schedule,
            tasks_by_id=tasks_by_id,
            lock=lock,
            lock_sha256=lock_sha256,
            expected_prompt_hashes=expected_prompt_hashes,
            execution_mode=execution_mode,
            kind="generation",
            require_complete=False,
        )

    existing_attempts = _load_attempt_log(attempt_log_path)
    hist_summary = validate_attempt_history(
        existing_attempts,
        completed,
        schedule=schedule,
        lock_sha256=lock_sha256,
        execution_mode=execution_mode,
        require_complete=False,
        max_attempts=MAX_RETRIES,
    )

    # E-R3: Strict Resume Freeze Rules BEFORE any Ping or API call!
    if hist_summary["terminal_failed_slots"]:
        slot_f = hist_summary["terminal_failed_slots"][0]
        _atomic_write_json(
            work_dir / RUN_STATUS_FILENAME,
            {
                "status": "TERMINAL_API_ERROR",
                "confirmatory_status": "INCOMPLETE_CONFIRMATORY_DATA",
                "execution_mode": execution_mode,
                "run_id": run_id,
                "terminal_failed_slots": hist_summary["terminal_failed_slots"],
                "reason": "FROZEN_AFTER_FAILED_TERMINAL",
                "timestamp_utc": _utc_now_iso(),
            },
        )
        raise IncompleteDataError(
            f"TERMINAL_API_ERROR: run is frozen after FAILED_TERMINAL on slot {slot_f}; zero additional API calls allowed."
        )

    if hist_summary["unresolved_started_slots"]:
        slot_u = hist_summary["unresolved_started_slots"][0]
        _atomic_write_json(
            work_dir / RUN_STATUS_FILENAME,
            {
                "status": "UNKNOWN_INTERRUPTED",
                "confirmatory_status": "INCOMPLETE_CONFIRMATORY_DATA",
                "execution_mode": execution_mode,
                "run_id": run_id,
                "unresolved_started_slots": hist_summary["unresolved_started_slots"],
                "reason": "FROZEN_UNRESOLVED_STARTED_ATTEMPT",
                "timestamp_utc": _utc_now_iso(),
            },
        )
        raise IncompleteDataError(
            f"UNKNOWN_INTERRUPTED: unresolved STARTED attempt remains on slot {slot_u}; auto-resend is forbidden."
        )

    if hist_summary["orphan_success_slots"]:
        slot_o = hist_summary["orphan_success_slots"][0]
        _atomic_write_json(
            work_dir / RUN_STATUS_FILENAME,
            {
                "status": "INVALID",
                "confirmatory_status": "INCOMPLETE_CONFIRMATORY_DATA",
                "execution_mode": execution_mode,
                "run_id": run_id,
                "orphan_success_slots": hist_summary["orphan_success_slots"],
                "reason": "ORPHAN_SUCCESS_WITHOUT_GENERATION",
                "timestamp_utc": _utc_now_iso(),
            },
        )
        raise SealVerificationError(
            f"ORPHAN_SUCCESS_WITHOUT_GENERATION: slot {slot_o} has SUCCESS in attempt log but missing from generations.jsonl; auto-regeneration is forbidden."
        )

    if hist_summary["exhausted_retryable_slots"]:
        slot_e = hist_summary["exhausted_retryable_slots"][0]
        _atomic_write_json(
            work_dir / RUN_STATUS_FILENAME,
            {
                "status": "INCOMPLETE_CONFIRMATORY_DATA",
                "execution_mode": execution_mode,
                "run_id": run_id,
                "exhausted_slots": hist_summary["exhausted_retryable_slots"],
                "reason": "CUMULATIVE_ATTEMPT_LIMIT_EXHAUSTED",
                "timestamp_utc": _utc_now_iso(),
            },
        )
        raise IncompleteDataError(
            f"INCOMPLETE_CONFIRMATORY_DATA: slot {slot_e} already exhausted cumulative {MAX_RETRIES} attempts."
        )

    prior_started_counts: Dict[int, int] = dict(hist_summary["started_counts"])
    prior_seqs_by_slot: Dict[int, List[int]] = {k: list(v) for k, v in hist_summary["seqs_by_slot"].items()}
    next_log_seq = hist_summary["total_entries"]

    slots: List[Dict[str, Any]] = list(schedule["slots"])
    remaining = [s for s in slots if int(s["slot_idx"]) not in completed]

    if remaining and ping_fn is not None:
        ping_fn()

    model_id = str(lock["target_model"])
    max_output_tokens = int(lock["max_output_tokens"])
    temperature = float(lock["temperature"])
    schedule_msha = str(schedule["manifest_sha256"])
    rt_meta = dict(runtime_meta or {})
    default_sdk_ver = str(rt_meta.get("sdk_version", "dry_run_mock" if execution_mode == "dry_run" else _get_google_genai_version()))
    py_ver = str(rt_meta.get("python_version", sys.version.split()[0]))
    sdk_retry_disabled = rt_meta.get("sdk_auto_retry_disabled", True)

    effective_max = min(max_retries, MAX_RETRIES)

    with (
        generations_path.open("a", encoding="utf-8", newline="\n") as gen_fh,
        attempt_log_path.open("a", encoding="utf-8", newline="\n") as att_fh,
    ):
        for slot in remaining:
            slot_idx = int(slot["slot_idx"])
            tid = str(slot["task_id"])
            group = str(slot["group"])
            task = tasks_by_id[tid]
            full_prompt = render_slot_prompt(repo_root, group, task["prompt"], max_output_tokens)
            prompt_sha = expected_prompt_hashes[slot_idx]

            already_tried = prior_started_counts.get(slot_idx, 0)
            if already_tried >= effective_max:
                _atomic_write_json(
                    work_dir / RUN_STATUS_FILENAME,
                    {
                        "status": "INCOMPLETE_CONFIRMATORY_DATA",
                        "execution_mode": execution_mode,
                        "run_id": run_id,
                        "failed_slot_idx": slot_idx,
                        "task_id": tid,
                        "group": group,
                        "cumulative_attempts": already_tried,
                        "max_attempts": effective_max,
                        "reason": "CUMULATIVE_ATTEMPT_LIMIT_ALREADY_EXHAUSTED",
                        "timestamp_utc": _utc_now_iso(),
                    },
                )
                raise IncompleteDataError(
                    f"INCOMPLETE_CONFIRMATORY_DATA: slot {slot_idx} already exhausted cumulative "
                    f"{already_tried}/{effective_max} attempts across restarts."
                )

            api_res: Optional[Dict[str, Any]] = None
            slot_refs = list(prior_seqs_by_slot.get(slot_idx, []))
            cumulative_attempts = already_tried

            for attempt_num in range(already_tried + 1, effective_max + 1):
                cumulative_attempts = attempt_num
                started_utc = _utc_now_iso()

                # E-R3a: Persist STARTED BEFORE calling caller_fn (flush + fsync immediately)
                next_log_seq += 1
                slot_refs.append(next_log_seq)
                start_entry = {
                    "attempt_seq": next_log_seq,
                    "slot_idx": slot_idx,
                    "attempt_num": attempt_num,
                    "started_utc": started_utc,
                    "ended_utc": None,
                    "status": "STARTED",
                    "http_status": None,
                    "error_code": None,
                    "error_category": None,
                    "retryable": None,
                    "exception_type": None,
                    "message": None,
                    "execution_mode": execution_mode,
                    "run_id": run_id,
                    "schedule_manifest_sha256": schedule_msha,
                    "preregistration_lock_sha256": lock_sha256,
                    "sdk_version": default_sdk_ver,
                    "python_version": py_ver,
                }
                att_fh.write(json.dumps(start_entry, ensure_ascii=False) + "\n")
                att_fh.flush()
                os.fsync(att_fh.fileno())

                try:
                    raw_res = caller_fn(full_prompt)
                    raw_text = "" if raw_res.get("raw_text") is None else str(raw_res.get("raw_text"))
                    candidates_present = raw_res.get("candidates_present")
                    if candidates_present is None:
                        candidates_present = bool(raw_text) or (raw_res.get("finish_reason") is not None)
                    usage_raw = raw_res.get("usage_metadata_raw")
                    finish_reason = raw_res.get("finish_reason")

                    if (
                        raw_text == ""
                        and not candidates_present
                        and usage_raw is None
                        and finish_reason is None
                        and raw_res.get("in_tokens") is None
                        and raw_res.get("out_tokens") is None
                    ):
                        raise EmptyAPIResponseError(
                            f"Abnormal empty SDK response on slot {slot_idx} (no text, candidates, usage, or finish_reason)."
                        )

                    ended_utc = _utc_now_iso()
                    next_log_seq += 1
                    slot_refs.append(next_log_seq)
                    succ_entry = {
                        "attempt_seq": next_log_seq,
                        "slot_idx": slot_idx,
                        "attempt_num": attempt_num,
                        "started_utc": started_utc,
                        "ended_utc": ended_utc,
                        "status": "SUCCESS",
                        "http_status": 200,
                        "error_code": None,
                        "error_category": None,
                        "retryable": False,
                        "exception_type": None,
                        "message": None,
                        "execution_mode": execution_mode,
                        "run_id": run_id,
                        "schedule_manifest_sha256": schedule_msha,
                        "preregistration_lock_sha256": lock_sha256,
                        "sdk_version": str(raw_res.get("sdk_version", default_sdk_ver)),
                        "python_version": py_ver,
                    }
                    att_fh.write(json.dumps(succ_entry, ensure_ascii=False) + "\n")
                    att_fh.flush()
                    os.fsync(att_fh.fileno())
                    api_res = raw_res
                    break
                except Exception as exc:
                    ended_utc = _utc_now_iso()
                    err_info = classify_api_error(exc)
                    fail_status = "FAILED_RETRYABLE" if err_info["retryable"] else "FAILED_TERMINAL"
                    next_log_seq += 1
                    slot_refs.append(next_log_seq)
                    fail_entry = {
                        "attempt_seq": next_log_seq,
                        "slot_idx": slot_idx,
                        "attempt_num": attempt_num,
                        "started_utc": started_utc,
                        "ended_utc": ended_utc,
                        "status": fail_status,
                        "http_status": err_info["http_status"],
                        "error_code": err_info["error_code"],
                        "error_category": err_info["category"],
                        "retryable": err_info["retryable"],
                        "exception_type": type(exc).__name__,
                        "message": str(exc),
                        "execution_mode": execution_mode,
                        "run_id": run_id,
                        "schedule_manifest_sha256": schedule_msha,
                        "preregistration_lock_sha256": lock_sha256,
                        "sdk_version": default_sdk_ver,
                        "python_version": py_ver,
                    }
                    att_fh.write(json.dumps(fail_entry, ensure_ascii=False) + "\n")
                    att_fh.flush()
                    os.fsync(att_fh.fileno())

                    if err_info["retryable"] and attempt_num < effective_max:
                        time.sleep(backoff_base_s * (2 ** (attempt_num - 1)))
                        continue

                    run_st = "TERMINAL_API_ERROR" if not err_info["retryable"] else "INCOMPLETE_CONFIRMATORY_DATA"
                    _atomic_write_json(
                        work_dir / RUN_STATUS_FILENAME,
                        {
                            "status": run_st,
                            "confirmatory_status": "INCOMPLETE_CONFIRMATORY_DATA",
                            "execution_mode": execution_mode,
                            "run_id": run_id,
                            "failed_slot_idx": slot_idx,
                            "task_id": tid,
                            "group": group,
                            "cumulative_attempts": attempt_num,
                            "max_attempts": effective_max,
                            "error_category": err_info["category"],
                            "http_status": err_info["http_status"],
                            "error_code": err_info["error_code"],
                            "exception_type": type(exc).__name__,
                            "message": str(exc),
                            "timestamp_utc": ended_utc,
                        },
                    )
                    raise IncompleteDataError(
                        f"{run_st}: slot {slot_idx} ({tid}, {group}, rep={slot['rep']}) "
                        f"aborted at cumulative attempt {attempt_num}/{effective_max} "
                        f"[{err_info['category']}]: {type(exc).__name__}: {exc}"
                    ) from exc

            if api_res is None:
                raise IncompleteDataError(f"INCOMPLETE_CONFIRMATORY_DATA: slot {slot_idx} produced no response.")

            raw_text = "" if api_res.get("raw_text") is None else str(api_res.get("raw_text"))
            extracted, tag_ok, _ = extract_final_submission(raw_text)

            record = {
                "slot_idx": slot_idx,
                "block_id": int(slot["block_idx"]),
                "task_id": tid,
                "author_source": task["author_source"],
                "category": task["category"],
                "is_clean_control": bool(task["is_clean_control"]),
                "group": group,
                "rep": int(slot["rep"]),
                "model": model_id,
                "max_output_tokens": max_output_tokens,
                "temperature": temperature,
                "prompt_sha256": prompt_sha,
                "execution_mode": execution_mode,
                "run_id": run_id,
                "schedule_manifest_sha256": schedule_msha,
                "preregistration_lock_sha256": lock_sha256,
                "raw_text": raw_text,
                "raw_text_sha256": _sha256_bytes(raw_text.encode("utf-8")),
                "extracted_submission": extracted,
                "tag_ok": bool(tag_ok),
                "finish_reason": api_res.get("finish_reason"),
                "in_tokens": api_res.get("in_tokens"),
                "out_tokens": api_res.get("out_tokens"),
                "thinking_tokens": api_res.get("thinking_tokens"),
                "usage_metadata_raw": api_res.get("usage_metadata_raw"),
                "latency_s": api_res.get("latency_s"),
                "n_attempts": cumulative_attempts,
                "attempt_log_refs": slot_refs,
                "sdk_version": str(api_res.get("sdk_version", default_sdk_ver)),
                "python_version": py_ver,
                "sdk_auto_retry_disabled": api_res.get("sdk_auto_retry_disabled", sdk_retry_disabled),
                "timestamp_utc": _utc_now_iso(),
            }
            gen_fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            gen_fh.flush()
            os.fsync(gen_fh.fileno())
            completed[slot_idx] = record

    # E-R2: Mandatory full validation of 432 generation records AND attempt history BEFORE creating Generation Lock
    validate_slot_records(
        completed,
        schedule=schedule,
        tasks_by_id=tasks_by_id,
        lock=lock,
        lock_sha256=lock_sha256,
        expected_prompt_hashes=expected_prompt_hashes,
        execution_mode=execution_mode,
        kind="generation",
        require_complete=True,
    )
    final_attempt_entries = _load_attempt_log(attempt_log_path)
    validate_attempt_history(
        final_attempt_entries,
        completed,
        schedule=schedule,
        lock_sha256=lock_sha256,
        execution_mode=execution_mode,
        require_complete=True,
    )

    gen_lock = _write_generation_lock(
        work_dir=work_dir,
        lock=lock,
        lock_sha256=lock_sha256,
        seal_info=seal_info,
        schedule=schedule,
        execution_mode=execution_mode,
        run_id=run_id,
    )
    _atomic_write_json(
        work_dir / RUN_STATUS_FILENAME,
        {
            "status": "GENERATION_LOCKED",
            "execution_mode": execution_mode,
            "run_id": run_id,
            "total_slots": EXPECTED_SLOTS,
            "generation_lock_sha256": gen_lock["generation_lock_sha256"],
            "timestamp_utc": _utc_now_iso(),
        },
    )
    return gen_lock


def _build_stripped_subprocess_env() -> Dict[str, str]:
    """Construct minimal subprocess environment with ALL API keys/tokens/credentials stripped (B-07)."""
    clean_env: Dict[str, str] = {}
    for k in _SAFE_SUBPROCESS_ENV_KEYS:
        if k in os.environ:
            upper_k = k.upper()
            if not any(sub in upper_k for sub in _SENSITIVE_ENV_SUBSTRINGS):
                clean_env[k] = os.environ[k]
    clean_env["PYTHONDONTWRITEBYTECODE"] = "1"
    clean_env["PYTHONUTF8"] = "1"
    return clean_env


def grade_in_isolated_subprocess(
    tasks_by_id: Mapping[str, Mapping[str, Any]],
    items: Sequence[Mapping[str, Any]],
    *,
    timeout_s: float = 180.0,
) -> Dict[int, int]:
    """Execute verified grader bytes inside an isolated python -B -I subprocess with credentials stripped (B-07)."""
    needed_tids = sorted({str(it["task_id"]) for it in items})
    graders_spec = {}
    for tid in needed_tids:
        t = tasks_by_id[tid]
        graders_spec[tid] = {
            "rel_path": t["grader_rel_path"],
            "expected_sha256": t["grader_sha256"],
            "source_b64": base64.b64encode(t["grader_bytes"]).decode("ascii"),
        }

    payload_str = json.dumps(
        {
            "graders": graders_spec,
            "items": [
                {
                    "slot_idx": int(it["slot_idx"]),
                    "task_id": str(it["task_id"]),
                    "raw_text": str(it["raw_text"]),
                }
                for it in items
            ],
        },
        ensure_ascii=False,
    )

    clean_env = _build_stripped_subprocess_env()
    try:
        proc = subprocess.run(
            [sys.executable, "-B", "-I", "-X", "utf8", "-c", _ISOLATED_SCORER_WORKER],
            input=payload_str,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=clean_env,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ScoringExecutionError(f"ISOLATED_SCORER_TIMEOUT after {timeout_s}s") from exc

    if proc.returncode != 0:
        raise ScoringExecutionError(
            f"ISOLATED_SCORER_FAILED(rc={proc.returncode}): {(proc.stderr or proc.stdout).strip()}"
        )

    try:
        out_obj = json.loads(proc.stdout)
    except Exception as exc:
        raise ScoringExecutionError(f"ISOLATED_SCORER_BAD_JSON: {exc}") from exc

    if not isinstance(out_obj, Mapping) or out_obj.get("ok") is not True:
        raise ScoringExecutionError(f"ISOLATED_SCORER_NOT_OK: {out_obj!r}")

    scores_by_slot: Dict[int, int] = {}
    for entry in out_obj.get("results", []):
        s_idx = int(entry["slot_idx"])
        score = validate_int_score(entry["score_int"])
        scores_by_slot[s_idx] = score

    if len(scores_by_slot) != len(items):
        raise ScoringExecutionError(
            f"ISOLATED_SCORER_COUNT_MISMATCH: expected={len(items)}, got={len(scores_by_slot)}"
        )
    return scores_by_slot


def score_generations(
    *,
    suite_dir: Path,
    lock_file: Path,
    output_dir: Path,
    repo_root: Path = REPO_ROOT,
    execution_mode: str = "production",
    trusted_manifest_path: Optional[Path] = None,
    timeout_s: float = 180.0,
) -> Dict[str, Any]:
    """Independent Stage-2 scoring mode: verify Generation Lock & attempt history, enforce immutable Scoring Lock, grade in isolated subprocess (E-R1/E-R2/B-07)."""
    work_dir = resolve_work_dir(output_dir, execution_mode)
    seal_info = verify_sealed_suite(
        suite_dir,
        lock_file,
        execution_mode=execution_mode,
        repo_root=repo_root,
        trusted_manifest_path=trusted_manifest_path,
    )
    lock = seal_info["lock"]
    lock_sha256 = seal_info["lock_sha256"]
    tasks_by_id = load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)

    schedule_path = work_dir / SCHEDULE_FILENAME
    if not schedule_path.is_file():
        raise IncompleteDataError(f"SCHEDULE_MISSING: {schedule_path}")
    existing_sched = json.loads(schedule_path.read_text(encoding="utf-8"))
    run_id = str(existing_sched.get("run_id", ""))
    schedule = ensure_schedule(
        tasks_by_id,
        lock,
        lock_sha256,
        work_dir,
        execution_mode=execution_mode,
        run_id=run_id,
    )
    expected_prompt_hashes = _compute_expected_prompt_hashes(schedule, tasks_by_id, lock, repo_root)

    gen_lock, gen_lock_file_sha = verify_generation_lock(
        work_dir=work_dir,
        lock=lock,
        lock_sha256=lock_sha256,
        seal_info=seal_info,
        schedule=schedule,
        tasks_by_id=tasks_by_id,
        expected_prompt_hashes=expected_prompt_hashes,
        execution_mode=execution_mode,
    )

    # E-R1: If Scoring Lock already exists, verify strictly; return untouched if valid, reject as INVALID if tampered
    scoring_lock_path = work_dir / SCORING_LOCK_FILENAME
    if scoring_lock_path.exists():
        existing_sl = verify_scoring_lock(
            work_dir=work_dir,
            lock=lock,
            lock_sha256=lock_sha256,
            seal_info=seal_info,
            schedule=schedule,
            tasks_by_id=tasks_by_id,
            expected_prompt_hashes=expected_prompt_hashes,
            gen_lock=gen_lock,
            gen_lock_file_sha=gen_lock_file_sha,
            execution_mode=execution_mode,
        )
        return existing_sl

    generations = _load_jsonl_by_slot(work_dir / GENERATIONS_FILENAME)
    items_to_grade = [generations[s_idx] for s_idx in range(1, EXPECTED_SLOTS + 1)]
    scores_by_slot = grade_in_isolated_subprocess(tasks_by_id, items_to_grade, timeout_s=timeout_s)

    scored_utc = _utc_now_iso()
    score_lines: List[str] = []
    score_records: Dict[int, Dict[str, Any]] = {}
    for s_idx in range(1, EXPECTED_SLOTS + 1):
        gen = generations[s_idx]
        tid = str(gen["task_id"])
        task = tasks_by_id[tid]
        s_rec = {
            "slot_idx": s_idx,
            "block_id": int(gen["block_id"]),
            "task_id": tid,
            "author_source": gen["author_source"],
            "category": gen["category"],
            "is_clean_control": bool(gen["is_clean_control"]),
            "group": gen["group"],
            "rep": int(gen["rep"]),
            "model": gen["model"],
            "max_output_tokens": int(gen["max_output_tokens"]),
            "temperature": float(gen["temperature"]),
            "prompt_sha256": gen["prompt_sha256"],
            "execution_mode": execution_mode,
            "run_id": gen["run_id"],
            "schedule_manifest_sha256": gen["schedule_manifest_sha256"],
            "preregistration_lock_sha256": lock_sha256,
            "generation_lock_sha256": gen_lock["generation_lock_sha256"],
            "raw_text_sha256": _sha256_bytes(str(gen["raw_text"]).encode("utf-8")),
            "tag_ok": bool(gen["tag_ok"]),
            "score_int": scores_by_slot[s_idx],
            "grader_rel_path": task["grader_rel_path"],
            "grader_sha256": task["grader_sha256"],
            "scored_utc": scored_utc,
        }
        score_records[s_idx] = s_rec
        score_lines.append(json.dumps(s_rec, ensure_ascii=False))

    validate_slot_records(
        score_records,
        schedule=schedule,
        tasks_by_id=tasks_by_id,
        lock=lock,
        lock_sha256=lock_sha256,
        expected_prompt_hashes=expected_prompt_hashes,
        execution_mode=execution_mode,
        kind="score",
        require_complete=True,
        expected_generation_lock_sha256=gen_lock["generation_lock_sha256"],
    )

    _atomic_write_bytes(work_dir / SCORES_FILENAME, ("\n".join(score_lines) + "\n").encode("utf-8"))
    scoring_lock = _write_scoring_lock(
        work_dir=work_dir,
        lock=lock,
        lock_sha256=lock_sha256,
        seal_info=seal_info,
        schedule=schedule,
        gen_lock=gen_lock,
        gen_lock_file_sha=gen_lock_file_sha,
        execution_mode=execution_mode,
        run_id=str(gen_lock["run_id"]),
    )
    return scoring_lock


def _classify_outcome(mean_delta: float, reject_alpha_005: bool) -> str:
    """Exact DESIGN_V1 outcome classification matrix (docs/PREREGISTRATION_CYCLE2B.md L71-77, M-03)."""
    if reject_alpha_005 and mean_delta >= 0.15:
        return "STRONG_REPLICATION"
    if reject_alpha_005 and mean_delta > 0.0:
        return "POSITIVE_REPLICATION"
    if reject_alpha_005 and mean_delta < 0.0:
        return "DIRECTIONAL_REFUTATION"
    if mean_delta > 0.0:
        return "INCONCLUSIVE_POSITIVE"
    return "INCONCLUSIVE_NULL_OR_NEGATIVE"


def _subset_dp(diffs: Sequence[int]) -> Dict[str, Any]:
    res = exact_sign_flip_integer(diffs, max_abs_diff=300)
    return {
        "n_tasks": res["n_tasks"],
        "observed_sum": res["observed_sum"],
        "mean_delta": res["mean_delta"],
        "numerator": res["numerator"],
        "denominator": res["denominator"],
        "p_fraction_str": f"{res['numerator']}/{res['denominator']}",
        "p_value": res["p_value"],
        "reject_alpha_005": res["reject_alpha_005"],
    }


def _holm_bonferroni_exact(p_fractions: Mapping[str, Fraction]) -> Dict[str, Dict[str, Any]]:
    """Exact rational Holm-Bonferroni step-down adjustment for a family of hypotheses."""
    m = len(p_fractions)
    ordered = sorted(p_fractions.items(), key=lambda kv: (kv[1], kv[0]))
    adjusted: Dict[str, Dict[str, Any]] = {}
    running_max = Fraction(0, 1)
    for rank_idx, (name, p_frac) in enumerate(ordered):
        mult = m - rank_idx
        cand = min(Fraction(1, 1), p_frac * mult)
        if cand < running_max:
            cand = running_max
        else:
            running_max = cand
        adjusted[name] = {
            "raw_p_value": float(p_frac),
            "holm_adjusted_p_value": float(cand),
            "holm_adjusted_p_fraction_str": f"{cand.numerator}/{cand.denominator}",
            "reject_holm_alpha_005": (cand <= Fraction(1, 20)),
        }
    return adjusted


def _compute_historical_mixture(
    trap_diffs: Sequence[int],
    clean_diffs: Sequence[int],
    strata_deltas: Mapping[str, Sequence[float]],
    *,
    n_boot: int,
    seed: int,
) -> Dict[str, Any]:
    """Historical Mixture sensitivity analysis: Delta_hist = (2/3)*Delta_Trap + (1/3)*Delta_Clean (M-02)."""
    delta_trap = sum(trap_diffs) / float(len(trap_diffs) * 300)
    delta_clean = sum(clean_diffs) / float(len(clean_diffs) * 300)
    delta_hist = (2.0 / 3.0) * delta_trap + (1.0 / 3.0) * delta_clean

    weighted_diffs = [2 * int(d) for d in trap_diffs] + [int(d) for d in clean_diffs]
    dp_res = exact_sign_flip_integer(weighted_diffs, max_abs_diff=600)

    trap_strata = [list(strata_deltas[k]) for k in sorted(strata_deltas.keys()) if k.endswith("::Trap")]
    clean_strata = [list(strata_deltas[k]) for k in sorted(strata_deltas.keys()) if k.endswith("::Clean")]
    rng = random.Random(seed)
    boot_vals: List[float] = []
    for _ in range(n_boot):
        t_mean = 0.0
        for s_vals in trap_strata:
            n_h = len(s_vals)
            t_mean += sum(s_vals[rng.randrange(n_h)] for _ in range(n_h)) / float(n_h)
        t_mean /= float(len(trap_strata))

        c_mean = 0.0
        for s_vals in clean_strata:
            n_h = len(s_vals)
            c_mean += sum(s_vals[rng.randrange(n_h)] for _ in range(n_h)) / float(n_h)
        c_mean /= float(len(clean_strata))

        boot_vals.append((2.0 / 3.0) * t_mean + (1.0 / 3.0) * c_mean)

    boot_vals.sort()
    lo_idx = max(0, min(n_boot - 1, int(math.floor(0.025 * (n_boot - 1)))))
    hi_idx = max(0, min(n_boot - 1, int(math.ceil(0.975 * (n_boot - 1)))))

    return {
        "weights": {"Trap": "2/3", "Clean": "1/3"},
        "delta_trap": delta_trap,
        "delta_clean": delta_clean,
        "delta_historical_mixture": delta_hist,
        "exact_dp_numerator": dp_res["numerator"],
        "exact_dp_denominator": dp_res["denominator"],
        "exact_dp_p_value": dp_res["p_value"],
        "reject_alpha_005": dp_res["reject_alpha_005"],
        "stratified_bootstrap_95_ci": {
            "n_boot": n_boot,
            "seed": seed,
            "ci_lower": boot_vals[lo_idx],
            "ci_upper": boot_vals[hi_idx],
        },
    }


def _evaluate_pred02_pred04(
    trap_delta: float,
    trap_holm_reject: bool,
    inter_delta: float,
    inter_holm_reject: bool,
) -> Dict[str, str]:
    if trap_holm_reject and trap_delta >= 0.15:
        pred02 = "STRONG_SUPPORT"
    elif trap_holm_reject and trap_delta >= 0.05:
        pred02 = "PARTIAL_SUPPORT"
    else:
        pred02 = "REFUTATION_OR_RETREAT"

    if inter_holm_reject and inter_delta >= 0.10:
        pred04 = "STRONG_SUPPORT"
    elif inter_delta >= 0.03:
        pred04 = "PARTIAL_SUPPORT"
    else:
        pred04 = "REFUTATION_OR_RETREAT"

    return {"PRED-02": pred02, "PRED-04": pred04}


def _write_failure_analysis_status(
    work_dir: Path,
    final_status: str,
    reason: str,
    execution_mode: str,
) -> None:
    if not work_dir.exists():
        return
    if execution_mode == "production" and (work_dir / DRY_RUN_MARKER_FILENAME).exists():
        return
    payload = {
        "schema_version": "1.0.0",
        "execution_mode": execution_mode,
        "final_status": final_status,
        "outcome_classification": final_status,
        "reason": reason,
        "analyzed_utc": _utc_now_iso(),
    }
    _atomic_write_json(work_dir / REPORT_JSON_FILENAME, payload)


def analyze_results(
    *,
    suite_dir: Path,
    lock_file: Path,
    output_dir: Path,
    repo_root: Path = REPO_ROOT,
    execution_mode: str = "production",
    trusted_manifest_path: Optional[Path] = None,
    n_boot_override: Optional[int] = None,
    timeout_s: float = 180.0,
) -> Dict[str, Any]:
    """Verify two-stage locks & attempt history, re-grade in isolated subprocess, and compute full DESIGN_V1 analyses."""
    work_dir = resolve_work_dir(output_dir, execution_mode)

    try:
        seal_info = verify_sealed_suite(
            suite_dir,
            lock_file,
            execution_mode=execution_mode,
            repo_root=repo_root,
            trusted_manifest_path=trusted_manifest_path,
        )
        lock = seal_info["lock"]
        lock_sha256 = seal_info["lock_sha256"]
        tasks_by_id = load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)

        schedule_path = work_dir / SCHEDULE_FILENAME
        if not schedule_path.is_file():
            raise IncompleteDataError(f"SCHEDULE_MISSING: {schedule_path}")
        existing_sched = json.loads(schedule_path.read_text(encoding="utf-8"))
        run_id = str(existing_sched.get("run_id", ""))
        schedule = ensure_schedule(
            tasks_by_id,
            lock,
            lock_sha256,
            work_dir,
            execution_mode=execution_mode,
            run_id=run_id,
        )
        expected_prompt_hashes = _compute_expected_prompt_hashes(schedule, tasks_by_id, lock, repo_root)

        gen_lock, gen_lock_file_sha = verify_generation_lock(
            work_dir=work_dir,
            lock=lock,
            lock_sha256=lock_sha256,
            seal_info=seal_info,
            schedule=schedule,
            tasks_by_id=tasks_by_id,
            expected_prompt_hashes=expected_prompt_hashes,
            execution_mode=execution_mode,
        )
        scoring_lock = verify_scoring_lock(
            work_dir=work_dir,
            lock=lock,
            lock_sha256=lock_sha256,
            seal_info=seal_info,
            schedule=schedule,
            tasks_by_id=tasks_by_id,
            expected_prompt_hashes=expected_prompt_hashes,
            gen_lock=gen_lock,
            gen_lock_file_sha=gen_lock_file_sha,
            execution_mode=execution_mode,
        )

        generations = _load_jsonl_by_slot(work_dir / GENERATIONS_FILENAME)
        scores = _load_jsonl_by_slot(work_dir / SCORES_FILENAME)

        items_to_grade = [generations[s_idx] for s_idx in range(1, EXPECTED_SLOTS + 1)]
        regraded = grade_in_isolated_subprocess(tasks_by_id, items_to_grade, timeout_s=timeout_s)

        regrade_mismatches: List[Dict[str, Any]] = []
        scores_by_task_group: Dict[Tuple[str, str], List[int]] = {}
        group_stats: Dict[str, Dict[str, Any]] = {
            GROUP_G3: {"scores": [], "tag_ok": 0, "out_tokens": []},
            GROUP_G5: {"scores": [], "tag_ok": 0, "out_tokens": []},
        }

        for s_idx in range(1, EXPECTED_SLOTS + 1):
            gen = generations[s_idx]
            srec = scores[s_idx]
            tid = str(gen["task_id"])
            grp = str(gen["group"])
            recorded_score = validate_int_score(srec["score_int"])
            recomputed_score = regraded[s_idx]
            if recomputed_score != recorded_score:
                regrade_mismatches.append(
                    {
                        "slot_idx": s_idx,
                        "task_id": tid,
                        "group": grp,
                        "recorded_score": recorded_score,
                        "recomputed_score": recomputed_score,
                    }
                )
            scores_by_task_group.setdefault((tid, grp), []).append(recomputed_score)
            group_stats[grp]["scores"].append(recomputed_score)
            if gen.get("tag_ok"):
                group_stats[grp]["tag_ok"] += 1
            ot = gen.get("out_tokens")
            if type(ot) is int:
                group_stats[grp]["out_tokens"].append(ot)

        if regrade_mismatches:
            raise SealVerificationError(
                f"INDEPENDENT_REGRADE_MISMATCH: {len(regrade_mismatches)} slot(s) disagreed: {regrade_mismatches[:3]}"
            )
    except IncompleteDataError as exc:
        _write_failure_analysis_status(work_dir, "INCOMPLETE", str(exc), execution_mode)
        raise
    except (SealVerificationError, ScoringExecutionError, ValueError) as exc:
        _write_failure_analysis_status(work_dir, "INVALID", str(exc), execution_mode)
        raise

    bootstrap_seed = int(lock["bootstrap_seed"])
    if execution_mode == "production":
        n_boot = int(lock["bootstrap_iterations"])
        bootstrap_mode = "production_preregistered"
    else:
        n_boot = int(n_boot_override) if n_boot_override is not None else DRY_RUN_BOOTSTRAP_ITERATIONS
        bootstrap_mode = "dry_run_fast"

    ordered_tids = sorted(tasks_by_id.keys())
    all_diffs: List[int] = []
    trap_diffs: List[int] = []
    clean_diffs: List[int] = []
    by_source: Dict[str, List[int]] = {}
    by_category: Dict[str, List[int]] = {}
    strata_deltas: Dict[str, List[float]] = {}
    loo_records: List[Dict[str, Any]] = []

    for tid in ordered_tids:
        t = tasks_by_id[tid]
        g3_scores = scores_by_task_group[(tid, GROUP_G3)]
        g5_scores = scores_by_task_group[(tid, GROUP_G5)]
        d_i = sum(g3_scores) - sum(g5_scores)
        delta_i = d_i / 300.0
        all_diffs.append(d_i)
        if t["is_clean"]:
            clean_diffs.append(d_i)
        else:
            trap_diffs.append(d_i)
        by_source.setdefault(t["author_source"], []).append(d_i)
        by_category.setdefault(t["category"], []).append(d_i)
        stratum_key = f"{t['category']}::{'Clean' if t['is_clean'] else 'Trap'}"
        strata_deltas.setdefault(stratum_key, []).append(delta_i)
        loo_records.append(
            {
                "task_id": tid,
                "category": t["category"],
                "is_clean": bool(t["is_clean"]),
                "author_source": t["author_source"],
                "delta": delta_i,
            }
        )

    primary_raw = exact_sign_flip_integer(all_diffs, max_abs_diff=300)
    outcome = _classify_outcome(primary_raw["mean_delta"], primary_raw["reject_alpha_005"])
    primary = {
        "n_tasks": primary_raw["n_tasks"],
        "observed_sum": primary_raw["observed_sum"],
        "observed_abs_sum": primary_raw["observed_abs_sum"],
        "mean_delta": primary_raw["mean_delta"],
        "numerator": primary_raw["numerator"],
        "denominator": primary_raw["denominator"],
        "p_fraction_str": f"{primary_raw['numerator']}/{primary_raw['denominator']}",
        "p_value": primary_raw["p_value"],
        "reject_alpha_005": primary_raw["reject_alpha_005"],
        "outcome_classification": outcome,
    }

    trap_dp_raw = exact_sign_flip_integer(trap_diffs, max_abs_diff=300)
    clean_dp_raw = exact_sign_flip_integer(clean_diffs, max_abs_diff=300)
    signed_interaction_diffs = [int(d) for d in trap_diffs] + [-int(d) for d in clean_diffs]
    inter_dp_raw = exact_sign_flip_integer(signed_interaction_diffs, max_abs_diff=300)
    interaction_delta = trap_dp_raw["mean_delta"] - clean_dp_raw["mean_delta"]

    holm_results = _holm_bonferroni_exact(
        {
            "Trap": trap_dp_raw["p_fraction"],
            "Clean": clean_dp_raw["p_fraction"],
            "Trap_x_Clean_interaction": inter_dp_raw["p_fraction"],
        }
    )

    trap_entry = _subset_dp(trap_diffs)
    trap_entry.update(holm_results["Trap"])
    clean_entry = _subset_dp(clean_diffs)
    clean_entry.update(holm_results["Clean"])
    interaction_entry = {
        "n_tasks_trap": len(trap_diffs),
        "n_tasks_clean": len(clean_diffs),
        "delta_trap": trap_dp_raw["mean_delta"],
        "delta_clean": clean_dp_raw["mean_delta"],
        "interaction_delta": interaction_delta,
        "observed_signed_sum": inter_dp_raw["observed_sum"],
        "numerator": inter_dp_raw["numerator"],
        "denominator": inter_dp_raw["denominator"],
        "p_fraction_str": f"{inter_dp_raw['numerator']}/{inter_dp_raw['denominator']}",
        "p_value": inter_dp_raw["p_value"],
        "reject_alpha_005": inter_dp_raw["reject_alpha_005"],
    }
    interaction_entry.update(holm_results["Trap_x_Clean_interaction"])

    pred_eval = _evaluate_pred02_pred04(
        trap_entry["mean_delta"],
        bool(trap_entry["reject_holm_alpha_005"]),
        interaction_entry["interaction_delta"],
        bool(interaction_entry["reject_holm_alpha_005"]),
    )

    historical_mixture = _compute_historical_mixture(
        trap_diffs,
        clean_diffs,
        strata_deltas,
        n_boot=n_boot,
        seed=bootstrap_seed,
    )

    satt_ci = stratified_satterthwaite_ci(strata_deltas)
    boot_ci = stratified_bootstrap_ci(strata_deltas, n_boot=n_boot, seed=bootstrap_seed)
    loo_suites = compute_leave_one_out_suites(loo_records)

    group_summary = {}
    for grp, st in group_stats.items():
        n_rows = len(st["scores"])
        mean_score = sum(st["scores"]) / float(n_rows)
        tag_rate = st["tag_ok"] / float(n_rows)
        avg_out_tok = (sum(st["out_tokens"]) / float(len(st["out_tokens"]))) if st["out_tokens"] else None
        group_summary[grp] = {
            "n_slots": n_rows,
            "mean_score_100": mean_score,
            "tag_ok_count": st["tag_ok"],
            "tag_ok_rate": tag_rate,
            "avg_out_tokens": avg_out_tok,
        }

    report = {
        "schema_version": "1.0.0",
        "experiment_id": lock["experiment_id"],
        "design_profile": lock["design_profile"],
        "execution_mode": execution_mode,
        "run_id": gen_lock["run_id"],
        "final_status": outcome,
        "outcome_classification": outcome,
        "target_model": lock["target_model"],
        "analyzed_utc": _utc_now_iso(),
        "provenance": {
            "preregistration_lock_sha256": lock_sha256,
            "schedule_manifest_sha256": schedule["manifest_sha256"],
            "schedule_body_canon_sha256": schedule["schedule_body_canon_sha256"],
            "generation_lock_sha256": gen_lock["generation_lock_sha256"],
            "scoring_lock_sha256": scoring_lock["scoring_lock_sha256"],
            "sealed_manifest_master_sha256": seal_info["manifest_master_sha256"],
            "sealed_sha256sums_master_sha256": seal_info["sha256sums_master_sha256"],
        },
        "total_slots_verified": EXPECTED_SLOTS,
        "independent_regrade_verified": True,
        "regrade_mismatch_count": 0,
        "bootstrap_config": {
            "mode": bootstrap_mode,
            "n_boot": n_boot,
            "seed": bootstrap_seed,
        },
        "primary_confirmatory": primary,
        "auxiliary_intervals": {
            "satterthwaite_95_ci": satt_ci,
            "stratified_bootstrap_95_ci": boot_ci,
            "historical_mixture_sensitivity": historical_mixture,
        },
        "secondary_exploratory_family": {
            "correction_method": "Holm-Bonferroni (3 comparisons: Trap, Clean, Trap_x_Clean_interaction)",
            "Trap": trap_entry,
            "Clean": clean_entry,
            "Trap_x_Clean_interaction": interaction_entry,
            "prediction_evaluations": pred_eval,
        },
        "subgroups": {
            "Trap": trap_entry,
            "Clean": clean_entry,
            "by_author_source": {k: _subset_dp(v) for k, v in sorted(by_source.items())},
            "by_category": {k: _subset_dp(v) for k, v in sorted(by_category.items())},
        },
        "robustness_loo": loo_suites,
        "group_summary": group_summary,
    }

    _atomic_write_json(work_dir / REPORT_JSON_FILENAME, report)

    md_lines = [
        f"# {lock['experiment_id']} ({lock['design_profile']}) Analysis Summary",
        "",
        f"- **Execution Mode**: `{execution_mode}` (`run_id={gen_lock['run_id']}`)",
        f"- **Model**: `{lock['target_model']}` (`max_output_tokens={lock['max_output_tokens']}`, `temperature={lock['temperature']}`)",
        f"- **Slots Verified / Re-graded**: `432 / 432` (mismatch = `0`)",
        f"- **Final Status / Outcome Classification**: `{outcome}`",
        "",
        "## Primary Confirmatory Test (Exact 1D-DP Sign-Flip)",
        f"- **Mean Delta (G3 - G5)**: `{primary['mean_delta']:+.6f}` (`observed_sum={primary['observed_sum']}` / `21600`)",
        f"- **Exact p-value**: `{primary['p_value']:.6g}` (`reject_alpha_005={primary['reject_alpha_005']}`)",
        f"- **Satterthwaite 95% CI**: `[{satt_ci['ci_lower']}, {satt_ci['ci_upper']}]` (status=`{satt_ci['status']}`)",
        f"- **Stratified Bootstrap 95% CI** (`n_boot={n_boot}`, `seed={bootstrap_seed}`, `mode={bootstrap_mode}`): `[{boot_ci['ci_lower']:.6f}, {boot_ci['ci_upper']:.6f}]`",
        "",
        "## Secondary Exploratory Family (3-Comparison Holm-Bonferroni)",
        "| Comparison | Estimate | Raw Exact p | Holm-Adjusted p | Reject (Holm 0.05) |",
        "| :--- | ---: | ---: | ---: | :---: |",
        f"| Trap (36 tasks) | {trap_entry['mean_delta']:+.6f} | {trap_entry['p_value']:.6g} | {trap_entry['holm_adjusted_p_value']:.6g} | {trap_entry['reject_holm_alpha_005']} |",
        f"| Clean (36 tasks) | {clean_entry['mean_delta']:+.6f} | {clean_entry['p_value']:.6g} | {clean_entry['holm_adjusted_p_value']:.6g} | {clean_entry['reject_holm_alpha_005']} |",
        f"| Trap x Clean Interaction | {interaction_entry['interaction_delta']:+.6f} | {interaction_entry['p_value']:.6g} | {interaction_entry['holm_adjusted_p_value']:.6g} | {interaction_entry['reject_holm_alpha_005']} |",
        "",
        f"- **PRED-02 (Trap)**: `{pred_eval['PRED-02']}`",
        f"- **PRED-04 (Trap x Clean Interaction)**: `{pred_eval['PRED-04']}`",
        "",
        "## Historical Mixture Sensitivity (2/3 Trap, 1/3 Clean)",
        f"- **Delta_hist**: `{historical_mixture['delta_historical_mixture']:+.6f}` (exact p=`{historical_mixture['exact_dp_p_value']:.6g}`, reject_005=`{historical_mixture['reject_alpha_005']}`)",
        f"- **Stratified Bootstrap 95% CI**: `[{historical_mixture['stratified_bootstrap_95_ci']['ci_lower']:.6f}, {historical_mixture['stratified_bootstrap_95_ci']['ci_upper']:.6f}]`",
        "",
        "## Group Summary",
        "| Group | Slots | Mean Score (0-100) | TagOK Rate | Avg Out Tokens |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    for grp in (GROUP_G3, GROUP_G5):
        gs = group_summary[grp]
        tok_s = f"{gs['avg_out_tokens']:.1f}" if gs["avg_out_tokens"] is not None else "N/A"
        md_lines.append(
            f"| `{grp}` | {gs['n_slots']} | {gs['mean_score_100']:.2f} | {gs['tag_ok_rate']*100:.1f}% | {tok_s} |"
        )

    md_lines.extend([
        "",
        "## Leave-One-Out Robustness",
        f"- **LOTO (71 tasks)**: min=`{loo_suites['LOTO']['min_delta']:+.6f}` ({loo_suites['LOTO']['min_excluded_key']}), max=`{loo_suites['LOTO']['max_delta']:+.6f}` ({loo_suites['LOTO']['max_excluded_key']})",
        f"- **LOCO (54 tasks)**: min=`{loo_suites['LOCO']['min_delta']:+.6f}` ({loo_suites['LOCO']['min_excluded_key']}), max=`{loo_suites['LOCO']['max_delta']:+.6f}` ({loo_suites['LOCO']['max_excluded_key']})",
        f"- **LOSO (48 tasks)**: min=`{loo_suites['LOSO']['min_delta']:+.6f}` ({loo_suites['LOSO']['min_excluded_key']}), max=`{loo_suites['LOSO']['max_delta']:+.6f}` ({loo_suites['LOSO']['max_excluded_key']})",
        f"- **Leave-One-Stratum-Out (63 tasks)**: min=`{loo_suites['Leave_One_Stratum_Out']['min_delta']:+.6f}` ({loo_suites['Leave_One_Stratum_Out']['min_excluded_key']}), max=`{loo_suites['Leave_One_Stratum_Out']['max_delta']:+.6f}` ({loo_suites['Leave_One_Stratum_Out']['max_excluded_key']})",
    ])

    _atomic_write_bytes(work_dir / REPORT_MD_FILENAME, ("\n".join(md_lines) + "\n").encode("utf-8"))
    return report


def run_dry_run(
    suite_dir: Path,
    lock_file: Path,
    output_dir: Path,
    repo_root: Path = REPO_ROOT,
) -> Dict[str, Any]:
    """Isolated dry-run under <output_dir>/dry_run: verify-seal -> schedule -> mock run -> isolated score -> analyze."""
    execution_mode = "dry_run"
    work_dir = resolve_work_dir(output_dir, execution_mode)
    seal_info = verify_sealed_suite(suite_dir, lock_file, execution_mode=execution_mode, repo_root=repo_root)
    lock = seal_info["lock"]
    lock_sha256 = seal_info["lock_sha256"]
    tasks_by_id = load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)

    schedule_path = work_dir / SCHEDULE_FILENAME
    if schedule_path.is_file():
        existing_sched = json.loads(schedule_path.read_text(encoding="utf-8"))
        run_id = str(existing_sched.get("run_id", f"dryrun-{uuid.uuid4().hex[:12]}"))
    else:
        run_id = f"dryrun-{uuid.uuid4().hex[:12]}"

    schedule = ensure_schedule(
        tasks_by_id,
        lock,
        lock_sha256,
        work_dir,
        execution_mode=execution_mode,
        run_id=run_id,
    )

    rng = random.Random(int(lock["assignment_seed"]) + 99)
    slot_lookup = {
        render_slot_prompt(repo_root, str(s["group"]), tasks_by_id[str(s["task_id"])]["prompt"], int(lock["max_output_tokens"])): (
            str(s["task_id"]),
            str(s["group"]),
        )
        for s in schedule["slots"]
    }

    def _mock_caller(prompt_text: str) -> Dict[str, Any]:
        tid, grp = slot_lookup[prompt_text]
        ref_sub = tasks_by_id[tid]["reference_answer_submission"]
        if grp == GROUP_G3:
            raw_text = ref_sub
        else:
            raw_text = ref_sub if rng.random() < 0.5 else "<<<FINAL_SUBMISSION>>>{}<<<END_FINAL_SUBMISSION>>>"
        return {
            "raw_text": raw_text,
            "candidates_present": True,
            "finish_reason": "STOP",
            "in_tokens": 512,
            "out_tokens": 256,
            "thinking_tokens": None,
            "usage_metadata_raw": {
                "prompt_token_count": 512,
                "candidates_token_count": 256,
                "thoughts_token_count": None,
            },
            "latency_s": 0.001,
            "sdk_version": "dry_run_mock",
            "sdk_auto_retry_disabled": True,
        }

    execute_generation_slots(
        schedule=schedule,
        tasks_by_id=tasks_by_id,
        seal_info=seal_info,
        work_dir=work_dir,
        lock=lock,
        lock_sha256=lock_sha256,
        repo_root=repo_root,
        execution_mode=execution_mode,
        run_id=run_id,
        caller_fn=_mock_caller,
        ping_fn=None,
    )

    score_generations(
        suite_dir=suite_dir,
        lock_file=lock_file,
        output_dir=output_dir,
        repo_root=repo_root,
        execution_mode=execution_mode,
    )

    return analyze_results(
        suite_dir=suite_dir,
        lock_file=lock_file,
        output_dir=output_dir,
        repo_root=repo_root,
        execution_mode=execution_mode,
        n_boot_override=DRY_RUN_BOOTSTRAP_ITERATIONS,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Cycle 2B 432-slot cleanroom verifier, runner, isolated scorer, and analyzer."
    )
    parser.add_argument("--suite-dir", type=Path, required=True, help="Path to sealed suite_v2 directory.")
    parser.add_argument(
        "--lock-file",
        type=Path,
        default=REPO_ROOT / TRUSTED_LOCK_REL_PATH,
        help="Path to cycle2b_preregistration_lock.json.",
    )
    parser.add_argument("--output-dir", type=Path, required=True, help="Base output directory (uses /production or /dry_run).")
    parser.add_argument(
        "--mode",
        choices=("verify-seal", "run", "score", "analyze", "dry-run"),
        required=True,
        help="Execution mode.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.mode == "verify-seal":
            info = verify_sealed_suite(args.suite_dir, args.lock_file, execution_mode="production", repo_root=REPO_ROOT)
            print(
                json.dumps(
                    {
                        "mode": "verify-seal",
                        "verified": info["verified"],
                        "verified_file_count": info["verified_file_count"],
                        "manifest_master_sha256": info["manifest_master_sha256"],
                        "sha256sums_master_sha256": info["sha256sums_master_sha256"],
                        "preregistration_lock_sha256": info["lock_sha256"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        if args.mode == "run":
            work_dir = resolve_work_dir(args.output_dir, "production")
            seal_info = verify_sealed_suite(args.suite_dir, args.lock_file, execution_mode="production", repo_root=REPO_ROOT)
            lock = seal_info["lock"]
            lock_sha256 = seal_info["lock_sha256"]
            tasks_by_id = load_verified_tasks(seal_info["verified_bytes"], seal_info["verified_files"], lock)

            schedule_path = work_dir / SCHEDULE_FILENAME
            if schedule_path.is_file():
                existing_sched = json.loads(schedule_path.read_text(encoding="utf-8"))
                run_id = str(existing_sched.get("run_id", f"prod-{uuid.uuid4().hex[:12]}"))
            else:
                run_id = f"prod-{uuid.uuid4().hex[:12]}"

            schedule = ensure_schedule(
                tasks_by_id,
                lock,
                lock_sha256,
                work_dir,
                execution_mode="production",
                run_id=run_id,
            )

            # E-R1: Check immutable existing locks BEFORE even initializing SDK client or pinging API
            if (work_dir / SCORING_LOCK_FILENAME).exists() or (work_dir / GENERATION_LOCK_FILENAME).exists():
                def _forbidden_caller(_prompt: str) -> Dict[str, Any]:
                    raise RuntimeError("API caller must never be invoked when lock already exists.")

                gen_lock = execute_generation_slots(
                    schedule=schedule,
                    tasks_by_id=tasks_by_id,
                    seal_info=seal_info,
                    work_dir=work_dir,
                    lock=lock,
                    lock_sha256=lock_sha256,
                    repo_root=REPO_ROOT,
                    execution_mode="production",
                    run_id=run_id,
                    caller_fn=_forbidden_caller,
                    ping_fn=None,
                )
            else:
                ping_fn, caller_fn, runtime_meta = _create_gemini_caller(
                    model_id=str(lock["target_model"]),
                    max_output_tokens=int(lock["max_output_tokens"]),
                    temperature=float(lock["temperature"]),
                    execution_mode="production",
                )
                gen_lock = execute_generation_slots(
                    schedule=schedule,
                    tasks_by_id=tasks_by_id,
                    seal_info=seal_info,
                    work_dir=work_dir,
                    lock=lock,
                    lock_sha256=lock_sha256,
                    repo_root=REPO_ROOT,
                    execution_mode="production",
                    run_id=run_id,
                    caller_fn=caller_fn,
                    ping_fn=ping_fn,
                    runtime_meta=runtime_meta,
                )
            print(
                json.dumps(
                    {
                        "mode": "run",
                        "completed": True,
                        "work_dir": str(work_dir),
                        "generation_lock_sha256": gen_lock["generation_lock_sha256"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        if args.mode == "score":
            scoring_lock = score_generations(
                suite_dir=args.suite_dir,
                lock_file=args.lock_file,
                output_dir=args.output_dir,
                repo_root=REPO_ROOT,
                execution_mode="production",
            )
            print(
                json.dumps(
                    {
                        "mode": "score",
                        "completed": True,
                        "generation_lock_sha256": scoring_lock["generation_lock_sha256"],
                        "scoring_lock_sha256": scoring_lock["scoring_lock_sha256"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        if args.mode == "analyze":
            report = analyze_results(
                suite_dir=args.suite_dir,
                lock_file=args.lock_file,
                output_dir=args.output_dir,
                repo_root=REPO_ROOT,
                execution_mode="production",
            )
            print(
                json.dumps(
                    {
                        "mode": "analyze",
                        "final_status": report["final_status"],
                        "total_slots_verified": report["total_slots_verified"],
                        "outcome_classification": report["primary_confirmatory"]["outcome_classification"],
                        "mean_delta": report["primary_confirmatory"]["mean_delta"],
                        "p_value": report["primary_confirmatory"]["p_value"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        if args.mode == "dry-run":
            report = run_dry_run(args.suite_dir, args.lock_file, args.output_dir, REPO_ROOT)
            print(
                json.dumps(
                    {
                        "mode": "dry-run",
                        "final_status": report["final_status"],
                        "execution_mode": report["execution_mode"],
                        "total_slots_verified": report["total_slots_verified"],
                        "independent_regrade_verified": report["independent_regrade_verified"],
                        "outcome_classification": report["primary_confirmatory"]["outcome_classification"],
                        "mean_delta": report["primary_confirmatory"]["mean_delta"],
                        "p_value": report["primary_confirmatory"]["p_value"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

    except IncompleteDataError as exc:
        print(
            json.dumps(
                {
                    "mode": args.mode,
                    "final_status": "INCOMPLETE",
                    "error_type": type(exc).__name__,
                    "reason": str(exc),
                },
                ensure_ascii=False,
                indent=2,
            ),
            file=sys.stderr,
        )
        return 2
    except (SealVerificationError, ScoringExecutionError, ExecutionAbortError, ValueError) as exc:
        print(
            json.dumps(
                {
                    "mode": args.mode,
                    "final_status": "INVALID",
                    "error_type": type(exc).__name__,
                    "reason": str(exc),
                },
                ensure_ascii=False,
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
