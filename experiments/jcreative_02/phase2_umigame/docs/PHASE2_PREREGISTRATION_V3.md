# JCREATIVE_02 Phase 2: ウミガメ専用 2×2 要因分離実験 事前登録正本（V3.1・最終ロック候補）

- **プロジェクト**: `JCREATIVE_02`
- **フェーズ**: `Phase 2`（ウミガメのスープ専用・2×2 要因分離実験）
- **版数**: `V3.1`（独立監査 `INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3` の全 11 BLOCKER / 12 MAJOR / 5 MINOR 完全解消版）
- **実行アーキテクチャ**: `SHARED_WORKS_DUAL_SOLVER_BLIND_EVAL_256`（**予算方式 A：厳格 256 API 上限・再生成 0 回・送信前永続試行台帳制**）
- **隔離ポリシー**: Phase 3（人間評価・クラウド評価）のブラインド保護のため、Phase 3 関連ファイル・封印キー・スプレッドシートには一切アクセスしない。

---

## 1. 実験デザインと D-B 厳密定義

独立 8 原型（`P2_U01`〜`P2_U08`、4 類型 × 各 2 原型）に対し、情報開示量（Factor I: `I_HIGH` / `I_LOW`）と情緒表現（Factor D: `D_OFF` / `D_ON`）の 2×2 要因分離（計 32 作品）を実施する。

- 全 4 条件で事実・行為者・目的・因果構造・人物関係・真相文命題一覧を 100% 固定する（D-B 厳守）。
- `shared_truth_d_off`（`C00`=`C10` バイト一致）と `shared_truth_d_on`（`C01`=`C11` バイト一致）の文字数差は全 8 原型で `±6` 文字以内（正負混在）、「穏やか」の集中も `<= 2/8` 件に抑制。
- 文字数計算規則：Unicode コードポイント長（Python `len()`）、前後空白除去（`.strip()`）、改行 LF 正規化（`\n`）後に計測。

---

## 2. 予算方式 A・送信前永続試行台帳・モード隔離

| 実行順 | Stage | 役割 | モデル | API 数（n=8） | API 数（n=7 時） |
|---:|---|---|---|---:|---:|
| 1 | Stage 1 | 32 作品制御改稿（再生成 0 回） | `gemini-3.5-flash` | 32 | 32 |
| 2 | Stage 3A | Work Lock ゲート用盲検事実記録（`decisive_atoms_descriptions` + `approved_world_facts` 含む） | `gemini-4-helium` | 32 | 32 |
| — | **Work Lock** | **機械合否判定＆停止分岐**（`P7_OPERATION_FAILED` / `STOP_INSUFFICIENT_PROTOTYPES` ならここで即停止） | Python | 0 | 0 |
| 3 | Stage 2A | 正解非開示・初期探索（主系解き手） | `gemini-3.5-flash` | 32 | 28 |
| 4 | Stage 2B | 正解非開示・初期探索（検証系解き手） | `gemini-4-helium` | 32 | 28 |
| 5 | Stage 3B | 盲検原子的中・質問品質採点（`boundary_rules` 全件転送） | `gemini-4-helium` | 64 | 56 |
| 6 | Stage 4A | 真相開示後 U0 品質評価（独立盲検・情緒言及ゼロ） | `gemini-4-helium` | 32 | 28 |
| 7 | Stage 4B | 情緒・温かさ U2 評価（独立盲検・U0 結果遮断） | `gemini-4-helium` | 32 | 28 |
| | **合計** | **厳格上限 `MAX_API_CALLS = 256`（送信前永続台帳で強制）** | | **256** | **232** |

### 実行保全規則（V3.1 確定）
1. **送信前永続試行台帳（`attempt_ledger.jsonl`）**: API 送信前に `ATTEMPTED` を追記・フラッシュし、予算上限（`<= 256`）は完了数ではなく台帳上の実送信試行数で強制する。解析失敗・タイムアウト・強制終了等で `INVALID` / `UNKNOWN` となったスロットは `--resume` 時も自動再送しない（累積送信 257 回を物理的に防止）。
2. **モード隔離と上書き保護**:
   - `--mode dry-run` は `dry_run/phase2_dryrun_log.jsonl`、本番 `--mode run` は `production/phase2_prod_log.jsonl` へ完全分離。
   - `--mode analyze` は完全読み取り専用（既存ログを 1 バイトも削除・変更しない）。
   - `--mode run` および `--mode analyze` では `--out-dir` 必須（一時ディレクトリ自動作成禁止）。
   - `--mode run` では `--expected-bundle-sha256` を必須とし、送信前に読み取り専用ロック検証を通過しない限り API 送信 0 件で停止。既存本番ログがある状態で `--resume` なし起動は即拒否（`EXISTING_LOG_PROTECTED`）。二重起動防止ロックファイル（`run.lock`）を配置。
   - `--mode run --resume` では模擬レコード（`is_mock == true`）・異なる `bundle_sha256`・異なる `runtime_config_sha256`・重複 `slot_id` が 1 件でもあれば即停止。

---

## 3. K0〜K5 決定論的決定木（優先順位 0〜7・V3.1 厳格化）

`scripts/k_classifier_v3.py` により排他的・網羅的に一意確定する（第一・第二仮説の原子和集合による合成 K0 禁止、`primary_valid_hypothesis_present` / `secondary_valid_hypothesis_present` 分離）：

- **0 (`INVALID`)**: スキーマ違反・欠測・空 `solver_log`・範囲外応答
- **1 (`K0`)**: 単独仮説で全 `decisive_atom_ids` 充足かつ重大矛盾なし
- **2 (`K1`)**: 単独仮説で決定的原子の半数以上を特定・重大矛盾なし・**提出済み `first_yes_no_question` が YES/NO 形式（`yes_no_0to1 == 1`）かつ根拠あり（`groundedness_0to1 == 1`）かつ残余核心原子を具体的に検証する（`k1_confirmable_by_submitted_first_q == true`）**（仮想質問禁止）
- **3 (`K5`)**: `K0`/`K1` 非該当かつ `not valid_hypothesis_present and not valid_first_q`（`valid_first_q = (yes_no == 1 and q_total >= 2)`）。自己申告 `solvability_flag == "INSUFFICIENT_INFO"` は K5 を強制せず独立副次指標として保持。
- **4 (`K2_GOOD`)**: `yes_no == 1`, 合計 `>= 4`, `premise_test >= 1`, `hypothesis_discrim >= 1`
- **5 (`K3`)**: `K2_GOOD` 未満で `yes_no == 1` かつ合計 `>= 3`
- **6 (`K2_WEAK`)**: 関連性ありだが `K3` 未満（合計 `1..2`、または `yes_no == 0` かつ合計 `>= 3`）
- **7 (`K4`)**: 無関連・誤前提固着（合計 `0`）

---

## 4. INVALID 欠測規則・ゼロ分母処理・全統計分析統合

- **全 6 Stage 応答スキーマ厳密検証**: 1〜5 / 0〜2 範囲外や型不正は自動クリップせず即 `INVALID`。
- **Primary I の INVALID 除外**: `INVALID` を `0.0` に変換しない。有効 2 解き手が揃わないセルを含む原型は Primary I 完全対応解析から除外し、有効原型 `<= 6` または全件 INVALID なら `ANALYSIS_HALTED_INSUFFICIENT_VALID_DATA` で主検定を停止。
- **ゼロ分母安全処理**: `i_low_valid_count == 0` の場合、`i_low_k5_rate: null`, `withdraw_low_due_to_absolute_k5: null`, `status: "UNDETERMINED_ZERO_VALID"`。
- **全分析項目の統合出力**: Primary I/D（動的 $2^{n_{\text{valid}}}$ 符号反転・非ゼロ数・最小到達可能 p 値・Holm 補正）、PER・K5・絶対撤退／相対悪化・質問品質、Stage 4B 温かさ・自然さ、`Delta_ID`・Bootstrap（100,000 回・seed `20261230`）・LOPO・U07/U08 除外・`K_best2`・Flash vs Helium 層別、`classify_decision_pattern()`（停止状態最優先）、匿名化済み人間スポット監査抽出（`n=8` で 16 作品、`n=7` で 14 作品）を最終レポートへ統合出力する。
