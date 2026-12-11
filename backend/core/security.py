"""Security utilities: password hashing, JWT authentication, and API key checks."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hmac
from typing import Optional

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.status import HTTP_401_UNAUTHORIZED, HTTP_403_FORBIDDEN

from core.config import settings
from db.session import get_db

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def create_access_token(payload: dict, expires_minutes: Optional[int] = None) -> str:
    exp_delta = timedelta(minutes=expires_minutes or settings.JWT_EXPIRATION_MINUTES)
    to_encode = payload.copy()
    to_encode["exp"] = datetime.now(timezone.utc) + exp_delta
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except Exception:
        return None


def validate_ms_key(token: str) -> bool:
    return bool(settings.MS_KEY and token and hmac.compare_digest(token, settings.MS_KEY))


async def require_admin_or_api_key(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Allow access via either valid Admin JWT or MS_KEY (service/dev key)."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header",
        )

    token = credentials.credentials.strip()
    if validate_ms_key(token):
        return {"type": "master_key", "role": "admin", "email": "system@lava"}

    decoded = decode_access_token(token)
    if decoded and decoded.get("sub"):
        from models.admin_user import AdminUser

        result = await db.execute(select(AdminUser).where(AdminUser.id == decoded["sub"]))
        user = result.scalar_one_or_none()
        if user and user.is_active:
            if user.role != "admin":
                raise HTTPException(status_code=HTTP_403_FORBIDDEN, detail="Akses admin diperlukan.")
            return {
                "type": "jwt",
                "id": user.id,
                "email": user.email,
                "name": user.name,
                "role": user.role,
            }

    raise HTTPException(
        status_code=HTTP_401_UNAUTHORIZED,
        detail="Token atau API key tidak valid atau sudah kedaluwarsa",
    )


async def require_admin_jwt(current: dict = Depends(require_admin_or_api_key)) -> dict:
    if current["type"] != "jwt":
        raise HTTPException(status_code=HTTP_403_FORBIDDEN, detail="Sesi admin diperlukan.")
    return current
