# FRONTIER_MATH_48 — Stage P1 RED Official Closure Report

- **Suite ID**: `FRONTIER_MATH_48`
- **Closure Date (UTC)**: `2026-12-28`
- **Governing Protocol**: `FM48_FRONTIER_HEADROOM_PREREG_V1` & `FM48_FRONTIER_HEADROOM_PREREG_V1_1_AMENDMENT`
- **Evaluated Model / Baseline Arm**: `gemini-4-helium` / `G0_LONG_COT` (`temperature=0.3`, `generation_cap=65536`)
- **Final Official Decision**: **`RED` — `STOP_AND_CONSIDER_PIVOT_DO_NOT_RUN_OFFICIAL_RECALIBRATION`**
- **Gate C Status**: **`FORMALLY_STOPPED_UNDER_CURRENT_SPEC`**

---

## 1. Executive Summary

Following the Gate B Run 01 finding of binary score polarization (`STOP = 100` vs `MAX_TOKENS = 0`), Amendment V1.1 established the 4-task engineering development gate `DEV_PILOT_04` (Stage P1) to test whether reverse-engineered, unscaffolded, verification-asymmetric, low-verbosity mathematical problems could produce genuine non-truncation mathematical losses (30–79 partial-credit band) on `gemini-4-helium` (`G0_LONG_COT`, 65,536-token cap).

Stage P1 triggered **three RED stop rules simultaneously** (`RED_R2`, `RED_R4`, `RED_R7`). Across all **28** evaluated tasks combined (Gate B Run 01: 24 tasks + Stage P1 `DEV_PILOT_04`: 4 tasks), **every single STOP completion scored 100/100 (24/24 = 100.0%)**, and **100% of score losses (4/4) occurred exclusively on 65,536-token `MAX_TOKENS` truncations**.

In accordance with Amendment V1.1, official 24-task recalibration is **NOT** executed, Stage P2 is **NOT** entered, and **Gate C under the current `FRONTIER_MATH_48` setting is formally closed (STOP)**.

---

## 2. Empirical Summary (Aggregate Metrics Only)

| Stage | Tasks ($N$) | `M_all` (`mean_S_full`) | `M_stop` (STOP mean) | STOP Count & Rate | `MAX_TOKENS` Count & Rate | `N_stop_loss` ($<100$) | `N_substantial_loss` ($\le 80$) | `N_partial` (30–79) | `N_invalid` | Official Decision |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Gate B Run 01 | 24 | 90.42 (`90.4167`) | 100.00 | 21 / 24 (87.5%) | 3 / 24 (12.5%) | 0 | 0 | 0 | 0 | `HARDEN_AND_RECALIBRATE` |
| Stage P1 (`DEV_PILOT_04`) | 4 | 75.00 (`75.0`) | 100.00 | 3 / 4 (75.0%) | 1 / 4 (25.0%) | 0 | 0 | 0 | 0 | **`RED`** |
| **Combined Total** | **28** | **88.21 (`88.2143`)** | **100.00** | **24 / 28 (85.7%)** | **4 / 28 (14.3%)** | **0** | **0** | **0** | **0** | **Gate C Formal STOP** |

### Stage P1 (`DEV_PILOT_04`) Detailed Metrics
- `M_all = 75.0`
- `M_stop = 100.0`
- `N_cut = 1` (`DEV_F3_D`: `FinishReason.MAX_TOKENS`, `out_tokens=None`, `thinking_tokens=65536`, `U=1.0`)
- `N_stop_loss = 0`, `N_substantial_loss = 0`, `N_partial = 0`
- `N_perfect = 3` (`DEV_F1_B` `U=0.3854`, `DEV_F2_D` `U=0.4492`, `DEV_F4_B` `U=0.9455`)
- `N_zero = 1`
- `N_U95 = 1`, `U_median = 0.697326`
- `N_invalid = 0` (all 4 tasks independently verified mathematically sound)

---

## 3. Triggered Amendment V1.1 RED Rules

1. **`RED_R2`**: `all valid STOP responses score 100` (3/3 STOP completions scored 100/100).
2. **`RED_R4`**: `M_stop >= 90.0 and N_substantial_loss_stop_le_80 <= 1` (`M_stop = 100.0`, `N_substantial_loss = 0`).
3. **`RED_R7`**: `all score losses occur exclusively on truncated (MAX_TOKENS) responses` (the sole loss was `DEV_F3_D` due to 65,536-token truncation).

GREEN criteria failed on `N_cut` (`1` vs required `0`), `N_substantial_loss` (`0` vs required `>= 2`), `N_partial` (`0` vs required `>= 1`), and `N_perfect` (`3` vs required `<= 2`).

---

## 4. Formal Closure & Pivot Decision

- **Official Action**: `STOP_AND_CONSIDER_PIVOT_DO_NOT_RUN_OFFICIAL_RECALIBRATION`
- **Gate C Status**: Formally stopped under the current `FRONTIER_MATH_48` / `gemini-4-helium` 65k single-call setting.
- **Scientific Implication**: On closed-form, self-verifiable mathematical proof tasks under a 65k thinking budget, `gemini-4-helium` exhibits an all-or-nothing regime (24/24 STOP = 100; 4/4 losses = 65k truncation), leaving zero non-truncation mathematical headroom for evaluating `G3_SIX_ROLE_TOT` vs `G5_ROLE_FREE_MATCHED`. Research focus pivots to open-ended constrained Japanese creative generation (`JCREATIVE_01`), where quality differentiation occurs well below the 65k token cap.
- **Sealing Compliance**: All sealed problem statements, raw generation logs, and model submissions remain exclusively in external sealed storage and are not committed to this repository.
