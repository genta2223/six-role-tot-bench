# JCREATIVE_01 Phase 1 Preregistration (`JCREATIVE_01_PHASE1_PREREG_V1`)

- **Suite ID**: `JCREATIVE_01`
- **Preregistration ID**: `JCREATIVE_01_PHASE1_PREREG_V1`
- **Created Date (UTC)**: `2026-12-28`
- **Study Classification**: `Exploratory Replication`

---

## 1. Scope & Exclusions

- 本実験は `FRONTIER_MATH_48` Stage P1 RED クローズ後の新規実験系列 `JCREATIVE_01` の Phase 1（`Exploratory Replication`）を事前登録・凍結するものである。
- **Phase 0 開発ラン**は開発・調整用であり、主要検定から完全に除外する。
- **`PROTO_S01_LOCKED`** は飽和対照として主要分析から除外する。

---

## 2. Tasks & Candidate Structure

- **独立課題数**: 16 課題（作問 2 系統均等：`SourceA` 8 問 / `SourceB` 8 問）
  - **漫才（8 課題）**: `M11`〜`M18`（`SourceA` 4 / `SourceB` 4）、候補数 **`K = 1`**
  - **俳句（4 課題）**: `H11`〜`H14`（`SourceA` 2 / `SourceB` 2）、候補数 **`K = 3`**
  - **川柳（4 課題）**: `K11`〜`K14`（`SourceA` 2 / `SourceB` 2）、候補数 **`K = 3`**
- **俳句・川柳の候補生成規則**: 順序固定・着眼点ラベル固定を撤廃し、意味的に独立した 3 候補を生成したうえで自己選択 1 句を最終作品として提出する。

---

## 3. Experimental Arms (Frozen V1)

1. **`G0_LONG_COT`（`G0_V1`）**: 単一推論者による自由長考ベースライン。
2. **`G3_SIX_ROLE_TOT`（`G3_V1` 凍結）**: 6 役割（Expert A/B/C + 助手 A/B/C）・4 ターン構造化討議。
3. **`G5_ROLE_FREE_MATCHED`（`G5_V1` 凍結）**: 6 観点（観点 A〜F）・4 段階構造化推論。`G3_V1` との差分は役割名・ペルソナ語の有無のみに厳密限定する（`prompts/arm_templates_v1.json` にて SHA-256 凍結・機械検証）。

---

## 4. Sampling, Replicates & Generation Settings

- **Model**: `gemini-4-helium`
- **Decoding**: `temperature = 0.3`, `max_output_tokens = 65536`
- **Replicates**:
  - 全 16 課題 × 1 回（48 API）
  - 事前固定 4 課題（`M11`, `M17`, `H11`, `K13`）のみ追加 1 回（12 API）
  - **合計：60 生成 API**（各群 20 回）

---

## 5. Statistical Analysis Plan & Metrics

- **主要比較**: **`G3_V1 vs G5_V1`**
- **副次比較**: `G3_V1 vs G0_V1`, `G5_V1 vs G0_V1`
- **独立分析単位**: 16 課題（反復課題 `M11`, `M17`, `H11`, `K13` は課題単位へ集約のうえ主検定を実施）
- **検定方向**: 二側（two-sided）
- **主要・副次指標**:
  - 課題単位ブラインド最終作品選好（`PreferenceAdvantage`）
  - 俳句・川柳：`BestOf3`, `MeanOf3`, `Selected`, `SelectionRegret`, `SelectionGain`, `Hit@1`
  - 漫才：8 項目構造コード類似度
  - 資源・コスト：`thinking_tokens`, `out_tokens`, `upper_cap_ratio`, 実費

---

## 6. Integrity Guards & Reserved Phase 2

- **凍結厳守**: Phase 1 終了まで `G3_V1`（および `G5_V1`, `G0_V1`）の改造を禁止する。
- **事後選別禁止**: 群間勝敗に基づく事後問題選別を禁止する。
- **後続 Phase 2 予約（`JCREATIVE_02_CROSS_SELECTOR`）**: Phase 1 で生成された俳句・川柳候補プールを再利用する独立選別実験（24〜48 API）を予約する。
