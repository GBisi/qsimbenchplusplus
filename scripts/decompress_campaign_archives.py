#!/usr/bin/env python3
"""Restore and verify incremental qsimbench campaign archives."""

from __future__ import annotations

import argparse
import hashlib
import json
import lzma
import os
import shutil
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Any


def sha256_file(path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def read_index(archive_dir: Path) -> dict[str, Any]:
    path = archive_dir / "index.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SystemExit(f"Archive index not found: {path}") from exc
    if data.get("version") != 1:
        raise SystemExit(f"Unsupported archive index version: {data.get('version')!r}")
    return data


def safe_relative_path(name: str) -> Path:
    pure = PurePosixPath(name)
    if pure.is_absolute() or not pure.parts or any(part in {"", ".", ".."} for part in pure.parts):
        raise RuntimeError(f"Unsafe archive member path: {name!r}")
    return Path(*pure.parts)


def concatenate_and_verify(bundle: dict[str, Any], archive_dir: Path, temp_dir: Path) -> Path:
    bundle_id = str(bundle["id"])
    joined = temp_dir / f"{bundle_id}.tar.xz"
    whole = hashlib.sha256()

    with joined.open("wb") as out:
        for part in bundle["parts"]:
            part_path = archive_dir / part["path"]
            if not part_path.is_file():
                raise RuntimeError(f"Missing archive chunk: {part_path}")
            size = part_path.stat().st_size
            if size != int(part["size"]):
                raise RuntimeError(
                    f"Size mismatch for {part_path}: expected {part['size']}, got {size}"
                )
            actual_sha = sha256_file(part_path)
            if actual_sha != part["sha256"]:
                raise RuntimeError(
                    f"SHA-256 mismatch for {part_path}: expected {part['sha256']}, got {actual_sha}"
                )
            with part_path.open("rb") as src:
                while chunk := src.read(8 * 1024 * 1024):
                    out.write(chunk)
                    whole.update(chunk)

    actual_whole_sha = whole.hexdigest()
    if actual_whole_sha != bundle["archive_sha256"]:
        raise RuntimeError(
            f"Bundle SHA-256 mismatch for {bundle_id}: "
            f"expected {bundle['archive_sha256']}, got {actual_whole_sha}"
        )
    return joined


def extract_bundle(archive_path: Path, output_dir: Path) -> None:
    with lzma.open(archive_path, "rb") as compressed:
        with tarfile.open(fileobj=compressed, mode="r|") as tar:
            for member in tar:
                relative = safe_relative_path(member.name)
                if member.issym() or member.islnk() or member.isdev():
                    raise RuntimeError(f"Refusing non-regular archive member: {member.name!r}")
                target = output_dir / relative
                target.parent.mkdir(parents=True, exist_ok=True)

                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                if not member.isfile():
                    raise RuntimeError(f"Unsupported archive member type: {member.name!r}")

                source = tar.extractfile(member)
                if source is None:
                    raise RuntimeError(f"Could not read archive member: {member.name!r}")

                temp_target = target.with_name(f".{target.name}.restore-tmp")
                with source, temp_target.open("wb") as dest:
                    shutil.copyfileobj(source, dest, length=8 * 1024 * 1024)
                os.chmod(temp_target, member.mode & 0o777)
                os.utime(temp_target, (member.mtime, member.mtime))
                temp_target.replace(target)


def verify_restored_files(index: dict[str, Any], output_dir: Path) -> None:
    failures: list[str] = []
    files = index.get("files") or {}

    for relative, record in files.items():
        target = output_dir / safe_relative_path(relative)
        if not target.is_file():
            failures.append(f"missing: {relative}")
            continue
        size = target.stat().st_size
        if size != int(record["size"]):
            failures.append(f"size mismatch: {relative}")
            continue
        actual_sha = sha256_file(target)
        if actual_sha != record["sha256"]:
            failures.append(f"sha256 mismatch: {relative}")

    if failures:
        preview = "\n".join(failures[:20])
        extra = len(failures) - 20
        suffix = f"\n... and {extra} more" if extra > 0 else ""
        raise RuntimeError(f"Restored-file verification failed:\n{preview}{suffix}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reassemble, verify, and restore incremental qsimbench tar.xz archives."
    )
    parser.add_argument(
        "--archive-dir",
        type=Path,
        required=True,
        help="campaign_archive/<campaign-id> directory from the progress branch",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify compressed chunks and bundle hashes without extracting",
    )
    parser.add_argument(
        "--skip-final-file-verification",
        action="store_true",
        help="Skip SHA-256 verification of restored files after extraction",
    )
    args = parser.parse_args()

    archive_dir = args.archive_dir.resolve()
    output_dir = args.output_dir.resolve()
    index = read_index(archive_dir)
    bundles = sorted(index.get("bundles") or [], key=lambda item: int(item["sequence"]))

    if not args.verify_only:
        output_dir.mkdir(parents=True, exist_ok=True)

    temp_parent = output_dir.parent if output_dir.parent.exists() else Path(tempfile.gettempdir())
    with tempfile.TemporaryDirectory(prefix=".qsim-restore-", dir=temp_parent) as temp_name:
        temp_dir = Path(temp_name)
        for bundle in bundles:
            print(
                f"Verifying {bundle['id']} "
                f"({bundle['file_count']} files, {bundle['compressed_bytes']} compressed bytes)"
            )
            joined = concatenate_and_verify(bundle, archive_dir, temp_dir)
            if not args.verify_only:
                extract_bundle(joined, output_dir)
            joined.unlink(missing_ok=True)

    if not args.verify_only and not args.skip_final_file_verification:
        print("Verifying restored file hashes...")
        verify_restored_files(index, output_dir)

    print(
        f"OK: {len(bundles)} bundle(s), "
        f"{len(index.get('files') or {})} tracked file(s)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
