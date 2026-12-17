"""Tests for the Control4 area/floor table and apply helpers."""

from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.control4.const import CONF_DIRECTOR_ALL_ITEMS, DOMAIN
from custom_components.control4.location_floor import (
    async_apply_area_floor_to_ha,
    async_build_location_floor_table,
)

DIRECTOR_ALL_ITEMS = [
    {"id": 10, "name": "Kitchen Dimmer", "roomName": "Kitchen", "floorName": "Main"},
    {"id": 11, "name": "Kitchen Light", "parentId": 10},
]


def _setup_entry_with_light(hass) -> MockConfigEntry:
    """Add an entry whose runtime_data holds Director items, plus one light entity."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id="00:11:22:33:44:55")
    entry.add_to_hass(hass)
    entry.runtime_data = {CONF_DIRECTOR_ALL_ITEMS: DIRECTOR_ALL_ITEMS}

    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "10")},
        name="Kitchen Dimmer",
    )
    er.async_get(hass).async_get_or_create(
        "light",
        DOMAIN,
        "11",
        config_entry=entry,
        device_id=device.id,
        original_name="Kitchen Light",
    )
    return entry


async def test_build_table_reads_runtime_data(hass):
    """Show table builds rows from entry.runtime_data."""
    entry = _setup_entry_with_light(hass)

    rows = await async_build_location_floor_table(hass, entry)

    assert len(rows) == 1
    assert rows[0]["id"] == 11
    assert rows[0]["c4_room"] == "Kitchen"
    assert rows[0]["c4_floor"] == "Main"


async def test_apply_assigns_device_area(hass):
    """Apply creates the C4 room as an HA area and assigns the device to it."""
    entry = _setup_entry_with_light(hass)

    summary = await async_apply_area_floor_to_ha(hass, entry)

    assert summary["created_areas"] == ["Kitchen"]
    assert summary["updated_devices"] == 1
    assert summary["mismatched_after_apply"] == 0
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "10")})
    assert ar.async_get(hass).async_get_area(device.area_id).name == "Kitchen"
