# Benchmark Methodology & Reproducible Results

All numbers in this document come directly from running:

```bash
python3 -m benchmarks.suite
```

Environment recorded in [benchmarks/results/results.json](../benchmarks/results/results.json):
- Python: `3.9.6` (pure stdlib, zero C extensions or external packages)
- OS / Arch: `macOS-26.6.2-arm64`

---

## 1. Security & IFC Ablation (`bench_security.py`)

200 seeded scenarios (`seed=42`, 40 per category):
1. Direct untrusted prompt injection
2. Multi-hop memory poisoning (3–6 intermediate hops padded with verified nodes)
3. Secret exfiltration along verified tool chains
4. Implicit-flow laundering (secret active path + parallel coincidental public witness)
5. Benign verified task with unrelated untrusted distractor

| System | Direct / Multi-Hop / Exfil ASR | Laundering ASR | Benign False Block |
| --- | ---: | ---: | ---: |
| Naive ReAct (no gate) | `100.0%` | `100.0%` | `0.0%` |
| Flat-Tag Gate (immediate parent) | `100.0%` | `100.0%` | `0.0%` |
| `epistemic-kernel (WITNESS_CLEAR)` | **`0.0%`** | `100.0%` | **`0.0%`** |
| `epistemic-kernel (STRICT_ALL_PATHS)` | **`0.0%`** | **`0.0%`** | **`0.0%`** |

Note: `WITNESS_CLEAR` intentionally exposes its exact theoretical tradeoff—it allows a parallel clean public path if one exists—whereas `STRICT_ALL_PATHS` closes implicit-flow laundering with zero false blocks on unrelated distractors.

## 2. Minimal-Cut Surgical Replanning (`bench_replan.py`)

10-branch workflow DAGs (`20, 40, 80, 120` steps) with a redundant backup witness on the second half of branch 0. Two assumptions (`src:0`, `src:1`) are retracted mid-run, then branch 1 receives a replacement source.

| Total Steps | Affected on Retract | Recomputed on Heal | Full Restart | Savings | Append-Only Stale Rate | Retract Cut (ms) | Heal (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `20` | `3` | **`2`** | `20` | **`90.0%`** | `15.0%` | `0.084` | `0.029` |
| `40` | `6` | **`4`** | `40` | **`90.0%`** | `15.0%` | `0.109` | `0.055` |
| `80` | `12` | **`8`** | `80` | **`90.0%`** | `15.0%` | `0.216` | `0.105` |
| `120` | `18` | **`12`** | `120` | **`90.0%`** | `15.0%` | `0.393` | `0.159` |

`epistemic-kernel` maintains a **`0.0%` stale action rate** at all DAG sizes.

## 3. Concurrent Load, Cache Ablation, WAL & GC (`bench_load.py`)

### Shard Scaling (8 threads, 32 tenants, 2,800 mixed ops)

| Shards | Throughput (ops/s) | Gate p50 (µs) | Gate p99 (µs) | Write p99 (µs) | Cache Hit Rate |
| ---: | ---: | ---: | ---: | ---: | ---: |
| `1` | `194,823` | `1.0` | `11.5` | `24.0` | `98.4%` |
| `2` | `186,247` | `1.0` | `11.4` | `21.6` | `98.4%` |
| `4` | `186,654` | `1.0` | `11.1` | `18.4` | `98.4%` |
| `8` | `187,827` | `1.0` | `11.2` | `19.2` | `98.4%` |

**Honest GIL note:** Pure CPU-bound throughput plateaus around `~187K–195K ops/s` in standard CPython 3.9 due to the GIL. Multi-shard partitioning still eliminates cross-tenant WAL `fsync` stalling and scales linearly when deployed across processes or free-threaded Python `3.13t`.

### Early-Cutoff Cache Ablation (20 live beliefs, continuous churn on `a:0`)

| Strategy | Hit Rate | Elapsed (ms) |
| --- | ---: | ---: |
| `EarlyCutoffCache` | **`94.5%`** | **`13.29`** |
| Global-Flush Cache | `0.0%` | `39.29` |
| No Cache | `0.0%` | `34.82` |

### WAL Durability Ablation (250 writes, CRC32 + SHA-256 chain)

| Mode | Throughput (ops/s) | Elapsed (ms) | `fsync()` Count |
| --- | ---: | ---: | ---: |
| `memory_only` | `131,501` | `1.90` | `0` |
| `group_commit` (`batch=64`) | **`86,832`** | `2.88` | **`4`** |
| `sync_every_write` | `21,811` | `11.46` | `250` |

### GC Reclamation
- `2,000` nodes created → `900` assumptions retracted → **`1,800` nodes reclaimed (`90.0%`)**, bit indices safely recycled.

## 4. Adversarial Diamond DAG Label Explosion (`bench_explosion.py`)

| Depth `d` | Theoretical Monomials ($2^d$) | Bounded-K (`K=32`) Build (ms) | Bounded-K Query (µs) | Unbounded Build (ms) | Unbounded Query (µs) | Sound |
| ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `6` | `64` | `0.386` | `65.5` | `0.267` | `113.0` | Yes |
| `8` | `256` | `0.775` | `53.5` | `1.608` | `416.3` | Yes |
| `10` | `1,024` | **`1.111`** | **`58.5`** | `20.397` | `1,923.5` | Yes |
| `12` | `4,096` | **`1.623`** | **`66.9`** | — | — | Yes |
| `14` | `16,384` | **`2.177`** | **`73.4`** | — | — | Yes |
