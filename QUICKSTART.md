# Quickstart

## 1. Create and activate an environment

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

## 2. Install the repo

```bash
python -m pip install -e ".[dev]"
```

## 3. Run tests

```bash
make test
```

## 4. Inspect defaults

```bash
make defaults
```

Defaults are:

- algorithms: `dj,qaoa,qft,randomcircuit,qnn,vqe_real_amp,bv,ae`
- sizes: `4-13`
- backends: `FakeFez,FakeTorino,FakeSherbrooke,FakeKyoto,FakeKyiv,FakeKawasaki,FakeAachen,FakeMarrakesh,aer_simulator`
- seeds: `0,1,2,3,4`
- shots: `100000`

## 5. Dry run

```bash
make dry-run \
  CAMPAIGN_ID=demo_dry \
  OUTPUT_DIR=campaigns/demo_dry \
  ALGORITHMS=dj,qft \
  SIZES=4-5 \
  BACKENDS=aer_simulator \
  SEEDS=0,1 \
  SHOTS=100
```

This writes:

```text
campaigns/demo_dry/manifest.json
campaigns/demo_dry/task_preview.json
campaigns/demo_dry/tasks_full.json
```

No Qiskit/MQT Bench simulation is run.

## 6. Execute a tiny campaign

```bash
make campaign \
  CAMPAIGN_ID=demo_run \
  OUTPUT_DIR=campaigns/demo_run \
  ALGORITHMS=dj \
  SIZES=4 \
  BACKENDS=aer_simulator \
  SEEDS=0 \
  SHOTS=100 \
  WORKERS=1
```

## 7. Query results

```python
import duckdb

con = duckdb.connect()
print(con.execute("""
SELECT *
FROM read_parquet('campaigns/demo_run/tables/runs/*.parquet')
""").df())

print(con.execute("""
SELECT bitstring, count, probability
FROM read_parquet('campaigns/demo_run/tables/counts_long/*.parquet')
ORDER BY probability DESC
""").df())
```

## 8. Run a restricted production-style campaign

```bash
export OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1

make campaign \
  CAMPAIGN_ID=restricted_prod \
  OUTPUT_DIR=campaigns/restricted_prod \
  ALGORITHMS=dj,qft,bv \
  SIZES=4-13 \
  BACKENDS=aer_simulator,FakeFez,FakeKyoto \
  SEEDS=0,1,2,3,4 \
  SHOTS=100000 \
  WORKERS=4 \
  AER_THREADS=1
```
