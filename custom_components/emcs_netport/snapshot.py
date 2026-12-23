"""Bounded, per-entry evidence for reconnecting overlapping portal pages."""

from dataclasses import asdict
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .api import HistoryEvent
from .const import DOMAIN
from .history import WINDOWS, AlarmDerived, parse_window


def storage(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    return Store(hass, 1, f"{DOMAIN}.{entry_id}", private=True)


def pack(data: AlarmDerived) -> dict[str, Any]:
    """Keep one event per evidence key, excluding credentials and raw pages."""
    return {
        "active": sorted(data.active),
        "armed": data.armed,
        "events": {
            key: {**asdict(event), "occurred_at": event.occurred_at.isoformat()}
            for key, event in {**data.latest, "_anchor": data.last_event}.items()
        },
    }


def unpack(raw: dict[str, Any]) -> AlarmDerived:
    """Cached data is only used as input to a successful fresh poll."""
    latest = {
        key: HistoryEvent(
            datetime.fromisoformat(row["occurred_at"]),
            row["title"],
            row["detail"],
            row["idx"],
        )
        for key, row in raw["events"].items()
    }
    anchor = latest.pop("_anchor")
    data = AlarmDerived(0, anchor, anchor.occurred_at, raw["armed"])
    data.latest = latest
    data.active = set(raw["active"])
    for key in WINDOWS:
        if key in latest and (parsed := parse_window(latest[key])):
            data.windows[key] = parsed[1]
    return data
