#!/usr/bin/env python3
"""ChatGPT vote importer hardened against V1 SHADOW_BATCH_04 regression (0 API local recovery)."""

from __future__ import annotations

import json
import pathlib
from typing import Any


class ChatGPTImportError(ValueError):
    """Raised when imported ChatGPT JSON fails schema, ID set, duplicate, or rank completeness checks."""


def parse_and_validate_chatgpt_rankings(
    raw_text_or_obj: str | dict[str, Any] | list[Any],
    expected_blind_ids: list[str],
    require_score_100: bool = False,
) -> dict[str, Any]:
    """Parse ChatGPT JSON (with V1 SHADOW_BATCH_04 list->evaluations recovery at 0 API) & validate completely."""
    if isinstance(raw_text_or_obj, str):
        txt = raw_text_or_obj.strip()
        if txt.startswith("```"):
            lines = txt.splitlines()
            if lines and lines[0].strip().startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            txt = "\n".join(lines).strip()
        try:
            obj = json.loads(txt)
        except Exception as exc:
            raise ChatGPTImportError("INVALID_JSON_SYNTAX") from exc
    else:
        obj = raw_text_or_obj

    recovered_from_list = False
    if isinstance(obj, list):
        # V1 SHADOW_BATCH_04 regression compatibility recovery (0 API cost)
        items = obj
        recovered_from_list = True
    elif isinstance(obj, dict):
        if isinstance(obj.get("evaluations"), list):
            items = obj["evaluations"]
        elif isinstance(obj.get("rankings"), list):
            items = obj["rankings"]
        elif isinstance(obj.get("ranking"), list) and all(isinstance(x, str) for x in obj["ranking"]):
            items = [{"blind_id": bid, "rank": idx} for idx, bid in enumerate(obj["ranking"], start=1)]
        else:
            raise ChatGPTImportError("MISSING_EVALUATIONS_ARRAY")
    else:
        raise ChatGPTImportError("UNSUPPORTED_JSON_ROOT_TYPE")

    n_expected = len(expected_blind_ids)
    if len(items) != n_expected:
        raise ChatGPTImportError(f"COUNT_MISMATCH:expected={n_expected},got={len(items)}")

    seen_ids: set[str] = set()
    ranks_seen: list[int] = []
    normalized_items: list[dict[str, Any]] = []

    for it in items:
        if not isinstance(it, dict):
            raise ChatGPTImportError("ITEM_NOT_DICT")
        bid = str(it.get("blind_id") or it.get("pair_id") or "").strip()
        if not bid:
            raise ChatGPTImportError("MISSING_BLIND_ID")
        if bid in seen_ids:
            raise ChatGPTImportError(f"DUPLICATE_BLIND_ID:{bid}")
        seen_ids.add(bid)

        rk = it.get("rank")
        if type(rk) is not int or not (1 <= rk <= n_expected):
            raise ChatGPTImportError(f"INVALID_RANK:{bid}:{rk!r}")
        ranks_seen.append(rk)

        sc = it.get("score_100")
        if sc is not None:
            if type(sc) is not int or not (0 <= sc <= 100):
                raise ChatGPTImportError(f"INVALID_SCORE_100:{bid}:{sc!r}")
        elif require_score_100:
            raise ChatGPTImportError(f"MISSING_SCORE_100:{bid}")

        normalized_items.append(
            {
                "blind_id": bid,
                "rank": rk,
                "score_100": sc,
                "comment": str(it.get("comment") or "").strip(),
            }
        )

    if seen_ids != set(expected_blind_ids):
        missing = sorted(set(expected_blind_ids) - seen_ids)
        extra = sorted(seen_ids - set(expected_blind_ids))
        raise ChatGPTImportError(f"ID_SET_MISMATCH:missing={missing},extra={extra}")

    if sorted(ranks_seen) != list(range(1, n_expected + 1)):
        raise ChatGPTImportError(f"RANK_COMPLETENESS_FAILED:{sorted(ranks_seen)}")

    return {
        "recovered_from_bare_list": recovered_from_list,
        "local_reparse_api_cost": 0,
        "evaluations": normalized_items,
        "rank_by_blind_id": {x["blind_id"]: float(x["rank"]) for x in normalized_items},
    }


def load_and_validate_chatgpt_file(path: pathlib.Path, expected_blind_ids: list[str]) -> dict[str, Any]:
    return parse_and_validate_chatgpt_rankings(path.read_text(encoding="utf-8"), expected_blind_ids)
