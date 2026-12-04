import asyncio
import contextlib
import io
import os
import signal
import time
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import pytest
from pydantic import BaseModel, JsonValue

from vekna.lexicon import NoComponents
from vekna.lexicon._mills.ledger import Ledger
from vekna.lexicon._pacts import Resumption, Ritual, Transition
from vekna.lexicon._specs import DEFAULT_MAX_STEPS
from vekna.links.spawner import Spawner, pid_alive, signal_pid
from vekna.wire import (
    VERSION,
    CastHello,
    DaemonVersion,
    RiteFinished,
    RiteStarted,
    RunRecord,
    encode_frame,
)

_WHEN = datetime(2026, 1, 1, tzinfo=UTC)
_REAP_TICK = 0.05
_REAP_PATIENCE = 100


# A cast with nothing said to it dials `$XDG_RUNTIME_DIR/vekna.sock` and writes
# to `~/.local/state/vekna/runs`, which is the operator's own daemon and the
# operator's own journal: a suite run beside a live `vekna` fills their
# dashboard with test casts. Every test gets its own instead — one that is
# *about* the default path unsets these itself. `XDG_STATE_HOME` is here too
# because the debug log hangs off it and `VEKNA_RUNS` does not cover it.
@pytest.fixture(autouse=True)
def _own_runtime(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VEKNA_SOCKET", str(tmp_path / "vekna.sock"))
    monkeypatch.setenv("VEKNA_RUNS", str(tmp_path / "runs"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    # The global config is `$XDG_CONFIG_HOME/vekna` and `~/.config/vekna` only
    # when nothing exports one, and the tests that check it move `HOME`. Cleared
    # so the suite reads the same on a machine that sets it as on one that does
    # not — the test that is about the variable sets it itself. `HOME` is an
    # empty directory of its own so the operator's real config, a broken one
    # included, never reaches a test.
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


# Off UTC, so a time left unconverted reads differently from the reader's own.
@pytest.fixture(name="_tokyo")
def _in_tokyo(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


_Handler = Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]


# A stub daemon that says it is this version: every vekna asks on a connection
# of its own before it opens the one a test is about. Any other connection is
# `handle`'s, first line included, which is why it is read into a second reader.
def versioned(handle: _Handler) -> _Handler:
    async def answering(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        opened = await reader.readline()
        if b'"version_requested"' in opened:
            writer.write(encode_frame(DaemonVersion(version=VERSION)))
            with contextlib.suppress(OSError):
                await writer.drain()
            writer.close()
            return
        replayed = asyncio.StreamReader()
        replayed.feed_data(opened)

        async def pump() -> None:
            with contextlib.suppress(OSError):
                async for line in reader:
                    replayed.feed_data(line)
            replayed.feed_eof()

        pumping = asyncio.create_task(pump())
        try:
            await handle(replayed, writer)
        finally:
            pumping.cancel()

    return answering


# A notification is an escape sequence written only to a tty, and neither
# pytest's capture nor a plain StringIO is one. Both suites need a stream that
# says it is a terminal.
class Tty(io.StringIO):
    @staticmethod
    def isatty() -> bool:
        return True


# Most tests need a ritual only to reach the step they are actually about — an
# entrypoint that hands the step its payload, which written out is the same
# lines every time. `name` stays a parameter because it reaches the rendered
# rite tree, so a test asserting on output still gets to say what the ritual is
# called.
def entry(*, name: str = "r", payload: BaseModel) -> Ritual:
    # A `def` handing back the sleep, rather than an `async def` awaiting one:
    # the body has nothing of its own to await, and the yield to the scheduler
    # is what a hand-built `run` owes its caller.
    def _enter(_: BaseModel) -> Awaitable[Transition]:
        return asyncio.sleep(0, result=payload)

    return Ritual(
        name=name,
        components=NoComponents,
        run=_enter,
        max_steps=DEFAULT_MAX_STEPS,
        exits=(type(payload),),
        ends=False,
    )


# One recorded medium rite, as the daemon would have journalled it — which is
# all a resumed cast reads. `rite_id` is a counter in the cast being resumed, so
# "r2" is the first medium inside the first step.
def journalled(
    result: JsonValue,
    *,
    rite_id: str = "r2",
    name: str,
    status: Literal["ok", "error"] = "ok",
) -> Ledger:
    return Ledger.from_resumption(
        Resumption(
            record=RunRecord(
                hello=CastHello(
                    cast_id="c0",
                    project_root="/proj",
                    project="/proj/.git",
                    ritual="job",
                    components={},
                    started_at=_WHEN,
                )
            ),
            events=[
                RiteStarted(
                    cast_id="c0",
                    rite_id=rite_id,
                    parent_id=None,
                    name=name,
                    category="medium",
                    started_at=_WHEN,
                ),
                RiteFinished(
                    cast_id="c0",
                    rite_id=rite_id,
                    status=status,
                    result=result,
                    finished_at=_WHEN,
                ),
            ],
        )
    )


# A stopped daemon leaves its spawned casts running, and a child that exits
# after its loop has closed makes asyncio log "Loop ... is closed" into
# whichever test the worker runs next. Ending them while the loop is open keeps
# that out of the next test's log.
async def end_spawned_casts(runs: Path) -> None:
    marked = await asyncio.to_thread(Spawner(command=[], runs=runs).left_behind)
    # Some tests stand this very process in for a cast.
    left = [spawned for spawned in marked if spawned.pid != os.getpid()]
    for spawned in left:
        signal_pid(spawned.pid, signal.SIGKILL)
    for spawned in left:
        for _ in range(_REAP_PATIENCE):
            if not pid_alive(spawned.pid):
                break
            await asyncio.sleep(_REAP_TICK)
    await asyncio.sleep(_REAP_TICK)
