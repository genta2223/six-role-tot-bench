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
- For n=4, U_4 and P_4 are NOT independent despite Corr(U_4, P_4) = 0: e.g., P(P_4 = 2) = 2/16 > 0 and P(U_4 = 2) = 2/16 > 0 (or P(U_4 >= 1) > 0), yet P_4 = 2 forces alternating (R,L,R,L) or (L,R,L,R) where U_4 = 0, so P(U_4 > 0, P_4 = 2) = 0 != P(U_4 > 0)P(P_4 = 2).

### FM5_P2 — Response A

### 最終解答
(1) すべての整数 $n \ge 3$ に対して、
$$\mathrm{Corr}(U_n, P_n) = \begin{cases} 1 & (n = 3), \\ 0 & (n \ge 4). \end{cases}$$

(2) **偽**（$U_4$ と $P_4$ は独立ではない）。

### 完全な証明

#### 準備：確率変数の代数表示と直交性

円卓上の $n$ 人の参加者を巡回群 $\mathbb{Z}/n\mathbb{Z} = \{0, 1, \dots, n-1\}$（右隣の向きに番号が増えるものとする）で番号付けする。各 $i \in \mathbb{Z}/n\mathbb{Z}$ に対し、独立な確率変数 $X_i \in \{+1, -1\}$ を
$$X_i = \begin{cases} +1 & (\text{参加者 } i \text{ が右隣 } i+1 \text{ を指さすとき}), \\ -1 & (\text{参加者 } i \text{ が左隣 } i-1 \text{ を指さすとき}) \end{cases}$$
と定める。仮定より $X_0, \dots, X_{n-1}$ は互いに独立で、$\mathbb{P}(X_i = +1) = \mathbb{P}(X_i = -1) = \frac{1}{2}$ である。したがって各 $i$ について $\mathbb{E}[X_i] = 0$ および $X_i^2 = 1$ が成り立つ。

$n \ge 3$ より、$\mathbb{Z}/n\mathbb{Z}$ において $1 \not\equiv 0 \pmod n$ かつ $2 \not\equiv 0 \pmod n$ である。よって任意の $i, j \in \mathbb{Z}/n\mathbb{Z}$ について、
- $i - 1 \neq i + 1$（参加者 $i$ に指さし得る2人は相異なる）、
- $j \neq j + 1$（隣接する2人組は相異なる2人からなり、さらに相異なる2つの添字 $j, k$ が $\{j, j+1\} = \{k, k+1\}$ を満たすなら $j \equiv k+1$ かつ $j+1 \equiv k \pmod n$ より $2 \equiv 0 \pmod n$ となり矛盾するため、$n$ 組の隣接ペア $\{j, j+1\}$（$j \in \mathbb{Z}/n\mathbb{Z}$）は重複なくすべて相異なる）。

ここで、指示変数をそれぞれ次のように表す。
- 参加者 $i$ が誰からも指さされない条件は $X_{i-1} = -1$ かつ $X_{i+1} = +1$ であるから、その指示変数 $A_i$ は
  $$A_i = \frac{1 - X_{i-1}}{2}\cdot\frac{1 + X_{i+1}}{2} = \frac{1}{4}\bigl(1 - X_{i-1} + X_{i+1} - X_{i-1}X_{i+1}\bigr).$$
- 隣接2人組 $\{j, j+1\}$ が互いに指さし合う条件は $X_j = +1$ かつ $X_{j+1} = -1$ であるから、その指示変数 $B_j$ は
  $$B_j = \frac{1 + X_j}{2}\cdot\frac{1 - X_{j+1}}{2} = \frac{1}{4}\bigl(1 + X_j - X_{j+1} - X_j X_{j+1}\bigr).$$

$i, j$ を $\mathbb{Z}/n\mathbb{Z}$ 全体で動かして和をとると、$\sum_{i} X_{i-1} = \sum_{i} X_i = \sum_{i} X_{i+1}$ より1次項がすべて相殺し、
$$U_n = \frac{n}{4} - \frac{1}{4}\sum_{i \in \mathbb{Z}/n\mathbb{Z}} X_{i-1}X_{i+1}, \qquad P_n = \frac{n}{4} - \frac{1}{4}\sum_{j \in \mathbb{Z}/n\mathbb{Z}} X_j X_{j+1}$$
を得る。

次の基本性質を用いる。

**補題.** $a, b, c, d \in \mathbb{Z}/n\mathbb{Z}$ が $a \neq b$ かつ $c \neq d$ を満たすとする。このとき、
$$\mathbb{E}[X_a X_b] = 0, \qquad \mathbb{E}[X_a X_b X_c X_d] = \begin{cases} 1 & (\{a, b\} = \{c, d\}), \\ 0 & (\{a, b\} \neq \{c, d\}). \end{cases}$$

*補題の証明.* $a \neq b$ より $X_a, X_b$ は独立なので $\mathbb{E}[X_a X_b] = \mathbb{E}[X_a]\mathbb{E}[X_b] = 0$。次に $\{a, b\} = \{c, d\}$ のときは $X_a X_b X_c X_d = X_a^2 X_b^2 = 1$ より期待値は $1$。一方 $\{a, b\} \neq \{c, d\}$ のとき、$a \neq b$ かつ $c \neq d$ なので、$a, b, c, d$ の中にはちょうど1回だけ現れる添字 $m$ が少なくとも1つ存在する。独立性より積の期待値から $\mathbb{E}[X_m] = 0$ が括り出せるため、$\mathbb{E}[X_a X_b X_c X_d] = 0$ である。$\square$

---

#### (1) の証明

すべての $i, j \in \mathbb{Z}/n\mathbb{Z}$ で $i-1 \neq i+1$ および $j \neq j+1$ であるから、補題と期待値の線形性より
$$\mathbb{E}[U_n] = \mathbb{E}[P_n] = \frac{n}{4}.$$
したがって、
$$U_n - \mathbb{E}[U_n] = -\frac{1}{4}\sum_{i \in \mathbb{Z}/n\mathbb{Z}} X_{i-1}X_{i+1}, \qquad P_n - \mathbb{E}[P_n] = -\frac{1}{4}\sum_{j \in \mathbb{Z}/n\mathbb{Z}} X_j X_{j+1}.$$

まず $\mathrm{Var}(P_n)$ を求める。先に示した通り $n$ 個の2元集合 $\{j, j+1\}$（$j \in \mathbb{Z}/n\mathbb{Z}$）は互いに相異なるので、補題より
$$\mathrm{Var}(P_n) = \frac{1}{16}\sum_{j, k \in \mathbb{Z}/n\mathbb{Z}} \mathbb{E}[X_j X_{j+1} X_k X_{k+1}] = \frac{n}{16} > 0 \qquad (\forall n \ge 3).$$

次に $n = 3$ と $n \ge 4$ に分けて $\mathrm{Var}(U_n)$ および $\mathrm{Cov}(U_n, P_n)$ を計算する。

- **$n = 3$ のとき：**
  $\mathbb{Z}/3\mathbb{Z}$ では $i - 1 \equiv i + 2 \pmod 3$ であるから、すべての $i \in \mathbb{Z}/3\mathbb{Z}$ で $\{i-1, i+1\} = \{i+1, i+2\}$ が成り立つ。よって $j = i + 1$ と置き換えることで
  $$U_3 = \frac{3}{4} - \frac{1}{4}\sum_{i \in \mathbb{Z}/3\mathbb{Z}} X_{i+1}X_{i+2} = \frac{3}{4} - \frac{1}{4}\sum_{j \in \mathbb{Z}/3\mathbb{Z}} X_j X_{j+1} = P_3$$
  が恒等的に成り立つ。$\mathrm{Var}(U_3) = \mathrm{Var}(P_3) = \frac{3}{16} > 0$ より $\mathrm{Cov}(U_3, P_3) = \mathrm{Var}(P_3)$ であり、
  $$\mathrm{Corr}(U_3, P_3) = \frac{\mathrm{Var}(P_3)}{\sqrt{\mathrm{Var}(P_3)\mathrm{Var}(P_3)}} = 1.$$

- **$n \ge 4$ のとき：**
  まず $\mathrm{Var}(U_n) > 0$ を確かめる。2元集合の等式 $\{i-1, i+1\} = \{k-1, k+1\}$ が $i \neq k$ で成り立つとすれば、$i-1 \equiv k+1$ かつ $i+1 \equiv k-1 \pmod n$ となり、差をとって $4 \equiv 0 \pmod n$ を得る。$n \ge 4$ よりこれは $n = 4$ の場合に限られる。
  - $n = 4$ のとき、$\{3, 1\} = \{1, 3\}$ および $\{0, 2\} = \{2, 0\}$ より
    $$U_4 = 1 - \frac{1}{4}\bigl(2X_0 X_2 + 2X_1 X_3\bigr) = 1 - \frac{1}{2}(X_0 X_2 + X_1 X_3).$$
    $\{0, 2\} \neq \{1, 3\}$ なので、補題より $\mathrm{Var}(U_4) = \frac{1}{4}(1 + 1) = \frac{1}{2} > 0$。
  - $n \ge 5$ のとき、$n$ 個の2元集合 $\{i-1, i+1\}$（$i \in \mathbb{Z}/n\mathbb{Z}$）は互いに相異なるので、補題より $\mathrm{Var}(U_n) = \frac{n}{16} > 0$。

  したがってすべての $n \ge 4$ で $\mathrm{Var}(U_n) > 0$ かつ $\mathrm{Var}(P_n) > 0$ であり、$\mathrm{Corr}(U_n, P_n)$ は確定する。

  次に、ある $i, j \in \mathbb{Z}/n\mathbb{Z}$ で $\{i-1, i+1\} = \{j, j+1\}$ が成り立つと仮定すると、次のいずれかが起きる。
  - $i - 1 \equiv j$ かつ $i + 1 \equiv j + 1 \pmod n$：差をとると $2 \equiv 1 \pmod n$ すなわち $1 \equiv 0 \pmod n$ となり、$n \ge 4$ に矛盾する。
  - $i - 1 \equiv j + 1$ かつ $i + 1 \equiv j \pmod n$：差をとると $2 \equiv -1 \pmod n$ すなわち $3 \equiv 0 \pmod n$ となり、$n \ge 4$ に矛盾する。

  よってすべての $i, j \in \mathbb{Z}/n\mathbb{Z}$ に対して $\{i-1, i+1\} \neq \{j, j+1\}$ である。補題より、
  $$\mathrm{Cov}(U_n, P_n) = \frac{1}{16}\sum_{i, j \in \mathbb{Z}/n\mathbb{Z}} \mathbb{E}[X_{i-1}X_{i+1}X_j X_{j+1}] = 0.$$
  したがって、すべての $n \ge 4$ に対して
  $$\mathrm{Corr}(U_n, P_n) = \frac{0}{\sqrt{\mathrm{Var}(U_n)\mathrm{Var}(P_n)}} = 0.$$

---

#### (2) の証明

$n = 4$ のとき、(1) で得た表示より
$$U_4 = 1 - \frac{1}{2}(X_0 X_2 + X_1 X_3),$$
$$P_4 = 1 - \frac{1}{4}(X_0 X_1 + X_1 X_2 + X_2 X_3 + X_3 X_0) = 1 - \frac{1}{4}(X_0 + X_2)(X_1 + X_3).$$

ここで2つの事象 $\{U_4 = 1\}$ と $\{P_4 = 0\}$ を調べる。

1. **$\mathbb{P}(U_4 = 1, P_4 = 0) = 0$：**
   $U_4 = 1$ が成り立つとき $X_0 X_2 + X_1 X_3 = 0$ である。$X_0 X_2, X_1 X_3 \in \{+1, -1\}$ より、この2数のうち少なくとも一方（ちょうど一方）は $-1$ に等しい。
   - $X_0 X_2 = -1$ ならば $X_0 = -X_2$ より $X_0 + X_2 = 0$。
   - $X_1 X_3 = -1$ ならば $X_1 = -X_3$ より $X_1 + X_3 = 0$。
   いずれの場合も $(X_0 + X_2)(X_1 + X_3) = 0$ となり、$P_4 = 1 \neq 0$ が従う。よって $\{U_4 = 1\} \cap \{P_4 = 0\} = \emptyset$ であり、$\mathbb{P}(U_4 = 1, P_4 = 0) = 0$ である。

2. **$\mathbb{P}(U_4 = 1) = \frac{1}{2}$ および $\mathbb{P}(P_4 = 0) = \frac{1}{8}$：**
   - $X_0, X_1, X_2, X_3$ の独立性より $X_0 X_2$ と $X_1 X_3$ は独立であり、それぞれ $+1, -1$ を確率 $\frac{1}{2}$ でとる。よって
     $$\mathbb{P}(U_4 = 1) = \mathbb{P}(X_0 X_2 + X_1 X_3 = 0) = \mathbb{P}(X_0 X_2 \neq X_1 X_3) = \frac{1}{2}.$$
   - $X_0 + X_2, X_1 + X_3 \in \{-2, 0, +2\}$ であるから、$P_4 = 0$ すなわち $(X_0 + X_2)(X_1 + X_3) = 4$ となるのは、$X_0 + X_2 = X_1 + X_3 = +2$（すなわち $X_0 = X_1 = X_2 = X_3 = +1$）または $X_0 + X_2 = X_1 + X_3 = -2$（すなわち $X_0 = X_1 = X_2 = X_3 = -1$）のちょうど2通りの場合のみである。よって
     $$\mathbb{P}(P_4 = 0) = \frac{2}{2^4} = \frac{1}{8}.$$

以上より、
$$\mathbb{P}(U_4 = 1, P_4 = 0) = 0 \neq \frac{1}{16} = \frac{1}{2}\cdot\frac{1}{8} = \mathbb{P}(U_4 = 1)\mathbb{P}(P_4 = 0)$$
が成り立つ。したがって $U_4$ と $P_4$ は独立ではない（命題は偽）。$\blacksquare$

### FM5_P2 — Response B

### 最終解答
(1) すべての整数 $n \ge 3$ に対して、
$$
\mathrm{Corr}(U_n, P_n) =
\begin{cases}
1 & (n = 3), \\
0 & (n \ge 4).
\end{cases}
$$

(2) **偽**（$U_4$ と $P_4$ は独立ではない）。

---

### 完全な証明

参加者に円卓の周りに沿って順に $0, 1, \dots, n-1$ の番号を付け、以下では添字はすべて $n$ を法として考える（すなわち $\mathbb{Z}/n\mathbb{Z}$ の元とみなす）。向きを固定し、参加者 $i$ の右隣を $i+1$、左隣を $i-1$ とする。$n \ge 3$ より $i-1 \not\equiv i+1 \pmod n$ であるから、各参加者の右隣と左隣は常に相異なる2人であり、また隣接2人組 $\{i, i+1\}$（$i = 0, 1, \dots, n-1$）もすべて相異なる。

各 $i \in \{0, 1, \dots, n-1\}$ に対して、確率変数 $X_i$ を
$$
X_i =
\begin{cases}
+1 & (\text{参加者 } i \text{ が } i+1 \text{ を指さすとき}), \\
-1 & (\text{参加者 } i \text{ が } i-1 \text{ を指さすとき})
\end{cases}
$$
と定義する。仮定より $X_0, X_1, \dots, X_{n-1}$ は互いに独立で、$P(X_i = +1) = P(X_i = -1) = \frac{1}{2}$ に従う。

さらに、各 $i \in \{0, 1, \dots, n-1\}$ に対して次の指示確率変数を定義する。
- 参加者 $i$ を指さしうるのは $i-1$ と $i+1$ のみであるから、参加者 $i$ が誰からも指さされない事象は $\{X_{i-1} = -1,\, X_{i+1} = +1\}$ である。その指示変数を $I_i = \mathbf{1}_{\{X_{i-1} = -1,\, X_{i+1} = +1\}}$ とおく。
- 隣接2人組 $\{i, i+1\}$ が互いに指さし合う事象は $\{X_i = +1,\, X_{i+1} = -1\}$ である。その指示変数を $J_i = \mathbf{1}_{\{X_i = +1,\, X_{i+1} = -1\}}$ とおく。

このとき、
$$
U_n = \sum_{i=0}^{n-1} I_i, \qquad P_n = \sum_{i=0}^{n-1} J_i
$$
である。$n \ge 3$ なので $i-1 \not\equiv i+1$ および $i \not\equiv i+1 \pmod n$ であり、独立性から
$$
E[I_i] = \frac{1}{2} \cdot \frac{1}{2} = \frac{1}{4}, \qquad E[J_i] = \frac{1}{2} \cdot \frac{1}{2} = \frac{1}{4}
$$
が成り立つ。

---

#### (1) の証明

まず、すべての $n \ge 3$ に対して $\mathrm{Var}(P_n) > 0$ および $\mathrm{Var}(U_n) > 0$ であり、相関係数 $\mathrm{Corr}(U_n, P_n)$ がwell-definedであることを確認する。

**$\mathrm{Var}(P_n)$ の計算（$n \ge 3$）：**
$X_0, \dots, X_{n-1}$ の対称性より、
$$
\mathrm{Var}(P_n) = \sum_{i=0}^{n-1}\sum_{j=0}^{n-1}\mathrm{Cov}(J_i, J_j) = n \sum_{k=0}^{n-1}\mathrm{Cov}(J_0, J_k).
$$
$J_0$ は $X_0, X_1$ のみの関数、$J_k$ は $X_k, X_{k+1}$ のみの関数である。$\{0, 1\} \cap \{k, k+1\} \neq \emptyset$（$\bmod n$）となるのは $k \in \{n-1, 0, 1\}$ のときに限り、$n \ge 3$ よりこれら3つは相異なる。
- $k = 0$ のとき：$\mathrm{Cov}(J_0, J_0) = E[J_0] - E[J_0]^2 = \frac{1}{4} - \frac{1}{16} = \frac{3}{16}$。
- $k = 1$ のとき：$X_1 = -1$ と $X_1 = +1$ が両立しないので $J_0 J_1 = 0$。よって $\mathrm{Cov}(J_0, J_1) = 0 - \frac{1}{16} = -\frac{1}{16}$。
- $k = n-1$ のとき：$X_0 = +1$ と $X_0 = -1$ が両立しないので $J_0 J_{n-1} = 0$。よって $\mathrm{Cov}(J_0, J_{n-1}) = 0 - \frac{1}{16} = -\frac{1}{16}$。
- その他の $k$ のとき：$J_0$ と $J_k$ は独立なので $\mathrm{Cov}(J_0, J_k) = 0$。

したがって、すべての $n \ge 3$ に対して
$$
\mathrm{Var}(P_n) = n\left(\frac{3}{16} - \frac{1}{16} - \frac{1}{16}\right) = \frac{n}{16} > 0.
$$

**ケース 1：$n = 3$ のとき**
$\bmod 3$ で添字を考えると、
$$
I_0 = \mathbf{1}_{\{X_2=-1,\, X_1=+1\}} = J_1, \quad
I_1 = \mathbf{1}_{\{X_0=-1,\, X_2=+1\}} = J_2, \quad
I_2 = \mathbf{1}_{\{X_1=-1,\, X_0=+1\}} = J_0
$$
が恒等的に成り立つ。よって $U_3 = I_0 + I_1 + I_2 = J_1 + J_2 + J_0 = P_3$ である。
また $\mathrm{Var}(U_3) = \mathrm{Var}(P_3) = \frac{3}{16} > 0$ であるから、
$$
\mathrm{Corr}(U_3, P_3) = \frac{\mathrm{Cov}(P_3, P_3)}{\sqrt{\mathrm{Var}(P_3)\mathrm{Var}(P_3)}} = \frac{\mathrm{Var}(P_3)}{\mathrm{Var}(P_3)} = 1.
$$

**ケース 2：$n \ge 4$ のとき**
まず $\mathrm{Var}(U_n) > 0$ を示す。対称性より $\mathrm{Var}(U_n) = n \sum_{k=0}^{n-1} \mathrm{Cov}(I_0, I_k)$。
$I_0$ は $X_{n-1}, X_1$ のみの関数、$I_k$ は $X_{k-1}, X_{k+1}$ のみの関数であり、$\{n-1, 1\} \cap \{k-1, k+1\} \neq \emptyset$（$\bmod n$）となるのは $k \in \{n-2, 0, 2\}$ のときに限る。
- $n = 4$ のとき：$n-2 \equiv 2 \pmod 4$ なので、該当する $k$ は $0, 2$ の2個である。$k = 0$ のとき $\mathrm{Cov}(I_0, I_0) = \frac{3}{16}$、$k = 2$ のとき $I_0 I_2 = \mathbf{1}_{\{X_3=-1,\, X_1=+1\}}\mathbf{1}_{\{X_1=-1,\, X_3=+1\}} = 0$ より $\mathrm{Cov}(I_0, I_2) = -\frac{1}{16}$、$k = 1, 3$ では独立より $0$ である。よって $\mathrm{Var}(U_4) = 4\left(\frac{3}{16} - \frac{1}{16}\right) = \frac{1}{2} > 0$。
- $n \ge 5$ のとき：$n-2, 0, 2$ は $\bmod n$ で相異なる。$k = 0$ のとき $\mathrm{Cov}(I_0, I_0) = \frac{3}{16}$、$k = 2$ のとき $X_1$ の値が矛盾して $I_0 I_2 = 0$ より $\mathrm{Cov}(I_0, I_2) = -\frac{1}{16}$、$k = n-2$ のとき $X_{n-1}$ の値が矛盾して $I_0 I_{n-2} = 0$ より $\mathrm{Cov}(I_0, I_{n-2}) = -\frac{1}{16}$、その他の $k$ では独立より $0$ である。よって $\mathrm{Var}(U_n) = n\left(\frac{3}{16} - \frac{1}{16} - \frac{1}{16}\right) = \frac{n}{16} > 0$。

したがって、すべての $n \ge 4$ に対して $\mathrm{Var}(U_n) > 0$ かつ $\mathrm{Var}(P_n) > 0$ である。

次に共分散 $\mathrm{Cov}(U_n, P_n)$ を計算する。$X_0, \dots, X_{n-1}$ の対称性より、
$$
\mathrm{Cov}(U_n, P_n) = \sum_{i=0}^{n-1}\sum_{j=0}^{n-1}\mathrm{Cov}(I_i, J_j) = n \sum_{k=0}^{n-1}\mathrm{Cov}(I_0, J_k).
$$
$I_0$ は $X_{n-1}, X_1$ のみの関数であり、$J_k$ は $X_k, X_{k+1}$ のみの関数である。$\{n-1, 1\} \cap \{k, k+1\} \neq \emptyset$（$\bmod n$）となるのは、
$$
k \in \{n-1, 1\} \quad \text{または} \quad k+1 \in \{n-1, 1\} \pmod n,
$$
すなわち $k \in \{n-2, n-1, 0, 1\} \pmod n$ のときに限る。
$n \ge 4$ のとき、$n-2, n-1, 0, 1$ は $\{0, 1, \dots, n-1\}$ の相異なる4つの元である（$n = 4$ では $2, 3, 0, 1$ で全体となり、$n \ge 5$ では $0 < 1 < n-2 < n-1$）。

各 $k$ について $\mathrm{Cov}(I_0, J_k) = E[I_0 J_k] - E[I_0]E[J_k] = E[I_0 J_k] - \frac{1}{16}$ を求める。
1. $k = n-2$ のとき：
   $$
   I_0 J_{n-2} = \mathbf{1}_{\{X_{n-1}=-1,\, X_1=+1\}}\,\mathbf{1}_{\{X_{n-2}=+1,\, X_{n-1}=-1\}} = \mathbf{1}_{\{X_{n-2}=+1,\, X_{n-1}=-1,\, X_1=+1\}}.
   $$
   $n \ge 4$ より、添字 $n-2, n-1, 1$ は $\bmod n$ で相異なる（相互の差は $1, 2, 3$ であり、いずれも $n$ で割り切れない）。よって独立性から $E[I_0 J_{n-2}] = \left(\frac{1}{2}\right)^3 = \frac{1}{8}$ であり、
   $$
   \mathrm{Cov}(I_0, J_{n-2}) = \frac{1}{8} - \frac{1}{16} = \frac{1}{16}.
   $$
2. $k = n-1$ のとき：
   $$
   I_0 J_{n-1} = \mathbf{1}_{\{X_{n-1}=-1,\, X_1=+1\}}\,\mathbf{1}_{\{X_{n-1}=+1,\, X_0=-1\}} = 0
   $$
   （$X_{n-1} = -1$ と $X_{n-1} = +1$ は両立しない）。よって
   $$
   \mathrm{Cov}(I_0, J_{n-1}) = 0 - \frac{1}{16} = -\frac{1}{16}.
   $$
3. $k = 0$ のとき：
   $$
   I_0 J_0 = \mathbf{1}_{\{X_{n-1}=-1,\, X_1=+1\}}\,\mathbf{1}_{\{X_0=+1,\, X_1=-1\}} = 0
   $$
   （$X_1 = +1$ と $X_1 = -1$ は両立しない）。よって
   $$
   \mathrm{Cov}(I_0, J_0) = 0 - \frac{1}{16} = -\frac{1}{16}.
   $$
4. $k = 1$ のとき：
   $$
   I_0 J_1 = \mathbf{1}_{\{X_{n-1}=-1,\, X_1=+1\}}\,\mathbf{1}_{\{X_1=+1,\, X_2=-1\}} = \mathbf{1}_{\{X_{n-1}=-1,\, X_1=+1,\, X_2=-1\}}.
   $$
   $n \ge 4$ より、添字 $n-1, 1, 2$ は $\bmod n$ で相異なる（相互の差は $1, 2, 3$ であり、いずれも $n$ で割り切れない）。よって独立性から $E[I_0 J_1] = \left(\frac{1}{2}\right)^3 = \frac{1}{8}$ であり、
   $$
   \mathrm{Cov}(I_0, J_1) = \frac{1}{8} - \frac{1}{16} = \frac{1}{16}.
   $$
5. $k \notin \{n-2, n-1, 0, 1\}$ のとき（$n \ge 5$）：
   $I_0$ と $J_k$ は互いに独立であるから、$\mathrm{Cov}(I_0, J_k) = 0$。

以上を合計すると、
$$
\mathrm{Cov}(U_n, P_n) = n\left(\frac{1}{16} - \frac{1}{16} - \frac{1}{16} + \frac{1}{16}\right) = 0.
$$
したがって、すべての $n \ge 4$ に対して
$$
\mathrm{Corr}(U_n, P_n) = \frac{0}{\sqrt{\mathrm{Var}(U_n)\mathrm{Var}(P_n)}} = 0.
$$

---

#### (2) の証明

$n = 4$ のとき、$P(U_4 = 2) > 0$ および $P(P_4 = 2) > 0$ であるが、$P(U_4 = 2,\, P_4 = 2) = 0$ であることを示す。

- $(X_0, X_1, X_2, X_3) = (+1, +1, -1, -1)$ となる場合：
  $I_0 = \mathbf{1}_{\{X_3=-1,\, X_1=+1\}} = 1$、$I_3 = \mathbf{1}_{\{X_2=-1,\, X_0=+1\}} = 1$ であり、$I_1 = I_2 = 0$ なので $U_4 = 2$ である。この配置の確率は $\left(\frac{1}{2}\right)^4 = \frac{1}{16}$ であるから、
  $$
  P(U_4 = 2) \ge \frac{1}{16} > 0.
  $$

- $(X_0, X_1, X_2, X_3) = (+1, -1, +1, -1)$ となる場合：
  $J_0 = \mathbf{1}_{\{X_0=+1,\, X_1=-1\}} = 1$、$J_2 = \mathbf{1}_{\{X_2=+1,\, X_3=-1\}} = 1$ であり、$J_1 = J_3 = 0$ なので $P_4 = 2$ である。この配置の確率は $\left(\frac{1}{2}\right)^4 = \frac{1}{16}$ であるから、
  $$
  P(P_4 = 2) \ge \frac{1}{16} > 0.
  $$

- 一方、$P_4 = 2$ が成り立つと仮定する。このとき、互いに指さし合う隣接2人組が2組存在する。各参加者は1人だけを指さすため、異なる2つの組が同じ参加者を共有することはできない。したがってこれら2組は互いに素であり、合わせて $2 \times 2 = 4$ 人の参加者全員がそれぞれの組の相手から指さされている。よって誰からも指さされない人は存在せず、必ず $U_4 = 0$ となる。ゆえに事象 $\{U_4 = 2,\, P_4 = 2\}$ は空事象であり、
  $$
  P(U_4 = 2,\, P_4 = 2) = 0.
  $$

以上より、
$$
P(U_4 = 2,\, P_4 = 2) = 0 \neq P(U_4 = 2) P(P_4 = 2) > 0
$$
となるので、$U_4$ と $P_4$ は独立ではない。 $\blacksquare$

---

【出力形式】日本語のMarkdownで、チャット本文に直接出力してください（ファイル生成・Canvas出力は不要）。
