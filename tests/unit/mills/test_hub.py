from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Literal
from typing import cast as as_type

import pytest
from pydantic import BaseModel

from vekna.mills.hub import Hub, recalled, replayed
from vekna.pacts.casts import EndingLostError
from vekna.pacts.routing import Routed, Surface
from vekna.wire import (
    AltarRequested,
    AwaitEnded,
    AwaitRequested,
    AwaitWithdrawn,
    CastCancelRequested,
    CastGoodbye,
    CastHello,
    CastMessage,
    CastQueued,
    CastRefused,
    CastRequested,
    CastSeen,
    CastStatus,
    CodingSlotRequested,
    DecideClaimed,
    DecideReleased,
    DecideRequested,
    DecideResolved,
    DecideWithdrawn,
    EnqueueRequested,
    GrimoireBegin,
    GrimoireEnd,
    LockGranted,
    RiteDelta,
    RiteFinished,
    RiteStarted,
    RunRecord,
    TreeBlocked,
    TreeFreed,
    VigilsRequested,
    VigilsState,
    WireMessage,
)

_WHEN = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


class _Surface(Surface):
    def __init__(self) -> None:
        self.sent: list[WireMessage] = []

    def send(self, message: WireMessage) -> None:
        self.sent.append(message)


# A viewer whose socket has closed under it: the write is what finds out.
class _Gone(Surface):
    def __init__(self) -> None:
        self.tried: list[WireMessage] = []

    def send(self, message: WireMessage) -> None:
        self.tried.append(message)
        raise BrokenPipeError(32, "Broken pipe")


# A viewer that is open until its socket closes, and finds out on the next write.
class _Closes(Surface):
    def __init__(self) -> None:
        self.sent: list[WireMessage] = []
        self.closed = False

    def send(self, message: WireMessage) -> None:
        if self.closed:
            raise BrokenPipeError(32, "Broken pipe")
        self.sent.append(message)


# A wire type the hub was never taught — what a message added to the protocol
# and not to the match would look like arriving here.
class _Unknown(BaseModel):
    kind: Literal["unknown"] = "unknown"
    cast_id: str


def _hello(cast_id: str = "c1", *, wired: bool = False) -> CastHello:
    return CastHello(
        cast_id=cast_id,
        project_root="/proj",
        project="/proj/.git",
        ritual="fix_demo",
        components={"bound": 3},
        started_at=_WHEN,
        wired=wired,
    )


def _started(rite_id: str = "r1", *, cast_id: str = "c1") -> RiteStarted:
    return RiteStarted(
        cast_id=cast_id,
        rite_id=rite_id,
        parent_id=None,
        name="run_tests",
        category="step",
        started_at=_WHEN,
    )


def _asked(request_id: str = "q1") -> DecideRequested:
    return DecideRequested(
        cast_id="c1", rite_id="r1", request_id=request_id, prompt="ok?"
    )


class TestCastLifecycle:
    @staticmethod
    def test_hello_opens_a_cast():
        hub = Hub()

        hub.apply(_hello())

        assert hub.casts["c1"].hello.ritual == "fix_demo"
        assert hub.casts["c1"].status == "running"

    @staticmethod
    def test_goodbye_carries_its_status_into_the_view():
        hub = Hub()
        hub.apply(_hello())

        hub.apply(CastGoodbye(cast_id="c1", status="disconnected", detail="socket eof"))

        assert hub.casts["c1"].status == "disconnected"
        assert hub.casts["c1"].detail == "socket eof"

    @staticmethod
    def test_ending_a_cast_closes_what_it_was_asking():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())
        hub.apply(_asked())

        hub.apply(CastGoodbye(cast_id="c1", status="disconnected"))

        assert hub.casts["c1"].waiting == {}

    @staticmethod
    def test_ending_a_cast_cuts_the_rites_it_left_unfinished():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())

        hub.apply(CastGoodbye(cast_id="c1", status="disconnected"))

        view = hub.casts["c1"]
        assert view.rite_status(view.rites["r1"]) == "cancelled"

    @staticmethod
    def test_ending_a_cast_keeps_the_status_a_rite_finished_with():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())
        hub.apply(
            RiteFinished(
                cast_id="c1", rite_id="r1", status="ok", finished_at=_WHEN, error=None
            )
        )

        hub.apply(CastGoodbye(cast_id="c1", status="disconnected"))

        view = hub.casts["c1"]
        assert view.rite_status(view.rites["r1"]) == "ok"

    @staticmethod
    def test_a_cut_rites_clock_stops_at_the_last_time_the_journal_dated():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started("r1"))
        hub.apply(_started("r2"))
        later = _WHEN + timedelta(seconds=5)
        hub.apply(
            RiteFinished(
                cast_id="c1", rite_id="r2", status="ok", finished_at=later, error=None
            )
        )
        view = hub.casts["c1"]
        assert view.rite_finished_at(view.rites["r1"]) is None

        hub.apply(CastGoodbye(cast_id="c1", status="disconnected"))

        assert view.rite_finished_at(view.rites["r1"]) == later


class TestRites:
    @staticmethod
    def test_deltas_are_kept_as_lines():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())

        hub.apply(RiteDelta(cast_id="c1", rite_id="r1", delta="one\ntwo"))

        assert list(hub.casts["c1"].rites["r1"].deltas) == ["one", "two"]

    @staticmethod
    def test_finishing_records_status_and_time():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())

        finished = RiteFinished(
            cast_id="c1", rite_id="r1", status="error", finished_at=_WHEN, error="boom"
        )

        hub.apply(finished)

        rite = hub.casts["c1"].rites["r1"]
        assert hub.casts["c1"].rite_status(rite) == "error"
        assert rite.finished == finished

    @staticmethod
    def test_an_empty_delta_is_kept_as_a_blank_line():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())

        hub.apply(RiteDelta(cast_id="c1", rite_id="r1", delta=""))

        assert list(hub.casts["c1"].rites["r1"].deltas) == [""]


class TestPrompts:
    @staticmethod
    def test_a_request_is_held_until_it_is_resolved():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())

        hub.apply(_asked())
        held = dict(hub.casts["c1"].waiting)
        hub.apply(DecideResolved(cast_id="c1", request_id="q1", answer="yes"))

        assert held["q1"].request == _asked()
        assert hub.casts["c1"].waiting == {}

    @staticmethod
    def test_a_withdrawn_request_is_no_longer_held():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())
        hub.apply(_asked())

        hub.apply(DecideWithdrawn(cast_id="c1", request_id="q1"))

        assert hub.casts["c1"].waiting == {}


class TestReplayRule:
    @staticmethod
    def test_grimoire_begin_wipes_what_the_replay_is_about_to_rebuild():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())
        hub.apply(_asked())

        hub.apply(GrimoireBegin(cast_id="c1"))

        assert hub.casts["c1"].rites == {}
        assert hub.casts["c1"].waiting == {}


class TestDrops:
    @staticmethod
    def test_an_event_for_a_cast_that_has_gone_is_dropped_not_applied():
        seen: list[Routed] = []
        hub = Hub(on_routed=seen.append)

        hub.apply(_started(cast_id="gone"))

        assert seen == [
            Routed(
                kind="rite_started",
                cast_id="gone",
                action="dropped",
                reason="no such cast",
            )
        ]

    @staticmethod
    def test_a_delta_for_an_unknown_rite_is_dropped():
        seen: list[Routed] = []
        hub = Hub(on_routed=seen.append)
        hub.apply(_hello())

        hub.apply(RiteDelta(cast_id="c1", rite_id="r9", delta="x"))

        assert seen[-1].action == "dropped"
        assert seen[-1].reason == "no such rite"

    @staticmethod
    def test_an_answer_to_no_question_is_dropped():
        seen: list[Routed] = []
        hub = Hub(on_routed=seen.append)
        hub.apply(_hello())

        hub.apply(DecideResolved(cast_id="c1", request_id="q9", answer="yes"))

        assert seen[-1].action == "dropped"
        assert seen[-1].reason == "no such prompt"

    @staticmethod
    def test_a_message_the_hub_cannot_read_is_not_silently_applied():
        hub = Hub()
        hub.apply(_hello())
        surface = _Surface()
        hub.attach_surface(surface)
        surface.sent.clear()

        with pytest.raises(AssertionError, match="kind='unknown', cast_id='c1'"):
            hub.apply(as_type("CastMessage", _Unknown(cast_id="c1")))

        assert not surface.sent

    @staticmethod
    def test_a_lock_message_says_when_it_will_mean_something():
        seen: list[Routed] = []
        hub = Hub(on_routed=seen.append)
        hub.apply(_hello())

        hub.apply(
            LockGranted(cast_id="c1", request_id="q1", key="project:edit", token="t1")
        )

        assert seen[-1].action == "dropped"
        assert seen[-1].reason == "locks are not built yet"


class TestRouted:
    @staticmethod
    def test_an_applied_message_says_what_and_whose():
        seen: list[Routed] = []
        hub = Hub(on_routed=seen.append)

        hub.apply(_hello())

        assert seen == [Routed(kind="cast_hello", cast_id="c1", action="applied")]

    @staticmethod
    def test_a_surface_coming_and_going_is_said():
        seen: list[Routed] = []
        hub = Hub(on_routed=seen.append)
        surface = _Surface()

        hub.attach_surface(surface)
        hub.detach_surface(surface)

        assert seen == [
            Routed(kind="surface_hello", cast_id=None, action="attached"),
            Routed(kind="surface_hello", cast_id=None, action="detached"),
        ]


class TestFanOut:
    @staticmethod
    def test_applied_messages_reach_every_surface_and_the_journal():
        journaled: list[WireMessage] = []
        hub = Hub(on_journal=journaled.append)
        first, second = _Surface(), _Surface()
        hub.attach_surface(first)
        hub.attach_surface(second)

        hub.apply(_hello())

        assert journaled == [_hello()]
        assert first.sent == [_hello()]
        assert second.sent == [_hello()]

    @staticmethod
    def test_a_journal_that_cannot_write_keeps_the_cast_running():
        seen: list[Routed] = []

        def full_disk(_: CastMessage) -> None:
            raise OSError(28, "No space left on device")

        hub = Hub(on_routed=seen.append, on_journal=full_disk)
        surface = _Surface()
        hub.attach_surface(surface)

        hub.apply(_hello())

        assert surface.sent == [_hello()]
        assert seen[-2].reason == "not journaled: [Errno 28] No space left on device"
        assert seen[-1].action == "applied"

    @staticmethod
    def test_a_surface_that_has_gone_is_dropped_and_the_rest_are_sent_to():
        seen: list[Routed] = []
        hub = Hub(on_routed=seen.append)
        gone, healthy = _Gone(), _Surface()
        hub.attach_surface(gone)
        hub.attach_surface(healthy)

        hub.apply(_hello())
        hub.apply(_started())

        assert healthy.sent == [_hello(), _started()]
        assert gone.tried == [_hello()]
        assert (
            [line.reason for line in seen if line.reason is not None]
            == ["surface gone: [Errno 32] Broken pipe"]
        )
        assert seen[-1].action == "applied"

    @staticmethod
    def test_a_dropped_message_reaches_neither():
        journaled: list[WireMessage] = []
        hub = Hub(on_journal=journaled.append)
        surface = _Surface()
        hub.attach_surface(surface)

        hub.apply(_started(cast_id="gone"))

        assert not journaled
        assert not surface.sent

    @staticmethod
    def test_a_detached_surface_stops_receiving():
        hub = Hub()
        surface = _Surface()
        hub.attach_surface(surface)

        hub.detach_surface(surface)
        hub.apply(_hello())

        assert not surface.sent

    @staticmethod
    def test_detaching_one_that_never_attached_is_not_an_error():
        hub = Hub()
        attached = _Surface()
        hub.attach_surface(attached)

        hub.detach_surface(_Surface())
        hub.apply(_hello())

        assert attached.sent == [_hello()]


class TestLateSurface:
    @staticmethod
    def test_it_is_caught_up_on_every_live_cast():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())
        hub.apply(RiteDelta(cast_id="c1", rite_id="r1", delta="one\ntwo"))
        hub.apply(
            RiteFinished(cast_id="c1", rite_id="r1", status="ok", finished_at=_WHEN)
        )
        hub.apply(_asked())
        surface = _Surface()

        hub.attach_surface(surface)

        assert [message.kind for message in surface.sent] == [
            "cast_hello",
            "grimoire_begin",
            "rite_started",
            "rite_delta",
            "rite_finished",
            "decide_requested",
            "grimoire_end",
        ]

    @staticmethod
    def test_the_replay_rebuilds_the_same_view():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())
        hub.apply(RiteDelta(cast_id="c1", rite_id="r1", delta="one"))
        hub.apply(_asked())
        surface = _Surface()
        hub.attach_surface(surface)

        peer = Hub()
        for message in surface.sent:
            peer.apply(message)

        assert peer.casts == hub.casts

    @staticmethod
    def test_a_failed_rite_replays_its_output_and_its_error():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())
        hub.apply(RiteDelta(cast_id="c1", rite_id="r1", delta="one\ntwo"))
        failed = RiteFinished(
            cast_id="c1", rite_id="r1", status="error", finished_at=_WHEN, error="boom"
        )
        hub.apply(failed)
        surface = _Surface()

        hub.attach_surface(surface)

        assert surface.sent == [
            _hello(),
            GrimoireBegin(cast_id="c1"),
            _started(),
            RiteDelta(cast_id="c1", rite_id="r1", delta="one\ntwo\n"),
            failed,
            GrimoireEnd(cast_id="c1"),
        ]

    @staticmethod
    def test_quiet_output_replays_quiet():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())
        hub.apply(RiteDelta(cast_id="c1", rite_id="r1", delta="one\ntwo", quiet=True))
        hub.apply(RiteDelta(cast_id="c1", rite_id="r1", delta="loud"))
        surface = _Surface()

        hub.attach_surface(surface)

        assert surface.sent == [
            _hello(),
            GrimoireBegin(cast_id="c1"),
            _started(),
            RiteDelta(cast_id="c1", rite_id="r1", delta="one\ntwo\n", quiet=True),
            RiteDelta(cast_id="c1", rite_id="r1", delta="loud\n"),
            GrimoireEnd(cast_id="c1"),
        ]

    @staticmethod
    def test_a_blank_line_ending_a_run_survives_the_replay():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())
        hub.apply(RiteDelta(cast_id="c1", rite_id="r1", delta="a", quiet=True))
        hub.apply(RiteDelta(cast_id="c1", rite_id="r1", delta="", quiet=True))
        hub.apply(RiteDelta(cast_id="c1", rite_id="r1", delta="note"))
        surface = _Surface()
        hub.attach_surface(surface)

        peer = Hub()
        for message in surface.sent:
            peer.apply(message)

        assert list(peer.casts["c1"].rites["r1"].deltas) == ["a", "", "note"]

    @staticmethod
    def test_a_rite_that_has_said_nothing_replays_no_output():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())
        surface = _Surface()

        hub.attach_surface(surface)

        assert (
            [message.kind for message in surface.sent]
            == ["cast_hello", "grimoire_begin", "rite_started", "grimoire_end"]
        )

    @staticmethod
    @pytest.mark.parametrize("status", ["ok", "error", "disconnected"])
    def test_a_cast_that_already_ended_replays_its_ending(
        status: Literal["ok", "error", "disconnected"],
    ):
        hub = Hub()
        hub.apply(_hello())
        hub.apply(CastGoodbye(cast_id="c1", status=status, detail="why"))
        surface = _Surface()

        hub.attach_surface(surface)

        assert surface.sent[-1] == CastGoodbye(
            cast_id="c1", status=status, detail="why"
        )

    @staticmethod
    def test_a_replay_is_not_journaled_twice():
        journaled: list[WireMessage] = []
        hub = Hub(on_journal=journaled.append)
        hub.apply(_hello())

        hub.attach_surface(_Surface())

        assert journaled == [_hello()]


class TestGrimoireBrackets:
    @staticmethod
    def test_begin_and_end_pass_through_to_surfaces():
        hub = Hub()
        hub.apply(_hello())
        surface = _Surface()
        hub.attach_surface(surface)
        surface.sent.clear()

        hub.apply(GrimoireBegin(cast_id="c1"))
        hub.apply(GrimoireEnd(cast_id="c1"))

        assert (
            [message.kind for message in surface.sent]
            == ["grimoire_begin", "grimoire_end"]
        )


class TestQueued:
    @staticmethod
    def test_a_queued_cast_shows_queued_and_replays_so():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(CastQueued(cast_id="c1"))
        late = _Surface()

        hub.attach_surface(late)

        assert hub.casts["c1"].status == "queued"
        assert late.sent == [
            _hello(),
            GrimoireBegin(cast_id="c1"),
            GrimoireEnd(cast_id="c1"),
            CastQueued(cast_id="c1"),
        ]

    @staticmethod
    def test_a_cast_queued_again_after_it_ended_does_not_replay_its_ending():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(CastGoodbye(cast_id="c1", status="error", detail="why"))
        hub.apply(CastQueued(cast_id="c1"))
        late = _Surface()

        hub.attach_surface(late)

        assert late.sent == [
            _hello(),
            GrimoireBegin(cast_id="c1"),
            GrimoireEnd(cast_id="c1"),
            CastQueued(cast_id="c1"),
        ]

    # The spawned cast says its own hello under the queued id, and that is what
    # makes it running.
    @staticmethod
    def test_the_cast_s_own_hello_makes_it_running():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(CastQueued(cast_id="c1"))

        hub.apply(_hello())

        assert hub.casts["c1"].status == "running"


class TestAwaiting:
    @staticmethod
    def test_an_await_is_held_on_the_parent_and_replayed_inside_its_grimoire():
        hub = Hub()
        hub.apply(_hello())
        awaited = AwaitRequested(cast_id="c1", request_id="w1", child="c2")

        hub.apply(awaited)
        late = _Surface()
        hub.attach_surface(late)

        assert hub.casts["c1"].on_children == {"w1": awaited}
        assert late.sent == [
            _hello(),
            GrimoireBegin(cast_id="c1"),
            awaited,
            GrimoireEnd(cast_id="c1"),
        ]

    @staticmethod
    def test_an_ended_or_withdrawn_await_is_let_go():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(AwaitRequested(cast_id="c1", request_id="w1", child="c2"))
        hub.apply(AwaitRequested(cast_id="c1", request_id="w2", child="c3"))

        hub.apply(AwaitEnded(cast_id="c1", request_id="w1", child="c2", status="ok"))
        hub.apply(AwaitWithdrawn(cast_id="c1", request_id="w2"))

        assert hub.casts["c1"].on_children == {}

    @staticmethod
    def test_ending_an_await_never_made_is_dropped():
        seen: list[Routed] = []
        hub = Hub(on_routed=seen.append)
        hub.apply(_hello())

        hub.apply(AwaitWithdrawn(cast_id="c1", request_id="w1"))

        assert (seen[-1].action, seen[-1].reason) == ("dropped", "no such await")

    @staticmethod
    def test_a_cast_that_ends_awaits_nothing():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(AwaitRequested(cast_id="c1", request_id="w1", child="c2"))

        hub.apply(CastGoodbye(cast_id="c1", status="error"))

        assert hub.casts["c1"].on_children == {}

    @staticmethod
    def test_an_enqueue_is_the_circle_s_and_not_the_view_s():
        seen: list[Routed] = []
        hub = Hub(on_routed=seen.append)
        hub.apply(_hello())

        hub.apply(EnqueueRequested(cast_id="c1", request_id="q1", hello=_hello("c2")))

        assert (
            (seen[-1].action, seen[-1].reason)
            == ("dropped", "the queue is the circle's")
        )
        assert "c2" not in hub.casts


class TestTreeBlocked:
    # Said after the cast is gone, so it is replayed after its goodbye.
    @staticmethod
    def test_a_blocked_tree_is_held_on_its_cast_and_replayed_last():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(CastGoodbye(cast_id="c1", status="ok"))
        blocked = TreeBlocked(
            cast_id="c1", path="/pool/1", reason="a merge in progress"
        )

        hub.apply(blocked)
        late = _Surface()
        hub.attach_surface(late)

        assert hub.casts["c1"].blocked == blocked
        assert late.sent[-2:] == [CastGoodbye(cast_id="c1", status="ok"), blocked]

    @staticmethod
    def test_a_freed_tree_is_no_longer_held_nor_replayed():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(CastGoodbye(cast_id="c1", status="ok"))
        hub.apply(TreeBlocked(cast_id="c1", path="/pool/1", reason="dirty"))
        watching = _Surface()
        hub.attach_surface(watching)

        hub.apply(TreeFreed(cast_id="c1", path="/pool/1"))
        late = _Surface()
        hub.attach_surface(late)

        assert hub.casts["c1"].blocked is None
        assert watching.sent[-1] == TreeFreed(cast_id="c1", path="/pool/1")
        assert late.sent[-1] == CastGoodbye(cast_id="c1", status="ok")

    @staticmethod
    def test_freeing_a_tree_the_cast_did_not_block_is_dropped():
        seen: list[Routed] = []
        hub = Hub(on_routed=seen.append)
        hub.apply(_hello())
        hub.apply(TreeBlocked(cast_id="c1", path="/pool/1", reason="dirty"))

        hub.apply(TreeFreed(cast_id="c1", path="/pool/2"))

        assert (
            (seen[-1].action, seen[-1].reason)
            == ("dropped", "the cast left no such tree blocked")
        )
        assert hub.casts["c1"].blocked is not None

    @staticmethod
    @pytest.mark.asyncio
    async def test_a_hub_tends_no_altar():
        refused = await Hub().altar(AltarRequested(project_root="/proj"))

        assert refused == CastRefused(reason="this daemon keeps no worktree pool")

    @staticmethod
    @pytest.mark.asyncio
    async def test_a_hub_queues_nothing():
        refused = await Hub().queue(
            CastRequested(project_root="/proj", ritual="nap", components={})
        )

        assert refused == CastRefused(reason="this daemon starts no casts")


class TestPeers:
    @staticmethod
    def test_an_answer_to_an_open_prompt_goes_to_the_cast_and_not_the_view():
        routed: list[Routed] = []
        hub = Hub(on_routed=routed.append)
        hub.apply(_hello(wired=True))
        hub.apply(_asked())
        peer = _Surface()
        hub.open_cast("c1", peer)
        answer = DecideResolved(cast_id="c1", request_id="q1", answer="yes")

        hub.answer(_Surface(), answer)

        assert peer.sent == [answer]
        assert "q1" in hub.casts["c1"].waiting
        assert routed[-1] == Routed(
            kind="decide_resolved", cast_id="c1", action="applied"
        )

    @staticmethod
    def test_an_answer_to_no_open_prompt_goes_nowhere():
        routed: list[Routed] = []
        hub = Hub(on_routed=routed.append)
        hub.apply(_hello(wired=True))
        peer = _Surface()
        hub.open_cast("c1", peer)

        hub.answer(
            _Surface(), DecideResolved(cast_id="c1", request_id="q1", answer="yes")
        )

        assert not peer.sent
        assert routed[-1] == Routed(
            kind="decide_resolved",
            cast_id="c1",
            action="dropped",
            reason="no such prompt",
        )

    @staticmethod
    def test_an_answer_for_a_cast_with_no_connection_is_dropped():
        routed: list[Routed] = []
        hub = Hub(on_routed=routed.append)
        hub.apply(_hello(wired=True))
        hub.apply(_asked())

        hub.answer(
            _Surface(), DecideResolved(cast_id="c1", request_id="q1", answer="yes")
        )

        assert routed[-1].reason == "the cast is not connected"

    @staticmethod
    def test_a_cancel_goes_to_a_running_cast_s_connection():
        routed: list[Routed] = []
        hub = Hub(on_routed=routed.append)
        hub.apply(_hello(wired=True))
        peer = _Surface()
        hub.open_cast("c1", peer)
        cancel = CastCancelRequested(cast_id="c1")

        forwarded = hub.forward_cancel(_Surface(), cancel)

        assert forwarded
        assert peer.sent == [cancel]
        assert routed[-1] == Routed(
            kind="cast_cancel_requested", cast_id="c1", action="applied"
        )

    # Not forwarded is not cut either: the daemon signals only a cast it asked.
    @staticmethod
    def test_a_cancel_for_a_queued_cast_says_it_was_not_forwarded():
        hub = Hub()
        hub.apply(_hello(wired=True))
        hub.apply(CastQueued(cast_id="c1"))
        peer, asker = _Surface(), _Surface()
        hub.open_cast("c1", peer)

        forwarded = hub.forward_cancel(asker, CastCancelRequested(cast_id="c1"))

        assert not forwarded
        assert not peer.sent
        assert asker.sent == [
            CastRefused(reason="not cancelled c1: no such running cast")
        ]

    # Told rather than left believing the cast was asked: with no connection
    # there is no ask, and no cut after it either.
    @staticmethod
    def test_a_cancel_for_a_cast_not_connected_tells_the_asker():
        hub = Hub()
        hub.apply(_hello(wired=True))
        asker = _Surface()

        forwarded = hub.forward_cancel(asker, CastCancelRequested(cast_id="c1"))

        assert not forwarded
        assert asker.sent == [
            CastRefused(reason="not cancelled c1: the cast is not connected")
        ]

    @staticmethod
    def test_a_cancel_for_a_cast_that_ended_goes_nowhere():
        routed: list[Routed] = []
        hub = Hub(on_routed=routed.append)
        hub.apply(_hello(wired=True))
        hub.apply(CastGoodbye(cast_id="c1", status="ok"))
        peer = _Surface()
        hub.open_cast("c1", peer)

        hub.cancel(_Surface(), CastCancelRequested(cast_id="c1"))

        assert not peer.sent
        assert routed[-1] == Routed(
            kind="cast_cancel_requested",
            cast_id="c1",
            action="dropped",
            reason="no such running cast",
        )

    # A cast that reattached is on its new connection before the old one has
    # finished closing.
    @staticmethod
    def test_the_old_connection_closing_keeps_the_new_one():
        hub = Hub()
        old, new = _Surface(), _Surface()
        hub.open_cast("c1", old)
        hub.open_cast("c1", new)

        hub.close_cast("c1", old)

        assert hub.tell("c1", CastQueued(cast_id="c1"))
        assert new.sent == [CastQueued(cast_id="c1")]

    @staticmethod
    def test_a_closed_connection_is_told_nothing():
        hub = Hub()
        peer = _Surface()
        hub.open_cast("c1", peer)

        hub.close_cast("c1", peer)

        assert not hub.tell("c1", CastQueued(cast_id="c1"))
        assert not peer.sent

    @staticmethod
    def test_a_peer_that_has_gone_is_told_nothing_more():
        hub = Hub()
        gone = _Gone()
        hub.open_cast("c1", gone)

        assert not hub.tell("c1", CastQueued(cast_id="c1"))
        assert not hub.tell("c1", CastQueued(cast_id="c1"))
        assert len(gone.tried) == 1

    @staticmethod
    def test_a_hub_alone_starts_nothing():
        surface = _Surface()

        Hub().request(
            surface, CastRequested(project_root="/proj", ritual="nap", components={})
        )

        assert surface.sent == [CastRefused(reason="this daemon starts no casts")]

    @staticmethod
    def test_a_slot_message_is_the_circle_s_not_the_hub_s():
        routed: list[Routed] = []
        hub = Hub(on_routed=routed.append)
        hub.apply(_hello())

        hub.apply(CodingSlotRequested(cast_id="c1", request_id="s1"))

        assert routed[-1].reason == "coding slots are the circle's"


def _claim() -> DecideClaimed:
    return DecideClaimed(cast_id="c1", request_id="q1", claim_id="k1")


def _release() -> DecideReleased:
    return DecideReleased(cast_id="c1", request_id="q1")


def _yes() -> DecideResolved:
    return DecideResolved(cast_id="c1", request_id="q1", answer="yes")


class TestClaims:
    @staticmethod
    def test_an_unclaimed_prompt_of_a_hand_cast_takes_any_surface_s_answer():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_asked())
        peer = _Surface()
        hub.open_cast("c1", peer)

        hub.answer(_Surface(), _yes())

        assert peer.sent == [_yes()]

    @staticmethod
    def test_a_claim_reaches_the_cast_and_every_surface_and_the_claimer_answers():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_asked())
        peer, window, other = _Surface(), _Surface(), _Surface()
        hub.open_cast("c1", peer)
        hub.attach_surface(other)
        other.sent.clear()

        hub.claim(window, _claim())
        hub.answer(window, _yes())

        assert peer.sent == [_claim(), _yes()]
        assert other.sent == [_claim()]
        assert hub.casts["c1"].waiting["q1"].claim_id == "k1"

    @staticmethod
    def test_a_claimed_prompt_refuses_everybody_else_s_answer():
        routed: list[Routed] = []
        hub = Hub(on_routed=routed.append)
        hub.apply(_hello(wired=True))
        hub.apply(_asked())
        peer = _Surface()
        hub.open_cast("c1", peer)
        hub.claim(_Surface(), _claim())

        hub.answer(_Surface(), _yes())

        assert peer.sent == [_claim()]
        assert routed[-1].reason == "another surface has claimed the prompt"

    @staticmethod
    def test_a_claim_or_a_release_on_no_open_prompt_is_dropped():
        routed: list[Routed] = []
        hub = Hub(on_routed=routed.append)
        hub.apply(_hello())

        hub.claim(_Surface(), _claim())
        hub.release(_Surface(), _release())

        assert [(route.kind, route.reason) for route in routed[-2:]] == [
            ("decide_claimed", "no such prompt"),
            ("decide_released", "no such prompt"),
        ]

    @staticmethod
    def test_a_release_by_a_surface_that_does_not_hold_the_claim_is_dropped():
        routed: list[Routed] = []
        hub = Hub(on_routed=routed.append)
        hub.apply(_hello())
        hub.apply(_asked())
        peer = _Surface()
        hub.open_cast("c1", peer)
        hub.claim(_Surface(), _claim())

        hub.release(_Surface(), _release())

        assert hub.casts["c1"].waiting["q1"].claim_id == "k1"
        assert peer.sent == [_claim()]
        assert routed[-1].reason == "the claim is not this surface's"

    @staticmethod
    def test_the_claimer_leaving_lets_go_of_its_claims_and_says_so():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_asked())
        peer, window, other = _Surface(), _Surface(), _Surface()
        hub.open_cast("c1", peer)
        hub.attach_surface(window)
        hub.attach_surface(other)
        hub.claim(window, _claim())
        other.sent.clear()

        hub.detach_surface(window)

        assert hub.casts["c1"].waiting["q1"].claim_id is None
        assert peer.sent == [_claim(), _release()]
        assert other.sent == [_release()]

    @staticmethod
    def test_another_surface_leaving_keeps_the_claim():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_asked())
        peer, window = _Surface(), _Surface()
        hub.open_cast("c1", peer)
        hub.claim(window, _claim())

        hub.detach_surface(_Surface())

        assert hub.casts["c1"].waiting["q1"].claim_id == "k1"
        assert peer.sent == [_claim()]

    @staticmethod
    def test_a_claimer_its_own_claim_finds_gone_lets_go_after_the_claim():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_asked())
        peer, window, later = _Surface(), _Closes(), _Surface()
        hub.open_cast("c1", peer)
        hub.attach_surface(window)
        hub.attach_surface(later)
        later.sent.clear()
        window.closed = True

        hub.claim(window, _claim())

        assert hub.casts["c1"].waiting["q1"].claim_id is None
        assert peer.sent == [_claim(), _release()]
        assert later.sent == [_claim(), _release()]

    @staticmethod
    def test_another_cast_closing_the_same_request_id_keeps_the_claim():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_asked())
        hub.apply(_hello("c2"))
        hub.apply(
            DecideRequested(cast_id="c2", rite_id="r1", request_id="q1", prompt="ok?")
        )
        peer, window = _Surface(), _Surface()
        hub.open_cast("c1", peer)
        hub.claim(window, _claim())

        hub.apply(DecideResolved(cast_id="c2", request_id="q1", answer="yes"))
        hub.detach_surface(window)

        assert hub.casts["c1"].waiting["q1"].claim_id is None
        assert peer.sent == [_claim(), _release()]

    @staticmethod
    def test_a_claim_ends_with_its_prompt_and_is_not_let_go_after():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_asked())
        peer, window = _Surface(), _Surface()
        hub.open_cast("c1", peer)
        hub.claim(window, _claim())

        hub.apply(_yes())
        hub.detach_surface(window)

        assert not hub.casts["c1"].waiting
        assert peer.sent == [_claim()]

    # The replay asks the prompt again, unclaimed: the window that held it has
    # to claim it afresh, and leaving no longer lets go of the old claim.
    @staticmethod
    def test_a_replay_ends_the_claim_on_a_prompt_it_asks_again():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_asked())
        peer, window = _Surface(), _Surface()
        hub.open_cast("c1", peer)
        hub.claim(window, _claim())

        hub.apply(GrimoireBegin(cast_id="c1"))
        hub.apply(_asked())
        hub.detach_surface(window)

        assert hub.casts["c1"].waiting["q1"].claim_id is None
        assert peer.sent == [_claim()]

    @staticmethod
    def test_a_claim_made_before_its_prompt_holds_nothing():
        hub = Hub()
        hub.apply(_hello())
        peer = _Surface()
        hub.open_cast("c1", peer)
        hub.claim(_Surface(), _claim())
        hub.apply(_asked())

        hub.answer(_Surface(), _yes())

        assert peer.sent == [_yes()]

    @staticmethod
    def test_a_claim_applied_on_no_open_prompt_is_dropped():
        routed: list[Routed] = []
        hub = Hub(on_routed=routed.append)
        hub.apply(_hello())
        peer = _Surface()
        hub.open_cast("c1", peer)

        hub.apply(_claim())

        assert "q1" not in hub.casts["c1"].waiting
        assert not peer.sent
        assert routed[-1].reason == "no such prompt"

    @staticmethod
    def test_a_late_surface_hears_the_claim_after_the_prompt():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_asked())
        hub.claim(_Surface(), _claim())
        late = _Surface()

        hub.attach_surface(late)

        assert late.sent[2:5] == [_asked(), _claim(), GrimoireEnd(cast_id="c1")]

    @staticmethod
    def test_the_claimer_lets_go_by_saying_so():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_asked())
        peer, window = _Surface(), _Surface()
        hub.open_cast("c1", peer)
        hub.claim(window, _claim())

        hub.release(window, _release())

        assert hub.casts["c1"].waiting["q1"].claim_id is None
        assert peer.sent == [_claim(), _release()]


def _cut(*events: WireMessage) -> Iterator[WireMessage]:
    yield from events
    message = "line 3: cut mid-frame"
    raise ValueError(message)


class TestReplayed:
    @staticmethod
    def test_the_events_of_a_cast_come_back_as_its_view():
        view, cut = replayed("c1", [_hello(), CastGoodbye(cast_id="c1", status="ok")])

        assert view is not None
        assert view.status == "ok"
        assert cut is None

    @staticmethod
    def test_a_log_cut_mid_frame_keeps_what_landed_and_says_why():
        view, cut = replayed("c1", _cut(_hello()))

        assert view is not None
        assert view.hello.cast_id == "c1"
        assert view.status == "running"
        assert cut == "line 3: cut mid-frame"

    @staticmethod
    def test_an_event_that_is_not_a_casts_own_is_passed_over():
        view, cut = replayed(
            "c1",
            [
                _hello(),
                CastCancelRequested(cast_id="c1"),
                CastGoodbye(cast_id="c1", status="ok"),
            ],
        )

        assert view is not None
        assert view.status == "ok"
        assert cut is None

    @staticmethod
    def test_events_with_no_cast_of_that_id_come_back_as_no_view():
        view, cut = replayed("c2", [_hello()])

        assert view is None
        assert cut is None


def _ended_casts(
    hub: Hub, *cast_ids: str, status: Literal["ok", "error", "disconnected"] = "ok"
) -> None:
    for cast_id in cast_ids:
        hub.apply(_hello(cast_id))
        hub.apply(CastGoodbye(cast_id=cast_id, status=status))


class TestForgetting:
    @staticmethod
    def test_the_oldest_ended_casts_past_the_number_kept_are_forgotten_and_said():
        seen: list[Routed] = []
        hub = Hub(on_routed=seen.append, kept=2)
        hub.apply(_hello("live"))

        _ended_casts(hub, "c1", "c2", "c3")
        surface = _Surface()
        hub.attach_surface(surface)

        assert list(hub.casts) == ["live", "c2", "c3"]
        assert {message.cast_id for message in surface.sent} == {"live", "c2", "c3"}
        assert (
            Routed(
                kind="cast_goodbye",
                cast_id="c1",
                action="forgotten",
                reason="more ended casts than the number kept",
            )
            in seen
        )

    @staticmethod
    def test_marking_a_failure_seen_forgets_the_casts_past_the_number_kept():
        hub = Hub(kept=1)
        _ended_casts(hub, "failed", status="error")
        _ended_casts(hub, "c1", "c2")

        hub.mark(CastSeen(cast_id="failed"))

        assert list(hub.casts) == ["c2"]

    @staticmethod
    def test_freeing_a_blocked_tree_forgets_the_casts_past_the_number_kept():
        hub = Hub(kept=1)
        _ended_casts(hub, "c1")
        hub.apply(TreeBlocked(cast_id="c1", path="/tree", reason="dirty"))
        _ended_casts(hub, "c2", "c3")

        hub.apply(TreeFreed(cast_id="c1", path="/tree"))

        assert list(hub.casts) == ["c3"]

    @staticmethod
    def test_a_cast_another_still_awaits_stays_until_the_await_ends():
        hub = Hub(kept=1)
        hub.apply(_hello("parent"))
        hub.apply(AwaitRequested(cast_id="parent", request_id="w1", child="child"))
        _ended_casts(hub, "child", "other")

        held = list(hub.casts)
        hub.apply(
            AwaitEnded(cast_id="parent", request_id="w1", child="child", status="ok")
        )

        assert held == ["parent", "child", "other"]
        assert list(hub.casts) == ["parent", "other"]

    @staticmethod
    def test_a_failure_stays_until_it_is_marked_seen():
        hub = Hub(kept=1)
        _ended_casts(hub, "failed", status="error")
        _ended_casts(hub, "c1", "c2")
        held = list(hub.casts)

        hub.mark(CastSeen(cast_id="failed"))
        _ended_casts(hub, "c3")

        assert held == ["failed", "c2"]
        assert list(hub.casts) == ["c3"]

    @staticmethod
    def test_a_disconnected_cast_marked_seen_is_forgotten():
        hub = Hub(kept=1)
        _ended_casts(hub, "lost", status="disconnected")
        hub.mark(CastSeen(cast_id="lost"))

        _ended_casts(hub, "c1")

        assert list(hub.casts) == ["c1"]

    @staticmethod
    def test_a_cast_that_left_a_tree_blocked_stays():
        hub = Hub(kept=1)
        _ended_casts(hub, "c1")
        hub.apply(TreeBlocked(cast_id="c1", path="/tree", reason="dirty"))

        _ended_casts(hub, "c2", "c3")

        assert list(hub.casts) == ["c1", "c3"]

    @staticmethod
    def test_a_held_cast_stays_until_the_ending_after_it_is_let_go():
        holding = {"c1"}
        hub = Hub(kept=1, held=lambda: holding)
        _ended_casts(hub, "c1", "c2", "c3")
        held = list(hub.casts)
        holding.clear()

        _ended_casts(hub, "c4")

        assert held == ["c1", "c3"]
        assert list(hub.casts) == ["c4"]

    @staticmethod
    def test_a_cast_whose_ending_the_journal_lost_stays():
        def full_disk(message: CastMessage) -> None:
            if message == CastGoodbye(cast_id="c1", status="ok"):
                raise EndingLostError(28, "No space left on device")

        hub = Hub(on_journal=full_disk, kept=1)

        _ended_casts(hub, "c1", "c2", "c3")

        assert list(hub.casts) == ["c1", "c3"]

    @staticmethod
    def test_a_cast_whose_record_says_how_it_ended_is_forgotten_past_a_failed_log():
        def full_disk(message: CastMessage) -> None:
            if message == CastGoodbye(cast_id="c1", status="ok"):
                raise OSError(28, "No space left on device")

        hub = Hub(on_journal=full_disk, kept=1)

        _ended_casts(hub, "c1", "c2", "c3")

        assert list(hub.casts) == ["c3"]

    @staticmethod
    def test_a_cast_that_says_hello_again_and_ends_journaled_is_forgotten():
        failing = iter([True])

        def full_disk(message: CastMessage) -> None:
            if isinstance(message, CastGoodbye) and next(failing, False):
                raise EndingLostError(28, "No space left on device")

        hub = Hub(on_journal=full_disk, kept=1)
        _ended_casts(hub, "c1")

        _ended_casts(hub, "c1", "c2")

        assert list(hub.casts) == ["c2"]

    @staticmethod
    def test_a_hub_told_no_number_keeps_every_cast():
        hub = Hub()

        _ended_casts(hub, "c1", "c2", "c3")

        assert list(hub.casts) == ["c1", "c2", "c3"]


class TestSeen:
    @staticmethod
    def test_a_failed_cast_marked_seen_is_said_to_every_surface_and_not_journaled():
        journaled: list[WireMessage] = []
        hub = Hub(on_journal=journaled.append)
        hub.apply(_hello())
        hub.apply(CastGoodbye(cast_id="c1", status="error", detail="why"))
        surface = _Surface()
        hub.attach_surface(surface)
        heard = len(surface.sent)
        recorded = list(journaled)

        reply = hub.mark(CastSeen(cast_id="c1"))

        marked = CastGoodbye(cast_id="c1", status="error", detail="why", seen=True)
        assert reply == marked
        assert surface.sent[heard:] == [marked]
        assert hub.casts["c1"].seen
        assert journaled == recorded

    @staticmethod
    def test_the_mark_is_taken_back():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(CastGoodbye(cast_id="c1", status="disconnected"))
        hub.mark(CastSeen(cast_id="c1"))

        reply = hub.mark(CastSeen(cast_id="c1", seen=False))

        assert reply == CastGoodbye(cast_id="c1", status="disconnected")
        assert not hub.casts["c1"].seen

    @staticmethod
    def test_a_surface_arriving_late_and_one_hearing_the_goodbye_learn_the_mark():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(CastGoodbye(cast_id="c1", status="error"))
        hub.mark(CastSeen(cast_id="c1"))
        late, window = _Surface(), Hub()

        hub.attach_surface(late)
        for message in late.sent:
            assert isinstance(message, CastMessage)
            window.apply(message)

        assert late.sent[-1] == CastGoodbye(cast_id="c1", status="error", seen=True)
        assert window.casts["c1"].seen

    @staticmethod
    @pytest.mark.parametrize("cast_id", ["c1", "nobody"])
    def test_a_cast_that_did_not_fail_is_refused_and_says_why(cast_id: str):
        routed: list[Routed] = []
        hub = Hub(on_routed=routed.append)
        hub.apply(_hello())
        hub.apply(CastGoodbye(cast_id="c1", status="ok"))
        surface = _Surface()
        hub.attach_surface(surface)
        heard = len(surface.sent)

        reply = hub.mark(CastSeen(cast_id=cast_id))

        assert reply == CastRefused(reason=f"not marked {cast_id}: no such failed cast")
        assert len(surface.sent) == heard
        assert routed[-1] == Routed(
            kind="cast_seen",
            cast_id=cast_id,
            action="dropped",
            reason="no such failed cast",
        )


class TestVigils:
    @staticmethod
    def test_a_window_s_hub_keeps_no_vigils_to_pause():
        assert Hub().vigils(VigilsRequested(pause=True)) == VigilsState(paused=False)


class TestRecalled:
    @staticmethod
    def test_a_failed_cast_reads_back_ended_seen_with_its_rites():
        record = RunRecord(hello=_hello(), status="error", detail="exit 2")
        events = [_hello(), _started(), CastGoodbye(cast_id="c1", status="error")]

        [view], cut = recalled([record], {"c1": events}.__getitem__)

        assert not cut
        assert list(view.rites) == ["r1"]
        assert view.ended == CastGoodbye(
            cast_id="c1", status="error", detail="exit 2", seen=True
        )
        assert view.status == "error"

    @staticmethod
    def test_a_log_cut_before_its_goodbye_ends_as_its_record_says():
        record = RunRecord(hello=_hello(), status="ok", result={"merged": 3})

        [view], cut = recalled([record], lambda _: _cut(_hello(), _started()))

        assert cut == ["c1"]
        assert list(view.rites) == ["r1"]
        assert view.ended == CastGoodbye(
            cast_id="c1", status="ok", result={"merged": 3}, seen=True
        )

    @staticmethod
    def test_a_log_that_stops_before_its_goodbye_without_an_error_is_cut():
        record = RunRecord(hello=_hello(), status="ok")

        _, cut = recalled([record], lambda _: [_hello(), _started()])

        assert cut == ["c1"]

    @staticmethod
    def test_a_log_the_record_says_has_a_gap_is_cut():
        record = RunRecord(hello=_hello(), status="ok", gapped=True)
        events = [_hello(), CastGoodbye(cast_id="c1", status="ok")]

        _, cut = recalled([record], lambda _: events)

        assert cut == ["c1"]

    @staticmethod
    def test_a_record_with_no_log_is_still_a_cast():
        record = RunRecord(hello=_hello(), status="disconnected")

        [view], _ = recalled([record], lambda _: [])

        assert view.hello == _hello()
        assert view.status == "disconnected"

    @staticmethod
    @pytest.mark.parametrize("status", ["queued", "running"])
    def test_a_cast_with_no_end_on_its_record_is_the_daemons(status: CastStatus):
        record = RunRecord(hello=_hello(), status=status)

        assert recalled([record], lambda _: [_hello()]) == ([], [])

    @staticmethod
    def test_a_cast_listed_after_a_running_one_is_still_recalled():
        running = RunRecord(hello=_hello(), status="running")
        ended = RunRecord(hello=_hello(), status="ok")

        [view], _ = recalled([running, ended], lambda _: [_hello()])

        assert view.status == "ok"


class TestRecall:
    @staticmethod
    def test_a_recalled_cast_is_held():
        hub = Hub()
        [view], _ = recalled(
            [RunRecord(hello=_hello(), status="ok")], lambda _: [_hello()]
        )

        hub.recall(view)

        assert hub.casts == {"c1": view}

    @staticmethod
    def test_a_cast_the_hub_holds_stands():
        hub = Hub()
        hub.apply(_hello())
        hub.apply(_started())
        [view], _ = recalled(
            [RunRecord(hello=_hello(), status="ok")], lambda _: [_hello()]
        )

        hub.recall(view)

        assert hub.casts["c1"].ended is None
        assert list(hub.casts["c1"].rites) == ["r1"]
