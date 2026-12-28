# Preregistration: `FM48_FRONTIER_HEADROOM_PREREG_V1` (`FRONTIER_MATH_48`)

- **Suite ID**: `FRONTIER_MATH_48`
- **Preregistration ID**: `FM48_FRONTIER_HEADROOM_PREREG_V1`
- **Gate**: `GATE_A_DESIGN_LOCK`
- **隔離保管先**: `G:\マイドライブ\six-role-tot-bench-sealed\frontier_math_48\`（本番問題・参照解・匿名化鍵・生回答）

---

## 1. 対象モデル ＆ 比較アーム

| 区分 | モデル | 評価アーム |
|---|---|---|
| **Primary Model** | `gemini-4-helium` | `G0_LONG_COT`, `G3_SIX_ROLE_TOT`, `G5_ROLE_FREE_MATCHED` |
| **Comparison Model** | `gemini-3.5-flash` | `G0_LONG_COT`, `G3_SIX_ROLE_TOT` |

---

## 2. 課題構成（校正 24 ＋ 本番 48 ＋ 予備 16）

1. **独立校正セット（`n_calibration_tasks = 24`）**
   - 4 分野（`F1` 解析 / `F2` 線形代数 / `F3` 確率 / `F4` 組合せゲーム）× 2 探索構造（`B` 多経路 / `D` 深掘り）× 3 難易度（`L2 / L3 / L4`）各 1 問 ＝ 24 問。
   - 本番 48 問とは完全独立とし、**本番問題の選別への流用は厳禁**。
2. **本番評価セット（`n_primary_tasks = 48`）**
   - 4 分野 × 2 探索構造（8 セル）× 各 6 問（`Trap` 3 問 / `Clean` 3 問）＝ 48 問。
   - 3 作問元（`SourceA`, `SourceB`, `SourceC`）を完全交差で各 16 問配置。
3. **予備セット（`n_reserve_tasks = 16`）**
   - 8 セル × 予備 2 問 ＝ 16 問。
   - 数学的欠陥・重複・漏洩が確認された場合のみ事前固定順位で差替可。**得点・正答率を理由とする差替は完全禁止**。

---

## 3. 難易度校正規則（Calibration Target）

- **対象**：`gemini-4-helium` × `G0_LONG_COT`（24 問）
- **目標平均帯**：**55〜75 点**（目標中心 **55〜65 点**）、再校正は最大 1 回（追加 24 API）。

| 校正平均点 | 規定アクション |
|---|---|
| `> 85` | 難化再校正（`HARDEN_AND_RECALIBRATE`） |
| `75 < mean <= 85` | L3・L4 比率増加（`INCREASE_L3_L4_SHARE`） |
| `55 <= mean <= 75` | 難易度分布維持（`MAINTAIN_DISTRIBUTION`） |
| `40 <= mean < 55` | L2・L3 比率増加（`INCREASE_L2_L3_SHARE`） |
| `25 <= mean < 40` | 易化再校正（`EASE_AND_RECALIBRATE`） |
| `< 25` | 停止・再設計（`STOP_AND_REDESIGN`） |

---

## 4. 生成・採点仕様

- **生成設定**：`temperature = 0.3`、`generation_cap = 65536`（モデル受理確認後固定）、`repetitions = 1`、`technical_retry_limit = 2`、`exclude_truncation = false`（打ち切り回答の事後除外禁止）。
- **100 点満点採点ルーブリック**（原則 **80 点以上** を機械検算化）：
  - 最終値／分類：`20` 点
  - 構成／証拠（witness）：`20` 点
  - 核心補題／証明書（certificate）：`25` 点
  - 境界・例外処理：`15` 点
  - 証明完全性：`20` 点
- **2 指標保存**：全問で総合点 `S_full`（0〜100）と機械検算スコア `S_obj`（0〜100）を分離記録する。

---

## 5. 確認的統計計画 ＆ 頑健性監査

### 主検定（1 本・多重比較なし）
- **対象**：`gemini-4-helium` における `G3_SIX_ROLE_TOT − G0_LONG_COT`（$N = 48$ 問題単位ペア差）
- **検定**：対応あり両側 $t$ 検定（$\alpha = 0.05$、目標効果量 `+10.0` 点）および同等性マージン `±5.0` 点の TOST 併記。

### 副次検定（4 本・Holm-Bonferroni 補正）
1. `SEC_1`：Helium `G5_ROLE_FREE_MATCHED − G0_LONG_COT`（対応あり両側 $t$ 検定）
2. `SEC_2`：Helium `G3_SIX_ROLE_TOT − G5_ROLE_FREE_MATCHED`（対応あり両側 $t$ 検定）
3. `SEC_3`：Helium 探索構造交互作用 `(G3 − G0)_B − (G3 − G0)_D`（Welch 両側 $t$ 検定）
4. `SEC_4`：モデル間交互作用 $\Theta = (G3 - G0)_{\text{Helium}} - (G3 - G0)_{\text{Flash}}$（対応あり両側 $t$ 検定）

### 頑健性・上限接近監査
- **100 万回モンテカルロ符号反転両側検定**（固定 `seed = 20261228`）
- **層化 Bootstrap**、**LOTO / LODO / LOSO**、最大単一課題影響度 **`Influence_max`**
- **上限接近率 $U = (H + O) / C$ 警告基準**：直接打ち切り $\ge 10\%$、群間打ち切り差 $\ge 10\text{ pt}$、95% 超使用率 $\ge 25\%$。

---

## 6. 事前予測（P01〜P06）

| ID | 検証主題 | 大当たり条件（Jackpot） | 撤退条件（Retreat） |
|---|---|---|---|
| **P01** | 主効果（Helium `G3 − G0`） | 平均差 $\ge +10.0$, $p < 0.05$, 95% CI 下限 $> 0$, LOTO 符号安定 | `±5.0` TOST 成立（$p < 0.05$）または負の有意差 |
| **P02** | 役割効果 vs 手順効果 | `G3 − G5 > 0`（Holm $p < 0.05$） | `G5 − G0 >= G3 − G0` または `G3 − G5 <= 0` |
| **P03** | B 型 vs D 型交互作用 | Welch `(G3−G0)_B − (G3−G0)_D > 0`（Holm $p < 0.05$） | 交互作用 $\le 0$ または Holm $p \ge 0.05$ |
| **P04** | モデル間交互作用 $\Theta$ | $\Theta = (G3−G0)_{\text{Helium}} - (G3−G0)_{\text{Flash}} > 0$（Holm $p < 0.05$） | $\Theta \le 0$ または有意差なし |
| **P05** | 思考構成比シフト $\Delta p_H$ | 全 LOTO/LODO で $\Delta p_H < 0$ 再現 | $\Delta p_H \ge 0$ または符号不安定 |
| **P06** | `S_full` vs `S_obj` 整合 | 方向と有意性が `S_full` と `S_obj` で一致 | 機械検算 `S_obj` 限定で主結論が逆転 |

---

## 7. 計画 API コール数

- **Menu C（最小推奨：168 API）**：校正 Helium `G0`（24）＋ 本番 Helium `G0 / G3 / G5`（144）
- **Menu D（完全推奨：264 API）**：Menu C（168）＋ 比較 Flash `G0 / G3`（96）
