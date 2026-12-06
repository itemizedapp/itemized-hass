"""Native Home Assistant actions for the itemized integration."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any, NoReturn, TypeVar

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_CONFIG_ENTRY_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .api import (
    ItemizedApiError,
    ItemizedAuthError,
    ItemizedConnectionError,
    ItemizedNotFoundError,
    ItemizedValidationError,
)
from .const import (
    CAPABILITY_ITEMS_LIST,
    CAPABILITY_PRODUCTS_RESOLVE,
    CAPABILITY_SHOPPING_LIST_ADD,
    CAPABILITY_SHOPPING_LIST_READ,
    CAPABILITY_SHOPPING_LIST_REMOVE,
    CONF_DEFAULT_CATEGORY_ID,
    CONF_DEFAULT_LOCATION_ID,
    DOMAIN,
)
from .models import (
    ItemizedProductDetails,
    ItemizedResolveCandidate,
    ItemizedResolveResult,
    ItemizedShoppingListItem,
)

if TYPE_CHECKING:
    from . import ItemizedConfigEntry, ItemizedRuntimeData

SERVICE_RESOLVE_PRODUCT = "resolve_product"
SERVICE_CONSUME_ITEM = "consume_item"
SERVICE_ADD_ITEM = "add_item"
SERVICE_SNOOZE_ITEM = "snooze_item"
SERVICE_TOGGLE_SHOPPING_LIST = "toggle_shopping_list"
SERVICE_PRINT_LABEL = "print_label"

SERVICES: tuple[str, ...] = (
    SERVICE_RESOLVE_PRODUCT,
    SERVICE_CONSUME_ITEM,
    SERVICE_ADD_ITEM,
    SERVICE_SNOOZE_ITEM,
    SERVICE_TOGGLE_SHOPPING_LIST,
    SERVICE_PRINT_LABEL,
)

POSITIVE_ID = vol.All(cv.positive_int, vol.Range(min=1))
LIMIT = vol.All(cv.positive_int, vol.Range(min=1, max=50))
QUANTITY = vol.All(cv.positive_int, vol.Range(min=1, max=500))
SNOOZE_DAYS = vol.All(cv.positive_int, vol.Range(min=1, max=365))
SHOPPING_LIST_ACTIONS = ("add", "remove", "toggle")


def _trimmed_nonblank(value: str) -> str:
    """Trim a string and reject an empty result."""
    trimmed = value.strip()
    if not trimmed:
        raise vol.Invalid("must not be blank")
    return trimmed


def _target_fields() -> dict[Any, Any]:
    """Return the shared product-target schema fields."""
    return {
        vol.Optional("name"): cv.string,
        vol.Optional("product_id"): POSITIVE_ID,
    }


SCHEMA_RESOLVE_PRODUCT = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required("query"): vol.All(cv.string, _trimmed_nonblank),
        vol.Optional("limit", default=10): LIMIT,
    }
)

SCHEMA_CONSUME_ITEM = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        **_target_fields(),
        vol.Optional("item_id"): POSITIVE_ID,
    }
)

SCHEMA_ADD_ITEM = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        **_target_fields(),
        vol.Optional("quantity", default=1): QUANTITY,
        vol.Optional("location_id"): POSITIVE_ID,
        vol.Optional("due_on_date"): cv.date,
        vol.Optional("notes"): cv.string,
    }
)

SCHEMA_TOGGLE_SHOPPING_LIST = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        **_target_fields(),
        vol.Optional("action", default="toggle"): vol.In(SHOPPING_LIST_ACTIONS),
    }
)

SCHEMA_PRINT_LABEL = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        **_target_fields(),
        vol.Optional("item_id"): POSITIVE_ID,
    }
)

SCHEMA_SNOOZE_ITEM = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        **_target_fields(),
        vol.Optional("item_id"): POSITIVE_ID,
        vol.Optional("days", default=7): SNOOZE_DAYS,
        vol.Optional("all_overdue", default=False): cv.boolean,
    }
)


@dataclass(frozen=True, slots=True)
class _ProductTarget:
    """The shared target fields used by product actions."""

    product_id: int
    name: str
    in_stock_count: int
    next_item_id: int | None
    on_shopping_list: bool
    in_stock_item_ids: tuple[int, ...] | None = None


_T = TypeVar("_T")


def _validation_error(key: str, **placeholders: Any) -> ServiceValidationError:
    """Build a translated service validation error."""
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={
            name: str(value) for name, value in placeholders.items()
        },
    )


def _home_assistant_error(key: str, **placeholders: Any) -> HomeAssistantError:
    """Build a translated Home Assistant error."""
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={
            name: str(value) for name, value in placeholders.items()
        },
    )


def _raise_api_error(err: Exception) -> NoReturn:
    """Map a client error to a translated service error."""
    if isinstance(err, ItemizedNotFoundError):
        raise _validation_error("not_found") from err
    if isinstance(err, ItemizedValidationError):
        raise _validation_error("api_validation_error", error=err) from err
    if isinstance(err, ItemizedAuthError):
        raise _home_assistant_error("auth_error") from err
    if isinstance(err, ItemizedConnectionError):
        raise _home_assistant_error("connection_error") from err
    raise _home_assistant_error("api_error") from err


async def _async_client_call(awaitable: Any) -> Any:
    """Run a client call and translate its failures."""
    try:
        return await awaitable
    except (
        ItemizedApiError,
        ItemizedAuthError,
        ItemizedConnectionError,
    ) as err:
        _raise_api_error(err)


def _entry_for_call(hass: HomeAssistant, call: ServiceCall) -> ItemizedConfigEntry:
    """Select a loaded itemized config entry for a service call."""
    requested = call.data.get(ATTR_CONFIG_ENTRY_ID)
    if requested is not None:
        entry = hass.config_entries.async_get_entry(requested)
        if entry is None or entry.domain != DOMAIN:
            raise _validation_error("unknown_entry")
        if entry.state is not ConfigEntryState.LOADED or entry.runtime_data is None:
            raise _validation_error("entry_not_loaded")
        return entry

    loaded = [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED and entry.runtime_data is not None
    ]
    if not loaded:
        raise _validation_error("no_entry")
    if len(loaded) > 1:
        raise _validation_error("multiple_entries")
    return loaded[0]


def _runtime(entry: ItemizedConfigEntry) -> ItemizedRuntimeData:
    """Return initialized runtime data for a loaded entry."""
    runtime = entry.runtime_data
    if runtime is None:
        raise _validation_error("entry_not_loaded")
    return runtime


def _require_capability(runtime: ItemizedRuntimeData, capability: str) -> None:
    """Reject an action when the server does not advertise a capability."""
    if not runtime.integration.capabilities.get(capability, False):
        raise _validation_error("capability_unavailable", capability=capability)


def _target_from_candidate(candidate: ItemizedResolveCandidate) -> _ProductTarget:
    return _ProductTarget(
        product_id=candidate.product_id,
        name=candidate.name,
        in_stock_count=candidate.in_stock_count,
        next_item_id=candidate.next_item_id,
        on_shopping_list=candidate.on_shopping_list,
    )


def _target_from_details(details: ItemizedProductDetails) -> _ProductTarget:
    return _ProductTarget(
        product_id=details.product_id,
        name=details.name,
        in_stock_count=details.in_stock_count,
        next_item_id=details.next_item_id,
        on_shopping_list=details.on_shopping_list,
        in_stock_item_ids=details.in_stock_item_ids,
    )


def _target_request(data: dict[str, Any]) -> tuple[str, int | None]:
    """Return the trimmed name and product ID supplied for a target."""
    name = str(data.get("name") or "").strip()
    product_id = data.get("product_id")
    if name and product_id is not None:
        raise _validation_error("target_conflict")
    if not name and product_id is None:
        raise _validation_error("target_required")
    return name, product_id


def _strict_target(result: ItemizedResolveResult, name: str) -> _ProductTarget:
    """Require one unambiguous exact resolution candidate."""
    if not result.candidates:
        raise _validation_error("no_match", name=name)
    top = result.candidates[0]
    if not result.exact_match or top.match_type != "exact":
        raise _validation_error("not_exact", name=name)
    if result.ambiguous:
        raise _validation_error("ambiguous", name=name)
    return _target_from_candidate(top)


async def _async_resolve_name(
    runtime: ItemizedRuntimeData, name: str
) -> ItemizedResolveResult:
    """Resolve a product name, requiring the resolution capability."""
    _require_capability(runtime, CAPABILITY_PRODUCTS_RESOLVE)
    return await _async_client_call(runtime.client.async_resolve_product(name))


async def _async_product_target(
    runtime: ItemizedRuntimeData, data: dict[str, Any]
) -> _ProductTarget:
    """Resolve an action's name or product ID into one safe target."""
    name, product_id = _target_request(data)
    if product_id is not None:
        details = await _async_client_call(runtime.client.async_get_product(product_id))
        return _target_from_details(details)
    result = await _async_resolve_name(runtime, name)
    return _strict_target(result, name)


async def _async_refresh(runtime: ItemizedRuntimeData) -> None:
    """Refresh summary and available shopping-list data concurrently."""
    refreshes = [runtime.coordinator.async_refresh()]
    if runtime.shopping_list_coordinator is not None:
        refreshes.append(runtime.shopping_list_coordinator.async_refresh())
    await asyncio.gather(*refreshes)


def _response(call: ServiceCall, payload: dict[str, Any]) -> ServiceResponse | None:
    """Return a response only when the caller requested one."""
    return payload if call.return_response else None


def _candidate_dict(candidate: ItemizedResolveCandidate) -> dict[str, Any]:
    """Convert a resolve candidate to JSON-safe response data."""
    return {
        "product_id": candidate.product_id,
        "name": candidate.name,
        "match_type": candidate.match_type,
        "in_stock_count": candidate.in_stock_count,
        "next_item_id": candidate.next_item_id,
        "next_due_on_date": candidate.next_due_on_date,
        "on_shopping_list": candidate.on_shopping_list,
        "manually_added_to_shopping_list": (candidate.manually_added_to_shopping_list),
        "low_stock": candidate.low_stock,
        "low_stock_amount": candidate.low_stock_amount,
        "minimum_value": candidate.minimum_value,
        "category_id": candidate.category_id,
        "category_name": candidate.category_name,
        "default_location_id": candidate.default_location_id,
        "default_location_name": candidate.default_location_name,
    }


async def _handle_resolve_product(call: ServiceCall) -> ServiceResponse | None:
    """Resolve a product name without mutating inventory."""
    entry = _entry_for_call(call.hass, call)
    runtime = _runtime(entry)
    _require_capability(runtime, CAPABILITY_PRODUCTS_RESOLVE)
    query = call.data["query"]
    limit = call.data.get("limit", 10)

    result = await _async_client_call(
        runtime.client.async_resolve_product(query, limit)
    )
    payload = {
        "query": result.query,
        "exact_match": result.exact_match,
        "ambiguous": result.ambiguous,
        "candidates": [_candidate_dict(candidate) for candidate in result.candidates],
    }
    return _response(call, payload)


async def _handle_consume_item(call: ServiceCall) -> ServiceResponse | None:
    """Consume an explicit item or the target's next item."""
    entry = _entry_for_call(call.hass, call)
    runtime = _runtime(entry)
    target = await _async_product_target(runtime, call.data)

    if target.in_stock_count == 0 or target.next_item_id is None:
        raise _validation_error("out_of_stock", name=target.name)

    item_id = call.data.get("item_id") or target.next_item_id
    result = await _async_client_call(runtime.client.async_consume_item(item_id))
    remaining_stock = target.in_stock_count - (0 if result.already_consumed else 1)
    await _async_refresh(runtime)

    payload = {
        "product_id": target.product_id,
        "product_name": target.name,
        "consumed_item_id": result.item_id,
        "remaining_stock": remaining_stock,
    }
    return _response(call, payload)


async def _handle_add_item(call: ServiceCall) -> ServiceResponse | None:
    """Add stock to an exactly targeted product."""
    entry = _entry_for_call(call.hass, call)
    runtime = _runtime(entry)
    target = await _async_product_target(runtime, call.data)

    due_on_date = call.data.get("due_on_date")
    if due_on_date is not None and not isinstance(due_on_date, str):
        due_on_date = due_on_date.isoformat()

    result = await _async_client_call(
        runtime.client.async_add_item(
            target.product_id,
            quantity=call.data.get("quantity", 1),
            location_id=call.data.get("location_id"),
            due_on_date=due_on_date,
            notes=call.data.get("notes"),
        )
    )
    await _async_refresh(runtime)

    payload = {
        "product_id": target.product_id,
        "product_name": target.name,
        "item_ids": list(result.item_ids),
        "created_count": len(result.item_ids),
    }
    return _response(call, payload)


def _effective_shopping_action(action: str, on_shopping_list: bool) -> str:
    """Return add or remove for an explicit action or a toggle."""
    if action == "toggle":
        return "remove" if on_shopping_list else "add"
    return action


def _shopping_response_from_item(
    item: ItemizedShoppingListItem,
) -> dict[str, Any]:
    """Build a membership response from a shopping-list mutation item."""
    return {
        "product_id": item.id,
        "product_name": item.name,
        "on_shopping_list": item.on_shopping_list,
        "still_on_list": item.on_shopping_list,
        "reason": item.reason,
    }


async def _async_shopping_list_existing(
    runtime: ItemizedRuntimeData,
    target: _ProductTarget,
    *,
    action: str,
) -> dict[str, Any]:
    """Add or remove an existing product by product ID."""
    if action == "add":
        item = await _async_client_call(
            runtime.client.async_pin_shopping_list_product(target.product_id)
        )
        return _shopping_response_from_item(item)

    removal = await _async_client_call(
        runtime.client.async_delete_shopping_list_item(target.product_id)
    )
    return {
        "product_id": target.product_id,
        "product_name": target.name,
        "on_shopping_list": removal.still_on_list,
        "still_on_list": removal.still_on_list,
        "reason": removal.reason,
    }


async def _handle_toggle_shopping_list(call: ServiceCall) -> ServiceResponse | None:
    """Add, remove, or toggle a product's shopping-list membership."""
    entry = _entry_for_call(call.hass, call)
    runtime = _runtime(entry)
    _require_capability(runtime, CAPABILITY_SHOPPING_LIST_READ)

    action = call.data.get("action", "toggle")
    name, product_id = _target_request(call.data)

    if product_id is not None:
        details = await _async_client_call(runtime.client.async_get_product(product_id))
        target = _target_from_details(details)
        effective = _effective_shopping_action(action, target.on_shopping_list)
        _require_capability(
            runtime,
            CAPABILITY_SHOPPING_LIST_ADD
            if effective == "add"
            else CAPABILITY_SHOPPING_LIST_REMOVE,
        )
        payload = await _async_shopping_list_existing(runtime, target, action=effective)
        await _async_refresh(runtime)
        return _response(call, payload)

    result = await _async_resolve_name(runtime, name)
    if result.candidates:
        target = _strict_target(result, name)
        effective = _effective_shopping_action(action, target.on_shopping_list)
        _require_capability(
            runtime,
            CAPABILITY_SHOPPING_LIST_ADD
            if effective == "add"
            else CAPABILITY_SHOPPING_LIST_REMOVE,
        )
        payload = await _async_shopping_list_existing(runtime, target, action=effective)
        await _async_refresh(runtime)
        return _response(call, payload)

    if action != "add":
        raise _validation_error("no_match", name=name)

    _require_capability(runtime, CAPABILITY_SHOPPING_LIST_ADD)
    try:
        item = await runtime.client.async_add_shopping_list_item(
            name,
            category_id=entry.options.get(CONF_DEFAULT_CATEGORY_ID),
            default_location_id=entry.options.get(CONF_DEFAULT_LOCATION_ID),
        )
    except ItemizedValidationError as err:
        raise _validation_error(
            "shopping_list_defaults_required", name=name, error=err
        ) from err
    except (
        ItemizedApiError,
        ItemizedAuthError,
        ItemizedConnectionError,
    ) as err:
        _raise_api_error(err)

    await _async_refresh(runtime)
    return _response(call, _shopping_response_from_item(item))


async def _handle_print_label(call: ServiceCall) -> ServiceResponse | None:
    """Print a product or item label without mutating inventory."""
    entry = _entry_for_call(call.hass, call)
    runtime = _runtime(entry)
    target = await _async_product_target(runtime, call.data)

    item_id = call.data.get("item_id")
    if item_id is not None:
        result = await _async_client_call(
            runtime.client.async_print_item_label(item_id)
        )
    else:
        result = await _async_client_call(
            runtime.client.async_print_product_label(target.product_id)
        )

    payload: dict[str, Any] = {
        "product_id": target.product_id,
        "product_name": target.name,
        "print_warnings": list(result.print_warnings),
        "pdf_urls": list(result.pdf_urls),
    }
    if item_id is not None:
        payload["item_id"] = item_id
    return _response(call, payload)


async def _handle_snooze_item(call: ServiceCall) -> ServiceResponse | None:
    """Advance the due date for one item or all overdue units of a product."""
    entry = _entry_for_call(call.hass, call)
    runtime = _runtime(entry)
    target = await _async_product_target(runtime, call.data)

    days = int(call.data.get("days", 7))
    all_overdue = bool(call.data.get("all_overdue", False))
    today = dt_util.now().date()
    today_iso = today.isoformat()
    new_due_date = (today + timedelta(days=days)).isoformat()

    snoozed_item_ids: list[int] = []
    if all_overdue:
        _require_capability(runtime, CAPABILITY_ITEMS_LIST)
        yesterday_iso = (today - timedelta(days=1)).isoformat()
        items = await _async_client_call(
            runtime.client.async_get_items(
                status="in_stock",
                due_before=yesterday_iso,
                product_id=target.product_id,
            )
        )
        overdue_items = [
            item
            for item in items
            if item.product_id == target.product_id
            and item.due_on_date is not None
            and item.due_on_date < today_iso
        ]
        if not overdue_items:
            raise _validation_error("no_overdue_items", name=target.name)

        for item in overdue_items:
            updated = await _async_client_call(
                runtime.client.async_patch_item_due_date(item.id, new_due_date)
            )
            snoozed_item_ids.append(updated.id)
    else:
        if target.in_stock_count == 0 or target.next_item_id is None:
            raise _validation_error("out_of_stock", name=target.name)

        explicit_item_id = call.data.get("item_id")
        item_id = explicit_item_id or target.next_item_id
        if explicit_item_id is not None:
            in_stock_ids = target.in_stock_item_ids
            if in_stock_ids is None and explicit_item_id != target.next_item_id:
                details = await _async_client_call(
                    runtime.client.async_get_product(target.product_id)
                )
                in_stock_ids = details.in_stock_item_ids
            if in_stock_ids is not None and explicit_item_id not in in_stock_ids:
                raise _validation_error("out_of_stock", name=target.name)

        updated = await _async_client_call(
            runtime.client.async_patch_item_due_date(item_id, new_due_date)
        )
        snoozed_item_ids.append(updated.id)

    await _async_refresh(runtime)

    payload = {
        "product_id": target.product_id,
        "product_name": target.name,
        "snoozed_item_ids": snoozed_item_ids,
        "due_on_date": new_due_date,
        "updated_count": len(snoozed_item_ids),
    }
    return _response(call, payload)


_SERVICE_HANDLERS = (
    (SERVICE_RESOLVE_PRODUCT, _handle_resolve_product, SCHEMA_RESOLVE_PRODUCT),
    (SERVICE_CONSUME_ITEM, _handle_consume_item, SCHEMA_CONSUME_ITEM),
    (SERVICE_ADD_ITEM, _handle_add_item, SCHEMA_ADD_ITEM),
    (SERVICE_SNOOZE_ITEM, _handle_snooze_item, SCHEMA_SNOOZE_ITEM),
    (
        SERVICE_TOGGLE_SHOPPING_LIST,
        _handle_toggle_shopping_list,
        SCHEMA_TOGGLE_SHOPPING_LIST,
    ),
    (SERVICE_PRINT_LABEL, _handle_print_label, SCHEMA_PRINT_LABEL),
)


def _async_register_services(hass: HomeAssistant) -> None:
    """Register all itemized actions once."""
    for service, handler, schema in _SERVICE_HANDLERS:
        hass.services.async_register(
            DOMAIN,
            service,
            handler,
            schema=schema,
            supports_response=SupportsResponse.OPTIONAL,
        )


def _async_remove_services(hass: HomeAssistant) -> None:
    """Remove all itemized actions."""
    for service in SERVICES:
        hass.services.async_remove(DOMAIN, service)


def async_register_services_for_entry(
    hass: HomeAssistant, entry: ItemizedConfigEntry
) -> None:
    """Track a successfully set-up entry and register actions if needed."""
    tracked = hass.data.setdefault(DOMAIN, set())
    was_empty = not tracked
    tracked.add(entry.entry_id)
    if was_empty:
        _async_register_services(hass)


def async_unregister_services_for_entry(
    hass: HomeAssistant, entry: ItemizedConfigEntry
) -> None:
    """Untrack an unloaded entry and remove actions after the last one."""
    tracked = hass.data.get(DOMAIN)
    if not isinstance(tracked, set):
        return
    tracked.discard(entry.entry_id)
    if tracked:
        return
    _async_remove_services(hass)
    hass.data.pop(DOMAIN, None)
