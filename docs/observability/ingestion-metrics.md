# Document Ingestion — Operational Metrics

## Metrics Endpoint




## Prometheus Dashboard Queries

### Upload Throughput

```promql
sum(rate(ingestion_documents_total[5m]))