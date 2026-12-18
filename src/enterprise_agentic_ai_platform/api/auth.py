import re
from typing import Annotated

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..core.config import Settings
from ..core.identity import AuthenticatedTenantContext as AuthenticatedTenantContext
from ..ingestion.storage.local import validate_tenant_id
from .errors import ApiError


def verify_token(token: str, settings: Settings) -> AuthenticatedTenantContext:
    secret = settings.jwt_secret
    if not secret or len(secret.get_secret_value().strip().encode()) < 32:
        raise ApiError(503, "AUTH_UNAVAILABLE", "Authentication unavailable.")
    try:
        if not re.fullmatch(r"[\w-]+\.[\w-]+\.[\w-]+", token, re.ASCII):
            raise ValueError
        claims = jwt.decode(
            token,
            secret.get_secret_value(),
            algorithms=["HS256"],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={"require": ["exp", "iss", "aud", "sub", "tenant_id"]},
        )
        user, tenant = claims["sub"], claims["tenant_id"]
        if not isinstance(user, str) or not user.strip() or not isinstance(tenant, str):
            raise ValueError
        validate_tenant_id(tenant)
        return AuthenticatedTenantContext(user_id=user, tenant_id=tenant)
    except (
        jwt.InvalidTokenError,
        ValueError,
        TypeError,
        OverflowError,
        RecursionError,
    ):
        raise ApiError(401, "UNAUTHORIZED", "Invalid credentials.") from None


def authenticate(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> AuthenticatedTenantContext:
    if credentials is None or len(request.headers.getlist("authorization")) != 1:
        raise ApiError(401, "UNAUTHORIZED", "Bearer credentials required.")
    return verify_token(credentials.credentials, request.app.state.settings)


TenantDependency = Annotated[AuthenticatedTenantContext, Depends(authenticate)]
