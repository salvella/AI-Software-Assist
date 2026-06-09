# Autobahn Thesis Simulation

This repository contains a transparent Monte Carlo simulation for comparing software delivery process archetypes under sustained demand, defect escape, production outage, technical debt, and cost assumptions.

The model was created to support thesis/paper analysis of **Autobahn**, a governed AI-assisted software development process that combines automated artifact generation with explicit validation, traceability, and governance controls.

## What This Includes

- `software_process_sim/thesis_mode.py` — core daily Monte Carlo simulator.
- `scenarios/` — thesis scenario JSON files.
- `scripts/run_thesis_sensitivity_suite.py` — runs sensitivity suites for one scenario.
- `scripts/run_full_thesis_sweep.py` — runs the default two-scenario sweep.
- `scripts/plot_pm_triangle.py` — creates cost-quality-schedule PM triangle plots.
- `docs/` — methodology and runbook documentation.

Generated outputs are intentionally not committed. Recreate them with the commands below.

## Install

```bash
python -m pip install -e .
```

If Matplotlib cannot write its cache, set:

```bash
export MPLCONFIGDIR=/private/tmp/mplconfig
```

## Quick Smoke Test

```bash
python -m software_process_sim.thesis_mode \
  --scenario scenarios/thesis_mode_365d_20_incoming.json \
  --days 10 \
  --replications 2 \
  --output-dir outputs/smoke_365d_20
```

## Run One Baseline Scenario

```bash
python -m software_process_sim.thesis_mode \
  --scenario scenarios/thesis_mode_365d_20_incoming.json \
  --replications 100 \
  --output-dir outputs/thesis_mode_365d_20_incoming_100
```

## Plot PM Triangle

```bash
python scripts/plot_pm_triangle.py \
  --summary outputs/thesis_mode_365d_20_incoming_100/summary_by_method.csv \
  --output-dir outputs/pm_triangle/thesis_mode_365d_20_incoming_100 \
  --governance max
```

## Run Full Thesis Sweep

The default full sweep runs the two main paper scenarios:

- `365d × 20 incoming tasks/day`
- `730d × 30 incoming tasks/day`

```bash
scripts/run_full_thesis_sweep.sh 100 outputs/thesis_full_sweep
```

Dry-run first to see expected run counts:

```bash
python scripts/run_full_thesis_sweep.py \
  --replications 100 \
  --output-root outputs/thesis_full_sweep \
  --dry-run
```

To include appendix scenarios:

```bash
python scripts/run_full_thesis_sweep.py \
  --scenario 365x20 \
  --scenario 365x30 \
  --scenario 730x20 \
  --scenario 730x30 \
  --replications 100 \
  --output-root outputs/thesis_full_sweep_all_four \
  --progress-csv
```

## Model Summary

The thesis model uses daily time steps. Each method receives the same incoming task demand. Completed tasks can create defects. Detected defects create rework cost. Escaped defects become latent production defects; latent defects may manifest; manifested defects may become outages.

Incident response creates both direct labor cost and future capacity loss. Technical debt accumulates from completed tasks and escaped defects, then reduces future delivery capacity.

Capacity is derived from a fixed labor budget:

```text
base_delivery_capacity_per_day = 40 labor-hours/day / total_process_hours_per_task
```

This means process effort affects both cost and throughput.


## License

MIT License. See `LICENSE`.
