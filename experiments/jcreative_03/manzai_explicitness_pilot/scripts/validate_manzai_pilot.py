#!/usr/bin/env python3
"""Stage A local constraint and blind-isolation validator for JCREATIVE_03 Manzai Explicitness Pilot.

Zero API calls. Validates:
  1. Utterance count (18..26), alternating A/B speakers, exact speaker alignment across skeleton/M0/M1.
  2. Edit slot indices (2..3) and exact invariance of all non-edit utterances between M0 and M1.
  3. Total character length (500..800 target) and relative length diff <= 5% (else CONSTRAINT_FAILURE).
  4. Forbidden meta words absent from all dialogue lines.
  5. Strict allowlist validation of PUBLIC_BLIND pack and ChatGPT blind evaluation markdown.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from typing import Any

MIN_UTTERANCES = 18
MAX_UTTERANCES = 26
MIN_EDIT_SLOTS = 2
MAX_EDIT_SLOTS = 3
MIN_TOTAL_CHARS = 500
MAX_TOTAL_CHARS = 800
MAX_REL_LEN_DIFF = 0.05

FORBIDDEN_META_WORDS = (
    "ボケ",
    "ツッコミ",
    "伏線",
    "回収",
    "説明抑制",
    "M0",
    "M1",
)

PUBLIC_BLIND_ALLOWED_TOP_KEYS = frozenset(
    {"schema_version", "pack_id", "pair_count", "pairs"}
)
PUBLIC_BLIND_ALLOWED_PAIR_KEYS = frozenset(
    {"pair_id", "script_A", "script_B"}
)
PAIR_ID_RE = re.compile(r"^PAIR_[0-9]{2}_[0-9A-F]{8}$")

DEFAULT_BLIND_FORBIDDEN_TOKENS = (
    "M0_EXPLICIT",
    "M1_IMPLICIT",
    "EXPLICIT",
    "IMPLICIT",
    "work_key",
    "prototype_id",
    "assignment_key",
    "PRIVATE_KEY",
    "PRIVATE_SOURCE",
    "random_seed",
    "run_seed",
    "gemini-",
    "gemini_",
    "flash",
    "helium",
    "claude",
    "gpt-4",
    "gpt-5",
)


def normalized_dialogue_char_len(utterances: list[dict[str, Any]]) -> int:
    """Count non-whitespace characters across all utterance texts."""
    total = 0
    for utt in utterances:
        text = str(utt.get("text", ""))
        cleaned = re.sub(r"\s+", "", text)
        total += len(cleaned)
    return total


def _validate_utterance_list(
    utterances: Any,
    label: str,
    errors: list[str],
) -> list[str]:
    if not isinstance(utterances, list):
        errors.append(f"CONSTRAINT_FAILURE:{label}:utterances_not_list")
        return []
    n = len(utterances)
    if not (MIN_UTTERANCES <= n <= MAX_UTTERANCES):
        errors.append(
            f"CONSTRAINT_FAILURE:{label}:UTTERANCE_COUNT_OUT_OF_RANGE:{n}_not_in_{MIN_UTTERANCES}..{MAX_UTTERANCES}"
        )
    speakers: list[str] = []
    for idx, utt in enumerate(utterances):
        if not isinstance(utt, dict):
            errors.append(f"CONSTRAINT_FAILURE:{label}:utterance_{idx}_not_dict")
            speakers.append("?")
            continue
        spk = utt.get("speaker")
        txt = utt.get("text")
        if spk not in ("A", "B"):
            errors.append(f"CONSTRAINT_FAILURE:{label}:utterance_{idx}_invalid_speaker:{spk!r}")
            speakers.append("?")
        else:
            speakers.append(spk)
            if idx > 0 and speakers[idx - 1] in ("A", "B") and spk == speakers[idx - 1]:
                errors.append(
                    f"CONSTRAINT_FAILURE:{label}:NON_ALTERNATING_SPEAKER_AT_{idx}:{spk}"
                )
        if not isinstance(txt, str) or not txt.strip():
            errors.append(f"CONSTRAINT_FAILURE:{label}:utterance_{idx}_empty_text")
    return speakers


def validate_pair_constraints(
    skeleton_utterances: list[dict[str, Any]],
    m0_utterances: list[dict[str, Any]],
    m1_utterances: list[dict[str, Any]],
    edit_slot_indices: list[int],
) -> dict[str, Any]:
    """Validate an M0_EXPLICIT / M1_IMPLICIT manzai pair against all Stage A constraints."""
    errors: list[str] = []
    spk_skel = _validate_utterance_list(skeleton_utterances, "SKELETON", errors)
    spk_m0 = _validate_utterance_list(m0_utterances, "M0_EXPLICIT", errors)
    spk_m1 = _validate_utterance_list(m1_utterances, "M1_IMPLICIT", errors)

    if spk_m0 != spk_m1:
        errors.append("CONSTRAINT_FAILURE:SPEAKER_ORDER_MISMATCH_M0_VS_M1")
    if spk_skel and spk_m0 != spk_skel:
        errors.append("CONSTRAINT_FAILURE:SPEAKER_ORDER_MISMATCH_SKELETON_VS_M0")
    if spk_skel and spk_m1 != spk_skel:
        errors.append("CONSTRAINT_FAILURE:SPEAKER_ORDER_MISMATCH_SKELETON_VS_M1")

    if (
        not isinstance(edit_slot_indices, list)
        or not (MIN_EDIT_SLOTS <= len(edit_slot_indices) <= MAX_EDIT_SLOTS)
        or len(set(edit_slot_indices)) != len(edit_slot_indices)
        or any(type(i) is not int for i in edit_slot_indices)
    ):
        errors.append(
            f"CONSTRAINT_FAILURE:INVALID_EDIT_SLOT_INDICES:{edit_slot_indices!r}"
        )
        edit_set: set[int] = set()
    else:
        edit_set = set(edit_slot_indices)
        max_len = min(len(m0_utterances), len(m1_utterances)) if isinstance(m0_utterances, list) and isinstance(m1_utterances, list) else 0
        for idx in edit_slot_indices:
            if idx < 0 or idx >= max_len:
                errors.append(f"CONSTRAINT_FAILURE:EDIT_SLOT_OUT_OF_RANGE:{idx}")

    # Fixed utterances outside edit_slot_indices MUST match identically between M0 and M1 (and skeleton)
    if (
        isinstance(m0_utterances, list)
        and isinstance(m1_utterances, list)
        and len(m0_utterances) == len(m1_utterances)
    ):
        for idx in range(len(m0_utterances)):
            t0 = str(m0_utterances[idx].get("text", "")) if isinstance(m0_utterances[idx], dict) else ""
            t1 = str(m1_utterances[idx].get("text", "")) if isinstance(m1_utterances[idx], dict) else ""
            if idx not in edit_set:
                if t0 != t1:
                    errors.append(f"CONSTRAINT_FAILURE:FIXED_UTTERANCE_MISMATCH_AT_{idx}")
                if isinstance(skeleton_utterances, list) and idx < len(skeleton_utterances):
                    ts = str(skeleton_utterances[idx].get("text", "")) if isinstance(skeleton_utterances[idx], dict) else ""
                    if t0 != ts or t1 != ts:
                        errors.append(f"CONSTRAINT_FAILURE:FIXED_UTTERANCE_DRIFT_FROM_SKELETON_AT_{idx}")

        if edit_set:
            diff_edit_count = sum(
                1
                for idx in edit_set
                if idx < len(m0_utterances)
                and str(m0_utterances[idx].get("text", "")) != str(m1_utterances[idx].get("text", ""))
            )
            if diff_edit_count == 0:
                errors.append("CONSTRAINT_FAILURE:EDIT_SLOTS_IDENTICAL_M0_VS_M1")

    # Total length and relative diff <= 5%
    len_m0 = normalized_dialogue_char_len(m0_utterances) if isinstance(m0_utterances, list) else 0
    len_m1 = normalized_dialogue_char_len(m1_utterances) if isinstance(m1_utterances, list) else 0
    if not (MIN_TOTAL_CHARS <= len_m0 <= MAX_TOTAL_CHARS):
        errors.append(
            f"CONSTRAINT_FAILURE:M0_TOTAL_LEN_OUT_OF_RANGE:{len_m0}_not_in_{MIN_TOTAL_CHARS}..{MAX_TOTAL_CHARS}"
        )
    if not (MIN_TOTAL_CHARS <= len_m1 <= MAX_TOTAL_CHARS):
        errors.append(
            f"CONSTRAINT_FAILURE:M1_TOTAL_LEN_OUT_OF_RANGE:{len_m1}_not_in_{MIN_TOTAL_CHARS}..{MAX_TOTAL_CHARS}"
        )
    denom = max(len_m0, len_m1, 1)
    rel_diff = abs(len_m0 - len_m1) / denom
    if rel_diff > MAX_REL_LEN_DIFF:
        errors.append(
            f"CONSTRAINT_FAILURE:REL_LEN_DIFF_EXCEEDED:{rel_diff:.4f}>{MAX_REL_LEN_DIFF:.2f}"
        )

    # Forbidden meta words scan
    for cond_label, utts in (("M0_EXPLICIT", m0_utterances), ("M1_IMPLICIT", m1_utterances)):
        if not isinstance(utts, list):
            continue
        for idx, utt in enumerate(utts):
            txt = str(utt.get("text", "")) if isinstance(utt, dict) else ""
            for bad in FORBIDDEN_META_WORDS:
                if bad in txt:
                    errors.append(
                        f"CONSTRAINT_FAILURE:FORBIDDEN_META_WORD:{cond_label}:idx={idx}:word={bad}"
                    )

    passed = len(errors) == 0
    return {
        "passed": passed,
        "status": "PASS" if passed else "CONSTRAINT_FAILURE",
        "errors": errors,
        "metrics": {
            "utterance_count_m0": len(m0_utterances) if isinstance(m0_utterances, list) else 0,
            "utterance_count_m1": len(m1_utterances) if isinstance(m1_utterances, list) else 0,
            "char_len_m0": len_m0,
            "char_len_m1": len_m1,
            "relative_length_diff": round(rel_diff, 6),
            "edit_slot_count": len(edit_set),
        },
    }


def validate_public_blind_pack(
    pack_doc: Any,
    markdown_text: str = "",
    extra_forbidden_tokens: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Strict allowlist and leak scan for PUBLIC_BLIND outputs (JSON + ChatGPT Markdown)."""
    errors: list[str] = []
    if not isinstance(pack_doc, dict):
        return {"passed": False, "errors": ["BLIND_LEAK:pack_not_dict"]}

    extra_top = set(pack_doc.keys()) - PUBLIC_BLIND_ALLOWED_TOP_KEYS
    if extra_top:
        errors.append(f"BLIND_LEAK:DISALLOWED_TOP_KEYS:{sorted(extra_top)}")

    pairs = pack_doc.get("pairs")
    if not isinstance(pairs, list) or len(pairs) == 0:
        errors.append("BLIND_LEAK:pairs_missing_or_empty")
    else:
        seen_ids: set[str] = set()
        for idx, pair in enumerate(pairs):
            if not isinstance(pair, dict):
                errors.append(f"BLIND_LEAK:pair_{idx}_not_dict")
                continue
            extra_p = set(pair.keys()) - PUBLIC_BLIND_ALLOWED_PAIR_KEYS
            missing_p = PUBLIC_BLIND_ALLOWED_PAIR_KEYS - set(pair.keys())
            if extra_p:
                errors.append(f"BLIND_LEAK:DISALLOWED_PAIR_KEYS[{idx}]:{sorted(extra_p)}")
            if missing_p:
                errors.append(f"BLIND_LEAK:MISSING_PAIR_KEYS[{idx}]:{sorted(missing_p)}")
            pid = pair.get("pair_id")
            if not isinstance(pid, str) or not PAIR_ID_RE.fullmatch(pid):
                errors.append(f"BLIND_LEAK:INVALID_ANONYMOUS_PAIR_ID[{idx}]:{pid!r}")
            elif pid in seen_ids:
                errors.append(f"BLIND_LEAK:DUPLICATE_PAIR_ID:{pid}")
            else:
                seen_ids.add(pid)
            for s_key in ("script_A", "script_B"):
                s_val = pair.get(s_key)
                if not isinstance(s_val, str) or not s_val.strip():
                    errors.append(f"BLIND_LEAK:EMPTY_{s_key}[{idx}]")

    serialized = json.dumps(pack_doc, ensure_ascii=False)
    combined_lower = (serialized + "\n" + markdown_text).lower()
    forbidden = list(DEFAULT_BLIND_FORBIDDEN_TOKENS)
    if extra_forbidden_tokens:
        forbidden.extend(t for t in extra_forbidden_tokens if isinstance(t, str) and t.strip())

    for tok in forbidden:
        if tok.lower() in combined_lower:
            errors.append(f"BLIND_LEAK:FORBIDDEN_TOKEN_DETECTED:{tok}")

    return {"passed": len(errors) == 0, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate JCREATIVE_03 Manzai Pilot blind pack.")
    parser.add_argument("--blind-pack", type=str, required=True, help="Path to blind_pack_public.json")
    parser.add_argument("--blind-md", type=str, default="", help="Optional path to chatgpt_blind_eval_pack.md")
    args = parser.parse_args(argv)

    pack_path = pathlib.Path(args.blind_pack)
    pack_doc = json.loads(pack_path.read_text(encoding="utf-8"))
    md_text = pathlib.Path(args.blind_md).read_text(encoding="utf-8") if args.blind_md else ""
    res = validate_public_blind_pack(pack_doc, markdown_text=md_text)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
