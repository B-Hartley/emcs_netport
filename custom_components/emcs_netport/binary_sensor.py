"""Read-only NetPort binary sensors."""

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import EmcsConfigEntry
from .entity import EmcsEntity
from .history import ALARMS, CHANNEL, FAULTS, TRANSPORT, WINDOWS

PARALLEL_UPDATES = 0
SUMMARY = ("armed", "triggered", "trouble")
SENSORS = (*SUMMARY, *sorted(ALARMS | FAULTS), *WINDOWS, "update_failed")


async def async_setup_entry(
    hass: HomeAssistant, entry: EmcsConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the account sensors."""
    async_add_entities(EmcsBinarySensor(entry, key) for key in SENSORS)


class EmcsBinarySensor(EmcsEntity, BinarySensorEntity):
    """A condition and its most recent matching history record."""

    def __init__(self, entry: EmcsConfigEntry, key: str) -> None:
        super().__init__(entry, key)
        self._attr_translation_key = self._key = key
        if key in FAULTS or key in ("trouble", "update_failed"):
            self._attr_device_class = BinarySensorDeviceClass.PROBLEM
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        elif key == "tamper_alarm":
            self._attr_device_class = BinarySensorDeviceClass.TAMPER

    @property
    def available(self) -> bool:
        return self._key == "update_failed" or super().available

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data
        if self._key == "update_failed":
            return not self.coordinator.last_update_success
        if self._key == "armed":
            return data.armed
        if self._key == "triggered":
            return data.triggered
        if self._key == "trouble":
            return data.trouble
        if window := data.windows.get(self._key):
            return window.start <= dt_util.utcnow() < window.end
        if self._key not in data.latest:
            return None
        return self._key in data.active

    @property
    def extra_state_attributes(self) -> dict[str, str | int | None]:
        data = self.coordinator.data
        if self._key in SUMMARY:
            return {
                "alarm_panel_state": data.alarm_state,
                "last_event_title": data.last_event.title,
                "last_event_time": data.last_event.occurred_at.isoformat(),
            }
        event = data.latest.get(self._key)
        if not event:
            return {}
        attrs: dict[str, str | int | None] = {
            "last_event_title": event.title,
            "last_event_time": event.occurred_at.isoformat(),
            "detail": event.detail,
        }
        if channel := CHANNEL.search(event.detail):
            attrs["channel"] = int(channel[1])
        if transport := TRANSPORT.search(event.detail):
            attrs["transport"] = transport[1]
        if window := data.windows.get(self._key):
            attrs.update(
                start=window.start.isoformat(),
                end=window.end.isoformat(),
                source=window.source,
            )
        return attrs
