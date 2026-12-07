#!/usr/bin/env python3
"""Run resumable frozen-v1 Kurtosis experiment matrices."""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from frozen_devnet_acceptance import artifact_checks, report, static_checks
from run_frozen_devnet_smoke import (
    collect_build_provenance,
    collect_geth_statuses,
    command_env,
    enrich_irrecoverable_costs,
    ensure_registry,
    query_geth_statuses,
    remove_enclave,
)


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PACKAGE = Path("/tmp/ethereum-package")
VARIANTS = ("baseline", "pathobs", "fee_only", "bonus_only", "trail")


@dataclass(frozen=True)
class RunSpec:
    suite: str
    variant: str
    nodes: int
    load_tx_per_slot: int
    topology: str
    seed: int
    validators_per_node: int
    seconds_per_slot: int
    slots_per_epoch: int
    warmup_epochs: int
    measurement_epochs: int
    resource_interval: float
    receipt_timeout: int
    finality_timeout: int
    send_concurrency: int = 0
    receipt_concurrency: int = 0
    prometheus_scrape_interval: float = 15.0

    @property
    def run_id(self) -> str:
        return (
            f"{self.variant}_{self.topology}_n{self.nodes}_"
            f"load{self.load_tx_per_slot}_seed{self.seed}"
        )

    @property
    def enclave(self) -> str:
        return ("ts-fv1-" + self.run_id.replace("_", "-"))[:58]

    @property
    def tx_count(self) -> int:
        return self.load_tx_per_slot * self.slots_per_epoch * self.measurement_epochs

    @property
    def warmup_tx_count(self) -> int:
        return self.load_tx_per_slot * self.slots_per_epoch * self.warmup_epochs

    @property
    def tx_interval_seconds(self) -> float:
        return self.seconds_per_slot / float(self.load_tx_per_slot)


def load_config(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())


def parse_csv_override(raw: str | None, cast: Any) -> list[Any] | None:
    if not raw:
        return None
    return [cast(item.strip()) for item in raw.split(",") if item.strip()]


def specs_from_config(config: dict[str, Any], args: argparse.Namespace) -> list[RunSpec]:
    variants = parse_csv_override(args.variants, str) or list(config["variants"])
    unknown = sorted(set(variants) - set(VARIANTS))
    if unknown:
        raise ValueError(f"unknown variants: {','.join(unknown)}")
    seeds = parse_csv_override(args.seeds, int) or [int(value) for value in config["seeds"]]
    nodes = parse_csv_override(args.nodes, int) or [int(value) for value in config["nodes"]]
    loads = parse_csv_override(args.loads, int) or [int(value) for value in config["loads_tx_per_slot"]]
    topologies = parse_csv_override(args.topologies, str) or list(config["topologies"])
    specs = [
        RunSpec(
            suite=str(config["suite"]),
            variant=variant,
            nodes=node_count,
            load_tx_per_slot=load,
            topology=topology,
            seed=seed,
            validators_per_node=int(config["validators_per_node"]),
            seconds_per_slot=int(config["seconds_per_slot"]),
            slots_per_epoch=int(config["slots_per_epoch"]),
            warmup_epochs=int(config["warmup_epochs"]),
            measurement_epochs=int(config["measurement_epochs"]),
            resource_interval=float(config["resource_sample_interval_seconds"]),
            receipt_timeout=int(config["receipt_timeout_seconds"]),
            finality_timeout=int(config["finality_timeout_seconds"]),
            send_concurrency=int(config.get("send_concurrency", 0)),
            receipt_concurrency=int(config.get("receipt_concurrency", 0)),
            prometheus_scrape_interval=float(config.get("prometheus_scrape_interval_seconds", 15.0)),
        )
        for variant, node_count, load, topology, seed in itertools.product(
            variants, nodes, loads, topologies, seeds
        )
    ]
    if config.get("randomize_order", True):
        random.Random(int(config.get("order_seed", 0))).shuffle(specs)
    return specs


def run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    print("$ " + " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=ROOT, env=command_env(), check=check, text=True)


def generate_args(spec: RunSpec, public_registry: Path, private_registry: Path, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    run(
        [
            sys.executable,
            "scripts/trail_devnet_args.py",
            "--mode",
            spec.variant,
            "--count",
            str(spec.nodes),
            "--validator-count",
            str(spec.validators_per_node),
            "--maxpeers",
            str(max(8, spec.nodes)),
            "--enable-observability",
            "--prometheus-scrape-interval-seconds",
            str(spec.prometheus_scrape_interval),
            "--label",
            spec.run_id,
            "--public-registry",
            str(public_registry),
            "--private-registry",
            str(private_registry),
            "--out",
            str(output),
        ]
    )


def parse_el_rpc_endpoints(inspect_text: str) -> list[str]:
    current = ""
    endpoints: dict[str, str] = {}
    service_re = re.compile(r"^\s*[0-9a-f]{12}\s+(\S+)\s+(.*)$")
    port_re = re.compile(
        r"rpc:\s+\d+/(?:tcp|udp)\s+->\s+(?:http://)?127\.0\.0\.1:(\d+)"
    )
    for line in inspect_text.splitlines():
        match = service_re.match(line)
        if match:
            current = match.group(1)
            tail = match.group(2)
        elif current:
            tail = line.strip()
        else:
            continue
        port_match = port_re.search(tail)
        if current.startswith("el-") and port_match:
            endpoints[current] = f"http://127.0.0.1:{port_match.group(1)}"
    return [endpoints[name] for name in sorted(endpoints)]


def preflight_geth(spec: RunSpec) -> list[dict[str, Any]]:
    inspected = subprocess.check_output(
        ["kurtosis", "enclave", "inspect", spec.enclave],
        cwd=ROOT,
        env=command_env(),
        text=True,
    )
    endpoints = parse_el_rpc_endpoints(inspected)
    if len(endpoints) != spec.nodes:
        raise RuntimeError(
            f"Geth preflight discovered {len(endpoints)} EL endpoints, expected {spec.nodes}"
        )

    deadline = time.monotonic() + 30.0
    last_error = "unknown error"
    while time.monotonic() < deadline:
        try:
            statuses = query_geth_statuses(endpoints)
            break
        except Exception as exc:
            last_error = str(exc)
            if "-32601" in last_error or "does not exist" in last_error:
                raise RuntimeError(
                    "Geth frozen-v1 preflight failed; rebuild trail/geth:dev: "
                    + last_error
                ) from exc
            time.sleep(1.0)
    else:
        raise RuntimeError("Geth frozen-v1 preflight timed out: " + last_error)

    violations = [
        status
        for status in statuses
        if status.get("enabled") is not True
        or status.get("dynamic_relay_epoch") is not True
        or int(status.get("seconds_per_slot", 0)) != spec.seconds_per_slot
        or int(status.get("slots_per_epoch", 0)) != spec.slots_per_epoch
    ]
    if violations:
        raise RuntimeError(f"Geth frozen-v1 preflight configuration mismatch: {violations}")
    print(f"Geth frozen-v1 preflight passed for {len(statuses)} EL nodes", flush=True)
    return statuses


def monitor_log_tail(path: Path, limit: int = 4000) -> str:
    if not path.exists():
        return "monitor log missing"
    text = path.read_text(errors="replace")
    return text[-limit:]


def start_monitor(spec: RunSpec, output: Path) -> tuple[subprocess.Popen[str], Any]:
    log_path = output.with_suffix(".log")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("")
    log_handle = log_path.open("w")
    duration = spec.finality_timeout + (
        spec.warmup_epochs + spec.measurement_epochs + 4
    ) * spec.slots_per_epoch * spec.seconds_per_slot
    process = subprocess.Popen(
        [
            sys.executable,
            "experiments/monitor_devnet_bottleneck.py",
            "--enclave",
            spec.enclave,
            "--output",
            str(output),
            "--interval",
            str(spec.resource_interval),
            "--duration",
            str(duration),
        ],
        cwd=ROOT,
        env=command_env(),
        text=True,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
    )
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        returncode = process.poll()
        if returncode is not None:
            log_handle.close()
            raise RuntimeError(
                f"resource monitor failed during startup (exit={returncode}): "
                + monitor_log_tail(log_path)
            )
        if output.exists() and output.stat().st_size > 0:
            return process, log_handle
        time.sleep(0.25)

    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
    log_handle.close()
    raise RuntimeError(
        "resource monitor did not produce its first sample within 30 seconds: "
        + monitor_log_tail(log_path)
    )


def stop_monitor(process: subprocess.Popen[str] | None, log_handle: Any | None) -> None:
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    if log_handle is not None:
        log_handle.close()


def run_workload(spec: RunSpec, output_root: Path) -> None:
    run(
        [
            sys.executable,
            "experiments/trail_devnet_runner.py",
            "run",
            "--enclave",
            spec.enclave,
            "--run-id",
            spec.run_id,
            "--output-root",
            str(output_root),
            "--n",
            str(spec.nodes),
            "--topology",
            spec.topology,
            "--seed",
            str(spec.seed),
            "--tx-count",
            str(spec.tx_count),
            "--warmup-tx-count",
            str(spec.warmup_tx_count),
            "--tx-interval-seconds",
            f"{spec.tx_interval_seconds:.12f}",
            "--origin-mode",
            "round_robin",
            "--sender-count",
            "0",
            "--send-concurrency",
            str(spec.send_concurrency),
            "--receipt-concurrency",
            str(spec.receipt_concurrency),
            "--receipt-timeout",
            str(spec.receipt_timeout),
            "--wait-receipts-after-send",
            "--seconds-per-slot",
            str(spec.seconds_per_slot),
            "--slots-per-epoch",
            str(spec.slots_per_epoch),
            "--measurement-slots",
            str(spec.slots_per_epoch * spec.measurement_epochs),
            "--warmup-finality-epochs",
            str(spec.warmup_epochs),
            "--wait-finality",
            "--wait-finality-epochs",
            "1",
            "--finality-timeout-seconds",
            str(spec.finality_timeout),
            "--pre-scan-slots",
            "4",
        ]
    )


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = pct / 100.0 * (len(ordered) - 1)
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    fraction = rank - low
    return ordered[low] * (1.0 - fraction) + ordered[high] * fraction


def collect_block_sizes(summary: dict[str, Any]) -> dict[str, Any]:
    audit_rows = summary.get("blocks", {}).get("audit_rows", [])
    if not audit_rows:
        return {"encoding": "unavailable", "samples": []}
    samples = [
        {"slot": int(row["slot"]), "bytes": int(row["block_ssz_bytes"]), "encoding": "ssz"}
        for row in audit_rows
    ]
    sizes = [float(item["bytes"]) for item in samples]
    return {
        "encoding": "ssz",
        "samples": samples,
        "count": len(sizes),
        "mean_bytes": sum(sizes) / len(sizes) if sizes else 0.0,
        "p95_bytes": percentile(sizes, 95),
        "max_bytes": max(sizes, default=0.0),
    }


def prometheus_query(
    endpoint: str, query: str, at: float | None = None
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"query": query}
    if at is not None:
        params["time"] = f"{at:.6f}"
    url = f"{endpoint.rstrip('/')}/api/v1/query?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=15) as response:
        payload = json.loads(response.read())
    return payload.get("data", {}).get("result", [])


def prometheus_sum(endpoint: str, query: str, at: float | None = None) -> float:
    total = 0.0
    for sample in prometheus_query(endpoint, query, at):
        try:
            value = float(sample.get("value", [None, 0])[1])
            if math.isfinite(value):
                total += value
        except (TypeError, ValueError):
            pass
    return total


def prometheus_histogram_delta(
    endpoint: str, metric: str, start_unix: float, end_unix: float
) -> tuple[list[tuple[float, float]], float]:
    query = f"sum by (le) ({metric}_bucket)"
    boundaries: dict[float, list[float]] = {}
    for index, at in enumerate((start_unix, end_unix)):
        for sample in prometheus_query(endpoint, query, at):
            label = sample.get("metric", {}).get("le")
            boundary = math.inf if label == "+Inf" else float(label)
            boundaries.setdefault(boundary, [0.0, 0.0])[index] = float(
                sample.get("value", [None, 0])[1]
            )
    buckets = sorted(
        (boundary, max(0.0, values[1] - values[0]))
        for boundary, values in boundaries.items()
    )
    if not buckets or buckets[-1][1] <= 0:
        return buckets, 0.0
    target = 0.95 * buckets[-1][1]
    previous_boundary = 0.0
    previous_count = 0.0
    for boundary, count in buckets:
        if count >= target:
            if math.isinf(boundary):
                return buckets, previous_boundary
            width_count = count - previous_count
            fraction = (target - previous_count) / width_count if width_count else 0.0
            return buckets, previous_boundary + fraction * (boundary - previous_boundary)
        previous_boundary, previous_count = boundary, count
    return buckets, 0.0


def collect_formal_prometheus(summary: dict[str, Any]) -> dict[str, Any]:
    endpoint = summary.get("endpoints", {}).get("prometheus")
    if not endpoint:
        return {"error": "missing Prometheus endpoint"}
    window = summary.get("workload", {}).get("measurement_window", {})
    start_unix = float(window.get("start_unix", 0.0))
    end_unix = float(window.get("end_unix", 0.0))
    if not (start_unix and end_unix > start_unix):
        return {"error": "missing formal measurement window"}
    verification_metrics = {
        "evidence_verify": "trail_inline_evidence_verify_seconds",
        "path_bls_verify": "trail_path_bls_verify_seconds",
        "block_bls_verify": "trail_block_bls_verify_seconds",
    }
    counters = {
        "gossip_block_verify_delay_ms_sum": "trail_gossip_block_verification_delay_milliseconds",
    }
    for name, metric in verification_metrics.items():
        counters[f"{name}_seconds_sum"] = f"{metric}_sum"
        counters[f"{name}_count"] = f"{metric}_count"
    result: dict[str, Any] = {
        "endpoint": endpoint,
        "start_unix": start_unix,
        "end_unix": end_unix,
        "method": "Prometheus instant-query counter deltas at formal window boundaries",
        "p95_method": "histogram bucket delta with linear interpolation",
    }
    for name, query in counters.items():
        try:
            before = prometheus_sum(str(endpoint), query, start_unix)
            after = prometheus_sum(str(endpoint), query, end_unix)
            result[name] = max(0.0, after - before)
        except Exception as exc:
            result[name] = None
            result[f"{name}_error"] = str(exc)
    for name, metric in verification_metrics.items():
        try:
            buckets, p95 = prometheus_histogram_delta(str(endpoint), metric, start_unix, end_unix)
            result[f"{name}_bucket_deltas"] = [
                {"le": "+Inf" if math.isinf(boundary) else boundary, "count": count}
                for boundary, count in buckets
            ]
            result[f"{name}_p95_seconds"] = p95
        except Exception as exc:
            result[f"{name}_p95_seconds"] = None
            result[f"{name}_p95_seconds_error"] = str(exc)
        count = float(result.get(f"{name}_count") or 0.0)
        total = float(result.get(f"{name}_seconds_sum") or 0.0)
        result[f"{name}_mean_seconds"] = total / count if count else 0.0
    return result

def measurement_quality_checks(
    spec: RunSpec,
    block_sizes: dict[str, Any],
    resources: dict[str, Any],
    prometheus: dict[str, Any],
) -> dict[str, Any]:
    checks = [
        {
            "name": "ssz-block-size-samples",
            "passed": block_sizes.get("encoding") == "ssz"
            and int(block_sizes.get("count", 0)) > 0,
            "detail": f"encoding={block_sizes.get('encoding')}, count={block_sizes.get('count', 0)}",
        },
        {
            "name": "resource-samples",
            "passed": int(resources.get("samples", 0)) >= 2,
            "detail": f"samples={resources.get('samples', 0)}, error={resources.get('error')}",
        },
        {
            "name": "prometheus-available",
            "passed": "error" not in prometheus
            and not any(key.endswith("_error") for key in prometheus),
            "detail": str(
                prometheus.get("error")
                or {
                    key: value
                    for key, value in prometheus.items()
                    if key.endswith("_error")
                }
                or "ok"
            ),
        },
    ]
    verify_count = float(prometheus.get("evidence_verify_count") or 0.0)
    if spec.variant == "baseline":
        checks.append(
            {
                "name": "baseline-no-evidence-verification",
                "passed": verify_count == 0.0,
                "detail": f"count={verify_count}",
            }
        )
    else:
        checks.append(
            {
                "name": "evidence-verification-timing",
                "passed": verify_count > 0.0,
                "detail": f"count={verify_count}",
            }
        )
    return {"passed": all(item["passed"] for item in checks), "checks": checks}


BYTE_UNITS = {
    "b": 1.0,
    "kb": 1_000.0,
    "mb": 1_000_000.0,
    "gb": 1_000_000_000.0,
    "kib": 1024.0,
    "mib": 1024.0**2,
    "gib": 1024.0**3,
}


def parse_bytes(raw: str) -> float:
    match = re.match(r"\s*([0-9.]+)\s*([A-Za-z]+)", raw or "")
    if not match:
        return 0.0
    return float(match.group(1)) * BYTE_UNITS.get(match.group(2).lower(), 1.0)


def client_kind(name: str) -> str | None:
    lowered = name.lower()
    if re.search(r"el-\d+-geth", lowered):
        return "el"
    if re.search(r"cl-\d+-lighthouse", lowered):
        return "cl"
    return None


def client_node_index(name: str) -> int | None:
    match = re.search(r"(?:^|\b)(?:el|cl)-(\d+)-", name.lower())
    return int(match.group(1)) if match else None


def summarize_resources(
    path: Path, start_unix: float | None = None, end_unix: float | None = None
) -> dict[str, Any]:
    if not path.exists():
        return {"error": "resource JSONL missing", "samples": 0}
    aggregates = []
    observed_containers = set()
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        timestamp = float(record.get("ts", 0.0))
        if start_unix is not None and timestamp < start_unix:
            continue
        if end_unix is not None and timestamp >= end_unix:
            continue
        row = {
            "ts": timestamp,
            "cpu_percent": 0.0,
            "memory_bytes": 0.0,
            "network_rx_bytes": 0.0,
            "network_tx_bytes": 0.0,
            "el_cpu_percent": 0.0,
            "cl_cpu_percent": 0.0,
            "nodes": {},
        }
        clients = 0
        for container in record.get("docker", []):
            observed_containers.add(
                str(
                    container.get("TrailService")
                    or container.get("Name")
                    or container.get("ID")
                    or "unknown"
                )
            )
            kind = str(container.get("TrailKind", "")) or client_kind(
                str(container.get("TrailService", ""))
            )
            if kind not in ("el", "cl"):
                kind = client_kind(str(container.get("Name", "")))
            if kind is None:
                continue
            service_name = str(
                container.get("TrailService") or container.get("Name", "")
            )
            node_index = client_node_index(service_name)
            clients += 1
            cpu = float(str(container.get("CPUPerc", "0")).strip().rstrip("%") or 0.0)
            memory = parse_bytes(str(container.get("MemUsage", "")).split("/")[0])
            net_parts = str(container.get("NetIO", "")).split("/")
            rx = parse_bytes(net_parts[0]) if net_parts else 0.0
            tx = parse_bytes(net_parts[1]) if len(net_parts) > 1 else 0.0
            row["cpu_percent"] += cpu
            row["memory_bytes"] += memory
            row["network_rx_bytes"] += rx
            row["network_tx_bytes"] += tx
            row[f"{kind}_cpu_percent"] += cpu
            if node_index is not None:
                node = row["nodes"].setdefault(
                    node_index,
                    {
                        "kinds": set(),
                        "cpu_percent": 0.0,
                        "memory_bytes": 0.0,
                        "network_rx_bytes": 0.0,
                        "network_tx_bytes": 0.0,
                    },
                )
                node["kinds"].add(kind)
                node["cpu_percent"] += cpu
                node["memory_bytes"] += memory
                node["network_rx_bytes"] += rx
                node["network_tx_bytes"] += tx
        if clients:
            aggregates.append(row)
    if not aggregates:
        return {
            "error": (
                "no EL/CL Docker resource samples; observed="
                + ",".join(sorted(observed_containers))
            ),
            "samples": 0,
        }
    cpu = [row["cpu_percent"] for row in aggregates]
    memory = [row["memory_bytes"] for row in aggregates]
    rx = [row["network_rx_bytes"] for row in aggregates]
    tx = [row["network_tx_bytes"] for row in aggregates]
    node_samples: dict[int, list[dict[str, float]]] = {}
    for row in aggregates:
        for node_index, node in row["nodes"].items():
            if node["kinds"] != {"el", "cl"}:
                continue
            node_samples.setdefault(node_index, []).append(node)

    per_node_cpu = []
    per_node_memory_peak = []
    per_node_rx_delta = []
    per_node_tx_delta = []
    for samples in node_samples.values():
        per_node_cpu.append(
            sum(sample["cpu_percent"] for sample in samples) / len(samples)
        )
        per_node_memory_peak.append(
            max(sample["memory_bytes"] for sample in samples)
        )
        node_rx = [sample["network_rx_bytes"] for sample in samples]
        node_tx = [sample["network_tx_bytes"] for sample in samples]
        per_node_rx_delta.append(max(0.0, node_rx[-1] - node_rx[0]))
        per_node_tx_delta.append(max(0.0, node_tx[-1] - node_tx[0]))

    def mean(values: list[float]) -> float:
        return sum(values) / len(values) if values else 0.0

    sample_times = [row["ts"] for row in aggregates]
    return {
        "samples": len(aggregates),
        "requested_start_unix": start_unix,
        "requested_end_unix": end_unix,
        "first_sample_unix": min(sample_times),
        "last_sample_unix": max(sample_times),
        "sample_span_seconds": max(sample_times) - min(sample_times),
        "cpu_mean_percent": sum(cpu) / len(cpu) if cpu else 0.0,
        "cpu_p95_percent": percentile(cpu, 95),
        "memory_max_bytes": max(memory, default=0.0),
        "network_rx_delta_bytes": max(0.0, rx[-1] - rx[0]),
        "network_tx_delta_bytes": max(0.0, tx[-1] - tx[0]),
        "el_cpu_mean_percent": (
            sum(row["el_cpu_percent"] for row in aggregates) / len(aggregates)
            if aggregates
            else 0.0
        ),
        "cl_cpu_mean_percent": (
            sum(row["cl_cpu_percent"] for row in aggregates) / len(aggregates)
            if aggregates
            else 0.0
        ),
        "node_count": len(node_samples),
        "per_node_cpu_mean_percent": mean(per_node_cpu),
        "per_node_memory_peak_mean_bytes": mean(per_node_memory_peak),
        "per_node_network_rx_delta_mean_bytes": mean(per_node_rx_delta),
        "per_node_network_tx_delta_mean_bytes": mean(per_node_tx_delta),
    }


def workload_metrics(summary: dict[str, Any]) -> dict[str, float]:
    workload = summary.get("workload", {})
    txs = workload.get("txs", [])
    delays = [
        float(tx["inclusion_delay_seconds"])
        for tx in txs
        if tx.get("status") == 1 and "inclusion_delay_seconds" in tx
    ]
    return {
        "success_count": float(workload.get("success_count", 0)),
        "success_ratio": float(workload.get("success_count", 0)) / max(1.0, float(len(txs))),
        "inclusion_throughput_tps": float(workload.get("inclusion_throughput_tps", 0.0)),
        "p50_inclusion_delay_seconds": percentile(delays, 50),
        "p95_inclusion_delay_seconds": percentile(delays, 95),
    }


def build_row(spec: RunSpec, run_dir: Path, status: str, error: str = "") -> dict[str, Any]:
    row: dict[str, Any] = {**asdict(spec), "run_id": spec.run_id, "status": status, "error": error}
    summary_path = run_dir / "summary.json"
    if not summary_path.exists():
        return row
    summary = json.loads(summary_path.read_text())
    formal = summary.get("formal_experiment", {})
    row.update(workload_metrics(summary))
    row.update(
        {
            "finalized_epoch_before": summary.get("beacon_before_measurement", {}).get("finalized_epoch", 0),
            "finalized_epoch_after": summary.get("beacon_after", {}).get("finalized_epoch", 0),
            "missed_slots": summary.get("blocks", {}).get("missed_slots", 0),
            "block_records": summary.get("blocks", {}).get("record_count", 0),
            "avg_path_len": summary.get("blocks", {}).get("path_length", {}).get("mean", 0.0),
            "acceptance_passed": formal.get("acceptance", {}).get("passed", False),
            "measurement_quality_passed": formal.get("measurement_quality", {}).get(
                "passed", False
            ),
            "block_ssz_count": formal.get("block_sizes", {}).get("count", 0),
            "block_ssz_mean_bytes": formal.get("block_sizes", {}).get("mean_bytes", 0.0),
            "block_ssz_p95_bytes": formal.get("block_sizes", {}).get("p95_bytes", 0.0),
            "resource_samples": formal.get("resources", {}).get("samples", 0),
            "cpu_mean_percent": formal.get("resources", {}).get("cpu_mean_percent", 0.0),
            "cpu_p95_percent": formal.get("resources", {}).get("cpu_p95_percent", 0.0),
            "memory_max_bytes": formal.get("resources", {}).get("memory_max_bytes", 0.0),
            "network_rx_delta_bytes": formal.get("resources", {}).get("network_rx_delta_bytes", 0.0),
            "network_tx_delta_bytes": formal.get("resources", {}).get("network_tx_delta_bytes", 0.0),
            "node_count": formal.get("resources", {}).get("node_count", 0),
            "per_node_cpu_mean_percent": formal.get("resources", {}).get(
                "per_node_cpu_mean_percent", 0.0
            ),
            "per_node_memory_peak_mean_bytes": formal.get("resources", {}).get(
                "per_node_memory_peak_mean_bytes", 0.0
            ),
            "per_node_network_rx_delta_mean_bytes": formal.get("resources", {}).get(
                "per_node_network_rx_delta_mean_bytes", 0.0
            ),
            "per_node_network_tx_delta_mean_bytes": formal.get("resources", {}).get(
                "per_node_network_tx_delta_mean_bytes", 0.0
            ),
            "evidence_verify_count": formal.get("prometheus", {}).get("evidence_verify_count", 0.0),
            "evidence_verify_mean_seconds": formal.get("prometheus", {}).get(
                "evidence_verify_mean_seconds", 0.0
            ),
            "evidence_verify_p95_seconds": formal.get("prometheus", {}).get(
                "evidence_verify_p95_seconds", 0.0
            ),
            "summary_path": str(summary_path),
        }
    )
    return row


def write_aggregate(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = sorted({key for row in rows for key in row})
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda row: row.get("run_id", "")))


def execute_run(
    spec: RunSpec,
    args: argparse.Namespace,
    provenance: dict[str, Any],
    public_registry: Path,
    private_registry: Path,
) -> tuple[str, str]:
    run_dir = args.output_root / spec.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    status_path = run_dir / "runner_status.json"
    if args.resume and status_path.exists():
        status = json.loads(status_path.read_text())
        if status.get("status") == "ok" and (run_dir / "summary.json").exists():
            existing = json.loads((run_dir / "summary.json").read_text())
            if existing.get("build_provenance") == provenance:
                print(f"skip completed {spec.run_id}")
                return "ok", ""
            print(f"rerun {spec.run_id}: build provenance changed")
    status_path.write_text(
        json.dumps(
            {
                "status": "running",
                "started_at": time.time(),
                "spec": asdict(spec),
                "build_provenance": provenance,
            },
            indent=2,
        )
        + "\n"
    )
    monitor = None
    monitor_log = None
    status = "failed"
    error = ""
    try:
        args_file = run_dir / "kurtosis_args.yaml"
        generate_args(spec, public_registry, private_registry, args_file)
        remove_enclave(spec.enclave)
        run(
            [
                "kurtosis",
                "run",
                "--enclave",
                spec.enclave,
                str(args.package),
                "--args-file",
                str(args_file),
            ]
        )
        if spec.variant != "baseline":
            preflight_geth(spec)
        monitor, monitor_log = start_monitor(spec, run_dir / "resources.jsonl")
        run_workload(spec, args.output_root)
        monitor_returncode = monitor.poll()
        if monitor_returncode not in (None, 0):
            raise RuntimeError(
                f"resource monitor exited during workload (exit={monitor_returncode}): "
                + monitor_log_tail(run_dir / "resources.log")
            )
        stop_monitor(monitor, monitor_log)
        monitor = monitor_log = None
        summary_path = run_dir / "summary.json"
        if spec.variant != "baseline":
            enrich_irrecoverable_costs(summary_path)
            collect_geth_statuses(summary_path)
        summary = json.loads(summary_path.read_text())
        acceptance = report(
            static_checks() + artifact_checks(summary, spec.variant),
            mode=spec.variant,
            artifact=str(summary_path),
        )
        window = summary.get("workload", {}).get("measurement_window", {})
        start_unix = float(window.get("start_unix", 0.0))
        end_unix = float(window.get("end_unix", 0.0))
        block_sizes = collect_block_sizes(summary)
        resources = summarize_resources(
            run_dir / "resources.jsonl", start_unix, end_unix
        )
        prometheus = collect_formal_prometheus(summary)
        measurement_quality = measurement_quality_checks(
            spec, block_sizes, resources, prometheus
        )
        formal = {
            "spec": asdict(spec),
            "build_provenance": provenance,
            "acceptance": acceptance,
            "measurement_quality": measurement_quality,
            "block_sizes": block_sizes,
            "resources": resources,
            "prometheus": prometheus,
        }
        summary["formal_experiment"] = formal
        summary["build_provenance"] = provenance
        summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
        (run_dir / "acceptance.json").write_text(
            json.dumps(acceptance, indent=2, sort_keys=True) + "\n"
        )
        if not acceptance["passed"]:
            raise RuntimeError("frozen-v1 acceptance failed")
        if not measurement_quality["passed"]:
            failed = [
                item["name"]
                for item in measurement_quality["checks"]
                if not item["passed"]
            ]
            raise RuntimeError(f"measurement quality failed: {','.join(failed)}")
        status = "ok"
    except Exception as exc:
        status = "failed"
        error = str(exc)
        print(f"FAILED {spec.run_id}: {error}", flush=True)
    finally:
        stop_monitor(monitor, monitor_log)
        if not args.keep_enclaves:
            remove_enclave(spec.enclave)
        status_path.write_text(
            json.dumps(
                {
                    "status": status,
                    "finished_at": time.time(),
                    "error": error,
                    "spec": asdict(spec),
                    "build_provenance": provenance,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )
    return status, error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--seeds", help="Comma-separated seed override")
    parser.add_argument("--variants", help="Comma-separated variant override")
    parser.add_argument("--nodes", help="Comma-separated node-count override")
    parser.add_argument("--loads", help="Comma-separated tx/slot override")
    parser.add_argument("--topologies", help="Comma-separated topology override")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--keep-enclaves", action="store_true")
    parser.add_argument("--stop-on-failure", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    config = load_config(args.config)
    if config.get("protocol_version") != "frozen-v1":
        parser.error("config is not frozen-v1")
    specs = specs_from_config(config, args)
    args.output_root = ROOT / "results" / "raw" / str(config["suite"])
    aggregate_path = ROOT / "results" / "processed" / f"{config['suite']}.csv"
    if args.dry_run:
        print(json.dumps([asdict(spec) | {"run_id": spec.run_id} for spec in specs], indent=2))
        print(f"runs={len(specs)}")
        return 0
    if not args.package.exists():
        parser.error(f"ethereum-package not found: {args.package}")

    provenance = collect_build_provenance(args.package)
    args.output_root.mkdir(parents=True, exist_ok=True)
    manifest = {
        "config_path": str(args.config),
        "config": config,
        "build_provenance": provenance,
        "created_at": time.time(),
        "runs": [asdict(spec) | {"run_id": spec.run_id, "enclave": spec.enclave} for spec in specs],
    }
    (args.output_root / "experiment_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    )
    registry_by_nodes = {node_count: ensure_registry(node_count) for node_count in {s.nodes for s in specs}}
    rows_by_id: dict[str, dict[str, Any]] = {}
    failures = 0
    for index, spec in enumerate(specs, start=1):
        print(f"[{index}/{len(specs)}] {spec.run_id}", flush=True)
        public, private = registry_by_nodes[spec.nodes]
        status, error = execute_run(spec, args, provenance, public, private)
        rows_by_id[spec.run_id] = build_row(spec, args.output_root / spec.run_id, status, error)
        write_aggregate(aggregate_path, list(rows_by_id.values()))
        if status != "ok":
            failures += 1
            if args.stop_on_failure:
                break
    print(f"wrote {aggregate_path}; failures={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
