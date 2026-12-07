// Copyright 2026 The go-ethereum Authors
// This file is part of the go-ethereum library.

package trail

import (
	"bytes"
	"encoding/json"
	"reflect"
	"testing"

	"github.com/ethereum/go-ethereum/common"
	"github.com/ethereum/go-ethereum/core/types"
)

func TestMetadataCacheCompressionPreservesWireAndBlockEvidence(t *testing.T) {
	stores := compactWireTestStores(0, 1)
	sender, receiver := stores[0], stores[1]
	sender.peers["next"] = relayIdentity{receiver.localValidator, receiver.localRelayAddress()}
	sender.compactMetadata = true
	tx := types.NewTx(&types.LegacyTx{Nonce: 52})
	hashes := []common.Hash{tx.Hash()}
	sender.EnsureLocalHash(tx.Hash())
	pending := sender.WireMetadataBatch(hashes, "next", "")
	receiver.RecordInbound(hashes, pending)
	plain := receiver.MetadataBatch(hashes)[0]
	blockHash := common.HexToHash("0x42")
	txs := types.Transactions{tx}
	baseline := receiver.BuildBlockEvidence(blockHash, 17, txs, nil, nil, common.Address{})
	if baseline.EvidenceCount != 1 {
		t.Fatalf("invalid plain-cache fixture: %#v", baseline.UncertifiedTransactions)
	}

	receiver.compressMetadata = true
	receiver.cacheMetadataLocked(tx.Hash(), bytes.Clone(plain))
	stored := receiver.metadata[tx.Hash()]
	if stored[0] != compressedCacheMarker || len(stored) >= len(plain) {
		t.Fatal("expected a smaller compressed cache entry")
	}
	if receiver.metadataCacheBytes != int64(len(stored)) {
		t.Fatal("bad cache byte count after replacing entry")
	}
	got := receiver.MetadataBatch(hashes)[0]
	if !bytes.Equal(got, plain) {
		t.Fatal("compressed cache did not reproduce the original path metadata")
	}
	got[0] ^= 1
	if !bytes.Equal(receiver.MetadataBatch(hashes)[0], plain) {
		t.Fatal("returned metadata aliases cached data")
	}

	receiver.RecordBlockEvidence(blockHash, 17, txs)
	archived := receiver.blocks[blockHash].Transactions[0].cachedMetadata
	if &archived[0] != &stored[0] {
		t.Fatal("archive should share immutable cache data")
	}
	receiver.cacheMetadataLocked(tx.Hash(), TxMetadata("{}"))
	gotBlock, ok := receiver.BlockEvidence(blockHash)
	if !ok || gotBlock.EvidenceRoot != baseline.EvidenceRoot ||
		!reflect.DeepEqual(gotBlock.Transactions, baseline.Transactions) {
		t.Fatal("compression or replacement changed archived evidence")
	}
	if _, err := json.Marshal(gotBlock); err != nil {
		t.Fatalf("block evidence must still use JSON on RPC: %v", err)
	}
	gotBlock.Transactions[0].Metadata[0] ^= 1
	fresh, _ := receiver.BlockEvidence(blockHash)
	if !bytes.Equal(fresh.Transactions[0].Metadata, plain) {
		t.Fatal("returned block evidence aliases archived metadata")
	}
}
