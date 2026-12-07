# Core evidence storage

The paper's grouped figure models full retention of one four-hop record
per transaction. Each block contains 100, 1,000, or 4,000 transactions and
uses a 100-validator roster. The vertical axis uses decimal KB.

| Scheme | Core size for a block of (z) transactions | Fields |
|---|---:|---|
| TRAIL | (800 + 52z) bytes | A 48 B BLS signature and four 1 B indices per path. The shared validator table budgets 800 B per block. |
| Ersoy | (163z) bytes | Three 33 B compressed relay public keys and one 64 B compact client signature per path. The path identifier is reconstructed using the leader credential, leader key, and ordered relay keys. |
| Plutus | (384z) bytes | Four 32 B public keys and four 64 B signatures per propagation record, under the full-retention assumption. |

The accounting covers the path evidence fields and TRAIL's shared table.
Transactions, Chain ID, evidence epoch, and generic encoding fields are outside
this accounting scope. The Ersoy encoding uses compact-key assumptions. The
Plutus estimate uses the propagation format described in the thesis and
assumes those records are all retained. [Per-scheme source notes](evidence_size_paper_verification.md)

```bash
python experiments/plot_onchain_path_storage_grouped.py \
  --pdf figures/reproduced/onchain_path_evidence_storage.pdf \
  --csv figures/reproduced/onchain_path_evidence_storage.csv
```

The Rust storage experiment also exports the protocol-native and full-retention
scenarios separately. `protocol_native.csv` applies each protocol's disclosure
rule, and `full_evidence_retention.csv` models retaining one complete record per
transaction. See the [encoding source](../src/bin/onchain_path_storage.rs) and
[block validator compression method](block_validator_compression_v2.md).

```bash
cargo run --locked --release --bin onchain_path_storage -- \
  --output-dir results/reproduced/onchain_path_storage
```
