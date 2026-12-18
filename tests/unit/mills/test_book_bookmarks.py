from datetime import timedelta

from tests.unit.mills.conftest import NOW, add_rite, ask, backdate, cast_view
from vekna.mills.book.bookmarks import bookmarks, turned
from vekna.pacts.casts import Bookmark, CastView, Counts, Reading
from vekna.wire import CastGoodbye

_HOUR = timedelta(hours=1)
_READING = Reading(history_after=_HOUR)
_PROJECT = "p:/proj/.git"


def _failed(cast_id: str, *, seen: bool = False) -> CastView:
    view = cast_view(cast_id, status="error")
    view.ended = CastGoodbye(cast_id=cast_id, status="error", seen=seen)
    return view


def _mark(project: str) -> Bookmark:
    return Bookmark(project=project, counts=Counts(), above=frozenset())


class TestBookmarks:
    @staticmethod
    def test_a_project_with_one_live_cast_is_marked_at_that_cast():
        marks = bookmarks([cast_view("c1", ritual="heal")], _READING, NOW)

        assert marks == [
            Bookmark(
                project="/proj/.git",
                counts=Counts(["running"]),
                above=frozenset({_PROJECT, "r:/proj/.git:heal"}),
                ritual="heal",
                key="c:c1",
            )
        ]

    @staticmethod
    def test_a_project_with_several_is_marked_as_a_whole_and_counts_them():
        asking = cast_view("c2", ritual="heal")
        ask(asking, "q1")

        marks = bookmarks([cast_view("c1"), asking, _failed("c3")], _READING, NOW)

        assert marks == [
            Bookmark(
                project="/proj/.git",
                counts=Counts(["running", "waiting", "failed"]),
                above=frozenset({_PROJECT}),
            )
        ]

    @staticmethod
    def test_a_cast_that_ended_well_or_failed_and_was_seen_holds_no_bookmark():
        casts = [cast_view("c1", status="ok"), _failed("c2", seen=True)]

        marks = bookmarks(casts, _READING, NOW)

        assert not marks

    @staticmethod
    def test_a_failure_not_seen_keeps_its_bookmark_under_finished():
        marks = bookmarks([_failed("c1")], _READING, NOW)

        assert marks == [
            Bookmark(
                project="/proj/.git",
                counts=Counts(["failed"]),
                above=frozenset({_PROJECT, "f:p:/proj/.git", "f:r:/proj/.git:nap"}),
                ritual="nap",
                key="c:c1",
            )
        ]

    @staticmethod
    def test_a_failure_the_history_view_holds_has_no_bookmark():
        old = _failed("c1")
        backdate(add_rite(old, "r1", status="error"), _HOUR)

        marks = bookmarks([old], _READING, NOW)

        assert not marks

    @staticmethod
    def test_bookmarks_are_ordered_by_the_name_of_the_project():
        casts = [
            cast_view("c1", project="/home/zeta/.git"),
            cast_view("c2", project="/work/alpha/.git"),
        ]

        marks = bookmarks(casts, _READING, NOW)

        assert [mark.project for mark in marks] == [
            "/work/alpha/.git",
            "/home/zeta/.git",
        ]

    @staticmethod
    def test_projects_of_one_name_are_ordered_by_their_path():
        casts = [
            cast_view("c1", project="/work/proj/.git"),
            cast_view("c2", project="/home/proj/.git"),
        ]

        marks = bookmarks(casts, _READING, NOW)

        assert [mark.project for mark in marks] == [
            "/home/proj/.git",
            "/work/proj/.git",
        ]

    @staticmethod
    def test_a_project_with_two_casts_is_marked_as_a_whole():
        marks = bookmarks([cast_view("c1"), cast_view("c2")], _READING, NOW)

        assert marks == [
            Bookmark(
                project="/proj/.git",
                counts=Counts(["running", "running"]),
                above=frozenset({_PROJECT}),
            )
        ]


class TestTurned:
    @staticmethod
    def test_the_next_one_after_the_last_is_the_first():
        marks = [_mark("a"), _mark("b"), _mark("c")]

        found = [turned(marks, on, 1).project for on in ("a", "b", "c")]

        assert found == ["b", "c", "a"]

    @staticmethod
    def test_the_one_before_the_first_is_the_last():
        marks = [_mark("a"), _mark("b"), _mark("c")]

        found = [turned(marks, on, -1).project for on in ("a", "b", "c")]

        assert found == ["c", "a", "b"]

    @staticmethod
    def test_from_a_project_with_no_bookmark_it_starts_at_the_near_end():
        marks = [_mark("a"), _mark("b"), _mark("c")]

        found = (turned(marks, None, 1).project, turned(marks, "z", -1).project)

        assert found == ("a", "c")

    @staticmethod
    def test_a_step_of_zero_from_a_project_with_no_bookmark_goes_to_the_last():
        marks = [_mark("a"), _mark("b"), _mark("c")]

        found = turned(marks, None, 0).project

        assert found == "c"
