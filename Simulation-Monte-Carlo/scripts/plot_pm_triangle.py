"""Plot a PM triangle / three-legged stool from thesis-mode results.

The default mapping is:
- Cost: cost per completed task, lower is better.
- Quality: no-escape rate, computed as 1 - observed escape rate, higher is better.
- Schedule: completed tasks per day, higher is better.

Each leg is converted to a 0-100 score. The default ratio mode compares each
method to the best observed method for that leg. Min/max mode is also available.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


METHOD_ORDER = ["WATERFALL", "AGILE", "PROMPT", "AGENTIC", "AUTOBAHN"]
METHOD_LABELS = {
    "WATERFALL": "Waterfall",
    "AGILE": "Agile",
    "PROMPT": "Prompt",
    "AGENTIC": "Agentic",
    "AUTOBAHN": "Autobahn",
}
METHOD_COLORS = {
    "WATERFALL": "#4E79A7",
    "AGILE": "#59A14F",
    "PROMPT": "#E15759",
    "AGENTIC": "#F28E2B",
    "AUTOBAHN": "#6F4E7C",
}
DEFAULT_SCENARIOS = [
    ("thesis_mode_365d_20_incoming", Path("outputs/thesis_mode_365d_20_incoming/summary_by_method.csv")),
    ("thesis_mode_365d_30_incoming", Path("outputs/thesis_mode_365d_30_incoming/summary_by_method.csv")),
    ("thesis_mode_730d_20_incoming", Path("outputs/thesis_mode_730d_20_incoming/summary_by_method.csv")),
    ("thesis_mode_730d_30_incoming", Path("outputs/thesis_mode_730d_30_incoming/summary_by_method.csv")),
]
LEG_LABELS = ["Cost\nlower is better", "Quality\nhigher is better", "Schedule\nhigher is better"]
ANGLES = np.deg2rad([90, 210, 330])
VERTICES = np.column_stack([np.cos(ANGLES), np.sin(ANGLES)])


def _log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def _select_rows(summary: pd.DataFrame, governance: str) -> pd.DataFrame:
    rows = []
    for method in METHOD_ORDER:
        method_rows = summary[summary["method"].str.upper() == method].copy()
        if method_rows.empty:
            continue
        if method == "AUTOBAHN":
            if governance == "max":
                selected = method_rows.sort_values("governance_effectiveness").iloc[-1]
            elif governance == "min":
                selected = method_rows.sort_values("governance_effectiveness").iloc[0]
            else:
                target = float(governance)
                distances = (method_rows["governance_effectiveness"] - target).abs()
                selected = method_rows.loc[distances.idxmin()]
        else:
            selected = method_rows.iloc[0]
        rows.append(selected)
    return pd.DataFrame(rows)


def _score_metric(values: pd.Series, *, lower_is_better: bool, score_mode: str) -> pd.Series:
    values = pd.to_numeric(values, errors="coerce")
    best = values.min() if lower_is_better else values.max()
    worst = values.max() if lower_is_better else values.min()
    if pd.isna(best) or pd.isna(worst):
        return pd.Series(100.0, index=values.index)
    if score_mode == "ratio":
        if lower_is_better:
            return 100.0 * best / values.replace(0, np.nan)
        if best == 0:
            return pd.Series(100.0, index=values.index)
        return 100.0 * values / best
    if best == worst:
        return pd.Series(100.0, index=values.index)
    if lower_is_better:
        return 100.0 * (worst - values) / (worst - best)
    return 100.0 * (values - worst) / (best - worst)


def build_scores(summary: pd.DataFrame, governance: str, score_mode: str) -> pd.DataFrame:
    selected = _select_rows(summary, governance)
    selected["method"] = selected["method"].str.upper()
    selected["cost_metric"] = selected["cost_per_completed_task"]
    selected["quality_metric"] = 1.0 - selected["escape_rate_observed"]
    selected["schedule_metric"] = selected["tasks_completed_per_day"]

    selected["cost_score"] = _score_metric(selected["cost_metric"], lower_is_better=True, score_mode=score_mode)
    selected["quality_score"] = _score_metric(selected["quality_metric"], lower_is_better=False, score_mode=score_mode)
    selected["schedule_score"] = _score_metric(selected["schedule_metric"], lower_is_better=False, score_mode=score_mode)
    selected["balance_score"] = selected[["cost_score", "quality_score", "schedule_score"]].mean(axis=1)

    columns = [
        "method",
        "governance_effectiveness",
        "cost_metric",
        "quality_metric",
        "schedule_metric",
        "cost_score",
        "quality_score",
        "schedule_score",
        "balance_score",
    ]
    return selected[columns].sort_values("method", key=lambda series: series.map({m: i for i, m in enumerate(METHOD_ORDER)}))


def _polygon_xy(scores: list[float]) -> np.ndarray:
    scaled = np.array(scores, dtype=float) / 100.0
    return VERTICES * scaled[:, None]


def plot_triangle(scores: pd.DataFrame, output_path: Path, title: str, score_mode: str) -> None:
    fig, axes = plt.subplots(1, len(scores), figsize=(3.25 * len(scores), 4.8), sharex=True, sharey=True)
    if len(scores) == 1:
        axes = [axes]

    for axis, (_, row) in zip(axes, scores.iterrows()):
        method = row["method"]
        color = METHOD_COLORS.get(method, "#666666")
        axis.set_aspect("equal")
        axis.axis("off")

        for level in [0.25, 0.50, 0.75, 1.00]:
            ring = np.vstack([VERTICES * level, VERTICES[0] * level])
            axis.plot(ring[:, 0], ring[:, 1], color="#D9D9D9", linewidth=0.8)

        for vertex, label in zip(VERTICES, LEG_LABELS):
            axis.plot([0, vertex[0]], [0, vertex[1]], color="#C7C7C7", linewidth=0.8)
            axis.text(vertex[0] * 1.16, vertex[1] * 1.16, label, ha="center", va="center", fontsize=9)

        method_scores = [row["cost_score"], row["quality_score"], row["schedule_score"]]
        polygon = _polygon_xy(method_scores)
        closed = np.vstack([polygon, polygon[0]])
        axis.fill(closed[:, 0], closed[:, 1], color=color, alpha=0.23)
        axis.plot(closed[:, 0], closed[:, 1], color=color, linewidth=2.2)
        axis.scatter(polygon[:, 0], polygon[:, 1], s=26, color=color, zorder=3)

        axis.set_title(METHOD_LABELS.get(method, method), fontsize=12, weight="bold", color=color)
        axis.text(
            0,
            -1.28,
            f"C {row['cost_score']:.0f} | Q {row['quality_score']:.0f} | S {row['schedule_score']:.0f}",
            ha="center",
            va="center",
            fontsize=9,
            color="#444444",
        )
        axis.set_xlim(-1.28, 1.28)
        axis.set_ylim(-1.38, 1.2)

    fig.suptitle(title, x=0.05, y=1.02, ha="left", fontsize=17, weight="bold")
    fig.text(
        0.05,
        0.95,
        f"Score mode: {score_mode}. All legs are scores; farther from center is better.",
        fontsize=10,
        color="#555555",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def plot_triangle_overlay(scores: pd.DataFrame, output_path: Path, title: str, score_mode: str) -> None:
    fig, axis = plt.subplots(figsize=(8.2, 7.2))
    axis.set_aspect("equal")
    axis.axis("off")

    for level in [0.25, 0.50, 0.75, 1.00]:
        ring = np.vstack([VERTICES * level, VERTICES[0] * level])
        axis.plot(ring[:, 0], ring[:, 1], color="#D9D9D9", linewidth=0.9)
        axis.text(0.03, level - 0.015, f"{int(level * 100)}", fontsize=8, color="#777777")

    for vertex, label in zip(VERTICES, LEG_LABELS):
        axis.plot([0, vertex[0]], [0, vertex[1]], color="#C7C7C7", linewidth=0.9)
        axis.text(vertex[0] * 1.18, vertex[1] * 1.18, label, ha="center", va="center", fontsize=10)

    for _, row in scores.iterrows():
        method = row["method"]
        color = METHOD_COLORS.get(method, "#666666")
        method_scores = [row["cost_score"], row["quality_score"], row["schedule_score"]]
        polygon = _polygon_xy(method_scores)
        closed = np.vstack([polygon, polygon[0]])
        axis.fill(closed[:, 0], closed[:, 1], color=color, alpha=0.12)
        axis.plot(closed[:, 0], closed[:, 1], color=color, linewidth=2.1, label=METHOD_LABELS.get(method, method))
        axis.scatter(polygon[:, 0], polygon[:, 1], s=24, color=color, zorder=3)

    axis.set_xlim(-1.35, 1.35)
    axis.set_ylim(-1.25, 1.28)
    axis.legend(frameon=False, ncols=3, loc="lower center", bbox_to_anchor=(0.5, -0.08))
    fig.suptitle(title, x=0.06, y=0.98, ha="left", fontsize=17, weight="bold")
    fig.text(
        0.06,
        0.92,
        f"Overlay view. Score mode: {score_mode}. All legs are scores; farther from center is better.",
        fontsize=10,
        color="#555555",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def plot_score_table(scores: pd.DataFrame, output_path: Path, title: str) -> None:
    fig, axis = plt.subplots(figsize=(11.5, 6.2))
    x = np.arange(len(scores))
    width = 0.23
    bars = [
        ("cost_score", "Cost", "#4E79A7"),
        ("quality_score", "Quality", "#59A14F"),
        ("schedule_score", "Schedule", "#F28E2B"),
    ]
    for offset, (column, label, color) in enumerate(bars):
        axis.bar(x + (offset - 1) * width, scores[column], width=width, label=label, color=color)

    axis.set_title(title, loc="left", fontsize=16, weight="bold")
    axis.set_ylabel("Normalized score")
    axis.set_xticks(x)
    axis.set_xticklabels([METHOD_LABELS.get(method, method) for method in scores["method"]])
    axis.set_ylim(0, 112)
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    axis.grid(axis="y", color="#D9D9D9", linewidth=0.8)
    axis.set_axisbelow(True)
    axis.legend(ncols=3, frameon=False, loc="upper center", bbox_to_anchor=(0.5, 1.09))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def write_readme(output_dir: Path, summary_path: Path, governance: str, score_mode: str) -> None:
    text = "\n".join(
        [
            "# PM Triangle",
            "",
            f"Source summary: `{summary_path}`",
            f"Autobahn governance selection: `{governance}`",
            f"Score mode: `{score_mode}`",
            "",
            "## Metric Mapping",
            "- Cost: `cost_per_completed_task`, lower is better.",
            "- Quality: `1 - escape_rate_observed`, higher is better.",
            "- Schedule: `tasks_completed_per_day`, higher is better.",
            "",
            "## Score Modes",
            "- `ratio`: default; lower-better scores use `best / value * 100`, higher-better scores use `value / best * 100`.",
            "- `minmax`: scores each metric from worst `0` to best `100` within the compared methods.",
            "",
            "## Files",
            "- `pm_triangle_scores.csv`: raw metrics and normalized leg scores.",
            "- `pm_triangle.png`: three-legged PM triangle small multiples.",
            "- `pm_triangle_overlay.png`: all method triangles overlaid on one triangle.",
            "- `pm_triangle_scores.png`: grouped score bars.",
            "",
        ]
    )
    (output_dir / "README.md").write_text(text, encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, default=Path("outputs/thesis_mode_365d_20_incoming/summary_by_method.csv"))
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/pm_triangle"))
    parser.add_argument("--governance", default="max", help="Autobahn governance row: max, min, or numeric value such as 0.4.")
    parser.add_argument("--title", default="PM Triangle: Cost, Quality, Schedule")
    parser.add_argument("--all-thesis", action="store_true", help="Generate one PM triangle output folder per default thesis scenario.")
    parser.add_argument("--score-mode", choices=["ratio", "minmax"], default="ratio")
    return parser


def write_outputs(summary_path: Path, output_dir: Path, governance: str, title: str, score_mode: str) -> None:
    _log(f"Loading summary: {summary_path}")
    summary = pd.read_csv(summary_path)
    _log(f"Building PM triangle scores with Autobahn governance={governance}, score_mode={score_mode}")
    scores = build_scores(summary, governance, score_mode)
    output_dir.mkdir(parents=True, exist_ok=True)
    scores.to_csv(output_dir / "pm_triangle_scores.csv", index=False)
    _log(f"Wrote {output_dir / 'pm_triangle_scores.csv'}")
    _log(f"Rendering triangle: {output_dir / 'pm_triangle.png'}")
    plot_triangle(scores, output_dir / "pm_triangle.png", title, score_mode)
    _log(f"Rendering overlay triangle: {output_dir / 'pm_triangle_overlay.png'}")
    plot_triangle_overlay(scores, output_dir / "pm_triangle_overlay.png", f"{title}: Overlay", score_mode)
    _log(f"Rendering score bars: {output_dir / 'pm_triangle_scores.png'}")
    plot_score_table(scores, output_dir / "pm_triangle_scores.png", f"{title}: Leg Scores")
    write_readme(output_dir, summary_path, governance, score_mode)
    _log(f"Wrote PM triangle outputs to {output_dir}")


def main() -> None:
    args = build_parser().parse_args()
    output_dir = args.output_dir.resolve()
    if args.all_thesis:
        _log(f"Generating PM triangles for {len(DEFAULT_SCENARIOS)} thesis scenarios")
        for index, (scenario_name, summary_path) in enumerate(DEFAULT_SCENARIOS, start=1):
            if not summary_path.exists():
                _log(f"Skipping missing summary: {summary_path}")
                continue
            _log(f"Scenario {index}/{len(DEFAULT_SCENARIOS)}: {scenario_name}")
            write_outputs(summary_path, output_dir / scenario_name, args.governance, f"{args.title}: {scenario_name}", args.score_mode)
        return
    write_outputs(args.summary, output_dir, args.governance, args.title, args.score_mode)


if __name__ == "__main__":
    main()
