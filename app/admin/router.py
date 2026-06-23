import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.admin.auth import create_session, delete_session, get_session, require_admin_session
from app.db.base import get_db
from app.models.user import User
from app.models.user_permission import UserPermission
from app.models.vpn_server import VpnServer
from app.services.share_url import ShareUrlError, normalize_share_url

router = APIRouter(prefix="/admin", tags=["admin"])
templates = Jinja2Templates(directory="app/templates/admin")


# ── Login ─────────────────────────────────────────────────────────────────────

@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"request": request, "error": None})


@router.post("/login")
async def login_submit(
    request: Request,
    email: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.email == email, User.is_admin == True, User.is_active == True))
    user = result.scalar_one_or_none()
    if not user:
        return templates.TemplateResponse(request, "login.html", {"request": request, "error": "Not an admin or user not found"}, status_code=400)
    token = create_session(user.id, user.email)
    response = RedirectResponse("/admin/users", status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie("admin_session", token, httponly=True, samesite="lax", max_age=3600 * 8)
    return response


@router.get("/logout")
async def logout(response: Response, admin_session: str | None = None):
    if admin_session:
        delete_session(admin_session)
    resp = RedirectResponse("/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    resp.delete_cookie("admin_session")
    return resp


# ── Users ─────────────────────────────────────────────────────────────────────

@router.get("/users", response_class=HTMLResponse)
async def users_list(
    request: Request,
    session: dict = Depends(require_admin_session),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).options(selectinload(User.permission)).order_by(User.id))
    users = result.scalars().all()
    return templates.TemplateResponse(request, "users_list.html", {"request": request, "users": users, "session": session})


@router.get("/users/{user_id}", response_class=HTMLResponse)
async def user_detail(
    user_id: int,
    request: Request,
    session: dict = Depends(require_admin_session),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).options(selectinload(User.permission), selectinload(User.devices)).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        return HTMLResponse("User not found", status_code=404)
    servers_result = await db.execute(select(VpnServer).order_by(VpnServer.priority))
    servers = servers_result.scalars().all()
    allowed_ids = json.loads(user.permission.allowed_server_ids) if user.permission and user.permission.allowed_server_ids else []
    return templates.TemplateResponse(request, "user_detail.html", {
        "request": request, "user": user, "session": session,
        "servers": servers, "allowed_ids": allowed_ids,
    })


@router.post("/users/{user_id}")
async def user_update(
    user_id: int,
    is_active: str = Form(default="off"),
    can_use_vpn: str = Form(default="off"),
    expires_at: str = Form(default=""),
    allowed_server_ids: list[int] = Form(default=[]),
    session: dict = Depends(require_admin_session),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).options(selectinload(User.permission)).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        return HTMLResponse("User not found", status_code=404)

    user.is_active = is_active == "on"
    user.updated_at = datetime.now(timezone.utc)

    if not user.permission:
        user.permission = UserPermission(user_id=user.id)
        db.add(user.permission)

    user.permission.can_use_vpn = can_use_vpn == "on"
    user.permission.allowed_server_ids = json.dumps(allowed_server_ids)
    user.permission.expires_at = datetime.fromisoformat(expires_at) if expires_at else None

    await db.commit()
    return RedirectResponse(f"/admin/users/{user_id}", status_code=status.HTTP_303_SEE_OTHER)


# ── Servers ───────────────────────────────────────────────────────────────────

@router.get("/servers", response_class=HTMLResponse)
async def servers_list(
    request: Request,
    session: dict = Depends(require_admin_session),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(VpnServer).order_by(VpnServer.priority))
    servers = result.scalars().all()
    return templates.TemplateResponse(request, "servers_list.html", {"request": request, "servers": servers, "session": session})


def _resolve_server_fields(server_url: str, config_json: str) -> tuple[str, str | None]:
    """Resolves the (config_json, share_url) to store for a server.

    Primary path: the admin pastes an Xray share link → it is stored as the
    share_url and clients import it natively (config_json stays an empty object).
    Advanced path: the admin pastes a raw Xray config JSON → stored verbatim.

    Raises ShareUrlError or json.JSONDecodeError on bad input.
    """
    if server_url.strip():
        return "{}", normalize_share_url(server_url)
    config_json = config_json.strip() or "{}"
    json.loads(config_json)  # validate
    return config_json, None


@router.get("/servers/new", response_class=HTMLResponse)
async def server_new(
    request: Request,
    session: dict = Depends(require_admin_session),
):
    values = {
        "id": None, "name": "", "location": "", "country_code": "",
        "priority": 10, "is_active": True, "config_json": "{}", "server_url": "",
    }
    return templates.TemplateResponse(request, "server_form.html", {
        "request": request, "values": values, "form_action": "/admin/servers/new",
        "session": session, "error": None,
    })


@router.post("/servers/new")
async def server_create(
    request: Request,
    name: str = Form(...),
    location: str = Form(...),
    country_code: str = Form(...),
    priority: int = Form(10),
    is_active: str = Form(default="off"),
    server_url: str = Form(default=""),
    config_json: str = Form(default="{}"),
    session: dict = Depends(require_admin_session),
    db: AsyncSession = Depends(get_db),
):
    values = {
        "id": None, "name": name, "location": location, "country_code": country_code,
        "priority": priority, "is_active": is_active == "on",
        "config_json": config_json, "server_url": server_url,
    }
    try:
        resolved_json, resolved_share_url = _resolve_server_fields(server_url, config_json)
    except ShareUrlError as exc:
        return templates.TemplateResponse(request, "server_form.html", {
            "request": request, "values": values, "form_action": "/admin/servers/new",
            "session": session, "error": f"Could not parse share link: {exc}",
        }, status_code=400)
    except json.JSONDecodeError:
        return templates.TemplateResponse(request, "server_form.html", {
            "request": request, "values": values, "form_action": "/admin/servers/new",
            "session": session, "error": "Invalid JSON config",
        }, status_code=400)

    s = VpnServer(name=name, location=location, country_code=country_code[:2].upper(),
                  priority=priority, is_active=is_active == "on", config_json=resolved_json,
                  share_url=resolved_share_url)
    db.add(s)
    await db.commit()
    return RedirectResponse("/admin/servers", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/servers/{server_id}/edit", response_class=HTMLResponse)
async def server_edit(
    server_id: int,
    request: Request,
    session: dict = Depends(require_admin_session),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(VpnServer).where(VpnServer.id == server_id))
    server = result.scalar_one_or_none()
    if not server:
        return HTMLResponse("Server not found", status_code=404)
    values = {
        "id": server.id, "name": server.name, "location": server.location,
        "country_code": server.country_code, "priority": server.priority,
        "is_active": server.is_active, "config_json": server.config_json,
        "server_url": server.share_url or "",
    }
    return templates.TemplateResponse(request, "server_form.html", {
        "request": request, "values": values, "form_action": f"/admin/servers/{server.id}/edit",
        "session": session, "error": None,
    })


@router.post("/servers/{server_id}/edit")
async def server_update(
    server_id: int,
    request: Request,
    name: str = Form(...),
    location: str = Form(...),
    country_code: str = Form(...),
    priority: int = Form(10),
    is_active: str = Form(default="off"),
    server_url: str = Form(default=""),
    config_json: str = Form(default="{}"),
    session: dict = Depends(require_admin_session),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(VpnServer).where(VpnServer.id == server_id))
    server = result.scalar_one_or_none()
    if not server:
        return HTMLResponse("Server not found", status_code=404)

    values = {
        "id": server_id, "name": name, "location": location, "country_code": country_code,
        "priority": priority, "is_active": is_active == "on",
        "config_json": config_json, "server_url": server_url,
    }
    try:
        resolved_json, resolved_share_url = _resolve_server_fields(server_url, config_json)
    except ShareUrlError as exc:
        return templates.TemplateResponse(request, "server_form.html", {
            "request": request, "values": values, "form_action": f"/admin/servers/{server_id}/edit",
            "session": session, "error": f"Could not parse share link: {exc}",
        }, status_code=400)
    except json.JSONDecodeError:
        return templates.TemplateResponse(request, "server_form.html", {
            "request": request, "values": values, "form_action": f"/admin/servers/{server_id}/edit",
            "session": session, "error": "Invalid JSON config",
        }, status_code=400)

    server.name = name
    server.location = location
    server.country_code = country_code[:2].upper()
    server.priority = priority
    server.is_active = is_active == "on"
    server.config_json = resolved_json
    server.share_url = resolved_share_url
    server.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return RedirectResponse("/admin/servers", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/servers/{server_id}/delete")
async def server_delete(
    server_id: int,
    session: dict = Depends(require_admin_session),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(VpnServer).where(VpnServer.id == server_id))
    server = result.scalar_one_or_none()
    if not server:
        return HTMLResponse("Server not found", status_code=404)
    await db.delete(server)
    await db.commit()
    return RedirectResponse("/admin/servers", status_code=status.HTTP_303_SEE_OTHER)
