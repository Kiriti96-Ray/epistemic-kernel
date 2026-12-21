"""Dependency-mask Early-Cutoff LRU Cache (Salsa / Adapton semantics).

Unlike naive global-epoch caches (which flush 100% of cached verdicts on every
write), every entry in `EarlyCutoffCache` stores:
  - `dep_mask`: exact bitmask of assumptions the verdict depended on
  - `nogood_epoch`: nogood generation at compute time
  - `node_key`: so structural graph mutations (`derive`) only evict affected
    downstream keys via an inverted index!

When assumption bit b flips (retract/reassert/update), we only invalidate
entries whose `dep_mask` intersects `changed_bits` — keeping every unrelated
subgraph at a 100% cache hit rate!
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Dict, Generic, Hashable, Iterable, Optional, Set, Tuple, TypeVar

V = TypeVar("V")


class _CacheEntry(Generic[V]):
    __slots__ = ("value", "dep_mask", "nogood_epoch", "node_key", "live_mask_check")

    def __init__(
        self,
        value: V,
        dep_mask: int,
        nogood_epoch: int,
        node_key: str,
        live_mask_check: int,
    ) -> None:
        self.value = value
        self.dep_mask = dep_mask
        self.nogood_epoch = nogood_epoch
        self.node_key = node_key
        # Exact snapshot of live bits among dep_mask when computed
        self.live_mask_check = live_mask_check


class EarlyCutoffCache(Generic[V]):
    """Bounded LRU cache with bitmask-scoped invalidation and hit telemetry."""

    def __init__(self, max_size: int = 8192) -> None:
        if max_size < 0:
            raise ValueError("max_size must be >= 0")
        self.max_size = max_size
        self._entries: "OrderedDict[Hashable, _CacheEntry[V]]" = OrderedDict()
        # Inverted index: node_key -> set of cache keys depending on node_key
        self._by_node: Dict[str, Set[Hashable]] = {}
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.invalidations = 0

    def __len__(self) -> int:
        return len(self._entries)

    def get(
        self,
        cache_key: Hashable,
        *,
        current_live_mask: int,
        current_nogood_epoch: int,
    ) -> Tuple[bool, Optional[V]]:
        """Lookup cache entry, validating only its own dependency bitmask."""
        if self.max_size == 0:
            self.misses += 1
            return False, None
        entry = self._entries.get(cache_key)
        if entry is None:
            self.misses += 1
            return False, None
        if entry.nogood_epoch != current_nogood_epoch:
            self._remove(cache_key)
            self.invalidations += 1
            self.misses += 1
            return False, None
        if (current_live_mask & entry.dep_mask) != entry.live_mask_check:
            self._remove(cache_key)
            self.invalidations += 1
            self.misses += 1
            return False, None
        self._entries.move_to_end(cache_key)
        self.hits += 1
        return True, entry.value

    def put(
        self,
        cache_key: Hashable,
        value: V,
        *,
        node_key: str,
        dep_mask: int,
        current_live_mask: int,
        current_nogood_epoch: int,
    ) -> None:
        if self.max_size == 0:
            return
        if cache_key in self._entries:
            self._remove(cache_key)
        while len(self._entries) >= self.max_size:
            oldest_key, oldest_entry = self._entries.popitem(last=False)
            self._unindex(oldest_entry.node_key, oldest_key)
            self.evictions += 1
        self._entries[cache_key] = _CacheEntry(
            value=value,
            dep_mask=dep_mask,
            nogood_epoch=current_nogood_epoch,
            node_key=node_key,
            live_mask_check=(current_live_mask & dep_mask),
        )
        bucket = self._by_node.get(node_key)
        if bucket is None:
            self._by_node[node_key] = {cache_key}
        else:
            bucket.add(cache_key)

    def invalidate_bits(self, changed_bits: int) -> int:
        """Invalidate only entries whose dep_mask overlaps changed_bits."""
        if not changed_bits or not self._entries:
            return 0
        to_drop = [
            k for k, entry in self._entries.items() if (entry.dep_mask & changed_bits) != 0
        ]
        for k in to_drop:
            self._remove(k)
        self.invalidations += len(to_drop)
        return len(to_drop)

    def invalidate_nodes(self, node_keys: Iterable[str]) -> int:
        """Targeted invalidation for structural updates affecting specific nodes."""
        removed = 0
        for nk in node_keys:
            keys = self._by_node.pop(nk, None)
            if not keys:
                continue
            for ck in keys:
                if self._entries.pop(ck, None) is not None:
                    removed += 1
        self.invalidations += removed
        return removed

    def clear(self) -> None:
        self.invalidations += len(self._entries)
        self._entries.clear()
        self._by_node.clear()

    def _remove(self, cache_key: Hashable) -> None:
        entry = self._entries.pop(cache_key, None)
        if entry is not None:
            self._unindex(entry.node_key, cache_key)

    def _unindex(self, node_key: str, cache_key: Hashable) -> None:
        bucket = self._by_node.get(node_key)
        if bucket is not None:
            bucket.discard(cache_key)
            if not bucket:
                del self._by_node[node_key]

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return (self.hits / total) if total > 0 else 0.0

    def stats(self) -> Dict[str, float]:
        return {
            "size": float(len(self._entries)),
            "max_size": float(self.max_size),
            "hits": float(self.hits),
            "misses": float(self.misses),
            "hit_rate": self.hit_rate,
            "evictions": float(self.evictions),
            "invalidations": float(self.invalidations),
        }
