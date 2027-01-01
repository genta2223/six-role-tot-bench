"""Gate E Core Tests: Registry, B-08 record isolation, 4x4 balanced blocks, 48 exclusive topics."""

from __future__ import annotations

import collections
import pathlib
import random
import sys

import pytest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from allocate_blocks import allocate_exclusive_48_topics, allocate_semifinal_blocks  # noqa: E402
from build_registry import FORBIDDEN_GENERATOR_FIELDS, build_duo_registry, draw_technique_slot, extract_generator_profile, load_technique_catalog  # noqa: E402


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        pytest.fail(msg)


def test_01_registry_16_cells_and_cohorts() -> None:
    reg = build_duo_registry(seed=20270101)
    duos = reg["duos"]
    _expect(len(duos) == 16, f"Expected 16 duos, got {len(duos)}")
    cells = {(d["engine"], d["strategy"]) for d in duos}
    _expect(len(cells) == 16, f"Expected all 16 (engine, strategy) cells, got {len(cells)}")
    cohorts = collections.Counter(d["cohort"] for d in duos)
    _expect(cohorts["V1_VETERAN"] == 8 and cohorts["V2_ROOKIE"] == 8, f"Bad cohorts: {cohorts}")


def test_02_b08_generator_profile_strips_v1_records() -> None:
    reg = build_duo_registry(seed=20270101)
    d = dict(reg["duos"][0])
    d["v1_rank"] = 1
    d["v1_score"] = 95.5
    prof = extract_generator_profile(d)
    for fk in FORBIDDEN_GENERATOR_FIELDS:
        _expect(fk not in prof, f"Forbidden field leaked into generator profile: {fk}")
    _expect("character_core_belief" in prof and "technique_draw_weights" in prof, "Missing required profile keys")


def test_03_technique_catalog_16_primary_8_reserve_and_draw_weights() -> None:
    cat = load_technique_catalog()
    _expect(len(cat["primary_techniques"]) == 16, "Expected 16 primary techniques")
    _expect(len(cat["reserve_techniques"]) == 8, "Expected 8 reserve techniques")
    reg = build_duo_registry(seed=20270101)
    rng = random.Random(42)
    draws = [draw_technique_slot(reg["duos"][0], rng) for _ in range(400)]
    _expect("FREE" in draws and reg["duos"][0]["technique_profile"]["assigned"]["primary"] in draws, "Weighted draw missing tiers")


def test_04_semifinal_4x4_balanced_blocks_multiple_seeds() -> None:
    reg = build_duo_registry(seed=20270101)
    by_id = {d["duo_id"]: d for d in reg["duos"]}
    for sd in (20270101, 20270102, 20270103):
        alloc = allocate_semifinal_blocks(reg, seed=sd)
        blocks = alloc["blocks"]
        _expect(sorted(blocks.keys()) == ["A", "B", "C", "D"], "Must have 4 blocks A-D")
        all_assigned: list[str] = []
        for bname, ids in blocks.items():
            _expect(len(ids) == 4, f"Block {bname} must have 4 duos")
            all_assigned.extend(ids)
            engs = {by_id[i]["engine"] for i in ids}
            strats = {by_id[i]["strategy"] for i in ids}
            vets = sum(1 for i in ids if by_id[i]["cohort"] == "V1_VETERAN")
            _expect(len(engs) == 4, f"Block {bname} missing engine balance: {engs}")
            _expect(len(strats) == 4, f"Block {bname} missing strategy balance: {strats}")
            _expect(vets == 2, f"Block {bname} must have 2 veterans & 2 rookies, got {vets}")
        _expect(len(set(all_assigned)) == 16, "All 16 duos must appear once")


def test_05_exclusive_48_topics_no_leaf_duplicate_and_distinct_duo_mids() -> None:
    reg = build_duo_registry(seed=20270101)
    topics = allocate_exclusive_48_topics(reg, seed=20270101)
    _expect(topics["total_assigned"] == 48, f"Expected 48 assigned leaves, got {topics['total_assigned']}")
    leaves: list[str] = []
    for did, slots in topics["assignments"].items():
        _expect(sorted(slots.keys()) == ["A", "B", "C"], f"Duo {did} must have A/B/C")
        mids = [slots[s]["topic_mid_id"] for s in ("A", "B", "C")]
        _expect(len(set(mids)) == 3, f"Duo {did} must have 3 distinct mid-categories: {mids}")
        leaves.extend(slots[s]["topic_leaf_id"] for s in ("A", "B", "C"))
    _expect(len(set(leaves)) == 48, "All 48 topic_leaf_ids must be globally unique")


def test_06_block_allocation_varies_with_private_seed() -> None:
    reg = build_duo_registry(seed=20270101)
    b1 = allocate_semifinal_blocks(reg, seed=111)["blocks"]
    b2 = allocate_semifinal_blocks(reg, seed=222)["blocks"]
    _expect(b1 != b2, "Different private seeds should yield different valid block allocations")
