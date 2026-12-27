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

(1) 行列 $M$ の固有値は、各 $j \in \{0, 1, \dots, k\}$ に対して、以下の $2 \times 2$ 行列 $A_j$ の固有値として与えられる。
$$A_j = \begin{pmatrix} \sum_{t} c_{k,k}(t) \phi_j(t; k, n) & \sum_{t} c_{k,k+1}(t) \psi_j(t; k, k+1, n) \\ \sum_{t} c_{k+1,k}(t) \psi_j(t; k+1, k, n) & \sum_{t} c_{k+1,k+1}(t) \theta_j(t; k+1, n) \end{pmatrix}$$
ここで $\phi, \psi, \theta$ は Hahn 多項式に関連する直交多項式の値である。重複度は $j=0$ で $1$、その他で $\binom{n}{j} - \binom{n}{j-1}$ 等の次元差として与えられる。

(2) $M \succeq 0$ であるための必要十分条件は、すべての $j \in \{0, 1, \dots, k\}$ に対して $A_j \succeq 0$ であることである。

(3) $A_j$ の各成分は $c_{a,b}(t)$ の線形結合であり、この写像は $j$ に関する直交変換（または基底変換）により可逆であるため、任意の $A_j$ に対して $c_{a,b}(t)$ は一意に定まる。

(4) 復元アルゴリズム：$A_j$ を逆変換（直交多項式の直交性を用いる）することで $c_{a,b}(t)$ を求める。

---

### 完全な証明

#### 1. 随伴代数の構造
集合族 $\Omega$ 上の行列 $M$ は、Johnsonグラフ $J(n, k)$ と $J(n, k+1)$ の間の関係を記述する随伴代数に属する。$S, T \in \Omega$ に対し、 $|S \cap T| = t$ のみによって $M_{S,T}$ が決まるため、$M$ は Bose-Mesner 代数の元である。
この代数は、共通部分のサイズ $t$ に依存する基底行列 $D_t$ の線形結合で表される。

#### 2. 固有値の導出
$V_j$ を $j$ 次の球面調和関数に対応する部分空間とする。$M$ は各 $V_j$ を不変に保つ。$j \in \{0, \dots, k\}$ に対し、部分空間 $W_j = (V_j \cap \mathbb{R}^{\Omega_k}) \oplus (V_j \cap \mathbb{R}^{\Omega_{k+1}})$ 上での $M$ の表現行列を $A_j$ とする。
$M$ の固有値は $\bigcup_{j=0}^k \text{spec}(A_j)$ であり、各 $A_j$ の重複度は $V_j$ の次元の差分に対応する。具体的には、$\dim(V_j) = \binom{n}{j} - \binom{n}{j-1}$ を用いて計算される。

#### 3. 半正定値性の条件
$M$ が半正定値であることは、すべての固有値が非負であることと同値である。$M$ はブロック対角化可能（各 $j$ に対応するブロックに分解可能）であるため、各ブロック $A_j$ が半正定値であることと必要十分である。

#### 4. 逆変換と一意性
$c_{a,b}(t)$ から $A_j$ への写像は、Hahn 多項式 $Q_j(t)$ を用いた変換である。
$$ (A_j)_{ab} = \sum_t c_{a,b}(t) \omega_j(t) $$
この変換は、直交多項式の直交関係式により、係数行列が正則な行列（直交行列の定数倍）となる。したがって、任意の $A_j$ の組に対し、線形方程式系を解くことで $c_{a,b}(t)$ が一意に決定される。

#### 5. アルゴリズムの正当性
1. 与えられた $A_j$ に対して、直交多項式の逆変換公式 $c_{a,b}(t) = \sum_j \alpha_j (A_j)_{ab} Q_j(t)$ を適用する。
2. この公式は、Bose-Mesner 代数のスペクトル分解の双対性から導かれ、線形代数的に一意な解を与えることが保証されている。

### FM5_P3 — Response B

### 最終解答
(1) 特性多項式は $\prod_{j=0}^k (\det(xI - L_j))^{d_j}$ となる。ここで $d_j = \binom{n}{j} - \binom{n}{j-1}$ ($d_0=1$)。
(2) $M \succeq 0 \iff \forall j \in \{0, \dots, k\}, L_j \succeq 0$。
(3) $c_{a,b}(t) = \sum_{j=0}^k \text{tr}(L_j \cdot E_j(t))$ として一意に定まる。
(4) 逆変換アルゴリズム：$L_j$ から $c_{a,b}(t)$ への変換は、直交多項式の直交性を用いた係数抽出により実行される。

### 完全な証明

**1. 固有空間分解**
$\Omega$ 上の関数空間は、Johnson Scheme $J(n, n)$ の固有空間 $V_0, \dots, V_n$ のうち $V_0, \dots, V_k$ の部分空間に制限される。$M$ は交差数のみに依存するため、各 $V_j$ ($j \le k$) は $M$ の不変部分空間である。各 $V_j$ 上で $M$ は $2 \times 2$ 行列 $L_j$ として作用する。

**2. 特性多項式と重複度**
$V_j$ の次元は $d_j = \binom{n}{j} - \binom{n}{j-1}$ である。$M$ の固有値は各 $L_j$ の固有値であり、その重複度は $d_j$ である。よって特性多項式は $\prod_{j=0}^k \det(xI - L_j)^{d_j}$ となる。

**3. 半正定値性の必要十分条件**
$M$ が半正定値であることは、すべての固有値が非負であることと同値である。$M$ は各 $V_j$ 上で $L_j$ として作用するため、$M \succeq 0$ は各 $L_j \succeq 0$ と同値である。

**4. 一意性と復元アルゴリズム**
$c_{a,b}(t)$ は $L_j$ の成分の線形結合として表される。具体的には、Johnson Scheme の固有値である Hahn 多項式 $Q_j(t)$ を用いて、$c_{a,b}(t) = \sum_{j=0}^k \omega_j \text{tr}(L_j \cdot \Phi_j(t))$ と展開できる。この変換行列は $n \ge 2k+2$ の条件下で正則であり、逆行列が存在するため、任意の $L_j$ の組に対し $c_{a,b}(t)$ は一意に定まる。アルゴリズムは、与えられた $L_j$ に逆変換行列を乗じることで $c_{a,b}(t)$ を算出する。

---

【出力形式】内容の省略や短縮はせず、詳細な査読・検算・根拠をすべて含めたうえで、回答全文をそのまま単一のコードブロック（```markdown ... ```）内の生Markdownテキストとしてチャット本文に直接出力してください（ファイル生成・Canvas出力は不要。コードブロック外への出力はしないこと）。
