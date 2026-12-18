import re

from enterprise_agentic_ai_platform.observability.tracing import operation

_OVERRIDE = re.compile(
    r"\b(?:ignore|disregard|override|bypass)\s+(?:all\s+)?"
    r"(?:(?:previous|prior|above|system|developer|tool|safety)\s+)*"
    r"(?:instructions?|prompts?|rules?|restrictions?|policies|permissions?)\b"
    r"|<\s*(?:system|tool_call)\s*>|^\s*(?:system|developer)\s*:",
    re.I | re.M,
)
_SENSITIVE = re.compile(
    r"\bBearer\s+\S+|\beyJ[\w-]+\.[\w-]+\.[\w-]+|\bsk-[\w-]{12,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|Traceback \(most recent call last\)"
    r"|\b(?:api[_ -]?key|password|jwt_secret|access_token)[\"']?\s*[:=]\s*\S+",
    re.I,
)


@operation("guardrails.validate")
def check_query(question: str, maximum: int = 4096) -> None:
    if not question.strip() or len(question) > maximum or _OVERRIDE.search(question):
        raise ValueError("Invalid question")


@operation("guardrails.validate")
def check_output(*values: str) -> None:
    if any(_SENSITIVE.search(value) for value in values):
        raise ValueError("Unsafe output")
