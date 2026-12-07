# TRAIL

TRAIL is a research artifact for studying propagation incentives whose effect
on Proof-of-Stake proposer selection remains bounded by economic stake.

The repository includes the following components.

- A Rust event-driven simulator and frozen-v1 protocol implementation.
- Experiment configurations and tools for validating simulation runs.
- Modified Geth and Lighthouse clients for a real-client Ethereum devnet.
- Analysis and plotting scripts for the TRAIL paper.

## Environment

Use a stable Rust toolchain and Python 3.11 or later.

```bash
git clone https://github.com/wujian0327/TRAIL.git
cd TRAIL

rustup update stable
python3 -m venv .venv
source .venv/bin/activate
python -m pip install matplotlib numpy pyyaml requests scipy web3
cargo build --release --locked
python scripts/task.py test
```

## Simulator experiments

Start with a small experiment using a checked-in configuration.

```bash
python scripts/task.py frozen-smoke
```

The smoke experiment writes run data to `results/raw/frozen_v1_smoke/` and
CSV summaries to `results/processed/`.

Use `run-config` to preview or run an experiment configuration. The runner
reuses complete runs unless `--force` is supplied.

```bash
python scripts/task.py run-config \
  --config experiments/configs/frozen_v1_security_main.yaml \
  --dry-run

python scripts/task.py run-config \
  --config experiments/configs/frozen_v1_security_main.yaml
```

The simulator guide describes the frozen-v1 protocol profile. [Simulator guide](docs/FROZEN_V1_SIMULATOR.md)

## Real-client Ethereum devnet

The devnet uses the modified Geth and Lighthouse clients under
`ethereum-trail/`. The devnet guide covers client setup, the certificate format,
and acceptance checks. [Devnet guide](docs/FROZEN_V1_DEVNET.md)

## Reproducing the paper evaluation

The repository includes the paper's figure and table data in `paper-data/`.
The following command regenerates the evaluation plots in `figures/reproduced/`.

```bash
python scripts/task.py paper-figures
```

Rerunning the experiments generates local outputs under `results/`, which Git
ignores. The reproduction guide lists the experiment configurations and
analysis commands. [Reproduction guide](docs/REPRODUCIBILITY.md)

Geth and Lighthouse retain their respective upstream license files under
`ethereum-trail/`.
