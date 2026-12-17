import json
from typing import Any

from neo4j import GraphDatabase, ManagedTransaction

from enterprise_agentic_ai_platform.core.config import Settings

from . import queries
from .models import Entity, GraphDocument, GraphPath, Relationship


def _parameters(fact: Entity | Relationship) -> dict[str, Any]:
    params = fact.model_dump(exclude={"properties"})
    params["properties_json"] = json.dumps(fact.properties, allow_nan=False)
    return params


def _entity(row: dict[str, Any]) -> Entity:
    return Entity.model_validate(
        {**row, "properties": json.loads(row.get("properties_json", "{}"))}
    )


def _write(
    tx: ManagedTransaction, nodes: list[Entity], edges: list[Relationship]
) -> None:
    for node in nodes:
        tx.run(queries.UPSERT_ENTITY, _parameters(node)).consume()
    for edge in edges:
        if tx.run(queries.UPSERT_RELATIONSHIP, _parameters(edge)).single() is None:
            raise ValueError("Missing endpoint for tenant")


class Neo4jGraphRepository:
    def __init__(self, settings: Settings) -> None:
        if not settings.neo4j_password:
            raise ValueError("Set NEO4J_PASSWORD for graph access")
        self.database = settings.neo4j_database
        self.driver = GraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_username, settings.neo4j_password.get_secret_value()),
        )

    def initialize_schema(self) -> None:
        for query in queries.SCHEMA:
            self.driver.execute_query(query, database_=self.database)

    def upsert_entity(self, entity: Entity) -> None:
        self._persist([entity], [])

    def upsert_relationship(self, relationship: Relationship) -> None:
        self._persist([], [relationship])

    def upsert_graph(self, graph_document: GraphDocument) -> None:
        graph = GraphDocument.model_validate(graph_document)
        self._persist(graph.entities, graph.relationships)

    def _persist(self, nodes: list[Entity], edges: list[Relationship]) -> None:
        with self.driver.session(database=self.database) as session:
            session.execute_write(_write, nodes, edges)

    def get_entity(self, tenant_id: str, entity_id: str) -> Entity | None:
        rows = self.driver.execute_query(
            queries.GET_ENTITY,
            tenant_id=tenant_id,
            entity_id=entity_id,
            database_=self.database,
        ).records
        return _entity(rows[0]["entity"]) if rows else None

    def get_neighbors(
        self, tenant_id: str, entity_id: str, limit: int = 20
    ) -> list[Entity]:
        if limit < 1:
            raise ValueError("Expected positive limit")
        rows = self.driver.execute_query(
            queries.NEIGHBORS,
            tenant_id=tenant_id,
            entity_id=entity_id,
            limit=limit,
            database_=self.database,
        ).records
        return [_entity(row["entity"]) for row in rows]

    def find_paths(
        self,
        tenant_id: str,
        source_entity_id: str,
        target_entity_id: str,
        max_depth: int = 3,
        limit: int = 10,
    ) -> list[list[Entity]]:
        paths = self._paths(
            tenant_id, [source_entity_id], [target_entity_id], max_depth, limit
        )
        return [path.nodes for path in paths]

    def list_entities(self, tenant_id: str, limit: int) -> list[Entity]:
        rows = self.driver.execute_query(
            queries.ENTITIES, tenant_id=tenant_id, limit=limit, database_=self.database
        ).records
        return [_entity(row["entity"]) for row in rows]

    def evidence_paths(
        self, tenant_id: str, entity_ids: list[str], max_depth: int, limit: int
    ) -> list[GraphPath]:
        targets = entity_ids if len(entity_ids) > 1 else []
        return self._paths(tenant_id, entity_ids, targets, max_depth, limit)

    def _paths(
        self,
        tenant_id: str,
        sources: list[str],
        targets: list[str],
        max_depth: int,
        limit: int,
    ) -> list[GraphPath]:
        if not 1 <= max_depth <= 3 or limit < 1:
            raise ValueError("Expected depth 1–3 and positive limit")
        rows = self.driver.execute_query(
            queries.PATHS,
            tenant_id=tenant_id,
            entity_ids=sources,
            targets=targets,
            open_target=not targets,
            max_depth=max_depth,
            limit=limit,
            database_=self.database,
        ).records
        paths = []
        for row in rows:
            nodes = [_entity(node) for node in row["path"]]
            edges = [
                Relationship.model_validate(
                    {
                        **edge,
                        "properties": json.loads(edge.get("properties_json", "{}")),
                        "source_entity_id": nodes[i].id,
                        "target_entity_id": nodes[i + 1].id,
                    }
                )
                for i, edge in enumerate(row["edges"])
            ]
            paths.append(GraphPath(nodes=nodes, relationships=edges))
        return paths

    def close(self) -> None:
        self.driver.close()
