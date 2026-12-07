#!/usr/bin/env python3
"""Join Lighthouse gossipsub traces to archived canonical beacon blocks."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
from statistics import mean

BEACON_TOPIC = re.compile(r"/eth2/[0-9a-f]{8}/beacon_block/ssz_snappy")
HANDLER_SEND = re.compile(
    r"\bSending gossipsub message\s+(?P<peer>\S+)\s+(?P<kind>Publish|Forward) "
    r"\{ message_id: MessageId\((?P<id>[0-9a-f]{40})\), "
    r"message: RawMessage \{ .*?data length: (?P<size>\d+),"
)
BEHAVIOUR_SEND = re.compile(
    r"\bSending Rpc\s+(?P<peer>\S+)\s+(?P<kind>Publish|Forward) "
    r"\{ message_id: MessageId\((?P<id>[0-9a-f]{40})\), "
    r"message: RawMessage \{ .*?data length: (?P<size>\d+),"
)
ID_AT_END = re.compile(r"\b([0-9a-f]{40})\s*$")


def message_id(topic: str, signed_block: bytes) -> str:
    # Altair-and-later Lighthouse IDs use the contents before Snappy.
    topic_bytes = topic.encode("ascii")
    prefix = bytes((1, 0, 0, 0)) + len(topic_bytes).to_bytes(8, "little") + topic_bytes
    return hashlib.sha256(prefix + signed_block).hexdigest()[:40]


def read_traces(run: Path, nodes: int):
    logs = sorted((run / "client_logs").glob("cl-*.libp2p.log"))
    if len(logs) != nodes:
        raise ValueError(f"{run}: expected {nodes} libp2p logs, found {len(logs)}")
    topics = set()
    queued = defaultdict(list)
    handler = defaultdict(list)
    receives = defaultdict(Counter)
    duplicates = defaultdict(Counter)
    for path in logs:
        sender = path.name.removesuffix(".libp2p.log")
        with path.open() as handle:
            for line in handle:
                event_type = None
                if "Sending gossipsub message" in line:
                    event_type, events = HANDLER_SEND, handler
                elif "Sending Rpc" in line:
                    event_type, events = BEHAVIOUR_SEND, queued
                block_message = "Publish {" in line or "Forward {" in line
                if event_type and block_message and (topic := BEACON_TOPIC.search(line)):
                    match = event_type.search(line)
                    if not match:
                        raise ValueError(f"{path}: unrecognized beacon-block RPC log format: {line.rstrip()}")
                    topics.add(topic.group())
                    events[match["id"]].append((sender, match["peer"], match["kind"], int(match["size"])))
                elif "Put message in duplicate_cache and resolve promises" in line:
                    if match := ID_AT_END.search(line):
                        receives[match[1]][sender] += 1
                elif "Message already received, ignoring" in line:
                    if match := ID_AT_END.search(line):
                        duplicates[match[1]][sender] += 1
    if not topics:
        raise ValueError(f"{run}: no beacon-block messages in the archived traces")
    return topics, queued, handler, receives, duplicates


def analyze(run: Path, mode: str):
    summary = json.loads((run / "summary.json").read_text())
    raw_window = summary["workload"]["measurement_window"]
    formal = summary["formal_experiment"]
    nodes = formal["resources"]["node_count"]
    if not formal["measurement_quality"]["passed"]:
        raise ValueError(f"{run}: formal measurement quality checks failed")
    topics, queued, handler, receives, duplicates = read_traces(run, nodes)
    rows = []
    for block in summary["blocks"]["audit_rows"]:
        slot = block["slot"]
        signed = (run / "blocks_ssz" / f"slot_{slot}.ssz").read_bytes()
        if len(signed) != block["block_ssz_bytes"]:
            raise ValueError(f"{run}: slot {slot} SSZ length does not match the audit")
        ids = [(topic, message_id(topic, signed)) for topic in sorted(topics)]
        known = [(topic, mid) for topic, mid in ids if mid in handler]
        if len(known) != 1:
            raise ValueError(f"{run}: slot {slot} must match one traced block ID, found {len(known)}")
        topic, mid = known[0]
        outgoing = handler[mid]
        sizes = {item[3] for item in outgoing}
        if len(sizes) != 1:
            raise ValueError(f"{run}: slot {slot} has more than one compressed size")
        sizes = sizes.pop()
        sent_counts = Counter(outgoing)
        queued_counts = Counter(queued[mid])
        if sent_counts - queued_counts:
            raise ValueError(f"{run}: slot {slot} handler events missing matching enqueue events")
        kinds = Counter(kind for _, _, kind, _ in outgoing)
        endpoints = {(sender, peer) for sender, peer, _, _ in outgoing}
        unique_receivers = len(receives[mid])
        if not unique_receivers:
            raise ValueError(f"{run}: slot {slot} has no inbound decode/dedup records")
        rows.append(dict(
            mode=mode, slot=slot, block_root=block["block_root"], topic=topic, message_id=mid,
            block_transactions=block["block_transaction_count"], block_ssz_bytes=len(signed),
            compressed_payload_bytes=sizes, queued_messages=len(queued[mid]),
            outbound_handler_events=len(outgoing), published=kinds["Publish"], forwarded=kinds["Forward"],
            distinct_recipient_peers=len({peer for _, peer in endpoints}),
            distinct_sender_peer_pairs=len(endpoints), repeated_send_pairs=len(outgoing) - len(endpoints),
            receiving_nodes=unique_receivers, first_observed_receptions=sum(receives[mid].values()),
            duplicate_receptions=sum(duplicates[mid].values()), payload_bytes_out=sizes * len(outgoing),
        ))
    count = len(rows)
    attempts = sum(row["outbound_handler_events"] for row in rows)
    payload = sum(row["payload_bytes_out"] for row in rows)
    duplicate_payload = sum(
        row["compressed_payload_bytes"] * row["duplicate_receptions"] for row in rows
    )
    libp2p = formal["prometheus"]["lighthouse_libp2p_transport_bytes"]["Outbound"]
    dur = raw_window["duration_seconds"]
    return rows, dict(
        mode=mode, nodes=nodes, window_seconds=dur, canonical_blocks=count,
        missed_slots=summary["blocks"]["missed_slots"],
        offered_transactions=raw_window["target_transaction_count"],
        included_transactions=raw_window["included_in_window_count"],
        transactions_success=summary["workload"]["success_count"],
        acceptance_passed=formal["acceptance"]["passed"],
        mean_compressed_payload_bytes=mean(row["compressed_payload_bytes"] for row in rows),
        mean_bytes_per_outbound_handler_event=payload / attempts,
        publish_per_block=mean(row["published"] for row in rows),
        forwards_per_block=mean(row["forwarded"] for row in rows),
        sends_per_block=attempts / count,
        distinct_recipient_peers_per_block=mean(row["distinct_recipient_peers"] for row in rows),
        repeated_send_pairs=sum(row["repeated_send_pairs"] for row in rows),
        receiving_nodes_per_block=mean(row["receiving_nodes"] for row in rows),
        duplicate_receptions_per_block=mean(row["duplicate_receptions"] for row in rows),
        queued_minus_handler=sum(row["queued_messages"] - row["outbound_handler_events"] for row in rows),
        handler_events_minus_receptions=attempts - sum(
            row["first_observed_receptions"] + row["duplicate_receptions"] for row in rows
        ),
        canonical_block_payload_tx_mib_s_node=payload / nodes / dur / 2**20,
        duplicate_reception_payload_mib_s_node=duplicate_payload / nodes / dur / 2**20,
        libp2p_tx_mib_s_node=libp2p / nodes / dur / 2**20,
    )


def write_csv(path: Path, rows):
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pos", required=True, type=Path)
    parser.add_argument("--trail", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    blocks, runs = [], []
    hashes = []
    for mode, folder in (("PoS", args.pos), ("TRAIL", args.trail)):
        rows, totals = analyze(folder, mode)
        blocks.extend(rows)
        runs.append(totals)
        txs = json.loads((folder / "summary.json").read_text())["workload"]["txs"]
        hashes.append([tx.get("tx_hash") for tx in txs])
    for run in runs:
        run["same_workload_transaction_hashes"] = hashes[0] == hashes[1]
    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / "per_block.csv", blocks)
    write_csv(args.out / "comparison.csv", runs)


if __name__ == "__main__":
    main()
