# V3.9 → V4.0 改訂履歴（`INDEPENDENT-JCREATIVE02-PHASE2-PILOT-HALT-V3.9-AND-V4.0-DESIGN-REVIEW`）

- **V3.9 正式終了記録**: `JCREATIVE_02_PHASE2A_V3_9_PREREGISTERED_WORK_LOCK_HALT`（`INST_E9E312DDCA825E2F`, 64 API, Work Lock 停止, 22 セル HOLD / 8 原型 HOLD, 原型内 35 文字超過 2 原型：`P2_U02: 62`, `P2_U03: 52`）。残り 192 API 不実行・既存 32 作品再利用禁止。
- **V4.0 識別子**: `JCREATIVE_02_PHASE2_UMIGAME_V4_0`（`V4_0_LENGTH_CONTROL_AND_FACT_SCOPE_ALIGNMENT`）。

## WP-P〜WP-T 改訂内容一覧

| WP | 対象 | V4.0 改訂内容 |
|---|---|---|
| `WP-P` | 事前登録・系列隔離 | V3.9 正式停止記録・訂正追補（`P2_U02: 62`, `P2_U03: 52`）・再停止条項を明記。`experiment_id` を `JCREATIVE_02_PHASE2_UMIGAME_V4_0` へ分離し V3.9 系列の再開・解析を即拒否 |
| `WP-Q` | 生成 4 本・機械ゲート | `prompts/v4/gen_C*.md` を新設（中心目標 200 文字・推奨 190〜210 文字、`I_LOW` から短文化誘導除去）。`work_lock_gate_v4.py` の機械許容を `160..240` へ分離（`WITHIN_PROTO_LEN_DIFF_HARD_MAX = 35` 維持） |
| `WP-R` | 文字数診断・因子差ゲート | `prototype_length_diagnostics`（`WITHIN_PROTOTYPE_LENGTH_RANGE_EXCEEDED` 明示記録）および初期集団・有効集団の因子別平均文字数差ゲート（`MAX_ABS_MEAN_LENGTH_DELTA_I/D = 10.0` → `LENGTH_IMBALANCE_I` / `LENGTH_IMBALANCE_D`）を追加 |
| `WP-S` | 事実範囲整合・根拠検証 | `new_factual_details_count == 0` / `new_causal_facts_count == 0` 厳守。`payload_sanitizer_v4.py`・`prompts/v4/eval_stage3a_manipulation_check.md` で 4 区分を統一し、`new_factual_details_evidence`（配列長一致・`puzzle` 実在 `span`・許可カテゴリ）を `validate_stage_response()` で機械検証 |
| `WP-T` | V3.9 安全基盤継承 | V3.9 の単一 `fd` OS 排他ロック・`st_nlink==1`・外部予算保護・`run_id` 4 者照合・送信前再構築・人間監査 2 段階検査を完全継承。`V3.9-OBS-01`（`ResourceWarning`）を解消 |

## 不変資産の確認
- V3.9（`ba9c228017dcae0197844bbd12891b46c00e49de`）の 6 科学素材ファイル（`specs/prototypes_8_v3.json`, `specs/core_atoms_v3.json`, `prompts/v3/eval_stage2_initial_solve.md`, `prompts/v3/eval_stage3b_k_classification.md`, `prompts/v3/eval_stage4a_u0_post_reveal.md`, `prompts/v3/eval_stage4b_u2_warmth.md`）、`scripts/k_classifier_v3.py`, `scripts/stats_analyzer_v3.py`、および V3.9 全原本ファイルは一切変更しない。
