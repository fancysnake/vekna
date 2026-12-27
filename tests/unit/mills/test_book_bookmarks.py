from datetime import timedelta

from tests.unit.mills.conftest import NOW, add_rite, ask, backdate, cast_view
from vekna.mills.book.bookmarks import bookmarks, turned
from vekna.pacts.casts import Bookmark, CastView, Counts, Reading, Saved
from vekna.wire import CastGoodbye

_HOUR = timedelta(hours=1)
_READING = Reading(history_after=_HOUR)
_PROJECT = "p:/proj/.git"


def _failed(cast_id: str, *, seen: bool = False) -> CastView:
    view = cast_view(cast_id, status="error")
    view.ended = CastGoodbye(cast_id=cast_id, status="error", seen=seen)
    return view


_TABS = [None, Bookmark(project="a"), Bookmark(project="b")]
_HEALS = Saved(
    name="heals",
    projects=frozenset({"/a/.git", "/b/.git"}),
    rituals=frozenset({"heal"}),
)


class TestBookmarks:
    @staticmethod
    def test_a_project_with_one_live_cast_is_marked_at_that_cast():
        marks = bookmarks(
            casts=[cast_view("c1", ritual="heal")], reading=_READING, now=NOW
        )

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

        marks = bookmarks(
            casts=[cast_view("c1"), asking, _failed("c3")], reading=_READING, now=NOW
        )

        assert marks == [
            Bookmark(
                project="/proj/.git",
                counts=Counts(["running", "waiting", "failed"]),
                above=frozenset({_PROJECT}),
            )
        ]

    @staticmethod
    def test_two_casts_are_enough_to_mark_the_project_as_a_whole():
        marks = bookmarks(
            casts=[cast_view("c1"), cast_view("c2")], reading=_READING, now=NOW
        )

        assert marks == [
            Bookmark(
                project="/proj/.git",
                counts=Counts(["running", "running"]),
                above=frozenset({_PROJECT}),
            )
        ]

    @staticmethod
    def test_a_cast_that_ended_well_or_failed_and_was_seen_holds_no_bookmark():
        casts = [cast_view("c1", status="ok"), _failed("c2", seen=True)]

        marks = bookmarks(casts=casts, reading=_READING, now=NOW)

        assert not marks

    @staticmethod
    def test_a_kept_project_holds_a_bookmark_with_no_cast_and_keeps_its_casts():
        casts = [cast_view("c1", ritual="heal")]

        marks = bookmarks(
            casts=casts, reading=_READING, now=NOW, kept={"/a/.git", "/proj/.git"}
        )

        assert marks == [
            Bookmark(project="/a/.git"),
            Bookmark(
                project="/proj/.git",
                counts=Counts(["running"]),
                above=frozenset({_PROJECT, "r:/proj/.git:heal"}),
                ritual="heal",
                key="c:c1",
            ),
        ]

    @staticmethod
    def test_a_failure_not_seen_keeps_its_bookmark_under_finished():
        marks = bookmarks(casts=[_failed("c1")], reading=_READING, now=NOW)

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

        marks = bookmarks(casts=[old], reading=_READING, now=NOW)

        assert not marks

    @staticmethod
    def test_bookmarks_are_ordered_by_the_name_of_the_project():
        casts = [
            cast_view("c1", project="/a/zeta/.git"),
            cast_view("c2", project="/z/alpha/.git"),
        ]

        marks = bookmarks(casts=casts, reading=_READING, now=NOW)

        assert [mark.project for mark in marks] == ["/z/alpha/.git", "/a/zeta/.git"]

    @staticmethod
    def test_projects_of_one_name_are_ordered_by_their_path():
        casts = [
            cast_view("c1", project="/work/app/.git"),
            cast_view("c2", project="/home/app/.git"),
        ]

        marks = bookmarks(casts=casts, reading=_READING, now=NOW)

        assert [mark.project for mark in marks] == ["/home/app/.git", "/work/app/.git"]


class TestSaved:
    @staticmethod
    def test_a_saved_bookmark_counts_its_rituals_in_its_projects_and_is_first():
        casts = [
            cast_view("c1", ritual="heal", project="/a/.git"),
            cast_view("c2", ritual="nap", project="/a/.git"),
            cast_view("c3", ritual="heal", project="/b/.git"),
            cast_view("c4", ritual="heal", project="/c/.git"),
        ]

        marks = bookmarks(casts=casts, reading=_READING, now=NOW, saved=[_HEALS])

        assert marks[0] == Bookmark(
            project="", counts=Counts(["running", "running"]), saved=_HEALS
        )
        assert [mark.project for mark in marks[1:]] == ["/a/.git", "/b/.git", "/c/.git"]

    @staticmethod
    def test_saved_bookmarks_stay_in_their_order_when_nothing_runs():
        every = Saved(name="every heal", rituals=frozenset({"heal"}))

        marks = bookmarks(
            casts=[cast_view("c1", status="ok")],
            reading=_READING,
            now=NOW,
            saved=[_HEALS, every],
        )

        assert marks == [
            Bookmark(project="", saved=_HEALS),
            Bookmark(project="", saved=every),
        ]

    @staticmethod
    def test_a_bookmark_with_no_projects_holds_its_rituals_in_every_project():
        every = Saved(name="every heal", rituals=frozenset({"heal"}))

        held = [
            every.holds(cast_view(ritual=ritual, project=project))
            for ritual, project in (
                ("heal", "/a/.git"),
                ("heal", "/z/.git"),
                ("nap", "/a/.git"),
            )
        ]

        assert held == [True, True, False]

    @staticmethod
    def test_a_bookmark_with_no_rituals_holds_every_cast_of_its_projects():
        project = Saved(name="a", projects=frozenset({"/a/.git"}))

        held = [
            project.holds(cast_view(ritual=ritual, project=at))
            for ritual, at in (
                ("heal", "/a/.git"),
                ("nap", "/a/.git"),
                ("nap", "/z/.git"),
            )
        ]

        assert held == [True, True, False]


class TestTurned:
    @staticmethod
    def test_a_saved_tab_is_turned_from_and_to_like_any_other():
        tabs = [None, Bookmark(project="", saved=_HEALS), Bookmark(project="a")]

        found = [turned(tabs, on, "next") for on in (None, _HEALS, "a")]

        assert found == [1, 2, 0]

    @staticmethod
    def test_the_tab_after_the_last_is_the_one_of_every_project():
        found = [turned(_TABS, on, "next") for on in (None, "a", "b")]

        assert found == [1, 2, 0]

    @staticmethod
    def test_the_tab_before_the_one_of_every_project_is_the_last():
        found = [turned(_TABS, on, "before") for on in (None, "a", "b")]

        assert found == [2, 0, 1]

    @staticmethod
    def test_a_project_with_no_tab_counts_as_every_project():
        assert turned(_TABS, "z", "next") == 1
