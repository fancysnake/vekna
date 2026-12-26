from collections.abc import Collection, Sequence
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


# The bar of tabs: a bookmark for every project with a cast the tree view
# counts and for every project in `kept`, by project name, so one keeps its
# place while casts come and go.
def bookmarks(
    *,
    casts: Sequence[CastView],
    reading: Reading,
    now: datetime,
    kept: Collection[str] = (),
) -> list[Bookmark]:
    held: dict[str, list[CastView]] = {project: [] for project in kept}
    for view in casts:
        if cast_counts(view) and not historic(view, reading, now):
            held.setdefault(view.hello.project, []).append(view)
    return [
        _bookmark(views) if views else Bookmark(project=project)
        for project, views in sorted(held.items(), key=_by_name)
    ]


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


# The place of the tab after or before the one of the project the window shows,
# wrapping round. The first tab is every project: none stands for it, as the
# tab and as the project shown.
def turned(
    tabs: Sequence[Bookmark | None], project: str | None, to: Literal["next", "before"]
) -> int:
    at = next((i for i, tab in enumerate(tabs) if tab and tab.project == project), 0)
    return (at + (1 if to == "next" else -1)) % len(tabs)
