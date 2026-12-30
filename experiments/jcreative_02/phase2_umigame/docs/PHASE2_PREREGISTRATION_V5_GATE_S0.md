# JCREATIVE_02 Phase 2c: ウミガメ専用 2×2 要因分離実験 事前登録正本（V5.0・Gate S0 設計固定）

- **プロジェクト**: `JCREATIVE_02`
- **フェーズ**: `Phase 2c`（ウミガメのスープ専用・2×2 要因分離実験）
- **実験 ID**: `JCREATIVE_02_PHASE2C_V5_0`
- **改訂方式**: `FIXED_SKELETON_MINIMAL_EDIT_AND_DUAL_PREREGISTRATION`（案 B＋案 C 統合）
- **ゲート段階**: **Gate S0（刺激作成前の設計・スキーマ・ビルダー・検証器・192 枠評価ランナー固定）**
- **監査根拠**: `INDEPENDENT-JCREATIVE02-PHASE2-V4.2-HALT-AND-V5.0-REDESIGN-REVIEW`（裁定：`GO`）
- **隔離ポリシー**: V1・V2・V3.9・V4.0・V4.1・V4.2 の既存ファイルは 1 バイトも変更しない。Phase 3 関連ファイルには完全非接触とする。

---

## 1. WP-AA: 系列分離（V3.9 / V4.2 からの完全隔離）

1. **実験 ID の完全隔離**:
   - V5.0 の実験 ID は `JCREATIVE_02_PHASE2C_V5_0` とする。
   - V3.9（`JCREATIVE_02_PHASE2_UMIGAME_V3_9`）、V4.0（`JCREATIVE_02_PHASE2_UMIGAME_V4_0`）、V4.1（`JCREATIVE_02_PHASE2_UMIGAME_V4_1`）、V4.2（`JCREATIVE_02_PHASE2_UMIGAME_V4_2`）のログ・台帳・インスタンス・予算チェックポイントの再開・混入は、V5.0 評価ランナー（`scripts/run_phase2_192_v5.py`）が機械的に全件拒否する。
2. **既存生成作品の転用・救済編集の全面禁止**:
   - V3.9 / V4.2 で自由生成された既存作品本文（計 64 作品）の部分転用・救済編集を全面禁止する。
   - V5.0 の 32 作品は、Gate S1 において完全新規の事前固定骨格仕様から構築する。
3. **V3.9 / V4.2 不変科学素材の完全継承（1 バイトも変更禁止）**:
   - `specs/prototypes_8_v3.json`
   - `specs/core_atoms_v3.json`
   - `specs/public_fact_scope_v4_1.json`
   - `prompts/v3/eval_stage2_initial_solve.md`
   - `prompts/v3/eval_stage3b_k_classification.md`
   - `prompts/v3/eval_stage4a_u0_post_reveal.md`
   - `prompts/v3/eval_stage4b_u2_warmth.md`
   - `prompts/v4/eval_stage3a_manipulation_check.md`
   - `scripts/k_classifier_v3.py`
   - `scripts/stats_analyzer_v3.py`

---

## 2. WP-AB: 事前固定骨格＋最小差分編集（決定論的 4 条件組み立て）

1. **原型ごとの骨格構造**:
   各原型（`P2_U01`〜`P2_U08`）につき、以下の 5 要素を固定スキーマで定義する：
   - `base_segments`: 全 4 条件で 1 文字も変えない共通骨格セグメント列（`list[str]`、長さ $M \ge 1$）および明示的なスロット挿入順序 `assembly_order`（または既定順）
   - `information_slots`: `{"HIGH": str, "LOW": str}`（因子 I の差分のみを保持）
   - `emotion_slots`: `{"ON": str, "OFF": str}`（因子 D の差分のみを保持）
   - `fixed_question`: 全 4 条件で完全同一の末尾問いかけ文（`str`）
   - `truth_variants`: `{"ON": str, "OFF": str}`（`specs/prototypes_8_v3.json` の `shared_truth_d_on` / `shared_truth_d_off` と完全一致）
2. **決定論的組み立て規則（`scripts/stimulus_builder_v5.py`）**:
   - 4 条件（`C00_I_HIGH_D_OFF`, `C01_I_HIGH_D_ON`, `C10_I_LOW_D_OFF`, `C11_I_LOW_D_ON`）はすべて同一の骨格テンプレートから Python により決定論的に組み立てる。
   - **`I×D` 専用差分は構造的に禁止**（0 バイト）。
   - `C00` vs `C01` および `C10` vs `C11` は **`emotion_slots`（`OFF` vs `ON`）のみ** が異なり、他の全文字は完全一致する。
   - `C00` vs `C10` および `C01` vs `C11` は **`information_slots`（`HIGH` vs `LOW`）のみ** が異なり、他の全文字は完全一致する。
   - `puzzle` の文字数計算は前後空白除去・LF 正規化後の Unicode コードポイント数とする。

---

## 3. WP-AC: 文字数統制（構造的交互作用ゼロ保証）

全 8 原型・32 作品について、以下の文字数制約を `scripts/stimulus_builder_v5.py` が機械検証し、1 件でも違反があれば即拒否する：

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

## 4. WP-AD: 事実・命題対応（全 32 作品必須マッピング）

1. **操作チェック不変基準（Stage 3A 監査対象）**:
   - `new_factual_details_count (det) == 0`
   - `new_causal_facts_count (causal) == 0`
   - `decisive_atom_disclosed == false`
   - `emotion_causal_leak == false`
   - `I_HIGH`（`C00`, `C01`）：`high_info_elements_present_count == 1` かつ `low_info_omissions_all_absent == false`
   - `I_LOW`（`C10`, `C11`）：`high_info_elements_present_count == 0` かつ `low_info_omissions_all_absent == true`
2. **全 32 作品の命題対応表（`clause_to_approved_fact_mapping`）必須化**:
   各作品（または各原型×4 条件）について、以下の全必須フィールドを備えた対応表を必須とする：
   - `clause_id`（非空文字列、作品内一意）
   - `source_fact_id`（承認済み事実 ID または `STYLE_ONLY` 参照 ID、非空文字列）
   - `scope`（許可値：`COMMON` | `HIGH_ONLY` | `STYLE_ONLY` のみ）
   - `condition`（`C00_I_HIGH_D_OFF` | `C01_I_HIGH_D_ON` | `C10_I_LOW_D_OFF` | `C11_I_LOW_D_ON`）
   - `exact_span`（組み立て済み当該条件の `puzzle` 本文中に **完全一致部分文字列として実在すること**）
   - `semantic_change`（厳密 `bool`、`false` 必須）
   - `causal_hint_risk`（厳密 `bool`、`false` 必須）
   - `reviewer_decision`（`"PASS"` 必須）
   - さらに `I_LOW` 条件（`C10`, `C11`）で `scope == "HIGH_ONLY"` のエントリは禁止する。
3. **事後ホワイトリスト化の全面禁止**:
   - V4.2 で `det` 違反として検出された表現（取り付け・安堵・感謝・撮り直し機会等）を事後的にホワイトリスト化することを全面禁止する。

---

## 5. WP-AE: 因子 D の定義（D-B 複合操作の継承と主張範囲の限定）

- 因子 D は V3.9 / V4.2 と同一の **D-B 複合操作**（問題文の情緒的語調提示＋真相文 `shared_truth_d_on` / `shared_truth_d_off` の情緒提示）を継承する。
- 同一の D 水準内では、`I_HIGH` と `I_LOW` の間で真相文（`truth`）はバイト完全一致で共通とする（`C00 == C10 == shared_truth_d_off`、`C01 == C11 == shared_truth_d_on`）。
- D は問題文と真相文の複合操作であるため、実験結果の解釈において **「問題文単独の効果」とは主張しない** 旨を事前登録上の制約として明記する。

---

## 6. 二段階事前登録ゲート（Gate S0 → S1 → S2 → Gate E）

| ゲート | 内容・許可操作 | 上限・停止条件 |
|---|---|---|
| **Gate S0**（今回） | 設計固定・スキーマ定義・決定論的ビルダー（`stimulus_builder_v5.py`）・192 枠評価ランナー（`run_phase2_192_v5.py`）・Gate S0 検証器（`verify_phase2_lock_v5_s0.py`）・合成フィクスチャ回帰テスト（`test_phase2_v5_regression.py`）の確定。**最終 32 作品本文は未作成**。 | 本番 API 消費 `0` |
| **Gate S1**（刺激構築・監査） | 新規骨格から初期 1 セットを作成し、Stage 3A 独立監査（`prompts/v4/eval_stage3a_manipulation_check.md`）のみを実施。必要に応じ **最大 2 回まで修正可**（初期 1 セット＋修正最大 2 回＝計最大 3 ラウンド、全修正履歴を保存）。**解き手（Stage 2）試し解き・K 分類（Stage 3B）・Stage 4 評価による選別は 0 回（全面禁止）**。 | Stage 3A 独立監査上限 **96 API**（32 × 最大 3 ラウンド） |
| **Gate S2**（刺激確定ロック） | **8/8 原型・32/32 作品すべてが機械検証＋Stage 3A 独立監査で完全成立** した場合のみ固定刺激ロック JSON を発行し、32 作品それぞれの個別 SHA-256・骨格 SHA-256・全体 Bundle SHA-256 を固定する。1 原型でも不成立のまま上限到達した場合は停止し、Gate E へ進まない。 | **8/8 原型・32/32 作品完全成立必須**（N=7 許容なし） |
| **Gate E**（確認的評価 192 API） | Gate S2 承認済みの固定刺激ロック JSON を読み取り専用入力として、Stage 1 / Stage 3A を完全除去した専用 192 枠評価ランナー（`run_phase2_192_v5.py`）で本番 192 API を実行する。内訳：Stage 2A（32）＋Stage 2B（32）＋Stage 3B（64）＋Stage 4A（32）＋Stage 4B（32）＝ **192 API**。 | 累積上限 **192 API**（193 枠目を構造的拒否）。1 文字でも改変があれば送信前に `STIMULUS_LOCK_SHA256_MISMATCH` で即停止（予約 0・送信 0）。 |

---

## 7. 192 枠確認的評価ランナーの実行安全基盤（V4.2 完全継承）

`scripts/run_phase2_192_v5.py` は V4.2 ランナーの実行安全基盤をすべて無傷で継承する：
- 単一 `fd` OS 排他ロック（POSIX `fcntl.flock(LOCK_EX | LOCK_NB)` / Windows `msvcrt.locking(LK_NBLCK, 1)`、`st_nlink == 1`、`(st_dev, st_ino)` 実体不変検証）
- 外部予算原本（`--budget-checkpoint-path`）の全モード非破壊保護
- `experiment_instance_id`・`registered_run_ids`・4 者 `run_id` 一致照合（budget / attempted / terminal / result）
- 送信前の期待 payload・prompt 独立再構築検証（`PreSendIntegrityError` で予約 0・送信 0 停止）
- 匿名 ID 2 段階検証・`UNKNOWN` 再送禁止・Stage 間終端完了境界（`stage2a -> stage2b -> stage3b -> stage4a -> stage4b`）
- 固定刺激ロックファイルの事前完全性・SHA-256 検証（`STIMULUS_LOCK_SHA256_MISMATCH`）
- V3.9 / V4.0 / V4.1 / V4.2 旧系列 `experiment_id` の再開・解析混入の全面拒否
