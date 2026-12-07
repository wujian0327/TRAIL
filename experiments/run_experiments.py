#!/usr/bin/env python3
"""Run reproducible TRAIL paper experiments from YAML specs."""

from __future__ import annotations

import argparse
import concurrent.futures
import itertools
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List


ROOT = Path(__file__).resolve().parents[1]
RAW_ROOT = ROOT / "results" / "raw"
PROCESSED_ROOT = ROOT / "results" / "processed"

DIMENSION_KEYS = [
    "node_num",
    "sybil_node_num",
    "fake_node_num",
    "unstable_node_num",
    "topology",
    "tx_rate",
    "stake_gini",
    "reward_reinvestment_rate",
    "relay_profile",
    "relay_background_profile",
    "focal_relayer_count",
    "lazy_fraction",
    "adaptive_initial_active_fraction",
    "adaptive_cost_median_multiplier",
    "adversary_stake_fraction",
    "adversary_placement",
    "eta_bonus_product",
    "padding_identities",
    "trail_target_depth",
    "beta",
    "ersoy_c",
    "trail_saturation_k",
    "trail_score_cost_reference",
    "trail_score_floor_kappa",
    "trail_bonus_zeta",
    "eta",
    "bonus_cap",
    "proposer_fee_ratio",
    "attack_tx_rate_multiplier",
    "unstable_fraction",
    "offline_probability",
    "outage_start_epoch",
    "outage_duration_epochs",
    "outage_validator_ids",
    "outage_common_slot_randomness",
    "attack_mode",
    "transaction_fee",
]

CLI_KEYS = {
    "node_num": "--node-num",
    "sybil_node_num": "--sybil-node-num",
    "fake_node_num": "--fake-node-num",
    "unstable_node_num": "--unstable-node-num",
    "tx_rate": "--trans-num",
    "topology": "--topology",
    "stake_gini": "--gini",
    "transaction_fee": "--transaction-fee",
    "irrecoverable_cost": "--irrecoverable-cost",
    "initial_liquid_balance": "--initial-liquid-balance",
    "base_reward": "--base-reward",
    "reward_reinvestment_rate": "--reward-reinvestment-rate",
    "slot_duration": "--slot-duration",
    "slot_per_epoch": "--slot-per-epoch",
    "max_epochs": "--max-epochs",
    "warmup_epochs": "--metrics-warmup-epochs",
    "max_tx_per_block": "--max-tx-per-block",
    "trail_target_depth": "--trail-target-depth",
    "beta": "--beta",
    "reward_policy": "--reward-policy",
    "ersoy_c": "--ersoy-c",
    "trail_saturation_k": "--trail-saturation-k",
    "trail_score_cost_reference": "--trail-score-cost-reference",
    "trail_score_floor_kappa": "--trail-score-floor-kappa",
    "trail_bonus_zeta": "--trail-bonus-zeta",
    "eta": "--eta",
    "bonus_cap": "--bonus-cap",
    "proposer_fee_ratio": "--proposer-fee-ratio",
    "reward_settlement_depth": "--reward-settlement-depth",
    "trail_score_activation_delay_epochs": "--trail-score-activation-delay-epochs",
    "trail_max_path_hops": "--trail-max-path-hops",
    "trail_evidence_work_limit": "--trail-evidence-work-limit",
    "trail_challenge_work_limit": "--trail-challenge-work-limit",
    "time_scale": "--time-scale",
    "network_delay_multiplier": "--network-delay-multiplier",
    "validator_scale_capacity_penalty": "--validator-scale-capacity-penalty",
    "trail_scale_capacity_bonus": "--trail-scale-capacity-bonus",
    "validator_scale_latency_penalty": "--validator-scale-latency-penalty",
    "trail_scale_latency_reduction": "--trail-scale-latency-reduction",
    "trail_latency_reduction_s": "--trail-latency-reduction-s",
    "relay_profile": "--relay-profile",
    "relay_background_profile": "--relay-background-profile",
    "focal_relayer_count": "--focal-relayer-count",
    "lazy_fraction": "--lazy-fraction",
    "adaptive_initial_active_fraction": "--adaptive-initial-active-fraction",
    "adaptive_cost_reference": "--adaptive-cost-reference",
    "adaptive_cost_median_multiplier": "--adaptive-cost-median-multiplier",
    "adaptive_cost_log_sigma": "--adaptive-cost-log-sigma",
    "adaptive_warmup_epochs": "--adaptive-warmup-epochs",
    "adaptive_update_interval_epochs": "--adaptive-update-interval-epochs",
    "adaptive_update_fraction": "--adaptive-update-fraction",
    "adaptive_benefit_ema_alpha": "--adaptive-benefit-ema-alpha",
    "adaptive_switching_hysteresis": "--adaptive-switching-hysteresis",
    "adaptive_exploration_fraction": "--adaptive-exploration-fraction",
    "unstable_fraction": "--unstable-fraction",
    "offline_probability": "--offline-probability",
    "outage_start_epoch": "--outage-start-epoch",
    "outage_duration_epochs": "--outage-duration-epochs",
    "outage_validator_ids": "--outage-validator-ids",
    "adversary_stake_fraction": "--adversary-stake-fraction",
    "adversary_placement": "--adversary-placement",
    "attack_mode": "--attack-mode",
    "padding_identities": "--padding-identities",
    "attack_tx_rate_multiplier": "--attack-tx-rate-multiplier",
    "coalition_path_selection": "--coalition-path-selection",
    "coalition_candidate_window_ms": "--coalition-candidate-window-ms",
    "coalition_attack_start_epoch": "--coalition-attack-start-epoch",
    "coalition_attack_end_epoch": "--coalition-attack-end-epoch",
    "withholding_probability": "--withholding-probability",
    "withholding_start_epoch": "--withholding-start-epoch",
    "withholding_end_epoch": "--withholding-end-epoch",
    "withholding_forwarding_cost": "--withholding-forwarding-cost",
    "withholding_node_workers": "--withholding-node-workers",
}

EXPERIMENT_OVERRIDE_KEYS = set(CLI_KEYS) | {
    "warmup_epochs",
    "real_time",
    "adaptive_relay_participation",
}

RUN_ID_KEY_ALIASES = {
    "network_delay_multiplier": "netdelay",
    "validator_scale_capacity_penalty": "capovh",
    "trail_scale_capacity_bonus": "topocap",
    "validator_scale_latency_penalty": "latovh",
    "trail_scale_latency_reduction": "topolat",
    "trail_latency_reduction_s": "topolatsec",
}


def load_yaml(path: Path) -> Dict[str, Any]:
    text = path.read_text()
    try:
        import yaml  # type: ignore

        return yaml.safe_load(text)
    except ModuleNotFoundError:
        return json.loads(text)


def as_list(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value
    return [value]


def slug(value: Any) -> str:
    text = str(value).lower().replace(".", "p")
    safe = []
    for ch in text:
        safe.append(ch if ch.isalnum() else "-")
    return "".join(safe).strip("-")


def seed_bundle(seed_value: int) -> Dict[str, int]:
    base = 100_000 + seed_value * 100
    return {
        "graph_seed": base + 1,
        "wallet_seed": base + 2,
        "workload_seed": base + 3,
        "election_seed": base + 4,
        "failure_seed": base + 5,
        "attack_seed": base + 6,
    }


def protocol_cli(protocol_variant: str) -> Dict[str, Any]:
    if protocol_variant == "pos":
        return {"protocol": "pos", "protocol_label": "pos", "eta": 0.0}
    if protocol_variant == "ersoy_fee":
        return {"protocol": "trail", "protocol_label": protocol_variant,
                "reward_policy": "ersoy", "eta": 0.0}
    if protocol_variant == "trail_no_ema":
        return {"protocol": "trail", "protocol_label": protocol_variant,
                "reward_policy": "trail", "beta": 1.0}
    if protocol_variant.startswith("trail_eta"):
        encoded_eta = protocol_variant.removeprefix("trail_eta").replace("p", ".")
        try:
            eta = float(encoded_eta)
        except ValueError as error:
            raise ValueError(f"invalid TRAIL eta variant: {protocol_variant}") from error
        if not 0.0 <= eta <= 1.0:
            raise ValueError(f"TRAIL eta variant outside [0,1]: {protocol_variant}")
        return {
            "protocol": "trail",
            "protocol_label": protocol_variant,
            "eta": eta,
        }
    return {"protocol": protocol_variant, "protocol_label": protocol_variant}


def migrate_legacy_keys(values: Dict[str, Any]) -> Dict[str, Any]:
    migrated = dict(values)
    if "trail_target_depth" not in migrated and "trail_initial_depth" in migrated:
        migrated["trail_target_depth"] = migrated.pop("trail_initial_depth")
    return migrated


def expand_runs(spec: Dict[str, Any], only: Iterable[str] | None = None) -> List[Dict[str, Any]]:
    suite = spec.get("suite", "main")
    protocol_version = spec.get("protocol_version", "legacy")
    defaults = migrate_legacy_keys(spec.get("defaults", {}))
    seeds = [int(seed) for seed in spec.get("seeds", [0])]
    only_set = set(only or [])
    runs: List[Dict[str, Any]] = []

    for raw_experiment in spec.get("experiments", []):
        experiment = migrate_legacy_keys(raw_experiment)
        name = experiment["name"]
        if only_set and name not in only_set:
            continue
        protocols = experiment.get("protocols", [defaults.get("protocol", "trail")])
        dimension_keys = DIMENSION_KEYS + (
            ["coalition_path_selection"] if "coalition_path_selection" in experiment else []
        ) + (
            ["withholding_probability"] if "withholding_probability" in experiment else []
        )
        experiment_overrides = {
            key: experiment[key]
            for key in EXPERIMENT_OVERRIDE_KEYS
            if key in experiment and key not in dimension_keys
        }
        dimensions = {
            key: as_list(experiment[key])
            for key in dimension_keys
            if key in experiment and key != "attack_mode"
        }
        if "attack_mode" in experiment:
            dimensions["attack_mode"] = as_list(experiment["attack_mode"])

        keys = list(dimensions.keys())
        for values in itertools.product(*(dimensions[key] for key in keys)):
            combo = dict(zip(keys, values))
            for protocol_variant in protocols:
                proto = protocol_cli(protocol_variant)
                for seed_index, seed_value in enumerate(seeds):
                    run = dict(defaults)
                    run.update(experiment_overrides)
                    run.update(combo)
                    run.update(proto)
                    if "eta_bonus_product" in run:
                        run["eta"] = float(run["eta_bonus_product"])
                        run["bonus_cap"] = 1.0
                    run.setdefault("attack_mode", "none")
                    run.setdefault("adversary_stake_fraction", 0.0)
                    run.setdefault("adversary_placement", "random")
                    run.setdefault("padding_identities", 0)
                    run.setdefault("attack_tx_rate_multiplier", 0.0)
                    run.setdefault("unstable_fraction", 0.0)
                    run.setdefault("offline_probability", 0.5)
                    run.update(seed_bundle(seed_value))
                    run["suite"] = suite
                    run["protocol_version"] = protocol_version
                    run["experiment"] = name
                    run["seed_index"] = seed_index
                    run["seed_value"] = seed_value

                    varied = [
                        name,
                        run["protocol_label"],
                        protocol_version,
                        f"seed{seed_index}",
                    ]
                    if run.get("run_revision"):
                        varied.append(f"revision-{slug(run['run_revision'])}")
                    for key in keys:
                        varied.append(f"{key}-{slug(run[key])}")
                    for key in sorted(experiment_overrides):
                        if defaults.get(key) != run.get(key):
                            varied.append(f"{RUN_ID_KEY_ALIASES.get(key, key)}-{slug(run[key])}")
                    run_id = "_".join(slug(part) for part in varied)
                    run["run_id"] = run_id
                    run["output_dir"] = str(RAW_ROOT / suite / name / run_id)
                    runs.append(run)
    return runs


def filter_runs(
    runs: List[Dict[str, Any]],
    protocols: Iterable[str] | None = None,
    seed_indices: Iterable[int] | None = None,
    node_nums: Iterable[int] | None = None,
    tx_rates: Iterable[float] | None = None,
    unstable_fractions: Iterable[float] | None = None,
    stake_ginis: Iterable[float] | None = None,
    attack_tx_rate_multipliers: Iterable[float] | None = None,
) -> List[Dict[str, Any]]:
    protocol_set = set(protocols or [])
    seed_set = set(seed_indices or [])
    node_num_set = set(node_nums or [])
    tx_rate_set = set(tx_rates or [])
    unstable_fraction_set = set(unstable_fractions or [])
    stake_gini_set = set(stake_ginis or [])
    attack_tx_rate_multiplier_set = set(attack_tx_rate_multipliers or [])

    filtered = []
    for run in runs:
        if protocol_set and run.get("protocol_label") not in protocol_set and run.get("protocol") not in protocol_set:
            continue
        if seed_set and int(run.get("seed_index", -1)) not in seed_set:
            continue
        if node_num_set and int(run.get("node_num", -1)) not in node_num_set:
            continue
        if tx_rate_set and float(run.get("tx_rate", -1)) not in tx_rate_set:
            continue
        if unstable_fraction_set and float(run.get("unstable_fraction", -1)) not in unstable_fraction_set:
            continue
        if stake_gini_set and float(run.get("stake_gini", -1)) not in stake_gini_set:
            continue
        if attack_tx_rate_multiplier_set and float(run.get("attack_tx_rate_multiplier", -1)) not in attack_tx_rate_multiplier_set:
            continue
        filtered.append(run)
    return filtered


def command_for_run(binary: str, run: Dict[str, Any]) -> List[str]:
    cmd = [str(ROOT / binary) if not os.path.isabs(binary) else binary]
    cmd.extend(["--consensus", str(run["protocol"])])
    cmd.extend(["--run-id", run["run_id"], "--output-dir", run["output_dir"]])
    for key, flag in CLI_KEYS.items():
        if key in run:
            cmd.extend([flag, str(run[key])])
    for key in [
        "graph_seed",
        "wallet_seed",
        "workload_seed",
        "election_seed",
        "failure_seed",
        "attack_seed",
    ]:
        cmd.extend([f"--{key.replace('_', '-')}", str(run[key])])
    if run.get("real_time"):
        cmd.append("--real-time")
    if run.get("outage_common_slot_randomness"):
        cmd.append("--outage-common-slot-randomness")
    if run.get("adaptive_relay_participation"):
        cmd.append("--adaptive-relay-participation")
    return cmd


def write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True))


def read_json(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def summary_reaches_expected_epochs(summary_path: Path, run: Dict[str, Any]) -> bool:
    completed_epochs, expected_epochs = summary_epoch_counts(summary_path, run)
    return expected_epochs > 0 and completed_epochs >= expected_epochs


def summary_epoch_counts(summary_path: Path, run: Dict[str, Any]) -> tuple[int, int]:
    summary = read_json(summary_path)
    try:
        completed_epochs = int(summary.get("completed_epochs", -1))
        expected_epochs = int(run.get("max_epochs", 0))
    except (TypeError, ValueError):
        return -1, 0
    return completed_epochs, expected_epochs


def run_one(binary: str, run: Dict[str, Any], timeout: int, force: bool) -> Dict[str, Any]:
    out_dir = Path(run["output_dir"])
    summary_path = out_dir / "run_summary.json"
    config_path = out_dir / "run_config.json"
    status_path = out_dir / "runner_status.json"
    meta_path = out_dir / "experiment_meta.json"
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(meta_path, run)

    cmd = command_for_run(binary, run)
    previous_status = {}
    if status_path.exists():
        previous_status = read_json(status_path)
    if (
        summary_path.exists()
        and config_path.exists()
        and previous_status.get("status") == "ok"
        and summary_reaches_expected_epochs(summary_path, run)
        and not force
    ):
        status = {
            "run_id": run["run_id"],
            "experiment": run["experiment"],
            "status": "ok",
            "runner_action": "skipped_existing",
            "cmd": cmd,
            "output_dir": str(out_dir),
            "duration_seconds": previous_status.get("duration_seconds", 0),
        }
        write_json(status_path, status)
        return status

    started = time.time()
    log_path = out_dir / "run.log"
    status = {
        "run_id": run["run_id"],
        "experiment": run["experiment"],
        "status": "running",
        "cmd": cmd,
        "output_dir": str(out_dir),
        "timeout_seconds": timeout,
    }
    write_json(status_path, status)
    summary_path.unlink(missing_ok=True)
    try:
        with log_path.open("w") as log_file:
            env = os.environ.copy()
            env.setdefault("TRAIL_LOG_LEVEL", "off")
            completed = subprocess.run(
                cmd,
                cwd=ROOT,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                env=env,
                timeout=timeout,
                check=False,
            )
        status["exit_code"] = completed.returncode
        completed_epochs, expected_epochs = summary_epoch_counts(summary_path, run)
        complete = expected_epochs > 0 and completed_epochs >= expected_epochs
        status["completed_epochs"] = completed_epochs
        status["expected_epochs"] = expected_epochs
        status["status"] = (
            "ok"
            if completed.returncode == 0
            and summary_path.exists()
            and config_path.exists()
            and complete
            else "failed"
        )
        if completed.returncode == 0 and summary_path.exists() and config_path.exists() and not complete:
            status["failure_reason"] = "incomplete_epochs"
    except subprocess.TimeoutExpired:
        status["status"] = "timeout"
        status["exit_code"] = None
    finally:
        status["duration_seconds"] = round(time.time() - started, 3)
        write_json(status_path, status)
    return status


def build_if_needed(spec: Dict[str, Any], no_build: bool) -> None:
    if no_build:
        return
    build_command = spec.get("build_command")
    if not build_command:
        return
    subprocess.run(build_command, cwd=ROOT, check=True)


def append_failed_log(statuses: List[Dict[str, Any]]) -> None:
    PROCESSED_ROOT.mkdir(parents=True, exist_ok=True)
    failed = [status for status in statuses if status["status"] in {"failed", "timeout"}]
    if not failed:
        return
    path = PROCESSED_ROOT / "failed_runs.log"
    with path.open("a") as handle:
        for status in failed:
            handle.write(json.dumps(status, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="experiments/configs/frozen_v1_smoke.yaml")
    parser.add_argument("--only", action="append", help="Run only this experiment group")
    parser.add_argument("--protocol", action="append", help="Run only this protocol/protocol label")
    parser.add_argument("--seed-index", action="append", type=int, help="Run only this zero-based seed index")
    parser.add_argument("--node-num", action="append", type=int, help="Run only this validator count")
    parser.add_argument("--tx-rate", action="append", type=float, help="Run only this input transaction rate")
    parser.add_argument("--unstable-fraction", action="append", type=float, help="Run only this unstable node fraction")
    parser.add_argument("--stake-gini", action="append", type=float, help="Run only this stake Gini value")
    parser.add_argument("--attack-tx-rate-multiplier", action="append", type=float, help="Run only this attack transaction multiplier")
    parser.add_argument("--max-parallel", type=int)
    parser.add_argument("--timeout-seconds", type=int)
    parser.add_argument("--force", action="store_true", help="Rerun even if summaries exist")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-build", action="store_true")
    args = parser.parse_args()

    spec_path = (ROOT / args.config).resolve()
    spec = load_yaml(spec_path)
    runs = expand_runs(spec, args.only)
    runs = filter_runs(
        runs,
        args.protocol,
        args.seed_index,
        args.node_num,
        args.tx_rate,
        args.unstable_fraction,
        args.stake_gini,
        args.attack_tx_rate_multiplier,
    )
    max_parallel = args.max_parallel or int(spec.get("max_parallel", 1))
    timeout = args.timeout_seconds or int(spec.get("timeout_seconds", 600))
    binary = spec.get("binary", "target/release/trail")

    print(f"Loaded {len(runs)} runs from {spec_path.relative_to(ROOT)}")
    if args.dry_run:
        for run in runs:
            print(" ".join(command_for_run(binary, run)))
        return 0

    build_if_needed(spec, args.no_build)

    statuses: List[Dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_parallel) as executor:
        futures = [
            executor.submit(run_one, binary, run, timeout, args.force)
            for run in runs
        ]
        for future in concurrent.futures.as_completed(futures):
            status = future.result()
            statuses.append(status)
            print(
                f"[{status['status']}] {status['experiment']} {status['run_id']} "
                f"({status.get('duration_seconds', 0)}s)"
            )

    append_failed_log(statuses)
    failures = [s for s in statuses if s["status"] in {"failed", "timeout"}]
    print(f"Finished {len(statuses)} runs: {len(failures)} failed/timeouts")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
