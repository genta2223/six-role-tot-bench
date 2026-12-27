#!/usr/bin/env python3
"""Cycle 3B (120-API Budget-Matched Sampling) verifier, runner, isolated scorer, and analyzer.

Modes:
- verify-lock : Verify cycle3b_execution_lock.json, all SHA-256 hashes (manifests, prompts, 24 tasks + 24 graders),
                120-slot schedule balance (G3=24, COT_HIGH=24, COT_LOW=72), and COT_HIGH/COT_LOW prompt byte identity.
- dry-run     : Isolated end-to-end 120-slot dry-run under <output_dir>/dry_run (0 API calls):
                verify-lock -> mock 120 generations -> Generation Lock -> Stage A -> isolated subprocess scoring ->
                Scoring Lock -> Stage B analysis.
- run         : Production 120-slot generation ONLY (SDK auto-retry disabled fail-closed, strict 120 API cap,
                API failures recorded separately without 0-score conflation) -> cycle3b_generation_lock.json.
- score       : Verify Execution Lock + Generation Lock -> Stage A -> isolated subprocess scoring (python -B -I -X utf8,
                credentials stripped, byte-verified compile/exec) -> cycle3b_scoring_lock.json.
- analyze     : Verify Execution Lock + Generation Lock + Scoring Lock -> Primary (G3 - COT_LOW_CAP_3 Vote@3 on 18 non-impl),
                Key Secondary (G3 - COT_HIGH_CAP_1 on 24 tasks), Oracle@3, 3-term decomposition, recovery eta,
                and Bootstrap 95% CI (100,000 in production, 500 in dry-run).

Scientific Guards:
- AST assert == 0
- Zero missing-value imputation; API errors separated from 0-score wrong answers
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
import uuid
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

EXP3B_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = EXP3B_ROOT.parent.parent
SCRIPTS_DIR = EXP3B_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import stage_a_cycle3b


MANIFESTS_DIR = EXP3B_ROOT / "manifests"
EXECUTION_LOCK_PATH = MANIFESTS_DIR / "cycle3b_execution_lock.json"
DESIGN_LOCK_PATH = MANIFESTS_DIR / "cycle3b_design_lock.json"
SCHEDULE_PATH = MANIFESTS_DIR / "cycle3b_request_schedule.json"

ARM_G3 = "G3_STRUCTURED_1"
ARM_COT_HIGH = "COT_HIGH_CAP_1"
ARM_COT_LOW = "COT_LOW_CAP_3"
EXPECTED_SLOTS = 120

GENERATIONS_FILENAME = "cycle3b_generations_120.jsonl"
GENERATION_LOCK_FILENAME = "cycle3b_generation_lock.json"
STAGE_A_FILENAME = "cycle3b_stage_a_selections.json"
SCORES_FILENAME = "cycle3b_scores_120.jsonl"
SCORING_LOCK_FILENAME = "cycle3b_scoring_lock.json"
REPORT_JSON_FILENAME = "cycle3b_analysis_report.json"
REPORT_MD_FILENAME = "cycle3b_analysis_summary.md"
DRY_RUN_MARKER = ".dry_run_marker"

_SENSITIVE_ENV_SUBSTRINGS = (
    "API_KEY", "TOKEN", "SECRET", "CREDENTIAL", "AUTH", "PASSWORD",
    "GEMINI", "GOOGLE", "OPENAI", "ANTHROPIC", "AWS_", "AZURE_", "GCP_",
)
_SAFE_ENV_KEYS = (
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC",
    "TEMP", "TMP", "TMPDIR", "HOME", "LANG", "LC_ALL", "LOCALAPPDATA",
)

_ISOLATED_SCORER_CODE = r'''
import base64, hashlib, json, sys, types

def main():
    payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    loaded = {}
    for tid, g in payload["graders"].items():
        src_bytes = base64.b64decode(g["source_b64"].encode("ascii"))
        if hashlib.sha256(src_bytes).hexdigest() != g["expected_sha256"].lower():
            raise RuntimeError(f"GRADER_HASH_MISMATCH:{tid}")
        mod = types.ModuleType(f"iso_grader_{tid}")
        mod.__file__ = g["rel_path"]
        exec(compile(src_bytes, g["rel_path"], "exec", dont_inherit=True), mod.__dict__)
        fn = getattr(mod, "grade", None)
        if not callable(fn):
            raise RuntimeError(f"GRADER_NO_FN:{tid}")
        loaded[tid] = fn

    out = []
    for it in payload["items"]:
        score = loaded[it["task_id"]](it["raw_text"])
        if type(score) is not int or score < 0 or score > 100:
            raise RuntimeError(f"INVALID_SCORE:{it['slot_idx']}:{score!r}")
        out.append({"slot_idx": it["slot_idx"], "task_id": it["task_id"], "score_int": score})
    sys.stdout.buffer.write(json.dumps({"ok": True, "results": out}, ensure_ascii=False).encode("utf-8"))
    sys.stdout.buffer.flush()

if __name__ == "__main__":
    main()
'''


class LockVerificationError(RuntimeError):
    """Raised when Cycle 3B execution/generation/scoring lock verification fails."""


class ScoringSubprocessError(RuntimeError):
    """Raised when isolated grader subprocess fails."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _write_json_lf(path: Path, obj: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(data)
    return _sha256_bytes(data)


def _write_exclusive_json(path: Path, obj: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    try:
        fd = os.open(str(path), flags, 0o600)
    except FileExistsError as exc:
        raise LockVerificationError(f"IMMUTABLE_LOCK_EXISTS: {path}") from exc
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    return _sha256_bytes(data)


def _resolve_work_dir(output_dir: Path, execution_mode: str) -> Path:
    base = output_dir.resolve()
    if execution_mode == "production":
        if base.name == "dry_run" or (base / DRY_RUN_MARKER).exists():
            raise LockVerificationError("DRY_RUN_CONTAMINATION_DETECTED")
        w = base / "production"
        if (w / DRY_RUN_MARKER).exists():
            raise LockVerificationError("DRY_RUN_CONTAMINATION_DETECTED")
        return w
    return base / "dry_run"


def verify_execution_lock(exec_lock_path: Path = EXECUTION_LOCK_PATH) -> Dict[str, Any]:
    """Verify Cycle 3B execution lock, all file SHA-256s, prompt parity, and 120-slot schedule balance."""
    if not exec_lock_path.is_file():
        raise LockVerificationError(f"EXECUTION_LOCK_MISSING: {exec_lock_path}")
    exec_lock = json.loads(exec_lock_path.read_text(encoding="utf-8"))
    core = {k: v for k, v in exec_lock.items() if k != "execution_lock_sha256"}
    recomputed = _sha256_bytes(_canonical_json_bytes(core))
    if exec_lock.get("execution_lock_sha256") != recomputed:
        raise LockVerificationError("EXECUTION_LOCK_SELF_HASH_MISMATCH")

    # Verify all locked manifest/prompt files
    for rel_p, exp_sha in sorted(exec_lock["locked_files"].items()):
        p = REPO_ROOT / rel_p
        if not p.is_file():
            raise LockVerificationError(f"LOCKED_FILE_MISSING: {rel_p}")
        actual_sha = _sha256_bytes(p.read_bytes())
        if actual_sha != exp_sha:
            raise LockVerificationError(f"LOCKED_FILE_HASH_MISMATCH ({rel_p}): exp={exp_sha}, got={actual_sha}")

    # Verify g3_structured.md == prompts/g3_six_role_tot.md byte-for-byte
    g3_local = REPO_ROOT / "experiments/cycle3b_budget_matched_sampling/prompts/g3_structured.md"
    g3_repo = REPO_ROOT / "prompts/g3_six_role_tot.md"
    if g3_local.read_bytes() != g3_repo.read_bytes():
        raise LockVerificationError("G3_PROMPT_NOT_BYTE_IDENTICAL_TO_REPO_CANONICAL")

    # Verify all 24 task JSON + 24 grader .py files in memory
    verified_task_bytes: Dict[str, bytes] = {}
    verified_grader_bytes: Dict[str, Tuple[str, str, bytes]] = {}
    sealed_map = exec_lock["sealed_24_tasks_and_graders"]
    if len(sealed_map) != 48:
        raise LockVerificationError(f"Expected 48 sealed task/grader files, got {len(sealed_map)}.")

    for rel_p, exp_sha in sorted(sealed_map.items()):
        p = REPO_ROOT / rel_p
        if not p.is_file():
            raise LockVerificationError(f"SEALED_TASK_OR_GRADER_MISSING: {rel_p}")
        raw = p.read_bytes()
        if _sha256_bytes(raw) != exp_sha:
            raise LockVerificationError(f"SEALED_TASK_OR_GRADER_HASH_MISMATCH: {rel_p}")
        if rel_p.endswith(".json"):
            obj = json.loads(raw.decode("utf-8"))
            verified_task_bytes[str(obj["task_id"])] = raw
        elif rel_p.endswith(".py"):
            tid = Path(rel_p).stem.removeprefix("grade_")
            verified_grader_bytes[tid] = (rel_p, exp_sha, raw)

    # Verify design lock & COT_HIGH / COT_LOW prompt byte identity
    design_lock = json.loads(DESIGN_LOCK_PATH.read_text(encoding="utf-8"))
    arms = design_lock["arms"]
    if arms[ARM_COT_HIGH]["prompt_sha256"] != arms[ARM_COT_LOW]["prompt_sha256"]:
        raise LockVerificationError("COT_HIGH_AND_COT_LOW_PROMPT_SHA_MISMATCH")
    if arms[ARM_COT_HIGH]["prompt_relpath"] != arms[ARM_COT_LOW]["prompt_relpath"]:
        raise LockVerificationError("COT_HIGH_AND_COT_LOW_PROMPT_PATH_MISMATCH")

    # Verify 120-slot schedule balance & self-hash
    schedule = json.loads(SCHEDULE_PATH.read_text(encoding="utf-8"))
    sched_core = {k: v for k, v in schedule.items() if k != "schedule_sha256"}
    sched_sha = _sha256_bytes(_canonical_json_bytes(sched_core))
    if schedule.get("schedule_sha256") != sched_sha or sched_sha != exec_lock.get("schedule_sha256"):
        raise LockVerificationError("SCHEDULE_SHA256_MISMATCH")

    slots = list(schedule["slots"])
    if len(slots) != EXPECTED_SLOTS:
        raise LockVerificationError(f"Expected {EXPECTED_SLOTS} slots, got {len(slots)}.")
    seen_idx = sorted(int(s["slot_idx"]) for s in slots)
    if seen_idx != list(range(EXPECTED_SLOTS)):
        raise LockVerificationError("SLOT_IDX_NOT_0_TO_119")

    arm_counts = {
        ARM_G3: sum(1 for s in slots if s["arm"] == ARM_G3),
        ARM_COT_HIGH: sum(1 for s in slots if s["arm"] == ARM_COT_HIGH),
        ARM_COT_LOW: sum(1 for s in slots if s["arm"] == ARM_COT_LOW),
    }
    if arm_counts != {ARM_G3: 24, ARM_COT_HIGH: 24, ARM_COT_LOW: 72}:
        raise LockVerificationError(f"ARM_BALANCE_INVALID: {arm_counts}")

    seen_triples = set()
    for s in slots:
        tri = (s["task_id"], s["arm"], int(s["rep_id"]))
        if tri in seen_triples:
            raise LockVerificationError(f"DUPLICATE_SLOT_TRIPLE: {tri}")
        seen_triples.add(tri)

    tasks_by_id = {tid: json.loads(raw.decode("utf-8")) for tid, raw in verified_task_bytes.items()}
    return {
        "verified": True,
        "execution_lock": exec_lock,
        "design_lock": design_lock,
        "schedule": schedule,
        "tasks_by_id": tasks_by_id,
        "graders_by_id": verified_grader_bytes,
        "arm_counts": arm_counts,
        "cot_prompt_byte_identical": True,
    }


def _render_prompt(prompt_relpath: str, task_prompt: str, max_output_tokens: int) -> str:
    template = (REPO_ROOT / prompt_relpath).read_text(encoding="utf-8")
    turn_budget = str(max_output_tokens // 4)
    return (
        template.replace("{{TURN1_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN2_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN3_TOKEN_TARGET}}", turn_budget)
        .replace("{{TURN4_TOKEN_TARGET}}", turn_budget)
        .replace("{{TASK_PROMPT}}", task_prompt)
    )


def _create_gemini_single_attempt_caller(model_id: str, temperature: float) -> Tuple[Callable[[str, int], Dict[str, Any]], str]:
    """Fail-closed google-genai caller with SDK auto-retry disabled (attempts=1)."""
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY (or GOOGLE_API_KEY) not set.")
    from google import genai
    from google.genai import types as genai_types

    retry_cls = getattr(genai_types, "HttpRetryOptions", None)
    http_cls = getattr(genai_types, "HttpOptions", None)
    if retry_cls is None or http_cls is None:
        raise RuntimeError("SDK_AUTO_RETRY_DISABLE_UNSUPPORTED_FAIL_CLOSED")
    retry_opts = retry_cls(attempts=1)
    http_opts = http_cls(retry_options=retry_opts)
    client = genai.Client(api_key=api_key, http_options=http_opts)
    try:
        sdk_ver = importlib.metadata.version("google-genai")
    except Exception:
        sdk_ver = str(getattr(genai, "__version__", "unknown"))

    def _call(prompt_text: str, max_output_tokens: int) -> Dict[str, Any]:
        t0 = time.perf_counter()
        resp = client.models.generate_content(
            model=model_id,
            contents=prompt_text,
            config=genai_types.GenerateContentConfig(
                max_output_tokens=max_output_tokens,
                temperature=temperature,
            ),
        )
        lat = time.perf_counter() - t0
        raw_text = getattr(resp, "text", None)
        usage = getattr(resp, "usage_metadata", None)
        usage_raw = usage.model_dump() if hasattr(usage, "model_dump") else None
        in_tok = getattr(usage, "prompt_token_count", None) if usage is not None else None
        out_tok = getattr(usage, "candidates_token_count", None) if usage is not None else None
        think_tok = getattr(usage, "thoughts_token_count", None) if usage is not None else None
        cands = getattr(resp, "candidates", None)
        fr = str(getattr(cands[0], "finish_reason", None)) if cands else None
        return {
            "status": "OK",
            "raw_text": "" if raw_text is None else str(raw_text),
            "finish_reason": fr,
            "in_tokens": in_tok,
            "out_tokens": out_tok,
            "thinking_tokens": think_tok,
            "usage_metadata_raw": usage_raw,
            "latency_s": lat,
            "error_type": None,
            "error_message": None,
        }

    return _call, sdk_ver


def run_generation(
    *,
    output_dir: Path,
    execution_mode: str,
    caller_fn: Callable[[str, int, Mapping[str, Any]], Dict[str, Any]],
    sdk_version: str,
) -> Dict[str, Any]:
    work_dir = _resolve_work_dir(output_dir, execution_mode)
    lock_info = verify_execution_lock()
    exec_lock = lock_info["execution_lock"]
    design_lock = lock_info["design_lock"]
    schedule = lock_info["schedule"]
    tasks_by_id = lock_info["tasks_by_id"]

    gen_lock_path = work_dir / GENERATION_LOCK_FILENAME
    if gen_lock_path.exists():
        return json.loads(gen_lock_path.read_text(encoding="utf-8"))

    work_dir.mkdir(parents=True, exist_ok=True)
    if execution_mode == "dry_run":
        _write_json_lf(work_dir / DRY_RUN_MARKER, {"execution_mode": "dry_run", "created_utc": _utc_now()})

    run_id = f"{'dry' if execution_mode == 'dry_run' else 'prod'}-{uuid.uuid4().hex[:12]}"
    gen_path = work_dir / GENERATIONS_FILENAME
    existing_slots = set()
    if gen_path.is_file():
        for ln in gen_path.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                existing_slots.add(int(json.loads(ln)["slot_idx"]))

    with gen_path.open("a", encoding="utf-8", newline="\n") as fh:
        for slot in schedule["slots"]:
            s_idx = int(slot["slot_idx"])
            if s_idx in existing_slots:
                continue
            tid = str(slot["task_id"])
            max_tok = int(slot["max_output_tokens"])
            prompt_text = _render_prompt(str(slot["prompt_relpath"]), str(tasks_by_id[tid]["prompt"]), max_tok)
            prompt_sha = _sha256_bytes(prompt_text.encode("utf-8"))

            try:
                res = caller_fn(prompt_text, max_tok, slot)
            except Exception as exc:
                # Strict 120 API cap: NO retries; record API error separately without conflating with 0-score
                res = {
                    "status": "API_ERROR",
                    "raw_text": "",
                    "finish_reason": None,
                    "in_tokens": None,
                    "out_tokens": None,
                    "thinking_tokens": None,
                    "usage_metadata_raw": None,
                    "latency_s": None,
                    "error_type": type(exc).__name__,
                    "error_message": str(exc),
                }

            raw_text = str(res.get("raw_text", ""))
            _, tag_ok = stage_a_cycle3b.extract_submission_body(raw_text)
            rec = {
                "slot_idx": s_idx,
                "task_id": tid,
                "category": slot["category"],
                "is_clean_control": bool(slot["is_clean_control"]),
                "author_source": slot["author_source"],
                "arm": slot["arm"],
                "rep_id": int(slot["rep_id"]),
                "max_output_tokens": max_tok,
                "temperature": float(slot["temperature"]),
                "prompt_sha256": prompt_sha,
                "execution_mode": execution_mode,
                "run_id": run_id,
                "execution_lock_sha256": exec_lock["execution_lock_sha256"],
                "schedule_sha256": schedule["schedule_sha256"],
                "status": res["status"],
                "raw_text": raw_text,
                "raw_text_sha256": _sha256_bytes(raw_text.encode("utf-8")),
                "tag_ok": bool(tag_ok) if res["status"] == "OK" else False,
                "finish_reason": res.get("finish_reason"),
                "in_tokens": res.get("in_tokens"),
                "out_tokens": res.get("out_tokens"),
                "thinking_tokens": res.get("thinking_tokens"),
                "usage_metadata_raw": res.get("usage_metadata_raw"),
                "latency_s": res.get("latency_s"),
                "error_type": res.get("error_type"),
                "error_message": res.get("error_message"),
                "sdk_version": sdk_version,
                "sdk_auto_retry_disabled": True,
                "model": design_lock["target_model"],
                "timestamp_utc": _utc_now(),
            }
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    gen_core = {
        "schema_version": "1.0.0",
        "lock_type": "CYCLE_3B_GENERATION_LOCK",
        "execution_mode": execution_mode,
        "run_id": run_id,
        "locked_utc": _utc_now(),
        "total_slots": EXPECTED_SLOTS,
        "execution_lock_sha256": exec_lock["execution_lock_sha256"],
        "schedule_sha256": schedule["schedule_sha256"],
        "generations_jsonl_sha256": _sha256_bytes(gen_path.read_bytes()),
    }
    gen_lock = dict(gen_core)
    gen_lock["generation_lock_sha256"] = _sha256_bytes(_canonical_json_bytes(gen_core))
    _write_exclusive_json(gen_lock_path, gen_lock)
    return gen_lock


def _grade_isolated(graders_by_id: Mapping[str, Tuple[str, str, bytes]], items: Sequence[Mapping[str, Any]]) -> Dict[int, int]:
    needed = sorted({str(it["task_id"]) for it in items})
    graders_spec = {}
    for tid in needed:
        rel_p, sha, raw = graders_by_id[tid]
        graders_spec[tid] = {
            "rel_path": rel_p,
            "expected_sha256": sha,
            "source_b64": base64.b64encode(raw).decode("ascii"),
        }
    payload_str = json.dumps(
        {
            "graders": graders_spec,
            "items": [{"slot_idx": int(it["slot_idx"]), "task_id": str(it["task_id"]), "raw_text": str(it["raw_text"])} for it in items],
        },
        ensure_ascii=False,
    )
    clean_env = {
        k: os.environ[k]
        for k in _SAFE_ENV_KEYS
        if k in os.environ and not any(s in k.upper() for s in _SENSITIVE_ENV_SUBSTRINGS)
    }
    clean_env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-B", "-I", "-X", "utf8", "-c", _ISOLATED_SCORER_CODE],
        input=payload_str,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=clean_env,
        timeout=180,
        check=False,
    )
    if proc.returncode != 0:
        raise ScoringSubprocessError(f"ISOLATED_SCORER_FAILED: {(proc.stderr or proc.stdout).strip()}")
    out_obj = json.loads(proc.stdout)
    return {int(r["slot_idx"]): int(r["score_int"]) for r in out_obj["results"]}


def run_scoring(*, output_dir: Path, execution_mode: str) -> Dict[str, Any]:
    work_dir = _resolve_work_dir(output_dir, execution_mode)
    lock_info = verify_execution_lock()
    exec_lock = lock_info["execution_lock"]

    gl_path = work_dir / GENERATION_LOCK_FILENAME
    if not gl_path.is_file():
        raise LockVerificationError("GENERATION_LOCK_MISSING")
    gl = json.loads(gl_path.read_text(encoding="utf-8"))
    gen_path = work_dir / GENERATIONS_FILENAME
    if _sha256_bytes(gen_path.read_bytes()) != gl["generations_jsonl_sha256"]:
        raise LockVerificationError("GENERATIONS_JSONL_HASH_MISMATCH")

    sl_path = work_dir / SCORING_LOCK_FILENAME
    if sl_path.exists():
        return json.loads(sl_path.read_text(encoding="utf-8"))

    # Stage A (label-free voting selection)
    stage_a_path = work_dir / STAGE_A_FILENAME
    stage_a_cycle3b.run_stage_a_cycle3b(gen_path, stage_a_path)

    # Isolated subprocess scoring for all status=="OK" slots (API_ERROR remains score_int=None)
    gen_rows = [json.loads(ln) for ln in gen_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    ok_items = [r for r in gen_rows if r.get("status") == "OK"]
    scores_map = _grade_isolated(lock_info["graders_by_id"], ok_items) if ok_items else {}

    scores_path = work_dir / SCORES_FILENAME
    scored_utc = _utc_now()
    lines = []
    for r in gen_rows:
        s_idx = int(r["slot_idx"])
        rec = {
            "slot_idx": s_idx,
            "task_id": r["task_id"],
            "category": r["category"],
            "is_clean_control": bool(r["is_clean_control"]),
            "author_source": r["author_source"],
            "arm": r["arm"],
            "rep_id": int(r["rep_id"]),
            "status": r["status"],
            "score_int": scores_map.get(s_idx) if r["status"] == "OK" else None,
            "tag_ok": bool(r["tag_ok"]),
            "raw_text_sha256": r["raw_text_sha256"],
            "generation_lock_sha256": gl["generation_lock_sha256"],
            "scored_utc": scored_utc,
        }
        lines.append(json.dumps(rec, ensure_ascii=False))
    scores_path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))

    sl_core = {
        "schema_version": "1.0.0",
        "lock_type": "CYCLE_3B_SCORING_LOCK",
        "execution_mode": execution_mode,
        "run_id": gl["run_id"],
        "locked_utc": _utc_now(),
        "total_slots": EXPECTED_SLOTS,
        "execution_lock_sha256": exec_lock["execution_lock_sha256"],
        "generation_lock_sha256": gl["generation_lock_sha256"],
        "stage_a_sha256": _sha256_bytes(stage_a_path.read_bytes()),
        "scores_jsonl_sha256": _sha256_bytes(scores_path.read_bytes()),
    }
    sl = dict(sl_core)
    sl["scoring_lock_sha256"] = _sha256_bytes(_canonical_json_bytes(sl_core))
    _write_exclusive_json(sl_path, sl)
    return sl


def _bootstrap_ci(vals: Sequence[float], n_boot: int, seed: int) -> Tuple[float, float]:
    n = len(vals)
    rng = random.Random(seed)
    means: List[float] = []
    for _ in range(n_boot):
        s = 0.0
        for _ in range(n):
            s += vals[rng.randrange(n)]
        means.append(s / float(n))
    means.sort()
    lo = max(0, min(n_boot - 1, int(math.floor(0.025 * (n_boot - 1)))))
    hi = max(0, min(n_boot - 1, int(math.ceil(0.975 * (n_boot - 1)))))
    return means[lo], means[hi]


def run_analysis(*, output_dir: Path, execution_mode: str) -> Dict[str, Any]:
    work_dir = _resolve_work_dir(output_dir, execution_mode)
    lock_info = verify_execution_lock()
    design_lock = lock_info["design_lock"]

    gl = json.loads((work_dir / GENERATION_LOCK_FILENAME).read_text(encoding="utf-8"))
    sl = json.loads((work_dir / SCORING_LOCK_FILENAME).read_text(encoding="utf-8"))
    if sl["generation_lock_sha256"] != gl["generation_lock_sha256"]:
        raise LockVerificationError("SCORING_LOCK_GEN_LOCK_MISMATCH")

    stage_a = json.loads((work_dir / STAGE_A_FILENAME).read_text(encoding="utf-8"))
    score_rows = [json.loads(ln) for ln in (work_dir / SCORES_FILENAME).read_text(encoding="utf-8").splitlines() if ln.strip()]
    gen_rows = [json.loads(ln) for ln in (work_dir / GENERATIONS_FILENAME).read_text(encoding="utf-8").splitlines() if ln.strip()]

    api_errors = [r for r in score_rows if r["status"] != "OK"]
    by_key = {(r["task_id"], r["arm"], int(r["rep_id"])): r for r in score_rows}
    sel_by_tid = {s["task_id"]: s for s in stage_a["selections"]}

    n_boot = int(design_lock["bootstrap_iterations"]) if execution_mode == "production" else 500
    boot_seed = int(design_lock["bootstrap_seed"])

    per_task = []
    for tid in sorted(sel_by_tid.keys()):
        sel = sel_by_tid[tid]
        g3_s = by_key[(tid, ARM_G3, 1)]["score_int"]
        high_s = by_key[(tid, ARM_COT_HIGH, 1)]["score_int"]
        low_reps = {r: by_key[(tid, ARM_COT_LOW, r)]["score_int"] for r in (1, 2, 3)}
        low_vals = [float(v) for v in low_reps.values() if v is not None]
        low_o1 = (sum(low_vals) / float(len(low_vals))) if len(low_vals) == 3 else None
        low_o3 = max(low_vals) if len(low_vals) == 3 else None

        low_v3 = None
        if sel["vote_eligible"] and len(low_vals) == 3:
            sel_reps = sel["vote_distinct_invalid"]["selected_reps"]
            low_v3 = sum(float(low_reps[int(r)]) for r in sel_reps) / float(len(sel_reps))

        per_task.append(
            {
                "task_id": tid,
                "category": sel["category"],
                "is_clean_control": sel["is_clean_control"],
                "author_source": sel["author_source"],
                "vote_eligible": sel["vote_eligible"],
                "G3_score": g3_s,
                "COT_HIGH_score": high_s,
                "COT_LOW_O1": low_o1,
                "COT_LOW_O3": low_o3,
                "COT_LOW_V3": low_v3,
            }
        )

    non_impl = [t for t in per_task if t["vote_eligible"] and t["G3_score"] is not None and t["COT_LOW_V3"] is not None]
    prim_diffs = [float(t["G3_score"]) - float(t["COT_LOW_V3"]) for t in non_impl]
    prim_ci = _bootstrap_ci(prim_diffs, n_boot=n_boot, seed=boot_seed) if prim_diffs else (None, None)

    all_ok = [t for t in per_task if t["G3_score"] is not None and t["COT_HIGH_score"] is not None]
    sec_diffs = [float(t["G3_score"]) - float(t["COT_HIGH_score"]) for t in all_ok]
    sec_ci = _bootstrap_ci(sec_diffs, n_boot=n_boot, seed=boot_seed) if sec_diffs else (None, None)

    low_m_sum = sum(float(t["COT_LOW_O1"]) for t in non_impl)
    low_v_sum = sum(float(t["COT_LOW_V3"]) for t in non_impl)
    low_o3_sum = sum(float(t["COT_LOW_O3"]) for t in non_impl)
    eta_low = ((low_v_sum - low_m_sum) / (low_o3_sum - low_m_sum)) if abs(low_o3_sum - low_m_sum) > 1e-12 else None

    tok_by_arm: Dict[str, List[int]] = {ARM_G3: [], ARM_COT_HIGH: [], ARM_COT_LOW: []}
    for g in gen_rows:
        if type(g.get("out_tokens")) is int:
            tok_by_arm[str(g["arm"])].append(int(g["out_tokens"]))

    report = {
        "schema_version": "1.0.0",
        "experiment_id": "CYCLE_3B_BUDGET_MATCHED_SAMPLING",
        "execution_mode": execution_mode,
        "api_error_count": len(api_errors),
        "bootstrap_config": {"n_boot": n_boot, "seed": boot_seed},
        "primary_G3_minus_COT_LOW_Vote3_non_impl_18": {
            "n_tasks": len(non_impl),
            "mean_G3": sum(float(t["G3_score"]) for t in non_impl) / float(len(non_impl)) if non_impl else None,
            "mean_COT_LOW_V3": sum(float(t["COT_LOW_V3"]) for t in non_impl) / float(len(non_impl)) if non_impl else None,
            "mean_COT_LOW_O3": sum(float(t["COT_LOW_O3"]) for t in non_impl) / float(len(non_impl)) if non_impl else None,
            "mean_diff": sum(prim_diffs) / float(len(prim_diffs)) if prim_diffs else None,
            "bootstrap_95_ci": [prim_ci[0], prim_ci[1]],
            "cot_low_recovery_eta": eta_low,
        },
        "key_secondary_G3_minus_COT_HIGH_all_24": {
            "n_tasks": len(all_ok),
            "mean_G3": sum(float(t["G3_score"]) for t in all_ok) / float(len(all_ok)) if all_ok else None,
            "mean_COT_HIGH": sum(float(t["COT_HIGH_score"]) for t in all_ok) / float(len(all_ok)) if all_ok else None,
            "mean_diff": sum(sec_diffs) / float(len(sec_diffs)) if sec_diffs else None,
            "bootstrap_95_ci": [sec_ci[0], sec_ci[1]],
        },
        "mean_out_tokens_by_arm": {
            arm: (sum(v) / float(len(v)) if v else None) for arm, v in tok_by_arm.items()
        },
        "per_task": per_task,
    }
    _write_json_lf(work_dir / REPORT_JSON_FILENAME, report)

    md = [
        f"# CYCLE_3B_BUDGET_MATCHED_SAMPLING Analysis Summary (`{execution_mode}`)",
        "",
        f"- **Slots**: `120` (API errors = `{len(api_errors)}`)",
        f"- **Primary (`G3 - COT_LOW_CAP_3 Vote@3`, non-impl 18)**: `mean_diff = {report['primary_G3_minus_COT_LOW_Vote3_non_impl_18']['mean_diff']:+.2f}`, 95% CI `[{prim_ci[0]:+.2f}, {prim_ci[1]:+.2f}]`",
        f"- **Key Secondary (`G3 - COT_HIGH_CAP_1`, all 24)**: `mean_diff = {report['key_secondary_G3_minus_COT_HIGH_all_24']['mean_diff']:+.2f}`, 95% CI `[{sec_ci[0]:+.2f}, {sec_ci[1]:+.2f}]`",
    ]
    (work_dir / REPORT_MD_FILENAME).write_bytes(("\n".join(md) + "\n").encode("utf-8"))
    return report


def run_dry_run(output_dir: Path) -> Dict[str, Any]:
    lock_info = verify_execution_lock()
    tasks_by_id = lock_info["tasks_by_id"]

    def _mock_caller(_prompt: str, max_tok: int, slot: Mapping[str, Any]) -> Dict[str, Any]:
        tid = str(slot["task_id"])
        arm = str(slot["arm"])
        rng = random.Random(int(slot["slot_seed"]))
        ref = str(tasks_by_id[tid]["reference_answer_submission"])
        if arm == ARM_G3:
            raw = ref
        elif arm == ARM_COT_HIGH:
            raw = ref if rng.random() < 0.7 else "<<<FINAL_SUBMISSION>>>{}<<<END_FINAL_SUBMISSION>>>"
        else:
            raw = ref if rng.random() < 0.5 else "<<<FINAL_SUBMISSION>>>{}<<<END_FINAL_SUBMISSION>>>"
        return {
            "status": "OK",
            "raw_text": raw,
            "finish_reason": "FinishReason.STOP",
            "in_tokens": 1200,
            "out_tokens": min(max_tok, 1500),
            "thinking_tokens": None,
            "usage_metadata_raw": {"prompt_token_count": 1200, "candidates_token_count": min(max_tok, 1500), "thoughts_token_count": None},
            "latency_s": 0.001,
            "error_type": None,
            "error_message": None,
        }

    run_generation(output_dir=output_dir, execution_mode="dry_run", caller_fn=_mock_caller, sdk_version="dry_run_mock")
    run_scoring(output_dir=output_dir, execution_mode="dry_run")
    return run_analysis(output_dir=output_dir, execution_mode="dry_run")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Cycle 3B 120-API Budget-Matched Sampling runner.")
    parser.add_argument("--mode", choices=("verify-lock", "dry-run", "run", "score", "analyze"), required=True)
    parser.add_argument("--output-dir", type=Path, default=EXP3B_ROOT / "runs")
    args = parser.parse_args(argv)

    if args.mode == "verify-lock":
        info = verify_execution_lock()
        print(
            json.dumps(
                {
                    "mode": "verify-lock",
                    "verified": info["verified"],
                    "arm_counts": info["arm_counts"],
                    "cot_prompt_byte_identical": info["cot_prompt_byte_identical"],
                    "execution_lock_sha256": info["execution_lock"]["execution_lock_sha256"],
                    "schedule_sha256": info["schedule"]["schedule_sha256"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.mode == "dry-run":
        rep = run_dry_run(args.output_dir)
        print(
            json.dumps(
                {
                    "mode": "dry-run",
                    "api_error_count": rep["api_error_count"],
                    "primary_mean_diff": rep["primary_G3_minus_COT_LOW_Vote3_non_impl_18"]["mean_diff"],
                    "key_secondary_mean_diff": rep["key_secondary_G3_minus_COT_HIGH_all_24"]["mean_diff"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.mode == "run":
        lock_info = verify_execution_lock()
        dl = lock_info["design_lock"]
        base_caller, sdk_ver = _create_gemini_single_attempt_caller(str(dl["target_model"]), float(dl["temperature"]))
        gl = run_generation(
            output_dir=args.output_dir,
            execution_mode="production",
            caller_fn=lambda p, mt, _s: base_caller(p, mt),
            sdk_version=sdk_ver,
        )
        print(json.dumps({"mode": "run", "generation_lock_sha256": gl["generation_lock_sha256"]}, ensure_ascii=False, indent=2))
        return 0

    if args.mode == "score":
        sl = run_scoring(output_dir=args.output_dir, execution_mode="production")
        print(json.dumps({"mode": "score", "scoring_lock_sha256": sl["scoring_lock_sha256"]}, ensure_ascii=False, indent=2))
        return 0

    if args.mode == "analyze":
        rep = run_analysis(output_dir=args.output_dir, execution_mode="production")
        print(json.dumps({"mode": "analyze", "primary": rep["primary_G3_minus_COT_LOW_Vote3_non_impl_18"]}, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
