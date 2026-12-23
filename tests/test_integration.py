"""Verify setup, coordinator updates, entity registration and unload."""

import logging
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.emcs_netport import async_migrate_entry
from custom_components.emcs_netport.api import NetportError, _parse_history_fragments
from custom_components.emcs_netport.const import DOMAIN


async def test_migration(hass, history):
    entry = MockConfigEntry(
        domain=DOMAIN,
        minor_version=1,
        data={
            "username": "Office",
            "password": "old",
            "scan_interval": 90,
            "extra_pages": 1,
        },
        options={"scan_interval": 180},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.minor_version == 3
    assert entry.data == {"username": "Office", "password": "old"}
    assert entry.options == {"scan_interval": 180, "extra_pages": 1}
    history.assert_awaited_once_with("Office", "old", extra_pages=1)


async def test_failed_first_refresh(hass, entry, history):
    history.side_effect = NetportError
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not hass.states.async_all("alarm_control_panel")
    assert not hass.states.async_all("binary_sensor")


async def test_shared_updates(hass, entry, history):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    history.assert_awaited_once()
    registry = er.async_get(hass)
    entities = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert len(entities) == 27
    assert len({e.device_id for e in entities}) == 1
    assert all(e.device_id and e.has_entity_name for e in entities)
    ids = {
        e.unique_id.removeprefix(f"{entry.entry_id}_"): e.entity_id for e in entities
    }
    assert {"alarm", "armed", "triggered", "trouble"} <= set(ids)
    device = dr.async_get(hass).async_get(entities[0].device_id)
    assert device.entry_type == dr.DeviceEntryType.SERVICE
    assert device.configuration_url == "https://www.emcs-netport.com"
    trouble = registry.async_get(ids["trouble"])
    assert trouble.entity_category == "diagnostic"
    assert trouble.original_device_class == "problem"

    def states():
        return [
            hass.states.get(ids[k]).state
            for k in ("alarm", "armed", "triggered", "trouble")
        ]

    assert states() == ["armed_away", "on", "off", "off"]
    assert hass.states.get(ids["adsl_fault"]).state == "unknown"
    assert hass.states.get(ids["update_failed"]).state == "off"
    coordinator = entry.runtime_data
    for titles, expected in [
        (
            ["Signal Intruder", "Signal Fault", "Signal Open"],
            ["triggered", "off", "on", "on"],
        ),
        (["Signal Fault"], ["unknown", "unknown", "off", "on"]),
        (
            ["Signal Fire Restore", "Signal Fire Alarm", "Signal Open"],
            ["disarmed", "off", "off", "off"],
        ),
    ]:
        history.return_value = _parse_history_fragments(
            [
                "<h2>12 June 2026</h2>"
                + "".join(
                    f'<div class="noMedia"><p>09:{30 - i} - {title}</p></div>'
                    for i, title in enumerate(titles)
                )
            ]
        )
        await coordinator.async_refresh()
        assert states() == expected

    history.side_effect = NetportError
    await coordinator.async_refresh()
    assert states() == ["unavailable"] * 4
    assert hass.states.get(ids["update_failed"]).state == "on"
    assert hass.states.get(ids["consecutive_failures"]).state == "1"
    assert hass.states.get(ids["last_successful_update"]).state != "unavailable"
    history.side_effect = None
    await coordinator.async_refresh()
    assert states() == ["disarmed", "off", "off", "off"]
    assert hass.states.get(ids["consecutive_failures"]).state == "0"
    assert hass.states.get(ids["update_failed"]).state == "off"
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_scheduled_poll_stops_on_unload(hass, entry, history, freezer):
    """All entities share one scheduled request and release it on unload."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    history.assert_awaited_once()

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert history.await_count == 2

    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert history.await_count == 2


async def test_disarm_is_read_only(hass, entry, history):
    """The platform's unconditional disarm service must fail safely."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    [panel] = hass.states.async_all("alarm_control_panel")
    with pytest.raises(ServiceValidationError) as exc:
        await hass.services.async_call(
            "alarm_control_panel",
            "alarm_disarm",
            {"entity_id": panel.entity_id},
            blocking=True,
        )
    assert exc.value.translation_domain == DOMAIN
    assert exc.value.translation_key == "read_only_panel"
    assert hass.states.get(panel.entity_id).state == "armed_away"
    history.assert_awaited_once()


async def test_outage_logged_once(hass, entry, history, caplog):
    """Repeated failed refreshes generate one outage and one recovery log."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    caplog.set_level(logging.INFO, logger="custom_components.emcs_netport.coordinator")
    caplog.clear()
    history.side_effect = NetportError
    counter = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_consecutive_failures"
    )
    for attempt in range(1, 4):
        await entry.runtime_data.async_refresh()
        assert hass.states.get(counter).state == str(attempt)
    history.side_effect = None
    for _ in range(2):
        await entry.runtime_data.async_refresh()
    assert caplog.text.count("Could not retrieve NetPort history") == 1
    assert caplog.text.count("Fetching EMCS NetPort Alarm data recovered") == 1


async def test_migration_preserves_defaults(hass, history):
    """Missing optional keys should continue to use polling defaults."""
    entry = MockConfigEntry(
        domain=DOMAIN, minor_version=1, data={"username": "Office", "password": "old"}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.options == {}
    assert entry.runtime_data.update_interval == timedelta(seconds=60)
    history.assert_awaited_once_with("Office", "old", extra_pages=1)


async def test_unknown_major_version(hass):
    """Do not overwrite an entry from an incompatible future release."""
    entry = MockConfigEntry(domain=DOMAIN, version=2, data={"username": "Office"})
    entry.add_to_hass(hass)
    assert not await async_migrate_entry(hass, entry)
    assert entry.version == 2
    assert entry.data == {"username": "Office"}


async def test_preserve_newer_minor_version(hass, history):
    """A downgrade within one major version must preserve newer settings."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        minor_version=3,
        data={"username": "Office", "password": "old"},
        options={"extra_pages": 3, "future_setting": True},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.minor_version == 3
    assert entry.options["future_setting"] is True
    history.assert_awaited_once_with("Office", "old", extra_pages=3)


async def test_account_session_lifetime(hass, entry, history):
    """Each entry has a private cookie jar and shares HA's managed connector."""
    from unittest.mock import patch

    from homeassistant.helpers.aiohttp_client import async_create_clientsession

    other = MockConfigEntry(
        domain=DOMAIN,
        minor_version=2,
        unique_id="home",
        data={"username": "Home", "password": "test"},
    )
    sessions = []

    def create_session(hass):
        session = async_create_clientsession(hass)
        sessions.append(session)
        return session

    with patch(
        "custom_components.emcs_netport.coordinator.async_create_clientsession",
        create_session,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        other.add_to_hass(hass)
        assert await hass.config_entries.async_setup(other.entry_id)
        await hass.async_block_till_done()
    first, second = sessions
    assert first.cookie_jar is not second.cookie_jar
    assert first.connector is second.connector
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert first.closed
    assert not second.closed
    assert await hass.config_entries.async_unload(other.entry_id)
    assert second.closed


async def test_registry_migration(hass, entry, history):
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "binary_sensor",
        DOMAIN,
        "legacy_mobile",
        suggested_object_id="work_alarm_gprs_failure",
        config_entry=entry,
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert (
        registry.async_get(old.entity_id).unique_id == f"{entry.entry_id}_mobile_fault"
    )
    assert hass.states.get(old.entity_id).state == "unknown"


async def test_bad_snapshot(hass, entry, history):
    from custom_components.emcs_netport.snapshot import storage

    store = storage(hass, entry.entry_id)
    await store.async_save({"bad": True})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.data.armed
    await hass.config_entries.async_remove(entry.entry_id)
    assert await store.async_load() is None


async def test_newer_entry_not_downgraded(hass):
    """Calling the migration directly must leave future schemas untouched."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        minor_version=4,
        data={"username": "Office", "password": "old"},
    )
    entry.add_to_hass(hass)
    assert await async_migrate_entry(hass, entry)
    assert entry.minor_version == 4
