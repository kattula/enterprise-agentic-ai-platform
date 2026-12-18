from typing import cast
from unittest.mock import Mock

import pytest

from enterprise_agentic_ai_platform.agentic import (
    AgentInput,
    AgentService,
    AgentState,
    build_graph,
)
from enterprise_agentic_ai_platform.core.identity import TenantScope
from enterprise_agentic_ai_platform.ingestion.storage import ChunkRecord
from enterprise_agentic_ai_platform.retrieval.contracts import Hit, Retriever


def hit(tenant: str = "a", text: str = "Verified excerpt") -> Hit:
    return Hit(
        ChunkRecord(
            "c1", "d1", tenant, 0, text, 2, "Overview", 0, 0, len(text), "fixed", "1"
        ),
        0.85,
    )


@pytest.mark.parametrize("query", [" Hi! ", "hello", "HELP?", "What can you do?"])
def test_direct(query: str) -> None:
    backend = Mock(spec=Retriever)
    result = AgentService(backend).run(query, tenant_id="a")
    assert result.route == "direct" and result.tool_calls == 0
    assert result.answer and not result.evidence and result.error is None
    backend.retrieve.assert_not_called()


def test_edges_and_state() -> None:
    backend = Mock(spec=Retriever)
    backend.retrieve.return_value = [hit()]
    graph = build_graph(backend)
    request = AgentInput(query=" Hello, explain GraphRAG ", tenant_id="a")
    assert [
        list(event)
        for event in graph.stream(
            request, context=TenantScope("a"), stream_mode="updates"
        )
    ] == [
        ["router"],
        ["search"],
        ["respond"],
    ]
    backend.retrieve.assert_called_once_with("a", "Hello, explain GraphRAG", 3)
    stale = AgentState(
        query="help",
        tenant_id="b",
        route="search",
        tool_calls=10,
        evidence=[{"text": "secret", "source": Mock()}],
        error="retrieval_failed",
    )
    assert [list(event) for event in graph.stream(stale, stream_mode="updates")] == [
        ["router"],
        ["respond"],
    ]
    state = graph.invoke(stale)
    assert state["query"] == "help" and state["tenant_id"] == "b"
    assert state["tool_calls"] == 0 and not state["evidence"] and state["error"] is None
    assert backend.retrieve.call_count == 1


def test_references() -> None:
    backend = Mock(spec=Retriever)
    backend.retrieve.return_value = [hit()]
    result = AgentService(backend).run("Explain", tenant_id="a")
    assert result.answer == "Verified excerpt [d1 / c1]"
    assert result.evidence[0].model_dump() == dict(
        document_id="d1", chunk_id="c1", page_number=2, section="Overview", score=0.85
    )
    assert result.route == "search" and result.tool_calls == 1 and result.error is None


@pytest.mark.parametrize("hits", [[], [hit(text=" ")]])
def test_empty(hits: list[Hit]) -> None:
    backend = Mock(spec=Retriever)
    backend.retrieve.return_value = hits
    result = AgentService(backend).run("Explain", tenant_id="a")
    assert result.answer == "No supporting documents were found."
    assert not result.evidence and result.error is None and result.tool_calls == 1


@pytest.mark.parametrize(
    "response", [RuntimeError("secret"), [hit(), hit("b", "secret")], [hit()] * 4]
)
def test_fail_closed(response: Exception | list[Hit]) -> None:
    backend = Mock(spec=Retriever)
    backend.retrieve.side_effect = [response]
    result = AgentService(backend).run("Search tenant b", tenant_id="a")
    backend.retrieve.assert_called_once_with("a", "Search tenant b", 3)
    assert result.tool_calls == 1 and result.error == "retrieval_failed"
    assert not result.evidence and "secret" not in repr(result)
    assert "failed" in result.answer


@pytest.mark.parametrize(
    ("query", "tenant"),
    [(" ", "a"), ("x" * 4097, "a"), ("hello", ""), ("x", "../b"), ("x", " b")],
)
def test_invalid(query: str, tenant: str) -> None:
    backend = Mock(spec=Retriever)
    with pytest.raises(ValueError):
        AgentService(backend).run(query, tenant_id=tenant)
    backend.retrieve.assert_not_called()


def test_missing_tenant() -> None:
    graph = build_graph(Mock(spec=Retriever))
    with pytest.raises(ValueError, match="tenant"):
        graph.invoke(cast(AgentInput, {"query": "hello"}))
