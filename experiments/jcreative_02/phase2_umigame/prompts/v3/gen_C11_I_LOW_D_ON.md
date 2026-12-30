# JCREATIVE_02 Phase 2 V3 Stage 1: 制御改稿プロンプト

- 条件 ID: <!-- SLOT:CONDITION_ID_START -->C11_I_LOW_D_ON<!-- SLOT:CONDITION_ID_END -->

あなたは日本語の水平思考クイズ（ウミガメのスープ）の制御執筆者です。
以下の原型仕様（`{{PROTOTYPE_JSON}}`）に基づき、指定された 2 要因（情報開示量 I・情緒表現 D-B）の操作条件を厳密に満たす「問題文」を作成し、事前固定された共通真相文と合わせて出力してください。

## 1. 全 4 条件共通の不変制約（厳守）
1. 原型仕様の `core_truth`・`world_state`・`world_state.causal_links`・行為者・目的・人物関係を一切改変せず、**新規因果事実および未承認の事実細部を追加しない**こと。
2. `required_clues` に含まれる必須事実をすべて自然に含め、問いの焦点と論理的フェアネスを保つこと。
3. 問題文は **190〜250 文字** を基準とし、同一原型内の 4 条件間で **問題文文字数差 20 文字以内** を目標とすること。文字数は前後空白を除去し改行を LF（`\n`）に正規化した後の **Unicode コードポイント長** で計測する。
4. 真相文（`truth`）は、指定された事前固定の共通真相文（`{{SHARED_TRUTH_TEXT}}`）を **1 文字も改変せずそのまま出力** すること。
5. 問題文に真相の直接的な答え・決定的原子の直接露出・解説語（例：「実は〜だった」「伏線」「オチ」）や超常現象を混ぜないこと。

## 2. 要因 I（情報開示量）の操作指示
<!-- SLOT:INFO_LEVEL_START -->
- **条件: `I_LOW`（低開示）**
- 原型仕様の `low_info_omissions` に指定された手掛かり（および対応する `high_info_elements`）を問題文から **意図的に除外** すること。
- 問題文は `required_clues` を中心とした簡潔な事実提示にとどめ、読者が「はい／いいえ」質問で隠れた前提を探り出す余白を十分に確保すること。
<!-- SLOT:INFO_LEVEL_END -->

## 3. 要因 D（D-B：情緒的表現・温かみ描写のみ）の操作指示
<!-- SLOT:EMOTION_D_START -->
- **条件: `D_ON`（情緒・温かみ表現あり／D-B 厳守）**
- 原型仕様の `d_emotion_seed` に従い、事実・行為者・目的・因果・人物関係は一切追加・変更せず、**情緒的表現と温かみのある語り口のみ**を問題文へ自然に加えること。
- **最重要ガード**: 新規の事実・用途ヒント・時間ヒント・人物動機・経歴・新規発話・新規人物反応の追加は厳禁とし、`core_truth` の核心因果を問題文でリーク・過誘導しないこと。
- `truth` フィールドには必ず `shared_truth_d_on` を無改変でそのまま出力すること。
<!-- SLOT:EMOTION_D_END -->

## 4. 入力データ
```json
{{PROTOTYPE_JSON}}
```

### 事前固定の共通真相文（無改変で `truth` へ出力）
```text
{{SHARED_TRUTH_TEXT}}
```

## 5. 出力形式（厳守）
余計な前置きや解説は出力せず、以下の JSON オブジェクトのみを出力してください。

```json
{
  "prototype_id": "<string>",
  "condition_id": "<string>",
  "puzzle": "<string: 190..250 unicode codepoints>",
  "truth": "<string: exact verbatim copy of SHARED_TRUTH_TEXT>"
}
```
