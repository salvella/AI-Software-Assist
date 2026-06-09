# Monte Carlo Sensitivity Runbook

This GitHub version contains only the simple daily Monte Carlo simulation. It does not include resource-queue modeling or task-level event tracing.

## Capacity Assumption

The open-source model uses one capacity approach:

```text
base_delivery_capacity_per_day = labor_hours_per_day / total_process_hours_per_task
```

The default labor budget is:

```text
5 developers × 8 hours/day = 40 labor-hours/day
```

Capacity is therefore a throughput ceiling, not a fixed salary charge. Costs remain activity-based. If demand is below capacity, idle developer time is not charged.

## Default Paper Scenarios

The default full sweep runs only the two main paper scenarios:

| Scenario | Horizon | Incoming tasks/day | Purpose |
| --- | ---: | ---: | --- |
| `365x20` | 365 days | 20 | One-year sustained demand case. |
| `730x30` | 730 days | 30 | Two-year high-pressure case. |

Appendix scenarios remain available as JSON inputs, but they are not run by default.

## Sensitivities

The default sensitivity batch includes:

| Suite | Values | Purpose |
| --- | --- | --- |
| `baseline` | `baseline` | Reference result before parameters are stressed. |
| `labor_budget` | `24, 32, 40` | Tests whether conclusions depend on available team capacity. |
| `autobahn_defects` | `0.20, 0.24, 0.28, 0.32` | Tests whether Autobahn depends on optimistic defect creation assumptions. |
| `process_hours` | `current, low_range, mid_range, high_range` | Tests method effort assumptions and derived throughput. |
| `prompt_detection` | `0.58, 0.68, 0.78` | Tests whether Prompt improves when validation improves. |
| `agentic_detection` | `0.64, 0.74, 0.84` | Tests whether Agentic improves when validation improves. |
| `manifestation_probability` | `0.0005, 0.001, 0.002` | Tests how often latent defects become observable production defects. |
| `outage_probability` | `0.10, 0.20, 0.35` | Tests production outage severity risk. |
| `incident_response_hours` | `12, 24, 48` | Tests incident response labor cost and capacity loss. |
| `debt_slowdown` | `0.01, 0.03, 0.05` | Tests how strongly technical debt slows future delivery. |

## Commands

Smoke test:

```bash
python -m software_process_sim.thesis_mode \
  --scenario scenarios/thesis_mode_365d_20_incoming.json \
  --days 10 \
  --replications 2 \
  --output-dir outputs/smoke_365d_20
```

Run one baseline:

```bash
python -m software_process_sim.thesis_mode \
  --scenario scenarios/thesis_mode_365d_20_incoming.json \
  --replications 100 \
  --output-dir outputs/thesis_mode_365d_20_incoming_100
```

Run the default two-scenario sweep:

```bash
python scripts/run_full_thesis_sweep.py \
  --replications 100 \
  --output-root outputs/thesis_full_sweep \
  --progress-csv
```

Dry-run the sweep:

```bash
python scripts/run_full_thesis_sweep.py \
  --replications 100 \
  --output-root outputs/thesis_full_sweep \
  --dry-run
```

Run one scenario sensitivity suite:

```bash
python scripts/run_thesis_sensitivity_suite.py \
  --scenario scenarios/thesis_mode_730d_30_incoming.json \
  --replications 100 \
  --output-root outputs/thesis_sensitivity_suite_730d_30_100 \
  --plot
```

Run only selected suites:

```bash
python scripts/run_thesis_sensitivity_suite.py \
  --scenario scenarios/thesis_mode_365d_20_incoming.json \
  --suite baseline \
  --suite process_hours \
  --suite autobahn_defects \
  --replications 100 \
  --output-root outputs/thesis_selected_sensitivities
```

Include all four scenario JSON files:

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

## Key Outputs

- `summary_by_method.csv`: method-level results for one run.
- `run_summary.md`: readable narrative summary for one run.
- `daily_records.csv`: optional daily state output when `--write-daily` is used.
- `primary_story_rows_long.csv`: preferred rows for paper analysis.
- `all_summary_by_method_long.csv`: all methods and governance settings across variants.
- `pm_triangle/`: optional PM triangle graphics when `--plot` is used.

## Interpretation

Use these runs as directional Monte Carlo evidence, not empirical proof. The defensible claim is that Autobahn performs well when governance reduces failure demand enough to offset extra process effort. The sensitivity suite is the check against overclaiming: if results only hold under narrow or optimistic parameter values, that limitation should be reported.
