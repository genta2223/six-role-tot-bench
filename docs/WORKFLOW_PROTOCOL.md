# WORKFLOW PROTOCOL — 案A（全7群客観＋盲検4群）並行評価・統計・監査プロトコル（Commit 5）

本ドキュメントは、`six-role-tot-bench` における **案A（全7群客観評価 420回答 ＋ 盲検4群 240回答）** の実験実行、計算予算・実コスト分離監査、独立秘密シード匿名化、完全ブラインド並行評価（Neon・ChatGPT・独立人間評価者）、アンブラインド前ロック、および統計・Pareto 前線集計の手順を定義する。

## 1. 案A 7群設計と「守り50%・攻め50%」の指示配分定義

### 1.1 2層評価集合と比較階層
実験メタデータ詳細は `docs/PROMPT_DESIGN_NOTES.md` に集約し、`prompts/*.md` にはモデル投入用の純粋なプロンプト本文のみを置く。特に `G3` と `G5` は `prompts/templates/g3_g5_shared_template.md` および `src/prompt_builder.py` から同一テンプレート生成し、役割・人格スロット以外の差分を 0 に固定する。

- **客観評価集合（Primary / 全7群）**: `["G0_direct", "G0_cot", "G1", "G2", "G3", "G4", "G5"]`（12問 × 7群 × 5反復 ＝ **420回答**）
- **盲検主観評価集合（Secondary / 4群）**: `["G2", "G3", "G4", "G5"]`（12問 × 4群 × 5反復 ＝ **240回答 × 3評価者**）
- **未評価ベースラインの補完禁止**: `G0_direct`・`G0_cot`・`G1` の Secondary 100点スコアは `null`（未評価）として明示分離し、推測補完を禁止する。
- **比較階層**:
  - **主要比較（Primary Comparison）**: `G3 - G2`
  - **メカニズム比較（Mechanism Comparison）**: `G3 - G5`（および解釈条件 `G5 - G2`：点推定が正でも 95% CI が 0 を跨ぐ場合はチェックリスト効果の確定を避け、Pilot では方向性確認に限定）
  - **アブレーション比較（Ablation Comparison）**: `G3 - G4`
  - **探索的 ROI 副次比較（Exploratory ROI Secondary）**: `G3 - G0_direct`, `G3 - G0_cot`, `G3 - G1`（客観正答率・OPT・Pareto 前線）

### 1.2 「守り50%・攻め50%」の指示配分定義（Instructed Allocation, G3 / G5 共通）
Turn 1〜Turn 3 の内部検討（`internal_deliberation_tokens`）では、以下の2軸におおむね各50%相当を割り当てる **指示配分（Instructed Allocation: 50% / 50%）** をプロンプト上で指定する（実測トークン配分を別途計測していない段階では、これを実測比率ではなく指示配分として厳密に区別する）。

1. **守り（Defense, 約50%）**: 厳密検証、反証チェック、前提点検、境界値・エッジケース確認、一次データ・数値照合、および正常問題（`is_clean_control == true`）における誤反証・過剰懐疑の回避。
2. **攻め（Offense, 約50%）**: 非自明な仮説生成、第一原理・構造統合、独立した別解探索、異分野視点の導入、および未見データへの一般化予測。

## 2. 計算予算規約（Token-Budget-Matched ＆ 分離監査）

1. **必須記録フィールド（全7群共通・`src/token_budget_checker.py`）**
   - トークン・呼出・実コスト・時間ログ：`input_tokens`, `history_reinjection_tokens`, `output_tokens`, `reasoning_tokens`（観測不可環境では `null` のみ許容し、推測補完を禁止）, `internal_deliberation_tokens`, `final_answer_tokens`, `api_calls`, **`estimated_cost_usd`（実課金費用）**, **`elapsed_sec`（処理時間）**
   - 固定条件メタデータ：`model_id`, `reasoning_config`, `temperature`, `tool_config`（全7群で完全一致を強制。短文強制・予算消化強制は禁止）
2. **予算一致4群（`G2`〜`G5`）の厳格監査 vs `Unmatched Efficiency Baselines`（`G0_direct`, `G0_cot`, `G1`）**
   - 厳格な `api_calls` 完全一致強制および全トークン項目 5% 以内一致監査は **`G2`〜`G5` 間のみ** に適用する。
   - `G0_direct`・`G0_cot`・`G1` は **`Unmatched Efficiency Baselines`** として、トークン内訳整合性（`internal + final <= output`, `history <= input`）・固定条件メタデータ一致・実コスト/時間記録のみを検証し、5% 一致強制・API 呼出一致強制の対象外とする。
3. **選択的再生成の禁止（No Cherry-Picking / No Selective Regeneration）**
   - 予算超過・ドリフトを起こした試行を破棄して再生成することを**禁止**する。全試行のログ・回答・違反フラグを欠損なく保存し、主解析および事前ロックした除外条件による感度分析の両方を報告する。
4. **主張スコープの厳格自動判定**
   - `api_calls` 完全一致＋全トークン項目 5% 以内＋全群で `reasoning_tokens` 非 null を満たした場合のみ **`Compute-Matched-Eligible`** とする。ただし `Compute-Matched-Eligible` はトークン数・呼出回数ベースの計算量同等性の必要条件として扱い、実 FLOPs 一致までは主張しない。
   - `reasoning_tokens` が観測不可（全群 `null`）かつその他全項目が PASS の場合は **`Token-Budget-Matched-Only`** に限定する。1項目でも違反があれば自動的に **`BUDGET_AUDIT_FAILED`** へ格下げする。

## 3. パイロット規模と統計設計

- **推奨パイロット規模（案A）**:
  - **客観評価（Primary）**: 4カテゴリ × 3問 ＝ **12問 × 7群（`G0_direct`〜`G5`）× 5独立反復 ＝ 420回答**。
  - **盲検100点評価（Secondary）**: 12問 × **4群（`G2`〜`G5`）× 5独立反復 ＝ 240回答 × 3評価者**。
- **外部未見課題比率**: 12問中 **半数以上（6問以上）** を外部作問者による未見課題（`author_source == "external_unseen"`）とする。
- **正常問題（Clean Control）の混入**: 反証不要な真命題・正常データ（`is_clean_control == true`）を各カテゴリに必ず混入し、過剰懐疑バイアスを検知する。
- **集計単位とブートストラップ CI**:
  - 反復（5回）を独立課題としてサンプルサイズを水増ししてはならない。
  - まず各課題内で反復平均を算出し、**課題内平均差（Task-level mean difference）**、**勝敗同率（Win/Loss/Tie）**、および **95% 課題単位ブートストラップ信頼区間（Task-level Cluster Bootstrap CI）** を算出する。
- **パイロットの位置づけ**: 12問パイロットの目的は **分散推定・実行可能性確認・盲検性検証** に限定し、12問の結果のみをもって手法の一般的優越性を確定してはならない。

## 4. 完全匿名化・並行ブラインド評価・アンブラインド前ロック

```text
[実験実行（G1〜G5 × 12問 × 5反復 = 300回答）]
   │ 1. 全試行を保存（選択的再生成禁止）
   │    token_budget_checker.py で内部検討長・最終回答長を分離監査（閾値 5%）
   ▼
[完全匿名化（src/anonymizer.py）]
   │ 2. 期待群集合 {G1, G2, G3, G4, G5} の完全一致を強制
   │    見出し前テキストを含む意味保存整形＋Leakage Detector（0語強制）
   │    (task_id, replication_id) ごとに独立した秘密シードで CAND_1〜CAND_5 へシャッフル
   │    評価用パケットのみコミット固定（Full Commit SHA 確定）
   ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  同一 Commit SHA の一次ファイルのみを参照する完全ブラインド並行評価（新規コンテキスト）  │
│                                                                              │
│  [評価者 A: Neon（6人ToT）]   [評価者 B: ChatGPT（独立）]   [評価者 C: 独立人間評価者] │
│   ・匿名化済み回答のみを新規コンテキストで提示                                      │
│   ・提出時に原得点の SHA-256 ハッシュを固定（突合後の原得点改変禁止）                 │
│   ・併せて所属群推定試験（Blinding Integrity Guess Test）を実施                   │
└──────────────────────────────────────────────────────────────────────────────┘
   │ 3. ブラインド状態で評価者間一致度を算出（ICC(2,1) / ICC(3,1) / Kendall's W / Kendall's tau / MAE / Pearson r）
   │    評価者ごとの傾向差（例: Neon 固有バイアス）を定量比較
   │ 4. 客観正答率（Primary Outcome）と統計処理パラメータ・除外判定フラグを
   │    pre_unblind_lock.json としてコミット固定（アンブラインド前ロック）
   ▼
[最終アンブラインド＆統計集計（src/scoring_aggregator.py）]
   │ 5. pre_unblind_lock.json の存在・ハッシュ検証が通った場合のみ鍵付き対応表を解除
   │ 6. Primary（客観正答率）と Secondary（5軸100点）を分離して
   │    G3-G2 / G3-G5 / G3-G4 の課題内平均差・Win/Loss/Tie・95% Cluster Bootstrap CI を出力
   │ 7. manifest_audit.py で AST assert==0 / .tex,.pdf==0 / SHA-256 100%一致を検証
```

### 4.1 評価独立性と原得点固定規約
1. **新規コンテキスト隔離**: Neon および ChatGPT による採点時は、生成時の会話履歴を一切引き継がず、確定 Commit SHA の匿名化済み回答と `docs/EVALUATION_RUBRIC.md` のみを**新規コンテキスト**へ投入する。
2. **必須3評価者セット（`human`, `neon`, `chatgpt`）の強制**: 自動評価パネル間の同質性バイアス（例：Neon 6人ToT による自己選好バイアス）を定量検出するため、**独立人間評価者（Independent Human Rater）**を含む3評価者全員の揃いを `scoring_aggregator.py` で強制する。1名でも欠落すればアンブラインドおよび最終集計を拒否する。
3. **提出時原得点ハッシュ固定 ＆ パケットハッシュ照合**: 各評価者は採点提出時に `raw_scores_sha256` と対象 `packet_sha256` を必須提出する。未提出・不一致・改竄がある場合は即座に拒否する。
4. **所属群推定試験の実施順序（採点固定後に限定・4群チャンスレベル 25%）**: 採点中の誘導・確認バイアスを防ぐため、**所属群推定（Blinding Integrity Guess Test: `G2`〜`G5` 4群の強制選択）は必ず原得点提出および `raw_scores_sha256` 固定が完了した後に実施**する。未提出の場合はアンブラインドを拒否し、集計時は Wilson 95% 信頼区間を算出してチャンスレベル 25%（1/4）を有意に上回る場合または点推定 40% 超で `BLINDING_LEAK_WARNING` を発出する。
5. **アンブラインド前ロック（`pre_unblind_lock.json`）・2層直積集合固定・上書き禁止・ロック差替え防止**: 群ラベル解除（`unblind_results`）およびスイート集計を実行する前に、統計パラメータ・2層評価群集合（`expected_objective_groups` 7群 / `expected_blinded_groups` 4群）・`expected_task_ids`・`expected_replication_ids`・除外対象（`excluded_task_ids` / `excluded_units` / `exclusion_flags`）を `pre_unblind_lock.json` に確定・署名する。呼出側引数によるロック群集合の上書きは禁止し、全ユニットの `pre_unblind_lock_sha256` / `target_commit_sha` 刻印一致および両層の直積集合完全一致を検証したうえで集計する。
