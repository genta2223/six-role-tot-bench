#!/usr/bin/env python3
"""V3.6 lock verifier, manifest builder, and in-memory snapshot loader for JCREATIVE_02 Phase 2.

Modes:
  --build-manifest
      Runs all V3.6 validations and writes manifests/phase2_v3_6_sha256.json.
  --verify-manifest --expected-bundle-sha256 <64-hex>
      Strictly read-only verification (zero writes) against manifests/phase2_v3_6_sha256.json.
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
MANIFEST_PATH = BASE_DIR / "manifests" / "phase2_v3_6_sha256.json"
MANIFEST_SCHEMA_VERSION = "JCREATIVE_02_PHASE2_V3_6_MANIFEST"

V3_2_TARGET_REL_PATHS = [
    "docs/PHASE1_OVERLAP_COMPARISON_V3.md",
    "docs/PHASE2_PREREGISTRATION_V3.md",
    "docs/V2_TO_V3_CHANGELOG.md",
    "manifests/phase2_preregistration_lock_v3.json",
    "prompts/v3/eval_stage2_initial_solve.md",
    "prompts/v3/eval_stage3a_manipulation_check.md",
    "prompts/v3/eval_stage3b_k_classification.md",
    "prompts/v3/eval_stage4a_u0_post_reveal.md",
    "prompts/v3/eval_stage4b_u2_warmth.md",
    "prompts/v3/gen_C00_I_HIGH_D_OFF.md",
    "prompts/v3/gen_C01_I_HIGH_D_ON.md",
    "prompts/v3/gen_C10_I_LOW_D_OFF.md",
    "prompts/v3/gen_C11_I_LOW_D_ON.md",
    "scripts/k_classifier_v3.py",
    "scripts/payload_sanitizer_v3.py",
    "scripts/run_phase2_256.py",
    "scripts/stats_analyzer_v3.py",
    "scripts/verify_phase2_lock_v3.py",
    "scripts/work_lock_gate_v3.py",
    "specs/core_atoms_v3.json",
    "specs/prototypes_8_v3.json",
    "tests/test_phase2_v3_regression.py",
]
# Backward-compatible aliases for existing tests
V3_4_TARGET_REL_PATHS = V3_2_TARGET_REL_PATHS
V3_1_TARGET_REL_PATHS = V3_2_TARGET_REL_PATHS

VALID_OVERLAP_STATUS = {
    "EXACT_DUPLICATE",
    "NEAR_DUPLICATE",
    "KNOWN_MECHANISM_NEW_SETTING",
    "NO_MATCH_FOUND",
    "NOT_CHECKED",
}

GEN_PROMPTS = [
    "gen_C00_I_HIGH_D_OFF.md",
    "gen_C01_I_HIGH_D_ON.md",
    "gen_C10_I_LOW_D_OFF.md",
    "gen_C11_I_LOW_D_ON.md",
]

EVAL_PROMPTS = [
    "eval_stage2_initial_solve.md",
    "eval_stage3a_manipulation_check.md",
    "eval_stage3b_k_classification.md",
    "eval_stage4a_u0_post_reveal.md",
    "eval_stage4b_u2_warmth.md",
]

SLOT_NAMES = ["CONDITION_ID", "INFO_LEVEL", "EMOTION_D"]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_v3_prototypes_and_atoms(errors: list[str], summary: dict, snapshot: dict[str, bytes]) -> None:
    p_bytes = snapshot.get("specs/prototypes_8_v3.json")
    a_bytes = snapshot.get("specs/core_atoms_v3.json")
    if p_bytes is None or a_bytes is None:
        errors.append("Missing V3 prototypes or core_atoms JSON")
        return

    pdata = json.loads(p_bytes.decode("utf-8"))
    adata = json.loads(a_bytes.decode("utf-8"))

    if pdata.get("schema_version") != "JCREATIVE_02_PHASE2_PROTOTYPES_V3":
        errors.append("Invalid schema_version in prototypes_8_v3.json")
    if adata.get("schema_version") != "JCREATIVE_02_PHASE2_CORE_ATOMS_V3":
        errors.append("Invalid schema_version in core_atoms_v3.json")

    protos = pdata.get("prototypes", [])
    pids = [p.get("prototype_id") for p in protos]
    if len(pids) != len(set(pids)):
        errors.append("Duplicate prototype_id in prototypes_8_v3.json")
    expected_ids = [f"P2_U0{i}" for i in range(1, 9)]
    if pids != expected_ids:
        errors.append(f"V3 prototype IDs mismatch: {pids}")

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

        orig = p.get("originality_check", {})
        ostatus = orig.get("overlap_status")
        if ostatus not in VALID_OVERLAP_STATUS:
            errors.append(f"{pid}: invalid overlap_status={ostatus!r}")
        if pid in ("P2_U07", "P2_U08") and ostatus != "KNOWN_MECHANISM_NEW_SETTING":
            errors.append(f"{pid}: must be tagged KNOWN_MECHANISM_NEW_SETTING")

    if odayaka_count > 2:
        errors.append(f"shared_truth_d_on '穏やか' count exceeds 2/8: {odayaka_count}")
    if all(d > 0 for d in truth_diffs.values()):
        errors.append(f"Systematic D_ON > D_OFF length bias across all 8 prototypes: {truth_diffs}")
    if len(cat_counts) != 4 or any(v != 2 for v in cat_counts.values()):
        errors.append(f"Category balance must be 4x2, got {dict(cat_counts)}")

    atoms_list = adata.get("prototypes", [])
    a_pids = [a.get("prototype_id") for a in atoms_list]
    if len(a_pids) != len(set(a_pids)) or sorted(a_pids) != expected_ids:
        errors.append(f"core_atoms_v3 prototype_id duplicate or mismatch: {a_pids}")

    for entry in atoms_list:
        pid = entry.get("prototype_id", "UNKNOWN")
        req_atoms = entry.get("required_atoms", [])
        atom_ids = [a.get("atom_id") for a in req_atoms]
        if len(atom_ids) != len(set(atom_ids)):
            errors.append(f"core_atoms_v3 {pid}: duplicate atom_id {atom_ids}")
        decisive_from_flag = sorted(a["atom_id"] for a in req_atoms if a.get("is_decisive") is True)
        decisive_listed = sorted(entry.get("decisive_atom_ids", []))
        if decisive_from_flag != decisive_listed:
            errors.append(
                f"core_atoms_v3 {pid}: decisive_atom_ids {decisive_listed} != is_decisive {decisive_from_flag}"
            )
        if not isinstance(entry.get("boundary_rules"), str) or not entry["boundary_rules"].strip():
            errors.append(f"core_atoms_v3 {pid}: missing boundary_rules")

    summary["v3_prototypes_count"] = len(protos)
    summary["v3_category_counts"] = dict(sorted(cat_counts.items()))
    summary["v3_truth_len_diffs"] = truth_diffs
    summary["v3_d_on_odayaka_count"] = odayaka_count


def check_v3_lock_json(errors: list[str], summary: dict, snapshot: dict[str, bytes]) -> None:
    raw = snapshot.get("manifests/phase2_preregistration_lock_v3.json")
    if raw is None:
        errors.append("Missing manifests/phase2_preregistration_lock_v3.json")
        return
    data = json.loads(raw.decode("utf-8"))
    if data.get("schema_version") != "JCREATIVE_02_PHASE2_PREREG_LOCK_V3_6":
        errors.append("Invalid schema_version in phase2_preregistration_lock_v3.json")
    if data.get("budget_mode") != "A_STRICT_256_ZERO_REGEN_PRE_SEND_LEDGER":
        errors.append("budget_mode must be A_STRICT_256_ZERO_REGEN_PRE_SEND_LEDGER")
    budget = data.get("api_budget", {})
    stage_sum = sum(v["calls"] for v in budget.values() if isinstance(v, dict) and "calls" in v)
    if stage_sum != 256 or budget.get("total_api_calls") != 256 or budget.get("regenerations_allowed") != 0:
        errors.append(f"Invalid V3.2 API budget: sum={stage_sum}, budget={budget}")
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


def check_v3_prompts(errors: list[str], summary: dict, snapshot: dict[str, bytes]) -> None:
    shells: dict[str, str] = {}
    slot_map: dict[str, dict[str, str]] = {}

    for fname in GEN_PROMPTS:
        raw = snapshot.get(f"prompts/v3/{fname}")
        if raw is None:
            errors.append(f"Missing V3 gen prompt: {fname}")
            continue
        text = raw.decode("utf-8")
        if "world_state.causal_links" not in text:
            errors.append(f"{fname}: must reference world_state.causal_links")
        if text.count("{{PROTOTYPE_JSON}}") != 1:
            errors.append(f"{fname}: expected exactly 1 {{{{PROTOTYPE_JSON}}}} placeholder")
        if text.count("{{SHARED_TRUTH_TEXT}}") != 1:
            errors.append(f"{fname}: expected exactly 1 {{{{SHARED_TRUTH_TEXT}}}} placeholder")
        shell, slots = extract_slots_and_shell(text, fname, errors)
        shells[fname] = shell
        slot_map[fname] = slots

    if len(shells) == 4:
        base_shell = shells[GEN_PROMPTS[0]]
        for fname in GEN_PROMPTS[1:]:
            if shells[fname] != base_shell:
                errors.append(f"V3 non-slot template mismatch in {fname}")
        c00, c01, c10, c11 = [slot_map[f] for f in GEN_PROMPTS]
        if c00["INFO_LEVEL"] != c01["INFO_LEVEL"]:
            errors.append("V3 I_HIGH slot mismatch")
        if c10["INFO_LEVEL"] != c11["INFO_LEVEL"]:
            errors.append("V3 I_LOW slot mismatch")
        if c00["INFO_LEVEL"] == c10["INFO_LEVEL"]:
            errors.append("V3 I_HIGH and I_LOW slots must differ")
        if c00["EMOTION_D"] != c10["EMOTION_D"]:
            errors.append("V3 D_OFF slot mismatch")
        if c01["EMOTION_D"] != c11["EMOTION_D"]:
            errors.append("V3 D_ON slot mismatch")
        if c00["EMOTION_D"] == c01["EMOTION_D"]:
            errors.append("V3 D_OFF and D_ON slots must differ")

    numeric_anchor_re = re.compile(r'":\s*\d+(?:\.\d+)?\s*[,}\n]')
    eval_checked = 0
    for fname in EVAL_PROMPTS:
        raw = snapshot.get(f"prompts/v3/{fname}")
        if raw is None:
            errors.append(f"Missing V3 eval prompt: {fname}")
            continue
        eval_checked += 1
        text = raw.decode("utf-8")
        for blk in re.findall(r"```json\n(.*?)```", text, re.DOTALL):
            if numeric_anchor_re.search(blk):
                errors.append(f"{fname}: concrete numeric anchor found in JSON block")

        if fname == "eval_stage3a_manipulation_check.md":
            for req in (
                "puzzle_info_disclosure_score_1to5",
                "puzzle_emotion_expression_score_1to5",
                "truth_emotion_expression_score_1to5",
                "decisive_atom_disclosed",
                "new_factual_details_count",
                "unauthorized_time_hint",
                "unauthorized_domain_hint",
                "question_target_preserved",
                "decisive_atoms_descriptions",
                "approved_world_facts",
                "<integer: 0..2>",
            ):
                if req not in text:
                    errors.append(f"{fname}: missing '{req}'")
            if "work_lock_recommendation" in text:
                errors.append(f"{fname}: work_lock_recommendation must be separated to Python gate")

        if fname == "eval_stage3b_k_classification.md":
            for req in (
                "primary_valid_hypothesis_present",
                "secondary_valid_hypothesis_present",
                "primary_k1_confirmable_by_submitted_first_q",
                "secondary_k1_confirmable_by_submitted_first_q",
                "primary_k1_target_atom_id",
                "boundary_rules",
            ):
                if req not in text:
                    errors.append(f"{fname}: missing '{req}'")

        if fname == "eval_stage4a_u0_post_reveal.md":
            for forbidden in ("温か", "情緒", "人間味", "U2", "D_ON", "D_OFF"):
                if forbidden in text:
                    errors.append(f"{fname}: forbidden leak word '{forbidden}'")
        if fname == "eval_stage4b_u2_warmth.md":
            for forbidden in ("U0", "aha_satisfaction", "overall_quality"):
                if forbidden in text:
                    errors.append(f"{fname}: forbidden U0 word '{forbidden}'")

    summary["v3_gen_prompts_checked"] = len(shells)
    summary["v3_eval_prompts_checked"] = eval_checked


def check_v3_hygiene(errors: list[str], summary: dict, snapshot: dict[str, bytes]) -> None:
    all_files = sorted(
        p
        for p in BASE_DIR.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix.lower() != ".pyc"
    )
    tex_pdf = [p for p in all_files if p.suffix.lower() in (".tex", ".pdf")]
    if tex_pdf:
        errors.append(f"Forbidden .tex/.pdf files found: {[p.name for p in tex_pdf]}")

    v3_py_rels = [rel for rel in sorted(V3_2_TARGET_REL_PATHS) if rel.endswith(".py")]
    total_asserts = 0
    for rel in v3_py_rels:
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
    for rel in sorted(V3_2_TARGET_REL_PATHS):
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

    summary["v3_py_files_checked"] = len(v3_py_rels)
    summary["ast_assert_count"] = total_asserts
    summary["tex_pdf_count"] = len(tex_pdf)
    summary["crlf_file_count"] = len(crlf_files)
    summary["secret_or_abspath_hits"] = len(secret_hits)


def _read_snapshot_and_manifest(errors: list[str]) -> tuple[dict[str, bytes], dict]:
    if len(V3_2_TARGET_REL_PATHS) != len(set(V3_2_TARGET_REL_PATHS)):
        errors.append("Duplicate paths in V3_2_TARGET_REL_PATHS")
    snapshot: dict[str, bytes] = {}
    entries = []
    bundle_hasher = hashlib.sha256()
    for rel in sorted(V3_2_TARGET_REL_PATHS):
        fpath = BASE_DIR / rel
        if not fpath.is_file():
            errors.append(f"Missing V3.2 manifest target: {rel}")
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
    """Read-only verification returning the verified in-memory byte snapshot (V3.1-B-08)."""
    errors: list[str] = []
    summary: dict = {"mode": "verify_manifest_readonly"}

    snapshot, computed = _read_snapshot_and_manifest(errors)
    check_v3_prototypes_and_atoms(errors, summary, snapshot)
    check_v3_lock_json(errors, summary, snapshot)
    check_v3_prompts(errors, summary, snapshot)
    check_v3_hygiene(errors, summary, snapshot)

    exp = expected_bundle_sha256.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", exp):
        errors.append("--expected-bundle-sha256 must be a 64-char lowercase hex string")
    if not MANIFEST_PATH.is_file():
        errors.append("Missing manifests/phase2_v3_6_sha256.json")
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
    parser = argparse.ArgumentParser(description="JCREATIVE_02 Phase 2 V3.6 lock verifier")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build-manifest", action="store_true", help="Validate and write V3.6 manifest")
    group.add_argument("--verify-manifest", action="store_true", help="Strictly read-only verification")
    parser.add_argument("--expected-bundle-sha256", type=str, default="", help="Expected 64-hex SHA-256")
    args = parser.parse_args()

    if args.verify_manifest:
        ok, summary, errors = verify_readonly(args.expected_bundle_sha256)
    else:
        errors = []
        summary = {"mode": "build_manifest"}
        snapshot, computed = _read_snapshot_and_manifest(errors)
        check_v3_prototypes_and_atoms(errors, summary, snapshot)
        check_v3_lock_json(errors, summary, snapshot)
        check_v3_prompts(errors, summary, snapshot)
        check_v3_hygiene(errors, summary, snapshot)
        if not errors:
            MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
            MANIFEST_PATH.write_bytes(
                (json.dumps(computed, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            )
            if b"\r" in MANIFEST_PATH.read_bytes():
                errors.append("Generated V3.6 manifest contains CR")
        summary["manifest_file_count"] = computed["file_count"]
        summary["bundle_sha256"] = computed["bundle_sha256"]
        ok = len(errors) == 0

    status = "PASS" if ok else "FAIL"
    print(f"PHASE2_V3_6_LOCK_VERIFICATION: {status}")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if errors:
        print("ERRORS:")
        for err in errors:
            print(f"  - {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
