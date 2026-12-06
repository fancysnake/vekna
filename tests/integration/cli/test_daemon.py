import asyncio
import contextlib
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import textwrap
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import click
import pytest
from click.testing import CliRunner, Result
from typing_extensions import override

from tests.conftest import end_spawned_casts, versioned
from vekna.gates.cli.tui import VeknaApp
from vekna.inits.cli import init_command, read_log, recall_past, tui_window, window
from vekna.inits.daemon import CLI_MODULE, _look, serve_daemon, stop_daemon
from vekna.lexicon._inits import _FOLLOWING, _LEFT, _drive
from vekna.lexicon._links.follow import DAEMON_WENT
from vekna.links.journal import Journal
from vekna.links.socket_server import alive, attach, serve
from vekna.links.spawner import Spawner, pid_alive
from vekna.links.worktrees import GitTrees
from vekna.mills.hub import Hub
from vekna.mills.vigils import Vigils
from vekna.pacts.casts import DamagedRun, UnreadCast, run_cast_id
from vekna.pacts.circle import Tending, VigilBook
from vekna.pacts.screen import Screen
from vekna.wire import (
    VERSION,
    AltarRequested,
    AwaitRequested,
    AwaitWithdrawn,
    CastCancelRequested,
    CastGoodbye,
    CastHello,
    CastQueued,
    CastRefused,
    CastRequested,
    CastSeen,
    CodingSlotGranted,
    CodingSlotReleased,
    CodingSlotRequested,
    DaemonVersion,
    DecideClaimed,
    DecideReleased,
    DecideRequested,
    EnqueueRefused,
    EnqueueRequested,
    RiteDelta,
    RiteFinished,
    RiteStarted,
    RunRecord,
    StopRequested,
    SurfaceHello,
    TreeBlocked,
    TreeFreed,
    WireMessage,
    default_state_root,
    encode_frame,
    events_log,
    mark_seen,
    project_of,
    read_frames,
    set_vigils_paused,
    vigils_paused,
)

_WHEN = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
_PATIENCE = 400
_TICK = 0.01
_REFUSED = 2
_QUEUED_N = 2
# The version asked before the cast, then whether there is room for it, the
# version again as it attaches, then the cast's own connection.
_UNTIL_THE_CAST_ATTACHED = 4


# Of the project the test is standing in unless told otherwise, which is the
# one a bare `vekna` there opens on: the fixture stands it in no repository, so
# that is the directory itself.
def _hello(
    cast_id: str = "c1",
    ritual: str = "fix_demo",
    started_at: datetime = _WHEN,
    project: str | None = None,
) -> CastHello:
    return CastHello(
        cast_id=cast_id,
        project_root="/home/someone/proj",
        ritual=ritual,
        components={},
        started_at=started_at,
        project=project if project is not None else str(Path.cwd().resolve()),
    )


def _started(cast_id: str = "c1") -> RiteStarted:
    return RiteStarted(
        cast_id=cast_id,
        rite_id="r1",
        parent_id=None,
        name="run_tests",
        category="step",
        started_at=_WHEN,
    )


# A terminal nobody is sitting at until the test types. Reading blocks on the
# queue, which is what a real one does between keystrokes.
class _Keys(Screen):
    def __init__(self) -> None:
        self.frames: list[str] = []
        self._typed: asyncio.Queue[str | None] = asyncio.Queue()

    def show(self, screen: str) -> None:
        self.frames.append(screen)

    async def read_line(self) -> str | None:
        return await self._typed.get()

    def press(self, key: str) -> None:
        self._typed.put_nowait(key)

    def painted(self, text: str) -> bool:
        return any(text in frame for frame in self.frames)

    # What is on screen now, as opposed to what has ever been on it: going back
    # to the list is only visible in the last frame, since the frame that
    # drilled in is still in `frames` either way.
    def showing(self, text: str) -> bool:
        return bool(self.frames) and text in self.frames[-1]


async def _eventually(ready: Callable[[], bool]) -> None:
    for _ in range(_PATIENCE):
        if ready():
            return
        await asyncio.sleep(_TICK)
    msg = f"gave up after {_PATIENCE * _TICK:.1f}s waiting for the view to catch up"
    raise AssertionError(msg)


async def _say(path: Path, *messages: WireMessage) -> asyncio.StreamWriter:
    _, writer = await attach(path)
    for message in messages:
        writer.write(encode_frame(message))
    await writer.drain()
    return writer


# The daemon in this process, headless, and stopped the way `vekna stop` does
# it — which is also what proves it was still up after every `q` in the test.
@contextlib.asynccontextmanager
async def _served(
    socket_path: Path, *, debug: Path | None = None, ends_casts: bool = True
) -> AsyncGenerator[asyncio.Task[int]]:
    host = asyncio.create_task(serve_daemon(debug=debug))
    await _eventually(socket_path.exists)
    try:
        yield host
    finally:
        await stop_daemon()
        await host
        if ends_casts:
            await end_spawned_casts(socket_path.parent / "runs")


# What the drawn window says, which a headless one paints for nobody.
def _notes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    said: list[str] = []
    say = VeknaApp.say

    def heard(app: VeknaApp, note: str) -> None:
        said.append(note)
        say(app, note)

    monkeypatch.setattr(VeknaApp, "say", heard)
    return said


@pytest.fixture(name="socket_path")
def _socket_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("VEKNA_SOCKET", str(tmp_path / "vekna.sock"))
    monkeypatch.setenv("VEKNA_RUNS", str(tmp_path / "runs"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    monkeypatch.chdir(tmp_path)
    return tmp_path / "vekna.sock"


@pytest.mark.asyncio
class TestTheView:
    @staticmethod
    async def test_q_leaves_the_daemon_running(socket_path: Path):
        keys = _Keys()
        async with _served(socket_path) as host:
            writer = await _say(socket_path, _hello(), _started())
            peer = asyncio.create_task(window(screen=keys))
            await _eventually(lambda: keys.painted("fix_demo"))

            keys.press("q")

            assert await peer == 0
            assert not host.done()
            assert await alive(socket_path)
            writer.close()
        assert keys.painted("vekna — 1 running")
        assert await host == 0

    @staticmethod
    async def test_a_number_drills_in_and_b_comes_back(socket_path: Path):
        keys = _Keys()
        async with _served(socket_path):
            writer = await _say(
                socket_path,
                _hello(),
                _started(),
                RiteStarted(
                    cast_id="c1",
                    rite_id="r2",
                    parent_id="r1",
                    name="shell",
                    category="medium",
                    started_at=_WHEN,
                ),
                RiteFinished(
                    cast_id="c1", rite_id="r2", status="ok", finished_at=_WHEN
                ),
            )
            peer = asyncio.create_task(window(screen=keys))
            await _eventually(lambda: keys.painted("fix_demo"))

            keys.press("1")
            # The medium sits under the step that opened it.
            await _eventually(lambda: keys.showing("   ↳ shell"))
            assert keys.showing("/home/someone/proj")
            keys.press("b")
            # Back where it started: the cast list, not the cast.
            await _eventually(lambda: keys.showing("number to drill in"))
            keys.press("q")

            await peer
            writer.close()
        assert not keys.frames[-1].endswith("b back · q quit\n")

    @staticmethod
    async def test_a_waiting_cast_says_where_to_answer_it(socket_path: Path):
        keys = _Keys()
        async with _served(socket_path):
            writer = await _say(
                socket_path,
                _hello(),
                _started(),
                DecideRequested(
                    cast_id="c1", rite_id="r1", request_id="q1", prompt="allow Bash?"
                ),
            )
            peer = asyncio.create_task(window(screen=keys))
            await _eventually(lambda: keys.painted("waiting"))
            await _eventually(lambda: keys.painted("allow Bash?"))
            keys.press("1")
            await _eventually(lambda: keys.painted("answering here takes it over"))
            keys.press("q")

            await peer
            writer.close()

    @staticmethod
    async def test_a_key_that_means_nothing_says_so(socket_path: Path):
        keys = _Keys()
        async with _served(socket_path):
            peer = asyncio.create_task(window(screen=keys))

            keys.press("zz")
            await _eventually(lambda: keys.painted("is not a cast"))
            keys.press("9")
            await _eventually(lambda: keys.painted("there is no cast 9"))
            keys.press("q")

            assert await peer == 0

    @staticmethod
    async def test_an_empty_daemon_says_it_is_empty(socket_path: Path):
        keys = _Keys()
        async with _served(socket_path):
            peer = asyncio.create_task(window(screen=keys))
            await _eventually(lambda: keys.painted("no casts"))

            keys.press("q")

            assert await peer == 0


@pytest.mark.asyncio
class TestPastCasts:
    @staticmethod
    async def test_an_ended_cast_is_recalled_seen_and_a_running_one_is_not(
        tmp_path: Path,
    ):
        journal = Journal(tmp_path / "runs")
        journal.record(_hello("c1"))
        journal.record(_started("c1"))
        journal.record(CastGoodbye(cast_id="c1", status="error", detail="exit 2"))
        journal.record(_hello("c2"))
        hub = Hub()

        cut = await recall_past(hub, journal)

        assert not cut
        assert list(hub.casts) == ["c1"]
        assert list(hub.casts["c1"].rites) == ["r1"]
        assert hub.casts["c1"].ended == CastGoodbye(
            cast_id="c1", status="error", detail="exit 2", seen=True
        )

    @staticmethod
    async def test_a_cast_is_recalled_without_its_rites_until_its_log_is_read(
        tmp_path: Path,
    ):
        journal = Journal(tmp_path / "runs")
        ended = _WHEN + timedelta(minutes=5)
        journal.record(_hello("c1"))
        journal.record(_started("c1"))
        journal.record(
            RiteFinished(cast_id="c1", rite_id="r1", status="ok", finished_at=ended)
        )
        journal.record(CastGoodbye(cast_id="c1", status="ok"))
        hub = Hub()

        cut = await recall_past(hub, journal)
        recalled = hub.casts["c1"]
        await read_log(hub, journal, "c1")

        assert not cut
        assert isinstance(recalled, UnreadCast)
        assert recalled.last_finished == ended
        assert not recalled.rites
        assert not isinstance(hub.casts["c1"], UnreadCast)
        assert list(hub.casts["c1"].rites) == ["r1"]
        assert hub.casts["c1"].ended == CastGoodbye(
            cast_id="c1", status="ok", seen=True
        )

    @staticmethod
    @pytest.mark.parametrize("left", ["no record", "a record with no end"])
    async def test_a_cast_the_journal_no_longer_ends_stays_as_it_was_recalled(
        tmp_path: Path, left: str
    ):
        journal = Journal(tmp_path / "runs")
        journal.record(_hello("c1"))
        journal.record(_started("c1"))
        journal.record(
            RiteFinished(cast_id="c1", rite_id="r1", status="ok", finished_at=_WHEN)
        )
        journal.record(CastGoodbye(cast_id="c1", status="ok"))
        hub = Hub()
        await recall_past(hub, journal)
        if left == "no record":
            shutil.rmtree(tmp_path / "runs" / "c1")
        else:
            journal.record(_hello("c1"))

        await read_log(hub, journal, "c1")

        assert isinstance(hub.casts["c1"], UnreadCast)

    @staticmethod
    async def test_a_log_cut_short_is_named_and_what_landed_is_recalled(tmp_path: Path):
        journal = Journal(tmp_path / "runs")
        journal.record(_hello("c1"))
        journal.record(_started("c1"))
        journal.record(CastGoodbye(cast_id="c1", status="ok"))
        with events_log(tmp_path / "runs", "c1").open("ab") as log:
            log.write(b'{"kind": "nonsense"}\n')
        hub = Hub()

        cut = await recall_past(hub, journal)

        assert cut == ["c1"]
        assert list(hub.casts["c1"].rites) == ["r1"]

    @staticmethod
    @pytest.mark.skipif(os.geteuid() == 0, reason="root ignores the log's mode")
    async def test_a_log_that_will_not_open_cuts_its_own_cast_alone(tmp_path: Path):
        journal = Journal(tmp_path / "runs")
        for cast_id in ("c1", "c2"):
            journal.record(_hello(cast_id))
            journal.record(_started(cast_id))
            journal.record(CastGoodbye(cast_id=cast_id, status="ok"))
        events_log(tmp_path / "runs", "c2").chmod(0)
        hub = Hub()

        cut = await recall_past(hub, journal)

        assert cut == ["c2"]
        assert list(hub.casts["c1"].rites) == ["r1"]
        assert not hub.casts["c2"].rites

    @staticmethod
    async def test_a_cast_the_window_already_holds_is_left_as_the_daemon_said_it(
        tmp_path: Path,
    ):
        journal = Journal(tmp_path / "runs")
        journal.record(_hello("c1"))
        journal.record(CastGoodbye(cast_id="c1", status="error"))
        hub = Hub()
        hub.apply(_hello("c1"))
        hub.apply(CastGoodbye(cast_id="c1", status="error"))

        await recall_past(hub, journal)

        assert not hub.casts["c1"].seen


@pytest.mark.asyncio
class TestProjects:
    @staticmethod
    async def test_the_view_opens_on_its_own_project_and_g_shows_every_one(
        socket_path: Path, tmp_path: Path
    ):
        elsewhere = str(tmp_path / "other" / ".git")
        keys = _Keys()
        async with _served(socket_path):
            here = await _say(socket_path, _hello("c1", "mine"))
            there = await _say(socket_path, _hello("c2", "theirs", project=elsewhere))
            peer = asyncio.create_task(window(screen=keys))
            await _eventually(lambda: keys.painted("mine"))
            assert not keys.painted("theirs")
            assert keys.showing(f"({tmp_path.name})")

            keys.press("g")
            await _eventually(lambda: keys.showing("theirs"))
            assert keys.showing("(all projects)")
            keys.press("p")
            await _eventually(lambda: not keys.showing("theirs"))
            keys.press("q")

            await peer
            here.close()
            there.close()

    # The number typed is a position in what is on screen, and the cast of
    # another project is not on it.
    @staticmethod
    async def test_numbers_count_only_the_casts_shown(
        socket_path: Path, tmp_path: Path
    ):
        elsewhere = str(tmp_path / "other" / ".git")
        keys = _Keys()
        async with _served(socket_path):
            there = await _say(socket_path, _hello("c2", "theirs", project=elsewhere))
            here = await _say(socket_path, _hello("c1", "mine"))
            peer = asyncio.create_task(window(screen=keys))
            await _eventually(lambda: keys.painted("mine"))

            keys.press("1")
            await _eventually(lambda: keys.showing("vekna — mine"))
            keys.press("q")

            await peer
            here.close()
            there.close()


@pytest.mark.asyncio
class TestPeers:
    @staticmethod
    async def test_a_failed_cast_is_marked_seen_and_no_other_cast_is(socket_path: Path):
        async with _served(socket_path):
            writer = await _say(
                socket_path, _hello(), CastGoodbye(cast_id="c1", status="error")
            )

            refused = await mark_seen(socket_path, CastSeen(cast_id="nobody"))
            marked: str | None = "never asked"
            for _ in range(_PATIENCE):
                if (
                    marked := await mark_seen(socket_path, CastSeen(cast_id="c1"))
                ) is None:
                    break
                await asyncio.sleep(_TICK)

            assert refused == "not marked nobody: no such failed cast"
            assert marked is None
            writer.close()

    @staticmethod
    async def test_two_windows_see_the_same_casts(socket_path: Path):
        first, second = _Keys(), _Keys()
        async with _served(socket_path):
            writer = await _say(socket_path, _hello(), _started())
            one = asyncio.create_task(window(screen=first))
            two = asyncio.create_task(window(screen=second))
            await _eventually(lambda: first.painted("fix_demo"))
            await _eventually(lambda: second.painted("fix_demo"))

            first.press("q")
            second.press("q")

            assert await one == 0
            assert await two == 0
            writer.close()

    @staticmethod
    async def test_a_window_is_told_when_the_daemon_ends(socket_path: Path):
        keys = _Keys()
        async with _served(socket_path) as host:
            peer = asyncio.create_task(window(screen=keys))
            await _eventually(lambda: keys.painted("no casts"))

        await _eventually(lambda: keys.painted("the daemon ended"))
        assert await peer == 0
        assert await host == 0

    # The Textual window ends the same way, rather than drawing a table nobody
    # will ever change again.
    @staticmethod
    async def test_the_drawn_window_ends_with_the_daemon(socket_path: Path):
        log = socket_path.parent / "debug.log"
        async with _served(socket_path, debug=log) as host:
            peer = asyncio.create_task(tui_window(headless=True))
            await _eventually(lambda: log.exists() and "attached" in log.read_text())

        assert await asyncio.wait_for(peer, timeout=10) == 0
        assert await host == 0

    # A line the window cannot read ends it, saying why, rather than leaving a
    # picture up that nothing will ever change.
    @staticmethod
    async def test_the_drawn_window_ends_on_a_frame_it_cannot_read(
        socket_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        # Reads the handshake and holds on until the window hangs up: closing
        # with it unread resets the connection before the frame is read.
        async def garbled(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
            with contextlib.suppress(OSError):
                await reader.readline()
                writer.write(b'{"kind": "nonsense"}\n')
                await writer.drain()
                await reader.read()
            writer.close()

        server = await asyncio.start_unix_server(
            versioned(garbled), path=str(socket_path)
        )

        assert await asyncio.wait_for(tui_window(headless=True), timeout=10) == 0
        assert "the view stopped: 1 validation error" in capsys.readouterr().err
        server.close()

    @staticmethod
    async def test_the_drawn_window_names_the_past_casts_cut_short(
        socket_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        runs = socket_path.parent / "runs"
        journal = Journal(runs)
        for cast_id in ("c0", "c1", "c2", "c3"):
            journal.record(_hello(cast_id))
            journal.record(CastGoodbye(cast_id=cast_id, status="error"))
            with events_log(runs, cast_id).open("ab") as events:
                events.write(b'{"kind": "nonsense"}\n')
        said = _notes(monkeypatch)
        async with _served(socket_path):
            peer = asyncio.create_task(tui_window(headless=True))
            await _eventually(
                lambda: (
                    "4 past cast(s) with a log cut short: c0, c1, c2 and 1 more"
                    " — `vekna log <id>` says where"
                )
                in said
            )

        assert await asyncio.wait_for(peer, timeout=10) == 0

    @staticmethod
    @pytest.mark.skipif(os.geteuid() == 0, reason="root ignores the journal's mode")
    async def test_the_drawn_window_says_a_journal_it_cannot_list(
        socket_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        runs = socket_path.parent / "runs"
        runs.mkdir()
        said = _notes(monkeypatch)
        async with _served(socket_path):
            runs.chmod(0o300)
            try:
                peer = asyncio.create_task(tui_window(headless=True))
                await _eventually(
                    lambda: any(
                        note.startswith("past casts not read from the journal: ")
                        for note in said
                    )
                )
            finally:
                runs.chmod(0o700)

        assert await asyncio.wait_for(peer, timeout=10) == 0

    @staticmethod
    async def test_the_drawn_window_opens_with_debug_asked_too_late(socket_path: Path):
        log = socket_path.parent / "debug.log"
        async with _served(socket_path, debug=log) as host:
            peer = asyncio.create_task(tui_window(debug=True, headless=True))
            await _eventually(lambda: log.exists() and "attached" in log.read_text())

        assert await asyncio.wait_for(peer, timeout=10) == 0
        assert await host == 0

    @staticmethod
    async def test_debug_asked_of_a_running_daemon_says_it_is_too_late(
        socket_path: Path,
    ):
        keys = _Keys()
        async with _served(socket_path):
            peer = asyncio.create_task(window(debug=True, screen=keys))
            await _eventually(lambda: keys.painted("--debug ignored"))

            keys.press("q")

            assert await peer == 0

    @staticmethod
    async def test_a_window_s_claim_release_and_cancel_reach_the_cast(
        socket_path: Path, caplog: pytest.LogCaptureFixture
    ):
        asked = DecideRequested(
            cast_id="c1", request_id="q1", prompt="push?", options=["yes", "no"]
        )
        claimed = DecideClaimed(cast_id="c1", request_id="q1", claim_id="k1")
        released = DecideReleased(cast_id="c1", request_id="q1")
        cancel = CastCancelRequested(cast_id="c1")
        async with _served(socket_path):
            cast_reader, cast_writer = await attach(socket_path)
            for message in (_hello(), asked):
                cast_writer.write(encode_frame(message))
            await cast_writer.drain()
            surface = await _say(socket_path, SurfaceHello(), claimed, released, cancel)

            heard: list[WireMessage] = []
            async with asyncio.timeout(10):
                async for message in read_frames(cast_reader):
                    heard.append(message)
                    if message == cancel:
                        break

            assert heard == [claimed, released, cancel]
            surface.close()
            cast_writer.close()
        assert "cast c1 has no pid to signal" in _said(caplog, logging.WARNING)

    @staticmethod
    async def test_a_cancel_of_no_running_cast_is_refused_and_signals_nothing(
        socket_path: Path, caplog: pytest.LogCaptureFixture
    ):
        async with _served(socket_path):
            reader, writer = await attach(socket_path)
            writer.write(encode_frame(SurfaceHello()))
            writer.write(encode_frame(CastCancelRequested(cast_id="c1")))
            await writer.drain()

            async with asyncio.timeout(5):
                refused = None
                async for frame in read_frames(reader):
                    if isinstance(frame, CastRefused):
                        refused = frame
                        break
            writer.close()

        assert refused == CastRefused(reason="not cancelled c1: no such running cast")
        assert "signal" not in caplog.text

    # The handshake this end wrote is the one frame kind that cannot come back,
    # and a peer that took it for a cast would paint one that is not there. The
    # daemon on the other end is a stub, because a real one never sends it.
    @staticmethod
    async def test_a_peer_ignores_its_own_handshake_coming_back(socket_path: Path):
        hello = _hello()

        # Closed when the peer hangs up: 3.12's `Server.wait_closed` comes back
        # only once every connection the server handed out is closed, and a stub
        # that leaves its own open never comes back from it at all.
        async def echoes(
            reader: asyncio.StreamReader, writer: asyncio.StreamWriter
        ) -> None:
            with contextlib.suppress(OSError):
                async for _ in read_frames(reader):
                    writer.write(encode_frame(SurfaceHello()))
                    writer.write(encode_frame(hello))
                    await writer.drain()
            writer.close()

        server = await asyncio.start_unix_server(
            versioned(echoes), path=str(socket_path)
        )
        peer_keys = _Keys()
        peer = asyncio.create_task(window(screen=peer_keys))
        await _eventually(lambda: peer_keys.painted("fix_demo"))

        peer_keys.press("q")

        assert await peer == 0
        assert peer_keys.painted("vekna — 1 running")
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
class TestServing:
    # Two windows summoning at once: the lock is taken before either binds, so
    # the loser refuses even where the winner is not listening yet. The lock is
    # the socket's, so keeping state elsewhere is no way past it.
    @staticmethod
    async def test_a_second_daemon_on_the_same_socket_refuses(
        socket_path: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ):
        async with _served(socket_path):
            monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "elsewhere"))
            assert await serve_daemon() == 1

            assert await alive(socket_path)
        assert f"another daemon holds {socket_path}.lock" in _said(
            caplog, logging.WARNING
        )

    # A sandbox that exports a socket of its own runs a daemon of its own,
    # sharing the state root with the one outside.
    @staticmethod
    async def test_a_daemon_on_another_socket_starts_beside_the_first(
        socket_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        sandboxed = tmp_path / "sandbox.sock"
        async with _served(socket_path):
            with monkeypatch.context() as sandbox:
                sandbox.setenv("VEKNA_SOCKET", str(sandboxed))
                async with _served(sandboxed) as host:
                    assert await alive(sandboxed)
                    assert await alive(socket_path)
                assert await host == 0

    @staticmethod
    async def test_stop_with_nothing_running_says_so(socket_path: Path):
        assert not await alive(socket_path)

        assert await stop_daemon() == "no daemon running"

    # A socket this account may not connect to has somebody behind it, and
    # saying nobody is there would send the operator off to start another.
    @staticmethod
    @pytest.mark.skipif(os.geteuid() == 0, reason="root ignores the socket's mode")
    async def test_stop_says_so_when_the_daemon_cannot_be_reached(socket_path: Path):
        server = await asyncio.start_unix_server(
            lambda _reader, writer: writer.close(), path=str(socket_path)
        )
        await asyncio.to_thread(socket_path.chmod, 0)
        try:
            with pytest.raises(click.ClickException) as raised:
                await stop_daemon()
        finally:
            server.close()
            await server.wait_closed()

        assert raised.value.message.startswith(
            f"could not reach the daemon on {socket_path}: PermissionError("
        )

    # The stub takes the stop and goes on listening, which is what a daemon
    # wedged on its way out looks like from here.
    @staticmethod
    async def test_stop_says_so_when_the_daemon_keeps_answering(
        socket_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("vekna.inits.daemon._POLLS", 3)
        heard: list[WireMessage] = []

        async def ignores(
            reader: asyncio.StreamReader, writer: asyncio.StreamWriter
        ) -> None:
            with contextlib.suppress(OSError):
                heard.extend([frame async for frame in read_frames(reader)])
            writer.close()

        server = await asyncio.start_unix_server(ignores, path=str(socket_path))
        try:
            with pytest.raises(click.ClickException) as raised:
                await stop_daemon()
        finally:
            server.close()
            await server.wait_closed()

        assert raised.value.message == (
            f"asked the daemon to stop, and {socket_path} is still answering"
        )
        assert heard == [StopRequested()]

    # In-process, as the forked child: run off the loop's thread, since the
    # command starts a loop of its own.
    @staticmethod
    async def test_serve_as_the_child_detaches_and_logs_where_debug_goes(
        socket_path: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ):
        caplog.set_level(logging.INFO)
        forks: list[None] = []
        sessions: list[None] = []

        def fork() -> int:
            forks.append(None)
            return 0

        monkeypatch.setattr(os, "fork", fork)
        monkeypatch.setattr(os, "setsid", lambda: sessions.append(None))
        served = asyncio.create_task(
            asyncio.to_thread(CliRunner().invoke, init_command(), ["serve", "--debug"])
        )
        await _eventually(socket_path.exists)

        assert await stop_daemon() == "stopped the daemon"
        result = await served

        log = tmp_path / "state" / "vekna" / "debug.log"
        assert result.exit_code == 0
        assert f"logging every event to {log}" in _said(caplog, logging.INFO)
        assert forks == [None]
        assert sessions == [None]


@pytest.mark.asyncio
class TestDebug:
    @staticmethod
    async def test_it_logs_every_event_including_the_dropped_ones(
        socket_path: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ):
        caplog.set_level(logging.INFO)
        log = tmp_path / "debug.log"
        async with _served(socket_path, debug=log):
            writer = await _say(
                socket_path,
                _hello(),
                _started(),
                CastGoodbye(cast_id="c1", status="ok"),
            )
            # Its own connection, because a rite for a cast this daemon never
            # met is only reachable as an opening frame — a connection that has
            # said which cast it is cannot then speak for another one.
            stray = await _say(socket_path, _started("gone"))
            await _eventually(
                lambda: log.is_file() and "no such cast" in log.read_text()
            )
            writer.close()
            stray.close()

        written = log.read_text()
        assert "c1 cast_hello applied" in written
        assert "gone rite_started dropped (no such cast)" in written
        assert f"logging every event to {log}" in _said(caplog, logging.INFO)

    @staticmethod
    async def test_without_the_flag_nothing_is_written(socket_path: Path, tmp_path):
        async with _served(socket_path):
            writer = await _say(socket_path, _hello())
            writer.close()

        assert not (tmp_path / "debug.log").exists()


def _user_config(*, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    (tmp_path / "config" / "vekna").mkdir(parents=True)
    (tmp_path / "config" / "vekna" / "config.toml").write_text(text, encoding="utf-8")


_KEEP_ONE = "[circle]\nkept_casts = 1\n"


@pytest.mark.asyncio
class TestPruning:
    @staticmethod
    async def test_the_journal_keeps_as_many_ended_casts_as_the_user_says(
        socket_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        _user_config(tmp_path=tmp_path, monkeypatch=monkeypatch, text=_KEEP_ONE)
        journal = Journal(tmp_path / "runs")
        for index in range(2):
            journal.record(
                _hello(f"c{index}", started_at=_WHEN + timedelta(minutes=index))
            )
            journal.record(CastGoodbye(cast_id=f"c{index}", status="ok"))

        async with _served(socket_path):
            assert await alive(socket_path)

        assert [run_cast_id(run) for run in journal.recent(limit=5)] == ["c1"]

    @staticmethod
    async def test_a_runs_root_that_will_not_clean_is_said_and_the_daemon_starts(
        socket_path: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ):
        _user_config(tmp_path=tmp_path, monkeypatch=monkeypatch, text=_KEEP_ONE)
        journal = Journal(tmp_path / "runs")
        for index in range(2):
            journal.record(
                _hello(f"c{index}", started_at=_WHEN + timedelta(minutes=index))
            )
            journal.record(CastGoodbye(cast_id=f"c{index}", status="ok"))

        def rmtree(*_args: object, ignore_errors: bool = False) -> None:
            if not ignore_errors:
                raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(shutil, "rmtree", rmtree)
        async with _served(socket_path):
            assert await alive(socket_path)

        said = _said(caplog, logging.WARNING)
        assert "could not prune 1 old cast(s): " in said
        assert f"{tmp_path / 'runs' / 'c0'}: [Errno 13] Permission denied" in said


@pytest.mark.asyncio
class TestLeftBehind:
    # This test's own process stands in for a cast a stopped daemon spawned.
    @staticmethod
    async def test_a_cast_still_running_from_a_stopped_daemon_is_said_held(
        socket_path: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ):
        caplog.set_level(logging.INFO)
        mark = tmp_path / "runs" / "c1" / "spawned.json"
        mark.parent.mkdir(parents=True)
        mark.write_text(
            f'{{"cast_id":"c1","pid":{os.getpid()},"project":"p","tree":null}}'
        )

        async with _served(socket_path):
            assert await alive(socket_path)

        said = _said(caplog, logging.INFO)
        assert "holding 1 cast(s) left running until they reattach" in said
        assert mark.exists()

    @staticmethod
    async def test_a_cast_left_running_with_no_process_is_ended(
        socket_path: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ):
        caplog.set_level(logging.INFO)
        journal = Journal(tmp_path / "runs")
        journal.record(_hello("c1"))

        async with _served(socket_path):
            assert await alive(socket_path)

        record = journal.read("c1")
        assert record is not None
        assert (record.status, record.detail) == (
            "disconnected",
            "no end recorded before the daemon stopped",
        )
        assert "ended 1 cast(s) a stopped daemon left with no end recorded" in _said(
            caplog, logging.INFO
        )
        listed = CliRunner().invoke(init_command(), ["log"]).output
        assert listed.split("  ")[:2] == ["c1", "⚠"]

    # A directory refuses to open for append whoever asks.
    @staticmethod
    async def test_a_cast_that_cannot_be_ended_is_said_and_the_daemon_starts(
        socket_path: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ):
        journal = Journal(tmp_path / "runs")
        journal.record(_hello("c1"))
        log = tmp_path / "runs" / "c1" / "events.jsonl"
        log.unlink()
        log.mkdir()

        async with _served(socket_path):
            assert await alive(socket_path)

        assert "could not end cast c1: [Errno 21] Is a directory" in _said(
            caplog, logging.WARNING
        )

    @staticmethod
    async def test_a_cast_whose_process_still_runs_stays_running(
        socket_path: Path, tmp_path: Path
    ):
        journal = Journal(tmp_path / "runs")
        journal.record(_hello("c1"))
        (tmp_path / "runs" / "c1" / "spawned.json").write_text(
            f'{{"cast_id":"c1","pid":{os.getpid()},"project":"p","tree":null}}'
        )

        async with _served(socket_path):
            assert await alive(socket_path)

        record = journal.read("c1")
        assert record is not None
        assert (record.status, record.detail) == ("running", None)


# Each command is run on a thread: it runs its own event loop, and the daemon
# it talks to is on this one.
async def _altar(*args: str) -> Result:
    return await asyncio.to_thread(CliRunner().invoke, init_command(), ["altar", *args])


@pytest.mark.asyncio
class TestAltar:
    @staticmethod
    async def test_init_makes_the_pool_and_list_says_how_it_stands(
        socket_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        repo = _one_commit_repo(tmp_path, monkeypatch)
        (repo / ".vekna.toml").write_text('[circle]\nprepare = "touch ../ran-$$"\n')

        async with _served(socket_path):
            made = await _altar("init")
            home = _home()
            (home / "2" / "new.txt").write_text("mine\n")
            listed = await _altar("list")

        assert made.exit_code == 0
        # The daemon logs to the same stderr, so only stdout is the command's.
        assert made.stdout == f"{home}/1: ready\n{home}/2: ready\n"
        assert len(list(home.glob("ran-*"))) == len(("1", "2"))
        assert listed.exit_code == 0
        assert listed.stdout == (
            f"{home}/1: ready\n{home}/2: blocked: uncommitted changes\n"
        )
        assert (home / "2" / "new.txt").exists()

    @staticmethod
    async def test_fix_saves_and_parks_a_blocked_tree_and_frees_its_cast(
        socket_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        repo = _one_commit_repo(tmp_path, monkeypatch)
        tree = await _leased(repo)
        (Path(tree) / "new.txt").write_text("mine\n")

        async with _served(socket_path):
            cast = await _say(
                socket_path,
                _hello(),
                CastGoodbye(cast_id="c1", status="error"),
                TreeBlocked(cast_id="c1", path=tree, reason="uncommitted changes"),
            )
            reader, watcher = await attach(socket_path)
            watcher.write(encode_frame(SurfaceHello()))
            fixed = await _altar("fix", "1", "--save")
            heard = await _until_freed(read_frames(reader))
            cast.close()
            watcher.close()

        assert fixed.exit_code == 0
        assert fixed.stdout.startswith(
            f"{tree}: ready — its uncommitted work is on vekna/rescue/vekna/wt-1-"
        )
        assert heard[-1] == TreeFreed(cast_id="c1", path=tree)
        assert not (Path(tree) / "new.txt").exists()

    @staticmethod
    async def test_reset_removes_a_tree_and_makes_it_again(
        socket_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        tree = await _leased(_one_commit_repo(tmp_path, monkeypatch))
        (Path(tree) / "new.txt").write_text("mine\n")

        async with _served(socket_path):
            reset = await _altar("reset", "1")

        assert reset.exit_code == 0
        assert reset.stdout == f"{tree}: removed\n{tree}: ready\n"
        assert not (Path(tree) / "new.txt").exists()
        assert _git(Path(tree), "branch", "--show-current") == "vekna/wt-1"

    @staticmethod
    async def test_a_tree_a_running_cast_stands_in_is_left_alone(
        socket_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        tree = await _leased(_one_commit_repo(tmp_path, monkeypatch))
        (Path(tree) / "new.txt").write_text("mine\n")
        hello = _hello().model_copy(update={"project_root": tree})

        async with _served(socket_path):
            reader, watcher = await attach(socket_path)
            watcher.write(encode_frame(SurfaceHello()))
            cast = await _say(socket_path, hello)
            async with asyncio.timeout(_PATIENCE * _TICK):
                async for message in read_frames(reader):
                    if message == hello:
                        break
            fixed = await _altar("fix")
            asked = await _altar("reset", "1")
            cast.close()
            watcher.close()

        assert fixed.exit_code == 0
        assert fixed.stdout == f"{tree}: held by a running cast, left alone\n"
        assert asked.exit_code == 1
        assert asked.stdout == f"{tree}: failed: a running cast holds it\n"
        assert (Path(tree) / "new.txt").exists()

    @staticmethod
    async def test_a_tree_the_pool_lacks_is_refused(
        socket_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        await _leased(_one_commit_repo(tmp_path, monkeypatch))

        async with _served(socket_path):
            fixed = await _altar("fix", "7")

        assert fixed.exit_code == 1
        assert "the pool has no worktree 7" in fixed.output

    @staticmethod
    async def test_a_directory_with_no_repository_is_refused(socket_path: Path):
        async with _served(socket_path):
            listed = await _altar("list")

        assert listed.exit_code == 1
        assert "git worktree in " in listed.output

    @staticmethod
    async def test_a_tree_that_will_not_come_clean_fails_the_command(
        socket_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        tree = await _leased(_one_commit_repo(tmp_path, monkeypatch))
        shutil.rmtree(tree)

        async with _served(socket_path):
            fixed = await _altar("fix")

        assert fixed.exit_code == 1
        assert fixed.stdout.startswith(f"{tree}: failed: git rev-parse in ")

    @staticmethod
    async def test_a_directory_that_is_not_there_is_refused(
        socket_path: Path, tmp_path: Path
    ):
        gone = tmp_path / "gone"

        async with _served(socket_path):
            reader, writer = await attach(socket_path)
            writer.write(encode_frame(AltarRequested(project_root=str(gone))))
            reply = [message async for message in read_frames(reader)]
            writer.close()

        assert reply == [CastRefused(reason=f"{gone} is not a directory")]


class TestAltarHelp:
    @staticmethod
    def test_bare_altar_names_its_subcommands():
        shown = CliRunner().invoke(init_command(), ["altar"])

        assert [
            line.split()[0]
            for line in shown.output.partition("Commands:\n")[2].splitlines()
        ] == ["fix", "init", "list", "reset"]


def _one_commit_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "vekna@example.com")
    _git(repo, "config", "user.name", "vekna")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "first")
    monkeypatch.chdir(repo)
    return repo


# Where the daemon under test keeps the one pool it has made.
def _home() -> Path:
    [home] = (default_state_root() / "worktrees").iterdir()
    return home


# The one tree of a pool the daemon under test keeps, as a cast's lease leaves
# it.
async def _leased(repo: Path) -> str:
    trees = GitTrees(root=default_state_root() / "worktrees")
    project = await project_of(repo)
    asked = Tending(
        asked=AltarRequested(project_root=str(repo), init=True),
        project=project,
        count=1,
        base=None,
        prepare=None,
    )
    await trees.tend(asked, set())
    tree = await trees.lease(project_root=str(repo), project=project, held=set())
    assert isinstance(tree, str)
    return tree


# What a window hears, up to the first `TreeFreed`.
async def _until_freed(frames: AsyncIterator[WireMessage]) -> list[WireMessage]:
    heard: list[WireMessage] = []
    async with asyncio.timeout(_PATIENCE * _TICK):
        async for message in frames:
            heard.append(message)
            if isinstance(message, TreeFreed):
                break
    return heard


# A daemon of the major version before this one: it says so and hangs up, and
# counts every connection that came for anything else.
@contextlib.asynccontextmanager
async def _older(socket_path: Path) -> AsyncGenerator[list[bytes]]:
    heard: list[bytes] = []

    async def older(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        heard.append(await reader.readline())
        writer.write(encode_frame(DaemonVersion(version="0.15.0")))
        with contextlib.suppress(OSError):
            await writer.drain()
        writer.close()

    server = await asyncio.start_unix_server(older, path=str(socket_path))
    try:
        yield heard
    finally:
        server.close()
        await server.wait_closed()


_ASKED_ITS_VERSION = b'{"kind":"version_requested"}\n'


# A daemon of this version that says `replies` to whatever opens a connection
# for anything but its version, then hangs up.
@contextlib.asynccontextmanager
async def _scripted(socket_path: Path, *replies: WireMessage) -> AsyncGenerator[None]:
    async def scripted(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        asked = await reader.readline()
        said = (
            [DaemonVersion(version=VERSION)] if asked == _ASKED_ITS_VERSION else replies
        )
        for reply in said:
            writer.write(encode_frame(reply))
        with contextlib.suppress(OSError):
            await writer.drain()
        writer.close()

    server = await asyncio.start_unix_server(scripted, path=str(socket_path))
    try:
        yield
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
class TestVersions:
    @staticmethod
    async def test_version_names_this_vekna_and_the_running_daemon(socket_path: Path):
        async with _served(socket_path):
            said = await asyncio.to_thread(
                CliRunner().invoke, init_command(), ["version"]
            )

        assert said.exit_code == 0
        assert said.output == f"vekna {VERSION}\ndaemon {VERSION} on {socket_path}\n"

    @staticmethod
    async def test_version_with_no_daemon_says_so_and_starts_none(socket_path: Path):
        said = await asyncio.to_thread(CliRunner().invoke, init_command(), ["version"])

        assert said.exit_code == 0
        assert said.output == f"vekna {VERSION}\ndaemon: not running\n"
        assert not await alive(socket_path)

    @staticmethod
    async def test_version_is_not_refused_by_a_daemon_it_cannot_talk_to(
        socket_path: Path,
    ):
        async with _older(socket_path):
            said = await asyncio.to_thread(
                CliRunner().invoke, init_command(), ["version"]
            )

        assert said.exit_code == 0
        assert said.output == (
            f"vekna {VERSION}\n"
            f"daemon 0.15.0 on {socket_path} — incompatible with this vekna\n"
        )

    @staticmethod
    async def test_a_window_is_refused_by_a_daemon_of_another_major_version(
        socket_path: Path,
    ):
        async with _older(socket_path) as heard:
            with pytest.raises(click.ClickException) as raised:
                await window(screen=_Keys())

        assert raised.value.message.startswith(
            f"the daemon on {socket_path} is vekna 0.15.0, and this is vekna {VERSION}"
        )
        assert f"VEKNA_SOCKET={socket_path.parent}/vekna-" in raised.value.message
        assert heard == [_ASKED_ITS_VERSION]

    @staticmethod
    async def test_a_cast_is_refused_before_it_runs_a_step(
        socket_path: Path, queue_rituals: Path, capsys: pytest.CaptureFixture[str]
    ):
        (queue_rituals / "release").touch()
        async with _older(socket_path) as heard:
            code = await _drive(["hold_one"])

        said = capsys.readouterr()
        assert code == _REFUSED
        assert said.err.startswith(f"the daemon on {socket_path} is vekna 0.15.0")
        assert not said.out
        assert heard == [_ASKED_ITS_VERSION]


# The whole path a person takes: a real `vekna`, a daemon in a process of its
# own, `q`, and `vekna stop`.
class TestTheBareCommand:
    @staticmethod
    def test_it_starts_a_daemon_that_outlives_q_and_stop_ends_it(
        socket_path: Path, tmp_path: Path
    ):
        try:
            started = CliRunner().invoke(init_command(), [], input="q\n")
            still_up = asyncio.run(alive(socket_path))
        finally:
            stopped = CliRunner().invoke(init_command(), ["stop"])

        assert started.exit_code == 0
        assert "started the daemon" in started.output
        assert "no casts" in started.output
        assert still_up
        assert stopped.exit_code == 0
        assert stopped.output.strip() == "stopped the daemon"
        assert not asyncio.run(alive(socket_path))
        assert re.search(
            r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d INFO listening on ",
            (tmp_path / "state/vekna/daemon.log").read_text(),
            re.MULTILINE,
        )

    @staticmethod
    def test_altar_starts_a_daemon_says_so_and_says_an_empty_pool_is_empty(
        socket_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        _one_commit_repo(tmp_path, monkeypatch)
        try:
            listed = CliRunner().invoke(init_command(), ["altar", "list"])
            started = asyncio.run(alive(socket_path))
        finally:
            CliRunner().invoke(init_command(), ["stop"])

        assert listed.exit_code == 0
        assert listed.stdout == (
            "no pooled worktrees for this project: run `vekna altar init`\n"
        )
        assert listed.stderr == "started the daemon — it runs until `vekna stop`\n"
        assert started

    @staticmethod
    def test_a_daemon_that_cannot_bind_is_said_with_its_log(
        socket_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("vekna.inits.daemon._POLLS", 10)
        socket_path.write_text("somebody's file", encoding="utf-8")

        result = CliRunner().invoke(init_command(), [], input="q\n")

        log = tmp_path / "state/vekna/daemon.log"
        assert result.exit_code == 1
        assert f"the daemon is not listening on {socket_path}" in result.output
        assert f"{log} says why" in result.output
        assert socket_path.read_text(encoding="utf-8") == "somebody's file"

    @staticmethod
    def test_a_launch_that_fails_says_so_with_its_log(
        socket_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("vekna.inits.daemon.CLI_MODULE", "vekna.no_such_module")

        result = CliRunner().invoke(init_command(), [], input="q\n")

        log = tmp_path / "state/vekna/daemon.log"
        assert result.exit_code == 1
        assert f"the daemon would not start (1) — {log} says why" in result.output
        assert "No module named vekna.no_such_module" in log.read_text(encoding="utf-8")
        assert not socket_path.exists()

    @staticmethod
    def test_serve_as_the_parent_returns_at_once(
        socket_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        forks: list[None] = []
        sessions: list[None] = []

        def fork() -> int:
            forks.append(None)
            return 4242

        monkeypatch.setattr(os, "fork", fork)
        monkeypatch.setattr(os, "setsid", lambda: sessions.append(None))

        result = CliRunner().invoke(init_command(), ["serve"])

        assert result.exit_code == 0
        assert not result.output
        assert forks == [None]
        assert not sessions
        assert not socket_path.exists()


class TestTheLogCommand:
    @staticmethod
    def test_it_lists_what_the_daemon_wrote_down(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("VEKNA_RUNS", str(tmp_path / "runs"))
        monkeypatch.setenv("VEKNA_SOCKET", str(tmp_path / "vekna.sock"))
        journal = tmp_path / "runs" / "c1"
        journal.mkdir(parents=True)
        (journal / "run.json").write_text(
            f'{{"hello": {_hello().model_dump_json()}, "status": "ok"}}'
        )

        result = CliRunner().invoke(init_command(), ["log"])

        assert result.exit_code == 0
        assert "fix_demo" in result.output
        assert "c1" in result.output

    @staticmethod
    def test_a_cast_id_shows_its_rites_and_what_the_failed_one_wrote(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("VEKNA_RUNS", str(tmp_path / "runs"))
        journal = Journal(tmp_path / "runs")
        journal.record(_hello("c1abcdef99"))
        for rite_id, name, status, error in (
            ("r1", "measure", "ok", None),
            ("r2", "repair", "error", "exit 2"),
        ):
            journal.record(
                RiteStarted(
                    cast_id="c1abcdef99",
                    rite_id=rite_id,
                    parent_id=None,
                    name=name,
                    category="step",
                    started_at=_WHEN,
                )
            )
            journal.record(
                RiteDelta(cast_id="c1abcdef99", rite_id=rite_id, delta=f"{name} said")
            )
            journal.record(
                RiteFinished(
                    cast_id="c1abcdef99",
                    rite_id=rite_id,
                    status=status,
                    error=error,
                    finished_at=_WHEN,
                )
            )
        journal.record(
            CastGoodbye(cast_id="c1abcdef99", status="error", detail="repair: exit 2")
        )

        result = CliRunner().invoke(init_command(), ["log", "c1abcdef"])

        assert result.exit_code == 0
        assert result.output.splitlines()[2:] == [
            " ✓ measure",
            " ✗ repair  — exit 2",
            "",
            " repair: exit 2",
            "",
            "── repair (error) ──",
            "repair said",
            "",
        ]

    @staticmethod
    def test_a_log_cut_mid_frame_shows_what_landed_and_says_so(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("VEKNA_RUNS", str(tmp_path / "runs"))
        journal = Journal(tmp_path / "runs")
        journal.record(_hello("c1"))
        with (tmp_path / "runs" / "c1" / "events.jsonl").open("a") as events:
            events.write('{"kind": "rite_st')

        result = CliRunner().invoke(init_command(), ["log", "c1"])

        assert result.exit_code == 0
        assert "fix_demo" in result.output
        assert "the log is unreadable past here — line 2" in result.output

    @staticmethod
    def test_a_cast_whose_log_has_a_gap_says_so(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("VEKNA_RUNS", str(tmp_path / "runs"))
        journal = Journal(tmp_path / "runs")
        journal.record(_hello("c1"))
        log = tmp_path / "runs" / "c1" / "events.jsonl"
        landed = log.read_bytes()
        log.unlink()
        log.mkdir()
        with pytest.raises(IsADirectoryError):
            journal.record(RiteDelta(cast_id="c1", rite_id="r1", delta="lost"))
        log.rmdir()
        log.write_bytes(landed)

        result = CliRunner().invoke(init_command(), ["log", "c1"])

        assert result.exit_code == 0
        assert "fix_demo" in result.output
        assert result.output.endswith(
            "the daemon could not write part of this log — the cast ran on\n"
        )

    # A journal with no goodbye is a cast that crashed, or one still going. It
    # counts to the last time the journal dated, so a read an hour later says the
    # same thing as one a second later.
    @staticmethod
    def test_a_cast_with_no_goodbye_says_no_end_was_recorded_and_stops_counting(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("VEKNA_RUNS", str(tmp_path / "runs"))
        journal = Journal(tmp_path / "runs")
        journal.record(_hello("c1"))
        journal.record(
            RiteStarted(
                cast_id="c1",
                rite_id="r1",
                parent_id=None,
                name="measure",
                category="step",
                started_at=_WHEN + timedelta(seconds=90),
            )
        )

        result = CliRunner().invoke(init_command(), ["log", "c1"])

        assert result.exit_code == 0
        assert result.output.splitlines()[0].split("  ")[2:5] == [
            "no end recorded",
            "1m30s",
            "c1",
        ]
        assert " ▶ measure" in result.output

    @staticmethod
    def test_a_cast_with_no_events_says_so(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("VEKNA_RUNS", str(tmp_path / "runs"))
        (tmp_path / "runs" / "c1").mkdir(parents=True)

        result = CliRunner().invoke(init_command(), ["log", "c1"])

        assert result.exit_code == 1
        assert "cast 'c1' has no readable events" in result.output

    @staticmethod
    def test_an_id_naming_no_cast_is_refused(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("VEKNA_RUNS", str(tmp_path / "runs"))

        result = CliRunner().invoke(init_command(), ["log", "zz"])

        assert result.exit_code == 1
        assert "cast 'zz' is not in the journal" in result.output

    @staticmethod
    def test_nothing_recorded_says_nothing_recorded(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("VEKNA_RUNS", str(tmp_path / "runs"))

        result = CliRunner().invoke(init_command(), ["log"])

        assert result.exit_code == 0
        assert result.output.strip() == "no casts recorded"


_ASKER = textwrap.dedent("""
    from pydantic import BaseModel

    from vekna.folio.flow import decide
    from vekna.lexicon import Done, NoComponents, ritual, step


    class Ask(BaseModel):
        pass


    @step
    async def ask(_: Ask) -> Done[None]:
        await decide("merge #74 now?")
        return Done(None)


    @ritual("asker")
    async def asker(_: NoComponents) -> Ask:
        return Ask()
    """)
# A spawned cast is a fresh interpreter importing pydantic and the lexicon.
_SPAWN_PATIENCE = 3000
_FLUSHED = "<flushed>"


async def _spawned(ready: Callable[[], bool]) -> None:
    for _ in range(_SPAWN_PATIENCE):
        if ready():
            return
        await asyncio.sleep(_TICK)
    msg = f"gave up after {_SPAWN_PATIENCE * _TICK:.0f}s waiting for a spawned cast"
    raise AssertionError(msg)


@pytest.fixture(name="rituals")
def _rituals(socket_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    project = socket_path.parent
    monkeypatch.setenv("XDG_CONFIG_HOME", str(project / "config"))
    (project / "rituals.py").write_text(_ASKER)
    return project


@pytest.mark.asyncio
class TestSpawning:
    @staticmethod
    async def test_c_starts_a_ritual_and_a_answers_it_from_the_view(
        socket_path: Path, rituals: Path
    ):
        keys = _Keys()
        async with _served(socket_path):
            peer = asyncio.create_task(window(screen=keys))
            keys.press("c asker")
            await _spawned(lambda: keys.painted("merge #74 now?"))
            keys.press("1")
            await _eventually(lambda: keys.painted("a yes|no"))
            keys.press("a yes")
            keys.press("b")
            await _spawned(lambda: keys.showing("1 done"))
            keys.press("q")
            await peer

        [run] = Journal(rituals / "runs").recent(limit=5)
        assert not isinstance(run, DamagedRun)
        assert run.status == "ok"
        assert run.hello.ritual == "asker"
        assert run.hello.resumed_from is None
        assert run.hello.wired

    @staticmethod
    async def test_a_ritual_that_is_not_there_fails_saying_so(
        socket_path: Path, rituals: Path
    ):
        del rituals
        keys = _Keys()
        async with _served(socket_path):
            peer = asyncio.create_task(window(screen=keys))
            keys.press("c nothing")
            await _spawned(lambda: keys.painted("1 failed"))
            keys.press("1")
            await _eventually(lambda: keys.painted("no ritual named 'nothing'"))
            keys.press("q")
            await peer

    @staticmethod
    async def test_past_the_project_s_processes_a_cast_waits_queued(
        socket_path: Path, rituals: Path
    ):
        (rituals / ".vekna.toml").write_text("[circle]\nprocesses = 1\n")
        keys = _Keys()
        async with _served(socket_path):
            peer = asyncio.create_task(window(screen=keys))
            keys.press("c asker")
            await _spawned(lambda: keys.painted("merge #74 now?"))
            keys.press("c asker")
            await _eventually(lambda: keys.painted("1 waiting · 1 queued"))
            keys.press("1")
            await _eventually(lambda: keys.painted("a yes|no"))
            keys.press("a no")
            keys.press("b")
            # The first one done frees its slot, and the second asks in turn.
            await _spawned(lambda: keys.painted("1 waiting · 1 done"))
            keys.press("q")
            await peer

    @staticmethod
    async def test_a_request_that_cannot_be_queued_is_refused_and_logged(
        socket_path: Path,
        rituals: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ):
        del rituals

        async def undecodable(_: Path) -> str:
            return await asyncio.to_thread(b"\xff".decode)

        monkeypatch.setattr("vekna.inits.daemon.project_of", undecodable)
        keys = _Keys()
        async with _served(socket_path):
            peer = asyncio.create_task(window(screen=keys))
            keys.press("c asker")
            await _eventually(lambda: keys.painted("could not queue asker"))
            keys.press("q")
            await peer

        assert "could not queue asker" in _said(caplog, logging.WARNING)

    @staticmethod
    async def test_a_tree_that_is_not_there_is_refused(
        socket_path: Path, tmp_path: Path
    ):
        nowhere = tmp_path / "nowhere"
        async with _served(socket_path):
            reader, writer = await attach(socket_path)
            writer.write(encode_frame(SurfaceHello()))
            writer.write(
                encode_frame(
                    CastRequested(
                        project_root=str(nowhere), ritual="asker", components={}
                    )
                )
            )
            await writer.drain()

            # What else a surface is told on the way is not this test's.
            async with asyncio.timeout(5):
                refused = None
                async for frame in read_frames(reader):
                    if isinstance(frame, CastRefused):
                        refused = frame
                        break
            writer.close()

        assert refused == CastRefused(reason=f"{nowhere} is not a directory")


@pytest.mark.asyncio
class TestCodingSlots:
    @staticmethod
    async def test_a_slot_past_the_limit_waits_for_the_one_released(
        socket_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        _user_config(
            tmp_path=tmp_path, monkeypatch=monkeypatch, text="[circle]\ncoding = 1\n"
        )
        async with _served(socket_path):
            reader, writer = await attach(socket_path)
            frames = aiter(read_frames(reader))
            for message in (
                _hello(),
                CodingSlotRequested(cast_id="c1", request_id="s1"),
                CodingSlotRequested(cast_id="c1", request_id="s2"),
            ):
                writer.write(encode_frame(message))
            await writer.drain()

            async with asyncio.timeout(5):
                first = await anext(frames)
                writer.write(
                    encode_frame(CodingSlotReleased(cast_id="c1", request_id="s1"))
                )
                await writer.drain()
                second = await anext(frames)
            writer.close()

        assert first == CodingSlotGranted(cast_id="c1", request_id="s1")
        assert second == CodingSlotGranted(cast_id="c1", request_id="s2")


_TREE_RITUALS = textwrap.dedent("""
    from pathlib import Path

    from pydantic import BaseModel

    from vekna.lexicon import Done, NoComponents, ritual, step


    class Touch(BaseModel):
        pass


    @step
    async def touch(_: Touch) -> Done[None]:
        (Path.cwd() / "left.txt").write_text("mine")
        return Done(None)


    @ritual("tidy", worktree=True)
    async def tidy(_: NoComponents) -> Done[None]:
        return Done(None)


    @ritual("messy", worktree=True)
    async def messy(_: NoComponents) -> Touch:
        return Touch()
    """)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=v", "-c", "user.email=v@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


# A pool tree holds only what git tracks, so the rituals are committed.
@pytest.fixture(name="repo")
def _repo(socket_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    project = socket_path.parent
    monkeypatch.setenv("XDG_CONFIG_HOME", str(project / "config"))
    (project / "rituals.py").write_text(_TREE_RITUALS)
    (project / ".gitignore").write_text("runs/\nstate/\nconfig/\nvekna.sock*\n")
    _git(project, "init", "-q", "-b", "main")
    _git(project, "add", ".")
    _git(project, "commit", "-q", "-m", "rituals")
    return project


def _pool_tree(repo: Path) -> Path:
    [tree] = (repo / "state" / "vekna" / "worktrees").glob("*/1")
    return tree


@pytest.mark.asyncio
class TestWorktrees:
    @staticmethod
    async def test_a_worktree_ritual_runs_in_a_pool_tree_parked_after(repo: Path):
        await _leased(repo)
        keys = _Keys()
        async with _served(repo / "vekna.sock"):
            peer = asyncio.create_task(window(screen=keys))
            keys.press("c tidy")
            await _spawned(lambda: keys.showing("1 done"))
            keys.press("q")
            await peer

        tree = _pool_tree(repo)
        [run] = Journal(repo / "runs").recent(limit=5)
        assert not isinstance(run, DamagedRun)
        assert run.status == "ok"
        assert Path(run.hello.project_root) == tree.resolve()
        assert _git(tree, "branch", "--show-current") == "vekna/wt-1"

    @staticmethod
    async def test_a_tree_left_dirty_is_blocked_and_said(
        repo: Path, caplog: pytest.LogCaptureFixture
    ):
        await _leased(repo)
        keys = _Keys()
        async with _served(repo / "vekna.sock"):
            peer = asyncio.create_task(window(screen=keys))
            keys.press("c messy")
            await _spawned(lambda: keys.showing("1 done"))
            keys.press("1")
            await _spawned(lambda: keys.painted("left blocked: uncommitted changes"))
            keys.press("q")
            await peer

        assert (_pool_tree(repo) / "left.txt").read_text() == "mine"
        assert "is blocked after cast" in _said(caplog, logging.WARNING)

    # The pool is the altar's to make: a cast that made its own would run
    # `prepare` inside a ritual.
    @staticmethod
    async def test_a_worktree_ritual_with_no_pool_fails_and_says_how(repo: Path):
        journal = Journal(repo / "runs")
        keys = _Keys()
        async with _served(repo / "vekna.sock"):
            peer = asyncio.create_task(window(screen=keys))
            keys.press("c tidy")
            await _spawned(lambda: _ended(journal) is not None)
            keys.press("q")
            await peer

        assert _ended(journal) == (
            "no worktree is set up for this project: run `vekna altar init`"
        )
        assert not list((repo / "state" / "vekna" / "worktrees").glob("*/1"))


# Why the one cast in the journal ended in error, once it has.
def _ended(journal: Journal) -> str | None:
    runs = journal.recent(limit=5)
    if not runs or isinstance(runs[0], DamagedRun) or runs[0].status != "error":
        return None
    return runs[0].detail


_QUEUE_RITUALS = textwrap.dedent("""
    import asyncio
    from pathlib import Path

    from pydantic import BaseModel

    from vekna.folio.flow import await_cast, enqueue
    from vekna.lexicon import Done, NoComponents, ritual, step


    class Count(BaseModel):
        n: int


    class Counted(BaseModel):
        n: int


    class Sweep(BaseModel):
        pass


    @ritual("count")
    async def count(components: Count) -> Done[Counted]:
        return Done(Counted(n=components.n))


    @step
    async def sweep(_: Sweep) -> Done[Counted]:
        return Done(await await_cast("count", Count(n=3), output=Counted))


    @ritual("sweep")
    async def sweeper(_: NoComponents) -> Sweep:
        return Sweep()


    class Fan(BaseModel):
        pass


    @step
    async def fan_out(_: Fan) -> Done[Fan]:
        await enqueue("count", Count(n=1))
        return Done(Fan())


    @ritual("fan")
    async def fan(_: NoComponents) -> Fan:
        return Fan()


    class Held(BaseModel):
        pass


    # Runs until the test lets it go by touching `release` where it runs.
    @step
    async def held(_: Held) -> Done[Held]:
        while not Path("release").exists():
            await asyncio.sleep(0.05)
        return Done(Held())


    @ritual("hold")
    async def hold(_: NoComponents) -> Held:
        return Held()


    class Holding(BaseModel):
        pass


    @step
    async def holding(_: Holding) -> Done[Holding]:
        await enqueue("hold", NoComponents())
        return Done(Holding())


    @ritual("hold_one")
    async def hold_one(_: NoComponents) -> Holding:
        return Holding()


    class Boom(BaseModel):
        pass


    @step
    async def blow_up(_: Boom) -> Done[Boom]:
        raise RuntimeError("boom")


    @ritual("boom")
    async def boom(_: NoComponents) -> Boom:
        return Boom()


    class HoldingTwo(BaseModel):
        pass


    @step
    async def holding_two(_: HoldingTwo) -> Done[HoldingTwo]:
        await enqueue("hold", NoComponents())
        await enqueue("hold", NoComponents())
        return Done(HoldingTwo())


    @ritual("hold_two")
    async def hold_two(_: NoComponents) -> HoldingTwo:
        return HoldingTwo()
    """)


def _finished(runs: Path, ritual: str) -> bool:
    return any(
        not isinstance(run, DamagedRun)
        and run.hello.ritual == ritual
        and run.status not in {"queued", "running"}
        for run in Journal(runs).recent(limit=10)
    )


def _runs(runs: Path) -> list[RunRecord]:
    return [
        run for run in Journal(runs).recent(limit=10) if not isinstance(run, DamagedRun)
    ]


def _run_of(runs: Path, ritual: str) -> RunRecord:
    [found] = [
        run
        for run in Journal(runs).recent(limit=10)
        if not isinstance(run, DamagedRun) and run.hello.ritual == ritual
    ]
    return found


async def _hand_cast(cwd: Path, *args: str) -> tuple[list[str], int | None]:
    cast = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        CLI_MODULE,
        "cast",
        *args,
        cwd=cwd,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    said, _ = await asyncio.wait_for(cast.communicate(), timeout=60)
    return said.decode().splitlines(), cast.returncode


@pytest.fixture(name="queue_rituals")
def _queue_rituals(socket_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    project = socket_path.parent
    monkeypatch.setenv("XDG_CONFIG_HOME", str(project / "config"))
    (project / "rituals.py").write_text(_QUEUE_RITUALS)
    return project


@pytest.mark.asyncio
class TestQueue:
    # Typed by hand, a cast that queues another stays for it: what the child
    # does prints under its name, and the cast ends once the child has.
    @staticmethod
    async def test_a_hand_cast_follows_what_it_queued_until_it_ends(
        socket_path: Path, queue_rituals: Path
    ):
        async with _served(socket_path):
            lines, code = await _hand_cast(queue_rituals, "fan")

        done = [line for line in lines if line.startswith("[count ")]
        assert code == 0
        assert done[-1].endswith("✓ done")
        assert lines.index("result: {}") < lines.index(done[-1])

    @staticmethod
    async def test_no_follow_ends_with_its_own_steps(
        socket_path: Path, queue_rituals: Path
    ):
        async with _served(socket_path):
            lines, code = await _hand_cast(queue_rituals, "--no-follow", "fan")
            await _spawned(lambda: _finished(queue_rituals / "runs", "count"))

        assert code == 0
        assert not [line for line in lines if line.startswith("[count ")]

    # One slot: the sweep gives it up to the child it awaits, or neither runs.
    @staticmethod
    async def test_an_awaited_child_runs_in_the_slot_its_parent_gave_up(
        socket_path: Path, queue_rituals: Path
    ):
        (queue_rituals / ".vekna.toml").write_text("[circle]\nprocesses = 1\n")
        runs = queue_rituals / "runs"
        keys = _Keys()
        async with _served(socket_path):
            peer = asyncio.create_task(window(screen=keys))
            keys.press("c sweep")
            await _spawned(lambda: _finished(runs, "sweep"))
            keys.press("q")
            await peer

        sweep, count = _run_of(runs, "sweep"), _run_of(runs, "count")
        assert (sweep.status, sweep.result) == ("ok", {"n": 3})
        assert (count.status, count.result) == ("ok", {"n": 3})
        assert count.hello.enqueued_by == sweep.hello.cast_id
        assert count.hello.components == {"n": 3}

    # What a stopped daemon left queued, the next one runs.
    @staticmethod
    async def test_a_cast_left_queued_is_run_by_the_next_daemon(
        socket_path: Path, queue_rituals: Path
    ):
        runs = queue_rituals / "runs"
        journal = Journal(runs)
        journal.record(
            CastHello(
                cast_id="left",
                project_root=str(queue_rituals),
                project=str(queue_rituals),
                ritual="count",
                components={"n": 5},
                started_at=_WHEN,
                wired=True,
            )
        )
        journal.record(CastQueued(cast_id="left"))

        async with _served(socket_path):
            await _spawned(lambda: _finished(runs, "count"))

        left = _run_of(runs, "count")
        assert (left.status, left.result) == ("ok", {"n": 5})

    # Queued when the daemon stopped, spawned before it did: the process is the
    # one to finish it, so the next daemon does not start it twice. The fresh
    # one queued after it is what says the queue has been run.
    @staticmethod
    async def test_a_cast_left_queued_but_already_spawned_is_not_run_again(
        socket_path: Path, queue_rituals: Path
    ):
        runs = queue_rituals / "runs"
        journal = Journal(runs)
        for index, (cast_id, ritual) in enumerate(
            (("held", "nap"), ("fresh", "count"))
        ):
            journal.record(
                CastHello(
                    cast_id=cast_id,
                    project_root=str(queue_rituals),
                    project=str(queue_rituals),
                    ritual=ritual,
                    components={"n": 5},
                    started_at=_WHEN + timedelta(minutes=index),
                    wired=True,
                )
            )
            journal.record(CastQueued(cast_id=cast_id))
        mark = runs / "held" / "spawned.json"
        spawned = (
            f'{{"cast_id":"held","pid":{os.getpid()},'
            f'"project":"{queue_rituals}","tree":null}}'
        )
        mark.write_text(spawned)

        async with _served(socket_path):
            await _spawned(lambda: _finished(runs, "count"))

        assert _run_of(runs, "nap").status == "queued"
        assert mark.read_text() == spawned

    @staticmethod
    async def test_an_enqueue_naming_no_tree_is_refused(socket_path: Path):
        child = _hello("c2")
        async with _served(socket_path):
            reader, writer = await attach(socket_path)
            frames = aiter(read_frames(reader))
            for message in (
                _hello(),
                EnqueueRequested(cast_id="c1", request_id="q1", hello=child),
            ):
                writer.write(encode_frame(message))
            await writer.drain()
            async with asyncio.timeout(5):
                answer = await anext(frames)
            writer.close()

        assert answer == EnqueueRefused(
            cast_id="c1",
            request_id="q1",
            reason="/home/someone/proj is not a directory",
        )

    # Whatever the enqueue raises, the asking cast is answered rather than left
    # waiting for a reply that never comes.
    @staticmethod
    async def test_an_enqueue_that_raises_is_refused_and_logged(
        socket_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ):
        child = _hello("c2")
        denied = PermissionError(13, "Permission denied", child.project_root)
        is_dir = Path.is_dir

        def unreadable(path: Path) -> bool:
            if str(path) == child.project_root:
                raise denied
            return is_dir(path)

        monkeypatch.setattr(Path, "is_dir", unreadable)
        async with _served(socket_path):
            reader, writer = await attach(socket_path)
            frames = aiter(read_frames(reader))
            for message in (
                _hello(),
                EnqueueRequested(cast_id="c1", request_id="q1", hello=child),
            ):
                writer.write(encode_frame(message))
            await writer.drain()
            async with asyncio.timeout(5):
                answer = await anext(frames)
            writer.close()

        reason = f"could not queue {child.ritual}: {denied}"
        assert answer == EnqueueRefused(cast_id="c1", request_id="q1", reason=reason)
        assert reason in _said(caplog, logging.WARNING)

    @staticmethod
    async def test_a_withdrawn_await_shows_the_cast_running_again(socket_path: Path):
        keys = _Keys()
        async with _served(socket_path):
            peer = asyncio.create_task(window(screen=keys))
            writer = await _say(
                socket_path,
                _hello(),
                AwaitRequested(cast_id="c1", request_id="w1", child="c1"),
            )
            await _eventually(lambda: keys.painted("on c1"))

            writer.write(encode_frame(AwaitWithdrawn(cast_id="c1", request_id="w1")))
            await writer.drain()

            await _eventually(lambda: keys.showing("1 running"))
            writer.close()
            keys.press("q")
            await peer


# A pipe holds a line until flushed, so the order of the two is what shows.
class _Flushes(io.StringIO):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[str] = []

    @override
    def write(self, text: str, /) -> int:
        self.calls.append(text)
        return super().write(text)

    @override
    def flush(self) -> None:
        self.calls.append(_FLUSHED)


# A daemon that looks for a due vigil often enough for a test to wait on, in a
# project its user config lists.
@pytest.fixture(name="vigil_config")
def _vigil_config(queue_rituals: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr("vekna.inits.daemon._VIGIL_SECONDS", _TICK)
    (queue_rituals / "config" / "vekna").mkdir(parents=True)
    config = queue_rituals / "config" / "vekna" / "config.toml"
    config.write_text(f'[projects.here]\npath = "{queue_rituals}"\n', encoding="utf-8")
    return config


def _append(config: Path, table: str) -> None:
    listed = config.read_text(encoding="utf-8")
    config.write_text(listed + table, encoding="utf-8")


def _keep_tally(config: Path) -> None:
    _append(config, '[vigil.tally]\nevery = 3600\nritual = "count"\nargs = { n = 7 }\n')


@pytest.mark.asyncio
class TestVigils:
    # Looked at many times while the daemon is up, and cast once: the interval
    # has not passed again.
    @staticmethod
    async def test_a_due_vigil_is_cast_once_with_its_args_and_named_on_the_cast(
        socket_path: Path, vigil_config: Path, caplog: pytest.LogCaptureFixture
    ):
        caplog.set_level(logging.INFO)
        project = socket_path.parent
        _keep_tally(vigil_config)
        async with _served(socket_path):
            await _spawned(lambda: _finished(project / "runs", "count"))
            await asyncio.sleep(_TICK * 10)

        count = _run_of(project / "runs", "count")
        assert (count.status, count.result) == ("ok", {"n": 7})
        assert (count.hello.vigil, count.hello.wired) == ("tally", True)
        assert count.hello.project_root == str(project)
        assert (
            f"vigil tally cast count {count.hello.cast_id} in {project}" in _said(
                caplog, logging.INFO
            ).splitlines()
        )

    @staticmethod
    async def test_a_paused_daemon_casts_no_vigil_until_it_is_let_to(
        socket_path: Path, vigil_config: Path
    ):
        runs = socket_path.parent / "runs"
        async with _served(socket_path):
            paused = await set_vigils_paused(socket_path, paused=True)
            _keep_tally(vigil_config)
            await asyncio.sleep(_TICK * 20)
            held = _runs(runs)
            resumed = await set_vigils_paused(socket_path, paused=False)
            await _spawned(lambda: _finished(runs, "count"))

        assert (paused, resumed) == (True, False)
        assert held == []
        assert _run_of(runs, "count").hello.vigil == "tally"

    @staticmethod
    async def test_asking_whether_the_vigils_are_paused_leaves_the_pause_as_it_is(
        socket_path: Path,
    ):
        async with _served(socket_path):
            before = await vigils_paused(socket_path)
            await set_vigils_paused(socket_path, paused=True)
            asked = await vigils_paused(socket_path)
            again = await vigils_paused(socket_path)

        assert (before, asked, again) == (False, True, True)

    # A look says what is wrong with a vigil's table, so silence is no look.
    @staticmethod
    async def test_a_paused_daemon_does_not_read_the_vigils(
        socket_path: Path, vigil_config: Path, caplog: pytest.LogCaptureFixture
    ):
        async with _served(socket_path):
            await set_vigils_paused(socket_path, paused=True)
            await asyncio.sleep(_TICK * 10)
            _append(vigil_config, '[vigil.broken]\nritual = "count"\n')
            await asyncio.sleep(_TICK * 20)
            held = _said(caplog, logging.WARNING)
            await set_vigils_paused(socket_path, paused=False)
            await _eventually(lambda: "broken" in _said(caplog, logging.WARNING))

        assert "broken" not in held

    # A journal that cannot be listed is the look failing. The vigil is written
    # into the config of a daemon already up, and is cast once the disk reads.
    @staticmethod
    async def test_a_look_that_fails_is_said_and_the_next_one_is_tried(
        socket_path: Path, vigil_config: Path, caplog: pytest.LogCaptureFixture
    ):
        runs = socket_path.parent / "runs"
        runs.mkdir()
        async with _served(socket_path):
            runs.chmod(0o300)
            try:
                _keep_tally(vigil_config)
                await _eventually(
                    lambda: "could not look at the vigils" in _said(
                        caplog, logging.ERROR
                    )
                )
            finally:
                runs.chmod(0o700)
            await _spawned(lambda: _finished(runs, "count"))

        assert _run_of(runs, "count").hello.vigil == "tally"

    # A look that raises something other than a disk error ends the keeper. The
    # daemon says so and still stops clean.
    @staticmethod
    async def test_a_keeper_that_dies_is_said_and_the_daemon_still_stops_clean(
        socket_path: Path,
        vigil_config: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ):
        looks: list[None] = []

        async def look_once(*, vigils: Vigils, book: VigilBook, journal: Journal):
            if looks:
                msg = "no more looks"
                raise ValueError(msg)
            looks.append(None)
            await _look(vigils=vigils, book=book, journal=journal)

        monkeypatch.setattr("vekna.inits.daemon._look", look_once)
        runs = socket_path.parent / "runs"
        _keep_tally(vigil_config)
        async with _served(socket_path) as host:
            await _spawned(lambda: _finished(runs, "count"))
            await _eventually(
                lambda: "the vigils are no longer kept: ValueError('no more looks')"
                in _said(caplog, logging.ERROR).splitlines()
            )

        assert _run_of(runs, "count").hello.vigil == "tally"
        assert host.result() == 0


@pytest.mark.asyncio
class TestRoom:
    @staticmethod
    async def test_a_cast_typed_on_a_full_machine_is_refused_before_it_runs_a_step(
        socket_path: Path, queue_rituals: Path, capsys: pytest.CaptureFixture[str]
    ):
        (queue_rituals / "config" / "vekna").mkdir(parents=True)
        (queue_rituals / "config" / "vekna" / "config.toml").write_text(
            "[circle]\ntotal_processes = 1\n"
        )
        async with _served(socket_path):
            holder = await _say(socket_path, _hello("holder", project="/elsewhere"))
            code = await _drive(["hold_one"])
            holder.close()

        said = capsys.readouterr()
        assert code == 1
        assert said.err == (
            "1 of 1 casts are running on this machine: queue it with"
            " `vekna cast --queue hold_one`, or wait for one to end\n"
        )
        assert [run.hello.cast_id for run in _runs(queue_rituals / "runs")] == [
            "holder"
        ]

    @staticmethod
    async def test_a_resumed_cast_refused_is_told_only_to_wait(
        socket_path: Path, queue_rituals: Path, capsys: pytest.CaptureFixture[str]
    ):
        Journal(queue_rituals / "runs").record(
            CastHello(
                cast_id="left",
                project_root=str(queue_rituals),
                project=str(queue_rituals),
                ritual="count",
                components={"n": 5},
                started_at=_WHEN,
            )
        )
        async with _scripted(socket_path, CastRefused(reason="full")):
            code = await _drive(["--resume", "left"])

        said = capsys.readouterr()
        assert code == 1
        assert said.err == (
            "note: cast 'left' recorded nothing to replay — every step runs live\n"
            "full: wait for one to end\n"
        )
        assert not said.out

    @staticmethod
    @pytest.mark.usefixtures("queue_rituals")
    @pytest.mark.parametrize(
        "argv",
        [
            pytest.param(["--unattended", "hold_one"], id="unattended"),
            pytest.param(["--prompt", "fix it"], id="prompt"),
        ],
    )
    async def test_a_cast_that_cannot_be_queued_as_typed_is_told_only_to_wait(
        argv: list[str], socket_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        async with _scripted(socket_path, CastRefused(reason="full")):
            code = await _drive(argv)

        said = capsys.readouterr()
        assert code == 1
        assert said.err == "full: wait for one to end\n"
        assert not said.out


# The hand cast in this process, so what it does once its own steps end is
# measured: a subprocess's lines are not.
@pytest.mark.asyncio
class TestFollowing:
    @staticmethod
    async def test_it_flushes_the_following_line_before_it_waits(
        socket_path: Path, queue_rituals: Path, monkeypatch: pytest.MonkeyPatch
    ):
        out = _Flushes()
        monkeypatch.setattr(sys, "stdout", out)
        (queue_rituals / "release").touch()
        async with _served(socket_path):
            await _drive(["hold_one"])

        assert out.calls[out.calls.index(_FOLLOWING) + 1] == _FLUSHED

    @staticmethod
    async def test_it_says_it_is_following_and_ends_with_the_child(
        socket_path: Path, queue_rituals: Path, capsys: pytest.CaptureFixture[str]
    ):
        (queue_rituals / "release").touch()
        async with _served(socket_path):
            code = await _drive(["hold_one"])

        assert code == 0
        assert _FOLLOWING in capsys.readouterr().out

    @staticmethod
    async def test_a_daemon_gone_once_the_cast_attached_is_not_followed(
        socket_path: Path,
        queue_rituals: Path,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ):
        connect = asyncio.open_unix_connection
        reached: list[str] = []

        async def gone_once_attached(
            path: str, *, limit: int
        ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
            reached.append(path)
            if len(reached) > _UNTIL_THE_CAST_ATTACHED:
                raise ConnectionRefusedError
            return await connect(path, limit=limit)

        async with _served(socket_path):
            with monkeypatch.context() as patched:
                patched.setattr(asyncio, "open_unix_connection", gone_once_attached)
                code = await _drive(["fan"])
            await _spawned(lambda: _finished(queue_rituals / "runs", "count"))

        assert code == 0
        assert _FOLLOWING not in capsys.readouterr().out
        assert reached == [str(socket_path)] * (_UNTIL_THE_CAST_ATTACHED + 1)

    @staticmethod
    async def test_ctrl_c_leaves_the_child_running_and_keeps_the_cast_s_code(
        socket_path: Path, queue_rituals: Path, capsys: pytest.CaptureFixture[str]
    ):
        said: list[str] = []
        async with _served(socket_path):
            cast = asyncio.create_task(_drive(["hold_one"]))
            await _spawned(lambda: _FOLLOWING in _drained(capsys, said))

            cast.cancel()
            code = await cast
            (queue_rituals / "release").touch()
            await _spawned(lambda: _finished(queue_rituals / "runs", "hold"))

        assert code == 0
        assert _LEFT in _drained(capsys, said)

    @staticmethod
    async def test_a_daemon_gone_before_the_child_ends_fails_the_cast(
        socket_path: Path, queue_rituals: Path, capsys: pytest.CaptureFixture[str]
    ):
        said: list[str] = []
        async with _served(socket_path, ends_casts=False):
            cast = asyncio.create_task(_drive(["hold_one"]))
            await _spawned(lambda: _FOLLOWING in _drained(capsys, said))

        code = await asyncio.wait_for(cast, timeout=10)
        [child] = Spawner(command=[], runs=queue_rituals / "runs").left_behind()
        (queue_rituals / "release").touch()
        # Reaped while this loop still runs, or its watcher reports to a closed one.
        await _spawned(lambda: not pid_alive(child.pid))

        assert code == 1
        assert DAEMON_WENT in capsys.readouterr().err

    @staticmethod
    async def test_a_cast_that_raises_still_lets_go_of_the_daemon(
        socket_path: Path, queue_rituals: Path
    ):
        del queue_rituals
        log = socket_path.parent / "debug.log"
        async with _served(socket_path, debug=log):
            with pytest.raises(RuntimeError, match="boom"):
                await _drive(["boom"])

            await _eventually(lambda: "detached" in log.read_text())


def _statuses(runs: Path, ritual: str) -> list[str]:
    return sorted(
        run.status
        for run in Journal(runs).recent(limit=10)
        if not isinstance(run, DamagedRun) and run.hello.ritual == ritual
    )


@pytest.mark.asyncio
class TestOneAtATime:
    @staticmethod
    async def test_what_a_typed_cast_queued_runs_one_cast_at_a_time(
        socket_path: Path, queue_rituals: Path
    ):
        runs = queue_rituals / "runs"
        async with _served(socket_path):
            cast = asyncio.create_task(_drive(["hold_two"]))
            await _spawned(lambda: "running" in _statuses(runs, "hold"))
            held = _statuses(runs, "hold")
            (queue_rituals / "release").touch()
            code = await asyncio.wait_for(cast, timeout=60)

        assert held == ["queued", "running"]
        assert code == 0
        assert _statuses(runs, "hold") == ["ok", "ok"]


async def _queue(*args: str) -> Result:
    return await asyncio.to_thread(
        CliRunner().invoke, init_command(), ["cast", "--queue", *args]
    )


# A daemon of this version that hangs up on whatever is asked of it next.
@contextlib.asynccontextmanager
async def _deaf(socket_path: Path) -> AsyncGenerator[None]:
    async def deaf(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if await reader.readline() == _ASKED_ITS_VERSION:
            writer.write(encode_frame(DaemonVersion(version=VERSION)))
            with contextlib.suppress(OSError):
                await writer.drain()
        writer.close()

    server = await asyncio.start_unix_server(deaf, path=str(socket_path))
    try:
        yield
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
class TestQueueFlag:
    @staticmethod
    async def test_it_names_the_cast_the_daemon_queued_and_returns(
        socket_path: Path, queue_rituals: Path
    ):
        runs = queue_rituals / "runs"
        async with _served(socket_path):
            queued = await _queue("count", "--n", "2")
            await _spawned(lambda: _finished(runs, "count"))

        run = _run_of(runs, "count")
        assert queued.exit_code == 0
        assert queued.stdout == (
            f"queued count {run.hello.cast_id[:8]} — `vekna` shows it\n"
        )
        assert run.status == "ok"
        assert run.hello.wired
        assert run.hello.components == {"n": _QUEUED_N}

    @staticmethod
    async def test_a_ritual_that_is_not_there_is_said_and_no_daemon_is_asked(
        socket_path: Path, queue_rituals: Path
    ):
        del queue_rituals

        queued = await _queue("nothing")

        assert queued.exit_code == _REFUSED
        assert "no ritual named 'nothing'" in queued.output
        assert not await alive(socket_path)

    @staticmethod
    async def test_a_component_that_does_not_fit_is_said(
        socket_path: Path, queue_rituals: Path
    ):
        del queue_rituals

        queued = await _queue("count", "--n", "many")

        assert queued.exit_code == _REFUSED
        assert "--n" in queued.output
        assert not await alive(socket_path)

    @staticmethod
    @pytest.mark.parametrize("args", [(), ("--prompt", "hello")])
    async def test_anything_but_a_ritual_is_a_usage_error(
        socket_path: Path, args: tuple[str, ...]
    ):
        queued = await _queue(*args)

        assert queued.exit_code == _REFUSED
        assert "usage: vekna cast --queue <ritual>" in queued.output
        assert not await alive(socket_path)

    @staticmethod
    async def test_it_goes_with_none_of_unattended_continue_no_follow(
        socket_path: Path,
    ):
        del socket_path
        runner = CliRunner()

        unattended = await asyncio.to_thread(
            runner.invoke, init_command(), ["cast", "--unattended", "--queue", "count"]
        )
        continued = await asyncio.to_thread(
            runner.invoke, init_command(), ["cast", "--continue", "c1", "--queue"]
        )
        no_follow = await asyncio.to_thread(
            runner.invoke, init_command(), ["cast", "--no-follow", "--queue", "count"]
        )

        assert unattended.exit_code == _REFUSED
        assert continued.exit_code == _REFUSED
        assert no_follow.exit_code == _REFUSED
        assert "--queue takes a ritual of its own" in unattended.output
        assert "--queue takes a ritual of its own" in continued.output
        assert "--no-follow" in no_follow.output

    @staticmethod
    async def test_a_daemon_that_will_not_queue_it_fails_the_command(
        socket_path: Path, queue_rituals: Path
    ):
        del queue_rituals
        server = await serve(path=socket_path, routes=Hub())

        queued = await _queue("count", "--n", "2")

        await server.close()
        assert queued.exit_code == 1
        assert "this daemon starts no casts" in queued.output

    @staticmethod
    async def test_a_daemon_that_hangs_up_is_said_to_predate_this_vekna(
        socket_path: Path, queue_rituals: Path
    ):
        del queue_rituals
        async with _deaf(socket_path):
            queued = await _queue("count", "--n", "2")

        assert queued.exit_code == 1
        assert "the daemon hung up without answering" in queued.output

    @staticmethod
    async def test_a_directory_that_is_not_there_is_refused(
        socket_path: Path, tmp_path: Path
    ):
        gone = tmp_path / "gone"

        async with _served(socket_path):
            reader, writer = await attach(socket_path)
            writer.write(
                encode_frame(
                    CastRequested(project_root=str(gone), ritual="count", components={})
                )
            )
            reply = [message async for message in read_frames(reader)]
            writer.close()

        assert reply == [CastRefused(reason=f"{gone} is not a directory")]


def _said(caplog: pytest.LogCaptureFixture, level: int) -> str:
    return "\n".join(
        record.getMessage() for record in caplog.records if record.levelno == level
    )


def _drained(capsys: pytest.CaptureFixture[str], said: list[str]) -> str:
    said.append(capsys.readouterr().out)
    return "".join(said)
