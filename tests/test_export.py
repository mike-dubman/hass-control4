"""Tests for the Control4 Director export payload and download view."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.control4 import config_flow
from custom_components.control4.const import (
    CONF_DIRECTOR_ALL_ITEMS,
    CONTROL4_ENTITY_TYPE,
    DOMAIN,
)

DIRECTOR_ALL_ITEMS = [
    {"id": 10, "type": CONTROL4_ENTITY_TYPE, "name": "Kitchen Dimmer"},
    {"id": 11, "type": CONTROL4_ENTITY_TYPE, "name": "Broken Dimmer"},
    {"id": 20, "proxy": "dynalite_trigger", "name": "Dynalite"},
    {"id": 30, "links": [{"href": "/api/v1/items/30/properties"}], "name": "Keypad"},
    {"id": 40, "name": "Room"},
]


def _add_entry(hass, runtime_data) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="00:11:22:33:44:55")
    entry.add_to_hass(hass)
    entry.runtime_data = runtime_data
    return entry


async def _get_variables(hass, entry, item_id):
    if item_id == 11:
        raise ValueError("unreachable")
    return {"LIGHT_LEVEL": 50}


async def test_payload(hass):
    """The payload adds variables and properties to the Director items."""
    entry = _add_entry(hass, {CONF_DIRECTOR_ALL_ITEMS: DIRECTOR_ALL_ITEMS})
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "10")}
    )
    er.async_get(hass).async_get_or_create(
        "light", DOMAIN, "10", config_entry=entry, device_id=device.id
    )
    er.async_get(hass).async_get_or_create("light", "other", "10")

    with (
        patch.object(config_flow, "director_get_entry_variables", _get_variables),
        patch.object(
            config_flow,
            "director_get_item_properties",
            AsyncMock(return_value={"area": 1}),
        ),
    ):
        payload = await config_flow.build_control4_export_payload(hass, entry.entry_id)

    items = {item["id"]: item for item in payload["items"]}
    assert items[10]["variables"] == {"LIGHT_LEVEL": 50}
    assert items[11]["variables"] == {"_error": "unreachable"}
    assert items[20]["properties"] == {"area": 1}
    assert items[30]["properties"] == {"area": 1}
    assert "variables" not in items[40] and "properties" not in items[40]
    assert payload["meta"] == {"ha_device_count": 1, "ha_entities": {DOMAIN: 1}}


async def test_payload_not_available(hass):
    """No payload for an unknown entry or an entry without loaded data."""
    assert await config_flow.build_control4_export_payload(hass, "missing") is None

    entry = _add_entry(hass, {})
    assert await config_flow.build_control4_export_payload(hass, entry.entry_id) is None

    entry.runtime_data = {CONF_DIRECTOR_ALL_ITEMS: []}
    assert await config_flow.build_control4_export_payload(hass, entry.entry_id) is None


def _request(hass, query):
    request = MagicMock()
    request.app = {"hass": hass}
    request.query = query
    return request


async def test_view(hass):
    """The view serves the payload as a JSON download."""
    view = config_flow.Control4ExportView()
    with patch.object(
        config_flow,
        "build_control4_export_payload",
        AsyncMock(return_value={"items": [{"id": 10}]}),
    ):
        response = await view.get(_request(hass, {"entry_id": "abc"}))

    assert response.status == 200
    assert json.loads(response.body.decode()) == {"items": [{"id": 10}]}
    assert "attachment" in response.headers["Content-Disposition"]


async def test_view_errors(hass):
    """The view rejects a missing entry_id and reports unavailable data."""
    view = config_flow.Control4ExportView()

    response = await view.get(_request(hass, {}))
    assert response.status == 400

    with patch.object(
        config_flow, "build_control4_export_payload", AsyncMock(return_value=None)
    ):
        response = await view.get(_request(hass, {"entry_id": "abc"}))
    assert response.status == 503

    with patch.object(
        config_flow,
        "build_control4_export_payload",
        AsyncMock(return_value={"items": [{1, 2}]}),
    ), patch.object(config_flow.json, "dumps", side_effect=TypeError("bad")):
        response = await view.get(_request(hass, {"entry_id": "abc"}))
    assert response.status == 500
