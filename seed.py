"""Seed script: creates the first admin user.

Usage:
    python seed.py
    python seed.py --email custom@example.com
"""
import asyncio
import argparse
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.models.user import User
from app.models.user_permission import UserPermission


async def seed(email: str) -> None:
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        if user:
            user.is_admin = True
            user.is_active = True
            print(f"Updated existing user '{email}' → is_admin=True")
        else:
            user = User(email=email, is_admin=True, is_active=True, plan="admin",
                        created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))
            db.add(user)
            await db.flush()
            db.add(UserPermission(user_id=user.id, can_use_vpn=True))
            print(f"Created admin user '{email}'")
        await db.commit()
    print("Done. Sign in at http://localhost:8000/admin/login")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", default=settings.FIRST_ADMIN_EMAIL)
    args = parser.parse_args()
    asyncio.run(seed(args.email))
