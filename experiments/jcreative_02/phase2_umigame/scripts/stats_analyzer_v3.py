#!/usr/bin/env python3
"""Statistical analysis, exact sign-flip test, bootstrap, LOPO, and human sampler (V3.9)."""

from __future__ import annotations

import itertools
import math
import random
import re
import secrets
import unicodedata
from typing import Any

DEFAULT_SEED = 20261230
DEFAULT_BOOTSTRAP_N = 100000
KNOWN_MECHANISM_PROTOTYPES = {"P2_U07", "P2_U08"}
CONDITIONS_4 = [
    "C00_I_HIGH_D_OFF",
    "C01_I_HIGH_D_ON",
    "C10_I_LOW_D_OFF",
    "C11_I_LOW_D_ON",
]

HUMAN_AUDIT_BLINDING_PROTOCOL_NOTE = (
    "方式A（アクセス遮断前提）: 公開原型仕様の固定真相文を参照すると原型および情緒条件の照合が可能であるため、"
    "人間監査では評価者へ本公開パッケージ（human_audit_public.json）のみを提供し、"
    "公開仕様・生成プロンプト・非公開対応表へのアクセスを遮断する前提で運用する。"
)

HUMAN_AUDIT_FORBIDDEN_KEYS = {
    "condition_id",
    "prototype_id",
    "work_key",
    "factor_i",
    "factor_d",
    "solver_slot_map",
    "model_requested",
    "model_version",
    "slot_id",
}

HUMAN_AUDIT_LEAK_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"C00_I_HIGH_D_OFF|C01_I_HIGH_D_ON|C10_I_LOW_D_OFF|C11_I_LOW_D_ON"
    r"|C00|C01|C10|C11|I_HIGH|I_LOW|D_ON|D_OFF"
    r"|P2_U0[1-8]"
    r"|stage(?:1|2a|2b|3a|3b|4a|4b)"
    r")(?![A-Za-z0-9])",
    re.IGNORECASE,
)

# WP-N: Unbounded substring detection for ANON_/PAIR_ tokens (catches ASCII-adjacent e.g. xANON_...z)
ANON_ID_LEAK_RE = re.compile(r"ANON_[0-9A-F]{12}", re.IGNORECASE)
EXPORT_PAIR_ID_LEAK_RE = re.compile(r"PAIR_[0-9A-F]{16}", re.IGNORECASE)
EXACT_ANON_ID_RE = re.compile(r"^ANON_[0-9A-F]{12}$")
EXACT_PAIR_ID_RE = re.compile(r"^PAIR_[0-9A-F]{16}$")


class HumanAuditBlindLeakError(ValueError):
    """Raised when forbidden metadata or blind identifiers leak into human_audit_public."""


def _check_leak_string(text: str, location: str) -> None:
    norm = unicodedata.normalize("NFKC", text)
    m = HUMAN_AUDIT_LEAK_RE.search(norm)
    if m:
        raise HumanAuditBlindLeakError(
            f"HUMAN_AUDIT_BLIND_LEAK_DETECTED: leaked token '{m.group(0)}' at {location}"
        )
    m_anon = ANON_ID_LEAK_RE.search(norm)
    if m_anon:
        raise HumanAuditBlindLeakError(
            f"HUMAN_AUDIT_BLIND_LEAK_DETECTED: leaked internal anon_id '{m_anon.group(0)}' at {location}"
        )
    m_pair = EXPORT_PAIR_ID_LEAK_RE.search(norm)
    if m_pair:
        raise HumanAuditBlindLeakError(
            f"HUMAN_AUDIT_BLIND_LEAK_DETECTED: leaked export_pair_id '{m_pair.group(0)}' at {location}"
        )


def _scan_recursive_no_exceptions(obj: Any, path: str) -> None:
    """Stage 2 recursive leak scan with zero ID exceptions."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            ks = str(k)
            ks_norm = unicodedata.normalize("NFKC", ks).lower()
            if ks_norm in HUMAN_AUDIT_FORBIDDEN_KEYS:
                raise HumanAuditBlindLeakError(
                    f"HUMAN_AUDIT_BLIND_LEAK_DETECTED: forbidden key '{ks}' at {path}"
                )
            _check_leak_string(ks, f"{path}.<key:{ks}>")
            _scan_recursive_no_exceptions(v, f"{path}.{ks}")
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            _scan_recursive_no_exceptions(item, f"{path}[{i}]")
    elif isinstance(obj, str):
        _check_leak_string(obj, path)


def validate_human_audit_public_no_leaks(obj: Any, path: str = "root") -> None:
    """Two-stage validation: (1) strict ASCII top-level ID format/type, (2) recursive leak scan (WP-N)."""
    if isinstance(obj, list) and path == "root":
        for i, item in enumerate(obj):
            item_path = f"{path}[{i}]"
            if not isinstance(item, dict):
                _scan_recursive_no_exceptions(item, item_path)
                continue
            # Stage 1: Validate top-level keys & exact ASCII anonymous_id / export_pair_id
            for k, v in item.items():
                ks = str(k)
                ks_norm = unicodedata.normalize("NFKC", ks).lower()
                if ks_norm in HUMAN_AUDIT_FORBIDDEN_KEYS:
                    raise HumanAuditBlindLeakError(
                        f"HUMAN_AUDIT_BLIND_LEAK_DETECTED: forbidden key '{ks}' at {item_path}"
                    )
                if ks == "anonymous_id":
                    if type(v) is not str or not EXACT_ANON_ID_RE.fullmatch(v):
                        raise HumanAuditBlindLeakError(
                            f"HUMAN_AUDIT_BLIND_LEAK_DETECTED: invalid top-level anonymous_id {v!r} at {item_path}"
                        )
                    continue
                if ks == "export_pair_id":
                    if type(v) is not str or not EXACT_PAIR_ID_RE.fullmatch(v):
                        raise HumanAuditBlindLeakError(
                            f"HUMAN_AUDIT_BLIND_LEAK_DETECTED: invalid top-level export_pair_id {v!r} at {item_path}"
                        )
                    continue
                if ks_norm in ("anonymous_id", "export_pair_id"):
                    raise HumanAuditBlindLeakError(
                        f"HUMAN_AUDIT_BLIND_LEAK_DETECTED: non-canonical ID key '{ks}' at {item_path}"
                    )
                # Stage 2: Scan all other keys and values recursively with zero ID exceptions
                _check_leak_string(ks, f"{item_path}.<key:{ks}>")
                _scan_recursive_no_exceptions(v, f"{item_path}.{ks}")
        return
    _scan_recursive_no_exceptions(obj, path)


def merge_human_audit_public_and_private(
    public_pkg: list[dict[str, Any]],
    private_key: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Strictly validate export_pair_id & anonymous_id format/set equality before merging (WP-K)."""
    if not isinstance(public_pkg, list) or not isinstance(private_key, list):
        raise ValueError("INVALID_AUDIT_PACKAGE_TYPE: expected lists")
    if len(public_pkg) == 0 or len(public_pkg) != len(private_key):
        raise ValueError(
            f"AUDIT_PACKAGE_LEN_MISMATCH: public={len(public_pkg)}, private={len(private_key)}"
        )
    pub_pairs = {x.get("export_pair_id") for x in public_pkg}
    priv_pairs = {x.get("export_pair_id") for x in private_key}
    if (
        len(pub_pairs) != 1
        or len(priv_pairs) != 1
        or not isinstance(next(iter(pub_pairs)), str)
        or not EXACT_PAIR_ID_RE.fullmatch(next(iter(pub_pairs)))
    ):
        raise ValueError(f"INVALID_EXPORT_PAIR_ID: public={pub_pairs}, private={priv_pairs}")
    if pub_pairs != priv_pairs:
        raise ValueError(f"EXPORT_PAIR_ID_MISMATCH: public={pub_pairs} != private={priv_pairs}")

    pub_ids = [x.get("anonymous_id") for x in public_pkg]
    priv_ids = [x.get("anonymous_id") for x in private_key]
    for side, ids in (("public", pub_ids), ("private", priv_ids)):
        for aid in ids:
            if not isinstance(aid, str) or not EXACT_ANON_ID_RE.fullmatch(aid):
                raise ValueError(f"INVALID_ANONYMOUS_ID_FORMAT:{side}:{aid!r}")
    if len(pub_ids) != len(set(pub_ids)) or len(priv_ids) != len(set(priv_ids)):
        raise ValueError("DUPLICATE_ANONYMOUS_ID_IN_AUDIT_MERGE")
    if set(pub_ids) != set(priv_ids):
        raise ValueError("ANONYMOUS_ID_SET_MISMATCH_IN_AUDIT_MERGE")

    priv_by_id = {x["anonymous_id"]: x for x in private_key}
    return [{**item, "private_meta": priv_by_id[item["anonymous_id"]]} for item in public_pkg]


def compute_prototype_deltas(
    cell_values: dict[str, dict[str, float]],
) -> dict[str, dict[str, float]]:
    """Compute Delta_I, Delta_D, Delta_ID per prototype with fixed sign convention."""
    out: dict[str, dict[str, float]] = {}
    for pid in sorted(cell_values.keys()):
        c = cell_values[pid]
        c00 = float(c["C00_I_HIGH_D_OFF"])
        c01 = float(c["C01_I_HIGH_D_ON"])
        c10 = float(c["C10_I_LOW_D_OFF"])
        c11 = float(c["C11_I_LOW_D_ON"])
        out[pid] = {
            "Delta_I": ((c00 + c01) - (c10 + c11)) / 2.0,
            "Delta_D": ((c01 + c11) - (c00 + c10)) / 2.0,
            "Delta_ID": (c01 - c00) - (c11 - c10),
        }
    return out


def exact_sign_flip_test(deltas: list[float]) -> dict[str, Any]:
    """Dynamic exact 2^n_valid two-sided sign-flip randomization test."""
    n = len(deltas)
    if n == 0:
        return {
            "n_valid": 0,
            "n_nonzero": 0,
            "n_permutations": 0,
            "min_achievable_p": None,
            "mean_delta": None,
            "p_value_two_sided": None,
            "assumption": "sign_symmetry_under_H0",
        }
    n_nonzero = sum(1 for d in deltas if not math.isclose(d, 0.0, abs_tol=1e-12))
    obs_abs = abs(sum(deltas))
    n_perm = 1 << n
    extreme = 0
    for signs in itertools.product((-1.0, 1.0), repeat=n):
        stat = abs(sum(s * d for s, d in zip(signs, deltas)))
        if stat >= obs_abs - 1e-12:
            extreme += 1
    min_p = (2.0 / (1 << n_nonzero)) if n_nonzero > 0 else 1.0
    return {
        "n_valid": n,
        "n_nonzero": n_nonzero,
        "n_permutations": n_perm,
        "min_achievable_p": min(1.0, min_p),
        "mean_delta": sum(deltas) / n,
        "p_value_two_sided": extreme / n_perm,
        "assumption": "sign_symmetry_under_H0",
    }


def holm_bonferroni(p_values: dict[str, float], alpha: float = 0.05) -> dict[str, dict[str, Any]]:
    """Holm-Bonferroni step-down multiplicity correction."""
    items = sorted(p_values.items(), key=lambda kv: kv[1])
    m = len(items)
    results: dict[str, dict[str, Any]] = {}
    running_max = 0.0
    rejected_all_prev = True
    for rank_idx, (name, raw_p) in enumerate(items):
        adj = min(1.0, raw_p * (m - rank_idx))
        if adj < running_max:
            adj = running_max
        else:
            running_max = adj
        reject = rejected_all_prev and (adj <= alpha)
        if not reject:
            rejected_all_prev = False
        results[name] = {
            "raw_p": raw_p,
            "adjusted_p": adj,
            "reject_h0": reject,
            "alpha": alpha,
        }
    return results


def prototype_block_bootstrap(
    deltas: list[float],
    n_resamples: int = DEFAULT_BOOTSTRAP_N,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Prototype-block percentile 95% bootstrap CI (default 100,000 resamples)."""
    n = len(deltas)
    if n == 0:
        return {"mean": None, "ci_low": None, "ci_high": None, "n_resamples": 0, "seed": seed}
    rng = random.Random(seed)
    means = [0.0] * n_resamples
    inv_n = 1.0 / n
    for i in range(n_resamples):
        acc = 0.0
        for _ in range(n):
            acc += deltas[rng.randrange(n)]
        means[i] = acc * inv_n
    means.sort()
    lo_idx = int(0.025 * (n_resamples - 1))
    hi_idx = int(0.975 * (n_resamples - 1))
    return {
        "mean": sum(deltas) * inv_n,
        "ci_low": means[lo_idx],
        "ci_high": means[hi_idx],
        "n_resamples": n_resamples,
        "seed": seed,
        "method": "prototype_block_percentile",
    }


def lopo_sensitivity(deltas_by_proto: dict[str, float]) -> dict[str, Any]:
    """Leave-One-Prototype-Out sensitivity analysis."""
    pids = sorted(deltas_by_proto.keys())
    if len(pids) <= 1:
        return {"lopo_means": {}, "min_mean": None, "max_mean": None}
    lopo_means: dict[str, float] = {}
    for omitted in pids:
        rem = [deltas_by_proto[p] for p in pids if p != omitted]
        lopo_means[omitted] = sum(rem) / len(rem)
    vals = list(lopo_means.values())
    return {
        "lopo_means": lopo_means,
        "min_mean": min(vals),
        "max_mean": max(vals),
    }


def exclude_known_mechanism_sensitivity(
    deltas_by_proto: dict[str, float],
) -> dict[str, Any]:
    """Exploratory sensitivity excluding KNOWN_MECHANISM_NEW_SETTING (U07, U08)."""
    kept = {
        pid: val
        for pid, val in sorted(deltas_by_proto.items())
        if pid not in KNOWN_MECHANISM_PROTOTYPES
    }
    vals = list(kept.values())
    sf = exact_sign_flip_test(vals)
    return {
        "excluded_prototypes": sorted(KNOWN_MECHANISM_PROTOTYPES),
        "kept_prototypes": sorted(kept.keys()),
        "sign_flip": sf,
    }


def classify_decision_pattern(
    work_lock_decision: str,
    solver_divergent: bool,
    interaction_sig: bool,
    d_instant_kill_increase: bool,
    i_low_relative_k5_increase: bool | None,
    i_low_absolute_k5_withdraw: bool | None,
    d_aha_sig_increase: bool,
    d_warmth_increase: bool,
    i_low_ik_sig_decrease: bool,
    i_low_per_maintained: bool,
    d_aha_sig_negative: bool = False,
) -> dict[str, Any]:
    """Priority-ordered decision classifier separating scientific_pattern & operational_recommendation.

    V3.2 rules:
      - Stopped / halted states ALWAYS take highest priority and NEVER emit P1..P6.
      - Significant negative aha effect (d_aha_sig_negative) FORBIDS P1 and records
        D_ADVERSE_AHA_EFFECT.
      - i_low_absolute_k5_withdraw == True ALWAYS sets operational_recommendation = 'WITHDRAW_LOW'
        even if scientific_pattern == 'P4'.
    """
    if work_lock_decision == "P7_OPERATION_FAILED":
        return {
            "primary_pattern": "P7",
            "scientific_pattern": "P7",
            "operational_recommendation": "STOP",
            "matched_patterns": ["P7"],
            "withdraw_low_due_to_absolute_k5": i_low_absolute_k5_withdraw,
            "pattern_P5_relative_deterioration": i_low_relative_k5_increase,
            "d_adverse_aha_effect": False,
        }
    if work_lock_decision != "PROCEED_TO_STAGE2":
        return {
            "primary_pattern": work_lock_decision,
            "scientific_pattern": work_lock_decision,
            "operational_recommendation": "STOP",
            "matched_patterns": [work_lock_decision],
            "withdraw_low_due_to_absolute_k5": i_low_absolute_k5_withdraw,
            "pattern_P5_relative_deterioration": i_low_relative_k5_increase,
            "d_adverse_aha_effect": False,
        }

    matched: list[str] = []
    if solver_divergent:
        matched.append("P8")
    if interaction_sig:
        matched.append("P6")
    if d_aha_sig_negative:
        matched.append("D_ADVERSE_AHA_EFFECT")
    if d_instant_kill_increase:
        matched.append("P3")
    if i_low_relative_k5_increase is True:
        matched.append("P5")
    if d_aha_sig_increase and not d_instant_kill_increase and not d_aha_sig_negative:
        matched.append("P2")
    if (
        i_low_ik_sig_decrease
        and i_low_per_maintained
        and i_low_relative_k5_increase is not True
    ):
        matched.append("P4")
    if (
        d_warmth_increase
        and not d_aha_sig_increase
        and not d_aha_sig_negative
        and not d_instant_kill_increase
    ):
        matched.append("P1")

    scientific = matched[0] if matched else "INCONCLUSIVE"
    if i_low_absolute_k5_withdraw is True:
        op_rec = "WITHDRAW_LOW"
    elif d_aha_sig_negative or d_instant_kill_increase:
        op_rec = "REVISE_D"
    elif scientific in ("P2", "P4", "P1"):
        op_rec = "ADOPT_OR_CONTINUE"
    else:
        op_rec = "HOLD_FOR_REVIEW"

    p1_interp = (
        "温かさ上昇・納得感への有意な影響を検出せず（同等性・非劣性は未証明）"
        if scientific == "P1"
        else ""
    )
    interp_note = (
        "P1の温かさ上昇条件は記述的平均差 mean_delta > 0.0 による判定であり、統計的有意上昇（p < 0.05）とは区別される。"
        if scientific == "P1"
        else ""
    )
    return {
        "primary_pattern": scientific,
        "scientific_pattern": scientific,
        "operational_recommendation": op_rec,
        "pattern_interpretation": p1_interp,
        "interpretation_note": interp_note,
        "matched_patterns": matched if matched else ["INCONCLUSIVE"],
        "withdraw_low_due_to_absolute_k5": i_low_absolute_k5_withdraw,
        "pattern_P5_relative_deterioration": i_low_relative_k5_increase,
        "d_adverse_aha_effect": d_aha_sig_negative,
    }


def sample_human_spot_audit_16(
    works: list[dict[str, Any]],
    seed: int = DEFAULT_SEED,
) -> list[dict[str, Any]]:
    """Deterministic stratified sampling (2 per valid prototype: 16 for n=8, 14 for n=7)."""
    by_proto: dict[str, dict[str, dict[str, Any]]] = {}
    for w in works:
        by_proto.setdefault(w["prototype_id"], {})[w["condition_id"]] = w

    pids = sorted(by_proto.keys())
    if len(pids) not in (7, 8):
        raise ValueError(f"Expected 7 or 8 prototypes for audit sampling, got {len(pids)}")

    pair_pool = [
        ("C00_I_HIGH_D_OFF", "C01_I_HIGH_D_ON"),
        ("C10_I_LOW_D_OFF", "C11_I_LOW_D_ON"),
        ("C00_I_HIGH_D_OFF", "C10_I_LOW_D_OFF"),
        ("C01_I_HIGH_D_ON", "C11_I_LOW_D_ON"),
        ("C00_I_HIGH_D_OFF", "C11_I_LOW_D_ON"),
        ("C01_I_HIGH_D_ON", "C10_I_LOW_D_OFF"),
        ("C00_I_HIGH_D_OFF", "C11_I_LOW_D_ON"),
        ("C01_I_HIGH_D_ON", "C10_I_LOW_D_OFF"),
    ]
    rng = random.Random(seed)
    rng.shuffle(pair_pool)

    sampled: list[dict[str, Any]] = []
    for pid, (c1, c2) in zip(pids, pair_pool[: len(pids)]):
        sampled.append(by_proto[pid][c1])
        sampled.append(by_proto[pid][c2])
    return sampled


def _shuffle_no_adjacent_prototype(items: list[dict[str, Any]], sys_rng: random.Random) -> list[dict[str, Any]]:
    """Cryptographically shuffle presentation order; avoid adjacent same-prototype pairs when possible."""
    arr = list(items)
    if len(arr) <= 2:
        sys_rng.shuffle(arr)
        return arr
    best = list(arr)
    for _ in range(32):
        sys_rng.shuffle(arr)
        if all(arr[i]["prototype_id"] != arr[i + 1]["prototype_id"] for i in range(len(arr) - 1)):
            return list(arr)
        best = list(arr)
    return best


def build_human_audit_package(
    sampled_works: list[dict[str, Any]],
    works_by_key: dict[str, dict[str, Any]],
    solver_logs: dict[str, dict[str, dict[str, Any]]],
    atoms_by_id: dict[str, dict[str, Any]],
    seed: int = DEFAULT_SEED,
    solver_statuses: dict[str, dict[str, str]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Build blind human audit package with CSPRNG order/IDs & recursive leak scan (V3.3-M-01, M-02)."""
    del seed  # Presentation order & public IDs are strictly independent of extraction seed (V3.3-M-01)
    sys_rng = secrets.SystemRandom()
    ordered_works = _shuffle_no_adjacent_prototype(sampled_works, sys_rng)
    export_pair_id = f"PAIR_{secrets.token_hex(8).upper()}"

    public_package: list[dict[str, Any]] = []
    private_key_map: list[dict[str, Any]] = []
    used_ids: set[str] = set()

    for item in ordered_works:
        pid = item["prototype_id"]
        cond = item["condition_id"]
        wk = f"{pid}__{cond}"
        anon_id = f"ANON_{secrets.token_hex(6).upper()}"
        while anon_id in used_ids:
            anon_id = f"ANON_{secrets.token_hex(6).upper()}"
        used_ids.add(anon_id)

        w = works_by_key.get(wk, {})
        atom_entry = atoms_by_id.get(pid, {})

        solver_entries = []
        scorable_cnt = 0
        for label, s_key in (("SOLVER_1", "stage2a"), ("SOLVER_2", "stage2b")):
            slog = solver_logs.get(s_key, {}).get(wk)
            st = (solver_statuses or {}).get(s_key, {}).get(wk, "MISSING")
            if isinstance(slog, dict) and slog.get("primary_hypothesis"):
                scorable_cnt += 1
                solver_entries.append(
                    {
                        "solver_slot": label,
                        "scorable": True,
                        "primary_hypothesis": slog["primary_hypothesis"],
                        "secondary_hypothesis": slog.get("secondary_hypothesis", ""),
                        "first_yes_no_question": slog.get("first_yes_no_question", ""),
                    }
                )
            else:
                marker = f"[TECHNICAL_MISSING: {st}]"
                solver_entries.append(
                    {
                        "solver_slot": label,
                        "scorable": False,
                        "primary_hypothesis": marker,
                        "secondary_hypothesis": marker,
                        "first_yes_no_question": marker,
                    }
                )

        public_package.append(
            {
                "export_pair_id": export_pair_id,
                "blinding_protocol_note": HUMAN_AUDIT_BLINDING_PROTOCOL_NOTE,
                "anonymous_id": anon_id,
                "puzzle": w.get("puzzle", ""),
                "truth": w.get("truth", ""),
                "scorable_solver_responses_count": scorable_cnt,
                "core_atoms": {
                    "required_atoms": atom_entry.get("required_atoms", []),
                    "decisive_atom_ids": atom_entry.get("decisive_atom_ids", []),
                    "accepted_alternatives": atom_entry.get("accepted_alternatives", []),
                    "boundary_rules": atom_entry.get("boundary_rules", ""),
                    "non_hits": atom_entry.get("non_hits", []),
                },
                "solver_responses": solver_entries,
            }
        )
        private_key_map.append(
            {
                "export_pair_id": export_pair_id,
                "anonymous_id": anon_id,
                "prototype_id": pid,
                "condition_id": cond,
                "work_key": wk,
                "solver_slot_map": {"SOLVER_1": "stage2a", "SOLVER_2": "stage2b"},
            }
        )

    validate_human_audit_public_no_leaks(public_package)
    return public_package, private_key_map


def compute_cohens_kappa(labels_a: list[str], labels_b: list[str]) -> dict[str, Any]:
    """Compute exact agreement rate and Cohen's kappa (explicitly null if pe == 1.0)."""
    if len(labels_a) != len(labels_b) or len(labels_a) == 0:
        return {
            "n": 0,
            "agreement_rate": None,
            "kappa": None,
            "kappa_status": "UNDEFINED_EMPTY_OR_MISMATCH",
        }
    n = len(labels_a)
    po = sum(1 for a, b in zip(labels_a, labels_b) if a == b) / n
    cats = sorted(set(labels_a) | set(labels_b))
    pe = 0.0
    for c in cats:
        pa = sum(1 for a in labels_a if a == c) / n
        pb = sum(1 for b in labels_b if b == c) / n
        pe += pa * pb
    if math.isclose(1.0 - pe, 0.0, abs_tol=1e-12):
        return {
            "n": n,
            "agreement_rate": po,
            "kappa": None,
            "kappa_status": "UNDEFINED_ZERO_DENOMINATOR_CONSTANT_MARGINALS",
        }
    return {
        "n": n,
        "agreement_rate": po,
        "kappa": (po - pe) / (1.0 - pe),
        "kappa_status": "OK",
    }
