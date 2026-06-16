from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.db.base import get_db
from app.models.user import User
from app.schemas.vpn import VpnConfigsOut, VersionOut
from app.services import vpn as vpn_svc

router = APIRouter(prefix="/vpn", tags=["vpn"])


@router.get("/configs", response_model=VpnConfigsOut)
async def get_configs(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await vpn_svc.get_configs(db, user)


@router.get("/configs/version", response_model=VersionOut)
async def get_version(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await vpn_svc.get_version(db, user)
