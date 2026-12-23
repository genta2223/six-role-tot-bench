# PROMPT DESIGN NOTES — 実験群メタデータ（プロンプト本文からの完全分離）

本ドキュメントは、`prompts/g1_standard_tot.md` 〜 `prompts/g5_role_free_instruction_matched_tot.md` に対応する実験設計メタデータを集約する。
モデル投入時の情報漏洩・誘導バイアスを防ぐため、**実験群の役割・対照位置づけ・アブレーション意図はプロンプトファイル本文には一切記載せず、本ドキュメントのみで管理する。**

## 1. 5群設計マトリクス

| 群ID | プロンプトファイル | 手法名 | ターン数 | 役割付与 | 反証指示 | 実験上の位置づけ |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| **G1** | `prompts/g1_standard_tot.md` | Standard ToT（素朴版） | 1 | なし | 最小 | 単一ターン・ベースライン |
| **G2** | `prompts/g2_matched_4turn_tot.md` | Matched 4-Turn ToT | 4 | なし | 標準再点検 | **主要対照群**（トークン予算・ターン数一致） |
| **G3** | `prompts/g3_six_role_tot.md` | Six-Role ToT（6人ToT） | 4 | 6名（Expert 3 + 助手 3） | あり（助手C） | **提案手法**（役割分化＋守り50%/攻め50%＋反証） |
| **G4** | `prompts/g4_ablation_no_assistant_c.md` | Ablation: No Assistant C（5人版） | 4 | 5名（Expert 3 + 助手 2） | なし（助手C除去） | **副次アブレーション群**（反証・探索役の寄与分離） |
| **G5** | `prompts/g5_role_free_instruction_matched_tot.md` | Role-Free Instruction-Matched ToT | 4 | **なし** | **あり（G3と同一）** | **メカニズム対照群**（役割付与固有の効果を分離） |

## 2. 事前登録比較構造

1. **主要比較（Primary Comparison）**: `G3 - G2`
   - 構造化6人ToT全体の効果（トークン予算・4ターン構成を一致させた通常ToTに対する上乗せ）。
2. **メカニズム比較（Secondary / Mechanism Comparison）**: `G3 - G5`
   - `prompts/templates/g3_g5_shared_template.md` および `src/prompt_builder.py` により、役割・人格スロット以外の差分を 0 に固定したうえで、「人格・役割名と担当者割当」そのものが追加的効果をもたらすかを検証する。
   - `G3 ≈ G5`（同等性マージン内）かつ `G5 - G2 > 0` であれば、性能向上の主因はペルソナではなく構造化検証チェックリスト・反証指示にあると帰結する。
3. **チェックリスト効果検証（`G3 ≈ G5` 解釈条件）**: `G5 - G2`
   - 役割付与なしの明示的検証項目・反証指示そのものが通常 4 ターン ToT（G2）を上回るかを検証する。
4. **アブレーション比較（Secondary / Ablation Comparison）**: `G3 - G4`
   - 6名構成から助手C（反証・前提点検役）を除去した際の影響を測定する。

## 3. 「守り50%・攻め50%」の指示配分定義（Instructed Allocation）

G3 および G5 の Turn 1〜Turn 3 内部検討（`internal_deliberation_tokens`）において、プロンプト上の**指示配分（Instructed Allocation: 50% / 50%）**として以下の2軸を指定する（実測トークン配分を個別計測していない段階では、実測配分ではなく指示配分として区別する）。

- **守り（Defense, 約50%）**:
  - 厳密検証（数理・論理・仕様整合）
  - 反証チェック（暗黙の前提・論理トラップ・境界値・エッジケース確認）
  - 一次データ照合・欠損補完の禁止
  - **正常問題（`is_clean_control == true`）における誤反証・過剰懐疑の回避**
- **攻め（Offense, 約50%）**:
  - 非自明な仮説生成
  - 第一原理・構造モデル統合
  - 独立した別解探索
  - 異分野・異視点の導入および未見データへの一般化予測
