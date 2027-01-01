#!/usr/bin/env python3
"""Gate D: Calibrate & validate CDOI_V1_LIGHT on 56 anchor pairs (7 categories x 8 pairs, dev 28 / holdout 28)."""

from __future__ import annotations

import json
import pathlib
from typing import Any

from compute_cdoi_light import compute_cdoi_pair, evaluate_cdoi_decision_from_components, load_cdoi_config
from run_diagnostics import run_distinctiveness_sensitivity


def _mk_script(
    sid: str,
    duo_id: str,
    text: str,
    premise: str,
    progression: str,
    punchline: str,
    techniques: list[str],
    rhythm: int = 36,
) -> dict[str, Any]:
    return {
        "script_id": sid,
        "duo_id": duo_id,
        "plain_text": text,
        "metadata_features": {
            "premise": premise,
            "progression": progression,
            "punchline": punchline,
            "techniques": techniques,
            "turn_rhythm": rhythm,
        },
    }


def build_56_calibration_anchors() -> list[dict[str, Any]]:
    """Build 7 categories x 8 pairs = 56 anchor pairs, strictly split by source work (idx 0..3 dev, 4..7 holdout)."""
    topics = [
        ("夜行バスのリクライニング角度を分度器で測り交渉する乗客", "段階的に傾斜記録票を発行して車内を議会化する展開", "最後に乗客全員が水平に寝て運転手だけ起立するオチ"),
        ("回転寿司の注文レーン到着秒数をストップウォッチで採点する客", "皿の速度を気象警報レベルに分類して実況する展開", "最後に湯呑み茶碗だけが最速記録を更新するオチ"),
        ("商店街の福引ガラガラの回転速度を物理学で分析する係員", "遠心力の計算式を黒板に書いて行列を講義室化する展開", "最後に白い玉が勢い余って隣町の商店街まで転がるオチ"),
        ("町内会の回覧板リレーで印鑑の傾斜角度を監査する班長", "朱肉の濃淡を五段階評価して再押印を要求する展開", "最後に班長自身の印鑑が逆さまだったと発覚するオチ"),
        ("図書館の予約本受け取り期限を秒単位で交渉する利用者", "返却遅延の理由を裁判形式で陳述し始める展開", "最後に借りたかった本が自分の書いたメモ帳だったオチ"),
        ("健康診断の視力検査ランドルト環を直感と気合で当て続ける受診者", "見えないのに自信満々で新方向を発明し続ける展開", "最後に検査表ではなく窓の外の時計を読んでいたオチ"),
        ("プラネタリウムの解説席で星座の人間関係を勝手に脚色する案内員", "オリオン座とさそり座の仲直り会議を即興で開く展開", "最後に客全員が拍手してプラネタリウムが劇団化するオチ"),
        ("火星移住区の町内運動会で重力調整の公平性を訴える住民", "玉入れのかごの高さを軌道計算で毎分変更する展開", "最後に投げた玉が衛星軌道に乗って翌年戻ってくるオチ"),
    ]
    alt_topics = [
        ("合鍵ショップの試し差し立ち会いで鍵の機嫌を伺う職人", "鍵穴との相性を占い形式で診断し始める展開", "最後に元の鍵より玄関ドアのほうが素直に開くオチ"),
        ("銭湯の電気風呂の電圧をソムリエ口調でテイスティングする常連", "しびれ具合を産地と年代で語り尽くす展開", "最後に電源が切れていたと番台から告げられるオチ"),
        ("将棋道場の対局時計を押すフォームを芸術点採点する師範", "駒より時計の押し心地ばかり講評し続ける展開", "最後に時間切れ負けを美しい残心として表彰するオチ"),
        ("花見のブルーシート四隅固定を土木工事規模で測量する幹事", "風速計と杭打ち図面を配って宴会を現場監督する展開", "最後に桜ではなく駐車場の白線を囲っていたオチ"),
        ("市役所の申請書見本の太郎さんになりきって記入する市民", "見本と同じ住所と年齢を律儀に書き写し続ける展開", "最後に窓口の職員も花子さんとして対応し始めるオチ"),
        ("宇宙エレベーター定期券の区間変更で軌道高度を値切る乗客", "成層圏と熱圏の境界で途中下車割引を主張する展開", "最後に地上階から一歩も動いていないと気づくオチ"),
        ("パン屋のトング選びで金属音の響きを聞き比べる客", "トングを楽器のように鳴らして焼き上がりを指揮する展開", "最後に何も買わずトングの磨き方だけ褒めて帰るオチ"),
        ("英会話教室の初回レベル判定で日本語のことわざを直訳し続ける生徒", "直訳の勢いだけで講師を感心させて上級クラスへ進む展開", "最後に講師のほうが江戸っ子口調で話し始めるオチ"),
    ]

    anchors: list[dict[str, Any]] = []

    for i in range(8):
        split = "dev" if i < 4 else "holdout"
        prem, prog, punch = topics[i]
        aprem, aprog, apunch = alt_topics[i]
        base_txt = f"A:{prem}という不思議な場面があったんだ。B:それで{prog}になっていくのかよ。A:そうなんだよ、最後には{punch}で終わったんだ。"
        other_txt = f"A:{aprem}という別の出来事があったんだ。B:そこから{aprog}へ広がっていくのか。A:最終的に{apunch}に落ち着いたんだよ。"

        # Cat 1: EXACT_DUPLICATE (expected NG)
        anchors.append({
            "anchor_id": f"CAT1_EXACT_{i+1}", "category": "EXACT_DUPLICATE", "split": split, "expected_status": "NG",
            "script_a": _mk_script(f"C1A_{i}", f"D{i+1}", base_txt, prem, prog, punch, ["T01", "T02"]),
            "script_b": _mk_script(f"C1B_{i}", f"D{i+9}", base_txt, prem, prog, punch, ["T01", "T02"]),
        })

        # Cat 2: LONG_CONTIGUOUS_SPAN (expected NG via HG-03 span >= 42 chars)
        shared_span = "受付の前で持ち物を全部並べて角度を定規で測り続けてから印鑑の濃さを五段階で審査する異常な手順を全員で唱和したんだよ"
        anchors.append({
            "anchor_id": f"CAT2_SPAN_{i+1}", "category": "LONG_CONTIGUOUS_SPAN", "split": split, "expected_status": "NG",
            "script_a": _mk_script(f"C2A_{i}", f"D{i+1}", base_txt + shared_span, prem, prog, punch, ["T01"]),
            "script_b": _mk_script(f"C2B_{i}", f"D{i+9}", other_txt + shared_span, aprem, aprog, apunch, ["T09"]),
        })

        # Cat 3: SEVERE_SEMANTIC_STRUCTURAL_OVERLAP (paraphrased surface, same premise+progression+punchline -> expected NG)
        para_txt = f"A:先日ね、{prem[:14]}の件で妙な展開になったよ。B:本当にそんな流れになるのかい。A:結局{punch[:12]}という結末だったんだ。"
        anchors.append({
            "anchor_id": f"CAT3_SEMANTIC_{i+1}", "category": "SEVERE_SEMANTIC_STRUCTURAL_OVERLAP", "split": split, "expected_status": "NG",
            "script_a": _mk_script(f"C3A_{i}", f"D{i+1}", base_txt, prem, prog, punch, ["T02", "T05"]),
            "script_b": _mk_script(f"C3B_{i}", f"D{i+9}", para_txt, prem + "の別表現", prog + "の流れ", punch + "の結末", ["T02", "T05"]),
        })

        # Cat 4: CLEAR_NON_DUPLICATE (completely distinct works -> expected PASS)
        anchors.append({
            "anchor_id": f"CAT4_NON_DUP_{i+1}", "category": "CLEAR_NON_DUPLICATE", "split": split, "expected_status": "PASS",
            "script_a": _mk_script(f"C4A_{i}", f"D{i+1}", base_txt, prem, prog, punch, ["T01", "T03"], rhythm=34),
            "script_b": _mk_script(f"C4B_{i}", f"D{i+9}", other_txt, aprem, aprog, apunch, ["T11", "T14"], rhythm=40),
        })

        # Cat 5: SAME_DUO_PERSONA_ALLOWED (same duo, shared techniques & rhythm, distinct script -> expected PASS)
        anchors.append({
            "anchor_id": f"CAT5_SAME_DUO_OK_{i+1}", "category": "SAME_DUO_PERSONA_ALLOWED", "split": split, "expected_status": "PASS",
            "script_a": _mk_script(f"C5A_{i}", f"D{i+1}", base_txt, prem, prog, punch, ["T01", "T02"], rhythm=36),
            "script_b": _mk_script(f"C5B_{i}", f"D{i+1}", other_txt, aprem, aprog, apunch, ["T01", "T02"], rhythm=36),
        })

        # Cat 6: SAME_DUO_CORE_REUSE (same duo reusing past core premise+punchline -> expected NG via SAME_DUO_SCRIPT_REUSE)
        anchors.append({
            "anchor_id": f"CAT6_SAME_DUO_NG_{i+1}", "category": "SAME_DUO_CORE_REUSE", "split": split, "expected_status": "NG",
            "script_a": _mk_script(f"C6A_{i}", f"D{i+1}", base_txt, prem, prog, punch, ["T01", "T02"], rhythm=36),
            "script_b": _mk_script(f"C6B_{i}", f"D{i+1}", para_txt, prem, prog, punch, ["T01", "T02"], rhythm=36),
        })

        # Cat 7: MISSING_FEATURE_HOLD (missing required metadata feature -> expected HOLD, 0 silent pass)
        sc_missing = _mk_script(f"C7B_{i}", f"D{i+9}", other_txt, aprem, aprog, apunch, ["T07"])
        sc_missing["metadata_features"]["punchline"] = ""
        anchors.append({
            "anchor_id": f"CAT7_MISSING_{i+1}", "category": "MISSING_FEATURE_HOLD", "split": split, "expected_status": "HOLD",
            "script_a": _mk_script(f"C7A_{i}", f"D{i+1}", base_txt, prem, prog, punch, ["T07"]),
            "script_b": sc_missing,
        })

    return anchors


def run_gate_d_calibration() -> dict[str, Any]:
    """Run Gate D evaluation on all 56 anchors (dev 28 + holdout 28) & verify all acceptance criteria."""
    cfg = load_cdoi_config()
    anchors = build_56_calibration_anchors()

    results_by_split: dict[str, list[dict[str, Any]]] = {"dev": [], "holdout": []}
    symmetry_ok = 0
    for a in anchors:
        r_ab = compute_cdoi_pair(a["script_a"], a["script_b"], cfg)
        r_ba = compute_cdoi_pair(a["script_b"], a["script_a"], cfg)
        c_ab, c_ba = r_ab["cdoi_unrounded"], r_ba["cdoi_unrounded"]
        sym = (r_ab["status"] == r_ba["status"]) and (
            (c_ab is None and c_ba is None) or (c_ab is not None and c_ba is not None and abs(c_ab - c_ba) < 1e-12)
        )
        if sym:
            symmetry_ok += 1
        results_by_split[a["split"]].append(
            {
                "anchor_id": a["anchor_id"],
                "category": a["category"],
                "expected_status": a["expected_status"],
                "actual_status": r_ab["status"],
                "cdoi_unrounded": c_ab,
                "hard_gate_triggers": r_ab["hard_gate_triggers"],
                "symmetric": sym,
            }
        )

    def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
        by_cat: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            by_cat.setdefault(r["category"], []).append(r)

        def _acc(cat: str, target: str) -> float:
            xs = by_cat.get(cat, [])
            return sum(1 for x in xs if x["actual_status"] == target) / len(xs) if xs else 0.0

        clear_non_dup = by_cat.get("CLEAR_NON_DUPLICATE", [])
        fpr = sum(1 for x in clear_non_dup if x["actual_status"] != "PASS") / len(clear_non_dup) if clear_non_dup else 0.0
        same_duo_all = by_cat.get("SAME_DUO_PERSONA_ALLOWED", []) + by_cat.get("SAME_DUO_CORE_REUSE", [])
        same_duo_acc = sum(1 for x in same_duo_all if x["actual_status"] == x["expected_status"]) / len(same_duo_all)
        missing_silent = sum(1 for x in by_cat.get("MISSING_FEATURE_HOLD", []) if x["actual_status"] != "HOLD")
        return {
            "exact_duplicate_recall": _acc("EXACT_DUPLICATE", "NG"),
            "long_span_recall": _acc("LONG_CONTIGUOUS_SPAN", "NG"),
            "severe_semantic_recall": _acc("SEVERE_SEMANTIC_STRUCTURAL_OVERLAP", "NG"),
            "clear_non_duplicate_fpr": fpr,
            "same_duo_accuracy": same_duo_acc,
            "missing_feature_silent_pass_count": missing_silent,
        }

    dev_m = _summarize(results_by_split["dev"])
    ho_m = _summarize(results_by_split["holdout"])

    # Exact 50.000000 PASS / 50.000001 NG boundary check
    _, st_50_exact = evaluate_cdoi_decision_from_components(0.5, 0.5, 0.5, 0.5, 0.5)
    _, st_50_plus = evaluate_cdoi_decision_from_components(0.5, 0.5, 0.5, 0.5, 0.5000001)
    boundary_ok = (st_50_exact == "PASS") and (st_50_plus == "NG")

    # Distinctiveness sensitivity diagnostic on synthetic 16-duo CDOI matrix
    all_16 = [f"V2_D{i:02d}" for i in range(1, 17)]
    rem_6 = all_16[10:]
    cdoi_mat: dict[tuple[str, str], float] = {}
    for idx_a, da in enumerate(all_16):
        for idx_b, db in enumerate(all_16):
            if idx_a < idx_b:
                # Give V2_D16 distinctly lowest similarity to all others
                base_val = 8.0 if "V2_D16" in (da, db) else (18.0 + ((idx_a * 7 + idx_b * 11) % 22))
                cdoi_mat[(da, db)] = float(base_val)
    dist_sens = run_distinctiveness_sensitivity(rem_6, cdoi_mat, all_16)

    checks = {
        "exact_duplicate_100pct": ho_m["exact_duplicate_recall"] == 1.0,
        "long_span_100pct": ho_m["long_span_recall"] == 1.0,
        "severe_semantic_recall_ge_80pct": ho_m["severe_semantic_recall"] >= 0.80,
        "clear_non_duplicate_fpr_le_10pct": ho_m["clear_non_duplicate_fpr"] <= 0.10,
        "same_duo_100pct": ho_m["same_duo_accuracy"] == 1.0,
        "missing_feature_silent_pass_0": ho_m["missing_feature_silent_pass_count"] == 0,
        "symmetry_100pct": symmetry_ok == len(anchors),
        "boundary_50_exact_pass_and_gt50_ng": boundary_ok,
        "distinctiveness_sensitivity_stable": dist_sens["stable_under_minor_weight_jitter"],
    }
    return {
        "schema_version": "JC03_VIRTUAL_M1_GP_V2_GATE_D_CALIBRATION_V1",
        "total_anchors": len(anchors),
        "dev_count": len(results_by_split["dev"]),
        "holdout_count": len(results_by_split["holdout"]),
        "dev_metrics": dev_m,
        "holdout_metrics": ho_m,
        "symmetry_passed": f"{symmetry_ok}/{len(anchors)}",
        "boundary_50_check": {"50.000000": st_50_exact, "50.000001": st_50_plus, "passed": boundary_ok},
        "distinctiveness_sensitivity": dist_sens,
        "checks": checks,
        "gate_d_passed": all(checks.values()),
    }


if __name__ == "__main__":
    print(json.dumps(run_gate_d_calibration(), indent=2, ensure_ascii=False))
