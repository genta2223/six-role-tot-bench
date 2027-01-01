#!/usr/bin/env python3
"""Blinding exporter: HUMAN_BLIND HTML readers (0-4 secondary ratings + post-reveal survey) & ChatGPT packs."""

from __future__ import annotations

import html
import json
import pathlib
from typing import Any

FORBIDDEN_BLIND_TOKENS = (
    "S0_DIRECT",
    "S1_IMPLICIT",
    "S2_SIX_ROLE",
    "S3_CALLBACK",
    "V1_VETERAN",
    "V2_ROOKIE",
    "E1",
    "E2",
    "E3",
    "E4",
    "AI枠",
    "独自性枠",
    "distinctiveness_duo_id",
    "ai_top2_duo_ids",
    "PRIVATE_KEY",
    "gemini-4-helium",
)


def validate_blind_zero_leak(texts: list[str], extra_secrets: list[str] | None = None) -> tuple[bool, list[str]]:
    tokens = list(FORBIDDEN_BLIND_TOKENS) + [t for t in (extra_secrets or []) if isinstance(t, str) and t.strip()]
    errors: list[str] = []
    for idx, txt in enumerate(texts):
        for t_idx, tok in enumerate(tokens):
            if tok in txt:
                errors.append(f"BLIND_LEAK:doc={idx}:tok_idx={t_idx}")
    return len(errors) == 0, errors


def build_human_reader_html(
    title: str,
    round_stage: str,
    entries: list[dict[str, Any]],
    ballot_filename: str,
    first_read_no_deja_vu: bool = False,
    include_post_reveal_survey: bool = False,
) -> str:
    """Build HUMAN_BLIND reader HTML with score-based auto-ranking (0-100 -> 1..N) & tie-break controls."""
    n_items = len(entries)
    cards: list[str] = []
    for e in entries:
        bid = html.escape(str(e["blind_id"]))
        sc_html = html.escape(str(e["script_text"])).replace("\n", "<br>\n")
        deja_vu_ctrl = (
            '<input type="hidden" class="sec-deja-vu" value="NOT_APPLICABLE"><span>既視感: 初読1本目のため対象外(NOT_APPLICABLE)</span>'
            if first_read_no_deja_vu
            else '<label>既視感(0-4): <input type="number" class="sec-deja-vu" min="0" max="4" value="0"></label>'
        )
        cards.append(
            f'<section class="card" data-id="{bid}">'
            f'<div class="card-head"><h2>{bid}</h2><span class="auto-rank-badge" data-rank-badge="{bid}">暫定順位: 未入力</span></div>'
            f'<div class="script">{sc_html}</div>'
            f'<div class="inputs">'
            f'<div class="primary-row">'
            f'<label class="score-label">点数 (0〜100 整数): <input type="number" class="score-in" min="0" max="100" step="1" placeholder="0〜100"></label>'
            f'<label class="note-label">一言コメント（任意）: <input type="text" class="note-in" placeholder="感想やメモ（空欄可）"></label>'
            f'</div>'
            f'<details class="sec-details"><summary>任意: 補助評価（0〜4点・初期値入力済み）</summary>'
            f'<div class="sec-grid">'
            f'<label>笑い度(0-4): <input type="number" class="sec-humor" min="0" max="4" value="2"></label>'
            f'<label>コンビらしさ(0-4): <input type="number" class="sec-duo" min="0" max="4" value="2"></label>'
            f'{deja_vu_ctrl}'
            f'<label>自然さ(0-4): <input type="number" class="sec-nat" min="0" max="4" value="2"></label>'
            f'<label>もう1本読みたいか(0-4): <input type="number" class="sec-more" min="0" max="4" value="2"></label>'
            f'</div></details>'
            f'</div></section>'
        )

    survey_html = ""
    if include_post_reveal_survey:
        survey_html = (
            '<section id="post-survey" class="card">'
            '<h2>事後認識アンケート（決勝票封印後に記入・任意）</h2>'
            '<label>前回出場コンビと感じたID（カンマ区切り）: <input type="text" id="sv-vets"></label><br>'
            '<label>自由所感: <input type="text" id="sv-free"></label>'
            '</section>'
        )

    preview_html = (
        '<section id="auto-rank-preview" class="card preview-card">'
        '<h2>自動順位プレビュー（点数から 1位〜' + str(n_items) + '位 を自動確定）</h2>'
        '<p id="rank-status" class="status-msg"></p>'
        '<p id="tie-guide" class="tie-guide" style="display:none">同点の作品があります。必要なら同点グループ内の「↑ / ↓」ボタンで優先順を調整できます（未操作でも表示順で重複なし順位が自動確定します）。</p>'
        '<ol id="preview-list" class="preview-list"></ol>'
        '</section>'
    )

    js_code = (
        "<script>\n"
        "(function() {\n"
        "  const cards = Array.from(document.querySelectorAll('section.card[data-id]'));\n"
        "  const totalCount = cards.length;\n"
        "  const tieOrder = cards.map(c => c.dataset.id);\n"
        "  const dlBtn = document.getElementById('dl');\n"
        "  const statusEl = document.getElementById('rank-status');\n"
        "  const tieGuideEl = document.getElementById('tie-guide');\n"
        "  const previewListEl = document.getElementById('preview-list');\n"
        "\n"
        "  function parseScore(card) {\n"
        "    const raw = card.querySelector('.score-in').value.trim();\n"
        "    if (raw === '') return null;\n"
        "    const num = Number(raw);\n"
        "    if (!Number.isInteger(num) || num < 0 || num > 100) return NaN;\n"
        "    return num;\n"
        "  }\n"
        "\n"
        "  function computeAutoRanking() {\n"
        "    const items = cards.map(c => ({\n"
        "      id: c.dataset.id,\n"
        "      card: c,\n"
        "      score: parseScore(c)\n"
        "    }));\n"
        "    const missing = items.filter(x => x.score === null);\n"
        "    const invalid = items.filter(x => x.score !== null && Number.isNaN(x.score));\n"
        "    const valid = items.filter(x => typeof x.score === 'number' && !Number.isNaN(x.score));\n"
        "\n"
        "    valid.sort((a, b) => {\n"
        "      if (b.score !== a.score) return b.score - a.score;\n"
        "      return tieOrder.indexOf(a.id) - tieOrder.indexOf(b.id);\n"
        "    });\n"
        "\n"
        "    const rankById = {};\n"
        "    const scoreCounts = {};\n"
        "    valid.forEach((x, idx) => {\n"
        "      rankById[x.id] = idx + 1;\n"
        "      scoreCounts[x.score] = (scoreCounts[x.score] || 0) + 1;\n"
        "    });\n"
        "    const hasTies = Object.values(scoreCounts).some(cnt => cnt > 1);\n"
        "    return { items, valid, missing, invalid, rankById, scoreCounts, hasTies };\n"
        "  }\n"
        "\n"
        "  function swapTie(idA, idB) {\n"
        "    const iA = tieOrder.indexOf(idA);\n"
        "    const iB = tieOrder.indexOf(idB);\n"
        "    if (iA < 0 || iB < 0) return;\n"
        "    tieOrder[iA] = idB;\n"
        "    tieOrder[iB] = idA;\n"
        "    render();\n"
        "  }\n"
        "\n"
        "  function render() {\n"
        "    const st = computeAutoRanking();\n"
        "    cards.forEach(c => {\n"
        "      const id = c.dataset.id;\n"
        "      const badge = c.querySelector('.auto-rank-badge');\n"
        "      const sc = parseScore(c);\n"
        "      if (sc === null) {\n"
        "        badge.textContent = '暫定順位: 未入力';\n"
        "        badge.className = 'auto-rank-badge pending';\n"
        "      } else if (Number.isNaN(sc)) {\n"
        "        badge.textContent = '暫定順位: 0〜100の整数で入力';\n"
        "        badge.className = 'auto-rank-badge error';\n"
        "      } else {\n"
        "        const rk = st.rankById[id];\n"
        "        const tieTag = st.scoreCounts[sc] > 1 ? '（同点）' : '';\n"
        "        badge.textContent = '暫定順位: ' + rk + '位' + tieTag;\n"
        "        badge.className = 'auto-rank-badge ready';\n"
        "      }\n"
        "    });\n"
        "\n"
        "    tieGuideEl.style.display = st.hasTies ? 'block' : 'none';\n"
        "    previewListEl.innerHTML = '';\n"
        "    st.valid.forEach((x, idx) => {\n"
        "      const li = document.createElement('li');\n"
        "      const isTied = st.scoreCounts[x.score] > 1;\n"
        "      li.className = isTied ? 'preview-row tied' : 'preview-row';\n"
        "      const info = document.createElement('span');\n"
        "      info.textContent = (idx + 1) + '位: ' + x.id + '（' + x.score + '点）' + (isTied ? ' [同点]' : '');\n"
        "      li.appendChild(info);\n"
        "      if (isTied) {\n"
        "        const btns = document.createElement('span');\n"
        "        btns.className = 'tie-btns';\n"
        "        const prev = idx > 0 ? st.valid[idx - 1] : null;\n"
        "        const next = idx + 1 < st.valid.length ? st.valid[idx + 1] : null;\n"
        "        const upBtn = document.createElement('button');\n"
        "        upBtn.type = 'button';\n"
        "        upBtn.textContent = '↑';\n"
        "        upBtn.disabled = !(prev && prev.score === x.score);\n"
        "        upBtn.addEventListener('click', () => { if (prev) swapTie(prev.id, x.id); });\n"
        "        const dnBtn = document.createElement('button');\n"
        "        dnBtn.type = 'button';\n"
        "        dnBtn.textContent = '↓';\n"
        "        dnBtn.disabled = !(next && next.score === x.score);\n"
        "        dnBtn.addEventListener('click', () => { if (next) swapTie(x.id, next.id); });\n"
        "        btns.appendChild(upBtn);\n"
        "        btns.appendChild(dnBtn);\n"
        "        li.appendChild(btns);\n"
        "      }\n"
        "      previewListEl.appendChild(li);\n"
        "    });\n"
        "    st.missing.forEach(x => {\n"
        "      const li = document.createElement('li');\n"
        "      li.className = 'preview-row pending';\n"
        "      li.textContent = '未入力: ' + x.id;\n"
        "      previewListEl.appendChild(li);\n"
        "    });\n"
        "    st.invalid.forEach(x => {\n"
        "      const li = document.createElement('li');\n"
        "      li.className = 'preview-row error';\n"
        "      li.textContent = '入力エラー（0〜100の整数のみ）: ' + x.id;\n"
        "      previewListEl.appendChild(li);\n"
        "    });\n"
        "\n"
        "    const remaining = st.missing.length + st.invalid.length;\n"
        "    if (remaining > 0) {\n"
        "      statusEl.textContent = '残り ' + remaining + ' 作品の点数（0〜100 整数）を入力すると投票JSONを保存できます。';\n"
        "      statusEl.className = 'status-msg warn';\n"
        "      dlBtn.disabled = true;\n"
        "      dlBtn.textContent = '未入力あり（残り ' + remaining + ' 件） — 投票JSON保存不可';\n"
        "    } else {\n"
        "      statusEl.textContent = '全 ' + totalCount + ' 作品の採点完了（1位〜' + totalCount + '位 自動確定済み）。下のボタンから保存できます。';\n"
        "      statusEl.className = 'status-msg ok';\n"
        "      dlBtn.disabled = false;\n"
        f"      dlBtn.textContent = '投票JSON保存 ({html.escape(ballot_filename)})';\n"
        "    }\n"
        "  }\n"
        "\n"
        "  cards.forEach(c => {\n"
        "    const inp = c.querySelector('.score-in');\n"
        "    inp.addEventListener('input', render);\n"
        "    inp.addEventListener('change', render);\n"
        "  });\n"
        "\n"
        "  dlBtn.addEventListener('click', () => {\n"
        "    const st = computeAutoRanking();\n"
        "    if (st.missing.length > 0 || st.invalid.length > 0) {\n"
        "      alert('全 ' + totalCount + ' 作品の点数（0〜100 整数）を入力してください（未入力・不正: ' + (st.missing.length + st.invalid.length) + ' 件）。');\n"
        "      return;\n"
        "    }\n"
        "    const ballots = cards.map(c => {\n"
        "      const id = c.dataset.id;\n"
        "      const dv = c.querySelector('.sec-deja-vu').value;\n"
        "      return {\n"
        "        blind_id: id,\n"
        "        rank: st.rankById[id],\n"
        "        score_100: parseScore(c),\n"
        "        comment: c.querySelector('.note-in').value || '',\n"
        "        secondary_ratings: {\n"
        "          humor: Number(c.querySelector('.sec-humor').value || 0),\n"
        "          duo_identity: Number(c.querySelector('.sec-duo').value || 0),\n"
        "          deja_vu: dv === 'NOT_APPLICABLE' ? 'NOT_APPLICABLE' : Number(dv || 0),\n"
        "          naturalness: Number(c.querySelector('.sec-nat').value || 0),\n"
        "          want_more: Number(c.querySelector('.sec-more').value || 0)\n"
        "        }\n"
        "      };\n"
        "    });\n"
        f"    const payload = {{ round_stage: '{html.escape(round_stage)}', ballots }};\n"
        "    const sv = document.getElementById('sv-vets');\n"
        "    if (sv) { payload.post_reveal_survey = { recognized_v1_veterans: sv.value.split(',').map(x=>x.trim()).filter(Boolean), free_feedback: (document.getElementById('sv-free')||{}).value || '' }; }\n"
        "    const blob = new Blob([JSON.stringify(payload, null, 2) + '\\n'], {type: 'application/json'});\n"
        "    const a = document.createElement('a'); a.href = URL.createObjectURL(blob);\n"
        f"    a.download = '{html.escape(ballot_filename)}'; a.click();\n"
        "  });\n"
        "\n"
        "  render();\n"
        "})();\n"
        "</script>\n"
    )

    return (
        "<!DOCTYPE html>\n<html lang=\"ja\">\n<head>\n<meta charset=\"utf-8\">\n"
        f"<title>{html.escape(title)}</title>\n"
        "<style>"
        "body{font-family:sans-serif;max-width:920px;margin:24px auto;line-height:1.7;background:#fafafa;color:#222;padding:0 12px}"
        ".card{background:#fff;border:1px solid #ddd;border-radius:8px;padding:18px;margin:16px 0}"
        ".card-head{display:flex;justify-content:space-between;align-items:center;gap:12px}"
        ".card-head h2{margin:0}"
        ".auto-rank-badge{padding:4px 10px;border-radius:999px;font-size:14px;font-weight:bold;background:#eee;color:#555}"
        ".auto-rank-badge.ready{background:#e6f4ea;color:#137333}"
        ".auto-rank-badge.error{background:#fce8e6;color:#c5221f}"
        ".script{padding:12px;background:#f5f5f5;border-radius:6px;margin:10px 0}"
        ".primary-row{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin:8px 0}"
        ".score-in{width:88px;padding:6px;font-size:16px}"
        ".note-in{width:340px;max-width:100%;padding:6px}"
        ".sec-details{margin-top:8px;font-size:13px;color:#555}"
        ".sec-grid{display:flex;flex-wrap:wrap;gap:10px;margin-top:8px}"
        ".preview-list{list-style:none;padding:0;margin:10px 0}"
        ".preview-row{display:flex;justify-content:space-between;align-items:center;padding:6px 10px;border-bottom:1px solid #eee}"
        ".preview-row.tied{background:#fff8e1}"
        ".preview-row.pending{color:#888}"
        ".preview-row.error{color:#c5221f}"
        ".tie-btns button{margin-left:4px;padding:2px 8px;cursor:pointer}"
        ".status-msg.warn{color:#b06000;font-weight:bold}"
        ".status-msg.ok{color:#137333;font-weight:bold}"
        ".tie-guide{font-size:13px;color:#7a4f01;background:#fff8e1;padding:8px 10px;border-radius:6px}"
        "#dl{padding:12px 20px;font-size:16px;cursor:pointer;border-radius:6px;border:1px solid #137333;background:#137333;color:#fff}"
        "#dl:disabled{background:#ccc;border-color:#bbb;color:#666;cursor:not-allowed}"
        "</style>\n</head>\n<body>\n"
        f"<h1>{html.escape(title)}</h1>\n"
        "<p>提示された台本の本文のみから、各作品の点数（0〜100 の整数）を入力してください。順位は点数から自動計算されます。</p>\n"
        + "\n".join(cards)
        + "\n"
        + preview_html
        + "\n"
        + survey_html
        + f'\n<button id="dl" disabled>未入力あり（残り {n_items} 件） — 投票JSON保存不可</button>\n'
        + js_code
        + "</body>\n</html>\n"
    )


def build_chatgpt_reverse_packs(
    entries: list[dict[str, Any]],
    pack_title: str,
    prefix_a: str,
    prefix_b: str,
) -> dict[str, Any]:
    """Build forward (Pack A) and exact reverse (Pack B) ChatGPT blind markdown packs + center-item metadata."""
    n = len(entries)
    pack_a_entries: list[dict[str, Any]] = []
    pack_b_entries: list[dict[str, Any]] = []
    map_a: dict[str, str] = {}
    map_b: dict[str, str] = {}

    for idx, e in enumerate(entries, start=1):
        cid = f"{prefix_a}_{idx:02d}"
        map_a[cid] = str(e["duo_id"])
        pack_a_entries.append({"blind_id": cid, "script_text": e["script_text"]})

    for idx, e in enumerate(reversed(entries), start=1):
        cid = f"{prefix_b}_{idx:02d}"
        map_b[cid] = str(e["duo_id"])
        pack_b_entries.append({"blind_id": cid, "script_text": e["script_text"]})

    def _render(items: list[dict[str, Any]], label: str) -> str:
        lines = [
            f"# {pack_title}（{label}）",
            "",
            f"- 提示された全{n}本を本文のみから比較し、1位〜{n}位の重複ない順位をJSONのみで出力してください。",
            '- 出力JSON: `{"pack_id":"' + label + '","evaluations":[{"blind_id":"...","rank":1,"score_100":90,"comment":"..."}]}`',
            "",
        ]
        for it in items:
            lines.extend([f"## {it['blind_id']}", "", str(it["script_text"]), "", "---", ""])
        return "\n".join(lines)

    center_fixed_duo = entries[n // 2]["duo_id"] if (n % 2 == 1 and n > 0) else None
    return {
        "pack_a_md": _render(pack_a_entries, "PACK_A"),
        "pack_b_md": _render(pack_b_entries, "PACK_B"),
        "map_a": map_a,
        "map_b": map_b,
        "center_fixed_position_1based": (n // 2 + 1) if n % 2 == 1 else None,
        "center_fixed_duo_id": center_fixed_duo,
    }
