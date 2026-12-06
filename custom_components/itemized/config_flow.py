"""Config, options, reconfigure, and reauthentication flows for itemized."""

from __future__ import annotations

import asyncio
import html
import time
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
    ItemizedNotFoundError,
    is_ingress_or_app_url,
    normalize_base_url,
)
from .const import (
    CONF_ADDON_SLUG,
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
from .hassio import LocalItemizedApp, async_detect_local_app
from .models import ItemizedCategory, ItemizedLocation, ItemizedPairingSession

DOCS_URL = "https://github.com/itemizedapp/itemized-hass"

MANUAL_URL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL): str,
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

_PAIRING_FAILURE_REASONS: dict[str, str] = {
    "pairing_denied": "The pairing request was denied in itemized.",
    "pairing_expired": "The pairing code expired before it was approved.",
    "cannot_connect": "Unable to connect to the itemized server.",
    "invalid_auth": "The itemized server rejected the generated API token.",
    "incompatible_version": (
        "This itemized server is not compatible with the integration."
    ),
    "api_error": "The itemized server returned an unexpected response.",
}


def _reconfigure_manual_schema(url: str, verify_ssl: bool) -> vol.Schema:
    """Build the manual reconfigure form prefilled with existing server settings."""
    return vol.Schema(
        {
            vol.Required(CONF_URL, default=url): str,
            vol.Required(
                CONF_VERIFY_SSL, default=verify_ssl
            ): selector.BooleanSelector(),
        }
    )


class ItemizedConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the itemized user, reconfigure, and reauthentication flows."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize per-flow state."""
        super().__init__()
        self._local_app: LocalItemizedApp | None = None
        self._base_url: str | None = None
        self._verify_ssl: bool = True
        self._addon_slug: str | None = None
        self._pairing_session: ItemizedPairingSession | None = None
        self._pairing_task: asyncio.Task[None] | None = None
        self._pairing_token: str | None = None
        self._pairing_error: str | None = None
        self._is_reauth: bool = False

    def _display_url(self) -> str:
        """Return a user-facing URL or HA App panel path."""
        if self._addon_slug:
            return f"/app/{self._addon_slug}"
        return self._base_url or ""

    def _approval_url(self, user_code: str) -> str:
        """Return the direct pairing approval link."""
        if self._addon_slug:
            return f"/app/{self._addon_slug}/pair/{user_code}"
        return f"{self._base_url}/pair/{user_code}"

    def _pair_entry_url(self) -> str:
        """Return the manual-code fallback pairing link."""
        if self._addon_slug:
            return f"/app/{self._addon_slug}/pair"
        return f"{self._base_url}/pair"

    def _entry_data(self, api_token: str) -> dict[str, Any]:
        """Build normalized config entry data."""
        assert self._base_url is not None
        data: dict[str, Any] = {
            CONF_URL: self._base_url,
            CONF_API_TOKEN: api_token,
            CONF_VERIFY_SSL: self._verify_ssl,
        }
        if self._addon_slug:
            data[CONF_ADDON_SLUG] = self._addon_slug
        return data

    def _entry_title(self) -> str:
        """Return a readable title for the configured entry."""
        if self._addon_slug and self._local_app:
            return self._local_app.name
        return self._base_url or "Itemized"

    def _client(self, api_token: str = "") -> ItemizedClient:
        """Create an ItemizedClient for the current flow target."""
        assert self._base_url is not None
        return ItemizedClient(
            self._base_url,
            api_token,
            async_get_clientsession(self.hass, verify_ssl=self._verify_ssl),
        )

    def _has_unique_id_conflict(self, unique_id: str, ignore_entry_id: str) -> bool:
        """Return True when another itemized entry already claims unique_id."""
        return any(
            entry.entry_id != ignore_entry_id and entry.unique_id == unique_id
            for entry in self._async_current_entries()
        )

    async def async_step_user(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer local App connection when detected, otherwise go to manual setup."""
        if self._local_app is None:
            self._local_app = await async_detect_local_app(self.hass)

        if self._local_app is not None:
            return self.async_show_menu(
                step_id="user",
                menu_options=["local_app", "manual"],
                description_placeholders={
                    "app_name": self._local_app.name,
                    "addon_slug": self._local_app.slug,
                },
            )

        return await self.async_step_manual(user_input)

    async def async_step_local_app(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Connect to the detected local Home Assistant Itemized App."""
        if self._local_app is None:
            self._local_app = await async_detect_local_app(self.hass)
        if self._local_app is None:
            return await self.async_step_manual()

        if not self._local_app.is_running:
            return self.async_abort(
                reason="addon_not_running",
                description_placeholders={
                    "app_name": self._local_app.name,
                    "addon_slug": self._local_app.slug,
                },
            )

        base_url = normalize_base_url(self._local_app.url)
        await self.async_set_unique_id(base_url)
        self._abort_if_unique_id_configured()

        self._base_url = base_url
        self._verify_ssl = False
        self._addon_slug = self._local_app.slug
        return await self._async_begin_pairing()

    async def async_step_manual(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure an external itemized server URL."""
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                base_url = normalize_base_url(user_input[CONF_URL])
            except ValueError:
                errors["base"] = "invalid_url"
            else:
                if is_ingress_or_app_url(base_url):
                    errors["base"] = "ingress_url_not_supported"
                else:
                    await self.async_set_unique_id(base_url)
                    self._abort_if_unique_id_configured()

                    self._base_url = base_url
                    self._verify_ssl = bool(user_input[CONF_VERIFY_SSL])
                    self._addon_slug = None
                    return await self._async_begin_pairing()

        return self.async_show_form(
            step_id="manual",
            data_schema=MANUAL_URL_SCHEMA,
            errors=errors,
            description_placeholders={"documentation_url": DOCS_URL},
        )

    async def _async_begin_pairing(self) -> ConfigFlowResult:
        """Start browser-mediated pairing or fall back cleanly on older servers."""
        self._pairing_session = None
        self._pairing_task = None
        self._pairing_token = None
        self._pairing_error = None

        client = self._client()
        try:
            self._pairing_session = await client.async_start_pairing("Home Assistant")
        except (ItemizedNotFoundError, ItemizedAuthError):
            if self._is_reauth:
                return await self.async_step_reauth_manual()
            return await self.async_step_manual_token()
        except ItemizedConnectionError:
            if not self._is_reauth and self._addon_slug is None:
                return self.async_show_form(
                    step_id="manual",
                    data_schema=MANUAL_URL_SCHEMA,
                    errors={"base": "cannot_connect"},
                    description_placeholders={"documentation_url": DOCS_URL},
                )
            self._pairing_error = "cannot_connect"
            return await self.async_step_pair_failed()
        except ItemizedApiError:
            if self._is_reauth:
                return await self.async_step_reauth_manual()
            return await self.async_step_manual_token()

        return await self.async_step_pair()

    async def async_step_pair(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show pairing code and approval link while polling in the background."""
        session = self._pairing_session
        if session is None:
            return await self.async_step_pair_failed()

        if self._pairing_task is None:
            self._pairing_task = self.hass.async_create_background_task(
                self._async_poll_pairing_loop(),
                name="itemized_pairing_poll",
                eager_start=False,
            )

        if not self._pairing_task.done():
            approval_url = self._approval_url(session.user_code)
            pair_entry_url = self._pair_entry_url()
            return self.async_show_progress(
                step_id="pair",
                progress_action="wait_for_pairing",
                description_placeholders={
                    "code": session.user_code,
                    "url": approval_url,
                    "pair_url": pair_entry_url,
                    "approve_link": _new_tab_link(approval_url, "Approve in Itemized"),
                    "pair_link": _new_tab_link(pair_entry_url, "Pair"),
                },
                progress_task=self._pairing_task,
            )

        self._pairing_task = None
        if self._pairing_token:
            return self.async_show_progress_done(next_step_id="pair_complete")
        return self.async_show_progress_done(next_step_id="pair_failed")

    async def _async_poll_pairing_loop(self) -> None:
        """Poll the itemized pairing endpoint until approved, denied, or expired."""
        session = self._pairing_session
        if session is None:
            self._pairing_error = "pairing_expired"
            return

        client = self._client()
        deadline = time.monotonic() + session.expires_in
        transient_failures = 0

        while True:
            try:
                poll = await client.async_poll_pairing(session.poll_secret)
            except ItemizedAuthError:
                self._pairing_error = "pairing_expired"
                return
            except (ItemizedConnectionError, ItemizedApiError) as err:
                transient_failures += 1
                if transient_failures >= 3:
                    self._pairing_error = _error_for(err)
                    return
            else:
                transient_failures = 0
                if poll.status == "approved" and poll.token:
                    self._pairing_token = poll.token
                    return
                if poll.status == "denied":
                    self._pairing_error = "pairing_denied"
                    return
                if poll.status == "expired":
                    self._pairing_error = "pairing_expired"
                    return

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._pairing_error = "pairing_expired"
                return

            await asyncio.sleep(min(max(session.interval, 0.0), remaining))

    async def async_step_pair_complete(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Validate the paired token against GET /api/integrations and finish."""
        token = self._pairing_token
        if not token:
            return await self.async_step_pair_failed()

        try:
            await self._client(token).async_get_integrations()
        except Exception as err:  # noqa: BLE001
            self._pairing_error = _error_for(err)
            return await self.async_step_pair_failed()

        if self._is_reauth:
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(),
                data_updates={CONF_API_TOKEN: token},
            )

        return self.async_create_entry(
            title=self._entry_title(),
            data=self._entry_data(token),
        )

    async def async_step_pair_failed(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user retry browser pairing or enter a token manually."""
        reason_key = self._pairing_error or "api_error"
        reason_text = _PAIRING_FAILURE_REASONS.get(
            reason_key, "Pairing could not be completed."
        )
        fallback_step = "reauth_manual" if self._is_reauth else "manual_token"
        return self.async_show_menu(
            step_id="pair_failed",
            menu_options=["pair_retry", fallback_step],
            description_placeholders={
                "reason": reason_text,
                "url": self._display_url(),
            },
        )

    async def async_step_pair_retry(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Retry starting a browser pairing session."""
        return await self._async_begin_pairing()

    async def async_step_manual_token(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Prompt for a Personal API Token when pairing is unavailable or skipped."""
        errors: dict[str, str] = {}

        if user_input is not None:
            token = user_input[CONF_API_TOKEN]
            try:
                await self._client(token).async_get_integrations()
            except Exception as err:  # noqa: BLE001
                errors["base"] = _error_for(err)
            else:
                if self._is_reauth:
                    return self.async_update_reload_and_abort(
                        self._get_reauth_entry(),
                        data_updates={CONF_API_TOKEN: token},
                    )
                return self.async_create_entry(
                    title=self._entry_title(),
                    data=self._entry_data(token),
                )

        return self.async_show_form(
            step_id="manual_token",
            data_schema=TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={
                "url": self._display_url(),
                "documentation_url": DOCS_URL,
            },
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start reauthentication."""
        self._is_reauth = True
        reauth_entry = self._get_reauth_entry()
        self._base_url = reauth_entry.data[CONF_URL]
        self._verify_ssl = reauth_entry.data.get(CONF_VERIFY_SSL, True)
        self._addon_slug = reauth_entry.data.get(CONF_ADDON_SLUG)
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose browser pairing or manual token entry for reauthentication."""
        return self.async_show_menu(
            step_id="reauth_confirm",
            menu_options=["reauth_pair", "reauth_manual"],
            description_placeholders={"url": self._display_url()},
        )

    async def async_step_reauth_pair(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reauthenticate via browser pairing (with automatic manual fallback)."""
        return await self._async_begin_pairing()

    async def async_step_reauth_manual(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a replacement API token."""
        errors: dict[str, str] = {}
        reauth_entry = self._get_reauth_entry()

        if user_input is not None:
            token = user_input[CONF_API_TOKEN]
            client = ItemizedClient(
                reauth_entry.data[CONF_URL],
                token,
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
                    data_updates={CONF_API_TOKEN: token},
                )

        return self.async_show_form(
            step_id="reauth_manual",
            data_schema=TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"url": self._display_url()},
        )

    async def async_step_reconfigure(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure an existing entry's server URL, SSL, or local App link."""
        self._get_reconfigure_entry()
        if self._local_app is None:
            self._local_app = await async_detect_local_app(self.hass)

        if self._local_app is not None:
            return self.async_show_menu(
                step_id="reconfigure",
                menu_options=["reconfigure_local_app", "reconfigure_manual"],
                description_placeholders={
                    "app_name": self._local_app.name,
                    "addon_slug": self._local_app.slug,
                },
            )

        return await self.async_step_reconfigure_manual(user_input)

    async def async_step_reconfigure_local_app(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Migrate an existing entry to the detected local Itemized App."""
        reconfigure_entry = self._get_reconfigure_entry()
        if self._local_app is None:
            self._local_app = await async_detect_local_app(self.hass)
        if self._local_app is None:
            return await self.async_step_reconfigure_manual()

        if not self._local_app.is_running:
            return self.async_abort(
                reason="addon_not_running",
                description_placeholders={
                    "app_name": self._local_app.name,
                    "addon_slug": self._local_app.slug,
                },
            )

        base_url = normalize_base_url(self._local_app.url)
        if self._has_unique_id_conflict(base_url, reconfigure_entry.entry_id):
            return self.async_abort(reason="already_configured")

        return await self._async_validate_and_update_reconfigure(
            reconfigure_entry,
            base_url,
            verify_ssl=False,
            addon_slug=self._local_app.slug,
        )

    async def async_step_reconfigure_manual(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Update an existing entry with a manual server URL and SSL preference."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                base_url = normalize_base_url(user_input[CONF_URL])
            except ValueError:
                errors["base"] = "invalid_url"
            else:
                if is_ingress_or_app_url(base_url):
                    errors["base"] = "ingress_url_not_supported"
                elif self._has_unique_id_conflict(base_url, reconfigure_entry.entry_id):
                    return self.async_abort(reason="already_configured")
                else:
                    return await self._async_validate_and_update_reconfigure(
                        reconfigure_entry,
                        base_url,
                        verify_ssl=bool(user_input[CONF_VERIFY_SSL]),
                        addon_slug=None,
                    )

        default_url = (
            user_input[CONF_URL]
            if user_input is not None
            else reconfigure_entry.data.get(CONF_URL, "")
        )
        default_ssl = (
            bool(user_input[CONF_VERIFY_SSL])
            if user_input is not None
            else bool(reconfigure_entry.data.get(CONF_VERIFY_SSL, True))
        )

        return self.async_show_form(
            step_id="reconfigure_manual",
            data_schema=_reconfigure_manual_schema(default_url, default_ssl),
            errors=errors,
            description_placeholders={"documentation_url": DOCS_URL},
        )

    async def _async_validate_and_update_reconfigure(
        self,
        entry: ItemizedConfigEntry,
        base_url: str,
        *,
        verify_ssl: bool,
        addon_slug: str | None,
    ) -> ConfigFlowResult:
        """Validate stored credentials against the target server and update entry."""
        token = entry.data[CONF_API_TOKEN]
        client = ItemizedClient(
            base_url,
            token,
            async_get_clientsession(self.hass, verify_ssl=verify_ssl),
        )
        try:
            await client.async_get_integrations()
        except ItemizedAuthError:
            self._base_url = base_url
            self._verify_ssl = verify_ssl
            self._addon_slug = addon_slug
            return await self.async_step_reconfigure_token(initial_error="invalid_auth")
        except Exception as err:  # noqa: BLE001
            return self.async_show_form(
                step_id="reconfigure_manual",
                data_schema=_reconfigure_manual_schema(base_url, verify_ssl),
                errors={"base": _error_for(err)},
                description_placeholders={"documentation_url": DOCS_URL},
            )

        self._base_url = base_url
        self._verify_ssl = verify_ssl
        self._addon_slug = addon_slug
        return self.async_update_reload_and_abort(
            entry,
            unique_id=base_url,
            title=self._entry_title(),
            data=self._entry_data(token),
        )

    async def async_step_reconfigure_token(
        self,
        user_input: Mapping[str, Any] | None = None,
        *,
        initial_error: str | None = None,
    ) -> ConfigFlowResult:
        """Prompt for a replacement API token when the target rejects the old one."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if initial_error and user_input is None:
            errors["base"] = initial_error

        if user_input is not None:
            token = user_input[CONF_API_TOKEN]
            try:
                await self._client(token).async_get_integrations()
            except Exception as err:  # noqa: BLE001
                errors["base"] = _error_for(err)
            else:
                assert self._base_url is not None
                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    unique_id=self._base_url,
                    title=self._entry_title(),
                    data=self._entry_data(token),
                )

        return self.async_show_form(
            step_id="reconfigure_token",
            data_schema=TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"url": self._display_url()},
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


def _new_tab_link(url: str, label: str) -> str:
    """Render an HTML anchor tag that opens in a new browser tab."""
    return (
        f'<a href="{html.escape(url, quote=True)}" target="_blank">'
        f"{html.escape(label)}</a>"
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
