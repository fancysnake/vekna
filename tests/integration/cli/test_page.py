from dataclasses import replace
from datetime import UTC, datetime
from typing import cast

import pytest

from vekna.gates.cli.page import NO_CAST, Page
from vekna.mills.book import contents, words
from vekna.pacts.casts import CastView, Counts, Entry, Kind, RiteView
from vekna.wire import CastHello, RiteStarted

_NOW = datetime(2026, 1, 1, tzinfo=UTC)
_PAGE = Page(words=words, book=contents)


def _bare(kind: Kind) -> Entry:
    return Entry(key=f"{kind}:x", kind=kind, name="x", counts=Counts())


def _rite(rite_id: str, *, parent_id: str | None) -> RiteView:
    return RiteView(
        started=RiteStarted(
            cast_id="c1",
            rite_id=rite_id,
            parent_id=parent_id,
            name=f"rite-{rite_id}",
            category="step",
            started_at=_NOW,
        )
    )


class TestStandsFor:
    @staticmethod
    def test_a_ritual_line_stands_for_its_newest_cast_and_a_cast_line_for_its_own():
        newest, older = (
            CastView(
                hello=CastHello(
                    cast_id=cast_id,
                    project_root="/proj",
                    project="/proj/.git",
                    ritual="demo",
                    components={},
                    started_at=_NOW,
                )
            )
            for cast_id in ("c2", "c1")
        )
        ritual = replace(_bare("ritual"), views=(newest, older))
        line = replace(_bare("cast"), view=older)

        assert ritual.stands_for is newest
        assert line.stands_for is older
        assert _bare("project").stands_for is None


class TestHead:
    @staticmethod
    @pytest.mark.parametrize("kind", ["cast", "more", "rite"])
    def test_a_line_of_a_cast_with_no_cast_behind_it_says_there_is_none(kind: Kind):
        page = _PAGE.head(_bare(kind), branches={}, now=_NOW)

        assert page.plain == NO_CAST

    @staticmethod
    def test_a_line_of_a_kind_the_page_does_not_know_is_refused():
        entry = _bare(cast("Kind", "unheard"))

        with pytest.raises(AssertionError, match="unheard"):
            _PAGE.head(entry, branches={}, now=_NOW)


class TestCastOutput:
    @staticmethod
    def test_a_rite_with_no_parent_is_not_under_a_rite_with_an_empty_id():
        view = CastView(
            hello=CastHello(
                cast_id="c1",
                project_root="/proj",
                project="/proj/.git",
                ritual="demo",
                components={},
                started_at=_NOW,
            )
        )
        picked = _rite("", parent_id=None)
        view.rites[""] = picked
        view.rites["r1"] = stray = _rite("r1", parent_id=None)
        stray.lines.append((False, "unrelated"))

        assert _PAGE.cast_output(view, picked) == []
