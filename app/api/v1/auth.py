from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.schemas.auth import RefreshIn, RequestCodeIn, TokenOut, UserOut, VerifyCodeIn
from app.services import auth as auth_svc

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/request-code", status_code=204)
async def request_code(body: RequestCodeIn, db: AsyncSession = Depends(get_db)):
    await auth_svc.request_code(db, body.email)


@router.post("/verify-code", response_model=TokenOut)
async def verify_code(body: VerifyCodeIn, db: AsyncSession = Depends(get_db)):
    access, refresh, user = await auth_svc.verify_code(
        db, body.email, body.code, body.device_id, body.platform, body.app_version
    )
    can_use = user.permission.can_use_vpn if user.permission else False
    return TokenOut(
        access_token=access,
        refresh_token=refresh,
        user=UserOut(id=user.id, email=user.email, plan=user.plan, can_use_vpn=can_use),
    )


@router.post("/refresh", response_model=TokenOut)
async def refresh(body: RefreshIn, db: AsyncSession = Depends(get_db)):
    access, refresh, user = await auth_svc.refresh_tokens(db, body.refresh_token)
    can_use = user.permission.can_use_vpn if user.permission else False
    return TokenOut(
        access_token=access,
        refresh_token=refresh,
        user=UserOut(id=user.id, email=user.email, plan=user.plan, can_use_vpn=can_use),
    )


@router.post("/logout", status_code=204)
async def logout():
    # Stateless JWT — client discards tokens. Token blacklist can be added later.
    return
