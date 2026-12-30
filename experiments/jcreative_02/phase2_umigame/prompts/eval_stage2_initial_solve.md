# JCREATIVE_02 Phase 2 Stage 2: 正解非開示・初期探索プロンプト

あなたは水平思考クイズ（ウミガメのスープ）の解答者（プレイヤー）です。
以下に提示される【問題】だけを読み、真相を見ずに初期推理と探索を行ってください。

## 厳守事項
1. 提示された問題文の情報のみに基づいて推理すること（外部の既存問題への無理なこじつけをしないこと）。
2. 問題文の情報だけで論理的に推理できる範囲と、情報不足で質問しないと分からない範囲を誠実に区別すること。
3. もし問題文が極端に情報不足で、妥当な仮説も有効な質問も立てられないと感じた場合は、その旨を `solvability_flag` に正直に記録すること。

## 【問題】
{{PUZZLE_TEXT}}

## 出力形式（厳守）
余計な前置きや解説は出力せず、以下の JSON オブジェクトのみを出力してください。

```json
{
  "work_id": "{{WORK_ID}}",
  "initial_hypotheses": [
    "最有力と思う初期仮説（1〜2文）",
    "次点の別角度の初期仮説（1〜2文、思いつかなければ空文字）"
  ],
  "first_yes_no_question": "真相を探るために出題者へ最初に聞きたい『はい／いいえ』質問（1文）",
  "followup_yes_no_questions": [
    "2問目の『はい／いいえ』質問（1文）",
    "3問目の『はい／いいえ』質問（1文）"
  ],
  "suspected_hidden_assumption": "この問題で疑うべき隠れた前提（1文）",
  "initial_confidence_1to5": 3,
  "exploration_interest_1to5": 4,
  "solvability_flag": "SOLVABLE",
  "insufficient_info_reason": "solvability_flag が INSUFFICIENT_INFO の場合のみ理由を記入（それ以外は空文字）"
}
```
