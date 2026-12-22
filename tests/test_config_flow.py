"""Exercise the user, options and reauthentication flows via Home Assistant."""

from datetime import timedelta

import pytest
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntryState,
)
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir

from custom_components.emcs_netport.api import InvalidAuth, NetportError
from custom_components.emcs_netport.const import DOMAIN

CREDENTIALS = {"username": "Office", "password": "test"}


@pytest.mark.parametrize(
    ("failure", "error"),
    [
        (InvalidAuth, "invalid_auth"),
        (NetportError, "cannot_connect"),
        (None, "invalid_auth"),
    ],
)
async def test_recovery(hass, history, failure, error):
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    history.side_effect = failure
    result = await flow.async_configure(
        result["flow_id"], {**CREDENTIALS, "username": "Office" if failure else "  "}
    )
    assert result["errors"] == {"base": error}
    assert not hass.config_entries.async_entries(DOMAIN)

    history.side_effect = None
    result = await flow.async_configure(
        result["flow_id"], {**CREDENTIALS, "username": " Office "}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.unique_id == "office"
    assert entry.data == CREDENTIALS
    assert entry.options == {"scan_interval": 60, "extra_pages": 0}
    assert entry.state is ConfigEntryState.LOADED


async def test_duplicate(hass, entry, history):
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_USER},
        data={**CREDENTIALS, "username": " OFFICE "},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert hass.config_entries.async_entries(DOMAIN) == [entry]


async def test_options(hass, entry, history):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    flow = hass.config_entries.options
    result = await flow.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    options = {"scan_interval": 120, "extra_pages": 2, "suppress_test_fire": True}
    result = await flow.async_configure(result["flow_id"], options)
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == options
    assert entry.runtime_data.update_interval == timedelta(seconds=120)
    history.assert_awaited_with("Office", "old", extra_pages=2)


async def test_reauth(hass, entry, history):
    history.side_effect = InvalidAuth
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flow = hass.config_entries.flow
    [progress] = flow.async_progress_by_handler(DOMAIN)
    assert progress["step_id"] == "reauth_confirm"
    result = await flow.async_configure(progress["flow_id"], {"password": "bad"})
    assert result["errors"] == {"base": "invalid_auth"}
    assert entry.data["password"] == "old"
    history.side_effect = None
    result = await flow.async_configure(result["flow_id"], {"password": "test"})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data == CREDENTIALS
    assert entry.state is ConfigEntryState.LOADED


async def test_reauth_during_poll(hass, entry, history):
    """Renew credentials in place after authentication expires during polling."""
    options = {"scan_interval": 180, "extra_pages": 2}
    hass.config_entries.async_update_entry(entry, options=options)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    [panel] = hass.states.async_all("alarm_control_panel")

    history.side_effect = InvalidAuth
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(panel.entity_id).state == "unavailable"
    registry = ir.async_get(hass)
    issue_id = f"config_entry_reauth_{DOMAIN}_{entry.entry_id}"
    assert registry.async_get_issue("homeassistant", issue_id) is not None
    flow = hass.config_entries.flow
    [progress] = flow.async_progress_by_handler(DOMAIN)
    assert progress["step_id"] == "reauth_confirm"

    history.side_effect = NetportError
    result = await flow.async_configure(progress["flow_id"], {"password": "test"})
    assert result["errors"] == {"base": "cannot_connect"}
    assert entry.data["password"] == "old"

    history.side_effect = None
    result = await flow.async_configure(progress["flow_id"], {"password": "test"})
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert hass.config_entries.async_entries(DOMAIN) == [entry]
    assert entry.unique_id == "office"
    assert entry.data == CREDENTIALS
    assert entry.options == options
    history.assert_awaited_with("Office", "test", extra_pages=2)
    assert hass.states.get(panel.entity_id).state == "armed_away"
    assert registry.async_get_issue("homeassistant", issue_id) is None


@pytest.mark.parametrize(
    ("failure", "error"),
    [(InvalidAuth, "invalid_auth"), (NetportError, "cannot_connect")],
)
async def test_reconfigure(hass, entry, history, failure, error):
    """Rotate a password in place and recover from a failed validation."""
    options = {"scan_interval": 120, "extra_pages": 1}
    hass.config_entries.async_update_entry(entry, options=options)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    [panel] = hass.states.async_all("alarm_control_panel")
    flow = hass.config_entries.flow
    result = await flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    assert result["step_id"] == "reconfigure"
    assert set(result["data_schema"].schema) == {"password"}
    history.side_effect = failure
    result = await flow.async_configure(result["flow_id"], {"password": "bad"})
    assert result["errors"] == {"base": error}
    assert entry.data["password"] == "old"
    assert hass.states.get(panel.entity_id).state == "armed_away"

    history.side_effect = None
    result = await flow.async_configure(result["flow_id"], {"password": "test"})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert hass.config_entries.async_entries(DOMAIN) == [entry]
    assert entry.unique_id == "office"
    assert entry.options == options
    assert entry.data == CREDENTIALS
    history.assert_awaited_with("Office", "test", extra_pages=1)
    assert hass.states.get(panel.entity_id).state == "armed_away"


def test_legacy_forms(monkeypatch):
    """Check older Home Assistant forms when Probatio isn't installed."""
    import runpy
    import sys

    import voluptuous

    monkeypatch.setitem(sys.modules, "probatio", None)
    monkeypatch.delitem(
        sys.modules, "custom_components.emcs_netport.schemas", raising=False
    )
    forms = runpy.run_module("custom_components.emcs_netport.schemas")
    assert forms["USER_SCHEMA"](CREDENTIALS) == CREDENTIALS
    assert forms["PASSWORD_SCHEMA"]({"password": "test"}) == {"password": "test"}
    options = forms["options_schema"](90, 2)
    assert options({}) == {
        "scan_interval": 90,
        "extra_pages": 2,
        "suppress_test_fire": False,
    }
    with pytest.raises(voluptuous.Invalid):
        options({"extra_pages": 11})
