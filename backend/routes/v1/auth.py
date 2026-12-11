"""Admin authentication endpoints for LAVA Web Dashboard."""

from __future__ import annotations

from collections import deque
from datetime import datetime
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.security import create_access_token, hash_password, require_admin_jwt, require_admin_or_api_key, verify_password
from db.session import get_db
from models.admin_user import AdminUser

router = APIRouter()

# Sliding-window brute-force guard for admin login
_LOGIN_FAILURES: dict[str, deque[float]] = {}


def _login_rate_key(request: Request, email: str) -> str:
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    client_ip = forwarded or (request.client.host if request.client else "unknown")
    return f"{client_ip}:{email.lower().strip()}"


def _check_login_rate_limit(key: str) -> None:
    now = time.monotonic()
    window = max(30, int(settings.AUTH_LOGIN_WINDOW_SECONDS))
    max_attempts = max(3, int(settings.AUTH_LOGIN_MAX_ATTEMPTS))
    bucket = _LOGIN_FAILURES.get(key)
    if not bucket:
        return
    while bucket and (now - bucket[0]) > window:
        bucket.popleft()
    if not bucket:
        _LOGIN_FAILURES.pop(key, None)
        return
    if len(bucket) >= max_attempts:
        raise HTTPException(
            status_code=429,
            detail="Terlalu banyak percobaan login gagal. Coba lagi beberapa menit kemudian.",
        )


def _record_login_failure(key: str) -> None:
    now = time.monotonic()
    window = max(30, int(settings.AUTH_LOGIN_WINDOW_SECONDS))
    bucket = _LOGIN_FAILURES.setdefault(key, deque())
    while bucket and (now - bucket[0]) > window:
        bucket.popleft()
    bucket.append(now)


def _clear_login_failures(key: str) -> None:
    _LOGIN_FAILURES.pop(key, None)


class RegisterAdminRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=72)


class LoginAdminRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=72)


@router.post("/register", dependencies=[Depends(require_admin_jwt)])
async def register_admin(req: RegisterAdminRequest, db: AsyncSession = Depends(get_db)):
    if len(req.password) < 8:
        raise HTTPException(status_code=422, detail="Password minimal 8 karakter.")
    if len(req.password.encode("utf-8")) > 72:
        raise HTTPException(status_code=422, detail="Password maksimal 72 byte.")

    existing = (
        await db.execute(select(AdminUser).where(AdminUser.email == req.email.lower()))
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Email admin sudah terdaftar.")

    user = AdminUser(
        id=str(uuid.uuid4()),
        name=req.name.strip(),
        email=req.email.lower().strip(),
        password_hash=hash_password(req.password),
        role="admin",
        is_active=True,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token({"sub": user.id, "email": user.email, "role": user.role})
    return {
        "status": "success",
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role},
    }


@router.post("/login")
async def login_admin(req: LoginAdminRequest, request: Request, db: AsyncSession = Depends(get_db)):
    rate_key = _login_rate_key(request, str(req.email))
    _check_login_rate_limit(rate_key)

    user = (
        await db.execute(select(AdminUser).where(AdminUser.email == req.email.lower().strip()))
    ).scalar_one_or_none()
    if not user or not verify_password(req.password, user.password_hash):
        _record_login_failure(rate_key)
        raise HTTPException(status_code=401, detail="Email atau password salah.")
    if not user.is_active or user.role != "admin":
        _record_login_failure(rate_key)
        raise HTTPException(status_code=403, detail="Akun tidak memiliki akses admin.")

    _clear_login_failures(rate_key)
    token = create_access_token({"sub": user.id, "email": user.email, "role": user.role})
    return {
        "status": "success",
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role},
    }


@router.get("/me")
async def get_current_admin(current: dict = Depends(require_admin_or_api_key)):
    return {"status": "success", "user": current}
