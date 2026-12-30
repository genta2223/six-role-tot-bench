#!/usr/bin/env python3
"""V4.2 lock verifier, manifest builder, and in-memory snapshot loader for JCREATIVE_02 Phase 2.

Modes:
  --build-manifest
      Runs all V4.2 validations and writes manifests/phase2_v4_2_sha256.json.
  --verify-manifest --expected-bundle-sha256 <64-hex>
      Strictly read-only verification (zero writes) against manifests/phase2_v4_2_sha256.json.
"""

from __future__ import annotations

import argparse
import ast
import collections
import hashlib
import json
import pathlib
import re
import sys

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
BASE_DIR = SCRIPT_DIR.parent
MANIFEST_PATH = BASE_DIR / "manifests" / "phase2_v4_2_sha256.json"
MANIFEST_SCHEMA_VERSION = "JCREATIVE_02_PHASE2_V4_2_MANIFEST"

V4_1_TARGET_REL_PATHS = [
    "docs/PHASE1_OVERLAP_COMPARISON_V3.md",
    "docs/PHASE2_PREREGISTRATION_V4.md",
    "docs/V3_TO_V4_CHANGELOG.md",
    "manifests/phase2_preregistration_lock_v4.json",
    "prompts/v3/eval_stage2_initial_solve.md",
    "prompts/v3/eval_stage3b_k_classification.md",
    "prompts/v3/eval_stage4a_u0_post_reveal.md",
    "prompts/v3/eval_stage4b_u2_warmth.md",
    "prompts/v4/eval_stage3a_manipulation_check.md",
    "prompts/v4/gen_C00_I_HIGH_D_OFF.md",
    "prompts/v4/gen_C01_I_HIGH_D_ON.md",
    "prompts/v4/gen_C10_I_LOW_D_OFF.md",
    "prompts/v4/gen_C11_I_LOW_D_ON.md",
    "scripts/k_classifier_v3.py",
    "scripts/payload_sanitizer_v4.py",
    "scripts/run_phase2_256_v4.py",
    "scripts/stats_analyzer_v3.py",
    "scripts/verify_phase2_lock_v4.py",
    "scripts/work_lock_gate_v4.py",
    "specs/core_atoms_v3.json",
    "specs/prototypes_8_v3.json",
    "specs/public_fact_scope_v4_1.json",
    "tests/test_phase2_v4_regression.py",
]
V4_0_TARGET_REL_PATHS = V4_1_TARGET_REL_PATHS

# Six immutable scientific assets pinned to V3.9/V4.0
IMMUTABLE_V3_9_SCIENTIFIC_SHA256 = {
    "specs/prototypes_8_v3.json": "10f175f2b5ce58b41a73c40eae86668a6b4c7c335aa5c05c9eaa52407caf017c",
    "specs/core_atoms_v3.json": "e0c95778ffb6f0d2dd6ca2eb531456dd87de32af46caf3bc17bd328fee8e1529",
    "prompts/v3/eval_stage2_initial_solve.md": "1bccb0c3d0301a28b3edec593ed27c6c41e538aaea5827fd0675222a1f4b8cb6",
    "prompts/v3/eval_stage3b_k_classification.md": "b7d5c85181700fa4fb774dcb088637ed8df2ca20403706c5450dade2d5da0e6f",
    "prompts/v3/eval_stage4a_u0_post_reveal.md": "7b8a1e36452d2fd01eed5b66091c7825d6e147555b0939bad37b81f50aefd673",
    "prompts/v3/eval_stage4b_u2_warmth.md": "8d0ee7f3d0b133d3d1ebfdd427b80e7115091f06144ff8680a33a61fe60573ee",
}
IMMUTABLE_V3_9_ANALYSIS_SHA256 = {
    "scripts/k_classifier_v3.py": "a8160ee5fdb2466e833f27646287e8b9881cad281a2c6aad26efca00cb1288ae",
    "scripts/stats_analyzer_v3.py": "b887cbb488cc4b34c7a2fcf495006f413a3f1f6b5bdac1fba9905231ddfda077",
}
IMMUTABLE_V4_1_SCIENTIFIC_SHA256 = {
    "specs/public_fact_scope_v4_1.json": "553bbc5ef4485bb27a35f840c8160af811212f306d0cfc1eab416ed620346c91",
    "prompts/v4/gen_C00_I_HIGH_D_OFF.md": "fcdad2d6682d723eee36da64d594919c4546ac8fb4f70f59e543746434d15c64",
    "prompts/v4/gen_C01_I_HIGH_D_ON.md": "9147c5d279ca4ee7376af3333153a061db4ebf3fd0610553184cceff2b280de4",
    "prompts/v4/gen_C10_I_LOW_D_OFF.md": "12152a3702e98656abbade78cc3b6e35ad763c629a3a20ae562f56378bce132b",
    "prompts/v4/gen_C11_I_LOW_D_ON.md": "af5d942510f9caea9ee115b479880cedff02d87cb10ebbc7f8f8bccefcad8de5",
    "prompts/v4/eval_stage3a_manipulation_check.md": "6baeedc56a2af0fc285479ed078fcc6c7bcc0734f330abb6c0f62fad0071f879",
}

VALID_OVERLAP_STATUS = {
    "EXACT_DUPLICATE",
    "NEAR_DUPLICATE",
    "KNOWN_MECHANISM_NEW_SETTING",
    "NO_MATCH_FOUND",
    "NOT_CHECKED",
}

GEN_PROMPTS = [
    "prompts/v4/gen_C00_I_HIGH_D_OFF.md",
    "prompts/v4/gen_C01_I_HIGH_D_ON.md",
    "prompts/v4/gen_C10_I_LOW_D_OFF.md",
    "prompts/v4/gen_C11_I_LOW_D_ON.md",
]

EVAL_PROMPTS = [
    "prompts/v3/eval_stage2_initial_solve.md",
    "prompts/v4/eval_stage3a_manipulation_check.md",
    "prompts/v3/eval_stage3b_k_classification.md",
    "prompts/v3/eval_stage4a_u0_post_reveal.md",
    "prompts/v3/eval_stage4b_u2_warmth.md",
]

SLOT_NAMES = ["CONDITION_ID", "INFO_LEVEL", "EMOTION_D"]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_v4_prototypes_and_atoms(errors: list[str], summary: dict, snapshot: dict[str, bytes]) -> None:
    p_bytes = snapshot.get("specs/prototypes_8_v3.json")
    a_bytes = snapshot.get("specs/core_atoms_v3.json")
    if p_bytes is None or a_bytes is None:
        errors.append("Missing prototypes or core_atoms JSON")
        return

    for rel, exp_sha in {
        **IMMUTABLE_V3_9_SCIENTIFIC_SHA256,
        **IMMUTABLE_V3_9_ANALYSIS_SHA256,
        **IMMUTABLE_V4_1_SCIENTIFIC_SHA256,
    }.items():
        raw = snapshot.get(rel)
        if raw is None:
            errors.append(f"Missing immutable V3.9/V4.1 asset: {rel}")
        elif sha256_bytes(raw) != exp_sha:
            errors.append(f"Immutable V3.9/V4.1 asset modified: {rel}")

    s_bytes = snapshot.get("specs/public_fact_scope_v4_1.json")
    if s_bytes is None:
        errors.append("Missing specs/public_fact_scope_v4_1.json")
    else:
        sdata = json.loads(s_bytes.decode("utf-8"))
        if sdata.get("schema_version") != "JCREATIVE_02_PHASE2_PUBLIC_FACT_SCOPE_V4_1":
            errors.append("Invalid schema_version in public_fact_scope_v4_1.json")
        s_protos = sdata.get("prototypes", [])
        if [x.get("prototype_id") for x in s_protos] != [f"P2_U0{i}" for i in range(1, 9)]:
            errors.append("public_fact_scope_v4_1.json prototype_ids mismatch")
        for se in s_protos:
            spid = se.get("prototype_id", "UNKNOWN")
            for k in ("common_public_facts", "high_only_facts", "prohibited_solution_facts", "world_reference_facts"):
                val = se.get(k)
                if not isinstance(val, list) or not val:
                    errors.append(f"public_fact_scope_v4_1:{spid}:{k} must be non-empty list")
            cset = set(se.get("common_public_facts", []))
            hset = set(se.get("high_only_facts", []))
            pset = set(se.get("prohibited_solution_facts", []))
            if cset & pset:
                errors.append(f"public_fact_scope_v4_1:{spid}:common intersects prohibited")
            if cset & hset:
                errors.append(f"public_fact_scope_v4_1:{spid}:common intersects high_only")

    pdata = json.loads(p_bytes.decode("utf-8"))
    adata = json.loads(a_bytes.decode("utf-8"))

    protos = pdata.get("prototypes", [])
    pids = [p.get("prototype_id") for p in protos]
    expected_ids = [f"P2_U0{i}" for i in range(1, 9)]
    if pids != expected_ids:
        errors.append(f"Prototype IDs mismatch: {pids}")

    cat_counts: collections.Counter[str] = collections.Counter()
    truth_diffs: dict[str, int] = {}
    odayaka_count = 0
    for p in protos:
        pid = p.get("prototype_id", "UNKNOWN")
        cat_counts[p.get("category", "")] += 1
        off_t = p.get("shared_truth_d_off", "")
        on_t = p.get("shared_truth_d_on", "")
        if not off_t or not on_t or off_t == on_t:
            errors.append(f"{pid}: shared_truth_d_off/on must both exist and differ")
        if "穏やか" in on_t:
            odayaka_count += 1
        diff = len(on_t) - len(off_t)
        truth_diffs[pid] = diff
        if abs(diff) > 6:
            errors.append(f"{pid}: truth char diff exceeds +-6 ({diff})")
        if len(p.get("high_info_elements", [])) != 1:
            errors.append(f"{pid}: expected len(high_info_elements) == 1")
        if len(p.get("low_info_omissions", [])) < 1:
            errors.append(f"{pid}: expected len(low_info_omissions) >= 1")

    if len(cat_counts) != 4 or any(v != 2 for v in cat_counts.values()):
        errors.append(f"Category balance must be 4x2, got {dict(cat_counts)}")

    atoms_list = adata.get("prototypes", [])
    if sorted(a.get("prototype_id") for a in atoms_list) != expected_ids:
        errors.append("core_atoms_v3 prototype_id mismatch")

    summary["v4_prototypes_count"] = len(protos)
    summary["v4_category_counts"] = dict(sorted(cat_counts.items()))
    summary["v4_truth_len_diffs"] = truth_diffs
    summary["v4_d_on_odayaka_count"] = odayaka_count
    summary["immutable_v3_9_scientific_assets_verified"] = len(IMMUTABLE_V3_9_SCIENTIFIC_SHA256)
    summary["immutable_v3_9_analysis_modules_verified"] = len(IMMUTABLE_V3_9_ANALYSIS_SHA256)
    summary["immutable_v4_1_scientific_assets_verified"] = len(IMMUTABLE_V4_1_SCIENTIFIC_SHA256)
    summary["immutable_14_assets_verified"] = (
        len(IMMUTABLE_V3_9_SCIENTIFIC_SHA256)
        + len(IMMUTABLE_V3_9_ANALYSIS_SHA256)
        + len(IMMUTABLE_V4_1_SCIENTIFIC_SHA256)
    )
    summary["public_fact_scope_v4_1_verified"] = True


def check_v4_lock_json(errors: list[str], summary: dict, snapshot: dict[str, bytes]) -> None:
    raw = snapshot.get("manifests/phase2_preregistration_lock_v4.json")
    if raw is None:
        errors.append("Missing manifests/phase2_preregistration_lock_v4.json")
        return
    data = json.loads(raw.decode("utf-8"))
    if data.get("schema_version") != "JCREATIVE_02_PHASE2_PREREG_LOCK_V4_2":
        errors.append("Invalid schema_version in phase2_preregistration_lock_v4.json")
    if data.get("experiment_id") != "JCREATIVE_02_PHASE2_UMIGAME_V4_2":
        errors.append("Invalid experiment_id in phase2_preregistration_lock_v4.json")
    if data.get("budget_mode") != "A_STRICT_256_ZERO_REGEN_PRE_SEND_LEDGER":
        errors.append("budget_mode must be A_STRICT_256_ZERO_REGEN_PRE_SEND_LEDGER")
    budget = data.get("api_budget", {})
    stage_sum = sum(v["calls"] for v in budget.values() if isinstance(v, dict) and "calls" in v)
    if stage_sum != 256 or budget.get("total_api_calls") != 256 or budget.get("regenerations_allowed") != 0:
        errors.append(f"Invalid V4.0 API budget: sum={stage_sum}")
    summary["api_budget_sum"] = stage_sum


def extract_slots_and_shell(text: str, fname: str, errors: list[str]) -> tuple[str, dict[str, str]]:
    shell = text
    slots: dict[str, str] = {}
    for name in SLOT_NAMES:
        pat = re.compile(
            rf"<!-- SLOT:{name}_START -->(.*?)<!-- SLOT:{name}_END -->",
            re.DOTALL,
        )
        matches = pat.findall(shell)
        if len(matches) != 1:
            errors.append(f"{fname}: expected 1 slot for {name}, found {len(matches)}")
            slots[name] = ""
        else:
            slots[name] = matches[0].strip()
            shell = pat.sub(f"<!-- SLOT:{name}_PLACEHOLDER -->", shell)
    return shell, slots


def check_v4_prompts(errors: list[str], summary: dict, snapshot: dict[str, bytes]) -> None:
    shells: dict[str, str] = {}
    slot_map: dict[str, dict[str, str]] = {}

    for rel in GEN_PROMPTS:
        raw = snapshot.get(rel)
        if raw is None:
            errors.append(f"Missing V4 gen prompt: {rel}")
            continue
        text = raw.decode("utf-8")
        if "world_state.causal_links" not in text:
            errors.append(f"{rel}: must reference world_state.causal_links")
        if "200" not in text or "190〜210" not in text:
            errors.append(f"{rel}: must specify 200 center / 190..210 target")
        if "簡潔な事実提示" in text:
            errors.append(f"{rel}: forbidden shortening cue '簡潔な事実提示' present")
        if text.count("{{PROTOTYPE_JSON}}") != 1:
            errors.append(f"{rel}: expected exactly 1 {{{{PROTOTYPE_JSON}}}} placeholder")
        if text.count("{{SHARED_TRUTH_TEXT}}") != 1:
            errors.append(f"{rel}: expected exactly 1 {{{{SHARED_TRUTH_TEXT}}}} placeholder")
        shell, slots = extract_slots_and_shell(text, rel, errors)
        shells[rel] = shell
        slot_map[rel] = slots

    if len(shells) == 4:
        base_shell = shells[GEN_PROMPTS[0]]
        for rel in GEN_PROMPTS[1:]:
            if shells[rel] != base_shell:
                errors.append(f"V4 non-slot template mismatch in {rel}")
        c00, c01, c10, c11 = [slot_map[f] for f in GEN_PROMPTS]
        if c00["INFO_LEVEL"] != c01["INFO_LEVEL"]:
            errors.append("V4 I_HIGH slot mismatch")
        if c10["INFO_LEVEL"] != c11["INFO_LEVEL"]:
            errors.append("V4 I_LOW slot mismatch")
        if c00["INFO_LEVEL"] == c10["INFO_LEVEL"]:
            errors.append("V4 I_HIGH and I_LOW slots must differ")
        if c00["EMOTION_D"] != c10["EMOTION_D"]:
            errors.append("V4 D_OFF slot mismatch")
        if c01["EMOTION_D"] != c11["EMOTION_D"]:
            errors.append("V4 D_ON slot mismatch")
        if c00["EMOTION_D"] == c01["EMOTION_D"]:
            errors.append("V4 D_OFF and D_ON slots must differ")

    numeric_anchor_re = re.compile(r'":\s*\d+(?:\.\d+)?\s*[,}\n]')
    eval_checked = 0
    for rel in EVAL_PROMPTS:
        raw = snapshot.get(rel)
        if raw is None:
            errors.append(f"Missing V4 eval prompt: {rel}")
            continue
        eval_checked += 1
        text = raw.decode("utf-8")
        for blk in re.findall(r"```json\n(.*?)```", text, re.DOTALL):
            if numeric_anchor_re.search(blk):
                errors.append(f"{rel}: concrete numeric anchor found in JSON block")

        if rel.endswith("eval_stage3a_manipulation_check.md"):
            for req in (
                "new_factual_details_evidence",
                "common_public_facts",
                "high_only_facts",
                "prohibited_solution_facts",
                "world_reference_facts",
                "fact_scope_rules",
                "STYLE_ONLY",
                "TIME_OR_FREQUENCY",
                "OTHER_FACT",
            ):
                if req not in text:
                    errors.append(f"{rel}: missing '{req}'")
            if "work_lock_recommendation" in text:
                errors.append(f"{rel}: work_lock_recommendation must be separated to Python gate")

    summary["v4_gen_prompts_checked"] = len(shells)
    summary["v4_eval_prompts_checked"] = eval_checked


def check_v4_hygiene(errors: list[str], summary: dict, snapshot: dict[str, bytes]) -> None:
    all_files = sorted(
        p
        for p in BASE_DIR.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix.lower() != ".pyc"
    )
    tex_pdf = [p for p in all_files if p.suffix.lower() in (".tex", ".pdf")]
    if tex_pdf:
        errors.append(f"Forbidden .tex/.pdf files found: {[p.name for p in tex_pdf]}")

    v4_py_rels = [rel for rel in sorted(V4_0_TARGET_REL_PATHS) if rel.endswith(".py")]
    total_asserts = 0
    for rel in v4_py_rels:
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
    for rel in sorted(V4_0_TARGET_REL_PATHS):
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

    summary["v4_py_files_checked"] = len(v4_py_rels)
    summary["ast_assert_count"] = total_asserts
    summary["tex_pdf_count"] = len(tex_pdf)
    summary["crlf_file_count"] = len(crlf_files)
    summary["secret_or_abspath_hits"] = len(secret_hits)


def _read_snapshot_and_manifest(errors: list[str]) -> tuple[dict[str, bytes], dict]:
    if len(V4_0_TARGET_REL_PATHS) != len(set(V4_0_TARGET_REL_PATHS)):
        errors.append("Duplicate paths in V4_0_TARGET_REL_PATHS")
    snapshot: dict[str, bytes] = {}
    entries = []
    bundle_hasher = hashlib.sha256()
    for rel in sorted(V4_0_TARGET_REL_PATHS):
        fpath = BASE_DIR / rel
        if not fpath.is_file():
            errors.append(f"Missing V4.0 manifest target: {rel}")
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
    check_v4_prototypes_and_atoms(errors, summary, snapshot)
    check_v4_lock_json(errors, summary, snapshot)
    check_v4_prompts(errors, summary, snapshot)
    check_v4_hygiene(errors, summary, snapshot)

    exp = expected_bundle_sha256.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", exp):
        errors.append("--expected-bundle-sha256 must be a 64-char lowercase hex string")
    if not MANIFEST_PATH.is_file():
        errors.append("Missing manifests/phase2_v4_2_sha256.json")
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


def main() -> int:
    parser = argparse.ArgumentParser(description="JCREATIVE_02 Phase 2 V4.0 lock verifier")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build-manifest", action="store_true", help="Validate and write V4.0 manifest")
    group.add_argument("--verify-manifest", action="store_true", help="Strictly read-only verification")
    parser.add_argument("--expected-bundle-sha256", type=str, default="", help="Expected 64-hex SHA-256")
    args = parser.parse_args()

    if args.verify_manifest:
        ok, summary, errors = verify_readonly(args.expected_bundle_sha256)
    else:
        errors = []
        summary = {"mode": "build_manifest"}
        snapshot, computed = _read_snapshot_and_manifest(errors)
        check_v4_prototypes_and_atoms(errors, summary, snapshot)
        check_v4_lock_json(errors, summary, snapshot)
        check_v4_prompts(errors, summary, snapshot)
        check_v4_hygiene(errors, summary, snapshot)
        if not errors:
            MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
            MANIFEST_PATH.write_bytes(
                (json.dumps(computed, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            )
            if b"\r" in MANIFEST_PATH.read_bytes():
                errors.append("Generated V4.0 manifest contains CR")
        summary["manifest_file_count"] = computed["file_count"]
        summary["bundle_sha256"] = computed["bundle_sha256"]
        ok = len(errors) == 0

    status = "PASS" if ok else "FAIL"
    print(f"PHASE2_V4_2_LOCK_VERIFICATION: {status}")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if errors:
        print("ERRORS:")
        for err in errors:
            print(f"  - {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
