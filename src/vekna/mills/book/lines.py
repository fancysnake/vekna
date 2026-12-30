from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from vekna.pacts.casts import CastView, Counts, Entry, RiteStatus, RiteView, Word
from vekna.wire import SHORT_ID, DecideRequested, allowed_answers

from .words import began, clipped, clock, ended, given, live, printable, tallied, word

# How a piece of a line is to look, said by what it means: each surface has its
# own colours for these.
Look = Literal[
    "plain",
    "dim",
    "bold",
    "medium",
    "asks",
    "running",
    "child",
    "recovering",
    "done",
    "failed",
    "alarm",
]


@dataclass(frozen=True)
class Piece:
    text: str
    look: Look = "plain"


# A tree row holds the first line of an error, cut to this: the whole of it is
# on the right page, where it wraps.
_ERROR = 32
# The glyph and its look carry the status; a waiting cast is the loudest thing
# on screen because it is the one that cannot go on without the operator.
_CAST: dict[Word, Piece] = {
    "queued": Piece("…", "dim"),
    "running": Piece("▶", "running"),
    "waiting": Piece("⏸", "asks"),
    "on child": Piece("◷", "child"),
    "recovering": Piece("↻", "recovering"),
    "done": Piece("✓", "done"),
    "failed": Piece("✗", "failed"),
    "aborted": Piece("⚠", "failed"),
}
_RITE: dict[RiteStatus, Piece] = {
    "running": Piece("▶", "running"),
    "ok": Piece("✓", "done"),
    "reported": Piece("✗", "failed"),
    "error": Piece("✗", "failed"),
    "cancelled": Piece("⊘", "dim"),
}
_HERE = "◆"
_LOUD: frozenset[Word] = frozenset({"failed", "aborted"})


def glyph(said: Word) -> str:
    return _CAST[said].text


# A count has the look of its glyph. A cast that failed is what the operator
# acts on, so its count is louder.
def count_look(said: Word) -> Look:
    return "alarm" if said in _LOUD else _CAST[said].look


# A cast marked seen keeps its glyphs and loses their look.
def _seen(view: CastView, piece: Piece) -> Piece:
    return Piece(piece.text, "dim") if view.seen else piece


def cast_glyph(view: CastView) -> Piece:
    return _seen(view, _CAST[word(view)])


# What still happens under a fold, in the words and the order of the bottom
# line, each count in the look of its glyph.
def tally(counts: Counts) -> list[Piece]:
    if not (shown := tallied(counts)):
        return []
    pieces = [Piece(" (", "dim")]
    for index, (count, said) in enumerate(shown):
        if index:
            pieces.append(Piece(", ", "dim"))
        pieces.append(Piece(f"{count} {said}", count_look(said)))
    return [*pieces, Piece(")", "dim")]


# A cast line says when it began, in the history view when it ended.
# `here` is the project a ritual started from the window runs in, marked among
# every project; none while the window shows that project alone.
def line(
    entry: Entry, now: datetime, *, history: bool = False, here: str | None = None
) -> list[Piece]:
    view, rite = entry.view, entry.rite
    if rite is not None and view is not None:
        pieces = _rite_line(view, rite, now)
    elif entry.kind == "more":
        pieces = [Piece("…", "dim")]
    elif view is not None:
        pieces = _cast_line(view, now=now, history=history)
        if len(entry.streak) > 1:
            pieces.append(Piece(f"  x{len(entry.streak)}", "dim"))
    else:
        pieces = _group_line(entry, here)
    # A cast's own glyph already says what its fold would.
    if (entry.folded and entry.kind != "cast") or entry.kind == "project":
        pieces += tally(entry.counts)
    # A surface gives an arrow only to a line with lines under it, which a
    # fold has none of, so the fold says so itself.
    if entry.folded:
        pieces.insert(0, Piece("▸ "))
    return pieces


def _group_line(entry: Entry, here: str | None) -> list[Piece]:
    if entry.kind == "finished":
        return [Piece(entry.name, "dim")]
    pieces = [
        Piece(entry.name, "bold" if entry.kind in {"project", "day"} else "plain")
    ]
    if entry.kind == "project" and entry.project == here:
        pieces.append(Piece(f" {_HERE}"))
    return pieces


def ended_said(view: CastView) -> str:
    return f"{ended(view).astimezone():%H:%M}  {view.hello.ritual}"


def _cast_line(view: CastView, *, now: datetime, history: bool) -> list[Piece]:
    said = ended_said(view) if history else began(view, now)
    pieces = [
        cast_glyph(view),
        Piece(" "),
        Piece(said, "asks" if view.waiting else "plain"),
        Piece(f"  {view.hello.cast_id[:SHORT_ID]}", "dim"),
    ]
    if view.waiting:
        # The glyph says the status; `asks` marks a line with the question.
        pieces.append(Piece("  asks", "asks"))
    return pieces


def took(view: CastView, rite: RiteView, now: datetime) -> str:
    until = view.rite_finished_at(rite) or now
    return clock((until - rite.started.started_at).total_seconds())


def _rite_line(view: CastView, rite: RiteView, now: datetime) -> list[Piece]:
    pieces = [
        _seen(view, _RITE[view.rite_status(rite)]),
        Piece(" "),
        Piece(
            rite.started.name,
            "medium" if rite.started.category == "medium" else "plain",
        ),
        Piece(given(rite), "dim"),
        Piece(f"  {took(view, rite, now)}", "dim"),
    ]
    if rite.error is not None:
        error = f"  {clipped(printable(rite.error), _ERROR)}"
        pieces.append(Piece(error, "dim" if view.seen else "failed"))
    if any(
        prompt.request.rite_id == rite.started.rite_id
        for prompt in view.waiting.values()
    ):
        pieces.append(Piece("  asks", "asks"))
    return pieces


# The right page's output: what the rite under the cursor and every rite under
# it wrote, or for a cast what all its rites wrote, in the order they began.
# Why a cast ended follows it.
def output(entry: Entry | None) -> list[str]:
    if entry is None or entry.view is None:
        return []
    return cast_output(entry.view, entry.rite)


# The same for a cast on its own: `picked` is the rite chosen under it, if any.
def cast_output(view: CastView, picked: RiteView | None = None) -> list[str]:
    wrote = [rite for rite in view.rites.values() if rite.deltas]
    if picked is not None:
        wrote = [rite for rite in wrote if _within(view, rite, picked)]
    said: list[str] = []
    for rite in wrote:
        # One rite's output needs no name over it: the line picked says it.
        if len(wrote) > 1:
            said.append(f"── {rite.started.name}{given(rite)}")
        said += rite.deltas
    if picked is None and view.detail and not live(view):
        said += ["", *view.detail.splitlines()]
    return [printable(text) for text in said]


def _within(view: CastView, rite: RiteView, picked: RiteView) -> bool:
    return rite is picked or any(above is picked for above in view.ancestors(rite))


# A question as it follows a cast's output: what is asked, then the answers it
# takes and `note`, which is what the surface has to say about who answers.
def asked(request: DecideRequested, note: str = "") -> list[str]:
    said = printable(request.prompt).splitlines() or [""]
    allowed = allowed_answers(options=request.options, free=request.free)
    takes = " | ".join(allowed) if allowed is not None else "any answer"
    return [f"? {said[0]}", *(f"  {more}" for more in said[1:]), f"    {takes}{note}"]
