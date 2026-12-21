from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from yarl import URL

from .const import BASE_URL, DETAILS_PATH, HISTORY_PATH, LOGIN_PATH, MORE_HISTORY_PATH

LOGIN_URL_STR = BASE_URL + LOGIN_PATH
DETAILS_URL_STR = BASE_URL + DETAILS_PATH
HISTORY_URL_ALL_STR = (
    BASE_URL + HISTORY_PATH + "?FilterLogDate=&FilterEventCategoryIdentifier=0"
)
MORE_HISTORY_URL_STR = BASE_URL + MORE_HISTORY_PATH

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/121.0.0.0 Safari/537.36"
)

LONDON = ZoneInfo("Europe/London")


class NetportError(Exception):
    """NetPort is unavailable or returned an unexpected page."""


class InvalidAuth(NetportError):
    """NetPort rejected the login."""


@dataclass(frozen=True)
class HistoryEvent:
    occurred_at: datetime
    title: str
    detail: str
    idx: int


class EmcsNetportApi:
    """Client with an isolated session for each NetPort account."""

    def __init__(self, hass: HomeAssistant, *, auto_cleanup: bool = True) -> None:
        self._session = async_create_clientsession(
            hass, auto_cleanup=auto_cleanup, cookie_jar=aiohttp.CookieJar()
        )

    def detach(self) -> None:
        """Release a temporary flow session without closing HA's connector."""
        self._session.detach()

    async def async_fetch_history(
        self, username: str, password: str, extra_pages: int = 0
    ) -> list[HistoryEvent]:
        """Require usable history for both initial setup and subsequent polls."""
        try:
            async with asyncio.timeout(30):
                events = await self._fetch_history(username, password, extra_pages)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise NetportError("Could not read NetPort history") from err
        if not events:
            raise NetportError("No recognizable NetPort history events")
        return events

    async def _fetch_history(
        self, username: str, password: str, extra_pages: int
    ) -> list[HistoryEvent]:
        session = self._session
        # Start each login with clean cookies, even after a failed refresh.
        session.cookie_jar.clear()
        base_url = URL(BASE_URL)
        headers_base = {
            "User-Agent": DEFAULT_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-GB,en;q=0.9",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        }

        # Match browser behaviour
        session.cookie_jar.update_cookies(
            {"monitor_logintype": "webuser"}, response_url=base_url
        )
        async with session.get(LOGIN_URL_STR, headers=headers_base) as response:
            response.raise_for_status()
            login_html = await response.text()

        token = _extract_hidden(login_html, "__RequestVerificationToken")
        if not token:
            raise NetportError("Missing login token")

        # 2) POST login (IMPORTANT: do NOT auto-follow redirects)
        post_headers = {
            **headers_base,
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": BASE_URL,
            "Referer": LOGIN_URL_STR,
        }
        data = {
            "__RequestVerificationToken": token,
            "WebUserIdentifier": username,
            "Password": password,
        }

        async with session.post(
            LOGIN_URL_STR, headers=post_headers, data=data, allow_redirects=False
        ) as response:
            if response.status in (401, 403):
                raise InvalidAuth
            response.raise_for_status()
            if response.status == 200 and _looks_like_login_page(await response.text()):
                raise InvalidAuth
            location = response.headers.get("Location")

        if location:
            next_url = URL(LOGIN_URL_STR).join(URL(location))
            if next_url.origin() != base_url:
                raise NetportError("Unexpected login redirect")
            async with session.get(next_url, headers=headers_base) as response:
                await _read_protected_page(response)

        # Check the protected pages instead of relying on specific cookie names.
        async with session.get(
            DETAILS_URL_STR, headers={**headers_base, "Referer": LOGIN_URL_STR}
        ) as response:
            await _read_protected_page(response)

        async with session.get(
            HISTORY_URL_ALL_STR, headers={**headers_base, "Referer": DETAILS_URL_STR}
        ) as response:
            history_html = await _read_protected_page(response)

        fragments: list[str] = [history_html]
        cursor = _extract_cursor(history_html)

        current_fragment = history_html
        for _ in range(extra_pages):
            page_token = _extract_hidden(current_fragment, "__RequestVerificationToken")
            if not page_token or not cursor.get("seq"):
                break

            more_headers = {
                "User-Agent": DEFAULT_UA,
                "Accept": "*/*",
                "Accept-Language": "en-GB,en;q=0.9",
                "Origin": BASE_URL,
                "Referer": HISTORY_URL_ALL_STR,
                "X-Requested-With": "XMLHttpRequest",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            }
            more_data = {
                "__RequestVerificationToken": page_token,
                "CurrentLogSequenceNumber": cursor["seq"],
                "LastYearSeen": cursor.get("year") or "",
                "LastMonthSeen": cursor.get("month") or "",
                "LastDaySeen": cursor.get("day") or "",
                "FilterEventCategoryIdentifier": "0",
            }

            async with session.post(
                MORE_HISTORY_URL_STR,
                headers=more_headers,
                data=more_data,
                allow_redirects=True,
            ) as response:
                more_html = await _read_protected_page(response)

            if not more_html.strip():
                break

            fragments.append(more_html)

            new_cursor = _extract_cursor(more_html)
            if new_cursor == cursor:
                break

            cursor = new_cursor
            current_fragment = more_html

        events = _parse_history_fragments(fragments)
        events.sort(key=lambda e: e.idx)
        return events


async def _read_protected_page(response: aiohttp.ClientResponse) -> str:
    """Detect a rejected session even when the portal redirects to a login form."""
    if response.status in (401, 403):
        raise InvalidAuth
    response.raise_for_status()
    html = await response.text()
    if "/security/login" in response.url.path.lower() or _looks_like_login_page(html):
        raise InvalidAuth
    return html


def _looks_like_login_page(html: str) -> bool:
    if re.search(
        r'<form[^>]+action="/(?:Customer|Mobile)/Security/Login', html, re.IGNORECASE
    ):
        return True
    return "WebUserIdentifier" in html and "Password" in html and "Log In" in html


def _extract_hidden(html: str, name: str) -> str | None:
    m = re.search(
        rf'<input[^>]+name="{re.escape(name)}"[^>]*value="([^"]*)"',
        html,
        re.IGNORECASE,
    )
    return m.group(1) if m else None


def _extract_cursor(html: str) -> dict:
    def by_id(id_: str) -> str | None:
        m = re.search(
            rf'<input[^>]+id="{re.escape(id_)}"[^>]*value="([^"]*)"',
            html,
            re.IGNORECASE,
        )
        return m.group(1) if m else None

    return {
        "seq": by_id("currentLogSequenceNumberHidden"),
        "year": by_id("lastYearSeenHidden"),
        "month": by_id("lastMonthSeenHidden"),
        "day": by_id("lastDaySeenHidden"),
    }


def _parse_history_fragments(fragments: list[str]) -> list[HistoryEvent]:
    token_re = re.compile(
        r"(<h2>.*?</h2>)|(<div class=\"(?:noMedia|hasMedia[^\"]*)\".*?</div>)",
        re.IGNORECASE,
    )
    date_re = re.compile(r"<h2>(.*?)</h2>", re.IGNORECASE)
    p_re = re.compile(r"<p>(.*?)</p>", re.IGNORECASE)
    time_title_re = re.compile(r"^\s*(\d{2}:\d{2})\s*-\s*(.+?)\s*$")

    current_date_text: str | None = None
    out: list[HistoryEvent] = []
    idx = 0

    for frag in fragments:
        html = frag.replace("\r", "").replace("\n", "")

        for tm in token_re.finditer(html):
            tok = tm.group(0)

            dm = date_re.match(tok)
            if dm:
                current_date_text = _strip_tags(dm.group(1)).strip()
                continue

            ps = p_re.findall(tok)
            if not ps or not current_date_text:
                continue

            line1 = _strip_tags(ps[0]).strip()
            line2 = _strip_tags(ps[1]).strip() if len(ps) > 1 else ""

            mm = time_title_re.match(line1)
            if not mm:
                continue

            time_str = mm.group(1)
            title = mm.group(2).strip()

            dt = datetime.strptime(f"{current_date_text} {time_str}", "%d %B %Y %H:%M")
            dt = dt.replace(tzinfo=LONDON)

            out.append(HistoryEvent(occurred_at=dt, title=title, detail=line2, idx=idx))
            idx += 1

    return out


_TAG_RE = re.compile(r"<.*?>", re.IGNORECASE)


def _strip_tags(s: str) -> str:
    return _TAG_RE.sub("", s)
