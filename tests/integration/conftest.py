import pytest

from tests.tokens import KEY


@pytest.fixture(autouse=True)
def local_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_JWT_SECRET", KEY)
    monkeypatch.setenv("APP_JWT_ISSUER", "platform-local")
    monkeypatch.setenv("APP_JWT_AUDIENCE", "platform-api")
