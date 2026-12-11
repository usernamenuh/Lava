"""End-to-end tests for WhatsApp `/laporan` citizen disaster report flow and Admin follow-up API."""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from db.session import Base, get_db
from routes.v1.admin import router as admin_router
from routes.v1.whatsapp import router as whatsapp_router
from services.whatsapp_location import ResolvedLocality
from test_lava_core import AUTH_HEADERS


@pytest.fixture
def report_client(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'reports.db'}")
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def test_db():
        async with sessions() as session:
            yield session

    @asynccontextmanager
    async def lifespan(app):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield
        await engine.dispose()

    app = FastAPI(lifespan=lifespan)
    app.include_router(whatsapp_router, prefix="/api/v1/whatsapp")
    app.include_router(admin_router, prefix="/api/v1/admin")
    app.dependency_overrides[get_db] = test_db
    with TestClient(app) as client:
        yield client


def _wa(client, phone: str, text: str = "", **extra):
    payload = {
        "phone_number": phone,
        "user_input": text,
        "display_name": extra.pop("display_name", "Warga Uji"),
        "deliver_via_whatsapp": False,
        **extra,
    }
    res = client.post("/api/v1/whatsapp/analyze", headers=AUTH_HEADERS, json=payload)
    assert res.status_code == 200, res.text
    return res.json()


def test_whatsapp_laporan_full_wizard_to_admin_followup_and_notification(report_client):
    phone = "6281234567890"
    fake_loc = ResolvedLocality(
        display_name="Kec. Cililin, Kabupaten Bandung Barat",
        regency="Kabupaten Bandung Barat",
        province="Jawa Barat",
    )

    with patch("services.citizen_report_service.reverse_geocode_details", return_value=fake_loc), patch(
        "services.citizen_report_service.evolution_client.send_text",
        new_callable=AsyncMock,
        return_value={"ok": True},
    ) as send_wa:
        # Step 1: Start /laporan
        r1 = _wa(report_client, phone, "/laporan")
        assert r1["intent"] == "REPORT_START"
        assert "Langkah 1/3" in r1["output"]

        # Step 2: Select category 2 (Longsor)
        r2 = _wa(report_client, phone, "2")
        assert r2["intent"] == "REPORT_AWAITING_LOCATION"
        assert "Gerakan Tanah / Longsor" in r2["output"]

        # Step 3: Send Share Location coordinates during /laporan (must NOT trigger location consent prompt!)
        r3 = _wa(report_client, phone, "", latitude=-6.9512, longitude=107.4561)
        assert r3["intent"] == "REPORT_AWAITING_DESCRIPTION"
        assert "Kec. Cililin, Kabupaten Bandung Barat" in r3["output"]

        # Step 4: Describe incident
        r4 = _wa(
            report_client,
            phone,
            "Jalan desa tertutup tanah longsor sejak pagi setelah hujan deras, kendaraan tidak bisa lewat.",
        )
        assert r4["intent"] == "REPORT_AWAITING_CONFIRM"
        assert "Ringkasan Laporan" in r4["output"]
        assert "-6.95120, 107.45610" in r4["output"]

        # Step 5: Confirm submission
        r5 = _wa(report_client, phone, "KIRIM")
        assert r5["intent"] == "REPORT_SUBMITTED"
        assert r5.get("report_id")
        ref_code = r5.get("reference_code")
        assert ref_code and ref_code.startswith("LAP-")
        assert ref_code in r5["output"]

        # Admin Inbox: GET /api/v1/admin/reports shows submitted report
        admin_list = report_client.get("/api/v1/admin/reports", headers=AUTH_HEADERS)
        assert admin_list.status_code == 200
        body = admin_list.json()
        assert body["counts"] == {"total": 1, "new": 1, "in_progress": 0, "resolved": 0, "rejected": 0}
        assert len(body["items"]) == 1
        item = body["items"][0]
        assert item["reference_code"] == ref_code
        assert item["category"] == "landslide"
        assert item["priority"] == "high"
        assert item["status"] == "new"
        assert item["latitude"] == pytest.approx(-6.9512)
        assert item["longitude"] == pytest.approx(107.4561)
        assert item["phone_masked"] != phone  # phone must be privacy-masked in admin response

        # Admin Follow-Up: PUT /api/v1/admin/reports/{id} with WhatsApp notification
        upd = report_client.put(
            f"/api/v1/admin/reports/{item['id']}",
            headers=AUTH_HEADERS,
            json={
                "status": "in_progress",
                "priority": "critical",
                "admin_notes": "Sudah diteruskan ke tim BPBD Bandung Barat untuk penanganan lapangan.",
                "notify_reporter": True,
            },
        )
        assert upd.status_code == 200, upd.text
        upd_body = upd.json()
        assert upd_body["whatsapp_notified"] is True
        assert upd_body["item"]["status"] == "in_progress"
        assert upd_body["item"]["priority"] == "critical"
        assert "BPBD Bandung Barat" in upd_body["item"]["admin_notes"]
        assert upd_body["item"]["handled_by"] is not None
        assert upd_body["item"]["notified_reporter_at"] is not None

        # Verify WhatsApp notification actually called Evolution API with ticket & notes
        send_wa.assert_awaited_once()
        sent_phone, sent_text = send_wa.await_args.args
        assert sent_phone == phone
        assert ref_code in sent_text
        assert "Sedang Ditindaklanjuti" in sent_text
        assert "BPBD Bandung Barat" in sent_text

        # Citizen checks status on WhatsApp via `/laporan status`
        st = _wa(report_client, phone, "/laporan status")
        assert st["intent"] == "REPORT_STATUS_LIST"
        assert ref_code in st["output"]
        assert "Sedang Ditindaklanjuti" in st["output"]
        assert "BPBD Bandung Barat" in st["output"]

        # Admin deletes report
        del_res = report_client.delete(f"/api/v1/admin/reports/{item['id']}", headers=AUTH_HEADERS)
        assert del_res.status_code == 200
        assert report_client.get("/api/v1/admin/reports", headers=AUTH_HEADERS).json()["counts"]["total"] == 0


def test_whatsapp_laporan_inline_shortcut_and_cancel(report_client):
    phone = "6281999000111"

    # Cancel flow via /batal leaves zero reports
    _wa(report_client, phone, "/laporan")
    _wa(report_client, phone, "1")
    cancelled = _wa(report_client, phone, "/batal")
    assert cancelled["intent"] == "REPORT_CANCELLED"
    assert report_client.get("/api/v1/admin/reports", headers=AUTH_HEADERS).json()["counts"]["total"] == 0

    # Inline 1-shot `/laporan` jumps straight to confirmation
    inline = _wa(
        report_client,
        phone,
        "/laporan hujan abu vulkanik di Kecamatan Cangkringan sejak pukul 07.00 WIB",
    )
    assert inline["intent"] == "REPORT_AWAITING_CONFIRM"
    assert "Aktivitas Gunung Api" in inline["output"]
    assert "Kecamatan Cangkringan" in inline["output"]

    submitted = _wa(report_client, phone, "ya")
    assert submitted["intent"] == "REPORT_SUBMITTED"
    reports = report_client.get("/api/v1/admin/reports", headers=AUTH_HEADERS).json()["items"]
    assert len(reports) == 1
    assert reports[0]["category"] == "volcano"
    assert reports[0]["area"] == "Kecamatan Cangkringan"
