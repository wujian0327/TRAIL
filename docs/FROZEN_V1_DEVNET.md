# Ethereum Devnet

The prototype runs modified Geth and Lighthouse clients with the
[frozen-v1 profile](../experiments/configs/protocol_frozen_v1.yaml).
[Client build and run commands](REPRODUCIBILITY.md#rerun-the-real-client-devnet)

## Block evidence

Geth's `trail_getBlockEvidence` returns an independent `per_path_v1` BLS
aggregate for each certified transaction. Each aggregate covers the origin
proof and both endpoint signatures for each completed edge. The RPC lists
uncertified transactions with their indices, hashes, and rejection reasons.

Lighthouse stores a 48-byte signature and one-byte global validator indices in
each inline evidence record. A zero-based index into the execution payload
lets Lighthouse recover the transaction hash from the transaction bytes.
The record also carries the evidence epoch and the two cost fields. [SSZ record](../ethereum-trail/lighthouse/consensus/types/src/block/beacon_block_body.rs)

Lighthouse reconstructs the signed statements using the transaction hash,
chain, epoch, path prefix, and registered identities. It checks each signature
independently and caches parsed, subgroup-validated keys for the registry.
Packing enforces the record cap, path length, and total identity-work budget.
The logs record each omitted transaction and its reason. An origin-only
certificate still authenticates the origin and earns zero relay credit.

## Costs and scores

The distributable fee is `gas_used * effective_tip`. The irrecoverable cost
is `gas_used * base_fee`, which backs score through
`min(1, irrecoverable_cost_wei / score_cost_reference_wei)`. Geth derives the
relay epoch from the canonical execution head and the configured slot and
epoch durations. Stale certificates are checked against their signed epoch
and earn zero score or relay credit. Future-epoch or invalid evidence prevents
the evidence batch from receiving credit.

Proposer selection uses the bounded bonus from the relevant finalized score
root. For an epoch `e`, the latest eligible root is at or before
`e - score_activation_delay_epochs`. The first lookup caches the selected score
map for that epoch. [Shared score semantics](FROZEN_V1_SIMULATOR.md)

## Validation and measurement

```bash
(cd ethereum-trail/go-ethereum-trail && go test ./eth/trail ./eth/protocols/eth)
(cd ethereum-trail/lighthouse && cargo test -p state_processing -p beacon_chain --lib trail_)
python scripts/task.py frozen-devnet-check
```

The 128 tx/slot paper table compares PoS and TRAIL for one paired seed
with two warm-up epochs and two measurement epochs. The live audit matches
each block-inline certificate to the proposer's Geth evidence and checks each
transaction's signature. The throughput, SSZ size, memory, and libp2p metrics
come from the measurement window. Devnet verification histograms estimate
per-block TRAIL evidence verification time. [Measurement runner](../experiments/run_trail_compact_metadata.py) · [Certificate audit](../experiments/devnet_path_audit.py)
