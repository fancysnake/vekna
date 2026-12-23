import asyncio
import contextlib
import logging
import socket
import struct
from collections.abc import AsyncIterator, Callable
from pathlib import Path

from vekna.pacts.routing import Routes, SocketPathError, Surface
from vekna.wire import (
    FRAME_LIMIT,
    VERSION,
    AdmissionRequested,
    AltarRequested,
    Asked,
    CastCancelRequested,
    CastGoodbye,
    CastMessage,
    CastRequested,
    CastSeen,
    DaemonVersion,
    DecideClaimed,
    DecideReleased,
    DecideResolved,
    ReplayMark,
    StopRequested,
    SurfaceHello,
    VersionRequested,
    VigilsRequested,
    WireMessage,
    cast_frames,
    encode_frame,
    read_frames,
)

_SOCKET_MODE = 0o600
_CONNECT_SECONDS = 2.0
_GONE = "socket closed without a goodbye"
_NOT_ITS_OWN = "sent a frame for cast"
# What Linux hands out for `SO_PEERCRED`: pid, uid, gid.
_CREDENTIALS = struct.Struct("3i")

_log = logging.getLogger(__name__)


# Writes are buffered, never awaited: a surface that has stopped reading must
# not be able to stall the cast whose event it is being sent.
# ponytail: unbounded buffer. A surface that never drains grows the daemon's
# memory; dropping it after a high-water mark is the upgrade.
class SocketSurface(Surface):
    def __init__(self, writer: asyncio.StreamWriter) -> None:
        self._writer = writer

    def send(self, message: WireMessage) -> None:
        self._writer.write(encode_frame(message))


# Closing the server only stops it accepting; the connections it already handed
# out stay open. A daemon that ends has to take them with it, or a peer surface
# is left painting a view nobody will ever change again.
class Serving:
    def __init__(
        self,
        server: asyncio.Server,
        writers: set[asyncio.StreamWriter],
        *,
        stopping: asyncio.Event,
        ending: asyncio.Event,
    ) -> None:
        self._server = server
        self._writers = writers
        self._stopping = stopping
        self._ending = ending

    # Until a connection opens with `StopRequested`. What ending means is the
    # caller's: this only says that somebody asked.
    async def stopped(self) -> None:
        await self._stopping.wait()

    # Awaited one by one rather than left to `wait_closed`, which on 3.11 comes
    # back the moment the server stops accepting: what is buffered for a peer
    # surface is written as the daemon ends, not dropped with it.
    async def close(self) -> None:
        self._ending.set()
        self._server.close()
        closing = list(self._writers)
        for writer in closing:
            writer.close()
        await self._server.wait_closed()
        for writer in closing:
            with contextlib.suppress(OSError):
                await writer.wait_closed()


async def alive(path: Path) -> bool:
    # `TimeoutError` is an `OSError` from 3.11 on, so the bound `attach` puts on
    # the connect needs nothing said about it here.
    try:
        _, writer = await attach(path)
    except OSError:
        return False
    writer.close()
    with contextlib.suppress(OSError):
        await writer.wait_closed()
    return True


# Bounded, because a connect to a listening socket whose backlog is full waits
# rather than failing: a daemon wedged that way would otherwise hang the next
# `vekna` — on its liveness probe, with nothing on screen to say why.
async def attach(path: Path) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    return await asyncio.wait_for(
        asyncio.open_unix_connection(str(path), limit=FRAME_LIMIT),
        timeout=_CONNECT_SECONDS,
    )


# Binds, having been asked. `create_unix_server` unlinks an existing socket file
# for us: bind never reports the address as taken, so a second daemon would
# silently steal a live one's socket and leave it listening where nothing can
# reach it. What stops that is the caller's lock beside the socket, held for the
# daemon's whole life.
async def serve(*, path: Path, routes: Routes) -> Serving:
    writers: set[asyncio.StreamWriter] = set()
    stopping = asyncio.Event()
    ending = asyncio.Event()

    # What a connection opens with is what it is, and that is settled once: a
    # surface is fanned out to, a stop ends the daemon, an altar, a version, an
    # admission, a mark and a pause of the vigils are answered, a cast to queue
    # is too, anything else is a cast and is routed. The first frame is the
    # only place they can be told apart, so it is the only place that asks.
    async def handle(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        writers.add(writer)
        frames = aiter(read_frames(reader))
        try:
            opened = await _opening(frames)
            if isinstance(opened, SurfaceHello):
                await _as_surface(
                    frames,
                    SocketSurface(writer),
                    routes=routes,
                    marks_replay=opened.marks_replay,
                )
            elif isinstance(opened, StopRequested):
                _log.info("stop asked by %s", _asker(writer))
                stopping.set()
            elif isinstance(opened, Asked):
                writer.write(encode_frame(await _answer(opened, routes)))
                with contextlib.suppress(OSError):
                    await writer.drain()
            elif isinstance(opened, CastMessage):
                await _as_cast(
                    opened,
                    cast_frames(frames),
                    peer=SocketSurface(writer),
                    routes=routes,
                    ending=ending,
                )
        finally:
            writers.discard(writer)
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()

    if await asyncio.to_thread(_occupied, path):
        msg = f"{path} is not a socket — vekna has nowhere to bind"
        raise SocketPathError(msg)
    server = await asyncio.start_unix_server(handle, path=str(path), limit=FRAME_LIMIT)
    await asyncio.to_thread(path.chmod, _SOCKET_MODE)
    return Serving(server, writers, stopping=stopping, ending=ending)


# The process on the other end and the one that started it, for a stop nobody
# remembers asking for. Only Linux names a socket's peer. Never raises: the
# stop it is logged for must not wait on it.
def _asker(writer: asyncio.StreamWriter) -> str:
    unnamed = "a process this system does not name"
    if not hasattr(socket, "SO_PEERCRED"):
        return unnamed
    peer: socket.socket = writer.get_extra_info("socket")
    try:
        held = peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, _CREDENTIALS.size)
    except OSError:
        return unnamed
    credentials: tuple[int, int, int] = _CREDENTIALS.unpack(held)
    pid = credentials[0]
    try:
        status = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
        parent = int(status.partition("PPid:")[2].split()[0])
        return f"{_process(pid)}, started by {_process(parent)}"
    except OSError:
        return f"pid {pid} (gone)"
    except (IndexError, ValueError):
        return f"pid {pid}"


def _process(pid: int) -> str:
    command = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ")
    return f"pid {pid} ({command.decode(errors='replace').strip()})"


async def _answer(opened: Asked, routes: Routes) -> WireMessage:
    match opened:
        case VersionRequested():
            return DaemonVersion(version=VERSION)
        case AltarRequested():
            return await routes.altar(opened)
        case AdmissionRequested():
            return await routes.admit(opened)
        case CastSeen():
            return routes.mark(opened)
        case VigilsRequested():
            return routes.vigils(opened)
        case _:
            return await routes.queue(opened)


# A dead socket file is cleared away by `create_unix_server` itself. Anything
# else at that path is somebody's file, and is not vekna's to delete.
def _occupied(path: Path) -> bool:
    return path.exists() and not path.is_socket()


# A connection that says nothing readable is nobody, and there is no cast to
# tell about it — which is the one case the goodbye below cannot cover.
async def _opening(frames: AsyncIterator[WireMessage]) -> WireMessage | None:
    with contextlib.suppress(StopAsyncIteration, ValueError, OSError):
        return await anext(frames)
    return None


# A surface is fanned out to, and says five things back: start a cast, claim
# a prompt, release its claim, answer a prompt, and cancel a cast. Anything
# else it sends is read past, to notice the disconnect. Attaching sends it the
# whole replay, so the marks around that are the replay's two ends.
async def _as_surface(
    frames: AsyncIterator[WireMessage],
    surface: Surface,
    *,
    routes: Routes,
    marks_replay: bool,
) -> None:
    if marks_replay:
        surface.send(ReplayMark(ended=False))
    routes.attach_surface(surface)
    if marks_replay:
        surface.send(ReplayMark(ended=True))
    try:
        with contextlib.suppress(ValueError, OSError):
            async for message in frames:
                if isinstance(message, CastRequested):
                    routes.request(surface, message)
                elif isinstance(message, DecideResolved):
                    routes.answer(surface, message)
                elif isinstance(message, DecideClaimed):
                    routes.claim(surface, message)
                elif isinstance(message, DecideReleased):
                    routes.release(surface, message)
                elif isinstance(message, CastCancelRequested):
                    routes.cancel(surface, message)
    finally:
        routes.detach_surface(surface)


# A cast that goes without a goodbye gets one anyway, or the daemon would hold
# it as running for as long as it runs. A cast this daemon hangs up on as it
# ends gets none: it runs on and rejoins the next daemon, and a goodbye would
# free its tree under it and end the await of the cast that queued it.
# A frame this daemon cannot read, and a connection lost mid-frame, both end
# this one connection and say so in that goodbye: killing the daemon over
# either would take every other cast down with it.
# Whose cast this is was settled by the opening frame, so a frame naming another
# one is not routed: it would otherwise let any process on this account write
# into a cast it is not — and a `CastGoodbye` for somebody else would count as
# this connection's own, leaving the cast that did open it running forever.
# The connection is the cast's peer for as long as it lasts: what the daemon
# writes back to a cast — an answer, a slot — goes down it.
async def _as_cast(
    opened: CastMessage,
    frames: AsyncIterator[CastMessage],
    *,
    peer: Surface,
    routes: Routes,
    ending: asyncio.Event,
) -> None:
    said_goodbye = isinstance(opened, CastGoodbye)
    on_message = routes.apply

    # Noted on the way past rather than read back off the loop, because reading
    # is what raises: a cast that said goodbye and then lost its socket must not
    # be told it disconnected on top of the ending it gave itself.
    def heard(message: CastMessage) -> None:
        nonlocal said_goodbye
        on_message(message)
        said_goodbye = isinstance(message, CastGoodbye)

    detail = _GONE
    routes.open_cast(opened.cast_id, peer)
    try:
        heard(opened)
        detail = await _reading(opened, frames, on_message=heard)
    except ValueError as error:
        detail = f"unreadable frame: {error}"
    except OSError as error:
        detail = f"connection lost: {error}"
    finally:
        routes.close_cast(opened.cast_id, peer)
        if not said_goodbye and not ending.is_set():
            on_message(
                CastGoodbye(
                    cast_id=opened.cast_id, status="disconnected", detail=detail
                )
            )


# Why the reading ended, for the goodbye above to carry.
async def _reading(
    opened: CastMessage,
    frames: AsyncIterator[CastMessage],
    *,
    on_message: Callable[[CastMessage], None],
) -> str:
    async for message in frames:
        if message.cast_id != opened.cast_id:
            return f"{_NOT_ITS_OWN} {message.cast_id!r}"
        on_message(message)
    return _GONE
