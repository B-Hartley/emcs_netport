"""Read-only EMCS NetPort alarm monitoring."""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CONF_EXTRA_PAGES, CONF_SCAN_INTERVAL, DOMAIN
from .coordinator import EmcsConfigEntry, EmcsCoordinator
from .snapshot import storage

PLATFORMS = (Platform.ALARM_CONTROL_PANEL, Platform.BINARY_SENSOR, Platform.SENSOR)


# Only migrate unambiguous legacy names owned by this specific entry.
LEGACY = {
    "adsl_failure": "adsl_fault",
    "gprs_failure": "mobile_fault",
    "central_polling_failure": "central_polling_fault",
    "intruder_alarm_triggered": "intruder_alarm",
    "confirmed_intruder_alarm_triggered": "confirmed_intruder",
    "fire_alarm_triggered": "fire_alarm",
    "fire_alarm_test_in_progress": "fire_test",
    "latest_data_update_failed": "update_failed",
}


def migrate_entities(hass: HomeAssistant, entry: EmcsConfigEntry) -> None:
    """Preserve existing automation references without clobbering current IDs."""
    registry = er.async_get(hass)
    for old, new in LEGACY.items():
        entity_id = f"binary_sensor.work_alarm_{old}"
        entity = registry.async_get(entity_id)
        unique_id = f"{entry.entry_id}_{new}"
        if (
            entity
            and entity.platform == DOMAIN
            and entity.config_entry_id == entry.entry_id
            and entity.device_id is None
            and not registry.async_get_entity_id("binary_sensor", DOMAIN, unique_id)
        ):
            registry.async_update_entity(entity_id, new_unique_id=unique_id)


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
    if entry.minor_version < 3:
        migrate_entities(hass, entry)
        hass.config_entries.async_update_entry(entry, minor_version=3)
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


async def async_remove_entry(hass: HomeAssistant, entry: EmcsConfigEntry) -> None:
    """Forget this account's cached evidence on removal."""
    await storage(hass, entry.entry_id).async_remove()
