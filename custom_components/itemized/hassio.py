"""Home Assistant Supervisor App discovery for itemized."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from homeassistant.components.hassio import (
    get_supervisor_client,
    hostname_from_addon_slug,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.hassio import is_hassio

_LOGGER = logging.getLogger(__name__)

_DEFAULT_INGRESS_PORT = 8080
_ITEMIZED_REPO_MARKER = "itemizedapp/itemized"


@dataclass(frozen=True, slots=True)
class LocalItemizedApp:
    """Discovered local Home Assistant Supervisor Itemized App."""

    slug: str
    name: str
    url: str
    state: str
    hostname: str
    ingress_port: int

    @property
    def is_running(self) -> bool:
        """Return True when the Supervisor App is currently started."""
        return self.state == "started"


def _addon_state(raw_state: Any) -> str:
    """Normalize an add-on state enum or string to lowercase text."""
    if raw_state is None:
        return "unknown"
    value = raw_state.value if hasattr(raw_state, "value") else str(raw_state)
    return str(value).strip().lower()


def _is_itemized_addon(addon: Any) -> bool:
    """Return True if an installed Supervisor add-on is the Itemized App."""
    slug = str(getattr(addon, "slug", "") or "").strip()
    if not slug or (slug != "itemized" and not slug.endswith("_itemized")):
        return False

    repo_url = getattr(addon, "url", None)
    if isinstance(repo_url, str) and repo_url.strip():
        return _ITEMIZED_REPO_MARKER in repo_url.lower()
    return True


async def async_detect_local_app(hass: HomeAssistant) -> LocalItemizedApp | None:
    """Detect an installed Itemized Supervisor App on HA OS / Supervised hosts."""
    if not is_hassio(hass):
        return None

    try:
        client = get_supervisor_client(hass)
        addons = await client.addons.list()
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Unable to query Supervisor add-ons: %s", err)
        return None

    candidates = [addon for addon in addons if _is_itemized_addon(addon)]
    if not candidates:
        return None

    candidate = next(
        (addon for addon in candidates if _addon_state(addon.state) == "started"),
        candidates[0],
    )

    try:
        info = await client.addons.addon_info(candidate.slug)
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Unable to inspect Supervisor App %s: %s", candidate.slug, err)
        return None

    raw_hostname = getattr(info, "hostname", None)
    hostname = (
        raw_hostname.strip()
        if isinstance(raw_hostname, str) and raw_hostname.strip()
        else hostname_from_addon_slug(candidate.slug)
    )
    ingress_port = getattr(info, "ingress_port", None) or _DEFAULT_INGRESS_PORT
    state = _addon_state(getattr(info, "state", getattr(candidate, "state", None)))
    name = getattr(info, "name", None) or getattr(candidate, "name", None) or "Itemized"

    return LocalItemizedApp(
        slug=candidate.slug,
        name=str(name),
        url=f"http://{hostname}:{ingress_port}",
        state=state,
        hostname=hostname,
        ingress_port=int(ingress_port),
    )
