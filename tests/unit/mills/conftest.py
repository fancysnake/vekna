from datetime import UTC, datetime, timedelta
from typing import Literal

from vekna.pacts.casts import CastView, Prompt, RiteView
from vekna.wire import (
    CastHello,
    CastStatus,
    DecideRequested,
    RiteEndStatus,
    RiteFinished,
    RiteStarted,
)

NOW = datetime(2026, 1, 10, 12, tzinfo=UTC)


def cast_view(
    cast_id: str = "c1",
    *,
    ritual: str = "nap",
    status: CastStatus = "running",
    age: timedelta = timedelta(minutes=5),
    project: str = "/proj/.git",
) -> CastView:
    hello = CastHello(
        cast_id=cast_id,
        project_root="/proj",
        project=project,
        ritual=ritual,
        components={},
        started_at=NOW - age,
    )
    return CastView(hello=hello, status=status)


def add_rite(
    view: CastView,
    rite_id: str,
    *,
    parent: str | None = None,
    category: Literal["step", "medium"] = "step",
    status: RiteEndStatus | None = None,
) -> RiteView:
    started = RiteStarted(
        cast_id=view.hello.cast_id,
        rite_id=rite_id,
        parent_id=parent,
        name=f"name-{rite_id}",
        category=category,
        started_at=view.hello.started_at,
    )
    finished = None
    if status is not None:
        finished = RiteFinished(
            cast_id=view.hello.cast_id,
            rite_id=rite_id,
            status=status,
            finished_at=NOW - timedelta(minutes=1),
        )
    rite = RiteView(started=started, finished=finished)
    view.rites[rite_id] = rite
    return rite


def backdate(rite: RiteView, age: timedelta) -> None:
    assert rite.finished is not None
    rite.finished.finished_at = NOW - age


def ask(view: CastView, request_id: str, *, rite_id: str | None = None) -> Prompt:
    prompt = Prompt(
        request=DecideRequested(
            cast_id=view.hello.cast_id,
            rite_id=rite_id,
            request_id=request_id,
            prompt="?",
        )
    )
    view.waiting[request_id] = prompt
    return prompt
