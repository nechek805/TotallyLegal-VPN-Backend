from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _now():
    return datetime.now(timezone.utc)


class AppRelease(Base):
    """Latest published app release per platform, used for client auto-update.

    A client compares its own version_code against these values:
      - below ``min_supported_version_code`` → a CRITICAL/forced update
      - below ``latest_version_code``        → an OPTIONAL update
      - otherwise                            → up to date
    """

    __tablename__ = "app_releases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    platform: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)  # android / desktop
    latest_version_code: Mapped[int] = mapped_column(Integer, default=0)
    latest_version_name: Mapped[str] = mapped_column(String(50), default="")
    min_supported_version_code: Mapped[int] = mapped_column(Integer, default=0)
    apk_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
