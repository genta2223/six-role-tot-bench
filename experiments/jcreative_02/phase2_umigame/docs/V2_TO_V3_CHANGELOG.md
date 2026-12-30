# JCREATIVE_02 Phase 2: V2 → V3 監査指摘全件対応表（Changelog）

対象監査報告：`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V2`（11 BLOCKER / 14 MAJOR / 8 MINOR）

## BLOCKER（V2-B-01〜V2-B-11）

| ID | 指摘概要 | V3 解消内容 | 該当ファイル |
|---|---|---|---|
| `V2-B-01` | `P2_U06` D_ON 真相文に新規採用理由（「丁寧な仕上がり・気持ちよく」）混入 | 共通 6 事実を OFF/ON で完全一致させ、新規採用理由を削除 | `specs/prototypes_8_v3.json` |
| `V2-B-02` | `P2_U07` 「流し台へ運んだだけで10秒後に」の矛盾・時間限定 | 「流し台で短時間のうちに傷つけずに外した」へ修正し 10 秒限定を削除 | `specs/prototypes_8_v3.json` |
| `V2-B-03` | `P2_U07` HIGH が決定的原子 A1（お湯・冷水）を直接開示 | 「外側と内側で異なる準備をしてから持ち上げた」の間接描写へ変更 | `specs/prototypes_8_v3.json` |
| `V2-B-04` | サニタイザの `\b` 依存による日本語隣接条件 ID・複合 ID・原型 ID の見逃し | `\b` 依存を廃止し、日本語隣接 `C00..C11`・複合条件 ID・`P2_U01..U08` を全検知 | `scripts/payload_sanitizer_v3.py` |
| `V2-B-05` | サニタイザの `str()`/`bool()` 暗黙変換による不正型通過 | `isinstance(v, str)` / `type(v) is bool` 厳密検証＋`PayloadSanitizationError` | `scripts/payload_sanitizer_v3.py` |
| `V2-B-06` | `solver_log` 欠損・空文字の `SOLVABLE` 暗黙補完 | 補完廃止。欠損・空文字・不正フラグを明示的に `INVALID` 分離 | `scripts/payload_sanitizer_v3.py`, `scripts/k_classifier_v3.py` |
| `V2-B-07` | Stage 3B の K0〜K5 判定境界の重複・曖昧性 | 排他的・網羅的 0〜7 優先順位決定木を固定し Python で決定論的計算 | `prompts/v3/eval_stage3b_k_classification.md`, `scripts/k_classifier_v3.py` |
| `V2-B-08` | Work Lock 合格判定の機械条件不足（`decisive_atom_disclosed` 等） | 機械判定条件を全明文化し `work_lock_gate_v3.py` で一意確定 | `prompts/v3/eval_stage3a_manipulation_check.md`, `scripts/work_lock_gate_v3.py` |
| `V2-B-09` | 再生成 2 回許容と 256 API 上限の予算矛盾 | 予算方式 A（厳格 256 API 上限・再生成 0 回）へ一本化＋ランナー上限ガード | `docs/PHASE2_PREREGISTRATION_V3.md`, `scripts/run_phase2_256.py` |
| `V2-B-10` | `n_valid=7` 時の符号反転回数（256 固定）と統計式未実装 | `2^n_valid` 動的全列挙＋Delta 式・Holm・Bootstrap・LOPO・P1〜P8 実装 | `scripts/stats_analyzer_v3.py` |
| `V2-B-11` | 撤退判定母集団（初回 vs 再生成後）の不整合 | 再生成 0 回により初回＝最終の単一母集団へ統一し撤退関数を実装 | `scripts/work_lock_gate_v3.py` |

## MAJOR（V2-M-01〜V2-M-14）

| ID | 指摘概要 | V3 解消内容 | 該当ファイル |
|---|---|---|---|
| `V2-M-01` | `P2_U01` 外観条件の配置・満足時点・代替解境界の曖昧性 | 外観条件を HIGH へ移動し満足時点統一、工作/展示固定の境界を明文化 | `specs/prototypes_8_v3.json`, `specs/core_atoms_v3.json` |
| `V2-M-02` | `P2_U06` 「遅刻して次号回し」の採点境界未固定 | `core_atoms_v3.json` の `non_hits` / `boundary_rules` に非該当として明示固定 | `specs/core_atoms_v3.json` |
| `V2-M-03` | `P2_U07`/`P2_U08` の既知物理・光学機構の扱い | `KNOWN_MECHANISM_NEW_SETTING` タグ付与＋除外感度分析を統計実装 | `specs/prototypes_8_v3.json`, `scripts/stats_analyzer_v3.py` |
| `V2-M-04` | 全 8 原型で D_ON 真相文が系統的に長い・新規反応混入 | 全 8 原型で命題完全一致・文字数差 `-3..+4`（正負混在）へ純粋化 | `specs/prototypes_8_v3.json` |
| `V2-M-05` | Phase 1 非重複証跡と `overlap_status` 5 値化 | `overlap_status` 5 値化＋`PHASE1_OVERLAP_COMPARISON_V3.md` 新設 | `specs/prototypes_8_v3.json`, `docs/PHASE1_OVERLAP_COMPARISON_V3.md` |
| `V2-M-06` | 匿名 ID の書式・Stage 別再発行・一意性検証不足 | `ANON_<12hex>` 固定書式検証・Stage 別再発行・一意性検証を実装 | `scripts/payload_sanitizer_v3.py` |
| `V2-M-07` | 第一・第二仮説の原子和集合による合成 K0 のリスク | 独立採点＋和集合 K0 禁止をプロンプトと `k_classifier_v3.py` に実装 | `prompts/v3/eval_stage3b_k_classification.md`, `scripts/k_classifier_v3.py` |
| `V2-M-08` | `P2_U02`/`U03`/`U04`/`U05` の細部リーク・D 純粋化 | U02「ようやく」削除、U03 事実登録・信頼関係削除、U04 照明一本化・舞台裏削除、U05 事前動機/反応削除 | `specs/prototypes_8_v3.json`, `specs/core_atoms_v3.json` |
| `V2-M-09` | 人間 16 作品スポット監査の抽出手順と kappa 不能時処理 | 決定論的層別抽出（seed `20261230`、2/原型・4/条件）＋kappa 不能時 `null` 明記 | `scripts/stats_analyzer_v3.py` |
| `V2-M-10` | Stage 3A 操作スコアの問題文／真相文混在 | `puzzle_info` / `puzzle_emotion` / `truth_emotion` の 3 指標へ完全分離 | `prompts/v3/eval_stage3a_manipulation_check.md` |
| `V2-M-11` | 主要 2 検定の Holm 補正・Bootstrap・LOPO の未実装 | `stats_analyzer_v3.py` に全数実装・単体検証 | `scripts/stats_analyzer_v3.py` |
| `V2-M-12` | 絶対 K5 撤退と相対悪化 P5 の混同 | `withdraw_low_due_to_absolute_k5` と `pattern_P5_relative_deterioration` を分離 | `scripts/work_lock_gate_v3.py`, `scripts/stats_analyzer_v3.py` |
| `V2-M-13` | P1〜P8 判定の競合時優先順位・`INCONCLUSIVE` 未定義 | 優先順位付き決定関数（P7→P8→P6→P3/P5→P2/P4/P1→`INCONCLUSIVE`）を実装 | `scripts/stats_analyzer_v3.py` |
| `V2-M-14` | 本番ランナーの再現性・再開・上限・インターリーブ未実装 | `run_phase2_256.py`（dry-run/run/analyze, resume, 256 上限, seed 20261230）実装 | `scripts/run_phase2_256.py` |

## MINOR（V2-m-01〜V2-m-08）

| ID | 指摘概要 | V3 解消内容 | 該当ファイル |
|---|---|---|---|
| `V2-m-01` | マニフェスト検証の `schema_version` / `file_count` / パス一意性検証 | `verify_phase2_lock_v3.py` で全件検証 | `scripts/verify_phase2_lock_v3.py` |
| `V2-m-02` | Stage 3A `high_info_elements_present_count` の範囲過大（`0..10`） | `0..2` へ厳密化 | `prompts/v3/eval_stage3a_manipulation_check.md` |
| `V2-m-03` | 生成プロンプトの `causal_links` 表記ゆれ | `world_state.causal_links` へ統一 | `prompts/v3/gen_C*.md` |
| `V2-m-04` | 文字数カウント定義の未明文化 | Unicode コードポイント・前後空白除去・LF 正規化を明記 | `prompts/v3/gen_C*.md`, `docs/PHASE2_PREREGISTRATION_V3.md` |
| `V2-m-05` | `core_atoms` の `decisive_atom_ids` と `is_decisive` 整合検査 | `verify_phase2_lock_v3.py` で完全一致検査 | `scripts/verify_phase2_lock_v3.py` |
| `V2-m-06` | 原型 ID・原子 ID の重複検査 | `verify_phase2_lock_v3.py` で重複禁止検査 | `scripts/verify_phase2_lock_v3.py` |
| `V2-m-07` | 読み取り専用検証時のファイル書き込みゼロ保証 | `--verify-manifest` は書き込み処理を持たない構造に分離 | `scripts/verify_phase2_lock_v3.py` |
| `V2-m-08` | Stage 3A プロンプトからの合否推奨（`work_lock_recommendation`）分離 | Stage 3A は事実記録のみ、合否は `work_lock_gate_v3.py` で機械確定 | `prompts/v3/eval_stage3a_manipulation_check.md`, `scripts/work_lock_gate_v3.py` |

---

# V3 → V3.1 最終監査指摘全件対応表（`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3`）

## BLOCKER（V3-B-01〜V3-B-11）

| ID | 指摘概要 | V3.1 解消内容 |
|---|---|---|
| `V3-B-01` | K5 が自己申告 `INSUFFICIENT_INFO` で強制される仕様不整合 | OR 強制を削除し `not valid_hypothesis_present and not valid_first_q` に限定、自己申告は副次指標へ分離 |
| `V3-B-02` | K1 が仮想質問を許容し曖昧 | 提出済み `first_yes_no_question`（`yes_no==1` かつ `groundedness==1` かつ `k1_confirmable_by_submitted_first_q==true`）に厳格限定＋対象原子・理由保存 |
| `V3-B-03` | Work Lock 停止判定後も Stage 2〜4 が続行される | Stage 1+3A 直後に `decision != PROCEED_TO_STAGE2` なら即停止（後続 API 0 件・`confirmatory_analysis_executed: false`） |
| `V3-B-04` | 送信前試行台帳がなく失敗・タイムアウト再送で 256 超過リスク | `attempt_ledger.jsonl` へ送信前 `ATTEMPTED` 永続追記・フラッシュ、台帳総試行 `<= 256` 厳格強制、INVALID/UNKNOWN 自動再送禁止 |
| `V3-B-05` | `--mode analyze` でログ削除リスク・既存本番ログ上書き保護不足 | `analyze` 完全読み取り専用化、`--mode run` 非 resume 既存ログ即拒否（`EXISTING_LOG_PROTECTED`） |
| `V3-B-06` | dry-run と本番ログの分離・起源メタデータ・resume 整合性検査不足 | `dry_run/` vs `production/` 分離、全レコードへ `execution_mode`/`is_mock`/`bundle_sha256` 等刻印、混入・不一致・重複 `slot_id` 即停止 |
| `V3-B-07` | `--mode run` / `analyze` で `--out-dir` 未指定時に一時フォルダ消滅 | `--mode run`・`analyze` は `--out-dir` 必須（一時フォルダは `dry-run` 専用） |
| `V3-B-08` | `--mode run` 前の外部期待 Bundle SHA-256 検証・二重起動ロック未強制 | `--expected-bundle-sha256` 必須＋実行前読み取り専用検証＋`run.lock` 排他ロック |
| `V3-B-09` | Primary I で `INVALID` を `0.0` 変換する欠測バイアス | `INVALID` 除外・完全対応 2 解き手原型のみ集計、有効原型 `<= 6` なら `ANALYSIS_HALTED_INSUFFICIENT_VALID_DATA` |
| `V3-B-10` | 全 6 Stage 応答スキーマ検証不足（範囲外自動変換リスク） | 全 6 Stage 厳密型・範囲・ID 一致検証（自動クリップ禁止、不正値は即 `INVALID`） |
| `V3-B-11` | 最終集計に事前登録全分析項目が未統合 | `stats_analyzer_v3.py`＋ランナー最終出力に全指標・Bootstrap・LOPO・U07/U08 除外・Solver 層別・P1〜P8・人間監査抽出を統合 |

## MAJOR（V3-M-01〜V3-M-12）＆ MINOR（V3-m-01〜V3-m-05）

- `V3-M-01`: `R-58` を V3.1 マニフェスト登録済み Python ファイル集合で自己完結化。
- `V3-M-02`: `shared_truth_d_on` の「穏やか」集中を 0/8（`<= 2/8`）へ自然分散（全 8 原型 OFF/ON 文字数差 ±6 以内・正負混在維持）。
- `V3-M-03` / `V3-M-04`: Stage 3B へ `boundary_rules`、Stage 3A へ `decisive_atoms_descriptions`・`approved_world_facts` をホワイトリスト転送。
- `V3-M-05`: `primary_valid_hypothesis_present` / `secondary_valid_hypothesis_present` を完全分離。
- `V3-M-06`: `n_valid == 7` 時に HOLD 原型 4 作品を後続除外（28 作品・総 232 枠）する方針を明記・実装。
- `V3-M-07` / `V3-M-11` / `V3-M-12`: `duplicate_slot_calls` を試行台帳から実測集計、重複 `slot_id` 拒否、生応答原文・解析失敗理由保存。
- `V3-M-08` / `V3-M-09`: `i_low_valid_count == 0` 時の `UNDETERMINED_ZERO_VALID` 安全返却、停止状態最優先の `classify_decision_pattern()`。
- `V3-M-10`: `PHASE1_OVERLAP_COMPARISON_V3.md` へ Phase 1 個別 12 ID・核心機構一覧を明記。
- `V3-m-01`〜`V3-m-05`: 識別子大文字小文字変種・接尾辞付き原型 ID 遮断、旧 ID 対応整理、V3.1 マニフェスト `phase2_v3_1_sha256.json` 封印。

---

# V3.1 → V3.2 再監査指摘全件対応表（`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3.1`）

## BLOCKER（V3.1-B-01〜V3.1-B-10）

| ID | 指摘概要 | V3.2 解消内容 |
|---|---|---|
| `V3.1-B-01` | K1 確認対象原子の整合性検証不足・`core_atoms_v3.json` 旧文言残存 | `k_classifier_v3.py`・`validate_stage_response` で `target_atom_id` が唯一の未的中決定的原子かつ `k1_reason` 非空を機械検証、不整合は `INVALID`。`core_atoms_v3.json` 同期完了 |
| `V3.1-B-02` | HOLD 除外後の有効母集団（n=7/28 作品）での操作確認未実施 | `work_lock_gate_v3.py` で初回 32 作品に加え HOLD 除外後有効母集団でも `HIGH>LOW` / `D_ON>D_OFF` を再検証し未達なら `P7_OPERATION_FAILED` |
| `V3.1-B-03` | `run.lock` 取得前に既存ログ検査を行う TOCTOU 競合リスク | `run.lock` 排他ロック取得後に既存ログ・台帳・識別情報を検証する順序へ再構成 |
| `V3.1-B-04` | 試行台帳と結果ログの双方向整合検証不足 | `validate_experiment_store()` で台帳欠落・未登録スロット・重複 `ATTEMPTED`・総試行 > 256 を即時停止 |
| `V3.1-B-05` | `analyze` での来歴・模擬混入・重複 `slot_id` 検証不足 | `validate_experiment_store()` を `run --resume`・`analyze`・最終レポート生成の 3 箇所から強制呼び出し |
| `V3.1-B-06` | 保存済み `COMPLETED` レコードの `parsed` 再検証・`raw_response` 一致検証不足 | 全 Stage スキーマ再検証および `json.loads(raw_response) == parsed` を強制、不一致は `INTEGRITY_ERROR` |
| `V3.1-B-07` | 未試行スロット残存時（例：224 件途中）でも確定報告が生成されるリスク | 実験状態を `IN_PROGRESS`〜`COMPLETE`/`INTEGRITY_ERROR` に機械分類し、未試行残存時は `INTERIM_ONLY`・`confirmatory_analysis_executed=false` 強制 |
| `V3.1-B-08` | Bundle 検証後のディスク再読込による TOCTOU リスク | `verify_phase2_lock_v3.load_verified_snapshot()` でメモリ内バイト列スナップショットを固定し全 Stage で使用 |
| `V3.1-B-09` | `mode="run"` へ試験用 `api_fn` 注入による本番来歴汚染リスク | `mode="run"` への `api_fn` 注入を `MOCK_API_FORBIDDEN_IN_PRODUCTION_RUN` で即拒否し、専用 `mode="mock-run"` へ隔離 |
| `V3.1-B-10` | 納得感の有意悪化時に `P1` 誤認定リスク | `d_aha_sig_positive` / `d_aha_sig_negative` を分離し、悪化時は `P1` 禁止・`D_ADVERSE_AHA_EFFECT` を独立記録 |

## MAJOR（V3.1-M-01〜M-10）＆ 残存 MINOR（V3-m-04）

- `V3.1-M-01`: `P2_U05` D_ON「笑顔で」削除、`P2_U08`「10秒で安堵し見つけられた」を「10秒で見つけほっとした」へ時系列修正。
- `V3.1-M-02`: 台帳書込前の環境事前検査（API キー・SDK・設定生成・出力先書込性）を実装し不備なら `PRECHECK_FAILED`（送信 0・台帳 0）。
- `V3.1-M-03`: `finish_reason` 正規化および受理規則（`STOP` 受理、`MAX_TOKENS` は有効スキーマ時のみ受理＋別計上、`SAFETY` 等は `INVALID`）を固定。
- `V3.1-M-04`: `scientific_pattern` と `operational_recommendation` を分離し、`withdraw_low_due_to_absolute_k5` 時は P4 成立でも `WITHDRAW_LOW` 優先。
- `V3.1-M-05`: 人間スポット監査の決定論的固定匿名 ID 発行と `human_audit_key_private.json`／匿名提示パッケージ分離関数を実装。
- `V3.1-M-06`: `schedule_sha256` に `stage3b` を含む全 7 ステージを含めるよう統一。
- `V3.1-M-07`: Git 非参照環境でも `provenance_id`（`distribution_id` または検証済み `bundle_sha256`）を必須記録。
- `V3.1-M-08`: 自己申告情報不足率の分母を「有効 Stage 2 回答数（技術欠測除外）」として明示計算。
- `V3.1-M-10`: `work_lock_gate_v3.py` で 32 セル直積（8 原型 × 4 条件・無重複）を厳密検証。
- `V3-m-04`: `prompts/v3/gen_C*.md` 全 4 本の `{{PROTOTYPE_JSON}}`・`{{SHARED_TRUTH_TEXT}}` 重複出現を各 1 回へ整理。

---

# V3.2 → V3.3 最終監査指摘全件対応表（`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3.2`）

## BLOCKER（V3.2-B-01〜V3.2-B-07）

| ID | 指摘概要 | V3.3 解消内容 |
|---|---|---|
| `V3.2-B-01` | 本番 `analyze` で `--expected-bundle-sha256` と検証済みスナップショットが未強制 | 本番 `analyze` で `--expected-bundle-sha256` を必須化し、`load_verified_snapshot()` 経由のメモリ内スナップショットのみを使用 |
| `V3.2-B-02` | `slot_id` と記録属性（`stage`, `work_key`, `prototype_id`, `condition_id`, `model_requested`, `anonymous_id`）の照合不足 | 256 正式スロットレジストリを再構築し、全結果・全台帳行の属性完全一致と評価用 `anonymous_id` 形式・一意性を強制 |
| `V3.2-B-03` | `validate_stage_response()` が未知 Stage を黙過・レコード側 `stage` を信頼 | 正式 7 Stage 列挙に限定して未知 Stage を無条件拒否、再検証はレジストリ由来 Stage を使用＋Primary D 差 `[-4.0,+4.0]` 検証 |
| `V3.2-B-04` | 台帳全行のメタデータ・遷移規則・結果ログとの双方向 1 対 1 整合不足 | 台帳全行メタデータ、ATTEMPTED→終端遷移、重複禁止、台帳⇔結果ステータス一致、正式結果ステータス集合を完全強制 |
| `V3.2-B-05` | 未終端試行（`ATTEMPTED` のみ）残存時に確定解析へ進むリスク | `attempted` と `terminal` を分離集計し、未終端残存時は `PENDING_RECOVERY`・`confirmatory_analysis_executed=false` を強制 |
| `V3.2-B-06` | Stage 1 失敗等の親失敗時に子スロットが未試行扱いになり永久 `IN_PROGRESS` 化 | 親失敗子スロットを明示 `SKIPPED`（API 試行数非算入）として管理し、正式 7 状態で終了可能性を保証 |
| `V3.2-B-07` | `precheck_live_environment()` と `live_api_call()` の SDK 構築経路乖離 | 共通ヘルパー `build_live_client_and_config()` で `HttpRetryOptions`/`HttpOptions`/`Client`/`ThinkingConfig`/`GenerateContentConfig` を台帳書込前に完全検証 |

## MAJOR（V3.2-M-01〜M-08）＆ MINOR（V3.2-m-01〜m-05）

- `V3.2-M-01`: `P2_U03` HIGH から情緒表現（「明るい表情で」）除去、`P2_U02` `d_emotion_seed` から対話行為誘発表現除去。
- `V3.2-M-02`: K1 矛盾回答（`k1_confirmable==true` なのに `yes_no==0` または `groundedness==0`）を `INVALID` 拒否へ固定、`primary_k1_reason` / `secondary_k1_reason` 分離。
- `V3.2-M-03` / `V3.2-M-08`: `analyze_logs()` 通常レポートおよび標準出力から `human_spot_audit_private_key` を完全除外（`--export-human-audit-dir` のみで分離出力）、欠測解き手回答は `[TECHNICAL_MISSING: <status>]` 明示。
- `V3.2-M-04`: `registered_schedule_sha256` / `effective_schedule_sha256` / `attempted_schedule_sha256` / `skipped_slot_ids` / `skip_reasons` 分離記録。
- `V3.2-M-05`: `google_genai_sdk_version` を来歴メタデータへ記録。
- `V3.2-M-06`: `P1` 解釈文言を「温かさ上昇・納得感への有意な影響を検出せず（同等性・非劣性は未証明）」へ限定。
- `V3.2-M-07`: CLI `main()` 終了コードを状態連動化（`0` / `1` / `2`）。
- `V3.2-m-01`〜`m-05`: `total_unique_slots_completed` / `total_unique_slots_recorded` 分離、V3.3 継承表記整理、R-106（Stage 3B 順序変更検証）・R-110（有効 63 件分母検証）補強、`phase2_v3_3_sha256.json` 封印。

---

# V3.3 → V3.4 最終監査指摘全件対応表（`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3.3`）

## BLOCKER（V3.3-B-01〜V3.3-B-04）

| ID | 指摘概要 | V3.4 解消内容 |
|---|---|---|
| `V3.3-B-01` | `execute_slot()` の暗黙 `else: live_api_call` による `mock-run`（`api_fn=None`）時の誤送信リスク | 明示モード分岐へ変更し、`mock-run`＋`api_fn=None` は `MOCK_API_FN_REQUIRED`、未知モードは `UNSUPPORTED_EXECUTION_MODE` で送信前即停止 |
| `V3.3-B-02` | 送信前 `ATTEMPTED` への要求帰属・終端応答ダイジェスト未刻印による応答／匿名 ID 一括交換すり抜け | 送信前 `ATTEMPTED` に全 6 レジストリ属性・`request_anonymous_id`・`payload_sha256`・`prompt_sha256`、終端台帳に `raw_response_sha256`・`parsed_canon_sha256` を刻印し三者照合を強制 |
| `V3.3-B-03` | `A ∩ S == ∅`・`L ∩ S == ∅`・終端 `|A|+|S|==256`・親子到達可能性・実行順序の未強制 | `validate_experiment_store()` で集合排他性・256 保存則・親未完了子の試行拒否・親終端前子試行拒否・Work Lock ゲート順序逆転拒否を完全強制 |
| `V3.3-B-04` | `precheck_live_environment()` 構築済み SDK の破棄と `live_api_call()` 側ローカル失敗の `UNKNOWN` 混同 | `(client, config, sdk_version)` を事前構築して `live_api_call()` で再利用、送信前ローカル構築失敗時は `ATTEMPTED` 0 件で即 `HALTED_TECHNICAL`（CLI 非ゼロ終了） |

## MAJOR（V3.3-M-01〜M-06）＆ MINOR（V3.3-m-01〜m-05）

- `V3.3-M-01`: 人間監査の公開提示順・公開匿名 ID を抽出シード（`20261230`）から独立した暗号学的乱数（`secrets`）へ分離。
- `V3.3-M-02`: `validate_human_audit_public_no_leaks()` で公開直前に全キー・全文字列値（自由記述含む）を再帰走査し漏洩時は `HUMAN_AUDIT_BLIND_LEAK_DETECTED` で停止。
- `V3.3-M-03`: `attempted_schedule_sha256` を台帳上の実際の `ATTEMPTED` 出現順ハッシュへ変更（集合ハッシュ `attempted_slot_set_sha256` と分離）、ステージ間順序逆転を `INTEGRITY_ERROR` で検知。
- `V3.3-M-04`: 結果行・台帳行の全 6 レジストリ属性（`solver_parent` 含む）を厳密照合。
- `V3.3-M-05`: ローカル SDK 構築失敗を科学的 `HALTED_WORK_LOCK` へ誤分類せず `HALTED_TECHNICAL`（CLI 非ゼロ）へ厳格分離。
- `V3.3-M-06`: P1 の温かさ上昇条件が記述的平均差 `mean_delta > 0.0`（統計的有意上昇とは別）であることを正本・ロック JSON・`interpretation_note` へ明記。
- `V3.3-m-01`〜`m-05`: 1 原型 HOLD 時 232 上限／231 件表記正確化、全スクリプト docstring の V3.4 継承同期、`PHASE1_OVERLAP_COMPARISON_V3.md` V3.4 継承注記、`R-106` 順序変更感度・`R-110` 非ゼロ分子比率（7/63 vs 7/64）補強、`phase2_v3_4_sha256.json` 封印。

---

# V3.4 → V3.5 最終監査指摘全件対応表（`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3.4`）

## BLOCKER（V3.4-B-01・唯一 BLOCKER）

| ID | 指摘概要 | V3.5 解消内容 |
|---|---|---|
| `V3.4-B-01` | 台帳・結果ログの `payload_sha256` / `prompt_sha256` の相互一致のみで、正式親作品・解き手回答からの独立再構築照合が未実施 | `build_stage_request_materials()` を導入し、`validate_experiment_store()`（`analyze`・`resume` 双方）で検証済みスナップショット・保存済み親記録・`request_anonymous_id` から期待 `payload`/`prompt` を決定論的に再構築照合。不一致は即 `INTEGRITY_ERROR`（`RECONSTRUCTED_PAYLOAD_MISMATCH` / `RECONSTRUCTED_PROMPT_MISMATCH`） |

## MAJOR（V3.4-M-01〜M-04）

- `V3.4-M-01`: 正式 Stage 順（`stage1 → stage3a → stage2a → stage2b → stage3b → stage4a → stage4b`）を正本・ロック JSON・`validate_experiment_store()` に固定し、Stage 間逆転を `INTEGRITY_ERROR`（`INVALID_STAGE_ORDER`）で拒否（同一 Stage 内順序は順序ハッシュ監査）。
- `V3.4-M-02`: `unknown_counts_by_stage` / `successful_model_responses_by_stage` を毎レポートへ追加。Stage 1 全 32 試行が `UNKNOWN`（正常応答 0 件）なら `HALTED_TECHNICAL`（`ALL_STAGE1_TRANSPORT_ERRORS` / CLI 非ゼロ終了）へ分離分類（再送 0 回維持）。
- `V3.4-M-03`: `validate_human_audit_public_no_leaks()` に NFKC 正規化＋ASCII 英数字境界 `(?<![A-Za-z0-9])...(?![A-Za-z0-9])` を導入し、日本語隣接識別子（「これはstage2aの回答です」等）および全辞書キー（`{"stage2a": "a"}` 等）を一貫検出して公開停止。
- `V3.4-M-04`: 固定真相文の外部照合可能性と方式 A（アクセス遮断前提）を正本・ロック JSON・`blinding_protocol_note` へ明記し、公開パッケージと非公開対応表に共通の独立ランダム `export_pair_id` を刻印。`phase2_v3_5_sha256.json` を封印。

---

# V3.5 → V3.6 最終監査指摘全件対応表（`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3.5`）

## BLOCKER（V3.5-B-01〜V3.5-B-02）

| ID | 指摘概要 | V3.6 解消内容 |
|---|---|---|
| `V3.5-B-01` | 同一 `bundle_sha256` で実行した別実験系列の記録混入を阻止する固有系列 ID が未導入 | 初回起動時に固有 `experiment_instance_id`（`INST_<16hex>`）を生成し、`experiment_instance.json`・独立予算予約・全 `ATTEMPTED`／終端台帳・全結果ログ・解析レポートへ刻印。1 件でも不一致なら `EXPERIMENT_INSTANCE_MISMATCH`（`INTEGRITY_ERROR`） |
| `V3.5-B-02` | 最終枠（例：256 枠目）の主台帳・結果同時削除による巻き戻し再送を単独で検知不可 | 独立した追記型予算予約チェックポイント（`budget_guard/...` / `--budget-checkpoint-path`）へ送信・`ATTEMPTED` 前に連番 `flush+fsync` 追記し、主台帳と双方向照合。欠落・巻き戻しは `BUDGET_CHECKPOINT_LEDGER_MISMATCH` で即停止（再送 0 件） |

## MAJOR（V3.5-M-01〜M-02）＆ MINOR（V3.5-m-01）

- `V3.5-M-01`: `execute_slot()` で予算予約・`ATTEMPTED`・SDK 送信のすべてより前に `build_stage_request_materials()` で期待 `payload`/`prompt` を独立再構築照合し、不一致なら 0 予約・0 送信で即 `INTEGRITY_ERROR`（`PRE_SEND_RECONSTRUCTED_*_MISMATCH`）。
- `V3.5-M-02`: Stage 間の厳格な終端完了境界（`INCOMPLETE_PRIOR_STAGE` / `INVALID_STAGE_TERMINAL_ORDER`）を `validate_experiment_store()` へ実装し、後続 Stage 存在下の先行 Stage 中間欠落を即 `INTEGRITY_ERROR`（再送 0 件）で停止。
- `V3.5-m-01`: `validate_human_audit_public_no_leaks()` に文脈別匿名 ID 検査（正式 ID フィールド以外の `ANON_[0-9A-F]{12}` / `PAIR_[0-9A-F]{16}` 遮断）を追加し、`merge_human_audit_public_and_private()` で `export_pair_id`・匿名 ID 集合一致・重複 0 を厳格検証。`phase2_v3_6_sha256.json` を封印。

---

# V3.6 → V3.7 最終監査指摘全件対応表（`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3.6`）

## BLOCKER（V3.6-B-01・唯一 BLOCKER）

| ID | 指摘概要 | V3.7 解消内容 |
|---|---|---|
| `V3.6-B-01` | 異なる出力ディレクトリから同一 `--budget-checkpoint-path` を共有並行起動すると `run.lock` が別パスになり排他が効かない | 予算チェックポイント実パスに対応する専用排他ロック（`<budget_checkpoint_path>.lock`）を固定順序（`run.lock` → 予算ロック）で `O_CREAT | O_EXCL` 取得。競合時は `CONCURRENT_BUDGET_CHECKPOINT_LOCKED` で即停止（予約 0・ATTEMPTED 0・送信 0・他主体ロック無断削除禁止） |

## MAJOR（V3.6-M-01〜M-02）＆ MINOR（V3.6-m-01）

- `V3.6-M-01`: `registered_run_ids` の形式（`^RUN_[0-9A-F]{12}$`）・無重複検証、全予算／台帳／結果行の `run_id` 登録済み強制（`UNREGISTERED_RUN_ID`）、およびスロット単位 4 者 `run_id` 一致（`BUDGET_ATTEMPT_RUN_ID_MISMATCH` / `SLOT_RUN_ID_MISMATCH`）を実装。
- `V3.6-M-02`: `mode in ("run", "mock-run")` かつ `resume=True` で既存成果物が 0 件の場合は新規系列を作成せず `RESUME_SOURCE_NOT_FOUND` で即停止。
- `V3.6-m-01`: 匿名 ID / ペア ID 例外を公開レコード直下の完全一致（`^ANON_[0-9A-F]{12}$` / `^PAIR_[0-9A-F]{16}$`）のみへ限定し、入れ子・余計な文字を `HUMAN_AUDIT_BLIND_LEAK_DETECTED` で拒否。`merge_human_audit_public_and_private()` でも両側の `anonymous_id` 型・形式を検証。`phase2_v3_7_sha256.json` を封印。

---

# V3.7 → V3.8 最終監査指摘全件対応表（`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3.7`）

## BLOCKER（V3.7-B-01・唯一 BLOCKER）

| ID | 指摘概要 | V3.8 解消内容 |
|---|---|---|
| `V3.7-B-01` | 同一予算ファイルの別パスへのハードリンク経由で `<budget_path>.lock` が別名となり排他を迂回可能 | 開いた `fd` に対する `os.fstat(fd)` で通常ファイル（`S_ISREG`）・単一ハードリンク（`st_nlink == 1`）・実体識別子 `(st_dev, st_ino)` 一致を初期検証時および毎予約追記直前に強制（`BUDGET_CHECKPOINT_MULTIPLE_HARDLINKS` / `BUDGET_CHECKPOINT_IDENTITY_CHANGED`） |

## MAJOR（V3.7-M-01）＆ MINOR（V3.7-m-01）

- `V3.7-M-01`: `dry-run` / `mock-run` / `run` 全モードで、明示指定 `--budget-checkpoint-path` に既存ファイルがある状態で `resume=False` の場合は 1 バイトも削除・変更せず `EXISTING_BUDGET_CHECKPOINT_PROTECTED` で即停止。
- `V3.7-m-01`: `validate_human_audit_public_no_leaks()` を第 1 段階（厳密 ASCII `"anonymous_id"` / `"export_pair_id"` の `str` 型＆完全一致形式検査、全角キー・`null`・13 桁 ANON 拒否）と第 2 段階（ASCII 隣接 `xANON_123456ABCDEFz` 含む境界なし再帰スキャン）の 2 段階へ厳格化。`phase2_v3_8_sha256.json` を封印（11 科学素材ファイルの SHA-256 は V3.7 と完全同一を維持）。

---

# V3.8 → V3.9 最終監査指摘全件対応表（`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V3.8`）

## BLOCKER（V3.8-B-01・唯一残存 BLOCKER）

| ID | 指摘概要 | V3.9 解消内容 |
|---|---|---|
| `V3.8-B-01` | 別名 `.lock` 取得と予算ファイルオープン間のシンボリックリンク・参照先差し替えによる TOCTOU の余地 | 予算チェックポイント実体そのものを開いた単一 `budget_fd` へ OS 排他ロック（POSIX `fcntl.flock` / Windows `msvcrt.locking`）を取得して実行終了まで保持し、ロック対象＝初期検証読込対象＝全予約追記対象を単一 `fd` へ統一。パスとの不一致は `BUDGET_CHECKPOINT_LOCK_TARGET_MISMATCH`、非対応 FS は `BUDGET_CHECKPOINT_LOCK_UNSUPPORTED` で安全停止 |

## 運用補足（V3.8-OBS-01）＆ 封印

- `V3.8-OBS-01`: `--mode mock-run` が Python テスト向け `api_fn` 注入専用であり CLI 単独実行時は `MOCK_API_FN_REQUIRED`（exit 2）で安全停止する設計意図を正本・ロック JSON へ明記。`phase2_v3_9_sha256.json` を封印（11 科学素材ファイルの SHA-256 は V3.7/V3.8 と完全同一を維持）。
