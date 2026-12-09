"""Location Consent & Subscription Service for LAVA Proactive Disaster Alerts."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from models.user_location import UserLocation
from utils.location_answers import haversine_km


def mask_phone_number(phone: str) -> str:
    """Mask middle digits of a phone number for Admin Dashboard privacy."""
    clean = (phone or "").strip()
    if len(clean) <= 6:
        return clean
    return f"{clean[:4]}****{clean[-3:]}"


def _norm_region(value: Optional[str]) -> str:
    if not value:
        return ""
    cleaned = value.lower().strip()
    for prefix in ("kabupaten ", "kab. ", "kab ", "kota ", "provinsi ", "prov. ", "daerah istimewa "):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :].strip()
    return cleaned


class LocationSubscriptionService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_phone(self, phone_number: str) -> Optional[UserLocation]:
        result = await self.db.execute(
            select(UserLocation).where(UserLocation.phone_number == phone_number)
        )
        return result.scalar_one_or_none()

    async def save_consented_location(
        self,
        *,
        phone_number: str,
        session_id: str,
        latitude: float,
        longitude: float,
        locality_name: Optional[str] = None,
        regency: Optional[str] = None,
        province: Optional[str] = None,
        display_name: Optional[str] = None,
        preferred_language: str = "id",
        voice_alert_enabled: bool = False,
        alert_radius_km: Optional[float] = None,
    ) -> UserLocation:
        existing = await self.get_by_phone(phone_number)
        now = datetime.utcnow()
        radius = alert_radius_km or settings.DEFAULT_VOLCANO_ALERT_RADIUS_KM

        if existing:
            existing.session_id = session_id
            existing.latitude = latitude
            existing.longitude = longitude
            existing.locality_name = locality_name or existing.locality_name
            existing.regency = regency or existing.regency
            existing.province = province or existing.province
            if display_name:
                existing.display_name = display_name
            existing.consent_given = True
            existing.consent_given_at = now
            existing.alert_active = True
            existing.preferred_language = preferred_language or existing.preferred_language or "id"
            existing.voice_alert_enabled = voice_alert_enabled
            existing.alert_radius_km = radius
            existing.updated_at = now
            await self.db.commit()
            await self.db.refresh(existing)
            return existing

        sub = UserLocation(
            phone_number=phone_number,
            session_id=session_id,
            display_name=display_name,
            latitude=latitude,
            longitude=longitude,
            locality_name=locality_name,
            regency=regency,
            province=province,
            consent_given=True,
            consent_given_at=now,
            alert_active=True,
            alert_radius_km=radius,
            preferred_language=preferred_language or "id",
            voice_alert_enabled=voice_alert_enabled,
            created_at=now,
            updated_at=now,
        )
        self.db.add(sub)
        await self.db.commit()
        await self.db.refresh(sub)
        return sub

    async def sync_user_preferences(
        self,
        phone_number: str,
        *,
        preferred_language: Optional[str] = None,
        voice_alert_enabled: Optional[bool] = None,
    ) -> Optional[UserLocation]:
        sub = await self.get_by_phone(phone_number)
        if not sub:
            return None
        if preferred_language is not None:
            sub.preferred_language = preferred_language if preferred_language != "auto" else "id"
        if voice_alert_enabled is not None:
            sub.voice_alert_enabled = voice_alert_enabled
        sub.updated_at = datetime.utcnow()
        await self.db.commit()
        await self.db.refresh(sub)
        return sub

    async def deactivate_or_delete(self, phone_number: str, *, hard_delete: bool = False) -> bool:
        sub = await self.get_by_phone(phone_number)
        if not sub:
            return False
        if hard_delete:
            await self.db.delete(sub)
        else:
            sub.alert_active = False
            sub.consent_given = False
            sub.updated_at = datetime.utcnow()
        await self.db.commit()
        return True

    async def list_active_subscribers(self) -> list[UserLocation]:
        stmt = (
            select(UserLocation)
            .where(UserLocation.consent_given.is_(True), UserLocation.alert_active.is_(True))
            .order_by(UserLocation.updated_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def find_affected_subscribers(
        self,
        *,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        radius_km: float = 50.0,
        affected_regency: Optional[str] = None,
        affected_province: Optional[str] = None,
        broadcast_all: bool = False,
    ) -> list[tuple[UserLocation, Optional[float], str]]:
        """Find all consented active users covered by a disaster event's radius or administrative area."""
        subscribers = await self.list_active_subscribers()
        matched: list[tuple[UserLocation, Optional[float], str]] = []

        target_reg = _norm_region(affected_regency)
        target_prov = _norm_region(affected_province)

        for sub in subscribers:
            dist: Optional[float] = None
            if latitude is not None and longitude is not None:
                dist = round(haversine_km(sub.latitude, sub.longitude, latitude, longitude), 2)

            if broadcast_all:
                matched.append((sub, dist, "broadcast"))
                continue

            effective_radius = max(radius_km, sub.alert_radius_km or 0.0) if radius_km > 0 else (sub.alert_radius_km or 50.0)
            if dist is not None and dist <= effective_radius:
                matched.append((sub, dist, "radius"))
                continue

            sub_reg = _norm_region(sub.regency) or _norm_region(sub.locality_name)
            sub_prov = _norm_region(sub.province) or _norm_region(sub.locality_name)

            if target_reg and sub_reg and (target_reg in sub_reg or sub_reg in target_reg):
                matched.append((sub, dist, "regency"))
                continue

            if target_prov and sub_prov and (target_prov in sub_prov or sub_prov in target_prov):
                matched.append((sub, dist, "province"))
                continue

        return matched
