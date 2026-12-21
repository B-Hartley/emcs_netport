"""Shared NetPort entity behavior."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EmcsConfigEntry, EmcsCoordinator


class EmcsEntity(CoordinatorEntity[EmcsCoordinator]):
    """Subscribe to a single coordinator per NetPort account."""

    _attr_has_entity_name = True

    def __init__(self, entry: EmcsConfigEntry, key: str) -> None:
        super().__init__(entry.runtime_data)
        # Preserve the unique IDs used before device grouping.
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="EMCS NetPort Alarm",
            manufacturer="EMCS",
        )
