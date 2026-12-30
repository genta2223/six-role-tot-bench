#!/usr/bin/env python3
"""Verification and SHA-256 manifest generator for JCREATIVE_02 Phase 2 draft."""

from __future__ import annotations

import ast
import collections
import hashlib
import json
import pathlib
import re
import sys

BASE_DIR = pathlib.Path(__file__).resolve().parent.parent
MANIFEST_PATH = BASE_DIR / "manifests" / "phase2_draft_sha256.json"

REQUIRED_PROTOTYPE_KEYS = [
    "prototype_id",
    "title",
    "category",
    "category_ja",
    "core_truth",
    "world_state",
    "hidden_assumptions",
    "required_clues",
    "high_info_elements",
    "low_info_omissions",
    "d_emotion_seed",
    "originality_check",
]

REQUIRED_WORLD_STATE_KEYS = ["actors", "timeline", "facts", "causal_links"]

EXPECTED_GEN_PROMPTS = [
    "gen_C00_I_HIGH_D_OFF.md",
    "gen_C01_I_HIGH_D_ON.md",
    "gen_C10_I_LOW_D_OFF.md",
    "gen_C11_I_LOW_D_ON.md",
]

EXPECTED_EVAL_PROMPTS = [
    "eval_stage2_initial_solve.md",
    "eval_stage3_manipulation_check.md",
    "eval_stage4_post_reveal.md",
]

SLOT_NAMES = ["CONDITION_ID", "INFO_LEVEL", "EMOTION_D"]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_prototypes(errors: list[str], summary: dict) -> None:
    proto_path = BASE_DIR / "specs" / "prototypes_8_draft.json"
    if not proto_path.is_file():
        errors.append(f"Missing prototypes file: {proto_path.name}")
        return

    try:
        data = json.loads(proto_path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"Invalid JSON in prototypes_8_draft.json: {exc}")
        return

    prototypes = data.get("prototypes")
    if not isinstance(prototypes, list):
        errors.append("prototypes field must be a list")
        return

    if len(prototypes) != 8:
        errors.append(f"Expected 8 prototypes, got {len(prototypes)}")

    expected_ids = [f"P2_U0{i}" for i in range(1, 9)]
    actual_ids = [p.get("prototype_id") for p in prototypes if isinstance(p, dict)]
    if actual_ids != expected_ids:
        errors.append(f"Prototype IDs mismatch: expected {expected_ids}, got {actual_ids}")

    cat_counts: collections.Counter[str] = collections.Counter()
    for idx, p in enumerate(prototypes, 1):
        if not isinstance(p, dict):
            errors.append(f"Prototype #{idx} is not an object")
            continue
        pid = p.get("prototype_id", f"#{idx}")
        for key in REQUIRED_PROTOTYPE_KEYS:
            if key not in p or p[key] in (None, "", [], {}):
                errors.append(f"{pid}: missing or empty key '{key}'")

        ws = p.get("world_state")
        if isinstance(ws, dict):
            for wkey in REQUIRED_WORLD_STATE_KEYS:
                val = ws.get(wkey)
                if not isinstance(val, list) or len(val) == 0:
                    errors.append(f"{pid}: world_state.{wkey} must be a non-empty list")
        else:
            errors.append(f"{pid}: world_state must be an object")

        ha = p.get("hidden_assumptions")
        if not isinstance(ha, list) or not (1 <= len(ha) <= 2):
            errors.append(f"{pid}: hidden_assumptions must have 1 to 2 items")

        for list_key in ("required_clues", "high_info_elements", "low_info_omissions"):
            lv = p.get(list_key)
            if not isinstance(lv, list) or len(lv) == 0:
                errors.append(f"{pid}: {list_key} must be a non-empty list")

        cat = p.get("category")
        if isinstance(cat, str) and cat:
            cat_counts[cat] += 1

    if len(cat_counts) != 4 or any(cnt != 2 for cnt in cat_counts.values()):
        errors.append(f"Category balance must be 4 categories x 2 each, got {dict(cat_counts)}")

    summary["prototypes_count"] = len(prototypes)
    summary["category_counts"] = dict(sorted(cat_counts.items()))


def extract_slots_and_shell(text: str, filename: str, errors: list[str]) -> tuple[str, dict[str, str]]:
    shell = text
    slots: dict[str, str] = {}
    for name in SLOT_NAMES:
        pattern = re.compile(
            rf"<!-- SLOT:{name}_START -->(.*?)<!-- SLOT:{name}_END -->",
            re.DOTALL,
        )
        matches = pattern.findall(shell)
        if len(matches) != 1:
            errors.append(f"{filename}: expected 1 slot for {name}, found {len(matches)}")
            slots[name] = ""
        else:
            slots[name] = matches[0].strip()
            shell = pattern.sub(f"<!-- SLOT:{name}_PLACEHOLDER -->", shell)
    return shell, slots


def check_prompts(errors: list[str], summary: dict) -> None:
    prompts_dir = BASE_DIR / "prompts"
    shells: dict[str, str] = {}
    slot_map: dict[str, dict[str, str]] = {}

    for fname in EXPECTED_GEN_PROMPTS:
        fpath = prompts_dir / fname
        if not fpath.is_file():
            errors.append(f"Missing generation prompt: {fname}")
            continue
        text = fpath.read_text(encoding="utf-8")
        shell, slots = extract_slots_and_shell(text, fname, errors)
        shells[fname] = shell
        slot_map[fname] = slots

    if len(shells) == 4:
        base_name = EXPECTED_GEN_PROMPTS[0]
        base_shell = shells[base_name]
        for fname in EXPECTED_GEN_PROMPTS[1:]:
            if shells[fname] != base_shell:
                errors.append(f"Non-slot template mismatch between {base_name} and {fname}")

        c00, c01, c10, c11 = [slot_map[f] for f in EXPECTED_GEN_PROMPTS]
        if c00["INFO_LEVEL"] != c01["INFO_LEVEL"]:
            errors.append("I_HIGH slot mismatch between C00 and C01")
        if c10["INFO_LEVEL"] != c11["INFO_LEVEL"]:
            errors.append("I_LOW slot mismatch between C10 and C11")
        if c00["INFO_LEVEL"] == c10["INFO_LEVEL"]:
            errors.append("I_HIGH and I_LOW slots must differ")
        if c00["EMOTION_D"] != c10["EMOTION_D"]:
            errors.append("D_OFF slot mismatch between C00 and C10")
        if c01["EMOTION_D"] != c11["EMOTION_D"]:
            errors.append("D_ON slot mismatch between C01 and C11")
        if c00["EMOTION_D"] == c01["EMOTION_D"]:
            errors.append("D_OFF and D_ON slots must differ")

    for fname in EXPECTED_EVAL_PROMPTS:
        fpath = prompts_dir / fname
        if not fpath.is_file():
            errors.append(f"Missing evaluation prompt: {fname}")
            continue
        text = fpath.read_text(encoding="utf-8")
        if fname == "eval_stage4_post_reveal.md":
            idx_u0 = text.find('"u0"')
            idx_u2 = text.find('"u2"')
            if idx_u0 < 0 or idx_u2 < 0 or idx_u0 >= idx_u2:
                errors.append("eval_stage4_post_reveal.md must place u0 before u2")
        if fname == "eval_stage3_manipulation_check.md":
            for code in ("K0", "K1", "K2", "K3", "K4", "K5"):
                if code not in text:
                    errors.append(f"eval_stage3_manipulation_check.md missing {code}")

    summary["gen_prompts_checked"] = len(shells)
    summary["eval_prompts_checked"] = sum(
        1 for fname in EXPECTED_EVAL_PROMPTS if (prompts_dir / fname).is_file()
    )


def check_hygiene_and_ast(errors: list[str], summary: dict) -> list[pathlib.Path]:
    all_files = sorted(p for p in BASE_DIR.rglob("*") if p.is_file())
    tex_pdf = [p for p in all_files if p.suffix.lower() in (".tex", ".pdf")]
    if tex_pdf:
        errors.append(f"Forbidden .tex/.pdf files found: {[p.name for p in tex_pdf]}")

    py_files = [p for p in all_files if p.suffix.lower() == ".py"]
    total_asserts = 0
    for py_path in py_files:
        src = py_path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(py_path))
        assert_nodes = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
        total_asserts += len(assert_nodes)
        if assert_nodes:
            errors.append(f"AST assert count > 0 in {py_path.name}: {len(assert_nodes)}")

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
            try:
                txt = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                errors.append(f"Non-UTF8 file {rel}: {exc}")
                continue
            for pat in secret_patterns:
                if pat.search(txt):
                    secret_hits.append(f"{rel} matched {pat.pattern}")

    if crlf_files:
        errors.append(f"Non-LF line endings found in: {crlf_files}")
    if secret_hits:
        errors.append(f"Secret/local-path hits found: {secret_hits}")

    summary["py_files_checked"] = len(py_files)
    summary["ast_assert_count"] = total_asserts
    summary["tex_pdf_count"] = len(tex_pdf)
    summary["crlf_file_count"] = len(crlf_files)
    summary["secret_or_abspath_hits"] = len(secret_hits)
    return all_files


def write_and_verify_manifest(all_files: list[pathlib.Path], errors: list[str], summary: dict) -> None:
    target_files = [
        p for p in all_files
        if p.resolve() != MANIFEST_PATH.resolve()
        and "__pycache__" not in p.parts
        and p.suffix.lower() != ".pyc"
    ]
    entries = []
    bundle_hasher = hashlib.sha256()
    for p in sorted(target_files, key=lambda x: x.relative_to(BASE_DIR).as_posix()):
        rel = p.relative_to(BASE_DIR).as_posix()
        raw = p.read_bytes()
        digest = sha256_bytes(raw)
        entries.append({"path": rel, "bytes": len(raw), "sha256": digest})
        bundle_hasher.update(f"{rel}:{digest}\n".encode("utf-8"))

    manifest = {
        "schema_version": "JCREATIVE_02_PHASE2_DRAFT_MANIFEST_V1",
        "file_count": len(entries),
        "bundle_sha256": bundle_hasher.hexdigest(),
        "files": entries,
    }
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_bytes(
        (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    )

    loaded = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if loaded.get("file_count") != len(entries):
        errors.append("Manifest file_count mismatch after write")
    for item in loaded.get("files", []):
        p = BASE_DIR / item["path"]
        actual = sha256_bytes(p.read_bytes())
        if actual != item["sha256"]:
            errors.append(f"Manifest SHA-256 mismatch for {item['path']}")

    summary["manifest_file_count"] = len(entries)
    summary["bundle_sha256"] = manifest["bundle_sha256"]


def main() -> int:
    errors: list[str] = []
    summary: dict = {}

    design_doc = BASE_DIR / "docs" / "PHASE2_DESIGN_DRAFT_V1.md"
    if not design_doc.is_file():
        errors.append("Missing docs/PHASE2_DESIGN_DRAFT_V1.md")

    check_prototypes(errors, summary)
    check_prompts(errors, summary)
    all_files = check_hygiene_and_ast(errors, summary)
    write_and_verify_manifest(all_files, errors, summary)

    # Re-check LF on newly generated manifest
    if MANIFEST_PATH.is_file() and b"\r" in MANIFEST_PATH.read_bytes():
        errors.append("Manifest file contains CR characters")

    status = "PASS" if not errors else "FAIL"
    print(f"PHASE2_DRAFT_VERIFICATION: {status}")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if errors:
        print("ERRORS:")
        for err in errors:
            print(f"  - {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
