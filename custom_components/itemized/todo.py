"""Shopping-list todo platform for the itemized integration."""

from __future__ import annotations

import asyncio

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ItemizedConfigEntry
from .api import (
    ItemizedApiError,
    ItemizedAuthError,
    ItemizedClient,
    ItemizedConnectionError,
    ItemizedValidationError,
)
from .const import (
    CAPABILITY_SHOPPING_LIST_ADD,
    CAPABILITY_SHOPPING_LIST_CHECK,
    CAPABILITY_SHOPPING_LIST_READ,
    CAPABILITY_SHOPPING_LIST_REMOVE,
    CONF_DEFAULT_CATEGORY_ID,
    CONF_DEFAULT_LOCATION_ID,
)
from .coordinator import ItemizedCoordinator, ItemizedShoppingListCoordinator
from .entity import itemized_device_info
from .models import IntegrationInfo, ItemizedShoppingListItem


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ItemizedConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the itemized shopping-list todo entity."""
    runtime_data = entry.runtime_data
    if not runtime_data.integration.capabilities.get(
        CAPABILITY_SHOPPING_LIST_READ, False
    ):
        return
    if runtime_data.shopping_list_coordinator is None:
        return

    async_add_entities(
        [
            ItemizedShoppingListTodoEntity(
                entry,
                runtime_data.client,
                runtime_data.shopping_list_coordinator,
                runtime_data.coordinator,
                runtime_data.integration,
            )
        ]
    )


class ItemizedShoppingListTodoEntity(
    CoordinatorEntity[ItemizedShoppingListCoordinator], TodoListEntity
):
    """A two-way view of the itemized shopping list."""

    _attr_has_entity_name = True
    _attr_translation_key = "shopping_list"

    def __init__(
        self,
        entry: ConfigEntry,
        client: ItemizedClient,
        coordinator: ItemizedShoppingListCoordinator,
        summary_coordinator: ItemizedCoordinator,
        integration: IntegrationInfo,
    ) -> None:
        """Initialize the shopping-list todo entity."""
        super().__init__(coordinator)
        self._entry = entry
        self._client = client
        self._summary_coordinator = summary_coordinator
        self._attr_unique_id = f"{entry.entry_id}_shopping_list"
        self._attr_device_info = itemized_device_info(entry, integration)

        features = TodoListEntityFeature(0)
        capabilities = integration.capabilities
        if capabilities.get(CAPABILITY_SHOPPING_LIST_ADD, False):
            features |= TodoListEntityFeature.CREATE_TODO_ITEM
        if capabilities.get(CAPABILITY_SHOPPING_LIST_CHECK, False):
            features |= TodoListEntityFeature.UPDATE_TODO_ITEM
        if capabilities.get(CAPABILITY_SHOPPING_LIST_REMOVE, False):
            features |= TodoListEntityFeature.DELETE_TODO_ITEM
        self._attr_supported_features = features

    @property
    def todo_items(self) -> list[TodoItem]:
        """Return the current server-backed shopping-list entries."""
        return [
            TodoItem(
                uid=str(item.id),
                summary=item.name,
                status=(
                    TodoItemStatus.COMPLETED
                    if item.checked
                    else TodoItemStatus.NEEDS_ACTION
                ),
                description=_item_description(item),
            )
            for item in self.coordinator.data or ()
        ]

    async def async_create_todo_item(self, item: TodoItem) -> None:
        """Add a product to the itemized shopping list."""
        summary = (item.summary or "").strip()
        if not summary:
            raise HomeAssistantError("A shopping list item name is required")

        options = self._entry.options
        try:
            await self._client.async_add_shopping_list_item(
                summary,
                category_id=options.get(CONF_DEFAULT_CATEGORY_ID),
                default_location_id=options.get(CONF_DEFAULT_LOCATION_ID),
            )
        except ItemizedValidationError as err:
            raise HomeAssistantError(
                f"Unable to add '{summary}' to the itemized shopping list: {err}. "
                "Set Default Category and Default Location in the integration's "
                "Configure options."
            ) from err
        except (
            ItemizedAuthError,
            ItemizedConnectionError,
            ItemizedApiError,
        ) as err:
            raise HomeAssistantError(
                f"Unable to add '{summary}' to the itemized shopping list: {err}"
            ) from err

        await self._async_refresh()

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Update completion status for an itemized shopping-list product."""
        current = self._find_item(item.uid)
        if current is None:
            raise HomeAssistantError(f"Unknown itemized shopping list item: {item.uid}")

        if item.summary is not None and item.summary != current.name:
            raise HomeAssistantError(
                "Renaming shopping list items is not supported. "
                "Rename the product in itemized instead."
            )

        if item.status is None:
            return

        checked = item.status == TodoItemStatus.COMPLETED
        if checked == current.checked:
            return

        try:
            await self._client.async_set_shopping_list_checked(current.id, checked)
        except (
            ItemizedAuthError,
            ItemizedConnectionError,
            ItemizedApiError,
        ) as err:
            raise HomeAssistantError(
                f"Unable to update '{current.name}' on the itemized shopping "
                f"list: {err}"
            ) from err

        await self._async_refresh()

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        """Remove products from the itemized shopping list."""
        product_ids: list[int] = []
        for uid in uids:
            try:
                product_id = int(uid)
            except (TypeError, ValueError) as err:
                raise HomeAssistantError(
                    f"Invalid itemized shopping list item: {uid}"
                ) from err
            product_ids.append(product_id)

        try:
            for product_id in product_ids:
                await self._client.async_delete_shopping_list_item(product_id)
        except (
            ItemizedAuthError,
            ItemizedConnectionError,
            ItemizedApiError,
        ) as err:
            raise HomeAssistantError(
                f"Unable to remove items from the itemized shopping list: {err}"
            ) from err

        await self._async_refresh()

    def _find_item(self, uid: str | None) -> ItemizedShoppingListItem | None:
        """Return the current server entry matching a todo UID."""
        if uid is None:
            return None
        for item in self.coordinator.data or ():
            if str(item.id) == uid:
                return item
        return None

    async def _async_refresh(self) -> None:
        """Refresh both shopping-list and summary data after a mutation."""
        await asyncio.gather(
            self.coordinator.async_refresh(),
            self._summary_coordinator.async_refresh(),
        )


_REASON_LABELS = {
    "low_stock": "Low stock",
    "manual": "Manual",
    "pending": "Pending",
}


def _item_description(item: ItemizedShoppingListItem) -> str | None:
    """Return a concise human-readable note for a shopping-list entry."""
    parts: list[str] = []
    if item.reason:
        parts.append(
            _REASON_LABELS.get(item.reason, item.reason.replace("_", " ").capitalize())
        )
    if item.needed_quantity:
        parts.append(f"need {item.needed_quantity}")
    if item.pending_quantity:
        parts.append(f"{item.pending_quantity} ready to put away")
    return " · ".join(parts) if parts else None
