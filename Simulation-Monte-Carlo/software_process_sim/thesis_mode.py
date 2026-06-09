"""Daily Monte Carlo simulator for thesis/paper software-process comparison.

This module contains the complete "simple" simulation model used by the
open-source GitHub version of the Autobahn thesis simulation. It deliberately
uses a transparent daily Monte Carlo structure rather than a richer
task-by-task workflow model. The goal is not to predict one organization's
exact delivery performance; the goal is to compare software delivery process
archetypes under the same demand, defect, incident, technical-debt, and cost
assumptions.

The simulated methods are:

* ``WATERFALL``: sequential process with analysis, planning, execution,
  validation, and deployment.
* ``AGILE``: iterative process with planning, execution, validation, and
  deployment.
* ``PROMPT``: lightweight prompt-driven AI-assisted development.
* ``AGENTIC``: more autonomous AI-assisted development with agent execution.
* ``AUTOBAHN``: governed AI-assisted development with explicit analysis,
  planning, validation, governance, and deployment.

High-level model flow
---------------------

For each method, replication, Autobahn governance setting, and simulated day:

1. Add the same incoming task demand to the method backlog.
2. Calculate delivery capacity after technical-debt slowdown.
3. Optionally subtract carried incident-response capacity loss.
4. Complete as many tasks as backlog and available capacity allow.
5. Sample defects introduced by completed work using a Poisson draw.
6. Sample pre-release detection vs. escaped defects using a Binomial draw.
7. Add escaped defects to the latent production-defect pool.
8. Sample latent defect manifestation and outage conversion.
9. Add technical debt from work and escaped defects.
10. Apply debt paydown when the debt threshold is reached.
11. Calculate activity, rework, debt-paydown, incident, and outage costs.
12. Carry backlog, debt, latent defects, and incident burden into the next day.

Important modeling choices
--------------------------

* Tasks are homogeneous. The model does not assign individual task complexity,
  skill fit, dependencies, or priority.
* Capacity is a daily ceiling, normally derived outside this module from a
  fixed labor budget divided by total process hours per task.
* Labor cost is activity-based. Idle capacity is not charged because the same
  developers are assumed to be assignable to other work.
* Escaped defects are not immediately outages. They first become latent defects,
  then may manifest, and only some manifested defects cause outages.
* Autobahn governance is represented as a sensitivity variable that reduces the
  remaining post-validation escape rate. It is not hard-coded as a fixed win.
* The output is intentionally audit-friendly: daily records are written so that
  summaries, PM-triangle plots, and paper tables can be reproduced.

Primary public entry points
---------------------------

* :func:`load_scenario` reads a JSON scenario file.
* :func:`run_scenario` executes all configured methods and replications.
* :func:`summarize_records` aggregates daily records into method-level results.
* :func:`run_from_args` powers the command-line interface.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


METHODS = ["WATERFALL", "AGILE", "PROMPT", "AGENTIC", "AUTOBAHN"]
"""Canonical method order used for simulation, summaries, and reproducibility."""

DEFAULT_PHASE_PATHS: Dict[str, List[str]] = {
    "WATERFALL": ["ANALYSIS", "PLANNING", "EXECUTION", "VALIDATION", "DEPLOY"],
    "AGILE": ["PLANNING", "EXECUTION", "VALIDATION", "DEPLOY"],
    "PROMPT": ["PROMPTING", "EXECUTION", "VALIDATION", "DEPLOY"],
    "AGENTIC": ["PLANNING", "AGENT_EXECUTION", "VALIDATION", "DEPLOY"],
    "AUTOBAHN": ["ANALYSIS", "PLANNING", "EXECUTION", "VALIDATION", "GOVERNANCE", "DEPLOY"],
}
"""Default process-step sequence for each method.

The sequence determines the process hours charged for new work. Scenario files
can override either the phase path or individual phase-hour values.
"""

DEFAULT_REWORK_ENTRY: Dict[str, str] = {
    "WATERFALL": "PLANNING",
    "AGILE": "EXECUTION",
    "PROMPT": "PROMPTING",
    "AGENTIC": "AGENT_EXECUTION",
    "AUTOBAHN": "ANALYSIS",
}
"""Default phase at which rework re-enters the process.

Detected pre-release defects do not repeat the entire delivery path. Instead,
rework begins at a method-specific phase and excludes deployment cost.
"""

DEFAULT_PHASE_HOURS: Dict[str, float] = {
    "ANALYSIS": 0.8,
    "PLANNING": 0.5,
    "PROMPTING": 0.25,
    "EXECUTION": 1.0,
    "AGENT_EXECUTION": 0.7,
    "VALIDATION": 0.7,
    "GOVERNANCE": 0.6,
    "DEPLOY": 0.2,
}
"""Fallback process-step hour estimates used when a scenario omits overrides."""


@dataclass
class GlobalConfig:
    """Scenario-wide parameters shared by every method.

    Attributes:
        days: Number of simulated calendar days.
        replications: Independent Monte Carlo replications per simulated case.
        incoming_tasks_per_day: Homogeneous task demand added to every method's
            backlog each day.
        seed: Base random seed. The module derives method-, replication-, and
            governance-specific seeds from this value.
        governance_effectiveness_values: Autobahn governance sensitivity values.
            Non-Autobahn methods are run once at the first value only.
        developer_hourly_rate: Activity cost rate for new work and pre-release
            rework.
        slowdown_per_debt: Fractional throughput slowdown per debt unit.
        paydown_trigger: Debt level at which paydown activity is triggered.
        paydown_hours_if_triggered: Hours spent on debt paydown when triggered.
        paydown_engineers: Engineers assigned to debt paydown.
        debt_paydown_hourly_rate: Hourly rate used for debt paydown labor.
        paydown_per_engineer_hour: Debt units removed per engineer-hour.
        manifestation_probability_per_day: Daily probability that each latent
            production defect becomes observable.
        outage_probability_per_manifested_defect: Probability that a manifested
            defect causes an outage.
        mttd_hours_per_outage: Detection hours used by fixed/triangular incident
            duration assumptions.
        mttr_hours_per_outage: Repair hours used by fixed incident duration.
        incident_response_hours_distribution: One of ``fixed``, ``lognormal``,
            or ``triangular``.
        incident_response_hours_median: Median/mode used by stochastic incident
            duration distributions.
        incident_response_hours_p90: P90 used to fit lognormal incident duration.
        incident_response_hours_max: Cap applied to sampled incident duration.
        incident_response_engineers: Engineers assigned to incident response.
        incident_response_hourly_rate: Hourly rate for incident response labor.
        outage_impact_cost_per_outage: Non-labor business impact per outage.
        incidents_reduce_capacity: Whether incident response consumes future
            feature-delivery capacity.
    """

    days: int = 365
    replications: int = 50
    incoming_tasks_per_day: float = 5.0
    seed: int = 20260329
    governance_effectiveness_values: List[float] = field(default_factory=lambda: [0.0, 0.1, 0.2, 0.3, 0.4])
    developer_hourly_rate: float = 150.0
    slowdown_per_debt: float = 0.03
    paydown_trigger: float = 8.0
    paydown_hours_if_triggered: float = 2.0
    paydown_engineers: float = 2.0
    debt_paydown_hourly_rate: float = 250.0
    paydown_per_engineer_hour: float = 0.10
    manifestation_probability_per_day: float = 0.002
    outage_probability_per_manifested_defect: float = 0.35
    mttd_hours_per_outage: float = 2.0
    mttr_hours_per_outage: float = 6.0
    incident_response_hours_distribution: str = "fixed"
    incident_response_hours_median: float = 8.0
    incident_response_hours_p90: float = 24.0
    incident_response_hours_max: float = 72.0
    incident_response_engineers: float = 5.0
    incident_response_hourly_rate: float = 300.0
    outage_impact_cost_per_outage: float = 20_000.0
    incidents_reduce_capacity: bool = False


@dataclass
class MethodConfig:
    """Method-specific assumptions.

    Attributes:
        base_delivery_capacity_per_day: Maximum task throughput before debt and
            incident capacity losses. In the GitHub version this is usually
            derived from ``labor_hours_per_day / total_process_hours_per_task``
            by the wrapper scripts.
        defects_per_task: Expected defects introduced per completed task.
        pre_release_detection_rate: Probability that introduced defects are
            detected before release.
        debt_per_task: Technical debt added by each completed task.
        debt_per_escaped_defect: Additional debt added by each escaped defect.
        phase_hours: Optional method-specific phase-hour overrides.
        phase_path: Optional method-specific phase sequence.
        rework_entry_phase: Optional phase where detected-defect rework begins.
    """

    base_delivery_capacity_per_day: float
    defects_per_task: float
    pre_release_detection_rate: float
    debt_per_task: float
    debt_per_escaped_defect: float
    phase_hours: Dict[str, float] = field(default_factory=dict)
    phase_path: Optional[List[str]] = None
    rework_entry_phase: Optional[str] = None


@dataclass
class DailyRecord:
    """One method's state and cost record for one simulated day.

    The simulator appends one ``DailyRecord`` per scenario/method/replication/
    governance/day combination. These records are intentionally denormalized so
    CSV output is easy to inspect and aggregate without replaying the model.
    """

    scenario: str
    method: str
    replication: int
    day: int
    governance_effectiveness: float
    incoming_tasks: float
    backlog: float
    tasks_completed: int
    defects_introduced: int
    defects_detected_pre_release: int
    defects_escaped: int
    latent_defects: int
    manifested_defects: int
    outages: int
    gross_debt_added: float
    debt_removed: float
    ending_debt: float
    paydown_hours: float
    incident_response_hours: float
    incident_response_labor_hours: float
    incident_capacity_loss_tasks: float
    incident_capacity_loss_backlog: float
    new_work_cost: float
    rework_cost: float
    debt_paydown_cost: float
    incident_response_cost: float
    outage_impact_cost: float
    total_cost: float


def _poisson(rng: random.Random, lam: float) -> int:
    """Draw a non-negative integer from a Poisson-like distribution.

    Small rates use Knuth's exact algorithm. Larger rates use a normal
    approximation to avoid slow loops when many defects are expected.
    """

    if lam <= 0:
        return 0
    if lam < 30.0:
        limit = math.exp(-lam)
        count = 0
        product = 1.0
        while product > limit:
            count += 1
            product *= rng.random()
        return count - 1
    return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))


def _binomial(rng: random.Random, n: int, probability: float) -> int:
    """Draw the number of successes from ``n`` Bernoulli trials."""

    if n <= 0 or probability <= 0:
        return 0
    if probability >= 1:
        return n
    return sum(1 for _ in range(n) if rng.random() < probability)


def _sample_incident_response_hours(rng: random.Random, global_config: GlobalConfig) -> float:
    """Sample incident duration in clock hours for one outage.

    ``fixed`` uses MTTD + MTTR directly. ``lognormal`` is parameterized by the
    configured median and p90 values. ``triangular`` uses MTTD as the lower
    bound, the median field as the mode, and the configured max as the upper
    bound.
    """

    distribution = global_config.incident_response_hours_distribution.strip().lower()
    fixed_hours = global_config.mttd_hours_per_outage + global_config.mttr_hours_per_outage
    if distribution in {"", "fixed", "deterministic"}:
        return fixed_hours
    if distribution == "lognormal":
        median = max(0.001, global_config.incident_response_hours_median)
        p90 = max(median, global_config.incident_response_hours_p90)
        z90 = 1.2815515655446004
        sigma = math.log(p90 / median) / z90 if p90 > median else 0.0
        sampled = rng.lognormvariate(math.log(median), sigma)
    elif distribution == "triangular":
        low = max(0.0, global_config.mttd_hours_per_outage)
        mode = max(low, global_config.incident_response_hours_median)
        high = max(mode, global_config.incident_response_hours_max)
        sampled = rng.triangular(low, high, mode)
    else:
        raise ValueError(
            "Unsupported incident_response_hours_distribution "
            f"'{global_config.incident_response_hours_distribution}'. "
            "Use fixed, lognormal, or triangular."
        )
    if global_config.incident_response_hours_max > 0:
        sampled = min(sampled, global_config.incident_response_hours_max)
    return max(0.0, sampled)


def _sample_total_incident_response_hours(rng: random.Random, outages: int, global_config: GlobalConfig) -> float:
    """Sample total incident-response clock hours across all outages in a day."""

    return sum(_sample_incident_response_hours(rng, global_config) for _ in range(outages))


def _as_float(value: Any, default: float) -> float:
    if value is None:
        return default
    return float(value)


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def _method_seed(base_seed: int, method: str, replication: int, governance_effectiveness: float) -> int:
    """Derive a stable independent seed for each method/replication/governance run."""

    method_offset = {name: index + 1 for index, name in enumerate(METHODS)}[method] * 100_000
    governance_offset = int(round(governance_effectiveness * 1000.0)) * 100
    return base_seed + method_offset + governance_offset + replication


def _phase_hours_for(method: str, config: MethodConfig) -> Dict[str, float]:
    """Return phase-hour assumptions after method-specific overrides."""

    hours = dict(DEFAULT_PHASE_HOURS)
    hours.update(config.phase_hours)
    return hours


def _phase_path_for(method: str, config: MethodConfig) -> List[str]:
    """Return the method's ordered process path."""

    return list(config.phase_path or DEFAULT_PHASE_PATHS[method])


def _new_work_hours(method: str, config: MethodConfig) -> float:
    """Return total process hours charged for one completed new-work task."""

    phase_hours = _phase_hours_for(method, config)
    return sum(phase_hours[phase] for phase in _phase_path_for(method, config))


def _rework_hours(method: str, config: MethodConfig) -> float:
    """Return hours charged for one detected pre-release defect.

    Rework begins at the configured rework-entry phase and excludes deployment,
    because detected defects are assumed to be corrected before a separate
    deployment activity is charged.
    """

    phase_path = _phase_path_for(method, config)
    entry = config.rework_entry_phase or DEFAULT_REWORK_ENTRY[method]
    start = phase_path.index(entry) if entry in phase_path else 0
    phases = phase_path[start:]
    if "DEPLOY" in phases:
        phases = phases[: phases.index("DEPLOY")]
    phase_hours = _phase_hours_for(method, config)
    return sum(phase_hours[phase] for phase in phases)


def simulate_method(
    scenario: str,
    method: str,
    global_config: GlobalConfig,
    method_config: MethodConfig,
    *,
    replication: int,
    governance_effectiveness: float,
) -> List[DailyRecord]:
    """Simulate one method for one replication and one governance value.

    This is the core Monte Carlo loop. It keeps only four pieces of mutable
    state between days: backlog, technical debt, latent production defects, and
    carried incident-response capacity loss. Everything else is sampled or
    calculated for the current day and written to a ``DailyRecord``.

    Args:
        scenario: Scenario name used in output records.
        method: One of ``METHODS``.
        global_config: Shared scenario assumptions.
        method_config: Method-specific assumptions.
        replication: 1-based Monte Carlo replication index.
        governance_effectiveness: Autobahn governance value. For non-Autobahn
            methods callers pass ``0.0``.

    Returns:
        Daily records for this method/replication/governance run.
    """

    rng = random.Random(_method_seed(global_config.seed, method, replication, governance_effectiveness))
    backlog = 0.0
    debt = 0.0
    latent_defects = 0
    incident_capacity_loss_backlog = 0.0
    records: List[DailyRecord] = []
    new_work_hours_per_task = _new_work_hours(method, method_config)
    rework_hours_per_defect = _rework_hours(method, method_config)

    for day in range(1, global_config.days + 1):
        # Demand is identical for every method: each method receives the same
        # daily incoming tasks and carries uncompleted tasks as backlog.
        backlog += global_config.incoming_tasks_per_day

        # Debt slows future delivery by reducing the effective capacity ceiling.
        effective_capacity = method_config.base_delivery_capacity_per_day / (1.0 + global_config.slowdown_per_debt * debt)

        # Incident response, when enabled, consumes future task-equivalent
        # capacity because the same team is pulled away from new work.
        incident_capacity_loss_tasks = 0.0
        if global_config.incidents_reduce_capacity:
            incident_capacity_loss_tasks = min(effective_capacity, incident_capacity_loss_backlog)
            incident_capacity_loss_backlog = max(0.0, incident_capacity_loss_backlog - incident_capacity_loss_tasks)
        available_capacity = max(0.0, effective_capacity - incident_capacity_loss_tasks)
        tasks_completed = min(int(backlog), max(0, int(available_capacity)))
        backlog -= tasks_completed

        # Completed tasks introduce defects. Detection splits them into
        # pre-release rework and escaped latent production risk.
        defects_introduced = _poisson(rng, tasks_completed * method_config.defects_per_task)
        base_escape_rate = 1.0 - method_config.pre_release_detection_rate
        if method == "AUTOBAHN":
            escape_rate = base_escape_rate * (1.0 - governance_effectiveness)
        else:
            escape_rate = base_escape_rate
        escape_rate = max(0.0, min(1.0, escape_rate))
        defects_escaped = _binomial(rng, defects_introduced, escape_rate)
        defects_detected = defects_introduced - defects_escaped

        # Escaped defects become latent production defects. Each latent defect
        # can manifest on any later day; only some manifested defects cause
        # outage events.
        latent_defects += defects_escaped
        manifested_defects = _binomial(rng, latent_defects, global_config.manifestation_probability_per_day)
        latent_defects -= manifested_defects
        outages = _binomial(rng, manifested_defects, global_config.outage_probability_per_manifested_defect)

        # Technical debt grows from both ordinary work and escaped defects.
        # Paydown is triggered from the starting debt level for the day, then
        # removes debt after today's additions are known.
        gross_debt_added = (
            tasks_completed * method_config.debt_per_task
            + defects_escaped * method_config.debt_per_escaped_defect
        )
        paydown_hours = global_config.paydown_hours_if_triggered if debt >= global_config.paydown_trigger else 0.0
        debt_removed = min(
            debt + gross_debt_added,
            paydown_hours * global_config.paydown_engineers * global_config.paydown_per_engineer_hour,
        )
        debt = max(0.0, debt + gross_debt_added - debt_removed)

        # Costs are activity-based: new work, detected-defect rework, debt
        # paydown, incident response labor, and business outage impact.
        new_work_cost = tasks_completed * new_work_hours_per_task * global_config.developer_hourly_rate
        rework_cost = defects_detected * rework_hours_per_defect * global_config.developer_hourly_rate
        debt_paydown_cost = paydown_hours * global_config.paydown_engineers * global_config.debt_paydown_hourly_rate
        incident_response_hours = _sample_total_incident_response_hours(rng, outages, global_config)
        incident_response_labor_hours = incident_response_hours * global_config.incident_response_engineers
        incident_response_cost = (
            incident_response_labor_hours
            * global_config.incident_response_hourly_rate
        )
        outage_impact_cost = outages * global_config.outage_impact_cost_per_outage
        total_cost = new_work_cost + rework_cost + debt_paydown_cost + incident_response_cost + outage_impact_cost
        if global_config.incidents_reduce_capacity and outages:
            # Convert response labor hours into task-equivalent capacity loss
            # using the method's own new-work hours per task.
            incident_capacity_loss_backlog += (
                incident_response_labor_hours
                / max(0.001, new_work_hours_per_task)
            )

        records.append(
            DailyRecord(
                scenario=scenario,
                method=method,
                replication=replication,
                day=day,
                governance_effectiveness=governance_effectiveness,
                incoming_tasks=global_config.incoming_tasks_per_day,
                backlog=backlog,
                tasks_completed=tasks_completed,
                defects_introduced=defects_introduced,
                defects_detected_pre_release=defects_detected,
                defects_escaped=defects_escaped,
                latent_defects=latent_defects,
                manifested_defects=manifested_defects,
                outages=outages,
                gross_debt_added=gross_debt_added,
                debt_removed=debt_removed,
                ending_debt=debt,
                paydown_hours=paydown_hours,
                incident_response_hours=incident_response_hours,
                incident_response_labor_hours=incident_response_labor_hours,
                incident_capacity_loss_tasks=incident_capacity_loss_tasks,
                incident_capacity_loss_backlog=incident_capacity_loss_backlog,
                new_work_cost=new_work_cost,
                rework_cost=rework_cost,
                debt_paydown_cost=debt_paydown_cost,
                incident_response_cost=incident_response_cost,
                outage_impact_cost=outage_impact_cost,
                total_cost=total_cost,
            )
        )
    return records


def load_scenario(path: Optional[Path]) -> tuple[str, GlobalConfig, Dict[str, MethodConfig]]:
    """Load a scenario JSON file into typed configuration objects.

    Scenario files have two main sections:

    * ``global``: values that apply to every method.
    * ``methods``: per-method overrides keyed by method name.

    Missing values fall back to ``GlobalConfig`` and ``default_methods``. This
    lets small scenarios override only the assumptions being tested.

    Args:
        path: Scenario JSON path. If ``None``, the built-in default scenario is
            returned.

    Returns:
        ``(scenario_name, global_config, methods)``.

    Raises:
        ValueError: If a scenario contains an unknown method key.
    """

    if path is None:
        return "default_thesis_mode", GlobalConfig(), default_methods()
    payload = json.loads(path.read_text(encoding="utf-8"))
    globals_payload = payload.get("global", {})
    global_config = GlobalConfig(
        days=int(globals_payload.get("days", 365)),
        replications=int(globals_payload.get("replications", 50)),
        incoming_tasks_per_day=_as_float(globals_payload.get("incoming_tasks_per_day"), 5.0),
        seed=int(globals_payload.get("seed", 20260329)),
        governance_effectiveness_values=[float(v) for v in globals_payload.get("governance_effectiveness_values", [0.0, 0.1, 0.2, 0.3, 0.4])],
        developer_hourly_rate=_as_float(globals_payload.get("developer_hourly_rate"), 150.0),
        slowdown_per_debt=_as_float(globals_payload.get("slowdown_per_debt"), 0.03),
        paydown_trigger=_as_float(globals_payload.get("paydown_trigger"), 8.0),
        paydown_hours_if_triggered=_as_float(globals_payload.get("paydown_hours_if_triggered"), 2.0),
        paydown_engineers=_as_float(globals_payload.get("paydown_engineers"), 2.0),
        debt_paydown_hourly_rate=_as_float(globals_payload.get("debt_paydown_hourly_rate"), 250.0),
        paydown_per_engineer_hour=_as_float(globals_payload.get("paydown_per_engineer_hour", globals_payload.get("paydown_per_hour")), 0.10),
        manifestation_probability_per_day=_as_float(globals_payload.get("manifestation_probability_per_day"), 0.002),
        outage_probability_per_manifested_defect=_as_float(globals_payload.get("outage_probability_per_manifested_defect"), 0.35),
        mttd_hours_per_outage=_as_float(globals_payload.get("mttd_hours_per_outage", globals_payload.get("mean_mttd_hours")), 2.0),
        mttr_hours_per_outage=_as_float(globals_payload.get("mttr_hours_per_outage", globals_payload.get("mean_mttr_hours")), 6.0),
        incident_response_hours_distribution=str(globals_payload.get("incident_response_hours_distribution", "fixed")),
        incident_response_hours_median=_as_float(globals_payload.get("incident_response_hours_median"), 8.0),
        incident_response_hours_p90=_as_float(globals_payload.get("incident_response_hours_p90"), 24.0),
        incident_response_hours_max=_as_float(globals_payload.get("incident_response_hours_max"), 72.0),
        incident_response_engineers=_as_float(globals_payload.get("incident_response_engineers", globals_payload.get("incident_response_team_size")), 5.0),
        incident_response_hourly_rate=_as_float(globals_payload.get("incident_response_hourly_rate"), 300.0),
        outage_impact_cost_per_outage=_as_float(globals_payload.get("outage_impact_cost_per_outage"), 20_000.0),
        incidents_reduce_capacity=_as_bool(globals_payload.get("incidents_reduce_capacity"), False),
    )
    methods = default_methods()
    for method, overrides in payload.get("methods", {}).items():
        name = method.upper()
        if name not in methods:
            raise ValueError(f"Unknown method '{method}'. Expected one of: {', '.join(METHODS)}")
        current = methods[name]
        methods[name] = MethodConfig(
            base_delivery_capacity_per_day=_as_float(overrides.get("base_delivery_capacity_per_day"), current.base_delivery_capacity_per_day),
            defects_per_task=_as_float(overrides.get("defects_per_task"), current.defects_per_task),
            pre_release_detection_rate=_as_float(overrides.get("pre_release_detection_rate"), current.pre_release_detection_rate),
            debt_per_task=_as_float(overrides.get("debt_per_task"), current.debt_per_task),
            debt_per_escaped_defect=_as_float(overrides.get("debt_per_escaped_defect"), current.debt_per_escaped_defect),
            phase_hours={str(k).upper(): float(v) for k, v in overrides.get("phase_hours", current.phase_hours).items()},
            phase_path=[str(v).upper() for v in overrides.get("phase_path", current.phase_path or DEFAULT_PHASE_PATHS[name])],
            rework_entry_phase=str(overrides.get("rework_entry_phase", current.rework_entry_phase or DEFAULT_REWORK_ENTRY[name])).upper(),
        )
    return str(payload.get("name", path.stem)), global_config, methods


def default_methods() -> Dict[str, MethodConfig]:
    """Return baseline method assumptions used when scenarios omit overrides.

    These values are deliberately simple starting points, not calibrated claims.
    The sensitivity scripts vary the most important assumptions so that paper
    conclusions are framed as directional and threshold-based.
    """

    return {
        "WATERFALL": MethodConfig(4.1, 0.22, 0.72, 0.055, 0.14),
        "AGILE": MethodConfig(5.0, 0.25, 0.76, 0.075, 0.16),
        "PROMPT": MethodConfig(7.0, 0.42, 0.58, 0.105, 0.24),
        "AGENTIC": MethodConfig(6.4, 0.38, 0.64, 0.095, 0.22),
        "AUTOBAHN": MethodConfig(4.7, 0.24, 0.78, 0.060, 0.13),
    }


def run_scenario(
    scenario: str,
    global_config: GlobalConfig,
    methods: Dict[str, MethodConfig],
) -> List[DailyRecord]:
    """Run every configured method and replication for a scenario.

    Non-Autobahn methods are insensitive to ``governance_effectiveness``, so
    they are run once using the first governance value. Autobahn is run once per
    governance value to support break-even analysis.

    Returns:
        Flat list of daily records across all methods, replications, and
        Autobahn governance settings.
    """

    records: List[DailyRecord] = []
    for governance_effectiveness in global_config.governance_effectiveness_values:
        for replication in range(1, global_config.replications + 1):
            for method in METHODS:
                if method != "AUTOBAHN" and governance_effectiveness != global_config.governance_effectiveness_values[0]:
                    continue
                records.extend(
                    simulate_method(
                        scenario,
                        method,
                        global_config,
                        methods[method],
                        replication=replication,
                        governance_effectiveness=governance_effectiveness if method == "AUTOBAHN" else 0.0,
                    )
                )
    return records


def summarize_records(records: Iterable[DailyRecord]) -> List[Dict[str, Any]]:
    """Aggregate daily records into method-level summary metrics.

    Summary rows are grouped by ``(method, governance_effectiveness)``. Totals
    are averaged per replication so that a 100-replication run reports expected
    scenario-level quantities rather than raw sums across all replications.

    The output also includes deltas versus Agile for cost, outages, and ending
    debt. Those deltas are used in the narrative summary and governance
    break-even tables.
    """

    groups: Dict[tuple[str, float], List[DailyRecord]] = {}
    for record in records:
        groups.setdefault((record.method, record.governance_effectiveness), []).append(record)

    summaries: List[Dict[str, Any]] = []
    for (method, governance), rows in sorted(groups.items()):
        replication_count = len({row.replication for row in rows})
        final_rows = [row for row in rows if row.day == max(r.day for r in rows if r.replication == row.replication)]
        total_tasks = sum(row.tasks_completed for row in rows)
        total_escapes = sum(row.defects_escaped for row in rows)
        total_introduced = sum(row.defects_introduced for row in rows)
        total_manifested = sum(row.manifested_defects for row in rows)
        total_outages = sum(row.outages for row in rows)
        total_cost = sum(row.total_cost for row in rows)
        non_outage_tasks = max(0.0, total_tasks - total_outages)
        summary = {
            "method": method,
            "governance_effectiveness": governance,
            "replications": replication_count,
            "tasks_completed_total": total_tasks / replication_count,
            "tasks_completed_per_day": total_tasks / replication_count / max(1, max(row.day for row in rows)),
            "ending_backlog": sum(row.backlog for row in final_rows) / replication_count,
            "defects_introduced_total": total_introduced / replication_count,
            "defects_escaped_total": total_escapes / replication_count,
            "escape_rate_observed": total_escapes / total_introduced if total_introduced else 0.0,
            "latent_defects_end": sum(row.latent_defects for row in final_rows) / replication_count,
            "manifested_defects_total": total_manifested / replication_count,
            "outages_total": total_outages / replication_count,
            "outages_per_100_tasks": (total_outages / total_tasks * 100.0) if total_tasks else 0.0,
            "incident_response_hours_total": sum(row.incident_response_hours for row in rows) / replication_count,
            "incident_response_labor_hours_total": sum(row.incident_response_labor_hours for row in rows) / replication_count,
            "incident_response_hours_per_outage": (
                sum(row.incident_response_hours for row in rows) / total_outages
            ) if total_outages else 0.0,
            "incident_capacity_loss_tasks_total": sum(row.incident_capacity_loss_tasks for row in rows) / replication_count,
            "incident_capacity_loss_backlog_end": sum(row.incident_capacity_loss_backlog for row in final_rows) / replication_count,
            "gross_debt_added_total": sum(row.gross_debt_added for row in rows) / replication_count,
            "debt_removed_total": sum(row.debt_removed for row in rows) / replication_count,
            "ending_debt": sum(row.ending_debt for row in final_rows) / replication_count,
            "new_work_cost": sum(row.new_work_cost for row in rows) / replication_count,
            "rework_cost": sum(row.rework_cost for row in rows) / replication_count,
            "debt_paydown_cost": sum(row.debt_paydown_cost for row in rows) / replication_count,
            "incident_response_cost": sum(row.incident_response_cost for row in rows) / replication_count,
            "outage_impact_cost": sum(row.outage_impact_cost for row in rows) / replication_count,
            "total_cost": total_cost / replication_count,
            "cost_per_completed_task": total_cost / total_tasks if total_tasks else 0.0,
            "cost_per_non_outage_task": total_cost / non_outage_tasks if non_outage_tasks else 0.0,
        }
        summaries.append(summary)

    agile = next((row for row in summaries if row["method"] == "AGILE"), None)
    if agile:
        for row in summaries:
            row["delta_total_cost_vs_agile"] = row["total_cost"] - agile["total_cost"]
            row["delta_outages_vs_agile"] = row["outages_total"] - agile["outages_total"]
            row["delta_ending_debt_vs_agile"] = row["ending_debt"] - agile["ending_debt"]
    return summaries


def _write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    """Write dictionaries to CSV using the first row's keys as headers."""

    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _daily_rows(records: Iterable[DailyRecord]) -> List[Dict[str, Any]]:
    """Convert dataclass daily records into plain dictionaries for CSV output."""

    return [record.__dict__ for record in records]


def _fmt_money(value: float) -> str:
    return f"${value:,.0f}"


def _fmt_num(value: float) -> str:
    return f"{value:,.2f}"


def _best(rows: List[Dict[str, Any]], metric: str, *, reverse: bool = False) -> Dict[str, Any]:
    """Return the row with the minimum metric, or maximum when ``reverse`` is true."""

    return sorted(rows, key=lambda row: row[metric], reverse=reverse)[0]


def _break_even(rows: List[Dict[str, Any]], metric: str) -> Optional[float]:
    """Return the smallest Autobahn governance value where a delta is non-positive."""

    candidates = [
        row for row in rows
        if row["method"] == "AUTOBAHN" and row.get(metric, float("inf")) <= 0
    ]
    if not candidates:
        return None
    return min(row["governance_effectiveness"] for row in candidates)


def _annual_manifestation_probability(global_config: GlobalConfig) -> float:
    """Return full-horizon manifestation probability for a day-1 latent defect."""

    return 1.0 - ((1.0 - global_config.manifestation_probability_per_day) ** global_config.days)


def _annual_outage_probability_for_full_horizon(global_config: GlobalConfig) -> float:
    """Return full-horizon outage probability for a day-1 latent defect."""

    return _annual_manifestation_probability(global_config) * global_config.outage_probability_per_manifested_defect


def build_summary_markdown(
    scenario: str,
    global_config: GlobalConfig,
    summaries: List[Dict[str, Any]],
) -> str:
    """Build a human-readable run summary suitable for paper analysis.

    The markdown summary intentionally distinguishes:

    * throughput from cost,
    * escaped defects from manifested defects,
    * manifested defects from outages,
    * engineering response labor from business outage impact, and
    * assumed Autobahn governance levels from observed break-even thresholds.
    """

    primary_rows = _primary_story_rows(global_config, summaries)
    cost_winner = _best(primary_rows, "total_cost")
    throughput_winner = _best(primary_rows, "tasks_completed_total", reverse=True)
    debt_winner = _best(primary_rows, "ending_debt")
    escape_winner = _best(primary_rows, "defects_escaped_total")
    outage_winner = _best(primary_rows, "outages_total")
    cost_break_even = _break_even(summaries, "delta_total_cost_vs_agile")
    outage_break_even = _break_even(summaries, "delta_outages_vs_agile")
    debt_break_even = _break_even(summaries, "delta_ending_debt_vs_agile")
    total_escapes = sum(row["defects_escaped_total"] for row in primary_rows)
    total_manifested = sum(row["manifested_defects_total"] for row in primary_rows)
    total_outages = sum(row["outages_total"] for row in primary_rows)
    manifestation_share = total_manifested / total_escapes if total_escapes else 0.0
    outage_share = total_outages / total_escapes if total_escapes else 0.0
    annual_manifestation = _annual_manifestation_probability(global_config)
    annual_outage = _annual_outage_probability_for_full_horizon(global_config)

    lines = [
        "# Thesis Mode Run Summary",
        "",
        "## Simulation Setup",
        "",
        f"- Scenario: `{scenario}`",
        f"- Days: `{global_config.days}`",
        f"- Replications: `{global_config.replications}`",
        f"- Incoming tasks per day: `{global_config.incoming_tasks_per_day}`",
        f"- Seed: `{global_config.seed}`",
        f"- Daily latent-defect manifestation probability: `{global_config.manifestation_probability_per_day:.3%}`",
        f"- Outage probability per manifested defect: `{global_config.outage_probability_per_manifested_defect:.1%}`",
        f"- Implied full-horizon manifestation probability for a latent defect present from day 1: `{annual_manifestation:.1%}`",
        f"- Implied full-horizon outage probability for a latent defect present from day 1: `{annual_outage:.1%}`",
        f"- Incident response hours distribution: `{_incident_response_distribution_label(global_config)}`",
        f"- Response team: `{global_config.incident_response_engineers:.1f}` engineers at `{_fmt_money(global_config.incident_response_hourly_rate)}` per hour",
        f"- Outage impact cost: `{_fmt_money(global_config.outage_impact_cost_per_outage)}` per outage",
        f"- Incidents reduce delivery capacity: `{'yes' if global_config.incidents_reduce_capacity else 'no'}`",
        f"- Debt paydown: `{global_config.paydown_engineers:.1f}` engineers for `{global_config.paydown_hours_if_triggered:.1f}` hours at `{_fmt_money(global_config.debt_paydown_hourly_rate)}` per hour once debt reaches `{global_config.paydown_trigger:.1f}`",
        f"- Debt removed per triggered paydown day: `{global_config.paydown_engineers * global_config.paydown_hours_if_triggered * global_config.paydown_per_engineer_hour:.2f}` units",
        f"- Governance effectiveness sweep: `{', '.join(f'{value:.0%}' for value in global_config.governance_effectiveness_values)}`",
        "",
        "## Headline Findings",
        "",
        f"- Lowest total cost: `{cost_winner['method']}` at `{_fmt_money(cost_winner['total_cost'])}`.",
        f"- Highest throughput: `{throughput_winner['method']}` at `{throughput_winner['tasks_completed_total']:.1f}` completed tasks.",
        f"- Lowest ending debt: `{debt_winner['method']}` at `{debt_winner['ending_debt']:.2f}` debt units.",
        f"- Fewest escaped defects: `{escape_winner['method']}` at `{escape_winner['defects_escaped_total']:.1f}` escaped defects.",
        f"- Fewest outages: `{outage_winner['method']}` at `{outage_winner['outages_total']:.1f}` outages.",
        "",
        "## Interpretation",
        "",
        "This model separates escaped defects from production outages. An escaped defect first becomes a latent defect in the codebase. Each day, a latent defect may manifest in production. Only some manifested defects become outages.",
        "",
        "Outage cost has two parts. Engineering response labor is charged for sampled incident response hours because senior engineers are assumed to be engaged during detection and repair. Business impact is modeled as a fixed cost per outage.",
        "",
        "When incident capacity reduction is enabled, the same sampled response labor also reduces later delivery capacity. Response labor is converted into task-equivalent capacity using the method's new-work hours per task, then deducted from subsequent delivery days until the response burden is absorbed.",
        "",
        f"The configured daily manifestation probability implies that a latent defect present from day 1 has about a `{annual_manifestation:.1%}` chance to manifest during this `{global_config.days}`-day horizon. Multiplying by the `{global_config.outage_probability_per_manifested_defect:.1%}` outage probability per manifested defect gives about a `{annual_outage:.1%}` full-horizon outage probability for a latent defect present from day 1.",
        "",
        f"The observed rate can be lower than that full-horizon figure because many defects are introduced later in the simulation. In this run, about `{manifestation_share:.1%}` of escaped defects manifested during the horizon, and about `{outage_share:.1%}` of escaped defects became outages. The remaining escaped defects stayed latent at the end of the simulated period.",
        "",
        "Technical debt affects the story through future throughput. Completed tasks and escaped defects add debt; debt paydown removes some debt; remaining debt slows later delivery capacity. Paydown is intentionally expensive in this model because it consumes a dedicated senior engineering team.",
        "",
        "## Autobahn Break-Even",
        "",
        f"- Total-cost break-even vs `AGILE`: `{_format_break_even(cost_break_even)}`.",
        f"- Outage break-even vs `AGILE`: `{_format_break_even(outage_break_even)}`.",
        f"- Ending-debt break-even vs `AGILE`: `{_format_break_even(debt_break_even)}`.",
        "",
        "The governance sweep should be read as a threshold analysis, not as an assumed fixed Autobahn advantage.",
        "",
        "## Method Summary",
        "",
        "| Method | Gov. Effectiveness | Tasks | Escapes | Latent End | Manifested | Outages | Ending Debt | Total Cost | Cost/Task |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in primary_rows:
        lines.append(
            f"| `{row['method']}` | {row['governance_effectiveness']:.0%} | "
            f"{row['tasks_completed_total']:.1f} | {row['defects_escaped_total']:.1f} | "
            f"{row['latent_defects_end']:.1f} | {row['manifested_defects_total']:.1f} | "
            f"{row['outages_total']:.1f} | {row['ending_debt']:.2f} | "
            f"{_fmt_money(row['total_cost'])} | {_fmt_money(row['cost_per_completed_task'])} |"
        )
    lines.extend([
        "",
        "## Governance Sweep Vs Agile",
        "",
        "| Governance Effectiveness | Cost Delta | Outage Delta | Debt Delta |",
        "|---:|---:|---:|---:|",
    ])
    for row in summaries:
        if row["method"] == "AUTOBAHN":
            lines.append(
                f"| {row['governance_effectiveness']:.0%} | "
                f"{_fmt_money(row['delta_total_cost_vs_agile'])} | "
                f"{row['delta_outages_vs_agile']:.2f} | "
                f"{row['delta_ending_debt_vs_agile']:.2f} |"
            )
    lines.extend([
        "",
        "## Story Prompts",
        "",
        f"- Raw throughput favors `{throughput_winner['method']}`, while lowest total cost favors `{cost_winner['method']}`.",
        "- Escaped defects are not outages; they are latent production/codebase risk.",
        "- Latent defects explain why some quality failures do not create immediate incidents.",
        "- Outage impact cost is separate from engineering response labor.",
        "- Governance effectiveness is the key sensitivity for Autobahn, so the strongest claim is the break-even threshold.",
        "",
    ])
    return "\n".join(lines)


def _primary_story_rows(global_config: GlobalConfig, summaries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return rows used for headline comparisons.

    All non-Autobahn methods are included once. Autobahn is represented by the
    highest configured governance value because the lower values are primarily
    for threshold analysis.
    """

    governance_value = global_config.governance_effectiveness_values[-1]
    return [
        row for row in summaries
        if row["method"] != "AUTOBAHN" or row["governance_effectiveness"] == governance_value
    ]


def print_story(
    scenario: str,
    global_config: GlobalConfig,
    summaries: List[Dict[str, Any]],
    *,
    verbose_story: bool = False,
) -> None:
    """Print the same core interpretation as the markdown summary to stdout."""

    primary_rows = _primary_story_rows(global_config, summaries)
    print("Simulation setup")
    print(f"- Scenario: {scenario}")
    print(f"- Days: {global_config.days}")
    print(f"- Replications: {global_config.replications}")
    print(f"- Incoming tasks/day: {global_config.incoming_tasks_per_day}")
    print(f"- Seed: {global_config.seed}")
    print(f"- Latent defect daily manifestation probability: {global_config.manifestation_probability_per_day:.2%}")
    print(f"- Outage probability per manifested defect: {global_config.outage_probability_per_manifested_defect:.2%}")
    print(f"- Full-horizon manifestation probability for day-1 latent defect: {_annual_manifestation_probability(global_config):.2%}")
    print(f"- Full-horizon outage probability for day-1 latent defect: {_annual_outage_probability_for_full_horizon(global_config):.2%}")
    print(f"- Incident response hours distribution: {_incident_response_distribution_label(global_config)}")
    print(f"- Response labor: {global_config.incident_response_engineers:.1f} engineers at {_fmt_money(global_config.incident_response_hourly_rate)}/hour")
    print(f"- Outage impact cost: {_fmt_money(global_config.outage_impact_cost_per_outage)} per outage")
    print(f"- Incidents reduce delivery capacity: {'yes' if global_config.incidents_reduce_capacity else 'no'}")
    print(
        "- Debt paydown: "
        f"{global_config.paydown_engineers:.1f} engineers * {global_config.paydown_hours_if_triggered:.1f}h "
        f"* {_fmt_money(global_config.debt_paydown_hourly_rate)}/hour, removing "
        f"{global_config.paydown_engineers * global_config.paydown_hours_if_triggered * global_config.paydown_per_engineer_hour:.2f} debt units when triggered"
    )
    print(f"- Governance effectiveness sweep: {', '.join(f'{v:.0%}' for v in global_config.governance_effectiveness_values)}")

    print("\nHeadline comparison")
    print(f"- Lowest total cost: {_best(primary_rows, 'total_cost')['method']} ({_fmt_money(_best(primary_rows, 'total_cost')['total_cost'])})")
    print(f"- Highest throughput: {_best(primary_rows, 'tasks_completed_total', reverse=True)['method']} ({_fmt_num(_best(primary_rows, 'tasks_completed_total', reverse=True)['tasks_completed_total'])} tasks)")
    print(f"- Lowest ending debt: {_best(primary_rows, 'ending_debt')['method']} ({_fmt_num(_best(primary_rows, 'ending_debt')['ending_debt'])})")
    print(f"- Fewest escaped defects: {_best(primary_rows, 'defects_escaped_total')['method']} ({_fmt_num(_best(primary_rows, 'defects_escaped_total')['defects_escaped_total'])})")
    print(f"- Fewest outages: {_best(primary_rows, 'outages_total')['method']} ({_fmt_num(_best(primary_rows, 'outages_total')['outages_total'])})")

    print("\nMethod summary")
    print("method     gov_eff  tasks    escapes  latent   manifested  outages  debt    total_cost  cost/task")
    for row in primary_rows:
        print(
            f"{row['method']:<10} {row['governance_effectiveness']:>6.0%} "
            f"{row['tasks_completed_total']:>7.1f} {row['defects_escaped_total']:>8.1f} "
            f"{row['latent_defects_end']:>7.1f} {row['manifested_defects_total']:>10.1f} "
            f"{row['outages_total']:>7.1f} {row['ending_debt']:>7.1f} "
            f"{_fmt_money(row['total_cost']):>11} {_fmt_money(row['cost_per_completed_task']):>10}"
        )

    cost_break_even = _break_even(summaries, "delta_total_cost_vs_agile")
    outage_break_even = _break_even(summaries, "delta_outages_vs_agile")
    debt_break_even = _break_even(summaries, "delta_ending_debt_vs_agile")
    print("\nAutobahn break-even")
    print(f"- Versus AGILE, Autobahn breaks even on total cost at {_format_break_even(cost_break_even)}.")
    print(f"- Versus AGILE, Autobahn produces fewer outages at {_format_break_even(outage_break_even)}.")
    print(f"- Versus AGILE, Autobahn produces lower ending debt at {_format_break_even(debt_break_even)}.")

    total_escapes = sum(row["defects_escaped_total"] for row in primary_rows)
    total_outages = sum(row["outages_total"] for row in primary_rows)
    outage_share = total_outages / total_escapes if total_escapes else 0.0
    print("\nStory prompts")
    print(f"- Raw throughput favors {_best(primary_rows, 'tasks_completed_total', reverse=True)['method']}, while lowest total cost favors {_best(primary_rows, 'total_cost')['method']}.")
    print(f"- Escaped defects first become latent defects; about {outage_share:.1%} of escaped defects produced outages in this run.")
    print(f"- A day-1 latent defect has about {_annual_outage_probability_for_full_horizon(global_config):.1%} outage probability over this horizon under the configured assumptions.")
    print("- Latent defects matter because some production defects stay dormant rather than failing immediately.")
    print("- Debt changes later-period delivery because accumulated debt reduces effective daily capacity.")
    print("- The key sensitivity is governance effectiveness, not an assumed fixed Autobahn advantage.")

    print("\nGovernance sweep vs AGILE")
    print("gov_eff  cost_delta     outage_delta  debt_delta")
    for row in summaries:
        if row["method"] == "AUTOBAHN":
            print(
                f"{row['governance_effectiveness']:>6.0%} "
                f"{_fmt_money(row['delta_total_cost_vs_agile']):>13} "
                f"{row['delta_outages_vs_agile']:>13.2f} "
                f"{row['delta_ending_debt_vs_agile']:>10.2f}"
            )

    if verbose_story:
        print("\nVerbose method notes")
        for row in primary_rows:
            buckets = {
                "new work": row["new_work_cost"],
                "rework": row["rework_cost"],
                "debt paydown": row["debt_paydown_cost"],
                "incident response": row["incident_response_cost"],
                "outage impact": row["outage_impact_cost"],
            }
            largest = max(buckets, key=buckets.get)
            print(
                f"- {row['method']} completed {row['tasks_completed_total']:.1f} tasks, "
                f"escaped {row['defects_escaped_total']:.1f} defects, carried "
                f"{row['latent_defects_end']:.1f} latent defects at horizon end, and generated "
                f"{row['outages_total']:.1f} outages. Total cost was {_fmt_money(row['total_cost'])}, "
                f"driven mostly by {largest}."
            )


def _format_break_even(value: Optional[float]) -> str:
    """Format a governance threshold for narrative output."""

    return "not reached in this governance sweep" if value is None else f"{value:.0%} governance effectiveness"


def _incident_response_distribution_label(global_config: GlobalConfig) -> str:
    """Return a compact label describing the configured incident duration model."""

    distribution = global_config.incident_response_hours_distribution.strip().lower()
    if distribution in {"", "fixed", "deterministic"}:
        return (
            f"fixed {global_config.mttd_hours_per_outage + global_config.mttr_hours_per_outage:.1f}h "
            f"(MTTD {global_config.mttd_hours_per_outage:.1f}h + MTTR {global_config.mttr_hours_per_outage:.1f}h)"
        )
    if distribution == "lognormal":
        return (
            f"lognormal median {global_config.incident_response_hours_median:.1f}h, "
            f"p90 {global_config.incident_response_hours_p90:.1f}h, "
            f"cap {global_config.incident_response_hours_max:.1f}h"
        )
    if distribution == "triangular":
        return (
            f"triangular min {global_config.mttd_hours_per_outage:.1f}h, "
            f"mode {global_config.incident_response_hours_median:.1f}h, "
            f"max {global_config.incident_response_hours_max:.1f}h"
        )
    return distribution


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser for direct module execution."""

    parser = argparse.ArgumentParser(description="Run the simple thesis-mode software process simulation.")
    parser.add_argument("--scenario", type=str, default=None, help="Scenario JSON path.")
    parser.add_argument("--output-dir", type=str, default="outputs/thesis_mode", help="Directory for CSV outputs.")
    parser.add_argument("--days", type=int, default=None, help="Override simulation days.")
    parser.add_argument("--replications", type=int, default=None, help="Override replication count.")
    parser.add_argument("--seed", type=int, default=None, help="Override base seed.")
    parser.add_argument("--verbose-story", action="store_true", help="Print one narrative note per method.")
    return parser


def run_from_args(args: argparse.Namespace) -> List[Dict[str, Any]]:
    """Run the simulator from parsed CLI arguments and write standard outputs.

    Standard outputs:

    * ``daily_records.csv``: one row per simulated day/method/replication.
    * ``summary_by_method.csv``: aggregated method-level metrics.
    * ``run_summary.md``: narrative interpretation of the run.
    * ``resolved_scenario.json``: fully resolved configuration used by the run.
    """

    scenario, global_config, methods = load_scenario(Path(args.scenario) if args.scenario else None)
    if args.days is not None:
        global_config.days = args.days
    if args.replications is not None:
        global_config.replications = args.replications
    if args.seed is not None:
        global_config.seed = args.seed

    records = run_scenario(scenario, global_config, methods)
    summaries = summarize_records(records)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(output_dir / "daily_records.csv", _daily_rows(records))
    _write_csv(output_dir / "summary_by_method.csv", summaries)
    (output_dir / "run_summary.md").write_text(
        build_summary_markdown(scenario, global_config, summaries),
        encoding="utf-8",
    )
    (output_dir / "resolved_scenario.json").write_text(
        json.dumps(
            {
                "scenario": scenario,
                "global": global_config.__dict__,
                "methods": {name: config.__dict__ for name, config in methods.items()},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print_story(scenario, global_config, summaries, verbose_story=args.verbose_story)
    print(f"\nOutputs written to: {output_dir.resolve()}")
    return summaries


def main() -> None:
    """CLI entry point."""

    run_from_args(build_parser().parse_args())


if __name__ == "__main__":
    main()
