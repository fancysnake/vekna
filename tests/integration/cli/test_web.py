import asyncio
import socket
from collections.abc import AsyncGenerator, Awaitable, Callable
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path

import pytest
import pytest_asyncio
from aiohttp import ClientConnectionError, ClientSession, ClientWebSocketResponse
from click.testing import CliRunner

from vekna.inits.cli import init_command, web_window
from vekna.inits.daemon import serve_daemon, stop_daemon
from vekna.links.socket_server import alive, attach
from vekna.wire import CastHello, encode_frame

_PATIENCE = 500
_TICK = 0.01
_USAGE = 2


async def _eventually(ready: Callable[[], Awaitable[bool]]) -> None:
    for _ in range(_PATIENCE):
        if await ready():
            return
        await asyncio.sleep(_TICK)
    msg = f"gave up after {_PATIENCE * _TICK:.1f}s"
    raise AssertionError(msg)


@pytest.fixture(name="socket_path")
def _socket_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    monkeypatch.chdir(tmp_path)
    return tmp_path / "vekna.sock"


# The daemon in this process, stopped the way `vekna stop` does it unless the
# test already did.
@pytest_asyncio.fixture(name="daemon")
async def _daemon(socket_path: Path) -> AsyncGenerator[asyncio.Task[int]]:
    host = asyncio.create_task(serve_daemon())
    await _eventually(lambda: alive(socket_path))
    yield host
    if not host.done():
        await stop_daemon()
    await host


async def _serves(browser: ClientSession, address: str) -> bool:
    try:
        async with browser.get(address) as response:
            return response.status == HTTPStatus.OK
    except ClientConnectionError:
        return False


async def _shown(page: ClientWebSocketResponse, said: str) -> dict[str, str]:
    async with asyncio.timeout(_PATIENCE * _TICK):
        async for message in page:
            picture: dict[str, str] = message.json()
            if said in picture["cast"]:
                return picture
    msg = f"the page closed before it said {said!r}"
    raise AssertionError(msg)


async def _cast(path: Path, ritual: str) -> asyncio.StreamWriter:
    _, writer = await attach(path)
    writer.write(
        encode_frame(
            CastHello(
                cast_id="c1",
                project_root="/home/someone/proj",
                project="/home/someone/proj/.git",
                ritual=ritual,
                components={},
                started_at=datetime.now(UTC),
            )
        )
    )
    await writer.drain()
    return writer


@pytest.mark.asyncio
@pytest.mark.usefixtures("daemon")
class TestWebWindow:
    @staticmethod
    async def test_the_page_shows_a_running_cast_and_ends_with_the_daemon(
        socket_path: Path, unused_tcp_port: int, capsys: pytest.CaptureFixture[str]
    ):
        address = f"http://127.0.0.1:{unused_tcp_port}"
        cast = await _cast(socket_path, "mend")
        window = asyncio.create_task(web_window(port=unused_tcp_port))

        async with ClientSession() as browser:
            await _eventually(lambda: _serves(browser, address))
            async with browser.ws_connect(f"{address}/live") as page:
                picture = await _shown(page, "mend c1")
                await stop_daemon()

                assert await asyncio.wait_for(window, _PATIENCE * _TICK) == 0

        cast.close()
        assert "mend" in picture["contents"]
        assert capsys.readouterr().out == f"{address}\nthe daemon ended\n"

    @staticmethod
    async def test_a_port_that_is_taken_is_named_with_the_way_out():
        with socket.socket() as holder:
            holder.bind(("127.0.0.1", 0))
            holder.listen()
            port: int = holder.getsockname()[1]

            result = await asyncio.to_thread(
                CliRunner().invoke, init_command(), ["web", "--port", str(port)]
            )

        assert result.exit_code == 1
        assert result.output == (
            f"Error: port {port} will not open: Address already in use;"
            " pass another --port\n"
        )

    @staticmethod
    async def test_a_window_config_that_will_not_read_is_said_and_passed_over(
        socket_path: Path, unused_tcp_port: int, capsys: pytest.CaptureFixture[str]
    ):
        (socket_path.parent / ".vekna.toml").write_text(
            '[window]\nhistory_after = "soon"\n', encoding="utf-8"
        )
        window = asyncio.create_task(web_window(port=unused_tcp_port))
        async with ClientSession() as browser:
            address = f"http://127.0.0.1:{unused_tcp_port}"
            await _eventually(lambda: _serves(browser, address))

        await stop_daemon()

        assert await asyncio.wait_for(window, _PATIENCE * _TICK) == 0
        said = capsys.readouterr().out.splitlines()
        assert "history_after" in said[0]
        assert said[-1] == "the daemon ended"


class TestWebCommand:
    @staticmethod
    def test_a_port_no_machine_has_is_refused_before_anything_starts():
        result = CliRunner().invoke(init_command(), ["web", "--port", "0"])

        assert result.exit_code == _USAGE
        assert "0 is not in the range 1<=x<=65535" in result.output
