# six-role-tot-bench

構造化6人ToT（Tree of Thoughts: Expert 3名＋助手3名・4ターン）と、トークン予算・ターン数・検証指示を厳密統制した対照群（G1〜G5）を比較検証するためのベンチマーク基盤。

- **研究フェーズ**: `PURE DISCOVERY`（論文化 `.tex` / `.pdf` の生成・コミット禁止）
- **対象リポジトリ**: `genta2223/six-role-tot-bench`
- **現在サイクル**: Commit 6（`PLAN_A_PILOT_V1`・`C5-FIX-01`〜`06`・`C1-A`〜`D` 事前登録コード完全化・SSOT マスター仕様書整備）
- **単一正本（SSOT）**: [docs/MASTER_SPECIFICATION.md](docs/MASTER_SPECIFICATION.md)

## 1. 研究目的と案A 7群比較設計

「6人ToT（G3）の性能向上は、単なるトークン増量・多ターン化（G2）を超えるか。さらに、その効果は**検証チェックリスト・反証指示（G5）**によるものか、それとも**人格・役割付与（G3 − G5）**固有の効果なのか。また、単一ターン基本手法（`G0_direct`, `G0_cot`, `G1`）に対して実コスト・時間に見合う ROI（OPT・Pareto 前線）を持つか」を、客観正答率を主要評価項目として検証する。

| 群ID | 手法名 | 評価層 | 予算監査区分 | 比較上の役割 |
| :--- | :--- | :--- | :--- | :--- |
| **G0_direct** | Format-Controlled Direct Prompting | 客観のみ | Unmatched Efficiency Baseline | 探索的 ROI 比較（`G3 - G0_direct`・自由チャット一般化禁止） |
| **G0_cot** | Format-Controlled CoT Prompting | 客観のみ | Unmatched Efficiency Baseline | 探索的 ROI 比較（`G3 - G0_cot`・自由チャット一般化禁止） |
| **G1** | Standard ToT（素朴版） | 客観のみ | Unmatched Efficiency Baseline | 探索的 ROI 比較（`G3 - G1`） |
| **G2** | Matched 4-Turn ToT | 客観＋盲検4群 | Budget-Matched（5%・API一致） | **主要対照群**（`G3 - G2`） |
| **G3** | Six-Role ToT | 客観＋盲検4群 | Budget-Matched（5%・API一致） | **提案手法** |
| **G4** | Ablation (No Assistant C) | 客観＋盲検4群 | Budget-Matched（5%・API一致） | **副次アブレーション**（`G3 - G4`） |
| **G5** | Role-Free Instruction-Matched ToT | 客観＋盲検4群 | Budget-Matched（5%・API一致） | **メカニズム対照群**（`G3 - G5`, `G5 - G2`） |

※実験群メタデータは [docs/PROMPT_DESIGN_NOTES.md](docs/PROMPT_DESIGN_NOTES.md) に完全分離し、`prompts/*.md` にはモデル投入用の純粋なプロンプト本文のみを収録しています。

## 2. 科学ガード規約（厳守）

1. **`AST assert == 0`**: 全 `.py` ファイルで `assert` 文を禁止し、明示的例外または検証レポートを返す。
2. **SHA-256 マニフェスト検証**: 全データ・設定・スクリプト・結果ファイルに対して `manifests/sha256_manifest.json` による 100% 双方向整合性検証を通す。
3. **欠損値の推測補完禁止**: 欠損した採点・トークン計測値・客観スコアの推測補完を禁止する（`reasoning_tokens` が観測不可な場合のみ `null` 許容とし、主張を `Token-Budget-Matched` に限定）。
4. **事前登録ロック & アンブラインド前ロック**: 実験前の課題・ルーブリック・SESOI・同等性マージン固定に加え、群解除前に `pre_unblind_lock.json` の検証を強制する。
5. **完全匿名化（Blinding）**: `(task_id, replication_id)` ごとの独立秘密シードで `CAND_1`〜`CAND_5` へ置換し、Leakage Detector で手法・役割識別語 0 語を強制する。

## 3. ディレクトリ構成

```text
six-role-tot-bench/
├── README.md
├── docs/
│   ├── MASTER_SPECIFICATION.md        # 全員共有マスター仕様書（Single Source of Truth / SSOT）
│   ├── WORKFLOW_PROTOCOL.md           # 実行・分離予算監査・独立評価・統計・前ロックプロトコル
│   ├── EVALUATION_RUBRIC.md           # 客観主軸・対称5軸ルーブリック・SESOI・同等性マージン
│   └── PROMPT_DESIGN_NOTES.md         # 5群設計メタデータ（prompts/*.md からの完全分離先）
├── colab/
│   └── colab_verify_pilot.py          # Colab CPU クリーンルーム封印・監査・開示照合（C1-D）
├── prompts/
│   ├── templates/
│   │   └── g3_g5_shared_template.md   # G3/G5 共通テンプレート（スロット外差分0を強制）
│   ├── g0_direct.md                   # G0_direct 純粋プロンプト本文
│   ├── g0_cot.md                      # G0_cot 純粋プロンプト本文
│   ├── g1_standard_tot.md             # G1 純粋プロンプト本文
│   ├── g2_matched_4turn_tot.md        # G2 純粋プロンプト本文
│   ├── g3_six_role_tot.md             # G3 純粋プロンプト本文（指示配分: 守り50%・攻め50%）
│   ├── g4_ablation_no_assistant_c.md  # G4 純粋プロンプト本文
│   └── g5_role_free_instruction_matched_tot.md  # G5 純粋プロンプト本文（共通テンプレート生成）
├── benchmarks/
│   └── tasks_schema.json              # 4カテゴリ＋正常問題・外部未見・客観主軸スキーマ
├── schemas/
│   └── claude_spot_audit_schema.json  # Claude 抜き打ち監査官（audit_only）スキーマ
├── src/
│   ├── sealed_commitment.py           # SHA256_DOMAIN_NONCE_RAW_BYTES 公開/非公開コミットメント＆開示照合
│   ├── prompt_builder.py              # G3/G5 共通テンプレート生成・スロット外0差分検証
│   ├── task_validator.py              # 3層作問（外部6/ChatGPT3/Neon3）・交差配置バリデータ
│   ├── anonymizer.py                  # フェンス境界含む1バイトVerbatim保護・4群盲検・独立秘密シード
│   ├── token_budget_checker.py        # PLAN_A_PILOT_V1・論理ターン固定・課金モード・全7群コスト/時間監査
│   ├── manifest_audit.py              # AST assert==0 / .tex,.pdf==0 / SHA-256 監査
│   └── scoring_aggregator.py          # 二段階ロック・720記録・10,000回置換検定・課題均等OPT＆2D Pareto・Claude混入拒否
├── tests/
│   └── test_pipeline_integrity.py     # MUST-01〜05 対応パイプライン整合性テスト
├── results/                           # 実行ログ・匿名化パケット・採点結果
└── manifests/
    └── sha256_manifest.json           # 自動生成 SHA-256 マニフェスト
```

## 4. 再現・監査手順

```powershell
# 1. パイプライン整合性テスト実行（標準 unittest / pytest 両対応）
python -m unittest discover -s tests -v
python -m pytest -v tests/test_pipeline_integrity.py

# 2. G3/G5 共通テンプレート整合検証
python src/prompt_builder.py --verify

# 3. SHA-256 マニフェスト更新（ファイル変更後）
python src/manifest_audit.py --generate

# 4. 科学ガード一括監査（AST assert == 0, .tex/.pdf == 0, SHA-256 100%一致）
python src/manifest_audit.py --verify
```
