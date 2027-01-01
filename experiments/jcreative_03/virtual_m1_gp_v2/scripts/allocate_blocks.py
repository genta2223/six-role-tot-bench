#!/usr/bin/env python3
"""D0/D1: Balanced 4x4 block allocation (E1-E4, S0-S3, 2 vet/2 rookie) & 48 exclusive topic allocation."""

from __future__ import annotations

import collections
import json
import pathlib
import random
from typing import Any

CONFIG_DIR = pathlib.Path(__file__).resolve().parents[1] / "config"
BLOCKS = ("A", "B", "C", "D")
ENGINES = ("E1", "E2", "E3", "E4")
STRATEGIES = ("S0_DIRECT", "S1_IMPLICIT", "S2_SIX_ROLE", "S3_CALLBACK")


def _find_valid_block_partition(duos: list[dict[str, Any]], rng: random.Random) -> dict[str, list[dict[str, Any]]]:
    """Backtracking solver with randomized candidate ordering for exact 4x4 balanced blocks."""
    # Group duos by engine (each engine has 4 duos: 2 vet, 2 rookie, 4 distinct strategies)
    by_engine: dict[str, list[dict[str, Any]]] = {e: [] for e in ENGINES}
    for d in duos:
        by_engine[d["engine"]].append(d)
    for e in ENGINES:
        rng.shuffle(by_engine[e])

    # Assign block index 0..3 for each engine's 4 duos = 4 permutations of 4 blocks
    # Constraint per block b: 4 distinct strategies AND exactly 2 V1_VETERAN + 2 V2_ROOKIE
    block_strats: list[set[str]] = [set() for _ in range(4)]
    block_vets: list[int] = [0, 0, 0, 0]
    block_members: list[list[dict[str, Any]]] = [[] for _ in range(4)]

    import itertools

    all_perms = list(itertools.permutations(range(4)))

    def _backtrack(eng_idx: int) -> bool:
        if eng_idx == 4:
            return all(v == 2 for v in block_vets)
        eng_duos = by_engine[ENGINES[eng_idx]]
        perms = list(all_perms)
        rng.shuffle(perms)
        rem_engines = 3 - eng_idx
        for perm in perms:
            # Check strategy uniqueness & veteran feasibility
            ok = True
            for pos, b_idx in enumerate(perm):
                d = eng_duos[pos]
                if d["strategy"] in block_strats[b_idx]:
                    ok = False
                    break
                new_v = block_vets[b_idx] + (1 if d["cohort"] == "V1_VETERAN" else 0)
                if new_v > 2 or new_v + rem_engines < 2:
                    ok = False
                    break
            if not ok:
                continue
            # Apply
            for pos, b_idx in enumerate(perm):
                d = eng_duos[pos]
                block_strats[b_idx].add(d["strategy"])
                if d["cohort"] == "V1_VETERAN":
                    block_vets[b_idx] += 1
                block_members[b_idx].append(d)
            if _backtrack(eng_idx + 1):
                return True
            # Undo
            for pos, b_idx in enumerate(perm):
                d = eng_duos[pos]
                block_strats[b_idx].remove(d["strategy"])
                if d["cohort"] == "V1_VETERAN":
                    block_vets[b_idx] -= 1
                block_members[b_idx].pop()
        return False

    if not _backtrack(0):
        raise RuntimeError("NO_VALID_4X4_BLOCK_ALLOCATION_FOUND")

    out: dict[str, list[dict[str, Any]]] = {}
    for b_idx, b_name in enumerate(BLOCKS):
        members = list(block_members[b_idx])
        rng.shuffle(members)
        out[b_name] = members
    return out


def allocate_semifinal_blocks(registry: dict[str, Any], seed: int = 20270101) -> dict[str, Any]:
    """Allocate 16 duos into 4 blocks A-D satisfying E1-E4, S0-S3, 2 vet / 2 rookie per block."""
    rng = random.Random(seed + 101)
    duos = registry["duos"]
    partition = _find_valid_block_partition(duos, rng)
    blocks_out: dict[str, list[str]] = {b: [d["duo_id"] for d in members] for b, members in partition.items()}
    return {
        "schema_version": "JC03_VIRTUAL_M1_GP_V2_BLOCKS_V1",
        "seed": seed,
        "blocks": blocks_out,
    }


def allocate_exclusive_48_topics(registry: dict[str, Any], seed: int = 20270101) -> dict[str, Any]:
    """Assign 48 exclusive topic_leaf_ids (16 duos x 3 rounds A/B/C) with 3 distinct mid-categories per duo."""
    tax = json.loads((CONFIG_DIR / "topic_taxonomy_v2.json").read_text(encoding="utf-8"))
    cats = tax["categories"]
    rng = random.Random(seed + 202)

    # Pool of 4 leaves per mid-category (12 * 4 = 48 leaves total)
    mid_pools: dict[str, list[dict[str, str]]] = {}
    for c in cats:
        leaves = list(c["leaves"][:4])
        rng.shuffle(leaves)
        mid_pools[c["mid_id"]] = leaves

    # Construct 16 triples of distinct mid_ids using each mid_id exactly 4 times (16 * 3 = 48 = 12 * 4)
    # Latin-like cyclic triples: for i in 0..11 -> (i, (i+1)%12, (i+4)%12), plus 4 balanced extra triples
    mid_ids = [c["mid_id"] for c in cats]
    rng.shuffle(mid_ids)
    counts = {m: 4 for m in mid_ids}
    duo_triples: list[list[str]] = []
    for _ in range(16):
        # Always pick 3 distinct mid_ids with highest remaining counts (greedy exact balanced matching)
        avail = sorted(mid_ids, key=lambda m: (-counts[m], rng.random()))
        triple = avail[:3]
        for m in triple:
            counts[m] -= 1
        duo_triples.append(triple)

    assignments: dict[str, dict[str, dict[str, str]]] = {}
    used_leaves: set[str] = set()
    for duo, triple in zip(registry["duos"], duo_triples):
        did = duo["duo_id"]
        assignments[did] = {}
        for slot_round, mid_id in zip(("A", "B", "C"), triple):
            leaf = mid_pools[mid_id].pop()
            if leaf["leaf_id"] in used_leaves:
                raise RuntimeError(f"DUPLICATE_TOPIC_LEAF:{leaf['leaf_id']}")
            used_leaves.add(leaf["leaf_id"])
            assignments[did][slot_round] = {
                "topic_mid_id": mid_id,
                "topic_leaf_id": leaf["leaf_id"],
                "topic_label": leaf["label"],
            }

    return {
        "schema_version": "JC03_VIRTUAL_M1_GP_V2_TOPICS_48_V1",
        "seed": seed,
        "total_assigned": len(used_leaves),
        "assignments": assignments,
    }
