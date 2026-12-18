from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TenantScope:
    """Server-selected scope for trusted offline jobs."""

    tenant_id: str


@dataclass(frozen=True, slots=True)
class AuthenticatedTenantContext(TenantScope):
    user_id: str
