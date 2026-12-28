# FRONTIER_MATH_48 (`FM48`) — Frontier Headroom Evaluation Suite

`FRONTIER_MATH_48`（略称 `FM48`）は、フロンティア思考モデル（主モデル `gemini-4-helium`、比較モデル `gemini-3.5-flash`）の**非飽和領域（目標平均 55〜75 点、中心 55〜65 点）**において、以下の 3 アームを厳密比較するための事前登録ベンチマーク基盤です。

- **`G0_LONG_COT`**：単一 API 呼出し内での自由形式・高深度単発推論プロンプト
- **`G3_SIX_ROLE_TOT`**：単一 API 呼出し内での 6 役割・4 ターン構造化プロンプト
- **`G5_ROLE_FREE_MATCHED`**：`G3` から役割・人格ラベルを完全除去しつつ、4 段階の検証・探索手順を厳密に一致させた役割なし対照プロンプト

---

## Gate A〜F 運用手順

| Gate | フェーズ | 主な成果物・ゲート条件 |
|---|---|---|
| **Gate A** | Design Lock（本コミット） | 事前登録正本（JSON/MD）、3 アームテンプレート、設計票/課題/採点結果スキーマ、統計エンジン（`fm48_stats.py`）、整合性検証器（`fm48_validator.py`）、単体テスト全 PASS |
| **Gate B** | Calibration（24 問独立校正） | 独立 24 問（4 分野 × B/D × L2/L3/L4）で `gemini-4-helium` `G0` 平均が 55〜75 点帯に入るよう難易度校正（最大 1 回再校正＝追加 24 API；本番問題選別への流用禁止） |
| **Gate C** | Primary 48 + Reserve 16 封印 | 本番 48 問（4 分野 × B/D × 6 問［Trap 3 / Clean 3］、3 作問元各 16 問）＋予備 16 問の独立監査・機械検算 QA・SHA-256 封印（隔離領域保管） |
| **Gate D** | Production Execution | Menu C（最小推奨 168 API）または Menu D（完全推奨 264 API）の本番実行（`temperature=0.3`, `generation_cap=65536`, `repetitions=1`, `technical_retry_limit=2`, 打ち切り除外禁止） |
| **Gate E** | Blind Grading & Replay | Style Unblinding 済みの匿名回答に対する 100 点満点採点（原則 80 点以上を機械検算化、`S_full` / `S_obj` の 2 指標記録） |
| **Gate F** | Confirmatory Analysis & Release | 主検定 1 本（対応あり両側 t 検定 ＋ `±5.0` TOST）＋副次 4 本（Holm 補正）＋100 万回符号反転・LOTO/LODO/LOSO・上限接近警告の確定報告 |

---

## 隔離保管ルール（厳守）

- 本リポジトリ（`experiments/frontier_math_48/`）には **スキーマ・事前登録正本・プロンプトテンプレート・検証器・統計コード・単体テストのみ** を配置します。
- 将来の本番問題・参照解・機械検算コード・匿名化鍵（`blind_key.json`）・生回答ログ（`generations*.jsonl`）は、すべて隔離領域 **`G:\マイドライブ\six-role-tot-bench-sealed\frontier_math_48\`** に保管し、公開ゲート到達前にリポジトリへ混入させてはなりません。

---

## Gate A 検証コマンド

```bash
python -m unittest discover -s experiments/frontier_math_48/tests -v
python experiments/frontier_math_48/scripts/fm48_validator.py --verify-gate-a
```
