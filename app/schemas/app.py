from pydantic import BaseModel


class AppVersionOut(BaseModel):
    """Public app-release info used by clients to decide whether to update."""

    latest_version_code: int
    latest_version_name: str
    min_supported_version_code: int
    apk_url: str | None = None
    sha256: str | None = None
    notes: str = ""

    model_config = {"from_attributes": True}
