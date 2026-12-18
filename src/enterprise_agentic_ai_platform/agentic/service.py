from dataclasses import dataclass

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
        request = AgentInput(query=query, tenant_id=tenant_id)
        state = self._graph.invoke(request, config={"recursion_limit": 5})
        return AgentResult(
            answer=state["answer"],
            route=state["route"],
            evidence=tuple(item["source"] for item in state["evidence"]),
            tool_calls=state["tool_calls"],
            error=state["error"],
        )
