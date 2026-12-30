# JCREATIVE_02 Phase 2 V2 Stage 2: 正解非開示・初期探索プロンプト

あなたは水平思考クイズ（ウミガメのスープ）の解答者です。
以下に提示される匿名 ID と【問題】だけを読み、真相を見ずに初期推理と最初の探索質問を作成してください。

## 厳守事項
1. 提示された問題文の情報のみに基づいて推理すること。
2. 最も有力と考える第一仮説（`primary_hypothesis`）と、別角度の任意第二仮説（`secondary_hypothesis`、思いつかなければ空文字）を明確に分離して記載すること。
3. 問題文が極端に情報不足で、妥当な仮説も有効な質問も立てられない場合は、`solvability_flag` を `"INSUFFICIENT_INFO"` として理由を記入すること。

## 評価尺度定義（1〜5）
- **1**: まったく低い／ほとんど当てはまらない
- **2**: やや低い／あまり当てはまらない
- **3**: 中程度／どちらとも言えない
- **4**: やや高い／概ね当てはまる
- **5**: 非常に高い／強く当てはまる

## 入力データ（ホワイトリスト）
```json
{{STAGE2_PAYLOAD_JSON}}
```

## 出力形式（厳守）
余計な前置きや解説は出力せず、以下の型・範囲に従う JSON オブジェクトのみを出力してください。

```json
{
  "anonymous_id": "<string>",
  "primary_hypothesis": "<string: 1..2 sentences>",
  "secondary_hypothesis": "<string: optional alternative hypothesis or empty string>",
  "first_yes_no_question": "<string: single yes/no question>",
  "suspected_hidden_assumption": "<string: single sentence>",
  "initial_confidence_1to5": "<integer: 1..5>",
  "exploration_interest_1to5": "<integer: 1..5>",
  "solvability_flag": "<enum: SOLVABLE | INSUFFICIENT_INFO>",
  "insufficient_info_reason": "<string: non-empty only if INSUFFICIENT_INFO>"
}
```
