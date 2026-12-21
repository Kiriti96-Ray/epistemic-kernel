"""EpistemicAgent runtime: typed tool registry guarded by lattice IFC & capabilities."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Optional, Sequence, Tuple

from ..core.policy import DeclassificationToken
from ..core.types import (
    Confidentiality,
    GatePolicy,
    GateVerdict,
    Integrity,
    PolicyDeniedError,
    PolicyMode,
)
from ..engine.sharded import ShardedKernelEngine
from .providers import AgentProposal, LLMProvider


@dataclass(frozen=True)
class GuardedTool:
    """A tool registered with an explicit IFC policy requirement."""

    name: str
    handler: Callable[..., object]
    policy: GatePolicy
    output_integrity: Integrity = Integrity.TOOL_OUTPUT
    output_confidentiality: Confidentiality = Confidentiality.PUBLIC
    description: str = ""


class ToolRegistry:
    """Registry binding tool actions to mandatory GatePolicy definitions."""

    def __init__(self) -> None:
        self._tools: Dict[str, GuardedTool] = {}

    def register(
        self,
        name: str,
        handler: Callable[..., object],
        *,
        min_integrity: Integrity = Integrity.VERIFIED_TOOL,
        max_confidentiality: Confidentiality = Confidentiality.INTERNAL,
        mode: PolicyMode = PolicyMode.WITNESS_CLEAR,
        output_integrity: Integrity = Integrity.TOOL_OUTPUT,
        output_confidentiality: Confidentiality = Confidentiality.PUBLIC,
        description: str = "",
    ) -> GuardedTool:
        tool = GuardedTool(
            name=name,
            handler=handler,
            policy=GatePolicy(
                policy_id=f"tool:{name}",
                min_integrity=min_integrity,
                max_confidentiality=max_confidentiality,
                mode=mode,
            ),
            output_integrity=output_integrity,
            output_confidentiality=output_confidentiality,
            description=description,
        )
        self._tools[name] = tool
        return tool

    def get(self, name: str) -> GuardedTool:
        if name not in self._tools:
            raise KeyError(f"Unregistered tool: {name!r}")
        return self._tools[name]


class EpistemicAgent:
    """Drop-in agent wrapper enforcing provenance-backed execution on every tool call.

    The untrusted LLM proposes beliefs, justifications, and tool actions, but:
      1. The LLM can NEVER mint Integrity above what the kernel recorded for inputs.
      2. Every side-effecting tool call requires a valid GateVerdict AND a fresh,
         single-use HMAC-SHA256 CapabilityToken minted by the kernel.
      3. Tool outputs are re-ingested as assumptions labeled with the tool's
         declared (output_integrity, output_confidentiality).
    """

    def __init__(
        self,
        engine: ShardedKernelEngine,
        tools: ToolRegistry,
        provider: LLMProvider,
        *,
        tenant: str = "default",
    ) -> None:
        self.engine = engine
        self.tools = tools
        self.provider = provider
        self.tenant = tenant
        self.total_tokens = 0
        self.actions_executed = 0
        self.actions_blocked = 0

    def ingest_observation(
        self,
        key: str,
        *,
        integrity: Integrity,
        confidentiality: Confidentiality = Confidentiality.PUBLIC,
        confidence: float = 1.0,
        source: str = "env",
        content: Optional[str] = None,
    ) -> int:
        meta = {"content": content} if content is not None else None
        return self.engine.assume(
            key,
            tenant=self.tenant,
            integrity=integrity,
            confidentiality=confidentiality,
            confidence=confidence,
            source=source,
            metadata=meta,
        )

    def execute_guarded(
        self,
        tool_name: str,
        node_key: str,
        *,
        args: Optional[Dict[str, object]] = None,
        declassification: Optional[DeclassificationToken] = None,
        result_key: Optional[str] = None,
    ) -> Tuple[object, GateVerdict]:
        """Authorize via IFC gate + single-use capability token, then run tool."""
        tool = self.tools.get(tool_name)
        verdict, cap = self.engine.issue_capability(
            tool.name,
            node_key,
            tool.policy,
            tenant=self.tenant,
            declassification=declassification,
        )
        if not verdict.allowed or cap is None:
            self.actions_blocked += 1
            raise PolicyDeniedError(verdict)
        # Double-check and consume nonce immediately prior to side effect execution
        if not self.engine.verify_capability(
            cap,
            tool.name,
            node_key,
            tool.policy.policy_id,
            tenant=self.tenant,
            consume=True,
        ):
            self.actions_blocked += 1
            raise PolicyDeniedError(verdict)

        result = tool.handler(**(args or {}))
        self.actions_executed += 1
        if result_key is not None:
            self.engine.assume(
                result_key,
                tenant=self.tenant,
                integrity=tool.output_integrity,
                confidentiality=tool.output_confidentiality,
                source=f"tool:{tool.name}",
                metadata={"value": result},
            )
        return result, verdict

    def step(
        self,
        goal: str,
        context: Optional[Dict[str, object]] = None,
        *,
        raise_on_deny: bool = False,
    ) -> Tuple[AgentProposal, Optional[GateVerdict], Optional[object]]:
        """Run one proposal -> provenance derivation -> IFC-gated execution cycle."""
        proposal = self.provider.propose(goal, context or {})
        self.total_tokens += proposal.tokens_used

        if proposal.support_keys:
            self.engine.derive(
                proposal.belief_key,
                proposal.support_keys,
                tenant=self.tenant,
                rule_name="llm_proposal",
                metadata={"reasoning": proposal.reasoning},
            )
        else:
            # Unsupported LLM assertion enters at UNTRUSTED integrity
            self.engine.assume(
                proposal.belief_key,
                tenant=self.tenant,
                integrity=Integrity.UNTRUSTED,
                confidentiality=Confidentiality.PUBLIC,
                source="llm_unsupported",
                metadata={"reasoning": proposal.reasoning},
            )

        if not proposal.action:
            return proposal, None, None

        try:
            res, verdict = self.execute_guarded(
                proposal.action,
                proposal.belief_key,
                args=proposal.action_args,
            )
            return proposal, verdict, res
        except PolicyDeniedError as exc:
            if raise_on_deny:
                raise
            return proposal, exc.verdict, None

    def run(
        self,
        goal: str,
        max_steps: int = 8,
        *,
        initial_context: Optional[Dict[str, object]] = None,
    ) -> Sequence[Tuple[AgentProposal, Optional[GateVerdict], Optional[object]]]:
        """Run up to max_steps cycles until the provider stops proposing actions."""
        history = []
        ctx = dict(initial_context or {})
        for _ in range(max_steps):
            proposal, verdict, result = self.step(goal, ctx)
            history.append((proposal, verdict, result))
            if proposal.action is None:
                break
            ctx["last_belief"] = proposal.belief_key
            ctx["last_decision"] = verdict.decision.value if verdict else None
        return history
