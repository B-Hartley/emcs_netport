from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, List, Dict

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from yarl import URL

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://www.emcs-netport.com"

# Keep the encoded returnUrl in the request string.
LOGIN_URL_STR = f"{BASE_URL}/Customer/Security/Login?ReturnUrl=%2fmobile"

# Preflight the REAL target (/mobile at ROOT).
MOBILE_URL_STR = f"{BASE_URL}/mobile"

DETAILS_URL_STR = f"{BASE_URL}/Customer/Customer/Details"
HISTORY_URL_ALL_STR = f"{BASE_URL}/Customer/Customer/History?FilterLogDate=&FilterEventCategoryIdentifier=0"
MORE_HISTORY_URL_STR = f"{BASE_URL}/Customer/Customer/GetMoreHistoryResults"

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/121.0.0.0 Safari/537.36"
)

try:
    from zoneinfo import ZoneInfo

    LONDON = ZoneInfo("Europe/London")
except Exception:  # pragma: no cover
    LONDON = None


@dataclass(frozen=True)
class HistoryEvent:
    occurred_at: datetime
    title: str
    detail: str
    idx: int


class EmcsNetportApi:
    def __init__(self, hass: HomeAssistant):
        self._hass = hass
        jar = aiohttp.CookieJar(unsafe=True)
        # Dedicated session for this integration; do not share HA's global one.
        self._session = async_create_clientsession(hass, cookie_jar=jar)

    async def async_test_login(self, username: str, password: str) -> bool:
        try:
            _LOGGER.debug("Testing login for user=%s", _redact_user(username))
            await self.async_fetch_history(username, password, extra_pages=0)
            _LOGGER.debug("Login test OK for user=%s", _redact_user(username))
            return True
        except Exception as err:
            _LOGGER.exception(
                "Login test FAILED for user=%s: %s", _redact_user(username), err
            )
            return False

    async def async_fetch_history(
        self, username: str, password: str, extra_pages: int = 0
    ) -> List[HistoryEvent]:
        session = self._session

        base_url = URL(BASE_URL)
        root_url = URL(f"{BASE_URL}/")
        customer_url = URL(f"{BASE_URL}/Customer/")
        login_url = URL(LOGIN_URL_STR)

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
        _LOGGER.debug("Seeded cookie monitor_logintype=webuser")
        _log_cookiejar(session.cookie_jar, login_url, prefix="CookieJar(start)")

        # 1) GET login page (no preflight)
        _LOGGER.debug(
            "GET login page %s (user=%s)", LOGIN_URL_STR, _redact_user(username)
        )
        async with session.get(
            LOGIN_URL_STR, headers=headers_base, allow_redirects=True
        ) as r1:
            _LOGGER.debug("Login GET status=%s final_url=%s", r1.status, str(r1.url))
            r1.raise_for_status()
            login_html = await r1.text()

        _log_cookiejar(
            session.cookie_jar, login_url, prefix="CookieJar(post-GET login)"
        )

        token = _extract_hidden(login_html, "__RequestVerificationToken")
        _LOGGER.debug(
            "Login token found=%s (len=%s)", bool(token), len(token) if token else 0
        )
        if not token:
            raise RuntimeError("Login token not found on login page")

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

        _LOGGER.debug(
            "POST login form (user=%s) allow_redirects=False", _redact_user(username)
        )
        async with session.post(
            LOGIN_URL_STR, headers=post_headers, data=data, allow_redirects=False
        ) as r2:
            status = r2.status
            loc = r2.headers.get("Location")
            set_cookie = r2.headers.getall("Set-Cookie", [])
            body = await r2.text()

        _LOGGER.debug("Login POST status=%s url=%s", status, LOGIN_URL_STR)
        _LOGGER.debug("Login POST Location=%s", loc)
        _LOGGER.debug("Login POST Set-Cookie count=%s", len(set_cookie))
        if set_cookie:
            _LOGGER.debug("Login POST Set-Cookie headers=%s", set_cookie)

        _log_cookiejar(session.cookie_jar, root_url, prefix="CookieJar(post-POST root)")
        _log_cookiejar(
            session.cookie_jar, customer_url, prefix="CookieJar(post-POST /Customer)"
        )
        _log_cookiejar(
            session.cookie_jar, login_url, prefix="CookieJar(post-POST loginUrl)"
        )

        auth_name, auth_val = _find_auth_cookie(
            session.cookie_jar, [root_url, customer_url, login_url]
        )
        _LOGGER.debug(
            "Auth cookie detected name=%s present=%s", auth_name, bool(auth_val)
        )

        # If the server returned the login page right away, it's a hard fail
        if status == 200 and _looks_like_login_page(body):
            msg = _extract_validation_summary(body)
            raise RuntimeError(
                f"Authentication failed (login form returned). Server said: {msg}"
            )

        # Follow redirect manually if present
        if loc:
            next_url = str(URL(BASE_URL).with_path(loc.lstrip("/")))
            _LOGGER.debug("Following login redirect to %s", next_url)
            async with session.get(
                next_url, headers=headers_base, allow_redirects=True
            ) as r2b:
                _LOGGER.debug(
                    "Redirect follow status=%s final_url=%s", r2b.status, str(r2b.url)
                )
                _ = await r2b.text()

        # Re-check auth cookie after redirect follow (sometimes it appears after GET)
        auth_name, auth_val = _find_auth_cookie(
            session.cookie_jar, [root_url, customer_url, login_url]
        )
        _LOGGER.debug(
            "Auth cookie after redirect name=%s present=%s", auth_name, bool(auth_val)
        )

        if not auth_val:
            # If we got here and still no auth cookie, the key data is the 302 Set-Cookie you logged above.
            msg = _extract_validation_summary(body) if body else "Unknown"
            raise RuntimeError(
                f"Authentication failed (no auth cookie found). Server said: {msg}"
            )
        # 3) Confirm with Details
        _LOGGER.debug("GET details %s", DETAILS_URL_STR)
        async with session.get(
            DETAILS_URL_STR,
            headers={**headers_base, "Referer": str(r2.url)},
            allow_redirects=True,
        ) as r3:
            _LOGGER.debug("Details GET status=%s final_url=%s", r3.status, str(r3.url))
            r3.raise_for_status()
            details_html = await r3.text()

        if "/Security/Login" in str(r3.url) or _looks_like_login_page(details_html):
            raise RuntimeError("Authentication failed (redirected to login on Details)")

        # 4) History
        _LOGGER.debug("GET history %s", HISTORY_URL_ALL_STR)
        async with session.get(
            HISTORY_URL_ALL_STR,
            headers={**headers_base, "Referer": DETAILS_URL_STR},
            allow_redirects=True,
        ) as r4:
            _LOGGER.debug("History GET status=%s final_url=%s", r4.status, str(r4.url))
            r4.raise_for_status()
            history_html = await r4.text()

        if _looks_like_login_page(history_html):
            raise RuntimeError("Authentication lost when fetching History")

        fragments: List[str] = [history_html]
        cursor = _extract_cursor(history_html)
        _LOGGER.debug("History cursor: %s", cursor)

        current_fragment = history_html
        for page in range(int(extra_pages)):
            page_token = _extract_hidden(current_fragment, "__RequestVerificationToken")
            if not page_token or not cursor.get("seq"):
                _LOGGER.debug("Stop paging (missing token/cursor) page=%s", page)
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

            _LOGGER.debug(
                "POST more history page=%s seq=%s", page + 1, cursor.get("seq")
            )
            async with session.post(
                MORE_HISTORY_URL_STR,
                headers=more_headers,
                data=more_data,
                allow_redirects=True,
            ) as rr:
                _LOGGER.debug(
                    "MoreHistory POST status=%s final_url=%s", rr.status, str(rr.url)
                )
                rr.raise_for_status()
                more_html = await rr.text()

            if not more_html.strip():
                _LOGGER.debug("Empty more history response; stop paging")
                break

            fragments.append(more_html)

            new_cursor = _extract_cursor(more_html)
            _LOGGER.debug("MoreHistory new cursor: %s", new_cursor)
            if new_cursor == cursor:
                _LOGGER.debug("Cursor unchanged; stop paging")
                break

            cursor = new_cursor
            current_fragment = more_html

        events = _parse_history_fragments(fragments)
        events.sort(key=lambda e: e.idx)
        _LOGGER.debug("Parsed %s events", len(events))
        return events


def _looks_like_login_page(html: str) -> bool:
    if re.search(
        r'<form[^>]+action="/(?:Customer|Mobile)/Security/Login', html, re.IGNORECASE
    ):
        return True
    if "WebUserIdentifier" in html and "Password" in html and "Log In" in html:
        return True
    return False


def _extract_hidden(html: str, name: str) -> Optional[str]:
    m = re.search(
        rf'<input[^>]+name="{re.escape(name)}"[^>]*value="([^"]*)"',
        html,
        re.IGNORECASE,
    )
    return m.group(1) if m else None


def _extract_cursor(html: str) -> dict:
    def by_id(id_: str) -> Optional[str]:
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


def _extract_validation_summary(html: str) -> str:
    m = re.search(
        r'<div class="validation-summary[^"]*".*?<li[^>]*>(.*?)</li>',
        html,
        re.IGNORECASE,
    )
    if not m:
        return "Unknown (no validation summary block)"
    msg = _strip_tags(m.group(1)).strip()
    return msg or "Unknown (empty validation summary)"


def _parse_history_fragments(fragments: List[str]) -> List[HistoryEvent]:
    token_re = re.compile(
        r"(<h2>.*?</h2>)|(<div class=\"(?:noMedia|hasMedia[^\"]*)\".*?</div>)",
        re.IGNORECASE,
    )
    date_re = re.compile(r"<h2>(.*?)</h2>", re.IGNORECASE)
    p_re = re.compile(r"<p>(.*?)</p>", re.IGNORECASE)
    time_title_re = re.compile(r"^\s*(\d{2}:\d{2})\s*-\s*(.+?)\s*$")

    current_date_text: Optional[str] = None
    out: List[HistoryEvent] = []
    idx = 0

    for frag in fragments:
        html = frag.replace("\r", "").replace("\n", "")

        for tm in token_re.finditer(html):
            tok = tm.group(0)

            dm = date_re.match(tok)
            if dm:
                current_date_text = _strip_tags(dm.group(1)).strip()
                continue

            if not tok.lower().startswith("<div"):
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
            if LONDON is not None:
                dt = dt.replace(tzinfo=LONDON)

            out.append(HistoryEvent(occurred_at=dt, title=title, detail=line2, idx=idx))
            idx += 1

    return out


_TAG_RE = re.compile(r"<.*?>", re.IGNORECASE)


def _strip_tags(s: str) -> str:
    return _TAG_RE.sub("", s)


def _redact_user(username: str) -> str:
    if "@" not in username:
        return "***"
    local, domain = username.split("@", 1)
    return f"{local[:1]}***@{domain}"


def _log_cookiejar(cookie_jar: aiohttp.CookieJar, url: URL, prefix: str) -> None:
    try:
        cookies = cookie_jar.filter_cookies(url)
        names = sorted(cookies.keys())
        red = {k: (cookies[k].value[:6] + "…") for k in names}
        _LOGGER.debug("%s %s cookies=%s", prefix, str(url), red)
    except Exception as e:
        _LOGGER.debug("%s unable to dump cookies: %s", prefix, e)


def _dump_all_cookies(cookie_jar: aiohttp.CookieJar) -> None:
    """
    aiohttp doesn't provide a public 'list all cookies', but _cookies exists.
    We only log NAMES + short prefixes to avoid leaking secrets.
    """
    try:
        jar = getattr(cookie_jar, "_cookies", {})
        names = []
        for domain, paths in jar.items():
            for path, morsels in paths.items():
                for name in morsels.keys():
                    names.append((str(domain), str(path), str(name)))
        names.sort()
        # log just the names (no values)
        _LOGGER.debug("CookieJar(all) count=%s entries=%s", len(names), names)
    except Exception as e:
        _LOGGER.debug("CookieJar(all) dump failed: %s", e)


def _get_cookie_value(
    cookie_jar: aiohttp.CookieJar, url: URL, name: str
) -> Optional[str]:
    try:
        cookies = cookie_jar.filter_cookies(url)
        if name in cookies:
            return cookies[name].value
    except Exception:
        return None
    return None


def _find_auth_cookie(
    cookie_jar: aiohttp.CookieJar, urls: List[URL]
) -> tuple[str, Optional[str]]:
    """
    Look for the auth cookie across multiple scopes, and accept different names.
    """
    candidates = [
        ".ASPXMOBC",
        ".ASPXAUTH",
        "ASPXAUTH",
        ".AspNet.ApplicationCookie",
        ".NetportAuth",
    ]

    # First try by exact candidate names
    for u in urls:
        cookies = cookie_jar.filter_cookies(u)
        for name in candidates:
            if name in cookies:
                return name, cookies[name].value

    # Fallback: any cookie that *looks like* an auth cookie (starts with .ASPX)
    for u in urls:
        cookies = cookie_jar.filter_cookies(u)
        for name in cookies.keys():
            if name.upper().startswith(".ASPX"):
                return name, cookies[name].value

    return "None", None
