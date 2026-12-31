#!/usr/bin/env python3
"""Deterministic stimulus builder, validator, and read-only lock verifier for JCREATIVE_02 Phase 2c V5.2.

Enforces:
  - WP-AB: fixed skeleton + minimal edit, zero I x D dedicated diff
  - WP-AC: 160..240 chars, within-proto <= 10, matched I/D pairs <= 5, pop means <= 5.0, Delta_L_ID == 0
  - WP-AD, WP-AG, WP-AN: approved_fact_index_v5_1.json reference integrity, localized proposition
    mapping (sentence_id, span_start, span_end, slot_type), single-sentence span containment,
    exact puzzle[span_start:span_end] == exact_span, HIGH_ONLY alignment with I_SLOT range,
    per-sentence local coverage, STYLE_ONLY whitelist
  - WP-AI & WP-AO: derived metadata integrity and Gate S2 approval manifest verification bound
    to real stage3a_evidence & revision_history files (SHA-256 + 8/8 & 32/32 re-evaluation + series match)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
BASE_DIR = SCRIPT_DIR.parent
APPROVED_FACT_INDEX_PATH = BASE_DIR / "specs" / "approved_fact_index_v5_1.json"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import payload_sanitizer_v4  # noqa: E402
import stage3a_gate_v5  # noqa: E402

EXPERIMENT_ID = "JCREATIVE_02_PHASE2C_V5_0"
REVISION = "FIXED_SKELETON_MINIMAL_EDIT_AND_DUAL_PREREGISTRATION"
RELEASE_TAG = "V5_4_TERMINAL_STATUS_AND_HISTORY_RECONCILIATION"
SKELETON_SCHEMA_VERSION = "JCREATIVE_02_PHASE2C_V5_0_SKELETON_SPEC"
STIMULUS_LOCK_SCHEMA_VERSION = "JCREATIVE_02_PHASE2C_V5_0_STIMULUS_LOCK"
APPROVED_FACT_INDEX_SCHEMA_VERSION = "JCREATIVE_02_PHASE2C_V5_1_APPROVED_FACT_INDEX"
GATE_S2_MANIFEST_SCHEMA_VERSION = "JCREATIVE_02_PHASE2C_V5_1_GATE_S2_APPROVAL_MANIFEST"

EXPECTED_PROTOTYPES = [f"P2_U0{i}" for i in range(1, 9)]
CONDITIONS = [
    "C00_I_HIGH_D_OFF",
    "C01_I_HIGH_D_ON",
    "C10_I_LOW_D_OFF",
    "C11_I_LOW_D_ON",
]
CONDITION_FACTORS = {
    "C00_I_HIGH_D_OFF": ("HIGH", "OFF"),
    "C01_I_HIGH_D_ON": ("HIGH", "ON"),
    "C10_I_LOW_D_OFF": ("LOW", "OFF"),
    "C11_I_LOW_D_ON": ("LOW", "ON"),
}

PUZZLE_LEN_MIN = 160
PUZZLE_LEN_MAX = 240
PUZZLE_LEN_RECOMMENDED_CENTER = 200
WITHIN_PROTO_MAX_DIFF = 10
MATCHED_I_PAIR_MAX_DIFF = 5
MATCHED_D_PAIR_MAX_DIFF = 5
POPULATION_MEAN_DELTA_I_MAX = 5.0
POPULATION_MEAN_DELTA_D_MAX = 5.0
MIN_SUBSTANTIVE_SPAN_CHARS = 4

ALLOWED_MAPPING_SCOPES = {"COMMON", "HIGH_ONLY", "STYLE_ONLY"}
ALLOWED_SLOT_TYPES = {"BASE", "I_SLOT", "D_SLOT", "QUESTION"}
REQUIRED_MAPPING_FIELDS = (
    "clause_id",
    "source_fact_id",
    "scope",
    "condition",
    "exact_span",
    "sentence_id",
    "span_start",
    "span_end",
    "slot_type",
    "semantic_change",
    "causal_hint_risk",
    "reviewer_decision",
)
ALLOWED_PROTOTYPE_KEYS = {
    "prototype_id",
    "base_segments",
    "information_slots",
    "emotion_slots",
    "fixed_question",
    "truth_variants",
    "assembly_order",
    "clause_to_approved_fact_mapping",
}
GATE_S2_REQUIRED_FIELDS = (
    "schema_version",
    "experiment_id",
    "gate_s0_bundle_sha256",
    "skeleton_sha256",
    "approved_fact_index_sha256",
    "work_sha256_map",
    "stimulus_bundle_sha256",
    "accepted_round_id",
    "accepted_revision",
    "stage3a_evidence_sha256",
    "revision_history_sha256",
    "gate_s2_decision",
    "approved_for_gate_e",
)
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
PUNCT_AND_WS_RE = re.compile(r"[\s。、．，！？!?,.\-・（）()「」『』]+")
SENTENCE_TOKEN_RE = re.compile(r"[^。！？!?]+[。！？!?]*")


class StimulusValidationError(ValueError):
    """Raised when a V5.0..V5.2 skeleton spec or stimulus lock violates WP-AB..WP-AO or SHA-256."""


def normalized_char_len(text: str) -> int:
    """Unicode codepoint count after LF normalization and strip()."""
    return len(text.replace("\r\n", "\n").replace("\r", "\n").strip())


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_canonical_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def load_approved_fact_index(
    index_path: pathlib.Path = APPROVED_FACT_INDEX_PATH,
) -> dict[str, Any]:
    """Load specs/approved_fact_index_v5_1.json and build fast lookup tables."""
    if not index_path.is_file():
        raise StimulusValidationError(f"APPROVED_FACT_INDEX_NOT_FOUND: {index_path}")
    raw = index_path.read_bytes()
    doc = json.loads(raw.decode("utf-8"))
    if doc.get("schema_version") != APPROVED_FACT_INDEX_SCHEMA_VERSION:
        raise StimulusValidationError(
            f"APPROVED_FACT_INDEX_INVALID_SCHEMA: {doc.get('schema_version')!r}"
        )
    facts_by_id: dict[str, dict[str, Any]] = {}
    high_only_ids_by_proto: dict[str, set[str]] = {pid: set() for pid in EXPECTED_PROTOTYPES}
    common_ids_by_proto: dict[str, set[str]] = {pid: set() for pid in EXPECTED_PROTOTYPES}

    for entry in doc.get("facts", []):
        sfid = entry["source_fact_id"]
        pid = entry["prototype_id"]
        scope = entry["scope"]
        facts_by_id[sfid] = entry
        if scope == "HIGH_ONLY" and pid in high_only_ids_by_proto:
            high_only_ids_by_proto[pid].add(sfid)
        elif scope == "COMMON" and pid in common_ids_by_proto:
            common_ids_by_proto[pid].add(sfid)

    style_only_ids = {
        e["source_fact_id"]
        for e in doc.get("style_only_allowed_ids", [])
        if isinstance(e, dict) and e.get("scope") == "STYLE_ONLY" and isinstance(e.get("source_fact_id"), str)
    }
    return {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "doc": doc,
        "facts_by_id": facts_by_id,
        "high_only_ids_by_proto": high_only_ids_by_proto,
        "common_ids_by_proto": common_ids_by_proto,
        "style_only_ids": style_only_ids,
    }


def _default_assembly_order(num_base_segments: int) -> list[str]:
    if num_base_segments == 1:
        return ["base:0", "info", "emotion", "question"]
    order = ["base:0", "info"]
    for idx in range(1, num_base_segments):
        order.append(f"base:{idx}")
    order.extend(["emotion", "question"])
    return order


def _validate_assembly_order(order: Any, num_base_segments: int, pid: str) -> list[str]:
    if not isinstance(order, list) or not order:
        raise StimulusValidationError(f"{pid}: assembly_order must be a non-empty list")
    expected_tokens = {f"base:{i}" for i in range(num_base_segments)} | {"info", "emotion", "question"}
    if len(order) != len(expected_tokens) or set(order) != expected_tokens:
        raise StimulusValidationError(
            f"{pid}: assembly_order must contain each of {sorted(expected_tokens)} exactly once"
        )
    if order[-1] != "question":
        raise StimulusValidationError(f"{pid}: assembly_order must end with 'question'")
    return list(order)


def _assemble_single_puzzle_with_ranges(
    base_segments: list[str],
    info_text: str,
    emotion_text: str,
    fixed_question: str,
    assembly_order: list[str],
) -> tuple[str, dict[str, list[int]]]:
    parts: list[str] = []
    slot_ranges: dict[str, list[int]] = {}
    pos = 0
    for tok in assembly_order:
        if tok == "info":
            seg = info_text
            slot_ranges["I_SLOT"] = [pos, pos + len(seg)]
        elif tok == "emotion":
            seg = emotion_text
            slot_ranges["D_SLOT"] = [pos, pos + len(seg)]
        elif tok == "question":
            seg = fixed_question
            slot_ranges["QUESTION"] = [pos, pos + len(seg)]
        elif tok.startswith("base:"):
            idx = int(tok.split(":", 1)[1])
            seg = base_segments[idx]
        else:
            raise StimulusValidationError(f"Unknown assembly token: {tok!r}")
        parts.append(seg)
        pos += len(seg)
    return "".join(parts), slot_ranges


def _assemble_single_puzzle(
    base_segments: list[str],
    info_text: str,
    emotion_text: str,
    fixed_question: str,
    assembly_order: list[str],
) -> str:
    txt, _ = _assemble_single_puzzle_with_ranges(
        base_segments, info_text, emotion_text, fixed_question, assembly_order
    )
    return txt


def split_sentences_with_offsets(puzzle: str) -> list[dict[str, Any]]:
    """Split puzzle into sequential single sentences with exact [start, end) character offsets."""
    out: list[dict[str, Any]] = []
    for m in SENTENCE_TOKEN_RE.finditer(puzzle):
        text = m.group(0)
        if text.strip():
            out.append(
                {
                    "sentence_id": len(out),
                    "start": m.start(),
                    "end": m.end(),
                    "text": text,
                }
            )
    return out


def compute_work_digests(
    prototype_id: str,
    condition_id: str,
    puzzle: str,
    truth: str,
    mapping: list[dict[str, Any]],
) -> dict[str, Any]:
    puzzle_sha = sha256_text(puzzle)
    truth_sha = sha256_text(truth)
    work_core = {
        "prototype_id": prototype_id,
        "condition_id": condition_id,
        "puzzle": puzzle,
        "truth": truth,
        "clause_to_approved_fact_mapping": mapping,
    }
    work_sha = sha256_canonical_json(work_core)
    return {
        "puzzle_char_len": normalized_char_len(puzzle),
        "truth_char_len": normalized_char_len(truth),
        "puzzle_sha256": puzzle_sha,
        "truth_sha256": truth_sha,
        "work_sha256": work_sha,
    }


def compute_bundle_sha256(
    skeleton_sha256: str,
    work_sha256_map: dict[str, str],
) -> str:
    hasher = hashlib.sha256()
    hasher.update(f"skeleton:{skeleton_sha256}\n".encode("utf-8"))
    for wk in sorted(work_sha256_map.keys()):
        hasher.update(f"{wk}:{work_sha256_map[wk]}\n".encode("utf-8"))
    return hasher.hexdigest()


def validate_clause_mapping_for_work(
    pid: str,
    cond: str,
    puzzle: str,
    mapping: Any,
    errors: list[str],
    fact_index: dict[str, Any] | None = None,
    fixed_question: str | None = None,
    slot_ranges: dict[str, list[int]] | None = None,
) -> None:
    """Validate WP-AD, WP-AG, and WP-AN localized proposition mapping integrity."""
    if not isinstance(mapping, list) or len(mapping) == 0:
        errors.append(f"{pid}__{cond}: clause_to_approved_fact_mapping must be a non-empty list")
        return

    idx_obj = fact_index if fact_index is not None else load_approved_fact_index()
    facts_by_id: dict[str, dict[str, Any]] = idx_obj["facts_by_id"]
    style_only_ids: set[str] = idx_obj["style_only_ids"]
    req_high_ids: set[str] = idx_obj["high_only_ids_by_proto"].get(pid, set())

    sentences = split_sentences_with_offsets(puzzle)
    question_sent_ids: set[int] = set()
    if fixed_question and sentences:
        fq = fixed_question.strip()
        if sentences[-1]["text"].strip() == fq:
            question_sent_ids.add(sentences[-1]["sentence_id"])
    elif slot_ranges and "QUESTION" in slot_ranges and sentences:
        qs, qe = slot_ranges["QUESTION"]
        for s in sentences:
            if s["start"] >= qs and s["end"] <= qe:
                question_sent_ids.add(s["sentence_id"])
    elif sentences and sentences[-1]["text"].rstrip("。！？!?").endswith(("だろうか", "でしょうか", "のか", "なぜか")):
        question_sent_ids.add(sentences[-1]["sentence_id"])

    i_slot_range = slot_ranges.get("I_SLOT") if isinstance(slot_ranges, dict) else None

    seen_clause_ids: set[str] = set()
    covered_high_ids: set[str] = set()
    covered_sentence_ids: set[int] = set()
    common_count = 0
    is_low = "_I_LOW_" in cond
    is_high = "_I_HIGH_" in cond

    for idx, entry in enumerate(mapping):
        prefix = f"{pid}__{cond}:mapping[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{prefix}: entry must be dict")
            continue
        for req in REQUIRED_MAPPING_FIELDS:
            if req not in entry:
                errors.append(f"{prefix}: missing required field '{req}'")

        cid = entry.get("clause_id")
        if not isinstance(cid, str) or not cid.strip():
            errors.append(f"{prefix}: clause_id must be non-empty str")
        elif cid in seen_clause_ids:
            errors.append(f"{prefix}: duplicate clause_id '{cid}'")
        else:
            seen_clause_ids.add(cid)

        sfid = entry.get("source_fact_id")
        scope = entry.get("scope")
        if scope not in ALLOWED_MAPPING_SCOPES:
            errors.append(f"{prefix}: invalid scope {scope!r}")
        elif is_low and scope == "HIGH_ONLY":
            errors.append(f"{prefix}: HIGH_ONLY scope forbidden in I_LOW condition")

        if not isinstance(sfid, str) or not sfid.strip():
            errors.append(f"{prefix}: source_fact_id must be non-empty str")
        elif scope == "STYLE_ONLY":
            if sfid not in style_only_ids:
                errors.append(
                    f"{prefix}: INVALID_STYLE_ONLY_FACT_ID: {sfid!r} not in {sorted(style_only_ids)}"
                )
        elif scope in ("COMMON", "HIGH_ONLY"):
            fentry = facts_by_id.get(sfid)
            if fentry is None:
                errors.append(f"{prefix}: UNREGISTERED_SOURCE_FACT_ID: {sfid!r}")
            else:
                if fentry["prototype_id"] != pid:
                    errors.append(
                        f"{prefix}: CROSS_PROTOTYPE_SOURCE_FACT_ID: {sfid!r} belongs to {fentry['prototype_id']}"
                    )
                if fentry["scope"] != scope:
                    errors.append(
                        f"{prefix}: SOURCE_FACT_SCOPE_MISMATCH: {sfid!r} has scope {fentry['scope']} != {scope}"
                    )
                if scope == "HIGH_ONLY":
                    covered_high_ids.add(sfid)
                elif scope == "COMMON":
                    common_count += 1

        mcond = entry.get("condition")
        if mcond != cond:
            errors.append(f"{prefix}: condition mismatch {mcond!r} != {cond!r}")

        slot_type = entry.get("slot_type")
        if slot_type not in ALLOWED_SLOT_TYPES:
            errors.append(f"{prefix}: INVALID_SLOT_TYPE: {slot_type!r}")

        sent_id = entry.get("sentence_id")
        s_start = entry.get("span_start")
        s_end = entry.get("span_end")
        sent_ok = type(sent_id) is int and 0 <= sent_id < len(sentences)
        if not sent_ok:
            errors.append(f"{prefix}: INVALID_SENTENCE_ID: {sent_id!r} not in 0..{len(sentences) - 1}")

        range_ok = (
            type(s_start) is int
            and type(s_end) is int
            and 0 <= s_start < s_end <= len(puzzle)
        )
        if not range_ok:
            errors.append(f"{prefix}: INVALID_SPAN_RANGE: [{s_start!r}, {s_end!r}) for len={len(puzzle)}")

        span = entry.get("exact_span")
        span_valid = False
        if not isinstance(span, str) or span == "":
            errors.append(f"{prefix}: exact_span must be non-empty str")
        elif not span.strip():
            errors.append(f"{prefix}: EXACT_SPAN_WHITESPACE_ONLY")
        else:
            substantive = PUNCT_AND_WS_RE.sub("", span)
            if len(substantive) < MIN_SUBSTANTIVE_SPAN_CHARS:
                errors.append(
                    f"{prefix}: EXACT_SPAN_TOO_SHORT_OR_FORMAL: substantive_len={len(substantive)}<{MIN_SUBSTANTIVE_SPAN_CHARS}"
                )
            elif span not in puzzle:
                errors.append(f"{prefix}: EXACT_SPAN_NOT_IN_PUZZLE: {span!r}")
            else:
                span_valid = True

        if span_valid and range_ok:
            if puzzle[s_start:s_end] != span:
                errors.append(
                    f"{prefix}: SPAN_OFFSET_MISMATCH: puzzle[{s_start}:{s_end}] != exact_span"
                )
            elif sent_ok:
                target_sent = sentences[sent_id]
                if not (target_sent["start"] <= s_start and s_end <= target_sent["end"]):
                    errors.append(
                        f"{prefix}: SPAN_EXCEEDS_SINGLE_SENTENCE: [{s_start},{s_end}) not within sentence {sent_id} [{target_sent['start']},{target_sent['end']})"
                    )
                else:
                    covered_sentence_ids.add(sent_id)

        # WP-AN: HIGH_ONLY mapping must have slot_type == I_SLOT and lie within information_slots["HIGH"] range
        if scope == "HIGH_ONLY":
            if slot_type != "I_SLOT":
                errors.append(f"{prefix}: HIGH_ONLY_SLOT_TYPE_MISMATCH: {slot_type!r} != 'I_SLOT'")
            if range_ok and i_slot_range is not None:
                istart, iend = i_slot_range
                if not (istart <= s_start and s_end <= iend):
                    errors.append(
                        f"{prefix}: HIGH_ONLY_OUTSIDE_I_SLOT_RANGE: [{s_start},{s_end}) not within I_SLOT [{istart},{iend})"
                    )

        if type(entry.get("semantic_change")) is not bool or entry.get("semantic_change") is not False:
            errors.append(f"{prefix}: semantic_change must be False")
        if type(entry.get("causal_hint_risk")) is not bool or entry.get("causal_hint_risk") is not False:
            errors.append(f"{prefix}: causal_hint_risk must be False")
        if entry.get("reviewer_decision") != "PASS":
            errors.append(f"{prefix}: reviewer_decision must be 'PASS'")

    if common_count == 0:
        errors.append(f"{pid}__{cond}: MISSING_COMMON_FACT_MAPPING: at least 1 COMMON mapping required")

    if is_high:
        missing_high = sorted(req_high_ids - covered_high_ids)
        if missing_high:
            errors.append(
                f"{pid}__{cond}: MISSING_HIGH_ONLY_FACT_MAPPING: missing {missing_high}"
            )

    # WP-AN: Every non-question single sentence must have at least 1 valid localized mapping
    for s in sentences:
        sid = s["sentence_id"]
        if sid in question_sent_ids:
            continue
        if sid not in covered_sentence_ids:
            errors.append(
                f"{pid}__{cond}: UNCOVERED_PROPOSITION_SENTENCE[{sid}]: {s['text'][:24]!r}"
            )


def compute_and_validate_length_diagnostics(
    works_by_key: dict[str, dict[str, Any]],
    errors: list[str],
) -> dict[str, Any]:
    per_proto: dict[str, dict[str, Any]] = {}
    delta_i_vals: list[float] = []
    delta_d_vals: list[float] = []
    delta_id_vals: list[float] = []

    for pid in EXPECTED_PROTOTYPES:
        lens: dict[str, int] = {}
        missing = False
        for cond in CONDITIONS:
            wk = f"{pid}__{cond}"
            w = works_by_key.get(wk)
            if not isinstance(w, dict) or not isinstance(w.get("puzzle"), str):
                errors.append(f"{wk}: missing puzzle for length diagnostics")
                missing = True
                continue
            plen = normalized_char_len(w["puzzle"])
            lens[cond] = plen
            if not (PUZZLE_LEN_MIN <= plen <= PUZZLE_LEN_MAX):
                errors.append(
                    f"{wk}: PUZZLE_LEN_OUT_OF_RANGE: {plen} not in [{PUZZLE_LEN_MIN}, {PUZZLE_LEN_MAX}]"
                )
        if missing:
            continue

        l00 = lens["C00_I_HIGH_D_OFF"]
        l01 = lens["C01_I_HIGH_D_ON"]
        l10 = lens["C10_I_LOW_D_OFF"]
        l11 = lens["C11_I_LOW_D_ON"]

        proto_range = max(lens.values()) - min(lens.values())
        pair_i_off = abs(l00 - l10)
        pair_i_on = abs(l01 - l11)
        pair_d_high = abs(l01 - l00)
        pair_d_low = abs(l11 - l10)
        delta_l_i = ((l00 + l01) / 2.0) - ((l10 + l11) / 2.0)
        delta_l_d = ((l01 + l11) / 2.0) - ((l00 + l10) / 2.0)
        delta_l_id = (l01 - l00) - (l11 - l10)

        if proto_range > WITHIN_PROTO_MAX_DIFF:
            errors.append(
                f"{pid}: WITHIN_PROTO_LENGTH_DIFF_EXCEEDED: {proto_range} > {WITHIN_PROTO_MAX_DIFF}"
            )
        if pair_i_off > MATCHED_I_PAIR_MAX_DIFF:
            errors.append(
                f"{pid}: MATCHED_I_PAIR_DIFF_EXCEEDED(D_OFF): {pair_i_off} > {MATCHED_I_PAIR_MAX_DIFF}"
            )
        if pair_i_on > MATCHED_I_PAIR_MAX_DIFF:
            errors.append(
                f"{pid}: MATCHED_I_PAIR_DIFF_EXCEEDED(D_ON): {pair_i_on} > {MATCHED_I_PAIR_MAX_DIFF}"
            )
        if pair_d_high > MATCHED_D_PAIR_MAX_DIFF:
            errors.append(
                f"{pid}: MATCHED_D_PAIR_DIFF_EXCEEDED(I_HIGH): {pair_d_high} > {MATCHED_D_PAIR_MAX_DIFF}"
            )
        if pair_d_low > MATCHED_D_PAIR_MAX_DIFF:
            errors.append(
                f"{pid}: MATCHED_D_PAIR_DIFF_EXCEEDED(I_LOW): {pair_d_low} > {MATCHED_D_PAIR_MAX_DIFF}"
            )
        if delta_l_id != 0:
            errors.append(f"{pid}: LENGTH_INTERACTION_NONZERO: Delta_L_ID={delta_l_id} != 0")

        delta_i_vals.append(delta_l_i)
        delta_d_vals.append(delta_l_d)
        delta_id_vals.append(float(delta_l_id))
        per_proto[pid] = {
            "lengths": lens,
            "within_prototype_range": proto_range,
            "matched_i_pair_diff_d_off": pair_i_off,
            "matched_i_pair_diff_d_on": pair_i_on,
            "matched_d_pair_diff_i_high": pair_d_high,
            "matched_d_pair_diff_i_low": pair_d_low,
            "Delta_L_I": delta_l_i,
            "Delta_L_D": delta_l_d,
            "Delta_L_ID": delta_l_id,
        }

    mean_i = (sum(delta_i_vals) / len(delta_i_vals)) if delta_i_vals else 0.0
    mean_d = (sum(delta_d_vals) / len(delta_d_vals)) if delta_d_vals else 0.0
    mean_id = (sum(delta_id_vals) / len(delta_id_vals)) if delta_id_vals else 0.0

    if delta_i_vals and abs(mean_i) > POPULATION_MEAN_DELTA_I_MAX:
        errors.append(
            f"POPULATION_MEAN_DELTA_L_I_EXCEEDED: abs({mean_i:.4f}) > {POPULATION_MEAN_DELTA_I_MAX}"
        )
    if delta_d_vals and abs(mean_d) > POPULATION_MEAN_DELTA_D_MAX:
        errors.append(
            f"POPULATION_MEAN_DELTA_L_D_EXCEEDED: abs({mean_d:.4f}) > {POPULATION_MEAN_DELTA_D_MAX}"
        )
    if delta_id_vals and mean_id != 0.0:
        errors.append(f"POPULATION_MEAN_DELTA_L_ID_NONZERO: {mean_id:.4f} != 0.0")

    return {
        "per_prototype": per_proto,
        "population_mean_Delta_L_I": mean_i,
        "population_mean_Delta_L_D": mean_d,
        "population_mean_Delta_L_ID": mean_id,
    }


def verify_four_condition_differential_independence(
    pid: str,
    base_segments: list[str],
    information_slots: dict[str, str],
    emotion_slots: dict[str, str],
    fixed_question: str,
    assembly_order: list[str],
    assembled_puzzles: dict[str, str],
    errors: list[str],
) -> None:
    """Verify WP-AB structural differential independence across all 4 conditions."""
    p00 = assembled_puzzles["C00_I_HIGH_D_OFF"]
    p01 = assembled_puzzles["C01_I_HIGH_D_ON"]
    p10 = assembled_puzzles["C10_I_LOW_D_OFF"]
    p11 = assembled_puzzles["C11_I_LOW_D_ON"]

    if information_slots["HIGH"] == information_slots["LOW"]:
        errors.append(f"{pid}: DIFFERENTIAL_INDEPENDENCE_ERROR: information_slots HIGH and LOW are identical")
    if emotion_slots["ON"] == emotion_slots["OFF"]:
        errors.append(f"{pid}: DIFFERENTIAL_INDEPENDENCE_ERROR: emotion_slots ON and OFF are identical")

    for cond_a, cond_b, swap_slot, val_a, val_b in (
        ("C00_I_HIGH_D_OFF", "C01_I_HIGH_D_ON", "emotion", emotion_slots["OFF"], emotion_slots["ON"]),
        ("C10_I_LOW_D_OFF", "C11_I_LOW_D_ON", "emotion", emotion_slots["OFF"], emotion_slots["ON"]),
        ("C00_I_HIGH_D_OFF", "C10_I_LOW_D_OFF", "info", information_slots["HIGH"], information_slots["LOW"]),
        ("C01_I_HIGH_D_ON", "C11_I_LOW_D_ON", "info", information_slots["HIGH"], information_slots["LOW"]),
    ):
        fa_i, fa_d = CONDITION_FACTORS[cond_a]
        expected_a = _assemble_single_puzzle(
            base_segments,
            information_slots[fa_i],
            emotion_slots[fa_d],
            fixed_question,
            assembly_order,
        )
        if assembled_puzzles[cond_a] != expected_a:
            errors.append(f"{pid}: NON_SLOT_DIFF_DETECTED:{cond_a}")

        idx_slot = assembly_order.index(swap_slot)
        prefix_tokens = assembly_order[:idx_slot]
        suffix_tokens = assembly_order[idx_slot + 1 :]
        prefix_a = _assemble_single_puzzle(
            base_segments, information_slots[fa_i], emotion_slots[fa_d], fixed_question, prefix_tokens
        )
        suffix_a = _assemble_single_puzzle(
            base_segments, information_slots[fa_i], emotion_slots[fa_d], fixed_question, suffix_tokens
        )
        if assembled_puzzles[cond_a] != prefix_a + val_a + suffix_a:
            errors.append(f"{pid}: SLOT_BOUNDARY_MISMATCH:{cond_a}:{swap_slot}")
        if assembled_puzzles[cond_b] != prefix_a + val_b + suffix_a:
            errors.append(f"{pid}: IXD_OR_NON_SLOT_DIFF_DETECTED:{cond_a}_vs_{cond_b}:{swap_slot}")

    if (normalized_char_len(p01) - normalized_char_len(p00)) != (
        normalized_char_len(p11) - normalized_char_len(p10)
    ):
        errors.append(f"{pid}: ALGEBRAIC_LENGTH_INTERACTION_VIOLATION")


def build_locked_stimulus_bundle(
    skeleton_spec: dict[str, Any],
    expected_prototypes_v3: dict[str, dict[str, Any]] | None = None,
    fact_index: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically build and strictly validate the 32-work V5.2 stimulus lock bundle."""
    errors: list[str] = []
    if not isinstance(skeleton_spec, dict):
        raise StimulusValidationError("skeleton_spec must be a dict")
    if skeleton_spec.get("schema_version") != SKELETON_SCHEMA_VERSION:
        errors.append(
            f"Invalid skeleton schema_version: {skeleton_spec.get('schema_version')!r} != {SKELETON_SCHEMA_VERSION!r}"
        )
    if skeleton_spec.get("experiment_id") != EXPERIMENT_ID:
        errors.append(
            f"Invalid skeleton experiment_id: {skeleton_spec.get('experiment_id')!r} != {EXPERIMENT_ID!r}"
        )

    idx_obj = fact_index if fact_index is not None else load_approved_fact_index()

    raw_protos = skeleton_spec.get("prototypes")
    if not isinstance(raw_protos, list):
        raise StimulusValidationError("skeleton_spec.prototypes must be a list of 8 prototypes")
    pids = [p.get("prototype_id") for p in raw_protos if isinstance(p, dict)]
    if pids != EXPECTED_PROTOTYPES:
        errors.append(f"Prototype IDs must match {EXPECTED_PROTOTYPES}, got {pids}")

    works_list: list[dict[str, Any]] = []
    works_by_key: dict[str, dict[str, Any]] = {}
    work_sha256_map: dict[str, str] = {}

    for pentry in raw_protos:
        if not isinstance(pentry, dict):
            errors.append("prototype entry must be dict")
            continue
        pid = str(pentry.get("prototype_id", "UNKNOWN"))
        extra_keys = set(pentry.keys()) - ALLOWED_PROTOTYPE_KEYS
        if extra_keys:
            errors.append(
                f"{pid}: FORBIDDEN_IXD_OR_EXTRA_KEYS_IN_SKELETON: {sorted(extra_keys)}"
            )

        base_segments = pentry.get("base_segments")
        if (
            not isinstance(base_segments, list)
            or not base_segments
            or any(not isinstance(s, str) for s in base_segments)
        ):
            errors.append(f"{pid}: base_segments must be a non-empty list[str]")
            continue

        info_slots = pentry.get("information_slots")
        if (
            not isinstance(info_slots, dict)
            or set(info_slots.keys()) != {"HIGH", "LOW"}
            or any(not isinstance(v, str) for v in info_slots.values())
        ):
            errors.append(f"{pid}: information_slots must have exact keys {{'HIGH', 'LOW'}} with str values")
            continue

        emotion_slots = pentry.get("emotion_slots")
        if (
            not isinstance(emotion_slots, dict)
            or set(emotion_slots.keys()) != {"ON", "OFF"}
            or any(not isinstance(v, str) for v in emotion_slots.values())
        ):
            errors.append(f"{pid}: emotion_slots must have exact keys {{'ON', 'OFF'}} with str values")
            continue

        fixed_question = pentry.get("fixed_question")
        if not isinstance(fixed_question, str) or not fixed_question.strip():
            errors.append(f"{pid}: fixed_question must be non-empty str")
            continue

        truth_variants = pentry.get("truth_variants")
        if (
            not isinstance(truth_variants, dict)
            or set(truth_variants.keys()) != {"ON", "OFF"}
            or any(not isinstance(v, str) or not v.strip() for v in truth_variants.values())
        ):
            errors.append(f"{pid}: truth_variants must have exact keys {{'ON', 'OFF'}} with non-empty str values")
            continue
        if truth_variants["ON"] == truth_variants["OFF"]:
            errors.append(f"{pid}: truth_variants ON and OFF must differ")

        if expected_prototypes_v3 is not None and pid in expected_prototypes_v3:
            v3p = expected_prototypes_v3[pid]
            if truth_variants["OFF"] != v3p["shared_truth_d_off"]:
                errors.append(f"{pid}: truth_variants.OFF mismatches immutable prototypes_8_v3.json")
            if truth_variants["ON"] != v3p["shared_truth_d_on"]:
                errors.append(f"{pid}: truth_variants.ON mismatches immutable prototypes_8_v3.json")

        raw_order = pentry.get("assembly_order")
        try:
            if raw_order is None:
                assembly_order = _default_assembly_order(len(base_segments))
            else:
                assembly_order = _validate_assembly_order(raw_order, len(base_segments), pid)
        except StimulusValidationError as exc:
            errors.append(str(exc))
            continue

        all_mappings = pentry.get("clause_to_approved_fact_mapping")
        if not isinstance(all_mappings, list):
            errors.append(f"{pid}: clause_to_approved_fact_mapping must be a list")
            all_mappings = []

        assembled_puzzles: dict[str, str] = {}
        assembled_ranges: dict[str, dict[str, list[int]]] = {}
        for cond in CONDITIONS:
            i_key, d_key = CONDITION_FACTORS[cond]
            puzzle, sranges = _assemble_single_puzzle_with_ranges(
                base_segments,
                info_slots[i_key],
                emotion_slots[d_key],
                fixed_question,
                assembly_order,
            )
            assembled_puzzles[cond] = puzzle
            assembled_ranges[cond] = sranges

        verify_four_condition_differential_independence(
            pid=pid,
            base_segments=base_segments,
            information_slots=info_slots,
            emotion_slots=emotion_slots,
            fixed_question=fixed_question,
            assembly_order=assembly_order,
            assembled_puzzles=assembled_puzzles,
            errors=errors,
        )

        for idx, m in enumerate(all_mappings):
            if not isinstance(m, dict) or m.get("condition") not in CONDITION_FACTORS:
                errors.append(
                    f"{pid}: mapping[{idx}] has invalid condition {m.get('condition') if isinstance(m, dict) else m!r}"
                )

        for cond in CONDITIONS:
            _, d_key = CONDITION_FACTORS[cond]
            wk = f"{pid}__{cond}"
            puzzle = assembled_puzzles[cond]
            truth = truth_variants[d_key]
            cond_mapping = [
                m for m in all_mappings if isinstance(m, dict) and m.get("condition") == cond
            ]
            validate_clause_mapping_for_work(
                pid,
                cond,
                puzzle,
                cond_mapping,
                errors,
                fact_index=idx_obj,
                fixed_question=fixed_question,
                slot_ranges=assembled_ranges[cond],
            )
            digests = compute_work_digests(pid, cond, puzzle, truth, cond_mapping)
            work_obj = {
                "work_key": wk,
                "prototype_id": pid,
                "condition_id": cond,
                "puzzle": puzzle,
                "truth": truth,
                "slot_ranges": assembled_ranges[cond],
                **digests,
                "clause_to_approved_fact_mapping": cond_mapping,
            }
            works_list.append(work_obj)
            works_by_key[wk] = work_obj
            work_sha256_map[wk] = digests["work_sha256"]

    length_diag = compute_and_validate_length_diagnostics(works_by_key, errors)
    if errors:
        raise StimulusValidationError("STIMULUS_BUILD_FAILED: " + "; ".join(errors))

    works_list.sort(key=lambda w: w["work_key"])
    skeleton_sha = sha256_canonical_json(skeleton_spec)
    bundle_sha = compute_bundle_sha256(skeleton_sha, work_sha256_map)

    return {
        "schema_version": STIMULUS_LOCK_SCHEMA_VERSION,
        "experiment_id": EXPERIMENT_ID,
        "revision": REVISION,
        "approved_fact_index_sha256": idx_obj["sha256"],
        "work_count": len(works_list),
        "skeleton_sha256": skeleton_sha,
        "bundle_sha256": bundle_sha,
        "work_sha256_map": {k: work_sha256_map[k] for k in sorted(work_sha256_map.keys())},
        "length_diagnostics": length_diag,
        "works": works_list,
    }


def verify_locked_stimulus_bundle(
    lock_doc: Any,
    expected_bundle_sha256: str = "",
    skeleton_spec: dict[str, Any] | None = None,
    expected_prototypes_v3: dict[str, dict[str, Any]] | None = None,
    fact_index: dict[str, Any] | None = None,
) -> tuple[bool, dict[str, dict[str, Any]], list[str]]:
    """Strictly read-only verification of a locked 32-work V5.2 stimulus bundle."""
    errors: list[str] = []
    if not isinstance(lock_doc, dict):
        return False, {}, ["STIMULUS_LOCK_INVALID: lock document must be dict"]

    idx_obj = fact_index if fact_index is not None else load_approved_fact_index()

    if lock_doc.get("schema_version") != STIMULUS_LOCK_SCHEMA_VERSION:
        errors.append(
            f"STIMULUS_LOCK_INVALID: schema_version={lock_doc.get('schema_version')!r}"
        )
    if lock_doc.get("experiment_id") != EXPERIMENT_ID:
        errors.append(
            f"STIMULUS_LOCK_INVALID: experiment_id={lock_doc.get('experiment_id')!r}"
        )
    if lock_doc.get("revision") != REVISION:
        errors.append(
            f"STIMULUS_LOCK_METADATA_TAMPERED: revision={lock_doc.get('revision')!r} != {REVISION!r}"
        )
    if lock_doc.get("work_count") != 32:
        errors.append(
            f"STIMULUS_LOCK_METADATA_TAMPERED: work_count={lock_doc.get('work_count')!r} != 32"
        )
    if "approved_fact_index_sha256" in lock_doc and lock_doc.get("approved_fact_index_sha256") != idx_obj["sha256"]:
        errors.append(
            "STIMULUS_LOCK_METADATA_TAMPERED: approved_fact_index_sha256 mismatch"
        )

    skel_sha = lock_doc.get("skeleton_sha256", "")
    if not isinstance(skel_sha, str) or not SHA256_HEX_RE.fullmatch(skel_sha):
        errors.append("STIMULUS_LOCK_SHA256_MISMATCH: invalid skeleton_sha256 format")

    stored_bundle_sha = lock_doc.get("bundle_sha256", "")
    if not isinstance(stored_bundle_sha, str) or not SHA256_HEX_RE.fullmatch(stored_bundle_sha):
        errors.append("STIMULUS_LOCK_SHA256_MISMATCH: invalid bundle_sha256 format")

    if expected_bundle_sha256:
        exp = expected_bundle_sha256.strip().lower()
        if not SHA256_HEX_RE.fullmatch(exp) or stored_bundle_sha != exp:
            errors.append(
                f"STIMULUS_LOCK_SHA256_MISMATCH: expected={exp} != stored={stored_bundle_sha}"
            )

    raw_works = lock_doc.get("works")
    if not isinstance(raw_works, list) or len(raw_works) != 32:
        errors.append(
            f"STIMULUS_LOCK_INVALID: expected 32 works, got {len(raw_works) if isinstance(raw_works, list) else type(raw_works).__name__}"
        )
        return False, {}, errors

    expected_keys = [f"{pid}__{cond}" for pid in EXPECTED_PROTOTYPES for cond in CONDITIONS]
    works_by_key: dict[str, dict[str, Any]] = {}
    computed_work_sha_map: dict[str, str] = {}
    stored_work_sha_map = lock_doc.get("work_sha256_map")

    for w in raw_works:
        if not isinstance(w, dict):
            errors.append("STIMULUS_LOCK_INVALID: work entry must be dict")
            continue
        wk = w.get("work_key", "")
        pid = w.get("prototype_id", "")
        cond = w.get("condition_id", "")
        if wk != f"{pid}__{cond}":
            errors.append(f"STIMULUS_LOCK_INVALID: work_key mismatch {wk!r} vs {pid}__{cond}")
            continue
        if wk in works_by_key:
            errors.append(f"STIMULUS_LOCK_INVALID: duplicate work_key {wk}")
            continue
        puzzle = w.get("puzzle")
        truth = w.get("truth")
        mapping = w.get("clause_to_approved_fact_mapping")
        if not isinstance(puzzle, str) or not isinstance(truth, str):
            errors.append(f"STIMULUS_LOCK_INVALID: {wk}: puzzle/truth must be str")
            continue

        digests = compute_work_digests(pid, cond, puzzle, truth, mapping if isinstance(mapping, list) else [])
        if w.get("puzzle_sha256") != digests["puzzle_sha256"]:
            errors.append(f"STIMULUS_LOCK_SHA256_MISMATCH:{wk}:puzzle_sha256")
        if w.get("truth_sha256") != digests["truth_sha256"]:
            errors.append(f"STIMULUS_LOCK_SHA256_MISMATCH:{wk}:truth_sha256")
        if w.get("work_sha256") != digests["work_sha256"]:
            errors.append(f"STIMULUS_LOCK_SHA256_MISMATCH:{wk}:work_sha256")
        if w.get("puzzle_char_len") != digests["puzzle_char_len"]:
            errors.append(f"STIMULUS_LOCK_SHA256_MISMATCH:{wk}:puzzle_char_len")
        if w.get("truth_char_len") != digests["truth_char_len"]:
            errors.append(f"STIMULUS_LOCK_SHA256_MISMATCH:{wk}:truth_char_len")
        if isinstance(stored_work_sha_map, dict) and stored_work_sha_map.get(wk) != digests["work_sha256"]:
            errors.append(f"STIMULUS_LOCK_SHA256_MISMATCH:{wk}:work_sha256_map")

        validate_clause_mapping_for_work(
            pid,
            cond,
            puzzle,
            mapping,
            errors,
            fact_index=idx_obj,
            slot_ranges=w.get("slot_ranges"),
        )
        works_by_key[wk] = w
        computed_work_sha_map[wk] = digests["work_sha256"]

    if sorted(works_by_key.keys()) != sorted(expected_keys):
        errors.append("STIMULUS_LOCK_INVALID: work_keys do not match exact 8x4 Cartesian grid")

    if not isinstance(stored_work_sha_map, dict) or stored_work_sha_map != computed_work_sha_map:
        errors.append("STIMULUS_LOCK_SHA256_MISMATCH: work_sha256_map mismatch")

    if isinstance(skel_sha, str) and SHA256_HEX_RE.fullmatch(skel_sha):
        computed_bundle = compute_bundle_sha256(skel_sha, computed_work_sha_map)
        if computed_bundle != stored_bundle_sha:
            errors.append(
                f"STIMULUS_LOCK_SHA256_MISMATCH: computed_bundle={computed_bundle} != stored={stored_bundle_sha}"
            )
        if expected_bundle_sha256 and computed_bundle != expected_bundle_sha256.strip().lower():
            errors.append(
                f"STIMULUS_LOCK_SHA256_MISMATCH: computed_bundle={computed_bundle} != expected={expected_bundle_sha256.strip().lower()}"
            )

    for pid in EXPECTED_PROTOTYPES:
        w00 = works_by_key.get(f"{pid}__C00_I_HIGH_D_OFF")
        w01 = works_by_key.get(f"{pid}__C01_I_HIGH_D_ON")
        w10 = works_by_key.get(f"{pid}__C10_I_LOW_D_OFF")
        w11 = works_by_key.get(f"{pid}__C11_I_LOW_D_ON")
        if w00 and w10 and w00["truth"] != w10["truth"]:
            errors.append(f"{pid}: TRUTH_MISMATCH_WITHIN_D_OFF")
        if w01 and w11 and w01["truth"] != w11["truth"]:
            errors.append(f"{pid}: TRUTH_MISMATCH_WITHIN_D_ON")
        if w00 and w01 and w00["truth"] == w01["truth"]:
            errors.append(f"{pid}: TRUTH_D_ON_AND_D_OFF_IDENTICAL")
        if expected_prototypes_v3 is not None and pid in expected_prototypes_v3:
            v3p = expected_prototypes_v3[pid]
            if w00 and w00["truth"] != v3p["shared_truth_d_off"]:
                errors.append(f"{pid}: TRUTH_D_OFF_MISMATCH_V3_IMMUTABLE")
            if w01 and w01["truth"] != v3p["shared_truth_d_on"]:
                errors.append(f"{pid}: TRUTH_D_ON_MISMATCH_V3_IMMUTABLE")

    recomputed_diag = compute_and_validate_length_diagnostics(works_by_key, errors)
    if lock_doc.get("length_diagnostics") != recomputed_diag:
        errors.append("STIMULUS_LOCK_METADATA_TAMPERED: length_diagnostics mismatch")

    if skeleton_spec is not None:
        try:
            rebuilt = build_locked_stimulus_bundle(
                skeleton_spec,
                expected_prototypes_v3=expected_prototypes_v3,
                fact_index=idx_obj,
            )
            if rebuilt["skeleton_sha256"] != skel_sha:
                errors.append("STIMULUS_LOCK_SHA256_MISMATCH: skeleton_sha256 mismatch")
            if rebuilt["bundle_sha256"] != stored_bundle_sha:
                errors.append("STIMULUS_LOCK_SHA256_MISMATCH: rebuilt bundle_sha256 mismatch")
        except StimulusValidationError as exc:
            errors.append(str(exc))

    return len(errors) == 0, (works_by_key if not errors else {}), errors


def verify_gate_s2_approval_manifest(
    manifest_path: pathlib.Path,
    expected_manifest_sha256: str = "",
    expected_gate_s0_bundle_sha256: str = "",
    expected_stimulus_bundle_sha256: str = "",
    expected_skeleton_sha256: str = "",
    expected_approved_fact_index_sha256: str = "",
    expected_work_sha256_map: dict[str, str] | None = None,
    stage3a_evidence_path: pathlib.Path | None = None,
    revision_history_path: pathlib.Path | None = None,
    allow_synthetic_fixture: bool = False,
    require_live_production_evidence: bool = True,
    works_by_key: dict[str, dict[str, Any]] | None = None,
) -> tuple[bool, dict[str, Any], list[str]]:
    """Strictly read-only verification of a Gate S2 formal approval manifest + real evidence (WP-AO)."""
    if not manifest_path.is_file():
        return False, {}, [f"GATE_S2_MANIFEST_NOT_FOUND: {manifest_path}"]
    raw = manifest_path.read_bytes()
    actual_sha = hashlib.sha256(raw).hexdigest()
    errors: list[str] = []
    if expected_manifest_sha256:
        exp = expected_manifest_sha256.strip().lower()
        if not SHA256_HEX_RE.fullmatch(exp) or actual_sha != exp:
            errors.append(f"GATE_S2_MANIFEST_SHA256_MISMATCH: actual={actual_sha} != expected={exp}")
    try:
        doc = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        return False, {}, [f"GATE_S2_MANIFEST_PARSE_ERROR: {exc}"]
    if not isinstance(doc, dict):
        return False, {}, ["GATE_S2_MANIFEST_INVALID: root must be dict"]

    for req in GATE_S2_REQUIRED_FIELDS:
        if req not in doc:
            errors.append(f"GATE_S2_MANIFEST_MISSING_FIELD:{req}")
    if doc.get("schema_version") != GATE_S2_MANIFEST_SCHEMA_VERSION:
        errors.append(f"GATE_S2_MANIFEST_INVALID_SCHEMA:{doc.get('schema_version')!r}")
    if doc.get("experiment_id") != EXPERIMENT_ID:
        errors.append(f"GATE_S2_MANIFEST_EXPERIMENT_ID_MISMATCH:{doc.get('experiment_id')!r}")
    if doc.get("gate_s2_decision") != "GO_GATE_E":
        errors.append(f"GATE_S2_NOT_APPROVED:decision={doc.get('gate_s2_decision')!r}")
    if doc.get("approved_for_gate_e") is not True:
        errors.append("GATE_S2_NOT_APPROVED:approved_for_gate_e_not_true")

    # WP-AO: Reject synthetic fixture approval in production
    if doc.get("is_synthetic_fixture") is True and not allow_synthetic_fixture:
        errors.append("GATE_S2_SYNTHETIC_FIXTURE_FORBIDDEN_IN_APPROVAL")

    # WP-AO: Strict accepted_revision & accepted_round_id validation
    acc_rev = doc.get("accepted_revision")
    if type(acc_rev) is not str or not acc_rev.strip():
        errors.append(f"GATE_S2_INVALID_ACCEPTED_REVISION:{acc_rev!r}")
    acc_rid = doc.get("accepted_round_id")
    if type(acc_rid) is not int or acc_rid < 1 or acc_rid > stage3a_gate_v5.MAX_ROUNDS:
        errors.append(f"GATE_S2_INVALID_ACCEPTED_ROUND_ID:{acc_rid!r}")

    for sha_field in (
        "gate_s0_bundle_sha256",
        "skeleton_sha256",
        "approved_fact_index_sha256",
        "stimulus_bundle_sha256",
        "stage3a_evidence_sha256",
        "revision_history_sha256",
    ):
        val = doc.get(sha_field, "")
        if not isinstance(val, str) or not SHA256_HEX_RE.fullmatch(val):
            errors.append(f"GATE_S2_MANIFEST_INVALID_SHA256:{sha_field}")

    if expected_gate_s0_bundle_sha256 and doc.get("gate_s0_bundle_sha256") != expected_gate_s0_bundle_sha256.strip().lower():
        errors.append("GATE_S2_MANIFEST_GATE_S0_SHA_MISMATCH")
    if expected_stimulus_bundle_sha256 and doc.get("stimulus_bundle_sha256") != expected_stimulus_bundle_sha256.strip().lower():
        errors.append("GATE_S2_MANIFEST_STIMULUS_SHA_MISMATCH")
    if expected_skeleton_sha256 and doc.get("skeleton_sha256") != expected_skeleton_sha256.strip().lower():
        errors.append("GATE_S2_MANIFEST_SKELETON_SHA_MISMATCH")
    if expected_approved_fact_index_sha256 and doc.get("approved_fact_index_sha256") != expected_approved_fact_index_sha256.strip().lower():
        errors.append("GATE_S2_MANIFEST_FACT_INDEX_SHA_MISMATCH")
    if expected_work_sha256_map is not None and doc.get("work_sha256_map") != expected_work_sha256_map:
        errors.append("GATE_S2_MANIFEST_WORK_SHA256_MAP_MISMATCH")

    # WP-AO: Verify actual stage3a_evidence and revision_history files on disk (no fabricated hashes!)
    if stage3a_evidence_path is None or not stage3a_evidence_path.is_file():
        errors.append("GATE_S2_EVIDENCE_FILE_MISSING")
    if revision_history_path is None or not revision_history_path.is_file():
        errors.append("GATE_S2_REVISION_HISTORY_FILE_MISSING")

    if (
        stage3a_evidence_path is not None
        and stage3a_evidence_path.is_file()
        and revision_history_path is not None
        and revision_history_path.is_file()
    ):
        ev_bytes = stage3a_evidence_path.read_bytes()
        hist_bytes = revision_history_path.read_bytes()
        ev_sha = hashlib.sha256(ev_bytes).hexdigest()
        hist_sha = hashlib.sha256(hist_bytes).hexdigest()
        if ev_sha != doc.get("stage3a_evidence_sha256"):
            errors.append(
                f"GATE_S2_EVIDENCE_SHA256_MISMATCH: actual={ev_sha} != manifest={doc.get('stage3a_evidence_sha256')}"
            )
        if hist_sha != doc.get("revision_history_sha256"):
            errors.append(
                f"GATE_S2_HISTORY_SHA256_MISMATCH: actual={hist_sha} != manifest={doc.get('revision_history_sha256')}"
            )
        try:
            ev_doc = json.loads(ev_bytes.decode("utf-8"))
            hist_doc = json.loads(hist_bytes.decode("utf-8"))
        except Exception as exc:
            errors.append(f"GATE_S2_EVIDENCE_PARSE_ERROR: {exc}")
        else:
            if ev_doc.get("experiment_id") != stage3a_gate_v5.STAGE3A_DEV_EXPERIMENT_ID:
                errors.append(
                    f"GATE_S2_EVIDENCE_WRONG_SERIES: {ev_doc.get('experiment_id')!r}"
                )
            if hist_doc.get("experiment_id") != ev_doc.get("experiment_id") or (
                hist_doc.get("experiment_instance_id") != ev_doc.get("experiment_instance_id")
            ):
                errors.append("GATE_S2_CROSS_SERIES_EVIDENCE_TRANSPLANT_DETECTED")
            if hist_doc.get("terminal_decision") != "GATE_S1_PASS_READY_FOR_S2":
                errors.append(f"GATE_S2_HISTORY_NOT_PASSED:{hist_doc.get('terminal_decision')!r}")
            if hist_doc.get("accepted_round_id") != acc_rid or hist_doc.get("accepted_revision") != acc_rev:
                errors.append("GATE_S2_HISTORY_ACCEPTED_ROUND_OR_REV_MISMATCH")
            if ev_doc.get("round_id") != acc_rid or ev_doc.get("revision") != acc_rev:
                errors.append("GATE_S2_EVIDENCE_ROUND_OR_REV_MISMATCH")
            if ev_doc.get("stimulus_bundle_sha256") != doc.get("stimulus_bundle_sha256"):
                errors.append("GATE_S2_EVIDENCE_STIMULUS_BUNDLE_MISMATCH")
            if ev_doc.get("work_sha256_map") != doc.get("work_sha256_map"):
                errors.append("GATE_S2_EVIDENCE_WORK_SHA256_MAP_MISMATCH")

            # WP-AS: Enforce complete revision_history["rounds"] continuity and first-pass lock
            hist_rounds = hist_doc.get("rounds")
            if not isinstance(hist_rounds, list) or not (1 <= len(hist_rounds) <= stage3a_gate_v5.MAX_ROUNDS):
                errors.append(
                    f"GATE_S2_HISTORY_ROUNDS_EMPTY_OR_EXCEEDED: len={len(hist_rounds) if isinstance(hist_rounds, list) else type(hist_rounds).__name__}"
                )
            else:
                first_pass_idx: int | None = None
                for hidx, h_entry in enumerate(hist_rounds):
                    exp_rid = hidx + 1
                    if not isinstance(h_entry, dict):
                        errors.append(f"GATE_S2_HISTORY_ROUND_ENTRY_NOT_DICT:{hidx}")
                        continue
                    # WP-BC: Strict type checks BEFORE value comparisons (blocks bool/float coercion)
                    h_type_errs = stage3a_gate_v5.validate_round_history_entry_types(
                        h_entry, require_shas=False
                    )
                    if h_type_errs:
                        errors.extend(f"GATE_S2_HISTORY_{e}" for e in h_type_errs)
                    hrid = h_entry.get("round_id")
                    if type(hrid) is not int or hrid != exp_rid:
                        errors.append(
                            f"GATE_S2_HISTORY_ROUNDS_NON_SEQUENTIAL: idx={hidx} got={hrid!r} expected={exp_rid}"
                        )
                    if h_entry.get("status") != "TERMINAL":
                        errors.append(f"GATE_S2_HISTORY_ROUND_NOT_TERMINAL:{exp_rid}")
                    api_r = h_entry.get("api_calls_this_round")
                    if type(api_r) is not int or api_r != stage3a_gate_v5.WORKS_PER_ROUND:
                        errors.append(
                            f"GATE_S2_HISTORY_API_CALLS_INVALID:{exp_rid}:{api_r!r}"
                        )
                    cum_r = h_entry.get("cumulative_api_calls")
                    if type(cum_r) is not int or cum_r != exp_rid * stage3a_gate_v5.WORKS_PER_ROUND:
                        errors.append(
                            f"GATE_S2_HISTORY_CUMULATIVE_CALLS_INVALID:{exp_rid}:{cum_r!r}"
                        )
                    if exp_rid >= 2:
                        hreason = h_entry.get("revision_reason", "")
                        if type(hreason) is not str or not hreason.strip():
                            errors.append(f"GATE_S2_HISTORY_MISSING_REVISION_REASON:{exp_rid}")
                    if h_entry.get("round_passed") is True:
                        if first_pass_idx is None:
                            first_pass_idx = hidx
                if first_pass_idx is None:
                    errors.append("GATE_S2_HISTORY_NO_PASSING_ROUND")
                else:
                    if first_pass_idx != len(hist_rounds) - 1:
                        errors.append(
                            f"GATE_S2_HISTORY_EXTRA_ROUND_AFTER_PASS: first_pass={first_pass_idx + 1}, total={len(hist_rounds)}"
                        )
                    pass_entry = hist_rounds[first_pass_idx]
                    if pass_entry.get("round_id") != acc_rid or pass_entry.get("revision") != acc_rev:
                        errors.append("GATE_S2_HISTORY_FIRST_PASS_MISMATCH")
                    # WP-AX & WP-BC: Strict type + value reconciliation of passing round history fields
                    pass_type_errs = stage3a_gate_v5.validate_round_history_entry_types(
                        pass_entry, require_shas=True
                    )
                    if pass_type_errs:
                        errors.extend(f"GATE_S2_HISTORY_{e}" for e in pass_type_errs)
                    if pass_entry.get("stimulus_bundle_sha256") != doc.get("stimulus_bundle_sha256"):
                        errors.append("GATE_S2_HISTORY_STIMULUS_BUNDLE_MISMATCH")
                    if pass_entry.get("skeleton_sha256") != doc.get("skeleton_sha256"):
                        errors.append("GATE_S2_HISTORY_SKELETON_SHA_MISMATCH")
                    wpc = pass_entry.get("works_pass_count")
                    if type(wpc) is not int or wpc != stage3a_gate_v5.WORKS_PER_ROUND:
                        errors.append(f"GATE_S2_HISTORY_PASS_COUNT_MISMATCH:{wpc!r}")
                    wfc = pass_entry.get("works_fail_count")
                    if type(wfc) is not int or wfc != 0:
                        errors.append(f"GATE_S2_HISTORY_FAIL_COUNT_MISMATCH:{wfc!r}")
                    wic = pass_entry.get("works_invalid_count")
                    if type(wic) is not int or wic != 0:
                        errors.append(f"GATE_S2_HISTORY_INVALID_COUNT_MISMATCH:{wic!r}")
                    if pass_entry.get("prototype_failures") != []:
                        errors.append(
                            f"GATE_S2_HISTORY_PROTOTYPE_FAILURES_MISMATCH:{pass_entry.get('prototype_failures')!r}"
                        )

            # WP-AS & WP-BB: Production live provenance + common COMPLETED integrity enforcement on all 32 evidence works
            raw_works_recs = ev_doc.get("works_records", [])
            if isinstance(raw_works_recs, list):
                for widx, wrec in enumerate(raw_works_recs):
                    if not isinstance(wrec, dict):
                        continue
                    wk_label = wrec.get("work_key", f"idx_{widx}")
                    # WP-BB: Common COMPLETED record integrity check (terminal_status, finish_reason, parse_error, raw/parsed, schema)
                    ok_comp, comp_errs = stage3a_gate_v5.validate_completed_record_integrity(
                        wrec, require_raw_binding=True
                    )
                    if not ok_comp:
                        errors.extend(f"GATE_S2_EVIDENCE_{e}" for e in comp_errs)
                    if require_live_production_evidence:
                        if wrec.get("execution_mode") != "run":
                            errors.append(
                                f"GATE_S2_NON_PRODUCTION_EVIDENCE_MODE:{wk_label}:{wrec.get('execution_mode')!r}"
                            )
                        if wrec.get("is_mock") is not False:
                            errors.append(
                                f"GATE_S2_MOCK_EVIDENCE_FORBIDDEN:{wk_label}:{wrec.get('is_mock')!r}"
                            )
                        if wrec.get("response_origin") != "LIVE_GEMINI_API":
                            errors.append(
                                f"GATE_S2_NON_LIVE_RESPONSE_ORIGIN:{wk_label}:{wrec.get('response_origin')!r}"
                            )
                        mver = wrec.get("model_version", "")
                        if isinstance(mver, str) and "mock" in mver.lower():
                            errors.append(
                                f"GATE_S2_MOCK_MODEL_VERSION_FORBIDDEN:{wk_label}:{mver!r}"
                            )

            # WP-AX (V53-X32): Independently reconstruct expected prompt_sha256 & payload_sha256 across all 32 works
            if works_by_key is not None and isinstance(raw_works_recs, list):
                p_data = json.loads((BASE_DIR / "specs" / "prototypes_8_v3.json").read_text(encoding="utf-8"))
                a_data = json.loads((BASE_DIR / "specs" / "core_atoms_v3.json").read_text(encoding="utf-8"))
                s_data = json.loads((BASE_DIR / "specs" / "public_fact_scope_v4_1.json").read_text(encoding="utf-8"))
                tpl_3a = (BASE_DIR / "prompts" / "v4" / "eval_stage3a_manipulation_check.md").read_text(encoding="utf-8")
                s_map = {s["prototype_id"]: s for s in s_data["prototypes"]}
                p_map = {}
                for p in p_data["prototypes"]:
                    pc = dict(p)
                    pc["public_fact_scope"] = s_map[p["prototype_id"]]
                    p_map[p["prototype_id"]] = pc
                a_map = {a["prototype_id"]: a for a in a_data["prototypes"]}

                for widx, wrec in enumerate(raw_works_recs):
                    if not isinstance(wrec, dict):
                        continue
                    wk_label = wrec.get("work_key", f"idx_{widx}")
                    work_obj = works_by_key.get(wk_label)
                    exp_anon = wrec.get("expected_anonymous_id")
                    if work_obj is None or not isinstance(exp_anon, str):
                        errors.append(f"GATE_S2_EVIDENCE_REQUEST_RECONSTRUCT_MISSING:{wk_label}")
                        continue
                    pid_label = wk_label.split("__")[0]
                    try:
                        exp_pl = payload_sanitizer_v4.build_stage3a_payload(
                            exp_anon, work_obj, p_map[pid_label], a_map[pid_label]
                        )
                        exp_pr = tpl_3a.replace(
                            "{{STAGE3A_PAYLOAD_JSON}}", json.dumps(exp_pl, ensure_ascii=False)
                        )
                        exp_pl_sha = hashlib.sha256(
                            json.dumps(exp_pl, sort_keys=True, ensure_ascii=False).encode("utf-8")
                        ).hexdigest()
                        exp_pr_sha = hashlib.sha256(exp_pr.encode("utf-8")).hexdigest()
                        if wrec.get("payload_sha256") != exp_pl_sha:
                            errors.append(f"GATE_S2_EVIDENCE_PAYLOAD_SHA256_MISMATCH:{wk_label}")
                        if wrec.get("prompt_sha256") != exp_pr_sha:
                            errors.append(f"GATE_S2_EVIDENCE_PROMPT_SHA256_MISMATCH:{wk_label}")
                    except Exception as exc:
                        errors.append(f"GATE_S2_EVIDENCE_REQUEST_RECONSTRUCT_ERROR:{wk_label}:{exc}")

            # Re-evaluate all 32 works & 8 prototypes from raw works_records with strict raw/parsed binding
            try:
                re_eval = stage3a_gate_v5.evaluate_round_stage3a(
                    round_id=acc_rid if type(acc_rid) is int else 0,
                    revision=acc_rev if type(acc_rev) is str else "",
                    works_records=raw_works_recs,
                    expected_experiment_id=stage3a_gate_v5.STAGE3A_DEV_EXPERIMENT_ID,
                    expected_instance_id=ev_doc.get("experiment_instance_id"),
                    expected_stimulus_bundle_sha256=doc.get("stimulus_bundle_sha256"),
                    expected_work_sha256_map=doc.get("work_sha256_map"),
                    require_raw_binding=True,
                )
                if not re_eval["round_passed"] or re_eval["works_pass_count"] != 32 or re_eval["prototype_failures"]:
                    errors.append(
                        f"GATE_S2_EVIDENCE_NOT_8_OF_8_PASS: pass={re_eval['works_pass_count']}/32, "
                        f"proto_failures={re_eval['prototype_failures']}"
                    )
            except stage3a_gate_v5.GateS1GuardError as exc:
                errors.append(f"GATE_S2_EVIDENCE_REEVAL_FAILED: {exc}")

    return len(errors) == 0, doc, errors


def load_and_verify_stimulus_lock_file(
    lock_path: pathlib.Path,
    expected_bundle_sha256: str = "",
    skeleton_path: pathlib.Path | None = None,
    expected_prototypes_v3: dict[str, dict[str, Any]] | None = None,
    fact_index: dict[str, Any] | None = None,
) -> tuple[bool, dict[str, Any], dict[str, dict[str, Any]], list[str]]:
    if not lock_path.is_file():
        return False, {}, {}, [f"STIMULUS_LOCK_NOT_FOUND: {lock_path}"]
    try:
        lock_doc = json.loads(lock_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, {}, {}, [f"STIMULUS_LOCK_PARSE_ERROR: {exc}"]

    skel_doc = None
    if skeleton_path is not None:
        if not skeleton_path.is_file():
            return False, {}, {}, [f"SKELETON_SPEC_NOT_FOUND: {skeleton_path}"]
        try:
            skel_doc = json.loads(skeleton_path.read_text(encoding="utf-8"))
        except Exception as exc:
            return False, {}, {}, [f"SKELETON_SPEC_PARSE_ERROR: {exc}"]

    ok, works_by_key, errs = verify_locked_stimulus_bundle(
        lock_doc=lock_doc,
        expected_bundle_sha256=expected_bundle_sha256,
        skeleton_spec=skel_doc,
        expected_prototypes_v3=expected_prototypes_v3,
        fact_index=fact_index,
    )
    return ok, lock_doc, works_by_key, errs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="JCREATIVE_02 Phase 2c V5.2 deterministic stimulus builder & lock verifier"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build-from-skeleton", type=str, help="Path to V5 skeleton JSON")
    group.add_argument("--verify-lock", type=str, help="Path to locked 32-work stimulus JSON")
    parser.add_argument("--out-lock", type=str, default="", help="Output path for locked stimulus JSON")
    parser.add_argument("--skeleton", type=str, default="", help="Optional skeleton JSON for cross-check")
    parser.add_argument("--expected-stimulus-sha256", type=str, default="", help="Expected stimulus bundle SHA-256")
    args = parser.parse_args(argv)

    v3_protos_path = BASE_DIR / "specs" / "prototypes_8_v3.json"
    v3_protos = None
    if v3_protos_path.is_file():
        v3_data = json.loads(v3_protos_path.read_text(encoding="utf-8"))
        v3_protos = {p["prototype_id"]: p for p in v3_data.get("prototypes", [])}

    if args.build_from_skeleton:
        skel_path = pathlib.Path(args.build_from_skeleton)
        skel_doc = json.loads(skel_path.read_text(encoding="utf-8"))
        try:
            bundle = build_locked_stimulus_bundle(skel_doc, expected_prototypes_v3=v3_protos)
        except StimulusValidationError as exc:
            print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 1
        if args.out_lock:
            out_p = pathlib.Path(args.out_lock)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_bytes((json.dumps(bundle, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        print(
            json.dumps(
                {
                    "status": "PASS",
                    "work_count": bundle["work_count"],
                    "skeleton_sha256": bundle["skeleton_sha256"],
                    "bundle_sha256": bundle["bundle_sha256"],
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    lock_p = pathlib.Path(args.verify_lock)
    skel_p = pathlib.Path(args.skeleton) if args.skeleton else None
    ok, lock_doc, _, errs = load_and_verify_stimulus_lock_file(
        lock_path=lock_p,
        expected_bundle_sha256=args.expected_stimulus_sha256,
        skeleton_path=skel_p,
        expected_prototypes_v3=v3_protos,
    )
    out = {
        "status": "PASS" if ok else "FAIL",
        "work_count": lock_doc.get("work_count", 0) if isinstance(lock_doc, dict) else 0,
        "bundle_sha256": lock_doc.get("bundle_sha256", "") if isinstance(lock_doc, dict) else "",
        "errors": errs,
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
