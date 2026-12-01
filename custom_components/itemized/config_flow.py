"""Config, options, and reauthentication flows for itemized."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import ItemizedConfigEntry, ItemizedRuntimeData
from .api import (
    ItemizedApiError,
    ItemizedAuthError,
    ItemizedClient,
    ItemizedCompatibilityError,
    ItemizedConnectionError,
    normalize_base_url,
)
from .const import (
    CONF_API_TOKEN,
    CONF_DEFAULT_CATEGORY_ID,
    CONF_DEFAULT_LOCATION_ID,
    CONF_SCAN_INTERVAL,
    CONF_URL,
    CONF_VERIFY_SSL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .models import ItemizedCategory, ItemizedLocation

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL): str,
        vol.Required(CONF_API_TOKEN): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        ),
        vol.Required(CONF_VERIFY_SSL, default=True): selector.BooleanSelector(),
    }
)

TOKEN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_TOKEN): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        ),
    }
)

_ERROR_MAP: dict[type[Exception], str] = {
    ItemizedAuthError: "invalid_auth",
    ItemizedConnectionError: "cannot_connect",
    ItemizedCompatibilityError: "incompatible_version",
    ItemizedApiError: "api_error",
}


class ItemizedConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the itemized user and reauthentication flows."""

    VERSION = 1

    async def async_step_user(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial setup form."""
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                base_url = normalize_base_url(user_input[CONF_URL])
            except ValueError:
                errors["base"] = "invalid_url"
            else:
                await self.async_set_unique_id(base_url)
                self._abort_if_unique_id_configured()

                client = ItemizedClient(
                    base_url,
                    user_input[CONF_API_TOKEN],
                    async_get_clientsession(
                        self.hass,
                        verify_ssl=user_input[CONF_VERIFY_SSL],
                    ),
                )
                try:
                    await client.async_get_integrations()
                except Exception as err:  # noqa: BLE001
                    errors["base"] = _error_for(err)
                else:
                    return self.async_create_entry(
                        title=base_url,
                        data={
                            CONF_URL: base_url,
                            CONF_API_TOKEN: user_input[CONF_API_TOKEN],
                            CONF_VERIFY_SSL: user_input[CONF_VERIFY_SSL],
                        },
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=USER_SCHEMA,
            errors=errors,
            description_placeholders={
                "documentation_url": "https://github.com/itemizedapp/itemized-hass"
            },
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start reauthentication."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a replacement API token."""
        errors: dict[str, str] = {}
        reauth_entry = self._get_reauth_entry()

        if user_input is not None:
            client = ItemizedClient(
                reauth_entry.data[CONF_URL],
                user_input[CONF_API_TOKEN],
                async_get_clientsession(
                    self.hass,
                    verify_ssl=reauth_entry.data.get(CONF_VERIFY_SSL, True),
                ),
            )
            try:
                await client.async_get_integrations()
            except Exception as err:  # noqa: BLE001
                errors["base"] = _error_for(err)
            else:
                return self.async_update_reload_and_abort(
                    reauth_entry,
                    data_updates={CONF_API_TOKEN: user_input[CONF_API_TOKEN]},
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"url": reauth_entry.data[CONF_URL]},
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ItemizedConfigEntry,
    ) -> ItemizedOptionsFlow:
        """Return the options flow."""
        return ItemizedOptionsFlow()


class ItemizedOptionsFlow(OptionsFlow):
    """Handle itemized polling and default selection options."""

    async def async_step_init(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage itemized options."""
        errors: dict[str, str] = {}
        entry = self.config_entry
        current_options = dict(entry.options)

        client = self._client_for_entry(entry)

        try:
            categories, locations = await asyncio.gather(
                client.async_get_categories(),
                client.async_get_locations(),
            )
        except Exception as err:  # noqa: BLE001
            errors["base"] = _error_for(err)
            categories = ()
            locations = ()

        if user_input is not None and not errors:
            options: dict[str, Any] = {
                CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL])
            }
            category_id = _selected_id(user_input.get(CONF_DEFAULT_CATEGORY_ID))
            location_id = _selected_id(user_input.get(CONF_DEFAULT_LOCATION_ID))
            if category_id is not None:
                options[CONF_DEFAULT_CATEGORY_ID] = category_id
            if location_id is not None:
                options[CONF_DEFAULT_LOCATION_ID] = location_id
            return self.async_create_entry(title="", data=options)

        return self.async_show_form(
            step_id="init",
            data_schema=_options_schema(current_options, categories, locations),
            errors=errors,
        )

    def _client_for_entry(self, entry: ItemizedConfigEntry) -> ItemizedClient:
        """Return the loaded client, or build one from entry data."""
        runtime_data: ItemizedRuntimeData | None = getattr(entry, "runtime_data", None)
        if runtime_data is not None and runtime_data.client is not None:
            return runtime_data.client

        return ItemizedClient(
            entry.data[CONF_URL],
            entry.data[CONF_API_TOKEN],
            async_get_clientsession(
                self.hass,
                verify_ssl=entry.data.get(CONF_VERIFY_SSL, True),
            ),
        )


def _error_for(err: Exception) -> str:
    """Map a client exception to a localized form error key."""
    for error_type, error_key in _ERROR_MAP.items():
        if isinstance(err, error_type):
            return error_key
    return "unknown"


def _selected_id(value: Any) -> int | None:
    """Convert a select value back to a numeric identifier."""
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _sort_key(item: ItemizedCategory | ItemizedLocation) -> str:
    """Sort categories and locations by their hierarchy label."""
    return item.hierarchy_name.casefold()


def _select_options(
    items: tuple[ItemizedCategory, ...] | tuple[ItemizedLocation, ...],
) -> list[selector.SelectOptionDict]:
    """Build sorted dropdown options with a clear-selection entry."""
    return [
        selector.SelectOptionDict(value="", label="None"),
        *[
            selector.SelectOptionDict(value=str(item.id), label=item.hierarchy_name)
            for item in sorted(items, key=_sort_key)
        ],
    ]


def _options_schema(
    current_options: Mapping[str, Any],
    categories: tuple[ItemizedCategory, ...],
    locations: tuple[ItemizedLocation, ...],
) -> vol.Schema:
    """Build the options form schema."""
    category_default = current_options.get(CONF_DEFAULT_CATEGORY_ID)
    location_default = current_options.get(CONF_DEFAULT_LOCATION_ID)

    return vol.Schema(
        {
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=current_options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): vol.All(
                selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Coerce(int),
            ),
            vol.Optional(
                CONF_DEFAULT_CATEGORY_ID,
                default="" if category_default is None else str(category_default),
                description={
                    "suggested_value": (
                        "" if category_default is None else str(category_default)
                    )
                },
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=_select_options(categories),
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Optional(
                CONF_DEFAULT_LOCATION_ID,
                default="" if location_default is None else str(location_default),
                description={
                    "suggested_value": (
                        "" if location_default is None else str(location_default)
                    )
                },
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=_select_options(locations),
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
        }
    )
