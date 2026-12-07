# Rust simulator

The event-driven simulator implements the frozen-v1 profile. Shared
parameters are in [protocol_frozen_v1.yaml](../experiments/configs/protocol_frozen_v1.yaml).
Cross-implementation checks use [frozen_v1_vectors.yaml](../experiments/golden/frozen_v1_vectors.yaml).

## Incentives and activation

- The target path depth `D` sets the path reward and contribution budget.
- A transaction pays a distributable fee `F` and an irrecoverable cost `g`.
  The score multiplier is `q(tx) = min(1, g / score_cost_reference)`.
- Raw contribution is `q(tx) * gamma`. The simulator applies stake-scaled
  logarithmic saturation and an exponential moving average.
- The active validator set determines the score denominator
  `kappa + sum(active scores)`. The proposer bonus is
  `b_max * x / (zeta + x)`, with `x = damped_score / normalized_stake`.
- Score roots enter a pending queue. The simulator assumes that a canonical
  epoch root is finalized by its configured activation epoch. Proposer weights
  come from the score root eligible for that epoch.

With `--irrecoverable-cost` omitted, the simulator sets `g = F`.
`--initial-liquid-balance` specifies the spendable balance separately from
economic stake. The fee sweep fixes `g` while varying `F`.

## Security measurements

The proposer-influence plot evaluates the analytical envelope against realized
coalition stake. The compact panel uses the theorem's domain of realized stake
below one third. It compares mean proposer weight with the corresponding bound.
Finite-slot proposer frequencies are stochastic measurements.

The fixed-path padding check holds the authenticated path geometry fixed except
for the inserted consecutive identities. The separate network padding sweep
allows propagation timing and first-path selection to vary.

The reporting field `invalid_path_count` counts credit-ineligible path evidence.
A transaction that crosses an epoch boundary can be included with stale path
evidence, which earns zero score and relay credit.

```bash
python scripts/task.py test
python scripts/task.py frozen-smoke
python scripts/task.py frozen-security-main --dry-run
python scripts/task.py frozen-padding-check
```

[Path record and verification](PATH_EVIDENCE.md) · [Paper reproduction](REPRODUCIBILITY.md)
