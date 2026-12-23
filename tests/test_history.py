"""Replay the public reference examples in NetPort display order."""

import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.emcs_netport.api import (
    LONDON,
    HistoryEvent,
    _parse_history_fragments,
)
from custom_components.emcs_netport.history import derive, parse_window

ROWS = json.loads((Path(__file__).parents[1] / "reference/messages.json").read_text())
NOW = datetime(2026, 1, 1, 12, 5, tzinfo=LONDON)
# One expectation per reference record. Minus denotes a clear or deleted record.
EXPECTED = [
    "central_polling_fault",
    "-central_polling_fault",
    "-confirmed_intruder",
    "confirmed_intruder",
    "system_fault",
    "fire_fault",
    "adsl_fault",
    "intruder_alarm",
    "-intruder_alarm",
    "tamper_alarm",
    "service_change",
    "service_change",
    "-central_polling_fault",
    "last_armed",
    "last_armed",
    "confirmed_intruder",
    "system_fault",
    "fire_alarm",
    "fire_fault",
    "-fire_alarm",
    "mobile_fault",
    "-mobile_fault",
    "-adsl_fault",
    "intruder_alarm",
    "last_disarmed",
    "last_disarmed",
    "-fire_fault",
    "-intruder_alarm",
    "-zone_omitted",
    "-system_fault",
    "-confirmed_intruder",
    "-tamper_alarm",
    "restore_overdue",
    "fire_test",
    "monitoring_suspended",
    "tamper_alarm",
    "zone_omitted",
]


def records(*numbers):
    """Parse a newest-first page with all events in the same minute."""
    blocks = []
    for n in numbers:
        row = ROWS[n - 1]
        blocks.append(
            f'<div class="noMedia"><p>12:05 - {row["title"]}</p><p>{row["detail"]}</p></div>'
        )
    return _parse_history_fragments(["<h2>1 January 2026</h2>" + "".join(blocks)])


@pytest.mark.parametrize(
    ("number", "expected"), list(zip(range(1, len(ROWS) + 1), EXPECTED, strict=True))
)
def test_reference(number, expected):
    [event] = records(number)
    data = derive([event], NOW)
    key = expected.lstrip("-")
    assert data.latest[key] == event
    if key in ("last_armed", "last_disarmed"):
        assert data.armed is (key == "last_armed")
    elif key in ("fire_test", "monitoring_suspended"):
        window = data.windows[key]
        assert window.start <= NOW < window.end
        assert window.end - window.start == timedelta(minutes=30)
        assert not data.active
    elif key == "service_change":
        assert not data.windows and not data.trouble
    else:
        assert data.active == (set() if expected.startswith("-") else {key})


@pytest.mark.parametrize(
    ("activate", "clear"),
    [
        (1, 13),
        (5, 30),
        (6, 27),
        (7, 23),
        (8, 28),
        (10, 32),
        (16, 31),
        (18, 20),
        (21, 22),
        (37, 29),
        (8, 9),
        (1, 2),
        (16, 3),
    ],
)
def test_restore_order(activate, clear):
    assert not derive(records(clear, activate), NOW).active
    assert derive(records(activate, clear), NOW).active


def test_independent_conditions():
    data = derive(records(30, 23, 33, 18, 5, 7, 21, 34, 35), NOW)
    assert data.active == {"restore_overdue", "fire_alarm", "mobile_fault"}
    assert data.triggered and data.trouble
    assert set(data.windows) == {"fire_test", "monitoring_suspended"}
    assert data.latest["last_restore"].detail.endswith("Channel 6 Restore")
    assert derive(records(20, 30, 33, 18, 5), NOW).active == set()
    assert derive(records(32, 4, 10), NOW).active == set()
    assert derive(records(32, 16, 10), NOW).active == {"confirmed_intruder"}
    assert derive(records(32, 8, 10), NOW).active == {"intruder_alarm"}
    unknown = HistoryEvent(NOW, "Signal Restore", "Channel 99 Restore", 0)
    assert derive([unknown, *records(18)], NOW).active == {"fire_alarm"}


@pytest.mark.parametrize(
    "detail",
    [
        "Cat [8] temp out : Jan 1, 12:00 to Jan 1, 13:00 (Web)",
        "Cat [6] temp out : invalid to date (Web)",
        "Customer temp out : Jan 1, 13:00 to Jan 1, 12:00 (Eng)",
    ],
)
def test_bad_or_unrelated_windows(detail):
    data = derive([HistoryEvent(NOW, "Signal Service Level Report", detail, 0)], NOW)
    assert not data.windows
    assert data.latest["service_report"].detail == detail


@pytest.mark.parametrize(
    ("report", "start"), [(NOW, 2025), (NOW.replace(month=12, day=31), 2026)]
)
def test_new_year(report, start):
    event = HistoryEvent(
        report,
        "Signal Service Level Report",
        "Cat [6] temp out : Dec 31, 23:45 to Jan 1, 00:45 (Web) -",
        0,
    )
    _, window = parse_window(event)
    assert window.start.year == start
    assert window.end.year == start + 1


def test_advance_report():
    event = HistoryEvent(
        NOW.replace(month=12, day=31),
        "Signal Service Level Report",
        ROWS[33]["detail"],
        0,
    )
    assert parse_window(event)[1].start.year == 2027


@pytest.mark.parametrize("suppress", [False, True])
async def test_window_entities(hass, entry, history, freezer, suppress):
    freezer.move_to(NOW)
    hass.config_entries.async_update_entry(
        entry, options={"scan_interval": 3600, "suppress_test_fire": suppress}
    )
    history.return_value = records(5, 18, 34, 35, 14, 25)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    ids = {
        e.unique_id.removeprefix(entry.entry_id + "_"): e.entity_id
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }

    def state(key):
        return hass.states.get(ids[key])

    assert state("system_fault").attributes["channel"] == 6
    assert state("system_fault").attributes["transport"] == "ADSL"
    assert state("alarm").state == ("armed_away" if suppress else "triggered")
    assert state("alarm").attributes["fire_alarm_suppressed"] is suppress
    assert "fire_alarm" in state("alarm").attributes["active_conditions"]
    assert state("triggered").state == ("off" if suppress else "on")
    assert state("fire_alarm").state == "on"
    assert state("last_event_time").state == NOW.isoformat()
    assert state("last_fire_test").state == NOW.replace(minute=0).isoformat()
    assert state("fire_test_end").state == NOW.replace(minute=30).isoformat()
    assert state("fire_test").attributes["source"] == "Web"
    assert state("monitoring_suspended").attributes["source"] == "Eng"
    assert state("last_successful_update").state == NOW.isoformat()
    await entry.runtime_data.async_refresh()
    assert state("fire_test").state == state("monitoring_suspended").state == "on"
    polls = history.await_count
    freezer.tick(timedelta(minutes=26))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert history.await_count == polls
    assert state("alarm").state == "triggered"
    assert not state("alarm").attributes["fire_alarm_suppressed"]
    assert state("triggered").state == "on"
    assert state("fire_test").state == state("monitoring_suspended").state == "off"
    assert state("fire_alarm").state == state("system_fault").state == "on"

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert (
        state("last_successful_update").state
        == (NOW + timedelta(minutes=26)).isoformat()
    )


def test_overlapping_history():
    original = derive(records(14, 18, 34, 5), NOW)
    rolled = derive(records(21, 14), NOW, original)
    assert rolled.active == {"mobile_fault", "fire_alarm", "system_fault"}
    assert rolled.windows["fire_test"] == original.windows["fire_test"]
    cleared = derive(records(30, 21), NOW, rolled)
    assert cleared.active == {"mobile_fault", "fire_alarm"}
    assert original.active == {"fire_alarm", "system_fault"}
    gap = derive(records(25), NOW, cleared)
    assert not gap.windows and not gap.active


@pytest.mark.parametrize("other", [8, 10, 16])
def test_other_alarms_during_test(freezer, other):
    freezer.move_to(NOW)
    data = derive(records(other, 18, 34), NOW)
    data.suppress_test_fire = True
    assert data.fire_alarm_suppressed and data.triggered


def test_fire_test_limits(freezer):
    freezer.move_to(NOW)
    for report in (11, 35):
        data = derive(records(18, report), NOW)
        data.suppress_test_fire = True
        assert data.triggered

    fire, report = records(18, 34)
    earlier = replace(fire, occurred_at=NOW - timedelta(minutes=6))
    data = derive([report, earlier], NOW)
    repeated = derive([fire, report], NOW, data)
    repeated.suppress_test_fire = True
    assert repeated.triggered

    new = derive(records(18, 20, 34, 25), NOW, repeated)
    new.suppress_test_fire = True
    assert new.fire_alarm_suppressed and new.alarm_state == "disarmed"
    restored = derive(records(20, 18), NOW, new)
    restored.suppress_test_fire = True
    freezer.tick(timedelta(minutes=25))
    assert not restored.triggered and not restored.fire_alarm_suppressed


async def test_restart_with_overlap(hass, entry, history):
    """A fault before the current page stays active until a matching restore."""
    history.return_value = records(14, 21, 18, 34)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    history.return_value = records(25, 14)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    assert coordinator.data.active == {"mobile_fault", "fire_alarm"}
    assert "fire_test" in coordinator.data.windows
    history.return_value = records(22, 25)
    await coordinator.async_refresh()
    history.assert_awaited_with("Office", "old", extra_pages=0)
    assert coordinator.data.active == {"fire_alarm"}
