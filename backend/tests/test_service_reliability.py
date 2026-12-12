"""Offline regression checks for provider outages, retries and MAGMA freshness."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services import ai_config_service, llm_client, magma_auth, magma_client


def _candidate(provider="groq", model="test-model"):
    return {
        "provider": provider, "model": model, "url": "https://example.invalid/chat",
        "api_key": "test-key", "timeout": 30, "headers": {}, "extra_payload": {},
    }


def _response(content="Jawaban berdasarkan data resmi.", status=200):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
    return result


@pytest.fixture(autouse=True)
def reset_caches():
    magma_client.clear_cache()
    ai_config_service.invalidate_config_cache()
    yield
    magma_client.clear_cache()
    ai_config_service.invalidate_config_cache()


def test_llm_timeout_advances_provider_and_stops_at_shared_budget():
    elapsed = [100.0]

    def timeout(*args, **kwargs):
        elapsed[0] += sum(kwargs["timeout"])
        raise requests.ReadTimeout()

    with (
        patch.object(llm_client, "_resolve_candidates", return_value=[_candidate(), _candidate("gemini"), _candidate("openrouter")]),
        patch.object(llm_client.time, "monotonic", side_effect=lambda: elapsed[0]),
        patch.object(llm_client.requests, "post", side_effect=timeout) as post,
        patch.object(llm_client, "record_ai_usage"),
    ):
        assert llm_client.model_chat([llm_client.LLMMessage("user", "status")], timeout_seconds=15) is None
        assert post.call_count == 2
        assert elapsed[0] == 115.0
        assert [sum(call.kwargs["timeout"]) for call in post.call_args_list] == [8.0, 7.0]


def test_invalid_model_skips_retry_and_uses_next_candidate():
    with (
        patch.object(llm_client, "_resolve_candidates", return_value=[_candidate(), _candidate("gemini")]),
        patch.object(llm_client.requests, "post", side_effect=[_response(status=400), _response()]) as post,
        patch.object(llm_client, "record_ai_usage"),
        patch.object(llm_client.time, "sleep") as sleep,
    ):
        assert llm_client.model_chat([{"role": "user", "content": "status"}]) == "Jawaban berdasarkan data resmi."
        assert post.call_count == 2
        sleep.assert_not_called()


@pytest.mark.parametrize("content", ["<think>unfinished private text", "<think>private text</think>", "<THINK>unfinished"])
def test_reasoning_only_or_truncated_output_never_reaches_user(content):
    with (
        patch.object(llm_client, "_resolve_candidates", return_value=[_candidate()]),
        patch.object(llm_client.requests, "post", return_value=_response(content)),
        patch.object(llm_client, "record_ai_usage"),
    ):
        assert llm_client.model_chat([{"role": "user", "content": "status"}]) is None


def test_empty_provider_table_is_cached():
    session = MagicMock()
    session.__enter__.return_value.execute.return_value.scalars.return_value.all.return_value = []
    with patch("db.session.SessionLocal", return_value=session) as factory:
        assert ai_config_service._load_db_configs() == {}
        assert ai_config_service._load_db_configs() == {}
        factory.assert_called_once()


def test_failed_provider_configuration_read_is_temporarily_cached():
    with patch("db.session.SessionLocal", side_effect=RuntimeError("offline")) as factory:
        assert ai_config_service._load_db_configs() == {}
        assert ai_config_service._load_db_configs() == {}
        factory.assert_called_once()


def test_magma_outage_does_not_repeat_network_retries():
    session = MagicMock()
    session.get.side_effect = requests.ConnectionError("offline")
    with (
        patch.object(magma_client, "_get_session", return_value=session),
        patch.object(magma_client, "_ensure_auth_header", return_value={"Authorization": "Bearer test"}),
        patch.object(magma_client, "get_auth_header", return_value={"Authorization": "Bearer test"}),
    ):
        first = magma_client.fetch_api_simple("https://example.invalid/volcano/list")
        second = magma_client.fetch_api_simple("https://example.invalid/volcano/list")
        assert first["error"] == "ConnectionError"
        assert second == first
        session.get.assert_called_once()


def test_missing_auth_bootstrap_is_temporarily_cached():
    with (
        patch.object(magma_client, "get_auth_header", return_value={}),
        patch.object(magma_client, "has_stakeholder_credentials", return_value=True),
        patch.object(magma_client, "bootstrap_token", return_value=False) as bootstrap,
    ):
        assert magma_client._ensure_auth_header() == {}
        assert magma_client._ensure_auth_header() == {}
        bootstrap.assert_called_once()


def test_disk_catalog_does_not_restart_fifteen_minute_freshness(tmp_path):
    cache_path = tmp_path / "volcano_cache.json"
    rows = [{"ga_code": "IBU", "ga_status": 2}]
    cache_path.write_text(json.dumps({
        "timestamp": (datetime.now(timezone.utc) - timedelta(minutes=14)).isoformat(), "data": rows,
    }))
    with (
        patch.object(magma_client, "CACHE_FILE", cache_path),
        patch.object(magma_client, "has_stakeholder_credentials", return_value=True),
        patch.object(magma_client.time, "monotonic", return_value=1000.0),
        patch.object(magma_client, "fetch_api_simple", return_value={"error": "offline"}) as fetch,
    ):
        assert magma_client.get_mount_code() == rows
        fetch.assert_not_called()
        cache_path.unlink()
        with patch.object(magma_client.time, "monotonic", return_value=1070.0):
            assert magma_client.get_mount_code() == []
        fetch.assert_called_once()


def test_future_dated_disk_catalog_is_rejected(tmp_path):
    cache_path = tmp_path / "volcano_cache.json"
    cache_path.write_text(json.dumps({
        "timestamp": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        "data": [{"ga_code": "IBU", "ga_status": 2}],
    }))
    with patch.object(magma_client, "CACHE_FILE", cache_path):
        assert magma_client.load_volcano_cache() is None


def test_missing_eruption_data_is_distinct_from_verified_empty_list():
    with (
        patch.object(magma_client, "has_stakeholder_credentials", return_value=True),
        patch.object(magma_client, "_volcano_location_map", return_value={}),
        patch.object(magma_client, "call_api", return_value={"error": "offline"}),
    ):
        assert magma_client.get_today_eruption_events()["available"] is False
    with (
        patch.object(magma_client, "has_stakeholder_credentials", return_value=True),
        patch.object(magma_client, "_volcano_location_map", return_value={}),
        patch.object(magma_client, "call_api", return_value={"data": []}),
    ):
        assert magma_client.get_today_eruption_events()["available"] is True


def test_magma_login_cooldown_survives_database_failure():
    with (
        patch.object(magma_auth, "_auth_config", return_value=("offline-app", "test-secret", "https://example.invalid")),
        patch.object(magma_auth, "_credential_expiry", return_value=None),
        patch.object(magma_auth, "_LAST_LOGIN_ATTEMPT", {}),
        patch.object(magma_auth, "_load_row", side_effect=RuntimeError("offline")),
        patch.object(magma_auth, "_save_row"),
        patch.object(magma_auth.requests, "post", side_effect=requests.ConnectionError()) as post,
    ):
        assert magma_auth.auto_login() is False
        assert magma_auth.auto_login() is False
        post.assert_called_once()


def test_expiry_timezone_is_normalized_to_utc():
    assert magma_auth._parse_expiry("2026-12-14T07:00:00+07:00") == datetime(2026, 12, 14)
    assert magma_auth._parse_expiry("2026-12-14T00:00:00Z") == datetime(2026, 12, 14)


def test_magma_transient_timeout_retries_once_and_recovers():
    ok_resp = requests.Response()
    ok_resp.status_code = 200
    ok_resp._content = json.dumps({"data": [{"code_ga": "RUA", "local_datetime": "2024-05-01 17:43:00"}]}).encode()

    session = MagicMock()
    session.get.side_effect = [requests.ReadTimeout("slow magma"), ok_resp]
    with (
        patch.object(magma_client, "_get_session", return_value=session),
        patch.object(magma_client, "has_stakeholder_credentials", return_value=True),
        patch.object(magma_client, "_ensure_auth_header", return_value={"Authorization": "Bearer test"}),
        patch.object(magma_client, "get_auth_header", return_value={"Authorization": "Bearer test"}),
        patch.object(magma_client, "_volcano_location_map", return_value={"RUA": "Sitaro, Sulawesi Utara"}),
        patch.object(magma_client.time, "sleep") as sleep,
    ):
        rows = magma_client.get_volcano_eruptions_by_code("RUA", volcano_name="Ruang")
        assert len(rows) == 1
        assert rows[0]["local_datetime"] == "2024-05-01 17:43:00"
        assert session.get.call_count == 2
        sleep.assert_called_once()
