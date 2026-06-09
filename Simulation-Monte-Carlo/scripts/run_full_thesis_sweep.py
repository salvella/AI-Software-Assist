"""Run thesis sensitivity suites across multiple horizons and task rates.

This orchestrates repeated calls to ``run_thesis_sensitivity_suite.py`` and
optionally combines each scenario's long CSV outputs into one cross-scenario
set of aggregate files.
"""

from __future__ import annotations

import argparse
import csv
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from run_thesis_sensitivity_suite import DEFAULT_ALL_SUITES, SUITES  # noqa: E402


DEFAULT_SCENARIOS = [(365, 20), (730, 30)]


def _log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def _format_duration(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def _scenario_path(days: int, task_rate: int) -> Path:
    return Path(f"scenarios/thesis_mode_{days}d_{task_rate}_incoming.json")


def _selected_suites(values: list[str] | None) -> list[str]:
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


def _run_count_for_suites(suite_names: list[str]) -> int:
    return sum(len(SUITES[name]["values"]) for name in suite_names)


def _build_runs(args: argparse.Namespace, suite_names: list[str]) -> list[dict[str, Any]]:
    runs = []
    scenario_pairs = list(DEFAULT_SCENARIOS) if not args.scenario else [_parse_scenario(value) for value in args.scenario]
    for days, task_rate in scenario_pairs:
        scenario_path = _scenario_path(days, task_rate)
        if not scenario_path.exists():
            raise FileNotFoundError(f"Missing scenario file: {scenario_path}")
        scenario_id = f"{days}d_{task_rate}_incoming"
        output_root = args.output_root / f"thesis_sensitivity_suite_{scenario_id}_{args.replications}"
        runs.append(
            {
                "days": days,
                "task_rate": task_rate,
                "scenario_path": scenario_path,
                "scenario_id": scenario_id,
                "output_root": output_root,
                "suite_runs": _run_count_for_suites(suite_names),
            }
        )
    return runs


def _parse_scenario(value: str) -> tuple[int, int]:
    normalized = value.lower().replace("d", "").replace("_incoming", "").replace("tasks", "").replace("task", "")
    for separator in ("x", ":", ",", "_", "-"):
        if separator in normalized:
            left, right = normalized.split(separator, 1)
            return int(left), int(right)
    raise ValueError(f"Invalid scenario '{value}'. Use forms like 365x20, 730x30, 365:20, or 730_30.")


def _print_plan(args: argparse.Namespace, suite_names: list[str], runs: list[dict[str, Any]]) -> None:
    scenario_count = len(runs)
    suite_run_count = _run_count_for_suites(suite_names)
    simulation_runs = scenario_count * suite_run_count
    method_governance_replications = simulation_runs * args.replications * 9
    daily_records = sum(run["days"] for run in runs) * suite_run_count * args.replications * 9

    _log("Full thesis sweep plan")
    print(f"- Scenarios: {scenario_count}")
    scenario_pairs = ", ".join(f"{run['days']}d/{run['task_rate']} tasks" for run in runs)
    print(f"- Scenario pairs: {scenario_pairs}")
    print(f"- Suites: {', '.join(suite_names)}")
    print(f"- Suite variant runs per scenario: {suite_run_count}")
    print(f"- Total scenario-variant simulation runs: {simulation_runs}")
    print(f"- Replications per variant: {args.replications}")
    print(f"- Total scenario-variant replications: {simulation_runs * args.replications}")
    print(f"- Method/governance replications: {method_governance_replications}")
    print(f"- Internal daily records simulated: {daily_records:,}")
    print(f"- Plot PM triangles: {'yes' if args.plot else 'no'}")
    print(f"- Write daily records: {'yes' if args.write_daily else 'no'}")
    print(f"- Output root: {args.output_root}")
    print("")
    for run in runs:
        print(f"- {run['scenario_id']}: `{run['scenario_path']}` -> `{run['output_root']}`")


def _append_progress_csv(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row.keys()))
        if not exists:
            writer.writeheader()
        writer.writerow(row)


def _progress_csv_path(args: argparse.Namespace) -> Path | None:
    if args.progress_csv is None:
        return None
    if args.progress_csv == Path("AUTO"):
        return args.output_root / "progress.csv"
    return args.progress_csv


def _run_one(
    args: argparse.Namespace,
    suite_names: list[str],
    run: dict[str, Any],
    *,
    scenario_index: int,
    scenario_count: int,
    total_variant_runs: int,
    completed_variant_runs: int,
    sweep_started: float,
    progress_csv: Path | None,
) -> int:
    cmd = [
        sys.executable,
        str(REPO_ROOT / "scripts/run_thesis_sensitivity_suite.py"),
        "--scenario",
        str(run["scenario_path"]),
        "--replications",
        str(args.replications),
        "--output-root",
        str(run["output_root"]),
        "--labor-hours-per-day",
        str(args.labor_hours_per_day),
        "--score-mode",
        args.score_mode,
    ]
    for suite_name in suite_names:
        cmd.extend(["--suite", suite_name])
    if args.plot:
        cmd.append("--plot")
    if args.write_daily:
        cmd.append("--write-daily")
    if args.seed is not None:
        cmd.extend(["--seed", str(args.seed)])
    if args.days_override is not None:
        cmd.extend(["--days", str(args.days_override)])

    scenario_variant_runs = int(run["suite_runs"])
    next_completed = completed_variant_runs + scenario_variant_runs
    percent_before = completed_variant_runs / total_variant_runs * 100.0 if total_variant_runs else 100.0
    percent_after = next_completed / total_variant_runs * 100.0 if total_variant_runs else 100.0
    elapsed = time.monotonic() - sweep_started
    eta = (elapsed / completed_variant_runs * (total_variant_runs - completed_variant_runs)) if completed_variant_runs else None

    _log(
        f"Scenario {scenario_index}/{scenario_count}: {run['scenario_id']} "
        f"(overall {completed_variant_runs}/{total_variant_runs} variants complete, {percent_before:.1f}%)"
    )
    _log(f"Scenario variants: {scenario_variant_runs}; after scenario: {next_completed}/{total_variant_runs} ({percent_after:.1f}%)")
    if eta is not None:
        _log(f"Elapsed: {_format_duration(elapsed)}; ETA: {_format_duration(eta)}")
    _log(f"Output directory: {run['output_root']}")
    if progress_csv:
        _append_progress_csv(
            progress_csv,
            {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "event": "scenario_start",
                "scenario_index": scenario_index,
                "scenario_count": scenario_count,
                "scenario_id": run["scenario_id"],
                "scenario_variant_runs": scenario_variant_runs,
                "completed_variant_runs": completed_variant_runs,
                "total_variant_runs": total_variant_runs,
                "percent_complete": f"{percent_before:.4f}",
                "elapsed_seconds": f"{elapsed:.3f}",
                "eta_seconds": "" if eta is None else f"{eta:.3f}",
                "output_root": str(run["output_root"]),
            },
        )

    run_started = time.monotonic()
    subprocess.run(cmd, cwd=REPO_ROOT, check=True)
    run_elapsed = time.monotonic() - run_started
    total_elapsed = time.monotonic() - sweep_started
    remaining = total_variant_runs - next_completed
    eta_after = (total_elapsed / next_completed * remaining) if next_completed else 0.0
    _log(
        f"Finished scenario {scenario_index}/{scenario_count}: {run['scenario_id']} "
        f"in {_format_duration(run_elapsed)}"
    )
    _log(
        f"Overall progress: {next_completed}/{total_variant_runs} variants complete "
        f"({percent_after:.1f}%); elapsed {_format_duration(total_elapsed)}; ETA {_format_duration(eta_after)}"
    )
    if progress_csv:
        _append_progress_csv(
            progress_csv,
            {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "event": "scenario_finish",
                "scenario_index": scenario_index,
                "scenario_count": scenario_count,
                "scenario_id": run["scenario_id"],
                "scenario_variant_runs": scenario_variant_runs,
                "completed_variant_runs": next_completed,
                "total_variant_runs": total_variant_runs,
                "percent_complete": f"{percent_after:.4f}",
                "elapsed_seconds": f"{total_elapsed:.3f}",
                "eta_seconds": f"{eta_after:.3f}",
                "output_root": str(run["output_root"]),
            },
        )
    return next_completed


def _combine_outputs(output_root: Path, runs: list[dict[str, Any]]) -> None:
    summary_frames = []
    primary_frames = []
    for run in runs:
        summary_path = run["output_root"] / "all_summary_by_method_long.csv"
        primary_path = run["output_root"] / "primary_story_rows_long.csv"
        if summary_path.exists():
            frame = pd.read_csv(summary_path)
            frame["sweep_scenario_id"] = run["scenario_id"]
            frame["sweep_days"] = run["days"]
            frame["sweep_task_rate"] = run["task_rate"]
            summary_frames.append(frame)
        if primary_path.exists():
            frame = pd.read_csv(primary_path)
            frame["sweep_scenario_id"] = run["scenario_id"]
            frame["sweep_days"] = run["days"]
            frame["sweep_task_rate"] = run["task_rate"]
            primary_frames.append(frame)

    output_root.mkdir(parents=True, exist_ok=True)
    if summary_frames:
        pd.concat(summary_frames, ignore_index=True).to_csv(output_root / "all_scenarios_summary_by_method_long.csv", index=False)
    if primary_frames:
        pd.concat(primary_frames, ignore_index=True).to_csv(output_root / "all_scenarios_primary_story_rows_long.csv", index=False)


def _write_readme(args: argparse.Namespace, suite_names: list[str], runs: list[dict[str, Any]]) -> None:
    suite_run_count = _run_count_for_suites(suite_names)
    simulation_runs = len(runs) * suite_run_count
    lines = [
        "# Full Thesis Sweep Outputs",
        "",
        f"- Scenarios: `{len(runs)}`",
        f"- Suites: `{', '.join(suite_names)}`",
        f"- Suite variant runs per scenario: `{suite_run_count}`",
        f"- Total scenario-variant simulation runs: `{simulation_runs}`",
        f"- Replications per variant: `{args.replications}`",
        f"- Total scenario-variant replications: `{simulation_runs * args.replications}`",
        "- Capacity mode: `fixed_labor_hours`",
        f"- Labor-hours/day: `{args.labor_hours_per_day}`",
        f"- PM triangle plotting: `{'yes' if args.plot else 'no'}`",
        "",
        "## Scenarios",
        "",
    ]
    for run in runs:
        lines.append(f"- `{run['scenario_id']}`: `{run['scenario_path']}` -> `{run['output_root']}`")
    lines.extend(
        [
            "",
            "## Sensitivity Suites",
            "",
        ]
    )
    for suite_name in suite_names:
        suite = SUITES[suite_name]
        lines.append(f"- `{suite_name}`: {suite['description']} Values: `{', '.join(str(value) for value in suite['values'])}`")
    lines.extend(
        [
            "",
            "## Aggregate Files",
            "",
            "- `all_scenarios_summary_by_method_long.csv`: all methods/governance rows across all scenario sweeps.",
            "- `all_scenarios_primary_story_rows_long.csv`: primary story rows across all scenario sweeps.",
            "",
        ]
    )
    args.output_root.mkdir(parents=True, exist_ok=True)
    (args.output_root / "README.md").write_text("\n".join(lines), encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario",
        action="append",
        default=None,
        help="Scenario pair to run, e.g. 365x20 or 730x30. Repeat to run more. Defaults to 365x20 and 730x30.",
    )
    parser.add_argument("--suite", action="append", default=None, help=f"Suite to run. Repeatable. Choices: {', '.join(SUITES)} or all.")
    parser.add_argument("--replications", type=int, default=100)
    parser.add_argument("--output-root", type=Path, default=Path("outputs/thesis_full_sweep"))
    parser.add_argument("--labor-hours-per-day", type=float, default=40.0)
    parser.add_argument("--score-mode", choices=["ratio", "minmax"], default="ratio")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--days-override", type=int, default=None, help="Override scenario days for smoke tests only.")
    parser.add_argument("--write-daily", action="store_true", help="Write daily_records.csv for every run. This is very large.")
    parser.add_argument("--no-plot", dest="plot", action="store_false", help="Skip PM triangle plots.")
    parser.add_argument(
        "--progress-csv",
        type=Path,
        nargs="?",
        const=Path("AUTO"),
        default=None,
        help="Append scenario-level progress events to a CSV. Omit path to use <output-root>/progress.csv.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print run plan and counts without executing simulations.")
    parser.set_defaults(plot=True)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    suite_names = _selected_suites(args.suite)
    runs = _build_runs(args, suite_names)
    _print_plan(args, suite_names, runs)
    if args.dry_run:
        _log("Dry run only; no simulations executed.")
        return
    started = time.monotonic()
    progress_csv = _progress_csv_path(args)
    total_variant_runs = sum(int(run["suite_runs"]) for run in runs)
    completed_variant_runs = 0
    for scenario_index, run in enumerate(runs, start=1):
        completed_variant_runs = _run_one(
            args,
            suite_names,
            run,
            scenario_index=scenario_index,
            scenario_count=len(runs),
            total_variant_runs=total_variant_runs,
            completed_variant_runs=completed_variant_runs,
            sweep_started=started,
            progress_csv=progress_csv,
        )
    _combine_outputs(args.output_root, runs)
    _write_readme(args, suite_names, runs)
    if progress_csv:
        _log(f"Progress CSV: {progress_csv}")
    _log(f"Full sweep completed in {(time.monotonic() - started) / 60.0:.1f} minutes")


if __name__ == "__main__":
    main()
