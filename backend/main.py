"""LAVA (Layanan Asisten Virtual Kebencanaan Geologi) - FastAPI Entrypoint."""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from core.config import settings
from core.security import hash_password
from db.session import async_session, init_db
from models.admin_user import AdminUser
from routes.routes import api_router
from services.alert_monitor import alert_monitor_runner
from services.llm_client import get_llm_status
from services.magma_auth import auto_login

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("lava")


async def _seed_default_admin() -> None:
    if not settings.DEFAULT_ADMIN_EMAIL or not settings.DEFAULT_ADMIN_PASSWORD:
        return
    async with async_session() as db:
        existing = (
            await db.execute(select(AdminUser).where(AdminUser.email == settings.DEFAULT_ADMIN_EMAIL.lower()))
        ).scalar_one_or_none()
        if existing is None:
            admin = AdminUser(
                id=str(uuid.uuid4()),
                name=settings.DEFAULT_ADMIN_NAME,
                email=settings.DEFAULT_ADMIN_EMAIL.lower(),
                password_hash=hash_password(settings.DEFAULT_ADMIN_PASSWORD),
                role="admin",
                is_active=True,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            db.add(admin)
            await db.commit()
            logger.info("[INIT] Seeded default admin account: %s", admin.email)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await _seed_default_admin()
    auto_login()
    alert_monitor_runner.start()
    yield
    await alert_monitor_runner.stop()


app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "Asisten AI informasi kebencanaan geologi melalui WhatsApp terintegrasi MAGMA API "
        "dengan dukungan teks, voice note (aksesibilitas tunanetra), bahasa daerah Indonesia, "
        "peringatan kebencanaan otomatis berbasis lokasi, dan API Dashboard Administrator."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["Health"])
async def health():
    return {
        "status": "ok",
        "service": "lava-backend",
        "alert_monitor_enabled": settings.ALERT_MONITOR_ENABLED,
        "llm": get_llm_status(),
    }


app.include_router(api_router)
