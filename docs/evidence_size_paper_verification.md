# 单路径传播证据大小

论文的跳数对比统计每件证据的核心字段，包括签名、身份、公钥、路径证明和 TxTail 的奖励份额。交易和区块上下文、通用长度前缀及 Protobuf 标签另计。比较对象是各方案在下表所列阶段的一件证据。

| 方案 | 证据阶段 | 4 跳核心字节数 | 计算口径 |
|---|---|---:|---|
| TRAIL | 区块路径证书 | 52 | 一份 48 B BLS 聚合签名和每跳一个 1 B 非提议者索引。共享表按区块单列。 |
| Ersoy | 传播记录 | 195 | 一份 64 B 客户端签名、32 B 路径标识和三个 33 B 中间中继公钥。公钥和签名采用压缩 SEC1 和紧凑 ECDSA 假设。 |
| Plutus | 传播记录 | 384 | 每跳 32 B 公钥和 64 B 签名。 |
| NKN | 回溯组装的完整 SigChain | 1,024 | 身份和公钥 320 B、Ed25519 签名 320 B、VRF 输出和证明 384 B。 |
| TxTail | 传播记录 | 128 | 初始证据为 96 B。每跳追加 7 B 公钥描述符和 1 B 奖励份额。 |

- **Ersoy** 的 Combined Propagation Algorithm 预先识别 Leader，再沿路由传送客户端签名和中继公钥。包含独立路径标识时采用上表口径。区块存储模型根据 Leader 凭证和有序公钥重构标识。 [Ersoy 等，§VI 和 Algorithm 2](https://arxiv.org/pdf/1712.07564#page=9)
- **Plutus** 按论文 §5.5 与 Fig. 5-8 的每跳 96 B 计算，10 跳按同一公式外推。论文图中的 200 B 原始消息属于交易基线。区块存储图另外设定完整留存。 [Hemo，MIT 论文](https://hdl.handle.net/1721.1/119766)
- **NKN** 使用高度 ≥ 1,200,000 的 SIGNATURE 模式和启用 mining 的三个中继。四跳完整 Protobuf 记录在 1,024 B 核心字段之外还有 42 B 元数据及 62 B 标签和长度。 [固定版本 schema](https://github.com/nknorg/nkn/blob/6ff0fd160d2da341c5c329bea3e971f1c36c1ac5/pb/sigchain.proto) · [签名模式](https://github.com/nknorg/nkn/blob/6ff0fd160d2da341c5c329bea3e971f1c36c1ac5/config/config.go#L163)
- **TxTail** 的 96 B 初始值取自原论文 Fig. 8 的零跳坐标。发起者 BLS 公钥随交易携带。原图到 6 跳，8 和 10 跳按 8 B/跳外推。Fig. 9 另计每块一次抽样公开及区块相关字段。 [Dai 等，§V、§VIII-A 和 Figs. 8–9](https://ieeexplore.ieee.org/document/11442688/)

[区块存储口径](onchain_path_storage.md) · [字段与测量模型](../src/bin/evidence_size_compare/model.rs)

## 复现

```bash
out=$(mktemp -d /tmp/trail-evidence.XXXXXX)
cargo test --locked --bin evidence_size_compare --test evidence_size_compare
cargo run --locked --bin evidence_size_compare -- --output-dir "$out/data"
python3 experiments/plot_evidence_size_paper_verified.py --figure a \
  --input-dir "$out/data" --output-dir "$out/figures"
```
