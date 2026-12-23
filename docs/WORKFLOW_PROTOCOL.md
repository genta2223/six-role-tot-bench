# WORKFLOW PROTOCOL — 案A（全7群客観420回答＋盲検4群240回答・720評価記録）プロトコル（Commit 6）

本ドキュメントは、`six-role-tot-bench`（固定プロファイル `PLAN_A_PILOT_V1`）における二段階ロック、3層作問・非公開コミットメント、全7群実験実行、計算予算・実コスト監査、盲検4群匿名化、並行評価、Claude 抜き打ち敵対的監査、および統計・Pareto 前線集計の手順を定義する。

## 1. 案A 7群設計（`PLAN_A_PILOT_V1`）と「守り50%・攻め50%」指示配分

### 1.1 2層評価集合と比較階層
実験メタデータ詳細は `docs/PROMPT_DESIGN_NOTES.md` に集約し、`prompts/*.md` には純粋なプロンプト本文のみを置く。`G3` と `G5` は `prompts/templates/g3_g5_shared_template.md` および `src/prompt_builder.py` から同一テンプレート生成し、役割・人格スロット以外の差分を 0 に固定する。

- **客観評価集合（Primary / 全7群）**: `["G0_direct", "G0_cot", "G1", "G2", "G3", "G4", "G5"]`（12問 × 7群 × 5反復 ＝ **420回答**）
  - 論文化時の正式名称：`G0_direct: Format-Controlled Direct Prompting`、`G0_cot: Format-Controlled CoT Prompting`（統一出力フォーマット制約付きであり、自由チャットへの過度な一般化を禁止する）。
- **盲検主観評価集合（Secondary / 4群）**: `["G2", "G3", "G4", "G5"]`（12問 × 4群 × 5反復 ＝ **240回答 × 3評価者 ＝ 720評価記録**）
- **非盲検3群の補完禁止**: `G0_direct`・`G0_cot`・`G1` は `secondary_consensus_total`, `secondary_by_rater`, `axis_consensus`, `source_candidate_id` すべて `null`、かつ `blinded_subjective_evaluated == false` を強制し、補完を禁止する。
- **比較階層**:
  - **主要比較（Primary）**: `G3 - G2`
  - **メカニズム比較（Mechanism）**: `G3 - G5`（同等性マージン検証）および `G5 - G2`（点推定が正でも 95% CI が 0 を跨ぐ場合はチェックリスト効果の確定を避け、Pilot では方向性確認に限定）
  - **アブレーション比較（Ablation）**: `G3 - G4`
  - **探索的 ROI 副次比較（Exploratory ROI Secondary）**: `G3 - G0_direct`, `G3 - G0_cot`, `G3 - G1`（課題均等重み OPT および費用・トークン・時間ごとの 3 本の 2D Pareto 前線）

### 1.2 「守り50%・攻め50%」の指示配分定義（Instructed Allocation, G3 / G5 共通）
Turn 1〜Turn 3 の内部検討（`internal_deliberation_tokens`）では、以下を各50%相当とする **指示配分（Instructed Allocation: 50% / 50%）** をプロンプト上で指定する（実測トークン配分とは厳密に区別する）。
1. **守り（Defense, 指示配分 約50%）**: 厳密検証、反証チェック、前提点検、境界値確認、一次データ照合、および正常問題での誤反証・過剰懐疑回避。
2. **攻め（Offense, 指示配分 約50%）**: 非自明な仮説生成、第一原理・構造統合、独立した別解探索、異分野視点導入、未見データへの一般化予測。

## 2. 3層作問・非公開コミットメント・二段階ロック（C1-A / C1-B）

1. **3層作問と交差配置（`src/task_validator.py`）**:
   - `author_source` は `["external", "chatgpt", "neon"]` の3区分とし、12問中 **`external == 6`, `chatgpt == 3`, `neon == 3`** を強制する。
   - 全課題で `previously_used_in_project: false`、`model_training_exposure: "unknown"`、`source_family_id`、`selection_rank`、`is_clean_control` を必須化する。
   - 交差配置：全4カテゴリ各3問・各カテゴリ正常問題1問・全3出題元で正常問題比率 1/3（外部2・ChatGPT 1・Neon 1）・ChatGPT/Neon は各3カテゴリ分散・外部問題は全4カテゴリに存在。
   - 外部6問は `external_sampling_history`（プール凍結ハッシュ `frozen_pool_sha256`・抽出シード・不適格理由コード・補欠順位）を機械記録する。
2. **非公開隔離コミットメント（`src/sealed_commitment.py`）**:
   - 方式 `SHA256_DOMAIN_NONCE_RAW_BYTES`：`commitment = SHA256(domain_separator || length_prefixed_artifact_id || nonce_32bytes || original_file_bytes)`。
   - 公開マニフェスト（`preregistered_sealed_hashes.json`）には不透明 ID（`A0001` 等）とコミットメントハッシュのみを記載し、ファイル名・出題元・正常フラグは非公開マニフェストへ隔離保管して実験後に `verify_reveal()` で照合する。
3. **二段階ロック分離**:
   - **Stage 1（実験前）`preregistration_lock.json`**: 統計方針・プロファイル `PLAN_A_PILOT_V1`・公開コミットメントハッシュを固定。
   - **Stage 2（実験後・アンブラインド前）`pre_unblind_lock.json`**: `preregistration_lock_sha256` の必須参照・整合照合のうえで除外判定（`excluded_task_ids` / `excluded_units`）を固定。アンブラインド後のロック差替えおよび呼出側引数による群集合上書きは禁止する。

## 3. 計算予算・論理ターン・課金会計規約（C5-FIX-01 / 03 / 04）

1. **必須記録フィールド（全7群・420記録共通）**:
   - `input_tokens`, `history_reinjection_tokens`, `output_tokens`, `reasoning_tokens`（観測不可時は `null` のみ許容・課金ゼロと断定しない）, `internal_deliberation_tokens`, `final_answer_tokens`, `total_billed_tokens`（欠損時の `output_tokens` への自動フォールバック禁止）, `logical_turns`, `network_retry_count`, `api_calls`, `estimated_cost_usd`（推定費用）, `invoice_reconciled`（実請求額照合フラグ）, `elapsed_sec`, `billing_token_accounting_mode`（`reasoning_included_in_output` vs `reasoning_billed_separately`）。
   - 固定条件メタデータ：`model_id`, `reasoning_config`, `temperature`, `tool_config`, `billing_token_accounting_mode`（全7群完全一致）。
2. **論理ターン数と再試行規約**:
   - `G0_direct`, `G0_cot`, `G1` は `logical_turns == 1`、`G2`〜`G5` は `logical_turns == 4`、かつ全群で `api_calls == logical_turns + network_retry_count` を強制する。
   - 通信障害による自動再試行のみ `network_retry_count` へ計上し、**成功回答閲覧後の再試行・選択的再生成を禁止**する。
3. **監査区分と主張スコープ**:
   - 厳格 5% 監査および `api_calls` 一致強制は **`G2`〜`G5` 間のみ**。`G0_direct`・`G0_cot`・`G1` は `Unmatched Efficiency Baselines` として内訳整合性・論理ターン・固定条件メタデータのみ検証する。
   - `Compute-Matched-Eligible` はトークン・呼出回数ベースの計算量同等性の必要条件であり、実 FLOPs 一致までは主張しない。

## 4. 案A 完全パイプライン（420回答生成 → 240回答匿名化 → 720評価記録）

```text
[Stage 1: preregistration_lock.json & preregistered_sealed_hashes.json コミット固定]
   ▼
[全7群 実験実行（12問 × 7群 × 5反復 ＝ 420回答生成）]
   │ 1. 全420回答・資源ログを保存（選択的再生成禁止）
   │    token_budget_checker.py（PLAN_A_PILOT_V1 / 既定 require_unmatched_baselines=True）で
   │    60ユニット・420記録・G2..G5 5%一致・論理ターンを監査
   ▼
[盲検4群 匿名化（src/anonymizer.py / G2..G5 → 240回答を CAND_1〜CAND_4 へ置換）]
   │ 2. フェンスドコードブロックを改行正規化前に非衝突退避 → 整形完了後に 1 バイト Verbatim 復元
   │    (task_id, replication_id) 独立秘密シードで CAND_1〜CAND_4 へシャッフル
   │    Leakage Detector で 0 語確認（リーク停止時も原回答は破棄・再生成せず盲検例外記録）
   │    ※評価者提示パケット内容：匿名回答＋問題文＋入力データ＋仕様（正解・隠しテスト・出題元・群ラベルは非提示）
   ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│  同一 Commit SHA の一次ファイルのみを参照する完全ブラインド並行評価（新規コンテキスト）    │
│  対象：240回答（60パケット × 4候補）× 必須3評価者 ＝ 720評価記録                      │
│  [評価者 A: Neon]      [評価者 B: ChatGPT]      [評価者 C: 独立人間評価者]            │
│   ・提出時に原得点 raw_scores_sha256 と packet_sha256 を固定（改変禁止）              │
│   ・原得点固定「後」に所属群推定試験（G2〜G5 強制選択：チャンス 25%）を提出             │
└───────────────────────────────────────────────────────────────────────────────────┘
   │ 3. 評価者間一致度（ICC(2,1)/ICC(3,1)/Kendall's W/Kendall's tau-b/MAE/Pearson r）監査
   │ 4. Stage 2: pre_unblind_lock.json（preregistration_lock_sha256 参照＋除外判定）固定
   ▼
[最終アンブラインド＆統計・Pareto 集計（src/scoring_aggregator.py）]
   │ 5. 必須3評価者・ハッシュ照合・二段階ロック検証・720評価記録照合・420客観直積集合検証
   │ 6. 正式盲検性検証：パケット内置換検定（10,000回以上・G3単独識別率＆片側p値）＋Wilson 95% CI
   │ 7. 課題均等重み ROI/OPT・丸め前 2D Pareto 前線（費用・トークン・時間）・Cluster Bootstrap 95% CI 出力
   │ 8. manifest_audit.py（AST assert==0 / .tex,.pdf==0 / LF統一 SHA-256 100%一致）検証
```

## 5. Claude 抜き打ち敵対的監査官（Spot-Check Auditor）規約と介入境界（C1-C）

- **役割と上限**: 独立監査官 `claude` による抜き打ち監査を **最大5回（推奨4回）** 実施し、すべての記録は `schemas/claude_spot_audit_schema.json` に従う **`record_mode: "audit_only"`** として隔離保存する。
  1. 事前登録前の採点器・パイプライン監査（推奨 2 回）
  2. 回答固定後のリーク抜き打ち監査（8 パケット＝32 回答、推奨 1 回）
  3. 原得点固定後の乖離監査（評価者間の総得点差 **15 点以上** または単一軸差 **8 点以上** の抽出、推奨 1 回）
- **介入境界（厳守）**:
  - **事前登録ロック前のみ** 課題・採点器・コードの修正が可能。
  - **実行開始後は凍結維持**とし、発見事項は事後監査注記として記録するのみ。
  - **Claude の判断による勝者変更・スコア改変を禁止**し、`claude` / `audit_only` スコアが主集計（`human`, `neon`, `chatgpt`）へ混入した場合は `AuditOnlyContaminationError` で即座に拒否する。
