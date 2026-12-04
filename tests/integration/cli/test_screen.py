import re
from datetime import UTC, datetime, timedelta
from typing import Literal

import pytest

from vekna.gates.cli.screen import LineView, ordered
from vekna.mills.book import words
from vekna.pacts.casts import CastView, DamagedRun, Prompt, RiteStatus, RiteView
from vekna.wire import (
    AwaitRequested,
    CastGoodbye,
    CastHello,
    DecideRequested,
    RiteFinished,
    RiteStarted,
    RunRecord,
)

_WHEN = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
_LINES = LineView(words=words)
_WIDE_TERMINAL = 120
# How long a rite in these tests takes, once it is finished at all.
_TOOK = 5
_MANY = 15


def _hello() -> CastHello:
    return CastHello(
        cast_id="c1abcdef99",
        project_root="/proj",
        project="/proj/.git",
        ritual="fix_demo",
        components={},
        started_at=_WHEN,
    )


def _rite(rite_id: str, *, parent_id: str | None) -> RiteView:
    return RiteView(
        started=RiteStarted(
            cast_id="c1abcdef99",
            rite_id=rite_id,
            parent_id=parent_id,
            name=f"rite-{rite_id}",
            category="step",
            started_at=_WHEN,
        )
    )


def _running(ritual: str, *, ago: int) -> CastView:
    return CastView(
        hello=CastHello(
            cast_id=ritual,
            project_root="/proj",
            project="/proj/.git",
            ritual=ritual,
            components={},
            started_at=_WHEN - timedelta(seconds=ago),
        )
    )


# The rite's name is its id too: a cast in a test has one rite per name, and
# every assertion here is about a name.
def _add(
    view: CastView, name: str, *, ago: int, category: Literal["step", "medium"]
) -> RiteView:
    rite = RiteView(
        started=RiteStarted(
            cast_id=view.hello.cast_id,
            rite_id=name,
            parent_id=None,
            name=name,
            category=category,
            started_at=_WHEN - timedelta(seconds=ago),
        )
    )
    view.rites[name] = rite
    return rite


def _end(rite: RiteView, *, status: RiteStatus, error: str | None = None) -> None:
    if status != "running":
        rite.finished = RiteFinished(
            cast_id=rite.started.cast_id,
            rite_id=rite.started.rite_id,
            status=status,
            error=error,
            finished_at=rite.started.started_at + timedelta(seconds=_TOOK),
        )


def _step(
    view: CastView,
    name: str,
    *,
    ago: int,
    status: RiteStatus = "running",
    error: str | None = None,
) -> None:
    _end(_add(view, name, ago=ago, category="step"), status=status, error=error)


def _medium(
    view: CastView, name: str, *, ago: int, status: RiteStatus = "running"
) -> None:
    _end(_add(view, name, ago=ago, category="medium"), status=status)


# The listed casts, without the header, the blank lines and the key hints: a
# row is the only thing on the page that opens with the number typed to reach
# it.
_ROW = re.compile(r"^\s*\d+\s+\S")


def _rows(painted: str) -> list[str]:
    return [line for line in painted.splitlines() if _ROW.match(line)]


def _row(painted: str, ritual: str) -> str:
    return next(line for line in _rows(painted) if ritual in line)


class TestListing:
    # The journal records UTC, and an operator reading a bare wall clock in
    # another zone has nothing on screen to tell them so.
    @staticmethod
    @pytest.mark.usefixtures("_tokyo")
    def test_the_time_is_the_readers_own():
        line = _LINES.listing([RunRecord(hello=_hello())])

        assert "2026-01-01 21:00" in line

    @staticmethod
    def test_nothing_recorded_says_so():
        assert _LINES.listing([]) == "no casts recorded\n"

    # Two rows of the same ritual in the same project, minutes apart, are one
    # piece of work carried on — and nothing said so before.
    @staticmethod
    def test_a_resumed_cast_names_the_one_it_carries_on_from():
        carried = _hello()
        carried.cast_id = "c2beef0011"
        carried.resumed_from = "c1abcdef99"

        line = _LINES.listing([RunRecord(hello=carried)])

        assert "↳ c1abcdef" in line

    @staticmethod
    def test_a_first_cast_carries_on_from_nothing():
        assert "↳" not in _LINES.listing([RunRecord(hello=_hello())])

    # A run the daemon could not write part of is still resumable and still
    # listed, and this is the only place an operator learns it lost something.
    @staticmethod
    def test_a_run_that_lost_part_of_its_log_says_so():
        assert "◌ gap" in _LINES.listing([RunRecord(hello=_hello(), gapped=True)])

    @staticmethod
    def test_an_intact_run_says_nothing_about_gaps():
        assert "◌" not in _LINES.listing([RunRecord(hello=_hello())])

    # A run whose record is gone is still a row — its id is what the operator
    # has to go on, and its directory's time is the only time it has.
    @staticmethod
    @pytest.mark.usefixtures("_tokyo")
    def test_a_damaged_run_is_a_row_with_only_its_id():
        line = _LINES.listing([DamagedRun(cast_id="c1abcdef99", seen_at=_WHEN)])

        assert line == "c1abcdef  ?  damaged           2026-01-01 21:00\n"


class TestTheList:
    # The reason to look at the view at all: which of the six casts running
    # needs a human, and which is quietly stuck.
    @staticmethod
    def test_a_cast_says_how_long_how_far_and_what_now():
        view = _running("merge_ready", ago=252)
        _step(view, "prepare", ago=250, status="ok")
        _step(view, "gates", ago=180, status="ok")
        _step(view, "land", ago=62)
        _medium(view, "coding", ago=61)

        row = _row(
            _LINES.paint(listed=[view], focus=None, project=None, now=_WHEN),
            "merge_ready",
        )

        assert "running" in row
        assert "4m12s" in row
        assert "land · coding" in row
        assert "  2  " in row  # two steps finished, `land` is still going
        assert "1m02s" in row  # and it has been going that long

    # A cast blocked on a person is the whole reason to have the view up.
    @staticmethod
    def test_a_waiting_cast_sorts_above_a_busy_one_and_shows_the_question():
        busy = _running("merge_ready", ago=90)
        asking = _running("triage", ago=30)
        asking.waiting["q1"] = Prompt(
            request=DecideRequested(
                cast_id="triage", request_id="q1", prompt="merge #74 now?"
            )
        )

        listed = _rows(
            _LINES.paint(
                listed=ordered([busy, asking]), focus=None, project=None, now=_WHEN
            )
        )

        assert "triage" in listed[0]
        assert "waiting" in listed[0]
        assert "merge #74 now?" in listed[0]
        assert "merge_ready" in listed[1]

    # It holds no slot, and what it is blocked on is another cast's row.
    @staticmethod
    def test_an_awaiting_cast_says_which_cast_it_awaits():
        sweep = _running("sweep", ago=30)
        sweep.on_children["w1"] = AwaitRequested(
            cast_id="sweep", request_id="w1", child="c9abcdef99"
        )

        row = _row(
            _LINES.paint(listed=[sweep], focus=None, project=None, now=_WHEN), "sweep"
        )

        assert "on child" in row
        assert "on c9abcdef" in row

    # An aborted cast is the one worth carrying on with, and the id is what
    # carries it on — so the row is the command, not a status to go look up.
    @staticmethod
    def test_an_aborted_cast_shows_how_to_carry_it_on():
        view = _running("fix_demo", ago=764)
        view.status = "disconnected"
        _step(view, "compose", ago=760, status="ok")

        row = _row(
            _LINES.paint(listed=[view], focus=None, project=None, now=_WHEN), "fix_demo"
        )

        assert "aborted" in row
        assert "vekna cast --continue fix_demo" in row

    @staticmethod
    def test_a_cast_past_a_failed_step_is_recovering_and_says_why():
        view = _running("fix_demo", ago=60)
        _step(view, "attempt", ago=50, status="error", error="3 tests still red")
        _step(view, "triage", ago=40)

        painted = _LINES.paint(listed=[view], focus=None, project=None, now=_WHEN)
        drilled = _LINES.paint(listed=[view], focus="fix_demo", project=None, now=_WHEN)

        assert "recovering" in _row(painted, "fix_demo")
        assert "1 recovering" in painted
        assert "✗ attempt  — 3 tests still red" in drilled

    @staticmethod
    def test_a_cut_step_is_drawn_cancelled_not_failed():
        view = _running("fix_demo", ago=60)
        _step(view, "attempt", ago=50, status="cancelled")

        drilled = _LINES.paint(listed=[view], focus="fix_demo", project=None, now=_WHEN)

        assert "⊘ attempt" in drilled

    @staticmethod
    def test_a_medium_that_reported_failure_is_drawn_failed():
        view = _running("fix_demo", ago=60)
        _medium(view, "shell", ago=50, status="reported")

        drilled = _LINES.paint(listed=[view], focus="fix_demo", project=None, now=_WHEN)

        assert "✗ shell" in drilled

    @staticmethod
    def test_a_medium_that_raised_is_drawn_failed():
        view = _running("fix_demo", ago=60)
        _medium(view, "shell", ago=50, status="error")

        drilled = _LINES.paint(listed=[view], focus="fix_demo", project=None, now=_WHEN)

        assert "✗ shell" in drilled

    @staticmethod
    def test_a_cut_medium_is_drawn_cancelled_and_a_finished_one_as_a_medium():
        view = _running("fix_demo", ago=60)
        _medium(view, "shell", ago=50, status="cancelled")
        _medium(view, "coding", ago=40, status="ok")

        drilled = _LINES.paint(listed=[view], focus="fix_demo", project=None, now=_WHEN)

        assert "⊘ shell" in drilled
        assert "↳ coding" in drilled

    # A failure the cast did not route is a failed cast, not a recovering one.
    @staticmethod
    def test_a_cast_whose_last_step_ended_well_is_running():
        view = _running("fix_demo", ago=60)
        _step(view, "attempt", ago=50, status="error")
        _step(view, "triage", ago=40, status="ok")

        row = _row(
            _LINES.paint(listed=[view], focus=None, project=None, now=_WHEN), "fix_demo"
        )

        assert "running" in row

    # The clock is the cast's, not the reader's: a cast that ended an hour ago
    # ended after however long it took, and counts no further.
    @staticmethod
    def test_a_finished_cast_stops_counting():
        view = _running("ping", ago=3600)
        _step(view, "ping_it", ago=3595, status="ok")
        view.status = "ok"

        row = _row(
            _LINES.paint(listed=[view], focus=None, project=None, now=_WHEN), "ping"
        )

        assert "done" in row
        # It began an hour ago and its one rite finished ten seconds later, so
        # that is what it took — not the hour since.
        assert "10s" in row

    # A ritual's error runs to four lines of pydantic. In the listing it would
    # reflow every column under it; the row says `failed` and drilling in says
    # why.
    @staticmethod
    def test_the_listing_carries_no_error_text_and_drilling_in_does():
        view = _running("planned", ago=30)
        view.status = "error"
        view.ended = CastGoodbye(
            cast_id="planned",
            status="error",
            detail="does not validate:\n  Invalid JSON: expected ident\n  see docs",
        )

        listed = _LINES.paint(listed=[view], focus=None, project=None, now=_WHEN)
        drilled = _LINES.paint(listed=[view], focus="planned", project=None, now=_WHEN)

        assert "failed" in _row(listed, "planned")
        assert "Invalid JSON" not in listed
        assert max(len(line) for line in listed.splitlines()) < _WIDE_TERMINAL
        assert "Invalid JSON" in drilled

    # A daemon left up for a week holds every cast it ever heard.
    @staticmethod
    def test_older_casts_collapse_into_a_count():
        ended = [_running(f"job{n}", ago=60) for n in range(_MANY)]
        for view in ended:
            view.status = "ok"

        painted = _LINES.paint(
            listed=ordered(ended), focus=None, project=None, now=_WHEN
        )

        assert "vekna — 15 done" in painted
        assert "… 3 older" in painted
        # Newest first, so the three that go are the three oldest.
        assert "job0 " not in painted
        assert "job14" in painted

    # Fifteen casts running at once is exactly when the view has to be read,
    # and none of them is the one that can be dropped for space.
    @staticmethod
    def test_no_running_cast_is_ever_dropped_for_space():
        painted = _LINES.paint(
            listed=[_running(f"job{n}", ago=60) for n in range(_MANY)],
            focus=None,
            project=None,
            now=_WHEN,
        )

        assert "… " not in painted
        assert len(_rows(painted)) == _MANY

    # A worktree's directory is named for its branch; the column names the
    # repository, as the header does.
    @staticmethod
    def test_a_worktree_cast_names_its_repository():
        view = _running("fix_demo", ago=60)
        view.hello.project_root = "/trees/feature-x"
        view.hello.project = "/code/vekna/.git"

        row = _row(
            _LINES.paint(listed=[view], focus=None, project=None, now=_WHEN), "fix_demo"
        )

        assert "vekna" in row
        assert "feature-x" not in row

    @staticmethod
    def test_nothing_running_says_where_casts_come_from():
        assert "vekna cast <ritual>" in _LINES.paint(
            listed=[], focus=None, project=None
        )


class TestControlCodes:
    @staticmethod
    @pytest.mark.parametrize("focus", [None, "fix_demo"])
    def test_none_a_ritual_wrote_in_a_rite_reaches_the_terminal(focus: str | None):
        view = _running("fix_demo", ago=60)
        _step(view, "ga\x1b[31mte", ago=30)
        view.rites["ga\x1b[31mte"].lines.append((False, "sa\x1b[31mid"))

        painted = _LINES.paint(listed=[view], focus=focus, project=None, now=_WHEN)

        assert "gate" in painted
        assert "\x1b[31m" not in painted

    @staticmethod
    def test_none_reaches_the_terminal_from_the_journal():
        view = _running("fix_demo", ago=60)
        _step(view, "ga\x1b[31mte", ago=30, status="error", error="bo\x1b[31mom")
        rite = view.rites["ga\x1b[31mte"]
        rite.started.summary = "ru\x1b[31mff"
        rite.lines.append((False, "sa\x1b[31mid"))

        read = _LINES.recorded(view)

        assert "gate  ruff  — boom" in read
        assert "── gate (error) ──\nsaid\n" in read
        assert "\x1b" not in read


class TestDrilledIn:
    # `parent_id` is whatever a peer wrote on the wire and nothing checks it for
    # loops. Walked recursively, this took the painting task down with it.
    @staticmethod
    def test_a_parent_chain_that_loops_still_paints():
        view = CastView(hello=_hello())
        view.rites["r1"] = _rite("r1", parent_id="r2")
        view.rites["r2"] = _rite("r2", parent_id="r1")

        painted = _LINES.paint(listed=[view], focus="c1abcdef99", project=None)

        assert "rite-r1" in painted
        assert "rite-r2" in painted

    @staticmethod
    def test_a_resumed_cast_names_the_one_it_carries_on_from():
        carried = _hello()
        carried.cast_id = "c2beef0011"
        carried.resumed_from = "c1abcdef99"

        painted = _LINES.paint(
            listed=[CastView(hello=carried)], focus="c2beef0011", project=None
        )

        assert "↳ c1abcdef" in painted

    @staticmethod
    def test_an_enqueued_cast_names_the_one_that_queued_it():
        child = _hello()
        child.cast_id = "c2beef0011"
        child.enqueued_by = "c1abcdef99"

        painted = _LINES.paint(
            listed=[CastView(hello=child)], focus="c2beef0011", project=None
        )

        assert "queued by c1abcdef" in painted

    @staticmethod
    def test_a_cast_a_vigil_started_names_the_vigil():
        kept = _hello()
        kept.cast_id = "c2beef0011"
        kept.vigil = "prwatch"

        painted = _LINES.paint(
            listed=[CastView(hello=kept)], focus="c2beef0011", project=None
        )

        assert "c2beef00  vigil prwatch" in painted
