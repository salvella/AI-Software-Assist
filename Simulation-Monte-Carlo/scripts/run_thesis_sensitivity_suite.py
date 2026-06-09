"""Run thesis sensitivity suites one at a time or as one long batch.

This script generates scenario variants in Python, runs thesis-mode simulations,
writes per-run outputs, optionally plots PM triangles, and writes aggregate
"long" CSV files across every executed run.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from software_process_sim.thesis_mode import (  # noqa: E402
    DEFAULT_PHASE_HOURS,
    DEFAULT_PHASE_PATHS,
    METHODS,
    build_summary_markdown,
    load_scenario,
    run_scenario,
    summarize_records,
)

from plot_pm_triangle import write_outputs as write_pm_triangle_outputs  # noqa: E402
from thesis_capacity import DEFAULT_LABOR_HOURS_PER_DAY, apply_fixed_labor_capacity_to_payload  # noqa: E402


DEFAULT_SCENARIO = Path("scenarios/thesis_mode_365d_20_incoming.json")
DEFAULT_ALL_SUITES = [
    "baseline",
    "labor_budget",
    "autobahn_defects",
    "process_hours",
    "prompt_detection",
    "agentic_detection",
    "manifestation_probability",
    "outage_probability",
    "incident_response_hours",
    "debt_slowdown",
]

SUITES: dict[str, dict[str, Any]] = {
    "baseline": {
        "description": "Baseline scenario under fixed-labor Monte Carlo capacity.",
        "param": None,
        "values": ["baseline"],
    },
    "labor_budget": {
        "description": "Shared labor-hours-per-day budget used to derive capacity.",
        "param": "labor_hours_per_day",
        "values": [24.0, 32.0, 40.0],
    },
    "autobahn_defects": {
        "description": "Autobahn defects introduced per completed task.",
        "param": "methods.AUTOBAHN.defects_per_task",
        "values": [0.20, 0.24, 0.28, 0.32],
    },
    "process_hours": {
        "description": "Scaled process-step hour profiles.",
        "param": "process_hours_profile",
        "values": ["current", "low_range", "mid_range", "high_range"],
    },
    "prompt_detection": {
        "description": "Prompt pre-release detection rate.",
        "param": "methods.PROMPT.pre_release_detection_rate",
        "values": [0.58, 0.68, 0.78],
    },
    "agentic_detection": {
        "description": "Agentic pre-release detection rate.",
        "values": [0.64, 0.74, 0.84],
        "param": "methods.AGENTIC.pre_release_detection_rate",
    },
    "manifestation_probability": {
        "description": "Daily latent-defect manifestation probability.",
        "param": "global.manifestation_probability_per_day",
        "values": [0.0005, 0.001, 0.002],
    },
    "outage_probability": {
        "description": "Outage probability per manifested defect.",
        "param": "global.outage_probability_per_manifested_defect",
        "values": [0.10, 0.20, 0.35],
    },
    "incident_response_hours": {
        "description": "P90 incident response duration for the lognormal response-hours distribution.",
        "param": "global.incident_response_hours_p90",
        "values": [12.0, 24.0, 48.0],
    },
    "debt_slowdown": {
        "description": "Delivery slowdown per debt unit.",
        "param": "global.slowdown_per_debt",
        "values": [0.01, 0.03, 0.05],
    },
}

PROCESS_HOUR_PROFILES: dict[str, dict[str, float]] = {
    "current": {},
    "low_range": {
        "PROMPT": 1.10,
        "AGENTIC": 2.00,
        "AGILE": 2.50,
        "AUTOBAHN": 3.00,
        "WATERFALL": 5.00,
    },
    "mid_range": {
        "PROMPT": 1.45,
        "AGENTIC": 2.40,
        "AGILE": 3.00,
        "AUTOBAHN": 3.50,
        "WATERFALL": 6.00,
    },
    "high_range": {
        "PROMPT": 1.60,
        "AGENTIC": 2.80,
        "AGILE": 3.50,
        "AUTOBAHN": 4.00,
        "WATERFALL": 7.00,
    },
}


def _log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def _json_ready(value: Any) -> Any:
    if hasattr(value, "__dict__"):
        return _json_ready(value.__dict__)
    if isinstance(value, dict):
        return {key: _json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_ready(item) for item in value]
    return value


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _load_payload(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _set_nested(payload: dict[str, Any], dotted_path: str, value: Any) -> None:
    target: Any = payload
    parts = dotted_path.split(".")
    for part in parts[:-1]:
        target = target[part]
    target[parts[-1]] = value


def _phase_path_for(method: str, method_payload: dict[str, Any]) -> list[str]:
    return [str(phase).upper() for phase in method_payload.get("phase_path", DEFAULT_PHASE_PATHS[method])]


def _phase_hours_for(method_payload: dict[str, Any]) -> dict[str, float]:
    hours = dict(DEFAULT_PHASE_HOURS)
    hours.update({str(key).upper(): float(value) for key, value in method_payload.get("phase_hours", {}).items()})
    return hours


def _scale_process_hours(payload: dict[str, Any], profile_name: str) -> None:
    targets = PROCESS_HOUR_PROFILES[profile_name]
    if not targets:
        return
    for method, target_total_hours in targets.items():
        method_payload = payload["methods"][method]
        phase_path = _phase_path_for(method, method_payload)
        phase_hours = _phase_hours_for(method_payload)
        current_total = sum(phase_hours[phase] for phase in phase_path)
        if current_total <= 0:
            raise ValueError(f"{method} has non-positive process hours.")
        scale = target_total_hours / current_total
        updated_hours = dict(method_payload.get("phase_hours", {}))
        for phase in phase_path:
            updated_hours[phase] = phase_hours[phase] * scale
        method_payload["phase_hours"] = updated_hours
        method_payload["phase_path"] = phase_path


def _variant_payload(
    scenario_path: Path,
    suite_name: str,
    suite: dict[str, Any],
    value: Any,
    *,
    labor_hours_per_day: float,
) -> tuple[dict[str, Any], float]:
    payload = _load_payload(scenario_path)
    payload["name"] = f"{payload.get('name', scenario_path.stem)}__{suite_name}__{_value_slug(value)}"
    param = suite["param"]
    run_labor_hours = float(value) if param == "labor_hours_per_day" else labor_hours_per_day
    if param == "process_hours_profile":
        _scale_process_hours(payload, str(value))
        payload.setdefault("metadata", {})["process_hours_profile"] = value
    elif param is not None and param != "labor_hours_per_day":
        _set_nested(payload, param, value)
    payload = apply_fixed_labor_capacity_to_payload(payload, run_labor_hours)
    return payload, run_labor_hours


def _value_slug(value: Any) -> str:
    return str(value).replace(".", "p").replace("-", "neg_")


def _selected_suites(values: list[str]) -> list[str]:
    if not values or values == ["all"]:
        return list(DEFAULT_ALL_SUITES)
    selected: list[str] = []
    for value in values:
        if value == "all":
            selected.extend(name for name in DEFAULT_ALL_SUITES if name not in selected)
        elif value in SUITES:
            selected.append(value)
        else:
            raise ValueError(f"Unknown suite '{value}'. Choose from: {', '.join(SUITES)} or all.")
    return selected


def _write_run_outputs(
    *,
    run_dir: Path,
    scenario_name: str,
    suite_name: str,
    suite: dict[str, Any],
    value: Any,
    scenario_path: Path,
    global_config: Any,
    methods: dict[str, Any],
    summaries: list[dict[str, Any]],
    records: list[Any],
    write_daily: bool,
    labor_hours_per_day: float,
) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(run_dir / "summary_by_method.csv", summaries)
    (run_dir / "run_summary.md").write_text(build_summary_markdown(scenario_name, global_config, summaries), encoding="utf-8")
    (run_dir / "resolved_scenario.json").write_text(
        json.dumps(
            {
                "scenario": scenario_name,
                "source_scenario": str(scenario_path),
                "suite": suite_name,
                "parameter": suite["param"],
                "value": value,
                "global": _json_ready(global_config),
                "methods": {name: _json_ready(config) for name, config in methods.items()},
                "capacity_model": "fixed_labor_hours",
                "labor_hours_per_day": labor_hours_per_day,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    if write_daily:
        _write_csv(run_dir / "daily_records.csv", [record.__dict__ for record in records])


def _annotate_rows(
    rows: list[dict[str, Any]],
    *,
    run_name: str,
    suite_name: str,
    suite: dict[str, Any],
    value: Any,
    scenario_path: Path,
    run_dir: Path,
    labor_hours_per_day: float,
) -> list[dict[str, Any]]:
    annotated = []
    for row in rows:
        copy = dict(row)
        copy.update(
            {
                "run_name": run_name,
                "suite": suite_name,
                "parameter": suite["param"] or "baseline",
                "value": value,
                "source_scenario": str(scenario_path),
                "run_dir": str(run_dir),
                "capacity_model": "fixed_labor_hours",
                "labor_hours_per_day": labor_hours_per_day,
            }
        )
        annotated.append(copy)
    return annotated


def run_suite(args: argparse.Namespace) -> tuple[pd.DataFrame, pd.DataFrame]:
    scenario_path = args.scenario
    output_root = args.output_root.resolve()
    suite_names = _selected_suites(args.suite)
    all_summary_rows: list[dict[str, Any]] = []
    primary_rows: list[dict[str, Any]] = []
    total_runs = sum(len(SUITES[name]["values"]) for name in suite_names)
    run_counter = 0

    _log(f"Scenario: {scenario_path}")
    _log(f"Suites: {', '.join(suite_names)}")
    _log(f"Replications: {args.replications}")
    _log("Capacity mode: fixed-labor Monte Carlo")
    _log(f"Default labor-hours/day: {args.labor_hours_per_day:g}")
    _log(f"Output root: {output_root}")
    _log(f"Planned runs: {total_runs}")

    batch_started = time.monotonic()
    for suite_name in suite_names:
        suite = SUITES[suite_name]
        _log(f"Starting suite: {suite_name} ({suite['description']})")
        for value in suite["values"]:
            run_counter += 1
            run_started = time.monotonic()
            payload, run_labor_hours = _variant_payload(
                scenario_path,
                suite_name,
                suite,
                value,
                labor_hours_per_day=args.labor_hours_per_day,
            )
            variant_dir = output_root / "_scenario_variants" / suite_name
            variant_dir.mkdir(parents=True, exist_ok=True)
            variant_path = variant_dir / f"{payload['name']}.json"
            variant_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

            scenario_name, global_config, methods = load_scenario(variant_path)
            global_config.replications = args.replications
            if args.days is not None:
                global_config.days = args.days
            if args.seed is not None:
                global_config.seed = args.seed

            run_name = f"{suite_name}__{_value_slug(value)}"
            run_dir = output_root / "runs" / suite_name / f"value_{_value_slug(value)}"
            _log(
                f"Run {run_counter}/{total_runs}: {run_name} "
                f"({global_config.days} days, {global_config.replications} replications)"
            )
            records = run_scenario(scenario_name, global_config, methods)
            _log(f"Completed simulation: {len(records):,} daily records")
            summaries = summarize_records(records)
            _write_run_outputs(
                run_dir=run_dir,
                scenario_name=scenario_name,
                suite_name=suite_name,
                suite=suite,
                value=value,
                scenario_path=scenario_path,
                global_config=global_config,
                methods=methods,
                summaries=summaries,
                records=records,
                write_daily=args.write_daily,
                labor_hours_per_day=run_labor_hours,
            )
            _log(f"Wrote run outputs: {run_dir}")

            annotated = _annotate_rows(
                summaries,
                run_name=run_name,
                suite_name=suite_name,
                suite=suite,
                value=value,
                scenario_path=scenario_path,
                run_dir=run_dir,
                labor_hours_per_day=run_labor_hours,
            )
            all_summary_rows.extend(annotated)
            max_governance = global_config.governance_effectiveness_values[-1]
            primary_rows.extend(
                row for row in annotated
                if row["method"] != "AUTOBAHN" or row["governance_effectiveness"] == max_governance
            )

            if args.plot:
                plot_dir = output_root / "pm_triangle" / suite_name / f"value_{_value_slug(value)}"
                write_pm_triangle_outputs(run_dir / "summary_by_method.csv", plot_dir, args.governance, f"PM Triangle: {run_name}", args.score_mode)

            _log(f"Finished {run_name} in {time.monotonic() - run_started:.1f}s")

    output_root.mkdir(parents=True, exist_ok=True)
    all_summary = pd.DataFrame(all_summary_rows)
    primary = pd.DataFrame(primary_rows)
    all_summary.to_csv(output_root / "all_summary_by_method_long.csv", index=False)
    primary.to_csv(output_root / "primary_story_rows_long.csv", index=False)
    _write_readme(output_root, scenario_path, suite_names, args, total_runs)
    _log(f"Wrote aggregate summaries: {output_root}")
    _log(f"Completed all suites in {(time.monotonic() - batch_started) / 60.0:.1f} minutes")
    return all_summary, primary


def _write_readme(output_root: Path, scenario_path: Path, suite_names: list[str], args: argparse.Namespace, total_runs: int) -> None:
    lines = [
        "# Thesis Sensitivity Suite Outputs",
        "",
        f"- Source scenario: `{scenario_path}`",
        f"- Suites: `{', '.join(suite_names)}`",
        f"- Planned runs: `{total_runs}`",
        f"- Replications: `{args.replications}`",
        f"- Days override: `{args.days if args.days is not None else 'scenario default'}`",
        f"- Seed override: `{args.seed if args.seed is not None else 'scenario default'}`",
        f"- PM triangle plotting: `{'yes' if args.plot else 'no'}`",
        "- Capacity mode: `fixed_labor_hours`",
        f"- Labor-hours/day: `{args.labor_hours_per_day}`",
        "",
        "## Aggregate Files",
        "",
        "- `all_summary_by_method_long.csv`: every method/governance row for every run.",
        "- `primary_story_rows_long.csv`: one row per non-Autobahn method plus max-governance Autobahn for every run.",
        "- `runs/<suite>/value_<value>/summary_by_method.csv`: per-run full summary.",
        "- `runs/<suite>/value_<value>/run_summary.md`: per-run narrative summary.",
        "- `_scenario_variants/<suite>/*.json`: generated scenario variant inputs.",
        "",
        "## Suites",
        "",
    ]
    for suite_name in suite_names:
        suite = SUITES[suite_name]
        lines.append(f"- `{suite_name}`: {suite['description']} Values: `{', '.join(str(value) for value in suite['values'])}`")
    lines.append("")
    (output_root / "README.md").write_text("\n".join(lines), encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", type=Path, default=DEFAULT_SCENARIO)
    parser.add_argument("--suite", action="append", default=None, help=f"Suite to run. Repeatable. Choices: {', '.join(SUITES)} or all.")
    parser.add_argument("--replications", type=int, default=100)
    parser.add_argument("--days", type=int, default=None, help="Override scenario days for smoke tests.")
    parser.add_argument("--seed", type=int, default=None, help="Override scenario seed.")
    parser.add_argument("--output-root", type=Path, default=Path("outputs/thesis_sensitivity_suite"))
    parser.add_argument("--plot", action="store_true", help="Generate PM triangle plots for every run.")
    parser.add_argument("--governance", default="max", help="Autobahn governance selection for PM triangle plots.")
    parser.add_argument("--score-mode", choices=["ratio", "minmax"], default="ratio")
    parser.add_argument("--write-daily", action="store_true", help="Write daily_records.csv for each run. This can be large.")
    parser.add_argument("--labor-hours-per-day", type=float, default=DEFAULT_LABOR_HOURS_PER_DAY)
    return parser


def main() -> None:
    summary, primary = run_suite(build_parser().parse_args())
    _log(f"Final row counts: all_summary={len(summary)}, primary={len(primary)}")


if __name__ == "__main__":
    main()
