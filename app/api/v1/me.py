from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.deps import get_current_user
from app.db.base import get_db
from app.models.user import User
from app.schemas.user import MeOut

router = APIRouter(tags=["user"])


@router.get("/me", response_model=MeOut)
async def me(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(User).options(selectinload(User.permission)).where(User.id == current_user.id)
    )
    user = result.scalar_one()
    perm = user.permission
    return MeOut(
        id=user.id,
        email=user.email,
        plan=user.plan,
        is_active=user.is_active,
        is_admin=user.is_admin,
        can_use_vpn=perm.can_use_vpn if perm else False,
        expires_at=perm.expires_at if perm else None,
        last_login_at=user.last_login_at,
    )
