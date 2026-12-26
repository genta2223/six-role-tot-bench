#!/usr/bin/env python3
"""Production 432-slot runner, verifier, and analyzer for CYCLE_2B_INDEPENDENT_HOLDOUT (DESIGN_V1).

Modes:
- verify-seal : Verify sealed suite master SHA-256 hashes and all 144 task/grader files against lock file.
- run         : Verify seal, lock/resume 432-slot schedule, ping API once, execute remaining slots safely.
- analyze     : Verify seal & 432-slot completeness, independently re-grade all 432 raw responses with
                sealed graders, run exact DP randomization test + subgroup & LOO analyses, and write
                cycle2b_analysis_report.json and cycle2b_analysis_summary.md.
- dry-run     : End-to-end verification without any API calls (verify-seal -> schedule -> mock run -> analyze).

Scientific Guards:
- AST assert == 0
- Zero missing-value imputation; thinking_tokens=None preserved as null; raw SDK token counts never clipped
- API failures after max retries abort cleanly without recording 0-score pollution rows
- Byte-verified grader loading (reads .py bytes once, verifies SHA-256, compiles & execs verified bytes)
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import sys
import time
import types
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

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
    compute_file_sha256,
    extract_final_submission,
    validate_int_score,
)
from src.prompt_builder import build_g3_and_g5, verify_g3_g5_parity


SEALED_MANIFEST_NAME = "suite_v2_sealed_manifest.json"
SEALED_SHA256SUMS_NAME = "suite_v2_SHA256SUMS.txt"
SCHEDULE_FILENAME = "cycle2b_schedule_432.json"
RESULTS_FILENAME = "results_432_cycle2b_gemini-3_5-flash-lite.jsonl"
REPORT_JSON_FILENAME = "cycle2b_analysis_report.json"
REPORT_MD_FILENAME = "cycle2b_analysis_summary.md"

EXPECTED_TASK_COUNT = 72
EXPECTED_SEALED_FILES = 144
EXPECTED_SLOTS = 432
MAX_RETRIES = 3

AUTHOR_SOURCE_MAP: Dict[str, str] = {
    "source_a": "Source A",
    "source_b": "Source B",
    "source_c": "Source C",
    "Source A": "Source A",
    "Source B": "Source B",
    "Source C": "Source C",
}


class SealVerificationError(RuntimeError):
    """Raised when sealed suite integrity verification fails."""


class ExecutionAbortError(RuntimeError):
    """Raised when API execution fails after max retries (prevents 0-point data pollution)."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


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


def load_lock_file(lock_file: Path) -> Dict[str, Any]:
    if not lock_file.is_file():
        raise SealVerificationError(f"Lock file not found: {lock_file}")
    lock = json.loads(lock_file.read_text(encoding="utf-8"))
    ref = lock.get("sealed_suite_reference")
    if not isinstance(ref, Mapping):
        raise SealVerificationError("Lock file missing 'sealed_suite_reference'.")
    for key in ("manifest_master_sha256", "sha256sums_master_sha256"):
        val = ref.get(key)
        if not isinstance(val, str) or len(val) != 64:
            raise SealVerificationError(f"Lock file invalid '{key}': {val!r}")
    return lock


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
        if len(digest) != 64:
            raise SealVerificationError(f"Invalid SHA-256 digest on line {line_no}: {digest!r}")
        if rel_path in entries:
            raise SealVerificationError(f"Duplicate path in SHA256SUMS: {rel_path}")
        entries[rel_path] = digest
    return entries


def _extract_manifest_file_hashes(manifest_obj: Mapping[str, Any]) -> Dict[str, str]:
    """Extract {rel_posix_path: sha256} from suite_v2_sealed_manifest.json supporting dict/list layouts."""
    out: Dict[str, str] = {}
    files_field = manifest_obj.get("files")
    if isinstance(files_field, Mapping):
        for rel_p, meta in files_field.items():
            norm = str(rel_p).replace("\\", "/")
            if isinstance(meta, Mapping) and isinstance(meta.get("sha256"), str):
                out[norm] = meta["sha256"].lower()
            elif isinstance(meta, str):
                out[norm] = meta.lower()
    elif isinstance(files_field, list):
        for item in files_field:
            if not isinstance(item, Mapping):
                continue
            rel_p = item.get("path") or item.get("rel_path")
            digest = item.get("sha256")
            if isinstance(rel_p, str) and isinstance(digest, str):
                out[rel_p.replace("\\", "/")] = digest.lower()

    if not out and isinstance(manifest_obj.get("tasks"), list):
        for item in manifest_obj["tasks"]:
            if not isinstance(item, Mapping):
                continue
            for p_key, h_key in (("json_path", "json_sha256"), ("grader_path", "grader_sha256")):
                rp = item.get(p_key)
                dg = item.get(h_key)
                if isinstance(rp, str) and isinstance(dg, str):
                    out[rp.replace("\\", "/")] = dg.lower()
    return out


def verify_sealed_suite(suite_dir: Path, lock_file: Path) -> Dict[str, Any]:
    """Verify master SHA-256 hashes and every sealed task/grader file (144 files) byte-for-byte."""
    suite_root = suite_dir.resolve()
    lock = load_lock_file(lock_file)
    ref = lock["sealed_suite_reference"]

    manifest_path = suite_root / SEALED_MANIFEST_NAME
    sums_path = suite_root / SEALED_SHA256SUMS_NAME
    if not manifest_path.is_file():
        raise SealVerificationError(f"Missing sealed manifest: {manifest_path}")
    if not sums_path.is_file():
        raise SealVerificationError(f"Missing sealed SHA256SUMS: {sums_path}")

    actual_manifest_sha = compute_file_sha256(manifest_path)
    expected_manifest_sha = ref["manifest_master_sha256"].lower()
    if actual_manifest_sha != expected_manifest_sha:
        raise SealVerificationError(
            f"SEALED_MANIFEST_SHA256_MISMATCH: expected={expected_manifest_sha}, actual={actual_manifest_sha}"
        )

    actual_sums_sha = compute_file_sha256(sums_path)
    expected_sums_sha = ref["sha256sums_master_sha256"].lower()
    if actual_sums_sha != expected_sums_sha:
        raise SealVerificationError(
            f"SEALED_SHA256SUMS_MISMATCH: expected={expected_sums_sha}, actual={actual_sums_sha}"
        )

    sums_entries = _parse_sha256sums(sums_path.read_text(encoding="utf-8"))
    manifest_obj = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_entries = _extract_manifest_file_hashes(manifest_obj)

    if len(sums_entries) != EXPECTED_SEALED_FILES:
        raise SealVerificationError(
            f"Expected {EXPECTED_SEALED_FILES} entries in {SEALED_SHA256SUMS_NAME}, got {len(sums_entries)}."
        )
    if manifest_entries and manifest_entries != sums_entries:
        raise SealVerificationError(
            "Bidirectional mismatch between suite_v2_sealed_manifest.json and suite_v2_SHA256SUMS.txt."
        )

    verified_files: Dict[str, str] = {}
    for rel_path, expected_sha in sorted(sums_entries.items()):
        target = (suite_root / rel_path).resolve()
        try:
            target.relative_to(suite_root)
        except ValueError as exc:
            raise SealVerificationError(f"Path escapes suite_dir: {rel_path}") from exc
        if not target.is_file():
            raise SealVerificationError(f"SEALED_FILE_MISSING: {rel_path}")
        actual_sha = compute_file_sha256(target)
        if actual_sha != expected_sha:
            raise SealVerificationError(
                f"SEALED_FILE_HASH_MISMATCH ({rel_path}): expected={expected_sha}, actual={actual_sha}"
            )
        verified_files[rel_path] = actual_sha

    return {
        "verified": True,
        "suite_dir": str(suite_root),
        "manifest_master_sha256": actual_manifest_sha,
        "sha256sums_master_sha256": actual_sums_sha,
        "verified_file_count": len(verified_files),
        "verified_files": verified_files,
        "lock": lock,
    }


def load_verified_tasks(suite_dir: Path, verified_files: Mapping[str, str]) -> Dict[str, Dict[str, Any]]:
    """Load all 72 verified tasks and associate each with its verified grader path and SHA-256."""
    suite_root = suite_dir.resolve()
    json_rels = sorted(p for p in verified_files if p.endswith(".json"))
    if len(json_rels) != EXPECTED_TASK_COUNT:
        raise SealVerificationError(
            f"Expected {EXPECTED_TASK_COUNT} task JSON files in sealed suite, got {len(json_rels)}."
        )

    tasks_by_id: Dict[str, Dict[str, Any]] = {}
    for j_rel in json_rels:
        jp = suite_root / j_rel
        data = json.loads(jp.read_text(encoding="utf-8"))
        tid = data["task_id"]
        grader_rel = f"{Path(j_rel).parent.as_posix()}/grade_{tid}.py"
        if grader_rel not in verified_files:
            raise SealVerificationError(f"Verified grader missing for task {tid}: {grader_rel}")

        raw_src = data.get("author_source")
        if raw_src not in AUTHOR_SOURCE_MAP:
            raise SealVerificationError(f"Task {tid} has unrecognized author_source: {raw_src!r}")
        norm_src = AUTHOR_SOURCE_MAP[raw_src]
        is_clean = data.get("is_clean_control")
        if not isinstance(is_clean, bool):
            is_clean = data.get("is_clean")
        if not isinstance(is_clean, bool):
            raise SealVerificationError(f"Task {tid} missing boolean is_clean_control/is_clean.")

        tasks_by_id[tid] = {
            "task_id": tid,
            "source_family_id": data["source_family_id"],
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
            "grader_path": suite_root / grader_rel,
            "grader_sha256": verified_files[grader_rel],
        }

    if len(tasks_by_id) != EXPECTED_TASK_COUNT:
        raise SealVerificationError(f"Duplicate task_id detected: expected {EXPECTED_TASK_COUNT}, got {len(tasks_by_id)}.")
    return tasks_by_id


def load_verified_grader_fn(grader_path: Path, expected_sha256: str) -> Callable[[str], int]:
    """Read grader source bytes once, verify SHA-256, compile and exec verified bytes directly."""
    source_bytes = grader_path.read_bytes()
    actual_sha = hashlib.sha256(source_bytes).hexdigest()
    if actual_sha != expected_sha256.lower():
        raise SealVerificationError(
            f"GRADER_HASH_MISMATCH ({grader_path.name}): expected={expected_sha256}, actual={actual_sha}"
        )
    mod = types.ModuleType(f"verified_grader_{grader_path.stem}")
    mod.__file__ = str(grader_path)
    code_obj = compile(source_bytes, str(grader_path), "exec", dont_inherit=True)
    exec(code_obj, mod.__dict__)
    fn = getattr(mod, "grade", None)
    if not callable(fn):
        raise SealVerificationError(f"Verified grader {grader_path.name} missing callable grade(response_text).")
    return fn


def ensure_schedule(
    tasks_by_id: Mapping[str, Mapping[str, Any]],
    lock: Mapping[str, Any],
    output_dir: Path,
) -> Dict[str, Any]:
    """Generate 432-slot deterministic schedule or verify & reuse existing schedule file."""
    coin_seed, block_seed = _derive_seeds(int(lock["assignment_seed"]))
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
        coin_seed=coin_seed,
        block_seed=block_seed,
        backend="gemini",
        model_id=str(lock["target_model"]),
        max_output_tokens=int(lock["max_output_tokens"]),
        temperature=float(lock["temperature"]),
        max_attempts=MAX_RETRIES,
        experiment_id=str(lock["experiment_id"]),
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    schedule_path = output_dir / SCHEDULE_FILENAME
    if schedule_path.is_file():
        existing = json.loads(schedule_path.read_text(encoding="utf-8"))
        if existing.get("manifest_sha256") != expected_manifest["manifest_sha256"]:
            raise SealVerificationError(
                f"SCHEDULE_HASH_MISMATCH: existing={existing.get('manifest_sha256')}, "
                f"expected={expected_manifest['manifest_sha256']}"
            )
        return existing

    schedule_path.write_bytes((json.dumps(expected_manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return expected_manifest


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
    rendered = (
        template.replace("{{TURN1_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN2_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN3_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN4_TOKEN_TARGET}}", turn_budget)
        .replace("{{TASK_PROMPT}}", task_prompt)
    )
    return rendered


def _load_existing_results(results_path: Path) -> Dict[int, Dict[str, Any]]:
    completed: Dict[int, Dict[str, Any]] = {}
    if not results_path.is_file():
        return completed
    for line_no, raw_line in enumerate(results_path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        rec = json.loads(line)
        s_idx = rec.get("slot_idx")
        if type(s_idx) is not int:
            raise ValueError(f"Invalid slot_idx at {results_path} line {line_no}: {s_idx!r}")
        if s_idx in completed:
            raise ValueError(f"Duplicate slot_idx={s_idx} in {results_path} at line {line_no}.")
        completed[s_idx] = rec
    return completed


def _is_retryable_api_error(exc: BaseException) -> bool:
    msg = f"{type(exc).__name__}: {exc}".lower()
    retry_tokens = (
        "429",
        "500",
        "502",
        "503",
        "504",
        "resource_exhausted",
        "unavailable",
        "rate limit",
        "timeout",
        "timed out",
        "deadline",
        "connection",
    )
    return any(tok in msg for tok in retry_tokens)


def _create_gemini_caller(model_id: str, max_output_tokens: int, temperature: float) -> Tuple[Callable[[], None], Callable[[str], Dict[str, Any]]]:
    """Build real google-genai ping and call functions (imported lazily only in --mode run)."""
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise ExecutionAbortError("GEMINI_API_KEY (or GOOGLE_API_KEY) environment variable is not set.")
    try:
        from google import genai
        from google.genai import types as genai_types
    except ImportError as exc:
        raise ExecutionAbortError("google-genai package is required for --mode run.") from exc

    client = genai.Client(api_key=api_key)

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
        if raw_text is None:
            raw_text = ""
        usage = getattr(resp, "usage_metadata", None)
        in_tokens = getattr(usage, "prompt_token_count", None) if usage is not None else None
        out_tokens = getattr(usage, "candidates_token_count", None) if usage is not None else None
        thinking_tokens = getattr(usage, "thoughts_token_count", None) if usage is not None else None
        finish_reason = None
        cands = getattr(resp, "candidates", None)
        if cands and len(cands) > 0:
            fr = getattr(cands[0], "finish_reason", None)
            finish_reason = str(fr) if fr is not None else None
        return {
            "raw_text": raw_text,
            "finish_reason": finish_reason,
            "in_tokens": in_tokens,
            "out_tokens": out_tokens,
            "thinking_tokens": thinking_tokens,
            "latency_s": latency_s,
        }

    return _ping, _call


def execute_slots(
    schedule: Mapping[str, Any],
    tasks_by_id: Mapping[str, Mapping[str, Any]],
    output_dir: Path,
    lock: Mapping[str, Any],
    repo_root: Path,
    caller_fn: Callable[[str], Dict[str, Any]],
    ping_fn: Optional[Callable[[], None]] = None,
    max_retries: int = MAX_RETRIES,
    backoff_base_s: float = 2.0,
) -> Path:
    """Execute all uncompleted slots with ping, resume, retry/abort safety, and per-slot flush."""
    parity = verify_g3_g5_parity(repo_root)
    if not parity.get("passed"):
        raise SealVerificationError(f"G3/G5 prompt parity check failed: {parity}")

    results_path = output_dir / RESULTS_FILENAME
    completed = _load_existing_results(results_path)
    slots: List[Dict[str, Any]] = list(schedule["slots"])
    remaining = [s for s in slots if int(s["slot_idx"]) not in completed]

    if remaining and ping_fn is not None:
        ping_fn()

    # Pre-load verified graders once (byte-verified against sealed SHA-256)
    graders: Dict[str, Callable[[str], int]] = {
        tid: load_verified_grader_fn(t["grader_path"], t["grader_sha256"])
        for tid, t in tasks_by_id.items()
    }

    model_id = str(lock["target_model"])
    max_output_tokens = int(lock["max_output_tokens"])
    temperature = float(lock["temperature"])

    with results_path.open("a", encoding="utf-8", newline="\n") as fh:
        for slot in remaining:
            slot_idx = int(slot["slot_idx"])
            tid = str(slot["task_id"])
            group = str(slot["group"])
            task = tasks_by_id[tid]
            full_prompt = render_slot_prompt(repo_root, group, task["prompt"], max_output_tokens)

            api_res: Optional[Dict[str, Any]] = None
            attempts = 0
            last_err: Optional[BaseException] = None
            for attempt in range(1, max_retries + 1):
                attempts = attempt
                try:
                    api_res = caller_fn(full_prompt)
                    break
                except Exception as exc:
                    last_err = exc
                    if attempt < max_retries and _is_retryable_api_error(exc):
                        time.sleep(backoff_base_s * (2 ** (attempt - 1)))
                        continue
                    raise ExecutionAbortError(
                        f"Slot {slot_idx} ({tid}, {group}, rep={slot['rep']}) failed after "
                        f"{attempts} attempt(s) without recording 0-score row: {type(exc).__name__}: {exc}"
                    ) from exc

            if api_res is None:
                raise ExecutionAbortError(
                    f"Slot {slot_idx} ({tid}, {group}) returned no response after {attempts} attempts: {last_err}"
                )

            raw_text = str(api_res.get("raw_text", ""))
            extracted, tag_ok, _ = extract_final_submission(raw_text)
            score_int = validate_int_score(graders[tid](raw_text))

            record = {
                "slot_idx": slot_idx,
                "block_id": int(slot["block_idx"]),
                "task_id": tid,
                "author_source": task["author_source"],
                "category": task["category"],
                "is_clean_control": bool(task["is_clean_control"]),
                "group": group,
                "rep": int(slot["rep"]),
                "raw_text": raw_text,
                "extracted_submission": extracted,
                "tag_ok": bool(tag_ok),
                "score_int": score_int,
                "finish_reason": api_res.get("finish_reason"),
                "in_tokens": api_res.get("in_tokens"),
                "out_tokens": api_res.get("out_tokens"),
                "thinking_tokens": api_res.get("thinking_tokens"),
                "latency_s": api_res.get("latency_s"),
                "n_attempts": attempts,
                "model": model_id,
                "max_output_tokens": max_output_tokens,
                "temperature": temperature,
                "timestamp_utc": _utc_now_iso(),
            }
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    return results_path


def _classify_outcome(mean_delta: float, reject_alpha_005: bool) -> str:
    if reject_alpha_005 and mean_delta >= 0.15:
        return "STRONG_REPLICATION"
    if reject_alpha_005 and mean_delta > 0.0:
        return "POSITIVE_REPLICATION"
    if reject_alpha_005 and mean_delta < 0.0:
        return "DIRECTIONAL_REFUTATION"
    if mean_delta > 0.0:
        return "INCONCLUSIVE_POSITIVE"
    if mean_delta < 0.0:
        return "INCONCLUSIVE_NEGATIVE"
    return "INCONCLUSIVE_NULL"


def _subset_dp(diffs: Sequence[int]) -> Dict[str, Any]:
    res = exact_sign_flip_integer(diffs, max_abs_diff=300)
    return {
        "n_tasks": res["n_tasks"],
        "observed_sum": res["observed_sum"],
        "mean_delta": res["mean_delta"],
        "numerator": res["numerator"],
        "denominator": res["denominator"],
        "p_value": res["p_value"],
        "reject_alpha_005": res["reject_alpha_005"],
    }


def analyze_results(
    suite_dir: Path,
    lock_file: Path,
    output_dir: Path,
    n_boot: int = 10000,
) -> Dict[str, Any]:
    """Independently verify seal, re-grade all 432 raw responses, and run exact DP & subgroup analyses."""
    seal_info = verify_sealed_suite(suite_dir, lock_file)
    tasks_by_id = load_verified_tasks(suite_dir, seal_info["verified_files"])
    lock = seal_info["lock"]

    results_path = output_dir / RESULTS_FILENAME
    completed = _load_existing_results(results_path)
    if len(completed) != EXPECTED_SLOTS:
        raise ValueError(
            f"INCOMPLETE_CONFIRMATORY_DATA: expected {EXPECTED_SLOTS} slots, found {len(completed)}."
        )

    # Load verified graders and independently re-grade every single raw_text
    graders = {
        tid: load_verified_grader_fn(t["grader_path"], t["grader_sha256"])
        for tid, t in tasks_by_id.items()
    }

    regrade_mismatches: List[Dict[str, Any]] = []
    scores_by_task_group: Dict[Tuple[str, str], List[int]] = {}
    group_stats: Dict[str, Dict[str, Any]] = {
        GROUP_G3: {"scores": [], "tag_ok": 0, "out_tokens": []},
        GROUP_G5: {"scores": [], "tag_ok": 0, "out_tokens": []},
    }

    for slot_idx in range(1, EXPECTED_SLOTS + 1):
        if slot_idx not in completed:
            raise ValueError(f"INCOMPLETE_CONFIRMATORY_DATA: missing slot_idx={slot_idx}.")
        rec = completed[slot_idx]
        tid = str(rec["task_id"])
        grp = str(rec["group"])
        raw_text = str(rec["raw_text"])
        recorded_score = validate_int_score(rec["score_int"])
        recomputed_score = validate_int_score(graders[tid](raw_text))
        if recomputed_score != recorded_score:
            regrade_mismatches.append(
                {
                    "slot_idx": slot_idx,
                    "task_id": tid,
                    "group": grp,
                    "recorded_score": recorded_score,
                    "recomputed_score": recomputed_score,
                }
            )
        scores_by_task_group.setdefault((tid, grp), []).append(recomputed_score)
        group_stats[grp]["scores"].append(recomputed_score)
        if rec.get("tag_ok"):
            group_stats[grp]["tag_ok"] += 1
        ot = rec.get("out_tokens")
        if type(ot) is int:
            group_stats[grp]["out_tokens"].append(ot)

    if regrade_mismatches:
        raise ValueError(
            f"INDEPENDENT_REGRADE_MISMATCH: {len(regrade_mismatches)} slot(s) disagreed with sealed graders: "
            f"{regrade_mismatches[:3]}"
        )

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
        g3_scores = scores_by_task_group.get((tid, GROUP_G3), [])
        g5_scores = scores_by_task_group.get((tid, GROUP_G5), [])
        if len(g3_scores) != 3 or len(g5_scores) != 3:
            raise ValueError(f"Task {tid} incomplete reps: G3={len(g3_scores)}, G5={len(g5_scores)}.")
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
        "outcome_classification": _classify_outcome(primary_raw["mean_delta"], primary_raw["reject_alpha_005"]),
    }

    satt_ci = stratified_satterthwaite_ci(strata_deltas)
    boot_ci = stratified_bootstrap_ci(strata_deltas, n_boot=n_boot, seed=int(lock["assignment_seed"]))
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
        "target_model": lock["target_model"],
        "analyzed_utc": _utc_now_iso(),
        "total_slots_verified": EXPECTED_SLOTS,
        "independent_regrade_verified": True,
        "regrade_mismatch_count": 0,
        "primary_confirmatory": primary,
        "auxiliary_intervals": {
            "satterthwaite_95_ci": satt_ci,
            "stratified_bootstrap_95_ci": boot_ci,
        },
        "subgroups": {
            "Trap": _subset_dp(trap_diffs),
            "Clean": _subset_dp(clean_diffs),
            "by_author_source": {k: _subset_dp(v) for k, v in sorted(by_source.items())},
            "by_category": {k: _subset_dp(v) for k, v in sorted(by_category.items())},
        },
        "robustness_loo": loo_suites,
        "group_summary": group_summary,
    }

    report_json_path = output_dir / REPORT_JSON_FILENAME
    report_json_path.write_bytes((json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    # Render concise Markdown summary
    md_lines = [
        f"# {lock['experiment_id']} ({lock['design_profile']}) Analysis Summary",
        "",
        f"- **Model**: `{lock['target_model']}` (`max_output_tokens={lock['max_output_tokens']}`, `temperature={lock['temperature']}`)",
        f"- **Slots Verified / Re-graded**: `432 / 432` (mismatch = `0`)",
        f"- **Outcome Classification**: `{primary['outcome_classification']}`",
        "",
        "## Primary Confirmatory Test (Exact 1D-DP Sign-Flip)",
        f"- **Mean Delta (G3 - G5)**: `{primary['mean_delta']:+.6f}` (`observed_sum={primary['observed_sum']}` / `21600`)",
        f"- **Exact p-value**: `{primary['p_value']:.6g}` (`reject_alpha_005={primary['reject_alpha_005']}`)",
        f"- **Satterthwaite 95% CI**: `[{satt_ci['ci_lower']}, {satt_ci['ci_upper']}]` (status=`{satt_ci['status']}`)",
        f"- **Stratified Bootstrap 95% CI** (`n_boot={n_boot}`): `[{boot_ci['ci_lower']:.6f}, {boot_ci['ci_upper']:.6f}]`",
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
        "## Trap / Clean Subgroups",
        "| Subset | Tasks | Mean Delta | Exact p-value | Reject (0.05) |",
        "| :--- | ---: | ---: | ---: | :---: |",
        f"| Trap | {report['subgroups']['Trap']['n_tasks']} | {report['subgroups']['Trap']['mean_delta']:+.6f} | {report['subgroups']['Trap']['p_value']:.6g} | {report['subgroups']['Trap']['reject_alpha_005']} |",
        f"| Clean | {report['subgroups']['Clean']['n_tasks']} | {report['subgroups']['Clean']['mean_delta']:+.6f} | {report['subgroups']['Clean']['p_value']:.6g} | {report['subgroups']['Clean']['reject_alpha_005']} |",
        "",
        "## Leave-One-Out Robustness",
        f"- **LOTO (71 tasks)**: min=`{loo_suites['LOTO']['min_delta']:+.6f}` ({loo_suites['LOTO']['min_excluded_key']}), max=`{loo_suites['LOTO']['max_delta']:+.6f}` ({loo_suites['LOTO']['max_excluded_key']})",
        f"- **LOCO (54 tasks)**: min=`{loo_suites['LOCO']['min_delta']:+.6f}` ({loo_suites['LOCO']['min_excluded_key']}), max=`{loo_suites['LOCO']['max_delta']:+.6f}` ({loo_suites['LOCO']['max_excluded_key']})",
        f"- **LOSO (48 tasks)**: min=`{loo_suites['LOSO']['min_delta']:+.6f}` ({loo_suites['LOSO']['min_excluded_key']}), max=`{loo_suites['LOSO']['max_delta']:+.6f}` ({loo_suites['LOSO']['max_excluded_key']})",
    ])

    report_md_path = output_dir / REPORT_MD_FILENAME
    report_md_path.write_bytes(("\n".join(md_lines) + "\n").encode("utf-8"))
    return report


def run_dry_run(suite_dir: Path, lock_file: Path, output_dir: Path, repo_root: Path) -> Dict[str, Any]:
    """Run full verify-seal -> schedule -> mock execution (no API) -> analyze pipeline."""
    seal_info = verify_sealed_suite(suite_dir, lock_file)
    tasks_by_id = load_verified_tasks(suite_dir, seal_info["verified_files"])
    lock = seal_info["lock"]
    schedule = ensure_schedule(tasks_by_id, lock, output_dir)

    # Deterministic mock caller: uses reference submission for G3 (100 pts) and empty/ref mix for G5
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
            "finish_reason": "STOP",
            "in_tokens": 512,
            "out_tokens": 256,
            "thinking_tokens": None,
            "latency_s": 0.001,
        }

    execute_slots(
        schedule=schedule,
        tasks_by_id=tasks_by_id,
        output_dir=output_dir,
        lock=lock,
        repo_root=repo_root,
        caller_fn=_mock_caller,
        ping_fn=None,
    )
    return analyze_results(suite_dir, lock_file, output_dir, n_boot=500)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Cycle 2B 432-slot cleanroom verifier, runner, and analyzer."
    )
    parser.add_argument("--suite-dir", type=Path, required=True, help="Path to sealed suite_v2 directory.")
    parser.add_argument(
        "--lock-file",
        type=Path,
        default=REPO_ROOT / "manifests" / "cycle2b_preregistration_lock.json",
        help="Path to cycle2b_preregistration_lock.json.",
    )
    parser.add_argument("--output-dir", type=Path, required=True, help="Directory for schedule, JSONL logs, and reports.")
    parser.add_argument(
        "--mode",
        choices=("verify-seal", "run", "analyze", "dry-run"),
        required=True,
        help="Execution mode.",
    )
    parser.add_argument("--n-boot", type=int, default=10000, help="Stratified bootstrap resamples for analyze mode.")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.mode == "verify-seal":
        info = verify_sealed_suite(args.suite_dir, args.lock_file)
        print(
            json.dumps(
                {
                    "mode": "verify-seal",
                    "verified": info["verified"],
                    "verified_file_count": info["verified_file_count"],
                    "manifest_master_sha256": info["manifest_master_sha256"],
                    "sha256sums_master_sha256": info["sha256sums_master_sha256"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.mode == "run":
        seal_info = verify_sealed_suite(args.suite_dir, args.lock_file)
        tasks_by_id = load_verified_tasks(args.suite_dir, seal_info["verified_files"])
        lock = seal_info["lock"]
        schedule = ensure_schedule(tasks_by_id, lock, args.output_dir)
        ping_fn, caller_fn = _create_gemini_caller(
            model_id=str(lock["target_model"]),
            max_output_tokens=int(lock["max_output_tokens"]),
            temperature=float(lock["temperature"]),
        )
        results_path = execute_slots(
            schedule=schedule,
            tasks_by_id=tasks_by_id,
            output_dir=args.output_dir,
            lock=lock,
            repo_root=REPO_ROOT,
            caller_fn=caller_fn,
            ping_fn=ping_fn,
        )
        print(json.dumps({"mode": "run", "completed": True, "results_path": str(results_path)}, ensure_ascii=False, indent=2))
        return 0

    if args.mode == "analyze":
        report = analyze_results(args.suite_dir, args.lock_file, args.output_dir, n_boot=args.n_boot)
        print(
            json.dumps(
                {
                    "mode": "analyze",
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

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
