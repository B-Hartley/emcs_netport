"""Read-only NetPort binary sensors."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import EmcsConfigEntry
from .entity import EmcsEntity

PARALLEL_UPDATES = 0
SENSORS = ("armed", "triggered", "trouble")


async def async_setup_entry(
    hass: HomeAssistant, entry: EmcsConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the account sensors."""
    async_add_entities(EmcsBinarySensor(entry, key) for key in SENSORS)


class EmcsBinarySensor(EmcsEntity, BinarySensorEntity):
    """One flag derived from the account's history."""

    def __init__(self, entry: EmcsConfigEntry, key: str) -> None:
        super().__init__(entry, key)
        self._attr_translation_key = self._key = key
        if key == "trouble":
            self._attr_device_class = BinarySensorDeviceClass.PROBLEM
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool | None:
        return getattr(self.coordinator.data, self._key)

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data

        # Useful context for automations
        return {
            "alarm_panel_state": d.alarm_state,
            "last_event_title": d.last_event.title if d.last_event else None,
            "last_event_time": d.last_event.occurred_at.isoformat()
            if d.last_event
            else None,
        }
