"""Campaign artifact and Parquet storage helpers."""

from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .json_utils import atomic_write_json, json_sanitize


def safe_partition_value(value: object) -> str:
    return str(value).replace("/", "_").replace(" ", "_")


def run_artifact_dir(output_dir: Path, task: dict[str, Any]) -> Path:
    return (
        output_dir
        / "artifacts"
        / "runs"
        / f"algorithm={safe_partition_value(task['algorithm'])}"
        / f"backend_name={safe_partition_value(task['backend_name'])}"
        / f"circuit_size={safe_partition_value(task['circuit_size'])}"
        / f"seed={safe_partition_value(task['user_seed'])}"
        / f"run_id={safe_partition_value(task['run_id'])}"
    )


def noise_model_dir(output_dir: Path, backend_name: str) -> Path:
    return output_dir / "artifacts" / "noise_models" / f"backend_name={safe_partition_value(backend_name)}"


def shot_outcomes_path(output_dir: Path, task: dict[str, Any]) -> Path:
    return (
        output_dir
        / "tables"
        / "shot_outcomes"
        / f"algorithm={safe_partition_value(task['algorithm'])}"
        / f"backend_name={safe_partition_value(task['backend_name'])}"
        / f"circuit_size={safe_partition_value(task['circuit_size'])}"
        / f"seed={safe_partition_value(task['user_seed'])}"
        / f"run_id={safe_partition_value(task['run_id'])}.parquet"
    )


def completed_marker_path(output_dir: Path, run_id: str) -> Path:
    return output_dir / "state" / "completed" / f"{run_id}.json"


def is_run_completed(output_dir: Path, run_id: str) -> bool:
    marker = completed_marker_path(output_dir, run_id)
    if not marker.exists():
        return False
    try:
        payload = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return payload.get("status") == "success"


def write_parquet_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except Exception as exc:  # pragma: no cover - dependency issue
        raise RuntimeError("pyarrow is required for Parquet output") from exc

    sanitized = [json_sanitize(row) for row in rows]
    table = pa.Table.from_pylist(sanitized)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp_path = Path(tmp.name)
        pq.write_table(table, tmp_path, compression="zstd")
        tmp_path.replace(path)
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink()


@dataclass
class CampaignWriter:
    output_dir: Path
    batch_index: int = 0
    runs: list[dict[str, Any]] = field(default_factory=list)
    circuit_metrics: list[dict[str, Any]] = field(default_factory=list)
    backend_metrics: list[dict[str, Any]] = field(default_factory=list)
    counts_long: list[dict[str, Any]] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.batch_index != 0:
            return

        existing_indices: list[int] = []
        for path in (self.output_dir / "tables").glob("*/part-*.parquet"):
            try:
                existing_indices.append(int(path.stem.removeprefix("part-")))
            except ValueError:
                continue
        self.batch_index = max(existing_indices, default=-1) + 1

    def add_result(self, result: dict[str, Any]) -> None:
        if result.get("run_row"):
            self.runs.append(result["run_row"])
        if result.get("circuit_metrics_row"):
            self.circuit_metrics.append(result["circuit_metrics_row"])
        if result.get("backend_metrics_row"):
            self.backend_metrics.append(result["backend_metrics_row"])
        self.counts_long.extend(result.get("counts_rows") or [])
        if result.get("error_row"):
            self.errors.append(result["error_row"])

        marker = result.get("completed_marker")
        if marker:
            atomic_write_json(Path(marker), {"run_id": result.get("run_id"), "status": result.get("status")})

    def flush(self) -> None:
        tables = {
            "runs": self.runs,
            "circuit_metrics": self.circuit_metrics,
            "backend_metrics": self.backend_metrics,
            "counts_long": self.counts_long,
            "errors": self.errors,
        }
        for name, rows in tables.items():
            if not rows:
                continue
            path = self.output_dir / "tables" / name / f"part-{self.batch_index:06d}.parquet"
            write_parquet_rows(path, rows)

        self.batch_index += 1
        self.runs.clear()
        self.circuit_metrics.clear()
        self.backend_metrics.clear()
        self.counts_long.clear()
        self.errors.clear()

    def finalize(self) -> None:
        self.flush()
