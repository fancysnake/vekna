---
description: "vekna window manual: read the cast tree, answer a waiting cast, take a cast over, open a failed rite, fold, history, start and cancel casts."
---

# The window

`vekna` with no subcommand opens the window on the project you typed it in.
This page walks through what you do there, one screen at a time.
[CLI reference § `vekna`](cli.md#vekna) has the full key table, the settings
and the line view that `--no-tui` gives.

```bash
vekna
```

The first `vekna` starts the daemon. `q` closes the window and the daemon keeps
running, so the casts carry on.

## Read the two pages

![The window on project shop: the casts that run or ask under their rituals
and the ended casts under finished on the left, the output of a running
ci_watch cast on the right](assets/tui-overview.svg)

The left page is the contents: project, ritual, the ritual's casts newest
first, and their rites. The right page is the line under the cursor in full,
with its output below. The output follows the newest line until you scroll up.

`tab` gives the keys to the next of the contents, the tabs and the output, and
`shift+tab` or `ctrl+tab` to the one before. The tabs and the output are lit
while they have the keys. On the tabs, `←` and `→` turn to the tab beside, and
both wrap round. On the output, `j`, `k` and the arrows scroll.

The branch of a project is read off git every few seconds, because a cast can
switch it.

`j` and `k` move the cursor down and up. `h` moves it to the line above in the
tree.

A cast is one line. The glyph says its state:

| Glyph | The cast |
| --- | --- |
| `▶` | runs |
| `⏸` | waits on your answer |
| `◷` | waits on a cast it queued |
| `↻` | recovers from a step that raised |
| `…` | is queued and not started yet |
| `✓` | finished |
| `✗` | failed |
| `⚠` | lost its connection; `vekna cast --continue` carries it on |

A running cast shows `…` and the rite it is on now. A cast shows `@now` while
it lives. Once it ended, it shows the time it began: `14:32`, or
`Nov 27 14:32` when it did not begin today.

A ritual line holds the casts that still run or ask. A cast that ended moves
under the `finished` line of its project, which lists every ended cast by
ritual. A cast that another cast queued is under its own ritual, like any
other cast: the right page says which cast queued it. A cast line says no
argument: the right page has them.

A cast that ended like the cast before it is not drawn. It has the same ritual
and arguments, it began in the same slot of age (under a minute; under 1, 3, 6,
12 or 24 hours; or the same count of days), and its status is the same. The
newest cast of the streak stands for it and says how long it is: `x8`. A slot
is one line unless a cast in it failed.

The line of the project counts its casts by state: `shop (1 running, 1
waiting, 1 failed)`. The bottom line counts them in the same words and the same
order. A cast that waits or failed needs you. A running or queued cast needs
nothing from you. The project line leaves out the casts that are done and the
failed casts you marked seen; the bottom line counts every cast.

## Find the cast that waits on you

![The cursor on a pr_fix cast that asks; the top line names the cast and says
t answers it](assets/tui-asks.svg)

A cast that waits is the yellow line on top. When the cursor is on another
line, the top line says how many casts wait. `w` moves the cursor to the next
one.

The top line then names the cast and says who holds its question:

- `open`: nobody answers it yet.
- `asked at its terminal`: the terminal that typed `vekna cast` asks it.
- `taken over here`: this window holds it.
- `claimed elsewhere`: another window holds it.

## Take a cast over and answer it

![A pr_fix cast taken over: its rite tree on the left, its output ending in
the question "Push fix-discount-rounding?" and the answer line with "yes" typed
in](assets/tui-takeover.svg)

`t` takes over the cast under the cursor.

1. The left page opens the whole rite tree of the cast.
2. The right page shows its output. The question is at the end, with the
   answers it takes on the line below.
3. Type the answer on the line under the output and press Enter.

The window claims every question the cast asks while you hold it. An answer the
question does not offer is refused before it leaves the window. The contents
take no keys during a takeover. A question from another cast shows as one line
under the contents.

The takeover ends in three ways:

- You press Esc. The open questions go back to whoever answered them before.
- The cast ends.
- The cast asks nothing for five seconds after an answer.

A takeover covers that one cast. A cast it queued is taken over on its own.

To answer without a takeover, put the cursor on the cast and type
`a <answer>`.

## Open a cast and read why it failed

![A failed ci_watch cast opened to its rites; the cursor is on the failed
gave_up rite and the right page shows its whole error](assets/tui-rites.svg)

`space` on a cast opens its whole rite tree. `space` again closes it.

A rite line shows how long the rite took. A failed rite shows the first words
of its error. Put the cursor on the rite: the right page shows the whole error
and the output of that rite alone.

`s` on a failed cast marks it seen, and `s` again takes the mark back. A seen
cast keeps its `✗` and loses the red, and no fold or project line counts it as
a fail. The daemon keeps the mark, so every window shows it, and a window you
close and open again shows it too.

## Fold what you do not watch

![Two rituals and the finished line folded to one line each; the ci_watch
line says 1 running, the finished line says 1 failed, and the right page lists
the running ci_watch cast](assets/tui-fold.svg)

`space` on a project, a ritual or the `finished` line folds it. The folded
line says what still happens under it: `▸ ci_watch (1 running, 1 failed)`. A
project line always says it. `w` and `t` still reach a cast that asks under a
fold.

`f` folds every project, ritual and `finished` line at once. When they are all
folded, `f` opens them all again.

The window folds the tree once to fit its height, so that the tree needs no
scrolling. It does this when it opens, once the daemon has replayed its casts,
and each time `g` or `p` changes what it shows. Until the replay has ended the
window draws no cast: the right page says how many it has so far. It keeps as
much as fits, in this order:

1. Every running cast open to its whole rite tree.
2. `finished` folded.
3. The running casts back to one line.
4. Every project where nothing runs folded.
5. Every project folded.

After that the folds are yours. A line wider than the page is cut. The tree
does not scroll sideways.

The right page of a ritual lists its casts with their state, their time and
their flags.

## Look at older casts

![The history view: ended casts grouped under two days, each with the time it
ended and its ritual](assets/tui-history.svg)

A cast stays in the tree for a day after it ends. After that it moves to the
history view. `H` opens the history view and `H` again goes back to the tree.
The hint line says how many casts the history view holds: `H history (4)`.
While no cast is old enough, `H` stays in the tree view and says so.

The history view groups casts by the day they ended, newest first. Both views
also hold every ended cast the journal still has, so a cast from before the
daemon started is there too. The daemon keeps the newest 200 ended casts.

A failure from before the daemon started counts as seen: it marks no fold, and
`s` does not change it.

[`history_after`](cli.md#vekna) sets how long an ended cast stays in the tree.

## Start and cancel a cast

![The command line at the bottom of the window with "c pr_fix --pr 415" typed
in](assets/tui-command.svg)

`c` opens the command line with `c` typed in. Add the ritual and its flags,
the same flags `vekna cast` takes, and press Enter:

```text
c pr_fix --pr 415
```

The cast runs in the directory you opened the window in. It has no terminal,
so it asks its questions here. A ritual that does not exist, or a flag that
does not validate, shows as that cast failing, with the reason on its right
page.

`C` on a cast opens the command line with that cast's ritual and the flags it
was cast with. On a ritual line it takes the flags of the newest cast. Press
Enter to cast, or edit the line first:

```text
c pr_fix --pr=415
```

The line holds only the flags that were typed for that cast, not the defaults
the ritual filled in. A cast of another project runs in that project. The
window turns to it after you press Enter. Esc closes the line and leaves the
window where it was.

`x` cancels the running cast under the cursor. The first `x` says which cast
it will cancel. The second `x` cancels it.

`:` opens the command line empty. Esc closes it.

## Pause the vigils before you stop the daemon

`v` pauses every [vigil](cli.md#vigils) of the daemon. No vigil starts a cast.
The casts that run carry on, and so do the casts they queue. The bottom row
says `vigils paused` in every window.

Press `g` to see the casts of every project, and wait until none runs or waits
queued. Then `vekna stop` ends a daemon with nothing in flight.

`v` again lets the vigils cast. A daemon that starts has its vigils casting.

## See every project

![Two projects, blog and shop, in one tree; the cursor is on a write_tests
cast of blog](assets/tui-every.svg)

`g` shows the casts of every project. `p` goes back to the project you opened
the window in. A project is a repository: every worktree of one repository
groups under the same project line. A directory in no repository is its own
project.

Enter on a project line shows that project alone. The window is then on that
project: the bottom line names it, and it lists only the casts of that project.
`g` shows every project again, and `◆` marks the project the window is on.

A cast you start with `c` runs in the project the window is on, whatever the
scope shows. In the project you opened the window in, that is the directory you
opened it in. In another project it is the main checkout of that repository,
and never one of its worktrees. A new window starts on the project you open it
in.

## Move between the projects that run

A bar of tabs over the right page says which project the window is on:

```text
 ` all │ 1 blog write_tests ▶1 │ 2 shop ▶2 ⏸1
```

The first tab is every project. After it comes one tab for each project with a
cast that runs, is queued, asks, or failed and is not marked seen. The project
the window opened in and the project it was last on keep a tab with no such
cast, so the window is always on a tab. That tab is filled. The tabs are in the
order of the project names.

A project with one such cast names the ritual of that cast. A project with
several shows the project alone. Each tab counts its casts behind the glyph a
cast line has: `▶` runs, `…` is queued, `⏸` asks, `✗` failed.

The key on a tab turns the window to it from any pane: `` ` `` for every
project, `1` to `9` for the first nine projects. The window then shows that
project alone, as enter on its project line does. On a tab of one cast, the
window also opens the lines above that cast and puts the cursor on it. Your
other folds stay as you left them.

A project leaves the bar when it has no such cast left and the window is not on
it. Mark a failed cast seen with `s` and its tab no longer counts it.
A bar wider than the right page is cut and ends in `…`.

## Keep a bookmark

A bookmark is a tab you write in `~/.config/vekna/config.toml`. It names the
projects, the rituals, or both whose casts it shows:

```toml
[[window.bookmarks]]
name = "heals"
projects = ["blog", "shop"]   # names of your [projects.<name>] tables
rituals = ["heal.pr"]
```

Every window shows your bookmarks after the tab of every project and before
the tabs of the projects that run, in the order of the config:

```text
 ` all │ 1 heals ▶2 │ 2 blog write_tests ▶1 │ 3 shop ▶2 ⏸1
```

A bookmark stays in the bar when nothing in it runs. Turn to it and the window
shows only the casts it holds, across its projects, in the tree view and in the
history view. A bookmark with no `projects` holds its rituals in every project.
A bookmark with no `rituals` holds every cast of its projects. A project that a
bookmark holds still gets its own tab while it runs.

On a bookmark, `c` casts in the project the window was last on. The contents
mark that project with `◆` when the bookmark holds it. Enter on a project line
shows that project alone.

The window reads the bookmarks again every few seconds. It leaves out a
bookmark that names a project your `[projects]` does not have, one that names
no projects and no rituals, and one with the name of a bookmark before it. The
note line says which and why, and `vekna audit` lists the same. The window
never writes the config, so no key makes or removes a bookmark. Only your own
config saves bookmarks: `vekna audit` names one in a project's `.vekna.toml` as
ignored.
