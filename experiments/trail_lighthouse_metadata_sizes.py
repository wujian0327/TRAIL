#!/usr/bin/env python3
"""Losslessly model shared inline metadata on archived Electra/minimal signed blocks."""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
from struct import pack, pack_into, unpack_from
import subprocess
import tempfile

from trail_devnet_runner import trail_evidence_in_block_ssz, trail_record_ssz

FIELDS = ("epoch", "priority_fee_wei", "irrecoverable_cost_wei")
# Minimal Electra body offsets, including the TRAIL evidence list.
BODY_OFFSETS = (*range(232, 256, 4), *range(356, 372, 4))


def offset_list(records):
    cursor = 4 * len(records)
    offsets = bytearray()
    for record in records:
        offsets += pack("<I", cursor)
        cursor += len(record)
    return bytes(offsets) + b"".join(records)


def fields(record):
    return tuple(int(record[field]) for field in FIELDS)


def shared_evidence(records):
    table = sorted({fields(record) for record in records})
    lookup = {value: index for index, value in enumerate(table)}
    if len(table) > 256:
        raise ValueError("fixture exceeds shared metadata table capacity")
    entries = []
    for record in records:
        original = trail_record_ssz(record, 1)
        entries.append(original[:4] + bytes([lookup[fields(record)]]) + pack("<I", 57) + original[32:])
    return pack("<BH", 1, len(table)) + b"".join(pack("<QQQ", *row) for row in table) + offset_list(entries)


def restore_evidence(payload):
    mode, count = unpack_from("<BH", payload)
    if mode != 1 or not 1 <= count <= 256:
        raise ValueError("invalid shared metadata header")
    table = [payload[3 + 24 * i:3 + 24 * (i + 1)] for i in range(count)]
    records = payload[3 + 24 * count:]
    first, = unpack_from("<I", records)
    if not 4 <= first <= len(records) or first % 4:
        raise ValueError("invalid shared record list")
    ends = [unpack_from("<I", records, i)[0] for i in range(0, first, 4)] + [len(records)]
    restored = []
    for start, end in zip(ends, ends[1:]):
        if end - start < 57 or end > len(records) or records[start + 4] >= count:
            raise ValueError("invalid shared record")
        item = records[start:end]
        if unpack_from("<I", item, 5)[0] != 57:
            raise ValueError("invalid shared path offset")
        restored.append(item[:4] + table[item[4]] + pack("<I", 80) + item[9:])
    return offset_list(restored)


def replace_evidence(block, original, replacement):
    message, = unpack_from("<I", block)
    body = message + unpack_from("<I", block, message + 80)[0]
    offsets = [unpack_from("<I", block, body + position)[0] for position in BODY_OFFSETS]
    if (offsets[0] != 372 or offsets != sorted(offsets) or offsets[-1] > len(block) - body
            or block[body + offsets[0]:body + offsets[1]] != original):
        raise ValueError("block does not match the Electra/minimal fixture")
    prefix = bytearray(block[:body + offsets[0]])
    delta = len(replacement) - len(original)
    for position, old in zip(BODY_OFFSETS[1:], offsets[1:]):
        pack_into("<I", prefix, body + position, old + delta)
    return bytes(prefix) + replacement + block[body + offsets[1]:]


def lighthouse_snappy_sizes(blocks):
    # Use the exact snap version in the Lighthouse Cargo.lock and the same raw Encoder.
    source = r'''
use std::io::{self, Read};
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut stream = Vec::new();
    io::stdin().read_to_end(&mut stream)?;
    let mut cursor = &stream[..];
    while !cursor.is_empty() {
        let (size, rest) = cursor.split_at(4);
        let (block, remaining) = rest.split_at(u32::from_le_bytes(size.try_into()?) as usize);
        let compressed = snap::raw::Encoder::new().compress_vec(block)?;
        if snap::raw::Decoder::new().decompress_vec(&compressed)? != block {
            return Err("Snappy round trip failed".into());
        }
        println!("{}", compressed.len());
        cursor = remaining;
    }
    Ok(())
}
'''
    data = b"".join(pack("<I", len(block)) + block for block in blocks)
    with tempfile.TemporaryDirectory(prefix="trail-lighthouse-snap-") as temp:
        root = Path(temp)
        (root / "Cargo.toml").write_text(
            '[package]\nname = "trail-snap-sizes"\nversion = "0.1.0"\nedition = "2021"\n'
            '[dependencies]\nsnap = "=1.1.1"\n'
        )
        (root / "src").mkdir()
        (root / "src/main.rs").write_text(source)
        result = subprocess.run(
            ["cargo", "run", "--quiet", "--release", "--offline", "--manifest-path", str(root / "Cargo.toml")],
            input=data, stdout=subprocess.PIPE, check=True,
        )
        sizes = [int(line) for line in result.stdout.splitlines()]
    if len(sizes) != len(blocks):
        raise ValueError("wrong number of Snappy measurements")
    return sizes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    summary = json.loads((args.run_dir / "summary.json").read_text())
    by_slot = defaultdict(list)
    for row in summary["blocks"]["records"]:
        by_slot[row["slot"]].append({
            **row, "relay_path": row["path"], "aggregate_signature": row["aggregate_signature_hex"],
        })
    rows = []
    blocks = []
    for row in summary["blocks"]["audit_rows"]:
        slot = row["slot"]
        original = (args.run_dir / "blocks_ssz" / f"slot_{slot}.ssz").read_bytes()
        records = sorted(by_slot[slot], key=lambda record: record["record_index"])
        if len(records) != row["evidence_record_count"] or len(original) != row["block_ssz_bytes"]:
            raise ValueError(f"archive block or records incomplete at slot {slot}")
        candidate = original
        without_evidence = original
        if records:
            evidence, columns = trail_evidence_in_block_ssz(original, records)
            if columns != 1:
                raise ValueError(f"unexpected validator index width at slot {slot}")
            compact = shared_evidence(records)
            restored = restore_evidence(compact)
            candidate = replace_evidence(original, evidence, compact)
            without_evidence = replace_evidence(original, evidence, b"")
            if replace_evidence(candidate, compact, restored) != original:
                raise ValueError(f"candidate round trip changed original block at slot {slot}")
        blocks.extend((original, candidate, without_evidence))
        rows.append(dict(slot=slot, records=len(records), unique_field_tuples=len({fields(r) for r in records}),
                         original_ssz_bytes=len(original), modeled_shared_ssz_bytes=len(candidate),
                         ssz_saved_bytes=len(original) - len(candidate)))
    sizes = lighthouse_snappy_sizes(blocks)
    for i, row in enumerate(rows):
        old, new, empty = sizes[3 * i:3 * i + 3]
        row.update(original_snappy_bytes=old, modeled_shared_snappy_bytes=new, snappy_saved_bytes=old-new,
                   modeled_empty_list_snappy_bytes=empty, evidence_increment_snappy_bytes=old-empty)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
