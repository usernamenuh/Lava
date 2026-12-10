"""Admin authentication endpoints for LAVA Web Dashboard."""

from __future__ import annotations

from datetime import datetime
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import create_access_token, hash_password, require_admin_jwt, require_admin_or_api_key, verify_password
from db.session import get_db
from models.admin_user import AdminUser

router = APIRouter()


class RegisterAdminRequest(BaseModel):
    name: str
    email: EmailStr
    password: str


class LoginAdminRequest(BaseModel):
    email: EmailStr
    password: str


@router.post("/register", dependencies=[Depends(require_admin_jwt)])
async def register_admin(req: RegisterAdminRequest, db: AsyncSession = Depends(get_db)):
    if len(req.password) < 6:
        raise HTTPException(status_code=422, detail="Password minimal 6 karakter.")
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
async def login_admin(req: LoginAdminRequest, db: AsyncSession = Depends(get_db)):
    user = (
        await db.execute(select(AdminUser).where(AdminUser.email == req.email.lower().strip()))
    ).scalar_one_or_none()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email atau password salah.")
    if not user.is_active or user.role != "admin":
        raise HTTPException(status_code=403, detail="Akun tidak memiliki akses admin.")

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
