"""Interpret newest-first NetPort history without conflating independent channels."""

import re
from dataclasses import dataclass, field
from datetime import datetime

from homeassistant.components.alarm_control_panel.const import AlarmControlPanelState
from homeassistant.util import dt as dt_util

from .api import LONDON, HistoryEvent

CHANNELS = {
    1: "fire_alarm",
    2: "fire_fault",
    3: "intruder_alarm",
    5: "zone_omitted",
    6: "system_fault",
    7: "confirmed_intruder",
    8: "tamper_alarm",
}
ALARMS = {"fire_alarm", "intruder_alarm", "tamper_alarm", "confirmed_intruder"}
FAULTS = {
    "fire_fault",
    "zone_omitted",
    "system_fault",
    "adsl_fault",
    "mobile_fault",
    "central_polling_fault",
    "restore_overdue",
}
WINDOWS = ("fire_test", "monitoring_suspended")
ACTIVATIONS = {
    "fire alarm": "fire_alarm",
    "fire fault": "fire_fault",
    "fault": "system_fault",
    "intruder": "intruder_alarm",
    "intruder alarm (cbo)": "intruder_alarm",
    "intruder alarm": "intruder_alarm",
    "tamper alarm": "tamper_alarm",
    "zone omit": "zone_omitted",
    "confirmed intr canc by op/abt": "confirmed_intruder",
    "ip lan/wan comms fail": "adsl_fault",
    "gprs fail": "mobile_fault",
    "central polling lost": "central_polling_fault",
    "restore overdue (i)": "restore_overdue",
}
RESTORES = {
    "fire restore": "fire_alarm",
    "ip lan/wan comms restore": "adsl_fault",
    "gprs restore": "mobile_fault",
    "central polling restore": "central_polling_fault",
}
CHANNEL = re.compile(r"\bChannel\s+(\d+)\b", re.IGNORECASE)
TRANSPORT = re.compile(r"\((ADSL|GPRS)\)", re.IGNORECASE)
REPORT = re.compile(
    r"(Cat \[6\]|Customer) temp out\s*:\s*(.+?) to (.+?) \((Web|Eng)\)", re.IGNORECASE
)


@dataclass(frozen=True)
class Window:
    event: HistoryEvent
    start: datetime
    end: datetime
    source: str


def parse_window(event: HistoryEvent) -> tuple[str, Window] | None:
    """Anchor yearless local portal dates to the report, including New Year."""
    match = REPORT.match(event.detail)
    if not match:
        return None
    scope, start_text, end_text, source = match.groups()
    year = event.occurred_at.year
    try:

        def local(text: str, year: int) -> datetime:
            return datetime.strptime(f"{year} {text}", "%Y %b %d, %H:%M").replace(
                tzinfo=LONDON
            )

        start = local(start_text, year)
        if start.month - event.occurred_at.month > 6:
            start = local(start_text, year - 1)
        elif event.occurred_at.month - start.month > 6:
            start = local(start_text, year + 1)
        end = local(end_text, start.year)
        if start.month == 12 and end.month == 1:
            end = local(end_text, start.year + 1)
    except ValueError:
        return None
    if end <= start:
        return None
    key = "fire_test" if scope.lower().startswith("cat") else "monitoring_suspended"
    return key, Window(event, start, end, source)


@dataclass
class AlarmDerived:
    event_count: int
    last_event: HistoryEvent
    updated: datetime
    armed: bool | None = None
    active: set[str] = field(default_factory=set)
    latest: dict[str, HistoryEvent] = field(default_factory=dict)
    windows: dict[str, Window] = field(default_factory=dict)

    suppress_test_fire: bool = False

    @property
    def fire_alarm_suppressed(self) -> bool:
        """Only filter a fire that began during the current timed test."""
        window = self.windows.get("fire_test")
        return (
            self.suppress_test_fire
            and "fire_alarm" in self.active
            and window is not None
            and window.start
            <= self.latest["fire_started"].occurred_at
            <= dt_util.utcnow()
            < window.end
        )

    @property
    def triggered(self) -> bool:
        alarms = self.active & ALARMS
        if self.fire_alarm_suppressed:
            alarms.discard("fire_alarm")
        return bool(alarms)

    @property
    def trouble(self) -> bool:
        return bool(self.active & FAULTS)

    @property
    def alarm_state(self) -> AlarmControlPanelState | None:
        if self.triggered:
            return AlarmControlPanelState.TRIGGERED
        if self.armed is None:
            return None
        return (
            AlarmControlPanelState.ARMED_AWAY
            if self.armed
            else AlarmControlPanelState.DISARMED
        )


def derive(
    events: list[HistoryEvent], now: datetime, previous: AlarmDerived | None = None
) -> AlarmDerived:
    """Replay oldest first. Portal order breaks ties within the same minute."""
    data = AlarmDerived(len(events), events[0], now)
    # Retain a bounded snapshot only when polls overlap. Never bridge a gap
    # that could have contained a missing restore. idx changes as pages roll.
    if previous is not None:
        prior = previous.last_event
        if any(
            (e.occurred_at, e.title, e.detail)
            == (prior.occurred_at, prior.title, prior.detail)
            for e in events
        ):
            data.armed = previous.armed
            data.active.update(previous.active)
            data.latest.update(previous.latest)
            data.windows.update(previous.windows)
    latest = data.latest
    active = data.active
    for event in reversed(events):
        title = " ".join(event.title.lower().split())
        kind = title.removeprefix("signal ").removeprefix("alarm ")
        if kind in ("open", "close"):
            data.armed = kind == "close"
            latest["armed"] = latest[
                "last_armed" if data.armed else "last_disarmed"
            ] = event
            continue
        if kind == "service level change (temp out)":
            latest["service_change"] = event
            continue
        if kind == "service level report":
            latest["service_report"] = event
            if parsed := parse_window(event):
                key, window = parsed
                data.windows[key] = window
                latest[key] = event
            continue

        channel = CHANNEL.search(event.detail)
        restore = RESTORES.get(kind)
        if kind == "restore" and channel:
            restore = CHANNELS.get(int(channel[1]))
        if restore:
            active.discard(restore)
            latest[restore] = latest["last_restore"] = event
            # A rule-based confirmation has no channel 7 signal of its own.
            if restore in (
                "tamper_alarm",
                "intruder_alarm",
            ) and not active.intersection({"tamper_alarm", "intruder_alarm"}):
                confirmed = latest.get("confirmed_intruder")
                if confirmed and "Intruder + Tamper" in confirmed.detail:
                    active.discard("confirmed_intruder")
            # Overdue notices give no channel. Wait for outstanding channels to clear.
            if restore in CHANNELS.values() and active.isdisjoint(CHANNELS.values()):
                active.discard("restore_overdue")
            continue

        condition = ACTIVATIONS.get(kind)
        if not condition:
            continue
        latest[condition] = event
        if "deleted by " in event.detail.lower():
            active.discard(condition)
            continue
        # Repeated signals must not move a pre-test fire into the test window.
        if condition == "fire_alarm" and condition not in active:
            latest["fire_started"] = event
        active.add(condition)
        latest["last_trigger" if condition in ALARMS else "last_trouble"] = event
    return data
