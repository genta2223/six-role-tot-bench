# V3.9 → V4.0 改訂履歴（`INDEPENDENT-JCREATIVE02-PHASE2-PILOT-HALT-V3.9-AND-V4.0-DESIGN-REVIEW`）

- **V3.9 正式終了記録**: `JCREATIVE_02_PHASE2A_V3_9_PREREGISTERED_WORK_LOCK_HALT`（`INST_E9E312DDCA825E2F`, 64 API, Work Lock 停止, 22 セル HOLD / 8 原型 HOLD, 原型内 35 文字超過 2 原型：`P2_U02: 62`, `P2_U03: 52`）。残り 192 API 不実行・既存 32 作品再利用禁止。
- **V4.0 識別子**: `JCREATIVE_02_PHASE2_UMIGAME_V4_0`（`V4_0_LENGTH_CONTROL_AND_FACT_SCOPE_ALIGNMENT`）。

## WP-P〜WP-T 改訂内容一覧

| WP | 対象 | V4.0 改訂内容 |
|---|---|---|
| `WP-P` | 事前登録・系列隔離 | V3.9 正式停止記録・訂正追補（`P2_U02: 62`, `P2_U03: 52`）・再停止条項を明記。`experiment_id` を `JCREATIVE_02_PHASE2_UMIGAME_V4_0` へ分離し V3.9 系列の再開・解析を即拒否 |
| `WP-Q` | 生成 4 本・機械ゲート | `prompts/v4/gen_C*.md` を新設（中心目標 200 文字・推奨 190〜210 文字、`I_LOW` から短文化誘導除去）。`work_lock_gate_v4.py` の機械許容を `160..240` へ分離（`WITHIN_PROTO_LEN_DIFF_HARD_MAX = 35` 維持） |
| `WP-R` | 文字数診断・因子差ゲート | `prototype_length_diagnostics`（`WITHIN_PROTOTYPE_LENGTH_RANGE_EXCEEDED` 明示記録）および初期集団・有効集団の因子別平均文字数差ゲート（`MAX_ABS_MEAN_LENGTH_DELTA_I/D = 10.0` → `LENGTH_IMBALANCE_I` / `LENGTH_IMBALANCE_D`）を追加 |
| `WP-S` | 事実範囲整合・根拠検証 | `new_factual_details_count == 0` / `new_causal_facts_count == 0` 厳守。`payload_sanitizer_v4.py`・`prompts/v4/eval_stage3a_manipulation_check.md` で 4 区分を統一し、`new_factual_details_evidence`（配列長一致・`puzzle` 実在 `span`・許可カテゴリ）を `validate_stage_response()` で機械検証 |
| `WP-T` | V3.9 安全基盤継承 | V3.9 の単一 `fd` OS 排他ロック・`st_nlink==1`・外部予算保護・`run_id` 4 者照合・送信前再構築・人間監査 2 段階検査を完全継承。`V3.9-OBS-01`（`ResourceWarning`）を解消 |

## 不変資産の確認
- V3.9（`ba9c228017dcae0197844bbd12891b46c00e49de`）および V4.0（`b73060593f2263bacdf93b4196677619072f9385`）の 6 科学素材ファイル（`specs/prototypes_8_v3.json`, `specs/core_atoms_v3.json`, `prompts/v3/eval_stage2_initial_solve.md`, `prompts/v3/eval_stage3b_k_classification.md`, `prompts/v3/eval_stage4a_u0_post_reveal.md`, `prompts/v3/eval_stage4b_u2_warmth.md`）、2 分析モジュール（`scripts/k_classifier_v3.py`, `scripts/stats_analyzer_v3.py`）、および V3.9 全原本ファイルは一切変更しない。

---

## V4.0 → V4.1 改訂履歴（`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V4.0` / WP-U〜WP-X）

- **V4.1 識別子**: `JCREATIVE_02_PHASE2_UMIGAME_V4_1`（`V4_1_PUBLIC_FACT_SCOPE_AND_MANIPULATION_CONSISTENCY`）。
- **マニフェスト**: `manifests/phase2_v4_1_sha256.json`（対象 23 ファイル＋マニフェスト本体 1 ファイル＝計 24 ファイル）。

| WP | 指摘 ID | V4.1 改訂内容 |
|---|---|---|
| `WP-U` | `V4.0-B-01` | `specs/public_fact_scope_v4_1.json` を新設し、全 8 原型の `common_public_facts` / `high_only_facts` / `prohibited_solution_facts` / `world_reference_facts` を明示分離。`world_state.facts` 全件自動承認を完全廃止し、生成 4 本・Stage 3A 評価プロンプト・`payload_sanitizer_v4.py` を統一 |
| `WP-V` | `V4.0-B-02` | `high_info_elements_present_count` の厳密整数型（`bool` 拒否）および `[0, len(high_info_elements)]` 検証（`HIGH_INFO_COUNT_OUT_OF_SPEC`）と、`I_LOW` 条件の `count==0 and absent is True` 同時成立（矛盾時 `LOW_HIGH_INFO_PRESENT` + `INCONSISTENT_INFO_MANIPULATION_FIELDS`）を `run` / `resume` / `analyze` 全経路で強制 |
| `WP-W` | `V4.0-M-01` | `R-268`・`R-269`・`R-287` を V3.9 本番実測 32 作品の正確な文字数・`det` 表による再現テストへ厳密化 |
| `WP-X` | `V4.0-m-01` | 初期文字数診断および最終レポートへ欠損母集団明示 5 項目（`initial_planned_prototypes`, `initial_length_evaluable_prototypes`, `initial_length_excluded_prototypes`, `initial_missing_cells`, `initial_length_diagnostic_complete`）を追加 |

---

## V4.1 → V4.2 改訂履歴（`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V4.1` / WP-Y・WP-Z）

- **V4.2 識別子**: `JCREATIVE_02_PHASE2_UMIGAME_V4_2`（`V4_2_HIGH_INFO_CONSISTENCY_AND_EXACT_HISTORICAL_REPLAY`）。
- **マニフェスト**: `manifests/phase2_v4_2_sha256.json`（対象 23 ファイル＋マニフェスト本体 1 ファイル＝計 24 ファイル）。
- **不変 14 ファイル**: V3.9 不変 8 ファイル＋V4.1 合格済み科学素材 6 ファイル（`specs/public_fact_scope_v4_1.json` ＆ V4 プロンプト 5 本）および `scripts/payload_sanitizer_v4.py` は一切変更せず SHA-256 完全一致を維持。

| WP | 指摘 ID | V4.2 改訂内容 |
|---|---|---|
| `WP-Y` | `V4.1-B-01` | `work_lock_gate_v4.py` の `I_HIGH` 条件に `low_info_omissions_all_absent is False` 対称ガードを追加（違反時 `HIGH_OMISSION_FLAG_MISMATCH`、`count > 0 and absent is True` でさらに `INCONSISTENT_INFO_MANIPULATION_FIELDS`）。`verify_phase2_lock_v4.py` で全 8 原型の `len(high_info_elements) == 1` かつ `len(low_info_omissions) >= 1` を検証 |
| `WP-Z` | `V4.0-M-01-R1` | `tests/test_phase2_v4_regression.py` の `V3_9_REAL_32_WORKS` を V3.9 本番実測（`INST_E9E312DDCA825E2F`）の正確な 32 作品値（総文字数 6108・最小 148・最大 222・最大差 `[25, 62, 52, 22, 21, 34, 26, 32]`・重複 `U03-C11`/`U08-C11`）へ完全一致置換し、`R-289`〜`R-300`（計 300 テスト）を追加 |
