#!/usr/bin/env python3
"""Seal closure_manifest.json with SHA-256 digests and read-only integrity verifier."""

from __future__ import annotations

import hashlib
import json
import pathlib
from typing import Any


def sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal_closure_manifest(out_root: pathlib.Path, rel_paths: list[str], extra_meta: dict[str, Any] | None = None) -> dict[str, Any]:
    digests: dict[str, str] = {}
    for rel in sorted(set(rel_paths)):
        fp = out_root / rel
        if not fp.is_file():
            raise FileNotFoundError(f"SEAL_MISSING_ARTIFACT:{rel}")
        digests[rel] = sha256_file(fp)
    manifest = {
        "schema_version": "JC03_VIRTUAL_M1_GP_V2_CLOSURE_MANIFEST_V1",
        "artifact_count": len(digests),
        "artifact_sha256": digests,
        **(extra_meta or {}),
    }
    out_path = out_root / "SEALED_RESULTS" / "closure_manifest.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    out_path.write_bytes(raw)
    return {"manifest_path": str(out_path), "manifest_sha256": hashlib.sha256(raw).hexdigest(), "manifest": manifest}


def verify_closure_manifest(out_root: pathlib.Path) -> dict[str, Any]:
    mpath = out_root / "SEALED_RESULTS" / "closure_manifest.json"
    if not mpath.is_file():
        return {"passed": False, "errors": ["CLOSURE_MANIFEST_MISSING"]}
    doc = json.loads(mpath.read_text(encoding="utf-8"))
    errors: list[str] = []
    for rel, expected in (doc.get("artifact_sha256") or {}).items():
        fp = out_root / rel
        if not fp.is_file():
            errors.append(f"MISSING:{rel}")
            continue
        actual = sha256_file(fp)
        if actual != expected:
            errors.append(f"SHA_MISMATCH:{rel}")
    return {"passed": len(errors) == 0, "errors": errors, "checked_count": len(doc.get("artifact_sha256") or {})}
