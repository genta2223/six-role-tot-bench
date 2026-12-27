# Role-Structured Tree of Thoughts vs. Role-Free Tree of Thoughts: A Preregistered Independent-Holdout Evaluation on `gemini-3.5-flash-lite`

**役割構造化 Tree of Thoughts（6人ToT）は役割なしToTを上回るか――探索的発見・予算交絡検証・事前登録独立ホールドアウトによる3段階実証（計1,572回答）**

---

## Abstract (English)

Structured multi-perspective prompting such as Tree of Thoughts (ToT) is widely used to elicit deeper reasoning from large language models, yet whether assigning explicit functional roles improves mean score beyond an instruction-matched, role-free ToT baseline remains empirically contested. Across three sequential studies totaling **1,572 API completions**, we evaluate a six-role ToT scaffold (`G3_six_role_tot`) against an instruction-matched role-free ToT control (`G5_role_free_tot`) on deterministic, code-graded reasoning tasks (0–100 integer scale with partial credit).
In **Cycle 1** (exploratory pilot, $N=900$, 12 tasks), we observed a cross-generation reversal: while `G5` outperformed `G3` on `gemini-3.1-flash-lite` (79.8 vs. 72.9), `G5` collapsed on `gemini-3.5-flash-lite` (31.7, Holm-adjusted $p=0.0034$), whereas `G3` retained 67.0 ($\Delta = +35.3$ pts).
In **Cycle 2A** ($N=240$, $2 \times 2$ factorial design crossing prompt and `max_output_tokens` $\in \{4096, 8192\}$), the prompt $\times$ budget interaction was near zero ($\Theta = -1.92$ pts, exact $p=0.914$), and `G3` maintained a $+26.92$-point advantage at 8,192 tokens even when `G5` reached 0/60 truncations; thus, an output-truncation-only explanation was not supported.
In **Cycle 2B** (preregistered confirmatory holdout, $N=432$, 72 newly authored tasks stratified across 4 categories $\times$ Trap/Clean $\times$ 3 authoring sources: Gemini-authored (non-blind, pipeline-side principle catalog with automated QA), ChatGPT (blind session), and QwQ-32B (open-weight model on Colab A100, independently audited)), `G3` significantly outperformed `G5` on `gemini-3.5-flash-lite` (**56.62 vs. 42.14**, $\Delta = +14.48$ pts; exact 1D-DP sign-flip $p = 0.00140$; 100,000-iteration stratified bootstrap 95% CI $[+7.08, +22.01]$), with 432/432 offline re-grading matches and positive point estimates across all three authoring sources (Source A $+21.97$, Source B $+7.71$, Source C $+13.75$).
Crucially, our preregistered Trap $\times$ Clean interaction hypothesis (`PRED-04`) was **not supported** ($\Delta_{\text{int}} = +2.10$ pts, $p = 0.824$): positive point estimates were observed in both Trap ($+15.53$, Holm-adjusted $p=0.0415$) and Clean ($+13.43$, raw $p=0.0439$, Holm-adjusted $p=0.0879$) tasks, though equivalence of effects across conditions is not established. Subgroup analysis revealed exploratory evidence of task-dependent heterogeneity: `G3` showed large positive point differences on open-ended structural discovery ($+36.52$ pts) and empirical anatomy ($+22.78$ pts), minimal difference on short logic traps ($+2.50$ pts), and an exploratory negative point estimate on straightforward clean implementation tasks ($-14.07$ pts across 9 tasks, exact raw $p=0.250$). All 72 tasks, deterministic graders, 432 raw generations, two-stage cryptographic locks, and offline verification scripts are publicly released for independent replication.

---

## 要旨（日本語）

大規模言語モデル（LLM）の推論を引き出す手法として Tree of Thoughts（ToT）が広く知られているが、「明示的な役割分担（6人会議構造）」を与えることが、指示強度を揃えた「役割なしToT」と比べて本当に平均得点を高めるのかは十分に検証されていない。本研究は、決定論的コード採点（部分点を含む 0〜100 整数点）による計 **1,572回答** の3段階実験を通じ、6役構造化ToT（`G3_six_role_tot`）と役割なしToT（`G5_role_free_tot`）を対照比較した。
**Cycle 1（探索・900回答）**では、`gemini-3.1-flash-lite` から `gemini-3.5-flash-lite` への世代移行で `G5` が急落（79.8 → 31.7、Holm $p=0.0034$）する一方、`G3` が 67.0 を維持する世代間逆転を発見した。
**Cycle 2A（予算交絡検証・240回答）**では、出力上限を 4,096 → 8,192 トークンへ拡張した 2×2 要因実験において、交互作用はほぼゼロ（$\Theta = -1.92$ 点、$p=0.914$）であり、`G5` の打ち切りが解消された条件でも `G3` の優位性が維持されたため、打ち切りのみを原因とする説明は支持されなかった。
**Cycle 2B（事前登録ホールドアウト・432回答）**では、Gemini 作問（実験側・非ブラインド、古典数理・アルゴリズム原理ベース）・ChatGPT（新規ブラインド）・QwQ-32B（オープンモデル・Colab A100 生成、独立監査済）の 3 系統から新規作問した 72 課題（4 カテゴリ × Trap/Clean × 3 系統 × 3 課題）を封印し、確証検証を実施した。結果、`G3` は `G5` を **+14.48点** 上回り（**56.62 vs 42.14**、Exact 1D-DP $p = 0.00140$、層化ブートストラップ 95% CI `[+7.08, +22.01]`）、3 作問元すべてで正の点推定が得られた。
一方で、Trap 特異的な優位性を予測した事前予測（`PRED-04`）は支持されなかった（$+2.10$ 点、$p=0.824$）。Trap（$+15.53$ 点、Holm $p=0.0415$）・Clean（$+13.43$ 点、raw $p=0.0439$、Holm $p=0.0879$）の両条件で点推定は正であったが、効果の同等性が確認されたわけではない。さらに探索的カテゴリ解析により、構造発見（$+36.52$ 点）や実証解剖（$+22.78$ 点）で大きな正の得点差が観測された反面、仕様が明確な Clean 実装課題では **$-14.07$ 点** と負の点推定が得られ、適用条件に依存する可能性が示唆された（9課題・Exact raw $p=0.250$、追加検証を要する）。全 72 課題・採点器・432 生回答・二段階ロック・オフライン再現スクリプトを全公開する。

---

## 1. はじめに（Introduction）

プロンプトによる推論構造化（Chain-of-Thought [Wei et al., 2022]、Tree of Thoughts [Yao et al., 2023]、マルチエージェント議論 [Du et al., 2023]、役割付与プロンプティング [Kong et al., 2024]）は実務で広く使われているが、近年のモデル高度化に伴い「役割付与は単なる冗長な飾りに過ぎず、十分に明確な思考手順（役割なしToT）と同等ではないか」という疑問が強まっている。また、既存のプロンプト比較研究の多くは、(1) 同一作問者によるベンチマーク設計バイアス、(2) 出力トークン上限による打ち切り交絡、(3) 探索と確証の未分離（事後的な仮説調整）といった方法論的課題を抱えている。

先行研究（Yao et al., 2023; Du et al., 2023; Kong et al., 2024）は主に直接出力や素朴な Chain-of-Thought に対する役割・議論構造の優位性を報告してきたが、思考手順や反証指示の強度まで厳密に統制した「役割なしToT」との対照比較を事前登録独立ホールドアウトで検証した例は乏しい。本研究は、非スロット部分のテンプレート差分をゼロに統制した役割なしToT（`G5_role_free_tot`）を対照群に据え、6つの機能的役割を明示する単一プロンプト構造（`G3_six_role_tot`）の固有効果を、**「探索（Cycle 1）→ 交絡切り分け（Cycle 2A）→ 事前登録ホールドアウト確証（Cycle 2B）」** の 3 段階で検証した。

---

## 2. 手法と実験設計（Methods）

### 2.1 比較条件（テンプレート構造の一致）
`src/prompt_builder.py --verify` により、非スロット部分の差分がゼロであることを自動検証した2条件を主要比較対象とした。
* **`G3_six_role_tot`（介入群）**：構造・原理、厳密形式・数学検証、計算・実装・システム、一次データ・事実照合、統合・構造整理、反証・前提点検の 6 役割を明示し、4 ターン構成の構造化討議を経て指定タグ形式で最終回答を出力させる。
* **`G5_role_free_tot`（対照群）**：6 役割の役割ラベルを除去しつつ、同様の検証項目（仮説生成・反証・事実照合・統合）と 4 ターン構成および出力フォーマット指示を `G3` と一致させた役割なし ToT。

### 2.2 3段階実験の全体像（計 1,572 回答）
全実験で `temperature = 0.3`、決定論的 Python 採点器（部分点を含む 0〜100 整数点、LLM-as-a-Judge 不使用）を採用した。

| フェーズ | 目的 | 対象モデル | 課題数 × 条件 × 反復 | 総回答数 | 位置づけ |
| :--- | :--- | :--- | :--- | ---: | :--- |
| **Cycle 1** | 7〜8群網羅比較・世代間比較 | `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite` | 12課題 (`suite_v1`) × 7〜8群 × 5反復 | 900 | 探索的パイロット |
| **Cycle 2A** | 出力トークン打ち切り交絡の検証 | `gemini-3.5-flash-lite` | 12課題 (`suite_v1`) × 2群 × 2予算(4096/8192) × 5反復 | 240 | 交絡切り分け |
| **Cycle 2B** | 独立ホールドアウト確証実験 | `gemini-3.5-flash-lite` | **72新規課題 (`suite_v2`)** × 2群 × 3反復 (8192) | **432** | **事前登録・確証** |

### 2.3 Cycle 2B 事前登録プロトコル（`DESIGN_V1`）
Cycle 2B は本番実行前に `docs/PREREGISTRATION_CYCLE2B.md` および `manifests/cycle2b_preregistration_lock.json` を公開コミットとして固定した。
* **3系統作問（72課題）**：4カテゴリ（`structural_discovery`, `empirical_anatomy`, `logic_trap`, `lightweight_implementation`）× 2属性（Trap / Clean）× 3作問元（**Source A**：Gemini 作問（実験側・非ブラインド、古典数理・アルゴリズム原理ベース）、**Source B**：ChatGPT（新規ブラインド）、**Source C**：QwQ-32B（オープンモデル・Colab A100 生成、独立監査済））× 3課題 ＝ 72課題。全課題で 1,766 QA ケース × 2回決定性（3,532/3,532 PASS）を確認後、SHA-256 で封印した（Master SHA-256: `cab1c3f2...`）。
* **無作為割付と厳密検定**：課題単位の独立公平コイン（`coin_seed=20261226`）および 216 ブロック独立シャッフル（`block_seed=446131143`）により 432 スロットの実行順を決定。主検定は課題単位の Exact 1D-DP 符号反転検定（有理数厳密判定 `20 * num <= den`、$\alpha = 0.05$）とし、補助区間として Satterthwaite 95% CI および 100,000 回層化ブートストラップ 95% CI（`seed=20261225`）を算出した。
* **二段階ロックと隔離採点**：生成フェーズ（`run`）では採点器を一切読み込まず 432 回答完了時に `cycle2b_generation_lock.json` を発行。独立の採点フェーズ（`score`）で認証環境変数を除去した隔離サブプロセス（`python -B -I`）により採点し `cycle2b_scoring_lock.json` を発行。解析フェーズ（`analyze`）で全 432 件を再採点し一致を検証した。

---

## 3. 結果（Results）

### 3.1 Cycle 1（探索：900回答）と Cycle 2A（予算交絡検証：240回答）
Cycle 1 では、同一 12 課題（4,096 トークン）において顕著な世代間逆転が観測された。`gemini-3.1-flash-lite` では `G5`（平均得点 79.8）が `G3`（72.9）を上回ったが、`gemini-3.5-flash-lite` では `G5` が 31.7 へ大幅に低下した（世代間差 $-48.2$ 点、Holm $p = 0.0034$）。一方、`G3` は 67.0 を維持し（世代間差 $-5.9$ 点、Holm $p = 0.680$）、`G3 - G5 = +35.3` 点（Exact raw $p = 0.0088$）となった。

この差が「4,096 トークン上限による打ち切り交絡」のみで説明できるかを検証した Cycle 2A（240 回答）の結果を下表に示す。

| 条件 | All | Trap | Clean | TagOK | `MAX_TOKENS` | Avg Out Tokens |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `G3@4096` | 64.5 | 51.7 | 90.0 | 73.3% | 15/60 (25.0%) | 2938.7 |
| `G3@8192` | **71.7** | **65.0** | 85.0 | 86.7% | 5/60 (8.3%) | 3361.9 |
| `G5@4096` | 35.7 | 20.5 | 66.0 | 75.0% | 12/60 (20.0%) | 2230.1 |
| `G5@8192` | 44.8 | 37.1 | 60.0 | 86.7% | **0/60 (0.0%)** | 2332.1 |

予算×手法の主要交互作用は $\Theta = (G3-G5)_{8192} - (G3-G5)_{4096} = -1.92$ 点（Exact $p = 0.914$）であった。出力上限を 8,192 トークンに拡張し `G5` の打ち切りが解消された条件（0/60、TagOK 86.7%）でも、`G5` の平均出力は +102 トークンしか伸びず `G3@8192` との差 **+26.92点**（Exact $p = 0.03125$）が維持されたため、打ち切りのみを原因とする説明は支持されなかった。

### 3.2 Cycle 2B 主仮説検証（事前登録ホールドアウト：432回答）
本番実行（Commit `08124c4`, `run_id=prod-e0fa3a48c28f`）は 432/432 スロット完走・独立再採点不一致 0 件で完了し、事前登録基準に基づき **`POSITIVE_REPLICATION`** と判定された。

* **全体平均得点**：`G3_six_role_tot` **56.62**（TagOK 83.3%, AvgOut 2483.1, `MAX_TOKENS` 5/216） vs `G5_role_free_tot` **42.14**（TagOK 77.3%, AvgOut 2224.2, `MAX_TOKENS` 6/216）
* **主効果 $\Delta$ (G3 − G5)**：**+14.48点**（`observed_sum = 3127`, `mean_delta = 3127 / 21600 = +0.144769`）
* **Exact 1D-DP $p$ 値**：**`0.00140004`**（$\alpha = 0.05$ で棄却）
* **95% 信頼区間**：Satterthwaite `[+6.37, +22.58]` / 10万回層化ブートストラップ `[+7.08, +22.01]`
* **課題単位の勝敗（$K=72$）**：G3 勝 35 / 引分 17 / G5 勝 20
* **TagOK 条件付き参考集計（書式正常の 347 回答のみ）**：G3 **67.94** vs G5 **54.50**（$\Delta = +13.44$ 点。※介入後の変数による選択［post-treatment selection］を伴うため、書式の影響を完全に除去した因果証拠ではなく参考集計として扱う）
* **Historical Mixture 感度分析（Trap 2/3, Clean 1/3）**：$\Delta_{\text{hist}} = +14.83$ 点（Exact $p = 0.00156$, Bootstrap 95% CI `[+7.03, +22.75]`）

### 3.3 副次検定族（3比較 Holm-Bonferroni）および予測の検証

| 比較項目 | 推定値 $\Delta$ | 素 Exact $p$ | Holm 補正 $p$ | 有意（Holm 0.05） | 事前予測判定 |
| :--- | ---: | ---: | ---: | :---: | :--- |
| Trap（36課題） | **+15.53点** | 0.01383 | **0.04149** | Yes | `PRED-02: STRONG_SUPPORT` |
| Clean（36課題） | +13.43点 | 0.04393 | 0.08786 | No | — |
| Trap × Clean 交互作用 | +2.10点 | 0.82406 | 0.82406 | No | **`PRED-04: REFUTATION_OR_RETREAT`** |

事前登録では「6役割の懐疑・反証機構は罠課題（Trap）で特異的に効き、Clean では効果が縮小して正の交互作用が生じる（`PRED-04`）」と予測していたが、Trap 特異的な優位性を予測した `PRED-04` は支持されなかった（$p = 0.824$、事前登録判定 `REFUTATION_OR_RETREAT`）。Trap（+15.53点、Holm $p = 0.0415$）と Clean（+13.43点、raw $p = 0.0439$、Holm $p = 0.0879$）の両条件の点推定は正であったが、効果の同等性が確認されたわけではない。

### 3.4 カテゴリ別・作問元別ブレークダウンと頑健性（LOO）

| 層（サブグループ） | スロット数 | G3（TagOK） | G5（TagOK） | 差 $\Delta$ |
| :--- | ---: | ---: | ---: | ---: |
| **構造発見 (`structural_discovery`)** | 108 | **65.35** (85.2%) | 28.83 (55.6%) | **+36.52** |
| **実証解剖 (`empirical_anatomy`)** | 108 | **49.72** (88.9%) | 26.94 (88.9%) | **+22.78** |
| **論理トラップ (`logic_trap`)** | 108 | 36.02 (72.2%) | 33.52 (77.8%) | +2.50 |
| **軽量実装 (`lightweight_implementation`)** | 108 | 75.37 (87.0%) | **79.26** (87.0%) | -3.89 |
| ↳ `lightweight_implementation::Trap` | 54 | 76.67 (81.5%) | 70.37 (77.8%) | +6.30 |
| ↳ `lightweight_implementation::Clean` | 54 | 74.07 (92.6%) | **88.15** (96.3%) | **-14.07** |
| **Source A**（Gemini 作問（実験側・非ブラインド、古典数理・アルゴリズム原理ベース）） | 144 | 74.57 (87.5%) | 52.60 (76.4%) | **+21.97** |
| **Source B**（ChatGPT（新規ブラインド）） | 144 | 42.36 (75.0%) | 34.65 (63.9%) | **+7.71** |
| **Source C**（QwQ-32B（オープンモデル・Colab A100 生成、独立監査済）） | 144 | 52.92 (87.5%) | 39.17 (91.7%) | **+13.75** |

作問元別（各 24 課題）では、全 3 作問元で正の点推定が得られた（未補正 Exact $p$ は Source A = `0.00454`, Source B = `0.39650`, Source C = `0.05273` であり、各作問元単独での有意な再現を示すものではない）。また、`lightweight_implementation::Clean` の $-14.07$ 点（9課題・Exact raw $p = 0.250$）は探索的所見であり、追加検証を要する。

Leave-One-Out 頑健性分析では、どの単一要素を除外しても一貫して正の点推定が維持された：
* **LOTO（71課題）**：min `+13.27` (`SB_STR_C_01`), max `+15.62` (`SB_IMP_C_02`)
* **LOCO（54課題）**：min `+7.13` (`structural_discovery` 除外), max `+20.60` (`lightweight_implementation` 除外)
* **LOSO（48課題）**：min `+10.73` (`Source A` 除外), max `+17.86` (`Source B` 除外)
* **Leave-One-Stratum-Out（63課題）**：min `+11.28`, max `+18.56`

---

## 4. 考察と限界（Discussion & Limitations）

1. **「罠専用ギミック」から「探索的推論の底上げ機構」への仮説修正**
   Trap 特異的な優位性を予測した `PRED-04` は支持されなかった（両条件の点推定は正であったが、効果の同等性が確認されたわけではない）。この結果と探索的カテゴリ解析は、6人ToTの作用機序に関する仮説を示唆している。構造発見（Trap +36.19 / Clean +36.85）と実証解剖（Trap +22.04 / Clean +23.52）では大きな正の得点差が観測された一方、仕様が明確な Clean 実装では `-14.07` 点の負の点推定（9課題・Exact raw $p=0.250$）が得られ、適用条件に依存する可能性が示唆された。これらを踏まえた説明仮説として、6役割構造は「見落としやすい制約・隠れた構造を多角的に掘り起こす探索タスク」で機能しやすい反面、「明確な仕様を直線的に実装すればよいタスク」では過剰検討やノイズを生む可能性が考えられる（本説明仮説および適用境界は今後の追加検証を要する）。
2. **出力長・書式・作問バイアスに関する検討**
   G3 と G5 の平均出力トークン差は +11.6%（2483 vs 2224）に留まり、`MAX_TOKENS` 打ち切りも両群 2.3% vs 2.8% とほぼ同率であった。また TagOK 正常回答のみに限定した集計でも +13.44 点の差が見られたが、これは介入後の変数による選択（post-treatment selection）を伴うため、書式の影響を完全に除去した因果証拠ではなく参考集計として扱う。作問元別では全 3 作問元で正の点推定が得られた（未補正 Exact $p$ は A = `0.00454`, B = `0.39650`, C = `0.05273` であり、各作問元単独での有意な再現を示すものではない）ものの、単一作問元のみに依存する現象ではないことは LOSO 頑健性（min `+10.73`）からも確認された。なお、Source A は実験側の Gemini で非ブラインド作問されたため同系バイアスの可能性があり実際に最大差（+21.97点）を示したが、Source A を除外した残りの 2 系統（ChatGPT 作問・QwQ-32B 作問、計 48 課題）のみの LOSO でも、`+10.73` 点の正の点推定が維持された。
3. **本研究の明確な限界（Claim Boundaries）**
   * **単一モデル確証**：Cycle 2B の確証実験は `gemini-3.5-flash-lite` 単一モデルで実施しており、他社フロンティアモデル（GPT 系、Claude 系）やオープンウェイトモデルへの一般化（クロスベンダー交互作用）は今後の追試課題である。
   * **公開に伴うデータ汚染リスク**：本研究では再現性と独立査読を最優先し、72課題・採点器・432生回答を完全公開した（Commit `3ea4cb95889e7a09dd91b8ca773e7d49758ff991`）。今後のモデル学習データに混入する可能性があるため、将来モデルの評価には新規ホールドアウトの再構築が必要となる。

---

## 5. 再現性と公開資産（Reproducibility）

全 72 課題・決定論的採点器・432 生回答・二段階ロック（Generation Lock: `2a45f1b7...`, Scoring Lock: `219c1950...`）・統計解析スクリプトは `https://github.com/genta2223/six-role-tot-bench`（Commit `3ea4cb95889e7a09dd91b8ca773e7d49758ff991`）にて全公開されている。API キーなしで以下の 2 コマンドにより独立再採点・統計再計算が可能である。

```bash
python colab/run_cycle2b_432.py --suite-dir datasets/suite_v2 --lock-file manifests/cycle2b_preregistration_lock.json --output-dir results/cycle2b_gemini-3_5-flash-lite --mode verify-seal
python colab/run_cycle2b_432.py --suite-dir datasets/suite_v2 --lock-file manifests/cycle2b_preregistration_lock.json --output-dir results/cycle2b_gemini-3_5-flash-lite --mode analyze
```

---

## References（参考文献）

- Wei, J., Wang, X., Schuurmans, D., Bosma, M., Ichter, B., Xia, F., Chi, E., Le, Q., & Zhou, D. (2022). *Chain-of-Thought Prompting Elicits Reasoning in Large Language Models*. Advances in Neural Information Processing Systems (NeurIPS 2022).
- Yao, S., Yu, D., Zhao, J., Shafran, I., Griffiths, T. L., Cao, Y., & Narasimhan, K. (2023). *Tree of Thoughts: Deliberate Problem Solving with Large Language Models*. Advances in Neural Information Processing Systems (NeurIPS 2023).
- Du, Y., Li, S., Torralba, A., Tenenbaum, J. B., & Mordatch, I. (2023). *Improving Factuality and Reasoning in Language Models through Multiagent Debate*. arXiv:2305.14325 (ICML 2024).
- Kong, A., Zhao, S., Chen, H., Li, Q., Qin, Y., Sun, R., Zhou, X., Wang, E., & Dong, X. (2024). *Better Zero-Shot Reasoning with Role-Play Prompting*. Proceedings of NAACL-HLT 2024.
