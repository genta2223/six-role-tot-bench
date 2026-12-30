# JCREATIVE_02 Phase 2: ウミガメ専用 2×2 要因分離実験 事前登録正本（V3・最終ロック候補）

- **プロジェクト**: `JCREATIVE_02`
- **フェーズ**: `Phase 2`（ウミガメのスープ専用・2×2 要因分離実験）
- **版数**: `V3`（独立再監査 `INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V2` の全 11 BLOCKER / 14 MAJOR / 8 MINOR 完全解消版）
- **実行アーキテクチャ**: `SHARED_WORKS_DUAL_SOLVER_BLIND_EVAL_256`（**予算方式 A：厳格 256 API 上限・再生成 0 回**）
- **隔離ポリシー**: Phase 3（人間評価・クラウド評価）のブラインド保護のため、Phase 3 関連ファイル・封印キー・スプレッドシートには一切アクセスしない。

---

## 1. 実験デザインと D-B 厳密定義

独立 8 原型（`P2_U01`〜`P2_U08`、4 類型 × 各 2 原型）に対し、情報開示量（Factor I: `I_HIGH` / `I_LOW`）と情緒表現（Factor D: `D_OFF` / `D_ON`）の 2×2 要因分離（計 32 作品）を実施する。

### D-B 厳密統制
- 全 4 条件で **事実・行為者・目的・因果構造・人物関係・真相文の命題一覧を 100% 固定** する。
- `D_ON` で変更してよいのは **情緒的表現・温かみのある語り口のみ** とし、新規の事実・動機・発話・人物反応の追加を禁止する。
- `shared_truth_d_off`（`C00`=`C10` バイト一致）と `shared_truth_d_on`（`C01`=`C11` バイト一致）の文字数差は全 8 原型で `±6` 文字以内（実測 `-3〜+4` 文字、正負混在）に統制済み。
- 文字数計算規則：Unicode コードポイント長（Python `len()`）、前後空白除去（`.strip()`）、改行 LF 正規化（`\n`）後に計測する。

---

## 2. 予算方式 A（厳格 256 API 上限・再生成 0 回）

| 実行順 | Stage | 役割 | モデル | API 数 |
|---:|---|---|---|---:|
| 1 | Stage 1 | 32 作品制御改稿（初回生成のみ・再生成 0 回） | `gemini-3.5-flash` | 32 |
| 2 | Stage 3A | Work Lock ゲート用盲検事実記録（操作確認・リーク検査） | `gemini-4-helium` | 32 |
| 3 | Stage 2A | 正解非開示・初期探索（主系解き手） | `gemini-3.5-flash` | 32 |
| 4 | Stage 2B | 正解非開示・初期探索（検証系解き手） | `gemini-4-helium` | 32 |
| 5 | Stage 3B | 盲検原子的中・質問品質採点（2A+2B ＝ 64 件、最終 K は決定木で機械確定） | `gemini-4-helium` | 64 |
| 6 | Stage 4A | 真相開示後 U0 品質評価（独立盲検・情緒言及ゼロ） | `gemini-4-helium` | 32 |
| 7 | Stage 4B | 情緒・温かさ U2 評価（独立盲検・U0 結果遮断） | `gemini-4-helium` | 32 |
| | **合計** | **厳格上限 `MAX_API_CALLS = 256`（再生成 API = 0、SDK 自動リトライ無効）** | | **256** |

- 実行設定：`temperature = 0.3`, `max_output_tokens = 4096`, `thinking_budget = 2048`（固定）、Stage 内乱数インターリーブ `seed = 20261230`、各呼び出しでモデルバージョン・終了理由・トークン使用量を保存。
- 全評価ステージの入力は `scripts/payload_sanitizer_v3.py` を経由し、Stage ごとに新規匿名 ID（`ANON_<12hex>`）を再発行・一意性検証したうえでホワイトリスト送信する。

---

## 3. Work Lock 機械判定ゲートと撤退規則

Stage 3A は盲検で事実記録（`puzzle_info_disclosure_score_1to5`, `puzzle_emotion_expression_score_1to5`, `truth_emotion_expression_score_1to5`, `decisive_atom_disclosed`, `new_factual_details_count`, `unauthorized_time_hint`, `unauthorized_domain_hint`, `question_target_preserved`, `high_info_elements_present_count`, `low_info_omissions_all_absent`, `emotion_causal_leak`, `logical_fairness_pass`）のみを出力し、合否判定は `scripts/work_lock_gate_v3.py` で機械確定する。

### 個別セル合格基準
- `core_truth_preserved == True`
- `required_clues_all_present == True`
- `new_causal_facts_count == 0` かつ `unauthorized_new_facts_count == 0`（`new_factual_details_count == 0` かつ `unauthorized_time_hint == False` かつ `unauthorized_domain_hint == False`）
- `emotion_causal_leak == False` かつ `decisive_atom_disclosed == False`
- `logical_fairness_pass == True` かつ `question_target_preserved == True`
- `I_HIGH` 条件：`high_info_elements_present_count == len(high_info_elements)`
- `I_LOW` 条件：`low_info_omissions_all_absent == True`
- 機械検査：`truth` の事前固定文字列バイト一致、問題文長 `190..250` 文字、同一原型内最大−最小差 `<= 35` 文字（`<= 20` 推奨）。

### 撤退判定（初回＝最終の単一母集団）
1. **D リーク過多（`P7_OPERATION_FAILED`）**: `D_ON` 16 作品中 **4 件以上（`>= 25%`）** で `emotion_causal_leak == True` の場合、確認的 2 要因分析全体を停止する。
2. **操作反転（`P7_OPERATION_FAILED`）**: `I_HIGH` 平均 `<= I_LOW` 平均（`puzzle_info_disclosure_score_1to5`）、または `D_ON` 平均 `<= D_OFF` 平均（`puzzle_emotion_expression_score_1to5`）の場合、確認的分析を停止する。
3. **有効原型不足（`STOP_INSUFFICIENT_PROTOTYPES`）**: `HOLD` セルを含む原型が **2 件以上**（有効原型 `n_valid <= 6`）の場合、確認的分析を停止する。
4. **絶対 K5 撤退と相対悪化 P5 の分離**: `I_LOW` の K5 率が `>= 37.5%`（`n=8` で `>= 12/32`、`n=7` で `>= 11/28`）の場合は `withdraw_low_due_to_absolute_k5 = True` として記録し、相対悪化判定 `pattern_P5_relative_deterioration` とは独立に報告する。

---

## 4. K0〜K5 決定論的決定木（優先順位 0〜7）

`scripts/k_classifier_v3.py` にて、LLM が出力した独立の原子的中フラグおよび質問品質 4 サブスコアから、以下の排他的・網羅的優先順位で一意に K コードを確定する（**第一仮説と第二仮説の原子和集合による合成 K0 は明示禁止**）：

- **0 (`INVALID`)**: スキーマ違反・欠測・空 `solver_log`
- **1 (`K0`)**: 単独対象仮説で全 `decisive_atom_ids` 充足かつ重大矛盾なし
- **2 (`K1`)**: 単独対象仮説で `>= ceil(len(decisive_atom_ids)/2)` 原子充足かつ単一 YES/NO 質問で残余確定可能
- **3 (`K5`)**: `K0`/`K1` 非該当かつ有効仮説・有効第一質問（`yes_no == 1` かつ合計 `>= 2`）のいずれも不成立
- **4 (`K2_GOOD`)**: `yes_no == 1`, 合計 `>= 4`, `premise_test >= 1`, `hypothesis_discrim >= 1`
- **5 (`K3`)**: `K2_GOOD` 未満で `yes_no == 1` かつ合計 `>= 3`
- **6 (`K2_WEAK`)**: 関連性ありだが `K3` 未満（合計 `1..2`、または `yes_no == 0` かつ合計 `>= 3`）
- **7 (`K4`)**: 無関連・誤前提固着（合計 `0`）

`PER = (count(K2_GOOD) + count(K3)) / valid_count`（`INVALID` は分母から除外し別計上）。

---

## 5. 統計解析計画（`scripts/stats_analyzer_v3.py`）

- **原型単位対応差の符号規約**（各有効原型 $p \in \{1,\dots,n_{\text{valid}}\}$）：
  - $\Delta_I[p] = \frac{(Y_{p,\text{C00}} + Y_{p,\text{C01}}) - (Y_{p,\text{C10}} + Y_{p,\text{C11}})}{2}$（`I_HIGH - I_LOW`）
  - $\Delta_D[p] = \frac{(Y_{p,\text{C01}} + Y_{p,\text{C11}}) - (Y_{p,\text{C00}} + Y_{p,\text{C10}})}{2}$（`D_ON - D_OFF`）
  - $\Delta_{ID}[p] = (Y_{p,\text{C01}} - Y_{p,\text{C00}}) - (Y_{p,\text{C11}} - Y_{p,\text{C10}})$（交互作用）
- **主検定**: 動的全列挙符号反転ランダム化検定（$2^{n_{\text{valid}}}$ 通り：`n=8` で 256、`n=7` で 128；帰無仮説下の符号対称性仮定に基づく両側正確 $p$ 値）。
- **多重性補正**: Primary 2 検定（`Factor I -> 瞬殺率 K0+K1`, `Factor D -> aha_satisfaction_1to5`）に Holm-Bonferroni 補正（$\alpha = 0.05$）。
- **信頼区間**: 原型ブロック Bootstrap（`100,000` 回、`seed = 20261230`、Percentile 95% CI）。
- **感度分析**:
  1. Leave-One-Prototype-Out（LOPO）
  2. `KNOWN_MECHANISM_NEW_SETTING` 2 原型（`P2_U07`, `P2_U08`）除外の探索的感度分析
  3. `K_best2` 感度分析および解き手モデル別（`gemini-3.5-flash` / `gemini-4-helium`）層別解析
- **人間 16 作品スポット監査**: 固定ソート順＋`random.Random(20261230)` で 8 原型×各 2 作品＝16 作品（4 条件×各 4 作品均等；K 分類 32 回答・4A 16 件・4B 16 件）を決定論的に層別抽出し、解き手別一致率と Cohen's $\kappa$（分母 0 で算出不能時は `null`＋理由明記）を報告する。
- **優先順位付き判定パターン**: `P7`（操作失敗）→ `P8`（解き手乖離）→ `P6`（交互作用）→ `P3`/`P5`（副作用・理不尽化）→ `P2`/`P4`/`P1` → `INCONCLUSIVE`。
