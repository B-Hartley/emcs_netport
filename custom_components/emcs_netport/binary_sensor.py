from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import EmcsCoordinator


@dataclass(frozen=True)
class _SensorDef:
    key: str
    name: str


SENSORS = [
    _SensorDef("armed", "Work Alarm Armed"),
    _SensorDef("triggered", "Work Alarm Triggered"),
    _SensorDef("trouble", "Work Alarm Trouble"),
]


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: EmcsCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [EmcsBinarySensor(coordinator, entry, s) for s in SENSORS],
        update_before_add=True,
    )


class EmcsBinarySensor(BinarySensorEntity):
    def __init__(
        self, coordinator: EmcsCoordinator, entry: ConfigEntry, sdef: _SensorDef
    ):
        self.coordinator = coordinator
        self.entry = entry
        self.sdef = sdef
        self._attr_unique_id = f"{entry.entry_id}_{sdef.key}"
        self._attr_name = sdef.name

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def is_on(self) -> bool | None:
        d = self.coordinator.data
        if d is None:
            return None
        return bool(getattr(d, self.sdef.key))

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data
        if d is None:
            return {}

        # Useful context for automations
        return {
            "alarm_panel_state": hass_state_from(d),
            "last_event_title": d.last_event.title if d.last_event else None,
            "last_event_time": d.last_event.occurred_at.isoformat()
            if d.last_event
            else None,
        }

    async def async_update(self) -> None:
        await self.coordinator.async_request_refresh()


def hass_state_from(d) -> str:
    if d.triggered:
        return "triggered"
    if d.armed:
        return "armed_away"
    return "disarmed"
