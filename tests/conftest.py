"""Fixtures for isolated Home Assistant tests."""

from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.emcs_netport.api import _parse_history_fragments
from custom_components.emcs_netport.const import DOMAIN


@pytest.fixture(autouse=True)
def enable_component(enable_custom_integrations):
    """Allow Home Assistant to discover the custom component."""


@pytest.fixture
def entry(hass):
    """A previously configured account."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="office",
        data={"username": "Office", "password": "old"},
        minor_version=2,
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def history():
    """Simulate only the external API boundary."""
    events = _parse_history_fragments(
        [
            '<h2>12 June 2026</h2><div class="noMedia"><p>09:20 - Signal Close</p><p>System Set</p></div>'
        ]
    )
    with patch(
        "custom_components.emcs_netport.api.EmcsNetportApi.async_fetch_history",
        return_value=events,
    ) as fetch:
        yield fetch
