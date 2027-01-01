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
    """Build HUMAN_BLIND reader HTML with 0-4 secondary ratings & optional post-reveal survey."""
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
            f'<h2>{bid}</h2>'
            f'<div class="script">{sc_html}</div>'
            f'<div class="inputs">'
            f'<label>順位(1-{len(entries)}): <input type="number" class="rank-in" min="1" max="{len(entries)}"></label>'
            f'<label>100点採点: <input type="number" class="score-in" min="0" max="100"></label>'
            f'<label>笑い度(0-4): <input type="number" class="sec-humor" min="0" max="4" value="2"></label>'
            f'<label>コンビらしさ(0-4): <input type="number" class="sec-duo" min="0" max="4" value="2"></label>'
            f'{deja_vu_ctrl}'
            f'<label>自然さ(0-4): <input type="number" class="sec-nat" min="0" max="4" value="2"></label>'
            f'<label>もう1本読みたいか(0-4): <input type="number" class="sec-more" min="0" max="4" value="2"></label>'
            f'<label>一言コメント: <input type="text" class="note-in"></label>'
            f'</div></section>'
        )

    survey_html = ""
    if include_post_reveal_survey:
        survey_html = (
            '<section id="post-survey" class="card">'
            '<h2>事後認識アンケート（決勝票封印後に記入）</h2>'
            '<label>前回出場コンビと感じたID（カンマ区切り）: <input type="text" id="sv-vets"></label><br>'
            '<label>自由所感: <input type="text" id="sv-free"></label>'
            '</section>'
        )

    return (
        "<!DOCTYPE html>\n<html lang=\"ja\">\n<head>\n<meta charset=\"utf-8\">\n"
        f"<title>{html.escape(title)}</title>\n"
        "<style>body{font-family:sans-serif;max-width:920px;margin:24px auto;line-height:1.7;background:#fafafa;color:#222}"
        ".card{background:#fff;border:1px solid #ddd;border-radius:8px;padding:18px;margin:16px 0}"
        ".script{padding:12px;background:#f5f5f5;border-radius:6px;margin:10px 0}</style>\n</head>\n<body>\n"
        f"<h1>{html.escape(title)}</h1>\n"
        "<p>提示された台本の本文のみから評価してください。</p>\n"
        + "\n".join(cards)
        + "\n"
        + survey_html
        + f'\n<button id="dl" style="padding:10px 18px;font-size:16px;cursor:pointer">投票JSON保存 ({html.escape(ballot_filename)})</button>\n'
        + "<script>\n"
        + "document.getElementById('dl').addEventListener('click', () => {\n"
        + "  const ballots = [];\n"
        + "  document.querySelectorAll('section.card[data-id]').forEach(c => {\n"
        + "    const dv = c.querySelector('.sec-deja-vu').value;\n"
        + "    ballots.push({\n"
        + "      blind_id: c.dataset.id,\n"
        + "      rank: Number(c.querySelector('.rank-in').value || 0),\n"
        + "      score_100: Number(c.querySelector('.score-in').value || 0),\n"
        + "      comment: c.querySelector('.note-in').value || '',\n"
        + "      secondary_ratings: {\n"
        + "        humor: Number(c.querySelector('.sec-humor').value || 0),\n"
        + "        duo_identity: Number(c.querySelector('.sec-duo').value || 0),\n"
        + "        deja_vu: dv === 'NOT_APPLICABLE' ? 'NOT_APPLICABLE' : Number(dv || 0),\n"
        + "        naturalness: Number(c.querySelector('.sec-nat').value || 0),\n"
        + "        want_more: Number(c.querySelector('.sec-more').value || 0)\n"
        + "      }\n"
        + "    });\n"
        + "  });\n"
        + f"  const payload = {{ round_stage: '{html.escape(round_stage)}', ballots }};\n"
        + "  const sv = document.getElementById('sv-vets');\n"
        + "  if (sv) { payload.post_reveal_survey = { recognized_v1_veterans: sv.value.split(',').map(x=>x.trim()).filter(Boolean), free_feedback: (document.getElementById('sv-free')||{}).value || '' }; }\n"
        + "  const blob = new Blob([JSON.stringify(payload, null, 2) + '\\n'], {type: 'application/json'});\n"
        + "  const a = document.createElement('a'); a.href = URL.createObjectURL(blob);\n"
        + f"  a.download = '{html.escape(ballot_filename)}'; a.click();\n"
        + "});\n"
        + "</script>\n</body>\n</html>\n"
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
