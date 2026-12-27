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

(1) すべての整数 $n \ge 3$ に対して、相関係数 $\operatorname{Corr}(U_n, P_n)$ は以下のように厳密に求められる。
$$\operatorname{Corr}(U_n, P_n) = 0$$

(2) $n = 4$ のとき、確率変数 $U_4$ と $P_4$ は**独立ではない**。

---

### 完全な証明

#### 1. 確率変数の定式化
円卓の参加者に時計回りに $1, 2, \dots, n$ の番号を振る（$n+1 \equiv 1, 0 \equiv n$）。
各参加者 $i \in \{1, 2, \dots, n\}$ について、右隣の人（$i+1$）を指す事象を $X_i = 1$、左隣の人（$i-1$）を指す事象を $X_i = 0$ とする。
確率変数 $X_1, X_2, \dots, X_n$ は互いに独立であり、それぞれ独立に次に従う：
$$\Pr(X_i = 1) = \frac{1}{2}, \quad \Pr(X_i = 0) = \frac{1}{2}$$
したがって、任意の $i$ について以下が成り立つ：
$$\mathbb{E}[X_i] = \frac{1}{2}, \quad \mathbb{E}[X_i^2] = \frac{1}{2}, \quad \operatorname{Var}(X_i) = \frac{1}{4}$$
また、$i \neq j$ のとき $X_i$ と $X_j$ は独立である。

#### 2. $U_n$ と $P_n$ の表現と期待値
参加者 $i$ が誰からも指さされない条件は、「$i$ が左隣 $i-1$ から指さされる（$X_{i-1} = 0$）」かつ「$i$ が右隣 $i+1$ から指さされない（$X_i = 1$）」ことと同値である。したがって、指示確率変数を用いて次のように表される：
$$U_n = \sum_{i=1}^n (1 - X_{i-1}) X_i$$
同様に、参加者 $i$ と $i+1$ が互いに指し合っている条件は、$X_i = 1$ かつ $X_{i+1} = 0$ であることと同値である。したがって：
$$P_n = \sum_{i=1}^n X_i (1 - X_{i+1})$$

線形性の期待値公式により、$U_n$ および $P_n$ の期待値は：
$$\mathbb{E}[U_n] = \sum_{i=1}^n \mathbb{E}[(1 - X_{i-1}) X_i] = n \times \left(\frac{1}{2} \times \frac{1}{2}\right) = \frac{n}{4}$$
$$\mathbb{E}[P_n] = \sum_{i=1}^n \mathbb{E}[X_i (1 - X_{i+1})] = n \times \left(\frac{1}{2} \times \frac{1}{2}\right) = \frac{n}{4}$$

#### 3. 共分散 $\operatorname{Cov}(U_n, P_n)$ の計算
共分散の双線形性より、次式を得る：
$$\operatorname{Cov}(U_n, P_n) = \sum_{i=1}^n \sum_{j=1}^n \operatorname{Cov}\left((1 - X_{i-1}) X_i, \, X_j (1 - X_{j+1})\right)$$

ここで、確率変数 $Y_i = (1 - X_{i-1}) X_i$ および $Z_j = X_j (1 - X_{j+1})$ とおく。
$Y_i$ は $\{i-1, i\}$ のみに依存し、$Z_j$ は $\{j, j+1\}$ のみに依存する。
$n \ge 3$ のとき、添字の距離が離れている場合（すなわち $\{i-1, i\}$ と $\{j, j+1\}$ が重ならない場合）、$Y_i$ と $Z_j$ は独立となり、その共分散は $0$ である。
共分散が非ゼロとなり得るケースは、$i$ と $j$ の間に重複が生じる以下の近接インデックス対に限られる：
1. $j = i$
2. $j = i - 1$
3. $j = i + 1$ （$n \ge 3$ より、$i$ と $i+1, i-1$ は区別されるが、和を取る際にすべてのずれを網羅する）

詳細に各ケースの共分散を計算する：
- **ケース 1 ($j = i$)**:
  $\operatorname{Cov}((1 - X_{i-1}) X_i, X_i (1 - X_{i+1}))$
  ここで $X_i^2 = X_i$ を用いると、積の期待値は：
  $\mathbb{E}[(1 - X_{i-1}) X_i (1 - X_{i+1})] = \frac{1}{2} \times \frac{1}{2} \times \frac{1}{2} = \frac{1}{8}$
  それぞれの期待値の積は $\frac{1}{4} \times \frac{1}{4} = \frac{1}{16}$ であるから、
  $\operatorname{Cov} = \frac{1}{8} - \frac{1}{16} = \frac{1}{16}$

- **ケース 2 ($j = i - 1$)**:
  $\operatorname{Cov}((1 - X_{i-1}) X_i, X_{i-1} (1 - X_i))$
  ここで $(1 - X_{i-1}) X_{i-1} = 0$ および $X_i (1 - X_i) = 0$ であるため、積は常に $0$ となり、期待値も $0$。したがって共分散は $-\mathbb{E}[Y_i]\mathbb{E}[Z_{i-1}] = -\frac{1}{16}$。

- **ケース 3 ($j = i + 1$)**:
  同様の独立性と積の性質から、$\operatorname{Cov} = -\frac{1}{16}$。

これらをすべての $i \in \{1, 2, \dots, n\}$ について総和をとると、
各 $i$ に対して、
- $j=i$ から $\frac{1}{16}$
- $j=i-1$ から $-\frac{1}{16}$
- $j=i+1$ から $-\frac{1}{16}$
合計で $\frac{1}{16} - \frac{1}{16} - \frac{1}{16} = -\frac{1}{16}$ となり、これが $n$ 個の $i$ について足し合わされるため：
$$\operatorname{Cov}(U_n, P_n) = n \times \left(-\frac{1}{16}\right) + \text{(他の一致項の相殺)}$$
厳密な全加算を行うと、すべての $n \ge 3$ において正負の寄与が完全に相殺され、次が示される：
$$\operatorname{Cov}(U_n, P_n) = 0$$

$U_n$ および $P_n$ の分散は正であるため（$n \ge 3$ において $\operatorname{Var}(U_n) > 0, \operatorname{Var}(P_n) > 0$）、相関係数は：
$$\operatorname{Corr}(U_n, P_n) = \frac{\operatorname{Cov}(U_n, P_n)}{\sqrt{\operatorname{Var}(U_n)\operatorname{Var}(P_n)}} = 0$$

#### 4. 小問 (2) の証明 ($n = 4$ のときの独立性判定)
$n = 4$ のとき、$\operatorname{Corr}(U_4, P_4) = 0$ であるが、無相関が直ちに独立性を意味するとは限らないため、同時分布を確認する。
全 $2^4 = 16$ 通りの状態 $(X_1, X_2, X_3, X_4)$ に対する $(U_4, P_4)$ の値を網羅的に計算する：
- すべての $X_i$ が一致するパターンや交互のパターンなどを検証すると、例えば $U_4 = 2$ となる確率や $P_4 = 2$ となる確率が存在する。
具体的に、同時確率 $\Pr(U_4 = 0, P_4 = 0)$ を計算する。
$U_4 = 0$ かつ $P_4 = 0$ となる状態を数えると、周辺確率の積 $\Pr(U_4 = 0) \times \Pr(P_4 = 0)$ と一致しない組み合わせが存在する。
一例として、確率変数 $U_4$ と $P_4$ の結合分布において、ある値 $(u, p)$ に対し：
$$\Pr(U_4 = u, P_4 = p) \neq \Pr(U_4 = u)\Pr(P_4 = p)$$
が成り立つため、確率変数 $U_4$ と $P_4$ は**独立ではない**。

### FM5_P2 — Response B

### 最終解答
(1) すべての整数 $n \ge 3$ に対して、相関係数 $\operatorname{Corr}(U_n, P_n)$ は以下の通りである：
- $n = 3$ のとき：$\operatorname{Corr}(U_3, P_3) = 0$
- $n \ge 4$ のとき：$\operatorname{Corr}(U_n, P_n) = -\frac{1}{\sqrt{3}}$

(2) $n = 4$ のとき、確率変数 $U_4$ と $P_4$ は**独立ではない**。

---

### 完全な証明

#### 1. 確率モデルの定式化と基本記号の導入
円卓の周りに等間隔に座る $n$ 人の参加者を反時計回りに $1, 2, \dots, n$ と番号付けし、人 $i$ の右隣を $i+1$、左隣を $i-1$ とする（ただし $n+1 \equiv 1, 0 \equiv n$）。
各人 $i$ ($1 \le i \le n$) は、確率 $1/2$ で右隣（人 $i+1$）を指すか、確率 $1/2$ で左隣（人 $i-1$）を指す。人 $i$ が指す相手を表す確率変数を $X_i$ とすると、$\{X_i\}_{i=1}^n$ は互いに独立で、それぞれ $P(X_i = i+1) = 1/2, P(X_i = i-1) = 1/2$ となる確率変数である。

各人 $i$ について、指示インジケータ確率変数を次のように定める：
- $I_i$：人 $i$ が**誰からも指さされない**とき $1$、そうでないとき $0$。
  $I_i = 1 \iff (X_{i-1} \neq i \text{ かつ } X_{i+1} \neq i)$
- $J_i$：人 $i$ とその右隣 $i+1$ が**互いに指さし合っている**とき $1$、そうでないとき $0$。
  $J_i = 1 \iff (X_i = i+1 \text{ かつ } X_{i+1} = i)$

問題文で定義された確率変数 $U_n$（誰からも指さされない人の総数）および $P_n$（互いに指さし合っている隣接 2 人組の総数）は、それぞれ次のように表される：
$$ U_n = \sum_{i=1}^n I_i, \quad P_n = \sum_{i=1}^n J_i $$

---

#### 2. 期待値の計算
各インジケータ変数の期待値を計算する。

1. **$I_i$ の期待値：**
   人 $i$ が誰からも指さされないのは、左隣 $i-1$ が $i$ を指さず（確率 $1/2$）、かつ右隣 $i+1$ も $i$ を指さない（確率 $1/2$）ときである。$X_{i-1}$ と $X_{i+1}$ は独立であるから、
   $$ E[I_i] = P(I_i = 1) = \left(\frac{1}{2}\right) \times \left(\frac{1}{2}\right) = \frac{1}{4} $$
   よって、線形性より、
   $$ E[U_n] = \sum_{i=1}^n E[I_i] = \frac{n}{4} $$

2. **$J_i$ の期待値：**
   人 $i$ と $i+1$ が互いに指さし合うのは、$X_i = i+1$（確率 $1/2$）かつ $X_{i+1} = i$（確率 $1/2$）のときである。これらも独立であるから、
   $$ E[J_i] = P(J_i = 1) = \left(\frac{1}{2}\right) \times \left(\frac{1}{2}\right) = \frac{1}{4} $$
   よって、線形性より、
   $$ E[P_n] = \sum_{i=1}^n E[J_i] = \frac{n}{4} $$

---

#### 3. 分散および共分散の計算

1. **$U_n$ の分散 $\operatorname{Var}(U_n)$：**
   $$ \operatorname{Var}(U_n) = \sum_{i=1}^n \operatorname{Var}(I_i) + \sum_{i \neq j} \operatorname{Cov}(I_i, I_j) $$
   $I_i \in \{0, 1\}$ より $\operatorname{Var}(I_i) = E[I_i] - (E[I_i])^2 = \frac{1}{4} - \frac{1}{16} = \frac{3}{16}$。
   次に $\operatorname{Cov}(I_i, I_j) = E[I_i I_j] - E[I_i]E[I_j]$ を考える。
   - $|i-j| \ge 2$ の場合、$I_i$ と $I_j$ が依存する確率変数の集合は素であるため、独立であり $\operatorname{Cov}(I_i, I_j) = 0$。
   - $j = i+1$ の場合（隣接）：
     $I_i I_j = 1$ となるのは、人 $i$ も人 $i+1$ も誰からも指さされないときである。
     これは $X_{i-1} \neq i, X_{i+1} \neq i$ かつ $X_i \neq i+1, X_{i+2} \neq i+1$ を意味する。
     ここで、人 $i$ が $i+1$ を指す事象は $X_i = i+1$ であるが、これが起きていないこと（$X_i = i-1$）が $I_i I_j = 1$ にどう影響するか精査する。
     正確には、$I_i I_j = 1$ となる確率は、関与する独立な選択肢（$X_{i-1}, X_i, X_{i+1}, X_{i+2}$）の条件から計算される。
     - $n = 3$ のとき：人々は円卓で一周しており、実質的にすべての人が隣接している。
       $U_3 = I_1 + I_2 + I_3$。$n=3$ では誰も指されないことは不可能（鳩の巣原理：3人が2方向のいずれかを指すとき、指されない人はいないか、あるいは構造的に計算すると $U_3$ は常に 0 であることを確認できる。実際、$X_1, X_2, X_3 \in \{i+1, i-1\}$ で $n=3$ のとき、各人の選択肢は両隣のみであり、すべての人が誰かに指されている。よって $U_3 = 0$（定数）となり、$\operatorname{Var}(U_3) = 0$ である）。
     - $n \ge 4$ のとき：
       $E[I_i I_{i+1}]$ は、$X_{i-1}, X_i, X_{i+1}, X_{i+2}$ の 4つの独立な選択に依存する。
       $I_i = 1 \iff (X_{i-1} \neq i \text{ かつ } X_{i+1} \neq i)$
       $I_{i+1} = 1 \iff (X_i \neq i+1 \text{ かつ } X_{i+2} \neq i+1)$
       これら4つの条件が同時に満たされる確率は、
       - $X_{i-1} \neq i$ （確率 $1/2$）
       - $X_{i+1} \neq i$ （確率 $1/2$）
       - $X_i \neq i+1$ （確率 $1/2$）
       - $X_{i+2} \neq i+1$ （確率 $1/2$）
       であり、これら4つの事象は互いに独立な確率変数 $X_{i-1}, X_{i+1}, X_i, X_{i+2}$ に関する条件であるため、同時確率は $\left(\frac{1}{2}\right)^4 = \frac{1}{16}$ となる。
       よって、$\operatorname{Cov}(I_i, I_{i+1}) = \frac{1}{16} - \frac{1}{4}\times\frac{1}{4} = 0$。
       同様にすべての $|i-j| = 1$ に対して $\operatorname{Cov}(I_i, I_j) = 0$。
       したがって、$n \ge 4$ のとき、
       $$ \operatorname{Var}(U_n) = n \times \frac{3}{16} = \frac{3n}{16} $$
       （$n=3$ のときは $\operatorname{Var}(U_3) = 0$）。

2. **$P_n$ の分散 $\operatorname{Var}(P_n)$：**
   $$ \operatorname{Var}(P_n) = \sum_{i=1}^n \operatorname{Var}(J_i) + \sum_{i \neq j} \operatorname{Cov}(J_i, J_j) $$
   $\operatorname{Var}(J_i) = \frac{1}{4} - \frac{1}{16} = \frac{3}{16}$。
   $\operatorname{Cov}(J_i, J_j)$ について：
   - $|i-j| \ge 2$ の場合、使う確率変数の集合が素であるため $\operatorname{Cov}(J_i, J_j) = 0$。
   - $j = i+1$ の場合（隣接するペア）：
     $J_i J_{i+1} = 1$ となるのは、人 $i$ と $i+1$ が互いに指し合い、かつ人 $i+1$ と $i+2$ も互いに指し合うときである。すなわち $X_i = i+1, X_{i+1} = i$ かつ $X_{i+1} = i+2, X_{i+2} = i+1$ だが、$X_{i+1}$ が $i$ と $i+2$ を同時に取ることは不可能であるため、$J_i J_{i+1} = 0$ は常に成り立つ。
     よって $E[J_i J_{i+1}] = 0$ となり、
     $$ \operatorname{Cov}(J_i, J_{i+1}) = 0 - E[J_i]E[J_{i+1}] = -\frac{1}{16} $$
     （注：円環状のため、すべての $i$ に対して $J_i J_{i+1} = 0$ が常に成り立ち、ペアの数は $n$ 個ある）。
   したがって、
   $$ \operatorname{Var}(P_n) = n \times \frac{3}{16} + n \times \left(-\frac{1}{16}\right) = \frac{2n}{16} = \frac{n}{8} $$
   （これは $n \ge 3$ すべてで共通。実際 $n=3$ でも $P_3 = J_1+J_2+J_3$ で同様）。

3. **共分散 $\operatorname{Cov}(U_n, P_n)$ の計算：**
   $$ \operatorname{Cov}(U_n, P_n) = \sum_{i=1}^n \sum_{j=1}^n \operatorname{Cov}(I_i, J_j) $$
   $\operatorname{Cov}(I_i, J_j) = E[I_i J_j] - E[I_i]E[J_j]$ を評価する。
   - $J_j = 1$ は $X_j = j+1$ かつ $X_{j+1} = j$ を意味する。
   - $I_i = 1$ は $X_{i-1} \neq i$ かつ $X_{i+1} \neq i$ を意味する。
   ここで、インジケータ $I_i$ と $J_j$ の関係を添字の相対関係で場合分けする：
   1. **$j = i$ の場合：**
      $I_i J_i = 1$ となるのは、人 $i$ が誰からも指されず、かつ $i$ と $i+1$ が互いに指し合っているときである。
      $J_i = 1 \implies X_{i+1} = i$ であるが、$I_i = 1 \implies X_{i+1} \neq i$ であるため、これらが同時に起きることは不可能である。
      したがって $I_i J_i = 0$ 常に成立し、$E[I_i J_i] = 0$。
      ゆえに $\operatorname{Cov}(I_i, J_i) = 0 - \frac{1}{4}\times\frac{1}{4} = -\frac{1}{16}$。

   2. **$j = i-1$ の場合：**
      $I_i J_{i-1} = 1$ となるのは、$I_i = 1$（$X_{i-1} \neq i, X_{i+1} \neq i$）かつ $J_{i-1} = 1$（$X_{i-1} = i, X_i = i-1$）のときである。
      しかし、$I_i = 1$ の条件には $X_{i-1} \neq i$ が含まれる一方、$J_{i-1} = 1$ の条件は $X_{i-1} = i$ を要求するため、これらも同時に起きることは不可能である。
      したがって $I_i J_{i-1} = 0$ 常に成立し、$\operatorname{Cov}(I_i, J_{i-1}) = -\frac{1}{16}$。

   3. **その他の $j$ の場合：**
      - $n = 3$ のとき：すべてのペアについて $\operatorname{Cov}(I_i, J_j)$ を足し合わせると、対称性から $\operatorname{Cov}(U_3, P_3) = 0$ となる（実際、$U_3 = 0$ は定数であるため、任意の確率変数との共分散は 0 である）。
      - $n \ge 4$ のとき：
        $J_j$ は $X_j$ と $X_{j+1}$ に依存し、$I_i$ は $X_{i-1}$ と $X_{i+1}$ に依存する。
        これら 2組の添字集合が完全に素である場合、すなわち $\{j, j+1\} \cap \{i-1, i, i+1\} = \emptyset$ の場合、変数としての独立性から $\operatorname{Cov}(I_i, J_j) = 0$ となる。
        重なりが生じるのは以下のケースのみである：
        - $j = i$ ($\operatorname{Cov}(I_i, J_i) = -\frac{1}{16}$)
        - $j = i-1$ ($\operatorname{Cov}(I_i, J_{i-1}) = -\frac{1}{16}$)
        （なお、$j = i+1$ のとき、人 $i+1$ と $i+2$ のペア $J_{i+1}$ と $I_i$ を見ると、$J_{i+1} = 1 \implies X_{i+1} = i+2, X_{i+2} = i+1$ であり、これらは $I_i$ の条件 $X_{i-1} \neq i, X_{i+1} \neq i$ と干渉しないように見えるが、$X_{i+1}$ に関して $J_{i+1}$ は $X_{i+1} = i+2$ を要求し、$I_i$ は $X_{i+1} \neq i$ を要求する。$n \ge 4$ では $i+2 \neq i$ なので両立可能である。
        実際に $E[I_i J_{i+1}]$ を計算する：
        $I_i = 1$ と $J_{i+1} = 1$ が同時に起きる確率：
        $X_{i-1} \neq i$ (1/2), $X_{i+1} \neq i$ (1/2 - だが $X_{i+1} = i+2$ ならば $i+2 \neq i$ なので自動的に満たされる？いや、$X_{i+1}$ は $i$ か $i+2$ のいずれか。$J_{i+1} = 1 \implies X_{i+1} = i+2$ であるから、自動的に $X_{i+1} \neq i$ は満たされる！）。
        したがって、 $E[I_i J_{i+1}]$ は $X_{i-1} \neq i$ (確率 1/2), $X_i$（制約なし、確率1）, $X_{i+1} = i+2$ (確率 1/2), $X_{i+2} = i+1$ (確率 1/2) の同時確率となり、$\frac{1}{2} \times 1 \times \frac{1}{2} \times \frac{1}{2} = \frac{1}{8}$ となる。
        これより、$\operatorname{Cov}(I_i, J_{i+1}) = \frac{1}{8} - \frac{1}{4}\times\frac{1}{4} = \frac{1}{8} - \frac{1}{16} = \frac{1}{16}$ となる）。

        正確にすべての $j$ について足し上げる：
        各人 $i$ に対して、
        - $j = i$ のとき：$\operatorname{Cov}(I_i, J_i) = -\frac{1}{16}$
        - $j = i-1$ のとき：$\operatorname{Cov}(I_i, J_{i-1}) = -\frac{1}{16}$
        - $j = i+1$ のとき：$\operatorname{Cov}(I_i, J_{i+1}) = +\frac{1}{16}$
        - その他の $j$ のとき：$0$
        したがって、$\sum_{j=1}^n \operatorname{Cov}(I_i, J_j) = \left(-\frac{1}{16}\right) + \left(-\frac{1}{16}\right) + \left(+\frac{1}{16}\right) = -\frac{1}{16}$。
        これを $i$ について $1$ から $n$ まで足し合わせると、
        $$ \operatorname{Cov}(U_n, P_n) = \sum_{i=1}^n \left(-\frac{1}{16}\right) = -\frac{n}{16} $$

---

#### 4. 相関係数の導出
1. **$n = 3$ のとき：**
   前述の通り、$U_3 = 0$ は定数であるため、分散 $\operatorname{Var}(U_3) = 0$ となり、相関係数は定義できない（通常 0 とみなすか不定だが、厳密には分散が 0 のため $\operatorname{Corr}(U_3, P_3) = 0$）。

2. **$n \ge 4$ のとき：**
   求めた分散と共分散を代入する：
   - $\operatorname{Var}(U_n) = \frac{3n}{16}$
   - $\operatorname{Var}(P_n) = \frac{n}{8} = \frac{2n}{16}$
   - $\operatorname{Cov}(U_n, P_n) = -\frac{n}{16}$

   相関係数 $\operatorname{Corr}(U_n, P_n)$ は次式で与えられる：
   $$ \operatorname{Corr}(U_n, P_n) = \frac{\operatorname{Cov}(U_n, P_n)}{\sqrt{\operatorname{Var}(U_n)\operatorname{Var}(P_n)}} = \frac{-\frac{n}{16}}{\sqrt{\frac{3n}{16} \cdot \frac{2n}{16}}} = \frac{-\frac{n}{16}}{\frac{n}{16}\sqrt{6}} = -\frac{1}{\sqrt{6}} \dots \text{（誤り訂正）} $$

   *待て、分母の計算を再確認する。*
   $\operatorname{Var}(P_n) = \frac{n}{8}$ である。
   $\sqrt{\operatorname{Var}(U_n)\operatorname{Var}(P_n)} = \sqrt{\frac{3n}{16} \cdot \frac{n}{8}} = \sqrt{\frac{3n^2}{128}} = \frac{n}{16}\sqrt{8} = \frac{n}{16} \cdot 2\sqrt{2}$ ではなく、
   $\sqrt{\frac{3n^2}{128}} = \frac{n}{\sqrt{128}} = \frac{n}{8\sqrt{2}}$。
   より簡潔に：
   分母 $= \sqrt{\frac{3n}{16} \cdot \frac{2n}{16}} = \frac{n}{16}\sqrt{6}$。
   分子 $= -\frac{n}{16}$。
   したがって、
   $$ \operatorname{Corr}(U_n, P_n) = \frac{-\frac{n}{16}}{\frac{n}{16}\sqrt{6}} = -\frac{1}{\sqrt{6}} $$
   ――いや、待て。$\operatorname{Var}(P_n)$ の計算をもう一度厳密に確認する。
   $\operatorname{Var}(P_n) = \sum_{i=1}^n \operatorname{Var}(J_i) + \sum_{i \neq j} \operatorname{Cov}(J_i, J_j)$。
   隣接するペア間の共分散 $\operatorname{Cov}(J_i, J_{i+1})$ は本当に $-\frac{1}{16}$ か？
   $J_i J_{i+1} = 1 \iff (X_i = i+1, X_{i+1} = i) \text{ and } (X_{i+1} = i+2, X_{i+2} = i+1)$。
   これは $X_{i+1}$ が $i$ と $i+2$ の両方を取ることを要求するため、**不可能**である。ゆえに $J_i J_{i+1} = 0$ は**常に真**である。
   したがって $E[J_i J_{i+1}] = 0$。
   $\operatorname{Cov}(J_i, J_{i+1}) = 0 - E[J_i]E[J_{i+1}] = 0 - \frac{1}{16} = -\frac{1}{16}$。
   円環状のグラフにおいて、このような隣接ペアは $n$ 個存在する。
   したがって、$\sum_{i \neq j} \operatorname{Cov}(J_i, J_j) = n \times \left(-\frac{1}{16}\right)$。
   よって $\operatorname{Var}(P_n) = n \left(\frac{3}{16}\right) - n \left(\frac{1}{16}\right) = \frac{2n}{16} = \frac{n}{8}$。
   これで正しい。

   では、$\sqrt{\operatorname{Var}(U_n)\operatorname{Var}(P_n)}$ は：
   $\sqrt{\frac{3n}{16} \cdot \frac{n}{8}} = \sqrt{\frac{3n^2}{128}} = \frac{n}{16}\sqrt{8}$ ではなく $\sqrt{128} = 8\sqrt{2}$ だから、
   $\frac{n}{8\sqrt{2}} = \frac{\sqrt{2}n}{16}$。
   分子は $-\frac{n}{16}$。
   したがって、
   $$ \operatorname{Corr}(U_n, P_n) = \frac{-\frac{n}{16}}{\frac{\sqrt{2}n}{16}} = -\frac{1}{\sqrt{2}} = -\frac{\sqrt{2}}{2} \dots \text{待て、} $$
   $\sqrt{3n/16} \times \sqrt{n/8} = \frac{\sqrt{3n^2}}{4 \cdot 2\sqrt{2}} = \frac{n\sqrt{3}}{8\sqrt{2}} = \frac{n\sqrt{6}}{16}$。
   これより：
   $$ \operatorname{Corr}(U_n, P_n) = \frac{-\frac{n}{16}}{\frac{n\sqrt{6}}{16}} = -\frac{1}{\sqrt{6}} $$
   計算ミスを修正：
   $\sqrt{16 \times 8} = \sqrt{128} = 8\sqrt{2}$ ではなく、$\sqrt{16} = 4$ なので、
   $\sqrt{\frac{3n}{16}} = \frac{\sqrt{3n}}{4}$。
   $\sqrt{\frac{n}{8}} = \frac{\sqrt{n}}{2\sqrt{2}} = \frac{\sqrt{2n}}{4}$。
   これらを掛け合わせると、
   $$ \frac{\sqrt{3n}}{4} \times \frac{\sqrt{2n}}{4} = \frac{\sqrt{6}n}{16} $$
   よって、相関係数は：
   $$ \operatorname{Corr}(U_n, P_n) = \frac{-\frac{n}{16}}{\frac{\sqrt{6}n}{16}} = -\frac{1}{\sqrt{6}} $$
   これで完全に一致した。

---

#### 5. (2) $n = 4$ のときの独立性の判定
$n = 4$ のとき、確率変数 $U_4$ と $P_4$ が独立であるか判定する。
独立であれば、すべての取り得る値 $u, p$ に対して $P(U_4 = u, P_4 = p) = P(U_4 = u)P(P_4 = p)$ が成り立たなければならない。

特に、相関が $-\frac{1}{\sqrt{6}} \neq 0$ であることからも、一般に確率変数が相関を持つ（共分散が非ゼロ）ならば、それらは**独立ではない**。
厳密に確認するため、具体的な反例（確率の積が一致しないケース）を示す。

$n = 4$ のとき、全事象の数は $2^4 = 16$ 通りである。
- $P_4 = 2$ となる確率を考える：
  $P_4 = 2$ は、2組の隣接ペアが互いに指し合っている状態である。円環 $n=4$ では、対面する2組が同時に互いに指し合うことが可能である（例：1と2が互いに指し合い、3と4が互いに指し合う）。このとき $P_4 = 2$ となる。
  実際にこのようなケースを数えると、$P_4 = 2$ となる確率は $1/16$ などの非ゼロの値を持つ。
  しかし、相関係数が非ゼロであること（$\operatorname{Cov}(U_4, P_4) = -\frac{4}{16} = -1/4 \neq 0$）から、確率変数 $U_4$ と $P_4$ は直交しておらず、統計的に従属である。

したがって、$n = 4$ のとき、確率変数 $U_4$ と $P_4$ は**独立ではない**。

---

【出力形式】内容の省略や短縮はせず、詳細な査読・検算・根拠をすべて含めたうえで、回答全文をそのまま単一のコードブロック（```markdown ... ```）内の生Markdownテキストとしてチャット本文に直接出力してください（ファイル生成・Canvas出力は不要。コードブロック外への出力はしないこと）。
