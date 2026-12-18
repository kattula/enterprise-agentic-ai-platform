"""Measure local Week 3 ingestion via FastAPI TestClient; never use live data."""

import argparse
import math
import os
import platform
import secrets
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

import jwt
from fastapi.testclient import TestClient
from pydantic import SecretStr

from enterprise_agentic_ai_platform.api.app import create_app
from enterprise_agentic_ai_platform.core.config import Settings
from enterprise_agentic_ai_platform.ingestion.chunking import (
    ChunkerFactory,
    ChunkingConfig,
)

TENANT = "benchmark-tenant"
Payload = tuple[str, str, bytes]
Sample = tuple[float, int, int, bool]


def make_pdf(pages: int, marker: str) -> bytes:
    """Construct a synthetic, text-bearing PDF with a valid cross-reference table."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(pages))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i in range(pages):
        content_id = 5 + 2 * i
        objects.append(
            (
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                "/Resources << /Font << /F1 3 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode()
        )
        lines = [f"BT /F1 10 Tf 45 750 Td (Synthetic report {marker} page {i + 1}) Tj"]
        for j in range(28):
            lines.append(
                f"0 -20 Td (Section {j + 1}: Energy efficiency and governance improved.) Tj"  # noqa: E501
            )
        lines.append("ET")
        stream = "\n".join(lines).encode()
        objects.append(
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
        )
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()  # noqa: E501
    )
    return bytes(pdf)


def payload(kind: str, marker: str) -> Payload:
    if kind in {"small", "medium", "large"}:
        pages = {"small": 1, "medium": 10, "large": 50}[kind]
        return f"{kind}.pdf", "application/pdf", make_pdf(pages, marker)
    if kind == "markdown":
        text = f"# Synthetic report {marker}\n\n" + "\n\n".join(
            f"## Section {i}\n\n" + "Energy and governance improved. " * 60
            for i in range(12)
        )
        return "report.md", "text/markdown", text.encode()
    if kind == "html":
        text = f"<html><body><h1>Report {marker}</h1>" + "<p>Risk declined.</p>" * 50
        return "report.html", "text/html", (text + "</body></html>").encode()
    return (
        "report.txt",
        "text/plain",
        (f"Report {marker}\n" + "Revenue improved. " * 100).encode(),
    )


def endpoint(client: TestClient) -> str:
    paths = client.get("/openapi.json").raise_for_status().json()["paths"]
    for path in ("/api/v1/documents", "/v1/documents"):
        if "post" in paths.get(path, {}):
            return path
    raise RuntimeError("No supported document upload route in OpenAPI")


def upload(
    client: TestClient, route: str, doc: Payload, duplicate: bool = False
) -> tuple[Sample, str]:
    name, mime, raw = doc
    started = perf_counter()
    response = client.post(route, files={"file": (name, raw, mime)})
    elapsed = (perf_counter() - started) * 1000
    expected = 200 if duplicate else 201
    if response.status_code != expected:
        raise RuntimeError(
            f"{name}: expected HTTP {expected}, got {response.status_code}: {response.text[:400]}"  # noqa: E501
        )
    body = response.json()
    if body["status"] != "completed" or bool(body["duplicate"]) != duplicate:
        raise RuntimeError("Unexpected lifecycle or duplicate result")
    if (
        mime == "application/pdf"
        and body.get("page_count")
        != {"small.pdf": 1, "medium.pdf": 10, "large.pdf": 50}[name]
    ):
        raise RuntimeError("Unexpected PDF page count")
    count = int(body["chunk_count"])
    if count <= 0:
        raise RuntimeError("No chunks returned")
    return (elapsed, count, len(raw), duplicate), str(body["document_id"])


def count_db(root: Path) -> tuple[int, int, int]:
    db = root / "ingestion.db"
    if not db.is_file():
        raise RuntimeError(f"Expected temporary database not found: {db}")
    with closing(sqlite3.connect(db)) as conn:
        documents = int(conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
        chunks = int(conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])
        partial = int(
            conn.execute(
                "SELECT COUNT(*) FROM chunks c JOIN documents d ON c.document_id=d.document_id AND c.tenant_id=d.tenant_id WHERE d.status!='completed'"  # noqa: E501
            ).fetchone()[0]
        )
    return documents, chunks, partial


def percentile95(values: list[float]) -> float:
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def row(name: str, samples: list[Sample]) -> str:
    times = [s[0] for s in samples]
    # Duplicates return existing chunks; they generate zero new chunks.
    new_chunks = sum(s[1] for s in samples if not s[3])
    rate = new_chunks / (sum(times) / 1000) if sum(times) else 0
    source_kib = sum(s[2] for s in samples) / len(samples) / 1024
    return (
        f"| {name} | {len(samples)} | {source_kib:.1f} | {median(times):.2f} | "
        f"{percentile95(times):.2f} | {min(times):.2f} | {max(times):.2f} | "
        f"{new_chunks} | {rate:.1f} |"
    )


def git_revision() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unavailable"


def chunker_measurement(settings: Settings, repeats: int) -> str:
    text = "Energy and governance improved. Revenue increased.\n\n" * 1000
    config = ChunkingConfig(
        strategy=settings.ingestion_chunking_strategy,
        chunk_size=settings.ingestion_chunk_size,
        overlap=settings.ingestion_chunk_overlap,
        min_chunk_size=min(100, settings.ingestion_chunk_size),
        max_chunks_per_document=settings.ingestion_max_chunks,
    )
    chunker = ChunkerFactory.create(config)
    times = []
    counts = []
    for _ in range(repeats):
        started = perf_counter()
        chunks = chunker.split(text)
        times.append((perf_counter() - started) * 1000)
        counts.append(len(chunks))
    seconds = sum(times) / 1000
    throughput = sum(counts) / seconds
    char_rate = len(text) * repeats / seconds
    return (
        f"Standalone chunker: n={repeats}, {len(text):,} source characters/run, "
        f"{counts[0]} chunks/run, P50 {median(times):.2f} ms, "
        f"P95 {percentile95(times):.2f} ms, {throughput:,.1f} chunks/sec, "
        f"{char_rate:,.0f} source characters/sec."
    )


def run(repeats: int) -> str:
    # Explicit temp directory overrides normal environment configuration.
    samples: dict[str, list[Sample]] = {
        k: [] for k in ("small", "medium", "large", "markdown", "duplicate", "mixed")
    }
    batch_times: list[float] = []
    cold: list[float] = []
    startup: list[float] = []
    prefix = uuid4().hex[:12]
    with TemporaryDirectory(prefix="ingestion-bench-") as tmp:
        root = Path(tmp)
        key = secrets.token_hex(32)
        settings = Settings(ingestion_data_dir=root, jwt_secret=SecretStr(key))
        if settings.ingestion_data_dir.resolve() != root.resolve():
            raise RuntimeError("Benchmark must use its own temporary data directory")
        t = perf_counter()
        with TestClient(create_app(settings)) as client:
            token = jwt.encode(
                dict(
                    sub="benchmark",
                    tenant_id=TENANT,
                    exp=int(time.time()) + 3600,
                    iss=settings.jwt_issuer,
                    aud=settings.jwt_audience,
                ),
                key,
                algorithm="HS256",
            )
            client.headers["Authorization"] = f"Bearer {token}"
            startup.append((perf_counter() - t) * 1000)
            route = endpoint(client)
            first, _ = upload(client, route, payload("small", prefix + "-first"))
            cold.append(first[0])
            # First upload after startup is separate from the warm samples.
            for i in range(repeats):
                for kind in ("small", "medium", "large", "markdown"):
                    result, _ = upload(client, route, payload(kind, f"{prefix}-{i}"))
                    samples[kind].append(result)
                doc = payload("txt", f"{prefix}-duplicate-{i}")
                initial, doc_id = upload(client, route, doc)
                before = count_db(root)
                result, duplicate_id = upload(client, route, doc, duplicate=True)
                after = count_db(root)
                if doc_id != duplicate_id or before != after or initial[1] != result[1]:
                    raise RuntimeError(
                        "Duplicate request changed persistent counts or ID"
                    )
                samples["duplicate"].append(result)
            for batch in range(repeats):
                total = 0.0
                for i in range(20):
                    kind = ("txt", "small", "markdown", "html")[i % 4]
                    result, _ = upload(
                        client, route, payload(kind, f"{prefix}-batch-{batch}-{i}")
                    )
                    samples["mixed"].append(result)
                    total += result[0]
                batch_times.append(total)
            documents, chunks, partial = count_db(root)
            expected = 1 + repeats * 25
            if documents != expected or partial != 0:
                raise RuntimeError(
                    f"Unexpected database counts: {documents=}, {expected=}, {partial=}"
                )
        lines = [
            "# Week 3 — Local ingestion benchmark",
            "",
            "## Environment",
            "",
            f"- Measured at (UTC): {datetime.now(UTC).isoformat()}",
            f"- Git revision (HEAD; working tree may contain uncommitted changes): `{git_revision()}`",  # noqa: E501
            f"- Python: {sys.version.split()[0]}",
            f"- Platform: {platform.platform()}",
            f"- CPU architecture: {platform.machine()}; logical CPUs: {os.cpu_count()}",
            f"- API: `{route}`",
            f"- Strategy: {settings.ingestion_chunking_strategy}; size: {settings.ingestion_chunk_size}; overlap: {settings.ingestion_chunk_overlap}",  # noqa: E501
            "- In-process FastAPI TestClient, temporary SQLite and raw-file storage; no network or Docker latency.",  # noqa: E501
            "- Sequential requests, synthetic text PDFs, file generation outside timed requests.",  # noqa: E501
            "- P95 uses nearest rank; small sample counts are directional only.",
            "",
            "## Cold / first request",
            "",
            f"Application creation and startup: {startup[0]:.2f} ms (n=1).",
            f"First small PDF upload after startup and OpenAPI discovery: {cold[0]:.2f} ms (n=1). Not an OS-cache-cold measurement.",  # noqa: E501
            "",
            "## Warm measurements",
            "",
            "| Workload | n | Mean input KiB | P50 ms | P95 ms | Min ms | Max ms | New chunks | Chunks/sec* |",  # noqa: E501
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        names = {
            "small": "1-page PDF",
            "medium": "10-page PDF",
            "large": "50-page PDF",
            "markdown": "12-section Markdown",
            "duplicate": "Completed duplicate TXT",
            "mixed": "Mixed batch (per upload)",
        }
        lines.extend(row(names[k], v) for k, v in samples.items())
        lines.extend(
            [
                "",
                "* End-to-end chunk production rate, not isolated chunker throughput.",
                "",
                chunker_measurement(settings, repeats),
                "",
                f"Mixed batch of 20 uploads: n={len(batch_times)} batches; P50 {median(batch_times):.2f} ms; P95 {percentile95(batch_times):.2f} ms (sum of timed upload calls).",  # noqa: E501
                "",
                "## Correctness and target checks",
                "",
                f"- Valid new uploads: {documents}/{expected} succeeded; chunks in database: {chunks}.",  # noqa: E501
                f"- Duplicate uploads: {repeats}/{repeats} returned the original ID, with zero additional documents or chunks.",  # noqa: E501
                f"- Chunks belonging to incomplete documents after the successful workload: {partial}.",  # noqa: E501
                f"- Small PDF P95 < 1,000 ms: {'PASS' if percentile95([s[0] for s in samples['small']]) < 1000 else 'MISSED'}.",  # noqa: E501
                f"- Duplicate P95 < 100 ms: {'PASS' if percentile95([s[0] for s in samples['duplicate']]) < 100 else 'MISSED'}.",  # noqa: E501
                f"- 50-page PDF P95 < 5,000 ms: {'PASS' if percentile95([s[0] for s in samples['large']]) < 5000 else 'MISSED'}.",  # noqa: E501
                "- Fault-injected transaction rollback: run the existing repository rollback test separately; not established by this benchmark.",  # noqa: E501
                "- These results are local engineering observations, not production SLAs or retrieval-quality results.",  # noqa: E501
                "",
            ]
        )
        return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument(
        "--output", type=Path, default=Path("docs/benchmarks/week-03-ingestion.md")
    )
    args = parser.parse_args()
    if not 1 <= args.repeats <= 50:
        parser.error("--repeats must be between 1 and 50")
    report = run(args.repeats)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    print(report)
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
