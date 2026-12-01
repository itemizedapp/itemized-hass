"""Tests for itemized reauthentication."""

from __future__ import annotations

import logging

from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.itemized.const import CONF_API_TOKEN, DOMAIN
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


async def test_coordinator_revocation_starts_reauth(
    hass, aioclient_mock, setup_entry
) -> None:
    """A rejected token during polling starts reauthentication."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE_URL}/api/summary", status=401)

    await setup_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    flow = _reauth_flow(hass)

    assert flow["step_id"] == "reauth_confirm"
    assert setup_entry.state.name == "LOADED"


async def test_valid_replacement_token(hass, aioclient_mock, setup_entry) -> None:
    """A valid replacement updates the token and reloads in place."""
    registry = er.async_get(hass)
    before = {
        entity.unique_id: entity.entity_id
        for entity in er.async_entries_for_config_entry(registry, setup_entry.entry_id)
    }

    flow = await _start_reauth(hass, setup_entry)
    aioclient_mock.clear_requests()
    register_api_mocks(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_API_TOKEN: NEW_TOKEN}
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


async def test_invalid_replacement_token(hass, aioclient_mock, setup_entry) -> None:
    """A rejected replacement token redisplays the form."""
    flow = await _start_reauth(hass, setup_entry)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE_URL}/api/integrations", status=401)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_API_TOKEN: NEW_TOKEN}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    assert setup_entry.data[CONF_API_TOKEN] == API_TOKEN


async def test_reauth_connection_error(hass, aioclient_mock, setup_entry) -> None:
    """A connection failure during reauth is reported."""
    flow = await _start_reauth(hass, setup_entry)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE_URL}/api/integrations", exc=TimeoutError())

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_API_TOKEN: NEW_TOKEN}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_reauth_incompatible_server(hass, aioclient_mock, setup_entry) -> None:
    """An incompatible server during reauth is reported."""
    flow = await _start_reauth(hass, setup_entry)
    aioclient_mock.clear_requests()
    payload = load_json_fixture("integrations.json")
    payload["api_version"] = "2"
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=payload)

    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_API_TOKEN: NEW_TOKEN}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "incompatible_version"}


async def test_reauth_does_not_log_token(
    hass, aioclient_mock, setup_entry, caplog
) -> None:
    """Rejected tokens are never written to the logs."""
    caplog.set_level(logging.DEBUG)
    flow = await _start_reauth(hass, setup_entry)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE_URL}/api/integrations", status=401)

    await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_API_TOKEN: NEW_TOKEN}
    )

    assert NEW_TOKEN not in caplog.text
    assert API_TOKEN not in caplog.text
