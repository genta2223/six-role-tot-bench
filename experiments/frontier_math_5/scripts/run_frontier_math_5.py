"""FRONTIER_MATH_5 cross-model blind evaluation runner (AST assert == 0).

Modes:
  --mode list-models   : List available Gemini generative models & token limits (0 generation calls).
  --mode dry-run       : Offline 10-slot schedule, prompt checks, synthetic output & blind pack.
  --mode run           : Live 10-slot execution with HttpRetryOptions(attempts=1) & auto cap detection.
  --mode export-review : Build ChatGPT independent blind grading prompt from a completed run directory.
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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

FM5_ROOT = Path(__file__).resolve().parents[1]
PUBLIC_TASKS_PATH = FM5_ROOT / "tasks" / "frontier_math_5_public.json"
ARM_TEMPLATES_PATH = FM5_ROOT / "prompts" / "arm_templates.json"
ARM_IDS = ("G0_LONG_COT", "G3_SIX_ROLE_TOT")

MANDATORY_CHATGPT_OUTPUT_FOOTER = (
    "【出力形式】内容の省略や短縮はせず、詳細な査読・検算・根拠をすべて含めたうえで、"
    "回答全文をそのまま単一のコードブロック（```markdown ... ```）内の生Markdownテキストとしてチャット本文に直接出力してください"
    "（ファイル生成・Canvas出力は不要。コードブロック外への出力はしないこと）。"
)

_FINAL_HEADER_RE = re.compile(r"(?m)^[ \t]*#{1,6}[ \t]*最終解答[^\n]*$")
_ROLE_OR_TURN_LINE_RE = re.compile(
    r"(?i)(?:^\s*#{1,6}\s*(?:Turn\s*[1-4]|思考のプロセス|内部検討|役割定義).*$"
    r"|\bTurn\s*[1-4]\b"
    r"|\bExpert\s*[A-C]\b"
    r"|助手\s*[A-C]"
    r"|\bG0_LONG_COT\b"
    r"|\bG3_SIX_ROLE_TOT\b)"
)
_INLINE_ROLE_OR_TURN_RE = re.compile(
    r"(?i)(?:\bTurn\s*[1-4]\b|\bExpert\s*[A-C]\b|助手\s*[A-C]|\bG0_LONG_COT\b|\bG3_SIX_ROLE_TOT\b)"
)

_FORBIDDEN_BLIND_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("Expert A/B/C", re.compile(r"\bExpert\s*[A-C]\b", re.IGNORECASE)),
    ("助手A/B/C", re.compile(r"助手\s*[A-C]")),
    ("Turn 1-4", re.compile(r"\bTurn\s*[1-4]\b", re.IGNORECASE)),
    ("G0_LONG_COT", re.compile(r"G0_LONG_COT")),
    ("G3_SIX_ROLE_TOT", re.compile(r"G3_SIX_ROLE_TOT")),
    ("arm_templates", re.compile(r"arm_templates")),
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode("utf-8"))


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _write_text_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def _sanitize_model_name(model_name: str) -> str:
    cleaned = model_name.strip()
    if cleaned.startswith("models/"):
        cleaned = cleaned[len("models/") :]
    return re.sub(r"[^A-Za-z0-9._-]+", "_", cleaned)


def _load_public_tasks() -> Dict[str, Any]:
    return json.loads(PUBLIC_TASKS_PATH.read_text(encoding="utf-8"))


def _load_arm_templates() -> Dict[str, Any]:
    return json.loads(ARM_TEMPLATES_PATH.read_text(encoding="utf-8"))


def _load_sealed_rubric_for_review() -> Dict[str, Any]:
    """Load sealed grader rubric ONLY for post-hoc export-review mode."""
    rubric_path = FM5_ROOT / "tasks" / "frontier_math_5_rubric_sealed.json"
    return json.loads(rubric_path.read_text(encoding="utf-8"))


def _render_arm_prompt(
    templates_doc: Dict[str, Any],
    arm_id: str,
    common_instructions: str,
    problem_statement: str,
) -> str:
    arm_cfg = templates_doc["arms"][arm_id]
    suffix = templates_doc["common_output_suffix"]
    return (
        arm_cfg["template"]
        .replace("{{COMMON_INSTRUCTIONS}}", common_instructions)
        .replace("{{PROBLEM_STATEMENT}}", problem_statement)
        .replace("{{COMMON_OUTPUT_SUFFIX}}", suffix)
    )


def _build_schedule(problems: List[Dict[str, Any]], seed: int) -> List[Dict[str, Any]]:
    slots: List[Dict[str, Any]] = []
    for prob in problems:
        for arm_id in ARM_IDS:
            slots.append(
                {
                    "problem_id": str(prob["problem_id"]),
                    "arm_id": arm_id,
                }
            )
    rng = random.Random(seed)
    rng.shuffle(slots)
    for idx, slot in enumerate(slots):
        slot["slot_idx"] = idx
    return slots


def _append_checkpoint_record(ckpt_path: Path, record: Dict[str, Any]) -> None:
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


def run_list_models() -> int:
    client, _, sdk_ver = _create_genai_client()
    models_out: List[Dict[str, Any]] = []
    for m in client.models.list():
        actions = list(getattr(m, "supported_actions", None) or [])
        if actions and "generateContent" not in actions:
            continue
        models_out.append(
            {
                "name": getattr(m, "name", None),
                "display_name": getattr(m, "display_name", None),
                "input_token_limit": getattr(m, "input_token_limit", None),
                "output_token_limit": getattr(m, "output_token_limit", None),
            }
        )
    print(
        json.dumps(
            {
                "mode": "list-models",
                "sdk_version": sdk_ver,
                "count": len(models_out),
                "models": models_out,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _scrub_residual_style_lines(text: str) -> str:
    kept_lines: List[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if _ROLE_OR_TURN_LINE_RE.search(line):
            continue
        cleaned = _INLINE_ROLE_OR_TURN_RE.sub("", line)
        kept_lines.append(cleaned)
    return "\n".join(kept_lines).strip()


def extract_final_section_for_blind(raw_text: str) -> Tuple[str, str]:
    """Style-unblinding extractor: keep only from the final `最終解答` header onward.

    Returns (cleaned_text, extraction_method) where extraction_method is
    'extracted_final' or 'fallback_cleaned'.
    """
    normalized = (raw_text or "").replace("\r\n", "\n").strip()
    if not normalized:
        return "(EMPTY_RESPONSE)", "fallback_cleaned"

    matches = list(_FINAL_HEADER_RE.finditer(normalized))
    if matches:
        tail = normalized[matches[-1].start() :].strip()
        cleaned = _scrub_residual_style_lines(tail)
        return (cleaned if cleaned else "(EMPTY_RESPONSE)"), "extracted_final"

    cleaned = _scrub_residual_style_lines(normalized)
    return (cleaned if cleaned else "(EMPTY_RESPONSE)"), "fallback_cleaned"


def verify_no_blind_leak(text: str, model_name: Optional[str] = None) -> None:
    """Fail-closed check that no arm/role/turn/model identifiers leak into blind markdown."""
    leaks: List[str] = []
    for label, pat in _FORBIDDEN_BLIND_PATTERNS:
        if pat.search(text):
            leaks.append(label)
    if model_name:
        sanitized = _sanitize_model_name(model_name)
        for token in {model_name.strip(), sanitized}:
            if token and token in text:
                leaks.append(f"model:{token}")
    if leaks:
        raise ValueError(f"BLIND_PACK_LEAK_DETECTED: {leaks}")


def _build_blind_artifacts(
    problems: List[Dict[str, Any]],
    records: List[Dict[str, Any]],
    seed: int,
    run_dir: Path,
    model_name: Optional[str] = None,
) -> Tuple[Path, Path]:
    by_prob_arm: Dict[Tuple[str, str], Dict[str, Any]] = {
        (str(r["problem_id"]), str(r["arm_id"])): r for r in records
    }
    rng = random.Random(seed + 10007)
    blind_key: Dict[str, Any] = {
        "schema_version": "1.1.0",
        "suite_id": "FRONTIER_MATH_5",
        "blind_seed": seed + 10007,
        "mapping": {},
    }
    md_lines: List[str] = [
        "# FRONTIER_MATH_5 Blind Review Pack",
        "",
        "Each problem below presents two blinded candidate responses (`Response A` and `Response B`).",
        "Model identifiers, arm identifiers, prompt templates, and pre-final deliberation traces are strictly withheld.",
        "",
    ]

    for prob in problems:
        pid = str(prob["problem_id"])
        order = list(ARM_IDS)
        rng.shuffle(order)
        arm_a, arm_b = order[0], order[1]
        rec_a = by_prob_arm[(pid, arm_a)]
        rec_b = by_prob_arm[(pid, arm_b)]

        body_a, method_a = extract_final_section_for_blind(str(rec_a["response_text"] or ""))
        body_b, method_b = extract_final_section_for_blind(str(rec_b["response_text"] or ""))

        blind_key["mapping"][pid] = {
            "Response A": {
                "arm_id": arm_a,
                "slot_idx": rec_a["slot_idx"],
                "response_sha256": rec_a["response_sha256"],
                "finish_reason": rec_a["finish_reason"],
                "out_tokens": rec_a["out_tokens"],
                "extraction_method": method_a,
            },
            "Response B": {
                "arm_id": arm_b,
                "slot_idx": rec_b["slot_idx"],
                "response_sha256": rec_b["response_sha256"],
                "finish_reason": rec_b["finish_reason"],
                "out_tokens": rec_b["out_tokens"],
                "extraction_method": method_b,
            },
        }
        md_lines.extend(
            [
                "---",
                f"## Problem {pid}",
                "",
                "### Problem Statement",
                "",
                str(prob["statement"]),
                "",
                f"### {pid} — Response A",
                "",
                body_a,
                "",
                f"### {pid} — Response B",
                "",
                body_b,
                "",
            ]
        )

    blind_md_text = "\n".join(md_lines) + "\n"
    verify_no_blind_leak(blind_md_text, model_name=model_name)

    blind_md_path = run_dir / "blind_review_pack.md"
    blind_key_path = run_dir / "blind_key.json"
    _write_text_lf(blind_md_path, blind_md_text)
    _write_text_lf(blind_key_path, json.dumps(blind_key, ensure_ascii=False, indent=2) + "\n")
    return blind_md_path, blind_key_path


def run_benchmark(
    mode: str,
    model_name: str,
    output_dir: Path,
    max_output_tokens: int,
    temperature: float,
    seed: int,
    resume: bool = False,
    request_timeout_s: int = 600,
) -> int:
    public_doc = _load_public_tasks()
    templates_doc = _load_arm_templates()
    problems = list(public_doc["problems"])
    common_instructions = str(public_doc["common_instructions"])
    if len(problems) != 5:
        raise ValueError(f"Expected 5 problems in frontier_math_5_public.json, got {len(problems)}.")

    prob_by_id = {str(p["problem_id"]): p for p in problems}
    schedule = _build_schedule(problems, seed=seed)

    sanitized_model = _sanitize_model_name(model_name)
    run_dir = output_dir / sanitized_model
    run_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = run_dir / "generations_checkpoint.jsonl"

    completed_by_slot: Dict[int, Dict[str, Any]] = {}
    if resume:
        completed_by_slot = _load_checkpoint_completed(ckpt_path)
    elif ckpt_path.exists():
        ckpt_path.unlink()

    client: Any = None
    genai_types: Any = None
    sdk_version = "dry-run"
    model_output_limit: Optional[int] = None
    model_input_limit: Optional[int] = None

    if mode == "run":
        client, genai_types, sdk_version = _create_genai_client(request_timeout_s=request_timeout_s)
        model_info = client.models.get(model=model_name)
        raw_out_lim = getattr(model_info, "output_token_limit", None)
        raw_in_lim = getattr(model_info, "input_token_limit", None)
        if isinstance(raw_out_lim, int) and raw_out_lim > 0:
            model_output_limit = raw_out_lim
        if isinstance(raw_in_lim, int) and raw_in_lim > 0:
            model_input_limit = raw_in_lim

    effective_max_tokens = (
        min(max_output_tokens, model_output_limit)
        if (model_output_limit is not None and model_output_limit > 0)
        else max_output_tokens
    )

    records: List[Dict[str, Any]] = []
    resumed_slots_count = 0
    total_slots = len(schedule)

    for slot in schedule:
        pid = str(slot["problem_id"])
        arm_id = str(slot["arm_id"])
        slot_idx = int(slot["slot_idx"])

        if resume and slot_idx in completed_by_slot:
            cached = completed_by_slot[slot_idx]
            if str(cached.get("problem_id")) != pid or str(cached.get("arm_id")) != arm_id:
                raise ValueError(
                    f"CHECKPOINT_SCHEDULE_MISMATCH at slot {slot_idx}: "
                    f"expected ({pid}, {arm_id}), got ({cached.get('problem_id')}, {cached.get('arm_id')})"
                )
            records.append(cached)
            resumed_slots_count += 1
            print(
                f"[slot {slot_idx + 1}/{total_slots}] {pid} | {arm_id} | "
                f"SKIP (resumed from checkpoint; out={cached.get('out_tokens')} "
                f"think={cached.get('thinking_tokens')} fr={cached.get('finish_reason')})",
                file=sys.stderr,
                flush=True,
            )
            continue

        print(
            f"[slot {slot_idx + 1}/{total_slots}] START {pid} | {arm_id}",
            file=sys.stderr,
            flush=True,
        )

        prompt_text = _render_arm_prompt(
            templates_doc=templates_doc,
            arm_id=arm_id,
            common_instructions=common_instructions,
            problem_statement=str(prob_by_id[pid]["statement"]),
        )
        prompt_sha = _sha256_text(prompt_text)

        if mode == "dry-run":
            if arm_id == "G3_SIX_ROLE_TOT":
                resp_text = (
                    "### Turn 1: 独立仮説展開\n"
                    "- Expert A: 初期構造案。\n"
                    "- 助手C: 反例候補を点検。\n\n"
                    "### Turn 2: 厳密検証\n"
                    "- Expert B: 境界条件を確認。\n\n"
                    "### 最終解答\n"
                    f"(Synthetic offline response for {pid}, slot {slot_idx})\n\n"
                    "### 完全な証明\n"
                    "(Offline dry-run verification placeholder; no API call executed.)"
                )
            else:
                resp_text = (
                    "### 思考のプロセス\n"
                    "- 定義と境界条件を確認。\n\n"
                    "### 最終解答\n"
                    f"(Synthetic offline response for {pid}, slot {slot_idx})\n\n"
                    "### 完全な証明\n"
                    "(Offline dry-run verification placeholder; no API call executed.)"
                )
            record = {
                "slot_idx": slot_idx,
                "problem_id": pid,
                "arm_id": arm_id,
                "model": model_name,
                "mode": mode,
                "requested_max_output_tokens": max_output_tokens,
                "model_output_limit": model_output_limit,
                "effective_max_tokens": effective_max_tokens,
                "temperature": temperature,
                "prompt_chars": len(prompt_text),
                "prompt_sha256": prompt_sha,
                "response_text": resp_text,
                "response_sha256": _sha256_text(resp_text),
                "in_tokens": None,
                "out_tokens": None,
                "thinking_tokens": None,
                "total_tokens": None,
                "finish_reason": "DRY_RUN",
                "latency_s": 0.0,
                "error": None,
                "utc_timestamp": datetime.now(timezone.utc).isoformat(),
            }
            _append_checkpoint_record(ckpt_path, record)
            records.append(record)
            print(
                f"[slot {slot_idx + 1}/{total_slots}] {pid} | {arm_id} | "
                f"out={record['out_tokens']} think={record['thinking_tokens']} "
                f"fr={record['finish_reason']} lat={record['latency_s']}s",
                file=sys.stderr,
                flush=True,
            )
            continue

        # Live execution (single attempt, fail-closed retry=1)
        t0 = time.perf_counter()
        raw_text: Optional[str] = None
        in_tok: Optional[int] = None
        out_tok: Optional[int] = None
        think_tok: Optional[int] = None
        tot_tok: Optional[int] = None
        finish_reason: Optional[str] = None
        err_str: Optional[str] = None
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt_text,
                config=genai_types.GenerateContentConfig(
                    max_output_tokens=effective_max_tokens,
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
        except Exception as exc:
            err_str = f"{type(exc).__name__}: {exc}"
            finish_reason = "API_ERROR"
        lat_s = time.perf_counter() - t0

        safe_text = raw_text if raw_text is not None else ""
        record = {
            "slot_idx": slot_idx,
            "problem_id": pid,
            "arm_id": arm_id,
            "model": model_name,
            "mode": mode,
            "requested_max_output_tokens": max_output_tokens,
            "model_output_limit": model_output_limit,
            "effective_max_tokens": effective_max_tokens,
            "temperature": temperature,
            "prompt_chars": len(prompt_text),
            "prompt_sha256": prompt_sha,
            "response_text": safe_text,
            "response_sha256": _sha256_text(safe_text),
            "in_tokens": in_tok,
            "out_tokens": out_tok,
            "thinking_tokens": think_tok,
            "total_tokens": tot_tok,
            "finish_reason": finish_reason,
            "latency_s": round(lat_s, 4),
            "error": err_str,
            "utc_timestamp": datetime.now(timezone.utc).isoformat(),
        }
        _append_checkpoint_record(ckpt_path, record)
        records.append(record)
        print(
            f"[slot {slot_idx + 1}/{total_slots}] {pid} | {arm_id} | "
            f"out={out_tok} think={think_tok} fr={finish_reason} "
            f"lat={record['latency_s']}s" + (f" err={err_str}" if err_str else ""),
            file=sys.stderr,
            flush=True,
        )

    records.sort(key=lambda r: int(r["slot_idx"]))
    gen_path = run_dir / "generations_10.jsonl"
    jsonl_body = "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n"
    _write_text_lf(gen_path, jsonl_body)

    blind_md_path, blind_key_path = _build_blind_artifacts(
        problems=problems,
        records=records,
        seed=seed,
        run_dir=run_dir,
        model_name=model_name,
    )

    run_lock = {
        "schema_version": "1.2.0",
        "suite_id": "FRONTIER_MATH_5",
        "mode": mode,
        "model": model_name,
        "sanitized_model": sanitized_model,
        "sdk_version": sdk_version,
        "http_retry_attempts": 1,
        "request_timeout_s": int(request_timeout_s),
        "resume": bool(resume),
        "resumed_slots_count": resumed_slots_count,
        "seed": seed,
        "temperature": temperature,
        "requested_max_output_tokens": max_output_tokens,
        "model_input_limit": model_input_limit,
        "model_output_limit": model_output_limit,
        "effective_max_tokens": effective_max_tokens,
        "total_slots": len(records),
        "api_error_count": sum(1 for r in records if r["error"] is not None),
        "input_hashes": {
            "frontier_math_5_public.json": _sha256_file(PUBLIC_TASKS_PATH),
            "arm_templates.json": _sha256_file(ARM_TEMPLATES_PATH),
        },
        "output_hashes": {
            "generations_10.jsonl": _sha256_file(gen_path),
            "blind_review_pack.md": _sha256_file(blind_md_path),
            "blind_key.json": _sha256_file(blind_key_path),
        },
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }
    lock_path = run_dir / "run_lock.json"
    _write_text_lf(lock_path, json.dumps(run_lock, ensure_ascii=False, indent=2) + "\n")

    print(
        json.dumps(
            {
                "mode": mode,
                "model": model_name,
                "run_dir": str(run_dir),
                "effective_max_tokens": effective_max_tokens,
                "total_slots": len(records),
                "api_error_count": run_lock["api_error_count"],
                "output_hashes": run_lock["output_hashes"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def run_export_review(run_dir: Path, problem_ids_csv: Optional[str]) -> int:
    """Reconstruct Style-Unblinded A/B responses + sealed rubric into a ChatGPT grading prompt."""
    gen_path = run_dir / "generations_10.jsonl"
    key_path = run_dir / "blind_key.json"
    lock_path = run_dir / "run_lock.json"

    if not gen_path.exists():
        raise FileNotFoundError(f"Missing generations file: {gen_path}")
    if not key_path.exists():
        raise FileNotFoundError(f"Missing blind key file: {key_path}")

    records = [
        json.loads(line)
        for line in gen_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    blind_key = json.loads(key_path.read_text(encoding="utf-8"))
    model_name: Optional[str] = None
    if lock_path.exists():
        lock_doc = json.loads(lock_path.read_text(encoding="utf-8"))
        model_name = lock_doc.get("model")
    elif records:
        model_name = records[0].get("model")

    by_prob_arm: Dict[Tuple[str, str], Dict[str, Any]] = {
        (str(r["problem_id"]), str(r["arm_id"])): r for r in records
    }
    public_doc = _load_public_tasks()
    rubric_doc = _load_sealed_rubric_for_review()

    prob_by_id = {str(p["problem_id"]): p for p in public_doc["problems"]}
    rubric_by_id = {str(p["problem_id"]): p for p in rubric_doc["problems"]}
    all_pids = [str(p["problem_id"]) for p in public_doc["problems"]]

    if problem_ids_csv:
        selected_pids = [tok.strip() for tok in problem_ids_csv.split(",") if tok.strip()]
        unknown = [pid for pid in selected_pids if pid not in prob_by_id]
        if unknown:
            raise ValueError(f"Unknown problem_ids requested: {unknown}")
    else:
        selected_pids = all_pids

    md_lines: List[str] = [
        "# FRONTIER_MATH_5 独立ブラインド採点依頼プロンプト",
        "",
        "あなたは厳格な数学論文査読者・独立採点者です。",
        "以下の各問題について、匿名化された2つの候補解答（`Response A` / `Response B`）を、100点満点の採点ルーブリックに従って厳密に採点してください。",
        "",
        "## 採点規約（厳守）",
        "- どのモデル・プロンプト・手法が生成したかを推測せず、提出された数学的厳密性・論証の完全性・反例/境界条件/一意性・計算精度のみを評価すること。",
        "- 主要結論を専門定理の無証明引用や数値実験のみで済ませている場合は大幅に減点すること。",
        "- 各問題ごとに、① `Response A` / `Response B` の項目別配点と合計点（100点満点）、② 致命的誤り・論理飛躍・未証明箇所の具体的指摘、③ 勝敗判定（`A Win` / `B Win` / `Tie`）と根拠、を明記すること。",
        "- 最後に全対象問題の比較サマリー表（`Problem | Response A | Response B | Diff (A-B) | Verdict`）を出力すること。",
        "",
    ]

    summary_rows: List[Dict[str, Any]] = []
    mapping = blind_key["mapping"]

    for pid in selected_pids:
        if pid not in mapping:
            raise ValueError(f"Problem {pid} not found in blind_key.json mapping.")
        m_entry = mapping[pid]
        arm_a = str(m_entry["Response A"]["arm_id"])
        arm_b = str(m_entry["Response B"]["arm_id"])
        rec_a = by_prob_arm[(pid, arm_a)]
        rec_b = by_prob_arm[(pid, arm_b)]

        body_a, method_a = extract_final_section_for_blind(str(rec_a.get("response_text") or ""))
        body_b, method_b = extract_final_section_for_blind(str(rec_b.get("response_text") or ""))

        rub = rubric_by_id[pid]
        rubric_lines = [f"- `{k}`: {v} 点" for k, v in rub["rubric_100"].items()]
        key_points_lines = [f"- {pt}" for pt in rub["key_solution_points"]]

        md_lines.extend(
            [
                "---",
                f"## {pid}（分野: {rub['field']} / 区分: {rub['classification']}）",
                "",
                "### 問題文",
                "",
                str(prob_by_id[pid]["statement"]),
                "",
                "### 採点ルーブリック（合計 100 点）",
                "",
                *rubric_lines,
                "",
                "### 模範解答の検証要点（採点基準）",
                "",
                *key_points_lines,
                "",
                f"### {pid} — Response A",
                "",
                body_a,
                "",
                f"### {pid} — Response B",
                "",
                body_b,
                "",
            ]
        )

        summary_rows.append(
            {
                "problem_id": pid,
                "Response A": {
                    "in_tokens": rec_a.get("in_tokens"),
                    "out_tokens": rec_a.get("out_tokens"),
                    "thinking_tokens": rec_a.get("thinking_tokens"),
                    "finish_reason": rec_a.get("finish_reason"),
                    "extraction_method": method_a,
                },
                "Response B": {
                    "in_tokens": rec_b.get("in_tokens"),
                    "out_tokens": rec_b.get("out_tokens"),
                    "thinking_tokens": rec_b.get("thinking_tokens"),
                    "finish_reason": rec_b.get("finish_reason"),
                    "extraction_method": method_b,
                },
            }
        )

    md_lines.extend(
        [
            "---",
            "",
            MANDATORY_CHATGPT_OUTPUT_FOOTER,
            "",
        ]
    )

    prompt_text = "\n".join(md_lines)
    verify_no_blind_leak(prompt_text, model_name=model_name)

    out_prompt_path = run_dir / "chatgpt_blind_grade_prompt.md"
    _write_text_lf(out_prompt_path, prompt_text)

    print(
        json.dumps(
            {
                "mode": "export-review",
                "run_dir": str(run_dir),
                "prompt_path": str(out_prompt_path),
                "prompt_sha256": _sha256_file(out_prompt_path),
                "problem_count": len(selected_pids),
                "summary": summary_rows,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="FRONTIER_MATH_5 cross-model blind evaluation runner.")
    parser.add_argument(
        "--mode",
        required=True,
        choices=["list-models", "dry-run", "run", "export-review"],
        help="Execution mode.",
    )
    parser.add_argument("--model", default="gemini-3.5-flash-lite", help="Target Gemini model ID.")
    parser.add_argument(
        "--output-dir",
        default=str(FM5_ROOT / "results"),
        help="Output directory root (for run / dry-run).",
    )
    parser.add_argument(
        "--run-dir",
        default=None,
        help="Completed model run directory containing generations_10.jsonl & blind_key.json (for export-review).",
    )
    parser.add_argument(
        "--problem-ids",
        default=None,
        help="Optional comma-separated problem IDs for export-review (e.g. FM5_P1,FM5_P2).",
    )
    parser.add_argument("--max-output-tokens", type=int, default=12288, help="Requested max output tokens.")
    parser.add_argument("--temperature", type=float, default=0.3, help="Sampling temperature.")
    parser.add_argument("--seed", type=int, default=20261227, help="Deterministic shuffle & blind seed.")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from existing generations_checkpoint.jsonl, skipping error-free completed slots.",
    )
    parser.add_argument(
        "--request-timeout-s",
        type=int,
        default=600,
        help="Per-request HTTP timeout in seconds (default: 600).",
    )
    args = parser.parse_args(argv)

    if args.mode == "list-models":
        return run_list_models()
    if args.mode == "export-review":
        if not args.run_dir:
            raise ValueError("--run-dir is required when --mode export-review is specified.")
        return run_export_review(run_dir=Path(args.run_dir), problem_ids_csv=args.problem_ids)
    return run_benchmark(
        mode=args.mode,
        model_name=args.model,
        output_dir=Path(args.output_dir),
        max_output_tokens=int(args.max_output_tokens),
        temperature=float(args.temperature),
        seed=int(args.seed),
        resume=bool(args.resume),
        request_timeout_s=int(args.request_timeout_s),
    )


if __name__ == "__main__":
    raise SystemExit(main())
