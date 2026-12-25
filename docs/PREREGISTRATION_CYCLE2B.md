# six-role-tot-bench — Cycle 2B 事前登録正本（PREREGISTRATION / DESIGN_V1）

- **Experiment ID**: `CYCLE_2B_INDEPENDENT_HOLDOUT`
- **Design Version**: `DESIGN_V1`
- **リポジトリ正本**: `https://github.com/genta2223/six-role-tot-bench`（ブランチ: `main`）
- **前提ベースライン**: Commit 12 封印済み検証基盤（非変更・非改変）
- **隔離・非公開管理**: 72 課題本文および採点器実体は次期クロスベンダー追試完了まで隔離非公開保持とする。

---

## 1. 実験目的・対象モデル・生成条件

独立ホールドアウト 72 課題において、役割付与付き 6-Role ToT（`G3_six_role_tot`）と役割なし指示一致 ToT（`G5_role_free_tot`）の客観性能差を、単一の事前登録済み確証的検定（Confirmatory Test）により検証する。

| 項目 | 固定仕様 |
|---|---|
| **対象モデル** | `gemini-3.5-flash-lite` |
| **名目出力トークン上限** | `max_output_tokens = 8192`（名目条件固定。SDK 返却トークン数が 8192 を超過してもクリップ禁止・生値記録） |
| **トークン・メタデータ保存** | `usage_metadata` 原値および使用 SDK バージョンを全試行保存。未測定値（例: `thinking_tokens = None`）の 0 埋めは完全禁止 |
| **サンプリング温度** | `temperature = 0.3` |
| **呼び出し独立性** | 全 432 呼び出し完全ステートレス（会話履歴・キャッシュの持ち越し禁止） |
| **比較群（2 群）** | 処置群: `G3_six_role_tot` vs 対照群: `G5_role_free_tot`（テンプレート許容差分監査を必須化） |

---

## 2. 課題設計（完全新規 72 課題 ＋ 予備構造設計票 24 件）

- **完全独立性**: 72 課題すべてが完全新規であり、72 個の一意な `source_family_id` を持つ（Cycle 1 既存 12 課題の再利用は **0 件**）。
- **直交 24 セル構造（4 カテゴリ × 2 属性 × 3 作問元 × 各 3 課題 ＝ 72 課題）**:
  - **4 カテゴリ**: `empirical_anatomy`, `logic_trap`, `structural_discovery`, `lightweight_implementation`
  - **2 属性**: `Trap`（`is_clean = false`）, `Clean`（`is_clean = true`）
  - **3 作問元**: `Source A`, `Source B`, `Source C`（各作問元 24 課題）
  - **8 層（4 カテゴリ × 2 属性）**: 各層 9 課題（各作問元 3 課題 × 3）
- **予備構造設計票**: 24 セル各 1 件 ＝ **24 件**を Phase A 時点で先行登録（除外発生時のみ固定順位に従って繰上げ）。
- **ラベル露出防止制約**: `logic_trap` は内部カテゴリ ID 互換用としてのみ使用し、Clean 課題の問題文・プロンプト・モデル入力文字列には一切露出させない。

---

## 3. 実行構成・無作為割付（432 評価スロット / 216 ペアブロック）

- **総評価スロット数**: 72 課題 × 2 群 × 3 反復 ＝ **432 スロット**（216 ペアブロック `(task_id, rep)`）。
- **課題単位独立公平コイン割付（`Z_i ∈ {0, 1}`）**:
  - 72 課題それぞれに独立な公平コイン `Z_i ~ Bernoulli(0.5)` を振る（**層内・全体での 0/1 バランス強制は完全禁止**）。
  - `Z_i = 0` の先行順：反復 1 `G3 → G5`、反復 2 `G5 → G3`、反復 3 `G3 → G5`
  - `Z_i = 1` の先行順：反復 1 `G5 → G3`、反復 2 `G3 → G5`、反復 3 `G5 → G3`
- **ブロック順序の独立無作為化**:
  - コイン用 RNG（`coin_seed`）とは完全に独立した RNG（`block_seed`）を用いて、全 216 ペアブロック `(task_id, rep)` の実行順を事前シャッフルし、`slot_idx = 1..432` を決定的に展開する。
  - マニフェスト生成スクリプト: `scripts/generate_cycle2b_manifest.py`（正規化 JSON の `manifest_sha256` を事前登録固定）。

---

## 4. 採点尺度 ＆ 単一主要仮説（Confirmatory, 1 件のみ）

- **採点尺度**: 各回答を **0〜100 の整数点**（`type(score) is int`, `0 <= score <= 100`）で決定的に自動採点する（小数点スコアの事後丸め・欠損補完は禁止）。
  - 最終提出領域抽出: `<<<FINAL_SUBMISSION>>>` 〜 `<<<END_FINAL_SUBMISSION>>>` の厳密 1 ペア一致（欠落・重複タグは即失格）。
- **課題差**: 各課題 $i \in \{1, \dots, 72\}$ について
  $$d_i = \sum_{r=1}^{3} S_{i,r}(\text{G3}) - \sum_{r=1}^{3} S_{i,r}(\text{G5}) \in [-300, 300] \cap \mathbb{Z}$$
- **帰無仮説（Sharp Null $H_0$）**:
  - 事前割付された全評価位置において、`G3_six_role_tot` と `G5_role_free_tot` の入れ替えは評価得点に一切影響しない。
- **主要推定対象（Primary Estimand）**:
  - 72 課題等重み平均差（0〜1 スケール正規化）:
    $$\Delta = \frac{\sum_{i=1}^{72} d_i}{72 \times 3 \times 100}$$
- **主要検定（Primary Confirmatory Test）**:
  - 課題単位独立公平コイン割付に基づく **両側 Exact Randomization Test**（1D 整数 DP、`scripts/dp_exact_test.py`）。
  - 有意水準: $\alpha = 0.05$。浮動小数点丸め誤差を排除するため、完全多倍長整数判定 **`20 * numerator <= denominator`**（同点事象は `abs(v) >= observed` で算入、`denominator = 2^72`）を採用する。

### 4.1 結果判定マトリクス（Confirmatory Decision Matrix）

| 判定ステータス | 成立条件 | 解釈 |
|---|---|---|
| `STRONG_REPLICATION` | 全 432 スロット完備かつ $\Delta \ge 0.15$ かつ `20 * numerator <= denominator` ($p \le 0.05$) | 役割付与効果の強い独立再現 |
| `POSITIVE_REPLICATION` | 全 432 スロット完備かつ $0 < \Delta < 0.15$ かつ `20 * numerator <= denominator` ($p \le 0.05$) | 統計的に有意な正の再現（中〜小効果） |
| `INCONCLUSIVE_POSITIVE` | 全 432 スロット完備かつ $\Delta > 0$ かつ $p > 0.05$ | 方向は正だが確証的棄却に至らず |
| `INCONCLUSIVE_NULL_OR_NEGATIVE` | 全 432 スロット完備かつ $\Delta \le 0$ かつ $p > 0.05$ | 帰無仮説棄却不能（差なし／負方向非有意） |
| `DIRECTIONAL_REFUTATION` | 全 432 スロット完備かつ $\Delta < 0$ かつ `20 * numerator <= denominator` ($p \le 0.05$) | G5 優位による有意な反証 |
| `INCOMPLETE` | 最大 3 試行後も未解決の API 欠損が残存（`INCOMPLETE_CONFIRMATORY_DATA`） | 確証判定を凍結し欠損感度幅のみ報告 |
| `INVALID` | 事前登録ロック・採点器 SHA-256・テンプレート監査・二段階ロックのいずれかに違反 | 実験結果無効（公開不可） |

---

## 5. 補助推論・探索的副次分析・頑健性検証

1. **補助区間推定（Auxiliary Confidence Intervals）**:
   - **8 層 Satterthwaite 近似 95% CI**: 層等重み分散 $v_h = s_h^2 / (H^2 n_h)$ から自由度 $\text{df}$ を算出。全層分散ゼロ等で自由度未定義時は `status = "NOT_ESTIMABLE"`（`ci_lower = None`, `ci_upper = None`、0 埋め禁止）。
   - **8 層維持 Stratified Bootstrap 95% CI**: 各層内復元抽出 100,000 回（固定 seed `20261225`）。
   - **Historical Mixture 感度分析**: Cycle 1 構成比（Trap $2/3$, Clean $1/3$）へ再重み付けした $\Delta_{\text{hist}} = \frac{2}{3}\Delta_{\text{Trap}} + \frac{1}{3}\Delta_{\text{Clean}}$。
2. **探索的副次検定族（Exploratory Secondary Family — 3 比較 Holm-Bonferroni 補正）**:
   - (1) Trap 内（36 課題）`G3 - G5`
   - (2) Clean 内（36 課題）`G3 - G5`
   - (3) Trap × Clean 交互作用（$\Delta_{\text{Trap}} - \Delta_{\text{Clean}}$）
3. **頑健性スイート（Leave-One-Out Suites）**:
   - **LOTO（71 課題）**: 1 課題除外（72 通り）
   - **LOCO（54 課題）**: 1 カテゴリ除外（4 通り）
   - **LOSO（48 課題）**: 1 作問元除外（3 通り）
   - **Leave-One-Stratum-Out（63 課題）**: 1 層除外（8 通り）

---

## 6. ブラインド作問・除外・再試行・二段階ロック規則

### 6.1 ブラインド作問フェーズ（Phase A〜D）
- **Phase A**: 3 作問元が構造設計票（本採用 72 ＋ 予備 24）を互いに非公開のまま先行提出。
- **Phase B**: 独立重複審査（`source_family_id` 類似性・既存 12 課題との非重複監査）。
- **Phase C**: セル内固定順位の確定と予備課題からの繰上げ規則適用。
- **Phase D**: 独立解答・採点器 QA 監査（`scripts/grade_common_v2.py` の `run_grader_qa` により 100 点模範解答・誤答・部分正答・境界・空入力・異常形式・2 回実行決定性を全 72 課題で PASS 確認）。

### 6.2 事前登録済み除外コード（許可される 8 種のみ）
`DUPLICATE_FAMILY`, `AMBIGUOUS_SPEC`, `INVALID_REFERENCE`, `GRADER_FAILURE`, `CATEGORY_MISMATCH`, `LEAKAGE`, `NON_ORIGINAL`, `UNSUPPORTED_RUNTIME`。上記 8 種以外の理由による課題除外・差し替えは禁止。

### 6.3 再試行規則（Retry Policy）
- **最大試行回数**: 1 スロットあたり **最大 3 試行**（`max_attempts = 3`）。
- **再試行許可条件**: HTTP `429`、`503`、一時的 `5xx`、ネットワーク／リクエストタイムアウトのみ。
- **再試行禁止条件**: `MAX_TOKENS` 到達、`TagOK` 失敗、誤答、安全性拒否（refusal）、課金上限超過。これらはそのまま記録し再生成しない。
- **未解決欠損**: 3 試行後も解決しないスロットが 1 件でも残存した場合は **`INCOMPLETE_CONFIRMATORY_DATA`** として確証的判定を `INCOMPLETE` に凍結する（欠損補完禁止）。

### 6.4 二段階ロック（Two-Stage Lock）
1. **Lock 1（Generation Lock）**: 全 432 スロットの原回答・`usage_metadata` 原値・SDK バージョン・再試行履歴を保存し SHA-256 固定。**中間得点閲覧・任意停止（peeking / optional stopping）は完全禁止**。
2. **Lock 2（Scoring Lock）**: 事前封印済み採点器（検証済みソースバイト列直接実行）により全 432 回答を 0〜100 整数点採点し、全得点ログの SHA-256 を固定。
3. **集計解禁**: Lock 1・Lock 2 の整合検証完了後にのみ、事前登録済み統計スクリプトを実行する。

---

## 7. 事前予測 6 件（`PRED-01`〜`PRED-06`）

| 予測 ID | 対象指標・仮説 | 大当たり条件（Strong Support） | 部分支持条件（Partial Support） | 撤退／反証条件（Refutation / Retreat） |
|---|---|---|---|---|
| `PRED-01` | 主要効果 $\Delta$（72 課題全体 `G3 - G5`） | $\Delta \ge +0.15$ かつ $p \le 0.05$ | $+0.05 \le \Delta < +0.15$ かつ $p \le 0.05$ | $\Delta \le 0$ または $p > 0.05$（特に $\Delta < 0, p \le 0.05$ は明確反証） |
| `PRED-02` | Trap 36 課題での優位性 $\Delta_{\text{Trap}}$ | $\Delta_{\text{Trap}} \ge +0.15$ かつ Holm $p \le 0.05$ | $+0.05 \le \Delta_{\text{Trap}} < +0.15$ かつ Holm $p \le 0.05$ | $\Delta_{\text{Trap}} \le 0$ または Holm $p > 0.05$ |
| `PRED-03` | Clean 36 課題での非劣化（誤反証抑制） | $\Delta_{\text{Clean}} \ge -0.02$（劣化なし〜改善） | $-0.05 \le \Delta_{\text{Clean}} < -0.02$ | $\Delta_{\text{Clean}} < -0.05$（役割付与による過剰懐疑・誤反証劣化） |
| `PRED-04` | Trap × Clean 交互作用（$\Delta_{\text{Trap}} - \Delta_{\text{Clean}}$） | 交互作用 $\ge +0.10$ かつ Holm $p \le 0.05$ | $+0.03 \le$ 交互作用 $< +0.10$（正方向一致） | 交互作用 $\le 0$（Trap 特異的利得が存在しない） |
| `PRED-05` | 作問元・カテゴリ頑健性（LOSO / LOCO） | 全 3 LOSO および全 4 LOCO で $\Delta > +0.05$ を維持 | 最小 LOSO / LOCO が $0 < \Delta \le +0.05$ | いずれかの LOSO または LOCO で $\Delta \le 0$（単一作問元・単一カテゴリ依存） |
| `PRED-06` | API 成功条件下の形式遵守率（`TagOK \| API OK`） | G3・G5 双方で `TagOK >= 98%` かつ群間差 $\le 2\text{pt}$ | 双方 `TagOK >= 95%` | いずれかの群で `TagOK < 95%` または群間差 $> 5\text{pt}$（形式崩壊による交絡） |

---

## 8. 次期クロスベンダー追試への接続（Holdout Protection）

- 本 72 課題の本文・正解・採点器実体は、次期クロスベンダー追試（Colab GPU 上のオープンウェイト 14B〜32B モデル群および他社商用フロンティアモデルでの評価）が完了するまで非公開隔離保持する。
- マニフェストスキーマ（`backend` / `model_id`）は `gemini` および `openai_compat` へ切替可能に設計済みであり、次期追試ではクロスベンダー交互作用
  $$\Psi = (\text{G3} - \text{G5})_{\text{Other}} - (\text{G3} - \text{G5})_{\text{Gemini}}$$
  を同一 72 課題・同一 0〜100 整数採点器上で直接評価する。
