#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

scenario="${1:-scenarios/thesis_mode_365d_20_incoming.json}"
replications="${2:-100}"
output_root="${3:-outputs/thesis_sensitivity_suite}"

export MPLCONFIGDIR="${MPLCONFIGDIR:-/private/tmp/mplconfig}"

python scripts/run_thesis_sensitivity_suite.py \
  --scenario "${scenario}" \
  --suite all \
  --replications "${replications}" \
  --output-root "${output_root}" \
  --plot
