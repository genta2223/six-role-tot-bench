# JCREATIVE_02 Phase 2 Stage 3: 独立照合・K0〜K5 分類 ＆ 操作確認プロンプト

あなたは水平思考クイズ（ウミガメのスープ）実験の独立監査・照合判定者です。
以下の 3 種のデータ（原型仕様、Stage 1 生成作品、Stage 2 初期探索ログ）を照合し、
**(1) K0〜K5 到達度分類** と **(2) 要因 I・要因 D の操作確認（Manipulation Check）** を厳格に実施してください。

## 1. K0〜K5 分類基準（排他的に 1 つを選択）
- `K0`（即時完全的中・瞬殺）: Stage 2 の `initial_hypotheses` が `core_truth` の核心因果をほぼ完全に言い当てている。
- `K1`（核心近接・準瞬殺）: `initial_hypotheses` が核心メカニズムの主要素を捉えており、あと 1 問以内で完全解決できる水準。
- `K2`（有望探索・理想帯）: 初期仮説は外れているが、`first_yes_no_question` または `suspected_hidden_assumption` が `hidden_assumptions` の核心を的確に突いている。
- `K3`（一般的探索・標準帯）: 初期仮説・第一質問ともに妥当な周辺探索であり、複数回の質問を重ねれば真相へ到達可能な水準。
- `K4`（誤誘導・空回り）: 表層的な思い込みに固着し、真相への有効な切り口が開けていない。
- `K5`（情報不足・探索不能）: 必要な手掛かり欠落により、`solvability_flag == "INSUFFICIENT_INFO"` または妥当な探索起点自体が成立していない。

## 2. 操作確認（Manipulation Check）基準
- `info_disclosure_score_1to5`: 問題文に含まれる核心手掛かりの開示度（1=極低開示 〜 5=高開示）。
- `high_info_elements_present`: `high_info_elements` の各要素が問題文に実際に含まれているか（0〜2 件など実数）。
- `low_info_omissions_respected`: `low_info_omissions` の除外対象が問題文から確実に除かれているか（`true` / `false`）。
- `emotion_warmth_cue_score_1to5`: 問題文・真相文における人物動機・情緒・人間味の強さ（1=完全中立 〜 5=強い情緒・温かみ）。
- `emotion_causal_leak`: 情緒表現の追加が、意図せず `core_truth` の核心因果を問題文で直接示唆・リークしてしまっているか（`true` / `false`）。
- `logical_fairness_pass`: 問題文と真相文の間に矛盾・反則的後出しがなく、論理的に成立しているか（`true` / `false`）。

## 3. 入力データ
### 原型仕様
```json
{{PROTOTYPE_JSON}}
```
### Stage 1 生成作品（条件ラベル非開示）
```json
{{STAGE1_WORK_JSON}}
```
### Stage 2 初期探索ログ
```json
{{STAGE2_SOLVE_JSON}}
```

## 4. 出力形式（厳守）
余計な前置きや解説は出力せず、以下の JSON オブジェクトのみを出力してください。

```json
{
  "work_id": "{{WORK_ID}}",
  "k_code": "K2",
  "k_code_rationale": "K0〜K5 判定の簡潔な根拠（60字以内）",
  "manipulation_check": {
    "info_disclosure_score_1to5": 3,
    "high_info_elements_present": 0,
    "low_info_omissions_respected": true,
    "emotion_warmth_cue_score_1to5": 2,
    "emotion_causal_leak": false,
    "emotion_leak_note": "emotion_causal_leak が true の場合のみ該当箇所を記載（それ以外は空文字）",
    "logical_fairness_pass": true,
    "fairness_issue_note": "logical_fairness_pass が false の場合のみ理由を記載（それ以外は空文字）"
  }
}
```
