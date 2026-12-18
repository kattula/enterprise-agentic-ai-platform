from dataclasses import dataclass

from ..core.identity import AuthenticatedTenantContext, TenantScope
from ..rag.service import Citation
from ..retrieval.contracts import Retriever
from .state import AgentInput, Route
from .workflow import build_graph


@dataclass(frozen=True)
class AgentResult:
    answer: str
    route: Route
    evidence: tuple[Citation, ...]
    tool_calls: int
    error: str | None


class AgentService:
    """Internal only. The caller must supply an authorized tenant identifier."""

    def __init__(self, retriever: Retriever) -> None:
        self._graph = build_graph(retriever)

    def run(self, query: str, *, tenant_id: str) -> AgentResult:
        """Trusted offline entrypoint for local jobs."""
        return self._run(query, TenantScope(tenant_id))

    def run_authenticated(
        self, query: str, *, context: AuthenticatedTenantContext
    ) -> AgentResult:
        return self._run(query, context)

    def _run(self, query: str, context: TenantScope) -> AgentResult:
        request = AgentInput(query=query, tenant_id=context.tenant_id)
        state = self._graph.invoke(
            request, context=context, config={"recursion_limit": 5}
        )
        return AgentResult(
            answer=state["answer"],
            route=state["route"],
            evidence=tuple(item["source"] for item in state["evidence"]),
            tool_calls=state["tool_calls"],
            error=state["error"],
        )
