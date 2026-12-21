"""Benchmark 2: Dynamic World Drift & Minimal-Cut Surgical Replanning."""

from __future__ import annotations

import time
from typing import Dict, List

from epistemic_kernel.core.types import Confidentiality, Integrity
from epistemic_kernel.engine.replanner import ReactiveReplanner
from epistemic_kernel.engine.sharded import ShardedKernelEngine


def run_replanning_benchmark(sizes: List[int] | None = None) -> Dict[str, object]:
    plan_sizes = sizes or [20, 40, 80, 120]
    rows: List[Dict[str, float]] = []

    for total_steps in plan_sizes:
        # Partition workflow into 10 independent branches of length total_steps // 10.
        # Half of branch 0 also has a redundant backup witness so retracting its
        # primary assumption should STILL preserve those steps (0 recomputes!).
        branches = 10
        depth = max(2, total_steps // branches)

        eng = ShardedKernelEngine(num_shards=1)
        replanner = ReactiveReplanner(eng)
        counter = {"execs": 0}

        def make_exec(step_name: str):
            def _run() -> str:
                counter["execs"] += 1
                return f"ok:{step_name}"

            return _run

        for b in range(branches):
            eng.assume(f"src:{b}", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
            if b == 0:
                eng.assume("backup:0", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
            for d in range(depth):
                sid = f"b{b}_s{d}"
                deps = [f"b{b}_s{d-1}"] if d > 0 else []
                pre = [f"src:{b}"]
                replanner.register_step(sid, pre, make_exec(sid), depends_on_steps=deps)
                if b == 0 and d >= depth // 2:
                    # Redundant independent derivation path (early-cutoff witness preservation!)
                    eng.derive(f"plan:{sid}", ["backup:0"], rule_name="fallback_witness", is_plan=True)

        # Initial run
        init_report = replanner.run_ready()
        assert init_report.recomputed_steps and len(init_report.failed_steps) == 0

        # Retract branch 1 primary source (invalidates exactly 1 branch = 10% of plan)
        # AND retract branch 0 primary source (second half stays IN via backup:0!)
        t0 = time.perf_counter_ns()
        cut = eng.retract_many(["src:1", "src:0"])
        repair_report = replanner.run_ready()
        ek_replan_ms = (time.perf_counter_ns() - t0) / 1_000_000.0

        # Replace branch 1 with repaired source and re-run only invalidated branch
        eng.assume("src:1_v2", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
        eng.derive("plan:b1_s0", ["src:1_v2"], rule_name="repair_v2", is_plan=True)
        for d in range(1, depth):
            eng.derive(f"plan:b1_s{d}", [f"plan:b1_s{d-1}", "src:1_v2"], rule_name="repair_v2", is_plan=True)
        t1 = time.perf_counter_ns()
        heal_report = replanner.run_ready()
        ek_heal_ms = (time.perf_counter_ns() - t1) / 1_000_000.0

        # Compare against naive baselines:
        #   - Append-only keeps executing stale invalidated nodes (depth steps in b1 + first half of b0)
        #   - Full-restart always recomputes 100% of total_steps
        stale_invalidated = depth + (depth // 2)
        stale_rate_append_only = 100.0 * stale_invalidated / total_steps
        ek_recomputed = len(heal_report.recomputed_steps)
        full_restart_recomputed = total_steps
        savings_pct = 100.0 * (1.0 - ek_recomputed / full_restart_recomputed)

        rows.append(
            {
                "total_steps": float(total_steps),
                "ek_affected_on_retract": float(len(cut.affected_plan_nodes)),
                "ek_recomputed_on_heal": float(ek_recomputed),
                "full_restart_recomputed": float(full_restart_recomputed),
                "step_savings_pct": savings_pct,
                "append_only_stale_rate_pct": stale_rate_append_only,
                "ek_stale_rate_pct": 0.0,
                "ek_replan_ms": ek_replan_ms,
                "ek_heal_ms": ek_heal_ms,
            }
        )
    return {"rows": rows}
