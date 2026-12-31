from dataclasses import replace
from datetime import timedelta

from vekna.mills.book.contents import contents, rite_tree, walked
from vekna.mills.book.lines import (
    Piece,
    asked,
    cast_glyph,
    cast_output,
    count_look,
    glyph,
    line,
    output,
    tally,
)
from vekna.pacts.casts import Counts, Entry, Reading
from vekna.wire import CastGoodbye, DecideRequested

from .conftest import NOW, add_rite, ask, cast_view

_READING = Reading(history_after=timedelta(days=1))


def _said(pieces: list[Piece]) -> str:
    return "".join(piece.text for piece in pieces)


def _cast_line(entries: list[Entry]) -> Entry:
    return next(entry for entry, _ in walked(entries) if entry.kind == "cast")


class TestLine:
    @staticmethod
    def test_a_running_cast_says_now_and_its_id_behind_a_running_glyph():
        view = cast_view("c1234567890")

        pieces = line(_cast_line(contents([view], _READING, NOW)), NOW)

        assert pieces[:4] == [
            Piece("▶", "running"),
            Piece(" "),
            Piece("@now"),
            Piece("  c1234567", "dim"),
        ]

    @staticmethod
    def test_a_cast_that_asks_says_so_in_the_look_of_a_question():
        view = cast_view()
        ask(view, "q1")

        pieces = line(_cast_line(contents([view], _READING, NOW)), NOW)

        assert pieces[0] == Piece("⏸", "asks")
        assert pieces[2] == Piece("@now", "asks")
        assert pieces[-1] == Piece("  asks", "asks")

    @staticmethod
    def test_a_cast_marked_seen_keeps_its_glyph_and_loses_the_look():
        view = cast_view(status="error")
        view.ended = CastGoodbye(cast_id="c1", status="error", seen=True)

        assert cast_glyph(view) == Piece("✗", "dim")

    @staticmethod
    def test_a_rite_that_raised_says_the_first_line_of_its_error_cut_short():
        view = cast_view()
        rite = add_rite(view, "r1", status="error")
        assert rite.finished is not None
        rite.finished.error = "boom " * 20 + "\nsecond line"

        pieces = line(rite_tree(view)[0], NOW)

        assert pieces[0] == Piece("✗", "failed")
        assert pieces[2] == Piece("name-r1")
        assert pieces[-1] == Piece("  " + ("boom " * 20)[:31] + "…", "failed")

    @staticmethod
    def test_a_rite_says_its_glyph_name_summary_and_how_long_it_has_run():
        view = cast_view()
        rite = add_rite(view, "r1")
        rite.started.summary = "args"

        assert line(rite_tree(view)[0], NOW) == [
            Piece("▶", "running"),
            Piece(" "),
            Piece("name-r1"),
            Piece("  args", "dim"),
            Piece("  5m00s", "dim"),
        ]

    @staticmethod
    def test_the_error_of_a_rite_in_a_cast_marked_seen_is_dim():
        view = cast_view(status="error")
        view.ended = CastGoodbye(cast_id="c1", status="error", seen=True)
        rite = add_rite(view, "r1", status="error")
        assert rite.finished is not None
        rite.finished.error = "boom"

        assert line(rite_tree(view)[0], NOW)[-1] == Piece("  boom", "dim")

    @staticmethod
    def test_a_medium_rite_has_its_own_look_and_an_asking_one_says_so():
        view = cast_view()
        add_rite(view, "r1", category="medium")
        ask(view, "q1", rite_id="r1")

        pieces = line(rite_tree(view)[0], NOW)

        assert pieces[2] == Piece("name-r1", "medium")
        assert pieces[-1] == Piece("  asks", "asks")

    @staticmethod
    def test_a_project_line_is_bold_marks_here_and_counts_its_casts():
        view = cast_view()
        project = contents([view], _READING, NOW)[0]

        pieces = line(project, NOW, here=view.hello.project)

        assert pieces[:2] == [Piece("proj", "bold"), Piece(" ◆")]
        assert _said(pieces) == "proj ◆ (1 running)"

    @staticmethod
    def test_a_folded_line_says_so_itself_and_a_finished_one_is_dim():
        entry = Entry(
            key="finished:x", kind="finished", name="finished", counts=Counts()
        )

        assert line(replace(entry, folded=True), NOW) == [
            Piece("▸ "),
            Piece("finished", "dim"),
        ]

    @staticmethod
    def test_a_day_is_bold_and_any_other_group_is_plain_and_only_a_project_marks_here():
        day = Entry(key="day:x", kind="day", name="today", counts=Counts())
        ritual = Entry(key="ritual:x", kind="ritual", name="nap", counts=Counts())
        other = Entry(
            key="project:x", kind="project", name="x", counts=Counts(), project="/a"
        )

        assert line(day, NOW) == [Piece("today", "bold")]
        assert line(ritual, NOW) == [Piece("nap")]
        assert line(other, NOW, here="/b") == [Piece("x", "bold")]

    @staticmethod
    def test_only_a_fold_that_is_not_a_cast_counts_what_is_under_it():
        counts = Counts({"running": 1})
        day = Entry(key="day:x", kind="day", name="today", counts=counts)
        cast = Entry(
            key="cast:c1", kind="cast", name="", counts=counts, view=cast_view()
        )

        assert _said(line(day, NOW)) == "today"
        assert _said(line(replace(day, folded=True), NOW)) == "▸ today (1 running)"
        assert "(" not in _said(line(replace(cast, folded=True), NOW))

    @staticmethod
    def test_a_line_that_stands_for_more_rites_is_an_ellipsis():
        entry = Entry(key="more:x", kind="more", name="", counts=Counts())

        assert line(entry, NOW) == [Piece("…", "dim")]

    @staticmethod
    def test_a_streak_says_how_many_casts_it_stands_for():
        newest, older = (
            cast_view(cast_id, status="ok", age=timedelta(minutes=age))
            for cast_id, age in (("c2", 20), ("c1", 30))
        )

        entry = _cast_line(contents([newest, older], _READING, NOW))

        assert line(entry, NOW)[-1] == Piece("  x2", "dim")

    @staticmethod
    def test_the_history_view_says_when_a_cast_ended_and_its_ritual():
        view = cast_view(status="ok")
        add_rite(view, "r1", status="ok")
        entry = Entry(key="cast:c1", kind="cast", name="", counts=Counts(), view=view)

        said = line(entry, NOW, history=True)[2].text

        assert said.endswith("  nap")


class TestTally:
    @staticmethod
    def test_nothing_under_a_fold_says_nothing():
        assert not tally(Counts())

    @staticmethod
    def test_each_count_has_the_look_of_its_glyph_and_a_failure_is_loud():
        counts = Counts({"running": 2, "failed": 1})

        assert tally(counts) == [
            Piece(" (", "dim"),
            Piece("2 running", "running"),
            Piece(", ", "dim"),
            Piece("1 failed", "alarm"),
            Piece(")", "dim"),
        ]

    @staticmethod
    def test_a_glyph_and_the_look_of_a_count_are_read_by_the_word():
        assert glyph("waiting") == "⏸"
        assert count_look("aborted") == "alarm"
        assert count_look("waiting") == "asks"


class TestOutput:
    @staticmethod
    def test_a_line_with_no_cast_wrote_nothing():
        entry = Entry(key="project:x", kind="project", name="x", counts=Counts())

        assert output(None) == []
        assert output(entry) == []

    @staticmethod
    def test_a_cast_says_what_each_rite_wrote_under_its_name():
        view = cast_view()
        add_rite(view, "r1").lines.append((False, "one"))
        add_rite(view, "r2").lines.append((False, "two\x1b[2J"))

        assert cast_output(view) == ["── name-r1", "one", "── name-r2", "two"]

    @staticmethod
    def test_a_picked_rite_says_its_own_and_what_is_under_it_alone():
        view = cast_view()
        picked = add_rite(view, "r1")
        add_rite(view, "r2", parent="r1").lines.append((False, "under"))
        add_rite(view, "r3").lines.append((False, "beside"))
        entry = Entry(
            key="rite:r1", kind="rite", name="", counts=Counts(), view=view, rite=picked
        )

        assert output(entry) == ["under"]

    @staticmethod
    def test_why_a_cast_ended_does_not_follow_what_one_rite_wrote():
        view = cast_view(status="error")
        view.ended = CastGoodbye(cast_id="c1", status="error", detail="it broke")
        picked = add_rite(view, "r1")
        picked.lines.append((False, "one"))

        assert cast_output(view, picked) == ["one"]

    @staticmethod
    def test_why_a_cast_ended_follows_what_it_wrote():
        view = cast_view(status="error")
        view.ended = CastGoodbye(cast_id="c1", status="error", detail="it broke")
        add_rite(view, "r1").lines.append((False, "one"))

        assert cast_output(view) == ["one", "", "it broke"]


class TestAsked:
    @staticmethod
    def test_a_question_says_its_lines_then_the_answers_it_takes_and_the_note():
        request = DecideRequested(
            cast_id="c1", request_id="q1", prompt="go on?\nreally", options=["y", "n"]
        )

        assert asked(request, " · claimed elsewhere") == [
            "? go on?",
            "  really",
            "    y | n · claimed elsewhere",
        ]

    @staticmethod
    def test_a_question_with_no_options_takes_any_answer():
        request = DecideRequested(cast_id="c1", request_id="q1", prompt="", free=True)

        assert asked(request) == ["? ", "    any answer"]
