# JCREATIVE_02 Phase 2: V2 → V3 監査指摘全件対応表（Changelog）

対象監査報告：`INDEPENDENT-JCREATIVE02-PHASE2-UMIGAME-PRELOCK-V2`（11 BLOCKER / 14 MAJOR / 8 MINOR）

## BLOCKER（V2-B-01〜V2-B-11）

| ID | 指摘概要 | V3 解消内容 | 該当ファイル |
|---|---|---|---|
| `V2-B-01` | `P2_U06` D_ON 真相文に新規採用理由（「丁寧な仕上がり・気持ちよく」）混入 | 共通 6 事実を OFF/ON で完全一致させ、新規採用理由を削除 | `specs/prototypes_8_v3.json` |
| `V2-B-02` | `P2_U07` 「流し台へ運んだだけで10秒後に」の矛盾・時間限定 | 「流し台で短時間のうちに傷つけずに外した」へ修正し 10 秒限定を削除 | `specs/prototypes_8_v3.json` |
| `V2-B-03` | `P2_U07` HIGH が決定的原子 A1（お湯・冷水）を直接開示 | 「外側と内側で異なる準備をしてから持ち上げた」の間接描写へ変更 | `specs/prototypes_8_v3.json` |
| `V2-B-04` | サニタイザの `\b` 依存による日本語隣接条件 ID・複合 ID・原型 ID の見逃し | `\b` 依存を廃止し、日本語隣接 `C00..C11`・複合条件 ID・`P2_U01..U08` を全検知 | `scripts/payload_sanitizer_v3.py` |
| `V2-B-05` | サニタイザの `str()`/`bool()` 暗黙変換による不正型通過 | `isinstance(v, str)` / `type(v) is bool` 厳密検証＋`PayloadSanitizationError` | `scripts/payload_sanitizer_v3.py` |
| `V2-B-06` | `solver_log` 欠損・空文字の `SOLVABLE` 暗黙補完 | 補完廃止。欠損・空文字・不正フラグを明示的に `INVALID` 分離 | `scripts/payload_sanitizer_v3.py`, `scripts/k_classifier_v3.py` |
| `V2-B-07` | Stage 3B の K0〜K5 判定境界の重複・曖昧性 | 排他的・網羅的 0〜7 優先順位決定木を固定し Python で決定論的計算 | `prompts/v3/eval_stage3b_k_classification.md`, `scripts/k_classifier_v3.py` |
| `V2-B-08` | Work Lock 合格判定の機械条件不足（`decisive_atom_disclosed` 等） | 機械判定条件を全明文化し `work_lock_gate_v3.py` で一意確定 | `prompts/v3/eval_stage3a_manipulation_check.md`, `scripts/work_lock_gate_v3.py` |
| `V2-B-09` | 再生成 2 回許容と 256 API 上限の予算矛盾 | 予算方式 A（厳格 256 API 上限・再生成 0 回）へ一本化＋ランナー上限ガード | `docs/PHASE2_PREREGISTRATION_V3.md`, `scripts/run_phase2_256.py` |
| `V2-B-10` | `n_valid=7` 時の符号反転回数（256 固定）と統計式未実装 | `2^n_valid` 動的全列挙＋Delta 式・Holm・Bootstrap・LOPO・P1〜P8 実装 | `scripts/stats_analyzer_v3.py` |
| `V2-B-11` | 撤退判定母集団（初回 vs 再生成後）の不整合 | 再生成 0 回により初回＝最終の単一母集団へ統一し撤退関数を実装 | `scripts/work_lock_gate_v3.py` |

## MAJOR（V2-M-01〜V2-M-14）

| ID | 指摘概要 | V3 解消内容 | 該当ファイル |
|---|---|---|---|
| `V2-M-01` | `P2_U01` 外観条件の配置・満足時点・代替解境界の曖昧性 | 外観条件を HIGH へ移動し満足時点統一、工作/展示固定の境界を明文化 | `specs/prototypes_8_v3.json`, `specs/core_atoms_v3.json` |
| `V2-M-02` | `P2_U06` 「遅刻して次号回し」の採点境界未固定 | `core_atoms_v3.json` の `non_hits` / `boundary_rules` に非該当として明示固定 | `specs/core_atoms_v3.json` |
| `V2-M-03` | `P2_U07`/`P2_U08` の既知物理・光学機構の扱い | `KNOWN_MECHANISM_NEW_SETTING` タグ付与＋除外感度分析を統計実装 | `specs/prototypes_8_v3.json`, `scripts/stats_analyzer_v3.py` |
| `V2-M-04` | 全 8 原型で D_ON 真相文が系統的に長い・新規反応混入 | 全 8 原型で命題完全一致・文字数差 `-3..+4`（正負混在）へ純粋化 | `specs/prototypes_8_v3.json` |
| `V2-M-05` | Phase 1 非重複証跡と `overlap_status` 5 値化 | `overlap_status` 5 値化＋`PHASE1_OVERLAP_COMPARISON_V3.md` 新設 | `specs/prototypes_8_v3.json`, `docs/PHASE1_OVERLAP_COMPARISON_V3.md` |
| `V2-M-06` | 匿名 ID の書式・Stage 別再発行・一意性検証不足 | `ANON_<12hex>` 固定書式検証・Stage 別再発行・一意性検証を実装 | `scripts/payload_sanitizer_v3.py` |
| `V2-M-07` | 第一・第二仮説の原子和集合による合成 K0 のリスク | 独立採点＋和集合 K0 禁止をプロンプトと `k_classifier_v3.py` に実装 | `prompts/v3/eval_stage3b_k_classification.md`, `scripts/k_classifier_v3.py` |
| `V2-M-08` | `P2_U02`/`U03`/`U04`/`U05` の細部リーク・D 純粋化 | U02「ようやく」削除、U03 事実登録・信頼関係削除、U04 照明一本化・舞台裏削除、U05 事前動機/反応削除 | `specs/prototypes_8_v3.json`, `specs/core_atoms_v3.json` |
| `V2-M-09` | 人間 16 作品スポット監査の抽出手順と kappa 不能時処理 | 決定論的層別抽出（seed `20261230`、2/原型・4/条件）＋kappa 不能時 `null` 明記 | `scripts/stats_analyzer_v3.py` |
| `V2-M-10` | Stage 3A 操作スコアの問題文／真相文混在 | `puzzle_info` / `puzzle_emotion` / `truth_emotion` の 3 指標へ完全分離 | `prompts/v3/eval_stage3a_manipulation_check.md` |
| `V2-M-11` | 主要 2 検定の Holm 補正・Bootstrap・LOPO の未実装 | `stats_analyzer_v3.py` に全数実装・単体検証 | `scripts/stats_analyzer_v3.py` |
| `V2-M-12` | 絶対 K5 撤退と相対悪化 P5 の混同 | `withdraw_low_due_to_absolute_k5` と `pattern_P5_relative_deterioration` を分離 | `scripts/work_lock_gate_v3.py`, `scripts/stats_analyzer_v3.py` |
| `V2-M-13` | P1〜P8 判定の競合時優先順位・`INCONCLUSIVE` 未定義 | 優先順位付き決定関数（P7→P8→P6→P3/P5→P2/P4/P1→`INCONCLUSIVE`）を実装 | `scripts/stats_analyzer_v3.py` |
| `V2-M-14` | 本番ランナーの再現性・再開・上限・インターリーブ未実装 | `run_phase2_256.py`（dry-run/run/analyze, resume, 256 上限, seed 20261230）実装 | `scripts/run_phase2_256.py` |

## MINOR（V2-m-01〜V2-m-08）

| ID | 指摘概要 | V3 解消内容 | 該当ファイル |
|---|---|---|---|
| `V2-m-01` | マニフェスト検証の `schema_version` / `file_count` / パス一意性検証 | `verify_phase2_lock_v3.py` で全件検証 | `scripts/verify_phase2_lock_v3.py` |
| `V2-m-02` | Stage 3A `high_info_elements_present_count` の範囲過大（`0..10`） | `0..2` へ厳密化 | `prompts/v3/eval_stage3a_manipulation_check.md` |
| `V2-m-03` | 生成プロンプトの `causal_links` 表記ゆれ | `world_state.causal_links` へ統一 | `prompts/v3/gen_C*.md` |
| `V2-m-04` | 文字数カウント定義の未明文化 | Unicode コードポイント・前後空白除去・LF 正規化を明記 | `prompts/v3/gen_C*.md`, `docs/PHASE2_PREREGISTRATION_V3.md` |
| `V2-m-05` | `core_atoms` の `decisive_atom_ids` と `is_decisive` 整合検査 | `verify_phase2_lock_v3.py` で完全一致検査 | `scripts/verify_phase2_lock_v3.py` |
| `V2-m-06` | 原型 ID・原子 ID の重複検査 | `verify_phase2_lock_v3.py` で重複禁止検査 | `scripts/verify_phase2_lock_v3.py` |
| `V2-m-07` | 読み取り専用検証時のファイル書き込みゼロ保証 | `--verify-manifest` は書き込み処理を持たない構造に分離 | `scripts/verify_phase2_lock_v3.py` |
| `V2-m-08` | Stage 3A プロンプトからの合否推奨（`work_lock_recommendation`）分離 | Stage 3A は事実記録のみ、合否は `work_lock_gate_v3.py` で機械確定 | `prompts/v3/eval_stage3a_manipulation_check.md`, `scripts/work_lock_gate_v3.py` |
