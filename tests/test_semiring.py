"""Property and unit tests for bitmask PosBool[X] provenance semiring."""

from __future__ import annotations

import random
import unittest

from epistemic_kernel.core.semiring import (
    ONE,
    ZERO,
    evaluate_boolean,
    evaluate_confidence_noisy_or,
    evaluate_label,
    evaluate_min_cost,
    find_best_witness,
    minimize_antichain,
    semiring_add,
    semiring_mul,
)
from epistemic_kernel.core.types import Confidentiality, Integrity


def _rand_poly(rng: random.Random, n_vars: int = 5) -> tuple[int, ...]:
    k = rng.randint(0, 4)
    masks = [rng.randint(0, (1 << n_vars) - 1) for _ in range(k)]
    return minimize_antichain(masks)


class TestSemiringLaws(unittest.TestCase):
    def test_identities_and_annihilator(self) -> None:
        p = minimize_antichain([0b011, 0b100])
        self.assertEqual(semiring_add(p, ZERO)[0], p)
        self.assertEqual(semiring_add(ZERO, p)[0], p)
        self.assertEqual(semiring_mul(p, ONE)[0], p)
        self.assertEqual(semiring_mul(ONE, p)[0], p)
        self.assertEqual(semiring_mul(p, ZERO)[0], ZERO)
        self.assertEqual(semiring_add(p, ONE)[0], ONE)

    def test_randomized_absorptive_semiring_laws(self) -> None:
        rng = random.Random(1337)
        for _ in range(250):
            a = _rand_poly(rng)
            b = _rand_poly(rng)
            c = _rand_poly(rng)
            # Commutativity
            self.assertEqual(semiring_add(a, b)[0], semiring_add(b, a)[0])
            self.assertEqual(semiring_mul(a, b)[0], semiring_mul(b, a)[0])
            # Associativity
            self.assertEqual(
                semiring_add(semiring_add(a, b)[0], c)[0],
                semiring_add(a, semiring_add(b, c)[0])[0],
            )
            self.assertEqual(
                semiring_mul(semiring_mul(a, b)[0], c)[0],
                semiring_mul(a, semiring_mul(b, c)[0])[0],
            )
            # Distributivity
            lhs = semiring_mul(a, semiring_add(b, c)[0])[0]
            rhs = semiring_add(semiring_mul(a, b)[0], semiring_mul(a, c)[0])[0]
            self.assertEqual(lhs, rhs)
            # Idempotence of + and absorption: a + (a * b) == a
            self.assertEqual(semiring_add(a, a)[0], a)
            self.assertEqual(semiring_add(a, semiring_mul(a, b)[0])[0], a)

    def test_nogood_and_valuations(self) -> None:
        # 0: untrusted/public, 1: verified/public, 2: verified/secret
        integrities = [int(Integrity.UNTRUSTED), int(Integrity.VERIFIED_TOOL), int(Integrity.VERIFIED_TOOL)]
        confs = [int(Confidentiality.PUBLIC), int(Confidentiality.PUBLIC), int(Confidentiality.SECRET)]
        costs = [1.0, 2.0, 0.5]
        confs_prob = [0.6, 0.8, 0.9]

        poly = minimize_antichain([0b001, 0b010, 0b110, 0b100])
        # 0b110 is subsumed by 0b010 and 0b100
        self.assertEqual(poly, (0b001, 0b010, 0b100))

        self.assertTrue(evaluate_boolean(poly, 0b111, nogoods=[]))
        self.assertFalse(evaluate_boolean(poly, 0b000, nogoods=[]))
        self.assertFalse(evaluate_boolean(poly, 0b010, nogoods=[0b010]))

        # Lattice label of conjunction joins weakest integrity & highest confidentiality
        lbl = evaluate_label(0b101, integrities, confs)
        self.assertEqual(lbl.integrity, Integrity.UNTRUSTED)
        self.assertEqual(lbl.confidentiality, Confidentiality.SECRET)

        w = find_best_witness(
            poly,
            0b111,
            [],
            integrities,
            confs,
            costs,
            min_integrity=Integrity.VERIFIED_TOOL,
            max_confidentiality=Confidentiality.INTERNAL,
        )
        self.assertIsNotNone(w)
        assert w is not None
        self.assertEqual(w[0], 0b010)
        self.assertAlmostEqual(evaluate_min_cost(poly, 0b111, [], costs) or 0.0, 0.5)
        self.assertAlmostEqual(evaluate_confidence_noisy_or((0b010,), 0b111, [], confs_prob), 0.8)


if __name__ == "__main__":
    unittest.main()
