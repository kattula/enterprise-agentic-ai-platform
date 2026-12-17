from enterprise_agentic_ai_platform.graphrag import EntityLinker, GraphRetriever
from enterprise_agentic_ai_platform.graphrag.context_builder import build_context
from enterprise_agentic_ai_platform.graphrag.fusion import fuse

from . import QUERY, hit, repository


def test_channels() -> None:
    repo = repository()
    graph = GraphRetriever(repo).retrieve(
        EntityLinker(repo).link(QUERY, "demo"), "demo"
    )
    assert fuse([hit()], [])[0].evidence_type == "vector"
    assert fuse([], graph)[0].evidence_type == "graph"
    result = fuse([hit("two"), hit()], graph * 2)
    assert result[0].score == 1 / 62 + 1 / 61
    assert result[0].evidence_type == "both"
    assert [e.chunk_id for e in fuse([hit("two")], graph)] == ["one", "two"]


def test_context_limits() -> None:
    items = fuse([hit(str(i)) for i in range(12)], [])
    assert build_context(items).count("[vector]") == 10
    assert len(build_context(items, max_context_chars=60)) == 60
    assert build_context(items, max_context_chars=3) == ""
