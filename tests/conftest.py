"""Fixtures for Control4 tests."""

from unittest.mock import patch

from homeassistant.helpers import aiohttp_client
import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations for every test in this package."""
    yield


@pytest.fixture(autouse=True)
def mock_clientsession():
    """Don't create HA's shared aiohttp session; the pyControl4 clients are mocked."""
    with patch.object(aiohttp_client, "async_get_clientsession"):
        yield
