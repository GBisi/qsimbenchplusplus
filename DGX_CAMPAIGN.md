# DGX CPU campaign: 4-14 qubits

This branch adds a guarded launcher for the full 4-14 qubit MQT Bench campaign on a shared DGX host.

The launcher:

- forces CPU-only execution with `CUDA_VISIBLE_DEVICES=""`
- defaults to 8 worker processes and 1 Aer thread per worker
- disables nested Qiskit process parallelism
- uses `nice` and `ionice` when available
- refuses to start if the output filesystem has less than 100 GiB free
- uses `--no-store-shot-outcomes`, with the runner patched so Aer no longer collects per-shot memory in that mode
- performs tests, a dry-run, 14-qubit ideal/noisy smoke tests, and a representative pilot before production
- resumes already completed production run IDs
- pushes progress plus incremental compressed campaign-data archives to a dedicated branch\n- uses XZ/LZMA2 preset 9 + EXTREME and splits archives below GitHub's per-file limit\n- includes SHA-256 checksums and a verified restore tool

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
QSIM_WORKERS=8
QSIM_AER_THREADS=1
QSIM_STATUS_INTERVAL=900
QSIM_MIN_FREE_GIB=100
QSIM_NICE_LEVEL=10
QSIM_FLUSH_EVERY=10
QSIM_ARCHIVE_CHUNK_MIB=45
QSIM_ARCHIVE_XZ_PRESET=9
QSIM_CAMPAIGN_ID=mqt_4_14_cpu
```

The default is 8 single-threaded workers. If the host becomes busy, reduce it immediately:

```bash
export QSIM_WORKERS=4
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

## GitHub progress and compressed campaign archive

While production runs, `scripts/push_campaign_status.py` writes status plus immutable incremental archives to:

```text
campaign-progress/<campaign-id>
```

The branch contains:

```text
campaign_status/<campaign-id>.json
campaign_status/<campaign-id>.md
campaign_archive/<campaign-id>/index.json
campaign_archive/<campaign-id>/bundles/bundle-XXXXXX.tar.xz.part-XXXX
```

Only files that are new or changed since the previous successful archive index are compressed again. Existing bundles are immutable, so Git history does not repeatedly store a full campaign snapshot.

Compression uses Python's built-in XZ/LZMA2 support at preset 9 with EXTREME mode. Compression is single-threaded and the launcher runs the publisher under `nice`/`ionice`. Chunks default to 45 MiB, below GitHub's 50 MiB warning threshold and 100 MiB hard per-file limit.

Each source file, archive bundle, and chunk is SHA-256 protected. Commit messages continue to record campaign progress and also report newly archived data.

If a push fails temporarily, the campaign continues and the publisher retries later.

### Restore from GitHub

Check out or fetch the progress branch, then run:

```bash
git fetch origin campaign-progress/mqt_4_14_cpu
git worktree add /tmp/qsim-progress origin/campaign-progress/mqt_4_14_cpu

python3 scripts/decompress_campaign_archives.py \
  --archive-dir /tmp/qsim-progress/campaign_archive/mqt_4_14_cpu \
  --output-dir /raid/g.bisicchia/restored-mqt_4_14_cpu
```

The restore tool verifies every chunk SHA-256, verifies the reassembled compressed bundle SHA-256, extracts bundles in sequence, rejects unsafe archive paths and links, then verifies SHA-256 for every restored file.

To verify the compressed archive without extracting it:

```bash
python3 scripts/decompress_campaign_archives.py \
  --archive-dir /tmp/qsim-progress/campaign_archive/mqt_4_14_cpu \
  --output-dir /raid/g.bisicchia/restored-mqt_4_14_cpu \
  --verify-only
```

Note that GitHub repositories are not ideal bulk-data stores. Splitting avoids the per-file upload limit, but the total repository history can still become large.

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
