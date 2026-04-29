from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.models import Role, User
from app.db.session import SessionLocal, engine


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    settings = get_settings()
    if settings.admin_bootstrap_email:
        async with SessionLocal() as session:
            existing = await session.scalar(select(User).where(User.email == settings.admin_bootstrap_email))
            if not existing:
                admin = User(
                    email=settings.admin_bootstrap_email,
                    full_name="Bootstrap Admin",
                    password_hash=hash_password("ChangeMe123!"),
                    role=Role.admin,
                )
                session.add(admin)
                await session.commit()
            elif existing.role != Role.admin:
                existing.role = Role.admin
                await session.commit()
