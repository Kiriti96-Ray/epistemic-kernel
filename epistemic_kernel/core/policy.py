"""Lattice Information-Flow Control (IFC) gate, capability tokens & audit trail."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Tuple

from .atms import ATMSGraph
from .types import (
    AuditRecord,
    Confidentiality,
    GateDecision,
    GatePolicy,
    GateVerdict,
    Integrity,
    PolicyMode,
)


@dataclass(frozen=True)
class CapabilityToken:
    """Unforgeable HMAC-SHA256 capability token authorizing a privileged tool call."""

    __slots__ = ("tenant", "action", "node_key", "policy_id", "expires_ns", "nonce", "signature")
    tenant: str
    action: str
    node_key: str
    policy_id: str
    expires_ns: int
    nonce: str
    signature: str


@dataclass(frozen=True)
class DeclassificationToken:
    """Explicit, auditable host-issued declassification override."""

    __slots__ = (
        "token_id",
        "tenant",
        "node_key",
        "max_confidentiality",
        "min_integrity",
        "reason",
        "expires_ns",
        "signature",
    )
    token_id: str
    tenant: str
    node_key: str
    max_confidentiality: Confidentiality
    min_integrity: Integrity
    reason: str
    expires_ns: int
    signature: str


class PolicyEngine:
    """Evaluates GatePolicy checks with exact fallback, declassification & HMAC caps."""

    def __init__(
        self,
        tenant: str = "default",
        *,
        signing_key: Optional[bytes] = None,
        max_audit_records: int = 4096,
    ) -> None:
        self.tenant = tenant
        self._signing_key = signing_key if signing_key is not None else secrets.token_bytes(32)
        self._audit: Deque[AuditRecord] = deque(maxlen=max_audit_records)
        self._audit_seq = 0
        self._used_declass_uses: Dict[str, int] = {}
        self._declass_limits: Dict[str, int] = {}
        self._consumed_nonces: Deque[str] = deque(maxlen=16384)
        self._consumed_nonce_set: set[str] = set()

    def _sign(self, payload: str) -> str:
        return hmac.new(self._signing_key, payload.encode("utf-8"), hashlib.sha256).hexdigest()

    def issue_capability(
        self,
        action: str,
        node_key: str,
        policy_id: str,
        *,
        ttl_seconds: float = 30.0,
    ) -> CapabilityToken:
        expires_ns = time.time_ns() + int(ttl_seconds * 1_000_000_000)
        nonce = secrets.token_hex(12)
        payload = f"cap|{self.tenant}|{action}|{node_key}|{policy_id}|{expires_ns}|{nonce}"
        return CapabilityToken(
            tenant=self.tenant,
            action=action,
            node_key=node_key,
            policy_id=policy_id,
            expires_ns=expires_ns,
            nonce=nonce,
            signature=self._sign(payload),
        )

    def verify_capability(
        self,
        token: CapabilityToken,
        action: str,
        node_key: str,
        policy_id: str,
        *,
        consume: bool = True,
    ) -> bool:
        if token.tenant != self.tenant:
            return False
        if token.action != action or token.node_key != node_key or token.policy_id != policy_id:
            return False
        if time.time_ns() > token.expires_ns:
            return False
        if token.nonce in self._consumed_nonce_set:
            return False
        payload = f"cap|{token.tenant}|{token.action}|{token.node_key}|{token.policy_id}|{token.expires_ns}|{token.nonce}"
        expected = self._sign(payload)
        if not hmac.compare_digest(expected, token.signature):
            return False
        if consume:
            if len(self._consumed_nonces) == self._consumed_nonces.maxlen:
                evicted = self._consumed_nonces.popleft()
                self._consumed_nonce_set.discard(evicted)
            self._consumed_nonces.append(token.nonce)
            self._consumed_nonce_set.add(token.nonce)
        return True

    def issue_declassification(
        self,
        node_key: str,
        *,
        max_confidentiality: Confidentiality,
        min_integrity: Integrity = Integrity.UNTRUSTED,
        reason: str,
        ttl_seconds: float = 60.0,
        max_uses: int = 1,
    ) -> DeclassificationToken:
        token_id = secrets.token_hex(8)
        expires_ns = time.time_ns() + int(ttl_seconds * 1_000_000_000)
        payload = (
            f"decl|{token_id}|{self.tenant}|{node_key}|{int(max_confidentiality)}|"
            f"{int(min_integrity)}|{reason}|{expires_ns}"
        )
        self._declass_limits[token_id] = max_uses
        self._used_declass_uses[token_id] = 0
        return DeclassificationToken(
            token_id=token_id,
            tenant=self.tenant,
            node_key=node_key,
            max_confidentiality=max_confidentiality,
            min_integrity=min_integrity,
            reason=reason,
            expires_ns=expires_ns,
            signature=self._sign(payload),
        )

    def _verify_declassification(
        self,
        token: Optional[DeclassificationToken],
        node_key: str,
        policy: GatePolicy,
    ) -> bool:
        if token is None:
            return False
        if token.tenant != self.tenant or token.node_key != node_key:
            return False
        if time.time_ns() > token.expires_ns:
            return False
        if token.max_confidentiality > policy.max_confidentiality:
            return False
        if token.min_integrity > policy.min_integrity:
            return False
        used = self._used_declass_uses.get(token.token_id, 0)
        limit = self._declass_limits.get(token.token_id, 0)
        if used >= limit:
            return False
        payload = (
            f"decl|{token.token_id}|{token.tenant}|{token.node_key}|"
            f"{int(token.max_confidentiality)}|{int(token.min_integrity)}|"
            f"{token.reason}|{token.expires_ns}"
        )
        if not hmac.compare_digest(self._sign(payload), token.signature):
            return False
        self._used_declass_uses[token.token_id] = used + 1
        return True

    def evaluate(
        self,
        graph: ATMSGraph,
        node_key: str,
        policy: GatePolicy,
        *,
        declassification: Optional[DeclassificationToken] = None,
        record_audit: bool = True,
    ) -> Tuple[GateVerdict, int]:
        """Evaluate IFC policy on `node_key`.

        Returns (verdict, dependency_bitmask_for_early_cutoff_cache).
        """
        dep_mask = graph.get_dependency_union(node_key)
        # Step 1: check whether node has ANY live, consistent support at all
        any_witness, used_fb_any = graph.best_witness(
            node_key,
            allow_exact_fallback=True,
            max_scan_nodes=policy.max_scan_nodes,
        )
        if any_witness is None:
            verdict = GateVerdict(
                decision=GateDecision.DENY_NO_LIVE_SUPPORT,
                allowed=False,
                node_key=node_key,
                policy_id=policy.policy_id,
                witness_mask=0,
                witness_keys=(),
                witness_label=None,
                used_exact_fallback=used_fb_any,
                cache_hit=False,
                reason="No live, consistent justification supports this node.",
                epoch=graph.epoch,
            )
            if record_audit:
                self._append_audit(verdict)
            return verdict, dep_mask

        # Step 2: find a witness clearing both min_integrity & max_confidentiality
        good_witness, used_fb_good = graph.best_witness(
            node_key,
            min_integrity=policy.min_integrity,
            max_confidentiality=policy.max_confidentiality,
            allow_exact_fallback=True,
            max_scan_nodes=policy.max_scan_nodes,
        )
        used_fb = used_fb_any or used_fb_good

        if good_witness is None:
            # Classify exact failure cause (integrity vs confidentiality)
            w_mask, w_label, _ = any_witness
            w_keys = graph.decode_mask(w_mask)
            if w_label.integrity < policy.min_integrity:
                decision = GateDecision.DENY_INTEGRITY
                reason = (
                    f"Best witness integrity={w_label.integrity.name} < "
                    f"required {policy.min_integrity.name}"
                )
            else:
                decision = GateDecision.DENY_CONFIDENTIALITY
                reason = (
                    f"Best witness confidentiality={w_label.confidentiality.name} > "
                    f"allowed {policy.max_confidentiality.name}"
                )
            # Explicit declassification can only override confidentiality/integrity
            # when the host explicitly authorized that exact downgrade.
            if self._verify_declassification(declassification, node_key, policy):
                verdict = GateVerdict(
                    decision=GateDecision.ALLOW_DECLASSIFIED,
                    allowed=True,
                    node_key=node_key,
                    policy_id=policy.policy_id,
                    witness_mask=w_mask,
                    witness_keys=w_keys,
                    witness_label=w_label,
                    used_exact_fallback=used_fb,
                    cache_hit=False,
                    reason=f"Authorized declassification: {declassification.reason}",  # type: ignore[union-attr]
                    epoch=graph.epoch,
                )
            else:
                verdict = GateVerdict(
                    decision=decision,
                    allowed=False,
                    node_key=node_key,
                    policy_id=policy.policy_id,
                    witness_mask=w_mask,
                    witness_keys=w_keys,
                    witness_label=w_label,
                    used_exact_fallback=used_fb,
                    cache_hit=False,
                    reason=reason,
                    epoch=graph.epoch,
                )
            if record_audit:
                self._append_audit(verdict)
            return verdict, dep_mask

        w_mask, w_label, _ = good_witness
        w_keys = graph.decode_mask(w_mask)

        # Step 3: STRICT_ALL_PATHS additionally checks that NO active path touches
        # data above max_confidentiality (mitigates implicit-flow laundering).
        if policy.mode == PolicyMode.STRICT_ALL_PATHS:
            clean, offending, touched_mask, budget_exceeded = graph.scan_live_ancestors_strict(
                node_key,
                max_confidentiality=policy.max_confidentiality,
                max_scan_nodes=policy.max_scan_nodes,
            )
            dep_mask |= touched_mask
            if budget_exceeded:
                verdict = GateVerdict(
                    decision=GateDecision.DENY_BUDGET_EXCEEDED,
                    allowed=False,
                    node_key=node_key,
                    policy_id=policy.policy_id,
                    witness_mask=w_mask,
                    witness_keys=w_keys,
                    witness_label=w_label,
                    used_exact_fallback=True,
                    cache_hit=False,
                    reason="STRICT_ALL_PATHS backward scan exceeded budget; failing closed.",
                    epoch=graph.epoch,
                )
                if record_audit:
                    self._append_audit(verdict)
                return verdict, dep_mask
            if not clean:
                if self._verify_declassification(declassification, node_key, policy):
                    verdict = GateVerdict(
                        decision=GateDecision.ALLOW_DECLASSIFIED,
                        allowed=True,
                        node_key=node_key,
                        policy_id=policy.policy_id,
                        witness_mask=w_mask,
                        witness_keys=w_keys,
                        witness_label=w_label,
                        used_exact_fallback=True,
                        cache_hit=False,
                        reason=f"STRICT_ALL_PATHS declassified: {declassification.reason}",  # type: ignore[union-attr]
                        epoch=graph.epoch,
                    )
                else:
                    verdict = GateVerdict(
                        decision=GateDecision.DENY_STRICT_TAINT,
                        allowed=False,
                        node_key=node_key,
                        policy_id=policy.policy_id,
                        witness_mask=w_mask,
                        witness_keys=w_keys,
                        witness_label=w_label,
                        used_exact_fallback=True,
                        cache_hit=False,
                        reason=f"Active derivation subgraph touches restricted inputs: {offending}",
                        epoch=graph.epoch,
                    )
                if record_audit:
                    self._append_audit(verdict)
                return verdict, dep_mask
            cache_dep = dep_mask
        else:
            # In WITNESS_CLEAR, a clean ALLOW verdict only depends on its witness mask!
            # Retracting unrelated assumptions will NOT invalidate this cache entry!
            cache_dep = w_mask

        verdict = GateVerdict(
            decision=GateDecision.ALLOW,
            allowed=True,
            node_key=node_key,
            policy_id=policy.policy_id,
            witness_mask=w_mask,
            witness_keys=w_keys,
            witness_label=w_label,
            used_exact_fallback=used_fb,
            cache_hit=False,
            reason=f"Cleared by witness ({w_label.integrity.name}, {w_label.confidentiality.name})",
            epoch=graph.epoch,
        )
        if record_audit:
            self._append_audit(verdict)
        return verdict, cache_dep

    def _append_audit(self, verdict: GateVerdict) -> None:
        self._audit_seq += 1
        self._audit.append(
            AuditRecord(
                seq=self._audit_seq,
                ts_ns=time.time_ns(),
                tenant=self.tenant,
                node_key=verdict.node_key,
                policy_id=verdict.policy_id,
                decision=verdict.decision.value,
                witness_keys=verdict.witness_keys,
                reason=verdict.reason,
            )
        )

    def recent_audit(self, limit: int = 100) -> List[AuditRecord]:
        if limit <= 0:
            return []
        return list(self._audit)[-limit:]
