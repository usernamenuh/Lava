"""Citizen disaster report workflow for LAVA WhatsApp (`/laporan`) and Admin follow-up."""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.citizen_report import CitizenReport, CitizenReportDraft
from models.user_location import UserLocation
from services.evolution_client import evolution_client
from services.location_subscription_service import mask_phone_number
from services.regional_language import SUPPORTED_LANGUAGES, localize_response
from services.whatsapp_location import parse_whatsapp_coordinates, reverse_geocode_details
from utils.follow_ups import AFFIRM_RE, DECLINE_RE

logger = logging.getLogger(__name__)

CATEGORY_LABELS: dict[str, str] = {
    "volcano": "Aktivitas Gunung Api",
    "landslide": "Gerakan Tanah / Longsor",
    "earthquake": "Gempa Bumi",
    "tsunami": "Tsunami / Gelombang Pasang",
    "other": "Kejadian Geologi Lainnya",
}

CATEGORY_BY_NUMBER: dict[str, str] = {
    "1": "volcano",
    "2": "landslide",
    "3": "earthquake",
    "4": "tsunami",
    "5": "other",
}

STATUS_LABELS: dict[str, str] = {
    "new": "Baru Masuk",
    "in_progress": "Sedang Ditindaklanjuti",
    "resolved": "Selesai Ditindaklanjuti",
    "rejected": "Ditolak / Tidak Valid",
}

PRIORITY_LABELS: dict[str, str] = {
    "low": "Rendah",
    "normal": "Normal",
    "high": "Tinggi",
    "critical": "Darurat",
}

VALID_STATUSES = set(STATUS_LABELS.keys())
VALID_PRIORITIES = set(PRIORITY_LABELS.keys())
VALID_CATEGORIES = set(CATEGORY_LABELS.keys())

_CANCEL_RE = re.compile(
    r"^\s*(?:/batal|batal|batalkan|cancel|keluar|stop\s+laporan|gak\s+jadi|tidak\s+jadi)\s*[.!?]*\s*$",
    re.IGNORECASE,
)
_CONFIRM_SEND_RE = re.compile(
    r"^\s*(?:kirim|kirimkan|submit|laporkan|kirim\s+laporan)\s*[.!?]*\s*$",
    re.IGNORECASE,
)
_USE_SAVED_LOC_RE = re.compile(
    r"^\s*(?:pakai\s+lokasi\s+(?:tersimpan|terdaftar|saya)|lokasi\s+(?:saya|tersimpan|terdaftar)|sama|di\s+lokasi\s+saya)\s*[.!?]*\s*$",
    re.IGNORECASE,
)
_CRITICAL_KEYWORDS_RE = re.compile(
    r"(?i)\b(?:korban|meninggal|tewas|luka|tertimbun|terjebak|awan\s+panas|tsunami|"
    r"mengungsi|pengungsian|darurat|roboh|ambruk|hanyut|terseret)\b"
)
_HIGH_KEYWORDS_RE = re.compile(
    r"(?i)\b(?:jalan\s+(?:terputus|tertutup|putus|ambrol)|rusak\s+berat|retak\s+(?:besar|lebar)|"
    r"hujan\s+abu|evakuasi|lahar|gempa\s+(?:kuat|besar|kencang)|kerusakan|longsor|tebing\s+ambrol)\b"
)


def parse_report_category(text: str) -> Optional[str]:
    """Resolve user reply (`1`–`5` or disaster keywords) into a canonical category key."""
    clean = (text or "").strip()
    if not clean:
        return None
    num_match = re.fullmatch(r"(?:(?:nomor|no\.?|pilih)\s*)?([1-5])\s*[.)!?]*", clean, re.IGNORECASE)
    if num_match:
        return CATEGORY_BY_NUMBER[num_match.group(1)]

    low = clean.casefold()
    if re.search(r"\b(?:tsunami|gelombang\s+pasang|air\s+laut\s+surut|ombak\s+besar)\b", low):
        return "tsunami"
    if re.search(r"\b(?:gunung(?:\s+api)?|erupsi|letusan|abu\s+vulkanik|hujan\s+abu|belerang|kawah|lahar|lava|guguran|vulkanik)\b", low):
        return "volcano"
    if re.search(r"\b(?:longsor|gerak(?:an)?\s+tanah|tanah\s+(?:bergerak|retak|ambles|amblas)|retakan|tebing|galodo|urug)\b", low):
        return "landslide"
    if re.search(r"\b(?:gempa|gempabumi|getaran|guncangan|lindhu|lindu|lini)\b", low):
        return "earthquake"
    if re.search(r"\b(?:lainnya|lain|geologi\s+lain|semburan|gas\s+beracun|lumpur)\b", low):
        return "other"
    return None


def infer_report_priority(category: str, description: str) -> str:
    text = (description or "").strip()
    if category == "tsunami" or _CRITICAL_KEYWORDS_RE.search(text):
        return "critical"
    if _HIGH_KEYWORDS_RE.search(text):
        return "high"
    return "normal"


def build_report_title(category: str, area: str, description: str) -> str:
    """Create a concise readable title for the Admin Dashboard table."""
    clean_desc = re.sub(r"\s+", " ", (description or "").strip())
    first_clause = re.split(r"[.!?\n]", clean_desc, maxsplit=1)[0].strip()
    if len(first_clause) >= 12:
        return first_clause[:115].rstrip(" ,;:-") + ("…" if len(first_clause) > 115 else "")
    cat_label = CATEGORY_LABELS.get(category, "Pengaduan Bencana")
    area_clean = re.sub(r"\s+", " ", (area or "").strip())
    return f"{cat_label} di {area_clean}"[:160]


def _extract_inline_location(text: str) -> Optional[str]:
    m = re.search(
        r"(?i)\b(?:di|wilayah|daerah|desa|kelurahan|kec(?:amatan)?\.?|kab(?:upaten)?\.?|kota)\s+([^,.;\n]{3,70})",
        text or "",
    )
    if not m:
        return None
    raw = m.group(0).strip()
    # Stop before descriptive verbs like "jalan tertutup" or "sejak pagi"
    raw = re.split(r"(?i)\s+(?:jalan|rumah|terjadi|ada|tampak|terlihat|sejak|karena|mengalami|tertutup|rusak|retak)\b", raw, maxsplit=1)[0]
    cleaned = re.sub(r"(?i)^di\s+", "", raw).strip(" ,.-")
    return cleaned if len(cleaned) >= 3 else None


def format_category_prompt() -> str:
    return (
        "📝 Formulir Laporan Kejadian Bencana (LAVA)\n\n"
        "Langkah 1/3 — Pilih jenis kejadian yang ingin Anda laporkan (balas angka 1 sampai 5):\n"
        "1. Aktivitas Gunung Api (hujan abu, bau belerang, guguran, dll.)\n"
        "2. Gerakan Tanah / Tanah Longsor (retakan tanah, tebing ambrol, jalan tertutup)\n"
        "3. Gempa Bumi (getaran terasa, kerusakan bangunan)\n"
        "4. Tsunami / Gelombang Pasang\n"
        "5. Kejadian Geologi Lainnya\n\n"
        "Ketik /batal kapan saja untuk membatalkan pengisian laporan."
    )


def format_location_prompt(category: str, saved_locality: Optional[str] = None) -> str:
    cat_label = CATEGORY_LABELS.get(category, "Kejadian Geologi")
    saved_hint = (
        f'\n- Atau ketik "pakai lokasi tersimpan" untuk memakai lokasi terdaftar Anda ({saved_locality}).'
        if saved_locality
        else ""
    )
    return (
        f"✅ Jenis kejadian: {cat_label}\n\n"
        "📍 Langkah 2/3 — Lokasi Kejadian:\n"
        "- Ketik alamat/wilayah kejadian (contoh: Desa Sukamaju, Kec. Cililin, Kab. Bandung Barat),\n"
        "- Atau kirim langsung Share Location WhatsApp (📎 > Lokasi)."
        f"{saved_hint}\n\n"
        "Ketik /batal untuk membatalkan."
    )


def format_description_prompt(area: str) -> str:
    return (
        f"📍 Lokasi tercatat: {area}\n\n"
        "📝 Langkah 3/3 — Ceritakan Kondisi Kejadian:\n"
        "Jelaskan secara singkat apa yang terjadi, perkiraan waktu, dan dampak atau kerusakan yang terlihat. "
        "Anda boleh mengetik teks atau mengirim Voice Note.\n\n"
        "Ketik /batal untuk membatalkan."
    )


def format_confirmation_prompt(draft: CitizenReportDraft) -> str:
    cat_label = CATEGORY_LABELS.get(draft.category or "other", "Kejadian Geologi Lainnya")
    coord_line = (
        f"\n- Koordinat: {draft.latitude:.5f}, {draft.longitude:.5f}"
        if draft.latitude is not None and draft.longitude is not None
        else ""
    )
    return (
        "📋 Ringkasan Laporan Anda:\n"
        f"- Jenis Kejadian: {cat_label}\n"
        f"- Lokasi: {draft.area or '-'}"
        f"{coord_line}\n"
        f"- Detail Kejadian: {draft.description or '-'}\n\n"
        "Balas KIRIM (atau YA) untuk meneruskan laporan ini ke Admin LAVA, atau balas BATAL untuk membatalkan."
    )


def serialize_report(report: CitizenReport) -> dict[str, Any]:
    """Convert a `CitizenReport` ORM instance into an Admin API dict with masked phone number."""
    return {
        "id": report.id,
        "reference_code": report.reference_code,
        "phone_masked": mask_phone_number(report.phone_number),
        "reporter_name": report.reporter_name,
        "category": report.category,
        "category_label": CATEGORY_LABELS.get(report.category, report.category),
        "title": report.title,
        "area": report.area,
        "regency": report.regency,
        "province": report.province,
        "latitude": report.latitude,
        "longitude": report.longitude,
        "description": report.description,
        "input_type": report.input_type,
        "language": report.language,
        "status": report.status,
        "status_label": STATUS_LABELS.get(report.status, report.status),
        "priority": report.priority,
        "priority_label": PRIORITY_LABELS.get(report.priority, report.priority),
        "admin_notes": report.admin_notes,
        "handled_by": report.handled_by,
        "handled_at": report.handled_at.isoformat() if report.handled_at else None,
        "notified_reporter_at": report.notified_reporter_at.isoformat() if report.notified_reporter_at else None,
        "created_at": report.created_at.isoformat() if report.created_at else None,
        "updated_at": report.updated_at.isoformat() if report.updated_at else None,
    }


class CitizenReportService:
    """Manages WhatsApp `/laporan` draft sessions, report submission, and Admin follow-up."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_draft(self, session_id: str) -> Optional[CitizenReportDraft]:
        return await self.db.get(CitizenReportDraft, session_id)

    async def clear_draft(self, session_id: str) -> bool:
        draft = await self.db.get(CitizenReportDraft, session_id)
        if not draft:
            return False
        await self.db.delete(draft)
        await self.db.commit()
        return True

    async def _generate_reference_code(self) -> str:
        date_part = datetime.utcnow().strftime("%Y%m%d")
        for _ in range(8):
            code = f"LAP-{date_part}-{uuid.uuid4().hex[:4].upper()}"
            exists = (
                await self.db.execute(
                    select(CitizenReport.id).where(CitizenReport.reference_code == code)
                )
            ).scalar_one_or_none()
            if not exists:
                return code
        return f"LAP-{date_part}-{uuid.uuid4().hex[:8].upper()}"

    async def get_user_recent_reports(self, phone_number: str, limit: int = 3) -> list[CitizenReport]:
        res = await self.db.execute(
            select(CitizenReport)
            .where(CitizenReport.phone_number == phone_number)
            .order_by(desc(CitizenReport.created_at))
            .limit(limit)
        )
        return list(res.scalars().all())

    async def start_report(
        self,
        *,
        session_id: str,
        phone_number: str,
        inline_text: str = "",
        saved_location: Optional[UserLocation] = None,
        input_type: str = "text",
    ) -> tuple[str, str]:
        """Start `/laporan` (supports status check `/laporan status` and 1-shot inline text)."""
        arg = (inline_text or "").strip()
        if arg.casefold() in {"status", "saya", "riwayat", "cek"}:
            recent = await self.get_user_recent_reports(phone_number, limit=3)
            if not recent:
                return (
                    "Anda belum memiliki laporan kejadian bencana yang terkirim ke Admin LAVA.\n"
                    "Ketik /laporan untuk membuat laporan baru.",
                    "REPORT_STATUS_EMPTY",
                )
            lines = ["📋 Status Laporan Terbaru Anda di LAVA:"]
            for idx, rep in enumerate(recent, 1):
                st_label = STATUS_LABELS.get(rep.status, rep.status)
                cat_label = CATEGORY_LABELS.get(rep.category, rep.category)
                note_part = f"\n   Catatan Admin: {rep.admin_notes}" if rep.admin_notes else ""
                lines.append(
                    f"\n{idx}. {rep.reference_code} — {st_label}\n"
                    f"   Jenis: {cat_label} | Lokasi: {rep.area}"
                    f"{note_part}"
                )
            lines.append("\nKetik /laporan untuk membuat laporan baru.")
            return "\n".join(lines), "REPORT_STATUS_LIST"

        # Reset any existing draft for this session
        draft = await self.db.get(CitizenReportDraft, session_id)
        if draft is None:
            draft = CitizenReportDraft(session_id=session_id, phone_number=phone_number)
            self.db.add(draft)

        draft.step = "awaiting_category"
        draft.category = None
        draft.area = None
        draft.regency = None
        draft.province = None
        draft.latitude = None
        draft.longitude = None
        draft.description = None
        draft.input_type = input_type
        draft.updated_at = datetime.utcnow()

        saved_locality = saved_location.locality_name if (saved_location and saved_location.consent_given) else None

        # Smart inline shortcut: `/laporan longsor di Cililin jalan tertutup tanah`
        if arg:
            parsed_cat = parse_report_category(arg)
            if parsed_cat:
                draft.category = parsed_cat
                if len(arg) >= 12:
                    draft.description = arg
                inline_loc = _extract_inline_location(arg)
                if inline_loc and draft.description:
                    draft.area = inline_loc
                    draft.step = "awaiting_confirm"
                    await self.db.commit()
                    return format_confirmation_prompt(draft), "REPORT_AWAITING_CONFIRM"
                draft.step = "awaiting_location"
                await self.db.commit()
                return format_location_prompt(parsed_cat, saved_locality), "REPORT_AWAITING_LOCATION"

        await self.db.commit()
        return format_category_prompt(), "REPORT_START"

    async def handle_draft_reply(
        self,
        *,
        draft: CitizenReportDraft,
        message: str,
        display_name: Optional[str],
        language: str,
        input_type: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        location_name: Optional[str] = None,
        saved_location: Optional[UserLocation] = None,
    ) -> tuple[str, str, Optional[CitizenReport]]:
        """Advance an active `/laporan` wizard step. Returns `(reply_text, intent, created_report)`."""
        clean = (message or "").strip()

        if _CANCEL_RE.fullmatch(clean):
            await self.db.delete(draft)
            await self.db.commit()
            return (
                "Baik, pengisian laporan dibatalkan. Anda dapat mengetik /laporan kapan saja jika ingin melapor kembali.",
                "REPORT_CANCELLED",
                None,
            )

        saved_locality = saved_location.locality_name if (saved_location and saved_location.consent_given) else None

        if draft.step == "awaiting_category":
            cat = parse_report_category(clean)
            if not cat:
                return (
                    "Pilihan jenis kejadian belum dikenali. Balas angka 1 sampai 5 "
                    "(1. Gunung Api, 2. Longsor, 3. Gempa, 4. Tsunami, 5. Lainnya) atau ketik /batal.",
                    "REPORT_AWAITING_CATEGORY",
                    None,
                )
            draft.category = cat
            draft.step = "awaiting_location"
            draft.updated_at = datetime.utcnow()
            await self.db.commit()
            return format_location_prompt(cat, saved_locality), "REPORT_AWAITING_LOCATION", None

        if draft.step == "awaiting_location":
            lat, lon, loc_label = parse_whatsapp_coordinates(
                clean, latitude=latitude, longitude=longitude, location_name=location_name
            )
            if lat is not None and lon is not None:
                resolved = await asyncio.to_thread(reverse_geocode_details, lat, lon, loc_label)
                draft.latitude = lat
                draft.longitude = lon
                draft.area = resolved.display_name
                draft.regency = resolved.regency
                draft.province = resolved.province
            elif _USE_SAVED_LOC_RE.fullmatch(clean) and saved_location and saved_location.consent_given:
                draft.latitude = saved_location.latitude
                draft.longitude = saved_location.longitude
                draft.area = saved_location.locality_name or f"koordinat ({saved_location.latitude:.4f}, {saved_location.longitude:.4f})"
                draft.regency = saved_location.regency
                draft.province = saved_location.province
            else:
                if len(clean) < 3:
                    return (
                        "Lokasi kejadian terlalu singkat. Tuliskan nama desa/kecamatan/kabupaten kejadian "
                        "atau kirim Share Location melalui WhatsApp (ketik /batal untuk membatalkan).",
                        "REPORT_AWAITING_LOCATION",
                        None,
                    )
                draft.area = clean[:250]

            if draft.description and len(draft.description.strip()) >= 6:
                draft.step = "awaiting_confirm"
                draft.updated_at = datetime.utcnow()
                await self.db.commit()
                return format_confirmation_prompt(draft), "REPORT_AWAITING_CONFIRM", None

            draft.step = "awaiting_description"
            draft.updated_at = datetime.utcnow()
            await self.db.commit()
            return format_description_prompt(draft.area or "-"), "REPORT_AWAITING_DESCRIPTION", None

        if draft.step == "awaiting_description":
            if len(clean) < 6:
                return (
                    "Mohon tuliskan detail kejadian sedikit lebih jelas (minimal 6 karakter), "
                    "misalnya kondisi di lapangan atau dampaknya. Ketik /batal untuk membatalkan.",
                    "REPORT_AWAITING_DESCRIPTION",
                    None,
                )
            draft.description = clean[:2000]
            if input_type == "voice":
                draft.input_type = "voice"
            draft.step = "awaiting_confirm"
            draft.updated_at = datetime.utcnow()
            await self.db.commit()
            return format_confirmation_prompt(draft), "REPORT_AWAITING_CONFIRM", None

        if draft.step == "awaiting_confirm":
            if DECLINE_RE.fullmatch(clean):
                await self.db.delete(draft)
                await self.db.commit()
                return (
                    "Baik, laporan dibatalkan dan tidak dikirim. Ketik /laporan kapan saja jika ingin membuat laporan baru.",
                    "REPORT_CANCELLED",
                    None,
                )
            if _CONFIRM_SEND_RE.fullmatch(clean) or AFFIRM_RE.fullmatch(clean):
                category = draft.category or "other"
                area = draft.area or "-"
                description = draft.description or "-"
                ref_code = await self._generate_reference_code()
                report = CitizenReport(
                    reference_code=ref_code,
                    session_id=draft.session_id,
                    phone_number=draft.phone_number,
                    reporter_name=display_name,
                    category=category,
                    title=build_report_title(category, area, description),
                    area=area,
                    regency=draft.regency,
                    province=draft.province,
                    latitude=draft.latitude,
                    longitude=draft.longitude,
                    description=description,
                    input_type=draft.input_type or input_type or "text",
                    language=language or "id",
                    status="new",
                    priority=infer_report_priority(category, description),
                )
                self.db.add(report)
                await self.db.delete(draft)
                await self.db.commit()
                await self.db.refresh(report)

                cat_label = CATEGORY_LABELS.get(category, "Kejadian Geologi")
                reply = (
                    "✅ Laporan Anda berhasil dikirim ke Admin LAVA!\n\n"
                    f"🔖 Nomor Tiket: {report.reference_code}\n"
                    f"- Jenis Kejadian: {cat_label}\n"
                    f"- Lokasi: {report.area}\n"
                    "- Status: Menunggu Tindak Lanjut Admin\n\n"
                    "Tim admin akan meninjau dan menindaklanjuti laporan Anda melalui dashboard LAVA. "
                    "Anda bisa mengetik /laporan status kapan saja untuk mengecek perkembangan laporan Anda.\n"
                    "Catatan: Untuk kondisi darurat yang mengancam jiwa, segera hubungi BPBD setempat atau layanan darurat 112."
                )
                return reply, "REPORT_SUBMITTED", report

            return (
                "Balas KIRIM (atau YA) untuk mengirim laporan ke Admin LAVA, atau balas BATAL untuk membatalkan.",
                "REPORT_AWAITING_CONFIRM",
                None,
            )

        # Fallback: reset malformed step
        await self.db.delete(draft)
        await self.db.commit()
        return (
            "Sesi formulir laporan telah direset. Ketik /laporan untuk memulai laporan baru.",
            "REPORT_CANCELLED",
            None,
        )

    async def list_reports(
        self,
        *,
        status: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        stmt = select(CitizenReport).order_by(desc(CitizenReport.created_at)).limit(max(1, min(limit, 500)))
        if status and status in VALID_STATUSES:
            stmt = stmt.where(CitizenReport.status == status)
        if category and category in VALID_CATEGORIES:
            stmt = stmt.where(CitizenReport.category == category)

        items = list((await self.db.execute(stmt)).scalars().all())

        # Aggregate overall status counts for KPI cards
        rows = (
            await self.db.execute(
                select(CitizenReport.status, func.count(CitizenReport.id)).group_by(CitizenReport.status)
            )
        ).all()
        by_status = {row[0]: int(row[1]) for row in rows}
        counts = {
            "total": sum(by_status.values()),
            "new": by_status.get("new", 0),
            "in_progress": by_status.get("in_progress", 0),
            "resolved": by_status.get("resolved", 0),
            "rejected": by_status.get("rejected", 0),
        }

        return {
            "status": "success",
            "total": len(items),
            "counts": counts,
            "items": [serialize_report(rep) for rep in items],
        }

    async def update_report(
        self,
        *,
        report_id: str,
        status: Optional[str] = None,
        priority: Optional[str] = None,
        admin_notes: Optional[str] = None,
        handled_by: str = "admin",
        notify_reporter: bool = False,
    ) -> tuple[Optional[CitizenReport], bool, Optional[str]]:
        report = await self.db.get(CitizenReport, report_id)
        if not report:
            return None, False, None

        if status is not None:
            report.status = status
        if priority is not None:
            report.priority = priority
        if admin_notes is not None:
            report.admin_notes = admin_notes.strip() or None

        report.handled_by = handled_by
        report.handled_at = datetime.utcnow()
        report.updated_at = datetime.utcnow()

        whatsapp_notified = False
        whatsapp_error: Optional[str] = None
        if notify_reporter and report.phone_number:
            status_label = STATUS_LABELS.get(report.status, report.status)
            cat_label = CATEGORY_LABELS.get(report.category, report.category)
            notes_line = f"\n- Catatan Tindak Lanjut: {report.admin_notes}" if report.admin_notes else ""
            wa_text = (
                "📣 Pembaruan Tindak Lanjut Laporan LAVA\n\n"
                f"🔖 Nomor Tiket: {report.reference_code}\n"
                f"- Jenis Kejadian: {cat_label}\n"
                f"- Lokasi: {report.area}\n"
                f"- Status Terbaru: {status_label}"
                f"{notes_line}\n\n"
                "Terima kasih telah melaporkan informasi kebencanaan melalui LAVA."
            )
            if report.language and report.language not in ("id", "auto") and report.language in SUPPORTED_LANGUAGES:
                wa_text = await asyncio.to_thread(localize_response, wa_text, report.language, "reply")
            send_res = await evolution_client.send_text(report.phone_number, wa_text)
            whatsapp_notified = bool(send_res.get("ok"))
            if whatsapp_notified:
                report.notified_reporter_at = datetime.utcnow()
            else:
                whatsapp_error = str(send_res.get("error") or "Gagal mengirim notifikasi WhatsApp ke pelapor.")

        await self.db.commit()
        await self.db.refresh(report)
        return report, whatsapp_notified, whatsapp_error

    async def delete_report(self, report_id: str) -> bool:
        report = await self.db.get(CitizenReport, report_id)
        if not report:
            return False
        await self.db.delete(report)
        await self.db.commit()
        return True
