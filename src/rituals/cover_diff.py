# cover_diff — close the coverage gap on this branch.

from typing import Annotated

from pydantic import BaseModel, Field

from vekna.folio.coding import CodingOpts, coding
from vekna.folio.shell import shell
from vekna.lexicon import Done, ritual, step

from .shared import Bound, said

# The report goes last, and is concatenated rather than substituted: it carries
# pytest's own output, where an assertion diff over a dict is full of braces and
# str.format would raise on the first one.
_FIX_UNCOVERED = """\
diff-cover reports lines this branch changed that no test exercises. Validate
them and decide what each one needs:

- unreachable or dead code — ask me what to do with it
- uncovered lines in gates — write an integration test
- uncovered lines in mills — write a unit test

Ask me rather than guessing whenever the call is mine to make: an unclear
intent, a test that belongs somewhere the layout does not obviously cover, a
line that looks deliberately unreachable. Do not lower the coverage threshold,
edit the coverage configuration, or delete the offending code.

Do not commit. Do not run the coverage check yourself: the ritual runs it again
the moment you stop. Check yourself with the narrowest command that answers the
question: one test file.

The report:

"""


class CoverDiff(BaseModel):
    bound: Annotated[Bound, Field(le=15)] = 3


class Uncovered(BaseModel):
    budget: int


class WriteTests(BaseModel):
    budget: int
    report: str


class CoverReport(BaseModel):
    covered: bool
    remaining: int
    report: str = ""


# A round is two steps, `measure` then `write_tests`, and one more `measure`
# reads the last round: 2 * bound + 1. 32 holds the largest bound, 15.
@ritual("cover_diff", max_steps=32)
def cover_diff(components: CoverDiff) -> Uncovered:
    # The entrypoint: map the CLI Components into the first step's payload.
    return Uncovered(budget=components.bound)


@step
async def measure(state: Uncovered) -> WriteTests | Done[CoverReport]:
    # `test:py:cov:diff` runs the suite under coverage, then fails when the
    # lines this branch changed are not exercised by a test.
    result = await shell("mise run test:py:cov:diff -- --fail-under 100")
    if result.exit_code == 0:
        return Done(CoverReport(covered=True, remaining=state.budget))
    report = said(result)
    # `<=`, not `==`: the Components reject a negative bound, and this stays
    # right even if a future step arrives at one some other way. The report
    # rides out with the failure — a cast that gave up still has to say on what.
    if state.budget <= 0:
        return Done(CoverReport(covered=False, remaining=0, report=report))
    return WriteTests(budget=state.budget, report=report)


@step
async def write_tests(state: WriteTests) -> Uncovered:
    # The report names the uncovered lines, so the agent gets the failure
    # rather than a description of it.
    # Each Bash call is put to you first: without `gate_tools` the call
    # defaults to bypassPermissions, which is a lot of trust to hand an agent
    # whose brief is "make the coverage number go up". Write and Edit are not
    # gated, and `measure` runs the tests the agent wrote.
    await coding(_FIX_UNCOVERED + state.report, opts=CodingOpts(gate_tools=["Bash"]))
    return Uncovered(budget=state.budget - 1)
