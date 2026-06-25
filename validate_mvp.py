"""End-to-end MVP validation against the real backend (in-process ASGI).

Exercises the backend-observable half of every Stage 6 scenario. Run with:
    DATABASE_URL=sqlite+aiosqlite:///./mvp.db python validate_mvp.py
"""
import asyncio
import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./mvp.db")

from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.db.base import AsyncSessionLocal, Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.login_code import LoginCode  # noqa: E402
from app.models.user import User  # noqa: E402
from seed import seed  # noqa: E402

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = ""):
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


async def latest_code(email: str) -> str:
    async with AsyncSessionLocal() as db:
        r = await db.execute(
            select(LoginCode).where(LoginCode.email == email).order_by(LoginCode.created_at.desc())
        )
        return r.scalars().first().code


async def user_id(email: str) -> int:
    async with AsyncSessionLocal() as db:
        r = await db.execute(select(User).where(User.email == email))
        return r.scalar_one().id


async def login(client: AsyncClient, email: str, platform: str) -> dict:
    await client.post("/api/auth/request-code", json={"email": email})
    code = await latest_code(email)
    r = await client.post("/api/auth/verify-code", json={
        "email": email, "code": code,
        "device_id": f"{platform}-dev-1", "platform": platform, "app_version": "1.0.0",
    })
    return r.json()


async def main():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    # Scenario 1: admin exists (seeded) and a user account is creatable/manageable.
    await seed("admin@example.com")
    transport = ASGITransport(app=app)

    USER = "user@example.com"
    # Admin pastes a real share URL; backend parses it to config_json AND stores the raw URL.
    share_url = "vless://11111111-1111-1111-1111-111111111111@de1.example.com:443?security=tls&sni=de1.example.com&type=ws&path=%2F#Germany1"

    async with AsyncClient(transport=transport, base_url="http://t") as api:
        # Scenario 2 & 5: email-code login (android + desktop share the same API)
        tok_android = await login(api, USER, "android")
        check("2. Android email-code login issues tokens",
              bool(tok_android.get("access_token")) and bool(tok_android.get("refresh_token")),
              f"user can_use_vpn={tok_android.get('user', {}).get('can_use_vpn')}")
        access = tok_android["access_token"]
        auth = {"Authorization": f"Bearer {access}"}

        # Before access granted: configs must be blocked (403)
        r = await api.get("/api/vpn/configs", headers=auth)
        check("11/12/13 pre-grant: configs blocked without can_use_vpn (403)", r.status_code == 403,
              f"status={r.status_code}")

        uid = await user_id(USER)

    # Admin panel: scenario 1 (manage user) + create server + grant access
    async with AsyncClient(transport=transport, base_url="http://t") as adm:
        r = await adm.post("/admin/login", data={"email": "admin@example.com"})
        admin_ok = r.status_code in (303, 302) and "admin_session" in adm.cookies
        check("1. Admin logs into admin panel", admin_ok, f"status={r.status_code}")

        # User appears in admin user list (was auto-created on first code request)
        r = await adm.get("/admin/users")
        check("1. New user is visible/manageable in admin panel",
              r.status_code == 200 and USER in r.text)

        # Admin creates a VPN server by pasting a share URL (scenario 8 setup)
        r = await adm.post("/admin/servers/new", data={
            "name": "Germany 1", "location": "Germany", "country_code": "DE",
            "priority": "10", "is_active": "on", "server_url": share_url, "config_json": "{}",
        })
        check("8. Admin creates a VPN server from a share URL", r.status_code in (303, 302), f"status={r.status_code}")

        # Admin grants can_use_vpn to the user
        r = await adm.post(f"/admin/users/{uid}", data={
            "is_active": "on", "can_use_vpn": "on", "expires_at": "",
        })
        check("1. Admin grants can_use_vpn to user", r.status_code in (303, 302))

    async with AsyncClient(transport=transport, base_url="http://t") as api:
        tok = await login(api, USER, "android")
        auth = {"Authorization": f"Bearer {tok['access_token']}"}
        check("2. verify-code now reports can_use_vpn=true",
              tok["user"]["can_use_vpn"] is True)

        # Scenario 3 & 6: download configs
        r = await api.get("/api/vpn/configs", headers=auth)
        body = r.json()
        cfg_ok = (
            r.status_code == 200
            and len(body["configs"]) == 1
            and body["configs"][0]["name"] == "Germany 1"
            and body["configs"][0]["country_code"] == "DE"
            and body["configs"][0]["priority"] == 10
            and isinstance(body["configs"][0]["config"], dict)
        )
        check("3/6. Client downloads configs with name/location/country/priority/config",
              cfg_ok, f"status={r.status_code}, count={len(body.get('configs', []))}")

        # Stage 7: share_url is returned so Xray clients (v2rayN/v2rayNG) import natively
        check("S7. configs include share_url for Xray-native import",
              body["configs"][0].get("share_url") == share_url,
              f"share_url={body['configs'][0].get('share_url')!r}")

        # Scenario 9/10 (version mechanism): version endpoint matches embedded version
        rv = await api.get("/api/vpn/configs/version", headers=auth)
        v1 = rv.json()["version"]
        check("9/10. version endpoint matches /configs version",
              rv.status_code == 200 and v1 == body["version"], f"version={v1}")

        # Desktop login records a separate device, same access
        tok_d = await login(api, USER, "desktop")
        rd = await api.get("/api/vpn/configs", headers={"Authorization": f"Bearer {tok_d['access_token']}"})
        check("5/7. Desktop login + downloads same configs",
              rd.status_code == 200 and len(rd.json()["configs"]) == 1)

    # Scenario 8 cont.: admin updates config_json -> version changes
    await asyncio.sleep(1.1)  # version has 1-second resolution (max updated_at timestamp)
    async with AsyncClient(transport=transport, base_url="http://t") as adm:
        await adm.post("/admin/login", data={"email": "admin@example.com"})
        # find server id
        r = await adm.get("/admin/servers")
        # edit server 1 (first created) by pasting an updated share URL
        new_url = share_url.replace("de1.example.com", "de1-new.example.com")
        r = await adm.post("/admin/servers/1/edit", data={
            "name": "Germany 1", "location": "Germany", "country_code": "DE",
            "priority": "10", "is_active": "on", "server_url": new_url, "config_json": "{}",
        })
        check("8. Admin updates server config", r.status_code in (303, 302))

    async with AsyncClient(transport=transport, base_url="http://t") as api:
        tok = await login(api, USER, "android")
        auth = {"Authorization": f"Bearer {tok['access_token']}"}
        rv = await api.get("/api/vpn/configs/version", headers=auth)
        v2 = rv.json()["version"]
        check("9/10. version changes after config update (clients re-download)",
              v2 != v1, f"v1={v1} -> v2={v2}")
        rc = await api.get("/api/vpn/configs", headers=auth)
        check("9/10. updated config delivered",
              "de1-new.example.com" in rc.text)

    # Scenario 11: admin disables can_use_vpn -> 12/13 clients blocked (403)
    async with AsyncClient(transport=transport, base_url="http://t") as adm:
        await adm.post("/admin/login", data={"email": "admin@example.com"})
        r = await adm.post(f"/admin/users/{uid}", data={"is_active": "on", "expires_at": ""})  # can_use_vpn omitted = off
        check("11. Admin disables can_use_vpn", r.status_code in (303, 302))

    async with AsyncClient(transport=transport, base_url="http://t") as api:
        tok = await login(api, USER, "android")
        auth = {"Authorization": f"Bearer {tok['access_token']}"}
        r = await api.get("/api/vpn/configs", headers=auth)
        check("12/13. configs blocked after revoke (403 -> clients block VPN)",
              r.status_code == 403, f"status={r.status_code}")
        rv = await api.get("/api/vpn/configs/version", headers=auth)
        check("12/13. version endpoint also 403 after revoke",
              rv.status_code == 403, f"status={rv.status_code}")

    # 6. 401 handling: a bogus/expired token
    async with AsyncClient(transport=transport, base_url="http://t") as api:
        r = await api.get("/api/vpn/configs", headers={"Authorization": "Bearer not-a-real-token"})
        check("6. Invalid token rejected (401)", r.status_code == 401, f"status={r.status_code}")

    # App auto-update: admin sets a release, public endpoint serves it
    async with AsyncClient(transport=transport, base_url="http://t") as adm:
        await adm.post("/admin/login", data={"email": "admin@example.com"})
        r = await adm.post("/admin/app-releases/android/edit", data={
            "latest_version_code": "740", "latest_version_name": "2.2.6",
            "min_supported_version_code": "736", "apk_url": "https://example.com/app.apk",
            "sha256": "", "notes": "Bug fixes", "is_active": "on",
        })
        check("APP. Admin sets android app release", r.status_code in (303, 302), f"status={r.status_code}")

    async with AsyncClient(transport=transport, base_url="http://t") as api:
        # Public (no auth) endpoint returns the release info
        r = await api.get("/api/app/version?platform=android")
        body = r.json()
        check("APP. /api/app/version is public and returns release",
              r.status_code == 200
              and body["latest_version_code"] == 740
              and body["min_supported_version_code"] == 736
              and body["apk_url"] == "https://example.com/app.apk",
              f"status={r.status_code}")
        # Unconfigured platform → 404 (client treats as 'no update info', proceeds)
        r2 = await api.get("/api/app/version?platform=desktop")
        check("APP. unconfigured platform returns 404", r2.status_code == 404, f"status={r2.status_code}")

    print("\n==== SUMMARY ====")
    passed = sum(1 for _, ok, _ in results if ok)
    print(f"{passed}/{len(results)} backend-observable checks passed")
    for name, ok, _ in results:
        if not ok:
            print(f"  FAILED: {name}")


if __name__ == "__main__":
    asyncio.run(main())
