#!/usr/bin/env python3
"""Run paired TRAIL Devnet wire or metadata-cache pilots at a fixed load."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

import run_r1_1_path_performance as pilot
from report_r1_1_path_performance import extract_metrics, histogram_quantiles, write_csv

ROOT = Path(__file__).resolve().parents[1]
SUITE = "trail_compact_metadata_64txslot_20261123"
METRICS = {
    f"sidecar_{direction}_{field}": f"trail_tx_metadata_wire_{direction}_{field}"
    for direction in ("sent", "received")
    for field in ("bytes", "count")
}


def collect_metrics(summary, collect_formal_prometheus):
    result = collect_formal_prometheus(summary)
    if "error" in result:
        return result
    for name, metric in METRICS.items():
        try:
            def samples(at):
                return {
                    item["metric"]["instance"]: int(float(item["value"][1]))
                    for item in pilot.devnet.prometheus_query(result["endpoint"], metric, at)
                }

            before = samples(result["start_unix"])
            after = samples(result["end_unix"])
            nodes = len(summary["endpoints"]["el_rpcs"])
            if before.keys() != after.keys() or len(after) != nodes:
                raise ValueError(f"metric present at both boundaries on {len(before.keys() & after.keys())}/{nodes} nodes")
            delta = {node: after[node] - before[node] for node in before}
            if any(value < 0 for value in delta.values()):
                raise ValueError("counter reset inside measurement window")
            result[name] = sum(delta.values())
        except (OSError, KeyError, ValueError) as exc:
            result[name] = None
            result[f"{name}_error"] = str(exc)
    return result


def collect_cache_metrics(summary, result):
    if "error" in result:
        return
    endpoint = result["endpoint"]
    start, end = result["start_unix"], result["end_unix"]
    nodes = len(summary["endpoints"]["el_rpcs"])
    for name, metric in (
        ("cache_payload_bytes_per_geth", "trail_tx_metadata_cache_payload_bytes"),
        ("cache_entries_per_geth", "trail_tx_metadata_cache_entries"),
        ("geth_runtime_memory_bytes_per_node", "system_memory_held"),
        ("geth_heap_used_bytes_per_node", "system_memory_used"),
    ):
        try:
            samples = pilot.devnet.prometheus_query(endpoint, metric, end)
            if len(samples) != nodes:
                raise ValueError(f"{metric}: {len(samples)}/{nodes} nodes")
            result[name] = sum(float(sample["value"][1]) for sample in samples) / nodes
        except (KeyError, OSError, ValueError) as exc:
            result.setdefault("cache_observation_errors", []).append(str(exc))
    for name, metric, grouping in (
        ("lighthouse_gossip_sent_bytes", "gossipsub_topic_msg_sent_bytes_total", "topic_hash"),
        ("lighthouse_rpc_requests", "libp2p_rpc_requests_total", "type"),
        ("lighthouse_libp2p_transport_bytes", "libp2p_bandwidth_bytes_total", "direction"),
    ):
        try:
            def snapshot(at):
                return {
                    tuple(sorted(sample["metric"].items())): float(sample["value"][1])
                    for sample in pilot.devnet.prometheus_query(endpoint, metric, at)
                }

            before, after = snapshot(start), snapshot(end)
            if not after:
                raise ValueError(f"no series for {metric}")
            if not before.keys() <= after.keys():
                raise ValueError(f"missing series at end for {metric}")
            totals = {}
            for labels, value in after.items():
                group = dict(labels)[grouping]
                if grouping == "topic_hash":
                    group = group.split("/")[-2]
                delta = value - before.get(labels, 0)
                if delta < 0:
                    raise ValueError(f"counter reset for {metric}")
                totals[group] = totals.get(group, 0) + int(delta)
            result[name] = totals
        except (IndexError, KeyError, OSError, ValueError) as exc:
            result.setdefault("cache_observation_errors", []).append(str(exc))


def client_network_rates(path, window, nodes):
    samples = []
    for line in path.read_text().splitlines():
        sample = json.loads(line)
        if window["start_unix"] <= sample["ts"] < window["end_unix"]:
            samples.append(sample)
    first, last = samples[0], samples[-1]
    seconds = last["ts"] - first["ts"]
    rates = {}
    for kind, label in (("el", "geth"), ("cl", "lighthouse")):
        def counters(sample):
            return {
                item["TrailService"]: [
                    pilot.devnet.parse_bytes(value) for value in item["NetIO"].split("/")
                ]
                for item in sample["docker"] if item.get("TrailKind") == kind
            }

        before, after = counters(first), counters(last)
        if before.keys() != after.keys() or len(after) != nodes or seconds <= 0:
            raise ValueError(f"incomplete Docker network counters for {label}")
        for index, direction in enumerate(("rx", "tx")):
            delta = [after[node][index] - before[node][index] for node in before]
            if any(value < 0 for value in delta):
                raise ValueError(f"Docker network counter reset for {label}")
            rates[f"{label}_{direction}_mib_s_per_node"] = sum(delta) / nodes / seconds / 2**20
        peaks = {}
        for sample in samples:
            for item in sample["docker"]:
                if item.get("TrailKind") == kind:
                    service = item["TrailService"]
                    memory = pilot.devnet.parse_bytes(item["MemUsage"].split("/")[0])
                    peaks[service] = max(peaks.get(service, 0), memory)
        rates[f"{label}_peak_memory_mib_per_node"] = sum(peaks.values()) / nodes / 2**20
    return rates


def summarize(raw_root):
    raw_root = raw_root.resolve()
    manifest = json.loads((raw_root / "manifest.json").read_text())
    run = manifest["runs"][0]
    row = {
        "mode": manifest["config"]["metadata_mode"],
        "status": run["status"],
        "error": run.get("error", ""),
    }
    source = raw_root / run["run_id"] / "summary.json"
    if source.exists():
        summary = json.loads(source.read_text())
        if "formal_experiment" in summary:
            formal = summary["formal_experiment"]
            row.update(extract_metrics(summary))
            window = summary["workload"]["measurement_window"]
            row["measurement_start_slot"] = window["start_slot"]
            row["measurement_end_slot"] = window["end_slot"]
            row.update(client_network_rates(source.with_name("resources.jsonl"), window, row["observed_nodes"]))
            prom = formal["prometheus"]
            for name in METRICS:
                row[name] = prom.get(name)
            for name in ("cache_payload_bytes_per_geth", "cache_entries_per_geth",
                         "geth_runtime_memory_bytes_per_node", "geth_heap_used_bytes_per_node"):
                if name in prom:
                    row[name] = prom[name]
            for metric in ("path_bls_verify", "block_bls_verify"):
                observations = prom.get(f"{metric}_count", 0)
                if observations:
                    quantiles = histogram_quantiles(prom[f"{metric}_bucket_deltas"], observations)
                    for percentile in ("p95", "p99"):
                        row[f"{metric}_{percentile}_ms"] = quantiles[f"{percentile}_estimate_ms"]
            for direction in ("sent", "received"):
                count = row[f"sidecar_{direction}_count"]
                if count and row[f"sidecar_{direction}_bytes"] is not None:
                    row[f"sidecar_{direction}_mean_bytes"] = row[f"sidecar_{direction}_bytes"] / count
            workload = summary["workload"]
            row["planned_transactions"] = window["target_transaction_count"]
            row["successful_transactions"] = workload["success_count"]
            row["final_success_pct"] = 100 * workload["final_inclusion_ratio"]
            row["formal_seconds"] = prom["end_unix"] - prom["start_unix"]
            if "lighthouse_libp2p_transport_bytes" in prom:
                transport = prom["lighthouse_libp2p_transport_bytes"]
                for direction, name in (("Outbound", "tx"), ("Inbound", "rx")):
                    if direction in transport:
                        row[f"lighthouse_libp2p_{name}_mib_s_per_node"] = (
                            transport[direction] / row["observed_nodes"] / row["formal_seconds"] / 2**20
                        )
            row["live_certificate_audit"] = run.get("per_path_certificate_audit")
            audit = source.with_name("certificate_offline_audit.json")
            if audit.exists():
                offline = json.loads(audit.read_text())
                row["offline_bls_audit_passed"] = offline["passed"]
                row["offline_bls_certificates"] = offline["certificates"]
            transaction_audit = source.with_name("transaction_audit.json")
            if transaction_audit.exists():
                row["transaction_audit_passed"] = json.loads(transaction_audit.read_text())["passed"]
            row["summary"] = str(source.relative_to(ROOT))
    return row


def run_trial(args):
    raw = ROOT / "results/raw" / f"{args.suite}_{args.mode}"
    raw.mkdir(parents=True, exist_ok=True)
    config_path = raw / "config.json"
    if not args.dry_run and (raw / "manifest.json").exists():
        raise RuntimeError(f"{raw} is already populated; choose another suite name")
    config = {
        "suite": raw.name,
        "metadata_mode": args.mode,
        "trace_beacon_gossip": args.trace_beacon_gossip,
        "certificate_scheme": "per_path_v1",
        "verifier": "independent_paths_with_validated_registry_cache",
        "nodes": [8],
        "loads_tx_per_slot": [args.tx_per_slot],
        "topologies": ["ba"],
        "variants": ["baseline" if args.mode == "pos-traffic" else "trail"],
        "seeds": [0],
        "validators_per_node": 1,
        "seconds_per_slot": 3,
        "slots_per_epoch": 8,
        "warmup_epochs": 2,
        "measurement_epochs": 2,
        "resource_sample_interval_seconds": 1.0,
        "prometheus_scrape_interval_seconds": 1.0,
        "send_concurrency": 64,
        "receipt_concurrency": 64,
        "receipt_timeout_seconds": 90,
        "finality_timeout_seconds": 360,
        "randomize_order": False,
        "geth_image": args.geth_image,
        "lighthouse_image": args.lighthouse_image,
        "smoke_first": False,
        "stop_owned_engine_on_exit": True,
        "raw_tx_target_bytes": 540,
        "report_script": str(Path(__file__).resolve()),
    }
    config_path.write_text(json.dumps(config, indent=2) + "\n")

    class MetadataPilotSpec(pilot.SizedPilotSpec):
        @property
        def enclave(self):
            return f"trail-sidecar-{args.mode}-n{self.nodes}-l{self.load_tx_per_slot}-s{self.seed}"

    run = pilot.devnet.run

    def run_with_receipt_cutoff(command, *, check=True):
        if command[1:3] == ["experiments/trail_devnet_runner.py", "run"]:
            command = [
                *command, "--warmup-tx-count", "256", "--receipt-observation-seconds", "30",
            ]
        return run(command, check=check)

    generate = pilot.devnet.generate_args

    def generate_mode(spec, public, private, output):
        generate(spec, public, private, output)
        if args.trace_beacon_gossip:
            text = output.read_text()
            marker = "    cl_extra_env_vars:\n"
            if marker not in text:
                text = text.replace("    cl_image: trail/lighthouse:dev\n",
                                    "    cl_image: trail/lighthouse:dev\n" + marker)
            if text.count(marker) != 1:
                raise RuntimeError("missing unique Lighthouse configuration stanza")
            log_filter = "warn,libp2p_gossipsub::behaviour=debug,libp2p_gossipsub::handler=debug"
            output.write_text(text.replace(marker, marker + f'      RUST_LOG: "{log_filter}"\n'))
        if spec.variant == "baseline":
            return
        text = output.read_text()
        marker = "    el_extra_env_vars:\n"
        if text.count(marker) != 1:
            raise RuntimeError("missing unique Geth configuration stanza")
        wire = int(args.mode != "json")
        cache = int(args.mode == "cache-snappy")
        settings = (
            f'      TRAIL_COMPACT_TX_METADATA: "{wire}"\n'
            f'      TRAIL_COMPRESS_TX_METADATA_CACHE: "{cache}"\n'
        )
        output.write_text(text.replace(marker, marker + settings))

    collect = pilot.devnet.collect_formal_prometheus

    def collect_trial_metrics(summary):
        result = collect_metrics(summary, collect)
        if args.mode.startswith("cache-") or args.mode == "pos-traffic":
            collect_cache_metrics(summary, result)
        return result

    pilot.devnet.collect_formal_prometheus = collect_trial_metrics
    if args.trace_beacon_gossip:
        save_logs = pilot.save_client_logs

        def save_gossip_logs(folder):
            save_logs(folder)
            path = folder / "resources.jsonl"
            if not path.exists() or not path.stat().st_size:
                return
            with path.open() as source:
                containers = json.loads(next(source))["client_containers"]
            for container, service in containers.items():
                if service.startswith("cl-"):
                    source = f"{container}:/data/lighthouse/beacon-data/beacon/logs/libp2p.log"
                    target = folder / "client_logs" / f"{service}.libp2p.log"
                    subprocess.run(["docker", "cp", source, str(target)], check=True)

        pilot.save_client_logs = save_gossip_logs
    pilot.devnet.generate_args = generate_mode
    pilot.devnet.run = run_with_receipt_cutoff
    pilot.SizedPilotSpec = MetadataPilotSpec
    sys.argv[1:] = ["--config", str(config_path), "--package", str(args.package)]
    if args.dry_run:
        sys.argv.append("--dry-run")
    return pilot.main()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--mode", choices=("json", "compact", "cache-plain", "cache-snappy", "pos-traffic"))
    mode.add_argument("--compare", action="store_true")
    mode.add_argument("--compare-cache", action="store_true")
    mode.add_argument("--root", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--suite", default=SUITE)
    parser.add_argument("--tx-per-slot", type=int, default=64)
    parser.add_argument("--trace-beacon-gossip", action="store_true",
                        help="archive Lighthouse gossipsub traces before removing the enclave")
    parser.add_argument("--package", type=Path, default=Path("/home/wujian/ethereum-package"))
    parser.add_argument("--geth-image", default="trail/geth:compact-metadata-20261123")
    parser.add_argument("--lighthouse-image", default="trail/lighthouse:u8-txref-64txslot-20261123")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.tx_per_slot < 1:
        parser.error("--tx-per-slot must be positive")
    if args.root:
        summarize(args.root)
        return 0
    if args.compare or args.compare_cache:
        modes = ("cache-plain", "cache-snappy") if args.compare_cache else ("json", "compact")
        if args.compare_cache and (ROOT / "results/raw" / f"{args.suite}_pos-traffic/manifest.json").exists():
            modes = ("pos-traffic", *modes)
        rows = [summarize(ROOT / "results/raw" / f"{args.suite}_{mode}")
                for mode in modes]
        if all("summary" in row for row in rows):
            summaries = [json.loads((ROOT / row["summary"]).read_text()) for row in rows]
            hashes = [[tx.get("tx_hash") for tx in summary["workload"]["txs"]]
                      for summary in summaries]
            for row in rows:
                row["same_workload_transaction_hashes"] = all(candidate == hashes[0] for candidate in hashes[1:])
                for direction in ("tx", "rx"):
                    row[f"combined_{direction}_mib_s_per_node"] = (
                        row[f"geth_{direction}_mib_s_per_node"]
                        + row[f"lighthouse_{direction}_mib_s_per_node"]
                    )
        output = ROOT / "results/processed" / args.suite
        output.mkdir(parents=True, exist_ok=True)
        write_csv(output / "comparison.csv", rows)
        if args.compare_cache and all("summary" in row for row in rows):
            traffic = []
            for row, summary in zip(rows, summaries):
                prom = summary["formal_experiment"]["prometheus"]
                for metric, scope in (
                    ("lighthouse_gossip_sent_bytes", "publish and partial messages; excludes forwarded messages"),
                    ("lighthouse_rpc_requests", "received RPC request count"),
                    ("lighthouse_libp2p_transport_bytes", "libp2p transport bytes"),
                ):
                    for topic, value in sorted(prom.get(metric, {}).items()):
                        traffic.append(dict(mode=row["mode"], metric=metric, topic=topic,
                                            value=value, measurement_scope=scope))
            write_csv(output / "lighthouse_traffic.csv", traffic)
        return int(any(not all(row.get(name) is not None for name in METRICS) for row in rows))
    return run_trial(args)


if __name__ == "__main__":
    raise SystemExit(main())
