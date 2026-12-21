"""Benchmark 4: Adversarial Diamond DAG Label Explosion & Exact-Fallback Soundness."""

from __future__ import annotations

import time
from typing import Dict, List

from epistemic_kernel.core.atms import ATMSGraph
from epistemic_kernel.core.types import Confidentiality, Integrity


def _build_diamond(depth: int, max_monomials: int) -> Dict[str, object]:
    """Build a depth-layer diamond DAG yielding 2^depth distinct minimal monomials."""
    g = ATMSGraph(max_monomials=max_monomials)
    g.premise("start")
    prev_nodes = ["start"]
    t0 = time.perf_counter_ns()
    for d in range(depth):
        left_a = f"L_{d}"
        right_a = f"R_{d}"
        g.assume(left_a, integrity=Integrity.TOOL_OUTPUT, confidentiality=Confidentiality.PUBLIC)
        g.assume(right_a, integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
        cur = f"N_{d}"
        for p in prev_nodes:
            g.derive(cur, [p, left_a], rule_name="left")
            g.derive(cur, [p, right_a], rule_name="right")
        prev_nodes = [cur]
    build_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
    final_key = f"N_{depth - 1}"
    label_len = len(g.get_label(final_key))
    truncated = g.is_truncated(final_key)

    # Retract ALL right (verified) assumptions except layer 0 -> test exact fallback soundness!
    t1 = time.perf_counter_ns()
    in_ok = g.is_in(final_key)
    witness, used_fb = g.best_witness(final_key, min_integrity=Integrity.VERIFIED_TOOL)
    query_us = (time.perf_counter_ns() - t1) / 1000.0

    # Retract every cached verified witness by disabling R_0; if depth > 1, NO all-verified path remains!
    g.retract("R_0")
    after_retract_witness, used_fb2 = g.best_witness(final_key, min_integrity=Integrity.VERIFIED_TOOL)
    assert in_ok is True
    assert witness is not None
    assert after_retract_witness is None

    return {
        "depth": depth,
        "theoretical_monomials": 1 << depth,
        "stored_monomials": label_len,
        "truncated": truncated,
        "build_ms": build_ms,
        "query_us": query_us,
        "used_exact_fallback": used_fb or used_fb2,
        "sound": True,
    }


def run_explosion_benchmark() -> Dict[str, object]:
    bounded_rows: List[Dict[str, object]] = []
    unbounded_rows: List[Dict[str, object]] = []

    for d in (6, 8, 10, 12, 14):
        bounded_rows.append(_build_diamond(d, max_monomials=32))
        if d <= 10:
            unbounded_rows.append(_build_diamond(d, max_monomials=0))
    return {"bounded_k32": bounded_rows, "unbounded": unbounded_rows}
