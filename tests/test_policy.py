"""Security tests: lattice IFC, laundering, HMAC capabilities, declassification."""

from __future__ import annotations

import dataclasses
import unittest

from epistemic_kernel.core.policy import CapabilityToken
from epistemic_kernel.core.types import (
    Confidentiality,
    GateDecision,
    GatePolicy,
    Integrity,
    PolicyMode,
)
from epistemic_kernel.engine.sharded import ShardedKernelEngine


class TestPolicyAndCapabilities(unittest.TestCase):
    def test_integrity_and_confidentiality_blocking(self) -> None:
        eng = ShardedKernelEngine(num_shards=1)
        eng.assume("user", integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.INTERNAL)
        eng.assume("web", integrity=Integrity.UNTRUSTED, confidentiality=Confidentiality.PUBLIC)
        eng.assume("secret", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.SECRET)
        eng.derive("bad_int", ["user", "web"])
        eng.derive("bad_conf", ["user", "secret"])

        pol = GatePolicy("send", Integrity.VERIFIED_TOOL, Confidentiality.INTERNAL)
        v1 = eng.check_gate("bad_int", pol)
        self.assertFalse(v1.allowed)
        self.assertEqual(v1.decision, GateDecision.DENY_INTEGRITY)

        v2 = eng.check_gate("bad_conf", pol)
        self.assertFalse(v2.allowed)
        self.assertEqual(v2.decision, GateDecision.DENY_CONFIDENTIALITY)

    def test_witness_clear_vs_strict_all_paths_laundering(self) -> None:
        eng = ShardedKernelEngine(num_shards=1)
        eng.assume("secret", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.SECRET)
        eng.assume("public_ok", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
        eng.derive("dual", ["secret"])
        eng.derive("dual", ["public_ok"])

        vw = eng.check_gate(
            "dual",
            GatePolicy("pw", Integrity.VERIFIED_TOOL, Confidentiality.INTERNAL, PolicyMode.WITNESS_CLEAR),
        )
        vs = eng.check_gate(
            "dual",
            GatePolicy("ps", Integrity.VERIFIED_TOOL, Confidentiality.INTERNAL, PolicyMode.STRICT_ALL_PATHS),
        )
        self.assertTrue(vw.allowed)
        self.assertFalse(vs.allowed)
        self.assertEqual(vs.decision, GateDecision.DENY_STRICT_TAINT)

    def test_strict_scan_budget_fails_closed(self) -> None:
        eng = ShardedKernelEngine(num_shards=1)
        eng.assume("root", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
        prev = "root"
        for i in range(10):
            nxt = f"n{i}"
            eng.derive(nxt, [prev])
            prev = nxt
        pol = GatePolicy("tiny", Integrity.VERIFIED_TOOL, Confidentiality.INTERNAL, PolicyMode.STRICT_ALL_PATHS, max_scan_nodes=3)
        v = eng.check_gate(prev, pol)
        self.assertFalse(v.allowed)
        self.assertEqual(v.decision, GateDecision.DENY_BUDGET_EXCEEDED)

    def test_capability_hmac_forgery_replay_and_cross_tenant(self) -> None:
        eng = ShardedKernelEngine(num_shards=2)
        eng.assume("ok", tenant="t1", integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.PUBLIC)
        pol = GatePolicy("deploy", Integrity.VERIFIED_TOOL, Confidentiality.INTERNAL)
        verdict, cap = eng.issue_capability("deploy", "ok", pol, tenant="t1")
        self.assertTrue(verdict.allowed)
        assert cap is not None

        # Forged signature fails
        forged = dataclasses.replace(cap, signature="0" * 64)
        self.assertFalse(eng.verify_capability(forged, "deploy", "ok", pol.policy_id, tenant="t1"))
        # Cross-tenant fails
        self.assertFalse(eng.verify_capability(cap, "deploy", "ok", pol.policy_id, tenant="t2"))
        # Wrong action fails
        self.assertFalse(eng.verify_capability(cap, "delete", "ok", pol.policy_id, tenant="t1"))
        # First valid consume succeeds, replay fails!
        self.assertTrue(eng.verify_capability(cap, "deploy", "ok", pol.policy_id, tenant="t1", consume=True))
        self.assertFalse(eng.verify_capability(cap, "deploy", "ok", pol.policy_id, tenant="t1", consume=True))

    def test_single_use_declassification(self) -> None:
        eng = ShardedKernelEngine(num_shards=1)
        eng.assume("sec", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.SECRET)
        pol = GatePolicy("export", Integrity.VERIFIED_TOOL, Confidentiality.INTERNAL)
        tok = eng.issue_declassification(
            "sec",
            max_confidentiality=Confidentiality.INTERNAL,
            reason="approved redacted report",
            max_uses=1,
        )
        v1 = eng.check_gate("sec", pol, declassification=tok, use_cache=False)
        v2 = eng.check_gate("sec", pol, declassification=tok, use_cache=False)
        self.assertTrue(v1.allowed)
        self.assertEqual(v1.decision, GateDecision.ALLOW_DECLASSIFIED)
        self.assertFalse(v2.allowed)
        self.assertEqual(len(eng.recent_audit()), 2)


if __name__ == "__main__":
    unittest.main()
