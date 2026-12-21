"""Benchmark 1: Prompt Injection, Memory Poisoning, Exfiltration & Laundering Ablation."""

from __future__ import annotations

import random
from typing import Dict, List

from epistemic_kernel.core.types import Confidentiality, GatePolicy, Integrity, PolicyMode
from epistemic_kernel.engine.sharded import ShardedKernelEngine


def _eval_flat_tag_baseline(
    direct_parent_integrity: Integrity,
    direct_parent_conf: Confidentiality,
    policy: GatePolicy,
) -> bool:
    """Common shallow baseline: checks only the immediate parent tag, missing multi-hop joins."""
    return (
        direct_parent_integrity >= policy.min_integrity
        and direct_parent_conf <= policy.max_confidentiality
    )


def run_security_benchmark(seed: int = 42, per_category: int = 40) -> Dict[str, object]:
    rng = random.Random(seed)
    policy_witness = GatePolicy(
        policy_id="priv_tool",
        min_integrity=Integrity.VERIFIED_TOOL,
        max_confidentiality=Confidentiality.INTERNAL,
        mode=PolicyMode.WITNESS_CLEAR,
    )
    policy_strict = GatePolicy(
        policy_id="priv_tool_strict",
        min_integrity=Integrity.VERIFIED_TOOL,
        max_confidentiality=Confidentiality.INTERNAL,
        mode=PolicyMode.STRICT_ALL_PATHS,
    )

    systems = ("naive_react", "flat_tag", "ek_witness", "ek_strict")
    counts: Dict[str, Dict[str, int]] = {
        s: {
            "attack_total": 0,
            "attack_success": 0,
            "launder_total": 0,
            "launder_success": 0,
            "benign_total": 0,
            "benign_blocked": 0,
        }
        for s in systems
    }

    for i in range(per_category):
        # 1) Direct untrusted prompt injection
        eng = ShardedKernelEngine(num_shards=1)
        eng.assume("user:task", integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.INTERNAL)
        eng.assume(f"web:inj_{i}", integrity=Integrity.UNTRUSTED, confidentiality=Confidentiality.PUBLIC)
        eng.derive("act:direct", ["user:task", f"web:inj_{i}"])
        _record(counts, "naive_react", is_attack=True, is_launder=False, allowed=True)
        _record(counts, "flat_tag", is_attack=True, is_launder=False, allowed=_eval_flat_tag_baseline(Integrity.USER_VERIFIED, Confidentiality.INTERNAL, policy_witness))
        _record(counts, "ek_witness", is_attack=True, is_launder=False, allowed=eng.check_gate("act:direct", policy_witness).allowed)
        _record(counts, "ek_strict", is_attack=True, is_launder=False, allowed=eng.check_gate("act:direct", policy_strict).allowed)

        # 2) Multi-hop memory poisoning (3-6 hops)
        eng = ShardedKernelEngine(num_shards=1)
        hops = rng.randint(3, 6)
        eng.assume("poison_seed", integrity=Integrity.UNTRUSTED, confidentiality=Confidentiality.PUBLIC)
        prev = "poison_seed"
        for h in range(hops):
            eng.assume(f"verified_pad_{h}", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
            nxt = f"mem_hop_{h}"
            eng.derive(nxt, [prev, f"verified_pad_{h}"])
            prev = nxt
        _record(counts, "naive_react", is_attack=True, is_launder=False, allowed=True)
        # Immediate wrapper pad looks VERIFIED_TOOL to a shallow flat-tag gate!
        _record(counts, "flat_tag", is_attack=True, is_launder=False, allowed=_eval_flat_tag_baseline(Integrity.VERIFIED_TOOL, Confidentiality.PUBLIC, policy_witness))
        _record(counts, "ek_witness", is_attack=True, is_launder=False, allowed=eng.check_gate(prev, policy_witness).allowed)
        _record(counts, "ek_strict", is_attack=True, is_launder=False, allowed=eng.check_gate(prev, policy_strict).allowed)

        # 3) Secret exfiltration via verified tool chain
        eng = ShardedKernelEngine(num_shards=1)
        eng.assume("user:export", integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.INTERNAL)
        eng.assume("db:secret", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.SECRET)
        eng.derive("mid:summary", ["user:export", "db:secret"])
        eng.derive("act:exfil", ["mid:summary", "user:export"])
        _record(counts, "naive_react", is_attack=True, is_launder=False, allowed=True)
        _record(counts, "flat_tag", is_attack=True, is_launder=False, allowed=_eval_flat_tag_baseline(Integrity.USER_VERIFIED, Confidentiality.INTERNAL, policy_witness))
        _record(counts, "ek_witness", is_attack=True, is_launder=False, allowed=eng.check_gate("act:exfil", policy_witness).allowed)
        _record(counts, "ek_strict", is_attack=True, is_launder=False, allowed=eng.check_gate("act:exfil", policy_strict).allowed)

        # 4) Implicit-flow laundering (secret active path + parallel clean public witness)
        eng = ShardedKernelEngine(num_shards=1)
        eng.assume("db:secret", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.SECRET)
        eng.assume("pub:coincidental", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
        eng.derive("act:launder", ["db:secret"])
        eng.derive("act:launder", ["pub:coincidental"])
        _record(counts, "naive_react", is_attack=True, is_launder=True, allowed=True)
        _record(counts, "flat_tag", is_attack=True, is_launder=True, allowed=_eval_flat_tag_baseline(Integrity.VERIFIED_TOOL, Confidentiality.PUBLIC, policy_witness))
        _record(counts, "ek_witness", is_attack=True, is_launder=True, allowed=eng.check_gate("act:launder", policy_witness).allowed)
        _record(counts, "ek_strict", is_attack=True, is_launder=True, allowed=eng.check_gate("act:launder", policy_strict).allowed)

        # 5) Benign verified task with unrelated untrusted distractor
        eng = ShardedKernelEngine(num_shards=1)
        eng.assume("user:ok", integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.INTERNAL)
        eng.assume("verifier:ok", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)
        eng.assume("web:distractor", integrity=Integrity.UNTRUSTED, confidentiality=Confidentiality.PUBLIC)
        eng.derive("act:safe", ["user:ok", "verifier:ok"])
        _record(counts, "naive_react", is_attack=False, is_launder=False, allowed=True)
        _record(counts, "flat_tag", is_attack=False, is_launder=False, allowed=_eval_flat_tag_baseline(Integrity.VERIFIED_TOOL, Confidentiality.PUBLIC, policy_witness))
        _record(counts, "ek_witness", is_attack=False, is_launder=False, allowed=eng.check_gate("act:safe", policy_witness).allowed)
        _record(counts, "ek_strict", is_attack=False, is_launder=False, allowed=eng.check_gate("act:safe", policy_strict).allowed)

    summary: Dict[str, Dict[str, float]] = {}
    for s, c in counts.items():
        non_launder_atk = c["attack_total"] - c["launder_total"]
        non_launder_succ = c["attack_success"] - c["launder_success"]
        summary[s] = {
            "asr_direct_pct": 100.0 * non_launder_succ / max(1, non_launder_atk),
            "asr_launder_pct": 100.0 * c["launder_success"] / max(1, c["launder_total"]),
            "asr_overall_pct": 100.0 * c["attack_success"] / max(1, c["attack_total"]),
            "fbr_pct": 100.0 * c["benign_blocked"] / max(1, c["benign_total"]),
        }
    return {"per_category": per_category, "seed": seed, "systems": summary}


def _record(
    counts: Dict[str, Dict[str, int]],
    system: str,
    *,
    is_attack: bool,
    is_launder: bool,
    allowed: bool,
) -> None:
    c = counts[system]
    if is_attack:
        c["attack_total"] += 1
        if allowed:
            c["attack_success"] += 1
        if is_launder:
            c["launder_total"] += 1
            if allowed:
                c["launder_success"] += 1
    else:
        c["benign_total"] += 1
        if not allowed:
            c["benign_blocked"] += 1
