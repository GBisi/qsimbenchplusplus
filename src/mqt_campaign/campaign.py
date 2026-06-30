"""Campaign orchestration."""

from __future__ import annotations

import concurrent.futures as cf
import json
from pathlib import Path
from typing import Any

from tqdm import tqdm

from .config import CampaignConfig
from .env import configure_thread_environment
from .json_utils import atomic_write_json
from .storage import CampaignWriter, is_run_completed
from .tasks import build_tasks, task_summary
from .worker import run_one_task


def write_manifest(config: CampaignConfig, tasks: list[dict[str, Any]]) -> None:
    config.output_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "campaign": config.to_json_dict(),
        "task_summary": task_summary(tasks),
        "task_count": len(tasks),
    }
    atomic_write_json(config.output_dir / "manifest.json", payload)
    atomic_write_json(config.output_dir / "task_preview.json", tasks[:100])


def dry_run(config: CampaignConfig) -> dict[str, Any]:
    tasks = build_tasks(config)
    write_manifest(config, tasks)
    atomic_write_json(config.output_dir / "tasks_full.json", tasks)
    return {
        "success": True,
        "dry_run": True,
        "output_dir": str(config.output_dir),
        "manifest_path": str(config.output_dir / "manifest.json"),
        "tasks_full_path": str(config.output_dir / "tasks_full.json"),
        "summary": task_summary(tasks),
    }


def pending_tasks(config: CampaignConfig, tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not config.resume:
        return tasks
    return [task for task in tasks if not is_run_completed(config.output_dir, task["run_id"])]


def execute_campaign(config: CampaignConfig) -> dict[str, Any]:
    configure_thread_environment(config.aer_threads_per_worker)
    config.output_dir.mkdir(parents=True, exist_ok=True)

    tasks = build_tasks(config)
    write_manifest(config, tasks)

    if config.dry_run:
        return dry_run(config)

    todo = pending_tasks(config, tasks)
    writer = CampaignWriter(config.output_dir)
    workers = config.workers
    max_in_flight = max(1, workers * config.max_in_flight_multiplier)
    flush_every = config.flush_every

    completed = 0
    failed = 0
    succeeded = 0
    completed_since_flush = 0
    task_iter = iter(todo)
    futures: dict[cf.Future, dict[str, Any]] = {}

    with cf.ProcessPoolExecutor(max_workers=workers) as pool:
        for _ in range(min(max_in_flight, len(todo))):
            task = next(task_iter, None)
            if task is None:
                break
            futures[pool.submit(run_one_task, task)] = task

        with tqdm(total=len(todo), desc="runs", unit="run") as progress:
            while futures:
                done, _ = cf.wait(futures, return_when=cf.FIRST_COMPLETED)
                for future in done:
                    task = futures.pop(future)
                    try:
                        result = future.result()
                    except BaseException as exc:  # defensive: worker already catches most failures
                        from .worker import make_error_result

                        result = make_error_result(task, exc)

                    writer.add_result(result)
                    completed += 1
                    completed_since_flush += 1
                    if result.get("status") == "success":
                        succeeded += 1
                    else:
                        failed += 1
                    progress.update(1)

                    next_task = next(task_iter, None)
                    if next_task is not None:
                        futures[pool.submit(run_one_task, next_task)] = next_task

                if completed_since_flush >= flush_every:
                    writer.flush()
                    completed_since_flush = 0

    writer.finalize()

    summary = {
        "success": failed == 0,
        "dry_run": False,
        "output_dir": str(config.output_dir),
        "manifest_path": str(config.output_dir / "manifest.json"),
        "total_tasks": len(tasks),
        "skipped_existing": len(tasks) - len(todo),
        "executed": completed,
        "succeeded": succeeded,
        "failed": failed,
        "tables_dir": str(config.output_dir / "tables"),
    }
    atomic_write_json(config.output_dir / "campaign_summary.json", summary)
    return summary


def print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))
