import json
from hashlib import sha256
from typing import Annotated, Self

from pydantic import BaseModel, Field, JsonValue, computed_field, model_validator

Key = Annotated[str, Field(pattern=r"\S")]


def _digest(*parts: str) -> str:
    return sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


class Fact(BaseModel, frozen=True):
    tenant_id: Key
    type: Key
    properties: dict[str, JsonValue] = Field(default_factory=dict)
    source_chunk_ids: list[Key] = Field(min_length=1)


class Entity(Fact):
    name: Key

    @computed_field  # type: ignore[prop-decorator]
    @property
    def id(self) -> str:
        return _digest(
            self.tenant_id, self.type, " ".join(self.name.casefold().split())
        )


class Relationship(Fact):
    source_entity_id: Key
    target_entity_id: Key

    @computed_field  # type: ignore[prop-decorator]
    @property
    def id(self) -> str:
        return _digest(
            self.tenant_id, self.source_entity_id, self.type, self.target_entity_id
        )


class GraphDocument(BaseModel, revalidate_instances="always"):
    tenant_id: Key
    entities: list[Entity]
    relationships: list[Relationship]

    @model_validator(mode="after")
    def validate_graph(self) -> Self:
        ids = {node.id for node in self.entities}
        for facts in (self.entities, self.relationships):
            if any(f.tenant_id != self.tenant_id for f in facts):
                raise ValueError("Mixed tenants")
            if len({f.id for f in facts}) != len(facts):
                raise ValueError("Duplicate graph facts")
        for edge in self.relationships:
            if edge.source_entity_id not in ids or edge.target_entity_id not in ids:
                raise ValueError("Missing endpoint")
        return self


class GraphPath(BaseModel, frozen=True):
    nodes: list[Entity]
    relationships: list[Relationship]

    @property
    def hop_count(self) -> int:
        return len(self.relationships)
