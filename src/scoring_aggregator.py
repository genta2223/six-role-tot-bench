"""Blind scoring aggregator and late-stage unblinder for six-role-tot-bench.

Workflow:
1. Load blind evaluation scores from independent panels (Neon 6-role ToT & ChatGPT panel)
   in JSON or CSV format, verifying identical target_commit_sha.
2. Enforce strict non-imputation: any missing axis score (A1..A5), NaN, or missing
   candidate raises MissingScoreError immediately.
3. Compute blind panel consensus and inter-rater agreement (MAE, Pearson r) on CAND_k.
4. Integrate objective test scores (0.0..1.0).
5. ONLY in the explicit final unblind_results() call, verify the keyed blind map seal
   and resolve CAND_k -> G1..G4, computing QPT and matched/ablation deltas.

Scientific Guards:
- AST assert == 0
- No missing value imputation
- Late unblinding only
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


RUBRIC_AXES: Tuple[str, ...] = ("A1", "A2", "A3", "A4", "A5")
AXIS_MIN = 0.0
AXIS_MAX = 20.0


class ScoringAggregationError(ValueError):
    """Base error for scoring aggregation and unblinding."""


class MissingScoreError(ScoringAggregationError):
    """Raised when any required score or metadata field is missing (imputation forbidden)."""


class CommitMismatchError(ScoringAggregationError):
    """Raised when independent evaluation panels did not evaluate the exact same commit SHA."""


class BlindKeyIntegrityError(ScoringAggregationError):
    """Raised when the blind key seal or packet digest does not match."""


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


def load_panel_scores(file_path: Path) -> Dict[str, Any]:
    """Load a panel's blind scoring file (JSON or CSV) with strict validation."""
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

    panel_id = rows[0].get("panel_id", "").strip()
    commit_sha = rows[0].get("target_commit_sha", "").strip()
    task_id = rows[0].get("task_id", "").strip()
    scores: Dict[str, Dict[str, float]] = {}

    for idx, row in enumerate(rows):
        if row.get("target_commit_sha", "").strip() != commit_sha:
            raise CommitMismatchError(f"Inconsistent target_commit_sha in CSV row {idx + 2}.")
        cand_id = (row.get("candidate_id") or "").strip()
        if not cand_id:
            raise MissingScoreError(f"Missing candidate_id in CSV row {idx + 2}.")
        axis_map: Dict[str, float] = {}
        for axis in RUBRIC_AXES:
            axis_map[axis] = _parse_axis_score(row.get(axis), f"{file_path}:{cand_id}.{axis}")
        scores[cand_id] = axis_map

    return _validate_panel_payload(
        {
            "panel_id": panel_id,
            "target_commit_sha": commit_sha,
            "task_id": task_id,
            "scores": scores,
        },
        source=str(file_path),
    )


def _validate_panel_payload(payload: Mapping[str, Any], source: str) -> Dict[str, Any]:
    panel_id = payload.get("panel_id")
    commit_sha = payload.get("target_commit_sha")
    task_id = payload.get("task_id")
    raw_scores = payload.get("scores")

    if not panel_id or not isinstance(panel_id, str):
        raise MissingScoreError(f"Missing panel_id in {source}.")
    if not commit_sha or not isinstance(commit_sha, str) or len(commit_sha) != 40:
        raise MissingScoreError(f"Missing or invalid 40-char target_commit_sha in {source}.")
    if not task_id or not isinstance(task_id, str):
        raise MissingScoreError(f"Missing task_id in {source}.")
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

    return {
        "panel_id": panel_id,
        "target_commit_sha": commit_sha,
        "task_id": task_id,
        "scores": validated_scores,
    }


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


def aggregate_blind_panels(
    panel_a: Mapping[str, Any],
    panel_b: Mapping[str, Any],
    objective_scores: Optional[Mapping[str, float]] = None,
) -> Dict[str, Any]:
    """Aggregate two independent blind panels while keeping labels blinded (CAND_1..CAND_N)."""
    pa = _validate_panel_payload(panel_a, source="panel_a")
    pb = _validate_panel_payload(panel_b, source="panel_b")

    if pa["target_commit_sha"] != pb["target_commit_sha"]:
        raise CommitMismatchError(
            f"Panels evaluated different commits: {pa['target_commit_sha']} vs {pb['target_commit_sha']}."
        )
    if pa["task_id"] != pb["task_id"]:
        raise ScoringAggregationError(
            f"Panels evaluated different task_ids: {pa['task_id']} vs {pb['task_id']}."
        )

    cands_a = set(pa["scores"].keys())
    cands_b = set(pb["scores"].keys())
    if cands_a != cands_b:
        raise MissingScoreError(
            f"Candidate mismatch between panels (imputation forbidden): {sorted(cands_a)} vs {sorted(cands_b)}."
        )

    sorted_cands = sorted(cands_a)
    totals_a: List[float] = []
    totals_b: List[float] = []
    axis_abs_diffs: List[float] = []
    disagreement_flags: List[Dict[str, Any]] = []
    candidate_summary: Dict[str, Dict[str, Any]] = {}

    for cand in sorted_cands:
        tot_a = sum(pa["scores"][cand].values())
        tot_b = sum(pb["scores"][cand].values())
        totals_a.append(tot_a)
        totals_b.append(tot_b)

        axis_means: Dict[str, float] = {}
        for axis in RUBRIC_AXES:
            va = pa["scores"][cand][axis]
            vb = pb["scores"][cand][axis]
            diff = abs(va - vb)
            axis_abs_diffs.append(diff)
            axis_means[axis] = round((va + vb) / 2.0, 4)
            if diff >= 5.0:
                disagreement_flags.append(
                    {
                        "candidate_id": cand,
                        "axis": axis,
                        "panel_a": va,
                        "panel_b": vb,
                        "abs_diff": round(diff, 4),
                    }
                )

        obj_val: Optional[float] = None
        if objective_scores is not None:
            if cand not in objective_scores or objective_scores[cand] is None:
                raise MissingScoreError(
                    f"Missing objective score for {cand} (imputation forbidden)."
                )
            raw_obj = float(objective_scores[cand])
            if math.isnan(raw_obj) or raw_obj < 0.0 or raw_obj > 1.0:
                raise ScoringAggregationError(
                    f"Objective score for {cand} must be in [0.0, 1.0], got {raw_obj}."
                )
            obj_val = round(raw_obj, 6)

        candidate_summary[cand] = {
            "panel_a_total": round(tot_a, 4),
            "panel_b_total": round(tot_b, 4),
            "consensus_total": round((tot_a + tot_b) / 2.0, 4),
            "axis_consensus": axis_means,
            "objective_score": obj_val,
        }

    mae_total = sum(abs(a - b) for a, b in zip(totals_a, totals_b)) / len(sorted_cands)
    mae_axis = sum(axis_abs_diffs) / len(axis_abs_diffs)
    pearson_total = _pearson_r(totals_a, totals_b)

    return {
        "blinded": True,
        "task_id": pa["task_id"],
        "target_commit_sha": pa["target_commit_sha"],
        "panels": [pa["panel_id"], pb["panel_id"]],
        "inter_rater_agreement": {
            "total_score_mae": round(mae_total, 4),
            "axis_score_mae": round(mae_axis, 4),
            "total_score_pearson_r": round(pearson_total, 6) if pearson_total is not None else None,
            "disagreement_flags_ge_5": disagreement_flags,
        },
        "candidates": candidate_summary,
    }


def verify_blind_key_seal(blind_key_map: Mapping[str, Any]) -> None:
    """Verify the SHA-256 seal of the separated blind key map before unblinding."""
    required = ("task_id", "seed", "packet_sha256", "candidate_to_group", "key_seal_sha256")
    for field_name in required:
        if field_name not in blind_key_map or blind_key_map[field_name] is None:
            raise BlindKeyIntegrityError(f"Blind key map missing required field '{field_name}'.")

    canonical = json.dumps(
        {
            "task_id": blind_key_map["task_id"],
            "seed": blind_key_map["seed"],
            "packet_sha256": blind_key_map["packet_sha256"],
            "candidate_to_group": blind_key_map["candidate_to_group"],
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    computed = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if computed != blind_key_map["key_seal_sha256"]:
        raise BlindKeyIntegrityError("Blind key seal SHA-256 verification failed.")


def unblind_results(
    blind_aggregate: Mapping[str, Any],
    blind_key_map: Mapping[str, Any],
    group_output_tokens: Optional[Mapping[str, int]] = None,
) -> Dict[str, Any]:
    """Final-stage unblinding: resolve CAND_k -> G1..G4 after verifying the key seal."""
    verify_blind_key_seal(blind_key_map)

    if blind_aggregate.get("task_id") != blind_key_map.get("task_id"):
        raise BlindKeyIntegrityError(
            f"Task ID mismatch during unblinding: {blind_aggregate.get('task_id')} vs {blind_key_map.get('task_id')}."
        )

    mapping: Mapping[str, str] = blind_key_map["candidate_to_group"]
    blind_candidates: Mapping[str, Any] = blind_aggregate["candidates"]
    if set(mapping.keys()) != set(blind_candidates.keys()):
        raise BlindKeyIntegrityError("Candidate keys in blind map do not match blind aggregate.")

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
            entry["quality_per_1k_tokens"] = round(entry["consensus_total"] / (tok / 1000.0), 4)
        by_group[group_id] = entry

    comparisons: Dict[str, Optional[float]] = {}
    if "G3" in by_group and "G2" in by_group:
        comparisons["delta_G3_minus_G2"] = round(
            by_group["G3"]["consensus_total"] - by_group["G2"]["consensus_total"], 4
        )
    if "G3" in by_group and "G4" in by_group:
        comparisons["delta_G3_minus_G4"] = round(
            by_group["G3"]["consensus_total"] - by_group["G4"]["consensus_total"], 4
        )

    return {
        "blinded": False,
        "task_id": blind_aggregate["task_id"],
        "target_commit_sha": blind_aggregate["target_commit_sha"],
        "packet_sha256": blind_key_map["packet_sha256"],
        "inter_rater_agreement": blind_aggregate["inter_rater_agreement"],
        "groups": dict(sorted(by_group.items())),
        "comparisons": comparisons,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Aggregate blind panel scores and optionally unblind at final stage.")
    parser.add_argument("--panel-a", required=True, help="Path to Panel A blind score JSON/CSV.")
    parser.add_argument("--panel-b", required=True, help="Path to Panel B blind score JSON/CSV.")
    parser.add_argument("--objective", default=None, help="Optional JSON mapping CAND_k -> objective score [0, 1].")
    parser.add_argument("--blind-key", default=None, help="Optional blind key JSON for final-stage unblinding only.")
    parser.add_argument("--tokens", default=None, help="Optional JSON mapping G1..G4 -> output_tokens.")
    args = parser.parse_args(argv)

    pa = load_panel_scores(Path(args.panel_a))
    pb = load_panel_scores(Path(args.panel_b))
    obj = json.loads(Path(args.objective).read_text(encoding="utf-8")) if args.objective else None

    blind_agg = aggregate_blind_panels(pa, pb, objective_scores=obj)
    if args.blind_key:
        key_map = json.loads(Path(args.blind_key).read_text(encoding="utf-8"))
        toks = json.loads(Path(args.tokens).read_text(encoding="utf-8")) if args.tokens else None
        result = unblind_results(blind_agg, key_map, group_output_tokens=toks)
    else:
        result = blind_agg

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
