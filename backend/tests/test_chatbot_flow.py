"""Exercise the real WhatsApp endpoint, session memory and routing without network."""

import asyncio
import json
from contextlib import ExitStack, asynccontextmanager
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from test_lava_core import AUTH_HEADERS

from db.session import Base, get_db
from routes.v1.whatsapp import router
from core.config import settings


IBU = {
    "ga_code": "IBU", "ga_nama_gapi": "Ibu", "ga_status": 2,
    "ga_kab_gapi": "Halmahera Barat", "ga_prov_gapi": "Maluku Utara",
}
KELUD = {
    "ga_code": "KLD", "ga_nama_gapi": "Kelud", "ga_status": 1,
    "ga_kab_gapi": "Kediri", "ga_prov_gapi": "Jawa Timur",
}
RECOMMENDATION = (
    "Masyarakat dilarang beraktivitas dalam radius 3 km dari kawah. "
    + "Ikuti arahan petugas setempat. " * 30
    + "Hindari sektor utara sejauh 5 km."
)
REPORT = {
    "laporan_terakhir": {
        "tanggal": "2026-12-10",
        "visual": {"deskripsi": "Asap kawah teramati berwarna putih."},
        "gempa": {"deskripsi": ["Terekam 12 gempa letusan."]},
        "rekomendasi": RECOMMENDATION,
    },
    "share": {"url": "https://magma.esdm.go.id/report/flow-test"},
}


@pytest.fixture
def chat_client(tmp_path):
    # A separate DB avoids core.client's module cleanup unlinking pooled connections.
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'chatbot.db'}")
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
    app.include_router(router, prefix="/api/v1/whatsapp")
    app.dependency_overrides[get_db] = test_db
    with TestClient(app) as client:
        yield client


@pytest.fixture
def official_services():
    with ExitStack() as stack:
        mocks = {}
        for name in ("services.agent_router.get_mount_code", "services.whatsapp_volcano_region.get_mount_code"):
            mocks[name] = stack.enter_context(patch(name, return_value=[IBU, KELUD]))
        for name in ("services.agent_router.load_volcano_cache", "services.whatsapp_follow_ups.load_volcano_cache"):
            mocks[name] = stack.enter_context(patch(name, return_value=None))
        stack.enter_context(patch("services.agent_router.get_volcano_var_data", return_value=REPORT))
        stack.enter_context(patch("services.agent_router.get_volcano_eruptions_by_code", return_value=[]))
        stack.enter_context(patch("services.agent_router.model_chat", side_effect=AssertionError("Live facts must not be generated")))
        stack.enter_context(patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected network request")))
        send = stack.enter_context(patch("services.whatsapp_processor.evolution_client.send_text", new_callable=AsyncMock))
        yield mocks
        send.assert_not_called()


def _ask(client, text, phone="628111777000"):
    response = client.post("/api/v1/whatsapp/analyze", headers=AUTH_HEADERS, json={
        "phone_number": phone,
        "user_input": text,
        "deliver_via_whatsapp": False,
    })
    assert response.status_code == 200, response.text
    return response.json()


def _sundanese_translation(messages, **kwargs):
    prompt = messages[-1].content
    if messages[0].content.startswith("Check an Indonesian"):
        return json.dumps({"complete": True, "equivalent": True})
    if "indonesian_text" in prompt:
        return json.dumps({"detected_lang": "su", "indonesian_text": "Bagaimana aktivitas VOLCANO_ENTITY_0"})
    source = prompt.split("TEKS ASLI (Bahasa Indonesia):\n", 1)[1]
    substitutions = {
        "pada data": "dumasar kana data", "yang tersedia": "anu aya",
        "Kegempaan Terekam": "Lini anu kacatet", "gempa letusan": "lini bituna gunung",
        "Rekomendasi Resmi": "Pituduh resmi", "Masyarakat dilarang beraktivitas dalam radius":
        "Warga teu meunang ngalakukeun kagiatan dina radius",
        "dari kawah": "ti kawah", "Ikuti arahan petugas setempat": "Turutan pituduh patugas satempat",
        "Hindari sektor": "Singkahan séktor", "sejauh": "sajauh",
    }
    for original, translated in substitutions.items():
        source = source.replace(original, translated)
    return source


def test_screenshot_phrase_and_short_followup_keep_subject_and_sunda(chat_client, official_services):
    with patch("services.regional_language.model_chat", side_effect=_sundanese_translation):
        first = _ask(chat_client, "Kumaha aktivitas gunung ibu")
        second = _ask(chat_client, "Gunung ibu")

    assert first["session_id"] == second["session_id"]
    for response in (first, second):
        assert response["intent"] == "VOLCANO_STATUS"
        assert response["language"] == "su"
        answer = response["output"]
        for fact in ("Gunung Ibu", "Level II (Waspada)", "2026-12-10", "12 lini bituna gunung", "Warga teu meunang", "3 km ti kawah", "sajauh 5 km", REPORT["share"]["url"]):
            assert fact in answer
        assert "Kegempaan Terekam" not in answer and RECOMMENDATION not in answer
        assert "dumasar kana data" in answer
        assert "Sebutkan" not in answer
        assert "VOLCANO_ENTITY" not in answer and "LAVA_FACT" not in answer
    assert first["translated_query"] == "Bagaimana aktivitas Gunung Ibu"
    assert second["translated_query"] is None


def test_provider_outage_still_delivers_official_report(chat_client, official_services):
    with patch("services.regional_language.model_chat", return_value=None):
        response = _ask(chat_client, "Kumaha aktivitas gunung ibu")
    assert response["intent"] == "VOLCANO_STATUS"
    assert "Gunung Ibu" in response["output"]
    assert RECOMMENDATION in response["output"]
    assert "Level II (Waspada)" in response["output"]
    assert response["translated_query"] is None


def test_slow_lookup_returns_an_answer_instead_of_silence(chat_client, official_services):
    async def slow_lookup(*args):
        await asyncio.sleep(10)

    with patch.object(settings, "CHAT_QUERY_TIMEOUT_SECONDS", 0.01), patch(
        "services.whatsapp_processor.answer_ranked_volcano_query", side_effect=slow_lookup,
    ):
        response = _ask(chat_client, "Gunung Ibu")
    assert response["intent"] == "DATA_UNAVAILABLE"
    assert "belum dapat dipastikan" in response["output"]
    assert response["suggested_follow_up"] is None


def test_lookup_exception_returns_an_answer(chat_client, official_services):
    with patch("services.whatsapp_processor.answer_ranked_volcano_query", side_effect=ValueError("invalid response")):
        response = _ask(chat_client, "Gunung Ibu")
    assert response["intent"] == "DATA_UNAVAILABLE"
    assert "invalid response" not in response["output"]
    assert "Level II" not in response["output"]


@pytest.mark.parametrize("question", ["Kumaha aktivitas gunung ibu", "Gunung paling aktif"])
def test_magma_outage_never_reports_normal_or_invents_status(chat_client, official_services, question):
    official_services["services.agent_router.get_mount_code"].return_value = []
    official_services["services.whatsapp_volcano_region.get_mount_code"].return_value = []
    with patch("services.regional_language.model_chat", return_value=None):
        response = _ask(chat_client, question)
    assert response["intent"] == "DATA_UNAVAILABLE"
    assert "belum dapat memastikan" in response["output"]
    assert "Level II" not in response["output"]
    assert "tidak ada gunung" not in response["output"].lower()
    assert response["suggested_follow_up"] is None


def test_alias_with_province_routes_to_specific_volcano(chat_client, official_services):
    with patch("services.regional_language.model_chat", return_value=None):
        response = _ask(chat_client, "Bagaimana aktivitas Gunung Kelut di Jawa Timur?")
    assert response["intent"] == "VOLCANO_STATUS"
    assert "Gunung Kelud" in response["output"]
    assert "Level I (Normal)" in response["output"]
    assert "Gunung api di Jawa Timur" not in response["output"]


def test_multi_option_followup_numeric_selection_and_regional_continuity(chat_client, official_services):
    fake_vona = [
        {
            "volcano": "Ibu",
            "ga_code": "IBU",
            "cu_code": "ORANGE",
            "prev_code": "ORANGE",
            "local_datetime": "2026-12-10 12:00:00",
            "time_zone": "WIT",
            "noticenumber": "2026IBU999",
            "description": "Eruption with volcanic ash cloud.",
            "source_url": "https://magma.esdm.go.id/vona/2026IBU999",
        }
    ]
    with patch("services.regional_language.model_chat", return_value=None), patch(
        "services.agent_router.get_vona_records", return_value=fake_vona,
    ):
        # Turn 1: Ask status -> receive 3 grounded follow-up options (eruption, VONA, province)
        t1 = _ask(chat_client, "Bagaimana aktivitas Gunung Ibu?", phone="628111888001")
        assert t1["intent"] == "VOLCANO_STATUS"
        opts1 = t1.get("follow_up_options") or []
        assert len(opts1) == 3
        assert opts1[1]["id"] == "volcano_vona"
        assert "balas angka 1, 2, atau 3" in t1["output"]

        # Turn 2: Reply "2" -> immediately executes VONA Gunung Ibu and updates menu without repeating status/VONA
        t2 = _ask(chat_client, "2", phone="628111888001")
        assert t2["intent"] == "VONA"
        assert "🟠 ORANGE" in t2["output"]
        assert "2026IBU999" in t2["output"]
        opts2_ids = [o["id"] for o in (t2.get("follow_up_options") or [])]
        assert "volcano_status" not in opts2_ids
        assert "volcano_vona" not in opts2_ids
        assert "vona_definition" in opts2_ids

        # Turn 3: Reply "tidak" to decline cleanly
        t3 = _ask(chat_client, "tidak", phone="628111888001")
        assert t3["intent"] == "FOLLOW_UP_DECLINED"

    # Turn-to-turn Sundanese continuity when replying with a bare digit ("2") in auto mode
    with patch("services.regional_language.model_chat", side_effect=_sundanese_translation), patch(
        "services.agent_router.get_vona_records", return_value=fake_vona,
    ):
        s1 = _ask(chat_client, "Kumaha aktivitas gunung ibu", phone="628111888002")
        assert s1["language"] == "su"
        s2 = _ask(chat_client, "2", phone="628111888002")
        assert s2["intent"] == "VONA"
        assert s2["language"] == "su"
        assert "VOLCANO_ENTITY" not in s2["output"] and "LAVA_FACT" not in s2["output"]


def test_followup_slash_command_option_executes_lokasi(chat_client, official_services):
    # Ground movement mitigation answer has location_optin ("/lokasi") in its follow-up menu
    with patch("services.regional_language.model_chat", return_value=None):
        t1 = _ask(chat_client, "Tanah di belakang rumah retak, bahaya?", phone="628111888003")
        assert t1["intent"] == "OFFICIAL_GUIDANCE"
        opts = t1.get("follow_up_options") or []
        lokasi_idx = next((idx for idx, opt in enumerate(opts, 1) if opt["query"] == "/lokasi"), None)
        assert lokasi_idx is not None

        t2 = _ask(chat_client, str(lokasi_idx), phone="628111888003")
        assert t2["intent"] == "CMD_LOKASI"
        assert "Share Location" in t2["output"]


def test_polite_gratitude_after_followup_menu_does_not_execute_option_one(chat_client, official_services):
    with patch("services.regional_language.model_chat", return_value=None):
        t1 = _ask(chat_client, "Bagaimana aktivitas Gunung Ibu?", phone="628111888004")
        assert t1["intent"] == "VOLCANO_STATUS"
        assert len(t1.get("follow_up_options") or []) >= 2

        t2 = _ask(chat_client, "Iya terima kasih", phone="628111888004")
        assert t2["intent"] == "GRATITUDE"
        assert "Sama-sama" in t2["output"]
        assert "VONA" not in t2["output"]


def test_commands_follow_last_detected_language_in_auto_mode(chat_client, official_services):
    with patch("services.regional_language.model_chat", side_effect=_sundanese_translation):
        first = _ask(chat_client, "Kumaha aktivitas gunung ibu")
    assert first["language"] == "su"
    with patch("services.whatsapp_processor.localize_response", return_value="Mangga taroskeun deui.") as translate:
        response = _ask(chat_client, "/reset")
    assert response["language"] == "su"
    assert response["output"] == "Mangga taroskeun deui."
    assert translate.call_args.args[1] == "su"
