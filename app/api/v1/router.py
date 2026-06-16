from fastapi import APIRouter

from app.api.v1 import auth, me, vpn

router = APIRouter(prefix="/api")
router.include_router(auth.router)
router.include_router(vpn.router)
router.include_router(me.router)
