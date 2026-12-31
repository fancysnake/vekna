import asyncio
import contextlib
import itertools
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from aiohttp import WSCloseCode, WSMessageTypeError, web
from pydantic import BaseModel, ValidationError

from vekna.mills.book.contents import contents, walked
from vekna.pacts.casts import Casts, Reading

from .page import DOCUMENT, cast_markup, contents_markup

_HOST = "127.0.0.1"
_LOCAL = frozenset({_HOST, "localhost", "::1"})
_NOT_LOCAL = "vekna web answers only a request that names this machine"
_OTHER_SITE = "vekna web answers only its own page"
# shortcut: every open page is drawn again this often and sent when it differs,
# upgrade to a push per event when a tick of delay or its cost is felt.
_TICK_SECONDS = 0.5
_Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


# A page of another site can make a browser call this port, and can give its
# own name this machine's address. Neither names this machine as itself.
@web.middleware
async def _local_only(request: web.Request, handler: _Handler) -> web.StreamResponse:
    if request.url.host not in _LOCAL:
        raise web.HTTPForbidden(text=_NOT_LOCAL)
    origin = request.headers.get("Origin")
    if origin is not None and origin != f"{request.scheme}://{request.host}":
        raise web.HTTPForbidden(text=_OTHER_SITE)
    return await handler(request)


# What one open page is on: the line it opened, whose cast shows its rites in
# the contents.
@dataclass
class _Open:
    reading: Reading
    key: str | None = None


@dataclass(frozen=True)
class _Room:
    casts: Casts
    history_after: timedelta
    pages: set[web.WebSocketResponse] = field(default_factory=set)

    @staticmethod
    async def document(_: web.Request) -> web.Response:
        return web.Response(text=DOCUMENT, content_type="text/html")

    # Draws the page whenever it differs from what was sent, and again as soon
    # as the page says something or a tick passes. A close is no text, and ends
    # it; anything else that is no text is passed over.
    async def live(self, request: web.Request) -> web.WebSocketResponse:
        socket = web.WebSocketResponse()
        await socket.prepare(request)
        opened = _Open(reading=Reading(history_after=self.history_after))
        sent: dict[str, str] | None = None
        self.pages.add(socket)
        try:
            with contextlib.suppress(ConnectionError):
                for _ in itertools.takewhile(
                    lambda _: not socket.closed, itertools.count()
                ):
                    if (picture := self._picture(opened)) != sent:
                        await socket.send_json(picture)
                        sent = picture
                    with contextlib.suppress(TimeoutError, WSMessageTypeError):
                        said = await socket.receive_str(timeout=_TICK_SECONDS)
                        _hear(opened, str(said))
        finally:
            self.pages.discard(socket)
        return socket

    # A server waits for its open requests before it ends, and a page left
    # open is one that never would.
    async def close(self, _: web.Application) -> None:
        for socket in set(self.pages):
            await socket.close(code=WSCloseCode.GOING_AWAY)

    # With no line opened, or with its line gone, the page is on the first
    # cast, which is what it was opened to look at.
    def _picture(self, opened: _Open) -> dict[str, str]:
        now = datetime.now(UTC)
        views = list(self.casts.casts.values())
        lines = [entry for entry, _ in walked(contents(views, opened.reading, now))]
        entry = next(
            (entry for entry in lines if entry.key == opened.key),
            next((entry for entry in lines if entry.kind == "cast"), None),
        )
        opened.key = None if entry is None else entry.key
        if entry is not None and entry.view is not None:
            opened.reading.kept_open = entry.view.hello.cast_id
        entries = contents(views, opened.reading, now)
        return {
            "contents": contents_markup(entries, now, opened.key),
            "cast": cast_markup(entry, now),
        }


# The one thing a page says: which line it opens.
class _Opens(BaseModel):
    open: str


# Anything else a page says is passed over.
def _hear(opened: _Open, said: str) -> None:
    with contextlib.suppress(ValidationError):
        opened.key = _Opens.model_validate_json(said).open


def application(*, casts: Casts, history_after: timedelta) -> web.Application:
    room = _Room(casts=casts, history_after=history_after)
    app = web.Application(middlewares=[_local_only])
    app.on_shutdown.append(room.close)
    app.add_routes([web.get("/", room.document), web.get("/live", room.live)])
    return app


# Serves the page on this machine alone until cancelled, saying its address
# once the port is its own. `after` is how long after it ended a cast leaves
# the contents. Raises `OSError` when the port is taken.
async def serve(
    *, casts: Casts, port: int, after: timedelta, said: Callable[[str], None]
) -> None:
    runner = web.AppRunner(application(casts=casts, history_after=after))
    await runner.setup()
    try:
        await web.TCPSite(runner, _HOST, port).start()
        said(f"http://{_HOST}:{port}")
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
