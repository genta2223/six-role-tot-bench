"""Gate B independent calibration runner & decision engine for FRONTIER_MATH_48 (AST assert == 0).

Modes:
  --mode dry-run : Offline execution over external --tasks-dir (max 24 calibration tasks, G0_LONG_COT only).
  --mode run     : Live Gemini execution with HttpRetryOptions(attempts=1), technical_retry_limit=2, --resume.
  --mode decide  : Evaluate graded calibration JSONL against FM48_FRONTIER_HEADROOM_PREREG_V1.json rules.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import random
import re
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

RUNNER_DIR = Path(__file__).resolve().parent
FM48_ROOT = RUNNER_DIR.parent
PREREG_PATH = FM48_ROOT / "preregistration" / "FM48_FRONTIER_HEADROOM_PREREG_V1.json"
ARM_TEMPLATES_PATH = FM48_ROOT / "prompts" / "arm_templates.json"

if str(RUNNER_DIR) not in sys.path:
    sys.path.insert(0, str(RUNNER_DIR))
from fm48_extractor import extract_final_submission  # noqa: E402

ALLOWED_GATE_B_ARM = "G0_LONG_COT"
MAX_CALIBRATION_TASKS = 24
TECHNICAL_RETRY_LIMIT = 2

COMMON_INSTRUCTIONS = (
    "以下の数学問題に対し、すべての主張を厳密に証明せよ。"
    "主要な結論を専門定理・既知論文の無証明引用に委ねてはならない（高校〜学部基礎の標準定理は使用可）。"
    "数値実験・小規模例の観察のみによる推測は解答として認めない。"
    "最終解答（値・条件・分類・構成・公式等）を明確に提示したうえで、完全かつ自己完結した証明を与えよ。"
)


def compute_upper_cap_ratio(
    out_tokens: Optional[int],
    thinking_tokens: Optional[int],
    generation_cap: Optional[int],
) -> Optional[float]:
    """Compute (out_tokens + thinking_tokens) / generation_cap, treating out_tokens=None as 0 when thinking_tokens is present."""
    if generation_cap is None or int(generation_cap) <= 0:
        return None
    if out_tokens is None and thinking_tokens is None:
        return None
    ho = (int(out_tokens) if out_tokens is not None else 0) + (
        int(thinking_tokens) if thinking_tokens is not None else 0
    )
    return round(float(ho) / float(generation_cap), 6)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode("utf-8"))


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _write_text_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def _append_checkpoint(ckpt_path: Path, record: Dict[str, Any]) -> None:
    ckpt_path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with ckpt_path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(line)
        fh.flush()
        os.fsync(fh.fileno())


def _load_checkpoint_completed(ckpt_path: Path) -> Dict[int, Dict[str, Any]]:
    completed: Dict[int, Dict[str, Any]] = {}
    if not ckpt_path.exists():
        return completed
    for raw_line in ckpt_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        rec = json.loads(line)
        if rec.get("error") is None and rec.get("finish_reason") != "API_ERROR":
            completed[int(rec["slot_idx"])] = rec
    return completed


def _enforce_gate_b_arm(arm_id: str) -> None:
    if arm_id != ALLOWED_GATE_B_ARM:
        raise ValueError(
            f"GATE_B_ARM_FORBIDDEN: Gate B calibration strictly allows only '{ALLOWED_GATE_B_ARM}', got '{arm_id}'."
        )


def _load_calibration_tasks(tasks_dir: Path) -> List[Dict[str, Any]]:
    if not tasks_dir.exists() or not tasks_dir.is_dir():
        raise FileNotFoundError(f"Calibration tasks directory not found: {tasks_dir}")
    json_files = sorted(tasks_dir.glob("*.json"))
    if not json_files:
        raise ValueError(f"No task JSON files found in {tasks_dir}")
    if len(json_files) > MAX_CALIBRATION_TASKS:
        raise ValueError(
            f"Expected at most {MAX_CALIBRATION_TASKS} calibration tasks, found {len(json_files)}"
        )

    tasks: List[Dict[str, Any]] = []
    seen_ids = set()
    req_keys = {"task_id", "split", "domain", "search_structure", "trap_type", "difficulty_level", "source_id", "statement"}
    for path in json_files:
        doc = json.loads(path.read_text(encoding="utf-8"))
        missing = req_keys - set(doc.keys())
        if missing:
            raise ValueError(f"{path.name}: missing required task keys {sorted(missing)}")
        if doc.get("split") != "calibration":
            raise ValueError(
                f"GATE_B_SPLIT_FORBIDDEN: {path.name} has split='{doc.get('split')}', expected 'calibration'."
            )
        tid = str(doc["task_id"])
        if tid in seen_ids:
            raise ValueError(f"Duplicate task_id: {tid}")
        seen_ids.add(tid)
        tasks.append(doc)
    return tasks


def _render_g0_prompt(templates_doc: Dict[str, Any], statement: str) -> str:
    arm_cfg = templates_doc["arms"][ALLOWED_GATE_B_ARM]
    suffix = str(templates_doc["common_output_suffix"])
    return (
        str(arm_cfg["template"])
        .replace("{{COMMON_INSTRUCTIONS}}", COMMON_INSTRUCTIONS)
        .replace("{{PROBLEM_STATEMENT}}", statement)
        .replace("{{COMMON_OUTPUT_SUFFIX}}", suffix)
    )


def _build_schedule(tasks: Sequence[Dict[str, Any]], seed: int) -> List[Dict[str, Any]]:
    slots = [
        {
            "task_id": str(t["task_id"]),
            "domain": str(t["domain"]),
            "search_structure": str(t["search_structure"]),
            "trap_type": str(t["trap_type"]),
            "difficulty_level": str(t["difficulty_level"]),
            "source_id": str(t["source_id"]),
            "arm_id": ALLOWED_GATE_B_ARM,
        }
        for t in tasks
    ]
    rng = random.Random(seed)
    rng.shuffle(slots)
    for idx, slot in enumerate(slots):
        slot["slot_idx"] = idx
    return slots


def _create_genai_client(request_timeout_s: int = 600) -> Tuple[Any, Any, str]:
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY (or GOOGLE_API_KEY) environment variable is not set.")
    from google import genai
    from google.genai import types as genai_types

    retry_cls = getattr(genai_types, "HttpRetryOptions", None)
    http_cls = getattr(genai_types, "HttpOptions", None)
    if retry_cls is None or http_cls is None:
        raise RuntimeError("SDK_AUTO_RETRY_DISABLE_UNSUPPORTED_FAIL_CLOSED")
    retry_opts = retry_cls(attempts=1)
    timeout_ms = max(1000, int(request_timeout_s) * 1000)
    http_opts = http_cls(timeout=timeout_ms, retry_options=retry_opts)
    client = genai.Client(api_key=api_key, http_options=http_opts)
    try:
        sdk_ver = importlib.metadata.version("google-genai")
    except Exception:
        sdk_ver = str(getattr(genai, "__version__", "unknown"))
    return client, genai_types, sdk_ver


def run_calibration(
    mode: str,
    tasks_dir: Path,
    output_dir: Path,
    model_name: str = "gemini-4-helium",
    arm_id: str = ALLOWED_GATE_B_ARM,
    max_output_tokens: int = 65536,
    temperature: float = 0.3,
    seed: int = 20261228,
    resume: bool = False,
    request_timeout_s: int = 600,
) -> int:
    _enforce_gate_b_arm(arm_id)
    tasks = _load_calibration_tasks(tasks_dir)
    task_by_id = {str(t["task_id"]): t for t in tasks}
    templates_doc = json.loads(ARM_TEMPLATES_PATH.read_text(encoding="utf-8"))
    schedule = _build_schedule(tasks, seed=seed)

    output_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = output_dir / "calibration_checkpoint.jsonl"

    completed_by_slot: Dict[int, Dict[str, Any]] = {}
    if resume:
        completed_by_slot = _load_checkpoint_completed(ckpt_path)
    elif ckpt_path.exists():
        ckpt_path.unlink()

    client: Any = None
    genai_types: Any = None
    sdk_version = "dry-run"
    model_output_limit: Optional[int] = None

    if mode == "run":
        client, genai_types, sdk_version = _create_genai_client(request_timeout_s=request_timeout_s)
        model_info = client.models.get(model=model_name)
        raw_lim = getattr(model_info, "output_token_limit", None)
        if isinstance(raw_lim, int) and raw_lim > 0:
            model_output_limit = raw_lim

    effective_cap = (
        min(max_output_tokens, model_output_limit)
        if (model_output_limit is not None and model_output_limit > 0)
        else max_output_tokens
    )

    records: List[Dict[str, Any]] = []
    resumed_count = 0
    total_slots = len(schedule)

    for slot in schedule:
        slot_idx = int(slot["slot_idx"])
        tid = str(slot["task_id"])

        if resume and slot_idx in completed_by_slot:
            cached = completed_by_slot[slot_idx]
            if str(cached.get("task_id")) != tid or str(cached.get("arm_id")) != ALLOWED_GATE_B_ARM:
                raise ValueError(
                    f"CHECKPOINT_MISMATCH at slot {slot_idx}: expected ({tid}, {ALLOWED_GATE_B_ARM}), "
                    f"got ({cached.get('task_id')}, {cached.get('arm_id')})"
                )
            records.append(cached)
            resumed_count += 1
            print(
                f"[cal {slot_idx + 1}/{total_slots}] {tid} | SKIP (resumed)",
                file=sys.stderr,
                flush=True,
            )
            continue

        print(f"[cal {slot_idx + 1}/{total_slots}] START {tid} | {ALLOWED_GATE_B_ARM}", file=sys.stderr, flush=True)
        prompt_text = _render_g0_prompt(templates_doc, str(task_by_id[tid]["statement"]))
        prompt_sha = _sha256_text(prompt_text)

        if mode == "dry-run":
            resp_text = (
                "思考メモ: 境界条件を確認。\n\n"
                "<<<FINAL_SUBMISSION>>>\n"
                f"### 最終解答\n(Synthetic calibration response for {tid})\n\n"
                "### 完全な証明\n(Offline dry-run proof placeholder.)\n"
                "<<<END_FINAL_SUBMISSION>>>"
            )
            ext = extract_final_submission(resp_text)
            record = {
                "slot_idx": slot_idx,
                "task_id": tid,
                "domain": slot["domain"],
                "search_structure": slot["search_structure"],
                "trap_type": slot["trap_type"],
                "difficulty_level": slot["difficulty_level"],
                "source_id": slot["source_id"],
                "model": model_name,
                "arm_id": ALLOWED_GATE_B_ARM,
                "mode": mode,
                "temperature": temperature,
                "generation_cap": effective_cap,
                "schedule_seed": seed,
                "decode_seed": None,
                "attempt_count": 1,
                "sdk_version": sdk_version,
                "prompt_chars": len(prompt_text),
                "prompt_sha256": prompt_sha,
                "response_text": resp_text,
                "response_sha256": _sha256_text(resp_text),
                "extraction_status": ext["extraction_status"],
                "tag_ok": ext["tag_ok"],
                "in_tokens": None,
                "out_tokens": None,
                "thinking_tokens": None,
                "total_tokens": None,
                "upper_cap_ratio": None,
                "finish_reason": "DRY_RUN",
                "latency_s": 0.0,
                "error": None,
                "utc_timestamp": datetime.now(timezone.utc).isoformat(),
            }
            _append_checkpoint(ckpt_path, record)
            records.append(record)
            print(f"[cal {slot_idx + 1}/{total_slots}] DONE  {tid} | DRY_RUN", file=sys.stderr, flush=True)
            continue

        # Live execution with explicit technical retry loop (max 1 + TECHNICAL_RETRY_LIMIT attempts)
        raw_text: Optional[str] = None
        in_tok: Optional[int] = None
        out_tok: Optional[int] = None
        think_tok: Optional[int] = None
        tot_tok: Optional[int] = None
        finish_reason: Optional[str] = None
        err_str: Optional[str] = None
        attempt_count = 0
        t0 = time.perf_counter()

        for attempt in range(1, TECHNICAL_RETRY_LIMIT + 2):
            attempt_count = attempt
            err_str = None
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt_text,
                    config=genai_types.GenerateContentConfig(
                        max_output_tokens=effective_cap,
                        temperature=temperature,
                    ),
                )
                raw_text = getattr(resp, "text", None)
                usage = getattr(resp, "usage_metadata", None)
                if usage is not None:
                    in_tok = getattr(usage, "prompt_token_count", None)
                    out_tok = getattr(usage, "candidates_token_count", None)
                    think_tok = getattr(usage, "thoughts_token_count", None)
                    tot_tok = getattr(usage, "total_token_count", None)
                cands = getattr(resp, "candidates", None) or []
                if cands:
                    fr = getattr(cands[0], "finish_reason", None)
                    finish_reason = str(fr) if fr is not None else None
                break
            except Exception as exc:
                err_str = f"{type(exc).__name__}: {exc}"
                finish_reason = "API_ERROR"
                if attempt <= TECHNICAL_RETRY_LIMIT:
                    time.sleep(min(5.0, 1.5 * attempt))

        lat_s = round(time.perf_counter() - t0, 4)
        safe_text = raw_text if raw_text is not None else ""
        ext = extract_final_submission(safe_text)
        upper_cap_ratio = compute_upper_cap_ratio(out_tok, think_tok, effective_cap)

        record = {
            "slot_idx": slot_idx,
            "task_id": tid,
            "domain": slot["domain"],
            "search_structure": slot["search_structure"],
            "trap_type": slot["trap_type"],
            "difficulty_level": slot["difficulty_level"],
            "source_id": slot["source_id"],
            "model": model_name,
            "arm_id": ALLOWED_GATE_B_ARM,
            "mode": mode,
            "temperature": temperature,
            "generation_cap": effective_cap,
            "schedule_seed": seed,
            "decode_seed": None,
            "attempt_count": attempt_count,
            "sdk_version": sdk_version,
            "prompt_chars": len(prompt_text),
            "prompt_sha256": prompt_sha,
            "response_text": safe_text,
            "response_sha256": _sha256_text(safe_text),
            "extraction_status": ext["extraction_status"],
            "tag_ok": ext["tag_ok"],
            "in_tokens": in_tok,
            "out_tokens": out_tok,
            "thinking_tokens": think_tok,
            "total_tokens": tot_tok,
            "upper_cap_ratio": upper_cap_ratio,
            "finish_reason": finish_reason,
            "latency_s": lat_s,
            "error": err_str,
            "utc_timestamp": datetime.now(timezone.utc).isoformat(),
        }
        _append_checkpoint(ckpt_path, record)
        records.append(record)
        print(
            f"[cal {slot_idx + 1}/{total_slots}] DONE  {tid} | out={out_tok} think={think_tok} "
            f"U={upper_cap_ratio} fr={finish_reason} lat={lat_s}s",
            file=sys.stderr,
            flush=True,
        )

    records.sort(key=lambda r: int(r["slot_idx"]))
    out_jsonl = output_dir / "calibration_24.jsonl"
    _write_text_lf(out_jsonl, "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n")

    lock_doc = {
        "schema_version": "1.0.0",
        "suite_id": "FRONTIER_MATH_48",
        "gate": "GATE_B_CALIBRATION",
        "mode": mode,
        "model": model_name,
        "arm_id": ALLOWED_GATE_B_ARM,
        "generation_cap": effective_cap,
        "temperature": temperature,
        "schedule_seed": seed,
        "decode_seed": None,
        "technical_retry_limit": TECHNICAL_RETRY_LIMIT,
        "resume": bool(resume),
        "resumed_slots_count": resumed_count,
        "total_slots": len(records),
        "api_error_count": sum(1 for r in records if r["error"] is not None),
        "sdk_version": sdk_version,
        "calibration_jsonl_sha256": _sha256_file(out_jsonl),
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }
    lock_path = output_dir / "calibration_lock.json"
    _write_text_lf(lock_path, json.dumps(lock_doc, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(lock_doc, ensure_ascii=False, indent=2))
    return 0


def classify_calibration_mean(mean_score: float) -> Dict[str, Any]:
    """Apply preregistered 6-band calibration difficulty adjustment rule."""
    if mean_score > 85.0:
        return {
            "action": "HARDEN_AND_RECALIBRATE",
            "band": "> 85.0",
            "recalibration_required": True,
            "halt_experiment": False,
            "recommended_primary_48_difficulty_allocation": {"L2": 0, "L3": 16, "L4": 32},
        }
    if mean_score > 75.0:
        return {
            "action": "INCREASE_L3_L4_SHARE",
            "band": "(75.0, 85.0]",
            "recalibration_required": False,
            "halt_experiment": False,
            "recommended_primary_48_difficulty_allocation": {"L2": 8, "L3": 16, "L4": 24},
        }
    if mean_score >= 55.0:
        return {
            "action": "MAINTAIN_DISTRIBUTION",
            "band": "[55.0, 75.0]",
            "recalibration_required": False,
            "halt_experiment": False,
            "recommended_primary_48_difficulty_allocation": {"L2": 16, "L3": 16, "L4": 16},
        }
    if mean_score >= 40.0:
        return {
            "action": "INCREASE_L2_L3_SHARE",
            "band": "[40.0, 55.0)",
            "recalibration_required": False,
            "halt_experiment": False,
            "recommended_primary_48_difficulty_allocation": {"L2": 24, "L3": 16, "L4": 8},
        }
    if mean_score >= 25.0:
        return {
            "action": "EASE_AND_RECALIBRATE",
            "band": "[25.0, 40.0)",
            "recalibration_required": True,
            "halt_experiment": False,
            "recommended_primary_48_difficulty_allocation": {"L2": 32, "L3": 16, "L4": 0},
        }
    return {
        "action": "STOP_AND_REDESIGN",
        "band": "< 25.0",
        "recalibration_required": False,
        "halt_experiment": True,
        "recommended_primary_48_difficulty_allocation": None,
    }


def run_decide(scores_jsonl: Path, output_json: Optional[Path] = None) -> int:
    if not scores_jsonl.exists():
        raise FileNotFoundError(f"Scores JSONL not found: {scores_jsonl}")
    prereg = json.loads(PREREG_PATH.read_text(encoding="utf-8"))
    rows = [
        json.loads(ln)
        for ln in scores_jsonl.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    if not rows:
        raise ValueError(f"Scores JSONL is empty: {scores_jsonl}")

    s_full_vals = [float(r["S_full"]) for r in rows]
    mean_full = sum(s_full_vals) / float(len(s_full_vals))
    s_obj_vals = [float(r["S_obj"]) for r in rows if r.get("S_obj") is not None]
    mean_obj = (sum(s_obj_vals) / float(len(s_obj_vals))) if s_obj_vals else None

    def _group_means(key: str) -> Dict[str, Dict[str, Any]]:
        buckets: Dict[str, List[float]] = defaultdict(list)
        for r in rows:
            if key in r and r[key] is not None:
                buckets[str(r[key])].append(float(r["S_full"]))
        return {
            k: {"n": len(v), "mean_S_full": round(sum(v) / float(len(v)), 4)}
            for k, v in sorted(buckets.items())
        }

    trunc_cnt = sum(1 for r in rows if "MAX_TOKENS" in str(r.get("finish_reason", "")))
    over_95_cnt = 0
    for r in rows:
        u_val = r.get("upper_cap_ratio")
        if u_val is None:
            u_val = compute_upper_cap_ratio(
                r.get("out_tokens"),
                r.get("thinking_tokens"),
                r.get("generation_cap"),
            )
        if u_val is not None and float(u_val) > 0.95:
            over_95_cnt += 1

    decision = classify_calibration_mean(mean_full)
    report = {
        "schema_version": "1.0.0",
        "suite_id": prereg["suite_id"],
        "prereg_id": prereg["prereg_id"],
        "gate": "GATE_B_CALIBRATION_DECISION",
        "n_tasks": len(rows),
        "mean_S_full": round(mean_full, 4),
        "mean_S_obj": round(mean_obj, 4) if mean_obj is not None else None,
        "decision": decision,
        "diagnostics": {
            "by_domain": _group_means("domain"),
            "by_search_structure": _group_means("search_structure"),
            "by_difficulty_level": _group_means("difficulty_level"),
            "direct_truncation_count": trunc_cnt,
            "direct_truncation_rate": round(float(trunc_cnt) / float(len(rows)), 4),
            "over_95pct_cap_count": over_95_cnt,
            "over_95pct_cap_rate": round(float(over_95_cnt) / float(len(rows)), 4),
        },
    }
    out_text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if output_json is not None:
        _write_text_lf(output_json, out_text)
    print(out_text, end="")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="FM48 Gate B independent calibration runner & decision CLI.")
    parser.add_argument("--mode", required=True, choices=["dry-run", "run", "decide"])
    parser.add_argument("--tasks-dir", default=None, help="External directory of calibration task JSONs.")
    parser.add_argument("--output-dir", default=None, help="External output directory for run/dry-run.")
    parser.add_argument("--scores-jsonl", default=None, help="Graded calibration JSONL path (for --mode decide).")
    parser.add_argument("--output-json", default=None, help="Optional output JSON path (for --mode decide).")
    parser.add_argument("--model", default="gemini-4-helium", help="Target model ID (default: gemini-4-helium).")
    parser.add_argument("--arm", default=ALLOWED_GATE_B_ARM, help="Arm ID (Gate B allows only G0_LONG_COT).")
    parser.add_argument("--max-output-tokens", type=int, default=65536)
    parser.add_argument("--temperature", type=float, default=0.3)
    parser.add_argument("--seed", type=int, default=20261228, help="Schedule shuffle seed (not decode seed).")
    parser.add_argument("--resume", action="store_true", help="Resume from calibration_checkpoint.jsonl.")
    parser.add_argument("--request-timeout-s", type=int, default=600)
    args = parser.parse_args(argv)

    if args.mode == "decide":
        if not args.scores_jsonl:
            raise ValueError("--scores-jsonl is required for --mode decide.")
        return run_decide(
            scores_jsonl=Path(args.scores_jsonl),
            output_json=Path(args.output_json) if args.output_json else None,
        )

    if not args.tasks_dir or not args.output_dir:
        raise ValueError("--tasks-dir and --output-dir are required for --mode dry-run / run.")
    return run_calibration(
        mode=args.mode,
        tasks_dir=Path(args.tasks_dir),
        output_dir=Path(args.output_dir),
        model_name=args.model,
        arm_id=args.arm,
        max_output_tokens=int(args.max_output_tokens),
        temperature=float(args.temperature),
        seed=int(args.seed),
        resume=bool(args.resume),
        request_timeout_s=int(args.request_timeout_s),
    )


if __name__ == "__main__":
    raise SystemExit(main())
