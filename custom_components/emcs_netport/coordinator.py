"""DataUpdateCoordinator for EMCS NetPort.

This coordinator:
- logs in + pulls history (via api.py)
- derives:
  - armed/disarmed from latest Signal Open/Signal Close (System Unset/Set)
  - triggered from "strong alarm" events newer than latest restore
  - trouble from "fault/omit/temp out" events newer than latest restore (and not triggered)

Best-guess rules based on your samples:
- Armed:
  - Signal Close + "System Set" -> armed
  - Signal Open  + "System Unset" -> disarmed
  - fallback: Close->armed / Open->disarmed

- Triggered candidates (strong):
  - Signal Fire Alarm
  - Alarm Fire Alarm
  - Signal Tamper Alarm
  - Signal Intruder...
  - Confirmed Intr...

- Trouble candidates:
  - Signal Fault / Signal Fire Fault
  - Signal Zone Omit
  - Service Level Change/Report / temp out

- Clear candidates:
  - any title containing "Restore" (Signal Restore, Signal Fire Restore, etc.)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import logging
import re
from typing import Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import EmcsNetportApi, HistoryEvent
from .const import (
    CONF_USERNAME,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_EXTRA_PAGES,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_EXTRA_PAGES,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class AlarmDerived:
    armed: bool
    triggered: bool
    trouble: bool
    last_event: HistoryEvent | None
    last_openclose: HistoryEvent | None
    last_trigger: HistoryEvent | None
    last_trouble: HistoryEvent | None
    last_restore: HistoryEvent | None


# --- Open/Close detection (from your HTML)
OPEN_RE = re.compile(r"^\s*Signal Open\s*$", re.IGNORECASE)
CLOSE_RE = re.compile(r"^\s*Signal Close\s*$", re.IGNORECASE)
SET_RE = re.compile(r"\bSystem Set\b", re.IGNORECASE)
UNSET_RE = re.compile(r"\bSystem Unset\b", re.IGNORECASE)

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


def _first(events: Iterable[HistoryEvent], predicate) -> HistoryEvent | None:
    """Return first event matching predicate (events are newest->oldest)."""
    for ev in events:
        if predicate(ev):
            return ev
    return None


class EmcsCoordinator(DataUpdateCoordinator[AlarmDerived]):
    """Coordinator that fetches events and derives alarm states."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry):
        self.entry = entry
        self.api = EmcsNetportApi(hass)

        scan = entry.options.get(
            CONF_SCAN_INTERVAL,
            entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )
        super().__init__(
            hass,
            _LOGGER,
            name="EMCS NetPort Alarm",
            update_interval=timedelta(seconds=scan),
        )

    async def _async_update_data(self) -> AlarmDerived:
        username = self.entry.data[CONF_USERNAME]
        password = self.entry.data[CONF_PASSWORD]
        extra_pages = self.entry.options.get(
            CONF_EXTRA_PAGES, self.entry.data.get(CONF_EXTRA_PAGES, DEFAULT_EXTRA_PAGES)
        )

        try:
            events = await self.api.async_fetch_history(
                username, password, extra_pages=extra_pages
            )
        except Exception as e:
            raise UpdateFailed(str(e)) from e

        last_event = events[0] if events else None

        # --- Armed/disarmed from newest Open/Close
        last_openclose = _first(
            events, lambda ev: OPEN_RE.search(ev.title) or CLOSE_RE.search(ev.title)
        )

        armed = False
        if last_openclose:
            # Prefer the explicit System Set/Unset in detail
            if CLOSE_RE.search(last_openclose.title) and SET_RE.search(
                last_openclose.detail
            ):
                armed = True
            elif OPEN_RE.search(last_openclose.title) and UNSET_RE.search(
                last_openclose.detail
            ):
                armed = False
            else:
                # Fallback: close=open? no: close=>armed, open=>disarmed
                armed = bool(CLOSE_RE.search(last_openclose.title))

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

        # --- Debug logging (safe: no creds)
        _LOGGER.debug(
            "Derived state: armed=%s triggered=%s trouble=%s | last=%s",
            armed,
            triggered,
            trouble,
            f"{last_event.occurred_at.isoformat()} {last_event.title}"
            if last_event
            else None,
        )
        if last_openclose:
            _LOGGER.debug(
                "Last open/close: %s %s | %s",
                last_openclose.occurred_at.isoformat(),
                last_openclose.title,
                last_openclose.detail,
            )
        if last_trigger:
            _LOGGER.debug(
                "Last trigger: %s %s | %s",
                last_trigger.occurred_at.isoformat(),
                last_trigger.title,
                last_trigger.detail,
            )
        if last_restore:
            _LOGGER.debug(
                "Last restore: %s %s | %s",
                last_restore.occurred_at.isoformat(),
                last_restore.title,
                last_restore.detail,
            )
        if last_trouble:
            _LOGGER.debug(
                "Last trouble: %s %s | %s",
                last_trouble.occurred_at.isoformat(),
                last_trouble.title,
                last_trouble.detail,
            )

        return AlarmDerived(
            armed=armed,
            triggered=triggered,
            trouble=trouble,
            last_event=last_event,
            last_openclose=last_openclose,
            last_trigger=last_trigger,
            last_trouble=last_trouble,
            last_restore=last_restore,
        )
