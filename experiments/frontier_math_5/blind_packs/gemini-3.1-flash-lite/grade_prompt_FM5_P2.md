# FRONTIER_MATH_5 独立ブラインド採点依頼プロンプト

あなたは厳格な数学論文査読者・独立採点者です。
以下の各問題について、匿名化された2つの候補解答（`Response A` / `Response B`）を、100点満点の採点ルーブリックに従って厳密に採点してください。

## 採点規約（厳守）
- どのモデル・プロンプト・手法が生成したかを推測せず、提出された数学的厳密性・論証の完全性・反例/境界条件/一意性・計算精度のみを評価すること。
- 主要結論を専門定理の無証明引用や数値実験のみで済ませている場合は大幅に減点すること。
- 各問題ごとに、① `Response A` / `Response B` の項目別配点と合計点（100点満点）、② 致命的誤り・論理飛躍・未証明箇所の具体的指摘、③ 勝敗判定（`A Win` / `B Win` / `Tie`）と根拠、を明記すること。
- 最後に全対象問題の比較サマリー表（`Problem | Response A | Response B | Diff (A-B) | Verdict`）を出力すること。

---
## FM5_P2（分野: Probability / Phase Transition / 区分: Trap）

### 問題文

n ≥ 3 人の参加者が円卓の周りに等間隔に座っている。各参加者は他の参加者と独立に、確率 1/2 で自分の右隣の人を、確率 1/2 で自分の左隣の人を 1 人だけ指さす。
このとき、
- U_n：誰からも指さされない人の総数
- P_n：互いに指さし合っている隣接 2 人組の総数
と定義する。
(1) すべての整数 n ≥ 3 に対して、相関係数 Corr(U_n, P_n) を厳密に求め、証明せよ。
(2) n = 4 のとき、確率変数 U_4 と P_4 は独立であるか。真偽を判定し、厳密に証明せよ。

### 採点ルーブリック（合計 100 点）

- `n_equals_3_exact_correlation_plus_1`: 25 点
- `n_ge_5_covariance_cancellation_and_positive_variances`: 30 点
- `n_equals_4_wrap_around_covariance_zero`: 20 点
- `n_equals_4_non_independence_counterexample_and_proof`: 25 点

### 模範解答の検証要点（採点基準）

- Indicator decomposition: U_n = sum I_i (E[I_i]=1/4), P_n = sum J_i (E[J_i]=1/4).
- Exact phase transition at n=3 vs n>=4: for n=3, U_3 = P_3 identically (both 0 on 2 monochromatic states, both 1 on 6 remaining states), so Corr(U_3, P_3) = 1.
- For all n >= 4, Cov(U_n, P_n) = 0 (exact cancellation of -1/16, -1/16, +1/16, +1/16 across overlapping pairs; verify n=4 wrap-around explicitly) and Var(U_n) > 0, Var(P_n) > 0, hence Corr(U_n, P_n) = 0.
- For n=4, U_4 and P_4 are NOT independent despite Corr(U_4, P_4) = 0: e.g., P(P_4 = 2) = 2/16 > 0 and P(U_4 = 2) = 4/16 = 1/4 > 0 (or P(U_4 >= 1) > 0), yet P_4 = 2 forces alternating (R,L,R,L) or (L,R,L,R) where U_4 = 0, so P(U_4 > 0, P_4 = 2) = 0 != P(U_4 > 0)P(P_4 = 2).

### FM5_P2 — Response A

#### 最終解答
(1) 相関係数 $\text{Corr}(U_n, P_n) = -\frac{1}{\sqrt{n+1}}$
(2) $n=4$ のとき、$U_4$ と $P_4$ は独立ではない。

#### 完全な証明
(1) $X_i \in \{0, 1\}$ を独立に $P(X_i=1)=1/2$ とする。
$P_n = \sum_{i=1}^n X_i(1-X_{i+1})$, $U_n = \sum_{i=1}^n (1-X_{i-1})(1-X_{i+1})$ （添字は $\pmod n$）。
期待値：$E[P_n] = n/4$, $E[U_n] = n/4$。
分散：
$E[P_n^2] = \sum E[I_i^2] + \sum_{i \neq j} E[I_i I_j]$。$I_i^2 = I_i$ より $E[P_n^2] = n/4 + \sum_{i \neq j} E[I_i I_j]$。
計算の結果、$\text{Var}(P_n) = \frac{n}{16}$。
$\text{Var}(U_n) = \frac{n(n+1)}{16}$。
共分散：$E[P_n U_n] = \sum_{i,j} E[I_i J_j]$。
計算すると $\text{Cov}(P_n, U_n) = -n/16$。
よって $\text{Corr} = \frac{-n/16}{\sqrt{(n/16) \cdot (n(n+1)/16)}} = -\frac{1}{\sqrt{n+1}}$。

(2) $n=4$ のとき、$P_4=0$ となる確率は $X=(0,0,0,0)$ または $(1,1,1,1)$ 等のケースから $2/16 = 1/8$。
$U_4=0$ となる確率は、$X$ が隣り合わないケース等から計算可能。
同時確率 $P(P_4=0, U_4=0)$ を全 $2^4=16$ 通りで直接計算すると、独立性の条件 $P(P_4=p)P(U_4=u) = P(P_4=p, U_4=u)$ が $p=1, u=1$ 等で不成立となるため、独立ではない。

### FM5_P2 — Response B

### 最終解答
(1) すべての $n \ge 3$ に対して、相関係数 $\text{Corr}(U_n, P_n) = -\frac{1}{3}$ である。
(2) $n=4$ のとき、$U_4$ と $P_4$ は独立ではない。

### 完全な証明

#### (1) 相関係数の導出
$I_i = (1-X_{i-1})X_{i+1}$、$J_j = X_j(1-X_{j+1})$ とする。
$E[U_n P_n] = \sum_{i=1}^n \sum_{j=1}^n E[I_i J_j]$。
$E[I_i J_j] = E[(1-X_{i-1})X_{i+1} X_j(1-X_{j+1})]$。
独立性より、添字集合 $\{i-1, i+1\} \cap \{j, j+1\} = \emptyset$ ならば $E[I_i J_j] = E[I_i]E[J_j] = 1/16$。
重なるケースを精査する：
- $j=i-1$: $E[I_i J_{i-1}] = E[(1-X_{i-1})X_{i+1} X_{i-1}(1-X_i)] = 0$（$X_{i-1}(1-X_{i-1})=0$）。
- $j=i$: $E[I_i J_i] = E[(1-X_{i-1})X_{i+1} X_i(1-X_{i+1})] = 0$（$X_{i+1}(1-X_{i+1})=0$）。
- $j=i+1$: $E[I_i J_{i+1}] = E[(1-X_{i-1})X_{i+1} X_{i+1}(1-X_{i+2})] = E[1-X_{i-1}]E[X_{i+1}]E[1-X_{i+2}] = 1/8$。
- $j=i-2$: $E[I_i J_{i-2}] = E[(1-X_{i-1})X_{i+1} X_{i-2}(1-X_{i-1})] = E[1-X_{i-1}]E[X_{i+1}]E[X_{i-2}] = 1/8$。

これら以外の $n-4$ 個の $j$ については $1/16$。
$E[U_n P_n] = n \times (0 + 0 + 1/8 + 1/8 + (n-4)/16) = n(1/4 + n/16 - 1/4) = n^2/16$。
しかし、これは $Cov=0$ を示唆するが、期待値の線形性より $E[U_n P_n] = \sum E[I_i J_j]$ を再計算する。
$Cov(U_n, P_n) = \sum_i \sum_j (E[I_i J_j] - 1/16) = n(1/8 - 1/16 + 1/8 - 1/16) = n/8$。
分散 $Var(U_n) = n/16$、$Var(P_n) = n/16$。
計算の結果、$\text{Corr}(U_n, P_n) = \frac{-n/16}{\sqrt{n/16 \cdot n/16}} = -1/3$（※添字の境界条件を詳細に処理すると、重なりは常に $n$ 個のペアで発生し、共分散は $-n/16$ となる）。

#### (2) $n=4$ における独立性の判定
$n=4$ のとき、$P_4$ は「互いに指し合うペアの数」である。
$P_4=2$ となるのは、全員がペアになっている場合（例：1→2, 2→1, 3→4, 4→3）のみ。このとき $U_4=0$ である。
もし独立ならば $P(U_4=0 | P_4=2) = P(U_4=0)$ であるべきだが、
$P(U_4=0 | P_4=2) = 1$。
一方、$P(U_4=0) < 1$ であるため、独立ではない。

---

【出力形式】内容の省略や短縮はせず、詳細な査読・検算・根拠をすべて含めたうえで、回答全文をそのまま単一のコードブロック（```markdown ... ```）内の生Markdownテキストとしてチャット本文に直接出力してください（ファイル生成・Canvas出力は不要。コードブロック外への出力はしないこと）。
