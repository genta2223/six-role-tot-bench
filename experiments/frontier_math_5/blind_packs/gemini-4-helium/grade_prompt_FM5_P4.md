# FRONTIER_MATH_5 独立ブラインド採点依頼プロンプト

あなたは厳格な数学論文査読者・独立採点者です。
以下の各問題について、匿名化された2つの候補解答（`Response A` / `Response B`）を、100点満点の採点ルーブリックに従って厳密に採点してください。

## 採点規約（厳守）
- どのモデル・プロンプト・手法が生成したかを推測せず、提出された数学的厳密性・論証の完全性・反例/境界条件/一意性・計算精度のみを評価すること。
- 主要結論を専門定理の無証明引用や数値実験のみで済ませている場合は大幅に減点すること。
- 各問題ごとに、① `Response A` / `Response B` の項目別配点と合計点（100点満点）、② 致命的誤り・論理飛躍・未証明箇所の具体的指摘、③ 勝敗判定（`A Win` / `B Win` / `Tie`）と根拠、を明記すること。
- 最後に全対象問題の比較サマリー表（`Problem | Response A | Response B | Diff (A-B) | Verdict`）を出力すること。

---
## FM5_P4（分野: Combinatorics / Extremal Optimization / 区分: Trap）

### 問題文

整数 r ≥ 1 および n ≥ 6r + 8 とする。円周 ℤ/nℤ の部分集合 X ⊆ ℤ/nℤ が「許容配置」であるとは、任意の相異なる 2 元 x, y ∈ X に対して、差 (x - y) mod n の代表元（1 以上 n - 1 以下の整数）が集合
  D_r = { 1, 4, 7, ..., 3r + 1 } = { 3j + 1 : j = 0, 1, ..., r }
のいずれの元にも一致しないことをいう。
(1) 許容配置 X の最大要素数 α(n, r) をすべての (n, r)（r ≥ 1, n ≥ 6r + 8）に対して厳密に求めよ。
(2) 要素数が α(n, r) に等しい最適配置 X の構造を完全に分類せよ。
(3) 要素数が α(n, r) に等しいラベル付き最適配置 X ⊆ ℤ/nℤ の総数 N(n, r) を閉形式で求め、証明せよ。

### 採点ルーブリック（合計 100 点）

- `upper_bound_and_exact_alpha_n_r_all_mod3_cases`: 35 点
- `lower_bound_constructions_achieving_alpha`: 20 点
- `complete_structural_classification_of_optimal_sets`: 25 点
- `exact_closed_form_count_N_n_r`: 20 点

### 模範解答の検証要点（採点基準）

- Note symmetry of forbidden differences on Z/nZ: d in D_r forbids both d and n-d; also note mod-3 congruence structure of D_r = {1, 4, ..., 3r+1} (all 1 mod 3!).
- Check residue classes of n mod 3 carefully: when 3 | n, taking a full residue class mod 3 gives n/3 elements with all differences 0 mod 3 (never in D_r!), whereas local block/arc bounds must be compared against n/3 and against residue-class constructions when n = 3m+1 or n = 3m+2.
- Rigorous upper bound proof for alpha(n, r) across all residue classes of n mod 3 (using n >= 6r+8 to eliminate wrap-around pathologies).
- Complete structural classification of all maximum independent sets X of size alpha(n, r) for each residue class of n mod 3.
- Exact closed-form labeled count N(n, r) verified for small valid (n, r) without miscounting rotations/symmetries.

### FM5_P4 — Response A

### 最終解答
整数 $r \ge 1$ および $n \ge 6r+8$ に対し、
$$k = \left\lfloor \frac{(r+1)n}{3r+2} \right\rfloor, \qquad m = 3k - n, \qquad d = (r+1)n - (3r+2)k$$
とおく（このとき $m \ge 0,\ 0 \le d \le 3r+1,\ m+d = rn - (3r-1)k \ge 1$ が成り立つ）。

**(1) 最大要素数**
$$\alpha(n, r) = \left\lfloor \frac{(r+1)n}{3r+2} \right\rfloor = k.$$

**(2) 最適配置の完全分類**  
要素数 $k$ の部分集合 $X \subseteq \mathbb{Z}/n\mathbb{Z}$ に対し、その元を時計回りに並べて得られる隣接差（ギャップ）の円周列を $(g_1, \dots, g_k)$（$g_i \ge 1,\ \sum_{i=1}^k g_i = n$）とする。また、ブロック記号を
$$A = (3), \qquad B = (2, \underbrace{3, \dots, 3}_{r}), \qquad C = (2, \underbrace{3, \dots, 3}_{r-1}, 5, \underbrace{3, \dots, 3}_{r-1})$$
と定める。最適配置 $X$ は次の 2 族のいずれかに属する（両族は互いに素である）。

- **第 I 族（すべての $(n, r)$ で存在）**：ギャップ列が $m$ 個の $B$ と $d$ 個の $A$ を任意の順序で円周上に並べたもの（同値に、すべてのギャップが $2$ または $3$ であり、$2$ が $m$ 個・$3$ が $k-m$ 個あって、円周上で任意の相異なる 2 つの $2$ の間に両向きとも少なくとも $r$ 個の $3$ が存在するもの）。
- **第 II 族（$n \equiv -3 \pmod{3r+2}$ のときのみ存在）**：$n = q(3r+2) - 3$（$q \ge 3$）とおくとき、ギャップ列が 1 個の $C$ と $q-2$ 個の $B$ を円周上に並べたもの（回転を除き一意）。

**(3) ラベル付き最適配置の総数**
$$N(n, r) = \begin{cases} \dfrac{n}{m+d}\dbinom{m+d}{m} & \bigl(n \not\equiv -3 \pmod{3r+2}\bigr), \\[10pt] \dfrac{n}{m+d}\dbinom{m+d}{m} + n & \bigl(n \equiv -3 \pmod{3r+2}\bigr). \end{cases}$$

---

### 完全な証明

#### 0. 基本パラメータの評価
$k, m, d$ を最終解答のとおり定める。
- $k$ の定義より $k \le \frac{(r+1)n}{3r+2} < k+1$ なので $d \in \{0, 1, \dots, 3r+1\}$ である。
- $n \ge 6r+8$ より
  $$\frac{(r+1)n}{3r+2} \ge \frac{(r+1)(6r+8)}{3r+2} = \frac{(2r+3)(3r+2) + (r+2)}{3r+2} = 2r + 3 + \frac{r+2}{3r+2} > 2r + 3$$
  となり、$k \ge 2r + 3$ を得る。
- $k > \frac{(r+1)n}{3r+2} - 1$ および $n \ge 6r+8 > 2(3r+2)$ より
  $$m = 3k - n > \frac{3(r+1)n}{3r+2} - n - 3 = \frac{n}{3r+2} - 3 > 2 - 3 = -1$$
  なので、整数性から $m \ge 0$ である。
- 次の恒等式が成り立つ：
  $$m(3r+2) + 3d = (3k-n)(3r+2) + 3\bigl((r+1)n - (3r+2)k\bigr) = n,$$
  $$m(r+1) + d = (3k-n)(r+1) + \bigl((r+1)n - (3r+2)k\bigr) = k,$$
  $$m + d = (3k-n) + (r+1)n - (3r+2)k = rn - (3r-1)k.$$
  もし $m + d = 0$ なら $m = d = 0$ より $k = m(r+1) + d = 0$ となり $k \ge 2r+3$ に矛盾するので、$m + d \ge 1$ である。

また、非空部分集合 $X = \{x_1, \dots, x_k\} \subseteq \mathbb{Z}/n\mathbb{Z}$ を時計回りの順に並べ、各 $i$（添字は $\mathrm{mod}\,k$）に対して $x_{i+1} - x_i$ の $\{1, \dots, n\}$ における代表元を $g_i$（$k \ge 2$ なら $1 \le g_i \le n-1$）とおくと、$\sum_{i=1}^k g_i = n$ である。相異なる任意の 2 元 $x_a, x_b \in X$ に対し、$(x_b - x_a) \bmod n$ の $\{1, \dots, n-1\}$ における代表元は、$x_a$ から $x_b$ へ時計回りにたどるギャップの和 $g_a + g_{a+1} + \dots + g_{b-1}$ に一致する。したがって、
> $X$ が許容配置である $\iff$ 円周列 $(g_1, \dots, g_k)$ の $1$ 個以上 $k-1$ 個以下の連続した項の和（以下「真の連続和」という）がどれも $D_r$ に含まれない。

---

#### 1. 最大要素数 $\alpha(n, r)$ の証明

**上界：$|X| \le k$**  
$X \subseteq \mathbb{Z}/n\mathbb{Z}$ を任意の許容配置とする。各 $i \in \mathbb{Z}/n\mathbb{Z}$ に対し、長さ $3r+2$ の区間（窓）
$$W_i = \{i, i+1, \dots, i+3r+1\} \subseteq \mathbb{Z}/n\mathbb{Z}$$
を考える。$n \ge 6r+8 > 3r+2$ なので $W_i$ の $3r+2$ 個の元は相異なる。

$|X \cap W_i| \le r+1$ を示す。$X \cap W_i = \emptyset$ なら自明。そうでないとき、$Y = \{a \in \{0, \dots, 3r+1\} : i+a \in X\}$ とおき、元 $a_0 \in Y$ を 1 つ選び、
$$Z = \{(a - a_0) \bmod (3r+2) : a \in Y\} \subseteq \{0, 1, \dots, 3r+1\}$$
とおく（代表元は $0$ 以上 $3r+1$ 以下とする）。すると $0 \in Z$ であり、$|Z| = |Y| = |X \cap W_i|$。

ここで $D_r$ の対称性に注意する：任意の $j \in \{0, 1, \dots, r\}$ に対して
$$(3r+2) - (3j+1) = 3(r-j) + 1 \in D_r$$
であるから、$(3r+2) - D_r = D_r$ が成り立つ。

さて、相異なる $u, v \in Z$（$u < v$）に対し、$u, v$ に対応する $Y$ の元を $a, b$ とすれば、$v - u$ は $\mathrm{mod}\,(3r+2)$ で $b - a$ に合同である。$1 \le |b - a| \le 3r+1$ かつ $1 \le v - u \le 3r+1$ なので、$v - u$ は $|b - a|$ または $(3r+2) - |b - a|$ のいずれかに等しい。$X$ は許容配置で $1 \le |b - a| \le 3r+1 < n$ であるから $|b - a| \notin D_r$。さらに $(3r+2) - D_r = D_r$ より $(3r+2) - |b - a| \notin D_r$。ゆえに常に $v - u \notin D_r$ である。

特に $u = 0$ とすると $Z \cap D_r = \emptyset$ なので、
$$Z \setminus \{0\} \subseteq \{0, 1, \dots, 3r+1\} \setminus \bigl(\{0\} \cup D_r\bigr) = \bigsqcup_{j=0}^{r-1} \{3j+2, 3j+3\}.$$
各対 $\{3j+2, 3j+3\}$ の差は $1 \in D_r$ なので、$Z$ は各対から高々 1 元しか含み得ない。したがって
$$|X \cap W_i| = |Z| = 1 + |Z \setminus \{0\}| \le 1 + r = r + 1.$$
すべての $i \in \mathbb{Z}/n\mathbb{Z}$ について足し上げると、$X$ の各元はちょうど $3r+2$ 個の窓に含まれるので
$$(3r+2)|X| = \sum_{i \in \mathbb{Z}/n\mathbb{Z}} |X \cap W_i| \le (r+1)n.$$
$|X|$ は整数なので $|X| \le \left\lfloor \frac{(r+1)n}{3r+2} \right\rfloor = k$ を得る。

**下界（構成可能性）：$\alpha(n, r) \ge k$**  
$m$ 個のブロック $B = (2, 3^r)$ と $d$ 個のブロック $A = (3)$ を任意の順序で円周上に並べてギャップ列を作る。$m \ge 0,\ d \ge 0,\ m+d \ge 1$ であり、総和は $m(3r+2)+3d = n$、項数は $m(r+1)+d = k$ なので、始点を任意に 1 つ選べば要素数 $k$ の部分集合 $X \subseteq \mathbb{Z}/n\mathbb{Z}$ が定まる。

この $X$（第 I 族）が許容配置であることを確かめる。すべてのギャップは $2$ または $3$ であり、各 $2$ の直後に $r$ 個の $3$ が続き、さらに円周上でどの相異なる 2 つの $2$ の間にも両向きとも少なくとも $r$ 個の $3$ が存在する。任意の真の連続和 $S$ が $b$ 個の $2$ と $a$ 個の $3$ からなるとする。もし $S \in D_r$ ならば $S = 2b + 3a \equiv 1 \pmod 3$ より $b \equiv 2 \pmod 3$、特に $b \ge 2$ が必要である。するとこの連続部分に現れる最初の $2$ と 2 番目の $2$ の間には少なくとも $r$ 個の $3$ が含まれるので $a \ge r$。したがって
$$S = 2b + 3a \ge 4 + 3r > 3r + 1 = \max D_r$$
となり矛盾する。よって $X$ は許容配置である。以上より $\alpha(n, r) = k$ が証明された。

---

#### 2. 最適配置の完全分類の証明

**第 I 族・第 II 族の十分性（許容性）**  
第 I 族が要素数 $k$ の許容配置であることはすでに示した。

$n \equiv -3 \pmod{3r+2}$ とする。$3(r+1) = 3r+3 \equiv 1 \pmod{3r+2}$ かつ $0 \le d \le 3r+1$ より、
$$d = 3r+1 \iff (r+1)n \equiv -1 \pmod{3r+2} \iff n \equiv -3 \pmod{3r+2}$$
が成り立つ。このとき $n = q(3r+2) - 3$ と書け、$n \ge 6r+8 > 6r+1 = 2(3r+2)-3$ より $q \ge 3$。1 個の $C = (2, 3^{r-1}, 5, 3^{r-1})$（長さ $6r+1$、項数 $2r$）と $q-2 \ge 1$ 個の $B = (2, 3^r)$（長さ $3r+2$、項数 $r+1$）を円周上に並べると、総和は
$$(6r+1) + (q-2)(3r+2) = q(3r+2) - 3 = n,$$
項数は
$$2r + (q-2)(r+1) = q(r+1) - 2 = \left\lfloor q(r+1) - 1 - \frac{1}{3r+2} \right\rfloor = \left\lfloor \frac{(r+1)n}{3r+2} \right\rfloor = k$$
となる（第 II 族）。任意の真の連続和 $S$ をとる。
- **$S$ がギャップ $5$ を含まない場合**：$S$ は $b$ 個の $2$ と $a$ 個の $3$ の和である。$S \in D_r$ なら $2b+3a \equiv 1 \pmod 3$ より $b \ge 2$。連続部分に現れる最初の 2 つの $2$ の間には $5$ が含まれないためちょうど $r$ 個の $3$ が挟まり、$a \ge r$。よって $S \ge 4 + 3r > 3r+1$ で矛盾。
- **$S$ がギャップ $5$ を含む場合**：$S = 5 + 2b + 3a$（$b$ は $2$ の個数、$a$ は $3$ の個数）と書ける。$S \in D_r$ なら $5 + 2b \equiv 1 \pmod 3 \implies b \equiv 1 \pmod 3$、特に $b \ge 1$。したがってこの連続部分は $5$ と少なくとも 1 つの $2$ を含む。連続部分内で $5$ から最も近い $2$ までたどる間に、$5$ のその側に隣接する $r-1$ 個の $3$ がすべて含まれるので $a \ge r - 1$。よって
  $$S = 5 + 2b + 3a \ge 5 + 2 + 3(r-1) = 3r + 4 > 3r + 1$$
  で矛盾。

ゆえに第 II 族の配置もすべて許容配置である。

**必要性（他に最適配置が存在しないこと）**  
要素数 $k$ の任意の許容配置 $X$ をとり、その円周ギャップ列を $(g_1, \dots, g_k)$ とする。$1 \in D_r$ および $4 \in D_r$ なので、すべての $i$ について $g_i \in \{2, 3\} \cup \mathbb{Z}_{\ge 5}$ である。

各ギャップ $g$ に重み
$$w(g) = (r+1)g - (3r+2)$$
を定める。すると
$$w(2) = -r, \qquad w(3) = 1, \qquad w(g) = 1 + (r+1)(g - 3)$$
であり、総和は
$$\sum_{i=1}^k w(g_i) = (r+1)\sum_{i=1}^k g_i - (3r+2)k = (r+1)n - (3r+2)k = d \le 3r + 1$$
を満たす。ギャップ $2$ の個数を $t$ として場合分けする。

- **場合 1：$t = 0$（すべての $g_i \ge 3$）**  
  もしある $g_j \ge 5$ が存在すれば、$w(g_j) \ge 1 + 2(r+1) = 2r + 3$ かつ他の $k-1$ 個は $w(g_i) \ge 1$ なので、
  $$d \ge (k-1) + (2r+3) = k + 2r + 2 \ge (2r+3) + 2r + 2 = 4r + 5 > 3r + 1$$
  となり矛盾。よってすべての $g_i = 3$ であり、$n = 3k,\ m = 0,\ d = k$。これは $d$ 個の $A = (3)$ からなる第 I 族の配置である。

- **場合 2：$t = 1$（$g_i = 2$ がちょうど 1 個）**  
  残りの $k-1$ 個のギャップは $3$ 以上である。$\Delta = \sum_{g_i \neq 2} (g_i - 3)$ とおくと
  $$d = -r + (k-1) + (r+1)\Delta.$$
  もし $\Delta > 0$ なら、ある $g_j \ge 5$ があるので $\Delta \ge 2$。よって
  $$d \ge -r + (k-1) + 2(r+1) = k + r + 1 \ge (2r+3) + r + 1 = 3r + 4 > 3r + 1$$
  となり矛盾。ゆえに $\Delta = 0$、すなわち残りの $k-1$ 個はすべて $3$ である。このとき $n = 2 + 3(k-1) = 3k - 1$ より $m = 1,\ d = k - r - 1$ であり、$1$ 個の $B = (2, 3^r)$ と $d$ 個の $A = (3)$ を円周上に並べた第 I 族の配置である。

- **場合 3：$t \ge 2$（$g_i = 2$ が 2 個以上）**  
  $2$ である各ギャップを始点とし、次の $2$ の直前までを 1 つの「ラン」として円周列を $t$ 個のラン $R_1, \dots, R_t$ に分割する。各ランは
  $$R_j = (2, h_{j,1}, \dots, h_{j,s_j}) \qquad (h_{j,\ell} \in \{3\} \cup \mathbb{Z}_{\ge 5})$$
  の形をしている。$2 + 2 = 4 \in D_r$ かつ $t \ge 2$ であるから、各ランにおいて $s_j \ge 1$ である。また、各 $j$ について、$R_j$ の後ろに隣接する $R_{j+1}$ は先頭の $2$ の後ろに少なくとも 1 つのギャップ $h_{j+1,1} \ge 3$ を持つため、**$R_j$ 全体と $R_{j+1}$ の先頭の $2$ を合わせた連続部分の総和は高々 $n - 3$ であり、その任意の空でない連続和は真の連続和（すなわち $D_r$ に含まれてはならない和）である**。

  各ラン $R = (2, h_1, \dots, h_s)$ について $\Delta(R) = \sum_{\ell=1}^s (h_\ell - 3) \ge 0$ とおくと、ランの重みは
  $$W(R) = -r + s + (r+1)\Delta(R)$$
  であり、$\sum_{j=1}^t W(R_j) = d \le 3r + 1$ が成り立つ。ここで各ラン $R$ を $\Delta(R)$ の値で分類する。

  1. **$\Delta(R) = 0$（すべての $h_\ell = 3$）**：$R$ と次の $2$ の総和は $2 + 3s + 2 = 3s + 4$ であり、これは真の連続和なので $D_r = \{3j+1 : 0 \le j \le r\}$ に属さない。ゆえに $3s + 4 \ge 3r + 4$、すなわち $s \ge r$。したがって $W(R) = s - r \ge 0$ であり、等号は $s = r$ すなわち $R = B = (2, 3^r)$ のときのみ成立する。
  2. **$\Delta(R) = 2$**：各 $h_\ell - 3 \in \{0, 2, 3, \dots\}$ なので、ただ 1 つの項が $5$ で残りがすべて $3$ である。その $5$ の前に $p$ 個、後ろに $q$ 個の $3$ があるとする（$p, q \ge 0,\ s = p + q + 1$）。
     - $R$ の先頭の $2$ から $5$ までの真の連続和は $2 + 3p + 5 = 3(p+1) + 4$。これが $D_r$ に属さないので $p + 1 \ge r$、すなわち $p \ge r - 1$。
     - $5$ から次のランの先頭の $2$ までの真の連続和は $5 + 3q + 2 = 3(q+1) + 4$。これが $D_r$ に属さないので $q + 1 \ge r$、すなわち $q \ge r - 1$。
     したがって
     $$W(R) = -r + (p + q + 1) + 2(r+1) = r + 3 + p + q \ge r + 3 + 2(r-1) = 3r + 1.$$
     等号は $p = q = r - 1$、すなわち $R = C = (2, 3^{r-1}, 5, 3^{r-1})$ のときのみ成立する。
  3. **$\Delta(R) = 3$**：ただ 1 つの項が $6$ で残りがすべて $3$ である。その $6$ の前に $p$ 個、後ろに $q$ 個の $3$ があるとする（$p, q \ge 0,\ s = p + q + 1$）。$R$ と次のランの先頭の $2$ の総和は $2 + 3p + 6 + 3q + 2 = 3(p+q+2) + 4$ で真の連続和なので、$D_r$ に属さず $p + q + 2 \ge r$、すなわち $p + q \ge r - 2$。よって
     $$W(R) = -r + (p + q + 1) + 3(r+1) = 2r + 4 + p + q \ge 2r + 4 + (r-2) = 3r + 2 > 3r + 1.$$
  4. **$\Delta(R) \ge 4$**：$s \ge 1$ より
     $$W(R) \ge -r + 1 + 4(r+1) = 3r + 5 > 3r + 1.$$

  以上より、すべてのラン $R_j$ について $W(R_j) \ge 0$ である。総和 $\sum_{j=1}^t W(R_j) = d \le 3r + 1$ より、$\Delta(R_j) \ge 3$ のランは存在し得ず、また $\Delta(R_j) = 2$ のランは高々 1 個である。
  - **すべての $R_j$ が $\Delta(R_j) = 0$ の場合**：すべてのギャップが $2$ または $3$ であり、任意のランで $s_j \ge r$ である。したがって $2$ の個数が $m = 3k - n$ であり、各 $2$ とそれに続く $r$ 個の $3$ をまとめて $B = (2, 3^r)$、残りの $3$ をそれぞれ $A = (3)$ とすれば、ギャップ列は $m$ 個の $B$ と $k - m - rm = d$ 個の $A$ からなる第 I 族の配置である。
  - **ちょうど 1 つの $R_j$ が $\Delta(R_j) = 2$ の場合**：そのラン $R_{j_0}$ は $W(R_{j_0}) \ge 3r + 1$ を満たし、他のランは $W(R_j) \ge 0$ であるから、$d = 3r + 1$（すなわち $n \equiv -3 \pmod{3r+2}$）、$W(R_{j_0}) = 3r + 1$（すなわち $R_{j_0} = C$）、かつ他のすべてのランで $W(R_j) = 0$（すなわち $R_j = B$）でなければならない。長さの総和から $B$ の個数は $\frac{n - (6r+1)}{3r+2} = q - 2$ となり、これは第 II 族の配置である。

以上で最適配置の完全分類が完了した。

---

#### 3. ラベル付き最適配置の総数 $N(n, r)$ の証明

第 I 族の配置はすべてのギャップが $\{2, 3\}$ に属し、第 II 族の配置はギャップ $5$ を含むため、両族は互いに素である。

**第 I 族の個数**  
第 I 族の任意の配置 $X$ において、その円周ギャップ列の $m$ 個の $B = (2, 3^r)$ と $d$ 個の $A = (3)$ への分解は一意である。実際、各ギャップ $2$ の直後に $r$ 個の $3$ が続き、それらの区間（長さ $3r+2$）は互いに素であるため、$B$ の始点となり得るのは外向きの時計回りギャップが $2$ である元にちょうど限り、残ったギャップ $3$ はすべて $A$ に属するしかないからである。

ここで、次の集合 $\mathcal{P}$ を二重に数える：
$$\mathcal{P} = \bigl\{(X, x) : X \text{ は第 I 族の配置},\ x \in X \text{ は } A \text{ または } B \text{ の始点}\bigr\}.$$
1. $X$ を先に固定すると、分解の一意性よりブロックの始点 $x$ の選び方はちょうど $m + d$ 通りである。よって
   $$|\mathcal{P}| = (m + d) \cdot |\text{第 I 族}|.$$
2. $x \in \mathbb{Z}/n\mathbb{Z}$ を先に固定すると、$n$ 通りの選び方がある。次に $x$ から時計回りに並ぶ $m + d$ 個のブロックの列 $(T_1, \dots, T_{m+d}) \in \{A, B\}^{m+d}$（$B$ が $m$ 個、$A$ が $d$ 個）を選ぶ方法は $\binom{m+d}{m}$ 通りである。$m(3r+2) + 3d = n$ より、各組 $(x, (T_1, \dots, T_{m+d}))$ は第 I 族の配置 $X$ を一意に定め（$x$ は $T_1$ の始点）、逆に $(X, x) \in \mathcal{P}$ が与えられると一意な分解を $x$ から時計回りに読むことで $(T_1, \dots, T_{m+d})$ が一意に復元される。よって
   $$|\mathcal{P}| = n \binom{m+d}{m}.$$

$m + d \ge 1$ より、以上を等置して
$$|\text{第 I 族}| = \frac{n}{m+d}\binom{m+d}{m}$$
を得る。

**第 II 族の個数（$n \equiv -3 \pmod{3r+2}$ のとき）**  
$n = q(3r+2) - 3$（$q \ge 3$）とする。第 II 族のどの配置 $X$ にもギャップ $5$ がちょうど 1 個だけ現れる。このギャップ $5$ の時計回り始点を $x \in \mathbb{Z}/n\mathbb{Z}$ とすると、$x$ から時計回りのギャップ列は
$$(5, \underbrace{3, \dots, 3}_{r-1}, \underbrace{B, \dots, B}_{q-2}, 2, \underbrace{3, \dots, 3}_{r-1})$$
と完全に固定されるため、$x$ の選択（$n$ 通り）から $X$ が一意に定まり、逆に $X$ から唯一のギャップ $5$ の始点として $x$ が一意に復元される。したがって、第 II 族と $\mathbb{Z}/n\mathbb{Z}$ は一対一に対応し、
$$|\text{第 II 族}| = n$$
である。

両族は互いに素であるから、これらを合わせて所望の公式
$$N(n, r) = \begin{cases} \dfrac{n}{m+d}\dbinom{m+d}{m} & \bigl(n \not\equiv -3 \pmod{3r+2}\bigr), \\[10pt] \dfrac{n}{m+d}\dbinom{m+d}{m} + n & \bigl(n \equiv -3 \pmod{3r+2}\bigr) \end{cases}$$
を得る。$\square$

### FM5_P4 — Response B

### 最終解答

$n$ を $3r+2$ で割った商と余りにより
$$n = q(3r+2) + b \qquad \bigl(q \in \mathbb{Z}_{\ge 2},\ 0 \le b \le 3r+1\bigr)$$
とおき、さらに $b$ を $3$ で割った商と余りにより
$$b = 3c + t \qquad \bigl(t \in \{0,1,2\},\ c \in \mathbb{Z}_{\ge 0}\bigr)$$
と表す（$n \ge 6r+8 = 2(3r+2)+4$ より、$q \ge 2$ であり、$q=2$ のときは $b \ge 4$ である）。また、
$$s := q - t \ge 0, \qquad \Delta := c + t(r+1) \in \{0,1,\dots,3r+1\}$$
とおく（$s=0$ となるのは $q=2, t=2, 1 \le c \le r-1$、すなわち $3 \mid n$ かつ $6r+9 \le n \le 9r+3$ のときに限る）。

---

#### (1) 最大要素数 $\alpha(n, r)$
すべての $r \ge 1$ および $n \ge 6r+8$ に対して、
$$\alpha(n, r) = \left\lfloor \frac{r+1}{3r+2}\, n \right\rfloor = q(r+1) + c.$$

---

#### (2) 最適配置 $X$ の完全分類
要素数 $k = \alpha(n, r) \ge 2$ の部分集合 $X \subseteq \mathbb{Z}/n\mathbb{Z}$ の元を $\{0,1,\dots,n-1\}$ の代表元で $0 \le x_0 < x_1 < \dots < x_{k-1} < n$ と並べ、$x_k := x_0 + n$ とおいて得られる列 $(g_0, g_1, \dots, g_{k-1})$（ただし $g_i := x_{i+1} - x_i$）を巡回シフトを除いて見たものを $X$ の**巡回ギャップ列**と呼ぶ。また、$3^m$ は $3$ が $m$ 個連続する部分列（$m=0$ のときは空列）を表す。

$X \subseteq \mathbb{Z}/n\mathbb{Z}$ が要素数 $\alpha(n, r)$ の最適配置であるための必要十分条件は、$X$ の巡回ギャップ列が以下のいずれかの型に属することである：

- **型 I**（$s \ge 1$ のとき現れる）：
  ある非負整数の組 $(w_0, w_1, \dots, w_{s-1}) \in \mathbb{Z}_{\ge 0}^s$ で $\sum_{j=0}^{s-1} w_j = \Delta$ を満たすものが存在して、巡回ギャップ列が
  $$\bigl(2,\, 3^{r+w_0},\, 2,\, 3^{r+w_1},\, \dots,\, 2,\, 3^{r+w_{s-1}}\bigr)$$
  の形である。
- **型 II**（$n \equiv 3r-1 \pmod{3r+2}$、すなわち $b = 3r-1$ ($t=2, c=r-1$) のとき現れる）：
  巡回ギャップ列が
  $$\bigl(5,\, 3^{r-1},\, \underbrace{2,\, 3^r,\, \dots,\, 2,\, 3^r}_{q-1\text{ 個}},\, 2,\, 3^{r-1}\bigr)$$
  の形である（$r=1$ のときは $(5, (2,3)^{q-1}, 2)$）。
- **型 III**（$s = 0$、すなわち $3 \mid n$ かつ $6r+9 \le n \le 9r+3$ のとき現れる）：
  巡回ギャップ列が $(3^{n/3})$ である。すなわち、$X$ は $\mathbb{Z}/n\mathbb{Z}$ の $3$ を法とする $3$ つの剰余類 $\{a + 3m \bmod n : 0 \le m < n/3\}$（$a \in \{0,1,2\}$）のいずれか $1$ つである。

---

#### (3) ラベル付き最適配置の総数 $N(n, r)$
上記の $q, b, c, t, s, \Delta$ を用いて、
$$N(n, r) = \begin{cases}
\dfrac{n}{s}\dbinom{\Delta + s - 1}{s - 1} & \bigl(s \ge 1 \text{ かつ } b \neq 3r-1\bigr), \\[10pt]
\dfrac{n}{s}\dbinom{\Delta + s - 1}{s - 1} + n & \bigl(s \ge 1 \text{ かつ } b = 3r-1\bigr), \\[10pt]
3 & \bigl(s = 0 \text{ かつ } b \neq 3r-1\bigr), \\[6pt]
9r + 6 & \bigl(s = 0 \text{ かつ } b = 3r-1\bigr).
\end{cases}$$

（$t \in \{0,1,2\}$ ごとに明示すると次のとおり：
- $b = 3c$ ($0 \le c \le r$): $N(n, r) = \dfrac{n}{q}\dbinom{q+c-1}{q-1}$.
- $b = 3c+1$ ($0 \le c \le r$): $N(n, r) = \dfrac{n}{q-1}\dbinom{q+c+r-1}{q-2}$.
- $b = 3c+2$ ($0 \le c \le r-1$):
  - $q = 2$（$1 \le c \le r-1$）のとき、$c \le r-2$ なら $3$、$c = r-1$（$n = 9r+3$）なら $9r+6$.
  - $q \ge 3$ のとき、$c \le r-2$ なら $\dfrac{n}{q-2}\dbinom{q+c+2r-1}{q-3}$、$c = r-1$ なら $\dfrac{n}{q-2}\dbinom{q+3r-2}{q-3} + n$.）

---

### 完全な証明

#### 1. ギャップ列による言い換えと基本補題

$n \ge 6r+8 > 3r+1$ より $\{0, 2\}$ は許容配置であるから、$\alpha(n, r) \ge 2$ である。以下、$|X| = k \ge 2$ の部分集合 $X \subseteq \mathbb{Z}/n\mathbb{Z}$ を考える。

$X$ の元を $\{0, 1, \dots, n-1\}$ の代表元で $0 \le x_0 < x_1 < \dots < x_{k-1} < n$ と並べ、すべての整数 $i \in \mathbb{Z}$ に対し $x_{i+k} := x_i + n$ として $\mathbb{Z}$ 上の狭義単調増加列に周期的に拡張する。各 $i \in \mathbb{Z}$ に対してギャップを $g_i := x_{i+1} - x_i \ge 1$ と定めると、$g_{i+k} = g_i$ かつ $\sum_{i=0}^{k-1} g_i = n$ が成り立つ。

**補題 1.** $X$ が許容配置であるための必要十分条件は、任意の整数 $i < j$ に対して $x_j - x_i \notin D_r$ が成り立つことである。

*証明.* 任意の相異なる $0 \le a < b < k$ に対して、$(x_b - x_a) \bmod n$ の $\{1,\dots,n-1\}$ における代表元は $x_b - x_a$ であり、$(x_a - x_b) \bmod n$ の代表元は $x_a + n - x_b = x_{a+k} - x_b$ である。よって十分性は明らか。逆に、$i < j$ なる整数に対して、$x_j - x_i \ge n$ ならば $D_r$ の最大元 $3r+1 < n$ より自動的に $x_j - x_i \notin D_r$ であり、$1 \le x_j - x_i \le n-1$ ならば $x_i \bmod n$ と $x_j \bmod n$ は $X$ の相異なる $2$ 元であって $x_j - x_i$ は $(x_j - x_i) \bmod n$ の代表元に一致する。したがって必要性も成り立つ。 $\square$

補題 1 を $j = i+1$ に適用すると、$X$ が許容配置のとき、すべての $i \in \mathbb{Z}$ に対して $g_i \notin D_r$ であり、したがって
$$g_i \equiv 0 \pmod 3 \implies g_i \ge 3, \qquad g_i \equiv 1 \pmod 3 \implies g_i \ge 3r+4, \qquad g_i \equiv 2 \pmod 3 \implies g_i \ge 2$$
が成り立つ。特に、常に $g_i \ge 2$ である。

$g_i \not\equiv 0 \pmod 3$ なる添字 $i$ を**非 $0$ 型**と呼び、$\{0, 1, \dots, k-1\}$ 内の非 $0$ 型添字の総数を $p \ge 0$ とする。$p \ge 1$ のとき、それらを $0 \le i_0 < i_1 < \dots < i_{p-1} < k$ と並べ、すべての $m \in \mathbb{Z}$ に対して $i_{m+p} := i_m + k$ により周期的に拡張する。各 $m \in \{0, 1, \dots, p-1\}$ に対して
$$L_m := x_{i_{m+1}} - x_{i_m} = \sum_{j=i_m}^{i_{m+1}-1} g_j, \qquad k_m := i_{m+1} - i_m \ge 1$$
とおき、$\varepsilon_m \in \{1, 2\}$ を $g_{i_m} \equiv \varepsilon_m \pmod 3$ で定める（$p=1$ のときは $L_0 = n$, $k_0 = k$, $i_1 = i_0+k$, $g_{i_1} = g_{i_0}$）。このとき
$$\sum_{m=0}^{p-1} L_m = n, \qquad \sum_{m=0}^{p-1} k_m = k$$
であり、$j \in \{i_m+1, \dots, i_{m+1}-1\}$ に対する $g_j$ はすべて $3$ の倍数かつ $3$ 以上であるから、
$$u_m := \frac{1}{3} \sum_{j=i_m+1}^{i_{m+1}-1} (g_j - 3) \in \mathbb{Z}_{\ge 0}$$
とおくと、
$$L_m - g_{i_m} = 3(k_m - 1) + 3u_m, \qquad \text{すなわち} \qquad 3k_m - L_m = 3 - g_{i_m} - 3u_m \tag{1}$$
が成り立つ。

**補題 2.** $X$ が許容配置かつ $p \ge 1$ のとき、すべての $m \in \{0, 1, \dots, p-1\}$ に対して
$$L_m + g_{i_{m+1}} \ge 3r + 4$$
が成り立つ。さらに $\varepsilon_m = 1$ または $\varepsilon_{m+1} = 1$ ならば $L_m + g_{i_{m+1}} \ge 3r + 6$ である。

*証明.* $\varepsilon_m = 1$ のとき $L_m \ge g_{i_m} \ge 3r+4$ かつ $g_{i_{m+1}} \ge 2$ より $L_m + g_{i_{m+1}} \ge 3r+6$。$\varepsilon_{m+1} = 1$ のときも $L_m \ge g_{i_m} \ge 2$ かつ $g_{i_{m+1}} \ge 3r+4$ より $L_m + g_{i_{m+1}} \ge 3r+6$。残る $\varepsilon_m = \varepsilon_{m+1} = 2$ の場合、$L_m \equiv g_{i_m} \equiv 2 \pmod 3$ かつ $g_{i_{m+1}} \equiv 2 \pmod 3$ より
$$x_{i_{m+1}+1} - x_{i_m} = L_m + g_{i_{m+1}} \equiv 1 \pmod 3$$
である。$i_m < i_{m+1}+1$ より補題 1 から $x_{i_{m+1}+1} - x_{i_m} \notin D_r$ なので、$L_m + g_{i_{m+1}} \ge 3r+4$ が成り立つ。 $\square$

---

#### 2. 上界の証明

許容配置 $X$（$|X| = k \ge 2$）に対して、
$$k \le \left\lfloor \frac{r+1}{3r+2}\, n \right\rfloor \tag{2}$$
を示す。

- **$p = 0$ のとき**：すべての $g_i$ が $3$ の倍数かつ $g_i \ge 3$ なので、$n = \sum_{i=0}^{k-1} g_i \ge 3k$、すなわち $k \le \frac{n}{3} < \frac{r+1}{3r+2} n$ となる。$k$ は整数だから (2) が成り立つ。

- **$p \ge 1$ のとき**：(1) および $\sum_{m=0}^{p-1} g_{i_m} = \sum_{m=0}^{p-1} g_{i_{m+1}}$ を用いて、
  $$\begin{aligned}
  3\bigl((r+1)n - (3r+2)k\bigr)
  &= \sum_{m=0}^{p-1} \Bigl(3(r+1)L_m - 3(3r+2)k_m\Bigr) \\
  &= \sum_{m=0}^{p-1} \Bigl(L_m - (3r+2)(3k_m - L_m)\Bigr) \\
  &= \sum_{m=0}^{p-1} \Bigl(3(3r+2)u_m + (3r+2)(g_{i_m}-3) + L_m\Bigr) \\
  &= \sum_{m=0}^{p-1} \Bigl(3(3r+2)u_m + R_m\Bigr)
  \end{aligned} \tag{3}$$
  を得る。ただし
  $$R_m := (3r+1)g_{i_m} + \bigl(L_m + g_{i_{m+1}}\bigr) - 3(3r+2)$$
  とおいた。補題 2 を用いて $R_m$ を評価する：
  - $\varepsilon_m = 2$ のとき：$g_{i_m} \ge 2$ かつ $L_m + g_{i_{m+1}} \ge 3r+4$ より、
    $$R_m \ge 2(3r+1) + (3r+4) - (9r+6) = 0.$$
  - $\varepsilon_m = 1$ のとき：$g_{i_m} \ge 3r+4$ かつ $L_m + g_{i_{m+1}} \ge 3r+6$ より、
    $$R_m \ge (3r+1)(3r+4) + (3r+6) - (9r+6) = 9r^2 + 9r + 4 > 9r + 6 \qquad (r \ge 1). \tag{4}$$

  よってすべての $m$ で $u_m \ge 0$ かつ $R_m \ge 0$ となるので、(3) より $(r+1)n - (3r+2)k \ge 0$ であり、(2) が従う。

---

#### 3. パラメータ表示と構造の必要性

最終解答と同様に $n = q(3r+2) + b$（$0 \le b \le 3r+1$）、$b = 3c + t$（$t \in \{0,1,2\}$, $c \in \mathbb{Z}_{\ge 0}$）、$s = q - t$, $\Delta = c + t(r+1)$ と定める。

- $n \ge 6r+8 = 2(3r+2) + 4$ より $q \ge 2$ であり、$q = 2$ のときは $b \ge 4$（したがって $c \ge 1$）。
- $t \in \{0,1\}$ なら $0 \le c \le r$、$t = 2$ なら $0 \le c \le r-1$。よって常に $0 \le \Delta \le 3r+1$ であり、$\Delta = 3r+1$ となるのは $t = 2, c = r-1$（すなわち $b = 3r-1$）のときに限る。
- $s \ge 0$ であり、$s = 0$ となるのは $q = 2, t = 2, 1 \le c \le r-1$（すなわち $n = 6r+3c+6$、これは $3 \mid n$ かつ $6r+9 \le n \le 9r+3$ と同値）のときに限る。
- 直接計算により
  $$s(3r+2) + 3\Delta = (q-t)(3r+2) + 3c + 3t(r+1) = q(3r+2) + 3c + t = n \tag{5}$$
  および
  $$(r+1)n = (r+1)\bigl(s(3r+2) + 3\Delta\bigr) = (3r+2)\bigl(s(r+1)+\Delta\bigr) + \Delta$$
  が成り立つ。$0 \le \Delta \le 3r+1$ なので、
  $$\left\lfloor \frac{r+1}{3r+2}\, n \right\rfloor = s(r+1) + \Delta = q(r+1) + c$$
  であり、$k = q(r+1) + c$ のとき
  $$(r+1)n - (3r+2)k = \Delta \in \{0, 1, \dots, 3r+1\} \tag{6}$$
  となる。

以下、$X$ を要素数 $k = q(r+1) + c$ の許容配置とし、その巡回ギャップ列が型 I, II, III のいずれかに限られることを示す。

**ケース A: $p = 0$.**
すべての $g_i$ が $3$ の倍数かつ $g_i \ge 3$ なので、$3 \mid n$ かつ $n \ge 3k$。これと (6) より
$$\frac{n}{3} = (r+1)n - (3r+2)\frac{n}{3} \le (r+1)n - (3r+2)k = \Delta \le 3r+1,$$
ゆえに $n \le 9r+3$。$n \ge 6r+8$ かつ $3 \mid n$ と合わせると $6r+9 \le n \le 9r+3$ かつ $3 \mid n$、すなわち $s = 0$ である。このとき $n = 3(2r+c+2) = 3k$ であるから、すべての $g_i$ は $3$ に等しい。よって $X$ は**型 III** である。

**ケース B: $p \ge 1$.**
(3) と (6) より
$$3\Delta = \sum_{m=0}^{p-1} \bigl(3(3r+2)u_m + R_m\bigr) \le 3(3r+1) = 9r+3.$$
もしある $m$ で $\varepsilon_m = 1$ ならば、(4) より $R_m > 9r+6 > 3\Delta$ となって矛盾する。よってすべての $m \in \{0, \dots, p-1\}$ で $\varepsilon_m = 2$ である。

したがって、各 $m$ に対して非負整数 $v_m, w_m \in \mathbb{Z}_{\ge 0}$ を
$$g_{i_m} = 2 + 3v_m, \qquad L_m + g_{i_{m+1}} = 3r + 4 + 3w_m$$
によって定めることができる（補題 2 より $w_m \ge 0$）。すると $R_m = 3(3r+1)v_m + 3w_m$ であるから、上式を $3$ で割って
$$\Delta = \sum_{m=0}^{p-1} \bigl((3r+2)u_m + (3r+1)v_m + w_m\bigr) \tag{7}$$
を得る。また、$L_m = 3r+4+3w_m - (2+3v_{m+1}) = 3r+2 + 3(w_m - v_{m+1})$ より
$$n = \sum_{m=0}^{p-1} L_m = p(3r+2) + 3\sum_{m=0}^{p-1} (w_m - v_m), \tag{8}$$
および (1) との比較 $3r+2+3(w_m - v_{m+1}) = 3(k_m + u_m + v_m) - 1$ より
$$k_m = r + 1 - u_m - v_m - v_{m+1} + w_m \tag{9}$$
が成り立つ。

$\Delta \le 3r+1$ と (7) から、すべての $m$ で $u_m = 0$ であり、さらに $\sum_{m=0}^{p-1} v_m \le 1$ である（もし $\sum v_m \ge 2$ なら $\Delta \ge 2(3r+1) > 3r+1$ となり矛盾）。

- **サブケース B1: $\sum_{m=0}^{p-1} v_m = 0$（すべての $m$ で $v_m = 0$）.**
  (7) より $\sum_{m=0}^{p-1} w_m = \Delta$ であり、(8) より $n = p(3r+2) + 3\Delta$。これを (5) と比べれば $p = s$（したがって $s \ge 1$ が必要）がわかる。また各 $m$ で $g_{i_m} = 2$, $u_m = 0$, (9) より $k_m = r + 1 + w_m$ となるので、第 $m$ ブロックのギャップ列は $(2, 3^{r+w_m})$ である。よって $X$ は**型 I** である。

- **サブケース B2: $\sum_{m=0}^{p-1} v_m = 1$.**
  唯一の $m_0 \in \{0, \dots, p-1\}$ で $v_{m_0} = 1$、他のすべての $m$ で $v_m = 0$ となる。(7) より $\Delta \ge 3r+1$ であるから、$\Delta = 3r+1$（すなわち $b = 3r-1$）かつすべての $m$ で $w_m = 0$ でなければならない。このとき (8) より
  $$n = p(3r+2) - 3 = (p-1)(3r+2) + (3r-1)$$
  となるので、$p = q + 1$ である。$q \ge 2$ より $p \ge 3$ なので、$m_0$ と $m_0 - 1$（$\bmod p$）は相異なる。よって (9) と $u_m = 0$ から各ブロックのギャップ列は：
  - $m = m_0$: $g_{i_{m_0}} = 5$, $k_{m_0} = r$ なので $(5, 3^{r-1})$、
  - $m \notin \{m_0, m_0-1\}$（ちょうど $p-2 = q-1$ 個）: $g_{i_m} = 2$, $k_m = r+1$ なので $(2, 3^r)$、
  - $m = m_0 - 1$: $g_{i_{m_0-1}} = 2$, $k_{m_0-1} = r$ なので $(2, 3^{r-1})$。

  これらを $m = m_0$ から順に並べれば、$X$ は**型 II** である。

---

#### 4. 十分性と (1), (2) の結論

型 I, II, III のいずれの巡回ギャップ列から定まる $X \subseteq \mathbb{Z}/n\mathbb{Z}$ も、要素数 $q(r+1)+c$ の許容配置であることを確認する（補題 1 を用いる）。

- **型 I（$s \ge 1$）**：
  ギャップの個数は $\sum_{m=0}^{s-1} (1+r+w_m) = s(r+1)+\Delta = q(r+1)+c$、総和は $\sum_{m=0}^{s-1} (2+3(r+w_m)) = s(3r+2)+3\Delta = n$ である。
  任意の整数 $i < j$ に対し、$x_j - x_i = \sum_{\ell=i}^{j-1} g_\ell \equiv 2 \cdot (\text{区間 } [i, j-1] \text{ 内の } 2\text{-ギャップの個数}) \pmod 3$ である。もし $x_j - x_i \in D_r$ ならば $x_j - x_i \equiv 1 \pmod 3$ かつ $x_j - x_i \le 3r+1$ となるので、$[i, j-1]$ は少なくとも $2$ 個の $2$-ギャップ、したがって連続する $2$ 個の非 $0$ 型添字 $i_m, i_{m+1}$ を含む。すると
  $$x_j - x_i \ge x_{i_{m+1}+1} - x_{i_m} = L_m + g_{i_{m+1}} = (3r+2+3w_m) + 2 = 3r+4+3w_m \ge 3r+4 > 3r+1$$
  （$s=1$ のときは $i_{m+1} = i_m + k$ なので $L_0 + g_{i_0} = n + 2 > 3r+1$）となり矛盾する。よって $X$ は許容配置である。

- **型 II（$b = 3r-1$）**：
  ギャップの個数は $r + (q-1)(r+1) + r = q(r+1) + r - 1 = q(r+1) + c$、総和は $(5+3(r-1)) + (q-1)(3r+2) + (2+3(r-1)) = q(3r+2) + 3r - 1 = n$ である。
  非 $0$ 型ギャップ（$5$ および $2$）はすべて $2 \pmod 3$ であるから、もし $x_j - x_i \in D_r$ ならば $[i, j-1]$ は連続する $2$ 個の非 $0$ 型添字 $i_m, i_{m+1}$ を含む。ところが各 $m$ に対して
  $$L_m + g_{i_{m+1}} = \begin{cases}
  (3r+2) + 2 = 3r+4 & (m \equiv m_0 \bmod (q+1)), \\
  (3r-1) + 5 = 3r+4 & (m \equiv m_0 - 1 \bmod (q+1)), \\
  (3r+2) + 2 = 3r+4 & (\text{その他})
  \end{cases}$$
  であるから、$x_j - x_i \ge L_m + g_{i_{m+1}} = 3r+4 > 3r+1$ となり矛盾する。よって $X$ は許容配置である。

- **型 III（$s = 0$）**：
  $n = 3(2r+c+2)$ なのでギャップの個数は $n/3 = 2r+c+2 = q(r+1)+c$、総和は $n$。任意の $i < j$ で $x_j - x_i \equiv 0 \pmod 3$ なので $x_j - x_i \notin D_r$ であり、$X$ は許容配置である。

任意の $r \ge 1, n \ge 6r+8$ において、$s \ge 1$ ならば型 I（例えば $w_0 = \Delta, w_1 = \dots = w_{s-1} = 0$）が存在し、$s = 0$ ならば型 III が存在する。したがって (2) と合わせて
$$\alpha(n, r) = \left\lfloor \frac{r+1}{3r+2}\, n \right\rfloor = q(r+1) + c$$
がすべての $(n, r)$ で成り立ち、小問 (1) および (2) が完全に証明された。

---

#### 5. ラベル付き最適配置の総数 $N(n, r)$ の導出

型 I, II, III の最適配置の集合をそれぞれ $\mathcal{X}_{\mathrm{I}}, \mathcal{X}_{\mathrm{II}}, \mathcal{X}_{\mathrm{III}}$ とする。ギャップ $5$ の有無および非 $0$ 型ギャップの個数により、これら $3$ つの集合は互いに素である。それぞれの要素数を求める。

1. **型 I（$s \ge 1$ のとき）**：
   $W_{s, \Delta} := \{(w_0, \dots, w_{s-1}) \in \mathbb{Z}_{\ge 0}^s : \sum_{m=0}^{s-1} w_m = \Delta\}$ とおき、基点付き配置の集合
   $$\mathcal{M} := \bigl\{(X, x_0) : X \in \mathcal{X}_{\mathrm{I}},\ x_0 \in X,\ x_0 + 2 \in X\bigr\}$$
   の要素数を $2$ 通りに数える。
   - 各 $X \in \mathcal{X}_{\mathrm{I}}$ においてギャップは $2$ または $3$ しか現れず、$2$-ギャップがちょうど $s$ 個存在する。したがって $x_0 \in X$ かつ $x_0 + 2 \in X$ となる元は、ちょうど $s$ 個の $2$-ギャップの始点と一致する。ゆえに
     $$|\mathcal{M}| = s\, |\mathcal{X}_{\mathrm{I}}|.$$
   - 一方、組 $(x_0, (w_0, \dots, w_{s-1})) \in \mathbb{Z}/n\mathbb{Z} \times W_{s, \Delta}$ に対して、$x_0$ を始点として時計回りにギャップ列 $(2, 3^{r+w_0}, \dots, 2, 3^{r+w_{s-1}})$ で定まる集合を $X$ とし、$(X, x_0) \in \mathcal{M}$ を対応させる写像を考える。逆に $(X, x_0) \in \mathcal{M}$ が与えられると、$x_0$ を始点に時計回りに $1$ 周分のギャップを読み取った列は必ず $(2, 3^{r+w_0}, \dots, 2, 3^{r+w_{s-1}})$ の形に一意に表されるため、$(w_0, \dots, w_{s-1}) \in W_{s, \Delta}$ が一意に復元される。よってこの対応は全単射であり、重複組合せの公式から
     $$|\mathcal{M}| = n\, |W_{s, \Delta}| = n \binom{\Delta + s - 1}{s - 1}.$$
   したがって、$s \ge 1$ のとき
   $$|\mathcal{X}_{\mathrm{I}}| = \frac{n}{s} \binom{\Delta + s - 1}{s - 1}.$$

2. **型 II（$b = 3r-1$ のとき）**：
   各 $X \in \mathcal{X}_{\mathrm{II}}$ はちょうど $1$ 個の $5$-ギャップを持つため、その始点 $x_0 \in \mathbb{Z}/n\mathbb{Z}$ が一意に定まる。逆に任意の $x_0 \in \mathbb{Z}/n\mathbb{Z}$ に対し、$x_0$ を $5$-ギャップの始点とし時計回りに巡回ギャップ列 $(5, 3^{r-1}, (2, 3^r)^{q-1}, 2, 3^{r-1})$ を持つ $X \in \mathcal{X}_{\mathrm{II}}$ が一意に定まる。よって $b = 3r-1$ のとき
   $$|\mathcal{X}_{\mathrm{II}}| = n.$$

3. **型 III（$s = 0$ のとき）**：
   $\mathbb{Z}/n\mathbb{Z}$ の $3$ を法とする $3$ つの剰余類は互いに異なる集合なので、$s = 0$ のとき
   $$|\mathcal{X}_{\mathrm{III}}| = 3.$$
   特に $s = 0$ かつ $b = 3r-1$ のとき、$n = 2(3r+2) + (3r-1) = 9r+3$ であるから、$|\mathcal{X}_{\mathrm{II}}| + |\mathcal{X}_{\mathrm{III}}| = (9r+3) + 3 = 9r+6$ となる。

以上をまとめると、小問 (3) の閉形式公式が得られる。 $\blacksquare$

---

【出力形式】日本語のMarkdownで、チャット本文に直接出力してください（ファイル生成・Canvas出力は不要）。
