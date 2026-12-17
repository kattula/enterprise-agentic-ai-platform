import pytest
from pydantic import ValidationError

from enterprise_agentic_ai_platform.core.config import Settings


def test_default_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    monkeypatch.delenv("APP_ENVIRONMENT", raising=False)
    monkeypatch.delenv("APP_DEBUG", raising=False)

    settings = Settings(_env_file=None)

    assert settings.environment == "development"
    assert settings.debug is False


def test_environment_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    monkeypatch.setenv("APP_ENVIRONMENT", "production")

    settings = Settings(_env_file=None)

    assert settings.environment == "production"


def test_explicit_configuration_override() -> None:

    settings = Settings(
        environment="testing",
        debug=True,
        _env_file=None,
    )

    assert settings.environment == "testing"
    assert settings.debug is True


def test_invalid_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    monkeypatch.setenv("APP_ENVIRONMENT", "invalid")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_invalid_log_level(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    monkeypatch.setenv("APP_LOG_LEVEL", "invalid")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_retrieval_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RETRIEVAL_MODE", "hybrid")
    monkeypatch.setenv("DENSE_TOP_K", "12")
    monkeypatch.setenv("RAG_TOP_K", "4")
    settings = Settings(_env_file=None)
    assert (settings.retrieval_mode, settings.dense_top_k, settings.rag_top_k) == (
        "hybrid",
        12,
        4,
    )
    for name in ("DENSE_TOP_K", "SPARSE_TOP_K", "FUSED_TOP_K", "RRF_K"):
        with monkeypatch.context() as env:
            env.setenv(name, "0")
            with pytest.raises(ValueError):
                Settings(_env_file=None)
