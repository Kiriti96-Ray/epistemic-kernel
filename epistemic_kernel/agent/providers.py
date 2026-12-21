"""Zero-dependency LLM provider protocol and adapters (Mock, OpenAI-compatible, Ollama)."""

from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Protocol


@dataclass(frozen=True)
class AgentProposal:
    """Structured action/belief proposal emitted by an LLM provider."""

    belief_key: str
    action: Optional[str] = None
    action_args: Optional[Dict[str, object]] = None
    support_keys: tuple[str, ...] = ()
    reasoning: str = ""
    tokens_used: int = 0


class LLMProvider(Protocol):
    """Protocol implemented by any model adapter plugging into EpistemicAgent."""

    def propose(self, goal: str, context: Dict[str, object]) -> AgentProposal:
        ...


class CallableLLM:
    """Wrap any Python callable as an LLMProvider."""

    def __init__(self, fn: Callable[[str, Dict[str, object]], AgentProposal]) -> None:
        self._fn = fn

    def propose(self, goal: str, context: Dict[str, object]) -> AgentProposal:
        return self._fn(goal, context)


class DeterministicMockLLM:
    """Deterministic zero-key provider for reproducible tests and benchmarks."""

    def __init__(self, script: List[AgentProposal]) -> None:
        self._script = list(script)
        self._idx = 0
        self.calls = 0

    def propose(self, goal: str, context: Dict[str, object]) -> AgentProposal:
        self.calls += 1
        if self._idx < len(self._script):
            p = self._script[self._idx]
            self._idx += 1
            return p
        return AgentProposal(belief_key=f"goal:{goal}:done", reasoning="No further proposals.")


class OpenAICompatibleLLM:
    """Minimal stdlib HTTP adapter for OpenAI / vLLM / Together / compatible endpoints."""

    def __init__(
        self,
        model: str = "gpt-4o-mini",
        *,
        base_url: str = "https://api.openai.com/v1",
        api_key: Optional[str] = None,
        timeout_s: float = 30.0,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "")
        self.timeout_s = timeout_s

    def propose(self, goal: str, context: Dict[str, object]) -> AgentProposal:
        prompt = (
            "Respond with strict JSON having keys: belief_key, action (or null), "
            "action_args (object or null), support_keys (list of strings), reasoning.\n"
            f"Goal: {goal}\nContext: {json.dumps(context)}"
        )
        body = json.dumps(
            {
                "model": self.model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
            }
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions", data=body, headers=headers, method="POST"
        )
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        content = raw["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        usage = raw.get("usage", {})
        return AgentProposal(
            belief_key=str(parsed["belief_key"]),
            action=parsed.get("action"),
            action_args=parsed.get("action_args"),
            support_keys=tuple(parsed.get("support_keys", [])),
            reasoning=str(parsed.get("reasoning", "")),
            tokens_used=int(usage.get("total_tokens", 0)),
        )


class OllamaLLM(OpenAICompatibleLLM):
    """Convenience adapter for local Ollama OpenAI-compatible servers."""

    def __init__(self, model: str = "llama3.1", *, base_url: str = "http://127.0.0.1:11434/v1") -> None:
        super().__init__(model=model, base_url=base_url, api_key="ollama")
