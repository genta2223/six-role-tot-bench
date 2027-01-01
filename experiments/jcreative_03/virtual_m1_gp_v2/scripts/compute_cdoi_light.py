#!/usr/bin/env python3
"""D2: CDOI_V1_LIGHT deterministic similarity & overlap gate (strict unrounded > 50.0 NG)."""

from __future__ import annotations

import collections
import json
import math
import pathlib
import re
from typing import Any

from validate_blueprints import load_forbidden_templates, match_forbidden_templates

CONFIG_DIR = pathlib.Path(__file__).resolve().parents[1] / "config"
REQUIRED_METADATA_FEATURES = ("premise", "progression", "punchline", "techniques", "turn_rhythm")


def load_cdoi_config() -> dict[str, Any]:
    return json.loads((CONFIG_DIR / "cdoi_light_v1.json").read_text(encoding="utf-8"))


def normalize_japanese_text(text: str) -> str:
    """Normalize whitespace and punctuation for exact duplicate & span comparison."""
    s = re.sub(r"\s+", "", text)
    s = re.sub(r"[、。！？「」『』・,.!?…]", "", s)
    return s


def _char_ngrams(text: str, n_min: int = 2, n_max: int = 4) -> list[str]:
    clean = normalize_japanese_text(text)
    out: list[str] = []
    for n in range(n_min, n_max + 1):
        if len(clean) >= n:
            out.extend(clean[i : i + n] for i in range(len(clean) - n + 1))
    return out


def _build_frozen_idf(cfg: dict[str, Any]) -> dict[str, float]:
    ref_docs = cfg["frozen_reference_corpus"]["reference_documents"]
    n_docs = len(ref_docs)
    n_min, n_max = cfg["frozen_reference_corpus"]["ngram_range"]
    df: collections.Counter[str] = collections.Counter()
    for d in ref_docs:
        for g in set(_char_ngrams(d, n_min, n_max)):
            df[g] += 1
    return {g: math.log((n_docs + 1.0) / (c + 1.0)) + 1.0 for g, c in df.items()}


def _frozen_tfidf_cosine(text_a: str, text_b: str, idf: dict[str, float], default_idf: float) -> float:
    ga = collections.Counter(_char_ngrams(text_a))
    gb = collections.Counter(_char_ngrams(text_b))
    if not ga or not gb:
        return 0.0
    va = {g: tf * idf.get(g, default_idf) for g, tf in ga.items()}
    vb = {g: tf * idf.get(g, default_idf) for g, tf in gb.items()}
    na = math.sqrt(sum(w * w for w in va.values()))
    nb = math.sqrt(sum(w * w for w in vb.values()))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    small, large = (va, vb) if len(va) <= len(vb) else (vb, va)
    dot = sum(w * large.get(k, 0.0) for k, w in small.items())
    return max(0.0, min(1.0, dot / (na * nb)))


def longest_common_substring_chars(text_a: str, text_b: str) -> int:
    """Exact longest common substring length on normalized text (symmetric)."""
    a = normalize_japanese_text(text_a)
    b = normalize_japanese_text(text_b)
    if not a or not b:
        return 0
    if len(a) > len(b):
        a, b = b, a
    prev = [0] * (len(a) + 1)
    best = 0
    for ch_b in b:
        curr = [0] * (len(a) + 1)
        for i, ch_a in enumerate(a, start=1):
            if ch_a == ch_b:
                val = prev[i - 1] + 1
                curr[i] = val
                if val > best:
                    best = val
        prev = curr
    return best


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _linear_scale(val: float, low: float, high: float) -> float:
    if high <= low:
        return 1.0 if val >= high else 0.0
    return _clamp01((val - low) / (high - low))


def _script_plain_text(script: dict[str, Any]) -> str:
    if "plain_text" in script and isinstance(script["plain_text"], str):
        return script["plain_text"]
    turns = script.get("turns") or []
    return "".join(str(t.get("text") or "").strip() for t in turns)


def _jaccard_set(a: list[str], b: list[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def compute_cdoi_pair(
    script_a: dict[str, Any],
    script_b: dict[str, Any],
    cfg: dict[str, Any] | None = None,
    forbidden_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute symmetric CDOI_V1_LIGHT score and all 6 hard gates (zero silent missing-feature pass)."""
    c = cfg if cfg is not None else load_cdoi_config()
    fcfg = forbidden_cfg if forbidden_cfg is not None else load_forbidden_templates()
    pair_id = f"{script_a.get('script_id', 'A')}__vs__{script_b.get('script_id', 'B')}"

    # Hard Gate 6: MISSING_FEATURE_HOLD (never zero-fill missing required features!)
    missing_fields: list[str] = []
    for tag, sc in (("A", script_a), ("B", script_b)):
        txt = _script_plain_text(sc)
        if not txt.strip():
            missing_fields.append(f"{tag}:text")
        mf = sc.get("metadata_features")
        if not isinstance(mf, dict):
            missing_fields.append(f"{tag}:metadata_features")
            continue
        for k in REQUIRED_METADATA_FEATURES:
            v = mf.get(k)
            if v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, list) and len(v) == 0):
                missing_fields.append(f"{tag}:{k}")
    if missing_fields:
        return {
            "pair_id": pair_id,
            "cdoi_unrounded": None,
            "status": "HOLD",
            "components": {
                "q1_surface": None,
                "q2_premise": None,
                "q3_progression": None,
                "q4_punchline": None,
                "q5_rhythm_and_technique": None,
            },
            "hard_gate_triggers": ["MISSING_FEATURE_HOLD"],
            "missing_fields": missing_fields,
            "longest_common_substring_chars": 0,
        }

    idf = _build_frozen_idf(c)
    default_idf = math.log(len(c["frozen_reference_corpus"]["reference_documents"]) + 1.0) + 1.0
    params = c["calibration_params"]
    weights = c["weights"]

    txt_a = _script_plain_text(script_a)
    txt_b = _script_plain_text(script_b)
    norm_a = normalize_japanese_text(txt_a)
    norm_b = normalize_japanese_text(txt_b)
    lcs = longest_common_substring_chars(norm_a, norm_b)

    # O1: surface similarity (scaled char cosine + scaled span)
    cos_char = _frozen_tfidf_cosine(txt_a, txt_b, idf, default_idf)
    q1_char = _linear_scale(cos_char, float(params["L_char"]), float(params["U_char"]))
    q1_span = _linear_scale(float(lcs), float(params["L_span"]), float(params["U_span"]))
    q1 = 0.5 * q1_char + 0.5 * q1_span

    # O2: premise, O3: progression, O4: punchline (symmetric frozen TF-IDF cosine)
    mf_a = script_a["metadata_features"]
    mf_b = script_b["metadata_features"]
    q2 = _frozen_tfidf_cosine(str(mf_a["premise"]), str(mf_b["premise"]), idf, default_idf)
    q3 = _frozen_tfidf_cosine(str(mf_a["progression"]), str(mf_b["progression"]), idf, default_idf)
    q4 = _frozen_tfidf_cosine(str(mf_a["punchline"]), str(mf_b["punchline"]), idf, default_idf)

    # O5: rhythm & technique overlap
    tech_sim = _jaccard_set([str(x) for x in mf_a["techniques"]], [str(x) for x in mf_b["techniques"]])
    ra = float(mf_a["turn_rhythm"]) if isinstance(mf_a["turn_rhythm"], (int, float)) else 36.0
    rb = float(mf_b["turn_rhythm"]) if isinstance(mf_b["turn_rhythm"], (int, float)) else 36.0
    rhythm_sim = _clamp01(1.0 - abs(ra - rb) / 20.0)
    q5 = 0.7 * tech_sim + 0.3 * rhythm_sim

    cdoi_raw = 100.0 * (
        weights["O1_surface"] * q1
        + weights["O2_premise"] * q2
        + weights["O3_progression"] * q3
        + weights["O4_punchline"] * q4
        + weights["O5_rhythm_and_technique"] * q5
    )

    hard_gates: list[str] = []
    # HG-01: exact normalized duplicate
    if norm_a == norm_b:
        hard_gates.append("EXACT_NORMALIZED_DUPLICATE")
    # HG-02: calibrated distinctive contiguous span
    if lcs >= int(params["HG03_distinctive_span_chars"]):
        hard_gates.append("CALIBRATED_DISTINCTIVE_CONTIGUOUS_SPAN")
    # HG-03: calibrated premise & punchline dual high overlap
    if q2 >= float(params["HG04_premise_q2_threshold"]) and q4 >= float(params["HG04_punchline_q4_threshold"]):
        hard_gates.append("CALIBRATED_PREMISE_AND_PUNCHLINE_HIGH_OVERLAP")
    # HG-04: forbidden template reappearance
    if match_forbidden_templates(txt_a + " " + str(mf_a["premise"]), fcfg) or match_forbidden_templates(
        txt_b + " " + str(mf_b["premise"]), fcfg
    ):
        hard_gates.append("FORBIDDEN_TEMPLATE_REAPPEARANCE")
    # HG-05: same-duo script core reuse (persona/rhythm allowed; core reuse NG)
    same_duo = (
        isinstance(script_a.get("duo_id"), str)
        and script_a.get("duo_id") == script_b.get("duo_id")
        and script_a.get("script_id") != script_b.get("script_id")
    )
    if same_duo:
        core_sim = 100.0 * (0.45 * q2 + 0.25 * q3 + 0.30 * q4)
        if core_sim >= float(params.get("same_duo_core_reuse_cdoi_threshold", 48.0)):
            hard_gates.append("SAME_DUO_SCRIPT_REUSE")

    # Exact unrounded > 50.0 rule (50.000000 PASS if no hard gates; 50.000001 NG)
    status = "NG" if (cdoi_raw > float(c["ng_threshold_strict_gt"]) or len(hard_gates) > 0) else "PASS"

    return {
        "pair_id": pair_id,
        "cdoi_unrounded": cdoi_raw,
        "status": status,
        "components": {
            "q1_surface": q1,
            "q2_premise": q2,
            "q3_progression": q3,
            "q4_punchline": q4,
            "q5_rhythm_and_technique": q5,
        },
        "hard_gate_triggers": hard_gates,
        "longest_common_substring_chars": lcs,
    }


def evaluate_cdoi_decision_from_components(
    q1: float,
    q2: float,
    q3: float,
    q4: float,
    q5: float,
    hard_gates: list[str] | None = None,
    threshold: float = 50.0,
) -> tuple[float, str]:
    """Direct unrounded boundary evaluator (50.000000 PASS, 50.000001 NG)."""
    cdoi = 100.0 * (0.10 * q1 + 0.35 * q2 + 0.20 * q3 + 0.25 * q4 + 0.10 * q5)
    hgs = hard_gates or []
    return cdoi, ("NG" if (cdoi > threshold or len(hgs) > 0) else "PASS")
