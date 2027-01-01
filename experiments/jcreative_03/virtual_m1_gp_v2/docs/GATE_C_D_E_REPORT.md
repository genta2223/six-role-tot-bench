# Gate C / Gate D / Gate E Verification Report (API Cost: 0)

## 1. Gate C — V1 Metadata Resolution & Forbidden Template Freeze
- **Target**: `SLOT_7_R1` (read-only inspection of V1 `duo_blueprints.json` / `generated_scripts.json`; zero raw script text committed).
- **Resolution**:
  - `primary_topic`: `DEMON_KING_FINAL_BATTLE`
  - `secondary_topic`: `EVERYDAY_COMMUTE_AND_SCHEDULE_LOGISTICS`
  - `topic_cluster_ids`: `["FANTASY_DEMON_KING_BATTLE", "EVERYDAY_LOGISTICS_CONSTRAINT"]`
  - `multi_label_allowed`: `true`
- **Forbidden Templates Frozen (7 core-idea templates, single-word ban forbidden)**:
  `SUBSCRIPTION_CANCELLATION_RETENTION`, `DEMON_KING_FINAL_BATTLE`, `SOCIAL_DINNER_PROMISE_LITERALIZATION`, `REFRIGERATOR_LAST_BITE_OWNERSHIP`, `REPEATING_DAY_TIME_LOOP`, `GARBAGE_SORTING_RULE_ESCALATION`, `HOUSEWORK_FAIRNESS_SCORING`.

## 2. Gate D — `CDOI_V1_LIGHT` 56-Pair Calibration Results
- **Anchors**: 56 pairs (7 categories × 8 pairs), strictly split by source work into Dev (28) and Independent Holdout (28).
- **Independent Holdout Metrics**:
  | Criterion | Target | Holdout Result | Status |
  | --- | --- | --- | --- |
  | Exact Duplicate Recall | 100% | `100.0%` (`4/4`) | PASS |
  | Long Contiguous Span Recall | 100% | `100.0%` (`4/4`) | PASS |
  | Severe Semantic/Structural Recall | >= 80% | `100.0%` (`4/4`) | PASS |
  | Clear Non-Duplicate FPR | <= 10% | `0.0%` (`0/4`) | PASS |
  | Same-Duo Handling Accuracy | 100% | `100.0%` (`8/8`) | PASS |
  | Missing-Feature Silent Pass | 0 | `0` (`4/4 HOLD`) | PASS |
  | Symmetry `CDOI(A,B)==CDOI(B,A)` | 100% | `56/56` (`100.0%`) | PASS |
  | Boundary `50.000000 / 50.000001` | PASS / NG | `PASS / NG` | PASS |
  | Distinctiveness Sensitivity | Stable | `V2_D16` invariant across `60/40`, `100/0`, `55/45`, `65/35` | PASS |

## 3. Gate E — Test Suite, Stress Scenarios, Budget Simulation & E2E Mock
- **API Budget Exhaustion Monte Carlo (10,000 trials, seed=20270101)**:
  - Exhaustion probability: **`0.0000` (`0 / 10,000`)** <= `5.0%` gate PASS
  - Percentiles: `p50 = 233`, `p95 = 238`, `p99 = 241` (Hard Stop = `250`).
- **End-to-End 30-State Mock**: Reaches `SEALED` cleanly with exact `225` mandatory APIs reserved, `official_points_sum_9 == 450.0`, and `closure_manifest.json` SHA-256 verification PASS.
