"""End-to-end automated tests for LAVA Backend core features."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from secrets import token_urlsafe
from unittest.mock import AsyncMock, patch

import pytest

# Configure isolated SQLite DB & test env BEFORE importing app modules
TEST_DB_PATH = Path(__file__).resolve().parent / "test_lava.db"
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH}"
os.environ["SYNC_DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH}"
os.environ["ALERT_MONITOR_ENABLED"] = "false"
os.environ["MS_KEY"] = "test-lava-ms-key"
os.environ["DEFAULT_ADMIN_EMAIL"] = "admin@lava.pvmbg.go.id"
os.environ["DEFAULT_ADMIN_PASSWORD"] = "testpass123"
os.environ["GROQ_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENROUTER_API_KEY"] = ""

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from core.config import settings  # noqa: E402
from core.security import create_access_token  # noqa: E402
from db.session import SessionLocal  # noqa: E402
from main import app  # noqa: E402
from models.admin_user import AdminUser  # noqa: E402
from routes.v1.webhook import parse_evolution_payload  # noqa: E402
from services.regional_language import detect_regional_language_heuristic, parse_language_code  # noqa: E402
from services.tts_service import prepare_text_for_speech, select_voice_for_language  # noqa: E402

SAMPLE_VOLCANOES = [
    {
        "ga_code": "MER",
        "ga_nama_gapi": "Merapi",
        "ga_status": 3,
        "ga_prov_gapi": "DI Yogyakarta, Jawa Tengah",
        "ga_kab_gapi": "Sleman, Magelang, Boyolali, Klaten",
        "ga_lat_gapi": -7.5407,
        "ga_lon_gapi": 110.4457,
    },
    {
        "ga_code": "SMR",
        "ga_nama_gapi": "Semeru",
        "ga_status": 3,
        "ga_prov_gapi": "Jawa Timur",
        "ga_kab_gapi": "Lumajang, Malang",
        "ga_lat_gapi": -8.1077,
        "ga_lon_gapi": 112.9224,
    },
    {
        "ga_code": "TPR",
        "ga_nama_gapi": "Tangkuban Parahu",
        "ga_status": 1,
        "ga_prov_gapi": "Jawa Barat",
        "ga_kab_gapi": "Bandung Barat, Subang",
        "ga_lat_gapi": -6.7700,
        "ga_lon_gapi": 107.6000,
    },
]

AUTH_HEADERS = {"Authorization": "Bearer test-lava-ms-key"}


@pytest.fixture(scope="module")
def client():
    with patch("services.magma_auth.auto_login", return_value=False):
        with TestClient(app) as c:
            yield c
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()


def test_health_endpoint(client: TestClient):
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["service"] == "lava-backend"


def test_evolution_webhook_parser():
    # 1. Text message
    parsed = parse_evolution_payload({
        "event": "messages.upsert",
        "data": {
            "key": {"id": "msg-1", "fromMe": False, "remoteJid": "6281234567890@s.whatsapp.net"},
            "pushName": "Budi",
            "message": {"conversation": "Bagaimana status Gunung Merapi?"},
        },
    })
    assert parsed is not None
    assert parsed["phone_number"] == "6281234567890"
    assert parsed["text"] == "Bagaimana status Gunung Merapi?"
    assert parsed["is_audio"] is False

    # 2. Share Location
    loc_parsed = parse_evolution_payload({
        "event": "MESSAGES_UPSERT",
        "data": {
            "key": {"id": "msg-2", "fromMe": False, "remoteJid": "6281234567890@s.whatsapp.net"},
            "message": {
                "locationMessage": {
                    "degreesLatitude": -7.65,
                    "degreesLongitude": 110.42,
                    "name": "Pakem, Sleman",
                }
            },
        },
    })
    assert loc_parsed is not None
    assert loc_parsed["latitude"] == -7.65
    assert loc_parsed["longitude"] == 110.42

    # 3. Audio Voice Note
    audio_parsed = parse_evolution_payload({
        "event": "messages.upsert",
        "data": {
            "key": {"id": "msg-3", "fromMe": False, "remoteJid": "6281234567890@s.whatsapp.net"},
            "message": {"audioMessage": {"mimetype": "audio/ogg; codecs=opus"}},
        },
    })
    assert audio_parsed is not None
    assert audio_parsed["is_audio"] is True

    # 4. Ignore fromMe & group messages
    assert parse_evolution_payload({
        "event": "messages.upsert",
        "data": {
            "key": {"id": "msg-4", "fromMe": True, "remoteJid": "6281234567890@s.whatsapp.net"},
            "message": {"conversation": "bot reply"},
        },
    }) is None
    assert parse_evolution_payload({
        "event": "messages.upsert",
        "data": {
            "key": {"id": "msg-5", "fromMe": False, "remoteJid": "1203630000@g.us"},
            "message": {"conversation": "group chat"},
        },
    }) is None


def test_regional_language_detection_and_tts_helpers():
    assert detect_regional_language_heuristic("Piye kabare Gunung Merapi saiki? Opo omahku aman?") == "jv"
    assert detect_regional_language_heuristic("Kumaha status Gunung Tangkuban Parahu ayeuna? Aman teu?") == "su"
    assert detect_regional_language_heuristic("Kenken kondisi Gunung Agung jani? Suksma") == "ban"
    assert detect_regional_language_heuristic("Baa kondisi Gunuang Marapi kini? Indak ado gampo?") == "min"
    assert detect_regional_language_heuristic("Bagaimana status Gunung Merapi hari ini?") is None

    assert parse_language_code("basa sunda") == "su"
    assert parse_language_code("jawa") == "jv"
    assert select_voice_for_language("jv") == "jv-ID-SitiNeural"
    assert select_voice_for_language("su") == "su-ID-TutiNeural"

    spoken = prepare_text_for_speech("Status **Gunung Merapi** Level III, radius 5 km dari PVMBG https://example.com")
    assert "P V M B G" in spoken
    assert "Level tiga" in spoken
    assert "kilometer" in spoken
    assert "https://" not in spoken
    assert "*" not in spoken


def test_commands_and_greeting(client: TestClient):
    r_help = client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "628111111111", "user_input": "/help"},
    )
    assert r_help.status_code == 200
    assert "LAVA" in r_help.json()["output"]
    assert "/bahasa" in r_help.json()["output"]

    r_greet = client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "628111111111", "user_input": "Halo LAVA"},
    )
    assert r_greet.status_code == 200
    assert r_greet.json()["intent"] == "GREETING"

    r_lang = client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "628111111111", "user_input": "/bahasa sunda"},
    )
    assert r_lang.status_code == 200
    assert r_lang.json()["intent"] == "CMD_LANG_SET"
    assert r_lang.json()["language"] == "su"

    # Reset language back to auto
    client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "628111111111", "user_input": "/bahasa auto"},
    )


def test_location_share_consent_and_proactive_alert_flow(client: TestClient):
    phone = "628222222222"

    with (
        patch("services.whatsapp_location.get_mount_code", return_value=SAMPLE_VOLCANOES),
        patch("services.whatsapp_location.get_volcano_var_data", return_value=None),
        patch("services.whatsapp_location.get_geohazard_location_awareness", return_value={}),
        patch("services.whatsapp_location.geolocator.reverse", side_effect=Exception("offline test")),
    ):
        # Step 1: User shares location near Mount Merapi (Sleman)
        r_loc = client.post(
            "/api/v1/whatsapp/analyze",
            headers=AUTH_HEADERS,
            json={
                "phone_number": phone,
                "latitude": -7.65,
                "longitude": 110.42,
                "location_name": "Kec. Pakem, Sleman",
            },
        )
        assert r_loc.status_code == 200
        body_loc = r_loc.json()
        assert body_loc["intent"] == "LOCATION_SHARE_CONSENT_PROMPT"
        assert body_loc["awaiting_consent"] is True
        assert "Merapi" in body_loc["output"]
        assert "SETUJU" in body_loc["output"]

        # Step 2: User replies with regional/Indonesian consent ("Nggih" / "SETUJU")
        r_consent = client.post(
            "/api/v1/whatsapp/analyze",
            headers=AUTH_HEADERS,
            json={"phone_number": phone, "user_input": "SETUJU"},
        )
        assert r_consent.status_code == 200
        body_consent = r_consent.json()
        assert body_consent["intent"] == "LOCATION_CONSENT_ACCEPTED"
        assert body_consent["consent_saved"] is True

        # Step 3: User checks /lokasi
        r_status = client.post(
            "/api/v1/whatsapp/analyze",
            headers=AUTH_HEADERS,
            json={"phone_number": phone, "user_input": "/lokasi"},
        )
        assert r_status.status_code == 200
        assert "AKTIF" in r_status.json()["output"]

    # Step 4: Admin logs in & triggers simulated eruption alert near Merapi
    r_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@lava.pvmbg.go.id", "password": "testpass123"},
    )
    assert r_login.status_code == 200
    jwt_headers = {"Authorization": f"Bearer {r_login.json()['access_token']}"}

    # Verify subscriber appears in Admin Dashboard API with masked phone
    r_subs = client.get("/api/v1/admin/subscribers", headers=jwt_headers)
    assert r_subs.status_code == 200
    assert r_subs.json()["total"] == 1
    assert r_subs.json()["items"][0]["phone_masked"] == "6282****222"

    # Trigger simulated Merapi alert with mocked Evolution API send_text
    with patch("services.alert_monitor.evolution_client.send_text", new_callable=AsyncMock, return_value={"ok": True}) as mock_send:
        r_alert = client.post(
            "/api/v1/admin/alerts/trigger",
            headers=jwt_headers,
            json={
                "disaster_type": "volcano_eruption",
                "title": "Simulasi Erupsi Gunung Merapi",
                "severity": "critical",
                "summary": "Teramati awan panas guguran sejauh 4 km ke arah barat daya.",
                "recommendation": "Warga dalam radius 7 km harap segera mengungsi.",
                "latitude": -7.5407,
                "longitude": 110.4457,
                "radius_km": 30.0,
                "volcano_code": "MER",
                "volcano_name": "Merapi",
                "is_simulation": True,
            },
        )
        assert r_alert.status_code == 200
        alert_body = r_alert.json()
        assert alert_body["matched_users"] == 1
        assert alert_body["delivered"] == 1
        assert mock_send.await_count == 1
        sent_phone, sent_text = mock_send.await_args.args
        assert sent_phone == phone
        assert "SIMULASI DEMO" in sent_text
        assert "Merapi" in sent_text

    # Step 5: Verify alert appears in Admin Alert History & Overview KPI
    r_alerts = client.get("/api/v1/admin/alerts", headers=jwt_headers)
    assert r_alerts.status_code == 200
    assert r_alerts.json()["total"] >= 1
    assert r_alerts.json()["items"][0]["delivery_stats"]["sent"] == 1

    r_overview = client.get("/api/v1/admin/overview", headers=jwt_headers)
    assert r_overview.status_code == 200
    assert r_overview.json()["kpi"]["active_location_subscribers"] == 1
    assert r_overview.json()["kpi"]["total_alert_deliveries"] == 1

    # Step 6: User deletes location (/hapus-lokasi)
    r_del = client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": phone, "user_input": "/hapus-lokasi"},
    )
    assert r_del.status_code == 200
    assert r_del.json()["intent"] == "CMD_DELETE_LOCATION"


def test_voice_note_auto_accessibility_reply(client: TestClient):
    phone = "628333333333"
    with (
        patch("services.whatsapp_processor.transcribe_base64_audio", return_value="Bagaimana status Gunung Merapi?"),
        patch("services.whatsapp_volcano_region.get_mount_code", return_value=SAMPLE_VOLCANOES),
        patch("services.agent_router.get_mount_code", return_value=SAMPLE_VOLCANOES),
        patch("services.agent_router.get_volcano_var_data", return_value=None),
    ):
        res = client.post(
            "/api/v1/whatsapp/analyze",
            headers=AUTH_HEADERS,
            json={
                "phone_number": phone,
                "audio_base64": "T2dnUw==",
                "audio_mimetype": "audio/ogg",
            },
        )
        assert res.status_code == 200
        body = res.json()
        # Accessibility: voice note input automatically activates voice reply!
        assert body["voice_reply_enabled"] is True
        assert "Merapi" in body["output"]
        assert "Level III (Siaga)" in body["output"]


def test_inline_voice_command_and_consent_decline(client: TestClient):
    phone = "628444444444"
    with (
        patch("services.whatsapp_volcano_region.get_mount_code", return_value=SAMPLE_VOLCANOES),
        patch("services.agent_router.get_mount_code", return_value=SAMPLE_VOLCANOES),
        patch("services.agent_router.get_volcano_var_data", return_value=None),
        patch("services.whatsapp_location.get_mount_code", return_value=SAMPLE_VOLCANOES),
        patch("services.whatsapp_location.get_volcano_var_data", return_value=None),
        patch("services.whatsapp_location.get_geohazard_location_awareness", return_value={}),
        patch("services.whatsapp_location.geolocator.reverse", side_effect=Exception("offline test")),
    ):
        # Inline /voice <question> enables voice mode AND answers the question immediately
        r_inline = client.post(
            "/api/v1/whatsapp/analyze",
            headers=AUTH_HEADERS,
            json={"phone_number": phone, "user_input": "/voice Bagaimana status Gunung Semeru?"},
        )
        assert r_inline.status_code == 200
        assert r_inline.json()["voice_reply_enabled"] is True
        assert "Semeru" in r_inline.json()["output"]

        # Share location then decline consent -> must NOT save location
        r_loc = client.post(
            "/api/v1/whatsapp/analyze",
            headers=AUTH_HEADERS,
            json={"phone_number": phone, "latitude": -7.65, "longitude": 110.42},
        )
        assert r_loc.status_code == 200
        assert r_loc.json()["awaiting_consent"] is True

        r_decline = client.post(
            "/api/v1/whatsapp/analyze",
            headers=AUTH_HEADERS,
            json={"phone_number": phone, "user_input": "mboten"},
        )
        assert r_decline.status_code == 200
        assert r_decline.json()["intent"] == "LOCATION_CONSENT_DECLINED"
        assert r_decline.json()["consent_saved"] is False


def test_local_dataset_eruption_and_replay_alert(client: TestClient):
    # Verify real local data/ files are loaded when MAGMA stakeholder keys are absent
    r_eruption = client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "628555555555", "user_input": "Bagaimana erupsi terakhir Gunung Karangetang?"},
    )
    assert r_eruption.status_code == 200
    out = r_eruption.json()["output"]
    assert "Karangetang" in out
    assert "700" in out or "900" in out or "seismogram" in out.lower()

    # Register a user near Semeru (Lumajang) and replay real Semeru eruption from data/
    with patch("services.whatsapp_location.geolocator.reverse", side_effect=Exception("offline test")):
        r_loc = client.post(
            "/api/v1/whatsapp/analyze",
            headers=AUTH_HEADERS,
            json={"phone_number": "628666666666", "latitude": -8.13, "longitude": 113.02, "location_name": "Lumajang, Jawa Timur"},
        )
        assert r_loc.status_code == 200
        r_ok = client.post(
            "/api/v1/whatsapp/analyze",
            headers=AUTH_HEADERS,
            json={"phone_number": "628666666666", "user_input": "SETUJU"},
        )
        assert r_ok.status_code == 200

    r_replay = client.post(
        "/api/v1/admin/alerts/replay-dataset",
        headers=AUTH_HEADERS,
        json={"volcano_code": "SMR", "radius_km": 40.0, "dry_run": True},
    )
    assert r_replay.status_code == 200
    body = r_replay.json()
    assert body["matched_users"] >= 1
    assert "Semeru" in body["title"]


def test_magma_csv_categories_and_explicit_regional_requests(client: TestClient):
    from services.regional_language import extract_explicit_language_request

    # 1. Explicit in-sentence regional language request & 1-word regional detection
    code, stripped = extract_explicit_language_request("Jelaskan status Gunung Merapi pakai bahasa Sunda")
    assert code == "su"
    assert "Merapi" in stripped
    assert detect_regional_language_heuristic("Gunung Merapi aman teu?") == "su"
    assert detect_regional_language_heuristic("Merapi saiki status apa?") == "jv"
    assert detect_regional_language_heuristic("Gunuang Marapi aman?") == "min"
    assert detect_regional_language_heuristic("Boha kabar Gunung Sinabung?") == "bbc"

    # 2. VAR Recommendation from magma_indonesia_2026-12-09.csv (Merapi)
    r_var = client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "628777777771", "user_input": "Rekomendasi resmi Gunung Merapi"},
    )
    assert r_var.status_code == 200
    assert "Boyong" in r_var.json()["output"] or "Rekomendasi" in r_var.json()["output"]

    # 3. VONA (Aviation alert)
    r_vona = client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "628777777771", "user_input": "Apa VONA terbaru Gunung Semeru?"},
    )
    assert r_vona.status_code == 200
    assert r_vona.json()["intent"] == "VONA"
    assert "ORANGE" in r_vona.json()["output"]

    # 4. CCTV, Peta KRB, Glosarium, Gerakan Tanah, Statistik & Klasifikasi
    r_cctv = client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "628777777771", "user_input": "Link CCTV Gunung Bromo"},
    )
    assert r_cctv.status_code == 200
    assert r_cctv.json()["intent"] == "ASSET_CCTV"
    assert "http" in r_cctv.json()["output"]

    r_krb = client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "628777777771", "user_input": "Peta KRB Gunung Agung"},
    )
    assert r_krb.status_code == 200
    assert r_krb.json()["intent"] == "ASSET_PETA_KRB"
    assert "Agung" in r_krb.json()["output"]

    r_glos = client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "628777777771", "user_input": "Apa itu Active Degassing?"},
    )
    assert r_glos.status_code == 200
    assert r_glos.json()["intent"] == "GLOSSARY"
    assert "gas vulkanik" in r_glos.json()["output"].lower()

    r_gm = client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "628777777771", "user_input": "Laporan gerakan tanah di Natuna"},
    )
    assert r_gm.status_code == 200
    assert r_gm.json()["intent"] == "GROUND_MOVEMENT"
    assert "Natuna" in r_gm.json()["output"]

    r_klas = client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "628777777771", "user_input": "Klasifikasi tipe gunung api Gunung Agung"},
    )
    assert r_klas.status_code == 200
    assert r_klas.json()["intent"] == "VOLCANO_CLASSIFICATION"
    assert "Tipe A" in r_klas.json()["output"]


def test_admin_login_and_bearer_contract(client):
    credentials = {
        "email": settings.DEFAULT_ADMIN_EMAIL,
        "password": settings.DEFAULT_ADMIN_PASSWORD,
    }
    assert client.get("/health").status_code == 200
    response = client.post("/api/v1/auth/login", json=credentials)
    assert response.status_code == 200
    payload = response.json()
    assert set(payload["user"]) == {"id", "name", "email", "role"}
    assert payload["token_type"] == "bearer"
    headers = {"Authorization": f"Bearer {payload['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=headers).json()["user"]["id"] == payload["user"]["id"]
    assert client.get("/api/v1/admin/overview", headers=headers).status_code == 200

    expired = create_access_token({"sub": payload["user"]["id"]}, expires_minutes=-1)
    assert client.get("/api/v1/admin/overview").status_code == 401
    assert client.get("/api/v1/admin/overview", headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert client.get("/api/v1/admin/overview", headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={**credentials, "password": token_urlsafe(24)}).status_code == 401


def test_admin_role_and_registration_require_authorization(client):
    login = client.post("/api/v1/auth/login", json={
        "email": settings.DEFAULT_ADMIN_EMAIL, "password": settings.DEFAULT_ADMIN_PASSWORD,
    }).json()
    credentials = {"email": "other-admin@example.org", "password": token_urlsafe(24)}
    registration = {"name": "Other admin", **credentials}
    assert client.post("/api/v1/auth/register", json=registration).status_code == 401
    assert client.post("/api/v1/auth/register", json=registration, headers=AUTH_HEADERS).status_code == 403
    created = client.post(
        "/api/v1/auth/register",
        json=registration,
        headers={"Authorization": f"Bearer {login['access_token']}"},
    )
    assert created.status_code == 200
    payload = created.json()
    headers = {"Authorization": f"Bearer {payload['access_token']}"}

    with SessionLocal() as db:
        account = db.get(AdminUser, payload["user"]["id"])
        account.role = "viewer"
        db.commit()
        assert client.post("/api/v1/auth/login", json=credentials).status_code == 403
        assert client.get("/api/v1/admin/overview", headers=headers).status_code == 403

        account.is_active = False
        db.commit()
        assert client.post("/api/v1/auth/login", json=credentials).status_code == 403
        assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
