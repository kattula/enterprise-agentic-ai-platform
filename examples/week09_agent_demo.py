"""Offline workflow traces for synthetic documents only."""

from enterprise_agentic_ai_platform.agentic import AgentInput, build_graph
from enterprise_agentic_ai_platform.core.identity import TenantScope
from enterprise_agentic_ai_platform.ingestion.storage import ChunkRecord
from enterprise_agentic_ai_platform.retrieval.bm25 import tokenize
from enterprise_agentic_ai_platform.retrieval.contracts import Hit


class DemoRetriever:
    def retrieve(self, tenant_id: str, question: str, top_k: int) -> list[Hit]:
        text = "GraphRAG combines graph traversal with vector retrieval."
        if tenant_id != "tenant-a" or "graphrag" not in tokenize(question):
            return []
        chunk = ChunkRecord(
            chunk_id="chunk-1",
            document_id="doc-a-1",
            tenant_id=tenant_id,
            chunk_index=0,
            text=text,
            page_number=1,
            section="Overview",
            block_index=0,
            start_char=0,
            end_char=len(text),
            strategy="fixed",
            chunker_version="demo",
        )
        return [Hit(chunk, 1.0)][:top_k]


def main() -> None:
    graph = build_graph(DemoRetriever())
    for query in ("hello", "Explain GraphRAG", "Explain payroll"):
        request = AgentInput(query=query, tenant_id="tenant-a")
        print(f"\n{query}")
        for event in graph.stream(
            request, context=TenantScope("tenant-a"), stream_mode="updates"
        ):
            for node, update in event.items():
                print(f"  → {node}")
                if "route" in update:
                    print("    Route", update["route"])
                if "tool_calls" in update:
                    calls = update["tool_calls"]
                for item in update.get("evidence", []):
                    print("    Source", item["source"])
                if "answer" in update:
                    print("   ", update["answer"])
        print("  Tool calls", calls)


if __name__ == "__main__":
    main()
