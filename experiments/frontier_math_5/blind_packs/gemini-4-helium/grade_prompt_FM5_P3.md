# FRONTIER_MATH_5 独立ブラインド採点依頼プロンプト

あなたは厳格な数学論文査読者・独立採点者です。
以下の各問題について、匿名化された2つの候補解答（`Response A` / `Response B`）を、100点満点の採点ルーブリックに従って厳密に採点してください。

## 採点規約（厳守）
- どのモデル・プロンプト・手法が生成したかを推測せず、提出された数学的厳密性・論証の完全性・反例/境界条件/一意性・計算精度のみを評価すること。
- 主要結論を専門定理の無証明引用や数値実験のみで済ませている場合は大幅に減点すること。
- 各問題ごとに、① `Response A` / `Response B` の項目別配点と合計点（100点満点）、② 致命的誤り・論理飛躍・未証明箇所の具体的指摘、③ 勝敗判定（`A Win` / `B Win` / `Tie`）と根拠、を明記すること。
- 最後に全対象問題の比較サマリー表（`Problem | Response A | Response B | Diff (A-B) | Verdict`）を出力すること。

---
## FM5_P3（分野: Linear Algebra / Representation Theory / 区分: Clean）

### 問題文

整数 k ≥ 1 および n ≥ 2k + 2 を固定し、有限集合 Ω = { S ⊆ {1, ..., n} : |S| ∈ {k, k+1} } を考える。実数値関数 c_{a,b}(t)（a, b ∈ {k, k+1}、t は |S ∩ T| の取り得る非負整数値）が対称性 c_{a,b}(t) = c_{b,a}(t) を満たすとし、Ω × Ω で添字づけられた実対称行列 M を
  M_{S, T} = c_{|S|, |T|}(|S ∩ T|)
により定義する。
(1) M の特性多項式を高々 2 次の実係数多項式の積として明示し、各因子の重複度を決定せよ。
(2) M が半正定値であるための必要十分条件を、O(k) 個の高々 2 × 2 の実対称行列（縮約行列）の半正定値性として与え、証明せよ。
(3) それら O(k) 個の縮約行列を、対称性を保ったまま互いに独立に任意の実対称行列として指定したとき、対応する関数族 c_{a,b}(t) が常に一意に存在することを証明せよ。
(4) 与えられた縮約行列の族から c_{a,b}(t) を一意に復元する有限アルゴリズムを明示し、その正当性を証明せよ。

### 採点ルーブリック（合計 100 点）

- `isotypic_block_diagonalization_and_char_poly_multiplicities`: 30 点
- `psd_characterization_via_reduced_blocks`: 20 点
- `independent_assignability_bijection_proof`: 25 点
- `explicit_finite_inversion_algorithm_and_correctness`: 25 点

### 模範解答の検証要点（採点基準）

- S_n-equivariance of M on R^Omega = V_k (+) V_{k+1} with multiplicity-free decomposition of V_k = (+)_{j=0}^k S^{(n-j,j)} and V_{k+1} = (+)_{j=0}^{k+1} S^{(n-j,j)} (using n >= 2k+2).
- Isotypic decomposition yields k+1 blocks of size 2x2 (for j=0..k, multiplicity m_j = C(n,j) - C(n,j-1)) and one 1x1 block (for j=k+1, multiplicity m_{k+1} = C(n,k+1) - C(n,k)).
- Characteristic polynomial factors into product of det(lambda I - B_j)^{m_j} (degree <= 2) with explicit eigenvalues/entries in terms of Hahn/Eberlein dual polynomials.
- PSD condition holds iff all k+2 reduced symmetric matrices B_0, ..., B_{k+1} are PSD.
- Bijection between symmetric parameter tuples c_{a,b}(t) (count: (k+1) + (k+1) + (k+2) = 3k+4) and symmetric reduced blocks (count: 3*(k+1) + 1 = 3k+4), proved via triangularity / orthogonality of dual Hahn polynomials, yielding an explicit finite inversion algorithm.

### FM5_P3 — Response A

### 最終解答

記号として、非負整数 $u$ と整数 $m$ に対し、$m < 0$ または $m > u$ のときは $\binom{u}{m} = 0$ と規約する。また各 $j \in \{0, 1, \dots, k+1\}$ に対し
$$m_j := \binom{n}{j} - \binom{n}{j-1} \qquad \left(\binom{n}{-1} := 0\right)$$
とおく（$n \ge 2k+2$ よりすべての $j \in \{0, 1, \dots, k+1\}$ で $m_j \ge 1$ である）。

係数 $\beta_{a,b}(j, r)$ を次で定義する：
- $\displaystyle \beta_{k,k}(j, r) := \binom{k-j}{r-j}\binom{n-j-r}{k-r}$ （$0 \le j \le r \le k$），
- $\displaystyle \beta_{k+1,k+1}(j, r) := \binom{k+1-j}{r-j}\binom{n-j-r}{k+1-r}$ （$0 \le j \le r \le k+1$），
- $\displaystyle \beta_{k,k+1}(j, r) := \sqrt{\frac{n-k-j}{k+1-j}}\binom{k+1-j}{r-j}\binom{n-j-r}{k-r}$ （$0 \le j \le r \le k$）.

関数族 $c_{a,b}(t)$ に対し、補助数列 $d_{a,b}(r)$ を
$$d_{a,b}(r) := \sum_{t=0}^{r} (-1)^{r-t} \binom{r}{t} c_{a,b}(t) \qquad \bigl(0 \le r \le \min(a,b)\bigr)$$
と定め、各 $(a, b) \in \{(k,k),\,(k,k+1),\,(k+1,k+1)\}$ および $0 \le j \le \min(a,b)$ に対して
$$p_{a,b}(j) := \sum_{r=j}^{\min(a,b)} \beta_{a,b}(j, r)\, d_{a,b}(r)$$
とおく。なお、$c_{a,b}(t)$ で直接表示すると次のようになる：
$$\begin{aligned}
p_{k,k}(j) &= \sum_{t=0}^{k} \left(\sum_{i=0}^{j} (-1)^i \binom{j}{i}\binom{k-j+i}{t-j+i}\binom{n-k-i}{k-t-i}\right) c_{k,k}(t) && (0 \le j \le k), \\
p_{k+1,k+1}(j) &= \sum_{t=0}^{k+1} \left(\sum_{i=0}^{j} (-1)^i \binom{j}{i}\binom{k+1-j+i}{t-j+i}\binom{n-k-1-i}{k+1-t-i}\right) c_{k+1,k+1}(t) && (0 \le j \le k+1), \\
p_{k,k+1}(j) &= \sqrt{\frac{n-k-j}{k+1-j}} \sum_{t=0}^{k} \left(\sum_{i=0}^{j} (-1)^i \binom{j}{i}\binom{k+1-j+i}{t-j+i}\binom{n-k-1-i}{k-t-i}\right) c_{k,k+1}(t) && (0 \le j \le k).
\end{aligned}$$
ここで、縮約行列 $P_0, \dots, P_k$（$2 \times 2$ 実対称行列）および $P_{k+1}$（$1 \times 1$ 実対称行列）を
$$P_j := \begin{pmatrix} p_{k,k}(j) & p_{k,k+1}(j) \\ p_{k,k+1}(j) & p_{k+1,k+1}(j) \end{pmatrix} \quad (0 \le j \le k), \qquad P_{k+1} := \bigl(p_{k+1,k+1}(k+1)\bigr)$$
と定義する。

---

**(1) 特性多項式と各因子の重複度**
$$ \det(x I_{|\Omega|} - M) = \bigl(x - p_{k+1,k+1}(k+1)\bigr)^{m_{k+1}} \prod_{j=0}^{k} \Bigl(x^2 - \bigl(p_{k,k}(j) + p_{k+1,k+1}(j)\bigr) x + \bigl(p_{k,k}(j) p_{k+1,k+1}(j) - p_{k,k+1}(j)^2\bigr)\Bigr)^{m_j}. $$
各 2 次因子 $\det(x I_2 - P_j)$（$0 \le j \le k$）の重複度は $m_j = \binom{n}{j} - \binom{n}{j-1}$、1 次因子 $x - p_{k+1,k+1}(k+1)$ の重複度は $m_{k+1} = \binom{n}{k+1} - \binom{n}{k}$ である（ただしパラメータ $c_{a,b}(t)$ の特殊値によって異なる $j$ に対応する因子同士が一致したり共通の 1 次因子を持ったりする場合は、その重複度を合算する）。

**(2) 半正定値性の必要十分条件**
$M$ が半正定値であるための必要十分条件は、上記 $k+2 = O(k)$ 個の縮約行列 $P_0, P_1, \dots, P_k, P_{k+1}$ がすべて半正定値であることである。成分で書き下せば、
- 各 $j \in \{0, 1, \dots, k\}$ について $p_{k,k}(j) \ge 0,\; p_{k+1,k+1}(j) \ge 0,\; p_{k,k}(j) p_{k+1,k+1}(j) \ge p_{k,k+1}(j)^2$,
- $p_{k+1,k+1}(k+1) \ge 0$.

**(3) 一意存在**
任意の $2 \times 2$ 実対称行列 $P_0, \dots, P_k$ と任意の $1 \times 1$ 実対称行列 $P_{k+1}$ を互いに独立に指定したとき、対応する実数値関数族 $c_{a,b}(t)$（対称性 $c_{k+1,k}(t) = c_{k,k+1}(t)$ を満たす）は常に一意に存在する。

**(4) 復元アルゴリズム**
与えられた縮約行列 $P_j = \begin{pmatrix} p_{k,k}(j) & p_{k,k+1}(j) \\ p_{k,k+1}(j) & p_{k+1,k+1}(j) \end{pmatrix}$（$0 \le j \le k$）および $P_{k+1} = (p_{k+1,k+1}(k+1))$ から、次の有限手順（$O(k^2)$ 回の演算）で $c_{a,b}(t)$ を一意に復元できる：

1. **後退代入**：$(a, b) \in \{(k,k),\,(k,k+1),\,(k+1,k+1)\}$ のそれぞれについて $m := \min(a,b)$ とし、$j = m, m-1, \dots, 0$ の降順に
   $$d_{a,b}(j) := \frac{1}{\beta_{a,b}(j, j)} \left( p_{a,b}(j) - \sum_{r=j+1}^{m} \beta_{a,b}(j, r)\, d_{a,b}(r) \right)$$
   を計算する（$j = m$ のときの空和は $0$ とする）。
2. **二項変換**：上の 3 つの組 $(a, b)$ と各 $t = 0, 1, \dots, \min(a,b)$ について
   $$c_{a,b}(t) := \sum_{r=0}^{t} \binom{t}{r} d_{a,b}(r)$$
   を計算する。
3. **対称化**：各 $t = 0, 1, \dots, k$ について $c_{k+1,k}(t) := c_{k,k+1}(t)$ と定める。

---

### 完全な証明

#### 準備：上昇・下降作用素と調和空間への直交直和分解

$[n] := \{1, \dots, n\}$ とし、各 $a \in \{0, 1, \dots, n\}$ に対して $\Omega_a := \{S \subseteq [n] : |S| = a\}$、$V_a := \mathbb{R}^{\Omega_a}$ とおく。$V_a$ の標準正規直交基底を $\{e_S : S \in \Omega_a\}$、標準内積を $\langle \cdot, \cdot \rangle$ とする。便宜上 $V_{-1} = V_{n+1} = \{0\}$ と定める。

まず、$a, b \in \{k, k+1\}$ と $t \in \mathbb{Z}_{\ge 0}$ について $|S \cap T| = t$ が実現可能である条件は、$R \in \Omega_t$ を固定した上で $[n] \setminus R$ から互いに素な $(a-t)$ 元集合と $(b-t)$ 元集合を取れること、すなわち $0 \le t \le \min(a,b)$ かつ $(a-t) + (b-t) \le n-t$ である。$n \ge 2k+2$ より $a+b-t \le (k+1)+(k+1)-0 = 2k+2 \le n$ が常に成立するため、$c_{a,b}(t)$ の定義域は正確に $\{0, 1, \dots, \min(a,b)\}$ である。

$\Omega = \Omega_k \sqcup \Omega_{k+1}$ より $\mathbb{R}^\Omega = V_k \oplus V_{k+1}$ であり、$M$ はブロック行列
$$M = \begin{pmatrix} M_{k,k} & M_{k,k+1} \\ M_{k+1,k} & M_{k+1,k+1} \end{pmatrix}$$
として表される。ここで $M_{a,b} : V_b \to V_a$ は $(M_{a,b})_{S,T} = c_{a,b}(|S \cap T|)$ で定義され、対称性 $c_{a,b} = c_{b,a}$ より $M_{k+1,k} = M_{k,k+1}^T$ である。

上昇作用素 $U_a : V_a \to V_{a+1}$ と下降作用素 $D_a : V_a \to V_{a-1}$ を
$$U_a e_S := \sum_{\substack{T \in \Omega_{a+1} \\ S \subseteq T}} e_T, \qquad D_a e_S := \sum_{\substack{R \in \Omega_{a-1} \\ R \subseteq S}} e_R$$
により定義する（$U_n = 0, D_0 = 0$）。明らかに $U_a^T = D_{a+1}$ である。

**補題 1.** 任意の $a \in \{0, 1, \dots, n\}$ に対して
$$D_{a+1} U_a - U_{a-1} D_a = (n - 2a) I_{V_a}.$$

*証明.* 任意の $S \in \Omega_a$ に対して $e_S$ に両辺を作用させる。$a = 0$ のときは $U_{-1}D_0 = 0$ かつ $D_1 U_0 e_\emptyset = n e_\emptyset$ より成り立つ。$a = n$ のときは $D_{n+1}U_n = 0$ かつ $U_{n-1}D_n e_{[n]} = n e_{[n]}$ より成り立つ。$1 \le a \le n-1$ のとき、
$$D_{a+1} U_a e_S = \sum_{\substack{T \in \Omega_{a+1} \\ S \subseteq T}} \sum_{\substack{R \in \Omega_a \\ R \subseteq T}} e_R, \qquad U_{a-1} D_a e_S = \sum_{\substack{R' \in \Omega_{a-1} \\ R' \subseteq S}} \sum_{\substack{R \in \Omega_a \\ R' \subseteq R}} e_R.$$
$R = S$ の係数は前者では $n - a$（$|T \setminus S| = 1$ の選び方）、後者では $a$（$|S \setminus R'| = 1$ の選び方）である。$|R \cap S| = a - 1$ なる $R \in \Omega_a$ については、$T = R \cup S$ および $R' = R \cap S$ がそれぞれ一意に定まるので、係数は双方とも $1$ である。他の $R \in \Omega_a$ の係数は双方とも $0$ である。よって差は $(n - 2a) e_S$ となる。 $\square$

非負整数 $m$ に対して合成作用素 $U_j^{(m)} : V_j \to V_{j+m}$ および $D_a^{(m)} : V_a \to V_{a-m}$ を
$$U_j^{(m)} := U_{j+m-1} \cdots U_{j+1} U_j, \qquad D_a^{(m)} := D_{a-m+1} \cdots D_{a-1} D_a$$
とおく（$m = 0$ のときは恒等写像）。また包含関係の接続作用素 $\widetilde{U}_j^{(m)} : V_j \to V_{j+m}$ および $\widetilde{D}_a^{(m)} : V_a \to V_{a-m}$ を
$$(\widetilde{U}_j^{(m)})_{T, S} := \begin{cases} 1 & (S \subseteq T), \\ 0 & (\text{その他}), \end{cases} \qquad \widetilde{D}_{j+m}^{(m)} := (\widetilde{U}_j^{(m)})^T$$
で定義する。$S \subseteq T$（$|S| = j, |T| = j+m$）を満たす長さ $m$ の鎖 $S = S_0 \subset S_1 \subset \dots \subset S_m = T$ の個数は $m!$ なので、
$$U_j^{(m)} = m!\, \widetilde{U}_j^{(m)}, \qquad D_{j+m}^{(m)} = m!\, \widetilde{D}_{j+m}^{(m)}$$
が成り立つ。さらに、$0 \le j \le r \le a \le n$ のとき、
$$\widetilde{U}_r^{(a-r)} \widetilde{U}_j^{(r-j)} = \frac{1}{(a-r)!(r-j)!} U_r^{(a-r)} U_j^{(r-j)} = \frac{1}{(a-r)!(r-j)!} U_j^{(a-j)} = \binom{a-j}{r-j} \widetilde{U}_j^{(a-j)}.$$

各 $j \in \{0, 1, \dots, k+1\}$ に対し、調和空間を $H_j := \ker D_j \subseteq V_j$ と定める。

**補題 2.** $j, p, q \in \mathbb{Z}_{\ge 0}$ が $n - 2j - q \ge 0$ を満たすとする。任意の $v \in H_j$ に対して次が成り立つ：
1. $0 \le p \le q$ のとき、$\displaystyle \widetilde{D}_{j+q}^{(p)} \widetilde{U}_j^{(q)} v = \binom{n - 2j - q + p}{p} \widetilde{U}_j^{(q-p)} v$。
2. $p > q$ かつ $j + q - p \ge 0$ のとき、$\displaystyle \widetilde{D}_{j+q}^{(p)} \widetilde{U}_j^{(q)} v = 0$。

*証明.* まず $m \ge 1$ かつ $j + m \le n$ のとき、
$$D_{j+m} U_j^{(m)} v = m(n - 2j - m + 1) U_j^{(m-1)} v \tag{$\ast$}$$
であることを $m$ に関する帰納法で示す。$m = 1$ のときは補題 1 と $D_j v = 0$ より $D_{j+1} U_j v = U_{j-1} D_j v + (n-2j) v = (n-2j) v$ となり成立する。$m \ge 2$ で $m-1$ の場合に成立すると仮定すると、補題 1 より
$$\begin{aligned}
D_{j+m} U_j^{(m)} v &= D_{j+m} U_{j+m-1} U_j^{(m-1)} v \\
&= U_{j+m-2} D_{j+m-1} U_j^{(m-1)} v + \bigl(n - 2(j+m-1)\bigr) U_j^{(m-1)} v \\
&= \bigl[(m-1)(n - 2j - m + 2) + (n - 2j - 2m + 2)\bigr] U_j^{(m-1)} v \\
&= \bigl[m(n - 2j) - m(m-1)\bigr] U_j^{(m-1)} v = m(n - 2j - m + 1) U_j^{(m-1)} v.
\end{aligned}$$
よって $(\ast)$ が成り立つ。

次に 1. を示すため、$0 \le p \le q$ に対して
$$D_{j+q}^{(p)} U_j^{(q)} v = \frac{q!}{(q-p)!} \cdot \frac{(n - 2j - q + p)!}{(n - 2j - q)!}\, U_j^{(q-p)} v$$
を $p$ に関する帰納法で証明する。$p = 0$ のときは自明である。$1 \le p \le q$ で $p - 1$ の場合に成立すると仮定すると、$(\ast)$ で $m = q - p + 1$ とおくことにより
$$\begin{aligned}
D_{j+q}^{(p)} U_j^{(q)} v &= D_{j+q-p+1} D_{j+q}^{(p-1)} U_j^{(q)} v \\
&= \frac{q!}{(q-p+1)!} \cdot \frac{(n-2j-q+p-1)!}{(n-2j-q)!}\, D_{j+q-p+1} U_j^{(q-p+1)} v \\
&= \frac{q!}{(q-p+1)!} \cdot \frac{(n-2j-q+p-1)!}{(n-2j-q)!} \cdot (q-p+1)(n-2j-q+p)\, U_j^{(q-p)} v \\
&= \frac{q!}{(q-p)!} \cdot \frac{(n-2j-q+p)!}{(n-2j-q)!}\, U_j^{(q-p)} v.
\end{aligned}$$
両辺を $p!\,q!$ で割れば 1. を得る。

最後に 2. については、$p > q$ かつ $j+q-p \ge 0$ のとき、1. で $p = q$ とした式から
$$\widetilde{D}_{j+q}^{(p)} \widetilde{U}_j^{(q)} v = \frac{q!\,(p-q)!}{p!} \widetilde{D}_j^{(p-q)} \widetilde{D}_{j+q}^{(q)} \widetilde{U}_j^{(q)} v = \frac{q!\,(p-q)!}{p!} \binom{n-2j}{q} \widetilde{D}_j^{(p-q)} v = 0$$
（$p - q \ge 1$ より $\widetilde{D}_j^{(p-q)} = \frac{1}{(p-q)!} D_{j-(p-q)+1} \cdots D_j$ であり $D_j v = 0$）。 $\square$

**命題 3.** 各 $a \in \{0, 1, \dots, k+1\}$ と $j \in \{0, 1, \dots, a\}$ に対し、$n - 2j - (a - j) = n - a - j \ge 2k+2 - (k+1) - (k+1) = 0$ であるから $\binom{n-2j}{a-j} \ge 1$ である。線形写像 $Q_{a,j} : H_j \to V_a$ を
$$Q_{a,j} := \binom{n-2j}{a-j}^{-1/2} \widetilde{U}_j^{(a-j)}\big|_{H_j}$$
で定義すると、次が成り立つ：
1. $Q_{a,j}^T Q_{a,j} = I_{H_j}$、および $j \neq j'$ に対して $Q_{a,j}^T Q_{a,j'} = 0$。
2. 直交直和分解 $\displaystyle V_a = \bigoplus_{j=0}^{a} \operatorname{im} Q_{a,j}$ が成り立つ。
3. 各 $j \in \{0, 1, \dots, k+1\}$ について $\displaystyle \dim H_j = m_j = \binom{n}{j} - \binom{n}{j-1} \ge 1$ である。

*証明.*
1. 任意の $v, v' \in H_j$ に対し、補題 2(1)（$p = q = a-j$）より
   $$\langle \widetilde{U}_j^{(a-j)} v, \widetilde{U}_j^{(a-j)} v' \rangle = \langle \widetilde{D}_a^{(a-j)} \widetilde{U}_j^{(a-j)} v, v' \rangle = \binom{n-2j}{a-j} \langle v, v' \rangle.$$
   よって $Q_{a,j}^T Q_{a,j} = I_{H_j}$。次に $0 \le j < j' \le a$ とし、$v \in H_j, w \in H_{j'}$ とすると、補題 2(1)（$q = a-j, p = a-j'$）より
   $$\langle \widetilde{U}_j^{(a-j)} v, \widetilde{U}_{j'}^{(a-j')} w \rangle = \langle \widetilde{D}_a^{(a-j')} \widetilde{U}_j^{(a-j)} v, w \rangle = \binom{n-j-j'}{a-j'} \langle \widetilde{U}_j^{(j'-j)} v, w \rangle.$$
   $j' - j \ge 1$ より $\widetilde{U}_j^{(j'-j)} v = \frac{1}{(j'-j)!} U_{j'-1} U_j^{(j'-j-1)} v \in \operatorname{im} U_{j'-1}$ であり、$w \in \ker D_{j'} = (\operatorname{im} U_{j'-1})^\perp$ であるから上式は $0$ となる。よって $Q_{a,j}^T Q_{a,j'} = 0$。

2. $a$ に関する帰納法で示す。$a = 0$ のときは $D_0 = 0$ より $H_0 = V_0$ であり自明。$1 \le a \le k+1$ で $a-1$ の場合に成立すると仮定すると、$V_a = \ker D_a \oplus (\ker D_a)^\perp = H_a \oplus \operatorname{im} U_{a-1}$ であり、帰納法の仮定より
   $$\operatorname{im} U_{a-1} = \sum_{j=0}^{a-1} U_{a-1} U_j^{(a-1-j)}(H_j) = \sum_{j=0}^{a-1} U_j^{(a-j)}(H_j) = \sum_{j=0}^{a-1} \operatorname{im} Q_{a,j}.$$
   $H_a = \operatorname{im} Q_{a,a}$ と 1. の直交性を合わせて $V_a = \bigoplus_{j=0}^{a} \operatorname{im} Q_{a,j}$ を得る。

3. 1. と 2. より $\dim V_a = \sum_{j=0}^{a} \dim H_j$（$0 \le a \le k+1$）であるから、$\dim H_0 = \binom{n}{0} = 1$、および $1 \le j \le k+1$ に対して
   $$\dim H_j = \dim V_j - \dim V_{j-1} = \binom{n}{j} - \binom{n}{j-1} = \frac{n - 2j + 1}{j}\binom{n}{j-1}.$$
   $n \ge 2k+2$ および $j \le k+1$ より $n - 2j + 1 \ge 1 > 0$ であり、$\binom{n}{j-1} \ge 1$ であるから $m_j \ge 1$。 $\square$

---

#### 作用素 $M_{a,b}$ のブロック対角化

$a, b \in \{k, k+1\}$ と $0 \le t, r \le \min(a,b)$ に対して、作用素 $A_{a,b}^{(t)}, B_{a,b}^{(r)} : V_b \to V_a$ を
$$(A_{a,b}^{(t)})_{S,T} := \begin{cases} 1 & (|S \cap T| = t), \\ 0 & (\text{その他}), \end{cases} \qquad B_{a,b}^{(r)} := \widetilde{U}_r^{(a-r)} \widetilde{D}_b^{(b-r)}$$
で定義する。任意の $S \in \Omega_a, T \in \Omega_b$ に対し
$$(B_{a,b}^{(r)})_{S,T} = \bigl|\{R \in \Omega_r : R \subseteq S \cap T\}\bigr| = \binom{|S \cap T|}{r}$$
なので、
$$B_{a,b}^{(r)} = \sum_{t=r}^{\min(a,b)} \binom{t}{r} A_{a,b}^{(t)}$$
が成り立つ。二項反転公式により逆は
$$A_{a,b}^{(t)} = \sum_{r=t}^{\min(a,b)} (-1)^{r-t} \binom{r}{t} B_{a,b}^{(r)}$$
である（実際、$\sum_{r=t}^{s} (-1)^{r-t} \binom{r}{t}\binom{s}{r} = \binom{s}{t}\sum_{r=t}^{s}(-1)^{r-t}\binom{s-t}{r-t} = \binom{s}{t}\delta_{s,t} = \delta_{s,t}$）。

したがって $m := \min(a,b)$ とおくと、
$$M_{a,b} = \sum_{t=0}^{m} c_{a,b}(t) A_{a,b}^{(t)} = \sum_{r=0}^{m} d_{a,b}(r) B_{a,b}^{(r)}, \qquad d_{a,b}(r) := \sum_{t=0}^{r} (-1)^{r-t} \binom{r}{t} c_{a,b}(t) \tag{1}$$
と表され、同じ二項反転公式により
$$c_{a,b}(t) = \sum_{r=0}^{t} \binom{t}{r} d_{a,b}(r) \qquad (0 \le t \le m) \tag{2}$$
が成り立つ（実際、$\sum_{r=0}^{t}\binom{t}{r}\sum_{s=0}^{r}(-1)^{r-s}\binom{r}{s}c(s) = \sum_{s=0}^{t} c(s)\binom{t}{s}(1-1)^{t-s} = c(t)$）。

**補題 4.** $a, b \in \{k, k+1\}$、$0 \le r \le \min(a,b)$、$0 \le j \le b$ とする。
1. $r < j$ ならば $B_{a,b}^{(r)} Q_{b,j} = 0$。
2. $r \ge j$ ならば
   $$B_{a,b}^{(r)} Q_{b,j} = \sqrt{\frac{\binom{n-2j}{a-j}}{\binom{n-2j}{b-j}}} \binom{a-j}{r-j} \binom{n-j-r}{b-r} Q_{a,j}.$$

*証明.* 任意の $v \in H_j$ に対し $B_{a,b}^{(r)} \widetilde{U}_j^{(b-j)} v = \widetilde{U}_r^{(a-r)} \widetilde{D}_b^{(b-r)} \widetilde{U}_j^{(b-j)} v$。$q = b-j$, $p = b-r$ とおくと $n - 2j - q = n - j - b \ge 0$。
- $r < j$ のときは $p > q$ かつ $j + q - p = r \ge 0$ なので、補題 2(2) より $\widetilde{D}_b^{(b-r)} \widetilde{U}_j^{(b-j)} v = 0$。よって 1. が成り立つ。
- $r \ge j$ のときは $0 \le p \le q$ かつ $n - 2j - q + p = n - j - r$、$q - p = r - j$ なので、補題 2(1) より
  $$\widetilde{U}_r^{(a-r)} \widetilde{D}_b^{(b-r)} \widetilde{U}_j^{(b-j)} v = \binom{n-j-r}{b-r} \widetilde{U}_r^{(a-r)} \widetilde{U}_j^{(r-j)} v = \binom{a-j}{r-j}\binom{n-j-r}{b-r} \widetilde{U}_j^{(a-j)} v.$$
  両辺に $\binom{n-2j}{b-j}^{-1/2}$ を掛けて $Q_{a,j}, Q_{b,j}$ の定義を用いれば 2. を得る。 $\square$

補題 4 の係数 $\sqrt{\frac{\binom{n-2j}{a-j}}{\binom{n-2j}{b-j}}} \binom{a-j}{r-j}\binom{n-j-r}{b-r}$ を具体的に評価すると：
- $(a,b) = (k,k)$ のとき $\beta_{k,k}(j, r) = \binom{k-j}{r-j}\binom{n-j-r}{k-r}$、
- $(a,b) = (k+1,k+1)$ のとき $\beta_{k+1,k+1}(j, r) = \binom{k+1-j}{r-j}\binom{n-j-r}{k+1-r}$、
- $(a,b) = (k+1,k)$ のとき $\frac{\binom{n-2j}{k+1-j}}{\binom{n-2j}{k-j}} = \frac{n-k-j}{k+1-j}$ より $\beta_{k,k+1}(j, r) = \sqrt{\frac{n-k-j}{k+1-j}}\binom{k+1-j}{r-j}\binom{n-j-r}{k-r}$。

よって (1) と補題 4 から、次が成り立つ：
- $M_{k,k} Q_{k,j} = p_{k,k}(j) Q_{k,j}$ （$0 \le j \le k$），
- $M_{k+1,k+1} Q_{k+1,j} = p_{k+1,k+1}(j) Q_{k+1,j}$ （$0 \le j \le k+1$），
- $M_{k+1,k} Q_{k,j} = p_{k,k+1}(j) Q_{k+1,j}$ （$0 \le j \le k$）。

さらに $M_{k,k+1} = M_{k+1,k}^T$ と命題 3(1) より、$0 \le j \le k$ および $0 \le j' \le k+1$ に対して
$$Q_{k,j}^T M_{k,k+1} Q_{k+1,j'} = \bigl(Q_{k+1,j'}^T M_{k+1,k} Q_{k,j}\bigr)^T = \begin{cases} p_{k,k+1}(j) I_{H_j} & (j' = j), \\ 0 & (j' \neq j). \end{cases}$$
$V_k = \bigoplus_{j=0}^{k} \operatorname{im} Q_{k,j}$ なので、
- $M_{k,k+1} Q_{k+1,j} = p_{k,k+1}(j) Q_{k,j}$ （$0 \le j \le k$），
- $M_{k,k+1} Q_{k+1,k+1} = 0$。

また、$c_{a,b}(t)$ による直接表示を得るために $A_{a,b}^{(t)} Q_{b,j}$ を計算する。$a, b \in \{k, k+1\}$, $0 \le t \le \min(a,b)$, $0 \le j \le \min(a,b)$ とする。$S \in \Omega_a, R \in \Omega_j$ に対し $|S \cap R| = s$, $i := j - s = |R \setminus S|$ とおくと、条件 $R \subseteq T \in \Omega_b$ かつ $|S \cap T| = t$ は、$S \setminus R$（濃度 $a - s$）から $t - s$ 個、$[n] \setminus (S \cup R)$（濃度 $n - a - j + s$）から $b - t - j + s$ 個をそれぞれ選ぶことと同値である（$a - s \ge 0$ かつ $n - a - j + s \ge 0$ は $s \le \min(a,j)$ および $n \ge 2k+2$ より保証される）。したがって、
$$A_{a,b}^{(t)} \widetilde{U}_j^{(b-j)} = \sum_{s=0}^{j} \binom{a-s}{t-s} \binom{n-a-j+s}{b-t-j+s} A_{a,j}^{(s)}.$$
任意の $v \in H_j = \ker D_j$ に対し、$A_{a,j}^{(s)} = \sum_{r=s}^{j} (-1)^{r-s}\binom{r}{s} \widetilde{U}_r^{(a-r)} \widetilde{D}_j^{(j-r)}$ において $r < j$ の項は $D_j v = 0$ より消滅し、$r = j$ の項のみ残って $A_{a,j}^{(s)} v = (-1)^{j-s}\binom{j}{s} \widetilde{U}_j^{(a-j)} v$ となる。$i = j - s$ と置換すれば
$$A_{a,b}^{(t)} Q_{b,j} = \sqrt{\frac{\binom{n-2j}{a-j}}{\binom{n-2j}{b-j}}} \left(\sum_{i=0}^{j} (-1)^i \binom{j}{i}\binom{a-j+i}{t-j+i}\binom{n-a-i}{b-t-i}\right) Q_{a,j}$$
を得る。$(a,b) = (k,k),\,(k+1,k+1),\,(k+1,k)$ の各場合について $t$ で重み付けして和をとれば、最終解答に掲げた $c_{a,b}(t)$ による直接表示が従う（$j = k+1, a = b = k+1$ も同様）。

---

#### (1) の証明

各 $j \in \{0, 1, \dots, k+1\}$ について $H_j$ の正規直交基底 $\{u_{j,1}, \dots, u_{j, m_j}\}$ を一つ固定する。命題 3(1),(2) より、
- $(Q_{k,j} u_{j,\ell},\, 0),\; (0,\, Q_{k+1,j} u_{j,\ell})$ （$0 \le j \le k,\; 1 \le \ell \le m_j$），
- $(0,\, Q_{k+1,k+1} u_{k+1,\ell})$ （$1 \le \ell \le m_{k+1}$）

を順に並べたものは $V_k \oplus V_{k+1} = \mathbb{R}^\Omega$ の正規直交基底をなす。これらを列ベクトルとする実直交行列を $Q$ とする。前節の作用式より、各 $j \in \{0, \dots, k\}$ と $\ell \in \{1, \dots, m_j\}$ に対して
$$\begin{aligned}
M(Q_{k,j} u_{j,\ell},\, 0) &= p_{k,k}(j)(Q_{k,j} u_{j,\ell},\, 0) + p_{k,k+1}(j)(0,\, Q_{k+1,j} u_{j,\ell}), \\
M(0,\, Q_{k+1,j} u_{j,\ell}) &= p_{k,k+1}(j)(Q_{k,j} u_{j,\ell},\, 0) + p_{k+1,k+1}(j)(0,\, Q_{k+1,j} u_{j,\ell}),
\end{aligned}$$
また $j = k+1$ と $\ell \in \{1, \dots, m_{k+1}\}$ に対して
$$M(0,\, Q_{k+1,k+1} u_{k+1,\ell}) = p_{k+1,k+1}(k+1)(0,\, Q_{k+1,k+1} u_{k+1,\ell})$$
が成り立つ。したがって $Q^T M Q$ は、$P_j$ の $m_j$ 個のコピー（$0 \le j \le k+1$）を対角に並べたブロック対角行列
$$Q^T M Q = \operatorname{diag}\bigl(\underbrace{P_0, \dots, P_0}_{m_0},\; \underbrace{P_1, \dots, P_1}_{m_1},\; \dots,\; \underbrace{P_k, \dots, P_k}_{m_k},\; \underbrace{P_{k+1}, \dots, P_{k+1}}_{m_{k+1}}\bigr) \tag{3}$$
となる。直交相似は特性多項式を保存するから、
$$\begin{aligned}
\det(x I_{|\Omega|} - M) &= \det(x I_{|\Omega|} - Q^T M Q) = \bigl(x - p_{k+1,k+1}(k+1)\bigr)^{m_{k+1}} \prod_{j=0}^{k} \det(x I_2 - P_j)^{m_j} \\
&= \bigl(x - p_{k+1,k+1}(k+1)\bigr)^{m_{k+1}} \prod_{j=0}^{k} \Bigl(x^2 - \bigl(p_{k,k}(j) + p_{k+1,k+1}(j)\bigr) x + \bigl(p_{k,k}(j) p_{k+1,k+1}(j) - p_{k,k+1}(j)^2\bigr)\Bigr)^{m_j}
\end{aligned}$$
を得る。ここで各因子の重複度は、それぞれ $m_j = \binom{n}{j} - \binom{n}{j-1}$ である（特殊値により異なる $j$ の因子が一致したり共通根を持ったりする場合は、その重複度を合算する）。総次数は $m_{k+1} + 2\sum_{j=0}^k m_j = \bigl(\binom{n}{k+1}-\binom{n}{k}\bigr) + 2\binom{n}{k} = |\Omega|$ である。 $\square$

---

#### (2) の証明

$Q$ は実直交行列なので、$M$ が半正定値であることと (3) のブロック対角行列 $Q^T M Q$ が半正定値であることは同値である。任意の実ベクトル $y \in \mathbb{R}^{|\Omega|}$ を (3) のブロック構造に合わせて $y_{j,\ell} \in \mathbb{R}^2$（$0 \le j \le k,\; 1 \le \ell \le m_j$）および $y_{k+1,\ell} \in \mathbb{R}$（$1 \le \ell \le m_{k+1}$）に分割すると、
$$y^T (Q^T M Q) y = \sum_{j=0}^{k} \sum_{\ell=1}^{m_j} y_{j,\ell}^T P_j y_{j,\ell} + \sum_{\ell=1}^{m_{k+1}} p_{k+1,k+1}(k+1)\, y_{k+1,\ell}^2.$$
- （十分性）すべての $P_j$（$0 \le j \le k+1$）が半正定値ならば、右辺の各項がすべて非負なので、任意の $y \in \mathbb{R}^{|\Omega|}$ に対し $y^T (Q^T M Q) y \ge 0$、すなわち $M$ は半正定値である。
- （必要性）$M$ が半正定値であるとする。命題 3(3) よりすべての $j \in \{0, 1, \dots, k+1\}$ について $m_j \ge 1$ である。任意の $j \in \{0, \dots, k\}$ と任意の $u \in \mathbb{R}^2$ に対し、$y_{j,1} = u$ かつ他のすべてのブロックを $0$ とおけば $0 \le y^T(Q^T M Q) y = u^T P_j u$ となるから $P_j$ は半正定値である。同様に $y_{k+1,1} = 1$ かつ他のすべてのブロックを $0$ とおけば $0 \le p_{k+1,k+1}(k+1)$ を得るから $P_{k+1}$ は半正定値である。

なお、実対称 $2 \times 2$ 行列 $P_j = \begin{pmatrix} p_{k,k}(j) & p_{k,k+1}(j) \\ p_{k,k+1}(j) & p_{k+1,k+1}(j) \end{pmatrix}$ が半正定値であることは、すべての主小行列式が非負であること、すなわち $p_{k,k}(j) \ge 0,\; p_{k+1,k+1}(j) \ge 0,\; p_{k,k}(j) p_{k+1,k+1}(j) \ge p_{k,k+1}(j)^2$ と同値である。縮約行列の個数は $k + 2 = O(k)$ である。 $\square$

---

#### (3) の証明

対称性 $c_{a,b}(t) = c_{b,a}(t)$ を満たす実数値関数族 $c = (c_{a,b}(t))$ 全体がなす実ベクトル空間を $\mathcal{C}$ とすると、独立な成分は
$$c^{(k,k)} = \bigl(c_{k,k}(t)\bigr)_{t=0}^{k} \in \mathbb{R}^{k+1}, \quad c^{(k,k+1)} = \bigl(c_{k,k+1}(t)\bigr)_{t=0}^{k} \in \mathbb{R}^{k+1}, \quad c^{(k+1,k+1)} = \bigl(c_{k+1,k+1}(t)\bigr)_{t=0}^{k+1} \in \mathbb{R}^{k+2}$$
の 3 組である（$c_{k+1,k}(t) = c_{k,k+1}(t)$ により残りは一意に定まる）。一方、縮約行列族 $(P_0, \dots, P_k, P_{k+1})$ の独立な成分は
$$p^{(k,k)} = \bigl(p_{k,k}(j)\bigr)_{j=0}^{k} \in \mathbb{R}^{k+1}, \quad p^{(k,k+1)} = \bigl(p_{k,k+1}(j)\bigr)_{j=0}^{k} \in \mathbb{R}^{k+1}, \quad p^{(k+1,k+1)} = \bigl(p_{k+1,k+1}(j)\bigr)_{j=0}^{k+1} \in \mathbb{R}^{k+2}$$
の 3 組である。

定義より、$c \mapsto (P_0, \dots, P_{k+1})$ は 3 つの組 $(a, b) \in \{(k,k),\,(k,k+1),\,(k+1,k+1)\}$ ごとに完全に分離した線形写像 $c^{(a,b)} \mapsto p^{(a,b)}$ の直和であり、各組（$m := \min(a,b)$ とおく）において次の 2 つの線形変換の合成となっている：
$$p^{(a,b)} = U_{a,b} L_m c^{(a,b)}.$$
ここで：
- $L_m \in \mathbb{R}^{(m+1) \times (m+1)}$ は $(L_m)_{r,t} = (-1)^{r-t}\binom{r}{t}$（$0 \le t \le r \le m$、$t > r$ で $0$）で与えられる下三角行列であり、すべての対角成分が $1$ なので $\det L_m = 1 \neq 0$（正則）。
- $U_{a,b} \in \mathbb{R}^{(m+1) \times (m+1)}$ は $(U_{a,b})_{j,r} = \beta_{a,b}(j, r)$（$0 \le j \le r \le m$、$r < j$ で $0$）で与えられる上三角行列である。その対角成分は
  $$\begin{aligned}
  \beta_{k,k}(j, j) &= \binom{n-2j}{k-j} & (0 \le j \le k), \\
  \beta_{k+1,k+1}(j, j) &= \binom{n-2j}{k+1-j} & (0 \le j \le k+1), \\
  \beta_{k,k+1}(j, j) &= \sqrt{\frac{n-k-j}{k+1-j}}\binom{n-2j}{k-j} & (0 \le j \le k)
  \end{aligned}$$
  である。$n \ge 2k+2$ より、いずれの場合も $0 \le a - j \le n - 2j$（$(k,k+1)$ では $n - k - j \ge 2 > 0$ および $k + 1 - j \ge 1 > 0$）が成り立つため、すべての対角成分 $\beta_{a,b}(j, j)$ は厳密に正である。したがって $\det U_{a,b} = \prod_{j=0}^{m} \beta_{a,b}(j, j) > 0$（正則）。

よって各合成写像 $U_{a,b} L_m$ は正則であり、任意の $(p^{(k,k)}, p^{(k,k+1)}, p^{(k+1,k+1)}) \in \mathbb{R}^{k+1} \oplus \mathbb{R}^{k+1} \oplus \mathbb{R}^{k+2}$ に対して、対応する対称関数族 $c = (c_{a,b}(t)) \in \mathcal{C}$ が一意に存在する。 $\square$

---

#### (4) の証明

最終解答に記した手順は、(3) の 3 つの線形方程式 $U_{a,b} L_m c^{(a,b)} = p^{(a,b)}$ をそれぞれ 2 段階に分けて解くものである。

- **有限性**：手順 1 は各組で $m+1$ 回の反復、手順 2 は各組で $m+1$ 回の反復、手順 3 は $k+1$ 回の代入からなり、いずれも有限回の算術演算（および $k+1$ 個の平方根 $\sqrt{\frac{n-k-j}{k+1-j}}$ の評価）で終了し、全体で $O(k^2)$ 回の演算である。
- **正当性**：各 $(a, b) \in \{(k,k),\,(k,k+1),\,(k+1,k+1)\}$ について $m := \min(a,b)$ とおく。
  1. (3) で示したとおり、すべての $j \in \{0, \dots, m\}$ で $\beta_{a,b}(j, j) > 0$ なので手順 1 の除算は常に定義される。$j = m, m-1, \dots, 0$ の降順に定めることで、右辺の $d_{a,b}(r)$（$r > j$）はすべて計算済みであり、得られたベクトル $d^{(a,b)} = (d_{a,b}(0), \dots, d_{a,b}(m))^T$ は
     $$\beta_{a,b}(j, j) d_{a,b}(j) + \sum_{r=j+1}^{m} \beta_{a,b}(j, r) d_{a,b}(r) = p_{a,b}(j) \qquad (0 \le j \le m),$$
     すなわち $U_{a,b} d^{(a,b)} = p^{(a,b)}$ を満たす。$U_{a,b}$ の正則性により $d^{(a,b)} = U_{a,b}^{-1} p^{(a,b)}$ である。
  2. 手順 2 の定義と (1)・(2) の二項反転公式により、得られた $c^{(a,b)} = (c_{a,b}(0), \dots, c_{a,b}(m))^T$ は $L_m c^{(a,b)} = d^{(a,b)}$、すなわち $c^{(a,b)} = L_m^{-1} d^{(a,b)} = (U_{a,b} L_m)^{-1} p^{(a,b)}$ を満たす。
  3. 手順 3 により $c_{k+1,k}(t) = c_{k,k+1}(t)$ が成り立つので、対称性を満たす関数族 $c = (c_{a,b}(t)) \in \mathcal{C}$ が得られ、これが与えられた縮約行列族 $P_0, \dots, P_{k+1}$ を生成する。

(3) の一意性により、このアルゴリズムの出力が与えられた縮約行列族に対応する唯一の関数族 $c_{a,b}(t)$ である。 $\square$

### FM5_P3 — Response B

### 最終解答

整数 $k \ge 1$ および $n \ge 2k+2$ に対し、$a, b \in \{k, k+1\}$ とし $d_{a,b} := \min(a,b)$ とおく。$S, T \in \Omega$ について $|S|=a, |T|=b$ のとき $|S \cap T|$ の取り得る値は $\{0, 1, \dots, d_{a,b}\}$ の全体である。

まず、各 $(a,b) \in \{k,k+1\}^2$ に対し中間係数 $\alpha_r^{(a,b)}$ を
$$\alpha_r^{(a,b)} := \sum_{t=0}^{r} (-1)^{r-t} \binom{r}{t} c_{a,b}(t) \qquad (0 \le r \le d_{a,b})$$
と定め、$0 \le i \le r \le a \le k+1$ に対して正の実数
$$\gamma_a(i,r) := \sqrt{\binom{a-i}{r-i}\binom{n-i-r}{a-r}}, \qquad \mu_{a,b}(i,r) := \gamma_a(i,r)\gamma_b(i,r)$$
を定める（なお $\mu_{a,a}(i,r) = \binom{a-i}{r-i}\binom{n-i-r}{a-r}$、また $\mu_{k,k+1}(i,r) = \sqrt{\frac{n-k-i}{k+1-i}}\binom{k+1-i}{r-i}\binom{n-i-r}{k-r}$ である）。さらに $0 \le i \le d_{a,b}$ に対し
$$r_i^{(a,b)} := \sum_{r=i}^{d_{a,b}} \mu_{a,b}(i,r)\alpha_r^{(a,b)} = \sum_{t=0}^{d_{a,b}} \left(\sum_{r=\max(i,t)}^{d_{a,b}} (-1)^{r-t}\binom{r}{t}\mu_{a,b}(i,r)\right) c_{a,b}(t)$$
と定義し、$k+2 = O(k)$ 個の高々 $2 \times 2$ の実対称行列（縮約行列）を
$$R_i := \begin{pmatrix} r_i^{(k,k)} & r_i^{(k,k+1)} \\ r_i^{(k,k+1)} & r_i^{(k+1,k+1)} \end{pmatrix} \quad (0 \le i \le k), \qquad R_{k+1} := \bigl(r_{k+1}^{(k+1,k+1)}\bigr) = \bigl(\alpha_{k+1}^{(k+1,k+1)}\bigr)$$
と定める。また $0 \le i \le k+1$ に対し正整数 $m_i$ を
$$m_i := \binom{n}{i} - \binom{n}{i-1} \qquad \left(\text{ただし } \binom{n}{-1} := 0\right)$$
とおく（$m_0 = 1$、$1 \le i \le k+1$ では $m_i = \binom{n}{i-1}\frac{n-2i+1}{i} \ge 1$）。

**(1) 特性多項式と重複度**
$$ \det(\lambda I_{|\Omega|} - M) = \bigl(\lambda - r_{k+1}^{(k+1,k+1)}\bigr)^{m_{k+1}} \prod_{i=0}^{k} \det(\lambda I_2 - R_i)^{m_i} $$
ここで各2次の実係数モニック多項式は
$$ \det(\lambda I_2 - R_i) = \lambda^2 - \bigl(r_i^{(k,k)} + r_i^{(k+1,k+1)}\bigr)\lambda + \Bigl(r_i^{(k,k)} r_i^{(k+1,k+1)} - \bigl(r_i^{(k,k+1)}\bigr)^2\Bigr) \qquad (0 \le i \le k) $$
であり、その重複度（指数）は $m_i = \binom{n}{i} - \binom{n}{i-1}$、1次因子 $\lambda - r_{k+1}^{(k+1,k+1)}$ の重複度（指数）は $m_{k+1} = \binom{n}{k+1} - \binom{n}{k}$ である。

（補足：各 $R_i$ は実対称なので $\det(\lambda I_2 - R_i)$ の判別式は非負であり、実数体上では各々2つの実1次因子に分解する。また異なる添字 $i, j$ の間で因子や固有値が偶然一致する場合、既約因子あるいは特定固有値としての総重複度は対応する $m_i$ の和となる。）

**(2) 半正定値性の必要十分条件**
$M$ が半正定値であるための必要十分条件は、上記の $k+2 = O(k)$ 個の縮約行列 $R_0, R_1, \dots, R_k, R_{k+1}$ がすべて半正定値であることである。すなわち、
$$r_i^{(k,k)} \ge 0, \quad r_i^{(k+1,k+1)} \ge 0, \quad r_i^{(k,k)} r_i^{(k+1,k+1)} - \bigl(r_i^{(k,k+1)}\bigr)^2 \ge 0 \qquad (0 \le i \le k),$$
$$r_{k+1}^{(k+1,k+1)} \ge 0$$
がすべて成り立つことである。

**(3) 一意存在**
任意に与えられた $2 \times 2$ 実対称行列 $R_0, \dots, R_k$ および $1 \times 1$ 実対称行列 $R_{k+1}$ の組に対し、対称性 $c_{a,b}(t) = c_{b,a}(t)$ を満たし対応する縮約行列族がちょうど $(R_0, \dots, R_{k+1})$ となる実数値関数族 $\{c_{a,b}(t)\}$ が常にただ一組存在する。

**(4) 一意復元の有限アルゴリズム**
与えられた実対称行列 $R_i = \begin{pmatrix} r_i^{(k,k)} & r_i^{(k,k+1)} \\ r_i^{(k,k+1)} & r_i^{(k+1,k+1)} \end{pmatrix}$ ($0 \le i \le k$) および $R_{k+1} = \bigl(r_{k+1}^{(k+1,k+1)}\bigr)$ から、以下の有限手順（$O(k^2)$ 回の四則演算および高々 $k+1$ 回の平方根計算）により $c_{a,b}(t)$ が一意に復元される。

- **ステップ 1（後退代入）**：各 $(a,b) \in \{(k,k), (k,k+1), (k+1,k+1)\}$ について、$i = d_{a,b}, d_{a,b}-1, \dots, 0$ の降順に
  $$\alpha_i^{(a,b)} := \frac{1}{\mu_{a,b}(i,i)} \left( r_i^{(a,b)} - \sum_{r=i+1}^{d_{a,b}} \mu_{a,b}(i,r)\alpha_r^{(a,b)} \right)$$
  を計算する（$i = d_{a,b}$ のときの空和は $0$ とし、$\mu_{a,b}(i,i) = \sqrt{\binom{n-2i}{a-i}\binom{n-2i}{b-i}} > 0$）。
- **ステップ 2（二項変換）**：各 $(a,b) \in \{(k,k), (k,k+1), (k+1,k+1)\}$ および $t = 0, 1, \dots, d_{a,b}$ について
  $$c_{a,b}(t) := \sum_{r=0}^{t} \binom{t}{r} \alpha_r^{(a,b)}$$
  を計算する。
- **ステップ 3（対称補完）**：各 $t = 0, 1, \dots, k$ について $c_{k+1,k}(t) := c_{k,k+1}(t)$ とおく。

---

### 完全な証明

以下、$[n] := \{1, \dots, n\}$ とし、各整数 $0 \le r \le n$ に対し $\Omega_r := \{S \subseteq [n] : |S| = r\}$、$V_r := \mathbb{R}^{\Omega_r}$ とする。$V_r$ には標準内積 $\langle f, g \rangle = \sum_{S \in \Omega_r} f(S) g(S)$ を入れ、$\Omega = \Omega_k \sqcup \Omega_{k+1}$ に対応して $\mathbb{R}^\Omega = V_k \oplus V_{k+1}$（直交直和）と同一視する。

#### 準備 0：$|S \cap T|$ の取り得る値
$S \in \Omega_a, T \in \Omega_b$ ($a, b \in \{k, k+1\}$) とすると、$|S \cap T| = |S| + |T| - |S \cup T| \ge a + b - n$ および $|S \cap T| \le \min(a,b) = d_{a,b}$ が成り立つ。$n \ge 2k+2 \ge a+b$ より $a+b-n \le 0$ なので $0 \le |S \cap T| \le d_{a,b}$。逆に任意の $t \in \{0, 1, \dots, d_{a,b}\}$ に対し、$S = \{1, \dots, a\}$ および $T = \{1, \dots, t\} \cup \{a+1, \dots, a+b-t\}$ をとると $a+b-t \le 2k+2 \le n$ より $S \in \Omega_a, T \in \Omega_b$ かつ $|S \cap T| = t$ となる。よって $c_{a,b}(t)$ の定義域は $\{0, 1, \dots, d_{a,b}\}$ である。

#### 準備 1：包含作用素とその交換関係
$0 \le r \le a \le n$ に対し、線形写像（行列）$B_{a,r} : V_r \to V_a$ を
$$(B_{a,r})_{S,R} := \begin{cases} 1 & (R \subseteq S), \\ 0 & (R \nsubseteq S) \end{cases} \qquad (S \in \Omega_a,\; R \in \Omega_r)$$
で定める（便宜上、範囲外の添字に対する $B_{a,r}$ は零写像とする）。特に $B_{r,r} = I_{V_r}$ である。また $0 \le r \le n-1$ に対し一段上昇作用素 $U_r := B_{r+1,r} : V_r \to V_{r+1}$ および一段下降作用素 $D_{r+1} := U_r^\top = B_{r+1,r}^\top : V_{r+1} \to V_r$ を定め、$D_0 := 0 : V_0 \to \{0\}$ とする。各 $0 \le i \le n$ に対し部分空間
$$H_i := \ker(D_i) \subseteq V_i$$
を定義する（特に $H_0 = V_0$）。

**補題 1.** 任意の整数 $0 \le j \le m \le n$（ただし $m \ge 1$）に対し、
$$D_m B_{m,j} - B_{m-1,j-1} D_j = (n - j - m + 1) B_{m-1,j}$$
が成り立つ（ここで $B_{m-1,-1} D_0 = 0$、$B_{j-1,j} = 0$ とする）。

*証明.* 両辺の $(S, R)$ 成分（$S \in \Omega_{m-1},\, R \in \Omega_j$）を比較する。
- $j = 0$ のとき $R = \emptyset$ であり、$(D_m B_{m,0})_{S,\emptyset} = |\{X \in \Omega_m : S \subset X\}| = n - (m-1) = (n - m + 1)(B_{m-1,0})_{S,\emptyset}$、第2項は $0$ である。
- $m = j \ge 1$ のとき $B_{j,j} = I_{V_j}$ かつ $B_{j-1,j-1} = I_{V_{j-1}}$ より左辺は $D_j - D_j = 0$、右辺も $B_{j-1,j} = 0$ より $0$ である。
- $1 \le j < m \le n$ のとき、$(D_m B_{m,j})_{S,R} = |\{X \in \Omega_m : S \cup R \subseteq X\}|$、$(B_{m-1,j-1} D_j)_{S,R} = |\{Y \in \Omega_{j-1} : Y \subseteq S \cap R\}|$ である。$|S \cup R| = m - 1 + j - |S \cap R|$ に注意すると：
  1. $|S \cap R| = j$（すなわち $R \subseteq S$）のとき、$X$ は $S$ に $[n]\setminus S$ の1元を加えて $n - m + 1$ 通り、$Y$ は $R$ から1元を除いて $j$ 通り。差は $n - j - m + 1 = (n-j-m+1)(B_{m-1,j})_{S,R}$。
  2. $|S \cap R| = j - 1$ のとき、$|S \cup R| = m$ より $X = S \cup R$ の $1$ 通り、$|S \cap R| = j - 1$ より $Y = S \cap R$ の $1$ 通り。差は $0 = (n-j-m+1)(B_{m-1,j})_{S,R}$。
  3. $|S \cap R| \le j - 2$ のとき、$|S \cup R| \ge m + 1$ より $X$ は存在せず、$|S \cap R| \le j - 2$ より $Y$ も存在しない。差は $0 = (n-j-m+1)(B_{m-1,j})_{S,R}$。
以上ですべての場合に成立する。$\square$

**補題 2.**
(a) $0 \le i \le r \le a \le n$ に対し、$U_{a-1}\cdots U_r = (a-r)! B_{a,r}$（$a=r$ の空積は $I_{V_r}$）および $B_{a,r} B_{r,i} = \binom{a-i}{r-i} B_{a,i}$ が成り立つ。
(b) $0 \le i \le a \le k+1$、$0 \le r \le a$ および $v \in H_i$ に対し、
$$B_{a,r}^\top B_{a,i} v = \begin{cases} \displaystyle \binom{n-i-r}{a-r} B_{r,i} v & (i \le r \le a), \\[8pt] 0 & (0 \le r < i). \end{cases}$$

*証明.*
(a) $(U_{a-1}\cdots U_r)_{S,R}$（$S \in \Omega_a, R \in \Omega_r$）は鎖 $R = X_r \subset X_{r+1} \subset \dots \subset X_a = S$（$|X_m|=m$）の総数に等しい。$R \nsubseteq S$ なら $0$、$R \subseteq S$ なら $S \setminus R$ の $a-r$ 元の順序付けに等しく $(a-r)!$ である。よって $U_{a-1}\cdots U_r = (a-r)! B_{a,r}$。同様に $(B_{a,r} B_{r,i})_{S,R_0}$ は $R_0 \subseteq R \subseteq S$ なる $R \in \Omega_r$ の個数なので、$R_0 \subseteq S$ のとき $\binom{a-i}{r-i}$、そうでないとき $0$ となり $B_{a,r} B_{r,i} = \binom{a-i}{r-i} B_{a,i}$ を得る。

(b) (a) の転置により $D_{r+1}\cdots D_a = (a-r)! B_{a,r}^\top$（$a=r$ のときは $I_{V_a}$）。また $v \in H_i = \ker(D_i)$ と補題 1 より、$i < m \le a$ に対して $D_m B_{m,i} v = (n - i - m + 1) B_{m-1,i} v$ が成り立つ。$m = a, a-1, \dots, s+1$（$i \le s \le a$）の順に適用すると
$$(D_{s+1}\cdots D_a) B_{a,i} v = \left(\prod_{m=s+1}^{a} (n - i - m + 1)\right) B_{s,i} v = \frac{(n-i-s)!}{(n-i-a)!} B_{s,i} v$$
を得る（ここで $n \ge 2k+2 \ge i + a$ より $n - i - s \ge n - i - a \ge 0$ である）。
- $i \le r \le a$ のとき $s = r$ として両辺を $(a-r)!$ で割ると、$B_{a,r}^\top B_{a,i} v = \binom{n-i-r}{a-r} B_{r,i} v$。
- $0 \le r < i$ のとき $s = i$ とし、さらに $D_{r+1}\cdots D_i$ を左から作用させると $D_i B_{i,i} v = D_i v = 0$ より $(D_{r+1}\cdots D_a) B_{a,i} v = 0$、よって $B_{a,r}^\top B_{a,i} v = 0$。$\square$

#### 準備 2：$V_a$ の直交直和分解と次元
**命題 1.** 各 $a \in \{0, 1, \dots, k+1\}$ に対し、部分空間 $W_i^{(a)} := B_{a,i}(H_i)$（$0 \le i \le a$）について次が成り立つ。
1. $V_a = \bigoplus_{i=0}^{a} W_i^{(a)}$（直交直和）。
2. 各 $0 \le i \le a$ に対し、$v, w \in H_i$ なら $\langle B_{a,i} v, B_{a,i} w \rangle = \binom{n-2i}{a-i} \langle v, w \rangle$。特に $B_{a,i}|_{H_i} : H_i \to W_i^{(a)}$ は単射である。
3. $m_a := \dim H_a = \binom{n}{a} - \binom{n}{a-1} \ge 1$（ただし $\binom{n}{-1} := 0$）。

*証明.* まず任意の $0 \le i, j \le a$ と $v \in H_i, w \in H_j$ に対し、$i \le j$ なら補題 2(b) より
$$\langle B_{a,i} v, B_{a,j} w \rangle = \langle v, B_{a,i}^\top B_{a,j} w \rangle = \begin{cases} \displaystyle \binom{n-2i}{a-i}\langle v, w \rangle & (i = j), \\[8pt] 0 & (i < j). \end{cases}$$
対称性から $i > j$ でも $0$ である。また $n \ge 2k+2 \ge 2a$ と $0 \le i \le a$ より $0 \le a - i \le n - 2i$ なので $\binom{n-2i}{a-i} \ge 1 > 0$。よって (2) および部分空間 $W_0^{(a)}, \dots, W_a^{(a)}$ の相互直交性がすべての $a \in \{0, \dots, k+1\}$ で従う。

(1) と (3) を $a$ に関する帰納法で示す。$a = 0$ のときは $V_0 = H_0 = W_0^{(0)}$ であり $m_0 = \dim V_0 = 1 = \binom{n}{0} - 0 \ge 1$。
$1 \le a \le k+1$ とし、$a - 1$ について (1) が成り立つと仮定する。補題 2(a) より $U_{a-1} B_{a-1,i} = (a-i) B_{a,i}$ かつ $a - i \ge 1$ ($0 \le i \le a-1$) だから、
$$U_{a-1}(V_{a-1}) = U_{a-1}\left(\bigoplus_{i=0}^{a-1} B_{a-1,i}(H_i)\right) = \bigoplus_{i=0}^{a-1} B_{a,i}(H_i) = \bigoplus_{i=0}^{a-1} W_i^{(a)}.$$
$D_a = U_{a-1}^\top$ に対して標準的な直交分解 $V_a = \ker(D_a) \oplus (\ker D_a)^\perp = H_a \oplus \operatorname{im}(U_{a-1})$ が成り立ち、$W_a^{(a)} = B_{a,a}(H_a) = H_a$ であるから
$$V_a = W_a^{(a)} \oplus \bigoplus_{i=0}^{a-1} W_i^{(a)} = \bigoplus_{i=0}^{a} W_i^{(a)}$$
（直交直和）を得る。さらに (2) により $\dim W_i^{(a)} = \dim H_i = \dim W_i^{(a-1)}$ ($0 \le i \le a-1$) なので、
$$\dim U_{a-1}(V_{a-1}) = \sum_{i=0}^{a-1} \dim W_i^{(a-1)} = \dim V_{a-1} = \binom{n}{a-1}.$$
よって
$$m_a = \dim H_a = \dim V_a - \dim U_{a-1}(V_{a-1}) = \binom{n}{a} - \binom{n}{a-1} = \binom{n}{a-1}\frac{n - 2a + 1}{a}.$$
$a \le k+1$ および $n \ge 2k+2$ より $n - 2a + 1 \ge 1$ であり、$\binom{n}{a-1} \ge 1$ より $m_a \ge 1$ である。$\square$

#### 準備 3：二項展開と縮約行列への直交相似変換
$a, b \in \{k, k+1\}$ に対し、$M$ の $(\Omega_a, \Omega_b)$-ブロックを $M^{(a,b)}$（$(S,T)$ 成分が $c_{a,b}(|S \cap T|)$）と書く。$c_{b,a}(t) = c_{a,b}(t)$ より $(M^{(b,a)})^\top = M^{(a,b)}$。

**補題 3（二項反転）.** 任意の整数 $d \ge 0$ と実数列 $(c(0),\dots,c(d))$, $(\alpha_0,\dots,\alpha_d)$ に対し、
$$c(t) = \sum_{r=0}^{d} \alpha_r \binom{t}{r} \quad (0 \le t \le d) \iff \alpha_r = \sum_{t=0}^{r} (-1)^{r-t}\binom{r}{t} c(t) \quad (0 \le r \le d)$$
（ここで $0 \le t < r$ のとき $\binom{t}{r} = 0$ とする）。

*証明.* （$\Rightarrow$）右辺に $c(t) = \sum_{s=0}^{t} \alpha_s \binom{t}{s}$ を代入し、$\binom{r}{t}\binom{t}{s} = \binom{r}{s}\binom{r-s}{t-s}$ を用いると
$$\sum_{t=0}^{r}(-1)^{r-t}\binom{r}{t}\sum_{s=0}^{t}\alpha_s\binom{t}{s} = \sum_{s=0}^{r}\alpha_s\binom{r}{s}\sum_{j=0}^{r-s}(-1)^{r-s-j}\binom{r-s}{j} = \sum_{s=0}^{r}\alpha_s\binom{r}{s}\delta_{r,s} = \alpha_r.$$
（$\Leftarrow$）$\sum_{r=0}^{t}\binom{t}{r}\sum_{s=0}^{r}(-1)^{r-s}\binom{r}{s}c(s) = \sum_{s=0}^{t}c(s)\binom{t}{s}\sum_{j=0}^{t-s}(-1)^j\binom{t-s}{j} = c(t)$。$\square$

さて、$0 \le r \le d_{a,b}$ に対し $(B_{a,r} B_{b,r}^\top)_{S,T} = |\{R \in \Omega_r : R \subseteq S \cap T\}| = \binom{|S \cap T|}{r}$ である。よって補題 3 により
$$\alpha_r^{(a,b)} := \sum_{t=0}^{r}(-1)^{r-t}\binom{r}{t}c_{a,b}(t) \qquad (0 \le r \le d_{a,b})$$
と定めれば、
$$M^{(a,b)} = \sum_{r=0}^{d_{a,b}} \alpha_r^{(a,b)} B_{a,r} B_{b,r}^\top$$
が成り立つ。また $c_{k+1,k}(t) = c_{k,k+1}(t)$ より $\alpha_r^{(k+1,k)} = \alpha_r^{(k,k+1)}$ である。

次に、各 $i \in \{0, 1, \dots, k+1\}$ について $H_i$ の正規直交基底 $\{u_{i,1}, \dots, u_{i,m_i}\}$ を1つ固定し、$a \in \{k, k+1\}$、$0 \le i \le a$、$1 \le p \le m_i$ に対し
$$e_{i,p}^{(a)} := \binom{n-2i}{a-i}^{-1/2} B_{a,i} u_{i,p} \in W_i^{(a)}$$
と定める。命題 1(1)(2) より $\{e_{i,p}^{(a)} : 0 \le i \le a,\, 1 \le p \le m_i\}$ は $V_a$ の正規直交基底である。$V_k \oplus V_{k+1}$ において
$$\tilde{e}_{i,p}^{(k)} := \begin{pmatrix} e_{i,p}^{(k)} \\ 0 \end{pmatrix} \;\; (0 \le i \le k,\, 1 \le p \le m_i), \qquad \tilde{e}_{i,p}^{(k+1)} := \begin{pmatrix} 0 \\ e_{i,p}^{(k+1)} \end{pmatrix} \;\; (0 \le i \le k+1,\, 1 \le p \le m_i)$$
とおくと、これらを
$$\tilde{e}_{0,1}^{(k)}, \tilde{e}_{0,1}^{(k+1)}, \dots, \tilde{e}_{k,m_k}^{(k)}, \tilde{e}_{k,m_k}^{(k+1)}, \; \tilde{e}_{k+1,1}^{(k+1)}, \dots, \tilde{e}_{k+1,m_{k+1}}^{(k+1)}$$
の順に並べた列は $\mathbb{R}^\Omega = V_k \oplus V_{k+1}$ の正規直交基底をなす。これらを列ベクトルとする $|\Omega| \times |\Omega|$ 直交行列を $Q$ とおく。

**命題 2.** 上記の直交行列 $Q$ に対し、
$$Q^\top M Q = \left(\bigoplus_{i=0}^{k} (I_{m_i} \otimes R_i)\right) \oplus \bigl(I_{m_{k+1}} \otimes R_{k+1}\bigr)$$
が成り立つ。すなわち、$Q^\top M Q$ は $R_i$ を $m_i$ 個ずつ（$0 \le i \le k$）と $R_{k+1}$ を $m_{k+1}$ 個並べたブロック対角行列である。

*証明.* 任意の $a, b \in \{k, k+1\}$、$0 \le i \le b$、$1 \le p \le m_i$ に対し $M^{(a,b)} e_{i,p}^{(b)}$ を計算する。補題 2(b) と補題 2(a) より、各 $0 \le r \le d_{a,b}$ について：
- $r < i$ ならば $B_{b,r}^\top B_{b,i} u_{i,p} = 0$。
- $r \ge i$（すなわち $i \le r \le d_{a,b}$）ならば
  $$B_{a,r} B_{b,r}^\top B_{b,i} u_{i,p} = \binom{n-i-r}{b-r} B_{a,r} B_{r,i} u_{i,p} = \binom{n-i-r}{b-r}\binom{a-i}{r-i} B_{a,i} u_{i,p}.$$

したがって、$i > a$（すなわち $a = k,\, b = k+1,\, i = k+1$）のときは $r \le d_{a,b} = k < i$ が常に成り立つため $M^{(k,k+1)} e_{k+1,p}^{(k+1)} = 0$ である。

一方 $i \le a$ のときは、$B_{a,i} u_{i,p} = \binom{n-2i}{a-i}^{1/2} e_{i,p}^{(a)}$ を代入して、係数について2乗を比較する。$0 \le i \le r \le a, b \le k+1$ および $n \ge 2k+2 \ge a+i, b+i$ より登場するすべての二項係数・階乗が定義され正であり、
$$\begin{aligned}
\left(\binom{n-2i}{a-i}^{1/2}\binom{n-2i}{b-i}^{-1/2}\binom{a-i}{r-i}\binom{n-i-r}{b-r}\right)^2
&= \frac{(n-2i)!}{(a-i)!(n-i-a)!} \cdot \frac{(b-i)!(n-i-b)!}{(n-2i)!} \\
&\quad \cdot \frac{((a-i)!)^2}{((r-i)!)^2((a-r)!)^2} \cdot \frac{((n-i-r)!)^2}{((b-r)!)^2((n-i-b)!)^2} \\
&= \frac{(a-i)!(n-i-r)!}{(r-i)!((a-r)!)^2(n-i-a)!} \cdot \frac{(b-i)!(n-i-r)!}{(r-i)!((b-r)!)^2(n-i-b)!} \\
&= \binom{a-i}{r-i}\binom{n-i-r}{a-r} \cdot \binom{b-i}{r-i}\binom{n-i-r}{b-r} \\
&= \bigl(\gamma_a(i,r)\gamma_b(i,r)\bigr)^2 = \mu_{a,b}(i,r)^2
\end{aligned}$$
が成り立つ。両辺とも正なので
$$\binom{n-2i}{a-i}^{1/2}\binom{n-2i}{b-i}^{-1/2}\binom{a-i}{r-i}\binom{n-i-r}{b-r} = \mu_{a,b}(i,r)$$
を得る。なお $a = b$ のときは $\mu_{a,a}(i,r) = \gamma_a(i,r)^2 = \binom{a-i}{r-i}\binom{n-i-r}{a-r}$ であり、$(a,b) = (k,k+1)$ のときは $\binom{k-i}{r-i} = \frac{k+1-r}{k+1-i}\binom{k+1-i}{r-i}$ と $\binom{n-i-r}{k+1-r} = \frac{n-k-i}{k+1-r}\binom{n-i-r}{k-r}$ より
$$\mu_{k,k+1}(i,r) = \sqrt{\frac{n-k-i}{k+1-i}}\binom{k+1-i}{r-i}\binom{n-i-r}{k-r}$$
とも表される。以上により、$i \le a$ かつ $i \le b$ のとき
$$M^{(a,b)} e_{i,p}^{(b)} = \left(\sum_{r=i}^{d_{a,b}} \mu_{a,b}(i,r)\alpha_r^{(a,b)}\right) e_{i,p}^{(a)} = r_i^{(a,b)} e_{i,p}^{(a)}$$
を得る。また $\alpha_r^{(k+1,k)} = \alpha_r^{(k,k+1)}$ と $\mu_{k+1,k}(i,r) = \mu_{k,k+1}(i,r)$ より $r_i^{(k+1,k)} = r_i^{(k,k+1)}$ となり、各 $R_i$（$0 \le i \le k$）は実対称行列である。

さらに $i = k+1$ のときは $d_{k+1,k+1} = k+1$ かつ $\gamma_{k+1}(k+1,k+1) = \sqrt{\binom{0}{0}\binom{n-2k-2}{0}} = 1$ より $r_{k+1}^{(k+1,k+1)} = \alpha_{k+1}^{(k+1,k+1)}$ である。

以上より、$0 \le i \le k,\, 1 \le p \le m_i$ に対し
$$M \tilde{e}_{i,p}^{(k)} = r_i^{(k,k)} \tilde{e}_{i,p}^{(k)} + r_i^{(k,k+1)} \tilde{e}_{i,p}^{(k+1)}, \qquad M \tilde{e}_{i,p}^{(k+1)} = r_i^{(k,k+1)} \tilde{e}_{i,p}^{(k)} + r_i^{(k+1,k+1)} \tilde{e}_{i,p}^{(k+1)}$$
となり、$i = k+1,\, 1 \le p \le m_{k+1}$ に対し $M \tilde{e}_{k+1,p}^{(k+1)} = r_{k+1}^{(k+1,k+1)} \tilde{e}_{k+1,p}^{(k+1)}$ となる。したがって $Q^\top M Q$ は主張のブロック対角形をとる。$\square$

---

#### (1) の証明
直交相似不変性および命題 2 より、ブロック対角行列の行列式は各対角ブロックの行列式の積に等しいから、
$$\det(\lambda I_{|\Omega|} - M) = \det(\lambda I_{|\Omega|} - Q^\top M Q) = \bigl(\lambda - r_{k+1}^{(k+1,k+1)}\bigr)^{m_{k+1}} \prod_{i=0}^{k} \det(\lambda I_2 - R_i)^{m_i}$$
を得る。ここで各 $0 \le i \le k$ に対し
$$\det(\lambda I_2 - R_i) = \det \begin{pmatrix} \lambda - r_i^{(k,k)} & -r_i^{(k,k+1)} \\ -r_i^{(k,k+1)} & \lambda - r_i^{(k+1,k+1)} \end{pmatrix} = \lambda^2 - \bigl(r_i^{(k,k)} + r_i^{(k+1,k+1)}\bigr)\lambda + \Bigl(r_i^{(k,k)} r_i^{(k+1,k+1)} - \bigl(r_i^{(k,k+1)}\bigr)^2\Bigr)$$
は実係数の2次多項式であり、$\lambda - r_{k+1}^{(k+1,k+1)}$ は実係数の1次多項式である。各因子の重複度（指数）は命題 1(3) より $m_i = \binom{n}{i} - \binom{n}{i-1} \ge 1$（$0 \le i \le k+1$）である。なお $r_i^{(a,b)}$ を $c_{a,b}(t)$ で直接書けば、$\alpha_r^{(a,b)}$ の定義を代入して順序交換することにより
$$r_i^{(a,b)} = \sum_{r=i}^{d_{a,b}} \mu_{a,b}(i,r) \sum_{t=0}^{r} (-1)^{r-t}\binom{r}{t} c_{a,b}(t) = \sum_{t=0}^{d_{a,b}} \left(\sum_{r=\max(i,t)}^{d_{a,b}} (-1)^{r-t}\binom{r}{t}\mu_{a,b}(i,r)\right) c_{a,b}(t)$$
となる。また、次数の総和が $\sum_{i=0}^{k} 2m_i + m_{k+1} = 2\binom{n}{k} + \bigl(\binom{n}{k+1}-\binom{n}{k}\bigr) = \binom{n}{k}+\binom{n}{k+1} = |\Omega|$ であることも確認できる。$\square$

---

#### (2) の証明
$Q$ は直交行列なので、任意の $x \in \mathbb{R}^\Omega$ に対し $y = Q^\top x$ とおけば $x^\top M x = y^\top (Q^\top M Q) y$ が成り立つ。したがって $M$ が半正定値であることと、命題 2 のブロック対角行列
$$\left(\bigoplus_{i=0}^{k} (I_{m_i} \otimes R_i)\right) \oplus \bigl(I_{m_{k+1}} \otimes R_{k+1}\bigr)$$
が半正定値であることは同値である。ブロック対角行列の二次形式は各対角ブロックの二次形式の和であり、また命題 1(3) によりすべての $i \in \{0, 1, \dots, k+1\}$ で $m_i \ge 1$ だから、各縮約行列 $R_i$ は対角ブロックに少なくとも1回現れる。ゆえに、ブロック対角行列が半正定値であるための必要十分条件は、すべての $0 \le i \le k+1$ について $R_i$ が半正定値であることである。個数は $k + 2 = O(k)$ 個で、各 $R_i$ は高々 $2 \times 2$ の実対称行列である。

さらに、$1 \times 1$ 行列 $R_{k+1} = (r_{k+1}^{(k+1,k+1)})$ が半正定値であることは $r_{k+1}^{(k+1,k+1)} \ge 0$ と同値である。$2 \times 2$ 実対称行列 $R_i = \begin{pmatrix} p & q \\ q & s \end{pmatrix}$ の2つの実固有値を $\lambda_1, \lambda_2$ とすると、$R_i$ が半正定値 $\iff \lambda_1, \lambda_2 \ge 0 \iff \lambda_1 + \lambda_2 \ge 0$ かつ $\lambda_1 \lambda_2 \ge 0 \iff p + s \ge 0$ かつ $ps - q^2 \ge 0$ である。このとき $ps \ge q^2 \ge 0$ と $p + s \ge 0$ より $p \ge 0$ かつ $s \ge 0$ となり、逆に $p \ge 0, s \ge 0, ps - q^2 \ge 0$ なら明らかに $p+s \ge 0, ps - q^2 \ge 0$ が成り立つ。よって $R_i \succeq 0$ は $r_i^{(k,k)} \ge 0,\, r_i^{(k+1,k+1)} \ge 0,\, r_i^{(k,k)}r_i^{(k+1,k+1)} - (r_i^{(k,k+1)})^2 \ge 0$ と同値である。$\square$

---

#### (3) および (4) の証明
任意の実対称行列族 $R_0, \dots, R_k \in \mathrm{Sym}_2(\mathbb{R})$、$R_{k+1} \in \mathrm{Sym}_1(\mathbb{R})$ を指定することは、3つの組 $(a,b) \in \{(k,k), (k,k+1), (k+1,k+1)\}$ それぞれについて実数ベクトル
$$r^{(a,b)} := \bigl(r_0^{(a,b)}, r_1^{(a,b)}, \dots, r_{d_{a,b}}^{(a,b)}\bigr)^\top \in \mathbb{R}^{d_{a,b}+1}$$
を互いに独立に任意に指定することと完全に同値である（$r_i^{(k+1,k)} := r_i^{(k,k+1)}$ が自動的に定まる）。

一方、対称性 $c_{a,b}(t) = c_{b,a}(t)$ を満たす実数値関数族 $\{c_{a,b}(t)\}$ は、同じ3つの組 $(a,b) \in \{(k,k), (k,k+1), (k+1,k+1)\}$ に対するベクトル
$$c^{(a,b)} := \bigl(c_{a,b}(0), c_{a,b}(1), \dots, c_{a,b}(d_{a,b})\bigr)^\top \in \mathbb{R}^{d_{a,b}+1}$$
を独立に定めることと完全に同値であり、補題 3 よりこれは中間係数ベクトル
$$\alpha^{(a,b)} := \bigl(\alpha_0^{(a,b)}, \alpha_1^{(a,b)}, \dots, \alpha_{d_{a,b}}^{(a,b)}\bigr)^\top \in \mathbb{R}^{d_{a,b}+1}$$
との全単射対応を持つ。

命題 2 により、$\{c_{a,b}(t)\}$ から $(R_0, \dots, R_{k+1})$ を与える対応は、各組 $(a,b) \in \{(k,k), (k,k+1), (k+1,k+1)\}$ ごとに
$$r_i^{(a,b)} = \sum_{r=i}^{d_{a,b}} \mu_{a,b}(i,r)\alpha_r^{(a,b)} \qquad (0 \le i \le d_{a,b})$$
と表される。これは $(d_{a,b}+1) \times (d_{a,b}+1)$ の上三角行列 $T^{(a,b)}$（$(i,r)$ 成分が $i \le r$ のとき $\mu_{a,b}(i,r)$、$i > r$ のとき $0$）による線形写像 $r^{(a,b)} = T^{(a,b)} \alpha^{(a,b)}$ である。

ここで対角成分を調べると、任意の $0 \le i \le d_{a,b}$ に対し
$$\mu_{a,b}(i,i) = \gamma_a(i,i)\gamma_b(i,i) = \sqrt{\binom{0}{0}\binom{n-2i}{a-i}} \sqrt{\binom{0}{0}\binom{n-2i}{b-i}} = \sqrt{\binom{n-2i}{a-i}\binom{n-2i}{b-i}}$$
である。$n \ge 2k+2 \ge 2d_{a,b}$ と $0 \le i \le d_{a,b}$ により $0 \le a - i \le n - 2i$ かつ $0 \le b - i \le n - 2i$ が成り立つため、$\binom{n-2i}{a-i} \ge 1$ かつ $\binom{n-2i}{b-i} \ge 1$、ゆえに $\mu_{a,b}(i,i) \ge 1 > 0$ である。

したがって各上三角行列 $T^{(a,b)}$ は $\det T^{(a,b)} = \prod_{i=0}^{d_{a,b}} \mu_{a,b}(i,i) > 0$ を満たす正則な実行列であり、すべての組 $(a,b)$ で独立に $\alpha^{(a,b)} = (T^{(a,b)})^{-1} r^{(a,b)} \in \mathbb{R}^{d_{a,b}+1}$ がただ1つ存在する。補題 3 の全単射対応と $c_{k+1,k}(t) = c_{k,k+1}(t)$ の対称補完と合わせれば、指定された任意の実対称行列族 $(R_0, \dots, R_{k+1})$ に対応する対称な実数値関数族 $\{c_{a,b}(t)\}$ が常にただ一組存在することが証明された（これで (3) が示された）。

続いて、最終解答に示したアルゴリズムの正当性（(4)）を証明する。

1. **有限性と実行可能性**：各 $(a,b) \in \{(k,k), (k,k+1), (k+1,k+1)\}$ について $d_{a,b} \le k+1$ であり、ステップ 1 では $i = d_{a,b}$ から $0$ へ向かう降順のループで既に確定済みの $\alpha_{i+1}^{(a,b)}, \dots, \alpha_{d_{a,b}}^{(a,b)}$ のみを参照し、さらに $\mu_{a,b}(i,i) > 0$ なのでゼロ割は起きない。$\mu_{a,b}(i,r)$ はすべて正の実数なので出力は実数である。ステップ 1 の和の項数は $\sum_{i=0}^{d_{a,b}}(d_{a,b}-i) = O(k^2)$、ステップ 2 の和の項数は $\sum_{t=0}^{d_{a,b}}(t+1) = O(k^2)$、ステップ 3 は $k+1$ 回の代入であり、有限ステップで必ず停止する。

2. **復元性（出力が所与の縮約行列族を実現すること）**：ステップ 3 により出力関数族 $\{c_{a,b}(t)\}$ は対称性 $c_{a,b}(t) = c_{b,a}(t)$ を満たす。ステップ 2 で定義した $c_{a,b}(t) = \sum_{r=0}^{t}\binom{t}{r}\alpha_r^{(a,b)}$ に補題 3 を適用すると、$\{c_{a,b}(t)\}$ から計算される中間係数はステップ 1 の $\alpha_r^{(a,b)}$ に厳密に一致する。またステップ 1 の漸化式を整理すると、すべての $(a,b) \in \{(k,k), (k,k+1), (k+1,k+1)\}$ と $0 \le i \le d_{a,b}$ に対し
   $$\sum_{r=i}^{d_{a,b}} \mu_{a,b}(i,r)\alpha_r^{(a,b)} = \mu_{a,b}(i,i)\alpha_i^{(a,b)} + \sum_{r=i+1}^{d_{a,b}} \mu_{a,b}(i,r)\alpha_r^{(a,b)} = r_i^{(a,b)}$$
   が成り立つ。命題 2 により、出力 $\{c_{a,b}(t)\}$ に対応する縮約行列の $(k,k), (k,k+1), (k+1,k+1)$ 成分は入力の $r_i^{(a,b)}$ と一致し、対称性より $(k+1,k)$ 成分も $r_i^{(k,k+1)}$ と一致するので、出力は所与の縮約行列族 $(R_0, \dots, R_{k+1})$ を厳密に実現する。

3. **一意性**：任意の対称な関数族 $\{\tilde{c}_{a,b}(t)\}$ が同じ縮約行列族 $(R_0, \dots, R_{k+1})$ を与えるとすると、対応する中間係数 $\tilde{\alpha}_r^{(a,b)}$ は各 $(a,b) \in \{(k,k), (k,k+1), (k+1,k+1)\}$ について上三角方程式 $T^{(a,b)} \tilde{\alpha}^{(a,b)} = r^{(a,b)}$ を満たす。$i = d_{a,b}, d_{a,b}-1, \dots, 0$ に関する降順帰納法で $\mu_{a,b}(i,i) > 0$ を用いて $\tilde{\alpha}_i^{(a,b)} = \alpha_i^{(a,b)}$ が従う。よって補題 3 により $\tilde{c}_{a,b}(t) = \sum_{r=0}^{t}\binom{t}{r}\tilde{\alpha}_r^{(a,b)} = c_{a,b}(t)$ がすべての $(a,b) \in \{(k,k),(k,k+1),(k+1,k+1)\}$ と $0 \le t \le d_{a,b}$ で成り立ち、対称性から $\tilde{c}_{k+1,k}(t) = \tilde{c}_{k,k+1}(t) = c_{k,k+1}(t) = c_{k+1,k}(t)$ も成り立つ。

以上より、すべての主張が完全に証明された。$\blacksquare$

---

【出力形式】日本語のMarkdownで、チャット本文に直接出力してください（ファイル生成・Canvas出力は不要）。
