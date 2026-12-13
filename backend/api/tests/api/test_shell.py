"""The app shell is fetched from wke-web, kept briefly, and refused when it is not the shell."""

from __future__ import annotations

import asyncio
import types
from collections.abc import Callable

import httpx
import pytest

from tests.support.web import SHELL_HTML, make_web_client
from wke.api import shell as shell_module
from wke.api.shell import ShellSource, ShellUnavailable


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Replace the shell module's clock, leaving the event loop's own untouched."""
    now = [1000.0]
    monkeypatch.setattr(shell_module, "time", types.SimpleNamespace(monotonic=lambda: now[0]))
    return now


def scripted_client(
    answers: list[httpx.Response | Exception], gate: asyncio.Event | None = None
) -> tuple[httpx.AsyncClient, list[str]]:
    """Build a wke-web client that gives the answers in order, after `gate` opens."""
    queue = iter(answers)
    asked: list[str] = []

    async def handle(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        if gate is not None:
            await gate.wait()

        answer = next(queue)
        if isinstance(answer, Exception):
            raise answer
        return answer

    transport = httpx.MockTransport(handle)
    return httpx.AsyncClient(transport=transport, base_url="http://wke-web.test"), asked


def ok() -> httpx.Response:
    return httpx.Response(200, text=SHELL_HTML)


async def test_the_shell_is_fetched_again_once_its_copy_is_old(clock: list[float]) -> None:
    asked: list[str] = []
    source = ShellSource(make_web_client(requests=asked))

    first = await source.get()
    clock[0] += shell_module.CACHE_TTL_SECONDS - 1
    await source.get()
    clock[0] += 2
    await source.get()

    assert first == SHELL_HTML
    assert asked == ["/index.html", "/index.html"]


@pytest.mark.parametrize(
    ("html", "status"),
    [
        (SHELL_HTML, 404),
        (SHELL_HTML, 500),
        ("<html><head></head><body>no root</body></html>", 200),
        ("not a page", 200),
        (SHELL_HTML + "x" * shell_module.MAX_SHELL_BYTES, 200),
    ],
)
async def test_what_is_not_the_shell_is_refused(html: str, status: int) -> None:
    source = ShellSource(make_web_client(html, status))

    with pytest.raises(ShellUnavailable):
        await source.get()


@pytest.mark.parametrize("error", [httpx.ConnectError("down"), httpx.ReadTimeout("slow")])
async def test_a_failure_is_remembered_briefly_then_wke_web_is_asked_again(
    clock: list[float], error: Exception
) -> None:
    client, asked = scripted_client([error, ok()])
    source = ShellSource(client)

    with pytest.raises(ShellUnavailable):
        await source.get()
    with pytest.raises(ShellUnavailable):
        await source.get()
    assert len(asked) == 1

    clock[0] += shell_module.FAILURE_TTL_SECONDS
    assert await source.get() == SHELL_HTML
    assert len(asked) == 2


async def test_an_old_copy_is_not_served_when_the_refresh_fails(clock: list[float]) -> None:
    client, _ = scripted_client([ok(), httpx.Response(502, text="bad gateway")])
    source = ShellSource(client)
    await source.get()

    clock[0] += shell_module.CACHE_TTL_SECONDS

    with pytest.raises(ShellUnavailable):
        await source.get()


async def gather_gets(source: ShellSource, count: int) -> list[str | BaseException]:
    return await asyncio.gather(*(source.get() for _ in range(count)), return_exceptions=True)


@pytest.mark.parametrize(
    ("answer", "check"),
    [
        pytest.param(ok, lambda result: result == SHELL_HTML, id="success"),
        pytest.param(
            lambda: httpx.ReadTimeout("slow"),
            lambda result: isinstance(result, ShellUnavailable),
            id="timeout",
        ),
    ],
)
async def test_concurrent_requests_share_one_fetch(
    clock: list[float],
    answer: Callable[[], httpx.Response | Exception],
    check: Callable[[object], bool],
) -> None:
    gate = asyncio.Event()
    client, asked = scripted_client([answer() for _ in range(20)], gate)
    source = ShellSource(client)

    pending = asyncio.ensure_future(gather_gets(source, 20))
    await asyncio.sleep(0)
    gate.set()
    results = await pending

    assert asked == ["/index.html"]
    assert all(check(result) for result in results)
