from __future__ import annotations

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
)
from homeassistant.components.alarm_control_panel.const import AlarmControlPanelState
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import EmcsCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: EmcsCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([EmcsAlarmEntity(coordinator, entry)], update_before_add=True)


class EmcsAlarmEntity(AlarmControlPanelEntity):
    _attr_supported_features = AlarmControlPanelEntityFeature(0)  # read-only

    def __init__(self, coordinator: EmcsCoordinator, entry: ConfigEntry):
        self.coordinator = coordinator
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_alarm"
        self._attr_name = "Work Alarm"

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def state(self) -> str | None:
        d = self.coordinator.data
        if d is None:
            return None
        if d.triggered:
            return AlarmControlPanelState.TRIGGERED
        if d.armed:
            return AlarmControlPanelState.ARMED_AWAY
        return AlarmControlPanelState.DISARMED

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data
        if d is None:
            return {}

        def ev(ev):
            if not ev:
                return None
            return {
                "occurred_at": ev.occurred_at.isoformat(),
                "title": ev.title,
                "detail": ev.detail,
            }

        return {
            "armed": d.armed,
            "triggered": d.triggered,
            "trouble": d.trouble,
            "last_event": ev(d.last_event),
            "last_openclose": ev(d.last_openclose),
            "last_trigger": ev(d.last_trigger),
            "last_trouble": ev(d.last_trouble),
            "last_restore": ev(d.last_restore),
        }

    async def async_update(self) -> None:
        await self.coordinator.async_request_refresh()
