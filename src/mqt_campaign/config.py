"""Configuration and argument parsing helpers."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .defaults import (
    DEFAULT_ALGORITHMS,
    DEFAULT_BACKENDS,
    DEFAULT_OPTIMIZATION_LEVEL,
    DEFAULT_SEEDS,
    DEFAULT_SHOTS,
    DEFAULT_SIZES,
)


class ConfigError(ValueError):
    """Invalid campaign configuration."""


def parse_csv(value: str | None, default: list[str]) -> list[str]:
    if value is None or value.strip() == "":
        return list(default)
    return [item.strip() for item in value.split(",") if item.strip()]


def parse_int_list(value: str | None, default: list[int]) -> list[int]:
    """Parse comma-separated integers and inclusive ranges.

    Examples:
        "4-7" -> [4, 5, 6, 7]
        "4,6,8-10" -> [4, 6, 8, 9, 10]
    """
    if value is None or value.strip() == "":
        return list(default)

    out: list[int] = []
    for part in value.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            left, right = token.split("-", 1)
            start = int(left.strip())
            end = int(right.strip())
            if end < start:
                raise ConfigError(f"Invalid descending range: {token}")
            out.extend(range(start, end + 1))
        else:
            out.append(int(token))

    # Preserve order, drop duplicates.
    seen: set[int] = set()
    unique: list[int] = []
    for item in out:
        if item not in seen:
            unique.append(item)
            seen.add(item)
    return unique


@dataclass(frozen=True)
class CampaignConfig:
    campaign_id: str
    output_dir: Path
    algorithms: list[str]
    sizes: list[int]
    backends: list[str]
    seeds: list[int]
    shots: int = DEFAULT_SHOTS
    optimization_level: int = DEFAULT_OPTIMIZATION_LEVEL
    workers: int = 4
    aer_threads_per_worker: int = 1
    max_in_flight_multiplier: int = 4
    flush_every: int = 50
    store_shot_outcomes: bool = True
    dry_run: bool = False
    campaign_shuffle_seed: int = 0
    resume: bool = True
    debug: bool = False

    def validate(self) -> None:
        if not self.campaign_id:
            raise ConfigError("campaign_id must not be empty")
        if not self.algorithms:
            raise ConfigError("At least one algorithm is required")
        if not self.sizes:
            raise ConfigError("At least one circuit size is required")
        if not self.backends:
            raise ConfigError("At least one backend is required")
        if not self.seeds:
            raise ConfigError("At least one seed is required")
        if self.shots <= 0:
            raise ConfigError("shots must be positive")
        if not 0 <= self.optimization_level <= 3:
            raise ConfigError("optimization_level must be one of 0, 1, 2, 3")
        if self.workers <= 0:
            raise ConfigError("workers must be positive")
        if self.aer_threads_per_worker <= 0:
            raise ConfigError("aer_threads_per_worker must be positive")
        if self.max_in_flight_multiplier <= 0:
            raise ConfigError("max_in_flight_multiplier must be positive")
        if self.flush_every <= 0:
            raise ConfigError("flush_every must be positive")
        for size in self.sizes:
            if size <= 0:
                raise ConfigError("all sizes must be positive")
        for seed in self.seeds:
            if seed < 0:
                raise ConfigError("all seeds must be non-negative")

    @property
    def total_runs(self) -> int:
        return len(self.algorithms) * len(self.sizes) * len(self.backends) * len(self.seeds)

    def to_json_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["output_dir"] = str(self.output_dir)
        data["total_runs"] = self.total_runs
        return data


def make_config(
    *,
    campaign_id: str,
    output_dir: str | Path,
    algorithms: str | None = None,
    sizes: str | None = None,
    backends: str | None = None,
    seeds: str | None = None,
    shots: int = DEFAULT_SHOTS,
    optimization_level: int = DEFAULT_OPTIMIZATION_LEVEL,
    workers: int = 4,
    aer_threads_per_worker: int = 1,
    max_in_flight_multiplier: int = 4,
    flush_every: int = 50,
    store_shot_outcomes: bool = True,
    dry_run: bool = False,
    campaign_shuffle_seed: int = 0,
    resume: bool = True,
    debug: bool = False,
) -> CampaignConfig:
    config = CampaignConfig(
        campaign_id=campaign_id,
        output_dir=Path(output_dir),
        algorithms=parse_csv(algorithms, DEFAULT_ALGORITHMS),
        sizes=parse_int_list(sizes, DEFAULT_SIZES),
        backends=parse_csv(backends, DEFAULT_BACKENDS),
        seeds=parse_int_list(seeds, DEFAULT_SEEDS),
        shots=shots,
        optimization_level=optimization_level,
        workers=workers,
        aer_threads_per_worker=aer_threads_per_worker,
        max_in_flight_multiplier=max_in_flight_multiplier,
        flush_every=flush_every,
        store_shot_outcomes=store_shot_outcomes,
        dry_run=dry_run,
        campaign_shuffle_seed=campaign_shuffle_seed,
        resume=resume,
        debug=debug,
    )
    config.validate()
    return config
