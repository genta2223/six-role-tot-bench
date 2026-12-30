# JCREATIVE_02 Phase 2: ウミガメ専用 2×2 要因分離実験 事前登録正本（V3.3・最終ロック候補）

- **プロジェクト**: `JCREATIVE_02`
- **フェーズ**: `Phase 2`（ウミガメのスープ専用・2×2 要因分離実験）
- **版数**: `V3.3`（独立再監査 `INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3.2` の全 7 BLOCKER / 8 MAJOR / 5 MINOR 完全解消版；V3→V3.1→V3.2→V3.3 の正式継承系列）
- **実行アーキテクチャ**: `SHARED_WORKS_DUAL_SOLVER_BLIND_EVAL_256`（**予算方式 A：厳格 256 正式スロットレジストリ・再生成 0 回・送信前永続台帳状態機械・メモリ内検証済みスナップショット固定**）
- **隔離ポリシー**: Phase 3（人間評価・クラウド評価）のブラインド保護のため、Phase 3 関連ファイル・封印キー・スプレッドシートには一切アクセスしない。

---

## 1. WP-1: 256 正式スロットレジストリ・スナップショット固定・未知 Stage 拒否

- **本番 `analyze` の外部期待 Bundle SHA 必須化**: `mode="analyze"`（本番対象）でも `--expected-bundle-sha256` を必須とし、`load_verified_snapshot()` で検証済みメモリ内スナップショットのみを使用する（ローカル未検証ファイル再読込の完全廃止）。
- **256 正式スロットレジストリ**: 承認済み 8 原型 × 4 条件 × 7 ステージ（`stage1`, `stage3a`, `stage2a`, `stage2b`, `stage3b`［2 解き手＝64枠］, `stage4a`, `stage4b`）から 256 スロットを決定論的に構築し、全結果行・全台帳行の `stage`, `work_key`, `prototype_id`, `condition_id`, `model_requested`, `solver_parent` および評価用 `anonymous_id` 形式・一意性を完全照合する。
- **未知 Stage 無条件拒否**: `validate_stage_response()` は正式 7 Stage のみ受理し、保存済み応答の再検証時はレコード文字列ではなく正式スロットレジストリ由来の Stage を使用する。主評価 D の原型差は `[-4.0, +4.0]` 範囲を最終検証する。

---

## 2. WP-2: 台帳状態機械・双方向 1 対 1 整合・依存 `SKIPPED`・7 状態管理

- **台帳全行メタデータ ＆ 遷移検証**: `attempt_ledger.jsonl` 全行で `bundle_sha256`, `execution_mode`, `is_mock`, `runtime_config_sha256`, `registered_schedule_sha256`, `stage`, 登録済み `slot_id` を検証。`ATTEMPTED` なしの終端行、重複 `ATTEMPTED`／終端行、台帳と結果ログのステータス不一致、正式集合（`COMPLETED | INVALID | UNKNOWN`）以外のステータスは即 `INTEGRITY_ERROR`。
- **未終端試行（`ATTEMPTED` のみ）**: 1 件でも残る場合は `PENDING_RECOVERY` とし `confirmatory_analysis_executed = false` を強制。
- **依存スキップ（`SKIPPED`）**: 親失敗（Stage 1 失敗 → Stage 3A `SKIPPED`、Work Lock 1 原型 HOLD → 当該 Stage 2〜4 `SKIPPED`、Stage 2 失敗 → 対応 Stage 3B `SKIPPED`）を明示管理し、API 試行数には算入しない。
- **正式 7 実験状態**: `IN_PROGRESS` / `PENDING_RECOVERY` / `HALTED_WORK_LOCK` / `HALTED_TECHNICAL` / `INTEGRITY_ERROR` / `COMPLETE` / `COMPLETE_WITH_MISSING`。

---

## 3. WP-3 & WP-4: 共通 SDK 構築・K1 矛盾拒否・人間秘密鍵物理分離・解釈上限・CLI 終了コード

- **共通 SDK 構築（`build_live_client_and_config`）**: `precheck_live_environment()` と `live_api_call()` が同一ヘルパーを使用し、`HttpRetryOptions(attempts=1)`, `HttpOptions`, `genai.Client`, `ThinkingConfig`, `GenerateContentConfig` を台帳書込前に完全検証。SDK バージョン（`google_genai_sdk_version`）を実行来歴へ保存。
- **K1 矛盾回答の固定規則**: `k1_confirmable_by_submitted_first_q == true` なのに `yes_no_0to1 == 0` または `groundedness_0to1 == 0` の矛盾回答は `INVALID` として固定拒否。第一・第二仮説別に `primary_k1_reason` / `secondary_k1_reason` を記録可能。
- **人間監査秘密鍵の物理分離**: `analyze_logs()` 通常レポートおよび標準出力から `human_spot_audit_private_key` を完全除外。専用オプション `--export-human-audit-dir <dir>` 指定時のみ `human_audit_public.json` と `human_audit_key_private.json` を別ファイルへ分離書き出しする。技術的欠測の解き手回答は `[TECHNICAL_MISSING: <status>]` と明示。
- **スケジュールハッシュ 3 分離**: `registered_schedule_sha256`, `effective_schedule_sha256`, `attempted_schedule_sha256`, `skipped_slot_ids`, `skip_reasons` および `total_unique_slots_completed` / `total_unique_slots_recorded` を分離記録。
- **P1 解釈上限**: `P1` の解釈は「温かさ上昇・納得感への有意な影響を検出せず（同等性・非劣性は未証明）」に限定。
- **CLI 終了コード**: `COMPLETE` / `COMPLETE_WITH_MISSING` / `HALTED_WORK_LOCK` は exit code `0`、`INTEGRITY_ERROR` / `HALTED_TECHNICAL` / `PENDING_RECOVERY` / `IN_PROGRESS` は exit code `1`、ガード例外（`PRECHECK_FAILED`, `RunnerGuardError`, `ApiCapExceededError`）は exit code `2`。
