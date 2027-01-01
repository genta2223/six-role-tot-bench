#!/usr/bin/env python3
"""D0: Build 16-duo V2 registry (8 V1 veterans + 8 V2 rookies) with B-08 record isolation."""

from __future__ import annotations

import json
import pathlib
import random
from typing import Any

CONFIG_DIR = pathlib.Path(__file__).resolve().parents[1] / "config"

V1_VETERAN_PROFILES = (
    ("E1", "S0_DIRECT", "金曜の傘立て", "日常の小さな手順を徹底的に守り抜く信念", "几帳面なAと率直なB", "即応ツッコミ"),
    ("E1", "S1_IMPLICIT", "商店街クロック", "言いすぎず空気で伝える美学", "冷静なAと察しの良いB", "余白ツッコミ"),
    ("E2", "S1_IMPLICIT", "階段の三段目", "相手の奇妙な前提に静かに寄り添う信念", "マイペースAと同調型B", "共鳴エスカレート"),
    ("E2", "S2_SIX_ROLE", "夜間郵便局", "深夜の違和感を持続させて広げる信念", "真面目なAと柔軟なB", "多角ボケ展開"),
    ("E3", "S2_SIX_ROLE", "自動ドア会議", "事務手続きの厳密さを不条理へ貫く信念", "淡々としたAと戸惑うB", "静かな間と反転"),
    ("E3", "S3_CALLBACK", "銭湯の番台席", "序盤の細部を後半で必ず回収する信念", "語り部Aと鋭いB", "構造回収型"),
    ("E4", "S0_DIRECT", "駅前ロータリー", "制度や機械の論理を全身で体現する信念", "憑依型Aと振り回されるB", "システム憑依"),
    ("E4", "S3_CALLBACK", "図書室の定規", "架空規定を徹底運用し伏線で締める信念", "規律派Aと現実派B", "規定憑依回収"),
)

V2_ROOKIE_PROFILES = (
    ("E1", "S2_SIX_ROLE", "改札の三秒前", "移動の効率を秒単位で最適化する信念", "せっかちAと理屈派B", "高速応酬"),
    ("E1", "S3_CALLBACK", "合鍵カウンター", "日常の小さな約束を最後まで回収する信念", "律儀なAとツッコミB", "対立回収型"),
    ("E2", "S0_DIRECT", "昼下がり洗濯室", "些細な発見を二人で熱く肯定する信念", "情熱派Aと乗っかりB", "素直共鳴型"),
    ("E2", "S3_CALLBACK", "商店街の福引係", "小さな違和感を温めて最後に繋げる信念", "夢想家Aと並走型B", "持続回収型"),
    ("E3", "S0_DIRECT", "無音の待合室", "沈黙と間合いで異様さを際立たせる信念", "無表情Aと焦るB", "間合い不条理"),
    ("E3", "S1_IMPLICIT", "曇り空ベンチ", "語られない背景を余韻で匂わせる信念", "寡黙なAと読み解くB", "余白不条理"),
    ("E4", "S1_IMPLICIT", "自動精算機の前", "窓口や機械の仕様を淡々と演じ切る信念", "機械役Aと客役B", "抑制憑依型"),
    ("E4", "S2_SIX_ROLE", "火星の町内会長", "独自制度を多角的に運用し切る信念", "制度役Aと住民役B", "多角憑依型"),
)

FORBIDDEN_GENERATOR_FIELDS = frozenset({"v1_rank", "v1_score", "v1_official_score", "v1_champion", "past_wins"})


def load_technique_catalog() -> dict[str, Any]:
    return json.loads((CONFIG_DIR / "technique_catalog_v2.json").read_text(encoding="utf-8"))


def _load_v1_veterans_sanitized(v1_run_root: pathlib.Path | None) -> list[tuple[str, str, str, str, str, str]]:
    """Load V1 veterans from --v1-run-root strictly extracting only persona/engine/strategy (B-08 isolation)."""
    if v1_run_root is None:
        return list(V1_VETERAN_PROFILES)
    bp_path = v1_run_root / "PRIVATE_SOURCE" / "duo_blueprints.json"
    st_path = v1_run_root / "PRIVATE_KEY" / "strategy_assignment.json"
    if not bp_path.is_file() or not st_path.is_file():
        return list(V1_VETERAN_PROFILES)
    bps = {b["internal_slot"]: b for b in json.loads(bp_path.read_text(encoding="utf-8")).get("duos", []) if "internal_slot" in b}
    st_map = json.loads(st_path.read_text(encoding="utf-8"))
    by_slot: dict[str, dict[str, Any]] = {}
    for info in st_map.values():
        if isinstance(info, dict) and "internal_slot" in info:
            by_slot[str(info["internal_slot"])] = info
    out: list[tuple[str, str, str, str, str, str]] = []
    for idx in range(1, 9):
        slot = f"SLOT_{idx}"
        sinfo = by_slot.get(slot)
        binfo = bps.get(slot)
        if sinfo and binfo:
            eng = str(sinfo["engine"])[:2]
            strat = str(sinfo["strategy"])
            name = str(binfo.get("stage_name") or sinfo.get("stage_name") or f"V1組{idx}")
            belief = str(binfo.get("character_invariant") or f"V1継承キャラクター信念{idx}")
            rel = f"{binfo.get('speaker_A', 'A')}と{binfo.get('speaker_B', 'B')}の掛け合い"
            react = "V1継承反応スタイル"
            out.append((eng, strat, name, belief, rel, react))
    return out if len(out) == 8 else list(V1_VETERAN_PROFILES)


def build_duo_registry(seed: int = 20270101, v1_run_root: pathlib.Path | None = None) -> dict[str, Any]:
    """Build 16-duo registry covering all 16 (engine, strategy) cells with zero V1 score leakage."""
    catalog = load_technique_catalog()
    prim_ids = [t["id"] for t in catalog["primary_techniques"]]
    res_ids = [t["id"] for t in catalog["reserve_techniques"]]
    draw_weights = dict(catalog["draw_weights"])

    rng = random.Random(seed + 10)
    duos: list[dict[str, Any]] = []
    vet_specs = _load_v1_veterans_sanitized(v1_run_root)
    all_specs = [("V1_VETERAN", p) for p in vet_specs] + [("V2_ROOKIE", p) for p in V2_ROOKIE_PROFILES]

    for idx, (cohort, (eng, strat, name, belief, rel, react)) in enumerate(all_specs, start=1):
        duo_id = f"V2_D{idx:02d}"
        p_pick = prim_ids[(idx - 1) % len(prim_ids)]
        s_pick = prim_ids[(idx + 4) % len(prim_ids)]
        c_pick = res_ids[(idx - 1) % len(res_ids)]
        duos.append(
            {
                "duo_id": duo_id,
                "stage_name": name,
                "cohort": cohort,
                "engine": eng,
                "strategy": strat,
                "character_core_belief": belief,
                "relationship": rel,
                "reaction_mode": react,
                "technique_profile": {
                    "assigned": {"primary": p_pick, "secondary": s_pick, "curveball": c_pick},
                    "declared": [],
                    "observed": [],
                    "draw_weights": draw_weights,
                },
            }
        )

    # Deterministic order shuffle of non-key metadata? Keep duo_id V2_D01..V2_D16 stable; seed used for draws
    _ = rng.random()
    return {
        "schema_version": "JC03_VIRTUAL_M1_GP_V2_REGISTRY_V1",
        "seed": seed,
        "duos": duos,
    }


def extract_generator_profile(duo: dict[str, Any]) -> dict[str, Any]:
    """Return B-08 sanitized generator profile (strictly strips any V1 rank/score/win history)."""
    safe = {
        "duo_id": duo["duo_id"],
        "engine": duo["engine"],
        "character_core_belief": duo["character_core_belief"],
        "relationship": duo["relationship"],
        "reaction_mode": duo["reaction_mode"],
        "technique_assigned": duo["technique_profile"]["assigned"],
        "technique_draw_weights": duo["technique_profile"]["draw_weights"],
    }
    for k in FORBIDDEN_GENERATOR_FIELDS:
        safe.pop(k, None)
    return safe


def draw_technique_slot(duo: dict[str, Any], rng: random.Random) -> str:
    """Probabilistically draw a technique tier using 45/30/15/10 weights (no forced quota)."""
    weights = duo["technique_profile"]["draw_weights"]
    tiers = ["primary", "secondary", "curveball", "free"]
    probs = [weights[t] for t in tiers]
    chosen_tier = rng.choices(tiers, weights=probs, k=1)[0]
    if chosen_tier == "free":
        return "FREE"
    return str(duo["technique_profile"]["assigned"][chosen_tier])
