"""Core types, security lattices, policy definitions, and errors."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, IntEnum
from typing import Dict, Optional, Tuple


class Integrity(IntEnum):
    """Integrity lattice ordered from least trustworthy (0) to strongest (4).

    Along a conjunctive derivation (single monomial), integrity combines via min
    (weakest-link taint propagation). Across alternative derivations, policy
    checks may accept any witness monomial whose integrity meets the threshold.
    """

    UNTRUSTED = 0       # External web text, arbitrary emails, unverified third-party input
    TOOL_OUTPUT = 1     # General API/tool output without cryptographic/schema attestation
    VERIFIED_TOOL = 2   # Deterministic verifier, compiler, unit test, signed schema API
    USER_VERIFIED = 3   # Authenticated user instruction or explicit human confirmation
    FORMAL_PROOF = 4    # Machine-checked proof or kernel-enforced invariant


class Confidentiality(IntEnum):
    """Confidentiality lattice ordered from least sensitive (0) to most (3).

    Along a conjunctive derivation (single monomial), confidentiality combines
    via max (highest-classification taint propagation).
    """

    PUBLIC = 0
    INTERNAL = 1
    CONFIDENTIAL = 2
    SECRET = 3


class PolicyMode(str, Enum):
    """Semantics for evaluating a node's provenance polynomial against a gate."""

    WITNESS_CLEAR = "witness_clear"
    """Allow if at least one live, consistent monomial satisfies (I >= req_I, C <= req_C).

    Strong against belief poisoning via fake alternate paths when a verified
    independent justification exists. Not resilient to implicit-flow laundering
    if an LLM proposed a conclusion after reading secret text and then located
    a coincidentally matching public justification.
    """

    STRICT_ALL_PATHS = "strict_all_paths"
    """Require that *every* live, consistent derivation path satisfies confidentiality
    (and at least one satisfies integrity) unless explicitly declassified.

    Fails closed when a node's provenance label was truncated and the exact
    backward scan budget is exceeded.
    """


class DurabilityMode(str, Enum):
    """WAL persistence strategy."""

    MEMORY_ONLY = "memory_only"
    GROUP_COMMIT = "group_commit"
    SYNC_EVERY_WRITE = "sync_every_write"


class GateDecision(str, Enum):
    """Outcome of a policy gate evaluation."""

    ALLOW = "allow"
    ALLOW_DECLASSIFIED = "allow_declassified"
    DENY_NO_LIVE_SUPPORT = "deny_no_live_support"
    DENY_INTEGRITY = "deny_integrity"
    DENY_CONFIDENTIALITY = "deny_confidentiality"
    DENY_STRICT_TAINT = "deny_strict_taint"
    DENY_BUDGET_EXCEEDED = "deny_budget_exceeded"
    DENY_INVALID_CAPABILITY = "deny_invalid_capability"


class EpistemicError(Exception):
    """Base error for epistemic-kernel."""


class NodeNotFoundError(EpistemicError):
    """Raised when referencing a belief or assumption key that does not exist."""


class DuplicateKeyError(EpistemicError):
    """Raised when creating an incompatible node with an already-taken key."""


class BackpressureError(EpistemicError):
    """Raised when the bounded ingestion queue is saturated."""


class IntegrityViolationError(EpistemicError):
    """Raised when WAL checksum or hash-chain verification fails."""


class PolicyDeniedError(EpistemicError):
    """Raised when a guarded tool action fails its IFC or capability check."""

    def __init__(self, verdict: "GateVerdict") -> None:
        self.verdict = verdict
        super().__init__(
            f"Action denied ({verdict.decision.value}) for node={verdict.node_key!r}: "
            f"{verdict.reason}"
        )


@dataclass(frozen=True)
class SecurityLabel:
    """Product lattice element (Integrity, Confidentiality)."""

    __slots__ = ("integrity", "confidentiality")
    integrity: Integrity
    confidentiality: Confidentiality

    def meet_conjunction(self, other: "SecurityLabel") -> "SecurityLabel":
        """Combine labels across a joint dependency (AND / semiring product)."""
        return SecurityLabel(
            integrity=Integrity(min(self.integrity, other.integrity)),
            confidentiality=Confidentiality(max(self.confidentiality, other.confidentiality)),
        )

    def satisfies(self, min_integrity: Integrity, max_confidentiality: Confidentiality) -> bool:
        """Check whether this label clears the requested gate thresholds."""
        return self.integrity >= min_integrity and self.confidentiality <= max_confidentiality


@dataclass(frozen=True)
class GatePolicy:
    """Authorization policy guarding a privileged read, export, or tool side effect."""

    policy_id: str
    min_integrity: Integrity = Integrity.VERIFIED_TOOL
    max_confidentiality: Confidentiality = Confidentiality.INTERNAL
    mode: PolicyMode = PolicyMode.WITNESS_CLEAR
    max_scan_nodes: int = 4096

    def cache_key(self) -> Tuple[str, int, int, str, int]:
        return (
            self.policy_id,
            int(self.min_integrity),
            int(self.max_confidentiality),
            self.mode.value,
            self.max_scan_nodes,
        )


@dataclass(frozen=True)
class GateVerdict:
    """Auditable outcome returned by an IFC policy gate check."""

    __slots__ = (
        "decision",
        "allowed",
        "node_key",
        "policy_id",
        "witness_mask",
        "witness_keys",
        "witness_label",
        "used_exact_fallback",
        "cache_hit",
        "reason",
        "epoch",
    )
    decision: GateDecision
    allowed: bool
    node_key: str
    policy_id: str
    witness_mask: int
    witness_keys: Tuple[str, ...]
    witness_label: Optional[SecurityLabel]
    used_exact_fallback: bool
    cache_hit: bool
    reason: str
    epoch: int


@dataclass(frozen=True)
class AuditRecord:
    """Immutable audit log entry for a policy evaluation or declassification."""

    __slots__ = ("seq", "ts_ns", "tenant", "node_key", "policy_id", "decision", "witness_keys", "reason")
    seq: int
    ts_ns: int
    tenant: str
    node_key: str
    policy_id: str
    decision: str
    witness_keys: Tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class ReplanCut:
    """Minimal-cut invalidation report after retracting one or more assumptions."""

    __slots__ = (
        "retracted_keys",
        "newly_out_nodes",
        "still_in_nodes",
        "affected_plan_nodes",
        "preserved_plan_nodes",
        "epoch",
    )
    retracted_keys: Tuple[str, ...]
    newly_out_nodes: Tuple[str, ...]
    still_in_nodes: Tuple[str, ...]
    affected_plan_nodes: Tuple[str, ...]
    preserved_plan_nodes: Tuple[str, ...]
    epoch: int


def popcount(mask: int) -> int:
    """Fast population count compatible with Python 3.9+."""
    if hasattr(mask, "bit_count"):
        return mask.bit_count()  # type: ignore[attr-defined]
    return bin(mask).count("1")


def iter_set_bits(mask: int):
    """Yield bit indices set to 1 in ascending order using low-bit isolation."""
    while mask:
        lsb = mask & -mask
        yield lsb.bit_length() - 1
        mask ^= lsb


def format_metadata(meta: Optional[Dict[str, object]]) -> Dict[str, object]:
    """Shallow-copy metadata dict or return empty dict."""
    return dict(meta) if meta else {}
