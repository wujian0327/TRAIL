"""Run and audit sized transactions on the paper Devnet."""

from dataclasses import asdict
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import traceback
from types import SimpleNamespace

import run_frozen_devnet_experiments as devnet
from devnet_path_audit import audit_live_certificates
from run_frozen_devnet_smoke import collect_build_provenance, command_env
from sized_devnet_audit import audit_sized_run


ROOT = Path(__file__).resolve().parents[1]


def write_json(path, payload):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def setup_proxy_bypass():
    bypass = []
    for key in ["NO_PROXY", "no_proxy"]:
        bypass.extend(value.strip() for value in os.environ.get(key, "").split(",") if value.strip())
    bypass.extend(["localhost", "127.0.0.1", "::1"])
    for key in ["NO_PROXY", "no_proxy"]:
        os.environ[key] = ",".join(dict.fromkeys(bypass))


def registry(root, count):
    public, private = (root / f"registry_{label}_n{count}.json" for label in ["public", "private"])
    if not (public.exists() and private.exists()):
        devnet.run([str(ROOT / "target/release/trail_relay_registry"), "--count", str(count),
                    "--public-out", str(public), "--private-out", str(private)])
    return public, private


def save_client_logs(folder):
    samples = folder / "resources.jsonl"
    if not samples.exists():
        return
    lines = samples.read_text().splitlines()
    if not lines:
        return
    latest = {}
    for line in reversed(lines):
        try:
            latest = json.loads(line)
            break
        except json.JSONDecodeError:
            continue
    output = folder / "client_logs"
    output.mkdir(exist_ok=True)
    for container, service in latest.get("client_containers", {}).items():
        with (output / (service + ".log")).open("w") as handle:
            subprocess.run(["docker", "logs", "--timestamps", container], stdout=handle,
                           stderr=subprocess.STDOUT, text=True, check=False)


def run_trial_matrix(config, package, spec_class, *, dry_run):
    spec_args = SimpleNamespace(variants=None, seeds=None, nodes=None, loads=None, topologies=None)
    target = config["raw_tx_target_bytes"]
    specs = [spec_class(**asdict(spec)) for spec in devnet.specs_from_config(config, spec_args)]
    specs.sort(key=lambda spec: (spec.load_tx_per_slot, spec.seed, spec.variant))
    if dry_run:
        print(json.dumps([asdict(spec) | {"run_id": spec.run_id, "enclave": spec.enclave} for spec in specs], indent=2))
        return 0
    setup_proxy_bypass()
    reporter = str(ROOT / config["report_script"])
    def terminate(signum, frame):
        raise KeyboardInterrupt(f"Received signal {signum}")
    signal.signal(signal.SIGTERM, terminate)
    root = ROOT / "results/raw" / config["suite"]
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = root / "manifest.json"
    if manifest_path.exists():
        raise RuntimeError("This experiment already has a manifest; use a new suite to preserve all attempts")
    running_before = subprocess.check_output(["docker", "ps", "--format", "{{.Names}}"], text=True).splitlines()
    (root / "running_containers_before.txt").write_text("\n".join(running_before))
    owns_engine = not any(name.startswith("kurtosis-engine") for name in running_before)
    provenance = collect_build_provenance(package)
    provenance["images"] = {}
    for image in [config["geth_image"], config["lighthouse_image"]]:
        value = json.loads(subprocess.check_output(["docker", "image", "inspect", image], text=True))[0]
        provenance["images"][image] = dict(id=value["Id"], created=value["Created"], labels=value["Config"].get("Labels"))
    manifest = dict(status="running", stage="preparing", created_at=time.time(), config=config,
                    build_provenance=provenance, runs=[asdict(spec) | {"run_id": spec.run_id, "status": "pending"} for spec in specs])
    write_json(manifest_path, manifest)
    subprocess.run([sys.executable, reporter, "--root", str(root)], check=True)
    original_generate = devnet.generate_args

    def generate(spec, public, private, output):
        original_generate(spec, public, private, output)
        text = output.read_text()
        assert text.count("el_image: trail/geth:dev") == text.count("cl_image: trail/lighthouse:dev") == 1
        output.write_text(text.replace("el_image: trail/geth:dev", "el_image: " + config["geth_image"])
                         .replace("cl_image: trail/lighthouse:dev", "cl_image: " + config["lighthouse_image"]))

    devnet.generate_args = generate
    namespace = SimpleNamespace(output_root=root, package=package, resume=False, keep_enclaves=True)
    active = None
    failures = []
    try:
        public, private = registry(root, specs[0].nodes)
        for index, spec in enumerate(specs):
            active = spec
            entry = manifest["runs"][index]
            entry.update(status="running", started_at=time.time())
            manifest.update(stage="load_comparison", current_run=spec.run_id)
            write_json(manifest_path, manifest)
            print(f"[{index+1}/{len(specs)}] {spec.run_id}", flush=True)
            status, error = devnet.execute_run(spec, namespace, provenance, public, private)
            folder = root / spec.run_id
            try:
                save_client_logs(folder)
                if status == "ok":
                    audit_sized_run(folder, json.loads((folder / "summary.json").read_text()), target)
                    entry["transaction_audit"] = "passed"
                if status == "ok" and spec.variant == "trail":
                    summary = json.loads((folder / "summary.json").read_text())
                    audit_live_certificates(summary, folder)
                    entry["per_path_certificate_audit"] = "passed"
            except Exception:
                status, error = "failed", traceback.format_exc()
            finally:
                devnet.remove_enclave(spec.enclave)
                active = None
            entry.update(status=status, error=error, finished_at=time.time())
            if status != "ok":
                failures.append(spec.run_id)
            write_json(manifest_path, manifest)
            subprocess.run([sys.executable, reporter, "--root", str(root)], check=True)
        manifest.update(status="completed" if not failures else "completed_with_failures", stage="finished", failures=failures, finished_at=time.time())
    except BaseException:
        manifest.update(status="failed", stage="stopped", error=traceback.format_exc(), finished_at=time.time())
        raise
    finally:
        if active is not None:
            try:
                save_client_logs(root / active.run_id)
            finally:
                devnet.remove_enclave(active.enclave)
        if owns_engine and config.get("stop_owned_engine_on_exit", True):
            # Never stop an engine if another experiment appeared while we ran.
            names = subprocess.check_output(["docker", "ps", "--format", "{{.Names}}"], text=True).splitlines()
            foreign = [name for name in names if not name.startswith(("kurtosis-engine", "kurtosis-reverse-proxy", "kurtosis-logs-aggregator"))]
            if not foreign:
                stopped = subprocess.run(["kurtosis", "engine", "stop"], env=command_env(), check=False)
                manifest["owned_engine_stopped"] = stopped.returncode == 0
        write_json(manifest_path, manifest)
        subprocess.run([sys.executable, reporter, "--root", str(root)], check=False)
    return 1 if failures else 0
