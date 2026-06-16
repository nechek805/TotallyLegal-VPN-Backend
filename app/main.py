from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.api.v1.router import router as api_router
from app.admin.router import router as admin_router

app = FastAPI(title="TotallyLegal VPN API", version="1.0.0", docs_url="/docs", redoc_url="/redoc")

app.include_router(api_router)
app.include_router(admin_router)


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse("/admin/login")
