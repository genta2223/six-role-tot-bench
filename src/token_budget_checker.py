"""Token and character budget balance auditor for G2 vs G3.

Ensures that G2 (Matched 4-Turn ToT) and G3 (Six-Role ToT) are matched in
output tokens and character count within the pre-registered tolerance.

Scientific Guards:
- AST assert == 0
- No missing value imputation (missing/null/non-positive metrics raise explicit error)
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence


class TokenBudgetError(ValueError):
    """Raised when required token/character metrics are missing or invalid."""


@dataclass(frozen=True)
class PairBalanceResult:
    task_id: str
    g2_tokens: int
    g3_tokens: int
    token_rel_diff: float
    g2_chars: int
    g3_chars: int
    char_rel_diff: float
    status: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "g2_tokens": self.g2_tokens,
            "g3_tokens": self.g3_tokens,
            "token_rel_diff": round(self.token_rel_diff, 6),
            "g2_chars": self.g2_chars,
            "g3_chars": self.g3_chars,
            "char_rel_diff": round(self.char_rel_diff, 6),
            "status": self.status,
        }


def _require_positive_int(record: Mapping[str, Any], key: str, context: str) -> int:
    if key not in record or record[key] is None:
        raise TokenBudgetError(f"Missing required metric '{key}' in {context} (imputation forbidden).")
    val = record[key]
    if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
        raise TokenBudgetError(f"Metric '{key}' in {context} must be a positive integer, got: {val!r}")
    return val


def compute_relative_diff(a: int, b: int) -> float:
    """Compute |b - a| / max(a, b) for positive integers."""
    if a <= 0 or b <= 0:
        raise TokenBudgetError(f"Values must be positive integers, got a={a}, b={b}.")
    return abs(b - a) / float(max(a, b))


def classify_balance(
    token_rel_diff: float,
    char_rel_diff: float,
    pass_threshold: float = 0.15,
    warn_threshold: float = 0.20,
) -> str:
    """Classify G2 vs G3 balance into PASS, WARNING, or FAIL."""
    if pass_threshold <= 0 or warn_threshold < pass_threshold:
        raise TokenBudgetError("Invalid thresholds: require 0 < pass_threshold <= warn_threshold.")
    worst = max(token_rel_diff, char_rel_diff)
    if worst <= pass_threshold:
        return "PASS"
    if worst <= warn_threshold:
        return "WARNING"
    return "FAIL"


def audit_task_budget(
    task_id: str,
    g2_metrics: Mapping[str, Any],
    g3_metrics: Mapping[str, Any],
    pass_threshold: float = 0.15,
    warn_threshold: float = 0.20,
) -> PairBalanceResult:
    """Audit G2 vs G3 output token and character balance for a single task."""
    if not task_id or not isinstance(task_id, str):
        raise TokenBudgetError("task_id must be a non-empty string.")
    if not isinstance(g2_metrics, Mapping) or not isinstance(g3_metrics, Mapping):
        raise TokenBudgetError(f"Metrics for task '{task_id}' must be mappings (imputation forbidden).")

    g2_tokens = _require_positive_int(g2_metrics, "output_tokens", f"{task_id}.G2")
    g3_tokens = _require_positive_int(g3_metrics, "output_tokens", f"{task_id}.G3")
    g2_chars = _require_positive_int(g2_metrics, "char_count", f"{task_id}.G2")
    g3_chars = _require_positive_int(g3_metrics, "char_count", f"{task_id}.G3")

    token_rel_diff = compute_relative_diff(g2_tokens, g3_tokens)
    char_rel_diff = compute_relative_diff(g2_chars, g3_chars)
    status = classify_balance(
        token_rel_diff=token_rel_diff,
        char_rel_diff=char_rel_diff,
        pass_threshold=pass_threshold,
        warn_threshold=warn_threshold,
    )
    return PairBalanceResult(
        task_id=task_id,
        g2_tokens=g2_tokens,
        g3_tokens=g3_tokens,
        token_rel_diff=token_rel_diff,
        g2_chars=g2_chars,
        g3_chars=g3_chars,
        char_rel_diff=char_rel_diff,
        status=status,
    )


def audit_suite_budget(
    records: Sequence[Mapping[str, Any]],
    pass_threshold: float = 0.15,
    warn_threshold: float = 0.20,
) -> Dict[str, Any]:
    """Audit G2 vs G3 budget balance across a list of task metric records."""
    if not records:
        raise TokenBudgetError("No task records provided for token budget audit.")

    per_task: List[Dict[str, Any]] = []
    total_g2_tokens = 0
    total_g3_tokens = 0
    total_g2_chars = 0
    total_g3_chars = 0
    fail_count = 0
    warn_count = 0

    for idx, rec in enumerate(records):
        task_id = rec.get("task_id")
        if "G2" not in rec or "G3" not in rec:
            raise TokenBudgetError(f"Record index {idx} ({task_id}) missing G2 or G3 metrics (imputation forbidden).")
        res = audit_task_budget(
            task_id=str(task_id) if task_id is not None else "",
            g2_metrics=rec["G2"],
            g3_metrics=rec["G3"],
            pass_threshold=pass_threshold,
            warn_threshold=warn_threshold,
        )
        per_task.append(res.to_dict())
        total_g2_tokens += res.g2_tokens
        total_g3_tokens += res.g3_tokens
        total_g2_chars += res.g2_chars
        total_g3_chars += res.g3_chars
        if res.status == "FAIL":
            fail_count += 1
        elif res.status == "WARNING":
            warn_count += 1

    agg_token_diff = compute_relative_diff(total_g2_tokens, total_g3_tokens)
    agg_char_diff = compute_relative_diff(total_g2_chars, total_g3_chars)
    agg_status = classify_balance(
        token_rel_diff=agg_token_diff,
        char_rel_diff=agg_char_diff,
        pass_threshold=pass_threshold,
        warn_threshold=warn_threshold,
    )

    overall_status = "PASS"
    if fail_count > 0 or agg_status == "FAIL":
        overall_status = "FAIL"
    elif warn_count > 0 or agg_status == "WARNING":
        overall_status = "WARNING"

    return {
        "overall_status": overall_status,
        "pass_threshold": pass_threshold,
        "warn_threshold": warn_threshold,
        "task_count": len(per_task),
        "fail_count": fail_count,
        "warning_count": warn_count,
        "aggregate": {
            "total_g2_tokens": total_g2_tokens,
            "total_g3_tokens": total_g3_tokens,
            "token_rel_diff": round(agg_token_diff, 6),
            "total_g2_chars": total_g2_chars,
            "total_g3_chars": total_g3_chars,
            "char_rel_diff": round(agg_char_diff, 6),
            "status": agg_status,
        },
        "tasks": per_task,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Audit G2 vs G3 token and character budget balance.")
    parser.add_argument("--input", required=True, help="JSON file containing a list of task metric records.")
    parser.add_argument("--pass-threshold", type=float, default=0.15)
    parser.add_argument("--warn-threshold", type=float, default=0.20)
    args = parser.parse_args(argv)

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    records = payload["tasks"] if isinstance(payload, dict) and "tasks" in payload else payload
    report = audit_suite_budget(
        records=records,
        pass_threshold=args.pass_threshold,
        warn_threshold=args.warn_threshold,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["overall_status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
