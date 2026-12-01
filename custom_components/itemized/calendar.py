"""Expiration calendar platform for the itemized integration."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import ItemizedConfigEntry
from .api import (
    ItemizedApiError,
    ItemizedAuthError,
    ItemizedClient,
    ItemizedConnectionError,
)
from .const import CAPABILITY_ITEMS_LIST
from .coordinator import ItemizedCoordinator
from .entity import itemized_device_info
from .models import IntegrationInfo, ItemizedItem, ItemizedProduct


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ItemizedConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the itemized expiration calendar."""
    runtime_data = entry.runtime_data
    if not runtime_data.integration.capabilities.get(CAPABILITY_ITEMS_LIST, False):
        return

    async_add_entities(
        [
            ItemizedExpirationCalendarEntity(
                entry,
                runtime_data.client,
                runtime_data.coordinator,
                runtime_data.integration,
            )
        ]
    )


class ItemizedExpirationCalendarEntity(
    CoordinatorEntity[ItemizedCoordinator], CalendarEntity
):
    """An all-day calendar of itemized expiration dates."""

    _attr_has_entity_name = True
    _attr_translation_key = "expirations"

    def __init__(
        self,
        entry: ConfigEntry,
        client: ItemizedClient,
        coordinator: ItemizedCoordinator,
        integration: IntegrationInfo,
    ) -> None:
        """Initialize the expiration calendar."""
        super().__init__(coordinator)
        self._client = client
        self._attr_unique_id = f"{entry.entry_id}_expirations"
        self._attr_device_info = itemized_device_info(entry, integration)

    @property
    def event(self) -> CalendarEvent | None:
        """Return the earliest due date from cached summary data."""
        data = self.coordinator.data
        if data is None:
            return None

        dated_products = [
            product
            for product in (*data.due_soon, *data.overdue)
            if product.next_due_on_date
        ]
        if not dated_products:
            return None

        product = min(
            dated_products,
            key=lambda item: item.next_due_on_date or "",
        )
        event = _summary_event(product)
        if event is None:
            return None
        return event

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        """Return in-stock expiration events for the requested date range."""
        start = dt_util.as_local(start_date).date()
        end = dt_util.as_local(end_date).date()

        try:
            items = await self._client.async_get_items(
                status="in_stock",
                due_after=start.isoformat(),
                due_before=end.isoformat(),
            )
        except (
            ItemizedAuthError,
            ItemizedConnectionError,
            ItemizedApiError,
        ) as err:
            raise HomeAssistantError(
                f"Unable to retrieve itemized expirations: {err}"
            ) from err

        events: list[CalendarEvent] = []
        for item in items:
            event = _item_event(item)
            if event is not None:
                events.append(event)
        return events


def _summary_event(product: ItemizedProduct) -> CalendarEvent | None:
    """Build an all-day event from a cached summary product."""
    if product.next_due_on_date is None:
        return None
    try:
        start = date.fromisoformat(product.next_due_on_date)
    except ValueError:
        return None

    return CalendarEvent(
        start=start,
        end=start + timedelta(days=1),
        summary=product.name,
        description=f"Due {start.isoformat()}",
    )


def _item_event(item: ItemizedItem) -> CalendarEvent | None:
    """Build an all-day event from an itemized expiration item."""
    if item.due_on_date is None:
        return None
    try:
        start = date.fromisoformat(item.due_on_date)
    except ValueError:
        return None

    context = [f"Due {start.isoformat()}"]
    if item.location_name:
        context.append(item.location_name)
    if item.status:
        context.append(item.status.replace("_", " ").capitalize())

    return CalendarEvent(
        start=start,
        end=start + timedelta(days=1),
        summary=item.product_name,
        location=item.location_name or None,
        description=" · ".join(context),
    )
