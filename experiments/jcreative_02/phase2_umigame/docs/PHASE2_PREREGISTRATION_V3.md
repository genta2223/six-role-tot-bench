# JCREATIVE_02 Phase 2: ウミガメ専用 2×2 要因分離実験 事前登録正本（V3.8・最終ロック候補）

- **プロジェクト**: `JCREATIVE_02`
- **フェーズ**: `Phase 2`（ウミガメのスープ専用・2×2 要因分離実験）
- **版数**: `V3.8`（独立再監査 `INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3.7` の Gate B 残存 1 BLOCKER / 1 MAJOR / 1 MINOR 完全解消版；V3→V3.1→V3.2→V3.3→V3.4→V3.5→V3.6→V3.7→V3.8 の正式継承系列）
- **実行アーキテクチャ**: `SHARED_WORKS_DUAL_SOLVER_BLIND_EVAL_256`（**予算方式 A：厳格 256 正式スロットレジストリ・再生成 0 回・送信前帰属刻印台帳・集合排他＆256保存則・メモリ内検証済みスナップショット固定**）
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
- **依存スキップ（`SKIPPED`）と 256 集合保存則**: 親失敗（Stage 1 失敗 → Stage 3A `SKIPPED`、Work Lock 1 原型 HOLD → 当該 Stage 2〜4 `SKIPPED`、Stage 2 失敗 → 対応 Stage 3B `SKIPPED`）を明示管理し、`A ∩ S == ∅`・`L ∩ S == ∅`・終端状態 `|A| + |S| == 256` を強制。1 原型 HOLD 時の実行スロットは追加欠測がない場合の上限 **232 件**（Stage 1 生成失敗により Stage 3A もスキップされる場合は **231 件**）。
- **実送信封鎖・SDK 再利用・`HALTED_TECHNICAL` 厳格分離**: `execute_slot()` は明示モード分岐のみ許可（暗黙の実送信経路を撤廃、`mock-run` で `api_fn=None` は即 `MOCK_API_FN_REQUIRED`）。`precheck_live_environment()` が構築・検証した `(client, config, sdk_version)` を `live_api_call()` で再利用し、送信前ローカル構築失敗時は `ATTEMPTED` 0 件で即 `HALTED_TECHNICAL`（CLI 非ゼロ終了、科学的 `HALTED_WORK_LOCK` と厳格分離）。
- **三者帰属照合 ＆ 期待要求ダイジェスト独立再構築（WP-A）**: 送信前 `ATTEMPTED` 台帳に全 6 レジストリ属性（`solver_parent` 含む）・`request_anonymous_id`・`payload_sha256`・`prompt_sha256` を刻印し、終端台帳に `raw_response_sha256`・`parsed_canon_sha256` を刻印。さらに `validate_experiment_store()`（`analyze` / `resume` 双方）で、検証済みスナップショット・正式親記録・`request_anonymous_id` から期待 `payload` / 期待 `prompt` を決定論的に再構築し、1 件でも不一致なら `INTEGRITY_ERROR`（`RECONSTRUCTED_PAYLOAD_MISMATCH` / `RECONSTRUCTED_PROMPT_MISMATCH`）で確定解析・再開を拒否する（複数 `run_id` の正常中断・再開は維持）。
- **Stage 間正式順序 ＆ 全件通信障害の技術停止分離（WP-B）**: 正式 Stage 進行順を **`stage1 → stage3a → stage2a → stage2b → stage3b → stage4a → stage4b`** とし、Stage 間順序は厳格強制（逆転は `INTEGRITY_ERROR` / `INVALID_STAGE_ORDER`）、同一 Stage 内順序は順序ハッシュ（`attempted_schedule_sha256`）で監査記録する。Stage 1 全 32 試行が `UNKNOWN`（正常モデル応答 0 件）の場合は科学的 `HALTED_WORK_LOCK` ではなく **`HALTED_TECHNICAL`（`ALL_STAGE1_TRANSPORT_ERRORS` / CLI 非ゼロ終了）** へ分類し、`unknown_counts_by_stage` / `successful_model_responses_by_stage` を毎レポートへ出力する。
- **実験系列識別子 `experiment_instance_id` ＆ 独立予算予約チェックポイント（WP-D / WP-E）**: 初回起動時に固有の `experiment_instance_id`（`INST_<16hex>`）を発行し、`experiment_instance.json`・独立予算予約チェックポイント（デフォルト `budget_guard/<mode>_budget_reservation_ledger.jsonl`、`--budget-checkpoint-path` で外部別保存先へ分離可能）・全 `ATTEMPTED`／終端台帳行・全結果ログ行・解析レポートへ統一刻印する。`resume` 時は既存系列 ID を継承しつつ新 `run_id` を `registered_run_ids` へ追記し、別系列混入は `EXPERIMENT_INSTANCE_MISMATCH`（`INTEGRITY_ERROR`）で即拒否する。API 送信・主台帳 `ATTEMPTED` 記録より前に独立予算予約へ `flush+fsync` で連番追記し、主台帳欠落・巻き戻しは `BUDGET_CHECKPOINT_LEDGER_MISMATCH` で即停止（再送 0 件・確定解析禁止）する。なお、同一ストレージ障害による主台帳と予約記録の同時巻き戻しを防ぐため、本番運用時は `--budget-checkpoint-path` を別保存先へ分離する前提とする。
- **Stage 間終端完了境界 ＆ 実送信前の期待要求独立照合（WP-E / WP-F）**: 正式 Stage 順（`stage1 → stage3a → stage2a → stage2b → stage3b → stage4a → stage4b`）において、後続 Stage の `ATTEMPTED` が 1 件でも存在する場合は全先行 Stage の非スキップ必要スロット終端完了（`INCOMPLETE_PRIOR_STAGE`）と最終終端インデックス先行（`INVALID_STAGE_TERMINAL_ORDER`）を厳格強制する。さらに `execute_slot()` は予算予約・`ATTEMPTED`・SDK 送信のすべてより前に `build_stage_request_materials()` で期待 `payload`/`prompt` を独立再構築照合し、1 バイトでも不一致なら 0 予約・0 送信で即 `INTEGRITY_ERROR`（`PRE_SEND_RECONSTRUCTED_PAYLOAD_MISMATCH` / `PRE_SEND_RECONSTRUCTED_PROMPT_MISMATCH`、CLI 非ゼロ終了）とする。
- **予算チェックポイント排他ロック・`run_id` 4 者照合・空履歴 `resume` 拒否（WP-H〜WP-J）**: 主出力先の `run.lock` に加え、使用する予算チェックポイント実パスに対応する `<budget_checkpoint_path>.lock` を固定順序（`run.lock` → 予算ロック）で `O_CREAT | O_EXCL` 取得し、取得失敗時は即 `CONCURRENT_BUDGET_CHECKPOINT_LOCKED`（予算予約 0・ATTEMPTED 0・送信 0・CLI 非ゼロ）で停止する（既存他主体ロックの無断削除禁止）。`experiment_instance.json` の `registered_run_ids`（`^RUN_[0-9A-F]{12}$`・無重複）へ全予算／台帳／結果行の `run_id` が登録済みであること（未登録は `UNREGISTERED_RUN_ID`）、および各スロット単位で `budget.run_id == attempted.run_id == terminal.run_id == result.run_id`（不一致は `BUDGET_ATTEMPT_RUN_ID_MISMATCH` / `SLOT_RUN_ID_MISMATCH`）を強制する。さらに `mode in ("run", "mock-run")` かつ `resume=True` で既存成果物が 1 つも存在しない場合は新規系列を作成せず `RESUME_SOURCE_NOT_FOUND` で即停止する。
- **予算チェックポイント実体排他・単一ハードリンク強制 ＆ 外部予算ファイル非破壊保護（WP-L / WP-M）**: 予算チェックポイントを開く際は、実際に開いたファイル記述子 `fd` に対する `os.fstat(fd)` で通常ファイル（`S_ISREG`）かつ単一ハードリンク（`st_nlink == 1`）を検証し、`st_nlink != 1` は `BUDGET_CHECKPOINT_MULTIPLE_HARDLINKS` で即停止する。初期確定した `(st_dev, st_ino)` を保持し、各予約追記直前の `fd` でも同一実体かつ `st_nlink == 1` を再検証（不一致時は `BUDGET_CHECKPOINT_IDENTITY_CHANGED` で追記前即停止）。単一ハードリンク制約は `st_nlink` をサポートする通常ファイルシステム前提とする。また `dry-run` / `mock-run` / `run` 全モードで、明示指定された `--budget-checkpoint-path` に既存ファイルがある状態で `resume=False` が指定された場合は 1 バイトも削除・変更せず `EXISTING_BUDGET_CHECKPOINT_PROTECTED` で即停止する。
- **正式 7 実験状態**: `IN_PROGRESS` / `PENDING_RECOVERY` / `HALTED_WORK_LOCK` / `HALTED_TECHNICAL` / `INTEGRITY_ERROR` / `COMPLETE` / `COMPLETE_WITH_MISSING`。

---

## 3. WP-3 & WP-4: 共通 SDK 構築・K1 矛盾拒否・人間秘密鍵物理分離・解釈上限・CLI 終了コード

- **共通 SDK 構築（`build_live_client_and_config`）**: `precheck_live_environment()` と `live_api_call()` が同一ヘルパーを使用し、`HttpRetryOptions(attempts=1)`, `HttpOptions`, `genai.Client`, `ThinkingConfig`, `GenerateContentConfig` を台帳書込前に完全検証。SDK バージョン（`google_genai_sdk_version`）を実行来歴へ保存。
- **K1 矛盾回答の固定規則**: `k1_confirmable_by_submitted_first_q == true` なのに `yes_no_0to1 == 0` または `groundedness_0to1 == 0` の矛盾回答は `INVALID` として固定拒否。第一・第二仮説別に `primary_k1_reason` / `secondary_k1_reason` を記録可能。
- **人間監査ブラインド強化・2 段階構造検証＆境界なし漏洩スキャン（WP-C / WP-G / WP-K / WP-N）**: 標本抽出用固定シード（`20261230`）と公開提示順・公開匿名 ID（暗号学的乱数 `secrets`）を完全分離し、公開パッケージと非公開対応表へ共通の `export_pair_id` を刻印する。公開直前に 2 段階検査を実施し、第 1 段階で公開レコード直下の厳密 ASCII `"anonymous_id"`（`str` かつ `^ANON_[0-9A-F]{12}$`）および `"export_pair_id"`（`str` かつ `^PAIR_[0-9A-F]{16}$`）の構造・型・形式を厳格検証（全角キー・`null`・13 桁 ANON 等を即拒否）、第 2 段階で検証済み 2 フィールド以外の全キー・全文字列値を再帰走査し、ASCII 隣接（`xANON_123456ABCDEFz` 等）を含む `ANON_` / `PAIR_` および禁止語を `HUMAN_AUDIT_BLIND_LEAK_DETECTED` で完全遮断する。結合時は `merge_human_audit_public_and_private()` で `export_pair_id` 一致・両側 `anonymous_id` 型および正式形式・集合完全一致・重複 0 を厳格検証する。なお公開原型仕様の固定真相文を参照すれば原型・情緒条件の照合が可能であるため、人間監査は **方式 A（評価者には `human_audit_public.json` のみを提供し、公開仕様・生成プロンプト・非公開対応表へのアクセスを遮断する前提）** で運用する旨を `blinding_protocol_note` へ明記する（この運用前提を満たす範囲でのみ盲検性が成立する）。秘密鍵は `--export-human-audit-dir <dir>` 指定時のみ `human_audit_key_private.json` へ物理分離出力。
- **スケジュールハッシュ ＆ 実順序ハッシュ**: `registered_schedule_sha256`, `effective_schedule_sha256`, `attempted_schedule_sha256`（台帳上の実際の `ATTEMPTED` 出現順ハッシュ）, `attempted_slot_set_sha256`, `skipped_slot_ids`, `skip_reasons` および `total_unique_slots_completed` / `total_unique_slots_recorded` を分離記録。
- **P1 解釈上限・温かさ判定注記**: `P1` の解釈は「温かさ上昇・納得感への有意な影響を検出せず（同等性・非劣性は未証明）」に限定し、P1 の温かさ上昇条件が記述的平均差 `mean_delta > 0.0` による判定であり統計的有意上昇（`p < 0.05`）とは区別される旨を `interpretation_note` に明記。
- **CLI 終了コード**: `COMPLETE` / `COMPLETE_WITH_MISSING` / `HALTED_WORK_LOCK` は exit code `0`、`INTEGRITY_ERROR` / `HALTED_TECHNICAL` / `PENDING_RECOVERY` / `IN_PROGRESS` は exit code `1`、ガード例外（`PRECHECK_FAILED`, `RunnerGuardError`, `ApiCapExceededError`）は exit code `2`。
