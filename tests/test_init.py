"""Tests for Control4 config entry setup and unload."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import client_exceptions
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.exceptions import ConfigEntryNotReady
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.control4.const import (
    CONF_CONTROLLER_UNIQUE_ID,
    CONF_DYNALITE_ENABLED,
    CONF_DYNALITE_HOST,
    DOMAIN,
)

CONTROLLER_UNIQUE_ID = "control4_ea5_001122334455"


@pytest.fixture
def mock_entry(hass) -> MockConfigEntry:
    """Add a Control4 config entry."""
    hass.http = MagicMock()
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data={
            CONF_HOST: "1.2.3.4",
            CONF_USERNAME: "user@example.com",
            CONF_PASSWORD: "hunter2",
            CONF_CONTROLLER_UNIQUE_ID: CONTROLLER_UNIQUE_ID,
        },
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def mock_api():
    """Patch the pyControl4 clients and the token refresh timer."""
    with (
        patch("custom_components.control4.C4Account") as account_cls,
        patch("custom_components.control4.C4Director") as director_cls,
        patch("custom_components.control4.C4Websocket") as websocket_cls,
        patch("custom_components.control4.async_call_later") as call_later,
    ):
        account = account_cls.return_value
        account.get_account_bearer_token = AsyncMock()
        account.get_director_bearer_token = AsyncMock(
            return_value={"token": "token", "validSeconds": 86400}
        )
        account.get_account_controllers = AsyncMock(return_value={"href": "href"})
        account.get_controller_os_version = AsyncMock(return_value="3.4.0")

        director = director_cls.return_value
        director.get_all_item_info = AsyncMock(return_value=[])
        director.get_ui_configuration = AsyncMock(return_value={})

        websockets: list[MagicMock] = []
        cancels: list[MagicMock] = []

        def _new_websocket(*args, **kwargs):
            websockets.append(
                MagicMock(sio_connect=AsyncMock(), sio_disconnect=AsyncMock())
            )
            return websockets[-1]

        def _new_timer(**kwargs):
            cancels.append(MagicMock())
            return cancels[-1]

        websocket_cls.side_effect = _new_websocket
        call_later.side_effect = _new_timer
        yield websockets, cancels, director


async def test_failed_setup_releases_websocket_and_timer(hass, mock_entry, mock_api):
    """Each failed setup attempt disconnects its websocket and cancels its timer."""
    websockets, cancels, director = mock_api
    director.get_all_item_info.side_effect = client_exceptions.ClientError

    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_entry.state is ConfigEntryState.SETUP_RETRY

    await hass.config_entries.async_reload(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_entry.state is ConfigEntryState.SETUP_RETRY

    assert len(websockets) == 2
    for websocket in websockets:
        websocket.sio_disconnect.assert_awaited_once()
    assert len(cancels) == 2
    for cancel in cancels:
        cancel.assert_called_once()


async def test_unload_releases_websocket_and_timer(hass, mock_entry, mock_api):
    """Unloading a loaded entry disconnects the websocket and cancels the timer."""
    with patch.object(
        hass.config_entries, "async_forward_entry_setups", AsyncMock()
    ):
        await hass.config_entries.async_setup(mock_entry.entry_id)
        await hass.async_block_till_done()
    assert mock_entry.state is ConfigEntryState.LOADED

    websockets, cancels, _ = mock_api
    assert len(websockets) == 1
    websockets[0].sio_disconnect.assert_not_awaited()

    with patch.object(
        hass.config_entries, "async_unload_platforms", AsyncMock(return_value=True)
    ):
        assert await hass.config_entries.async_unload(mock_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_entry.state is ConfigEntryState.NOT_LOADED
    websockets[0].sio_disconnect.assert_awaited_once()
    cancels[0].assert_called_once()


async def test_failed_platform_setup_stops_dynalite_listener(
    hass, mock_entry, mock_api
):
    """A retry after a failed platform setup leaves only one Dynalite listener."""
    _, _, director = mock_api
    director.get_all_item_info.return_value = [{"id": 10, "proxy": "dynalite_trigger"}]
    hass.config_entries.async_update_entry(
        mock_entry,
        options={CONF_DYNALITE_ENABLED: True, CONF_DYNALITE_HOST: "1.2.3.5"},
    )

    listeners: list[asyncio.Task] = []

    async def _listen(*args) -> None:
        listeners.append(asyncio.current_task())
        await asyncio.Event().wait()

    async def _fail_forward(*args) -> None:
        await asyncio.sleep(0)  # Let the listener task start
        raise ConfigEntryNotReady

    with (
        patch("custom_components.control4.dynalite._run_tcp_listener", _listen),
        patch(
            "custom_components.control4.dynalite.director_get_item_properties",
            AsyncMock(return_value=[]),
        ),
        patch.object(
            hass.config_entries,
            "async_forward_entry_setups",
            AsyncMock(side_effect=_fail_forward),
        ) as forward,
        patch.object(
            hass.config_entries, "async_unload_platforms", AsyncMock(return_value=True)
        ),
    ):
        await hass.config_entries.async_setup(mock_entry.entry_id)
        await asyncio.sleep(0)
        assert mock_entry.state is ConfigEntryState.SETUP_RETRY
        assert len(listeners) == 1
        assert listeners[0].cancelled()

        forward.side_effect = None
        await hass.config_entries.async_reload(mock_entry.entry_id)
        await asyncio.sleep(0)
        assert mock_entry.state is ConfigEntryState.LOADED
        assert len(listeners) == 2
        assert not listeners[1].done()

        assert await hass.config_entries.async_unload(mock_entry.entry_id)
        await asyncio.sleep(0)
        assert listeners[1].cancelled()
