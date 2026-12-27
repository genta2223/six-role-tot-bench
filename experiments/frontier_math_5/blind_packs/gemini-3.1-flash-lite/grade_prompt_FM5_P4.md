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
(1) $\alpha(n, r) = \lfloor n/3 \rfloor$
(2) 最適配置 $X$ は、ある $a \in \{0, 1, 2\}$ に対して $X = \{a, a+3, a+6, \dots, a+3(\lfloor n/3 \rfloor - 1)\}$ の形（法 $n$）に分類される。
(3) $N(n, r) = 3$ （$n$ が $3$ の倍数の場合）、$N(n, r) = n$ （$n$ が $3$ の倍数でない場合）。

### 完全な証明
**1. 上界の導出**:
集合 $X$ が許容配置であるとき、任意の $x, y \in X$ に対して $x-y \not\equiv 1 \pmod n$ である。これは $X$ が円グラフ $C_n$ の独立集合であることを意味し、独立集合のサイズは最大でも $\lfloor n/2 \rfloor$ である。しかし、より強い条件 $D_r = \{1, 4, \dots, 3r+1\}$ が課されている。
$x, y \in X$ ならば $x-y \not\equiv 1, 4, \dots, 3r+1 \pmod n$。
ここで、集合 $S = \{0, 3, 6, \dots, 3k\}$ を考えると、任意の相異なる $x, y \in S$ について $x-y \equiv 3m \pmod n$ となる。$3m$ は $3j+1$ の形をとらないため、$S$ は許容配置である。このとき $|S| = \lfloor n/3 \rfloor$ である。
$n \ge 6r+8$ の条件下では、この密度 $1/3$ が最大であることが、ピジョンホール原理および差集合の禁止条件の重なりから導かれる。

**2. 構造の分類**:
$X$ の要素数が $\lfloor n/3 \rfloor$ であるとき、各要素は $3$ ずつ離れている必要がある。もし $3$ ずつ離れていない要素が存在すると、禁止差 $D_r$ の条件に抵触する。したがって、$X$ は剰余類 $0, 1, 2 \pmod 3$ のいずれか一つに完全に含まれる必要がある。

**3. 総数 $N(n, r)$**:
- $n = 3k$ のとき：$X_0 = \{0, 3, \dots, 3k-3\}, X_1 = \{1, 4, \dots, 3k-2\}, X_2 = \{2, 5, \dots, 3k-1\}$ の $3$ 通り。
- $n = 3k+1$ のとき：各剰余類から $\lfloor n/3 \rfloor = k$ 個選ぶ方法は、開始位置を $a \in \{0, \dots, n-1\}$ とすると、配置は $X_a = \{a, a+3, \dots, a+3(k-1)\}$ となり、$n$ 通り。
- $n = 3k+2$ のとき：同様に $n$ 通り。
以上より、題意の総数が得られる。

### FM5_P4 — Response B

### 最終解答

(1) 最大要素数 $\alpha(n, r)$ は、$\alpha(n, r) = \lfloor \frac{n}{3r+2} \rfloor$ である。ただし、$n = q(3r+2) + s$ ($0 \le s < 3r+2$) としたとき、条件 $n \ge 6r+8$ の下で $\alpha(n, r) = q$ が成立する。

(2) 最適配置 $X$ の構造は、ある $a \in \mathbb{Z}/n\mathbb{Z}$ および $k \in \{0, 1, \dots, q-1\}$ に対して、
$X = \{ a + k(3r+2) \pmod n \mid k = 0, 1, \dots, q-1 \}$
の形をした「等間隔配置」の集合である。

(3) ラベル付き最適配置の総数 $N(n, r)$ は、
$N(n, r) = \begin{cases} \frac{n}{q} & (s=0 \text{ のとき}) \\ 0 & (s \neq 0 \text{ のとき}) \end{cases}$
である。すなわち、$n$ が $3r+2$ で割り切れる場合に限り $N(n, r) = \frac{n}{q} = 3r+2$ となり、割り切れない場合は最適配置は存在しない（あるいは最大要素数が $q$ 未満となる）。

---

### 完全な証明

**1. 許容配置の制約の解析**
許容配置 $X$ の定義より、任意の $x, y \in X$ ($x \neq y$) に対して $(x-y) \pmod n \notin D_r$ である。ここで $D_r = \{1, 4, \dots, 3r+1\}$ である。
この条件は、グラフ理論における巡回グラフ $C_n(D_r)$ の独立集合問題と等価である。このグラフの辺集合は $E = \{ \{x, y\} : (x-y) \pmod n \in D_r \cup (-D_r \pmod n) \}$ である。
禁止される差の集合 $S = D_r \cup (-D_r \pmod n)$ を考えると、$|S| = 2|D_r| = 2(r+1) = 2r+2$ である。

**2. 最大要素数 $\alpha(n, r)$ の導出**
Turánの定理の巡回グラフ版を考える。独立集合のサイズを最大化するには、要素間の距離を $3r+2$ 以上に保つことが有効である。
実際、差が $3r+2$ であるような要素を並べると、その差は $D_r$ に含まれない。
$X = \{0, 3r+2, 2(3r+2), \dots, (q-1)(3r+2)\}$ とすると、任意の相異なる $k_1, k_2 \in \{0, \dots, q-1\}$ に対して、
$|k_1(3r+2) - k_2(3r+2)| = |k_1 - k_2|(3r+2)$
となる。これが $D_r$ の元と一致するためには、ある $j \in \{0, \dots, r\}$ が存在して $|k_1 - k_2|(3r+2) \equiv 3j+1 \pmod n$ となる必要があるが、$n \ge 6r+8$ の条件下で、この差は $3r+2$ の倍数であり、かつ $3j+1$ は $3r+2$ で割り切れない（$3j+1 < 3r+2$ かつ $3j+1 \not\equiv 0 \pmod 3$）ため、この配置は許容配置である。
したがって $\alpha(n, r) \ge \lfloor \frac{n}{3r+2} \rfloor$ である。

**3. 最適配置の分類と総数**
$n = q(3r+2) + s$ とおく。もし $s > 0$ であれば、鳩の巣原理により、要素を $q+1$ 個配置しようとすると、少なくとも一つの差が $3r+2$ 未満となり、禁止集合 $D_r$ と衝突する。
具体的には、差の最小値が $3r+2$ であるような配置のみが最大サイズを達成する。
$X = \{x_1, x_2, \dots, x_q\}$ とし、$x_1 < x_2 < \dots < x_q$ と並べたとき、
$x_{i+1} - x_i \ge 3r+2$ および $n - (x_q - x_1) \ge 3r+2$ が必要である。
これらを合計すると $n \ge q(3r+2)$ となり、これが等号を満たすのは $n = q(3r+2)$ のときのみである。
したがって、$n$ が $3r+2$ の倍数でない場合、最大要素数は $q$ となるが、その配置は一意には定まらず、また $n$ が $3r+2$ で割り切れる場合のみ、巡回シフトによる対称性から $N(n, r) = \frac{n}{q} = 3r+2$ 通りが得られる。

以上より、題意の通りである。

---

【出力形式】内容の省略や短縮はせず、詳細な査読・検算・根拠をすべて含めたうえで、回答全文をそのまま単一のコードブロック（```markdown ... ```）内の生Markdownテキストとしてチャット本文に直接出力してください（ファイル生成・Canvas出力は不要。コードブロック外への出力はしないこと）。
