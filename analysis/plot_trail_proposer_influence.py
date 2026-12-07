#!/usr/bin/env python3
"""Plot TRAIL proposer influence against the stake-only analytical bound.

This figure intentionally uses the realized normalized coalition stake and
normalized proposer-weight share from each completed simulator run.  It does
not use score-dependent bounds or finite proposer-election frequencies.
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import statistics
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

os.environ.setdefault("MPLCONFIGDIR", "/tmp/trail-matplotlib")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "results" / "processed" / "trail_proposer_influence_runs.csv"
DEFAULT_OUTPUT = ROOT / "figures" / "trail_security"
COMPACT_OUTPUT = ROOT / "figures" / "trail_securityV2"
DEFAULT_PDF = DEFAULT_OUTPUT / "trail_proposer_influence.pdf"
DEFAULT_PNG = DEFAULT_OUTPUT / "trail_proposer_influence.png"

BLUE = "#0072B2"
RED = "#D55E00"
GREEN = "#009E73"
GRAY = "#666666"
LIGHT_GRAY = "#B5B5B5"
ABOVE_BOUND = "#F8E9E7"

ETA_COLORS = {0.25: BLUE, 0.5: RED, 1.0: GREEN}
EXPECTED_ETAS = set(ETA_COLORS)
PLACEMENT_MARKERS = {
    "random": ("o", "Random"),
    "high-degree": ("s", "High-degree"),
    "high-betweenness": ("^", "high-betweenness"),
}

# The complete matrix has 20 independent seeds per scenario. The compact view
# filters the validated matrix to the stake domain of Theorem 6.
EXPECTED_GROUP_SIZE = 20
EXPECTED_RUNS_PER_ETA = 240
EXPECTED_TOTAL_RUNS = EXPECTED_RUNS_PER_ETA * len(EXPECTED_ETAS)
T_975_DF19 = 2.093024054408263
THEOREM_STAKE_LIMIT = 1 / 3

REQUIRED_FIELDS = {
    "experiment",
    "status",
    "complete",
    "finite_metrics",
    "seed_index",
    "adversary_stake_fraction",
    "adversary_real_stake_share_mean",
    "eta",
    "adversary_placement",
    "adversary_proposer_weight_share_mean",
}


@dataclass(frozen=True)
class Run:
    seed_index: str
    target_stake: float
    stake: float
    eta: float
    placement: str
    proposer_share: float


@dataclass(frozen=True)
class Point:
    stake: float
    proposer_share: float
    ci95: float
    eta: float
    placement: str
    n: int


def truthy(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes"}


def finite_float(row: dict[str, str], field: str) -> float:
    try:
        value = float(row[field])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"invalid {field!r} value: {row.get(field)!r}") from exc
    if not math.isfinite(value):
        raise ValueError(f"non-finite {field!r} value: {row.get(field)!r}")
    return value


def proposer_bound(stake: float, eta: float) -> float:
    """U(a, eta) = a(1 + eta) / (1 + a eta)."""
    return stake * (1.0 + eta) / (1.0 + stake * eta)


def read_runs(path: Path) -> list[Run]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED_FIELDS.difference(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path} is missing required fields: {sorted(missing)}")
        rows = list(reader)

    selected: list[Run] = []
    for row in rows:
        if row["experiment"] != "proposer_influence_envelope":
            continue
        if row["status"] != "ok" or not truthy(row["complete"]) or not truthy(
            row["finite_metrics"]
        ):
            continue
        placement = row["adversary_placement"]
        if placement not in PLACEMENT_MARKERS:
            raise ValueError(f"unknown coalition placement: {placement!r}")
        run = Run(
            seed_index=row["seed_index"],
            target_stake=finite_float(row, "adversary_stake_fraction"),
            stake=finite_float(row, "adversary_real_stake_share_mean"),
            eta=finite_float(row, "eta"),
            placement=placement,
            proposer_share=finite_float(row, "adversary_proposer_weight_share_mean"),
        )
        if not 0.0 <= run.stake <= 1.0:
            raise ValueError(f"coalition normalized stake is outside [0, 1]: {run.stake}")
        if not 0.0 <= run.proposer_share <= 1.0:
            raise ValueError(
                f"coalition normalized proposer share is outside [0, 1]: {run.proposer_share}"
            )
        selected.append(run)

    if not selected:
        raise ValueError(f"no complete proposer_influence_envelope runs found in {path}")
    return selected


def grouped_points(runs: Iterable[Run], *, stake_limit: float = math.inf) -> list[Point]:
    groups: dict[tuple[float, float, str], list[Run]] = defaultdict(list)
    for run in runs:
        # target_stake identifies the frozen experimental scenario; the plotted
        # x value and analytical bound use each run's realized normalized stake.
        groups[(run.target_stake, run.eta, run.placement)].append(run)

    points: list[Point] = []
    for (_, eta, placement), group in sorted(groups.items()):
        if len(group) != EXPECTED_GROUP_SIZE:
            raise ValueError(
                f"expected {EXPECTED_GROUP_SIZE} seeds for eta={eta:g}, "
                f"placement={placement}, target_stake={group[0].target_stake:g}; "
                f"found {len(group)}"
            )
        seed_indices = {run.seed_index for run in group}
        if len(seed_indices) != len(group):
            raise ValueError(
                f"duplicate seed indices for eta={eta:g}, placement={placement}, "
                f"target_stake={group[0].target_stake:g}"
            )
        retained = [run for run in group if run.stake < stake_limit]
        n = len(retained)
        if n == 0:
            continue
        shares = [run.proposer_share for run in retained]
        ci95 = math.nan
        if n > 1:
            critical = T_975_DF19
            if n != EXPECTED_GROUP_SIZE:
                from scipy.stats import t as student_t

                critical = float(student_t.ppf(0.975, df=n - 1))
            ci95 = critical * statistics.stdev(shares) / math.sqrt(n)
        points.append(
            Point(
                stake=statistics.mean(run.stake for run in retained),
                proposer_share=statistics.mean(shares),
                ci95=ci95,
                eta=eta,
                placement=placement,
                n=n,
            )
        )
    return points


def configure_style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 8.5,
            "axes.labelsize": 8.5,
            "legend.fontsize": 6.4,
            "xtick.labelsize": 7.5,
            "ytick.labelsize": 7.5,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": False,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "savefig.bbox": None,
        }
    )


def plot_bound_facets(figure, cell, points: list[Point], *, title: str | None = None,
                      xlabel: str = "Coalition Stake (%)") -> None:
    """Draw the three separate analytical bounds with a common axis scale."""
    frame = figure.add_subplot(cell, frameon=False)
    frame.set_axis_off()
    if title is not None:
        frame.set_title(title, loc="left", fontsize=9.0, fontweight="semibold", pad=7)
    frame.text(0.5, -0.22, xlabel, ha="center", va="top",
               transform=frame.transAxes, fontsize=8.4)
    frame.text(-0.15, 0.5, "Proposer Weight Share (%)", ha="center", va="center",
               transform=frame.transAxes, fontsize=8.4, rotation=90)
    facets = cell.subgridspec(1, 3, wspace=0.14)
    stakes = [0.04 + (THEOREM_STAKE_LIMIT - 0.04) * i / 160 for i in range(161)]
    xs = [100 * stake for stake in stakes]
    for index, (eta, color) in enumerate(ETA_COLORS.items()):
        axis = figure.add_subplot(facets[0, index])
        axis.set(xlim=(4, 34.5), ylim=(3, 53), xticks=(5, 20, 30), yticks=(10, 25, 40))
        axis.set_axisbelow(True)
        axis.grid(axis="y", color="#E6E6E6", linewidth=0.55)
        axis.tick_params(length=2.5, width=0.8, labelsize=6.9, labelleft=index == 0)
        axis.text(0.08, 0.94, fr"$\eta={eta:g}$", transform=axis.transAxes,
                  ha="left", va="top", color=color, fontsize=7.5)
        upper = [100 * proposer_bound(stake, eta) for stake in stakes]
        axis.fill_between(xs, upper, 53, color=ABOVE_BOUND, zorder=0)
        axis.plot(xs, upper, color=color, linewidth=1.2, zorder=2)
        for placement, (marker, _) in PLACEMENT_MARKERS.items():
            selected = [p for p in points if (p.eta, p.placement) == (eta, placement)]
            axis.errorbar(
                [100 * p.stake for p in selected], [100 * p.proposer_share for p in selected],
                yerr=[100 * p.ci95 for p in selected], color=color, marker=marker,
                markerfacecolor="white", markeredgewidth=0.9, markersize=4,
                elinewidth=0.95, capsize=2.0, linestyle="none", zorder=3,
            )


def save_figure(figure, pdf: Path, png: Path) -> None:
    pdf.parent.mkdir(parents=True, exist_ok=True)
    png.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(pdf, facecolor="white")
    figure.savefig(png, dpi=300, facecolor="white")
    plt.close(figure)


def render(points: list[Point], pdf: Path, png: Path, *, compact: bool = False) -> None:
    etas = sorted({point.eta for point in points})
    if set(etas) != EXPECTED_ETAS:
        raise ValueError(
            f"expected eta values {sorted(EXPECTED_ETAS)}; found {etas}"
        )
    unknown_etas = [eta for eta in etas if eta not in ETA_COLORS]
    if unknown_etas:
        raise ValueError(f"no repository-style color configured for eta={unknown_etas}")

    configure_style()
    if compact:
        figure = plt.figure(figsize=(3.45, 1.85))
        grid = figure.add_gridspec(1, 1, left=0.16, right=0.98, bottom=0.24, top=0.846)
        plot_bound_facets(figure, grid[0, 0], points, xlabel="Coalition Staking Share (%)")
        handles = [
            Line2D([], [], color=GRAY, marker=marker, markerfacecolor="white",
                   linestyle="none", markersize=4.2, label=label.capitalize())
            for marker, label in PLACEMENT_MARKERS.values()
        ]
        handles.append(Patch(facecolor=ABOVE_BOUND, edgecolor="none", label="Above bound"))
        figure.legend(handles=handles, ncol=4, loc="upper center",
                      bbox_to_anchor=(0.55, 0.98), fontsize=6.1,
                      facecolor="white", edgecolor="#D0D0D0", borderpad=0.35,
                      handlelength=1.15, handletextpad=0.35, columnspacing=0.75)
        save_figure(figure, pdf, png)
        return

    fig, ax = plt.subplots(figsize=(3.45, 2.55))

    # Mark the right edge of the theorem's stake domain.
    ax.axvline(THEOREM_STAKE_LIMIT, color=LIGHT_GRAY, linestyle="--", linewidth=0.9, zorder=0)
    ax.axhline(0.5, color=LIGHT_GRAY, linestyle="--", linewidth=0.9, zorder=0)
    ax.grid(axis="y", color="#E6E6E6", linewidth=0.7, zorder=0)

    x_min = 0.04
    x_max = 0.345
    curve_max = THEOREM_STAKE_LIMIT
    curve_x = [x_min + (curve_max - x_min) * index / 240 for index in range(241)]
    for eta in etas:
        color = ETA_COLORS[eta]
        curve_y = [proposer_bound(stake, eta) for stake in curve_x]
        ax.plot(
            curve_x,
            curve_y,
            color=color,
            linewidth=1.25,
            zorder=1,
        )
        for placement, (marker, _) in PLACEMENT_MARKERS.items():
            selected = sorted(
                (
                    point
                    for point in points
                    if point.eta == eta and point.placement == placement
                ),
                key=lambda point: point.stake,
            )
            ax.errorbar(
                [point.stake for point in selected],
                [point.proposer_share for point in selected],
                yerr=[point.ci95 for point in selected],
                color=color,
                marker=marker,
                markerfacecolor="white",
                markeredgecolor=color,
                markeredgewidth=0.9,
                linestyle="none",
                markersize=4.5,
                elinewidth=0.9,
                capsize=2.2,
                zorder=3,
            )

    ax.set_xlim(x_min, x_max)
    ax.set_ylim(0.04, 0.52)
    ax.set_xticks(
        [0.05, 0.1, 0.2, 0.3, THEOREM_STAKE_LIMIT],
        ["0.05", "0.1", "0.2", "0.3", r"$1/3$"],
    )
    ax.set_yticks([0.1, 0.2, 0.3, 0.4, 0.5])
    ax.set_xlabel("Coalition stake", fontsize=9.5)
    ax.set_ylabel("Proposer share", fontsize=9.5)
    ax.tick_params(direction="out", length=3)

    eta_handles = [
        Line2D(
            [],
            [],
            color=ETA_COLORS[eta],
            linewidth=1.25,
            label=fr"$\eta={eta:g}$",
        )
        for eta in etas
    ]
    placement_handles = [
        Line2D(
            [],
            [],
            color=GRAY,
            marker=marker,
            markerfacecolor="white",
            markeredgewidth=0.9,
            linestyle="none",
            markersize=4.7,
            label=label,
        )
        for marker, label in PLACEMENT_MARKERS.values()
    ]
    ax.legend(
        handles=eta_handles + placement_handles,
        frameon=True,
        framealpha=0.92,
        facecolor="white",
        edgecolor="#D0D0D0",
        ncol=2,
        loc="upper left",
        borderpad=0.25,
        columnspacing=0.6,
        handlelength=1.35,
        handletextpad=0.32,
        labelspacing=0.22,
        fontsize=7.0,
    )
    fig.subplots_adjust(bottom=0.18, left=0.155, right=0.97, top=0.97)
    save_figure(fig, pdf, png)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--png", type=Path)
    parser.add_argument("--compact", action="store_true", help="Use the shorter v2 layout")
    args = parser.parse_args()
    output = COMPACT_OUTPUT if args.compact else DEFAULT_OUTPUT
    suffix = "_v2" if args.compact else ""
    args.pdf = args.pdf or output / f"{DEFAULT_PDF.stem}{suffix}.pdf"
    args.png = args.png or output / f"{DEFAULT_PNG.stem}{suffix}.png"
    return args


def main() -> int:
    args = parse_args()
    runs = read_runs(args.input)
    if len(runs) != EXPECTED_TOTAL_RUNS:
        raise ValueError(
            f"expected {EXPECTED_TOTAL_RUNS} complete runs; found {len(runs)}"
        )
    run_keys = {
        (run.target_stake, run.eta, run.placement, run.seed_index) for run in runs
    }
    if len(run_keys) != len(runs):
        raise ValueError("duplicate (target stake, eta, placement, seed) run keys")
    for eta in EXPECTED_ETAS:
        eta_count = sum(run.eta == eta for run in runs)
        if eta_count != EXPECTED_RUNS_PER_ETA:
            raise ValueError(
                f"expected {EXPECTED_RUNS_PER_ETA} runs for eta={eta:g}; "
                f"found {eta_count}"
            )
    stake_limit = THEOREM_STAKE_LIMIT if args.compact else math.inf
    points = grouped_points(runs, stake_limit=stake_limit)
    retained_runs = [run for run in runs if run.stake < stake_limit]
    if not retained_runs:
        raise ValueError("No runs satisfy the stake limit")
    excesses = [run.proposer_share - proposer_bound(run.stake, run.eta) for run in retained_runs]
    maximum_share = max(run.proposer_share for run in retained_runs)
    maximum_excess = max(excesses)
    violations = sum(excess > 0.0 for excess in excesses)
    render(points, args.pdf, args.png, compact=args.compact)
    print(f"input={args.input}")
    if args.compact:
        print(f"excluded_runs_at_or_above_stake_limit={len(runs) - len(retained_runs)}")
    sizes = sorted({point.n for point in points})
    group_sizes = str(sizes[0]) if len(sizes) == 1 else f"{sizes[0]}-{sizes[-1]}"
    print(f"runs={len(retained_runs)} groups={len(points)} seeds_per_group={group_sizes}")
    print(f"maximum_observed_proposer_share={maximum_share:.12g}")
    print(f"maximum_observed_minus_bound={maximum_excess:.12g}")
    print(f"bound_violations={violations}")
    print(f"pdf={args.pdf}")
    print(f"png={args.png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
