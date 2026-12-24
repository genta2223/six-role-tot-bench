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
TASK_SUITE_ARTIFACT_ID = "TASK_SUITE"
DEPENDENCIES_ARTIFACT_ID = "DEPENDENCIES"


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


SUITE_DYNAMIC_EXCLUDED_KEYS: frozenset[str] = frozenset()


def normalize_private_suite(suite_payload: Mapping[str, Any]) -> Dict[str, Any]:
    """C8-B02: Deterministically normalize the ENTIRE validated suite (all attributes, tasks sorted by task_id).

    Covers previously_used_in_project, model_training_exposure, forbidden_leak_terms_extra,
    title, difficulty, prompts, objective_criteria, budgets, and external_sampling_history.
    """
    normalized: Dict[str, Any] = {}
    for key in sorted(suite_payload.keys()):
        if key in SUITE_DYNAMIC_EXCLUDED_KEYS:
            continue
        val = suite_payload[key]
        if key == "tasks" and isinstance(val, list):
            normalized["tasks"] = [
                json.loads(json.dumps(t, ensure_ascii=False, sort_keys=True))
                for t in sorted(val, key=lambda item: str(item.get("task_id", "")) if isinstance(item, Mapping) else "")
            ]
        else:
            normalized[key] = json.loads(json.dumps(val, ensure_ascii=False, sort_keys=True))
    return normalized


def _canonical_private_suite_bytes(private_suite: Mapping[str, Any]) -> bytes:
    return json.dumps(private_suite, ensure_ascii=False, sort_keys=True).encode("utf-8")


def _canonical_dependencies_bytes(dependencies: Sequence[Mapping[str, Any]]) -> bytes:
    ordered = sorted(
        [
            {
                "dependency_id": str(d.get("dependency_id", "")),
                "kind": str(d.get("kind", "")),
                "relative_path": str(d.get("relative_path", "")),
                "raw_sha256": str(d.get("raw_sha256", "")),
                "task_id": d.get("task_id"),
            }
            for d in dependencies
        ],
        key=lambda item: (item["dependency_id"], item["relative_path"]),
    )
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
    suite_payload: Optional[Mapping[str, Any]] = None,
    suite_relative_path: Optional[str] = None,
    dependency_specs: Optional[Sequence[Mapping[str, Any]]] = None,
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

    pub_core: Dict[str, Any] = {
        "schema_version": "2.0.0",
        "scheme": SCHEME_ID,
        "artifact_count": len(public_entries),
        "private_index_commitment": private_index_commitment,
        "artifacts": public_entries,
    }

    # C7-B03: Seal normalized private_suite (prompts, objective_criteria, sampling history, seeds, reserve ranks)
    task_suite_commitment: Optional[str] = None
    task_suite_nonce_hex: Optional[str] = None
    private_suite: Optional[Dict[str, Any]] = None
    if suite_payload is not None:
        private_suite = normalize_private_suite(suite_payload)
        if deterministic_nonces is not None and TASK_SUITE_ARTIFACT_ID in deterministic_nonces:
            suite_nonce = deterministic_nonces[TASK_SUITE_ARTIFACT_ID]
        else:
            suite_nonce = secrets.token_bytes(NONCE_BYTES)
        task_suite_commitment = compute_commitment(
            artifact_id=TASK_SUITE_ARTIFACT_ID,
            nonce_bytes=suite_nonce,
            raw_bytes=_canonical_private_suite_bytes(private_suite),
        )
        task_suite_nonce_hex = suite_nonce.hex()
        pub_core["schema_version"] = "3.0.0"
        pub_core["task_suite_commitment"] = task_suite_commitment

    # C9-B02: Seal external dependency manifest (file-based graders, candidate pool, external data/hidden tests)
    dependencies_entries: List[Dict[str, Any]] = []
    dependencies_commitment: Optional[str] = None
    dependencies_nonce_hex: Optional[str] = None
    if dependency_specs is not None:
        seen_dep_keys: set[tuple[str, str]] = set()
        for d_idx, d_spec in enumerate(dependency_specs, start=1):
            dep_id = str(d_spec.get("dependency_id") or f"D{d_idx:04d}").strip()
            dep_kind = str(d_spec.get("kind") or "external_dependency").strip()
            dep_rel = str(d_spec.get("relative_path") or "").strip()
            if not dep_rel:
                raise SealedCommitmentError(f"Dependency index {d_idx} missing relative_path.")
            dep_full = (root / dep_rel).resolve()
            if not _is_within_root(dep_full, root):
                raise SealedCommitmentError(f"Dependency path escapes sealed root directory: {dep_rel}")
            if not dep_full.is_file():
                raise SealedCommitmentError(f"Dependency file not found: {dep_rel}")
            dep_posix = Path(dep_rel).as_posix()
            dep_key = (dep_kind, dep_posix)
            if dep_key in seen_dep_keys:
                continue
            seen_dep_keys.add(dep_key)
            dep_bytes = dep_full.read_bytes()
            dep_sha = hashlib.sha256(dep_bytes).hexdigest()
            exp_dep_sha = d_spec.get("expected_sha256")
            if exp_dep_sha is not None and dep_sha != str(exp_dep_sha):
                raise SealedCommitmentError(
                    f"Dependency '{dep_posix}' SHA-256 mismatch at seal time ({dep_sha} != {exp_dep_sha})."
                )
            if deterministic_nonces is not None and dep_id in deterministic_nonces:
                dep_nonce = deterministic_nonces[dep_id]
            else:
                dep_nonce = secrets.token_bytes(NONCE_BYTES)
            dep_commit = compute_commitment(artifact_id=dep_id, nonce_bytes=dep_nonce, raw_bytes=dep_bytes)
            dep_entry: Dict[str, Any] = {
                "dependency_id": dep_id,
                "kind": dep_kind,
                "relative_path": dep_posix,
                "raw_sha256": dep_sha,
                "nonce_hex": dep_nonce.hex(),
                "commitment_sha256": dep_commit,
                "task_id": d_spec.get("task_id"),
            }
            dependencies_entries.append(dep_entry)

        if deterministic_nonces is not None and DEPENDENCIES_ARTIFACT_ID in deterministic_nonces:
            deps_nonce = deterministic_nonces[DEPENDENCIES_ARTIFACT_ID]
        else:
            deps_nonce = secrets.token_bytes(NONCE_BYTES)
        dependencies_commitment = compute_commitment(
            artifact_id=DEPENDENCIES_ARTIFACT_ID,
            nonce_bytes=deps_nonce,
            raw_bytes=_canonical_dependencies_bytes(dependencies_entries),
        )
        dependencies_nonce_hex = deps_nonce.hex()
        pub_core["dependencies_commitment"] = dependencies_commitment

    pub_sha = hashlib.sha256(
        json.dumps(pub_core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    public_manifest = dict(pub_core)
    public_manifest["public_manifest_sha256"] = pub_sha

    private_manifest: Dict[str, Any] = {
        "schema_version": pub_core["schema_version"],
        "scheme": SCHEME_ID,
        "public_manifest_sha256": pub_sha,
        "private_index_commitment": private_index_commitment,
        "private_index_nonce_hex": index_nonce.hex(),
        "private_index": private_index,
        "artifact_count": len(private_entries),
        "artifacts": private_entries,
    }
    if task_suite_commitment is not None and private_suite is not None and task_suite_nonce_hex is not None:
        private_manifest["task_suite_commitment"] = task_suite_commitment
        private_manifest["task_suite_nonce_hex"] = task_suite_nonce_hex
        private_manifest["private_suite"] = private_suite
        if suite_relative_path is not None:
            private_manifest["suite_relative_path"] = Path(suite_relative_path).as_posix()
    if dependencies_commitment is not None and dependencies_nonce_hex is not None:
        private_manifest["dependencies_commitment"] = dependencies_commitment
        private_manifest["dependencies_nonce_hex"] = dependencies_nonce_hex
        private_manifest["dependencies"] = dependencies_entries
    return public_manifest, private_manifest


def verify_reveal(
    public_manifest: Mapping[str, Any],
    private_manifest: Mapping[str, Any],
    base_dir: Path,
    raise_on_error: bool = False,
    require_task_suite_commitment: bool = False,
    suite_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Verify post-experiment reveal against pre-registered public commitments."""
    violations: List[str] = []
    error_codes: List[str] = []
    root = base_dir.resolve()

    if public_manifest.get("scheme") != SCHEME_ID or private_manifest.get("scheme") != SCHEME_ID:
        violations.append(f"Unsupported or mismatched scheme (expected {SCHEME_ID}).")
        error_codes.append("SEALED_SCHEME_MISMATCH")

    pub_core: Dict[str, Any] = {
        "schema_version": public_manifest.get("schema_version"),
        "scheme": public_manifest.get("scheme"),
        "artifact_count": public_manifest.get("artifact_count"),
        "artifacts": public_manifest.get("artifacts"),
    }
    if "private_index_commitment" in public_manifest:
        pub_core["private_index_commitment"] = public_manifest.get("private_index_commitment")
    if "task_suite_commitment" in public_manifest:
        pub_core["task_suite_commitment"] = public_manifest.get("task_suite_commitment")
    if "dependencies_commitment" in public_manifest:
        pub_core["dependencies_commitment"] = public_manifest.get("dependencies_commitment")
    recomputed_pub_sha = hashlib.sha256(
        json.dumps(pub_core, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    if recomputed_pub_sha != public_manifest.get("public_manifest_sha256"):
        violations.append("public_manifest_sha256 integrity check failed.")
        error_codes.append("PUBLIC_MANIFEST_SHA256_MISMATCH")
    if private_manifest.get("public_manifest_sha256") != public_manifest.get("public_manifest_sha256"):
        violations.append("private_manifest.public_manifest_sha256 does not match public_manifest.")
        error_codes.append("PUBLIC_MANIFEST_SHA256_MISMATCH")

    # C6-B04: Verify private_index_commitment and metadata consistency (catches author_source / is_clean_control tampering)
    pub_idx_commit = public_manifest.get("private_index_commitment")
    priv_idx_commit = private_manifest.get("private_index_commitment")
    priv_index = private_manifest.get("private_index")
    priv_idx_nonce_hex = private_manifest.get("private_index_nonce_hex")
    if not pub_idx_commit or not priv_idx_commit or pub_idx_commit != priv_idx_commit:
        violations.append("private_index_commitment missing or mismatched between public and private manifests.")
        error_codes.append("PRIVATE_INDEX_COMMITMENT_MISMATCH")
    elif not isinstance(priv_index, list) or not isinstance(priv_idx_nonce_hex, str):
        violations.append("private_manifest missing private_index or private_index_nonce_hex.")
        error_codes.append("PRIVATE_INDEX_COMMITMENT_MISMATCH")
    else:
        try:
            idx_nonce_bytes = bytes.fromhex(priv_idx_nonce_hex)
        except ValueError:
            idx_nonce_bytes = b""
        if len(idx_nonce_bytes) != NONCE_BYTES:
            violations.append(f"private_index_nonce_hex length invalid (expected {NONCE_BYTES} bytes).")
            error_codes.append("PRIVATE_INDEX_COMMITMENT_MISMATCH")
        else:
            recomputed_idx_commit = compute_commitment(
                artifact_id=PRIVATE_INDEX_ARTIFACT_ID,
                nonce_bytes=idx_nonce_bytes,
                raw_bytes=_canonical_private_index_bytes(priv_index),
            )
            if recomputed_idx_commit != pub_idx_commit:
                violations.append("private_index_commitment verification failed (private_index tampered).")
                error_codes.append("PRIVATE_INDEX_COMMITMENT_MISMATCH")

    # C7-B03: Verify task_suite_commitment against both private_manifest and live suite.json on disk
    suite_task_ids: Optional[set[str]] = None
    has_suite_commit = "task_suite_commitment" in public_manifest or require_task_suite_commitment
    if has_suite_commit:
        pub_suite_commit = public_manifest.get("task_suite_commitment")
        priv_suite_commit = private_manifest.get("task_suite_commitment")
        priv_suite_obj = private_manifest.get("private_suite")
        priv_suite_nonce_hex = private_manifest.get("task_suite_nonce_hex")
        if not pub_suite_commit or not priv_suite_commit or pub_suite_commit != priv_suite_commit:
            violations.append("task_suite_commitment missing or mismatched between public and private manifests.")
            error_codes.append("TASK_SUITE_COMMITMENT_MISMATCH")
        elif not isinstance(priv_suite_obj, Mapping) or not isinstance(priv_suite_nonce_hex, str):
            violations.append("private_manifest missing private_suite or task_suite_nonce_hex.")
            error_codes.append("TASK_SUITE_COMMITMENT_MISMATCH")
        else:
            try:
                suite_nonce_bytes = bytes.fromhex(priv_suite_nonce_hex)
            except ValueError:
                suite_nonce_bytes = b""
            if len(suite_nonce_bytes) != NONCE_BYTES:
                violations.append(f"task_suite_nonce_hex length invalid (expected {NONCE_BYTES} bytes).")
                error_codes.append("TASK_SUITE_COMMITMENT_MISMATCH")
            else:
                recomputed_suite_commit = compute_commitment(
                    artifact_id=TASK_SUITE_ARTIFACT_ID,
                    nonce_bytes=suite_nonce_bytes,
                    raw_bytes=_canonical_private_suite_bytes(priv_suite_obj),
                )
                if recomputed_suite_commit != pub_suite_commit:
                    violations.append("task_suite_commitment verification failed (private_suite tampered).")
                    error_codes.append("TASK_SUITE_COMMITMENT_MISMATCH")

                # Verify against live suite.json file on disk
                live_suite_path: Optional[Path] = suite_path
                if live_suite_path is None and private_manifest.get("suite_relative_path"):
                    live_suite_path = (root / str(private_manifest["suite_relative_path"])).resolve()
                if live_suite_path is not None:
                    if not _is_within_root(live_suite_path, root) or not live_suite_path.is_file():
                        violations.append("Revealed suite.json missing or outside sealed root.")
                        error_codes.append("TASK_SUITE_COMMITMENT_MISMATCH")
                    else:
                        try:
                            live_suite_raw = json.loads(live_suite_path.read_text(encoding="utf-8"))
                            live_norm = normalize_private_suite(live_suite_raw)
                            live_commit = compute_commitment(
                                artifact_id=TASK_SUITE_ARTIFACT_ID,
                                nonce_bytes=suite_nonce_bytes,
                                raw_bytes=_canonical_private_suite_bytes(live_norm),
                            )
                            if live_commit != pub_suite_commit or live_norm != priv_suite_obj:
                                violations.append(
                                    "Live suite.json does not match sealed task_suite_commitment (prompt/criteria/sampling_seed tampered)."
                                )
                                error_codes.append("TASK_SUITE_COMMITMENT_MISMATCH")
                            suite_task_ids = {
                                str(t.get("task_id"))
                                for t in (live_norm.get("tasks") or [])
                                if isinstance(t, Mapping) and t.get("task_id")
                            }
                        except (OSError, ValueError):
                            violations.append("Failed to parse revealed suite.json.")
                            error_codes.append("TASK_SUITE_COMMITMENT_MISMATCH")
                elif require_task_suite_commitment:
                    violations.append("suite_relative_path or suite_path required to verify live suite.json.")
                    error_codes.append("TASK_SUITE_COMMITMENT_MISMATCH")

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
    artifact_task_ids: set[str] = set()
    private_index_task_ids: set[str] = {
        str(item["task_id"])
        for item in priv_index_map.values()
        if isinstance(item, Mapping) and item.get("task_id")
    }
    for artifact_id in sorted(set(pub_map.keys()) & set(priv_map.keys())):
        priv = priv_map[artifact_id]
        rel_path = str(priv.get("relative_path", ""))
        full_path = (root / rel_path).resolve()
        if not _is_within_root(full_path, root):
            violations.append(f"{artifact_id}: revealed file path escapes sealed root ({rel_path}).")
            error_codes.append("SEALED_PATH_ESCAPE")
            continue
        if full_path in seen_revealed_paths:
            violations.append(f"{artifact_id}: duplicate revealed file path ({rel_path}).")
            error_codes.append("DUPLICATE_SEALED_ARTIFACT")
            continue
        seen_revealed_paths.add(full_path)
        if not full_path.is_file():
            violations.append(f"{artifact_id}: revealed file missing ({rel_path}).")
            error_codes.append("REVEALED_ARTIFACT_MISSING")
            continue
        if artifact_id in priv_index_map:
            idx_item = priv_index_map[artifact_id]
            for meta_key in ("author_source", "is_clean_control", "task_id", "category", "source_family_id", "selection_rank"):
                if meta_key in idx_item and priv.get(meta_key) != idx_item.get(meta_key):
                    violations.append(
                        f"{artifact_id}: private manifest '{meta_key}' ({priv.get(meta_key)!r}) "
                        f"tampered vs committed private_index ({idx_item.get(meta_key)!r})."
                    )
                    error_codes.append("PRIVATE_INDEX_COMMITMENT_MISMATCH")
                    break
            else:
                pass
            if any(v.startswith(f"{artifact_id}: private manifest") for v in violations):
                continue
        try:
            nonce_bytes = bytes.fromhex(str(priv.get("nonce_hex", "")))
        except ValueError:
            violations.append(f"{artifact_id}: invalid nonce_hex.")
            error_codes.append("REVEAL_COMMITMENT_MISMATCH")
            continue
        if len(nonce_bytes) != NONCE_BYTES:
            violations.append(f"{artifact_id}: nonce length {len(nonce_bytes)} != {NONCE_BYTES}.")
            error_codes.append("REVEAL_COMMITMENT_MISMATCH")
            continue

        raw_bytes = full_path.read_bytes()
        actual_raw_sha = hashlib.sha256(raw_bytes).hexdigest()
        if actual_raw_sha != priv.get("raw_sha256"):
            violations.append(
                f"{artifact_id}: raw_sha256 mismatch (file tampered after sealing)."
            )
            error_codes.append("REVEAL_COMMITMENT_MISMATCH")
            continue

        recomputed_commit = compute_commitment(artifact_id, nonce_bytes, raw_bytes)
        if recomputed_commit != pub_map[artifact_id]:
            violations.append(
                f"{artifact_id}: commitment_sha256 mismatch against public manifest."
            )
            error_codes.append("REVEAL_COMMITMENT_MISMATCH")
            continue

        try:
            parsed_art = json.loads(raw_bytes.decode("utf-8"))
            if isinstance(parsed_art, Mapping) and isinstance(parsed_art.get("task_id"), str):
                artifact_task_ids.add(parsed_art["task_id"])
        except ValueError:
            pass
        verified_count += 1

    # C9-B02: Verify sealed external dependencies (file-based graders, candidate pool, external data)
    dependencies_verified_count = 0
    dependencies_expected_count = 0
    has_deps_commit = (
        "dependencies_commitment" in public_manifest
        or "dependencies" in private_manifest
    )
    sealed_dep_sha_by_path: Dict[str, str] = {}
    if has_deps_commit:
        pub_deps_commit = public_manifest.get("dependencies_commitment")
        priv_deps_commit = private_manifest.get("dependencies_commitment")
        priv_deps = private_manifest.get("dependencies")
        priv_deps_nonce_hex = private_manifest.get("dependencies_nonce_hex")
        if not pub_deps_commit or not priv_deps_commit or pub_deps_commit != priv_deps_commit:
            violations.append("dependencies_commitment missing or mismatched between public and private manifests.")
            error_codes.append("SEALED_DEPENDENCY_MISMATCH")
        elif not isinstance(priv_deps, list) or not isinstance(priv_deps_nonce_hex, str):
            violations.append("private_manifest missing dependencies list or dependencies_nonce_hex.")
            error_codes.append("SEALED_DEPENDENCY_MISMATCH")
        else:
            try:
                deps_nonce_bytes = bytes.fromhex(priv_deps_nonce_hex)
            except ValueError:
                deps_nonce_bytes = b""
            if len(deps_nonce_bytes) != NONCE_BYTES:
                violations.append(f"dependencies_nonce_hex length invalid (expected {NONCE_BYTES} bytes).")
                error_codes.append("SEALED_DEPENDENCY_MISMATCH")
            else:
                recomputed_deps_commit = compute_commitment(
                    artifact_id=DEPENDENCIES_ARTIFACT_ID,
                    nonce_bytes=deps_nonce_bytes,
                    raw_bytes=_canonical_dependencies_bytes(priv_deps),
                )
                if recomputed_deps_commit != pub_deps_commit:
                    violations.append("dependencies_commitment verification failed (dependencies manifest tampered).")
                    error_codes.append("SEALED_DEPENDENCY_MISMATCH")
            dependencies_expected_count = len(priv_deps)
            for dep in priv_deps:
                if not isinstance(dep, Mapping):
                    violations.append("Invalid dependency entry in private_manifest.dependencies.")
                    error_codes.append("SEALED_DEPENDENCY_MISMATCH")
                    continue
                dep_id = str(dep.get("dependency_id", "unknown_dep"))
                dep_rel = str(dep.get("relative_path", ""))
                dep_full = (root / dep_rel).resolve()
                if not _is_within_root(dep_full, root):
                    violations.append(f"{dep_id}: sealed dependency path escapes sealed root ({dep_rel}).")
                    error_codes.append("SEALED_PATH_ESCAPE")
                    continue
                if not dep_full.is_file():
                    violations.append(f"{dep_id}: sealed dependency file missing ({dep_rel}).")
                    error_codes.append("SEALED_DEPENDENCY_MISSING")
                    continue
                dep_raw = dep_full.read_bytes()
                dep_actual_sha = hashlib.sha256(dep_raw).hexdigest()
                if dep_actual_sha != dep.get("raw_sha256"):
                    violations.append(f"{dep_id}: sealed dependency SHA-256 mismatch ({dep_rel} modified after sealing).")
                    error_codes.append("SEALED_DEPENDENCY_MISMATCH")
                    continue
                try:
                    d_nonce = bytes.fromhex(str(dep.get("nonce_hex", "")))
                except ValueError:
                    d_nonce = b""
                if len(d_nonce) != NONCE_BYTES:
                    violations.append(f"{dep_id}: invalid dependency nonce_hex.")
                    error_codes.append("SEALED_DEPENDENCY_MISMATCH")
                    continue
                if compute_commitment(dep_id, d_nonce, dep_raw) != dep.get("commitment_sha256"):
                    violations.append(f"{dep_id}: dependency commitment_sha256 mismatch.")
                    error_codes.append("SEALED_DEPENDENCY_MISMATCH")
                    continue
                sealed_dep_sha_by_path[Path(dep_rel).as_posix()] = dep_actual_sha
                dependencies_verified_count += 1

    # C7-B03: Enforce task_id set consistency across suite, artifacts, and private_index
    if suite_task_ids is not None:
        if artifact_task_ids != suite_task_ids or private_index_task_ids != suite_task_ids:
            violations.append(
                "Revealed task_id set mismatch across suite.json, artifact files, and private_index."
            )
            error_codes.append("REVEAL_TASK_SET_MISMATCH")

    passed = (
        len(violations) == 0
        and verified_count == len(pub_map)
        and dependencies_verified_count == dependencies_expected_count
    )
    report = {
        "passed": passed,
        "scheme": SCHEME_ID,
        "expected_count": len(pub_map),
        "verified_count": verified_count,
        "dependencies_expected_count": dependencies_expected_count,
        "dependencies_verified_count": dependencies_verified_count,
        "public_manifest_sha256": public_manifest.get("public_manifest_sha256"),
        "task_suite_commitment": public_manifest.get("task_suite_commitment"),
        "dependencies_commitment": public_manifest.get("dependencies_commitment"),
        "revealed_task_ids": sorted(suite_task_ids) if suite_task_ids is not None else sorted(private_index_task_ids),
        "violations": violations,
        "error_codes": sorted(set(error_codes)),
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
