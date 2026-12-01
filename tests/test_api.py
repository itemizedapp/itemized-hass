"""Tests for the itemized API client and response models."""

from __future__ import annotations

import aiohttp
import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.itemized.api import (
    ItemizedApiError,
    ItemizedAuthError,
    ItemizedClient,
    ItemizedCompatibilityError,
    ItemizedConnectionError,
    normalize_base_url,
)
from custom_components.itemized.const import REQUIRED_CAPABILITIES
from tests.helpers import API_TOKEN, BASE_URL, load_json_fixture


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (BASE_URL, BASE_URL),
        (f"  {BASE_URL}///  ", BASE_URL),
        ("http://localhost:8080/prefix/", "http://localhost:8080/prefix"),
        ("HTTP://itemized.example.com/", "HTTP://itemized.example.com"),
    ],
)
def test_normalize_base_url(raw: str, expected: str) -> None:
    """Valid URLs are trimmed and trailing slashes removed."""
    assert normalize_base_url(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "itemized.example.com",
        "ftp://itemized.example.com",
        "http://",
        "https:///path",
        "/relative/path",
    ],
)
def test_normalize_base_url_rejects_invalid(raw: str) -> None:
    """Invalid URLs are rejected before any request."""
    with pytest.raises(ValueError):
        normalize_base_url(raw)


async def test_integrations_uses_shared_session_and_bearer_token(
    hass, aioclient_mock
) -> None:
    """Integration discovery authenticates with the configured token."""
    payload = load_json_fixture("integrations.json")
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=payload)

    session = async_get_clientsession(hass)
    client = ItemizedClient(BASE_URL, API_TOKEN, session)
    info = await client.async_get_integrations()

    assert info.api_version == "1"
    assert info.app_version == "2.4.1"
    assert info.capabilities["summary.read"] is True
    assert client.base_url == BASE_URL
    assert aioclient_mock.call_count == 1
    method, url, _data, headers = aioclient_mock.mock_calls[0]
    assert method.lower() == "get"
    assert str(url) == f"{BASE_URL}/api/integrations"
    assert headers["Authorization"] == f"Bearer {API_TOKEN}"


@pytest.mark.parametrize("status", [401, 403])
async def test_auth_errors(hass, aioclient_mock, status: int) -> None:
    """401 and 403 responses become ItemizedAuthError."""
    aioclient_mock.get(f"{BASE_URL}/api/integrations", status=status)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedAuthError):
        await client.async_get_integrations()


@pytest.mark.parametrize("exc", [aiohttp.ClientError("boom"), TimeoutError()])
async def test_connection_errors(hass, aioclient_mock, exc: Exception) -> None:
    """Network failures and timeouts become ItemizedConnectionError."""
    aioclient_mock.get(f"{BASE_URL}/api/integrations", exc=exc)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedConnectionError):
        await client.async_get_integrations()


async def test_other_http_error(hass, aioclient_mock) -> None:
    """Other non-2xx responses become ItemizedApiError."""
    aioclient_mock.get(f"{BASE_URL}/api/integrations", status=500)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_get_integrations()


async def test_invalid_json(hass, aioclient_mock) -> None:
    """Invalid JSON becomes ItemizedApiError."""
    aioclient_mock.get(
        f"{BASE_URL}/api/integrations",
        text="not-json",
        headers={"Content-Type": "application/json"},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_get_integrations()


async def test_unsupported_api_version(hass, aioclient_mock) -> None:
    """An unsupported API version is a compatibility error."""
    payload = load_json_fixture("integrations.json")
    payload["api_version"] = "2"
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedCompatibilityError):
        await client.async_get_integrations()


@pytest.mark.parametrize("capability", REQUIRED_CAPABILITIES)
async def test_missing_required_capability(
    hass, aioclient_mock, capability: str
) -> None:
    """Every required capability is enforced."""
    payload = load_json_fixture("integrations.json")
    payload["capabilities"][capability] = False
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedCompatibilityError):
        await client.async_get_integrations()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"api_version": "1", "app_version": "2.0"},
        {"api_version": "1", "app_version": "2.0", "capabilities": []},
        {
            "api_version": "1",
            "app_version": "2.0",
            "capabilities": {"summary.read": "yes"},
        },
        {
            "api_version": 1,
            "app_version": "2.0",
            "capabilities": {"summary.read": True},
        },
        {
            "api_version": "1",
            "app_version": None,
            "capabilities": {"summary.read": True},
        },
    ],
)
async def test_malformed_integration_metadata(hass, aioclient_mock, payload) -> None:
    """Malformed integration metadata is a compatibility error."""
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedCompatibilityError):
        await client.async_get_integrations()


async def test_summary_parsing(hass, aioclient_mock) -> None:
    """Summary counts and products are parsed into immutable projections."""
    payload = load_json_fixture("summary.json")
    payload["counts"]["unknown_count"] = 99
    payload["due_soon_products"][0]["unrelated"] = "ignored"
    aioclient_mock.get(f"{BASE_URL}/api/summary", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    data = await client.async_get_summary()

    assert data.due_soon_count == 1
    assert data.overdue_count == 2
    assert data.shopping_list_count == 2
    assert data.in_stock_items_count == 12
    assert [product.as_dict() for product in data.due_soon] == [
        {
            "id": 10,
            "name": "Milk",
            "next_due_on_date": "2026-12-02",
            "next_item_id": 1001,
        }
    ]
    assert len(data.overdue) == 2
    assert len(data.shopping_list) == 2
    assert str(aioclient_mock.mock_calls[0][1]) == f"{BASE_URL}/api/summary"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"counts": []},
        {
            "counts": {
                "due_soon": -1,
                "overdue": 0,
                "shopping_list": 0,
                "in_stock_items": 0,
            },
            "due_soon_products": [],
            "overdue_products": [],
            "shopping_list_products": [],
        },
        {
            "counts": {
                "due_soon": 0,
                "overdue": 0,
                "shopping_list": 0,
                "in_stock_items": 0,
            },
            "due_soon_products": "nope",
            "overdue_products": [],
            "shopping_list_products": [],
        },
        {
            "counts": {
                "due_soon": 0,
                "overdue": 0,
                "shopping_list": 0,
                "in_stock_items": 0,
            },
            "due_soon_products": [{"id": "10", "name": "Milk"}],
            "overdue_products": [],
            "shopping_list_products": [],
        },
    ],
)
async def test_malformed_summary(hass, aioclient_mock, payload) -> None:
    """Malformed summary payloads become ItemizedApiError."""
    aioclient_mock.get(f"{BASE_URL}/api/summary", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_get_summary()


async def test_categories_parsing(hass, aioclient_mock) -> None:
    """Categories use the categories envelope and hierarchy fallback."""
    aioclient_mock.get(
        f"{BASE_URL}/api/categories", json=load_json_fixture("categories.json")
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    categories = await client.async_get_categories()

    assert [(item.id, item.name) for item in categories] == [
        (2, "Dairy"),
        (1, "Food"),
        (3, "Household"),
    ]
    assert categories[0].parent_id == 1
    assert categories[0].hierarchy_name == "Food > Dairy"
    assert categories[2].hierarchy_name == "Household"


async def test_locations_parsing(hass, aioclient_mock) -> None:
    """Locations use the locations envelope and hierarchy fallback."""
    aioclient_mock.get(
        f"{BASE_URL}/api/locations", json=load_json_fixture("locations.json")
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    locations = await client.async_get_locations()

    assert [(item.id, item.name) for item in locations] == [
        (2, "Freezer"),
        (1, "Kitchen"),
        (3, "Garage"),
    ]
    assert locations[0].is_freezer is True
    assert locations[0].hierarchy_name == "Kitchen > Freezer"
    assert locations[2].hierarchy_name == "Garage"


@pytest.mark.parametrize("method", ["async_get_categories", "async_get_locations"])
@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"categories": {}, "locations": {}},
        {"categories": [{"name": "No id"}], "locations": [{"name": "No id"}]},
        {"categories": [{"id": 1}], "locations": [{"id": 1}]},
    ],
)
async def test_malformed_categories_and_locations(
    hass, aioclient_mock, method: str, payload
) -> None:
    """Malformed category and location payloads become ItemizedApiError."""
    path = "/api/categories" if "categories" in method else "/api/locations"
    aioclient_mock.get(f"{BASE_URL}{path}", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await getattr(client, method)()
