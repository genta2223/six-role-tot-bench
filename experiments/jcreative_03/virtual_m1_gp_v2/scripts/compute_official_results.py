#!/usr/bin/env python3
"""Generic N-duo ranking engine (N=4 semifinal, N=9 final, N=3 grand final) + shadow analyses."""

from __future__ import annotations

import collections
import itertools
from typing import Any


def compute_fractional_ranks(scores_desc: dict[str, float]) -> dict[str, float]:
    ordered = sorted(scores_desc.items(), key=lambda kv: -kv[1])
    ranks: dict[str, float] = {}
    i = 0
    while i < len(ordered):
        j = i
        while j + 1 < len(ordered) and abs(ordered[j + 1][1] - ordered[i][1]) <= 1e-12:
            j += 1
        avg_r = (i + 1 + j + 1) / 2.0
        for k in range(i, j + 1):
            ranks[ordered[k][0]] = avg_r
        i = j + 1
    return ranks


def aggregate_pairwise_round_robin(
    duo_ids: list[str],
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate all N*(N-1)/2 pairs x AB/BA slots; verifies exact points sum == N*(N-1)/2."""
    n = len(duo_ids)
    expected_pairs = n * (n - 1) // 2
    expected_slots = expected_pairs * 2
    if len(records) != expected_slots:
        raise ValueError(f"EXPECTED_{expected_slots}_SLOTS:got={len(records)}")

    by_pair: dict[str, dict[str, dict[str, Any]]] = collections.defaultdict(dict)
    for r in records:
        by_pair[r["pair_key"]][r["order"]] = r
    if len(by_pair) != expected_pairs:
        raise ValueError(f"EXPECTED_{expected_pairs}_UNIQUE_PAIRS:got={len(by_pair)}")

    points = {d: 0.0 for d in duo_ids}
    h2h: dict[str, float] = {}
    for pkey, pmap in by_pair.items():
        if "AB" not in pmap or "BA" not in pmap:
            raise ValueError(f"MISSING_AB_OR_BA:{pkey}")
        u, v = pmap["AB"]["u"], pmap["AB"]["v"]
        p_ab = pmap["AB"]["preference"]
        p_ba = pmap["BA"]["preference"]
        u_pts = (0.5 if p_ab == "A" else (0.25 if p_ab == "TIE" else 0.0)) + (
            0.5 if p_ba == "B" else (0.25 if p_ba == "TIE" else 0.0)
        )
        v_pts = 1.0 - u_pts
        points[u] += u_pts
        points[v] += v_pts
        h2h[f"{u}__{v}"] = u_pts
        h2h[f"{v}__{u}"] = v_pts

    total_sum = sum(points.values())
    if abs(total_sum - float(expected_pairs)) > 1e-9:
        raise ValueError(f"POINTS_SUM_IDENTITY_FAILED:got={total_sum},expected={expected_pairs}")

    ranks = compute_fractional_ranks(points)
    rank_sum = sum(ranks.values())
    expected_rank_sum = n * (n + 1) / 2.0
    if abs(rank_sum - expected_rank_sum) > 1e-9:
        raise ValueError(f"RANK_SUM_IDENTITY_FAILED:got={rank_sum},expected={expected_rank_sum}")

    return {
        "n": n,
        "points": points,
        "ranks": ranks,
        "total_points_sum": total_sum,
        "rank_sum": rank_sum,
        "head_to_head": h2h,
    }


def compute_generic_n_ranking(
    duo_ids: list[str],
    block_ranks: dict[str, dict[str, float]],
    weights: dict[str, float],
    head_to_head: dict[str, float],
    tiebreak_order: list[str],
) -> dict[str, Any]:
    """Generic N-duo formula: Official_i = 100 * sum_j w_j * (N - rank_j) / (N - 1) with 5-stage tiebreak."""
    n = len(duo_ids)
    if n < 2:
        raise ValueError("N_MUST_BE_GE_2")
    w_sum = sum(weights.values())
    if abs(w_sum - 1.0) > 1e-6:
        raise ValueError(f"WEIGHTS_MUST_SUM_TO_1:got={w_sum}")

    expected_rank_sum = n * (n + 1) / 2.0
    for bname, rmap in block_ranks.items():
        rsum = sum(float(rmap[d]) for d in duo_ids)
        if abs(rsum - expected_rank_sum) > 1e-6:
            raise ValueError(f"BLOCK_RANK_SUM_INVALID:{bname}:got={rsum},expected={expected_rank_sum}")

    tb_pos = {d: idx for idx, d in enumerate(tiebreak_order)}
    rows: list[dict[str, Any]] = []
    for d in duo_ids:
        official = 100.0 * sum(weights[b] * (n - float(block_ranks[b][d])) / (n - 1.0) for b in weights)
        first_blocks = sum(1 for b in weights if float(block_ranks[b][d]) <= 1.0 + 1e-9)
        top3_blocks = sum(1 for b in weights if float(block_ranks[b][d]) <= 3.0 + 1e-9)
        rows.append(
            {
                "duo_id": d,
                "block_ranks": {b: float(block_ranks[b][d]) for b in weights},
                "official_score_unrounded": official,
                "first_place_blocks": first_blocks,
                "top3_blocks": top3_blocks,
                "tb_pos": tb_pos.get(d, 999),
            }
        )

    groups: dict[tuple[float, int, int], list[dict[str, Any]]] = collections.defaultdict(list)
    for r in rows:
        groups[(round(r["official_score_unrounded"], 12), r["first_place_blocks"], r["top3_blocks"])].append(r)

    ordered: list[dict[str, Any]] = []
    for gk in sorted(groups.keys(), reverse=True):
        grp = groups[gk]
        if len(grp) > 1:
            gids = [x["duo_id"] for x in grp]
            for x in grp:
                u = x["duo_id"]
                x["mini_league_pts"] = sum(head_to_head.get(f"{u}__{v}", 0.5) for v in gids if v != u)
            grp.sort(key=lambda x: (-x["mini_league_pts"], x["tb_pos"]))
        else:
            grp[0]["mini_league_pts"] = 0.0
        ordered.extend(grp)

    for idx, r in enumerate(ordered, start=1):
        r["official_rank"] = idx

    official_sum = sum(r["official_score_unrounded"] for r in ordered)
    return {
        "n": n,
        "standings": ordered,
        "official_points_sum": official_sum,
        "expected_official_points_sum": 50.0 * n,
    }


def compute_semifinal_block_results(
    block_duo_ids: list[str],
    rank_g: dict[str, float],
    rank_c: dict[str, float],
    head_to_head_g: dict[str, float],
    tiebreak_order: list[str],
) -> dict[str, Any]:
    """Semifinal 4-duo block ranking: Semi_rank = 0.5*rank_G + 0.5*rank_C; top 2 advance directly."""
    res = compute_generic_n_ranking(
        duo_ids=block_duo_ids,
        block_ranks={"gemini": rank_g, "chatgpt": rank_c},
        weights={"gemini": 0.5, "chatgpt": 0.5},
        head_to_head=head_to_head_g,
        tiebreak_order=tiebreak_order,
    )
    for r in res["standings"]:
        r["semi_rank_avg"] = 0.5 * r["block_ranks"]["gemini"] + 0.5 * r["block_ranks"]["chatgpt"]
    res["direct_qualifiers"] = [r["duo_id"] for r in res["standings"][:2]]
    res["eliminated"] = [r["duo_id"] for r in res["standings"][2:]]
    return res


def compute_final_9_with_shadows(
    finalist_9_ids: list[str],
    rank_g: dict[str, float],
    rank_c: dict[str, float],
    rank_h: dict[str, float],
    head_to_head_g: dict[str, float],
    tiebreak_order: list[str],
    pure_ai_top3_shadow_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Compute official N=9 equal-weight ranking (sum=450) + HUMAN_BALANCED_SHADOW (25/25/50) + PURE_AI_TOP3 shadow."""
    official = compute_generic_n_ranking(
        duo_ids=finalist_9_ids,
        block_ranks={"gemini": rank_g, "chatgpt": rank_c, "human": rank_h},
        weights={"gemini": 1.0 / 3.0, "chatgpt": 1.0 / 3.0, "human": 1.0 / 3.0},
        head_to_head=head_to_head_g,
        tiebreak_order=tiebreak_order,
    )
    human_balanced = compute_generic_n_ranking(
        duo_ids=finalist_9_ids,
        block_ranks={"gemini": rank_g, "chatgpt": rank_c, "human": rank_h},
        weights={"gemini": 0.25, "chatgpt": 0.25, "human": 0.50},
        head_to_head=head_to_head_g,
        tiebreak_order=tiebreak_order,
    )
    return {
        "official": official,
        "grand_final_3": [r["duo_id"] for r in official["standings"][:3]],
        "HUMAN_BALANCED_SHADOW": human_balanced,
        "PURE_AI_TOP3_WILDCARD_SHADOW": {
            "pure_ai_top3_candidate_ids": pure_ai_top3_shadow_ids or [],
            "official_top3": [r["duo_id"] for r in official["standings"][:3]],
        },
    }


def decide_grand_final_champion(
    final3_ids: list[str],
    gemini_6perm_rankings: list[list[str]],
    chatgpt_ranks: dict[str, float],
    human_ranks: dict[str, float],
    tiebreak_order: list[str],
) -> dict[str, Any]:
    """Grand Final 3-duo decision: Gemini 6-perm min rank sum + ChatGPT + Human (majority >=2, else 1-1-1 tiebreak)."""
    if len(final3_ids) != 3 or len(gemini_6perm_rankings) != 6:
        raise ValueError("GRAND_FINAL_REQUIRES_3_DUOS_AND_6_PERMS")
    tb_pos = {d: idx for idx, d in enumerate(tiebreak_order)}
    g_sums = {d: 0 for d in final3_ids}
    g_firsts = {d: 0 for d in final3_ids}
    for rk in gemini_6perm_rankings:
        if sorted(rk) != sorted(final3_ids):
            raise ValueError("INVALID_GRAND_FINAL_PERM")
        for pos, d in enumerate(rk, start=1):
            g_sums[d] += pos
            if pos == 1:
                g_firsts[d] += 1
    g_ordered = sorted(final3_ids, key=lambda d: (g_sums[d], -g_firsts[d], tb_pos.get(d, 99)))
    ranks_g = {d: float(pos) for pos, d in enumerate(g_ordered, start=1)}

    vote_g = g_ordered[0]
    vote_c = min(final3_ids, key=lambda d: (float(chatgpt_ranks[d]), tb_pos.get(d, 99)))
    vote_h = min(final3_ids, key=lambda d: (float(human_ranks[d]), tb_pos.get(d, 99)))

    counts = collections.Counter([vote_g, vote_c, vote_h])
    top_d, top_cnt = counts.most_common(1)[0]
    if top_cnt >= 2:
        champ = top_d
        decided_by = "MAJORITY_VOTE"
    else:
        total_sums = {d: ranks_g[d] + float(chatgpt_ranks[d]) + float(human_ranks[d]) for d in final3_ids}
        champ = min(final3_ids, key=lambda d: (total_sums[d], tb_pos.get(d, 99)))
        decided_by = "TIEBREAK_1_1_1"

    return {
        "champion_duo_id": champ,
        "decided_by": decided_by,
        "votes": {"gemini": vote_g, "chatgpt": vote_c, "human": vote_h},
        "vote_counts": dict(counts),
        "gemini_6perm_rank_sums": g_sums,
    }
