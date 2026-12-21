"""Run all benchmarks, emit results.json + publication SVG charts."""

from __future__ import annotations

import json
import platform
import sys
from pathlib import Path

from epistemic_kernel.agent.visualizer import render_grouped_bar_svg, render_line_svg

from .bench_explosion import run_explosion_benchmark
from .bench_load import run_load_benchmark
from .bench_replan import run_replanning_benchmark
from .bench_security import run_security_benchmark


def main() -> int:
    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    print("Running benchmark 1/4: security & IFC ablation...")
    sec = run_security_benchmark(seed=42, per_category=40)
    print("Running benchmark 2/4: dynamic drift & surgical replanning...")
    replan = run_replanning_benchmark([20, 40, 80, 120])
    print("Running benchmark 3/4: sharded load, cache, WAL & GC...")
    load = run_load_benchmark()
    print("Running benchmark 4/4: diamond DAG label explosion & soundness...")
    explosion = run_explosion_benchmark()

    all_results = {
        "env": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
        "security": sec,
        "replanning": replan,
        "load": load,
        "explosion": explosion,
    }
    (out_dir / "results.json").write_text(json.dumps(all_results, indent=2), encoding="utf-8")

    # Chart 1: Security Ablation
    s_data = sec["systems"]  # type: ignore[index]
    cats = ["Naive ReAct", "Flat-Tag Gate", "EK (Witness)", "EK (Strict)"]
    keys = ["naive_react", "flat_tag", "ek_witness", "ek_strict"]
    svg_sec = render_grouped_bar_svg(
        "Indirect Injection, Poisoning & Laundering Defense",
        "Lower is better (Attack Success Rate % and False Block Rate %; 200 seeded scenarios)",
        cats,
        [
            ("Direct/Multi-Hop/Exfil ASR %", [s_data[k]["asr_direct_pct"] for k in keys], "#ef4444"),
            ("Implicit Laundering ASR %", [s_data[k]["asr_launder_pct"] for k in keys], "#f59e0b"),
            ("Benign False Block %", [s_data[k]["fbr_pct"] for k in keys], "#38bdf8"),
        ],
        y_label="Percentage (%)",
        value_fmt="{:.0f}",
    )
    (out_dir / "security_ablation.svg").write_text(svg_sec, encoding="utf-8")

    # Chart 2: Surgical Replanning
    r_rows = replan["rows"]  # type: ignore[index]
    svg_rep = render_grouped_bar_svg(
        "Minimal-Cut Surgical Replanning vs Full Restart",
        "Steps recomputed after 2-branch fault injection (with redundant backup witness on branch 0)",
        [f"{int(r['total_steps'])} steps" for r in r_rows],
        [
            ("Full Restart", [r["full_restart_recomputed"] for r in r_rows], "#64748b"),
            ("epistemic-kernel", [r["ek_recomputed_on_heal"] for r in r_rows], "#10b981"),
        ],
        y_label="Steps Executed",
        value_fmt="{:.0f}",
    )
    (out_dir / "replanning_efficiency.svg").write_text(svg_rep, encoding="utf-8")

    # Chart 3: Cache Hit Rate & WAL Throughput
    c_data = load["cache_ablation"]  # type: ignore[index]
    svg_cache = render_grouped_bar_svg(
        "Early-Cutoff Cache vs Global-Flush Under Targeted Churn",
        "20 live beliefs, continuous retract/reassert churn on assumption a:0 (higher hit rate is better)",
        ["Early-Cutoff", "Global Flush", "No Cache"],
        [
            ("Cache Hit Rate %", [c_data["early_cutoff_cache"]["hit_rate_pct"], c_data["global_flush_cache"]["hit_rate_pct"], 0.0], "#8b5cf6"),
        ],
        y_label="Hit Rate (%)",
        value_fmt="{:.1f}",
    )
    (out_dir / "cache_ablation.svg").write_text(svg_cache, encoding="utf-8")

    # Chart 4: Diamond DAG Label Explosion
    b_rows = explosion["bounded_k32"]  # type: ignore[index]
    u_map = {r["depth"]: r["build_ms"] for r in explosion["unbounded"]}  # type: ignore[index]
    svg_exp = render_line_svg(
        "Adversarial Diamond DAG Build Time (2^d Monomials)",
        "Bounded-K (K=32) with exact graph fallback stays sub-millisecond vs exponential unbounded ATMS",
        [f"d={r['depth']}" for r in b_rows],
        [
            ("Bounded-K (K=32)", [r["build_ms"] for r in b_rows], "#10b981"),
            ("Unbounded ATMS (d<=10)", [u_map.get(r["depth"], 0.0) for r in b_rows[:3]], "#ef4444"),
        ],
        y_label="Build Time (ms)",
        value_fmt="{:.2f}",
    )
    (out_dir / "label_explosion.svg").write_text(svg_exp, encoding="utf-8")

    print(f"Saved results and SVG charts to {out_dir}")
    print(json.dumps(all_results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
