# ADR-0002: FastAPI for the Platform API

## Status

Accepted

## Context

The platform requires an HTTP interface for future
document ingestion, retrieval, generation, evaluation
and agent execution capabilities.

## Decision

Use FastAPI with Uvicorn as the ASGI server.

Use an application factory, modular routers,
typed response models and versioned API paths.

## Alternatives

- Flask
- Django REST Framework
- Custom ASGI implementation

## Consequences

Positive:

- Typed API contracts
- Automatic OpenAPI documentation
- Asynchronous request handling
- Testable application construction
- Modular endpoint organization

Trade-offs:

- Blocking dependencies require careful handling
- CPU-intensive workloads need separate execution strategies
- Additional production controls will be required