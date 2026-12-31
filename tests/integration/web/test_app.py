import asyncio
import contextlib
import json
import socket
from collections.abc import AsyncGenerator, Callable
from datetime import UTC, datetime, timedelta
from http import HTTPStatus

import pytest
import pytest_asyncio
from aiohttp import (
    ClientConnectionError,
    ClientSession,
    ClientWebSocketResponse,
    WSServerHandshakeError,
)
from aiohttp.test_utils import TestServer

from vekna.gates.web.app import application, serve
from vekna.gates.web.page import NO_CAST
from vekna.mills.book.contents import cast_key
from vekna.mills.hub import Hub
from vekna.pacts.casts import DELTA_LINES
from vekna.wire import CastHello, DecideRequested, RiteDelta, RiteStarted

_PATIENCE = 5.0
_AFTER = timedelta(days=1)
_Picture = dict[str, str]


def _open_row(cast_id: str) -> str:
    return f'class="row open" role="button" tabindex="0" data-key="{cast_key(cast_id)}"'


def _hello(cast_id: str = "c1", ritual: str = "mend") -> CastHello:
    return CastHello(
        cast_id=cast_id,
        project_root="/home/someone/proj",
        project="/home/someone/proj/.git",
        ritual=ritual,
        components={},
        started_at=datetime.now(UTC),
    )


def _started(cast_id: str = "c1", rite_id: str = "r1") -> RiteStarted:
    return RiteStarted(
        cast_id=cast_id,
        rite_id=rite_id,
        parent_id=None,
        name=f"step_{rite_id}",
        category="step",
        started_at=datetime.now(UTC),
    )


def _wrote(text: str, cast_id: str = "c1", rite_id: str = "r1") -> RiteDelta:
    return RiteDelta(cast_id=cast_id, rite_id=rite_id, delta=text)


@pytest.fixture(name="hub")
def _hub() -> Hub:
    return Hub()


@pytest_asyncio.fixture(name="served")
async def _served(hub: Hub) -> AsyncGenerator[TestServer]:
    server = TestServer(application(casts=hub, history_after=_AFTER))
    await server.start_server()
    yield server
    await server.close()


@pytest_asyncio.fixture(name="browser")
async def _browser() -> AsyncGenerator[ClientSession]:
    async with ClientSession() as session:
        yield session


# The first picture the page is sent that reads as asked: a picture is sent
# again whenever it differs, so the one a test waits for may not be the next.
async def _shown(
    page: ClientWebSocketResponse, reads: Callable[[_Picture], bool]
) -> _Picture:
    async with asyncio.timeout(_PATIENCE):
        async for message in page:
            picture: _Picture = message.json()
            if reads(picture):
                return picture
    msg = "the page closed before it read as asked"
    raise AssertionError(msg)


@pytest.mark.asyncio
class TestThePage:
    @staticmethod
    async def test_the_page_is_served_to_a_request_that_names_this_machine(
        served: TestServer, browser: ClientSession
    ):
        async with browser.get(served.make_url("/")) as response:
            text = await response.text()

            assert response.status == HTTPStatus.OK
            assert response.content_type == "text/html"
            assert 'id="contents"' in text
            assert 'id="cast"' in text

    @staticmethod
    async def test_a_request_that_names_another_machine_is_refused(
        served: TestServer, browser: ClientSession
    ):
        named = {"Host": f"evil.example:{served.port}"}

        async with browser.get(served.make_url("/"), headers=named) as response:
            assert response.status == HTTPStatus.FORBIDDEN
            assert "names this machine" in await response.text()

    @staticmethod
    async def test_a_page_of_another_site_is_refused_the_live_socket(
        served: TestServer, browser: ClientSession
    ):
        with pytest.raises(WSServerHandshakeError) as refused:
            await browser.ws_connect(
                served.make_url("/live"), origin="http://evil.example"
            )

        assert refused.value.status == HTTPStatus.FORBIDDEN

    @staticmethod
    async def test_its_own_page_is_given_the_live_socket(
        served: TestServer, browser: ClientSession
    ):
        own = f"http://127.0.0.1:{served.port}"

        async with browser.ws_connect(served.make_url("/live"), origin=own) as page:
            picture = await _shown(page, lambda _: True)

        assert picture == {
            "contents": '<p class="dim">no cast is running</p>',
            "cast": f'<p class="dim">{NO_CAST}</p>',
        }


@pytest.mark.asyncio
class TestTheLivePicture:
    @staticmethod
    async def test_it_opens_on_the_first_cast_with_its_rites_and_output(
        hub: Hub, served: TestServer, browser: ClientSession
    ):
        for message in (_hello(), _started(), _wrote("collected 3 items")):
            hub.apply(message)

        async with browser.ws_connect(served.make_url("/live")) as page:
            picture = await _shown(page, lambda _: True)

        assert '<span class="bold">proj</span>' in picture["contents"]
        assert _open_row("c1") in picture["contents"]
        assert "<h1>mend c1  running  0s</h1>" in picture["cast"]
        assert '<span class="plain">step_r1</span>' in picture["cast"]
        assert "data-key" not in picture["cast"]
        assert "<pre>collected 3 items</pre>" in picture["cast"]

    @staticmethod
    async def test_what_a_cast_writes_later_reaches_the_open_page(
        hub: Hub, served: TestServer, browser: ClientSession
    ):
        hub.apply(_hello())
        hub.apply(_started())

        async with browser.ws_connect(served.make_url("/live")) as page:
            await _shown(page, lambda picture: "<pre></pre>" in picture["cast"])
            hub.apply(_wrote("3 passed"))

            picture = await _shown(page, lambda picture: "3 passed" in picture["cast"])

        assert "<pre>3 passed</pre>" in picture["cast"]

    @staticmethod
    async def test_a_waiting_question_is_shown_with_no_way_to_answer_it(
        hub: Hub, served: TestServer, browser: ClientSession
    ):
        hub.apply(_hello())
        hub.apply(
            DecideRequested(
                cast_id="c1", request_id="q1", prompt="push <it>?", options=["y", "n"]
            )
        )

        async with browser.ws_connect(served.make_url("/live")) as page:
            picture = await _shown(page, lambda _: True)

        assert (
            '<p class="question">? push &lt;it&gt;?\n    y | n</p>' in picture["cast"]
        )
        assert "answer it in a terminal" in picture["cast"]
        assert "<button" not in picture["cast"]
        assert "<input" not in picture["cast"]

    @staticmethod
    async def test_a_click_on_a_line_opens_its_cast(
        hub: Hub, served: TestServer, browser: ClientSession
    ):
        hub.apply(_hello("c1", "mend"))
        hub.apply(_hello("c2", "sweep"))

        async with browser.ws_connect(served.make_url("/live")) as page:
            first = await _shown(page, lambda _: True)
            other = "sweep c2" if "mend c1" in first["cast"] else "mend c1"
            await page.send_str("not a line")
            await page.send_str(json.dumps({"open": cast_key(other[-2:])}))

            picture = await _shown(page, lambda picture: other in picture["cast"])

        assert _open_row(other[-2:]) in picture["contents"]

    @staticmethod
    async def test_a_line_that_is_gone_leaves_the_page_on_the_first_cast(
        hub: Hub, served: TestServer, browser: ClientSession
    ):
        hub.apply(_hello())

        async with browser.ws_connect(served.make_url("/live")) as page:
            await _shown(page, lambda _: True)
            await page.send_str(json.dumps({"open": "cast:gone"}))
            hub.apply(_started())

            picture = await _shown(page, lambda picture: "step_r1" in picture["cast"])

        assert "<h1>mend c1" in picture["cast"]

    @staticmethod
    async def test_a_page_that_opens_the_line_it_is_on_is_sent_nothing_again(
        hub: Hub, served: TestServer, browser: ClientSession
    ):
        hub.apply(_hello())
        hub.apply(_started())

        async with browser.ws_connect(served.make_url("/live")) as page:
            await _shown(page, lambda _: True)
            await page.send_str(json.dumps({"open": cast_key("c1")}))
            await page.send_bytes(b"no text")
            await page.send_str(json.dumps({"open": cast_key("c1")}))
            hub.apply(_wrote("still here"))

            picture = await _shown(page, lambda picture: "still" in picture["cast"])

        assert "<pre>still here</pre>" in picture["cast"]

    @staticmethod
    async def test_what_a_ritual_wrote_is_text_and_never_markup(
        hub: Hub, served: TestServer, browser: ClientSession
    ):
        for message in (_hello(), _started(), _wrote("<script>alert(1)</script>")):
            hub.apply(message)

        async with browser.ws_connect(served.make_url("/live")) as page:
            picture = await _shown(page, lambda _: True)

        assert "<pre>&lt;script&gt;alert(1)&lt;/script&gt;</pre>" in picture["cast"]

    @staticmethod
    async def test_only_the_newest_output_of_a_long_cast_is_sent(
        hub: Hub, served: TestServer, browser: ClientSession
    ):
        hub.apply(_hello())
        for rite_id in ("r1", "r2", "r3"):
            hub.apply(_started(rite_id=rite_id))
            for at in range(DELTA_LINES):
                hub.apply(_wrote(f"{rite_id}-line-{at}.", rite_id=rite_id))

        async with browser.ws_connect(served.make_url("/live")) as page:
            picture = await _shown(page, lambda _: True)

        assert "r1-line-0." not in picture["cast"]
        assert f"r3-line-{DELTA_LINES - 1}." in picture["cast"]


@pytest.mark.asyncio
class TestServe:
    @staticmethod
    async def test_it_says_its_address_once_the_port_is_its_own_and_ends_cancelled(
        hub: Hub, browser: ClientSession, unused_tcp_port: int
    ):
        said: list[str] = []
        bound = asyncio.Event()

        def heard(address: str) -> None:
            said.append(address)
            bound.set()

        serving = asyncio.create_task(
            serve(casts=hub, port=unused_tcp_port, after=_AFTER, said=heard)
        )
        await asyncio.wait_for(bound.wait(), _PATIENCE)

        async with browser.get(said[0]) as response:
            assert response.status == HTTPStatus.OK
        serving.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await serving

        assert said == [f"http://127.0.0.1:{unused_tcp_port}"]
        with pytest.raises(ClientConnectionError):
            await browser.get(said[0])

    @staticmethod
    async def test_a_port_that_is_taken_is_an_error_and_nothing_is_said(hub: Hub):
        said: list[str] = []
        with socket.socket() as holder:
            holder.bind(("127.0.0.1", 0))
            holder.listen()
            port: int = holder.getsockname()[1]

            with pytest.raises(OSError, match="in use"):
                await serve(casts=hub, port=port, after=_AFTER, said=said.append)

        assert not said
