from collections.abc import Sequence
from datetime import datetime
from typing import Literal

from vekna.pacts.casts import Bookmark, CastView, Counts, Reading, named

from .contents import (
    cast_counts,
    cast_key,
    finished_key,
    historic,
    project_key,
    ritual_key,
)
from .words import LIVE


def _by_name(held: tuple[str, list[CastView]]) -> tuple[str, str]:
    return named(held[0]), held[0]


# The bar along the top: a bookmark for every project with a cast the tree
# view counts, by project name, so one keeps its place while casts come and go.
def bookmarks(
    casts: Sequence[CastView], reading: Reading, now: datetime
) -> list[Bookmark]:
    held: dict[str, list[CastView]] = {}
    for view in casts:
        if cast_counts(view) and not historic(view, reading, now):
            held.setdefault(view.hello.project, []).append(view)
    return [_bookmark(views) for _, views in sorted(held.items(), key=_by_name)]


def _bookmark(views: list[CastView]) -> Bookmark:
    first = views[0]
    project = project_key(first)
    counts = sum((cast_counts(view) for view in views), Counts())
    if len(views) > 1:
        return Bookmark(
            project=first.hello.project, counts=counts, above=frozenset({project})
        )
    ritual = ritual_key(first)
    # A cast with nothing live in it is under the project's `finished`.
    above = (
        {project, ritual}
        if any(counts[said] for said in LIVE)
        else {project, finished_key(project), finished_key(ritual)}
    )
    return Bookmark(
        project=first.hello.project,
        counts=counts,
        above=frozenset(above),
        ritual=first.hello.ritual,
        key=cast_key(first.hello.cast_id),
    )


# The bookmark `step` places on from the one of the project the window shows,
# wrapping round. From anywhere else it is the first one, or the last going back.
def turned(
    marks: Sequence[Bookmark], project: str | None, step: Literal[1, -1]
) -> Bookmark:
    at = next((i for i, mark in enumerate(marks) if mark.project == project), None)
    if at is None:
        return marks[min(step, 0)]
    return marks[(at + step) % len(marks)]
