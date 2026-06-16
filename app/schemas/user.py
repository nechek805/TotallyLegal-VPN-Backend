from datetime import datetime

from pydantic import BaseModel


class MeOut(BaseModel):
    id: int
    email: str
    plan: str
    is_active: bool
    is_admin: bool
    can_use_vpn: bool
    expires_at: datetime | None
    last_login_at: datetime | None

    model_config = {"from_attributes": True}
