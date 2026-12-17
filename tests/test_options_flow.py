"""Tests for the Control4 options flow."""

from unittest.mock import AsyncMock, patch

from homeassistant import data_entry_flow
from homeassistant.const import CONF_SCAN_INTERVAL
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.control4 import config_flow
from custom_components.control4.const import (
    CONF_ALARM_ARM_STATES,
    CONF_ALARM_AWAY_MODE,
    CONF_ALARM_HOME_MODE,
    CONF_DIRECTOR_ALL_ITEMS,
    CONF_DYNALITE_ENABLED,
    CONF_DYNALITE_HOST,
    CONF_DYNALITE_PARSE_LAYOUT,
    CONF_DYNALITE_PORT,
    CONF_ENTITY_PREPEND_PARENT_NAME,
    DEFAULT_ALARM_AWAY_MODE,
    DEFAULT_DYNALITE_PARSE_LAYOUT,
    DEFAULT_DYNALITE_PORT,
    DOMAIN,
    DYNALITE_PARSE_LAYOUT_BYTES_2_3,
)

DIRECTOR_ALL_ITEMS = [{"id": 10, "name": "Kitchen Dimmer"}]
DYNALITE_ITEMS = [{"id": 20, "name": "Dynalite", "proxy": "dynalite_trigger"}]


@pytest.fixture
def entry(hass) -> MockConfigEntry:
    """Add a Control4 entry with loaded Director data."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id="00:11:22:33:44:55")
    entry.add_to_hass(hass)
    entry.runtime_data = {CONF_DIRECTOR_ALL_ITEMS: DIRECTOR_ALL_ITEMS}
    return entry


@pytest.fixture
def notify(hass):
    """Capture persistent notifications created by the options flow."""
    calls = []

    async def _create(call):
        calls.append(call.data)

    hass.services.async_register("persistent_notification", "create", _create)
    return calls


async def _choose(hass, entry, choice):
    """Open the options flow and submit a menu choice."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "init"
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"Settings": choice}
    )


@pytest.mark.parametrize(
    ("choice", "notification_id"),
    [
        ("download", "control4_download_json"),
        ("table", "control4_area_floor_table"),
        ("apply", "control4_apply_area_floor"),
        ("export_file", "control4_export_json"),
    ],
)
async def test_menu_choice_before_data_loaded(
    hass, entry, notify, choice, notification_id
):
    """Menu actions report that data isn't ready yet instead of failing."""
    entry.runtime_data = {}

    result = await _choose(hass, entry, choice)

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert notify[0]["notification_id"] == notification_id
    assert "not ready" in notify[0]["message"]


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://ha.local:8123/", "http://ha.local:8123/api/control4/export?entry_id="),
        ("", "Could not determine HA URL"),
    ],
)
async def test_download(hass, entry, notify, url, expected):
    """Download posts a link to the export view."""
    with patch.object(config_flow, "get_url", return_value=url):
        result = await _choose(hass, entry, "download")

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert expected in notify[0]["message"]


async def test_show_table(hass, entry, notify):
    """Show posts the area/floor table."""
    rows = [
        {
            "id": 10,
            "entity_id": "light.kitchen",
            "name": "Kitchen",
            "ha_area": "Kitchen",
            "ha_floor": "Main",
            "c4_room": "Kitchen",
            "c4_floor": "Main",
        }
    ]
    with patch.object(
        config_flow, "async_build_location_floor_table", AsyncMock(return_value=rows)
    ):
        result = await _choose(hass, entry, "table")

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert "light.kitchen" in notify[0]["message"]


async def test_show_table_error(hass, entry, notify):
    """Show reports an error building the table instead of failing the flow."""
    with patch.object(
        config_flow,
        "async_build_location_floor_table",
        AsyncMock(side_effect=ValueError("boom")),
    ):
        result = await _choose(hass, entry, "table")

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert "boom" in notify[0]["message"]


async def test_apply(hass, entry, notify):
    """Apply posts a summary including skipped devices and errors."""
    summary = {
        "created_floors": ["Main"],
        "created_areas": ["Kitchen"],
        "updated_devices": 3,
        "mismatched_after_apply": 1,
        "errors": ["Update device x: failed"],
        "skipped_no_area": [(i, "Main", f"Room {i}") for i in range(21)],
        "skipped_no_c4_room": list(range(31)),
    }
    with patch.object(
        config_flow, "async_apply_area_floor_to_ha", AsyncMock(return_value=summary)
    ):
        result = await _choose(hass, entry, "apply")

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    message = notify[0]["message"]
    assert "**Devices assigned:** 3" in message
    assert "and 1 more" in message
    assert "Update device x: failed" in message


async def test_apply_error(hass, entry, notify):
    """Apply reports an error instead of failing the flow."""
    with patch.object(
        config_flow,
        "async_apply_area_floor_to_ha",
        AsyncMock(side_effect=ValueError("boom")),
    ):
        result = await _choose(hass, entry, "apply")

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert "boom" in notify[0]["message"]


async def test_write_export(hass, entry, notify, tmp_path):
    """Write export saves the payload under the configuration folder."""
    path = tmp_path / "export.json"
    with (
        patch.object(
            config_flow,
            "build_control4_export_payload",
            AsyncMock(return_value={"items": DIRECTOR_ALL_ITEMS}),
        ),
        patch.object(hass.config, "path", return_value=str(path)),
    ):
        result = await _choose(hass, entry, "export_file")

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert "Kitchen Dimmer" in path.read_text()
    assert str(path) in notify[0]["message"]


async def test_write_export_no_payload(hass, entry, notify):
    """Write export reports when the payload isn't available."""
    with patch.object(
        config_flow, "build_control4_export_payload", AsyncMock(return_value=None)
    ):
        result = await _choose(hass, entry, "export_file")

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert "not available" in notify[0]["message"]


async def test_write_export_os_error(hass, entry, notify, tmp_path):
    """Write export reports a file system error instead of failing the flow."""
    with (
        patch.object(
            config_flow,
            "build_control4_export_payload",
            AsyncMock(return_value={"items": DIRECTOR_ALL_ITEMS}),
        ),
        patch.object(
            hass.config, "path", return_value=str(tmp_path / "missing" / "x.json")
        ),
    ):
        result = await _choose(hass, entry, "export_file")

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert "Could not write export file" in notify[0]["message"]


async def test_configure_alarm_modes(hass, entry):
    """Alarm mode options are offered and saved when the panel has arm states."""
    entry.runtime_data[CONF_ALARM_ARM_STATES] = {DEFAULT_ALARM_AWAY_MODE, "Away", "Stay"}

    result = await _choose(hass, entry, "configure")
    assert result["step_id"] == "configure"
    assert CONF_ALARM_AWAY_MODE in result["data_schema"].schema

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SCAN_INTERVAL: 60, CONF_ALARM_AWAY_MODE: "Away", CONF_ALARM_HOME_MODE: "Stay"},
    )

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_ALARM_AWAY_MODE] == "Away"
    assert entry.options[CONF_ALARM_HOME_MODE] == "Stay"
    assert entry.options[CONF_DYNALITE_ENABLED] is False


async def test_configure_dynalite(hass, entry):
    """Enabling Dynalite asks for the gateway and saves it with the base options."""
    entry.runtime_data[CONF_DIRECTOR_ALL_ITEMS] = DYNALITE_ITEMS

    result = await _choose(hass, entry, "configure")
    assert CONF_DYNALITE_ENABLED in result["data_schema"].schema

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SCAN_INTERVAL: 60, CONF_DYNALITE_ENABLED: True},
    )
    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "configure_dynalite_tcp"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_DYNALITE_HOST: " 192.168.1.50 ",
            CONF_DYNALITE_PORT: 10002,
            CONF_DYNALITE_PARSE_LAYOUT: DYNALITE_PARSE_LAYOUT_BYTES_2_3,
        },
    )

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert entry.options == {
        CONF_SCAN_INTERVAL: 60,
        CONF_ENTITY_PREPEND_PARENT_NAME: entry.options[CONF_ENTITY_PREPEND_PARENT_NAME],
        CONF_DYNALITE_ENABLED: True,
        CONF_DYNALITE_HOST: "192.168.1.50",
        CONF_DYNALITE_PORT: 10002,
        CONF_DYNALITE_PARSE_LAYOUT: DYNALITE_PARSE_LAYOUT_BYTES_2_3,
    }


async def test_configure_dynalite_disabled(hass, entry):
    """Leaving Dynalite off resets the gateway options."""
    entry.runtime_data[CONF_DIRECTOR_ALL_ITEMS] = DYNALITE_ITEMS

    result = await _choose(hass, entry, "configure")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SCAN_INTERVAL: 60, CONF_DYNALITE_ENABLED: False},
    )

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_DYNALITE_ENABLED] is False
    assert entry.options[CONF_DYNALITE_HOST] == ""
    assert entry.options[CONF_DYNALITE_PORT] == DEFAULT_DYNALITE_PORT
    assert entry.options[CONF_DYNALITE_PARSE_LAYOUT] == DEFAULT_DYNALITE_PARSE_LAYOUT
