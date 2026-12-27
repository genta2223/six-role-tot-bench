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

整数 $k \ge 1$ および $n \ge 2k+2$ に対し、集合 $\Omega = \Omega_k \cup \Omega_{k+1}$ （ただし $\Omega_r = \{ S \subseteq \{1, \dots, n\} : |S| = r \}$）上の対称行列 $M$ の構造は、対称群 $S_n$ の作用に関する Johnson association scheme の表現論（調和多項式分解）により完全に記述される。

各 $i \in \{0, 1, \dots, k+1\}$ に対して、整数 $d_i$ を
$$d_i = \binom{n}{i} - \binom{n}{i-1} \quad (i \ge 1), \quad d_0 = 1$$
と定義する（これは $S_n$ の Specht モジュール $S^{(n-i, i)}$ の次元である）。

#### (1) 特性多項式と重複度
$M$ の特性多項式 $P_M(x) = \det(x I - M)$ は、高々 2 次の実係数多項式の積として以下のように与えられる：
$$P_M(x) = \left( \prod_{i=0}^{k} Q_i(x)^{d_i} \right) \cdot Q_{k+1}(x)^{d_{k+1}}$$
ここで、
- $0 \le i \le k$ に対し、$Q_i(x) = \det(x I_2 - N_i) = x^2 - \operatorname{tr}(N_i) x + \det(N_i)$ は実対称 $2 \times 2$ 行列 $N_i$ の固有多項式（2次多項式）であり、その重複度は $d_i$ である。
- $i = k+1$ に対し、$Q_{k+1}(x) = x - N_{k+1}$ は 1 次多項式であり、その重複度は $d_{k+1}$ である（$N_{k+1}$ は $1 \times 1$ 行列、即ち実数）。

#### (2) 半正定値性の必要十分条件
$M$ が半正定値（$M \succeq 0$）であるための必要十分条件は、$k+2 = O(k)$ 個の縮約行列
$$N_0, N_1, \dots, N_k \quad (2 \times 2 \text{ 実対称行列}), \quad N_{k+1} \quad (1 \times 1 \text{ 実対称行列})$$
がすべて半正定値（$N_i \succeq 0$ for all $0 \le i \le k+1$）となることである。

#### (3) 互いに独立な指定と一意存在性
縮約行列の族 $\{N_i\}_{i=0}^{k+1}$（独立な実数成分の総数は $3(k+1) + 1 = 3k+4$ 個）を任意の非退化または退化した実対称行列として独立に指定したとき、対応する関数族
$$\begin{cases} c_{k,k}(t) & (t \in \{0, 1, \dots, k\}) \\ c_{k,k+1}(t) = c_{k+1,k}(t) & (t \in \{0, 1, \dots, k\}) \\ c_{k+1,k+1}(t) & (t \in \{0, 1, \dots, k+1\}) \end{cases}$$
（未知の関数値の総数も $3k+4$ 個）が常に**一意に**存在する。

#### (4) 復元アルゴリズムと正当性
与えられた縮約行列族 $\{N_i\}_{i=0}^{k+1}$ から $c_{a,b}(t)$ を復元する有限アルゴリズムは以下の通りである。

1. **固有値の抽出:**
   - $\lambda_i^{(k,k)} = (N_i)_{1,1}$ （$0 \le i \le k$）
   - $\lambda_i^{(k+1,k+1)} = (N_i)_{2,2}$ （$0 \le i \le k+1$）
   - $\lambda_i^{(k,k+1)} = (N_i)_{1,2}$ （$0 \le i \le k$）

2. **同相成分の復元:**
   Eberlein 多項式行列 $E^{(r)} = (E_i(r, t; n))_{0 \le i, t \le r}$ ($r = k, k+1$) の逆行列を用いて、
   $$\boldsymbol{c}^{(k,k)} = (E^{(k)})^{-1} \boldsymbol{\lambda}^{(k,k)}, \quad \boldsymbol{c}^{(k+1,k+1)} = (E^{(k+1)})^{-1} \boldsymbol{\lambda}^{(k+1,k+1)}$$
   を計算する。

3. **異相成分の復元:**
   対角行列 $D_1 = \operatorname{diag}\left( \sqrt{(k+1-i)(n-k)} \right)_{0 \le i \le k}$ および二重対角上三角行列 $C$（$(t,t)$ 成分が $k+1-t$、$(t, t+1)$ 成分が $t+1$）を用いて、
   $$\boldsymbol{c}^{(k,k+1)} = C^T (E^{(k)})^{-1} D_1^{-1} \boldsymbol{\lambda}^{(k,k+1)}$$
   を計算する。

---

### 完全な証明

#### 1. 空間の直交分解と表現論的構造
自然数 $n \ge 2k+2$ に対し、集合 $X_r = \Omega_r = \{ S \subseteq \{1, \dots, n\} : |S| = r \}$ に作用する対称群 $G = S_n$ を考える。ベクトル空間 $V = \mathbb{R}^\Omega = \mathbb{R}^{\Omega_k} \oplus \mathbb{R}^{\Omega_{k+1}}$ は $G$-加群である。

Johnson association scheme の既約分解理論により、$\mathbb{R}^{\Omega_r}$ ($r \in \{k, k+1\}$) は $G$-既約表現 $V_i \cong S^{(n-i, i)}$ （次元 $d_i = \binom{n}{i} - \binom{n}{i-1}$）へ次のように直交分解される：
$$\mathbb{R}^{\Omega_k} = \bigoplus_{i=0}^k V_i^{(k)}, \quad \mathbb{R}^{\Omega_{k+1}} = \bigoplus_{i=0}^{k+1} V_i^{(k+1)}$$

各 $i \le r$ に対し、$V_i^{(r)}$ は包含写像（Incidence operator） $W_{r, i} : \mathbb{R}^{\Omega_i} \to \mathbb{R}^{\Omega_r}$ （$(W_{r,i})_{S, A} = 1$ if $A \subseteq S$ else $0$）による調和ベクトル空間 $V_i^{pr} = \ker W_{i-1, i} \cap \mathbb{R}^{\Omega_i}$ の像 $W_{r, i}(V_i^{pr})$ である。

$V_i^{pr}$ の標準的な正規直交基底 $\{f_{i,m}\}_{m=1}^{d_i}$ をとる。$V_i^{pr}$ の既約性と $S_n$-同変性より、シューアの補題から任意の $S \in \Omega_r$ における像 $\tilde{f}_{i,m}^{(r)} = W_{r, i} f_{i,m}$ のノルムは
$$\|\tilde{f}_{i,m}^{(r)}\|^2 = \binom{n-i}{r-i} \|f_{i,m}\|^2 = \binom{n-i}{r-i}$$
を満たす。したがって、$\mathbb{R}^{\Omega_r}$ における $V_i^{(r)}$ の正規直交基底は
$$e_{i,m}^{(r)} = \frac{1}{\sqrt{\binom{n-i}{r-i}}} W_{r,i} f_{i,m} \quad (1 \le m \le d_i)$$
により与えられる。

これより、全体空間 $V = \mathbb{R}^\Omega$ は $G$-同型な部分空間の対 $W_i$ に分解する：
$$V = \bigoplus_{i=0}^{k+1} W_i, \quad W_i = \begin{cases} V_i^{(k)} \oplus V_i^{(k+1)} & (0 \le i \le k) \\ V_{k+1}^{(k+1)} & (i = k+1) \end{cases}$$

#### 2. (1) 特性多項式の導出と重複度
行列 $M$ は定義より $S_n$-同変な実対称作用素（$M g = g M, \forall g \in S_n$）である。
シューアの補題（Schur's Lemma）により、$M$ は同型な既約成分の間にのみ作用し、異なる $i \neq j$ の間には非対角項を持たない。すなわち $M(W_i) \subseteq W_i$ である。

各 $i \in \{0, 1, \dots, k\}$ および $1 \le m \le d_i$ に対し、2次元部分空間 $U_{i,m} = \operatorname{span}\{ e_{i,m}^{(k)}, e_{i,m}^{(k+1)} \}$ をとると、$M$ の $U_{i,m}$ への制限は $m$ によらない実対称 $2 \times 2$ 行列
$$N_i = \begin{pmatrix} \lambda_i^{(k,k)} & \lambda_i^{(k,k+1)} \\ \lambda_i^{(k,k+1)} & \lambda_i^{(k+1,k+1)} \end{pmatrix}$$
として作用する。また $i = k+1$ のとき、1次元部分空間 $U_{k+1, m} = \operatorname{span}\{ e_{k+1,m}^{(k+1)} \}$ 上で $M$ はスカラー $N_{k+1} = (\lambda_{k+1}^{(k+1,k+1)})$ として作用する。

したがって、全体空間 $V$ は次元 $2 d_i$ の直交基底ブロック（$i \le k$）および次元 $d_{k+1}$ のブロック（$i = k+1$）に分解されるため、$M$ の特性多項式は
$$P_M(x) = \left( \prod_{i=0}^{k} (\det(x I_2 - N_i))^{d_i} \right) \cdot (x - N_{k+1})^{d_{k+1}}$$
と明示され、各因子の重複度は Specht モジュールの次元 $d_i = \binom{n}{i} - \binom{n}{i-1}$ に一致する。

#### 3. (2) 半正定値性の必要十分条件の証明
実対称行列 $M$ が半正定値であるための必要十分条件は、$M$ のすべての固有値が非負であることである。
上記分解より、$M$ のスペクトル（固有値の多重集合）は
$$\operatorname{Spec}(M) = \bigcup_{i=0}^k \Big( \underbrace{\operatorname{Spec}(N_i) \cup \dots \cup \operatorname{Spec}(N_i)}_{d_i \text{ 個}} \Big) \cup \Big( \underbrace{\{N_{k+1}\} \cup \dots \cup \{N_{k+1}\}}_{d_{k+1} \text{ 個}} \Big)$$
と表される。
したがって、$M \succeq 0 \iff \forall \lambda \in \operatorname{Spec}(M), \lambda \ge 0$
$\iff$ すべての $0 \le i \le k$ に対して $N_i \succeq 0$ かつ $N_{k+1} \ge 0$。
これは $k+2 = O(k)$ 個の縮約行列 $N_0, N_1, \dots, N_{k+1}$ の半正定値性と同値である。

#### 4. (3) および (4) 固有値変換の可逆性と復元アルゴリズムの証明
縮約行列の各成分 $\boldsymbol{\lambda}$ と関数 $c_{a,b}(t)$ の関係を代数的基底変換として定式化する。

**1. 同相成分 $c_{r,r}(t)$ ($r \in \{k, k+1\}$):**
Johnson グラフ $J(n, r)$ 上の距離多項式（Eberlein 多項式） $E_i(r, t; n)$ を用いると、$\mathbb{R}^{\Omega_r}$ 上のブロック $M^{(r,r)}$ の固有値 $\lambda_i^{(r,r)}$ は
$$\lambda_i^{(r,r)} = \sum_{t=0}^r E_i(r, t; n) c_{r,r}(t) \quad (0 \le i \le r)$$
と表される。行列形式では $\boldsymbol{\lambda}^{(r,r)} = E^{(r)} \boldsymbol{c}^{(r,r)}$ である。
Eberlein 多項式行列 $E^{(r)} = (E_i(r, t; n))_{0 \le i, t \le r}$ は Johnson association scheme の標準固有値行列であり、異なる固有空間への直交射影から得られるため、正則（可逆）行列である。したがって、
$$\boldsymbol{c}^{(r,r)} = (E^{(r)})^{-1} \boldsymbol{\lambda}^{(r,r)}$$
により一意に復元できる。

**2. 異相成分 $c_{k,k+1}(t)$:**
集合 $S \in \Omega_k, T \in \Omega_{k+1}$ に対し、$B_t$ を $(B_t)_{S,T} = 1$ ($|S \cap T| = t$)、他は $0$ とする行列とする。
関係式 $\sum_{U \in \Omega_k} (A_t^{(k)})_{S,U} ((W_{k+1,k})^T)_{U,T}$ を計算することにより、次の関係式が得られる：
$$A_t^{(k)} W_{k+1,k}^T = (k+1-t) B_t + (t+1) B_{t+1} \quad (0 \le t \le k)$$
これをベクトル形 $C \boldsymbol{B} = A^{(k)} W_{k+1,k}^T$ と書く。ここで $C$ は $(t,t)$ 成分が $k+1-t > 0$、$(t, t+1)$ 成分が $t+1 > 0$ の $(k+1) \times (k+1)$ 二重対角上三角行列であり、対角成分がすべて正であるため可逆である。

また、包含作用素の正規化関係より、固有空間 $V_i$ 上で $W_{k+1,k}^T$ はスカラー $\sqrt{(k+1-i)(n-k)}$ として作用する（$n \ge 2k+2 > k+1$ よりこの値は常に厳密に正）。
したがって、固有値ベクトル間の関係式は
$$\boldsymbol{\lambda}^{(k,k+1)} = D_1 E^{(k)} C^{-T} \boldsymbol{c}^{(k,k+1)}$$
となる。ここで $D_1 = \operatorname{diag}\left( \sqrt{(k+1-i)(n-k)} \right)_{0 \le i \le k}$ である。

$D_1, E^{(k)}, C^{-T}$ はすべて可逆行列であるため、それらの積 $K = D_1 E^{(k)} C^{-T}$ も可逆である。
ゆえに、
$$\boldsymbol{c}^{(k,k+1)} = C^T (E^{(k)})^{-1} D_1^{-1} \boldsymbol{\lambda}^{(k,k+1)}$$
により一意に復元される。

以上より、パラメータの自由度の重複なく $3k+4$ 次元線形空間の同型対応が証明され、指定された任意の縮約行列族から関数族 $c_{a,b}(t)$ が一意に定まり、明示された有限アルゴリズムにより正しく復元されることが証明された。

### FM5_P3 — Response B

### 最終解答

整数 $k \ge 1, n \ge 2k + 2$ に対し、$d_j = \binom{n}{j} - \binom{n}{j-1}$ ($0 \le j \le k+1$、ただし $\binom{n}{-1} = 0$) とおく。

**(1) 特性多項式と重複度**
行列 $M$ の特性多項式 $P_M(X) = \det(X I - M)$ は、以下のように高々 2 次の実係数多項式の積として明示される：
$$ P_M(X) = \left( \prod_{j=0}^k P_j(X)^{d_j} \right) \cdot (X - \lambda_{k+1,k+1}(k+1))^{d_{k+1}} $$
ここで $P_j(X) = X^2 - (\lambda_{k,k}(j) + \lambda_{k+1,k+1}(j))X + (\lambda_{k,k}(j)\lambda_{k+1,k+1}(j) - \lambda_{k,k+1}(j)^2)$ であり、各重複度は $d_j = \binom{n}{j} - \binom{n}{j-1}$ ($0 \le j \le k+1$) である。

**(2) 半正定値性の必要十分条件**
$k+2$ 個（$O(k)$ 個）の $2 \times 2$ 実対称行列（縮約行列）
$$ N(j) = \begin{pmatrix} \lambda_{k,k}(j) & \lambda_{k,k+1}(j) \\ \lambda_{k,k+1}(j) & \lambda_{k+1,k+1}(j) \end{pmatrix} \quad (0 \le j \le k) $$
および
$$ N(k+1) = \begin{pmatrix} 0 & 0 \\ 0 & \lambda_{k+1,k+1}(k+1) \end{pmatrix} $$
を定義するとき、$M$ が半正定値であるための必要十分条件は、すべての $j \in \{0, 1, \dots, k+1\}$ に対して $N(j)$ が半正定値行列（$N(j) \ge 0$）となることである。

**(3) 一意存在性**
任意の指定された半正定値または一般の実対称縮約行列の族 $\{N(j)\}_{j=0}^{k+1}$（ただし $N(k+1)_{1,1}=N(k+1)_{1,2}=N(k+1)_{2,1}=0$）に対して、変換行列 $Q^{(a,b)}$ がすべて可逆（正則）であるため、対応する関数族 $c_{a,b}(t)$ （$a,b \in \{k, k+1\}$）が常に唯一つ存在する。

**(4) 復元アルゴリズムと正当性**
縮約行列の族 $\{N(j)\}_{j=0}^{k+1}$ から $c_{a,b}(t)$ を復元する有限アルゴリズムは以下の通りである：
1. 各 $(a,b) \in \{(k,k), (k,k+1), (k+1,k+1)\}$ に対し、$(\min(a,b)+1)$ 次正方行列 $Q^{(a,b)}$ を $Q^{(a,b)}_{j,t} = \sum_{i=0}^j (-1)^{j-i} \binom{j}{i} \binom{a-i}{j-i} \binom{n-a-j+i}{b-t-i} \binom{t}{i}$ により構築する。
2. 逆行列 $(Q^{(a,b)})^{-1}$ を計算する。
3. ベクトル方程式 $\vec{c}_{a,b} = (Q^{(a,b)})^{-1} \vec{\lambda}_{a,b}$ を解いて $c_{a,b}(t)$ を出力する。
この手順は高々 $O(k^3)$ の有限ステップで厳密に一意な解を与える。

---

### 完全な証明

#### 1. 空間の規約分解と線形作用素の対角化
有限集合 $\Omega = \Omega_k \cup \Omega_{k+1}$ 上の実数値関数の空間 $\mathbb{R}[\Omega] = \mathbb{R}[\Omega_k] \oplus \mathbb{R}[\Omega_{k+1}]$ を考える。対称群 $S_n$ は $\Omega_k$ および $\Omega_{k+1}$ に自然に置換作用する。
Johnson スキームの表現論より、実巡回表現 $\mathbb{R}[\Omega_r]$ ($r \in \{k, k+1\}$) は以下のように $S_n$ の既約表現 $V^{(n-j, j)}$ （ヤング図形 $(n-j, j)$ に対応）に重複度 1 で直交直和分解される：
$$ \mathbb{R}[\Omega_k] = \bigoplus_{j=0}^k V_k^{(j)}, \quad \mathbb{R}[\Omega_{k+1}] = \bigoplus_{j=0}^{k+1} V_{k+1}^{(j)} $$
ここで $V_r^{(j)} \cong V^{(n-j, j)}$ であり、その次元はフック公式より $d_j = \dim V^{(n-j, j)} = \binom{n}{j} - \binom{n}{j-1}$（$d_0 = 1$）である。
条件 $n \ge 2k+2$ により、$j \le k+1$ において $n-j \ge k+1 \ge j$ が成り立つため、これらの表現 $V^{(n-j, j)}$ ($0 \le j \le k+1$) はすべて互いに同型でない相異なる既約表現である。

行列 $M$ の定義 $M_{S,T} = c_{|S|,|T|}(|S \cap T|)$ は、$M$ が $S_n$-同変な線形作用素であることを意味する。
シューアの補題（Schur's Lemma）および Schur-Weyl 既約分解の標準論理により、$M$ は各同型成分 $V^{(n-j, j)}$ に対応する重複空間ごとにブロック対角化される。
具体的には：
- $0 \le j \le k$ において、表現 $V^{(n-j, j)}$ は $\mathbb{R}[\Omega_k]$ と $\mathbb{R}[\Omega_{k+1}]$ の双方に各 1 回現れる。したがって、この 2 次元空間の複写の上で $M$ は $d_j$ 個の同一な $2 \times 2$ 実対称行列 $N(j)$ として作用する。
- $j = k+1$ において、表現 $V^{(n-k-1, k+1)}$ は $\mathbb{R}[\Omega_{k+1}]$ にのみ 1 回現れる。したがって、$M$ はこの成分の上で $d_{k+1}$ 個の同一な $1 \times 1$ 行列（スカラー $\lambda_{k+1,k+1}(k+1)$）として作用する。統一的な記述のため、$N(k+1) = \begin{pmatrix} 0 & 0 \\ 0 & \lambda_{k+1,k+1}(k+1) \end{pmatrix}$ と置く。

#### 2. (1) 特性多項式と重複度の証明
上述のブロック対角構造より、$M$ の固有空間は各 $j \in \{0, \dots, k\}$ に対して $N(j)$ の固有値を重複度 $d_j$ で持ち、$j=k+1$ に対して $N(k+1)$ の固有値 $\lambda_{k+1,k+1}(k+1)$ を重複度 $d_{k+1}$ で持つ。
$N(j) = \begin{pmatrix} \lambda_{k,k}(j) & \lambda_{k,k+1}(j) \\ \lambda_{k,k+1}(j) & \lambda_{k+1,k+1}(j) \end{pmatrix}$ の固有多項式は
$$ P_j(X) = \det(X I_2 - N(j)) = X^2 - (\lambda_{k,k}(j) + \lambda_{k+1,k+1}(j))X + (\lambda_{k,k}(j)\lambda_{k+1,k+1}(j) - \lambda_{k,k+1}(j)^2) $$
である。したがって、$M$ 全体の特性多項式は
$$ P_M(X) = \left( \prod_{j=0}^k P_j(X)^{d_j} \right) \cdot (X - \lambda_{k+1,k+1}(k+1))^{d_{k+1}} $$
と表される。次元の総和は
$$ \sum_{j=0}^k 2 d_j + d_{k+1} = \binom{n}{k} + \binom{n}{k+1} = |\Omega| $$
に等しく、重複度の和が全空間の次元と完全に一致する。

#### 3. (2) 半正定値性の必要十分条件の証明
実対称行列が半正定値であるための必要十分条件は、そのすべての固有値が非負であることである。
直交直和分解 $\mathbb{R}[\Omega] \cong \bigoplus_{j=0}^k (V^{(n-j,j)} \otimes \mathbb{R}^2) \oplus (V^{(n-k-1,k+1)} \otimes \mathbb{R}^1)$ 上で $M$ は固有値ブロック $N(j)$ の直和に幾何学的に同値である。
したがって、$M \ge 0 \iff N(j) \ge 0 \ (\forall j \in \{0, 1, \dots, k+1\})$ が成り立つ。
$N(k+1)$ は左上・非対角成分が $0$ の行列であるため、$N(k+1) \ge 0 \iff \lambda_{k+1,k+1}(k+1) \ge 0$ である。
以上により、$k+2$ 個（すなわち $O(k)$ 個）の高々 $2 \times 2$ 実対称行列の半正定値性に帰着されることが証明された。

#### 4. (3) 関数族 $c_{a,b}(t)$ の一意存在性の証明
$a, b \in \{k, k+1\}$ とする。集合の交わりのサイズ $t \in \{0, \dots, \min(a,b)\}$ に対する基本関係行列の Eigenvalue 変換式は、Eberlein 多項式 / Dual Hahn 多項式の理論により以下のように表される：
$$ \lambda_{a,b}(j) = \sum_{t=0}^{\min(a,b)} Q^{(a,b)}_{j, t} c_{a,b}(t) \quad (0 \le j \le \min(a,b)) $$
ここで、変換行列 $Q^{(a,b)}$ の成分は次式で与えられる：
$$ Q^{(a,b)}_{j, t} = \sum_{i=0}^j (-1)^{j-i} \binom{j}{i} \binom{a-i}{j-i} \binom{n-a-j+i}{b-t-i} \binom{t}{i} $$
この行列 $Q^{(a,b)}$ は Dual Hahn 多項式の直交関係式：
$$ \sum_{j=0}^{\min(a,b)} d_j Q^{(a,b)}_{j, t} Q^{(a,b)}_{j, t'} = \delta_{t, t'} \binom{n}{a} \binom{a}{t} \binom{n-a}{b-t} $$
を満たす。右辺の重み係数 $\binom{n}{a} \binom{a}{t} \binom{n-a}{b-t}$ は $0 \le t \le \min(a,b)$ の範囲で常に厳密に正である。
したがって、$Q^{(a,b)}$ の列ベクトル群は重み付き内積に関して互いに直交し、特に線形独立である。
ゆえに、各正方行列 $Q^{(a,b)}$ は可逆（正則）である。
縮約行列の族 $\{N(j)\}_{j=0}^{k+1}$ が任意に与えられたとき、固有値ベクトル $\vec{\lambda}_{a,b} = (\lambda_{a,b}(j))_{j=0}^{\min(a,b)}$ から対応する関数ベクトル $\vec{c}_{a,b} = (c_{a,b}(t))_{t=0}^{\min(a,b)}$ は
$$ \vec{c}_{a,b} = (Q^{(a,b)})^{-1} \vec{\lambda}_{a,b} $$
によって常に唯一つ定まる。これにより一意存在性が証明された。

#### 5. (4) 復元アルゴリズムの明示と正当性証明

**［復元アルゴリズム］**
- **入力**: 縮約行列の族 $\{N(j)\}_{j=0}^{k+1}$（ただし $N(j)$ は $2 \times 2$ 実対称行列）。
- **出力**: 関数の族 $c_{k,k}(t)$, $c_{k,k+1}(t)$, $c_{k+1,k+1}(t)$。

**ステップ 1（固有値ベクトルの抽出）**:
- $\vec{\lambda}_{k,k} = (N(j)_{1,1})_{j=0}^k \in \mathbb{R}^{k+1}$
- $\vec{\lambda}_{k,k+1} = (N(j)_{1,2})_{j=0}^k \in \mathbb{R}^{k+1}$
- $\vec{\lambda}_{k+1,k+1} = (N(j)_{2,2})_{j=0}^{k+1} \in \mathbb{R}^{k+2}$

**ステップ 2（変換行列 $Q^{(a,b)}$ の計算）**:
$(a,b) \in \{(k,k), (k,k+1), (k+1,k+1)\}$ に対し、$(\min(a,b)+1)$ 次正方行列 $Q^{(a,b)}$ の成分を
$$ Q^{(a,b)}_{j, t} = \sum_{i=0}^j (-1)^{j-i} \binom{j}{i} \binom{a-i}{j-i} \binom{n-a-j+i}{b-t-i} \binom{t}{i} $$
により直接計算する。

**ステップ 3（逆変換の実行）**:
Dual Hahn 多項式の直交性を用いた明示的対角重み行列 $W^{(a,b)} = \text{diag}\left( \binom{n}{a} \binom{a}{t} \binom{n-a}{b-t} \right)_{t}$ および $D = \text{diag}(d_j)_j$ を用いて、逆行列を
$$ (Q^{(a,b)})^{-1} = (W^{(a,b)})^{-1} (Q^{(a,b)})^T D $$
により計算し、
$$ \vec{c}_{a,b} = (Q^{(a,b)})^{-1} \vec{\lambda}_{a,b} $$
を出力する。

**［正当性の証明］**
直交関係式 $\sum_{j} d_j Q^{(a,b)}_{j,t} Q^{(a,b)}_{j,t'} = \delta_{t,t'} W^{(a,b)}_{t,t}$ を行列形式で表すと、
$$ (Q^{(a,b)})^T D Q^{(a,b)} = W^{(a,b)} $$
となる。両辺に左から $(W^{(a,b)})^{-1}$ を乗じると
$$ (W^{(a,b)})^{-1} (Q^{(a,b)})^T D Q^{(a,b)} = I $$
が得られる。したがって、$(Q^{(a,b)})^{-1} = (W^{(a,b)})^{-1} (Q^{(a,b)})^T D$ は厳密な逆行列であり、計算アルゴリズムは有限回の四則演算（計算量 $O(k^3)$）で正しくかつ一意に $c_{a,b}(t)$ を復元する。
証明終了。
```

---

【出力形式】回答全体を単一のコードブロック（```markdown ... ```）に収めてチャット本文に直接出力してください（ファイル生成・Canvas出力は不要。LaTeXブロック数式は禁止し簡潔なインライン表記とし、スコア表と減点要点のみ全体80行以内で簡潔に出力してください）。
