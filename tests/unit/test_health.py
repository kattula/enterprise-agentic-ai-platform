from enterprise_agentic_ai_platform.core.health import (
    get_health_status,
)


def test_health_status() -> None:
    result = get_health_status()

    assert result["status"] == "ok"
    assert "application" in result
    assert "environment" in result
