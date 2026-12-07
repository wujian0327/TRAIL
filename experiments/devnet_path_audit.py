"""Cross-check Geth per-path BLS signatures with Lighthouse block evidence."""

import json
import urllib.request

from trail_devnet_runner import decoded_bytes, evidence_transaction_hash, execution_transaction_hash


def rpc(endpoint,method,params):
    request=urllib.request.Request(endpoint,data=json.dumps(dict(jsonrpc='2.0',id=1,method=method,params=params)).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(request,timeout=30) as response:payload=json.load(response)
    if 'error' in payload:raise RuntimeError(payload['error'])
    return payload['result']


def fetch(url):
    with urllib.request.urlopen(url,timeout=30) as response:return json.load(response)


def audit_live_certificates(summary, directory):
    cl=summary['endpoints']['cl_apis'][0]
    endpoints=summary['endpoints']['el_rpcs']
    audits=[]
    for block in summary['blocks']['audit_rows']:
        slot=block['slot'];message=fetch(f'{cl}/eth/v2/beacon/blocks/{slot}')['data']['message']
        body=message['body'];execution=body.get('execution_payload') or body.get('executionPayload')
        onchain=body.get('trail_evidence_records') or body.get('trailEvidenceRecords') or []
        proposer=int(message['proposer_index'])
        evidence=rpc(endpoints[proposer],'trail_getBlockEvidence',[execution['block_hash']])
        transactions={tx['tx_hash'].lower():tx for tx in evidence.get('transactions',[])}
        payload_hashes=[execution_transaction_hash(tx) for tx in execution['transactions']]
        hashes={evidence_transaction_hash(record,payload_hashes) for record in onchain}
        assert len(hashes)==len(onchain),'duplicate on-chain transaction evidence'
        for record in onchain:
            tx=transactions[evidence_transaction_hash(record,payload_hashes)]
            if record.get('tx_index') is not None:
                assert int(record['tx_index'])==int(tx['index'])
            signature=tx.get('aggregate_signature')
            assert signature and decoded_bytes(record['aggregate_signature'],48)==decoded_bytes(signature,48)
        assert evidence['signature_scheme'] == 'per_path_v1'
        assert 'aggregate_signature' not in evidence
        assert len({decoded_bytes(record['aggregate_signature'], 48) for record in onchain}) == len(onchain)
        audits.append(dict(slot=slot,proposer_index=proposer,execution_block_hash=execution['block_hash'],
            transaction_count=len(execution['transactions']),onchain_certificates=len(onchain),
            distinct_signatures=len({decoded_bytes(r['aggregate_signature'],48) for r in onchain}),
            el_certificates_not_carried=[dict(tx_hash=h,reason='CL count/work cap or explicit construction rejection') for h in sorted(set(transactions)-hashes)],
            geth_uncertified_transactions=evidence.get('uncertified_transactions',[]),geth_evidence=evidence))
    (directory/'certificate_audit.json').write_text(json.dumps(audits,indent=2)+'\n')
    return audits
