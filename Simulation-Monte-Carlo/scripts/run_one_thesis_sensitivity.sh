#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

suite="${1:?Usage: scripts/run_one_thesis_sensitivity.sh <suite> [scenario] [replications] [output_root]}"
scenario="${2:-scenarios/thesis_mode_365d_20_incoming.json}"
replications="${3:-100}"
output_root="${4:-outputs/thesis_sensitivity_suite_${suite}}"

export MPLCONFIGDIR="${MPLCONFIGDIR:-/private/tmp/mplconfig}"

python scripts/run_thesis_sensitivity_suite.py \
  --scenario "${scenario}" \
  --suite "${suite}" \
  --replications "${replications}" \
  --output-root "${output_root}" \
  --plot
