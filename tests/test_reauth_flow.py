"""Tests for itemized reauthentication."""

from __future__ import annotations

import logging

from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.itemized.const import (
    CONF_ADDON_SLUG,
    CONF_API_TOKEN,
    CONF_URL,
    CONF_VERIFY_SSL,
    DOMAIN,
)
from tests.helpers import API_TOKEN, BASE_URL, load_json_fixture, register_api_mocks

NEW_TOKEN = "itm_replacement_token_456"


def _reauth_flow(hass) -> dict:
    for flow in hass.config_entries.flow.async_progress():
        if flow["handler"] == DOMAIN and flow["context"].get("source") == SOURCE_REAUTH:
            return flow
    raise AssertionError("No reauth flow started")


async def _start_reauth(hass, entry) -> dict:
    entry.async_start_reauth(hass)
    await hass.async_block_till_done()
    return _reauth_flow(hass)


async def _open_manual_reauth(hass, entry) -> dict:
    flow = await _start_reauth(hass, entry)
    assert flow["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"next_step_id": "reauth_manual"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_manual"
    return result


async def test_coordinator_revocation_starts_reauth(
    hass, aioclient_mock, setup_entry
) -> None:
    """A rejected token during polling starts reauth without extra HTTP calls."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE_URL}/api/summary", status=401)

    await setup_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    flow = _reauth_flow(hass)

    assert flow["step_id"] == "reauth_confirm"
    assert setup_entry.state.name == "LOADED"
    assert len(aioclient_mock.mock_calls) == 1


async def test_valid_replacement_token_manual(
    hass, aioclient_mock, setup_entry
) -> None:
    """A valid replacement token updates the entry and reloads in place."""
    registry = er.async_get(hass)
    before = {
        entity.unique_id: entity.entity_id
        for entity in er.async_entries_for_config_entry(registry, setup_entry.entry_id)
    }

    result = await _open_manual_reauth(hass, setup_entry)
    aioclient_mock.clear_requests()
    register_api_mocks(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: NEW_TOKEN}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert setup_entry.data[CONF_API_TOKEN] == NEW_TOKEN
    assert setup_entry.unique_id == BASE_URL
    assert setup_entry.state.name == "LOADED"

    after = {
        entity.unique_id: entity.entity_id
        for entity in er.async_entries_for_config_entry(registry, setup_entry.entry_id)
    }
    assert after == before


async def test_reauth_browser_pairing_for_local_app_uses_app_panel_links(
    hass, aioclient_mock
) -> None:
    """Reauth for a local-App entry links /app/<addon_slug>/pair/<code> and reloads."""
    app_url = "http://727c692a-itemized:8080"
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Itemized",
        unique_id=app_url,
        data={
            CONF_URL: app_url,
            CONF_API_TOKEN: API_TOKEN,
            CONF_VERIFY_SSL: False,
            CONF_ADDON_SLUG: "727c692a_itemized",
        },
    )
    register_api_mocks(aioclient_mock, base_url=app_url)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    flow = await _start_reauth(hass, entry)
    assert flow["step_id"] == "reauth_confirm"

    aioclient_mock.clear_requests()
    aioclient_mock.post(
        f"{app_url}/api/auth/pairing",
        status=201,
        json={
            "user_code": "REAU-2345",
            "poll_secret": "reauth-secret",
            "verification_path": "/pair/REAU-2345",
            "expires_in": 300,
            "interval": 0,
        },
    )
    aioclient_mock.post(
        f"{app_url}/api/auth/pairing/poll",
        json={"status": "approved", "token": NEW_TOKEN},
    )
    register_api_mocks(aioclient_mock, base_url=app_url)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"next_step_id": "reauth_pair"}
    )
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    assert result["description_placeholders"]["url"] == (
        "/app/727c692a_itemized/pair/REAU-2345"
    )
    assert result["description_placeholders"]["approve_link"] == (
        '<a href="/app/727c692a_itemized/pair/REAU-2345" target="_blank">'
        "Approve in Itemized</a>"
    )

    await hass.async_block_till_done(wait_background_tasks=True)
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_API_TOKEN] == NEW_TOKEN
    assert entry.data[CONF_ADDON_SLUG] == "727c692a_itemized"


async def test_reauth_pair_falls_back_to_manual_on_older_server(
    hass, aioclient_mock, setup_entry
) -> None:
    """When pairing returns 404 during reauth, it falls back to reauth_manual."""
    flow = await _start_reauth(hass, setup_entry)
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{BASE_URL}/api/auth/pairing", status=404)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"next_step_id": "reauth_pair"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_manual"
    assert result["description_placeholders"]["url"] == BASE_URL


async def test_invalid_replacement_token(hass, aioclient_mock, setup_entry) -> None:
    """A rejected replacement token redisplays the form."""
    result = await _open_manual_reauth(hass, setup_entry)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE_URL}/api/integrations", status=401)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: NEW_TOKEN}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    assert setup_entry.data[CONF_API_TOKEN] == API_TOKEN


async def test_reauth_connection_error(hass, aioclient_mock, setup_entry) -> None:
    """A connection failure during reauth is reported."""
    result = await _open_manual_reauth(hass, setup_entry)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE_URL}/api/integrations", exc=TimeoutError())

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: NEW_TOKEN}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_reauth_incompatible_server(hass, aioclient_mock, setup_entry) -> None:
    """An incompatible server during reauth is reported."""
    result = await _open_manual_reauth(hass, setup_entry)
    aioclient_mock.clear_requests()
    payload = load_json_fixture("integrations.json")
    payload["api_version"] = "2"
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=payload)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: NEW_TOKEN}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "incompatible_version"}


async def test_reauth_does_not_log_token(
    hass, aioclient_mock, setup_entry, caplog
) -> None:
    """Rejected tokens are never written to the logs."""
    caplog.set_level(logging.DEBUG)
    result = await _open_manual_reauth(hass, setup_entry)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE_URL}/api/integrations", status=401)

    await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: NEW_TOKEN}
    )

    assert NEW_TOKEN not in caplog.text
    assert API_TOKEN not in caplog.text
