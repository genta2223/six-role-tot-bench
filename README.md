# six-role-tot-bench

構造化6人ToT（Tree of Thoughts: Expert 3名＋助手3名・4ターン）と、トークン数・ターン数を厳密に一致させた通常ToT（Matched 4-Turn ToT）を比較検証するためのベンチマーク基盤。

- **研究フェーズ**: `PURE DISCOVERY`（論文化 `.tex` / `.pdf` の生成・コミット禁止）
- **対象リポジトリ**: `genta2223/six-role-tot-bench`
- **現在サイクル**: Cycle 0（Scaffolding & Audit Infrastructure）

## 1. 研究目的と4群比較設計

「複数人格・役割分担（特に反保守・反証担当の助手Cを含む6人構造）が、単純な推論トークン増量や多ターン化を超えた本質的優位性を持つのか」を、トークン予算・ターン数・評価バイアスを統制したうえで検証する。

| 群ID | 手法名 | 構造 | 対照としての役割 |
| :--- | :--- | :--- | :--- |
| **G1** | Standard ToT（素朴版） | 単一プロンプト・標準分岐探索 | ベースライン（素朴ToT） |
| **G2** | Matched 4-Turn ToT | 4ターン・トークン予算一致の通常ToT | **最重要対照群**（トークン増量・多ターン効果の分離） |
| **G3** | Six-Role ToT | Expert 3名＋助手3名・4ターン構造化討議 | **提案手法**（役割分化＋反証構造の効果検証） |
| **G4** | Ablation (No Assistant C) | Expert 3名＋助手2名（助手C抜き）・4ターン | **アブレーション群**（反保守・反証役の寄与分離） |

## 2. 科学ガード規約（厳守）

本リポジトリでは以下の5つの科学ガードを自動監査およびプロセス規律として強制する。

1. **`AST assert == 0`**: 製品コード・検証コードのすべてにおいて Python の `assert` 文を禁止し、明示的な例外送出または構造化された検証レポート返却を行う。
2. **SHA-256 マニフェスト検証**: 全データ・設定・スクリプト・結果ファイルに対して `manifests/sha256_manifest.json` による完全整合性検証を通す。
3. **欠損値の推測補完禁止**: 欠損した採点・メトリクス・トークン計測値を平均値や推測値で補完してはならない（欠損時は明示的にエラーまたは `MISSING` として停止・報告する）。
4. **事前登録ロック（Pre-registration Lock）**: 実験実行前に課題セット・評価ルーブリック・判定閾値・事前予測を Git コミットで固定する。
5. **完全匿名化（Blinding）**: 採点前に `src/anonymizer.py` で手法名・役割名（`Expert A`、`助手C`、`Branch`、`Turn` 等）を自動剥離し、統一フォーマットへ整形したうえでランダムラベル（`CAND_1`〜`CAND_4`）へ置換する。リーク検査（Leakage Detector）が1語でも識別トークンを検知した場合は即座に停止する。

## 3. ディレクトリ構成

```text
six-role-tot-bench/
├── README.md
├── docs/
│   ├── WORKFLOW_PROTOCOL.md           # 実行・匿名化・並行ブラインド評価プロトコル
│   └── EVALUATION_RUBRIC.md           # 5軸100点ルーブリック＋客観判定基準＋トークン効率定義
├── prompts/
│   ├── g1_standard_tot.md             # 群1：通常ToT（素朴版）
│   ├── g2_matched_4turn_tot.md        # 群2：トークン一致・4ターン通常ToT
│   ├── g3_six_role_tot.md             # 群3：6人ToT（Expert 3名＋助手3名・4ターン）
│   └── g4_ablation_no_assistant_c.md  # 群4：助手C抜きアブレーション（5人版）
├── benchmarks/
│   └── tasks_schema.json              # 4カテゴリ課題のJSONスキーマ定義
├── src/
│   ├── anonymizer.py                  # 剥離・統一整形・シャッフル・リーク検知
│   ├── token_budget_checker.py        # G2/G3 トークン数・文字数バランス監査
│   ├── manifest_audit.py              # AST assert==0 / .tex,.pdf==0 / SHA-256 監査
│   └── scoring_aggregator.py          # ブラインド採点と客観テストの集計・最終段階のみの対応解除
├── tests/
│   └── test_pipeline_integrity.py     # リーク検知・トークン監査・マニフェスト監査テスト
├── results/                           # 実行ログ・匿名化パケット・採点結果
└── manifests/
    └── sha256_manifest.json           # 自動生成 SHA-256 マニフェスト
```

## 4. 再現・監査手順

```powershell
# 1. パイプライン整合性テスト実行
python -m pytest -v tests/test_pipeline_integrity.py

# 2. SHA-256 マニフェスト更新（ファイル変更後）
python src/manifest_audit.py --generate

# 3. 科学ガード一括監査（AST assert == 0, .tex/.pdf == 0, SHA-256 100%一致）
python src/manifest_audit.py --verify
```
