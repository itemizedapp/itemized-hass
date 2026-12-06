"""Tests for the itemized native Home Assistant actions."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.itemized.api import ItemizedApiError
from custom_components.itemized.const import (
    CONF_API_TOKEN,
    CONF_DEFAULT_CATEGORY_ID,
    CONF_DEFAULT_LOCATION_ID,
    CONF_URL,
    CONF_VERIFY_SSL,
    DOMAIN,
)
from custom_components.itemized.models import (
    ItemizedAddItemsResult,
    ItemizedConsumeResult,
    ItemizedPrintResult,
    ItemizedResolveCandidate,
    ItemizedResolveResult,
    ItemizedShoppingListRemoval,
)
from custom_components.itemized.services import (
    SERVICE_ADD_ITEM,
    SERVICE_CONSUME_ITEM,
    SERVICE_PRINT_LABEL,
    SERVICE_RESOLVE_PRODUCT,
    SERVICE_SNOOZE_ITEM,
    SERVICE_TOGGLE_SHOPPING_LIST,
    SERVICES,
)
from tests.helpers import API_TOKEN, BASE_URL, load_json_fixture


def _resolve_url(query: str, limit: int = 10) -> str:
    from urllib.parse import urlencode

    return f"{BASE_URL}/api/resolve?{urlencode({'q': query, 'limit': limit})}"


def _entry(**options) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title=BASE_URL,
        unique_id=f"{BASE_URL}-{len(options)}",
        data={
            CONF_URL: BASE_URL,
            CONF_API_TOKEN: API_TOKEN,
            CONF_VERIFY_SSL: True,
        },
        options=options,
    )


async def _setup_entry(
    hass: HomeAssistant,
    aioclient_mock,
    entry: MockConfigEntry,
    *,
    capabilities: dict[str, bool] | None = None,
) -> None:
    integrations = load_json_fixture("integrations.json")
    if capabilities:
        integrations["capabilities"].update(capabilities)
    aioclient_mock.get(f"{BASE_URL}/api/integrations", json=integrations)
    aioclient_mock.get(
        f"{BASE_URL}/api/summary", json=load_json_fixture("summary.json")
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/shopping-list",
        json=load_json_fixture("shopping_list.json"),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _resolve_payload() -> dict:
    return load_json_fixture("resolve.json")


def _product_payload() -> dict:
    return load_json_fixture("product.json")


def _consume_payload(already_consumed: bool = False, item_id: int = 1001) -> dict:
    item = next(item for item in _product_payload()["items"] if item["id"] == item_id)
    return {
        "item": {**item, "consumed_on_date": "2026-12-01"},
        "previous": item,
        "already_consumed": already_consumed,
    }


def _shopping_item(product_id: int = 10, **updates) -> dict:
    item = {
        "id": product_id,
        "name": "Milk",
        "reason": "manual",
        "needed_quantity": 0,
        "pending_quantity": 0,
        "pending_purchased_on_date": None,
        "checked": False,
        "on_shopping_list": True,
        "low_stock": False,
        **updates,
    }
    return item


def _paths(aioclient_mock) -> list[str]:
    return [str(call[1]).removeprefix(BASE_URL) for call in aioclient_mock.mock_calls]


def _mutation_calls(aioclient_mock) -> list:
    return [call for call in aioclient_mock.mock_calls if call[0].lower() != "get"]


async def _call(
    hass: HomeAssistant,
    service: str,
    data: dict,
    *,
    response: bool = True,
):
    return await hass.services.async_call(
        DOMAIN,
        service,
        data,
        blocking=True,
        return_response=response,
    )


async def test_all_actions_registered_once(hass, setup_entry) -> None:
    """Every action is registered with optional response support."""
    for service in SERVICES:
        assert hass.services.has_service(DOMAIN, service)
        assert hass.services.supports_response(DOMAIN, service) == "optional"


async def test_missing_and_conflicting_targets(hass, setup_entry) -> None:
    """Product actions require exactly one nonblank target."""
    for service in (
        SERVICE_CONSUME_ITEM,
        SERVICE_ADD_ITEM,
        SERVICE_SNOOZE_ITEM,
        SERVICE_TOGGLE_SHOPPING_LIST,
        SERVICE_PRINT_LABEL,
    ):
        with pytest.raises(Exception, match="name or product_id"):
            await _call(hass, service, {})
        with pytest.raises(Exception, match="only one of name or product_id"):
            await _call(hass, service, {"name": "Milk", "product_id": 10})
        with pytest.raises(Exception, match="name or product_id"):
            await _call(hass, service, {"name": "   "})


@pytest.mark.parametrize(
    ("service", "data"),
    [
        (SERVICE_CONSUME_ITEM, {"name": "Milk", "item_id": 0}),
        (SERVICE_ADD_ITEM, {"name": "Milk", "quantity": 0}),
        (SERVICE_ADD_ITEM, {"name": "Milk", "quantity": 501}),
        (SERVICE_PRINT_LABEL, {"name": "Milk", "item_id": -1}),
        (SERVICE_SNOOZE_ITEM, {"name": "Milk", "item_id": 0}),
        (SERVICE_SNOOZE_ITEM, {"name": "Milk", "days": 0}),
        (SERVICE_SNOOZE_ITEM, {"name": "Milk", "days": 366}),
        (SERVICE_RESOLVE_PRODUCT, {"query": "Milk", "limit": 0}),
        (SERVICE_RESOLVE_PRODUCT, {"query": "Milk", "limit": 51}),
    ],
)
async def test_invalid_numbers_are_rejected_before_mutation(
    hass, aioclient_mock, setup_entry, service: str, data: dict
) -> None:
    """Invalid IDs, quantities, and limits fail schema validation."""
    before = len(aioclient_mock.mock_calls)
    with pytest.raises((vol.Invalid, ValueError)):
        await _call(hass, service, data)
    assert len(aioclient_mock.mock_calls) == before
    assert _mutation_calls(aioclient_mock) == []


async def test_blank_query_is_rejected(hass, setup_entry) -> None:
    """A blank resolve query is rejected by the schema."""
    with pytest.raises(vol.Invalid):
        await _call(hass, SERVICE_RESOLVE_PRODUCT, {"query": "   "})


async def test_entry_selection_errors(hass, aioclient_mock, mock_config_entry) -> None:
    """Unknown, wrong-domain, and unloaded entries are rejected."""
    await _setup_entry(hass, aioclient_mock, mock_config_entry)

    with pytest.raises(Exception, match="not an itemized entry"):
        await _call(
            hass, SERVICE_RESOLVE_PRODUCT, {"query": "Milk", "config_entry_id": "bad"}
        )

    other = MockConfigEntry(domain="other", data={}, unique_id="other")
    other.add_to_hass(hass)
    with pytest.raises(Exception, match="not an itemized entry"):
        await _call(
            hass,
            SERVICE_RESOLVE_PRODUCT,
            {"query": "Milk", "config_entry_id": other.entry_id},
        )

    unloaded = _entry()
    unloaded.add_to_hass(hass)
    with pytest.raises(Exception, match="not loaded"):
        await _call(
            hass,
            SERVICE_RESOLVE_PRODUCT,
            {"query": "Milk", "config_entry_id": unloaded.entry_id},
        )


async def test_multiple_entries_require_explicit_selection(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """Omitting config_entry_id requires exactly one loaded entry."""
    assert not hass.services.has_service(DOMAIN, SERVICE_RESOLVE_PRODUCT)

    await _setup_entry(hass, aioclient_mock, mock_config_entry)
    second = _entry()
    await _setup_entry(hass, aioclient_mock, second)

    with pytest.raises(Exception, match="Multiple itemized config entries"):
        await _call(hass, SERVICE_RESOLVE_PRODUCT, {"query": "Milk"})

    aioclient_mock.get(_resolve_url("Milk"), json=_resolve_payload())
    response = await _call(
        hass,
        SERVICE_RESOLVE_PRODUCT,
        {"query": "Milk", "config_entry_id": second.entry_id},
    )
    assert response["query"] == "Milk"


@pytest.mark.parametrize(
    ("service", "data"),
    [
        (SERVICE_CONSUME_ITEM, {"name": "Milk"}),
        (SERVICE_ADD_ITEM, {"name": "Milk"}),
        (SERVICE_SNOOZE_ITEM, {"name": "Milk"}),
        (SERVICE_TOGGLE_SHOPPING_LIST, {"name": "Milk"}),
        (SERVICE_PRINT_LABEL, {"name": "Milk"}),
    ],
)
async def test_fuzzy_name_is_rejected_without_mutation(
    hass, aioclient_mock, setup_entry, service: str, data: dict
) -> None:
    """Fuzzy-only candidates never satisfy a mutation target."""
    payload = _resolve_payload()
    payload["exact_match"] = False
    payload["candidates"][0]["match_type"] = "fuzzy"
    aioclient_mock.get(_resolve_url("Milk"), json=payload)

    with pytest.raises(Exception, match="No exact itemized product"):
        await _call(hass, service, data)

    assert _mutation_calls(aioclient_mock) == []


@pytest.mark.parametrize(
    ("service", "data"),
    [
        (SERVICE_CONSUME_ITEM, {"name": "Milk"}),
        (SERVICE_ADD_ITEM, {"name": "Milk"}),
        (SERVICE_SNOOZE_ITEM, {"name": "Milk"}),
        (SERVICE_TOGGLE_SHOPPING_LIST, {"name": "Milk"}),
        (SERVICE_PRINT_LABEL, {"name": "Milk"}),
    ],
)
async def test_ambiguous_name_is_rejected_without_mutation(
    hass, aioclient_mock, setup_entry, service: str, data: dict
) -> None:
    """Ambiguous exact matches never mutate."""
    payload = _resolve_payload()
    payload["ambiguous"] = True
    aioclient_mock.get(_resolve_url("Milk"), json=payload)

    with pytest.raises(Exception, match="Multiple itemized products"):
        await _call(hass, service, data)

    assert _mutation_calls(aioclient_mock) == []


@pytest.mark.parametrize(
    ("service", "data"),
    [
        (SERVICE_CONSUME_ITEM, {"name": "Milk"}),
        (SERVICE_ADD_ITEM, {"name": "Milk"}),
        (SERVICE_SNOOZE_ITEM, {"name": "Milk"}),
        (SERVICE_TOGGLE_SHOPPING_LIST, {"name": "Milk"}),
        (SERVICE_PRINT_LABEL, {"name": "Milk"}),
    ],
)
async def test_empty_name_match_is_rejected_without_mutation(
    hass, aioclient_mock, setup_entry, service: str, data: dict
) -> None:
    """No candidates fail closed for non-creation actions."""
    aioclient_mock.get(
        _resolve_url("Milk"),
        json={
            "query": "Milk",
            "exact_match": False,
            "ambiguous": False,
            "candidates": [],
        },
    )

    with pytest.raises(Exception, match="No itemized product exactly matches"):
        await _call(hass, service, data)

    assert _mutation_calls(aioclient_mock) == []


async def test_missing_resolve_capability(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """Name actions fail without products.resolve; direct IDs still work."""
    await _setup_entry(
        hass,
        aioclient_mock,
        mock_config_entry,
        capabilities={"products.resolve": False},
    )

    with pytest.raises(Exception, match="products.resolve"):
        await _call(hass, SERVICE_RESOLVE_PRODUCT, {"query": "Milk"})
    with pytest.raises(Exception, match="products.resolve"):
        await _call(hass, SERVICE_CONSUME_ITEM, {"name": "Milk"})

    assert not any(path.startswith("/api/resolve") for path in _paths(aioclient_mock))

    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())
    aioclient_mock.post(f"{BASE_URL}/api/items/1001/consume", json=_consume_payload())
    response = await _call(hass, SERVICE_CONSUME_ITEM, {"product_id": 10})
    assert response["product_id"] == 10


async def test_resolve_product_response(hass, aioclient_mock, setup_entry) -> None:
    """Resolution returns complete candidate data."""
    aioclient_mock.get(_resolve_url("Milk"), json=_resolve_payload())

    response = await _call(hass, SERVICE_RESOLVE_PRODUCT, {"query": "Milk"})

    assert response["query"] == "Milk"
    assert response["exact_match"] is True
    assert response["ambiguous"] is False
    assert response["candidates"] == [
        {
            "product_id": 10,
            "name": "Milk",
            "match_type": "exact",
            "in_stock_count": 2,
            "next_item_id": 1001,
            "next_due_on_date": "2026-12-02",
            "on_shopping_list": False,
            "manually_added_to_shopping_list": False,
            "low_stock": False,
            "low_stock_amount": None,
            "minimum_value": 1,
            "category_id": 2,
            "category_name": "Dairy",
            "default_location_id": 1,
            "default_location_name": "Kitchen",
        }
    ]
    assert _mutation_calls(aioclient_mock) == []


async def test_resolve_product_default_and_custom_limits(
    hass, aioclient_mock, setup_entry
) -> None:
    """Resolution sends the default and requested limits."""
    aioclient_mock.get(_resolve_url("Milk"), json=_resolve_payload())
    aioclient_mock.get(_resolve_url("Milk", 3), json=_resolve_payload())

    await _call(hass, SERVICE_RESOLVE_PRODUCT, {"query": "Milk"})
    await _call(hass, SERVICE_RESOLVE_PRODUCT, {"query": "Milk", "limit": 3})

    paths = _paths(aioclient_mock)
    assert "/api/resolve?q=Milk&limit=10" in paths
    assert "/api/resolve?q=Milk&limit=3" in paths


async def test_resolve_no_response_and_no_refresh(
    hass, aioclient_mock, setup_entry, monkeypatch
) -> None:
    """Unrequested responses return nothing and never refresh coordinators."""
    refresh = AsyncMock()
    monkeypatch.setattr(setup_entry.runtime_data.coordinator, "async_refresh", refresh)
    monkeypatch.setattr(
        setup_entry.runtime_data.shopping_list_coordinator, "async_refresh", refresh
    )
    aioclient_mock.get(_resolve_url("Milk"), json=_resolve_payload())

    result = await _call(
        hass, SERVICE_RESOLVE_PRODUCT, {"query": "Milk"}, response=False
    )

    assert result is None
    refresh.assert_not_called()


async def test_resolve_api_failure_is_home_assistant_error(
    hass, aioclient_mock, setup_entry
) -> None:
    """API failures are translated to Home Assistant errors."""
    aioclient_mock.get(_resolve_url("Milk"), status=500)

    with pytest.raises(Exception, match="unexpected response"):
        await _call(hass, SERVICE_RESOLVE_PRODUCT, {"query": "Milk"})


async def test_resolve_capability_failure_is_validation_error(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """A missing capability is a validation failure, not an API failure."""
    await _setup_entry(
        hass,
        aioclient_mock,
        mock_config_entry,
        capabilities={"products.resolve": False},
    )

    with pytest.raises(Exception, match="does not support products.resolve"):
        await _call(hass, SERVICE_RESOLVE_PRODUCT, {"query": "Milk"})

    assert not any(path.startswith("/api/resolve") for path in _paths(aioclient_mock))


async def test_consume_by_name_consumes_next_item(
    hass, aioclient_mock, setup_entry
) -> None:
    """An exact name consumes the next item and reports remaining stock."""
    aioclient_mock.get(_resolve_url("Milk"), json=_resolve_payload())
    aioclient_mock.post(f"{BASE_URL}/api/items/1001/consume", json=_consume_payload())

    response = await _call(hass, SERVICE_CONSUME_ITEM, {"name": "Milk"})

    assert response == {
        "product_id": 10,
        "product_name": "Milk",
        "consumed_item_id": 1001,
        "remaining_stock": 1,
    }
    consume_calls = [
        call for call in aioclient_mock.mock_calls if call[0].lower() == "post"
    ]
    assert len(consume_calls) == 1
    assert consume_calls[0][2] is None
    assert "/api/summary" in _paths(aioclient_mock)
    assert "/api/shopping-list" in _paths(aioclient_mock)


async def test_consume_by_product_id_with_explicit_item(
    hass, aioclient_mock, setup_entry
) -> None:
    """Direct product IDs do not resolve and can consume an explicit item."""
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())
    aioclient_mock.post(
        f"{BASE_URL}/api/items/1004/consume",
        json=_consume_payload(item_id=1004),
    )

    response = await _call(
        hass, SERVICE_CONSUME_ITEM, {"product_id": 10, "item_id": 1004}
    )

    assert response["consumed_item_id"] == 1004
    assert response["remaining_stock"] == 1
    assert not any(path.startswith("/api/resolve") for path in _paths(aioclient_mock))


async def test_consume_already_consumed_does_not_decrement(
    hass, aioclient_mock, setup_entry
) -> None:
    """An already-consumed item leaves remaining stock unchanged."""
    aioclient_mock.get(_resolve_url("Milk"), json=_resolve_payload())
    aioclient_mock.post(
        f"{BASE_URL}/api/items/1001/consume",
        json=_consume_payload(already_consumed=True),
    )

    response = await _call(hass, SERVICE_CONSUME_ITEM, {"name": "Milk"})

    assert response["remaining_stock"] == 2


@pytest.mark.parametrize(
    "updates",
    [
        {"in_stock_count": 0, "next_item_id": None},
        {"in_stock_count": 1, "next_item_id": None},
    ],
)
async def test_consume_out_of_stock_guard(
    hass, aioclient_mock, setup_entry, updates: dict
) -> None:
    """Out-of-stock targets are rejected before any consume request."""
    payload = _resolve_payload()
    payload["candidates"][0].update(updates)
    aioclient_mock.get(_resolve_url("Milk"), json=payload)

    with pytest.raises(Exception, match="out of stock"):
        await _call(hass, SERVICE_CONSUME_ITEM, {"name": "Milk"})

    assert _mutation_calls(aioclient_mock) == []


async def test_consume_not_found_and_validation(
    hass, aioclient_mock, setup_entry
) -> None:
    """Consume maps missing items and server validation messages."""
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())
    aioclient_mock.post(f"{BASE_URL}/api/items/1001/consume", status=404)

    with pytest.raises(Exception, match="was not found"):
        await _call(hass, SERVICE_CONSUME_ITEM, {"product_id": 10})

    aioclient_mock.post(
        f"{BASE_URL}/api/items/1004/consume",
        status=422,
        json={"error": "item was already opened"},
    )
    with pytest.raises(Exception, match="item was already opened"):
        await _call(hass, SERVICE_CONSUME_ITEM, {"product_id": 10, "item_id": 1004})


async def test_add_item_full_body_and_due_date_conversion(
    hass, aioclient_mock, setup_entry
) -> None:
    """Add converts the validated due date to an ISO date string."""
    aioclient_mock.get(_resolve_url("Milk"), json=_resolve_payload())
    aioclient_mock.post(
        f"{BASE_URL}/api/items",
        status=201,
        json={
            "items": _product_payload()["items"],
            "print_warnings": [],
            "pdf_urls": [],
        },
    )

    response = await _call(
        hass,
        SERVICE_ADD_ITEM,
        {
            "name": "Milk",
            "quantity": 2,
            "location_id": 1,
            "due_on_date": "2026-12-06",
            "notes": "Fridge door",
        },
    )

    body = next(
        call[2] for call in aioclient_mock.mock_calls if call[0].lower() == "post"
    )
    assert body == {
        "product_id": 10,
        "quantity": 2,
        "location_id": 1,
        "due_on_date": "2026-12-06",
        "notes": "Fridge door",
    }
    assert response == {
        "product_id": 10,
        "product_name": "Milk",
        "item_ids": [1001, 1004],
        "created_count": 2,
    }


async def test_add_item_defaults_by_product_id(
    hass, aioclient_mock, setup_entry
) -> None:
    """Defaults send quantity one and omit optional fields."""
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())
    aioclient_mock.post(
        f"{BASE_URL}/api/items",
        status=201,
        json={
            "items": _product_payload()["items"],
            "print_warnings": None,
            "pdf_urls": None,
        },
    )

    response = await _call(hass, SERVICE_ADD_ITEM, {"product_id": 10})

    body = next(
        call[2] for call in aioclient_mock.mock_calls if call[0].lower() == "post"
    )
    assert body == {"product_id": 10, "quantity": 1}
    assert response["created_count"] == 2


async def test_add_item_existing_product_only(
    hass, aioclient_mock, setup_entry
) -> None:
    """Unknown products and no-match names never create products."""
    aioclient_mock.get(f"{BASE_URL}/api/products/999", status=404)
    with pytest.raises(Exception, match="was not found"):
        await _call(hass, SERVICE_ADD_ITEM, {"product_id": 999})

    aioclient_mock.get(
        _resolve_url("Ghost Product"),
        json={
            "query": "Ghost Product",
            "exact_match": False,
            "ambiguous": False,
            "candidates": [],
        },
    )
    with pytest.raises(Exception, match="No itemized product exactly matches"):
        await _call(hass, SERVICE_ADD_ITEM, {"name": "Ghost Product"})

    assert _mutation_calls(aioclient_mock) == []


async def test_add_item_validation_message(hass, aioclient_mock, setup_entry) -> None:
    """A 422 add response becomes an actionable validation error."""
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())
    aioclient_mock.post(
        f"{BASE_URL}/api/items",
        status=422,
        json={"error": "location does not exist"},
    )

    with pytest.raises(Exception, match="location does not exist"):
        await _call(hass, SERVICE_ADD_ITEM, {"product_id": 10})


async def test_shopping_list_add_existing_by_name(
    hass, aioclient_mock, setup_entry
) -> None:
    """Adding an exact existing product pins it by ID."""
    aioclient_mock.get(_resolve_url("Milk"), json=_resolve_payload())
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        json={"item": _shopping_item(), "created": False},
    )

    response = await _call(
        hass, SERVICE_TOGGLE_SHOPPING_LIST, {"name": "Milk", "action": "add"}
    )

    body = next(
        call[2] for call in aioclient_mock.mock_calls if call[0].lower() == "post"
    )
    assert body == {"product_id": 10}
    assert response == {
        "product_id": 10,
        "product_name": "Milk",
        "on_shopping_list": True,
        "still_on_list": True,
        "reason": "manual",
    }


async def test_shopping_list_add_new_product_with_defaults(
    hass, aioclient_mock
) -> None:
    """An explicit add with no candidates creates the trimmed product."""
    entry = _entry(**{CONF_DEFAULT_CATEGORY_ID: 1, CONF_DEFAULT_LOCATION_ID: 2})
    await _setup_entry(hass, aioclient_mock, entry)
    aioclient_mock.get(
        _resolve_url("Oat Milk"),
        json={
            "query": "Oat Milk",
            "exact_match": False,
            "ambiguous": False,
            "candidates": [],
        },
    )
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        status=201,
        json={"item": _shopping_item(product_id=20, name="Oat Milk"), "created": True},
    )

    response = await _call(
        hass,
        SERVICE_TOGGLE_SHOPPING_LIST,
        {"name": "  Oat Milk  ", "action": "add"},
    )

    body = next(
        call[2] for call in aioclient_mock.mock_calls if call[0].lower() == "post"
    )
    assert body == {
        "name": "Oat Milk",
        "category_id": 1,
        "default_location_id": 2,
    }
    assert response["product_id"] == 20
    assert response["product_name"] == "Oat Milk"


async def test_shopping_list_new_product_missing_defaults(
    hass, aioclient_mock, setup_entry
) -> None:
    """A 422 without defaults points the user to the integration options."""
    aioclient_mock.get(
        _resolve_url("Oat Milk"),
        json={
            "query": "Oat Milk",
            "exact_match": False,
            "ambiguous": False,
            "candidates": [],
        },
    )
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        status=422,
        json={"error": "A category is required for new products"},
    )

    with pytest.raises(Exception) as err:
        await _call(
            hass,
            SERVICE_TOGGLE_SHOPPING_LIST,
            {"name": "Oat Milk", "action": "add"},
        )

    message = str(err.value)
    assert "A category is required for new products" in message
    assert "Default Category" in message
    assert "Default Location" in message
    assert "Configure" in message


async def test_shopping_list_toggle_removes_when_on_list(
    hass, aioclient_mock, setup_entry
) -> None:
    """Toggle removes membership when the product is currently listed."""
    payload = _resolve_payload()
    payload["candidates"][0]["on_shopping_list"] = True
    aioclient_mock.get(_resolve_url("Milk"), json=payload)
    aioclient_mock.delete(
        f"{BASE_URL}/api/shopping-list/10",
        json={"ok": True, "still_on_list": False, "reason": None},
    )

    response = await _call(hass, SERVICE_TOGGLE_SHOPPING_LIST, {"name": "Milk"})

    assert response["on_shopping_list"] is False
    assert response["still_on_list"] is False
    assert response["reason"] is None


async def test_shopping_list_toggle_adds_when_off_list(
    hass, aioclient_mock, setup_entry
) -> None:
    """Toggle adds membership when the product is currently off the list."""
    payload = _resolve_payload()
    payload["candidates"][0]["on_shopping_list"] = False
    aioclient_mock.get(_resolve_url("Milk"), json=payload)
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        json={"item": _shopping_item(), "created": False},
    )

    response = await _call(hass, SERVICE_TOGGLE_SHOPPING_LIST, {"name": "Milk"})

    assert response["on_shopping_list"] is True


async def test_shopping_list_direct_product_id(
    hass, aioclient_mock, setup_entry
) -> None:
    """A direct product target uses its current membership."""
    product = _product_payload()
    product["product"]["on_shopping_list"] = False
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=product)
    aioclient_mock.post(
        f"{BASE_URL}/api/shopping-list",
        json={"item": _shopping_item(), "created": False},
    )

    response = await _call(hass, SERVICE_TOGGLE_SHOPPING_LIST, {"product_id": 10})

    body = next(
        call[2] for call in aioclient_mock.mock_calls if call[0].lower() == "post"
    )
    assert body == {"product_id": 10}
    assert response["still_on_list"] is True


async def test_shopping_list_removal_keeps_low_stock(
    hass, aioclient_mock, setup_entry
) -> None:
    """Removal reports low-stock membership that survives."""
    aioclient_mock.get(_resolve_url("Milk"), json=_resolve_payload())
    aioclient_mock.delete(
        f"{BASE_URL}/api/shopping-list/10",
        json={"ok": True, "still_on_list": True, "reason": "low_stock"},
    )

    response = await _call(
        hass, SERVICE_TOGGLE_SHOPPING_LIST, {"name": "Milk", "action": "remove"}
    )

    assert response == {
        "product_id": 10,
        "product_name": "Milk",
        "on_shopping_list": True,
        "still_on_list": True,
        "reason": "low_stock",
    }


@pytest.mark.parametrize(
    ("capability", "data", "message"),
    [
        ("shopping_list.read", {"product_id": 10}, "shopping_list.read"),
        ("shopping_list.add", {"product_id": 10, "action": "add"}, "shopping_list.add"),
        (
            "shopping_list.remove",
            {"product_id": 10, "action": "remove"},
            "shopping_list.remove",
        ),
    ],
)
async def test_shopping_list_capability_guards(
    hass,
    aioclient_mock,
    mock_config_entry,
    capability: str,
    data: dict,
    message: str,
) -> None:
    """Shopping-list actions require their read and mutation capabilities."""
    await _setup_entry(
        hass, aioclient_mock, mock_config_entry, capabilities={capability: False}
    )
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())

    with pytest.raises(Exception, match=message):
        await _call(hass, SERVICE_TOGGLE_SHOPPING_LIST, data)

    assert _mutation_calls(aioclient_mock) == []


async def test_print_product_label_by_name(
    hass, aioclient_mock, setup_entry, monkeypatch
) -> None:
    """Product labels print without stock mutations or refreshes."""
    refresh = AsyncMock()
    monkeypatch.setattr(setup_entry.runtime_data.coordinator, "async_refresh", refresh)
    aioclient_mock.get(_resolve_url("Milk"), json=_resolve_payload())
    aioclient_mock.post(
        f"{BASE_URL}/api/products/10/print-label",
        json={
            "ok": True,
            "print_warnings": ["Printer offline"],
            "pdf_urls": ["https://itemized.example.com/p.pdf"],
        },
    )

    response = await _call(hass, SERVICE_PRINT_LABEL, {"name": "Milk"})

    assert response == {
        "product_id": 10,
        "product_name": "Milk",
        "print_warnings": ["Printer offline"],
        "pdf_urls": ["https://itemized.example.com/p.pdf"],
    }
    refresh.assert_not_called()
    assert _mutation_calls(aioclient_mock) == [
        call
        for call in aioclient_mock.mock_calls
        if str(call[1]).endswith("/api/products/10/print-label")
    ]


async def test_print_item_label_by_product_id(
    hass, aioclient_mock, setup_entry
) -> None:
    """An explicit item ID selects the item print endpoint."""
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())
    aioclient_mock.post(
        f"{BASE_URL}/api/items/1001/print-label",
        json={"ok": True, "print_warnings": None, "pdf_urls": []},
    )

    response = await _call(
        hass, SERVICE_PRINT_LABEL, {"product_id": 10, "item_id": 1001}
    )

    assert response == {
        "product_id": 10,
        "product_name": "Milk",
        "print_warnings": [],
        "pdf_urls": [],
        "item_id": 1001,
    }
    paths = _paths(aioclient_mock)
    assert "/api/items/1001/print-label" in paths
    assert "/api/products/10/print-label" not in paths


async def test_print_and_resolve_do_not_refresh(
    hass, aioclient_mock, setup_entry, monkeypatch
) -> None:
    """Read-only actions never start coordinator refreshes."""
    refresh = AsyncMock()
    monkeypatch.setattr(setup_entry.runtime_data.coordinator, "async_refresh", refresh)
    monkeypatch.setattr(
        setup_entry.runtime_data.shopping_list_coordinator, "async_refresh", refresh
    )
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())
    aioclient_mock.post(
        f"{BASE_URL}/api/products/10/print-label",
        json={"ok": True, "print_warnings": [], "pdf_urls": []},
    )

    await _call(hass, SERVICE_PRINT_LABEL, {"product_id": 10})

    refresh.assert_not_called()
    assert not any(
        str(call[1]).endswith(("/consume", "/api/items"))
        for call in aioclient_mock.mock_calls
        if call[0].lower() == "post"
    )


async def test_print_api_error_is_home_assistant_error(
    hass, aioclient_mock, setup_entry
) -> None:
    """Print API failures become Home Assistant errors without success data."""
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())
    aioclient_mock.post(f"{BASE_URL}/api/products/10/print-label", status=500)

    with pytest.raises(Exception, match="unexpected response"):
        await _call(hass, SERVICE_PRINT_LABEL, {"product_id": 10})


def _resolve_result(on_shopping_list: bool = False) -> ItemizedResolveResult:
    candidate = ItemizedResolveCandidate(
        product_id=10,
        name="Milk",
        match_type="exact",
        in_stock_count=2,
        next_item_id=1001,
        next_due_on_date="2026-12-02",
        on_shopping_list=on_shopping_list,
        manually_added_to_shopping_list=False,
        low_stock=False,
        low_stock_amount=None,
        minimum_value=1,
        category_id=2,
        category_name="Dairy",
        default_location_id=1,
        default_location_name="Kitchen",
    )
    return ItemizedResolveResult(
        query="Milk", exact_match=True, ambiguous=False, candidates=(candidate,)
    )


async def test_consume_refreshes_concurrently_and_returns_after(
    hass, setup_entry, monkeypatch
) -> None:
    """Both available refreshes must start before either may finish."""
    runtime = setup_entry.runtime_data
    started: list[str] = []
    both_started = asyncio.Event()
    release = asyncio.Event()

    async def refresh() -> None:
        started.append("refresh")
        if len(started) == 2:
            both_started.set()
        await release.wait()

    monkeypatch.setattr(runtime.coordinator, "async_refresh", refresh)
    monkeypatch.setattr(runtime.shopping_list_coordinator, "async_refresh", refresh)
    monkeypatch.setattr(
        runtime.client,
        "async_resolve_product",
        AsyncMock(return_value=_resolve_result()),
    )
    monkeypatch.setattr(
        runtime.client,
        "async_consume_item",
        AsyncMock(return_value=ItemizedConsumeResult(1001, False)),
    )

    task = asyncio.create_task(_call(hass, SERVICE_CONSUME_ITEM, {"name": "Milk"}))
    await asyncio.wait_for(both_started.wait(), 1)
    assert not task.done()

    release.set()
    response = await asyncio.wait_for(task, 1)

    assert response["remaining_stock"] == 1
    assert len(started) == 2


async def test_summary_only_refresh_without_shopping_list(
    hass, aioclient_mock, mock_config_entry, monkeypatch
) -> None:
    """An entry without a shopping-list coordinator refreshes summary once."""
    await _setup_entry(
        hass,
        aioclient_mock,
        mock_config_entry,
        capabilities={"shopping_list.read": False},
    )
    runtime = mock_config_entry.runtime_data
    assert runtime.shopping_list_coordinator is None

    refresh = AsyncMock()
    monkeypatch.setattr(runtime.coordinator, "async_refresh", refresh)
    monkeypatch.setattr(
        runtime.client,
        "async_resolve_product",
        AsyncMock(return_value=_resolve_result()),
    )
    monkeypatch.setattr(
        runtime.client,
        "async_consume_item",
        AsyncMock(return_value=ItemizedConsumeResult(1001, False)),
    )

    await _call(hass, SERVICE_CONSUME_ITEM, {"name": "Milk"})

    refresh.assert_awaited_once()


async def test_failed_mutation_does_not_refresh(hass, setup_entry, monkeypatch) -> None:
    """A failed client mutation never refreshes coordinators."""
    runtime = setup_entry.runtime_data
    refresh = AsyncMock()
    monkeypatch.setattr(runtime.coordinator, "async_refresh", refresh)
    monkeypatch.setattr(runtime.shopping_list_coordinator, "async_refresh", refresh)
    monkeypatch.setattr(
        runtime.client,
        "async_resolve_product",
        AsyncMock(return_value=_resolve_result()),
    )
    monkeypatch.setattr(
        runtime.client,
        "async_consume_item",
        AsyncMock(side_effect=ItemizedApiError("boom")),
    )

    with pytest.raises(HomeAssistantError):
        await _call(hass, SERVICE_CONSUME_ITEM, {"name": "Milk"})

    refresh.assert_not_called()


async def test_add_item_refreshes_concurrently(hass, setup_entry, monkeypatch) -> None:
    """Add-item uses the shared concurrent refresh helper."""
    runtime = setup_entry.runtime_data
    started: list[str] = []
    both_started = asyncio.Event()
    release = asyncio.Event()

    async def refresh() -> None:
        started.append("refresh")
        if len(started) == 2:
            both_started.set()
        await release.wait()

    monkeypatch.setattr(runtime.coordinator, "async_refresh", refresh)
    monkeypatch.setattr(runtime.shopping_list_coordinator, "async_refresh", refresh)
    monkeypatch.setattr(
        runtime.client,
        "async_resolve_product",
        AsyncMock(return_value=_resolve_result()),
    )
    monkeypatch.setattr(
        runtime.client,
        "async_add_item",
        AsyncMock(return_value=ItemizedAddItemsResult((1001,))),
    )

    task = asyncio.create_task(_call(hass, SERVICE_ADD_ITEM, {"name": "Milk"}))
    await asyncio.wait_for(both_started.wait(), 1)
    assert not task.done()
    release.set()
    response = await asyncio.wait_for(task, 1)

    assert response["created_count"] == 1


async def test_shopping_list_refreshes_concurrently(
    hass, setup_entry, monkeypatch
) -> None:
    """Shopping-list mutations use the shared concurrent refresh helper."""
    runtime = setup_entry.runtime_data
    started: list[str] = []
    both_started = asyncio.Event()
    release = asyncio.Event()

    async def refresh() -> None:
        started.append("refresh")
        if len(started) == 2:
            both_started.set()
        await release.wait()

    monkeypatch.setattr(runtime.coordinator, "async_refresh", refresh)
    monkeypatch.setattr(runtime.shopping_list_coordinator, "async_refresh", refresh)
    monkeypatch.setattr(
        runtime.client,
        "async_resolve_product",
        AsyncMock(return_value=_resolve_result(on_shopping_list=True)),
    )
    monkeypatch.setattr(
        runtime.client,
        "async_delete_shopping_list_item",
        AsyncMock(return_value=ItemizedShoppingListRemoval(False, None)),
    )

    task = asyncio.create_task(
        _call(hass, SERVICE_TOGGLE_SHOPPING_LIST, {"name": "Milk"})
    )
    await asyncio.wait_for(both_started.wait(), 1)
    assert not task.done()
    release.set()
    response = await asyncio.wait_for(task, 1)

    assert response["still_on_list"] is False


async def test_print_never_refreshes_with_shared_helper(
    hass, setup_entry, monkeypatch
) -> None:
    """Printing does not use the mutation refresh helper."""
    runtime = setup_entry.runtime_data
    refresh = AsyncMock()
    monkeypatch.setattr(runtime.coordinator, "async_refresh", refresh)
    monkeypatch.setattr(runtime.shopping_list_coordinator, "async_refresh", refresh)
    monkeypatch.setattr(
        runtime.client,
        "async_resolve_product",
        AsyncMock(return_value=_resolve_result()),
    )
    monkeypatch.setattr(
        runtime.client,
        "async_print_product_label",
        AsyncMock(return_value=ItemizedPrintResult(True, (), ())),
    )

    await _call(hass, SERVICE_PRINT_LABEL, {"name": "Milk"})

    refresh.assert_not_called()


async def test_snooze_single_item_by_name_defaults_to_7_days_and_refreshes(
    hass, aioclient_mock, setup_entry, monkeypatch
) -> None:
    """Snoozing by name defaults to 7 days and next_item_id and refreshes."""
    from datetime import date, timedelta

    from homeassistant.util import dt as dt_util

    fixed_now = dt_util.as_local(dt_util.parse_datetime("2026-12-05T10:00:00Z"))
    monkeypatch.setattr(dt_util, "now", lambda: fixed_now)
    expected_due = (date(2026, 12, 5) + timedelta(days=7)).isoformat()

    aioclient_mock.get(_resolve_url("Milk"), json=_resolve_payload())
    aioclient_mock.patch(
        f"{BASE_URL}/api/items/1001",
        json={
            "item": {
                "id": 1001,
                "product_id": 10,
                "product_name": "Milk",
                "location_name": "Kitchen > Fridge",
                "due_on_date": expected_due,
                "consumed_on_date": None,
            }
        },
    )

    response = await _call(hass, SERVICE_SNOOZE_ITEM, {"name": "Milk"})

    assert response == {
        "product_id": 10,
        "product_name": "Milk",
        "snoozed_item_ids": [1001],
        "due_on_date": expected_due,
        "updated_count": 1,
    }
    patch_call = next(
        call for call in aioclient_mock.mock_calls if call[0].lower() == "patch"
    )
    assert str(patch_call[1]) == f"{BASE_URL}/api/items/1001"
    assert patch_call[2] == {"due_on_date": expected_due}
    assert "/api/summary" in _paths(aioclient_mock)
    assert "/api/shopping-list" in _paths(aioclient_mock)


async def test_snooze_explicit_item_by_product_id_and_custom_days(
    hass, aioclient_mock, setup_entry, monkeypatch
) -> None:
    """Snoozing by product_id with explicit item_id and days patches that item."""
    from homeassistant.util import dt as dt_util

    monkeypatch.setattr(
        dt_util,
        "now",
        lambda: dt_util.as_local(dt_util.parse_datetime("2026-12-05T10:00:00Z")),
    )
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())
    aioclient_mock.patch(
        f"{BASE_URL}/api/items/1004",
        json={
            "item": {
                "id": 1004,
                "product_id": 10,
                "product_name": "Milk",
                "due_on_date": "2026-12-19",
                "consumed_on_date": None,
            }
        },
    )

    response = await _call(
        hass,
        SERVICE_SNOOZE_ITEM,
        {"product_id": 10, "item_id": 1004, "days": 14},
    )

    assert response == {
        "product_id": 10,
        "product_name": "Milk",
        "snoozed_item_ids": [1004],
        "due_on_date": "2026-12-19",
        "updated_count": 1,
    }


async def test_snooze_all_overdue_patches_every_overdue_unit_and_refreshes_concurrently(
    hass, aioclient_mock, setup_entry, monkeypatch
) -> None:
    """all_overdue patches every overdue item for the product and refreshes."""
    from urllib.parse import urlencode

    from homeassistant.util import dt as dt_util

    monkeypatch.setattr(
        dt_util,
        "now",
        lambda: dt_util.as_local(dt_util.parse_datetime("2026-12-05T10:00:00Z")),
    )
    runtime = setup_entry.runtime_data
    started: list[str] = []
    both_started = asyncio.Event()
    release = asyncio.Event()

    async def refresh() -> None:
        started.append("refresh")
        if len(started) == 2:
            both_started.set()
        await release.wait()

    monkeypatch.setattr(runtime.coordinator, "async_refresh", refresh)
    monkeypatch.setattr(runtime.shopping_list_coordinator, "async_refresh", refresh)

    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())
    query = urlencode(
        {"status": "in_stock", "due_before": "2026-12-04", "product_id": 10}
    )
    aioclient_mock.get(
        f"{BASE_URL}/api/items?{query}",
        json={
            "items": [
                {
                    "id": 1001,
                    "product_id": 10,
                    "product_name": "Milk",
                    "status": "in_stock",
                    "due_on_date": "2026-12-01",
                },
                {
                    "id": 1004,
                    "product_id": 10,
                    "product_name": "Milk",
                    "status": "in_stock",
                    "due_on_date": "2026-12-03",
                },
                {
                    "id": 2001,
                    "product_id": 99,
                    "product_name": "Other",
                    "status": "in_stock",
                    "due_on_date": "2026-12-01",
                },
            ]
        },
    )
    for item_id in (1001, 1004):
        aioclient_mock.patch(
            f"{BASE_URL}/api/items/{item_id}",
            json={
                "item": {
                    "id": item_id,
                    "product_id": 10,
                    "product_name": "Milk",
                    "due_on_date": "2026-12-12",
                    "consumed_on_date": None,
                }
            },
        )

    task = asyncio.create_task(
        _call(
            hass,
            SERVICE_SNOOZE_ITEM,
            {"product_id": 10, "days": 7, "all_overdue": True},
        )
    )
    await asyncio.wait_for(both_started.wait(), 1)
    assert not task.done()
    release.set()
    response = await asyncio.wait_for(task, 1)

    assert response == {
        "product_id": 10,
        "product_name": "Milk",
        "snoozed_item_ids": [1001, 1004],
        "due_on_date": "2026-12-12",
        "updated_count": 2,
    }
    assert len(started) == 2


async def test_snooze_all_overdue_rejects_when_none_overdue(
    hass, aioclient_mock, setup_entry, monkeypatch
) -> None:
    """all_overdue fails with ServiceValidationError when no overdue units exist."""
    from urllib.parse import urlencode

    from homeassistant.util import dt as dt_util

    monkeypatch.setattr(
        dt_util,
        "now",
        lambda: dt_util.as_local(dt_util.parse_datetime("2026-12-05T10:00:00Z")),
    )
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())
    query = urlencode(
        {"status": "in_stock", "due_before": "2026-12-04", "product_id": 10}
    )
    aioclient_mock.get(f"{BASE_URL}/api/items?{query}", json={"items": []})

    with pytest.raises(Exception, match="no overdue items"):
        await _call(
            hass,
            SERVICE_SNOOZE_ITEM,
            {"product_id": 10, "all_overdue": True},
        )

    assert _mutation_calls(aioclient_mock) == []


async def test_snooze_all_overdue_requires_items_list_capability(
    hass, aioclient_mock, mock_config_entry
) -> None:
    """all_overdue fails cleanly when items.list capability is unavailable."""
    await _setup_entry(
        hass,
        aioclient_mock,
        mock_config_entry,
        capabilities={"items.list": False},
    )
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=_product_payload())

    with pytest.raises(Exception, match="items.list"):
        await _call(
            hass,
            SERVICE_SNOOZE_ITEM,
            {"product_id": 10, "all_overdue": True},
        )

    assert _mutation_calls(aioclient_mock) == []


@pytest.mark.parametrize(
    "data",
    [
        {"product_id": 10},
        {"product_id": 10, "item_id": 9999},
    ],
)
async def test_snooze_out_of_stock_or_non_instock_item_rejected_before_patch(
    hass, aioclient_mock, setup_entry, data: dict
) -> None:
    """Out-of-stock products or non-instock item_id are rejected before PATCH."""
    payload = _product_payload()
    if "item_id" not in data:
        payload["product"]["in_stock_count"] = 0
        payload["items"] = []
    aioclient_mock.get(f"{BASE_URL}/api/products/10", json=payload)

    with pytest.raises(Exception, match="out of stock"):
        await _call(hass, SERVICE_SNOOZE_ITEM, data)

    assert _mutation_calls(aioclient_mock) == []


async def test_snooze_without_response_returns_none(
    hass, aioclient_mock, setup_entry
) -> None:
    """Calling snooze_item without return_response succeeds and returns None."""
    aioclient_mock.get(_resolve_url("Milk"), json=_resolve_payload())
    aioclient_mock.patch(
        f"{BASE_URL}/api/items/1001",
        json={
            "item": {
                "id": 1001,
                "product_id": 10,
                "product_name": "Milk",
                "due_on_date": "2026-12-12",
                "consumed_on_date": None,
            }
        },
    )

    result = await _call(hass, SERVICE_SNOOZE_ITEM, {"name": "Milk"}, response=False)

    assert result is None
