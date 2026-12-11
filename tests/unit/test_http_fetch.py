from __future__ import annotations

import httpx
import pytest

from scripts import scrape_closures as sc
from scripts import scrape_hours as sh
from scripts.http_fetch import get_text

URL = "https://www.stadt-zuerich.ch/x.html"


def _resp(status: int, text: str = "") -> httpx.Response:
    return httpx.Response(status, text=text, request=httpx.Request("GET", URL))


class _Seq:
    """Callable returning/raising queued outcomes, recording call count."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def __call__(self, url, **kwargs):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_returns_body_on_first_success():
    get = _Seq(_resp(200, "ok"))
    assert get_text(URL, get=get, sleep=lambda s: None) == "ok"
    assert get.calls == 1


def test_retries_connect_timeout_then_succeeds():
    get = _Seq(httpx.ConnectTimeout("timed out"), _resp(200, "ok"))
    sleeps: list[float] = []
    assert get_text(URL, get=get, sleep=sleeps.append, backoff_s=5) == "ok"
    assert get.calls == 2
    assert sleeps == [5]


def test_retries_5xx_with_exponential_backoff():
    get = _Seq(_resp(503), _resp(502), _resp(200, "ok"))
    sleeps: list[float] = []
    assert get_text(URL, get=get, sleep=sleeps.append, backoff_s=2) == "ok"
    assert sleeps == [2, 4]


def test_reraises_transport_error_after_attempts_exhausted():
    get = _Seq(*[httpx.ConnectTimeout("timed out")] * 3)
    with pytest.raises(httpx.ConnectTimeout):
        get_text(URL, attempts=3, get=get, sleep=lambda s: None)
    assert get.calls == 3


def test_raises_http_error_when_retryable_status_persists():
    get = _Seq(_resp(503), _resp(503))
    with pytest.raises(httpx.HTTPStatusError):
        get_text(URL, attempts=2, get=get, sleep=lambda s: None)
    assert get.calls == 2


def test_does_not_retry_permanent_client_error():
    get = _Seq(_resp(404))
    with pytest.raises(httpx.HTTPStatusError):
        get_text(URL, get=get, sleep=lambda s: None)
    assert get.calls == 1


def test_rejects_zero_attempts():
    with pytest.raises(ValueError):
        get_text(URL, attempts=0)


def test_scrapers_fetch_through_the_retrying_helper(monkeypatch):
    seen: list[str] = []

    def fake(url, **kwargs):
        seen.append(url)
        return "html"

    monkeypatch.setattr(sh, "get_text", fake)
    monkeypatch.setattr(sc, "get_text", fake)
    assert sh.fetch(URL) == "html"
    assert sc.fetch_page(URL) == "html"
    assert seen == [URL, URL]
