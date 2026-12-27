"""FRONTIER_MATH_5 cross-model blind evaluation runner (AST assert == 0).

Modes:
  --mode list-models : List available Gemini generative models & token limits (0 generation calls).
  --mode dry-run     : Offline 10-slot schedule, prompt checks, synthetic output & blind pack.
  --mode run         : Live 10-slot execution with HttpRetryOptions(attempts=1) & auto cap detection.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

FM5_ROOT = Path(__file__).resolve().parents[1]
PUBLIC_TASKS_PATH = FM5_ROOT / "tasks" / "frontier_math_5_public.json"
ARM_TEMPLATES_PATH = FM5_ROOT / "prompts" / "arm_templates.json"
ARM_IDS = ("G0_LONG_COT", "G3_SIX_ROLE_TOT")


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


def _create_genai_client() -> Tuple[Any, Any, str]:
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
    http_opts = http_cls(retry_options=retry_opts)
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


def _extract_final_section_for_blind(raw_text: str) -> str:
    """Return full response text while ensuring no arm/model metadata wrapper is added."""
    return raw_text if raw_text else "(EMPTY_RESPONSE)"


def _build_blind_artifacts(
    problems: List[Dict[str, Any]],
    records: List[Dict[str, Any]],
    seed: int,
    run_dir: Path,
) -> Tuple[Path, Path]:
    by_prob_arm: Dict[Tuple[str, str], Dict[str, Any]] = {
        (str(r["problem_id"]), str(r["arm_id"])): r for r in records
    }
    rng = random.Random(seed + 10007)
    blind_key: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "suite_id": "FRONTIER_MATH_5",
        "blind_seed": seed + 10007,
        "mapping": {},
    }
    md_lines: List[str] = [
        "# FRONTIER_MATH_5 Blind Review Pack",
        "",
        "Each problem below presents two blinded candidate responses (`Response A` and `Response B`).",
        "Model identifiers, arm identifiers, and prompt templates are strictly withheld.",
        "",
    ]

    for prob in problems:
        pid = str(prob["problem_id"])
        order = list(ARM_IDS)
        rng.shuffle(order)
        arm_a, arm_b = order[0], order[1]
        rec_a = by_prob_arm[(pid, arm_a)]
        rec_b = by_prob_arm[(pid, arm_b)]
        blind_key["mapping"][pid] = {
            "Response A": {
                "arm_id": arm_a,
                "slot_idx": rec_a["slot_idx"],
                "response_sha256": rec_a["response_sha256"],
                "finish_reason": rec_a["finish_reason"],
                "out_tokens": rec_a["out_tokens"],
            },
            "Response B": {
                "arm_id": arm_b,
                "slot_idx": rec_b["slot_idx"],
                "response_sha256": rec_b["response_sha256"],
                "finish_reason": rec_b["finish_reason"],
                "out_tokens": rec_b["out_tokens"],
            },
        }
        md_lines.extend(
            [
                f"---",
                f"## Problem {pid}",
                "",
                "### Problem Statement",
                "",
                str(prob["statement"]),
                "",
                f"### {pid} — Response A",
                "",
                _extract_final_section_for_blind(str(rec_a["response_text"] or "")),
                "",
                f"### {pid} — Response B",
                "",
                _extract_final_section_for_blind(str(rec_b["response_text"] or "")),
                "",
            ]
        )

    blind_md_path = run_dir / "blind_review_pack.md"
    blind_key_path = run_dir / "blind_key.json"
    _write_text_lf(blind_md_path, "\n".join(md_lines) + "\n")
    _write_text_lf(blind_key_path, json.dumps(blind_key, ensure_ascii=False, indent=2) + "\n")
    return blind_md_path, blind_key_path


def run_benchmark(
    mode: str,
    model_name: str,
    output_dir: Path,
    max_output_tokens: int,
    temperature: float,
    seed: int,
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

    client: Any = None
    genai_types: Any = None
    sdk_version = "dry-run"
    model_output_limit: Optional[int] = None
    model_input_limit: Optional[int] = None

    if mode == "run":
        client, genai_types, sdk_version = _create_genai_client()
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
    for slot in schedule:
        pid = str(slot["problem_id"])
        arm_id = str(slot["arm_id"])
        slot_idx = int(slot["slot_idx"])
        prompt_text = _render_arm_prompt(
            templates_doc=templates_doc,
            arm_id=arm_id,
            common_instructions=common_instructions,
            problem_statement=str(prob_by_id[pid]["statement"]),
        )
        prompt_sha = _sha256_text(prompt_text)

        if mode == "dry-run":
            resp_text = (
                f"### 最終解答\n(Synthetic offline response for {pid}, slot {slot_idx})\n\n"
                f"### 完全な証明\n(Offline dry-run verification placeholder; no API call executed.)"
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
            records.append(record)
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
        records.append(
            {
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
        )

    gen_path = run_dir / "generations_10.jsonl"
    jsonl_body = "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n"
    _write_text_lf(gen_path, jsonl_body)

    blind_md_path, blind_key_path = _build_blind_artifacts(
        problems=problems,
        records=records,
        seed=seed,
        run_dir=run_dir,
    )

    run_lock = {
        "schema_version": "1.0.0",
        "suite_id": "FRONTIER_MATH_5",
        "mode": mode,
        "model": model_name,
        "sanitized_model": sanitized_model,
        "sdk_version": sdk_version,
        "http_retry_attempts": 1,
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


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="FRONTIER_MATH_5 cross-model blind evaluation runner.")
    parser.add_argument(
        "--mode",
        required=True,
        choices=["list-models", "dry-run", "run"],
        help="Execution mode.",
    )
    parser.add_argument("--model", default="gemini-3.5-flash-lite", help="Target Gemini model ID.")
    parser.add_argument(
        "--output-dir",
        default=str(FM5_ROOT / "results"),
        help="Output directory root.",
    )
    parser.add_argument("--max-output-tokens", type=int, default=12288, help="Requested max output tokens.")
    parser.add_argument("--temperature", type=float, default=0.3, help="Sampling temperature.")
    parser.add_argument("--seed", type=int, default=20261227, help="Deterministic shuffle & blind seed.")
    args = parser.parse_args(argv)

    if args.mode == "list-models":
        return run_list_models()
    return run_benchmark(
        mode=args.mode,
        model_name=args.model,
        output_dir=Path(args.output_dir),
        max_output_tokens=int(args.max_output_tokens),
        temperature=float(args.temperature),
        seed=int(args.seed),
    )


if __name__ == "__main__":
    raise SystemExit(main())
