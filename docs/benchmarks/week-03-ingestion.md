# Week 3 — Local ingestion benchmark

## Environment

- Measured at (UTC): 2026-12-16T16:11:48.157641+00:00
- Git revision (HEAD; working tree may contain uncommitted changes): `1bd5f08`
- Python: 3.12.16
- Platform: Linux-6.18.58.1-microsoft-standard-WSL2-x86_64-with-glibc2.39
- CPU architecture: x86_64; logical CPUs: 20
- API: `/api/v1/documents`
- Strategy: recursive; size: 1000; overlap: 150
- In-process FastAPI TestClient, temporary SQLite and raw-file storage; no network or Docker latency.
- Sequential requests, synthetic text PDFs, file generation outside timed requests.
- P95 uses nearest rank; small sample counts are directional only.

## Cold / first request

Application creation and startup: 25.55 ms (n=1).
First small PDF upload after startup and OpenAPI discovery: 51.07 ms (n=1). Not an OS-cache-cold measurement.

## Warm measurements

| Workload | n | Mean input KiB | P50 ms | P95 ms | Min ms | Max ms | New chunks | Chunks/sec* |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1-page PDF | 30 | 2.5 | 21.98 | 51.75 | 19.29 | 57.06 | 60 | 77.7 |
| 10-page PDF | 30 | 22.0 | 33.07 | 58.47 | 28.78 | 73.21 | 600 | 532.2 |
| 50-page PDF | 30 | 108.8 | 76.33 | 115.64 | 68.97 | 117.45 | 3000 | 1236.6 |
| 12-section Markdown | 30 | 22.7 | 25.31 | 52.38 | 21.27 | 58.03 | 900 | 1027.8 |
| Completed duplicate TXT | 30 | 1.8 | 3.55 | 7.65 | 3.00 | 8.58 | 0 | 0.0 |
| Mixed batch (per upload) | 600 | 7.0 | 21.11 | 45.01 | 15.63 | 91.22 | 5250 | 364.6 |

* End-to-end chunk production rate, not isolated chunker throughput.

Standalone chunker: n=30, 52,000 source characters/run, 63 chunks/run, P50 2.50 ms, P95 2.85 ms, 25,103.6 chunks/sec, 20,720,400 source characters/sec.

Mixed batch of 20 uploads: n=30 batches; P50 434.03 ms; P95 637.57 ms (sum of timed upload calls).

## Correctness and target checks

- Valid new uploads: 751/751 succeeded; chunks in database: 9872.
- Duplicate uploads: 30/30 returned the original ID, with zero additional documents or chunks.
- Chunks belonging to incomplete documents after the successful workload: 0.
- Small PDF P95 < 1,000 ms: PASS.
- Duplicate P95 < 100 ms: PASS.
- 50-page PDF P95 < 5,000 ms: PASS.
- Fault-injected transaction rollback: run the existing repository rollback test separately; not established by this benchmark.
- These results are local engineering observations, not production SLAs or retrieval-quality results.
