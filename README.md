# six-role-tot-bench

構造化6人ToT（Tree of Thoughts: Expert 3名＋助手3名・4ターン、`G3_six_role_tot`）と、トークン予算・ターン数・検証指示を厳密統制した役割なし対照群（`G5_role_free_tot` および `G0`〜`G4`）を比較検証するための完全再現可能ベンチマーク基盤・全公開データパッケージ。

- **研究フェーズ**: `PURE DISCOVERY`（論文化 `.tex` / `.pdf` の生成・コミット禁止）
- **対象リポジトリ**: `genta2223/six-role-tot-bench`
- **公開状態**: **Cycle 2B 事前登録独立ホールドアウト（72 課題・432 スロット）完走・全公開パッケージ化済み**（非公開隔離を解除し、72 課題 JSON・72 採点器・432 生回答・二段階ロック・統計レポートをすべて収録）
- **単一正本（SSOT）**: [docs/MASTER_SPECIFICATION.md](docs/MASTER_SPECIFICATION.md) / Cycle 2B 事前登録正本: [docs/PREREGISTRATION_CYCLE2B.md](docs/PREREGISTRATION_CYCLE2B.md)
- **統合技術レポート／論文ドラフト（V1・計 1,572 回答）**: [docs/PAPER_SIX_ROLE_TOT_V1.md](docs/PAPER_SIX_ROLE_TOT_V1.md)

---

## 1. 研究サイクル全体サマリー（Cycle 1 / Cycle 2A / Cycle 2B）

| サイクル | 規模・構成 | 位置づけ | 主な知見・ステータス |
| :--- | :--- | :--- | :--- |
| **Cycle 1** | 12 課題・7〜8 群・計 **900 回答**（`gemini-3.1-flash-lite` / `gemini-3.5-flash-lite`、`max_output_tokens=4096`） | 探索・世代スケーリング比較 | 初期 12 課題における `G0`〜`G6` の比較と、世代スケーリング下での `G3_six_role_tot` vs `G5_role_free_tot` 仮説抽出（Commit 12 封印ベースライン）。 |
| **Cycle 2A** | 12 課題・計 **240 回答**（条件統制・予算拡張検証） | 設計検証・予備確認 | 出力上限・形式遵守・テンプレート完全一致（スロット外 0 差分）の統制条件を確定し、事前登録設計（`DESIGN_V1`）へ接続。 |
| **Cycle 2B** | **完全新規 72 課題**（4 カテゴリ × 2 属性 × 3 作問元 × 3 課題）× 2 群 × 3 反復 ＝ **432 回答**（`gemini-3.5-flash-lite`, `max_output_tokens=8192`, `temperature=0.3`） | **事前登録済み確証的独立ホールドアウト**（`CYCLE_2B_INDEPENDENT_HOLDOUT` / `DESIGN_V1`） | **`POSITIVE_REPLICATION`** 達成：**G3 `56.62` vs G5 `42.14`（$\Delta = +14.48\text{pt}$, Exact $p = 0.00140$, 独立再採点 `mismatch = 0`）**。 |

---

## 2. Cycle 2B 確証的検証結果（全 432 スロット完備・`mismatch = 0`）

- **事前登録ロック**: [manifests/cycle2b_preregistration_lock.json](manifests/cycle2b_preregistration_lock.json)
- **詳細統計レポート**: [results/cycle2b_gemini-3_5-flash-lite/production/cycle2b_analysis_report.json](results/cycle2b_gemini-3_5-flash-lite/production/cycle2b_analysis_report.json) / [cycle2b_analysis_summary.md](results/cycle2b_gemini-3_5-flash-lite/production/cycle2b_analysis_summary.md)

### 2.1 主要確証検定（Primary Confirmatory Test — Exact 1D-DP Sign-Flip）

| 指標 | 値 |
| :--- | :--- |
| **判定ステータス（Decision Matrix）** | **`POSITIVE_REPLICATION`** |
| **G3 (`G3_six_role_tot`) 平均点 / TagOK / 平均出力トークン** | **56.62 / 100**（216 スロット） / `83.3%` / `2483.1 tok` |
| **G5 (`G5_role_free_tot`) 平均点 / TagOK / 平均出力トークン** | **42.14 / 100**（216 スロット） / `77.3%` / `2224.2 tok` |
| **主要効果 $\Delta = \text{G3} - \text{G5}$** | **`+0.144769`（`+14.48 pt`）**（`observed_sum = +3127 / 21600`） |
| **両側 Exact Randomization $p$ 値（1D 整数 DP）** | **`0.00140004`**（`6611509467519909888 / 2^72`, $\alpha=0.05$ 棄却） |
| **8 層 Satterthwaite 近似 95% CI** | `[+0.063742, +0.225795]`（`df = 58.41`） |
| **8 層維持 Stratified Bootstrap 95% CI**（`n_boot=100,000`, `seed=20261225`） | `[+0.070787, +0.220093]` |
| **Historical Mixture 感度分析**（Trap `2/3`, Clean `1/3`） | $\Delta_{\text{hist}} = +0.148272$（Exact $p = 0.001563$, 95% CI `[+0.070309, +0.227531]`） |

### 2.2 探索的副次検定族（3 比較 Holm-Bonferroni 補正）

| 比較 | 課題数 | 推定値（$\Delta$） | Raw Exact $p$ | Holm 補正後 $p$ | Holm 0.05 棄却 |
| :--- | ---: | ---: | ---: | ---: | :---: |
| **Trap 内**（`G3 - G5`） | 36 | `+0.155278` (`+15.53 pt`) | `0.013832` | **`0.041495`** | **True**（`PRED-02: STRONG_SUPPORT`） |
| **Clean 内**（`G3 - G5`） | 36 | `+0.134259` (`+13.43 pt`) | `0.043931` | `0.087861` | False（劣化なし・正方向改善） |
| **Trap × Clean 交互作用**（$\Delta_{\text{Trap}} - \Delta_{\text{Clean}}$） | 72 | `+0.021019` (`+2.10 pt`) | `0.824059` | `0.824059` | False（`PRED-04: REFUTATION_OR_RETREAT`） |

### 2.3 カテゴリ別ブレークダウン（各 18 課題）

| カテゴリ | 課題数 | $\Delta$ (`G3 - G5`) | Observed Sum | Exact $p$ 値 |
| :--- | ---: | ---: | ---: | ---: |
| `structural_discovery` | 18 | **`+0.365185`** (`+36.52 pt`) | `+1972` | **`0.000610`** |
| `empirical_anatomy` | 18 | **`+0.227778`** (`+22.78 pt`) | `+1230` | **`0.011475`** |
| `logic_trap` | 18 | `+0.025000` (`+2.50 pt`) | `+135` | `0.732422` |
| `lightweight_implementation` | 18 | `-0.038889` (`-3.89 pt`) | `-210` | `0.667236` |

### 2.4 作問元別ブレークダウン（各 24 課題）および Leave-One-Out 頑健性

| 作問元 | 課題数 | $\Delta$ (`G3 - G5`) | Observed Sum | Exact $p$ 値 |
| :--- | ---: | ---: | ---: | ---: |
| **Source A** | 24 | **`+0.219722`** (`+21.97 pt`) | `+1582` | **`0.004545`** |
| **Source B** | 24 | `+0.077083` (`+7.71 pt`) | `+555` | `0.396503` |
| **Source C** | 24 | `+0.137500` (`+13.75 pt`) | `+990` | `0.052734` |

- **Leave-One-Task-Out（LOTO, 71 課題）**: `min = +0.132723`（`SB_STR_C_01` 除外）〜 `max = +0.156197`（`SB_IMP_C_02` 除外）
- **Leave-One-Category-Out（LOCO, 54 課題）**: `min = +0.071296`（`structural_discovery` 除外）〜 `max = +0.205988`（`lightweight_implementation` 除外）
- **Leave-One-Source-Out（LOSO, 48 課題）**: `min = +0.107292`（`Source A` 除外）〜 `max = +0.178611`（`Source B` 除外）
- **Leave-One-Stratum-Out（63 課題）**: `min = +0.112804`（`structural_discovery::Clean` 除外）〜 `max = +0.185556`（`lightweight_implementation::Clean` 除外）

---

## 3. オフライン完全再現手順（API キー不要・誰でも再検証可能）

本リポジトリをクローン後、**LLM API キーを一切設定せず**ローカル Python 標準環境のみで、72 課題封印スイートの暗号検証・432 生回答の隔離サブプロセス独立再採点・全統計検定の再計算を再現できます。

```bash
# 1. 公開 72 課題スイート（144 ファイル + Master 2 ファイル）の SHA-256 封印検証
python colab/run_cycle2b_432.py \
  --suite-dir datasets/suite_v2 \
  --lock-file manifests/cycle2b_preregistration_lock.json \
  --output-dir results/cycle2b_gemini-3_5-flash-lite \
  --mode verify-seal

# 2. 二段階ロック照合 ＋ 全 432 生回答の隔離サブプロセス再採点（mismatch=0）＋ 厳密 DP・Holm・Bootstrap 再解析
python colab/run_cycle2b_432.py \
  --suite-dir datasets/suite_v2 \
  --lock-file manifests/cycle2b_preregistration_lock.json \
  --output-dir results/cycle2b_gemini-3_5-flash-lite \
  --mode analyze
```

---

## 4. 科学ガード規約（厳守）

1. **`AST assert == 0`**: 全 `.py` ファイル（72 課題の公開採点器を含む）で `assert` 文を禁止し、明示的例外または検証レポートを返す。
2. **SHA-256 マニフェスト検証**: 全データ・設定・スクリプト・結果ファイルに対して `manifests/sha256_manifest.json` による 100% 双方向整合性検証を通す。
3. **欠損値の推測補完禁止**: 欠損した採点・トークン計測値・客観スコアの推測補完や `thinking_tokens=None` の 0 埋めを禁止する。
4. **二段階不変ロック（Generation Lock → Scoring Lock）**: 432 回答の生成完了を `O_EXCL` で不変封印してから隔離サブプロセス（認証環境変数完全除去・`python -B -I`）で採点し、両ロックの整合検証後にのみ確証的統計解析を実行する。
5. **テンプレート完全一致（スロット外 0 差分）**: `src/prompt_builder.py --verify` により `G3` と `G5` の構造・検証指示の対称性を機械保証する。

---

## 5. ディレクトリ構成

```text
six-role-tot-bench/
├── README.md
├── datasets/
│   └── suite_v2/                                    # 公開 72 課題スイート（144 ファイル + Master 2 ファイル）
│       ├── suite_v2_sealed_manifest.json
│       ├── suite_v2_SHA256SUMS.txt
│       ├── source_a/                                # Source A（24 課題 JSON + 24 採点器）
│       ├── source_b/                                # Source B（24 課題 JSON + 24 採点器）
│       └── source_c/                                # Source C（24 課題 JSON + 24 採点器）
├── results/
│   └── cycle2b_gemini-3_5-flash-lite/
│       └── production/                              # Cycle 2B 本番 432 スロット全成果物（原本バイト保持）
│           ├── cycle2b_schedule_432.json            # 確定 432 スロット無作為割付スケジュール
│           ├── cycle2b_attempt_log.jsonl            # 全 API 試行状態遷移ログ（STARTED/SUCCESS 等）
│           ├── cycle2b_generations_432.jsonl        # 全 432 生回答・usage_metadata 原値
│           ├── cycle2b_generation_lock.json         # Stage-1 Generation Lock
│           ├── cycle2b_scores_432.jsonl             # 全 432 隔離サブプロセス採点ログ（0-100 整数）
│           ├── cycle2b_scoring_lock.json            # Stage-2 Scoring Lock
│           ├── cycle2b_run_status.json              # 実行完了ステータス
│           ├── cycle2b_analysis_report.json         # 統計解析レポート（JSON）
│           └── cycle2b_analysis_summary.md          # 統計解析サマリー（Markdown）
├── manifests/
│   ├── cycle2b_preregistration_lock.json            # Cycle 2B 事前登録ロック（DESIGN_V1）
│   └── sha256_manifest.json                         # リポジトリ全体 SHA-256 マニフェスト
├── docs/
│   ├── PAPER_SIX_ROLE_TOT_V1.md                     # Cycle 1/2A/2B（計 1,572 回答）統合技術レポート／論文ドラフト V1
│   ├── MASTER_SPECIFICATION.md                      # 共通マスター仕様書（SSOT）
│   ├── PREREGISTRATION_CYCLE2B.md                   # Cycle 2B 事前登録正本（DESIGN_V1）
│   ├── WORKFLOW_PROTOCOL.md
│   ├── EVALUATION_RUBRIC.md
│   └── PROMPT_DESIGN_NOTES.md
├── colab/
│   ├── colab_verify_pilot.py                        # Cycle 1 クリーンルーム封印・監査・開示照合
│   └── run_cycle2b_432.py                           # Cycle 2B 432 スロット封印検証・実行・隔離採点・解析 CLI
├── scripts/
│   ├── dp_exact_test.py                             # 厳密 1D 整数 DP 符号反転検定・Satterthwaite/Bootstrap CI・LOO
│   ├── generate_cycle2b_manifest.py                 # 72 独立公平コイン・216 ペアブロック割付生成器
│   ├── grade_common_v2.py                           # 厳密提出抽出・整数スコア検証・決定性 QA
│   └── analyze_generations.py                       # 世代間比較統計スクリプト
├── prompts/                                         # G0〜G6 純粋プロンプト本文＋G3/G5 共通テンプレート
├── src/                                             # コア検証・匿名化・予算監査・マニフェスト監査基盤
├── schemas/                                         # JSON スキーマ
└── tests/                                           # 全 142 単体・敵対的回帰・E2E テスト
```

---

## 6. リポジトリ全体監査・テスト手順

```powershell
# 1. G3/G5 共通テンプレート整合検証
python src/prompt_builder.py --verify

# 2. 全単体・敵対的回帰・E2E テスト実行（unittest / pytest）
python -m unittest discover -s tests -v
python -m pytest -v tests/test_pipeline_integrity.py

# 3. 科学ガード一括監査（AST assert == 0, .tex/.pdf == 0, SHA-256 100% 一致）
python src/manifest_audit.py --verify
```
