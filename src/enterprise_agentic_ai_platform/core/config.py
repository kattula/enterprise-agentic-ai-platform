from pathlib import Path
from typing import Literal, Self

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Enterprise Agentic AI Platform"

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
        if self.ingestion_chunk_overlap >= self.ingestion_chunk_size:
            raise ValueError("Ingestion overlap must be smaller than chunk size")

        if self.ingestion_min_chunk_size > self.ingestion_chunk_size:
            raise ValueError("Minimum chunk size exceeds maximum")

        return self


def get_settings() -> Settings:
    return Settings()
