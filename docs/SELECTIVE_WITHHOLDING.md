# Selective withholding

The appendix compares withholding probabilities 0, 0.5, and 1 for random
and high-betweenness coalitions. There are 20 matched seeds per placement
and probability, for 120 runs. [Experiment configuration](../experiments/configs/trail_withholding_main.yaml)

## Controlled comparison

All arms share the topology, initial stakes, coalition members, and signed
background workload. Logical delivery uses positive-delay windows and eight
node workers per run. Within a window, node inboxes execute concurrently.
The coordinator joins results in node order. Messages arrive according to
logical delay, and each arm elects proposers using its own evolving scores
and common election randomness.

A coalition node draws a deterministic coin on the first valid receipt of an
honest-origin transaction from an honest upstream node. During epochs 10–49,
withholding suppresses that node's outbound edges to honest neighbors.
The receiving proof and forwarding to eligible coalition neighbors remain
available. Outside the attack interval, nodes forward normally.

## Accounting and checks

The network uses 1 s slots and a base logical hop delay of 50 ms for
active relays, scaled by the configured delay multiplier. Validators start
with 100 token of liquid balance. Each transaction pays
`F = g = 0.001` token, and reinvestment is zero.

Net income is accrued relay and proposer rewards minus actual transaction
payments and modeled forwarding costs. Each signed relay attempt costs
`1.4055695425812074e-7` token. The appendix uses paired income differences
in tokens over epochs 10–79, which include the attack and recovery windows.
Intervals are two-sided 95% Student-t intervals over paired differences.

The report checks the paired inputs, the warm-up state and economics,
signed block evidence, and genuine withholding opportunities. Its
background-transaction comparison uses logical `(at_ms, id)` order to
compare every signed creation record. Bound checks use realized stake.
Confidence intervals crossing zero support a no-clear-advantage finding
at the evaluated settings.

## Reproduce

```bash
python experiments/check_withholding_parallel.py
python scripts/task.py run-config --config experiments/configs/trail_withholding_main.yaml
python experiments/trail_withholding_report.py --config experiments/configs/trail_withholding_main.yaml
```

The parallel check verifies event-log equivalence with two and eight
workers. The report exports `paired.csv`, `summary.csv`, `consistency.csv`, and
`appendix_table.tex` under `results/processed/trail_withholding_main_v2/`.
The archived `appendix_b_with_timing.tex` also includes the inclusion
and P95 latency columns used in the paper.
