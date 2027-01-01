# Pre-Registration — Virtual Manzai Grand Prix V2 (`JC03_VIRTUAL_M1_GP_V2_FINAL_SPEC_V1`)

## 1. Frozen Parameters
- **Budget**: 225 mandatory + 25 reserve (Blueprint 4 / Script Repair 12 / Tech Recovery 9) = **250 hard stop**.
- **Headroom Guard**: Every API call checks `consumed + 1 + mandatory_remaining <= 250` atomically under OS lock.
- **Local Reparse Cost**: `0` API (including V1 `SHADOW_BATCH_04` bare-list recovery).
- **30-State Machine**: Strictly sequential transitions with prerequisite lock verification and B-20 immutability lock on scored scripts.

## 2. Primary & Shadow Analyses
- **Official Final Ranking (N=9)**: Equal weights (1/3 Gemini, 1/3 ChatGPT, 1/3 Human), 5-stage deterministic tiebreak.
- **Shadow 1 (`HUMAN_BALANCED_SHADOW`)**: 25% Gemini / 25% ChatGPT / 50% Human.
- **Shadow 2 (`PURE_AI_TOP3_WILDCARD_SHADOW`)**: Pure AI top-3 wildcard shortlist counterfactual.
- **Diagnostics**: Kendall's tau-b between judge blocks, ChatGPT 9-work reverse center-fixed (5th position) diagnostic, `JudgeGap` diagnostic on wildcard pool, distinctiveness weight-jitter sensitivity.
