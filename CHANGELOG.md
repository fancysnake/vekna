# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog],
and this project adheres to [Semantic Versioning].

This file is the record of what shipped. What is only an idea is in
[`docs/`](docs/README.md), under the track it belongs to, and says nothing about
when.

## [Unreleased]

## [3.4.0] - 2026-12-28

### Added

- **`vekna web`** serves the running casts as a page in a browser: the
  contents on the left, and on the right the open cast with its rites, a
  question it waits on and its newest output, live. The page only shows; it
  answers nothing and starts nothing. It is served on `127.0.0.1` alone, on
  port `8642` unless `--port` names another, and refuses a request that does
  not name this machine or that another site's page sends.
- **`approved`** in `vekna.folio.coding` is an approval gate. It runs the
  agent and asks the operator about its answer, on every surface. `approve`
  returns the answer, `reject` raises `ApprovalRejectedError`, and any other
  reply goes back to the agent in the same session, whose next answer is asked
  about. `ritual-scribe` teaches it.
- **Tabs in the window**: a bar over the right page holds a tab for every
  project together, and one for each project with a cast that runs, is queued,
  asks, or failed and is not marked seen. The project the window opened in and
  the one it is on always have a tab. Each tab counts its casts behind the
  glyph a cast line has. `` ` `` and `1` to `9` turn to a tab; a project with
  one such cast puts the cursor on that cast.
- **`tab` moves between the panes of the window**: the contents, the tabs and
  the output, and `shift+tab` or `ctrl+tab` goes back. On the tabs the arrows
  turn to the tab beside. On the output `j` and `k` scroll.
- **`C` in the window casts a ritual again**: on a cast, the command line opens
  with its ritual and the flags it was cast with; on a ritual, with the flags
  of its newest cast. Enter casts, and the line can be edited first. A cast of
  another project runs in that project, and the window turns to it once Enter
  has asked for the cast.
- **The window holds past casts**: every ended cast the journal still has is
  in the tree or the history view, by its age, with its rites and their
  output. A daemon restart no longer empties the window. A failure from before
  the daemon started counts as seen.
- **`[circle] kept_casts`** sets how many ended casts the journal keeps, in
  your user config. It defaults to 200, the number the daemon kept before. The
  daemon reads it when it starts.

### Changed

- **A step's agent call holds one task of any size**, where the docs and
  `ritual-scribe` said one bounded piece of work. A task has one goal and one
  check the ritual runs. `ritual-scribe` teaches splitting a step where the
  kind of work changes, not to make the task smaller.

### Fixed

- **The window no longer draws the daemon's replay as it comes**: a daemon
  that holds many casts takes seconds to replay them, and the window drew each
  one start and end, with tabs that came and went. The daemon marks where
  its replay begins and ends. The window says how many casts it has so far,
  and draws once, when the replay has ended. The window reads the journal
  only after the replay has ended. Reading it during the replay made the
  replay several times slower. A daemon from before this release marks
  nothing, and the window waits for it as before.
- **A window on a daemon left up for days shows its casts at once.** The
  daemon held every cast it had heard and sent a new window all of them, so
  the window stayed empty or flashed one old cast after another as running.
  The daemon holds `[circle] kept_casts` ended casts and forgets the
  oldest past that. It keeps a failure until you mark it seen.
- **A cast that awaits a child whose ending the disk lost no longer waits
  forever.** When the journal could not write a cast's ending, the daemon
  still forgot the cast once enough newer casts ended, and a parent that
  awaited it later read a record that said `running`. The daemon keeps
  such a cast until it stops.

## [3.3.0] - 2026-11-29

### Changed

- **Discord ships with the base install**: `pip install vekna` brings
  `discord.py`, and the `discord` extra is gone. Drop `[discord]` from your
  install command.

## [3.2.0] - 2026-11-29

### Added

- **`v` in the window pauses the vigils**: no vigil starts a cast, the casts
  that run carry on, and every window says `vigils paused` until `v` lets
  them cast again. Pause, wait until no cast runs or waits queued, then
  `vekna stop`. A daemon starts with its vigils casting.
- **Config edits count while vekna runs**: the daemon reads `[discord]` and
  its token file again every few seconds and reconnects when they change,
  with no `vekna stop`. An open window reads `[window] history_after` the
  same way.
- **A cast's hello names the flags it was given**, in `said`. A cast carried
  on with `--resume` keeps the names. A hello from an older vekna has no
  `said`, and every component it holds counts as given.
- **A rite's line in the window says what its call was given**: the command a
  `shell` ran, the prompt an agent got, cut to one line. `RiteStarted` carries
  it as the optional `summary`.
- **The window shows the output of every rite**: a step shows what the rites
  under it wrote, a cast what all its rites wrote, each under its rite's name.
- **`shell(stream=False)` output shows in the window** and stays off the
  terminal that follows the cast. `RiteDelta` carries it marked `quiet`, and
  `emit_delta(text, quiet=True)` is how a medium writes it.
- **Enter on a project in the window** shows that project alone, from the
  every-project view of `g`. `c` then casts in the main checkout of that
  project, or in the directory the window was opened in when it is the project
  the window opened in. `◆` marks the project the window is on among every
  project, and `p` goes back to the one it opened in.
- **Reactions answer a question on Discord**: the bot puts an emoji under each
  question for every answer it can give, 👍 and ❌ for yes and no and 1️⃣ to 🔟
  for options, and a tap on one is the answer. `decide(reactions={"fix":
  "🔧"})` names a ritual's own emoji for an answer. A bot set up before this
  release needs the Add Reactions permission; without it questions are still
  posted and answered in words.
- **`decide` takes `options` beside `free=True`**: the options are suggestions.
  A number or a reaction picks one, any other text is the answer, and the
  answer is a `str`.

### Changed

- **A channel's `decide` takes one `Question`**, which carries the prompt,
  options, free text and reactions. `vekna.trial`'s `Asked` is the same type.
- **`cover_diff` and `merge_ready` refuse a `--bound` over 15**, and `ci_watch`
  a `--fixes` over 30. These are vekna's own rituals in `src/rituals`, which
  the package does not install. `cover_diff` sets `max_steps=32`.
- **An ended cast in the window's tree says the time it began**, `14:32`, or
  `Nov 27 14:32` when it did not begin today, where it said a slot (`@<1h`).
  The slot still cuts a streak.
- **A cast that another cast queued is under its own ritual in the window's
  tree**, with its time, and no longer under the cast that queued it. A streak
  (`x8`) folds by the cast's own status, not by what it queued. The right page
  still says `queued by`.
- **`ritual-scribe`** teaches a label as the memory of work a listing cannot
  show, a retry budget for each step kept with the item, and the step count
  behind a `max_steps` or `max_visits` cap.

### Deprecated

- **`current_rite().channel.decide(prompt=..., options=..., free=...)`** warns
  with `DeprecationWarning` and still asks. Pass one `Question`; the keywords
  go in the next major release.

### Fixed

- **The window counts casts the same way on every line.** A project, ritual or
  folded line says the states in the words and the order of the bottom line:
  `(2 running, 1 queued)`, not `(3 running)`; `waiting` and `failed`, not
  `asks` and `fail`. A cast that ended with a prompt still open counts as
  `waiting` on both. Each count on a project or folded line takes the colour of
  its glyph.
- **`vekna log <cast>` and the plain view strip terminal control codes** from a
  rite's name, summary, error and output.

## [3.1.0] - 2026-11-25

### Added

- **Discord answers for casts with no terminal**: with a `[discord]` table in
  the user config and the `vekna[discord]` install, the daemon posts each
  question of a cast it started to a thread in the project's Discord channel,
  and takes a reply from an allowed user as the answer. That is every cast but
  one typed as `vekna cast`, whose own questions stay on its terminal. A
  ritual has one thread for each branch, and a daemon that restarts reads the
  replies written while it was away. `docs/cli.md` § Discord has the bot
  setup.
- **`f` in the window** folds every project, ritual and `finished` line, and
  opens them all again.
- **The window fits its first tree to its height**: a tall window opens with
  every running cast's whole rite tree, a short one with `finished` and the
  projects where nothing runs folded. `g` and `p` fit the tree the same way.
- **`s` in the window marks a failed cast seen.** The cast keeps its `✗` and
  loses the red, and no fold or project line counts it as a fail. `s` again
  takes the mark back. The daemon keeps the mark, so every window shows it. A
  daemon older than this release does not take the mark, and the window says
  so.
- **`vekna service enable|start|stop|restart|disable`** runs the daemon as a
  systemd user service. The unit runs the user's own `vekna` from the home
  directory, with a `PATH` of the user's own tools, so nothing of the project
  it was enabled in reaches the daemon or its casts.

### Changed

- **The window wraps its output.** A line wider than the output pane is drawn
  over as many rows as it needs, and again at the new width when the window
  is resized. The pane no longer scrolls sideways. (#348)
- **The window's tree view** draws a cast that ended like the cast before it,
  of the same ritual and arguments, and began in the same slot, as one line
  with a count (`x8`). A ritual line holds only the casts that still run or
  ask; every ended cast is under the project's `finished` line. A cast that
  another cast queued hangs under that cast. A cast line says no argument;
  the right page has them.
- **The window's tree is narrower**: a level indents by two columns, not
  four, and a line wider than the page is cut where the tree used to scroll
  sideways.
- **When a cast began**, in the window, is a slot and no longer a count of
  minutes or hours: `@<1h`, `@<3h`, `@<6h`, `@<12h`, `@<1d`, then days.
- **`ritual-scribe`** teaches three prompt rules: say what the ritual owns, so
  the agent does not commit, push or run the whole-repo check a second time;
  name as data what the agent fetches itself, which no marker surrounds; key a
  session thread on the work item when one cast works several.

### Fixed

- **`daemon.log` names who stopped the daemon**: the process that asked and
  the one that started it, on Linux.
- **`vekna stop` no longer ends the casts it leaves running**: a daemon that
  stopped recorded every connected cast as disconnected, which freed the
  cast's worktree under it and told the cast awaiting it that it had failed.
- **`H` in the window** no longer turns to an empty history view. While no
  cast is old enough, it stays in the tree view and says when a cast moves.
- **The empty window names the projects it shows**: with no cast to draw,
  `g` and `p` changed nothing on screen.

## [3.0.0] - 2026-11-22

### Added

- **`[circle] total_processes`** limits how many casts run at once across
  every project. It is read from the user config only and defaults to the
  number of processors.
- **Vigils**: a `[vigil.<name>]` table names a ritual, an interval in seconds
  and optional `args`, and the daemon casts the ritual in each listed project
  when the interval has passed since its last cast there. `[circle]
  vigil_processes` limits how many such casts run at once; it defaults to one
  less than `total_processes`. A cast names the vigil that started it.
- **`vekna cast --queue <ritual>`** hands the ritual to the daemon and
  returns, as `c` in the window does. The cast runs with no terminal, the casts
  it queues run side by side, and `vekna` shows them. The ritual's name and
  components are checked first; the command prints the queued cast's id.
- **`ClaudeOptions(skills=[...])`** names the skills a `coding` call depends on.
  The agent is told to load each one before it starts and keeps every other
  skill it has. A name the agent does not have fails the call.

### Changed

- **Breaking: a cast typed by hand is refused when no slot is free.** With
  `processes` or `total_processes` reached, `vekna cast <ritual>` exits `1`
  before its first step and names `--queue`. Before, it ran past the limit.
- **More casts than processors queue.** Set `total_processes` to raise
  the limit.
- **The casts a typed cast sets going run one at a time.** A `vekna cast`
  typed at a terminal, the casts it queued and the ones they queued each wait
  for the one before. A cast that awaits another carries on before the next
  starts. Casts started from the window or with `--queue` still run side by
  side.
- **`ritual-scribe`** and the Rituals page teach failing over many items: route
  on what the ritual reads back and not on the agent's reply, three tiers of
  failure, a give-up path that aborts and stashes under a reported name, and
  one failure not paid for twice.
  ([#231](https://github.com/fancysnake/vekna/issues/231))
- **`t` in the window takes over a cast, not one prompt.** The left page opens
  the cast's rite tree and the right page is its output. Every prompt it asks
  is claimed and shown at the end of that output, and the line under the
  output answers it, with no key between prompts. Esc hands the open prompts
  back. The takeover ends with the cast, and when the cast asks nothing for
  five seconds after an answer. A running cast can be taken over before it
  asks. The answer dialog is gone.
- **The line that says a cast waits is one line.** It names the cast and no
  longer prints the question, which could fill half the window.

### Removed

- **Breaking: the board of a following cast.** A typed cast prints the casts
  it follows into its terminal as they write, each named where it takes over
  from another, so the output scrolls back and a prompt stands under what its
  cast printed. A pipe or a file gets the same lines; lines are no longer
  prefixed with the cast's name or held back.

### Fixed

- **A default is not a component the caller set.** A cast that handed its own
  components to `enqueue` passed its `[defaults.<ritual>]` values on as if it
  had named them, and they outranked the child's own defaults. The child
  gets the flags of the cast that queued it and answers the rest where it
  runs.

## [2.0.0] - 2026-11-20

### Added

- **`vekna altar`** tends a project's pooled worktrees. `list` says how each
  stands; `init` makes the pool and runs `[circle] prepare` in each tree;
  `fix` cleans each tree no cast holds, moves it to the base and prepares it
  again; `reset` removes each from git and from disk and makes it again. `fix`
  and `reset` take a tree's number to act on that one alone, and `--save` to
  keep uncommitted work on a `vekna/rescue/` branch.
- **`[circle] base_branch`** names what pooled trees are made on and fixed to.
  Unset, it is the `HEAD` of the checkout `vekna altar` is typed in.
- **`vekna audit` checks the config.** It prints each setting with the file it
  is taken from, every error, and the settings that change nothing:
  a `[projects.<name>]` table for a checkout that is gone, an override equal
  to what it overrides, a `[defaults.<ritual>]` table for a ritual not loaded
  here. Any error makes the exit code 1.
- **A badge for projects that cast rituals.** `rituals | vekna`, with the
  crowned skull, for a README. The line to paste is on the setup page, and
  ritual-scribe offers it when a project's README has no vekna badge.

### Changed

- **Breaking: a project's `.vekna.toml` wins over your `[projects.<name>]`
  table for it.** Per key the order is the project's file, then your table for the
  project, then the top level of your user config. Before, your table for the
  project came first. A key you set there to override the project's file no
  longer applies: `vekna audit` lists each one.
- **Breaking: a cast no longer makes or prepares its worktree.** A
  `worktree=True` cast runs only in a tree `vekna altar init` set up, and
  fails when there is none. Run `vekna altar init` once in each
  project that casts such rituals, existing pools included. `prepare` runs
  there, where it used to run inside the first cast to lease the tree.

### Removed

- **Breaking: `vekna purify`.** `vekna altar fix` does what it did, and also
  moves each tree to the base and prepares it again. Its wire messages,
  `PurifyRequested` and `TreesPurified`, go with it.

### Fixed

- **A shell rite ends when its command ends.** A command that exited and left
  a process running kept the rite open for as long as that process held the
  output, and with it the cast. The rite stops what the command left
  running, says that it did, and returns the exit code and the output. A
  process that moved out of the command's group cannot be stopped: the rite
  stops reading its output after two seconds and says so.
- **A cast with no end recorded stops reading as running.** A cast that ended
  while no daemon listened stayed `▶` in `vekna log` for good and was never
  pruned. The next daemon to start records it as disconnected, unless the
  cast's process is one that daemon still holds.
- **A following cast keeps following past a large event.** An event over
  64 KiB from any cast, a shell result of that size for one, ended the follow:
  the terminal showed no more of the casts it queued and none of their
  questions. A cast waiting on a queued cast lost its connection the same way
  when the result was that large. Both read up to 32 MiB an event, as the
  daemon does. A follow that still ends on an event it cannot read says so,
  where it used to say the daemon went away. (#312)

## [1.3.0] - 2026-11-18

### Added

- **A following cast shows a board.** At a terminal, the casts a cast queued
  each get a line with their step and how long they have run, over the latest
  output of one of them. A number moves the view and `l` prints a cast's whole
  log. A prompt it can answer takes the view and holds the screen until it
  closes; a second one waits. At the end the board leaves a line per cast and
  each failed cast's log in full.

### Changed

- **To a pipe or a file, followed casts are written one at a time**, in the
  order they arrived, the others held until the one before ends. A notice
  about a prompt is still written at once.

### Fixed

- **The window draws a step's output inside its pane.** Output that carried a
  terminal escape sequence, a cursor move for one, was drawn to the right of
  the pane and left it empty. The window drops escape sequences and shows
  any other control character as `�`. (#296)

## [1.2.0] - 2026-11-18

### Added

- **User scope: one vekna for every checkout.** `~/.config/vekna/config.toml`
  takes a `[projects.<name>]` table per checkout, named by `path`, holding the
  tables a `.vekna.toml` would. A project needs no `.vekna.toml` to be cast in.
  Per key the nearest wins: your table for the project, the project's file,
  then the top level of the user config. A table speaks for every tree of the
  repository, a leased worktree included. `docs/scopes.md` describes the three
  scopes.
- **`config_table`** in `vekna.lexicon` hands a tome its own table merged
  across those places, with the tables that set it.
- **`vekna version`** prints this vekna's version and the running daemon's.
  The window shows both at the right of its hint line.
- **A daemon of another major version is refused.** `vekna`, `vekna cast` and
  `vekna purify` stop with the two ways out: `vekna stop`, or a daemon of
  their own beside it. A daemon too old to say its version, 1.1.0 included, is
  refused the same way. From here on no minor or patch release breaks the
  wire.
- **`VEKNA_STATE`** moves the journal, the logs and the worktree pool, so two
  daemons can run side by side with `VEKNA_SOCKET`.

### Changed

- **`DecideReleased`** on the wire says a window let a prompt go.
  `DecideClaimed` no longer says it with a null `claim_id`, and a journal that
  holds such a frame reads as cut at that frame in `vekna log`.

### Fixed

- **Selecting text in the window copies it** when the mouse lets go; before,
  it waited for ctrl+c.
- A rite its cast ended inside shows as cancelled, not as still running.

## [1.1.0] - 2026-11-15

### Added

- **`vekna log <cast_id>`** shows one recorded cast: its rites with their
  errors, why it ended, and the output of each rite that did not end `ok`.
- **`space` on a cast** in the window opens its whole rite tree, and `space`
  again closes it. A rite with rites under it folds too.
- **The history view**, on `H` in the window: the casts that ended a day ago
  or more, grouped by day, newest first. The hint line says how many
  it holds. `[window] history_after` sets the age as an ISO 8601 duration
  (`"P1D"` by default, `"PT0S"` for the moment a cast ends).

### Changed

- **A cast stays in the window when it ends, fails, or loses the cursor.** The
  tree view holds every live cast and every cast that ended less than a day
  ago, an ended one as one line.
- **hk replaces pre-commit.** `hk.pkl` runs the same hooks; `hk install`, in
  mise's enter hook, puts them in place. `lint:hk` runs the checks `lint:py`
  does not cover over every file, in `fullcheck` and CI. ruff's `UP` rules
  replace pyupgrade, and the Markdown workflow's `markdownlint` step replaces
  `lint:markdown`.
- **Trivy replaces pip-audit.** `lint:trivy` replaces `lint:audit`, and the
  weekly audit workflow scans `poetry.lock` without the dev groups.

### Removed

- The window's `e` key and its running-only mode.

### Fixed

- The TUI's output keeps a scroll made just as it repaints.
- The TUI's output reaches its newest line after a first paint or a resize.

## [1.0.0] - 2026-11-07

### Added

- **`vekna purify`** cleans every pooled worktree of the project that no
  cast holds and parks it, so a tree a failed cast left blocked rejoins the
  pool. Open merges and rebases are aborted, and gitignored files stay.
  `--save` first commits each tree's uncommitted work to a local
  `vekna/rescue/` branch. Once a blocked tree is parked again, by
  `vekna purify` or by a lease that finds it clean, open windows drop its
  blocked mark.
  ([#201](https://github.com/fancysnake/vekna/issues/201))
- **`Step` is public.** `@step` returns one; import it from `vekna.lexicon`
  to annotate a step. It carries only `name`.
  ([#235](https://github.com/fancysnake/vekna/issues/235))

### Changed

- **A cast's entry is one line at a terminal.** A rite that printed nothing
  turns its `↳` or `▶` into its outcome where it stands, instead of repeating
  the line. One that printed still closes on its own line, and output sent to a
  file or a pipe keeps both.
  A shell command that exits non-zero ends in `✗` with its code, on every
  surface, while the cast carries on and a resume still replays it.
  ([#252](https://github.com/fancysnake/vekna/issues/252))
- **The TUI is a book.** The left page is a tree of project › ritual › its
  casts by age › rites. By default it shows the running casts, each as `…` and
  the rite it is on, and the failed ones not yet opened. `space` folds a line,
  and a folded line counts what still happens under it: asks, unseen fails,
  running. `e` shows every cast. The right page shows the line under the cursor
  in full, and the borders and the hotkey footer are gone. Casts a cast queued
  sit under their own ritual, not under the cast that queued them.
  ([#210](https://github.com/fancysnake/vekna/issues/210))
- **A step lives on its payload class.** `@step` stores the step on each class
  it takes, so a `Trial` no longer forgets the steps declared inside it. A
  second step on a class that already has one raises `RitualDefinitionError`,
  so a throwaway step per test case needs its own payload class.
  ([#148](https://github.com/fancysnake/vekna/issues/148))
- **Cabinet is the example library.** The docs send readers to
  [cabinet](https://cabinet.fancysnake.dev) for real workflows. This
  repository keeps only the rituals that exercise an engine feature, so
  `triage` and `review` are gone. Cabinet's nearest rituals work differently:
  `identify` takes only `--batch` and types and sizes open issues a page at a
  time, where `triage` read one issue or pull request; `review` answers a
  branch's review threads, then commits and pushes, where the old `review`
  only read a local diff.
  ([#250](https://github.com/fancysnake/vekna/issues/250))
- **A refusal names the flag or file at fault.** A flag the ritual does not
  take is refused instead of dropped, a near spelling of a table vekna reads,
  such as `[ritual]`, stops the command, and a badly typed
  `[defaults.<ritual>]` value fails `vekna rituals show` as well as the cast.
  ([#98](https://github.com/fancysnake/vekna/issues/98))
- **`daemon.log` lines carry a level** between the time and the message, and
  refused starts, failed prunes and purify's lines are `WARNING`.
  ([#164](https://github.com/fancysnake/vekna/issues/164))
- **`pr_fix`** asks for `push` or `decline` before it pushes.
- **`ritual-scribe`** teaches `Step`, the `✗` of a non-zero shell exit, and the
  `ci_watch` and `pr_fix` lessons in place of `triage` and `review`.

### Fixed

- The TUI's output follows the newest line, and keeps following when the page
  above it grows. ([#208](https://github.com/fancysnake/vekna/issues/208))
- A rite's long error no longer breaks the TUI's layout: its row shows a cut
  first line, and its page shows the whole error.
  ([#205](https://github.com/fancysnake/vekna/issues/205))
- An agent's stream that ends with no result fails the cast instead of returning
  half a reply, and an error from outside the SDK's hierarchy fails it instead
  of escaping as a traceback.
  ([#98](https://github.com/fancysnake/vekna/issues/98))
- `--continue` names a corrupt frame's line, says when a cast recorded nothing
  to replay, and names the cast whose components no longer fit.
  ([#98](https://github.com/fancysnake/vekna/issues/98))
- `FocusMissingError` names a folio that did not import.
  ([#98](https://github.com/fancysnake/vekna/issues/98))

## [0.15.0] - 2026-10-26

### Added

- **`attended()`** in `vekna.lexicon`: false in a cast run with `--unattended`,
  so a step can skip what a `decide` would have approved instead of failing on
  it. An unattended cast stays unattended through `--continue`, `--unattended`
  on `--continue` makes an attended one unattended, and a cast it queues is
  unattended too. `trial.decide.attended = False` stands in for the flag in a
  test, refusing every `decide` as the flag does.
- **`enqueue` and `await_cast`** in `vekna.folio.flow`. A step queues another
  cast and carries on, or waits for its result, validated as `output=`. A
  waiting cast gives up its process slot until the child ends, and comes back
  ahead of the queue. A child that fails raises `CastFailedError`; with no
  daemon both raise `NoDaemonError`.
  ([#141](https://github.com/fancysnake/vekna/issues/141))
- **`trial.queue`** scripts what an awaited cast returns: `returns(model,
  when=...)`, `fails(detail)`, and records `.enqueued`.
- **Queued casts outlive the daemon.** The next one runs what was left queued,
  and `prune` keeps them.
- **The dashboard shows `on child`** and the cast awaited, and a queued cast
  names the cast that queued it.
- **`CastGoodbye` and `run.json` carry the cast's result.**
- **`[defaults.<ritual>]`** in `.vekna.toml` or the user config answers
  components per repository. A flag still wins; a queued cast takes the defaults
  where it runs; `rituals show` prints each value and its file; a key the ritual
  does not take fails the cast.
  ([#94](https://github.com/fancysnake/vekna/issues/94))
- **`sweep`, `ci_watch` and `pr_fix` example rituals.** `sweep` queues a
  `ci_watch` for each open pull request from this repository; a red `ci_watch`
  awaits a `pr_fix`, which fixes the branch in a leased tree under an allowlist
  and asks before it pushes.
- **`ritual-scribe`** teaches `enqueue`, `await_cast`, `trial.queue`,
  `attended()` and `[defaults.<ritual>]`.
- **`vekna` is drawn with Textual** in a terminal: a table of casts with each
  one's branch and directory, the one under the cursor streaming beside it,
  `c` to start a ritual, `t` to take over a prompt and answer it in a dialog.
  `--no-tui` keeps the line view.
  ([#107](https://github.com/fancysnake/vekna/issues/107))
- **A window takes over a prompt** by claiming it: the cast's own terminal, or
  the one following it, stops taking answers until the window lets go or
  closes. `a <answer>` now reaches a cast typed by hand.
- **`vekna cast` follows the casts it queued** until they end, printing each
  one's rites under its name and asking their prompts on its terminal; it
  exits `1` if any failed. `--no-follow` ends with the cast's own steps.

### Changed

- A worktree lease fails, rather than waits forever, when every tree not
  blocked is held by a cast awaiting one that needs a tree.
- **Errors name what went wrong and where.**
  ([#98](https://github.com/fancysnake/vekna/issues/98))
  - A bad component value names the flag and the ritual, not pydantic's model
    dump; an unknown flag is refused instead of dropped.
  - A config names its file when it does not parse, a misspelt top-level table
    such as `[ritual]`, and a `[defaults.<ritual>]` value of the wrong type,
    in `rituals show` as well as at the cast.
  - A corrupt event log names the line; a resume with nothing to replay says
    so; a queued or resumed cast whose recorded components no longer fit names
    the cast.
  - One payload class claimed by steps in two sources names both files.
  - An agent error from outside the SDK's own hierarchy fails the cast instead
    of escaping as a traceback, and a stream that ends with no result fails it
    instead of passing half a reply.
  - A Focus that did not load names the module that was missing.

### Fixed

- A restarted daemon holds the process slots and trees of casts still running
  until they reattach. ([#172](https://github.com/fancysnake/vekna/issues/172))

## [0.14.0] - 2026-10-23

### Added

- **Python 3.15** runs vekna.
- **`timeout` and `race`** in `vekna.folio.flow`, and `@step(timeout=N)`. A
  timeout cancels the work and raises `RiteTimeoutError` naming the call, which
  a step taking `Failure[P]` recovers from. `race` returns the first entrant to
  finish and cancels the rest; one that raises drops out.
  ([#110](https://github.com/fancysnake/vekna/issues/110))
- **A cut rite reads `cancelled`**, beside `ok` and `error`, on the wire, in the
  journal and as `⊘` on every surface.
- **`DecideWithdrawn`** on the wire: a question cut before its answer leaves the
  daemon's view, and the terminal says it was withdrawn.
- **`vekna stop`** ends the daemon. Running casts carry on and rejoin the next
  one.
- **`[circle]`** in `.vekna.toml` or the user config. `processes` (default 4)
  caps the casts a project runs at once, counting casts typed by hand.
  `coding` (user config, default no limit) caps agent sessions at once across
  every cast attached to the daemon; a `coding` call past it waits for a slot.
- **The worktree pool.** `@ritual(worktree=True)` runs a spawned cast in a
  pooled worktree, leased before spawn and parked on `vekna/wt-<n>` after.
  `[circle] worktrees` (default 2) sizes the pool and `prepare` runs once in
  each new tree. A tree left dirty or mid-merge is reported as blocked
  (`TreeBlocked`) and stays out of the pool until it is clean.
  ([#140](https://github.com/fancysnake/vekna/issues/140))
- **`ritual-scribe`** teaches `timeout`, `race`, `@step(timeout=N)` and
  `@ritual(worktree=True)`.

### Changed

- **Cancelling a rite cancels its work.** `shell` kills the command's process
  group and waits for it; `coding` closes the agent session. A `decide` cut
  mid-prompt no longer leaves a reader behind to swallow the next answer.
- **The daemon outlives the window.** The first bare `vekna` starts it
  detached, logging to `~/.local/state/vekna/daemon.log`; every `vekna` is a
  surface on it and `q` closes only the window.
  ([#138](https://github.com/fancysnake/vekna/issues/138))
- **Bare `vekna` opens on its project.** A project is a repository, keyed by
  its git common dir, so every worktree of one groups together; `CastHello`
  carries it as `project`. `g` shows every project, `p` comes back. Runs
  recorded before it group by the tree they ran in, and still resume.
- **The daemon starts casts.** `c <ritual> [--flag value]` in the dashboard
  queues one, and the daemon spawns it in the window's directory once the
  project has a free process slot. A spawned cast has no terminal, so
  `a <answer>` in its drilled view answers its prompts.
  ([#139](https://github.com/fancysnake/vekna/issues/139))

### Removed

- **`goto`, `Goto`, `done` and `Transition`** are gone from `vekna.lexicon`. A
  step returns the next step's payload or `Done(result)` and annotates its
  exits; `rituals show` no longer draws `?`.

### Fixed

- **A tome ritual's boundary error names it in full.** Casting `cabinet:review`
  with components it does not take says `ritual 'cabinet:review'`, not
  `ritual 'review'`. ([#156](https://github.com/fancysnake/vekna/issues/156))

## [0.13.0] - 2026-10-05

### Added

- **Failure as a transition.** A step that raises goes to the step taking
  `Failure[P]`, `P` being the payload that entered it, carrying that payload,
  the error, the rite and an `attempt` count. With no such step the cast ends
  as before. `rituals show` draws the edge as `<step> (on failure)`.
  ([#113](https://github.com/fancysnake/vekna/issues/113))
- **`@step(max_visits=N)`** caps how often one cast enters a step.
- **`vekna cast --unattended`** makes every `decide` raise
  `UnattendedPromptError` naming the question, which a ritual can route.
- **A failed rite says why.** The rite's end event carries the error; the
  terminal prints it beside the step, and `vekna` lists a cast that recovered
  from one as `recovering`.
- **`ritual-scribe`** teaches `Failure[P]` routing, `max_visits` and
  `--unattended`.

### Fixed

- **A module that does not import no longer takes every ritual down.** A
  `[rituals] modules` entry that fails to import is skipped with a warning on
  stderr, and the rest of the library loads. Asking for a ritual that is not
  there repeats why each skipped module failed, and `rituals list` exits 1
  while any module is skipped. Files and the discovered source still stop the
  command. ([#131](https://github.com/fancysnake/vekna/issues/131))

## [0.12.0] - 2026-10-03

### Changed

- **A tome's rituals carry its name.** Rituals loaded through `modules` are
  `<tome>:<name>`, the tome being the module's top-level package or the key
  of a table (`modules = { cab = "cabinet.rituals" }`); the project's own stay
  bare. A tome's name must be an identifier, and `@ritual` refuses a name
  containing `:`. A bare name resolves to the project's own ritual, else to
  the one tome offering it, else fails naming every candidate. `rituals list`
  prints the project's first, then each tome's, and the cast's hello carries
  the qualified name. This repo's `branch_review` is `review` again.
  ([#128](https://github.com/fancysnake/vekna/issues/128))
- **Every ritual collision in one message.** A library overlapping on two names
  fails one cast with both named. ([#129](https://github.com/fancysnake/vekna/issues/129))

## [0.11.0] - 2026-10-03

### Added

- **`ClaudeOptions(disallowed_tools=[...])`** removes the listed tools. A tool
  on both lists stays denied.

### Changed

- **`ClaudeOptions` refuses unknown fields and invalid values** with
  `ClaudeOptionsError` instead of pydantic's `ValidationError`, so a misspelled
  `disallowed_tools` cannot leave the agent every tool.

## [0.10.0] - 2026-09-28

### Changed

- **A step returns the next step's payload, and its return annotation is the
  graph.** A step `return`s the payload of the step to run next, or
  `Done(result)`, and annotates its exits: `-> WriteTests | Done[CoverReport]`.
  The engine routes by the payload's class, so two steps taking one class is an
  error naming both. mypy checks every `return` against the annotation, so a
  mis-wire fails the type check rather than a cast. A step without a return
  annotation, or annotated with a bare `Done`, is refused at decoration; write
  `Done[None]` for no result. `rituals show` draws the graph off the
  annotations, and an exit no step takes stops `list`, `show` and `cast` before
  anything runs. `trial.walk` requires a payload.
  ([#103](https://github.com/fancysnake/vekna/issues/103))

### Deprecated

- **`goto`, `Goto` and `done`** keep working this release, so an installed tome
  casts while it migrates. A step annotated `-> Transition` is reached only by
  `goto`, and `rituals show` draws it as `?`. The next release removes them.

## [0.9.2] - 2026-09-27

### Fixed

- **A run directory the journal cannot read no longer leaks.** `vekna log`
  lists it as `damaged` with the id and the directory's time, the startup trim
  collects it past the newest 200 like a finished cast, and
  `vekna cast --continue` on it says the run is damaged rather than unknown.

## [0.9.1] - 2026-09-26

### Fixed

- **The daemon names the old casts it could not prune.** A directory the
  startup sweep could not remove was passed over in silence, so the runs root
  could grow past its limit for good. The dashboard shows each directory still
  there after the sweep with the error that stopped it, the sweep goes on, and
  the daemon still starts.
  ([#78](https://github.com/fancysnake/vekna/issues/78))

## [0.9.0] - 2026-09-24

### Changed

- **A run marked `gapped` is resumable.** A gap costs the tail of the log, which
  is what every interrupted cast loses: the resume replays the rites that landed
  and runs live from there.
- **`vekna log` marks a run that lost part of its log** with `◌ gap` at the end
  of the row.
- **The supported Python range is `>=3.11,<3.15`**, down from `>=3.11,<4`. The
  development environment installs cabinet, which caps itself there.

### Fixed

- **A journal that cannot record a gap no longer destroys the record.** A log
  that lost an event ends there, the mark is retried on every following event,
  and the record stays — so `events.jsonl` is always a prefix of what the daemon
  saw.
- **A run that ends on a failed write is closed rather than left `running`,**
  a row `vekna log` showed forever and `prune` never collected.
- **A hello whose record cannot be written no longer leaves an orphan log.** The
  record goes down first, and a log that has no record never starts.
- **One torn record no longer hides every healthy cast behind a traceback.** A
  write cut mid-character raises `UnicodeDecodeError`, which `vekna log` and
  `prune` now skip like any torn record.
- The daemon's refusal of a lock no longer promises it for `0.7.0`.

## [0.8.0] - 2026-09-18

### Added

- **`ritual-scribe` is a Claude Code plugin.** The repo is its marketplace:

  ```bash
  claude plugin marketplace add fancysnake/vekna
  claude plugin install ritual-scribe@vekna
  ```

  The plugin carries the package version, and the release workflow refuses a
  tag the two disagree on.
- `vekna cats` meows. It is one transposition from `cast`, and it eats the
  cast's arguments, so the slip costs a laugh rather than a usage error.

## [0.7.0] - 2026-08-29

### Changed

- **A Focus is an instance, and may carry state.** `CodingFocusProtocol.run` and
  `ShellFocusProtocol.run` were `@staticmethod`, which left a stateful Focus
  inexpressible: an implementation must declare the protocol as a base, and a
  static base rejects an instance-method override. Both take `self` now, so
  register `BashFocus()` rather than `BashFocus`. `Trial`'s doubles are the foci
  themselves — `CodingDouble.answer` and `ShellDouble.answer` are `run`, and the
  shell one is a coroutine, as the protocol says.
- `typing-extensions` is a runtime dependency, for `@override` on 3.11.

## [0.6.1] - 2026-08-23

### Fixed

- **An agent's `ask_human` options no longer trap the answer.** They are the
  agent's guesses at what you will say, so they are suggestions now: a number or
  an option answers itself, anything else answers as typed. A ritual's own
  `decide(options=...)` stays closed — a step branching on `Literal["fix",
  "stop"]` still gets one of those back.
- **A question meeting closed input says so.** A cast whose stdin had ended
  answered a free-text question with an empty string and turned a suggested one
  into an invalid choice, with nothing typed either way. Every prompt now stops
  with `input ended before the question was answered`.
- **A question with no answer in it stops the step.** `decide(options=[])` — a
  list that computed to nothing — fell through to a yes/no prompt live and was
  then refused off the journal on resume. It raises `MediumBoundaryError` at the
  medium now, before either.
- **A digit that is not a number no longer crashes a prompt.** `²`, or a digit
  string longer than Python will convert, is an invalid choice — or, at a
  question offering suggestions, the answer as typed.
- **A command can no longer eat the answer you typed.** `shell()` spawned bash
  on the cast's own stdin, so a command running beside a question — a step
  holding two mediums at once — read the line meant for the prompt, which then
  rejected an answer nobody saw it take. Commands get `/dev/null` now; one that
  wants input meets EOF rather than a terminal it was never watching.

### Changed

- `trial`'s decide double takes any answer to a question offering suggestions,
  the same rule the medium and the journal read.

## [0.6.0] - 2026-08-21

### Added

- **The daemon.** Bare `vekna` binds `$XDG_RUNTIME_DIR/vekna.sock` — or
  `/tmp/vekna-<uid>/vekna.sock`, in a directory of the user's own — and renders
  every cast running on this account, whatever directory each was started in.
  One row per cast and no output in any of them: status, elapsed, steps
  finished, and what it is doing this second — the running step, the medium
  inside it, and how long that step has been running. Casts waiting on an answer
  sort to the top; an aborted cast, one whose socket closed without a goodbye,
  prints the command that carries it on. A number drills into a cast for its
  rite tree, live output and the error it ended on; `b` back, `q` quit. A second
  `vekna` attaches to the first as another surface and paints the same view. It
  observes and records; it starts nothing.
- **A cast tells it what it is doing.** `vekna cast` projects its grimoire onto
  `vekna.wire` and sends it — the protocol designed at `0.2.0` finally has both
  ends. The cast's end is send-only and reads the socket for one thing, the EOF
  that says the daemon has gone. A cast that starts with no daemon keeps
  probing, and one raised halfway through is caught up on the whole cast rather
  than joining midway.
- **The prompt stays where the cast is.** A `decide`, coding's tool gate and the
  agent's own question are all answered on the stdin of the terminal that ran
  the cast, attached or not. The wire carries only that the cast is *waiting*:
  the daemon raises it with the prompt and stops when it is answered. Answering
  from `vekna` itself is deferred: the cast's local read is a blocking thread
  that cannot be cancelled, so the loser of the race would stay blocked and eat
  the next line typed into that terminal.
- **A durable journal.** Every event the daemon sees is written under
  `~/.local/state/vekna/runs/<cast_id>/`: `run.json` for what the cast was and
  how it ended, `events.jsonl` for the wire verbatim. `vekna log` lists them
  newest first and needs no daemon to do it. A cast that ran with nothing
  listening leaves no record — the journal is the daemon's. A write that fails
  fails closed: the run is marked as having a hole in it, and if the disk cannot
  take that mark either the record goes, so a carry-on says there is nothing to
  carry on from rather than replaying a log that is missing a rite. The root is
  trimmed to the newest 200 casts at startup, sparing whatever is still running.
- **`vekna cast --continue <cast_id>`.** A fresh process in the directory the
  interrupted cast ran in, handed the journal. Its steps re-run — cheap, and the
  same walk they took before — while every agent call, shell command and prompt
  that had already finished comes back off the record instead of happening
  twice. A coding rite interrupted mid-flight runs again on the session the cast
  had already opened, so the agent remembers what it was told. Replay stops at
  the first rite that does not match what was recorded, and the cast runs live
  from there. The id may be the eight characters `vekna log` prints; a prefix
  naming two casts is refused rather than guessed. What comes back is a cast of
  its own, and both `vekna log` and the drilled-in header say which cast it
  carries on from.
- **Options before the ritual name are vekna's, everything after is the
  ritual's.** Docker's rule, and what lets `vekna cast --continue <id>` and a
  ritual with a `--continue` of its own both exist without either guessing.
- **`vekna --debug`.** A line per event to `~/.local/state/vekna/debug.log`:
  kind, cast, and what the daemon did with it, including the ones it dropped and
  why. The daemon is the one place every message passes, and it writes to a file
  rather than to the view it would otherwise paint over.
- **A rite says what it is doing.** `RiteBegan` carries a `summary` — the
  medium's first argument when it is a string, whitespace collapsed and cut to
  60 characters — printed after the medium's name on the lines that open and
  close the rite, so two gates running at once are told apart by their commands.
  One line per rite, as before.
- **A cast says it to the desktop when it stops for you or ends.** OSC 777,
  which Ghostty, kitty, wezterm and foot turn into an OSD; a terminal that does
  not know the sequence drops it. Three kinds, and no configuration to pick
  between them: `decide` when a question is waiting — the `decide` medium's own,
  coding's tool gate, the agent asking mid-rite — `done`, and `failed` with the
  error in the body. Only to a tty, so `vekna cast > log` collects no escape
  codes, and the body is stripped of anything unprintable, because the sequence
  ends at the first BEL. Every way a cast can end goes through one notify,
  including the `AttributeError` a rituals.py under development raises.

### Changed

- **Bare `vekna` no longer prints its help.** It is the daemon; `vekna --help`
  is the help.
- **Locks moved to `0.7.0`,** and got simpler for landing after the daemon that
  coordinates them: no permissive default to ship and then flip, and no release
  where `lock()` succeeds while promising nothing.
- `CastGoodbye` gained a `disconnected` status, `CastHello` a `resumed_from`,
  and the wire a `SurfaceHello` — a connection says which of the two things it
  is, and nothing has to guess.

## [0.5.0] - 2026-08-08

### Added

- **`pip install vekna`.** The first release published to PyPI, which is what
  every version number this project has spent so far was for. `vekna[trial]`
  brings the pytest fixture. Building it is `mise run release:build`, which
  builds the wheel and the sdist and then installs each into a venv that has
  never seen this project — `poetry install` leaves an environment where
  everything imports whether the artifact carries it or not, so the check has to
  happen somewhere else. Publishing is a `v*` tag: CI refuses to publish a wheel
  whose version is not the tag, uploads through PyPI's trusted publishing with
  no token stored anywhere, then installs what the index actually serves and
  imports it before writing the GitHub release. Every tag rehearses on TestPyPI
  first, and the workflow can be run by hand to rehearse without tagging at all
  — a version on PyPI can never be replaced, so whatever only an index can
  reject is worth finding while the number is still spendable.
- **The package declares itself.** An SPDX licence expression, the project URLs,
  keywords and classifiers — a PyPI page that says what vekna is rather than
  showing `BSD-3-Clause license` as a literal string in the licence field.
- **`py.typed`.** The codebase is `mypy --strict` and none of that reached
  anyone who installed it. `vekna` gains an `__init__.py` at the same time: it
  was an implicit namespace package, which is the one shape where a PEP 561
  marker is not reliably honoured.
- **`lint:deptry`** in `fullcheck`, and **`lint:audit`** on a task and a weekly
  workflow. Both tools were dev dependencies wired to nothing. Only deptry gates
  a merge: an advisory arrives on somebody else's schedule, so `pip-audit` runs
  weekly against what an install actually brings, where it is news rather than a
  build everyone's change broke.
- **[vekna.fancysnake.dev](https://vekna.fancysnake.dev)** — the documentation
  site, mkdocs with the Material theme, built by `site:build` and deployed to
  GitHub Pages on every push to `main`. Eight pages written for someone who has
  just installed the package: what a ritual is and one running, rituals,
  mediums, testing with `vekna.trial`, the four example rituals with the
  credentials each needs, safety, the CLI reference, and the architecture page
  as it stands. It lives in `docs/` beside the plan, which `exclude_docs` keeps
  out of the build. `ci.yml` and the new `site.yml` split by path, so a typo fix
  in a page does not run the test matrix and a runtime change does not rebuild
  the site.
- **Two drift guards.** `site:check` is `mkdocs build --strict`, which fails on
  a link to a page that is not there. The commands the CLI page documents are
  checked against what click actually registers — a test rather than part of
  `site:check`, because that drift comes from a Python change.

### Fixed

- **A ritual source that fails to import now says which one.** `rituals.py` and
  every submodule of a `rituals/` package are named when they raise on import;
  the interpreter's `No module named 'x'` named the typo and not the place,
  which for a package sweep could be twenty files deep.
- **A `rituals/` without an `__init__.py` says so.** It reported "no rituals
  found (create a rituals.py or a rituals/ package in this directory)" while
  standing next to a directory called `rituals`. Walking past it is still right
  — one may sit above a project with its own source — but the message now names
  the directory and the one empty file that fixes it.
- **A `.vekna.toml` naming a path that is not there names the config**, rather
  than raising a bare `[Errno 2]` that carried the path and not the line that
  asked for it. An unknown ritual name lists the ones the source does declare.
- **A missing Claude Code CLI is a failed cast, not a traceback.** The `coding`
  folio caught nothing the SDK raised, so the first thing absent for anyone who
  has only run `pip install vekna` arrived as a stack trace from someone else's
  library. Everything else the SDK raises mid-stream now ends the cast with the
  failure named.

### Changed

- **`setuptools` is a declared dev dependency**, pinned past a known advisory.
  Nothing imports it and it is not in the wheel's dependency set — Python 3.11's
  `venv` seeds it, and a fresh environment would otherwise reintroduce the
  vulnerable version every time.

## [0.4.0] - 2026-08-08

### Added

- **A ritual source may be a package.** `rituals/` is found by walking up from
  the cwd exactly as `rituals.py` is, imported under its own name so relative
  imports inside it resolve, and swept recursively for every `@ritual` and
  `@step`. `__init__.py` stays empty — nothing needs re-exporting to be found,
  and `rituals show` draws the whole graph rather than stopping at the first
  step the package did not name. Every level needs its own empty `__init__.py`;
  a directory without one is not a source and is not swept. This project's own
  rituals ship that way now, one module per ritual with the prompt text beside
  them in `prompts.py`.
- **`vekna.trial` — rituals can be tested.** `pip install vekna[trial]` brings a
  `trial` pytest fixture. It doubles each medium where it reaches the outside —
  the `coding` and `shell` Focus, the `decide` Channel — and answers from a
  script. The doubles stand at the folio's outer edge, so the medium's own body
  still runs: session threading, `resume` resolution, output-schema validation
  and exit-code handling are exercised, and a ritual that mis-declares
  `session=Session.CONTINUE` fails its test. `trial.walk(step, payload)` returns
  one step's `Transition` and needs no ritual; `trial.cast(ritual, components)`
  returns the result model. Both own the event loop; `cast_async` / `walk_async`
  are for a suite already inside one.
- **Answers match by pattern, and nothing defaults.** Each double takes answers
  `when=` a glob — the command for `shell`, the prompt for `coding` and `decide`
  — and falls back to an ordered queue for what no pattern claims: two gates
  started in one `TaskGroup` arrive in whichever order the scheduler picks. An
  unscripted call raises `TrialScriptError` naming the call and what the script
  still held, rather than inventing an `exit_code=0` that sends the ritual down
  a branch nobody wrote and reports the run as a pass.
- **A Focus for `shell`.** `ShellCall`, `ShellReply` and `ShellFocusProtocol`
  beside coding's in the lexicon's pacts, `BashFocus` in the shell folio.
  `shell()` resolves a Focus **with `BashFocus` as the default**, so an
  unregistered `shell()` behaves exactly as it did, folios loaded or not.
- **`FocusSlot`, and `CODING_FOCUS` / `SHELL_FOCUS` in the lexicon** — a medium's
  name and the protocol a Focus for it must satisfy, in one typed object.
  `register` refuses a Focus the medium could not call and `resolve` hands back
  the protocol, so no medium casts out of a registry of `object` any more.
  `.scope(focus)` installs one for the duration of a block and puts back exactly
  what was there, an absence included — the registry had `register_focus` and a
  wholesale `reset_registry` and nothing between them. A scope is context-local,
  so two of them may overlap and neither sees the other's focus; a registration
  stays process-wide, which is what a folio means by one.
- **A `Trial` answers only inside its `with` block.** Outside it nothing is
  installed and `shell()` falls back to bash, so a test that forgot the block
  would run its commands for real, record nothing on the double, and pass.
  `cast` and `walk` raise `TrialError` instead, before and after.
- **The four rituals in this repo are tested**, happy path and boundaries both;
  `src/rituals.py` reports 100% — 193 statements no gate had looked at.

### Removed

- **`register_focus`, `resolve_focus` and `expect_focus` are gone from
  `vekna.lexicon`.** `FocusSlot` replaces all three:
  `CODING_FOCUS.register(focus)` for `register_focus("coding", focus)`,
  `.resolve()` for `resolve_focus`, `.expect(hint=...)` for `expect_focus`, and
  `.scope(focus)` for the register-then-put-back pair a test used to hand-roll.
  The slot carries the protocol the old `str` key could not, so a Focus of the
  wrong shape is refused where it is registered rather than at the call site.

### Changed

- **`[rituals] modules` no longer needs `PYTHONPATH=.`** — the cwd goes on
  `sys.path` before the import, since `vekna` is a console script and the
  project being cast is on the path of nothing. A configured package is swept
  to the bottom like a discovered one.
- **A step name declared twice is an error** naming both modules, where the
  first declaration used to win in silence. That was fair while every step
  lived in one file; across the submodules of a package `measure` is a natural
  name twice, and the loser vanishing means `rituals show` drawing the other
  ritual's step under this one's name.
- **A directory holding both `rituals.py` and `rituals/` stops the command**
  naming both paths, rather than a precedence rule answering silently: a
  half-finished move into `rituals/` would otherwise keep casting the file it
  was moved out of.
- **A step or entrypoint is written `def` when its body has nothing to await.**
  `@step` and `@ritual` used to require `async def` whatever the body did, so a
  step that only routes on its payload — or an entrypoint that only names the
  first step — said `async` to satisfy a signature and then awaited nothing.
  Both spellings are accepted now. What the wrapper asks is whether the value it
  got back still needs awaiting — not which keyword the author used, which the
  value cannot tell it — so a `def` body that hands back a coroutine is awaited
  too: forgetting the `await` on a helper call gives working code rather than a
  transition that is secretly a coroutine. The four entrypoints in vekna's own
  `rituals/` are `def`, and the `RUF029` exception that existed to tolerate the
  old shape is gone.
- **`@step` and `@ritual` take the author's own model.** Their parameter was
  typed `Callable[[BaseModel], ...]`; parameters are contravariant, so a step
  declared `(fetched: Fetched)` was an error on every decorator in a rituals
  file its author type-checked — 13 of the 22 errors `mypy rituals.py` reported.
  The decorators are generic in the payload now, which is what makes pointing a
  type checker at a rituals file worth doing.
- **vekna type-checks its own rituals.** `rituals/` sits in `SRC_PATHS` beside
  `src`, under the same strict config, so the code in this repo that uses vekna
  the way an author does is checked the way an author would check it. This
  narrows, but does not retire, the reason the runtime boundary checks exist:
  whether *your* rituals file is type-checked is yours to decide, and
  `RitualBoundaryError`, `StepBoundaryError` and `MediumBoundaryError` are what
  cover it when you don't.
- **`rituals.py` moved to `src/rituals.py`**, named by a `.vekna.toml` at the
  repo root. `[tool.coverage.run] source` takes directories, not files, so the
  one file here that uses vekna the way an author does was the one file no
  coverage gate could see. `SRC_PATHS` drops back to `src`, and every tool the
  repo runs stops being told about this file twice. The cost: this repo no
  longer exercises the implicit walk-up daily, which `tests/integration/cli/`
  covers.

## [0.3.0] - 2026-07-27

### Added

- **`coding` medium** (`vekna.folio.coding`) — hand work to an agent from
  inside a step. Configuration bundles into
  `CodingOpts(model=..., system=..., cwd=..., gate_tools=..., focus_options=...)`
  — configuration meaning one is safe to reuse across calls, which is the point
  of bundling it. Every field but `focus_options` is portable too, saying the
  same thing whichever Focus answers; that one is read by the Focus it was
  built for and ignored by any other. `output=SomeModel` validates the agent's
  reply and returns it typed, raising `CodingOutputError` when it does not fit.
  Permissive by default: tool use is gated only when a call passes
  `gate_tools=[...]`, which turns each matching tool into a `decide`
  round-trip.
- **Session continuity is the author's** — `coding(prompt, session=..., key=...)`
  declares which thread of agent memory a call is on. `session` says whether the
  call resumes: `Session.NEW` is a fresh context and the default, since a step
  is a task boundary and carrying context across one by default contradicts what
  the boundary is for; `Session.CONTINUE` carries on. `key` says which thread —
  `merge_ready`'s repair loop keys its own, so a second attempt knows what the
  first already tried, while an unkeyed `continue` follows whichever agent call
  ran last. `new` with a key starts that thread over. Both are parameters rather
  than knobs on `CodingOpts`, because a thread is per-call identity and not
  reusable configuration; a word that is not one of the two, or a key naming
  nothing, raises `CodingSessionError`, and the older `CodingOpts(session=...)`
  spelling raises `CodingOptsError` naming where the two halves went. The
  medium resolves the declaration against a per-cast session book and hands the
  Focus a plain session id; the rite's telemetry records both halves of the
  declaration as well as the id, and a declared thread the Focus gave no id for
  says so on the rite rather than going unrecorded in silence.
- **Claude Agent SDK focus** (`vekna.folio.coding_claude`) — the first Focus.
  `_links.py` is the only module importing `claude-agent-sdk`.
- **`ask_human`** — the agent can put a question to the operator mid-rite,
  free-text or multiple-choice, answered on whichever surface is attached.
  Offered on every `coding` call, including calls with a custom `system=`.
- **Focus registry in the lexicon** — `register_focus` / `resolve_focus`, so a
  folio never imports another folio. A missing or broken Focus surfaces as
  `FocusMissingError` with an install hint when a ritual reaches for the
  medium, not at import time.
- **`vekna cast --prompt "<text>"` / `-p`** — a one-step cast on the `coding`
  medium with no `rituals.py` required. It runs through the normal engine, so
  grimoire, renderer and budgets all apply.
- **`vekna rituals list` / `vekna rituals show <ritual>`** — `list` prints each
  ritual with the flags its components take; `show` adds `max_steps`, the
  component flags, and a step graph read off each function's source. The graph
  is best-effort: a `goto` whose target is computed rather than named does not
  appear.
- **Live grimoire rendering** — `Grimoire(on_event=...)` fires on every append,
  replacing the post-hoc replay loop. Agent text and shell output both stream
  into the rite as `RiteDelta`; per-call telemetry rides `RiteFinished.result`.
- **`rituals.py` at the repo root** — vekna's own rituals, cast on itself:
  - `cover_diff`, a diff-coverage loop that measures with `shell`, hands the
    uncovered lines to `coding`, and repeats under an attempt budget.
  - `review`, which reads this branch's diff and returns findings under a
    schema, with a read-only agent.
  - `merge_ready`, which runs `prcheck` and `test` **concurrently** and hands
    whatever went red to an agent, under a budget and a `decide` per attempt.
  - `triage`, which reads a GitHub issue or PR through `gh`, has an agent size
    it against the codebase, and routes on your answer.

  The file is now linted by `black`, `ruff`, `codespell` and `pylint`, and
  `tests/integration/cli/test_project_rituals.py` drives it through
  `rituals list` / `rituals show` so a broken ritual fails the suite rather
  than the next cast.
- **Concurrency inside a step** — a step may hold several medium calls at once
  (`asyncio.TaskGroup` over two `shell` calls). Each opens its own rite, since a
  Task copies the contextvar the runtime hangs rites from; the engine needed no
  change and steps themselves stay sequential.

### Changed

- **A transition carries a pydantic model or nothing.** `goto(target, payload)`
  and `done(result)` raise `RitualBoundaryError` for anything else, checked
  where the transition is built — mypy reads `src/`, and a transition is
  written in the author's `rituals.py`, which it never sees. A `@step` may
  still admit several shapes (`Lint | Coverage`) as long as every member is a
  model; a ritual's components stay a single model, being one CLI interface.
- **A medium called with an argument it does not take says so.** `@medium`
  binds the call against the medium's own signature before invoking it and
  raises the new `MediumBoundaryError` — `medium 'coding' takes no argument
  'gate_tools'` — on the medium's own rite. Python's `TypeError` said the same
  thing as a traceback out of the engine's frames, which is the wrong register
  for a keyword that moved: `gate_tools` is a `CodingOpts` field now, and a call
  still passing it is a slip in a `rituals.py` nothing type-checks.
- **A cast's result prints as JSON.** `result: {"covered":true,"remaining":3}`
  rather than a pydantic repr, and `result: null` when a ritual finishes with
  nothing.
- **A malformed `.vekna.toml` stops the command.** It used to be swallowed:
  every validation failure read as "no modules, no files", so a typo loaded
  nothing and left the next cast to fail with `no ritual named ...`, naming
  neither the file nor the mistake. It now exits 2 with the path and pydantic's
  complaint. `[rituals]` rejects unknown keys for the same reason; the
  top-level table still accepts others.
- **`@ritual` takes a declared components model.** The entrypoint's parameters
  used to be reflected into a Pydantic model by `create_model`, a type the
  author never saw. It now takes exactly one parameter, a model written in the
  ritual's own source — the same rule `@step` has always had for its payload:

  ```python
  class FixTests(BaseModel):
      bound: int = 3

  @ritual("fix_tests")
  async def fix_tests(components: FixTests) -> Transition:
      return goto(fix, Attempt(left=components.bound))
  ```

  Flags, `rituals list` and `rituals show` are unchanged — they read the
  model's fields either way — but defaults, validators and
  `Field(description=...)` are the author's to write now. A ritual needing
  nothing takes the new `NoComponents`. Zero parameters, two parameters, or an
  annotation that is not a `BaseModel` subclass raise `RitualDefinitionError`
  when the ritual is defined; components that do not match the declared model
  raise the new `RitualBoundaryError` at the cast's entry boundary, the
  counterpart to the step boundary's check.
- **The GLIMPSE layering inside a package is enforced, not just documented.**
  The six `forbidden` contracts only ever governed the top-level packages, so
  the layer table in `docs/architecture.md` was a convention nothing checked —
  and two modules had inverted against it: `folio/shell/_mills` imported
  `_links`, and `wire/_links` imported `_mills`. There are now 31 contracts,
  one per layer per package, and every module sits in a layer.
- **`gates` may import only `pacts`.** Stricter than textbook GLIMPSE: every
  layer knows the contracts and `inits` binds them, rather than a gate reaching
  for a service. `links` and `mills` are peers — neither imports the other.
- **The root project may not import the lexicon.** `vekna` (daemon) and `vekna
  cast` are one binary, so importing the CLI must never pull ritual code,
  folios or the agent SDK into the daemon process. `inits/cli.py` reaches the
  cast runtime by name at call time, typed through a `Protocol` and `cast()` —
  no mypy override, unlike the `getattr`-based indirection this restores.
- **`vekna.lexicon.entry` is gone.** Six of its nine exports had no consumer
  anywhere; the other three were CLI entry points a `rituals.py` can never use.
  Deleting it made the whole cast runtime — `run_cast`, `Grimoire`,
  `Compendium`, `StandaloneRenderer` — private. `lexicon/_gates.py` became
  `_inits.py`: its entry points need `_mills` and `_links`, and `inits` is the
  only layer permitted to bind them.
- **The grimoire no longer speaks the wire protocol.** It has its own
  vocabulary — `RiteBegan` / `RiteStreamed` / `RiteEnded` in `lexicon/_pacts`,
  carrying no `cast_id` — so `vekna.wire` can version independently of the
  engine, which is the property the spec always claimed for it. `vekna.wire` is
  consequently dormant until 0.6.0 adds the projection at the socket edge.
- **Every lexicon module now sits in a layer.** `_dispatch`, `_graph`, `_loader`
  and `components` were exempt from every contract because their names matched
  no layer — which is how `_gates` reached `_mills` unnoticed. `_mills` and
  `_links` became packages so the two typing exemptions stay scoped to
  `_mills/dispatch.py` and `_links/loader.py` instead of covering the engine.
- **Component types moved to `vekna.lexicon`.** `from vekna.lexicon import File`
  replaces `from vekna.lexicon.components import File`; the `components` module
  is gone. One door for the ritual author instead of two.
- **`folio/shell` and `wire` lost their `_mills`.** `shell()` moved in beside
  `run_bash` — three lines, no branches, no business logic. `wire`'s frame codec
  moved into `_pacts`, beside the DTOs it serialises.
- **`reset_foci` and `Channel.emit` left the public API.** The first was used
  only by tests; the second had been dead since it was written. Removing `emit`
  left `WireMessage` unused in `lexicon/_pacts`, which began the wire unpicking
  above.
- **Each folio registers through an `_inits.py`.** `register()` was living in
  `_mills` (`coding`) and `_links` (`coding_claude`); registering handlers is
  what the inits layer is for. `_load_folios` calls `register()` on the package,
  so nothing outside changed.
- **`approve` and `ask` are now one adaptive `decide`.** `decide(prompt)`
  returns `bool`; `decide(prompt, options=[...])` and `decide(prompt,
  free=True)` return `str`. One wire pair (`DecideRequested` /
  `DecideResolved`) replaces the `Approval*` and `Ask*` messages.
- `claude-agent-sdk` is a plain runtime dependency. The planned
  `coding-claude` extra was dropped, so the base wheel pulls it.
- `docs/reborn/03-coding-folios.md` and `00-common.md` now describe what
  shipped rather than what was designed.
- **`WorkflowBudgetExceededError` → `StepBudgetExceededError`.** "Workflow" was
  not this project's vocabulary.
- **`vekna.lexicon` split into two doors.** It keeps the ritual author's API;
  CLI and cast-runtime plumbing (`main`, `rituals_list`, `rituals_show`,
  `run_cast`, `Grimoire`, `Compendium`, `StandaloneRenderer`, `probe_daemon`)
  moved to `vekna.lexicon.entry`. A `rituals.py` imports only the former.
- **`FocusReply` carries typed telemetry** (`session_id`, `num_turns`,
  `cost_usd`) instead of a `dict`, and is `extra="forbid"` — a focus that
  misspells a field now fails at the boundary rather than silently losing it.
  `FocusReply.structured` is gone; the reply text is validated directly.
- **Focus registration is explicit.** The cast runtime calls each folio's
  `register()`; importing `vekna.folio.coding_claude` no longer registers as a
  side effect. `resolve_focus` lost its `hint` parameter — a medium declares
  what it needs once, via `expect_focus`.
- **`emit_delta`** replaces the identical delta-sink closures the `shell` and
  `coding` folios each carried; `current_rite_id` leaves the public API.
- `rituals_main(argv)` became `rituals_list()` / `rituals_show(name)`.
- `lexicon/_dispatch` split into `_dispatch` (reflection), `_graph` (the AST
  step-graph reader, now under strict mypy) and `_loader` (file/module/TOML
  loading). `wire/_pacts` likewise sheds framing to `wire/_mills` and
  `wire/_links`.

### Removed

- **The tmux subsystem.** `vekna tmux`, `vekna tmux notify`, `daemon` and
  `status-bar`, along with `gates/`, `links/`, `mills/`, `pacts/`, `specs/`,
  `edges/` and the `libtmux` dependency. Claude Code ships its own
  notifications and nothing else consumed it; 0.6.0's daemon is built fresh
  against `vekna.wire`. 14 import-linter contracts collapse to 6.
- `examples/` — its contents moved to `rituals.py` at the repo root, and the
  integration tests that copied from it carry their own fixtures now.

### Fixed

- **An optional component crashed `rituals list`, `rituals show` and `cast
  --help` on Python 3.11–3.13.** Flag rendering read `field.annotation.__name__`,
  and a union has none before 3.14 — `str | None` raised `AttributeError` there
  and printed `<Union>` on 3.14. A second spelling hid behind the same line: 3.14
  merged `typing.Union` into `types.UnionType`, so `File | None` is a `UnionType`
  on 3.14 but a *typing* union on 3.11, where an isinstance check misses it and
  the flag read `<Optional>`. Both are handled, `Annotated` is unwrapped, and an
  optional `--only` now prints the type it takes: `<Path>`. CI ran the whole
  3.11–3.14 matrix green throughout, because no ritual had such a component yet.
- **Two concurrent rites' output was indistinguishable.** The standalone
  renderer indents a delta by its rite's depth alone, so two mediums running at
  once interleaved with nothing to say which said what. On an append-only stream
  a rite with a live sibling now holds its output and emits it in one block
  before its own `✓`; a rite running alone still streams live, unchanged. A
  surface that can re-render wants the opposite, which is the sink's decision to
  make when the TUI and IM sinks arrive.
- **`cover_diff`'s prompt could crash on the report it was formatting.** It went
  through `str.format`, and the substituted value is pytest's own output — where
  an assertion diff over a dict carries braces that `format()` raises on. The
  report is concatenated now, and reads last.
- **A `.vekna.toml` naming the `rituals.py` beside it broke every command.**
  `files` is additive on top of the file found by walking up, and nothing
  deduped, so being explicit about your own rituals file made `cast`, `rituals
  list`, `rituals show` and `--help` all fail with `ritual '<name>' is already
  registered` — naming neither source. Ritual files are now skipped if already
  loaded (keyed on the resolved path, so `..` and symlinks collapse), and
  modules are deduped by name, which fixes the same break when a global and a
  project config list one module. Two genuinely different files claiming one
  ritual name is still an error, and now says which two.
- **A shell line over 1 MiB crashed the cast with a traceback.** `StreamReader`
  iterates by lines and `readline` raises past its limit — clearing its buffer,
  so the output was lost too. `_drive` catches only `RitualError`, so it escaped
  as an unhandled traceback on output as ordinary as a minified bundle or
  one-line JSON. `run_bash` reads chunks and splits lines itself; `read()` has
  no limit, so the failure mode is gone rather than reported. Multi-byte UTF-8
  split across a chunk boundary survives via an incremental decoder.
- `run_bash` never drained stdout: the first `asyncio.gather` argument had lost
  its `_pump(` wrapper, passing a raw tuple where a coroutine belonged.
- **A failing rite was never journaled as failed.** `run_cast` called
  `rite_finished` after its `try/finally`, so a step that raised left an open
  rite; `medium_rite` always finished with `status="ok"`, so a medium that
  raised was recorded as a success. `RiteFinished.status` could therefore never
  be `"error"` in production and the renderer's `✗` was unreachable. Both call
  sites now share one context manager.
- **Config-relative ritual files resolved against the cwd.** A repo-root
  `.vekna.toml` broke as soon as you worked from a subdirectory, and a global
  `config.toml` entry meant a different file in every directory. Paths resolve
  against the config file now.
- **`--a --b` read `--b` as the value of `--a`** and never set `b`. A value
  starting with `--` is rejected; `--a=--b` passes one deliberately.
- **`cast_id` was the ritual name**, so two concurrent casts of one ritual
  shared the wire's correlation key for deltas, decisions and locks.
- A `@medium`-decorated function reported `__name__ == "wrapped"`.

## [0.2.0] - 2026-06-28

### Added

- **`vekna cast` command** — runs a ritual defined in a local `rituals.py`.
  The runner loads the module in-process via `importlib`, dispatches to the
  named `@ritual` entrypoint, and prints a structured Grimoire to stdout.
  `vekna cast --help` lists available rituals.
- **`vekna.lexicon` SDK** — the public surface for authoring rituals:
  - `@ritual` marks a CLI entrypoint (the opening transition); `@step` marks a
    task that takes a typed Pydantic payload and returns a `Transition`.
  - `goto(step, payload)` / `done(result)` route the trampoline by returned
    value, targeting steps by direct function reference. Input and output
    payloads are validated at every step boundary.
  - **Bounded execution** — `@ritual(max_steps=N)` caps total hops and
    `@step(max_visits=N)` caps per-step visits; exceeding either raises
    `WorkflowBudgetExceededError`.
  - `Grimoire`, `Compendium`, `RiteContext`, and `current_rite` expose the run
    record and execution context.
- **`@medium` machinery** — rituals interact with the outside world through
  mediums (`RiteContext`, `Channel`), keeping I/O out of step logic.
- **`vekna.folio.flow`** — `decide`, `approve`, and `ask` helpers prompt the
  user and route the answer back into the workflow.
- **`vekna.folio.shell`** — a shell medium (`shell`, `ShellResult`) for running
  bash commands, with focus handling.
- **`vekna.wire`** — typed DTOs and length-prefixed framing for the daemon
  protocol.
- **Standalone renderer** — when no daemon socket is present, ritual prompts and
  output render directly to the terminal; probing the absent socket is silent
  and non-blocking (`probe_daemon`, `StandaloneRenderer`).
- **`.vekna.toml` configuration** read via `tomli` (on Python < 3.11).
- **`fix_demo` example ritual** plus end-to-end acceptance tests.

### Changed

- Top-level CLI now exposes the `cast` command alongside the existing `tmux`
  group.

## The tmux era — [0.1.0], [0.0.4], [0.0.3], [0.0.2], [0.0.1]

`0.0.1` (2026-04-07) through `0.1.0` (2026-06-01) were a tmux focus-switcher:
`vekna` started or attached to a per-project tmux session, and a `vekna notify`
hook from Claude Code switched the terminal's focus to whichever pane was
asking for the human. It grew a single global daemon on a unix socket, a
session registry, a `status-bar` segment, a bundled `tmux.conf`, and typing-aware
focus that marked a window rather than stealing the cursor mid-keystroke.
`0.1.0` moved the whole thing under `vekna tmux` to free the top-level command
for rituals.

`0.3.0` removed all of it — Claude Code ships its own notifications now. The
full entries are in the git history of this file; nothing below `0.2.0`
describes code that still exists.

<!-- Links -->
[keep a changelog]: https://keepachangelog.com/en/1.0.0/
[semantic versioning]: https://semver.org/spec/v2.0.0.html

<!-- Versions -->
[unreleased]: https://github.com/fancysnake/vekna/compare/v3.4.0...HEAD
[3.4.0]: https://github.com/fancysnake/vekna/compare/v3.3.0...v3.4.0
[3.3.0]: https://github.com/fancysnake/vekna/compare/v3.2.0...v3.3.0
[3.2.0]: https://github.com/fancysnake/vekna/compare/v3.1.0...v3.2.0
[3.1.0]: https://github.com/fancysnake/vekna/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/fancysnake/vekna/compare/v2.0.0...v3.0.0
[2.0.0]: https://github.com/fancysnake/vekna/compare/v1.3.0...v2.0.0
[1.3.0]: https://github.com/fancysnake/vekna/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/fancysnake/vekna/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/fancysnake/vekna/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/fancysnake/vekna/compare/v0.15.0...v1.0.0
[0.15.0]: https://github.com/fancysnake/vekna/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/fancysnake/vekna/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/fancysnake/vekna/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/fancysnake/vekna/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/fancysnake/vekna/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/fancysnake/vekna/compare/v0.9.2...v0.10.0
[0.9.2]: https://github.com/fancysnake/vekna/compare/v0.9.1...v0.9.2
[0.9.1]: https://github.com/fancysnake/vekna/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/fancysnake/vekna/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/fancysnake/vekna/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/fancysnake/vekna/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/fancysnake/vekna/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/fancysnake/vekna/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/fancysnake/vekna/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/fancysnake/vekna/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/fancysnake/vekna/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/fancysnake/vekna/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/fancysnake/vekna/compare/v0.0.4...v0.1.0
[0.0.4]: https://github.com/fancysnake/vekna/compare/v0.0.3...v0.0.4
[0.0.3]: https://github.com/fancysnake/vekna/compare/v0.0.2...v0.0.3
[0.0.2]: https://github.com/fancysnake/vekna/compare/v0.0.1...v0.0.2
[0.0.1]: https://github.com/fancysnake/vekna/releases/tag/v0.0.1
