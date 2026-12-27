# CYCLE_2B_INDEPENDENT_HOLDOUT (DESIGN_V1) Analysis Summary

- **Execution Mode**: `production` (`run_id=prod-e0fa3a48c28f`)
- **Model**: `gemini-3.5-flash-lite` (`max_output_tokens=8192`, `temperature=0.3`)
- **Slots Verified / Re-graded**: `432 / 432` (mismatch = `0`)
- **Final Status / Outcome Classification**: `POSITIVE_REPLICATION`

## Primary Confirmatory Test (Exact 1D-DP Sign-Flip)
- **Mean Delta (G3 - G5)**: `+0.144769` (`observed_sum=3127` / `21600`)
- **Exact p-value**: `0.00140004` (`reject_alpha_005=True`)
- **Satterthwaite 95% CI**: `[0.06374249990900799, 0.22579453712802905]` (status=`OK`)
- **Stratified Bootstrap 95% CI** (`n_boot=100000`, `seed=20261225`, `mode=production_preregistered`): `[0.070787, 0.220093]`

## Secondary Exploratory Family (3-Comparison Holm-Bonferroni)
| Comparison | Estimate | Raw Exact p | Holm-Adjusted p | Reject (Holm 0.05) |
| :--- | ---: | ---: | ---: | :---: |
| Trap (36 tasks) | +0.155278 | 0.0138316 | 0.0414948 | True |
| Clean (36 tasks) | +0.134259 | 0.0439306 | 0.0878612 | False |
| Trap x Clean Interaction | +0.021019 | 0.824059 | 0.824059 | False |

- **PRED-02 (Trap)**: `STRONG_SUPPORT`
- **PRED-04 (Trap x Clean Interaction)**: `REFUTATION_OR_RETREAT`

## Historical Mixture Sensitivity (2/3 Trap, 1/3 Clean)
- **Delta_hist**: `+0.148272` (exact p=`0.00156349`, reject_005=`True`)
- **Stratified Bootstrap 95% CI**: `[0.070309, 0.227531]`

## Group Summary
| Group | Slots | Mean Score (0-100) | TagOK Rate | Avg Out Tokens |
| :--- | ---: | ---: | ---: | ---: |
| `G3_six_role_tot` | 216 | 56.62 | 83.3% | 2483.1 |
| `G5_role_free_tot` | 216 | 42.14 | 77.3% | 2224.2 |

## Leave-One-Out Robustness
- **LOTO (71 tasks)**: min=`+0.132723` (SB_STR_C_01), max=`+0.156197` (SB_IMP_C_02)
- **LOCO (54 tasks)**: min=`+0.071296` (structural_discovery), max=`+0.205988` (lightweight_implementation)
- **LOSO (48 tasks)**: min=`+0.107292` (Source A), max=`+0.178611` (Source B)
- **Leave-One-Stratum-Out (63 tasks)**: min=`+0.112804` (structural_discovery::Clean), max=`+0.185556` (lightweight_implementation::Clean)
