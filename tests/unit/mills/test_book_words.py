from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest

from tests.unit.mills.conftest import NOW, add_rite, ask, backdate, cast_view
from vekna.mills.book.words import (
    began,
    carried,
    clipped,
    clock,
    counted,
    elapsed,
    ended,
    ended_at,
    given,
    innermost,
    labelled,
    live,
    printable,
    tallied,
    top_prompt,
    word,
)
from vekna.pacts.casts import UnreadCast, Word
from vekna.wire import AwaitRequested, CastStatus

_BEGAN = datetime(2026, 1, 1, tzinfo=UTC)


def _began_view(status: CastStatus):
    return cast_view(status=status, age=NOW - _BEGAN)


@pytest.mark.usefixtures("_tokyo")
class TestBegan:
    # `_BEGAN` is 09:00 on Jan 01 in Tokyo, 15 hours before the day turns there.
    @staticmethod
    @pytest.mark.parametrize(
        ("since", "said"),
        [
            (timedelta(seconds=30), "09:00"),
            (timedelta(hours=14, minutes=59), "09:00"),
            (timedelta(hours=15), "Jan 01 09:00"),
            (timedelta(days=40), "Jan 01 09:00"),
        ],
    )
    def test_an_ended_cast_says_when_it_began_by_the_readers_clock(
        since: timedelta, said: str
    ):
        assert began(_began_view("ok"), _BEGAN + since) == said

    @staticmethod
    def test_a_live_cast_is_now_however_long_it_has_run():
        assert began(_began_view("running"), _BEGAN + timedelta(days=3)) == "@now"


class TestPrintable:
    @staticmethod
    def test_an_escape_sequence_goes_and_a_stray_control_character_is_shown():
        said = "\x1b[31mred\x1b[0m \x1b]8;;http://x\x1b\\link\x07 bell\x07 csi\x9b2K"

        assert printable(said) == "red link� bell� csi�2K"

    @staticmethod
    def test_an_unterminated_sequence_does_not_swallow_the_next_line():
        assert printable("one \x1b]0;title\ntwo") == "one \ntwo"


class TestLive:
    @staticmethod
    def test_a_queued_or_running_cast_is_live():
        statuses: tuple[CastStatus, ...] = (
            "queued",
            "running",
            "ok",
            "error",
            "disconnected",
        )

        said = [live(cast_view(status=status)) for status in statuses]

        assert said == [True, True, False, False, False]


class TestTopPrompt:
    @staticmethod
    def test_the_oldest_open_prompt_is_on_top():
        view = cast_view()
        oldest = ask(view, "q1")
        ask(view, "q2")

        assert top_prompt(view) is oldest

    @staticmethod
    def test_no_open_prompt_is_none():
        assert top_prompt(cast_view()) is None


class TestInnermost:
    @staticmethod
    def test_the_last_running_rite_of_any_category():
        view = cast_view()
        add_rite(view, "r1")
        last = add_rite(view, "r2", category="medium")
        add_rite(view, "r3", status="ok")

        assert innermost(view) is last

    @staticmethod
    def test_the_last_running_rite_of_one_category():
        view = cast_view()
        step = add_rite(view, "r1")
        add_rite(view, "r2", category="medium")

        assert innermost(view, "step") is step

    @staticmethod
    def test_nothing_running_is_none():
        view = cast_view()
        add_rite(view, "r1", status="ok")

        assert innermost(view) is None


class TestGiven:
    @staticmethod
    def test_a_summary_follows_the_name_made_printable():
        rite = add_rite(cast_view(), "r1")
        rite.started.summary = "\x1b[31mls"

        assert given(rite) == "  ls"

    @staticmethod
    def test_no_summary_says_nothing():
        assert not given(add_rite(cast_view(), "r1"))


class TestClipped:
    @staticmethod
    @pytest.mark.parametrize(
        ("text", "said"),
        [("abcd", "abcd"), ("abcde", "abc…"), ("ab\ncdefgh", "ab"), ("", "")],
    )
    def test_the_first_line_cut_to_the_width(text: str, said: str):
        assert clipped(text, 4) == said


class TestWord:
    @staticmethod
    @pytest.mark.parametrize(
        ("status", "said"),
        [
            ("queued", "queued"),
            ("running", "running"),
            ("ok", "done"),
            ("error", "failed"),
            ("disconnected", "aborted"),
        ],
    )
    def test_a_status_has_its_word(status: CastStatus, said: Word):
        assert word(cast_view(status=status)) == said

    @staticmethod
    def test_an_open_prompt_waits_even_on_an_ended_cast():
        view = cast_view(status="ok")
        ask(view, "q1")

        assert word(view) == "waiting"

    @staticmethod
    @pytest.mark.parametrize(
        ("status", "said"), [("running", "on child"), ("queued", "queued")]
    )
    def test_only_a_running_cast_is_on_a_child(status: CastStatus, said: Word):
        view = cast_view(status=status)
        view.on_children["a1"] = AwaitRequested(
            cast_id="c1", request_id="a1", child="c2"
        )

        assert word(view) == said

    @staticmethod
    def test_a_cast_going_on_past_a_failed_step_is_recovering():
        view = cast_view()
        add_rite(view, "r1", status="ok")
        add_rite(view, "r2", status="error")
        add_rite(view, "r3")
        add_rite(view, "r4", category="medium", status="ok")

        assert word(view) == "recovering"

    @staticmethod
    def test_a_step_that_succeeded_after_the_failure_ends_the_recovery():
        view = cast_view()
        add_rite(view, "r1", status="error")
        add_rite(view, "r2", status="ok")

        assert word(view) == "running"

    @staticmethod
    def test_a_failed_medium_is_no_recovery():
        view = cast_view()
        add_rite(view, "r1", category="medium", status="error")

        assert word(view) == "running"


class TestClock:
    @staticmethod
    @pytest.mark.parametrize(
        ("seconds", "said"),
        [
            (-5, "0s"),
            (0, "0s"),
            (59.9, "59s"),
            (60, "1m00s"),
            (3599, "59m59s"),
            (3600, "1h00m"),
            (7325, "2h02m"),
        ],
    )
    def test_seconds_are_said_in_the_two_largest_units(seconds: float, said: str):
        assert clock(seconds) == said


class TestEnded:
    @staticmethod
    def test_a_cast_ended_when_its_last_rite_finished():
        view = cast_view(status="ok")
        add_rite(view, "r1", status="ok")
        backdate(add_rite(view, "r2", status="ok"), timedelta(minutes=3))
        add_rite(view, "r3")
        last = NOW - timedelta(minutes=1)

        assert (ended_at(view), ended(view)) == (last, last)

    @staticmethod
    def test_with_no_finished_rite_it_ended_when_it_began():
        view = cast_view(status="ok")

        assert (ended_at(view), ended(view)) == (None, view.hello.started_at)

    @staticmethod
    def test_a_cast_held_without_its_rites_ended_when_it_says_its_last_one_finished():
        view = UnreadCast(hello=cast_view().hello, status="ok", last_finished=NOW)

        assert (ended_at(view), ended(view)) == (NOW, NOW)


class TestElapsed:
    @staticmethod
    def test_a_live_cast_counts_to_now():
        assert elapsed(cast_view(), NOW) == "5m00s"

    @staticmethod
    def test_an_ended_cast_stops_at_its_last_rite():
        view = cast_view(status="ok")
        add_rite(view, "r1", status="ok")

        assert elapsed(view, NOW) == "4m00s"

    @staticmethod
    def test_an_ended_cast_with_nothing_dated_says_a_dash():
        assert elapsed(cast_view(status="ok"), NOW) == "—"


class TestTallies:
    @staticmethod
    def test_states_are_said_in_one_order_without_the_empty_ones():
        states: Counter[Word] = Counter({"failed": 1, "running": 2})

        assert tallied(states) == [(2, "running"), (1, "failed")]

    @staticmethod
    def test_casts_are_counted_by_their_word():
        casts = [
            cast_view("c1", status="ok"),
            cast_view("c2"),
            cast_view("c3", status="ok"),
        ]

        assert counted(casts) == "1 running · 2 done"


class TestLabels:
    @staticmethod
    def test_a_cast_is_labelled_by_ritual_and_short_id():
        assert labelled(cast_view("aaaaaaaabb").hello) == "nap aaaaaaaa"

    @staticmethod
    def test_a_cast_of_its_own_carries_nothing():
        assert not carried(cast_view().hello)

    @staticmethod
    def test_where_a_cast_came_from_is_said_in_order():
        hello = cast_view().hello.model_copy(
            update={
                "resumed_from": "aaaaaaaaaa",
                "enqueued_by": "bbbbbbbbbb",
                "vigil": "nightly",
            }
        )

        assert carried(hello) == "  ↳ aaaaaaaa  queued by bbbbbbbb  vigil nightly"
