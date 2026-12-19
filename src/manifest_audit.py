"""Repository-wide scientific guard and SHA-256 manifest auditor.

Audits:
1. AST assert == 0 across all Python (.py) files in the repository.
2. .tex / .pdf == 0 across the repository (PURE DISCOVERY phase guard).
3. SHA-256 manifest 100% bidirectional integrity against manifests/sha256_manifest.json.

Scientific Guards:
- AST assert == 0 (no assert statements anywhere)
- Deterministic POSIX path ordering for cross-platform reproducibility
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set


DEFAULT_MANIFEST_REL_PATH = "manifests/sha256_manifest.json"
EXCLUDED_DIR_NAMES: Set[str] = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "venv",
    "unblind_keys_local",
}
FORBIDDEN_EXTENSIONS: Set[str] = {".tex", ".pdf"}


def _is_excluded(rel_path: Path) -> bool:
    for part in rel_path.parts:
        if part in EXCLUDED_DIR_NAMES:
            return True
    if rel_path.suffix in {".pyc", ".pyo"}:
        return True
    return False


def collect_project_files(
    repo_root: Path,
    manifest_rel_path: str = DEFAULT_MANIFEST_REL_PATH,
) -> List[Path]:
    """Return all auditable files under repo_root sorted by POSIX relative path."""
    root = repo_root.resolve()
    manifest_norm = Path(manifest_rel_path).as_posix()
    collected: List[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if _is_excluded(rel):
            continue
        if rel.as_posix() == manifest_norm:
            continue
        collected.append(path)
    collected.sort(key=lambda p: p.relative_to(root).as_posix())
    return collected


def compute_file_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex digest of a file's raw bytes."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def audit_ast_asserts(repo_root: Path) -> Dict[str, Any]:
    """Check that every .py file in repo_root has zero AST assert statements."""
    root = repo_root.resolve()
    violations: List[Dict[str, Any]] = []
    scanned_files = 0

    for path in collect_project_files(root):
        if path.suffix != ".py":
            continue
        scanned_files += 1
        rel_posix = path.relative_to(root).as_posix()
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=rel_posix)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                violations.append(
                    {
                        "file": rel_posix,
                        "line": getattr(node, "lineno", -1),
                    }
                )

    return {
        "passed": len(violations) == 0,
        "scanned_py_files": scanned_files,
        "assert_count": len(violations),
        "violations": violations,
    }


def audit_forbidden_artifacts(repo_root: Path) -> Dict[str, Any]:
    """Check that zero .tex or .pdf files exist in the repository (PURE DISCOVERY guard)."""
    root = repo_root.resolve()
    found: List[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if _is_excluded(rel):
            continue
        if path.suffix.lower() in FORBIDDEN_EXTENSIONS:
            found.append(rel.as_posix())
    found.sort()
    return {
        "passed": len(found) == 0,
        "forbidden_count": len(found),
        "forbidden_files": found,
    }


def generate_manifest(
    repo_root: Path,
    manifest_rel_path: str = DEFAULT_MANIFEST_REL_PATH,
) -> Dict[str, Any]:
    """Generate and write the deterministic SHA-256 manifest file."""
    root = repo_root.resolve()
    files_map: Dict[str, Dict[str, Any]] = {}
    for path in collect_project_files(root, manifest_rel_path=manifest_rel_path):
        rel_posix = path.relative_to(root).as_posix()
        files_map[rel_posix] = {
            "sha256": compute_file_sha256(path),
            "bytes": path.stat().st_size,
        }

    manifest = {
        "schema_version": "1.0.0",
        "phase": "PURE_DISCOVERY",
        "file_count": len(files_map),
        "files": files_map,
    }
    manifest_path = root / manifest_rel_path
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    return manifest


def verify_manifest(
    repo_root: Path,
    manifest_rel_path: str = DEFAULT_MANIFEST_REL_PATH,
) -> Dict[str, Any]:
    """Verify 100% bidirectional SHA-256 match against the manifest."""
    root = repo_root.resolve()
    manifest_path = root / manifest_rel_path
    if not manifest_path.is_file():
        return {
            "passed": False,
            "error": f"Manifest file not found: {manifest_rel_path}",
            "missing_files": [],
            "unexpected_files": [],
            "hash_mismatches": [],
            "verified_count": 0,
        }

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_files: Dict[str, Dict[str, Any]] = manifest.get("files", {})
    actual_paths = {
        p.relative_to(root).as_posix(): p
        for p in collect_project_files(root, manifest_rel_path=manifest_rel_path)
    }

    missing_files = sorted(set(expected_files.keys()) - set(actual_paths.keys()))
    unexpected_files = sorted(set(actual_paths.keys()) - set(expected_files.keys()))
    hash_mismatches: List[Dict[str, str]] = []
    verified_count = 0

    for rel_posix in sorted(set(expected_files.keys()) & set(actual_paths.keys())):
        expected_hash = expected_files[rel_posix].get("sha256")
        actual_hash = compute_file_sha256(actual_paths[rel_posix])
        if actual_hash != expected_hash:
            hash_mismatches.append(
                {
                    "file": rel_posix,
                    "expected_sha256": str(expected_hash),
                    "actual_sha256": actual_hash,
                }
            )
        else:
            verified_count += 1

    passed = (
        len(missing_files) == 0
        and len(unexpected_files) == 0
        and len(hash_mismatches) == 0
        and verified_count == len(expected_files)
    )
    return {
        "passed": passed,
        "expected_count": len(expected_files),
        "verified_count": verified_count,
        "missing_files": missing_files,
        "unexpected_files": unexpected_files,
        "hash_mismatches": hash_mismatches,
    }


def run_full_audit(
    repo_root: Path,
    manifest_rel_path: str = DEFAULT_MANIFEST_REL_PATH,
) -> Dict[str, Any]:
    """Run all three scientific guard audits and return a unified report."""
    ast_report = audit_ast_asserts(repo_root)
    artifact_report = audit_forbidden_artifacts(repo_root)
    manifest_report = verify_manifest(repo_root, manifest_rel_path=manifest_rel_path)
    overall_passed = bool(
        ast_report["passed"] and artifact_report["passed"] and manifest_report["passed"]
    )
    return {
        "overall_passed": overall_passed,
        "ast_assert_audit": ast_report,
        "forbidden_artifact_audit": artifact_report,
        "sha256_manifest_audit": manifest_report,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run scientific guard and SHA-256 manifest audit.")
    parser.add_argument("--repo-root", default=".", help="Path to repository root.")
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST_REL_PATH, help="Relative path to manifest JSON.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true", help="Generate SHA-256 manifest.")
    mode.add_argument("--verify", action="store_true", help="Run full audit (AST, .tex/.pdf, SHA-256).")
    args = parser.parse_args(argv)

    root = Path(args.repo_root).resolve()
    if args.generate:
        manifest = generate_manifest(root, manifest_rel_path=args.manifest)
        print(json.dumps({"generated": True, "file_count": manifest["file_count"]}, ensure_ascii=False, indent=2))
        return 0

    report = run_full_audit(root, manifest_rel_path=args.manifest)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["overall_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
