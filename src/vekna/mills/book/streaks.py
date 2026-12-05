import json
from bisect import bisect_right
from collections.abc import Sequence
from datetime import datetime, timedelta
from itertools import groupby

from vekna.pacts.casts import CastView

from .words import live

# The ages that end a slot in the first day; from 12 hours on, each whole day of
# age is one slot.
_SLOT_ENDS = (
    timedelta(minutes=1),
    *(timedelta(hours=hours) for hours in (1, 3, 6, 12)),
)


def _started(view: CastView) -> tuple[datetime, str]:
    return view.hello.started_at, view.hello.cast_id


def said_args(view: CastView) -> str:
    return json.dumps(view.hello.components, sort_keys=True)


# Which slot of age a cast began in: where a streak is cut, so one line never
# stands for casts far apart.
def _slot(view: CastView, now: datetime) -> tuple[int, int]:
    age = now - view.hello.started_at
    return age.days, bisect_right(_SLOT_ENDS, age)


# The casts of one ritual with one set of arguments, cut where a cast ended
# differently from the one before it, and where it began in another slot:
# newest streak first, and in a streak the newest cast first, whose time the
# line of the streak says. A cast still running is a streak of
# its own. What a cast said is not part of how it ended, so casts that said
# different things still stand for each other; the right page shows the newest.
def streaks(views: Sequence[CastView], *, now: datetime) -> list[tuple[CastView, ...]]:
    def cut(view: CastView) -> str | tuple[str, tuple[int, int]]:
        return view.hello.cast_id if live(view) else (view.status, _slot(view, now))

    newest = sorted(views, key=_started, reverse=True)
    return [tuple(same) for _, same in groupby(newest, key=cut)]
