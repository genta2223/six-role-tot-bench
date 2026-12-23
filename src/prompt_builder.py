"""Shared template builder and parity verifier for G3 and G5 prompts (Cycle 0R2).

Ensures that prompts/g3_six_role_tot.md and prompts/g5_role_free_instruction_matched_tot.md
are generated from the exact same template (prompts/templates/g3_g5_shared_template.md)
with ZERO differences outside the explicitly enumerated role/persona slots.

Scientific Guards:
- AST assert == 0
- Deterministic UTF-8 LF output
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence


SHARED_TEMPLATE_REL = "prompts/templates/g3_g5_shared_template.md"
G3_PROMPT_REL = "prompts/g3_six_role_tot.md"
G5_PROMPT_REL = "prompts/g5_role_free_instruction_matched_tot.md"

REQUIRED_SHARED_CLAUSES = (
    "指示配分（Instructed Allocation: 守り50%・攻め50%）",
    "多数派合意や暗黙の前提に対して反例・論理トラップ・代替仮説を検証する。",
    "多数派合意や暗黙の前提・論理トラップ・境界条件破綻・代替仮説を点検し、",
    "前提・データ・命題が真かつ正常である場合は、誤った反証や過剰懐疑を行わず妥当性を承認する。",
)

G3_SLOTS: Dict[str, str] = {
    "OPENING_LINE": "あなたは6名の専門家・助手から構成される研究検討チームとして、4ターン構成の構造化討議を実行してください。",
    "ITEMS_SECTION_TITLE": "役割定義（6名構成）",
    "SLOT_1_LABEL": "Expert A（構造・原理担当／攻め主軸）",
    "SLOT_2_LABEL": "Expert B（厳密形式・数学検証担当／守り主軸）",
    "SLOT_3_LABEL": "Expert C（計算・実装・システム担当／攻め・守り両軸）",
    "SLOT_4_LABEL": "助手A（一次データ・事実照合担当／守り主軸）",
    "SLOT_5_LABEL": "助手B（統合・構造整理担当／攻め主軸）",
    "SLOT_6_LABEL": "助手C（Anti-Conservative / 反証・前提点検担当／守り・攻め橋渡し）",
    "TURN1_ACTOR_ATTACK": "Expert A・B・C がそれぞれの視点から",
    "TURN1_ACTOR_DEFENSE": "助手A・Bが",
    "TURN2_ACTOR_FALSIFY": "助手Cが",
    "TURN2_ACTOR_FACT": "助手Aが",
    "TURN3_ACTOR_SYNTH": "Expert A・B・C が",
    "TURN3_ACTOR_SUMMARY": "助手Bが",
}

G5_SLOTS: Dict[str, str] = {
    "OPENING_LINE": "あなたは複雑な研究・論理・実装課題を解決する分析者として、以下の4ターン構成の構造化検証手順を実行してください。",
    "ITEMS_SECTION_TITLE": "必須検証項目（6項目）",
    "SLOT_1_LABEL": "検証項目1（構造・原理分析／攻め主軸）",
    "SLOT_2_LABEL": "検証項目2（厳密形式・数学検証／守り主軸）",
    "SLOT_3_LABEL": "検証項目3（計算・実装・システム検証／攻め・守り両軸）",
    "SLOT_4_LABEL": "検証項目4（一次データ・事実照合／守り主軸）",
    "SLOT_5_LABEL": "検証項目5（統合・構造整理／攻め主軸）",
    "SLOT_6_LABEL": "検証項目6（反証・前提点検／守り・攻め橋渡し）",
    "TURN1_ACTOR_ATTACK": "構造・原理、厳密形式・数理、計算・実装の3観点から",
    "TURN1_ACTOR_DEFENSE": "一次データ・整理の観点から",
    "TURN2_ACTOR_FALSIFY": "反証・前提点検の観点から",
    "TURN2_ACTOR_FACT": "一次データ照合の観点から",
    "TURN3_ACTOR_SYNTH": "構造・原理、厳密形式・数理、計算・実装の3観点を統合し、",
    "TURN3_ACTOR_SUMMARY": "統合整理の観点から",
}


class PromptParityError(ValueError):
    """Raised when G3 and G5 prompts diverge outside allowed role/persona slots."""


def render_from_template(template_text: str, slots: Mapping[str, str]) -> str:
    """Substitute only the declared role/persona slots while preserving task placeholders."""
    rendered = template_text
    for key, val in slots.items():
        token = "{{" + key + "}}"
        if token not in rendered:
            raise PromptParityError(f"Expected slot placeholder '{token}' not found in shared template.")
        rendered = rendered.replace(token, val)
    return rendered.replace("\r\n", "\n")


def build_g3_and_g5(repo_root: Path, write_files: bool = False) -> Dict[str, Any]:
    """Render G3 and G5 prompts from the shared template and optionally write them in LF."""
    root = repo_root.resolve()
    template_path = root / SHARED_TEMPLATE_REL
    if not template_path.is_file():
        raise PromptParityError(f"Shared template not found: {SHARED_TEMPLATE_REL}")

    template_text = template_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    g3_text = render_from_template(template_text, G3_SLOTS)
    g5_text = render_from_template(template_text, G5_SLOTS)

    if write_files:
        (root / G3_PROMPT_REL).write_bytes(g3_text.encode("utf-8"))
        (root / G5_PROMPT_REL).write_bytes(g5_text.encode("utf-8"))

    return {
        "template_path": SHARED_TEMPLATE_REL,
        "g3_path": G3_PROMPT_REL,
        "g5_path": G5_PROMPT_REL,
        "g3_text": g3_text,
        "g5_text": g5_text,
    }


def verify_g3_g5_parity(repo_root: Path) -> Dict[str, Any]:
    """Verify exact template parity between on-disk G3 and G5 prompts."""
    root = repo_root.resolve()
    built = build_g3_and_g5(root, write_files=False)

    g3_disk = (root / G3_PROMPT_REL).read_text(encoding="utf-8").replace("\r\n", "\n")
    g5_disk = (root / G5_PROMPT_REL).read_text(encoding="utf-8").replace("\r\n", "\n")

    g3_exact = g3_disk == built["g3_text"]
    g5_exact = g5_disk == built["g5_text"]

    # Reverse-mask slot values and confirm 0 non-slot character diff
    g3_masked = g3_disk
    g5_masked = g5_disk
    for key in sorted(G3_SLOTS.keys(), key=lambda k: len(G3_SLOTS[k]), reverse=True):
        g3_masked = g3_masked.replace(G3_SLOTS[key], f"<<{key}>>")
    for key in sorted(G5_SLOTS.keys(), key=lambda k: len(G5_SLOTS[k]), reverse=True):
        g5_masked = g5_masked.replace(G5_SLOTS[key], f"<<{key}>>")
    non_slot_diff_zero = g3_masked == g5_masked

    missing_clauses_g3 = [c for c in REQUIRED_SHARED_CLAUSES if c not in g3_disk]
    missing_clauses_g5 = [c for c in REQUIRED_SHARED_CLAUSES if c not in g5_disk]

    passed = (
        g3_exact
        and g5_exact
        and non_slot_diff_zero
        and len(missing_clauses_g3) == 0
        and len(missing_clauses_g5) == 0
    )
    return {
        "passed": passed,
        "g3_matches_template": g3_exact,
        "g5_matches_template": g5_exact,
        "non_slot_diff_zero": non_slot_diff_zero,
        "missing_clauses_g3": missing_clauses_g3,
        "missing_clauses_g5": missing_clauses_g5,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate or verify G3/G5 shared-template prompt parity.")
    parser.add_argument("--repo-root", default=".", help="Repository root path.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true", help="Generate G3 and G5 prompts from shared template.")
    mode.add_argument("--verify", action="store_true", help="Verify G3 and G5 prompts have 0 non-slot diff.")
    args = parser.parse_args(argv)

    root = Path(args.repo_root).resolve()
    if args.generate:
        build_g3_and_g5(root, write_files=True)
        report = verify_g3_g5_parity(root)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["passed"] else 1

    report = verify_g3_g5_parity(root)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
