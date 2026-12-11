"""Resilient HTTP GET for the scheduled scrapers.

stadt-zuerich.ch occasionally drops connections from GitHub-hosted runners
(Hours sync run 48665543823: httpx.ConnectTimeout on the first and only
attempt). A bounded retry with backoff absorbs those blips; permanent errors
(4xx other than 408/429) still fail immediately so real breakage stays loud.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import httpx

RETRY_STATUS = frozenset({408, 429, 500, 502, 503, 504})
DEFAULT_ATTEMPTS = 4
DEFAULT_BACKOFF_S = 5.0


def get_text(
    url: str,
    *,
    attempts: int = DEFAULT_ATTEMPTS,
    backoff_s: float = DEFAULT_BACKOFF_S,
    timeout_s: float = 30.0,
    get: Callable[..., httpx.Response] = httpx.get,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """GET `url` and return the body, retrying transient failures.

    Retries transport errors (connect/read timeouts, resets) and RETRY_STATUS
    responses with exponential backoff (backoff_s, 2x, 4x, ...). The last
    error is raised once attempts are exhausted.
    """
    if attempts < 1:
        raise ValueError("attempts must be >= 1")
    for attempt in range(1, attempts + 1):
        try:
            response = get(url, timeout=timeout_s, follow_redirects=True)
            if response.status_code not in RETRY_STATUS or attempt == attempts:
                response.raise_for_status()
                return response.text
            reason = f"HTTP {response.status_code}"
        except httpx.TransportError as exc:
            if attempt == attempts:
                raise
            reason = type(exc).__name__
        print(f"[retry] {url}: {reason} (attempt {attempt}/{attempts})", flush=True)
        sleep(backoff_s * 2 ** (attempt - 1))
    raise AssertionError("unreachable")  # pragma: no cover
