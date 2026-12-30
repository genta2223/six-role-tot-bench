#!/usr/bin/env python3
"""V2 lock verifier and manifest builder for JCREATIVE_02 Phase 2.

Modes:
  --build-manifest
      Runs all V2 validations and writes manifests/phase2_v2_sha256.json.
  --verify-manifest --expected-bundle-sha256 <64-hex>
      Strictly read-only verification against manifests/phase2_v2_sha256.json.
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
MANIFEST_PATH = BASE_DIR / "manifests" / "phase2_v2_sha256.json"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import payload_sanitizer  # noqa: E402

V2_TARGET_REL_PATHS = [
    "docs/PHASE2_PREREGISTRATION_V2.md",
    "manifests/phase2_preregistration_lock_v2.json",
    "prompts/v2/eval_stage2_initial_solve.md",
    "prompts/v2/eval_stage3a_manipulation_check.md",
    "prompts/v2/eval_stage3b_k_classification.md",
    "prompts/v2/eval_stage4a_u0_post_reveal.md",
    "prompts/v2/eval_stage4b_u2_warmth.md",
    "prompts/v2/gen_C00_I_HIGH_D_OFF.md",
    "prompts/v2/gen_C01_I_HIGH_D_ON.md",
    "prompts/v2/gen_C10_I_LOW_D_OFF.md",
    "prompts/v2/gen_C11_I_LOW_D_ON.md",
    "scripts/payload_sanitizer.py",
    "scripts/verify_phase2_lock_v2.py",
    "specs/core_atoms_v2.json",
    "specs/prototypes_8_v2.json",
]

REQUIRED_PROTOTYPE_KEYS = [
    "prototype_id",
    "title",
    "category",
    "category_ja",
    "core_truth",
    "shared_truth_d_off",
    "shared_truth_d_on",
    "world_state",
    "hidden_assumptions",
    "required_clues",
    "high_info_elements",
    "low_info_omissions",
    "d_emotion_seed",
    "originality_check",
]

REQUIRED_ORIGINALITY_KEYS = [
    "checked_date",
    "search_keywords",
    "phase1_12_themes_overlap_check",
    "known_puzzle_similarity_note",
    "decision",
]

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


def check_prototypes_and_atoms(errors: list[str], summary: dict) -> tuple[dict, dict]:
    proto_path = BASE_DIR / "specs" / "prototypes_8_v2.json"
    atoms_path = BASE_DIR / "specs" / "core_atoms_v2.json"
    if not proto_path.is_file():
        errors.append("Missing specs/prototypes_8_v2.json")
        return {}, {}
    if not atoms_path.is_file():
        errors.append("Missing specs/core_atoms_v2.json")
        return {}, {}

    proto_data = json.loads(proto_path.read_text(encoding="utf-8"))
    atoms_data = json.loads(atoms_path.read_text(encoding="utf-8"))

    prototypes = proto_data.get("prototypes", [])
    if len(prototypes) != 8:
        errors.append(f"Expected 8 V2 prototypes, got {len(prototypes)}")

    expected_ids = [f"P2_U0{i}" for i in range(1, 9)]
    actual_ids = [p.get("prototype_id") for p in prototypes]
    if actual_ids != expected_ids:
        errors.append(f"V2 prototype IDs mismatch: {actual_ids}")

    cat_counts: collections.Counter[str] = collections.Counter()
    proto_by_id: dict[str, dict] = {}
    for p in prototypes:
        pid = p.get("prototype_id", "UNKNOWN")
        proto_by_id[pid] = p
        for key in REQUIRED_PROTOTYPE_KEYS:
            if key not in p or p[key] in (None, "", [], {}):
                errors.append(f"{pid}: missing or empty key '{key}'")

        st_off = p.get("shared_truth_d_off", "")
        st_on = p.get("shared_truth_d_on", "")
        if not st_off or not st_on or st_off == st_on:
            errors.append(f"{pid}: shared_truth_d_off and shared_truth_d_on must both exist and differ in tone")

        orig = p.get("originality_check")
        if not isinstance(orig, dict):
            errors.append(f"{pid}: originality_check must be a structured object")
        else:
            for ok in REQUIRED_ORIGINALITY_KEYS:
                if ok not in orig or orig[ok] in (None, "", []):
                    errors.append(f"{pid}: originality_check missing '{ok}'")

        ws = p.get("world_state", {})
        for wk in ("actors", "timeline", "facts", "causal_links"):
            if not isinstance(ws.get(wk), list) or len(ws.get(wk, [])) == 0:
                errors.append(f"{pid}: world_state.{wk} must be a non-empty list")

        ha = p.get("hidden_assumptions", [])
        if not isinstance(ha, list) or not (1 <= len(ha) <= 2):
            errors.append(f"{pid}: hidden_assumptions must have 1..2 items")

        cat = p.get("category", "")
        if cat:
            cat_counts[cat] += 1

    if len(cat_counts) != 4 or any(v != 2 for v in cat_counts.values()):
        errors.append(f"Category balance must be 4x2, got {dict(cat_counts)}")

    atoms_list = atoms_data.get("prototypes", [])
    atoms_by_id = {a.get("prototype_id"): a for a in atoms_list}
    if sorted(atoms_by_id.keys()) != expected_ids:
        errors.append(f"core_atoms_v2 IDs mismatch: {sorted(atoms_by_id.keys())}")
    for pid, entry in atoms_by_id.items():
        req_atoms = entry.get("required_atoms", [])
        atom_ids = {a.get("atom_id") for a in req_atoms if isinstance(a, dict)}
        decisive = entry.get("decisive_atom_ids", [])
        if not req_atoms or not decisive:
            errors.append(f"core_atoms {pid}: required_atoms and decisive_atom_ids must be non-empty")
        if not set(decisive).issubset(atom_ids):
            errors.append(f"core_atoms {pid}: decisive_atom_ids not subset of required_atoms")
        if not entry.get("accepted_alternatives") or not entry.get("non_hits"):
            errors.append(f"core_atoms {pid}: accepted_alternatives and non_hits required")

    summary["v2_prototypes_count"] = len(prototypes)
    summary["v2_category_counts"] = dict(sorted(cat_counts.items()))
    summary["v2_u04_title"] = proto_by_id.get("P2_U04", {}).get("title", "")
    summary["v2_u07_title"] = proto_by_id.get("P2_U07", {}).get("title", "")
    return proto_by_id, atoms_by_id


def check_prereg_lock(errors: list[str], summary: dict) -> None:
    lock_path = BASE_DIR / "manifests" / "phase2_preregistration_lock_v2.json"
    if not lock_path.is_file():
        errors.append("Missing manifests/phase2_preregistration_lock_v2.json")
        return
    lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
    if lock_data.get("architecture_id") != "SHARED_WORKS_DUAL_SOLVER_BLIND_EVAL_256":
        errors.append("Unexpected architecture_id in phase2_preregistration_lock_v2.json")
    budget = lock_data.get("api_budget", {})
    stage_sum = sum(
        v["calls"]
        for k, v in budget.items()
        if isinstance(v, dict) and "calls" in v
    )
    total = budget.get("total_api_calls")
    if stage_sum != 256 or total != 256:
        errors.append(f"API budget arithmetic mismatch: sum={stage_sum}, total={total}")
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


def check_v2_prompts(errors: list[str], summary: dict) -> None:
    pdir = BASE_DIR / "prompts" / "v2"
    shells: dict[str, str] = {}
    slot_map: dict[str, dict[str, str]] = {}

    for fname in GEN_PROMPTS:
        fpath = pdir / fname
        if not fpath.is_file():
            errors.append(f"Missing V2 gen prompt: {fname}")
            continue
        text = fpath.read_text(encoding="utf-8")
        shell, slots = extract_slots_and_shell(text, fname, errors)
        shells[fname] = shell
        slot_map[fname] = slots

    if len(shells) == 4:
        base_shell = shells[GEN_PROMPTS[0]]
        for fname in GEN_PROMPTS[1:]:
            if shells[fname] != base_shell:
                errors.append(f"V2 non-slot template mismatch in {fname}")
        c00, c01, c10, c11 = [slot_map[f] for f in GEN_PROMPTS]
        if c00["INFO_LEVEL"] != c01["INFO_LEVEL"]:
            errors.append("V2 I_HIGH slot mismatch (C00 vs C01)")
        if c10["INFO_LEVEL"] != c11["INFO_LEVEL"]:
            errors.append("V2 I_LOW slot mismatch (C10 vs C11)")
        if c00["INFO_LEVEL"] == c10["INFO_LEVEL"]:
            errors.append("V2 I_HIGH and I_LOW slots must differ")
        if c00["EMOTION_D"] != c10["EMOTION_D"]:
            errors.append("V2 D_OFF slot mismatch (C00 vs C10)")
        if c01["EMOTION_D"] != c11["EMOTION_D"]:
            errors.append("V2 D_ON slot mismatch (C01 vs C11)")
        if c00["EMOTION_D"] == c01["EMOTION_D"]:
            errors.append("V2 D_OFF and D_ON slots must differ")

    numeric_anchor_re = re.compile(r'":\s*\d+(?:\.\d+)?\s*[,}\n]')
    eval_checked = 0
    for fname in EVAL_PROMPTS:
        fpath = pdir / fname
        if not fpath.is_file():
            errors.append(f"Missing V2 eval prompt: {fname}")
            continue
        eval_checked += 1
        text = fpath.read_text(encoding="utf-8")
        json_blocks = re.findall(r"```json\n(.*?)```", text, re.DOTALL)
        for blk in json_blocks:
            if numeric_anchor_re.search(blk):
                errors.append(f"{fname}: concrete numeric anchor found in JSON block")

        if fname == "eval_stage4a_u0_post_reveal.md":
            for forbidden in ("温か", "情緒", "人間味", "U2", "D_ON", "D_OFF"):
                if forbidden in text:
                    errors.append(f"{fname}: forbidden leak word '{forbidden}' found")
        if fname == "eval_stage4b_u2_warmth.md":
            for forbidden in ("U0", "aha_satisfaction", "overall_quality"):
                if forbidden in text:
                    errors.append(f"{fname}: forbidden U0 reference '{forbidden}' found")
        if fname == "eval_stage3b_k_classification.md":
            for req_tok in ("K_primary", "K_best2", "K2_GOOD", "K2_WEAK", "question_quality_total_0to6"):
                if req_tok not in text:
                    errors.append(f"{fname}: missing required field '{req_tok}'")

    summary["v2_gen_prompts_checked"] = len(shells)
    summary["v2_eval_prompts_checked"] = eval_checked


def run_sanitizer_unit_tests(
    proto_by_id: dict,
    atoms_by_id: dict,
    errors: list[str],
    summary: dict,
) -> None:
    sample_proto = proto_by_id.get("P2_U01")
    sample_atoms = atoms_by_id.get("P2_U01")
    if not sample_proto or not sample_atoms:
        errors.append("Cannot run sanitizer tests without P2_U01 spec/atoms")
        return

    contaminated_work = {
        "prototype_id": "P2_U01",
        "condition_id": "C01",
        "d_emotion_seed": "LEAK_SEED",
        "puzzle": "男は釣具店で一番細い糸だけを買った。",
        "truth": sample_proto["shared_truth_d_off"],
        "aha_satisfaction_1to5": 5,
        "emotional_warmth_1to5": 4,
    }
    contaminated_solver = {
        "condition_id": "C01",
        "primary_hypothesis": "模型用に使った。",
        "secondary_hypothesis": "",
        "first_yes_no_question": "魚を釣るために使いましたか？",
        "suspected_hidden_assumption": "釣り糸は魚釣りに使う。",
        "solvability_flag": "SOLVABLE",
        "insufficient_info_reason": "",
    }

    anon_id = payload_sanitizer.issue_anonymous_id("T")
    if not anon_id.startswith("T_") or len(anon_id) < 10:
        errors.append(f"Invalid anonymous_id generated: {anon_id}")

    p2 = payload_sanitizer.build_stage2_payload(anon_id, contaminated_work)
    if set(p2.keys()) != {"anonymous_id", "puzzle"}:
        errors.append(f"Stage2 whitelist violation: {set(p2.keys())}")

    p3a = payload_sanitizer.build_stage3a_payload(anon_id, contaminated_work, sample_proto)
    if set(p3a.keys()) != {"anonymous_id", "puzzle", "truth", "prototype_checklist"}:
        errors.append(f"Stage3A whitelist violation: {set(p3a.keys())}")

    p3b = payload_sanitizer.build_stage3b_payload(
        anon_id, contaminated_work, sample_atoms, contaminated_solver
    )
    if set(p3b.keys()) != {"anonymous_id", "puzzle", "core_atoms", "solver_log"}:
        errors.append(f"Stage3B whitelist violation: {set(p3b.keys())}")

    p4a = payload_sanitizer.build_stage4a_payload(anon_id, contaminated_work)
    if set(p4a.keys()) != {"anonymous_id", "puzzle", "truth"}:
        errors.append(f"Stage4A whitelist violation: {set(p4a.keys())}")

    p4b = payload_sanitizer.build_stage4b_payload(anon_id, contaminated_work)
    if set(p4b.keys()) != {"anonymous_id", "puzzle", "truth"}:
        errors.append(f"Stage4B whitelist violation: {set(p4b.keys())}")

    # Negative leak-detection tests: must raise ValueError
    neg_cases = [
        ("key_leak", {"anonymous_id": anon_id, "condition_id": "C01"}),
        ("token_leak", {"anonymous_id": anon_id, "puzzle": "これは I_HIGH 条件です"}),
        ("u0_leak", {"anonymous_id": anon_id, "aha_satisfaction_1to5": 5}),
    ]
    blocked_count = 0
    for name, bad_payload in neg_cases:
        try:
            payload_sanitizer.check_no_forbidden_leak(bad_payload, name)
            errors.append(f"Sanitizer failed to block negative case: {name}")
        except ValueError:
            blocked_count += 1

    summary["sanitizer_whitelist_builders_passed"] = 5
    summary["sanitizer_leak_blocks_passed"] = blocked_count


def check_global_hygiene(errors: list[str], summary: dict) -> None:
    all_files = sorted(
        p for p in BASE_DIR.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix.lower() != ".pyc"
    )
    tex_pdf = [p for p in all_files if p.suffix.lower() in (".tex", ".pdf")]
    if tex_pdf:
        errors.append(f"Forbidden .tex/.pdf files found: {[p.name for p in tex_pdf]}")

    py_files = [p for p in all_files if p.suffix.lower() == ".py"]
    total_asserts = 0
    for py_path in py_files:
        tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
        assert_nodes = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
        total_asserts += len(assert_nodes)
        if assert_nodes:
            errors.append(f"AST assert > 0 in {py_path.name}: {len(assert_nodes)}")

    crlf_files: list[str] = []
    secret_hits: list[str] = []
    secret_patterns = [
        re.compile(r"AIza" + r"[0-9A-Za-z_\-]{20,}"),
        re.compile(r"sk-" + r"[A-Za-z0-9]{20,}"),
        re.compile(r"ghp_" + r"[A-Za-z0-9]{20,}"),
        re.compile(r"[A-Za-z]:\\" + r"(?:Users|マイドライブ|Program Files)"),
        re.compile(r"/Users/" + r"[A-Za-z0-9._-]+/"),
    ]
    text_exts = {".md", ".json", ".py", ".txt"}
    for fpath in all_files:
        raw = fpath.read_bytes()
        rel = fpath.relative_to(BASE_DIR).as_posix()
        if fpath.suffix.lower() in text_exts:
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

    summary["py_files_checked"] = len(py_files)
    summary["ast_assert_count"] = total_asserts
    summary["tex_pdf_count"] = len(tex_pdf)
    summary["crlf_file_count"] = len(crlf_files)
    summary["secret_or_abspath_hits"] = len(secret_hits)


def compute_v2_manifest_payload(errors: list[str]) -> dict:
    entries = []
    bundle_hasher = hashlib.sha256()
    for rel in sorted(V2_TARGET_REL_PATHS):
        fpath = BASE_DIR / rel
        if not fpath.is_file():
            errors.append(f"Missing V2 manifest target: {rel}")
            continue
        raw = fpath.read_bytes()
        digest = sha256_bytes(raw)
        entries.append({"path": rel, "bytes": len(raw), "sha256": digest})
        bundle_hasher.update(f"{rel}:{digest}\n".encode("utf-8"))
    return {
        "schema_version": "JCREATIVE_02_PHASE2_V2_MANIFEST",
        "file_count": len(entries),
        "bundle_sha256": bundle_hasher.hexdigest(),
        "files": entries,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="JCREATIVE_02 Phase 2 V2 lock verifier")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build-manifest", action="store_true", help="Validate and write V2 manifest")
    group.add_argument("--verify-manifest", action="store_true", help="Strictly read-only verification")
    parser.add_argument("--expected-bundle-sha256", type=str, default="", help="Expected 64-hex bundle SHA-256")
    args = parser.parse_args()

    errors: list[str] = []
    summary: dict = {"mode": "build_manifest" if args.build_manifest else "verify_manifest_readonly"}

    proto_by_id, atoms_by_id = check_prototypes_and_atoms(errors, summary)
    check_prereg_lock(errors, summary)
    check_v2_prompts(errors, summary)
    run_sanitizer_unit_tests(proto_by_id, atoms_by_id, errors, summary)
    check_global_hygiene(errors, summary)

    computed = compute_v2_manifest_payload(errors)

    if args.build_manifest:
        if not errors:
            MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
            MANIFEST_PATH.write_bytes(
                (json.dumps(computed, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            )
            if b"\r" in MANIFEST_PATH.read_bytes():
                errors.append("Generated V2 manifest contains CR")
        summary["manifest_file_count"] = computed["file_count"]
        summary["bundle_sha256"] = computed["bundle_sha256"]
    else:
        exp = args.expected_bundle_sha256.strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", exp):
            errors.append("--expected-bundle-sha256 must be a 64-char lowercase hex string")
        if not MANIFEST_PATH.is_file():
            errors.append("Missing manifests/phase2_v2_sha256.json")
        else:
            stored = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
            if stored.get("bundle_sha256") != computed["bundle_sha256"]:
                errors.append(
                    f"Manifest bundle_sha256 mismatch: stored={stored.get('bundle_sha256')} computed={computed['bundle_sha256']}"
                )
            if exp and computed["bundle_sha256"] != exp:
                errors.append(
                    f"Expected bundle_sha256 mismatch: expected={exp} computed={computed['bundle_sha256']}"
                )
            if stored.get("files") != computed["files"]:
                errors.append("Manifest file list/hashes differ from current files on disk")
        summary["manifest_file_count"] = computed["file_count"]
        summary["bundle_sha256"] = computed["bundle_sha256"]
        summary["readonly_verified"] = len(errors) == 0

    status = "PASS" if not errors else "FAIL"
    print(f"PHASE2_V2_LOCK_VERIFICATION: {status}")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if errors:
        print("ERRORS:")
        for err in errors:
            print(f"  - {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
