"""Tests for ATMSGraph: retraction, cycles, nogoods, truncation fallback, GC, snapshots."""

from __future__ import annotations

import unittest

from epistemic_kernel.core.atms import ATMSGraph
from epistemic_kernel.core.types import Confidentiality, DuplicateKeyError, Integrity


class TestATMSGraph(unittest.TestCase):
    def test_retract_reassert_and_redundant_support(self) -> None:
        g = ATMSGraph()
        g.assume("a", integrity=Integrity.VERIFIED_TOOL)
        g.assume("b", integrity=Integrity.VERIFIED_TOOL)
        g.derive("c", ["a"])
        g.derive("c", ["b"])
        self.assertTrue(g.is_in("c"))

        cut, changed = g.retract("a")
        self.assertNotEqual(changed, 0)
        self.assertTrue(g.is_in("c"))  # still supported by b
        self.assertIn("c", cut.still_in_nodes)

        cut2, _ = g.retract("b")
        self.assertFalse(g.is_in("c"))
        self.assertIn("c", cut2.newly_out_nodes)

        g.reassert("a")
        self.assertTrue(g.is_in("c"))

    def test_cyclic_self_support_is_zero(self) -> None:
        g = ATMSGraph()
        g.ensure_belief("x")
        g.ensure_belief("y")
        g.derive("x", ["y"])
        g.derive("y", ["x"])
        self.assertFalse(g.is_in("x"))
        self.assertFalse(g.is_in("y"))
        self.assertEqual(g.get_label("x"), ())

        # Adding external support propagates cleanly around the cycle without looping
        g.assume("seed", integrity=Integrity.USER_VERIFIED)
        g.derive("x", ["seed"])
        self.assertTrue(g.is_in("x"))
        self.assertTrue(g.is_in("y"))
        g.retract("seed")
        self.assertFalse(g.is_in("x"))
        self.assertFalse(g.is_in("y"))

    def test_contradiction_nogood_prunes_inconsistent_worlds(self) -> None:
        g = ATMSGraph()
        g.assume("h1", integrity=Integrity.VERIFIED_TOOL)
        g.assume("h2", integrity=Integrity.VERIFIED_TOOL)
        g.assume("alt", integrity=Integrity.VERIFIED_TOOL)
        g.derive("joint", ["h1", "h2"])
        g.derive("joint", ["alt"])
        self.assertTrue(g.is_in("joint"))

        g.add_contradiction(["h1", "h2"])
        # Only `alt` remains consistent!
        self.assertTrue(g.is_in("joint"))
        best, _ = g.best_witness("joint")
        self.assertIsNotNone(best)
        assert best is not None
        self.assertEqual(g.decode_mask(best[0]), ("alt",))

        g.retract("alt")
        self.assertFalse(g.is_in("joint"))

    def test_truncation_exact_fallback_rescues_valid_witness(self) -> None:
        # Force truncation at max_monomials=1 while keeping a valid secondary path
        g = ATMSGraph(max_monomials=1)
        g.assume("low_a", integrity=Integrity.UNTRUSTED)
        g.assume("low_b", integrity=Integrity.UNTRUSTED)
        g.assume("good_c", integrity=Integrity.USER_VERIFIED)
        g.derive("target", ["low_a"])
        g.derive("target", ["low_b"])
        g.derive("target", ["good_c"])
        self.assertTrue(g.is_truncated("target"))
        # Retract good_c's competitor; even if label dropped another witness, exact fallback handles it
        g2 = ATMSGraph(max_monomials=1)
        g2.assume("p1", integrity=Integrity.USER_VERIFIED, cost=1.0)
        g2.assume("p2", integrity=Integrity.USER_VERIFIED, cost=5.0)
        g2.derive("goal", ["p1"])
        g2.derive("goal", ["p2"])
        self.assertTrue(g2.is_truncated("goal"))
        # p1 wins the 1-slot cache; retracting p1 forces exact graph fallback to rescue p2!
        g2.retract("p1")
        self.assertTrue(g2.is_in("goal"))
        w, used_fb = g2.best_witness("goal", min_integrity=Integrity.USER_VERIFIED)
        self.assertTrue(used_fb)
        self.assertIsNotNone(w)
        assert w is not None
        self.assertEqual(g2.decode_mask(w[0]), ("p2",))

    def test_gc_reclaims_dead_nodes_and_recycles_bits(self) -> None:
        g = ATMSGraph()
        for i in range(50):
            g.assume(f"tmp:{i}", integrity=Integrity.TOOL_OUTPUT)
            g.derive(f"d:{i}", [f"tmp:{i}"])
        for i in range(40):
            g.retract(f"tmp:{i}")
        reclaimed = g.collect_garbage(min_retracted_age_ns=0)
        self.assertEqual(reclaimed, 80)
        self.assertEqual(g.node_count, 20)
        self.assertGreater(len(g._free_bits), 0)
        # Reusing recycled bit indices works cleanly
        g.assume("fresh", integrity=Integrity.USER_VERIFIED)
        self.assertTrue(g.is_in("fresh"))

    def test_snapshot_roundtrip_and_duplicate_key_error(self) -> None:
        g = ATMSGraph(max_monomials=16)
        g.premise("axiom")
        g.assume("a1", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.INTERNAL)
        g.assume("a2", integrity=Integrity.UNTRUSTED, active=False)
        g.derive("p1", ["axiom", "a1"], is_plan=True)
        g.derive("p2", ["a2"], is_plan=True)
        with self.assertRaises(DuplicateKeyError):
            g.assume("p1")

        restored = ATMSGraph.from_snapshot(g.to_snapshot())
        self.assertTrue(restored.is_in("p1"))
        self.assertFalse(restored.is_in("p2"))
        self.assertEqual(restored.node_count, g.node_count)


if __name__ == "__main__":
    unittest.main()
