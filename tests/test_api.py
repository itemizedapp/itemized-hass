"""Tests for the itemized API client and response models."""

from __future__ import annotations

from urllib.parse import urlencode

import aiohttp
import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.itemized.api import (
    ItemizedApiError,
    ItemizedAuthError,
    ItemizedClient,
    ItemizedCompatibilityError,
    ItemizedConnectionError,
    ItemizedNotFoundError,
    ItemizedValidationError,
    is_ingress_or_app_url,
    normalize_base_url,
)
from custom_components.itemized.const import (
    CAPABILITY_EVENTS_STREAM,
    CONF_ADDON_SLUG,
    REQUIRED_CAPABILITIES,
)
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
    """Removal returns the remaining state and reason."""
    aioclient_mock.delete(
        f"{BASE_URL}/api/shopping-list/13",
        json={"ok": True, "still_on_list": True, "reason": "low_stock"},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    removal = await client.async_delete_shopping_list_item(13)

    method, url, _, _ = aioclient_mock.mock_calls[0]
    assert method.lower() == "delete"
    assert str(url) == f"{BASE_URL}/api/shopping-list/13"
    assert removal.still_on_list is True
    assert removal.reason == "low_stock"


async def test_delete_shopping_list_item_clears_membership(
    hass, aioclient_mock
) -> None:
    """Removal can clear membership with a null reason."""
    aioclient_mock.delete(
        f"{BASE_URL}/api/shopping-list/14",
        json={"ok": True, "still_on_list": False, "reason": None},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    removal = await client.async_delete_shopping_list_item(14)

    assert removal.still_on_list is False
    assert removal.reason is None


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


def _resolve_payload() -> dict:
    return load_json_fixture("resolve.json")


def _product_payload() -> dict:
    return load_json_fixture("product.json")


async def test_resolve_product_parses_all_candidate_fields(
    hass, aioclient_mock
) -> None:
    """Resolution parses every documented candidate field."""
    url = f"{BASE_URL}/api/resolve?{urlencode({'q': 'Milk', 'limit': 10})}"
    aioclient_mock.get(url, json=_resolve_payload())
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    result = await client.async_resolve_product("Milk")

    assert result.query == "Milk"
    assert result.exact_match is True
    assert result.ambiguous is False
    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.product_id == 10
    assert candidate.name == "Milk"
    assert candidate.match_type == "exact"
    assert candidate.in_stock_count == 2
    assert candidate.next_item_id == 1001
    assert candidate.next_due_on_date == "2026-12-02"
    assert candidate.on_shopping_list is False
    assert candidate.manually_added_to_shopping_list is False
    assert candidate.low_stock is False
    assert candidate.low_stock_amount is None
    assert candidate.minimum_value == 1
    assert candidate.category_id == 2
    assert candidate.category_name == "Dairy"
    assert candidate.default_location_id == 1
    assert candidate.default_location_name == "Kitchen"
    assert str(aioclient_mock.mock_calls[0][1]) == url


async def test_resolve_product_encodes_query_and_custom_limit(
    hass, aioclient_mock
) -> None:
    """Queries are URL-encoded and custom limits are sent."""
    query = "oat milk & honey"
    url = f"{BASE_URL}/api/resolve?{urlencode({'q': query, 'limit': 3})}"
    aioclient_mock.get(
        url,
        json={
            "query": query,
            "exact_match": False,
            "ambiguous": False,
            "candidates": [],
        },
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    result = await client.async_resolve_product(query, limit=3)

    assert result.query == query
    assert result.candidates == ()
    assert aioclient_mock.call_count == 1


async def test_resolve_product_ambiguous_and_fuzzy_payloads(
    hass, aioclient_mock
) -> None:
    """Ambiguous and fuzzy-only results preserve their flags."""
    ambiguous = _resolve_payload()
    ambiguous["ambiguous"] = True
    fuzzy = _resolve_payload()
    fuzzy["exact_match"] = False
    fuzzy["candidates"][0]["match_type"] = "fuzzy"
    aioclient_mock.get(
        f"{BASE_URL}/api/resolve?{urlencode({'q': 'Milk', 'limit': 10})}",
        json=ambiguous,
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/resolve?{urlencode({'q': 'Milkk', 'limit': 10})}",
        json=fuzzy,
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    ambiguous_result = await client.async_resolve_product("Milk")
    fuzzy_result = await client.async_resolve_product("Milkk")

    assert ambiguous_result.ambiguous is True
    assert fuzzy_result.exact_match is False
    assert fuzzy_result.candidates[0].match_type == "fuzzy"


async def test_resolve_product_empty_and_http_400(hass, aioclient_mock) -> None:
    """No matches are a successful empty result; HTTP 400 is an API error."""
    url = f"{BASE_URL}/api/resolve?{urlencode({'q': 'zzzz', 'limit': 10})}"
    aioclient_mock.get(
        url,
        json={
            "query": "zzzz",
            "exact_match": False,
            "ambiguous": False,
            "candidates": [],
        },
    )
    bad_url = f"{BASE_URL}/api/resolve?{urlencode({'q': ',,,', 'limit': 10})}"
    aioclient_mock.get(bad_url, status=400)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    result = await client.async_resolve_product("zzzz")

    assert result.exact_match is False
    assert result.ambiguous is False
    assert result.candidates == ()
    with pytest.raises(ItemizedApiError):
        await client.async_resolve_product(",,,")
    assert all(call[0].lower() == "get" for call in aioclient_mock.mock_calls)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: payload.pop("exact_match"),
        lambda payload: payload.update({"ambiguous": "no"}),
        lambda payload: payload.update({"candidates": {}}),
        lambda payload: payload["candidates"][0].update({"next_item_id": "1001"}),
        lambda payload: payload["candidates"][0].update({"product_id": "10"}),
        lambda payload: payload["candidates"][0].update({"match_type": None}),
        lambda payload: payload["candidates"][0].update({"category_name": None}),
        lambda payload: payload["candidates"][0].update({"in_stock_count": -1}),
    ],
)
async def test_resolve_product_malformed_payload(hass, aioclient_mock, mutate) -> None:
    """Malformed resolution payloads become ItemizedApiError."""
    payload = _resolve_payload()
    mutate(payload)
    aioclient_mock.get(
        f"{BASE_URL}/api/resolve?{urlencode({'q': 'Milk', 'limit': 10})}",
        json=payload,
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_resolve_product("Milk")


async def test_get_product_uses_first_unconsumed_item(hass, aioclient_mock) -> None:
    """Direct lookup parses product state and selects the first item."""
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    product = await client.async_get_product(10)

    assert product.product_id == 10
    assert product.name == "Milk"
    assert product.in_stock_count == 2
    assert product.next_item_id == 1001
    assert product.next_due_on_date == "2026-12-02"
    assert product.on_shopping_list is False
    assert product.manually_added_to_shopping_list is False
    assert product.low_stock is False
    assert product.low_stock_amount is None
    assert product.minimum_value == 1
    assert aioclient_mock.call_count == 1


async def test_get_product_without_items_is_out_of_stock(hass, aioclient_mock) -> None:
    """A product with no unconsumed items has no next item ID."""
    payload = _product_payload()
    payload["items"] = []
    payload["product"]["in_stock_count"] = 0
    payload["product"]["next_due_on_date"] = None
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    product = await client.async_get_product(10)

    assert product.in_stock_count == 0
    assert product.next_item_id is None


async def test_get_product_not_found(hass, aioclient_mock) -> None:
    """HTTP 404 becomes a typed not-found error."""
    aioclient_mock.get(f"{BASE_URL}/api/products/999", status=404)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedNotFoundError):
        await client.async_get_product(999)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"product": {}},
        {"product": _product_payload()["product"]},
        {"product": _product_payload()["product"], "items": {}},
        {"product": _product_payload()["product"], "items": [{}]},
        {
            "product": {**_product_payload()["product"], "in_stock_count": "2"},
            "items": [],
        },
    ],
)
async def test_get_product_malformed_payload(hass, aioclient_mock, payload) -> None:
    """Malformed direct product payloads become ItemizedApiError."""
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_get_product(10)


def _consume_payload(already_consumed: bool = False) -> dict:
    item = _product_payload()["items"][0]
    return {
        "item": {**item, "consumed_on_date": "2026-12-01"},
        "previous": item,
        "already_consumed": already_consumed,
    }


async def test_consume_item_bodyless_post(hass, aioclient_mock) -> None:
    """Consuming sends a bodyless POST and parses the result."""
    aioclient_mock.post(f"{BASE_URL}/api/items/1001/consume", json=_consume_payload())
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    result = await client.async_consume_item(1001)

    method, url, data, _ = aioclient_mock.mock_calls[0]
    assert method.lower() == "post"
    assert str(url) == f"{BASE_URL}/api/items/1001/consume"
    assert data is None
    assert result.item_id == 1001
    assert result.already_consumed is False


async def test_consume_item_already_consumed(hass, aioclient_mock) -> None:
    """The already-consumed flag is preserved."""
    aioclient_mock.post(
        f"{BASE_URL}/api/items/1001/consume",
        json=_consume_payload(already_consumed=True),
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    result = await client.async_consume_item(1001)

    assert result.already_consumed is True


async def test_consume_item_validation_and_not_found(hass, aioclient_mock) -> None:
    """Consume maps 422 and 404 to their typed errors."""
    aioclient_mock.post(
        f"{BASE_URL}/api/items/1001/consume",
        status=422,
        json={"error": "item cannot be consumed"},
    )
    aioclient_mock.post(f"{BASE_URL}/api/items/999/consume", status=404)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedValidationError, match="item cannot be consumed"):
        await client.async_consume_item(1001)
    with pytest.raises(ItemizedNotFoundError):
        await client.async_consume_item(999)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"item": None, "already_consumed": False},
        {"item": {"id": 1001}, "already_consumed": "no"},
        {"item": {"id": "1001"}, "already_consumed": False},
    ],
)
async def test_consume_item_malformed_payload(hass, aioclient_mock, payload) -> None:
    """Malformed consume payloads become ItemizedApiError."""
    aioclient_mock.post(f"{BASE_URL}/api/items/1001/consume", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_consume_item(1001)


async def test_add_item_full_body_and_created_ids(hass, aioclient_mock) -> None:
    """Adding stock sends every supplied field and parses created IDs."""
    items = _product_payload()["items"]
    aioclient_mock.post(
        f"{BASE_URL}/api/items",
        status=201,
        json={"items": items, "print_warnings": [], "pdf_urls": []},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    result = await client.async_add_item(
        10,
        quantity=2,
        location_id=1,
        purchased_on_date="2026-11-29",
        due_on_date="2026-12-06",
        notes="Fridge door",
    )

    method, url, data, _ = aioclient_mock.mock_calls[0]
    assert method.lower() == "post"
    assert str(url) == f"{BASE_URL}/api/items"
    assert data == {
        "product_id": 10,
        "quantity": 2,
        "location_id": 1,
        "purchased_on_date": "2026-11-29",
        "due_on_date": "2026-12-06",
        "notes": "Fridge door",
    }
    assert result.item_ids == (1001, 1004)


async def test_add_item_omits_unset_optional_fields(hass, aioclient_mock) -> None:
    """Unset add fields are omitted from the request body."""
    aioclient_mock.post(
        f"{BASE_URL}/api/items",
        status=201,
        json={
            "items": _product_payload()["items"],
            "print_warnings": None,
            "pdf_urls": None,
        },
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    await client.async_add_item(10)

    assert aioclient_mock.mock_calls[0][2] == {"product_id": 10, "quantity": 1}


async def test_add_item_validation_message(hass, aioclient_mock) -> None:
    """Add maps a 422 server message to ItemizedValidationError."""
    aioclient_mock.post(
        f"{BASE_URL}/api/items",
        status=422,
        json={"error": "quantity cannot exceed 500"},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedValidationError, match="quantity cannot exceed 500"):
        await client.async_add_item(10, quantity=2)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"items": {}},
        {"items": [{}]},
        {"items": [{"id": "1001"}]},
    ],
)
async def test_add_item_malformed_payload(hass, aioclient_mock, payload) -> None:
    """Malformed add payloads become ItemizedApiError."""
    aioclient_mock.post(f"{BASE_URL}/api/items", status=201, json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_add_item(10)


@pytest.mark.parametrize(
    ("method_name", "path"),
    [
        ("async_print_product_label", "/api/products/10/print-label"),
        ("async_print_item_label", "/api/items/1001/print-label"),
    ],
)
async def test_print_label_bodyless_posts(
    hass, aioclient_mock, method_name: str, path: str
) -> None:
    """Product and item printing use bodyless POSTs and parse warnings/URLs."""
    aioclient_mock.post(
        f"{BASE_URL}{path}",
        json={
            "ok": True,
            "print_warnings": ["Printer offline"],
            "pdf_urls": ["https://itemized.example.com/labels/1.pdf"],
        },
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))
    target = 10 if "product" in method_name else 1001

    result = await getattr(client, method_name)(target)

    method, url, data, _ = aioclient_mock.mock_calls[0]
    assert method.lower() == "post"
    assert str(url) == f"{BASE_URL}{path}"
    assert data is None
    assert result.ok is True
    assert result.print_warnings == ("Printer offline",)
    assert result.pdf_urls == ("https://itemized.example.com/labels/1.pdf",)


@pytest.mark.parametrize(
    ("method_name", "path", "target"),
    [
        ("async_print_product_label", "/api/products/10/print-label", 10),
        ("async_print_item_label", "/api/items/1001/print-label", 1001),
    ],
)
async def test_print_label_null_and_empty_collections(
    hass, aioclient_mock, method_name: str, path: str, target: int
) -> None:
    """Null and empty printer collections normalize to empty tuples."""
    aioclient_mock.post(
        f"{BASE_URL}{path}",
        json={"ok": True, "print_warnings": None, "pdf_urls": []},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    result = await getattr(client, method_name)(target)

    assert result.print_warnings == ()
    assert result.pdf_urls == ()


async def test_print_label_not_found(hass, aioclient_mock) -> None:
    """A missing print target raises the typed not-found error."""
    aioclient_mock.post(f"{BASE_URL}/api/products/999/print-label", status=404)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedNotFoundError):
        await client.async_print_product_label(999)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"ok": "yes", "print_warnings": [], "pdf_urls": []},
        {"ok": True, "print_warnings": {}, "pdf_urls": []},
        {"ok": True, "print_warnings": [1], "pdf_urls": []},
    ],
)
async def test_print_label_malformed_payload(hass, aioclient_mock, payload) -> None:
    """Malformed print payloads become ItemizedApiError."""
    aioclient_mock.post(f"{BASE_URL}/api/products/10/print-label", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_print_product_label(10)


async def test_pin_shopping_list_product_by_id(hass, aioclient_mock) -> None:
    """Pinning sends exactly the product ID and parses the item envelope."""
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        json={"item": _shopping_item_payload(), "created": False},
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    item = await client.async_pin_shopping_list_product(13)

    method, url, data, _ = aioclient_mock.mock_calls[0]
    assert method.lower() == "post"
    assert str(url) == f"{BASE_URL}/api/shopping-list"
    assert data == {"product_id": 13}
    assert item.id == 13
    assert item.on_shopping_list is True


@pytest.mark.parametrize("payload", [{}, {"item": None}, {"item": {"id": 13}}])
async def test_pin_shopping_list_product_malformed_payload(
    hass, aioclient_mock, payload
) -> None:
    """Malformed pin responses become ItemizedApiError."""
    aioclient_mock.post(f"{BASE_URL}/api/shopping-list", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_pin_shopping_list_product(13)


def test_constants_exposed() -> None:
    """New constants match the integration contract."""
    assert CONF_ADDON_SLUG == "addon_slug"
    assert CAPABILITY_EVENTS_STREAM == "events.stream"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://ha.example.com/api/hassio_ingress/abc123", True),
        ("https://ha.example.com/api/hassio_ingress", True),
        ("https://ha.example.com/app/727c692a_itemized", True),
        ("https://ha.example.com/app", True),
        ("https://ha.example.com/APP/local_itemized/", True),
        ("https://ha.example.com", False),
        ("https://ha.example.com/itemized", False),
        ("https://ha.example.com/my-app", False),
        ("http://727c692a-itemized:8080", False),
    ],
)
def test_is_ingress_or_app_url(url: str, expected: bool) -> None:
    """Ingress and Home Assistant app panel paths are detected accurately."""
    assert is_ingress_or_app_url(url) is expected


async def test_get_items_with_product_id(hass, aioclient_mock) -> None:
    """async_get_items sends product_id when provided."""
    payload = {"items": [load_json_fixture("items.json")["items"][0]]}
    query = urlencode(
        {"status": "in_stock", "due_before": "2026-12-01", "product_id": 10}
    )
    aioclient_mock.get(f"{BASE_URL}/api/items?{query}", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    items = await client.async_get_items(
        status="in_stock", due_before="2026-12-01", product_id=10
    )

    assert len(items) == 1
    assert items[0].product_id == 10


async def test_start_pairing_success_without_auth_header(hass, aioclient_mock) -> None:
    """Starting pairing sends no Authorization header and parses session metadata."""
    aioclient_mock.post(
        f"{BASE_URL}/api/auth/pairing",
        status=201,
        json={
            "user_code": "ABCD-2345",
            "poll_secret": "secret-xyz",
            "verification_path": "/pair/ABCD-2345",
            "expires_in": 300,
            "interval": 2,
        },
    )
    client = ItemizedClient(BASE_URL, session=async_get_clientsession(hass))

    session = await client.async_start_pairing("Home Assistant")

    assert session.user_code == "ABCD-2345"
    assert session.poll_secret == "secret-xyz"
    assert session.verification_path == "/pair/ABCD-2345"
    assert session.expires_in == 300
    assert session.interval == 2
    method, url, data, headers = aioclient_mock.mock_calls[0]
    assert method.lower() == "post"
    assert str(url) == f"{BASE_URL}/api/auth/pairing"
    assert data == {"client_name": "Home Assistant"}
    assert "Authorization" not in headers


@pytest.mark.parametrize(
    ("status", "exc_type"),
    [
        (404, ItemizedNotFoundError),
        (403, ItemizedAuthError),
        (422, ItemizedValidationError),
    ],
)
async def test_start_pairing_error_mapping(
    hass, aioclient_mock, status: int, exc_type: type[Exception]
) -> None:
    """Pairing start maps HTTP errors to typed client exceptions."""
    aioclient_mock.post(
        f"{BASE_URL}/api/auth/pairing",
        status=status,
        json={"error": "bad request"},
    )
    client = ItemizedClient(BASE_URL, session=async_get_clientsession(hass))

    with pytest.raises(exc_type):
        await client.async_start_pairing("Home Assistant")


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {
            "user_code": "ABCD-2345",
            "poll_secret": "sec",
            "expires_in": 0,
            "interval": 2,
        },
        {
            "user_code": "ABCD-2345",
            "poll_secret": "sec",
            "expires_in": 300,
            "interval": -1,
        },
    ],
)
async def test_start_pairing_malformed_payload(hass, aioclient_mock, payload) -> None:
    """Malformed pairing session responses raise ItemizedApiError."""
    aioclient_mock.post(f"{BASE_URL}/api/auth/pairing", status=201, json=payload)
    client = ItemizedClient(BASE_URL, session=async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_start_pairing()


@pytest.mark.parametrize(
    ("payload", "expected_status", "expected_token"),
    [
        ({"status": "pending"}, "pending", None),
        (
            {
                "status": "approved",
                "token": "itm_paired_123",
                "token_name": "Home Assistant",
            },
            "approved",
            "itm_paired_123",
        ),
        ({"status": "denied"}, "denied", None),
        ({"status": "expired"}, "expired", None),
    ],
)
async def test_poll_pairing_statuses(
    hass,
    aioclient_mock,
    payload: dict,
    expected_status: str,
    expected_token: str | None,
) -> None:
    """Polling pairing parses every valid status without requiring an auth token."""
    aioclient_mock.post(f"{BASE_URL}/api/auth/pairing/poll", json=payload)
    client = ItemizedClient(BASE_URL, session=async_get_clientsession(hass))

    result = await client.async_poll_pairing("secret-xyz")

    assert result.status == expected_status
    assert result.token == expected_token
    _, _, data, headers = aioclient_mock.mock_calls[0]
    assert data == {"poll_secret": "secret-xyz"}
    assert "Authorization" not in headers


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"status": "unknown"},
        {"status": "approved"},
        {"status": "approved", "token": ""},
    ],
)
async def test_poll_pairing_malformed_payload(hass, aioclient_mock, payload) -> None:
    """Malformed or incomplete pairing poll payloads raise ItemizedApiError."""
    aioclient_mock.post(f"{BASE_URL}/api/auth/pairing/poll", json=payload)
    client = ItemizedClient(BASE_URL, session=async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_poll_pairing("secret-xyz")


async def test_poll_pairing_invalid_secret_raises_auth_error(
    hass, aioclient_mock
) -> None:
    """Invalid poll secret (401) raises ItemizedAuthError."""
    aioclient_mock.post(f"{BASE_URL}/api/auth/pairing/poll", status=401)
    client = ItemizedClient(BASE_URL, session=async_get_clientsession(hass))

    with pytest.raises(ItemizedAuthError):
        await client.async_poll_pairing("bad-secret")


async def test_patch_item_due_date_success(hass, aioclient_mock) -> None:
    """PATCH /api/items/{id} parses server item payloads without an explicit status."""
    aioclient_mock.patch(
        f"{BASE_URL}/api/items/1001",
        json={
            "item": {
                "id": 1001,
                "product_id": 10,
                "product_name": "Milk",
                "location_name": "Kitchen > Fridge",
                "due_on_date": "2026-12-12",
                "consumed_on_date": None,
            }
        },
    )
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    updated = await client.async_patch_item_due_date(1001, "2026-12-12")

    method, url, data, headers = aioclient_mock.mock_calls[0]
    assert method.lower() == "patch"
    assert str(url) == f"{BASE_URL}/api/items/1001"
    assert data == {"due_on_date": "2026-12-12"}
    assert headers["Authorization"] == f"Bearer {API_TOKEN}"
    assert updated.id == 1001
    assert updated.product_id == 10
    assert updated.product_name == "Milk"
    assert updated.status == "in_stock"
    assert updated.due_on_date == "2026-12-12"


@pytest.mark.parametrize(
    ("kwargs", "exc_type"),
    [
        ({"status": 401}, ItemizedAuthError),
        ({"status": 404}, ItemizedNotFoundError),
        ({"status": 422, "json": {"error": "invalid date"}}, ItemizedValidationError),
        ({"exc": TimeoutError()}, ItemizedConnectionError),
    ],
)
async def test_patch_item_due_date_errors(
    hass, aioclient_mock, kwargs: dict, exc_type: type[Exception]
) -> None:
    """PATCH /api/items/{id} maps HTTP and transport errors accurately."""
    aioclient_mock.patch(f"{BASE_URL}/api/items/1001", **kwargs)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(exc_type):
        await client.async_patch_item_due_date(1001, "2026-12-12")


@pytest.mark.parametrize("payload", [{}, {"item": None}, {"item": {"id": "bad"}}])
async def test_patch_item_due_date_malformed_payload(
    hass, aioclient_mock, payload
) -> None:
    """Malformed item patch payloads raise ItemizedApiError."""
    aioclient_mock.patch(f"{BASE_URL}/api/items/1001", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    with pytest.raises(ItemizedApiError):
        await client.async_patch_item_due_date(1001, "2026-12-12")


async def test_product_details_collects_in_stock_item_ids(hass, aioclient_mock) -> None:
    """Product details include all unconsumed item IDs."""
    payload = _product_payload()
    payload["items"][1]["consumed_on_date"] = "2026-12-01"
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=payload)
    client = ItemizedClient(BASE_URL, API_TOKEN, async_get_clientsession(hass))

    details = await client.async_get_product(10)

    assert details.next_item_id == 1001
    assert details.in_stock_item_ids == (1001,)
