from collections import Counter, deque
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import PurePath
from typing import Literal, Protocol

from vekna.wire import (
    AwaitRequested,
    CastGoodbye,
    CastHello,
    CastMessage,
    CastStatus,
    DecideRequested,
    RiteEndStatus,
    RiteFinished,
    RiteStarted,
    RunRecord,
    TreeBlocked,
    WireMessage,
)

RiteStatus = Literal["running"] | RiteEndStatus


# A run directory whose record cannot be read back — torn, cut mid-character,
# refused by the disk, or never written at all. The id is the directory's name
# and the time is the directory's, because nothing else about it is known. Not
# on the wire: a resume refuses it, and only the journal and `vekna log` meet it.
@dataclass(frozen=True)
class DamagedRun:
    cast_id: str
    seen_at: datetime


Run = RunRecord | DamagedRun


# A goodbye the journal could not close the record for: the record may still say
# `running`, so whoever holds the ending in memory is the only one that knows
# it. A failed log append alone is not this — the record says how the cast
# ended.
class EndingLostError(OSError):
    pass


def run_cast_id(run: Run) -> str:
    return run.cast_id if isinstance(run, DamagedRun) else run.hello.cast_id


def run_started(run: Run) -> datetime:
    return run.seen_at if isinstance(run, DamagedRun) else run.hello.started_at


# The tail of a rite's output, not all of it. The journal has the whole stream
# and a surface only ever paints a screenful, so a cast that streams for an hour
# costs the same as one that just started.
# ponytail: fixed tail, per rite. A surface that wants scrollback reads the
# journal, which is where scrollback belongs.
DELTA_LINES = 200


# A view is the message that opened it, plus what has happened since. Copying
# the fields out would be a second place to keep them right — and what a surface
# is replayed is this message again, unchanged.
@dataclass
class RiteView:
    started: RiteStarted
    finished: RiteFinished | None = None
    # Each line of output, after whether it was kept off the terminal.
    lines: deque[tuple[bool, str]] = field(
        default_factory=lambda: deque(maxlen=DELTA_LINES)
    )

    @property
    def deltas(self) -> list[str]:
        return [line for _, line in self.lines]

    @property
    def error(self) -> str | None:
        return None if self.finished is None else self.finished.error

    @property
    def finished_at(self) -> datetime | None:
        return None if self.finished is None else self.finished.finished_at


# An open prompt, and the claim id of the surface that took it over if one has.
@dataclass
class Prompt:
    request: DecideRequested
    claim_id: str | None = None


# Insertion-ordered, which is the order the rites began — the tree a surface
# draws is built from each rite's `parent_id` at paint time, so nothing here has
# to hold a second copy of the shape. `waiting` is the open prompts: the daemon
# holds them to say a cast is waiting and to say what for, while answering stays
# the cast's own terminal's job.
@dataclass
class CastView:
    hello: CastHello
    status: CastStatus = "running"
    # The goodbye it ended with, carrying the operator's mark on a failure
    # seen: a surface stops drawing that one loud.
    ended: CastGoodbye | None = None
    rites: dict[str, RiteView] = field(default_factory=dict)
    waiting: dict[str, Prompt] = field(default_factory=dict)
    # The casts it is blocked on, by request: while any is here it holds no
    # process slot.
    on_children: dict[str, AwaitRequested] = field(default_factory=dict)
    # The pooled tree it left unparkable, if it did.
    blocked: TreeBlocked | None = None

    @property
    def detail(self) -> str | None:
        return None if self.ended is None else self.ended.detail

    @property
    def seen(self) -> bool:
        return self.ended is not None and self.ended.seen

    @property
    def failed(self) -> bool:
        return self.status in {"error", "disconnected"}

    @property
    def unseen_failure(self) -> bool:
        return self.failed and not self.seen

    # An ended cast the daemon may drop: a failure not yet marked seen stays,
    # because only the daemon holds the mark, and so does a cast that left a
    # tree blocked, to be told the tree is free.
    @property
    def forgettable(self) -> bool:
        return (
            self.ended is not None and not self.unseen_failure and self.blocked is None
        )

    # The last time the journal puts on the cast: nothing else in it is dated.
    @property
    def last_seen(self) -> datetime:
        stamps = [self.hello.started_at]
        for rite in self.rites.values():
            stamps += [
                rite.started.started_at,
                *([rite.finished_at] if rite.finished_at else []),
            ]
        return max(stamps)

    # Every rite above this one, nearest first. The chain of parents is what a
    # peer said it was and nothing checks it for loops, so it is walked no
    # further than the cast has rites.
    def ancestors(self, rite: RiteView) -> Iterator[RiteView]:
        parent = rite.started.parent_id
        for _ in self.rites:
            if parent is None or (found := self.rites.get(parent)) is None:
                return
            yield found
            parent = found.started.parent_id

    # A rite its cast ended inside, without saying how it did, was cancelled.
    def rite_status(self, rite: RiteView) -> RiteStatus:
        if rite.finished is not None:
            return rite.finished.status
        return "running" if self.status in {"running", "queued"} else "cancelled"

    # `CastGoodbye` carries no time, so such a rite's clock stops at the last
    # time the journal dated.
    def rite_finished_at(self, rite: RiteView) -> datetime | None:
        if rite.finished is not None:
            return rite.finished.finished_at
        return None if self.rite_status(rite) == "running" else self.last_seen


# The directory a cast started for a project runs in: the main checkout, never
# the tree some cast of it ran in, which may be a pooled worktree. A bare
# repository and a directory outside git have only themselves.
def checkout(project: str) -> str:
    where = PurePath(project)
    return str(where.parent if where.name == ".git" else where)


# A git common dir is `<repo>/.git` for a checkout and `<repo>.git` bare; the
# repository's name is what an operator calls it either way.
def named(project: str) -> str:
    return PurePath(checkout(project)).name


# What a surface reads the daemon for. Ordered, because the number an operator
# types is a position in what they are looking at.
class Casts(Protocol):
    @property
    def casts(self) -> dict[str, CastView]: ...


# What the circle keeps casts in: it reads their views, and writes the records
# of the casts it queues and of those that end before their hello, and answers
# a cast's await down its connection: `False` when it is not connected.
class CastBoard(Casts, Protocol):
    def apply(self, message: CastMessage) -> None: ...
    def tell(self, cast_id: str, message: WireMessage) -> bool: ...


# The word, not the glyph: the list is read across a row of casts, and "aborted"
# says in one column what ⚠ needs a legend for. Glyphs stay in the rite tree,
# where the tree shape carries the rest of the meaning.
Word = Literal[
    "queued",
    "running",
    "waiting",
    "on child",
    "recovering",
    "done",
    "failed",
    "aborted",
]

Kind = Literal["project", "ritual", "cast", "more", "rite", "day", "finished"]

HOLDS_CASTS: frozenset[Kind] = frozenset({"project", "ritual", "finished", "day"})


# What happens under a node: a fold hides the node's children, and these are
# what it says instead, each cast under the word its own line says. A cast that
# ended is counted only when it failed and is not marked seen.
Counts = Counter[Word]


# One line of the contents. The key is stable across repaints, so the cursor and
# the operator's folds stay on the line they were put on. A folded line keeps
# its children and is drawn without them, so what `w` and `t` reach into a fold
# for is still there. A project, ritual, `finished` or day line holds every
# cast under it, newest first. A cast line holds its streak, newest first: the
# casts before it that ended as it did, which it stands for. It has no name:
# its arguments are on the right page, where there is room for them.
@dataclass(frozen=True)
class Entry:  # pylint: disable=too-many-instance-attributes
    key: str
    kind: Kind
    name: str
    counts: Counts
    folded: bool = False
    view: CastView | None = None
    rite: RiteView | None = None
    views: tuple[CastView, ...] = ()
    project: str | None = None
    streak: tuple[CastView, ...] = ()
    children: tuple["Entry", ...] = ()

    @property
    def shown(self) -> tuple["Entry", ...]:
        return () if self.folded else self.children

    # The one cast the line speaks for: a ritual line's newest, else the cast
    # the line belongs to. None for any other line that holds many.
    @property
    def stands_for(self) -> CastView | None:
        return self.views[0] if self.kind == "ritual" else self.view

    # Every cast under the line, folded away or not.
    @property
    def casts(self) -> tuple[str, ...]:
        own = () if self.view is None else (self.view.hello.cast_id,)
        # A rite line is its cast's, so only a cast or a group adds to it.
        return own + tuple(
            cast
            for child in self.children
            if child.kind == "cast" or child.kind in HOLDS_CASTS
            for cast in child.casts
        )


# A bookmark the operator wrote in their config: the casts of `rituals` in
# `projects`, where an empty set stands for every one.
@dataclass(frozen=True)
class Saved:
    name: str
    projects: frozenset[str] = frozenset()
    rituals: frozenset[str] = frozenset()

    def holds(self, view: CastView) -> bool:
        hello = view.hello
        return (not self.projects or hello.project in self.projects) and (
            not self.rituals or hello.ritual in self.rituals
        )


# One place in the bar along the top, for a project with a cast that is live,
# asks, or failed and is not marked seen. With one such cast it is on that
# cast: `ritual` names it and `key` is its line. With several it is on the
# project. `above` are the lines that must be open for it to show. One the
# operator saved has no project of its own: `saved` says what it holds.
@dataclass(frozen=True)
class Bookmark:
    project: str
    counts: Counts = field(default_factory=Counts)
    above: frozenset[str] = frozenset()
    ritual: str | None = None
    key: str | None = None
    saved: Saved | None = None

    # What the window is on when it is on this one.
    @property
    def shows(self) -> Saved | str:
        return self.saved or self.project


# How the contents are read: the lines the operator toggled away from how they
# start — a cast starts closed to one line, every other line starts open — the
# tree view or the history view, how long after it ended a cast moves from the
# one to the other, and the cast kept open whatever was toggled: it shows its
# rite tree, and every line it hangs under shows it.
@dataclass
class Reading:
    history_after: timedelta
    toggled: set[str] = field(default_factory=set)
    history: bool = False
    kept_open: str | None = None
