# six-role-tot-bench — マスター仕様書（Single Source of Truth / SSOT）

- **リポジトリ**: `https://github.com/genta2223/six-role-tot-bench`（公開設定: `PUBLIC` / ブランチ: `main`）
- **ローカル正本**: `C:\Users\genta\six-role-tot-bench`
- **非公開隔離フォルダ**: `G:\マイドライブ\six-role-tot-bench-sealed`（Colab マウント先: `/content/drive/MyDrive/six-role-tot-bench-sealed`）
- **プロファイルID**: `PLAN_A_PILOT_V1`（設計範囲凍結: `design_scope_freeze: true`）
- **目的**: 6人ToT（Expert 3名＋助手3名）が勝った場合の説明力と、敗北した場合にも原因を識別できる比較構造を両立するメタ・ベンチマーク研究。

---

## 1. 実験デザイン（Plan A：客観7群・盲検4群）

3つの問い（①同一予算での性能、②役割付与固有の機序、③単発回答に対する経済性・ROI）を独立に検証する。

| 群ID | 正式名称（論文化表記） | 論理ターン | 客観評価 (420) | 盲検100点 (240) | 5%予算監査 |
|---|---|---:|:---:|:---:|:---:|
| `G0_direct` | Format-Controlled Direct Prompting | 1 | ○ | — | — |
| `G0_cot` | Format-Controlled CoT Prompting | 1 | ○ | — | — |
| `G1` | Standard ToT（素朴版） | 1 | ○ | — | — |
| `G2` | Matched 4-Turn Standard ToT（最重要対照） | 4 | ○ | ○ | ○ |
| `G3` | 6-Role ToT（守り50%・攻め50% 指示配分） | 4 | ○ | ○ | ○ |
| `G4` | 6-Role ToT Ablation（助手C抜き・5人版） | 4 | ○ | ○ | ○ |
| `G5` | Role-Free Instruction-Matched ToT（G3とスロット外差分0） | 4 | ○ | ○ | ○ |

### 比較階層と解釈境界
- **Primary Contrast（主要比較）**: `G3 - G2`（構造化全体の効果）
- **Mechanism Contrast（機序比較）**: `G3 - G5`（役割付与固有の効果、同等性マージン Primary ±0.05 / Secondary ±3 点）および `G5 - G2`（チェックリスト効果。95% CI が 0 を跨ぐ場合は確定回避、Pilot では方向性確認に限定）
- **Ablation Contrast（副次比較）**: `G3 - G4`
- **Exploratory ROI（探索的副次解析）**: `G3 - G0_direct`, `G3 - G0_cot`, `G3 - G1`
- **規模**: 12課題 × 5独立反復 ＝ 60ユニット（客観 420回答 / 盲検 240回答 × 3評価者 ＝ 720評価記録）
- **主張スコープ**: `Compute-Matched-Eligible` はトークン・API呼出回数ベースの必要条件であり、実 FLOPs 一致までは主張しない。`reasoning_tokens` 欠測時は `Token-Budget-Matched-Only` に自動限定。

---

## 2. 評価・統計・ROI仕様

- **主要評価項目（Primary）**: 客観正答率（`0 <= O <= 1`：数値照合・自動検証・未見予測・隠しテスト）。
- **副次評価項目（Secondary）**: 対称5軸100点ルーブリック（盲検4群のみ。非盲検3群への欠測補完は禁止）。
- **集計単位**: 課題内反復平均 → **課題均等重み（Task-Equal Weighting）** ＋ **95% 課題単位 Cluster Bootstrap CI**（反復を独立課題として水増ししない）。
- **ROI 指標**:
  - 全7群共通の客観トークン効率: `OPT_g = 1000 * O_bar_g / T_bar_g`（課題均等重み）
  - **3本の2次元 Pareto 前線**（推定費用・総課金トークン・処理時間 vs 客観正答率）。支配判定および実行・予算・評価の三者数値資源照合は丸め前浮動小数点（`rounding_before_comparison: false`, `rel_tol: 0.0`, `abs_tol: 1e-12`）で実施し、資源1件でも欠測・非有限値があれば正式 ROI 集計を拒否。
- **必須3評価者**: `human`, `neon`, `chatgpt`（全員必須、提出時 `raw_scores_sha256` と `packet_sha256` 照合）。評価者間一致度は `ICC(2,1)`, `ICC(3,1)`, `Kendall's W`, `Kendall's tau-b`。
- **盲検性検証**: 採点固定後に実施。チャンスレベル 25% の Wilson 95% CI（運用警告：下限 > 25% または正答率 > 40%）に加え、正式検証として **10,000回パケット内置換検定**（全体・評価者別・G3単独識別率）を算出。

---

## 3. パイロット12課題：3層作問・交差配置（方針B）

4カテゴリ × 3問 ＝ 12問。各カテゴリ正常問題（`is_clean_control: true`、誤反証を減点）を1問配置。

| カテゴリ | 外部 (`external`) | ChatGPT (`chatgpt`) | Neon (`neon`) | 合計 |
|---|---:|---:|---:|---:|
| 実測解剖 (`empirical_anatomy`) | 2 (1) | 1 (0) | 0 | 3 |
| 数理論理 (`logic_trap`) | 2 (1) | 0 | 1 (0) | 3 |
| 構造発見 (`structural_discovery`) | 1 (0) | 1 (1) | 1 (0) | 3 |
| 軽量実装 (`lightweight_implementation`) | 1 (0) | 1 (0) | 1 (1) | 3 |
| **合計** | **6 (2)** | **3 (1)** | **3 (1)** | **12 (4)** |

- **交差配置表の位置づけ（実装整合注記）**：一般規則として外部課題比率は `external >= 50%` とし、`PLAN_A_PILOT_V1` 固定規則として `external == 6`（50.0%・12問中6問）を強制する。上表は `src/task_validator.py` が強制する整数制約（4カテゴリ各3問・各カテゴリ正常問題1問、`external == 6`［全4カテゴリ網羅・正常2問］、`chatgpt == 3`［異なる3カテゴリ・正常1問］、`neon == 3`［異なる3カテゴリ・正常1問］、全12課題で `source_family_id` 一意、`external_sampling_history` の `selected == 6`・`candidate_id` 一意・`selection_rank` 完全一致）を満たす**許容配置例（代表配置）**であり、実装ではこれら整数制約を満たす任意の交差配置を受理する。
- `external` の位置づけ：`previously_used_in_project: false`、`model_training_exposure: "unknown"`（モデル学習履歴上の未見性とは分離）。候補プール凍結ハッシュ確定後の決定的無作為抽出（補欠順位全件保存）。
- `chatgpt` / `neon` の独立作問：共通作問仕様書に基づき、正解・許容規則・自動採点器・正常例/境界例/誤答例を一括納品。G3優位を狙った設問や役割名要求は禁止。

---

## 4. 隔離・Colab CPU クリーンルーム・二段階ロック（方針A & C1-D）

- **アクセス制御**: `G:\マイドライブ\six-role-tot-bench-sealed`（`external_6/`, `chatgpt_3/`, `neon_3/`）は**完全非公開（自分のみ・リンク共有禁止）**。
- **Anti パス隔離ガード**: ローカル実装エージェント（Anti）の参照・操作範囲は `C:\Users\genta\six-role-tot-bench` のみとし、隔離フォルダの読み取り・走査を禁止。
- **Colab CPU クリーンルーム**: 隔離フォルダへのアクセス（`--mode seal` / `--mode audit-run` / `--mode reveal-verify` / `--mode finalize`）は、Anti から分離された Colab CPU ランタイム上の `colab/colab_verify_pilot.py` からのみ実行。
- **Commit-and-Reveal**:
  - 方式：`SHA256_DOMAIN_NONCE_RAW_BYTES`（32バイト独立 nonce 付き）
  - 公開 GitHub には不透明 ID（`A0001` 等）とコミットメントハッシュのみを `preregistered_sealed_hashes.json` として登録し、全試行完了・原得点ロック後に実体と nonce を開示照合。
- **二段階ロック（ハッシュ固定・外部登録）**:
  - 実験前：`preregistration_lock.json`（本番 `PLAN_A_PILOT_V1` では固定タグ既定値禁止。`code_commit_sha`, `code_manifest_sha256`, `public_sealed_manifest_sha256`, `private_index_commitment`, `task_suite_commitment`, `analysis_plan_sha256`, `sampling_protocol_sha256`, `exclusion_policy_sha256`, `claude_audit_policy`［`round_plan`, `reserve_round: 5`, `allowed_not_performed_reasons`］, 本番 `claude_audit_policy.enabled=true` 時は有効64桁hex必須の `prereg_claude_audit_manifest_sha256`［第1・2回が事前登録済み正規の未実施理由に該当する場合も事前監査マニフェストに含めてハッシュ固定］, 任意の `preregistration_commit_sha`, `locked: true` をハッシュ固定・外部登録し、`registration_receipt` で照合）
  - 封印依存ファイル ＆ 候補プール実体：`--mode seal` では本番 `PLAN_A_PILOT_V1` で `--candidate-pool-json` を必須化し（未提供 `CANDIDATE_POOL_REQUIRED`・6件未満 `CANDIDATE_POOL_EMPTY`・選択済み候補の不在/family不一致 `SELECTED_CANDIDATE_NOT_IN_POOL`・SHA-256不一致 `CANDIDATE_POOL_HASH_MISMATCH`）、各課題バンドルが参照するファイル型採点器等の外部ファイルと候補プールを依存マニフェスト（`dependencies` / `dependencies_commitment`）として封印固定する。また必須 `hidden_tests` の各要素に明示的な `expected_score`（0〜1 の有限数値、案 A）を必須化し（欠落時は `HIDDEN_TEST_EXPECTATION_MISSING`、`expected` 単独指定や範囲外等による暗黙 `1.0` フォールバックは禁止し `HIDDEN_TEST_EXPECTATION_UNVERIFIABLE` で即拒否）、`hidden_test_self_verification` で `skipped_count == 0` を強制する。`reveal-verify` / `finalize` では全依存ファイルの隔離ルート内存在・SHA-256 を再照合する（欠落 `SEALED_DEPENDENCY_MISSING`・改変 `SEALED_DEPENDENCY_MISMATCH`）。
  - 実験後：`pre_unblind_lock.json`（`preregistration_lock_sha256` を必須参照し、循環参照を避けた順序で全段階の一次証拠ハッシュ `execution_manifest_sha256`, `budget_manifest_sha256`, `objective_scores_manifest_sha256`, `packet_manifest_sha256`, `raw_scores_manifest_sha256`, `guess_manifest_sha256`, `blind_mapping_commitment`, `exclusion_decisions_sha256`, `claude_audit_manifest_sha256`, `locked: true` をハッシュ固定・外部登録し、`pre_unblind_receipt` で照合）
  - **外部正本ピン留め・ローカル整合性・本番公開サインオフ条件**：`--mode audit-run` / `--mode finalize` は `--expected-stage1-receipt-sha256`, `--expected-stage2-receipt-sha256`, `--external-provenance-json` により外部固定記録（GitHub 固定コミット等）からの receipt SHA-256 ピン留め照合に対応する（不一致時は `EXTERNAL_RECEIPT_IDENTITY_MISMATCH` で即拒否）。出力 JSON では `local_receipt_consistent` と `external_receipt_pinned` を明確に分離し、外部ピン留め参照が与えられないローカル単独実行では `external_receipt_pinned: false` を明示する。さらに `finalize` では本番公開サインオフ条件として **`publication_authorized`**（`formal_release_allowed == true and local_receipt_consistent == true and external_receipt_pinned == true and len(error_codes) == 0`）を出力する。
  - **検証失敗時の採点器未実行保証（`NOT_RUN` 状態分離）＆ 検証済みソースバイト列の直接コンパイル実行**：`--mode finalize` にて `reveal-verify`（`passed` / `sealed_suite_verified` / `reveal_verified`）が 1 つでも失敗した場合、課題バンドルおよび外部採点器の読み込み・再採点・再匿名化を**一切実行せず**、`objective_score_replay` / `blind_response_replay` を `status: "NOT_RUN"`（`reason: "SEALED_EVIDENCE_VERIFICATION_FAILED"`, `not_run_count: 420 / 240`）として返す。またファイル型 Python 採点器の全実行経路（単件・バッチ・封印時自己試験）において、親プロセスでの起動直前 SHA-256 再照合に加え、実行子プロセス（`python -B` ＋ `PYTHONDONTWRITEBYTECODE=1`）内で `.py` ソースバイト列を 1 回だけ読み取り、封印済み期待 SHA-256 と照合に成功した**同一バイト列のみ**を `compile(..., dont_inherit=True)` ＋ `exec()` で直接実行する（`spec.loader.exec_module()` は完全撤去）。これにより既存 `.pyc` バイトコードキャッシュの有無によって自己試験・客観得点・再採点結果・公開判定が変化しないことを保証する。なお Cycle 1 のファイル型採点器は単一ソースファイルで完結させ、追加の独自ローカルモジュールを import しない運用制約を事前登録する。
  - **各モードの `passed` と最終公開許可 `formal_release_allowed` の完全分離**：`--mode seal`（`sealing_allowed`）・`--mode audit-run`（`analysis_integrity_passed`）・`--mode reveal-verify`（`reveal_verified`）の単独実行では常に `formal_release_allowed: false` とする。統合ゲート **`--mode finalize`** にて、(1) Stage 1/2 receipt 照合（および外部ピン留め照合）、(2) 3 実ポリシーファイル SHA-256 照合、(3) 封印済み全課題・全属性・全依存ファイル（採点器等）の開示再検証、(4) 一次証拠再構築と提出ユニット完全一致（`target_commit_sha`・`blinded` 含む）、(5) 420 件保存回答実体・実行・客観採点の三者ハッシュ一致および資源数値照合（`rounding_before_comparison: false`, `rel_tol: 0.0`, `abs_tol: 1e-12`）、(6) **保存回答 420 件の採点器完全再採点（`objective_score_replay_verified` / `abs_tol=1e-12` / 不一致時 `OBJECTIVE_SCORE_REPLAY_MISMATCH`）**、(7) **盲検本文 240 件の `anonymize_single_response` 完全再匿名化バイト一致照合（`blind_response_replay_verified` / 不一致時 `BLIND_RESPONSE_REPLAY_MISMATCH`）**、(8) 予算 5% 監査・正式 OPT/Pareto、(9) Claude 予定 4 ラウンド完全性・登録済み未実施理由・Stage 1/2 マニフェストハッシュ整合、(10) ランタイム自己コード同一性、(11) 全入力ファイル前後バイト列非破壊保持の **全 13 条件（`release_gate_checks`）が PASS したときのみ** `formal_release_allowed: true` を許可する。
- **異常試行の扱い**: 事前登録前の試運転では修正・破棄可。本番 420 回答実行後は**削除・上書き禁止**（自動フラグ付けし、全試行解析＋事前登録済み感度分析を併記）。

---

## 5. Claude 抜き打ち敵対的監査官（方針C）

- **原則**: 解答者（G0〜G5）および正式3評価者（`human`, `neon`, `chatgpt`）には Claude を一切参加させない（`audit_only` 混入はコードで即拒否）。
- **投入枠（推奨4回・上限5回）**:
  1. 事前登録前：数理・実測 6 問の採点器監査
  2. 事前登録前：構造発見・実装 6 問の採点器監査
  3. 回答固定後：層別無作為抽出 8 パケット（32回答）の敵対的リーク監査
  4. 原得点固定後：評価者間乖離（総得点差15点以上または単一軸差8点以上）の参考裁定
  5. 予備：重大欠陥の再確認
- **修正境界**: 登録前のみ修正可。実行開始後は凍結維持（結果に応じた個別修正や Claude 判断による勝者変更は禁止）。

---

## 6. 不変の科学ガード ＆ 進捗ゲート

- **科学ガード**: `AST assert == 0` / `.tex,.pdf == 0`（PURE DISCOVERY） / LF 改行統一・SHA-256 マニフェスト 100% 一致 / 欠損補完禁止 / G3-G5 テンプレートスロット外差分 0。
- **ゲート**: Commit 12 完了 → `CYCLE_1_VERIFIED_SOURCE_BYTE_EXECUTION_CLOSURE_AUDIT` → Cycle 1 作問・Colab 封印 → 本番実行。
