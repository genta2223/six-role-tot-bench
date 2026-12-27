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

(1) $M$ の特性多項式 $P(x)$ は、次のように与えられる：
$$P(x) = (x - \lambda_{k+1}^{(k+1)})^{f_{k+1}} \prod_{j=0}^k \left( x^2 - (\lambda_j^{(k)} + \lambda_j^{(k+1)})x + \lambda_j^{(k)}\lambda_j^{(k+1)} - \mu_j^2 \right)^{f_j}$$
ここで、$f_j = \binom{n}{j} - \binom{n}{j-1}$（ただし $\binom{n}{-1}=0$）であり、$\lambda_j^{(k)}, \lambda_j^{(k+1)}, \mu_j$ は以下で定義される：
- $\lambda_j^{(k)} = \sum_{t=0}^k c_{k,k}(t) E_t(j, n, k)$
- $\lambda_j^{(k+1)} = \sum_{t=0}^{k+1} c_{k+1,k+1}(t) E_t(j, n, k+1)$
- $\mu_j = \sum_{t=0}^k c_{k,k+1}(t) \gamma_{t,j}$
（$E_t$ は Eberlein 多項式、$\gamma_{t,j}$ は $A_t^{(k, k+1)}$ の固有値）

(2) $M$ が半正定値であるための必要十分条件は、以下の $k+2$ 個の縮約行列がすべて半正定値であることである：
- $j = 0, 1, \dots, k$ に対して、 $A_j = \begin{pmatrix} \lambda_j^{(k)} & \mu_j \\ \mu_j & \lambda_j^{(k+1)} \end{pmatrix} \succeq 0$
- $j = k+1$ に対して、 $A_{k+1} = (\lambda_{k+1}^{(k+1)}) \succeq 0$

(3) 縮約行列の族 $\{A_j\}_{j=0}^{k+1}$ を任意に指定したとき、対応する関数族 $c_{a,b}(t)$ は一意に存在する。これは、係数ベクトル $c$ と固有値ベクトル $\lambda, \mu$ を結ぶ線形変換がすべて正則であるためである。

(4) 復元アルゴリズム：
1. $\lambda_j^{(k)}$ ($j=0 \dots k$) から、正則行列 $\mathbf{E}^{(k)}$ の逆行列を用いて $c_{k,k}(t) = \sum_{j=0}^k (\mathbf{E}^{(k)})^{-1}_{tj} \lambda_j^{(k)}$ を計算する。
2. $\lambda_j^{(k+1)}$ ($j=0 \dots k+1$) から、正則行列 $\mathbf{E}^{(k+1)}$ の逆行列を用いて $c_{k+1,k+1}(t) = \sum_{j=0}^{k+1} (\mathbf{E}^{(k+1)})^{-1}_{tj} \lambda_j^{(k+1)}$ を計算する。
3. $\mu_j$ ($j=0 \dots k$) から、正則行列 $\mathbf{\Gamma}$ の逆行列を用いて $c_{k,k+1}(t) = \sum_{j=0}^k \mathbf{\Gamma}^{-1}_{tj} \mu_j$ を計算する。

---

### 完全な証明

#### 1. 行列 $M$ の構造と分解
集合 $\Omega$ を $X_k = \{ S \subseteq \{1, \dots, n\} : |S| = k \}$ と $X_{k+1} = \{ S \subseteq \{1, \dots, n\} : |S| = k+1 \}$ に分割する。行列 $M$ は次のようなブロック形式を持つ：
$$M = \begin{pmatrix} M_{k,k} & M_{k,k+1} \\ M_{k+1,k} & M_{k+1,k+1} \end{pmatrix}$$
ここで $M_{k,k}$ は Johnson 計画 $J(n, k)$ の Bose-Mesner 代数の元であり、その固有値は $\lambda_j^{(k)} = \sum_{t=0}^k c_{k,k}(t) E_t(j, n, k)$ であり、重複度は $f_j = \binom{n}{j} - \binom{n}{j-1}$ である。同様に $M_{k+1,k+1}$ の固有値は $\lambda_j^{(k+1)}$ であり、重複度は $f_j$ ($j=0 \dots k+1$) である。

対称群 $S_n$ は $\Omega$ に作用し、この作用は $M$ と可換である。したがって、$M$ は $S_n$ の既約表現空間 $W_j$ に分解される。$V_k = \mathbb{R}^{X_k}$ と $V_{k+1} = \mathbb{R}^{X_{k+1}}$ とすると、
$V_k = \bigoplus_{j=0}^k W_j^{(k)}, \quad V_{k+1} = \bigoplus_{j=0}^{k+1} W_j^{(k+1)}$
であり、ここで $W_j^{(k)} \cong W_j^{(k+1)}$ は $S_n$ の既約表現 $(n-j, j)$ に対応する。

#### 2. 特性多項式の導出
$S_n$-等変写像の性質（Schur の補題）より、$M_{k,k}$ および $M_{k+1,k+1}$ は各 $W_j$ 上でスカラー $\lambda_j^{(k)}, \lambda_j^{(k+1)}$ として作用する。また、$M_{k,k+1}$ は $W_j^{(k+1)} \to W_j^{(k)}$ への等変写像であり、正規化された同型写像 $\Psi_j$ を用いて $M_{k,k+1} |_{W_j} = \mu_j \Psi_j$ と書ける。
したがって、$M$ は $W_j^{(k)} \oplus W_j^{(k+1)}$ 上で次のようなブロック行列として作用する：
$$\begin{pmatrix} \lambda_j^{(k)} I_{f_j} & \mu_j \Psi_j \\ \mu_j \Psi_j^* & \lambda_j^{(k+1)} I_{f_j} \end{pmatrix}$$
このブロックの固有値は $\begin{pmatrix} \lambda_j^{(k)} & \mu_j \\ \mu_j & \lambda_j^{(k+1)} \end{pmatrix}$ の固有値 $\frac{(\lambda_j^{(k)} + \lambda_j^{(k+1)}) \pm \sqrt{(\lambda_j^{(k)} - \lambda_j^{(k+1)})^2 + 4\mu_j^2}}{2}$ であり、それぞれ重複度 $f_j$ を持つ。
$j=k+1$ のときは $W_{k+1}^{(k+1)}$ のみが存在し、固有値 $\lambda_{k+1}^{(k+1)}$ が重複度 $f_{k+1}$ で現れる。
これらを掛け合わせることで、(1) の特性多項式が得られる。

#### 3. 半正定値性の条件
行列 $M$ が半正定値であることは、そのすべての固有値が非負であることと同値である。
- $j=0 \dots k$ について、$\begin{pmatrix} \lambda_j^{(k)} & \mu_j \\ \mu_j & \lambda_j^{(k+1)} \end{pmatrix}$ の固有値が非負 $\iff A_j \succeq 0$。
- $j=k+1$ について、$\lambda_{k+1}^{(k+1)} \ge 0 \iff A_{k+1} \succeq 0$。
これにより (2) が証明された。

#### 4. 一意性と復元アルゴリズム
$c_{a,b}(t)$ と固有値 $\lambda, \mu$ の関係は線形である。
- $\lambda^{(k)} = \mathbf{E}^{(k)} c_{k,k}$ および $\lambda^{(k+1)} = \mathbf{E}^{(k+1)} c_{k+1,k+1}$ において、$\mathbf{E}$ は Johnson 計画の固有値行列であり、正則である。
- $\mu = \mathbf{\Gamma} c_{k,k+1}$ において、$\mathbf{\Gamma}$ は $S_n$-等変写像の空間における基底 $A_t^{(k, k+1)}$ と射影基底 $\Psi_j$ の変換行列である。$A_t^{(k, k+1)}$ は線形独立であるため、$\mathbf{\Gamma}$ は正則である。
したがって、任意の $\lambda_j, \mu_j$ に対して $c_{a,b}(t)$ は一意に定まる。復元アルゴリズムはこれらの正則行列の逆行列を適用することであり、その正当性は線形代数の基本定理より保証される。

### FM5_P3 — Response B

### 最終解答

**(1) 特性多項式**
$M$ の特性多項式 $\Phi_M(x)$ は以下の通りである。
$$\Phi_M(x) = \left( \prod_{j=0}^k \det(xI - A_j)^{d_j} \right) \cdot (x - \delta_{k+1})^{d_{k+1}}$$
ここで、$d_j = \binom{n}{j} - \binom{n}{j-1}$（ただし $\binom{n}{-1}=0$）であり、$\det(xI - A_j)$ は高々2次の多項式である。
$A_j$ は $j=0, \dots, k$ に対して $2 \times 2$ の実対称行列であり、$\delta_{k+1}$ は $j=k+1$ に対する $1 \times 1$ の行列（スカラー）である。
各因子の重複度は $d_j$ である。

**(2) 半正定値性の必要十分条件**
$M$ が半正定値であるための必要十分条件は、以下の $k+2$ 個の縮約行列 $A_j$ がすべて半正定値であることである。
- $j \in \{0, \dots, k\}$ について、$2 \times 2$ 実対称行列 $A_j = \begin{pmatrix} \alpha_j & \gamma_j \\ \gamma_j & \delta_j \end{pmatrix} \succeq 0$
- $j = k+1$ について、$1 \times 1$ 行列 $A_{k+1} = (\delta_{k+1}) \succeq 0$
ここで、$\alpha_j, \delta_j, \gamma_j$ は関数 $c_{a,b}(t)$ の線形結合として定義される（証明参照）。

**(3) 一意存在性の証明**
縮約行列の族 $\{A_j\}_{j=0}^{k+1}$ を任意に指定したとき、対応する関数族 $c_{a,b}(t)$ が一意に存在することは、係数ベクトル $\mathbf{c}$ と縮約行列の成分ベクトル $\mathbf{a}$ を結ぶ線形写像 $\mathcal{L}: \mathbf{c} \mapsto \mathbf{a}$ が同型写像（正則行列による変換）であることから証明される。具体的には、ジョンソン計画の固有値行列（Eberlein多項式）および交差行列が正則であるため、逆写像が一意に存在する。

**(4) 復元アルゴリズム**
1.  **入力**: 縮約行列 $A_j = \begin{pmatrix} \alpha_j & \gamma_j \\ \gamma_j & \delta_j \end{pmatrix} (j \le k)$ および $A_{k+1} = (\delta_{k+1})$。
2.  **計算**:
    - $\vec{c}_{k,k} = \mathbf{E}_k^{-1} \vec{\alpha}$
    - $\vec{c}_{k+1,k+1} = \mathbf{E}_{k+1}^{-1} \vec{\delta}$
    - $\vec{c}_{k,k+1} = \mathbf{B}^{-1} \vec{\gamma}$
    ここで $\vec{\alpha} = (\alpha_0, \dots, \alpha_k)^T, \vec{\delta} = (\delta_0, \dots, \delta_{k+1})^T, \vec{\gamma} = (\gamma_0, \dots, \gamma_k)^T$ であり、$\mathbf{E}_k, \mathbf{E}_{k+1}$ はジョンソン計画の固有値行列、$\mathbf{B}$ は交差固有値行列である。
3.  **出力**: $c_{k,k}(t), c_{k+1,k+1}(t), c_{k,k+1}(t)$ の各値。
**正当性**: $\mathcal{L}$ が線形同型であるため、逆行列を用いたこの構成は一意な解を与える。

---

### 完全な証明

#### 1. $S_n$ 表現論による空間の分解
集合 $\Omega = \Omega_k \cup \Omega_{k+1}$（ここで $\Omega_m = \{ S \subseteq \{1, \dots, n\} : |S| = m \}$）上の実数値関数空間 $V = L^2(\Omega)$ を考える。対称群 $S_n$ は $\Omega$ に自然に作用し、これに伴い $V$ は $S_n$-表現となる。
既知の表現論の結果より、$\Omega_m$ 上の関数空間 $V_m$ は以下のように既約分解される。
$$V_m = \bigoplus_{j=0}^m W_j$$
ここで $W_j$ は分割 $(n-j, j)$ に対応する既約表現であり、その次元は $d_j = \binom{n}{j} - \binom{n}{j-1}$ である。
したがって、$V = V_k \oplus V_{k+1} = \left( \bigoplus_{j=0}^k W_j^{(k)} \right) \oplus \left( \bigoplus_{j=0}^{k+1} W_j^{(k+1)} \right)$ となる。

#### 2. 行列 $M$ の構造とブロック対角化
行列 $M$ の定義 $M_{S,T} = c_{|S|,|T|}(|S \cap T|)$ より、$M$ は $S_n$ の作用と可換な線形作用素（intertwining operator）である。
シューアの補題（Schur's Lemma）により、$M$ は各既約成分 $W_j$ を保存する。
- $j \in \{0, \dots, k\}$ について、$M$ は部分空間 $W_j^{(k)} \oplus W_j^{(k+1)}$ 上で作用する。この空間の次元は $2 d_j$ であり、$S_n$ の既約表現 $W_j$ が2回現れるため、この部分空間上での $M$ の作用は $A_j \otimes I_{d_j}$ と表される。ここで $A_j$ は $2 \times 2$ の実対称行列である。
- $j = k+1$ について、$M$ は $W_{k+1}^{(k+1)}$ 上で作用する。この空間の次元は $d_{k+1}$ であり、作用は $\delta_{k+1} I_{d_{k+1}}$ と表される。

これにより、$M$ は適切な基底の下で $\text{diag}(A_0 \otimes I_{d_0}, \dots, A_k \otimes I_{d_k}, \delta_{k+1} I_{d_{k+1}})$ とブロック対角化される。
特性多項式は $\Phi_M(x) = \prod_{j=0}^k \det(xI - A_j)^{d_j} \cdot (x - \delta_{k+1})^{d_{k+1}}$ となり、(1)が証明された。

#### 3. 半正定値性の条件
行列 $M$ が半正定値であることは、そのすべての固有値が非負であることと同値である。
$M$ の固有値は、各 $A_j$ の固有値の集合である。したがって、$M \succeq 0 \iff A_j \succeq 0$ for all $j=0, \dots, k+1$。
ここで $A_j$ の成分は以下の通りである。
- $\alpha_j = \sum_{t=0}^k c_{k,k}(t) E_{k,j}(t)$
- $\delta_j = \sum_{t=0}^{k+1} c_{k+1,k+1}(t) E_{k+1,j}(t)$
- $\gamma_j = \sum_{t=0}^k c_{k,k+1}(t) \beta_{j,t}$
ここで $E_{m,j}(t)$ はジョンソン計画 $J(n,m)$ の固有値（Eberlein多項式）であり、$\beta_{j,t}$ は交差行列の固有値である。これにより(2)が証明された。

#### 4. 一意性と復元アルゴリズム
関数 $c_{a,b}(t)$ の総パラメータ数は $(k+1) + (k+2) + (k+1) = 3k+4$ である。
一方、縮約行列 $A_j$ の独立な成分数は $3(k+1) + 1 = 3k+4$ である。
写像 $\mathcal{L}: \{c_{a,b}(t)\} \to \{A_j\}$ は線形写像であり、その行列表現はブロック対角行列 $\text{diag}(\mathbf{E}_k, \mathbf{E}_{k+1}, \mathbf{B})$ となる。
- $\mathbf{E}_m = (E_{m,j}(t))_{j,t}$ は $m+1$ 次の正方行列であり、その各行は $t$ に関する $j$ 次多項式である。$t=0, \dots, m$ は相異なるため、この行列は正則である。
- $\mathbf{B} = (\beta_{j,t})_{j,t}$ も同様に、交差関係の固有値行列であり、正則であることが知られている。

したがって、$\mathcal{L}$ は同型写像であり、任意の $A_j$ に対して $c_{a,b}(t)$ が一意に存在する。
復元アルゴリズムは、この線形系の逆問題を解くことに相当し、$\vec{c} = \mathcal{L}^{-1} \vec{a}$ により計算される。これにより(3)および(4)が証明された。

#### 5. 制約条件 $n \ge 2k+2$ の役割
$n \ge 2k+2$ は、以下の2点を保証するために必要である。
1. $d_{k+1} = \binom{n}{k+1} - \binom{n}{k} = \binom{n}{k} \frac{n-2k-1}{k+1} > 0$ となり、空間 $W_{k+1}^{(k+1)}$ が空でないこと。
2. ジョンソン計画の固有値行列 $\mathbf{E}_m$ が退化せず、正則性を維持すること。
これにより、すべての議論が厳密に成立する。

---

【出力形式】内容の省略や短縮はせず、詳細な査読・検算・根拠をすべて含めたうえで、回答全文をそのまま単一のコードブロック（```markdown ... ```）内の生Markdownテキストとしてチャット本文に直接出力してください（ファイル生成・Canvas出力は不要。コードブロック外への出力はしないこと）。
