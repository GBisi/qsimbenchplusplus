#!/usr/bin/env python3
"""Publish compact campaign progress to a dedicated Git branch."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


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
        summary_fp,
    )


def message(data: dict[str, Any]) -> str:
    prefix = "campaign complete" if isinstance(data.get("campaign_summary"), dict) else "campaign progress"
    return (
        f"{prefix}: {data['campaign_id']} "
        f"{data['resolved_runs']}/{data['total_runs']} "
        f"({data['percent_resolved']:.1f}%), "
        f"{data['successful_runs']} ok, {data['failed_runs']} failed"
    )


def markdown(data: dict[str, Any]) -> str:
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
        "Only compact progress metadata is pushed. Raw campaign artifacts remain on the compute host.",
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


def publish(worktree: Path, remote: str, branch: str, data: dict[str, Any]) -> bool:
    status_dir = worktree / "campaign_status"
    status_dir.mkdir(parents=True, exist_ok=True)
    name = sanitize(str(data["campaign_id"]))
    json_path = status_dir / f"{name}.json"
    md_path = status_dir / f"{name}.md"

    previous = read_json(json_path)
    if previous is not None and fingerprint(previous) == fingerprint(data):
        pushed = git(worktree, "push", remote, f"HEAD:refs/heads/{branch}", check=False)
        if pushed.returncode != 0:
            raise RuntimeError(pushed.stderr.strip() or "git push retry failed")
        return False

    json_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    md_path.write_text(markdown(data), encoding="utf-8")

    git(worktree, "add", str(json_path.relative_to(worktree)), str(md_path.relative_to(worktree)))
    if git(worktree, "diff", "--cached", "--quiet", check=False).returncode == 0:
        return False

    git(worktree, "commit", "-m", message(data))
    pushed = git(worktree, "push", remote, f"HEAD:refs/heads/{branch}", check=False)
    if pushed.returncode != 0:
        raise RuntimeError(pushed.stderr.strip() or "git push failed")
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--interval", type=int, default=900)
    parser.add_argument("--branch", default=None)
    parser.add_argument("--remote", default="origin")
    args = parser.parse_args()

    repo = args.repo.resolve()
    output_dir = args.output_dir.resolve()
    source_sha = git(repo, "rev-parse", "HEAD").stdout.strip()
    branch = args.branch or f"campaign-progress/{sanitize(args.campaign_id)}"
    worktree, parent = prepare_worktree(repo, branch, args.remote)

    print(f"Publishing campaign status to {args.remote}/{branch}", flush=True)
    try:
        while True:
            alive = process_alive(args.pid)
            data = snapshot(output_dir, args.campaign_id, source_sha)
            try:
                if publish(worktree, args.remote, branch, data):
                    print(message(data), flush=True)
            except Exception as exc:
                print(f"Status push failed; will retry: {exc}", flush=True)

            if not alive:
                time.sleep(2)
                data = snapshot(output_dir, args.campaign_id, source_sha)
                try:
                    if publish(worktree, args.remote, branch, data):
                        print(message(data), flush=True)
                except Exception as exc:
                    print(f"Final status push failed: {exc}", flush=True)
                break

            time.sleep(max(30, args.interval))
    finally:
        git(repo, "worktree", "remove", "--force", str(worktree), check=False)
        shutil.rmtree(parent, ignore_errors=True)
        git(repo, "worktree", "prune", check=False)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
