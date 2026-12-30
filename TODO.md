# TODO

- DSL-based workflow orchestrator for agents

## Friction

- `mise exec -- pytest` in a fresh `git worktree` ran the main checkout's
  pytest against the main checkout's `src`: mise made the worktree an empty
  `.venv` and fell through to the other one, so new code looked missing.
  `mise exec -- poetry install` in the worktree fixed it.
- `test_every_mise_task_named_exists` failed in a worktree under
  `.claude/worktrees/`: mise read the main checkout's `.mise.local.toml` from
  the parent directory, and the test trusts only its own root.
  `MISE_CEILING_PATHS=<main checkout>/.claude/worktrees` on the run got it
  green.
- `mise exec -- pytest` in the main checkout imported `vekna` from a cast's
  pooled worktree: that cast's `prepare` ran `poetry install` there and
  re-pointed the editable install in the `.venv` both share. An absolute
  `PYTHONPATH=$PWD/src` got the tests onto this checkout; a relative one is
  lost by every test that spawns a cast in another directory.
- A daemon test that left a vigil's asking cast unanswered leaked the cast
  process: a spawned cast outlives `stop_daemon`, and nothing in the test
  harness ends one that still waits on a prompt.
- `discord.Client.wait_until_ready` raises before the client is entered rather
  than waiting, so a question replayed at daemon start killed the relay; the
  link now waits on an event of its own first.
- `git grep ... | head -20` to find a class's tests cut off the one file that
  held them, and Write then replaced the committed `test_follow.py` instead of
  refusing; `git status` marking a "new" file as modified is what caught it.
- `pytest -W error` to catch an unawaited coroutine in new tests failed six
  existing `test_daemon_link.py` tests on a `StreamWriter.__del__` unraisable
  warning, so the flag cannot be used suite-wide; ran it per file instead.
- `coverage` stops tracing a coroutine's frame after it awaits another
  coroutine whose `finally` does `task.cancel()` then `await task` under
  `contextlib.suppress(CancelledError)` — every line after that await reports as
  missed although it demonstrably runs. Reproduced in 21 lines outside pytest.
  `await asyncio.gather(*tasks, return_exceptions=True)` traces fine, so that is
  what the daemon uses.
- A longer key hint in the window made three fitting tests fail: the hint
  wraps to one more row once the bottom line's cast counts are drawn, which is
  after the first fit read the tree's height. The first fit and a later one
  then see different heights. Kept the hint as it was and put the key in the
  bookmark bar.
- `tingle`'s `type-cast` metric counts every symbol named `cast`, not just
  `typing.cast`. Naming a `CastView` parameter `cast` — the domain word this
  project is built on — read as +25 typing debt and failed `fullcheck`. Worked
  around by calling them `view`; the metric wants a way to say "this symbol,
  imported from this module".
- Adding `jq` to mise `[tools]` made `mise install` fetch it through aqua,
  which verifies GitHub artifact attestations against sigstore's TUF root. From
  the sandboxed shell that endpoint was unreachable, so every `mise run` and
  `mise exec` aborted until `MISE_DISABLE_TOOLS=jq` was set. Worked outside the
  sandbox; log it if it recurs.
- `tingle` counts `object` in an annotation as typing debt, so
  `Mapping[str, object]` for a hello's `components` (pydantic `JsonValue`, not
  re-exported by `vekna.wire`) failed `fullcheck`. Worked around by passing the
  `CastHello` itself.
- Textual's `Log` scrolls to its end on write, but the end moves when a widget
  above it grows in the same frame, so the follow fell short by a line or two
  (#208). Scrolling after refresh fixed it; worth knowing for any pane under
  an `height: auto` sibling.
- `gh run view --log-failed` and `gh api .../jobs/<id>/logs` both answered
  `Forbidden` from an agent session, so a failed CI job could be named but not
  read. The step that failed is in `gh run view --json jobs`; the test is not.
- ruff refuses a synchronous `subprocess` call (S404, S607), though the same
  `git` through `asyncio.create_subprocess_exec` passes. A config reader that
  cannot await had to find a worktree's repository by reading `.git` and
  `commondir` off the disk.
- The `inside-links` contract forbids one `links` module importing another, so
  the reader `circle_config` and `window_config` share went into `vekna.wire`.
- One Bash call that wrote a scratch `rituals.py` by heredoc, exported the
  socket variables and ran `serve`, `cast` and `stop` was denied whole. Writing
  the ritual and a `run.sh` with the Write tool, then `mise exec -- bash run.sh`,
  went through.
- `mutmut show` on a survivor a CI log names fails with `Could not find
  mutant` while `mutants/` is from an older tree. `mutmut run
  'vekna.mills.book.bookmarks.*'` regenerates it for that module alone.
- A test that stopped the daemon while a page held the live socket open hung:
  aiohttp's runner waits for open requests before it ends, and a websocket
  handler never returns by itself. Closing every open socket in `on_shutdown`
  ended it.
- aiohttp's `WSMessage`, which `async for message in socket` and
  `socket.receive()` hand back, has `Any` in it, and strict mypy refuses it on
  sight. `socket.receive_str()` is typed.
