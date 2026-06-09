#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

replications="${1:-100}"
output_root="${2:-outputs/thesis_full_sweep}"

export MPLCONFIGDIR="${MPLCONFIGDIR:-/private/tmp/mplconfig}"

python scripts/run_full_thesis_sweep.py \
  --replications "${replications}" \
  --output-root "${output_root}"
