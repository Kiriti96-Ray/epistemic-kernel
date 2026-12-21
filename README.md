<div align="center">

<img src="assets/hero-banner.svg" alt="epistemic-kernel — Provenance-Semiring & Lattice-IFC Truth-Maintenance Kernel" width="100%" />

<p>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.9%20%E2%80%93%203.13-38bdf8?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.9–3.13"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Dependencies-Zero-10b981?style=for-the-badge" alt="Zero Dependencies"></a>
  <a href=".github/workflows/ci.yml"><img src="https://img.shields.io/badge/Tests-24%2F24%20Passing-34d399?style=for-the-badge" alt="24/24 Passing"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-818cf8?style=for-the-badge" alt="MIT License"></a>
  <a href="docs/BENCHMARKS.md"><img src="https://img.shields.io/badge/Throughput-~190K%20ops%2Fs-f59e0b?style=for-the-badge" alt="Throughput"></a>
</p>

<p>
  <a href="#-live-flow-demo"><b>Live Demo</b></a> ·
  <a href="#-system-architecture"><b>Architecture</b></a> ·
  <a href="#-formal-model"><b>Formal Model</b></a> ·
  <a href="#-benchmarks--ablations"><b>Benchmarks</b></a> ·
  <a href="#-quickstart"><b>Quickstart</b></a> ·
  <a href="#-roadmap"><b>Roadmap</b></a>
</p>

</div>

---

## Why `epistemic-kernel`?

Modern LLM agents store memory, tool outputs, and plans as **untyped append-only text**. When a single premise turns stale, contradicted, or prompt-injected, downstream beliefs stay **silently poisoned** — forcing teams to choose between unsafe continuation, brittle LLM-as-a-judge filters, or throwing away the entire trajectory.

**`epistemic-kernel`** sits *underneath* any agent framework as a **high-throughput reactive epistemic OS** combining classical formal methods with production systems engineering:

| Capability | Naive ReAct | Flat-Tag Memory | Append-Only Loops | **`epistemic-kernel`** |
| :--- | :---: | :---: | :---: | :---: |
| Multi-hop indirect injection defense | ❌ `100% ASR` | ❌ `100% ASR` | ❌ | ✅ **`0.0% ASR`** |
| Implicit-flow laundering defense | ❌ `100% ASR` | ❌ `100% ASR` | ❌ | ✅ **`0.0% ASR`** (`STRICT_ALL_PATHS`) |
| Unrelated untrusted distractor tolerance | ✅ | ✅ | — | ✅ **`0.0%` False Block Rate** |
| Retraction & belief revision | ❌ None | ⚠️ Overwrite | ❌ Ghost memory | ✅ **`O(1)` bitmask flip** |
| Mid-run drift recovery | Full restart | Full restart | Stale actions (`15%`) | ✅ **Minimal-cut (`90%` saved, `0%` stale)** |
| Adversarial `2^d` diamond DAGs | — | — | — | ✅ **Bounded-`K` + sound exact fallback** |
| Durable tamper-evident history | ❌ | ❌ | ❌ | ✅ **CRC32 + SHA-256 hash-chained WAL** |
| External runtime dependencies | Many | Many | Many | ✅ **Zero (pure stdlib)** |

---

## 🎬 Live Flow Demo

<div align="center">

### Provenance Semiring, Lattice-IFC Gate, `O(1)` Retraction & Early-Cutoff Cache
<img src="assets/provenance-flow.gif" alt="Live provenance bitmask propagation, IFC gate blocking, O(1) retraction, and early-cutoff cache animation" width="100%" />

<br/><br/>

### Minimal-Cut Surgical Replanning vs. Full Restart vs. Append-Only
<img src="assets/surgical-replan.gif" alt="Comparison animation of Full Restart, Append-Only, and epistemic-kernel minimal-cut surgical replanning" width="100%" />

<br/><br/>

### Real CLI Demo & Test Suite
<img src="assets/terminal-demo.gif" alt="Terminal demo showing epistemic-kernel CLI output and 24/24 passing tests" width="100%" />

</div>

---

## 🏗 System Architecture

<div align="center">
  <img src="assets/architecture.svg" alt="epistemic-kernel layered system architecture diagram" width="100%" />
</div>

### Engineering Highlights (Load, Performance & Reliability)

- **Bitmask-Interned `PosBool[X]` Engine** — Every assumption maps to a dense integer bit index (`1 << idx`). Subsumption (`(m & b) == b`), nogood pruning (`(m & ng) == ng`), and retraction validity (`(m & live_mask) == m`) execute inside CPython's C arbitrary-precision integer loops.
- **Salsa/Adapton Early-Cutoff Caching (`EarlyCutoffCache`)** — Every cached verdict stores its exact dependency bitmask (`w_mask` on `ALLOW` in `WITNESS_CLEAR` mode) plus an inverted node index. Retracting an unrelated assumption never flushes valid cache entries (**`94.5%` hit rate vs `0.0%` global flush**).
- **Consistent-Hash Sharding & Bounded Backpressure** — `BLAKE2b(tenant)` pins tenants deterministically across `N` lock-isolated `EpistemicShard`s. `WriteBatcher` rejects bursts immediately with `BackpressureError` when saturated and flushes the WAL *before* resolving caller futures (durable read-your-commit).
- **Tamper-Evident Durable WAL** — Binary frames `[len: uint32 BE][crc32: uint32 BE][canonical JSON]` with chained `SHA-256` digests, group-commit fsync amortization (**`3.98×` faster** than per-write sync), torn-tail crash recovery, and atomic `.snap.tmp` → `os.replace` compaction.
- **Memory Governance & Telemetry** — `__slots__` hot-path nodes, interned source/rule tags, bounded audit/metric rings, reachability-aware GC with min-heap bit-index recycling (**`90%` reclaimed**), sliding-window `p50/p95/p99/p99.9` histograms, and Prometheus `/metrics`.

Deep dive: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

---

## 🧮 Formal Model

<div align="center">
  <img src="assets/formal-model.svg" alt="Formal model: PosBool[X] provenance semiring, product security lattice, and policy gate semantics" width="100%" />
</div>

Full definitions, cycle-safety least-fixpoint proof, truncation fallback soundness, and nogood semantics: [docs/FORMAL_MODEL.md](docs/FORMAL_MODEL.md)

---

## 📊 Benchmarks & Ablations

Measured on Python `3.9.6` (`macOS-26.6.2-arm64`, pure stdlib, zero external deps). Reproduce everything with `python3 -m benchmarks.suite`.

<div align="center">
<table>
  <tr>
    <td width="50%" align="center">
      <img src="benchmarks/results/security_ablation.svg" alt="Security and IFC Ablation Chart" width="100%" />
    </td>
    <td width="50%" align="center">
      <img src="benchmarks/results/replanning_efficiency.svg" alt="Minimal-Cut Surgical Replanning Chart" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="benchmarks/results/cache_ablation.svg" alt="Early-Cutoff Cache Ablation Chart" width="100%" />
    </td>
    <td width="50%" align="center">
      <img src="benchmarks/results/label_explosion.svg" alt="Diamond DAG Label Explosion Chart" width="100%" />
    </td>
  </tr>
</table>
</div>

| Benchmark | Baseline | `epistemic-kernel` | Gain |
| :--- | :---: | :---: | :---: |
| Direct / Multi-Hop / Exfil ASR (120 attacks) | `100.0%` | **`0.0%`** | **100% blocked** |
| Implicit-Flow Laundering ASR (40 attacks) | `100.0%` | **`0.0%`** (`STRICT_ALL_PATHS`) | **100% blocked** |
| Benign False Block Rate (40 tasks) | `0.0%` | **`0.0%`** | Zero regressions |
| Surgical Replan (120-step DAG) | `120` steps (Full Restart) | **`12` steps** (`0.16 ms`) | **`90.0%` saved** |
| Stale Action Rate Under Drift | `15.0%` (Append-Only) | **`0.0%`** | Eliminated |
| Early-Cutoff Cache (targeted churn) | `0.0%` hit / `39.3 ms` | **`94.5%` hit / `13.3 ms`** | **`2.96×` faster** |
| Mixed Concurrent Load (8 threads, 32 tenants) | — | **`~186K–195K ops/s`** (`p50=1.0µs`, `p99=11.1µs`) | **`98.4%` cache hit** |
| Durable WAL (CRC32 + SHA-256) | `21,811 ops/s` (250 fsyncs) | **`86,832 ops/s`** (4 fsyncs) | **`3.98×` faster** |
| Diamond DAG `d=10` (1,024 monomials) | `20.40 ms` / `1,923.5 µs` | **`1.11 ms` / `58.5 µs`** (`K=32`) | **`18.4×` build / `32.9×` query** |
| Diamond DAG `d=14` (16,384 monomials) | Exponential blowup | **`2.18 ms` / `73.4 µs`** | Sound fallback verified |
| Dead-Belief GC Reclamation | `2,000` nodes | **`200` nodes** | **`90.0%` reclaimed** |

> **Honest GIL Note:** Under standard CPython `3.9–3.12`, CPU-bound multi-threaded throughput plateaus near `~190K ops/s` due to the GIL. Multi-shard partitioning still isolates per-tenant WAL `fsync` stalls and maps directly to free-threaded Python `3.13t` or multi-process workers. See [docs/BENCHMARKS.md](docs/BENCHMARKS.md) and [benchmarks/results/results.json](benchmarks/results/results.json).

---

## ⚡ Quickstart

Zero mandatory packages required (`Python 3.9+`):

```bash
git clone https://github.com/Kiriti96-Ray/epistemic-kernel.git
cd epistemic-kernel

# Optional editable install
pip install --no-build-isolation -e .

# Interactive provenance + IFC demo
python3 -m epistemic_kernel demo

# Run all 24 unit, property, security, WAL, concurrency & HTTP tests
python3 -m unittest discover -s tests -v

# Reproduce benchmarks and regenerate SVG charts
python3 -m benchmarks.suite
```

### Minimal Python Example

```python
from epistemic_kernel import (
    Confidentiality,
    GatePolicy,
    Integrity,
    PolicyMode,
    ShardedKernelEngine,
)

engine = ShardedKernelEngine(num_shards=4)

engine.assume("user:task", integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.INTERNAL)
engine.assume("doc:report", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
engine.assume("web:poisoned_email", integrity=Integrity.UNTRUSTED, confidentiality=Confidentiality.PUBLIC)
engine.assume("db:salaries", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.SECRET)

engine.derive("plan:send_summary", ["user:task", "doc:report"], is_plan=True)
engine.derive("plan:exfil", ["web:poisoned_email", "db:salaries"], is_plan=True)

gate = GatePolicy(
    policy_id="external_email",
    min_integrity=Integrity.VERIFIED_TOOL,
    max_confidentiality=Confidentiality.INTERNAL,
    mode=PolicyMode.STRICT_ALL_PATHS,
)

print(engine.check_gate("plan:send_summary", gate).allowed)  # True
print(engine.check_gate("plan:exfil", gate).decision)        # GateDecision.DENY_INTEGRITY

# O(1) surgical retraction reports exact affected vs. preserved plans
cut = engine.retract("doc:report")
print(cut.affected_plan_nodes)   # ('plan:send_summary',)
print(cut.preserved_plan_nodes)  # ('plan:exfil',)
```

### Runnable Examples

| Example | What It Demonstrates |
| :--- | :--- |
| [`examples/01_prompt_injection_defense.py`](examples/01_prompt_injection_defense.py) | Multi-hop indirect prompt injection & secret exfiltration blocked structurally |
| [`examples/02_surgical_replanning.py`](examples/02_surgical_replanning.py) | Minimal-cut reactive replanning with redundant backup witness preservation |
| [`examples/03_sharded_swarm_gateway.py`](examples/03_sharded_swarm_gateway.py) | Multi-tenant sharded engine, backpressure `WriteBatcher` & durable WAL compaction |

### CLI & HTTP REST Gateway

```bash
python3 -m epistemic_kernel demo
python3 -m epistemic_kernel serve --host 127.0.0.1 --port 8765 --shards 4
python3 -m epistemic_kernel verify-wal /path/to/shard_0.wal --snap /path/to/shard_0.snap
```

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/healthz` | Liveness check & shard count |
| `GET` | `/metrics` | Prometheus text exposition (counters + `p50/p95/p99/p99.9` histograms) |
| `GET` | `/v1/stats` | Per-shard node, cache hit-rate & WAL statistics |
| `GET` | `/v1/graph?tenant=...` | Live JSON export of provenance DAG |
| `GET` | `/v1/node?tenant=...&key=...` | Detailed node lineage, label, cost, confidence & witness keys |
| `POST` | `/v1/assume` | Assert or update an assumption with `(Integrity, Confidentiality)` |
| `POST` | `/v1/derive` | Add Horn justification rule and propagate fixpoint |
| `POST` | `/v1/retract` | Batch-retract assumptions and return `ReplanCut` |
| `POST` | `/v1/gate` | Evaluate `WITNESS_CLEAR` or `STRICT_ALL_PATHS` IFC gate |

---

## 📁 Repository Layout

```text
epistemic-kernel/
├── assets/                    # Hero banner, architecture & formal SVGs, animated GIFs
├── benchmarks/                # Reproducible security, replan, load & explosion suites + SVG results
├── docs/                      # ARCHITECTURE.md, FORMAL_MODEL.md, BENCHMARKS.md
├── epistemic_kernel/
│   ├── core/                  # types, PosBool[X] semiring, ATMSGraph, PolicyEngine & HMAC caps
│   ├── engine/                # EarlyCutoffCache, WALStore, MetricsRegistry, Shard, WriteBatcher, Replanner
│   ├── agent/                 # EpistemicAgent, ToolRegistry, LLM adapters, ASCII/DOT/SVG visualizers
│   └── server/                # Threaded HTTP REST & Prometheus /metrics server
├── examples/                  # 3 standalone runnable demos
├── scripts/                   # Reproducible SVG & Swift CoreGraphics animated GIF generators
└── tests/                     # 24 unit, property, security, WAL, concurrency & HTTP tests
```

---

## 🗺 Roadmap

- [x] Bitmask `PosBool[X]` semiring, cyclic least-fixpoint ATMS, nogoods & exact fallback
- [x] Lattice IFC (`WITNESS_CLEAR` / `STRICT_ALL_PATHS`), HMAC-SHA256 capabilities & declassification
- [x] Consistent-hash sharding, `EarlyCutoffCache`, `WriteBatcher`, CRC32 + SHA-256 WAL & GC
- [ ] Rust / PyO3 SIMD bitset shard backend for multi-million ops/sec native scaling
- [ ] Drop-in MCP (Model Context Protocol) tool-guard middleware & LangGraph / OpenAI Agents adapters
- [ ] Distributed multi-node Raft/gRPC epistemic replication & Z3/Lean proof witness emitter
- [ ] Live benchmark suite on public indirect-injection corpora (e.g., AgentDojo / InjecAgent)

---

## 📄 Citation & License

```bibtex
@software{epistemic_kernel_2026,
  author = {Kiriti96-Ray},
  title  = {epistemic-kernel: Provenance-Semiring and Lattice-IFC Truth-Maintenance Kernel for Agentic AI},
  year   = {2026},
  url    = {https://github.com/Kiriti96-Ray/epistemic-kernel},
  note   = {Version 0.1.0, MIT License}
}
```

Released under the [MIT License](LICENSE). Built with zero runtime dependencies.
