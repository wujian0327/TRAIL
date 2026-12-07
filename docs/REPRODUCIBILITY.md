# Reproducing the TRAIL evaluation

Run the commands from the repository root after completing the
[quick start](../README.md#quick-start). Populated experiment data uses the
`results/raw/` and `results/processed/` layout. Paths in published CSVs are
relative to the repository unless a run records an absolute local path.

## Data and figure inputs

Supply the paper's matching dataset separately from the source checkout.
The table lists the inputs used by the evaluation.

| Paper result                   | Input under `results/`                                                                                                                                                                                                         |
| ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Relay participation            | `processed/trail_four_mechanisms_20seeds_v2/plot_data.csv` and each `adaptive_relay_metrics.csv` at its referenced raw run                                                                                                     |
| Path evidence size and storage | `processed/evidence_size_paper_verified/evidence_size_comparison.csv`, `processed/onchain_path_storage_v2/{protocol_native,full_evidence_retention}.csv`, and `processed/block_validator_compression_v2/block_compression.csv` |
| BLS computation time           | `processed/bls_hop_latency/samples.csv`; the summary and environment files document the measurement                                                                                                                            |
| Proposer influence             | `processed/trail_proposer_influence_runs.csv`                                                                                                                                                                                  |
| Coalition path favoritism      | `processed/trail_coalition_favoritism_main_v2/{points,paired}.csv`                                                                                                                                                             |
| Path padding                   | Computed directly from the analytical expressions in the plotter                                                                                                                                                               |
| Transaction flooding           | `processed/trail_transaction_flooding_runs.csv`                                                                                                                                                                                |
| Stake concentration            | `raw/frozen_v1_organic_capture_main/` and `raw/frozen_v1_reinvestment_gini_main/`                                                                                                                                              |
| Validator outage               | `raw/frozen_v1_sustained_outage_main_v2/`                                                                                                                                                                                      |
| Devnet table                   | `processed/trail_lighthouse_cache_128txslot_20261123/comparison.csv`                                                                                                                                                           |
| Selective withholding appendix | `processed/trail_withholding_main_v2/appendix_b_with_timing.tex`; `paired.csv` and `summary.csv` in the same directory document the statistics                                                                                 |

## Regenerate figures from existing results

```bash
python scripts/task.py paper-figures
# Alternate output directory for a separate reproduction
python scripts/task.py paper-figures --output-dir results/reproduced/figures
```

This writes the 12 evaluation panels and the auxiliary fairness and outage
plots. The overhead plots require Matplotlib 3.8 or later.

## Rerun simulator experiments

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

The matched participation run set and seeds are listed in
`processed/trail_four_mechanisms_20seeds_v2/source_runs.csv`. To re-audit that
aggregate, also supply the recorded extension configurations and source
equivalence proof under `results/batches/`. The seeds 210–219 matrices are
in `results/batches/participation-20seeds-v2/config_cost{1,2,5}.yaml`.
For any frozen run, consult its run
metadata for the source revision, parameters, and seed.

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
