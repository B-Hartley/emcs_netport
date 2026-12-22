"""Exercise login, pagination and error handling with synthetic portal HTML."""

import pytest
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from custom_components.emcs_netport.api import (
    DETAILS_URL_STR,
    HISTORY_URL_ALL_STR,
    LOGIN_URL_STR,
    MORE_HISTORY_URL_STR,
    EmcsNetportApi,
    InvalidAuth,
    NetportError,
)
from custom_components.emcs_netport.const import BASE_URL

TOKEN = '<input name="__RequestVerificationToken" value="test-token">'
LOGIN = '<form action="/Customer/Security/Login"></form>'
PAGE = '<h2>12 June 2026</h2><div class="noMedia"><p>12:00 - Signal Open</p></div>'
CURSOR = TOKEN + '<input id="currentLogSequenceNumberHidden" value="41">'


@pytest.fixture
async def client(hass, aioclient_mock):
    """Give the portal its own Home Assistant session."""
    return EmcsNetportApi(async_create_clientsession(hass))


async def test_paged_history(client, aioclient_mock, caplog):
    aioclient_mock.get(LOGIN_URL_STR, text=TOKEN)
    aioclient_mock.post(
        LOGIN_URL_STR,
        status=302,
        headers={"Location": "/mobile", "Set-Cookie": "session=private-cookie"},
    )
    aioclient_mock.get(BASE_URL + "/mobile", text="Welcome")
    aioclient_mock.get(DETAILS_URL_STR, text="Details")
    aioclient_mock.get(
        HISTORY_URL_ALL_STR,
        text=PAGE + CURSOR,
    )
    aioclient_mock.post(
        MORE_HISTORY_URL_STR,
        text='<div class="hasMedia"><p>08:00 - Signal Close</p><p>System Set</p></div>',
    )
    events = await client.async_fetch_history("test", "private-password", 2)
    assert [e.title for e in events] == ["Signal Open", "Signal Close"]
    assert events[1].detail == "System Set"
    assert events[1].occurred_at.isoformat() == "2026-06-12T08:00:00+01:00"
    assert aioclient_mock.call_count == 6
    assert "private-cookie" not in caplog.text
    assert "private-password" not in caplog.text


@pytest.mark.parametrize(
    ("status", "login", "history", "expected"),
    [
        (401, "", "", InvalidAuth),
        (200, LOGIN, "", InvalidAuth),
        (200, "", LOGIN, InvalidAuth),
        (503, "", "", NetportError),
        (200, "", "<html>No events</html>", NetportError),
        (200, "", PAGE.replace("June", "Invalid"), NetportError),
    ],
)
async def test_rejected_responses(
    client, aioclient_mock, status, login, history, expected
):
    aioclient_mock.get(LOGIN_URL_STR, text=TOKEN)
    aioclient_mock.post(LOGIN_URL_STR, status=status, text=login)
    aioclient_mock.get(DETAILS_URL_STR, text="Details")
    aioclient_mock.get(HISTORY_URL_ALL_STR, text=history)
    with pytest.raises(expected) as exc:
        await client.async_fetch_history("test", "test")
    # InvalidAuth is a NetportError subclass but should never signal an outage.
    assert exc.type is expected


async def test_missing_token(client, aioclient_mock):
    aioclient_mock.get(LOGIN_URL_STR, text="<html>Maintenance</html>")
    with pytest.raises(NetportError, match="Missing login token"):
        await client.async_fetch_history("test", "test")
    assert aioclient_mock.call_count == 1


async def test_external_redirect(client, aioclient_mock):
    aioclient_mock.get(LOGIN_URL_STR, text=TOKEN)
    aioclient_mock.post(
        LOGIN_URL_STR, status=302, headers={"Location": "https://example.invalid/"}
    )
    with pytest.raises(NetportError, match="Unexpected login redirect"):
        await client.async_fetch_history("test", "test")
    assert aioclient_mock.call_count == 2


@pytest.fixture
def paged_portal(aioclient_mock):
    """Provide an authenticated first page with a history cursor."""
    aioclient_mock.get(LOGIN_URL_STR, text=TOKEN)
    aioclient_mock.post(LOGIN_URL_STR, text="Welcome")
    aioclient_mock.get(DETAILS_URL_STR, text="Details")
    aioclient_mock.get(HISTORY_URL_ALL_STR, text=PAGE + CURSOR)
    return aioclient_mock


@pytest.mark.parametrize(("status", "text"), [(401, ""), (403, ""), (200, LOGIN)])
async def test_expired_session_on_later_page(client, paged_portal, status, text):
    """An expired session must not silently produce a partial history."""
    paged_portal.post(MORE_HISTORY_URL_STR, status=status, text=text)
    with pytest.raises(InvalidAuth):
        await client.async_fetch_history("test", "test", 1)


@pytest.mark.parametrize("last_page", ["  ", CURSOR])
async def test_end_of_history(client, paged_portal, last_page):
    """Stop paging when the portal returns no data or repeats the cursor."""
    paged_portal.post(MORE_HISTORY_URL_STR, text=last_page)
    [event] = await client.async_fetch_history("test", "test", 10)
    assert event.title == "Signal Open"
    assert paged_portal.call_count == 5


async def test_unrelated_markup(client, aioclient_mock):
    """Ignore undated and non-event blocks around valid portal history."""
    aioclient_mock.get(LOGIN_URL_STR, text=TOKEN)
    aioclient_mock.post(LOGIN_URL_STR, text="Welcome")
    aioclient_mock.get(DETAILS_URL_STR, text="Details")
    aioclient_mock.get(
        HISTORY_URL_ALL_STR,
        text='<div class="noMedia"><p>09:00 - Signal Close</p></div>'
        + PAGE
        + '<div class="noMedia"><p>More results</p></div>',
    )
    [event] = await client.async_fetch_history("test", "test")
    assert event.title == "Signal Open"
