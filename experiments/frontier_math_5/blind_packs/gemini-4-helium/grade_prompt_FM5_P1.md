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

パラメータ $t > 0$ に対し、$\ell_1 = 1,\ \ell_2 = 2,\ \ell_3 = t$ および $L = \max\{1, 2, t\} = \max\{2, t\}$ とおき、関数
$$
G_t(\omega) := 2\left(\tan\frac{\omega}{2} + \tan\omega + \tan\frac{\omega t}{2}\right) - (3 + t)\omega
$$
を定義する。また、区間 $\left(0, \frac{\pi}{4}\right)$ における方程式
$$
\tan\theta + \tan(2\theta) - 3\theta = \pi
$$
はただ一つの解 $\theta_0 \in \left(\frac{\pi}{6}, \frac{\pi}{4}\right)$ をもつ。これを用いて
$$
t_0 := \frac{\pi}{\theta_0} \in (4, 6)
$$
と定める（すなわち $t_0$ は $t > 4$ における方程式 $\tan\frac{\pi}{t} + \tan\frac{2\pi}{t} - \frac{3\pi}{t} = \pi$ の唯一の解である）。

さらに、$t \in (0, t_0) \setminus \{2\}$ に対して開区間 $J(t)$ を
$$
J(t) := \begin{cases}
\left(\dfrac{\pi}{2},\, \pi\right) & (0 < t \le 1), \\[6pt]
\left(\dfrac{\pi}{2},\, \dfrac{\pi}{t}\right) & (1 < t < 2), \\[6pt]
\left(\dfrac{\pi}{t},\, \dfrac{\pi}{2}\right) & (2 < t < t_0)
\end{cases}
$$
とおくと、各 $t \in (0, t_0) \setminus \{2\}$ に対し、超越方程式 $G_t(\omega) = 0$ は $J(t)$ 内にただ一つの解 $\omega_*(t)$ をもつ。（なお $t = t_0$ のときは $\omega_*(t_0) := \frac{2\pi}{t_0} \in \left(\frac{\pi}{t_0}, \frac{\pi}{2}\right)$ が $G_{t_0}(\omega) = 0$ の唯一の解となる。）

---

#### (1) 最小値 $\Lambda(t)$
$$
\Lambda(t) = \begin{cases}
\omega_*(t)^2 & (0 < t < t_0,\; t \ne 2), \\[6pt]
\dfrac{\pi^2}{4} & (t = 2), \\[6pt]
\dfrac{4\pi^2}{t^2} & (t \ge t_0).
\end{cases}
$$
ただし、$t \in (0, t_0) \setminus \{2\}$ における $\omega_*(t)$ は $J(t)$ 内における $G_t(\omega) = 0$ の唯一の実解である（$t = t_0$ では $\omega_*(t_0)^2 = \frac{4\pi^2}{t_0^2}$ が成り立つ）。

---

#### (2) 最小化関数全体と最小化空間の次元
$t \in (0, t_0] \setminus \{2\}$ に対して $g^*(t) = (g_1^*, g_2^*, g_3^*)$ を
$$
g_i^*(x) := 1 - \frac{\cos\!\bigl(\omega_*(t)(x - \ell_i/2)\bigr)}{\cos\!\bigl(\omega_*(t)\ell_i/2\bigr)} \quad (x \in [0, \ell_i],\; i = 1, 2, 3)
$$
で定め（特に $t = t_0$ では $g_3^*(x) = 1 - \cos\frac{2\pi x}{t_0}$）、また $e(t) := \left(0,\, 0,\, \sin\frac{2\pi x}{t}\right)$ とおく。最小化関数 $f$ 全体と、ゼロ関数を加えた最小化空間 $M(t)$ の次元は次の通りである。

- **$0 < t < t_0$ かつ $t \ne 2$ のとき：**
  $f = \alpha\, g^*(t)$（$\alpha \in \mathbb{R} \setminus \{0\}$）。$\dim M(t) = 1$。
- **$t = 2$ のとき：**
  $f = \alpha \left(0,\, \sin\dfrac{\pi x}{2},\, -\sin\dfrac{\pi x}{2}\right)$（$\alpha \in \mathbb{R} \setminus \{0\}$）。$\dim M(t) = 1$。
- **$t = t_0$ のとき：**
  $f = \alpha\, g^*(t_0) + \beta\, e(t_0)$（$(\alpha, \beta) \in \mathbb{R}^2 \setminus \{(0, 0)\}$）。$\dim M(t_0) = 2$。
- **$t > t_0$ のとき：**
  $f = \beta\, e(t)$（$\beta \in \mathbb{R} \setminus \{0\}$）。$\dim M(t) = 1$。

---

#### (3) $\Lambda(t) = \dfrac{4\pi^2}{L^2}$ が成り立つための必要十分条件
$$
t \ge t_0.
$$

---

### 完全な証明

#### ステップ1：フーリエ正弦級数による定式化
各 $i \in \{1, 2, 3\}$ および $n \in \mathbb{N}$ に対し、
$$
\phi_{i,n}(x) := \sqrt{\frac{2}{\ell_i}}\sin\frac{n\pi x}{\ell_i}, \qquad \lambda_{i,n} := \left(\frac{n\pi}{\ell_i}\right)^2, \qquad a_{i,n} := \int_0^{\ell_i} \phi_{i,n}(x)\,dx
$$
とおく。直接計算により
$$
a_{i,n} = \frac{\sqrt{2\ell_i}}{n\pi}\bigl(1 - (-1)^n\bigr) = \begin{cases}
\dfrac{2\sqrt{2\ell_i}}{n\pi} & (n\ \text{が奇数}), \\[6pt]
0 & (n\ \text{が偶数})
\end{cases}
$$
である。$\{\phi_{i,n}\}_{n=1}^\infty$ および $\psi_{i,0}(x) := \frac{1}{\sqrt{\ell_i}},\ \psi_{i,n}(x) := \sqrt{\frac{2}{\ell_i}}\cos\frac{n\pi x}{\ell_i}$ ($n \ge 1$) はそれぞれ $L^2(0, \ell_i)$ の完全正規直交系である。

任意の $f_i \in H_0^1(0, \ell_i)$ に対し $c_{i,n} := \int_0^{\ell_i} f_i(x)\phi_{i,n}(x)\,dx$ とおく。$f_i$ は $[0, \ell_i]$ 上絶対連続で $f_i(0) = f_i(\ell_i) = 0$ を満たすため、部分積分により
$$
\int_0^{\ell_i} f_i'(x)\psi_{i,0}(x)\,dx = 0, \qquad \int_0^{\ell_i} f_i'(x)\psi_{i,n}(x)\,dx = \frac{n\pi}{\ell_i}c_{i,n} \quad (n \ge 1).
$$
パーセヴァルの等式を $f_i, f_i'$ および定数関数 $1$ に適用すると、
$$
\sum_{i=1}^3 \int_0^{\ell_i} f_i(x)^2\,dx = \sum_{k \in K} c_k^2, \qquad
\sum_{i=1}^3 \int_0^{\ell_i} (f_i'(x))^2\,dx = \sum_{k \in K} \lambda_k c_k^2, \qquad
\sum_{i=1}^3 \int_0^{\ell_i} f_i(x)\,dx = \sum_{k \in K} a_k c_k
$$
が得られる。ただし $K := \{1, 2, 3\} \times \mathbb{N}$ とした。

$K$ を奇数モード $K_{\mathrm{odd}} := \{(i, n) \in K : n\ \text{は奇数}\}$ と偶数モード $K_{\mathrm{even}} := \{(i, n) \in K : n\ \text{は偶数}\}$ に分割する。偶数モードに対して $a_k = 0$ であるから、積分和制約は
$$
\sum_{k \in K_{\mathrm{odd}}} a_k c_k = 0
$$
のみに課される。また、$c_k$ に対して $\sum_{k \in K} \lambda_k c_k^2 < \infty$ が成り立てば、各 $i$ について $\sum_{n=1}^\infty c_{i,n}\phi_{i,n}$ は $H_0^1(0, \ell_i)$ の元をただ一つ定める（$\sum |c_{i,n}| \le (\sum n^{-2})^{1/2}(\sum n^2 c_{i,n}^2)^{1/2} < \infty$ より一様収束し、$\sum \frac{n\pi}{\ell_i} c_{i,n}\psi_{i,n}$ の $L^2$ 極限を $v_i$ とすると、$[0, x]$ の定義関数との内積から $\int_0^x v_i(s)\,ds = \sum c_{i,n}\phi_{i,n}(x)$ が成り立つため）。したがって、問題は
$$
\mathcal{C} := \left\{ c = (c_k)_{k \in K} \in \mathbb{R}^K \setminus \{0\} : \sum_{k \in K} \lambda_k c_k^2 < \infty,\; \sum_{k \in K_{\mathrm{odd}}} a_k c_k = 0 \right\}
$$
上で $\dfrac{\sum_{k \in K} \lambda_k c_k^2}{\sum_{k \in K} c_k^2}$ を最小化する問題と完全に同値である（$f$ とそのフーリエ係数 $c$ は線形同型で対応する）。

---

#### ステップ2：特性関数 $\Phi_t$ と $G_t$ の関係
$\omega > 0$ が $\omega \ell_i \notin (2\mathbb{N} - 1)\pi$（$i = 1, 2, 3$）を満たすとする（すなわち $\omega^2 \notin \{\lambda_k : k \in K_{\mathrm{odd}}\}$）。このとき $\cos(\omega \ell_i / 2) \ne 0$ であり、滑らかな関数
$$
g_{i,\omega}(x) := 1 - \frac{\cos(\omega(x - \ell_i/2))}{\cos(\omega\ell_i/2)} \quad (x \in [0, \ell_i])
$$
は $g_{i,\omega}(0) = g_{i,\omega}(\ell_i) = 0$（したがって $g_{i,\omega} \in H_0^1(0, \ell_i)$）および $-g_{i,\omega}''(x) = \omega^2 g_{i,\omega}(x) - \omega^2$ を満たす。

$g_{i,\omega}$ のフーリエ係数 $d_{i,n} := \int_0^{\ell_i} g_{i,\omega}(x)\phi_{i,n}(x)\,dx$ を求める。
- $n$ が偶数のとき：$g_{i,\omega}(\ell_i - x) = g_{i,\omega}(x)$ かつ $\phi_{i,n}(\ell_i - x) = -\phi_{i,n}(x)$ であるから、対称性により $d_{i,n} = 0$。
- $n$ が奇数のとき：部分積分を 2 回行うと
  $$
  \lambda_{i,n} d_{i,n} = \int_0^{\ell_i} g_{i,\omega}(x)(-\phi_{i,n}''(x))\,dx = \int_0^{\ell_i} (-g_{i,\omega}''(x))\phi_{i,n}(x)\,dx = \omega^2 d_{i,n} - \omega^2 a_{i,n}.
  $$
  仮定より $\lambda_{i,n} \ne \omega^2$ であるから、
  $$
  d_{i,n} = \frac{-\omega^2 a_{i,n}}{\lambda_{i,n} - \omega^2} \quad (n\ \text{が奇数}), \qquad d_{i,n} = 0 \quad (n\ \text{が偶数}).
  $$

$g_{i,\omega}$ と定数関数 $1$ に対するパーセヴァルの等式より
$$
\int_0^{\ell_i} g_{i,\omega}(x)\,dx = \sum_{n=1}^\infty a_{i,n} d_{i,n} = -\omega^2 \sum_{n\ \text{奇数}} \frac{a_{i,n}^2}{\lambda_{i,n} - \omega^2}.
$$
一方で直接積分すると
$$
\int_0^{\ell_i} g_{i,\omega}(x)\,dx = \left[ x - \frac{\sin(\omega(x - \ell_i/2))}{\omega\cos(\omega\ell_i/2)} \right]_0^{\ell_i} = \ell_i - \frac{2}{\omega}\tan\frac{\omega\ell_i}{2}.
$$
したがって $i = 1, 2, 3$ について和をとり $-\omega^{-2}$ を掛けることにより、
$$
\Phi_t(\omega^2) := \sum_{k \in K_{\mathrm{odd}}} \frac{a_k^2}{\lambda_k - \omega^2} = \frac{1}{\omega^3}\sum_{i=1}^3 \left(2\tan\frac{\omega\ell_i}{2} - \omega\ell_i\right) = \frac{G_t(\omega)}{\omega^3}
$$
が厳密に成り立つ（級数は $a_{i,n}^2/(\lambda_{i,n} - \omega^2) = O(n^{-4})$ より絶対収束する）。特に $G_t(\omega) = 0$ は $\Phi_t(\omega^2) = 0$ と同値であり、このとき $g_\omega = (g_{1,\omega}, g_{2,\omega}, g_{3,\omega})$ は積分和制約 $\sum_{i=1}^3 \int_0^{\ell_i} g_{i,\omega}(x)\,dx = -\omega^{-1} G_t(\omega) = 0$ を満たす。

---

#### ステップ3：奇数モードの最小値と $G_t(\omega) = 0$ の解析
奇数モードの振動数 $\omega_{i,n} := \sqrt{\lambda_{i,n}} = \frac{n\pi}{\ell_i}$（$n$ 奇数）を並べると、
- $i = 1$：$\pi,\ 3\pi,\ 5\pi,\ \dots$
- $i = 2$：$\frac{\pi}{2},\ \frac{3\pi}{2},\ \frac{5\pi}{2},\ \dots$
- $i = 3$：$\frac{\pi}{t},\ \frac{3\pi}{t},\ \frac{5\pi}{t},\ \dots$

これらを小さい順に（重複を含めて）$\omega_1^{\mathrm{odd}} \le \omega_2^{\mathrm{odd}} \le \cdots$ とおく。各 $t > 0$ に対し、最初の2つは次の通りである。
- $0 < t \le 1$：$\omega_1^{\mathrm{odd}} = \frac{\pi}{2}$（$(2,1)$）、$\omega_2^{\mathrm{odd}} = \pi$（$(1,1)$；$t=1$ のときは $(3,1)$ も）。
- $1 < t < 2$：$\omega_1^{\mathrm{odd}} = \frac{\pi}{2}$（$(2,1)$）、$\omega_2^{\mathrm{odd}} = \frac{\pi}{t}$（$(3,1)$）。
- $t = 2$：$\omega_1^{\mathrm{odd}} = \omega_2^{\mathrm{odd}} = \frac{\pi}{2}$（$(2,1), (3,1)$）。
- $2 < t \le 6$：$\omega_1^{\mathrm{odd}} = \frac{\pi}{t}$（$(3,1)$）、$\omega_2^{\mathrm{odd}} = \frac{\pi}{2}$（$(2,1)$；$t=6$ のときは $(3,3)$ も）。
- $t > 6$：$\omega_1^{\mathrm{odd}} = \frac{\pi}{t}$（$(3,1)$）、$\omega_2^{\mathrm{odd}} = \frac{3\pi}{t}$（$(3,3)$）。

また、偶数モードの固有値 $\lambda_{i,n} = \left(\frac{n\pi}{\ell_i}\right)^2$（$n \ge 2$ 偶数）の最小値は
$$
\lambda_{\mathrm{even}}(t) := \min\left\{4\pi^2,\, \pi^2,\, \frac{4\pi^2}{t^2}\right\} = \frac{4\pi^2}{L^2}
$$
であり、その対応振動数を $\omega_{\mathrm{even}}(t) := \frac{2\pi}{L} = \min\left\{\pi, \frac{2\pi}{t}\right\}$ とおく。特に $t > 2$ のとき $\frac{4\pi^2}{t^2} < \pi^2 < 4\pi^2$ であるから、固有値 $\lambda_{\mathrm{even}}(t)$ をもつ偶数モードは $k = (3, 2)$ のただ一つである。

##### 補題（$t \ne 2$ における奇数モードの最小化）
$t \ne 2$ とし、$I(t) := (\omega_1^{\mathrm{odd}}, \omega_2^{\mathrm{odd}})$ とおく。
1. $G_t(\omega) = 0$ は $I(t)$ 内にただ一つの解 $\omega_*(t)$ をもつ。
2. $\lambda_*(t) := \omega_*(t)^2$ とすると、$\sum_{k \in K_{\mathrm{odd}}} a_k c_k = 0$ を満たす任意の $c \in \mathbb{R}^K$（$\sum \lambda_k c_k^2 < \infty$）に対して
   $$
   \sum_{k \in K_{\mathrm{odd}}} (\lambda_k - \lambda_*(t)) c_k^2 \ge 0
   $$
   が成り立ち、等号は $c_{\mathrm{odd}}$ が $g_{\omega_*(t)}$ の奇数モードのフーリエ係数配列の実数倍であるときに限り成立する。

**証明.**
(1) $I(t)$ 内には $\omega_{i,n}$ が含まれないため $G_t$ は $I(t)$ 上で $C^\infty$ 級である。さらにすべての $t > 0$ で $\omega_2^{\mathrm{odd}} \le \pi$ であるから、$\omega \in I(t)$ に対して $\frac{\omega}{2} \in \left(0, \frac{\pi}{2}\right)$ となり $\tan\frac{\omega}{2} > 0$。したがって
$$
G_t'(\omega) = \sum_{i=1}^3 \ell_i\left(\sec^2\frac{\omega\ell_i}{2} - 1\right) = \tan^2\frac{\omega}{2} + 2\tan^2\omega + t\tan^2\frac{\omega t}{2} > 0
$$
が $I(t)$ 上で成り立ち、$G_t$ は $I(t)$ 上狭義単調増加である。また $\omega \downarrow \omega_1^{\mathrm{odd}}$ のとき $\omega_1^{\mathrm{odd}}$ を与える項（単純極）は $-\infty$ へ発散し他の項は有界であるから $\lim_{\omega \downarrow \omega_1^{\mathrm{odd}}} G_t(\omega) = -\infty$。同様に $\omega \uparrow \omega_2^{\mathrm{odd}}$ のとき $\omega_2^{\mathrm{odd}}$ を与える項（1 個または 2 個）はいずれも $+\infty$ へ発散し他の項は有界であるから $\lim_{\omega \uparrow \omega_2^{\mathrm{odd}}} G_t(\omega) = +\infty$。中間値の定理より $G_t(\omega) = 0$ は $I(t)$ 内にただ一つの解 $\omega_*(t)$ をもつ。

(2) $\omega_1^{\mathrm{odd}} = \sqrt{\lambda_{k_1}}$ を与える唯一のインデックスを $k_1 \in K_{\mathrm{odd}}$ とし、$K' := K_{\mathrm{odd}} \setminus \{k_1\}$ とおく。$\lambda_* := \omega_*(t)^2$ とおくと、$\lambda_{k_1} < \lambda_* < \lambda_k$（$\forall k \in K'$）である。ステップ 2 より $\Phi_t(\lambda_*) = 0$、すなわち
$$
\sum_{k \in K'} \frac{a_k^2}{\lambda_k - \lambda_*} = \frac{a_{k_1}^2}{\lambda_* - \lambda_{k_1}} > 0.
$$
制約条件 $\sum_{k \in K_{\mathrm{odd}}} a_k c_k = 0$（$\sum |a_k c_k| \le (\sum a_k^2)^{1/2}(\sum c_k^2)^{1/2} < \infty$ より絶対収束）から $a_{k_1} c_{k_1} = -\sum_{k \in K'} a_k c_k$ を得て、コーシー・シュワルツの不等式を適用すると
$$
a_{k_1}^2 c_{k_1}^2 = \left(\sum_{k \in K'} \frac{a_k}{\sqrt{\lambda_k - \lambda_*}}\cdot \sqrt{\lambda_k - \lambda_*}\, c_k\right)^2
\le \left(\sum_{k \in K'} \frac{a_k^2}{\lambda_k - \lambda_*}\right)\left(\sum_{k \in K'} (\lambda_k - \lambda_*) c_k^2\right)
= \frac{a_{k_1}^2}{\lambda_* - \lambda_{k_1}} \sum_{k \in K'} (\lambda_k - \lambda_*) c_k^2.
$$
両辺に $\frac{\lambda_* - \lambda_{k_1}}{a_{k_1}^2} > 0$ を掛けて整理すれば
$$
\sum_{k \in K_{\mathrm{odd}}} (\lambda_k - \lambda_*) c_k^2 \ge 0
$$
を得る。$\frac{a_k}{\sqrt{\lambda_k - \lambda_*}} > 0$（$\forall k \in K'$）であるから、等号成立の必要十分条件は、ある定数 $\gamma \in \mathbb{R}$ が存在してすべての $k \in K'$ に対し
$$
\sqrt{\lambda_k - \lambda_*}\, c_k = \gamma \frac{a_k}{\sqrt{\lambda_k - \lambda_*}} \iff c_k = \gamma \frac{a_k}{\lambda_k - \lambda_*}
$$
が成り立つことである。このとき制約条件より
$$
a_{k_1} c_{k_1} = -\gamma \sum_{k \in K'} \frac{a_k^2}{\lambda_k - \lambda_*} = -\gamma \frac{a_{k_1}^2}{\lambda_* - \lambda_{k_1}} = \gamma \frac{a_{k_1}^2}{\lambda_{k_1} - \lambda_*},
$$
すなわち $c_{k_1} = \gamma \frac{a_{k_1}}{\lambda_{k_1} - \lambda_*}$ も従う。ステップ 2 で求めた $g_{\omega_*(t)}$ のフーリエ係数は $d_k = -\lambda_* \frac{a_k}{\lambda_k - \lambda_*}$（$k \in K_{\mathrm{odd}}$）、$d_k = 0$（$k \in K_{\mathrm{even}}$）であるから、$\alpha = -\gamma/\lambda_*$ とおけば、等号成立は $c_{\mathrm{odd}} = \alpha\, d_{\mathrm{odd}}$ と同値である。$\square$

---

#### ステップ4：$\lambda_*(t)$ と $\lambda_{\mathrm{even}}(t)$ の比較、および $t_0$ の存在・一意性
各 $t > 0$ について $\omega_*(t)$ と $\omega_{\mathrm{even}}(t) = \frac{2\pi}{L}$ を比較する。

1. **$0 < t < 2$ のとき：**
   - $0 < t \le 1$：$\omega_*(t) \in \left(\frac{\pi}{2}, \pi\right)$ かつ $\omega_{\mathrm{even}}(t) = \pi$。
   - $1 < t < 2$：$\omega_*(t) \in \left(\frac{\pi}{2}, \frac{\pi}{t}\right)$ かつ $\frac{\pi}{t} < \pi = \omega_{\mathrm{even}}(t)$。
   いずれの場合も $\lambda_*(t) < \lambda_{\mathrm{even}}(t)$ である。

2. **$t = 2$ のとき：**
   $\lambda_1^{\mathrm{odd}} = \lambda_2^{\mathrm{odd}} = \frac{\pi^2}{4}$ であり、それ以外のすべての固有値（奇数・偶数とも）は $\pi^2$ 以上である。

3. **$2 < t \le 4$ のとき：**
   $\omega_*(t) \in \left(\frac{\pi}{t}, \frac{\pi}{2}\right)$ である一方、$\omega_{\mathrm{even}}(t) = \frac{2\pi}{t} \ge \frac{\pi}{2}$。したがって $\omega_*(t) < \frac{\pi}{2} \le \omega_{\mathrm{even}}(t)$、すなわち $\lambda_*(t) < \lambda_{\mathrm{even}}(t)$ である。

4. **$t > 4$ のとき：**
   $\omega_1^{\mathrm{odd}} = \frac{\pi}{t}$ かつ $\omega_2^{\mathrm{odd}} = \min\left\{\frac{\pi}{2}, \frac{3\pi}{t}\right\} > \frac{2\pi}{t} = \omega_{\mathrm{even}}(t)$ であるから、$\omega_{\mathrm{even}}(t) \in I(t)$ が成り立つ。$G_t$ は $I(t)$ 上狭義単調増加で $G_t(\omega_*(t)) = 0$ であるから、$\omega_*(t)$ と $\omega_{\mathrm{even}}(t)$ の大小関係は $G_t\!\left(\frac{2\pi}{t}\right)$ の符号で決まる。

   $\theta := \frac{\pi}{t} \in \left(0, \frac{\pi}{4}\right)$ とおくと、$\tan\left(\frac{2\pi}{t}\cdot\frac{t}{2}\right) = \tan\pi = 0$ より
   $$
   G_t\!\left(\frac{2\pi}{t}\right) = 2\tan\theta + 2\tan(2\theta) - (3 + t)\frac{2\pi}{t} = 2\bigl(\tan\theta + \tan(2\theta) - 3\theta - \pi\bigr).
   $$
   そこで $h(\theta) := \tan\theta + \tan(2\theta) - 3\theta - \pi$（$\theta \in \left(0, \frac{\pi}{4}\right)$）と定義すると、
   $$
   h'(\theta) = \sec^2\theta + 2\sec^2(2\theta) - 3 = \tan^2\theta + 2\tan^2(2\theta) > 0 \quad \left(0 < \theta < \frac{\pi}{4}\right)
   $$
   より $h$ は狭義単調増加である。また、
   $$
   \lim_{\theta \downarrow 0} h(\theta) = -\pi < 0, \qquad \lim_{\theta \uparrow \pi/4} h(\theta) = +\infty
   $$
   であるから、$h(\theta) = 0$ は $\left(0, \frac{\pi}{4}\right)$ 内にただ一つの解 $\theta_0$ をもつ。さらに $\pi > 3$ より $\left(\frac{4}{\sqrt{3}}\right)^2 = \frac{16}{3} < 9 < \left(\frac{9}{2}\right)^2 < \left(\frac{3\pi}{2}\right)^2$ であるから、
   $$
   h\!\left(\frac{\pi}{6}\right) = \frac{1}{\sqrt{3}} + \sqrt{3} - \frac{\pi}{2} - \pi = \frac{4}{\sqrt{3}} - \frac{3\pi}{2} < 0.
   $$
   よって $\theta_0 \in \left(\frac{\pi}{6}, \frac{\pi}{4}\right)$ であり、$t_0 := \frac{\pi}{\theta_0} \in (4, 6)$ が定まる。$t$ と $\theta = \pi/t$ は反比例するため、次の 3 ケースに分かれる。
   - **$4 < t < t_0$：** $\theta > \theta_0 \implies G_t\!\left(\frac{2\pi}{t}\right) = 2h(\theta) > 0 = G_t(\omega_*(t)) \implies \omega_*(t) < \omega_{\mathrm{even}}(t)$、すなわち $\lambda_*(t) < \lambda_{\mathrm{even}}(t)$。
   - **$t = t_0$：** $\theta = \theta_0 \implies G_{t_0}\!\left(\frac{2\pi}{t_0}\right) = 2h(\theta_0) = 0 \implies \omega_*(t_0) = \frac{2\pi}{t_0} = \omega_{\mathrm{even}}(t_0)$、すなわち $\lambda_*(t_0) = \lambda_{\mathrm{even}}(t_0) = \frac{4\pi^2}{t_0^2}$。
   - **$t > t_0$：** $\theta < \theta_0 \implies G_t\!\left(\frac{2\pi}{t}\right) = 2h(\theta) < 0 = G_t(\omega_*(t)) \implies \omega_*(t) > \omega_{\mathrm{even}}(t)$、すなわち $\lambda_*(t) > \lambda_{\mathrm{even}}(t)$。

なお、$2 < t_0 < 6$ なので、$2 < t < t_0$ における区間 $I(t)$ は $\left(\frac{\pi}{t}, \frac{\pi}{2}\right)$ であり、これは $J(t)$ と一致する。

---

#### ステップ5：(1), (2), (3) の結論
以上の評価を任意の $c \in \mathcal{C}$ に適用する。

- **ケース 1：$0 < t < t_0$ かつ $t \ne 2$（$\lambda_*(t) < \lambda_{\mathrm{even}}(t)$）**
  補題より
  $$
  \sum_{k \in K} (\lambda_k - \lambda_*(t)) c_k^2 = \sum_{k \in K_{\mathrm{odd}}} (\lambda_k - \lambda_*(t)) c_k^2 + \sum_{k \in K_{\mathrm{even}}} (\lambda_k - \lambda_*(t)) c_k^2 \ge 0.
  $$
  $\lambda_k - \lambda_*(t) \ge \lambda_{\mathrm{even}}(t) - \lambda_*(t) > 0$（$\forall k \in K_{\mathrm{even}}$）であるから、等号は $c_k = 0$（$\forall k \in K_{\mathrm{even}}$）かつ $c_{\mathrm{odd}} = \alpha\, d_{\mathrm{odd}}$（$\alpha \in \mathbb{R}$）のときに限り成立する。ステップ 2 で $d_k = 0$（$\forall k \in K_{\mathrm{even}}$）を確認したため、これは $f = \alpha\, g^*(t)$ と同値である。$g^*(t) \ne 0$（$d_k \ne 0$ for $k \in K_{\mathrm{odd}}$）かつ $g^*(t)$ は制約を満たすから、$\Lambda(t) = \omega_*(t)^2$ であり、最小化関数は $\alpha\, g^*(t)$（$\alpha \ne 0$）、$\dim M(t) = 1$。

- **ケース 2：$t = 2$**
  $\lambda_k \ge \frac{\pi^2}{4}$（$\forall k \in K$）であり、等号は $k \in \{(2,1), (3,1)\}$ に限る。よって
  $$
  \sum_{k \in K} \left(\lambda_k - \frac{\pi^2}{4}\right) c_k^2 \ge 0
  $$
  であり、等号は $c_k = 0$（$k \notin \{(2,1), (3,1)\}$）のときに限る。この下で積分和制約は $a_{2,1} c_{2,1} + a_{3,1} c_{3,1} = \frac{4}{\pi}(c_{2,1} + c_{3,1}) = 0$、すなわち $c_{3,1} = -c_{2,1}$ となる。したがって $\Lambda(2) = \frac{\pi^2}{4}$ であり、最小化関数は $\alpha\left(0, \sin\frac{\pi x}{2}, -\sin\frac{\pi x}{2}\right)$（$\alpha \ne 0$）、$\dim M(2) = 1$。

- **ケース 3：$t = t_0$（$\lambda_*(t_0) = \lambda_{\mathrm{even}}(t_0) = \frac{4\pi^2}{t_0^2}$）**
  $k \in K_{\mathrm{even}}$ に対して $\lambda_k - \lambda_*(t_0) \ge 0$ であり、等号は $k = (3, 2)$ のみに限る。補題より
  $$
  \sum_{k \in K} (\lambda_k - \lambda_*(t_0)) c_k^2 \ge 0
  $$
  であり、等号は $c_{\mathrm{odd}} = \alpha\, d_{\mathrm{odd}}$（$\alpha \in \mathbb{R}$）かつ $c_k = 0$（$\forall k \in K_{\mathrm{even}} \setminus \{(3, 2)\}$）のときに限り成立する（$c_{3,2}$ は任意）。ステップ 2 により $g^*(t_0) = g_{\omega_*(t_0)}$ の偶数モード係数はすべて $0$ であり（$g_3^*(x) = 1 - \frac{\cos(\frac{2\pi}{t_0}(x - t_0/2))}{\cos\pi} = 1 - \cos\frac{2\pi x}{t_0}$）、$(3, 2)$ モードに対応する関数は $e(t_0) = \left(0, 0, \sin\frac{2\pi x}{t_0}\right)$ である。両者は非零かつ $L^2$ 直交する（$g^*(t_0)$ は奇数モードのみ、$e(t_0)$ は偶数モードのみを含む）ので線形独立である。よって $\Lambda(t_0) = \frac{4\pi^2}{t_0^2}$ であり、最小化関数は $\alpha\, g^*(t_0) + \beta\, e(t_0)$（$(\alpha, \beta) \ne (0,0)$）、$\dim M(t_0) = 2$。

- **ケース 4：$t > t_0$（$\lambda_*(t) > \lambda_{\mathrm{even}}(t) = \frac{4\pi^2}{t^2}$）**
  補題と $k \in K_{\mathrm{even}}$ に対する $\lambda_k \ge \lambda_{\mathrm{even}}(t)$ を用いると、
  $$
  \sum_{k \in K} (\lambda_k - \lambda_{\mathrm{even}}(t)) c_k^2
  = \sum_{k \in K_{\mathrm{odd}}} (\lambda_k - \lambda_*(t)) c_k^2
  + (\lambda_*(t) - \lambda_{\mathrm{even}}(t))\sum_{k \in K_{\mathrm{odd}}} c_k^2
  + \sum_{k \in K_{\mathrm{even}}} (\lambda_k - \lambda_{\mathrm{even}}(t)) c_k^2 \ge 0.
  $$
  3つの項はいずれも非負であり、$\lambda_*(t) - \lambda_{\mathrm{even}}(t) > 0$ より等号成立は $c_k = 0$（$\forall k \in K_{\mathrm{odd}}$）かつ $c_k = 0$（$\forall k \in K_{\mathrm{even}} \setminus \{(3, 2)\}$）と同値である。したがって $\Lambda(t) = \frac{4\pi^2}{t^2}$ であり、最小化関数は $\beta\, e(t)$（$\beta \ne 0$）、$\dim M(t) = 1$。

最後に (3) を確認する。ステップ 4 と上記の結果より：
- $0 < t < t_0$ かつ $t \ne 2$ では $\Lambda(t) = \lambda_*(t) < \lambda_{\mathrm{even}}(t) = \frac{4\pi^2}{L^2}$。
- $t = 2$ では $\Lambda(2) = \frac{\pi^2}{4} < \pi^2 = \frac{4\pi^2}{L^2}$。
- $t \ge t_0$ では $t > 4 > 2$ より $L = t$ であり、$\Lambda(t) = \frac{4\pi^2}{t^2} = \frac{4\pi^2}{L^2}$。

したがって、$\Lambda(t) = \frac{4\pi^2}{L^2}$ が成り立つための必要十分条件は $t \ge t_0$ である。以上で (1), (2), (3) のすべてが証明された。$\blacksquare$

### FM5_P1 — Response B

### 最終解答

$I_1 = (0,1),\ I_2 = (0,2),\ I_3 = (0,t)$ の長さを $\ell_1 = 1,\ \ell_2 = 2,\ \ell_3 = t$ とし、実数値関数空間 $V = H_0^1(0,1) \times H_0^1(0,2) \times H_0^1(0,t)$ を考える（複素数値の場合も $|f_i|^2$ と読み替えれば、最小値および最小化空間の複素次元は同一である）。

補助関数 $F_t(\omega)$ と $g(t)$ を次で定義する：
$$F_t(\omega) := \sum_{i=1}^3 \left(\frac{2}{\omega}\tan\left(\frac{\omega\ell_i}{2}\right) - \ell_i\right) = \frac{2}{\omega}\left(\tan\frac{\omega}{2} + \tan\omega + \tan\frac{\omega t}{2}\right) - (3+t),$$
$$g(t) := F_t\left(\frac{2\pi}{t}\right) = \frac{t}{\pi}\left(\tan\frac{\pi}{t} + \tan\frac{2\pi}{t}\right) - (3+t) \quad (t > 4).$$
方程式 $g(t) = 0$ は区間 $(4, \infty)$ 上にただ1つの解 $t_0$ をもち、$\frac{9}{2} < t_0 < 5$ を満たす。

また、各 $t \in (0, 2) \cup (2, t_0)$ に対し、方程式 $F_t(\omega) = 0$ は以下の各開区間上にただ1つの解 $\omega^*(t)$ をもつ：
- $0 < t \le 1$ のとき $\omega^*(t) \in \left(\frac{\pi}{2},\, \pi\right)$、
- $1 < t < 2$ のとき $\omega^*(t) \in \left(\frac{\pi}{2},\, \frac{\pi}{t}\right)$、
- $2 < t \le 4$ のとき $\omega^*(t) \in \left(\frac{\pi}{t},\, \frac{\pi}{2}\right)$、
- $4 < t < t_0$ のとき $\omega^*(t) \in \left(\frac{\pi}{t},\, \frac{2\pi}{t}\right)$。

（まとめると $0 < t < 2$ のとき $\left(\frac{\pi}{2}, \min\left\{\pi, \frac{\pi}{t}\right\}\right)$、$2 < t < t_0$ のとき $\left(\frac{\pi}{t}, \min\left\{\frac{\pi}{2}, \frac{2\pi}{t}\right\}\right)$。）

#### (1) $\Lambda(t)$ の厳密な値
$$\Lambda(t) = \begin{cases} (\omega^*(t))^2 & (0 < t < 2), \\[4pt] \dfrac{\pi^2}{4} & (t = 2), \\[8pt] (\omega^*(t))^2 & (2 < t < t_0), \\[6pt] \dfrac{4\pi^2}{t^2} & (t \ge t_0). \end{cases}$$

#### (2) 最小化関数全体と最小化空間の次元
$\Lambda(t)$ を達成する最小化関数全体は $M(t) \setminus \{0\}$ であり、最小化空間 $M(t)$ とその次元 $\dim M(t)$ は以下の通りである。ここで $\omega > 0$ かつ $\omega\ell_i \notin (2\mathbb{Z}+1)\pi$（$i=1,2,3$）に対して、関数組 $u^{(\omega)} = (u_1^{(\omega)}, u_2^{(\omega)}, u_3^{(\omega)}) \in V$ を
$$u_i^{(\omega)}(x) := \frac{\cos\bigl(\omega(x - \ell_i/2)\bigr)}{\cos(\omega\ell_i/2)} - 1 \quad (x \in (0, \ell_i),\ i = 1, 2, 3)$$
で定める。

- **$t \in (0, 2) \cup (2, t_0)$ のとき**: $\dim M(t) = 1$、
  $$M(t) = \bigl\{\, c\, u^{(\omega^*(t))} : c \in \mathbb{R} \,\bigr\}.$$
- **$t = 2$ のとき**: $\dim M(2) = 1$、
  $$M(2) = \left\{\, c \left(0,\; \sin\frac{\pi x}{2},\; -\sin\frac{\pi x}{2}\right) : c \in \mathbb{R} \,\right\}.$$
- **$t = t_0$ のとき**: $\dim M(t_0) = 2$、$\omega_0 := \frac{2\pi}{t_0}$ とおくと
  $$M(t_0) = \bigl\{\, a\, u^{(\omega_0)} + b\, e^{(t_0)} : a, b \in \mathbb{R} \,\bigr\},$$
  ただし
  $$u^{(\omega_0)}(x) = \left(\frac{\cos\bigl(\omega_0(x - 1/2)\bigr)}{\cos(\omega_0/2)} - 1,\; \frac{\cos\bigl(\omega_0(x - 1)\bigr)}{\cos\omega_0} - 1,\; \cos(\omega_0 x) - 1\right),$$
  $$e^{(t_0)}(x) = \bigl(0,\; 0,\; \sin(\omega_0 x)\bigr).$$
- **$t > t_0$ のとき**: $\dim M(t) = 1$、
  $$M(t) = \left\{\, c \left(0,\; 0,\; \sin\frac{2\pi x}{t}\right) : c \in \mathbb{R} \,\right\}.$$

#### (3) $\Lambda(t) = 4\pi^2 / L^2$ が成り立つ必要十分条件
$$t \ge t_0$$
（ただし $t_0$ は $g(t) = \frac{t}{\pi}\left(\tan\frac{\pi}{t} + \tan\frac{2\pi}{t}\right) - (3+t) = 0$ の $(4, \infty)$ 上の唯一解であり、$\frac{9}{2} < t_0 < 5$ を満たす）。

---

### 完全な証明

記号として、
$$\Phi(f) := \sum_{i=1}^3 \int_0^{\ell_i} f_i(x)\,dx, \qquad W := \{f \in V : \Phi(f) = 0\},$$
$$\|f\|_{L^2}^2 := \sum_{i=1}^3 \int_0^{\ell_i} f_i(x)^2\,dx, \qquad \|f'\|_{L^2}^2 := \sum_{i=1}^3 \int_0^{\ell_i} (f_i'(x))^2\,dx,$$
および $\lambda \in \mathbb{R}$ に対し $Q_\lambda(f) := \|f'\|_{L^2}^2 - \lambda\|f\|_{L^2}^2$ と定める。また $L = \max\{1, 2, t\} = \max\{2, t\}$ である。

#### 第1段階：フーリエ正弦展開による表現
各 $i \in \{1, 2, 3\}$ に対し、$L^2(0, \ell_i)$ の完全正規直交基底を
$$\phi_{i,n}(x) := \sqrt{\frac{2}{\ell_i}}\sin\left(\frac{n\pi x}{\ell_i}\right), \qquad \lambda_{i,n} := \left(\frac{n\pi}{\ell_i}\right)^2 \qquad (n = 1, 2, \dots)$$
とする。$f = (f_1, f_2, f_3) \in V$ の展開係数を $a_{i,n} := \int_0^{\ell_i} f_i(x)\phi_{i,n}(x)\,dx$ とおく。

$f_i \in H_0^1(0, \ell_i)$ は $[0, \ell_i]$ 上で絶対連続かつ $f_i(0) = f_i(\ell_i) = 0$, $f_i' \in L^2(0, \ell_i)$ を満たすため、部分積分により、$L^2(0, \ell_i)$ の完全正規直交余弦基底 $\left\{\frac{1}{\sqrt{\ell_i}}\right\} \cup \left\{\sqrt{\frac{2}{\ell_i}}\cos\left(\frac{n\pi x}{\ell_i}\right)\right\}_{n=1}^\infty$ に対する $f_i'$ の係数は
$$\int_0^{\ell_i} f_i'(x)\frac{1}{\sqrt{\ell_i}}\,dx = \frac{f_i(\ell_i) - f_i(0)}{\sqrt{\ell_i}} = 0,$$
$$\int_0^{\ell_i} f_i'(x)\sqrt{\frac{2}{\ell_i}}\cos\left(\frac{n\pi x}{\ell_i}\right)dx = \frac{n\pi}{\ell_i}\int_0^{\ell_i} f_i(x)\sqrt{\frac{2}{\ell_i}}\sin\left(\frac{n\pi x}{\ell_i}\right)dx = \sqrt{\lambda_{i,n}}\, a_{i,n} \quad (n \ge 1)$$
となる。パーセバルの等式から
$$\|f\|_{L^2}^2 = \sum_{i=1}^3 \sum_{n=1}^\infty a_{i,n}^2, \qquad \|f'\|_{L^2}^2 = \sum_{i=1}^3 \sum_{n=1}^\infty \lambda_{i,n} a_{i,n}^2$$
が成り立ち、特に任意の $\lambda \in \mathbb{R}$ に対して
$$Q_\lambda(f) = \sum_{i=1}^3 \sum_{n=1}^\infty (\lambda_{i,n} - \lambda) a_{i,n}^2$$
である。また、定数関数 $1$ の $(0, \ell_i)$ 上のフーリエ正弦係数は
$$c_{i,n} := \int_0^{\ell_i} \phi_{i,n}(x)\,dx = \frac{\sqrt{2\ell_i}}{n\pi}\bigl(1 - (-1)^n\bigr) = \begin{cases} \dfrac{2\sqrt{2\ell_i}}{n\pi} & (n \text{ が奇数}), \\[6pt] 0 & (n \text{ が偶数}) \end{cases}$$
であり、$\sum_{n=1}^\infty c_{i,n}^2 = \|1\|_{L^2(0,\ell_i)}^2 = \ell_i < \infty$ と $\sum_{n=1}^\infty a_{i,n}^2 < \infty$ により、パーセバルの等式から制約条件は
$$\Phi(f) = \sum_{i=1}^3 \sum_{n\text{ odd}} c_{i,n} a_{i,n} = 0$$
と同値である（右辺の級数は絶対収束する）。

#### 第2段階：関数 $F_t(\omega)$ のフーリエ表示と根の存在・一意性・存在区間

**補題 1.** $\omega > 0$ とし、$\lambda = \omega^2$ とおく。$\omega\ell_i \notin (2\mathbb{Z}+1)\pi$（$i = 1, 2, 3$）が成り立つとき、$u^{(\omega)} = (u_1^{(\omega)}, u_2^{(\omega)}, u_3^{(\omega)})$ を
$$u_i^{(\omega)}(x) := \frac{\cos\bigl(\omega(x - \ell_i/2)\bigr)}{\cos(\omega\ell_i/2)} - 1 \quad (x \in [0, \ell_i])$$
で定義すると、$u^{(\omega)} \in V \setminus \{0\}$ であり、次の2つが成り立つ：
1. 各 $i \in \{1, 2, 3\}$ と $n \ge 1$ に対し、
   $$\int_0^{\ell_i} u_i^{(\omega)}(x)\phi_{i,n}(x)\,dx = \begin{cases} \dfrac{\lambda c_{i,n}}{\lambda_{i,n} - \lambda} & (n \text{ が奇数}), \\[6pt] 0 & (n \text{ が偶数}). \end{cases}$$
2. $F_t(\omega) = \Phi(u^{(\omega)}) = \lambda \displaystyle\sum_{i=1}^3 \sum_{n\text{ odd}} \frac{c_{i,n}^2}{\lambda_{i,n} - \lambda}$（級数は絶対収束する）。

*証明.* 仮定より $\cos(\omega\ell_i/2) \neq 0$ であり、$u_i^{(\omega)} \in C^\infty([0, \ell_i])$ かつ $u_i^{(\omega)}(0) = u_i^{(\omega)}(\ell_i) = 0$ を満たすので $u^{(\omega)} \in V$ である。さらに微分計算から
$$-(u_i^{(\omega)})''(x) = \omega^2 \frac{\cos\bigl(\omega(x - \ell_i/2)\bigr)}{\cos(\omega\ell_i/2)} = \lambda u_i^{(\omega)}(x) + \lambda.$$
$u_i^{(\omega)}, \phi_{i,n}$ がともに両端で $0$ であるから、2回の部分積分により
$$(\lambda_{i,n} - \lambda)\int_0^{\ell_i} u_i^{(\omega)}\phi_{i,n}\,dx = \int_0^{\ell_i} u_i^{(\omega)}(-\phi_{i,n}'' - \lambda\phi_{i,n})\,dx = \int_0^{\ell_i} (-(u_i^{(\omega)})'' - \lambda u_i^{(\omega)})\phi_{i,n}\,dx = \lambda c_{i,n}.$$
- $n$ が奇数のときは $\omega\ell_i \notin (2\mathbb{Z}+1)\pi$ より $\lambda_{i,n} \neq \lambda$ なので、両辺を $\lambda_{i,n} - \lambda$ で割って $\int_0^{\ell_i} u_i^{(\omega)}\phi_{i,n}\,dx = \frac{\lambda c_{i,n}}{\lambda_{i,n} - \lambda}$ を得る（特に $n=1$ のとき非零なので $u^{(\omega)} \not\equiv 0$）。
- $n$ が偶数のときは $c_{i,n} = 0$ である。$\lambda_{i,n} \neq \lambda$ なら直ちに $\int_0^{\ell_i} u_i^{(\omega)}\phi_{i,n}\,dx = 0$。$\lambda_{i,n} = \lambda$ のときも、$u_i^{(\omega)}(\ell_i - x) = u_i^{(\omega)}(x)$（区間中央に関して偶対称）かつ $\phi_{i,n}(\ell_i - x) = -\phi_{i,n}(x)$（奇対称）であるから、やはり $\int_0^{\ell_i} u_i^{(\omega)}\phi_{i,n}\,dx = 0$ である。

これで (1) が示された。次に直接積分から
$$\int_0^{\ell_i} u_i^{(\omega)}(x)\,dx = \left[\frac{\sin\bigl(\omega(x - \ell_i/2)\bigr)}{\omega\cos(\omega\ell_i/2)} - x\right]_0^{\ell_i} = \frac{2}{\omega}\tan\left(\frac{\omega\ell_i}{2}\right) - \ell_i$$
なので $\Phi(u^{(\omega)}) = F_t(\omega)$ である。一方、パーセバルの等式と (1) により
$$\Phi(u^{(\omega)}) = \sum_{i=1}^3 \sum_{n\text{ odd}} c_{i,n}\int_0^{\ell_i} u_i^{(\omega)}\phi_{i,n}\,dx = \lambda \sum_{i=1}^3 \sum_{n\text{ odd}} \frac{c_{i,n}^2}{\lambda_{i,n} - \lambda}$$
となり、(2) を得る。なお $c_{i,n}^2 = \frac{8\ell_i}{(n\pi)^2}$ かつ $\lambda_{i,n} = \left(\frac{n\pi}{\ell_i}\right)^2$ より一般項は $O(n^{-4})$ であり、級数は絶対収束する。 $\square$

**補題 2（単調性と $t_0$ の決定）.**
1. $h(z) := \frac{\tan z}{z} - 1$ は、定義域 $D = \{z > 0 : \cos z \neq 0\}$ の各連結成分上で狭義単調増加である。したがって
   $$F_t(\omega) = \sum_{i=1}^3 \ell_i\, h\left(\frac{\omega\ell_i}{2}\right)$$
   は、極 $\left\{\frac{n\pi}{\ell_i} : i \in \{1,2,3\},\ n \text{ odd}\right\}$ を除いた各開区間上で狭義単調増加である。
2. 関数 $g(t) := F_t\left(\frac{2\pi}{t}\right) = \frac{t}{\pi}\left(\tan\frac{\pi}{t} + \tan\frac{2\pi}{t}\right) - (3+t)$ は区間 $(4, \infty)$ 上で連続かつ狭義単調減少であり、$g(t) = 0$ は $(4, \infty)$ 上にただ1つの解 $t_0$ をもつ。さらに $\frac{9}{2} < t_0 < 5$ が成り立つ。

*証明.* (1) $z \in D$ において
$$h'(z) = \frac{z/\cos^2 z - \tan z}{z^2} = \frac{2z - \sin(2z)}{2z^2\cos^2 z} > 0$$
（任意の $y > 0$ に対し $\sin y < y$ が成り立つため）。よって $h$ は $D$ の各連結成分上で狭義単調増加であり、正定数倍の和である $F_t(\omega)$ も各連続区間上で狭義単調増加である。

(2) $t > 4$ において $\theta := \frac{\pi}{t} \in \left(0, \frac{\pi}{4}\right)$ とおくと、$2\theta \in \left(0, \frac{\pi}{2}\right)$ であり $\tan\pi = 0$ より
$$g(t) = \frac{\tan\theta}{\theta} + 2\frac{\tan(2\theta)}{2\theta} - 3 - \frac{\pi}{\theta} = h(\theta) + 2h(2\theta) - \frac{\pi}{\theta}.$$
(1) より $\theta \mapsto h(\theta)$ と $\theta \mapsto 2h(2\theta)$ はともに $\left(0, \frac{\pi}{4}\right)$ 上で連続かつ狭義単調増加であり、$\theta \mapsto -\frac{\pi}{\theta}$ も微分 $\frac{\pi}{\theta^2} > 0$ より狭義単調増加である。$\theta = \frac{\pi}{t}$ は $t$ に関して狭義単調減少であるから、$g(t)$ は $(4, \infty)$ 上で連続かつ狭義単調減少である。

次に $g\left(\frac{9}{2}\right) > 0$ を示す。$x := \frac{\pi}{18} \in \left(0, \frac{\pi}{2}\right)$ とおく。$\pi < \frac{22}{7}$ より $x < \frac{11}{63} < \frac{7}{40} < \frac{1}{2}$。初等不等式 $0 < \sin x < x$ および $\cos x > 1 - \frac{x^2}{2}$（$\frac{d}{dx}(\cos x - 1 + \frac{x^2}{2}) = x - \sin x > 0$ による）を用いると、
$$\cos x > 1 - \frac{1}{2}\left(\frac{1}{2}\right)^2 = \frac{7}{8} > 0 \implies \tan\frac{\pi}{18} = \frac{\sin x}{\cos x} < \frac{7/40}{7/8} = \frac{1}{5},$$
よって $\tan\frac{4\pi}{9} = \frac{1}{\tan(\pi/18)} > 5$。また $\tan\frac{2\pi}{9} > \frac{2\pi}{9}$ であるから、$\pi < \frac{22}{7}$ を用いて
$$g\left(\frac{9}{2}\right) = \frac{9}{2\pi}\left(\tan\frac{2\pi}{9} + \tan\frac{4\pi}{9}\right) - \frac{15}{2} > \frac{9}{2\pi}\left(\frac{2\pi}{9} + 5\right) - \frac{15}{2} = \frac{45}{2\pi} - \frac{13}{2} > \frac{45 \cdot 7}{44} - \frac{13}{2} = \frac{29}{44} > 0.$$

続いて $g(5) < 0$ を示す。$\alpha := \frac{\pi}{5} \in \left(0, \frac{\pi}{4}\right)$ とおくと $\sin(2\alpha) = \sin(\pi - 3\alpha) = \sin(3\alpha)$ より $2\sin\alpha\cos\alpha = \sin\alpha(3 - 4\sin^2\alpha) = \sin\alpha(4\cos^2\alpha - 1)$。$\sin\alpha > 0,\ \cos\alpha > 0$ より $4\cos^2\alpha - 2\cos\alpha - 1 = 0$ を解いて $\cos\alpha = \frac{1+\sqrt{5}}{4}$。さらに $\cos(2\alpha) = 2\cos^2\alpha - 1 = \frac{\sqrt{5}-1}{4}$。これらから
$$\tan^2\alpha = \frac{1}{\cos^2\alpha} - 1 = \frac{16}{6+2\sqrt{5}} - 1 = \frac{8}{3+\sqrt{5}} - 1 = 5 - 2\sqrt{5},$$
$$\tan^2(2\alpha) = \frac{1}{\cos^2(2\alpha)} - 1 = \frac{16}{6-2\sqrt{5}} - 1 = \frac{8}{3-\sqrt{5}} - 1 = 5 + 2\sqrt{5}.$$
$\tan\alpha > 0,\ \tan(2\alpha) > 0$ かつ $\sqrt{5} < 3$ より
$$\bigl(\tan\alpha + \tan(2\alpha)\bigr)^2 = 10 + 2\sqrt{(5-2\sqrt{5})(5+2\sqrt{5})} = 10 + 2\sqrt{5} < 10 + 6 = 16,$$
すなわち $\tan\frac{\pi}{5} + \tan\frac{2\pi}{5} < 4$。$\pi > 3$ を用いて
$$g(5) = \frac{5}{\pi}\left(\tan\frac{\pi}{5} + \tan\frac{2\pi}{5}\right) - 8 < \frac{20}{3} - 8 = -\frac{4}{3} < 0.$$

中間値の定理と $g$ の狭義単調減少性により、$g(t) = 0$ は $(4, \infty)$ 上にただ1つの解 $t_0$ をもち、$\frac{9}{2} < t_0 < 5$ を満たす。 $\square$

**補題 3（$\omega^*(t)$ の存在・一意性・存在区間）.**
$t \in (0, 2) \cup (2, t_0)$ に対し、開区間 $J_t$ を
$$J_t := \begin{cases} \left(\dfrac{\pi}{2},\, \pi\right) & (0 < t \le 1), \\[8pt] \left(\dfrac{\pi}{2},\, \dfrac{\pi}{t}\right) & (1 < t < 2), \\[8pt] \left(\dfrac{\pi}{t},\, \dfrac{\pi}{2}\right) & (2 < t \le 4), \\[8pt] \left(\dfrac{\pi}{t},\, \dfrac{2\pi}{t}\right) & (4 < t < t_0) \end{cases}$$
と定める。このとき $F_t$ は $J_t$ 上で連続かつ狭義単調増加であり、$F_t(\omega) = 0$ は $J_t$ 上にただ1つの解 $\omega^*(t)$ をもつ。

*証明.* 補題 2(1) より、$J_t$ が $F_t$ の極を含まないことと、$J_t$ の左端極限が $-\infty$、右端極限が正（または $+\infty$）であることを確認すればよい。
- **$0 < t \le 1$**: $\omega \in (\frac{\pi}{2}, \pi)$ のとき $\frac{\omega}{2} \in (\frac{\pi}{4}, \frac{\pi}{2})$, $\omega \in (\frac{\pi}{2}, \pi)$, $\frac{\omega t}{2} \in (\frac{\pi t}{4}, \frac{\pi t}{2}) \subset (0, \frac{\pi}{2})$ なので極を含まない。$\omega \to \frac{\pi}{2}^+$ で $\tan\omega \to -\infty$（他の2項は有限）ゆえ $F_t(\omega) \to -\infty$。$\omega \to \pi^-$ で $\tan\frac{\omega}{2} \to +\infty$, $\tan\omega \to 0$, $\tan\frac{\omega t}{2}$ は $t<1$ で有限かつ $t=1$ で $+\infty$ ゆえ $F_t(\omega) \to +\infty$。
- **$1 < t < 2$**: $\omega \in (\frac{\pi}{2}, \frac{\pi}{t})$ のとき $\frac{\omega}{2} \in (\frac{\pi}{4}, \frac{\pi}{2t}) \subset (0, \frac{\pi}{2})$, $\omega \in (\frac{\pi}{2}, \frac{\pi}{t}) \subset (\frac{\pi}{2}, \pi)$, $\frac{\omega t}{2} \in (\frac{\pi t}{4}, \frac{\pi}{2}) \subset (0, \frac{\pi}{2})$ なので極を含まない。$\omega \to \frac{\pi}{2}^+$ で $\tan\omega \to -\infty$ ゆえ $F_t(\omega) \to -\infty$、$\omega \to (\frac{\pi}{t})^-$ で $\tan\frac{\omega t}{2} \to +\infty$ ゆえ $F_t(\omega) \to +\infty$。
- **$2 < t \le 4$**: $\omega \in (\frac{\pi}{t}, \frac{\pi}{2})$ のとき $\frac{\omega}{2} \in (\frac{\pi}{2t}, \frac{\pi}{4}) \subset (0, \frac{\pi}{4})$, $\omega \in (\frac{\pi}{t}, \frac{\pi}{2})$, $\frac{\omega t}{2} \in (\frac{\pi}{2}, \frac{\pi t}{4}) \subset (\frac{\pi}{2}, \pi)$ なので極を含まない。$\omega \to (\frac{\pi}{t})^+$ で $\tan\frac{\omega t}{2} \to -\infty$ ゆえ $F_t(\omega) \to -\infty$。$\omega \to \frac{\pi}{2}^-$ で $\tan\omega \to +\infty$, $\tan\frac{\omega}{2} \to 1$, $\tan\frac{\omega t}{2}$ は $t<4$ で有限かつ $t=4$ で $0$ ゆえ $F_t(\omega) \to +\infty$。
- **$4 < t < t_0$**: $\frac{2\pi}{t} < \frac{\pi}{2}$ なので、直前の場合と同様 $J_t = (\frac{\pi}{t}, \frac{2\pi}{t})$ は極を含まず $\lim_{\omega \to (\pi/t)^+} F_t(\omega) = -\infty$。また補題 2(2) より $F_t\left(\frac{2\pi}{t}\right) = g(t) > g(t_0) = 0$ である。

いずれの場合も中間値の定理と狭義単調増加性から、$F_t(\omega) = 0$ は $J_t$ 上にただ1つの解 $\omega^*(t)$ をもつ。 $\square$

#### 第3段階：(1) および (2) の証明

##### ケース A：$t = 2$
$\lambda = \frac{\pi^2}{4}$ とおく。このとき $\lambda_{2,1} = \lambda_{3,1} = \frac{\pi^2}{4} = \lambda$ であり、他のすべての $(i, n)$ に対して $\lambda_{i,n} \ge \pi^2 > \lambda$ である。したがって任意の $f \in W$ に対し
$$Q_\lambda(f) = \sum_{(i,n) \notin \{(2,1),(3,1)\}} (\lambda_{i,n} - \lambda) a_{i,n}^2 \ge 0.$$
等号 $Q_\lambda(f) = 0$ が成り立つ必要十分条件は、$(i,n) \notin \{(2,1),(3,1)\}$ で $a_{i,n} = 0$ が成り立つことである。さらに $\Phi(f) = 0$ と $c_{2,1} = c_{3,1} = \frac{4}{\pi}$ から $a_{2,1} + a_{3,1} = 0$ が必要十分である。すなわち $M(2)$ は
$$f(x) = c\left(0,\; \sin\frac{\pi x}{2},\; -\sin\frac{\pi x}{2}\right) \quad (c \in \mathbb{R})$$
全体からなる1次元線形空間である。非零元が存在するので $\Lambda(2) = \frac{\pi^2}{4}$ が達成され、最小化関数全体は $M(2) \setminus \{0\}$ である。

##### ケース B：$t \neq 2$（一括証明）
各 $t \neq 2$ に対して、$\omega > 0$（$\lambda = \omega^2$）および添字 $i_0 \in \{2, 3\}$ を次のように設定する：
- $0 < t < 2$：$\omega = \omega^*(t) \in J_t$, $i_0 = 2$。
- $2 < t < t_0$：$\omega = \omega^*(t) \in J_t$, $i_0 = 3$。
- $t = t_0$：$\omega = \omega_0 := \frac{2\pi}{t_0}$, $i_0 = 3$。
- $t > t_0$：$\omega = \frac{2\pi}{t}$, $i_0 = 3$。

このとき、すべてのケースに共通して以下の性質 (P1)–(P4) が成り立つことを確認する：

- **(P1) $\omega\ell_i \notin (2\mathbb{Z}+1)\pi$（$i=1,2,3$）**：
  - $0 < t < 2$：$\omega\ell_1 \in (\frac{\pi}{2}, \pi)$、$\omega\ell_2 \in (\pi, 2\pi)$、$\omega\ell_3 \in (\frac{\pi t}{2}, \min\{\pi t, \pi\}) \subset (0, \pi)$。
  - $2 < t < t_0$：$\omega\ell_1 \in (\frac{\pi}{t}, \frac{\pi}{2}) \subset (0, \frac{\pi}{2})$、$\omega\ell_2 \in (\frac{2\pi}{t}, \pi) \subset (0, \pi)$、$\omega\ell_3 \in (\pi, 2\pi)$。
  - $t \ge t_0$（$t_0 > 4$）：$\omega\ell_1 = \frac{2\pi}{t} \in (0, \frac{\pi}{2})$、$\omega\ell_2 = \frac{4\pi}{t} \in (0, \pi)$、$\omega\ell_3 = 2\pi$。
  したがって常に補題 1 が適用できる。

- **(P2) $F_t(\omega) \le 0$（等号は $t \le t_0$ のとき、厳密不等号は $t > t_0$ のとき）**：
  - $t \in (0,2)\cup(2,t_0)$ では補題 3 より $F_t(\omega^*(t)) = 0$。
  - $t = t_0$ では補題 2(2) より $F_{t_0}(\omega_0) = g(t_0) = 0$。
  - $t > t_0$ では補題 2(2) より $F_t(\frac{2\pi}{t}) = g(t) < g(t_0) = 0$。

- **(P3) 負の固有値差のモードは $(i_0, 1)$ のみ1個だけ**：
  - $0 < t < 2$：$\lambda_{2,1} = \frac{\pi^2}{4} < \omega^2 < \min\left\{\pi^2, \frac{\pi^2}{t^2}\right\} \le \lambda_{i,n}$（$(i,n) \neq (2,1)$）。
  - $2 < t < t_0$：$\lambda_{3,1} = \frac{\pi^2}{t^2} < \omega^2 < \min\left\{\frac{\pi^2}{4}, \frac{4\pi^2}{t^2}\right\} \le \lambda_{i,n}$（$(i,n) \neq (3,1)$）。
  - $t \ge t_0$（$t_0 > 4$）：$\lambda_{3,1} = \frac{\pi^2}{t^2} < \omega^2 = \frac{4\pi^2}{t^2} = \lambda_{3,2} < \min\left\{\frac{\pi^2}{4}, \frac{9\pi^2}{t^2}\right\} \le \lambda_{i,n}$（$(i,n) \notin \{(3,1), (3,2)\}$）。

- **(P4) $\lambda_{i,n} = \lambda$ を満たすモードの集合 $E_t$**：
  $$E_t = \begin{cases} \emptyset & (t \in (0,2) \cup (2,t_0)), \\ \{(3,2)\} & (t \ge t_0). \end{cases}$$

いま $S' := \{(i,n) : i \in \{1,2,3\},\ n \text{ odd},\ (i,n) \neq (i_0, 1)\}$ とおく。(P3) より、すべての $(i,n) \in S'$ で $\lambda_{i,n} - \lambda > 0$ である。また補題 1(2) より
$$\sum_{(i,n) \in S'} \frac{c_{i,n}^2}{\lambda_{i,n} - \lambda} = \frac{F_t(\omega)}{\lambda} - \frac{c_{i_0,1}^2}{\lambda_{i_0,1} - \lambda} = \frac{F_t(\omega)}{\lambda} + \frac{c_{i_0,1}^2}{\lambda - \lambda_{i_0,1}}.$$
左辺の各項は正なので左辺は厳密に正であり、(P2) より
$$0 < \sum_{(i,n) \in S'} \frac{c_{i,n}^2}{\lambda_{i,n} - \lambda} \le \frac{c_{i_0,1}^2}{\lambda - \lambda_{i_0,1}} \tag{$\ast$}$$
が成り立つ（等号は $F_t(\omega) = 0$ すなわち $t \le t_0$ のときのみ）。

任意の $f \in W$ に対し、制約 $\Phi(f) = 0$ は $-c_{i_0,1}a_{i_0,1} = \sum_{(i,n)\in S'} c_{i,n}a_{i,n}$ と書ける。コーシー・シュワルツの不等式（$\sum_{S'} \frac{c_{i,n}^2}{\lambda_{i,n}-\lambda} < \infty$ かつ $\sum_{S'} (\lambda_{i,n}-\lambda)a_{i,n}^2 \le \|f'\|_{L^2}^2 < \infty$）と ($\ast$) を用いると、
$$\begin{aligned}
c_{i_0,1}^2 a_{i_0,1}^2
&= \left(\sum_{(i,n) \in S'} \frac{c_{i,n}}{\sqrt{\lambda_{i,n}-\lambda}} \cdot \sqrt{\lambda_{i,n}-\lambda}\, a_{i,n}\right)^2 \\
&\le \left(\sum_{(i,n) \in S'} \frac{c_{i,n}^2}{\lambda_{i,n}-\lambda}\right) \left(\sum_{(i,n) \in S'} (\lambda_{i,n}-\lambda)a_{i,n}^2\right) \\
&\le \frac{c_{i_0,1}^2}{\lambda - \lambda_{i_0,1}} \sum_{(i,n) \in S'} (\lambda_{i,n}-\lambda)a_{i,n}^2.
\end{aligned} \tag{$\ast\ast$}$$
両辺に $\frac{\lambda - \lambda_{i_0,1}}{c_{i_0,1}^2} > 0$ を掛ければ、
$$(\lambda - \lambda_{i_0,1})a_{i_0,1}^2 \le \sum_{(i,n) \in S'} (\lambda_{i,n}-\lambda)a_{i,n}^2.$$
したがって
$$Q_\lambda(f) = \sum_{i=1}^3 \sum_{n\text{ even}} (\lambda_{i,n}-\lambda)a_{i,n}^2 + \left(\sum_{(i,n)\in S'} (\lambda_{i,n}-\lambda)a_{i,n}^2 - (\lambda - \lambda_{i_0,1})a_{i_0,1}^2\right) \ge 0$$
がすべての $f \in W$ に対して成り立つ。すなわち $f \in W \setminus \{0\}$ に対して $R(f) \ge \lambda$ である。

続いて等号条件 $Q_\lambda(f) = 0$ を調べる。$Q_\lambda(f) = 0$ が成り立つ必要十分条件は、
- (E1) $E_t$ に属さないすべての偶数モード $(i,n)$ で $a_{i,n} = 0$、かつ
- (E2) ($\ast\ast$) の2つの不等号がともに等号になること

である。

1. **$t \in (0, 2) \cup (2, t_0]$ のとき**: $F_t(\omega) = 0$ なので ($\ast$) は等号で成り立つ。よって (E2) はコーシー・シュワルツの等号条件、すなわち「ある $\kappa \in \mathbb{R}$ が存在して、すべての $(i,n) \in S'$ に対し $a_{i,n} = \frac{\kappa c_{i,n}}{\lambda_{i,n}-\lambda}$」と同値である。このとき制約 $-c_{i_0,1}a_{i_0,1} = \sum_{S'} c_{i,n}a_{i,n}$ と ($\ast$) の等号により
   $$-c_{i_0,1}a_{i_0,1} = \kappa \sum_{(i,n)\in S'} \frac{c_{i,n}^2}{\lambda_{i,n}-\lambda} = \kappa\frac{c_{i_0,1}^2}{\lambda - \lambda_{i_0,1}} \implies a_{i_0,1} = \frac{\kappa c_{i_0,1}}{\lambda_{i_0,1}-\lambda}.$$
   補題 1(1) および基底 $\{\phi_{i,n}\}$ の完全性により、$a := \kappa/\lambda$ とおくと、(E1)(E2) を満たす $f \in W$ は
   - $t \in (0, 2) \cup (2, t_0)$（$E_t = \emptyset$）のとき $f = a\, u^{(\omega^*(t))}$（$a \in \mathbb{R}$）全体。補題 1 より $u^{(\omega^*(t))} \in W \setminus \{0\}$ なので $\dim M(t) = 1$、$\Lambda(t) = (\omega^*(t))^2$。
   - $t = t_0$（$E_{t_0} = \{(3,2)\}$）のとき $f = a\, u^{(\omega_0)} + b\, e^{(t_0)}$（$a, b \in \mathbb{R}$）全体（ただし $e^{(t_0)}(x) = (0, 0, \sin(\omega_0 x))$、$\omega_0 = \frac{2\pi}{t_0}$）。なお $u_3^{(\omega_0)}(x) = \frac{\cos(\omega_0 x - \pi)}{\cos\pi} - 1 = \cos(\omega_0 x) - 1$ である。$u^{(\omega_0)}, e^{(t_0)}$ はともに $W \setminus \{0\}$ に属し、補題 1(1) より $\langle u^{(\omega_0)}, e^{(t_0)}\rangle_{L^2} = 0$ であるから線形独立である。よって $\dim M(t_0) = 2$、$\Lambda(t_0) = \omega_0^2 = \frac{4\pi^2}{t_0^2}$。

   逆にこれらの関数は (E1)(E2) を満たすため $Q_\lambda(f) = 0$ となり、確かに最小値を達成する。

2. **$t > t_0$ のとき**: ($\ast$) が厳密不等号であるため、($\ast\ast$) の第2の不等号が等号となるには $\sum_{S'} (\lambda_{i,n}-\lambda)a_{i,n}^2 = 0$ が必須である。すべての $(i,n) \in S'$ で $\lambda_{i,n} > \lambda$ だから、これはすべての $(i,n) \in S'$ で $a_{i,n} = 0$ を強制し、さらに $\Phi(f) = 0$ と $c_{3,1} > 0$ から $a_{3,1} = 0$ も強制される。逆に $a_{i,n} = 0$（全奇数 $n$）なら ($\ast\ast$) の両辺は $0$ で等号となる。よって (E1)(E2) と $E_t = \{(3,2)\}$ より、$M(t)$ は
   $$f(x) = c\left(0,\; 0,\; \sin\frac{2\pi x}{t}\right) \quad (c \in \mathbb{R})$$
   全体からなる1次元線形空間である。非零元は $W \setminus \{0\}$ に属して $Q_\lambda(f) = 0$ を達成するので $\Lambda(t) = \frac{4\pi^2}{t^2}$ である。

以上で (1) および (2) がすべて証明された。

#### 第4段階：(3) の証明
$L = \max\{1, 2, t\} = \max\{2, t\}$ であるから、$\frac{2\pi}{L}$ の値は $t \le 2$ で $\pi$、$t > 2$ で $\frac{2\pi}{t}$ である。(1) の結果と補題 3 の存在区間を比較する：
- $0 < t \le 1$：$\sqrt{\Lambda(t)} = \omega^*(t) \in \left(\frac{\pi}{2}, \pi\right)$ より $\sqrt{\Lambda(t)} < \pi = \frac{2\pi}{L}$。
- $1 < t < 2$：$\sqrt{\Lambda(t)} = \omega^*(t) \in \left(\frac{\pi}{2}, \frac{\pi}{t}\right)$ かつ $\frac{\pi}{t} < \pi$ より $\sqrt{\Lambda(t)} < \pi = \frac{2\pi}{L}$。
- $t = 2$：$\sqrt{\Lambda(2)} = \frac{\pi}{2} < \pi = \frac{2\pi}{L}$。
- $2 < t \le 4$：$\sqrt{\Lambda(t)} = \omega^*(t) \in \left(\frac{\pi}{t}, \frac{\pi}{2}\right)$ かつ $\frac{\pi}{2} \le \frac{2\pi}{t}$ より $\sqrt{\Lambda(t)} < \frac{2\pi}{t} = \frac{2\pi}{L}$。
- $4 < t < t_0$：$\sqrt{\Lambda(t)} = \omega^*(t) \in \left(\frac{\pi}{t}, \frac{2\pi}{t}\right)$ より $\sqrt{\Lambda(t)} < \frac{2\pi}{t} = \frac{2\pi}{L}$。
- $t \ge t_0$：$t_0 > 4 > 2$ より $L = t$ であり、$\Lambda(t) = \frac{4\pi^2}{t^2} = \frac{4\pi^2}{L^2}$。

したがって、$\Lambda(t) = \frac{4\pi^2}{L^2}$ が成り立つための必要十分条件は $t \ge t_0$ である。 $\blacksquare$

---

【出力形式】日本語のMarkdownで、チャット本文に直接出力してください（ファイル生成・Canvas出力は不要）。
