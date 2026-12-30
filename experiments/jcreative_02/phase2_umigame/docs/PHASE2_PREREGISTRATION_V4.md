# JCREATIVE_02 Phase 2: ウミガメ専用 2×2 要因分離実験 事前登録正本（V4.0・最終ロック候補）

- **プロジェクト**: `JCREATIVE_02`
- **フェーズ**: `Phase 2`（ウミガメのスープ専用・2×2 要因分離実験）
- **版数**: `V4.0`（`V4_0_LENGTH_CONTROL_AND_FACT_SCOPE_ALIGNMENT`；独立監査 `INDEPENDENT-JCREATIVE02-PHASE2-PILOT-HALT-V3.9-AND-V4.0-DESIGN-REVIEW` に基づく改訂版）
- **実験 ID**: `JCREATIVE_02_PHASE2_UMIGAME_V4_0`（V3.9 `JCREATIVE_02_PHASE2_UMIGAME_V3_9` とは完全隔離）
- **実行アーキテクチャ**: `SHARED_WORKS_DUAL_SOLVER_BLIND_EVAL_256`（予算方式 A：厳格 256 正式スロットレジストリ・再生成 0 回・単一 `fd` OS 排他ロック・送信前期待要求独立再構築）
- **隔離ポリシー**: Phase 3（人間評価・クラウド評価）のブラインド保護のため、Phase 3 関連ファイル・封印キー・スプレッドシートには一切アクセスしない。

---

## 1. WP-P: V3.9 正式終了記録（追補）と V4.0 系列隔離・再停止条項

1. **V3.9 正式終了記録（`JCREATIVE_02_PHASE2A_V3_9_PREREGISTERED_WORK_LOCK_HALT` / 補助名：`Phase 2a / Pilot-Halt`）**：
   - V3.9 本番試行（`experiment_instance_id = INST_E9E312DDCA825E2F`・64 API 完了）は、当初事前登録本番として開始され、事前登録済みの Work Lock 規則により停止した**正式終了記録**である。
   - **訂正追補**: V3.9 実測 32 作品では、セル単位 HOLD（22 セル・8 原型すべて HOLD）に加え、原型内 4 条件文字数最大差 35 文字超過が **2 原型（`P2_U02: 62`, `P2_U03: 52`）** 存在していた。
   - V3.9 の残り 192 API（Stage 2〜4）は一切実行せず、V3.9 で生成した 32 作品も V4.0 へは一切再利用しない。
2. **V4.0 系列の完全隔離**：
   - `experiment_id` を `JCREATIVE_02_PHASE2_UMIGAME_V4_0` へ更新。V3.9 ログ・台帳・予算チェックポイントを V4.0 の `--resume` または `--mode analyze` へ投入した場合は、即座に `INTEGRITY_ERROR`（`experiment_id_mismatch`）として拒否する。
3. **再停止条項（事前登録固定）**：
   - **V4.0 において再度 Work Lock が不成立となった場合、観測結果に合わせた追加の閾値緩和による同系列の再開は行わず、刺激生成方式そのものの再設計として記録する。**
4. **科学素材の不変範囲**：
   - V3.9（コミット `ba9c228017dcae0197844bbd12891b46c00e49de`）の 6 科学素材ファイル（`specs/prototypes_8_v3.json`, `specs/core_atoms_v3.json`, `prompts/v3/eval_stage2_initial_solve.md`, `prompts/v3/eval_stage3b_k_classification.md`, `prompts/v3/eval_stage4a_u0_post_reveal.md`, `prompts/v3/eval_stage4b_u2_warmth.md`）および分析モジュール（`scripts/k_classifier_v3.py`, `scripts/stats_analyzer_v3.py`）は 1 バイトも変更せず完全不変とする。改訂した生成 4 本＋Stage 3A 1 本は `prompts/v4/` へ新設する。

---

## 2. WP-Q & WP-R: 文字数制御・原型別文字数診断・因子別平均文字数差ゲート

1. **生成目標と機械許容範囲の明確な分離**：
   - **生成プロンプト目標（全 4 条件共通）**：中心目標 **200 文字**／推奨範囲 **190〜210 文字**（前後空白除去・LF 正規化後の Unicode コードポイント数）。`I_LOW` から「簡潔な事実提示」等の短文化誘導を完全除去し、削減対象を指定手掛かりの意味内容のみに限定。
   - **機械ゲート許容範囲（`work_lock_gate_v4.py`）**：`PUZZLE_LEN_MIN = 160`、`PUZZLE_LEN_MAX = 240`。
   - **原型内 4 条件最大差（維持）**：`WITHIN_PROTO_LEN_DIFF_WARN = 20`、`WITHIN_PROTO_LEN_DIFF_HARD_MAX = 35`。
2. **原型別文字数診断（`prototype_length_diagnostics`）**：
   - 全 8 原型について `prototype_length_range`, `prototype_length_warning`, `prototype_length_hard_violation`, `prototype_hold_reasons` を明示出力。
   - 全 4 条件最大差 `range_p > 35` の場合は、セル HOLD 理由とは別階層で `prototype_hold_reasons` に `"WITHIN_PROTOTYPE_LENGTH_RANGE_EXCEEDED"` を必ず記録する。
3. **因子別平均文字数差ゲート（初期 32 作品集団 ＆ HOLD 除外後有効集団の両方で評価）**：
   - 原型単位で `Delta_L_I = (L00+L01)/2 - (L10+L11)/2`、`Delta_L_D = (L01+L11)/2 - (L00+L10)/2`、`Delta_L_ID = (L01-L00) - (L11-L10)` を算出。
   - `WARN_ABS_MEAN_LENGTH_DELTA = 5.0`、`MAX_ABS_MEAN_LENGTH_DELTA_I = 10.0`、`MAX_ABS_MEAN_LENGTH_DELTA_D = 10.0`。
   - 初期集団または有効集団（`n_valid >= 7`）のいずれかで `abs(mean_delta_i) > 10.0` なら **`LENGTH_IMBALANCE_I`**、`abs(mean_delta_d) > 10.0` なら **`LENGTH_IMBALANCE_D`** を `stop_reasons` へ併記し、後続 Stage 2〜4 を停止（`P7_OPERATION_FAILED`）。`length_interaction` は診断報告のみ。

---

## 3. WP-S: 承認済み事実範囲の整合 ＆ Stage 3A 違反根拠記録

1. **厳格基準の維持**：`new_factual_details_count == 0` および `new_causal_facts_count == 0` を厳守（`det <= 2` 緩和は不採用）。
2. **承認済み事実範囲の 4 区分統一**：
   - 共通承認事実（`approved_puzzle_facts`：`required_clues`・`approved_world_facts`・非正解背景）
   - 高開示専用手掛かり（`high_info_elements`：一般の `new_factual_details_count` へ二重計上しない。低開示への混入は `low_info_omissions_all_absent` で拒否）
   - 純粋な意味保存的文体調整（`STYLE_ONLY`）
   - 掲載禁止情報・未承認事実（決定的原子・新規因果・未承認細部・禁止ヒント）
   - Stage 3A へ条件ラベルは一切渡さない（盲検厳守）。
3. **違反根拠 `new_factual_details_evidence` の機械検証**：
   - 許可カテゴリ集合：`TIME_OR_FREQUENCY`, `LOCATION_OR_SCALE`, `ACTOR_OR_RELATION`, `ACTION_OR_REACTION`, `OBJECT_OR_EQUIPMENT`, `PSYCHOLOGICAL_STATE`, `DOMAIN_OR_OCCUPATION`, `OTHER_FACT`。
   - `validate_stage_response()` で ① `len(new_factual_details_evidence) == new_factual_details_count`、② 各要素の `span` が非空文字列かつ実際の問題文 `puzzle` の部分文字列として実在すること、③ `category` が許可集合に属することを検証し、違反時は即 **`INVALID`** とする。

---

## 4. WP-T: V3.9 実行安全基盤の完全無傷継承

- V3.9 で Gate B `GO` を獲得した実行安全基盤（単一 `fd` OS 排他ロック `fcntl.flock` / `msvcrt.locking`、`st_nlink == 1`、`(st_dev, st_ino)` 実体不変検証、外部予算チェックポイント非破壊保護、`experiment_instance_id`、`registered_run_ids`、4 者 `run_id` 照合、送信前期待要求独立再構築、Stage 間終端完了境界、空履歴 `resume` 拒否、`UNKNOWN` 再送禁止、全件通信障害の技術停止分離、人間監査 2 段階漏洩検査・`export_pair_id`・方式 A 運用前提）をすべて無傷で継承する。
- `V3.9-OBS-01`（サブプロセスパイプ未クローズの `ResourceWarning`）を解消し、`-W default` 下で警告 0 件を維持する。
