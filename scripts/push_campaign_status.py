#!/usr/bin/env python3
"""Publish campaign progress plus incremental compressed campaign archives."""

from __future__ import annotations

import argparse
import hashlib
import json
import lzma
import os
import re
import shutil
import socket
import subprocess
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


HASH_CHUNK = 8 * 1024 * 1024


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=check,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.tmp")
    temp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def sanitize(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")
    return value or "campaign"


def snapshot(output_dir: Path, campaign_id: str, source_sha: str) -> dict[str, Any]:
    manifest = read_json(output_dir / "manifest.json") or {}
    campaign = manifest.get("campaign")
    campaign = campaign if isinstance(campaign, dict) else {}
    total = int(campaign.get("total_runs") or manifest.get("task_count") or 0)

    successful = failed = unknown = 0
    latest_run_id: str | None = None
    latest_mtime = -1.0
    marker_dir = output_dir / "state" / "completed"

    if marker_dir.exists():
        for path in marker_dir.glob("*.json"):
            payload = read_json(path)
            if payload is None:
                unknown += 1
                continue
            status = payload.get("status")
            if status == "success":
                successful += 1
            elif status == "failed":
                failed += 1
            else:
                unknown += 1
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            if mtime > latest_mtime:
                latest_mtime = mtime
                latest_run_id = str(payload.get("run_id") or path.stem)

    resolved = successful + failed
    remaining = max(total - resolved, 0) if total else None
    percent = (100.0 * resolved / total) if total else 0.0
    final_summary = read_json(output_dir / "campaign_summary.json")

    try:
        disk_free_gib = round(shutil.disk_usage(output_dir).free / 1024**3, 2)
    except OSError:
        disk_free_gib = None

    try:
        load1, load5, load15 = (round(x, 2) for x in os.getloadavg())
    except (AttributeError, OSError):
        load1 = load5 = load15 = None

    return {
        "campaign_id": campaign_id,
        "source_sha": source_sha,
        "updated_at_utc": utc_now(),
        "host": socket.gethostname(),
        "total_runs": total,
        "resolved_runs": resolved,
        "successful_runs": successful,
        "failed_runs": failed,
        "unknown_markers": unknown,
        "remaining_runs": remaining,
        "percent_resolved": round(percent, 2),
        "latest_run_id": latest_run_id,
        "disk_free_gib": disk_free_gib,
        "load_average_1m": load1,
        "load_average_5m": load5,
        "load_average_15m": load15,
        "campaign_summary": final_summary,
    }


def prepare_worktree(repo: Path, branch: str, remote: str) -> tuple[Path, Path]:
    git(repo, "fetch", remote, "--prune", check=False)
    parent = Path(tempfile.mkdtemp(prefix="qsimbench-progress-"))
    worktree = parent / "worktree"
    remote_ref = f"refs/remotes/{remote}/{branch}"
    remote_exists = git(repo, "rev-parse", "--verify", "--quiet", remote_ref, check=False).returncode == 0
    base = f"{remote}/{branch}" if remote_exists else "HEAD"
    result = git(repo, "worktree", "add", "--force", "-B", branch, str(worktree), base, check=False)
    if result.returncode != 0:
        shutil.rmtree(parent, ignore_errors=True)
        raise RuntimeError(result.stderr.strip() or "Could not create progress worktree")
    return worktree, parent


def new_archive_index(
    campaign_id: str,
    source_sha: str,
    chunk_bytes: int,
    xz_preset: int,
    xz_extreme: bool,
) -> dict[str, Any]:
    return {
        "version": 1,
        "campaign_id": campaign_id,
        "source_sha": source_sha,
        "created_at_utc": utc_now(),
        "updated_at_utc": utc_now(),
        "compression": {
            "format": "tar.xz",
            "algorithm": "LZMA2",
            "preset": xz_preset,
            "extreme": xz_extreme,
            "chunk_bytes": chunk_bytes,
        },
        "files": {},
        "bundles": [],
    }


def stable_file_record(path: Path) -> dict[str, Any] | None:
    try:
        before = path.stat()
    except OSError:
        return None
    digest = sha256_file(path)
    try:
        after = path.stat()
    except OSError:
        return None
    if before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
        return None
    return {
        "size": after.st_size,
        "mtime_ns": after.st_mtime_ns,
        "sha256": digest,
    }


def changed_campaign_files(
    output_dir: Path,
    index: dict[str, Any],
    min_stable_age: int,
) -> list[tuple[Path, str, dict[str, Any]]]:
    previous = index.get("files") or {}
    cutoff = time.time() - max(0, min_stable_age)
    selected: list[tuple[Path, str, dict[str, Any]]] = []

    for path in sorted(output_dir.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        if path.name.startswith(".") and path.name.endswith(".tmp"):
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_mtime > cutoff:
            continue

        relative = path.relative_to(output_dir).as_posix()
        old = previous.get(relative)
        if (
            isinstance(old, dict)
            and int(old.get("size", -1)) == stat.st_size
            and int(old.get("mtime_ns", -1)) == stat.st_mtime_ns
        ):
            continue

        record = stable_file_record(path)
        if record is not None:
            selected.append((path, relative, record))

    return selected


def compress_bundle(
    output_dir: Path,
    selected: list[tuple[Path, str, dict[str, Any]]],
    temp_dir: Path,
    bundle_id: str,
    xz_preset: int,
    xz_extreme: bool,
) -> Path:
    archive_path = temp_dir / f"{bundle_id}.tar.xz"
    preset = xz_preset | (lzma.PRESET_EXTREME if xz_extreme else 0)

    with lzma.open(archive_path, "wb", preset=preset) as compressed:
        with tarfile.open(fileobj=compressed, mode="w|", format=tarfile.PAX_FORMAT) as tar:
            for path, relative, _ in selected:
                tar.add(path, arcname=relative, recursive=False)

    for path, relative, record in selected:
        stat = path.stat()
        if stat.st_size != record["size"] or stat.st_mtime_ns != record["mtime_ns"]:
            raise RuntimeError(f"Campaign file changed while archiving: {relative}")

    return archive_path


def split_archive(
    archive_path: Path,
    archive_dir: Path,
    bundle_id: str,
    chunk_bytes: int,
) -> tuple[list[dict[str, Any]], str, int]:
    bundles_dir = archive_dir / "bundles"
    bundles_dir.mkdir(parents=True, exist_ok=True)
    parts: list[dict[str, Any]] = []
    whole = hashlib.sha256()
    total = 0

    with archive_path.open("rb") as source:
        part_index = 0
        while chunk := source.read(chunk_bytes):
            whole.update(chunk)
            total += len(chunk)
            name = f"{bundle_id}.tar.xz.part-{part_index:04d}"
            relative = Path("bundles") / name
            target = archive_dir / relative
            temp = target.with_name(f".{target.name}.tmp")
            temp.write_bytes(chunk)
            temp.replace(target)
            parts.append(
                {
                    "path": relative.as_posix(),
                    "size": len(chunk),
                    "sha256": hashlib.sha256(chunk).hexdigest(),
                }
            )
            part_index += 1

    return parts, whole.hexdigest(), total


def archive_changed_data(
    output_dir: Path,
    archive_dir: Path,
    campaign_id: str,
    source_sha: str,
    chunk_bytes: int,
    xz_preset: int,
    xz_extreme: bool,
    min_stable_age: int,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    index_path = archive_dir / "index.json"
    index = read_json(index_path)
    if index is None:
        index = new_archive_index(campaign_id, source_sha, chunk_bytes, xz_preset, xz_extreme)

    if index.get("campaign_id") != campaign_id:
        raise RuntimeError("Archive index campaign_id does not match")
    if index.get("source_sha") != source_sha:
        raise RuntimeError(
            "Archive index source SHA differs from the running campaign; "
            "use a new campaign id or progress branch"
        )

    selected = changed_campaign_files(output_dir, index, min_stable_age)
    if not selected:
        return index, None

    sequence = len(index.get("bundles") or []) + 1
    bundle_id = f"bundle-{sequence:06d}"
    temp_parent = output_dir.parent

    with tempfile.TemporaryDirectory(prefix=".qsim-archive-", dir=temp_parent) as temp_name:
        temp_dir = Path(temp_name)
        archive_path = compress_bundle(
            output_dir,
            selected,
            temp_dir,
            bundle_id,
            xz_preset,
            xz_extreme,
        )
        parts, archive_sha256, compressed_bytes = split_archive(
            archive_path,
            archive_dir,
            bundle_id,
            chunk_bytes,
        )

    uncompressed_bytes = sum(int(record["size"]) for _, _, record in selected)
    bundle = {
        "sequence": sequence,
        "id": bundle_id,
        "created_at_utc": utc_now(),
        "file_count": len(selected),
        "uncompressed_bytes": uncompressed_bytes,
        "compressed_bytes": compressed_bytes,
        "archive_sha256": archive_sha256,
        "parts": parts,
    }

    files = index.setdefault("files", {})
    for _, relative, record in selected:
        files[relative] = {**record, "bundle": bundle_id}

    index.setdefault("bundles", []).append(bundle)
    index["updated_at_utc"] = utc_now()
    atomic_write_json(index_path, index)
    return index, bundle


def archive_stats(index: dict[str, Any]) -> dict[str, Any]:
    bundles = index.get("bundles") or []
    files = index.get("files") or {}
    return {
        "archive_bundles": len(bundles),
        "archived_files": len(files),
        "archive_compressed_bytes": sum(int(item.get("compressed_bytes", 0)) for item in bundles),
        "archive_uncompressed_bytes": sum(int(item.get("uncompressed_bytes", 0)) for item in bundles),
    }


def fingerprint(data: dict[str, Any]) -> tuple[Any, ...]:
    summary = data.get("campaign_summary")
    summary_fp = None
    if isinstance(summary, dict):
        summary_fp = (
            summary.get("success"),
            summary.get("executed"),
            summary.get("succeeded"),
            summary.get("failed"),
        )
    return (
        data.get("total_runs"),
        data.get("resolved_runs"),
        data.get("successful_runs"),
        data.get("failed_runs"),
        data.get("unknown_markers"),
        data.get("archive_bundles"),
        data.get("archived_files"),
        summary_fp,
    )


def message(data: dict[str, Any], bundle: dict[str, Any] | None) -> str:
    prefix = "campaign complete" if isinstance(data.get("campaign_summary"), dict) else "campaign progress"
    base = (
        f"{prefix}: {data['campaign_id']} "
        f"{data['resolved_runs']}/{data['total_runs']} "
        f"({data['percent_resolved']:.1f}%), "
        f"{data['successful_runs']} ok, {data['failed_runs']} failed"
    )
    if bundle is not None:
        mib = bundle["compressed_bytes"] / (1024 * 1024)
        base += f" | archived {bundle['file_count']} files in {bundle['id']} ({mib:.1f} MiB)"
    return base


def markdown(data: dict[str, Any]) -> str:
    compressed_mib = float(data.get("archive_compressed_bytes", 0)) / (1024 * 1024)
    uncompressed_mib = float(data.get("archive_uncompressed_bytes", 0)) / (1024 * 1024)
    ratio = (
        float(data.get("archive_uncompressed_bytes", 0))
        / max(1.0, float(data.get("archive_compressed_bytes", 0)))
    )
    lines = [
        f"# Campaign status: {data['campaign_id']}",
        "",
        f"- Updated: `{data['updated_at_utc']}`",
        f"- Source commit: `{data['source_sha']}`",
        f"- Host: `{data['host']}`",
        f"- Progress: **{data['resolved_runs']} / {data['total_runs']}** ({data['percent_resolved']:.2f}%)",
        f"- Successful: **{data['successful_runs']}**",
        f"- Failed: **{data['failed_runs']}**",
        f"- Remaining: **{data['remaining_runs']}**",
        f"- Latest run id: `{data['latest_run_id'] or 'n/a'}`",
        f"- Free disk: `{data['disk_free_gib']} GiB`",
        f"- Load average: `{data['load_average_1m']}, {data['load_average_5m']}, {data['load_average_15m']}`",
        "",
        "## Incremental archive",
        "",
        f"- Bundles: **{data.get('archive_bundles', 0)}**",
        f"- Archived files: **{data.get('archived_files', 0)}**",
        f"- Original bytes represented: **{uncompressed_mib:.1f} MiB**",
        f"- Compressed bytes in Git: **{compressed_mib:.1f} MiB**",
        f"- Compression ratio: **{ratio:.2f}x**",
        "",
        "Archives are immutable incremental tar.xz bundles split into GitHub-safe chunks.",
        "Later bundles overwrite older versions of a path during restore.",
        "",
    ]
    if isinstance(data.get("campaign_summary"), dict):
        lines += [
            "## Final campaign summary",
            "",
            "```json",
            json.dumps(data["campaign_summary"], indent=2, sort_keys=True),
            "```",
            "",
        ]
    return "\n".join(lines)


def publish(
    worktree: Path,
    remote: str,
    branch: str,
    data: dict[str, Any],
    output_dir: Path,
    archive_data: bool,
    chunk_bytes: int,
    xz_preset: int,
    xz_extreme: bool,
    min_stable_age: int,
) -> bool:
    name = sanitize(str(data["campaign_id"]))
    status_dir = worktree / "campaign_status"
    archive_dir = worktree / "campaign_archive" / name
    status_dir.mkdir(parents=True, exist_ok=True)

    archive_index: dict[str, Any]
    bundle: dict[str, Any] | None = None
    if archive_data:
        archive_index, bundle = archive_changed_data(
            output_dir=output_dir,
            archive_dir=archive_dir,
            campaign_id=str(data["campaign_id"]),
            source_sha=str(data["source_sha"]),
            chunk_bytes=chunk_bytes,
            xz_preset=xz_preset,
            xz_extreme=xz_extreme,
            min_stable_age=min_stable_age,
        )
    else:
        archive_index = read_json(archive_dir / "index.json") or {"files": {}, "bundles": []}

    data.update(archive_stats(archive_index))
    json_path = status_dir / f"{name}.json"
    md_path = status_dir / f"{name}.md"
    previous = read_json(json_path)

    json_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    md_path.write_text(markdown(data), encoding="utf-8")

    git(worktree, "add", str(json_path.relative_to(worktree)), str(md_path.relative_to(worktree)))
    if archive_data and archive_dir.exists():
        git(worktree, "add", str(archive_dir.relative_to(worktree)))

    staged = git(worktree, "diff", "--cached", "--quiet", check=False).returncode != 0
    if staged:
        git(worktree, "commit", "-m", message(data, bundle))

    pushed = git(worktree, "push", remote, f"HEAD:refs/heads/{branch}", check=False)
    if pushed.returncode != 0:
        raise RuntimeError(pushed.stderr.strip() or "git push failed")

    if previous is None:
        return staged
    return staged or fingerprint(previous) != fingerprint(data)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--interval", type=int, default=900)
    parser.add_argument("--branch", default=None)
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--archive-data", action="store_true")
    parser.add_argument("--chunk-mib", type=int, default=45)
    parser.add_argument("--xz-preset", type=int, default=9, choices=range(0, 10))
    parser.add_argument("--no-xz-extreme", action="store_true")
    parser.add_argument("--min-stable-age", type=int, default=15)
    args = parser.parse_args()

    repo = args.repo.resolve()
    output_dir = args.output_dir.resolve()
    source_sha = git(repo, "rev-parse", "HEAD").stdout.strip()
    branch = args.branch or f"campaign-progress/{sanitize(args.campaign_id)}"
    worktree, parent = prepare_worktree(repo, branch, args.remote)
    chunk_bytes = args.chunk_mib * 1024 * 1024

    print(
        f"Publishing campaign status to {args.remote}/{branch}; "
        f"archive_data={args.archive_data}, chunk_mib={args.chunk_mib}, "
        f"xz_preset={args.xz_preset}, xz_extreme={not args.no_xz_extreme}",
        flush=True,
    )
    try:
        while True:
            alive = process_alive(args.pid)
            data = snapshot(output_dir, args.campaign_id, source_sha)
            try:
                changed = publish(
                    worktree=worktree,
                    remote=args.remote,
                    branch=branch,
                    data=data,
                    output_dir=output_dir,
                    archive_data=args.archive_data,
                    chunk_bytes=chunk_bytes,
                    xz_preset=args.xz_preset,
                    xz_extreme=not args.no_xz_extreme,
                    min_stable_age=args.min_stable_age if alive else 0,
                )
                if changed:
                    print(message(data, None), flush=True)
            except Exception as exc:
                print(f"Status/archive push failed; will retry: {exc}", flush=True)

            if not alive:
                break

            time.sleep(max(30, args.interval))
    finally:
        git(repo, "worktree", "remove", "--force", str(worktree), check=False)
        shutil.rmtree(parent, ignore_errors=True)
        git(repo, "worktree", "prune", check=False)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
