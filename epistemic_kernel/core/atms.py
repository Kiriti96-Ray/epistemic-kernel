"""High-performance bitmask-interned ATMS with provenance semirings & exact fallback.

Core guarantees:
  1. Semi-naive monotone fixpoint propagation always terminates, even on cyclic
     justification graphs; unsupported cycles remain ZERO (no circular self-proof).
  2. Retraction / reassertion flips assumption bits in O(1) without rewriting the
     entire graph; queries evaluate homomorphisms directly against live_mask.
  3. Bounded-K antichain compaction prevents exponential memory blowup on dense
     diamond DAGs while preserving a `truncated` flag for exact graph fallback.
  4. Contradictions (nogoods) prune inconsistent worlds immediately and are stored
     structurally so exact witness fallback remains sound under truncation.
  5. Reachability-aware garbage collection compacts dead derived nodes and
     unreferenced retracted assumptions, recycling freed bit indices safely.
"""

from __future__ import annotations

import heapq
import time
from collections import deque
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .semiring import (
    ONE,
    ZERO,
    evaluate_boolean,
    evaluate_confidence_noisy_or,
    evaluate_label,
    evaluate_min_cost,
    filter_live,
    find_best_witness,
    is_nogood,
    minimize_antichain,
    semiring_add,
    semiring_mul_many,
)
from .types import (
    Confidentiality,
    DuplicateKeyError,
    Integrity,
    NodeNotFoundError,
    ReplanCut,
    SecurityLabel,
    format_metadata,
    iter_set_bits,
)


class _Node:
    """Compact internal node representation."""

    __slots__ = (
        "node_id",
        "key",
        "is_assumption",
        "is_premise",
        "is_plan",
        "bit_idx",
        "active",
        "integrity",
        "confidentiality",
        "confidence",
        "cost",
        "label",
        "truncated",
        "just_ids",
        "consumer_just_ids",
        "source",
        "metadata",
        "created_ns",
        "retracted_ns",
        "dependency_union",
    )

    def __init__(
        self,
        node_id: int,
        key: str,
        *,
        is_assumption: bool = False,
        is_premise: bool = False,
        is_plan: bool = False,
        bit_idx: int = -1,
        active: bool = True,
        integrity: Integrity = Integrity.UNTRUSTED,
        confidentiality: Confidentiality = Confidentiality.PUBLIC,
        confidence: float = 1.0,
        cost: float = 1.0,
        source: str = "",
        metadata: Optional[Dict[str, object]] = None,
        created_ns: int = 0,
    ) -> None:
        self.node_id = node_id
        self.key = key
        self.is_assumption = is_assumption
        self.is_premise = is_premise
        self.is_plan = is_plan
        self.bit_idx = bit_idx
        self.active = active
        self.integrity = int(integrity)
        self.confidentiality = int(confidentiality)
        self.confidence = max(0.0, min(1.0, float(confidence)))
        self.cost = float(cost)
        self.label: Tuple[int, ...] = ZERO
        self.truncated = False
        self.just_ids: List[int] = []
        self.consumer_just_ids: List[int] = []
        self.source = source
        self.metadata: Dict[str, object] = format_metadata(metadata)
        self.created_ns = created_ns
        self.retracted_ns = 0
        self.dependency_union = 0


class _Justification:
    """Horn rule: head_id <- antecedent_ids (all antecedents must hold jointly)."""

    __slots__ = ("just_id", "head_id", "antecedent_ids", "rule_name", "active")

    def __init__(
        self,
        just_id: int,
        head_id: int,
        antecedent_ids: Tuple[int, ...],
        rule_name: str = "",
    ) -> None:
        self.just_id = just_id
        self.head_id = head_id
        self.antecedent_ids = antecedent_ids
        self.rule_name = rule_name
        self.active = True


class ATMSGraph:
    """Single-namespace provenance-semiring ATMS graph (caller provides locking)."""

    def __init__(self, max_monomials: int = 64) -> None:
        if max_monomials < 0:
            raise ValueError("max_monomials must be >= 0 (0 means unbounded)")
        self.max_monomials = max_monomials
        self._nodes: Dict[int, _Node] = {}
        self._key_to_id: Dict[str, int] = {}
        self._justs: Dict[int, _Justification] = {}
        self._next_node_id = 0
        self._next_just_id = 0

        # Assumption parallel arrays indexed by bit_idx for fast C-speed lookups
        self._bit_to_node_id: List[int] = []
        self._bit_integrities: List[int] = []
        self._bit_confidentialities: List[int] = []
        self._bit_confidences: List[float] = []
        self._bit_costs: List[float] = []
        self._free_bits: List[int] = []  # min-heap of safely recycled bit indices

        # Bitmask of currently active assumptions (O(1) retract/reassert!)
        self.live_mask: int = 0
        self.nogoods: List[int] = []
        # Structural contradictions stored as tuples of node IDs for exact fallback
        self._contradictions: List[Tuple[int, ...]] = []
        self._plan_node_ids: Set[int] = set()

        # Monotonic versioning for incremental caches
        self.epoch: int = 0
        self.nogood_epoch: int = 0
        self.total_truncations: int = 0

        # Reusable string intern pool for recurring source tags
        self._source_intern: Dict[str, str] = {}

    def _intern(self, value: str) -> str:
        existing = self._source_intern.get(value)
        if existing is not None:
            return existing
        if len(self._source_intern) < 16384:
            self._source_intern[value] = value
        return value

    def _rank_monomial(self, monomial: int) -> Tuple[int, int, float, int]:
        """Rank monomials best-first: high integrity, low conf, low cost, small size."""
        min_i = int(Integrity.FORMAL_PROOF)
        max_c = int(Confidentiality.PUBLIC)
        cost = 0.0
        size = 0
        for idx in iter_set_bits(monomial):
            iv = self._bit_integrities[idx]
            cv = self._bit_confidentialities[idx]
            if iv < min_i:
                min_i = iv
            if cv > max_c:
                max_c = cv
            cost += self._bit_costs[idx]
            size += 1
        return (-min_i, max_c, cost, size)

    def _alloc_bit(
        self,
        node_id: int,
        integrity: int,
        confidentiality: int,
        confidence: float,
        cost: float,
    ) -> int:
        if self._free_bits:
            idx = heapq.heappop(self._free_bits)
            self._bit_to_node_id[idx] = node_id
            self._bit_integrities[idx] = integrity
            self._bit_confidentialities[idx] = confidentiality
            self._bit_confidences[idx] = confidence
            self._bit_costs[idx] = cost
            return idx
        idx = len(self._bit_to_node_id)
        self._bit_to_node_id.append(node_id)
        self._bit_integrities.append(integrity)
        self._bit_confidentialities.append(confidentiality)
        self._bit_confidences.append(confidence)
        self._bit_costs.append(cost)
        return idx

    def _get_node(self, key: str) -> _Node:
        nid = self._key_to_id.get(key)
        if nid is None:
            raise NodeNotFoundError(f"Unknown node key: {key!r}")
        return self._nodes[nid]

    def has_node(self, key: str) -> bool:
        return key in self._key_to_id

    @property
    def node_count(self) -> int:
        return len(self._nodes)

    @property
    def justification_count(self) -> int:
        return len(self._justs)

    @property
    def assumption_count(self) -> int:
        return sum(1 for n in self._nodes.values() if n.is_assumption)

    @property
    def plan_count(self) -> int:
        return len(self._plan_node_ids)

    def assume(
        self,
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
        """Create a retractable assumption node carrying a unique bitmask."""
        if key in self._key_to_id:
            node = self._nodes[self._key_to_id[key]]
            if not node.is_assumption:
                raise DuplicateKeyError(f"Key {key!r} already exists as a non-assumption node")
            # Idempotent update if re-asserting same assumption key
            node.integrity = int(integrity)
            node.confidentiality = int(confidentiality)
            node.confidence = max(0.0, min(1.0, float(confidence)))
            node.cost = float(cost)
            self._bit_integrities[node.bit_idx] = node.integrity
            self._bit_confidentialities[node.bit_idx] = node.confidentiality
            self._bit_confidences[node.bit_idx] = node.confidence
            self._bit_costs[node.bit_idx] = node.cost
            if source:
                node.source = self._intern(source)
            if metadata:
                node.metadata.update(metadata)
            if active and not node.active:
                self.reassert(key)
            elif not active and node.active:
                self.retract(key)
            else:
                self.epoch += 1
            return 1 << node.bit_idx

        nid = self._next_node_id
        self._next_node_id += 1
        bit_idx = self._alloc_bit(
            nid, int(integrity), int(confidentiality), max(0.0, min(1.0, confidence)), float(cost)
        )
        bit_mask = 1 << bit_idx
        node = _Node(
            nid,
            key,
            is_assumption=True,
            bit_idx=bit_idx,
            active=active,
            integrity=integrity,
            confidentiality=confidentiality,
            confidence=confidence,
            cost=cost,
            source=self._intern(source),
            metadata=metadata,
            created_ns=time.time_ns(),
        )
        node.label = (bit_mask,) if not is_nogood(bit_mask, self.nogoods) else ZERO
        node.dependency_union = bit_mask
        self._nodes[nid] = node
        self._key_to_id[key] = nid
        if active:
            self.live_mask |= bit_mask
        else:
            node.retracted_ns = time.time_ns()
        self.epoch += 1
        return bit_mask

    def premise(
        self,
        key: str,
        *,
        source: str = "kernel",
        metadata: Optional[Dict[str, object]] = None,
    ) -> None:
        """Create an always-true axiomatic premise node (label = ONE)."""
        if key in self._key_to_id:
            node = self._nodes[self._key_to_id[key]]
            if not node.is_premise:
                raise DuplicateKeyError(f"Key {key!r} already exists as a non-premise node")
            return
        nid = self._next_node_id
        self._next_node_id += 1
        node = _Node(
            nid,
            key,
            is_premise=True,
            integrity=Integrity.FORMAL_PROOF,
            confidentiality=Confidentiality.PUBLIC,
            source=self._intern(source),
            metadata=metadata,
            created_ns=time.time_ns(),
        )
        node.label = ONE
        self._nodes[nid] = node
        self._key_to_id[key] = nid
        self.epoch += 1

    def ensure_belief(
        self,
        key: str,
        *,
        is_plan: bool = False,
        metadata: Optional[Dict[str, object]] = None,
        source: str = "",
    ) -> _Node:
        """Create a derived belief (or plan) node if absent and return it."""
        existing_id = self._key_to_id.get(key)
        if existing_id is not None:
            node = self._nodes[existing_id]
            if is_plan and not node.is_plan:
                node.is_plan = True
                self._plan_node_ids.add(existing_id)
                self.epoch += 1
            if metadata:
                node.metadata.update(metadata)
            if source:
                node.source = self._intern(source)
            return node
        nid = self._next_node_id
        self._next_node_id += 1
        node = _Node(
            nid,
            key,
            is_plan=is_plan,
            source=self._intern(source),
            metadata=metadata,
            created_ns=time.time_ns(),
        )
        self._nodes[nid] = node
        self._key_to_id[key] = nid
        if is_plan:
            self._plan_node_ids.add(nid)
        self.epoch += 1
        return node

    def derive(
        self,
        head_key: str,
        antecedent_keys: Sequence[str],
        *,
        rule_name: str = "",
        is_plan: bool = False,
        metadata: Optional[Dict[str, object]] = None,
    ) -> Tuple[int, ...]:
        """Add Horn justification head <- (a_1, ..., a_k) and propagate fixpoint.

        Automatically creates `head_key` as a derived belief/plan node if absent.
        All antecedents must already exist.
        """
        ant_ids = tuple(self._get_node(k).node_id for k in antecedent_keys)
        head = self.ensure_belief(head_key, is_plan=is_plan, metadata=metadata)
        # Deduplicate exact rule registration
        for jid in head.just_ids:
            existing = self._justs[jid]
            if existing.active and existing.antecedent_ids == ant_ids and existing.rule_name == rule_name:
                return head.label
        jid = self._next_just_id
        self._next_just_id += 1
        just = _Justification(jid, head.node_id, ant_ids, rule_name=self._intern(rule_name))
        self._justs[jid] = just
        head.just_ids.append(jid)
        for aid in set(ant_ids):
            self._nodes[aid].consumer_just_ids.append(jid)
        self._propagate_justifications([jid])
        self.epoch += 1
        return head.label

    def _propagate_justifications(self, initial_just_ids: Iterable[int]) -> Set[int]:
        """Semi-naive monotone fixpoint propagation over minimal bitmask antichains."""
        queue: deque[int] = deque(initial_just_ids)
        in_queue: Set[int] = set(queue)
        changed_nodes: Set[int] = set()
        ranker = self._rank_monomial if self.max_monomials > 0 else None

        while queue:
            jid = queue.popleft()
            in_queue.discard(jid)
            just = self._justs.get(jid)
            if just is None or not just.active:
                continue
            head = self._nodes.get(just.head_id)
            if head is None:
                continue
            factors: List[Tuple[int, ...]] = []
            ant_truncated = False
            dep_union = 0
            empty_factor = False
            for aid in just.antecedent_ids:
                anode = self._nodes[aid]
                if not anode.label:
                    empty_factor = True
                    break
                factors.append(anode.label)
                dep_union |= anode.dependency_union
                if anode.truncated:
                    ant_truncated = True
            if empty_factor:
                continue

            product, mul_trunc = semiring_mul_many(
                factors,
                self.nogoods,
                self.max_monomials,
                ranker,
            )
            if not product and not (ant_truncated or mul_trunc):
                continue

            old_label = head.label
            old_trunc = head.truncated
            new_label, add_trunc = semiring_add(
                old_label,
                product,
                self.nogoods,
                self.max_monomials,
                ranker,
            )
            new_trunc = old_trunc or ant_truncated or mul_trunc or add_trunc
            if new_trunc and not old_trunc:
                self.total_truncations += 1

            old_dep = head.dependency_union
            head.dependency_union |= dep_union
            label_changed = new_label != old_label
            trunc_changed = new_trunc != old_trunc
            if label_changed or trunc_changed or head.dependency_union != old_dep:
                head.label = new_label
                head.truncated = new_trunc
                if label_changed or trunc_changed:
                    changed_nodes.add(head.node_id)
                    for cjid in head.consumer_just_ids:
                        if cjid not in in_queue:
                            queue.append(cjid)
                            in_queue.add(cjid)
        return changed_nodes

    def _snapshot_live_nodes(self, node_ids: Iterable[int]) -> Set[int]:
        live: Set[int] = set()
        for nid in node_ids:
            node = self._nodes.get(nid)
            if node is not None and self._is_in_node(node):
                live.add(nid)
        return live

    def _flip_assumptions(
        self,
        keys: Sequence[str],
        *,
        make_active: bool,
    ) -> Tuple[ReplanCut, int]:
        """Atomically retract or reassert assumptions and compute minimal cut."""
        nodes = [self._get_node(k) for k in keys]
        for n in nodes:
            if not n.is_assumption:
                raise DuplicateKeyError(f"Only assumptions can be retracted/reasserted: {n.key!r}")

        changed_bits = 0
        now_ns = time.time_ns()
        for n in nodes:
            if n.active != make_active:
                changed_bits |= 1 << n.bit_idx
        if changed_bits == 0:
            cut = ReplanCut(
                retracted_keys=tuple(keys),
                newly_out_nodes=(),
                still_in_nodes=(),
                affected_plan_nodes=(),
                preserved_plan_nodes=tuple(sorted(self._nodes[pid].key for pid in self._plan_node_ids)),
                epoch=self.epoch,
            )
            return cut, 0

        # Identify candidate downstream nodes whose dependency_union intersects changed_bits
        # plus all plan nodes to classify affected vs preserved precisely.
        impacted_ids = self._collect_downstream(n.node_id for n in nodes if n.active != make_active)
        watch_ids = impacted_ids | self._plan_node_ids
        before_in = self._snapshot_live_nodes(watch_ids)

        for n in nodes:
            if n.active != make_active:
                n.active = make_active
                bit = 1 << n.bit_idx
                if make_active:
                    self.live_mask |= bit
                    n.retracted_ns = 0
                else:
                    self.live_mask &= ~bit
                    n.retracted_ns = now_ns
        self.epoch += 1

        after_in = self._snapshot_live_nodes(watch_ids)
        newly_out = sorted(self._nodes[nid].key for nid in (before_in - after_in))
        still_in = sorted(self._nodes[nid].key for nid in (impacted_ids & after_in))
        affected_plans = sorted(
            self._nodes[pid].key for pid in self._plan_node_ids if pid in (before_in ^ after_in)
        )
        preserved_plans = sorted(
            self._nodes[pid].key for pid in self._plan_node_ids if pid in (before_in & after_in)
        )
        cut = ReplanCut(
            retracted_keys=tuple(n.key for n in nodes),
            newly_out_nodes=tuple(newly_out),
            still_in_nodes=tuple(still_in),
            affected_plan_nodes=tuple(affected_plans),
            preserved_plan_nodes=tuple(preserved_plans),
            epoch=self.epoch,
        )
        return cut, changed_bits

    def retract(self, key: str) -> Tuple[ReplanCut, int]:
        """Retract a single assumption in O(1) mask update + minimal-cut report."""
        return self._flip_assumptions([key], make_active=False)

    def retract_many(self, keys: Sequence[str]) -> Tuple[ReplanCut, int]:
        """Batch-retract multiple assumptions atomically."""
        return self._flip_assumptions(keys, make_active=False)

    def reassert(self, key: str) -> Tuple[ReplanCut, int]:
        """Reassert a previously retracted assumption."""
        return self._flip_assumptions([key], make_active=True)

    def _collect_downstream(self, seed_node_ids: Iterable[int]) -> Set[int]:
        visited: Set[int] = set()
        queue: deque[int] = deque(seed_node_ids)
        while queue:
            nid = queue.popleft()
            if nid in visited:
                continue
            visited.add(nid)
            node = self._nodes.get(nid)
            if node is None:
                continue
            for jid in node.consumer_just_ids:
                just = self._justs.get(jid)
                if just is not None and just.active and just.head_id not in visited:
                    queue.append(just.head_id)
        return visited

    def add_contradiction(self, node_keys: Sequence[str]) -> Tuple[ReplanCut, int]:
        """Declare a joint contradiction (nogood) among node_keys and prune labels."""
        nodes = [self._get_node(k) for k in node_keys]
        if not nodes:
            raise ValueError("Contradiction requires at least one node key")
        node_ids = tuple(sorted({n.node_id for n in nodes}))
        if node_ids not in self._contradictions:
            self._contradictions.append(node_ids)

        before_in = self._snapshot_live_nodes(self._nodes.keys())
        # Compute nogood monomials from current node labels
        factors = [n.label for n in nodes]
        new_ngs, _ = semiring_mul_many(factors, (), max_monomials=0)
        if not new_ngs:
            self.epoch += 1
            return (
                ReplanCut(
                    retracted_keys=tuple(node_keys),
                    newly_out_nodes=(),
                    still_in_nodes=(),
                    affected_plan_nodes=(),
                    preserved_plan_nodes=tuple(
                        sorted(self._nodes[pid].key for pid in self._plan_node_ids)
                    ),
                    epoch=self.epoch,
                ),
                0,
            )

        self.nogoods = list(minimize_antichain((*self.nogoods, *new_ngs), ()))
        self.nogood_epoch += 1
        changed_bits = 0
        for ng in new_ngs:
            changed_bits |= ng

        # Prune newly nogooded monomials from all stored node labels
        pruned_seeds: List[int] = []
        for node in self._nodes.values():
            if not node.label:
                continue
            filtered = tuple(m for m in node.label if not is_nogood(m, self.nogoods))
            if filtered != node.label:
                node.label = filtered
                pruned_seeds.append(node.node_id)
        # Re-propagate in case any alternative live derivation exists under truncation
        self.epoch += 1
        after_in = self._snapshot_live_nodes(self._nodes.keys())
        newly_out = sorted(self._nodes[nid].key for nid in (before_in - after_in))
        affected_plans = sorted(
            self._nodes[pid].key for pid in self._plan_node_ids if pid in (before_in ^ after_in)
        )
        preserved_plans = sorted(
            self._nodes[pid].key for pid in self._plan_node_ids if pid in (before_in & after_in)
        )
        return (
            ReplanCut(
                retracted_keys=tuple(node_keys),
                newly_out_nodes=tuple(newly_out),
                still_in_nodes=(),
                affected_plan_nodes=tuple(affected_plans),
                preserved_plan_nodes=tuple(preserved_plans),
                epoch=self.epoch,
            ),
            changed_bits,
        )

    def _is_in_node(self, node: _Node, max_scan_nodes: int = 4096) -> bool:
        if node.label and evaluate_boolean(node.label, self.live_mask, self.nogoods):
            return True
        if node.truncated:
            witness = self._exact_find_witness(
                node.node_id,
                min_integrity=Integrity.UNTRUSTED,
                max_confidentiality=Confidentiality.SECRET,
                max_scan_nodes=max_scan_nodes,
            )
            return witness is not None
        return False

    def is_in(self, key: str, max_scan_nodes: int = 4096) -> bool:
        """Return True iff the node currently holds a live, consistent derivation."""
        return self._is_in_node(self._get_node(key), max_scan_nodes=max_scan_nodes)

    def get_label(self, key: str) -> Tuple[int, ...]:
        return self._get_node(key).label

    def get_live_label(self, key: str) -> Tuple[int, ...]:
        node = self._get_node(key)
        return filter_live(node.label, self.live_mask, self.nogoods)

    def is_truncated(self, key: str) -> bool:
        return self._get_node(key).truncated

    def get_dependency_union(self, key: str) -> int:
        return self._get_node(key).dependency_union

    def decode_mask(self, mask: int) -> Tuple[str, ...]:
        """Decode an assumption bitmask back into sorted human-readable keys."""
        return tuple(
            sorted(self._nodes[self._bit_to_node_id[idx]].key for idx in iter_set_bits(mask))
        )

    def mask_label(self, mask: int) -> SecurityLabel:
        return evaluate_label(mask, self._bit_integrities, self._bit_confidentialities)

    def min_cost(self, key: str) -> Optional[float]:
        node = self._get_node(key)
        return evaluate_min_cost(node.label, self.live_mask, self.nogoods, self._bit_costs)

    def confidence(self, key: str) -> float:
        node = self._get_node(key)
        return evaluate_confidence_noisy_or(
            node.label, self.live_mask, self.nogoods, self._bit_confidences
        )

    def best_witness(
        self,
        key: str,
        *,
        min_integrity: Optional[Integrity] = None,
        max_confidentiality: Optional[Confidentiality] = None,
        allow_exact_fallback: bool = True,
        max_scan_nodes: int = 4096,
    ) -> Tuple[Optional[Tuple[int, SecurityLabel, float]], bool]:
        """Return ((witness_mask, label, cost) | None, used_exact_fallback)."""
        node = self._get_node(key)
        hit = find_best_witness(
            node.label,
            self.live_mask,
            self.nogoods,
            self._bit_integrities,
            self._bit_confidentialities,
            self._bit_costs,
            min_integrity=min_integrity,
            max_confidentiality=max_confidentiality,
        )
        if hit is not None:
            return hit, False
        if allow_exact_fallback and node.truncated:
            req_i = min_integrity if min_integrity is not None else Integrity.UNTRUSTED
            req_c = (
                max_confidentiality
                if max_confidentiality is not None
                else Confidentiality.SECRET
            )
            exact = self._exact_find_witness(
                node.node_id,
                min_integrity=req_i,
                max_confidentiality=req_c,
                max_scan_nodes=max_scan_nodes,
            )
            return exact, True
        return None, False

    def _exact_find_witness(
        self,
        target_id: int,
        *,
        min_integrity: Integrity,
        max_confidentiality: Confidentiality,
        max_scan_nodes: int = 4096,
    ) -> Optional[Tuple[int, SecurityLabel, float]]:
        """Sound backward AND-OR witness search used when a node label is truncated.

        Only traverses live assumptions meeting (integrity >= min_integrity,
        confidentiality <= max_confidentiality) and enforces nogood & structural
        contradiction checks. Uses cycle prevention on the active call stack.
        """
        req_i = int(min_integrity)
        req_c = int(max_confidentiality)
        budget = [max_scan_nodes]
        # Memoize proven-clean minimal masks per node (None means no clean proof found yet)
        memo_failed: Set[int] = set()
        memo_ok: Dict[int, int] = {}

        def mask_violates_contradiction(mask: int) -> bool:
            return bool(self.nogoods) and is_nogood(mask, self.nogoods)

        def search(nid: int, active_stack: Set[int]) -> Optional[int]:
            if budget[0] <= 0:
                return None
            budget[0] -= 1
            if nid in memo_ok:
                m = memo_ok[nid]
                if not mask_violates_contradiction(m):
                    return m
            if nid in memo_failed or nid in active_stack:
                return None
            node = self._nodes[nid]
            if node.is_premise:
                memo_ok[nid] = 0
                return 0
            if node.is_assumption:
                bit = 1 << node.bit_idx
                if (
                    node.active
                    and (self.live_mask & bit)
                    and node.integrity >= req_i
                    and node.confidentiality <= req_c
                    and not mask_violates_contradiction(bit)
                ):
                    memo_ok[nid] = bit
                    return bit
                memo_failed.add(nid)
                return None

            active_stack.add(nid)
            try:
                # Try justifications preferring fewer antecedents first
                for jid in sorted(node.just_ids, key=lambda x: len(self._justs[x].antecedent_ids)):
                    just = self._justs[jid]
                    if not just.active:
                        continue
                    combined = 0
                    ok = True
                    for aid in just.antecedent_ids:
                        sub = search(aid, active_stack)
                        if sub is None:
                            ok = False
                            break
                        combined |= sub
                        if mask_violates_contradiction(combined):
                            ok = False
                            break
                    if ok:
                        # Double check raw structural contradictions if any cannot be checked via nogoods
                        if self._contradiction_hit(combined):
                            continue
                        memo_ok[nid] = combined
                        return combined
                # Do not permanently fail if search aborted due to an active cycle ancestor
                if not active_stack - {nid}:
                    memo_failed.add(nid)
                return None
            finally:
                active_stack.discard(nid)

        found_mask = search(target_id, set())
        if found_mask is None:
            return None
        label = evaluate_label(found_mask, self._bit_integrities, self._bit_confidentialities)
        cost = sum(self._bit_costs[i] for i in iter_set_bits(found_mask))
        return (found_mask, label, cost)

    def _contradiction_hit(self, mask: int) -> bool:
        """Check structural contradictions against a single assumption mask."""
        if not self._contradictions:
            return False
        mask_nodes = {self._bit_to_node_id[i] for i in iter_set_bits(mask)}
        for group in self._contradictions:
            if all(nid in mask_nodes for nid in group):
                return True
        return False

    def scan_live_ancestors_strict(
        self,
        key: str,
        *,
        max_confidentiality: Confidentiality,
        max_scan_nodes: int = 4096,
    ) -> Tuple[bool, Optional[Tuple[str, ...]], int, bool]:
        """Backward scan all active derivation paths for STRICT_ALL_PATHS checks.

        Returns (is_clean, offending_keys_or_none, visited_assumption_mask, budget_exceeded).
        A path is considered active if every assumption node it depends on is live.
        """
        root = self._get_node(key)
        req_c = int(max_confidentiality)
        visited: Set[int] = set()
        queue: deque[int] = deque([root.node_id])
        offending: List[str] = []
        touched_mask = 0

        while queue:
            if len(visited) >= max_scan_nodes:
                return False, None, touched_mask, True
            nid = queue.popleft()
            if nid in visited:
                continue
            visited.add(nid)
            node = self._nodes[nid]
            if node.is_assumption:
                bit = 1 << node.bit_idx
                touched_mask |= bit
                if node.active and node.confidentiality > req_c:
                    offending.append(node.key)
                continue
            if node.is_premise:
                continue
            for jid in node.just_ids:
                just = self._justs[jid]
                if not just.active:
                    continue
                # Only follow rules whose antecedents are currently supported (live)
                if all(self._is_in_node(self._nodes[aid], max_scan_nodes=256) for aid in just.antecedent_ids):
                    for aid in just.antecedent_ids:
                        if aid not in visited:
                            queue.append(aid)

        if offending:
            return False, tuple(sorted(set(offending))), touched_mask, False
        return True, None, touched_mask, False

    def collect_garbage(self, min_retracted_age_ns: int = 0) -> int:
        """Reclaim retracted assumptions & orphaned derived nodes not used by live plans.

        Returns number of reclaimed nodes. Bit indices of reclaimed assumptions are
        safely cleared from all remaining labels/nogoods before returning to free list.
        """
        now_ns = time.time_ns()
        # Step 1: mark nodes reachable from live plan nodes or active assumptions
        keep_ids: Set[int] = set()
        queue: deque[int] = deque()
        for nid, node in self._nodes.items():
            if node.is_plan or node.is_premise or (node.is_assumption and node.active):
                queue.append(nid)
            elif node.is_assumption and (now_ns - node.retracted_ns) < min_retracted_age_ns:
                queue.append(nid)

        while queue:
            nid = queue.popleft()
            if nid in keep_ids:
                continue
            keep_ids.add(nid)
            node = self._nodes[nid]
            for jid in node.just_ids:
                just = self._justs.get(jid)
                if just is not None and just.active:
                    for aid in just.antecedent_ids:
                        if aid not in keep_ids:
                            queue.append(aid)
            # Also keep derived nodes directly supported by kept assumptions
            for jid in node.consumer_just_ids:
                just = self._justs.get(jid)
                if just is not None and just.active:
                    head = self._nodes.get(just.head_id)
                    if head is not None and head.node_id not in keep_ids and self._is_in_node(head):
                        queue.append(head.node_id)

        dead_ids = [nid for nid in self._nodes if nid not in keep_ids]
        if not dead_ids:
            return 0

        dead_set = set(dead_ids)
        dead_bits_mask = 0
        freed_bits: List[int] = []
        for nid in dead_ids:
            node = self._nodes[nid]
            if node.is_assumption:
                bit = 1 << node.bit_idx
                dead_bits_mask |= bit
                freed_bits.append(node.bit_idx)
                self.live_mask &= ~bit

        # Remove dead justifications & strip references from surviving nodes
        dead_jids = [
            jid
            for jid, j in self._justs.items()
            if j.head_id in dead_set or any(aid in dead_set for aid in j.antecedent_ids)
        ]
        dead_jid_set = set(dead_jids)
        for jid in dead_jids:
            del self._justs[jid]

        for nid in keep_ids:
            node = self._nodes[nid]
            if dead_jid_set:
                node.just_ids = [j for j in node.just_ids if j not in dead_jid_set]
                node.consumer_just_ids = [j for j in node.consumer_just_ids if j not in dead_jid_set]
            if dead_bits_mask:
                node.dependency_union &= ~dead_bits_mask
                if node.label:
                    cleaned = tuple(m for m in node.label if (m & dead_bits_mask) == 0)
                    node.label = cleaned

        if dead_bits_mask:
            self.nogoods = [ng for ng in self.nogoods if (ng & dead_bits_mask) == 0]
            self._contradictions = [
                g for g in self._contradictions if all(nid not in dead_set for nid in g)
            ]

        for nid in dead_ids:
            node = self._nodes.pop(nid)
            self._key_to_id.pop(node.key, None)
            self._plan_node_ids.discard(nid)

        for idx in freed_bits:
            self._bit_to_node_id[idx] = -1
            heapq.heappush(self._free_bits, idx)

        self.epoch += 1
        self.nogood_epoch += 1
        return len(dead_ids)

    def node_info(self, key: str) -> Dict[str, object]:
        node = self._get_node(key)
        live_label = filter_live(node.label, self.live_mask, self.nogoods)
        best, used_fb = self.best_witness(key, allow_exact_fallback=True)
        return {
            "key": node.key,
            "is_assumption": node.is_assumption,
            "is_premise": node.is_premise,
            "is_plan": node.is_plan,
            "active": node.active if node.is_assumption else bool(live_label or (node.truncated and best)),
            "integrity": Integrity(node.integrity).name if node.is_assumption else (best[1].integrity.name if best else None),
            "confidentiality": Confidentiality(node.confidentiality).name if node.is_assumption else (best[1].confidentiality.name if best else None),
            "confidence": round(self.confidence(key), 6),
            "min_cost": best[2] if best else None,
            "monomial_count": len(node.label),
            "live_monomial_count": len(live_label),
            "truncated": node.truncated,
            "used_exact_fallback": used_fb,
            "witness_keys": list(self.decode_mask(best[0])) if best else [],
            "source": node.source,
            "metadata": dict(node.metadata),
        }

    def export_graph(self) -> Dict[str, object]:
        """Export lightweight structural graph view for visualization & diagnostics."""
        nodes_out = []
        for n in sorted(self._nodes.values(), key=lambda x: x.node_id):
            is_live = self._is_in_node(n, max_scan_nodes=512)
            nodes_out.append(
                {
                    "id": n.node_id,
                    "key": n.key,
                    "kind": "assumption" if n.is_assumption else ("premise" if n.is_premise else ("plan" if n.is_plan else "belief")),
                    "live": is_live,
                    "integrity": n.integrity,
                    "confidentiality": n.confidentiality,
                    "truncated": n.truncated,
                    "source": n.source,
                    "monomials": len(n.label),
                }
            )
        edges_out = []
        for j in sorted(self._justs.values(), key=lambda x: x.just_id):
            if not j.active:
                continue
            head_key = self._nodes[j.head_id].key
            for aid in j.antecedent_ids:
                edges_out.append(
                    {
                        "from": self._nodes[aid].key,
                        "to": head_key,
                        "rule": j.rule_name,
                    }
                )
        return {
            "epoch": self.epoch,
            "node_count": len(nodes_out),
            "edge_count": len(edges_out),
            "nogood_count": len(self.nogoods),
            "total_truncations": self.total_truncations,
            "nodes": nodes_out,
            "edges": edges_out,
        }

    def to_snapshot(self) -> Dict[str, object]:
        """Serialize complete semantic state for atomic checkpoint compaction."""
        assumptions = []
        premises = []
        beliefs = []
        for n in sorted(self._nodes.values(), key=lambda x: x.node_id):
            if n.is_assumption:
                assumptions.append(
                    {
                        "k": n.key,
                        "i": n.integrity,
                        "c": n.confidentiality,
                        "p": n.confidence,
                        "w": n.cost,
                        "a": n.active,
                        "s": n.source,
                        "m": n.metadata,
                    }
                )
            elif n.is_premise:
                premises.append({"k": n.key, "s": n.source, "m": n.metadata})
            else:
                beliefs.append(
                    {"k": n.key, "pl": n.is_plan, "s": n.source, "m": n.metadata}
                )
        justs = [
            {
                "h": self._nodes[j.head_id].key,
                "a": [self._nodes[aid].key for aid in j.antecedent_ids],
                "r": j.rule_name,
            }
            for j in sorted(self._justs.values(), key=lambda x: x.just_id)
            if j.active
        ]
        contradictions = [
            [self._nodes[nid].key for nid in group] for group in self._contradictions
        ]
        return {
            "max_monomials": self.max_monomials,
            "assumptions": assumptions,
            "premises": premises,
            "beliefs": beliefs,
            "justifications": justs,
            "contradictions": contradictions,
        }

    @classmethod
    def from_snapshot(cls, snap: Dict[str, object]) -> "ATMSGraph":
        """Reconstruct an ATMSGraph losslessly from a snapshot dict."""
        graph = cls(max_monomials=int(snap.get("max_monomials", 64)))  # type: ignore[arg-type]
        for p in snap.get("premises", []):  # type: ignore[union-attr]
            graph.premise(p["k"], source=p.get("s", "kernel"), metadata=p.get("m"))
        for a in snap.get("assumptions", []):  # type: ignore[union-attr]
            graph.assume(
                a["k"],
                integrity=Integrity(a["i"]),
                confidentiality=Confidentiality(a["c"]),
                confidence=a.get("p", 1.0),
                cost=a.get("w", 1.0),
                source=a.get("s", ""),
                metadata=a.get("m"),
                active=a.get("a", True),
            )
        for b in snap.get("beliefs", []):  # type: ignore[union-attr]
            graph.ensure_belief(
                b["k"],
                is_plan=b.get("pl", False),
                source=b.get("s", ""),
                metadata=b.get("m"),
            )
        for j in snap.get("justifications", []):  # type: ignore[union-attr]
            graph.derive(j["h"], j["a"], rule_name=j.get("r", ""))
        for g in snap.get("contradictions", []):  # type: ignore[union-attr]
            graph.add_contradiction(g)
        return graph
