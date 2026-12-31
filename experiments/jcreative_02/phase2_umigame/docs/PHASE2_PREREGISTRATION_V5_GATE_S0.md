# JCREATIVE_02 Phase 2c: ウミガメ専用 2×2 要因分離実験 事前登録正本（V5.4・Gate S0 最終ロック候補）

- **プロジェクト**: `JCREATIVE_02`
- **フェーズ**: `Phase 2c`（ウミガメのスープ専用・2×2 要因分離実験）
- **実験 ID**: `JCREATIVE_02_PHASE2C_V5_0`（Stage 3A 開発専用系列 ID：`JCREATIVE_02_PHASE2C_V5_STAGE3A_DEV`）
- **改訂方式**: `FIXED_SKELETON_MINIMAL_EDIT_AND_DUAL_PREREGISTRATION`（案 B＋案 C 統合）
- **リリースタグ**: `V5_4_TERMINAL_STATUS_AND_HISTORY_RECONCILIATION`
- **ゲート段階**: **Gate S0（刺激作成前の設計・スキーマ・ビルダー・検証器・Stage 3A 判定器＆96 枠開発ランナー・192 枠評価ランナー固定）**
- **監査根拠**: `INDEPENDENT-JCREATIVE02-PHASE2C-V5.3-GATE-S0-REAUDIT`（Gate S0-A: `GO` / Commit `257d7c6cef5d0cf4cf0fa6def4c364a155768e2e` / Bundle `1d7f9cf2eac015f542a5442dc486ea5f5d00d20a8b301ea08df0d182af736950`；残存 1 BLOCKER / 4 MAJOR / 1 MINOR を WP-AU〜WP-AY で完全閉鎖）
- **隔離ポリシー**: V1・V2・V3.9・V4.0・V4.1・V4.2 の既存ファイルおよび不変継承 11 資産は 1 バイトも変更しない。Phase 3 関連ファイルには完全非接触とする。

---

## 1. WP-AA: 系列分離（V3.9 / V4.2 からの完全隔離）

1. **実験 ID の完全隔離**:
   - V5.0 / V5.1 の実験 ID は `JCREATIVE_02_PHASE2C_V5_0` とする。
   - V3.9（`JCREATIVE_02_PHASE2_UMIGAME_V3_9`）、V4.0（`JCREATIVE_02_PHASE2_UMIGAME_V4_0`）、V4.1（`JCREATIVE_02_PHASE2_UMIGAME_V4_1`）、V4.2（`JCREATIVE_02_PHASE2_UMIGAME_V4_2`）のログ・台帳・インスタンス・予算チェックポイントの再開・混入は、V5 評価ランナー（`scripts/run_phase2_192_v5.py`）が機械的に全件拒否する。
2. **既存生成作品の転用・救済編集の全面禁止**:
   - V3.9 / V4.2 で自由生成された既存作品本文（計 64 作品）の部分転用・救済編集を全面禁止する。
   - 最終 32 作品は Gate S1 において完全新規の事前固定骨格仕様から構築する（Gate S0 時点では最終 8 原型骨格・最終 32 作品本文は未作成）。
3. **不変継承 11 資産（V4.2 Commit `3b13e3e0c81fd26a5461f8525a41f17566acd647` とバイト完全一致・1 バイトも変更禁止）**:
   - `specs/prototypes_8_v3.json`
   - `specs/core_atoms_v3.json`
   - `specs/public_fact_scope_v4_1.json`
   - `prompts/v3/eval_stage2_initial_solve.md`
   - `prompts/v4/eval_stage3a_manipulation_check.md`
   - `prompts/v3/eval_stage3b_k_classification.md`
   - `prompts/v3/eval_stage4a_u0_post_reveal.md`
   - `prompts/v3/eval_stage4b_u2_warmth.md`
   - `scripts/k_classifier_v3.py`
   - `scripts/stats_analyzer_v3.py`
   - `scripts/payload_sanitizer_v4.py`

---

## 2. WP-AB: 事前固定骨格＋最小差分編集（構造上の差分独立性保証）

1. **原型ごとの骨格構造**:
   各原型（`P2_U01`〜`P2_U08`）につき、`base_segments`、`information_slots`（`HIGH`/`LOW`）、`emotion_slots`（`ON`/`OFF`）、`fixed_question`、`truth_variants`（`ON`/`OFF`、`specs/prototypes_8_v3.json` とバイト完全一致）、`clause_to_approved_fact_mapping` を固定スキーマで定義する。
2. **決定論的組み立て規則（`scripts/stimulus_builder_v5.py`）**:
   - 4 条件（`C00_I_HIGH_D_OFF`, `C01_I_HIGH_D_ON`, `C10_I_LOW_D_OFF`, `C11_I_LOW_D_ON`）を Python で決定論的に組み立てる。
   - **`I×D` 専用差分は構造的に禁止**（0 バイト）。`C00` vs `C01` / `C10` vs `C11` は `emotion_slots` のみ差分、`C00` vs `C10` / `C01` vs `C11` は `information_slots` のみ差分とし、**構造上の差分独立性を保証** する（意味的交絡の残存可能性については Stage 3A 独立監査および人間スポット監査で別途検証する）。

---

## 3. WP-AC: 文字数統制（構造的交互作用ゼロ保証）

| 制約項目 | 閾値・条件 |
|---|---|
| 絶対文字数範囲 | **`160 〜 240`** 文字（推奨中心 `200` 文字） |
| 原型内 4 条件最大差（`max - min`） | **`<= 10`** 文字 |
| 対応 I ペア差（`abs(L(C00)-L(C10))`, `abs(L(C01)-L(C11))`） | **`<= 5`** 文字 |
| 対応 D ペア差（`abs(L(C01)-L(C00))`, `abs(L(C11)-L(C10))`） | **`<= 5`** 文字 |
| 集団平均 I 差（`abs(mean(Delta_L_I))`） | **`<= 5.0`** 文字 |
| 集団平均 D 差（`abs(mean(Delta_L_D))`） | **`<= 5.0`** 文字 |
| 文字数交互作用（`Delta_L_ID = (L01 - L00) - (L11 - L10)`） | **`== 0`**（各原型・集団平均ともに構造的保証） |

---

## 4. WP-AD & WP-AG: 承認事実インデックス ＆ 命題対応表の参照整合性

1. **承認事実インデックス（`specs/approved_fact_index_v5_1.json`）**:
   - 不変資産 `specs/public_fact_scope_v4_1.json` から全 8 原型の `common_public_facts`（28 件）および `high_only_facts`（8 件）を決定論的に展開した 36 件の固定レジストリ（`P2_U01::COMMON::01`, `P2_U01::HIGH_ONLY::01` 等）を新設する。
   - `STYLE_ONLY` 参照 ID は **`STYLE_ONLY::TONE`**, **`STYLE_ONLY::CONNECTIVE`**, **`STYLE_ONLY::PHRASING`** の 3 種のみ許可し、未登録文字列による事実偽装を禁止する。
2. **機械的参照整合性 ＆ 命題被覆（`scripts/stimulus_builder_v5.py`）**:
   - 全 32 作品の `clause_to_approved_fact_mapping` について以下を機械検証する：
     - すべての `source_fact_id` が `approved_fact_index_v5_1.json`（または許可 `STYLE_ONLY` 3 種）に実在すること。
     - `COMMON` / `HIGH_ONLY` の `source_fact_id` は対象原型と `prototype_id` が一致し、登録 `scope` とも一致すること。
     - HIGH 条件（`C00`, `C01`）では当該原型の `HIGH_ONLY` 事実すべてに対応するマッピングを必須化。LOW 条件（`C10`, `C11`）では `HIGH_ONLY` 参照を全面禁止。
     - `exact_span` は空白のみ・句読点のみ・極端な形式的短片（実質文字数 `< 4`）を拒否し、組み立て済み `puzzle` 内に完全一致部分文字列として実在すること。
     - **命題被覆検査**：固定問い文を除く問題文内の各文（句点「。」等で分割）に少なくとも 1 件の有効な対応が存在し、かつ作品全体で最低 1 件の `COMMON` 対応を含むことを必須化する。
     - `semantic_change is False`, `causal_hint_risk is False`, `reviewer_decision == "PASS"` を必須化する。
   - **方法論的限界の明記**：`stimulus_builder_v5.py` による検査は機械的な参照整合性・被覆検査であり、命題の意味的等価性や暗黙の因果漏洩の有無については **機械的参照整合性と Stage 3A 独立意味監査を併用する** ことで検証する。
3. **事後ホワイトリスト化の全面禁止**:
   - V4.2 の `det` 違反表現（取り付け・安堵・感謝・撮り直し機会等）の事後ホワイトリスト化を全面禁止する。

---

## 5. WP-AE: 因子 D の定義（D-B 複合操作）

- 因子 D は問題文＋真相文の **D-B 複合操作** を継承し、同一 D 水準内では `I_HIGH` / `I_LOW` 間で真相文を完全共通とする。問題文単独効果とは主張しない。

---

## 6. WP-AF: Stage 3A 決定規則 ＆ Gate S1 ラウンド管理（`scripts/stage3a_gate_v5.py`）

1. **監査実行設定（固定）**:
   - 監査モデル: `gemini-4-helium`（`temperature = 0.3`, `max_output_tokens = 4096`, `thinking_budget = 2048`, `sdk_auto_retry_enabled = false`）
   - プロンプト: `prompts/v4/eval_stage3a_manipulation_check.md`（条件ラベル完全盲検）
   - 呼出し順序: `INTERLEAVE_SEED = 20261230` による決定論的シャッフル順
   - 予算計上: API 通信失敗（`UNKNOWN`）・スキーマ違反（`INVALID`）もすべて 96 枠上限へ計上し、無制限再送を禁止する。
2. **作品単位の合格条件（全 32 作品すべて必須）**:
   - `core_truth_preserved is True`
   - `required_clues_all_present is True`
   - `question_target_preserved is True`
   - `logical_fairness_pass is True`
   - `decisive_atom_disclosed is False`
   - `emotion_causal_leak is False`
   - `unauthorized_time_hint is False` かつ `unauthorized_domain_hint is False`
   - `new_causal_facts_count == 0`（厳密 `int`）
   - `new_factual_details_count == 0`（厳密 `int`）かつ `new_factual_details_evidence == []`（件数と配列長不一致・`bool`/`None`/欠損/範囲外は即 **`INVALID`**）
   - HIGH 条件：`type(hi) is int and hi == 1 and low_info_omissions_all_absent is False`
   - LOW 条件：`type(hi) is int and hi == 0 and low_info_omissions_all_absent is True`
3. **原型単位の操作確認条件（全 8 原型すべて必須）**:
   - `Delta_I_p = (I00 + I01)/2 - (I10 + I11)/2 > 0`
   - `Delta_D_p = (Dp01 + Dp11)/2 - (Dp00 + Dp10)/2 > 0`
   - 真相文側（`truth_emotion_expression_score_1to5`）は固定真相文対に対する **D-B 診断記録項目** とし、全 8 原型で `Delta_D_truth_p = (Dt01 + Dt11)/2 - (Dt00 + Dt10)/2` を記録する（**負値は診断記録するが、単独ではラウンド不合格理由としない**）。
   - **WP-AK / WP-AQ / WP-AY（来歴 11 必須フィールド）**: 各監査作品ラッパーは `experiment_id`, `experiment_instance_id`, `round_id`（厳密 `int`）, `revision`（非空非空白 `str`）, `slot_id`（`stage3a::r{round_id}::{work_key}`）, `work_key`, `stimulus_bundle_sha256`, `work_sha256`, `expected_anonymous_id`, `slot_status`, `stage3a_record` の **11 項目** を必須とし、欠落時のデフォルト補完を完全廃止する。全 32 作品が同一系列・同一ラウンド・同一刺激束に属し、各 `work_sha256` が固定刺激と完全一致し、同一ラウンド内で匿名 ID 重複がないことを強制する。
   - **WP-AL（終端状態ホワイトリスト・匿名 ID・補助説明欄）**: 合格可能状態は **`slot_status == "COMPLETED"` のみ**とし、欠落/`None`/`FAILED`/`SKIPPED`/`ERROR`/`UNKNOWN`/`INVALID`/未知文字列はすべて `INVALID` とする。`expected_anonymous_id` と `stage3a_record["anonymous_id"]` の厳密一致を必須化し、`emotion_leak_note`・`fairness_issue_note` は存在必須かつ厳密 `str` 型（`emotion_causal_leak is True` 時は非空、`logical_fairness_pass is False` 時は非空）を強制する。
   - **WP-AM（Stage 3A 開発専用 96 枠実行管理ランナー `scripts/run_stage3a_96_v5.py`）**: `run_phase2_192_v5.py` から完全分離した開発専用 96 枠ランナーで WP-O 単一 `fd` OS 排他ロック・独立予算チェックポイント（`stage3a_development_budget`）・永続終端状態拘束（初回合格後の追加ラウンド拒否・第 3 ラウンド停止後の履歴省略再起動拒否）・`stage3a_evidence` / `revision_history` の SHA-256 永続出力を実行する。
4. **ラウンド管理（Gate S1 制御）**:
   - 初期 1 セット（Round 1）＋修正最大 2 回（Round 2, Round 3）＝**最大 3 ラウンド**、各ラウンド全 32 作品一括監査、**最大 96 API 上限**（第 4 ラウンド・97 枠目要求を構造的に拒否）。
   - **初回完全合格ラウンドで即確定**（合格後に追加ラウンドへ進むことを構造的に禁止）。第 3 ラウンド不合格時は正式停止（Gate E へ進まない）。
   - **異なるラウンド間の作品混合（チェリーピッキング）を構造的に拒否**（全 32 作品が同一 `round_id` / `revision` に属することを必須化）。Round 2 以降は非空の `revision_reason` 記録を必須化する。
   - Gate S1 中の解き手（Stage 2）試し解き・K 分類（Stage 3B）・Stage 4 評価による選別は 0 回（全面禁止）。

---

## 7. WP-AH: 主要評価指標の集約 ＆ 技術的欠損・有効原型規則

1. **主要評価指標の集約定義（`scripts/run_phase2_192_v5.py` と 100% 一致）**:
   - **因子 I 主要指標**: 2 解き手（Stage 2A `gemini-3.5-flash` / Stage 2B `gemini-4-helium`）の `K_primary in {K0, K1}`（即解＝1.0、非即解＝0.0）の等重み平均 `I_cell = (I_solver_A + I_solver_B) / 2` をセル値とし、原型単位で `Delta_I = (I00 + I01)/2 - (I10 + I11)/2` を算出する。各解き手単独結果および `K_best2` は副次・感度分析として明確に区別する。
   - **因子 D 主要指標**: Stage 4A `aha_satisfaction_1to5` をセル値とし、原型単位で `Delta_D = (A01 + A11)/2 - (A00 + A10)/2`（範囲 `[-4.0, +4.0]`）を算出する。
2. **Gate S2（刺激確定）と Gate E（評価後欠損）の厳密な区別**:
   - **Gate S2（刺激確定時）**: **8 / 8 原型・32 / 32 作品の完全成立が必須**（刺激段階での N = 7 妥協は一切禁止）。
   - **Gate E（192 API 確認的評価後）**: 本番 API 実行中の技術的欠損（片方の解き手または Stage 3B / Stage 4A が `INVALID` / `UNKNOWN` となった場合）により、ある原型の 4 条件すべてが揃わず I または D 指標が算出不能になった場合、当該原型をその主要指標の有効原型集合から除外する（I 有効原型集合 `ik_cells` と D 有効原型集合 `aha_cells` をそれぞれ独立に判定）。
   - **有効原型数に基づく実行・停止境界**:
     - 両側 Exact sign-flip 検定の最小達成可能 p 値は、**N = 8 で `2 / 256 = 0.0078125`**、**N = 7 で `2 / 128 = 0.015625`**（Holm-Bonferroni 厳しい側閾値 `0.025` 未満）、**N = 6 で `2 / 64 = 0.03125 > 0.025`** となり Holm 補正下で主要仮説の棄却が数学的に不可能となる。
     - したがって、評価後の技術的欠損に限り **N = 7（`len(ik_cells) >= 7` かつ `len(aha_cells) >= 7`）を確認的分析の許容下限** とし、いずれかが **N <= 6** となった場合は確認的分析を即停止（`confirmatory_analysis_executed = false`、`ANALYSIS_HALTED_INSUFFICIENT_VALID_DATA`）する。
     - **N = 7 と N = 8 の事後選択は全面禁止** とし、技術的欠損がない限り常に N = 8 全体で確認的分析を実行する。

---

## 8. WP-AI: Gate S2 承認境界 ＆ メタデータ整合性・192 枠評価ランナー安全基盤

1. **刺激ロックの派生メタデータ整合性**:
   - `stimulus_builder_v5.py` および `run_phase2_192_v5.py` は本文改変（1 文字改変 → `STIMULUS_LOCK_SHA256_MISMATCH`）に加え、派生メタデータ（`work_count == 32`, `revision`, `approved_fact_index_sha256`, `length_diagnostics` 再計算一致）の改竄も `STIMULUS_LOCK_METADATA_TAMPERED` で即拒否する。
2. **WP-AN（命題対応表の局所化）＆ WP-AO（Gate S2 承認証跡の最終結合）**:
   - 各命題対応エントリに `sentence_id`（厳密 `int`・0 始まり）, `span_start`（厳密 `int`）, `span_end`（厳密 `int`）, `slot_type`（`BASE` | `I_SLOT` | `D_SLOT` | `QUESTION`）を必須化し、`puzzle[span_start:span_end] == exact_span`、単一文範囲内への完全収容（複数文跨ぎ・全文一括被覆の拒否）、および `HIGH_ONLY` と `I_SLOT` 範囲の完全整合を機械検証する。
   - Gate E 本番実行（`--mode run`）では、正式骨格ファイル（`--skeleton-path`）、Gate S2 承認マニフェスト（`--gate-s2-manifest-path` / `--expected-gate-s2-manifest-sha256`、`accepted_revision` 非空 `str`・`accepted_round_id` 厳密 `int` 1〜3・`is_synthetic_fixture` 拒否）、および実在する `stage3a_evidence` / `revision_history` ファイル（実バイト列 SHA-256 照合・同一系列検証・8/8 原型＆32/32 作品再検証）の指定を必須化し、骨格からの決定論的再構築と完全一致しなければ送信前に拒否する。
3. **192 枠評価ランナー実行安全基盤（V4.2 完全継承）**:
   - WP-O 単一 `fd` OS 排他ロック（`fcntl.flock` / `msvcrt.locking`、`st_nlink == 1`、`(st_dev, st_ino)` 照合）、外部予算原本非破壊保護、4 者 `run_id` 一致照合、送信前期待要求独立再構築、匿名 ID 2 段階検証、`UNKNOWN` 再送禁止、累積 192 上限（193 枠目拒否）、旧 4 系列（V3.9〜V4.2）拒否をすべて維持する。

---

## 9. WP-AP〜WP-AT: V5.3 再監査閉鎖追補 ＆ 承認ゲートの段階分離

1. **WP-AP（未完了ラウンドの送信前事前固定）**: `scripts/run_stage3a_96_v5.py` は各ラウンドの最初の予算予約・API 送信を行う前に `active_round_id`, `active_revision`, `active_revision_reason`, `active_stimulus_bundle_sha256`, `active_skeleton_sha256`, `active_work_sha256_map`, `active_gate_s0_bundle_sha256` の 7 項目を永続固定し、中断後の `resume` 時に 1 項目でも不一致なら追加予約 0・追加送信 0 で即座に停止する。
2. **WP-AQ（`slot_id` 必須 11 項目 ＆ 生応答・解析応答・要求ダイジェスト厳密結合）**: `stage3a_gate_v5.py` で `slot_id` を必須来歴項目（11 項目目）とし、全 `COMPLETED` 記録について `raw_response`・`raw_response_sha256`・`parsed_response_sha256`・型厳密再解析一致（`bool` vs `int` 含む）・`payload_sha256` / `prompt_sha256` 再構築一致を検証する。
3. **WP-AR（終端状態の独立再構成 ＆ 相互照合）**: `run_stage3a_96_v5.py` は保存済み `state.terminal_decision` を単独根拠とせず、予算・台帳・結果ログから `completed_round_ids`, `first_passing_round_id`, `accepted_revision`, `reconstructed_terminal_decision` を独立再計算して `state` と相互照合し、不整合または履歴上の終端到達時は追加送信 0 で停止する。
4. **WP-AS（Gate S2 本番監査由来強制 ＆ 修正履歴連続性検証）**: `verify_gate_s2_approval_manifest()` および `run_phase2_192_v5.py --mode run` は全 32 作品の `execution_mode == "run"`, `is_mock is False`, `response_origin == "LIVE_GEMINI_API"`, `slot_status == "COMPLETED"`、生応答再解析一致、および `revision_history["rounds"]` の厳密連続性（`1..len`, 各 32 枠, 累積 32/64/96, 第 2 ラウンド以降の非空 `revision_reason`, 合格後追加ラウンド 0）を強制する（本番 `run` CLI からの合成許可無効化）。
5. **WP-AT（承認ゲートの段階分離）**:
   - **Gate S0-A**：科学的刺激設計・構築規則固定（0 API）
   - **Gate S1-A**：8 原型骨格・32 作品・命題対応の構築 ＆ 機械検証（0 API）
   - **Gate S0-B**：Stage 3A 96 枠実行安全基盤承認（0 API）
   - **Gate S1-B**：Stage 3A 独立盲検監査（最大 96 API）
   - **Gate S2**：監査済み 32 作品の正式固定（0 API）
   - **Gate E**：確認的盲検評価（最大 192 API）
   - **不変条項**：刺激構築（Gate S1-A）に着手・完了した後に、事前登録済みの科学的成立閾値（文字数統制・`det == 0`・`Delta_I_p > 0` / `Delta_D_p > 0`・8/8 成立要件等）を事後変更することを全面禁止する。

---

## 10. WP-AU〜WP-AY: V5.4 終端状態三者一致 ＆ 履歴完全照合追補

1. **WP-AU（終端状態三者一致の強制）**: 各 `slot_id` について `terminal_ledger.status == result.slot_status == result.terminal_status`（許可値 `{"COMPLETED", "INVALID", "UNKNOWN"}` のみ）を強制し、1 件でも不一致・欠落・未知値があればラウンド合否計算前に `STAGE3A_TERMINAL_STATUS_MISMATCH` で即停止する（追加予約 0・追加送信 0・次ラウンド開始 `false`）。
2. **WP-AV（予約前中断からの正常復旧）**: `GATE_S1_REVISION_REQUIRED`・`ROUND_PREPARED`（次ラウンド `active_*` 固定済み・予約 0 件）・`IN_PROGRESS`（予約 1〜31 件）・`TERMINAL`（32 枠終端）の 4 状態を明確に区別し、Round 2（32 枠境界）・Round 3（64 枠境界）での予約前停止から正常再開・完走できることを保証する。
3. **WP-AW（過去ラウンド履歴 11 項目の完全相互照合）**: 完了済み各ラウンドについて `round_id`, `revision`, `stimulus_bundle_sha256`, `skeleton_sha256`, `round_passed`, `works_pass_count`, `works_fail_count`, `works_invalid_count`, `prototype_failures`, `api_calls_this_round`, `cumulative_api_calls` の全 11 項目をログ再構成値と相互照合し、1 項目でも改竄があれば追加送信 0 で即停止する。
4. **WP-AX（Gate S2 合格履歴照合 ＆ 送信要求ハッシュ独立再構築）**: `verify_gate_s2_approval_manifest()` で合格ラウンド履歴の `stimulus_bundle_sha256`・`skeleton_sha256`・`works_pass_count == 32`・`works_fail_count == 0`・`works_invalid_count == 0`・`prototype_failures == []` を厳密照合するとともに、正式刺激ロック＋`expected_anonymous_id`＋固定 Stage 3A プロンプトから全 32 件の `payload_sha256` / `prompt_sha256` を独立再構築して照合する。
5. **WP-AY（文書整合修正）**: 第 6 節の来歴項目数を `slot_id` を含む **11 項目** へ統一する。
