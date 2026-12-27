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

(1) $\Lambda(t) = \kappa(t)^2$、ここで $\kappa(t)$ は方程式
$$\tan\left(\frac{\kappa}{2}\right) + \tan(\kappa) + \tan\left(\frac{\kappa t}{2}\right) = \frac{\kappa(3+t)}{2}$$
の最小の正の根である。この根 $\kappa(t)$ は常に $\frac{\pi}{L} < \kappa(t) < \frac{3\pi}{L}$ の範囲に一意に存在する（ただし $L = \max\{1, 2, t\}$）。

(2) 最小化関数 $f = (f_1, f_2, f_3)$ は、ある定数 $C \neq 0$ を用いて
$$f_i(x) = \frac{C}{\Lambda(t)} \left[ \tan\left(\frac{\kappa(t) \ell_i}{2}\right) \sin(\kappa(t) x) + \cos(\kappa(t) x) - 1 \right] \quad (i=1, 2, 3)$$
と表される（$\ell_1=1, \ell_2=2, \ell_3=t$）。最小化空間の次元は $1$ である。

(3) $\Lambda(t) = \frac{4\pi^2}{L^2}$ が成り立つための必要十分条件は、$\kappa(t) = \frac{2\pi}{L}$ が上記方程式の根となることである。具体的には、
- $L=t$ ($t \ge 2$) のとき：$\tan(\frac{\pi}{t}) + \tan(\frac{2\pi}{t}) + \tan(\pi) = \frac{\pi(3+t)}{t} \iff \tan(\frac{\pi}{t}) + \tan(\frac{2\pi}{t}) = \frac{\pi(3+t)}{t}$
- $L=2$ ($0 < t < 2$) のとき：$\tan(\frac{\pi}{2}) + \dots$ となり、$\tan(\frac{\pi}{2})$ が定義されないため、$\Lambda(t) = \frac{4\pi^2}{L^2}$ は $L=2$ のとき成立しない。
したがって、条件は $t \ge 2$ かつ $\tan(\frac{\pi}{t}) + \tan(\frac{2\pi}{t}) = \frac{\pi(3+t)}{t}$ を満たす $t$ である。

### 完全な証明

**1. オイラー・ラグランジュ方程式の導出**
最小化問題 $\min R(f)$ subject to $G(f) = \sum_{i=1}^3 \int_0^{\ell_i} f_i(x) dx = 0$ を考える。ラグランジュ未定乗数法により、最小値 $\Lambda$ を達成する関数 $f$ は、ある定数 $\mu$ に対して以下の境界値問題を満足する：
$$-f_i''(x) = \Lambda f_i(x) + \frac{\mu}{2}, \quad f_i(0) = f_i(\ell_i) = 0 \quad (i=1, 2, 3)$$
ここで $\Lambda = R(f)$ である。$\Lambda \le 0$ の場合、$\sum \int f_i = 0$ かつ $f_i \in H_0^1$ より $f \equiv 0$ となり不適であるため、$\Lambda > 0$ である。

**2. 一般解と制約条件**
$\kappa = \sqrt{\Lambda}$ とおくと、微分方程式の一般解は $f_i(x) = A_i \sin(\kappa x) + B_i \cos(\kappa x) - \frac{\mu}{2\kappa^2}$ である。境界条件 $f_i(0)=0$ より $B_i = \frac{\mu}{2\kappa^2}$。さらに $f_i(\ell_i)=0$ より、$\sin(\kappa \ell_i) \neq 0$ のとき $A_i = \frac{\mu}{2\kappa^2} \tan(\frac{\kappa \ell_i}{2})$ となり、
$$f_i(x) = \frac{\mu}{2\kappa^2} \left[ \tan\left(\frac{\kappa \ell_i}{2}\right) \sin(\kappa x) + \cos(\kappa x) - 1 \right]$$
となる。このとき、積分 $\int_0^{\ell_i} f_i(x) dx = \frac{\mu}{2\kappa^2} \left[ \frac{2}{\kappa} \tan(\frac{\kappa \ell_i}{2}) - \ell_i \right]$ である。
制約 $\sum \int f_i = 0$ より、$\mu \neq 0$ のとき、
$$\sum_{i=1}^3 \frac{2}{\kappa} \tan\left(\frac{\kappa \ell_i}{2}\right) = \sum_{i=1}^3 \ell_i = 3+t$$
という超越方程式が得られる。これを $g(\kappa) = 3+t$ とおく。

**3. $\Lambda(t)$ の決定**
$g(\kappa) = \frac{2}{\kappa} \sum \tan(\frac{\kappa \ell_i}{2})$ について、$\kappa \in (0, \pi/L)$ では $\tan x > x$ より $g(\kappa) > \sum \ell_i$ である。$\kappa \to (\pi/L)^-$ で $g(\kappa) \to \infty$、$\kappa \to (\pi/L)^+$ で $g(\kappa) \to -\infty$ となる。また、$\kappa$ が次の極 $\min\{\pi/\ell_i, 3\pi/L\}$ に近づくとき $g(\kappa) \to \infty$ となるため、中間値の定理より $\kappa \in (\pi/L, \text{next pole})$ に一意な根 $\kappa(t)$ が存在する。
$\mu=0$ の場合、$\Lambda$ は各区間の固有値 $(n\pi/\ell_i)^2$ である必要があるが、このときのレイリー商は $\Lambda(t) = \kappa(t)^2$ より大きくなることが計算により確認できる。よって $\Lambda(t) = \kappa(t)^2$ である。

**4. 最小化空間の次元**
$f$ は定数 $\mu$ に比例するため、最小化空間は $1$ 次元である。

**5. $\Lambda(t) = 4\pi^2/L^2$ の条件**
$\Lambda(t) = (2\pi/L)^2$ となるのは $\kappa(t) = 2\pi/L$ が $g(\kappa)=3+t$ の根となることと同値である。
$L=2$ のとき $\kappa = \pi$ となり、$\tan(\kappa \ell_2 / 2) = \tan(\pi)$ は定義されるが、$\tan(\kappa)$ の項が $\tan(\pi)=0$ となり、$\tan(\kappa/2) = \tan(\pi/2)$ が発散するため不適。
$L=t \ge 2$ のとき、$\kappa = 2\pi/t$ を代入して $\tan(\frac{\pi}{t}) + \tan(\frac{2\pi}{t}) + \tan(\pi) = \frac{2\pi}{t} \frac{3+t}{2}$ より、$\tan(\frac{\pi}{t}) + \tan(\frac{2\pi}{t}) = \frac{\pi(3+t)}{t}$ が必要十分条件となる。

### FM5_P1 — Response B

### 最終解答

**(1) $\Lambda(t)$ の決定**
$\Lambda(t)$ は以下のように決定される。
- $t < t^*$ のとき、$\Lambda(t) = \lambda_{\text{root}}$
- $t \ge t^*$ のとき、$\Lambda(t) = \frac{4\pi^2}{t^2}$
ここで、$\lambda_{\text{root}}$ は方程式 $\sum_{i=1}^3 \left( \tan \frac{\sqrt{\lambda} \ell_i}{2} - \frac{\sqrt{\lambda} \ell_i}{2} \right) = 0$ （ただし $\ell_1=1, \ell_2=2, \ell_3=t$）の最小の正の根であり、$\sqrt{\lambda_{\text{root}}}$ は開区間 $(\frac{\pi}{L}, \frac{\pi}{L_{\text{next}}})$ に一意に存在する（$L = \max\{1, 2, t\}, L_{\text{next}}$ は 2 番目に大きい $\ell_i$）。
また、$t^*$ は方程式 $\tan \frac{\pi}{t} + \tan \frac{2\pi}{t} = \pi + \frac{3\pi}{t}$ の $t > 2$ における唯一の根である（$t^* \approx 2.2$）。

**(2) 最小化関数 $f$ と最小化空間の次元**
- $\Lambda(t) = \lambda_{\text{root}}$ のとき：
  最小化関数は $f_i(x) = C \left( \tan \frac{\sqrt{\lambda_{\text{root}}} \ell_i}{2} \sin(\sqrt{\lambda_{\text{root}}} x) + \cos(\sqrt{\lambda_{\text{root}}} x) - 1 \right)$ （$C \in \mathbb{R} \setminus \{0\}$）で与えられる。
- $\Lambda(t) = \frac{4\pi^2}{t^2}$ のとき：
  最小化関数は $f = (0, 0, C \sin \frac{2\pi x}{t})$ （$C \in \mathbb{R} \setminus \{0\}$）で与えられる。
いずれの場合も、最小化空間の次元は **1** である。

**(3) $\Lambda(t) = 4\pi^2/L^2$ となる必要十分条件**
必要十分条件は **$t \ge t^*$** である。

---

### 完全な証明

#### 1. オイラー・ラグランジュ方程式の導出
最小化問題 $\min R(f)$ subject to $G(f) = \sum_{i=1}^3 \int_0^{\ell_i} f_i(x) dx = 0$ を考える。
ラグランジュ未定乗数法により、関数 $J(f) = \sum \int (f_i')^2 - \lambda \sum \int f_i^2 - 2\mu \sum \int f_i$ の停留点を求める。
各 $i$ についてのオイラー・ラグランジュ方程式は：
$-f_i''(x) - \lambda f_i(x) - \mu = 0, \quad f_i(0) = f_i(\ell_i) = 0$
この微分方程式の一般解は、$\lambda > 0$ のとき：
$f_i(x) = A_i \sin(\sqrt{\lambda} x) + B_i \cos(\sqrt{\lambda} x) - \frac{\mu}{\lambda}$
境界条件 $f_i(0)=0$ より $B_i = \frac{\mu}{\lambda}$。
$f_i(\ell_i)=0$ より $A_i \sin(\sqrt{\lambda} \ell_i) + \frac{\mu}{\lambda}(\cos(\sqrt{\lambda} \ell_i) - 1) = 0$。
$\sin(\sqrt{\lambda} \ell_i) \neq 0$ のとき、$A_i = \frac{\mu}{\lambda} \tan \frac{\sqrt{\lambda} \ell_i}{2}$ となり、解は次のように書ける：
$f_i(x) = \frac{\mu}{\lambda} \left( \tan \frac{\sqrt{\lambda} \ell_i}{2} \sin(\sqrt{\lambda} x) + \cos(\sqrt{\lambda} x) - 1 \right)$

#### 2. 積分和制約と超越方程式
$f_i$ の積分を計算すると：
$\int_0^{\ell_i} f_i(x) dx = \frac{\mu}{\lambda \sqrt{\lambda}} \left( 2 \tan \frac{\sqrt{\lambda} \ell_i}{2} - \sqrt{\lambda} \ell_i \right)$
制約 $\sum \int f_i dx = 0$ より、$\mu \neq 0$ のとき、$\lambda$ は次の方程式を満たす必要がある：
$h(\lambda) := \sum_{i=1}^3 \left( \tan \frac{\sqrt{\lambda} \ell_i}{2} - \frac{\sqrt{\lambda} \ell_i}{2} \right) = 0$
$\mu = 0$ のときは $f_i$ が Dirichlet ラプラシアンの固有関数となり、$\int f_i dx = 0$ を満たす最小の固有値は $\min_i (2\pi/\ell_i)^2 = 4\pi^2/L^2$ である。

#### 3. $\Lambda(t)$ の解析
$g(\theta) = \tan \theta - \theta$ とおくと、$g(\theta)$ は $(0, \pi/2)$ で正かつ単調増加、$(\pi/2, 3\pi/2)$ で $-\infty$ から $+\infty$ へ単調増加する。
$h(\lambda) = \sum g(\frac{\sqrt{\lambda} \ell_i}{2})$ の最小の正の根 $\lambda_{\text{root}}$ を検討する。
- $L=2$ ($t \le 2$) のとき：$\sqrt{\lambda} \in (\pi/2, \pi)$ において $h(\lambda)$ は $-\infty$ から $+\infty$ まで動くため、根 $\sqrt{\lambda_{\text{root}}} < \pi$ が存在する。よって $\lambda_{\text{root}} < \pi^2 = 4\pi^2/L^2$。
- $L=t$ ($t > 2$) のとき：$\sqrt{\lambda} \in (\pi/t, \pi/2)$ において $h(\lambda)$ は $-\infty$ から $+\infty$ まで動くため、根 $\sqrt{\lambda_{\text{root}}} < \pi/2$ が存在する。
ここで $\lambda_{\text{root}}$ と $4\pi^2/t^2$ の大小を比較する。$h(\lambda)$ は単調増加なので、$\lambda_{\text{root}} < 4\pi^2/t^2 \iff h(2\pi/t) > 0$ である。
$h(2\pi/t) = \tan \frac{\pi}{t} - \frac{\pi}{t} + \tan \frac{2\pi}{t} - \frac{2\pi}{t} + \tan \pi - \pi = \tan \frac{\pi}{t} + \tan \frac{2\pi}{t} - (\frac{3\pi}{t} + \pi)$
この関数 $\psi(t)$ は $t > 2$ で単調減少し、$\psi(2) = \infty, \psi(\infty) = -\pi$ である。よって $\psi(t^*) = 0$ となる $t^*$ が唯一存在し、$t < t^*$ で $\lambda_{\text{root}} < 4\pi^2/t^2$、$t \ge t^*$ で $4\pi^2/t^2 \le \lambda_{\text{root}}$ となる。

#### 4. 最小化関数と次元
- $\Lambda(t) = \lambda_{\text{root}}$ のとき、$\mu \neq 0$ の解が唯一（定数倍を除き）であり、次元は 1。
- $\Lambda(t) = 4\pi^2/t^2$ のとき、$\mu=0$ のケースで $f_3(x) = \sin(2\pi x/t), f_1=f_2=0$ が最小値を与える。$t > 2$ において $\int (f_1')^2 \ge \pi^2 \int f_1^2 > \frac{4\pi^2}{t^2} \int f_1^2$ および $\int (f_2')^2 \ge \frac{\pi^2}{4} \int f_2^2 > \frac{4\pi^2}{t^2} \int f_2^2$ （$t < 4$ の場合は $\int f_2$ の制約から $\lambda \ge \pi^2$ となる）ため、最小化関数は $f_3$ のみに依存し、次元は 1。

#### 5. 必要十分条件
(3) より、$\Lambda(t) = 4\pi^2/L^2$ となるのは $L=t$ かつ $\psi(t) \le 0$ のときである。これは $t \ge t^*$ と同値である。

---

【出力形式】内容の省略や短縮はせず、詳細な査読・検算・根拠をすべて含めたうえで、回答全文をそのまま単一のコードブロック（```markdown ... ```）内の生Markdownテキストとしてチャット本文に直接出力してください（ファイル生成・Canvas出力は不要。コードブロック外への出力はしないこと）。
