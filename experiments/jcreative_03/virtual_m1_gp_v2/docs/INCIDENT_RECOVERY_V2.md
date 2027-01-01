# Incident Recovery Protocol — V2

## 1. V1 `SHADOW_BATCH_04` Regression Recovery (0 API)
- If ChatGPT returns a bare JSON array `[...]` instead of `{"evaluations": [...]}`, `import_chatgpt_votes.py` recovers it locally at **0 API cost** (`recovered_from_bare_list: true`), then enforces full validation: exact expected ID set, exact count, 0 duplicates, rank completeness `1..N`, and score bounds `0..100`.
- Markdown code-fence wrappers (` ```json ... ``` `) are also stripped locally at 0 API cost.

## 2. Budget & Resume Recovery
- Every mandatory and reserve call is recorded atomically in `PRIVATE_KEY/budget_checkpoint_private.jsonl` under an OS file lock (`fcntl.flock` / `msvcrt.locking`).
- Resuming skips completed mandatory slots without duplicate reservation; reserve calls are blocked if `consumed + 1 + mandatory_remaining > 250`.

## 3. Retroactive Mutation Prevention (B-20)
- Once a script is evaluated in semifinal or final, its SHA-256 is locked in `PRIVATE_KEY/scored_scripts_lock.json`. Any attempt to modify a scored script raises `B20_RETROACTIVE_SCRIPT_MUTATION`.

## 4. `INCIDENT_ADDENDUM_V2_RESERVE_REALLOC` (`MAX_TOKENS` Empty Response & Fixed-Reserve Reallocation)
- **Trigger Point**: Production run at `125/250` APIs consumed (`109` mandatory remaining, `16` reserve remaining: `blueprint_regen` `0/4`, `script_repair` `0/12`, `tech_recovery` `9/9`). During `generate-final-r1` (`REV_B_V2_D03`), `gemini-4-helium` exhausted `max_output_tokens=16384` in internal thinking tokens and returned `EMPTY_RESPONSE:finish_reason=FinishReason.MAX_TOKENS`, hitting the initial `tech_recovery` sub-cap (`9/9`).
- **Root-Cause Mitigation**:
  - Raised live effective `max_output_tokens` floor to `32768` (while honoring larger CLI overrides).
  - Added `--thinking-budget` (default `4096`; `<= 0` omits `ThinkingConfig`) with automatic fallback to V1's proven `GenerateContentConfig` (without `thinking_config`) if the SDK/model rejects `thinking_budget`.
- **Audited Reserve Reallocation (`--reserve-reallocation-addendum`)**:
  - Default sub-caps (`blueprint_regen: 4`, `script_repair: 12`, `tech_recovery: 9`) remain unchanged unless `--reserve-reallocation-addendum` is explicitly passed.
  - Because `BLUEPRINTS_LOCKED` is already finalized, passing `--reserve-reallocation-addendum` reallocates strictly **within the invariant 25-API total reserve and 250-API hard stop**:
    - `blueprint_regen`: `4 -> 0`
    - `script_repair`: `12 -> 8`
    - `tech_recovery`: `9 -> 17`
    - Total reserve: `0 + 8 + 17 = 25` (invariant); Hard stop: `250` (invariant).
  - Enabling the flag automatically writes `PRIVATE_KEY/incident_addendum_v2.json` recording the UTC timestamp, reason, and before/after pool allocations without modifying any historical ledger rows.
