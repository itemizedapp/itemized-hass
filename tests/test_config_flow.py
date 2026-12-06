"""Tests for the itemized user and reconfigure config flows."""

from __future__ import annotations

import aiohttp
import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.itemized.const import (
    CONF_ADDON_SLUG,
    CONF_API_TOKEN,
    CONF_URL,
    CONF_VERIFY_SSL,
    DOMAIN,
)
from custom_components.itemized.hassio import LocalItemizedApp
from tests.helpers import (
    API_TOKEN,
    BASE_URL,
    load_json_fixture,
    register_api_mocks,
)

LOCAL_APP = LocalItemizedApp(
    slug="727c692a_itemized",
    name="Itemized",
    url="http://727c692a-itemized:8080",
    state="started",
    hostname="727c692a-itemized",
    ingress_port=8080,
)

STOPPED_APP = LocalItemizedApp(
    slug="727c692a_itemized",
    name="Itemized",
    url="http://727c692a-itemized:8080",
    state="stopped",
    hostname="727c692a-itemized",
    ingress_port=8080,
)


def _mock_local_app(monkeypatch, app: LocalItemizedApp | None) -> None:
    async def _detect(_hass):
        return app

    monkeypatch.setattr(
        "custom_components.itemized.config_flow.async_detect_local_app",
        _detect,
    )


def _mock_post_sequence(
    aioclient_mock, url: str, responses: list[tuple[int, dict]]
) -> None:
    queue = list(responses)

    async def _side_effect(method, req_url, data):
        status, payload = queue.pop(0) if len(queue) > 1 else queue[0]
        return AiohttpClientMockResponse(
            method, URL(str(req_url)), status=status, json=payload
        )

    aioclient_mock.post(url, side_effect=_side_effect)


async def _start_flow(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def _submit_manual_url(hass, flow_id, **overrides):
    data = {
        CONF_URL: BASE_URL,
        CONF_VERIFY_SSL: True,
    }
    data.update(overrides)
    return await hass.config_entries.flow.async_configure(flow_id, data)


async def _reach_manual_token(hass, aioclient_mock, **url_overrides):
    aioclient_mock.post(f"{BASE_URL}/api/auth/pairing", status=404)
    result = await _start_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual"
    result = await _submit_manual_url(hass, result["flow_id"], **url_overrides)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual_token"
    return result


async def test_user_flow_without_local_app_uses_manual_pairing_fallback(
    hass, aioclient_mock, monkeypatch
) -> None:
    """Older servers returning 404 on pairing fall back to manual token entry."""
    _mock_local_app(monkeypatch, None)
    register_api_mocks(aioclient_mock)

    result = await _reach_manual_token(
        hass, aioclient_mock, **{CONF_URL: f"  {BASE_URL}/// "}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: API_TOKEN}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == BASE_URL
    assert result["data"] == {
        CONF_URL: BASE_URL,
        CONF_API_TOKEN: API_TOKEN,
        CONF_VERIFY_SSL: True,
    }
    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].unique_id == BASE_URL


@pytest.mark.parametrize("status", [404, 403])
async def test_manual_fallback_on_404_or_403_pairing_response(
    hass, aioclient_mock, monkeypatch, status: int
) -> None:
    """404 and 403 from POST /api/auth/pairing fall back to manual_token cleanly."""
    _mock_local_app(monkeypatch, None)
    aioclient_mock.post(f"{BASE_URL}/api/auth/pairing", status=status)
    register_api_mocks(aioclient_mock)

    result = await _start_flow(hass)
    result = await _submit_manual_url(hass, result["flow_id"])
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual_token"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: API_TOKEN}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_local_app_detected_and_paired_via_browser(
    hass, aioclient_mock, monkeypatch
) -> None:
    """Running local App offers menu, links /app/<slug>/pair/<code>, and saves slug."""
    _mock_local_app(monkeypatch, LOCAL_APP)
    app_url = LOCAL_APP.url
    aioclient_mock.post(
        f"{app_url}/api/auth/pairing",
        status=201,
        json={
            "user_code": "ABCD-2345",
            "poll_secret": "poll-secret-1",
            "verification_path": "/pair/ABCD-2345",
            "expires_in": 300,
            "interval": 0,
        },
    )
    _mock_post_sequence(
        aioclient_mock,
        f"{app_url}/api/auth/pairing/poll",
        [
            (200, {"status": "pending"}),
            (
                200,
                {
                    "status": "approved",
                    "token": "itm_paired_local",
                    "token_name": "Home Assistant",
                },
            ),
        ],
    )
    register_api_mocks(aioclient_mock, base_url=app_url)

    result = await _start_flow(hass)
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "user"
    assert result["menu_options"] == ["local_app", "manual"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "local_app"}
    )
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    assert result["step_id"] == "pair"
    assert result["progress_action"] == "wait_for_pairing"
    assert result["description_placeholders"] == {
        "code": "ABCD-2345",
        "url": "/app/727c692a_itemized/pair/ABCD-2345",
        "pair_url": "/app/727c692a_itemized/pair",
        "approve_link": (
            '<a href="/app/727c692a_itemized/pair/ABCD-2345" target="_blank">'
            "Approve in Itemized</a>"
        ),
        "pair_link": ('<a href="/app/727c692a_itemized/pair" target="_blank">Pair</a>'),
    }

    await hass.async_block_till_done(wait_background_tasks=True)
    result = await hass.config_entries.flow.async_configure(result["flow_id"])

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Itemized"
    assert result["data"] == {
        CONF_URL: app_url,
        CONF_API_TOKEN: "itm_paired_local",
        CONF_VERIFY_SSL: False,
        CONF_ADDON_SLUG: "727c692a_itemized",
    }
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.unique_id == app_url


async def test_local_app_stopped_aborts_without_http_requests(
    hass, aioclient_mock, monkeypatch
) -> None:
    """Selecting a stopped local App aborts cleanly without network calls."""
    _mock_local_app(monkeypatch, STOPPED_APP)

    result = await _start_flow(hass)
    assert result["type"] is FlowResultType.MENU

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "local_app"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "addon_not_running"
    assert aioclient_mock.call_count == 0


async def test_manual_server_browser_pairing_success(
    hass, aioclient_mock, monkeypatch
) -> None:
    """External server pairing links <base_url>/pair/<code> and creates entry."""
    _mock_local_app(monkeypatch, None)
    aioclient_mock.post(
        f"{BASE_URL}/api/auth/pairing",
        status=201,
        json={
            "user_code": "WXYZ-6789",
            "poll_secret": "poll-secret-2",
            "verification_path": "/pair/WXYZ-6789",
            "expires_in": 300,
            "interval": 0,
        },
    )
    aioclient_mock.post(
        f"{BASE_URL}/api/auth/pairing/poll",
        json={
            "status": "approved",
            "token": "itm_paired_ext",
            "token_name": "Home Assistant",
        },
    )
    register_api_mocks(aioclient_mock)

    result = await _start_flow(hass)
    result = await _submit_manual_url(hass, result["flow_id"])
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    assert result["description_placeholders"]["url"] == f"{BASE_URL}/pair/WXYZ-6789"

    await hass.async_block_till_done(wait_background_tasks=True)
    result = await hass.config_entries.flow.async_configure(result["flow_id"])

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        CONF_URL: BASE_URL,
        CONF_API_TOKEN: "itm_paired_ext",
        CONF_VERIFY_SSL: True,
    }
    assert CONF_ADDON_SLUG not in result["data"]


@pytest.mark.parametrize("poll_status", ["denied", "expired"])
async def test_pairing_denied_or_expired_offers_retry_or_manual_token(
    hass, aioclient_mock, monkeypatch, poll_status: str
) -> None:
    """Denied or expired pairing offers retry and manual token in pair_failed menu."""
    _mock_local_app(monkeypatch, None)
    aioclient_mock.post(
        f"{BASE_URL}/api/auth/pairing",
        status=201,
        json={
            "user_code": "WXYZ-6789",
            "poll_secret": "poll-secret-2",
            "verification_path": "/pair/WXYZ-6789",
            "expires_in": 300,
            "interval": 0,
        },
    )
    aioclient_mock.post(
        f"{BASE_URL}/api/auth/pairing/poll",
        json={"status": poll_status},
    )
    register_api_mocks(aioclient_mock)

    result = await _start_flow(hass)
    result = await _submit_manual_url(hass, result["flow_id"])
    assert result["type"] is FlowResultType.SHOW_PROGRESS

    await hass.async_block_till_done(wait_background_tasks=True)
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "pair_failed"
    assert result["menu_options"] == ["pair_retry", "manual_token"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "manual_token"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual_token"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: API_TOKEN}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_pairing_retry_starts_new_session(
    hass, aioclient_mock, monkeypatch
) -> None:
    """Choosing pair_retry from pair_failed restarts browser pairing."""
    _mock_local_app(monkeypatch, None)
    _mock_post_sequence(
        aioclient_mock,
        f"{BASE_URL}/api/auth/pairing",
        [
            (
                201,
                {
                    "user_code": "AAAA-2222",
                    "poll_secret": "poll-1",
                    "verification_path": "/pair/AAAA-2222",
                    "expires_in": 300,
                    "interval": 0,
                },
            ),
            (
                201,
                {
                    "user_code": "BBBB-3333",
                    "poll_secret": "poll-2",
                    "verification_path": "/pair/BBBB-3333",
                    "expires_in": 300,
                    "interval": 0,
                },
            ),
        ],
    )
    _mock_post_sequence(
        aioclient_mock,
        f"{BASE_URL}/api/auth/pairing/poll",
        [
            (200, {"status": "denied"}),
            (200, {"status": "approved", "token": "itm_retry_ok"}),
        ],
    )
    register_api_mocks(aioclient_mock)

    result = await _start_flow(hass)
    result = await _submit_manual_url(hass, result["flow_id"])
    await hass.async_block_till_done(wait_background_tasks=True)
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["step_id"] == "pair_failed"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "pair_retry"}
    )
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    assert result["description_placeholders"]["code"] == "BBBB-3333"

    await hass.async_block_till_done(wait_background_tasks=True)
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_API_TOKEN] == "itm_retry_ok"


async def test_user_flow_ssl_can_be_disabled(hass, aioclient_mock, monkeypatch) -> None:
    """SSL verification is configurable and stored."""
    _mock_local_app(monkeypatch, None)
    register_api_mocks(aioclient_mock)

    result = await _reach_manual_token(hass, aioclient_mock, **{CONF_VERIFY_SSL: False})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: API_TOKEN}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_VERIFY_SSL] is False


@pytest.mark.parametrize("url", ["", "itemized.example.com", "ftp://host"])
async def test_user_flow_invalid_url(
    hass, aioclient_mock, monkeypatch, url: str
) -> None:
    """Invalid URLs are rejected without making a request."""
    _mock_local_app(monkeypatch, None)
    result = await _start_flow(hass)
    result = await _submit_manual_url(hass, result["flow_id"], **{CONF_URL: url})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual"
    assert result["errors"] == {"base": "invalid_url"}
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize(
    "url",
    [
        "https://ha.example.com/api/hassio_ingress/abc123",
        "https://ha.example.com/app/727c692a_itemized",
    ],
)
async def test_user_flow_rejects_ingress_and_app_panel_urls(
    hass, aioclient_mock, monkeypatch, url: str
) -> None:
    """Ingress and app-panel URLs are rejected before any network request."""
    _mock_local_app(monkeypatch, None)
    result = await _start_flow(hass)
    result = await _submit_manual_url(hass, result["flow_id"], **{CONF_URL: url})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual"
    assert result["errors"] == {"base": "ingress_url_not_supported"}
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize("status", [401, 403])
async def test_user_flow_invalid_auth(
    hass, aioclient_mock, monkeypatch, status: int
) -> None:
    """Rejected manual credentials report invalid_auth."""
    _mock_local_app(monkeypatch, None)
    aioclient_mock.get(f"{BASE_URL}/api/integrations", status=status)

    result = await _reach_manual_token(hass, aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: API_TOKEN}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual_token"
    assert result["errors"] == {"base": "invalid_auth"}


@pytest.mark.parametrize("exc", [aiohttp.ClientError("boom"), TimeoutError()])
async def test_user_flow_cannot_connect(
    hass, aioclient_mock, monkeypatch, exc: Exception
) -> None:
    """Connection failures during manual setup report cannot_connect."""
    _mock_local_app(monkeypatch, None)
    aioclient_mock.post(f"{BASE_URL}/api/auth/pairing", exc=exc)

    result = await _start_flow(hass)
    result = await _submit_manual_url(hass, result["flow_id"])

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual"
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_incompatible_version(
    hass, aioclient_mock, monkeypatch
) -> None:
    """Unsupported API versions report incompatible_version."""
    _mock_local_app(monkeypatch, None)
    payload = load_json_fixture("integrations.json")
    payload["api_version"] = "2"
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=payload)

    result = await _reach_manual_token(hass, aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: API_TOKEN}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "incompatible_version"}


async def test_user_flow_missing_capability(hass, aioclient_mock, monkeypatch) -> None:
    """Missing capabilities report incompatible_version."""
    _mock_local_app(monkeypatch, None)
    payload = load_json_fixture("integrations.json")
    payload["capabilities"]["summary.next_item_id"] = False
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=payload)

    result = await _reach_manual_token(hass, aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: API_TOKEN}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "incompatible_version"}


async def test_user_flow_api_error(hass, aioclient_mock, monkeypatch) -> None:
    """Other API failures report api_error."""
    _mock_local_app(monkeypatch, None)
    aioclient_mock.get(f"{BASE_URL}/api/integrations", status=500)

    result = await _reach_manual_token(hass, aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: API_TOKEN}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "api_error"}


async def test_user_flow_duplicate_normalized_url(
    hass, aioclient_mock, monkeypatch
) -> None:
    """A URL that normalizes to an existing entry aborts setup."""
    _mock_local_app(monkeypatch, None)
    MockConfigEntry(
        domain=DOMAIN,
        title=BASE_URL,
        unique_id=BASE_URL,
        data={
            CONF_URL: BASE_URL,
            CONF_API_TOKEN: API_TOKEN,
            CONF_VERIFY_SSL: True,
        },
    ).add_to_hass(hass)

    result = await _start_flow(hass)
    result = await _submit_manual_url(
        hass, result["flow_id"], **{CONF_URL: f"{BASE_URL}///"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert aioclient_mock.call_count == 0


async def test_reconfigure_migrate_manual_entry_to_local_app(
    hass, aioclient_mock, monkeypatch, setup_entry
) -> None:
    """Reconfigure migrates a manual entry to the local App preserving entry_id."""
    _mock_local_app(monkeypatch, LOCAL_APP)
    aioclient_mock.clear_requests()
    register_api_mocks(aioclient_mock, base_url=LOCAL_APP.url)

    result = await setup_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "reconfigure"
    assert result["menu_options"] == ["reconfigure_local_app", "reconfigure_manual"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "reconfigure_local_app"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert setup_entry.data == {
        CONF_URL: LOCAL_APP.url,
        CONF_API_TOKEN: API_TOKEN,
        CONF_VERIFY_SSL: False,
        CONF_ADDON_SLUG: LOCAL_APP.slug,
    }
    assert setup_entry.unique_id == LOCAL_APP.url
    assert setup_entry.title == "Itemized"


async def test_reconfigure_migrate_local_app_to_manual_url(
    hass, aioclient_mock, monkeypatch
) -> None:
    """Reconfigure can switch a local App entry to a manual URL and clear addon_slug."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Itemized",
        unique_id=LOCAL_APP.url,
        data={
            CONF_URL: LOCAL_APP.url,
            CONF_API_TOKEN: API_TOKEN,
            CONF_VERIFY_SSL: False,
            CONF_ADDON_SLUG: LOCAL_APP.slug,
        },
    )
    register_api_mocks(aioclient_mock, base_url=LOCAL_APP.url)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    _mock_local_app(monkeypatch, None)
    new_url = "https://new-itemized.example.com"
    aioclient_mock.clear_requests()
    register_api_mocks(aioclient_mock, base_url=new_url)

    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure_manual"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_URL: f"{new_url}/", CONF_VERIFY_SSL: True},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {
        CONF_URL: new_url,
        CONF_API_TOKEN: API_TOKEN,
        CONF_VERIFY_SSL: True,
    }
    assert CONF_ADDON_SLUG not in entry.data
    assert entry.unique_id == new_url


async def test_reconfigure_rejects_ingress_url_and_token_prompt_on_401(
    hass, aioclient_mock, monkeypatch, setup_entry
) -> None:
    """Reconfigure rejects Ingress URLs and prompts for a new token on 401."""
    _mock_local_app(monkeypatch, None)

    result = await setup_entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure_manual"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_URL: "https://ha.example.com/app/727c692a_itemized",
            CONF_VERIFY_SSL: True,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "ingress_url_not_supported"}

    new_url = "https://moved.example.com"
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{new_url}/api/integrations", status=401)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_URL: new_url, CONF_VERIFY_SSL: True},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure_token"
    assert result["errors"] == {"base": "invalid_auth"}

    aioclient_mock.clear_requests()
    register_api_mocks(aioclient_mock, base_url=new_url)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_API_TOKEN: "itm_new_server_token"},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert setup_entry.data[CONF_URL] == new_url
    assert setup_entry.data[CONF_API_TOKEN] == "itm_new_server_token"
