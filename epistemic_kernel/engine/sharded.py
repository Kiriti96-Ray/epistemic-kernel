"""Consistent-hash ShardedKernelEngine with bounded-backpressure WriteBatcher."""

from __future__ import annotations

import hashlib
import queue
import threading
import time
from concurrent.futures import Future
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from ..core.policy import CapabilityToken, DeclassificationToken
from ..core.types import (
    AuditRecord,
    BackpressureError,
    Confidentiality,
    DurabilityMode,
    GatePolicy,
    GateVerdict,
    Integrity,
    ReplanCut,
)
from .metrics import MetricsRegistry
from .shard import EpistemicShard, ReplanListener


class ShardedKernelEngine:
    """High-throughput, multi-tenant epistemic kernel partitioned across N shards.

    Each tenant is deterministically routed via BLAKE2b hash to an independent
    EpistemicShard with its own lock, ATMS graph, EarlyCutoffCache, PolicyEngine,
    and CRC32/SHA-256 WAL stream — eliminating cross-tenant lock contention.
    """

    def __init__(
        self,
        num_shards: int = 4,
        *,
        max_monomials: int = 64,
        cache_size_per_tenant: int = 4096,
        durability: DurabilityMode = DurabilityMode.MEMORY_ONLY,
        wal_dir: Optional[str] = None,
        group_commit_size: int = 64,
        group_commit_interval_ms: float = 5.0,
        signing_key: Optional[bytes] = None,
    ) -> None:
        if num_shards < 1:
            raise ValueError("num_shards must be >= 1")
        self.num_shards = num_shards
        self.metrics = MetricsRegistry()
        self._shards: List[EpistemicShard] = [
            EpistemicShard(
                shard_id=i,
                max_monomials=max_monomials,
                cache_size=cache_size_per_tenant,
                durability=durability,
                wal_dir=wal_dir,
                group_commit_size=group_commit_size,
                group_commit_interval_ms=group_commit_interval_ms,
                metrics=self.metrics,
                signing_key=signing_key,
            )
            for i in range(num_shards)
        ]

    def shard_for(self, tenant: str) -> EpistemicShard:
        if self.num_shards == 1:
            return self._shards[0]
        digest = hashlib.blake2b(tenant.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest, "big") % self.num_shards
        return self._shards[idx]

    def subscribe(self, tenant: str, listener: ReplanListener) -> None:
        self.shard_for(tenant).subscribe(tenant, listener)

    def premise(
        self,
        key: str,
        *,
        tenant: str = "default",
        source: str = "kernel",
        metadata: Optional[Dict[str, object]] = None,
    ) -> None:
        self.shard_for(tenant).premise(tenant, key, source=source, metadata=metadata)

    def assume(
        self,
        key: str,
        *,
        tenant: str = "default",
        integrity: Integrity = Integrity.TOOL_OUTPUT,
        confidentiality: Confidentiality = Confidentiality.PUBLIC,
        confidence: float = 1.0,
        cost: float = 1.0,
        source: str = "",
        metadata: Optional[Dict[str, object]] = None,
        active: bool = True,
    ) -> int:
        return self.shard_for(tenant).assume(
            tenant,
            key,
            integrity=integrity,
            confidentiality=confidentiality,
            confidence=confidence,
            cost=cost,
            source=source,
            metadata=metadata,
            active=active,
        )

    def derive(
        self,
        head_key: str,
        antecedent_keys: Sequence[str],
        *,
        tenant: str = "default",
        rule_name: str = "",
        is_plan: bool = False,
        metadata: Optional[Dict[str, object]] = None,
    ) -> Tuple[int, ...]:
        return self.shard_for(tenant).derive(
            tenant,
            head_key,
            antecedent_keys,
            rule_name=rule_name,
            is_plan=is_plan,
            metadata=metadata,
        )

    def retract(self, key: str, *, tenant: str = "default") -> ReplanCut:
        return self.shard_for(tenant).retract_many(tenant, [key])

    def retract_many(self, keys: Sequence[str], *, tenant: str = "default") -> ReplanCut:
        return self.shard_for(tenant).retract_many(tenant, keys)

    def reassert(self, key: str, *, tenant: str = "default") -> ReplanCut:
        return self.shard_for(tenant).reassert(tenant, key)

    def add_contradiction(self, node_keys: Sequence[str], *, tenant: str = "default") -> ReplanCut:
        return self.shard_for(tenant).add_contradiction(tenant, node_keys)

    def is_in(self, key: str, *, tenant: str = "default") -> bool:
        return self.shard_for(tenant).is_in(tenant, key)

    def check_gate(
        self,
        node_key: str,
        policy: GatePolicy,
        *,
        tenant: str = "default",
        declassification: Optional[DeclassificationToken] = None,
        use_cache: bool = True,
    ) -> GateVerdict:
        return self.shard_for(tenant).check_gate(
            tenant,
            node_key,
            policy,
            declassification=declassification,
            use_cache=use_cache,
        )

    def issue_capability(
        self,
        action: str,
        node_key: str,
        policy: GatePolicy,
        *,
        tenant: str = "default",
        ttl_seconds: float = 30.0,
        declassification: Optional[DeclassificationToken] = None,
    ) -> Tuple[GateVerdict, Optional[CapabilityToken]]:
        return self.shard_for(tenant).issue_capability(
            tenant,
            action,
            node_key,
            policy,
            ttl_seconds=ttl_seconds,
            declassification=declassification,
        )

    def verify_capability(
        self,
        token: CapabilityToken,
        action: str,
        node_key: str,
        policy_id: str,
        *,
        tenant: str = "default",
        consume: bool = True,
    ) -> bool:
        return self.shard_for(tenant).verify_capability(
            tenant, token, action, node_key, policy_id, consume=consume
        )

    def issue_declassification(
        self,
        node_key: str,
        *,
        max_confidentiality: Confidentiality,
        min_integrity: Integrity = Integrity.UNTRUSTED,
        reason: str,
        tenant: str = "default",
        ttl_seconds: float = 60.0,
        max_uses: int = 1,
    ) -> DeclassificationToken:
        return self.shard_for(tenant).issue_declassification(
            tenant,
            node_key,
            max_confidentiality=max_confidentiality,
            min_integrity=min_integrity,
            reason=reason,
            ttl_seconds=ttl_seconds,
            max_uses=max_uses,
        )

    def node_info(self, key: str, *, tenant: str = "default") -> Dict[str, object]:
        return self.shard_for(tenant).node_info(tenant, key)

    def export_graph(self, *, tenant: str = "default") -> Dict[str, object]:
        return self.shard_for(tenant).export_graph(tenant)

    def recent_audit(self, *, tenant: str = "default", limit: int = 100) -> List[AuditRecord]:
        return self.shard_for(tenant).recent_audit(tenant, limit=limit)

    def collect_garbage(self, *, tenant: str = "default", min_retracted_age_ns: int = 0) -> int:
        return self.shard_for(tenant).collect_garbage(tenant, min_retracted_age_ns=min_retracted_age_ns)

    def compact_all(self) -> List[str]:
        out: List[str] = []
        for s in self._shards:
            p = s.compact()
            if p is not None:
                out.append(p)
        return out

    def flush_all(self) -> None:
        for s in self._shards:
            s.flush()

    def close(self) -> None:
        for s in self._shards:
            s.close()

    def stats(self) -> Dict[str, object]:
        shard_stats = [s.stats() for s in self._shards]
        total_hits = sum(int(s["cache_hits"]) for s in shard_stats)  # type: ignore[arg-type]
        total_misses = sum(int(s["cache_misses"]) for s in shard_stats)  # type: ignore[arg-type]
        total = total_hits + total_misses
        return {
            "num_shards": self.num_shards,
            "total_nodes": sum(int(s["nodes"]) for s in shard_stats),  # type: ignore[arg-type]
            "total_justifications": sum(int(s["justifications"]) for s in shard_stats),  # type: ignore[arg-type]
            "global_cache_hit_rate": (total_hits / total) if total > 0 else 0.0,
            "shards": shard_stats,
            "metrics": self.metrics.snapshot(),
        }


class WriteBatcher:
    """Bounded-queue coalescing micro-batch ingestion gateway with backpressure.

    Prevents unbounded memory growth under bursty multi-agent traffic by raising
    BackpressureError when queue depth reaches `max_queue_size`. Drains bursts
    in micro-batches and flushes each shard WAL once per batch.
    """

    def __init__(
        self,
        engine: ShardedKernelEngine,
        *,
        max_queue_size: int = 1024,
        batch_size: int = 64,
        flush_interval_ms: float = 2.0,
    ) -> None:
        self.engine = engine
        self.batch_size = max(1, batch_size)
        self.flush_interval_s = max(0.0005, flush_interval_ms / 1000.0)
        self._queue: "queue.Queue[Optional[Tuple[Callable[[ShardedKernelEngine], object], Future[object]]]]" = (
            queue.Queue(maxsize=max_queue_size)
        )
        self._stopped = threading.Event()
        self.dropped_backpressure = 0
        self.batches_processed = 0
        self.ops_processed = 0
        self._worker = threading.Thread(target=self._run, name="ek-write-batcher", daemon=True)
        self._worker.start()

    def submit(
        self,
        fn: Callable[[ShardedKernelEngine], object],
        *,
        timeout_s: Optional[float] = 0.0,
    ) -> "Future[object]":
        """Enqueue a write operation; raises BackpressureError immediately if saturated."""
        if self._stopped.is_set():
            raise RuntimeError("WriteBatcher is stopped")
        fut: "Future[object]" = Future()
        try:
            if timeout_s is None or timeout_s <= 0.0:
                self._queue.put_nowait((fn, fut))
            else:
                self._queue.put((fn, fut), timeout=timeout_s)
        except queue.Full as exc:
            self.dropped_backpressure += 1
            self.engine.metrics.inc("backpressure_rejections")
            raise BackpressureError(
                f"Ingestion queue full (maxsize={self._queue.maxsize})"
            ) from exc
        return fut

    def _run(self) -> None:
        while True:
            try:
                first = self._queue.get(timeout=self.flush_interval_s)
            except queue.Empty:
                if self._stopped.is_set():
                    break
                continue
            if first is None:
                break
            batch = [first]
            deadline = time.monotonic() + self.flush_interval_s
            while len(batch) < self.batch_size:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    item = self._queue.get(timeout=remaining)
                except queue.Empty:
                    break
                if item is None:
                    self._stopped.set()
                    break
                batch.append(item)

            results: List[Tuple[Future[object], Optional[object], Optional[BaseException]]] = []
            for fn, fut in batch:
                if fut.set_running_or_notify_cancel():
                    try:
                        res = fn(self.engine)
                    except BaseException as exc:  # noqa: BLE001
                        results.append((fut, None, exc))
                    else:
                        results.append((fut, res, None))
            # Flush WAL before resolving futures so callers observe durable commits.
            self.engine.flush_all()
            for fut, res, exc in results:
                if exc is not None:
                    fut.set_exception(exc)
                else:
                    fut.set_result(res)
            self.batches_processed += 1
            self.ops_processed += len(batch)
            if self._stopped.is_set() and self._queue.empty():
                break

    def stop(self, timeout_s: float = 5.0) -> None:
        self._stopped.set()
        try:
            self._queue.put(None, timeout=1.0)
        except queue.Full:
            pass
        self._worker.join(timeout=timeout_s)
