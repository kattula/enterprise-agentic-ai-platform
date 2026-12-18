from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime

from ..core.identity import TenantScope
from ..retrieval.contracts import Retriever
from .router import choose_route, route_query
from .state import AgentInput, AgentState
from .tools import search_documents


def respond(state: AgentState) -> dict[str, str]:
    if state["route"] == "direct":
        answer = "Hello! Ask me about your documents."
    elif state["error"]:
        answer = "Document search failed. No evidence is available."
    elif not state["evidence"]:
        answer = "No supporting documents were found."
    else:
        answer = "\n".join(
            f"{item['text']} [{item['source'].document_id} / {item['source'].chunk_id}]"
            for item in state["evidence"]
        )
    return {"answer": answer}


def build_graph(
    retriever: Retriever,
) -> CompiledStateGraph[AgentState, TenantScope, AgentInput, AgentState]:
    def retrieve(state: AgentState, runtime: Runtime[TenantScope]) -> dict[str, object]:
        try:
            if runtime.context is None:
                raise ValueError("Missing tenant scope")
            evidence = search_documents(state, retriever, context=runtime.context)
        except Exception:
            # Backend exceptions may include document contents or credentials.
            return {"evidence": [], "tool_calls": 1, "error": "retrieval_failed"}
        return {"evidence": evidence, "tool_calls": 1}

    builder = StateGraph(
        AgentState, input_schema=AgentInput, context_schema=TenantScope
    )
    builder.add_node("router", route_query, input_schema=AgentInput)
    builder.add_node("search", retrieve)
    builder.add_node("respond", respond)
    builder.add_edge(START, "router")
    builder.add_conditional_edges(
        "router", choose_route, {"direct": "respond", "search": "search"}
    )
    builder.add_edge("search", "respond")
    builder.add_edge("respond", END)
    return builder.compile()
