# qsimbenchplusplus: validated MQT Bench simulation dataset and campaign runner

This repository contains a **completed, independently audited 4–14-qubit quantum-circuit simulation campaign** and the Python tools used to generate additional MQT Bench experiments on Qiskit Aer. Use the dataset directly for reproducible distribution, noise, circuit-compilation, and performance analyses, or extend the design in **a new campaign**.

## Completed dataset: `mqt_4_14_cpu`

| Property | Recorded value |
|---|---|
| Status | **3,960 successful / 3,960 planned; 0 failed** |
| Algorithms | `dj`, `qaoa`, `qft`, `randomcircuit`, `qnn`, `vqe_real_amp`, `bv`, `ae` |
| Circuit sizes | **4–14 qubits**, inclusive (11 sizes) |
| Backends | `FakeFez`, `FakeTorino`, `FakeSherbrooke`, `FakeKyoto`, `FakeKyiv`, `FakeKawasaki`, `FakeAachen`, `FakeMarrakesh`, and ideal `aer_simulator` |
| Execution seed values | `0,1,2,3,4` (five executions per algorithm/size/backend) |
| Shots | **100,000 per run** (396 million simulated shots in total) |
| Transpiler optimization | Level `1` |
| Recorded results | **3,960 `result.json` files** and **7,888,958 nonzero outcome-count rows** |
| Tabular files | Four Parquet datasets: `runs`, `circuit_metrics`, `backend_metrics`, `counts_long` |
| Archive | **406 SHA-256-verified bundles**, **17,458 verified files** |
| Final archived snapshot | [`90920baa018f408725bc58b1570199b163b90a06`](https://github.com/GBisi/qsimbenchplusplus/commit/90920baa018f408725bc58b1570199b163b90a06) (2026-10-24) |

**Important:** The *runner defaults* are sizes **4–13** (3,600 runs for the default axes); the *published dataset* explicitly includes size **14** (3,960 runs). Use `--sizes 4-14` to reproduce the published grid, not the implicit defaults. These results are **simulations of IBM fake-backend noise models**, not executions on real IBM quantum processors.

The immutable data snapshot is in `campaign_archive/mqt_4_14_cpu/`; see `campaign_status/mqt_4_14_cpu.json` for final status and `campaign_summary.json` inside the restored data. The archive is committed to this repository, so no separate download service is required if you have repository access.

## Restore and verify the data

A normal Git checkout contains compressed archive chunks, **not** an unpacked `tables/` directory. From a clean checkout of `main`:

~~~bash
git clone git@github.com:GBisi/qsimbenchplusplus.git
cd qsimbenchplusplus

# Restore outside the Git working tree.
python3 scripts/decompress_campaign_archives.py \
  --archive-dir campaign_archive/mqt_4_14_cpu \
  --output-dir ../datasets/mqt_4_14_cpu
~~~

The restore tool checks SHA-256 for every compressed chunk and complete bundle, extracts in order, and verifies the final hashes of all 17,458 restored files. Success ends with:

~~~text
OK: 406 bundle(s), 17458 tracked file(s)
~~~

To check only archive integrity without extracting:

~~~bash
python3 scripts/decompress_campaign_archives.py \
  --archive-dir campaign_archive/mqt_4_14_cpu \
  --output-dir ../datasets/mqt_4_14_cpu \
  --verify-only
~~~

For a reproducible publication, pin the **archive commit** shown above, not a moving branch name. The worktree requires sufficient disk space for the restored data. Do **not** run a new campaign into the restored dataset directory.

## Restored layout and meaning of the data

~~~text
datasets/mqt_4_14_cpu/
  manifest.json                   # exact experiment grid and configuration
  launcher_metadata.json          # original CPU execution settings
  cpu_restart_metadata.json       # the five separately restarted CPU runs
  campaign_summary.json           # final success summary
  artifacts/
    runs/algorithm=.../backend_name=.../circuit_size=.../seed=.../run_id=.../
      result.json                 # authoritative per-run result and counts
      circuit_original.qasm       # or circuit_original.qpy
      circuit_transpiled.qasm     # or QPY fallback
    noise_models/backend_name=.../noise_model.json
  tables/
    runs/part-*.parquet
    circuit_metrics/part-*.parquet
    backend_metrics/part-*.parquet
    counts_long/part-*.parquet
  state/completed/<run_id>.json
~~~

**Join on `run_id`** between the four Parquet tables and `result.json` metadata. Each `runs` row supplies algorithm, circuit size, backend, user seed, transpiler and simulator seeds, shots, status, package versions, timestamps, and timing. `circuit_metrics` contains pre-/post-transpilation depth, size, two-qubit-gate counts and operation counts. `backend_metrics` contains backend properties and noise-model metadata. `counts_long` contains **one row per observed bitstring per run**, with `count` and `probability`; bitstrings absent from a distribution have zero observed frequency.

The archive was produced with `--no-store-shot-outcomes`. Therefore **chronological per-shot memory and `tables/shot_outcomes/` are not present** in this particular dataset; the aggregate counts are complete and sum to 100,000 for each successful run. New campaigns may enable per-shot storage, but disk usage increases sharply.

### What the five seeds do

The values `user_seed=0..4` are **execution seeds**, not five independently seeded MQT Bench circuit-generation instances. The runner deterministically derives distinct `transpiler_seed` and `simulator_seed` values for each run and passes them to Qiskit/Aer. In this campaign, `benchmark_seed_applied=false` for all 3,960 results: an input-generation seed was recorded but not applied by the MQT Bench adapter.

Consequently, seed replicates can vary in **transpilation** as well as simulation randomness. When interpreting variability, do not attribute all between-seed differences exclusively to measurement noise. Inspect saved `circuit_original.*` and `circuit_transpiled.*` artifacts when circuit identity matters. Use `package_versions_json` and saved noise models for reproducibility; rebuilding circuits or loading fake backends under newer dependencies need not reproduce identical snapshots.

### Validation and execution caveats

An independent final audit of the restored GitHub archive returned **zero errors**: all 406 bundles and 17,458 files passed integrity verification; all 3,960 results passed numerical/marker checks; each of the four Parquet tables covers exactly 3,960 distinct run IDs with no missing or duplicate IDs. A single remaining *textual* warning refers to four `randomcircuit` algorithm/size/seed groups (7/0, 7/3, 11/4, 14/2): the differences are algebraically equivalent forms of an OpenQASM custom-gate definition, not different logical circuits. All 495 amplitude-estimation QPY originals were separately checked for operator equivalence within each size.

The final five unusually costly simulations were completed with a **CPU-only restart at five workers, 16 threads/worker, `max_parallel_shots=16`**. The original 3,955 completed runs used **single-thread-per-worker CPU simulation and `max_parallel_shots=1`**. Their run IDs are `9001ca77f3012ffa`, `56ff8201ab3c991e`, `e0864c07ffea9cc9`, `e404759e9ada739b`, and `31d41590bb992925`. Their provenance is recorded in `cpu_restart_metadata.json`. Treat their **simulation timings as a separate execution configuration**; parallel shots can also change the realized seeded random-number stream. Statistical distribution consistency has not been established by an independent complete resimulation.

The audit supports **data integrity and internal consistency**, not a claim of bit-for-bit independent simulation reproducibility or hardware-level accuracy.

## Analyze the dataset with DuckDB

Install dependencies with the project instructions below, or use an environment with `duckdb` and `pyarrow`. Replace the path if you restored elsewhere.

The following example confirms the run count, compares median run durations, and calculates **total variation distance (TVD)** between ideal and noisy output distributions for QFT at eight qubits. The full outer join includes outcomes observed on only one backend (probability zero on the other).

~~~python
from pathlib import Path
import duckdb

root = Path("../datasets/mqt_4_14_cpu")
runs = str(root / "tables/runs/part-*.parquet")
counts = str(root / "tables/counts_long/part-*.parquet")
con = duckdb.connect()

print("Total runs, unique IDs:", con.execute(
    "SELECT count(*), count(DISTINCT run_id) FROM read_parquet(?)",
    [runs],
).fetchone())  # (3960, 3960)

print(con.execute("""
    SELECT algorithm, backend_name, circuit_size,
           count(*) AS run_count,
           median(simulation_time_sec) AS median_simulation_seconds
    FROM read_parquet(?)
    WHERE algorithm = 'qft'
    GROUP BY algorithm, backend_name, circuit_size
    ORDER BY circuit_size, backend_name
""", [runs]).df())

print(con.execute("""
    WITH ideal AS (
        SELECT circuit_size, user_seed, bitstring, probability
        FROM read_parquet(?)
        WHERE algorithm = 'qft'
          AND circuit_size = 8
          AND backend_name = 'aer_simulator'
    ), noisy AS (
        SELECT circuit_size, user_seed, bitstring, probability
        FROM read_parquet(?)
        WHERE algorithm = 'qft'
          AND circuit_size = 8
          AND backend_name = 'FakeFez'
    )
    SELECT coalesce(i.circuit_size, n.circuit_size) AS circuit_size,
           coalesce(i.user_seed, n.user_seed) AS user_seed,
           0.5 * sum(abs(coalesce(i.probability, 0)
                        - coalesce(n.probability, 0))) AS tvd
    FROM ideal i FULL OUTER JOIN noisy n
      USING (circuit_size, user_seed, bitstring)
    GROUP BY 1, 2
    ORDER BY 2
""", [counts, counts]).df())
~~~

For scientific analysis, compare backend distributions at the same algorithm, size, and user seed; then aggregate over the five seeds while acknowledging that each seed also affects transpilation. If studying **simulation performance**, exclude or stratify the five parallel-shot restart runs rather than mixing their timings with the original single-thread configuration. The `runs` table contains the recorded execution and timing metadata for those analyses.

## Extend the dataset: new sizes, algorithms, or backends

**Create a distinct campaign ID and output directory for every extension.** The published `mqt_4_14_cpu` archive is a frozen reference dataset. A new `run_id` depends on campaign ID, algorithm, size, backend, shots, user seed, and optimization level, so extension run IDs deliberately differ from the published ones. Keep a mapping of experimental conditions when comparing campaigns.

1. **Larger sizes:** pass `--sizes 15-16`, or explicit values such as `--sizes 4,8,12,16`. Confirm the MQT Bench algorithm supports the requested size and that each backend has sufficient qubits. Extrapolating runtime from qubit count alone is unsafe: 14-qubit noisy simulations ranged from minutes to many days.
2. **Additional algorithms:** pass comma-separated MQT Bench identifiers with `--algorithms`. The current adapter calls `mqt.bench.get_benchmark(algorithm, BenchmarkLevel.ALG, circuit_size)`. For custom circuits or other benchmark APIs, add an adapter in `src/mqt_campaign/worker.py` and test it; do not assume every algorithm accepts a generation seed.
3. **Additional backends:** pass `--backends aer_simulator,FakeFez,...`. A fake backend name must resolve through `src/mqt_campaign/backends.py`, have enough qubits, and support Qiskit Aer noise-model construction. `aer_simulator` is ideal/noiseless. Store the backend/version and noise snapshot for valid comparisons.
4. **Replicates and shots:** adjust `--seeds` and `--shots` explicitly. Changes to the generation/transpiler/simulator seed design are methodology changes, not interchangeable repeats of the reference dataset.

Start with a small **smoke test** before launching a potentially expensive noisy campaign:

~~~bash
mqt-campaign \
  --campaign-id pilot_qft_15 \
  --output-dir ../datasets/pilot_qft_15 \
  --algorithms qft --sizes 15 \
  --backends aer_simulator --seeds 0 \
  --shots 1000 --workers 1 --flush-every 1 \
  --no-store-shot-outcomes
~~~

Then build a separate extension grid, dry-run it, and execute **the exact same arguments**:

~~~bash
set -- \
  --campaign-id mqt_extension_15_16 \
  --output-dir ../datasets/mqt_extension_15_16 \
  --algorithms qft,bv \
  --sizes 15-16 \
  --backends aer_simulator,FakeFez \
  --seeds 0-4 \
  --shots 100000 \
  --optimization-level 1 \
  --workers 4 \
  --aer-threads-per-worker 1 \
  --flush-every 1 \
  --no-store-shot-outcomes

mqt-campaign "$@" --dry-run
mqt-campaign "$@"
~~~

The direct CLI permits different experiment grids; the guarded `scripts/run_dgx_campaign.sh` launcher uses a **fixed historical 4–14 grid** and must be adapted before using it for a new campaign. For its host preflight, low-priority CPU execution, archiving and publisher, consult [`DGX_CAMPAIGN.md`](DGX_CAMPAIGN.md).

**Durability caveat:** in the baseline code, a success marker can be written before the buffered Parquet batch is flushed. `--flush-every 1` minimizes exposure but does not make this ordering transactional. After extending or resuming, verify all Parquet run IDs against `state/completed/` and `result.json` before publishing. Use a fresh output directory; never rerun or repair against the immutable restored reference.

## Running the campaign software

## Install

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Runtime dependencies are defined in `pyproject.toml`:

- `mqt.bench`
- `qiskit`
- `qiskit-aer`
- `qiskit-ibm-runtime`
- `duckdb`
- `pyarrow`
- `pandas`
- `tqdm`

## Makefile interface

Print available targets:

```bash
make help
```

Print default campaign axes:

```bash
make defaults
```

Dry run using defaults:

```bash
make dry-run CAMPAIGN_ID=default_dry OUTPUT_DIR=campaigns/default_dry
```

Restrict algorithms, sizes, backends, and seeds:

```bash
make dry-run \
  CAMPAIGN_ID=restricted_dry \
  OUTPUT_DIR=campaigns/restricted_dry \
  ALGORITHMS=dj,qft \
  SIZES=4-6 \
  BACKENDS=aer_simulator,FakeFez \
  SEEDS=0,1 \
  SHOTS=1000
```

Run a tiny pilot:

```bash
make pilot
```

Run a custom campaign:

```bash
make campaign \
  CAMPAIGN_ID=my_campaign \
  OUTPUT_DIR=campaigns/my_campaign \
  ALGORITHMS=dj,qft \
  SIZES=4,8,13 \
  BACKENDS=aer_simulator,FakeKyoto \
  SEEDS=0,1,2 \
  SHOTS=100000 \
  WORKERS=4
```

## Direct CLI usage

Dry run:

```bash
mqt-campaign \
  --campaign-id dry \
  --output-dir campaigns/dry \
  --algorithms dj,qft \
  --sizes 4-6 \
  --backends aer_simulator,FakeFez \
  --seeds 0,1 \
  --shots 1000 \
  --dry-run
```

Execute:

```bash
mqt-campaign \
  --campaign-id run01 \
  --output-dir campaigns/run01 \
  --algorithms dj,qft \
  --sizes 4-6 \
  --backends aer_simulator,FakeFez \
  --seeds 0,1 \
  --shots 100000 \
  --workers 4
```

## Arguments

| Argument | Meaning | Default |
|---|---|---|
| `--algorithms` | Comma-separated algorithms | `dj,qaoa,qft,randomcircuit,qnn,vqe_real_amp,bv,ae` |
| `--sizes` | Comma-separated sizes and inclusive ranges | `4-13` |
| `--backends` | Comma-separated backends | fake backends plus `aer_simulator` |
| `--seeds` | Comma-separated seeds and inclusive ranges | `0,1,2,3,4` |
| `--shots` | Shots per run | `100000` |
| `--workers` | Number of process workers | `4` |
| `--aer-threads-per-worker` | Aer OpenMP threads per worker | `1` |
| `--dry-run` | Write manifest/task list only | disabled |
| `--no-store-shot-outcomes` | Disable per-shot Parquet output | disabled |
| `--no-resume` | Re-run completed run IDs | disabled |

## Parallelism model

The runner parallelizes at the run level with `ProcessPoolExecutor`.

Recommended starting point:

```bash
export OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
make campaign WORKERS=4 AER_THREADS=1
```

Avoid oversubscription. For example, `16` process workers times `16` Aer threads per worker creates `256` runnable compute threads.

## Tests

```bash
make test
```

The tests cover parsing, deterministic run IDs, task generation, and dry-run behavior. They intentionally avoid requiring Qiskit/MQT Bench execution for the dry-run path.


## Notes

- A new campaign defaults to 4–13 qubits; the completed 4–14 dataset used explicit `--sizes 4-14`.
- `aer_simulator` is ideal and noiseless; fake backends are noisy *snapshots*, not hardware runs.
- For new runs, per-shot outcomes are **enabled by default**; choose `--no-store-shot-outcomes` when only aggregate counts are needed.
- If storing per-shot outcomes in a new campaign, use the per-run `tables/shot_outcomes/` files. The reference dataset has none.
- Use [`DGX_CAMPAIGN.md`](DGX_CAMPAIGN.md) for the original shared-DGX workflow and archive publisher; use a separate campaign ID when extending the data.
