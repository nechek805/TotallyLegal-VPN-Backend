import json
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.login_code import LoginCode
from app.models.vpn_server import VpnServer
from app.models.user_permission import UserPermission
from app.models.user import User
from tests.conftest import TestSession


async def _grant_vpn(email: str, can_use_vpn: bool = True) -> None:
    async with TestSession() as db:
        result = await db.execute(select(User).where(User.email == email))
        user = result.scalar_one()
        perm_result = await db.execute(select(UserPermission).where(UserPermission.user_id == user.id))
        perm = perm_result.scalar_one()
        perm.can_use_vpn = can_use_vpn
        await db.commit()


async def _login(client: AsyncClient, email: str = "vpn@example.com", grant: bool = True) -> str:
    await client.post("/api/auth/request-code", json={"email": email})
    async with TestSession() as db:
        result = await db.execute(select(LoginCode).where(LoginCode.email == email))
        lc = result.scalar_one()
    resp = await client.post("/api/auth/verify-code", json={
        "email": email, "code": lc.code,
        "device_id": "d1", "platform": "android", "app_version": "1.0.0",
    })
    if grant:
        await _grant_vpn(email)
    return resp.json()["access_token"]


@pytest.mark.asyncio
async def test_configs_forbidden_when_vpn_disabled(client: AsyncClient):
    """can_use_vpn=false must yield 403 on both VPN endpoints (access revoked)."""
    token = await _login(client, "revoked@example.com", grant=False)
    headers = {"Authorization": f"Bearer {token}"}
    assert (await client.get("/api/vpn/configs", headers=headers)).status_code == 403
    assert (await client.get("/api/vpn/configs/version", headers=headers)).status_code == 403


@pytest.mark.asyncio
async def test_configs_forbidden_when_access_expired(client: AsyncClient):
    """An expired permission must yield 403 even if can_use_vpn is true."""
    from datetime import datetime, timezone, timedelta
    token = await _login(client, "expired@example.com")
    async with TestSession() as db:
        result = await db.execute(select(User).where(User.email == "expired@example.com"))
        user = result.scalar_one()
        perm_result = await db.execute(select(UserPermission).where(UserPermission.user_id == user.id))
        perm = perm_result.scalar_one()
        perm.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        await db.commit()
    headers = {"Authorization": f"Bearer {token}"}
    assert (await client.get("/api/vpn/configs", headers=headers)).status_code == 403


@pytest.mark.asyncio
async def test_configs_requires_auth(client: AsyncClient):
    resp = await client.get("/api/vpn/configs")
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_configs_empty(client: AsyncClient):
    token = await _login(client)
    resp = await client.get("/api/vpn/configs", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["configs"] == []


@pytest.mark.asyncio
async def test_configs_returns_active_servers(client: AsyncClient):
    async with TestSession() as db:
        db.add(VpnServer(name="DE1", location="Germany", country_code="DE", priority=1,
                         is_active=True, config_json='{"outbound":"vless"}'))
        db.add(VpnServer(name="US1", location="USA", country_code="US", priority=2,
                         is_active=False, config_json='{}'))
        await db.commit()

    token = await _login(client)
    resp = await client.get("/api/vpn/configs", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["configs"]) == 1
    assert data["configs"][0]["name"] == "DE1"
    assert data["configs"][0]["config"] == {"outbound": "vless"}


@pytest.mark.asyncio
async def test_version_endpoint(client: AsyncClient):
    token = await _login(client)
    resp = await client.get("/api/vpn/configs/version", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert "version" in resp.json()


@pytest.mark.asyncio
async def test_version_matches_configs_version(client: AsyncClient):
    """The /version endpoint must report the same value embedded in /configs,
    otherwise clients re-download on every check."""
    async with TestSession() as db:
        db.add(VpnServer(name="DE1", location="Germany", country_code="DE", priority=1,
                         is_active=True, config_json='{"outbounds":[]}'))
        await db.commit()

    token = await _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    cfg = await client.get("/api/vpn/configs", headers=headers)
    ver = await client.get("/api/vpn/configs/version", headers=headers)
    assert cfg.json()["version"] == ver.json()["version"]


@pytest.mark.asyncio
async def test_version_respects_user_permissions(client: AsyncClient):
    """A user restricted to a subset of servers must get a version computed only
    from their allowed servers (so it matches their /configs payload)."""
    async with TestSession() as db:
        s1 = VpnServer(name="DE1", location="Germany", country_code="DE", priority=1,
                       is_active=True, config_json='{"outbounds":[]}')
        s2 = VpnServer(name="US1", location="USA", country_code="US", priority=2,
                       is_active=True, config_json='{"outbounds":[]}')
        db.add(s1)
        db.add(s2)
        await db.commit()
        await db.refresh(s1)
        allowed_id = s1.id

    token = await _login(client, "restricted@example.com")

    async with TestSession() as db:
        result = await db.execute(select(User).where(User.email == "restricted@example.com"))
        user = result.scalar_one()
        perm_result = await db.execute(select(UserPermission).where(UserPermission.user_id == user.id))
        perm = perm_result.scalar_one()
        perm.allowed_server_ids = json.dumps([allowed_id])
        await db.commit()

    headers = {"Authorization": f"Bearer {token}"}
    cfg = await client.get("/api/vpn/configs", headers=headers)
    ver = await client.get("/api/vpn/configs/version", headers=headers)

    assert len(cfg.json()["configs"]) == 1
    assert cfg.json()["version"] == ver.json()["version"]
