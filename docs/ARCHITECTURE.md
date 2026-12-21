# System Architecture

`epistemic-kernel` is designed as a low-latency, tenant-isolated, durable runtime kernel sitting underneath autonomous agent loops or multi-agent swarms.

## Component Map

| Module | Responsibility |
| --- | --- |
| `epistemic_kernel/core/types.py` | Lattices (`Integrity`, `Confidentiality`), `PolicyMode`, `GatePolicy`, `GateVerdict`, `ReplanCut`, error hierarchy |
| `epistemic_kernel/core/semiring.py` | Bitmask `PosBool[X]` antichain ops, nogood pruning, bounded-K compaction, lattice/tropical/noisy-OR valuations |
| `epistemic_kernel/core/atms.py` | Interned dense-ID graph, semi-naive cyclic fixpoint propagator, structural contradictions, exact witness fallback, GC |
| `epistemic_kernel/core/policy.py` | `PolicyEngine`, HMAC-SHA256 `CapabilityToken`, single-use `DeclassificationToken`, bounded audit ring |
| `epistemic_kernel/engine/cache.py` | `EarlyCutoffCache` — Salsa/Adapton-style LRU cache keyed by exact dependency bitmasks & node inverted index |
| `epistemic_kernel/engine/wal.py` | Binary CRC32-framed, SHA-256 hash-chained WAL, group-commit batching, crash tail recovery, atomic snapshot compaction |
| `epistemic_kernel/engine/metrics.py` | Bounded sliding-window latency histograms (`p50/p95/p99/p99.9`), counters, Prometheus text export |
| `epistemic_kernel/engine/shard.py` | Lock-isolated `EpistemicShard` encapsulating tenant namespaces (`ATMSGraph` + `PolicyEngine` + `EarlyCutoffCache`) + WAL |
| `epistemic_kernel/engine/sharded.py` | BLAKE2b consistent-hash `ShardedKernelEngine` and bounded-backpressure `WriteBatcher` |
| `epistemic_kernel/engine/replanner.py` | `ReactiveReplanner` subscribing to minimal-cut reports for surgical plan repair |
| `epistemic_kernel/agent/*` | `EpistemicAgent`, `ToolRegistry`, `LLMProvider` adapters (Mock, OpenAI-compatible, Ollama), ASCII/DOT/SVG visualizers |
| `epistemic_kernel/server/http_api.py` | Stdlib `ThreadingHTTPServer` exposing `/healthz`, `/metrics`, `/v1/*` with Bearer auth & 1 MiB body cap |

## Key Design Decisions for Load, Performance & Efficiency

### 1. Arbitrary-Precision Integer Bitmasks (C-Speed Provenance)
Every assumption receives a dense integer index `bit_idx` and a `1 << bit_idx` bitmask. Subsumption checks (`(m & b) == b`), nogood filtering (`(m & ng) == ng`), and retraction validity (`(m & live_mask) == m`) execute directly inside CPython's C big-int loops without allocating sets or walking pointers.

### 2. Early-Cutoff Dependency-Mask Caching (`EarlyCutoffCache`)
Global-epoch caches suffer catastrophic stampedes under multi-agent write churn: retracting one ephemeral observation flushes every cached gate check. Each cache entry instead records:
- `dep_mask`: exact bitmask of assumptions the verdict relied on (in `WITNESS_CLEAR` mode, an `ALLOW` verdict only depends on its winning witness monomial!).
- `live_mask_check`: `live_mask & dep_mask` captured at evaluation time.
- `nogood_epoch`: invalidates cached verdicts immediately when global contradictions change.
- `node_key` inverted index: structural `derive()` calls invalidate *only* the head node and its forward downstream subgraph.

### 3. Sharding, Backpressure & Durable Group Commit
- **Consistent-Hash Sharding**: `BLAKE2b(tenant)` routes tenants deterministically to `N` shards, isolating locks and WAL streams.
- **Note on CPython GIL**: Under pure CPython 3.9–3.12, CPU-bound shard threads share the GIL and plateau near ~190K ops/s in-memory; however, sharding isolates WAL `fsync()` stalls across tenants and maps directly to free-threaded Python `3.13t` or multi-process workers.
- **Bounded-Queue `WriteBatcher`**: rejects bursts immediately with `BackpressureError` when saturated (no unbounded OOM), drains micro-batches, and flushes WAL *before* resolving caller futures (durable read-your-commit semantics).
- **CRC32 + SHA-256 WAL Framing**: `[len: uint32 BE][crc32: uint32 BE][canonical JSON]` with chained `prev`/`hash` digests. Torn tail writes are safely truncated on recovery; mid-file bit flips or tampering raise `IntegrityViolationError`. Atomic compaction writes `.snap.tmp`, `fsync`s, `os.replace`s, and truncates the WAL.

### 4. Memory Governance & Bit Recycling
Hot-path objects use `__slots__`, source/rule tags are string-interned, audit/metric buffers are bounded rings, and `collect_garbage()` removes unreachable dead nodes and retracted assumptions older than a retention horizon—clearing their bits from surviving labels/nogoods before pushing freed indices onto a min-heap free list.

### 5. Threat Model & Explicit Boundaries
- **Protected against**: direct/multi-hop untrusted prompt injection into privileged tool preconditions, secret exfiltration along verified tool chains, stale/ghost beliefs after retraction, forged/replayed/cross-tenant capability tokens, tampered WAL history, and implicit-flow laundering (in `STRICT_ALL_PATHS` mode).
- **Explicit non-goal / boundary**: the host application remains responsible for accurately labeling the initial `(Integrity, Confidentiality)` of external inputs entering `assume()` and preventing out-of-band LLM calls outside `ToolRegistry`.
