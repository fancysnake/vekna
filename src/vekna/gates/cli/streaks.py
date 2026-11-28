import json
from bisect import bisect_right
from collections.abc import Sequence
from datetime import datetime

from vekna.pacts.casts import CastView

from .cast_text import live

_HOUR = 3600
_DAY = 86400
# The ages in seconds that end a slot under a day; past it each day is a slot.
_SLOT_ENDS = (60, _HOUR, 3 * _HOUR, 6 * _HOUR, 12 * _HOUR, _DAY)


def _started(view: CastView) -> tuple[datetime, str]:
    return view.hello.started_at, view.hello.cast_id


def said_args(view: CastView) -> str:
    return json.dumps(view.hello.components, sort_keys=True, default=str)


# Which slot of age a cast began in: where a streak is cut, so one line never
# stands for casts far apart.
def _slot(view: CastView, now: datetime) -> int:
    if (seconds := (now - view.hello.started_at).total_seconds()) < _DAY:
        return bisect_right(_SLOT_ENDS, seconds)
    return len(_SLOT_ENDS) + int(seconds // _DAY)


# The casts of one ritual with one set of arguments, cut where a cast ended
# differently from the one before it, and where it began in another slot:
# newest streak first, and in a streak the newest cast first, whose time the
# line of the streak says. A cast still running is a streak of
# its own. What a cast said is not part of how it ended, so casts that said
# different things still stand for each other; the right page shows the newest.
def streaks(views: Sequence[CastView], *, now: datetime) -> list[tuple[CastView, ...]]:
    found: list[list[CastView]] = []
    last: tuple[str, int] | None = None
    for view in sorted(views, key=_started):
        ended = None if live(view) else (view.status, _slot(view, now))
        if found and ended is not None and ended == last:
            found[-1].append(view)
        else:
            found.append([view])
        last = ended
    return [tuple(reversed(streak)) for streak in reversed(found)]
