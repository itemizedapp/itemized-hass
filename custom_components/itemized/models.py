"""Immutable data models and parsers for the itemized integration."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any


class _InvalidPayload(ValueError):
    """Raised when an itemized API payload has an unexpected shape."""


def _require_mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _InvalidPayload(f"{name} must be an object")
    return value


def _require_list(value: Any, name: str) -> list[Any]:
    if not isinstance(value, list):
        raise _InvalidPayload(f"{name} must be a list")
    return value


def _require_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise _InvalidPayload(f"{name} must be a non-empty string")
    return value


def _require_text(value: Any, name: str) -> str:
    if not isinstance(value, str):
        raise _InvalidPayload(f"{name} must be a string")
    return value


def _require_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _InvalidPayload(f"{name} must be an integer")
    return value


def _require_count(value: Any, name: str) -> int:
    count = _require_int(value, name)
    if count < 0:
        raise _InvalidPayload(f"{name} must not be negative")
    return count


def _optional_str(value: Any, name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _InvalidPayload(f"{name} must be a string or null")
    return value


def _optional_int(value: Any, name: str) -> int | None:
    if value is None:
        return None
    return _require_int(value, name)


def _require_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise _InvalidPayload(f"{name} must be a boolean")
    return value


def _optional_count(value: Any, name: str) -> int | None:
    if value is None:
        return None
    return _require_count(value, name)


@dataclass(frozen=True, slots=True)
class IntegrationInfo:
    """Validated integration discovery metadata."""

    api_version: str
    app_version: str
    capabilities: Mapping[str, bool]


@dataclass(frozen=True, slots=True)
class ItemizedProduct:
    """Lightweight projection of a summary product."""

    id: int
    name: str
    next_due_on_date: str | None
    next_item_id: int | None

    def as_dict(self) -> dict[str, Any]:
        """Return the product fields exposed on sensors."""
        return {
            "id": self.id,
            "name": self.name,
            "next_due_on_date": self.next_due_on_date,
            "next_item_id": self.next_item_id,
        }


@dataclass(frozen=True, slots=True)
class ItemizedData:
    """Summary data consumed by the sensors."""

    due_soon_count: int
    overdue_count: int
    shopping_list_count: int
    in_stock_items_count: int
    due_soon: tuple[ItemizedProduct, ...]
    overdue: tuple[ItemizedProduct, ...]
    shopping_list: tuple[ItemizedProduct, ...]


@dataclass(frozen=True, slots=True)
class ItemizedCategory:
    """A category returned by the itemized server."""

    id: int
    name: str
    parent_id: int | None
    hierarchy_name: str


@dataclass(frozen=True, slots=True)
class ItemizedLocation:
    """A location returned by the itemized server."""

    id: int
    name: str
    parent_id: int | None
    is_freezer: bool
    hierarchy_name: str


@dataclass(frozen=True, slots=True)
class ItemizedItem:
    """An in-stock item with an optional expiration date."""

    id: int
    product_id: int
    product_name: str
    location_name: str | None
    status: str
    due_on_date: str | None


@dataclass(frozen=True, slots=True)
class ItemizedShoppingListItem:
    """An entry in the itemized shopping list."""

    id: int
    name: str
    reason: str | None
    needed_quantity: int | None
    pending_quantity: int | None
    pending_purchased_on_date: str | None
    checked: bool
    on_shopping_list: bool
    low_stock: bool


@dataclass(frozen=True, slots=True)
class ItemizedResolveCandidate:
    """A ranked product-name resolution candidate."""

    product_id: int
    name: str
    match_type: str
    in_stock_count: int
    next_item_id: int | None
    next_due_on_date: str | None
    on_shopping_list: bool
    manually_added_to_shopping_list: bool
    low_stock: bool
    low_stock_amount: int | None
    minimum_value: int | None
    category_id: int
    category_name: str
    default_location_id: int
    default_location_name: str


@dataclass(frozen=True, slots=True)
class ItemizedResolveResult:
    """A read-only product-name resolution response."""

    query: str
    exact_match: bool
    ambiguous: bool
    candidates: tuple[ItemizedResolveCandidate, ...]


@dataclass(frozen=True, slots=True)
class ItemizedProductDetails:
    """Direct product state used as an action target."""

    product_id: int
    name: str
    in_stock_count: int
    next_item_id: int | None
    next_due_on_date: str | None
    on_shopping_list: bool
    manually_added_to_shopping_list: bool
    low_stock: bool
    low_stock_amount: int | None
    minimum_value: int | None
    in_stock_item_ids: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class ItemizedPairingSession:
    """Browser pairing session returned by ``POST /api/auth/pairing``."""

    user_code: str
    poll_secret: str
    verification_path: str
    expires_in: int
    interval: int


@dataclass(frozen=True, slots=True)
class ItemizedPairingPollResult:
    """Status returned by ``POST /api/auth/pairing/poll``."""

    status: str
    token: str | None
    token_name: str | None


@dataclass(frozen=True, slots=True)
class ItemizedConsumeResult:
    """The outcome of consuming one item."""

    item_id: int
    already_consumed: bool


@dataclass(frozen=True, slots=True)
class ItemizedAddItemsResult:
    """The items created by an add-stock request."""

    item_ids: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class ItemizedPrintResult:
    """The outcome of a label printing request."""

    ok: bool
    print_warnings: tuple[str, ...]
    pdf_urls: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ItemizedShoppingListRemoval:
    """The remaining shopping-list state after a removal."""

    still_on_list: bool
    reason: str | None


def parse_integration_info(payload: Any) -> IntegrationInfo:
    """Parse the ``GET /api/integrations`` payload."""
    data = _require_mapping(payload, "integration metadata")
    api_version = _require_str(data.get("api_version"), "api_version")
    app_version = _require_str(data.get("app_version"), "app_version")
    capabilities_raw = _require_mapping(data.get("capabilities"), "capabilities")

    capabilities: dict[str, bool] = {}
    for key, value in capabilities_raw.items():
        if not isinstance(key, str) or not isinstance(value, bool):
            raise _InvalidPayload("capabilities must map strings to booleans")
        capabilities[key] = value

    return IntegrationInfo(
        api_version=api_version,
        app_version=app_version,
        capabilities=MappingProxyType(capabilities),
    )


def _parse_product(payload: Any) -> ItemizedProduct:
    data = _require_mapping(payload, "product")
    return ItemizedProduct(
        id=_require_int(data.get("id"), "product id"),
        name=_require_str(data.get("name"), "product name"),
        next_due_on_date=_optional_str(
            data.get("next_due_on_date"), "next_due_on_date"
        ),
        next_item_id=_optional_int(data.get("next_item_id"), "next_item_id"),
    )


def _parse_products(payload: Any, name: str) -> tuple[ItemizedProduct, ...]:
    return tuple(_parse_product(item) for item in _require_list(payload, name))


def parse_summary(payload: Any) -> ItemizedData:
    """Parse the ``GET /api/summary`` payload."""
    data = _require_mapping(payload, "summary")
    counts = _require_mapping(data.get("counts"), "counts")

    return ItemizedData(
        due_soon_count=_require_count(counts.get("due_soon"), "counts.due_soon"),
        overdue_count=_require_count(counts.get("overdue"), "counts.overdue"),
        shopping_list_count=_require_count(
            counts.get("shopping_list"), "counts.shopping_list"
        ),
        in_stock_items_count=_require_count(
            counts.get("in_stock_items"), "counts.in_stock_items"
        ),
        due_soon=_parse_products(data.get("due_soon_products"), "due_soon_products"),
        overdue=_parse_products(data.get("overdue_products"), "overdue_products"),
        shopping_list=_parse_products(
            data.get("shopping_list_products"), "shopping_list_products"
        ),
    )


def parse_categories(payload: Any) -> tuple[ItemizedCategory, ...]:
    """Parse the ``GET /api/categories`` payload."""
    data = _require_mapping(payload, "categories response")
    categories: list[ItemizedCategory] = []

    for item in _require_list(data.get("categories"), "categories"):
        raw = _require_mapping(item, "category")
        name = _require_str(raw.get("name"), "category name")
        hierarchy_name = _optional_str(raw.get("hierarchy_name"), "hierarchy_name")
        if not hierarchy_name:
            hierarchy_name = name
        categories.append(
            ItemizedCategory(
                id=_require_int(raw.get("id"), "category id"),
                name=name,
                parent_id=_optional_int(raw.get("parent_id"), "category parent_id"),
                hierarchy_name=hierarchy_name,
            )
        )

    return tuple(categories)


def parse_locations(payload: Any) -> tuple[ItemizedLocation, ...]:
    """Parse the ``GET /api/locations`` payload."""
    data = _require_mapping(payload, "locations response")
    locations: list[ItemizedLocation] = []

    for item in _require_list(data.get("locations"), "locations"):
        raw = _require_mapping(item, "location")
        name = _require_str(raw.get("name"), "location name")
        hierarchy_name = _optional_str(raw.get("hierarchy_name"), "hierarchy_name")
        if not hierarchy_name:
            hierarchy_name = name
        is_freezer = raw.get("is_freezer", False)
        if not isinstance(is_freezer, bool):
            raise _InvalidPayload("is_freezer must be a boolean")
        locations.append(
            ItemizedLocation(
                id=_require_int(raw.get("id"), "location id"),
                name=name,
                parent_id=_optional_int(raw.get("parent_id"), "location parent_id"),
                is_freezer=is_freezer,
                hierarchy_name=hierarchy_name,
            )
        )

    return tuple(locations)


def _parse_item(payload: Any) -> ItemizedItem:
    data = _require_mapping(payload, "item")
    return ItemizedItem(
        id=_require_int(data.get("id"), "item id"),
        product_id=_require_int(data.get("product_id"), "item product_id"),
        product_name=_require_str(data.get("product_name"), "item product_name"),
        location_name=_optional_str(data.get("location_name"), "item location_name"),
        status=_require_str(data.get("status"), "item status"),
        due_on_date=_optional_str(data.get("due_on_date"), "item due_on_date"),
    )


def parse_items(payload: Any) -> tuple[ItemizedItem, ...]:
    """Parse the ``GET /api/items`` payload."""
    data = _require_mapping(payload, "items response")
    return tuple(
        _parse_item(item) for item in _require_list(data.get("items"), "items")
    )


def _parse_shopping_list_item(payload: Any) -> ItemizedShoppingListItem:
    data = _require_mapping(payload, "shopping list item")
    return ItemizedShoppingListItem(
        id=_require_int(data.get("id"), "shopping list item id"),
        name=_require_str(data.get("name"), "shopping list item name"),
        reason=_optional_str(data.get("reason"), "shopping list item reason"),
        needed_quantity=_optional_count(
            data.get("needed_quantity"), "shopping list item needed_quantity"
        ),
        pending_quantity=_optional_count(
            data.get("pending_quantity"), "shopping list item pending_quantity"
        ),
        pending_purchased_on_date=_optional_str(
            data.get("pending_purchased_on_date"),
            "shopping list item pending_purchased_on_date",
        ),
        checked=_require_bool(data.get("checked"), "shopping list item checked"),
        on_shopping_list=_require_bool(
            data.get("on_shopping_list"), "shopping list item on_shopping_list"
        ),
        low_stock=_require_bool(data.get("low_stock"), "shopping list item low_stock"),
    )


def parse_shopping_list(payload: Any) -> tuple[ItemizedShoppingListItem, ...]:
    """Parse the ``GET /api/shopping-list`` payload."""
    data = _require_mapping(payload, "shopping list response")
    return tuple(
        _parse_shopping_list_item(item)
        for item in _require_list(data.get("items"), "items")
    )


def parse_shopping_list_item_response(payload: Any) -> ItemizedShoppingListItem:
    """Parse a shopping-list mutation response containing an ``item``."""
    data = _require_mapping(payload, "shopping list item response")
    return _parse_shopping_list_item(data.get("item"))


def parse_shopping_list_removal(payload: Any) -> ItemizedShoppingListRemoval:
    """Parse a shopping-list removal response."""
    data = _require_mapping(payload, "shopping list removal response")
    if not _require_bool(data.get("ok"), "shopping list removal ok"):
        raise _InvalidPayload("shopping list removal was not successful")
    return ItemizedShoppingListRemoval(
        still_on_list=_require_bool(
            data.get("still_on_list"), "shopping list removal still_on_list"
        ),
        reason=_optional_str(data.get("reason"), "shopping list removal reason"),
    )


def _parse_resolve_candidate(payload: Any) -> ItemizedResolveCandidate:
    data = _require_mapping(payload, "resolve candidate")
    return ItemizedResolveCandidate(
        product_id=_require_int(data.get("product_id"), "candidate product_id"),
        name=_require_str(data.get("name"), "candidate name"),
        match_type=_require_str(data.get("match_type"), "candidate match_type"),
        in_stock_count=_require_count(
            data.get("in_stock_count"), "candidate in_stock_count"
        ),
        next_item_id=_optional_int(data.get("next_item_id"), "candidate next_item_id"),
        next_due_on_date=_optional_str(
            data.get("next_due_on_date"), "candidate next_due_on_date"
        ),
        on_shopping_list=_require_bool(
            data.get("on_shopping_list"), "candidate on_shopping_list"
        ),
        manually_added_to_shopping_list=_require_bool(
            data.get("manually_added_to_shopping_list"),
            "candidate manually_added_to_shopping_list",
        ),
        low_stock=_require_bool(data.get("low_stock"), "candidate low_stock"),
        low_stock_amount=_optional_count(
            data.get("low_stock_amount"), "candidate low_stock_amount"
        ),
        minimum_value=_optional_int(
            data.get("minimum_value"), "candidate minimum_value"
        ),
        category_id=_require_int(data.get("category_id"), "candidate category_id"),
        category_name=_require_text(
            data.get("category_name"), "candidate category_name"
        ),
        default_location_id=_require_int(
            data.get("default_location_id"), "candidate default_location_id"
        ),
        default_location_name=_require_text(
            data.get("default_location_name"), "candidate default_location_name"
        ),
    )


def parse_resolve_result(payload: Any) -> ItemizedResolveResult:
    """Parse the ``GET /api/resolve`` payload."""
    data = _require_mapping(payload, "resolve response")
    return ItemizedResolveResult(
        query=_require_str(data.get("query"), "resolve query"),
        exact_match=_require_bool(data.get("exact_match"), "resolve exact_match"),
        ambiguous=_require_bool(data.get("ambiguous"), "resolve ambiguous"),
        candidates=tuple(
            _parse_resolve_candidate(item)
            for item in _require_list(data.get("candidates"), "resolve candidates")
        ),
    )


def parse_product_details(payload: Any) -> ItemizedProductDetails:
    """Parse a ``GET /api/products/{id}`` payload for action targeting."""
    data = _require_mapping(payload, "product response")
    product = _require_mapping(data.get("product"), "product")
    items = _require_list(data.get("items"), "product items")

    next_item_id: int | None = None
    in_stock_item_ids: list[int] = []
    for index, raw_item in enumerate(items):
        item_map = _require_mapping(raw_item, "product item")
        item_id = _require_int(item_map.get("id"), "product item id")
        if index == 0:
            next_item_id = item_id
        if item_map.get("consumed_on_date") is None:
            in_stock_item_ids.append(item_id)

    return ItemizedProductDetails(
        product_id=_require_int(product.get("id"), "product id"),
        name=_require_str(product.get("name"), "product name"),
        in_stock_count=_require_count(
            product.get("in_stock_count"), "product in_stock_count"
        ),
        next_item_id=next_item_id,
        next_due_on_date=_optional_str(
            product.get("next_due_on_date"), "product next_due_on_date"
        ),
        on_shopping_list=_require_bool(
            product.get("on_shopping_list"), "product on_shopping_list"
        ),
        manually_added_to_shopping_list=_require_bool(
            product.get("manually_added_to_shopping_list"),
            "product manually_added_to_shopping_list",
        ),
        low_stock=_require_bool(product.get("low_stock"), "product low_stock"),
        low_stock_amount=_optional_count(
            product.get("low_stock_amount"), "product low_stock_amount"
        ),
        minimum_value=_optional_int(
            product.get("minimum_value"), "product minimum_value"
        ),
        in_stock_item_ids=tuple(in_stock_item_ids),
    )


def parse_consume_result(payload: Any) -> ItemizedConsumeResult:
    """Parse a ``POST /api/items/{id}/consume`` payload."""
    data = _require_mapping(payload, "consume response")
    item = _require_mapping(data.get("item"), "consume item")
    return ItemizedConsumeResult(
        item_id=_require_int(item.get("id"), "consume item id"),
        already_consumed=_require_bool(
            data.get("already_consumed"), "consume already_consumed"
        ),
    )


def parse_add_items_result(payload: Any) -> ItemizedAddItemsResult:
    """Parse a ``POST /api/items`` payload and return the created item IDs."""
    data = _require_mapping(payload, "add items response")
    return ItemizedAddItemsResult(
        item_ids=tuple(
            _require_int(_require_mapping(item, "add item").get("id"), "add item id")
            for item in _require_list(data.get("items"), "add items")
        )
    )


def _parse_string_collection(value: Any, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    return tuple(_require_text(item, name) for item in _require_list(value, name))


def parse_print_result(payload: Any) -> ItemizedPrintResult:
    """Parse a product or item label printing payload."""
    data = _require_mapping(payload, "print response")
    return ItemizedPrintResult(
        ok=_require_bool(data.get("ok"), "print ok"),
        print_warnings=_parse_string_collection(
            data.get("print_warnings"), "print print_warnings"
        ),
        pdf_urls=_parse_string_collection(data.get("pdf_urls"), "print pdf_urls"),
    )


def parse_pairing_session(payload: Any) -> ItemizedPairingSession:
    """Parse the ``POST /api/auth/pairing`` payload."""
    data = _require_mapping(payload, "pairing session")
    user_code = _require_str(data.get("user_code"), "pairing user_code")
    poll_secret = _require_str(data.get("poll_secret"), "pairing poll_secret")
    verification_path = (
        _optional_str(data.get("verification_path"), "pairing verification_path")
        or f"/pair/{user_code}"
    )
    expires_in = _require_int(data.get("expires_in"), "pairing expires_in")
    if expires_in <= 0:
        raise _InvalidPayload("pairing expires_in must be positive")
    interval = _require_count(data.get("interval"), "pairing interval")
    return ItemizedPairingSession(
        user_code=user_code,
        poll_secret=poll_secret,
        verification_path=verification_path,
        expires_in=expires_in,
        interval=interval,
    )


def parse_pairing_poll(payload: Any) -> ItemizedPairingPollResult:
    """Parse the ``POST /api/auth/pairing/poll`` payload."""
    data = _require_mapping(payload, "pairing poll")
    status = _require_str(data.get("status"), "pairing status")
    if status not in ("pending", "approved", "denied", "expired"):
        raise _InvalidPayload(f"unexpected pairing status: {status}")
    token = _optional_str(data.get("token"), "pairing token")
    if status == "approved" and not token:
        raise _InvalidPayload("approved pairing response must include token")
    token_name = _optional_str(data.get("token_name"), "pairing token_name")
    return ItemizedPairingPollResult(
        status=status,
        token=token,
        token_name=token_name,
    )


def parse_item_response(payload: Any) -> ItemizedItem:
    """Parse a single-item response envelope such as ``PATCH /api/items/{id}``."""
    data = _require_mapping(payload, "item response")
    item = _require_mapping(data.get("item"), "item")
    raw_status = item.get("status")
    if raw_status is None:
        status = "consumed" if item.get("consumed_on_date") is not None else "in_stock"
    else:
        status = _require_str(raw_status, "item status")

    raw_location = _optional_str(item.get("location_name"), "item location_name")
    return ItemizedItem(
        id=_require_int(item.get("id"), "item id"),
        product_id=_require_int(item.get("product_id"), "item product_id"),
        product_name=_require_text(item.get("product_name", ""), "item product_name"),
        location_name=raw_location or None,
        status=status,
        due_on_date=_optional_str(item.get("due_on_date"), "item due_on_date"),
    )
