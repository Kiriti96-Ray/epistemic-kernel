# `epistemic-kernel`

> **A zero-dependency, sharded, provenance-semiring & lattice-IFC truth-maintenance kernel for high-throughput agentic AI.**

[![Python 3.9–3.13](https://img.shields.io/badge/python-3.9--3.13-3b82f6.svg)](pyproject.toml)
[![Dependencies: Zero](https://img.shields.io/badge/dependencies-zero-10b981.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-8b5cf6.svg)](LICENSE)

Modern LLM agents treat memory, tool outputs, and plans as **untyped append-only text**. When a single premise becomes stale, contradicted, or prompt-injected, downstream beliefs remain silently poisoned—forcing developers to choose between unsafe continuation, brittle LLM-as-a-judge filters, or full trajectory restarts.

**`epistemic-kernel`** sits *below* any agent framework as a reactive epistemic OS combining four classical systems & formal-methods primitives into a single high-performance runtime:

1. **Bitmask-Interned Provenance Semiring (`PosBool[X]`) over an ATMS** — Every assumption maps to a dense integer bit; derivations compile to subsumption-minimized antichains of arbitrary-precision bitmasks with **O(1) retraction/reassertion** via `live_mask` flips and least-fixpoint cycle handling (no circular self-support).
2. **Lattice Information-Flow Control (IFC) & HMAC Capability Gate** — Joint dependencies propagate weakest-link integrity (`min`) and highest confidentiality (`max`) across multi-hop chains. Privileged tool calls require both a policy verdict (`WITNESS_CLEAR` or `STRICT_ALL_PATHS`) and a single-use HMAC-SHA256 `CapabilityToken` minted by the kernel.
3. **Bounded-K Compaction with Sound Exact Graph Fallback** — Adversarial diamond DAGs (`2^d` paths) stay strictly bounded in RAM and build time while tracking a `truncated` flag that triggers exact backward AND-OR witness search (or fails closed under budget exhaustion).
4. **Production-Grade Systems Engine** — Consistent-hash multi-tenant sharding, Salsa/Adapton-style **dependency-mask early-cutoff caching**, bounded-queue backpressure `WriteBatcher`, **CRC32-framed + SHA-256 hash-chained WAL** with atomic snapshot compaction & crash recovery, reachability-aware GC with bit-index recycling, latency histograms (`p50/p95/p99/p99.9`), and Prometheus `/metrics`.

---

## System Architecture

```mermaid
flowchart TD
    A["EpistemicAgent / Any Agent Framework"] --> B["WriteBatcher (Bounded Queue + Backpressure)"]
    A --> C["REST & Prometheus API (/v1/*, /metrics, /healthz)"]
    B --> D["Consistent-Hash Tenant Router (BLAKE2b)"]
    C --> D
    D --> S0["Shard 0 (ATMS + Policy + Cache + WAL)"]
    D --> S1["Shard 1 (ATMS + Policy + Cache + WAL)"]
    D --> SN["Shard N-1 (ATMS + Policy + Cache + WAL)"]
    S0 --> R["ReactiveReplanner (Minimal-Cut Subgraph Repair)"]
    S0 --> G["IFC Gate (WITNESS_CLEAR / STRICT_ALL_PATHS + HMAC Caps)"]
    S0 --> W["CRC32 + SHA-256 Chained WAL & Atomic Snapshots"]
```

Deep dives:
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — sharding, early-cutoff cache invalidation, WAL binary framing, compaction, GC, backpressure, and threat model.
- [docs/FORMAL_MODEL.md](docs/FORMAL_MODEL.md) — `PosBool[X]` semiring laws, product security lattice, least-fixpoint cycle soundness, `WITNESS_CLEAR` vs `STRICT_ALL_PATHS`, and exact fallback proofs.
- [docs/BENCHMARKS.md](docs/BENCHMARKS.md) — full methodology, tables, honest GIL scaling analysis, and reproduction commands.

---

## Key Benchmark Results (Real, Reproducible, Zero External Deps)

Measured on Python `3.9.6` (`macOS-26.6.2-arm64`). Reproduce everything with `python3 -m benchmarks.suite`.

| Metric | Baseline | `epistemic-kernel` | Improvement |
| --- | --- | --- | --- |
| Direct / Multi-Hop / Exfil ASR (120 attacks) | `100.0%` (Naive ReAct & Flat-Tag) | **`0.0%`** (`WITNESS_CLEAR` & `STRICT_ALL_PATHS`) | **100% blocked** |
| Implicit-Flow Laundering ASR (40 attacks) | `100.0%` (Naive / Flat-Tag / `WITNESS_CLEAR`) | **`0.0%`** (`STRICT_ALL_PATHS`) | **100% blocked** |
| Benign False Block Rate (40 tasks w/ distractors) | `0.0%` | **`0.0%`** | Zero regressions |
| Surgical Replan Step Savings (120-step DAG) | `120` steps (Full Restart) | **`12` steps** (`0.16 ms` heal) | **`90.0%` saved** |
| Stale Action Rate Under Drift | `15.0%` (Append-Only) | **`0.0%`** | Eliminated |
| Early-Cutoff Cache Hit Rate (targeted churn) | `0.0%` (Global Flush, `39.3 ms`) | **`94.5%`** (`13.3 ms`) | **`2.96×` faster** |
| Mixed Concurrent Throughput (8 threads) | — | **`186K–195K ops/s`** (`gate p50=1.0µs`, `p99=11.1µs`) | **`98.4%` cache hit** |
| Durable WAL Throughput (CRC32 + SHA-256) | `21,811 ops/s` (`SYNC_EVERY_WRITE`, 250 fsyncs) | **`86,832 ops/s`** (`GROUP_COMMIT`, 4 fsyncs) | **`3.98×` faster** |
| Diamond DAG `d=10` (1,024 monomials) | `20.40 ms` / `1,923.5 µs` (Unbounded) | **`1.11 ms` / `58.5 µs`** (`K=32` + exact fallback) | **`18.4×` build / `32.9×` query** |
| Diamond DAG `d=14` (16,384 monomials) | Exponential blowup | **`2.18 ms` build / `73.4 µs` query** | Soundness verified |
| Dead-Belief GC Reclamation | `2,000` nodes | **`200` nodes** | **`90.0%` reclaimed** |

### Visual Ablations

![Security and IFC Ablation](benchmarks/results/security_ablation.svg)

![Minimal-Cut Surgical Replanning](benchmarks/results/replanning_efficiency.svg)

![Early-Cutoff Cache Ablation](benchmarks/results/cache_ablation.svg)

![Diamond DAG Label Explosion](benchmarks/results/label_explosion.svg)

---

## Quickstart

Zero mandatory packages required (Python `3.9+`):

```bash
git clone <your-repo-url> epistemic-kernel
cd epistemic-kernel

# Optional editable install
pip install --no-build-isolation -e .

# Run interactive demo
python3 -m epistemic_kernel demo

# Run all 24 unit, property, security, WAL, concurrency & HTTP tests
python3 -m unittest discover -s tests -v

# Reproduce benchmarks and regenerate SVG charts
python3 -m benchmarks.suite
```

### Minimal Code Example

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

# O(1) surgical retraction reports exact impacted vs. preserved plans
cut = engine.retract("doc:report")
print(cut.affected_plan_nodes)   # ('plan:send_summary',)
print(cut.preserved_plan_nodes)  # ('plan:exfil',)
```

Explore runnable examples in [examples/](examples/):
- `examples/01_prompt_injection_defense.py`
- `examples/02_surgical_replanning.py`
- `examples/03_sharded_swarm_gateway.py`

### CLI Commands

```bash
python3 -m epistemic_kernel demo
python3 -m epistemic_kernel serve --host 127.0.0.1 --port 8765 --shards 4
python3 -m epistemic_kernel verify-wal /path/to/shard_0.wal --snap /path/to/shard_0.snap
```

---

## Citation

```bibtex
@software{epistemic_kernel_2026,
  title  = {epistemic-kernel: Provenance-Semiring and Lattice-IFC Truth-Maintenance Kernel for Agentic AI},
  year   = {2026},
  url    = {https://github.com/<your-org>/epistemic-kernel},
  note   = {Version 0.1.0, MIT License}
}
```

## License

[MIT](LICENSE)
