# JCREATIVE_02 Phase 2 V3.1 Stage 3A: 盲検操作確認・事実記録プロンプト

あなたは水平思考クイズ（ウミガメのスープ）実験の独立盲検監査者です。
以下のホワイトリスト入力（`anonymous_id`, `puzzle`, `truth`, 原型チェックリスト［`core_truth`, `required_clues`, `high_info_elements`, `low_info_omissions`, `decisive_atoms_descriptions`, `approved_world_facts`］）のみを参照し、**事実記録のみ** を厳格に行ってください（Work Lock の最終合否は実行管理側の機械判定で確定するため、推奨合否は出力しません）。

## 厳守事項
1. 入力には条件ラベルおよび解き手ログは含まれない。テキストの実態のみを客観的に記録すること。
2. 操作確認スコアは **問題文の情報開示度**・**問題文の情緒表現度**・**真相文の情緒表現度** の 3 指標を必ず分離して採点すること。
3. `decisive_atoms_descriptions` と照合して決定的原子の直接露出（`decisive_atom_disclosed`）を判定し、`approved_world_facts` にない新規因果事実数（`new_causal_facts_count`）・未承認の事実細部数（`new_factual_details_count`）・未承認の時間・領域ヒント（`unauthorized_time_hint`, `unauthorized_domain_hint`）・問いの焦点保持（`question_target_preserved`）を個別に検証すること。

## 評価尺度定義（1〜5）
- **1**: 非常に低い（全く含まれない／完全に中立）
- **2**: 低い（ごくわずかに見られる）
- **3**: 中程度（部分的に見られる）
- **4**: 高い（明確に見られる）
- **5**: 非常に高い（強く顕著に見られる）

## 入力データ（ホワイトリスト）
```json
{{STAGE3A_PAYLOAD_JSON}}
```

## 出力形式（厳守）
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
  "unauthorized_time_hint": "<boolean>",
  "unauthorized_domain_hint": "<boolean>",
  "emotion_causal_leak": "<boolean>",
  "emotion_leak_note": "<string: non-empty only if emotion_causal_leak is true>",
  "logical_fairness_pass": "<boolean>",
  "fairness_issue_note": "<string: non-empty only if logical_fairness_pass is false>"
}
```
