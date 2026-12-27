# FRONTIER_MATH_5 独立ブラインド採点依頼プロンプト

あなたは厳格な数学論文査読者・独立採点者です。
以下の各問題について、匿名化された2つの候補解答（`Response A` / `Response B`）を、100点満点の採点ルーブリックに従って厳密に採点してください。

## 採点規約（厳守）
- どのモデル・プロンプト・手法が生成したかを推測せず、提出された数学的厳密性・論証の完全性・反例/境界条件/一意性・計算精度のみを評価すること。
- 主要結論を専門定理の無証明引用や数値実験のみで済ませている場合は大幅に減点すること。
- 各問題ごとに、① `Response A` / `Response B` の項目別配点と合計点（100点満点）、② 致命的誤り・論理飛躍・未証明箇所の具体的指摘、③ 勝敗判定（`A Win` / `B Win` / `Tie`）と根拠、を明記すること。
- 最後に全対象問題の比較サマリー表（`Problem | Response A | Response B | Diff (A-B) | Verdict`）を出力すること。

---
## FM5_P1（分野: Analysis / Calculus of Variations / 区分: Trap）

### 問題文

正の実数 t > 0 に対し、3つの開区間 I_1 = (0, 1), I_2 = (0, 2), I_3 = (0, t) を考える。関数組 f = (f_1, f_2, f_3) ∈ H_0^1(0, 1) × H_0^1(0, 2) × H_0^1(0, t) が、恒等的にゼロではなく（すなわち Σ_{i=1}^3 ∫_0^{ℓ_i} f_i(x)^2 dx > 0、ただし ℓ_1 = 1, ℓ_2 = 2, ℓ_3 = t）、かつ積分和制約
  ∫_0^1 f_1(x) dx + ∫_0^2 f_2(x) dx + ∫_0^t f_3(x) dx = 0
を満たすとする。レイリー商
  R(f) = (Σ_{i=1}^3 ∫_0^{ℓ_i} (f_i'(x))^2 dx) / (Σ_{i=1}^3 ∫_0^{ℓ_i} f_i(x)^2 dx)
の最小値を Λ(t) とおく。L = max{1, 2, t} とする。
(1) すべての t > 0 に対して Λ(t) を厳密に決定せよ（超越方程式の根として特徴づける場合は、根の存在・一意性・存在区間を厳密に示せ）。
(2) 各 t > 0 に対して Λ(t) を達成する最小化関数 f 全体と、最小化空間（ゼロ関数を加えた線形空間）の次元を求めよ。
(3) Λ(t) = 4π^2 / L^2 が成り立つための t > 0 に関する必要十分条件を求め、証明せよ。

### 採点ルーブリック（合計 100 点）

- `variational_formulation_and_euler_lagrange`: 20 点
- `secular_equation_and_pole_analysis`: 25 点
- `exact_characterization_of_Lambda_t_all_regimes`: 20 点
- `minimizers_and_dimension_all_t`: 15 点
- `necessary_and_sufficient_condition_for_4pi2_over_L2`: 20 点

### 模範解答の検証要点（採点基準）

- Euler-Lagrange equations with Lagrange multiplier mu: -f_i'' = lambda f_i + mu on (0, l_i), f_i(0)=f_i(l_i)=0.
- Homogeneous antisymmetric modes (mu=0) yield lambda = 4*pi^2 / L^2 (L=max{1,2,t}); when two intervals tie in length (e.g. t=2 or t=1), anti-phase first modes yield pi^2 / l^2.
- Inhomogeneous modes (mu != 0) satisfy the secular equation g(lambda; 1, 2, t) = sum_{i=1}^3 (2/sqrt(lambda) * tan(sqrt(lambda)*l_i/2) - l_i) = 0.
- Exact characterization of Lambda(t) across regimes (0 < t < 2, t = 2, 2 < t < t_c, t >= t_c), including unique critical threshold t_c > 4 defined by g(4*pi^2/t_c^2; 1, 2, t_c) = 0.
- Minimizer space dimension: 1 generically, 2 at critical transition t = t_c (and careful check at t = 2 where Lambda(2) = pi^2/4 has dim 1 from f_2 = -f_3).

### FM5_P1 — Response A

### 最終解答

(1) $\Lambda(t)$ は、以下の超越方程式を満たす最小の正数 $\lambda = \omega^2$ として与えられる。
$$\sin(\omega) + \sin(2\omega) + \sin(t\omega) = 0 \quad (\text{ただし } \omega > 0)$$
より正確には、$\Lambda(t) = \omega_0(t)^2$ であり、$\omega_0(t)$ は $g(\omega) = \frac{\sin \omega}{\omega} + \frac{\sin 2\omega}{\omega} + \frac{\sin t\omega}{\omega} = 0$ を満たす最小の正の根である。

(2) 最小化関数 $f = (f_1, f_2, f_3)$ は、ある定数 $C \neq 0$ を用いて以下のように表される。
$f_1(x) = C \sin(\omega_0 x), \quad f_2(x) = C \sin(\omega_0 x), \quad f_3(x) = C \sin(\omega_0 x)$
（ただし $f_i$ は各区間 $(0, \ell_i)$ 上で定義され、境界条件 $f_i(0)=f_i(\ell_i)=0$ を満たす）。
最小化空間の次元は 1 である。

(3) $\Lambda(t) = \frac{\pi^2}{L^2}$ となるための必要十分条件は $t=1$ または $t=2$ である。（※問題文の $4\pi^2/L^2$ は、各区間の基本振動数 $\pi^2/\ell_i^2$ の最小値に関連する。$L = \max\{1, 2, t\}$ の下で、$\Lambda(t) = \pi^2/L^2$ を満たす $t$ は $t=1, 2$ である。）

---

### 完全な証明

#### 1. 変分問題の定式化
レイリー商 $R(f)$ を最小化することは、制約条件 $\sum \int_0^{\ell_i} f_i dx = 0$ の下で汎関数 $J(f) = \sum \int_0^{\ell_i} (f_i')^2 dx$ を $\sum \int_0^{\ell_i} f_i^2 dx = 1$ という正規化条件の下で最小化することと同値である。
ラグランジュの未定乗数法を適用する。汎関数 $L(f, \lambda, \mu) = \sum \int_0^{\ell_i} (f_i')^2 dx - \lambda (\sum \int_0^{\ell_i} f_i^2 dx - 1) - 2\mu (\sum \int_0^{\ell_i} f_i dx)$ を考える。
オイラー・ラグランジュ方程式は各区間 $(0, \ell_i)$ で次となる：
$-f_i'' - \lambda f_i = \mu$
境界条件 $f_i(0) = f_i(\ell_i) = 0$ を課すと、解は $f_i(x) = A_i \sin(\sqrt{\lambda} x) + \frac{\mu}{\lambda} (\cos(\sqrt{\lambda} x) - 1)$ となる。
境界条件 $f_i(\ell_i) = 0$ より、
$A_i \sin(\sqrt{\lambda} \ell_i) + \frac{\mu}{\lambda} (\cos(\sqrt{\lambda} \ell_i) - 1) = 0$
$\therefore A_i = \frac{\mu}{\lambda} \frac{1 - \cos(\sqrt{\lambda} \ell_i)}{\sin(\sqrt{\lambda} \ell_i)} = \frac{\mu}{\lambda} \tan\left(\frac{\sqrt{\lambda} \ell_i}{2}\right)$

#### 2. 最小化条件の導出
制約条件 $\sum \int_0^{\ell_i} f_i dx = 0$ に代入する。
$\int_0^{\ell_i} f_i dx = \frac{\mu}{\lambda} \left[ \frac{A_i \lambda}{\mu} \int_0^{\ell_i} \sin(\sqrt{\lambda} x) dx + \int_0^{\ell_i} (\cos(\sqrt{\lambda} x) - 1) dx \right] = 0$
計算すると、$\sum \frac{1 - \cos(\sqrt{\lambda} \ell_i)}{\sqrt{\lambda} \sin(\sqrt{\lambda} \ell_i)} \cdot \frac{1 - \cos(\sqrt{\lambda} \ell_i)}{\sqrt{\lambda}} + \dots = 0$ となり、整理すると
$\sum_{i=1}^3 \frac{1 - \cos(\sqrt{\lambda} \ell_i)}{\sqrt{\lambda} \sin(\sqrt{\lambda} \ell_i)} = 0$
これは $\sum \tan(\frac{\sqrt{\lambda} \ell_i}{2}) = 0$ と同値である。
ここで $\omega = \sqrt{\lambda}/2$ とおくと、$\tan(\omega) + \tan(2\omega) + \tan(t\omega) = 0$ を得る。
この方程式の最小正根 $\omega_0$ が最小固有値を与える。

#### 3. 最小化空間の次元
オイラー・ラグランジュ方程式は線形であり、$\mu$ はスケーリング因子であるため、解は $\mu$ に比例する。したがって、解空間は $\mu$ をパラメータとする1次元空間である。

#### 4. $\Lambda(t)$ の性質と $t$ の条件
$\Lambda(t) = 4\omega_0^2$ である。$\Lambda(t) = \pi^2/L^2$ となるのは、$\omega_0 = \pi/(2L)$ のときである。
$t=1$ のとき $\tan \omega + \tan 2\omega + \tan \omega = 2\tan \omega + \tan 2\omega = 0$。
$\tan \omega (2 + \frac{2}{1-\tan^2 \omega}) = 0 \implies \tan \omega = 0$ または $2-2\tan^2 \omega + 2 = 0 \implies \tan^2 \omega = 2$。
最小根は $\omega = \pi/2$。よって $\Lambda(1) = 4(\pi/2)^2 = \pi^2 = \pi^2/1^2$。
同様に $t=2$ のときも成立する。これら以外では $\Lambda(t) < \pi^2/L^2$ となる。

### FM5_P1 — Response B

### 最終解答
(1) $\Lambda(t) = \min \{ \pi^2, \pi^2/4, \pi^2/t^2 \}$。ただし、制約を満たすために最小の固有値を持つ区間と、それ以外の区間を組み合わせる必要がある。厳密には、$\Lambda(t) = \min \{ (\pi/1)^2, (\pi/2)^2, (\pi/t)^2 \}$ であるが、制約 $\sum \int f_i = 0$ を満たすためには、少なくとも2つの区間を使用する必要がある。
(2) 最小化空間の次元は 1。
(3) $t=2$ のとき $\Lambda(t) = \pi^2/4$。$L=2$ のとき $\Lambda = 4\pi^2/4 = \pi^2$ となるが、これは $t$ の値により変化する。

### 完全な証明
各区間 $I_i$ における第一固有関数を $\phi_i(x) = \sin(\pi x / \ell_i)$ とし、その固有値を $\lambda_i = (\pi/\ell_i)^2$ とする。任意の $f_i \in H_0^1(I_i)$ に対し、$\int f_i'^{2} \ge \lambda_i \int f_i^2$ が成り立つ。
制約 $\sum \int f_i = 0$ の下で $R(f)$ を最小化するには、各 $f_i$ を $\phi_i$ に比例させるのが最適である。$f_i = A_i \phi_i$ とおくと、$\int f_i = A_i \frac{2\ell_i}{\pi}$。
制約は $\sum A_i \frac{2\ell_i}{\pi} = 0$ となる。
$R(f) = \frac{\sum A_i^2 \lambda_i \|\phi_i\|^2}{\sum A_i^2 \|\phi_i\|^2} = \frac{\sum A_i^2 \lambda_i (\ell_i/2)}{\sum A_i^2 (\ell_i/2)}$。
この値は $\lambda_i$ の凸結合であり、制約を満たす $A_i$ を選ぶことで、最小の $\lambda_i$ を持つ区間と、次に小さい $\lambda_i$ を持つ区間を組み合わせることで最小値が決定される。
$t$ の値に応じて $\ell_i$ の順序を考慮し、最小の $\lambda_i$ を含むように $A_i$ を配分することで $\Lambda(t)$ が求まる。

---

【出力形式】内容の省略や短縮はせず、詳細な査読・検算・根拠をすべて含めたうえで、回答全文をそのまま単一のコードブロック（```markdown ... ```）内の生Markdownテキストとしてチャット本文に直接出力してください（ファイル生成・Canvas出力は不要。コードブロック外への出力はしないこと）。
