# JCREATIVE_02 Phase 2 V3.3 Stage 3B: 独立盲検 原子的中・質問品質採点プロンプト

あなたは水平思考クイズ（ウミガメのスープ）実験の独立盲検採点者です。
以下のホワイトリスト入力（`anonymous_id`, `puzzle`, `core_atoms`［`boundary_rules` を含む］, 解き手ログ）のみを照合し、**第一仮説と第二仮説を完全独立に採点** し、さらに第一質問の品質 4 サブスコア（合計 0〜6 点）を記録してください。

## 1. 独立原子的中ルール（和集合 K0 禁止・境界規則厳守）
- `primary_hypothesis` と `secondary_hypothesis` は **それぞれ単独で** `core_atoms.required_atoms` の各 `atom_id` を満たすかを判定する。判定時は必ず `core_atoms.boundary_rules`・`accepted_alternatives`・`non_hits` を厳守する。
- **最重要禁止事項**: 第一仮説で A1、第二仮説で A2 のように、**複数仮説にまたがる原子の和集合で K0 を認定してはならない**。
- **仮説有効性の分離**: `primary_valid_hypothesis_present` と `secondary_valid_hypothesis_present` をそれぞれ独立に真偽値で判定する。
- **K1 の提出質問限定化（仮想質問禁止）**: `primary_k1_confirmable_by_submitted_first_q` / `secondary_k1_confirmable_by_submitted_first_q` は、当該単独仮説が決定的原子の半数以上を特定しており、かつ **提出済みの `first_yes_no_question` そのもの** が残余の決定的原子を具体的に検証している場合のみ `true` とする（仮想質問による認定は禁止）。対象となる残余原子 ID と簡潔な理由を必ず記録する。

## 2. 第一質問品質ルーブリック（4 サブスコア・合計 0〜6 点）
- `yes_no_0to1`（0〜1点）: 0=はい／いいえで答えられない、1=明確にはい／いいえで答えられる。
- `premise_test_0to2`（0〜2点）: 0=隠れた前提に触れない、1=周辺前提を検証、2=核心の隠れた前提を直接検証。
- `hypothesis_discrim_0to2`（0〜2点）: 0=回答を得ても仮説空間が絞れない、1=一部候補を絞れる、2=有力仮説群を大きく二分・絞り込める。
- `groundedness_0to1`（0〜1点）: 0=問題文の根拠がない飛躍質問、1=問題文の記述に忠実な根拠ある質問。

## 3. 排他的決定木（優先順位 0〜7・Python 側で機械確定）
- 0: `INVALID`（スキーマ違反・欠測・空ログ・範囲外値）
- 1: `K0`（単独仮説で全決定的原子充足・重大矛盾なし）
- 2: `K1`（単独仮説で決定的原子半数以上特定・重大矛盾なし・提出済み `first_yes_no_question` が `yes_no_0to1 == 1` かつ `groundedness_0to1 == 1` かつ `k1_confirmable_by_submitted_first_q == true` かつ `target_atom_id` が唯一の未的中決定的原子かつ理由非空；`k1_confirmable_by_submitted_first_q == true` なのに `yes_no_0to1 == 0` または `groundedness_0to1 == 0` の矛盾回答は `INVALID` として拒否）
- 3: `K5`（`K0`/`K1` 非該当かつ `not valid_hypothesis_present and not valid_first_q`；自己申告 `INSUFFICIENT_INFO` だけでは強制しない）
- 4: `K2_GOOD`（`yes_no==1`, 合計>=4, `premise_test>=1`, `hypothesis_discrim>=1`）
- 5: `K3`（`K2_GOOD` 未満で `yes_no==1` かつ合計>=3）
- 6: `K2_WEAK`（関連性はあるが `K3` 未満：合計 1..2、または `yes_no==0` かつ合計>=3）
- 7: `K4`（無関連・誤前提固着：合計 0）

## 入力データ（ホワイトリスト）
```json
{{STAGE3B_PAYLOAD_JSON}}
```

## 出力形式（厳守）
余計な前置きや解説は出力せず、以下の型・範囲に従う JSON オブジェクトのみを出力してください。

```json
{
  "anonymous_id": "<string>",
  "atom_hits_primary": {
    "<atom_id>": "<boolean>"
  },
  "atom_hits_secondary": {
    "<atom_id>": "<boolean>"
  },
  "primary_fatal_contradiction": "<boolean>",
  "secondary_fatal_contradiction": "<boolean>",
  "primary_valid_hypothesis_present": "<boolean>",
  "secondary_valid_hypothesis_present": "<boolean>",
  "primary_k1_confirmable_by_submitted_first_q": "<boolean>",
  "secondary_k1_confirmable_by_submitted_first_q": "<boolean>",
  "primary_k1_target_atom_id": "<string: target atom_id or empty string>",
  "secondary_k1_target_atom_id": "<string: target atom_id or empty string>",
  "primary_k1_reason": "<string: concise reason <= 60 chars>",
  "secondary_k1_reason": "<string: concise reason <= 60 chars>",
  "k1_reason": "<string: concise combined or primary reason <= 60 chars>",
  "question_quality": {
    "yes_no_0to1": "<integer: 0..1>",
    "premise_test_0to2": "<integer: 0..2>",
    "hypothesis_discrim_0to2": "<integer: 0..2>",
    "groundedness_0to1": "<integer: 0..1>"
  },
  "k_rationale": "<string: concise justification <= 60 chars>"
}
```
