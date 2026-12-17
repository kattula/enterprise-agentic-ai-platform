SCHEMA = (
    """CREATE CONSTRAINT entity_identity IF NOT EXISTS
       FOR (n:Entity) REQUIRE (n.tenant_id,n.id) IS UNIQUE""",
    """CREATE CONSTRAINT edge_identity IF NOT EXISTS
       FOR ()-[r:RELATED_TO]-() REQUIRE (r.tenant_id,r.id) IS UNIQUE""",
)

UPSERT_ENTITY = """
MERGE (n:Entity {tenant_id:$tenant_id,id:$id})
SET n.name=$name, n.type=$type, n.properties_json=$properties_json,
    n.source_chunk_ids=reduce(ids=coalesce(n.source_chunk_ids,[]),
        chunk IN $source_chunk_ids |
        CASE WHEN chunk IN ids THEN ids ELSE ids + chunk END)
"""

UPSERT_RELATIONSHIP = """
MATCH (a:Entity {tenant_id:$tenant_id,id:$source_entity_id}),
      (b:Entity {tenant_id:$tenant_id,id:$target_entity_id})
MERGE (a)-[r:RELATED_TO {tenant_id:$tenant_id,id:$id}]->(b)
SET r.type=$type, r.properties_json=$properties_json,
    r.source_chunk_ids=reduce(ids=coalesce(r.source_chunk_ids,[]),
        chunk IN $source_chunk_ids |
        CASE WHEN chunk IN ids THEN ids ELSE ids + chunk END)
RETURN r.id
"""

GET_ENTITY = """
MATCH (n:Entity {tenant_id:$tenant_id,id:$entity_id})
RETURN properties(n) AS entity
"""

NEIGHBORS = """
MATCH (:Entity {tenant_id:$tenant_id,id:$entity_id})
      -[:RELATED_TO {tenant_id:$tenant_id}]-(n:Entity {tenant_id:$tenant_id})
WITH DISTINCT n ORDER BY n.id LIMIT $limit
RETURN properties(n) AS entity
"""

OVERVIEW = """
MATCH (n:Entity {tenant_id:$tenant_id})
OPTIONAL MATCH (n)-[r:RELATED_TO {tenant_id:$tenant_id}]->
               (:Entity {tenant_id:$tenant_id})
RETURN count(DISTINCT n) AS entities, count(r) AS relationships
"""

ENTITIES = """
MATCH (n:Entity {tenant_id:$tenant_id})
RETURN properties(n) AS entity ORDER BY n.id LIMIT $limit
"""

PATHS = """
MATCH p=(a:Entity {tenant_id:$tenant_id})
        -[:RELATED_TO*1..3 {tenant_id:$tenant_id}]->
        (b:Entity {tenant_id:$tenant_id})
WHERE a.id IN $entity_ids AND ($open_target OR b.id IN $targets)
  AND length(p) <= $max_depth
  AND all(n IN nodes(p) WHERE n:Entity AND n.tenant_id=$tenant_id)
RETURN [n IN nodes(p) | properties(n)] AS path,
       [r IN relationships(p) | properties(r)] AS edges
ORDER BY length(p), [r IN relationships(p) | r.id] LIMIT $limit
"""
