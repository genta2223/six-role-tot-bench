# Phase 1 Extended API-Zero Audit (`CYCLE_3A`: Z01–Z10 / G02–G03)

## 1. Z01: Output Token Percentiles (`out_tokens`)
| Subset | N | Mean | P50 | P75 | P90 | P95 | P99 | Max | >4096 | >8192 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Overall (432) | 432 | 2353.7 | 1923.0 | 2956.0 | 4531.4 | 6194.8 | 8188.0 | 8288 | 58 (13.4%) | 1 (0.2%) |
| G3_six_role_tot (216) | 216 | 2483.1 | 2315.0 | 3004.2 | 4331.5 | 5876.2 | 8188.0 | 8188 | 26 (12.0%) | 0 (0.0%) |
| G5_role_free_tot (216) | 216 | 2224.2 | 1600.5 | 2710.2 | 4623.0 | 6368.5 | 8188.0 | 8288 | 32 (14.8%) | 1 (0.5%) |
| structural_discovery — G3 (54) | 54 | 2384.7 | 2400.5 | 2888.8 | 3888.2 | 4380.5 | 7580.1 | 8188 | 5 (9.3%) | 0 (0.0%) |
| structural_discovery — G5 (54) | 54 | 2698.1 | 1923.5 | 4127.8 | 5939.3 | 6641.8 | 7510.1 | 8188 | 14 (25.9%) | 0 (0.0%) |
| empirical_anatomy — G3 (54) | 54 | 2332.2 | 2171.0 | 2853.0 | 4255.4 | 4794.0 | 7513.8 | 8188 | 6 (11.1%) | 0 (0.0%) |
| empirical_anatomy — G5 (54) | 54 | 1958.6 | 1701.0 | 2284.2 | 4428.7 | 5346.1 | 5893.2 | 6154 | 7 (13.0%) | 0 (0.0%) |
| logic_trap — G3 (54) | 54 | 3300.1 | 2815.0 | 3813.2 | 6203.1 | 8061.9 | 8188.0 | 8188 | 12 (22.2%) | 0 (0.0%) |
| logic_trap — G5 (54) | 54 | 3068.1 | 2479.0 | 3427.5 | 7363.9 | 8188.0 | 8235.0 | 8288 | 10 (18.5%) | 1 (1.9%) |
| lightweight_implementation — G3 (54) | 54 | 1915.6 | 1650.5 | 2765.2 | 3345.5 | 3899.6 | 4485.7 | 4579 | 3 (5.6%) | 0 (0.0%) |
| lightweight_implementation — G5 (54) | 54 | 1171.9 | 965.0 | 1241.8 | 1910.4 | 2459.8 | 3719.7 | 4175 | 1 (1.9%) | 0 (0.0%) |

## 2. Z02 / Z03: Truncation (`MAX_TOKENS`) & Format-Invalid (`tag_ok == False`) Rates
| Subset | Group | N | MAX_TOKENS | TagOK Fail |
| :--- | :--- | ---: | ---: | ---: |
| Overall | `G3_six_role_tot` | 216 | 5 (2.3%) | 36 (16.7%) |
| Overall | `G5_role_free_tot` | 216 | 6 (2.8%) | 49 (22.7%) |
| structural_discovery | `G3_six_role_tot` | 54 | 1 (1.9%) | 8 (14.8%) |
| structural_discovery | `G5_role_free_tot` | 54 | 1 (1.9%) | 24 (44.4%) |
| empirical_anatomy | `G3_six_role_tot` | 54 | 1 (1.9%) | 6 (11.1%) |
| empirical_anatomy | `G5_role_free_tot` | 54 | 0 (0.0%) | 6 (11.1%) |
| logic_trap | `G3_six_role_tot` | 54 | 3 (5.6%) | 15 (27.8%) |
| logic_trap | `G5_role_free_tot` | 54 | 5 (9.3%) | 12 (22.2%) |
| lightweight_implementation | `G3_six_role_tot` | 54 | 0 (0.0%) | 7 (13.0%) |
| lightweight_implementation | `G5_role_free_tot` | 54 | 0 (0.0%) | 7 (13.0%) |

## 3. Z06 / Z09: Order Statistics (`E[a]`, `E[b]`, `E[c]`, `E[c-a]`, All-3-Perfect, All-3-Zero)
| Subset | Group | Tasks | E[a] (Min) | E[b] (Mid) | E[c] (Max) | E[c-a] (Range) | All-3 = 100 | All-3 = 0 |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Overall (72) | `G3_six_role_tot` | 72 | 31.82 | 61.82 | 76.21 | 44.39 | 19 (26.4%) | 12 (16.7%) |
| Overall (72) | `G5_role_free_tot` | 72 | 22.29 | 43.08 | 61.04 | 38.75 | 11 (15.3%) | 19 (26.4%) |
| structural_discovery | `G3_six_role_tot` | 18 | 48.11 | 71.44 | 76.50 | 28.39 | 8 (44.4%) | 2 (11.1%) |
| structural_discovery | `G5_role_free_tot` | 18 | 13.89 | 24.22 | 48.39 | 34.50 | 2 (11.1%) | 6 (33.3%) |
| empirical_anatomy | `G3_six_role_tot` | 18 | 21.94 | 58.06 | 69.17 | 47.22 | 3 (16.7%) | 4 (22.2%) |
| empirical_anatomy | `G5_role_free_tot` | 18 | 7.22 | 24.50 | 49.11 | 41.89 | 0 (0.0%) | 5 (27.8%) |
| logic_trap | `G3_six_role_tot` | 18 | 13.33 | 35.56 | 59.17 | 45.83 | 2 (11.1%) | 6 (33.3%) |
| logic_trap | `G5_role_free_tot` | 18 | 18.61 | 34.72 | 47.22 | 28.61 | 1 (5.6%) | 8 (44.4%) |
| lightweight_implementation | `G3_six_role_tot` | 18 | 43.89 | 82.22 | 100.00 | 56.11 | 6 (33.3%) | 0 (0.0%) |
| lightweight_implementation | `G5_role_free_tot` | 18 | 49.44 | 88.89 | 99.44 | 50.00 | 8 (44.4%) | 0 (0.0%) |

## 4. Z04: Mean Scores Stratified by Voting Pattern (`AAA / AAB / ABC`, Non-Impl 54)
| Group | Pattern | Count | Mean O1 | Mean V3 | Mean O3 |
| :--- | :---: | ---: | ---: | ---: | ---: |
| `G3_six_role_tot` | AAA | 13 | 100.00 | 100.00 | 100.00 |
| `G3_six_role_tot` | AAB | 18 | 50.93 | 71.94 | 73.33 |
| `G3_six_role_tot` | ABC | 23 | 21.87 | 21.87 | 46.39 |
| `G5_role_free_tot` | AAA | 5 | 80.00 | 80.00 | 80.00 |
| `G5_role_free_tot` | AAB | 17 | 40.59 | 49.12 | 57.94 |
| `G5_role_free_tot` | ABC | 32 | 16.17 | 16.17 | 38.12 |

## 5. Z05: Recovery Rate $\eta$ Paired Bootstrap 95% CI (`n_boot=100,000`, `seed=20261228`, Non-Impl 54)
- **$\eta_{G3}$**: `39.11%`, 95% CI `[20.66%, 60.89%]`
- **$\eta_{G5}$**: `14.53%`, 95% CI `[-0.64%, 33.54%]`
- **$\eta_{G3} - \eta_{G5}$**: `+24.58 pt`, 95% CI `[-1.22 pt, +50.43 pt]` (excludes 0 = `False`)
- **Zero-denominator iterations**: G3=`0`, G5=`0`, Either=`0` / `100000`

## 6. Z08 & Z10: Common AAB Tasks & Source A Excluded (`ChatGPT + QwQ-32B` Only)
- **Z08 Common AAB Tasks**: `n = 6` (`['SA_LOG_C_02', 'SA_LOG_C_03', 'SB_EMP_T_02', 'SC_EMP_C_04', 'SC_EMP_T_01', 'SC_LOG_T_05']`)
  - G3 mean `(Maj - Min)` = `60.0`, G5 mean `(Maj - Min)` = `31.666666666666668`

| Z10 Subset (Excl. Source A) | Tasks | G3 O1 | G5 O1 | G5 O3 | G5 V3 | G3 O1 - G5 O3 [95% CI] | G3 O1 - G5 V3 [95% CI] | eta_G5 | eta_G3 |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: | ---: |
| structural_discovery (Excl. Source A) | 12 | 63.33 | 23.47 | 45.42 | 20.69 | +17.92 [+1.25, +38.19] | +42.64 [+22.78, +63.19] | -12.7% | 33.3% |
| Non-Impl (Excl. Source A) | 36 | 39.26 | 21.62 | 36.78 | 22.41 | +2.48 [-10.53, +15.70] | +16.85 [+4.26, +29.54] | 5.2% | 27.9% |

## 7. G02 / G03: Model Config & `out_tokens > 8192` Factual Check
- **Model**: `gemini-3.5-flash-lite` (`max_output_tokens=8192`, `temperature=0.3`)
- **Rows with `out_tokens > 8192`**: `1` (max=`8288`)
- **Finding**: All rows exceeding nominal max_output_tokens=8192 have finish_reason='FinishReason.MAX_TOKENS' and thoughts_token_count=null (0 thinking tokens reported); the overrun up to 8,288 tokens reflects Gemini server-side generation chunk/stop-boundary flushing beyond the nominal 8,192 cap, not thinking tokens.
