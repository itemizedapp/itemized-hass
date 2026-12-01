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
