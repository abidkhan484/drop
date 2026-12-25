"""Reads public pages politely and refuses to treat a block page as data.

Many agents run at once, so the pause between requests to one site is kept in a lock file that all
processes share. When a site answers with a CAPTCHA or a block page this raises Blocked, and every
process leaves that site alone for REST_HOURS. Nothing tries to get around a refusal.
"""

import json
import os
import re
import time
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from dropship import robots
from dropship.files import alone

GAP_SECONDS = float(os.environ.get("DROPSHIP_GAP", "1.5"))
SLOW_SITES = {"www.daraz.com.bd": 3.0, "www.daraz.pk": 3.0, "www.daraz.lk": 3.0, "www.daraz.com.np": 3.0}  # seconds between two visits
REST_HOURS = 12
REDIRECTS = 5
LOCKS = Path(os.environ.get("DROPSHIP_LOCKS", "data/locks"))
USER_AGENT = "product-research-script/0.1"  # says that it is a script
BLOCK_SIGNS = re.compile(
    r"enter the characters you see below|api-services-support@amazon|automated access to amazon"
    r"|_____tmd_____|x5secdata|/punish\?|unusual traffic from your"
    r"|<title>\s*(just a moment|attention required|access denied|robot check)",
    re.IGNORECASE,
)


class Blocked(Exception):
    """The site refused an automated visit."""


class NotAllowed(Blocked):
    """The shop owner has not allowed visits to this site."""


@dataclass(frozen=True)
class Page:
    url: str
    status: int
    text: str
    fetched_at: str

    def json(self):
        return json.loads(self.text)


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def age_in_days(path: Path) -> float:
    return (time.time() - path.stat().st_mtime) / 86400


@contextmanager
def turn(url: str, gap: float | None = None):
    """Waits until it is this process's turn to call the site."""
    host = urlsplit(url).hostname or "unknown"
    if reason := robots.closed(host):
        raise NotAllowed(reason)
    gap = SLOW_SITES.get(host, GAP_SECONDS) if gap is None else gap
    with alone(LOCKS / f"{host}.lock") as lock:
        if (since := _refused_since(host)) is not None:
            raise Blocked(f"{host} refused a visit {since:.0f} hours ago and is left alone for {REST_HOURS} hours")
        lock.seek(0)
        last = float(lock.read() or 0)
        time.sleep(max(0.0, min(gap, last + gap - time.time())))
        lock.seek(0)
        lock.truncate()
        lock.write(str(time.time()))
        lock.flush()
        yield


def _refused_since(host: str) -> float | None:
    """Hours since the site refused a visit, or None when it may be visited."""
    mark = LOCKS / f"{host}.refused"
    hours = age_in_days(mark) * 24 if mark.exists() else REST_HOURS
    return hours if hours < REST_HOURS else None


def check(url: str, status: int, text: str, asked: str | None = None) -> Page:
    """The page, unless the site refused. The refusal is noted for the address that was asked too: many sites send a
    visitor on to another address and refuse there."""
    sign = BLOCK_SIGNS.search(text[:200_000])
    if status in (401, 403, 429, 503) or sign:
        host = urlsplit(url).hostname
        LOCKS.mkdir(parents=True, exist_ok=True)
        for name in {host, urlsplit(asked or url).hostname}:
            (LOCKS / f"{name}.refused").write_text(f"{now()} HTTP {status} {sign[0] if sign else ''} {url}\n")
        raise Blocked(f"{host} refused the visit (HTTP {status}{f', {sign[0]!r}' if sign else ''}): {url}")
    if status >= 400:
        raise httpx.HTTPError(f"HTTP {status}: {url}")
    return Page(url, status, text, now())


@contextmanager
def _answer(url: str, method: str = "GET", *, headers: dict | None = None, gap: float | None = None, visit: httpx.Client | None = None, **request):
    """What the site answers, while it is still this process's turn, so that a refusal is noted before the next one asks.

    Every redirect is a visit of its own: it may lead to a site that must not be visited."""
    with nullcontext(visit) if visit else httpx.Client() as client:
        for _ in range(REDIRECTS + 1):
            with turn(url, gap):
                response = client.request(method, url, headers={"User-Agent": USER_AGENT, **(headers or {})}, follow_redirects=False, **request)
                if not response.has_redirect_location:
                    yield response
                    return
            method, url = "GET", str(response.next_request.url)
            request |= {"params": None, "data": None}
    raise httpx.HTTPError(f"Too many redirects, the last one to {url}")


def get(url: str, *, params: dict | None = None, form: dict | None = None, headers: dict | None = None, visit: httpx.Client | None = None) -> Page:
    """Plain HTTP request. A form is posted. Pass a client as visit to keep the cookies from one request to the next."""
    headers = {"Accept-Language": "en-US,en;q=0.9", **(headers or {})}
    with _answer(url, "POST" if form else "GET", params=params, data=form, headers=headers, visit=visit, timeout=25) as response:
        return check(str(response.url), response.status_code, response.text, url)


def image(url: str) -> bytes | None:
    """A product photo, or None when it cannot be read."""
    try:
        with _answer(url, gap=0.4, timeout=15) as response:
            if response.status_code in (429, 503):  # but not 403, which photo stores answer when a photo is gone
                check(str(response.url), response.status_code, "", url)
            return response.content if response.status_code == 200 else None
    except (Blocked, httpx.HTTPError, httpx.InvalidURL):
        return None
