from collections.abc import Collection
from datetime import timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from vekna.pacts.casts import Saved
from vekna.wire import (
    configured_projects,
    default_config_path,
    read_layers,
    read_user_layers,
)

# How long after a cast ends the window moves it to the history view, when
# nothing says otherwise.
HISTORY_AFTER = timedelta(days=1)


# `projects` are names of the user's `[projects.<name>]` tables.
class _Bookmark(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    projects: tuple[str, ...] = ()
    rituals: tuple[str, ...] = ()


# `history_after` is an ISO 8601 duration — "P1D", "PT30M", "PT0S" — which is
# what pydantic reads a `timedelta` from.
class _Window(BaseModel):
    model_config = ConfigDict(extra="forbid")

    history_after: timedelta | None = Field(default=None, ge=timedelta(0))
    bookmarks: tuple[_Bookmark, ...] = ()


# Only `[window]` is the window's; every other table is somebody else's.
class _File(BaseModel):
    window: _Window = _Window()


# How long after a cast ends the window moves it to the history view: the
# nearest config layer that says, and `HISTORY_AFTER` when none does. A config
# that will not read is passed over and named in what comes back with it, for
# the window to say: a typo must not keep the window from opening.
def history_after(directory: Path) -> tuple[timedelta, str]:
    files, problems = read_layers(directory=directory, table="window", model=_File)
    ignored = " · ".join(problems)
    for file in files:
        if file.window.history_after is not None:
            return file.window.history_after, ignored
    return HISTORY_AFTER, ignored


# What only the user's top-level `[window]` may set: every window shows the
# same bookmarks, whatever project it opened in.
WINDOW_KEYS = ("bookmarks",)


# Why a bookmark cannot be shown, none when it can. `known` are the names of
# the user's projects and `taken` the names of the bookmarks before it.
def _refused(
    bookmark: _Bookmark, *, known: Collection[str], taken: Collection[str]
) -> str | None:
    if bookmark.name in taken:
        return "has the name of the one before it"
    if not bookmark.projects and not bookmark.rituals:
        return "names no projects and no rituals"
    if unknown := [name for name in bookmark.projects if name not in known]:
        return f"names {', '.join(unknown)}, which [projects] does not have"
    return None


# The bookmarks the user's config keeps, in its order, and why each of the
# others is left out. A `[window]` that will not read keeps none, and
# `history_after` and `window_problems` name it.
def _bookmarks() -> tuple[tuple[Saved, ...], list[str]]:
    files, _ = read_user_layers(table="window", model=_File)
    projects = configured_projects()
    saved: dict[str, Saved] = {}
    problems: list[str] = []
    for bookmark in files[0].window.bookmarks if files else ():
        if (why := _refused(bookmark, known=projects, taken=saved)) is not None:
            source = f"{default_config_path()}: [[window.bookmarks]]"
            problems.append(f"{source} {bookmark.name!r} {why} — bookmark ignored")
            continue
        saved[bookmark.name] = Saved(
            name=bookmark.name,
            projects=frozenset(projects[name] for name in bookmark.projects),
            rituals=frozenset(bookmark.rituals),
        )
    return tuple(saved.values()), problems


# As `history_after` answers: what is kept, and what was passed over for the
# window to say.
def saved_bookmarks() -> tuple[tuple[Saved, ...], str]:
    saved, problems = _bookmarks()
    return saved, " · ".join(problems)


def window_problems(directory: Path) -> list[str]:
    found = read_layers(directory=directory, table="window", model=_File)
    return [*found.problems, *_bookmarks()[1]]
