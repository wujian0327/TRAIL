"""Summarize the paper Devnet measurement window and BLS timing counters."""

import csv
import math
from statistics import mean


def histogram_quantiles(buckets, expected_count):
    """Interpolate P95 and P99 from validated cumulative histogram counts."""
    if not buckets:
        if expected_count != 0:
            raise ValueError("missing histogram with nonzero count")
        return {"histogram_valid": True, "sample_count": 0,
                "p95_estimate_ms": None, "p99_estimate_ms": None}

    boundaries = [float(bucket["le"]) for bucket in buckets]
    counts = [float(bucket["count"]) for bucket in buckets]
    if (boundaries != sorted(set(boundaries)) or boundaries[-1] != math.inf
            or any(not math.isfinite(b) or b <= 0 for b in boundaries[:-1])):
        raise ValueError("invalid histogram boundaries")
    if any(not math.isfinite(c) or c < 0 or abs(c - round(c)) > 1e-6 for c in counts):
        raise ValueError("invalid histogram counts")
    if any(right < left for left, right in zip(counts, counts[1:])):
        raise ValueError("nonmonotone cumulative histogram")
    if not math.isclose(counts[-1], expected_count, rel_tol=1e-9, abs_tol=1e-7):
        raise ValueError("histogram +Inf bucket disagrees with the event counter")

    sample_count = counts[-1]
    result = {
        "histogram_valid": True,
        "sample_count": int(round(sample_count)),
        "histogram_bucket_count": len(buckets),
    }
    for label, proportion in (("p95", 0.95), ("p99", 0.99)):
        estimate = lower = upper = None
        previous_boundary = previous_count = 0.0
        if sample_count:
            rank = proportion * sample_count
            for boundary, count in zip(boundaries, counts):
                if count >= rank:
                    lower = previous_boundary * 1000
                    if math.isfinite(boundary):
                        upper = boundary * 1000
                        fraction = (rank - previous_count) / (count - previous_count)
                        estimate = 1000 * (previous_boundary + fraction * (boundary - previous_boundary))
                    break
                previous_boundary, previous_count = boundary, count
        result[f"{label}_estimate_ms"] = estimate
        result[f"{label}_bucket_lower_ms"] = lower
        result[f"{label}_bucket_upper_ms"] = upper
        result[f"{label}_unbounded_tail"] = bool(sample_count and upper is None)
    return result


def extract_metrics(summary):
    window = summary["workload"]["measurement_window"]
    formal = summary["formal_experiment"]
    spec, resources, prometheus = (formal[key] for key in ["spec", "resources", "prometheus"])
    blocks = summary["blocks"]["audit_rows"]
    txs = sum(block["block_transaction_count"] for block in blocks)
    missing = sum(block["missing_evidence_transaction_count"] for block in blocks)
    certificates = txs - missing
    eligible = sum(block["valid_evidence_unique_transaction_count"] for block in blocks)
    baseline = spec["variant"] == "baseline"
    lat = dict(sample_count=0, p95_estimate_ms=None, p99_estimate_ms=None)
    if not baseline:
        lat = histogram_quantiles(prometheus["evidence_verify_bucket_deltas"], prometheus["evidence_verify_count"])
    row = dict(
        variant=spec["variant"], seed=spec["seed"], target_tx_per_slot=spec["load_tx_per_slot"],
        formal_window_seconds=window["duration_seconds"], target_tx_per_second=spec["load_tx_per_slot"] / spec["seconds_per_slot"],
        submitted_in_window=window["sent_in_window_count"], included_in_window=window["included_in_window_count"],
        submitted_tx_per_second=window["sent_in_window_count"] / window["duration_seconds"],
        included_tx_per_second=window["included_in_window_count"] / window["duration_seconds"],
        included_tx_per_slot=window["throughput_tx_per_slot"],
        block_ssz_kib=mean(block["block_ssz_bytes"] for block in blocks) / 1024,
        evidence_payload_kib=mean(block["evidence_ssz_bytes"] for block in blocks) / 1024,
        transactions_in_canonical_window_blocks=txs,
        mean_transactions_per_canonical_block=txs / len(blocks),
        evidence_certificates=certificates, evidence_coverage_pct=None if baseline or not txs else 100 * certificates / txs,
        missing_certificates=None if baseline else txs - certificates,
        scoring_eligible_certificates=None if baseline else eligible,
        peak_memory_mib_per_node=resources["per_node_memory_peak_mean_bytes"] / 2**20,
        network_rx_mib_per_node=resources["per_node_network_rx_delta_mean_bytes"] / 2**20,
        network_tx_mib_per_node=resources["per_node_network_tx_delta_mean_bytes"] / 2**20,
        network_mib_per_node=(resources["per_node_network_rx_delta_mean_bytes"] + resources["per_node_network_tx_delta_mean_bytes"]) / 2**20,
        resource_samples=resources["samples"], resource_sample_span_seconds=resources["sample_span_seconds"],
        observed_nodes=resources["node_count"],
        verification_events=lat["sample_count"], p95_ms=lat["p95_estimate_ms"], p99_ms=lat["p99_estimate_ms"],
        p95_bucket_lower_ms=lat.get("p95_bucket_lower_ms"), p95_bucket_upper_ms=lat.get("p95_bucket_upper_ms"),
        p99_bucket_lower_ms=lat.get("p99_bucket_lower_ms"), p99_bucket_upper_ms=lat.get("p99_bucket_upper_ms"),
        histogram_valid=lat.get("histogram_valid"), histogram_unbounded_tail=lat.get("p99_unbounded_tail"),
        p95_unbounded_tail=lat.get("p95_unbounded_tail"), p99_unbounded_tail=lat.get("p99_unbounded_tail"),
        verify_mean_ms=None if baseline else prometheus["evidence_verify_mean_seconds"] * 1000,
        missed_slots=summary["blocks"]["missed_slots"],
        acceptance_passed=formal["acceptance"]["passed"], measurement_quality_passed=formal["measurement_quality"]["passed"],
    )
    if gini := summary.get("validator_gini"):
        row["validator_gini_status"] = gini["status"]
        row["validator_gini_same_endpoint_cohort"] = gini.get("same_endpoint_cohort")
        by_slot = {sample["slot"]: sample for sample in gini["snapshots"]}
        for label in ("pre", "post"):
            snapshot = by_slot.get(gini[f"{label}_slot"])
            if snapshot:
                row[f"validator_gini_slot_{label}"] = snapshot["slot"]
                for name in ("validator_count", "effective_stake_gini", "beacon_balance_gini"):
                    row[f"{name}_{label}"] = snapshot[name]
        for metric in ("effective_stake_gini", "beacon_balance_gini"):
            row[f"{metric}_delta"] = gini.get(f"{metric}_delta")
    return row


def write_csv(path, rows):
    if not rows:
        path.write_text("")
        return
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=sorted({key for row in rows for key in row}))
        writer.writeheader()
        writer.writerows(rows)
