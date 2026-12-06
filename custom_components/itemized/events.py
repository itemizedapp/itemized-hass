"""Server-Sent Events (SSE) client for real-time itemized updates."""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import random
from collections.abc import Awaitable, Callable

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .api import ItemizedApiError, ItemizedAuthError, ItemizedConnectionError

_LOGGER = logging.getLogger(__name__)

SSE_CONNECT_TIMEOUT = 30
SSE_READ_TIMEOUT = 90
RECONNECT_INITIAL_DELAY = 2.0
RECONNECT_MAX_DELAY = 60.0
REFRESH_DEBOUNCE_SECONDS = 0.5

EVENT_INVENTORY_CHANGED = "inventory.changed"
EVENT_SHOPPING_LIST_CHANGED = "shopping_list.changed"
HANDLED_EVENTS: frozenset[str] = frozenset(
    {EVENT_INVENTORY_CHANGED, EVENT_SHOPPING_LIST_CHANGED}
)

EventCallback = Callable[[frozenset[str]], Awaitable[None] | None]


class ItemizedEventStream:
    """Subscribe to ``GET /api/events`` and debounce coordinator refreshes."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        *,
        base_url: str,
        api_token: str,
        session: aiohttp.ClientSession,
        on_events: EventCallback,
        debounce_seconds: float = REFRESH_DEBOUNCE_SECONDS,
        initial_backoff: float = RECONNECT_INITIAL_DELAY,
        max_backoff: float = RECONNECT_MAX_DELAY,
        read_timeout: float = SSE_READ_TIMEOUT,
    ) -> None:
        """Initialize the SSE stream listener."""
        self._hass = hass
        self._entry = entry
        self._base_url = base_url.rstrip("/")
        self._api_token = api_token
        self._session = session
        self._on_events = on_events
        self._debounce_seconds = debounce_seconds
        self._initial_backoff = initial_backoff
        self._max_backoff = max_backoff
        self._read_timeout = read_timeout

        self._task: asyncio.Task[None] | None = None
        self._debounce_handle: asyncio.TimerHandle | None = None
        self._pending_events: set[str] = set()
        self._stopped = False
        self._connected = False
        self._last_event_type: str | None = None

    @property
    def connected(self) -> bool:
        """Return True while the SSE HTTP stream is actively open."""
        return self._connected

    @property
    def last_event_type(self) -> str | None:
        """Return the most recent handled SSE event type, if any."""
        return self._last_event_type

    def start(self) -> None:
        """Start the entry-scoped background SSE listener task."""
        if self._task is not None and not self._task.done():
            return
        self._stopped = False
        self._task = self._entry.async_create_background_task(
            self._hass,
            self._run(),
            name=f"itemized_events_{self._entry.entry_id}",
            eager_start=False,
        )

    async def async_stop(self) -> None:
        """Stop the SSE listener and cancel any pending debounce timers."""
        self._stopped = True
        self._connected = False
        self._cancel_debounce()
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    def _cancel_debounce(self) -> None:
        """Cancel any scheduled debounced refresh callback."""
        if self._debounce_handle is not None:
            self._debounce_handle.cancel()
            self._debounce_handle = None
        self._pending_events.clear()

    def _schedule_refresh(self, event_type: str) -> None:
        """Queue an event type and trigger a debounced refresh callback."""
        if self._stopped:
            return
        self._last_event_type = event_type
        self._pending_events.add(event_type)
        if self._debounce_handle is None:
            self._debounce_handle = self._hass.loop.call_later(
                self._debounce_seconds,
                self._flush_debounced,
            )

    @callback
    def _flush_debounced(self) -> None:
        """Deliver coalesced events to the refresh callback."""
        self._debounce_handle = None
        if self._stopped or not self._pending_events:
            self._pending_events.clear()
            return
        events = frozenset(self._pending_events)
        self._pending_events.clear()
        result = self._on_events(events)
        if inspect.isawaitable(result):
            self._entry.async_create_task(
                self._hass,
                self._await_callback(result),
                name=f"itemized_events_refresh_{self._entry.entry_id}",
            )

    async def _await_callback(self, awaitable: Awaitable[None]) -> None:
        """Await an async event callback safely."""
        try:
            await awaitable
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Error handling itemized SSE event refresh: %s", err)

    async def _run(self) -> None:
        """Maintain the SSE connection with bounded exponential backoff."""
        backoff = self._initial_backoff
        while not self._stopped:
            try:
                await self._listen_once()
            except ItemizedAuthError:
                self._connected = False
                self._stopped = True
                self._cancel_debounce()
                _LOGGER.warning(
                    "itemized SSE stream rejected credentials for %s; starting reauth",
                    self._base_url,
                )
                self._entry.async_start_reauth(self._hass)
                return
            except asyncio.CancelledError:
                self._connected = False
                raise
            except (ItemizedConnectionError, ItemizedApiError) as err:
                _LOGGER.debug(
                    "itemized SSE stream disconnected (%s): %s",
                    self._base_url,
                    err,
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug(
                    "Unexpected error in itemized SSE stream (%s): %s",
                    self._base_url,
                    err,
                )
            finally:
                was_connected = self._connected
                self._connected = False

            if self._stopped:
                return

            if was_connected:
                backoff = self._initial_backoff

            delay = backoff * random.uniform(0.85, 1.15)
            backoff = min(backoff * 2.0, self._max_backoff)
            await asyncio.sleep(delay)

    async def _listen_once(self) -> bool:
        """Open one GET /api/events stream and dispatch SSE events until closed."""
        url = f"{self._base_url}/api/events"
        headers = {
            "Authorization": f"Bearer {self._api_token}",
            "Accept": "text/event-stream",
        }
        timeout = aiohttp.ClientTimeout(
            total=None,
            sock_connect=SSE_CONNECT_TIMEOUT,
            sock_read=self._read_timeout,
        )

        try:
            async with self._session.get(
                url,
                headers=headers,
                timeout=timeout,
            ) as response:
                if response.status in (401, 403):
                    raise ItemizedAuthError(
                        f"itemized rejected the API token ({response.status})"
                    )
                if response.status != 200:
                    raise ItemizedApiError(
                        f"itemized event stream returned HTTP {response.status}"
                    )

                self._connected = True
                event_name: str | None = None
                data_lines: list[str] = []

                async for raw_line in response.content:
                    if self._stopped:
                        break
                    line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                    if line == "":
                        self._dispatch_frame(event_name, data_lines)
                        event_name = None
                        data_lines.clear()
                        continue
                    if line.startswith(":"):
                        continue
                    field, sep, value = line.partition(":")
                    if not sep:
                        continue
                    if value.startswith(" "):
                        value = value[1:]
                    if field == "event":
                        event_name = value
                    elif field == "data":
                        data_lines.append(value)

                if not self._stopped and (event_name is not None or data_lines):
                    self._dispatch_frame(event_name, data_lines)

                return True
        except (TimeoutError, aiohttp.ClientError) as err:
            raise ItemizedConnectionError(
                "Unable to maintain itemized event stream"
            ) from err

    def _dispatch_frame(self, event_name: str | None, data_lines: list[str]) -> None:
        """Inspect one parsed SSE frame and schedule refresh for handled events."""
        if event_name is None and not data_lines:
            return

        event_type = event_name
        if not event_type and data_lines:
            try:
                parsed = json.loads("\n".join(data_lines))
            except ValueError:
                parsed = None
            if isinstance(parsed, dict) and isinstance(parsed.get("type"), str):
                event_type = parsed["type"]

        if event_type in HANDLED_EVENTS:
            self._schedule_refresh(event_type)
