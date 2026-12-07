from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'experiments'))
from devnet_path_audit import audit_live_certificates
from trail_devnet_runner import execution_transaction_hash


class PerPathSmokeAdapterTests(unittest.TestCase):
    def fixture(self):
        hashes=['0x'+'11'*32,'0x'+'22'*32]
        signatures=[bytes([i]*48) for i in [1,2]]
        records=[dict(tx_hash=h,aggregate_signature=list(s)) for h,s in zip(hashes,signatures)]
        message=dict(proposer_index='0',body=dict(execution_payload=dict(block_hash='0xaa',transactions=['0x01','0x02']),trail_evidence_records=records))
        evidence = dict(signature_scheme="per_path_v1", transactions=[
            dict(tx_hash=h, aggregate_signature="0x" + sig.hex())
            for h, sig in zip(hashes, signatures)
        ])
        summary=dict(endpoints=dict(cl_apis=['http://localhost'],el_rpcs=['http://localhost']),blocks=dict(audit_rows=[dict(slot=1)]))
        return dict(data=dict(message=message)),evidence,summary

    def test_beacon_signature_byte_arrays_match_geth_hex(self):
        payload, evidence, summary = self.fixture()
        with tempfile.TemporaryDirectory() as tmp, patch(
            "devnet_path_audit.fetch", return_value=payload
        ), patch("devnet_path_audit.rpc", return_value=evidence):
            rows = audit_live_certificates(summary, Path(tmp))
            self.assertEqual(rows[0]["distinct_signatures"], 2)

    def test_block_wide_signature_field_is_rejected(self):
        payload, evidence, summary = self.fixture()
        evidence["aggregate_signature"] = evidence["transactions"][0]["aggregate_signature"]
        with tempfile.TemporaryDirectory() as tmp, patch(
            "devnet_path_audit.fetch", return_value=payload
        ), patch("devnet_path_audit.rpc", return_value=evidence):
            with self.assertRaises(AssertionError):
                audit_live_certificates(summary, Path(tmp))

    def test_swapped_per_transaction_signature_is_detected(self):
        payload,evidence,summary=self.fixture()
        evidence['transactions'][0]['aggregate_signature']=evidence['transactions'][1]['aggregate_signature']
        with tempfile.TemporaryDirectory() as tmp,patch('devnet_path_audit.fetch',return_value=payload),patch('devnet_path_audit.rpc',return_value=evidence):
            with self.assertRaises(AssertionError):audit_live_certificates(summary, Path(tmp))

    def test_indexed_records_match_geth_transaction_positions(self):
        payload, evidence, summary = self.fixture()
        body = payload['data']['message']['body']
        for index, (record, tx, raw) in enumerate(zip(
            body['trail_evidence_records'], evidence['transactions'], body['execution_payload']['transactions'],
        )):
            record.pop('tx_hash')
            record['tx_index'] = str(index)
            tx['index'] = index
            tx['tx_hash'] = execution_transaction_hash(raw)
        with tempfile.TemporaryDirectory() as tmp, patch('devnet_path_audit.fetch', return_value=payload), patch('devnet_path_audit.rpc', return_value=evidence):
            rows = audit_live_certificates(summary, Path(tmp))
            self.assertEqual(rows[0]['distinct_signatures'], 2)


if __name__=='__main__':unittest.main()
