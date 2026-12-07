# TRAIL

TRAIL studies how relay incentives affect transaction propagation and
proof-of-stake proposer selection. This artifact contains the Rust simulator,
modified Geth and Lighthouse clients, and the analysis for the paper.

## Quick start

Use a stable Rust toolchain and Python 3.11 or later.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install matplotlib numpy pyyaml requests scipy web3

cargo build --release --locked
python scripts/task.py test
python scripts/task.py frozen-smoke --dry-run
```

## Reproduce the evaluation

The [reproduction guide](docs/REPRODUCIBILITY.md) describes the required data,
experiment configurations, and commands for the paper figures and tables.

With the matching experiment data unpacked in `results/`, regenerate the
evaluation plots into `figures/reproduced/`:

```bash
python scripts/task.py paper-figures
```

The [simulator guide](docs/FROZEN_V1_SIMULATOR.md) describes the protocol profile.
The [devnet guide](docs/FROZEN_V1_DEVNET.md) describes the certificate format,
measurement settings, and acceptance checks. Geth and Lighthouse retain their respective upstream
license files under `ethereum-trail/`.
