from enterprise_agentic_ai_platform.core.config import (
    get_settings,
)


def get_health_status() -> dict[str, str]:
    settings = get_settings()

    return {
        "status": "ok",
        "application": settings.app_name,
        "environment": settings.environment,
    }
