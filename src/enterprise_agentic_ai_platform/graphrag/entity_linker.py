import re
from typing import Protocol

from ..ingestion.storage.local import validate_tenant_id
from ..knowledge_graph.models import Entity
from .models import LinkedEntity


class EntityCatalog(Protocol):
    def list_entities(self, tenant_id: str, limit: int) -> list[Entity]: ...


def _normalize(text: str) -> str:
    return " ".join(text.casefold().split())


class EntityLinker:
    def __init__(self, catalog: EntityCatalog) -> None:
        self.catalog = catalog

    def link(self, query: str, tenant_id: str) -> list[LinkedEntity]:
        validate_tenant_id(tenant_id)
        text = _normalize(query)
        matches = []
        for node in self.catalog.list_entities(tenant_id, 1000):
            if node.tenant_id != tenant_id:
                raise ValueError("Unexpected entity tenant")
            aliases = node.properties.get("aliases", [])
            names = [node.name]
            if isinstance(aliases, str):
                names.append(aliases)
            elif isinstance(aliases, list):
                names.extend(a for a in aliases if isinstance(a, str))
            for i, name in enumerate(names):
                term = _normalize(name)
                if term and (
                    match := re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text)
                ):
                    link = LinkedEntity(
                        node.id, node.name, node.type, 0.9 if i else 1.0, tenant_id
                    )
                    matches.append((match.start(), -len(term), node.id, link))
                    break
        return [m[3] for m in sorted(matches, key=lambda m: m[:3])[:10]]
