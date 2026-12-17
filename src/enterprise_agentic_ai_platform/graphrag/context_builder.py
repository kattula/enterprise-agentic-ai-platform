from .models import FusedEvidence


def build_context(
    evidence: list[FusedEvidence],
    max_evidence: int = 10,
    max_context_chars: int = 12000,
) -> str:
    if max_evidence < 0 or max_context_chars < 0:
        raise ValueError("Negative context budget")
    blocks: list[str] = []
    seen: set[tuple[str, ...]] = set()
    remaining = max_context_chars
    for item in evidence[:max_evidence]:
        lines = [f"[{item.evidence_type}] source_chunk_ids={item.chunk_id}"]
        for graph in item.graph:
            key = tuple(edge.id for edge in graph.path.relationships)
            if key not in seen:
                seen.add(key)
                lines.append(
                    f"{graph.text} source_chunk_ids={','.join(graph.source_chunk_ids)}"
                )
        if item.vector:
            lines.append(item.vector.chunk.text)
        if len(lines) == 1:
            continue
        remaining -= 2 if blocks else 0
        if remaining <= len(lines[0]) + 1:
            break
        blocks.append("\n".join(lines)[:remaining])
        remaining -= len(blocks[-1])
    return "\n\n".join(blocks)
