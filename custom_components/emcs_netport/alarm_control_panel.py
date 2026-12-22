"""NetPort alarm panel."""

from __future__ import annotations

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
)
from homeassistant.components.alarm_control_panel.const import (
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import HistoryEvent
from .const import DOMAIN
from .coordinator import EmcsConfigEntry
from .entity import EmcsEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: EmcsConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([EmcsAlarmEntity(entry, "alarm")])


class EmcsAlarmEntity(EmcsEntity, AlarmControlPanelEntity):
    """Read-only panel showing the latest known state."""

    _attr_supported_features = AlarmControlPanelEntityFeature(0)
    _attr_name = None

    @property
    def alarm_state(self) -> AlarmControlPanelState | None:
        return self.coordinator.data.alarm_state

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        """Home Assistant exposes disarm even without alarm feature flags."""
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="read_only_panel"
        )

    @property
    def extra_state_attributes(
        self,
    ) -> dict[str, list[str] | bool | dict[str, str] | None]:
        d = self.coordinator.data

        def serialize_event(ev: HistoryEvent | None) -> dict[str, str] | None:
            if not ev:
                return None
            return {
                "occurred_at": ev.occurred_at.isoformat(),
                "title": ev.title,
                "detail": ev.detail,
            }

        return {
            "active_conditions": sorted(d.active),
            "last_service_change": serialize_event(d.latest.get("service_change")),
            "last_service_report": serialize_event(d.latest.get("service_report")),
            "armed": d.armed,
            "triggered": d.triggered,
            "fire_alarm_suppressed": d.fire_alarm_suppressed,
            "trouble": d.trouble,
            "last_event": serialize_event(d.last_event),
            "last_openclose": serialize_event(d.latest.get("armed")),
            "last_trigger": serialize_event(d.latest.get("last_trigger")),
            "last_trouble": serialize_event(d.latest.get("last_trouble")),
            "last_restore": serialize_event(d.latest.get("last_restore")),
        }
