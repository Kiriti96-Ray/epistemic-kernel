"""Bitmask-interned absorptive provenance semiring PosBool[X] and valuations.

Every assumption a_i is assigned a dense integer bit index i >= 0.
A conjunctive derivation (monomial) is represented as an arbitrary-precision
Python int bitmask. A node's provenance polynomial is stored as a canonical
antichain (sorted tuple of minimal bitmasks) under the free absorptive Boolean
semiring (B[X], +, *, 0, 1):

  - Zero (0): empty tuple () -- no justification / false
  - One  (1): (0,)           -- empty conjunction / axiomatically true
  - Addition (+): subsumption-minimized union of antichains
  - Multiplication (*): pairwise bitwise OR with subsumption & nogood pruning

Homomorphisms evaluated directly over live bitmasks without rewriting graphs:
  - Boolean validity:  exists m in P s.t. (m & live_mask) == m and not nogood
  - Security lattice:  integrity(m) = min_i I(a_i), confidentiality(m) = max_i C(a_i)
  - Tropical cost:     min_{m live} sum_{i in m} cost(a_i)
  - Confidence bound:  max_{m live} prod_{i in m} conf(a_i)  (and noisy-OR union)
"""

from __future__ import annotations

import math
from typing import Callable, Iterable, Optional, Sequence, Tuple

from .types import Confidentiality, Integrity, SecurityLabel, iter_set_bits, popcount

ZERO: Tuple[int, ...] = ()
ONE: Tuple[int, ...] = (0,)

# Optional ranking key returning a tuple ordered best-first (smaller = better)
MonomialRanker = Callable[[int], Tuple[int, int, float, int]]


def is_subsumed_by_any(candidate: int, basis: Sequence[int]) -> bool:
    """Return True if some mask b in basis is a subset of candidate (b <= candidate)."""
    for b in basis:
        if (candidate & b) == b:
            return True
    return False


def is_nogood(mask: int, nogoods: Sequence[int]) -> bool:
    """Return True if mask contains any minimal nogood bitmask."""
    if not nogoods:
        return False
    for ng in nogoods:
        if (mask & ng) == ng:
            return True
    return False


def minimize_antichain(
    masks: Iterable[int],
    nogoods: Sequence[int] = (),
) -> Tuple[int, ...]:
    """Return canonical minimal antichain of bitmasks, dropping nogoods and supersets.

    Ordering by (popcount(m), m) guarantees that any strict subset appears strictly
    before its supersets, giving fast single-pass subsumption elimination.
    """
    unique = set()
    for m in masks:
        if m == 0:
            return ONE
        if not nogoods or not is_nogood(m, nogoods):
            unique.add(m)
    if not unique:
        return ZERO
    ordered = sorted(unique, key=lambda x: (popcount(x), x))
    minimal: list[int] = []
    for m in ordered:
        subsumed = False
        for kept in minimal:
            if (m & kept) == kept:
                subsumed = True
                break
        if not subsumed:
            minimal.append(m)
    return tuple(minimal)


def compact_antichain(
    antichain: Tuple[int, ...],
    max_monomials: int,
    ranker: Optional[MonomialRanker] = None,
) -> Tuple[Tuple[int, ...], bool]:
    """Cap an antichain to max_monomials entries, returning (result, was_truncated).

    When truncation occurs, higher-integrity / lower-confidentiality / lower-cost
    monomials are retained first when a ranker is provided. The caller MUST keep
    a truncated flag so IFC gates can fall back to exact graph search.
    """
    if max_monomials <= 0 or len(antichain) <= max_monomials:
        return antichain, False
    if ranker is not None:
        ranked = sorted(antichain, key=ranker)
    else:
        ranked = sorted(antichain, key=lambda x: (popcount(x), x))
    kept = ranked[:max_monomials]
    # Preserve canonical ordering among retained entries
    kept.sort(key=lambda x: (popcount(x), x))
    return tuple(kept), True


def semiring_add(
    a: Tuple[int, ...],
    b: Tuple[int, ...],
    nogoods: Sequence[int] = (),
    max_monomials: int = 0,
    ranker: Optional[MonomialRanker] = None,
) -> Tuple[Tuple[int, ...], bool]:
    """Absorptive semiring addition: a (+) b = minimal union(a, b)."""
    if not a:
        if not b:
            return ZERO, False
        return compact_antichain(b, max_monomials, ranker)
    if not b:
        return compact_antichain(a, max_monomials, ranker)
    if a == ONE or b == ONE:
        return ONE, False
    if a == b:
        return compact_antichain(a, max_monomials, ranker)
    merged = minimize_antichain((*a, *b), nogoods)
    return compact_antichain(merged, max_monomials, ranker)


def semiring_mul(
    a: Tuple[int, ...],
    b: Tuple[int, ...],
    nogoods: Sequence[int] = (),
    max_monomials: int = 0,
    ranker: Optional[MonomialRanker] = None,
) -> Tuple[Tuple[int, ...], bool]:
    """Absorptive semiring multiplication: a (*) b = minimal {x | y : x in a, y in b}.

    For large intermediate Cartesian products when max_monomials > 0, performs
    incremental subsumption pruning so memory remains strictly bounded.
    """
    if not a or not b:
        return ZERO, False
    if a == ONE:
        return compact_antichain(b, max_monomials, ranker)
    if b == ONE:
        return compact_antichain(a, max_monomials, ranker)

    # Incremental pruning avoids building huge temporary lists on dense diamonds.
    soft_cap = max_monomials * 4 if max_monomials > 0 else 0
    truncated = False
    candidates: set[int] = set()
    # Iterate shorter tuple outer; order inner smallest-first for early subsumption.
    outer, inner = (a, b) if len(a) <= len(b) else (b, a)
    for x in outer:
        for y in inner:
            z = x | y
            if z == 0:
                return ONE, False
            if nogoods and is_nogood(z, nogoods):
                continue
            candidates.add(z)
            if soft_cap and len(candidates) >= soft_cap:
                reduced = minimize_antichain(candidates, ())
                if len(reduced) > max_monomials:
                    compacted, was_trunc = compact_antichain(reduced, max_monomials, ranker)
                    candidates = set(compacted)
                    truncated = truncated or was_trunc
                else:
                    candidates = set(reduced)
    reduced = minimize_antichain(candidates, ())
    compacted, was_trunc = compact_antichain(reduced, max_monomials, ranker)
    return compacted, (truncated or was_trunc)


def semiring_mul_many(
    factors: Sequence[Tuple[int, ...]],
    nogoods: Sequence[int] = (),
    max_monomials: int = 0,
    ranker: Optional[MonomialRanker] = None,
) -> Tuple[Tuple[int, ...], bool]:
    """Multiply a sequence of provenance polynomials left-to-right."""
    if not factors:
        return ONE, False
    acc = ONE
    truncated = False
    for f in factors:
        if not f:
            return ZERO, False
        if f == ONE:
            continue
        acc, t = semiring_mul(acc, f, nogoods, max_monomials, ranker)
        truncated = truncated or t
        if not acc:
            return ZERO, False
    return acc, truncated


def filter_live(
    antichain: Tuple[int, ...],
    live_mask: int,
    nogoods: Sequence[int] = (),
) -> Tuple[int, ...]:
    """Return all monomials whose assumptions are all active and nogood-free."""
    if not antichain:
        return ZERO
    out: list[int] = []
    for m in antichain:
        if (m & live_mask) == m and (not nogoods or not is_nogood(m, nogoods)):
            out.append(m)
    return tuple(out)


def evaluate_boolean(
    antichain: Tuple[int, ...],
    live_mask: int,
    nogoods: Sequence[int] = (),
) -> bool:
    """Boolean validity homomorphism: True iff at least one live, consistent monomial exists."""
    for m in antichain:
        if (m & live_mask) == m and (not nogoods or not is_nogood(m, nogoods)):
            return True
    return False


def evaluate_label(
    monomial: int,
    integrities: Sequence[int],
    confidentialities: Sequence[int],
) -> SecurityLabel:
    """Compute product-lattice SecurityLabel for a conjunctive monomial bitmask."""
    if monomial == 0:
        return SecurityLabel(Integrity.FORMAL_PROOF, Confidentiality.PUBLIC)
    min_i = int(Integrity.FORMAL_PROOF)
    max_c = int(Confidentiality.PUBLIC)
    for idx in iter_set_bits(monomial):
        i_val = integrities[idx]
        c_val = confidentialities[idx]
        if i_val < min_i:
            min_i = i_val
        if c_val > max_c:
            max_c = c_val
    return SecurityLabel(Integrity(min_i), Confidentiality(max_c))


def find_best_witness(
    antichain: Tuple[int, ...],
    live_mask: int,
    nogoods: Sequence[int],
    integrities: Sequence[int],
    confidentialities: Sequence[int],
    costs: Sequence[float],
    min_integrity: Optional[Integrity] = None,
    max_confidentiality: Optional[Confidentiality] = None,
) -> Optional[Tuple[int, SecurityLabel, float]]:
    """Find best live, consistent monomial (highest integrity, lowest conf, lowest cost).

    If min_integrity/max_confidentiality are supplied, restricts to monomials
    clearing both thresholds. Returns (monomial_mask, label, tropical_cost).
    """
    best: Optional[Tuple[int, SecurityLabel, float]] = None
    best_key: Optional[Tuple[int, int, float, int]] = None
    req_i = int(min_integrity) if min_integrity is not None else -1
    req_c = int(max_confidentiality) if max_confidentiality is not None else 999
    for m in antichain:
        if (m & live_mask) != m:
            continue
        if nogoods and is_nogood(m, nogoods):
            continue
        label = evaluate_label(m, integrities, confidentialities)
        if int(label.integrity) < req_i or int(label.confidentiality) > req_c:
            continue
        cost = evaluate_tropical_cost(m, costs)
        # Prefer higher integrity, lower confidentiality, lower cost, smaller cardinality
        key = (-int(label.integrity), int(label.confidentiality), cost, popcount(m))
        if best_key is None or key < best_key:
            best_key = key
            best = (m, label, cost)
    return best


def evaluate_tropical_cost(monomial: int, costs: Sequence[float]) -> float:
    """Tropical semiring evaluation for a monomial: sum_{i in m} cost(a_i)."""
    total = 0.0
    for idx in iter_set_bits(monomial):
        total += costs[idx]
    return total


def evaluate_min_cost(
    antichain: Tuple[int, ...],
    live_mask: int,
    nogoods: Sequence[int],
    costs: Sequence[float],
) -> Optional[float]:
    """Tropical homomorphism: minimum derivation cost among live, consistent monomials."""
    best: Optional[float] = None
    for m in antichain:
        if (m & live_mask) != m:
            continue
        if nogoods and is_nogood(m, nogoods):
            continue
        c = evaluate_tropical_cost(m, costs)
        if best is None or c < best:
            best = c
    return best


def evaluate_confidence_noisy_or(
    antichain: Tuple[int, ...],
    live_mask: int,
    nogoods: Sequence[int],
    confidences: Sequence[float],
) -> float:
    """Approximate confidence over surviving monomials (noisy-OR over product terms).

    Note: Exact inclusion-exclusion is #P-hard; noisy-OR treats distinct minimal
    monomials as conditionally independent evidence channels, clamped to [0, 1].
    """
    log_fail = 0.0
    any_live = False
    for m in antichain:
        if (m & live_mask) != m:
            continue
        if nogoods and is_nogood(m, nogoods):
            continue
        any_live = True
        if m == 0:
            return 1.0
        term = 1.0
        for idx in iter_set_bits(m):
            term *= confidences[idx]
        if term >= 1.0:
            return 1.0
        if term > 0.0:
            log_fail += math.log1p(-term)
    if not any_live:
        return 0.0
    return max(0.0, min(1.0, -math.expm1(log_fail)))
