from pathlib import Path
from typing import Literal, Self

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RetrievalMode = Literal["dense", "sparse", "hybrid", "hybrid_rerank"]


class Settings(BaseSettings):
    observability_enabled: bool = Field(True, validation_alias="observability_enabled")
    otel_service_name: str = Field(
        "enterprise-agentic-ai-platform", validation_alias="otel_service_name"
    )
    otel_exporter_otlp_traces_endpoint: str = Field(
        "", validation_alias="otel_exporter_otlp_traces_endpoint"
    )
    metrics_enabled: bool = Field(True, validation_alias="metrics_enabled")
    log_format: Literal["json", "text"] = Field("json", validation_alias="log_format")
    jwt_secret: SecretStr | None = None
    jwt_issuer: str = Field("platform-local", pattern=r"\S")
    jwt_audience: str = Field("platform-api", pattern=r"\S")
    max_query_length: int = Field(4096, gt=0, le=4096)
    app_name: str = "Enterprise Agentic AI Platform"

    embedding_model: Literal["BAAI/bge-small-en-v1.5"] = Field(
        "BAAI/bge-small-en-v1.5", validation_alias="embedding_model"
    )
    embedding_dimension: int = Field(
        384, ge=384, le=384, validation_alias="embedding_dimension"
    )
    embedding_batch_size: int = Field(
        32, gt=0, le=256, validation_alias="embedding_batch_size"
    )
    neo4j_uri: str = Field("bolt://localhost:7687", validation_alias="neo4j_uri")
    neo4j_username: str = Field("neo4j", validation_alias="neo4j_username")
    neo4j_password: SecretStr | None = Field(None, validation_alias="neo4j_password")
    neo4j_database: str = Field("neo4j", validation_alias="neo4j_database")

    qdrant_url: str = Field(
        "http://localhost:6333",
        validation_alias=AliasChoices("qdrant_url", "APP_QDRANT_URL"),
    )
    qdrant_collection: str = Field(
        "enterprise_documents_v1",
        min_length=1,
        validation_alias=AliasChoices("qdrant_collection", "APP_QDRANT_COLLECTION"),
    )
    qdrant_timeout_seconds: int = Field(
        10, gt=0, validation_alias="qdrant_timeout_seconds"
    )
    retrieval_mode: RetrievalMode = Field("dense", validation_alias="retrieval_mode")
    dense_top_k: int = Field(20, gt=0, validation_alias="dense_top_k")
    sparse_top_k: int = Field(20, gt=0, validation_alias="sparse_top_k")
    fused_top_k: int = Field(20, gt=0, validation_alias="fused_top_k")
    rrf_k: int = Field(60, gt=0, validation_alias="rrf_k")
    reranker_enabled: bool = Field(True, validation_alias="reranker_enabled")
    reranker_model: str = Field(
        "BAAI/bge-reranker-base", pattern=r"\S", validation_alias="reranker_model"
    )
    reranker_device: str = Field(
        "cpu", pattern=r"\S", validation_alias="reranker_device"
    )
    reranker_batch_size: int = Field(8, gt=0, validation_alias="reranker_batch_size")
    reranker_max_length: int = Field(512, ge=8, validation_alias="reranker_max_length")
    reranker_max_candidates: int = Field(
        20, gt=0, validation_alias="reranker_max_candidates"
    )
    reranker_fallback: bool = Field(False, validation_alias="reranker_fallback")

    rag_top_k: int = Field(5, gt=0, validation_alias="rag_top_k")
    rag_max_top_k: int = Field(20, gt=0, le=100, validation_alias="rag_max_top_k")
    rag_min_score: float = Field(0.5, ge=-1, le=1, validation_alias="rag_min_score")

    rag_max_context_tokens: int = Field(
        3000, gt=0, validation_alias="rag_max_context_tokens"
    )
    llm_provider: Literal["openai", "fake"] = Field(
        "fake", validation_alias="llm_provider"
    )
    llm_base_url: str = Field(
        "https://api.openai.com/v1",
        pattern=r"^https?://[^/]+",
        validation_alias="llm_base_url",
    )
    llm_model: str = Field("", validation_alias="llm_model")
    llm_api_key: SecretStr = Field(
        default_factory=lambda: SecretStr(""), validation_alias="llm_api_key"
    )
    llm_timeout_seconds: float = Field(
        30, gt=0, allow_inf_nan=False, validation_alias="llm_timeout_seconds"
    )
    llm_max_output_tokens: int = Field(
        512, gt=0, validation_alias="llm_max_output_tokens"
    )
    llm_context_window: int = Field(8192, gt=0, validation_alias="llm_context_window")

    environment: Literal[
        "development",
        "testing",
        "staging",
        "production",
    ] = "development"

    debug: bool = False

    log_level: Literal[
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    ] = "INFO"

    docs_enabled: bool = True

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ingestion_data_dir: Path = Field(
        default=Path("./data"),
        validation_alias=AliasChoices(
            "INGESTION_DATA_DIR",
            "ingestion_data_dir",
        ),
    )

    ingestion_max_file_size_bytes: int = Field(
        default=10 * 1024 * 1024,
        gt=0,
        validation_alias=AliasChoices(
            "INGESTION_MAX_FILE_SIZE_BYTES",
            "ingestion_max_file_size_bytes",
        ),
    )

    ingestion_max_pdf_pages: int = Field(
        default=200,
        gt=0,
        le=200,
        validation_alias=AliasChoices(
            "INGESTION_MAX_PDF_PAGES",
            "ingestion_max_pdf_pages",
        ),
    )

    ingestion_chunking_strategy: Literal[
        "fixed",
        "recursive",
        "sentence",
        "section",
    ] = Field(
        default="recursive",
        validation_alias=AliasChoices(
            "INGESTION_CHUNKING_STRATEGY",
            "ingestion_chunking_strategy",
        ),
    )

    ingestion_chunk_size: int = Field(
        default=1000,
        gt=0,
        validation_alias=AliasChoices(
            "INGESTION_CHUNK_SIZE",
            "ingestion_chunk_size",
        ),
    )

    ingestion_chunk_overlap: int = Field(
        default=150,
        ge=0,
        validation_alias=AliasChoices(
            "INGESTION_CHUNK_OVERLAP",
            "ingestion_chunk_overlap",
        ),
    )

    ingestion_min_chunk_size: int = Field(
        default=100,
        gt=0,
        validation_alias=AliasChoices(
            "INGESTION_MIN_CHUNK_SIZE",
            "ingestion_min_chunk_size",
        ),
    )

    ingestion_max_chunks: int = Field(
        default=5000,
        gt=0,
        validation_alias=AliasChoices(
            "INGESTION_MAX_CHUNKS",
            "ingestion_max_chunks",
        ),
    )

    ingestion_max_retries: int = Field(
        default=2,
        ge=0,
        le=10,
        validation_alias=AliasChoices(
            "INGESTION_MAX_RETRIES",
            "ingestion_max_retries",
        ),
    )

    @model_validator(mode="after")
    def validate_ingestion_settings(self) -> Self:
        if (
            self.rag_max_context_tokens + self.llm_max_output_tokens
            >= self.llm_context_window
        ):
            raise ValueError("LLM context must leave room for prompt and question")
        if self.rag_top_k > self.rag_max_top_k:
            raise ValueError("Default top k exceeds maximum")
        if self.ingestion_chunk_overlap >= self.ingestion_chunk_size:
            raise ValueError("Ingestion overlap must be smaller than chunk size")

        if self.ingestion_min_chunk_size > self.ingestion_chunk_size:
            raise ValueError("Minimum chunk size exceeds maximum")

        return self


def get_settings() -> Settings:
    return Settings()
