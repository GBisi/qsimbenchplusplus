"""Task grid construction."""

from __future__ import annotations

import random
from typing import Any

from .config import CampaignConfig
from .ids import derive_seed, make_run_id


def backend_type(backend_name: str) -> str:
    return "ideal_simulator" if backend_name.lower() == "aer_simulator" else "fake_noisy"


def build_tasks(config: CampaignConfig) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for algorithm in config.algorithms:
        for circuit_size in config.sizes:
            for backend_name in config.backends:
                for user_seed in config.seeds:
                    task: dict[str, Any] = {
                        "campaign_id": config.campaign_id,
                        "algorithm": algorithm,
                        "circuit_size": circuit_size,
                        "backend_name": backend_name,
                        "backend_type": backend_type(backend_name),
                        "shots": config.shots,
                        "user_seed": user_seed,
                        "optimization_level": config.optimization_level,
                        "output_dir": str(config.output_dir),
                        "store_shot_outcomes": config.store_shot_outcomes,
                        "aer_threads_per_worker": config.aer_threads_per_worker,
                    }
                    task["run_id"] = make_run_id(task)
                    task["benchmark_seed"] = derive_seed(user_seed, task["run_id"], "benchmark")
                    task["transpiler_seed"] = derive_seed(user_seed, task["run_id"], "transpiler")
                    task["simulator_seed"] = derive_seed(user_seed, task["run_id"], "simulator")
                    tasks.append(task)

    rng = random.Random(config.campaign_shuffle_seed)
    rng.shuffle(tasks)
    return tasks


def task_summary(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "total_tasks": len(tasks),
        "algorithms": sorted({t["algorithm"] for t in tasks}),
        "sizes": sorted({t["circuit_size"] for t in tasks}),
        "backends": sorted({t["backend_name"] for t in tasks}),
        "seeds": sorted({t["user_seed"] for t in tasks}),
        "first_task": tasks[0] if tasks else None,
    }
