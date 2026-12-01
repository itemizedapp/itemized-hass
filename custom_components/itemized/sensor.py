"""Sensor platform for the itemized integration."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ItemizedConfigEntry
from .const import CONF_URL, DOMAIN
from .coordinator import ItemizedCoordinator
from .models import IntegrationInfo, ItemizedData, ItemizedProduct


@dataclass(frozen=True, kw_only=True)
class ItemizedSensorEntityDescription(SensorEntityDescription):
    """Description for an itemized summary sensor."""

    value_fn: Callable[[ItemizedData], int]
    products_fn: Callable[[ItemizedData], tuple[ItemizedProduct, ...]] | None = None


SENSOR_DESCRIPTIONS: tuple[ItemizedSensorEntityDescription, ...] = (
    ItemizedSensorEntityDescription(
        key="due_soon",
        translation_key="due_soon",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.due_soon_count,
        products_fn=lambda data: data.due_soon,
    ),
    ItemizedSensorEntityDescription(
        key="overdue",
        translation_key="overdue",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.overdue_count,
        products_fn=lambda data: data.overdue,
    ),
    ItemizedSensorEntityDescription(
        key="shopping_list",
        translation_key="shopping_list",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.shopping_list_count,
        products_fn=lambda data: data.shopping_list,
    ),
    ItemizedSensorEntityDescription(
        key="in_stock_items",
        translation_key="in_stock_items",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.in_stock_items_count,
    ),
)


def _device_info(entry: ConfigEntry, integration: IntegrationInfo) -> DeviceInfo:
    """Return shared device metadata for itemized entities."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name="itemized",
        manufacturer="itemized",
        configuration_url=entry.data[CONF_URL],
        sw_version=integration.app_version,
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ItemizedConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up itemized sensors."""
    runtime_data = entry.runtime_data
    async_add_entities(
        ItemizedSensor(
            entry,
            runtime_data.coordinator,
            runtime_data.integration,
            description,
        )
        for description in SENSOR_DESCRIPTIONS
    )


class ItemizedSensor(CoordinatorEntity[ItemizedCoordinator], SensorEntity):
    """A coordinator-backed itemized summary sensor."""

    _attr_has_entity_name = True
    entity_description: ItemizedSensorEntityDescription

    def __init__(
        self,
        entry: ConfigEntry,
        coordinator: ItemizedCoordinator,
        integration: IntegrationInfo,
        description: ItemizedSensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = _device_info(entry, integration)

    @property
    def native_value(self) -> int:
        """Return the current count."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> Mapping[str, Any] | None:
        """Return lightweight product attributes where applicable."""
        if self.entity_description.products_fn is None:
            return None
        return {
            "products": [
                product.as_dict()
                for product in self.entity_description.products_fn(
                    self.coordinator.data
                )
            ]
        }
