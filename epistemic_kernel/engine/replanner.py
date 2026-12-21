"""Reactive minimal-cut subgraph replanner for multi-step agent plans."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from ..core.types import ReplanCut
from .sharded import ShardedKernelEngine


@dataclass(frozen=True)
class PlanStep:
    """A single step in a reactive dependency-tracked execution plan."""

    step_id: str
    preconditions: Tuple[str, ...]
    executor: Callable[[], object]
    description: str = ""


@dataclass(frozen=True)
class ReplanExecutionReport:
    """Summary of initial execution or incremental repair after retraction."""

    recomputed_steps: Tuple[str, ...]
    preserved_steps: Tuple[str, ...]
    failed_steps: Tuple[str, ...]
    total_steps: int
    savings_ratio: float


class ReactiveReplanner:
    """Executes and incrementally repairs multi-step plans via ATMS minimal cuts.

    Every plan step `step_i` is registered as a derived plan node justified by its
    required precondition beliefs/assumptions. When an upstream assumption is
    retracted or contradicted, ONLY invalidated steps are marked dirty and
    recomputed — completed unaffected work is preserved verbatim.
    """

    def __init__(self, engine: ShardedKernelEngine, *, tenant: str = "default") -> None:
        self.engine = engine
        self.tenant = tenant
        self._steps: Dict[str, PlanStep] = {}
        self._order: List[str] = []
        self._results: Dict[str, object] = {}
        self._dirty: set[str] = set()
        self.last_cut: Optional[ReplanCut] = None
        self.total_step_executions = 0
        self.engine.subscribe(tenant, self._on_replan_cut)

    def _plan_key(self, step_id: str) -> str:
        return f"plan:{step_id}"

    def register_step(
        self,
        step_id: str,
        preconditions: Sequence[str],
        executor: Callable[[], object],
        *,
        description: str = "",
        depends_on_steps: Sequence[str] = (),
    ) -> None:
        """Register a reactive plan step backed by ATMS justification rules."""
        step = PlanStep(
            step_id=step_id,
            preconditions=tuple(preconditions),
            executor=executor,
            description=description,
        )
        self._steps[step_id] = step
        if step_id not in self._order:
            self._order.append(step_id)
        ants = list(preconditions) + [self._plan_key(s) for s in depends_on_steps]
        self.engine.derive(
            self._plan_key(step_id),
            ants,
            rule_name=f"step:{step_id}",
            is_plan=True,
            metadata={"description": description},
        )
        self._dirty.add(step_id)

    def _on_replan_cut(self, _tenant: str, cut: ReplanCut) -> None:
        self.last_cut = cut
        for pkey in cut.affected_plan_nodes:
            if pkey.startswith("plan:"):
                sid = pkey[len("plan:") :]
                if sid in self._steps:
                    self._dirty.add(sid)
                    self._results.pop(sid, None)

    def run_ready(self) -> ReplanExecutionReport:
        """Execute only dirty steps whose ATMS precondition label is currently IN."""
        recomputed: List[str] = []
        preserved: List[str] = []
        failed: List[str] = []

        for sid in self._order:
            pk = self._plan_key(sid)
            if not self.engine.is_in(pk, tenant=self.tenant):
                self._dirty.add(sid)
                self._results.pop(sid, None)
                failed.append(sid)
                continue
            if sid in self._dirty or sid not in self._results:
                self._results[sid] = self._steps[sid].executor()
                self._dirty.discard(sid)
                self.total_step_executions += 1
                recomputed.append(sid)
            else:
                preserved.append(sid)

        total = len(self._order)
        savings = (len(preserved) / total) if total > 0 else 0.0
        return ReplanExecutionReport(
            recomputed_steps=tuple(recomputed),
            preserved_steps=tuple(preserved),
            failed_steps=tuple(failed),
            total_steps=total,
            savings_ratio=savings,
        )

    def get_result(self, step_id: str) -> Optional[object]:
        return self._results.get(step_id)

    @property
    def dirty_steps(self) -> Tuple[str, ...]:
        return tuple(s for s in self._order if s in self._dirty)
