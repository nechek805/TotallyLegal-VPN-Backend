import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.db.base import Base
from tests.conftest import TestSession
from app.models.login_code import LoginCode


@pytest.mark.asyncio
async def test_request_code_creates_user_and_code(client: AsyncClient):
    resp = await client.post("/api/auth/request-code", json={"email": "test@example.com"})
    assert resp.status_code == 204

    async with TestSession() as db:
        result = await db.execute(select(LoginCode).where(LoginCode.email == "test@example.com"))
        code = result.scalar_one_or_none()
    assert code is not None
    assert len(code.code) == 6


@pytest.mark.asyncio
async def test_verify_code_returns_tokens(client: AsyncClient):
    await client.post("/api/auth/request-code", json={"email": "test@example.com"})

    async with TestSession() as db:
        result = await db.execute(select(LoginCode).where(LoginCode.email == "test@example.com"))
        lc = result.scalar_one()

    resp = await client.post("/api/auth/verify-code", json={
        "email": "test@example.com",
        "code": lc.code,
        "device_id": "dev-123",
        "platform": "android",
        "app_version": "1.0.0",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["user"]["email"] == "test@example.com"


@pytest.mark.asyncio
async def test_verify_wrong_code_fails(client: AsyncClient):
    await client.post("/api/auth/request-code", json={"email": "test@example.com"})
    resp = await client.post("/api/auth/verify-code", json={
        "email": "test@example.com",
        "code": "000000",
        "device_id": "dev-123",
        "platform": "android",
        "app_version": "1.0.0",
    })
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_me_requires_auth(client: AsyncClient):
    resp = await client.get("/api/me")
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_me_returns_user(client: AsyncClient):
    await client.post("/api/auth/request-code", json={"email": "me@example.com"})
    async with TestSession() as db:
        result = await db.execute(select(LoginCode).where(LoginCode.email == "me@example.com"))
        lc = result.scalar_one()

    token_resp = await client.post("/api/auth/verify-code", json={
        "email": "me@example.com", "code": lc.code,
        "device_id": "d1", "platform": "desktop", "app_version": "1.0.0",
    })
    token = token_resp.json()["access_token"]

    resp = await client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["email"] == "me@example.com"
