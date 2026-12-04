from datetime import UTC, datetime, timedelta

from vekna.mills.book.contents import contents, walked
from vekna.pacts.casts import CastView, Reading
from vekna.wire import CastHello, CastStatus

_NOW = datetime(2026, 1, 10, tzinfo=UTC)
_READING = Reading(history_after=timedelta(hours=1))


def _cast(cast_id: str, *, ritual: str, status: CastStatus) -> CastView:
    hello = CastHello(
        cast_id=cast_id,
        project_root="/proj",
        project="/proj/.git",
        ritual=ritual,
        components={},
        started_at=_NOW - timedelta(minutes=5),
    )
    return CastView(hello=hello, status=status)


class TestContents:
    @staticmethod
    def test_a_running_cast_is_under_its_ritual_and_an_ended_one_under_finished():
        casts = [
            _cast("c1", ritual="heal", status="running"),
            _cast("c2", ritual="nap", status="ok"),
        ]

        lines = walked(contents(casts, _READING, _NOW))

        assert [(entry.kind, entry.name, parent) for entry, parent in lines] == [
            ("project", "proj", None),
            ("ritual", "heal", "p:/proj/.git"),
            ("cast", "", "r:/proj/.git:heal"),
            ("finished", "finished", "p:/proj/.git"),
            ("ritual", "nap", "f:p:/proj/.git"),
            ("cast", "", "f:r:/proj/.git:nap"),
        ]

    @staticmethod
    def test_no_casts_make_no_lines():
        assert contents([], _READING, _NOW) == []
