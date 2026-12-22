"""Read-only EMCS NetPort alarm monitoring."""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import CONF_EXTRA_PAGES, CONF_SCAN_INTERVAL
from .coordinator import EmcsConfigEntry, EmcsCoordinator

PLATFORMS = (Platform.ALARM_CONTROL_PANEL, Platform.BINARY_SENSOR, Platform.SENSOR)


async def async_migrate_entry(hass: HomeAssistant, entry: EmcsConfigEntry) -> bool:
    """Move legacy polling settings into options, keeping user overrides."""
    if entry.version != 1:
        return False
    if entry.minor_version < 2:
        data = dict(entry.data)
        options = dict(entry.options)
        for key in (CONF_SCAN_INTERVAL, CONF_EXTRA_PAGES):
            if key in data:
                options.setdefault(key, data.pop(key))
        hass.config_entries.async_update_entry(
            entry, data=data, options=options, minor_version=2
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EmcsConfigEntry) -> bool:
    """Validate the connection before adding any entities."""
    coordinator = EmcsCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EmcsConfigEntry) -> bool:
    """Unload all entities and their coordinator listeners."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
