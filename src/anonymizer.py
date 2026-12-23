"""Anonymizer and Leakage Detector for six-role-tot-bench (Commit 5 / Plan A + FIX-02).

Responsibilities:
1. Stash Markdown fenced code blocks BEFORE any newline normalization, prefix stripping,
   or blank-line collapsing using a dynamically verified collision-free token, restoring
   them byte-for-byte verbatim (including internal CRLF, indentation, trailing spaces).
2. Strip ONLY method-specific structural prefixes outside code blocks while preserving
   all substantive line bodies and pre-header text.
3. Enforce exact expected blinded group set membership (Plan A default: {G2, G3, G4, G5}).
4. Detect ANY remaining method/role/persona/turn/branch/baseline leakage tokens
   (including G0_direct, G0_cot, Direct, Chain-of-Thought) and raise immediately.
5. Shuffle blinded candidates using an independent secret seed per (task_id, replication_id).

Scientific Guards:
- AST assert == 0 (explicit exceptions only)
- No missing value imputation
- Zero-leakage blinding enforcement
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import random
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple, Union


class AnonymizationError(ValueError):
    """Base error for anonymization failures."""


class MissingCandidateError(AnonymizationError):
    """Raised when required candidate outputs are missing or empty."""


class IncompleteGroupSetError(AnonymizationError):
    """Raised when input group IDs do not exactly match the expected group set."""


class LeakageDetectedError(AnonymizationError):
    """Raised immediately when any method-identifying token leaks into anonymized text.

    Operational policy (C5-FIX-06): Do NOT discard or selectively regenerate the failed
    response; preserve the raw response and log this exception under blinding.
    """

    def __init__(
        self,
        findings: Sequence[Dict[str, Any]],
        candidate_label: Optional[str] = None,
        raw_sha256: Optional[str] = None,
    ) -> None:
        self.findings = list(findings)
        self.candidate_label = candidate_label
        self.raw_sha256 = raw_sha256
        self.preservation_policy = "DO_NOT_DISCARD_OR_REGENERATE_PRESERVE_RAW_AND_LOG_BLIND_EXCEPTION"
        summary_tokens = ", ".join(sorted({str(item["matched_text"]) for item in self.findings}))
        prefix = f"[{candidate_label}] " if candidate_label else ""
        super().__init__(
            f"{prefix}Leakage detected ({len(self.findings)} hit(s)): {summary_tokens}"
        )


# Plan A: Blinded subjective evaluation covers the 4 budget-matched groups G2..G5.
DEFAULT_EXPECTED_GROUPS: FrozenSet[str] = frozenset({"G2", "G3", "G4", "G5"})

UNIFIED_SECTIONS: Tuple[str, ...] = (
    "結論",
    "根拠と分析",
    "限界と反証条件",
    "検証手順・実装",
)

# Patterns that must NEVER appear in anonymized candidate outputs.
FORBIDDEN_LEAK_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("role_expert", re.compile(r"(?<![A-Za-z0-9_])Expert(?:\s*[A-C1-3])?(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("role_assistant_ja", re.compile(r"助手(?:\s*[A-CＡ-Ｃ1-3１-３])?")),
    ("role_assistant_en", re.compile(r"(?<![A-Za-z0-9_])Assistant\s*[A-C1-3](?![A-Za-z0-9_])", re.IGNORECASE)),
    ("persona_einstein_ja", re.compile(r"アインシュタイン")),
    ("persona_einstein_en", re.compile(r"(?<![A-Za-z0-9_])Einstein(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("persona_dirac_ja", re.compile(r"ディラック")),
    ("persona_dirac_en", re.compile(r"(?<![A-Za-z0-9_])Dirac(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("persona_neumann_ja", re.compile(r"フォン[・\s]?ノイマン")),
    ("persona_neumann_en", re.compile(r"(?<![A-Za-z0-9_])(?:von\s+)?Neumann(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("role_anti_conservative", re.compile(r"Anti[-\s]?Conservative", re.IGNORECASE)),
    ("role_anti_conservative_ja", re.compile(r"反保守")),
    ("tot_branch_en", re.compile(r"(?<![A-Za-z0-9_])Branch(?:\s*[0-9A-Za-z]+)?(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("tot_branch_ja", re.compile(r"思考ブランチ")),
    ("tot_turn_en", re.compile(r"(?<![A-Za-z0-9_])Turn\s*[0-9]+(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("tot_turn_ja", re.compile(r"ターン\s*[0-9０-９]+")),
    ("method_six_role_tot", re.compile(r"Six[-\s]?Role\s*ToT|6人ToT|６人ToT|5人版|５人版", re.IGNORECASE)),
    ("method_standard_tot", re.compile(r"Standard\s*ToT|Matched\s*4[-\s]?Turn\s*ToT|通常ToT", re.IGNORECASE)),
    ("method_role_free_tot", re.compile(r"Role[-\s]?Free\s+Instruction[-\s]?Matched\s*ToT", re.IGNORECASE)),
    ("method_ablation", re.compile(r"(?<![A-Za-z0-9_])No\s+Assistant\s+C(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("baseline_g0_direct", re.compile(r"(?<![A-Za-z0-9_])G0_direct(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("baseline_g0_cot", re.compile(r"(?<![A-Za-z0-9_])G0_cot(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("baseline_direct", re.compile(r"(?<![A-Za-z0-9_])Direct(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("baseline_cot", re.compile(r"(?<![A-Za-z0-9_])Chain[-\s]?of[-\s]?Thought(?![A-Za-z0-9_])", re.IGNORECASE)),
    ("group_label", re.compile(r"(?<![A-Za-z0-9_])G[0-5](?![A-Za-z0-9_])")),
)

# Prefix-only structural patterns: strip ONLY the leading marker/prefix while preserving
# any substantive body text that follows on the same line.
STRIPPABLE_PREFIX_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"^\s*(?:[-*]\s*)?(?:#{1,6}\s*)?(?:\*\*)?(?:Turn\s*[0-9]+|ターン\s*[0-9０-９]+)"
        r"(?:\*\*)?(?:\s*[:：\-—]\s*|\s*$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:[-*]\s*)?(?:#{1,6}\s*)?(?:\*\*)?(?:Branch\s*[0-9A-Za-z]+|思考ブランチ\s*[0-9０-９A-Za-z]*)"
        r"(?:\*\*)?(?:\s*[:：\-—]\s*|\s*$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:[-*]\s*)?(?:#{1,6}\s*)?(?:\*\*)?(?:Group\s*)?(?:G0_direct|G0_cot|G[0-5])"
        r"(?:\*\*)?(?:\s*[:：\-—]\s*|\s*$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:[-*]\s*)?(?:#{1,6}\s*)?(?:\*\*)?(?:Expert\s*[A-C1-3]|助手\s*[A-CＡ-Ｃ1-3１-３]|Assistant\s*[A-C1-3]|"
        r"アインシュタイン|ディラック|フォン[・\s]?ノイマン|Anti[-\s]?Conservative)"
        r"(?:\s*[（(][^）)]*[）)])?(?:\*\*)?\s*[:：]\s*",
        re.IGNORECASE,
    ),
)

FENCE_PATTERN = re.compile(r"^\s*(`{3,}|~{3,})")


@dataclass(frozen=True)
class LeakageFinding:
    rule_id: str
    matched_text: str
    line_number: int
    line_excerpt: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "matched_text": self.matched_text,
            "line_number": self.line_number,
            "line_excerpt": self.line_excerpt,
        }


def derive_unit_secret_seed(
    master_secret: str,
    task_id: str,
    replication_id: str,
) -> str:
    """Derive a cryptographically independent secret seed per (task_id, replication_id)."""
    if not master_secret or not isinstance(master_secret, str):
        raise AnonymizationError("master_secret must be a non-empty string.")
    if not task_id or not isinstance(task_id, str):
        raise AnonymizationError("task_id must be a non-empty string.")
    if not replication_id or not isinstance(replication_id, str):
        raise AnonymizationError("replication_id must be a non-empty string.")
    msg = f"{task_id}::{replication_id}".encode("utf-8")
    return hmac.new(master_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def detect_leakage(
    text: str,
    extra_forbidden_terms: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Scan text (including fenced code blocks) for any method-identifying leakage tokens."""
    if not isinstance(text, str):
        raise AnonymizationError("Input text for leakage detection must be a string.")

    compiled_patterns: List[Tuple[str, re.Pattern[str]]] = list(FORBIDDEN_LEAK_PATTERNS)
    if extra_forbidden_terms:
        for idx, term in enumerate(extra_forbidden_terms):
            if term and isinstance(term, str):
                compiled_patterns.append((f"extra_term_{idx}", re.compile(re.escape(term), re.IGNORECASE)))

    findings: List[Dict[str, Any]] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        for rule_id, pattern in compiled_patterns:
            for match in pattern.finditer(line):
                finding = LeakageFinding(
                    rule_id=rule_id,
                    matched_text=match.group(0),
                    line_number=line_no,
                    line_excerpt=line.strip()[:160],
                )
                findings.append(finding.to_dict())
    return findings


def verify_no_leakage(
    text: str,
    candidate_label: Optional[str] = None,
    extra_forbidden_terms: Optional[Sequence[str]] = None,
    raw_sha256: Optional[str] = None,
) -> None:
    """Raise LeakageDetectedError immediately if any leakage token is found."""
    findings = detect_leakage(text, extra_forbidden_terms=extra_forbidden_terms)
    if findings:
        raise LeakageDetectedError(
            findings,
            candidate_label=candidate_label,
            raw_sha256=raw_sha256,
        )


def _generate_collision_free_prefix(raw_text: str) -> str:
    """Generate a dynamic placeholder prefix guaranteed not to exist anywhere in raw_text."""
    nonce = 0
    while True:
        digest = hashlib.sha256(f"{nonce}:{len(raw_text)}".encode("utf-8")).hexdigest()[:16]
        prefix = f"__VB_CB_{digest}_"
        if prefix not in raw_text:
            return prefix
        nonce += 1


def stash_code_blocks(raw_text: str) -> Tuple[List[str], List[Tuple[str, str]]]:
    """Stash Markdown fenced code blocks BEFORE any newline normalization or formatting.

    Preserves 100% of bytes from leading spaces on the opening fence line through
    trailing spaces on the closing fence line (including internal CRLF, indentation,
    and consecutive blank lines).
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise MissingCandidateError("Candidate output text is missing or empty.")

    token_prefix = _generate_collision_free_prefix(raw_text)
    raw_lines = raw_text.splitlines(keepends=True)

    blocks_ordered: List[Tuple[str, str]] = []
    prose_lines: List[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    current_block_chunks: List[str] = []

    for raw_line in raw_lines:
        line_no_nl = raw_line.rstrip("\r\n")
        fence_match = FENCE_PATTERN.match(line_no_nl)
        if not in_fence:
            if fence_match:
                marker = fence_match.group(1)
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
                current_block_chunks = [raw_line]
            else:
                prose_lines.append(line_no_nl)
        else:
            if (
                fence_match
                and fence_match.group(1)[0] == fence_char
                and len(fence_match.group(1)) >= fence_len
                and line_no_nl.strip() == fence_match.group(1)
            ):
                # Keep exact closing fence line including any leading/trailing spaces (strip only \r\n)
                current_block_chunks.append(line_no_nl)
                placeholder = f"{token_prefix}{len(blocks_ordered)}__"
                blocks_ordered.append((placeholder, "".join(current_block_chunks)))
                prose_lines.append(placeholder)
                in_fence = False
                fence_char = ""
                fence_len = 0
                current_block_chunks = []
            else:
                current_block_chunks.append(raw_line)

    if in_fence and current_block_chunks:
        block_raw = "".join(current_block_chunks).rstrip("\r\n")
        placeholder = f"{token_prefix}{len(blocks_ordered)}__"
        blocks_ordered.append((placeholder, block_raw))
        prose_lines.append(placeholder)

    return prose_lines, blocks_ordered


def _clean_stashed_prose(
    prose_lines: Sequence[str],
    placeholder_set: FrozenSet[str],
) -> str:
    cleaned_lines: List[str] = []
    for line in prose_lines:
        if line in placeholder_set:
            cleaned_lines.append(line)
            continue

        updated = line
        matched_any = False
        for pattern in STRIPPABLE_PREFIX_PATTERNS:
            new_updated, count = pattern.subn("", updated, count=1)
            if count > 0:
                matched_any = True
                updated = new_updated
        if matched_any:
            updated = updated.strip()
            if updated.endswith("**") and not updated.startswith("**"):
                updated = updated[:-2].strip()
            if not updated:
                continue
        cleaned_lines.append(updated.rstrip())

    collapsed = re.sub(r"\n{3,}", "\n\n", "\n".join(cleaned_lines)).strip()
    if not collapsed:
        raise MissingCandidateError("Candidate output became empty after stripping structural markers.")
    return collapsed


def restore_code_blocks_verified(
    formatted_text: str,
    blocks_ordered: Sequence[Tuple[str, str]],
) -> str:
    """Restore stashed code blocks AFTER template formatting and verify byte-level integrity."""
    restored = formatted_text
    for placeholder, block_text in blocks_ordered:
        if restored.count(placeholder) != 1:
            raise AnonymizationError(
                f"Code block placeholder '{placeholder}' count mismatch during restoration."
            )
        restored = restored.replace(placeholder, block_text, 1)

    # Verify exact UTF-8 byte sequence presence and ordering for every code block
    restored_bytes = restored.encode("utf-8")
    search_offset = 0
    for _placeholder, block_text in blocks_ordered:
        expected_bytes = block_text.encode("utf-8")
        found_idx = restored_bytes.find(expected_bytes, search_offset)
        if found_idx == -1:
            raise AnonymizationError("Verbatim UTF-8 byte verification failed after code block restoration.")
        search_offset = found_idx + len(expected_bytes)
    return restored


def strip_structural_markers(raw_text: str) -> str:
    """Strip ONLY structural prefixes outside fenced code blocks, preserving code blocks verbatim."""
    prose_lines, blocks_ordered = stash_code_blocks(raw_text)
    placeholder_set = frozenset(ph for ph, _ in blocks_ordered)
    collapsed = _clean_stashed_prose(prose_lines, placeholder_set)
    return restore_code_blocks_verified(collapsed, blocks_ordered)


def _find_top_level_section_headers(body_text: str) -> List[Tuple[str, int, int]]:
    """Find unified section headers outside fenced code blocks."""
    header_re = re.compile(
        r"^##\s*(?:[0-9０-９]+[\.\)．、]\s*)?(結論|根拠と分析|限界と反証条件|検証手順・実装)\s*$"
    )
    results: List[Tuple[str, int, int]] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    pos = 0

    for raw_line in body_text.splitlines(keepends=True):
        line_no_nl = raw_line.rstrip("\r\n")
        fence_match = FENCE_PATTERN.match(line_no_nl)
        if fence_match:
            marker = fence_match.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and line_no_nl.strip() == marker:
                in_fence = False
                fence_char = ""
                fence_len = 0
            pos += len(raw_line)
            continue

        if not in_fence:
            m = header_re.match(line_no_nl)
            if m:
                results.append((m.group(1), pos, pos + len(raw_line)))
        pos += len(raw_line)
    return results


def format_unified_template(body_text: str) -> str:
    """Format candidate response into the unified Markdown template.

    Preserves ALL pre-header substantive text and ignores headers inside fenced code blocks.
    """
    matches = _find_top_level_section_headers(body_text)
    if not matches:
        return f"## 結論\n{body_text.strip()}\n"

    preamble = body_text[: matches[0][1]].strip()
    extracted: Dict[str, str] = {}

    for i, (header, _start, end_of_header) in enumerate(matches):
        next_start = matches[i + 1][1] if i + 1 < len(matches) else len(body_text)
        content = body_text[end_of_header:next_start].strip()
        if header in extracted and extracted[header]:
            if content:
                extracted[header] = f"{extracted[header]}\n\n{content}".strip()
        else:
            extracted[header] = content

    if preamble:
        existing_conclusion = extracted.get("結論", "").strip()
        if existing_conclusion:
            extracted["結論"] = f"{preamble}\n\n{existing_conclusion}"
        else:
            extracted["結論"] = preamble

    rendered_parts: List[str] = []
    for sec in UNIFIED_SECTIONS:
        if sec in extracted and extracted[sec]:
            rendered_parts.append(f"## {sec}\n{extracted[sec]}")
    if not rendered_parts:
        raise MissingCandidateError("No non-empty unified sections could be formatted.")
    return "\n\n".join(rendered_parts).strip() + "\n"


def anonymize_single_response(
    raw_text: str,
    candidate_label: Optional[str] = None,
    extra_forbidden_terms: Optional[Sequence[str]] = None,
) -> str:
    """Stash code blocks, strip prefixes, format template, restore verbatim, and enforce zero leakage."""
    raw_sha = hashlib.sha256(raw_text.encode("utf-8")).hexdigest() if isinstance(raw_text, str) else None
    prose_lines, blocks_ordered = stash_code_blocks(raw_text)
    placeholder_set = frozenset(ph for ph, _ in blocks_ordered)
    cleaned_prose = _clean_stashed_prose(prose_lines, placeholder_set)
    formatted_prose = format_unified_template(cleaned_prose)
    restored = restore_code_blocks_verified(formatted_prose, blocks_ordered)
    verify_no_leakage(
        restored,
        candidate_label=candidate_label,
        extra_forbidden_terms=extra_forbidden_terms,
        raw_sha256=raw_sha,
    )
    return restored


def validate_group_set(
    group_outputs: Mapping[str, str],
    expected_groups: Optional[Sequence[str]] = None,
) -> List[str]:
    """Enforce exact match against the expected blinded group set (Plan A default: G2..G5)."""
    if not isinstance(group_outputs, Mapping) or not group_outputs:
        raise IncompleteGroupSetError("group_outputs must be a non-empty mapping.")

    expected_set = (
        frozenset(expected_groups) if expected_groups is not None else DEFAULT_EXPECTED_GROUPS
    )
    actual_set = frozenset(group_outputs.keys())
    if actual_set != expected_set:
        missing = sorted(expected_set - actual_set)
        extra = sorted(actual_set - expected_set)
        raise IncompleteGroupSetError(
            f"Group set mismatch: expected {sorted(expected_set)}, "
            f"missing={missing}, extra={extra} (partial blinding forbidden)."
        )
    return sorted(actual_set)


def build_blind_packet(
    task_id: str,
    group_outputs: Mapping[str, str],
    seed: Union[int, str],
    replication_id: str = "rep_01",
    expected_groups: Optional[Sequence[str]] = None,
    extra_forbidden_terms: Optional[Sequence[str]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Create a blinded evaluation packet (CAND_1..CAND_4 for Plan A) and a separately sealed key map."""
    if not task_id or not isinstance(task_id, str):
        raise AnonymizationError("task_id must be a non-empty string.")
    if not replication_id or not isinstance(replication_id, str):
        raise AnonymizationError("replication_id must be a non-empty string.")
    if seed is None or (isinstance(seed, str) and not seed.strip()):
        raise AnonymizationError("seed must be a non-empty string or integer.")

    sorted_groups = validate_group_set(group_outputs, expected_groups=expected_groups)
    for gid in sorted_groups:
        val = group_outputs[gid]
        if val is None or not isinstance(val, str) or not val.strip():
            raise MissingCandidateError(
                f"Missing or empty output for group '{gid}' in ({task_id}, {replication_id}) (imputation forbidden)."
            )

    seed_material = f"{task_id}::{replication_id}::{seed}"
    seed_digest = hashlib.sha256(seed_material.encode("utf-8")).hexdigest()
    rng = random.Random(int(seed_digest[:16], 16))

    shuffled_groups = list(sorted_groups)
    rng.shuffle(shuffled_groups)

    candidates: List[Dict[str, Any]] = []
    label_to_group: Dict[str, str] = {}

    for idx, gid in enumerate(shuffled_groups, start=1):
        cand_label = f"CAND_{idx}"
        anonymized_text = anonymize_single_response(
            group_outputs[gid],
            candidate_label=cand_label,
            extra_forbidden_terms=extra_forbidden_terms,
        )
        candidates.append(
            {
                "candidate_id": cand_label,
                "response_markdown": anonymized_text,
                "char_count": len(anonymized_text),
                "sha256": hashlib.sha256(anonymized_text.encode("utf-8")).hexdigest(),
            }
        )
        label_to_group[cand_label] = gid

    packet_core = {
        "schema_version": "3.0.0",
        "task_id": task_id,
        "replication_id": replication_id,
        "blinded": True,
        "leakage_audit_passed": True,
        "candidate_count": len(candidates),
        "candidates": candidates,
    }
    packet_canonical = json.dumps(packet_core, ensure_ascii=False, sort_keys=True)
    packet_sha256 = hashlib.sha256(packet_canonical.encode("utf-8")).hexdigest()

    blind_packet = dict(packet_core)
    blind_packet["packet_sha256"] = packet_sha256

    key_core = {
        "task_id": task_id,
        "replication_id": replication_id,
        "seed_commitment_sha256": seed_digest,
        "packet_sha256": packet_sha256,
        "candidate_to_group": label_to_group,
    }
    key_canonical = json.dumps(key_core, ensure_ascii=False, sort_keys=True)
    key_payload = {
        "schema_version": "3.0.0",
        "task_id": task_id,
        "replication_id": replication_id,
        "seed_commitment_sha256": seed_digest,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "packet_sha256": packet_sha256,
        "candidate_to_group": label_to_group,
        "key_seal_sha256": hashlib.sha256(key_canonical.encode("utf-8")).hexdigest(),
    }
    return blind_packet, key_payload


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Anonymize G2..G5 candidate outputs and verify zero leakage.")
    parser.add_argument("--input", required=True, help="Path to raw JSON containing task_id, replication_id, group_outputs.")
    parser.add_argument("--packet-out", required=True, help="Output path for the blinded evaluation packet JSON.")
    parser.add_argument("--key-out", required=True, help="Output path for the separated keyed blind map JSON.")
    parser.add_argument("--master-secret", required=True, help="Secret key used to derive an independent seed per (task_id, replication_id).")
    args = parser.parse_args(argv)

    raw_data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    task_id = raw_data.get("task_id")
    replication_id = raw_data.get("replication_id", "rep_01")
    group_outputs = raw_data.get("group_outputs")
    extra_terms = raw_data.get("extra_forbidden_terms", [])

    unit_seed = derive_unit_secret_seed(args.master_secret, task_id=task_id, replication_id=replication_id)
    packet, key_map = build_blind_packet(
        task_id=task_id,
        replication_id=replication_id,
        group_outputs=group_outputs,
        seed=unit_seed,
        extra_forbidden_terms=extra_terms,
    )

    packet_path = Path(args.packet_out)
    key_path = Path(args.key_out)
    packet_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    packet_path.write_bytes((json.dumps(packet, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    key_path.write_bytes((json.dumps(key_map, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
