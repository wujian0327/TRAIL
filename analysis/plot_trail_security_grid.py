#!/usr/bin/env python3
"""Render a full-width, two-row security figure using the existing TRAIL data."""

from __future__ import annotations

import argparse
from pathlib import Path

import plot_trail_path_padding as padding
import plot_trail_proposer_influence as influence
import plot_trail_proposer_scaling as scaling
import plot_trail_transaction_flooding as flooding

from matplotlib.lines import Line2D


OUTPUT = influence.DEFAULT_OUTPUT / "trail_security_grid"
REFERENCE_COLOR = "#626262"
SERIES_LINESTYLES = ("-", "--", "-.")
LEGEND_STYLE = dict(facecolor="white", edgecolor="#D0D0D0", framealpha=0.95,
                    borderpad=0.35, handletextpad=0.45, columnspacing=0.9)


def prepare_axis(axis, title, xlabel, ylabel):
    axis.set_title(title, loc="left", fontsize=9.5, fontweight="semibold", pad=8)
    axis.set_xlabel(xlabel)
    axis.set_ylabel(ylabel)
    axis.set_axisbelow(True)
    axis.grid(axis="y", color="#E6E6E6", linewidth=0.6)
    axis.tick_params(width=0.8, length=3)


def reference(axis, value, label):
    axis.axhline(value, color=REFERENCE_COLOR, linestyle="--", linewidth=1.0, zorder=1)
    axis.annotate(label, (0.98, value), xycoords=axis.get_yaxis_transform(),
                  xytext=(0, 3), textcoords="offset points", ha="right",
                  va="bottom", color=REFERENCE_COLOR, fontsize=7.5)


def note(axis, label, y=0.045):
    axis.text(0.98, y, label, ha="right", va="bottom", transform=axis.transAxes, fontsize=7.6,
              bbox=dict(facecolor="white", edgecolor="none", pad=1.8), zorder=5)


def plot_influence(axis, runs):
    points = influence.grouped_points(runs)
    prepare_axis(axis, "(a) Proposer influence", "Coalition stake (%)",
                 "Coalition proposer weight (%)")
    axis.set(xlim=(4, 34.6), ylim=(0, 55), yticks=(0, 10, 20, 30, 40, 50))
    axis.set_xticks([5, 10, 20, 30, 100 / 3], ["5", "10", "20", "30", "33⅓"])
    axis.axvline(100 / 3, color="#A6A6A6", linestyle=":", linewidth=0.9, zorder=1)
    reference(axis, 50, "50% reference")

    stakes = [0.04 + (1 / 3 - 0.04) * i / 240 for i in range(241)]
    bounds = []
    for eta, color in influence.ETA_COLORS.items():
        line, = axis.plot([a * 100 for a in stakes],
                          [influence.proposer_bound(a, eta) * 100 for a in stakes],
                          color=color, linewidth=1.25, label=fr"$\eta={eta:g}$")
        bounds.append(line)
        for placement, (marker, _) in influence.PLACEMENT_MARKERS.items():
            series = [p for p in points if (p.eta, p.placement) == (eta, placement)]
            axis.errorbar([100 * p.stake for p in series], [100 * p.proposer_share for p in series],
                          yerr=[100 * p.ci95 for p in series], color=color, marker=marker,
                          markerfacecolor="white", markersize=4, linestyle="none",
                          linewidth=0.9, capsize=2, zorder=3)

    placements = [
        Line2D([], [], color=REFERENCE_COLOR, marker=marker, markerfacecolor="white",
               linestyle="none", markersize=4.5, label=placement.replace("-", " ").capitalize())
        for placement, (marker, _) in influence.PLACEMENT_MARKERS.items()
    ]
    axis.legend(handles=bounds + placements, ncol=2, loc="upper left",
                bbox_to_anchor=(0, 1.02), handlelength=1.35, **LEGEND_STYLE)
    violations = sum(run.proposer_share > influence.proposer_bound(run.stake, run.eta) for run in runs)
    highest_share = max(run.proposer_share for run in runs)
    note(axis, f"Max. run weight {highest_share:.2%}\n{violations}/{len(runs)} runs above bound")


def plot_scaling(axis, runs):
    points = scaling.summarize(runs)
    prepare_axis(axis, "(b) Proposer bound under scaling", "Validators", "Proposer weight / bound")
    axis.set(xlim=(70, 530), ylim=(0, 1.13), xticks=(100, 250, 500),
             yticks=(0, 0.25, 0.5, 0.75, 1.0))
    reference(axis, 1, "Analytical bound")
    for (placement, (color, marker, label)), linestyle in zip(
        scaling.PLACEMENT_STYLE.items(), SERIES_LINESTYLES, strict=True
    ):
        series = [p for p in points if p.placement == placement]
        axis.errorbar([p.network_size for p in series], [p.mean for p in series],
                      yerr=[p.ci95 for p in series], color=color, marker=marker,
                      markerfacecolor="white", markersize=4.5, linestyle=linestyle,
                      linewidth=1.15, capsize=2, label=label, zorder=3)
    axis.legend(loc="lower left", bbox_to_anchor=(0.02, 0.085), **LEGEND_STYLE)
    highest_ratio = max(run.ratio for run in runs)
    violations = sum(run.ratio > 1 for run in runs)
    note(axis, f"Max. run ratio {highest_ratio:.3f}\n{violations}/{len(runs)} runs above bound")


def plot_padding(axis):
    maxima = padding.enumerate_maxima()
    prepare_axis(axis, "(c) Path-padding resistance", "Inserted identities",
                 "Max. contribution ratio")
    axis.set(xlim=(0.7, 14.3), ylim=(0, 1.13), xticks=(1, 4, 7, 10, 14),
             yticks=(0, 0.25, 0.5, 0.75, 1.0))
    reference(axis, 1, "Non-amplification bound")
    for (depth, (color, marker)), linestyle in zip(
        padding.DEPTH_STYLE.items(), SERIES_LINESTYLES, strict=True
    ):
        series = [item for item in maxima if item.depth == depth]
        axis.plot([p.inserted for p in series], [p.ratio for p in series],
                  color=color, marker=marker, markerfacecolor="white", markersize=3.7,
                  linestyle=linestyle, linewidth=1.15, label=fr"$D={depth}$", zorder=3)
    axis.legend(loc="upper right", bbox_to_anchor=(0.99, 0.87), ncol=3, **LEGEND_STYLE)
    note(axis, f"Max. enumerated ratio {max(p.ratio for p in maxima):.3f}", y=0.47)


def plot_flooding(axis, runs):
    prepare_axis(axis, "(d) Economic flooding", "Self-generated traffic (tx/s)", "Ratio (%)")
    axis.set(xlim=(25, 525), ylim=(-0.06, 3.45), xticks=(50, 100, 200, 500),
             yticks=(0, 1, 2, 3))
    axis.axvline(100, color="#A6A6A6", linestyle=":", linewidth=0.9, zorder=1)
    axis.annotate("Background rate", (100, 3.37), xytext=(4, 0), textcoords="offset points",
                  color=REFERENCE_COLOR, fontsize=7.5, va="top")
    fee_points = flooding.summarize(runs, "fee_recovery")
    contribution_points = flooding.summarize(runs, "contribution_cost")
    for series, color, marker, label in (
        (fee_points, flooding.BLUE, "o", "Fees recovered / fees paid"),
        (contribution_points, flooding.ORANGE, "s", r"$G_{\mathrm{ref}}\,$ × contribution / cost"),
    ):
        axis.errorbar([100 * p.multiplier for p in series], [p.mean for p in series],
                      yerr=[p.ci95 for p in series], color=color, marker=marker,
                      markerfacecolor="white", markersize=4.5, linewidth=1.15,
                      capsize=2, label=label, zorder=3)
    axis.legend(loc="upper right", bbox_to_anchor=(0.99, 0.87), **LEGEND_STYLE)
    note(axis, f"Peak mean fee recovery {max(p.mean for p in fee_points):.2f}%", y=0.30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT, help="Output path without extension")
    args = parser.parse_args()

    influence_runs = influence.read_runs(influence.DEFAULT_INPUT)
    if len(influence_runs) != influence.EXPECTED_TOTAL_RUNS:
        raise ValueError("Incomplete proposer influence matrix")
    scaling_runs, _ = scaling.load_runs(scaling.DEFAULT_INPUT)
    flooding_runs = flooding.load_runs(flooding.DEFAULT_INPUT)

    influence.configure_style()
    fig, axes = influence.plt.subplots(2, 2, figsize=(7.16, 4.5))
    fig.subplots_adjust(left=0.085, right=0.98, bottom=0.105, top=0.935,
                        wspace=0.30, hspace=0.57)
    plot_influence(axes[0, 0], influence_runs)
    plot_scaling(axes[0, 1], scaling_runs)
    plot_padding(axes[1, 0])
    plot_flooding(axes[1, 1], flooding_runs)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output.with_suffix(".pdf"), metadata={"Title": "TRAIL Security Evaluation",
                                                          "CreationDate": None})
    fig.savefig(args.output.with_suffix(".png"), dpi=300)
    influence.plt.close(fig)


if __name__ == "__main__":
    main()
