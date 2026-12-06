"""Tests for the itemized real-time SSE event stream."""

from __future__ import annotations

import asyncio
import logging
from unittest.mock import AsyncMock

import aiohttp
import pytest
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.itemized.const import (
    CAPABILITY_EVENTS_STREAM,
    CONF_API_TOKEN,
    CONF_URL,
    CONF_VERIFY_SSL,
    DOMAIN,
)
from custom_components.itemized.diagnostics import async_get_config_entry_diagnostics
from custom_components.itemized.events import ItemizedEventStream
from tests.helpers import API_TOKEN, BASE_URL, load_json_fixture, register_api_mocks


def _sse_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title=BASE_URL,
        unique_id=f"{BASE_URL}-sse",
        data={
            CONF_URL: BASE_URL,
            CONF_API_TOKEN: API_TOKEN,
            CONF_VERIFY_SSL: True,
        },
    )


async def test_sse_events_debounce_burst_and_ignore_keepalives(
    hass, aioclient_mock, monkeypatch
) -> None:
    """Burst SSE events coalesce into one refresh and keepalives are ignored."""
    entry = _sse_entry()
    entry.add_to_hass(hass)

    received: list[frozenset[str]] = []
    done = asyncio.Event()

    async def _on_events(events: frozenset[str]) -> None:
        received.append(events)
        done.set()

    stream_payload = (
        b": connected\n\n"
        b": ping\n\n"
        b"event: unknown.ignored\n"
        b'data: {"type":"unknown.ignored"}\n\n'
        b"event: inventory.changed\n"
        b'data: {"type":"inventory.changed","timestamp":"2026-12-05T00:00:00Z"}\n\n'
        b'data: {"type":"shopping_list.changed","timestamp":"2026-12-05T00:00:01Z"}\n\n'
    )

    calls = 0

    async def _side_effect(method, req_url, data):
        nonlocal calls
        calls += 1
        if calls == 1:
            return AiohttpClientMockResponse(
                method,
                URL(str(req_url)),
                status=200,
                response=stream_payload,
                headers={"Content-Type": "text/event-stream"},
            )
        await asyncio.sleep(10)
        return AiohttpClientMockResponse(method, URL(str(req_url)), status=200, text="")

    aioclient_mock.get(f"{BASE_URL}/api/events", side_effect=_side_effect)

    stream = ItemizedEventStream(
        hass,
        entry,
        base_url=BASE_URL,
        api_token=API_TOKEN,
        session=async_get_clientsession(hass),
        on_events=_on_events,
        debounce_seconds=0.05,
        initial_backoff=0.01,
        max_backoff=0.04,
    )
    stream.start()
    await asyncio.wait_for(done.wait(), timeout=2.0)
    await hass.async_block_till_done()
    await stream.async_stop()

    assert len(received) == 1
    assert received[0] == frozenset({"inventory.changed", "shopping_list.changed"})
    assert stream.last_event_type == "shopping_list.changed"
    assert stream.connected is False


async def test_sse_exponential_backoff_and_reset_after_connect(
    hass, aioclient_mock, monkeypatch
) -> None:
    """Reconnect uses bounded exponential backoff and resets after a 200 connection."""
    entry = _sse_entry()
    entry.add_to_hass(hass)

    sleep_delays: list[float] = []
    real_sleep = asyncio.sleep
    attempts = 0
    third_attempt = asyncio.Event()

    async def _fake_sleep(delay: float) -> None:
        sleep_delays.append(delay)
        await real_sleep(0)

    monkeypatch.setattr("custom_components.itemized.events.asyncio.sleep", _fake_sleep)
    monkeypatch.setattr(
        "custom_components.itemized.events.random.uniform", lambda _a, _b: 1.0
    )

    async def _side_effect(method, req_url, data):
        nonlocal attempts
        attempts += 1
        if attempts <= 2:
            raise aiohttp.ClientError("temporary network failure")
        if attempts == 3:
            return AiohttpClientMockResponse(
                method,
                URL(str(req_url)),
                status=200,
                response=b": connected\n\n",
                headers={"Content-Type": "text/event-stream"},
            )
        third_attempt.set()
        raise aiohttp.ClientError("stop here")

    aioclient_mock.get(f"{BASE_URL}/api/events", side_effect=_side_effect)

    stream = ItemizedEventStream(
        hass,
        entry,
        base_url=BASE_URL,
        api_token=API_TOKEN,
        session=async_get_clientsession(hass),
        on_events=lambda _e: None,
        initial_backoff=2.0,
        max_backoff=5.0,
    )
    stream.start()
    await asyncio.wait_for(third_attempt.wait(), timeout=2.0)
    await stream.async_stop()

    # Attempt 1 fail -> 2.0s, attempt 2 fail -> 4.0s, attempt 3 200 -> resets to 2.0s!
    assert sleep_delays[:3] == [2.0, 4.0, 2.0]


@pytest.mark.parametrize("status", [401, 403])
async def test_sse_auth_failure_starts_reauth_and_stops(
    hass, aioclient_mock, caplog, status: int
) -> None:
    """HTTP 401/403 from /api/events triggers reauth, stops stream, and hides token."""
    caplog.set_level(logging.DEBUG)
    entry = _sse_entry()
    entry.add_to_hass(hass)

    aioclient_mock.get(f"{BASE_URL}/api/events", status=status)

    stream = ItemizedEventStream(
        hass,
        entry,
        base_url=BASE_URL,
        api_token=API_TOKEN,
        session=async_get_clientsession(hass),
        on_events=lambda _e: None,
        initial_backoff=0.01,
    )
    stream.start()
    await hass.async_block_till_done(wait_background_tasks=True)

    assert aioclient_mock.call_count == 1
    assert stream.connected is False
    assert API_TOKEN not in caplog.text
    reauth_flows = [
        flow
        for flow in hass.config_entries.flow.async_progress()
        if flow["handler"] == DOMAIN and flow["context"].get("source") == SOURCE_REAUTH
    ]
    assert len(reauth_flows) == 1
    await stream.async_stop()


async def test_setup_and_unload_sse_lifecycle(
    hass, aioclient_mock, monkeypatch
) -> None:
    """events.stream=True starts SSE refreshes on setup and cancels on unload."""
    entry = _sse_entry()
    integrations = load_json_fixture("integrations.json")
    integrations["capabilities"][CAPABILITY_EVENTS_STREAM] = True

    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=integrations)
    aioclient_mock.get(
        f"{BASE_URL}/api/summary", json=load_json_fixture("summary.json")
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/shopping-list",
        json=load_json_fixture("shopping_list.json"),
    )

    gate = asyncio.Event()
    sse_opened = asyncio.Event()
    sse_cancelled = asyncio.Event()

    async def _sse_side_effect(method, req_url, data):
        sse_opened.set()
        try:
            await gate.wait()
        except asyncio.CancelledError:
            sse_cancelled.set()
            raise
        return AiohttpClientMockResponse(
            method,
            URL(str(req_url)),
            status=200,
            response=(
                b'event: inventory.changed\ndata: {"type":"inventory.changed"}\n\n'
            ),
            headers={"Content-Type": "text/event-stream"},
        )

    aioclient_mock.get(f"{BASE_URL}/api/events", side_effect=_sse_side_effect)

    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.event_stream is not None

    await asyncio.wait_for(sse_opened.wait(), timeout=2.0)

    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["events"]["enabled"] is True

    # Trigger an SSE event delivery and verify both coordinators refresh.
    summary_refresh = AsyncMock()
    shopping_refresh = AsyncMock()
    monkeypatch.setattr(
        entry.runtime_data.coordinator, "async_request_refresh", summary_refresh
    )
    monkeypatch.setattr(
        entry.runtime_data.shopping_list_coordinator,
        "async_request_refresh",
        shopping_refresh,
    )

    # Emit one event through the stream handler and wait past the 0.5s debounce.
    entry.runtime_data.event_stream._schedule_refresh("shopping_list.changed")
    await asyncio.sleep(0.6)
    await hass.async_block_till_done()

    summary_refresh.assert_awaited_once()
    shopping_refresh.assert_awaited_once()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    assert sse_cancelled.is_set()


async def test_setup_without_events_stream_capability_skips_listener(
    hass, aioclient_mock
) -> None:
    """Older servers without events.stream do not start an SSE listener."""
    entry = _sse_entry()
    register_api_mocks(aioclient_mock)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.runtime_data.event_stream is None
    assert not any(
        str(call[1]).endswith("/api/events") for call in aioclient_mock.mock_calls
    )
