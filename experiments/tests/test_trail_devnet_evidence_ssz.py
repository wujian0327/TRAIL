import csv
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trail_devnet_runner import (
    evidence_transaction_hash,
    trail_evidence_in_block_ssz,
    trail_evidence_list_ssz,
    write_records_csv,
)


def signed_block_with_evidence(payload: bytes) -> bytes:
    # Minimal envelope containing the offsets read by the evidence audit.
    body_fixed_size = 240
    return (
        struct.pack("<I", 100)
        + bytes(96 + 80)
        + struct.pack("<I", 84)
        + bytes(232)
        + struct.pack("<II", body_fixed_size, body_fixed_size + len(payload))
        + payload
        + bytes(16)
    )


class TrailDevnetEvidenceSszTests(unittest.TestCase):
    def test_indexed_transaction_reference_saves_28_bytes(self):
        fields = dict(aggregate_signature="0x" + "55" * 48, relay_path=[0, 1, 2, 3, 255])
        legacy = trail_evidence_list_ssz([dict(fields, tx_hash="0x" + "11" * 32)], 1)
        records = [dict(fields, tx_index="513")]
        payload = trail_evidence_list_ssz(records, 1)
        self.assertEqual(len(payload), 89)
        self.assertEqual(len(legacy) - len(payload), 28)
        self.assertEqual(payload[4:8], (513).to_bytes(4, "little"))
        block = signed_block_with_evidence(payload)
        self.assertEqual(trail_evidence_in_block_ssz(block, records), (payload, 1))

    def test_resolves_transaction_index_and_rejects_out_of_bounds(self):
        hashes = ["0x" + "11" * 32, "0x" + "22" * 32]
        self.assertEqual(evidence_transaction_hash({"tx_index": "1"}, hashes), hashes[1])
        for index in (-1, 2):
            with self.assertRaisesRegex(ValueError, "outside execution payload"):
                evidence_transaction_hash({"tx_index": index}, hashes)

    def test_csv_exports_transaction_index_and_supports_legacy_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "records.csv"
            write_records_csv(path, [{"tx_index": 0, "path": [1, 2]}, {"path": [2, 3]}])
            with path.open(newline="") as result:
                rows = list(csv.DictReader(result))
        self.assertEqual([row["tx_index"] for row in rows], ["0", ""])

    def test_reconciles_byte_and_legacy_indices(self):
        records = [dict(tx_hash="0x" + "11" * 32, aggregate_signature="0x" + "55" * 48,
                        relay_path=[0, 1, 2, 3, 255])]
        for width, expected_size in ((1, 117), (8, 152)):
            with self.subTest(width=width):
                payload = trail_evidence_list_ssz(records, width)
                self.assertEqual(len(payload), expected_size)
                block = signed_block_with_evidence(payload)
                self.assertEqual(trail_evidence_in_block_ssz(block, records), (payload, width))

    def test_zero_index_with_trailing_zeros_uses_the_exact_list_boundary(self):
        records = [dict(tx_hash="0x" + "22" * 32, aggregate_signature="0x" + "55" * 48,
                        relay_path=[0])]
        payload = trail_evidence_list_ssz(records, 1)
        block = signed_block_with_evidence(payload)
        self.assertIn(trail_evidence_list_ssz(records, 8), block)
        self.assertEqual(trail_evidence_in_block_ssz(block, records), (payload, 1))

    def test_rejects_mismatched_index_bytes(self):
        record = dict(tx_hash="0x" + "33" * 32, aggregate_signature="0x" + "55" * 48,
                      relay_path=[0, 255])
        payload = trail_evidence_list_ssz([record], 1)
        block = signed_block_with_evidence(payload)
        with self.assertRaisesRegex(ValueError, "does not match"):
            trail_evidence_in_block_ssz(block, [dict(record, relay_path=[0, 254])])
