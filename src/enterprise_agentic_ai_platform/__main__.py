import json
import logging

from enterprise_agentic_ai_platform.core.config import (
    get_settings,
)
from enterprise_agentic_ai_platform.core.health import (
    get_health_status,
)
from enterprise_agentic_ai_platform.core.logging import (
    configure_logging,
)


def main() -> None:
    settings = get_settings()
    configure_logging(
        settings.log_level, settings.otel_service_name, settings.log_format
    )

    logger = logging.getLogger(__package__)
    logger.info("Application foundation initialized")

    print(json.dumps(get_health_status(), indent=2))


if __name__ == "__main__":
    main()
