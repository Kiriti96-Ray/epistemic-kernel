"""Single-shard runtime combining ATMS, PolicyEngine, EarlyCutoffCache & WAL."""

from __future__ import annotations

import threading
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from ..core.atms import ATMSGraph
from ..core.policy import CapabilityToken, DeclassificationToken, PolicyEngine
from ..core.types import (
    AuditRecord,
    Confidentiality,
    DurabilityMode,
    GatePolicy,
    GateVerdict,
    Integrity,
    ReplanCut,
)
from .cache import EarlyCutoffCache
from .metrics import MetricsRegistry
from .wal import WALStore

ReplanListener = Callable[[str, ReplanCut], None]


class TenantSpace:
    """Isolated epistemic state for a single tenant/session inside a shard."""

    __slots__ = ("tenant", "graph", "policy", "cache")

    def __init__(
        self,
        tenant: str,
        *,
        max_monomials: int,
        cache_size: int,
        signing_key: Optional[bytes] = None,
    ) -> None:
        self.tenant = tenant
        self.graph = ATMSGraph(max_monomials=max_monomials)
        self.policy = PolicyEngine(tenant=tenant, signing_key=signing_key)
        self.cache: EarlyCutoffCache[GateVerdict] = EarlyCutoffCache(max_size=cache_size)


class EpistemicShard:
    """Lock-isolated shard managing one or more tenant namespaces."""

    def __init__(
        self,
        shard_id: int,
        *,
        max_monomials: int = 64,
        cache_size: int = 4096,
        durability: DurabilityMode = DurabilityMode.MEMORY_ONLY,
        wal_dir: Optional[str] = None,
        group_commit_size: int = 64,
        group_commit_interval_ms: float = 5.0,
        metrics: Optional[MetricsRegistry] = None,
        signing_key: Optional[bytes] = None,
    ) -> None:
        self.shard_id = shard_id
        self.max_monomials = max_monomials
        self.cache_size = cache_size
        self._signing_key = signing_key
        self._lock = threading.RLock()
        self._tenants: Dict[str, TenantSpace] = {}
        self._listeners: Dict[str, List[ReplanListener]] = {}
        self.metrics = metrics if metrics is not None else MetricsRegistry()
        self.wal = WALStore(
            directory=wal_dir,
            name=f"shard_{shard_id}",
            durability=durability,
            group_commit_size=group_commit_size,
            group_commit_interval_ms=group_commit_interval_ms,
        )
        if durability != DurabilityMode.MEMORY_ONLY:
            self._recover()

    def _space(self, tenant: str) -> TenantSpace:
        space = self._tenants.get(tenant)
        if space is None:
            space = TenantSpace(
                tenant,
                max_monomials=self.max_monomials,
                cache_size=self.cache_size,
                signing_key=self._signing_key,
            )
            self._tenants[tenant] = space
        return space

    def _recover(self) -> None:
        snap, records, _ = self.wal.recover(allow_truncated_tail=True, verify_chain=True)
        if snap:
            for tenant, gsnap in snap.get("tenants", {}).items():  # type: ignore[union-attr]
                space = self._space(tenant)
                space.graph = ATMSGraph.from_snapshot(gsnap)
        for rec in records:
            self._apply_wal_record(str(rec["op"]), rec["data"])

    def _apply_wal_record(self, op: str, data: Dict[str, object]) -> None:
        tenant = str(data["tenant"])
        space = self._space(tenant)
        if op == "assume":
            space.graph.assume(
                str(data["key"]),
                integrity=Integrity(int(data["integrity"])),  # type: ignore[arg-type]
                confidentiality=Confidentiality(int(data["confidentiality"])),  # type: ignore[arg-type]
                confidence=float(data.get("confidence", 1.0)),  # type: ignore[arg-type]
                cost=float(data.get("cost", 1.0)),  # type: ignore[arg-type]
                source=str(data.get("source", "")),
                metadata=data.get("metadata"),  # type: ignore[arg-type]
                active=bool(data.get("active", True)),
            )
        elif op == "premise":
            space.graph.premise(
                str(data["key"]),
                source=str(data.get("source", "kernel")),
                metadata=data.get("metadata"),  # type: ignore[arg-type]
            )
        elif op == "derive":
            space.graph.derive(
                str(data["head"]),
                data["antecedents"],  # type: ignore[arg-type]
                rule_name=str(data.get("rule_name", "")),
                is_plan=bool(data.get("is_plan", False)),
                metadata=data.get("metadata"),  # type: ignore[arg-type]
            )
        elif op == "retract":
            space.graph.retract_many(data["keys"])  # type: ignore[arg-type]
        elif op == "reassert":
            for k in data["keys"]:  # type: ignore[union-attr]
                space.graph.reassert(str(k))
        elif op == "contradiction":
            space.graph.add_contradiction(data["keys"])  # type: ignore[arg-type]

    def subscribe(self, tenant: str, listener: ReplanListener) -> None:
        with self._lock:
            self._listeners.setdefault(tenant, []).append(listener)

    def premise(
        self,
        tenant: str,
        key: str,
        *,
        source: str = "kernel",
        metadata: Optional[Dict[str, object]] = None,
    ) -> None:
        t0 = time.perf_counter_ns()
        with self._lock:
            space = self._space(tenant)
            space.graph.premise(key, source=source, metadata=metadata)
            self.wal.append_record(
                "premise",
                {"tenant": tenant, "key": key, "source": source, "metadata": metadata or {}},
            )
        self.metrics.inc("premise_ops")
        self.metrics.observe_us("write_latency", (time.perf_counter_ns() - t0) / 1000.0)

    def assume(
        self,
        tenant: str,
        key: str,
        *,
        integrity: Integrity = Integrity.TOOL_OUTPUT,
        confidentiality: Confidentiality = Confidentiality.PUBLIC,
        confidence: float = 1.0,
        cost: float = 1.0,
        source: str = "",
        metadata: Optional[Dict[str, object]] = None,
        active: bool = True,
    ) -> int:
        t0 = time.perf_counter_ns()
        with self._lock:
            space = self._space(tenant)
            existed = space.graph.has_node(key)
            bit_mask = space.graph.assume(
                key,
                integrity=integrity,
                confidentiality=confidentiality,
                confidence=confidence,
                cost=cost,
                source=source,
                metadata=metadata,
                active=active,
            )
            if existed:
                # Only entries touching this assumption bit are invalidated!
                space.cache.invalidate_bits(bit_mask)
            self.wal.append_record(
                "assume",
                {
                    "tenant": tenant,
                    "key": key,
                    "integrity": int(integrity),
                    "confidentiality": int(confidentiality),
                    "confidence": confidence,
                    "cost": cost,
                    "source": source,
                    "metadata": metadata or {},
                    "active": active,
                },
            )
        self.metrics.inc("assume_ops")
        self.metrics.observe_us("write_latency", (time.perf_counter_ns() - t0) / 1000.0)
        return bit_mask

    def derive(
        self,
        tenant: str,
        head_key: str,
        antecedent_keys: Sequence[str],
        *,
        rule_name: str = "",
        is_plan: bool = False,
        metadata: Optional[Dict[str, object]] = None,
    ) -> Tuple[int, ...]:
        t0 = time.perf_counter_ns()
        with self._lock:
            space = self._space(tenant)
            label = space.graph.derive(
                head_key,
                antecedent_keys,
                rule_name=rule_name,
                is_plan=is_plan,
                metadata=metadata,
            )
            # Targeted Salsa-style invalidation: only head & its downstream subgraph!
            head_node = space.graph._get_node(head_key)
            downstream_ids = space.graph._collect_downstream([head_node.node_id])
            downstream_keys = [space.graph._nodes[nid].key for nid in downstream_ids]
            space.cache.invalidate_nodes(downstream_keys)
            self.wal.append_record(
                "derive",
                {
                    "tenant": tenant,
                    "head": head_key,
                    "antecedents": list(antecedent_keys),
                    "rule_name": rule_name,
                    "is_plan": is_plan,
                    "metadata": metadata or {},
                },
            )
        self.metrics.inc("derive_ops")
        self.metrics.observe_us("derive_latency", (time.perf_counter_ns() - t0) / 1000.0)
        return label

    def retract_many(self, tenant: str, keys: Sequence[str]) -> ReplanCut:
        t0 = time.perf_counter_ns()
        listeners: List[ReplanListener]
        with self._lock:
            space = self._space(tenant)
            cut, changed_bits = space.graph.retract_many(keys)
            if changed_bits:
                space.cache.invalidate_bits(changed_bits)
            self.wal.append_record("retract", {"tenant": tenant, "keys": list(keys)})
            listeners = list(self._listeners.get(tenant, ()))
        self.metrics.inc("retract_ops")
        self.metrics.observe_us("retract_latency", (time.perf_counter_ns() - t0) / 1000.0)
        for fn in listeners:
            fn(tenant, cut)
        return cut

    def reassert(self, tenant: str, key: str) -> ReplanCut:
        t0 = time.perf_counter_ns()
        with self._lock:
            space = self._space(tenant)
            cut, changed_bits = space.graph.reassert(key)
            if changed_bits:
                space.cache.invalidate_bits(changed_bits)
            self.wal.append_record("reassert", {"tenant": tenant, "keys": [key]})
        self.metrics.inc("reassert_ops")
        self.metrics.observe_us("write_latency", (time.perf_counter_ns() - t0) / 1000.0)
        return cut

    def add_contradiction(self, tenant: str, node_keys: Sequence[str]) -> ReplanCut:
        t0 = time.perf_counter_ns()
        listeners: List[ReplanListener]
        with self._lock:
            space = self._space(tenant)
            cut, changed_bits = space.graph.add_contradiction(node_keys)
            if changed_bits:
                space.cache.invalidate_bits(changed_bits)
            self.wal.append_record("contradiction", {"tenant": tenant, "keys": list(node_keys)})
            listeners = list(self._listeners.get(tenant, ()))
        self.metrics.inc("contradiction_ops")
        self.metrics.observe_us("retract_latency", (time.perf_counter_ns() - t0) / 1000.0)
        for fn in listeners:
            fn(tenant, cut)
        return cut

    def is_in(self, tenant: str, key: str) -> bool:
        t0 = time.perf_counter_ns()
        with self._lock:
            result = self._space(tenant).graph.is_in(key)
        self.metrics.inc("query_ops")
        self.metrics.observe_us("query_latency", (time.perf_counter_ns() - t0) / 1000.0)
        return result

    def check_gate(
        self,
        tenant: str,
        node_key: str,
        policy: GatePolicy,
        *,
        declassification: Optional[DeclassificationToken] = None,
        use_cache: bool = True,
    ) -> GateVerdict:
        t0 = time.perf_counter_ns()
        with self._lock:
            space = self._space(tenant)
            cache_key = (node_key, policy.cache_key())
            if use_cache and declassification is None:
                hit, cached = space.cache.get(
                    cache_key,
                    current_live_mask=space.graph.live_mask,
                    current_nogood_epoch=space.graph.nogood_epoch,
                )
                if hit and cached is not None:
                    self.metrics.inc("gate_cache_hits")
                    self.metrics.observe_us("gate_latency", (time.perf_counter_ns() - t0) / 1000.0)
                    return GateVerdict(
                        decision=cached.decision,
                        allowed=cached.allowed,
                        node_key=cached.node_key,
                        policy_id=cached.policy_id,
                        witness_mask=cached.witness_mask,
                        witness_keys=cached.witness_keys,
                        witness_label=cached.witness_label,
                        used_exact_fallback=cached.used_exact_fallback,
                        cache_hit=True,
                        reason=cached.reason,
                        epoch=cached.epoch,
                    )
            self.metrics.inc("gate_cache_misses")
            verdict, dep_mask = space.policy.evaluate(
                space.graph,
                node_key,
                policy,
                declassification=declassification,
            )
            if use_cache and declassification is None:
                space.cache.put(
                    cache_key,
                    verdict,
                    node_key=node_key,
                    dep_mask=dep_mask,
                    current_live_mask=space.graph.live_mask,
                    current_nogood_epoch=space.graph.nogood_epoch,
                )
        self.metrics.inc("gate_ops")
        if not verdict.allowed:
            self.metrics.inc("gate_denies")
        self.metrics.observe_us("gate_latency", (time.perf_counter_ns() - t0) / 1000.0)
        return verdict

    def issue_capability(
        self,
        tenant: str,
        action: str,
        node_key: str,
        policy: GatePolicy,
        *,
        ttl_seconds: float = 30.0,
        declassification: Optional[DeclassificationToken] = None,
    ) -> Tuple[GateVerdict, Optional[CapabilityToken]]:
        with self._lock:
            verdict = self.check_gate(
                tenant, node_key, policy, declassification=declassification
            )
            if not verdict.allowed:
                return verdict, None
            cap = self._space(tenant).policy.issue_capability(
                action, node_key, policy.policy_id, ttl_seconds=ttl_seconds
            )
            return verdict, cap

    def verify_capability(
        self,
        tenant: str,
        token: CapabilityToken,
        action: str,
        node_key: str,
        policy_id: str,
        *,
        consume: bool = True,
    ) -> bool:
        with self._lock:
            return self._space(tenant).policy.verify_capability(
                token, action, node_key, policy_id, consume=consume
            )

    def issue_declassification(
        self,
        tenant: str,
        node_key: str,
        *,
        max_confidentiality: Confidentiality,
        min_integrity: Integrity = Integrity.UNTRUSTED,
        reason: str,
        ttl_seconds: float = 60.0,
        max_uses: int = 1,
    ) -> DeclassificationToken:
        with self._lock:
            return self._space(tenant).policy.issue_declassification(
                node_key,
                max_confidentiality=max_confidentiality,
                min_integrity=min_integrity,
                reason=reason,
                ttl_seconds=ttl_seconds,
                max_uses=max_uses,
            )

    def node_info(self, tenant: str, key: str) -> Dict[str, object]:
        with self._lock:
            return self._space(tenant).graph.node_info(key)

    def export_graph(self, tenant: str) -> Dict[str, object]:
        with self._lock:
            return self._space(tenant).graph.export_graph()

    def recent_audit(self, tenant: str, limit: int = 100) -> List[AuditRecord]:
        with self._lock:
            return self._space(tenant).policy.recent_audit(limit=limit)

    def collect_garbage(self, tenant: str, min_retracted_age_ns: int = 0) -> int:
        with self._lock:
            space = self._space(tenant)
            reclaimed = space.graph.collect_garbage(min_retracted_age_ns=min_retracted_age_ns)
            if reclaimed:
                space.cache.clear()
            return reclaimed

    def compact(self) -> Optional[str]:
        with self._lock:
            snap = {
                "tenants": {
                    t: sp.graph.to_snapshot() for t, sp in self._tenants.items()
                }
            }
            path = self.wal.compact(snap)
            return str(path) if path is not None else None

    def flush(self) -> None:
        self.wal.flush()

    def close(self) -> None:
        self.wal.close()

    def stats(self) -> Dict[str, object]:
        with self._lock:
            return {
                "shard_id": self.shard_id,
                "tenants": len(self._tenants),
                "nodes": sum(sp.graph.node_count for sp in self._tenants.values()),
                "justifications": sum(
                    sp.graph.justification_count for sp in self._tenants.values()
                ),
                "cache_hits": sum(sp.cache.hits for sp in self._tenants.values()),
                "cache_misses": sum(sp.cache.misses for sp in self._tenants.values()),
                "cache_invalidations": sum(
                    sp.cache.invalidations for sp in self._tenants.values()
                ),
                "wal": self.wal.stats(),
            }
