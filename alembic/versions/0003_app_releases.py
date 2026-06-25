"""add app_releases table

Revision ID: 0003
Revises: 0002
Create Date: 2026-06-23
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_releases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("platform", sa.String(20), nullable=False, unique=True),
        sa.Column("latest_version_code", sa.Integer(), default=0),
        sa.Column("latest_version_name", sa.String(50), default=""),
        sa.Column("min_supported_version_code", sa.Integer(), default=0),
        sa.Column("apk_url", sa.Text(), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("notes", sa.Text(), default=""),
        sa.Column("is_active", sa.Boolean(), default=True),
        sa.Column("created_at", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_app_releases_platform", "app_releases", ["platform"])


def downgrade() -> None:
    op.drop_index("ix_app_releases_platform", "app_releases")
    op.drop_table("app_releases")
