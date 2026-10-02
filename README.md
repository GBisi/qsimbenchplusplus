# MQT Campaign Runner

A Python campaign runner for generating **MQT Bench** circuits, transpiling them for Qiskit fake backends or an ideal Aer simulator, executing them with many shots, and saving both aggregate and per-shot results in a queryable layout.

The default campaign axes are:

- algorithms: `dj`, `qaoa`, `qft`, `randomcircuit`, `qnn`, `vqe_real_amp`, `bv`, `ae`
- sizes: `4-13`
- backends: `FakeFez`, `FakeTorino`, `FakeSherbrooke`, `FakeKyoto`, `FakeKyiv`, `FakeKawasaki`, `FakeAachen`, `FakeMarrakesh`, `aer_simulator`
- seeds: `0,1,2,3,4`
- shots per run: `100000`

This gives `8 x 10 x 9 x 5 = 3600` runs by default.

## Storage model

The runner stores durable artifacts and analytics tables separately:

```text
campaigns/<campaign_id>/
  manifest.json
  task_preview.json
  campaign_summary.json

  artifacts/
    runs/
      algorithm=.../backend_name=.../circuit_size=.../seed=.../run_id=.../
        circuit_original.qasm
        circuit_transpiled.qasm
        result.json
        traceback.txt          # only on failure

    noise_models/
      backend_name=.../
        noise_model.json

  tables/
    runs/part-000000.parquet
    circuit_metrics/part-000000.parquet
    backend_metrics/part-000000.parquet
    counts_long/part-000000.parquet
    errors/part-000000.parquet
    shot_outcomes/
      algorithm=.../backend_name=.../circuit_size=.../seed=.../run_id=....parquet

  state/
    completed/<run_id>.json
```

Large per-shot outcomes are written as one Parquet file per run. Compact metadata, circuit metrics, backend metrics, counts, and errors are written in parent-process batches.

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

## Seed model

Each task has a user seed and three deterministic derived seeds:

- `benchmark_seed`
- `transpiler_seed`
- `simulator_seed`

The campaign seed always controls transpilation and simulation. Benchmark generation seeds are recorded, but not all MQT Bench algorithms expose a seedable generation API. The row field `benchmark_seed_applied` records whether the seed was actually applied by the benchmark adapter.

## Querying with DuckDB

Aggregate counts:

```python
import duckdb

campaign = "campaigns/run01"
con = duckdb.connect()

con.execute(f"""
SELECT
  algorithm,
  circuit_size,
  backend_name,
  user_seed,
  bitstring,
  probability
FROM read_parquet('{campaign}/tables/counts_long/*.parquet')
WHERE algorithm = 'qft'
ORDER BY circuit_size, backend_name, user_seed, probability DESC
LIMIT 20
""").df()
```

Read per-shot outcomes for one run:

```python
import duckdb

campaign = "campaigns/run01"
run_id = "replace_with_run_id"

con = duckdb.connect()
con.execute(f"""
SELECT shot_index, raw_memory, bitstring, bitstring_int
FROM read_parquet('{campaign}/tables/shot_outcomes/**/*.parquet')
WHERE run_id = '{run_id}'
ORDER BY shot_index
""").df()
```

Compare ideal Aer and a fake backend:

```sql
WITH dist AS (
  SELECT algorithm, circuit_size, backend_name, user_seed, bitstring, probability
  FROM read_parquet('campaigns/run01/tables/counts_long/*.parquet')
  WHERE algorithm = 'qft' AND circuit_size = 8
)
SELECT
  noisy.backend_name,
  noisy.user_seed,
  noisy.bitstring,
  noisy.probability AS noisy_probability,
  ideal.probability AS ideal_probability,
  noisy.probability - ideal.probability AS delta
FROM dist noisy
JOIN dist ideal
  ON noisy.algorithm = ideal.algorithm
 AND noisy.circuit_size = ideal.circuit_size
 AND noisy.user_seed = ideal.user_seed
 AND noisy.bitstring = ideal.bitstring
WHERE noisy.backend_name != 'aer_simulator'
  AND ideal.backend_name = 'aer_simulator';
```

## Shared DGX CPU campaign (4-14 qubits)

For the guarded CPU-only 4-14 qubit launcher, preflight sequence, resource controls, resumable production run, and periodic GitHub progress commits, see [DGX_CAMPAIGN.md](DGX_CAMPAIGN.md).

## Tests

```bash
make test
```

The tests cover parsing, deterministic run IDs, task generation, and dry-run behavior. They intentionally avoid requiring Qiskit/MQT Bench execution for the dry-run path.

## Notes

- `aer_simulator` is treated as an ideal noiseless simulator.
- Fake backends are treated as noisy backend snapshots where `NoiseModel.from_backend(...)` is available.
- Per-shot outcomes are enabled by default. Disable them with `--no-store-shot-outcomes` if storage volume becomes an issue.
