#!/usr/bin/env python3
"""Render the paper's four-hop storage comparison under full evidence retention."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from matplotlib.ticker import StrMethodFormatter
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
from plot_trail_relay_participation import configure_style, decorate, plt
from plot_trail_relay_participation_v2 import STYLES as PARTICIPATION_STYLES


BLOCK_SIZES = (100, 1000, 4000)
INPUT = ROOT / "results/processed/onchain_path_storage_v2/protocol_native.csv"
COMPRESSION = ROOT / "results/processed/block_validator_compression_v2/block_compression.csv"
FULL_RETENTION = INPUT.with_name("full_evidence_retention.csv")
OUTPUT_PDF = ROOT / "figures/trail_overhead/onchain_path_evidence_storage.pdf"
HOPS = 4
VALIDATORS = 100
GLOBAL_INDEX_BYTES = 8
SIGNATURE_BYTES = 48
ERSOY_FIELDS = (0, 3 * 33, 64, 0)
PLUTUS_FIELDS = (0, HOPS * 32, HOPS * 64, 0)
SERIES_STYLES = {
    "TRAIL": PARTICIPATION_STYLES["Full TRAIL"]["color"],
    "Ersoy": PARTICIPATION_STYLES["Ersoy"]["color"],
    "Plutus": PARTICIPATION_STYLES["Fee-only"]["color"],
}


def read_trail_u8(input_file: Path) -> dict[tuple[int, int], tuple[int, int]]:
    totals = {}
    with input_file.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if (row["data_source"], row["cohort"], row["validator_count"]) != (
                "synthetic_paths", "roster_high", "100"
            ):
                continue
            z = int(row["tx_count"])
            if z not in BLOCK_SIZES:
                raise ValueError(f"Unexpected TRAIL fixture transaction count {z}")
            h, extra = divmod(int(row["total_index_occurrences"]), z)
            key = h, z
            if (key in totals or extra or row["global_mode"] != "u8"
                or row["path_length_histogram"] != f"{h}:{z}"
                or int(row["signed_paths"]) != z or not 0 <= int(row["max_global_index"]) < 100):
                raise ValueError(f"Invalid TRAIL 1B fixture for {key}")
            baseline = int(row["baseline_core_bytes"])
            core_u8 = int(row["global_core_bytes"])
            if (baseline, core_u8) != (z * (48 + 8 * h), z * (48 + h)):
                raise ValueError(f"Unexpected TRAIL core sizes for {key}")
            totals[key] = baseline, core_u8
    if totals.keys() != {(h, z) for h in (2, HOPS, 6) for z in BLOCK_SIZES}:
        raise ValueError("Incomplete TRAIL 1B comparison grid")
    return totals

def read_storage(input_file, scheme, scenario, fields):
    rows = {}
    with input_file.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if (row["scheme"], row["scenario"], row["hops"]) != (scheme, scenario, str(HOPS)):
                continue
            count = int(row["transactions_per_block"])
            if count in rows:
                raise ValueError(f"Duplicate {scheme} result for {count} transactions")
            _, keys, signature, identifier = fields
            expected = {
                "measurement_type": "assumption_based_estimate",
                "onchain_evidence_count": str(count),
                "path_identity_bytes": str(keys),
                "path_signature_bytes": str(signature),
                "path_identifier_bytes": str(identifier),
                "path_proof_bytes": str(identifier),
                "path_reward_share_bytes": "0",
                "total_path_storage_bytes": str(count * sum(fields)),
            }
            if any(row[key] != value for key, value in expected.items()):
                raise ValueError(f"Unexpected {scheme} model for {count} transactions")
            rows[count] = row
    if rows.keys() != set(BLOCK_SIZES):
        raise ValueError(f"Incomplete {scheme} comparison grid")
    return rows


def result_row(scheme, count, fields, measurement, source, assumptions, *, table_entries=0):
    index, relay_key, signature, identifier = fields
    per_path = sum(fields)
    table_bytes = table_entries * GLOBAL_INDEX_BYTES
    per_block = count * per_path + table_bytes
    return {
        "scheme": scheme,
        "scenario": "full_evidence_retention",
        "measurement_type": measurement,
        "transactions_per_block": count,
        "validator_count": VALIDATORS,
        "hops": HOPS,
        "onchain_evidence_count": count,
        "index_bytes_per_path": index,
        "relay_public_key_bytes_per_path": relay_key,
        "signature_bytes_per_path": signature,
        "identifier_bytes_per_path": identifier,
        "validator_table_entries_per_block": table_entries,
        "validator_table_bytes_per_block": table_bytes,
        "core_evidence_bytes_per_path": per_path,
        "core_evidence_bytes_per_block": per_block,
        "core_evidence_kb_per_block": f"{per_block / 1000:.8f}",
        "core_evidence_kib_per_block": f"{per_block / 1024:.8f}",
        "source_reference": source,
        "assumptions": assumptions,
    }


def build_comparison(compression_file, ersoy_file, plutus_file=FULL_RETENTION):
    if not 1 <= VALIDATORS <= 256:
        raise ValueError("The full validator table must fit in 1 B local indices")
    trail = read_trail_u8(compression_file)
    ersoy = read_storage(ersoy_file, "Ersoy", "protocol_native", ERSOY_FIELDS)
    plutus = read_storage(plutus_file, "Plutus", "full_evidence_retention", PLUTUS_FIELDS)
    source = compression_file.resolve()
    if source.is_relative_to(ROOT):
        source = source.relative_to(ROOT)
    rows = []
    for count in BLOCK_SIZES:
        _, compressed = trail[HOPS, count]
        if compressed != count * (HOPS + SIGNATURE_BYTES):
            raise ValueError(f"TRAIL source fields disagree with the 48 B fixture for {count} transactions")
        rows.append(result_row(
            "TRAIL", count, (HOPS, 0, SIGNATURE_BYTES, 0), "protocol_encoding_model",
            f"{source.as_posix()} (roster_high, path index widths and 48 B signature)",
            "One path per transaction with one 48 B BLS aggregate signature. "
            "The shared table budgets 8 B per validator for 100 validators.",
            table_entries=VALIDATORS,
        ))
        rows.append(result_row(
            "Ersoy", count, ERSOY_FIELDS, ersoy[count]["measurement_type"],
            ersoy[count]["source_reference"],
            "Plain-key Combined model. Three 33 B compressed SEC1 secp256k1 relay keys and one 64 B compact ECDSA "
            "client signature on the transaction and path identifier. Reconstruct the identifier from the "
            "leader credential, leader key, and ordered relay keys. Original transaction authorization excluded.",
        ))
        rows.append(result_row(
            "Plutus", count, PLUTUS_FIELDS, plutus[count]["measurement_type"],
            plutus[count]["source_reference"],
            "Full retention of one propagation record per transaction. Each hop adds a 32 B public key "
            "and a 64 B signature. The Plutus storage result is conditional on this retention policy.",
        ))
    return rows


def render(rows):
    configure_style()
    fig, axis = plt.subplots(figsize=(3.45, 2.55))
    fig.subplots_adjust(left=0.15, right=0.975, top=0.97, bottom=0.19)
    axis.set_axisbelow(True)
    offsets = (-0.26, 0, 0.26)
    for (scheme, color), offset in zip(SERIES_STYLES.items(), offsets, strict=True):
        values = [row["core_evidence_bytes_per_block"] / 1000 for row in rows if row["scheme"] == scheme]
        bars = axis.bar([group + offset for group in range(len(BLOCK_SIZES))], values, width=0.235,
                        color=color, edgecolor=color, linewidth=0.35, label=scheme)
        labels = axis.bar_label(bars, fmt="{:,.1f}", padding=2, fontsize=6.3)
        for label in labels:
            label.set_bbox({"facecolor": "white", "edgecolor": "none", "pad": 0.2})
    axis.set_ylim(0, 1600)
    axis.set_xlim(-0.52, 2.52)
    axis.set_yticks(range(0, 1601, 200))
    axis.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    axis.set_xticks(range(len(BLOCK_SIZES)), [f"{count:,}" for count in BLOCK_SIZES])
    axis.set_xlabel("Transactions per Block")
    axis.set_ylabel("Block Size Expansion (KB)", fontsize=8.6)
    decorate(axis)
    axis.get_legend().set_loc("upper left")
    axis.get_legend().set_alignment("left")
    fig.canvas.draw()
    clearance = axis.yaxis.label.get_window_extent().x0
    margin = 3 * fig.dpi / 72
    if clearance < margin:
        fig.subplots_adjust(left=fig.subplotpars.left + (margin - clearance) / fig.bbox.width)
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compression", type=Path, default=COMPRESSION)
    parser.add_argument("--ersoy-data", type=Path, default=INPUT)
    parser.add_argument("--plutus-data", type=Path, default=FULL_RETENTION)
    parser.add_argument("--csv", type=Path, help="Also export the underlying data to a new CSV")
    parser.add_argument("--pdf", type=Path, default=OUTPUT_PDF)
    args = parser.parse_args()
    rows = build_comparison(args.compression, args.ersoy_data, args.plutus_data)
    png_path = args.pdf.with_suffix(".png")
    for path in (args.csv, args.pdf, png_path):
        if path is not None and path.exists():
            raise FileExistsError(path)
    args.pdf.parent.mkdir(parents=True, exist_ok=True)
    if args.csv is not None:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("x", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    fig = render(rows)
    with args.pdf.open("xb") as handle:
        fig.savefig(handle, format="pdf", metadata={"Title": "Four-hop Core Path Evidence Storage",
                                                    "CreationDate": None})
    with png_path.open("xb") as handle:
        fig.savefig(handle, format="png", dpi=300)
    plt.close(fig)


if __name__ == "__main__":
    main()
