"""Poll NetPort once per account and derive alarm states from newest-first history."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import EmcsNetportApi, InvalidAuth, NetportError
from .const import (
    CONF_EXTRA_PAGES,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_SUPPRESS_TEST_FIRE,
    CONF_USERNAME,
    DEFAULT_EXTRA_PAGES,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .history import AlarmDerived, derive
from .snapshot import pack, storage, unpack

_LOGGER = logging.getLogger(__name__)


type EmcsConfigEntry = ConfigEntry[EmcsCoordinator]


class EmcsCoordinator(DataUpdateCoordinator[AlarmDerived]):
    """Coordinator that fetches events and derives alarm states."""

    def __init__(self, hass: HomeAssistant, entry: EmcsConfigEntry) -> None:
        self.entry = entry
        self.failures = 0
        self._store = storage(hass, entry.entry_id)
        self._saved: dict[str, Any] | None = None
        self._cancel_windows: list[Callable[[], None]] = []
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

        previous = self.data
        if previous is None:
            # Fetch one extra page on default cold starts, never on routine polls.
            extra_pages = max(extra_pages, 1)
            self._saved = await self._store.async_load()
            if self._saved:
                try:
                    previous = unpack(self._saved)
                except (KeyError, ValueError, TypeError, AttributeError):
                    _LOGGER.warning("Ignoring unreadable NetPort snapshot")

        try:
            events = await self.api.async_fetch_history(
                username, password, extra_pages=extra_pages
            )
        except InvalidAuth as err:
            self.failures += 1
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except NetportError as err:
            self.failures += 1
            # Coordinators can suppress repeat notifications during one outage.
            if self.failures > 1:
                self.async_update_listeners()
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="history_unavailable"
            ) from err

        self.failures = 0
        data = derive(events, dt_util.utcnow(), previous)
        snapshot = pack(data)
        if snapshot != self._saved:
            await self._store.async_save(snapshot)
            self._saved = snapshot
        data.suppress_test_fire = self.entry.options.get(CONF_SUPPRESS_TEST_FIRE, False)
        self._schedule_windows(data)
        return data

    def _schedule_windows(self, data: AlarmDerived) -> None:
        """Refresh window entities at boundaries without an extra portal request."""
        for cancel in self._cancel_windows:
            cancel()
        self._cancel_windows.clear()

        @callback
        def notify(now: datetime) -> None:
            self.async_update_listeners()

        for window in data.windows.values():
            for boundary in (window.start, window.end):
                if boundary > dt_util.utcnow():
                    self._cancel_windows.append(
                        async_track_point_in_utc_time(self.hass, notify, boundary)
                    )

    async def async_shutdown(self) -> None:
        for cancel in self._cancel_windows:
            cancel()
        self._cancel_windows.clear()
        await super().async_shutdown()
