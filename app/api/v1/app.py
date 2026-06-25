from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.models.app_release import AppRelease
from app.schemas.app import AppVersionOut

router = APIRouter(prefix="/app", tags=["app"])


@router.get("/version", response_model=AppVersionOut)
async def get_app_version(
    platform: str = Query("android", description="Client platform: android or desktop"),
    db: AsyncSession = Depends(get_db),
):
    """Public (no auth) latest-release info so even an outdated or logged-out
    client can learn it must update."""
    result = await db.execute(
        select(AppRelease).where(AppRelease.platform == platform, AppRelease.is_active == True)
    )
    release = result.scalar_one_or_none()
    if release is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No release info for platform")
    return release
