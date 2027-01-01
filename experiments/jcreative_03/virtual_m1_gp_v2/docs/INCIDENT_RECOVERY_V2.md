# Incident Recovery Protocol — V2

## 1. V1 `SHADOW_BATCH_04` Regression Recovery (0 API)
- If ChatGPT returns a bare JSON array `[...]` instead of `{"evaluations": [...]}`, `import_chatgpt_votes.py` recovers it locally at **0 API cost** (`recovered_from_bare_list: true`), then enforces full validation: exact expected ID set, exact count, 0 duplicates, rank completeness `1..N`, and score bounds `0..100`.
- Markdown code-fence wrappers (` ```json ... ``` `) are also stripped locally at 0 API cost.

## 2. Budget & Resume Recovery
- Every mandatory and reserve call is recorded atomically in `PRIVATE_KEY/budget_checkpoint_private.jsonl` under an OS file lock (`fcntl.flock` / `msvcrt.locking`).
- Resuming skips completed mandatory slots without duplicate reservation; reserve calls are blocked if `consumed + 1 + mandatory_remaining > 250`.

## 3. Retroactive Mutation Prevention (B-20)
- Once a script is evaluated in semifinal or final, its SHA-256 is locked in `PRIVATE_KEY/scored_scripts_lock.json`. Any attempt to modify a scored script raises `B20_RETROACTIVE_SCRIPT_MUTATION`.
