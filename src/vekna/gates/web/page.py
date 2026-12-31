from collections.abc import Sequence
from datetime import datetime
from html import escape

from vekna.mills.book.contents import rite_tree, walked
from vekna.mills.book.lines import Piece, asked, line, output
from vekna.mills.book.words import carried, elapsed, labelled, word
from vekna.pacts.casts import Entry

# The page holds the newest of a cast's output: a long cast wrote more than a
# browser should be sent again on every change.
OUTPUT_LINES = 500
NO_CAST = "no cast is open"
_ANSWERED = "this page only shows the question: answer it in a terminal"
_INDENT_EM = 1.2

# The whole page, which never changes: what it shows arrives over the socket
# as two pieces of markup, and a click on a line says which line to open.
DOCUMENT = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>vekna</title>
<style>
:root { --slate: #e8ebf0; --panel: #fbfbfd; --ink: #1f2430; --dim: #7a8394;
  --amethyst: #7b4fc4; --emerald: #1f8f5f; --amber: #b7791f; --crimson: #c0392b; }
* { box-sizing: border-box; }
body { margin: 0; height: 100vh; display: flex; flex-direction: column;
  background: var(--slate); color: var(--ink);
  font: 14px/1.5 Roboto, system-ui, sans-serif; }
header { padding: .5rem 1rem; color: var(--amethyst); font-weight: 700; }
#state { color: var(--dim); font-weight: 400; }
main { flex: 1; min-height: 0; display: flex; gap: .75rem; padding: 0 .75rem .75rem; }
section { background: var(--panel); border-radius: 6px; padding: .75rem;
  overflow: auto; }
#contents { flex: 0 0 34%; }
#cast { flex: 1; }
.row, pre { font-family: "Roboto Mono", ui-monospace, monospace; font-size: 13px; }
.row { white-space: pre; }
#contents .row { cursor: pointer; border-radius: 3px; }
#contents .row:hover, .row.open { background: #ece6f7; }
h1 { font-size: 1rem; margin: 0 0 .5rem; }
pre { background: #1f2430; color: #e8ebf0; padding: .75rem; border-radius: 6px;
  white-space: pre-wrap; overflow-wrap: anywhere; }
.question { color: var(--amber); font-weight: 700; white-space: pre-wrap; }
.dim { color: var(--dim); } .bold { font-weight: 700; } .medium { font-style: italic; }
.asks { color: var(--amber); font-weight: 700; }
.running, .child { color: var(--emerald); } .recovering { color: var(--amber); }
.done { color: var(--emerald); } .failed { color: var(--crimson); }
.alarm { color: var(--crimson); font-weight: 700; }
</style>
</head>
<body>
<header>vekna <span id="state">connecting</span></header>
<main>
<section id="contents" aria-label="contents"></section>
<section id="cast" aria-label="open cast" aria-live="polite"></section>
</main>
<script>
const state = document.getElementById("state");
const socket = new WebSocket(`ws://${location.host}/live`);
socket.onopen = () => { state.textContent = ""; };
socket.onclose = () => { state.textContent = "disconnected: reload to connect again"; };
const shown = new Map();
const put = (id, markup) => {
  if (shown.get(id) === markup) return;
  const page = document.getElementById(id);
  const key = page.contains(document.activeElement)
    ? document.activeElement.dataset.key : undefined;
  page.innerHTML = markup;
  shown.set(id, markup);
  if (key) page.querySelector(`[data-key="${CSS.escape(key)}"]`)?.focus();
};
socket.onmessage = (event) => {
  const said = JSON.parse(event.data);
  put("contents", said.contents);
  put("cast", said.cast);
};
const open = (event) => {
  const row = event.target.closest("[data-key]");
  if (row) socket.send(JSON.stringify({open: row.dataset.key}));
};
document.getElementById("contents").addEventListener("click", open);
document.getElementById("contents").addEventListener("keydown", (event) => {
  if (event.key === "Enter") open(event);
});
</script>
</body>
</html>
"""


def _spans(pieces: Sequence[Piece]) -> str:
    return "".join(
        f'<span class="{piece.look}">{escape(piece.text)}</span>' for piece in pieces
    )


# A line of the contents is opened by a click or `enter`; a line of the right
# page, which has no `opened`, is only read.
def _row(entry: Entry, *, depth: int, now: datetime, opened: str | None) -> str:
    marked = " open" if entry.key == opened else ""
    return (
        f'<div class="row{marked}" role="button" tabindex="0"'
        f' data-key="{escape(entry.key)}"'
        f' style="padding-left: {depth * _INDENT_EM:.1f}em">'
        f"{_spans(line(entry, now))}</div>"
    )


def _read(entry: Entry, *, depth: int, now: datetime) -> str:
    return (
        f'<div class="row" style="padding-left: {depth * _INDENT_EM:.1f}em">'
        f"{_spans(line(entry, now))}</div>"
    )


def _depths(entries: Sequence[Entry]) -> list[tuple[Entry, int]]:
    depth: dict[str | None, int] = {None: -1}
    found: list[tuple[Entry, int]] = []
    for entry, parent in walked(entries):
        depth[entry.key] = depth[parent] + 1
        found.append((entry, depth[entry.key]))
    return found


# The left page: every line of the contents, the open one marked.
def contents_markup(entries: Sequence[Entry], now: datetime, opened: str | None) -> str:
    rows = "".join(
        _row(entry, depth=depth, now=now, opened=opened)
        for entry, depth in _depths(entries)
    )
    return rows or '<p class="dim">no cast is running</p>'


# The right page: the cast the open line belongs to, its rites in order, the
# questions it waits on, and the newest of what the line wrote.
def cast_markup(entry: Entry | None, now: datetime) -> str:
    if entry is None or (view := entry.view) is None:
        return f'<p class="dim">{NO_CAST}</p>'
    title = f"{labelled(view.hello)}  {word(view)}  {elapsed(view, now)}"
    questions = "".join(
        f'<p class="question">{escape(chr(10).join(asked(prompt.request)))}</p>'
        f'<p class="dim">{_ANSWERED}</p>'
        for prompt in view.waiting.values()
    )
    wrote = output(entry)[-OUTPUT_LINES:]
    rites = "".join(
        _read(rite, depth=depth, now=now) for rite, depth in _depths(rite_tree(view))
    )
    return (
        f"<h1>{escape(title + carried(view.hello))}</h1>"
        f"{rites}{questions}"
        f"<pre>{escape(chr(10).join(wrote))}</pre>"
    )
