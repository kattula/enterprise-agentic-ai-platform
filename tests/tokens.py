import secrets
import time

import jwt

KEY = secrets.token_hex(32)


def headers(tenant: str) -> dict[str, str]:
    token = jwt.encode(
        dict(
            sub="tester",
            tenant_id=tenant,
            exp=int(time.time()) + 3600,
            iss="platform-local",
            aud="platform-api",
        ),
        KEY,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}
