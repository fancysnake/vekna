from collections.abc import Sequence

from rich.text import Text
from textual.geometry import Size
from textual.widgets import Log, Static
from typing_extensions import override

from vekna.pacts.casts import Bookmark

from .page import ribbons


# A line told what it already shows lays the whole screen out again.
def put(line: Static, content: str | Text) -> None:
    if line.content != content:
        line.update(content)


# The bar of bookmarks on the top line, hidden while there is none. One wider
# than the window is cut, never scrolled.
class Ribbons(Static):
    DEFAULT_CSS = """
    Ribbons {
        display: none; height: 1; padding: 0 1;
        text-wrap: nowrap; text-overflow: ellipsis;
    }
    """

    def show(self, marks: Sequence[Bookmark], on: str | None) -> None:
        self.display = bool(marks)
        put(self, ribbons(marks, on))


# How many rows went off the top of `old` for the rest of it to begin `new`:
# a rite keeps the end of what it wrote. None when `new` does not carry on
# from `old`.
def _moved_up(old: Sequence[str], new: Sequence[str]) -> int | None:
    for off in range(len(old) if new else 0):
        if old[off] == new[0] and old[off:] == new[: len(old) - off]:
            return off
    return None


# The output of the line under the cursor. A line wider than the pane is drawn
# over as many rows as it needs, so `lines` holds rows, not what was said. The
# rows are cut for the width the pane has when they are shown. The pane keeps
# what it was told to show and draws it again when its width changes; cutting
# rows is slow for a long output, so what was drawn at that width stays, and
# output that carries on from it only adds its new rows. It
# follows its newest line unless the operator scrolled up off the line it was
# left on when it last followed; reaching the end starts it again. It keeps
# following when the page above it grows and pushes the end further down.
# `page` names what is shown: another page follows from its end again.
class Output(Log):
    DEFAULT_CSS = """
    Output { overflow-x: hidden; }
    """

    _said: tuple[str, ...] = ()
    _drawn: tuple[tuple[str, ...], int] | None = None
    # The rows each line was cut into at the width drawn: a pane that follows
    # a running cast is given the same lines again on every paint.
    _cut: dict[str, tuple[str, ...]] | None = None
    _page: str | None = None
    _following: bool = True
    _left_at: float = 0

    def show(self, *, page: str | None, said: list[str]) -> None:
        if page != self._page:
            self._page, self._following = page, True
        else:
            self._follows()
        self._said = tuple(said)
        self._draw()
        if self._following:
            self.call_after_refresh(self._to_end, self.scroll_y)

    # A layout that lands after the last scroll to the end leaves the pane short
    # of its newest line.
    def keep_end(self) -> None:
        if self._follows():
            self._to_end(self.scroll_y)

    # The pane draws its rows in the layout that resized it, so it sees the page
    # once, after Textual has pulled the scroll up to the old rows' end and the
    # new rows are in. A pull is no scroll of the operator's: the follow is read
    # before it, while the scroll is still theirs, and kept after.
    @override
    def _size_updated(
        self, size: Size, virtual_size: Size, container_size: Size, layout: bool = True
    ) -> bool:
        if changed_size := size != self._size:
            self._follows()
        changed = super()._size_updated(size, virtual_size, container_size, layout)
        if changed_size:
            self._draw()
            if self._following:
                self._left_at = self.scroll_y
                self.call_after_refresh(self._to_end, self.scroll_y)
        return changed

    def _draw(self) -> None:
        # A pane with no room draws nothing; the resize that gives it room draws.
        if (width := self.scrollable_content_region.width) < 1:
            return
        if self._drawn == (self._said, width):
            return
        resized = self._drawn is None or self._drawn[1] != width
        self._drawn = (self._said, width)
        was = (not resized and self._cut) or {}
        # Log.write_lines drops an empty line, so a blank row is a space.
        self._cut = {
            line: (
                was.get(line)
                or tuple(
                    row.plain or " " for row in Text(line).wrap(self.app.console, width)
                )
            )
            for line in self._said
        }
        rows = [row for line in self._said for row in self._cut[line]]
        old = [] if resized else list(self.lines)
        if (off := _moved_up(old, rows)) is None:
            self.clear()
            self.write_lines(rows)
        else:
            # shortcut: only rows off the top are dropped in place, so output
            # that changes in its middle is drawn whole; upgrade if a cast of
            # many long rites shows up in a profile.
            self.max_lines = len(rows)
            self.write_lines(rows[len(old) - off :])
            self.max_lines = None

    def _follows(self) -> bool:
        # An upward scroll that has only begun still rounds to the end.
        leaving = self.scroll_target_y < self.scroll_y
        if self.is_vertical_scroll_end and not leaving:
            self._following = True
        elif leaving or self.scroll_y < self._left_at:
            self._following = False
        return self._following

    # A scroll the operator made while the refresh was pending stands, one that
    # has only begun included; Textual clamping it onto a shorter page's end is
    # no scroll of theirs.
    def _to_end(self, asked_at: float) -> None:
        if self.scroll_target_y < self.scroll_y:
            return
        if self.scroll_y != asked_at and not self.is_vertical_scroll_end:
            return
        self.scroll_end(animate=False, immediate=True, x_axis=False)
        self._left_at = self.max_scroll_y
