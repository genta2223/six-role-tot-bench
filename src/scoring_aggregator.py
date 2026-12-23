"""Blind scoring aggregator, 2-tier Plan A evaluator, Pareto ROI analyzer, and late unblinder (Commit 5).

Plan A Architecture & Scientific Guards:
1. Two-tier locked group sets in pre_unblind_lock.json (caller override FORBIDDEN):
   - expected_objective_groups: ['G0_direct', 'G0_cot', 'G1', 'G2', 'G3', 'G4', 'G5'] (7 groups; 420 responses)
   - expected_blinded_groups:   ['G2', 'G3', 'G4', 'G5'] (4 groups; 240 responses x 3 raters)
   - Secondary rubric scores for G0_direct, G0_cot, G1 MUST remain None (imputation forbidden).
2. Mandatory 3-rater set ('human', 'neon', 'chatgpt'), immutable raw_scores_sha256,
   packet_sha256 match, and post-score-lock Blinding Integrity Guess Test (4-group chance = 25%,
   Wilson 95% CI lower > 0.25 or accuracy > 0.40 -> BLINDING_LEAK_WARNING).
3. Exact Cartesian product enforcement + post-unblind lock binding (FIX-01 & FIX-03).
4. Objective Token Efficiency OPT_g = 1000 * O_g / T_g and Pareto Frontier over
   estimated_cost_usd, total_billed_tokens, and elapsed_sec across all 7 groups.
5. Comparison hierarchy:
   - Primary: G3 - G2
   - Mechanism: G3 - G5 (+ equivalence check) and G5 - G2 (checklist effect)
   - Ablation: G3 - G4
   - Exploratory ROI Secondary (Primary Objective only): G3 - G0_direct, G3 - G0_cot, G3 - G1

Scientific Guards:
- AST assert == 0
- No missing value imputation
- Pre-unblind lock mandatory before unblinding
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple


RUBRIC_AXES: Tuple[str, ...] = ("A1", "A2", "A3", "A4", "A5")
AXIS_MIN = 0.0
AXIS_MAX = 20.0
VALID_RATER_TYPES = frozenset({"ai_panel", "human_rater"})
REQUIRED_RATER_ROLES: FrozenSet[str] = frozenset({"human", "neon", "chatgpt"})

DEFAULT_OBJECTIVE_GROUPS: Tuple[str, ...] = (
    "G0_direct",
    "G0_cot",
    "G1",
    "G2",
    "G3",
    "G4",
    "G5",
)
DEFAULT_BLINDED_GROUPS: Tuple[str, ...] = ("G2", "G3", "G4", "G5")
DEFAULT_UNMATCHED_BASELINE_GROUPS: Tuple[str, ...] = ("G0_direct", "G0_cot", "G1")
DEFAULT_EXPECTED_REPLICATIONS: Tuple[str, ...] = (
    "rep_01",
    "rep_02",
    "rep_03",
    "rep_04",
    "rep_05",
)
VALID_BLINDED_GROUP_IDS: FrozenSet[str] = frozenset(DEFAULT_BLINDED_GROUPS)
WILSON_Z_95 = 1.959963984540054
BLINDING_ACCURACY_WARNING_THRESHOLD = 0.40


class ScoringAggregationError(ValueError):
    """Base error for scoring aggregation and unblinding."""


class MissingScoreError(ScoringAggregationError):
    """Raised when any required score or metadata field is missing (imputation forbidden)."""


class CommitMismatchError(ScoringAggregationError):
    """Raised when independent evaluation raters did not evaluate the exact same commit SHA."""


class ScoreIntegrityError(ScoringAggregationError):
    """Raised when submitted raw_scores_sha256 is missing, empty, or does not match raw scores."""


class PacketHashMismatchError(ScoringAggregationError):
    """Raised when packet_sha256 is missing or inconsistent across raters or blind key map."""


class MissingRequiredRaterError(ScoringAggregationError):
    """Raised when the required 3-rater set (human, neon, chatgpt) is incomplete."""


class MissingGroupGuessError(ScoringAggregationError):
    """Raised when Blinding Integrity Guess Test (group_guesses) is missing or incomplete."""


class DuplicateUnitError(ScoringAggregationError):
    """Raised when duplicate (task_id, replication_id) or candidate entries are supplied."""


class IncompleteSuiteError(ScoringAggregationError):
    """Raised when suite task/replication/group completeness does not match expected design."""


class BlindKeyIntegrityError(ScoringAggregationError):
    """Raised when the blind key seal or packet digest does not match."""


class PreUnblindLockError(ScoringAggregationError):
    """Raised when pre_unblind_lock.json is missing, unlocked, tampered, or mismatched."""


class PreregisteredUnitSetMismatchError(ScoringAggregationError):
    """Raised when actual units or caller-supplied group sets conflict with the pre-registered lock."""


class UnblindLockBindingError(ScoringAggregationError):
    """Raised when post-unblind aggregation lock SHA-256 or target_commit_sha does not match unit bindings."""


def _parse_axis_score(value: Any, context: str) -> float:
    if value is None or value == "":
        raise MissingScoreError(f"Missing score in {context} (imputation forbidden).")
    if isinstance(value, bool):
        raise MissingScoreError(f"Boolean is not a valid score in {context}.")
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise MissingScoreError(f"Non-numeric score {value!r} in {context}.") from exc
    if math.isnan(num) or math.isinf(num):
        raise MissingScoreError(f"NaN/Inf score in {context} (imputation forbidden).")
    if num < AXIS_MIN or num > AXIS_MAX:
        raise ScoringAggregationError(
            f"Score {num} out of bounds [{AXIS_MIN}, {AXIS_MAX}] in {context}."
        )
    return num


def _infer_rater_role(panel_id: str, rater_type: str, explicit_role: Optional[str]) -> str:
    if explicit_role is not None:
        role = str(explicit_role).strip().lower()
        if role:
            return role
    if rater_type == "human_rater":
        return "human"
    lowered = panel_id.lower()
    if "human" in lowered:
        return "human"
    if "neon" in lowered:
        return "neon"
    if "chatgpt" in lowered or "gpt" in lowered:
        return "chatgpt"
    return lowered


def compute_raw_scores_sha256(
    panel_id: str,
    target_commit_sha: str,
    task_id: str,
    replication_id: str,
    scores: Mapping[str, Mapping[str, float]],
    packet_sha256: Optional[str] = None,
) -> str:
    """Compute immutable SHA-256 fingerprint of a rater's raw submitted scores."""
    canonical_scores = {
        str(cand): {axis: float(scores[cand][axis]) for axis in RUBRIC_AXES}
        for cand in sorted(scores.keys())
    }
    payload: Dict[str, Any] = {
        "panel_id": panel_id,
        "target_commit_sha": target_commit_sha,
        "task_id": task_id,
        "replication_id": replication_id,
        "scores": canonical_scores,
    }
    if packet_sha256 is not None:
        payload["packet_sha256"] = packet_sha256
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def wilson_score_interval(
    successes: int,
    total: int,
    z: float = WILSON_Z_95,
) -> Tuple[float, float]:
    """Compute 95% Wilson score confidence interval for a binomial proportion."""
    if total <= 0 or successes < 0 or successes > total:
        raise ScoringAggregationError(f"Invalid binomial counts: successes={successes}, total={total}.")
    p_hat = successes / float(total)
    z2 = z * z
    denom = 1.0 + z2 / float(total)
    center = (p_hat + z2 / (2.0 * total)) / denom
    margin = (z / denom) * math.sqrt((p_hat * (1.0 - p_hat) + z2 / (4.0 * total)) / float(total))
    lower = max(0.0, center - margin)
    upper = min(1.0, center + margin)
    return lower, upper


def load_panel_scores(file_path: Path) -> Dict[str, Any]:
    """Load a rater's blind scoring file (JSON or CSV) with strict validation."""
    suffix = file_path.suffix.lower()
    if suffix == ".json":
        data = json.loads(file_path.read_text(encoding="utf-8"))
        return _validate_panel_payload(data, source=str(file_path))
    if suffix == ".csv":
        return _load_panel_csv(file_path)
    raise ScoringAggregationError(f"Unsupported panel score format: {file_path.suffix}")


def _load_panel_csv(file_path: Path) -> Dict[str, Any]:
    rows: List[Dict[str, str]] = []
    with file_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            rows.append(dict(row))
    if not rows:
        raise MissingScoreError(f"CSV file {file_path} contains no rows.")

    panel_id = (rows[0].get("panel_id") or "").strip()
    rater_type = (rows[0].get("rater_type") or "ai_panel").strip()
    rater_role = (rows[0].get("rater_role") or "").strip() or None
    commit_sha = (rows[0].get("target_commit_sha") or "").strip()
    packet_sha = (rows[0].get("packet_sha256") or "").strip()
    task_id = (rows[0].get("task_id") or "").strip()
    replication_id = (rows[0].get("replication_id") or "rep_01").strip()
    raw_hash = (rows[0].get("raw_scores_sha256") or "").strip()
    scores: Dict[str, Dict[str, float]] = {}
    guesses: Dict[str, str] = {}

    for idx, row in enumerate(rows):
        if (row.get("target_commit_sha") or "").strip() != commit_sha:
            raise CommitMismatchError(f"Inconsistent target_commit_sha in CSV row {idx + 2}.")
        if (row.get("packet_sha256") or "").strip() != packet_sha:
            raise PacketHashMismatchError(f"Inconsistent packet_sha256 in CSV row {idx + 2}.")
        cand_id = (row.get("candidate_id") or "").strip()
        if not cand_id:
            raise MissingScoreError(f"Missing candidate_id in CSV row {idx + 2}.")
        if cand_id in scores:
            raise DuplicateUnitError(f"Duplicate candidate_id '{cand_id}' in CSV row {idx + 2}.")
        axis_map: Dict[str, float] = {}
        for axis in RUBRIC_AXES:
            axis_map[axis] = _parse_axis_score(row.get(axis), f"{file_path}:{cand_id}.{axis}")
        scores[cand_id] = axis_map
        guess_val = (row.get("group_guess") or "").strip()
        if guess_val:
            guesses[cand_id] = guess_val

    return _validate_panel_payload(
        {
            "panel_id": panel_id,
            "rater_type": rater_type,
            "rater_role": rater_role,
            "target_commit_sha": commit_sha,
            "packet_sha256": packet_sha,
            "task_id": task_id,
            "replication_id": replication_id,
            "scores": scores,
            "raw_scores_sha256": raw_hash,
            "group_guesses": guesses if guesses else None,
        },
        source=str(file_path),
    )


def _validate_panel_payload(payload: Mapping[str, Any], source: str) -> Dict[str, Any]:
    panel_id = payload.get("panel_id")
    rater_type = payload.get("rater_type", "ai_panel")
    explicit_role = payload.get("rater_role")
    commit_sha = payload.get("target_commit_sha")
    packet_sha = payload.get("packet_sha256")
    task_id = payload.get("task_id")
    replication_id = payload.get("replication_id", "rep_01")
    raw_scores = payload.get("scores")
    provided_hash = payload.get("raw_scores_sha256")
    guesses = payload.get("group_guesses")

    if not panel_id or not isinstance(panel_id, str):
        raise MissingScoreError(f"Missing panel_id in {source}.")
    if rater_type not in VALID_RATER_TYPES:
        raise ScoringAggregationError(f"Invalid rater_type '{rater_type}' in {source}.")
    if not commit_sha or not isinstance(commit_sha, str) or len(commit_sha) != 40:
        raise MissingScoreError(f"Missing or invalid 40-char target_commit_sha in {source}.")
    if not packet_sha or not isinstance(packet_sha, str) or len(packet_sha) != 64:
        raise PacketHashMismatchError(f"Missing or invalid 64-char packet_sha256 in {source}.")
    if not task_id or not isinstance(task_id, str):
        raise MissingScoreError(f"Missing task_id in {source}.")
    if not replication_id or not isinstance(replication_id, str):
        raise MissingScoreError(f"Missing replication_id in {source}.")
    if not isinstance(raw_scores, Mapping) or not raw_scores:
        raise MissingScoreError(f"Missing scores mapping in {source}.")

    validated_scores: Dict[str, Dict[str, float]] = {}
    for cand_id, axes in raw_scores.items():
        if not isinstance(axes, Mapping):
            raise MissingScoreError(f"Axes for {cand_id} in {source} must be a mapping.")
        axis_scores: Dict[str, float] = {}
        for axis in RUBRIC_AXES:
            axis_scores[axis] = _parse_axis_score(axes.get(axis), f"{source}:{cand_id}.{axis}")
        validated_scores[str(cand_id)] = axis_scores

    if not provided_hash or not isinstance(provided_hash, str) or len(provided_hash) != 64:
        raise ScoreIntegrityError(
            f"Missing or invalid 64-char raw_scores_sha256 for {panel_id} ({source})."
        )
    hash_with_pkt = compute_raw_scores_sha256(
        panel_id=panel_id,
        target_commit_sha=commit_sha,
        task_id=task_id,
        replication_id=replication_id,
        scores=validated_scores,
        packet_sha256=packet_sha,
    )
    hash_without_pkt = compute_raw_scores_sha256(
        panel_id=panel_id,
        target_commit_sha=commit_sha,
        task_id=task_id,
        replication_id=replication_id,
        scores=validated_scores,
        packet_sha256=None,
    )
    if provided_hash not in (hash_with_pkt, hash_without_pkt):
        raise ScoreIntegrityError(
            f"Immutable raw_scores_sha256 mismatch for {panel_id} ({source}): "
            f"expected {provided_hash}, computed {hash_with_pkt}."
        )

    if not isinstance(guesses, Mapping) or not guesses:
        raise MissingGroupGuessError(
            f"Missing Blinding Integrity Guess Test (group_guesses) for {panel_id} ({source})."
        )
    validated_guesses: Dict[str, str] = {}
    for cand_id in validated_scores.keys():
        gval = guesses.get(cand_id)
        if not isinstance(gval, str) or gval not in VALID_BLINDED_GROUP_IDS:
            raise MissingGroupGuessError(
                f"Missing or invalid blinded group_guess (must be in {sorted(VALID_BLINDED_GROUP_IDS)}) "
                f"for {cand_id} in {panel_id} ({source}): got {gval!r}."
            )
        validated_guesses[cand_id] = gval

    inferred_role = _infer_rater_role(panel_id, rater_type, explicit_role)
    return {
        "panel_id": panel_id,
        "rater_type": rater_type,
        "rater_role": inferred_role,
        "target_commit_sha": commit_sha,
        "packet_sha256": packet_sha,
        "task_id": task_id,
        "replication_id": replication_id,
        "scores": validated_scores,
        "raw_scores_sha256": provided_hash,
        "group_guesses": validated_guesses,
    }


def _average_ranks(values: Sequence[float]) -> Tuple[List[float], float]:
    n = len(values)
    indexed = sorted(enumerate(values), key=lambda pair: pair[1])
    ranks = [0.0] * n
    tie_correction = 0.0
    i = 0
    while i < n:
        j = i
        while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j + 2) / 2.0
        for pos in range(i, j + 1):
            ranks[indexed[pos][0]] = avg_rank
        t = j - i + 1
        if t > 1:
            tie_correction += float(t**3 - t)
        i = j + 1
    return ranks, tie_correction


def compute_icc_2_1_and_3_1(matrix: Sequence[Sequence[float]]) -> Tuple[Optional[float], Optional[float]]:
    n = len(matrix)
    if n < 2:
        return None, None
    k = len(matrix[0])
    if k < 2 or any(len(row) != k for row in matrix):
        return None, None

    grand_mean = sum(sum(row) for row in matrix) / float(n * k)
    row_means = [sum(row) / float(k) for row in matrix]
    col_means = [sum(matrix[i][j] for i in range(n)) / float(n) for j in range(k)]

    ss_between = k * sum((rm - grand_mean) ** 2 for rm in row_means)
    ss_raters = n * sum((cm - grand_mean) ** 2 for cm in col_means)
    ss_error = sum(
        (matrix[i][j] - row_means[i] - col_means[j] + grand_mean) ** 2
        for i in range(n)
        for j in range(k)
    )

    bms = ss_between / float(n - 1)
    jms = ss_raters / float(k - 1)
    ems = ss_error / float((n - 1) * (k - 1))

    denom_2_1 = bms + (k - 1) * ems + (k / float(n)) * (jms - ems)
    denom_3_1 = bms + (k - 1) * ems

    icc_2_1 = (bms - ems) / denom_2_1 if denom_2_1 != 0.0 else None
    icc_3_1 = (bms - ems) / denom_3_1 if denom_3_1 != 0.0 else None
    return icc_2_1, icc_3_1


def compute_kendalls_w(matrix: Sequence[Sequence[float]]) -> Optional[float]:
    n = len(matrix)
    if n < 2:
        return None
    k = len(matrix[0])
    if k < 2 or any(len(row) != k for row in matrix):
        return None

    rank_sums = [0.0] * n
    total_tie_corr = 0.0
    for j in range(k):
        col = [matrix[i][j] for i in range(n)]
        ranks, tie_corr = _average_ranks(col)
        total_tie_corr += tie_corr
        for i in range(n):
            rank_sums[i] += ranks[i]

    mean_rank_sum = sum(rank_sums) / float(n)
    s_stat = sum((rs - mean_rank_sum) ** 2 for rs in rank_sums)
    denom = (k**2) * (n**3 - n) - k * total_tie_corr
    if denom <= 0.0:
        return None
    return (12.0 * s_stat) / float(denom)


def compute_kendalls_tau_b(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    n = len(xs)
    if n < 2 or len(ys) != n:
        return None
    concordant = 0
    discordant = 0
    ties_x = 0
    ties_y = 0
    for i in range(n):
        for j in range(i + 1, n):
            dx = xs[i] - xs[j]
            dy = ys[i] - ys[j]
            if dx == 0.0 and dy == 0.0:
                continue
            if dx == 0.0:
                ties_x += 1
            elif dy == 0.0:
                ties_y += 1
            elif dx * dy > 0.0:
                concordant += 1
            else:
                discordant += 1
    denom = math.sqrt((concordant + discordant + ties_x) * (concordant + discordant + ties_y))
    if denom == 0.0:
        return None
    return (concordant - discordant) / denom


def _pearson_r(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    n = len(xs)
    if n < 2 or len(ys) != n:
        return None
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    den_x = math.sqrt(sum((x - mean_x) ** 2 for x in xs))
    den_y = math.sqrt(sum((y - mean_y) ** 2 for y in ys))
    if den_x == 0.0 or den_y == 0.0:
        return None
    return num / (den_x * den_y)


def aggregate_blind_raters(
    raters: Sequence[Mapping[str, Any]],
    objective_scores: Optional[Mapping[str, float]] = None,
    required_rater_roles: Sequence[str] = ("human", "neon", "chatgpt"),
) -> Dict[str, Any]:
    """Aggregate independent blind raters for the 4 blinded groups (G2..G5 -> CAND_1..CAND_4)."""
    if len(raters) < len(required_rater_roles):
        raise MissingRequiredRaterError(
            f"At least {len(required_rater_roles)} required raters ({list(required_rater_roles)}) must be supplied."
        )

    validated = [_validate_panel_payload(r, source=f"rater_{i}") for i, r in enumerate(raters)]
    ref = validated[0]
    ref_cands = set(ref["scores"].keys())

    panel_ids_seen: set[str] = set()
    present_roles: set[str] = set()
    has_human_type = False

    for r in validated:
        if r["panel_id"] in panel_ids_seen:
            raise DuplicateUnitError(f"Duplicate panel_id '{r['panel_id']}' in raters.")
        panel_ids_seen.add(r["panel_id"])
        present_roles.add(r["rater_role"])
        if r["rater_type"] == "human_rater":
            has_human_type = True
        if r["target_commit_sha"] != ref["target_commit_sha"]:
            raise CommitMismatchError(
                f"Raters evaluated different commits: {ref['target_commit_sha']} vs {r['target_commit_sha']}."
            )
        if r["packet_sha256"] != ref["packet_sha256"]:
            raise PacketHashMismatchError(
                f"Raters evaluated different packets: {ref['packet_sha256']} vs {r['packet_sha256']}."
            )
        if r["task_id"] != ref["task_id"] or r["replication_id"] != ref["replication_id"]:
            raise ScoringAggregationError(
                f"Raters evaluated different units: ({ref['task_id']}, {ref['replication_id']}) "
                f"vs ({r['task_id']}, {r['replication_id']})."
            )
        if set(r["scores"].keys()) != ref_cands:
            raise MissingScoreError(
                f"Candidate mismatch across raters (imputation forbidden): "
                f"{sorted(ref_cands)} vs {sorted(r['scores'].keys())}."
            )

    missing_roles = sorted(set(required_rater_roles) - present_roles)
    if missing_roles:
        raise MissingRequiredRaterError(
            f"Missing required rater role(s): {missing_roles} (present={sorted(present_roles)})."
        )
    if "human" in required_rater_roles and not has_human_type:
        raise MissingRequiredRaterError(
            "An independent human rater with rater_type='human_rater' is strictly required."
        )

    sorted_cands = sorted(ref_cands)
    totals_matrix: List[List[float]] = []
    candidate_summary: Dict[str, Dict[str, Any]] = {}
    disagreement_flags: List[Dict[str, Any]] = []

    for cand in sorted_cands:
        rater_totals: Dict[str, float] = {}
        row_totals: List[float] = []
        for r in validated:
            tot = sum(r["scores"][cand].values())
            rater_totals[r["panel_id"]] = round(tot, 4)
            row_totals.append(tot)
        totals_matrix.append(row_totals)

        axis_consensus: Dict[str, float] = {}
        for axis in RUBRIC_AXES:
            vals = [r["scores"][cand][axis] for r in validated]
            axis_consensus[axis] = round(sum(vals) / len(vals), 4)
            spread = max(vals) - min(vals)
            if spread >= 5.0:
                disagreement_flags.append(
                    {
                        "candidate_id": cand,
                        "axis": axis,
                        "by_rater": {r["panel_id"]: r["scores"][cand][axis] for r in validated},
                        "spread": round(spread, 4),
                    }
                )

        obj_val: Optional[float] = None
        if objective_scores is not None:
            if cand not in objective_scores or objective_scores[cand] is None:
                raise MissingScoreError(f"Missing objective score for {cand} (imputation forbidden).")
            raw_obj = float(objective_scores[cand])
            if math.isnan(raw_obj) or raw_obj < 0.0 or raw_obj > 1.0:
                raise ScoringAggregationError(
                    f"Objective score for {cand} must be in [0.0, 1.0], got {raw_obj}."
                )
            obj_val = round(raw_obj, 6)

        candidate_summary[cand] = {
            "primary_objective_score": obj_val,
            "secondary_consensus_total": round(sum(row_totals) / len(row_totals), 4),
            "secondary_by_rater": rater_totals,
            "axis_consensus": axis_consensus,
        }

    icc_2_1, icc_3_1 = compute_icc_2_1_and_3_1(totals_matrix)
    kendall_w = compute_kendalls_w(totals_matrix)

    pairwise_metrics: Dict[str, Dict[str, Any]] = {}
    all_pair_maes: List[float] = []
    for i in range(len(validated)):
        for j in range(i + 1, len(validated)):
            xs = [totals_matrix[row_idx][i] for row_idx in range(len(sorted_cands))]
            ys = [totals_matrix[row_idx][j] for row_idx in range(len(sorted_cands))]
            mae = sum(abs(a - b) for a, b in zip(xs, ys)) / len(xs)
            all_pair_maes.append(mae)
            pr = _pearson_r(xs, ys)
            tau_b = compute_kendalls_tau_b(xs, ys)
            pair_key = f"{validated[i]['panel_id']}__vs__{validated[j]['panel_id']}"
            pairwise_metrics[pair_key] = {
                "total_score_mae": round(mae, 4),
                "pearson_r": round(pr, 6) if pr is not None else None,
                "kendalls_tau_b": round(tau_b, 6) if tau_b is not None else None,
            }

    consensus_mean = sum(c["secondary_consensus_total"] for c in candidate_summary.values()) / len(sorted_cands)
    per_rater_diagnostics: Dict[str, Dict[str, Any]] = {}
    for col_idx, r in enumerate(validated):
        col_vals = [totals_matrix[row_idx][col_idx] for row_idx in range(len(sorted_cands))]
        rmean = sum(col_vals) / len(col_vals)
        per_rater_diagnostics[r["panel_id"]] = {
            "rater_type": r["rater_type"],
            "rater_role": r["rater_role"],
            "raw_scores_sha256": r["raw_scores_sha256"],
            "mean_total_score": round(rmean, 4),
            "bias_vs_consensus_mean": round(rmean - consensus_mean, 4),
        }

    group_guesses_by_rater = {r["panel_id"]: r["group_guesses"] for r in validated}

    return {
        "blinded": True,
        "task_id": ref["task_id"],
        "replication_id": ref["replication_id"],
        "target_commit_sha": ref["target_commit_sha"],
        "packet_sha256": ref["packet_sha256"],
        "raters": [
            {
                "panel_id": r["panel_id"],
                "rater_type": r["rater_type"],
                "rater_role": r["rater_role"],
                "raw_scores_sha256": r["raw_scores_sha256"],
            }
            for r in validated
        ],
        "has_human_rater": has_human_type,
        "present_rater_roles": sorted(present_roles),
        "inter_rater_agreement": {
            "icc_2_1": round(icc_2_1, 6) if icc_2_1 is not None else None,
            "icc_3_1": round(icc_3_1, 6) if icc_3_1 is not None else None,
            "kendalls_w": round(kendall_w, 6) if kendall_w is not None else None,
            "mean_pairwise_mae": round(sum(all_pair_maes) / len(all_pair_maes), 4),
            "pairwise": pairwise_metrics,
            "disagreement_flags_ge_5": disagreement_flags,
        },
        "per_rater_diagnostics": per_rater_diagnostics,
        "group_guesses_by_rater": group_guesses_by_rater,
        "candidates": candidate_summary,
    }


def create_pre_unblind_lock(
    target_commit_sha: str,
    expected_task_ids: Sequence[str],
    expected_replication_ids: Sequence[str] = DEFAULT_EXPECTED_REPLICATIONS,
    expected_objective_groups: Sequence[str] = DEFAULT_OBJECTIVE_GROUPS,
    expected_blinded_groups: Sequence[str] = DEFAULT_BLINDED_GROUPS,
    exclusion_flags: Optional[Mapping[str, Any]] = None,
    excluded_task_ids: Sequence[str] = (),
    excluded_units: Sequence[str] = (),
    bootstrap_resamples: int = 10000,
    bootstrap_seed: int = 20261219,
    confidence_level: float = 0.95,
    sesoi_primary_objective: float = 0.08,
    equivalence_margin_primary: float = 0.05,
    sesoi_secondary_rubric: float = 5.0,
    equivalence_margin_secondary: float = 3.0,
) -> Dict[str, Any]:
    """Create a cryptographically sealed pre_unblind_lock.json for Plan A 2-tier evaluation."""
    if not isinstance(target_commit_sha, str) or len(target_commit_sha) != 40:
        raise PreUnblindLockError("target_commit_sha must be a 40-char hex string.")
    if not expected_task_ids or not expected_replication_ids:
        raise PreUnblindLockError("expected_task_ids and expected_replication_ids must be non-empty.")
    if not expected_objective_groups or not expected_blinded_groups:
        raise PreUnblindLockError("expected_objective_groups and expected_blinded_groups must be non-empty.")
    if not set(expected_blinded_groups).issubset(set(expected_objective_groups)):
        raise PreUnblindLockError("expected_blinded_groups must be a subset of expected_objective_groups.")
    if bootstrap_resamples < 100:
        raise PreUnblindLockError("bootstrap_resamples must be >= 100.")
    if not (0.0 < confidence_level < 1.0):
        raise PreUnblindLockError("confidence_level must be in (0, 1).")

    norm_expected_tasks = sorted({str(t) for t in expected_task_ids})
    norm_expected_reps = sorted({str(r) for r in expected_replication_ids})
    norm_obj_groups = sorted({str(g) for g in expected_objective_groups})
    norm_blind_groups = sorted({str(g) for g in expected_blinded_groups})
    norm_flags = dict(sorted((exclusion_flags or {}).items()))
    norm_excluded_tasks = sorted({str(t) for t in excluded_task_ids})
    norm_excluded_units = sorted({str(u) for u in excluded_units})

    core = {
        "schema_version": "4.0.0",
        "locked": True,
        "target_commit_sha": target_commit_sha,
        "expected_task_ids": norm_expected_tasks,
        "expected_replication_ids": norm_expected_reps,
        "expected_objective_groups": norm_obj_groups,
        "expected_blinded_groups": norm_blind_groups,
        "bootstrap_resamples": int(bootstrap_resamples),
        "bootstrap_seed": int(bootstrap_seed),
        "confidence_level": float(confidence_level),
        "sesoi_primary_objective": float(sesoi_primary_objective),
        "equivalence_margin_primary": float(equivalence_margin_primary),
        "sesoi_secondary_rubric": float(sesoi_secondary_rubric),
        "equivalence_margin_secondary": float(equivalence_margin_secondary),
        "excluded_task_ids": norm_excluded_tasks,
        "excluded_units": norm_excluded_units,
        "exclusion_flags": norm_flags,
    }
    encoded = json.dumps(core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    lock_payload = dict(core)
    lock_payload["lock_sha256"] = hashlib.sha256(encoded).hexdigest()
    return lock_payload


def verify_pre_unblind_lock(
    lock_payload: Optional[Mapping[str, Any]],
    expected_commit_sha: Optional[str] = None,
) -> None:
    """Verify pre_unblind_lock.json exists, is locked, untampered, and matches commit SHA."""
    if not isinstance(lock_payload, Mapping):
        raise PreUnblindLockError("Pre-unblind lock is required before unblinding.")
    required = (
        "schema_version",
        "locked",
        "target_commit_sha",
        "expected_task_ids",
        "expected_replication_ids",
        "expected_objective_groups",
        "expected_blinded_groups",
        "bootstrap_resamples",
        "bootstrap_seed",
        "confidence_level",
        "sesoi_primary_objective",
        "equivalence_margin_primary",
        "sesoi_secondary_rubric",
        "equivalence_margin_secondary",
        "excluded_task_ids",
        "excluded_units",
        "exclusion_flags",
        "lock_sha256",
    )
    for field_name in required:
        if field_name not in lock_payload or lock_payload[field_name] is None:
            raise PreUnblindLockError(f"Pre-unblind lock missing required field '{field_name}'.")
    if lock_payload["locked"] is not True:
        raise PreUnblindLockError("Pre-unblind lock is not locked (locked != True).")
    if (
        not lock_payload["expected_task_ids"]
        or not lock_payload["expected_replication_ids"]
        or not lock_payload["expected_objective_groups"]
        or not lock_payload["expected_blinded_groups"]
    ):
        raise PreUnblindLockError("Pre-unblind lock expected ID lists must be non-empty.")
    if expected_commit_sha is not None and lock_payload["target_commit_sha"] != expected_commit_sha:
        raise PreUnblindLockError(
            f"Pre-unblind lock commit SHA mismatch: {lock_payload['target_commit_sha']} vs {expected_commit_sha}."
        )
    core = {k: lock_payload[k] for k in required if k != "lock_sha256"}
    computed = hashlib.sha256(
        json.dumps(core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    if computed != lock_payload["lock_sha256"]:
        raise PreUnblindLockError("Pre-unblind lock SHA-256 integrity verification failed.")


def verify_blind_key_seal(blind_key_map: Mapping[str, Any]) -> None:
    """Verify the SHA-256 seal of the separated blind key map before unblinding."""
    required = (
        "task_id",
        "replication_id",
        "seed_commitment_sha256",
        "packet_sha256",
        "candidate_to_group",
        "key_seal_sha256",
    )
    for field_name in required:
        if field_name not in blind_key_map or blind_key_map[field_name] is None:
            raise BlindKeyIntegrityError(f"Blind key map missing required field '{field_name}'.")

    canonical = json.dumps(
        {
            "task_id": blind_key_map["task_id"],
            "replication_id": blind_key_map["replication_id"],
            "seed_commitment_sha256": blind_key_map["seed_commitment_sha256"],
            "packet_sha256": blind_key_map["packet_sha256"],
            "candidate_to_group": blind_key_map["candidate_to_group"],
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    computed = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if computed != blind_key_map["key_seal_sha256"]:
        raise BlindKeyIntegrityError("Blind key seal SHA-256 verification failed.")


def _evaluate_guess_accuracy(
    correct: int,
    total: int,
    num_groups: int = 4,
    accuracy_warning_threshold: float = BLINDING_ACCURACY_WARNING_THRESHOLD,
) -> Dict[str, Any]:
    chance = 1.0 / float(num_groups)
    acc = correct / float(total)
    ci_low, ci_high = wilson_score_interval(correct, total)
    leak_warning = (ci_low > chance) or (acc > accuracy_warning_threshold)
    return {
        "correct": correct,
        "total": total,
        "accuracy": round(acc, 4),
        "chance_level": round(chance, 4),
        "accuracy_warning_threshold": accuracy_warning_threshold,
        "wilson_ci_95": {
            "lower": round(ci_low, 4),
            "upper": round(ci_high, 4),
        },
        "status": "BLINDING_LEAK_WARNING" if leak_warning else "PASS",
    }


def _validate_resource_entry(res: Mapping[str, Any], context: str) -> Dict[str, Any]:
    total_tok = res.get("total_billed_tokens", res.get("output_tokens"))
    out_tok = res.get("output_tokens", total_tok)
    cost = res.get("estimated_cost_usd")
    elapsed = res.get("elapsed_sec")
    if isinstance(total_tok, bool) or not isinstance(total_tok, int) or total_tok <= 0:
        raise MissingScoreError(f"Invalid or missing total_billed_tokens in {context}: {total_tok!r}")
    if isinstance(out_tok, bool) or not isinstance(out_tok, int) or out_tok <= 0:
        raise MissingScoreError(f"Invalid or missing output_tokens in {context}: {out_tok!r}")
    if isinstance(cost, bool) or not isinstance(cost, (int, float)) or math.isnan(float(cost)) or float(cost) < 0.0:
        raise MissingScoreError(f"Invalid or missing estimated_cost_usd in {context}: {cost!r}")
    if isinstance(elapsed, bool) or not isinstance(elapsed, (int, float)) or math.isnan(float(elapsed)) or float(elapsed) <= 0.0:
        raise MissingScoreError(f"Invalid or missing elapsed_sec in {context}: {elapsed!r}")
    return {
        "output_tokens": int(out_tok),
        "total_billed_tokens": int(total_tok),
        "estimated_cost_usd": round(float(cost), 8),
        "elapsed_sec": round(float(elapsed), 4),
    }


def unblind_results(
    blind_aggregate: Mapping[str, Any],
    blind_key_map: Mapping[str, Any],
    pre_unblind_lock: Optional[Mapping[str, Any]],
    group_resources: Optional[Mapping[str, Mapping[str, Any]]] = None,
    unmatched_baseline_objectives: Optional[Mapping[str, float]] = None,
    required_rater_roles: Sequence[str] = ("human", "neon", "chatgpt"),
) -> Dict[str, Any]:
    """Final-stage unblinding for blinded 4 groups (G2..G5) plus optional attachment of G0/G1 objective baselines."""
    verify_pre_unblind_lock(
        pre_unblind_lock,
        expected_commit_sha=blind_aggregate.get("target_commit_sha"),
    )
    verify_blind_key_seal(blind_key_map)

    present_roles = set(blind_aggregate.get("present_rater_roles") or [])
    missing_roles = sorted(set(required_rater_roles) - present_roles)
    if missing_roles or ("human" in required_rater_roles and not blind_aggregate.get("has_human_rater")):
        raise MissingRequiredRaterError(
            f"Unblinding rejected: required rater roles {list(required_rater_roles)} not satisfied."
        )

    agg_pkt_sha = blind_aggregate.get("packet_sha256")
    key_pkt_sha = blind_key_map.get("packet_sha256")
    if not agg_pkt_sha or agg_pkt_sha != key_pkt_sha:
        raise PacketHashMismatchError(
            f"Packet SHA-256 mismatch during unblinding: aggregate={agg_pkt_sha} vs key={key_pkt_sha}."
        )

    if (
        blind_aggregate.get("task_id") != blind_key_map.get("task_id")
        or blind_aggregate.get("replication_id") != blind_key_map.get("replication_id")
    ):
        raise BlindKeyIntegrityError("Unit (task_id, replication_id) mismatch during unblinding.")

    mapping: Mapping[str, str] = blind_key_map["candidate_to_group"]
    blind_candidates: Mapping[str, Any] = blind_aggregate["candidates"]
    if set(mapping.keys()) != set(blind_candidates.keys()):
        raise BlindKeyIntegrityError("Candidate keys in blind map do not match blind aggregate.")

    locked_blinded = set(pre_unblind_lock["expected_blinded_groups"])
    if set(mapping.values()) != locked_blinded:
        raise PreregisteredUnitSetMismatchError(
            f"Blinded key map groups {sorted(mapping.values())} do not match locked expected_blinded_groups {sorted(locked_blinded)}."
        )

    guesses_by_rater = blind_aggregate.get("group_guesses_by_rater")
    if not isinstance(guesses_by_rater, Mapping) or not guesses_by_rater:
        raise MissingGroupGuessError("Unblinding rejected: group_guesses_by_rater is missing.")

    by_group: Dict[str, Dict[str, Any]] = {}
    for cand_id, group_id in sorted(mapping.items()):
        entry = dict(blind_candidates[cand_id])
        entry["source_candidate_id"] = cand_id
        entry["blinded_subjective_evaluated"] = True
        if group_resources is not None:
            if group_id not in group_resources:
                raise MissingScoreError(f"Missing resource metrics for group '{group_id}' (imputation forbidden).")
            res = _validate_resource_entry(group_resources[group_id], context=f"{blind_aggregate['task_id']}.{group_id}")
            entry.update(res)
            entry["qpt_auxiliary"] = round(
                1000.0 * entry["secondary_consensus_total"] / float(res["output_tokens"]), 4
            )
            if entry["primary_objective_score"] is not None:
                entry["opt_primary"] = round(
                    1000.0 * entry["primary_objective_score"] / float(res["total_billed_tokens"]), 6
                )
        by_group[group_id] = entry

    # Attach G0_direct, G0_cot, G1 objective-only baselines (Secondary MUST be None; imputation forbidden)
    if unmatched_baseline_objectives is not None:
        for base_gid, raw_obj in sorted(unmatched_baseline_objectives.items()):
            if base_gid in by_group:
                raise DuplicateUnitError(f"Baseline group '{base_gid}' duplicates a blinded group.")
            if raw_obj is None or isinstance(raw_obj, bool):
                raise MissingScoreError(f"Missing objective score for baseline '{base_gid}' (imputation forbidden).")
            fobj = float(raw_obj)
            if math.isnan(fobj) or fobj < 0.0 or fobj > 1.0:
                raise ScoringAggregationError(f"Objective score for '{base_gid}' must be in [0, 1], got {fobj}.")
            base_entry: Dict[str, Any] = {
                "primary_objective_score": round(fobj, 6),
                "secondary_consensus_total": None,
                "secondary_by_rater": None,
                "axis_consensus": None,
                "source_candidate_id": None,
                "blinded_subjective_evaluated": False,
            }
            if group_resources is not None:
                if base_gid not in group_resources:
                    raise MissingScoreError(f"Missing resource metrics for baseline '{base_gid}' (imputation forbidden).")
                res = _validate_resource_entry(group_resources[base_gid], context=f"{blind_aggregate['task_id']}.{base_gid}")
                base_entry.update(res)
                base_entry["opt_primary"] = round(
                    1000.0 * fobj / float(res["total_billed_tokens"]), 6
                )
            by_group[base_gid] = base_entry

    guess_audit_by_rater: Dict[str, Any] = {}
    total_correct = 0
    total_guesses = 0
    for rater_id, guesses in sorted(guesses_by_rater.items()):
        correct = 0
        total = 0
        for cand_id, true_group in mapping.items():
            if cand_id not in guesses:
                raise MissingGroupGuessError(f"Missing group_guess for {cand_id} from rater '{rater_id}'.")
            total += 1
            if guesses[cand_id] == true_group:
                correct += 1
        total_correct += correct
        total_guesses += total
        guess_audit_by_rater[rater_id] = _evaluate_guess_accuracy(
            correct, total, num_groups=len(mapping)
        )

    overall_guess_audit = _evaluate_guess_accuracy(
        total_correct, total_guesses, num_groups=len(mapping)
    )

    return {
        "blinded": False,
        "task_id": blind_aggregate["task_id"],
        "replication_id": blind_aggregate["replication_id"],
        "target_commit_sha": blind_aggregate["target_commit_sha"],
        "packet_sha256": key_pkt_sha,
        "pre_unblind_lock_sha256": pre_unblind_lock["lock_sha256"],
        "inter_rater_agreement": blind_aggregate["inter_rater_agreement"],
        "per_rater_diagnostics": blind_aggregate["per_rater_diagnostics"],
        "blinding_integrity_guess_audit": {
            "overall": overall_guess_audit,
            "by_rater": guess_audit_by_rater,
        },
        "groups": dict(sorted(by_group.items())),
    }


def compute_pareto_frontier(
    group_profiles: Mapping[str, Mapping[str, float]],
    objective_key: str,
    resource_key: str,
) -> Dict[str, Any]:
    """Identify the non-dominated Pareto Frontier (maximize objective_key, minimize resource_key)."""
    groups = sorted(group_profiles.keys())
    frontier: List[str] = []
    dominated_by: Dict[str, List[str]] = {}

    for g_a in groups:
        obj_a = float(group_profiles[g_a][objective_key])
        res_a = float(group_profiles[g_a][resource_key])
        dominators: List[str] = []
        for g_b in groups:
            if g_a == g_b:
                continue
            obj_b = float(group_profiles[g_b][objective_key])
            res_b = float(group_profiles[g_b][resource_key])
            if obj_b >= obj_a and res_b <= res_a and (obj_b > obj_a or res_b < res_a):
                dominators.append(g_b)
        if not dominators:
            frontier.append(g_a)
        else:
            dominated_by[g_a] = dominators

    return {
        "objective_metric": objective_key,
        "resource_metric": resource_key,
        "pareto_frontier_groups": frontier,
        "dominated_groups": dominated_by,
    }


def _task_cluster_bootstrap_stats(
    task_diffs: Sequence[float],
    resamples: int,
    seed: int,
    confidence_level: float = 0.95,
    equivalence_margin: Optional[float] = None,
) -> Dict[str, Any]:
    n_tasks = len(task_diffs)
    if n_tasks == 0:
        raise MissingScoreError("No task-level differences available for bootstrap CI.")

    mean_diff = sum(task_diffs) / float(n_tasks)
    wins = sum(1 for d in task_diffs if d > 0.0)
    losses = sum(1 for d in task_diffs if d < 0.0)
    ties = sum(1 for d in task_diffs if d == 0.0)

    rng = random.Random(seed)
    boot_means: List[float] = []
    for _ in range(resamples):
        sample_sum = 0.0
        for _ in range(n_tasks):
            sample_sum += task_diffs[rng.randrange(n_tasks)]
        boot_means.append(sample_sum / float(n_tasks))
    boot_means.sort()

    alpha = 1.0 - confidence_level
    low_idx = max(0, min(resamples - 1, int(math.floor((alpha / 2.0) * resamples))))
    high_idx = max(0, min(resamples - 1, int(math.ceil((1.0 - alpha / 2.0) * resamples)) - 1))
    ci_low = boot_means[low_idx]
    ci_high = boot_means[high_idx]

    out: Dict[str, Any] = {
        "task_count": n_tasks,
        "mean_diff": round(mean_diff, 6),
        "win_loss_tie": {
            "wins": wins,
            "losses": losses,
            "ties": ties,
            "win_rate": round(wins / float(n_tasks), 4),
            "loss_rate": round(losses / float(n_tasks), 4),
            "tie_rate": round(ties / float(n_tasks), 4),
        },
        "cluster_bootstrap_ci": {
            "confidence_level": confidence_level,
            "resamples": resamples,
            "seed": seed,
            "lower": round(ci_low, 6),
            "upper": round(ci_high, 6),
        },
    }
    if equivalence_margin is not None:
        out["equivalence_margin"] = equivalence_margin
        out["within_equivalence_margin"] = bool(
            ci_low >= -equivalence_margin and ci_high <= equivalence_margin
        )
    return out


def compute_suite_statistics(
    unblinded_units: Sequence[Mapping[str, Any]],
    pre_unblind_lock: Mapping[str, Any],
    expected_objective_groups: Optional[Sequence[str]] = None,
    expected_blinded_groups: Optional[Sequence[str]] = None,
    expected_groups: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Compute Plan A 2-tier statistics, OPT, and Pareto Frontier.

    FIX-01 strictness: Caller arguments CANNOT override pre_unblind_lock group sets.
    Any mismatch between caller-passed group sets and lock group sets raises
    PreregisteredUnitSetMismatchError immediately.
    """
    verify_pre_unblind_lock(pre_unblind_lock)
    if not unblinded_units:
        raise MissingScoreError("No unblinded units provided for suite statistics.")

    lock_sha = str(pre_unblind_lock["lock_sha256"])
    lock_commit = str(pre_unblind_lock["target_commit_sha"])
    exp_tasks = list(pre_unblind_lock["expected_task_ids"])
    exp_reps = list(pre_unblind_lock["expected_replication_ids"])
    locked_obj_groups = list(pre_unblind_lock["expected_objective_groups"])
    locked_blind_groups = list(pre_unblind_lock["expected_blinded_groups"])

    # FIX-01: Forbid caller override of locked group sets
    if expected_groups is not None and set(expected_groups) != set(locked_obj_groups):
        raise PreregisteredUnitSetMismatchError(
            f"Caller attempted to override locked expected_objective_groups {locked_obj_groups} "
            f"with expected_groups={sorted(expected_groups)}."
        )
    if expected_objective_groups is not None and set(expected_objective_groups) != set(locked_obj_groups):
        raise PreregisteredUnitSetMismatchError(
            f"Caller attempted to override locked expected_objective_groups {locked_obj_groups} "
            f"with {sorted(expected_objective_groups)}."
        )
    if expected_blinded_groups is not None and set(expected_blinded_groups) != set(locked_blind_groups):
        raise PreregisteredUnitSetMismatchError(
            f"Caller attempted to override locked expected_blinded_groups {locked_blind_groups} "
            f"with {sorted(expected_blinded_groups)}."
        )

    obj_group_set = set(locked_obj_groups)
    blind_group_set = set(locked_blind_groups)
    unblinded_only_set = obj_group_set - blind_group_set

    seen_units: set[Tuple[str, str]] = set()
    actual_obj_triples: set[Tuple[str, str, str]] = set()
    actual_blind_triples: set[Tuple[str, str, str]] = set()

    for idx, unit in enumerate(unblinded_units):
        # FIX-03: Enforce 100% binding between unit lock metadata and the aggregation lock
        unit_lock_sha = unit.get("pre_unblind_lock_sha256")
        unit_commit_sha = unit.get("target_commit_sha")
        if not unit_lock_sha or unit_lock_sha != lock_sha:
            raise UnblindLockBindingError(
                f"Unit index {idx} pre_unblind_lock_sha256 mismatch: "
                f"unit={unit_lock_sha!r} vs aggregation_lock={lock_sha!r}."
            )
        if not unit_commit_sha or unit_commit_sha != lock_commit:
            raise UnblindLockBindingError(
                f"Unit index {idx} target_commit_sha mismatch: "
                f"unit={unit_commit_sha!r} vs aggregation_lock={lock_commit!r}."
            )

        task_id = str(unit.get("task_id", ""))
        rep_id = str(unit.get("replication_id", ""))
        if not task_id or not rep_id:
            raise MissingScoreError("Every unit must specify task_id and replication_id.")
        unit_key = (task_id, rep_id)
        if unit_key in seen_units:
            raise DuplicateUnitError(f"Duplicate unit detected in suite: ({task_id}, {rep_id}).")
        seen_units.add(unit_key)

        groups = unit.get("groups")
        if not isinstance(groups, Mapping) or set(groups.keys()) != obj_group_set:
            raise PreregisteredUnitSetMismatchError(
                f"Unit ({task_id}, {rep_id}) group set mismatch: expected {sorted(obj_group_set)}, "
                f"got {sorted(groups.keys()) if isinstance(groups, Mapping) else None}."
            )
        for gid, gdata in groups.items():
            actual_obj_triples.add((task_id, rep_id, str(gid)))
            sec_score = gdata.get("secondary_consensus_total")
            if gid in blind_group_set:
                if sec_score is None:
                    raise MissingScoreError(
                        f"Missing blinded secondary_consensus_total for ({task_id}, {rep_id}, {gid})."
                    )
                actual_blind_triples.add((task_id, rep_id, str(gid)))
            elif gid in unblinded_only_set:
                if sec_score is not None:
                    raise ScoringAggregationError(
                        f"Imputed or unexpected secondary_consensus_total found for unblinded baseline "
                        f"({task_id}, {rep_id}, {gid}): must be None under Plan A."
                    )

    # Exact Cartesian product checks for BOTH tiers
    expected_obj_triples = {(t, r, g) for t in exp_tasks for r in exp_reps for g in locked_obj_groups}
    expected_blind_triples = {(t, r, g) for t in exp_tasks for r in exp_reps for g in locked_blind_groups}
    if actual_obj_triples != expected_obj_triples:
        raise PreregisteredUnitSetMismatchError(
            f"Objective tier Cartesian mismatch: missing={len(expected_obj_triples - actual_obj_triples)}, "
            f"unexpected={len(actual_obj_triples - expected_obj_triples)}."
        )
    if actual_blind_triples != expected_blind_triples:
        raise PreregisteredUnitSetMismatchError(
            f"Blinded tier Cartesian mismatch: missing={len(expected_blind_triples - actual_blind_triples)}, "
            f"unexpected={len(actual_blind_triples - expected_blind_triples)}."
        )

    # Apply pre_unblind_lock exclusions
    excluded_task_set = set(pre_unblind_lock.get("excluded_task_ids") or [])
    excluded_unit_set = set(pre_unblind_lock.get("excluded_units") or [])
    for flag_key, flag_val in (pre_unblind_lock.get("exclusion_flags") or {}).items():
        is_excluded = (
            flag_val is True
            or (isinstance(flag_val, Mapping) and flag_val.get("exclude") is True)
        )
        if is_excluded:
            if "::" in str(flag_key):
                excluded_unit_set.add(str(flag_key))
            else:
                excluded_task_set.add(str(flag_key))

    included_units: List[Mapping[str, Any]] = []
    actually_excluded_units: List[str] = []
    actually_excluded_tasks: set[str] = set()

    for unit in unblinded_units:
        task_id = str(unit["task_id"])
        rep_id = str(unit["replication_id"])
        unit_str = f"{task_id}::{rep_id}"
        if task_id in excluded_task_set:
            actually_excluded_units.append(unit_str)
            actually_excluded_tasks.add(task_id)
            continue
        if unit_str in excluded_unit_set:
            actually_excluded_units.append(unit_str)
            continue
        included_units.append(unit)

    if not included_units:
        raise IncompleteSuiteError("All units were excluded by pre_unblind_lock; nothing left to aggregate.")

    by_task_primary: Dict[str, Dict[str, List[float]]] = {}
    by_task_secondary: Dict[str, Dict[str, List[float]]] = {}
    group_res_acc: Dict[str, Dict[str, List[float]]] = {
        g: {"obj": [], "sec": [], "tokens": [], "out_tokens": [], "cost": [], "elapsed": []}
        for g in locked_obj_groups
    }
    suite_guess_correct_by_rater: Dict[str, int] = {}
    suite_guess_total_by_rater: Dict[str, int] = {}

    for unit in included_units:
        task_id = str(unit["task_id"])
        groups = unit["groups"]
        if task_id not in by_task_primary:
            by_task_primary[task_id] = {}
            by_task_secondary[task_id] = {}
        for gid, gdata in groups.items():
            obj = gdata.get("primary_objective_score")
            if obj is None:
                raise MissingScoreError(
                    f"Missing primary_objective_score for ({task_id}, {gid}) (imputation forbidden)."
                )
            fobj = float(obj)
            by_task_primary[task_id].setdefault(gid, []).append(fobj)
            group_res_acc[gid]["obj"].append(fobj)

            if gid in blind_group_set:
                sec = float(gdata["secondary_consensus_total"])
                by_task_secondary[task_id].setdefault(gid, []).append(sec)
                group_res_acc[gid]["sec"].append(sec)

            if "total_billed_tokens" in gdata and gdata["total_billed_tokens"] is not None:
                group_res_acc[gid]["tokens"].append(float(gdata["total_billed_tokens"]))
            if "output_tokens" in gdata and gdata["output_tokens"] is not None:
                group_res_acc[gid]["out_tokens"].append(float(gdata["output_tokens"]))
            if "estimated_cost_usd" in gdata and gdata["estimated_cost_usd"] is not None:
                group_res_acc[gid]["cost"].append(float(gdata["estimated_cost_usd"]))
            if "elapsed_sec" in gdata and gdata["elapsed_sec"] is not None:
                group_res_acc[gid]["elapsed"].append(float(gdata["elapsed_sec"]))

        g_audit = (unit.get("blinding_integrity_guess_audit") or {}).get("by_rater") or {}
        for rater_id, rstat in g_audit.items():
            suite_guess_correct_by_rater[rater_id] = (
                suite_guess_correct_by_rater.get(rater_id, 0) + int(rstat["correct"])
            )
            suite_guess_total_by_rater[rater_id] = (
                suite_guess_total_by_rater.get(rater_id, 0) + int(rstat["total"])
            )

    sorted_tasks = sorted(by_task_primary.keys())
    resamples = int(pre_unblind_lock["bootstrap_resamples"])
    base_seed = int(pre_unblind_lock["bootstrap_seed"])
    conf = float(pre_unblind_lock["confidence_level"])
    eq_prim = float(pre_unblind_lock["equivalence_margin_primary"])
    eq_sec = float(pre_unblind_lock["equivalence_margin_secondary"])

    primary_results: Dict[str, Any] = {}
    secondary_results: Dict[str, Any] = {}

    primary_comparisons = (
        ("G3_minus_G2", "G3", "G2", "primary", None, 0),
        ("G3_minus_G5", "G3", "G5", "mechanism", eq_prim, 1),
        ("G5_minus_G2", "G5", "G2", "checklist_effect", None, 2),
        ("G3_minus_G4", "G3", "G4", "ablation", None, 3),
        ("G3_minus_G0_direct", "G3", "G0_direct", "exploratory_roi_secondary", None, 4),
        ("G3_minus_G0_cot", "G3", "G0_cot", "exploratory_roi_secondary", None, 5),
        ("G3_minus_G1", "G3", "G1", "exploratory_roi_secondary", None, 6),
    )

    for cname, ga, gb, role, eq_p, offset in primary_comparisons:
        if ga not in obj_group_set or gb not in obj_group_set:
            continue
        p_diffs: List[float] = []
        for tid in sorted_tasks:
            mean_pa = sum(by_task_primary[tid][ga]) / len(by_task_primary[tid][ga])
            mean_pb = sum(by_task_primary[tid][gb]) / len(by_task_primary[tid][gb])
            p_diffs.append(mean_pa - mean_pb)
        p_stat = _task_cluster_bootstrap_stats(
            p_diffs,
            resamples=resamples,
            seed=base_seed + offset * 10,
            confidence_level=conf,
            equivalence_margin=eq_p,
        )
        p_stat["comparison_role"] = role
        primary_results[cname] = p_stat

    secondary_comparisons = (
        ("G3_minus_G2", "G3", "G2", "primary", None, 0),
        ("G3_minus_G5", "G3", "G5", "mechanism", eq_sec, 1),
        ("G5_minus_G2", "G5", "G2", "checklist_effect", None, 2),
        ("G3_minus_G4", "G3", "G4", "ablation", None, 3),
    )

    for cname, ga, gb, role, eq_s, offset in secondary_comparisons:
        if ga not in blind_group_set or gb not in blind_group_set:
            continue
        s_diffs: List[float] = []
        for tid in sorted_tasks:
            mean_sa = sum(by_task_secondary[tid][ga]) / len(by_task_secondary[tid][ga])
            mean_sb = sum(by_task_secondary[tid][gb]) / len(by_task_secondary[tid][gb])
            s_diffs.append(mean_sa - mean_sb)
        s_stat = _task_cluster_bootstrap_stats(
            s_diffs,
            resamples=resamples,
            seed=base_seed + offset * 10 + 1,
            confidence_level=conf,
            equivalence_margin=eq_s,
        )
        s_stat["comparison_role"] = role
        secondary_results[cname] = s_stat

    # ROI summary (OPT across all 7 groups, auxiliary QPT on blinded 4 groups, Pareto Frontiers)
    roi_profiles: Dict[str, Dict[str, Any]] = {}
    has_full_resources = True
    for g in locked_obj_groups:
        acc_g = group_res_acc[g]
        mean_obj = sum(acc_g["obj"]) / len(acc_g["obj"])
        prof: Dict[str, Any] = {
            "mean_objective_accuracy": round(mean_obj, 6),
            "mean_secondary_rubric": (
                round(sum(acc_g["sec"]) / len(acc_g["sec"]), 4) if acc_g["sec"] else None
            ),
            "opt_primary": None,
            "qpt_auxiliary": None,
            "mean_total_tokens": None,
            "mean_cost_usd": None,
            "mean_elapsed_sec": None,
        }
        if acc_g["tokens"] and acc_g["cost"] and acc_g["elapsed"]:
            mean_tok = sum(acc_g["tokens"]) / len(acc_g["tokens"])
            mean_cost = sum(acc_g["cost"]) / len(acc_g["cost"])
            mean_sec = sum(acc_g["elapsed"]) / len(acc_g["elapsed"])
            prof["mean_total_tokens"] = round(mean_tok, 2)
            prof["mean_cost_usd"] = round(mean_cost, 8)
            prof["mean_elapsed_sec"] = round(mean_sec, 4)
            prof["opt_primary"] = round(1000.0 * mean_obj / mean_tok, 6)
            if acc_g["sec"] and acc_g["out_tokens"]:
                mean_out = sum(acc_g["out_tokens"]) / len(acc_g["out_tokens"])
                prof["qpt_auxiliary"] = round(1000.0 * prof["mean_secondary_rubric"] / mean_out, 4)
        else:
            has_full_resources = False
        roi_profiles[g] = prof

    pareto_frontiers: Optional[Dict[str, Any]] = None
    if has_full_resources:
        pareto_frontiers = {
            "accuracy_vs_cost_usd": compute_pareto_frontier(
                roi_profiles, "mean_objective_accuracy", "mean_cost_usd"
            ),
            "accuracy_vs_total_tokens": compute_pareto_frontier(
                roi_profiles, "mean_objective_accuracy", "mean_total_tokens"
            ),
            "accuracy_vs_elapsed_sec": compute_pareto_frontier(
                roi_profiles, "mean_objective_accuracy", "mean_elapsed_sec"
            ),
        }

    # Suite-level Blinding Integrity Guess Test (4-group chance = 25%, Wilson 95% CI)
    suite_guess_by_rater: Dict[str, Any] = {}
    tot_c = 0
    tot_n = 0
    for rid in sorted(suite_guess_total_by_rater.keys()):
        c = suite_guess_correct_by_rater[rid]
        n = suite_guess_total_by_rater[rid]
        tot_c += c
        tot_n += n
        suite_guess_by_rater[rid] = _evaluate_guess_accuracy(
            c, n, num_groups=len(blind_group_set)
        )
    suite_guess_overall = (
        _evaluate_guess_accuracy(tot_c, tot_n, num_groups=len(blind_group_set))
        if tot_n > 0
        else None
    )

    return {
        "task_count": len(sorted_tasks),
        "total_units_submitted": len(unblinded_units),
        "included_unit_count": len(included_units),
        "aggregation_unit": "task_level_mean_difference",
        "evaluation_tiers": {
            "objective_groups": locked_obj_groups,
            "blinded_subjective_groups": locked_blind_groups,
            "unblinded_baseline_groups": sorted(unblinded_only_set),
        },
        "pre_unblind_lock_sha256": pre_unblind_lock["lock_sha256"],
        "exclusion_audit": {
            "excluded_task_ids": sorted(actually_excluded_tasks),
            "excluded_units": sorted(actually_excluded_units),
            "excluded_unit_count": len(actually_excluded_units),
            "included_task_ids": sorted_tasks,
        },
        "blinding_integrity_guess_audit": {
            "overall": suite_guess_overall,
            "by_rater": suite_guess_by_rater,
        },
        "primary_outcome": {
            "metric": "objective_accuracy",
            "sesoi": float(pre_unblind_lock["sesoi_primary_objective"]),
            "comparisons": primary_results,
        },
        "secondary_outcome": {
            "metric": "five_axis_100pt_rubric_blinded_4groups",
            "sesoi": float(pre_unblind_lock["sesoi_secondary_rubric"]),
            "comparisons": secondary_results,
        },
        "roi_and_pareto": {
            "group_profiles": roi_profiles,
            "pareto_frontiers": pareto_frontiers,
        },
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Aggregate Plan A blind raters and optionally unblind with mandatory pre_unblind_lock."
    )
    parser.add_argument("--raters", nargs="+", required=True, help="Paths to >=3 blind rater JSON/CSV files.")
    parser.add_argument("--objective", default=None, help="Optional JSON mapping CAND_k -> objective score [0, 1].")
    parser.add_argument("--blind-key", default=None, help="Optional blind key JSON for final-stage unblinding.")
    parser.add_argument("--pre-unblind-lock", default=None, help="Required pre_unblind_lock.json when --blind-key is set.")
    parser.add_argument("--resources", default=None, help="Optional JSON mapping group_id -> resource metrics.")
    parser.add_argument("--baselines", default=None, help="Optional JSON mapping G0_direct/G0_cot/G1 -> objective score.")
    args = parser.parse_args(argv)

    raters = [load_panel_scores(Path(p)) for p in args.raters]
    obj = json.loads(Path(args.objective).read_text(encoding="utf-8")) if args.objective else None

    blind_agg = aggregate_blind_raters(raters, objective_scores=obj)
    if args.blind_key:
        if not args.pre_unblind_lock:
            raise PreUnblindLockError("--pre-unblind-lock is required when --blind-key is supplied.")
        key_map = json.loads(Path(args.blind_key).read_text(encoding="utf-8"))
        lock_map = json.loads(Path(args.pre_unblind_lock).read_text(encoding="utf-8"))
        res_map = json.loads(Path(args.resources).read_text(encoding="utf-8")) if args.resources else None
        base_map = json.loads(Path(args.baselines).read_text(encoding="utf-8")) if args.baselines else None
        result = unblind_results(
            blind_agg,
            key_map,
            pre_unblind_lock=lock_map,
            group_resources=res_map,
            unmatched_baseline_objectives=base_map,
        )
    else:
        result = blind_agg

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
