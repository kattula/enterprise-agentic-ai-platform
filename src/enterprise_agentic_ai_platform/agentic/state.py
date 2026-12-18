from typing import Literal, TypedDict

from ..core.guardrails import check_query
from ..ingestion.storage.local import validate_tenant_id
from ..rag.service import Citation

type Route = Literal["direct", "search"]


class AgentInput(TypedDict):
    query: str
    tenant_id: str


class Evidence(TypedDict):
    text: str
    source: Citation


class AgentState(AgentInput, total=False):
    route: Route
    evidence: list[Evidence]
    answer: str
    tool_calls: int
    error: Literal["retrieval_failed"] | None


def validate_input(request: AgentInput) -> str:
    tenant = request.get("tenant_id")
    if not isinstance(tenant, str):
        raise ValueError("Missing tenant identifier")
    validate_tenant_id(tenant)
    query = request.get("query")
    if not isinstance(query, str) or len(query) > 4096 or not query.strip():
        raise ValueError("Expected a nonblank query of at most 4096 characters")
    check_query(query)
    return query.strip()
