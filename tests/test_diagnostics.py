"""Verify that diagnostics remain safe to share during failures."""

from custom_components.emcs_netport.api import NetportError
from custom_components.emcs_netport.diagnostics import (
    async_get_config_entry_diagnostics,
)


async def test_diagnostics(hass, entry, history):
    """Export only aggregate fields without causing a new poll."""
    hass.config_entries.async_update_entry(
        entry, options={"extra_pages": 2, "scan_interval": 180, "other": "private"}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    expected = {
        "poll_interval_seconds": 180,
        "extra_pages": 2,
        "last_update_success": True,
        "last_successful_event_count": 1,
    }
    assert await async_get_config_entry_diagnostics(hass, entry) == expected
    history.assert_awaited_once()
    history.side_effect = NetportError("sensitive portal error")
    await entry.runtime_data.async_refresh()
    expected["last_update_success"] = False
    assert await async_get_config_entry_diagnostics(hass, entry) == expected
    assert history.await_count == 2

    entry.runtime_data.update_interval = None
    expected["poll_interval_seconds"] = None
    assert await async_get_config_entry_diagnostics(hass, entry) == expected
