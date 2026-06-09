# Simple Thesis Mode Specification

This document defines a simplified simulation mode for thesis presentation and reviewer discussion. It is intentionally narrower than the full `software_process_sim.legacy_simulation` model.

The goal is to compare development methods with a clean, explainable model of:

- delivery throughput,
- labor and incident costs,
- technical debt accumulation,
- escaped defects,
- latent defects in the codebase,
- production manifestations and outages caused by latent defects.

The first implementation should prioritize interpretability over realism. Any parameter that is not necessary for a directional method comparison should be shared globally or deferred.

## 1. Purpose

Simple thesis mode should answer one question:

> Under the same workload, how do different development methods trade delivery speed, cost, technical debt, escaped defects, and production outage risk?

The model is comparative, not predictive. Default values should be interpreted as directional assumptions unless calibrated with empirical data.

## 2. Methods Compared

The mode compares the same method labels as the full simulator:

- `WATERFALL`
- `AGILE`
- `PROMPT`
- `AGENTIC`
- `AUTOBAHN`

Each method has a small parameter set that controls delivery speed, labor intensity, defect risk, detection strength, and debt creation. Outage severity and debt paydown policy are shared globally in v1 so the comparison does not depend on too many method-specific assumptions.

## 3. Design Principle

Simple thesis mode should be a threshold model, not a proof-by-assumption model.

The simulator should not assume that `AUTOBAHN` is a fixed percentage better than other methods. Instead, governance effectiveness is a sensitivity variable. The main result should be framed as:

> `AUTOBAHN` breaks even when governance reduces escaped defects by at least X%, and outperforms when the reduction exceeds X%.

This makes the claim conditional, testable, and easier to defend.

## 4. Core State

Each simulation run tracks daily state per method:

- `day`
- `incoming_tasks`
- `backlog`
- `tasks_completed`
- `tasks_abandoned`
- `gross_debt_added`
- `debt_removed`
- `ending_debt`
- `defects_introduced`
- `defects_detected_pre_release`
- `defects_escaped`
- `latent_defects`
- `manifested_defects`
- `governance_effectiveness`
- `outages`
- `new_work_cost`
- `rework_cost`
- `debt_paydown_cost`
- `incident_response_cost`
- `outage_impact_cost`
- `total_cost`

## 5. Minimal Process Model

Simple thesis mode keeps process steps, but only for time/cost and rework-entry effects.

Default phase paths:

```text
WATERFALL: ANALYSIS -> PLANNING -> EXECUTION -> VALIDATION -> DEPLOY
AGILE:     PLANNING -> EXECUTION -> VALIDATION -> DEPLOY
PROMPT:    PROMPTING -> EXECUTION -> VALIDATION -> DEPLOY
AGENTIC:   PLANNING -> AGENT_EXECUTION -> VALIDATION -> DEPLOY
AUTOBAHN:  ANALYSIS -> PLANNING -> EXECUTION -> VALIDATION -> GOVERNANCE -> DEPLOY
```

Each phase has a global or method-specific expected hour cost:

- `analysis_hours`
- `planning_hours`
- `prompting_hours`
- `execution_hours`
- `agent_execution_hours`
- `validation_hours`
- `governance_hours`
- `deploy_hours`

Rework entry is a structural method difference:

- `WATERFALL` rework returns to `PLANNING`.
- `AGILE` rework returns to `EXECUTION`.
- `PROMPT` rework returns to `PROMPTING`.
- `AGENTIC` rework returns to `AGENT_EXECUTION`.
- `AUTOBAHN` rework returns to `ANALYSIS`.

Rework hours are computed as:

```text
rework_hours_per_detected_defect = sum(phase_hours from rework_entry_phase through validation)
```

New-work hours are computed as:

```text
new_work_hours_per_task = sum(phase_hours across the method phase path)
```

This is enough to show that `AUTOBAHN` pays more corrective effort because it revisits assumptions and governance evidence, while faster methods tend to rework closer to execution.

## 6. Model Loop

For each method and each simulated day:

1. Add incoming tasks to backlog.
2. Calculate delivery capacity after technical debt slowdown.
3. Complete as many tasks as capacity allows.
4. For each completed task, sample introduced defects.
5. Detect some defects pre-release.
6. Apply optional `AUTOBAHN` governance sensitivity to remaining escape risk.
7. Let undetected defects escape into the codebase as latent defects.
8. Sample whether existing latent defects manifest in production.
9. Convert some manifested defects into production outages.
10. Add technical debt from completed work, escaped defects, and remaining latent defects.
11. Apply the shared debt paydown policy.
12. Calculate cost components.
13. Write one daily record.

## 7. V1 Method Parameters

Each method should be defined by the smallest useful parameter set.

### Delivery

- `base_delivery_capacity_per_day`
  - Tasks the method can complete per day with zero debt.
  - In the revised thesis model this should be derived from the shared labor budget, not assigned independently.
- phase-hour values for the method path
  - Labor hours are derived from the phase model rather than supplied as a separate average.
- `labor_hours_per_day`
  - Shared maximum engineering capacity, defaulting to `5 developers * 8 hours = 40 labor-hours/day`.
  - Used to derive `base_delivery_capacity_per_day = labor_hours_per_day / new_work_hours_per_task`.

### Quality

- `defects_per_task`
  - Expected defects introduced by one completed task.
- `pre_release_detection_rate`
  - Probability that an introduced defect is detected before release.
- `governance_effectiveness`
  - Only active for `AUTOBAHN`.
  - Reduces post-validation escape probability in sensitivity analysis.
  - Should be swept across values such as `0.0`, `0.1`, `0.2`, `0.3`, and `0.4`, not treated as a fixed claim.

### Outage Risk

- `manifestation_probability_per_day`
  - Daily probability that one latent defect manifests in production.
- `outage_probability_per_manifested_defect`
  - Probability that one manifested production defect causes an outage.

### Technical Debt

- `debt_per_task`
  - Debt added by each completed task.
- `debt_per_escaped_defect`
  - Additional debt added by each escaped defect.

## 8. V1 Global Parameters

These parameters are shared across methods in v1.

### Workload

- `days`
- `incoming_tasks_per_day`
- `replications`
- `seed`
- `labor_hours_per_day`
  - Defaults to `40`.
  - Treat as a maximum shared team capacity, not as a fixed daily cost charge.

### Debt

- `slowdown_per_debt`
  - Delivery slowdown caused by one unit of debt.
- `paydown_trigger`
  - Debt level at which cleanup starts.
- `paydown_hours_if_triggered`
  - Cleanup hours spent on a triggered day.
- `paydown_engineers`
  - Number of engineers assigned to technical debt paydown.
- `debt_paydown_hourly_rate`
  - Hourly rate for technical debt paydown engineers.
- `paydown_per_engineer_hour`
  - Debt removed by one engineer-hour of cleanup.

### Cost

- `developer_hourly_rate`
  - Cost of new work, rework, incident response, and debt paydown labor.
- `mttd_hours_per_outage`
  - Fixed-mode fallback and triangular-distribution lower bound.
- `mttr_hours_per_outage`
  - Fixed-mode fallback when stochastic response hours are disabled.
- `incident_response_hours_distribution`
  - `fixed`, `lognormal`, or `triangular`; thesis scenarios default to `lognormal`.
- `incident_response_hours_median`
  - Median sampled incident duration in hours.
- `incident_response_hours_p90`
  - 90th percentile sampled incident duration in hours for the lognormal model.
- `incident_response_hours_max`
  - Cap applied to sampled incident duration to avoid unbounded tail events.
- `incident_response_engineers`
  - Mean number of engineers engaged during sampled incident response time.
- `incident_response_hourly_rate`
  - Hourly rate for the response team.
- `outage_impact_cost_per_outage`
  - Fixed business or operational impact cost per outage.

## 9. Deferred Extensions

These can be added later, but should not be in v1:

- method-specific outage duration,
- method-specific incident response hours,
- method-specific paydown trigger,
- method-specific paydown efficiency,
- method-specific tooling cost,
- method-specific fixed daily cost,
- multiple defect types,
- multiple debt types.

These are useful extensions, but they make the first thesis-mode comparison harder to defend.

## 10. Core Equations

### 10.1 Debt Slowdown

Base delivery capacity is first derived from the shared labor budget:

```text
base_delivery_capacity_per_day = labor_hours_per_day / new_work_hours_per_task
```

Delivery capacity is then reduced by accumulated technical debt:

```text
effective_capacity = base_delivery_capacity_per_day / (1 + slowdown_per_debt * starting_debt)
```

### 10.2 Task Completion

```text
tasks_completed = min(backlog + incoming_tasks, effective_capacity)
```

### 10.3 Defect Introduction

The simple deterministic expected-value form is:

```text
defects_introduced = tasks_completed * defects_per_task
```

The stochastic form samples a count, for example:

```text
defects_introduced ~ Poisson(tasks_completed * defects_per_task)
```

Use the stochastic form when running replications. Use the expected-value form for explanatory tables.

### 10.4 Escaped Defects

Before governance sensitivity:

```text
base_escape_rate = 1 - pre_release_detection_rate
```

For non-`AUTOBAHN` methods:

```text
effective_escape_rate = base_escape_rate
```

For `AUTOBAHN`:

```text
effective_escape_rate = base_escape_rate * (1 - governance_effectiveness)
```

Escaped defects:

```text
defects_escaped ~ Binomial(defects_introduced, effective_escape_rate)
```

Detected defects:

```text
defects_detected_pre_release = defects_introduced - defects_escaped
```

### 10.5 Outages From Escaped Defects

Escaped defects become latent defects in the codebase:

```text
latent_defects = prior_latent_defects + defects_escaped
```

Each day, some latent defects manifest in production:

```text
manifested_defects ~ Binomial(latent_defects, manifestation_probability_per_day)
```

Then some manifested defects cause outages:

```text
outages ~ Binomial(manifested_defects, outage_probability_per_manifested_defect)
```

Expected-value form:

```text
expected_manifested_defects = latent_defects * manifestation_probability_per_day
expected_outages = expected_manifested_defects * outage_probability_per_manifested_defect
```

This distinction is important for the thesis:

- escaped defects are release-quality failures,
- latent defects are escaped defects still present in the codebase,
- manifested defects are latent defects that surface in production,
- outages are the subset of manifested defects that materially disrupt production.

### 10.6 Technical Debt

Gross debt added:

```text
gross_debt_added = tasks_completed * debt_per_task + defects_escaped * debt_per_escaped_defect
```

Debt paydown:

```text
paydown_hours = paydown_hours_if_triggered if starting_debt >= paydown_trigger else 0
debt_removed = paydown_hours * paydown_engineers * paydown_per_engineer_hour
```

Ending debt:

```text
ending_debt = max(0, starting_debt + gross_debt_added - debt_removed)
```

## 11. Cost Ledger

Costs must be mutually exclusive. The same hour or impact should not appear in two cost buckets.

### 11.1 New Work Cost

```text
new_work_cost = tasks_completed * new_work_hours_per_task * developer_hourly_rate
```

### 11.2 Rework Cost

```text
rework_cost = defects_detected_pre_release * rework_hours_per_detected_defect * developer_hourly_rate
```

### 11.3 Debt Paydown Cost

```text
debt_paydown_cost = paydown_hours * paydown_engineers * debt_paydown_hourly_rate
```

### 11.4 Incident Response Cost

This is engineering labor to resolve production outages:

```text
incident_response_hours_per_outage ~ configured_response_hours_distribution
incident_labor_hours = sum(incident_response_hours_per_outage) * incident_response_engineers
incident_response_cost =
    incident_labor_hours
  * incident_response_hourly_rate
```

If incident capacity reduction is enabled, the same labor hours reduce future delivery capacity:

```text
incident_capacity_loss_tasks = incident_labor_hours / new_work_hours_per_task
```

### 11.5 Outage Impact Cost

This is business or operational impact, not engineering labor:

```text
outage_impact_cost = outages * outage_impact_cost_per_outage
```

### 11.6 Total Cost

```text
total_cost =
    new_work_cost
  + rework_cost
  + debt_paydown_cost
  + incident_response_cost
  + outage_impact_cost
```

## 12. Primary Outputs

The main summary table should include one row per method:

- `tasks_completed_total`
- `tasks_completed_per_day`
- `ending_backlog`
- `defects_introduced_total`
- `defects_escaped_total`
- `escape_rate_observed`
- `latent_defects_end`
- `manifested_defects_total`
- `governance_effectiveness`
- `outages_total`
- `outages_per_100_tasks`
- `gross_debt_added_total`
- `debt_removed_total`
- `ending_debt`
- `new_work_cost`
- `rework_cost`
- `debt_paydown_cost`
- `incident_response_cost`
- `outage_impact_cost`
- `total_cost`
- `cost_per_completed_task`
- `cost_per_non_outage_task`
- `delta_total_cost_vs_agile`
- `delta_outages_vs_agile`
- `delta_ending_debt_vs_agile`

## 13. Stdout Story Output

The CLI must print a concise story-oriented report to stdout. This is not just logging; it is a thesis-writing aid.

### 13.1 Required Stdout Sections

Every run should print:

```text
Simulation setup
- Days: <days>
- Replications: <replications>
- Incoming tasks/day: <incoming_tasks_per_day>
- Seed: <seed>
- Governance effectiveness sweep: <values>

Headline comparison
- Lowest total cost: <method> (<cost>)
- Highest throughput: <method> (<tasks>)
- Lowest ending debt: <method> (<debt>)
- Fewest escaped defects: <method> (<escapes>)
- Fewest outages: <method> (<outages>)

Method summary
<table with method, tasks, escapes, outages, ending debt, total cost, cost/task>

Autobahn break-even
- Versus AGILE, Autobahn breaks even on total cost at approximately <x>% governance effectiveness.
- Versus AGILE, Autobahn produces fewer outages at approximately <y>% governance effectiveness.
- Versus AGILE, Autobahn produces lower ending debt at approximately <z>% governance effectiveness.

Story prompts
- Raw throughput favors <method>, but cost-adjusted output favors <method>.
- Escaped defects are not the same as outages; <n>% of escapes became outages under the configured outage probability.
- Escaped defects first become latent defects in the codebase; only some latent defects manifest in production.
- Debt changes the later-period result because accumulated debt reduces effective daily capacity.
- The key sensitivity is governance effectiveness, not an assumed fixed Autobahn advantage.
```

### 13.2 Optional Verbose Stdout

With `--verbose-story`, print one paragraph per method:

```text
AGILE completed X tasks, escaped Y defects, generated Z outages, and ended with D debt.
Its total cost was C, driven mostly by <largest cost bucket>.
```

### 13.3 Governance Sweep Stdout

When running governance sensitivity, print a compact table:

```text
governance_effectiveness | autobahn_cost_delta_vs_agile | autobahn_outage_delta_vs_agile | autobahn_debt_delta_vs_agile
0.00                     | ...                          | ...                            | ...
0.10                     | ...                          | ...                            | ...
0.20                     | ...                          | ...                            | ...
0.30                     | ...                          | ...                            | ...
0.40                     | ...                          | ...                            | ...
```

## 14. Primary Charts

Simple thesis mode should generate a small chart set:

1. `tasks_completed_by_method.png`
2. `ending_debt_by_method.png`
3. `debt_timeseries_by_method.png`
4. `escaped_defects_by_method.png`
5. `outages_by_method.png`
6. `cost_decomposition_by_method.png`
7. `cost_vs_outages_frontier.png`
8. `autobahn_governance_sensitivity.png`

## 15. Recommended Default Interpretation

Use these interpretations in thesis discussion:

- `defects_escaped_total` measures release quality failure.
- `outages_total` measures production reliability failure.
- `ending_debt` measures maintainability burden carried forward.
- `debt_paydown_cost` measures explicit cleanup investment.
- `outage_impact_cost` measures business harm, separate from engineering response labor.
- `cost_per_non_outage_task` penalizes methods that deliver many tasks but create operational instability.
- `governance_effectiveness` is not a factual claim; it is the sensitivity variable used to find the break-even threshold.

## 16. Acceptance Criteria

Simple thesis mode is complete when:

- one command runs all methods under the same workload,
- every cost appears in exactly one cost bucket,
- debt is reported as gross added, removed, and ending debt,
- escaped defects and outages are separate outputs,
- latent defects and manifested defects are separate outputs,
- daily manifestation probability is configurable,
- outage probability per manifested defect is configurable,
- `AUTOBAHN` governance effectiveness is swept rather than assumed,
- break-even governance effectiveness is printed to stdout,
- stdout includes a story-oriented summary table and interpretation prompts,
- all outputs are deterministic for a fixed seed,
- summary CSVs and charts are thesis-readable without inspecting event traces.
