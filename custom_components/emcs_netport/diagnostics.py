"""Privacy-preserving diagnostics for EMCS NetPort."""

from typing import Any

from homeassistant.core import HomeAssistant

from .const import CONF_EXTRA_PAGES, DEFAULT_EXTRA_PAGES
from .coordinator import EmcsConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EmcsConfigEntry
) -> dict[str, Any]:
    """Only export known-safe fields. Never serialize account or event data."""
    coordinator = entry.runtime_data
    interval = coordinator.update_interval
    return {
        "poll_interval_seconds": interval.total_seconds()
        if interval is not None
        else None,
        "extra_pages": entry.options.get(CONF_EXTRA_PAGES, DEFAULT_EXTRA_PAGES),
        "last_update_success": coordinator.last_update_success,
        "last_successful_event_count": coordinator.data.event_count,
    }
