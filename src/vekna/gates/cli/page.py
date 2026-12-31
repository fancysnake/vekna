from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import assert_never

from rich.text import Text
from textual.content import Content

from vekna.mills.book.contents import rite_tree, walked
from vekna.mills.book.lines import (
    Look,
    Piece,
    asked,
    cast_glyph,
    cast_output,
    count_look,
    ended_said,
    glyph,
    line,
    took,
)
from vekna.mills.book.words import (
    began,
    carried,
    counted,
    elapsed,
    ended,
    labelled,
    printable,
    tallied,
    top_prompt,
    word,
)
from vekna.pacts.casts import Bookmark, CastView, Counts, Entry, Prompt, RiteView, named
from vekna.wire import SHORT_ID, CastHello

# What each look of a piece is in a terminal.
_STYLE: dict[Look, str] = {
    "plain": "",
    "dim": "dim",
    "bold": "bold",
    "medium": "italic",
    "asks": "bold yellow",
    "running": "cyan",
    "child": "blue",
    "recovering": "yellow",
    "done": "green",
    "failed": "red",
    "alarm": "bold red",
}
_ASKS = "bold yellow"
_ALL = "all"
_TAB_KEYS = "`123456789"
# The tab the window is on: its name filled, what follows it on a paler fill.
_TAB_ON = "bold $text on $primary"
_TAB_ON_REST = " on $primary-muted"
NO_CAST = "no cast here — c starts one"
LEAVES = "esc leaves"


def _styled(pieces: Sequence[Piece]) -> Text:
    return Text.assemble(*((piece.text, _STYLE[piece.look]) for piece in pieces))


def _cast_glyph(view: CastView) -> Text:
    return _styled([cast_glyph(view)])


def where(root: str) -> str:
    path, home = Path(root), Path.home()
    return str(Path("~", path.relative_to(home))) if path.is_relative_to(home) else root


# Who answers a prompt, as this window sees it: a claim id it minted is its own.
def holder(view: CastView, prompt: Prompt, mine: set[str]) -> str:
    if prompt.claim_id is None:
        return "asked at its terminal" if not view.hello.wired else "open"
    return "taken over here" if prompt.claim_id in mine else "claimed elsewhere"


# The tabs in one line, each after the key that turns to it, which the first
# ten have: every project, then each bookmark as the project, the ritual of its
# one cast, and each count of its casts behind the glyph a cast line has. `on`
# is the project the window shows, whose tab is the filled one; none fills the
# first.
def ribbons(marks: Sequence[Bookmark], on: str | None) -> Content:
    parts: list[tuple[str, str]] = []
    for at, mark in enumerate((None, *marks)):
        chosen = (mark.project if mark else None) == on
        rest = _TAB_ON_REST if chosen else ""
        name = named(mark.project) if mark else _ALL
        key = f" {_TAB_KEYS[at : at + 1]}".rstrip()
        parts += [("│" * bool(parts), "dim"), (key, f"dim{rest}")]
        parts.append((f" {name} ", _TAB_ON if chosen else ""))
        if mark is not None and mark.ritual:
            parts.append((f"{mark.ritual} ", f"dim{rest}"))
        parts += [
            (f"{glyph(said)}{count} ", _STYLE[count_look(said)] + rest)
            for count, said in tallied(mark.counts if mark else Counts())
        ]
    return Content.assemble(*parts)


def line_text(
    entry: Entry, now: datetime, *, history: bool = False, here: str | None = None
) -> Text:
    return _styled(line(entry, now, history=history, here=here))


def _flags(hello: CastHello) -> str:
    return " ".join(f"--{name} {value}" for name, value in hello.components.items())


# The right page's top for a cast taken over: which cast, how to leave it, and
# whether any output is under it. The cast's rites are on the left page.
def taken_head(view: CastView) -> Text:
    wrote = any(rite.deltas for rite in view.rites.values())
    return Text.assemble(
        (f" ◆ taken over · {labelled(view.hello)} ", "bold reverse"),
        (f" {LEAVES}\n", "dim"),
        ("output" if wrote else "no output yet", "dim"),
    )


# The right page's top: what the line under the cursor is, in full.
def head(
    entry: Entry | None, *, branches: dict[str, str | None], now: datetime
) -> Text:
    if entry is None:
        return Text(NO_CAST)
    view, rite = entry.view, entry.rite
    if rite is not None and view is not None:
        return _rite_head(view, rite, now)
    if view is not None:
        text = _cast_head(view, branches, now)
        if len(entry.streak) > 1:
            since = f"{ended(entry.streak[-1]).astimezone():%a %H:%M}"
            text.append(
                f"\nx{len(entry.streak)} — every cast since {since} ended like this"
            )
        return text
    return _group_head(entry, branches, now)


def _group_head(entry: Entry, branches: dict[str, str | None], now: datetime) -> Text:
    match entry.kind:
        case "ritual" | "finished":
            return _ritual_head(entry, now)
        case "day":
            return _day_head(entry, now)
        case "project":
            return _project_head(entry, branches)
        case "cast" | "more" | "rite":
            return Text(NO_CAST)
        case _:
            assert_never(entry.kind)


def _project_head(entry: Entry, branches: dict[str, str | None]) -> Text:
    root = entry.views[0].hello.project_root
    return Text.assemble(
        (entry.name, "bold"),
        (f"\n{branches.get(root) or '—'} · {where(root)}", "dim"),
        f"\n{counted(entry.views)}",
    )


def _ritual_head(entry: Entry, now: datetime) -> Text:
    text = Text(entry.name, "bold")
    for view in entry.views:
        text.append("\n")
        text.append_text(_cast_glyph(view))
        text.append(f" {began(view, now):<12} {view.hello.cast_id[:SHORT_ID]}  ")
        text.append(f"{word(view):<10} {elapsed(view, now):>7}  ", "dim")
        text.append(_flags(view.hello))
    return text


def _day_head(entry: Entry, now: datetime) -> Text:
    text = Text(entry.name, "bold")
    for view in entry.views:
        text.append("\n")
        text.append_text(_cast_glyph(view))
        text.append(f" {ended_said(view)}  {view.hello.cast_id[:SHORT_ID]}  ")
        text.append(f"{word(view):<10} {elapsed(view, now):>7}  ", "dim")
        text.append(_flags(view.hello))
    return text


def _cast_head(view: CastView, branches: dict[str, str | None], now: datetime) -> Text:
    hello = view.hello
    root = hello.project_root
    text = Text.assemble(
        (f"{hello.ritual}  {hello.cast_id[:SHORT_ID]}", "bold"),
        f"  {word(view)}{' · seen' if view.seen else ''}"
        f"  {elapsed(view, now)}{carried(hello)}",
        (f"\n{branches.get(root) or '—'} · {where(root)}", "dim"),
    )
    if flags := _flags(hello):
        text.append(f"\n{flags}", "dim")
    if view.blocked is not None:
        blocked, reason = view.blocked, printable(view.blocked.reason)
        text.append(f"\ntree {blocked.path} left blocked: {reason}", "red")
    depth: dict[str, int] = {}
    for entry, parent in walked(rite_tree(view)):
        depth[entry.key] = depth.get(parent or "", -1) + 1
        text.append("\n" + "  " * depth[entry.key])
        text.append_text(line_text(entry, now))
    return text


def _rite_head(view: CastView, rite: RiteView, now: datetime) -> Text:
    text = Text.assemble(
        (rite.started.name, "bold"),
        f"  {view.rite_status(rite)}  {took(view, rite, now)}",
    )
    if rite.started.summary:
        text.append(f"\n{printable(rite.started.summary)}")
    if rite.error is not None:
        text.append(f"\n{printable(rite.error)}", "red")
    return text


# The output of a cast taken over ends with the question the answer line
# answers: the oldest one open.
def taken_output(view: CastView, mine: set[str]) -> list[str]:
    lines = cast_output(view)
    if (prompt := top_prompt(view)) is None:
        return lines
    elsewhere = prompt.claim_id is not None and prompt.claim_id not in mine
    note = " · claimed elsewhere" if elsewhere else ""
    return [*lines, *asked(prompt.request, note)]
