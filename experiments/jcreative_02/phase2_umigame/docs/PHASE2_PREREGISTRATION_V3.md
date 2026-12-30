# JCREATIVE_02 Phase 2: ウミガメ専用 2×2 要因分離実験 事前登録正本（V3.2・最終ロック候補）

- **プロジェクト**: `JCREATIVE_02`
- **フェーズ**: `Phase 2`（ウミガメのスープ専用・2×2 要因分離実験）
- **版数**: `V3.2`（独立再監査 `INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3.1` の全 10 BLOCKER / 10 MAJOR / 残存 MINOR 完全解消版）
- **実行アーキテクチャ**: `SHARED_WORKS_DUAL_SOLVER_BLIND_EVAL_256`（**予算方式 A：厳格 256 API 上限・再生成 0 回・送信前永続試行台帳制・メモリ内検証済みスナップショット固定**）
- **隔離ポリシー**: Phase 3（人間評価・クラウド評価）のブラインド保護のため、Phase 3 関連ファイル・封印キー・スプレッドシートには一切アクセスしない。

---

## 1. 実験デザインと D-B 厳密定義

独立 8 原型（`P2_U01`〜`P2_U08`、4 類型 × 各 2 原型）に対し、情報開示量（Factor I: `I_HIGH` / `I_LOW`）と情緒表現（Factor D: `D_OFF` / `D_ON`）の 2×2 要因分離（計 32 作品）を実施する。

- 全 4 条件で事実・行為者・目的・因果構造・人物関係・真相文命題一覧を 100% 固定（D-B 厳守）。
- `shared_truth_d_off`（`C00`=`C10`）と `shared_truth_d_on`（`C01`=`C11`）の文字数差は全 8 原型で `±6` 文字以内（正負混在）、「穏やか」出現回数 `<= 2/8`（実測 `0/8`）。
- 文字数計算規則：Unicode コードポイント長（Python `len()`）、前後空白除去（`.strip()`）、改行 LF 正規化（`\n`）後に計測。

---

## 2. 予算方式 A・共通ストア検証・スナップショット固定・環境事前検査

| 実行順 | Stage | 役割 | モデル | API 数（n=8） | API 数（n=7 時） |
|---:|---|---|---|---:|---:|
| 1 | Stage 1 | 32 作品制御改稿（再生成 0 回） | `gemini-3.5-flash` | 32 | 32 |
| 2 | Stage 3A | Work Lock ゲート用盲検事実記録 | `gemini-4-helium` | 32 | 32 |
| — | **Work Lock** | **32 セル直積検証＋初回 32＆HOLD 除外後有効母集団での操作確認** | Python | 0 | 0 |
| 3 | Stage 2A | 正解非開示・初期探索（主系解き手） | `gemini-3.5-flash` | 32 | 28 |
| 4 | Stage 2B | 正解非開示・初期探索（検証系解き手） | `gemini-4-helium` | 32 | 28 |
| 5 | Stage 3B | 盲検原子的中・質問品質採点（`boundary_rules` 全件転送） | `gemini-4-helium` | 64 | 56 |
| 6 | Stage 4A | 真相開示後 U0 品質評価（独立盲検・情緒言及ゼロ） | `gemini-4-helium` | 32 | 28 |
| 7 | Stage 4B | 情緒・温かさ U2 評価（独立盲検・U0 結果遮断） | `gemini-4-helium` | 32 | 28 |
| | **合計** | **厳格上限 `MAX_API_CALLS = 256`（送信前永続台帳で強制）** | | **256** | **232** |

### V3.2 実行保全・整合性規則
1. **共通ストア検証 `validate_experiment_store()`**: 本番 `run --resume`・本番 `analyze`・最終レポート生成の 3 箇所すべてから同一関数を呼び出し、(a) 結果ログと `attempt_ledger.jsonl` の双方向整合（台帳欠落・未登録スロット・重複 `ATTEMPTED`・総試行 > 256 は即停止）、(b) 全レコードの来歴・重複 `slot_id` 検証（模擬混入・別 Bundle・別設定・後勝ち上書き禁止）、(c) 保存済み `COMPLETED` レコードの `parsed` 全 Stage スキーマ再検証および `raw_response == parsed` 一致検証（不一致は `INTEGRITY_ERROR`）、(d) 完了状態機械分類（`IN_PROGRESS` / `HALTED_WORK_LOCK` / `HALTED_TECHNICAL` / `COMPLETE_WITH_MISSING` / `COMPLETE` / `INTEGRITY_ERROR`；未試行残存時は `INTERIM_ONLY` かつ `confirmatory_analysis_executed = false`）を強制する。
2. **ロック先取得＆スナップショット固定**: 必ず `run.lock` 取得後に既存ログ・台帳を再検査（TOCTOU 防止）。本番開始時に外部期待 Bundle SHA-256 で検証した **メモリ内バイト列スナップショット** を全 Stage で固定使用し、検証後のディスク再読込を廃止する。
3. **試験用 `api_fn` の本番隔離**: `mode="run"` への `api_fn` 注入は即拒否（`MOCK_API_FORBIDDEN_IN_PRODUCTION_RUN`）。注入テストは専用 `mode="mock-run"`（`mock_run/` 保存、`is_mock=true`, `response_origin="INJECTED_TEST_API"`）へ完全隔離。
4. **環境事前検査・`finish_reason` 受理規則・全 7 ステージスケジュール・来歴 ID**:
   - 台帳書込前に API キー・SDK インポート・設定生成・出力先書込可能性を検査（不備なら `PRECHECK_FAILED`、送信 0・台帳 0）。
   - `finish_reason` は列挙文字列表現を正規化し、`STOP` は受理、`MAX_TOKENS` は JSON 解析および全厳密スキーマ検証を通過した場合のみ受理（`max_tokens_accepted_count` を別計上）、`SAFETY` / `RECITATION` / `OTHER` / `UNKNOWN` は `INVALID` として固定拒否。
   - `schedule_sha256` は `stage3b` を含む全 7 ステージの正式スロット集合から算出。
   - Git 非参照環境でも `UNKNOWN_COMMIT` のみで続行せず、`distribution_id` または検証済み `bundle_sha256` を必須来歴識別子（`provenance_id`）として記録。

---

## 3. Work Lock・K1 原子整合性・P1 悪化分離・人間監査対応表

- **Work Lock 32 セル直積検証＆有効母集団操作確認**: 8 原型 × 4 条件＝32 セルの完全性・無重複を検証し、初回 32 作品の D_ON リーク率（分母 16）検査に加え、HOLD 原型除外後の有効母集団（28 または 32 作品）でも `HIGH > LOW` および `D_ON > D_OFF` を再検証。未達なら `P7_OPERATION_FAILED` で即時停止。
- **K1 確認対象原子の機械整合性検証**: K1 認定は (1) 提出済み `first_yes_no_question` が `yes_no==1` かつ `groundedness==1` かつ `k1_confirmable_by_submitted_first_q==true`、(2) `target_atom_id` が当該原型の `decisive_atom_ids` に含まれる文字列、(3) 当該仮説でその原子が未的中（`false`）かつ未的中の決定的原子がちょうど 1 個、(4) `k1_reason` が非空文字列、をすべて満たす場合のみ許可。不整合時は `INVALID`。
- **P1 悪化誤認定の防止と運用推奨の分離**: `d_aha_sig_positive` と `d_aha_sig_negative` を分離し、納得感が有意悪化した場合は `P1` を絶対に成立させず `D_ADVERSE_AHA_EFFECT` を記録する。科学的パターン（`scientific_pattern`）と運用採用判定（`operational_recommendation`）を分離し、`withdraw_low_due_to_absolute_k5 == true` なら P4 成立時でも `WITHDRAW_LOW` を優先する。
- **自己申告情報不足率の有効分母**: Stage 2 の技術的欠測を除外した有効 Stage 2 回答数を分母として明示計算。
- **人間スポット監査の固定 ID＆非公開対応表**: 抽出作品ごとに決定論的固定匿名 ID を 1 度だけ発行し、非公開対応表（`human_audit_key_private.json`）と人間提示用匿名パッケージ（問題・真相・匿名化解き手回答・採点原子・境界規則）を分離出力する。
