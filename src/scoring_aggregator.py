"""Blind scoring aggregator, inter-rater reliability, cluster bootstrap CI, and late unblinder (Cycle 0R2).

Enforces BLOCKER-02 & BLOCKER-04 safeguards:
1. Mandatory 3-rater set: Independent Human Rater ('human'), Neon ('neon'), ChatGPT ('chatgpt').
2. Mandatory immutable raw_scores_sha256 on every rater submission (missing or mismatched -> error).
3. Mandatory packet_sha256 agreement across raters and blind key map (mismatch -> error).
4. Mandatory Blinding Integrity Guess Test (group_guesses for all candidates) with Wilson 95% CI
   and BLINDING_LEAK_WARNING when significantly above 20% chance level.
5. Duplicate unit rejection (DuplicateUnitError) and full-pilot completeness check
   (default: 12 tasks x 5 replications x 5 groups = 300 responses, configurable for unit tests).
6. Mandatory pre_unblind_lock.json verification AND actual exclusion of excluded_task_ids /
   excluded_units from all means, Win/Loss/Tie, and 95% Task-level Cluster Bootstrap CIs.
7. Separate Primary Outcome (objective_score) & Secondary Outcome (100-pt rubric) comparisons:
   G3-G2 (primary), G3-G5 (mechanism + equivalence), G5-G2 (checklist effect), G3-G4 (ablation).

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
DEFAULT_EXPECTED_GROUPS: Tuple[str, ...] = ("G1", "G2", "G3", "G4", "G5")
VALID_GROUP_IDS: FrozenSet[str] = frozenset(DEFAULT_EXPECTED_GROUPS)
WILSON_Z_95 = 1.959963984540054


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
    """Raised when actual (task_id, replication_id, group_id) triples do not exactly match the pre-registered Cartesian product."""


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

    # BLOCKER-04: raw_scores_sha256 is MANDATORY and must match exact submitted scores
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

    # BLOCKER-02 / BLOCKER-04: group_guesses is MANDATORY for every candidate
    if not isinstance(guesses, Mapping) or not guesses:
        raise MissingGroupGuessError(
            f"Missing Blinding Integrity Guess Test (group_guesses) for {panel_id} ({source})."
        )
    validated_guesses: Dict[str, str] = {}
    for cand_id in validated_scores.keys():
        gval = guesses.get(cand_id)
        if not isinstance(gval, str) or gval not in VALID_GROUP_IDS:
            raise MissingGroupGuessError(
                f"Missing or invalid group_guess for {cand_id} in {panel_id} ({source}): got {gval!r}."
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
    """Compute average ranks (1-based) and tie correction sum(t^3 - t)."""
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
    """Compute ICC(2,1) (absolute agreement) and ICC(3,1) (consistency)."""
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
    """Compute Kendall's W coefficient of concordance across k raters for n targets."""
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
    """Compute Kendall's tau-b rank correlation between two sequences."""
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
    """Aggregate independent blind raters enforcing 3-rater set, raw hash, packet hash, and guesses."""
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


DEFAULT_EXPECTED_REPLICATIONS: Tuple[str, ...] = (
    "rep_01",
    "rep_02",
    "rep_03",
    "rep_04",
    "rep_05",
)


def create_pre_unblind_lock(
    target_commit_sha: str,
    expected_task_ids: Sequence[str],
    expected_replication_ids: Sequence[str] = DEFAULT_EXPECTED_REPLICATIONS,
    expected_group_ids: Sequence[str] = DEFAULT_EXPECTED_GROUPS,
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
    """Create a cryptographically sealed pre_unblind_lock.json payload with exact expected Cartesian set."""
    if not isinstance(target_commit_sha, str) or len(target_commit_sha) != 40:
        raise PreUnblindLockError("target_commit_sha must be a 40-char hex string.")
    if not expected_task_ids:
        raise PreUnblindLockError("expected_task_ids must be a non-empty sequence.")
    if not expected_replication_ids:
        raise PreUnblindLockError("expected_replication_ids must be a non-empty sequence.")
    if not expected_group_ids:
        raise PreUnblindLockError("expected_group_ids must be a non-empty sequence.")
    if bootstrap_resamples < 100:
        raise PreUnblindLockError("bootstrap_resamples must be >= 100.")
    if not (0.0 < confidence_level < 1.0):
        raise PreUnblindLockError("confidence_level must be in (0, 1).")

    norm_expected_tasks = sorted({str(t) for t in expected_task_ids})
    norm_expected_reps = sorted({str(r) for r in expected_replication_ids})
    norm_expected_groups = sorted({str(g) for g in expected_group_ids})
    norm_flags = dict(sorted((exclusion_flags or {}).items()))
    norm_excluded_tasks = sorted({str(t) for t in excluded_task_ids})
    norm_excluded_units = sorted({str(u) for u in excluded_units})

    core = {
        "schema_version": "3.0.0",
        "locked": True,
        "target_commit_sha": target_commit_sha,
        "expected_task_ids": norm_expected_tasks,
        "expected_replication_ids": norm_expected_reps,
        "expected_group_ids": norm_expected_groups,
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
        "expected_group_ids",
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
    if not lock_payload["expected_task_ids"] or not lock_payload["expected_replication_ids"] or not lock_payload["expected_group_ids"]:
        raise PreUnblindLockError("Pre-unblind lock expected_task_ids/replication_ids/group_ids must be non-empty.")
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


def _evaluate_guess_accuracy(correct: int, total: int, num_groups: int = 5) -> Dict[str, Any]:
    chance = 1.0 / float(num_groups)
    acc = correct / float(total)
    ci_low, ci_high = wilson_score_interval(correct, total)
    leak_warning = (ci_low > chance) or (acc > 0.35)
    return {
        "correct": correct,
        "total": total,
        "accuracy": round(acc, 4),
        "chance_level": round(chance, 4),
        "wilson_ci_95": {
            "lower": round(ci_low, 4),
            "upper": round(ci_high, 4),
        },
        "status": "BLINDING_LEAK_WARNING" if leak_warning else "PASS",
    }


def unblind_results(
    blind_aggregate: Mapping[str, Any],
    blind_key_map: Mapping[str, Any],
    pre_unblind_lock: Optional[Mapping[str, Any]],
    group_output_tokens: Optional[Mapping[str, int]] = None,
    required_rater_roles: Sequence[str] = ("human", "neon", "chatgpt"),
) -> Dict[str, Any]:
    """Final-stage unblinding enforcing pre_unblind_lock, 3 raters, packet_sha256, and guesses."""
    verify_pre_unblind_lock(
        pre_unblind_lock,
        expected_commit_sha=blind_aggregate.get("target_commit_sha"),
    )
    verify_blind_key_seal(blind_key_map)

    # Re-verify required 3-rater presence before unblinding
    present_roles = set(blind_aggregate.get("present_rater_roles") or [])
    missing_roles = sorted(set(required_rater_roles) - present_roles)
    if missing_roles or ("human" in required_rater_roles and not blind_aggregate.get("has_human_rater")):
        raise MissingRequiredRaterError(
            f"Unblinding rejected: required rater roles {list(required_rater_roles)} not satisfied "
            f"(present={sorted(present_roles)}, has_human_rater={blind_aggregate.get('has_human_rater')})."
        )

    # BLOCKER-04: Verify packet_sha256 matches between blind aggregate and blind key map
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

    guesses_by_rater = blind_aggregate.get("group_guesses_by_rater")
    if not isinstance(guesses_by_rater, Mapping) or not guesses_by_rater:
        raise MissingGroupGuessError("Unblinding rejected: group_guesses_by_rater is missing.")

    by_group: Dict[str, Dict[str, Any]] = {}
    for cand_id, group_id in sorted(mapping.items()):
        entry = dict(blind_candidates[cand_id])
        entry["source_candidate_id"] = cand_id
        if group_output_tokens is not None:
            if group_id not in group_output_tokens or group_output_tokens[group_id] is None:
                raise MissingScoreError(f"Missing output_tokens for group '{group_id}' (imputation forbidden).")
            tok = group_output_tokens[group_id]
            if isinstance(tok, bool) or not isinstance(tok, int) or tok <= 0:
                raise ScoringAggregationError(f"Invalid output_tokens for group '{group_id}': {tok!r}")
            entry["output_tokens"] = tok
            entry["quality_per_1k_tokens"] = round(
                entry["secondary_consensus_total"] / (tok / 1000.0), 4
            )
            if entry["primary_objective_score"] is not None:
                entry["objective_per_1k_tokens"] = round(
                    entry["primary_objective_score"] / (tok / 1000.0), 6
                )
        by_group[group_id] = entry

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

    comparisons_primary: Dict[str, Optional[float]] = {}
    comparisons_secondary: Dict[str, Optional[float]] = {}
    for pair_name, g_a, g_b in (
        ("G3_minus_G2", "G3", "G2"),
        ("G3_minus_G5", "G3", "G5"),
        ("G5_minus_G2", "G5", "G2"),
        ("G3_minus_G4", "G3", "G4"),
    ):
        if g_a in by_group and g_b in by_group:
            comparisons_secondary[pair_name] = round(
                by_group[g_a]["secondary_consensus_total"] - by_group[g_b]["secondary_consensus_total"],
                4,
            )
            oa = by_group[g_a]["primary_objective_score"]
            ob = by_group[g_b]["primary_objective_score"]
            comparisons_primary[pair_name] = round(oa - ob, 6) if (oa is not None and ob is not None) else None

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
        "primary_outcome_comparisons": comparisons_primary,
        "secondary_outcome_comparisons": comparisons_secondary,
    }


def _task_cluster_bootstrap_stats(
    task_diffs: Sequence[float],
    resamples: int,
    seed: int,
    confidence_level: float = 0.95,
    equivalence_margin: Optional[float] = None,
) -> Dict[str, Any]:
    """Compute task-level mean difference, Win/Loss/Tie, and Cluster Bootstrap CI."""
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
    expected_task_count: Optional[int] = None,
    expected_replications_per_task: Optional[int] = None,
    expected_groups: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Compute task-level Primary & Secondary comparisons with lock-binding, exact Cartesian set, duplicate guard, and lock exclusions."""
    verify_pre_unblind_lock(pre_unblind_lock)
    if not unblinded_units:
        raise MissingScoreError("No unblinded units provided for suite statistics.")

    lock_sha = str(pre_unblind_lock["lock_sha256"])
    lock_commit = str(pre_unblind_lock["target_commit_sha"])
    exp_tasks = list(pre_unblind_lock["expected_task_ids"])
    exp_reps = list(pre_unblind_lock["expected_replication_ids"])
    exp_groups = list(expected_groups) if expected_groups is not None else list(pre_unblind_lock["expected_group_ids"])
    expected_group_set = set(exp_groups)

    seen_units: set[Tuple[str, str]] = set()
    pre_excl_reps_by_task: Dict[str, set[str]] = {}
    actual_triples: set[Tuple[str, str, str]] = set()

    for idx, unit in enumerate(unblinded_units):
        # FIX-03: Enforce 100% binding between unit lock metadata and the aggregation lock
        unit_lock_sha = unit.get("pre_unblind_lock_sha256")
        unit_commit_sha = unit.get("target_commit_sha")
        if not unit_lock_sha or unit_lock_sha != lock_sha:
            raise UnblindLockBindingError(
                f"Unit index {idx} pre_unblind_lock_sha256 mismatch: "
                f"unit={unit_lock_sha!r} vs aggregation_lock={lock_sha!r} (post-unblind lock swap forbidden)."
            )
        if not unit_commit_sha or unit_commit_sha != lock_commit:
            raise UnblindLockBindingError(
                f"Unit index {idx} target_commit_sha mismatch: "
                f"unit={unit_commit_sha!r} vs aggregation_lock={lock_commit!r} (cross-commit aggregation forbidden)."
            )

        task_id = str(unit.get("task_id", ""))
        rep_id = str(unit.get("replication_id", ""))
        if not task_id or not rep_id:
            raise MissingScoreError("Every unit must specify task_id and replication_id.")
        unit_key = (task_id, rep_id)
        if unit_key in seen_units:
            raise DuplicateUnitError(f"Duplicate unit detected in suite: ({task_id}, {rep_id}).")
        seen_units.add(unit_key)
        pre_excl_reps_by_task.setdefault(task_id, set()).add(rep_id)

        groups = unit.get("groups")
        if not isinstance(groups, Mapping) or set(groups.keys()) != expected_group_set:
            raise IncompleteSuiteError(
                f"Unit ({task_id}, {rep_id}) group set mismatch: expected {sorted(expected_group_set)}, "
                f"got {sorted(groups.keys()) if isinstance(groups, Mapping) else None}."
            )
        for gid in groups.keys():
            actual_triples.add((task_id, rep_id, str(gid)))

    # Optional explicit count checks when caller provides them
    if expected_task_count is not None and len(pre_excl_reps_by_task) != expected_task_count:
        raise IncompleteSuiteError(
            f"Expected {expected_task_count} unique tasks, got {len(pre_excl_reps_by_task)}."
        )
    if expected_replications_per_task is not None:
        for tid, reps in sorted(pre_excl_reps_by_task.items()):
            if len(reps) != expected_replications_per_task:
                raise IncompleteSuiteError(
                    f"Task '{tid}' has {len(reps)} replication(s), expected {expected_replications_per_task}."
                )

    # FIX-01: Enforce exact Cartesian product match: expected_task_ids x expected_replication_ids x expected_group_ids
    expected_triples: set[Tuple[str, str, str]] = {
        (t, r, g) for t in exp_tasks for r in exp_reps for g in exp_groups
    }
    if actual_triples != expected_triples:
        missing_sample = sorted(expected_triples - actual_triples)[:5]
        unexpected_sample = sorted(actual_triples - expected_triples)[:5]
        raise PreregisteredUnitSetMismatchError(
            f"Actual (task_id, replication_id, group_id) set does not match pre-registered Cartesian product: "
            f"missing_count={len(expected_triples - actual_triples)} (e.g. {missing_sample}), "
            f"unexpected_count={len(actual_triples - expected_triples)} (e.g. {unexpected_sample})."
        )

    # BLOCKER-04: Actually enforce pre_unblind_lock exclusions!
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
            sec = gdata.get("secondary_consensus_total")
            if sec is None:
                raise MissingScoreError(
                    f"Missing secondary_consensus_total for ({task_id}, {gid}) (imputation forbidden)."
                )
            by_task_primary[task_id].setdefault(gid, []).append(float(obj))
            by_task_secondary[task_id].setdefault(gid, []).append(float(sec))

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

    comparisons = (
        ("G3_minus_G2", "G3", "G2", "primary", None, None, 0),
        ("G3_minus_G5", "G3", "G5", "mechanism", eq_prim, eq_sec, 1),
        ("G5_minus_G2", "G5", "G2", "checklist_effect", None, None, 2),
        ("G3_minus_G4", "G3", "G4", "ablation", None, None, 3),
    )

    for cname, ga, gb, role, eq_p, eq_s, offset in comparisons:
        p_diffs: List[float] = []
        s_diffs: List[float] = []
        for tid in sorted_tasks:
            if ga not in by_task_primary[tid] or gb not in by_task_primary[tid]:
                raise MissingScoreError(f"Task '{tid}' missing group '{ga}' or '{gb}' (imputation forbidden).")
            mean_pa = sum(by_task_primary[tid][ga]) / len(by_task_primary[tid][ga])
            mean_pb = sum(by_task_primary[tid][gb]) / len(by_task_primary[tid][gb])
            p_diffs.append(mean_pa - mean_pb)

            mean_sa = sum(by_task_secondary[tid][ga]) / len(by_task_secondary[tid][ga])
            mean_sb = sum(by_task_secondary[tid][gb]) / len(by_task_secondary[tid][gb])
            s_diffs.append(mean_sa - mean_sb)

        p_stat = _task_cluster_bootstrap_stats(
            p_diffs,
            resamples=resamples,
            seed=base_seed + offset * 10,
            confidence_level=conf,
            equivalence_margin=eq_p,
        )
        p_stat["comparison_role"] = role
        primary_results[cname] = p_stat

        s_stat = _task_cluster_bootstrap_stats(
            s_diffs,
            resamples=resamples,
            seed=base_seed + offset * 10 + 1,
            confidence_level=conf,
            equivalence_margin=eq_s,
        )
        s_stat["comparison_role"] = role
        secondary_results[cname] = s_stat

    # Suite-level Blinding Integrity Guess Test (Wilson 95% CI)
    suite_guess_by_rater: Dict[str, Any] = {}
    tot_c = 0
    tot_n = 0
    for rid in sorted(suite_guess_total_by_rater.keys()):
        c = suite_guess_correct_by_rater[rid]
        n = suite_guess_total_by_rater[rid]
        tot_c += c
        tot_n += n
        suite_guess_by_rater[rid] = _evaluate_guess_accuracy(c, n, num_groups=len(expected_group_set))
    suite_guess_overall = (
        _evaluate_guess_accuracy(tot_c, tot_n, num_groups=len(expected_group_set))
        if tot_n > 0
        else None
    )

    return {
        "task_count": len(sorted_tasks),
        "total_units_submitted": len(unblinded_units),
        "included_unit_count": len(included_units),
        "aggregation_unit": "task_level_mean_difference",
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
            "metric": "five_axis_100pt_rubric",
            "sesoi": float(pre_unblind_lock["sesoi_secondary_rubric"]),
            "comparisons": secondary_results,
        },
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Aggregate blind raters and optionally unblind with mandatory pre_unblind_lock."
    )
    parser.add_argument("--raters", nargs="+", required=True, help="Paths to >=3 blind rater JSON/CSV files.")
    parser.add_argument("--objective", default=None, help="Optional JSON mapping CAND_k -> objective score [0, 1].")
    parser.add_argument("--blind-key", default=None, help="Optional blind key JSON for final-stage unblinding.")
    parser.add_argument("--pre-unblind-lock", default=None, help="Required pre_unblind_lock.json when --blind-key is set.")
    parser.add_argument("--tokens", default=None, help="Optional JSON mapping G1..G5 -> output_tokens.")
    args = parser.parse_args(argv)

    raters = [load_panel_scores(Path(p)) for p in args.raters]
    obj = json.loads(Path(args.objective).read_text(encoding="utf-8")) if args.objective else None

    blind_agg = aggregate_blind_raters(raters, objective_scores=obj)
    if args.blind_key:
        if not args.pre_unblind_lock:
            raise PreUnblindLockError("--pre-unblind-lock is required when --blind-key is supplied.")
        key_map = json.loads(Path(args.blind_key).read_text(encoding="utf-8"))
        lock_map = json.loads(Path(args.pre_unblind_lock).read_text(encoding="utf-8"))
        toks = json.loads(Path(args.tokens).read_text(encoding="utf-8")) if args.tokens else None
        result = unblind_results(blind_agg, key_map, pre_unblind_lock=lock_map, group_output_tokens=toks)
    else:
        result = blind_agg

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
