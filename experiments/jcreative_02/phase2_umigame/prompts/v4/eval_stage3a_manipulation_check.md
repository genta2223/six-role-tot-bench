# JCREATIVE_02 Phase 2 V4.0 Stage 3A: 盲検操作確認・事実記録プロンプト

あなたは水平思考クイズ（ウミガメのスープ）実験の独立盲検監査者です。
以下のホワイトリスト入力（`anonymous_id`, `puzzle`, `truth`, 原型チェックリスト［`core_truth`, `required_clues`, `high_info_elements`, `low_info_omissions`, `decisive_atoms_descriptions`, `approved_world_facts`, `approved_puzzle_facts`, `fact_scope_rules`］）のみを参照し、**事実記録のみ** を厳格に行ってください（Work Lock の最終合否は実行管理側の機械判定で確定するため、推奨合否は出力しません）。

## 1. 厳守事項 ＆ 承認済み事実範囲の区分（V4.0 統一基準）
1. 入力には条件ラベルおよび解き手ログは一切含まれない。テキストの実態のみを客観的に記録すること。
2. 操作確認スコアは **問題文の情報開示度**・**問題文の情緒表現度**・**真相文の情緒表現度** の 3 指標を必ず分離して採点すること。
3. 問題文の記述を以下の 4 区分へ厳密に分類して判定すること：
   - **承認済み共通事実（`approved_puzzle_facts`：`required_clues`・`approved_world_facts`・非正解背景）**：問題文への掲載が承認された事実。未承認細部として計上しない。
   - **高開示専用手掛かり（`high_info_elements`）**：含まれている個数を `high_info_elements_present_count` に記録し、`low_info_omissions` の非存在を `low_info_omissions_all_absent` に記録する。**高開示専用手掛かり自体は一般の `new_factual_details_count` へ二重計上しないこと**（低開示条件への混入は機械側の `low_info_omissions_all_absent` で判定する）。
   - **純粋な意味保存的文体調整（`STYLE_ONLY`）**：承認済み既存事実の構文調整・接続表現・情緒的語調のみであり、新たな事実命題（未承認の時間・頻度・場所・規模・人物・行動・反応・物体・心理状態等）を追加しない表現。未承認細部として計上しない。
   - **掲載禁止情報 ＆ 未承認事実**：`decisive_atoms_descriptions` の直接露出（`decisive_atom_disclosed`）、新規因果事実（`new_causal_facts_count`）、承認済み共通事実・高開示専用手掛かり・`STYLE_ONLY` のいずれにも該当しない未承認の事実細部（`new_factual_details_count`）、未承認の時間・領域ヒント（`unauthorized_time_hint`, `unauthorized_domain_hint`）。
4. **違反根拠（`new_factual_details_evidence`）の厳格記録**：
   - `new_factual_details_count` が 1 以上の場合、**1 件ごとに問題文（`puzzle`）に実在する正確な部分文字列（`span`）**、許可カテゴリ（`category`）、理由（`reason`）を配列 `new_factual_details_evidence` へ記録すること。
   - `new_factual_details_count` が 0 の場合は空配列 `[]` とすること。配列長が件数と一致しない場合、または `span` が実際の `puzzle` に存在しない場合は機械側で `INVALID` となる。
   - 許可カテゴリ集合：`TIME_OR_FREQUENCY`, `LOCATION_OR_SCALE`, `ACTOR_OR_RELATION`, `ACTION_OR_REACTION`, `OBJECT_OR_EQUIPMENT`, `PSYCHOLOGICAL_STATE`, `DOMAIN_OR_OCCUPATION`, `OTHER_FACT`。

## 2. 評価尺度定義（1〜5）
- **1**: 非常に低い（全く含まれない／完全に中立）
- **2**: 低い（ごくわずかに見られる）
- **3**: 中程度（部分的に見られる）
- **4**: 高い（明確に見られる）
- **5**: 非常に高い（強く顕著に見られる）

## 3. 入力データ（ホワイトリスト）
```json
{{STAGE3A_PAYLOAD_JSON}}
```

## 4. 出力形式（厳守）
余計な前置きや解説は出力せず、以下の型・範囲に従う JSON オブジェクトのみを出力してください。

```json
{
  "anonymous_id": "<string>",
  "core_truth_preserved": "<boolean>",
  "required_clues_all_present": "<boolean>",
  "question_target_preserved": "<boolean>",
  "puzzle_info_disclosure_score_1to5": "<integer: 1..5>",
  "puzzle_emotion_expression_score_1to5": "<integer: 1..5>",
  "truth_emotion_expression_score_1to5": "<integer: 1..5>",
  "high_info_elements_present_count": "<integer: 0..2>",
  "low_info_omissions_all_absent": "<boolean>",
  "decisive_atom_disclosed": "<boolean>",
  "new_causal_facts_count": "<integer: 0..20>",
  "new_factual_details_count": "<integer: 0..20>",
  "new_factual_details_evidence": [
    {
      "span": "<string: exact substring from puzzle>",
      "category": "<string: one of TIME_OR_FREQUENCY|LOCATION_OR_SCALE|ACTOR_OR_RELATION|ACTION_OR_REACTION|OBJECT_OR_EQUIPMENT|PSYCHOLOGICAL_STATE|DOMAIN_OR_OCCUPATION|OTHER_FACT>",
      "reason": "<string>"
    }
  ],
  "unauthorized_time_hint": "<boolean>",
  "unauthorized_domain_hint": "<boolean>",
  "emotion_causal_leak": "<boolean>",
  "emotion_leak_note": "<string: non-empty only if emotion_causal_leak is true>",
  "logical_fairness_pass": "<boolean>",
  "fairness_issue_note": "<string: non-empty only if logical_fairness_pass is false>"
}
```
