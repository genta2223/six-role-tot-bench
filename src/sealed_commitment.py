"""Sealed commitment generator and reveal verifier (C1-A / SHA256_DOMAIN_NONCE_RAW_BYTES).

Scheme:
  commitment = SHA256(domain_separator || length_prefixed_artifact_id || nonce_32bytes || original_file_bytes)

Produces:
1. Public manifest (preregistered_sealed_hashes.json): opaque IDs (A0001, ...) and
   commitment hashes ONLY (no filenames, paths, author sources, or clean-control flags).
2. Private sealed manifest (isolated storage): opaque ID, relative_path, raw_sha256,
   32-byte nonce hex, author_source, is_clean_control, and commitment_sha256.

Scientific Guards:
- AST assert == 0
- Cryptographic 32-byte nonce via secrets.token_bytes(32)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import struct
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


SCHEME_ID = "SHA256_DOMAIN_NONCE_RAW_BYTES"
DOMAIN_SEPARATOR = b"six-role-tot-bench:sealed-commitment:v1\x00"
NONCE_BYTES = 32
PRIVATE_INDEX_ARTIFACT_ID = "PRIVATE_INDEX"


class SealedCommitmentError(ValueError):
    """Raised when sealed commitment creation or post-experiment reveal verification fails."""


def _is_within_root(target: Path, root: Path) -> bool:
    try:
        target.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _canonical_private_index_bytes(private_index: Sequence[Mapping[str, Any]]) -> bytes:
    ordered = sorted(private_index, key=lambda item: str(item.get("artifact_id", "")))
    return json.dumps(ordered, ensure_ascii=False, sort_keys=True).encode("utf-8")


def compute_commitment(
    artifact_id: str,
    nonce_bytes: bytes,
    raw_bytes: bytes,
) -> str:
    """Compute SHA256(domain_separator || uint32_be(len(id)) || id || nonce_32bytes || raw_bytes)."""
    if not isinstance(artifact_id, str) or not artifact_id.strip():
        raise SealedCommitmentError("artifact_id must be a non-empty string.")
    if not isinstance(nonce_bytes, (bytes, bytearray)) or len(nonce_bytes) != NONCE_BYTES:
        raise SealedCommitmentError(f"nonce_bytes must be exactly {NONCE_BYTES} bytes.")
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise SealedCommitmentError("raw_bytes must be bytes.")

    id_bytes = artifact_id.encode("utf-8")
    hasher = hashlib.sha256()
    hasher.update(DOMAIN_SEPARATOR)
    hasher.update(struct.pack(">I", len(id_bytes)))
    hasher.update(id_bytes)
    hasher.update(nonce_bytes)
    hasher.update(raw_bytes)
    return hasher.hexdigest()


def create_sealed_manifests(
    artifact_specs: Sequence[Mapping[str, Any]],
    base_dir: Path,
    deterministic_nonces: Optional[Mapping[str, bytes]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Create paired public (opaque) and private (isolated) sealed commitment manifests.

    Each item in artifact_specs must provide:
      - relative_path: str (relative to base_dir)
      - author_source: str ('external' | 'chatgpt' | 'neon')
      - is_clean_control: bool
    """
    if not artifact_specs:
        raise SealedCommitmentError("artifact_specs must be non-empty.")

    root = base_dir.resolve()
    public_entries: List[Dict[str, str]] = []
    private_entries: List[Dict[str, Any]] = []
    private_index: List[Dict[str, Any]] = []
    seen_resolved_paths: set[Path] = set()

    for idx, spec in enumerate(artifact_specs, start=1):
        artifact_id = f"A{idx:04d}"
        rel_path = str(spec.get("relative_path", "")).strip()
        if not rel_path:
            raise SealedCommitmentError(f"Artifact index {idx} missing relative_path.")
        full_path = (root / rel_path).resolve()
        if not _is_within_root(full_path, root):
            raise SealedCommitmentError(
                f"Artifact path escapes sealed root directory: {rel_path}"
            )
        if not full_path.is_file():
            raise SealedCommitmentError(f"Artifact file not found: {rel_path}")
        if full_path in seen_resolved_paths:
            raise SealedCommitmentError(
                f"Duplicate artifact file reference detected: '{rel_path}' is already referenced by another task."
            )
        seen_resolved_paths.add(full_path)

        author_source = spec.get("author_source")
        is_clean = spec.get("is_clean_control")
        if author_source not in ("external", "chatgpt", "neon"):
            raise SealedCommitmentError(f"Invalid author_source for {rel_path}: {author_source!r}")
        if not isinstance(is_clean, bool):
            raise SealedCommitmentError(f"is_clean_control must be bool for {rel_path}.")

        raw_bytes = full_path.read_bytes()
        raw_sha256 = hashlib.sha256(raw_bytes).hexdigest()

        if deterministic_nonces is not None and artifact_id in deterministic_nonces:
            nonce = deterministic_nonces[artifact_id]
        else:
            nonce = secrets.token_bytes(NONCE_BYTES)

        commitment = compute_commitment(artifact_id=artifact_id, nonce_bytes=nonce, raw_bytes=raw_bytes)
        public_entries.append(
            {
                "artifact_id": artifact_id,
                "commitment_sha256": commitment,
            }
        )
        priv_entry: Dict[str, Any] = {
            "artifact_id": artifact_id,
            "relative_path": Path(rel_path).as_posix(),
            "raw_sha256": raw_sha256,
            "nonce_hex": nonce.hex(),
            "author_source": author_source,
            "is_clean_control": is_clean,
            "commitment_sha256": commitment,
        }
        idx_entry: Dict[str, Any] = {
            "artifact_id": artifact_id,
            "author_source": author_source,
            "is_clean_control": is_clean,
        }
        for opt_key in ("task_id", "category", "source_family_id", "selection_rank"):
            if opt_key in spec and spec[opt_key] is not None:
                priv_entry[opt_key] = spec[opt_key]
                idx_entry[opt_key] = spec[opt_key]
        private_entries.append(priv_entry)
        private_index.append(idx_entry)

    # C6-B04: Commit normalized private index via SHA256_DOMAIN_NONCE_RAW_BYTES
    if deterministic_nonces is not None and PRIVATE_INDEX_ARTIFACT_ID in deterministic_nonces:
        index_nonce = deterministic_nonces[PRIVATE_INDEX_ARTIFACT_ID]
    else:
        index_nonce = secrets.token_bytes(NONCE_BYTES)
    index_bytes = _canonical_private_index_bytes(private_index)
    private_index_commitment = compute_commitment(
        artifact_id=PRIVATE_INDEX_ARTIFACT_ID,
        nonce_bytes=index_nonce,
        raw_bytes=index_bytes,
    )

    pub_core = {
        "schema_version": "2.0.0",
        "scheme": SCHEME_ID,
        "artifact_count": len(public_entries),
        "private_index_commitment": private_index_commitment,
        "artifacts": public_entries,
    }
    pub_sha = hashlib.sha256(
        json.dumps(pub_core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    public_manifest = dict(pub_core)
    public_manifest["public_manifest_sha256"] = pub_sha

    private_manifest = {
        "schema_version": "2.0.0",
        "scheme": SCHEME_ID,
        "public_manifest_sha256": pub_sha,
        "private_index_commitment": private_index_commitment,
        "private_index_nonce_hex": index_nonce.hex(),
        "private_index": private_index,
        "artifact_count": len(private_entries),
        "artifacts": private_entries,
    }
    return public_manifest, private_manifest


def verify_reveal(
    public_manifest: Mapping[str, Any],
    private_manifest: Mapping[str, Any],
    base_dir: Path,
    raise_on_error: bool = False,
) -> Dict[str, Any]:
    """Verify post-experiment reveal against pre-registered public commitments."""
    violations: List[str] = []
    root = base_dir.resolve()

    if public_manifest.get("scheme") != SCHEME_ID or private_manifest.get("scheme") != SCHEME_ID:
        violations.append(f"Unsupported or mismatched scheme (expected {SCHEME_ID}).")

    pub_core: Dict[str, Any] = {
        "schema_version": public_manifest.get("schema_version"),
        "scheme": public_manifest.get("scheme"),
        "artifact_count": public_manifest.get("artifact_count"),
        "artifacts": public_manifest.get("artifacts"),
    }
    if "private_index_commitment" in public_manifest:
        pub_core["private_index_commitment"] = public_manifest.get("private_index_commitment")
    recomputed_pub_sha = hashlib.sha256(
        json.dumps(pub_core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    if recomputed_pub_sha != public_manifest.get("public_manifest_sha256"):
        violations.append("public_manifest_sha256 integrity check failed.")
    if private_manifest.get("public_manifest_sha256") != public_manifest.get("public_manifest_sha256"):
        violations.append("private_manifest.public_manifest_sha256 does not match public_manifest.")

    # C6-B04: Verify private_index_commitment and metadata consistency (catches author_source / is_clean_control tampering)
    pub_idx_commit = public_manifest.get("private_index_commitment")
    priv_idx_commit = private_manifest.get("private_index_commitment")
    priv_index = private_manifest.get("private_index")
    priv_idx_nonce_hex = private_manifest.get("private_index_nonce_hex")
    if not pub_idx_commit or not priv_idx_commit or pub_idx_commit != priv_idx_commit:
        violations.append("private_index_commitment missing or mismatched between public and private manifests.")
    elif not isinstance(priv_index, list) or not isinstance(priv_idx_nonce_hex, str):
        violations.append("private_manifest missing private_index or private_index_nonce_hex.")
    else:
        try:
            idx_nonce_bytes = bytes.fromhex(priv_idx_nonce_hex)
        except ValueError:
            idx_nonce_bytes = b""
        if len(idx_nonce_bytes) != NONCE_BYTES:
            violations.append(f"private_index_nonce_hex length invalid (expected {NONCE_BYTES} bytes).")
        else:
            recomputed_idx_commit = compute_commitment(
                artifact_id=PRIVATE_INDEX_ARTIFACT_ID,
                nonce_bytes=idx_nonce_bytes,
                raw_bytes=_canonical_private_index_bytes(priv_index),
            )
            if recomputed_idx_commit != pub_idx_commit:
                violations.append("private_index_commitment verification failed (private_index tampered).")

    priv_index_map: Dict[str, Mapping[str, Any]] = {}
    if isinstance(priv_index, list):
        for item in priv_index:
            if isinstance(item, Mapping) and "artifact_id" in item:
                priv_index_map[str(item["artifact_id"])] = item

    pub_map = {
        str(item["artifact_id"]): str(item["commitment_sha256"])
        for item in (public_manifest.get("artifacts") or [])
    }
    priv_map = {
        str(item["artifact_id"]): item
        for item in (private_manifest.get("artifacts") or [])
    }

    if set(pub_map.keys()) != set(priv_map.keys()):
        violations.append(
            f"Artifact ID set mismatch: missing={sorted(set(pub_map) - set(priv_map))}, "
            f"unexpected={sorted(set(priv_map) - set(pub_map))}."
        )
    if priv_index_map and set(priv_index_map.keys()) != set(pub_map.keys()):
        violations.append("private_index artifact_id set does not match public_manifest artifacts.")

    verified_count = 0
    seen_revealed_paths: set[Path] = set()
    for artifact_id in sorted(set(pub_map.keys()) & set(priv_map.keys())):
        priv = priv_map[artifact_id]
        rel_path = str(priv.get("relative_path", ""))
        full_path = (root / rel_path).resolve()
        if not _is_within_root(full_path, root):
            violations.append(f"{artifact_id}: revealed file path escapes sealed root ({rel_path}).")
            continue
        if full_path in seen_revealed_paths:
            violations.append(f"{artifact_id}: duplicate revealed file path ({rel_path}).")
            continue
        seen_revealed_paths.add(full_path)
        if not full_path.is_file():
            violations.append(f"{artifact_id}: revealed file missing ({rel_path}).")
            continue
        if artifact_id in priv_index_map:
            idx_item = priv_index_map[artifact_id]
            for meta_key in ("author_source", "is_clean_control", "task_id", "category", "source_family_id", "selection_rank"):
                if meta_key in idx_item and priv.get(meta_key) != idx_item.get(meta_key):
                    violations.append(
                        f"{artifact_id}: private manifest '{meta_key}' ({priv.get(meta_key)!r}) "
                        f"tampered vs committed private_index ({idx_item.get(meta_key)!r})."
                    )
                    break
            else:
                pass
            if any(v.startswith(f"{artifact_id}: private manifest") for v in violations):
                continue
        try:
            nonce_bytes = bytes.fromhex(str(priv.get("nonce_hex", "")))
        except ValueError:
            violations.append(f"{artifact_id}: invalid nonce_hex.")
            continue
        if len(nonce_bytes) != NONCE_BYTES:
            violations.append(f"{artifact_id}: nonce length {len(nonce_bytes)} != {NONCE_BYTES}.")
            continue

        raw_bytes = full_path.read_bytes()
        actual_raw_sha = hashlib.sha256(raw_bytes).hexdigest()
        if actual_raw_sha != priv.get("raw_sha256"):
            violations.append(
                f"{artifact_id}: raw_sha256 mismatch (file tampered after sealing)."
            )
            continue

        recomputed_commit = compute_commitment(artifact_id, nonce_bytes, raw_bytes)
        if recomputed_commit != pub_map[artifact_id]:
            violations.append(
                f"{artifact_id}: commitment_sha256 mismatch against public manifest."
            )
            continue
        verified_count += 1

    passed = len(violations) == 0 and verified_count == len(pub_map)
    report = {
        "passed": passed,
        "scheme": SCHEME_ID,
        "expected_count": len(pub_map),
        "verified_count": verified_count,
        "public_manifest_sha256": public_manifest.get("public_manifest_sha256"),
        "violations": violations,
    }
    if raise_on_error and not passed:
        raise SealedCommitmentError("; ".join(violations))
    return report


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate or verify SHA256_DOMAIN_NONCE_RAW_BYTES sealed commitments.")
    parser.add_argument("--base-dir", default=".", help="Base directory for artifact relative paths.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("seal", help="Generate public and private sealed commitment manifests.")
    p_gen.add_argument("--specs", required=True, help="JSON list of artifact specs.")
    p_gen.add_argument("--public-out", required=True, help="Output path for preregistered_sealed_hashes.json.")
    p_gen.add_argument("--private-out", required=True, help="Output path for isolated private manifest JSON.")

    p_ver = sub.add_parser("verify", help="Verify revealed artifacts against public & private manifests.")
    p_ver.add_argument("--public", required=True, help="Path to preregistered_sealed_hashes.json.")
    p_ver.add_argument("--private", required=True, help="Path to isolated private manifest JSON.")

    args = parser.parse_args(argv)
    base = Path(args.base_dir).resolve()

    if args.cmd == "seal":
        specs = json.loads(Path(args.specs).read_text(encoding="utf-8"))
        pub, priv = create_sealed_manifests(specs, base_dir=base)
        Path(args.public_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.private_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.public_out).write_bytes((json.dumps(pub, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        Path(args.private_out).write_bytes((json.dumps(priv, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        print(json.dumps({"sealed": True, "artifact_count": pub["artifact_count"], "public_manifest_sha256": pub["public_manifest_sha256"]}, ensure_ascii=False, indent=2))
        return 0

    pub = json.loads(Path(args.public).read_text(encoding="utf-8"))
    priv = json.loads(Path(args.private).read_text(encoding="utf-8"))
    report = verify_reveal(pub, priv, base_dir=base, raise_on_error=False)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
