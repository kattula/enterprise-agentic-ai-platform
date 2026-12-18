from enterprise_agentic_ai_platform.observability.tracing import operation

from .state import AgentInput, AgentState, Route, validate_input


@operation("agent.route")
def route_query(state: AgentInput) -> AgentState:
    query = validate_input(state)
    direct = query.casefold().rstrip("!?. ") in {
        "hi",
        "hello",
        "hey",
        "help",
        "good morning",
        "good afternoon",
        "good evening",
        "what can you do",
        "can you help me",
    }
    return AgentState(
        query=query,
        tenant_id=state["tenant_id"],
        route="direct" if direct else "search",
        evidence=[],
        tool_calls=0,
        error=None,
    )


def choose_route(state: AgentState) -> Route:
    return state["route"]
