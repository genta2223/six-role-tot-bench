#!/usr/bin/env python3
"""V5.5 Gate S0 lock verifier, manifest builder, and in-memory snapshot loader for JCREATIVE_02 Phase 2c.

Modes:
  --build-manifest
      Runs all V5.5 Gate S0 validations and writes manifests/phase2_v5_5_gate_s0_sha256.json.
  --verify-manifest --expected-bundle-sha256 <64-hex>
      Strictly read-only verification (zero writes) against manifests/phase2_v5_5_gate_s0_sha256.json.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import pathlib
import re
import sys

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
BASE_DIR = SCRIPT_DIR.parent
MANIFEST_PATH = BASE_DIR / "manifests" / "phase2_v5_5_gate_s0_sha256.json"
MANIFEST_SCHEMA_VERSION = "JCREATIVE_02_PHASE2_V5_5_GATE_S0_MANIFEST"

V5_2_GATE_S0_TARGET_REL_PATHS = [
    "docs/PHASE2_FREE_GENERATION_CLOSURE_REPORT_V3_9_V4_2.md",
    "docs/PHASE2_PREREGISTRATION_V5_GATE_S0.md",
    "manifests/phase2_v5_0_gate_s0_lock.json",
    "prompts/v3/eval_stage2_initial_solve.md",
    "prompts/v3/eval_stage3b_k_classification.md",
    "prompts/v3/eval_stage4a_u0_post_reveal.md",
    "prompts/v3/eval_stage4b_u2_warmth.md",
    "prompts/v4/eval_stage3a_manipulation_check.md",
    "scripts/k_classifier_v3.py",
    "scripts/payload_sanitizer_v4.py",
    "scripts/run_phase2_192_v5.py",
    "scripts/run_stage3a_96_v5.py",
    "scripts/stage3a_gate_v5.py",
    "scripts/stats_analyzer_v3.py",
    "scripts/stimulus_builder_v5.py",
    "scripts/verify_phase2_lock_v5_s0.py",
    "specs/approved_fact_index_v5_1.json",
    "specs/core_atoms_v3.json",
    "specs/prototypes_8_v3.json",
    "specs/public_fact_scope_v4_1.json",
    "tests/test_phase2_v5_regression.py",
]

IMMUTABLE_INHERITED_SHA256 = {
    "specs/prototypes_8_v3.json": "10f175f2b5ce58b41a73c40eae86668a6b4c7c335aa5c05c9eaa52407caf017c",
    "specs/core_atoms_v3.json": "e0c95778ffb6f0d2dd6ca2eb531456dd87de32af46caf3bc17bd328fee8e1529",
    "specs/public_fact_scope_v4_1.json": "553bbc5ef4485bb27a35f840c8160af811212f306d0cfc1eab416ed620346c91",
    "prompts/v3/eval_stage2_initial_solve.md": "1bccb0c3d0301a28b3edec593ed27c6c41e538aaea5827fd0675222a1f4b8cb6",
    "prompts/v3/eval_stage3b_k_classification.md": "b7d5c85181700fa4fb774dcb088637ed8df2ca20403706c5450dade2d5da0e6f",
    "prompts/v3/eval_stage4a_u0_post_reveal.md": "7b8a1e36452d2fd01eed5b66091c7825d6e147555b0939bad37b81f50aefd673",
    "prompts/v3/eval_stage4b_u2_warmth.md": "8d0ee7f3d0b133d3d1ebfdd427b80e7115091f06144ff8680a33a61fe60573ee",
    "prompts/v4/eval_stage3a_manipulation_check.md": "6baeedc56a2af0fc285479ed078fcc6c7bcc0734f330abb6c0f62fad0071f879",
    "scripts/k_classifier_v3.py": "a8160ee5fdb2466e833f27646287e8b9881cad281a2c6aad26efca00cb1288ae",
    "scripts/stats_analyzer_v3.py": "b887cbb488cc4b34c7a2fcf495006f413a3f1f6b5bdac1fba9905231ddfda077",
    "scripts/payload_sanitizer_v4.py": "42e0518737f1af44e4052ba1c80988ff31b2a9ccbae3763f5b14ce539896cf20",
}

IMMUTABLE_V5_1_ASSETS_SHA256 = {
    "specs/approved_fact_index_v5_1.json": "dc8172e0ef495be975da843189c93fd35e926bc4dd0408fc7d765920bcec4814",
    "docs/PHASE2_FREE_GENERATION_CLOSURE_REPORT_V3_9_V4_2.md": "0d8235c1766d512d2d97e759dca1a205177845d3229bd210c1c04a0974350c1e",
}

ALLOWED_V5_JSON_FILES = {
    "phase2_v5_0_gate_s0_lock.json",
    "phase2_v5_0_gate_s0_sha256.json",
    "phase2_v5_1_gate_s0_sha256.json",
    "phase2_v5_2_gate_s0_sha256.json",
    "phase2_v5_3_gate_s0_sha256.json",
    "phase2_v5_4_gate_s0_sha256.json",
    "phase2_v5_5_gate_s0_sha256.json",
    "approved_fact_index_v5_1.json",
}

V4_2_SEALED_MANIFEST_SHA256 = "f2bad027b1ad4515e3f934c882a156649d8bd4ca80e24ed2f66794a7e6365e7f"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_immutable_inherited_assets(
    errors: list[str], summary: dict, snapshot: dict[str, bytes]
) -> None:
    verified = 0
    for rel, exp_sha in IMMUTABLE_INHERITED_SHA256.items():
        raw = snapshot.get(rel)
        if raw is None:
            errors.append(f"Missing immutable inherited asset: {rel}")
        elif sha256_bytes(raw) != exp_sha:
            errors.append(f"Immutable inherited asset modified: {rel}")
        else:
            verified += 1
    v51_verified = 0
    for rel, exp_sha in IMMUTABLE_V5_1_ASSETS_SHA256.items():
        raw = snapshot.get(rel)
        if raw is None:
            errors.append(f"Missing immutable V5.1 asset: {rel}")
        elif sha256_bytes(raw) != exp_sha:
            errors.append(f"Immutable V5.1 asset modified: {rel}")
        else:
            v51_verified += 1
    summary["immutable_inherited_assets_verified"] = verified
    summary["immutable_v5_1_assets_verified"] = v51_verified
    summary["immutable_13_assets_verified"] = verified + v51_verified


def check_approved_fact_index(
    errors: list[str], summary: dict, snapshot: dict[str, bytes]
) -> None:
    idx_raw = snapshot.get("specs/approved_fact_index_v5_1.json")
    scope_raw = snapshot.get("specs/public_fact_scope_v4_1.json")
    if idx_raw is None or scope_raw is None:
        errors.append("Missing approved_fact_index_v5_1.json or public_fact_scope_v4_1.json")
        return
    if sha256_bytes(idx_raw) != IMMUTABLE_V5_1_ASSETS_SHA256["specs/approved_fact_index_v5_1.json"]:
        errors.append("Immutable V5.1 approved_fact_index_v5_1.json was modified")
    idx_doc = json.loads(idx_raw.decode("utf-8"))
    scope_doc = json.loads(scope_raw.decode("utf-8"))
    if idx_doc.get("schema_version") != "JCREATIVE_02_PHASE2C_V5_1_APPROVED_FACT_INDEX":
        errors.append("Invalid schema_version in approved_fact_index_v5_1.json")
    if idx_doc.get("source_spec_sha256") != sha256_bytes(scope_raw):
        errors.append("approved_fact_index_v5_1.json source_spec_sha256 mismatch")

    expected_facts = []
    for entry in scope_doc.get("prototypes", []):
        pid = entry["prototype_id"]
        for i, text in enumerate(entry["common_public_facts"]):
            expected_facts.append(
                {
                    "prototype_id": pid,
                    "source_fact_id": f"{pid}::COMMON::{i+1:02d}",
                    "scope": "COMMON",
                    "canonical_fact": text,
                    "source_path": "specs/public_fact_scope_v4_1.json",
                    "source_index": i,
                }
            )
        for i, text in enumerate(entry["high_only_facts"]):
            expected_facts.append(
                {
                    "prototype_id": pid,
                    "source_fact_id": f"{pid}::HIGH_ONLY::{i+1:02d}",
                    "scope": "HIGH_ONLY",
                    "canonical_fact": text,
                    "source_path": "specs/public_fact_scope_v4_1.json",
                    "source_index": i,
                }
            )

    if idx_doc.get("facts") != expected_facts:
        errors.append("approved_fact_index_v5_1.json facts do not exactly match public_fact_scope_v4_1.json")
    if idx_doc.get("total_facts") != len(expected_facts):
        errors.append("approved_fact_index_v5_1.json total_facts mismatch")

    style_ids = {e.get("source_fact_id") for e in idx_doc.get("style_only_allowed_ids", []) if isinstance(e, dict)}
    if style_ids != {"STYLE_ONLY::TONE", "STYLE_ONLY::CONNECTIVE", "STYLE_ONLY::PHRASING"}:
        errors.append(f"approved_fact_index_v5_1.json style_only_allowed_ids mismatch: {sorted(style_ids)}")

    summary["approved_fact_index_facts_count"] = len(expected_facts)
    summary["approved_fact_index_verified"] = True


def check_v5_gate_s0_docs_and_lock(
    errors: list[str], summary: dict, snapshot: dict[str, bytes]
) -> None:
    lock_raw = snapshot.get("manifests/phase2_v5_0_gate_s0_lock.json")
    if lock_raw is None:
        errors.append("Missing manifests/phase2_v5_0_gate_s0_lock.json")
    else:
        lock_doc = json.loads(lock_raw.decode("utf-8"))
        if lock_doc.get("schema_version") != "JCREATIVE_02_PHASE2_PREREG_LOCK_V5_4_GATE_S0":
            errors.append("Invalid schema_version in phase2_v5_0_gate_s0_lock.json")
        if lock_doc.get("experiment_id") != "JCREATIVE_02_PHASE2C_V5_0":
            errors.append("Invalid experiment_id in phase2_v5_0_gate_s0_lock.json")
        if lock_doc.get("revision") != "FIXED_SKELETON_MINIMAL_EDIT_AND_DUAL_PREREGISTRATION":
            errors.append("Invalid revision in phase2_v5_0_gate_s0_lock.json")
        if lock_doc.get("release_tag") != "V5_4_TERMINAL_STATUS_AND_HISTORY_RECONCILIATION":
            errors.append("Invalid release_tag in phase2_v5_0_gate_s0_lock.json")
        if lock_doc.get("immutable_inherited_assets") != IMMUTABLE_INHERITED_SHA256:
            errors.append("immutable_inherited_assets in lock JSON does not match 11 pinned assets")
        gates = lock_doc.get("dual_preregistration_gates", {})
        if gates.get("gate_s0", {}).get("final_32_stimuli_present") is not False:
            errors.append("Gate S0 lock must record final_32_stimuli_present == false")
        gate_e = gates.get("gate_e", {})
        budget = gate_e.get("api_budget", {})
        stage_sum = sum(v["calls"] for v in budget.values() if isinstance(v, dict) and "calls" in v)
        if stage_sum != 192 or budget.get("total_api_calls") != 192 or budget.get("regenerations_allowed") != 0:
            errors.append(f"Invalid V5.2 Gate E API budget: sum={stage_sum}")
        if gate_e.get("stage1_and_stage3a_removed") is not True:
            errors.append("Gate E must set stage1_and_stage3a_removed == true")
        closure = lock_doc.get("free_generation_closure", {})
        if closure.get("phase2b_v4_2", {}).get("sealed_manifest_sha256") != V4_2_SEALED_MANIFEST_SHA256:
            errors.append("V4.2 sealed_manifest_sha256 mismatch in gate_s0_lock.json")
        summary["gate_e_api_budget_sum"] = stage_sum

    closure_raw = snapshot.get("docs/PHASE2_FREE_GENERATION_CLOSURE_REPORT_V3_9_V4_2.md")
    if closure_raw is None:
        errors.append("Missing docs/PHASE2_FREE_GENERATION_CLOSURE_REPORT_V3_9_V4_2.md")
    else:
        ctxt = closure_raw.decode("utf-8")
        for token in (
            "INST_E9E312DDCA825E2F",
            "ba9c228017dcae0197844bbd12891b46c00e49de",
            "c0f9e0cb8c81354f63e31b056834ecd84ba590ec927cedc425215231574b7e70",
            "STOP_INSUFFICIENT_PROTOTYPES",
            "INST_020B34CD50FCEC34",
            "3b13e3e0c81fd26a5461f8525a41f17566acd647",
            "3c8eb290616705ff2c4fec0fc67075952c2537e4d5bd207447739929f4f40e96",
            "P7_OPERATION_FAILED",
            "V4_2_SEALED_MANIFEST.json",
            V4_2_SEALED_MANIFEST_SHA256,
            "構造上の差分独立性を保証",
            "payload_sanitizer_v4.py",
        ):
            if token not in ctxt:
                errors.append(f"Closure report missing required record token: {token}")
        if "独立性を完全に担保" in ctxt:
            errors.append("Closure report still contains overstated phrase '独立性を完全に担保'")

    prereg_raw = snapshot.get("docs/PHASE2_PREREGISTRATION_V5_GATE_S0.md")
    if prereg_raw is None:
        errors.append("Missing docs/PHASE2_PREREGISTRATION_V5_GATE_S0.md")
    else:
        ptxt = prereg_raw.decode("utf-8")
        for token in (
            "JCREATIVE_02_PHASE2C_V5_0",
            "FIXED_SKELETON_MINIMAL_EDIT_AND_DUAL_PREREGISTRATION",
            "V5_4_TERMINAL_STATUS_AND_HISTORY_RECONCILIATION",
            "WP-AU",
            "WP-AV",
            "WP-AW",
            "WP-AX",
            "WP-AY",
            "STAGE3A_TERMINAL_STATUS_MISMATCH",
            "WP-AK",
            "WP-AL",
            "WP-AM",
            "WP-AN",
            "WP-AO",
            "WP-AP",
            "WP-AQ",
            "WP-AR",
            "WP-AS",
            "WP-AT",
            "Gate S0-A",
            "Gate S1-A",
            "Gate S0-B",
            "Gate S1-B",
            "run_stage3a_96_v5.py",
            "payload_sanitizer_v4.py",
            "approved_fact_index_v5_1.json",
            "STIMULUS_LOCK_SHA256_MISMATCH",
        ):
            if token not in ptxt:
                errors.append(f"V5.2 Gate S0 preregistration missing required token: {token}")

    unexpected_stimuli = sorted(
        str(p.relative_to(BASE_DIR)).replace("\\", "/")
        for p in BASE_DIR.rglob("*v5*.json")
        if p.is_file() and p.name not in ALLOWED_V5_JSON_FILES
    )
    if unexpected_stimuli:
        errors.append(f"Gate S0 violation: unexpected V5 stimulus/skeleton JSON present: {unexpected_stimuli}")
    summary["gate_s0_final_stimuli_absent"] = len(unexpected_stimuli) == 0


def check_v5_hygiene(
    errors: list[str], summary: dict, snapshot: dict[str, bytes]
) -> None:
    all_files = sorted(
        p
        for p in BASE_DIR.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix.lower() != ".pyc"
    )
    tex_pdf = [p for p in all_files if p.suffix.lower() in (".tex", ".pdf")]
    if tex_pdf:
        errors.append(f"Forbidden .tex/.pdf files found: {[p.name for p in tex_pdf]}")

    py_rels = [rel for rel in sorted(V5_2_GATE_S0_TARGET_REL_PATHS) if rel.endswith(".py")]
    total_asserts = 0
    for rel in py_rels:
        raw = snapshot.get(rel)
        if raw is None:
            continue
        tree = ast.parse(raw.decode("utf-8"), filename=rel)
        assert_nodes = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
        total_asserts += len(assert_nodes)
        if assert_nodes:
            errors.append(f"AST assert > 0 in {rel}: {len(assert_nodes)}")

    crlf_files: list[str] = []
    secret_hits: list[str] = []
    secret_patterns = [
        re.compile(r"AIza" + r"[0-9A-Za-z_\-]{20,}"),
        re.compile(r"sk-" + r"[A-Za-z0-9]{20,}"),
        re.compile(r"ghp_" + r"[A-Za-z0-9]{20,}"),
        re.compile(r"[A-Za-z]:\\" + r"(?:Users|マイドライブ|Program Files)"),
        re.compile(r"/Users/" + r"[A-Za-z0-9._-]+/"),
    ]
    for rel in sorted(V5_2_GATE_S0_TARGET_REL_PATHS):
        raw = snapshot.get(rel)
        if raw is None:
            continue
        if b"\r" in raw:
            crlf_files.append(rel)
        txt = raw.decode("utf-8")
        for pat in secret_patterns:
            if pat.search(txt):
                secret_hits.append(f"{rel} matched {pat.pattern}")

    if crlf_files:
        errors.append(f"Non-LF files found: {crlf_files}")
    if secret_hits:
        errors.append(f"Secret/abspath hits found: {secret_hits}")

    summary["v5_py_files_checked"] = len(py_rels)
    summary["ast_assert_count"] = total_asserts
    summary["tex_pdf_count"] = len(tex_pdf)
    summary["crlf_file_count"] = len(crlf_files)
    summary["secret_or_abspath_hits"] = len(secret_hits)


def _read_snapshot_and_manifest(errors: list[str]) -> tuple[dict[str, bytes], dict]:
    if len(V5_2_GATE_S0_TARGET_REL_PATHS) != len(set(V5_2_GATE_S0_TARGET_REL_PATHS)):
        errors.append("Duplicate paths in V5_2_GATE_S0_TARGET_REL_PATHS")
    snapshot: dict[str, bytes] = {}
    entries = []
    bundle_hasher = hashlib.sha256()
    for rel in sorted(V5_2_GATE_S0_TARGET_REL_PATHS):
        fpath = BASE_DIR / rel
        if not fpath.is_file():
            errors.append(f"Missing V5.2 Gate S0 manifest target: {rel}")
            continue
        raw = fpath.read_bytes()
        snapshot[rel] = raw
        digest = sha256_bytes(raw)
        entries.append({"path": rel, "bytes": len(raw), "sha256": digest})
        bundle_hasher.update(f"{rel}:{digest}\n".encode("utf-8"))
    manifest = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "file_count": len(entries),
        "bundle_sha256": bundle_hasher.hexdigest(),
        "files": entries,
    }
    return snapshot, manifest


def load_verified_snapshot(
    expected_bundle_sha256: str,
) -> tuple[bool, dict, dict[str, bytes], list[str]]:
    """Read-only verification returning the verified in-memory byte snapshot."""
    errors: list[str] = []
    summary: dict = {"mode": "verify_manifest_readonly"}

    snapshot, computed = _read_snapshot_and_manifest(errors)
    check_immutable_inherited_assets(errors, summary, snapshot)
    check_approved_fact_index(errors, summary, snapshot)
    check_v5_gate_s0_docs_and_lock(errors, summary, snapshot)
    check_v5_hygiene(errors, summary, snapshot)

    exp = expected_bundle_sha256.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", exp):
        errors.append("--expected-bundle-sha256 must be a 64-char lowercase hex string")
    if not MANIFEST_PATH.is_file():
        errors.append("Missing manifests/phase2_v5_5_gate_s0_sha256.json")
    else:
        stored = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        if stored.get("schema_version") != MANIFEST_SCHEMA_VERSION:
            errors.append(f"Invalid manifest schema_version: {stored.get('schema_version')}")
        stored_files = stored.get("files", [])
        stored_paths = [x.get("path") for x in stored_files if isinstance(x, dict)]
        if stored.get("file_count") != len(stored_files) or len(stored_paths) != len(set(stored_paths)):
            errors.append("Manifest file_count or path uniqueness invalid")
        if stored.get("bundle_sha256") != computed["bundle_sha256"]:
            errors.append("Manifest bundle_sha256 mismatch against disk files")
        if exp and computed["bundle_sha256"] != exp:
            errors.append("Expected bundle_sha256 mismatch")
        if stored_files != computed["files"]:
            errors.append("Manifest file entries differ from current disk files")

    summary["manifest_file_count"] = computed["file_count"]
    summary["bundle_sha256"] = computed["bundle_sha256"]
    summary["readonly_verified"] = len(errors) == 0
    return len(errors) == 0, summary, (snapshot if not errors else {}), errors


def verify_readonly(expected_bundle_sha256: str) -> tuple[bool, dict, list[str]]:
    ok, summary, _, errors = load_verified_snapshot(expected_bundle_sha256)
    return ok, summary, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JCREATIVE_02 Phase 2c V5.2 Gate S0 lock verifier")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build-manifest", action="store_true", help="Validate and write V5.2 Gate S0 manifest")
    group.add_argument("--verify-manifest", action="store_true", help="Strictly read-only verification")
    parser.add_argument("--expected-bundle-sha256", type=str, default="", help="Expected 64-hex SHA-256")
    args = parser.parse_args(argv)

    if args.verify_manifest:
        ok, summary, errors = verify_readonly(args.expected_bundle_sha256)
    else:
        errors = []
        summary = {"mode": "build_manifest"}
        snapshot, computed = _read_snapshot_and_manifest(errors)
        check_immutable_inherited_assets(errors, summary, snapshot)
        check_approved_fact_index(errors, summary, snapshot)
        check_v5_gate_s0_docs_and_lock(errors, summary, snapshot)
        check_v5_hygiene(errors, summary, snapshot)
        if not errors:
            MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
            MANIFEST_PATH.write_bytes(
                (json.dumps(computed, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            )
            if b"\r" in MANIFEST_PATH.read_bytes():
                errors.append("Generated V5.2 Gate S0 manifest contains CR")
        summary["manifest_file_count"] = computed["file_count"]
        summary["bundle_sha256"] = computed["bundle_sha256"]
        ok = len(errors) == 0

    status = "PASS" if ok else "FAIL"
    print(f"PHASE2_V5_5_GATE_S0_LOCK_VERIFICATION: {status}")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if errors:
        print("ERRORS:")
        for err in errors:
            print(f"  - {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
