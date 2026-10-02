# DGX CPU campaign: 4-14 qubits

This branch adds a guarded launcher for the full 4-14 qubit MQT Bench campaign on a shared DGX host.

The launcher:

- forces CPU-only execution with `CUDA_VISIBLE_DEVICES=""`
- defaults to 4 worker processes and 1 Aer thread per worker
- disables nested Qiskit process parallelism
- uses `nice` and `ionice` when available
- refuses to start if the output filesystem has less than 100 GiB free
- uses `--no-store-shot-outcomes`, with the runner patched so Aer no longer collects per-shot memory in that mode
- performs tests, a dry-run, 14-qubit ideal/noisy smoke tests, and a representative pilot before production
- resumes already completed production run IDs
- pushes compact progress commits to a dedicated branch

The production grid is 8 algorithms x 11 sizes x 9 backends x 5 seeds = 3,960 runs, at 100,000 shots per run.

## One-time setup

Use a filesystem with substantial free space:

```bash
export QSIM_OUTPUT_ROOT=/path/to/large/filesystem/$USER/qsimbenchplusplus
```

The Git checkout must have working `origin` credentials and Git identity configured:

```bash
git config user.name "Your Name"
git config user.email "you@example.com"
```

Install `uv` if needed.

## Run

For a long SSH session, use `tmux`:

```bash
tmux new -s qsimbench
cd /path/to/qsimbenchplusplus
./scripts/run_dgx_campaign.sh
```

The preflight is stamped by source commit, so restarting the same revision does not repeat successful validation.

## Resource controls

Defaults:

```text
QSIM_WORKERS=4
QSIM_AER_THREADS=1
QSIM_STATUS_INTERVAL=900
QSIM_MIN_FREE_GIB=100
QSIM_NICE_LEVEL=10
QSIM_FLUSH_EVERY=10
QSIM_CAMPAIGN_ID=mqt_4_14_cpu
```

For a shared machine, start with 4 workers. Increase to 8 only after the pilot shows enough headroom and doing so is acceptable to the other users:

```bash
export QSIM_WORKERS=8
```

Do not increase both workers and Aer threads casually.

The launcher sets:

```text
CUDA_VISIBLE_DEVICES=""
OMP_NUM_THREADS=<Aer threads>
MKL_NUM_THREADS=<Aer threads>
OPENBLAS_NUM_THREADS=<Aer threads>
NUMEXPR_NUM_THREADS=<Aer threads>
QISKIT_PARALLEL=FALSE
QISKIT_NUM_PROCS=1
PYTHONHASHSEED=0
```

## Preflight sequence

Before production it runs:

1. the test suite
2. a dry-run of the complete 4-14 grid
3. a 14-qubit ideal-simulator smoke test across all algorithms
4. a 14-qubit noisy FakeFez smoke test across all algorithms
5. a representative 4,8,12,14 pilot across all nine backends
6. the full resumable production campaign

## GitHub progress commits

While production runs, `scripts/push_campaign_status.py` polls the completion markers and writes only:

```text
campaign_status/<campaign-id>.json
campaign_status/<campaign-id>.md
```

to:

```text
campaign-progress/<campaign-id>
```

A commit is made only when progress changes. Example:

```text
campaign progress: mqt_4_14_cpu 1040/3960 (26.3%), 1038 ok, 2 failed
```

Raw QASM, Parquet, count tables, and other large artifacts are not pushed.

If a push fails temporarily, the campaign continues and the publisher retries later.

## Resume

Re-run the same launcher with the same `QSIM_OUTPUT_ROOT` and `QSIM_CAMPAIGN_ID`. The runner's existing resume logic skips successful run IDs.

## Outputs

```text
$QSIM_OUTPUT_ROOT/_logs/
$QSIM_OUTPUT_ROOT/_preflight/<source-sha>/
$QSIM_OUTPUT_ROOT/<campaign-id>/
```

The final summary is:

```text
$QSIM_OUTPUT_ROOT/<campaign-id>/campaign_summary.json
```
