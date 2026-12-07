package trail

import (
	"bytes"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"math"

	"github.com/ethereum/go-ethereum/common"
	blst "github.com/supranational/blst/bindings/go"
)

const (
	compactMetadataV1  = 0x81
	compactSignature   = blst.BLST_P1_COMPRESS_BYTES
	compactHeader      = 20 + compactSignature
	compactEdge        = 1 + 2*compactSignature
	compactPendingFlag = 1
)

// V1 carries the version, epoch, creation time, origin index, origin signature,
// hop count and pending flag. A hop carries its destination index and both
// signatures, except for the pending final receiver signature. The packet hash
// and the local chain and relay registry supply the remaining signed fields.
func (s *Store) encodeCompactMetadata(hash common.Hash, raw TxMetadata) TxMetadata {
	var meta propagationMetadata
	if err := json.Unmarshal(raw, &meta); err != nil {
		return nil
	}
	if meta.Version != 1 || meta.Domain != Domain || meta.ChainID != s.chainID || meta.TxHash != hash.Hex() ||
		meta.OriginRelayValidatorIndex > math.MaxUint8 || len(meta.Paths) > math.MaxUint8 {
		return nil
	}
	from := meta.OriginRelayValidatorIndex
	fromAddress := s.compactRelayAddress(from)
	originKey, err := hexBytes(meta.OriginRelayPubkey)
	if err != nil || fromAddress == "" || fromAddress != meta.OriginRelayAddress ||
		!bytes.Equal(originKey, s.relayPubkeys[from]) {
		return nil
	}
	pending := meta.hasPendingHop()
	if meta.Status != wirePathStatus(len(meta.Paths), pending) {
		return nil
	}
	out := make(TxMetadata, 0, compactWireSize(len(meta.Paths), pending))
	out = append(out, compactMetadataV1)
	out = binary.BigEndian.AppendUint64(out, meta.Epoch)
	out = binary.BigEndian.AppendUint64(out, uint64(meta.CreatedUnixMillis))
	out = append(out, byte(from))
	out, ok := appendWireSignature(out, meta.OriginSignature)
	if !ok {
		return nil
	}
	out = append(out, byte(len(meta.Paths)), 0)
	if pending {
		out[compactHeader-1] = compactPendingFlag
	}
	prefix := chainValue(hash, meta.ChainID, meta.Epoch, []string{fromAddress}, 0)
	for i, edge := range meta.Paths {
		toAddress := s.compactRelayAddress(edge.To)
		if edge.To > math.MaxUint8 || toAddress == "" || toAddress != edge.ToAddress ||
			edge.From != from || edge.FromAddress != fromAddress || edge.Prefix != wireHex(prefix) {
			return nil
		}
		out = append(out, byte(edge.To))
		out, ok = appendWireSignature(out, edge.SenderSignature)
		if !ok {
			return nil
		}
		if !pending || i != len(meta.Paths)-1 {
			out, ok = appendWireSignature(out, edge.ReceiverSignature)
			if !ok {
				return nil
			}
		}
		from, fromAddress = edge.To, toAddress
		prefix = advancePathPrefix(prefix, toAddress)
	}
	return out
}

func (s *Store) decodeWireMetadata(hash common.Hash, raw TxMetadata, meta *propagationMetadata) error {
	if len(raw) == 0 || raw[0] != compactMetadataV1 {
		return json.Unmarshal(raw, meta)
	}
	if len(raw) < compactHeader {
		return fmt.Errorf("short compact TRAIL metadata")
	}
	hops, flags := int(raw[compactHeader-2]), raw[compactHeader-1]
	pending := flags == compactPendingFlag
	if flags > compactPendingFlag || pending && hops == 0 || len(raw) != compactWireSize(hops, pending) {
		return fmt.Errorf("invalid compact TRAIL metadata length or flags")
	}
	from := uint64(raw[17])
	fromAddress := s.compactRelayAddress(from)
	if fromAddress == "" {
		return fmt.Errorf("unknown compact TRAIL origin index %d", from)
	}
	*meta = propagationMetadata{
		Version:                   1,
		Domain:                    Domain,
		ChainID:                   s.chainID,
		Epoch:                     binary.BigEndian.Uint64(raw[1:9]),
		CreatedUnixMillis:         int64(binary.BigEndian.Uint64(raw[9:17])),
		TxHash:                    hash.Hex(),
		OriginRelayAddress:        fromAddress,
		OriginRelayValidatorIndex: from,
		OriginRelayPubkey:         wireHex(s.relayPubkeys[from]),
		OriginSignature:           wireHex(raw[18 : compactHeader-2]),
		Paths:                     make([]pathEdge, 0, hops),
		Status:                    wirePathStatus(hops, pending),
	}
	payload := raw[compactHeader:]
	prefix := chainValue(hash, meta.ChainID, meta.Epoch, []string{fromAddress}, 0)
	for i := 0; i < hops; i++ {
		to := uint64(payload[0])
		toAddress := s.compactRelayAddress(to)
		if toAddress == "" {
			return fmt.Errorf("unknown compact TRAIL hop index %d", to)
		}
		edge := pathEdge{
			From:            from,
			To:              to,
			FromAddress:     fromAddress,
			ToAddress:       toAddress,
			Prefix:          wireHex(prefix),
			SenderSignature: wireHex(payload[1 : 1+compactSignature]),
		}
		payload = payload[1+compactSignature:]
		if !pending || i != hops-1 {
			edge.ReceiverSignature = wireHex(payload[:compactSignature])
			payload = payload[compactSignature:]
		}
		meta.Paths = append(meta.Paths, edge)
		from, fromAddress = to, toAddress
		prefix = advancePathPrefix(prefix, toAddress)
	}
	return nil
}

func (s *Store) compactRelayAddress(index uint64) string {
	address := s.validatorAddresses[index]
	reverse, ok := s.addressValidators[address]
	key := s.relayPubkeys[index]
	if address == "" || !ok || reverse != index || len(key) != blst.BLST_P2_COMPRESS_BYTES ||
		!bytes.Equal(key, s.relayPubkeysByAddress[address]) {
		return ""
	}
	return address
}

func compactWireSize(hops int, pending bool) int {
	size := compactHeader + hops*compactEdge
	if pending {
		size -= compactSignature
	}
	return size
}

func appendWireSignature(out TxMetadata, encoded string) (TxMetadata, bool) {
	signature, err := hexBytes(encoded)
	if err != nil || len(signature) != compactSignature {
		return nil, false
	}
	return append(out, signature...), true
}

func wirePathStatus(hops int, pending bool) string {
	if pending {
		return "pending_edge"
	}
	if hops == 0 {
		return "origin"
	}
	return "edge_received"
}

func wireHex(raw []byte) string {
	return "0x" + hex.EncodeToString(raw)
}
