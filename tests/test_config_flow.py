"""Tests for the Control4 config flow."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries, data_entry_flow
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.control4 import config_flow
from custom_components.control4.const import (
    CONF_CONTROLLER_UNIQUE_ID,
    CONF_ENTITY_PREPEND_PARENT_NAME,
    DOMAIN,
)

CONTROLLER_UNIQUE_ID = "C4-SR260_C4-SR260_001122334455"
CONTROLLER_MAC = "00:11:22:33:44:55"

USER_INPUT = {
    config_flow._FORM_LABEL_HOST: "1.2.3.4",
    config_flow._FORM_LABEL_USERNAME: "user@example.com",
    config_flow._FORM_LABEL_PASSWORD: "hunter2",
}


async def _authenticate_ok(self):
    """Stand in for Control4Validator.authenticate that always succeeds."""
    self.controller_unique_id = CONTROLLER_UNIQUE_ID
    self.director_bearer_token = "token"
    return True


async def test_user_flow_success(hass):
    """A valid host/username/password creates a config entry."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "user"

    with (
        patch.object(config_flow.Control4Validator, "authenticate", _authenticate_ok),
        patch.object(
            config_flow.Control4Validator,
            "connect_to_director",
            AsyncMock(return_value=True),
        ),
        patch(
            "custom_components.control4.async_setup_entry",
            AsyncMock(return_value=True),
        ),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )
        await hass.async_block_till_done()

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert result["title"] == CONTROLLER_UNIQUE_ID
    assert result["data"][CONF_CONTROLLER_UNIQUE_ID] == CONTROLLER_UNIQUE_ID
    assert result["result"].unique_id == CONTROLLER_MAC


def _patch_validator(authenticate, connect_to_director=True):
    """Patch Control4Validator with the given authenticate behaviour."""
    return (
        patch.object(config_flow.Control4Validator, "authenticate", authenticate),
        patch.object(
            config_flow.Control4Validator,
            "connect_to_director",
            AsyncMock(return_value=connect_to_director),
        ),
        patch(
            "custom_components.control4.async_setup_entry",
            AsyncMock(return_value=True),
        ),
    )


FORM_ERRORS = [
    (AsyncMock(return_value=False), True, config_flow._ERROR_INVALID_AUTH),
    (
        AsyncMock(side_effect=config_flow.CannotConnect),
        True,
        config_flow._ERROR_CANNOT_CONNECT,
    ),
    (_authenticate_ok, False, config_flow._ERROR_CANNOT_CONNECT),
    (AsyncMock(side_effect=ValueError), True, config_flow._ERROR_UNKNOWN),
]


@pytest.mark.parametrize(("authenticate", "director_ok", "error"), FORM_ERRORS)
async def test_user_flow_errors_recover(hass, authenticate, director_ok, error):
    """A form error is shown, and the flow still completes on the next try."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    auth_patch, director_patch, setup_patch = _patch_validator(
        authenticate, director_ok
    )
    with auth_patch, director_patch:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )

    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["errors"] == {"base": error}

    auth_patch, director_patch, setup_patch = _patch_validator(_authenticate_ok)
    with auth_patch, director_patch, setup_patch:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )
        await hass.async_block_till_done()

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == CONTROLLER_MAC


async def test_user_flow_already_configured(hass):
    """A second controller with the same MAC address aborts the flow."""
    with (
        patch.object(config_flow.Control4Validator, "authenticate", _authenticate_ok),
        patch.object(
            config_flow.Control4Validator,
            "connect_to_director",
            AsyncMock(return_value=True),
        ),
        patch(
            "custom_components.control4.async_setup_entry",
            AsyncMock(return_value=True),
        ),
    ):
        first = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        first = await hass.config_entries.flow.async_configure(
            first["flow_id"], USER_INPUT
        )
        await hass.async_block_till_done()
        assert first["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY

        second = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        second = await hass.config_entries.flow.async_configure(
            second["flow_id"], USER_INPUT
        )

    assert second["type"] == data_entry_flow.FlowResultType.ABORT
    assert second["reason"] == config_flow._ABORT_ALREADY_CONFIGURED


def _add_entry(hass, password="old-password") -> MockConfigEntry:
    """Add a configured Control4 entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=CONTROLLER_MAC,
        title=CONTROLLER_UNIQUE_ID,
        data={
            CONF_HOST: "1.2.3.4",
            CONF_USERNAME: "user@example.com",
            CONF_PASSWORD: password,
            CONF_CONTROLLER_UNIQUE_ID: CONTROLLER_UNIQUE_ID,
        },
    )
    entry.add_to_hass(hass)
    return entry


async def test_reauth_flow(hass):
    """Reauth shows a form error, then updates the entry with new credentials."""
    entry = _add_entry(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "user_reauth"

    auth_patch, director_patch, _ = _patch_validator(AsyncMock(return_value=False))
    with auth_patch, director_patch:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )
    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["errors"] == {"base": config_flow._ERROR_INVALID_AUTH}

    auth_patch, director_patch, setup_patch = _patch_validator(_authenticate_ok)
    with auth_patch, director_patch, setup_patch:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )
        await hass.async_block_till_done()

    assert result["type"] == data_entry_flow.FlowResultType.ABORT
    assert result["reason"] == config_flow._ABORT_REAUTH_SUCCESSFUL
    assert entry.data[CONF_PASSWORD] == "hunter2"


async def test_reauth_flow_different_controller(hass):
    """Reauth with an account for a different controller is rejected."""
    entry = _add_entry(hass)
    result = await entry.start_reauth_flow(hass)

    async def _authenticate_other(self):
        self.controller_unique_id = "C4-SR260_C4-SR260_665544332211"
        self.director_bearer_token = "token"
        return True

    auth_patch, director_patch, _ = _patch_validator(_authenticate_other)
    with auth_patch, director_patch:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )

    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["errors"] == {"base": config_flow._ERROR_REAUTH_FAILED}
    assert entry.data[CONF_PASSWORD] == "old-password"


async def test_options_flow_configure(hass):
    """The configure options step saves the submitted options."""
    entry = _add_entry(hass)
    entry.runtime_data = {}

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"Settings": "configure"}
    )
    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "configure"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SCAN_INTERVAL: 60, CONF_ENTITY_PREPEND_PARENT_NAME: False},
    )

    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_SCAN_INTERVAL] == 60
    assert entry.options[CONF_ENTITY_PREPEND_PARENT_NAME] is False
