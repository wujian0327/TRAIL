# Coalition path favoritism

The formal matrix pairs honest and favoring proposers over 20 seed labels,
three coalition stake targets (10%, 20%, and 30%), and two placements
(random and high betweenness). Each run has 100 validators on a BA network
and lasts 80 epochs. [Experiment configuration](../experiments/configs/trail_coalition_favoritism_main.yaml)

## Candidate collection and selection

Both arms let the elected proposer collect genuine incoming prefixes for a
fixed 1,000 ms window after workload preparation. The proposer verifies
upstream signatures, the final sender signature, registered identities,
chain and epoch binding, identity uniqueness, and path length before
admission. It holds one candidate set per transaction, deduplicates paths,
and enforces the limits of 32 candidates per transaction and 4,096
transactions per window.

The honest choice is the shortest admissible path, with lexical path order
as the tie-break. During epochs 10–49 a favoring coalition proposer selects
the admissible path that maximizes the coalition intermediaries' path
contribution. Ties follow the honest rule. The cutoff fixes transaction
selection first, then the proposer completes one receiving proof per chosen
transaction and verifies the resulting full certificate.

## Pairing and plotted estimate

The report checks the topology, initial stake for each validator, coalition
membership, source identity, and protocol parameters. The stake reported
in the plot is the target for each group. Bound checks use realized stake.
The comparison retains variability from asynchronous delivery and election
outcomes. The formal figure requires real multi-path opportunities and
effective selection changes in each scenario.

Net income over epochs 10–79 is accrued proposer and relay rewards minus
actual transaction payments `F + g`. The estimate covers these recorded
reward and payment fields. Operational and validation costs are outside
its scope. For each paired seed, the figure divides the difference in net
income by the positive honest net income and multiplies by 100. The point
and interval are the mean and two-sided 95% Student-t interval across the
20 paired percentages.

## Reproduce

```bash
python scripts/task.py run-config --config experiments/configs/trail_coalition_favoritism_main.yaml
python experiments/trail_coalition_favoritism_report.py \
  --config experiments/configs/trail_coalition_favoritism_main.yaml
python analysis/plot_trail_coalition_favoritism.py --compact
```

The report derives `points.csv` and `paired.csv` under
`results/processed/trail_coalition_favoritism_main_v2/` from signed path
selections and the recorded reward and payment ledgers.
