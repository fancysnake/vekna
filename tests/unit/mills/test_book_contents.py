from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta

import pytest

from tests.unit.mills.conftest import NOW, add_rite, ask, backdate, cast_view
from vekna.mills.book.contents import (
    contents,
    fitted,
    folded_all,
    historic,
    rite_tree,
    walked,
)
from vekna.pacts.casts import CastView, Counts, Entry, Reading
from vekna.wire import CastGoodbye

_HOUR = timedelta(hours=1)
_READING = Reading(history_after=_HOUR)
_PROJECT = "p:/proj/.git"
_NAP = "r:/proj/.git:nap"


def _toggled(*keys: str) -> Reading:
    return replace(_READING, toggled=set(keys))


def _lines(casts: Sequence[CastView], reading: Reading = _READING) -> list[Entry]:
    return [entry for entry, _ in walked(contents(casts, reading, NOW))]


def _line(
    casts: Sequence[CastView], key: str, reading: Reading = _READING
) -> Entry | None:
    return next((e for e in _lines(casts, reading) if e.key == key), None)


def _running_with_rites() -> CastView:
    view = cast_view("c1")
    add_rite(view, "r1", status="ok")
    add_rite(view, "r2")
    add_rite(view, "r3", parent="r2", category="medium")
    return view


class TestContents:
    @staticmethod
    def test_a_running_cast_is_under_its_ritual_and_an_ended_one_under_finished():
        casts = [
            cast_view("c1", ritual="heal"),
            cast_view("c2", ritual="nap", status="ok"),
        ]

        lines = walked(contents(casts, _READING, NOW))

        assert [(entry.kind, entry.name, parent) for entry, parent in lines] == [
            ("project", "proj", None),
            ("ritual", "heal", _PROJECT),
            ("cast", "", "r:/proj/.git:heal"),
            ("finished", "finished", _PROJECT),
            ("ritual", "nap", f"f:{_PROJECT}"),
            ("cast", "", f"f:{_NAP}"),
        ]

    @staticmethod
    def test_no_casts_make_no_lines():
        assert contents([], _READING, NOW) == []

    @staticmethod
    def test_projects_and_rituals_are_by_name():
        casts = [
            cast_view("c1", project="/z/.git"),
            cast_view("c2", project="/a/.git", ritual="nap"),
            cast_view("c3", project="/a/.git", ritual="heal"),
        ]

        names = [e.name for e in _lines(casts) if e.kind in {"project", "ritual"}]

        assert names == ["a", "heal", "nap", "z", "nap"]

    @staticmethod
    def test_group_lines_hold_their_casts_newest_first_and_count_them():
        running = cast_view("c1", age=timedelta(minutes=9))
        queued = cast_view("c2", status="queued", age=timedelta(minutes=2))
        done = cast_view("c3", status="ok", age=timedelta(minutes=5))
        failed = cast_view(
            "c4", ritual="heal", status="error", age=timedelta(minutes=3)
        )

        casts = [running, done, queued, failed]
        found = {e.key: e for e in _lines(casts)}

        project = found[_PROJECT]
        assert (project.project, project.view, project.folded) == (
            "/proj/.git",
            None,
            False,
        )
        assert project.views == (queued, failed, done, running)
        assert project.counts == Counts({"running": 1, "queued": 1, "failed": 1})
        assert found[_NAP].views == (queued, running)
        assert found[_NAP].counts == Counts({"running": 1, "queued": 1})
        finished = found[f"f:{_PROJECT}"]
        assert finished.views == (failed, done)
        assert finished.counts == Counts({"failed": 1})
        assert found[f"f:{_NAP}"].views == (done,)

    @staticmethod
    def test_streaks_are_newest_first_and_one_line_stands_for_each():
        older = cast_view("c1", status="ok", age=timedelta(minutes=40))
        newer = cast_view("c2", status="ok", age=timedelta(minutes=30))
        other = cast_view("c3", status="error", age=timedelta(minutes=20))
        other.hello.components["n"] = 1

        casts = [older, other, newer]
        ritual = _line(casts, f"f:{_NAP}")

        assert ritual is not None
        assert ritual.views == (other, newer, older)
        assert [e.streak for e in ritual.children] == [(other,), (newer, older)]

    @staticmethod
    def test_casts_of_different_arguments_do_not_stand_for_each_other():
        older = cast_view("c1", status="ok", age=timedelta(minutes=40))
        newer = cast_view("c2", status="ok", age=timedelta(minutes=30))
        newer.hello.components["n"] = 1

        ritual = _line([older, newer], f"f:{_NAP}")

        assert ritual is not None
        assert [e.streak for e in ritual.children] == [(newer,), (older,)]

    @staticmethod
    @pytest.mark.parametrize("key", [_PROJECT, _NAP, f"f:{_PROJECT}", f"f:{_NAP}"])
    def test_a_toggled_group_line_is_folded(key: str):
        casts = [cast_view("c1"), cast_view("c2", status="ok")]

        line = _line(casts, key, _toggled(key))

        assert line is not None
        assert line.folded

    @staticmethod
    def test_no_line_over_a_cast_kept_open_is_folded():
        casts = [_running_with_rites()]
        reading = replace(_toggled(_PROJECT, _NAP), kept_open="c1")

        assert [(e.kind, e.folded) for e in _lines(casts, reading)] == [
            ("project", False),
            ("ritual", False),
            ("cast", False),
            ("rite", False),
            ("rite", False),
            ("rite", False),
        ]


class TestCastLine:
    @staticmethod
    def test_a_closed_running_cast_says_the_rite_it_is_on():
        view = _running_with_rites()
        on = view.rites["r3"]

        line = _line([view], "c:c1")

        assert line == Entry(
            key="c:c1",
            kind="cast",
            name="",
            counts=Counts({"running": 1}),
            view=view,
            streak=(view,),
            children=(
                Entry(key="…:c1", kind="more", name="…", counts=Counts(), view=view),
                Entry(
                    key="t:c1:r3",
                    kind="rite",
                    name="name-r3",
                    counts=Counts(),
                    view=view,
                    rite=on,
                ),
            ),
        )

    @staticmethod
    def test_a_second_rite_has_one_before_it():
        view = cast_view()
        add_rite(view, "r1", status="ok")
        add_rite(view, "r2")

        line = _line([view], "c:c1")

        assert line is not None
        assert [e.key for e in line.children] == ["…:c1", "t:c1:r2"]

    @staticmethod
    def test_a_single_rite_has_nothing_before_it():
        view = cast_view()
        add_rite(view, "r1")

        line = _line([view], "c:c1")

        assert line is not None
        assert [e.key for e in line.children] == ["t:c1:r1"]

    @staticmethod
    def test_the_rite_that_asks_is_said_over_the_innermost():
        view = _running_with_rites()
        ask(view, "q1")
        ask(view, "q2", rite_id="r1")

        line = _line([view], "c:c1")

        assert line is not None
        assert [e.key for e in line.children] == ["…:c1", "t:c1:r1"]

    @staticmethod
    @pytest.mark.parametrize(
        "reading", [_toggled("c:c1"), replace(_READING, kept_open="c1")]
    )
    def test_an_opened_cast_holds_its_whole_tree(reading: Reading):
        view = _running_with_rites()

        line = _line([view], "c:c1", reading)

        assert line is not None
        assert not line.folded
        assert line.children == tuple(rite_tree(view))

    @staticmethod
    def test_an_opened_cast_keeps_its_rite_folds():
        view = _running_with_rites()

        line = _line([view], "c:c1", _toggled("c:c1", "t:c1:r2"))

        assert line is not None
        assert [e.folded for e in line.children] == [False, True]

    @staticmethod
    def test_an_ended_cast_is_folded_over_its_rites():
        view = cast_view(status="ok")
        add_rite(view, "r1", status="ok")

        line = _line([view], "c:c1")

        assert line is not None
        assert line.folded is True
        assert line.children == tuple(rite_tree(view))

    @staticmethod
    def test_a_cast_with_no_rites_has_nothing_to_fold():
        line = _line([cast_view(status="ok")], "c:c1")

        assert line is not None
        assert line.folded is False

    @staticmethod
    def test_a_failure_seen_is_not_counted():
        seen = cast_view(status="error")
        seen.ended = CastGoodbye(cast_id="c1", status="error", seen=True)

        line = _line([seen], "c:c1")

        assert line is not None
        assert line.counts == Counts()

    @staticmethod
    def test_an_ended_cast_that_asks_is_counted_as_waiting():
        view = cast_view(status="ok", age=timedelta(days=2))
        ask(view, "q1")

        line = _line([view], "c:c1")

        assert line is not None
        assert line.counts == Counts({"waiting": 1})


class TestRiteTree:
    @staticmethod
    def test_each_rite_is_under_its_parent_in_the_order_they_began():
        view = _running_with_rites()
        add_rite(view, "r4", parent="r2")
        add_rite(view, "r5", parent="missing")

        lines = walked(rite_tree(view))

        assert [(e.key, parent) for e, parent in lines] == [
            ("t:c1:r1", None),
            ("t:c1:r2", None),
            ("t:c1:r3", "t:c1:r2"),
            ("t:c1:r4", "t:c1:r2"),
            ("t:c1:r5", None),
        ]

    @staticmethod
    def test_a_rite_whose_parent_never_arrived_keeps_its_place():
        view = cast_view()
        add_rite(view, "r1", parent="missing")
        add_rite(view, "r2")

        assert [e.key for e in rite_tree(view)] == ["t:c1:r1", "t:c1:r2"]

    @staticmethod
    def test_a_loop_with_no_way_in_is_cut_where_it_would_close():
        view = cast_view()
        add_rite(view, "r1", parent="r2")
        add_rite(view, "r2", parent="r1")

        lines = walked(rite_tree(view))

        assert [(e.key, parent) for e, parent in lines] == [
            ("t:c1:r1", None),
            ("t:c1:r2", "t:c1:r1"),
        ]


class TestHistory:
    @staticmethod
    @pytest.mark.parametrize(
        ("status", "age", "said"),
        [
            ("ok", _HOUR, True),
            ("ok", _HOUR - timedelta(seconds=1), False),
            ("running", 2 * _HOUR, False),
        ],
    )
    def test_a_cast_is_historic_once_it_ended_long_enough_ago(status, age, said):
        view = cast_view(status=status, age=age)

        assert historic(view, _READING, NOW) is said

    @staticmethod
    def test_a_cast_that_asks_is_never_historic():
        view = cast_view(status="ok", age=timedelta(days=2))
        ask(view, "q1")

        assert historic(view, _READING, NOW) is False

    @staticmethod
    def test_the_tree_leaves_historic_casts_to_the_history():
        casts = [cast_view(status="ok", age=2 * _HOUR)]

        assert contents(casts, _READING, NOW) == []

    # NOW is 21:00 on Jan 10 in Tokyo. 20 hours back is the 9th in UTC and the
    # 10th by the reader's own clock.
    @staticmethod
    @pytest.mark.usefixtures("_tokyo")
    def test_casts_are_by_the_readers_day_newest_ended_first():
        older = cast_view("c1", status="error", age=timedelta(days=3))
        early = cast_view("c2", status="ok", age=timedelta(hours=20))
        late = cast_view("c3", status="ok", age=timedelta(hours=2))
        reading = replace(_READING, history=True)

        days = contents([older, early, late, cast_view("c4")], reading, NOW)

        assert [(d.key, d.kind, d.name, d.folded) for d in days] == [
            ("d:2026-01-10 Sat", "day", "2026-01-10 Sat", False),
            ("d:2026-01-07 Wed", "day", "2026-01-07 Wed", False),
        ]
        assert [d.views for d in days] == [(late, early), (older,)]
        assert [d.counts for d in days] == [Counts(), Counts({"failed": 1})]
        assert [[c.streak for c in d.children] for d in days] == [
            [(late,), (early,)],
            [(older,)],
        ]

    @staticmethod
    @pytest.mark.usefixtures("_tokyo")
    def test_a_day_and_its_casts_keep_the_readers_folds():
        view = cast_view(status="ok", age=timedelta(hours=2))
        backdate(add_rite(view, "r1", status="ok"), timedelta(hours=2))
        reading = replace(_toggled("d:2026-01-10 Sat", "c:c1"), history=True)

        (day,) = contents([view], reading, NOW)

        assert day.folded
        assert [c.folded for c in day.children] == [False]


def _page() -> list[CastView]:
    running = cast_view("c1", project="/a/.git")
    for rite_id in ("r1", "r2", "r3"):
        add_rite(running, rite_id, status="ok")
    add_rite(running, "r4")
    return [
        running,
        cast_view("c2", project="/a/.git", ritual="heal", status="ok"),
        cast_view("c3", project="/b/.git", status="ok"),
    ]


_RUNNING = "c:c1"
_FINISHED = {"f:p:/a/.git", "f:p:/b/.git"}


class TestFitted:
    # The page is 14 lines with the running cast open, 10 with `finished` folded
    # too, 8 with the cast closed, 7 with the idle project folded, 2 with both.
    @staticmethod
    @pytest.mark.parametrize(
        ("rows", "folds"),
        [
            (14, {_RUNNING}),
            (13, {_RUNNING, *_FINISHED}),
            (10, {_RUNNING, *_FINISHED}),
            (9, _FINISHED),
            (8, _FINISHED),
            (7, {*_FINISHED, "p:/b/.git"}),
            (6, {"p:/a/.git", "p:/b/.git"}),
            (1, {"p:/a/.git", "p:/b/.git"}),
        ],
    )
    def test_the_most_that_fits_is_opened(rows: int, folds: set[str]):
        reading = _toggled("p:/a/.git")

        assert fitted(casts=_page(), reading=reading, now=NOW, rows=rows) == folds


class TestFoldedAll:
    _HOLDING = frozenset(
        {
            "p:/a/.git",
            "r:/a/.git:nap",
            "f:p:/a/.git",
            "f:r:/a/.git:heal",
            "p:/b/.git",
            "f:p:/b/.git",
            "f:r:/b/.git:nap",
        }
    )

    def test_every_line_that_holds_casts_is_folded(self):
        reading = _toggled("p:/a/.git")

        assert folded_all(casts=_page(), reading=reading, now=NOW) == self._HOLDING

    def test_when_they_all_are_none_is(self):
        reading = _toggled(*self._HOLDING)

        assert folded_all(casts=_page(), reading=reading, now=NOW) == set()
