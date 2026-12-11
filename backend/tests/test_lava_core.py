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
os.environ["APP_ID"] = ""
os.environ["SECRET_KEY"] = ""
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
    with patch("main.bootstrap_token", return_value=False):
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


def test_magma_fail_closed_without_local_test_data(client: TestClient):
    """When MAGMA Stakeholder credentials are absent, LAVA must fail closed (never serve stale local test data)."""
    r_login = client.post(
        "/api/v1/auth/login",
        json={"email": settings.DEFAULT_ADMIN_EMAIL, "password": settings.DEFAULT_ADMIN_PASSWORD},
    )
    assert r_login.status_code == 200
    jwt_headers = {"Authorization": f"Bearer {r_login.json()['access_token']}"}

    r_summary = client.get("/api/v1/admin/disasters/summary", headers=jwt_headers)
    assert r_summary.status_code == 200
    body = r_summary.json()
    assert body["volcanoes"]["total_monitored"] == 0
    assert body["latest_eruptions"] == []
    assert "local_eruption_dataset" not in body


def test_explicit_regional_language_requests():
    from services.regional_language import extract_explicit_language_request

    code, stripped = extract_explicit_language_request("Jelaskan status Gunung Merapi pakai bahasa Sunda")
    assert code == "su"
    assert "Merapi" in stripped
    assert detect_regional_language_heuristic("Gunung Merapi aman teu?") == "su"
    assert detect_regional_language_heuristic("Merapi saiki status apa?") == "jv"
    assert detect_regional_language_heuristic("Gunuang Marapi aman?") == "min"
    assert detect_regional_language_heuristic("Boha kabar Gunung Sinabung?") == "bbc"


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


def test_magma_token_persisted_and_login_rate_limited(client: TestClient):
    """Login MAGMA maks 1x/jam: token disimpan di DB dan dipakai ulang setelah restart."""
    from unittest.mock import MagicMock

    from services import magma_auth

    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = {
        "token": "test-magma-bearer-token-123456",
        "type": "Bearer",
        "days_remaining": 4,
        "expired_at": "2026-12-14 00:00:00",
    }

    with (
        patch.object(settings, "MAGMA_APP_ID", "test-app-id"),
        patch.object(settings, "MAGMA_SECRET_KEY", "test-secret"),
        patch.object(settings, "MAGMA_CREDENTIAL_EXPIRES_AT", "2099-01-01T00:00:00"),
        patch("services.magma_auth.requests.post", return_value=fake_resp) as mock_post,
    ):
        magma_auth.API_TOKEN = None
        assert magma_auth.auto_login() is True
        assert mock_post.call_count == 1

        # Percobaan kedua dalam 1 jam harus ditolak tanpa memanggil MAGMA.
        assert magma_auth.auto_login() is False
        assert mock_post.call_count == 1
        assert magma_auth.seconds_until_login_allowed() > 3500

        # Simulasi restart backend: token di memori hilang, harus dimuat dari DB tanpa login.
        magma_auth.API_TOKEN = None
        magma_auth._TOKEN_LOADED = False
        assert magma_auth.bootstrap_token() is True
        assert mock_post.call_count == 1
        assert magma_auth.get_auth_header() == {"Authorization": "Bearer test-magma-bearer-token-123456"}

        status = magma_auth.get_token_status()
        assert status["has_token"] is True
        assert "token" not in {k for k in status if k not in ("has_token",)}
        assert "test-magma-bearer-token" not in str(status)

    magma_auth.API_TOKEN = None
    magma_auth._TOKEN_LOADED = False


def test_magma_v2_normalization_and_ttl_cache():
    """Verify MAGMA v2 HTML cleanup, VONA filter endpoint, and server-side TTL caching."""
    from services import magma_client

    magma_client.clear_cache()
    cleaned = magma_client.clean_magma_html(
        '<p style="text-align: justify;">Gempa <strong>M 5.5</strong></p><ol><li>Tetap tenang</li><li>Ikuti BPBD</li></ol>'
    )
    assert cleaned is not None
    assert "<p" not in cleaned
    assert "Gempa M 5.5" in cleaned
    assert "- Tetap tenang" in cleaned

    vona_payload = {
        "data": [
            {
                "uuid": "u1",
                "noticenumber": "2026SMR001",
                "issued": "2026-12-10 10:00:00",
                "code_id": "SMR",
                "volcano": "Semeru",
                "cu_code": "ORANGE",
                "prev_code": "ORANGE",
                "description": "Eruption with volcanic ash cloud.",
                "share": {"url": "https://magma.esdm.go.id/volcano/vona/issued/u1/detail"},
            }
        ]
    }
    with (
        patch.object(settings, "MAGMA_APP_ID", "test-app"),
        patch.object(settings, "MAGMA_SECRET_KEY", "test-secret"),
        patch("services.magma_client.call_api", return_value=vona_payload) as mock_call,
    ):
        r1 = magma_client.get_vona_records(volcano_code="SMR", limit=5)
        r2 = magma_client.get_vona_records(volcano_code="SMR", limit=5)
        assert mock_call.call_count == 1  # second call served from TTL cache
        assert "/api/v2/volcano/vona/filter" in mock_call.call_args.args[0]
        assert r1[0]["nama_gunung_api"] == "Semeru"
        assert r1[0]["source"] == "MAGMA Indonesia, PVMBG"
        assert r1[0]["source_url"] == "https://magma.esdm.go.id/volcano/vona/issued/u1/detail"
        assert r2 == r1

    magma_client.clear_cache()


def test_ai_provider_encrypted_key_usage_and_quota_monitoring(client: TestClient):
    """Verify write-only encrypted AI API key management, usage counting, and near-limit alerts."""
    from unittest.mock import MagicMock

    from services import ai_config_service

    # 1. Encryption roundtrip & tamper rejection
    raw_secret = "gsk_super_secret_test_key_987654321"
    enc = ai_config_service.encrypt_secret(raw_secret)
    assert enc.startswith("enc1:")
    assert raw_secret not in enc
    assert ai_config_service.decrypt_secret(enc) == raw_secret
    assert ai_config_service.decrypt_secret(enc[:-2] + "XX") is None

    # 2. Admin login
    r_login = client.post(
        "/api/v1/auth/login",
        json={"email": settings.DEFAULT_ADMIN_EMAIL, "password": settings.DEFAULT_ADMIN_PASSWORD},
    )
    assert r_login.status_code == 200
    jwt_headers = {"Authorization": f"Bearer {r_login.json()['access_token']}"}

    # 3. Invalid key rejected when validate_before_save=True
    bad_resp = MagicMock()
    bad_resp.status_code = 401
    bad_resp.headers = {}
    bad_resp.json.return_value = {"error": {"message": "Invalid API Key"}}
    with patch("services.ai_config_service.requests.post", return_value=bad_resp):
        r_bad = client.put(
            "/api/v1/admin/ai/providers/groq",
            headers=jwt_headers,
            json={"api_key": "gsk_invalid_key_1234", "validate_before_save": True},
        )
        assert r_bad.status_code == 400

    # 4. Valid key accepted, encrypted in DB, rate-limit headers captured, raw key never leaked
    ok_resp = MagicMock()
    ok_resp.status_code = 200
    ok_resp.headers = {
        "x-ratelimit-limit-requests": "1000",
        "x-ratelimit-remaining-requests": "150",  # 15% remaining -> near_limit!
        "x-ratelimit-reset-requests": "4m12s",
        "x-ratelimit-limit-tokens": "6000",
        "x-ratelimit-remaining-tokens": "5200",
        "x-ratelimit-reset-tokens": "9s",
    }
    ok_resp.json.return_value = {
        "choices": [{"message": {"content": "OK"}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
    }
    with patch("services.ai_config_service.requests.post", return_value=ok_resp):
        r_save = client.put(
            "/api/v1/admin/ai/providers/groq",
            headers=jwt_headers,
            json={
                "api_key": raw_secret,
                "model": "llama-3.3-70b-versatile",
                "is_primary": True,
                "validate_before_save": True,
            },
        )
        assert r_save.status_code == 200
        assert raw_secret not in r_save.text

        # Run explicit test call and verify quota tracking + near_limit detection
        r_test = client.post("/api/v1/admin/ai/providers/groq/test", headers=jwt_headers, json={})
        assert r_test.status_code == 200
        assert r_test.json()["result"]["ok"] is True

    r_get = client.get("/api/v1/admin/ai/providers", headers=jwt_headers)
    assert r_get.status_code == 200
    assert raw_secret not in r_get.text
    payload = r_get.json()
    groq_card = next(p for p in payload["providers"] if p["provider"] == "groq")
    assert groq_card["configured"] is True
    assert groq_card["key_source"] == "database"
    assert groq_card["key_hint"] == "gsk_••••4321"
    assert groq_card["model"] == "llama-3.3-70b-versatile"
    assert groq_card["limit_status"] == "near_limit"
    assert groq_card["rate_limit"]["remaining_requests"] == 150
    assert groq_card["rate_limit"]["limit_requests"] == 1000
    assert groq_card["usage_today"]["requests"] >= 2
    assert groq_card["usage_today"]["total_tokens"] >= 30
    assert len(payload["recent_logs"]) >= 2

    # 5. Clear saved DB key override cleanly
    r_clear = client.put(
        "/api/v1/admin/ai/providers/groq",
        headers=jwt_headers,
        json={"clear_saved_key": True, "validate_before_save": False},
    )
    assert r_clear.status_code == 200
    ai_config_service.invalidate_config_cache()


def test_volcano_entity_shielding_ambiguous_guards_and_regional_continuity():
    """Verify common-word volcano guards, entity shielding across translation, and multi-turn dialect stickiness."""
    from services.regional_language import detect_and_translate_to_indonesian
    from utils.extraction import detect_volcano_codes, restore_volcano_entities, shield_volcano_entities

    volcanoes = [
        {"ga_code": "IBU", "ga_nama_gapi": "Ibu", "ga_status": 2},
        {"ga_code": "IYA", "ga_nama_gapi": "Iya", "ga_status": 2},
        {"ga_code": "GED", "ga_nama_gapi": "Gede", "ga_status": 1},
        {"ga_code": "BAT", "ga_nama_gapi": "Batur", "ga_status": 1},
        {"ga_code": "LWK", "ga_nama_gapi": "Lewotobi Laki-laki", "ga_status": 2},
        {"ga_code": "MER", "ga_nama_gapi": "Merapi", "ga_status": 3},
        {"ga_code": "MAR", "ga_nama_gapi": "Marapi", "ga_status": 2},
    ]

    # Exact & live code matching
    assert detect_volcano_codes("Kumaha aktivitas gunung ibu", volcanoes) == ["IBU"]
    assert detect_volcano_codes("status gunung iya sekarang", volcanoes) == ["IYA"]
    assert detect_volcano_codes("status gunung gede ayeuna", volcanoes) == ["GED"]
    assert detect_volcano_codes("kondisi lewotobi laki-laki", volcanoes) == ["LWK"]
    assert detect_volcano_codes("status gunung marapi", volcanoes) == ["MAR"]
    assert detect_volcano_codes("status gunung merapi", volcanoes) == ["MER"]

    # Ambiguous common-word guards MUST NOT false-trigger
    assert detect_volcano_codes("iya terima kasih", volcanoes) is None
    assert detect_volcano_codes("tadi ada gempa gede di bandung", volcanoes) is None
    assert detect_volcano_codes("ibu saya tinggal di sleman", volcanoes) is None
    assert detect_volcano_codes("batur abdi bade ka kota", volcanoes) is None

    # Entity shield survives aggressive mistranslation
    shielded, placeholders, codes = shield_volcano_entities("Kumaha aktivitas gunung ibu", volcanoes)
    assert codes == ["IBU"]
    assert "VOLCANO_ENTITY_0" in shielded
    assert restore_volcano_entities("Bagaimana aktivitas VOLCANO_ENTITY_0", placeholders) == "Bagaimana aktivitas Gunung Ibu"

    # Simulated LLM translator that preserves placeholder -> exact canonical Gunung Ibu preserved
    with patch(
        "services.regional_language.model_chat",
        return_value='{"detected_lang": "su", "indonesian_text": "Bagaimana aktivitas VOLCANO_ENTITY_0"}',
    ):
        prep = detect_and_translate_to_indonesian(
            "Kumaha aktivitas gunung ibu",
            preferred_language="auto",
            volcano_list=volcanoes,
        )
        assert prep.detected_language == "su"
        assert prep.target_language == "su"
        assert prep.preserved_volcano_codes == ["IBU"]
        assert "Gunung Ibu" in prep.indonesian_query

    # Multi-turn continuity: short neutral reply "Gunung ibu" after Sundanese keeps Sundanese!
    prep_turn2 = detect_and_translate_to_indonesian(
        "Gunung ibu",
        preferred_language="auto",
        previous_language="su",
        volcano_list=volcanoes,
    )
    assert prep_turn2.target_language == "su"
    assert prep_turn2.preserved_volcano_codes == ["IBU"]
