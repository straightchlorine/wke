"""The single-page app's index.html, fetched from wke-web and cached briefly in-process.

The built file names its scripts and styles by content hash, which changes on every
deploy, so the page cannot be baked into the API image: it is read from wke-web
(WEB_URL) and kept for CACHE_TTL_SECONDS. The time is short so a page sent right after
a deploy names the new assets, not ones the new pods no longer have.
"""

from __future__ import annotations

import asyncio
import logging
import time

import httpx

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 5
# After a failed fetch, requests in this window fail at once instead of each waiting
# for its own timeout.
FAILURE_TTL_SECONDS = 5
MAX_SHELL_BYTES = 512 * 1024
SHELL_PATH = "/index.html"
ROOT_MARKER = '<div id="root"></div>'


class ShellUnavailable(Exception):
    """The app shell could not be fetched, or what came back is not the app shell."""


class ShellSource:
    """Fetches index.html from wke-web and keeps it for CACHE_TTL_SECONDS.

    One request fetches at a time; the others wait for its result.

    Args:
        client: an httpx client whose base_url is wke-web.
    """

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client
        self._lock = asyncio.Lock()
        self._cached: tuple[float, str] | None = None
        self._failed_at: float | None = None

    def _fresh(self) -> str | None:
        """Return the cached shell while it is fresh.

        Returns:
            str | None: the shell, or None when it must be fetched.

        Raises:
            ShellUnavailable: when a fetch failed less than FAILURE_TTL_SECONDS ago.
        """
        now = time.monotonic()
        if self._cached is not None and now - self._cached[0] < CACHE_TTL_SECONDS:
            return self._cached[1]
        if self._failed_at is not None and now - self._failed_at < FAILURE_TTL_SECONDS:
            raise ShellUnavailable("wke-web failed a moment ago")
        return None

    async def get(self) -> str:
        """Return the app shell, fetching it when the cached copy is no longer fresh.

        Returns:
            str: the HTML of index.html, checked to hold a head and the empty root element.

        Raises:
            ShellUnavailable: when wke-web does not answer with the page, now or less than
                FAILURE_TTL_SECONDS ago. A stale copy is never served after a failed
                refresh, because the hashed assets it names may be gone.
        """
        html = self._fresh()
        if html is not None:
            return html

        async with self._lock:
            html = self._fresh()
            if html is not None:
                return html

            try:
                html = await self._fetch()
            except ShellUnavailable:
                self._failed_at = time.monotonic()
                raise

            self._cached = (time.monotonic(), html)
            self._failed_at = None
            return html

    async def _fetch(self) -> str:
        """Fetch and check index.html once.

        Returns:
            str: the HTML of index.html.

        Raises:
            ShellUnavailable: on a network error, a status other than 200, a body over
                MAX_SHELL_BYTES, or a body that lacks the head or the root element.
        """
        try:
            response = await self._client.get(SHELL_PATH)
        except httpx.HTTPError as exc:
            logger.warning("app shell fetch failed: %s", type(exc).__name__)
            raise ShellUnavailable("wke-web is not reachable") from exc

        if response.status_code != 200 or len(response.content) > MAX_SHELL_BYTES:
            logger.warning("app shell fetch answered %s", response.status_code)
            raise ShellUnavailable("wke-web did not answer with the app shell")

        html = response.text
        if "</head>" not in html or ROOT_MARKER not in html:
            logger.warning("app shell has no head or no empty root element")
            raise ShellUnavailable("the answer is not the app shell")

        return html
