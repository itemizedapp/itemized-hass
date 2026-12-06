"""Tests for Home Assistant Supervisor App discovery."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from aiohasupervisor.models.addons import AddonState

from custom_components.itemized.hassio import async_detect_local_app


def _supervisor_client(addons: list, addon_info: object | None = None) -> MagicMock:
    client = MagicMock()
    client.addons.list = AsyncMock(return_value=addons)
    client.addons.addon_info = AsyncMock(return_value=addon_info)
    return client


async def test_detect_running_local_app(hass, monkeypatch) -> None:
    """A running Itemized Supervisor App resolves its internal HTTP URL."""
    addon = SimpleNamespace(
        slug="727c692a_itemized",
        name="Itemized",
        url="https://github.com/itemizedapp/itemized",
        state=AddonState.STARTED,
    )
    info = SimpleNamespace(
        slug="727c692a_itemized",
        name="Itemized",
        hostname="727c692a-itemized",
        ingress_port=8080,
        state=AddonState.STARTED,
    )
    client = _supervisor_client([addon], info)

    monkeypatch.setattr("custom_components.itemized.hassio.is_hassio", lambda _h: True)
    monkeypatch.setattr(
        "custom_components.itemized.hassio.get_supervisor_client",
        lambda _h: client,
    )

    detected = await async_detect_local_app(hass)

    assert detected is not None
    assert detected.slug == "727c692a_itemized"
    assert detected.name == "Itemized"
    assert detected.hostname == "727c692a-itemized"
    assert detected.ingress_port == 8080
    assert detected.url == "http://727c692a-itemized:8080"
    assert detected.state == "started"
    assert detected.is_running is True


async def test_detect_local_app_falls_back_to_slug_hostname_and_default_port(
    hass, monkeypatch
) -> None:
    """Missing hostname and ingress_port fall back to slug-derived defaults."""
    addon = SimpleNamespace(
        slug="local_itemized",
        name="Itemized",
        url="",
        state=AddonState.STARTED,
    )
    info = SimpleNamespace(
        slug="local_itemized",
        name="Itemized",
        hostname=None,
        ingress_port=None,
        state=AddonState.STARTED,
    )
    client = _supervisor_client([addon], info)

    monkeypatch.setattr("custom_components.itemized.hassio.is_hassio", lambda _h: True)
    monkeypatch.setattr(
        "custom_components.itemized.hassio.get_supervisor_client",
        lambda _h: client,
    )

    detected = await async_detect_local_app(hass)

    assert detected is not None
    assert detected.hostname == "local-itemized"
    assert detected.ingress_port == 8080
    assert detected.url == "http://local-itemized:8080"
    assert detected.is_running is True


async def test_detect_stopped_local_app(hass, monkeypatch) -> None:
    """A stopped Itemized App is returned with is_running=False."""
    addon = SimpleNamespace(
        slug="727c692a_itemized",
        name="Itemized",
        url="https://github.com/itemizedapp/itemized",
        state=AddonState.STOPPED,
    )
    info = SimpleNamespace(
        slug="727c692a_itemized",
        name="Itemized",
        hostname="727c692a-itemized",
        ingress_port=8080,
        state=AddonState.STOPPED,
    )
    client = _supervisor_client([addon], info)

    monkeypatch.setattr("custom_components.itemized.hassio.is_hassio", lambda _h: True)
    monkeypatch.setattr(
        "custom_components.itemized.hassio.get_supervisor_client",
        lambda _h: client,
    )

    detected = await async_detect_local_app(hass)

    assert detected is not None
    assert detected.state == "stopped"
    assert detected.is_running is False


async def test_detect_absent_or_unrelated_addons_returns_none(
    hass, monkeypatch
) -> None:
    """Unrelated add-ons (even ending with _itemized from another repo) are ignored."""
    unrelated = SimpleNamespace(
        slug="core_mosquitto",
        name="Mosquitto",
        url="https://github.com/home-assistant/addons",
        state=AddonState.STARTED,
    )
    other_itemized = SimpleNamespace(
        slug="abc_itemized",
        name="Other",
        url="https://github.com/someone/else",
        state=AddonState.STARTED,
    )
    client = _supervisor_client([unrelated, other_itemized])

    monkeypatch.setattr("custom_components.itemized.hassio.is_hassio", lambda _h: True)
    monkeypatch.setattr(
        "custom_components.itemized.hassio.get_supervisor_client",
        lambda _h: client,
    )

    assert await async_detect_local_app(hass) is None
    client.addons.addon_info.assert_not_called()


async def test_detect_non_supervised_returns_none(hass, monkeypatch) -> None:
    """Non-Supervised hosts return None without calling Supervisor."""
    called = False

    def fail_if_called(_hass):
        nonlocal called
        called = True
        raise AssertionError("get_supervisor_client should not be called")

    monkeypatch.setattr("custom_components.itemized.hassio.is_hassio", lambda _h: False)
    monkeypatch.setattr(
        "custom_components.itemized.hassio.get_supervisor_client",
        fail_if_called,
    )

    assert await async_detect_local_app(hass) is None
    assert called is False


async def test_detect_supervisor_error_returns_none(hass, monkeypatch) -> None:
    """Supervisor errors degrade gracefully to None."""
    monkeypatch.setattr("custom_components.itemized.hassio.is_hassio", lambda _h: True)
    monkeypatch.setattr(
        "custom_components.itemized.hassio.get_supervisor_client",
        MagicMock(side_effect=KeyError("hassio")),
    )

    assert await async_detect_local_app(hass) is None
