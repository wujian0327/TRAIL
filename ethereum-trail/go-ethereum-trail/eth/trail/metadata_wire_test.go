package trail

import (
	"bytes"
	"encoding/json"
	"testing"

	"github.com/ethereum/go-ethereum/common"
	blst "github.com/supranational/blst/bindings/go"
)

func TestCompactWirePreservesSignedPath(t *testing.T) {
	hash := common.HexToHash("0x8296")
	hashes := []common.Hash{hash}
	stores := compactWireTestStores(0, 1, 255, 256)
	stores[0].EnsureLocalHash(hash)
	for _, store := range stores {
		store.compactMetadata = true
	}
	for i, sender := range stores[:len(stores)-1] {
		receiver := stores[i+1]
		sender.peers["next"] = relayIdentity{receiver.localValidator, receiver.localRelayAddress()}
		legacy := sender.MetadataBatchForPeer(hashes, "next")[0]
		wire := sender.WireMetadataBatch(hashes, "next", "")[0]
		if receiver.localValidator > 255 {
			if !bytes.Equal(wire, legacy) {
				t.Fatal("global index 256 should fall back to JSON without truncation")
			}
		} else if want := 68 + 97*(i+1) - 48; len(wire) != want || wire[0] != compactMetadataV1 {
			t.Fatalf("pending path length = %d, want %d", len(wire), want)
		}
		var decoded propagationMetadata
		if err := receiver.decodeWireMetadata(hash, wire, &decoded); err != nil {
			t.Fatal(err)
		}
		decodedJSON, err := json.Marshal(decoded)
		if err != nil || !bytes.Equal(decodedJSON, legacy) {
			t.Fatalf("wire round trip changed the path: %v", err)
		}
		wantCompleted, err := receiver.completeInbound(hash, legacy)
		if err != nil {
			t.Fatal(err)
		}
		receiver.RecordInbound(hashes, []TxMetadata{wire})
		gotCompleted := receiver.MetadataBatch(hashes)[0]
		if !bytes.Equal(gotCompleted, wantCompleted) {
			t.Fatal("inbound wire encoding changed completed path")
		}
		got, records, err := receiver.pathAggregateSignature(hash, gotCompleted)
		if err != nil || len(records) != 1+2*(i+1) {
			t.Fatalf("completed path aggregate failed: signatures=%d, err=%v", len(records), err)
		}
		want, _, err := receiver.pathAggregateSignature(hash, wantCompleted)
		if err != nil || got != want {
			t.Fatalf("wire encoding changed the aggregate signature: %v", err)
		}
	}
	if raw := stores[0].WireMetadataBatch(hashes, "", "")[0]; len(raw) != 68 {
		t.Fatalf("origin wire length = %d, want 68", len(raw))
	}
	if raw := stores[1].WireMetadataBatch(hashes, "", "")[0]; len(raw) != 165 {
		t.Fatalf("complete one-hop wire length = %d, want 165", len(raw))
	}
}

func TestCompactWireRejectsMalformedOrReboundProof(t *testing.T) {
	hash := common.HexToHash("0x1234")
	stores := compactWireTestStores(7, 8)
	sender, receiver := stores[0], stores[1]
	sender.EnsureLocalHash(hash)
	sender.peers["next"] = relayIdentity{receiver.localValidator, receiver.localRelayAddress()}
	sender.compactMetadata = true
	wire := sender.WireMetadataBatch([]common.Hash{hash}, "next", "")[0]
	tests := []struct {
		name   string
		offset int
		value  byte
	}{
		{"bad version", 0, 0x82},
		{"changed epoch", 8, wire[8] ^ 1},
		{"unknown origin", 17, 255},
		{"wrong origin signature", 18, 0},
		{"impossible hop count", compactHeader - 2, 0},
		{"unknown flag", compactHeader - 1, 2},
		{"unknown destination", compactHeader, 255},
		{"repeated identity", compactHeader, byte(sender.localValidator)},
		{"wrong sender signature", compactHeader + 1, 0},
	}
	for _, item := range tests {
		t.Run(item.name, func(t *testing.T) {
			damaged := bytes.Clone(wire)
			damaged[item.offset] = item.value
			if _, err := receiver.completeInbound(hash, damaged); err == nil {
				t.Fatal("accepted changed wire metadata")
			}
		})
	}
	for n := 0; n < len(wire); n++ {
		if _, err := receiver.completeInbound(hash, wire[:n]); err == nil {
			t.Fatalf("accepted a %d-byte truncated sidecar", n)
		}
	}
	if _, err := receiver.completeInbound(hash, append(bytes.Clone(wire), 0)); err == nil {
		t.Fatal("accepted trailing bytes")
	}
	if _, err := receiver.completeInbound(common.HexToHash("0x2345"), wire); err == nil {
		t.Fatal("accepted a different transaction hash")
	}
	receiver.chainID++
	if _, err := receiver.completeInbound(hash, wire); err == nil {
		t.Fatal("accepted a different chain ID")
	}
}

func compactWireTestStores(indices ...uint64) []*Store {
	stores := make([]*Store, 0, len(indices))
	for _, index := range indices {
		keyMaterial := fallbackRelayAddress(index)
		stores = append(stores, testStore(index, blst.KeyGen([]byte(keyMaterial))))
	}
	for _, store := range stores {
		for _, relay := range stores {
			store.registerRelayIdentity(relay.localValidator, relay.localRelayAddress(), relay.publicKey)
		}
	}
	return stores
}
