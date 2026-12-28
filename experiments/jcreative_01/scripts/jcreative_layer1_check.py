"""Layer-1 mechanical validator for JCREATIVE_01 (Manzai, Haiku, Senryu) and frozen arm templates.

Pure Python standard library implementation (zero external dependencies).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

# Small yoon / digraph kana that combine with the preceding kana (0 extra morae).
# Note: sokuon (っ/ッ), hatsuon (ん/ン), and choonpu (ー) each count as 1 mora.
SMALL_YOON_KANA = frozenset("ゃゅょぁぃぅぇぉゎャュョァィゥェォヮ")
PUNCT_TO_STRIP = frozenset(" \t\r\n\u3000、。・,.;:!?！？「」『』（）()【】[]\"'’‘…―")

_TURN_LINE_RE = re.compile(r"^\s*([^：:\n]{1,20})\s*[：:]\s*(.+?)\s*$")
_CANDIDATE_LINE_RE = re.compile(
    r"^\s*(?:候補\s*([1-9])|([1-9])\s*[\.\)．\)])\s*[：:・]?\s*(.+?)\s*$"
)
_SELECTION_LINE_RE = re.compile(
    r"^\s*(?:最終選択|選択句|選択)\s*[：:]\s*(.+?)\s*$"
)
_READING_PAREN_RE = re.compile(r"^(.*?)\s*[（(]([^（）()]+)[）)]\s*$")
_PHRASE_SPLIT_RE = re.compile(r"[\s\u3000/／・]+")


def is_kana_char(ch: str) -> bool:
    """Return True if ch is hiragana, katakana, or the prolonged sound mark ー."""
    if ch == "ー":
        return True
    code = ord(ch)
    return (0x3041 <= code <= 0x3096) or (0x30A1 <= code <= 0x30FA)


def count_mora(reading: str) -> Tuple[int, List[str]]:
    """Count Japanese morae in a kana reading string.

    Rules:
    - Standard hiragana / katakana: 1 mora
    - Sokuon (っ/ッ): 1 mora
    - Hatsuon (ん/ン): 1 mora
    - Choonpu (ー): 1 mora
    - Small yoon / digraph kana (ゃゅょぁぃぅぇぉゎ etc.): 0 extra morae
      (invalid if appearing at the very start of a phrase)

    Returns (mora_count, errors).
    """
    errors: List[str] = []
    cleaned = "".join(ch for ch in reading if ch not in PUNCT_TO_STRIP)
    if not cleaned:
        return 0, ["empty_reading"]

    mora = 0
    for idx, ch in enumerate(cleaned):
        if not is_kana_char(ch):
            errors.append(f"non_kana_char:{ch}")
            continue
        if ch in SMALL_YOON_KANA:
            if idx == 0:
                errors.append(f"leading_small_kana:{ch}")
            continue
        mora += 1
    return mora, errors


def check_575_reading(reading: str, target: Tuple[int, int, int] = (5, 7, 5)) -> Dict[str, Any]:
    """Validate a 3-phrase kana reading against 5-7-5 mora counts."""
    phrases = [p for p in _PHRASE_SPLIT_RE.split(reading.strip()) if p]
    if len(phrases) != 3:
        return {
            "ok": False,
            "phrases": phrases,
            "mora_counts": [],
            "errors": [f"expected_3_phrases_got_{len(phrases)}"],
        }
    counts: List[int] = []
    errors: List[str] = []
    for i, phrase in enumerate(phrases):
        cnt, perrs = count_mora(phrase)
        counts.append(cnt)
        for err in perrs:
            errors.append(f"phrase_{i + 1}:{err}")
        if cnt != target[i]:
            errors.append(f"phrase_{i + 1}_mora_mismatch:expected_{target[i]}_got_{cnt}")
    return {
        "ok": len(errors) == 0,
        "phrases": phrases,
        "mora_counts": counts,
        "errors": errors,
    }


def normalize_poem(surface: str) -> str:
    """Normalize a haiku/senryu surface string for duplicate detection."""
    s = unicodedata.normalize("NFKC", surface)
    s = "".join(ch for ch in s if ch not in PUNCT_TO_STRIP)
    return s.strip()


def deduplicate_candidates(
    candidates: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Group and merge duplicate poems after surface normalization.

    Returns unique_poems (preserving first-seen order), duplicate_groups,
    unique_count, and duplicate_count.
    """
    groups: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for c in candidates:
        norm = normalize_poem(str(c["surface"]))
        if norm not in groups:
            order.append(norm)
            groups[norm] = {
                "normalized_surface": norm,
                "canonical_surface": c["surface"],
                "reading": c.get("reading"),
                "candidate_indices": [c["index"]],
            }
        else:
            groups[norm]["candidate_indices"].append(c["index"])

    unique_poems = [groups[k] for k in order]
    duplicate_groups = [g for g in unique_poems if len(g["candidate_indices"]) > 1]
    return {
        "unique_poems": unique_poems,
        "duplicate_groups": duplicate_groups,
        "unique_count": len(unique_poems),
        "duplicate_count": len(candidates) - len(unique_poems),
    }


def parse_manzai_turns(text: str) -> List[Tuple[str, str]]:
    """Extract (speaker, utterance) pairs from manzai dialogue text."""
    turns: List[Tuple[str, str]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = _TURN_LINE_RE.match(line)
        if m:
            turns.append((m.group(1).strip(), m.group(2).strip()))
    return turns


def check_manzai(
    text: str,
    *,
    expected_turns: int = 20,
    min_chars: Optional[int] = None,
    max_chars: Optional[int] = None,
    required_terms: Sequence[str] = (),
    forbidden_terms: Sequence[str] = (),
    final_turn_max_chars: int = 18,
    allowed_speakers: Optional[Tuple[str, str]] = None,
) -> Dict[str, Any]:
    """Validate Layer-1 mechanical constraints for a manzai script."""
    turns = parse_manzai_turns(text)
    errors: List[str] = []

    if len(turns) != expected_turns:
        errors.append(f"turn_count_mismatch:expected_{expected_turns}_got_{len(turns)}")

    speakers_seen: List[str] = []
    alternating_ok = True
    if turns:
        if allowed_speakers is not None:
            s0, s1 = allowed_speakers
            for idx, (sp, _) in enumerate(turns):
                expected_sp = s0 if idx % 2 == 0 else s1
                if sp != expected_sp:
                    alternating_ok = False
                    errors.append(
                        f"speaker_mismatch_turn_{idx + 1}:expected_{expected_sp}_got_{sp}"
                    )
                    break
        else:
            s0 = turns[0][0]
            s1 = turns[1][0] if len(turns) >= 2 else None
            if s1 is not None and s0 == s1:
                alternating_ok = False
                errors.append("speaker_not_alternating_turn_2")
            else:
                for idx, (sp, _) in enumerate(turns):
                    expected_sp = s0 if idx % 2 == 0 else s1
                    if expected_sp is not None and sp != expected_sp:
                        alternating_ok = False
                        errors.append(
                            f"speaker_mismatch_turn_{idx + 1}:expected_{expected_sp}_got_{sp}"
                        )
                        break
        speakers_seen = list(dict.fromkeys(sp for sp, _ in turns))

    utterances = [u for _, u in turns]
    body_concat = "".join(utterances)
    total_chars = len(body_concat)

    if min_chars is not None and total_chars < min_chars:
        errors.append(f"char_count_too_short:{total_chars}_lt_{min_chars}")
    if max_chars is not None and total_chars > max_chars:
        errors.append(f"char_count_too_long:{total_chars}_gt_{max_chars}")

    missing_required = [term for term in required_terms if term not in body_concat]
    for term in missing_required:
        errors.append(f"missing_required_term:{term}")

    found_forbidden = [term for term in forbidden_terms if term in text]
    for term in found_forbidden:
        errors.append(f"forbidden_term_present:{term}")

    final_turn_chars = len(utterances[-1]) if utterances else 0
    if utterances and final_turn_chars > final_turn_max_chars:
        errors.append(
            f"final_turn_too_long:{final_turn_chars}_gt_{final_turn_max_chars}"
        )

    return {
        "ok": len(errors) == 0,
        "turn_count": len(turns),
        "speakers": speakers_seen,
        "alternating_ok": alternating_ok,
        "total_chars": total_chars,
        "final_turn_chars": final_turn_chars,
        "missing_required_terms": missing_required,
        "found_forbidden_terms": found_forbidden,
        "errors": errors,
    }


def parse_poem_bundle(text: str) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Parse candidate poem lines and the self-selection line from raw submission text."""
    candidates: List[Dict[str, Any]] = []
    selection_raw: Optional[str] = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        msel = _SELECTION_LINE_RE.match(line)
        if msel:
            selection_raw = msel.group(1).strip()
            continue
        mcand = _CANDIDATE_LINE_RE.match(line)
        if mcand:
            idx_str = mcand.group(1) or mcand.group(2)
            body = mcand.group(3).strip()
            mread = _READING_PAREN_RE.match(body)
            if mread:
                surface = mread.group(1).strip()
                reading = mread.group(2).strip()
            else:
                surface = body
                reading = body
            candidates.append(
                {
                    "index": int(idx_str),
                    "surface": surface,
                    "reading": reading,
                }
            )
    return candidates, selection_raw


def _resolve_selection(
    selection_raw: Optional[str],
    candidates: Sequence[Dict[str, Any]],
) -> Optional[int]:
    """Resolve selection line to a candidate index (1-based) or None."""
    if not selection_raw:
        return None
    m_idx = re.search(r"候補\s*([1-9])|^([1-9])$", selection_raw.strip())
    if m_idx:
        chosen = int(m_idx.group(1) or m_idx.group(2))
        valid_indices = {c["index"] for c in candidates}
        return chosen if chosen in valid_indices else None

    # Otherwise try matching normalized surface text
    mread = _READING_PAREN_RE.match(selection_raw.strip())
    sel_surface = mread.group(1).strip() if mread else selection_raw.strip()
    norm_sel = normalize_poem(sel_surface)
    for c in candidates:
        if normalize_poem(c["surface"]) == norm_sel:
            return int(c["index"])
    return None


def check_poem_bundle(
    text: str,
    *,
    expected_candidates: int = 3,
    forbidden_terms: Sequence[str] = (),
    target_mora: Tuple[int, int, int] = (5, 7, 5),
) -> Dict[str, Any]:
    """Validate Layer-1 mechanical constraints for a K=3 haiku/senryu bundle."""
    candidates, selection_raw = parse_poem_bundle(text)
    errors: List[str] = []

    if len(candidates) != expected_candidates:
        errors.append(
            f"candidate_count_mismatch:expected_{expected_candidates}_got_{len(candidates)}"
        )

    expected_indices = list(range(1, expected_candidates + 1))
    actual_indices = [c["index"] for c in candidates]
    if actual_indices != expected_indices:
        errors.append(
            f"candidate_indices_mismatch:expected_{expected_indices}_got_{actual_indices}"
        )

    mora_results: List[Dict[str, Any]] = []
    for c in candidates:
        res = check_575_reading(c["reading"], target=target_mora)
        mora_results.append({"index": c["index"], **res})
        if not res["ok"]:
            for err in res["errors"]:
                errors.append(f"candidate_{c['index']}:{err}")

    found_forbidden: List[str] = []
    for term in forbidden_terms:
        if term in text:
            found_forbidden.append(term)
            errors.append(f"forbidden_term_present:{term}")

    selected_index = _resolve_selection(selection_raw, candidates)
    if selection_raw is None:
        errors.append("missing_selection_line")
    elif selected_index is None:
        errors.append(f"invalid_selection:{selection_raw}")

    dedup = deduplicate_candidates(candidates)

    return {
        "ok": len(errors) == 0,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "mora_results": mora_results,
        "selection_raw": selection_raw,
        "selected_index": selected_index,
        "deduplication": dedup,
        "found_forbidden_terms": found_forbidden,
        "errors": errors,
    }


def validate_arm_templates_parity(templates_path: Path) -> Dict[str, Any]:
    """Verify SHA-256 locks and exact G3 vs G5 role-only parity in arm_templates_v1.json."""
    doc = json.loads(templates_path.read_text(encoding="utf-8"))
    errors: List[str] = []

    arms = doc.get("arms", {})
    for arm_id in ("G0_LONG_COT", "G3_SIX_ROLE_TOT", "G5_ROLE_FREE_MATCHED"):
        if arm_id not in arms:
            errors.append(f"missing_arm:{arm_id}")
            continue
        tpl = str(arms[arm_id]["template"])
        expected_sha = str(arms[arm_id]["template_sha256"])
        actual_sha = hashlib.sha256(tpl.encode("utf-8")).hexdigest()
        if actual_sha != expected_sha:
            errors.append(f"sha256_mismatch:{arm_id}")

    if "G3_SIX_ROLE_TOT" in arms and "G5_ROLE_FREE_MATCHED" in arms:
        transformed = str(arms["G3_SIX_ROLE_TOT"]["template"])
        for src, dst in doc["g3_vs_g5_parity_rule"]["role_to_neutral_map"]:
            if src not in transformed:
                errors.append(f"parity_rule_src_not_found:{src[:20]}")
            transformed = transformed.replace(src, dst)
        g5_tpl = str(arms["G5_ROLE_FREE_MATCHED"]["template"])
        if transformed != g5_tpl:
            errors.append("g3_vs_g5_non_role_diff_detected")
        for term in doc.get("g5_forbidden_role_terms", []):
            if term in g5_tpl:
                errors.append(f"g5_forbidden_role_term_present:{term}")

    return {"ok": len(errors) == 0, "errors": errors}
