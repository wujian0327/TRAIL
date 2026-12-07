# TRAIL paper data

Run `python scripts/task.py paper-figures` from the repository root to redraw
the evaluation figures from these inputs. See the reproduction guide for
environment setup and instructions for rerunning the experiments. [Reproduction guide](../docs/REPRODUCIBILITY.md)

| Paper result | Data and provenance |
| --- | --- |
| Relay participation | `trail_four_mechanisms_20seeds_v2/plot_data.csv` keeps panels a–c. The active-relay percentages come from the archived `adaptive_relay_metrics.csv` files. Panels b and c average epochs 100–199 for each run. The plotter computes the pointwise Student's t intervals using the panel-specific seed selection in `scripts/task.py`. `source_runs.csv` lists the referenced runs. |
| Evidence size and on-chain storage | `evidence_size_paper_verified/` records the evidence models and plotted sizes. `onchain_path_storage_grouped/core_path_evidence_storage.csv` contains the plotted storage values. Its inputs retain the nine 100-validator Rust compression fixture rows and the four-hop Ersoy and Plutus rows used under full path retention. |
| BLS computation time | `bls_hop_latency/` contains the raw timing samples, statistical summary, and measurement environment. |
| Proposer influence | `trail_proposer_influence_runs.csv` keeps every source run and the columns used to plot the points and check the analytical bound. |
| Coalition path favoritism | `trail_coalition_favoritism_main_v2/` keeps the source run summaries and matched pairs used to compute the relative net-income changes. |
| Path padding | The plotter computes the values from the analytical expressions. |
| Transaction flooding | `trail_transaction_flooding_runs.csv` contains the source run summaries. |
| Stake concentration | `trail_incentive_fairness_reinvestment_epochs.csv.gz` keeps each run's stake Gini at every epoch. The plotter recomputes the mean and Student's t interval. `trail_incentive_fairness_reinvestment_runs.csv` identifies the runs and source revision. |
| Validator outage | `trail_outage_runs.csv` contains the per-run offline validator counts and missed-slot rates used to recompute the plotted values and intervals. |
| Real-client feasibility table | `trail_lighthouse_cache_128txslot_20261123/comparison.csv` retains the PoS and TRAIL rows used in the table at 128 transactions per slot. |
| Selective withholding appendix | `trail_withholding_main_v2/appendix_table.csv` transcribes the published values from the archived `appendix_b_with_timing.tex`, including P95 inclusion latency. `paired.csv` and `summary.csv` preserve the paired-run data and statistics for the economic and inclusion outcomes. |
