"""Timestamps for account activity and service windows."""

from datetime import datetime

from homeassistant.components.sensor import SensorEntity
from homeassistant.components.sensor.const import SensorDeviceClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import EmcsConfigEntry
from .entity import EmcsEntity

PARALLEL_UPDATES = 0
SENSORS = (
    "last_event_time",
    "last_trigger",
    "last_trouble",
    "last_armed",
    "last_disarmed",
    "last_fire_test",
    "fire_test_end",
    "last_successful_update",
)


async def async_setup_entry(
    hass: HomeAssistant, entry: EmcsConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Register timestamps with stable account-specific IDs."""
    async_add_entities(
        [*(EmcsTimestamp(entry, key) for key in SENSORS), Failures(entry)]
    )


class Failures(EmcsEntity, SensorEntity):
    """Consecutive failed requests since the most recent successful poll."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "consecutive_failures"
    _attr_available = True

    def __init__(self, entry: EmcsConfigEntry) -> None:
        super().__init__(entry, "consecutive_failures")

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> int:
        return self.coordinator.failures


class EmcsTimestamp(EmcsEntity, SensorEntity):
    """Report the timestamp of the latest matching event."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, entry: EmcsConfigEntry, key: str) -> None:
        super().__init__(entry, key)
        self._attr_translation_key = self._key = key

    @property
    def available(self) -> bool:
        return self._key == "last_successful_update" or super().available

    @property
    def native_value(self) -> datetime | None:
        data = self.coordinator.data
        if self._key == "last_successful_update":
            return data.updated
        if self._key == "last_event_time":
            return data.last_event.occurred_at
        if self._key in ("last_fire_test", "fire_test_end"):
            if not (window := data.windows.get("fire_test")):
                return None
            return window.start if self._key == "last_fire_test" else window.end
        event = data.latest.get(self._key)
        return event.occurred_at if event else None
