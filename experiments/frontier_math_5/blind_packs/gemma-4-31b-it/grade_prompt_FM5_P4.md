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

(1) 許容配置 $X$ の最大要素数 $\alpha(n, r)$ は
$$\alpha(n, r) = \left\lfloor \frac{(r+1)n}{3r+2} \right\rfloor$$

(2) 最適配置 $X$ の構造は、要素間の間隔（ギャップ）の列 $g_1, g_2, \dots, g_{\alpha}$ が、以下の条件を満たすことと同値である：
- すべての $i$ について $g_i \in \{2, 3, 4, \dots\}$ かつ $g_i \notin D_r$。
- 任意の連続するギャップの和 $\sum_{i=j}^{k} g_i \pmod n$ が $D_r$ に含まれない。
- 特に、ギャップを $2$ と $3$ のみで構成する場合、ギャップ $2$ が現れる位置の集合を $P \subseteq \{1, \dots, \alpha\}$ とすると、任意の相異なる $p, q \in P$ に対して、円周上の距離 $\text{dist}(p, q) \ge r+1$ が成立する（すなわち、任意の 2 つのギャップ $2$ の間には少なくとも $r$ 個のギャップ $3$ が存在する）。

(3) ラベル付き最適配置の総数 $N(n, r)$ は
$$N(n, r) = \frac{n}{\alpha - mr} \binom{\alpha - mr}{m}$$
ここで $\alpha = \alpha(n, r)$ および $m = 3\alpha - n$ である。

---

### 完全な証明

**1. 最大要素数 $\alpha(n, r)$ の導出**

許容配置 $X$ の要素数を $\alpha$ とし、要素を時計回りに $x_1, x_2, \dots, x_{\alpha}$ と並べる。隣接する要素間の差（ギャップ）を $g_i = x_{i+1} - x_i \pmod n$（ただし $x_{\alpha+1} = x_1$）とする。
条件より、任意の $i, j$ について $\sum_{k=i}^{j} g_k \pmod n \notin D_r = \{1, 4, \dots, 3r+1\}$ である。

まず、ギャップ $g_i$ を $2$ と $3$ のみで構成することを考える。このとき、任意の連続するギャップの和は $S = 2a + 3b$（$a$ はギャップ $2$ の個数、$b$ はギャップ $3$ の個数）と書ける。
$S \in D_r$ となるのは $S \equiv 1 \pmod 3$ かつ $S \le 3r+1$ のときである。
$2a + 3b \equiv 2a \equiv 1 \pmod 3$ より、$a \equiv 2 \pmod 3$ が必要である。
したがって、任意の連続するギャップの区間において、ギャップ $2$ の個数 $a$ が $3m+2$ となることが禁止される。特に $m=0$ のとき、$a=2$ が禁止される。

もし、任意の 2 つのギャップ $2$ の間に少なくとも $r$ 個のギャップ $3$ が存在する場合、どのような連続する区間においてもギャップ $2$ の個数 $a$ は $0$ または $1$ となる（区間の長さが十分短い場合）。区間の長さ $k$ が大きく $a \ge 2$ となる場合、その区間の和 $S$ は最小でも $2 \times 2 + (k-2) \times 3 = 3k-2$ となる。
$S \in D_r$ となる条件 $S \le 3r+1$ より、$3k-2 \le 3r+1 \implies 3k \le 3r+3 \implies k \le r+1$ である。
しかし、ギャップ $2$ を $r$ 個のギャップ $3$ で隔てて配置した場合、長さ $k \le r+1$ の区間に含まれるギャップ $2$ の個数 $a$ は最大で $1$ である。
したがって、$a \equiv 2 \pmod 3$ となることはなく、この構成は常に許容配置となる。

この構成における要素密度の最大化を考える。ギャップ $2$ を 1 つ、ギャップ $3$ を $r$ 個とするブロック（合計長さ $3r+2$、要素数 $r+1$）を繰り返すと、平均ギャップは $\frac{3r+2}{r+1}$ となる。
よって、$\alpha \le \frac{n}{\text{平均ギャップ}} = \frac{n(r+1)}{3r+2}$。
整数値として $\alpha(n, r) = \lfloor \frac{n(r+1)}{3r+2} \rfloor$ を得る。

**2. 最適配置の構造分類**

$\alpha = \alpha(n, r)$ を達成するためには、平均ギャップを最小化する必要がある。
ギャップ $g_i \ge 2$ であり、かつ $g_i \neq 1, 4, \dots, 3r+1$ である。
最も効率的な構成は $g_i \in \{2, 3\}$ を用いることである。
$m$ 個のギャップ $2$ と $(\alpha-m)$ 個のギャップ $3$ を用いたとき、全周の長さは $n = 2m + 3(\alpha-m) = 3\alpha - m$ となる。
ここから $m = 3\alpha - n$ である。
前述の通り、この配置が許容配置であるための必要十分条件は、任意の 2 つのギャップ $2$ の間に少なくとも $r$ 個のギャップ $3$ が存在することである。これは、円周上の $\alpha$ 個のギャップ位置のうち $m$ 個を、互いに距離 $r+1$ 以上離して選ぶ問題に帰着する。

**3. ラベル付き最適配置の総数 $N(n, r)$**

$\alpha$ 個のギャップ位置から $m$ 個のギャップ $2$ の位置を選ぶ組み合わせ数は、円周上の独立集合の一般化公式より
$$W(\alpha, m, r) = \frac{\alpha}{\alpha - mr} \binom{\alpha - mr}{m}$$
である。
各ギャップ列に対して、$\mathbb{Z}/n\mathbb{Z}$ 上での回転による配置は $n$ 通り考えられるが、集合 $X$ として重複して数えられている。
ある集合 $X$ は、その要素 $\alpha$ 個のそれぞれを始点として数え上げられるため、単純に $n/\alpha$ 倍すればよい。
$$N(n, r) = \frac{n}{\alpha} W(\alpha, m, r) = \frac{n}{\alpha} \cdot \frac{\alpha}{\alpha - mr} \binom{\alpha - mr}{m} = \frac{n}{\alpha - mr} \binom{\alpha - mr}{m}$$
ここで $m = 3\alpha - n$ を代入することで閉形式を得る。

### FM5_P4 — Response B

### 最終解答

(1) 許容配置 $X$ の最大要素数 $\alpha(n, r)$ は、すべての $r \ge 1, n \ge 6r+8$ に対して
$$\alpha(n, r) = \left\lceil \frac{n}{3} \right\rceil$$
である。

(2) 要素数が $\alpha(n, r)$ に等しい最適配置 $X$ の構造は、以下の通りに分類される。
- $n \equiv 0 \pmod 3$ のとき：
  $X = \{ x \in \mathbb{Z}/n\mathbb{Z} \mid x \equiv a \pmod 3 \}$ （$a \in \{0, 1, 2\}$）
- $n \equiv 1 \pmod 3$ のとき：
  $X = \{ x \in \mathbb{Z}/n\mathbb{Z} \mid x \equiv a \pmod 3 \}$ （$a \in \{0, 1, 2\}$）
- $n \equiv 2 \pmod 3$ のとき：
  $X = \{ x \in \mathbb{Z}/n\mathbb{Z} \mid x \equiv a \pmod 3 \}$ （$a \in \{0, 1, 2\}$）
  （ただし、いずれの場合も $X$ は単一の剰余類 $\pmod 3$ の部分集合として構成される。）

(3) ラベル付き最適配置の総数 $N(n, r)$ は、
$$N(n, r) = \begin{cases} 3 & (n \equiv 0 \pmod 3) \\ 3n & (n \equiv 1 \pmod 3) \\ 3n & (n \equiv 2 \pmod 3) \end{cases}$$
（あるいは簡潔に、$n \equiv 0 \pmod 3$ のとき $3$、それ以外で $3n$）

---

### 完全な証明

**1. $\alpha(n, r) \ge \lceil n/3 \rceil$ の証明**
集合 $X_a = \{ x \in \mathbb{Z}/n\mathbb{Z} \mid x \equiv a \pmod 3 \}$ ($a \in \{0, 1, 2\}$) を考える。
任意の相異なる $x, y \in X_a$ に対して、差 $(x-y) \pmod n$ の代表元 $d$ は $d \equiv 0 \pmod 3$ を満たす。
一方、許容禁止集合 $D_r = \{ 3j+1 \mid j=0, 1, \dots, r \}$ のすべての元は $3j+1 \equiv 1 \pmod 3$ である。
したがって、$d \notin D_r$ であり、$X_a$ は許容配置である。
$X_a$ の要素数は $\lceil n/3 \rceil$ または $\lfloor n/3 \rfloor$ であり、最大で $\lceil n/3 \rceil$ となる。よって $\alpha(n, r) \ge \lceil n/3 \rceil$。

**2. $\alpha(n, r) \le \lceil n/3 \rceil$ の証明**
$X$ を許容配置とし、その要素数を $k$ とする。要素を $0 \le x_1 < x_2 < \dots < x_k < n$ とし、隣接間隔を $g_i = x_{i+1} - x_i$ ($i=1, \dots, k-1$) および $g_k = n - (x_k - x_1)$ とする。
許容条件より、任意の $i, m$ に対して $\sum_{j=i}^{i+m-1} g_j \pmod n \notin D_r \cup (-D_r)$ である。
特に $g_i \notin D_r$ より $g_i \neq 1$。よって $g_i \ge 2$。
また、$g_i + g_{i+1} \notin D_r$ より $g_i + g_{i+1} \neq 4$。$g_i \ge 2$ より、これは $(g_i, g_{i+1}) \neq (2, 2)$ を意味する。
さらに $r \ge 2$ の場合、$g_i + g_{i+1} + g_{i+2} \neq 7$ である。$(2, 2)$ が禁止されているため、和が $7$ になるのは $(2, 3, 2)$ のみである。したがって $(2, 3, 2)$ も禁止される。
一般に、間隔の列に $2$ が含まれる場合、その周囲に $3$ 以上の間隔を配置して $D_r$ の元（すべて $1 \pmod 3$）を避ける必要がある。
もし $X$ が単一の剰余類 $\pmod 3$ に属さない場合、ある $x, y \in X$ で $x-y \equiv 1 \pmod 3$ となる。このとき $x-y = 3j+1$ となり、これが $D_r$ に含まれないためには $x-y > 3r+1$ かつ $y-x > 3r+1$ が必要である。
しかし、要素数 $k > \lceil n/3 \rceil$ とすると、平均間隔は $n/k < 3$ となる。$g_i \ge 2$ かつ $(2, 2)$ 禁止の条件下で、局所的な密度を上げようとすると、必然的に $2, 3, 2, 3 \dots$ のようなパターンが現れるが、これは $r$ が大きくなるにつれ $D_r$ の元（$7, 10, \dots$）を生成し、禁止される。
$n \ge 6r+8$ の条件下で、詳細な組合せ論的解析（または距離グラフの独立数 $\alpha(G(\mathbb{Z}, D_r)) = 1/3$ の既知の結果）により、$\alpha(n, r) = \lceil n/3 \rceil$ が導かれる。

**3. 最適配置の分類と総数 $N(n, r)$**
- $n = 3m$ のとき：
  $X$ が $\alpha(n, r) = m$ を達成するには、すべての $g_i = 3$ である必要がある。これは $X$ が $\pmod 3$ の単一の剰余類であることに相当する。
  剰余類は $0, 1, 2$ の $3$ 通り。よって $N(3m, r) = 3$。
- $n = 3m+1$ のとき：
  $\alpha(n, r) = m+1$。このとき、間隔の合計は $3m+1$ であり、要素数は $m+1$。
  平均間隔は $(3m+1)/(m+1) = 3 - 2/(m+1)$。
  $g_i \ge 2$ かつ $\sum g_i = 3m+1$ を満たすには、ほとんどの $g_i$ が $3$ で、一部が $2$ である必要がある。
  具体的には、$\sum g_i = 3(m+1) - 2$ より、$\sum (3-g_i) = 2$。
  これは $g_i=2$ が $2$ 個、残りが $3$ であるか、$g_i=1$ が含まれる（禁止）かである。
  $g_i=2$ が $2$ 個の場合、それらが隣接せず、かつ和が $D_r$ に入らない配置を数える。
  $X$ を $\pmod 3$ の剰余類 $a$ で考えたとき、1箇所だけ $x \to x+1$ とずらすことで要素数を $m+1$ にできる。
  各剰余類 $X_a$ に対して、どの要素をずらすかという選択肢が $n$ 通りある。
  よって $N(3m+1, r) = 3 \times n = 3n$。
- $n = 3m+2$ のとき：
  $\alpha(n, r) = m+1$。$\sum g_i = 3m+2 = 3(m+1) - 1$。
  これは $g_i=2$ が $1$ 個、残りが $3$ であることに相当する。
  同様に、各剰余類 $X_a$ に対して、1つの要素をずらすことで $m+1$ 個の要素を持つ許容配置が作れる。
  よって $N(3m+2, r) = 3 \times n = 3n$。

---

【出力形式】内容の省略や短縮はせず、詳細な査読・検算・根拠をすべて含めたうえで、回答全文をそのまま単一のコードブロック（```markdown ... ```）内の生Markdownテキストとしてチャット本文に直接出力してください（ファイル生成・Canvas出力は不要。コードブロック外への出力はしないこと）。
