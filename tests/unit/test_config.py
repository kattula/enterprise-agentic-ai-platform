import pytest
from pydantic import ValidationError

from enterprise_agentic_ai_platform.core.config import (
    Settings,
)


def test_default_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("APP_ENVIRONMENT", raising=False)

    settings = Settings(_env_file=None)

    assert settings.environment == "development"


def test_environment_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENVIRONMENT", "production")

    settings = Settings(_env_file=None)

    assert settings.environment == "production"


def test_invalid_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENVIRONMENT", "invalid")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
