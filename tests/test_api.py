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
    ItemizedValidationError,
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


async def test_items_default_query_and_parsing(hass, aioclient_mock) -> None:
    """Items default to in-stock and expose the consumed fields."""
    aioclient_mock.get(
        f"{BASE_URL}/api/items?status=in_stock",
        json=load_json_fixture("items.json"),
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    items = await client.async_get_items()

    assert [(item.id, item.product_id, item.product_name) for item in items] == [
        (1001, 10, "Milk"),
        (1002, 11, "Yogurt"),
        (1003, 15, "Rice"),
    ]
    assert items[0].location_name == "Kitchen > Fridge"
    assert items[0].status == "in_stock"
    assert items[0].due_on_date == "2026-12-02"
    assert items[1].location_name is None
    assert items[2].due_on_date is None
    assert str(aioclient_mock.mock_calls[0][1]) == (
        f"{BASE_URL}/api/items?status=in_stock"
    )


async def test_items_filtered_query(hass, aioclient_mock) -> None:
    """Date bounds are sent as inclusive query parameters."""
    url = (
        f"{BASE_URL}/api/items?status=in_stock"
        "&due_after=2026-11-01&due_before=2026-12-01"
    )
    aioclient_mock.get(url, json={"items": []})
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    items = await client.async_get_items(
        due_after="2026-11-01", due_before="2026-12-01"
    )

    assert items == ()
    assert str(aioclient_mock.mock_calls[0][1]) == url


async def test_items_custom_status(hass, aioclient_mock) -> None:
    """The status filter is configurable."""
    aioclient_mock.get(f"{BASE_URL}/api/items?status=consumed", json={"items": []})
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    assert await client.async_get_items(status="consumed") == ()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"items": {}},
        {"items": [{"product_id": 1, "product_name": "Milk", "status": "in_stock"}]},
        {
            "items": [
                {
                    "id": 1,
                    "product_id": "1",
                    "product_name": "Milk",
                    "status": "in_stock",
                }
            ]
        },
        {
            "items": [
                {
                    "id": 1,
                    "product_id": 1,
                    "product_name": "",
                    "status": "in_stock",
                }
            ]
        },
    ],
)
async def test_malformed_items(hass, aioclient_mock, payload) -> None:
    """Malformed item payloads become ItemizedApiError."""
    aioclient_mock.get(f"{BASE_URL}/api/items?status=in_stock", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_get_items()


async def test_shopping_list_parsing(hass, aioclient_mock) -> None:
    """Shopping-list entries expose reason, quantities, and state."""
    aioclient_mock.get(
        f"{BASE_URL}/api/shopping-list",
        json=load_json_fixture("shopping_list.json"),
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    items = await client.async_get_shopping_list()

    assert [(item.id, item.name) for item in items] == [(13, "Eggs"), (14, "Butter")]
    assert items[0].reason == "low_stock"
    assert items[0].needed_quantity == 2
    assert items[0].pending_quantity == 0
    assert items[0].pending_purchased_on_date is None
    assert items[0].checked is False
    assert items[0].on_shopping_list is True
    assert items[0].low_stock is True
    assert items[1].reason == "manual"
    assert items[1].pending_quantity == 1
    assert items[1].pending_purchased_on_date == "2026-11-29"
    assert items[1].checked is True


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"items": {}},
        {"items": [{"id": 1, "name": "Eggs"}]},
        {
            "items": [
                {
                    "id": 1,
                    "name": "Eggs",
                    "checked": "yes",
                    "on_shopping_list": True,
                    "low_stock": False,
                }
            ]
        },
    ],
)
async def test_malformed_shopping_list(hass, aioclient_mock, payload) -> None:
    """Malformed shopping-list payloads become ItemizedApiError."""
    aioclient_mock.get(f"{BASE_URL}/api/shopping-list", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_get_shopping_list()


def _shopping_item_payload() -> dict:
    return load_json_fixture("shopping_list.json")["items"][0]


async def test_set_checked(hass, aioclient_mock) -> None:
    """Checking sends the desired boolean and parses the item envelope."""
    aioclient_mock.put(
        f"{BASE_URL}/api/shopping-list/13",
        json={"item": {**_shopping_item_payload(), "checked": True}},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    item = await client.async_set_shopping_list_checked(13, True)

    method, url, data, _ = aioclient_mock.mock_calls[0]
    assert method.lower() == "put"
    assert str(url) == f"{BASE_URL}/api/shopping-list/13"
    assert data == {"checked": True}
    assert item.id == 13
    assert item.checked is True


async def test_add_shopping_list_item_with_defaults(hass, aioclient_mock) -> None:
    """Adding trims the name and includes configured defaults."""
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        json={"item": _shopping_item_payload()},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    item = await client.async_add_shopping_list_item(
        "  Eggs  ", category_id=1, default_location_id=2
    )

    method, url, data, _ = aioclient_mock.mock_calls[0]
    assert method.lower() == "post"
    assert str(url) == f"{BASE_URL}/api/shopping-list"
    assert data == {"name": "Eggs", "category_id": 1, "default_location_id": 2}
    assert item.name == "Eggs"


async def test_add_shopping_list_item_without_defaults(hass, aioclient_mock) -> None:
    """Unset defaults are omitted from the request body."""
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        json={"item": _shopping_item_payload()},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    await client.async_add_shopping_list_item("Butter")

    assert aioclient_mock.mock_calls[0][2] == {"name": "Butter"}


async def test_delete_shopping_list_item(hass, aioclient_mock) -> None:
    """Removal returns whether the product is still on the list."""
    aioclient_mock.delete(
        f"{BASE_URL}/api/shopping-list/13",
        json={"ok": True, "still_on_list": True, "reason": "low_stock"},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    still_on_list = await client.async_delete_shopping_list_item(13)

    method, url, _, _ = aioclient_mock.mock_calls[0]
    assert method.lower() == "delete"
    assert str(url) == f"{BASE_URL}/api/shopping-list/13"
    assert still_on_list is True


async def test_validation_error_from_json(hass, aioclient_mock) -> None:
    """A JSON 422 response carries the server error message."""
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        status=422,
        json={"error": "Category is required"},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedValidationError, match="Category is required"):
        await client.async_add_shopping_list_item("New product")


async def test_validation_error_without_json(hass, aioclient_mock) -> None:
    """A non-JSON 422 response uses the generic fallback message."""
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        status=422,
        text="invalid",
        headers={"Content-Type": "text/plain"},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedValidationError, match="rejected the request"):
        await client.async_add_shopping_list_item("New product")


@pytest.mark.parametrize(
    ("status", "exception"),
    [(401, ItemizedAuthError), (500, ItemizedApiError)],
)
async def test_mutation_http_errors(
    hass, aioclient_mock, status: int, exception: type[Exception]
) -> None:
    """Auth and other failures keep their existing types for mutations."""
    aioclient_mock.put(f"{BASE_URL}/api/shopping-list/13", status=status)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(exception):
        await client.async_set_shopping_list_checked(13, True)


async def test_mutation_connection_error(hass, aioclient_mock) -> None:
    """Connection failures during mutations become ItemizedConnectionError."""
    aioclient_mock.delete(
        f"{BASE_URL}/api/shopping-list/13", exc=aiohttp.ClientError("boom")
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedConnectionError):
        await client.async_delete_shopping_list_item(13)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"item": None},
        {"ok": False, "still_on_list": False},
        {"ok": True, "still_on_list": "yes"},
    ],
)
async def test_malformed_mutation_envelopes(hass, aioclient_mock, payload) -> None:
    """Malformed mutation envelopes become ItemizedApiError."""
    aioclient_mock.put(f"{BASE_URL}/api/shopping-list/13", json=payload)
    aioclient_mock.delete(f"{BASE_URL}/api/shopping-list/13", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_set_shopping_list_checked(13, True)
    with pytest.raises(ItemizedApiError):
        await client.async_delete_shopping_list_item(13)
