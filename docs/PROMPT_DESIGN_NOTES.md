# PROMPT DESIGN NOTES — 案A 7群設計メタデータ（プロンプト本文からの完全分離）

本ドキュメントは、`prompts/g0_direct.md` 〜 `prompts/g5_role_free_instruction_matched_tot.md` に対応する実験設計メタデータを集約する。
モデル投入時の情報漏洩・誘導バイアスを防ぐため、**実験群の役割・対照位置づけ・アブレーション意図はプロンプトファイル本文には一切記載せず、本ドキュメントのみで管理する。**

## 1. 案A 7群設計マトリクス（客観7群・盲検4群）

全7群でモデル・温度・課題・最終成果物の統一フォーマットを同一とし、不自然な短文強制や予算消化強制を禁止する。

| 群ID | プロンプトファイル | 手法名 | ターン数 | 客観評価（Primary） | 盲検100点（Secondary） | 予算監査区分 | 実験上の位置づけ |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| **G0_direct** | `prompts/g0_direct.md` | **Format-Controlled Direct Prompting** | 1 | 対象 | 非対象（`null`・補完禁止） | Unmatched Efficiency Baseline | 直接回答ベースライン（自由チャットへの過度な一般化禁止） |
| **G0_cot** | `prompts/g0_cot.md` | **Format-Controlled CoT Prompting** | 1 | 対象 | 非対象（`null`・補完禁止） | Unmatched Efficiency Baseline | 段階的推論ベースライン（自由チャットへの過度な一般化禁止） |
| **G1** | `prompts/g1_standard_tot.md` | Standard ToT（素朴版） | 1 | 対象 | 非対象（`null`・補完禁止） | Unmatched Efficiency Baseline | 単一ターン素朴 ToT（ROI比較） |
| **G2** | `prompts/g2_matched_4turn_tot.md` | Matched 4-Turn ToT | 4 | 対象 | **対象（4群盲検）** | **Budget-Matched（5%・API一致）** | **主要対照群**（`G3 - G2`） |
| **G3** | `prompts/g3_six_role_tot.md` | Six-Role ToT（6人ToT） | 4 | 対象 | **対象（4群盲検）** | **Budget-Matched（5%・API一致）** | **提案手法**（役割分化＋指示配分50/50） |
| **G4** | `prompts/g4_ablation_no_assistant_c.md` | Ablation: No Assistant C（5人版） | 4 | 対象 | **対象（4群盲検）** | **Budget-Matched（5%・API一致）** | **副次アブレーション**（`G3 - G4`） |
| **G5** | `prompts/g5_role_free_instruction_matched_tot.md` | Role-Free Instruction-Matched ToT | 4 | 対象 | **対象（4群盲検）** | **Budget-Matched（5%・API一致）** | **メカニズム対照群**（`G3 - G5`） |

## 2. 事前登録比較構造

1. **主要比較（Primary Comparison）**: `G3 - G2`
   - 構造化6人ToT全体の効果（予算・4ターン・API呼出回数を一致させた通常ToTに対する上乗せ）。
2. **メカニズム比較（Mechanism Comparison）**: `G3 - G5`
   - `prompts/templates/g3_g5_shared_template.md` および `src/prompt_builder.py` により、役割・人格スロット以外の差分を 0 に固定したうえで、「人格・役割名と担当者割当」そのものが追加的効果をもたらすかを検証する。
   - `G3 ≈ G5`（95% CI が同等性マージン内）かつ **`G5 - G2` の 95% CI 下限が 0 を超える場合** に、「役割付与固有効果は実用上同等であり、主因は構造化検証チェックリスト・反証指示にある」と帰結する。
3. **チェックリスト効果検証（`G3 ≈ G5` 解釈条件）**: `G5 - G2`
   - 役割付与なしの明示的検証項目・反証指示そのものが通常 4 ターン ToT（G2）を上回るかを検証する。
   - **解釈境界**: 点推定が正であっても **95% CI が 0 を跨ぐ場合はチェックリスト効果の確定を避け、Pilot（12問）では方向性の確認に限定する**。
4. **アブレーション比較（Ablation Comparison）**: `G3 - G4`
   - 6名構成から助手C（反証・前提点検役）を除去した際の影響を測定する。
5. **探索的 ROI 副次比較（Exploratory ROI Secondary / 客観主軸＋Pareto 前線）**: `G3 - G0_direct`, `G3 - G0_cot`, `G3 - G1`
   - 4ターン多段探索が単一ターン基本手法に対して実コスト（`estimated_cost_usd`）・総トークン・処理時間に見合う客観精度向上をもたらすかを、OPT および Pareto 前線で評価する。

## 3. 「守り50%・攻め50%」の指示配分定義（Instructed Allocation）

G3 および G5 の Turn 1〜Turn 3 内部検討（`internal_deliberation_tokens`）において、プロンプト上の**指示配分（Instructed Allocation: 50% / 50%）**として以下の2軸を指定する（実測トークン配分を個別計測していない段階では、実測配分ではなく指示配分として区別する）。

- **守り（Defense, 指示配分 約50%）**:
  - 厳密検証（数理・論理・仕様整合）
  - 反証チェック（多数派合意・暗黙の前提・論理トラップ・境界値・エッジケース確認）
  - 一次データ照合・欠損補完の禁止
  - **正常問題（`is_clean_control == true`）における誤反証・過剰懐疑の回避**
- **攻め（Offense, 指示配分 約50%）**:
  - 非自明な仮説生成
  - 第一原理・構造モデル統合
  - 独立した別解探索
  - 異分野・異視点の導入および未見データへの一般化予測
