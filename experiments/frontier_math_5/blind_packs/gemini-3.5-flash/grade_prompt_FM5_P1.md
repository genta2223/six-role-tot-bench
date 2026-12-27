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

正の実数 $t > 0$ に対し、$\ell_1 = 1, \ell_2 = 2, \ell_3 = t$ および $L = \max\{1, 2, t\} = \max\{2, t\}$ とおく。
また、方程式
$$ \tan x + \tan(2x) - 3x = \pi $$
の開区間 $\left(0, \frac{\pi}{4}\right)$ における唯一の実根を $x^*$ とし、$t^* = \frac{\pi}{x^*} > 4$ とする。

#### (1) $\Lambda(t)$ の値
$\Lambda(t)$ は以下のように与えられる：

1. **$0 < t < t^*$ のとき：**
   $$ \Lambda(t) = \omega_0(t)^2 $$
   ここで $\omega_0(t)$ は超越方程式
   $$ F(\omega) \equiv \sum_{i=1}^3 \left( \tan\frac{\omega \ell_i}{2} - \frac{\omega \ell_i}{2} \right) = 0 $$
   の最小の正の実根である。根 $\omega_0(t)$ は以下の開区間内に唯一存在する：
   - $0 < t \le 2$ のとき: $\omega_0(t) \in \left( \frac{\pi}{2}, \frac{\pi}{\max\{1, t\}} \right)$
   - $2 < t \le 4$ のとき: $\omega_0(t) \in \left( \frac{\pi}{t}, \frac{\pi}{2} \right)$
   - $4 < t < t^*$ のとき: $\omega_0(t) \in \left( \frac{\pi}{t}, \frac{2\pi}{t} \right)$

2. **$t \ge t^*$ のとき：**
   $$ \Lambda(t) = \frac{4\pi^2}{L^2} = \frac{4\pi^2}{t^2} $$

---

#### (2) 最小化関数全体と最小化空間の次元

最小化関数全体 $\mathcal{M}(t)$ およびゼロ関数を加えた最小化空間 $V(t) = \mathcal{M}(t) \cup \{0\}$ の次元 $\dim V(t)$ は以下の通りに分類される。

1. **$0 < t < t^*$ のとき：**
   $\dim V(t) = 1$ であり、$\mathcal{M}(t) = \{ C f^{(0)} \mid C \in \mathbb{R} \setminus \{0\} \}$。
   ここで $f^{(0)} = (f_1^{(0)}, f_2^{(0)}, f_3^{(0)})$ は
   $$ f_i^{(0)}(x) = \frac{1}{\cos\frac{\omega_0 \ell_i}{2}} \left[ \cos\left( \omega_0 x - \frac{\omega_0 \ell_i}{2} \right) - \cos\frac{\omega_0 \ell_i}{2} \right] \quad (i=1, 2, 3) $$
   （ただし $\omega_0 = \omega_0(t)$）。

2. **$t > t^*$ のとき：**
   $\dim V(t) = 1$ であり、$\mathcal{M}(t) = \{ C f^{(1)} \mid C \in \mathbb{R} \setminus \{0\} \}$。
   ここで $f^{(1)} = (0, \, 0, \, \sin\frac{2\pi x}{t})$。

3. **$t = t^*$ のとき：**
   $\dim V(t) = 2$ であり、$\mathcal{M}(t) = \{ C_1 f^{(1)} + C_2 f^{(2)} \mid (C_1, C_2) \neq (0, 0) \}$。
   ここで $f^{(1)} = (0, \, 0, \, \sin\frac{2\pi x}{t^*})$ であり、
   $f^{(2)} = (f_1^{(2)}, f_2^{(2)}, f_3^{(2)})$ は
   $$ \begin{cases}
   f_1^{(2)}(x) = \frac{1}{\cos(\pi/t^*)} \left[ \cos\left( \frac{2\pi x}{t^*} - \frac{\pi}{t^*} \right) - \cos\frac{\pi}{t^*} \right] \\
   f_2^{(2)}(x) = \frac{1}{\cos(2\pi/t^*)} \left[ \cos\left( \frac{2\pi x}{t^*} - \frac{2\pi}{t^*} \right) - \cos\frac{2\pi}{t^*} \right] \\
   f_3^{(2)}(x) = 1 - \cos\frac{2\pi x}{t^*}
   \end{cases} $$

---

#### (3) $\Lambda(t) = \frac{4\pi^2}{L^2}$ が成り立つための必要十分条件
必要十分条件は **$t \ge t^*$** である。

---

### 完全な証明

#### Step 1: 変分構造と変分方程式の導出
ヒールベルト空間 $H = H_0^1(0, 1) \times H_0^1(0, 2) \times H_0^1(0, t)$ に内積
$$ \langle f, g \rangle_H = \sum_{i=1}^3 \int_0^{\ell_i} f_i'(x) g_i'(x) \, dx $$
を定義する。ポアンカレの不等式より、このノルム $\|f\|_H = \sqrt{\langle f, f \rangle_H}$ は $H$ 上の標準的ノルムと同値である。
また、$L^2$ 内積を $\langle f, g \rangle_{L^2} = \sum_{i=1}^3 \int_0^{\ell_i} f_i(x) g_i(x) \, dx$ とおく。
線形制約
$$ K = \left\{ f \in H \; \middle| \; \sum_{i=1}^3 \int_0^{\ell_i} f_i(x) \, dx = 0 \right\} $$
は $H$ の閉部分空間である。変分問題は $K \setminus \{0\}$ 上で
$$ \Lambda(t) = \inf_{f \in K \setminus \{0\}} \frac{\|f\|_H^2}{\|f\|_{L^2}^2} $$
を求めることに帰着される。

$H$ から $L^2$ への埋め込みのコンパクト性（Rellich–Kondrachovの定理）および $K$ の閉性より、下限 $\Lambda(t) > 0$ は存在し、$K$ 内の最小化関数によって達成される。
最小化元 $f \in K \setminus \{0\}$ に対し、ラグランジュ未定乗数法を適用すると、実数 $\lambda = \Lambda(t) > 0$ および $\mu \in \mathbb{R}$ が存在して、任意の $\psi = (\psi_1, \psi_2, \psi_3) \in H$ に対し
$$ \sum_{i=1}^3 \int_0^{\ell_i} f_i'(x) \psi_i'(x) \, dx - \lambda \sum_{i=1}^3 \int_0^{\ell_i} f_i(x) \psi_i(x) \, dx - \mu \sum_{i=1}^3 \int_0^{\ell_i} \psi_i(x) \, dx = 0 $$
が成り立ち、各区間 $(0, \ell_i)$ 上で微分方程式
$$ -f_i''(x) - \lambda f_i(x) = \mu \quad (x \in (0, \ell_i)), \quad f_i(0) = f_i(\ell_i) = 0 \quad (i=1, 2, 3) \tag{1} $$
が得られる。

---

#### Step 2: 未定乗数 $\mu = 0$ のケースの解析
$\mu = 0$ のとき、(1) は標準的な Dirichlet 固有値問題 $-f_i'' = \lambda f_i$ となる。
固有値の候補は $\lambda = \left(\frac{k_i \pi}{\ell_i}\right)^2$ ($k_i \in \mathbb{N}$) であり、対応する固有関数は $\sin\left(\frac{k_i \pi x}{\ell_i}\right)$ である。
制約 $\int_0^{\ell_i} f_i(x) \, dx = 0$ を満たすためには、
$$ \int_0^{\ell_i} \sin\left(\frac{k_i \pi x}{\ell_i}\right) dx = \frac{\ell_i}{k_i \pi} (1 - (-1)^{k_i}) = 0 $$
より $k_i$ が偶数（$k_i \in 2\mathbb{N}$）でなければならない。
したがって、$\mu = 0$ における最小の実現可能固有値は $k_i = 2$ のときであり、
$$ \lambda = \frac{4\pi^2}{\ell_i^2} $$
となる。すべての $i \in \{1, 2, 3\}$ に渡る最小値は $\ell_i = L = \max\{1, 2, t\}$ となるインデックスにおいて達成され、その値は
$$ \lambda_{\mu=0} = \frac{4\pi^2}{L^2} $$
である。このとき、$\ell_i = L$ である成分のみ $f_i(x) = \sin\frac{2\pi x}{L}$ とし、他の成分を $0$ とすれば制約を満たす。したがって、常に $\Lambda(t) \le \frac{4\pi^2}{L^2}$ である。

---

#### Step 3: 未定乗数 $\mu \neq 0$ のケースと超越方程式
$\mu \neq 0$ とする。$\omega = \sqrt{\lambda} > 0$ とおくと、(1) の一般解は
$$ f_i(x) = A_i \cos(\omega x) + B_i \sin(\omega x) - \frac{\mu}{\omega^2} $$
境界条件 $f_i(0) = 0$ より $A_i = \frac{\mu}{\omega^2}$。
よって $f_i(x) = \frac{\mu}{\omega^2} (\cos(\omega x) - 1) + B_i \sin(\omega x)$。
さらに $f_i(\ell_i) = 0$ より、$\sin(\omega \ell_i) \neq 0$（すなわち $\omega \ell_i \notin \pi \mathbb{Z}$）のもとで
$$ B_i = \frac{\mu}{\omega^2} \frac{1 - \cos(\omega \ell_i)}{\sin(\omega \ell_i)} = \frac{\mu}{\omega^2} \tan\frac{\omega \ell_i}{2} $$
が得られ、$f_i(x)$ は
$$ f_i(x) = \frac{\mu}{\omega^2} \left[ \cos(\omega x) - 1 + \tan\frac{\omega \ell_i}{2} \sin(\omega x) \right] $$
と表される。この積分の値を計算すると：
$$ \int_0^{\ell_i} f_i(x) \, dx = \frac{\mu}{\omega^3} \left( 2 \tan\frac{\omega \ell_i}{2} - \omega \ell_i \right) $$
制約 $\sum_{i=1}^3 \int_0^{\ell_i} f_i(x) \, dx = 0$ に代入し、$\mu \neq 0$ で割ると、超越方程式
$$ F(\omega) \equiv \sum_{i=1}^3 \left( \tan\frac{\omega \ell_i}{2} - \frac{\omega \ell_i}{2} \right) = 0 \tag{2} $$
を得る。

---

#### Step 4: 超越方程式 $F(\omega) = 0$ の最小正根 $\omega_0(t)$ の存在と一意性
$F(\omega)$ の不連続点（極）は $\omega = \frac{(2k+1)\pi}{\ell_i}$ ($k \in \mathbb{N}_0$) である。
極でない $\omega$ における $F(\omega)$ の微分は
$$ F'(\omega) = \sum_{i=1}^3 \frac{\ell_i}{2} \left( \sec^2\frac{\omega \ell_i}{2} - 1 \right) = \sum_{i=1}^3 \frac{\ell_i}{2} \tan^2\frac{\omega \ell_i}{2} $$
であり、$\tan\frac{\omega \ell_i}{2} \neq 0$ となる点では常に $F'(\omega) > 0$ である。ゆえに $F(\omega)$ は各連続区間で**厳密に単調増加**である。

最小の極は $\omega_1 = \frac{\pi}{L}$ である。
1. 区間 $(0, \omega_1)$ において、すべての $i$ について $0 < \frac{\omega \ell_i}{2} < \frac{\pi}{2}$ である。関数 $g(y) = \tan y - y$ は $y \in (0, \pi/2)$ で $g'(y) = \tan^2 y > 0, g(0) = 0$ より正である。したがって $(0, \omega_1)$ では $F(\omega) > 0$ となり解は存在しない。
2. 2番目に小さい極を $\omega_2$ とする：
   $$ \omega_2 = \min \left( \left\{ \frac{\pi}{\ell_i} \;\middle|\; \ell_i < L \right\} \cup \left\{ \frac{3\pi}{L} \right\} \right) $$
   開区間 $(\omega_1, \omega_2)$ を考える。
   - $\omega \to \omega_1^+$ のとき、$\ell_i = L$ なるインデックス $i$ で $\frac{\omega \ell_i}{2} \to (\pi/2)^+$ となるため $\tan\frac{\omega \ell_i}{2} \to -\infty$。他項は有限であるから $\lim_{\omega \to \omega_1^+} F(\omega) = -\infty$。
   - $\omega \to \omega_2^-$ のとき、$\omega_2$ の定義より少なくとも一つのインデックスで $\frac{\omega \ell_i}{2}$ が $(\text{奇数})\pi/2^-$ に近づき、$\tan\frac{\omega \ell_i}{2} \to +\infty$。他項は下から押さえられるため $\lim_{\omega \to \omega_2^-} F(\omega) = +\infty$。

中間値の定理と連続区間での厳密単調増加性より、$(\omega_1, \omega_2)$ 内に $F(\omega) = 0$ の最小の正根 $\omega_0(t)$ が**唯一存在する**。

---

#### Step 5: $\omega_0(t)$ と $\frac{2\pi}{L}$ の大小関係および臨界値 $t^*$ の決定
$\mu=0$ 由来の固有値 $\frac{4\pi^2}{L^2}$（すなわち $\omega = \frac{2\pi}{L}$）と、$\mu \neq 0$ 由来の最小固有値 $\omega_0(t)^2$ を比較するため、$F\left(\frac{2\pi}{L}\right)$ の符号を調べる。

$F(\omega)$ は $(\omega_1, \omega_2)$ で厳密単調増加であるから、$\frac{2\pi}{L} \in (\omega_1, \omega_2)$ のとき：
- $F\left(\frac{2\pi}{L}\right) > 0 \iff \omega_0(t) < \frac{2\pi}{L}$
- $F\left(\frac{2\pi}{L}\right) = 0 \iff \omega_0(t) = \frac{2\pi}{L}$
- $F\left(\frac{2\pi}{L}\right) < 0 \iff \omega_0(t) > \frac{2\pi}{L}$

パラメータ $t > 0$ で場合分けをする。

**ケース A: $0 < t \le 4$ のとき**
- $0 < t \le 2$ のとき、$L = 2$。$\omega_1 = \pi/2$。$\omega_2 = \frac{\pi}{\max\{1, t\}} \le \pi = \frac{2\pi}{L}$。ゆえに $\omega_0(t) < \omega_2 \le \frac{2\pi}{L}$。
- $2 < t \le 4$ のとき、$L = t$。$\omega_1 = \pi/t$。$\ell_2 = 2$ に対する極は $\pi/2$。$t \le 4 \implies \omega_2 \le \frac{\pi}{2} \le \frac{2\pi}{t} = \frac{2\pi}{L}$。ゆえに $\omega_0(t) < \frac{2\pi}{L}$。

したがって、$0 < t \le 4$ のときは常に $\omega_0(t) < \frac{2\pi}{L}$ であり、$\Lambda(t) = \omega_0(t)^2 < \frac{4\pi^2}{L^2}$。

**ケース B: $t > 4$ のとき**
$L = t > 4$ である。$\ell_1 = 1, \ell_2 = 2, \ell_3 = t$ より、
$\omega_1 = \pi/t$, $\omega_2 = \min(\pi/2, 3\pi/t) > \frac{2\pi}{t}$ となり、$\frac{2\pi}{t} \in (\omega_1, \omega_2)$ である。

$F\left(\frac{2\pi}{t}\right)$ を計算する：
$$ F\left(\frac{2\pi}{t}\right) = \left(\tan\frac{\pi}{t} - \frac{\pi}{t}\right) + \left(\tan\frac{2\pi}{t} - \frac{2\pi}{t}\right) + (\tan\pi - \pi) = \tan\frac{\pi}{t} + \tan\frac{2\pi}{t} - \frac{3\pi}{t} - \pi $$
$x = \frac{\pi}{t} \in \left(0, \frac{\pi}{4}\right)$ とおき、関数 $h(x) = \tan x + \tan(2x) - 3x - \pi$ を定義する。
$x \in \left(0, \frac{\pi}{4}\right)$ において
$$ h'(x) = \sec^2 x + 2\sec^2(2x) - 3 > 1 + 2 - 3 = 0 $$
より $h(x)$ は $\left(0, \frac{\pi}{4}\right)$ で**厳密に単調増加**である。
また、$h(0) = -\pi < 0$ かつ $\lim_{x \to (\pi/4)^-} h(x) = +\infty$ である。
したがって中間値の定理より、$h(x) = 0$ は $\left(0, \frac{\pi}{4}\right)$ に**唯一の実根** $x^*$ を持つ。

$t^* = \frac{\pi}{x^*} > 4$ とおくと：
- $t > t^* \iff x < x^* \implies h(x) < 0 \implies F\left(\frac{2\pi}{t}\right) < 0 \implies \omega_0(t) > \frac{2\pi}{t}$。
  このとき、$\mu \neq 0$ の最小固有値 $\omega_0(t)^2$ は $\frac{4\pi^2}{t^2}$ より大きくなるため、変分最小値は $\mu=0$ から得られる $\Lambda(t) = \frac{4\pi^2}{t^2}$ となる。
- $t = t^* \iff x = x^* \implies F\left(\frac{2\pi}{t^*}\right) = 0 \implies \omega_0(t^*) = \frac{2\pi}{t^*}$。
  このとき $\omega_0(t^*)^2 = \frac{4\pi^2}{(t^*)^2}$ であり、$\Lambda(t^*) = \frac{4\pi^2}{(t^*)^2}$ となる。
- $4 < t < t^* \iff x > x^* \implies h(x) > 0 \implies F\left(\frac{2\pi}{t}\right) > 0 \implies \omega_0(t) < \frac{2\pi}{t}$。
  このとき $\Lambda(t) = \omega_0(t)^2 < \frac{4\pi^2}{t^2}$ となる。

---

#### Step 6: 最小化空間の構造と次元の計算

1. **$0 < t < t^*$ のとき：**
   変分問題の最小値は唯一の最小固有値 $\omega_0(t)^2 < \frac{4\pi^2}{L^2}$ に対応する。
   解は Step 3 の表現で $\mu \neq 0$ に対するものに定数倍の違いを除いて一意に決まる。
   したがって次元は 1 である。

2. **$t > t^*$ のとき：**
   変分問題の最小値は $\lambda = \frac{4\pi^2}{t^2}$ であり、これは $\mu = 0$ に対応する。
   $\lambda = \frac{4\pi^2}{t^2}$ が Dirichlet 固有値となる区間は $\ell_3 = t$ のみである（なぜなら $t > t^* > 4$ より $\frac{4\pi^2}{t^2} < \frac{\pi^2}{4} < \pi^2$ であり、$\ell_1=1, \ell_2=2$ の Dirichlet 固有値 $\pi^2, \pi^2/4$ より厳密に小さいため）。
   したがって $f_1 = f_2 = 0$ であり、$f_3(x) = C \sin\frac{2\pi x}{t}$ のみが最小化関数となる。
   よって次元は 1 である。

3. **$t = t^*$ のとき：**
   $\omega_0(t^*) = \frac{2\pi}{t^*}$ であり、$\mu = 0$ 由来の固有空間と $\mu \neq 0$ 由来の固有空間が同じ固有値 $\lambda = \frac{4\pi^2}{(t^*)^2}$ で交差する。
   - $\mu = 0$ 由来の解: $f^{(1)} = (0, 0, \sin\frac{2\pi x}{t^*})$。
   - $\mu \neq 0$ 由来の解: $f^{(2)} = (f_1^{(2)}, f_2^{(2)}, f_3^{(2)})$
     $$ f_1^{(2)}(x) = \frac{1}{\cos(\pi/t^*)} \left[ \cos\left( \frac{2\pi x}{t^*} - \frac{\pi}{t^*} \right) - \cos\frac{\pi}{t^*} \right] $$
     $$ f_2^{(2)}(x) = \frac{1}{\cos(2\pi/t^*)} \left[ \cos\left( \frac{2\pi x}{t^*} - \frac{2\pi}{t^*} \right) - \cos\frac{2\pi}{t^*} \right] $$
     $$ f_3^{(2)}(x) = 1 - \cos\frac{2\pi x}{t^*} $$
   $f^{(1)}$ は第1・第2成分が $0$ であるのに対し、$f^{(2)}$ は第1・第2成分が非ゼロであるため、$f^{(1)}$ と $f^{(2)}$ は一次独立である。
   したがって、最小化空間 $V(t^*)$ は $\text{span}\{f^{(1)}, f^{(2)}\}$ となり、次元は 2 である。

---

#### Step 7: 小問 (3) の結論
Step 5 より、$\Lambda(t) = \frac{4\pi^2}{L^2}$ となるための必要十分条件は **$t \ge t^*$** である。

（証明終了）

### FM5_P1 — Response B

### 最終解答

区間長を $\ell_1 = 1, \ell_2 = 2, \ell_3 = t$ とおき、$L = \max\{1, 2, t\} = \max\{2, t\}$ とする。
開区間 $\left(0, \frac{\pi}{4}\right)$ における連続関数
$$ h(x) = \tan x + \tan 2x - 3x - \pi $$
は単調増加であり、$h(x) = 0$ は $\left(0, \frac{\pi}{4}\right)$ 内に唯一の実数根 $x_c$ をもつ。定数 $t_c$ を
$$ t_c = \frac{\pi}{x_c} \quad (\approx 4.832) $$
と定義する。

**(1) $\Lambda(t)$ の値**
- **$0 < t < t_c$ のとき**:
  方程式
  $$ \tan k + \tan 2k + \tan tk = (3+t)k $$
  は開区間 $\left(0, \frac{\pi}{L}\right)$ 内に唯一の正の根 $k(t)$ をもち、
  $$ \Lambda(t) = 4 k(t)^2 $$
  である。
- **$t \ge t_c$ のとき**:
  $$ \Lambda(t) = \frac{4\pi^2}{L^2} = \frac{4\pi^2}{t^2} $$
  である。

**(2) 最小化関数全体および最小化空間の次元**
- **$0 < t < t_c$ のとき**:
  最小化空間の次元は **1** 次元である。
  最小化関数全体は、次で定義される $f = (f_1, f_2, f_3)$ の非ゼロ定数倍 $C f$ ($C \in \mathbb{R} \setminus \{0\}$) 全体である：
  $$ f_i(x) = \frac{\cos(k(t)(2x - \ell_i))}{\cos(k(t)\ell_i)} - 1 \quad (x \in (0, \ell_i), \; i=1,2,3) $$
  ただし $k(t)$ は (1) の唯一根。

- **$t = t_c$ のとき**:
  最小化空間の次元は **2** 次元である。
  基底関数を
  $$ f^{(1)}(x) = \left(0, \, 0, \, \sin\frac{2\pi x}{t_c}\right) $$
  $$ f^{(2)}(x) = \left( \frac{\cos(x_c(2x-1))}{\cos x_c} - 1, \, \frac{\cos(x_c(2x-2))}{\cos 2x_c} - 1, \, \frac{\cos(x_c(2x-t_c))}{\cos(x_c t_c)} - 1 \right) $$
  とするとき、最小化関数全体は
  $$ \{ C_1 f^{(1)} + C_2 f^{(2)} \mid (C_1, C_2) \in \mathbb{R}^2 \setminus \{(0,0)\} \} $$
  である。

- **$t > t_c$ のとき**:
  最小化空間の次元は **1** 次元である。
  最小化関数全体は
  $$ \left\{ \left(0, \, 0, \, C \sin\frac{2\pi x}{t}\right) \;\middle|\; C \in \mathbb{R} \setminus \{0\} \right\} $$
  である。

**(3) $\Lambda(t) = \frac{4\pi^2}{L^2}$ の必要十分条件**
必要十分条件は **$t \ge t_c$** である。

---

### 完全な証明

#### 1. 変分構造とオイラー＝ラグランジュ方程式の導出
レイリー商の最小化問題は、ソボレフ空間 $\mathcal{H} = H_0^1(0,1) \times H_0^1(0,2) \times H_0^1(0,t)$ のもとで、
$$ E(f) = \sum_{i=1}^3 \int_0^{\ell_i} (f_i'(x))^2 dx \longrightarrow \min $$
制約条件：
$$ N(f) = \sum_{i=1}^3 \int_0^{\ell_i} f_i(x)^2 dx = 1, \quad S(f) = \sum_{i=1}^3 \int_0^{\ell_i} f_i(x) dx = 0 $$
として定式化される。Poincaréの不等式より $E(f) \ge \frac{\pi^2}{L^2} N(f) > 0$ であるため、レイリー商の最小値 $\Lambda(t) = \inf \{ R(f) \mid f \in \mathcal{H} \setminus \{0\}, S(f) = 0 \}$ は正の定数として存在する。コンパクト埋め込み定理 $H_0^1(0,\ell_i) \hookrightarrow L^2(0,\ell_i)$ より最小化元 $f \neq 0$ の存在が保証される。

ラグランジュ乗数 $\lambda = \Lambda(t) > 0$ および $2\mu \in \mathbb{R}$ を用いると、最小化元 $f$ は各区間 $I_i = (0, \ell_i)$ で次の境界値問題の弱解であり、楕円型正則性より極めて滑らかな解となる：
$$ -f_i''(x) - \lambda f_i(x) = \mu \quad (x \in (0, \ell_i)), \quad f_i(0) = f_i(\ell_i) = 0 \quad (i=1,2,3) \tag{1} $$

解の構造を乗数 $\mu$ の値によって分類する。

#### 2. 分類解析

##### [ケース A] $\mu = 0$ （斉次モード）
(1) は $-f_i''(x) = \lambda f_i(x)$ となり、非ゼロ解をもつ条件は $\lambda = \left(\frac{m_i \pi}{\ell_i}\right)^2$ ($m_i \in \mathbb{N}$) である。
対応する解は $f_i(x) = A_i \sin\left(\frac{m_i \pi x}{\ell_i}\right)$。
制約 $S(f) = 0$ より、$\sum_{i=1}^3 A_i \frac{\ell_i}{m_i \pi} (1 - (-1)^{m_i}) = 0$。
エネルギーを最小化するモードを探すため、各区間における最小固有値を検討する：
- $m_i$ が奇数のとき、$\int_0^{\ell_i} f_i dx \neq 0$ となり、制約を満たすには他の区間との相殺が必要であるが、偶数モードを用いれば各区間単独で $\int_0^{\ell_i} f_i dx = 0$ を達成できる。
- 各区間における偶数モード（$m_i = 2$）の固有値は $\lambda = \frac{4\pi^2}{\ell_i^2}$ であり、このとき $f_i(x) = A_i \sin\left(\frac{2\pi x}{\ell_i}\right)$ は $\int_0^{\ell_i} f_i dx = 0$ を自動的に満たす。
全区間にわたる $\mu = 0$ での最小固有値は
$$ \lambda_{\text{hom}} = \min\left\{ \frac{4\pi^2}{1^2}, \, \frac{4\pi^2}{2^2}, \, \frac{4\pi^2}{t^2} \right\} = \frac{4\pi^2}{\max\{4, t^2\}} = \frac{4\pi^2}{L^2} $$
であり、対応する関数は $L=t$ （すなわち $t \ge 2$）のとき $f = (0, 0, C \sin\frac{2\pi x}{t})$、 $L=2$ （すなわち $t \le 2$）のとき $f = (0, C \sin\pi x, 0)$ である。

##### [ケース B] $\mu \neq 0$ （非斉次モード）
$k = \frac{\sqrt{\lambda}}{2} > 0$ （すなわち $\lambda = 4k^2$）とおく。
微分方程式 $-f_i'' - 4k^2 f_i = \mu$ で $f_i(0)=f_i(\ell_i)=0$ を満たす解は、$\cos(k\ell_i) \neq 0$ のとき
$$ f_i(x) = \frac{\mu}{4k^2} \left( \frac{\cos(k(2x - \ell_i))}{\cos(k\ell_i)} - 1 \right) $$
と一意に表される。この関数の積分を計算すると、
$$ \int_0^{\ell_i} f_i(x) dx = \frac{\mu}{4k^2} \left( \frac{\tan(k\ell_i)}{k} - \ell_i \right) $$
となる。制約条件 $S(f) = \sum_{i=1}^3 \int_0^{\ell_i} f_i(x) dx = 0$ に代入し、$\frac{\mu}{4k^3} \neq 0$ で除すと、超越方程式
$$ g(k) := \tan k + \tan 2k + \tan tk - (3+t)k = 0 \tag{2} $$
を得る。

#### 3. 超越方程式の解析と相転移の証明

正の実数 $k > 0$ に対する方程式 $g(k) = 0$ の最小根の挙動を調べる。

1. **小規模における挙動**:
   $k \to 0^+$ のとき、$\tan(ak) = ak + \frac{a^3 k^3}{3} + O(k^5)$ より
   $$ g(k) = (1+2+t)k + \frac{1+8+t^3}{3}k^3 + O(k^5) - (3+t)k = \frac{9+t^3}{3}k^3 + O(k^5) > 0 $$
   また、区間 $\left(0, \frac{\pi}{2L}\right)$ では
   $$ g'(k) = \sec^2 k + 2\sec^2 2k + t\sec^2 tk - (3+t) > 1 + 2 + t - (3+t) = 0 $$
   となるため $g(k)$ は厳密に単調増加であり、この区間に根は存在しない。

2. **最初の極と根の存在**:
   $g(k)$ の最小の極は $k = \frac{\pi}{2L}$ である。$k \to \left(\frac{\pi}{2L}\right)^+$ では $g(k) \to -\infty$ である。

3. **$k = \frac{\pi}{L}$ での符号判定と臨界点 $t_c$ の導出**:
   $\mu = 0$ の最小固有値に対応する波数は $k_{\text{hom}} = \frac{\pi}{L}$ である。
   $g\left(\frac{\pi}{L}\right)$ の符号を評価する。
   $t \ge 2$ のとき $L = t$ であり、
   $$ g\left(\frac{\pi}{t}\right) = \tan\left(\frac{\pi}{t}\right) + \tan\left(\frac{2\pi}{t}\right) + \tan(\pi) - (3+t)\frac{\pi}{t} = \tan\left(\frac{\pi}{t}\right) + \tan\left(\frac{2\pi}{t}\right) - \frac{3\pi}{t} - \pi $$
   $x = \frac{\pi}{t}$ とおくと、$t > 2 \iff x \in \left(0, \frac{\pi}{2}\right)$。
   関数 $h(x) = \tan x + \tan 2x - 3x - \pi$ を $x \in \left(0, \frac{\pi}{4}\right)$ で定義すると、
   $$ h'(x) = \sec^2 x + 2\sec^2 2x - 3 > 1 + 2 - 3 = 0 $$
   より $h(x)$ は厳密に単調増加である。
   - $\lim_{x \to 0^+} h(x) = -\pi < 0$
   - $\lim_{x \to (\pi/4)^-} h(x) = +\infty$
   中間値の定理および厳密単調性より、$h(x) = 0$ は区間 $\left(0, \frac{\pi}{4}\right)$ 内に唯一の実数根 $x_c$ をもつ。
   これより $t_c = \frac{\pi}{x_c} > 4$ を定義する。

4. **パラメータ $t$ による領域分け**:
   - **$0 < t < t_c$ のとき**: $x = \frac{\pi}{L} > x_c$ であり、$g\left(\frac{\pi}{L}\right) > 0$ となる。
     $\lim_{k \to (\pi/2L)^+} g(k) = -\infty$ かつ $g\left(\frac{\pi}{L}\right) > 0$ であるから、中間値の定理より $g(k) = 0$ は開区間 $\left(\frac{\pi}{2L}, \frac{\pi}{L}\right)$ 内に少なくとも1つの根をもつ。区間内での $g'(k) > 0$ より根 $k(t)$ は唯一である。
     このとき非斉次モードの固有値は $\lambda_0 = 4k(t)^2 < 4\left(\frac{\pi}{L}\right)^2 = \lambda_{\text{hom}}$ となるため、最小化エネルギーは $\Lambda(t) = 4k(t)^2$ であり、非斉次モードが最小を与える。

   - **$t = t_c$ のとき**: $x = x_c \implies g\left(\frac{\pi}{t_c}\right) = 0$。
     このとき $k(t_c) = \frac{\pi}{t_c} = \frac{\pi}{L}$ であり、非斉次モードの固有値 $4k(t_c)^2$ と斉次モードの固有値 $\frac{4\pi^2}{L^2}$ が完全に一致する。
     最小エネルギーは $\Lambda(t_c) = \frac{4\pi^2}{t_c^2}$ となる。

   - **$t > t_c$ のとき**: $x < x_c \implies g\left(\frac{\pi}{L}\right) < 0$。
     区間 $\left(\frac{\pi}{2L}, \frac{\pi}{L}\right]$ において $g'(k) > 0$ より $g(k) \le g\left(\frac{\pi}{L}\right) < 0$ となり、この区間に根は存在しない。
      $g(k) = 0$ の最小根 $k_0$ は $k_0 > \frac{\pi}{L}$ を満たすため、非斉次モードの固有値は $4k_0^2 > \frac{4\pi^2}{L^2}$ となる。
     したがって、斉次モードの固有値 $\lambda_{\text{hom}} = \frac{4\pi^2}{L^2} = \frac{4\pi^2}{t^2}$ の方が厳密に小さくなり、$\Lambda(t) = \frac{4\pi^2}{L^2}$ となる。

#### 4. 小問のまとめと結論の導出

- **(1) の証明**: 上記の議論により、$\Lambda(t)$ の決定手順が完全に示された。
- **(2) の証明**: 
  - $0 < t < t_c$ では、最小化関数は一意な非斉次解の定数倍のみであり、最小化空間の次元は 1。
  - $t = t_c$ では、斉次解 $f^{(1)} = (0, 0, \sin\frac{2\pi x}{t_c})$ と非斉次解 $f^{(2)}$ （$k = \pi/t_c$）の両方が最小化元となる。$f^{(1)}$ は第3成分が反対称であり、$f^{(2)}$ は各成分が対称関数であるため、これらは線形独立である。よって最小化空間の次元は 2。
  - $t > t_c$ では、斉次解 $f = (0, 0, C \sin\frac{2\pi x}{t})$ のみが最小化元を与え、最小化空間の次元は 1。
- **(3) の証明**:
  $\Lambda(t) = \frac{4\pi^2}{L^2}$ となるのは、$t \ge t_c$ のときに限られることがステップ 3 の分類より示された。

以上により、すべての主張が証明された。 Q.E.D.

---

【出力形式】回答全体を単一のコードブロック（```markdown ... ```）に収めてチャット本文に直接出力してください（ファイル生成・Canvas出力は不要。LaTeXブロック数式は禁止し簡潔なインライン表記とし、スコア表と減点要点のみ全体80行以内で簡潔に出力してください）。
