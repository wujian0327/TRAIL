#!/usr/bin/env python3
"""Show four views of the proposer bound using the same filtered simulation points."""

from __future__ import annotations

import argparse
from pathlib import Path

import plot_trail_proposer_influence as influence

from matplotlib.lines import Line2D


OUTPUT = influence.COMPACT_OUTPUT / "trail_proposer_influence_options"
BOUND_LINE = "#555555"
STAKE_TICKS = (5, 10, 20, 30)


def configure_axis(axis, title, xlabel, ylabel):
    axis.set_title(title, loc="left", fontsize=9.0, fontweight="semibold", pad=7)
    axis.set_xlabel(xlabel, fontsize=8.4)
    axis.set_ylabel(ylabel, fontsize=8.4)
    axis.set_axisbelow(True)
    axis.grid(axis="y", color="#E6E6E6", linewidth=0.6)
    axis.tick_params(length=3, width=0.8)


def add_points(axis, points, coordinates):
    for eta, color in influence.ETA_COLORS.items():
        for placement, (marker, _) in influence.PLACEMENT_MARKERS.items():
            matching = [coordinates(p) for p in points if (p.eta, p.placement) == (eta, placement)]
            if not matching:
                continue
            xs, ys, errors = zip(*matching, strict=True)
            axis.errorbar(xs, ys, yerr=errors, color=color, marker=marker,
                          markerfacecolor="white", markeredgewidth=0.9,
                          markersize=4.0, elinewidth=0.95, capsize=2.0,
                          linestyle="none", zorder=3)


def own_bound(point):
    return influence.proposer_bound(point.stake, point.eta)


def normalized(point):
    bound = own_bound(point)
    return 100 * point.stake, point.proposer_share / bound, point.ci95 / bound


def excess(point):
    return 100 * point.stake, 100 * (point.proposer_share - own_bound(point)), 100 * point.ci95


def parity(point):
    return 100 * own_bound(point), 100 * point.proposer_share, 100 * point.ci95


def horizontal_bound(axis, value, ymax, label):
    axis.axhspan(value, ymax, color=influence.ABOVE_BOUND, zorder=0)
    axis.axhline(value, color=BOUND_LINE, linestyle="--", linewidth=1, zorder=2)
    axis.annotate(label, (0.975, value), xycoords=axis.get_yaxis_transform(),
                  xytext=(0, 3), textcoords="offset points", ha="right", va="bottom",
                  color=BOUND_LINE, fontsize=7.0)


def plot_normalized(axis, points):
    configure_axis(axis, "(a) Normalized by own bound", "Coalition Stake (%)",
                   "Weight Share / Bound")
    axis.set(xlim=(3, 34.5), ylim=(0.48, 1.10), xticks=STAKE_TICKS,
             yticks=(0.5, 0.6, 0.7, 0.8, 0.9, 1.0))
    horizontal_bound(axis, 1, 1.10, "Upper bound")
    add_points(axis, points, normalized)


def plot_excess(axis, points):
    configure_axis(axis, "(b) Excess over own bound", "Coalition Stake (%)",
                   "Weight − Bound (pp)")
    axis.set(xlim=(3, 34.5), ylim=(-17, 2.7), xticks=STAKE_TICKS, yticks=(-15, -10, -5, 0))
    horizontal_bound(axis, 0, 2.7, "At the upper bound")
    add_points(axis, points, excess)


def plot_parity(axis, points):
    configure_axis(axis, "(c) Observed vs. analytical bound", "Analytical Upper Bound (%)",
                   "Proposer Weight Share (%)")
    axis.fill_between([0, 50], [0, 50], 50, color=influence.ABOVE_BOUND, zorder=0)
    axis.plot([0, 50], [0, 50], color=BOUND_LINE, linestyle="--", linewidth=1, zorder=2)
    axis.text(0.045, 0.90, "Above bound", transform=axis.transAxes,
              ha="left", va="top", fontsize=7.0, color=BOUND_LINE)
    axis.set(xlim=(0, 50), ylim=(0, 50), xticks=(0, 10, 20, 30, 40, 50),
             yticks=(0, 10, 20, 30, 40, 50))
    add_points(axis, points, parity)


def shared_legend(figure):
    etas = [Line2D([], [], color=color, marker="o", markerfacecolor="white",
                  linestyle="none", markersize=4.2, label=fr"$\eta={eta:g}$")
            for eta, color in influence.ETA_COLORS.items()]
    placements = [Line2D([], [], color="#666666", marker=marker, markerfacecolor="white",
                        linestyle="none", markersize=4.2, label=label.capitalize())
                  for marker, label in influence.PLACEMENT_MARKERS.values()]
    figure.legend(handles=etas + placements, ncol=6, loc="upper center",
                  bbox_to_anchor=(0.52, 0.987), facecolor="white", edgecolor="#D0D0D0",
                  fontsize=7.1, borderpad=0.35, handletextpad=0.35,
                  handlelength=1.35, columnspacing=0.9)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=influence.DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=OUTPUT, help="Output path without extension")
    args = parser.parse_args()

    runs = influence.read_runs(args.input)
    if len(runs) != influence.EXPECTED_TOTAL_RUNS:
        raise ValueError("Incomplete proposer influence matrix")
    points = influence.grouped_points(runs, stake_limit=influence.THEOREM_STAKE_LIMIT)

    influence.configure_style()
    figure = influence.plt.figure(figsize=(7.16, 4.55))
    grid = figure.add_gridspec(2, 2, left=0.095, right=0.98, top=0.865, bottom=0.16,
                              wspace=0.35, hspace=0.58)
    plot_normalized(figure.add_subplot(grid[0, 0]), points)
    plot_excess(figure.add_subplot(grid[0, 1]), points)
    plot_parity(figure.add_subplot(grid[1, 0]), points)
    influence.plot_bound_facets(figure, grid[1, 1], points, title=r"(d) One bound per $\eta$")
    shared_legend(figure)
    figure.text(0.5, 0.033, "Group means with 95% CIs. Shading marks exceedance. Bounds use each group’s mean stake.",
                ha="center", va="bottom", fontsize=7.2, color="#444444")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(args.output.with_suffix(".pdf"), facecolor="white",
                   metadata={"Title": "TRAIL Proposer Influence Figure Options", "CreationDate": None})
    figure.savefig(args.output.with_suffix(".png"), dpi=300, facecolor="white")
    influence.plt.close(figure)


if __name__ == "__main__":
    main()
