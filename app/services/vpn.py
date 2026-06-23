import json
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.user_permission import UserPermission
from app.models.vpn_server import VpnServer
from app.schemas.vpn import VpnConfigItem, VpnConfigsOut, VersionOut


async def _get_permission(db: AsyncSession, user: User) -> UserPermission | None:
    result = await db.execute(select(UserPermission).where(UserPermission.user_id == user.id))
    return result.scalar_one_or_none()


def _ensure_vpn_access(perm: UserPermission | None) -> None:
    """Authoritative VPN-access gate. Raises 403 when the user may not use the VPN.

    A user is blocked when they have no permission row, can_use_vpn is false, or
    their access has expired. Clients treat this 403 as 'access revoked'.
    """
    if perm is None or not perm.can_use_vpn:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="VPN access not granted")
    if perm.expires_at is not None:
        expires = perm.expires_at
        if expires.tzinfo is None:
            # SQLite stores naive datetimes — assume UTC for comparison.
            expires = expires.replace(tzinfo=timezone.utc)
        if expires < datetime.now(timezone.utc):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="VPN access expired")


def _apply_allowed_filter(query, perm: UserPermission | None):
    """Restrict a VpnServer query to the servers the user is permitted to use."""
    if perm and perm.allowed_server_ids and perm.allowed_server_ids != "[]":
        allowed = json.loads(perm.allowed_server_ids)
        if allowed:
            query = query.where(VpnServer.id.in_(allowed))
    return query


def _version_of(servers: list[VpnServer]) -> int:
    """Config version = latest updated_at (unix seconds) across the given servers; 0 if none."""
    if not servers:
        return 0
    return int(max(s.updated_at for s in servers).timestamp())


async def _allowed_active_servers(db: AsyncSession, user: User, *, ordered: bool) -> list[VpnServer]:
    perm = await _get_permission(db, user)
    _ensure_vpn_access(perm)  # 403 if the user may not use the VPN
    query = select(VpnServer).where(VpnServer.is_active == True)
    if ordered:
        query = query.order_by(VpnServer.priority)
    query = _apply_allowed_filter(query, perm)
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_configs(db: AsyncSession, user: User) -> VpnConfigsOut:
    servers = await _allowed_active_servers(db, user, ordered=True)

    configs = [
        VpnConfigItem(
            id=s.id,
            name=s.name,
            location=s.location,
            country_code=s.country_code,
            priority=s.priority,
            config=json.loads(s.config_json),
            share_url=s.share_url,
        )
        for s in servers
    ]

    version = _version_of(servers)
    updated_at = (
        max(s.updated_at for s in servers) if servers else datetime.fromtimestamp(0, tz=timezone.utc)
    )
    return VpnConfigsOut(version=version, updated_at=updated_at, configs=configs)


async def get_version(db: AsyncSession, user: User) -> VersionOut:
    # Must use the exact same filtered set as get_configs so the version a client
    # stores after a sync matches what this endpoint reports next time.
    servers = await _allowed_active_servers(db, user, ordered=False)
    return VersionOut(version=_version_of(servers))
