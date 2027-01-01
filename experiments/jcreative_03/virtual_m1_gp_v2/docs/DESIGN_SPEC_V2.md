# Virtual Manzai Grand Prix V2 — Design Specification (`JC03_VIRTUAL_M1_GP_V2_FINAL_SPEC_V1`)

- **Plan ID**: `PLAN_B_9_WILDCARD_2_PLUS_1`
- **Audit Reference**: `INDEPENDENT-JC03-VIRTUAL-M1-V2-FINAL-SPEC-AUDIT`

## 1. Roster & 4×4 Balanced Block Allocation (D0)
- **16 Duos** (`V2_D01`..`V2_D16`): 8 V1 veterans + 8 V2 rookies, 0 automatic seeds.
- Covers all 16 `(Engine, Strategy)` cells exactly once (`E1..E4` × `S0_DIRECT, S1_IMPLICIT, S2_SIX_ROLE, S3_CALLBACK`).
- 4 semifinal blocks (`A..D`) of 4 duos each: every block has `E1..E4` each 1, `S0..S3` each 1, 2 V1 veterans, and 2 V2 rookies, sampled from valid solutions using a private seed.
- **Record Isolation (B-08)**: Generator profiles receive only `character_core_belief`, `relationship`, `reaction_mode`, and probabilistic technique draw weights (Primary 45% / Secondary 30% / Curveball 15% / Free 10%; no quota enforcement). V1 ranks/scores are strictly excluded.

## 2. Exclusive 48-Topic Taxonomy & Conflict Resolution (D1)
- 12 mid-categories (`M01`..`M12`) × 4+ exclusive leaf topics = 48+ leaves (+ reserve pool).
- 16 duos × 3 rounds (`A/B/C`) = 48 exclusive `topic_leaf_id`s; each duo's 3 rounds come from 3 distinct mid-categories.
- Each blueprint holds 1 primary plan + 2 alternate plans. All 1,080 cross-duo pairs are scanned in batch; conflicts are resolved via minimum-edit vertex cover alt-plan switching (<=2/blueprint, 0 API) before bounded blueprint regeneration (<=4 API globally), transitioning to `BLUEPRINTS_LOCKED` or `HOLD_BEFORE_SCORING`.

## 3. `CDOI_V1_LIGHT` Overlap Gate (D2)
- Fixed 5-component weights: `O1(surface)=0.10, O2(premise)=0.35, O3(progression)=0.20, O4(punchline)=0.25, O5(rhythm_and_technique)=0.10`.
- Strict unrounded rule: `CDOI > 50.0` is `NG`; `CDOI == 50.0` with zero hard-gate triggers is `PASS`.
- 6 hard gates: `EXACT_NORMALIZED_DUPLICATE`, `CALIBRATED_DISTINCTIVE_CONTIGUOUS_SPAN`, `CALIBRATED_PREMISE_AND_PUNCHLINE_HIGH_OVERLAP`, `FORBIDDEN_TEMPLATE_REAPPEARANCE`, `SAME_DUO_SCRIPT_REUSE`, `MISSING_FEATURE_HOLD`.
- TF-IDF vocabulary & IDF are frozen on a pre-registered reference corpus (no retraining during tournament).

## 4. Tournament Structure & Generic N-Duo Ranking
- **Semifinal (16 → 8 direct + 8 eliminated)**: 4 blocks × 6 pairs × AB/BA = 48 Gemini API + 8 ChatGPT reverse chats (`Semi_rank = 0.5*rank_G + 0.5*rank_C`, block rank sum 10, points sum 6).
- **Wildcard 2+1 (8 → 3 shortlist → 1 winner)**: Gemini reverse 2 API + ChatGPT reverse 2 chats (`r_W = (G_A+G_B+C_A+C_B)/4`, rank sum 36) top 2 + Distinctiveness slot 1 (`100 - (0.60*max_CDOI + 0.40*mean_top3_CDOI)`, no AI rank floor). Human selects 1 winner blindly from anonymous 3 works (slot origin hidden).
- **Final (9 duos, new script B)**: `Official_i = 100 * sum_j w_j * (N - rank_j) / (N - 1)` (N=9 equal weights: `100*(27-G-C-H)/24`, Gemini 36 pairs / 72 AB/BA slots / sum 36.0, official points sum 450.0). Shadows: `HUMAN_BALANCED_SHADOW` (25/25/50) and `PURE_AI_TOP3_WILDCARD_SHADOW`.
- **Grand Final (3 duos, new script C)**: Carry-over 0, Gemini 6 permutations (6 API) + ChatGPT reverse 2 chats + Human 1 vote (majority >= 2).
