#!/usr/bin/env python3
"""Task 1: Provenance and schema audit of the existing 432 Cycle 2B responses.

Scientific Guards:
- AST assert == 0
- Read-only against published Cycle 2B artifacts; zero missing-value imputation
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple


EXP_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = EXP_ROOT.parent.parent

MANIFEST_PATH = REPO_ROOT / "datasets" / "suite_v2" / "suite_v2_sealed_manifest.json"
GENERATIONS_PATH = REPO_ROOT / "results" / "cycle2b_gemini-3_5-flash-lite" / "production" / "cycle2b_generations_432.jsonl"
SCORES_PATH = REPO_ROOT / "results" / "cycle2b_gemini-3_5-flash-lite" / "production" / "cycle2b_scores_432.jsonl"
OUT_AUDIT_PATH = EXP_ROOT / "results" / "data_audit.json"

START_TAG = "<<<FINAL_SUBMISSION>>>"
END_TAG = "<<<END_FINAL_SUBMISSION>>>"
EXPECTED_GROUPS = ("G3_six_role_tot", "G5_role_free_tot")


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def _extract_tag_body(raw_text: str) -> Tuple[Optional[str], bool]:
    if not isinstance(raw_text, str):
        return None, False
    if raw_text.count(START_TAG) != 1 or raw_text.count(END_TAG) != 1:
        return None, False
    s_idx = raw_text.index(START_TAG)
    e_idx = raw_text.index(END_TAG)
    if e_idx < s_idx:
        return None, False
    return raw_text[s_idx + len(START_TAG):e_idx].strip(), True


def _summarize_numeric_field(values: List[Optional[int]]) -> Dict[str, Any]:
    total = len(values)
    present = [v for v in values if type(v) is int]
    missing = total - len(present)
    return {
        "total": total,
        "present_count": len(present),
        "missing_count": missing,
        "missing_rate": missing / float(total) if total else None,
        "min": min(present) if present else None,
        "mean": (sum(present) / float(len(present))) if present else None,
        "max": max(present) if present else None,
    }


def run_audit() -> Dict[str, Any]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    manifest_task_ids = sorted(t["task_id"] for t in manifest["tasks"])
    if len(manifest_task_ids) != 72:
        raise ValueError(f"Expected 72 tasks in manifest, got {len(manifest_task_ids)}.")

    gens = _load_jsonl(GENERATIONS_PATH)
    scores = _load_jsonl(SCORES_PATH)
    if len(gens) != 432 or len(scores) != 432:
        raise ValueError(f"Expected 432 records in generations/scores, got {len(gens)} / {len(scores)}.")

    gen_by_key: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    score_by_key: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    for g in gens:
        k = (str(g["task_id"]), str(g["group"]), int(g["rep"]))
        if k in gen_by_key:
            raise ValueError(f"Duplicate generation key: {k}")
        gen_by_key[k] = g
    for s in scores:
        k = (str(s["task_id"]), str(s["group"]), int(s["rep"]))
        if k in score_by_key:
            raise ValueError(f"Duplicate score key: {k}")
        score_by_key[k] = s

    expected_keys = {
        (tid, grp, rep)
        for tid in manifest_task_ids
        for grp in EXPECTED_GROUPS
        for rep in (1, 2, 3)
    }
    missing_gen_keys = sorted(expected_keys - set(gen_by_key.keys()))
    missing_score_keys = sorted(expected_keys - set(score_by_key.keys()))
    extra_gen_keys = sorted(set(gen_by_key.keys()) - expected_keys)
    extra_score_keys = sorted(set(score_by_key.keys()) - expected_keys)

    hash_mismatches = 0
    for k in expected_keys:
        if k in gen_by_key and k in score_by_key:
            if gen_by_key[k].get("raw_text_sha256") != score_by_key[k].get("raw_text_sha256"):
                hash_mismatches += 1
            if gen_by_key[k].get("slot_idx") != score_by_key[k].get("slot_idx"):
                hash_mismatches += 1

    # Usage & finish_reason & extraction audit
    in_tok_vals: List[Optional[int]] = []
    out_tok_vals: List[Optional[int]] = []
    think_tok_vals: List[Optional[int]] = []
    raw_prompt_tok_vals: List[Optional[int]] = []
    raw_cand_tok_vals: List[Optional[int]] = []
    raw_thought_tok_vals: List[Optional[int]] = []
    raw_total_tok_vals: List[Optional[int]] = []

    finish_overall: Counter[str] = Counter()
    finish_by_group: Dict[str, Counter[str]] = {g: Counter() for g in EXPECTED_GROUPS}
    tag_ok_stored_count = 0
    tag_ok_reextracted_count = 0
    tag_ok_mismatch_count = 0
    extracted_non_null_count = 0
    usage_raw_present_count = 0

    for g in gens:
        grp = str(g["group"])
        in_tok_vals.append(g.get("in_tokens"))
        out_tok_vals.append(g.get("out_tokens"))
        think_tok_vals.append(g.get("thinking_tokens"))

        u_raw = g.get("usage_metadata_raw")
        if isinstance(u_raw, Mapping):
            usage_raw_present_count += 1
            raw_prompt_tok_vals.append(u_raw.get("prompt_token_count"))
            raw_cand_tok_vals.append(u_raw.get("candidates_token_count"))
            raw_thought_tok_vals.append(u_raw.get("thoughts_token_count"))
            raw_total_tok_vals.append(u_raw.get("total_token_count"))
        else:
            raw_prompt_tok_vals.append(None)
            raw_cand_tok_vals.append(None)
            raw_thought_tok_vals.append(None)
            raw_total_tok_vals.append(None)

        fr = str(g.get("finish_reason"))
        finish_overall[fr] += 1
        finish_by_group[grp][fr] += 1

        stored_tag_ok = bool(g.get("tag_ok"))
        if stored_tag_ok:
            tag_ok_stored_count += 1
        if g.get("extracted_submission") is not None:
            extracted_non_null_count += 1
        _, re_ok = _extract_tag_body(str(g.get("raw_text", "")))
        if re_ok:
            tag_ok_reextracted_count += 1
        if re_ok != stored_tag_ok:
            tag_ok_mismatch_count += 1

    audit = {
        "schema_version": "1.0.0",
        "experiment_phase": "CYCLE_3A_REPLAY_AND_SELECTION",
        "completeness": {
            "expected_tasks": 72,
            "expected_groups": list(EXPECTED_GROUPS),
            "expected_reps": [1, 2, 3],
            "expected_total_records": 432,
            "generations_count": len(gens),
            "scores_count": len(scores),
            "missing_generation_keys": len(missing_gen_keys),
            "missing_score_keys": len(missing_score_keys),
            "extra_generation_keys": len(extra_gen_keys),
            "extra_score_keys": len(extra_score_keys),
            "slot_or_hash_mismatches": hash_mismatches,
            "complete_1_to_1": (
                len(missing_gen_keys) == 0
                and len(missing_score_keys) == 0
                and len(extra_gen_keys) == 0
                and len(extra_score_keys) == 0
                and hash_mismatches == 0
            ),
        },
        "usage_fields": {
            "usage_metadata_raw_present_count": usage_raw_present_count,
            "in_tokens": _summarize_numeric_field(in_tok_vals),
            "out_tokens": _summarize_numeric_field(out_tok_vals),
            "thinking_tokens": _summarize_numeric_field(think_tok_vals),
            "raw_prompt_token_count": _summarize_numeric_field(raw_prompt_tok_vals),
            "raw_candidates_token_count": _summarize_numeric_field(raw_cand_tok_vals),
            "raw_thoughts_token_count": _summarize_numeric_field(raw_thought_tok_vals),
            "raw_total_token_count": _summarize_numeric_field(raw_total_tok_vals),
        },
        "finish_reason": {
            "overall": dict(sorted(finish_overall.items())),
            "by_group": {grp: dict(sorted(cnt.items())) for grp, cnt in finish_by_group.items()},
        },
        "submission_extraction": {
            "tag_ok_stored_count": tag_ok_stored_count,
            "tag_ok_reextracted_count": tag_ok_reextracted_count,
            "tag_ok_mismatch_count": tag_ok_mismatch_count,
            "extracted_submission_non_null_count": extracted_non_null_count,
        },
    }

    OUT_AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_AUDIT_PATH.write_bytes((json.dumps(audit, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return audit


def main() -> int:
    audit = run_audit()
    print(json.dumps(audit, ensure_ascii=False, indent=2))
    if not audit["completeness"]["complete_1_to_1"]:
        raise SystemExit(1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
