"""Automated security verification tests for LAVA Backend.

Covers Hackathon security requirements:
1. No hardcoded credentials/secrets in core configuration.
2. Strict authentication on all admin and media/upload endpoints.
3. Strict input validation and audio upload MIME/size/signature checks.
4. Optional webhook shared-secret verification.
5. HTTP security headers, Cache-Control: no-store, and HTTPS HSTS.
6. Admin login brute-force rate limiting (HTTP 429).
"""

from __future__ import annotations

import base64
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from core.config import settings
from db.session import Base, get_db
from main import app
from routes.v1 import auth as auth_routes
from routes.v1.webhook import parse_evolution_payload
from services.whisper_transcriber import (
    sanitize_audio_filename,
    validate_audio_bytes,
    validate_base64_audio_payload,
)
from services.evolution_client import EvolutionClient
import httpx

AUTH_HEADERS = {"Authorization": f"Bearer {settings.MS_KEY or 'test-lava-ms-key'}"}


@pytest.mark.asyncio
@pytest.mark.parametrize("secret", ["", "unit-test-webhook-secret"])
async def test_configure_webhook_sends_secret_without_returning_it(secret):
    client = AsyncMock()
    client.post.return_value = httpx.Response(200, json={
        "enabled": True,
        "headers": {"x-webhook-secret": secret},
        "webhook": {"headers": {"x-webhook-secret": secret}},
    })
    with patch.object(settings, "WEBHOOK_SECRET", secret), patch(
        "services.evolution_client.httpx.AsyncClient",
    ) as transport:
        transport.return_value.__aenter__.return_value = client
        result = await EvolutionClient().configure_webhook()
    webhook = client.post.call_args.kwargs["json"]["webhook"]
    assert webhook["byEvents"] is False and webhook["base64"] is False
    assert webhook.get("headers", {}) == ({"x-webhook-secret": secret} if secret else {})
    assert result["ok"] is True
    assert "headers" not in result["data"]
    assert "headers" not in result["data"]["webhook"]


@pytest.fixture()
def sec_client(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'security.db'}")
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def _override_db():
        async with sessions() as session:
            yield session

    async def _init_isolated_db():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    app.dependency_overrides[get_db] = _override_db
    try:
        with (
            patch("main.init_db", side_effect=_init_isolated_db),
            patch("main._seed_default_admin", new=AsyncMock()),
            patch("main.bootstrap_token", return_value=False),
        ):
            with TestClient(app) as client:
                yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/api/v1/admin/overview", None),
        ("GET", "/api/v1/admin/disasters/summary", None),
        ("GET", "/api/v1/admin/subscribers", None),
        ("GET", "/api/v1/admin/alerts", None),
        ("POST", "/api/v1/admin/alerts/trigger", {"title": "Test", "summary": "Test alert"}),
        ("GET", "/api/v1/admin/reports", None),
        ("GET", "/api/v1/admin/ai/providers", None),
        ("GET", "/api/v1/admin/whatsapp/status", None),
        ("POST", "/api/v1/whatsapp/analyze", {"phone_number": "628123456789", "user_input": "Halo"}),
        ("GET", "/api/v1/auth/me", None),
        ("POST", "/api/v1/auth/register", {"name": "Admin Baru", "email": "baru@lava.id", "password": "Password123!"}),
    ],
)
def test_admin_and_upload_endpoints_require_authentication(sec_client: TestClient, method: str, path: str, body):
    res = sec_client.request(method, path, json=body)
    assert res.status_code == 401, f"{method} {path} unexpectedly returned {res.status_code}: {res.text}"

    bad_auth = sec_client.request(
        method,
        path,
        headers={"Authorization": "Bearer invalid-token-value"},
        json=body,
    )
    assert bad_auth.status_code == 401


def test_register_admin_rejects_master_key_without_jwt(sec_client: TestClient):
    res = sec_client.post(
        "/api/v1/auth/register",
        headers=AUTH_HEADERS,
        json={"name": "Operator Baru", "email": "operator@lava.pvmbg.go.id", "password": "Password123!"},
    )
    assert res.status_code == 403


@pytest.mark.parametrize("bad_mime", ["application/pdf", "text/html", "image/png", "application/x-executable"])
def test_audio_upload_rejects_disallowed_mimetypes(sec_client: TestClient, bad_mime: str):
    payload_b64 = base64.b64encode(b"OggS\x00\x02dummy-audio-frame").decode("ascii")
    res = sec_client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={
            "phone_number": "6281234567890",
            "audio_base64": payload_b64,
            "audio_mimetype": bad_mime,
        },
    )
    assert res.status_code == 422


@pytest.mark.parametrize(
    "spoofed_bytes",
    [
        b"<script>alert(1)</script>",
        b"<!DOCTYPE html><html><body>x</body></html>",
        b"%PDF-1.7\n1 0 obj",
        b"MZ\x90\x00\x03\x00\x00\x00",
        b"\x7fELF\x02\x01\x01\x00",
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR",
    ],
)
def test_audio_upload_rejects_spoofed_non_audio_magic_bytes(sec_client: TestClient, spoofed_bytes: bytes):
    payload_b64 = base64.b64encode(spoofed_bytes).decode("ascii")
    res = sec_client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={
            "phone_number": "6281234567890",
            "audio_base64": payload_b64,
            "audio_mimetype": "audio/ogg",
        },
    )
    assert res.status_code == 422


def test_audio_upload_rejects_oversized_and_malformed_base64(sec_client: TestClient):
    with patch.object(settings, "MAX_AUDIO_UPLOAD_BYTES", 2048):
        oversized = base64.b64encode(b"OggS" + (b"\x00" * 3000)).decode("ascii")
        res = sec_client.post(
            "/api/v1/whatsapp/analyze",
            headers=AUTH_HEADERS,
            json={
                "phone_number": "6281234567890",
                "audio_base64": oversized,
                "audio_mimetype": "audio/ogg",
            },
        )
        assert res.status_code == 422

    bad_b64 = sec_client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={
            "phone_number": "6281234567890",
            "audio_base64": "%%%not-valid-base64%%%",
            "audio_mimetype": "audio/ogg",
        },
    )
    assert bad_b64.status_code == 422


def test_audio_upload_accepts_valid_ogg_and_sanitizes_filename():
    valid_bytes = b"OggS\x00\x02\x00\x00\x00\x00\x00\x00\x00\x00valid-opus-frame"
    raw_b64 = base64.b64encode(valid_bytes).decode("ascii")
    decoded, mime = validate_base64_audio_payload(raw_b64, "audio/ogg; codecs=opus")
    assert decoded == valid_bytes
    assert mime == "audio/ogg"
    assert validate_audio_bytes(valid_bytes, "audio/ogg; codecs=opus") == "audio/ogg"

    safe_name = sanitize_audio_filename("../../etc/passwd\r\nX-Inject: 1.ogg", "audio/ogg")
    assert "/" not in safe_name and "\\" not in safe_name and "\r" not in safe_name and "\n" not in safe_name
    assert safe_name.endswith(".ogg")


def test_input_validation_bounds_on_whatsapp_and_admin_endpoints(sec_client: TestClient):
    # Invalid latitude/longitude range & unpaired coordinates
    assert sec_client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "6281234567890", "latitude": 95.0, "longitude": 110.0},
    ).status_code == 422

    assert sec_client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "6281234567890", "latitude": -7.5},
    ).status_code == 422

    # Oversized text > 4000 chars
    assert sec_client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "6281234567890", "user_input": "A" * 4001},
    ).status_code == 422

    # Invalid phone format
    assert sec_client.post(
        "/api/v1/whatsapp/analyze",
        headers=AUTH_HEADERS,
        json={"phone_number": "6281; DROP TABLE users;--", "user_input": "Halo"},
    ).status_code == 422

    # Admin TriggerAlertRequest invalid radius / severity / disaster_type
    assert sec_client.post(
        "/api/v1/admin/alerts/trigger",
        headers=AUTH_HEADERS,
        json={
            "disaster_type": "volcano_eruption",
            "title": "Uji radius",
            "severity": "warning",
            "summary": "Ringkasan uji",
            "radius_km": 999.0,
        },
    ).status_code == 422

    assert sec_client.post(
        "/api/v1/admin/alerts/trigger",
        headers=AUTH_HEADERS,
        json={
            "disaster_type": "alien_invasion",
            "title": "Uji tipe",
            "severity": "warning",
            "summary": "Ringkasan uji",
        },
    ).status_code == 422

    assert sec_client.post(
        "/api/v1/admin/alerts/trigger",
        headers=AUTH_HEADERS,
        json={
            "disaster_type": "manual",
            "title": "Uji severity",
            "severity": "ultra",
            "summary": "Ringkasan uji",
        },
    ).status_code == 422

    # Admin ConfigureWebhookRequest rejects non-http(s) callback scheme
    assert sec_client.post(
        "/api/v1/admin/whatsapp/configure-webhook",
        headers=AUTH_HEADERS,
        json={"callback_url": "javascript:alert(1)"},
    ).status_code == 422

    # Admin query limit bounds
    assert sec_client.get("/api/v1/admin/alerts?limit=9999", headers=AUTH_HEADERS).status_code == 422


def test_webhook_secret_enforcement_and_payload_bounds(sec_client: TestClient):
    sample_event = {"event": "connection.update", "data": {}}
    with patch.object(settings, "WEBHOOK_SECRET", "super-secret-webhook-token"):
        no_secret = sec_client.post("/api/v1/webhook/evolution", json=sample_event)
        assert no_secret.status_code == 401

        wrong_secret = sec_client.post(
            "/api/v1/webhook/evolution",
            headers={"X-Webhook-Secret": "wrong-token"},
            json=sample_event,
        )
        assert wrong_secret.status_code == 401

        good_secret = sec_client.post(
            "/api/v1/webhook/evolution",
            headers={"X-Webhook-Secret": "super-secret-webhook-token"},
            json=sample_event,
        )
        assert good_secret.status_code == 200

    # Out-of-range coordinates are dropped and long text is capped to 4000 chars
    parsed = parse_evolution_payload({
        "event": "messages.upsert",
        "data": {
            "key": {"id": "sec-bound-1", "fromMe": False, "remoteJid": "6281234567890@s.whatsapp.net"},
            "message": {
                "conversation": "X" * 5000,
                "locationMessage": {"degreesLatitude": 123.45, "degreesLongitude": 250.0},
            },
        },
    })
    assert parsed is not None
    assert len(parsed["text"]) == 4000
    assert parsed["latitude"] is None and parsed["longitude"] is None


def test_security_headers_and_hsts_on_https(sec_client: TestClient):
    res = sec_client.get("/health")
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "camera=()" in (res.headers.get("Permissions-Policy") or "")

    https_res = sec_client.get("/health", headers={"X-Forwarded-Proto": "https"})
    assert "max-age=31536000" in (https_res.headers.get("Strict-Transport-Security") or "")

    admin_res = sec_client.get("/api/v1/auth/me", headers=AUTH_HEADERS)
    assert admin_res.status_code == 200
    assert admin_res.headers.get("Cache-Control") == "no-store"


def test_admin_login_brute_force_rate_limit(sec_client: TestClient):
    unique_email = "bruteforce-test@lava.pvmbg.go.id"
    auth_routes._LOGIN_FAILURES.clear()
    try:
        with patch.object(settings, "AUTH_LOGIN_MAX_ATTEMPTS", 3):
            for _ in range(3):
                r = sec_client.post(
                    "/api/v1/auth/login",
                    json={"email": unique_email, "password": "wrong-password"},
                )
                assert r.status_code == 401
            blocked = sec_client.post(
                "/api/v1/auth/login",
                json={"email": unique_email, "password": "wrong-password"},
            )
            assert blocked.status_code == 429
    finally:
        auth_routes._LOGIN_FAILURES.clear()


def test_no_hardcoded_credentials_in_config_source():
    config_src = (Path(__file__).resolve().parent.parent / "core" / "config.py").read_text(encoding="utf-8")
    forbidden_literals = [
        "lavaadmin123",
        "lava-dev-api-key-change-me",
        "lava-jwt-secret-change-in-production",
        "gsk_",
        "AIza",
        "sk-or-v1-",
    ]
    for literal in forbidden_literals:
        assert literal not in config_src, f"Hardcoded secret literal found in config.py: {literal}"


def test_mandatory_pvmbg_attribution_and_non_official_disclaimer():
    from datetime import datetime
    from models.disaster_alert import DisasterAlert
    from services.alert_monitor import format_alert_message
    from services.whatsapp_processor import ensure_non_official_disclaimer

    sample_reply = (
        "Status aktivitas Gunung Merapi: Level III (Siaga).\n"
        "Sumber: MAGMA Indonesia, PVMBG — https://magma.esdm.go.id/"
    )
    attributed = ensure_non_official_disclaimer(sample_reply)
    assert "MAGMA Indonesia, PVMBG" in attributed
    assert "bukan kanal peringatan resmi PVMBG" in attributed

    alert = DisasterAlert(
        id="a-1",
        external_event_id="ext-1",
        disaster_type="volcano_eruption",
        title="Simulasi Erupsi Gunung Merapi",
        severity="critical",
        summary="Awan panas guguran 3 km.",
        recommendation="Ikuti arahan PVMBG dan BPBD.",
        source="MAGMA ESDM",
        is_simulation=True,
        created_at=datetime(2026, 12, 12, 1, 0, 0),
    )
    alert_text = format_alert_message(alert, distance_km=12.5, locality_name="Sleman")
    assert "MAGMA Indonesia, PVMBG" in alert_text
    assert "2026-12-12 08:00 WIB" in alert_text
    assert "bukan kanal peringatan resmi PVMBG" in alert_text
    assert "[SIMULASI DEMO]" in alert_text
