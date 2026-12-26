---
head_title: "vekna — run coding agents as Python rituals"
description: "vekna runs coding agents such as Claude Code inside Python rituals: you write the loop, branches and stopping condition; the agent gets one whole task per step."
---

# vekna

Run coding agents as **rituals**: ordinary Python programs whose steps you
control and whose agent calls happen inside those steps. Agents run
permissively *within* a step; determinism lives at the step boundaries.

An agent left to plan its own work is impressive right up to the point where it
decides the failing test was the problem. A ritual is the other arrangement:
you write the loop, the branches and the stopping condition yourself, and hand
the agent one task at a time. A task has one goal and one check that the
ritual runs when the agent stops. It has no size limit: a one-line fix is a
task, and so is a plan file followed to its end.

![The vekna window: casts by ritual on the left, a pr_fix cast waiting on a
push decision on the right](assets/tui.svg)

The one below fits on a screen because it is an introduction; a ritual in daily
use is a package with a test suite. What stays true at any size is that the
control flow is yours to read.

vekna is in active development, and its API can change between releases.
The [changelog](https://github.com/fancysnake/vekna/blob/main/CHANGELOG.md)
names each change. Where it can, an interface is deprecated for a release
before it goes.

## Install

```bash
pip install vekna
```

Python 3.11 or newer. The `coding` medium reaches an agent through the
[Claude Code CLI](https://docs.claude.com/en/docs/claude-code/setup), which
installs separately — everything else works without it.

In a project that is not Python, install vekna as a tool with
[mise](https://mise.jdx.dev), under `[tools]` in `mise.toml`:

```toml
pipx = "<version>"
# --include-deps puts pytest, a dependency of the trial extra, on PATH.
# uvx = false because mise prefers uvx when uv is installed, and uvx does
# not accept --include-deps.
"pipx:vekna" = { version = "<version>", extras = "trial", uvx = false, pipx_args = "--include-deps" }
```

Then run `mise install`.

Or [let Claude Code do all of this](setup.md) in your project.

Installing into a project is one of three ways to use vekna. To install it
once and cast in every checkout on the machine, with no file committed to any
of them, read [Scopes](scopes.md).

## Your first ritual

Put a `rituals.py` in your project:

```python
from typing import Annotated

from pydantic import BaseModel, Field

from vekna.folio.coding import coding
from vekna.folio.shell import shell
from vekna.lexicon import Done, ritual, step


class FixTests(BaseModel):
    # A retry budget counts down to zero, so the CLI rejects a negative one
    # rather than letting `--bound -1` run until the step backstop.
    bound: Annotated[int, Field(ge=0)] = 3


class Attempt(BaseModel):
    left: int


class Verdict(BaseModel):
    outcome: str


# The return annotation is the step's exits: back to `fix`, or finished with a
# `Verdict`. mypy checks every return against it, so a mis-wire fails the type
# check rather than a cast.
@step
async def fix(state: Attempt) -> Attempt | Done[Verdict]:
    result = await shell("pytest")
    if result.exit_code == 0:
        return Done(Verdict(outcome="green"))
    if state.left <= 0:
        return Done(Verdict(outcome="gave up"))
    await coding(f"The test suite fails:\n{result.stdout}\nFix it.")
    return Attempt(left=state.left - 1)


# `def`, not `async def`: naming the first step has nothing to await. A step or
# entrypoint is written whichever way its body needs.
@ritual("fix_tests")
def fix_tests(components: FixTests) -> Attempt:
    return Attempt(left=components.bound)
```

Then cast it:

```bash
vekna cast fix_tests --bound 5
```

Output streams live as a tree of rites — one node per step, one nested under
it per medium call, each quoting what it was asked to do, with the agent's own
output indented beneath. The last line is the cast's result, as JSON:

```text
result: {"outcome":"green"}
```

The retry budget is a number you wrote, the stopping condition is an `if` you
can read, and the agent is called once per attempt with exactly what you chose
to tell it.

## Where to go next

- [Rituals](rituals.md) — steps, transitions, components, and how a ritual is
  found.
- [Mediums](mediums.md) — `coding`, `shell` and `decide`, and how to configure
  the agent behind them.
- [Testing rituals](testing.md) — run a ritual with every medium answering from
  a script.
- [Examples](examples.md) — cabinet's real workflows, and the rituals this
  project keeps to exercise its engine.
- [Safety](safety.md) — what vekna does not sandbox. Worth reading before your
  first cast.

If you use Claude Code, install the
[**ritual-scribe**](https://github.com/fancysnake/vekna/blob/main/plugins/ritual-scribe/skills/ritual-scribe/SKILL.md)
plugin from this repository's marketplace. It writes rituals against the real
surface rather than inventing an API that reads plausibly.

```bash
claude plugin marketplace add fancysnake/vekna
claude plugin install ritual-scribe@vekna
```
