// Copyright 2026 The go-ethereum Authors
// This file is part of the go-ethereum library.

package trail

import (
	"bytes"

	"github.com/ethereum/go-ethereum/common"
	"github.com/golang/snappy"
)

// The store takes ownership of metadata and never mutates it. Block evidence
// can therefore share the same bytes, even if a cache entry is later replaced.
type cachedTxMetadata []byte

const compressedCacheMarker = 0x82 // Disjoint from the existing JSON representation.

func (s *Store) cacheMetadataLocked(hash common.Hash, raw TxMetadata) {
	stored := cachedTxMetadata(raw)
	if s.compressMetadata {
		compressed := snappy.Encode(nil, raw)
		if len(compressed)+1 < len(raw) {
			stored = make(cachedTxMetadata, len(compressed)+1)
			stored[0] = compressedCacheMarker
			copy(stored[1:], compressed)
		}
	}
	s.metadataCacheBytes += int64(len(stored)) - int64(len(s.metadata[hash]))
	s.metadata[hash] = stored
	txMetadataCacheBytes.Update(s.metadataCacheBytes)
	txMetadataCacheEntries.Update(int64(len(s.metadata)))
}

func (raw cachedTxMetadata) json() TxMetadata {
	if len(raw) == 0 || raw[0] != compressedCacheMarker {
		return TxMetadata(raw)
	}
	decoded, err := snappy.Decode(nil, raw[1:])
	if err != nil {
		return nil
	}
	return TxMetadata(decoded)
}

func (raw cachedTxMetadata) copyJSON() TxMetadata {
	if len(raw) != 0 && raw[0] == compressedCacheMarker {
		return raw.json()
	}
	return bytes.Clone(TxMetadata(raw))
}
