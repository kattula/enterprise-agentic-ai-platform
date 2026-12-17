import re
from collections.abc import Mapping
from itertools import pairwise

from .models import Entity, GraphDocument, Relationship

DEFAULT_ENTITIES = {
    "Acme Bank": "ORGANIZATION",
    "Qdrant": "PRODUCT",
    "Vector Search": "CONCEPT",
    "Docker": "TECHNOLOGY",
    "RAG": "CONCEPT",
    "Azure": "PLATFORM",
    "Enterprise AI Workloads": "CONCEPT",
}
RULES = {"uses": "USES", "runs on": "RUNS_ON", "deploys": "DEPLOYS", "hosts": "HOSTS"}


def normalize(value: str) -> str:
    return " ".join(value.lower().split())


class RuleBasedKnowledgeGraphExtractor:
    def __init__(self, entities: Mapping[str, str] = DEFAULT_ENTITIES) -> None:
        self.catalog = {
            normalize(name): (name, kind) for name, kind in entities.items()
        }
        if "" in self.catalog:
            raise ValueError("Blank entity name")
        patterns = [
            r"[ \t]+".join(map(re.escape, name.split()))
            for name in sorted(self.catalog, key=len, reverse=True)
        ]
        self.pattern = re.compile(
            r"(?<!\w)(?:" + "|".join(patterns) + r")(?!\w)" if patterns else r"(?!)"
        )

    def extract(self, text: str, tenant_id: str, chunk_id: str) -> GraphDocument:
        nodes: dict[str, Entity] = {}
        edges: dict[str, Relationship] = {}
        for sentence in re.split(r"[.!?\n]", text.lower()):
            mentions = list(self.pattern.finditer(sentence))
            for match in mentions:
                key = normalize(match.group())
                name, kind = self.catalog[key]
                nodes[key] = Entity(
                    name=name,
                    type=kind,
                    tenant_id=tenant_id,
                    source_chunk_ids=[chunk_id],
                )
            previous = None
            for left, right in pairwise(mentions):
                phrase = normalize(sentence[left.end() : right.start()])
                kind_of_edge = (
                    "RUNS_ON"
                    if phrase == "on" and previous == "DEPLOYS"
                    else RULES.get(phrase)
                )
                previous = kind_of_edge
                if kind_of_edge:
                    edge = Relationship(
                        source_entity_id=nodes[normalize(left.group())].id,
                        target_entity_id=nodes[normalize(right.group())].id,
                        type=kind_of_edge,
                        tenant_id=tenant_id,
                        source_chunk_ids=[chunk_id],
                    )
                    edges[edge.id] = edge
        return GraphDocument(
            tenant_id=tenant_id,
            entities=list(nodes.values()),
            relationships=list(edges.values()),
        )
