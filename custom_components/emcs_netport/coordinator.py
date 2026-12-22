"""Poll NetPort once per account and derive alarm states from newest-first history."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import timedelta

from homeassistant.components.alarm_control_panel.const import AlarmControlPanelState
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import EmcsNetportApi, HistoryEvent, InvalidAuth, NetportError
from .const import (
    CONF_EXTRA_PAGES,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    DEFAULT_EXTRA_PAGES,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class AlarmDerived:
    event_count: int
    armed: bool | None
    triggered: bool
    trouble: bool
    last_event: HistoryEvent | None
    last_openclose: HistoryEvent | None
    last_trigger: HistoryEvent | None
    last_trouble: HistoryEvent | None
    last_restore: HistoryEvent | None

    @property
    def alarm_state(self) -> AlarmControlPanelState | None:
        """Return the same panel state for all entities."""
        if self.triggered:
            return AlarmControlPanelState.TRIGGERED
        if self.armed is None:
            return None
        if self.armed:
            return AlarmControlPanelState.ARMED_AWAY
        return AlarmControlPanelState.DISARMED


OPEN_RE = re.compile(r"^\s*Signal Open\s*$", re.IGNORECASE)
CLOSE_RE = re.compile(r"^\s*Signal Close\s*$", re.IGNORECASE)
# --- Restore detection: catches "Signal Restore", "Signal Fire Restore", etc.
RESTORE_RE = re.compile(r"\bRestore\b", re.IGNORECASE)

# --- Strong "alarm triggered" candidates
TRIGGER_RE = re.compile(
    r"\b("
    r"Signal\s+Fire\s+Alarm|"
    r"Alarm\s+Fire\s+Alarm|"
    r"Signal\s+Tamper\s+Alarm|"
    r"Signal\s+Intruder|"
    r"Confirmed\s+Intr"
    r")\b",
    re.IGNORECASE,
)

# --- Trouble candidates
TROUBLE_RE = re.compile(
    r"\b("
    r"Signal\s+Fault|"
    r"Signal\s+Fire\s+Fault|"
    r"Signal\s+Zone\s+Omit|"
    r"Service\s+Level\s+Change|"
    r"Service\s+Level\s+Report|"
    r"temp\s+out"
    r")\b",
    re.IGNORECASE,
)


def _first(
    events: Iterable[HistoryEvent], predicate: Callable[[HistoryEvent], object]
) -> HistoryEvent | None:
    """Return first event matching predicate (events are newest->oldest)."""
    for ev in events:
        if predicate(ev):
            return ev
    return None


type EmcsConfigEntry = ConfigEntry[EmcsCoordinator]


class EmcsCoordinator(DataUpdateCoordinator[AlarmDerived]):
    """Coordinator that fetches events and derives alarm states."""

    def __init__(self, hass: HomeAssistant, entry: EmcsConfigEntry) -> None:
        self.entry = entry
        self.api = EmcsNetportApi(async_create_clientsession(hass))

        scan = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name="EMCS NetPort Alarm",
            update_interval=timedelta(seconds=scan),
        )

    async def _async_update_data(self) -> AlarmDerived:
        username = self.entry.data[CONF_USERNAME]
        password = self.entry.data[CONF_PASSWORD]
        extra_pages = self.entry.options.get(CONF_EXTRA_PAGES, DEFAULT_EXTRA_PAGES)

        try:
            events = await self.api.async_fetch_history(
                username, password, extra_pages=extra_pages
            )
        except InvalidAuth as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except NetportError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="history_unavailable"
            ) from err

        last_event = events[0] if events else None

        # --- Armed/disarmed from newest Open/Close
        last_openclose = _first(
            events, lambda ev: OPEN_RE.search(ev.title) or CLOSE_RE.search(ev.title)
        )

        # A short history may not include the most recent arming event.
        armed = bool(CLOSE_RE.search(last_openclose.title)) if last_openclose else None

        # --- Latest restore (any restore-type)
        last_restore = _first(events, lambda ev: RESTORE_RE.search(ev.title))

        # --- Triggered: newest strong alarm newer than newest restore (or no restore exists)
        last_trigger = _first(
            events,
            lambda ev: TRIGGER_RE.search(ev.title) and not RESTORE_RE.search(ev.title),
        )

        triggered = False
        if last_trigger:
            triggered = (last_restore is None) or (
                last_trigger.occurred_at > last_restore.occurred_at
            )

        # --- Trouble: newest trouble newer than newest restore, but don't show trouble if triggered is active
        last_trouble = _first(
            events,
            lambda ev: TROUBLE_RE.search(ev.title) and not RESTORE_RE.search(ev.title),
        )

        trouble = False
        if last_trouble and not triggered:
            trouble = (last_restore is None) or (
                last_trouble.occurred_at > last_restore.occurred_at
            )

        return AlarmDerived(
            event_count=len(events),
            armed=armed,
            triggered=triggered,
            trouble=trouble,
            last_event=last_event,
            last_openclose=last_openclose,
            last_trigger=last_trigger,
            last_trouble=last_trouble,
            last_restore=last_restore,
        )
