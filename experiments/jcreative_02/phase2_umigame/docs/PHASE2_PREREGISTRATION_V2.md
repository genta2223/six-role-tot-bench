# JCREATIVE_02 Phase 2: ウミガメ専用 2×2 要因分離実験 事前登録正本（V2・ロック候補）

- **プロジェクト**: `JCREATIVE_02`
- **フェーズ**: `Phase 2`（ウミガメのスープ専用・2×2 要因分離実験）
- **版数**: `V2`（独立 6 人 ToT 監査 `INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V1` の全 BLOCKER B-01〜B-11・MAJOR M-01〜M-15・MINOR m-01〜m-10 解消版）
- **実行アーキテクチャ**: `SHARED_WORKS_DUAL_SOLVER_BLIND_EVAL_256`（総計 **256 API**）
- **隔離ポリシー**: Phase 3（人間評価・クラウド評価）のブラインド保護のため、Phase 3 関連ファイル・封印キー・スプレッドシートには一切アクセスしない。

---

## 1. 実験デザインと D-B 定義の固定

独立 8 原型（`P2_U01`〜`P2_U08`、4 類型 × 各 2 原型：`misrecognition`, `role_reversal`, `time_lag`, `physical_constraint`）に対し、情報開示量（Factor I: `I_HIGH` / `I_LOW`）と情緒表現（Factor D: `D_OFF` / `D_ON`）の 2×2 要因分離（計 32 作品）を実施する。

### 要因 D の操作定義（`D-B` 統一）
- **全 4 条件で固定するもの**: 事実、行為者、目的、因果構造（`core_truth` / `world_state` / `causal_links`）、人物関係。
- **`D_ON` で変更してよいもの**: 情緒的表現・温かみのある語り口のみ。新規の事実・用途ヒント・時間ヒント・人物動機追加は一切禁止。
- **共通真相文の事前固定**:
  - `C00` と `C10` は `shared_truth_d_off` を 1 文字も改変せずバイト完全一致で出力する。
  - `C01` と `C11` は `shared_truth_d_on` を 1 文字も改変せずバイト完全一致で出力する。
  - 同一原型内の 4 条件間で問題文文字数差 20 文字以内を目標とする。

---

## 2. モデル配置と API 算術内訳（`SHARED_WORKS_DUAL_SOLVER_BLIND_EVAL_256`）

同一の 32 作品（Stage 1 生成・Work Lock 合格済み）に対し、2 世代の解き手（`gemini-3.5-flash` と `gemini-4-helium`）および完全盲検・独立コンテキストの評価器を適用する。

| 実行順 | Stage | 役割 | モデル | 入力（ホワイトリストのみ） | API 数 |
|---:|---|---|---|---|---:|
| 1 | **Stage 1** | 32 作品制御改稿 | `gemini-3.5-flash` | 原型仕様 + 条件テンプレート + 共通真相文 | 32 |
| 2 | **Stage 3A** | **Work Lock ゲート**（操作確認・リーク検査） | `gemini-4-helium` | `anonymous_id`, `puzzle`, `truth`, 原型チェックリスト（**条件ID・解き手ログ遮断**） | 32 |
| 3 | **Stage 2A** | 正解非開示・初期探索（主系解き手） | `gemini-3.5-flash` | `anonymous_id`, `puzzle` のみ | 32 |
| 4 | **Stage 2B** | 正解非開示・初期探索（検証系解き手） | `gemini-4-helium` | `anonymous_id`, `puzzle` のみ | 32 |
| 5 | **Stage 3B** | 盲検 K0〜K5 分類 ＆ 質問品質採点（2A+2B） | `gemini-4-helium` | `anonymous_id`, `puzzle`, `core_atoms`, 解き手ログ（**条件ID・Dシード・3A結果遮断**） | 64 |
| 6 | **Stage 4A** | 真相開示後 U0 品質評価（独立コール） | `gemini-4-helium` | `anonymous_id`, `puzzle`, `truth`（**温かさ・情緒・U2言及なし**） | 32 |
| 7 | **Stage 4B** | 情緒・温かさ U2 評価（独立コール） | `gemini-4-helium` | `anonymous_id`, `puzzle`, `truth`（**U0結果完全遮断**） | 32 |
| | **合計** | | | `32 + 32 + 32 + 32 + 64 + 32 + 32` | **256** |

- すべての評価ステージ（2A / 2B / 3A / 3B / 4A / 4B）は `scripts/payload_sanitizer.py` のホワイトリスト関数と新規ランダム匿名 ID のみを経由して入力を構築し、禁止キー（`condition_id`, `I_HIGH`, `I_LOW`, `D_ON`, `D_OFF`, `d_emotion_seed` 等）の混入を自動遮断する。

---

## 3. Work Lock ゲート、再生成・除外・保留規則（M-14）および人間スポット監査（M-10）

### Work Lock ゲート（Stage 1 終了後・Stage 2 開始前に必須通過）
1. **機械検査**:
   - `truth` が `shared_truth_d_off`（`C00`/`C10`）または `shared_truth_d_on`（`C01`/`C11`）とバイト完全一致。
   - 問題文長が 190〜250 文字、かつ同一原型内 4 条件の最大−最小文字数差が 20 文字以内（21〜35 文字は警告記録、36 文字以上は再生成対象）。
   - 文字コード UTF-8・LF 統一・禁止語（「伏線」「オチ」「実は〜だった」等）0 件。
2. **Stage 3A 盲検操作確認ゲート**:
   - 個別作品合格基準：`core_truth_preserved == true`, `required_clues_all_present == true`, `new_causal_facts_count == 0`, `emotion_causal_leak == false`, `logical_fairness_pass == true`, `work_lock_recommendation == "PASS"`。
   - 群レベル操作確認：`I_HIGH` 平均 > `I_LOW` 平均（`info_disclosure_score_1to5`）、`D_ON` 平均 > `D_OFF` 平均（`emotion_expression_score_1to5`）。

### 再生成・除外・保留規則（M-14）
- **再生成上限**: Work Lock 不合格のセルは最大 **2 回** まで再生成を許可する（試行回数・却下ログ・シードを全件保存）。
- **保留（`HOLD`）**: 2 回の再生成後も不合格のセルは `HOLD` と記録し、事後的な別原型への差し替えは禁止する。
- **除外・停止基準**: `HOLD` を含む原型は主解析（完全 2×2 ブロック）から除外し、感度分析でのみ参照する。`HOLD` を含む原型が **2 原型以上**（有効ブロック `< 7`）発生した場合は、Stage 2 開始前に実験を一時停止し監査へ戻す。

### 人間 16 件スポット監査（M-10）
- **固定抽出シード**: `seed = 20261230`
- **抽出仕様**: 8 原型から各 2 作品（計 16 作品）を層化抽出し、4 条件（`C00`, `C01`, `C10`, `C11`）が厳密に各 4 作品となるよう均等配分する。
- **盲検条件**: 人間監査者には `anonymous_id`, `puzzle`, `truth`, 必要に応じて `core_atoms` と解き手ログのみを提示し、条件 ID および AI の Stage 3A/3B/4A/4B 判定を遮断する。AI 判定との一致率（Cohen's $\kappa$ または完全一致率）を報告する。

---

## 4. 統計解析計画（事前固定）

- **推論単位**: **原型（`n = 8`）** を独立ブロックとする対応あり 2×2 計画（32 作品）。
- **主要評価項目（Primary Endpoints、2 項目）**:
  1. **Primary I（Factor I 主効果）**: 瞬殺率 **`K0 + K1`**（`K_primary` 基準、2 解き手平均を主指標とし、`gemini-3.5-flash` 単体・`gemini-4-helium` 単体・`K_best2` を事前指定感度分析として併記）。
  2. **Primary D（Factor D 主効果）**: 真相開示後納得感 **`aha_satisfaction_1to5`**（Stage 4A 独立コール）。
- **重要副次評価項目（Key Secondary）**:
  - **`PER`（Productive Exploration Rate）**: `K2_GOOD + K3` の割合（かつ `K5 == 0` を併記）。
  - `K5` 率（情報不足・探索不能率）、質問品質合計（0〜6 点）、Stage 4B `emotional_warmth_1to5`（情緒操作確認）。
- **多重性補正**: Primary 2 検定に対し **Holm-Bonferroni 法**（家族単位有意水準 $\alpha = 0.05$、両側）を適用する。
- **検定手法**:
  - 各原型 $p \in \{1,\dots,8\}$ で対応差 $\Delta_p$（主効果 I、主効果 D、交互作用 I×D）を算出。
  - **正確符号反転ランダム化検定（Exact Sign-Flip Randomization Test, $2^8 = 256$ 通り）** を主検定とし、Wilcoxon 符号順位検定・対応あり平均差・ブートストラップ 95% CI を併記。
  - **Leave-One-Prototype-Out（LOPO）感度分析**: 8 原型から 1 原型ずつ除外した 8 通りの推定値レンジを報告し、単一原型依存の有無を検証する。

---

## 5. 事前判定ルール表（P1〜P8）および撤退規則

| パターン ID | 判定区分 | 観測条件 | 解釈・次アクション |
|---|---|---|---|
| **P1** | D で温かさのみ上昇 | `D_ON > D_OFF` が Stage 4B 温かさのみで成立。`aha_satisfaction` と `K0+K1` は不変 | 要因 D-B は情緒印象のみを動かす独立要因。品質指標とは分離可能 |
| **P2** | D で納得感上昇＆瞬殺不変 | `D_ON` で `aha_satisfaction` が上昇し、`K0+K1` は増加しない | D-B 表現は難度を損なわず納得感を高める正の補強要因として採用 |
| **P3** | D で瞬殺上昇（過誘導） | `D_ON` で `K0+K1` が上昇し、`PER` が低下 | D-B 表現でも暗黙のヒント効果が発生。情緒制約の再設計が必要 |
| **P4** | 低開示で探索維持 | `I_LOW` で `K0+K1` が低下し、`PER`（`K2_GOOD+K3`）が維持・上昇、`K5` 増加なし | 低開示がフロンティアモデルの瞬殺を防ぎ、健全な探索を誘導する有効レバー |
| **P5** | 低開示で K5 増加（理不尽化） | `I_LOW` で `K5` が増加し、`aha_satisfaction`・`fairness` も低下 | `low_info_omissions` の過剰省略。必須手掛かり下限の再設計が必要 |
| **P6** | I × D 交互作用 | 交互作用項が顕著（例：`I_LOW × D_ON` で探索・納得感が最大、または `I_HIGH × D_ON` のみ瞬殺急増） | I と D は結合設計が必要。2×2 セル単位で最適点を決定 |
| **P7** | 操作確認失敗（無効実験） | Stage 3A で `I_HIGH <= I_LOW` または `D_ON <= D_OFF`、または `emotion_causal_leak >= 25%` | 実験操作が不成立のため仮説検証を中止し、生成プロンプト・原型を改訂 |
| **P8** | 解き手モデル乖離 | `gemini-3.5-flash` と `gemini-4-helium` で `K0+K1` または `PER` の符号・主要パターンが逆転 | モデル世代依存の効果として層別報告し、単一モデル一般化を禁止 |

### 撤退・中止規則（Stop / Withdrawal Rules）
1. **Work Lock 段階**: `HOLD` を含む原型が 2 原型以上（有効原型 `< 7`）となった場合、Stage 2 へ進まず中止。
2. **操作不成立（P7）**: Stage 3A の群差で `I_HIGH <= I_LOW` または `D_ON <= D_OFF` となった場合、主仮説検定は実施せず中止。
3. **因果リーク過多**: `D_ON` 16 作品中 4 作品以上（`>= 25%`）で `emotion_causal_leak == true` が検出された場合、D 要因の主解析を中止。
4. **理不尽化過多**: `I_LOW` 16 作品で両解き手平均 `K5 >= 37.5%` の場合、低開示設計の運用採用を撤回し P5 として記録。
