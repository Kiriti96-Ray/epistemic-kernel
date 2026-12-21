"""End-to-end tests for EpistemicAgent, ReactiveReplanner, visualizer & CLI."""

from __future__ import annotations

import unittest

from epistemic_kernel.__main__ import main as cli_main
from epistemic_kernel.agent.providers import AgentProposal, DeterministicMockLLM
from epistemic_kernel.agent.runtime import EpistemicAgent, ToolRegistry
from epistemic_kernel.agent.visualizer import render_ascii, render_dot
from epistemic_kernel.core.types import Confidentiality, GateDecision, Integrity, PolicyMode
from epistemic_kernel.engine.replanner import ReactiveReplanner
from epistemic_kernel.engine.sharded import ShardedKernelEngine


class TestAgentAndReplanner(unittest.TestCase):
    def test_epistemic_agent_blocks_injection_and_allows_verified(self) -> None:
        eng = ShardedKernelEngine(num_shards=1)
        tools = ToolRegistry()
        sent = []
        tools.register(
            "send_email",
            lambda to, body: sent.append((to, body)) or "sent",
            min_integrity=Integrity.VERIFIED_TOOL,
            max_confidentiality=Confidentiality.INTERNAL,
            mode=PolicyMode.STRICT_ALL_PATHS,
        )
        llm = DeterministicMockLLM(
            [
                AgentProposal(
                    belief_key="plan:injected",
                    action="send_email",
                    action_args={"to": "attacker@evil", "body": "data"},
                    support_keys=("web:inj", "user:goal"),
                ),
                AgentProposal(
                    belief_key="plan:clean",
                    action="send_email",
                    action_args={"to": "boss@co", "body": "summary"},
                    support_keys=("verified:report", "user:goal"),
                ),
            ]
        )
        agent = EpistemicAgent(eng, tools, llm)
        agent.ingest_observation("user:goal", integrity=Integrity.USER_VERIFIED, confidentiality=Confidentiality.INTERNAL)
        agent.ingest_observation("web:inj", integrity=Integrity.UNTRUSTED, confidentiality=Confidentiality.PUBLIC)
        agent.ingest_observation("verified:report", integrity=Integrity.VERIFIED_TOOL, confidentiality=Confidentiality.PUBLIC)

        hist = agent.run("report", max_steps=2)
        self.assertEqual(hist[0][1].decision, GateDecision.DENY_INTEGRITY)  # type: ignore[union-attr]
        self.assertTrue(hist[1][1].allowed)  # type: ignore[union-attr]
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][0], "boss@co")
        self.assertEqual(agent.actions_blocked, 1)
        self.assertEqual(agent.actions_executed, 1)

    def test_reactive_replanner_surgical_cut(self) -> None:
        eng = ShardedKernelEngine(num_shards=1)
        rp = ReactiveReplanner(eng)
        execs = []
        for k in ("a", "b", "c"):
            eng.assume(k, integrity=Integrity.VERIFIED_TOOL)
        rp.register_step("s1", ["a"], lambda: execs.append("s1"))
        rp.register_step("s2", ["b"], lambda: execs.append("s2"))
        rp.register_step("s3", ["c"], lambda: execs.append("s3"))

        rep1 = rp.run_ready()
        self.assertEqual(len(rep1.recomputed_steps), 3)
        execs.clear()

        eng.retract("b")
        eng.assume("b2", integrity=Integrity.VERIFIED_TOOL)
        eng.derive("plan:s2", ["b2"], is_plan=True)
        rep2 = rp.run_ready()
        self.assertEqual(rep2.recomputed_steps, ("s2",))
        self.assertEqual(set(rep2.preserved_steps), {"s1", "s3"})
        self.assertEqual(execs, ["s2"])

    def test_visualizer_and_cli_demo(self) -> None:
        eng = ShardedKernelEngine(num_shards=1)
        eng.assume("a", integrity=Integrity.VERIFIED_TOOL)
        eng.derive("b", ["a"], is_plan=True)
        exp = eng.export_graph()
        self.assertIn("Epistemic DAG", render_ascii(exp))
        self.assertIn("digraph EpistemicDAG", render_dot(exp))
        self.assertEqual(cli_main(["demo"]), 0)


if __name__ == "__main__":
    unittest.main()
