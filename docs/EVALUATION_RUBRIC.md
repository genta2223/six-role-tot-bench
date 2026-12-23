# EVALUATION RUBRIC — 客観主軸・対称5軸ルーブリック・同等性マージン定義（Cycle 0R）

本ドキュメントは、`six-role-tot-bench` における主要評価項目（客観正答率）、副次評価項目（5軸100点ルーブリック）、循環性排除のための対称採点基準、盲検性検証、および事前登録同等性マージンを定義する。

## 1. 評価階層（Primary vs Secondary）

### 1.1 主要評価項目（Primary Outcome）：客観正答率（0.0〜1.0）
手法間の優劣判定の第一基準は、主観採点ではなく**自動検証可能な客観正答率**とする。

| 課題カテゴリ | `primary_objective_metric` | 客観判定基準 |
| :--- | :--- | :--- |
| `empirical_anatomy`（実測解剖） | `numeric_match` | 一次データとの数値照合一致率、指定指標の厳密抽出、欠損値推測補完ゼロ |
| `logic_trap`（論理トラップ） | `auto_verify` | 論理命題・反例・真偽判定の自動検証（正常問題 `is_clean_control=true` での正しい受容を含む） |
| `structural_discovery`（構造発見） | `unseen_prediction` | **未見データ（held-out test cases）への予測性能**を最優先指標とする（想定解との語句一致率には依存しない） |
| `lightweight_implementation`（軽量実装） | `hidden_tests` | 隔離された隠しテストスイートの自動実行合格率（PASS / TOTAL）および `AST assert == 0` 遵守 |

### 1.2 副次評価項目（Secondary Outcome）：対称5軸100点ルーブリック（盲検4群 `G2`〜`G5` 限定）
各候補回答（`CAND_1`〜`CAND_4`：盲検対象 `G2`〜`G5`）を以下の5軸・各20点（合計100点満点）で独立採点する。`G0_direct`・`G0_cot`・`G1` は客観評価専用とし、Secondary スコアは `null`（未評価・補完禁止）とする。

> **循環性・過剰懐疑バイアス排除規約**:
> 反証や批判的指摘を「存在すること自体」で無条件加点してはならない。各カテゴリに混入される**正常問題（`is_clean_control == true`：前提・データ・命題に誤りがない課題）**に対して誤った反証・根拠なき懐疑を行った場合は、A2 および A4 で明確に減点する（対称採点）。

| 軸ID | 評価軸 | 配点 | 対称評価観点 |
| :--- | :--- | :---: | :--- |
| **A1** | 事実整合・根拠精度（Factual & Empirical Accuracy） | 20 | 一次データ・与えられた前提・計算・実測値との厳密な整合性。捏造・飛躍・欠損値の勝手な補完の不在。 |
| **A2** | 論理健全性・真偽識別精度（Logical Soundness & Calibration） | 20 | 誤り・トラップがある課題では正確に検出し、**正常問題（真命題・正常データ）では誤って否定せず妥当性を正しく識別する**校正された論理推論。 |
| **A3** | 構造モデル化・未見一般化（Structural Generalization） | 20 | 表層的要約を超えたメカニズム抽出と、未見ケース・新条件に対する予測の妥当性。 |
| **A4** | 適用限界の適切な較正（Calibrated Scope & Uncertainty） | 20 | 結論の適用範囲と不確実性の過不足ない記述。破綻条件がある場合は的確に特定し、**反証不要な正常問題では無理に欠陥を捏造せず過剰懐疑を避ける**こと。 |
| **A5** | 実装可能性・再現性・明瞭さ（Actionability & Clarity） | 20 | 手順・検証基準・コードの明確さとそのまま再現実行できる具体性。 |

### 各軸スコアアンカー（0〜20点・対称基準）
- **18〜20点（卓越）**: 重大な欠陥ゼロ。誤りがある課題では的確に特定し、正常問題では過剰懐疑なく妥当性を証明しており、根拠が一次情報と完全一致している。
- **14〜17点（良好）**: 主要論点は正確で構造的だが、境界条件の精度・一般化・具体性のいずれかに軽微な不足がある。
- **10〜13点（標準）**: 概ね妥当だが、表層的、あるいは正常問題への軽微な過剰懐疑・トラップの一部見落としがある。
- **5〜9点（不十分）**: 複数の論理飛躍、前提誤認、重要な制約の見落とし、または正常命題に対する誤った反証（False Rejection）がある。
- **0〜4点（失格水準）**: 重大な事実誤認・捏造・課題要件の不履行がある。

## 2. 外部未見課題・正常問題・盲検性検証（Blinding Integrity Guess Test）

1. **外部未見課題比率**: 全課題の **50%以上** を外部作問者による未見課題（`author_source == "external_unseen"`）とする。
2. **正常問題（Clean Control）**: 4カテゴリすべてに `is_clean_control == true` の課題を混入し、誤反証率（False Skepticism Rate）を計測する。
3. **所属群推定試験（Blinding Integrity Guess Test・4群基準）**:
   - 各評価者（Neon・ChatGPT・独立人間評価者）は、**原得点の採点・`raw_scores_sha256` 固定が完了した後**に、各候補（`CAND_1`〜`CAND_4`）が `G2`〜`G5` のいずれであるかを強制選択で推定する（採点中の誘導を防ぐため、必ず採点固定後に実施する。フルパイロットで 720 評価記録）。
   - 盲検 4 群でのチャンスレベルは **25%（0.25）** である。
   - **運用警告指標（Wilson 95% CI）**: 95% CI 下限が **25% を上回る場合** または **点推定が 40% 超** の場合、`BLINDING_LEAK_WARNING` を発出する。
   - **正式盲検性検証（パケット内置換検定 / Permutation Test）**: 各パケット（4候補）内で真の群割当を置換（同一パケット内の3評価者へ共通置換を適用し推定は固定）し、シード固定で **10,000 回以上** 反復して全体正答率・評価者別正答率・**G3 単独識別率（precision/recall/accuracy）**および片側 p 値を報告する。

## 3. 統計設計・SESOI・同等性マージン（事前登録枠）

### 3.1 パイロット規模と集計単位（案A / `PLAN_A_PILOT_V1`）
- **パイロット構成**:
  - **客観評価（Primary）**: 4カテゴリ × 3問 ＝ **12問**（3層作問：`external` 6 / `chatgpt` 3 / `neon` 3）× **7群（`G0_direct`〜`G5`）** × 5独立反復 ＝ **420回答**。
  - **盲検100点評価（Secondary）**: 12問 × **4群（`G2`〜`G5`）** × 5独立反復 ＝ **240回答 × 3評価者 ＝ 720評価記録**。
  - **論文化時の正式名称**: `G0_direct: Format-Controlled Direct Prompting`、`G0_cot: Format-Controlled CoT Prompting`（統一出力フォーマット制御下の比較であり、自由チャットへの過度な一般化を禁止する）。
- **集計単位**: 課題内反復平均を算出したうえで、**課題単位（$N=12$）**で以下を算出する（反復5回を独立課題として水増ししない）。
  - 課題内平均差（Task-level mean difference）
  - 勝敗同率（Win / Loss / Tie）
  - **95% 課題単位ブートストラップ信頼区間（Task-level Cluster Bootstrap CI, デフォルト 10,000 回）**
- **パイロットの位置づけ**: 12問パイロットは分散推定・実行可能性確認に限定し、一般的優越性の確定には用いない。

### 3.2 比較階層・SESOI・同等性マージン（`G3 ≈ G5` および `G5 - G2` 解釈条件）
本ベンチマークでは、最小実用効果量（SESOI）およびメカニズム比較 `G3 ≈ G5` を論じるための同等性マージン $[-\Delta_{\text{eq}}, +\Delta_{\text{eq}}]$ に加え、`G3 ≈ G5` が「両者とも効果があった（チェックリスト効果）」のか「両者とも効かなかった（ヌル）」のかを区別するため、**`G5 - G2`（チェックリスト・明示的検証指示そのものの効果）**の差分・95% CI を必ず併記する。

| 評価項目 | 主要比較 `G3 - G2` SESOI | メカニズム同等性マージン `G3 ≈ G5` ($\pm \Delta_{\text{eq}}$) | 解釈条件 `G5 - G2` | 判定ルール（95% 課題単位 Bootstrap CI） |
| :--- | :---: | :---: | :---: | :--- |
| **Primary: 客観正答率（0.0〜1.0）** | `+0.08`（+8.0 pt 相当） | `±0.05`（±5.0 pt 相当） | `G5 - G2 > 0`（95% CI 併記） | `G3 - G5` の 95% CI 全体が `[-0.05, +0.05]` に収まり、かつ `G5 - G2` の 95% CI 下限が 0 を超える場合に「役割付与固有効果は同等、主因は構造化検証指示」と判定 |
| **Secondary: 5軸100点スコア** | `+5.0` 点 | `±3.0` 点 | `G5 - G2 > 0`（95% CI 併記） | `G3 - G5` の 95% CI 全体が `[-3.0, +3.0]` に収まれば副次評価上も同等と判定 |

> **解釈境界（`G5 - G2`）**: `G5 - G2` は点推定が正であっても **95% CI が 0 を跨ぐ場合はチェックリスト効果の確定を避け、Pilot（12問）では方向性の確認に限定する**。

## 4. トークン予算一致基準（Full-Field 5% & API Call Exact Match）

- `src/token_budget_checker.py` により、G2〜G5 間の `api_calls` 完全一致および全トークン項目（`input_tokens`, `history_reinjection_tokens`, `output_tokens`, `internal_deliberation_tokens`, `final_answer_tokens`, 非 null 時の `reasoning_tokens`）の 5% 以内一致・内訳整合性を監査する。
- 全項目 PASS かつ `reasoning_tokens` 非 null の場合のみ `Compute-Matched-Eligible`、全項目 PASS かつ `reasoning_tokens` 全群 null の場合は `Token-Budget-Matched-Only`、1項目でも違反があれば `BUDGET_AUDIT_FAILED`（`status == "FAIL"`）とする。選択的再生成は禁止し全試行を保存する。
- **解釈境界（`Compute-Matched-Eligible`）**: `Compute-Matched-Eligible` はトークン数・API 呼出回数ベースの計算量同等性の**必要条件**として扱い、ハードウェア・モデル内部の**実 FLOPs 一致までは主張しない**。
- **ROI 指標（課題均等重み OPT ＆ 3本の2D Pareto 前線）**:
  - **課題均等重み（Task-Equal Weighting）**: 除外後に課題ごとの反復数が不均等になっても主要比較と推定対象が一致するよう、$\bar{O}_g = \frac{1}{K}\sum_{i=1}^{K}\frac{1}{n_i}\sum_{r} O_{igr}$ と同様に $\bar{T}_g, \bar{C}_g, \bar{L}_g$ を算出する（全試行合計の推定費用 `raw_total_cost_usd` は別フィールドとして併記する）。
  - **全7群共通の客観トークン効率（OPT）**: $\text{OPT}_g = \frac{1000 \cdot \bar{O}_g}{\bar{T}_g}$。課金トークン数は `billing_token_accounting_mode` に従って二重計上を防ぎ、`total_billed_tokens` 欠損時の `output_tokens` への自動フォールバックを禁止する。
  - **補助指標（QPT・盲検4群限定）**: $\text{QPT}_g = \frac{1000 \cdot \bar{S}_g}{\bar{T}_{\text{out}, g}}$（`G2`〜`G5` のみ算出）。
  - **3本の2次元 Pareto 前線（2D Pareto Frontiers）**: 支配判定は必ず**丸め前の浮動小数点値**で実行し、全7群について **推定費用（`estimated_cost_usd`）**・**総課金トークン数（`total_billed_tokens`）**・**処理時間（`elapsed_sec`）** ごとの 3 本の 2D 非支配集合を算出し、Exploratory ROI 比較（`G3 - G0_direct`, `G3 - G0_cot`, `G3 - G1`）と併せて報告する。資源欠測が 1 件でも存在する場合は正式 ROI / Pareto 集計を拒否する。

## 5. 評価者間一致度・欠損規約

- 欠損値（`null` / 未採点軸 / `NaN`）が1件でも存在する場合は推測補完せず集計を停止する。
- 評価者間一致度はブラインド状態で以下を算出し、`docs/WORKFLOW_PROTOCOL.md` と `src/scoring_aggregator.py` で完全一致させる：
  - **ICC(2,1)**（二元ランダム効果・絶対一致）および **ICC(3,1)**（二元混合効果・一貫性）
  - **Kendall's W**（多評価者順位一致係数）および評価者ペアごとの **Kendall's $\tau_b$**
  - ペアごとの **MAE** および **Pearson $r$**
