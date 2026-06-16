from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.email import send_login_code
from app.core.security import create_access_token, create_refresh_token, decode_token, generate_login_code
from app.models.device import Device
from app.models.login_code import LoginCode
from app.models.user import User
from app.models.user_permission import UserPermission
from jose import JWTError
from fastapi import HTTPException, status


def _now():
    return datetime.now(timezone.utc)


async def _get_or_create_user(db: AsyncSession, email: str) -> User:
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if not user:
        user = User(email=email)
        db.add(user)
        await db.flush()
        perm = UserPermission(user_id=user.id, can_use_vpn=False)
        db.add(perm)
    return user


async def request_code(db: AsyncSession, email: str) -> None:
    await _get_or_create_user(db, email)
    code = generate_login_code()
    expires_at = _now() + timedelta(minutes=settings.LOGIN_CODE_EXPIRE_MINUTES)
    lc = LoginCode(email=email, code=code, expires_at=expires_at)
    db.add(lc)
    await db.commit()
    await send_login_code(email, code)


async def verify_code(
    db: AsyncSession,
    email: str,
    code: str,
    device_id: str,
    platform: str,
    app_version: str,
) -> tuple[str, str, User]:
    result = await db.execute(
        select(LoginCode)
        .where(LoginCode.email == email, LoginCode.code == code, LoginCode.used_at.is_(None))
        .order_by(LoginCode.created_at.desc())
    )
    lc = result.scalar_one_or_none()
    if lc is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired code")
    expires_at = lc.expires_at
    if expires_at.tzinfo is None:
        # SQLite stores naive datetimes — assume UTC for comparison.
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < _now():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired code")

    lc.used_at = _now()

    result2 = await db.execute(
        select(User).options(selectinload(User.permission)).where(User.email == email)
    )
    user = result2.scalar_one()
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")

    user.last_login_at = _now()

    # Upsert device
    dev_result = await db.execute(
        select(Device).where(Device.user_id == user.id, Device.device_id == device_id)
    )
    device = dev_result.scalar_one_or_none()
    if device:
        device.platform = platform
        device.app_version = app_version
        device.last_seen_at = _now()
    else:
        db.add(Device(user_id=user.id, device_id=device_id, platform=platform, app_version=app_version))

    await db.commit()
    await db.refresh(user)

    access_token = create_access_token(str(user.id))
    refresh_token = create_refresh_token(str(user.id))
    return access_token, refresh_token, user


async def refresh_tokens(db: AsyncSession, refresh_token: str) -> tuple[str, str, User]:
    try:
        payload = decode_token(refresh_token)
        if payload.get("type") != "refresh":
            raise ValueError
        user_id = int(payload["sub"])
    except (JWTError, ValueError, KeyError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    result = await db.execute(
        select(User).options(selectinload(User.permission)).where(User.id == user_id)
    )
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or disabled")

    return create_access_token(str(user_id)), create_refresh_token(str(user_id)), user
