# STRUCTURE-vs-SAMPLING Phase 1 (`CYCLE_3A_REPLAY_AND_SELECTION`) Summary

- **Dataset**: Existing Cycle 2B 432 responses (72 tasks x 2 groups x 3 reps, API calls = `0`)
- **Bootstrap**: Task-cluster bootstrap `n_boot=10000`, `seed=20261227`

## 1. Exact Combinatorial Enumeration (72 Tasks x 2 Groups)
| Subset | Group | O1 (Single) | O2 (Oracle@2) | O3 (Oracle@3) | Worst@3 | Perfect@1 | Perfect@2 | Perfect@3 | ZeroRate |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Overall (72) | `G3_six_role_tot` | 56.62 | 71.41 | 76.21 | 31.82 | 50.5% | 65.7% | 72.2% | 36.1% |
| Overall (72) | `G5_role_free_tot` | 42.14 | 55.06 | 61.04 | 22.29 | 33.8% | 45.4% | 50.0% | 47.2% |
| structural_discovery | `G3_six_role_tot` | 65.35 | 74.81 | 76.50 | 48.11 | 57.4% | 64.8% | 66.7% | 27.8% |
| structural_discovery | `G5_role_free_tot` | 28.83 | 40.33 | 48.39 | 13.89 | 20.4% | 27.8% | 33.3% | 61.1% |
| empirical_anatomy | `G3_six_role_tot` | 49.72 | 65.46 | 69.17 | 21.94 | 42.6% | 59.3% | 66.7% | 38.9% |
| empirical_anatomy | `G5_role_free_tot` | 26.94 | 40.91 | 49.11 | 7.22 | 14.8% | 25.9% | 33.3% | 53.7% |
| logic_trap | `G3_six_role_tot` | 36.02 | 51.30 | 59.17 | 13.33 | 33.3% | 48.1% | 55.6% | 59.3% |
| logic_trap | `G5_role_free_tot` | 33.52 | 43.06 | 47.22 | 18.61 | 24.1% | 35.2% | 38.9% | 55.6% |
| lightweight_implementation | `G3_six_role_tot` | 75.37 | 94.07 | 100.00 | 43.89 | 68.5% | 90.7% | 100.0% | 18.5% |
| lightweight_implementation | `G5_role_free_tot` | 79.26 | 95.93 | 99.44 | 49.44 | 75.9% | 92.6% | 94.4% | 18.5% |

## 2. Primary Comparison: `G3 Single - G5 Oracle@3`
| Stratum | Tasks | Mean Diff (G3 O1 - G5 O3) | Bootstrap 95% CI | Sign Test p (pos/neg/tie) | LOTO [min, max] |
| :--- | ---: | ---: | :---: | :--- | :---: |
| Overall (72) | 72 | -4.43 | [-13.46, +4.61] | 0.38169 (20/27/25) | [-5.90, -3.08] |
| structural_discovery (18) | 18 | +16.96 | [+2.50, +33.15] | 0.06543 (9/2/7) | [+12.08, +19.92] |
| empirical_anatomy (18) | 18 | +0.61 | [-18.04, +19.22] | 1 (6/6/6) | [-4.06, +5.55] |
| logic_trap (18) | 18 | -11.20 | [-31.11, +7.78] | 0.3877 (4/8/6) | [-15.78, -5.98] |
| lightweight_implementation (18) | 18 | -24.07 | [-35.00, -13.52] | 0.0063477 (1/11/6) | [-25.69, -21.57] |
| lightweight_implementation::Clean (9) | 9 | -25.93 | [-40.74, -11.85] | 0.03125 (0/6/3) | [-29.17, -20.83] |
| Excluding Source A (48) | 48 | -4.74 | [-15.69, +6.60] | 0.71107 (13/16/19) | [-6.96, -2.89] |

## 3. Non-Implementation 54 Tasks: `Vote@3`, AAA/AAB/ABC Distribution & Recovery Rate (Primary Rule: Invalid Distinct)
| Subset | Group | M (O1) | V3 (Vote@3) | O3 (Oracle@3) | Bound (Task Mean / Subset) | Recovery eta | AAA / AAB / ABC | AAB (Maj - Min) | AAB Wrong (<100 / ==0) |
| :--- | :--- | ---: | ---: | ---: | :---: | ---: | :---: | ---: | :---: |
| Non-Impl (54) | `G5_role_free_tot` | 29.77 | 32.45 | 48.24 | 40.48 / 44.65 | 14.5% | 5 / 17 / 32 | +25.59 | 10/17 (58.8%) / 7/17 |
| Non-Impl (54) | `G3_six_role_tot` | 50.36 | 57.37 | 68.28 | 62.68 / 75.55 | 39.1% | 13 / 18 / 23 | +63.06 | 6/18 (33.3%) / 4/18 |
| structural_discovery | `G5_role_free_tot` | 28.83 | 28.83 | 48.39 | 37.69 / 43.25 | 0.0% | 3 / 2 / 13 | +0.00 | 1/2 (50.0%) / 1/2 |
| structural_discovery | `G3_six_role_tot` | 65.35 | 70.91 | 76.50 | 75.81 / 98.03 | 49.8% | 8 / 3 / 7 | +100.00 | 0/3 (0.0%) / 0/3 |
| empirical_anatomy | `G5_role_free_tot` | 26.94 | 30.56 | 49.11 | 39.31 / 40.42 | 16.3% | 1 / 6 / 11 | +32.50 | 4/6 (66.7%) / 3/6 |
| empirical_anatomy | `G3_six_role_tot` | 49.72 | 58.52 | 69.17 | 64.86 / 74.58 | 45.2% | 3 / 8 / 7 | +59.38 | 3/8 (37.5%) / 1/8 |
| logic_trap | `G5_role_free_tot` | 33.52 | 37.96 | 47.22 | 44.44 / 50.28 | 32.4% | 1 / 9 / 8 | +26.67 | 5/9 (55.6%) / 3/9 |
| logic_trap | `G3_six_role_tot` | 36.02 | 42.69 | 59.17 | 47.36 / 54.03 | 28.8% | 2 / 7 / 9 | +51.43 | 3/7 (42.9%) / 3/7 |

## 4. Three-Term Identity Decomposition (`S - V3 = G_structure - G_search + L_selection`, G3 Single vs G5 Vote@3)
| Subset | S (G3 O1) | M (G5 O1) | G5 O3 | G5 V3 | S - V3 | G_structure (S-M) | G_search (O3-M) | L_selection (O3-V3) | Recovery eta |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Non-Impl (54) | 50.36 | 29.77 | 48.24 | 32.45 | +17.91 | +20.60 | +18.48 | +15.79 | 14.5% |
| structural_discovery | 65.35 | 28.83 | 48.39 | 28.83 | +36.52 | +36.52 | +19.56 | +19.56 | 0.0% |
| empirical_anatomy | 49.72 | 26.94 | 49.11 | 30.56 | +19.17 | +22.78 | +22.17 | +18.56 | 16.3% |
| logic_trap | 36.02 | 33.52 | 47.22 | 37.96 | -1.94 | +2.50 | +13.70 | +9.26 | 32.4% |

## 5. Secondary Comparisons (`G3 Single - G5 Vote@3`, `G3 Single - G5 Oracle@2`, Interaction `I3`)
| Comparison | Tasks | Mean Diff | Bootstrap 95% CI | Sign Test p (pos/neg/tie) | LOTO [min, max] |
| :--- | ---: | ---: | :---: | :--- | :---: |
| G3 Single - G5 Vote@3 (Non-Impl 54, distinct invalid) | 54 | +17.91 | [+7.64, +28.33] | 0.023703 (27/12/15) | [+16.36, +19.51] |
| G3 Single - G5 Vote@3 (Non-Impl 54, pooled invalid) | 54 | +20.81 | [+10.06, +31.68] | 0.013853 (27/11/16) | [+19.32, +22.47] |
| G3 Single - G5 Vote@3 (structural_discovery 18) | 18 | +36.52 | [+19.07, +54.24] | 0.0018311 (13/1/4) | [+32.78, +40.63] |
| G3 Single - G5 Vote@3 (empirical_anatomy 18) | 18 | +19.17 | [+3.33, +35.93] | 0.26685 (9/4/5) | [+15.20, +22.25] |
| G3 Single - G5 Vote@3 (logic_trap 18) | 18 | -1.94 | [-16.85, +13.70] | 0.77441 (5/7/6) | [-5.98, +1.86] |
| G3 Single - G5 Oracle@2 (Overall 72) | 72 | +1.56 | [-7.11, +10.28] | 0.77545 (26/23/23) | [+0.17, +2.52] |
| Interaction I3 = (G3 O3-O1) - (G5 O3-O1) (Overall 72) | 72 | +0.69 | [-7.06, +8.43] | 0.4101 (30/23/19) | [-0.24, +1.64] |

## 6. Measured Token Budget vs. Score / Coverage Tradeoff
| Strategy | Calls | Mean In Tokens | Mean Out Tokens | Mean Total Tokens | All-72 Mean Score | All-72 Perfect Coverage | Non-Impl-54 Mean Score |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| G3 x 1 (Single) | 1 | 1374.8 | 2483.1 | 3857.9 | 56.62 | 50.5% | 50.36 |
| G5 x 1 (Single) | 1 | 1415.8 | 2224.2 | 3639.9 | 42.14 | 33.8% | 29.77 |
| G5 x 2 (Oracle@2) | 2 | 2831.5 | 4448.3 | 7279.8 | 55.06 | 45.4% | 41.43 |
| G5 x 3 (Oracle@3) | 3 | 4247.2 | 6672.5 | 10919.8 | 61.04 | 50.0% | 48.24 |
| G5 x 3 (Vote@3, non-impl 54) | 3 | 4247.2 | 6672.5 | 10919.8 | N/A | N/A | 32.45 |
