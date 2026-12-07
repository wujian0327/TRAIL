# Reproducing the TRAIL evaluation

Run the commands from the repository root after completing the
[environment setup](../README.md#environment). A source checkout includes
the inputs for redrawing the evaluation figures and checking the paper's
tables. [Paper data](../paper-data/README.md)

## Redraw the published figures

The plotting workflow uses the bundled data and Matplotlib 3.8 or later.

```bash
python scripts/task.py paper-figures
```

The command writes the 12 evaluation panels to `figures/reproduced/`. Pass
`--output-dir` to select a different destination. To render from local runs
after generating the matching raw data and processed summaries below, use
`python scripts/task.py paper-figures --from-results`.

## Rerun simulator experiments

Running an experiment creates local outputs under `results/`.
Use `--dry-run` to inspect a matrix before starting it. To execute the
matrix, use the same command with the option omitted.

```bash
python scripts/task.py run-config \
  --config experiments/configs/frozen_v1_security_main.yaml --dry-run
```

| Experiment                           | Configuration under `experiments/configs/`                                                                                                                                                                                   | Postprocessing                                                                                                  |
| ------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| Proposer influence and scaling       | `frozen_v1_security_main.yaml`, `frozen_v1_security_eta1.yaml`                                                                                                                                                               | `experiments/frozen_security_report.py`                                                                         |
| Coalition path favoritism            | `trail_coalition_favoritism_main.yaml`                                                                                                                                                                                       | `experiments/trail_coalition_favoritism_report.py --config <configuration>`                                     |
| Selective withholding                | `trail_withholding_main.yaml`                                                                                                                                                                                                | `experiments/trail_withholding_report.py --config <configuration>`                                              |
| Transaction flooding                 | `trail_transaction_flooding.yaml`                                                                                                                                                                                            | `python scripts/task.py trail-transaction-flooding-report`                                                      |
| Reinvestment and reward distribution | `frozen_v1_reinvestment_gini_main.yaml`, `frozen_v1_organic_capture_main.yaml`                                                                                                                                               | `analysis/plot_trail_incentive_fairness.py`                                                                     |
| Sustained outages                    | `frozen_v1_sustained_outage_main.yaml`                                                                                                                                                                                       | `experiments/run_sustained_outage.py --config <configuration>`, then `analysis/plot_trail_outage_resilience.py` |
| Relay participation                  | `trail_four_baselines_estimator_v2.yaml`, `trail_ersoy_full_cost5_estimator_v2.yaml`, `trail_full_theta025_cost5_estimator_v2.yaml`, `trail_cost_participation_estimator_v2.yaml`, and the recorded extension configurations | `experiments/four_mechanism_20seed_report.py`                                                                   |

The source run manifest records the matched participation runs and seeds.
[Participation source runs](../paper-data/trail_four_mechanisms_20seeds_v2/source_runs.csv)

To re-audit that aggregate, also supply the recorded extension configurations
and source equivalence proof under `results/batches/`. The seeds 210–219
matrices are in `results/batches/participation-20seeds-v2/config_cost{1,2,5}.yaml`.
For any frozen run, consult its metadata for the source revision, parameters,
and seed.

See the [favoritism](COALITION_PATH_FAVORITISM.md),
[withholding](SELECTIVE_WITHHOLDING.md),
[evidence size](evidence_size_paper_verification.md),
[on-chain storage](onchain_path_storage.md), and
[BLS latency](bls_hop_latency.md) guides for metric definitions and individual
benchmark commands.

## Rerun the real-client devnet

Use Docker, the Kurtosis CLI, and a local checkout of
`ethpandaops/ethereum-package`. The archived run manifest records the source
and image revisions. [Client setup and acceptance checks](FROZEN_V1_DEVNET.md)

```bash
export TRAIL_ETHEREUM_PACKAGE=/path/to/ethereum-package
make -C ethereum-trail/go-ethereum-trail geth
GETH_BINARY="$PWD/ethereum-trail/go-ethereum-trail/build/bin/geth" \
  ./scripts/geth_image.sh package-local
(cd ethereum-trail/lighthouse && cargo build --release -p lighthouse --features spec-minimal)
LIGHTHOUSE_BINARY="$PWD/ethereum-trail/lighthouse/target/release/lighthouse" \
  ./scripts/lighthouse_image.sh package-local

python scripts/task.py frozen-devnet-check
python scripts/task.py frozen-devnet-main --package "$TRAIL_ETHEREUM_PACKAGE" --dry-run
```

For the paper's 128 transactions per slot workload, run the matched
`pos-traffic` and `cache-plain` modes with one suite prefix. The default
image-packaging tags above are `trail/geth:dev` and `trail/lighthouse:dev`.
The compare step recalculates the throughput, memory, SSZ, and libp2p
columns from the saved run data.

```bash
for mode in pos-traffic cache-plain; do
  python experiments/run_trail_compact_metadata.py --mode "$mode" \
    --suite trail_paper_devnet_128 --tx-per-slot 128 \
    --package "$TRAIL_ETHEREUM_PACKAGE" \
    --geth-image trail/geth:dev --lighthouse-image trail/lighthouse:dev
done
python experiments/run_trail_compact_metadata.py --compare-cache \
  --suite trail_paper_devnet_128
```

For comparison against saved results, use the recorded client revisions
and host settings. Timings, memory, and throughput vary with the host.
