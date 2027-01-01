#!/usr/bin/env python3
"""E: Wildcard 2+1 shortlist selector (AI top 2 via r_W + Distinctiveness 1 with no AI floor)."""

from __future__ import annotations

import random
from typing import Any


def compute_distinctiveness_score(
    duo_id: str,
    cdoi_matrix: dict[tuple[str, str], float],
    all_semifinal_ids: list[str],
    w_max: float = 0.60,
    w_top3: float = 0.40,
) -> dict[str, Any]:
    """Compute Distinctiveness_i = 100 - (0.60 * max_CDOI + 0.40 * mean_top3_CDOI) vs other 15 duos."""
    others = [
        float(cdoi_matrix[(duo_id, other)] if (duo_id, other) in cdoi_matrix else cdoi_matrix[(other, duo_id)])
        for other in all_semifinal_ids
        if other != duo_id
    ]
    if not others:
        return {"duo_id": duo_id, "max_cdoi": 0.0, "mean_top3_cdoi": 0.0, "distinctiveness": 100.0}
    others_sorted = sorted(others, reverse=True)
    max_cdoi = others_sorted[0]
    top3 = others_sorted[:3]
    mean_top3 = sum(top3) / len(top3)
    score = 100.0 - (w_max * max_cdoi + w_top3 * mean_top3)
    return {
        "duo_id": duo_id,
        "max_cdoi": max_cdoi,
        "mean_top3_cdoi": mean_top3,
        "distinctiveness": score,
    }


def select_wildcard_shortlist_2_plus_1(
    eliminated_8_ids: list[str],
    gemini_ranks_a: dict[str, float],
    gemini_ranks_b: dict[str, float],
    chatgpt_ranks_a: dict[str, float],
    chatgpt_ranks_b: dict[str, float],
    cdoi_matrix: dict[tuple[str, str], float],
    all_16_ids: list[str],
    tiebreak_order: list[str],
    seed: int = 20270101,
) -> dict[str, Any]:
    """Select 2 AI-top duos (min r_W, rank sum 36) + 1 Distinctiveness duo (max Distinctiveness, NO AI floor)."""
    if len(eliminated_8_ids) != 8:
        raise ValueError(f"EXPECTED_8_ELIMINATED_DUOS:got={len(eliminated_8_ids)}")
    for name, rmap in (("G_A", gemini_ranks_a), ("G_B", gemini_ranks_b), ("C_A", chatgpt_ranks_a), ("C_B", chatgpt_ranks_b)):
        s = sum(float(rmap[d]) for d in eliminated_8_ids)
        if abs(s - 36.0) > 1e-6:
            raise ValueError(f"WILDCARD_RANK_SUM_NOT_36:{name}:{s}")

    tb_pos = {d: idx for idx, d in enumerate(tiebreak_order)}
    rw_rows: list[dict[str, Any]] = []
    for d in eliminated_8_ids:
        ga, gb, ca, cb = float(gemini_ranks_a[d]), float(gemini_ranks_b[d]), float(chatgpt_ranks_a[d]), float(chatgpt_ranks_b[d])
        rw = (ga + gb + ca + cb) / 4.0
        judge_gap = abs(((ga + gb) / 2.0) - ((ca + cb) / 2.0))
        dist = compute_distinctiveness_score(d, cdoi_matrix, all_16_ids)
        rw_rows.append(
            {
                "duo_id": d,
                "r_W": rw,
                "gemini_mean_rank": (ga + gb) / 2.0,
                "chatgpt_mean_rank": (ca + cb) / 2.0,
                "judge_gap_diagnostic": judge_gap,
                **dist,
                "tb_pos": tb_pos.get(d, 99),
            }
        )

    # AI top 2 (lowest r_W)
    by_rw = sorted(rw_rows, key=lambda r: (r["r_W"], r["tb_pos"]))
    ai_top2 = [by_rw[0]["duo_id"], by_rw[1]["duo_id"]]
    ai_top3_shadow = [by_rw[0]["duo_id"], by_rw[1]["duo_id"], by_rw[2]["duo_id"]]

    # Distinctiveness 1 from remaining 6 (NO AI rank floor!)
    remaining_6 = [r for r in rw_rows if r["duo_id"] not in ai_top2]
    by_dist = sorted(remaining_6, key=lambda r: (-r["distinctiveness"], r["r_W"], r["tb_pos"]))
    dist_pick = by_dist[0]["duo_id"]

    # Assign anonymous blind IDs WC_1..WC_3 shuffled with seed (zero disclosure of AI vs Distinctiveness origin!)
    shortlist_duos = [ai_top2[0], ai_top2[1], dist_pick]
    rng = random.Random(seed + 505)
    shuffled = list(shortlist_duos)
    rng.shuffle(shuffled)
    anonymous_shortlist = [
        {"blind_id": f"WC_{idx}", "duo_id": d}
        for idx, d in enumerate(shuffled, start=1)
    ]

    return {
        "schema_version": "JC03_VIRTUAL_M1_GP_V2_WILDCARD_SHORTLIST_V1",
        "ai_top2_duo_ids": ai_top2,
        "distinctiveness_duo_id": dist_pick,
        "pure_ai_top3_shadow_ids": ai_top3_shadow,
        "anonymous_shortlist_private_map": anonymous_shortlist,
        "public_blind_ids": [x["blind_id"] for x in anonymous_shortlist],
        "reeval_table": rw_rows,
    }
