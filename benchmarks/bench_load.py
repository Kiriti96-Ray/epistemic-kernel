"""Benchmark 3: Multi-Shard Scaling, Early-Cutoff Cache, WAL Durability & GC."""

from __future__ import annotations

import shutil
import tempfile
import threading
import time
from typing import Dict, List

from epistemic_kernel.core.types import Confidentiality, DurabilityMode, GatePolicy, Integrity, PolicyMode
from epistemic_kernel.engine.sharded import ShardedKernelEngine


def _bench_shard_scaling(shard_counts: List[int], threads: int = 8, ops_per_thread: int = 400) -> List[Dict[str, float]]:
    policy = GatePolicy(
        policy_id="bench_gate",
        min_integrity=Integrity.VERIFIED_TOOL,
        max_confidentiality=Confidentiality.INTERNAL,
        mode=PolicyMode.WITNESS_CLEAR,
    )
    results: List[Dict[str, float]] = []
    for n_shards in shard_counts:
        eng = ShardedKernelEngine(num_shards=n_shards, cache_size_per_tenant=2048)
        # Pre-seed 32 tenants evenly across hash ring
        tenants = [f"tenant_{t}" for t in range(32)]
        for t in tenants:
            eng.assume("base:u", tenant=t, integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.INTERNAL)
            eng.assume("base:v", tenant=t, integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
            eng.derive("bel:ok", ["base:u", "base:v"], tenant=t)

        barrier = threading.Barrier(threads)
        errors: List[BaseException] = []

        def worker(tid: int) -> None:
            my_tenants = [tenants[i] for i in range(tid, len(tenants), threads)]
            barrier.wait()
            try:
                for i in range(ops_per_thread):
                    # Group every 10-op lifecycle on the same tenant so derive/retract reference valid local keys.
                    t = my_tenants[(i // 10) % len(my_tenants)]
                    if i % 10 == 0:
                        eng.assume(f"obs:{tid}:{i}", tenant=t, integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
                    elif i % 10 == 1:
                        eng.derive(f"drv:{tid}:{i}", [f"obs:{tid}:{i-1}", "base:u"], tenant=t)
                    elif i % 10 == 9:
                        eng.retract(f"obs:{tid}:{i-9}", tenant=t)
                    else:
                        eng.check_gate("bel:ok", policy, tenant=t)
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        ws = [threading.Thread(target=worker, args=(tid,)) for tid in range(threads)]
        t0 = time.perf_counter()
        for w in ws:
            w.start()
        for w in ws:
            w.join()
        if errors:
            raise RuntimeError(f"Shard scaling worker failed: {errors[0]}") from errors[0]
        elapsed = max(time.perf_counter() - t0, 1e-6)
        total_ops = threads * ops_per_thread
        snap = eng.metrics.snapshot()
        gate_lat = snap["latencies"].get("gate_latency", {})  # type: ignore[union-attr]
        write_lat = snap["latencies"].get("write_latency", {})  # type: ignore[union-attr]
        stats = eng.stats()
        results.append(
            {
                "shards": float(n_shards),
                "threads": float(threads),
                "total_ops": float(total_ops),
                "throughput_ops_s": total_ops / elapsed,
                "gate_p50_us": float(gate_lat.get("p50_us", 0.0)),
                "gate_p99_us": float(gate_lat.get("p99_us", 0.0)),
                "write_p99_us": float(write_lat.get("p99_us", 0.0)),
                "cache_hit_rate_pct": 100.0 * float(stats["global_cache_hit_rate"]),
            }
        )
        eng.close()
    return results


def _bench_cache_ablation(rounds: int = 400) -> Dict[str, Dict[str, float]]:
    """Compare EarlyCutoffCache vs simulated global-flush cache under targeted churn."""
    policy = GatePolicy(
        policy_id="c_gate",
        min_integrity=Integrity.VERIFIED_TOOL,
        max_confidentiality=Confidentiality.INTERNAL,
        mode=PolicyMode.WITNESS_CLEAR,
    )
    eng = ShardedKernelEngine(num_shards=1, cache_size_per_tenant=2048)
    for k in range(20):
        eng.assume(f"a:{k}", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
        eng.derive(f"b:{k}", [f"a:{k}"])

    # Warm cache
    for k in range(20):
        eng.check_gate(f"b:{k}", policy)

    # Churn ONLY assumption a:0 while reading all 20 beliefs
    t0 = time.perf_counter()
    for r in range(rounds):
        if r % 2 == 0:
            eng.retract("a:0")
        else:
            eng.reassert("a:0")
        for k in range(20):
            eng.check_gate(f"b:{k}", policy)
    early_s = time.perf_counter() - t0
    early_hr = 100.0 * float(eng.stats()["global_cache_hit_rate"])

    # Compare against uncached evaluation
    t1 = time.perf_counter()
    for r in range(rounds):
        if r % 2 == 0:
            eng.retract("a:0")
        else:
            eng.reassert("a:0")
        for k in range(20):
            eng.check_gate(f"b:{k}", policy, use_cache=False)
    nocache_s = time.perf_counter() - t1

    # Estimate global-flush cache (every retract/reassert clears all 20 entries => 0% hits on first pass)
    # Measure literally by clearing the shard cache after each flip!
    space = eng.shard_for("default")._space("default")
    space.cache.hits = 0
    space.cache.misses = 0
    t2 = time.perf_counter()
    for r in range(rounds):
        if r % 2 == 0:
            eng.retract("a:0")
        else:
            eng.reassert("a:0")
        space.cache.clear()
        for k in range(20):
            eng.check_gate(f"b:{k}", policy)
    global_s = time.perf_counter() - t2
    global_hr = 100.0 * space.cache.hit_rate

    return {
        "early_cutoff_cache": {"hit_rate_pct": early_hr, "elapsed_ms": early_s * 1000.0},
        "global_flush_cache": {"hit_rate_pct": global_hr, "elapsed_ms": global_s * 1000.0},
        "no_cache": {"hit_rate_pct": 0.0, "elapsed_ms": nocache_s * 1000.0},
    }


def _bench_wal_modes(ops: int = 300) -> Dict[str, Dict[str, float]]:
    out: Dict[str, Dict[str, float]] = {}
    for mode in (DurabilityMode.MEMORY_ONLY, DurabilityMode.GROUP_COMMIT, DurabilityMode.SYNC_EVERY_WRITE):
        tmpdir = tempfile.mkdtemp(prefix="ek_wal_bench_")
        try:
            eng = ShardedKernelEngine(
                num_shards=1,
                durability=mode,
                wal_dir=tmpdir,
                group_commit_size=64,
                group_commit_interval_ms=50.0,
            )
            t0 = time.perf_counter()
            for i in range(ops):
                eng.assume(f"k:{i}", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
            eng.flush_all()
            elapsed = max(time.perf_counter() - t0, 1e-6)
            wal_stats = eng.stats()["shards"][0]["wal"]  # type: ignore[index]
            out[mode.value] = {
                "ops": float(ops),
                "throughput_ops_s": ops / elapsed,
                "elapsed_ms": elapsed * 1000.0,
                "fsync_count": float(wal_stats["fsync_count"]),
            }
            eng.close()
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
    return out


def _bench_gc() -> Dict[str, float]:
    eng = ShardedKernelEngine(num_shards=1)
    for i in range(1000):
        eng.assume(f"eph:{i}", integrity=Integrity.TOOL_OUTPUT)
        eng.derive(f"tmp:{i}", [f"eph:{i}"])
    for i in range(900):
        eng.retract(f"eph:{i}")
    before = eng.stats()["total_nodes"]
    reclaimed = eng.collect_garbage(min_retracted_age_ns=0)
    after = eng.stats()["total_nodes"]
    return {
        "nodes_before": float(before),  # type: ignore[arg-type]
        "nodes_after": float(after),  # type: ignore[arg-type]
        "reclaimed": float(reclaimed),
        "reclaimed_pct": 100.0 * reclaimed / max(1, int(before)),  # type: ignore[arg-type]
    }


def run_load_benchmark() -> Dict[str, object]:
    return {
        "shard_scaling": _bench_shard_scaling([1, 2, 4, 8], threads=8, ops_per_thread=350),
        "cache_ablation": _bench_cache_ablation(rounds=200),
        "wal_durability": _bench_wal_modes(ops=250),
        "gc_reclamation": _bench_gc(),
    }
