# Preregistration Amendment: `FM48_FRONTIER_HEADROOM_PREREG_V1_1_AMENDMENT`

- **Suite ID**: `FRONTIER_MATH_48`
- **Base Preregistration**: `FM48_FRONTIER_HEADROOM_PREREG_V1`（原本 V1 ファイルは履歴保全のため無変更で維持）
- **Amendment ID**: `FM48_FRONTIER_HEADROOM_PREREG_V1_1_AMENDMENT`
- **改訂日**: `2026-12-28`

---

## 1. 改訂の経緯と透明性宣言

本改訂は、Gate B Run 01（独立校正 24 問、`gemini-4-helium`、`G0_LONG_COT`、上限 `65,536` トークン）において以下の実測結果を得た後に実施する**事後的方法論改訂**である。

- 全体平均：`mean_S_full = 90.42`（`mean_S_obj = 90.96`）→ 公式判定：`> 85.0`（`HARDEN_AND_RECALIBRATE`）
- `FinishReason.STOP` 完走 21 問：**21 / 21 が 100.00 点満点**（純粋な数学的失点ゼロ）
- 直接打ち切り（`MAX_TOKENS`）：**3 / 24 = 12.5%**（警告閾値 10% 超過）
- 実質 95% 超上限消費：**4 / 24 = 16.67%**（`upper_cap_ratio > 0.95` の 2 問に加え、`thinking_tokens = 65536, out_tokens = None` の 2 問を含む）

本研究は旧 V1 への完全無修正準拠を主張しない。V1 原本・Run 01 結果・本改訂の差分をすべて公開することで、探索的開発ゲートと確認的実験の境界を明確化する。

---

## 2. 開発専用パイロット（`DEV_PILOT_04`）の位置付け

- **正式再校正の温存**：V1 に規定された正式再校正（`max_recalibration_rounds = 1`・24 問）は変更せず温存する。
- **工学的開発ゲートの新設**：正式再校正へ進む前の工学的開発ゲートとして、新規 4 問（逆向き作問・無誘導・検証非対称型・低記述負荷）からなる **`DEV_PILOT_04`** を 2 段階で新設する：
  - **Stage P1**：`G0_LONG_COT` のみ **4 API**（非飽和 STOP 完走および低打ち切り率の達成可能性を検証）
  - **Stage P2**：Stage P1 が **GREEN** の場合のみ実施。`G3_SIX_ROLE_TOT` / `G5_ROLE_FREE_MATCHED` の **8 API** による予算交絡・完走性確認（**数学的得点は本番仕様確定まで封印**し、問題ファミリー選択には一切用いない）
- **永久除外と全面公開**：`DEV_PILOT_04` の 4 問は、正式再校正 24 問および本番 48 問から**永久除外**し、結果・生ログは全件公開対象とする。

---

## 3. Stage P1 事前固定 Go / No-Go 基準

指標定義：
- `N_invalid`：重大な問題不成立件数
- `N_cut`：直接打ち切り（`MAX_TOKENS`）件数
- `M_all`：4 問全体の平均 `S_full`、`M_stop`：`STOP` 完走問の平均 `S_full`
- `N_substantial_loss`：`STOP` 完走かつ `S_full <= 80` の件数
- `N_partial`：`STOP` 完走かつ `30 <= S_full <= 79` の件数
- `N_perfect`：`S_full = 100` の件数
- `N_U95`：実質上限消費率 `U > 0.95` の件数、`U_median`：`U` の中央値

| 判定 | 事前固定条件 | 規定アクション |
|---|---|---|
| **GREEN** | **すべてを満たす**：`N_invalid = 0`, `N_cut = 0`, `40 <= M_all <= 75`, `N_substantial_loss >= 2`, `N_partial >= 1`, `N_perfect <= 2`, `N_U95 <= 1`, `U_median <= 0.85` | **Stage P2 へ進む** |
| **RED** | **いずれかに該当**：`N_cut >= 2` / 有効 `STOP` が全問 100 点 / `M_all > 85` / (`M_stop >= 90` かつ `N_substantial_loss <= 1`) / `M_all < 25` / 重大な問題不成立 / 全失点が打ち切り回答のみ | **正式再校正へ進まず停止・ピボット検討** |
| **AMBER** | 上記以外 | **既存回答の診断のみ実施（無制限の追加パイロットは禁止）** |

---

## 4. Stage P2 予算交絡確認基準

- **実施条件**：Stage P1 が **GREEN** の場合のみ実施（`G3` 4 API + `G5` 4 API = 8 API）。
- **RED 基準**：`G3` または `G5` のいずれか単一群で **打ち切り（`MAX_TOKENS`）が 2 件以上**、または **最終答案未提出が複数発生** した場合は **RED** とし、プロンプトおよび記述負荷を再設計する。
- **データ覗き見防止**：`G3` / `G5` の数学的得点は本番仕様確定まで封印し、**`G3` / `G5` の得点に基づく問題ファミリー選択は厳禁**とする。

---

## 5. 主要推定対象の明確化（BLOCKER B-04 / MAJOR M-07）

- **主要推定対象（Primary Estimand）**：同一モデル・同一単発 API 条件・同一 `65,536` トークン上限下における、**提出可能成果物品質（`S_full` および `S_obj`）に対するプロンプト介入の総合効果**と定義する。
- **TOST 解釈の厳格化**：「内部思考への吸収」は TOST 等価性検定によって直接証明された事実ではなく、**機序仮説（mechanistic hypothesis）**としてのみ扱う。TOST が直接主張し得るのは、固定予算 65,536 下における提出可能成果物品質の群間差が同等性マージン `[-5.0, +5.0]` 点以内に収まることである。

---

## 6. 付随するプロトコル・実装是正

1. **MAJOR M-09（`G5` 手順整合）**：`prompts/arm_templates.json` の `G5_ROLE_FREE_MATCHED` を `G3_SIX_ROLE_TOT` と第 1〜4 段階および 6 観点の粒度で完全一致させ、差分を「6 役割ペルソナ付与の有無のみ」に純化。
2. **MINOR m-01（`upper_cap_ratio` 集計バグ修正）**：`out_tokens is None` かつ `thinking_tokens is not None` の場合でも `(thinking_tokens + (out_tokens or 0)) / generation_cap` を算出し、`over_95pct_cap` に正しく計上するよう `run_fm48_calibration.py` および `fm48_stats.py` を修正。
