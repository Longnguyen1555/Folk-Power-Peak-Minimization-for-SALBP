#!/usr/bin/env bash
# Usage: bash scripts/run_sat_paper97.sh DATASET_DIR [36] [REPEATS] [OUTPUT_CSV]
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-python3}"
DATASET="${1:-benchmarks/paper_97}"
CUTOFF="${2:-36}"
if [[ ! "$CUTOFF" =~ ^36(\.0+)?$ ]]; then
  echo "Matrix runs require a 36-second time limit" >&2
  exit 2
fi
REPEATS="${3:-1}"
OUTPUT="${4:-experiments/sat_paper97_36s_r${REPEATS}.csv}"
MANIFEST="${OUTPUT%.csv}.instances.json"

# Reject the 130-instance collection and incorrect published parameters.
# PAPER97_SOURCE records the URL/archive supplied with the original dataset.
"$PYTHON" scripts/prepare_paper97.py "$DATASET" \
  --source "${PAPER97_SOURCE:-}" --out "$MANIFEST"

# 97 instances x 3 methods x 2 encodings x REPEATS.
"$PYTHON" -u scripts/experiment_matrix.py \
  --manifest "$MANIFEST" \
  --methods multiple_sat incremental_sat binary_sat \
  --encodings pairwise staircase \
  --objective peak \
  --time-limit "$CUTOFF" \
  --repeat "$REPEATS" \
  --resume \
  --out "$OUTPUT"
