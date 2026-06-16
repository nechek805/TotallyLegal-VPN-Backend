from datetime import datetime
from typing import Any

from pydantic import BaseModel


class VpnConfigItem(BaseModel):
    id: int
    name: str
    location: str
    country_code: str
    priority: int
    config: Any

    model_config = {"from_attributes": True}


class VpnConfigsOut(BaseModel):
    version: int
    updated_at: datetime
    configs: list[VpnConfigItem]


class VersionOut(BaseModel):
    version: int
