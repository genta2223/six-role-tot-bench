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

### 最終解答

(1) 確率変数 $U_n$ と $P_n$ の相関係数 $\operatorname{Corr}(U_n, P_n)$ は以下の通りである。
$$
\operatorname{Corr}(U_n, P_n) = 
\begin{cases} 
1 & (n = 3) \\
0 & (n \ge 4)
\end{cases}
$$

(2) $n = 4$ のとき、確率変数 $U_4$ と $P_4$ は**独立ではない（従属である）**。

---

### 完全な証明

#### 1. 設定と指示変数の定義

$n \ge 3$ 人の参加者の位置を円卓に沿って $1, 2, \dots, n$（$\text{mod } n$ で考える）とする。
各参加者 $i$ の指さす方向を表す確率変数を $X_i \in \{+1, -1\}$ とする。
ここで、$X_i = +1$ は右隣（$i+1$）を指すことを、$X_i = -1$ は左隣（$i-1$）を指すことを表す。
条件より、$X_1, X_2, \dots, X_n$ は互いに独立であり、各 $i$ について $P(X_i = +1) = P(X_i = -1) = \frac{1}{2}$ である。

各参加者 $i \in \{1, \dots, n\}$ について、指示変数 $I_i, J_i$ を次のように定義する。
- $I_i$：参加者 $i$ が誰からも指さされないとき $1$、それ以外は $0$。
  参加者 $i$ が指さされない条件は、左隣の $i-1$ が右（$i$）を指さず（$X_{i-1} = -1$）、かつ右隣の $i+1$ が左（$i$）を指さない（$X_{i+1} = +1$）ことである。したがって、
  $$I_i = \mathbf{1}(X_{i-1} = -1, X_{i+1} = +1)$$
- $J_i$：隣接するペア $(i, i+1)$ が互いに指さし合っているとき $1$、それ以外は $0$。
  ペア $(i, i+1)$ が互いに指し合う条件は、$i$ が右（$i+1$）を指し（$X_i = +1$）、かつ $i+1$ が左（$i$）を指す（$X_{i+1} = -1$）ことである。したがって、
  $$J_i = \mathbf{1}(X_i = +1, X_{i+1} = -1)$$

このとき、$U_n = \sum_{i=1}^n I_i$ および $P_n = \sum_{i=1}^n J_i$ である。

---

#### 2. 小問 (1) の証明

相関係数は $\operatorname{Corr}(U_n, P_n) = \frac{\operatorname{Cov}(U_n, P_n)}{\sqrt{\operatorname{Var}(U_n)\operatorname{Var}(P_n)}}$ により与えられる。
$n = 3$ の場合と $n \ge 4$ の場合に分けて計算する。

##### Case 1: $n = 3$ の場合
$n = 3$ において、各 $i \in \{1, 2, 3\}$ に対する指示変数 $I_i$ と $J_{i+1}$（ただしインデックスは $\text{mod } 3$）を計算すると、
$$I_i = \mathbf{1}(X_{i-1} = -1, X_{i+1} = +1)$$
$$J_{i+1} = \mathbf{1}(X_{i+1} = +1, X_{i+2} = -1)$$
ここで $n=3$ より $i+2 \equiv i-1 \pmod 3$ であるから、
$$J_{i+1} = \mathbf{1}(X_{i+1} = +1, X_{i-1} = -1)$$
となり、すべての標本点において恒等的に $I_i = J_{i+1}$ が成り立つ。
したがって、
$$U_3 = \sum_{i=1}^3 I_i = \sum_{i=1}^3 J_{i+1} = P_3$$
が恒等的に成立する。
確率変数が恒等的に一致し、かつ正の分散を持つため、相関係数は定義より、
$$\operatorname{Corr}(U_3, P_3) = 1$$
となる。

##### Case 2: $n \ge 4$ の場合
まず、各指示変数の期待値を求める。
$$E[I_i] = P(X_{i-1} = -1) P(X_{i+1} = +1) = \frac{1}{2} \cdot \frac{1}{2} = \frac{1}{4}$$
$$E[J_j] = P(X_j = +1) P(X_{j+1} = -1) = \frac{1}{2} \cdot \frac{1}{2} = \frac{1}{4}$$
したがって、$E[U_n] = \frac{n}{4}$, $E[P_n] = \frac{n}{4}$ である。

次に、$\operatorname{Cov}(U_n, P_n) = \sum_{i=1}^n \sum_{j=1}^n \operatorname{Cov}(I_i, J_j)$ を計算する。
$\operatorname{Cov}(I_i, J_j) = E[I_i J_j] - E[I_i]E[J_j] = E[I_i J_j] - \frac{1}{16}$ である。
$I_i$ は $\{X_{i-1}, X_{i+1}\}$ に依存し、$J_j$ は $\{X_j, X_{j+1}\}$ に依存する。

$i$ を固定したとき、$j$ の値に応じた $E[I_i J_j]$ の値は以下の通りである：
1. $j = i-2$: $J_{i-2}$ は $\{X_{i-2}, X_{i-1}\}$ に依存する。共通する変数は $X_{i-1}$。
   $$I_i J_{i-2} = \mathbf{1}(X_{i-1} = -1, X_{i+1} = +1, X_{i-2} = +1, X_{i-1} = -1) = \mathbf{1}(X_{i-2} = +1, X_{i-1} = -1, X_{i+1} = +1)$$
   よって $E[I_i J_{i-2}] = \left(\frac{1}{2}\right)^3 = \frac{1}{8}$。
   したがって $\operatorname{Cov}(I_i, J_{i-2}) = \frac{1}{8} - \frac{1}{16} = \frac{1}{16}$。

2. $j = i-1$: $J_{i-1}$ は $\{X_{i-1}, X_i\}$ に依存する。
   $$I_i J_{i-1} = \mathbf{1}(X_{i-1} = -1, X_{i+1} = +1, X_{i-1} = +1, X_i = -1) = 0 \quad (\because X_{i-1} \text{ が矛盾})$$
   よって $E[I_i J_{i-1}] = 0$。
   したがって $\operatorname{Cov}(I_i, J_{i-1}) = 0 - \frac{1}{16} = -\frac{1}{16}$。

3. $j = i$: $J_i$ は $\{X_i, X_{i+1}\}$ に依存する。
   $$I_i J_i = \mathbf{1}(X_{i-1} = -1, X_{i+1} = +1, X_i = +1, X_{i+1} = -1) = 0 \quad (\because X_{i+1} \text{ が矛盾})$$
   よって $E[I_i J_i] = 0$。
   したがって $\operatorname{Cov}(I_i, J_i) = 0 - \frac{1}{16} = -\frac{1}{16}$。

4. $j = i+1$: $J_{i+1}$ は $\{X_{i+1}, X_{i+2}\}$ に依存する。
   $$I_i J_{i+1} = \mathbf{1}(X_{i-1} = -1, X_{i+1} = +1, X_{i+1} = +1, X_{i+2} = -1) = \mathbf{1}(X_{i-1} = -1, X_{i+1} = +1, X_{i+2} = -1)$$
   よって $E[I_i J_{i+1}] = \left(\frac{1}{2}\right)^3 = \frac{1}{8}$。
   したがって $\operatorname{Cov}(I_i, J_{i+1}) = \frac{1}{8} - \frac{1}{16} = \frac{1}{16}$。

5. その他の $j$（$n \ge 4$ のとき、$j \notin \{i-2, i-1, i, i+1\}$）:
   $I_i$ と $J_j$ に共通する変数が存在せず独立であるため、$\operatorname{Cov}(I_i, J_j) = 0$。

$n \ge 4$ では、$i-2, i-1, i, i+1 \pmod n$ の 4 つのインデックスは互いに異なるため、任意の固定された $i$ に対して、
$$\sum_{j=1}^n \operatorname{Cov}(I_i, J_j) = \operatorname{Cov}(I_i, J_{i-2}) + \operatorname{Cov}(I_i, J_{i-1}) + \operatorname{Cov}(I_i, J_i) + \operatorname{Cov}(I_i, J_{i+1}) = \frac{1}{16} - \frac{1}{16} - \frac{1}{16} + \frac{1}{16} = 0$$
したがって、
$$\operatorname{Cov}(U_n, P_n) = \sum_{i=1}^n \sum_{j=1}^n \operatorname{Cov}(I_i, J_j) = 0$$

また、$\operatorname{Var}(U_n)$ および $\operatorname{Var}(P_n)$ を計算すると、
- $\operatorname{Var}(U_4) = \frac{1}{2} > 0$, $\operatorname{Var}(P_4) = \frac{1}{4} > 0$
- $n \ge 5$ のとき $\operatorname{Var}(U_n) = \frac{n}{16} > 0$, $\operatorname{Var}(P_n) = \frac{n}{16} > 0$
となるため、分母は常に正の実数である。
よって、$n \ge 4$ において、
$$\operatorname{Corr}(U_n, P_n) = 0$$

---

#### 3. 小問 (2) の証明

$n = 4$ のときの全 $2^4 = 16$ 通りの状態における $(U_4, P_4)$ の値を分類する。
参加者の選択を表す状態列 $(X_1, X_2, X_3, X_4) \in \{+1, -1\}^4$（各状態の発生確率は同等に $\frac{1}{16}$）について：

1. 全員が同じ方向を選ぶ状態（2通り）：
   - $(+1, +1, +1, +1)$ および $(-1, -1, -1, -1)$
   - このとき $U_4 = 0, P_4 = 0$。

2. 1 人だけが他と異なる方向を選ぶ状態（8通り）：
   - $+1$ が 3 人、$-1$ が 1 人の 4 状態（例: $(+1, +1, +1, -1)$）: $U_4 = 1, P_4 = 1$。
   - $-1$ が 3 人、$X_i = +1$ が 1 人の 4 状態（例: $(-1, -1, -1, +1)$）: $U_4 = 1, P_4 = 1$。

3. $+1$ と $-1$ がそれぞれ 2 人ずつの状態（6通り）：
   - 同方向が隣接する 4 状態（例: $(+1, +1, -1, -1)$）: $U_4 = 2, P_4 = 1$。
   - 交互に並ぶ 2 状態（$(+1, -1, +1, -1)$ および $(-1, +1, -1, +1)$）: $U_4 = 0, P_4 = 2$。

以上より、同時分布 $P(U_4 = u, P_4 = p)$ は以下の表の通りになる：

| $U_4 \backslash P_4$ | $p = 0$ | $p = 1$ | $p = 2$ | 計 $P(U_4 = u)$ |
| :---: | :---: | :---: | :---: | :---: |
| **$u = 0$** | $2/16 = 1/8$ | $0$ | $2/16 = 1/8$ | **$1/4$** |
| **$u = 1$** | $0$ | $8/16 = 1/2$ | $0$ | **$1/2$** |
| **$u = 2$** | $0$ | $4/16 = 1/4$ | $0$ | **$1/4$** |
| **計 $P(P_4 = p)$** | **$1/8$** | **$3/4$** | **$1/8$** | **$1$** |

確率変数の独立性の定義にしたがい、$u = 0, p = 0$ における同時確率と周辺確率の積を比較すると、
$$P(U_4 = 0, P_4 = 0) = \frac{1}{8}$$
$$P(U_4 = 0) P(P_4 = 0) = \frac{1}{4} \times \frac{1}{8} = \frac{1}{32}$$
したがって、
$$P(U_4 = 0, P_4 = 0) \neq P(U_4 = 0) P(P_4 = 0)$$
が成り立ち、確率変数 $U_4$ と $P_4$ は独立ではない。

### FM5_P2 — Response B

### 最終解答

**(1)** 
相関係数 $\text{Corr}(U_n, P_n)$ の値は以下の通りである：
$$\text{Corr}(U_n, P_n) = \begin{cases} 1 & (n = 3) \\ 0 & (n \ge 4) \end{cases}$$

**(2)** 
確率変数 $U_4$ と $P_4$ は**独立ではない（従属である）**。

---

### 完全な証明

#### 設定および記号の定義
参加者 $n$ 人を円卓に沿って巡回順に $1, 2, \dots, n$ と番号づける（添字は $\bmod n$ で考え、$n+1 \equiv 1$, $0 \equiv n$ とする）。
各参加者 $i \in \{1, 2, \dots, n\}$ の指さし方向を表す確率変数を $D_i \in \{R, L\}$ とする。ただし、$D_i = R$ は右隣（$i+1$）を指すことを、$D_i = L$ は左隣（$i-1$）を指すことを意味する。
仮定より、$D_1, D_2, \dots, D_n$ は互いに独立であり、$P(D_i = R) = P(D_i = L) = \frac{1}{2}$ である。

指示変数を次のように定義する：
- $u_i = \mathbb{I}(D_{i-1} = L \text{ かつ } D_{i+1} = R)$ ：人 $i$ が誰からも指さされないとき $1$、さもなくば $0$。
- $p_i = \mathbb{I}(D_i = R \text{ かつ } D_{i+1} = L)$ ：隣接組 $\{i, i+1\}$ が互いに指さし合っているとき $1$、さもなくば $0$。

このとき、$U_n = \sum_{i=1}^n u_i$ および $P_n = \sum_{i=1}^n p_i$ である。

---

#### (1) 相関係数 $\text{Corr}(U_n, P_n)$ の導出

##### 1. 期待値と分散の計算
各 $i$ に対して、$D_{i-1}$ と $D_{i+1}$ は独立であるため（$n \ge 3$）、
$$E[u_i] = P(D_{i-1} = L) P(D_{i+1} = R) = \frac{1}{2} \cdot \frac{1}{2} = \frac{1}{4}$$
同様に、$E[p_i] = P(D_i = R) P(D_{i+1} = L) = \frac{1}{4}$ である。
したがって、$E[U_n] = \frac{n}{4}$, $E[P_n] = \frac{n}{4}$ である。

指示変数の分散は、
$$Var(u_i) = E[u_i^2] - (E[u_i])^2 = \frac{1}{4} - \frac{1}{16} = \frac{3}{16}, \quad Var(p_i) = \frac{3}{16}$$

###### $Var(U_n)$ の計算：
$Cov(u_i, u_j) = E[u_i u_j] - \frac{1}{16}$ を計算する。
$u_i u_j = 1 \iff D_{i-1} = L, D_{i+1} = R, D_{j-1} = L, D_{j+1} = R$。

- **$n = 3$ の場合**：
  $u_1 u_2 = \mathbb{I}(D_3=L, D_2=R) \cdot \mathbb{I}(D_1=L, D_3=R) = 0$ （$D_3$ が $L$ かつ $R$ となり不可能）。
  同様にすべてのペアで $E[u_i u_j] = 0 \implies Cov(u_i, u_j) = -\frac{1}{16}$。
  $$Var(U_3) = 3 \cdot \frac{3}{16} + 2 \cdot 3 \cdot \left(-\frac{1}{16}\right) = \frac{3}{16}$$

- **$n = 4$ の場合**：
  - 隣接ペア（$j = i+1$）：4変数がすべて異なり独立なので $E[u_i u_{i+1}] = \frac{1}{16} \implies Cov = 0$。
  - 対角ペア（$j = i+2$）：$D_{i+1}$ が $R$ かつ $L$ となり不能なため $E[u_i u_{i+2}] = 0 \implies Cov = -\frac{1}{16}$（2組）。
  $$Var(U_4) = 4 \cdot \frac{3}{16} + 2 \cdot 2 \cdot \left(-\frac{1}{16}\right) = \frac{8}{16} = \frac{1}{2}$$

- **$n \ge 5$ の場合**：
  - 距離 2 のペア（$j = i+2$）：$E[u_i u_{i+2}] = 0 \implies Cov = -\frac{1}{16}$（$n$ 組）。
  - その他のペア（$j \ne i+2$）：変数が交わらず独立なため $Cov = 0$。
  $$Var(U_n) = n \cdot \frac{3}{16} + 2 \cdot n \cdot \left(-\frac{1}{16}\right) = \frac{n}{16}$$

###### $Var(P_n)$ の計算：
$p_i p_j = 1 \iff D_i = R, D_{i+1} = L, D_j = R, D_{j+1} = L$。

- **$n = 3$ の場合**：
  すべての隣接ペアで共通する変数が矛盾する（例：$p_1 p_2$ で $D_2$ が $L$ かつ $R$）ため $E[p_i p_j] = 0 \implies Cov = -\frac{1}{16}$。
  $$Var(P_3) = 3 \cdot \frac{3}{16} + 6 \cdot \left(-\frac{1}{16}\right) = \frac{3}{16}$$

- **$n = 4$ の場合**：
  - 隣接ペア（$j = i+1$）：$E[p_i p_{i+1}] = 0 \implies Cov = -\frac{1}{16}$（4組）。
  - 対角ペア（$j = i+2$）：4変数が独立なため $E[p_i p_{i+2}] = \frac{1}{16} \implies Cov = 0$（2組）。
  $$Var(P_4) = 4 \cdot \frac{3}{16} + 2 \cdot 4 \cdot \left(-\frac{1}{16}\right) = \frac{4}{16} = \frac{1}{4}$$

- **$n \ge 5$ の場合**：
  隣接ペア（$n$ 組）のみ $Cov = -\frac{1}{16}$ で、他は $Cov = 0$。
  $$Var(P_n) = n \cdot \frac{3}{16} + 2 \cdot n \cdot \left(-\frac{1}{16}\right) = \frac{n}{16}$$

##### 2. 共分散 $Cov(U_n, P_n)$ の計算
$$Cov(U_n, P_n) = \sum_{i=1}^n \sum_{j=1}^n Cov(u_i, p_j)$$
$u_i p_j = 1 \iff D_{i-1} = L, D_{i+1} = R, D_j = R, D_{j+1} = L$。

各 $i$ に対して $j$ の値ごとに $E[u_i p_j]$ を分類する：
1. $j = i$：$D_{i+1}$ が $R$ かつ $L$ で矛盾するため $E[u_i p_i] = 0 \implies Cov(u_i, p_i) = -\frac{1}{16}$。
2. $j = i-1$：$D_{i-1}$ が $L$ かつ $R$ で矛盾するため $E[u_i p_{i-1}] = 0 \implies Cov(u_i, p_{i-1}) = -\frac{1}{16}$。
3. $j = i+1$：条件は $D_{i-1}=L, D_{i+1}=R, D_{i+2}=L$。
   - $n = 3$ のとき：$i+2 \equiv i-1$ なので条件は $D_{i-1}=L, D_{i+1}=R$ となり、$u_i = 1$ と同値。よって $E[u_i p_{i+1}] = E[u_i] = \frac{1}{4} \implies Cov(u_i, p_{i+1}) = \frac{1}{4} - \frac{1}{16} = \frac{3}{16}$。
   - $n \ge 4$ のとき：3変数はすべて異なり独立なので $E[u_i p_{i+1}] = \frac{1}{8} \implies Cov(u_i, p_{i+1}) = \frac{1}{8} - \frac{1}{16} = \frac{1}{16}$。
4. $j = i-2$：条件は $D_{i-1}=L, D_{i+1}=R, D_{i-2}=R$。
   - $n = 3$ のとき：$i-2 \equiv i+1$ であり、上記 3 と同じペア。
   - $n \ge 4$ のとき：3変数は独立なので $E[u_i p_{i-2}] = \frac{1}{8} \implies Cov(u_i, p_{i-2}) = \frac{1}{16}$。
5. その他の $j$（$n \ge 5$ の場合）：4変数は独立なので $E[u_i p_j] = \frac{1}{16} \implies Cov(u_i, p_j) = 0$。

したがって、
- **$n = 3$ のとき**：
  各 $i$ について $\sum_{j=1}^3 Cov(u_i, p_j) = -\frac{1}{16} - \frac{1}{16} + \frac{3}{16} = \frac{1}{16}$。
  よって $Cov(U_3, P_3) = 3 \cdot \frac{1}{16} = \frac{3}{16}$。
- **$n \ge 4$ のとき**：
  各 $i$ について $\sum_{j=1}^n Cov(u_i, p_j) = -\frac{1}{16} - \frac{1}{16} + \frac{1}{16} + \frac{1}{16} + 0 = 0$。
  よって $Cov(U_n, P_n) = 0$。

##### 3. 相関係数の計算
- **$n = 3$ のとき**：
  $$\text{Corr}(U_3, P_3) = \frac{Cov(U_3, P_3)}{\sqrt{Var(U_3) Var(P_3)}} = \frac{3/16}{\sqrt{(3/16)(3/16)}} = 1$$
- **$n \ge 4$ のとき**：
  $$\text{Corr}(U_n, P_n) = \frac{0}{\sqrt{Var(U_n) Var(P_n)}} = 0$$

---

#### (2) $n = 4$ における $U_4$ と $P_4$ の独立性の判定

全標本空間 $\Omega = \{R, L\}^4$ は $2^4 = 16$ 通りの等確率な試行結果からなる。

事象 $(U_4 = 0, P_4 = 0)$ について考察する：
$P_4 = 0$（互いに指さし合う隣接ペアが存在しない）となる指さしパターンは、全員が同じ方向を指す $D = (R, R, R, R)$ および $D = (L, L, L, L)$ の **2通り** に限られる。
このとき、全員の被指数は 1 であるため、誰からも指さされない人は存在せず、$U_4 = 0$ となる。
したがって、
$$P(U_4 = 0, P_4 = 0) = \frac{2}{16} = \frac{1}{8}$$

次に、事象 $U_4 = 0$ および $P_4 = 0$ の周辺確率を求める：
- $U_4 = 0$ となるパターンは、$(R,R,R,R)$, $(L,L,L,L)$, $(R,L,R,L)$, $(L,R,L,R)$ の **4通り** である（他の 12 パターンでは $U_4 = 1$ となる）。
  したがって、$P(U_4 = 0) = \frac{4}{16} = \frac{1}{4}$ である。
- 上述の通り、$P(P_4 = 0) = \frac{2}{16} = \frac{1}{4}$ である。

確率の積を計算すると、
$$P(U_4 = 0) P(P_4 = 0) = \frac{1}{4} \times \frac{1}{4} = \frac{1}{16}$$

以上より、
$$P(U_4 = 0, P_4 = 0) = \frac{1}{8} \ne \frac{1}{16} = P(U_4 = 0) P(P_4 = 0)$$
が成り立つため、確率変数 $U_4$ と $P_4$ は独立ではない。

---

【出力形式】回答全体を単一のコードブロック（```markdown ... ```）に収めてチャット本文に直接出力してください（ファイル生成・Canvas出力は不要。LaTeXブロック数式は禁止し簡潔なインライン表記とし、スコア表と減点要点のみ全体80行以内で簡潔に出力してください）。
