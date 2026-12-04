from collections.abc import Sequence
from datetime import UTC, datetime

from vekna.pacts.casts import (
    CastView,
    CastWords,
    DamagedRun,
    RiteStatus,
    RiteView,
    Run,
    named,
)
from vekna.wire import SHORT_ID, DecideRequested, RunRecord, allowed_answers

_CAST_GLYPH = {
    "queued": "…",
    "running": "▶",
    "ok": "✓",
    "error": "✗",
    "disconnected": "⚠",
}
_RITE_GLYPH: dict[RiteStatus, str] = {
    "running": "▶",
    "ok": "✓",
    "reported": "✗",
    "error": "✗",
    "cancelled": "⊘",
}
_WAITING = "⏸"
_MEDIUM = "↳"
_GAP = "◌"
_DAMAGED = "?"
_HOME = "\x1b[H\x1b[2J"
_LIST_KEYS = "number to drill in · c <ritual> to cast · {scope} · q to quit"
_TO_GLOBAL = "g every project"
_TO_PROJECT = "p this project"
_EVERY = "all projects"
_CAST_KEYS = "b back · q quit"
_ANSWER_KEYS = "a <answer> · b back · q quit"
_TAKES_OVER = "asked on its own terminal — answering here takes it over"
_DELTA_TAIL = 12
# A daemon left up holds every cast it has ever heard, and what an operator
# came to look at is the ones still going. Every running cast shows whatever
# else is on screen; the finished ones fill what is left, and `vekna log` has
# the rest.
_SHOWN = 12
_STATUS = len("recovering")
_RITUAL = 15
_PROJECT = 10
_NOW = 44
_HEAD = (
    f"  #  {'cast':<{SHORT_ID}}  {'ritual':<{_RITUAL}}  {'project':<{_PROJECT}}"
    f"  {'status':<{_STATUS}}  {'elapsed':>7}  steps  now"
)


# The casts of one project, or of all of them when there is none to keep to.
def scoped(casts: Sequence[CastView], project: str | None) -> list[CastView]:
    if project is None:
        return list(casts)
    return [view for view in casts if view.hello.project == project]


def _steps_done(view: CastView) -> int:
    return sum(
        1
        for rite in view.rites.values()
        if rite.started.category == "step" and view.rite_status(rite) != "running"
    )


# Depth by walking parents rather than by remembering one: a rite's place in the
# tree is its parent chain, and the daemon is handed the rites in the order they
# began, not in the shape they make.
def _depth(rite: RiteView, view: CastView) -> int:
    return sum(1 for _ in view.ancestors(rite))


# What the prompt will take. One run by hand is reading its own terminal too,
# and an answer from here takes it over.
def _how(view: CastView, request: DecideRequested) -> str:
    allowed = allowed_answers(options=request.options, free=request.free)
    takes = "a <anything>" if allowed is None else f"a {'|'.join(allowed)}"
    return takes if view.hello.wired else f"{takes}; {_TAKES_OVER}"


def _waiting_lines(view: CastView) -> list[str]:
    if not view.waiting:
        return []
    return [
        "",
        *(
            f" {_WAITING} {request.prompt}   ({_how(view, request)})"
            for request in (prompt.request for prompt in view.waiting.values())
        ),
    ]


# Why a cast ended the way it did is here and not in the listing: a failure's
# text is a whole traceback's worth in one string, and the listing is a table
# read across ten casts at once.
def _detail_lines(view: CastView) -> list[str]:
    lines = view.detail.splitlines() if view.detail else []
    if (blocked := view.blocked) is not None:
        lines.append(f"tree {blocked.path} left blocked: {blocked.reason}")
    return ["", *(f" {line}" for line in lines)] if lines else []


# A run the daemon could not write part of is still a run, and still resumable
# — it picks up at the last rite that landed. What it is not is complete, and
# the log is the only place an operator finds that out.
def _lost(record: RunRecord) -> str:
    return f"  {_GAP} gap" if record.gapped else ""


# Whoever is blocked on a human first, then what is still going, then what is
# waiting for a slot, then the ones that ended, newest first: a cast that ended
# an hour ago is not what the view is for, and one sitting on a question is the
# whole reason to look at it.
# Shared with the dashboard rather than done at paint time, because the number
# an operator types is a position in this order.
def ordered(casts: Sequence[CastView]) -> list[CastView]:
    running = [view for view in casts if view.status == "running"]
    queued = [view for view in casts if view.status == "queued"]
    done = [view for view in casts if view.status not in {"running", "queued"}]
    asking = [view for view in running if view.waiting]
    working = [view for view in running if not view.waiting]
    return [*asking, *working, *queued, *reversed(done)]


# The line view and `vekna log`, in the words every surface shares.
class LineView:
    def __init__(self, words: CastWords) -> None:
        self.words = words

    # Text a ritual wrote reaches a column — a prompt, a step's name — so every one
    # of them is cut to its width. Left whole, one long name pushes the columns of
    # its own row sideways and the listing stops being a table.
    def _fit(self, text: str, width: int) -> str:
        return self.words.clipped(self.words.printable(text), width).ljust(width)

    # The one free column, and what it says depends on what the cast needs from the
    # operator. A waiting cast needs an answer, so it shows the question; an aborted
    # one needs restarting, so it shows the command that does it; a running one is
    # read to see whether it is stuck, so it shows the step, what the step is doing,
    # and how long that has been true. A cast that ended cleanly needs nothing.
    def _now(self, view: CastView, now: datetime) -> str:
        if (prompt := self.words.top_prompt(view)) is not None:
            return prompt.request.prompt
        if view.on_children:
            return "on " + ", ".join(
                request.child[:SHORT_ID] for request in view.on_children.values()
            )
        if view.status == "disconnected":
            return f"vekna cast --continue {view.hello.cast_id[:SHORT_ID]}"
        if (step := self.words.innermost(view, "step")) is None:
            return ""
        medium = self.words.innermost(view, "medium")
        doing = (
            f"{step.started.name} · {medium.started.name}"
            if medium
            else step.started.name
        )
        took = self.words.clock((now - step.started.started_at).total_seconds())
        return f"{doing}  {took}"

    def _line(self, index: int, view: CastView, now: datetime) -> str:
        return (
            f" {index:>2}  {view.hello.cast_id[:SHORT_ID]:<{SHORT_ID}}"
            f"  {self._fit(view.hello.ritual, _RITUAL)}"
            f"  {self._fit(named(view.hello.project), _PROJECT)}"
            f"  {self.words.word(view):<{_STATUS}}"
            f"  {self.words.elapsed(view, now):>7}  {_steps_done(view):>5}"
            f"  {self._fit(self._now(view, now), _NOW)}".rstrip()
        )

    # Every running cast is on screen whatever else is: they are what the view is
    # for, and a machine running fifteen at once is exactly when it matters. What is
    # left of the screenful goes to the ones that ended, newest first.
    def _shown(self, casts: Sequence[CastView]) -> Sequence[CastView]:
        going = sum(1 for view in casts if self.words.live(view))
        return casts[: max(going, _SHOWN)]

    def _listing(self, casts: Sequence[CastView], now: datetime) -> list[str]:
        if not casts:
            return [
                "",
                " no casts — `c <ritual>` here, or `vekna cast <ritual>` anywhere",
                "",
            ]
        shown = self._shown(casts)
        lines = [self._line(index, view, now) for index, view in enumerate(shown, 1)]
        if (hidden := len(casts) - len(shown)) > 0:
            lines.append(f" … {hidden} older — `vekna log` has them all")
        return ["", _HEAD, *lines, ""]

    def _rite_line(self, view: CastView, rite: RiteView, pad: str) -> str:
        status = view.rite_status(rite)
        medium = rite.started.category == "medium" and status in {"running", "ok"}
        mark = _MEDIUM if medium else _RITE_GLYPH[status]
        said = "" if rite.error is None else f"  — {self.words.printable(rite.error)}"
        name = self.words.printable(rite.started.name)
        return f" {pad}{mark} {name}{self.words.given(rite)}{said}"

    def _rite_lines(self, view: CastView) -> list[str]:
        lines: list[str] = []
        for rite in view.rites.values():
            pad = "  " * _depth(rite, view)
            lines.append(self._rite_line(view, rite, pad))
            if view.rite_status(rite) == "running":
                tail = list(rite.deltas)[-_DELTA_TAIL:]
                lines += [f" {pad}    {self.words.printable(line)}" for line in tail]
        return lines

    def _drilled(self, view: CastView, now: datetime) -> list[str]:
        header = (
            f"vekna — {view.hello.ritual}  {view.hello.project_root}"
            f"  {self.words.word(view)}  {self.words.elapsed(view, now)}"
            f"  {view.hello.cast_id[:SHORT_ID]}{self.words.carried(view.hello)}"
        )
        return [
            header,
            "",
            *self._rite_lines(view),
            *_waiting_lines(view),
            *_detail_lines(view),
            "",
        ]

    # `vekna log` reads the journal rather than the daemon: the daemon writes
    # every cast it sees to disk as it sees it, so what is on disk is what it knows,
    # and a listing needs no socket at all.
    def listing(self, records: Sequence[Run]) -> str:
        if not records:
            return "no casts recorded\n"
        return "".join(self._row(record) for record in records)

    # `vekna log <cast>`: one cast read back out of the journal, for finding out
    # why it ended as it did. Its rites, why it ended, then what each rite that did
    # not end well wrote — the tail the view keeps of it, which is where a failure
    # says what it was. A journal with no goodbye is a cast that crashed, or one
    # still going: it says no end was recorded, and counts to the last thing the
    # journal dated rather than to a clock that would run on with every read.
    def recorded(self, view: CastView) -> str:
        status = "no end recorded" if self.words.live(view) else self.words.word(view)
        header = (
            f"vekna log — {view.hello.ritual}  {view.hello.project_root}"
            f"  {status}  {self.words.elapsed(view, view.last_seen)}"
            f"  {view.hello.cast_id[:SHORT_ID]}{self.words.carried(view.hello)}"
        )
        lines = [
            header,
            "",
            *(
                self._rite_line(view, rite, "  " * _depth(rite, view))
                for rite in view.rites.values()
            ),
            *_detail_lines(view),
            "",
        ]
        for rite in view.rites.values():
            if view.rite_status(rite) != "ok" and rite.deltas:
                name = self.words.printable(rite.started.name)
                lines += [
                    f"── {name} ({view.rite_status(rite)}) ──",
                    *(self.words.printable(line) for line in rite.deltas),
                    "",
                ]
        return "\n".join(lines) + "\n"

    # In the reader's own time: the record carries UTC, and an operator east of
    # it reading a bare wall clock has no way to tell.
    # A damaged run is a row with its id and its directory's time and nothing else,
    # because nothing else survived — and a run that lost its record is exactly
    # what an operator runs `vekna log` after a crash to find out about.
    def _row(self, record: Run) -> str:
        if isinstance(record, DamagedRun):
            return (
                f"{record.cast_id[:SHORT_ID]}  {_DAMAGED}  {'damaged':<16}"
                f"  {record.seen_at.astimezone():%Y-%m-%d %H:%M}\n"
            )
        return (
            f"{record.hello.cast_id[:SHORT_ID]}  {_CAST_GLYPH[record.status]}"
            f"  {record.hello.ritual:<16}"
            f"  {record.hello.started_at.astimezone():%Y-%m-%d %H:%M}"
            f"  {record.hello.project_root}{self.words.carried(record.hello)}"
            f"{_lost(record)}\n"
        )

    # One string, painted over the top of the last one. A terminal that can only be
    # written to forwards is what the CLI surface has; the Textual dashboard in
    # issue #107 is where partial redraws belong.
    # `listed` is what the view numbers — already `scoped` and `ordered` — and
    # `project` the one it is scoped to, `None` being every project.
    def paint(
        self,
        *,
        listed: Sequence[CastView],
        focus: str | None,
        project: str | None,
        note: str = "",
        now: datetime | None = None,
    ) -> str:
        at = now if now is not None else datetime.now(UTC)
        found = [view for view in listed if view.hello.cast_id == focus]
        if focus is not None and found:
            body = self._drilled(found[0], at)
            keys = _ANSWER_KEYS if found[0].waiting else _CAST_KEYS
        else:
            where = _EVERY if project is None else named(project)
            body = [
                f"vekna — {self.words.counted(listed)}  ({where})",
                *self._listing(listed, at),
            ]
            keys = _LIST_KEYS.format(
                scope=_TO_PROJECT if project is None else _TO_GLOBAL
            )
        lines = [*body, f" {note}" if note else "", f" {keys}"]
        return _HOME + "\n".join(lines) + "\n"
