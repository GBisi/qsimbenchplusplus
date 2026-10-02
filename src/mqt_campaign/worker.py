"""Single-run execution worker."""

from __future__ import annotations

import platform
import time
import traceback
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any

from .backends import (
    backend_metadata,
    get_backend_basis_gates,
    get_backend_coupling_map,
    get_backend_display_name,
    get_backend_num_qubits,
    load_fake_backend,
)
from .json_utils import atomic_write_json, json_sanitize
from .qasm import export_openqasm
from .storage import completed_marker_path, noise_model_dir, run_artifact_dir, shot_outcomes_path, write_parquet_rows


def package_version(*names: str) -> str | None:
    for name in names:
        try:
            return metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
    return None


def versions() -> dict[str, str | None]:
    return {
        "python": platform.python_version(),
        "mqt.bench": package_version("mqt.bench", "mqt-bench"),
        "qiskit": package_version("qiskit"),
        "qiskit-aer": package_version("qiskit-aer"),
        "qiskit-ibm-runtime": package_version("qiskit-ibm-runtime"),
    }


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def has_measurements(circuit: Any) -> bool:
    for instruction in circuit.data:
        operation = getattr(instruction, "operation", None)
        if operation is None and isinstance(instruction, tuple):
            operation = instruction[0]
        if getattr(operation, "name", None) == "measure":
            return True
    return False


def ensure_measurements(circuit: Any) -> tuple[Any, bool]:
    if circuit.num_clbits > 0 and has_measurements(circuit):
        return circuit.copy(), False
    measured = circuit.copy()
    measured.measure_all(inplace=True)
    return measured, True


def count_ops(circuit: Any) -> dict[str, int]:
    return {str(k): int(v) for k, v in circuit.count_ops().items()}


def two_qubit_op_count(circuit: Any) -> int:
    total = 0
    for instruction in circuit.data:
        qubits = getattr(instruction, "qubits", None)
        if qubits is None and isinstance(instruction, tuple):
            qubits = instruction[1]
        if qubits is not None and len(qubits) == 2:
            total += 1
    return total


def generate_benchmark_circuit(task: dict[str, Any]) -> tuple[Any, bool]:
    try:
        from mqt.bench import BenchmarkLevel, get_benchmark
    except Exception as exc:
        raise RuntimeError("Could not import MQT Bench. Install mqt.bench.") from exc

    # Current MQT Bench get_benchmark API does not consistently expose per-benchmark seeds.
    # We record benchmark_seed but mark it as not applied unless future adapters use it.
    circuit = get_benchmark(task["algorithm"], BenchmarkLevel.ALG, int(task["circuit_size"]))
    return circuit, False


def make_backend_and_simulator(task: dict[str, Any], circuit_qubits: int) -> tuple[Any, Any, dict[str, Any]]:
    try:
        from qiskit_aer import AerSimulator
    except Exception as exc:
        raise RuntimeError("Could not import qiskit-aer. Install qiskit-aer.") from exc

    aer_threads = int(task.get("aer_threads_per_worker", 1))
    backend_name = str(task["backend_name"])

    if backend_name.lower() == "aer_simulator":
        simulator = AerSimulator(method="automatic")
        simulator.set_options(
            max_parallel_threads=aer_threads,
            max_parallel_experiments=1,
            max_parallel_shots=1,
        )
        meta = {
            "backend_type": "ideal_simulator",
            "backend_name": "aer_simulator",
            "backend_display_name": "aer_simulator",
            "backend_num_qubits": None,
            "basis_gates": [],
            "coupling_map": None,
            "metadata": {"class": "qiskit_aer.AerSimulator", "ideal_noiseless": True},
            "noise_model_summary": {
                "noise_model_available": False,
                "noise_model_type": "ideal_noiseless",
                "basis_gates": [],
                "noise_instructions": [],
                "noise_qubits": [],
                "num_noise_errors": 0,
            },
        }
        return simulator, simulator, meta

    fake_backend = load_fake_backend(backend_name, min_qubits=circuit_qubits)
    backend_qubits = get_backend_num_qubits(fake_backend)
    if backend_qubits is not None and circuit_qubits > backend_qubits:
        raise RuntimeError(
            f"Circuit has {circuit_qubits} qubits but backend has {backend_qubits} qubits"
        )

    try:
        from qiskit_aer.noise import NoiseModel
    except Exception as exc:
        raise RuntimeError("Could not import qiskit_aer.noise.NoiseModel.") from exc

    noise_model = NoiseModel.from_backend(fake_backend)
    simulator = AerSimulator.from_backend(fake_backend)
    simulator.set_options(
        max_parallel_threads=aer_threads,
        max_parallel_experiments=1,
        max_parallel_shots=1,
    )

    try:
        noise_dict = noise_model.to_dict(serializable=True)
    except TypeError:
        noise_dict = noise_model.to_dict()

    meta = {
        "backend_type": "fake_noisy",
        "backend_name": backend_name,
        "backend_display_name": get_backend_display_name(fake_backend),
        "backend_num_qubits": backend_qubits,
        "basis_gates": get_backend_basis_gates(fake_backend),
        "coupling_map": get_backend_coupling_map(fake_backend),
        "metadata": backend_metadata(fake_backend),
        "noise_model_dict": noise_dict,
        "noise_model_summary": {
            "noise_model_available": True,
            "noise_model_type": "qiskit_aer.noise.NoiseModel",
            "basis_gates": list(getattr(noise_model, "basis_gates", []) or []),
            "noise_instructions": list(getattr(noise_model, "noise_instructions", []) or []),
            "noise_qubits": list(getattr(noise_model, "noise_qubits", []) or []),
            "num_noise_errors": len(noise_dict.get("errors", [])) if isinstance(noise_dict, dict) else None,
        },
    }
    return fake_backend, simulator, meta


def save_noise_model(output_dir: Path, task: dict[str, Any], backend_meta: dict[str, Any]) -> Path:
    path = noise_model_dir(output_dir, str(task["backend_name"])) / "noise_model.json"
    if path.exists():
        return path

    if backend_meta["backend_type"] == "ideal_simulator":
        payload = {
            "backend_name": "aer_simulator",
            "noise_model_available": False,
            "noise_model_type": "ideal_noiseless",
            "noise_model": None,
        }
    else:
        payload = backend_meta.get("noise_model_dict")

    atomic_write_json(path, payload)
    return path


def normalize_memory_bitstring(raw: str) -> str:
    return raw.replace(" ", "")


def should_store_shot_outcomes(task: dict[str, Any]) -> bool:
    return bool(task.get("store_shot_outcomes", True))


def write_shot_outcomes(output_dir: Path, task: dict[str, Any], memory: list[str]) -> Path | None:
    if not should_store_shot_outcomes(task):
        return None
    path = shot_outcomes_path(output_dir, task)
    rows: list[dict[str, Any]] = []
    for shot_index, raw in enumerate(memory):
        bitstring = normalize_memory_bitstring(str(raw))
        rows.append(
            {
                "run_id": task["run_id"],
                "campaign_id": task["campaign_id"],
                "algorithm": task["algorithm"],
                "circuit_size": task["circuit_size"],
                "backend_name": task["backend_name"],
                "backend_type": task["backend_type"],
                "user_seed": task["user_seed"],
                "shot_index": shot_index,
                "raw_memory": str(raw),
                "bitstring": bitstring,
                "bitstring_int": int(bitstring, 2) if bitstring else None,
            }
        )
    write_parquet_rows(path, rows)
    return path


def make_counts_rows(task: dict[str, Any], counts: dict[str, int]) -> list[dict[str, Any]]:
    total = sum(int(v) for v in counts.values())
    rows: list[dict[str, Any]] = []
    for bitstring, count in sorted(counts.items()):
        normalized = normalize_memory_bitstring(str(bitstring))
        rows.append(
            {
                "run_id": task["run_id"],
                "campaign_id": task["campaign_id"],
                "algorithm": task["algorithm"],
                "circuit_size": task["circuit_size"],
                "backend_name": task["backend_name"],
                "backend_type": task["backend_type"],
                "user_seed": task["user_seed"],
                "shots": task["shots"],
                "bitstring": normalized,
                "bitstring_int": int(normalized, 2) if normalized else None,
                "count": int(count),
                "probability": int(count) / total if total else 0.0,
            }
        )
    return rows


def execute_single_run(task: dict[str, Any]) -> dict[str, Any]:
    output_dir = Path(task["output_dir"])
    artifact_dir = run_artifact_dir(output_dir, task)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    started = utc_now()
    t0 = time.perf_counter()

    original_qasm_path = artifact_dir / "circuit_original.qasm"
    transpiled_qasm_path = artifact_dir / "circuit_transpiled.qasm"
    result_json_path = artifact_dir / "result.json"

    generation_t0 = time.perf_counter()
    generated_circuit, benchmark_seed_applied = generate_benchmark_circuit(task)
    circuit, auto_measurements_added = ensure_measurements(generated_circuit)
    generation_time_sec = time.perf_counter() - generation_t0

    backend, simulator, backend_meta = make_backend_and_simulator(task, circuit.num_qubits)
    noise_model_path = save_noise_model(output_dir, task, backend_meta)

    original_qasm = export_openqasm(circuit, original_qasm_path)

    try:
        from qiskit import transpile
    except Exception as exc:
        raise RuntimeError("Could not import qiskit.transpile") from exc

    transpile_t0 = time.perf_counter()
    transpiled = transpile(
        circuit,
        backend=backend,
        optimization_level=int(task["optimization_level"]),
        seed_transpiler=int(task["transpiler_seed"]),
    )
    transpile_time_sec = time.perf_counter() - transpile_t0
    transpiled_qasm = export_openqasm(transpiled, transpiled_qasm_path)

    simulation_t0 = time.perf_counter()
    store_shot_outcomes = should_store_shot_outcomes(task)
    job = simulator.run(
        transpiled,
        shots=int(task["shots"]),
        memory=store_shot_outcomes,
        seed_simulator=int(task["simulator_seed"]),
    )
    sim_result = job.result()
    counts = {str(k): int(v) for k, v in sim_result.get_counts(0).items()}
    memory = [str(x) for x in sim_result.get_memory(0)] if store_shot_outcomes else []
    simulation_time_sec = time.perf_counter() - simulation_t0

    shot_path = write_shot_outcomes(output_dir, task, memory)
    counts_rows = make_counts_rows(task, counts)

    finished = utc_now()
    duration = time.perf_counter() - t0
    run_row = {
        "run_id": task["run_id"],
        "campaign_id": task["campaign_id"],
        "algorithm": task["algorithm"],
        "circuit_size": task["circuit_size"],
        "backend_name": task["backend_name"],
        "backend_type": task["backend_type"],
        "backend_display_name": backend_meta["backend_display_name"],
        "shots": task["shots"],
        "user_seed": task["user_seed"],
        "benchmark_seed": task["benchmark_seed"],
        "benchmark_seed_applied": benchmark_seed_applied,
        "transpiler_seed": task["transpiler_seed"],
        "simulator_seed": task["simulator_seed"],
        "optimization_level": task["optimization_level"],
        "status": "success",
        "started_at": started,
        "finished_at": finished,
        "duration_sec": duration,
        "generation_time_sec": generation_time_sec,
        "transpile_time_sec": transpile_time_sec,
        "simulation_time_sec": simulation_time_sec,
        "python_version": platform.python_version(),
        "package_versions_json": versions(),
        "original_qasm_path": str(original_qasm["path"]),
        "transpiled_qasm_path": str(transpiled_qasm["path"]),
        "noise_model_path": str(noise_model_path),
        "result_json_path": str(result_json_path),
        "shot_outcomes_path": str(shot_path) if shot_path else None,
        "error_message": None,
    }

    circuit_metrics_row = {
        "run_id": task["run_id"],
        "campaign_id": task["campaign_id"],
        "algorithm": task["algorithm"],
        "circuit_size": task["circuit_size"],
        "backend_name": task["backend_name"],
        "backend_type": task["backend_type"],
        "user_seed": task["user_seed"],
        "num_qubits": int(circuit.num_qubits),
        "num_clbits": int(circuit.num_clbits),
        "generated_circuit_had_measurements": has_measurements(generated_circuit),
        "auto_measurements_added": auto_measurements_added,
        "depth_before": int(circuit.depth() or 0),
        "depth_after": int(transpiled.depth() or 0),
        "size_before": int(circuit.size()),
        "size_after": int(transpiled.size()),
        "ops_before_json": count_ops(circuit),
        "ops_after_json": count_ops(transpiled),
        "two_qubit_ops_before": two_qubit_op_count(circuit),
        "two_qubit_ops_after": two_qubit_op_count(transpiled),
        "openqasm_original_version": original_qasm["version"],
        "openqasm_transpiled_version": transpiled_qasm["version"],\n        "openqasm_original_fallback_reason": original_qasm["fallback_reason"],\n        "openqasm_transpiled_fallback_reason": transpiled_qasm["fallback_reason"],
    }

    backend_metrics_row = {
        "run_id": task["run_id"],
        "campaign_id": task["campaign_id"],
        "backend_name": task["backend_name"],
        "backend_type": task["backend_type"],
        "backend_display_name": backend_meta["backend_display_name"],
        "backend_num_qubits": backend_meta["backend_num_qubits"],
        "basis_gates_json": backend_meta["basis_gates"],
        "coupling_map_json": backend_meta["coupling_map"],
        "metadata_json": backend_meta["metadata"],
        "noise_model_path": str(noise_model_path),
        "noise_model_summary_json": backend_meta["noise_model_summary"],
    }

    normalized_distribution = {row["bitstring"]: row["probability"] for row in counts_rows}
    result_json = {
        "success": True,
        "metadata": run_row,
        "circuit": circuit_metrics_row,
        "backend": backend_metrics_row,
        "execution": {
            "raw_counts": counts,
            "normalized_distribution": normalized_distribution,
            "shot_outcomes_path": str(shot_path) if shot_path else None,
            "shot_outcomes_available": shot_path is not None,
            "success": True,
            "error_message": None,
        },
    }
    atomic_write_json(result_json_path, result_json)

    return {
        "run_id": task["run_id"],
        "status": "success",
        "run_row": run_row,
        "circuit_metrics_row": circuit_metrics_row,
        "backend_metrics_row": backend_metrics_row,
        "counts_rows": counts_rows,
        "error_row": None,
        "completed_marker": str(completed_marker_path(output_dir, task["run_id"])),
    }


def make_error_result(task: dict[str, Any], exc: BaseException) -> dict[str, Any]:
    output_dir = Path(task["output_dir"])
    artifact_dir = run_artifact_dir(output_dir, task)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    traceback_path = artifact_dir / "traceback.txt"
    traceback_path.write_text(traceback.format_exc(), encoding="utf-8")

    result_json_path = artifact_dir / "result.json"
    message = str(exc)
    error_row = {
        "run_id": task.get("run_id"),
        "campaign_id": task.get("campaign_id"),
        "algorithm": task.get("algorithm"),
        "circuit_size": task.get("circuit_size"),
        "backend_name": task.get("backend_name"),
        "backend_type": task.get("backend_type"),
        "user_seed": task.get("user_seed"),
        "shots": task.get("shots"),
        "status": "failed",
        "error_message": message,
        "traceback_path": str(traceback_path),
        "created_at": utc_now(),
    }
    run_row = {
        **{k: task.get(k) for k in [
            "run_id",
            "campaign_id",
            "algorithm",
            "circuit_size",
            "backend_name",
            "backend_type",
            "shots",
            "user_seed",
            "benchmark_seed",
            "transpiler_seed",
            "simulator_seed",
            "optimization_level",
        ]},
        "status": "failed",
        "started_at": None,
        "finished_at": utc_now(),
        "duration_sec": None,
        "result_json_path": str(result_json_path),
        "error_message": message,
    }
    atomic_write_json(
        result_json_path,
        {
            "success": False,
            "metadata": run_row,
            "execution": {
                "raw_counts": {},
                "normalized_distribution": {},
                "success": False,
                "error_message": message,
            },
            "error": error_row,
        },
    )
    return {
        "run_id": task.get("run_id"),
        "status": "failed",
        "run_row": run_row,
        "circuit_metrics_row": None,
        "backend_metrics_row": None,
        "counts_rows": [],
        "error_row": error_row,
        "completed_marker": str(completed_marker_path(output_dir, str(task.get("run_id")))),
    }


def run_one_task(task: dict[str, Any]) -> dict[str, Any]:
    try:
        return execute_single_run(task)
    except BaseException as exc:  # intentionally broad: failures are data
        return make_error_result(task, exc)
