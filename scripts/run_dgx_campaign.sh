#!/usr/bin/env bash
set -Eeuo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || true)"
[[ -n "$REPO_ROOT" ]] || { echo "Run from inside the repository." >&2; exit 2; }
cd "$REPO_ROOT"

CAMPAIGN_ID="${QSIM_CAMPAIGN_ID:-mqt_4_14_cpu}"
WORKERS="${QSIM_WORKERS:-8}"
AER_THREADS="${QSIM_AER_THREADS:-1}"
STATUS_INTERVAL="${QSIM_STATUS_INTERVAL:-900}"
MIN_FREE_GIB="${QSIM_MIN_FREE_GIB:-100}"
NICE_LEVEL="${QSIM_NICE_LEVEL:-10}"
FLUSH_EVERY="${QSIM_FLUSH_EVERY:-10}"
ARCHIVE_CHUNK_MIB="${QSIM_ARCHIVE_CHUNK_MIB:-45}"
ARCHIVE_XZ_PRESET="${QSIM_ARCHIVE_XZ_PRESET:-9}"

ALGORITHMS="dj,qaoa,qft,randomcircuit,qnn,vqe_real_amp,bv,ae"
SIZES="4-14"
BACKENDS="FakeFez,FakeTorino,FakeSherbrooke,FakeKyoto,FakeKyiv,FakeKawasaki,FakeAachen,FakeMarrakesh,aer_simulator"
SEEDS="0,1,2,3,4"
SHOTS=100000

if [[ -z "${QSIM_OUTPUT_ROOT:-}" ]]; then
  if [[ -n "${SCRATCH:-}" && -d "$SCRATCH" && -w "$SCRATCH" ]]; then
    QSIM_OUTPUT_ROOT="$SCRATCH/qsimbenchplusplus"
  elif [[ -d "/scratch/$USER" && -w "/scratch/$USER" ]]; then
    QSIM_OUTPUT_ROOT="/scratch/$USER/qsimbenchplusplus"
  else
    echo "Set QSIM_OUTPUT_ROOT to a filesystem with enough free space." >&2
    df -h >&2 || true
    exit 2
  fi
fi

for v in "$WORKERS" "$AER_THREADS" "$STATUS_INTERVAL" "$MIN_FREE_GIB" "$FLUSH_EVERY" "$ARCHIVE_CHUNK_MIB"; do
  [[ "$v" =~ ^[1-9][0-9]*$ ]] || { echo "Resource settings must be positive integers." >&2; exit 2; }
done
[[ "$ARCHIVE_XZ_PRESET" =~ ^[0-9]$ ]] || {
  echo "QSIM_ARCHIVE_XZ_PRESET must be an integer from 0 through 9." >&2
  exit 2
}

command -v uv >/dev/null || { echo "uv is required." >&2; exit 2; }
git config user.name >/dev/null || { echo "Configure git user.name first." >&2; exit 2; }
git config user.email >/dev/null || { echo "Configure git user.email first." >&2; exit 2; }

mkdir -p "$QSIM_OUTPUT_ROOT"
OUTPUT_ROOT="$(cd "$QSIM_OUTPUT_ROOT" && pwd -P)"
OUTPUT_DIR="$OUTPUT_ROOT/$CAMPAIGN_ID"
LOG_DIR="$OUTPUT_ROOT/_logs"
SOURCE_SHA="$(git rev-parse HEAD)"
SOURCE_BRANCH="$(git rev-parse --abbrev-ref HEAD)"
PREFLIGHT_DIR="$OUTPUT_ROOT/_preflight/$SOURCE_SHA"
PREFLIGHT_STAMP="$PREFLIGHT_DIR/PREFLIGHT_OK"
mkdir -p "$OUTPUT_DIR" "$LOG_DIR" "$PREFLIGHT_DIR"

FREE_KB="$(df -Pk "$OUTPUT_ROOT" | awk 'NR==2 {print $4}')"
(( FREE_KB >= MIN_FREE_GIB * 1024 * 1024 )) || {
  echo "Refusing to start: less than ${MIN_FREE_GIB} GiB free on $OUTPUT_ROOT." >&2
  exit 2
}

export CUDA_VISIBLE_DEVICES=""
export OMP_NUM_THREADS="$AER_THREADS"
export MKL_NUM_THREADS="$AER_THREADS"
export OPENBLAS_NUM_THREADS="$AER_THREADS"
export NUMEXPR_NUM_THREADS="$AER_THREADS"
export QISKIT_PARALLEL=FALSE
export QISKIT_NUM_PROCS=1
export PYTHONHASHSEED=0
export MALLOC_ARENA_MAX="${MALLOC_ARENA_MAX:-2}"

lowprio() {
  if command -v ionice >/dev/null 2>&1; then
    nice -n "$NICE_LEVEL" ionice -c 2 -n 7 "$@"
  else
    nice -n "$NICE_LEVEL" "$@"
  fi
}

campaign() {
  local id="$1" out="$2" alg="$3" sizes="$4" backends="$5" seeds="$6" shots="$7" workers="$8"
  shift 8
  lowprio uv run --frozen python -m mqt_campaign.cli \
    --campaign-id "$id" --output-dir "$out" \
    --algorithms "$alg" --sizes "$sizes" --backends "$backends" --seeds "$seeds" \
    --shots "$shots" --workers "$workers" --aer-threads-per-worker "$AER_THREADS" \
    --optimization-level 1 --flush-every "$FLUSH_EVERY" --campaign-shuffle-seed 0 \
    --no-store-shot-outcomes "$@"
}

echo "Source: $SOURCE_BRANCH @ $SOURCE_SHA"
echo "Output: $OUTPUT_DIR"
echo "CPU concurrency: $WORKERS workers x $AER_THREADS Aer thread(s)"
echo "CUDA visibility: disabled"
echo "Archive: XZ preset $ARCHIVE_XZ_PRESET + EXTREME, chunks ${ARCHIVE_CHUNK_MIB} MiB"

uv sync --frozen --extra dev

if [[ ! -f "$PREFLIGHT_STAMP" ]]; then
  uv run --frozen --extra dev python -m pytest -q
  campaign preflight_dry "$PREFLIGHT_DIR/dry" "$ALGORITHMS" "$SIZES" "$BACKENDS" "$SEEDS" 1000 1 --dry-run
  campaign smoke_14_ideal "$PREFLIGHT_DIR/ideal" "$ALGORITHMS" 14 aer_simulator 0 1000 2 --flush-every 1
  campaign smoke_14_noisy "$PREFLIGHT_DIR/noisy" "$ALGORITHMS" 14 FakeFez 0 1000 2 --flush-every 1
  campaign pilot "$PREFLIGHT_DIR/pilot" "$ALGORITHMS" 4,8,12,14 "$BACKENDS" 0 1000 "$WORKERS"
  printf 'source_sha=%s\ncompleted_utc=%s\n' "$SOURCE_SHA" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$PREFLIGHT_STAMP"
else
  echo "Preflight already passed for $SOURCE_SHA"
fi

cat > "$OUTPUT_DIR/launcher_metadata.json" <<EOF
{
  "campaign_id": "$CAMPAIGN_ID",
  "source_sha": "$SOURCE_SHA",
  "source_branch": "$SOURCE_BRANCH",
  "workers": $WORKERS,
  "aer_threads_per_worker": $AER_THREADS,
  "shots": $SHOTS,
  "sizes": "$SIZES",
  "store_shot_outcomes": false,
  "archive_compression": "xz-lzma2-preset-${ARCHIVE_XZ_PRESET}-extreme",
  "archive_chunk_mib": $ARCHIVE_CHUNK_MIB
}
EOF

CAMPAIGN_LOG="$LOG_DIR/${CAMPAIGN_ID}_campaign.log"
STATUS_LOG="$LOG_DIR/${CAMPAIGN_ID}_status.log"
STATUS_BRANCH="campaign-progress/$CAMPAIGN_ID"

CAMPAIGN_PID=""
WATCHER_PID=""
cleanup() {
  [[ -z "$WATCHER_PID" ]] || kill "$WATCHER_PID" 2>/dev/null || true
  [[ -z "$CAMPAIGN_PID" ]] || kill "$CAMPAIGN_PID" 2>/dev/null || true
}
trap cleanup INT TERM

campaign "$CAMPAIGN_ID" "$OUTPUT_DIR" "$ALGORITHMS" "$SIZES" "$BACKENDS" "$SEEDS" "$SHOTS" "$WORKERS" \
  > >(tee -a "$CAMPAIGN_LOG") 2>&1 &
CAMPAIGN_PID=$!

lowprio python3 scripts/push_campaign_status.py \
  --repo "$REPO_ROOT" --output-dir "$OUTPUT_DIR" --campaign-id "$CAMPAIGN_ID" \
  --pid "$CAMPAIGN_PID" --interval "$STATUS_INTERVAL" --branch "$STATUS_BRANCH" --remote origin \
  --archive-data --chunk-mib "$ARCHIVE_CHUNK_MIB" --xz-preset "$ARCHIVE_XZ_PRESET" \
  > >(tee -a "$STATUS_LOG") 2>&1 &
WATCHER_PID=$!

set +e
wait "$CAMPAIGN_PID"
RC=$?
set -e
wait "$WATCHER_PID" || true

[[ ! -f "$OUTPUT_DIR/campaign_summary.json" ]] || cat "$OUTPUT_DIR/campaign_summary.json"
exit "$RC"
