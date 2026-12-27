# Structure, Sampling, and Selection Under a Matched Output-Token Ceiling: An Empirical Study of LLM Reasoning Strategies

**出力トークン上限一致下における構造・サンプリング・選択の実証研究（計552回答：Phase 1 既存432回答再解析 ＋ Phase 2 事前登録120 API予算一致実験）**

---

## 1. Abstract (English) / 日本語要旨

### Abstract (English)

When solving hard reasoning tasks with a fixed inference budget, practitioners face a fundamental allocation choice: spend the output-token ceiling on a single deep, structured generation, or split the same ceiling across multiple shorter independent samples aggregated by label-free majority voting. We investigate this tradeoff on `gemini-3.5-flash-lite` across two complementary phases totaling 552 deterministically graded responses from the 72-task `suite_v2` benchmark (four categories: `structural_discovery`, `empirical_anatomy`, `logic_trap`, and `lightweight_implementation`).

In **Phase 1 (`CYCLE_3A`, 432 responses across 72 tasks)**, an exact replay of our preregistered Cycle 2B dataset shows that single-call six-role structured prompting (`G3_six_role_tot`, mean 56.62) outperformed 3-sample majority voting over role-free ToT (`G5_role_free_tot` `Vote@3`, mean 32.45 on 54 non-implementation tasks; difference `+17.91` pts, 95% CI `[+7.64, +28.33]`), and even exceeded `G5` `Oracle@3` on `structural_discovery` (`+16.96` pts, 95% CI `[+2.50, +33.15]`). Crucially, label-free majority voting recovered only $\eta = 14.53\%$ (95% CI `[-0.64%, 33.54%]`) of `G5`'s `Oracle@3` search gain, whereas on `lightweight_implementation` (where an external deterministic verifier exists) `Oracle@3` reached `99.44%–100.00%`.

In **Phase 2 (`CYCLE_3B`, preregistered 120-API budget-matched experiment on 24 stratified tasks)**, we held the total output-token ceiling constant at `12,288` tokens per task across three arms: `G3_STRUCTURED_1` (`1 × 12,288`), `COT_HIGH_CAP_1` (`1 × 12,288`), and `COT_LOW_CAP_3` (`3 × 4,096`). Both confirmatory comparisons were **statistically inconclusive**: Primary (`G3_STRUCTURED_1 - COT_LOW_CAP_3 Vote@3` on 18 non-implementation tasks) was `+7.48` pts (95% CI `[-12.26, +27.93]`), and Key Secondary (`G3_STRUCTURED_1 - COT_HIGH_CAP_1` on all 24 tasks) was `-4.71` pts (95% CI `[-25.25, +15.83]`).

In **Exploratory Closure Analyses (`CYCLE_3C`, zero additional API calls)**, three mechanistic findings emerge: (1) the selection bottleneck replicated strongly—`COT_LOW_CAP_3` `Vote@3` recovered only $\eta = 10.13\%$ (100k bootstrap 95% CI `[0.00%, 35.21%]`) of its `Oracle@3` search gain (`+18.28` pts), with `12/18` (`66.7%`) tasks yielding three distinct answers (`ABC`) and `Vote@3 > Mean` occurring on only `1/18` tasks; (2) splitting the ceiling into `3 × 4,096` induced `15/72` (`20.8%`) `MAX_TOKENS` truncations (all in non-implementation tasks, mean score `3.33` vs `57.74` when non-truncated), whereas both `1 × 12,288` arms had `0/24` truncations; and (3) on the 18 non-implementation tasks, `COT_HIGH_CAP_1` outperformed `COT_LOW_CAP_3 Vote@3` by `+13.76` pts (95% CI `[+0.06, +29.50]`) while consuming `62.5%` fewer realized total tokens (`3,636.2` vs `9,704.1` tokens/task) and `59.7%` less latency (`7.78s` vs `19.33s`). We freeze all claims into explicit GREEN (verified), YELLOW (exploratory hypotheses), and RED (forbidden) boundaries.

### 日本語要旨

有限の推論予算（出力トークン上限）の下で難問を解く際、単一の深い構造化生成に上限を集中させるか、同じ上限を複数の短い並列サンプルへ分割して教師なし多数決（`Vote@3`）で統合するかは、実用・理論双方における中核的トレードオフである。本研究では `gemini-3.5-flash-lite` と決定論的自動採点スイート `suite_v2`（全72課題・4カテゴリ）を用い、合計552回答に基づく2段階の実証とゼロAPI補完解析（`CYCLE_3C`）を実施した。

- **Phase 1（`CYCLE_3A`：既存432回答・72課題の厳密再解析）**：単発6役割ToT（`G3_six_role_tot`、全72課題平均 `56.62`）は、非実装54課題において役割なしToTの3標本多数決（`G5` `Vote@3`、`32.45`）を `+17.91` 点（95% CI `[+7.64, +28.33]`）上回り、`structural_discovery` では `G5` `Oracle@3` さえ `+16.96` 点（95% CI `[+2.50, +33.15]`）上回った。ラベルなし多数決による探索利得回収率は $\eta = 14.53\%$（95% CI `[-0.64%, 33.54%]`）にとどまった一方、外部決定論的検証器が存在する `lightweight_implementation` では `Oracle@3` が `99.44%–100.00%` に達した。
- **Phase 2（`CYCLE_3B`：事前登録120 API・24課題の出力上限一致実験）**：課題あたりの合計出力上限を `12,288` トークンで統一し、`G3_STRUCTURED_1`（`1×12,288`）、`COT_HIGH_CAP_1`（`1×12,288`）、`COT_LOW_CAP_3`（`3×4,096`）を比較した。確認的評価は主要評価（非実装18課題 `G3 - COT_LOW Vote@3 = +7.48` 点、95% CI `[-12.26, +27.93]`）・主要副次評価（全24課題 `G3 - COT_HIGH = -4.71` 点、95% CI `[-25.25, +15.83]`）のいずれも 95% CI が 0 を跨ぎ、**統計的に非決定（inconclusive）**であった。
- **補完解析（`CYCLE_3C`：追加 API 0 回）**：① 選択ボトルネックは Phase 2 でも再現され、`COT_LOW_CAP_3` の回収率は $\eta = 10.13\%$（10万回ブートストラップ 95% CI `[0.00%, 35.21%]`）、非実装18課題中 `12/18`（`66.7%`）が3標本全不一致（`ABC`）となり、`Vote@3 > Mean` はわずか `1/18` 課題であった。② 上限分割（`3×4,096`）は非実装課題で `15/54`（`27.8%`）の `MAX_TOKENS` 打ち切りを誘発し（打ち切り時平均 `3.33` 点 vs 非打ち切り `57.74` 点）、`1×12,288` 群は `0/24` であった。③ 探索的比較において、非実装18課題で `COT_HIGH_CAP_1` は `COT_LOW_CAP_3 Vote@3` を `+13.76` 点（95% CI `[+0.06, +29.50]`）上回りつつ、実消費トークン（`3,636.2` vs `9,704.1` tok/課題）およびレイテンシ（`7.78s` vs `19.33s`）を約6割削減した。全主張は GREEN / YELLOW / RED の3区分に凍結し、過剰一般化を防止する。

---

## 2. Introduction

Test-time compute scaling in large language models (LLMs) is commonly pursued along two orthogonal axes: **structured single-trajectory reasoning** (e.g., role-structured Tree of Thoughts, explicit falsification protocols, or deep single-call Chain-of-Thought) and **parallel sampling with post-hoc aggregation** (e.g., Self-Consistency / majority voting, or Best-of-$N$ with an external verifier). Although parallel sampling reliably increases `Oracle@k` coverage, real-world deployment on open-ended mathematical, analytical, and structural-discovery tasks rarely provides an oracle verifier. Instead, practitioners must rely on label-free selection rules such as majority voting (`Vote@k`), while simultaneously obeying a hard per-task output-token budget.

In our prior preregistered study (`CYCLE_2B_INDEPENDENT_HOLDOUT`), single-call six-role Tree of Thoughts (`G3_six_role_tot`) outperformed role-free ToT (`G5_role_free_tot`) by `+14.48` points across 72 independent holdout tasks (`56.62` vs `42.14`, exact $p = 0.00140$). However, two fundamental questions remained open:

1. **Structure vs. Sampling**: Can `G5`'s lower single-call accuracy be overcome simply by drawing $k=3$ independent samples and aggregating them via `Vote@3`, or does a **selection bottleneck** prevent majority voting from recovering `Oracle@3` gains?
2. **Depth vs. Width under a Matched Output-Token Ceiling**: When the total output-token ceiling per task is strictly fixed (`12,288` tokens), does a single high-ceiling call (`1 × 12,288`, either structured `G3` or simple `CoT`) outperform three low-ceiling calls (`3 × 4,096`) aggregated by `Vote@3`?

To answer these questions with full scientific rigor and zero post-hoc cherry-picking, we conducted a two-phase empirical investigation (`CYCLE_3A` and `CYCLE_3B`) followed by a zero-API mechanistic closure audit (`CYCLE_3C`). Crucially, we maintain a strict firewall between **preregistered confirmatory outcomes** (which were statistically inconclusive in Phase 2) and **exploratory mechanistic findings** (which illuminate why `Vote@3` failed and why ceiling-splitting backfired).

---

## 3. Experimental Design

### 3.1 Benchmark Suite (`suite_v2`) and Deterministic Grading

All experiments use the sealed, publicly released 72-task `suite_v2` benchmark (`datasets/suite_v2/`), stratified across 4 categories (18 tasks each):
- `structural_discovery` (open-ended rule/law identification from observations; exact JSON/fraction/integer grading)
- `empirical_anatomy` (statistical, causal, and numerical analysis traps; exact numerical/JSON grading)
- `logic_trap` (combinatorial, probabilistic, and deductive paradoxes; exact JSON/fraction/integer grading)
- `lightweight_implementation` (pure Python 3 standard-library function implementation; sandboxed AST-checked hidden unit tests)

Tasks span three author sources (`source_a`: Gemini-authored principle catalog, `source_b`: ChatGPT blind session, `source_c`: QwQ-32B independently audited; 24 tasks each) and two attributes (`Trap` 36, `Clean` 36). Every response is scored deterministically on `[0, 100]` (`type(score) is int`); no LLM-as-a-Judge is used anywhere.

### 3.2 Phase 1 (`CYCLE_3A_REPLAY_AND_SELECTION`): Exact Replay of 432 Responses

Phase 1 re-analyzes the locked Cycle 2B dataset (`432` responses = `72 tasks × 2 arms [G3_six_role_tot, G5_role_free_tot] × 3 replications`, `gemini-3.5-flash-lite`, `max_output_tokens = 8192`, `temperature = 0.3`). For every non-implementation task (`54` tasks), we apply a **Stage-A blind canonicalizer** (`distinct_invalid` policy: invalid/missing tag submissions are treated as distinct non-matching keys so invalid outputs can never form a consensus) to compute `Vote@3` (`V3`) without accessing ground-truth scores. For all `72` tasks, we compute `O1` (mean of 3 reps), `O2` (expected max of 2), `O3` (`Oracle@3`), and the exact **3-term decomposition**:

$$S - V_3 = G_{\text{structure}} - G_{\text{search}} + L_{\text{selection}}$$

where $S = \text{G3 } O_1$, $M = \text{G5 } O_1$, $G_{\text{structure}} = S - M$, $G_{\text{search}} = O_3 - M$, and $L_{\text{selection}} = O_3 - V_3$. The **recovery rate** of majority voting is defined as $\eta = (V_3 - M) / (O_3 - M) = 1 - L_{\text{selection}} / G_{\text{search}}$.

### 3.3 Phase 2 (`CYCLE_3B_BUDGET_MATCHED_SAMPLING`): Preregistered 120-API Experiment

Phase 2 is a preregistered, hash-locked (`execution_lock_sha256: afbcc01a...`) 120-API experiment on a stratified 24-task subset of `suite_v2` (`6` tasks per category × `4` categories; `12 Trap / 12 Clean`; `8` per author source), selected deterministically via `seed = 20261227`. All three arms share an identical per-task **output-token ceiling** of `12,288` tokens (`gemini-3.5-flash-lite`, `temperature = 0.3`):

| Arm | Prompt Structure | Calls / Task | Per-Call `max_output_tokens` | Total Ceiling / Task | Total API Calls |
|---|---|---:|---:|---:|---:|
| `G3_STRUCTURED_1` | 6-role structured ToT (`g3_six_role_tot.md`) | 1 | 12,288 | 12,288 | 24 |
| `COT_HIGH_CAP_1` | Minimalist CoT (`cot_minimal.md`) | 1 | 12,288 | 12,288 | 24 |
| `COT_LOW_CAP_3` | Minimalist CoT (`cot_minimal.md`) | 3 | 4,096 | 12,288 | 72 |
| **Total** | — | **5** | — | — | **120** |

Preregistered confirmatory endpoints:
- **Primary**: `G3_STRUCTURED_1 - COT_LOW_CAP_3 Vote@3` on the 18 non-implementation tasks (task-cluster bootstrap 95% CI, 100,000 iterations, seed `20261227`).
- **Key Secondary**: `G3_STRUCTURED_1 - COT_HIGH_CAP_1` on all 24 tasks (task-cluster bootstrap 95% CI, 100,000 iterations).

All 120 generations and scores are sealed by two-stage SHA-256 locks (`cycle3b_generation_lock.json` and `cycle3b_scoring_lock.json`), verified `8/8` intact with `api_error_count = 0`.

---

## 4. Phase 1 Results (Cycle 2B Replay: 72 Tasks, 432 Responses)

### 4.1 Overall and Category-Level Oracle & Single-Call Performance

| Scope ($N$ tasks) | `G3` $O_1$ | `G3` $O_3$ | `G5` $O_1$ | `G5` $O_3$ | `G3` $O_1$ − `G5` $O_3$ | 95% Bootstrap CI |
|---|---:|---:|---:|---:|---:|---|
| **Overall (72)** | 56.62 | 76.21 | 42.14 | 61.04 | −4.43 | `[-13.46, +4.61]` |
| `structural_discovery` (18) | 65.35 | 76.50 | 28.83 | 48.39 | **+16.96** | **`[+2.50, +33.15]`** |
| `empirical_anatomy` (18) | 49.72 | 69.17 | 26.94 | 49.11 | +0.61 | `[-15.37, +16.72]` |
| `logic_trap` (18) | 36.02 | 59.17 | 33.52 | 47.22 | −11.20 | `[-28.43, +6.67]` |
| `lightweight_implementation` (18) | 75.37 | **100.00** | 79.26 | **99.44** | −24.07 | `[-37.59, -10.56]` |

On `structural_discovery`, a single `G3` trajectory (`65.35`) beat even the **oracle** best-of-3 `G5` trajectory (`48.39`) by `+16.96` points (`95% CI [+2.50, +33.15]`). Conversely, on `lightweight_implementation`, both `G3` and `G5` reached near-ceiling `Oracle@3` (`100.00` and `99.44`), showing that multi-sample search dominates when a deterministic test harness acts as a free verifier.

### 4.2 Three-Term Decomposition and the Selection Bottleneck (Non-Implementation 54 Tasks)

| Scope ($N$) | `G3` $O_1$ ($S$) | `G5` $O_1$ ($M$) | `G5` $O_3$ | `G5` `Vote@3` ($V_3$) | $S - V_3$ | $G_{\text{structure}}$ | $G_{\text{search}}$ | $L_{\text{selection}}$ | Recovery $\eta$ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Non-Impl (54)** | 50.36 | 29.77 | 48.24 | 32.45 | **+17.91** | +20.60 | +18.48 | +15.79 | **14.53%** |
| `structural_discovery` (18) | 65.35 | 28.83 | 48.39 | 28.83 | +36.52 | +36.52 | +19.56 | +19.56 | 0.00% |
| `empirical_anatomy` (18) | 49.72 | 26.94 | 49.11 | 30.56 | +19.17 | +22.78 | +22.17 | +18.56 | 16.29% |
| `logic_trap` (18) | 36.02 | 33.52 | 47.22 | 37.96 | −1.94 | +2.50 | +13.70 | +9.26 | 32.43% |

Across the 54 open-ended non-implementation tasks, `G5` sampling generated a sizable `Oracle@3` search gain ($G_{\text{search}} = +18.48$ pts), yet `Vote@3` lost `85.5%` of that gain to selection failure ($L_{\text{selection}} = 15.79$ pts, $\eta = 14.53\%$, 95% CI `[-0.64%, 33.54%]`). The underlying cause was answer dispersion: `32/54` (`59.3%`) of `G5` tasks fell into the `ABC` pattern (all three samples distinct), and even when a `2-vs-1` majority (`AAB`, `17/54`) formed, `10/17` (`58.8%`) of majorities scored `< 100` (`7/17` scored `0`).

---

## 5. Phase 2 Confirmatory Results (Cycle 3B: 24 Tasks, 120 API Calls)

**Strict Confirmatory Boundary**: The two preregistered endpoints below are reproduced verbatim from the sealed `cycle3b_analysis_report.json` (`api_error_count = 0`, 8/8 lock SHA-256 verified) and are **never overwritten or filtered**.

| Confirmatory Endpoint | Scope ($N$) | Arm A Mean | Arm B Mean | Difference | 95% Bootstrap CI (100k) | Status |
|---|---|---:|---:|---:|---|---|
| **Primary**: `G3_STRUCTURED_1 - COT_LOW_CAP_3 Vote@3` | Non-Impl (18) | 39.72 | 32.24 | **+7.48** | `[-12.26, +27.93]` | **Inconclusive** (CI spans 0) |
| **Key Secondary**: `G3_STRUCTURED_1 - COT_HIGH_CAP_1` | All (24) | 50.63 | 55.33 | **−4.71** | `[-25.25, +15.83]` | **Inconclusive** (CI spans 0) |

Both confirmatory 95% confidence intervals comfortably span zero. Therefore, **Phase 2 does not establish statistical superiority** of `G3_STRUCTURED_1` over `COT_LOW_CAP_3 Vote@3`, nor of `COT_HIGH_CAP_1` over `G3_STRUCTURED_1`. All subsequent analyses in Section 6 are strictly **exploratory** (`CYCLE_3C`).

---

## 6. Exploratory Mechanistic Analyses (`CYCLE_3C`, Zero Additional API Calls)

### 6.1 P0-01: Matched 24-Task Comparison Against Cycle 2B ($C - A = (B - A) + (C - B)$)

Why did `G3_STRUCTURED_1` score `50.63` in Cycle 3B versus `56.62` in Cycle 2B—and drop sharply from `65.35` to `25.00` on `structural_discovery`? Defining $A$ = Cycle 2B full-suite `G3` mean, $B$ = Cycle 2B `G3` mean on the exact matched Cycle 3B subset, and $C$ = Cycle 3B `G3` mean yields the exact identity $C - A = (B - A)_{\text{selection}} + (C - B)_{\text{run-to-run}}$:

| Scope (C2B $N$ → C3B $N$) | $A$: C2B All `G3` | $B$: C2B Matched `G3` | $C$: C3B `G3` | $C - A$ | $B - A$ (Selection) | $C - B$ (Run-to-Run) | C3B `COT_HIGH` | C3B `LOW` `V3` | C3B `LOW` `O3` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Overall (72 → 24)** | 56.62 | 55.19 | 50.63 | −5.99 | −1.42 | −4.57 | 55.33 | — | 61.50 |
| **Non-Impl (54 → 18)** | 50.36 | 46.74 | 39.72 | −10.64 | −3.62 | −7.02 | 46.00 | 32.24 | 48.67 |
| `structural_discovery` (18 → 6) | 65.35 | 51.89 | 25.00 | **−40.35** | **−13.46** | **−26.89** | 45.50 | 35.89 | 56.00 |
| `empirical_anatomy` (18 → 6) | 49.72 | 50.56 | 37.50 | −12.22 | +0.83 | −13.06 | 59.17 | 20.28 | 41.67 |
| `logic_trap` (18 → 6) | 36.02 | 37.78 | 56.67 | +20.65 | +1.76 | +18.89 | 33.33 | 40.56 | 48.33 |
| `lightweight_implementation` (18 → 6) | 75.37 | 80.56 | 83.33 | +7.96 | +5.19 | +2.78 | 83.33 | — | **100.00** |

The `structural_discovery` drop (`-40.35` pts) decomposes cleanly into **both** an unlucky 6-task subset draw (`B - A = -13.46` pts, `33.4%`) and high single-replication stochasticity (`C - B = -26.89` pts, `66.6%`). Conversely, `logic_trap` swung positively (`C - B = +18.89` pts), illustrating why $N=6$/category with `rep=1` produces wide confidence intervals.

### 6.2 P0-02: `MAX_TOKENS` Truncation (`15/72`) and `TagOK` Decomposition

Splitting the `12,288`-token ceiling into `3 × 4,096` induced severe truncation exclusively in `COT_LOW_CAP_3` (`15/72 = 20.8%` overall; `15/54 = 27.8%` in non-implementation tasks), whereas both `1 × 12,288` arms (`G3_STRUCTURED_1` and `COT_HIGH_CAP_1`) experienced **`0/24` (`0.0%`)** `MAX_TOKENS` truncations:

- **By category (`COT_LOW_CAP_3`)**: `logic_trap` `8/18` (`44.4%`), `empirical_anatomy` `5/18` (`27.8%`), `structural_discovery` `2/18` (`11.1%`), `lightweight_implementation` `0/18` (`0.0%`).
- **Score conditioned on `finish_reason` (`COT_LOW_CAP_3`, 72 calls)**: `MAX_TOKENS` calls ($n=15$) averaged **`3.33`** pts (`6` had `TagOK=True`, `9` had `TagOK=False`), whereas `STOP` calls ($n=57$) averaged **`57.74`** pts (`55` `TagOK=True`, `2` `TagOK=False`).
- **Task-level truncation buckets (non-impl 18, *exploratory, non-causal*)**:

| `COT_LOW_CAP_3` Truncations / 3 Calls | $N$ Tasks | `G3_STRUCTURED_1` | `COT_HIGH_CAP_1` | `COT_LOW` `Vote@3` | `COT_LOW` `Oracle@3` | `G3 - LOW Vote@3` |
|---|---:|---:|---:|---:|---:|---:|
| `0 / 3` truncated | 9 | 33.33 | 66.67 | 48.15 | 64.00 | −14.81 |
| `1 / 3` truncated | 5 | 50.00 | 14.60 | 17.73 | 34.40 | +32.27 |
| `2 / 3` truncated | 2 | 62.50 | 77.50 | 29.17 | 45.00 | +33.33 |
| `3 / 3` truncated | 2 | 20.00 | 0.00 | 0.00 | 20.00 | +20.00 |
| *Pooled `>= 1 / 3` truncated* | *9* | *46.11* | *25.33* | *16.33* | *33.33* | *+29.78* |

*Methodological caveat*: Because truncation is a post-treatment variable confounded with latent task difficulty, the `0/3` vs `>=1/3` contrast (`-14.81` vs `+29.78`) is strictly **descriptive and non-causal**.

### 6.3 P0-03: Paired `COT_HIGH_CAP_1` vs `COT_LOW_CAP_3` and Recovery Rate $\eta$

| Exploratory Paired Comparison | Scope ($N$) | Mean Diff | 100k Bootstrap 95% CI | Win / Loss / Tie | LOTO Range `[min, max]` |
|---|---:|---:|---|---:|---|
| **`COT_HIGH_CAP_1 - COT_LOW Vote@3`** | Non-Impl (18) | **+13.76** | **`[+0.06, +29.50]`** | `7 / 4 / 7` | `[+8.69, +16.14]` |
| **`COT_HIGH_CAP_1 - COT_LOW Mean`** | Non-Impl (18) | **+15.61** | **`[+1.67, +31.30]`** | `8 / 4 / 6` | `[+10.65, +17.90]` |
| `COT_HIGH_CAP_1 - COT_LOW Oracle@3` | Non-Impl (18) | −2.67 | `[-16.72, +13.44]` | `3 / 5 / 10` | `[-8.71, +0.12]` |
| `G3_STRUCTURED_1 - COT_HIGH_CAP_1` | Non-Impl (18) | −6.28 | `[-29.06, +16.67]` | `5 / 7 / 6` | `[-12.53, -0.76]` |
| `G3_STRUCTURED_1 - COT_LOW Oracle@3` | Non-Impl (18) | −8.94 | `[-28.67, +10.83]` | `3 / 8 / 7` | `[-13.94, -3.59]` |
| `COT_HIGH_CAP_1 - COT_LOW Mean` | All (24) | +8.93 | `[-3.61, +22.40]` | `8 / 5 / 11` | `[+4.97, +12.22]` |
| `COT_HIGH_CAP_1 - COT_LOW Oracle@3` | All (24) | −6.17 | `[-19.92, +7.79]` | `3 / 6 / 15` | `[-10.78, -2.09]` |

**Recovery Rate $\eta$ and Required $\eta$ (Non-Impl 18)**:
- Observed `COT_LOW_CAP_3` search gain: $G = O_3 - M = 48.67 - 30.39 = 18.28$ pts, decomposed into recovered $R = V_3 - M = 1.85$ pts and selection loss $L = O_3 - V_3 = 16.43$ pts ($G = R + L$ exact).
- Observed recovery rate: **$\eta = 10.13\%$**, 100k bootstrap 95% CI **`[0.00%, 35.21%]`** (`zero_denom_count = 0`).
- **Required recovery rate** $\eta_{\text{required}} = (T - M) / (O_3 - M)$ for `COT_LOW_CAP_3` to match a single high-ceiling call:
  - To match `G3_STRUCTURED_1` (`39.72`): **$\eta_{\text{req}} = 51.06\%$** (`5.0×` the observed `10.13%`).
  - To match `COT_HIGH_CAP_1` (`46.00`): **$\eta_{\text{req}} = 85.41\%$** (`8.4×` the observed `10.13%`).

### 6.4 P0-04: Vote Failure Decomposition (`AAA` / `AAB` / `ABC`, Non-Impl 18)

| Scope ($N$) | `AAA` | `AAB` | `ABC` (%) | `Vote > Mean` | `Vote < Mean` | `Vote == Mean` | `AAB` Maj Score | `AAB` Min Score | `ABC` w/ $\ge 1$ `TagFail` | `ABC` w/ $\ge 1$ `MAX_TOKENS` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Non-Impl (18)** | 2 | 4 | **12 (66.7%)** | **1** | 0 | **17** | 31.25 | 6.25 | 5 / 12 | 8 / 12 |
| `structural_discovery` (6) | 1 | 1 | 4 (66.7%) | 0 | 0 | 6 | 0.00 | 0.00 | 2 / 4 | 2 / 4 |
| `empirical_anatomy` (6) | 0 | 2 | 4 (66.7%) | 0 | 0 | 6 | 12.50 | 12.50 | 1 / 4 | 2 / 4 |
| `logic_trap` (6) | 1 | 1 | 4 (66.7%) | 1 | 0 | 5 | 100.00 | 0.00 | 2 / 4 | 4 / 4 |

In `17/18` (`94.4%`) non-implementation tasks, `Vote@3` produced zero improvement over the single-sample expectation `Mean`: `12/18` (`66.7%`) had three distinct outputs (`ABC`, reverting to random tie-break = `Mean`), and `3` of the `4` `AAB` tasks formed a wrong or partial majority that yielded no gain over `Mean`. Moreover, `8/12` `ABC` tasks contained at least one `MAX_TOKENS` truncation and `5/12` contained at least one `TagFail`.

### 6.5 P0-05: Realized Resource Accounting (All 24 vs Non-Impl 18)

| Scope | Arm | Calls | Input Tok / Task (Mean) | Output Tok / Task (Mean) | Total Tok / Task (Mean / Med / IQR) | Cap Util / Call | Latency / Task (Mean) | `MAX_TOKENS` Rate | `TagOK` Rate |
|---|---|---:|---:|---:|---|---:|---:|---:|---:|
| **All 24** | `G3_STRUCTURED_1` | 24 | 1,376.9 | 2,794.6 | `4,171.5` / `3,400.0` / `1,553.8` | 22.7% | 7.76s | **0.0%** (0/24) | 91.7% |
| **All 24** | `COT_HIGH_CAP_1` | 24 | 741.9 | 2,425.3 | `3,167.1` / `2,720.5` / `1,850.0` | 19.7% | **6.53s** | **0.0%** (0/24) | 91.7% |
| **All 24** | `COT_LOW_CAP_3` | 72 | 2,225.6 | 6,443.4 | `8,669.0` / `7,430.5` / `5,573.5` | 52.4% | 16.84s | **20.8%** (15/72) | 84.7% |
| **Non-Impl 18** | `G3_STRUCTURED_1` | 18 | 1,335.4 | 3,051.4 | `4,386.8` / `3,400.0` / `1,730.5` | 24.8% | 8.11s | **0.0%** (0/18) | 94.4% |
| **Non-Impl 18** | `COT_HIGH_CAP_1` | 18 | 700.4 | 2,935.8 | `3,636.2` / `3,231.5` / `1,251.0` | 23.9% | **7.78s** | **0.0%** (0/18) | 94.4% |
| **Non-Impl 18** | `COT_LOW_CAP_3` | 54 | 2,101.2 | 7,602.9 | `9,704.1` / `10,431.5` / `4,663.5` | 61.9% | 19.33s | **27.8%** (15/54) | 81.5% |

Even though all three arms shared the same `12,288`-token *ceiling*, **realized** token consumption diverged dramatically: `COT_LOW_CAP_3` consumed `2.67×` as many total tokens per non-implementation task as `COT_HIGH_CAP_1` (`9,704.1` vs `3,636.2`) and `2.21×` as many as `G3_STRUCTURED_1` (`4,386.8`), while achieving lower accuracy than both.

### 6.6 P1 Auxiliary: Attribute (Trap/Clean) and Author Source Slices (All 24 Tasks)

- **By Attribute**: On `Trap` (12 tasks), `G3` `47.92`, `COT_HIGH` `74.00`, `COT_LOW Mean` `57.53`, `COT_LOW O3` `69.25` (`Vote@3` non-impl `43.37`). On `Clean` (12 tasks), `G3` `53.33`, `COT_HIGH` `36.67`, `COT_LOW Mean` `35.28`, `COT_LOW O3` `53.75` (`Vote@3` non-impl `21.11`).
- **By Author Source**: `source_a` (8 tasks): `G3` `68.75`, `HIGH` `66.63`, `LOW O3` `82.00`; `source_b` (8 tasks): `G3` `33.13`, `HIGH` `36.88`, `LOW O3` `46.25`; `source_c` (8 tasks): `G3` `50.00`, `HIGH` `62.50`, `LOW O3` `56.25`.

---

## 7. Discussion & Claim Freeze

### 7.1 Three Core Mechanistic Insights

1. **The Label-Free Selection Bottleneck Is Structural, Not Incidental**: Across two independent phases and two distinct prompting regimes (`G5` at `8,192` cap in Phase 1; `COT_LOW_CAP_3` at `4,096` cap in Phase 2), 3-sample majority voting recovered only `14.53%` and `10.13%` of `Oracle@3` search gain. Because hard open-ended tasks have large, continuous or structured output spaces (exact JSON dicts, reduced fractions, multi-field derivations), independent samples overwhelmingly diverge (`59.3%–66.7%` `ABC`).
2. **Depth-vs-Width Under a Fixed Ceiling**: Splitting a `12,288`-token ceiling into `3 × 4,096` simultaneously (a) starved hard derivations of per-call reasoning depth (`27.8%` `MAX_TOKENS` in non-impl), (b) paid `3×` prompt-input overhead and `2.67×` realized total tokens, and (c) failed to recover its `Oracle@3` upside via `Vote@3`. A single high-ceiling call (`COT_HIGH_CAP_1`) avoided truncation completely (`0/24`) and outperformed `COT_LOW_CAP_3 Vote@3` in exploratory paired analysis (`+13.76` pts, 95% CI `[+0.06, +29.50]`).
3. **Verifier-Conditioned Regimes**: On `lightweight_implementation`, where unit tests provide a deterministic verifier, `Oracle@3` reached `99.44%–100.00%` in both phases—confirming that parallel sampling is highly effective **if and only if** a reliable verifier is available.

### 7.2 Frozen Claim Boundaries (`claim_freeze_manifest.json`)

- **GREEN (Verified & Allowed)**:
  1. Phase 1 (`432` responses): `G3` Single (`56.62`) outperformed `G5` `Vote@3` (`32.45` on non-impl 54; `+17.91`, 95% CI `[+7.64, +28.33]`) and `G5` `Oracle@3` on `structural_discovery` (`+16.96`, 95% CI `[+2.50, +33.15]`).
  2. Selection bottleneck replicated: `Vote@3` recovery rate $\eta = 14.53\%$ (Phase 1, CI `[-0.64%, 33.54%]`) and $\eta = 10.13\%$ (Phase 2, CI `[0.00%, 35.21%]`).
  3. Phase 2 confirmatory outcomes were inconclusive: Primary `+7.48` (`[-12.26, +27.93]`) and Key Secondary `-4.71` (`[-25.25, +15.83]`).
  4. Phase 2 exploratory: `COT_HIGH_CAP_1` outperformed `COT_LOW_CAP_3 Vote@3` on non-impl 18 (`+13.76`, CI `[+0.06, +29.50]`) with `62.5%` fewer realized total tokens and `0/18` vs `15/54` `MAX_TOKENS` truncations.
  5. `lightweight_implementation` `Oracle@3` reached `99.44%–100.00%` in both phases.
- **YELLOW (Exploratory Hypotheses Only)**:
  - Tighter per-call ceilings (`4,096`) may degrade `Vote@3` consensus via truncation; `structural_discovery` drop combines subset selection (`-13.46`) and run-to-run variance (`-26.89`); high-cap single CoT may dominate low-cap voting when no verifier exists.
- **RED (Strictly Forbidden)**:
  - Claiming confirmatory significance for `G3` vs `COT_LOW Vote@3` or `COT_HIGH` vs `G3` in Phase 2; claiming causal proof from post-treatment `MAX_TOKENS` stratification; claiming cross-vendor generalization beyond `gemini-3.5-flash-lite`; overwriting confirmatory metrics or excluding tasks post-hoc.

---

## 8. Limitations & Threats to Validity

1. **Single Model Family**: All 552 responses were generated by `gemini-3.5-flash-lite`. Cross-vendor generalization (e.g., GPT, Claude, open-weight reasoning models) requires independent replication.
2. **Phase 2 Statistical Power**: With $N=24$ total tasks ($N=18$ non-implementation) and `rep=1` for `G3_STRUCTURED_1` and `COT_HIGH_CAP_1`, Phase 2 had wide confidence intervals (`~40` pts width) and was underpowered to detect moderate differences between `G3` and `COT_HIGH_CAP_1`.
3. **Non-Causal Truncation Stratification**: Conditioning on `MAX_TOKENS` (`0/3` vs `>=1/3`) stratifies on a post-treatment outcome correlated with latent task difficulty and cannot isolate a pure causal effect of cap length.
4. **Absence of Learned Verifiers / PRMs**: We evaluated label-free exact majority voting (`Vote@3`). Stronger learned verifiers or process reward models (PRMs) could achieve higher $\eta$ (needing $\eta \ge 51.1\%$ to match `G3` and $\eta \ge 85.4\%$ to match `COT_HIGH` on non-impl 18).

---

## 9. Reproducibility & Audit Trail

All raw generations, deterministic graders, Stage-A selection logs, and SHA-256 lock files are preserved verbatim without modification:
- **Phase 1 Replay (`CYCLE_3A`)**: `experiments/cycle3a_structure_vs_sampling/results/phase1_report.json` (432 responses from `results/cycle2b_gemini-3_5-flash-lite/production/`).
- **Phase 2 Locked Production (`CYCLE_3B`)**: `experiments/cycle3b_budget_matched_sampling/results/production/` (7 immutable files; `execution_lock_sha256: afbcc01a...`, `generation_lock_sha256: 790ade29...`, `scoring_lock_sha256: b6f4b5b2...`; 8/8 SHA-256 verified, `api_error_count = 0`).
- **Closure Analysis (`CYCLE_3C`)**: `experiments/cycle3c_zero_api_closure/scripts/run_cycle3c_closure.py`, `results/cycle3c_analysis_report.json`, `results/claim_freeze_manifest.json`, and 4 CSV tables (`cycle3c_matched_task_table.csv`, `cycle3c_truncation_analysis.csv`, `cycle3c_vote_failure_analysis.csv`, `cycle3c_resource_accounting.csv`).
- **Scientific Guards**: `AST assert == 0` across all `.py` files, LF line endings, `.tex/.pdf == 0`, zero missing-value imputation, deterministic `unittest` verification (`tests/test_cycle3c.py`).

---

## 10. Conclusion & Claim Boundaries

Under a matched `12,288`-token output ceiling on `gemini-3.5-flash-lite`, our preregistered 120-API Phase 2 experiment did not statistically separate structured six-role prompting (`G3_STRUCTURED_1`) from either single-call high-ceiling CoT (`COT_HIGH_CAP_1`) or low-ceiling 3-sample voting (`COT_LOW_CAP_3 Vote@3`). However, combining Phase 1 (432 responses) and Phase 2 (120 responses) reveals a consistent, high-confidence operational lesson: **on open-ended reasoning tasks without an external verifier, label-free 3-sample majority voting recovers only 10%–15% of `Oracle@3` search gain**, and splitting a fixed output-token ceiling into short parallel calls triggers substantial `MAX_TOKENS` truncation while more than doubling realized token consumption. Where an external deterministic verifier is available (code implementation), multi-sample search approaches ceiling (`99.4%–100%`); where no verifier exists, preserving per-call reasoning depth (`1 × 12,288`) is both more reliable and far more token-efficient than ceiling-split majority voting.
