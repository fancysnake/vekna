from collections import Counter
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Literal

from vekna.pacts.casts import CastView, RiteView, named

from .cast_text import LIVE, Word, ended, innermost, live, word
from .streaks import said_args, streaks

Kind = Literal["project", "ritual", "cast", "more", "rite", "day", "finished"]

_HOLDS_CASTS: frozenset[Kind] = frozenset({"project", "ritual", "finished", "day"})


# What happens under a node: a fold hides the node's children, and these are
# what it says instead, each cast under the word its own line says. A cast that
# ended is counted only when it failed and is not marked seen.
Counts = Counter[Word]


def _alive(counts: Counts) -> bool:
    return any(counts[said] for said in LIVE)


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
            if child.kind == "cast" or child.kind in _HOLDS_CASTS
            for cast in child.casts
        )


def project_key(view: CastView) -> str:
    return f"p:{view.hello.project}"


def ritual_key(view: CastView) -> str:
    return f"r:{view.hello.project}:{view.hello.ritual}"


def cast_key(cast_id: str) -> str:
    return f"c:{cast_id}"


# The line holding the streaks that ended under a ritual or a project.
def finished_key(under: str) -> str:
    return f"f:{under}"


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


def _named(entry: Entry) -> str:
    return entry.name


def _started(view: CastView) -> datetime:
    return view.hello.started_at


def _newest_started(streak: tuple[CastView, ...]) -> datetime:
    return streak[0].hello.started_at


# A cast that asks is the operator's business however long ago it ended.
def historic(view: CastView, reading: Reading, now: datetime) -> bool:
    if live(view) or view.waiting:
        return False
    return now - ended(view) >= reading.history_after


# The tree view, "how is it going": project > ritual > cast, newest first >
# rites, holding every cast that is live or ended less than `history_after`
# ago. A cast is one line until the operator opens it: a live one also says the
# rite it is on, after `…` for the rites before it. Opened, it holds its whole
# rite tree. A cast that ended like the one before it, of the same ritual and
# arguments, is not drawn: the newest of such a streak stands for all of them.
# A ritual line holds what still runs or asks. Every streak that ended is under
# the project's `finished`, by ritual, newest first. A cast another cast queued
# is under its own ritual like any other.
# The history view, "what happened and when": day > cast, newest first, of the
# casts that ended longer ago than that.
def contents(casts: Sequence[CastView], reading: Reading, now: datetime) -> list[Entry]:
    recent: list[CastView] = []
    old: list[CastView] = []
    for view in casts:
        (old if historic(view, reading, now) else recent).append(view)
    if reading.history:
        return _days(old, reading)
    by_project: dict[str, list[CastView]] = {}
    for view in recent:
        by_project.setdefault(project_key(view), []).append(view)
    projects = [
        _project(key=key, views=views, reading=reading, now=now)
        for key, views in by_project.items()
    ]
    return sorted(projects, key=_named)


# A day is the reader's own, like every time the window says.
def _days(views: list[CastView], reading: Reading) -> list[Entry]:
    by_day: dict[str, list[CastView]] = {}
    for view in sorted(views, key=ended, reverse=True):
        day = f"{ended(view).astimezone():%Y-%m-%d %a}"
        by_day.setdefault(day, []).append(view)
    return [
        _day(day=day, views=found, reading=reading) for day, found in by_day.items()
    ]


def _day(*, day: str, views: list[CastView], reading: Reading) -> Entry:
    casts = [_cast(view=view, reading=reading, streak=(view,)) for view in views]
    return _fold(
        Entry(
            key=f"d:{day}",
            kind="day",
            name=day,
            counts=sum((entry.counts for entry in casts), Counts()),
            views=tuple(views),
            children=tuple(casts),
        ),
        reading.toggled,
    )


# A line a cast kept open hangs under is never folded.
def _folds(reading: Reading, views: Sequence[CastView]) -> AbstractSet[str]:
    if any(view.hello.cast_id == reading.kept_open for view in views):
        return frozenset()
    return reading.toggled


def _project(
    *, key: str, views: list[CastView], reading: Reading, now: datetime
) -> Entry:
    by_ritual: dict[str, list[CastView]] = {}
    for view in views:
        by_ritual.setdefault(view.hello.ritual, []).append(view)
    going: list[Entry] = []
    past: list[Entry] = []
    for _, ritual_views in sorted(by_ritual.items()):
        current, before = _streak_lines(views=ritual_views, reading=reading, now=now)
        ritual = ritual_key(ritual_views[0])
        if current:
            going.append(_ritual(key=ritual, lines=current, reading=reading))
        if before:
            past.append(
                _ritual(key=finished_key(ritual), lines=before, reading=reading)
            )
    lines = [*going]
    if past:
        lines.append(
            _finished(key=finished_key(key), rituals=past, toggled=reading.toggled)
        )
    project = views[0].hello.project
    return _fold(
        Entry(
            key=key,
            kind="project",
            name=named(project),
            project=project,
            counts=sum((entry.counts for entry in lines), Counts()),
            views=tuple(sorted(views, key=_started, reverse=True)),
            children=tuple(lines),
        ),
        _folds(reading, views),
    )


def _finished(*, key: str, rituals: list[Entry], toggled: AbstractSet[str]) -> Entry:
    views = [view for ritual in rituals for view in ritual.views]
    return _fold(
        Entry(
            key=key,
            kind="finished",
            name="finished",
            counts=sum((entry.counts for entry in rituals), Counts()),
            views=tuple(sorted(views, key=_started, reverse=True)),
            children=tuple(rituals),
        ),
        toggled,
    )


# `lines` are cast lines of one ritual, newest first, each with its streak.
def _ritual(*, key: str, lines: list[Entry], reading: Reading) -> Entry:
    views = [view for entry in lines for view in entry.streak]
    return _fold(
        Entry(
            key=key,
            kind="ritual",
            name=views[0].hello.ritual,
            counts=sum((entry.counts for entry in lines), Counts()),
            views=tuple(sorted(views, key=_started, reverse=True)),
            children=tuple(lines),
        ),
        _folds(reading, views),
    )


# The streaks of one ritual as cast lines, newest first: those with anything
# under them that still runs or asks, then those that ended.
def _streak_lines(
    *, views: list[CastView], reading: Reading, now: datetime
) -> tuple[list[Entry], list[Entry]]:
    by_args: dict[str, list[CastView]] = {}
    for view in views:
        by_args.setdefault(said_args(view), []).append(view)

    found = [streak for same in by_args.values() for streak in streaks(same, now=now)]
    going: list[Entry] = []
    past: list[Entry] = []
    for streak in sorted(found, key=_newest_started, reverse=True):
        first = streak[0]
        entry = _cast(view=first, reading=reading, streak=streak)
        (going if _alive(entry.counts) else past).append(entry)
    return going, past


# A cast with nothing to say of now is folded over its whole rite tree until
# it is opened; one that has no rites has nothing to open.
def _cast(*, view: CastView, reading: Reading, streak: tuple[CastView, ...]) -> Entry:
    cast_id = view.hello.cast_id
    opened = cast_key(cast_id) in reading.toggled or cast_id == reading.kept_open
    now = [] if opened else _now(view)
    return Entry(
        key=cast_key(cast_id),
        kind="cast",
        name="",
        counts=sum((_counts(stood) for stood in streak), Counts()),
        folded=not opened and not now and bool(view.rites),
        view=view,
        streak=streak,
        children=tuple(now or rite_tree(view, reading.toggled)),
    )


def _counts(view: CastView) -> Counts:
    counted = live(view) or view.waiting or (view.failed and not view.seen)
    return Counts([word(view)] if counted else [])


# The rite that says what the cast is doing: the one that asks, else the
# innermost one still running. The ones before it are `…`, so a cast reads as
# one line of what is happening however many steps it has behind it.
def _now(view: CastView) -> list[Entry]:
    if (rite := _asking(view) or innermost(view)) is None:
        return []
    entries = [_rite(view, rite, (), frozenset())]
    if len(view.rites) > 1:
        cast_id = view.hello.cast_id
        entries.insert(
            0,
            Entry(
                key=f"…:{cast_id}", kind="more", name="…", counts=Counts(), view=view
            ),
        )
    return entries


def _asking(view: CastView) -> RiteView | None:
    for prompt in view.waiting.values():
        if (rite := view.rites.get(prompt.request.rite_id or "")) is not None:
            return rite
    return None


# Each rite under its parent, in the order they began. One whose parent never
# arrived hangs off the cast rather than going missing, and so does the first
# rite of a loop with no way in; a loop is cut where it would close, so the
# tree is its own bound.
def rite_tree(view: CastView, folded: AbstractSet[str] = frozenset()) -> list[Entry]:
    children: dict[str | None, list[RiteView]] = {}
    for rite in view.rites.values():
        parent = rite.started.parent_id
        children.setdefault(parent if parent in view.rites else None, []).append(rite)
    seen: set[str] = set()

    def grow(rite: RiteView) -> Entry:
        seen.add(rite.started.rite_id)
        under = [
            grow(child)
            for child in children.get(rite.started.rite_id, [])
            if child.started.rite_id not in seen
        ]
        return _rite(view, rite, tuple(under), folded)

    # Checked one at a time, so a rite an earlier one grew is passed over.
    roots = [*children.get(None, []), *view.rites.values()]
    return [grow(rite) for rite in roots if rite.started.rite_id not in seen]


def _rite(
    view: CastView, rite: RiteView, under: tuple[Entry, ...], folded: AbstractSet[str]
) -> Entry:
    cast_id = view.hello.cast_id
    return _fold(
        Entry(
            key=f"t:{cast_id}:{rite.started.rite_id}",
            kind="rite",
            name=rite.started.name,
            counts=Counts(),
            view=view,
            rite=rite,
            children=under,
        ),
        folded,
    )


def _fold(entry: Entry, folded: AbstractSet[str]) -> Entry:
    if entry.key not in folded:
        return entry
    return replace(entry, folded=True)


# The lines a window opens with toggled, for a tree of at most `rows` lines:
# the most of these that fits. Every running cast open to its whole rite tree;
# then `finished` folded too; then the running casts back to one line; then
# every project where nothing runs folded as well; then every project folded,
# which is taken when nothing fits.
def fitted(
    *, casts: Sequence[CastView], reading: Reading, now: datetime, rows: int
) -> set[str]:
    def lines_with(toggled: set[str]) -> list[Entry]:
        return _lines(casts=casts, reading=replace(reading, toggled=toggled), now=now)

    lines = lines_with(set())
    running = {
        entry.key
        for entry in lines
        if entry.kind == "cast" and entry.view is not None and live(entry.view)
    }
    finished = {entry.key for entry in lines if entry.kind == "finished"}
    projects = {entry.key for entry in lines if entry.kind == "project"}
    idle = {
        entry.key
        for entry in lines
        if entry.kind == "project" and not _alive(entry.counts)
    }
    tried = (running, running | finished, finished, finished | idle, projects)
    return next((folds for folds in tried if len(lines_with(folds)) <= rows), tried[-1])


# The lines `f` leaves toggled: every line that holds casts, folded; when they
# all are, none, so every line is back to how it starts.
def folded_all(
    *, casts: Sequence[CastView], reading: Reading, now: datetime
) -> set[str]:
    lines = _lines(casts=casts, reading=replace(reading, toggled=set()), now=now)
    folds = {entry.key for entry in lines if entry.kind in _HOLDS_CASTS}
    return set() if folds <= reading.toggled else folds


def _lines(
    *, casts: Sequence[CastView], reading: Reading, now: datetime
) -> list[Entry]:
    return [entry for entry, _ in walked(contents(casts, reading, now))]


# Every line in reading order, with the key of the line it hangs under.
def walked(entries: Sequence[Entry]) -> list[tuple[Entry, str | None]]:
    lines: list[tuple[Entry, str | None]] = []

    def walk(entry: Entry, parent: str | None) -> None:
        lines.append((entry, parent))
        for child in entry.shown:
            walk(child, entry.key)

    for entry in entries:
        walk(entry, None)
    return lines
